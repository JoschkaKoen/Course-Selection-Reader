"""Canonical course schema + display-label maps.

Two label styles, both derived from the template, matching the user's existing
sheets:
  * NUMBERED — used in the per-student "AP selection" / "A-level selection"
    sheets (courses joined by "┋").
  * PLAIN columns — used as headers in the per-subject "AP subjects" /
    "A-level subjects" sheets (AP Physics split into Physics 1 / Physics 1+2).

The vision model emits the canonical keys below; this module maps keys → the
exact output strings, so the model's vocabulary stays terse and stable while
the spreadsheet labels live in one place.
"""

from __future__ import annotations

# --- Canonical keys (the model's vocabulary) --------------------------------
AP_KEYS = [
    "AP_PHYSICS", "AP_CHEMISTRY", "AP_CSP", "AP_MICRO_ECON", "AP_HUMAN_GEO",
    "AP_2D_ART", "FRENCH", "JAPANESE", "AP_PSYCHOLOGY", "AP_MACRO_ECON",
]
AL_KEYS = ["AL_MATH", "AL_PHYSICS", "AL_CHEMISTRY", "AL_BIOLOGY", "AL_CS", "AL_ECONOMICS"]

AP_KEYS_SET = set(AP_KEYS)
AL_KEYS_SET = set(AL_KEYS)

PHYSICS_VARIANTS = {"PHYSICS_1", "PHYSICS_1_2", "NONE"}
MATH_VARIANTS = {"MATH", "MATH_FURTHER", "NONE"}

# --- Numbered labels (selection sheets) -------------------------------------
AP_NUMBERED = {
    "AP_CHEMISTRY": "2 AP Chemistry 化学",
    "AP_CSP": "3 AP Computer Science Principles (AP CSP) 计算机科学原理",
    "AP_MICRO_ECON": "4 AP Micro Economics 微观经济",
    "AP_HUMAN_GEO": "5 AP Human Geography 人文地理",
    "AP_2D_ART": "6 AP 2D Art 艺术",
    "FRENCH": "7 French 法语",
    "JAPANESE": "8 Japanese 日语",
    "AP_PSYCHOLOGY": "9 AP Psychology 心理",
    "AP_MACRO_ECON": "10 AP Macroeconomics 宏观经济",
}
AP_PHYSICS_NUMBERED = {"PHYSICS_1": "1 Physics 1", "PHYSICS_1_2": "1 Physics 1+2"}

AL_NUMBERED = {
    "AL_PHYSICS": "2 AS Physics 物理",
    "AL_CHEMISTRY": "3 AS Chemistry 化学",
    "AL_BIOLOGY": "4 AS Biology 生物",
    "AL_CS": "5 AS Computer Science 计算机科学",
    "AL_ECONOMICS": "6 AS Economics 经济",
}
AL_MATH_NUMBERED = {"MATH": "— Alevel Math", "MATH_FURTHER": "— Alevel Math + AS Further Math"}

# --- Plain subject-column headers (subjects sheets) -------------------------
AP_SUBJECT_COLUMNS = [
    "Physics 1", "Physics 1+2",
    "AP Chemistry 化学",
    "AP Computer Science Principles (AP CSP) 计算机科学原理",
    "AP Micro Economics 微观经济",
    "AP Human Geography 人文地理",
    "AP 2D Art 艺术",
    "French 法语",
    "Japanese 日语",
    "AP Psychology 心理",
    "AP Macroeconomics 宏观经济",
]
AL_SUBJECT_COLUMNS = [
    "Alevel Math", "Alevel Math + AS Further Math",
    "AS Physics 物理",
    "AS Chemistry 化学",
    "AS Biology 生物",
    "AS Computer Science 计算机科学",
    "AS Economics 经济",
]

# key → subject-column (non-Physics/Math, which are handled by their variant)
AP_KEY_TO_COLUMN = {
    "AP_CHEMISTRY": "AP Chemistry 化学",
    "AP_CSP": "AP Computer Science Principles (AP CSP) 计算机科学原理",
    "AP_MICRO_ECON": "AP Micro Economics 微观经济",
    "AP_HUMAN_GEO": "AP Human Geography 人文地理",
    "AP_2D_ART": "AP 2D Art 艺术",
    "FRENCH": "French 法语",
    "JAPANESE": "Japanese 日语",
    "AP_PSYCHOLOGY": "AP Psychology 心理",
    "AP_MACRO_ECON": "AP Macroeconomics 宏观经济",
}
AL_KEY_TO_COLUMN = {
    "AL_PHYSICS": "AS Physics 物理",
    "AL_CHEMISTRY": "AS Chemistry 化学",
    "AL_BIOLOGY": "AS Biology 生物",
    "AL_CS": "AS Computer Science 计算机科学",
    "AL_ECONOMICS": "AS Economics 经济",
}

COURSE_JOIN = "┋"


