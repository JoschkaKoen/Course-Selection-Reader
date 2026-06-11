"""Configuration.

Loads ``default.env`` (committed, non-secret defaults) first, then ``.env``
(gitignored secrets + local overrides) which wins — mirroring the eXercise
project's env layering. Every tunable below is overridable from either file.
"""

from __future__ import annotations

import os
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # dotenv may be absent before the venv is installed
    def load_dotenv(*_a, **_k):  # type: ignore
        return False

PROJECT_DIR = Path(__file__).resolve().parent
# default.env: defaults, do NOT override anything already in the real environment.
load_dotenv(PROJECT_DIR / "default.env", override=False)
# .env: secrets + overrides, applied on top.
load_dotenv(PROJECT_DIR / ".env", override=True)


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return default


# --- Inputs -----------------------------------------------------------------
INPUT_DIR = PROJECT_DIR / "input files"
FIRST_PAGE_PDF = INPUT_DIR / "first page_all.pdf"
ROSTER_XLSX = INPUT_DIR / "Namelist and course selection.xlsx"
# The three roster sheets, in homeroom order (note the space in the first name).
ROSTER_SHEETS = ["A2801 新", "A2802新", "A2803新"]
ROSTER_HOMEROOMS = {"A2801 新": "A2801", "A2802新": "A2802", "A2803新": "A2803"}

# --- Outputs ----------------------------------------------------------------
OUT_XLSX = PROJECT_DIR / "Course selections (extracted).xlsx"
ARTIFACTS_DIR = PROJECT_DIR / "artifacts"
DEBUG_CROPS_DIR = ARTIFACTS_DIR / "debug_crops"

# --- Models (specs may carry ", <thinking_tokens>[, <max_output_tokens>]") ---
EXTRACT_MODEL = os.getenv("EXTRACT_MODEL", "qwen3.7-plus, 1024")
MATCH_MODEL = os.getenv("MATCH_MODEL", "qwen3.7-plus, 0")
ROSTER_MODEL = os.getenv("ROSTER_MODEL", "qwen3.7-plus, 0")

# --- Rendering --------------------------------------------------------------
DPI = _int("DPI", 300)
PAGE1_LONG_EDGE = _int("PAGE1_LONG_EDGE", 2200)
PAGE2_LONG_EDGE = _int("PAGE2_LONG_EDGE", 3000)
JPEG_QUALITY = _int("JPEG_QUALITY", 90)
GUTTER_SEARCH_FRAC = _float("GUTTER_SEARCH_FRAC", 0.06)
GUTTER_OVERLAP_FRAC = _float("GUTTER_OVERLAP_FRAC", 0.015)

# --- Behaviour --------------------------------------------------------------
MAX_WORKERS = _int("MAX_WORKERS", 5)
LOW_CONFIDENCE = _int("LOW_CONFIDENCE", 2)
