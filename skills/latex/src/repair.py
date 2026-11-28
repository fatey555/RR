"""Repair only what cannot be corrupted, and record every repair.

The temptation with LaTeX repair is to fix everything the scanner found. That breaks
documents. Two examples:

  * ``_`` and ``^`` are errors in text mode but **legal inside a label or citation
    key** (``\\label{sec_a}``, ``\\cite{wang_2020}``). Escaping them blindly turns
    ``sec_a`` into ``sec\\_a`` — the label no longer matches any ``\\ref``.
  * ``%`` starts a comment, so "escaping" a stray one can silently change what the
    rest of the line means.

So the repairer handles the cases with a single safe outcome — moving a label after
its caption, closing ``\\end{document}``, dropping a duplicate package load, escaping
a text-mode ``#`` — and leaves the rest as a diagnosis for a human. What it did is
recorded with before/after so the change is auditable, and what it deliberately did
not do is recorded too.
"""
from __future__ import annotations

import re

LABEL_BEFORE_CAPTION = re.compile(
    r"(\\begin\s*\{(?:figure\*?|table\*?)\})(.*?)(\\end\s*\{(?:figure\*?|table\*?)\})",
    re.DOTALL,
)


def _move_label_after_caption(text: str) -> tuple[str, list[dict]]:
    repairs: list[dict] = []

    def fix_block(match: re.Match) -> str:
        opening, body, closing = match.group(1), match.group(2), match.group(3)
        label = re.search(r"\\label\s*\{([^}]+)\}", body)
        caption = re.search(r"\\caption\s*\{", body)
        if not label or not caption or label.start() > caption.start():
            return match.group(0)
        # Find the end of the caption's braced argument so the label lands after it.
        depth, index = 0, caption.end() - 1
        while index < len(body):
            if body[index] == "{":
                depth += 1
            elif body[index] == "}":
                depth -= 1
                if depth == 0:
                    break
            index += 1
        caption_end = index + 1
        label_text = label.group(0)
        new_body = body[:label.start()] + body[label.end():]
        # Recompute the caption end after removal.
        caption_after = re.search(r"\\caption\s*\{", new_body)
        depth, index = 0, caption_after.end() - 1
        while index < len(new_body):
            if new_body[index] == "{":
                depth += 1
            elif new_body[index] == "}":
                depth -= 1
                if depth == 0:
                    break
            index += 1
        new_body = new_body[:index + 1] + "\n  " + label_text + new_body[index + 1:]
        repairs.append({
            "kind": "label_before_caption",
            "before": f"{label_text} … \\caption{{…}}",
            "after": f"\\caption{{…}}\n  {label_text}",
            "reason": "\\label 必须紧跟 \\caption 才能取到该图表的编号，否则 \\ref 指向错误编号",
        })
        return opening + new_body + closing

    return LABEL_BEFORE_CAPTION.sub(fix_block, text), repairs


def _append_end_document(text: str) -> tuple[str, list[dict]]:
    if "\\end{document}" in text:
        return text, []
    return (text.rstrip() + "\n\n\\end{document}\n",
            [{"kind": "missing_end_document", "before": "(文件结束)", "after": "\\end{document}",
              "reason": "补上正文结束标记；缺少它时 TeX 会报 Emergency stop 且不产生 PDF"}])


def _drop_duplicate_package(text: str) -> tuple[str, list[dict]]:
    repairs: list[dict] = []
    seen: set[str] = set()
    pattern = re.compile(r"\\usepackage\s*(\[[^\]]*\])?\s*\{([^}]+)\}")

    def fix(match: re.Match) -> str:
        names = [n.strip() for n in match.group(2).split(",") if n.strip()]
        if len(names) != 1:
            return match.group(0)          # multi-package loads are left alone
        name = names[0]
        if name not in seen:
            seen.add(name)
            return match.group(0)
        repairs.append({
            "kind": "duplicate_package", "before": match.group(0), "after": "(已删除)",
            "reason": f"{name} 已在导言区加载过；重复加载会在选项冲突时产生难查的报错",
        })
        return ""

    return pattern.sub(fix, text), repairs


def _escape_hash(text: str) -> tuple[str, list[dict]]:
    """Escape a text-mode '#'. Inside a definition ('#1') it is legitimate."""
    repairs: list[dict] = []
    pattern = re.compile(r"(?<![\\#])#(?![0-9])")

    def fix(match: re.Match) -> str:
        prefix = text[:match.start()]
        # Skip macro parameter references: the nearest preceding \def/\newcommand
        # within the same braces scope.
        if re.search(r"\\(?:def|gdef|edef|xdef|newcommand|renewcommand)\b[^\n]*$", prefix):
            return match.group(0)
        repairs.append({
            "kind": "unescaped_special", "before": "#", "after": "\\#",
            "reason": "# 在正文中是宏参数符号，必须写成 \\# 才能输出井号",
        })
        return "\\#"

    return pattern.sub(fix, text), repairs


REPAIRS = [
    _move_label_after_caption,
    _drop_duplicate_package,
    _escape_hash,
    _append_end_document,      # last: it depends on the text ending properly
]

# Diagnostics the repairer deliberately leaves to a human, with the reason.
NOT_REPAIRED = {
    "unbalanced_braces": "缺一个花括号时，插入位置有多种可能，猜错会改变文档结构",
    "environment_mismatch": "环境名拼写错误与漏关闭难以区分，补错会掩盖真实问题",
    "unclosed_environment": "结束标签应插入的位置取决于作者意图的段落范围",
    "math_mode_unbalanced": "$ 缺失位置无法定位：可能是行内公式，也可能是想输出美元符号",
    "left_right_unbalanced": "\\left/\\right 需成对，但补哪一个取决于公式结构",
    "undefined_reference": "需要作者确认是补 \\label 还是改引用名",
    "undefined_citation": "需要作者确认文献键的正确拼写，或补 .bib 条目",
    "unescaped_special": "仅自动处理 #；_ 与 ^ 在 \\label/\\cite 的键里合法，盲目转义会破坏标签",
    "usepackage_after_document": "应该把哪几个宏包移到导言区需要人工判断加载顺序",
}


def repair(sources: dict[str, str],
           main: str | None = None) -> tuple[dict[str, str], list[dict], list[dict]]:
    """Apply the safe repairs; return new sources, the repair log, and the deferred list.

    ``\\end{document}`` is appended to the **main** file only. Appending it to a
    fragment pulled in by ``\\input`` creates an ``\\end{document}`` with no
    ``\\begin{document}`` — a repair that introduces a new fault, which is exactly
    what this module is supposed to avoid.
    """
    out: dict[str, str] = {}
    log: list[dict] = []
    deferred: list[dict] = []
    for name, content in sources.items():
        updated = content
        for func in REPAIRS:
            if func is _append_end_document and main not in (None, name):
                continue
            updated, repairs = func(updated)
            for item in repairs:
                log.append({"file": name, **item})
        out[name] = updated
    return out, log, deferred


def deferred_by_kind(diagnostics: list[dict]) -> list[dict]:
    """Report what was found but intentionally not repaired."""
    out = []
    for kind, reason in NOT_REPAIRED.items():
        affected = [d for d in diagnostics if d["kind"] == kind]
        if affected:
            out.append({"kind": kind, "count": len(affected), "reason": reason,
                        "locations": [f"{d['file']}:{d['line']}" for d in affected[:8]]})
    return out
