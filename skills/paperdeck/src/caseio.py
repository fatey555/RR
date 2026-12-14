"""Read the case: paper PDF, template/starting deck, and the constraints."""
from __future__ import annotations

import json
from pathlib import Path

SLIDE_LIMIT_KEYS = ("max_slides", "slide_limit", "slide_count", "num_slides", "slide_cap",
                    "max_slides_limit", "slide_budget")
DURATION_KEYS = ("duration_min", "minutes", "talk_min", "time_min", "duration_minutes")


def load_case(input_dir: Path) -> dict:
    for name in ("case.json", "input.json", "task.json"):
        path = input_dir / name
        if path.is_file():
            try:
                return json.loads(path.read_text(encoding="utf-8-sig"))
            except json.JSONDecodeError:
                return {"_case_error": f"{name} invalid JSON"}
    return {}


def _pick(case: dict, *keys):
    for key in keys:
        if key in case and case[key] not in (None, ""):
            return case[key]
    return None


def constraints(case: dict) -> dict:
    raw = _pick(case, *SLIDE_LIMIT_KEYS)
    minimum, maximum = 5, 10
    if isinstance(raw, dict):
        minimum = int(raw.get("min") or raw.get("min_slides") or minimum)
        maximum = int(raw.get("max") or raw.get("max_slides") or raw.get("limit") or maximum)
    elif isinstance(raw, (int, float)):
        maximum = int(raw)
    elif isinstance(raw, list) and len(raw) == 2:
        minimum, maximum = int(raw[0]), int(raw[1])
    minimum = max(3, min(minimum, maximum))
    language = str(_pick(case, "language", "lang", "slide_language") or "en").lower()
    language = "zh" if language.startswith(("zh", "cn", "中")) else "en"
    duration = _pick(case, *DURATION_KEYS)
    return {"min_slides": minimum, "max_slides": max(3, maximum), "language": language,
            "audience": _pick(case, "audience", "target_audience", "audience_desc"),
            "duration_min": float(duration) if duration else None,
            "required_sections": _pick(case, "required_sections", "sections", "must_cover") or [],
            "title": _pick(case, "title", "deck_title", "presentation_title")}


def find_inputs(input_dir: Path, case: dict) -> dict:
    def resolve(value):
        if not value:
            return None
        path = Path(value)
        if not path.is_absolute():
            path = input_dir / path
        return path if path.is_file() else None

    paper = resolve(_pick(case, "paper", "pdf", "source", "paper_pdf", "source_pdf"))
    if paper is None:
        pdfs = sorted(input_dir.rglob("*.pdf"))
        if pdfs:
            paper = max(pdfs, key=lambda p: p.stat().st_size)
    template = resolve(_pick(case, "template", "template_pptx", "master", "template_file"))
    deck = resolve(_pick(case, "starting_deck", "deck", "slides", "starting_pptx"))
    pptxs = sorted(p for p in input_dir.rglob("*.pptx") if "template" not in p.name.lower())
    if template is None:
        named = [p for p in input_dir.rglob("*.pptx") if "template" in p.name.lower()]
        template = named[0] if named else None
    if deck is None and pptxs:
        deck = pptxs[0]
    return {"paper": paper, "template": template, "deck": deck}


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
