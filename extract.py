"""Per-form extraction with qwen3.7-plus.

page1_identity — full page-1 image + roster → AI name match + track + id + class.
page2_electives — page-2 image(s) → ticked electives + variants + signature flag.
"""

from __future__ import annotations

import json
import logging

from ai_client import strip_json_fences
from ai_helpers import ai_image_call
from models import Page1Info, Page2Electives
from prompts import PAGE2_PROMPT, build_page1_prompt

log = logging.getLogger("course_reader")

_SENTINELS = {"NONAME", "UNREADABLE", "NOMATCH"}


def _parse(raw: str):
    if not raw:
        return None
    try:
        return json.loads(strip_json_fences(raw))
    except (json.JSONDecodeError, ValueError):
        return None


def page1_identity(client, model: str, provider: str, page1_b64: str,
                   roster_names: list[str], thinking_tokens: int | None = 0,
                   max_tokens: int | None = None) -> Page1Info:
    roster_str = "\n".join(f"  - {n}" for n in roster_names)
    prompt = build_page1_prompt(roster_str)
    raw = ai_image_call(
        client, page1_b64, prompt,
        model_id=model, provider=provider,
        max_tokens=max_tokens or 512, thinking_tokens=thinking_tokens,
    )
    data = _parse(raw)
    if data is None:
        return Page1Info(matched_name="UNREADABLE", raw_name="", track="UNCLEAR", name_confidence=0)
    info = Page1Info.from_dict(data)
    # Exact set-membership guard (NOT fuzzy): a non-sentinel name must be in the roster.
    if info.matched_name not in _SENTINELS and info.matched_name not in set(roster_names):
        info.matched_name = "NOMATCH"
    return info


def page2_electives(client, model: str, provider: str, image_b64s,
                    thinking_tokens: int | None = 0, max_tokens: int | None = None) -> Page2Electives:
    """Extract electives from page 2. *image_b64s* is one b64 (the full page-2
    half) or a list (region crops, used by the low-confidence fallback)."""
    raw = ai_image_call(
        client, image_b64s, PAGE2_PROMPT,
        model_id=model, provider=provider,
        max_tokens=max_tokens or 1500, thinking_tokens=thinking_tokens,
    )
    data = _parse(raw)
    if data is None:
        return Page2Electives(confidence=0, problem="page-2 extraction returned no JSON")
    el = Page2Electives.from_dict(data)
    _validate(el)
    return el


def _validate(el: Page2Electives) -> None:
    problems = [el.problem] if el.problem else []
    if "AP_PHYSICS" in el.ap_electives and el.physics_variant == "NONE":
        problems.append("AP Physics ticked but no Physics 1 / 1+2 variant")
        el.confidence = min(el.confidence, 2)
    if "AP_PHYSICS" not in el.ap_electives:
        el.physics_variant = "NONE"
    if "AL_MATH" in el.alevel_electives and el.math_variant == "NONE":
        problems.append("A-level Math ticked but no Math variant")
        el.confidence = min(el.confidence, 2)
    if "AL_MATH" not in el.alevel_electives:
        el.math_variant = "NONE"
    if el.math_variant == "MATH_FURTHER" and not el.further_math_signed:
        problems.append("Further Math chosen but 数学教师签字 not signed")
    # dedupe, preserving order
    seen: set[str] = set()
    deduped: list[str] = []
    for p in problems:
        if p and p not in seen:
            seen.add(p)
            deduped.append(p)
    el.problem = "; ".join(deduped)
