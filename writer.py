"""Postprocess records and write the output workbook (openpyxl).

Sheets: Summary, Students (master), AP/A-level selection, AP/A-level subjects,
Review. The selection/subjects sheets mirror the user's existing formats.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from openpyxl import Workbook
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

import config
import courses
from models import FormRecord, RosterEntry

log = logging.getLogger("course_reader")

SENTINELS = {"NONAME", "UNREADABLE", "NOMATCH"}
_HEADER_FONT = Font(bold=True)
_HEADER_FILL = PatternFill("solid", fgColor="FFE9EEF3")           # soft blue-grey band
_HEADER_BORDER = Border(bottom=Side(style="thin", color="FFAAB4BE"))

_TRACK_LABEL = {"AP": "AP", "ALEVEL": "A-level"}

# Tab colours: AP = blue, A-level = green, Review = amber, others neutral.
_TAB_COLORS = {
    "Summary": "FF44528C",
    "Students": "FF5A6B7B",
    "AP selection": "FF3D6CA3",
    "AP subjects": "FF3D6CA3",
    "A-level selection": "FF2F7E55",
    "A-level subjects": "FF2F7E55",
    "Review": "FFB5793A",
}


def _track_label(t: str) -> str:
    return _TRACK_LABEL.get(t, t or "")


def _band(cell) -> None:
    """Header band: light fill + thin bottom border (keeps the cell's font)."""
    cell.fill = _HEADER_FILL
    cell.border = _HEADER_BORDER


# --- text width helpers -----------------------------------------------------
def _cell_text(value) -> str:
    """Plain text of a cell value, flattening CellRichText runs."""
    if isinstance(value, CellRichText):
        return "".join(b if isinstance(b, str) else b.text for b in value)
    return "" if value is None else str(value)


def _line_width(line: str) -> int:
    return sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in line)


def _disp_len(value) -> int:
    """Widest single line of a cell (CJK / full-width glyphs count as 2)."""
    return max((_line_width(line) for line in _cell_text(value).split("\n")), default=0)


def _colored_courses(items: list[tuple[str, str]]):
    """CellRichText: each course label in its subject colour, one per line.

    The line break is prepended to the *following* coloured run (a standalone
    whitespace-only run makes openpyxl emit a ``<t>`` without
    ``xml:space="preserve"``, which Excel flags as corrupt). None when empty.
    """
    if not items:
        return None
    blocks = [
        TextBlock(InlineFont(color=courses.color_for(key)), label if i == 0 else "\n" + label)
        for i, (label, key) in enumerate(items)
    ]
    return CellRichText(blocks)


def _row(values: list):
    """Replace empty strings with None so openpyxl never writes an empty
    ``<c t="inlineStr"/>`` cell (numbers, incl. 0, are preserved)."""
    return [None if v == "" else v for v in values]


def _autosize(ws, *, max_width: int = 55, single_line_max: int = 22,
              pad: int = 2, min_width: int = 6, header_row: int = 1) -> None:
    """Size columns and align headers.

    Width is driven by the data. A header longer than *single_line_max* only
    needs half its length (so it wraps to ≤2 lines) and the column is widened to
    fit that. Headers are vertical-centred + wrapped; multi-line data cells
    (the one-subject-per-line course cells) wrap.
    """
    for col in range(1, ws.max_column + 1):
        letter = get_column_letter(col)
        hval = ws.cell(row=header_row, column=col).value
        header_len = _disp_len(hval) if hval not in (None, "") else 0
        data_vals = [
            ws.cell(row=r, column=col).value
            for r in range(1, ws.max_row + 1)
            if r != header_row and ws.cell(row=r, column=col).value not in (None, "")
        ]
        data_max = max((_disp_len(v) for v in data_vals), default=0)
        data_multiline = any("\n" in _cell_text(v) for v in data_vals)
        header_w = header_len if header_len <= single_line_max else (header_len + 1) // 2
        width = max(min_width, min(max(data_max, header_w) + pad, max_width))
        ws.column_dimensions[letter].width = width
        ws.cell(row=header_row, column=col).alignment = Alignment(
            vertical="center", horizontal="center", wrap_text=True
        )
        if data_multiline or data_max > width:
            for r in range(1, ws.max_row + 1):
                if r == header_row:
                    continue
                cell = ws.cell(row=r, column=col)
                cell.alignment = Alignment(
                    wrap_text=True, vertical="top", horizontal=cell.alignment.horizontal
                )


