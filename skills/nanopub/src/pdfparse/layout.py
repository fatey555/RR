"""Layout analysis: turn a PDF page into ordered, typed, evidence-carrying lines.

The pipeline is deliberately deterministic so the whole parse costs one process
invocation instead of a chain of model round-trips.

    spans -> lines -> drop running headers/footers -> columns -> bands -> order

Every line keeps its page and bbox, so any downstream answer can be traced back
to a rectangle on a page.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from statistics import median

import pymupdf

# Font families that carry mathematics in Computer Modern / Times / STIX output.
MATH_FONT_RE = re.compile(
    r"(CMMI|CMSY|CMEX|CMR\d|MSBM|EUSM|Symbol|MathematicalPi|STIX|"
    r"Asana-Math|LatinModernMath|XITSMath|CambriaMath)",
    re.IGNORECASE,
)
# Characters that almost only appear inside formulas.
MATH_CHARS = set("∑∏∫∂∇√∞≤≥≠≈≡±∓×÷·∈∉⊂⊃∪∩∀∃→←↔⇒⇐αβγδεζηθικλμνξπρστυφχψωΓΔΘΛΞΠΣΦΨΩ")

FOOTNOTE_MARK_RE = re.compile(r"^\s*(?:[*∗†‡§¶]|\d{1,2})\s+")
CAPTION_RE = re.compile(
    r"^\s*(?:Figure|Fig\.|FIGURE|Table|TABLE|Algorithm|Listing|Scheme)\s*"
    r"([0-9]+[A-Za-z]?|[IVX]+)\s*[.:|]",
)
NUMBERED_HEADING_RE = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2}){0,3})\.?\s+\S")
KNOWN_HEADINGS = {
    "abstract", "introduction", "related work", "background", "method",
    "methods", "approach", "experiments", "experimental setup", "results",
    "discussion", "conclusion", "conclusions", "acknowledgements",
    "acknowledgments", "references", "bibliography", "appendix", "supplementary",
}


@dataclass
class Span:
    text: str
    bbox: tuple[float, float, float, float]
    size: float
    font: str
    flags: int

    @property
    def x0(self) -> float:
        return self.bbox[0]

    @property
    def y0(self) -> float:
        return self.bbox[1]

    @property
    def x1(self) -> float:
        return self.bbox[2]

    @property
    def y1(self) -> float:
        return self.bbox[3]

    @property
    def is_math(self) -> bool:
        if MATH_FONT_RE.search(self.font):
            return True
        return any(ch in MATH_CHARS for ch in self.text)


@dataclass
class Line:
    page: int
    bbox: tuple[float, float, float, float]
    spans: list[Span] = field(default_factory=list)
    text: str = ""
    size: float = 0.0
    kind: str = "body"          # body | heading | caption | footnote | headerfooter | list
    column: int = -1
    full_width: bool = False
    band: int = -1
    order: int = -1
    reason: str = ""            # why it was classified this way (audit trail)

    @property
    def x0(self) -> float:
        return self.bbox[0]

    @property
    def y0(self) -> float:
        return self.bbox[1]

    @property
    def x1(self) -> float:
        return self.bbox[2]

    @property
    def y1(self) -> float:
        return self.bbox[3]

    @property
    def math_ratio(self) -> float:
        total = sum(len(s.text) for s in self.spans) or 1
        math = sum(len(s.text) for s in self.spans if s.is_math)
        return math / total

    def to_dict(self) -> dict:
        return {
            "page": self.page + 1,
            "bbox": [round(v, 1) for v in self.bbox],
            "text": self.text,
            "kind": self.kind,
            "column": self.column,
            "band": self.band,
            "order": self.order,
            "size": round(self.size, 2),
            "math_ratio": round(self.math_ratio, 3),
            "reason": self.reason,
        }


# --------------------------------------------------------------------------- #
# span -> line
# --------------------------------------------------------------------------- #

def extract_spans(page: pymupdf.Page, pno: int) -> list[Span]:
    spans: list[Span] = []
    for block in page.get_text("dict")["blocks"]:
        if block.get("type") != 0:
            continue
        for line in block["lines"]:
            for span in line["spans"]:
                text = span["text"]
                if not text.strip():
                    continue
                spans.append(
                    Span(
                        text=text,
                        bbox=tuple(round(v, 2) for v in span["bbox"]),
                        size=float(span["size"]),
                        font=str(span["font"]),
                        flags=int(span.get("flags", 0)),
                    )
                )
    return spans


def _v_overlap(a: Span, b: Span) -> float:
    top = max(a.y0, b.y0)
    bottom = min(a.y1, b.y1)
    return max(0.0, bottom - top)


def build_lines(spans: list[Span], pno: int) -> list[Line]:
    """Kept for callers that only have spans; layout uses :func:`extract_lines`."""
    if not spans:
        return []
    ordered = sorted(spans, key=lambda s: (round(s.y0, 1), s.x0))
    groups: list[list[Span]] = []
    for span in ordered:
        for group in reversed(groups[-6:]):
            head = group[-1]
            min_h = min(head.y1 - head.y0, span.y1 - span.y0) or 1.0
            if _v_overlap(head, span) >= 0.5 * min_h and -2.0 <= span.x0 - head.x1 <= 0.35 * max(head.size, 1.0):
                group.append(span)
                break
        else:
            groups.append([span])
    out = [_make_line(group, pno) for group in groups]
    out.sort(key=lambda ln: (round(ln.y0, 1), ln.x0))
    return out


def _make_line(group: list[Span], pno: int) -> Line:
    group = sorted(group, key=lambda s: s.x0)
    return Line(
        page=pno,
        bbox=(
            min(s.x0 for s in group),
            min(s.y0 for s in group),
            max(s.x1 for s in group),
            max(s.y1 for s in group),
        ),
        spans=group,
        text=join_spans(group),
        size=dominant_size(group),
    )


def extract_lines(page: pymupdf.Page, pno: int) -> list[Line]:
    """Build lines from PyMuPDF's own line grouping.

    PyMuPDF already separates superscripts, math fragments and inline citations
    correctly inside a line; re-deriving line breaks from spans splits those
    apart and corrupts the text. Column problems are fixed later by splitting a
    line only when none of its spans crosses a gutter.
    """
    lines: list[Line] = []
    for block in page.get_text("dict")["blocks"]:
        if block.get("type") != 0:
            continue
        for raw in block["lines"]:
            spans = [
                Span(
                    text=s["text"],
                    bbox=tuple(round(v, 2) for v in s["bbox"]),
                    size=float(s["size"]),
                    font=str(s["font"]),
                    flags=int(s.get("flags", 0)),
                )
                for s in raw["spans"]
                if s["text"].strip()
            ]
            if spans:
                lines.append(_make_line(spans, pno))
    lines.sort(key=lambda ln: (round(ln.y0, 1), ln.x0))
    return lines


def join_spans(group: list[Span]) -> str:
    """Concatenate spans, inserting a space only where the layout has one."""
    parts: list[str] = []
    prev: Span | None = None
    for span in group:
        if prev is not None:
            gap = span.x0 - prev.x1
            at_space = parts and parts[-1].endswith((" ", "\u00a0"))
            starts_space = span.text.startswith((" ", "\u00a0"))
            if gap > 0.22 * max(prev.size, span.size) and not at_space and not starts_space:
                parts.append(" ")
        parts.append(span.text)
        prev = span
    text = "".join(parts)
    text = text.replace("\u00ad", "")       # soft hyphen
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def dominant_size(group: list[Span]) -> float:
    weights: Counter[float] = Counter()
    for span in group:
        weights[round(span.size, 1)] += len(span.text)
    return weights.most_common(1)[0][0] if weights else 0.0


# --------------------------------------------------------------------------- #
# document-level statistics
# --------------------------------------------------------------------------- #

def body_size(pages: dict[int, list[Line]]) -> float:
    weights: Counter[float] = Counter()
    for lines in pages.values():
        for line in lines:
            weights[round(line.size, 1)] += len(line.text)
    return weights.most_common(1)[0][0] if weights else 10.0


def normalize_running(text: str) -> str:
    text = re.sub(r"\d+", "#", text)
    text = re.sub(r"\s+", " ", text).strip().lower()
    return text


def mark_running_headers_footers(pages: dict[int, list[Line]], page_heights: dict[int, float]):
    """A line near the top/bottom edge that repeats across pages is running matter."""
    n_pages = len(pages)
    zone_hits: dict[str, set[int]] = defaultdict(set)
    for pno, lines in pages.items():
        height = page_heights[pno]
        for line in lines:
            in_top = line.y1 <= 0.12 * height
            in_bottom = line.y0 >= 0.88 * height
            if in_top or in_bottom:
                zone_hits[normalize_running(line.text)].add(pno)

    repeated = {k for k, v in zone_hits.items() if len(v) >= max(2, int(0.3 * n_pages))}

    for pno, lines in pages.items():
        height = page_heights[pno]
        for line in lines:
            in_top = line.y1 <= 0.12 * height
            in_bottom = line.y0 >= 0.88 * height
            bare_number = bool(re.fullmatch(r"[\s\-–—]*\d{1,4}[\s\-–—]*", line.text))
            if in_top or in_bottom:
                if normalize_running(line.text) in repeated:
                    line.kind = "headerfooter"
                    line.reason = "repeat-across-pages in top/bottom margin"
                elif bare_number:
                    line.kind = "headerfooter"
                    line.reason = "bare page number in margin"


def mark_footnotes(pages: dict[int, list[Line]], page_heights: dict[int, float], base: float):
    """Small type at the foot of a page, below the body column, is a footnote."""
    for pno, lines in pages.items():
        height = page_heights[pno]
        body_lines = [ln for ln in lines if ln.kind == "body"]
        if not body_lines:
            continue
        # Lowest body baseline in the main text area.
        main = [ln for ln in body_lines if ln.y1 < 0.80 * height]
        cutoff = max((ln.y1 for ln in main), default=0.80 * height)
        for line in lines:
            if line.kind != "body":
                continue
            small = line.size <= base - 0.9
            low = line.y0 > cutoff - 2.0
            if small and low:
                line.kind = "footnote"
                line.reason = f"size {line.size:.1f} < body {base:.1f} below y={cutoff:.0f}"


# --------------------------------------------------------------------------- #
# columns and reading order
# --------------------------------------------------------------------------- #

def find_gutters(lines: list[Line], page_width: float, exclude=()) -> list[tuple[float, float]]:
    """Maximal empty vertical bands inside the text area = column separators.

    Coverage is measured vertically, not as "no line touches this x": a running
    header or a figure label can touch a gutter at one y while the band is still
    empty over the whole column height. A real separator is uncovered for most of
    the text area, which is what the fraction test below encodes.
    """
    body = [
        ln for ln in lines
        if ln.kind in {"body", "heading", "caption", "list"} and not _inside_any(ln.bbox, exclude)
    ]
    if len(body) < 8:
        return []
    left = min(ln.x0 for ln in body)
    right = max(ln.x1 for ln in body)
    top = min(ln.y0 for ln in body)
    bottom = max(ln.y1 for ln in body)
    if right - left < 0.4 * page_width or bottom - top < 50:
        return []

    step = 2.0
    n_x = max(1, int((right - left) / step) + 1)
    n_y = max(1, int((bottom - top) / step) + 1)
    rows: list[bytearray] = [bytearray(n_x) for _ in range(n_y)]
    for line in body:
        y0 = max(0, int((line.y0 - top) / step))
        y1 = min(n_y - 1, int((line.y1 - top) / step))
        x0 = max(0, int((line.x0 - left) / step))
        x1 = min(n_x - 1, int((line.x1 - left) / step))
        for y in range(y0, y1 + 1):
            row = rows[y]
            for x in range(x0, x1 + 1):
                row[x] = 1
    coverage = [0] * n_x
    for row in rows:
        for x in range(n_x):
            coverage[x] += row[x]

    threshold = max(1, int(0.15 * n_y))          # a gutter is covered over <15% of the height

    min_gap = max(8.0, 0.015 * page_width)
    gaps: list[tuple[float, float]] = []
    run_start = None
    for x in range(n_x):
        if coverage[x] <= threshold:
            if run_start is None:
                run_start = x
        else:
            if run_start is not None:
                g0 = left + run_start * step
                g1 = left + x * step
                if g1 - g0 >= min_gap:
                    gaps.append((g0, g1))
                run_start = None
    if run_start is not None:
        g0 = left + run_start * step
        g1 = left + n_x * step
        if g1 - g0 >= min_gap:
            gaps.append((g0, g1))

    # A gutter must sit between two populated column bands.
    interior = []
    for g0, g1 in gaps:
        has_left = any(ln.x1 <= g0 + 2 for ln in body)
        has_right = any(ln.x0 >= g1 - 2 for ln in body)
        if has_left and has_right:
            interior.append((g0, g1))

    # Drop gutters that would leave a sliver narrower than a readable column.
    min_col = 0.10 * page_width
    kept: list[tuple[float, float]] = []
    cursor = left
    for g0, g1 in sorted(interior):
        if g0 - cursor >= min_col and g1 - g0 >= 10.0:
            kept.append((g0, g1))
            cursor = g1

    # A real column separator splits the text into two comparably populated
    # bands. A table's internal grid line has a handful of cells on one side, so
    # requiring a minimum share on both sides rejects it.
    min_share = 0.15 * len(body)
    balanced: list[tuple[float, float]] = []
    for g0, g1 in kept:
        left_count = sum(1 for ln in body if ln.x1 <= g0 + 2)
        right_count = sum(1 for ln in body if ln.x0 >= g1 - 2)
        if left_count >= min_share and right_count >= min_share:
            balanced.append((g0, g1))
    kept = balanced

    while len(kept) > 2:                          # three columns at most
        # Drop the gutter whose removal merges the two thinnest bands.
        best = None
        for i, (g0, g1) in enumerate(kept):
            left_bound = kept[i - 1][1] if i else left
            right_bound = kept[i + 1][0] if i + 1 < len(kept) else right
            width = right_bound - left_bound
            if best is None or width < best[0]:
                best = (width, i)
        kept.pop(best[1] if best else 0)

    # Final balance check: every surviving band has to hold a real share of the
    # text. Side-by-side sub-figures and appendix tables produce narrow bands
    # that pass the width test but are not columns.
    min_band_share = 0.18 * len(body)
    while kept:
        bounds: list[tuple[float, float]] = []
        prev = -1e9
        for g0, g1 in kept:
            bounds.append((prev, g0))
            prev = g1
        bounds.append((prev, 1e9))
        counts = [0] * len(bounds)
        for line in body:
            for i, (a, b) in enumerate(bounds):
                if line.x1 > a + 1 and line.x0 < b - 1:
                    counts[i] += 1
                    break
        thinnest = min(range(len(counts)), key=lambda i: counts[i])
        if counts[thinnest] >= min_band_share:
            break
        drop = thinnest if thinnest < len(kept) else thinnest - 1
        drop = max(0, min(drop, len(kept) - 1))
        kept.pop(drop)

    return kept


def _inside_any(bbox, rects) -> bool:
    """True when a line sits inside a supplied rectangle (a table region)."""
    if not rects:
        return False
    x0, y0, x1, y1 = bbox
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    for rx0, ry0, rx1, ry1 in rects:
        if rx0 - 1 <= cx <= rx1 + 1 and ry0 - 1 <= cy <= ry1 + 1:
            return True
    return False


def _column_of_rect(x0: float, x1: float, bounds: list[tuple[float, float]]) -> int:
    hits = [i for i, (a, b) in enumerate(bounds) if x1 > a + 1 and x0 < b - 1]
    return hits[0] if len(hits) == 1 else -1


def assign_columns(lines: list[Line], gutters: list[tuple[float, float]]):
    """Tag every line with its column, splitting lines that straddle a gutter.

    A line is only split when each of its spans falls cleanly inside one column;
    a title or a full-width caption whose span crosses the gutter stays whole.
    Returns ``(n_columns, lines)`` because splitting can add lines.
    """
    if not gutters:
        for line in lines:
            line.column = 0
            line.full_width = True
        return 1, lines

    bounds: list[tuple[float, float]] = []
    prev = -1e9
    for g0, g1 in sorted(gutters):
        bounds.append((prev, g0))
        prev = g1
    bounds.append((prev, 1e9))

    out: list[Line] = []
    for line in lines:
        cols = {_column_of_rect(s.x0, s.x1, bounds) for s in line.spans}
        if -1 in cols or len(cols) == 1:
            line.column = next(iter(cols)) if -1 not in cols else -1
            line.full_width = line.column == -1
            out.append(line)
            continue

        # Straddles a gutter but every span belongs to one column: split it.
        groups: dict[int, list[Span]] = defaultdict(list)
        for span in line.spans:
            groups[_column_of_rect(span.x0, span.x1, bounds)].append(span)
        for col in sorted(groups):
            sub = _make_line(groups[col], line.page)
            sub.column = col
            sub.full_width = False
            out.append(sub)

    return len(bounds), out


def order_reading(lines: list[Line], n_cols: int) -> list[Line]:
    """Band decomposition: full-width elements cut the page into horizontal bands.

    Inside one band the columns are read left to right, top to bottom, which is
    what stops a two-column page from being interleaved line by line.
    """
    active = [ln for ln in lines if ln.kind in {"body", "heading", "caption", "list", "footnote"}]
    if not active:
        return []

    active.sort(key=lambda ln: (ln.y0, ln.x0))
    bands: list[list[Line]] = []
    current: list[Line] = []
    current_bottom = -1.0
    for line in active:
        if line.full_width and current and line.y0 > current_bottom - 1:
            bands.append(current)
            current = []
        current.append(line)
        current_bottom = max(current_bottom, line.y1)
        if line.full_width:
            bands.append(current)
            current = []
            current_bottom = -1.0
    if current:
        bands.append(current)

    ordered: list[Line] = []
    for bi, band in enumerate(bands):
        band.sort(key=lambda ln: (ln.column if not ln.full_width else -1, round(ln.y0, 1), ln.x0))
        for line in band:
            line.band = bi
            line.order = len(ordered)
            ordered.append(line)
    return ordered
