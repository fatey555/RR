"""Turn the paper into a page-level narrative: slides, bullets, notes, evidence.

Each slide carries one claim; every bullet is a sentence quoted from the paper (not
rewritten), with the paper page, section and figure/table label it came from, plus
the numeric tokens it contains. The verifier checks those against the paper text.
"""
from __future__ import annotations

import re
from pathlib import Path

import paper as paper_mod

LABELS = {
    "en": {"problem": "Research question", "approach": "Approach", "evidence": "Evidence",
           "limitations": "Limitations and next steps", "conclusion": "Takeaways",
           "sources": "Sources", "subtitle": "Academic presentation"},
    "zh": {"problem": "研究问题", "approach": "方法路线", "evidence": "证据",
           "limitations": "局限与后续", "conclusion": "结论", "sources": "来源",
           "subtitle": "学术汇报"},
}

NOTES = {
    "en": {
        "title": "Open by naming the paper and its one-sentence question. Keep this slide on screen for a beat before moving on.",
        "problem": "Transition: motivate the gap before any method. Emphasise the first bullet; the abstract is on p. {page}. Ask the audience whether this gap is familiar.",
        "approach": "Walk the approach once, left to right, then stop. Method details sit on p. {page}; do not read the bullets aloud.",
        "evidence": "This is the core slide: show {label} on p. {page} and state what it establishes. If asked about a number, point back to {label}. Bridge to the next slide in one sentence.",
        "limitations": "Say the limitation plainly before the takeaway. If challenged, the discussion on p. {page} covers this.",
        "conclusion": "Close on the last bullet. Restate the single takeaway and stop; do not add new claims.",
        "sources": "Offer the evidence map for questions; do not read it aloud.",
    },
    "zh": {
        "title": "先说明论文与一句话研究问题，停顿一下再翻页。",
        "problem": "先交代研究缺口，再进入方法。强调第一条要点；摘要见第 {page} 页。可以问听众是否熟悉这个缺口。",
        "approach": "方法只讲一遍，从左到右，然后停下。方法细节见第 {page} 页；不要逐条朗读要点。",
        "evidence": "这是核心页：展示 {label}（第 {page} 页），说明它支持什么结论。被问到数字时指回 {label}。用一句话过渡到下一页。",
        "limitations": "在结论前把局限说清楚。若被追问，讨论见第 {page} 页。",
        "conclusion": "落在最后一条要点上，重申一个核心结论即可，不要加新主张。",
        "sources": "证据映射表留给提问时使用，不要朗读。",
    },
}

NUM = re.compile(r"\d+(?:[.,]\d+)*%?")


def _numbers(text: str) -> list[str]:
    return sorted(set(NUM.findall(text or "")))


def _refs(text: str) -> list[str]:
    out = []
    for match in re.finditer(r"Fig(?:ure)?\.?\s*(\d+)", text or ""):
        out.append(f"Fig. {match.group(1)}")
    for match in re.finditer(r"Table\s*(\d+)", text or ""):
        out.append(f"Table {match.group(1)}")
    return sorted(set(out))


def _page_of(paper: dict, sentence: str) -> int | None:
    target = " ".join(sentence.split())
    for index, text in enumerate(paper["pages"], start=1):
        if target in " ".join(text.split()):
            return index
    return None


def _section_of(paper: dict, sentence: str, page: int | None) -> str:
    target = " ".join(sentence.split())
    for section in paper["sections"]:
        if target in " ".join(section["text"].split()):
            return section["key"] or section["name"]
    if page is not None:
        for section in paper["sections"]:
            if section["page"] == page:
                return section["key"] or section["name"]
    return ""


def _pick_sentences(text: str, limit: int = 3, max_len: int = 170,
                    min_len: int = 30) -> list[str]:
    chosen = []
    for sentence in paper_mod.sentences(text):
        sentence = " ".join(sentence.split())
        if not (min_len <= len(sentence) <= max_len):
            continue
        if sentence.lower().startswith(("fig.", "figure", "table")):
            continue
        if sentence in chosen:
            continue
        chosen.append(sentence)
        if len(chosen) >= limit:
            break
    return chosen


def _source(paper: dict, quote: str, page: int | None = None, section: str | None = None,
            label: str | None = None) -> dict:
    page = page or _page_of(paper, quote) or 1
    section = section or _section_of(paper, quote, page)
    return {"paper_page": int(page), "section": section, "label": label,
            "quote": " ".join(quote.split())[:400], "numbers": _numbers(quote)}


