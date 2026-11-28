"""Static analysis of a LaTeX project: find what will break the build, with line numbers.

A TeX engine reports the first fatal error and stops. Most of what goes wrong in a
first compile is visible in the source itself, so this scanner reports **all** of it
at once, each with a file, a line and a root cause — which is the difference between
"it failed" and "line 42, an unclosed `align` environment, because `\\end{aling}`".

The scanner is comment-aware and skips verbatim-like environments, so `%` and `_` in
listings are not mistaken for faults.
"""
from __future__ import annotations

import re

VERBATIM_ENVS = {
    "verbatim", "verbatim*", "lstlisting", "minted", "alltt", "comment",
    "equation*", "align*", "gather*", "multline*",   # star envs: no numbering issues
}
MATH_ENVS = {"equation", "equation*", "align", "align*", "gather", "gather*",
             "multline", "multline*", "eqnarray", "eqnarray*", "displaymath", "math"}
TABLE_ENVS = {"tabular", "tabular*", "tabularx", "longtable", "array", "matrix",
              "pmatrix", "bmatrix", "vmatrix", "align", "align*", "cases"}

BEGIN = re.compile(r"\\begin\s*\{([^}]+)\}")
END = re.compile(r"\\end\s*\{([^}]+)\}")
LABEL = re.compile(r"\\label\s*\{([^}]+)\}")
REF = re.compile(r"\\(?:ref|eqref|autoref|pageref|cref|Cref)\s*\{([^}]+)\}")
CITE = re.compile(r"\\(?:cite|citep|citet|citeauthor|citeyear|parencite|textcite|nocite)"
                  r"\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}")
CAPTION = re.compile(r"\\caption\s*[\[{]")
PACKAGE = re.compile(r"\\usepackage\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}")


def strip_comments(text: str) -> tuple[str, list[int]]:
    """Blank out comments, keeping character offsets so line numbers stay right."""
    out = []
    for line in text.splitlines(keepends=True):
        index = 0
        cut = len(line)
        while index < len(line):
            char = line[index]
            if char == "\\":
                index += 2
                continue
            if char == "%":
                cut = index
                break
            index += 1
        out.append(line[:cut] + ("\n" if line.endswith("\n") else ""))
    return "".join(out), []


def verbatim_spans(text: str) -> list[tuple[int, int]]:
    spans = []
    for match in re.finditer(r"\\begin\s*\{([^}]+)\}", text):
        if match.group(1) not in VERBATIM_ENVS:
            continue
        end = re.search(rf"\\end\s*\{{{re.escape(match.group(1))}\}}", text[match.end():])
        stop = match.end() + end.end() if end else len(text)
        spans.append((match.start(), stop))
    return spans


def _in_spans(position: int, spans: list[tuple[int, int]]) -> bool:
    return any(start <= position < stop for start, stop in spans)


def _line_of(text: str, position: int) -> int:
    return text.count("\n", 0, position) + 1


def _env_at(text: str, position: int) -> str | None:
    """Innermost open environment at a position (for math/table context)."""
    stack: list[str] = []
    for match in re.finditer(r"\\(begin|end)\s*\{([^}]+)\}", text[:position]):
        if match.group(1) == "begin":
            stack.append(match.group(2))
        elif stack and stack[-1] == match.group(2):
            stack.pop()
    return stack[-1] if stack else None


