"""Split a parsed paper into translatable units with stable ids and locators.

A unit is one paragraph (or heading, caption, footnote) carrying:
  * a stable ``unit_id`` used to join the translation back, so a paragraph can
    never be silently dropped or duplicated;
  * the page and bbox it came from, so a translation can be checked on the page;
  * the section path, so the translator has the context a segment needs;
  * protected spans (citations, figure/table/equation references, numbers with
    units, inline math) replaced by placeholders, because those must survive
    translation byte for byte.

Placeholders use the private-use marker pair ``⟦`` ``⟧`` which a translation
model is unlikely to emit on its own, so a missing or duplicated placeholder is
detectable rather than silently repaired.
"""
from __future__ import annotations

import re

PLACEHOLDER_OPEN = "⟦"
PLACEHOLDER_CLOSE = "⟧"

# Longest patterns first: a figure reference must win over its bare number, and a
# number with a unit over the number alone.
PROTECTED_PATTERNS = [
    ("CIT", re.compile(r"\[\s*\d{1,3}(?:\s*[,;–—-]\s*\d{1,3})*\s*\]")),
    ("CIT", re.compile(r"\(\s*[A-Z][A-Za-z'’.\-]+(?:\s+(?:et\s+al\.?|and\s+[A-Z][A-Za-z'’.\-]+))?"
                       r",?\s*\d{4}[a-z]?\s*(?:[,;]\s*\d{4}[a-z]?)*\s*\)")),
    ("REF", re.compile(r"\b(?:Figures?|Figs?\.?|Tables?|Tab\.?|Equations?|Eqs?\.?|Sections?|Secs?\.?"
                       r"|Algorithms?|Appendices|Appendix)\s*\(?\s*\d{1,2}(?:\.\d{1,3})*\s*\)?")),
    ("MATH", re.compile(r"\$[^$\n]{1,120}\$")),
    ("UNIT", re.compile(r"\b\d{1,3}(?:\.\d+)?(?:\s*[×x]\s*10\s*\^?\s*[-−]?\d+)?\s*"
                        r"(?:%|K|nm|µm|μm|mm|cm|km|kg|mg|µg|μg|ms|µs|μs|ns|Hz|kHz|MHz|GHz|"
                        r"eV|keV|MeV|GeV|TeV|mT|µT|μT|kPa|MPa|GPa|Pa|bar|mbar|mol|mmol|"
                        r"µM|μM|nM|mM|pM|°C|°F|dB|GB|MB|KB|TB|bp|kbp|kDa|Da|AU|ly|"
                        r"M☉|M⊙|L☉|R⊕|M⊕|NA|rpm|fps|dpi|ppm|ppb|Ω|kΩ|MΩ|F|µF|μF|"
                        r"nH|µH|μH|mH|V|mV|kV|A|mA|µA|μA|W|kW|MW|J|kJ|MJ|cal|kcal|"
                        r"s|min|h|d|yr|wt%|at%|vol%|mol%)\b")),
    ("NUM", re.compile(r"(?<![\w.])[-−+]?\d{1,6}(?:[.,]\d+)?(?:[eE][-−+]?\d{1,3})?(?![\w.])")),
]

ABBREVIATIONS = {
    "al", "e.g", "i.e", "fig", "figs", "eq", "eqs", "vs", "cf", "resp", "approx",
    "sec", "secs", "tab", "ref", "refs", "no", "nos", "vol", "pp", "p", "ch",
    "dr", "prof", "st", "mt", "inc", "ltd", "co", "dept", "univ", "min", "max",
    "avg", "std", "ca", "approx", "viz", "et",
}


