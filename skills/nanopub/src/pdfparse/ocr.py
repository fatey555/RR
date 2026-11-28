"""OCR fallback for pages with no usable text layer.

A page whose extracted text is under THRESHOLD characters is treated as scanned,
rendered at 200 dpi and read with RapidOCR (ONNX, no external binary). OCR lines
are marked ``source: "ocr"`` and keep a confidence value, so nothing downstream
mistakes recognised text for text-layer text.
"""
from __future__ import annotations

import io

import pymupdf

TEXT_THRESHOLD = 120          # characters below which a page counts as scanned
RENDER_DPI = 200


def page_text_length(page: pymupdf.Page) -> int:
    return len(page.get_text("text").strip())


def needs_ocr(page: pymupdf.Page) -> bool:
    if page_text_length(page) >= TEXT_THRESHOLD:
        return False
    # A page that is mostly images and almost no text is the scanned case.
    try:
        images = page.get_image_info()
    except Exception:
        images = []
    if not images:
        return page_text_length(page) < TEXT_THRESHOLD
    covered = sum(
        max(0.0, info["bbox"][2] - info["bbox"][0]) * max(0.0, info["bbox"][3] - info["bbox"][1])
        for info in images
    )
    page_area = max(1.0, page.rect.width * page.rect.height)
    return covered / page_area > 0.3


_engine = None


def _get_engine():
    global _engine
    if _engine is None:
        from rapidocr_onnxruntime import RapidOCR
        _engine = RapidOCR()
    return _engine


def ocr_page(page: pymupdf.Page) -> list[dict]:
    """Return OCR lines as {bbox, text, confidence} in PDF point coordinates."""
    pix = page.get_pixmap(dpi=RENDER_DPI)
    png = pix.tobytes("png")
    try:
        engine = _get_engine()
    except Exception as exc:                     # OCR runtime unavailable
        return [{"error": f"ocr unavailable: {type(exc).__name__}: {exc}"}]
    try:
        result, _ = engine(png)
    except Exception as exc:
        return [{"error": f"ocr failed: {type(exc).__name__}: {exc}"}]
    if not result:
        return []

    scale_x = page.rect.width / max(1, pix.width)
    scale_y = page.rect.height / max(1, pix.height)
    lines: list[dict] = []
    for box, text, score in result:
        xs = [p[0] * scale_x for p in box]
        ys = [p[1] * scale_y for p in box]
        lines.append({
            "bbox": [min(xs), min(ys), max(xs), max(ys)],
            "text": text,
            "confidence": round(float(score), 3),
        })
    lines.sort(key=lambda item: (round(item["bbox"][1], 0), item["bbox"][0]))
    return lines
