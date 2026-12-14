"""Read a technical requirements JSON without assuming one exact schema.

The case gives: target file name (file_name), format, physical size, resolution,
colour mode, compression, font, transparency, line width, file-size limit, ... Keys
vary between cases, so this layer normalises them to one dictionary while keeping a
map from each original key to the canonical metric (so the preflight report can echo
the case's own field names back with required/measured/pass).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

CANONICAL = ("file_name", "format", "width_in", "height_in", "dpi", "color_mode",
             "compression", "font_family", "embed_fonts", "transparent", "line_width",
             "max_file_bytes", "background")

KEY_ALIASES = {
    "file_name": ("file_name", "filename", "output_file", "file", "name", "output_name"),
    "format": ("format", "file_format", "type", "extension", "ext", "output_format"),
    "dpi": ("dpi", "resolution", "res", "dpi_x", "resolution_dpi", "min_dpi"),
    "color_mode": ("color_mode", "colour_mode", "color", "colour", "colorspace",
                   "color_space", "colour_space", "mode"),
    "compression": ("compression", "compress", "compression_type"),
    "font_family": ("font", "font_family", "fontfamily", "fonts", "typeface"),
    "embed_fonts": ("embed_fonts", "embed_font", "fonts_embedded", "font_embedding",
                    "embed_fonts_in_pdf", "font_embed"),
    "transparent": ("transparent", "transparency", "alpha", "transparent_background"),
    "line_width": ("line_width", "linewidth", "lw", "max_line_width", "max_linewidth",
                   "line_width_pt"),
    "background": ("background", "background_color", "bg", "facecolor"),
    "vector": ("vector", "vector_only", "vector_preserve", "keep_vector"),
    "min_dpi": ("min_dpi",),
}
WIDTH_KEYS = ("width_inches", "width_in", "width_cm", "width_mm", "width_pt",
              "physical_width", "width")
HEIGHT_KEYS = ("height_inches", "height_in", "height_cm", "height_mm", "height_pt",
               "physical_height", "height")
SIZE_LIMIT_KEYS = ("max_file_mb", "max_file_size_mb", "max_size_mb", "max_file_size",
                   "file_size_limit", "max_size", "max_file_kb", "max_file_bytes",
                   "max_bytes", "max_size_kb")
UNIT_FACTOR = {"in": 1.0, "inch": 1.0, "inches": 1.0, "cm": 1 / 2.54, "mm": 1 / 25.4,
               "pt": 1 / 72.0, "point": 1 / 72.0, "points": 1 / 72.0}


def load(path: Path) -> dict:
    text = path.read_text(encoding="utf-8-sig")
    return json.loads(text)


def _first(raw: dict, keys):
    for key in keys:
        if key in raw and raw[key] is not None:
            return key, raw[key]
    return None, None


def _size_in(raw: dict) -> tuple[float | None, float | None, list[str]]:
    used: list[str] = []
    width = height = None
    unit = None
    for key in ("unit", "units", "size_unit", "physical_unit"):
        if isinstance(raw.get(key), str):
            unit = raw[key].strip().lower()
            used.append(key)
    size = raw.get("size") or raw.get("dimensions") or raw.get("figsize")
    if isinstance(size, (list, tuple)) and len(size) == 2:
        width, height = float(size[0]), float(size[1])
        used.append("size")
    elif isinstance(size, dict):
        width = float(size.get("width") or size.get("w") or 0) or None
        height = float(size.get("height") or size.get("h") or 0) or None
        unit = (size.get("unit") or unit or "in").lower()
        used.append("size")
    if width is None:
        for key in WIDTH_KEYS:
            if key in raw and raw[key] is not None:
                width = float(raw[key])
                used.append(key)
                if key.endswith("_cm"):
                    unit = "cm"
                elif key.endswith("_mm"):
                    unit = "mm"
                elif key.endswith("_pt"):
                    unit = "pt"
                break
    if height is None:
        for key in HEIGHT_KEYS:
            if key in raw and raw[key] is not None:
                height = float(raw[key])
                used.append(key)
                if key.endswith("_cm"):
                    unit = "cm"
                elif key.endswith("_mm"):
                    unit = "mm"
                elif key.endswith("_pt"):
                    unit = "pt"
                break
    factor = UNIT_FACTOR.get(unit or "in", 1.0)
    width_in = width * factor if width is not None else None
    height_in = height * factor if height is not None else None
    return width_in, height_in, used


def _limit_bytes(raw: dict) -> tuple[int | None, list[str]]:
    used: list[str] = []
    for key in SIZE_LIMIT_KEYS:
        if key not in raw or raw[key] in (None, False):
            continue
        value = raw[key]
        if isinstance(value, str):
            m = re.search(r"[\d.]+", value)
            if not m:
                continue
            value = float(m.group(0)) * 1024 if "kb" in key or "kb" in str(raw[key]).lower() else float(m.group(0))
        else:
            value = float(value)
        used.append(key)
        if "mb" in key:
            return int(value * 1024 * 1024), used
        if "kb" in key:
            return int(value * 1024), used
        return int(value), used
    return None, used


def normalize(raw: dict, figure_name: str | None = None) -> dict:
    out: dict = {key: None for key in CANONICAL}
    out.update({"vector": None, "min_dpi": None, "units_assumed": [], "used_keys": [],
                "unrecognized": [], "raw": raw})

    used_keys: list[str] = []
    for canonical, aliases in KEY_ALIASES.items():
        key, value = _first(raw, aliases)
        if key is None:
            continue
        used_keys.append(key)
        if canonical in {"embed_fonts", "transparent", "vector"}:
            if isinstance(value, bool):
                out[canonical] = value
            elif isinstance(value, str):
                low = value.strip().lower()
                if low in {"true", "yes", "1", "on", "required", "embed"}:
                    out[canonical] = True
                elif low in {"false", "no", "0", "off", "none"}:
                    out[canonical] = False
                else:
                    out[canonical] = None
        elif canonical == "dpi":
            try:
                if isinstance(value, dict):
                    value = value.get("x") or value.get("value") or value.get("dpi")
                out["dpi"] = float(value)
            except (TypeError, ValueError):
                out["dpi"] = None
        elif canonical == "line_width":
            try:
                out["line_width"] = float(value)
            except (TypeError, ValueError):
                out["line_width"] = None
        elif canonical in {"font_family", "background"}:
            if isinstance(value, dict):
                value = value.get("family") or value.get("name") or value.get("color")
            out[canonical] = str(value)
        else:
            out[canonical] = value

    width, height, size_keys = _size_in(raw)
    out["width_in"], out["height_in"] = width, height
    used_keys.extend(size_keys)
    limit, limit_keys = _limit_bytes(raw)
    out["max_file_bytes"] = limit
    used_keys.extend(limit_keys)

    if out["format"] is None and out["file_name"]:
        suffix = Path(str(out["file_name"])).suffix.lstrip(".").lower()
        out["format"] = suffix or None
    out["format"] = str(out["format"]).upper() if out["format"] else "PNG"
    out["file_name"] = str(out["file_name"] or (figure_name or "figure"))
    if "." not in out["file_name"]:
        out["file_name"] += "." + out["format"].lower()
    if out["background"] is None and isinstance(raw.get("background"), str):
        out["background"] = raw["background"]
    out["used_keys"] = sorted(set(used_keys))
    known = set(out["used_keys"])
    metadata = {"case_id", "id", "_note", "output_contract", "task", "notes",
                "description", "title", "requirements", "figure_script", "comment",
                "unit", "units", "size_unit", "physical_unit"}
    out["unrecognized"] = sorted(k for k in raw if k not in known and k not in metadata)
    if out["width_in"] is not None and out["height_in"] is not None and "unit" not in raw:
        out["units_assumed"] = ["inches"]
    return out


def describe(requirements: dict) -> dict:
    """The requirement facts a preflight report should echo (canonical names)."""
    return {key: requirements.get(key) for key in CANONICAL if requirements.get(key) is not None}


def color_mode_family(mode: str | None) -> str:
    if not mode:
        return "RGB"
    low = str(mode).strip().lower()
    if low in {"l", "gray", "grey", "grayscale", "greyscale", "8-bit grayscale"}:
        return "L"
    if low in {"cmyk"}:
        return "CMYK"
    if low in {"rgba"}:
        return "RGBA"
    if low in {"1", "bilevel", "binary"}:
        return "1"
    return "RGB"
