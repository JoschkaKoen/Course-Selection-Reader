"""PDF rasterization, gutter-aware left/right split, downscale → JPEG/base64.

Each A3 page of `first page.pdf` is ONE student: the left half is form page 1
(name + track choice), the right half is form page 2 (the elective lists).
"""

from __future__ import annotations

import logging
from pathlib import Path

import fitz  # PyMuPDF
import numpy as np
from PIL import Image

import config
from ai_helpers import page_to_jpeg_b64

log = logging.getLogger("course_reader")


def page_count(pdf_path: Path) -> int:
    with fitz.open(str(pdf_path)) as d:
        return d.page_count


def render_page(pdf_path: Path, page_idx: int, dpi: int = config.DPI) -> np.ndarray:
    """Render one PDF page to an upright grayscale array (fitz honors /Rotate)."""
    with fitz.open(str(pdf_path)) as d:
        pix = d[page_idx].get_pixmap(dpi=dpi, colorspace=fitz.csGRAY)
    pil = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    return np.asarray(pil)


def split_left_right(
    page_gray: np.ndarray,
    search_frac: float = config.GUTTER_SEARCH_FRAC,
    overlap_frac: float = config.GUTTER_OVERLAP_FRAC,
) -> tuple[np.ndarray, np.ndarray]:
    """Split an A3 page into (left=page1, right=page2) at the central gutter.

    Cuts at the whitest column-window within a ±search_frac band around the
    midline (falls back to a hard 50% if the best cut strays beyond the band),
    then pads each half outward by overlap_frac so edge content near the gutter
    is never shaved off.
    """
    h, w = page_gray.shape[:2]
    mid = w // 2
    band = max(1, int(w * search_frac))
    lo, hi = max(0, mid - band), min(w, mid + band)
    col_white = page_gray[:, lo:hi].mean(axis=0)  # per-column mean brightness

    win = max(1, int(0.005 * w))  # smooth so a single bright pixel can't win
    if win > 1 and col_white.size >= win:
        kernel = np.ones(win, dtype=np.float64) / win
        col_white = np.convolve(col_white, kernel, mode="same")

    cut = lo + int(np.argmax(col_white))
    if abs(cut - mid) > band:
        cut = mid

    overlap = int(w * overlap_frac)
    left = page_gray[:, : min(w, cut + overlap)]
    right = page_gray[:, max(0, cut - overlap) :]
    return left, right


def crop_vertical(gray: np.ndarray, y0_frac: float, y1_frac: float) -> np.ndarray:
    """Crop a vertical band [y0_frac, y1_frac) of a half-page (for region fallback)."""
    h = gray.shape[0]
    y0 = max(0, int(h * y0_frac))
    y1 = min(h, int(h * y1_frac))
    return gray[y0:y1, :]


def downscale_pil(gray: np.ndarray, long_edge: int) -> Image.Image:
    """PIL image downscaled so its longest edge ≤ long_edge (no upscaling)."""
    pil = Image.fromarray(gray)
    w, h = pil.size
    scale = long_edge / float(max(w, h))
    if scale < 1.0:
        pil = pil.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.LANCZOS)
    return pil


def to_jpeg_b64(gray: np.ndarray, long_edge: int, quality: int = config.JPEG_QUALITY) -> str:
    return page_to_jpeg_b64(downscale_pil(gray, long_edge), quality=quality)


def save_debug_crop(gray: np.ndarray, page_idx: int, side: str) -> Path:
    config.DEBUG_CROPS_DIR.mkdir(parents=True, exist_ok=True)
    path = config.DEBUG_CROPS_DIR / f"page{page_idx + 1}_{side}.png"
    Image.fromarray(gray).save(path)
    return path
