"""Apply a technical specification to a matplotlib figure and export the file.

The figure comes from the case's own script (``make_figure()``); this module only
applies the requested size/font/line width/transparency and writes the format.
Physical size is set with ``set_size_inches`` and saved with ``bbox_inches=None`` so
the page is exactly the requested size (no "tight" crop changing it).

Format notes
  * TIFF — rendered at the requested dpi, converted to the requested colour mode,
    saved with the requested compression and a dpi tag matching the pixels.
  * PDF  — vector; ``pdf.fonttype`` 42 embeds TrueType fonts, 3 uses Type 3.
  * EPS  — vector PostScript; same fonttype switch; EPS has no alpha channel, so a
    transparency requirement cannot be met in EPS (reported, never faked).
"""
from __future__ import annotations

import importlib.util
import io
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.text import Text  # noqa: E402
from PIL import Image  # noqa: E402

COMPRESSION = {
    "none": "raw", "raw": "raw", "uncompressed": "raw", "nocompress": "raw",
    "lzw": "tiff_lzw", "tiff_lzw": "tiff_lzw",
    "zip": "tiff_adobe_deflate", "deflate": "tiff_adobe_deflate", "zlib": "tiff_adobe_deflate",
    "adobe_deflate": "tiff_adobe_deflate", "tiff_adobe_deflate": "tiff_adobe_deflate",
    "jpeg": "jpeg", "jpg": "jpeg", "packbits": "packbits",
}


