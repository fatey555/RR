"""Structure recognition: sections, headings, abstract, references, captions.

Everything is decided from measurable layout facts (size relative to the body
size, boldness, numbering pattern, position) so the same rules work across
publishers without a per-journal template.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .layout import CAPTION_RE, KNOWN_HEADINGS, NUMBERED_HEADING_RE, Line

BOLD_FONT_RE = re.compile(r"(Bold|Medi|Semibold|SemiBold|Heavy|Black|Demi)", re.IGNORECASE)
BOLD_FLAG = 1 << 4

ABSTRACT_TITLES = {"abstract", "summary"}
REFERENCES_TITLES = {"references", "bibliography", "literature cited"}
APPENDIX_RE = re.compile(r"^\s*(?:Appendix|Appendices)\b", re.IGNORECASE)


def is_bold(line: Line) -> bool:
    if any(span.flags & BOLD_FLAG for span in line.spans):
        return True
    return any(BOLD_FONT_RE.search(span.font) for span in line.spans)


def heading_level(line: Line, base_size: float) -> int:
    """0 = not a heading, 1..4 = depth."""
    text = line.text.strip()
    if not text or len(text) > 120:
        return 0

    numbered = NUMBERED_HEADING_RE.match(text)
    if numbered:
        depth = numbered.group(1).count(".") + 1
        if is_bold(line) or line.size >= base_size - 0.2:
            return min(depth, 4)

    bare = text.rstrip(" .:").lower()
    if bare in KNOWN_HEADINGS and len(text) <= 40:
        # A known title is a heading when it is bold, larger, or a lone short line.
        if is_bold(line) or line.size > base_size + 0.5:
            return 1

    if APPENDIX_RE.match(text) and (is_bold(line) or line.size > base_size + 0.5):
        return 1

    # Unnumbered but visibly a heading: larger type, short, no sentence-ending stop.
    if line.size > base_size + 0.9 and len(text) <= 110 and not text.endswith((".", ",", ";")):
        return 1
    if is_bold(line) and line.size >= base_size + 0.4 and len(text) <= 80 and not text.endswith("."):
        return 1
    return 0


@dataclass
class Section:
    title: str
    level: int
    number: str | None
    page: int
    bbox: list[float]
    lines: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "number": self.number,
            "level": self.level,
            "page": self.page + 1,
            "bbox": self.bbox,
            "line_count": len(self.lines),
            "paragraphs": paragraphs(self.lines),
        }


def paragraphs(lines: list[dict]) -> list[dict]:
    """Reassemble paragraphs: a new paragraph starts at a line that begins low
    in its column or after a vertical gap, and never inside a hyphenated word."""
    out: list[dict] = []
    current: list[dict] = []
    prev: dict | None = None
    for line in lines:
        if line.get("kind") != "body":
            continue
        if prev is None:
            current = [line]
        else:
            same_page = line["page"] == prev["page"]
            gap = line["bbox"][1] - prev["bbox"][3]
            column_changed = line.get("column") != prev.get("column")
            hyphenated = prev["text"].rstrip().endswith("-")
            if same_page and not column_changed and gap < 4.0:
                current.append(line)
            else:
                out.append(_flush(current))
                current = [line]
        prev = line
    if current:
        out.append(_flush(current))
    return [p for p in out if p["text"]]


def _flush(group: list[dict]) -> dict:
    text = ""
    for i, line in enumerate(group):
        piece = line["text"]
        if i and text.endswith("-"):
            text = text[:-1] + piece            # join a hyphenated break
        else:
            text = f"{text} {piece}" if text else piece
    return {
        "text": text.strip(),
        "page": group[0]["page"],
        "bbox": [
            min(l["bbox"][0] for l in group),
            min(l["bbox"][1] for l in group),
            max(l["bbox"][2] for l in group),
            max(l["bbox"][3] for l in group),
        ],
        "line_ids": [l.get("id") for l in group],
    }


NUMBER_ONLY_RE = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2}){0,3})\.?\s*$")


def merge_split_numbers(ordered: list[Line]) -> None:
    """Reattach a section number that the PDF set on its own line.

    Many publishers typeset "3.1" in one font and the title in another, which
    makes PyMuPDF emit two lines. Left apart, every heading looks unnumbered and
    the hierarchy collapses to one level.
    """
    for i, line in enumerate(ordered):
        if line.kind in {"headerfooter", "footnote", "table"}:
            continue
        match = NUMBER_ONLY_RE.match(line.text)
        if not match:
            continue
        if i + 1 >= len(ordered):
            continue
        nxt = ordered[i + 1]
        if nxt.page != line.page or nxt.kind in {"table", "footnote", "headerfooter"}:
            continue
        if abs(nxt.y0 - line.y0) > 3.5 or nxt.x0 < line.x1 - 3:
            continue
        if len(nxt.text.strip()) > 90:
            continue
        nxt.text = f"{match.group(1)} {nxt.text.strip()}"
        line.kind = "heading-number"
        line.reason = f"section number split onto its own line; merged into {nxt.text[:48]!r}"


def classify_lines(ordered: list[Line], base_size: float) -> None:
    """Assign line.kind in place using layout and text cues."""
    merge_split_numbers(ordered)
    for line in ordered:
        if line.kind in {"headerfooter", "footnote", "table", "heading-number"}:
            continue
        text = line.text.strip()
        if not text:
            continue
        level = heading_level(line, base_size)
        if level:
            line.kind = "heading"
            line.reason = f"heading L{level} (size {line.size:.1f} vs body {base_size:.1f}, bold={is_bold(line)})"
            continue
        if CAPTION_RE.match(text) and len(text) < 400:
            line.kind = "caption"
            line.reason = "caption marker at line start"
            continue
        if text.startswith(("•", "-", "–", "*", "·")) and len(text) > 2:
            line.kind = "list"
            line.reason = "bullet marker"
            continue
        line.kind = "body"
        line.reason = "body text"


def group_sections(ordered: list[Line], base_size: float) -> tuple[list[Section], dict]:
    """Split the ordered stream at headings and collect special sections."""
    sections: list[Section] = []
    current: Section | None = None
    in_references = False

    for line in ordered:
        if line.kind == "heading":
            num = NUMBERED_HEADING_RE.match(line.text)
            current = Section(
                title=line.text.strip(),
                level=heading_level(line, base_size) or 1,
                number=num.group(1) if num else None,
                page=line.page,
                bbox=[round(v, 1) for v in line.bbox],
            )
            sections.append(current)
            bare = line.text.strip().rstrip(" .:").lower()
            in_references = bare in REFERENCES_TITLES
            continue
        if current is None:
            current = Section(title="(front matter)", level=1, number=None,
                              page=line.page, bbox=[round(v, 1) for v in line.bbox])
            sections.append(current)
        current.lines.append(line.to_dict())

    special = {
        "abstract_section": next(
            (s for s in sections if s.title.strip().rstrip(" .:").lower() in ABSTRACT_TITLES),
            None,
        ),
        "references_section": next(
            (s for s in sections if s.title.strip().rstrip(" .:").lower() in REFERENCES_TITLES),
            None,
        ),
    }
    return sections, special


def extract_metadata(pages_lines: dict[int, list[Line]], base_size: float) -> dict:
    """Title, authors and affiliations from the first page's largest type."""
    if not pages_lines:
        return {}
    first = [ln for ln in pages_lines[min(pages_lines)] if ln.kind not in {"headerfooter", "footnote"}]
    if not first:
        return {}
    top = sorted(first, key=lambda ln: ln.y0)[:14]
    sizes = sorted({round(ln.size, 1) for ln in top}, reverse=True)
    title_size = sizes[0] if sizes else base_size
    title_lines = [ln for ln in top if abs(ln.size - title_size) <= 0.4]
    title = " ".join(ln.text.strip() for ln in sorted(title_lines, key=lambda l: l.y0))

    below = [ln for ln in top if ln.y0 > max((l.y1 for l in title_lines), default=0) + 2]
    author_lines = [ln for ln in below if abs(ln.size - base_size) <= 1.2 and not CAPTION_RE.match(ln.text)][:4]
    authors = " ".join(ln.text.strip() for ln in author_lines)

    return {
        "title": title.strip(),
        "title_page": title_lines[0].page + 1 if title_lines else None,
        "title_bbox": [round(v, 1) for v in title_lines[0].bbox] if title_lines else None,
        "authors_line": authors.strip(),
        "authors_page": author_lines[0].page + 1 if author_lines else None,
        "authors_bbox": [round(v, 1) for v in author_lines[0].bbox] if author_lines else None,
    }


