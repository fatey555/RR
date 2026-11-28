"""Build the section-aligned outline, the field card and the knowledge points.

Everything here is **extractive**: a note is a verbatim sentence from the paper plus
an anchor. Nothing is paraphrased into a smooth summary, because a paraphrase is
exactly what cannot be checked. The agent may add its own prose on top; this module
produces the layer that can be verified.

Anchor format (one object per note):
    {section, section_index, page, bbox, paragraph_index, quote}

``page`` and ``bbox`` come from the parsed PDF, so an anchor can be checked twice:
the quote must appear in the paragraph text, and the paragraph must sit at the page
and rectangle the anchor claims.
"""
from __future__ import annotations

import re

import roles

SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[\"'(\[]?[A-Z0-9])")
DEFINITION_CUES = re.compile(
    r"(?i)\b([A-Za-z][\w\-\s]{2,40}?)\s+(?:is|are|refers?\s+to|denotes?|means)\s+"
    r"(?:defined\s+as\s+)?(.{4,200}?)(?:[.;]|$)"
)
CARD_FIELDS = [
    ("research_question", "研究问题", "这篇论文要回答什么问题？"),
    ("data", "数据", "使用什么数据、规模与划分？"),
    ("method", "方法", "采用了什么方法、模型或流程？"),
    ("conditions", "前提条件", "哪些前提条件下结论才成立？"),
    ("finding", "主要发现", "得到的主要结果与数值是什么？"),
    ("limitation", "局限", "在什么情况下失效、适用范围到哪里？"),
]


def sentences(text: str) -> list[str]:
    return [s.strip() for s in SENTENCE_SPLIT.split(text) if s.strip()]


def build_units(model: dict) -> list[dict]:
    """One unit per paragraph, with its section context and anchor."""
    units: list[dict] = []
    for section_index, section in enumerate(model.get("sections", [])):
        heading = section.get("title") or ""
        for paragraph_index, paragraph in enumerate(section.get("paragraphs", [])):
            text = (paragraph.get("text") or "").strip()
            if len(text) < 40:
                continue
            classification = roles.classify_paragraph(text, heading)
            units.append({
                "unit_id": f"s{section_index + 1:02d}-p{paragraph_index + 1:02d}",
                "section": heading,
                "section_index": section_index,
                "section_level": section.get("level", 1),
                "page": paragraph.get("page"),
                "bbox": paragraph.get("bbox"),
                "paragraph_index": paragraph_index,
                "text": text,
                "role": classification["role"],
                "roles": classification.get("roles", [classification["role"]]),
                "role_cue": classification["cue"],
                "role_matched": classification["matched"],
                "sentences": sentences(text),
            })
    return units


def _anchor(unit: dict, quote: str) -> dict:
    return {
        "section": unit["section"],
        "section_index": unit["section_index"],
        "page": unit["page"],
        "bbox": unit["bbox"],
        "paragraph_index": unit["paragraph_index"],
        "unit_id": unit["unit_id"],
        "quote": quote.strip(),
    }


def _best_sentence(unit: dict, prefer_number: bool = False) -> str:
    """Pick the sentence that carries the most of what the field is about."""
    candidates = unit["sentences"] or [unit["text"]]
    if prefer_number:
        with_numbers = [s for s in candidates if roles.has_number(s)]
        if with_numbers:
            candidates = with_numbers
    return max(candidates, key=len)[:600]


def build_card(units: list[dict]) -> dict:
    """Six fields, each backed by anchored quotes or explicitly not reported."""
    fields = []
    for field_id, label, question in CARD_FIELDS:
        hits = [u for u in units if field_id in (u.get("roles") or [u["role"]])]
        if not hits:
            fields.append({
                "field": field_id, "label": label, "status": "not_reported",
                "question": question, "anchors": [],
                "note": "论文正文中未找到承载该要素的段落；不做补写，留待读者或作者确认",
            })
            continue
        anchors = []
        for unit in hits[:3]:
            anchors.append(_anchor(unit, _best_sentence(unit, prefer_number=(field_id == "finding"))))
        fields.append({
            "field": field_id, "label": label, "status": "present",
            "anchors": anchors, "anchor_count": len(anchors),
        })
    return {
        "fields": fields,
        "present": sum(1 for f in fields if f["status"] == "present"),
        "total": len(fields),
        "coverage": round(sum(1 for f in fields if f["status"] == "present") / len(fields), 3),
    }


