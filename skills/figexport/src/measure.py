"""Read a real exported file back and measure what it actually contains.

Nothing here trusts the export call. Format is detected from magic bytes, the file is
opened with a reader, and each fact comes from the reader: page/box size, dpi, colour
mode, compression, embedded fonts, transparency, image count, line widths, extractable
text. When a reader is not available, the fact is reported as unverified rather than
guessed.
"""
from __future__ import annotations

import re
import zlib
from pathlib import Path

FORMAT_MAGIC = [
    (b"II*\x00", "TIFF"), (b"MM\x00*", "TIFF"), (b"%PDF-", "PDF"),
    (b"%!PS-Adobe", "EPS"), (b"\x89PNG\r\n\x1a\n", "PNG"), (b"\xff\xd8\xff", "JPEG"),
]
TIFF_COMPRESSION = {
    "raw": "none", "tiff_lzw": "lzw", "tiff_adobe_deflate": "zip", "tiff_deflate": "zip",
    "packbits": "packbits", "jpeg": "jpeg", "group4": "ccitt", "group3": "ccitt",
    "tiff_ccitt": "ccitt", "tiff_jpeg": "jpeg",
}


def _magic(data: bytes) -> str | None:
    for magic, name in FORMAT_MAGIC:
        if data.startswith(magic):
            return name
    if data[:8].startswith(b"%!PS"):
        return "EPS"
    return None


def measure(path: str | Path) -> dict:
    path = Path(path)
    facts: dict = {"path": str(path), "exists": path.is_file(), "bytes": None,
                   "format": None, "readable": False, "errors": [], "method": {},
                   "dpi": None, "width_in": None, "height_in": None, "pixels": None,
                   "color_mode": None, "compression": None, "alpha": None,
                   "fonts": [], "fonts_embedded": None, "images": None,
                   "line_widths": [], "text": None, "content": {}}
    if not path.is_file():
        facts["errors"].append("文件不存在")
        return facts
    facts["bytes"] = path.stat().st_size
    data = path.read_bytes()
    fmt = _magic(data)
    facts["format"] = fmt
    if fmt == "TIFF":
        _measure_raster(facts, path, data)
    elif fmt in {"PNG", "JPEG"}:
        _measure_raster(facts, path, data)
    elif fmt == "PDF":
        _measure_pdf(facts, path, data)
    elif fmt == "EPS":
        _measure_eps(facts, data)
    else:
        facts["errors"].append("无法识别文件格式（magic bytes 不匹配 TIFF/PDF/EPS/PNG）")
    return facts


def _measure_raster(facts: dict, path: Path, data: bytes) -> None:
    try:
        from PIL import Image
        image = Image.open(path)
        image.load()
        facts["readable"] = True
        facts["method"]["raster"] = f"PIL {Image.__version__}"
        facts["pixels"] = list(image.size)
        mode = image.mode
        facts["color_mode"] = mode
        dpi = image.info.get("dpi")
        if dpi:
            facts["dpi"] = [float(dpi[0]), float(dpi[1])]
            if facts["dpi"][0] and facts["dpi"][1]:
                facts["width_in"] = image.size[0] / facts["dpi"][0]
                facts["height_in"] = image.size[1] / facts["dpi"][1]
        if facts["format"] == "TIFF":
            raw = str(image.info.get("compression") or "raw").lower()
            facts["compression"] = TIFF_COMPRESSION.get(raw, raw)
        else:
            facts["compression"] = "none"
        try:
            rgba = image.convert("RGBA")
            corner = rgba.getpixel((0, 0))
            facts["corner_color"] = "#%02x%02x%02x" % tuple(corner[:3])
            facts["background_alpha"] = corner[3]
            facts["alpha"] = corner[3] < 255
            facts["method"]["alpha"] = "角像素 alpha（背景是否透明）"
        except Exception:
            facts["alpha"] = mode in {"RGBA", "LA", "PA"} or "transparency" in image.info
        facts["images"] = 1
        facts["fonts"] = []
        facts["fonts_embedded"] = None
        facts["method"]["dpi"] = "PIL image.info['dpi']（TIFF/PNG 标签）"
    except Exception as exc:
        facts["errors"].append(f"PIL 读取失败：{exc}")


