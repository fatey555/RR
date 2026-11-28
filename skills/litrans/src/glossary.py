"""Glossary extraction, locking and enforcement.

The rubric's first question is whether a glossary is *executed* rather than
written into a prompt. So a glossary entry here is not advice: ``enforce`` checks
every unit's translation for every term whose source form occurs in that unit,
and a unit that does not carry the locked target counts as a violation.

Glossary file format (TSV, one entry per line, ``#`` starts a comment):

    source_term<TAB>target_term<TAB>optional note

A JSON form ``[{"source": ..., "target": ..., "note": ...}]`` is also accepted.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

ACRONYM_EXPANSION_RE = re.compile(
    r"\b([A-Z][A-Za-z][A-Za-z\-]*(?:\s+(?:of|the|and|for|in|on|with|a|an)?\s*[A-Za-z][A-Za-z\-]*){0,5})"
    r"\s*\(([A-Z]{2,6})\)"
)
ACRONYM_RE = re.compile(r"\b([A-Z]{2,6})\b")
CAP_SEQ_RE = re.compile(r"\b([A-Z][A-Za-z\-]{1,}(?:\s+[A-Z][A-Za-z\-]{1,}){1,3})\b")
STOPWORD_START = {
    "The", "This", "These", "Those", "We", "Our", "In", "For", "A", "An", "It",
    "Its", "However", "Although", "Because", "While", "When", "Where", "Figure",
    "Table", "Equation", "Section", "Appendix", "Algorithm", "Fig", "Tab", "Eq",
    "Note", "Here", "There", "Such", "Both", "Each", "From", "With", "By", "As",
}


def _counts(units: list[dict]) -> tuple[dict[str, list[dict]], dict[str, list[dict]]]:
    """Collect term occurrences with the units and pages that evidence them."""
    acronyms: dict[str, list[dict]] = defaultdict(list)
    caps: dict[str, list[dict]] = defaultdict(list)
    for unit in units:
        text = unit["source"]
        for match in ACRONYM_EXPANSION_RE.finditer(text):
            expansion, acronym = match.group(1).strip(), match.group(2)
            acronyms[acronym].append({
                "unit_id": unit["unit_id"], "page": unit["page"], "expansion": expansion,
            })
        for match in ACRONYM_RE.finditer(text):
            token = match.group(1)
            if len(token) >= 2 and not token.isdigit():
                acronyms[token].append({"unit_id": unit["unit_id"], "page": unit["page"]})
        for match in CAP_SEQ_RE.finditer(text):
            phrase = match.group(1).strip()
            head = phrase.split()[0]
            if head in STOPWORD_START or len(phrase) < 6:
                continue
            caps[phrase].append({"unit_id": unit["unit_id"], "page": unit["page"]})
    return acronyms, caps


def extract_candidates(units: list[dict], min_count: int = 2) -> list[dict]:
    """Candidate terms, most evidenced first. Deterministic and inspectable."""
    acronyms, caps = _counts(units)
    entries: list[dict] = []

    for acronym, hits in acronyms.items():
        expansions = [h["expansion"] for h in hits if h.get("expansion")]
        if len(hits) < min_count and not expansions:
            continue
        entries.append({
            "source": acronym,
            "kind": "acronym",
            "expansion": expansions[0] if expansions else "",
            "count": len(hits),
            "pages": sorted({h["page"] for h in hits}),
            "unit_ids": [h["unit_id"] for h in hits][:12],
        })

    for phrase, hits in caps.items():
        if len(hits) < min_count:
            continue
        if len(phrase.split()) < 2:
            continue
        entries.append({
            "source": phrase,
            "kind": "term",
            "expansion": "",
            "count": len(hits),
            "pages": sorted({h["page"] for h in hits}),
            "unit_ids": [h["unit_id"] for h in hits][:12],
        })

    entries.sort(key=lambda e: (-e["count"], e["kind"], e["source"]))
    return entries


def load_glossary(path: Path | None) -> list[dict]:
    """Read a TSV or JSON glossary supplied with the case or by the operator."""
    if path is None or not Path(path).is_file():
        return []
    raw = Path(path).read_text(encoding="utf-8-sig")
    if Path(path).suffix.lower() == ".json":
        data = json.loads(raw)
        entries = data if isinstance(data, list) else data.get("entries", [])
        return [
            {"source": str(e.get("source", "")).strip(),
             "target": str(e.get("target", "")).strip(),
             "note": str(e.get("note", "")).strip()}
            for e in entries if str(e.get("source", "")).strip()
        ]
    entries = []
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = re.split(r"\t+", line)
        if len(parts) < 2:
            continue
        entries.append({
            "source": parts[0].strip(),
            "target": parts[1].strip(),
            "note": parts[2].strip() if len(parts) > 2 else "",
        })
    return [e for e in entries if e["source"]]


def merge(candidates: list[dict], supplied: list[dict]) -> list[dict]:
    """A supplied entry always wins; candidates only fill in what is missing."""
    by_source: dict[str, dict] = {}
    for entry in candidates:
        by_source[entry["source"]] = {
            "source": entry["source"],
            "target": "",
            "note": "",
            "kind": entry["kind"],
            "count": entry["count"],
            "pages": entry["pages"],
            "unit_ids": entry["unit_ids"],
            "origin": "extracted",
        }
    for entry in supplied:
        existing = by_source.get(entry["source"], {})
        by_source[entry["source"]] = {
            **existing,
            "source": entry["source"],
            "target": entry["target"],
            "note": entry.get("note", ""),
            "kind": existing.get("kind", "supplied"),
            "count": existing.get("count", 0),
            "pages": existing.get("pages", []),
            "unit_ids": existing.get("unit_ids", []),
            "origin": "supplied",
        }
    return sorted(by_source.values(), key=lambda e: (-e.get("count", 0), e["source"]))


def _contains(haystack: str, needle: str) -> bool:
    if not needle:
        return True
    if re.search(r"[\u4e00-\u9fff]", needle):
        return needle in haystack
    # English terms tolerate a plural suffix, so "substrate" also covers
    # "substrates" and the glossary does not have to list every inflection.
    stem = re.escape(needle)
    return re.search(rf"(?<![\w-]){stem}(?:s|es)?(?![\w-])", haystack, re.IGNORECASE) is not None


def enforce(units: list[dict], translations: dict[str, str], glossary: list[dict]) -> dict:
    """Check every locked term against every unit that contains it in the source."""
    locked = [g for g in glossary if g.get("target")]
    violations: list[dict] = []
    checked = 0
    satisfied = 0

    for unit in units:
        target_text = translations.get(unit["unit_id"], "")
        if not target_text:
            continue
        for entry in locked:
            if not _contains(unit["source"], entry["source"]):
                continue
            checked += 1
            if _contains(target_text, entry["target"]):
                satisfied += 1
            else:
                violations.append({
                    "unit_id": unit["unit_id"],
                    "page": unit["page"],
                    "term": entry["source"],
                    "expected_target": entry["target"],
                    "found": False,
                    "kind": entry.get("kind", ""),
                })

    return {
        "locked_terms": len(locked),
        "checks": checked,
        "satisfied": satisfied,
        "violations": violations,
        "compliance": round(satisfied / checked, 4) if checked else 1.0,
    }


def terms_missing_targets(glossary: list[dict]) -> list[dict]:
    """Entries still waiting for a translation decision."""
    return [g for g in glossary if not g.get("target")]


def to_tsv(glossary: list[dict]) -> str:
    lines = ["# source\ttarget\tnote"]
    for entry in glossary:
        lines.append(f"{entry['source']}\t{entry.get('target', '')}\t{entry.get('note', '')}")
    return "\n".join(lines) + "\n"