def detect_figures(doc, pages_lines: dict[int, list[Line]]) -> list[dict]:
    """Raster images and vector drawings, each with the caption nearest below.

    A figure drawn with vector commands has no image object, so a "Figure N"
    caption with no raster image above it is paired with the union of the
    drawings in the region above that caption.
    """
    figures: list[dict] = []
    captions = [
        ln for lines in pages_lines.values() for ln in lines if ln.kind == "caption"
    ]
    claimed: set[tuple[int, int]] = set()

    for pno in range(doc.page_count):
        try:
            infos = doc[pno].get_image_info()
        except Exception:
            infos = []
        for i, info in enumerate(infos):
            bbox = tuple(round(v, 1) for v in info.get("bbox", (0, 0, 0, 0)))
            if bbox[2] - bbox[0] < 20 or bbox[3] - bbox[1] < 20:
                continue
            cands = [
                ln for ln in captions
                if ln.page == pno and ln.y0 >= bbox[3] - 6 and not ln.text.startswith("Table")
            ]
            near = min(cands, key=lambda ln: ln.y0) if cands else None
            if near is not None:
                claimed.add((pno, id(near)))
            figures.append({
                "page": pno + 1,
                "index_on_page": i,
                "source": "raster",
                "bbox": list(bbox),
                "caption": near.text if near else None,
                "caption_page": (near.page + 1) if near else None,
                "caption_bbox": [round(v, 1) for v in near.bbox] if near else None,
            })

    # Vector figures: a figure caption with no raster image claimed above it.
    for caption in captions:
        if (caption.page, id(caption)) in claimed:
            continue
        if not re.match(r"^\s*(?:Figure|Fig\.|FIGURE)\s*[0-9]", caption.text):
            continue
        try:
            drawings = doc[caption.page].get_drawings()
        except Exception:
            drawings = []
        region = [
            d["rect"] for d in drawings
            if d.get("rect") is not None
            and d["rect"].y1 <= caption.y0 + 2
            and d["rect"].y0 >= caption.y0 - 320
            and d["rect"].width > 20 and d["rect"].height > 10
        ]
        if not region:
            continue
        x0 = min(r.x0 for r in region)
        y0 = min(r.y0 for r in region)
        x1 = max(r.x1 for r in region)
        y1 = max(r.y1 for r in region)
        figures.append({
            "page": caption.page + 1,
            "index_on_page": len(region),
            "source": "vector",
            "bbox": [round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)],
            "caption": caption.text,
            "caption_page": caption.page + 1,
            "caption_bbox": [round(v, 1) for v in caption.bbox],
        })

    figures.sort(key=lambda f: (f["page"], f["bbox"][1], f["bbox"][0]))
    return figures