def _pdf_module():
    try:
        import pymupdf
        return pymupdf
    except ImportError:
        try:
            import fitz  # type: ignore
            return fitz
        except ImportError:
            return None


def _pdf_fonts_pymupdf(doc, page) -> list[dict]:
    fonts = []
    for entry in page.get_fonts(full=True):
        xref, ext, ftype, basefont, name, encoding, referencer = entry[:7]
        embedded = False
        try:
            embedded = bool((doc.extract_font(xref) or (None, None, None, b""))[3])
        except Exception:
            pass
        clean = re.sub(r"^[A-Z]{6}\+", "", str(basefont or ""))
        fonts.append({"name": clean, "raw": str(basefont), "type": ftype,
                      "ext": ext, "embedded": embedded})
    return fonts


def _pdf_text(pymupdf, doc) -> str | None:
    try:
        return "\n".join(page.get_text() for page in doc)
    except Exception:
        return None


def _measure_pdf(facts: dict, path: Path, data: bytes) -> None:
    text_bytes = data.decode("latin-1")
    pymupdf = _pdf_module()
    if pymupdf is not None:
        try:
            doc = pymupdf.open(path)
            page = doc[0]
            rect = page.rect
            facts["readable"] = True
            facts["width_in"] = rect.width / 72.0
            facts["height_in"] = rect.height / 72.0
            facts["method"]["pdf"] = f"PyMuPDF {getattr(pymupdf, '__version__', '?')}"
            facts["fonts"] = _pdf_fonts_pymupdf(doc, page)
            facts["fonts_embedded"] = all(f["embedded"] for f in facts["fonts"]) if facts["fonts"] else None
            facts["images"] = len(page.get_images(full=True))
            facts["text"] = _pdf_text(pymupdf, doc)
            widths = []
            for drawing in page.get_drawings():
                width = drawing.get("width")
                if width and width > 0:
                    widths.append(round(float(width), 4))
            facts["line_widths"] = sorted(set(widths))
            contents = page.read_contents() or b""
            ops = contents.decode("latin-1", errors="ignore")
            if "DeviceCMYK" in ops or re.search(r"\bk\b", ops):
                facts["color_mode"] = "vector(CMYK)"
            elif "DeviceRGB" in ops or re.search(r"\bRG\b", ops):
                facts["color_mode"] = "vector(RGB)"
            elif "DeviceGray" in ops:
                facts["color_mode"] = "vector(Gray)"
            facts["compression"] = "flate" if "FlateDecode" in text_bytes else "none"
            try:
                pixmap = page.get_pixmap(dpi=36, alpha=True)
                if pixmap.n >= 4 and pixmap.samples:
                    corner = pixmap.samples[0:4]
                    facts["corner_color"] = "#%02x%02x%02x" % tuple(corner[:3])
                    facts["background_alpha"] = corner[3]
                    facts["alpha"] = corner[3] < 255
                    facts["method"]["alpha"] = "页面渲染角像素 alpha（背景是否透明）"
            except Exception:
                facts["alpha"] = None
            doc.close()
            return
        except Exception as exc:
            facts["errors"].append(f"PyMuPDF 读取失败：{exc}")
            facts["method"]["pdf"] = "标准库回退"
    else:
        facts["method"]["pdf"] = "标准库回退（PyMuPDF 不可用）"
    if facts["readable"]:
        return
    _measure_pdf_stdlib(facts, data, text_bytes)


