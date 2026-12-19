"""Read a technical requirements JSON without assuming one exact schema.

The case gives: target file name (file_name), format, physical size, resolution,
colour mode, compression, font, transparency, line width, file-size limit, ... Keys
vary between cases, so this layer normalises them to one dictionary while keeping a
map from each original key to the canonical metric (so the preflight report can echo
the case's own field names back with required/measured/pass).

Schemas seen in the wild (all accepted):
  * flat dict: {"file_name": "fig.tif", "format": "TIFF", "dpi": 300, ...}
  * nested object: {"requirements": {...}} or {"size": {"width": 8, "unit": "cm"}}
  * list of items: [{"key": "dpi", "required": 300}, ...]
  * values as strings with units: "300 dpi", "5 MB", "0.75 pt"
"""
from __future__ import annotations

import json
import re
from pathlib import Path

CANONICAL = ("file_name", "format", "width_in", "height_in", "dpi", "color_mode",
             "compression", "font_family", "embed_fonts", "transparent", "line_width",
             "max_file_bytes", "background")

KEY_ALIASES = {
    "file_name": ("file_name", "filename", "output_file", "file", "name", "output_name",
                  "file_path", "target_file"),
    "format": ("format", "file_format", "type", "extension", "ext", "output_format"),
    "dpi": ("dpi", "resolution", "res", "dpi_x", "resolution_dpi", "min_dpi",
            "required_dpi", "dpi_min", "min_resolution", "required_resolution",
            "resolution_dpi_x"),
    "color_mode": ("color_mode", "colour_mode", "color", "colour", "colorspace",
                   "color_space", "colour_space", "mode", "required_color_mode",
                   "required_colour_mode", "color_model"),
    "compression": ("compression", "compress", "compression_type", "required_compression",
                    "compression_method"),
    "font_family": ("font", "font_family", "fontfamily", "fonts", "typeface",
                    "font_name", "required_font", "required_fonts"),
    "embed_fonts": ("embed_fonts", "embed_font", "fonts_embedded", "font_embedding",
                    "embed_fonts_in_pdf", "font_embed", "require_embedded_fonts"),
    "transparent": ("transparent", "transparency", "alpha", "transparent_background",
                    "required_transparent", "transparent_bg"),
    "line_width": ("line_width", "linewidth", "lw", "max_line_width", "max_linewidth",
                   "line_width_pt", "required_line_width", "line_width_points"),
    "background": ("background", "background_color", "bg", "facecolor",
                   "required_background"),
    "vector": ("vector", "vector_only", "vector_preserve", "keep_vector",
               "vector_required", "required_vector"),
    "min_dpi": ("min_dpi",),
}
WIDTH_KEYS = ("width_inches", "width_in", "width_cm", "width_mm", "width_pt",
              "physical_width", "width")
HEIGHT_KEYS = ("height_inches", "height_in", "height_cm", "height_mm", "height_pt",
               "physical_height", "height")
SIZE_LIMIT_KEYS = ("max_file_mb", "max_file_size_mb", "max_size_mb", "max_file_size",
                   "file_size_limit", "max_size", "max_file_kb", "max_file_bytes",
                   "max_bytes", "max_size_kb", "file_size_max_mb", "size_limit_mb",
                   "size_limit")
UNIT_FACTOR = {"in": 1.0, "inch": 1.0, "inches": 1.0, "cm": 1 / 2.54, "mm": 1 / 25.4,
               "pt": 1 / 72.0, "point": 1 / 72.0, "points": 1 / 72.0}

NESTED_KEYS = ("requirements", "requirement", "spec", "specification", "config",
               "configuration", "technical_requirements", "target", "parameters",
               "criteria", "technical", "export", "settings")
ITEM_NAME_KEYS = ("key", "name", "metric", "field", "item", "requirement", "id",
                  "parameter")
ITEM_VALUE_KEYS = ("required", "value", "target", "expected", "requirement_value",
                   "setting")
META_KEYS = {"case_id", "id", "_note", "output_contract", "task", "notes", "note",
             "description", "title", "requirements", "requirement", "figure_script",
             "comment", "unit", "units", "size_unit", "physical_unit", "spec",
             "specification", "config", "configuration", "technical_requirements",
             "target", "parameters", "criteria", "technical", "export", "settings",
             "schema", "schema_version", "version"}


