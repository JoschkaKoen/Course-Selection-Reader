"""Course Selection Reader — CLI orchestration.

Modes:
  --render-only : local smoke-test (NO API): render → split → deskew → save crops.
  (default)     : full pipeline (needs DASHSCOPE_API_KEY): match + extract → xlsx.
  --verify      : compare cached records vs the manual AP/A-level sheets (NO API).

Per-student resume cache lives in artifacts/record_p{N}.json; --resume reuses it.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import config
import cost
import usage
from ai_client import make_ai_client
from deskew import deskew
from extract import page1_identity, page2_electives
from models import FormRecord, FormSource
from pdf_render import (
    crop_vertical, page_count, render_page, save_debug_crop, split_left_right, to_jpeg_b64,
)
from roster import load_roster
from writer import postprocess, write_workbook

log = logging.getLogger("course_reader")


# --- helpers ----------------------------------------------------------------
def setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )
    # These log full request bodies (incl. base64 images) at DEBUG — keep quiet.
    for noisy in ("httpx", "httpcore", "openai", "PIL"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def parse_pages(spec: str | None, total: int) -> list[int]:
    """1-based page spec ("1", "1-3", "1,4,9") → sorted unique 0-based indices."""
    if not spec:
        return list(range(total))
    out: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            out.extend(range(int(a) - 1, int(b)))  # 1-based inclusive → 0-based
        else:
            out.append(int(part) - 1)
    return sorted({p for p in out if 0 <= p < total})


class _Clients:
    """Resolved (client, model, provider) for the extract + match models."""

    def __init__(self) -> None:
        ex = make_ai_client(config.EXTRACT_MODEL)
        mt = make_ai_client(config.MATCH_MODEL)
        if ex is None or mt is None:
            raise SystemExit(
                "No API client — set DASHSCOPE_API_KEY in .env "
                f"(EXTRACT_MODEL={config.EXTRACT_MODEL}, MATCH_MODEL={config.MATCH_MODEL})."
            )
        self.ex_client, self.ex_model, self.ex_provider, self.ex_thinking, self.ex_max = ex
        self.mt_client, self.mt_model, self.mt_provider, self.mt_thinking, self.mt_max = mt


# --- per-page work ----------------------------------------------------------
def render_halves(page_idx: int):
    """Render + split + deskew a page; return (left_deskewed, right_deskewed, crop_names)."""
    gray = render_page(config.FIRST_PAGE_PDF, page_idx)
    left, right = split_left_right(gray)
    left_d, a_l = deskew(left)
    right_d, a_r = deskew(right)
    cl = save_debug_crop(left_d, page_idx, "L")
    cr = save_debug_crop(right_d, page_idx, "R")
    log.info(
        "p%d: page=%dx%d  left=%dx%d (skew %.2f°)  right=%dx%d (skew %.2f°)",
        page_idx + 1, gray.shape[1], gray.shape[0],
        left_d.shape[1], left_d.shape[0], a_l, right_d.shape[1], right_d.shape[0], a_r,
    )
    return left_d, right_d, [cl.name, cr.name]


def process_page(page_idx: int, roster_names: list[str], clients: _Clients, resume: bool) -> FormRecord:
    cache_path = config.ARTIFACTS_DIR / f"record_p{page_idx + 1}.json"
    if resume and cache_path.exists():
        log.info("p%d: cache hit", page_idx + 1)
        return FormRecord.from_json(json.loads(cache_path.read_text(encoding="utf-8")))

    left_d, right_d, crops = render_halves(page_idx)
    p1_b64 = to_jpeg_b64(left_d, config.PAGE1_LONG_EDGE)
    p2_b64 = to_jpeg_b64(right_d, config.PAGE2_LONG_EDGE)

    info = page1_identity(clients.mt_client, clients.mt_model, clients.mt_provider,
                          p1_b64, roster_names, clients.mt_thinking, clients.mt_max)
    el = page2_electives(clients.ex_client, clients.ex_model, clients.ex_provider,
                         p2_b64, clients.ex_thinking, clients.ex_max)

    # Low-confidence fallback: re-read page 2 from two upscaled region crops.
    if el.confidence <= config.LOW_CONFIDENCE:
        ap_block = to_jpeg_b64(crop_vertical(right_d, 0.0, 0.45), config.PAGE2_LONG_EDGE)
        al_block = to_jpeg_b64(crop_vertical(right_d, 0.38, 0.85), config.PAGE2_LONG_EDGE)
        el2 = page2_electives(clients.ex_client, clients.ex_model, clients.ex_provider,
                              [ap_block, al_block], clients.ex_thinking, clients.ex_max)
        if el2.confidence > el.confidence:
            log.info("p%d: region fallback raised confidence %d→%d", page_idx + 1, el.confidence, el2.confidence)
            el = el2

    rec = FormRecord(source=FormSource(page_idx=page_idx), page1=info, page2=el, crop_files=crops)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(rec.to_json(), ensure_ascii=False, indent=2), encoding="utf-8")
    log.info("p%d: name=%r track=%s ap=%s al=%s conf=%d%s",
             page_idx + 1, rec.page1.matched_name, rec.page1.track,
             rec.page2.ap_electives, rec.page2.alevel_electives, rec.page2.confidence,
             f" problem={rec.page2.problem!r}" if rec.page2.problem else "")
    return rec


# --- modes ------------------------------------------------------------------
def run_render_only(pages: list[int]) -> None:
    log.info("RENDER-ONLY smoke test on %d page(s) — no API calls", len(pages))
    for p in pages:
        render_halves(p)
    log.info("debug crops in %s", config.DEBUG_CROPS_DIR)


def run_pipeline(pages: list[int], resume: bool, out_path: Path) -> None:
    usage.reset()
    roster = load_roster()
    if not roster:
        raise SystemExit("Empty roster — cannot match names.")
    roster_names = [e.name for e in roster]
    clients = _Clients()

    records: list[FormRecord] = []
    workers = max(1, min(config.MAX_WORKERS, len(pages)))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futures = {ex.submit(process_page, p, roster_names, clients, resume): p for p in pages}
        for fut in futures:
            records.append(fut.result())
    records.sort(key=lambda r: r.source.page_idx)

    postprocess(records, roster)
    write_workbook(records, roster, out_path)
    cost.write_report(config.ARTIFACTS_DIR)
    cost.log_summary()


def run_verify(pages: list[int]) -> None:
    """Best-effort diff of cached records vs the manual AP/A-level selection sheets."""
    from verify import verify_against_manual
    verify_against_manual(pages)


# --- CLI --------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Digitize handwritten course-selection forms.")
    ap.add_argument("--pages", help="1-based page spec, e.g. '1', '1-3', '1,4,9' (default: all)")
    ap.add_argument("--limit", type=int, help="process at most N pages")
    ap.add_argument("--render-only", action="store_true", help="smoke-test: render/split/deskew only, no API")
    ap.add_argument("--resume", action="store_true", help="reuse cached per-page records")
    ap.add_argument("--verify", action="store_true", help="diff cached records vs manual sheets (no API)")
    ap.add_argument("--out", type=Path, default=config.OUT_XLSX, help="output xlsx path")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)
    setup_logging(args.verbose)

    if not config.FIRST_PAGE_PDF.exists():
        raise SystemExit(f"Missing scan PDF: {config.FIRST_PAGE_PDF}")
    total = page_count(config.FIRST_PAGE_PDF)
    pages = parse_pages(args.pages, total)
    if args.limit:
        pages = pages[: args.limit]
    if not pages:
        raise SystemExit("No pages selected.")
    log.info("first page.pdf: %d pages; processing %d", total, len(pages))

    if args.verify:
        run_verify(pages)
    elif args.render_only:
        run_render_only(pages)
    else:
        run_pipeline(pages, args.resume, args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
