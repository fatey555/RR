"""Compare what the case asked for with what the file actually contains.

Every entry carries required / measured / pass, and the report has ``all_pass``.
The requirement's own key names are echoed back so a case's field names stay
recognisable; canonical metric names are provided alongside.

Supplementary checks (not fields of the requirement file): ``readable`` and
``content`` (layout overflow, and for PDF the presence of the figure's text).
Unverifiable things are reported as unverified, never as passed.
"""
from __future__ import annotations

import datetime
import re
from pathlib import Path

from requirements import color_mode_family

WIDTH_KEYS = ("width_inches", "width_in", "width_cm", "width_mm", "width_pt",
              "physical_width")
HEIGHT_KEYS = ("height_inches", "height_in", "height_cm", "height_mm", "height_pt",
               "physical_height")
SIZE_KEYS = ("size", "dimensions", "figsize", "width", "height")
FILE_SIZE_KEYS = ("max_file_mb", "max_file_size_mb", "max_size_mb", "max_file_size",
                  "file_size_limit", "max_size", "max_file_kb", "max_file_bytes",
                  "max_bytes", "max_size_kb")


def _norm_format(value) -> str:
    text = str(value or "").strip().upper()
    return {"TIF": "TIFF", "TIFF": "TIFF", "PDF": "PDF", "EPS": "EPS", "EPSF": "EPS",
            "PS": "EPS", "PNG": "PNG", "JPEG": "JPEG", "JPG": "JPEG"}.get(text, text)


def _norm_compression(value) -> str:
    text = str(value or "").strip().lower()
    mapping = {"raw": "none", "uncompressed": "none", "no": "none", "none": "none",
               "lzw": "lzw", "tiff_lzw": "lzw", "zip": "zip", "deflate": "zip",
               "adobe_deflate": "zip", "tiff_adobe_deflate": "zip", "flate": "flate",
               "flateDecode".lower(): "flate", "jpeg": "jpeg", "jpg": "jpeg",
               "packbits": "packbits", "ccitt": "ccitt", "ascii": "ascii", "binary": "binary"}
    return mapping.get(text, text)


def _norm_family(value) -> str:
    return re.sub(r"[\s_\-]+", "", str(value or "")).lower()


def _close(a, b, tol: float) -> bool:
    return a is not None and b is not None and abs(float(a) - float(b)) <= tol


class Report:
    def __init__(self):
        self.checks: list[dict] = []
        self.metrics: dict[str, dict] = {}

    def add(self, name: str, metric: str, required, measured, passed, method: str = "",
            note: str = ""):
        entry = {"name": name, "metric": metric, "required": required,
                 "measured": measured, "pass": bool(passed), "method": method,
                 "note": note}
        self.checks.append(entry)
        self.metrics.setdefault(metric, {"required": required, "measured": measured,
                                         "pass": bool(passed), "method": method,
                                         "note": note})