def load(path: Path) -> dict:
    text = path.read_text(encoding="utf-8-sig")
    return json.loads(text)


def _number(value) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        match = re.search(r"[-+]?\d+(?:\.\d+)?", value)
        return float(match.group(0)) if match else None
    if isinstance(value, dict):
        for key in ("value", "required", "target", "dpi", "x", "number"):
            if key in value and value[key] is not None:
                return _number(value[key])
    if isinstance(value, (list, tuple)) and value:
        return _number(value[0])
    return None


def _bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, dict):
        for key in ("required", "value", "target"):
            if key in value and value[key] is not None:
                return _bool(value[key])
        return None
    if isinstance(value, str):
        low = value.strip().lower()
        if low in {"true", "yes", "1", "on", "required", "embed", "must", "mandatory"}:
            return True
        if low in {"false", "no", "0", "off", "none", "not_required", "optional"}:
            return False
    return None


def _dict_value(value):
    """Unwrap {"required": x} / {"value": x} so downstream sees a scalar."""
    if isinstance(value, dict):
        for key in ("required", "value", "target", "expected", "dpi"):
            if key in value and value[key] is not None:
                return value[key], value
    return value, None


def unwrap(raw) -> dict:
    """Flatten nested / list-shaped requirement schemas into one dict."""
    if isinstance(raw, list):
        flat: dict = {}
        for item in raw:
            if isinstance(item, dict):
                name = next((item[k] for k in ITEM_NAME_KEYS if item.get(k)), None)
                value = next((item[k] for k in ITEM_VALUE_KEYS if item.get(k) is not None),
                             None)
                if name is not None and value is not None:
                    flat[str(name)] = value
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                flat[str(item[0])] = item[1]
        return flat
    if not isinstance(raw, dict):
        return {}
    flat = dict(raw)
    for key in NESTED_KEYS:
        sub = raw.get(key)
        if isinstance(sub, dict):
            for k, v in sub.items():
                flat.setdefault(k, v)
        elif isinstance(sub, list):
            for item in sub:
                if isinstance(item, dict):
                    name = next((item[k] for k in ITEM_NAME_KEYS if item.get(k)), None)
                    value = next((item[k] for k in ITEM_VALUE_KEYS if item.get(k) is not None),
                                 None)
                    if name is not None and value is not None:
                        flat.setdefault(str(name), value)
    for k, v in list(flat.items()):
        if isinstance(v, dict):
            scalar, _ = _dict_value(v)
            if scalar is not v and not isinstance(scalar, (dict, list)):
                flat[k] = scalar
    return flat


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
        width, height = _number(size[0]), _number(size[1])
        used.append("size")
    elif isinstance(size, dict):
        width = _number(size.get("width") or size.get("w"))
        height = _number(size.get("height") or size.get("h"))
        unit = str(size.get("unit") or unit or "in").lower()
        used.append("size")
    if width is None:
        for key in WIDTH_KEYS:
            if key in raw and raw[key] is not None:
                value = raw[key]
                if isinstance(value, dict):
                    unit = str(value.get("unit") or unit or "in").lower()
                    value = value.get("value", value.get("required", value.get("target")))
                width = _number(value)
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
                value = raw[key]
                if isinstance(value, dict):
                    unit = str(value.get("unit") or unit or "in").lower()
                    value = value.get("value", value.get("required", value.get("target")))
                height = _number(value)
                used.append(key)
                if key.endswith("_cm"):
                    unit = "cm"
                elif key.endswith("_mm"):
                    unit = "mm"
                elif key.endswith("_pt"):
                    unit = "pt"
                break
    # tolerate unlisted key names such as "physical_width_cm" / "width_mm_required"
    if width is None or height is None:
        for key in raw:
            low = str(key).lower()
            if "line" in low:
                continue
            if width is None and "width" in low and low not in META_KEYS:
                width = _number(raw[key])
                used.append(key)
                if "cm" in low:
                    unit = "cm"
                elif "mm" in low:
                    unit = "mm"
                elif "pt" in low:
                    unit = "pt"
                elif "in" in low:
                    unit = "in"
            elif height is None and "height" in low and low not in META_KEYS:
                height = _number(raw[key])
                used.append(key)
                if "cm" in low:
                    unit = "cm"
                elif "mm" in low:
                    unit = "mm"
                elif "pt" in low:
                    unit = "pt"
                elif "in" in low:
                    unit = "in"
    factor = UNIT_FACTOR.get(unit or "in", 1.0)
    width_in = width * factor if width is not None else None
    height_in = height * factor if height is not None else None
    return width_in, height_in, used