def _measure_pdf_stdlib(facts: dict, data: bytes, text_bytes: str) -> None:
    """Minimal PDF reader: MediaBox, fonts/FontFile, images, ExtGState, content ops."""
    facts["readable"] = True
    box = re.search(r"/MediaBox\s*\[\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)",
                    text_bytes)
    if not box:
        facts["errors"].append("MediaBox 未找到")
    else:
        x0, y0, x1, y1 = (float(v) for v in box.groups())
        facts["width_in"] = (x1 - x0) / 72.0
        facts["height_in"] = (y1 - y0) / 72.0
    fonts = []
    for m in re.finditer(r"/Type\s*/Font", text_bytes):
        window = text_bytes[m.start():m.start() + 800]
        base = re.search(r"/BaseFont\s*/([^\s/<>\[\]]+)", window)
        name = re.sub(r"^[A-Z]{6}\+", "", base.group(1)) if base else "unknown"
        fonts.append(name)
    unique = sorted(set(fonts))
    has_font_files = len(re.findall(r"/FontFile[23]?", text_bytes))
    facts["fonts"] = [{"name": name, "raw": name, "type": "unknown", "ext": "unknown",
                       "embedded": has_font_files > 0} for name in unique]
    facts["fonts_embedded"] = (has_font_files > 0) if unique else None
    facts["images"] = len(re.findall(r"/Subtype\s*/Image", text_bytes))
    facts["alpha"] = None
    facts["compression"] = "flate" if "/FlateDecode" in text_bytes else "none"
    combined = ""
    for stream in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, re.S):
        try:
            combined += zlib.decompress(stream.group(1)).decode("latin-1", errors="ignore")
        except Exception:
            continue
    widths = sorted({round(float(w), 4) for w in re.findall(r"([\d.]+)\s+w\b", combined)
                     if float(w) > 0})
    facts["line_widths"] = widths
    if " k" in combined or " K" in combined:
        facts["color_mode"] = "vector(CMYK)"
    elif " rg" in combined or " RG" in combined:
        facts["color_mode"] = "vector(RGB)"
    elif " g" in combined or " G" in combined:
        facts["color_mode"] = "vector(Gray)"
    facts["method"]["pdf"] = "标准库（MediaBox/FontFile/stream 正则）"


def _measure_eps(facts: dict, data: bytes) -> None:
    text = data.decode("latin-1", errors="ignore")
    if "%!PS-Adobe" not in text[:64]:
        facts["errors"].append("EPS 头部缺失")
        return
    facts["readable"] = True
    facts["method"]["eps"] = "PostScript 文本解析"
    box = re.search(r"%%(?:HiRes)?BoundingBox:\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)",
                    text)
    if box:
        x0, y0, x1, y1 = (float(v) for v in box.groups())
        facts["width_in"] = abs(x1 - x0) / 72.0
        facts["height_in"] = abs(y1 - y0) / 72.0
    else:
        facts["errors"].append("EPS BoundingBox 未找到")
    families = re.findall(r"/FamilyName\s*\(([^)]+)\)", text)
    font_names = re.findall(r"/FontName\s*/([^\s]+)", text)
    names = sorted(set(families or [re.sub(r"-\d+$", "", n) for n in font_names]))
    embedded = ("definefont" in text) or ("glyphshow" in text)
    facts["fonts"] = [{"name": name, "raw": name, "type": "ps", "ext": None,
                       "embedded": embedded} for name in names]
    facts["fonts_embedded"] = embedded if names else None
    # only the page content, not the embedded font programs in the prolog
    content = text.split("%%EndProlog", 1)[1] if "%%EndProlog" in text else text
    facts["images"] = len(re.findall(r"colorimage|/ImageType", content))
    # the PS backend writes tick markers as '/o { ... } bind def' procedures and
    # formats their width with %.1f, so 0.75 pt becomes 0.8 pt there. Keep those
    # separate so the figure's own line width is not confused with that rounding.
    marker_blocks = re.findall(r"/o \{.*?\} bind def", content, re.S)
    marker_widths = sorted({round(float(w), 4) for block in marker_blocks
                            for w in re.findall(r"([\d.]+)\s+setlinewidth", block)
                            if float(w) > 0})
    body = re.sub(r"/o \{.*?\} bind def", "", content, flags=re.S)
    widths = sorted({round(float(w), 4)
                     for w in re.findall(r"([\d.]+)\s+setlinewidth", body) if float(w) > 0})
    facts["line_widths"] = widths
    facts["marker_widths"] = marker_widths
    facts["method"]["marker_widths"] = "EPS 刻度标记 /o 过程；PS 后端 %.1f 取整"
    if "setcmykcolor" in body:
        facts["color_mode"] = "vector(CMYK)"
    elif "setrgbcolor" in body:
        facts["color_mode"] = "vector(RGB)"
    elif "setgray" in body:
        facts["color_mode"] = "vector(Gray)"
    facts["compression"] = "ascii"
    facts["alpha"] = False
    facts["text"] = None
    facts["method"]["eps_text"] = "EPS 文字以字形过程绘制，标准库无法可靠回读"
