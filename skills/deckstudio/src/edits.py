"""Instruction-driven edits on the slide plan (compress / expand / audience / language / title).

Edits are extractive, not generative: "compress" keeps the leading paper sentences,
"expand" pulls the next sentences from the paper, "audience" rewrites the title slide
subtitle, "language" switches the deck's title and note labels (paper quotes stay in
the paper's language). Direct title/bullet replacements are accepted from the case and
are checked by the numbers/evidence verifier like any other text.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import outline as outline_mod
import paper as paper_mod

NUM = re.compile(r"\d+(?:[.,]\d+)*%?")
SLIDE_REFS = (re.compile(r"slide\s*(\d+)", re.I), re.compile(r"第\s*(\d+)\s*页"),
              re.compile(r"page\s*(\d+)", re.I))


def load_edits(case: dict, input_dir: Path) -> list[dict]:
    raw = None
    for key in ("edits", "edit_requests", "instructions", "edit_plan", "revisions"):
        if case.get(key) is not None:
            raw = case[key]
            break
    if raw is None:
        for name in ("edits.json", "edit_requests.json", "instructions.json"):
            path = input_dir / name
            if path.is_file():
                try:
                    raw = json.loads(path.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    raw = None
                break
    if isinstance(raw, str):
        raw = [{"instruction": raw}]
    if isinstance(raw, dict):
        raw = raw.get("edits") or raw.get("instructions") or raw.get("requests") or [raw]
    out: list[dict] = []
    for index, item in enumerate(raw or []):
        if isinstance(item, str):
            item = {"instruction": item}
        if not isinstance(item, dict):
            continue
        record = dict(item)
        record["id"] = str(record.get("id") or f"e{index + 1}")
        if record.get("slide") is None:
            record["slide"] = record.get("page") or record.get("slide_index")
        record["action"] = record.get("action") or record.get("op") or record.get("type")
        record["instruction"] = (record.get("instruction") or record.get("command")
                                 or record.get("text") or record.get("prompt") or "")
        out.append(record)
    return out


def parse_instruction(instruction: str) -> tuple[str | None, int | None, dict]:
    text = instruction or ""
    low = text.lower()
    slide = None
    for rx in SLIDE_REFS:
        match = rx.search(text)
        if match:
            slide = int(match.group(1))
            break
    action = None
    for name, words in (
        ("compress", ("compress", "shorten", "condense", "trim", "精简", "压缩", "缩短")),
        ("expand", ("expand", "elaborate", "add detail", "扩写", "展开", "补充", "加长")),
        ("audience", ("audience", "review panel", "导师", "听众", "受众", "评审", "面向")),
        ("language", ("translate", "language", "english", "chinese", "中文", "英文", "翻译", "语言")),
        ("title", ("title", "标题", "题名")),
        ("rollback", ("rollback", "revert", "回退", "回滚", "还原")),
    ):
        if any(word in low for word in words):
            action = name
            break
    extra: dict = {}
    match = re.search(r"(\d+)\s*(?:bullet|bullets|point|points|条)", low)
    if match:
        extra["keep_bullets"] = int(match.group(1))
        extra["add_sentences"] = int(match.group(1))
    if action == "language":
        extra["language"] = "zh" if ("中文" in text or "chinese" in low) else (
            "en" if ("english" in low or "英文" in low) else None)
    if action == "audience":
        match = re.search(r"(?:to|for|为|面向|给)\s*([A-Za-z0-9\u4e00-\u9fff][A-Za-z0-9\u4e00-\u9fff _-]{1,40})",
                          text)
        if match:
            extra["audience"] = match.group(1).strip()
    return action, slide, extra


def _slide_by_spec(plan: dict, spec) -> dict | None:
    if spec is None:
        return None
    try:
        index = int(spec)
    except (TypeError, ValueError):
        needle = str(spec).lower()
        for slide in plan["slides"]:
            if needle in (slide.get("title") or "").lower():
                return slide
        return None
    for slide in plan["slides"]:
        if int(slide["index"]) == index:
            return slide
    return None


def _page_of(source: dict, sentence: str) -> int | None:
    target = " ".join(sentence.split())
    for index, text in enumerate(source.get("pages", []), start=1):
        if target in " ".join(text.split()):
            return index
    return None


def _source_for(sentence: str, source: dict, slide: dict) -> dict:
    page = _page_of(source, sentence) or 1
    section = ""
    for existing in slide.get("sources") or []:
        if existing.get("section"):
            section = existing.get("section") or ""
            break
    return {"paper_page": page, "section": section, "label": None,
            "quote": " ".join(sentence.split())[:400],
            "numbers": sorted(set(NUM.findall(sentence)))}


def _trim_sources(sources: list[dict], bullets: list[str]) -> list[dict]:
    kept: list[dict] = []
    seen: set[str] = set()
    for item in sources:
        quote = item.get("quote", "")
        if quote in bullets and quote not in seen:
            kept.append(item)
            seen.add(quote)
    return kept or sources[:1]


def _candidates(source: dict, slide: dict) -> list[str]:
    """Candidate sentences for expansion: same section as the slide's sources, never the title."""
    title = (source.get("title") or "").strip()
    sections = source.get("sections") or []
    section_keys = {str(s.get("section")) for s in slide.get("sources") or [] if s.get("section")}
    texts = [sec.get("text") or "" for sec in sections
             if str(sec.get("key")) in section_keys or str(sec.get("name")) in section_keys]
    if not texts:
        texts = list(source.get("pages") or [])
    sentences: list[str] = []
    for text in texts:
        for sentence in paper_mod.sentences(text):
            sentence = " ".join(sentence.split())
            if not (30 <= len(sentence) <= 170):
                continue
            if title and (sentence.startswith(title[:30]) or title[:30] in sentence):
                continue
            if sentence not in sentences:
                sentences.append(sentence)
    existing = set(slide.get("bullets") or [])
    return [s for s in sentences if s not in existing]


