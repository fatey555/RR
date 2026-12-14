"""Read the paper PDF as facts, not guesses.

Extracts page texts, section windows, figure/table captions with their paper page,
a crop of the evidence region for each caption, the title and the abstract. Every
later slide claim is a sentence taken from here, so the verifier can check that the
numbers and figure references on the slides exist in the paper.
"""
from __future__ import annotations

import re
from pathlib import Path

import pymupdf

HEADING = re.compile(
    r"^\s*(?:\d+(?:\.\d+)*\.?\s*)?(abstract|introduction|background|related work|"
    r"materials and methods|methods?|methodology|approach|experimental(?: setup)?|"
    r"experiments?|results?(?: and discussion)?|discussion|limitations?(?: and future work)?|"
    r"future work|conclusions?|references|acknowledg(?:e)?ments?|appendix)\s*[:.]?\s*$",
    re.IGNORECASE)
CAPTION = re.compile(
    r"^(?:Fig(?:ure)?\.?\s*(\d+)\s*[.:]\s*(.+)|\s*Table\s*(\d+)\s*[.:]\s*(.+))$",
    re.IGNORECASE)


def section_key(name: str) -> str:
    low = name.strip().lower().replace(".", "")
    if low.startswith("materials and methods") or low in {"methods", "method", "methodology",
                                                           "approach", "experimental",
                                                           "experimental setup", "experiments",
                                                           "experiment"}:
        return "methods"
    if low.startswith("result") or low == "experiments":
        return "results"
    if low.startswith("discussion"):
        return "discussion"
    if low.startswith("limitation") or low == "future work":
        return "limitations"
    if low.startswith("conclusion"):
        return "conclusion"
    if low.startswith("intro"):
        return "introduction"
    if low.startswith("related") or low == "background":
        return "background"
    if low == "abstract":
        return "abstract"
    if low.startswith("reference"):
        return "references"
    if low.startswith("acknowledg"):
        return "acknowledgements"
    return low


def _norm(text: str) -> str:
    return " ".join(str(text).split())


