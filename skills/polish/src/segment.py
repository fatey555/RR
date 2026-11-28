"""Segment a draft into sentences and protect the spans polish must never touch.

Polishing is only safe if the things that carry meaning are held out of the way
first. Numbers, units, citation numbers, figure/table/equation references, inline
math and identifiers are replaced by placeholders before any rule runs, and put
back afterwards. A rule therefore cannot alter them even by accident, and the
verifier can prove they came through unchanged.

Sentence ids are stable: they are assigned from the original text order, so an edit
record and the polished output can always be lined up again.
"""
from __future__ import annotations

import re

OPEN, CLOSE = "⟦", "⟧"

# Ordered: the longer, more specific spans must win over the bare numbers.
PROTECTED = [
    ("MATH", re.compile(r"\$\$?[^$\n]{1,200}\$\$?")),
    ("MATH", re.compile(r"\\\([^)\n]{1,200}\\\)")),
    ("CITE", re.compile(r"\[\s*\d{1,3}(?:\s*[,;–—-]\s*\d{1,3})*\s*\]")),
    ("CITE", re.compile(r"\(\s*[A-Z][A-Za-z'’.\-]+(?:\s+(?:et\s+al\.?|and\s+[A-Z][A-Za-z'’.\-]+))?"
                        r",?\s*\d{4}[a-z]?\s*\)")),
    ("REF", re.compile(r"\b(?:Figures?|Figs?\.?|Tables?|Tab\.?|Equations?|Eqs?\.?|Sections?|Secs?\.?"
                       r"|Algorithms?|Appendices|Appendix|Supplementary)\s*\(?\s*\d{1,2}(?:\.\d{1,3})*\s*\)?")),
    ("URL", re.compile(r"https?://[^\s<>\)]{4,200}")),
    ("DOI", re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")),
    ("UNIT", re.compile(r"(?<![\w.])-?\d{1,6}(?:\.\d+)?\s*"
                        r"(?:%|K|nm|µm|μm|mm|cm|km|kg|mg|g|ms|µs|μs|ns|s|h|Hz|kHz|MHz|GHz|"
                        r"eV|keV|MeV|GeV|T|mT|A|V|W|Pa|kPa|MPa|bar|mol|mM|µM|μM|nM|°C|dB|GB|MB)\b")),
    ("NUM", re.compile(r"(?<![\w.])-?\d{1,6}(?:[.,]\d+)?(?:[eE][-+]?\d{1,3})?(?![\w.])")),
]

SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[\"'(\[]?[A-Z0-9])")
ABBREVIATIONS = {"al", "e.g", "i.e", "fig", "figs", "eq", "eqs", "vs", "cf", "ref", "refs",
                 "sec", "tab", "no", "approx", "resp", "i.e.", "e.g."}


def protect(text: str) -> tuple[str, list[dict]]:
    """Replace protected spans with numbered placeholders."""
    taken: list[tuple[int, int, str, str]] = []
    for kind, pattern in PROTECTED:
        for match in pattern.finditer(text):
            start, end = match.span()
            if any(s < end and start < e for s, e, _, _ in taken):
                continue
            taken.append((start, end, kind, match.group(0)))
    taken.sort()

    pieces: list[str] = []
    tokens: list[dict] = []
    cursor = 0
    counters: dict[str, int] = {}
    for start, end, kind, original in taken:
        pieces.append(text[cursor:start])
        counters[kind] = counters.get(kind, 0) + 1
        placeholder = f"{OPEN}{kind}{counters[kind]}{CLOSE}"
        tokens.append({"placeholder": placeholder, "kind": kind, "original": original})
        pieces.append(placeholder)
        cursor = end
    pieces.append(text[cursor:])
    return "".join(pieces), tokens


def restore(text: str, tokens: list[dict]) -> str:
    out = text
    for token in tokens:
        out = out.replace(token["placeholder"], token["original"])
    return out


def split_sentences(text: str) -> list[str]:
    """Sentence split that keeps 'et al.' and 'Fig. 2' from ending a sentence."""
    raw = SENTENCE_SPLIT.split(text)
    merged: list[str] = []
    for piece in raw:
        piece = piece.strip()
        if not piece:
            continue
        if merged:
            tail = merged[-1].rstrip(".!?").split()[-1].lower() if merged[-1].split() else ""
            if tail in ABBREVIATIONS or tail.rstrip(".") in ABBREVIATIONS:
                merged[-1] = f"{merged[-1]} {piece}"
                continue
        merged.append(piece)
    return merged


def segment(text: str) -> list[dict]:
    """Paragraphs -> sentences, each with an id, its placeholders and offsets."""
    units: list[dict] = []
    paragraphs = [p for p in re.split(r"\n\s*\n", text) if p.strip()]
    for paragraph_index, paragraph in enumerate(paragraphs):
        protected_paragraph, paragraph_tokens = protect(paragraph.strip())
        for sentence in split_sentences(protected_paragraph):
            tokens = [t for t in paragraph_tokens if t["placeholder"] in sentence]
            units.append({
                "sentence_id": f"s{len(units) + 1:03d}",
                "paragraph_index": paragraph_index,
                "protected": sentence,
                "original": restore(sentence, tokens),
                "tokens": tokens,
                "words": len(sentence.split()),
            })
    return units


def token_multiset(units: list[dict]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for unit in units:
        for token in unit["tokens"]:
            key = token["original"]
            counts[key] = counts.get(key, 0) + 1
    return counts