def _apply_audience(plan: dict, audience: str) -> None:
    if not audience:
        return
    labels = outline_mod.LABELS.get(plan.get("language", "en"), outline_mod.LABELS["en"])
    plan["slides"][0]["bullets"] = [f"{labels['subtitle']} - {audience}"]
    plan.setdefault("constraints", {})["audience"] = audience


def _apply_language(plan: dict, language: str | None) -> None:
    if not language:
        return
    lang = "zh" if str(language).lower().startswith(("zh", "cn", "中")) else "en"
    plan["language"] = lang
    plan.setdefault("constraints", {})["language"] = lang
    labels = outline_mod.LABELS[lang]
    notes = outline_mod.NOTES[lang]
    title_map = {"problem": "problem", "approach": "approach", "limitations": "limitations",
                 "conclusion": "conclusion", "sources": "sources"}
    for slide in plan["slides"]:
        kind = slide.get("kind")
        if kind in title_map:
            slide["title"] = labels[title_map[kind]]
            slide["notes"] = notes.get(kind, "")  # language-only; no page needed
        elif kind == "title":
            notes_text = notes.get("title", "")
            slide["notes"] = notes_text
        elif kind == "evidence":
            page = 1
            label = (slide.get("title") or "").split(":", 1)[0]
            if slide.get("sources"):
                page = slide["sources"][0].get("paper_page") or 1
            slide["notes"] = notes.get("evidence", "").format(page=page, label=label)


def apply(edit: dict, plan: dict, source: dict) -> dict:
    action = edit.get("action")
    instruction = edit.get("instruction") or ""
    slide_spec = edit.get("slide")
    if not action:
        parsed_action, parsed_slide, extra = parse_instruction(instruction)
        action = parsed_action
        if slide_spec is None:
            slide_spec = parsed_slide
        for key, value in extra.items():
            edit.setdefault(key, value)
    record = {"id": edit["id"], "action": action or "unknown", "instruction": instruction,
              "status": "unapplied", "note": "", "slide": None, "before": None, "after": None}

    if action == "audience":
        _apply_audience(plan, edit.get("audience") or "")
        record["status"] = "applied" if edit.get("audience") else "unapplied"
        record["note"] = ("标题页副标题改为受众说明（要点原文不动）" if edit.get("audience")
                          else "缺少 audience 参数")
        record["after"] = {"title_slide_bullets": plan["slides"][0]["bullets"]}
        return record
    if action == "language":
        language = edit.get("language")
        _apply_language(plan, language)
        record["status"] = "applied" if language else "unapplied"
        record["note"] = ("标题与讲稿备注改语言；论文原句要点保持原文（未翻译）" if language
                          else "没有给出目标语言")
        record["after"] = {"language": plan.get("language")}
        return record

    slide = _slide_by_spec(plan, slide_spec)
    if slide is None:
        record["note"] = "找不到指定页"
        return record
    record["slide"] = slide["index"]
    before = {"title": slide.get("title"), "bullets": list(slide.get("bullets") or []),
              "notes": slide.get("notes")}
    if action == "compress":
        keep = max(1, int(edit.get("keep_bullets") or 1))
        bullets = list(slide.get("bullets") or [])[:keep]
        if not bullets:
            record["note"] = "该页没有要点可压缩"
            return record
        slide["bullets"] = bullets
        slide["sources"] = _trim_sources(slide.get("sources") or [], bullets)
        record["status"] = "applied"
        record["note"] = f"保留前 {len(bullets)} 条要点（抽取式，未改写）"
    elif action == "expand":
        add = max(1, int(edit.get("add_sentences") or 1))
        added: list[str] = []
        for sentence in _candidates(source, slide):
            if sentence in (slide.get("bullets") or []):
                continue
            slide["bullets"].append(sentence)
            slide["sources"].append(_source_for(sentence, source, slide))
            added.append(sentence)
            if len(added) >= add or len(slide["bullets"]) >= 3:
                break
        record["status"] = "applied" if added else "unapplied"
        record["note"] = (f"新增 {len(added)} 条论文原句" if added
                          else "论文中找不到可补充的句子（或已达 3 条）")
    elif action in {"title", "set_title"}:
        new_title = edit.get("title") or edit.get("text") or ""
        if not new_title:
            record["note"] = "缺少标题文本"
            return record
        slide["title"] = str(new_title)
        record["status"] = "applied"
        record["note"] = "标题替换为给定文本"
    elif action in {"bullets", "set_bullets", "edit_bullets"}:
        new_bullets = edit.get("bullets") or edit.get("text")
        if isinstance(new_bullets, str):
            new_bullets = [new_bullets]
        if not isinstance(new_bullets, list) or not new_bullets:
            record["note"] = "缺少要点文本"
            return record
        slide["bullets"] = [str(item) for item in new_bullets]
        slide["sources"] = (slide.get("sources") or [])[:len(slide["bullets"])]
        record["status"] = "applied"
        record["note"] = "要点替换为给定文本（数字/引用由校验器对照论文核对）"
    else:
        record["note"] = "未识别的编辑动作"
    record["before"] = before
    record["after"] = {"title": slide.get("title"), "bullets": list(slide.get("bullets") or []),
                       "notes": slide.get("notes")}
    return record