def load(path: str | Path, work_dir: Path | None = None) -> dict:
    path = Path(path)
    doc = pymupdf.open(str(path))
    pages = [page.get_text("text") for page in doc]
    work_dir = Path(work_dir) if work_dir else path.parent / "_paper"
    fig_dir = work_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)

    # ---- title: largest text on page 1 ----
    title = ""
    try:
        spans = []
        for block in doc[0].get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    text = _norm(span.get("text"))
                    if text:
                        spans.append((float(span.get("size", 0)), text))
        if spans:
            biggest = max(size for size, _ in spans)
            title = _norm(" ".join(text for size, text in spans if size >= biggest - 0.5))
    except Exception:
        title = ""
    if not title:
        for line in pages[0].splitlines():
            if line.strip():
                title = _norm(line)
                break

    # ---- sections ----
    sections: list[dict] = []
    current = {"name": "preamble", "key": "preamble", "page": 1, "lines": []}
    for page_no, text in enumerate(pages, start=1):
        for line in text.splitlines():
            match = HEADING.match(line.strip())
            if match:
                sections.append({"name": current["name"], "key": current["key"],
                                 "page": current["page"],
                                 "text": "\n".join(current["lines"]).strip()})
                name = _norm(line)
                current = {"name": name, "key": section_key(match.group(1)), "page": page_no,
                           "lines": []}
            else:
                current["lines"].append(line)
    sections.append({"name": current["name"], "key": current["key"], "page": current["page"],
                     "text": "\n".join(current["lines"]).strip()})
    by_key: dict[str, list[dict]] = {}
    for section in sections:
        if section["text"]:
            by_key.setdefault(section["key"], []).append(section)

    # ---- figures and tables ----
    evidence: list[dict] = []
    for page_no, page in enumerate(doc, start=1):
        page_height = page.rect.height
        for block in page.get_text("blocks"):
            if block[6] != 0:
                continue
            text = _norm(block[4])
            match = CAPTION.match(text)
            if not match:
                continue
            if match.group(1):
                kind, number, caption = "figure", int(match.group(1)), _norm(match.group(2))
                label = f"Fig. {number}"
            else:
                kind, number, caption = "table", int(match.group(3)), _norm(match.group(4))
                label = f"Table {number}"
            y0, y1 = float(block[1]), float(block[3])
            region = None
            if work_dir:
                width = page.rect.width
                clip = None
                try:
                    image_rects = []
                    for image in page.get_images(full=True):
                        for rect in page.get_image_rects(image[0]):
                            image_rects.append(rect)
                    above = [r for r in image_rects if r.y1 <= y0 + 4]
                    below = [r for r in image_rects if r.y0 >= y1 - 4]
                    picked = (max(above, key=lambda r: r.y1) if above
                              else (min(below, key=lambda r: r.y0) if below else None))
                    if picked is not None:
                        clip = pymupdf.Rect(picked.x0 - 4, picked.y0 - 4,
                                            picked.x1 + 4, picked.y1 + 4)
                except Exception:
                    clip = None
                if clip is None:
                    if y0 > 0.45 * page_height:
                        clip = pymupdf.Rect(0.06 * width, 0.04 * page_height, 0.94 * width,
                                            max(0.05 * page_height, y0 - 6))
                    else:
                        clip = pymupdf.Rect(0.06 * width,
                                            min(page_height - 0.05 * page_height, y1 + 6),
                                            0.94 * width, 0.96 * page_height)
                if clip.height > 40 and clip.width > 40:
                    image_name = f"{kind}_{number}.png"
                    try:
                        pixmap = page.get_pixmap(dpi=150, clip=clip)
                        pixmap.save(str(fig_dir / image_name))
                        region = str(fig_dir / image_name)
                    except Exception:
                        region = None
            evidence.append({"kind": kind, "number": number, "label": label, "caption": caption,
                             "page": page_no, "region": region})

    full_text = "\n".join(pages)
    numbers = sorted(set(re.findall(r"\d+(?:[.,]\d+)*%?", full_text)))
    return {"path": str(path), "page_count": len(pages), "pages": pages, "title": title,
            "sections": [s for s in sections if s["text"]], "by_key": by_key,
            "evidence": evidence, "full_text": full_text, "numbers": numbers,
            "sentences": sentences(full_text), "figures_dir": str(fig_dir)}


def sentences(text: str) -> list[str]:
    """Split prose into sentences; abbreviations (Fig., Eq., et al.) do not end one."""
    text = _norm(text)
    protected = re.sub(
        r"\b(Fig|Figs|Eq|Eqs|Ref|Refs|No|etc|vs|Dr|Mr|Mrs|Ms|Prof|approx|ca|cf|al|resp|Sec|Vol|pp)\.",
        "\\1\u0001", text)
    protected = protected.replace("e.g.", "e\u0001g\u0001").replace("i.e.", "i\u0001e\u0001")
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(\[])", protected)
    out = []
    for part in parts:
        part = part.replace("\u0001", ".").strip()
        if part:
            out.append(part)
    return out


def section_text(paper: dict, key: str) -> str:
    return "\n".join(s["text"] for s in paper["by_key"].get(key, []))


def section_page(paper: dict, key: str) -> int | None:
    sections = paper["by_key"].get(key, [])
    return sections[0]["page"] if sections else None


def find_evidence(paper: dict, kind: str, number: int) -> dict | None:
    for item in paper["evidence"]:
        if item["kind"] == kind and item["number"] == number:
            return item
    return None


def sentences_for(paper: dict, text: str, limit: int = 3) -> list[str]:
    result = []
    for sentence in sentences(text):
        if len(sentence) > 240:
            continue
        result.append(sentence)
        if len(result) >= limit:
            break
    return result


def sentences_with(paper: dict, needle: str, source: str | None = None, limit: int = 3) -> list[str]:
    pool = sentences(source if source is not None else paper["full_text"])
    low = needle.lower()
    return [s for s in pool if low in s.lower()][:limit]
