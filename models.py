"""Dataclasses for the pipeline + JSON (de)serialization for the resume cache."""

from __future__ import annotations

from dataclasses import dataclass, field

import courses


def _as_int(v, default: int = 0) -> int:
    try:
        return int(round(float(v)))
    except (TypeError, ValueError):
        return default


@dataclass
class RosterEntry:
    name: str       # exact roster string (may include romanization, e.g. "张涵钰 Zhang Hanyu")
    homeroom: str   # A2801 / A2802 / A2803


@dataclass
class FormSource:
    page_idx: int   # 0-based page index in first page.pdf (one student per page)

    @property
    def page_no(self) -> int:
        return self.page_idx + 1

    @property
    def label(self) -> str:
        return f"p{self.page_idx + 1}"


@dataclass
class Page1Info:
    """Identity + track read from form page 1 (left half), with AI roster match."""
    matched_name: str = "NONAME"   # exact roster name, or NONAME/UNREADABLE/NOMATCH
    raw_name: str = ""             # handwritten name as written
    track: str = "UNCLEAR"         # AP | ALEVEL | UNCLEAR
    student_id: str = ""
    class_raw: str = ""            # 当前分层班级 verbatim (P1, EMP1, 2804, …)
    name_confidence: int = 0       # 0-5

    @classmethod
    def from_dict(cls, d: dict) -> "Page1Info":
        track = str(d.get("track") or "UNCLEAR").strip().upper()
        if track not in ("AP", "ALEVEL", "UNCLEAR"):
            track = "UNCLEAR"
        return cls(
            matched_name=str(d.get("matched_name") or "NONAME").strip() or "NONAME",
            raw_name=str(d.get("raw_name") or "").strip(),
            track=track,
            student_id=str(d.get("student_id") or "").strip(),
            class_raw=str(d.get("class_raw") or "").strip(),
            name_confidence=_as_int(d.get("name_confidence"), 0),
        )


@dataclass
class Page2Electives:
    """Elective selections read from form page 2 (right half)."""
    ap_electives: list = field(default_factory=list)
    physics_variant: str = "NONE"      # PHYSICS_1 | PHYSICS_1_2 | NONE
    alevel_electives: list = field(default_factory=list)
    math_variant: str = "NONE"         # MATH | MATH_FURTHER | NONE
    further_math_signed: bool = False
    confidence: int = 0                # 0-5
    problem: str = ""

    @classmethod
    def from_dict(cls, d: dict) -> "Page2Electives":
        ap = [k for k in (d.get("ap_electives") or []) if k in courses.AP_KEYS_SET]
        al = [k for k in (d.get("alevel_electives") or []) if k in courses.AL_KEYS_SET]
        pv = str(d.get("physics_variant") or "NONE").strip().upper()
        if pv not in courses.PHYSICS_VARIANTS:
            pv = "NONE"
        mv = str(d.get("math_variant") or "NONE").strip().upper()
        if mv not in courses.MATH_VARIANTS:
            mv = "NONE"
        return cls(
            ap_electives=ap,
            physics_variant=pv,
            alevel_electives=al,
            math_variant=mv,
            further_math_signed=bool(d.get("further_math_signed")),
            confidence=_as_int(d.get("confidence"), 0),
            problem=str(d.get("problem") or "").strip(),
        )


@dataclass
class FormRecord:
    source: FormSource
    page1: Page1Info
    page2: Page2Electives
    homeroom: str = ""              # resolved from the matched roster entry
    final_track: str = ""          # AP | ALEVEL (resolved in postprocess) | "" if unresolved
    review_reasons: list = field(default_factory=list)
    crop_files: list = field(default_factory=list)

    # --- resume cache serialization ---
    def to_json(self) -> dict:
        return {
            "page_idx": self.source.page_idx,
            "page1": self.page1.__dict__,
            "page2": self.page2.__dict__,
            "homeroom": self.homeroom,
            "final_track": self.final_track,
            "review_reasons": self.review_reasons,
            "crop_files": self.crop_files,
        }

    @classmethod
    def from_json(cls, d: dict) -> "FormRecord":
        return cls(
            source=FormSource(page_idx=int(d["page_idx"])),
            page1=Page1Info(**d["page1"]),
            page2=Page2Electives(**d["page2"]),
            homeroom=d.get("homeroom", ""),
            final_track=d.get("final_track", ""),
            review_reasons=list(d.get("review_reasons", [])),
            crop_files=list(d.get("crop_files", [])),
        )