def _limit_bytes(raw: dict) -> tuple[int | None, list[str]]:
    used: list[str] = []
    factors = {"gb": 1024 ** 3, "mb": 1024 * 1024, "kb": 1024, "kib": 1024, "mib": 1024 * 1024,
               "bytes": 1, "byte": 1, "b": 1}
    candidates: list[tuple[str, object]] = []
    for key in SIZE_LIMIT_KEYS:
        if key in raw and raw[key] not in (None, False):
            candidates.append((key, raw[key]))
    for key, value in raw.items():
        low = str(key).lower()
        if low in META_KEYS or any(low == c[0] for c in candidates):
            continue
        if ("size" in low and ("file" in low or "max" in low)) or "max_bytes" in low \
                or "file_size" in low or "filesize" in low or "byte_limit" in low \
                or "size_limit" in low:
            candidates.append((key, value))
    for key, value in candidates:
        if isinstance(value, dict):
            value = value.get("value", value.get("required", value.get("max")))
        factor = None
        match = re.search(r"([\d.]+)\s*([a-zA-Z]+)?", str(value))
        if not match:
            continue
        number = float(match.group(1))
        unit = (match.group(2) or "").lower()
        if unit in factors:
            factor = factors[unit]
        elif "kb" in key.lower() or "kib" in key.lower():
            factor = 1024
        elif "mb" in key.lower() or "mib" in key.lower():
            factor = 1024 * 1024
        elif "gb" in key.lower():
            factor = 1024 ** 3
        else:
            factor = 1
        used.append(key)
        return int(number * factor), used
    return None, used


def _heuristic_target(key: str) -> str | None:
    low = str(key).lower()
    if "embed" in low and "font" in low:
        return "embed_fonts"
    if "font" in low or "typeface" in low:
        return "font_family"
    if "compress" in low:
        return "compression"
    if any(word in low for word in ("dpi", "resolution")):
        return "dpi"
    if "transparen" in low or "alpha" in low:
        return "transparent"
    if "linewidth" in low or ("line" in low and "width" in low):
        return "line_width"
    if any(word in low for word in ("color", "colour", "colorspace", "colourspace")) \
            or low in ("mode",):
        return "color_mode"
    if ("file" in low and "size" in low) or "max_bytes" in low or "size_limit" in low \
            or "filesize" in low:
        return "max_file_bytes"
    if "background" in low or low in ("bg", "facecolor"):
        return "background"
    if "vector" in low:
        return "vector"
    if "format" in low or "extension" in low or low in ("ext", "type"):
        return "format"
    if "filename" in low or "file_name" in low or "output_file" in low \
            or "output_name" in low or low == "file":
        return "file_name"
    return None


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
            out[canonical] = _bool(value)
        elif canonical == "dpi":
            out["dpi"] = _number(value)
        elif canonical == "line_width":
            out["line_width"] = _number(value)
        elif canonical in {"font_family", "background"}:
            if isinstance(value, (list, tuple)):
                value = value[0] if value else None
            if isinstance(value, dict):
                if canonical == "font_family":
                    for flag in ("embed", "embedded", "embed_fonts", "embed_font"):
                        if flag in value and out["embed_fonts"] is None:
                            out["embed_fonts"] = _bool(value[flag])
                value = value.get("family") or value.get("name") or value.get("color")
            out[canonical] = str(value) if value is not None else None
        else:
            out[canonical] = value

    # heuristic mapping for keys the alias table does not cover
    for key, value in raw.items():
        target = _heuristic_target(key)
        if target is None or target in {"file_name", "format"}:
            continue
        if out.get(target) is not None:
            continue
        if target == "dpi":
            out["dpi"] = _number(value)
        elif target == "line_width":
            out["line_width"] = _number(value)
        elif target in {"embed_fonts", "transparent", "vector"}:
            out[target] = _bool(value)
        elif target == "max_file_bytes":
            continue  # parsed by _limit_bytes
        else:
            out[target] = value
        used_keys.append(key)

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
    out["unrecognized"] = sorted(k for k in raw if k not in known and k not in META_KEYS)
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