def scan(source_name: str, raw_text: str, bib_keys: set[str],
         is_main: bool = True) -> list[dict]:
    text, _ = strip_comments(raw_text)
    spans = verbatim_spans(raw_text)
    diagnostics: list[dict] = []

    def add(kind: str, position: int, message: str, root: str, severity: str = "error") -> None:
        diagnostics.append({
            "file": source_name,
            "line": _line_of(text, position),
            "kind": kind,
            "severity": severity,
            "message": message,
            "root_cause": root,
        })

    # ---- braces ---------------------------------------------------------
    depth = 0
    index = 0
    while index < len(text):
        char = text[index]
        if char == "\\":
            index += 2
            continue
        if _in_spans(index, spans):
            index += 1
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth < 0:
                add("unbalanced_braces", index, "多余的右花括号 }",
                    "花括号提前闭合：上一个命令或环境参数少了一个 {")
                depth = 0
        index += 1
    if depth > 0:
        add("unbalanced_braces", len(text), f"文件结束时仍有 {depth} 个未闭合的 {{",
            "某个命令或环境的参数没有闭合，TeX 会把后续内容都读成参数")

    # ---- environments ---------------------------------------------------
    stack: list[tuple[str, int]] = []
    for match in re.finditer(r"\\(begin|end)\s*\{([^}]+)\}", text):
        if _in_spans(match.start(), spans) and match.group(2) not in VERBATIM_ENVS:
            continue
        name = match.group(2)
        if match.group(1) == "begin":
            stack.append((name, match.start()))
        else:
            if not stack:
                add("environment_mismatch", match.start(),
                    f"\\end{{{name}}} 没有对应的 \\begin", "环境被重复关闭或前面漏了 \\begin")
                continue
            if stack[-1][0] == name:
                stack.pop()
            else:
                open_name, open_pos = stack[-1]
                if any(entry[0] == name for entry in stack):
                    add("environment_mismatch", match.start(),
                        f"\\end{{{name}}} 与最近的 \\begin{{{open_name}}} 不匹配",
                        f"{name} 没有按嵌套顺序关闭，TeX 会一直读到文件结束寻找匹配")
                else:
                    stack.pop()
                    add("environment_mismatch", match.start(),
                        f"\\end{{{name}}} 没有对应的 \\begin",
                        "环境名拼写错误或该环境从未打开")
    for name, position in stack:
        if name == "document":
            # Already reported as missing_end_document; two findings for one cause
            # makes the report look worse than the project is.
            continue
        add("unclosed_environment", position, f"\\begin{{{name}}} 未关闭",
            f"缺少 \\end{{{name}}}；常见原因是手工删除时漏掉了结束标签")

    # ---- math delimiters ------------------------------------------------
    for match in re.finditer(r"(?<!\\)\$", text):
        if _in_spans(match.start(), spans):
            continue
        if re.match(r"\$\$", text[match.start():]):
            continue
        paragraph_start = text.rfind("\n\n", 0, match.start())
        paragraph_end = text.find("\n\n", match.start())
        paragraph = text[paragraph_start + 2: paragraph_end if paragraph_end > 0 else len(text)]
        if len(re.findall(r"(?<!\\)\$", paragraph)) % 2 == 1:
            add("math_mode_unbalanced", match.start(), "段落内 $ 数量为奇数，行内公式未闭合",
                "漏了一个 $，其后所有文字都会被排成数学模式")
            break

    # ---- left/right -----------------------------------------------------
    lefts = len(re.findall(r"\\left\b", text))
    rights = len(re.findall(r"\\right\b", text))
    if lefts != rights:
        add("left_right_unbalanced", 0, f"\\left 出现 {lefts} 次，\\right 出现 {rights} 次",
            "\\left 与 \\right 必须成对，否则公式无法排版")

    # ---- labels and references -----------------------------------------
    labels: dict[str, int] = {}
    for match in LABEL.finditer(text):
        name = match.group(1)
        if name in labels:
            add("duplicate_label", match.start(), f"标签 {name} 重复定义",
                "同一标签多次定义，引用会指向最后一次")
        labels[name] = match.start()

    for match in REF.finditer(text):
        for name in match.group(1).split(","):
            name = name.strip()
            if name and name not in labels:
                add("undefined_reference", match.start(), f"\\ref{{{name}}} 没有对应的 \\label",
                    "引用目标不存在或标签拼写不一致，编译后显示为 ??", "error")

    # label placed before its caption: a classic source of "??" in floats
    for match in re.finditer(r"\\begin\s*\{(figure\*?|table\*?)\}", text):
        env = match.group(1)
        end = re.search(rf"\\end\s*\{{{env}\}}", text[match.end():])
        block = text[match.end(): match.end() + (end.end() if end else 0)]
        label_pos = block.find("\\label")
        caption_pos = block.find("\\caption")
        if label_pos >= 0 and caption_pos >= 0 and label_pos < caption_pos:
            add("label_before_caption", match.end() + label_pos,
                f"{env} 环境中的 \\label 出现在 \\caption 之前",
                "\\label 取的是最近一次编号，放在 caption 之前会指向上一节或错误编号")

    # ---- citations ------------------------------------------------------
    cited: set[str] = set()
    for match in CITE.finditer(text):
        for key in match.group(1).split(","):
            key = key.strip()
            if not key or key == "*":
                continue
            cited.add(key)
            if bib_keys and key not in bib_keys:
                add("undefined_citation", match.start(), f"\\cite{{{key}}} 在 .bib 中不存在",
                    "文献键拼写错误或该条目未导出，编译后显示为 [?]")

    # ---- unescaped specials --------------------------------------------
    for match in re.finditer(r"(?<!\\)([%&#_^])", text):
        position = match.start()
        if _in_spans(position, spans):
            continue
        char = match.group(1)
        env = _env_at(text, position)
        if char == "&" and env in TABLE_ENVS:
            continue
        if char in {"_", "^"} and (env in MATH_ENVS or _in_dollar_math(text, position)):
            continue
        if char in {"#", "_", "^"}:
            add("unescaped_special", position, f"未转义的 {char}",
                f"{char} 是 TeX 的命令字符，正文中必须写成 \\{char}，否则报 Missing $ inserted 等错误")

    # ---- document structure --------------------------------------------
    # Document-structure and template checks describe a *main* file; a fragment
    # pulled in with \input has no preamble of its own and must not be judged.
    if is_main and "\\begin{document}" not in text:
        add("missing_begin_document", 0, "缺少 \\begin{document}", "主文件缺少正文起点")
    if is_main and "\\end{document}" not in text:
        add("missing_end_document", len(text), "缺少 \\end{document}",
            "正文没有正常结束；追加内容或缺少收尾都会这样", "error")
    begin_pos = text.find("\\begin{document}")
    for match in PACKAGE.finditer(text):
        if begin_pos >= 0 and match.start() > begin_pos:
            add("usepackage_after_document", match.start(),
                "\\usepackage 出现在 \\begin{document} 之后",
                "宏包必须在导言区加载，放在正文中会报 Can only be used in preamble")

    # ---- package hygiene (warnings) -------------------------------------
    seen: dict[str, int] = {}
    for match in PACKAGE.finditer(text):
        for name in match.group(1).split(","):
            name = name.strip()
            if not name:
                continue
            if name in seen:
                add("duplicate_package", match.start(), f"宏包 {name} 被重复加载",
                    "重复加载通常无害但会掩盖真正的冲突；Options clash 时常来自这里", "warning")
            seen[name] = match.start()

    # ---- template required fields ---------------------------------------
    for field, label in (("\\title", "标题"), ("\\author", "作者")):
        if is_main and field not in text:
            add("missing_template_field", 0, f"缺少 {field}{{{label}}}",
                "模板必填项缺失，部分期刊模板会在编译时直接报错", "warning")

    scan.last_cited = cited
    return sorted(diagnostics, key=lambda d: (d["file"], d["line"], d["kind"]))


def _in_dollar_math(text: str, position: int) -> bool:
    prefix = text[:position]
    return len(re.findall(r"(?<!\\)\$", prefix)) % 2 == 1


def scan_project(sources: dict[str, str], bib_keys: set[str],
                main: str | None = None) -> list[dict]:
    """Scan every source; structure checks apply only to the main file."""
    out: list[dict] = []
    cited: set[str] = set()
    for name, content in sorted(sources.items()):
        out.extend(scan(name, content, bib_keys, is_main=(main in (None, name))))
        cited |= getattr(scan, "last_cited", set())
    # Coverage is a property of the project, not of a file: report it once.
    for key in sorted(bib_keys - cited):
        out.append({
            "file": "(bibliography)", "line": 0, "kind": "uncited_bib_entry",
            "severity": "warning", "message": f".bib 条目 {key} 未被引用",
            "root_cause": "未引用的条目在部分样式中仍会进入参考文献表，或被审稿人视为冗余",
        })
    return out