# --- postprocess ------------------------------------------------------------
def _cjk(s: str) -> str:
    return "".join(re.findall(r"[一-鿿]", s or ""))


def _build_cjk_index(roster_names: list[str]) -> dict[str, str]:
    """Map a name's Chinese characters → the full roster string, but only when
    that CJK run is unique (homonyms are left out, so we never guess)."""
    by_cjk: dict[str, set[str]] = defaultdict(set)
    for n in roster_names:
        c = _cjk(n)
        if c:
            by_cjk[c].add(n)
    return {c: next(iter(s)) for c, s in by_cjk.items() if len(s) == 1}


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
    if box:
        return box
    reasons.append("track unclear and no electives ticked")
    return ""


def postprocess(records: list[FormRecord], roster: list[RosterEntry]) -> list[FormRecord]:
    roster_names = [e.name for e in roster]
    roster_set = set(roster_names)
    cjk_index = _build_cjk_index(roster_names)
    name_home = {}
    for e in roster:
        name_home.setdefault(e.name, e.homeroom)
    # Exact-CJK snap (deterministic, NOT fuzzy): when the AI's matched_name is
    # not a valid roster entry but the name it READ matches one roster name's
    # Chinese characters exactly, snap to that full roster string. Catches the
    # case where the AI read the name correctly but failed to find it in the list.
    for r in records:
        if r.page1.matched_name not in roster_set:
            snap = cjk_index.get(_cjk(r.page1.raw_name))
            if snap:
                r.page1.matched_name = snap
            elif r.page1.matched_name not in SENTINELS:
                r.page1.matched_name = "NOMATCH"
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
        seen: set[str] = set()
        r.review_reasons = [x for x in reasons if x and not (x in seen or seen.add(x))]
    return records


# --- helpers ----------------------------------------------------------------
def _display_name(r: FormRecord) -> str:
    if r.page1.matched_name not in SENTINELS:
        return r.page1.matched_name
    return r.page1.raw_name or r.page1.matched_name


def _record_items(r: FormRecord) -> list[tuple[str, str]]:
    """All ticked courses for a record as (label, key) — AP then A-level."""
    return (courses.ap_course_items(r.page2.ap_electives, r.page2.physics_variant)
            + courses.al_course_items(r.page2.alevel_electives, r.page2.math_variant))


def _ap_subjects(r: FormRecord) -> list[str]:
    return courses.ap_subject_columns_for(r.page2.ap_electives, r.page2.physics_variant)


def _al_subjects(r: FormRecord) -> list[str]:
    return courses.al_subject_columns_for(r.page2.alevel_electives, r.page2.math_variant)


def _style_header(ws, ncols: int) -> None:
    for c in range(1, ncols + 1):
        cell = ws.cell(row=1, column=c)
        cell.font = _HEADER_FONT
        _band(cell)
    ws.freeze_panes = "A2"


