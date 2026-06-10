"""Postprocess records and write the 6-sheet output workbook (openpyxl).

Sheets: Students (master), AP selection, A-level selection, AP subjects,
A-level subjects, Review. Mirrors the user's existing sheet formats.
"""

from __future__ import annotations

import logging
from collections import Counter
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font

import config
import courses
from models import FormRecord, RosterEntry

log = logging.getLogger("course_reader")

SENTINELS = {"NONAME", "UNREADABLE", "NOMATCH"}
_HEADER_FONT = Font(bold=True)


# --- postprocess ------------------------------------------------------------
def _resolve_track(p1, p2, reasons: list[str]) -> str:
    ap, al = bool(p2.ap_electives), bool(p2.alevel_electives)
    elective_track = "AP" if (ap and not al) else "ALEVEL" if (al and not ap) else None
    box = p1.track if p1.track in ("AP", "ALEVEL") else None
    if elective_track:
        if box and box != elective_track:
            reasons.append(f"track box={box} but {elective_track} electives ticked")
        return elective_track
    if ap and al:
        reasons.append("both AP and A-level electives ticked")
        return box or ""
    # nothing ticked
    if box:
        return box
    reasons.append("track unclear and no electives ticked")
    return ""


def postprocess(records: list[FormRecord], roster: list[RosterEntry]) -> list[FormRecord]:
    name_home = {}
    for e in roster:
        name_home.setdefault(e.name, e.homeroom)
    matched_counts = Counter(
        r.page1.matched_name for r in records if r.page1.matched_name not in SENTINELS
    )
    for r in records:
        reasons: list[str] = []
        r.homeroom = name_home.get(r.page1.matched_name, "")
        r.final_track = _resolve_track(r.page1, r.page2, reasons)
        if r.page1.matched_name in SENTINELS:
            reasons.append(f"name {r.page1.matched_name}")
        elif matched_counts.get(r.page1.matched_name, 0) > 1:
            reasons.append("duplicate match")
        if r.page2.problem:
            reasons.append(r.page2.problem)
        if r.page2.confidence <= config.LOW_CONFIDENCE:
            reasons.append(f"low elective confidence ({r.page2.confidence})")
        if r.page1.name_confidence <= config.LOW_CONFIDENCE:
            reasons.append(f"low name confidence ({r.page1.name_confidence})")
        # dedupe
        seen: set[str] = set()
        r.review_reasons = [x for x in reasons if x and not (x in seen or seen.add(x))]
    return records


# --- helpers ----------------------------------------------------------------
def _display_name(r: FormRecord) -> str:
    if r.page1.matched_name not in SENTINELS:
        return r.page1.matched_name
    return r.page1.raw_name or r.page1.matched_name


def _ap_courses(r: FormRecord) -> list[str]:
    return courses.ap_course_labels(r.page2.ap_electives, r.page2.physics_variant)


def _al_courses(r: FormRecord) -> list[str]:
    return courses.al_course_labels(r.page2.alevel_electives, r.page2.math_variant)


def _style_header(ws, ncols: int) -> None:
    for c in range(1, ncols + 1):
        ws.cell(row=1, column=c).font = _HEADER_FONT
    ws.freeze_panes = "A2"


# --- sheets -----------------------------------------------------------------
def _students_sheet(ws, recs: list[FormRecord]) -> None:
    headers = ["序号", "姓名(matched)", "raw_name", "homeroom", "当前分层班级",
               "track", "courses", "elec_conf", "name_conf", "problem", "source", "crops"]
    ws.append(headers)
    for i, r in enumerate(recs, start=1):
        all_courses = _ap_courses(r) + _al_courses(r)
        ws.append([
            i, r.page1.matched_name, r.page1.raw_name, r.homeroom, r.page1.class_raw,
            r.final_track, courses.COURSE_JOIN.join(all_courses),
            r.page2.confidence, r.page1.name_confidence,
            "; ".join(r.review_reasons), r.source.label, ", ".join(r.crop_files),
        ])
    _style_header(ws, len(headers))


def _selection_sheet(ws, recs: list[FormRecord], track: str) -> None:
    headers = ["序号", "1姓名", "3 当前分层班级", "二、选修课"]
    ws.append(headers)
    for i, r in enumerate(recs, start=1):
        labels = _ap_courses(r) if track == "AP" else _al_courses(r)
        ws.append([i, _display_name(r), r.page1.class_raw, courses.COURSE_JOIN.join(labels)])
    _style_header(ws, len(headers))


def _subjects_sheet(ws, recs: list[FormRecord], track: str) -> None:
    cols = courses.AP_SUBJECT_COLUMNS if track == "AP" else courses.AL_SUBJECT_COLUMNS
    col_names: dict[str, list[str]] = {c: [] for c in cols}
    for r in recs:
        if track == "AP":
            sel = courses.ap_subject_columns_for(r.page2.ap_electives, r.page2.physics_variant)
        else:
            sel = courses.al_subject_columns_for(r.page2.alevel_electives, r.page2.math_variant)
        nm = _display_name(r)
        for c in sel:
            col_names[c].append(nm)
    ws.cell(row=1, column=1, value="科目").font = _HEADER_FONT
    ws.cell(row=2, column=1, value="姓名").font = _HEADER_FONT
    for j, col in enumerate(cols, start=2):
        ws.cell(row=1, column=j, value=col).font = _HEADER_FONT
        for k, nm in enumerate(col_names[col]):
            ws.cell(row=2 + k, column=j, value=nm)
    ws.freeze_panes = "B2"


def _review_sheet(ws, recs: list[FormRecord]) -> None:
    headers = ["reason", "序号", "姓名(matched)", "raw_name", "homeroom", "当前分层班级",
               "track", "courses", "elec_conf", "name_conf", "source", "crops"]
    ws.append(headers)
    for i, r in enumerate(recs, start=1):
        all_courses = _ap_courses(r) + _al_courses(r)
        ws.append([
            "; ".join(r.review_reasons), i, r.page1.matched_name, r.page1.raw_name,
            r.homeroom, r.page1.class_raw, r.final_track,
            courses.COURSE_JOIN.join(all_courses), r.page2.confidence,
            r.page1.name_confidence, r.source.label, ", ".join(r.crop_files),
        ])
    _style_header(ws, len(headers))


def write_workbook(records: list[FormRecord], roster: list[RosterEntry], out_path: Path) -> None:
    order = {e.name: i for i, e in enumerate(roster)}

    def sort_key(r: FormRecord):
        return (r.homeroom or "zz", order.get(r.page1.matched_name, 9_999), r.source.page_idx)

    recs = sorted(records, key=sort_key)
    ap = [r for r in recs if r.final_track == "AP"]
    al = [r for r in recs if r.final_track == "ALEVEL"]

    wb = Workbook()
    _students_sheet(wb.active, recs)
    wb.active.title = "Students"
    _selection_sheet(wb.create_sheet("AP selection"), ap, "AP")
    _selection_sheet(wb.create_sheet("A-level selection"), al, "ALEVEL")
    _subjects_sheet(wb.create_sheet("AP subjects"), ap, "AP")
    _subjects_sheet(wb.create_sheet("A-level subjects"), al, "ALEVEL")
    _review_sheet(wb.create_sheet("Review"), [r for r in recs if r.review_reasons])

    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_path)
    log.info(
        "wrote %s — %d students (%d AP, %d A-level, %d review)",
        out_path.name, len(recs), len(ap), len(al),
        sum(1 for r in recs if r.review_reasons),
    )
