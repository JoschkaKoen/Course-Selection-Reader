"""Best-effort verification: cached records vs the manual AP/A-level sheets.

Used at the small-batch stage to spot-check accuracy. Compares course sets by
canonical key (so label spacing/quirks don't matter) and matches students by the
Chinese run of their name. Approximate by design — a sanity check, not a gate.
"""

from __future__ import annotations

import json
import logging
import re

import openpyxl

import config
from models import FormRecord

log = logging.getLogger("course_reader")

# Ordered (substring → canonical token). First match wins, so put the more
# specific variants first (Physics 1+2 before Physics 1; Further before Math).
_AP_KW = [
    ("physics 1+2", "AP_PHYSICS:PHYSICS_1_2"), ("physics 1 + 2", "AP_PHYSICS:PHYSICS_1_2"),
    ("physics 1", "AP_PHYSICS:PHYSICS_1"),
    ("微观", "AP_MICRO_ECON"), ("micro", "AP_MICRO_ECON"),
    ("宏观", "AP_MACRO_ECON"), ("macro", "AP_MACRO_ECON"),
    ("人文地理", "AP_HUMAN_GEO"), ("human geography", "AP_HUMAN_GEO"),
    ("2d", "AP_2D_ART"), ("艺术", "AP_2D_ART"),
    ("化学", "AP_CHEMISTRY"), ("chemistry", "AP_CHEMISTRY"),
    ("csp", "AP_CSP"), ("计算机", "AP_CSP"), ("computer science principles", "AP_CSP"),
    ("french", "FRENCH"), ("法语", "FRENCH"),
    ("japanese", "JAPANESE"), ("日语", "JAPANESE"),
    ("心理", "AP_PSYCHOLOGY"), ("psychology", "AP_PSYCHOLOGY"),
]
_AL_KW = [
    ("further", "AL_MATH:MATH_FURTHER"),
    ("alevel math", "AL_MATH:MATH"), ("数学", "AL_MATH:MATH"),
    ("physics", "AL_PHYSICS"), ("物理", "AL_PHYSICS"),
    ("chemistry", "AL_CHEMISTRY"), ("化学", "AL_CHEMISTRY"),
    ("biology", "AL_BIOLOGY"), ("生物", "AL_BIOLOGY"),
    ("computer", "AL_CS"), ("计算机", "AL_CS"),
    ("economics", "AL_ECONOMICS"), ("经济", "AL_ECONOMICS"),
]


def _piece_to_token(piece: str, kw) -> str | None:
    low = piece.lower()
    for sub, tok in kw:
        if sub in low:
            return tok
    return None


def _manual_keys(courses_cell: str, kw) -> set[str]:
    keys: set[str] = set()
    for piece in (courses_cell or "").split("┋"):
        tok = _piece_to_token(piece.strip(), kw)
        if tok:
            keys.add(tok)
    return keys


def _record_keys(r: FormRecord) -> set[str]:
    keys: set[str] = set()
    for k in r.page2.ap_electives:
        keys.add(f"AP_PHYSICS:{r.page2.physics_variant}" if k == "AP_PHYSICS" else k)
    for k in r.page2.alevel_electives:
        keys.add(f"AL_MATH:{r.page2.math_variant}" if k == "AL_MATH" else k)
    return keys


def _cjk(name: str) -> str:
    return "".join(re.findall(r"[一-鿿]", name or ""))


def _load_manual() -> dict[str, set[str]]:
    """name(Chinese) → canonical key set, from the manual AP/A-level sheets."""
    wb = openpyxl.load_workbook(config.ROSTER_XLSX, read_only=True, data_only=True)
    out: dict[str, set[str]] = {}
    for sheet, kw in (("AP selection", _AP_KW), ("A-level selection", _AL_KW)):
        if sheet not in wb.sheetnames:
            continue
        ws = wb[sheet]
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i == 0:
                continue
            name = _cjk(str(row[1]) if len(row) > 1 and row[1] else "")
            if not name:
                continue
            out[name] = out.get(name, set()) | _manual_keys(
                str(row[3]) if len(row) > 3 and row[3] else "", kw
            )
    wb.close()
    return out


def verify_against_manual(pages: list[int]) -> None:
    manual = _load_manual()
    log.info("manual ground truth: %d students", len(manual))
    n_found = n_name_ok = n_exact = 0
    tp = fp = fn = 0
    for p in pages:
        cache = config.ARTIFACTS_DIR / f"record_p{p + 1}.json"
        if not cache.exists():
            log.warning("p%d: no cached record (run the pipeline first)", p + 1)
            continue
        r = FormRecord.from_json(json.loads(cache.read_text(encoding="utf-8")))
        cjk = _cjk(r.page1.matched_name) or _cjk(r.page1.raw_name)
        got = _record_keys(r)
        if cjk in manual:
            n_found += 1
            n_name_ok += 1
            want = manual[cjk]
            if want == got:
                n_exact += 1
            tp += len(got & want)
            fp += len(got - want)
            fn += len(want - got)
            mark = "OK" if want == got else "DIFF"
            log.info("p%d %s [%s] got=%s want=%s", p + 1, r.page1.matched_name, mark,
                     sorted(got), sorted(want))
        else:
            log.info("p%d %s — not in manual sheets (no comparison)", p + 1, r.page1.matched_name)
    prec = tp / (tp + fp) if (tp + fp) else 1.0
    rec = tp / (tp + fn) if (tp + fn) else 1.0
    log.info("VERIFY: %d compared, %d exact course-set; per-course precision=%.2f recall=%.2f",
             n_found, n_exact, prec, rec)