# --- sheets -----------------------------------------------------------------
def _summary_sheet(ws, recs: list[FormRecord]) -> None:
    ap = [r for r in recs if r.final_track == "AP"]
    al = [r for r in recs if r.final_track == "ALEVEL"]
    review = [r for r in recs if r.review_reasons]

    ws.sheet_view.showGridLines = False
    ws.merge_cells("A1:D1")
    title = ws.cell(row=1, column=1, value="选课汇总  Course Selection Summary")
    title.font = Font(bold=True, size=14)

    row = 3

    def kv(label, value, bold=False):
        nonlocal row
        ws.cell(row=row, column=1, value=label).font = Font(bold=bold)
        ws.cell(row=row, column=2, value=value).font = Font(bold=bold)
        row += 1

    kv("学生总数 Total students", len(recs), bold=True)
    kv("AP 项目", len(ap))
    kv("A-level 项目", len(al))
    kv("待复核 Needs review", len(review))
    row += 1

    def section(title_text):
        nonlocal row
        a = ws.cell(row=row, column=1, value=title_text)
        a.font = _HEADER_FONT
        _band(a)
        b = ws.cell(row=row, column=2, value="人数")
        b.font = _HEADER_FONT
        b.alignment = Alignment(horizontal="center")
        _band(b)
        row += 1

    def counts(records, cols, colmap, subj_fn):
        nonlocal row
        cnt = Counter()
        for r in records:
            for col in subj_fn(r):
                cnt[col] += 1
        for col in cols:
            nc = ws.cell(row=row, column=1, value=col)
            nc.font = Font(color=colmap.get(col, "FF000000"))
            nc.alignment = Alignment(wrap_text=True, vertical="center")
            vc = ws.cell(row=row, column=2, value=cnt.get(col, 0))
            vc.alignment = Alignment(horizontal="center")
            row += 1

    section("AP 选修课  AP electives")
    counts(ap, courses.AP_SUBJECT_COLUMNS, courses.AP_COLUMN_COLOR, _ap_subjects)
    row += 1
    section("A-level 选修课  A-level electives")
    counts(al, courses.AL_SUBJECT_COLUMNS, courses.AL_COLUMN_COLOR, _al_subjects)
    row += 1

    for j, h in enumerate(["行政班 Homeroom", "总数", "AP", "A-level"], start=1):
        c = ws.cell(row=row, column=j, value=h)
        c.font = _HEADER_FONT
        if j > 1:
            c.alignment = Alignment(horizontal="center")
        _band(c)
    row += 1
    for hr in sorted({r.homeroom for r in recs if r.homeroom}):
        hrr = [r for r in recs if r.homeroom == hr]
        ws.cell(row=row, column=1, value=hr)
        for j, v in enumerate((len(hrr),
                               sum(1 for r in hrr if r.final_track == "AP"),
                               sum(1 for r in hrr if r.final_track == "ALEVEL")), start=2):
            ws.cell(row=row, column=j, value=v).alignment = Alignment(horizontal="center")
        row += 1
    nohr = [r for r in recs if not r.homeroom]
    if nohr:
        ws.cell(row=row, column=1, value="(未匹配 unmatched)")
        ws.cell(row=row, column=2, value=len(nohr)).alignment = Alignment(horizontal="center")

    ws.column_dimensions["A"].width = 46
    ws.column_dimensions["B"].width = 9
    ws.column_dimensions["C"].width = 8
    ws.column_dimensions["D"].width = 9


def _students_sheet(ws, recs: list[FormRecord]) -> None:
    headers = ["序号", "姓名", "手写姓名", "行政班", "学号", "分层班级",
               "项目", "选修课", "选课置信度", "姓名置信度", "问题", "扫描页"]
    ws.append(headers)
    for i, r in enumerate(recs, start=1):
        ws.append(_row([
            i, r.page1.matched_name, r.page1.raw_name, r.homeroom, r.page1.student_id,
            r.page1.class_raw, _track_label(r.final_track), None,
            r.page2.confidence, r.page1.name_confidence,
            "; ".join(r.review_reasons), r.source.label,
        ]))
        ws.cell(row=ws.max_row, column=8).value = _colored_courses(_record_items(r))
    _style_header(ws, len(headers))


def _selection_sheet(ws, recs: list[FormRecord], track: str) -> None:
    headers = ["序号", "1姓名", "2学号", "3 当前分层班级", "二、选修课"]
    ws.append(headers)
    for i, r in enumerate(recs, start=1):
        items = (courses.ap_course_items(r.page2.ap_electives, r.page2.physics_variant)
                 if track == "AP"
                 else courses.al_course_items(r.page2.alevel_electives, r.page2.math_variant))
        ws.append(_row([i, _display_name(r), r.page1.student_id, r.page1.class_raw, None]))
        ws.cell(row=ws.max_row, column=5).value = _colored_courses(items)
    _style_header(ws, len(headers))