def build_outline(model: dict, units: list[dict]) -> list[dict]:
    """One entry per paper section, in the paper's own order."""
    by_section: dict[int, list[dict]] = {}
    for unit in units:
        by_section.setdefault(unit["section_index"], []).append(unit)

    outline = []
    for section_index, section in enumerate(model.get("sections", [])):
        members = by_section.get(section_index, [])
        if not members:
            outline.append({
                "section_index": section_index,
                "title": section.get("title") or "",
                "level": section.get("level", 1),
                "page": section.get("page"),
                "role": roles.section_role(section.get("title") or ""),
                "paragraphs": 0,
                "key_sentence": None,
                "anchor": None,
                "note": "该章节没有可抽取的正文段落（可能只有标题或图表）",
            })
            continue
        # Prefer a finding sentence, then the longest one.
        preferred = [u for u in members if u["role"] == "finding"] or members
        best = max(preferred, key=lambda u: len(u["text"]))
        outline.append({
            "section_index": section_index,
            "title": section.get("title") or "",
            "level": section.get("level", 1),
            "page": section.get("page"),
            "role": roles.section_role(section.get("title") or ""),
            "paragraphs": len(members),
            "roles": sorted({u["role"] for u in members}),
            "key_sentence": _best_sentence(best),
            "anchor": _anchor(best, _best_sentence(best)),
        })
    return outline


def build_knowledge_points(units: list[dict]) -> list[dict]:
    """Definitions, quantities and claims as searchable, anchored notes."""
    notes: list[dict] = []
    seen: set[str] = set()

    def add(note_type: str, unit: dict, text: str, extra: dict | None = None) -> None:
        key = re.sub(r"\s+", " ", text.lower()).strip()
        if not key or key in seen:
            return
        seen.add(key)
        notes.append({
            "note_id": f"k{len(notes) + 1:03d}",
            "type": note_type,
            "text": text.strip()[:600],
            "role": unit["role"],
            "anchor": _anchor(unit, text),
            **(extra or {}),
        })

    for unit in units:
        for sentence in unit["sentences"]:
            if definition := DEFINITION_CUES.search(sentence):
                add("definition", unit, sentence,
                    {"term": definition.group(1).strip()[:60]})
            for quantity in roles.extract_quantities(sentence):
                add("quantity", unit, sentence,
                    {"value": quantity["value"], "unit": quantity["unit"]})
            if unit["role"] in {"finding", "limitation", "research_question"}:
                add(unit["role"], unit, sentence)
    return notes


def build_index(notes: list[dict]) -> dict:
    """A term -> note ids index, so the notes are searchable without a database."""
    index: dict[str, list[str]] = {}
    for note in notes:
        words = re.findall(r"[A-Za-z][A-Za-z\-]{3,}", note["text"])
        for word in words:
            key = word.lower()
            bucket = index.setdefault(key, [])
            if note["note_id"] not in bucket:
                bucket.append(note["note_id"])
    # Terms that point at only one note are noise for retrieval.
    return {k: v for k, v in sorted(index.items()) if len(v) <= 40}


def to_markdown(title: str, card: dict, outline: list[dict], notes: list[dict]) -> str:
    lines = [f"# {title or '文献结构化笔记'}", ""]
    lines.append("> 全部条目为**抽取式**：每条都由原文句子加锚点（章节 / 页码 / 段落 / bbox）构成，"
                 "未作改写，因此可逐条回原文核对。")
    lines.append("")

    lines.append("## 论文卡片")
    lines.append("")
    lines.append("| 字段 | 状态 | 锚点 | 原文 |")
    lines.append("|---|---|---|---|")
    for field in card["fields"]:
        if field["status"] == "not_reported":
            lines.append(f"| {field['label']} | 未报告 | — | {field['note']} |")
            continue
        first = field["anchors"][0]
        pages = ", ".join(str(a["page"]) for a in field["anchors"])
        quote = first["quote"].replace("|", "\\|")[:110]
        lines.append(f"| {field['label']} | 已记录 | p{pages} | {quote}… |")
    lines.append("")

    lines.append("## 章节对齐大纲")
    lines.append("")
    for entry in outline:
        indent = "  " * max(0, (entry.get("level") or 1) - 1)
        page = f"（p{entry['page']}）" if entry.get("page") else ""
        lines.append(f"{indent}- **{entry['title']}**{page} · `{entry['role']}` · "
                     f"{entry.get('paragraphs', 0)} 段")
        if entry.get("key_sentence"):
            lines.append(f"{indent}  - 要点：{entry['key_sentence'][:180]}")
    lines.append("")

    lines.append("## 知识点")
    lines.append("")
    for note in notes:
        anchor = note["anchor"]
        lines.append(f"- `{note['note_id']}` **{note['type']}** · "
                     f"{anchor['section'][:28]} · p{anchor['page']} · "
                     f"`{anchor['unit_id']}`")
        lines.append(f"  - {note['text'][:220]}")
    lines.append("")
    return "\n".join(lines)
