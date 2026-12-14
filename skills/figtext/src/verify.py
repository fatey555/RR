"""Check the new figure against the old one and against the label table.

Nine checks, each corresponding to a failure the brief names:

  * ``graphics_changed`` — a non-text element differs from the input (structure,
    geometry, colour or connection changed);
  * ``non_target_text_changed`` — a text element that was not in the label table
    was edited;
  * ``target_text_wrong`` — the output SVG does not contain the required text for a
    target label in the requested language mode;
  * ``old_text_left`` — the wrong/old string is still somewhere in the text;
  * ``language_wrong`` — en-only output contains Chinese, or bilingual output is
    missing one language;
  * ``text_overlap`` — two text blocks now overlap that did not before;
  * ``text_outside_canvas`` — a text block leaves the viewBox;
  * ``font_too_small`` — a text element is below the minimum size;
  * ``line_too_long`` — a written line exceeds its available width.

The target checks read the **output SVG itself**, not what the pipeline says it
wrote, so tampering with the file is caught.
"""
from __future__ import annotations

import re
from collections import Counter

import svgtext

CJK = re.compile(r"[\u4e00-\u9fff]")
CJK_PUNCT = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")


def _norm(text: str) -> str:
    """Whitespace-normalise; spaces adjacent to CJK are dropped for comparison."""
    s = " ".join((text or "").split())
    s = re.sub(r"\s+(?=[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef])", "", s)
    s = re.sub(r"(?<=[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef])\s+", "", s)
    return s


def _squash(text: str) -> str:
    return "".join((text or "").split())


def join_lines(lines: list[str]) -> str:
    """Rebuild a paragraph from wrapped lines: space between Latin words, none at CJK."""
    if not lines:
        return ""
    out = lines[0]
    for line in lines[1:]:
        if not out or not line:
            out += line
        elif CJK_PUNCT.search(out[-1]) or CJK_PUNCT.search(line[0]):
            out += line
        else:
            out += " " + line
    return out


def nontext_signature(root) -> list[tuple]:
    out = []

    def walk(element):
        if svgtext.local(element.tag) in {"text", "tspan"}:
            return
        out.append((svgtext.local(element.tag), tuple(sorted(element.attrib.items()))))
        for child in element:
            walk(child)

    walk(root)
    return out


def text_signature(root) -> list[tuple]:
    out = []
    for element in root.iter():
        if svgtext.local(element.tag) != "text":
            continue
        out.append((svgtext.content_of(element), tuple(sorted(element.attrib.items()))))
    return out