def load_figure(script_path: str | Path):
    """Import the case script and call its make_figure() -> matplotlib Figure."""
    path = Path(script_path).resolve()
    spec = importlib.util.spec_from_file_location(f"figure_script_{path.stem}", str(path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import figure script: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    if not hasattr(module, "make_figure"):
        raise RuntimeError(f"{path.name} does not define make_figure()")
    figure = module.make_figure()
    if figure is None:
        raise RuntimeError("make_figure() returned None")
    return figure


def _all_linewidths(figure):
    """Every artist that has a line width: lines, patches, spines, tick lines."""
    for artist in figure.findobj():
        if hasattr(artist, "get_linewidth"):
            try:
                yield artist
            except Exception:
                continue


def apply_requirements(figure, req: dict) -> dict:
    """Set the size/font/line widths/transparency; report what was changed."""
    changes: dict = {}
    if req.get("width_in") and req.get("height_in"):
        figure.set_size_inches(float(req["width_in"]), float(req["height_in"]))
        changes["figsize"] = [float(req["width_in"]), float(req["height_in"])]
    family = req.get("font_family")
    if family:
        names = [str(family).strip()]
        matplotlib.rcParams["font.family"] = "sans-serif"
        matplotlib.rcParams["font.sans-serif"] = names + [
            name for name in matplotlib.rcParams["font.sans-serif"] if name not in names]
        count = 0
        for artist in figure.findobj(Text):
            try:
                artist.set_fontfamily(names[0])
                count += 1
            except Exception:
                continue
        changes["font_family"] = names[0]
        changes["text_artists"] = count

    line_width = req.get("line_width")
    if line_width:
        count = 0
        for artist in _all_linewidths(figure):
            try:
                artist.set_linewidth(float(line_width))
                if hasattr(artist, "set_markeredgewidth"):
                    artist.set_markeredgewidth(float(line_width))
                count += 1
            except Exception:
                continue
        changes["line_width"] = float(line_width)
        changes["line_artists"] = count

    changes["transparent"] = bool(req.get("transparent"))
    changes["embed_fonts"] = bool(req.get("embed_fonts", True))
    return changes


def layout_report(figure) -> dict:
    """Measure whether any drawn text falls outside the figure page (clipping risk)."""
    try:
        figure.canvas.draw()
        renderer = figure.canvas.get_renderer()
        tight = figure.get_tightbbox(renderer)  # inches
        w, h = figure.get_size_inches()
        overflow = {"left": max(0.0, -tight.x0), "bottom": max(0.0, -tight.y0),
                    "right": max(0.0, tight.x1 - w), "top": max(0.0, tight.y1 - h)}
        outside = []
        page = figure.bbox
        state = _tick_label_state(figure)
        for artist in figure.findobj(Text):
            try:
                tick_drawn = state.get(id(artist))
                if not artist.get_visible() or (tick_drawn is not None and not bool(tick_drawn)):
                    continue
                bbox = artist.get_window_extent(renderer)
            except Exception:
                continue
            if bbox.x0 < page.x0 - 1 or bbox.y0 < page.y0 - 1 or \
                    bbox.x1 > page.x1 + 1 or bbox.y1 > page.y1 + 1:
                outside.append({"text": artist.get_text()[:40],
                                "overflow_px": round(max(0.0, page.x0 - bbox.x0)
                                                     + max(0.0, bbox.x1 - page.x1), 1)})
        return {"overflow_in": {k: round(v, 3) for k, v in overflow.items()},
                "overflow_any": any(v > 0.002 for v in overflow.values()) or bool(outside),
                "outside_texts": outside[:8], "texts_checked": len(figure.findobj(Text))}
    except Exception as exc:  # pragma: no cover - reported, not hidden
        return {"overflow_in": {}, "overflow_any": None, "outside_texts": [],
                "texts_checked": 0, "error": str(exc)}


def _save_tiff(figure, path: Path, req: dict) -> None:
    dpi = float(req.get("dpi") or 300)
    buffer = io.BytesIO()
    figure.savefig(buffer, format="png", dpi=dpi,
                   transparent=bool(req.get("transparent")))
    buffer.seek(0)
    image = Image.open(buffer)
    image.load()
    mode = str(req.get("color_mode") or "RGB").strip().upper()
    if mode in {"CMYK"}:
        image = image.convert("RGB").convert("CMYK")
    elif mode in {"L", "GRAY", "GRAYSCALE", "GREY", "GREYSCALE"}:
        image = image.convert("L")
    elif mode in {"1", "BINARY"}:
        image = image.convert("1")
    elif mode in {"RGBA"} or bool(req.get("transparent")):
        image = image.convert("RGBA")
    else:
        image = image.convert("RGB")
    compression = COMPRESSION.get(
        str(req.get("compression") or "none").strip().lower(), "tiff_lzw")
    image.save(path, format="TIFF", dpi=(dpi, dpi), compression=compression)


def save_figure(figure, req: dict, out_dir: Path) -> Path:
    """Write the requested format and return the file path."""
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / str(req["file_name"])
    fmt = str(req.get("format") or "PNG").strip().upper()
    dpi = float(req.get("dpi") or 300)
    transparent = bool(req.get("transparent"))
    embed = bool(req.get("embed_fonts", True))
    matplotlib.rcParams["savefig.bbox"] = None
    matplotlib.rcParams["pdf.fonttype"] = 42 if embed else 3
    matplotlib.rcParams["ps.fonttype"] = 42 if embed else 3
    if fmt == "TIFF" or fmt in {"TIF"}:
        _save_tiff(figure, path, req)
    elif fmt == "PDF":
        figure.savefig(path, format="pdf", dpi=dpi, transparent=transparent)
        if _wants_cmyk(req):
            _convert_cmyk(path, "PDF")
    elif fmt == "EPS":
        figure.savefig(path, format="eps", dpi=dpi)
        if _wants_cmyk(req):
            _convert_cmyk(path, "EPS")
    elif fmt == "PNG":
        figure.savefig(path, format="png", dpi=dpi, transparent=transparent)
    elif fmt == "SVG":
        figure.savefig(path, format="svg")
    else:
        raise ValueError(f"unsupported export format: {fmt}")
    return path


def _wants_cmyk(req: dict) -> bool:
    from requirements import color_mode_family
    return color_mode_family(req.get("color_mode")) == "CMYK"


def _ghostscript() -> str | None:
    for name in ("gs", "gswin64c", "gswin32c", "gswin64c.exe", "gswin32c.exe"):
        found = shutil.which(name)
        if found:
            return found
    return None


def _convert_cmyk(path: Path, fmt: str) -> bool:
    """Convert a vector file to DeviceCMYK with Ghostscript when it is installed.

    matplotlib cannot write CMYK PDF/EPS natively. If Ghostscript is absent the
    original RGB file is kept and the preflight report says so (it never claims CMYK).
    """
    gs = _ghostscript()
    if not gs:
        return False
    temp = path.with_name(path.name + ".cmyk")
    device = "pdfwrite" if fmt == "PDF" else "eps2write"
    command = [gs, "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE", f"-sDEVICE={device}",
               "-sColorConversionStrategy=CMYK", "-sProcessColorModel=DeviceCMYK",
               "-dOverrideICC", f"-sOutputFile={temp}", str(path)]
    try:
        result = subprocess.run(command, capture_output=True, timeout=120)
    except Exception:
        return False
    if result.returncode == 0 and temp.is_file() and temp.stat().st_size > 0:
        os.replace(temp, path)
        return True
    try:
        temp.unlink()
    except OSError:
        pass
    return False


def _tick_label_state(figure):
    """Tick label id -> drawn-inside-view. Axis markers outside the view are not drawn."""
    state: dict[int, bool] = {}
    for axes in figure.axes:
        for axis in (axes.xaxis, axes.yaxis):
            low, high = axis.get_view_interval()
            low, high = min(low, high), max(low, high)
            eps = 1e-9 * max(1.0, abs(high - low))
            for tick in list(axis.get_major_ticks()) + list(axis.get_minor_ticks()):
                inside = low - eps <= tick.get_loc() <= high + eps
                for label in (tick.label1, tick.label2):
                    state[id(label)] = inside
    return state


def drawn_texts(figure) -> list[str]:
    """Texts matplotlib will actually paint (visible and not a tick outside the view)."""
    figure.canvas.draw()
    state = _tick_label_state(figure)
    out: list[str] = []
    for artist in figure.findobj(Text):
        try:
            if not artist.get_visible():
                continue
            tick_drawn = state.get(id(artist))
            if tick_drawn is not None and not bool(tick_drawn):
                continue
            text = " ".join(str(artist.get_text()).split())
        except Exception:
            continue
        if text and text not in out:
            out.append(text)
    return out