# --- Helpers ----------------------------------------------------------------
def ap_course_labels(electives, physics_variant: str) -> list[str]:
    """Numbered AP course labels for one student, in schema order (Physics first)."""
    out: list[str] = []
    if "AP_PHYSICS" in electives:
        out.append(AP_PHYSICS_NUMBERED.get(physics_variant, "1 AP Physics 物理 (variant?)"))
    for k in AP_KEYS:
        if k != "AP_PHYSICS" and k in electives:
            out.append(AP_NUMBERED[k])
    return out


def al_course_labels(electives, math_variant: str) -> list[str]:
    """Numbered A-level course labels for one student, in schema order (Math first)."""
    out: list[str] = []
    if "AL_MATH" in electives:
        out.append(AL_MATH_NUMBERED.get(math_variant, "— Alevel Math (variant?)"))
    for k in AL_KEYS:
        if k != "AL_MATH" and k in electives:
            out.append(AL_NUMBERED[k])
    return out


# --- Per-subject font colors (ARGB) -----------------------------------------
# Each subject gets its own colour, reused everywhere it appears (subjects-sheet
# column + the coloured segments inside a student's joined course cell). AP and
# A-level never share a cell, so analogous disciplines may reuse a hue.
SUBJECT_COLOR = {
    "AP_PHYSICS":    "FF3D6CA3",  # steel blue
    "AP_CHEMISTRY":  "FFB24A41",  # brick
    "AP_CSP":        "FF3F8159",  # pine green
    "AP_MICRO_ECON": "FF7E5BA6",  # amethyst
    "AP_HUMAN_GEO":  "FF8B6A3E",  # bronze
    "AP_2D_ART":     "FFB45685",  # mauve
    "FRENCH":        "FF2E8B86",  # teal
    "JAPANESE":      "FFA63E66",  # raspberry
    "AP_PSYCHOLOGY": "FFC2772F",  # ochre
    "AP_MACRO_ECON": "FF44528C",  # indigo
    "AL_MATH":       "FF2F7E55",  # emerald
    "AL_PHYSICS":    "FF466F9C",  # denim
    "AL_CHEMISTRY":  "FFA64C50",  # rosewood
    "AL_BIOLOGY":    "FF5E924E",  # leaf
    "AL_CS":         "FF6E5BA0",  # slate violet
    "AL_ECONOMICS":  "FFA8772F",  # amber
}


def color_for(key: str) -> str:
    return SUBJECT_COLOR.get(key, "FF000000")


# subjects-sheet column header → colour (Physics/Math variants share their base colour)
AP_COLUMN_COLOR = {"Physics 1": SUBJECT_COLOR["AP_PHYSICS"], "Physics 1+2": SUBJECT_COLOR["AP_PHYSICS"]}
for _k, _col in AP_KEY_TO_COLUMN.items():
    AP_COLUMN_COLOR[_col] = SUBJECT_COLOR[_k]
AL_COLUMN_COLOR = {
    "Alevel Math": SUBJECT_COLOR["AL_MATH"],
    "Alevel Math + AS Further Math": SUBJECT_COLOR["AL_MATH"],
}
for _k, _col in AL_KEY_TO_COLUMN.items():
    AL_COLUMN_COLOR[_col] = SUBJECT_COLOR[_k]


def ap_course_items(electives, physics_variant: str) -> list[tuple[str, str]]:
    """(numbered label, canonical key) per ticked AP course, in schema order."""
    items: list[tuple[str, str]] = []
    if "AP_PHYSICS" in electives:
        items.append((AP_PHYSICS_NUMBERED.get(physics_variant, "1 AP Physics 物理 (variant?)"), "AP_PHYSICS"))
    for k in AP_KEYS:
        if k != "AP_PHYSICS" and k in electives:
            items.append((AP_NUMBERED[k], k))
    return items


def al_course_items(electives, math_variant: str) -> list[tuple[str, str]]:
    """(numbered label, canonical key) per ticked A-level course, in schema order."""
    items: list[tuple[str, str]] = []
    if "AL_MATH" in electives:
        items.append((AL_MATH_NUMBERED.get(math_variant, "— Alevel Math (variant?)"), "AL_MATH"))
    for k in AL_KEYS:
        if k != "AL_MATH" and k in electives:
            items.append((AL_NUMBERED[k], k))
    return items


def ap_subject_columns_for(electives, physics_variant: str) -> list[str]:
    """Which AP subject-columns this student's selections populate."""
    cols: list[str] = []
    if "AP_PHYSICS" in electives:
        if physics_variant == "PHYSICS_1":
            cols.append("Physics 1")
        elif physics_variant == "PHYSICS_1_2":
            cols.append("Physics 1+2")
    for k, col in AP_KEY_TO_COLUMN.items():
        if k in electives:
            cols.append(col)
    return cols


def al_subject_columns_for(electives, math_variant: str) -> list[str]:
    """Which A-level subject-columns this student's selections populate."""
    cols: list[str] = []
    if "AL_MATH" in electives:
        if math_variant == "MATH":
            cols.append("Alevel Math")
        elif math_variant == "MATH_FURTHER":
            cols.append("Alevel Math + AS Further Math")
    for k, col in AL_KEY_TO_COLUMN.items():
        if k in electives:
            cols.append(col)
    return cols
