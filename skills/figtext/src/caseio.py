"""Read a typography case without assuming one exact schema.

The case supplies: the original figure, target labels, the correct text (or a
confirmed zh/en table) and the language version required. Field names vary between
cases, so this layer accepts the common aliases and normalises to one record:

    {id, old, zh, en, single, bbox, anchor, font_size}

Language mode is one of ``zh`` / ``en`` / ``bilingual``. Nothing is translated here:
the text always comes from the case; a label without the required variant is
reported as unresolved instead of being guessed.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

LANG_ALIASES = {
    "zh": "zh", "cn": "zh", "chinese": "zh", "中文": "zh", "zh-cn": "zh",
    "en": "en", "english": "en", "英文": "en", "en-us": "en",
    "bilingual": "bilingual", "both": "bilingual", "bi": "bilingual",
    "zh-en": "bilingual", "en-zh": "bilingual", "双语": "bilingual",
    "中英": "bilingual", "中英双语": "bilingual", "bilingual(zh-en)": "bilingual",
}


def _pick(d: dict, *keys):
    for key in keys:
        if key in d and d[key] not in (None, ""):
            return d[key]
    return None


def load_case(input_dir: Path) -> dict:
    for name in ("case.json", "input.json", "task.json"):
        path = input_dir / name
        if path.is_file():
            try:
                return json.loads(path.read_text(encoding="utf-8-sig"))
            except json.JSONDecodeError:
                return {"_case_error": f"{name} invalid JSON"}
    return {}


def language_mode(case: dict, labels: list[dict]) -> str:
    raw = _pick(case, "target_language", "language", "lang", "language_version",
                "output_language", "version")
    if isinstance(raw, str):
        key = raw.strip().lower()
        if key in LANG_ALIASES:
            return LANG_ALIASES[key]
    bilingual = _pick(case, "bilingual", "is_bilingual")
    if isinstance(bilingual, bool):
        return "bilingual" if bilingual else "en"
    has_zh = any(label.get("zh") for label in labels)
    has_en = any(label.get("en") for label in labels)
    if has_zh and has_en:
        return "bilingual"
    if has_zh:
        return "zh"
    return "en"


def labels_from(case: dict) -> list[dict]:
    raw = _pick(case, "labels", "label_table", "corrections", "texts", "replacements",
                "items", "target_labels") or []
    if isinstance(raw, dict):
        raw = [{"id": k, **(v if isinstance(v, dict) else {"new": v})} for k, v in raw.items()]
    out = []
    for index, item in enumerate(raw if isinstance(raw, list) else []):
        if not isinstance(item, dict):
            continue
        label = {
            "id": str(item.get("id") or item.get("key") or f"l{index + 1}"),
            "old": item.get("old") or item.get("wrong") or item.get("from") or item.get("text"),
            "zh": item.get("zh") or item.get("cn") or item.get("chinese") or item.get("target_zh"),
            "en": item.get("en") or item.get("english") or item.get("target_en"),
            "single": item.get("new") or item.get("correct") or item.get("to")
            or item.get("replacement"),
            "bbox": item.get("bbox") or item.get("box"),
            "max_width": item.get("max_width") or item.get("width") or item.get("available_width"),
            "font_size": item.get("font_size") or item.get("size"),
            "anchor": item.get("anchor") or item.get("text_anchor"),
            "object": item.get("object") or item.get("target") or item.get("description"),
        }
        out.append(label)
    return out


def font_spec(case: dict) -> dict:
    raw = _pick(case, "font", "fonts", "font_requirements", "font_family")
    if isinstance(raw, str):
        raw = {"family": raw}
    if not isinstance(raw, dict):
        raw = {}
    return {
        "family": _pick(raw, "family", "font_family", "name"),
        "min_size": float(_pick(raw, "min_size", "min", "min_pt") or 8),
        "max_size": float(_pick(raw, "max_size", "max", "max_pt") or 0) or None,
    }


def symbol_map(case: dict) -> dict[str, str]:
    """Optional text normalisations given by the case (wrong form -> correct form)."""
    raw = _pick(case, "symbols", "symbol_map", "normalize", "text_fixes") or {}
    if not isinstance(raw, dict):
        return {}
    return {str(k): str(v) for k, v in raw.items()}


def figure_files(input_dir: Path, case: dict) -> list[Path]:
    entries = _pick(case, "figures", "figure_list", "svg_files", "files") or []
    paths: list[Path] = []
    if isinstance(entries, dict):
        entries = list(entries.values())
    for item in entries if isinstance(entries, list) else []:
        name = item if isinstance(item, str) else (
            item.get("file") or item.get("svg") or item.get("path") if isinstance(item, dict) else None)
        if name:
            p = Path(name)
            if not p.is_absolute():
                p = input_dir / p
            if p.is_file():
                paths.append(p)
    if not paths:
        paths = sorted(p for p in input_dir.rglob("*.svg")
                       if "/assets/" not in p.as_posix())
    return paths


def apply_symbol_map(text: str, mapping: dict[str, str]) -> str:
    out = text
    for wrong, right in mapping.items():
        if wrong in out:
            out = out.replace(wrong, right)
    return out


def has_cjk(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", text or ""))
