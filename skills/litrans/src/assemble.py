"""Build the bilingual deliverable and the contract-shaped result.

The alignment is paragraph-level and keyed by ``unit_id``, so a reader can put the
source paragraph, its page, its section path and the translation side by side,
and the ordering of the table is the reading order of the source document.
"""
from __future__ import annotations

import json
from pathlib import Path

from units import restore


def alignment_rows(units: list[dict], translations: dict[str, str]) -> list[dict]:
    rows = []
    for unit in units:
        raw_target = translations.get(unit["unit_id"], "")
        rows.append({
            "unit_id": unit["unit_id"],
            "kind": unit["kind"],
            "page": unit["page"],
            "bbox": unit["bbox"],
            "section": unit["section"],
            "source": unit["source"],
            "target": restore(raw_target, unit["tokens"]) if raw_target else "",
            "target_raw": raw_target,
            "protected_tokens": [
                {"placeholder": t["placeholder"], "kind": t["kind"], "original": t["original"]}
                for t in unit["tokens"]
            ],
            "sentences": len(unit["sentences"]),
            "words": unit["words"],
            "status": "translated" if raw_target.strip() else "untranslated",
        })
    return rows


def bilingual_markdown(rows: list[dict], title: str, target_language: str) -> str:
    lines = [f"# {title or '文献翻译'}", ""]
    lines.append(f"> 原文 / 译文逐段对照。目标语言：{target_language}。"
                 f"段号与 `translations.json` 中的 `unit_id` 一一对应，页码与 bbox 指回原文位置。")
    lines.append("")
    section = None
    for row in rows:
        if row["section"] and row["section"] != section:
            section = row["section"]
            lines.append(f"## {section}")
            lines.append("")
        lines.append(f"**{row['unit_id']}** · p{row['page']} · `{row['kind']}`")
        lines.append("")
        lines.append(f"- 原文：{row['source']}")
        lines.append(f"- 译文：{row['target'] or '（未翻译）'}")
        lines.append("")
    return "\n".join(lines)


def glossary_markdown(glossary: list[dict]) -> str:
    lines = [
        "# 术语表",
        "",
        "| 原文术语 | 锁定译名 | 类型 | 出现次数 | 页码 | 来源 | 备注 |",
        "|---|---|---|---|---|---|---|",
    ]
    for entry in glossary:
        lines.append(
            f"| {entry['source']} | {entry.get('target') or '（未定）'} | "
            f"{entry.get('kind', '')} | {entry.get('count', 0)} | "
            f"{', '.join(str(p) for p in entry.get('pages', [])[:6])} | "
            f"{entry.get('origin', '')} | {entry.get('note', '')} |"
        )
    return "\n".join(lines) + "\n"


TRANSLATION_FIELD_ALIASES = {
    "translation": "translation_units",
    "translations": "translation_units",
    "translated_text": "translation_units",
    "translation_units": "translation_units",
    "bilingual": "bilingual_pairs",
    "bilingual_pairs": "bilingual_pairs",
    "alignment": "bilingual_pairs",
    "glossary": "glossary",
    "terminology": "glossary",
    "termbase": "glossary",
    "verification": "verification",
    "checks": "verification",
    "quality": "verification",
    "paragraphs": "units",
    "units": "units",
    "full_text": "source_full_text",
    "source_text": "source_full_text",
    "abstract": "abstract",
    "title": "title",
    "sections": "sections",
    "references": "references",
    "page_count": "page_count",
}


def _values(rows, glossary, verification, model, units):
    pages = {}
    for unit in units:
        pages.setdefault(unit["page"], []).append(unit)
    full_text = "\n\n".join(
        "\n".join(u["source"] for u in pages[p]) for p in sorted(pages)
    )
    return {
        "translation_units": rows,
        "bilingual_pairs": [
            {"unit_id": r["unit_id"], "source": r["source"], "target": r["target"],
             "page": r["page"], "section": r["section"]}
            for r in rows
        ],
        "glossary": glossary,
        "verification": verification,
        "units": units,
        "source_full_text": full_text,
        "abstract": (model.get("abstract") or {}).get("text") or None,
        "title": (model.get("metadata") or {}).get("title") or None,
        "sections": [s["title"] for s in model.get("sections", [])],
        "references": model.get("references") or None,
        "page_count": (model.get("quality") or {}).get("pages"),
    }


def contract_fields(case: dict) -> list[str]:
    contract = case.get("output_contract")
    if not contract:
        return []
    if isinstance(contract, dict):
        fields = contract.get("fields") or contract.get("required") or []
    elif isinstance(contract, list):
        fields = contract
    else:
        fields = []
    if isinstance(fields, dict):
        return list(fields)
    return [f if isinstance(f, str) else f.get("name", "") for f in fields if f]


DEFAULT_FIELDS = [
    "translation", "bilingual", "glossary", "verification", "page_count",
]


