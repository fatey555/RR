"""Parse a manuscript and its bibliography into comparable records.

Two things have to line up before anything can be checked: the citation markers in
the body, and the bibliographic entries they are supposed to point at. Both are
parsed here into plain records, and each keeps the line it came from so a later
report can say exactly where a problem is.

Supported inputs
  manuscript      .md / .txt, numbered citations ``[3]`` / ``[3,7]`` / ``[3–5]``,
                  or author-year ``(Smith et al., 2020)``
  bibliography    .bib (BibTeX subset), .json (list of objects), or the
                  ``## References`` list inside the manuscript itself

Nothing is invented: an entry exists only if the input contains it, and a citation
exists only if the body contains the marker.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

CITATION_NUM = re.compile(r"\[\s*(\d{1,3}(?:\s*[,;–—-]\s*\d{1,3})*)\s*\]")
CITATION_RANGE = re.compile(r"(\d{1,3})\s*[–—-]\s*(\d{1,3})")
CITATION_AUTHOR_YEAR = re.compile(r"\(([A-Z][A-Za-z'’.\-]+(?:\s+et\s+al\.?)?),?\s*(\d{4})\)")
REF_HEADING = re.compile(r"(?im)^\s*#{0,3}\s*(?:references|bibliography|参考文献)\s*$")
ENTRY_LINE = re.compile(r"^\s*\[(\d{1,3})\]\s*(.+)$")
SUPERSCRIPT_CITE = re.compile(r"\^\{?\[(\d{1,3}(?:\s*,\s*\d{1,3})*)\]\}?\^?")


def split_manuscript(text: str) -> tuple[str, str, list[str]]:
    """Return (body, reference_block, reference_entry_lines)."""
    match = REF_HEADING.search(text)
    if not match:
        return text, "", []
    body = text[: match.start()].rstrip()
    block = text[match.end():].strip()
    entries = [ln for ln in block.splitlines() if ENTRY_LINE.match(ln)]
    return body, block, entries


def parse_citations(body: str) -> list[dict]:
    """Every in-text citation, with its line and the numbers it carries."""
    out: list[dict] = []
    for lineno, line in enumerate(body.splitlines(), start=1):
        for match in CITATION_NUM.finditer(line):
            raw = match.group(1)
            numbers: list[int] = []
            for part in re.split(r"\s*[,;]\s*", raw):
                range_match = CITATION_RANGE.fullmatch(part.strip())
                if range_match:
                    start, end = int(range_match.group(1)), int(range_match.group(2))
                    if start <= end and end - start <= 40:
                        numbers.extend(range(start, end + 1))
                elif part.strip().isdigit():
                    numbers.append(int(part.strip()))
            out.append({
                "kind": "numeric",
                "marker": match.group(0),
                "numbers": numbers,
                "superscript": bool(SUPERSCRIPT_CITE.search(line)),
                "line": lineno,
                "sentence": _sentence_at(line, match.start()),
            })
        for match in CITATION_AUTHOR_YEAR.finditer(line):
            out.append({
                "kind": "author_year",
                "marker": match.group(0),
                "author": match.group(1),
                "year": match.group(2),
                "numbers": [],
                "line": lineno,
                "sentence": _sentence_at(line, match.start()),
            })
    return out


def _sentence_at(line: str, index: int) -> str:
    """The sentence the citation sits in — this is the 'placement' evidence."""
    start = max(line.rfind(". ", 0, index), line.rfind("? ", 0, index),
                line.rfind("! ", 0, index))
    start = 0 if start < 0 else start + 2
    end_candidates = [p for p in (line.find(". ", index), line.find("? ", index),
                                  line.find("! ", index)) if p >= 0]
    end = min(end_candidates) + 1 if end_candidates else len(line)
    return line[start:end].strip()


def parse_reference_block(entries: list[str]) -> list[dict]:
    """Turn ``[n] raw text`` lines into records with what can be read off them."""
    out = []
    for line in entries:
        match = ENTRY_LINE.match(line)
        if not match:
            continue
        number, raw = int(match.group(1)), match.group(2).strip()
        out.append({"number": number, "raw": raw, "source": "manuscript",
                    "fields": _fields_from_text(raw)})
    return out


def _fields_from_text(raw: str) -> dict:
    """Best-effort fields from a formatted reference line. Absent stays absent.

    The shape handled is the common GB/T-style line:
    ``Smith, J. Title of the work. Journal Name, 2020, 12: 345. DOI: 10.1000/a``
    A leading segment only counts as authors when it looks like ``Surname, X``.
    """
    fields: dict = {"title": None, "authors": None, "year": None, "journal": None,
                    "volume": None, "pages": None, "doi": None, "type": "unknown"}

    doi = re.search(r"\b(10\.\d{4,9}/[^\s,;]+)", raw)
    if doi:
        fields["doi"] = doi.group(1).rstrip(".")

    year = re.search(r"\b(19|20)\d{2}\b", raw)
    if year:
        fields["year"] = int(year.group(0))

    volume = re.search(r"\b(\d{1,4})\s*:\s*(\d{1,8})\b", raw)
    if volume:
        fields["volume"] = volume.group(1)
        fields["pages"] = volume.group(2)

    segments = [s.strip() for s in re.split(r"\.\s+", raw) if s.strip()]
    if segments and re.match(r"^[A-Z][A-Za-z'’\-]+,\s*[A-Z]", segments[0]):
        fields["authors"] = segments.pop(0)
    if segments:
        fields["title"] = segments.pop(0)
    if segments:
        tail = ". ".join(segments)
        journal = tail.split(",")[0].strip()
        journal = re.sub(r"\s+DOI:.*$", "", journal).strip()
        if journal and not journal.lower().startswith("doi"):
            fields["journal"] = journal
    if fields["journal"]:
        fields["type"] = "article"
    return fields


def parse_bibtex(text: str) -> list[dict]:
    """A BibTeX subset: @type{key, field = {value}, ...}."""
    out = []
    for match in re.finditer(r"@(\w+)\s*\{\s*([^,]+),", text):
        entry_type, key = match.group(1).lower(), match.group(2).strip()
        body_start = match.end()
        depth, index = 1, body_start
        while index < len(text) and depth:
            if text[index] == "{":
                depth += 1
            elif text[index] == "}":
                depth -= 1
            index += 1
        body = text[body_start:index - 1]
        fields_raw = dict(re.findall(r"(\w+)\s*=\s*\{([^}]*)\}", body))
        out.append({
            "number": None,
            "raw": f"@{entry_type}{{{key}}}",
            "source": "bibtex",
            "key": key,
            "fields": {
                "title": fields_raw.get("title"),
                "authors": fields_raw.get("author"),
                "year": int(fields_raw["year"]) if fields_raw.get("year", "").isdigit() else None,
                "journal": fields_raw.get("journal") or fields_raw.get("booktitle"),
                "volume": fields_raw.get("volume"),
                "pages": fields_raw.get("pages"),
                "doi": fields_raw.get("doi"),
                "type": "article" if fields_raw.get("journal") else entry_type,
            },
        })
    return out


def parse_json_bib(text: str) -> list[dict]:
    data = json.loads(text)
    rows = data if isinstance(data, list) else data.get("references") or data.get("items") or []
    out = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        out.append({
            "number": row.get("number"),
            "raw": row.get("raw") or json.dumps(row, ensure_ascii=False)[:200],
            "source": "json",
            "key": row.get("id") or row.get("key"),
            "fields": {
                "title": row.get("title"),
                "authors": row.get("author") or row.get("authors"),
                "year": row.get("year"),
                "journal": row.get("journal") or row.get("container"),
                "volume": row.get("volume"),
                "pages": row.get("pages"),
                "doi": row.get("doi") or row.get("DOI"),
                "type": row.get("type") or "unknown",
            },
        })
    return out


def load(input_dir: Path, manuscript_arg: str | None = None) -> dict:
    """Read the manuscript and whatever bibliography the case supplies."""
    warnings: list[str] = []
    manuscript_path = Path(manuscript_arg) if manuscript_arg else None
    if manuscript_path is None:
        candidates = [p for p in sorted(input_dir.rglob("*"))
                      if p.is_file() and p.suffix.lower() in {".md", ".txt", ".tex"}
                      and p.name.lower() not in {"task.md", "readme.md"}]
        manuscript_path = candidates[0] if candidates else None
    if manuscript_path is None or not manuscript_path.is_file():
        return {"manuscript": None, "body": "", "citations": [], "references": [],
                "warnings": ["no manuscript file found"]}

    text = manuscript_path.read_text(encoding="utf-8-sig")
    body, _block, entry_lines = split_manuscript(text)
    references = parse_reference_block(entry_lines)

    for path in sorted(input_dir.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix.lower() == ".bib":
            references.extend(parse_bibtex(path.read_text(encoding="utf-8-sig")))
            warnings.append(f"bibliography read from {path.name}")
        elif path.suffix.lower() == ".json" and path.name.lower() not in {"case.json", "input.json"}:
            try:
                parsed = parse_json_bib(path.read_text(encoding="utf-8-sig"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            if parsed:
                references.extend(parsed)
                warnings.append(f"bibliography read from {path.name}")

    citations = parse_citations(body)
    return {
        "manuscript": manuscript_path,
        "body": body,
        "citations": citations,
        "references": references,
        "warnings": warnings,
    }
