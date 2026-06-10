"""Prompt texts — adapted from eXercise's student_names.md (WITH_ROSTER) and
read_student_list.md, plus a page-2 elective-extraction prompt for this form.
"""

from __future__ import annotations

# --- Roster reading (CSV → names) -------------------------------------------
_ROSTER_READ = """Extract every student name from the spreadsheet rows below.

Skip:
- Header rows (e.g. "序号", "姓名", "性别", "Name", "学生").
- Blank rows.
- Footer / non-student rows (totals, page numbers, teacher names like "X+Y").

Keep each student's name EXACTLY as written, including any romanization in the
same cell (e.g. "张涵钰 Zhang Hanyu"). If a name appears more than once, emit
each occurrence.

Return JSON only: {"names": [<str>, <str>, ...]}, one per student, in order.

Rows:
{{CSV}}"""


def build_roster_prompt(csv_text: str) -> str:
    return _ROSTER_READ.replace("{{CSV}}", csv_text)


# --- Page 1: identity + track + AI roster match -----------------------------
_PAGE1 = """This image is PAGE 1 of a Chinese high-school course-selection form
(宁外国际部 2025级 高一学生选课意向调查表). Extract the student's identity and project choice as JSON.

The printed form contains these two sections (handwriting is added by the student):

第一部分：学生基本信息
1 姓名 ____________
2 学号 ____________
3 当前分层班级 ____________

第二部分：项目选择
请在下述两项中选择其一，并进入对应项目的选课部分。
□ AP 项目（进入第三部分）
□ Alevel 项目（进入第四部分）

Notes:
- 第一部分 sits about 60-78% down the page, BELOW a long printed preamble/checklist —
  NOT at the very top. Read the handwritten 1姓名 (Chinese name), 2学号 (digits),
  3当前分层班级 (a short code such as 2, P1, EMP1, 2804 — copy verbatim).
- 第二部分: exactly one of the two boxes is normally marked — by a tick, a cross, or a
  hand-drawn circle/loop on or around it. The box for □ AP 项目 → track "AP"; the box
  for □ Alevel 项目 → track "ALEVEL". If neither/both are marked or it is unclear → "UNCLEAR".
- IGNORE any handwritten notes scribbled in the page margins — take the name ONLY from
  the 1姓名 field.

Match the handwritten name to this official roster and return the matching entry spelled
EXACTLY as it appears here (copy the whole line, including any romanization):
{{ROSTER}}

Return ONLY a JSON object with exactly these keys:
{"matched_name": "<exact roster name>", "raw_name": "<name as written>", "track": "AP|ALEVEL|UNCLEAR", "student_id": "<digits or empty>", "class_raw": "<verbatim or empty>", "name_confidence": <integer 0-5>}

Prefer a sentinel for matched_name over guessing a roster name you are unsure of:
- "NONAME": no handwritten name is visible.
- "UNREADABLE": a name is visible but you cannot read it confidently.
- "NOMATCH": you can read the name but it is not in the roster.
name_confidence: your certainty matched_name is correct (0 = guess, 5 = certain)."""


def build_page1_prompt(roster_str: str) -> str:
    return _PAGE1.replace("{{ROSTER}}", roster_str)


# --- Page 2: elective extraction --------------------------------------------
PAGE2_PROMPT = """This image is PAGE 2 of a Chinese high-school course-selection form. It
contains TWO elective lists, each ending every line with a checkbox □. Report which boxes
the student marked, as JSON.

The printed layout is EXACTLY as follows (each □ is a checkbox the student may mark):

第三部分 — AP 项目选课
二、选修课
序号  课程名称   选课（√）
1 AP Physics 物理（请在下方具体课程中单选）
    — Physics 1 □
    — Physics 1 + 2 □
2 AP Chemistry 化学 □
3 AP Computer Science Principles (AP CSP) 计算机科学原理 □
4 AP Micro Economics 微观经济 □
5 AP Human Geography 人文地理 □
6 AP 2D Art 艺术 □
7 French 法语 □
8 Japanese 日语 □
9 AP Psychology 心理 □
10 AP Macroeconomics 宏观经济 □（AP微观经济已考且分数达到4分及以上的同学可选该学科）

第四部分 — Alevel 项目选课
二、选修课
序号  课程名称     选课（√）
1 Mathematics 数学 +高数（必选，请在下方具体课程中根据学科能力进行单选）
    — Alevel Math + AS Further Math □
    — Alevel Math □
2 AS Physics 物理 □
3 AS Chemistry 化学 □
4 AS Biology 生物 □
5 AS Computer Science 计算机科学 □
6 AS Economics 经济 □
说明：选择Alevel Math +AS Further Math的同学需要和学科老师确认，学科老师签字后生效。数学教师签字__________

Map each line's checkbox to a canonical key, and include the key ONLY if that box is marked:
  AP list:   1 AP Physics → AP_PHYSICS (then physics_variant: PHYSICS_1 if the "Physics 1"
             sub-box is marked, PHYSICS_1_2 if the "Physics 1 + 2" sub-box is marked),
             2 → AP_CHEMISTRY, 3 → AP_CSP, 4 → AP_MICRO_ECON, 5 → AP_HUMAN_GEO,
             6 → AP_2D_ART, 7 → FRENCH, 8 → JAPANESE, 9 → AP_PSYCHOLOGY, 10 → AP_MACRO_ECON
  A-level:   1 Mathematics → AL_MATH (then math_variant: MATH_FURTHER if "Alevel Math + AS
             Further Math" is marked, MATH if "Alevel Math" is marked),
             2 → AL_PHYSICS, 3 → AL_CHEMISTRY, 4 → AL_BIOLOGY, 5 → AL_CS, 6 → AL_ECONOMICS

How to read the marks (IMPORTANT):
- A box counts as marked ONLY if it has a clear handwritten mark (✓, ✗, filled in, or a
  hand-drawn loop on/through it). An EMPTY box is NOT selected.
- Marks are often sloppy and a single ✓ may overhang into the row above or below. Assign
  each mark to the checkbox on ITS OWN line — the box immediately after that line's course
  name. A ✓ drawn to the right of, or slightly below, a box still belongs to that box, not
  the next course down.
- Go line by line, item 1 → 10 (AP) and 1 → 6 (A-level), and decide each box independently.
- Normally a student fills ONLY ONE list (their chosen track). List ONLY ticked keys.
- physics_variant = NONE unless AP_PHYSICS is ticked; math_variant = NONE unless AL_MATH is ticked.
- further_math_signed: true only if the 数学教师签字 line carries a handwritten signature.
- confidence: integer 0-5 — your certainty you read every box correctly (lower it if any mark is ambiguous).
- problem: short note on anything ambiguous (e.g. "mark between items 4 and 5",
  "both lists ticked"); empty string if none.

Return ONLY a JSON object with exactly these keys:
{"ap_electives": [<keys>], "physics_variant": "PHYSICS_1|PHYSICS_1_2|NONE", "alevel_electives": [<keys>], "math_variant": "MATH|MATH_FURTHER|NONE", "further_math_signed": false, "confidence": <0-5>, "problem": ""}"""