def build_result(case: dict, model: dict, units: list[dict], translations: dict[str, str],
                 glossary: list[dict], verification: dict, artifacts: dict) -> dict:
    rows = alignment_rows(units, translations)
    values = _values(rows, glossary, verification, model, units)

    LITRANS_FUZZY_HINTS = [
        (('bilingual', 'pair', 'align'), 'bilingual_pairs'),
        (('translat', 'unit'), 'translation_units'),
        (('glossar', 'term'), 'glossary'),
        (('verif', 'check', 'valid'), 'verification'),
        (('source', 'full', 'text'), 'source_full_text'),
        (('abstract',), 'abstract'),
        (('title',), 'title'),
        (('section',), 'sections'),
        (('reference', 'bib'), 'references'),
        (('page',), 'page_count'),
    ]

    requested = contract_fields(case) or DEFAULT_FIELDS
    outputs: dict[str, object] = {}
    unresolved: list[dict] = []
    for field in requested:
        key = TRANSLATION_FIELD_ALIASES.get(str(field).strip().lower())
        if key is None:
            low = str(field).strip().lower()
            for words, target in LITRANS_FUZZY_HINTS:
                if any(word in low for word in words):
                    key = target
                    break
        if key is None:
            outputs[field] = values
            unresolved.append({"field": field, "reason": "no resolver for this field name",
                               "fallback": "all resolved values"})
            continue
        value = values[key]
        outputs[field] = value
        if value in (None, [], {}):
            unresolved.append({
                "field": field,
                "reason": "the document does not contain this element, or it was not produced",
            })

    missing = [u["unit_id"] for u in units if not translations.get(u["unit_id"], "").strip()]
    status = "ok"
    if model.get("status") != "ok":
        status = "failed"
    elif missing:
        status = "partial"
    elif verification.get("status") != "pass":
        status = "partial"

    uncertainty = []
    if missing:
        uncertainty.append({
            "kind": "untranslated_units",
            "detail": f"{len(missing)} of {len(units)} units have no translation yet",
            "unit_ids": missing[:40],
        })
    if verification.get("needs_human_review"):
        uncertainty.append({
            "kind": "needs_human_review",
            "detail": f"{len(verification['needs_human_review'])} item(s) a machine can flag but not settle",
            "unit_ids": sorted({r["unit_id"] for r in verification["needs_human_review"]})[:40],
        })
    if (model.get("quality") or {}).get("scanned_pages"):
        uncertainty.append({
            "kind": "ocr_used",
            "detail": "pages without a text layer were read by OCR; source text there is recognised, not extracted",
            "pages": model["quality"]["scanned_pages"],
        })
    pending_terms = [g["source"] for g in glossary if not g.get("target")]
    if pending_terms:
        uncertainty.append({
            "kind": "glossary_terms_without_target",
            "detail": "these terms were extracted but no target name was locked, so consistency was not enforced for them",
            "terms": pending_terms[:40],
        })

    return {
        "case_id": case.get("case_id") or case.get("id"),
        "status": status,
        "document": {
            "file": (model.get("source") or {}).get("filename"),
            "path": (model.get("source") or {}).get("path"),
            "sha256": (model.get("source") or {}).get("sha256"),
            "pages": (model.get("quality") or {}).get("pages"),
        },
        "outputs": outputs,
        "evidence": {
            "units_with_locator": sum(1 for u in units if u.get("page")),
            "units_total": len(units),
            "bbox_source": "document.json / units.json carry page + bbox for every unit",
            "verification": {
                "errors": verification.get("counts", {}).get("errors", 0),
                "review": verification.get("counts", {}).get("review", 0),
                "glossary_compliance": verification.get("glossary", {}).get("compliance"),
            },
        },
        "uncertainty": uncertainty,
        "unresolved_fields": unresolved,
        "warnings": model.get("warnings", []),
        "quality": {
            "units": len(units),
            "translated": len(units) - len(missing),
            "coverage": round((len(units) - len(missing)) / len(units), 4) if units else 0.0,
            "glossary_terms": len(glossary),
            "locked_terms": sum(1 for g in glossary if g.get("target")),
            "verification_status": verification.get("status"),
        },
        "artifacts": artifacts,
    }


def write_outputs(output_dir: Path, rows: list[dict], glossary: list[dict],
                  verification: dict, units: list[dict], translations: dict[str, str],
                  title: str, target_language: str) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    artifacts: dict[str, str] = {}

    (output_dir / "bilingual.md").write_text(
        bilingual_markdown(rows, title, target_language), encoding="utf-8")
    artifacts["bilingual_markdown"] = "bilingual.md"

    (output_dir / "glossary.md").write_text(glossary_markdown(glossary), encoding="utf-8")
    artifacts["glossary_markdown"] = "glossary.md"

    (output_dir / "translations.json").write_text(
        json.dumps({"target_language": target_language,
                    "units": {u["unit_id"]: translations.get(u["unit_id"], "") for u in units}},
                   indent=2, ensure_ascii=False), encoding="utf-8")
    artifacts["translations"] = "translations.json"

    (output_dir / "verification.json").write_text(
        json.dumps(verification, indent=2, ensure_ascii=False), encoding="utf-8")
    artifacts["verification"] = "verification.json"

    return artifacts