def verify(before_text: str, after_text: str, labels: list[dict], mode: str,
           font: dict, applied: list[dict], viewbox: tuple[float, float, float, float]) -> dict:
    errors: list[dict] = []
    checks = {key: True for key in ("graphics_preserved", "non_target_text_preserved",
                                    "target_text_correct", "old_text_removed",
                                    "language_mode", "no_overlap", "inside_canvas",
                                    "font_floor", "lines_fit")}
    before = svgtext.parse(before_text)
    after = svgtext.parse(after_text)

    if nontext_signature(before) != nontext_signature(after):
        checks["graphics_preserved"] = False
        errors.append({"kind": "graphics_changed", "owner": "svg",
                       "detail": "非文本元素的标签/属性与输入不一致"})

    target_old = {str(l.get("old")) for l in labels if l.get("old")}
    before_non_target = Counter(t for t, _ in text_signature(before) if t not in target_old)
    after_all_texts = [t for t, _ in text_signature(after)]
    missing_non_target = before_non_target - Counter(after_all_texts)
    if missing_non_target:
        checks["non_target_text_preserved"] = False
        errors.append({"kind": "non_target_text_changed", "owner": "svg",
                       "detail": f"非目标文字被改动：{list(missing_non_target)[:3]}"})

    after_records = svgtext.text_records(after)
    after_joined = [_norm(join_lines(r["lines"])) for r in after_records]

    # target text correctness (read from the output SVG)
    for item in applied:
        label = item["label"]
        expected, _note = svgtext.required_variants(label, mode)
        want = _norm(" ".join(expected))
        if want not in after_joined:
            checks["target_text_correct"] = False
            errors.append({"kind": "target_text_wrong", "owner": label["id"],
                           "detail": f"输出 SVG 中没有期望文字 {want!r}"})
        old = item.get("old_raw") or label.get("old")
        if old and old != want:
            if CJK.search(old):
                left = any(old in t for t in after_all_texts) or any(
                    old in _norm(t) for t in after_all_texts)
            else:
                pattern = re.compile(r"(?<![A-Za-z0-9])" + re.escape(old) + r"(?![A-Za-z0-9])")
                left = any(pattern.search(t) for t in after_all_texts)
            if left:
                checks["old_text_removed"] = False
                errors.append({"kind": "old_text_left", "owner": label["id"],
                               "detail": f"旧文字 {old!r} 仍在图中"})

    # language mode
    if mode == "en":
        for line in after_all_texts:
            if CJK.search(line):
                checks["language_mode"] = False
                errors.append({"kind": "language_wrong", "owner": "svg",
                               "detail": f"英文版本中出现中文：{line[:40]}"})
    elif mode == "zh":
        for item in applied:
            label = item["label"]
            en = label.get("en")
            if en and label.get("zh") and en != label.get("zh"):
                if any(_squash(en) in _squash(t) for t in after_all_texts):
                    checks["language_mode"] = False
                    errors.append({"kind": "language_wrong", "owner": label["id"],
                                   "detail": "中文版本中出现英文对照行"})
    elif mode == "bilingual":
        for item in applied:
            label = item["label"]
            joined = _squash(" ".join(after_joined))
            if label.get("zh") and _squash(label["zh"]) not in joined:
                checks["language_mode"] = False
                errors.append({"kind": "language_wrong", "owner": label["id"],
                               "detail": "双语输出缺少中文"})
            if label.get("en") and _squash(label["en"]) not in joined:
                checks["language_mode"] = False
                errors.append({"kind": "language_wrong", "owner": label["id"],
                               "detail": "双语输出缺少英文"})

    # overlap: only flag overlaps that were not there before
    before_records = svgtext.text_records(before)
    before_boxes = [svgtext.text_bbox(r) for r in before_records]
    after_boxes = [svgtext.text_bbox(r) for r in after_records]
    before_pairs = set()
    for i in range(len(before_boxes)):
        for j in range(i + 1, len(before_boxes)):
            if svgtext.overlap(before_boxes[i], before_boxes[j]) > 1:
                before_pairs.add((i, j))
    vx, vy, vw, vh = viewbox
    for i in range(len(after_boxes)):
        for j in range(i + 1, len(after_boxes)):
            if svgtext.overlap(after_boxes[i], after_boxes[j]) > 1 and (i, j) not in before_pairs:
                checks["no_overlap"] = False
                errors.append({"kind": "text_overlap", "owner": "svg",
                               "detail": f"文字块重叠：{after_records[i]['text'][:20]!r} 与 "
                                         f"{after_records[j]['text'][:20]!r}"})
        box = after_boxes[i]
        if box["x0"] < vx - 1 or box["x1"] > vx + vw + 1 or box["y0"] < vy - 1 \
                or box["y1"] > vy + vh + 1:
            checks["inside_canvas"] = False
            errors.append({"kind": "text_outside_canvas", "owner": "svg",
                           "detail": f"文字超出画布：{after_records[i]['text'][:20]!r}"})
        if after_records[i]["font_size"] < font.get("min_size", 8) - 1e-6:
            checks["font_floor"] = False
            errors.append({"kind": "font_too_small", "owner": "svg",
                           "detail": f"{after_records[i]['text'][:20]!r} 字号 "
                                     f"{after_records[i]['font_size']}"})

    for item in applied:
        width = item.get("max_width")
        if width:
            for line in item.get("lines", []):
                if svgtext.measure(line, item.get("font_size", 12)) > width * 1.05:
                    checks["lines_fit"] = False
                    errors.append({"kind": "line_too_long", "owner": item["label"]["id"],
                                   "detail": f"行超出可用宽度：{line[:30]!r}"})

    counts: dict[str, int] = {}
    for error in errors:
        counts[error["kind"]] = counts.get(error["kind"], 0) + 1
    return {"status": "pass" if not errors else "needs_fix",
            "checks": checks, "errors": errors,
            "counts": {"errors": len(errors), "by_kind": counts}}