def build(paper: dict, case: dict, cons: dict) -> dict:
    lang = cons["language"]
    labels = LABELS.get(lang, LABELS["en"])
    notes_tpl = NOTES.get(lang, NOTES["en"])
    cap = max(3, int(cons["max_slides"]))
    slides: list[dict] = []

    def make_slide(kind: str, title: str, bullets: list[str], sources: list[dict],
                   page: int | None = None, label: str | None = None,
                   image: str | None = None) -> dict:
        note = notes_tpl.get(kind, "").format(page=page or 1, label=label or "the evidence")
        return {"kind": kind, "title": title, "claim": title, "bullets": bullets,
                "image": image, "sources": sources, "notes": note}

    # ---- title ----
    title = cons.get("title") or paper["title"] or Path(paper["path"]).stem
    subtitle = labels["subtitle"]
    if cons.get("audience"):
        subtitle += f" - {cons['audience']}"
    title_slide = make_slide("title", title, [subtitle],
                             [_source(paper, title, page=1, section="title")], page=1)
    slides.append(title_slide)

    # ---- research question ----
    abstract = paper_mod.section_text(paper, "abstract")
    intro = paper_mod.section_text(paper, "introduction")
    problem_bullets = _pick_sentences(abstract, 3) or _pick_sentences(intro, 2)
    if not problem_bullets:
        problem_bullets = _pick_sentences(paper["full_text"], 2)
    slides.append(make_slide("problem", labels["problem"], problem_bullets,
                             [_source(paper, b) for b in problem_bullets]))

    # ---- approach ----
    methods = paper_mod.section_text(paper, "methods")
    method_bullets = _pick_sentences(methods, 3) or _pick_sentences(paper["full_text"], 2)
    slides.append(make_slide("approach", labels["approach"], method_bullets,
                             [_source(paper, b) for b in method_bullets]))

    # ---- evidence slides ----
    results = paper_mod.section_text(paper, "results")
    discussion = paper_mod.section_text(paper, "discussion")
    corpus: list[str] = []
    for text in (results, discussion, paper["full_text"]):
        for sentence in paper_mod.sentences(text):
            sentence = " ".join(sentence.split())
            if sentence and sentence not in corpus:
                corpus.append(sentence)
    evidence_slides: list[dict] = []
    for item in paper["evidence"]:
        label = item["label"]
        caption = item["caption"]
        needles = [label, label.replace(".", ""), label.lower()]
        observed: list[str] = []
        position = None
        for index, sentence in enumerate(corpus):
            if sentence == caption or not (30 <= len(sentence) <= 180):
                continue
            if any(needle.lower() in sentence.lower() for needle in needles):
                observed.append(sentence)
                if position is None:
                    position = index
                if len(observed) >= 2:
                    break
        supporting: list[str] = []
        if position is not None:
            for sentence in corpus[position + 1:position + 6]:
                if 30 <= len(sentence) <= 180 and sentence != caption:
                    supporting.append(sentence)
                if len(observed) + len(supporting) >= 2:
                    break
        bullets: list[str] = []
        for candidate in [caption] + observed + supporting:
            if candidate and candidate not in bullets:
                bullets.append(candidate)
        bullets = bullets[:3]
        sources = [_source(paper, b) for b in bullets]
        sources.append(_source(paper, caption, page=item["page"],
                               label=label, section=_section_of(paper, caption, item["page"])))
        short = caption
        if len(short) > 58:
            short = short[:55].rsplit(" ", 1)[0] + "..."
        slide_title = f"{label}: {short}"
        evidence_slides.append(make_slide("evidence", slide_title, bullets, sources,
                                          page=item["page"], label=label,
                                          image=item.get("region")))

    # ---- limitations and conclusion ----
    limitations_text = paper_mod.section_text(paper, "limitations")
    limit_pool = []
    for text in (limitations_text, discussion, paper["full_text"]):
        for sentence in paper_mod.sentences(text):
            low = sentence.lower()
            if any(word in low for word in ("limit", "future work", "remains unknown",
                                            "remains unclear", "not tested", "only in")):
                if sentence not in limit_pool and len(sentence) <= 190:
                    limit_pool.append(sentence)
        if limit_pool:
            break
    if not limit_pool:
        limit_pool = _pick_sentences(discussion, 2)
    slides.append(make_slide("limitations", labels["limitations"], limit_pool[:3],
                             [_source(paper, b) for b in limit_pool[:3]]))

    conclusion = paper_mod.section_text(paper, "conclusion")
    conclusion_bullets = _pick_sentences(conclusion, 3) or _pick_sentences(
        paper_mod.section_text(paper, "discussion"), 2)
    slides.append(make_slide("conclusion", labels["conclusion"], conclusion_bullets,
                             [_source(paper, b) for b in conclusion_bullets]))

    # ---- slide budget: insert evidence slides between approach and limitations ----
    fixed = len(slides) + 1  # + sources slide if it fits
    budget = cap - len(slides)
    if cap >= 8:
        budget -= 1  # reserve one for the sources slide
    chosen_evidence = evidence_slides[:max(0, min(len(evidence_slides), budget))]
    insert_at = 3
    slides = slides[:insert_at] + chosen_evidence + slides[insert_at:]

    # ---- sources slide (only if within budget) ----
    if len(slides) < cap:
        body = [f"Paper: {Path(paper['path']).name}",
                "Page-level evidence: evidence_map.json",
                "Claims are quoted from the paper; evidence figures are page regions, not redrawn."]
        slides.append(make_slide("sources", labels["sources"], body,
                                 [_source(paper, paper["title"], page=1, section="title")]))

    # renumber, attach the explicit claim, the timing budget and the hand-over
    try:
        total_seconds = int(float(cons["duration_min"]) * 60) if cons.get("duration_min") else None
    except (TypeError, ValueError):
        total_seconds = None
    per_slide = max(15, round(total_seconds / len(slides))) if total_seconds and slides else None
    for index, slide in enumerate(slides, start=1):
        slide["index"] = index
        slide["claim"] = slide.get("claim") or slide.get("title", "")
        if per_slide:
            slide["seconds"] = per_slide
        following = slides[index].get("title", "") if index < len(slides) else None
        slide["next"] = following
        if following:
            bridge = (f" 下一页：{following}。" if lang == "zh" else f" Next: {following}.")
            slide["notes"] = (slide.get("notes", "").rstrip() + bridge).strip()
    return {"title": title, "language": lang, "paper": {
        "file": Path(paper["path"]).name, "pages": paper["page_count"], "title": paper["title"]},
        "constraints": {"min_slides": cons["min_slides"], "max_slides": cons["max_slides"],
                        "audience": cons.get("audience"), "duration_min": cons.get("duration_min"),
                        "language": lang},
        "slides": slides}
