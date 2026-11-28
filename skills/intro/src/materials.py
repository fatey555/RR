"""Load the two inputs an introduction needs: this paper's own facts, and the corpus.

The writer may only state two kinds of thing:
  * something the **corpus** says — with the item id and a verbatim snippet;
  * something **this paper** establishes — with the field it came from.

Anything else is either an editorial connective (no factual content) or a claim the
author must own, and that is recorded as ``author_judgment`` rather than dressed up
as a fact. Nothing is invented at load time: an unreadable file is reported, not
guessed at.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

SELF_NAMES = {"paper.json", "self.json", "material.json", "paper-materials.json"}
CORPUS_NAMES = {"corpus.json", "related.json", "literature.json", "bib.json"}

CITATION_RE = re.compile(r"\[\s*(\d{1,3}(?:\s*[,;–—-]\s*\d{1,3})*)\s*\]")


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None


def load_self(input_dir: Path) -> dict:
    """This paper's title, method, results, figures — whatever the case supplies."""
    for path in sorted(input_dir.rglob("*.json")):
        if path.name.lower() not in SELF_NAMES:
            continue
        data = _read_json(path)
        if isinstance(data, dict):
            return {
                "title": data.get("title") or "",
                "method": data.get("method") or data.get("approach") or "",
                "results": data.get("results") or [],
                "figures": data.get("figures") or [],
                "problem": data.get("problem") or data.get("question") or "",
                "source": path.name,
            }
    # Fall back to a markdown brief with labelled lines.
    for path in sorted(input_dir.rglob("*")):
        if path.suffix.lower() not in {".md", ".txt"} or path.name.lower() in {"task.md", "readme.md"}:
            continue
        text = path.read_text(encoding="utf-8-sig")
        if "method:" not in text.lower() and "results:" not in text.lower():
            continue
        fields: dict = {"source": path.name}
        for label, key in (("title", "title"), ("problem", "problem"),
                           ("method", "method"), ("results", "results")):
            match = re.search(rf"(?im)^\s*{label}\s*:\s*(.+)$", text)
            if match:
                fields[key] = match.group(1).strip()
        return {
            "title": fields.get("title", ""), "method": fields.get("method", ""),
            "problem": fields.get("problem", ""), "results": fields.get("results") or [],
            "figures": [], "source": fields["source"],
        }
    return {"title": "", "method": "", "problem": "", "results": [], "figures": [],
            "source": None}


def load_corpus(input_dir: Path) -> list[dict]:
    """Related work items: id, title, year, authors, abstract, route."""
    items: list[dict] = []
    for path in sorted(input_dir.rglob("*.json")):
        if path.name.lower() not in CORPUS_NAMES:
            continue
        data = _read_json(path)
        rows = data if isinstance(data, list) else (data or {}).get("items") or []
        for index, row in enumerate(rows):
            if not isinstance(row, dict):
                continue
            items.append({
                "id": str(row.get("id") or f"c{index + 1:02d}"),
                "title": (row.get("title") or "").strip(),
                "year": row.get("year"),
                "authors": row.get("authors") or row.get("author") or "",
                "abstract": (row.get("abstract") or row.get("summary") or "").strip(),
                "route": (row.get("route") or row.get("group") or "").strip(),
                "key": bool(row.get("key")),
            })
        break
    # Number them in the order a reader meets them in the draft.
    for index, item in enumerate(items, start=1):
        item["number"] = index
    return items


def load(input_dir: Path) -> dict:
    warnings: list[str] = []
    self_material = load_self(input_dir)
    corpus = load_corpus(input_dir)
    if not self_material.get("source"):
        warnings.append("没有找到本文材料（paper.json 或带 title:/method: 标注的文本）")
    if not corpus:
        warnings.append("没有找到相关文献库（corpus.json），相关工作无法由证据支撑")
    for item in corpus:
        if not item["abstract"]:
            warnings.append(f"{item['id']} 缺少摘要，无法为其转述提供逐字依据")
    return {"self": self_material, "corpus": corpus, "warnings": warnings}