def _subjects_sheet(ws, recs: list[FormRecord], track: str) -> None:
    cols = courses.AP_SUBJECT_COLUMNS if track == "AP" else courses.AL_SUBJECT_COLUMNS
    colcolor = courses.AP_COLUMN_COLOR if track == "AP" else courses.AL_COLUMN_COLOR
    subj_fn = _ap_subjects if track == "AP" else _al_subjects
    col_names: dict[str, list[str]] = {c: [] for c in cols}
    for r in recs:
        nm = _display_name(r)
        for c in subj_fn(r):
            col_names[c].append(nm)
    for label, r in (("科目", 1), ("人数", 2)):
        cell = ws.cell(row=r, column=1, value=label)
        cell.font = _HEADER_FONT
        _band(cell)
    ws.cell(row=3, column=1, value="姓名").font = _HEADER_FONT
    for j, col in enumerate(cols, start=2):
        color = colcolor.get(col, "FF000000")
        hc = ws.cell(row=1, column=j, value=col)
        hc.font = Font(bold=True, color=color)
        _band(hc)
        cc = ws.cell(row=2, column=j, value=len(col_names[col]))
        cc.font = Font(bold=True, color=color)
        cc.alignment = Alignment(horizontal="center")
        _band(cc)
        for k, nm in enumerate(col_names[col]):
            ws.cell(row=3 + k, column=j, value=nm).font = Font(color=color)
    ws.freeze_panes = "B3"


def _review_sheet(ws, recs: list[FormRecord]) -> None:
    headers = ["复核原因", "序号", "姓名", "手写姓名", "行政班", "学号", "分层班级",
               "项目", "选修课", "选课置信度", "姓名置信度", "扫描页"]
    ws.append(headers)
    for i, r in enumerate(recs, start=1):
        ws.append(_row([
            "; ".join(r.review_reasons), i, r.page1.matched_name, r.page1.raw_name,
            r.homeroom, r.page1.student_id, r.page1.class_raw, _track_label(r.final_track),
            None, r.page2.confidence,
            r.page1.name_confidence, r.source.label,
        ]))
        ws.cell(row=ws.max_row, column=9).value = _colored_courses(_record_items(r))
    _style_header(ws, len(headers))


def write_workbook(records: list[FormRecord], roster: list[RosterEntry], out_path: Path) -> None:
    order = {e.name: i for i, e in enumerate(roster)}

    def sort_key(r: FormRecord):
        return (r.homeroom or "zz", order.get(r.page1.matched_name, 9_999), r.source.page_idx)

    recs = sorted(records, key=sort_key)
    ap = [r for r in recs if r.final_track == "AP"]
    al = [r for r in recs if r.final_track == "ALEVEL"]

    wb = Workbook()
    _summary_sheet(wb.active, recs)
    wb.active.title = "Summary"
    _students_sheet(wb.create_sheet("Students"), recs)
    _selection_sheet(wb.create_sheet("AP selection"), ap, "AP")
    _selection_sheet(wb.create_sheet("A-level selection"), al, "ALEVEL")
    _subjects_sheet(wb.create_sheet("AP subjects"), ap, "AP")
    _subjects_sheet(wb.create_sheet("A-level subjects"), al, "ALEVEL")
    _review_sheet(wb.create_sheet("Review"), [r for r in recs if r.review_reasons])

    # auto-size the data sheets (Summary is hand-laid)
    for name in ("Students", "AP selection", "A-level selection",
                 "AP subjects", "A-level subjects", "Review"):
        _autosize(wb[name])
    # filterable per-student tables
    for name in ("Students", "AP selection", "A-level selection", "Review"):
        ws = wb[name]
        ws.auto_filter.ref = f"A1:{get_column_letter(ws.max_column)}{ws.max_row}"
    for name, color in _TAB_COLORS.items():
        if name in wb.sheetnames:
            wb[name].sheet_properties.tabColor = color

    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_path)
    log.info(
        "wrote %s — %d students (%d AP, %d A-level, %d review)",
        out_path.name, len(recs), len(ap), len(al),
        sum(1 for r in recs if r.review_reasons),
    )
