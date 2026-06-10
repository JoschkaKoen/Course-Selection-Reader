"""Roster reader: the 3 named sheets → [RosterEntry(name, homeroom)].

Reuses eXercise's load_student_list approach (openpyxl → CSV → LLM) per sheet,
tagging homeroom, with a deterministic openpyxl 姓名-column cross-check that
also serves as the fallback when the LLM count disagrees.
"""

from __future__ import annotations

import csv
import io
import json
import logging

import openpyxl

import config
from ai_client import make_ai_client, strip_json_fences
from ai_helpers import ai_text_call
from models import RosterEntry
from prompts import build_roster_prompt

log = logging.getLogger("course_reader")


def _sheet_to_csv(ws) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    for row in ws.iter_rows(values_only=True):
        w.writerow([str(v) if v is not None else "" for v in row])
    return buf.getvalue()


def _name_column(ws) -> list[str]:
    """Deterministic: the 姓名 column (header row 1), skipping blanks."""
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []
    header = [str(c).strip() if c is not None else "" for c in rows[0]]
    name_col = None
    for i, h in enumerate(header):
        if "姓名" in h or h.lower() == "name":
            name_col = i
            break
    if name_col is None:
        name_col = 1  # 序号 | 姓名 | … → column B
    out: list[str] = []
    for r in rows[1:]:
        if name_col < len(r) and r[name_col] is not None:
            v = str(r[name_col]).strip()
            if v:
                out.append(v)
    return out


def _llm_names(csv_text: str, client, model: str, provider: str,
               max_tokens: int | None = None, thinking_tokens: int | None = 0) -> list[str]:
    raw = ai_text_call(
        client, build_roster_prompt(csv_text),
        model_id=model, provider=provider,
        max_tokens=max_tokens or 4096, thinking_tokens=thinking_tokens,
    )
    if not raw:
        return []
    try:
        data = json.loads(strip_json_fences(raw))
    except json.JSONDecodeError:
        return []
    if isinstance(data, dict):
        names = data.get("names") or data.get("students") or []
    elif isinstance(data, list):
        names = data
    else:
        names = []
    return [str(x).strip() for x in names if str(x).strip()]


def load_roster() -> list[RosterEntry]:
    """Read all 3 roster sheets. LLM read when its count matches the
    deterministic 姓名-column count; otherwise fall back to deterministic."""
    wb = openpyxl.load_workbook(config.ROSTER_XLSX, read_only=True, data_only=True)
    result = make_ai_client(config.ROSTER_MODEL)
    client = model = provider = None
    thinking, roster_max = 0, None
    if result is not None:
        client, model, provider, thinking, roster_max = result
    else:
        log.warning("roster: no API client (missing key?) — using deterministic 姓名 column")

    entries: list[RosterEntry] = []
    for sheet in config.ROSTER_SHEETS:
        if sheet not in wb.sheetnames:
            log.warning("roster sheet %r not found; available: %s", sheet, wb.sheetnames)
            continue
        ws = wb[sheet]
        homeroom = config.ROSTER_HOMEROOMS.get(sheet, sheet)
        det = _name_column(ws)
        names = det
        if client is not None:
            llm = _llm_names(_sheet_to_csv(ws), client, model, provider, roster_max, thinking)
            if not llm:
                log.warning("roster %s: LLM empty — using deterministic (%d)", sheet, len(det))
            elif len(llm) != len(det):
                log.warning(
                    "roster %s: LLM=%d vs openpyxl=%d names — using deterministic",
                    sheet, len(llm), len(det),
                )
            else:
                names = llm
        for n in names:
            entries.append(RosterEntry(name=n, homeroom=homeroom))
        log.info("roster %s (%s): %d students", sheet, homeroom, len(names))
    wb.close()
    log.info("roster total: %d students", len(entries))
    return entries