def _protect(text: str) -> tuple[str, list[dict]]:
    """Replace protected spans with numbered placeholders, longest match first."""
    taken: list[tuple[int, int, str, str]] = []      # start, end, kind, original
    for kind, pattern in PROTECTED_PATTERNS:
        for match in pattern.finditer(text):
            start, end = match.span()
            if any(s < end and start < e for s, e, _, _ in taken):
                continue
            taken.append((start, end, kind, match.group(0).strip()))
    taken = [(s, e, k, o) for s, e, k, o in taken if o]
    taken.sort()

    pieces: list[str] = []
    tokens: list[dict] = []
    cursor = 0
    counters: dict[str, int] = {}
    for start, end, kind, original in taken:
        pieces.append(text[cursor:start])
        counters[kind] = counters.get(kind, 0) + 1
        placeholder = f"{PLACEHOLDER_OPEN}{kind}{counters[kind]}{PLACEHOLDER_CLOSE}"
        tokens.append({
            "placeholder": placeholder,
            "kind": kind,
            "original": original,
        })
        pieces.append(placeholder)
        cursor = end
    pieces.append(text[cursor:])

    protected = "".join(pieces)
    protected = re.sub(r"[ \t]{2,}", " ", protected).strip()
    return protected, tokens


def restore(text: str, tokens: list[dict]) -> str:
    """Put the original spans back into a translated unit."""
    out = text
    for token in tokens:
        out = out.replace(token["placeholder"], token["original"])
    return out


def find_placeholders(text: str) -> list[str]:
    return re.findall(r"⟦([A-Z]+)(\d+)⟧", text)


def split_sentences(text: str) -> list[str]:
    """Sentence split that keeps 'et al.' and 'Fig. 2' from ending a sentence."""
    if not text.strip():
        return []
    candidates = re.split(r"(?<=[.!?])\s+(?=[\"'(\[]?[A-Z0-9])", text)
    sentences: list[str] = []
    for candidate in candidates:
        candidate = candidate.strip()
        if not candidate:
            continue
        if sentences:
            previous = sentences[-1]
            tail = previous.rstrip(".!?").split()[-1].lower() if previous.split() else ""
            if tail in ABBREVIATIONS or tail.rstrip(".") in ABBREVIATIONS:
                sentences[-1] = f"{previous} {candidate}"
                continue
        sentences.append(candidate)
    return sentences


TRANSLATABLE_KINDS = {"body", "heading", "caption", "footnote", "list"}
SKIP_KINDS = {"headerfooter", "table", "heading-number"}


def _paragraph_gap(prev: dict, cur: dict) -> bool:
    """True when ``cur`` starts a new paragraph rather than continuing ``prev``."""
    if prev["page"] != cur["page"]:
        return True
    if prev.get("column") != cur.get("column"):
        return True
    gap = cur["bbox"][1] - prev["bbox"][3]
    height = max(1.0, prev["bbox"][3] - prev["bbox"][1])
    # Scale the allowance with the line height: a wrapped paragraph inside a page
    # has a normal leading gap, while a new paragraph adds extra space.
    return gap > max(3.5, 0.6 * height)


def _merge_continuations(units: list[dict]) -> list[dict]:
    """Join a unit that was cut mid-sentence onto the one before it.

    A page-wide text box can emit wrapped lines as separate blocks, which leaves a
    fragment starting with a lower-case word. That is never a new paragraph, and
    leaving it apart would make the bilingual table look like a dropped sentence.
    """
    merged: list[dict] = []
    for unit in units:
        if merged:
            previous = merged[-1]
            starts_lower = unit["source"][:1].islower()
            ends_open = not re.search(r"[.!?:;]\s*$", previous["source"])
            same_flow = previous["kind"] in {"body", "list"} and unit["kind"] == "body"
            if same_flow and starts_lower and ends_open:
                combined = f"{previous['source'].rstrip()}- {unit['source']}" if \
                    previous["source"].rstrip().endswith("-") else \
                    f"{previous['source'].rstrip()} {unit['source']}"
                combined = re.sub(r"(\w)- (\w)", r"\1\2", combined)
                protected, tokens = _protect(combined)
                previous.update({
                    "source": combined,
                    "protected": protected,
                    "tokens": tokens,
                    "sentences": split_sentences(combined),
                    "chars": len(combined),
                    "words": len(combined.split()),
                    "bbox": [
                        min(previous["bbox"][0], unit["bbox"][0]),
                        min(previous["bbox"][1], unit["bbox"][1]),
                        max(previous["bbox"][2], unit["bbox"][2]),
                        max(previous["bbox"][3], unit["bbox"][3]),
                    ],
                })
                continue
        merged.append(unit)

    return merged


