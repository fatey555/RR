"""Render the deck to PDF + page PNGs with whatever converter the machine has.

Order: LibreOffice (soffice / libreoffice, including the usual install paths), then
PowerPoint COM automation on Windows, then nothing — in which case the caller says so
and the Skill instructs the agent to use the environment's office-renderer tool and
place the PDF at presentation.pdf before re-verifying.

No fake preview is produced: if no real renderer is available, no preview is claimed.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SOFFICE_PATHS = [
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    "/usr/bin/soffice", "/usr/bin/libreoffice", "/usr/local/bin/soffice",
    "/opt/libreoffice/program/soffice", "/snap/bin/libreoffice",
]


def find_soffice() -> str | None:
    for name in ("soffice", "libreoffice"):
        path = shutil.which(name)
        if path:
            return path
    for path in SOFFICE_PATHS:
        if Path(path).is_file():
            return path
    return None


def _render_soffice(soffice: str, pptx: Path, out_pdf: Path) -> str | None:
    out_dir = out_pdf.parent
    cmd = [soffice, "--headless", "--norestore", "--convert-to", "pdf",
           "--outdir", str(out_dir), str(pptx)]
    try:
        subprocess.run(cmd, capture_output=True, text=True, timeout=300,
                       env={**os.environ, "HOME": os.environ.get("HOME", str(Path.home()))})
    except (OSError, subprocess.SubprocessError) as exc:
        return f"soffice failed: {exc}"
    produced = out_dir / (pptx.stem + ".pdf")
    if produced.is_file() and produced != out_pdf:
        try:
            produced.replace(out_pdf)
        except OSError:
            pass
    if out_pdf.is_file() and out_pdf.stat().st_size > 0:
        return None
    return "soffice produced no PDF"


def _render_powerpoint(pptx: Path, out_pdf: Path) -> str | None:
    if os.name != "nt":
        return "PowerPoint COM is Windows-only"
    script = (
        "param([string]$Pptx,[string]$Pdf)\n"
        "$ErrorActionPreference='Stop'\n"
        "$app = New-Object -ComObject PowerPoint.Application\n"
        "try {\n"
        "  $pres = $app.Presentations.Open($Pptx, $false, $false, $false)\n"
        "  try { $pres.SaveAs($Pdf, 32) } finally { $pres.Close() }\n"
        "} finally { $app.Quit() }\n")
    with tempfile.TemporaryDirectory() as tmp:
        ps1 = Path(tmp) / "render.ps1"
        ps1.write_text(script, encoding="utf-8")
        try:
            result = subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1),
                 str(pptx), str(out_pdf)], capture_output=True, text=True, timeout=300)
        except (OSError, subprocess.SubprocessError) as exc:
            return f"PowerPoint COM failed: {exc}"
    if out_pdf.is_file() and out_pdf.stat().st_size > 0:
        return None
    return ("PowerPoint COM produced no PDF: "
            + (result.stderr or result.stdout or "").strip()[:200])


def pdf_to_pngs(pdf: Path, previews_dir: Path, dpi: int = 110) -> list[str]:
    previews_dir.mkdir(parents=True, exist_ok=True)
    try:
        import pymupdf
    except ImportError:
        return []
    out = []
    try:
        doc = pymupdf.open(str(pdf))
    except Exception:
        return []
    for index, page in enumerate(doc, start=1):
        target = previews_dir / f"slide-{index:02d}.png"
        try:
            page.get_pixmap(dpi=dpi).save(str(target))
            out.append(str(target))
        except Exception:
            continue
    doc.close()
    return out


def render(pptx: Path, out_dir: Path) -> dict:
    out_pdf = out_dir / "presentation.pdf"
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    note = None
    tool = None
    soffice = find_soffice()
    if soffice:
        note = _render_soffice(soffice, pptx, out_pdf)
        tool = "soffice"
    if not out_pdf.is_file():
        note2 = _render_powerpoint(pptx, out_pdf)
        tool = "powerpoint-com"
        note = note2 or note
        if out_pdf.is_file():
            note = None
    previews: list[str] = []
    pages = 0
    if out_pdf.is_file():
        previews = pdf_to_pngs(out_pdf, out_dir / "previews")
        try:
            import pymupdf
            pages = pymupdf.open(str(out_pdf)).page_count
        except Exception:
            pages = len(previews)
    return {"available": out_pdf.is_file(), "tool": tool if out_pdf.is_file() else None,
            "pdf": "presentation.pdf" if out_pdf.is_file() else None,
            "previews": [str(Path(p).relative_to(out_dir)).replace("\\", "/") for p in previews],
            "pages": pages, "note": note or ("" if out_pdf.is_file() else "no PDF renderer available")}


def load_render_record(out_dir: Path) -> dict:
    path = out_dir / "render_record.json"
    if path.is_file():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {"available": False, "note": "no render_record.json"}
