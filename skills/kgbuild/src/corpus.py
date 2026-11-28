"""Load a corpus of papers into a flat paragraph table, whatever shape it arrives in.

The case supplies `corpus-manifest.json`, `material.json`, `primary-material.json`
and `secondary-material.json`. Their internal schema is not published, so this
module discovers rather than assumes:

  1. read every JSON file in the input directory;
  2. look for the manifest's paper records (anything with a DOI or a source id);
  3. look for paragraph records (anything with an id and a text field);
  4. normalise both into one table, keeping which file and which JSON path each
     record came from, so a loader guess is always auditable.

Nothing is invented. A file whose shape is not recognised is reported in
``warnings`` and skipped, and a paper with no paragraphs is kept as a node with
zero evidence rather than dropped silently.

Location convention: the organiser identifies positions by JATS paragraph id.
This module never produces a page number, and :func:`audit_positions` fails the
build if one appears in the output.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

ID_KEYS = ("paragraph_id", "para_id", "pid", "paragraphId", "id", "key", "n", "index")
TEXT_KEYS = ("text", "content", "body", "paragraph", "raw_text", "value", "sentence")
SECTION_KEYS = ("section", "section_title", "section_path", "heading", "title_path", "chapter")
SOURCE_KEYS = ("source_id", "paper_id", "doc_id", "document_id", "sourceId", "paperId", "corpus_id")

PAPER_ID_KEYS = ("source_id", "paper_id", "doc_id", "document_id", "id", "key")
DOI_KEYS = ("doi", "DOI", "Doi")
TITLE_KEYS = ("title", "paper_title", "name")
AUTHOR_KEYS = ("authors", "author", "author_list")
LICENSE_KEYS = ("license", "licence", "rights")
HASH_KEYS = ("sha256", "hash", "sha", "checksum")

GENERIC_PARAGRAPH_CONTAINERS = (
    "paragraphs", "paras", "sections", "body", "content", "items", "records", "data",
)


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except UnicodeDecodeError:
        return None
    except json.JSONDecodeError:
        return None


def _walk(node, path=""):
    """Yield (json_path, value) for every dict and list in the tree."""
    yield path, node
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _walk(value, f"{path}.{key}" if path else str(key))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _walk(value, f"{path}[{index}]")


def _first(record: dict, keys) -> object:
    for key in keys:
        if key in record and record[key] not in (None, "", []):
            return record[key]
    # case-insensitive fallback
    lowered = {str(k).lower(): v for k, v in record.items()}
    for key in keys:
        value = lowered.get(key.lower())
        if value not in (None, "", []):
            return value
    return None


def _normalise_authors(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [a.strip() for a in re.split(r"[;,]\s*", value) if a.strip()]
    if isinstance(value, list):
        out = []
        for item in value:
            if isinstance(item, str):
                out.append(item.strip())
            elif isinstance(item, dict):
                name = _first(item, ("name", "full_name", "display_name", "surname"))
                if name:
                    out.append(str(name).strip())
        return [a for a in out if a]
    if isinstance(value, dict):
        return [str(v).strip() for v in value.values() if isinstance(v, str)]
    return []


def _looks_like_paragraph(record: dict) -> bool:
    if not isinstance(record, dict):
        return False
    text = _first(record, TEXT_KEYS)
    if not isinstance(text, str) or len(text.strip()) < 20:
        return False
    return True


def _looks_like_paper(record: dict) -> bool:
    if not isinstance(record, dict):
        return False
    has_id = _first(record, PAPER_ID_KEYS) is not None
    has_identity = (_first(record, DOI_KEYS) is not None
                    or _first(record, TITLE_KEYS) is not None
                    or _first(record, LICENSE_KEYS) is not None)
    return has_id and has_identity and not _looks_like_paragraph(record)


def _iter_paragraph_records(node, path=""):
    """Yield (json_path, dict) for every paragraph-looking dict, without duplicates."""
    if isinstance(node, dict):
        if _looks_like_paragraph(node):
            yield path, node
            return                     # do not descend into a paragraph's own fields
        for key, value in node.items():
            yield from _iter_paragraph_records(value, f"{path}.{key}" if path else str(key))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _iter_paragraph_records(value, f"{path}[{index}]")


def _iter_paper_records(node, path=""):
    if isinstance(node, dict):
        if _looks_like_paper(node):
            yield path, node
            return
        for key, value in node.items():
            yield from _iter_paper_records(value, f"{path}.{key}" if path else str(key))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _iter_paper_records(value, f"{path}[{index}]")


def _source_id_of(record: dict) -> str | None:
    value = _first(record, SOURCE_KEYS)
    if value is None:
        return None
    return str(value).strip()


def load_corpus(input_dir: Path) -> dict:
    """Return ``{"papers": [...], "paragraphs": [...], "warnings": [...]}``."""
    warnings: list[str] = []
    files: dict[str, object] = {}

    for path in sorted(input_dir.rglob("*.json")):
        data = _read_json(path)
        if data is None:
            warnings.append(f"{path.name}: not valid JSON, skipped")
            continue
        files[path.name] = data

    # ---- papers -----------------------------------------------------------
    papers: dict[str, dict] = {}
    for name, data in files.items():
        if "manifest" in name.lower() or "corpus" in name.lower():
            for json_path, record in _iter_paper_records(data):
                source_id = _source_id_of(record)
                if not source_id:
                    continue
                papers.setdefault(source_id, {
                    "source_id": source_id,
                    "doi": _first(record, DOI_KEYS),
                    "title": _first(record, TITLE_KEYS),
                    "authors": _normalise_authors(_first(record, AUTHOR_KEYS)),
                    "license": _first(record, LICENSE_KEYS),
                    "sha256": _first(record, HASH_KEYS),
                    "declared_in": f"{name}:{json_path}",
                })
    # A material file also names its paper.
    for name, data in files.items():
        if "material" in name.lower() and isinstance(data, dict):
            source_id = _source_id_of(data)
            if source_id:
                papers.setdefault(source_id, {
                    "source_id": source_id,
                    "doi": _first(data, DOI_KEYS),
                    "title": _first(data, TITLE_KEYS),
                    "authors": _normalise_authors(_first(data, AUTHOR_KEYS)),
                    "license": _first(data, LICENSE_KEYS),
                    "sha256": _first(data, HASH_KEYS),
                    "declared_in": name,
                })

    # ---- paragraphs -------------------------------------------------------
    paragraphs: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for name, data in files.items():
        if name.startswith("case") or name.startswith("config") or "manifest" in name.lower():
            continue
        # Which paper does this file belong to? A file-level source_id wins.
        file_source = None
        if isinstance(data, dict):
            file_source = _source_id_of(data)

        for json_path, record in _iter_paragraph_records(data):
            text = str(_first(record, TEXT_KEYS) or "").strip()
            if not text:
                continue
            source_id = file_source or _source_id_of(record)
            if not source_id:
                # Fall back to the file stem: primary-material -> primary-material,
                # which is still a stable, auditable key.
                source_id = Path(name).stem.replace("-material", "") or "unknown"
            para_id = _first(record, ID_KEYS)
            if para_id is None:
                para_id = f"{source_id}-p{len(paragraphs) + 1}"
            para_id = str(para_id).strip()
            key = (source_id, para_id)
            if key in seen:
                continue
            seen.add(key)
            paragraphs.append({
                "source_id": source_id,
                "paragraph_id": para_id,
                "text": text,
                "section": (_first(record, SECTION_KEYS) or ""),
                "origin_file": name,
                "origin_path": json_path,
            })

    if not paragraphs:
        warnings.append("no paragraph records were recognised in any input file")
    if not papers:
        used = sorted({p["source_id"] for p in paragraphs})
        for source_id in used:
            papers[source_id] = {
                "source_id": source_id, "doi": None, "title": None, "authors": [],
                "license": None, "sha256": None, "declared_in": "(inferred from paragraphs)",
            }
        if used:
            warnings.append("no corpus manifest was recognised; paper identity inferred from paragraph source ids")

    # Papers with no paragraphs are still reported.
    with_text = {p["source_id"] for p in paragraphs}
    for source_id, paper in papers.items():
        paper["paragraph_count"] = sum(1 for p in paragraphs if p["source_id"] == source_id)
        if source_id not in with_text:
            warnings.append(f"{source_id}: declared in the manifest but no paragraphs were found")

    # A stable content hash per paragraph makes evidence reproducible.
    for paragraph in paragraphs:
        paragraph["text_sha256"] = hashlib.sha256(
            paragraph["text"].encode("utf-8")).hexdigest()

    return {
        "papers": [papers[k] for k in sorted(papers)],
        "paragraphs": paragraphs,
        "warnings": warnings,
    }


def paragraph_index(corpus: dict) -> dict[tuple[str, str], dict]:
    return {(p["source_id"], p["paragraph_id"]): p for p in corpus["paragraphs"]}


def audit_positions(graph: dict) -> list[str]:
    """Fail if anything in the graph claims a PDF page position.

    The organiser's locations are JATS paragraph ids; this package has no PDF
    pages, so any ``page``-like field is a fabrication and must not ship.
    """
    problems: list[str] = []
    forbidden = ("page", "page_number", "pdf_page", "pageno")
    for kind in ("nodes", "edges", "queries"):
        for record in graph.get(kind, []):
            if not isinstance(record, dict):
                continue
            for key in record:
                if str(key).lower() in forbidden:
                    problems.append(f"{kind}:{record.get('id', '?')} carries a forbidden "
                                    f"position field {key!r}; use paragraph_id")
            for evidence in record.get("evidence", []) or []:
                for key in evidence:
                    if str(key).lower() in forbidden:
                        problems.append(f"{kind}:{record.get('id', '?')} evidence carries "
                                        f"forbidden position field {key!r}")
    return problems