def build_units(model: dict) -> list[dict]:
    """Group the parser's blocks into translatable units with ids and locators."""
    blocks = [
        b for b in model.get("blocks", [])
        if b["kind"] in TRANSLATABLE_KINDS and b["text"].strip()
    ]
    groups: list[list[dict]] = []
    for block in blocks:
        if block["kind"] in {"body", "list"} and groups and groups[-1][0]["kind"] in {"body", "list"}:
            if not _paragraph_gap(groups[-1][-1], block):
                groups[-1].append(block)
                continue
        groups.append([block])

    # Section path for context.
    section_of_line: dict[tuple[int, int], str] = {}
    headings = [b for b in model.get("blocks", []) if b["kind"] == "heading"]
    current = ""
    heading_text = {id(h): h["text"] for h in headings}
    for block in model.get("blocks", []):
        if block["kind"] == "heading":
            current = block["text"]
        section_of_line[(block["page"], block["bbox"][1])] = current

    units: list[dict] = []
    for index, group in enumerate(groups, start=1):
        head = group[0]
        text = " ".join(" ".join(b["text"].split()) for b in group)
        # Join hyphenated line breaks inside one paragraph.
        text = re.sub(r"(\w)- (\w)", r"\1\2", text)
        protected, tokens = _protect(text)
        kind = head["kind"]
        if kind == "heading" and len(group) > 1:
            kind = "body"
        units.append({
            "unit_id": f"u{index:04d}",
            "kind": kind,
            "page": head["page"],
            "bbox": [
                min(b["bbox"][0] for b in group),
                min(b["bbox"][1] for b in group),
                max(b["bbox"][2] for b in group),
                max(b["bbox"][3] for b in group),
            ],
            "section": section_of_line.get((head["page"], head["bbox"][1]), ""),
            "source": text,
            "protected": protected,
            "tokens": tokens,
            "sentences": split_sentences(text),
            "chars": len(text),
            "words": len(text.split()),
        })

    title = (model.get("metadata") or {}).get("title") or ""
    units = _merge_continuations(units)
    title_key = re.sub(r"\s+", " ", title).strip().lower()
    if title_key:
        # The same title usually also arrives as a heading block; keep one unit.
        units = [
            u for u in units
            if re.sub(r"\s+", " ", u["source"]).strip().lower() != title_key
        ]
    if title:
        protected, tokens = _protect(title)
        units.insert(0, {
            "unit_id": "u0000",
            "kind": "title",
            "page": (model.get("metadata") or {}).get("title_page") or 1,
            "bbox": (model.get("metadata") or {}).get("title_bbox") or [],
            "section": "",
            "source": title,
            "protected": protected,
            "tokens": tokens,
            "sentences": split_sentences(title),
            "chars": len(title),
            "words": len(title.split()),
        })
    for index, unit in enumerate(units):
        unit["unit_id"] = f"u{index:04d}"
    return units


def unit_stats(units: list[dict]) -> dict:
    by_kind: dict[str, int] = {}
    for unit in units:
        by_kind[unit["kind"]] = by_kind.get(unit["kind"], 0) + 1
    return {
        "units": len(units),
        "units_by_kind": by_kind,
        "characters": sum(u["chars"] for u in units),
        "words": sum(u["words"] for u in units),
        "protected_tokens": sum(len(u["tokens"]) for u in units),
        "sentences": sum(len(u["sentences"]) for u in units),
        "pages_covered": len({u["page"] for u in units}),
    }