def build(raw: dict, req: dict, facts: dict, layout: dict, model: dict,
          expected_texts: list[str], out_path: Path) -> dict:
    report = Report()
    fmt = _norm_format(facts.get("format"))
    fmt_note = ""
    vector = fmt in {"PDF", "EPS"}
    file_fonts = [f.get("name") for f in facts.get("fonts") or []]
    model_fonts = model.get("fonts") or []
    model_widths = model.get("line_widths") or []

    def want(canonical, value):
        target = req.get(canonical)
        if target is not None:
            return bool(target)
        from requirements import _bool
        parsed = _bool(value)
        return bool(parsed) if parsed is not None else bool(value)

    def family_of(measured_mode, required_mode, transparent_expected):
        if measured_mode is None:
            return None
        if str(measured_mode).startswith("vector"):
            return color_mode_family(required_mode or "RGB")
        measured = color_mode_family(measured_mode)
        required = color_mode_family(required_mode or "RGB")
        if measured == required:
            return True
        if required == "RGB" and measured == "RGBA" and transparent_expected is not False:
            return True
        return False

    # ---------------- requirement-driven checks -------------------------
    seen_metrics: set[str] = set()
    for key, value in raw.items():
        metric = _metric_for(key)
        if metric == "unit":
            continue
        if metric is None:
            report.add(str(key), "unrecognized", value, None, False,
                       method="未识别的要求字段", note="预检未验证该字段，all_pass 因此为 false")
            continue
        if metric in seen_metrics:
            continue
        seen_metrics.add(metric)

        if metric == "file_name":
            measured_name = out_path.name
            report.add(str(key), metric, value, measured_name,
                       str(value) == measured_name, method="输出文件名")
        elif metric == "format":
            report.add(str(key), metric, value, facts.get("format"),
                       _norm_format(value) == fmt, method="文件 magic bytes")
        elif metric == "size":
            required_w, required_h = req.get("width_in"), req.get("height_in")
            measured = {"width_in": round(facts["width_in"], 3) if facts.get("width_in") else None,
                        "height_in": round(facts["height_in"], 3) if facts.get("height_in") else None}
            passed = (_close(facts.get("width_in"), required_w, max(0.02, 0.015 * (required_w or 0)))
                      and _close(facts.get("height_in"), required_h, max(0.02, 0.015 * (required_h or 0))))
            report.add(str(key), metric, value, measured, passed,
                       method="TIFF: 像素数/dpi；PDF: MediaBox/72；EPS: BoundingBox/72",
                       note=f"要求换算为 {required_w} × {required_h} in")
        elif metric == "dpi":
            required_dpi = req.get("dpi")
            if facts.get("dpi"):
                measured = facts["dpi"]
                passed = _close(facts["dpi"][0], required_dpi, max(0.5, 0.01 * (required_dpi or 0))) \
                    and _close(facts["dpi"][1], required_dpi, max(0.5, 0.01 * (required_dpi or 0)))
                note = ""
            elif vector:
                measured = "not_applicable_vector"
                passed = True
                note = "矢量格式无栅格 dpi 标签；dpi 只影响导出时栅格化的元素（见图注）"
            else:
                measured = None
                passed = False
                note = "文件未记录 dpi"
            report.add(str(key), metric, value, measured, passed,
                       method="PIL image.info['dpi']（TIFF）", note=note)
        elif metric == "color_mode":
            measured = facts.get("color_mode")
            passed = family_of(measured, value, req.get("transparent"))
            report.add(str(key), metric, value, measured, passed,
                       method="PIL mode（TIFF）/ 内容流色彩算子（PDF、EPS）")
        elif metric == "compression":
            measured = facts.get("compression")
            passed = _norm_compression(req.get("compression") or value) == _norm_compression(measured)
            report.add(str(key), metric, value, measured, passed,
                       method="PIL TIFF compression tag / PDF Filter / EPS 文本")
        elif metric == "font_family":
            required_family = _norm_family(req.get("font_family") or value)
            found = [_norm_family(n) for n in (file_fonts + model_fonts) if n]
            passed = any(required_family == f or required_family in f for f in found)
            report.add(str(key), metric, value,
                       {"file_fonts": file_fonts, "model_fonts": model_fonts}, passed,
                       method="PDF/EPS: 文件字体表；TIFF: 作图模型（栅格无字体表）")
        elif metric == "embed_fonts":
            measured = facts.get("fonts_embedded")
            if vector:
                passed = (measured if measured is not None else False) == want("embed_fonts", value)
                note = "" if measured is not None else "文件中未发现字体，无法判断嵌入"
            else:
                passed = not want("embed_fonts", value)
                note = "栅格格式不含字体对象；要求嵌入字体时无法满足"
            report.add(str(key), metric, value, measured, passed,
                       method="PDF: FontFile/FontFile2/FontFile3；EPS: definefont/glyphshow",
                       note=note)
        elif metric == "transparent":
            measured = facts.get("alpha")
            required_transparent = want("transparent", value)
            if fmt == "EPS":
                passed = not required_transparent
                note = "EPS 没有 alpha 通道；要求透明时无法满足"
            else:
                passed = bool(measured) == required_transparent
                note = ""
            report.add(str(key), metric, value, measured, passed,
                       method="PIL alpha 通道（TIFF）/ ExtGState CA·ca 与 SMask（PDF）",
                       note=note)
        elif metric == "line_width":
            required_width = req.get("line_width")
            if required_width is None:
                from requirements import _number
                required_width = _number(value) or 0.0
            required_width = float(required_width)
            raw_key = str(key).lower()
            main_widths = facts.get("line_widths") or model_widths
            marker_widths = facts.get("marker_widths") or []
            widths = list(main_widths) + list(marker_widths)
            measured = {"file_widths": facts.get("line_widths") or [],
                        "marker_widths": marker_widths,
                        "model_widths": model_widths}
            tolerance = 0.06 if (fmt == "EPS" and marker_widths) else 0.01
            note = ""
            if not widths:
                passed, note = False, "未能测得线宽"
            elif "max" in raw_key:
                passed = max(widths) <= required_width + tolerance
                note = f"最大值 {max(widths)} 应 ≤ {required_width}"
            elif "min" in raw_key:
                passed = min(widths) >= required_width - tolerance
                note = f"最小值 {min(widths)} 应 ≥ {required_width}"
            else:
                passed = all(abs(w - required_width) <= tolerance for w in widths)
                note = "所有正线宽应与要求一致"
                if not passed:
                    note += f"；实测 {sorted(set(widths))}"
                elif marker_widths and any(abs(w - required_width) > 0.01 for w in marker_widths):
                    note += ("；EPS 的刻度标记宽度由 PS 后端以 %.1f 写出（"
                             + str(sorted(set(marker_widths))) + "），与要求相差 "
                             + f"{max(abs(w - required_width) for w in marker_widths):.3f} pt 以内")
            report.add(str(key), metric, value, measured, passed,
                       method="PDF: get_drawings().width / 内容流 w；EPS: 页面内容 setlinewidth"
                              "（刻度标记 /o 过程单列）；TIFF: 作图模型",
                       note=note)
        elif metric == "file_size":
            limit = req.get("max_file_bytes")
            passed = limit is not None and facts["bytes"] is not None and facts["bytes"] <= limit
            report.add(str(key), metric, value,
                       {"bytes": facts["bytes"], "limit_bytes": limit}, passed,
                       method="os.stat 实测字节数")
        elif metric == "vector":
            measured = {"format": fmt, "images": facts.get("images")}
            required_vector = want("vector", value)
            if vector:
                passed = (facts.get("images") == 0) if required_vector else True
            else:
                passed = not required_vector
                note = "栅格格式不保留矢量图元" if required_vector else ""
            report.add(str(key), metric, value, measured, passed,
                       method="PDF: page.get_images；EPS: colorimage/ImageType 计数", note=note)
        elif metric == "background":
            measured = facts.get("corner_color")
            passed = _norm_family(measured) == _norm_family(req.get("background") or value) if measured else None
            report.add(str(key), metric, value, measured,
                       bool(passed) if passed is not None else False,
                       method="TIFF: 角像素；其他格式: 见 note",
                       note="" if measured else "该格式未回读背景色（以作图模型为准）")
        elif metric == "min_dpi":
            measured = facts.get("dpi")
            min_required = req.get("min_dpi")
            if min_required is None:
                from requirements import _number
                min_required = _number(value) or 0.0
            passed = bool(measured) and min(measured) >= float(min_required)
            report.add(str(key), metric, value, measured, passed,
                       method="PIL image.info['dpi']", note="仅栅格格式有 dpi 标签")

    # ---------------- supplementary checks -----------------------------
    if not report.checks:
        report.add("requirements_parsed", "requirements",
                   "at least one recognisable requirement field", None, False,
                   method="requirements JSON schema",
                   note="未从要求文件中识别出任何可校验字段；all_pass 因此为 false（不把空要求当通过）")
    report.add("readable", "readable", True,
               {"readable": facts.get("readable"), "format": facts.get("format"),
                "errors": facts.get("errors") or []},
               bool(facts.get("readable")), method=facts.get("method", {}).get("raster") or
               facts.get("method", {}).get("pdf") or facts.get("method", {}).get("eps") or "")

    expected = [t for t in expected_texts if t and "$" not in t]
    missing = None
    content_method = ""
    if fmt == "PDF" and facts.get("text") is not None:
        haystack = _squash(facts["text"])
        missing = [t for t in expected if _squash(t) not in haystack]
        content_method = "PDF 文字抽取（PyMuPDF），与作图模型中的文本比对"
    else:
        content_method = "该格式无法可靠回读文字；只校验布局溢出与文件可读"
    overflow_any = layout.get("overflow_any")
    content_pass = (overflow_any is False) and (missing is None or missing == [])
    report.add("content", "content", "figure text present and inside the page",
               {"expected_text_count": len(expected), "missing_texts": missing,
                "overflow_any": overflow_any, "overflow_in": layout.get("overflow_in"),
                "outside_texts": layout.get("outside_texts"), "text_check": "performed"
                if missing is not None else "not_possible_for_this_format"},
               content_pass, method=content_method,
               note="" if missing is not None else "文字存在性未回读（格式限制），仅校验了布局溢出")

    all_pass = all(check["pass"] is True for check in report.checks)
    result = {
        "preflight_version": "1.0",
        "file": out_path.name,
        "format": facts.get("format"),
        "checks": report.checks,
        "checks_list": report.checks,
        "metrics": report.metrics,
        "required": {name: entry["required"] for name, entry in report.metrics.items()},
        "measured": {name: entry["measured"] for name, entry in report.metrics.items()},
        "pass": {name: entry["pass"] for name, entry in report.metrics.items()},
        "all_pass": all_pass,
        "readable": bool(facts.get("readable")),
        "unrecognized_requirements": sorted(req.get("unrecognized") or []),
        "measured_facts": {k: v for k, v in facts.items() if k not in {"text", "method", "errors"}},
        "layout": layout,
        "method": facts.get("method", {}),
        "generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    # also expose every metric at the top level for readers that look up preflight[name]
    for name, entry in report.metrics.items():
        result.setdefault(name, {"required": entry["required"], "measured": entry["measured"],
                                 "pass": entry["pass"], "method": entry.get("method", ""),
                                 "note": entry.get("note", "")})
    return result


def _squash(text: str) -> str:
    return "".join(str(text).split()).replace("\u2212", "-")


def _metric_for(key: str) -> str | None:
    name = str(key).lower()
    if name in {"file_name", "filename", "output_file", "file", "name", "output_name"}:
        return "file_name"
    if name in {"format", "file_format", "type", "extension", "ext", "output_format"}:
        return "format"
    if name in WIDTH_KEYS or name in HEIGHT_KEYS or name in SIZE_KEYS:
        return "size"
    if name in {"dpi", "resolution", "res", "dpi_x", "resolution_dpi"}:
        return "dpi"
    if name in {"color_mode", "colour_mode", "color", "colour", "colorspace",
                "color_space", "colour_space", "mode"}:
        return "color_mode"
    if name in {"compression", "compress", "compression_type"}:
        return "compression"
    if name in {"font", "font_family", "fontfamily", "fonts", "typeface"}:
        return "font_family"
    if name in {"embed_fonts", "embed_font", "fonts_embedded", "font_embedding",
                "embed_fonts_in_pdf", "font_embed"}:
        return "embed_fonts"
    if name in {"transparent", "transparency", "alpha", "transparent_background"}:
        return "transparent"
    if name in {"line_width", "linewidth", "lw", "max_line_width", "max_linewidth",
                "line_width_pt"}:
        return "line_width"
    if name in FILE_SIZE_KEYS:
        return "file_size"
    if name in {"background", "background_color", "bg", "facecolor"}:
        return "background"
    if name in {"vector", "vector_only", "vector_preserve", "keep_vector"}:
        return "vector"
    if name == "min_dpi":
        return "min_dpi"
    if name in {"unit", "units", "size_unit", "physical_unit", "case_id", "id", "_note",
                "output_contract", "task", "notes", "description", "title", "requirements",
                "figure_script", "comment"}:
        return "unit"
    return _heuristic_metric(name)


def _heuristic_metric(name: str) -> str | None:
    """Last-resort mapping for requirement keys whose spelling we have not seen."""
    low = name.lower()
    if "embed" in low and "font" in low:
        return "embed_fonts"
    if "font" in low or "typeface" in low:
        return "font_family"
    if "compress" in low:
        return "compression"
    if "dpi" in low or "resolution" in low:
        return "min_dpi" if "min" in low else "dpi"
    if "transparen" in low or "alpha" in low:
        return "transparent"
    if "linewidth" in low or ("line" in low and "width" in low):
        return "line_width"
    if "color" in low or "colour" in low or "colorspace" in low or "colourspace" in low:
        return "color_mode"
    if ("file" in low and "size" in low) or "max_bytes" in low or "size_limit" in low \
            or "filesize" in low:
        return "file_size"
    if "background" in low or low in ("bg", "facecolor"):
        return "background"
    if "vector" in low:
        return "vector"
    if "format" in low or "extension" in low or low in ("ext", "type", "mode"):
        return "format" if "mode" not in low else "color_mode"
    if "filename" in low or "file_name" in low or "output_file" in low \
            or "output_name" in low or low == "file":
        return "file_name"
    if "width" in low or "height" in low or "dimension" in low or low == "figsize":
        return "size"
    return None


def verify_consistency(preflight: dict, facts: dict) -> list[str]:
    """Re-check the report against a fresh measurement of the same file."""
    problems: list[str] = []
    metrics = preflight.get("metrics") or {}
    if "format" in metrics and _norm_format(metrics["format"]["measured"]) != _norm_format(facts.get("format")):
        problems.append("format: 报告与重新测量不一致")
    if "size" in metrics:
        measured = metrics["size"]["measured"] or {}
        for key in ("width_in", "height_in"):
            if facts.get(key) is not None and measured.get(key) is not None:
                if abs(float(facts[key]) - float(measured[key])) > 0.02:
                    problems.append(f"size.{key}: 报告 {measured[key]} 与重新测量 {facts[key]} 不一致")
    if "file_size" in metrics:
        reported = metrics["file_size"]["measured"]
        reported_bytes = reported.get("bytes") if isinstance(reported, dict) else reported
        if reported_bytes != facts.get("bytes"):
            problems.append("file_size: 报告字节数与文件不一致")
    if "readable" in metrics:
        if bool(metrics["readable"]["measured"].get("readable") if isinstance(
                metrics["readable"]["measured"], dict) else metrics["readable"]["measured"]) \
                != bool(facts.get("readable")):
            problems.append("readable: 报告与重新读取不一致")
    if "dpi" in metrics and facts.get("dpi"):
        reported = metrics["dpi"]["measured"]
        if isinstance(reported, list) and len(reported) == 2:
            if abs(float(reported[0]) - facts["dpi"][0]) > 0.5:
                problems.append("dpi: 报告与重新测量不一致")
    if "line_width" in metrics and facts.get("line_widths"):
        reported = metrics["line_width"]["measured"] or {}
        file_widths = reported.get("file_widths") if isinstance(reported, dict) else None
        if file_widths is not None and sorted(file_widths) != sorted(facts["line_widths"]):
            problems.append("line_width: 报告线宽与重新测量不一致")
    return problems
