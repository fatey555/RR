"""Formula extraction that keeps sub/superscript structure and Greek letters.

A full TeX reconstruction is out of scope and would be dishonest to claim; what
is produced here is structure-preserving markup: every script run is recorded as
``_{...}`` or ``^{...}`` with its original glyphs, Greek and operator symbols are
mapped to their LaTeX names, and each display formula carries its equation
number and a page/bbox locator so it can be checked against the page.
"""
from __future__ import annotations

import re
from collections import Counter

from .layout import Line

SYMBOL_MAP = {
    "α": r"\alpha", "β": r"\beta", "γ": r"\gamma", "δ": r"\delta", "ε": r"\epsilon",
    "ϵ": r"\epsilon", "ζ": r"\zeta", "η": r"\eta", "θ": r"\theta", "ϑ": r"\vartheta",
    "ι": r"\iota", "κ": r"\kappa", "λ": r"\lambda", "μ": r"\mu", "µ": r"\mu",
    "ν": r"\nu", "ξ": r"\xi", "π": r"\pi", "ϖ": r"\varpi", "ρ": r"\rho",
    "ϱ": r"\varrho", "σ": r"\sigma", "ς": r"\varsigma", "τ": r"\tau",
    "υ": r"\upsilon", "φ": r"\phi", "ϕ": r"\phi", "χ": r"\chi", "ψ": r"\psi",
    "ω": r"\omega", "Γ": r"\Gamma", "Δ": r"\Delta", "Θ": r"\Theta", "Λ": r"\Lambda",
    "Ξ": r"\Xi", "Π": r"\Pi", "Σ": r"\Sigma", "Φ": r"\Phi", "Ψ": r"\Psi",
    "Ω": r"\Omega", "∑": r"\sum", "∏": r"\prod", "∫": r"\int", "∂": r"\partial",
    "∇": r"\nabla", "√": r"\sqrt", "∞": r"\infty", "≤": r"\leq", "≥": r"\geq",
    "≠": r"\neq", "≈": r"\approx", "≡": r"\equiv", "±": r"\pm", "∓": r"\mp",
    "×": r"\times", "÷": r"\div", "·": r"\cdot", "∈": r"\in", "∉": r"\notin",
    "⊂": r"\subset", "⊃": r"\supset", "∪": r"\cup", "∩": r"\cap",
    "∀": r"\forall", "∃": r"\exists", "→": r"\rightarrow", "←": r"\leftarrow",
    "↔": r"\leftrightarrow", "⇒": r"\Rightarrow", "⇐": r"\Leftarrow",
    "⋯": r"\cdots", "…": r"\ldots", "∥": r"\|", "∗": r"*",
}
EQ_NUMBER_RE = re.compile(r"[(（]\s*(\d{1,3}(?:\.\d{1,3})?)\s*[)）]\s*$")
WORD_RE = re.compile(r"[A-Za-z]{4,}")


def _latexify(text: str) -> str:
    return "".join(SYMBOL_MAP.get(ch, ch) for ch in text)


def line_markup(line: Line) -> str:
    """Render a line as text, wrapping scripted runs and mapping symbols."""
    if not line.spans:
        return ""
    weights: Counter[float] = Counter()
    for span in line.spans:
        weights[round(span.size, 1)] += len(span.text)
    ref_size, _ = weights.most_common(1)[0]
    ref_baseline = max((s.y1 for s in line.spans if round(s.size, 1) == ref_size), default=line.y1)

    parts: list[str] = []
    prev = None
    for span in line.spans:
        body = _latexify(span.text)
        raised = ref_baseline - span.y1
        small = span.size < ref_size * 0.92
        marker = ""
        if small and raised > 1.2:
            marker = "sup"
        elif small and raised < -1.2:
            marker = "sub"

        if prev is not None:
            gap = span.x0 - prev.x1
            if gap > 0.22 * max(prev.size, span.size) and parts and not parts[-1].endswith((" ", "}")):
                parts.append(" ")

        if marker == "sup":
            parts.append("^{" + body.strip() + "}")
        elif marker == "sub":
            parts.append("_{" + body.strip() + "}")
        else:
            parts.append(body)
        prev = span

    text = "".join(parts)
    text = text.replace("\u00ad", "")
    return re.sub(r"[ \t]{2,}", " ", text).strip()


def _is_display(line: Line, base_size: float) -> bool:
    if line.kind in {"caption", "heading", "headerfooter", "footnote", "table"}:
        return False
    if not line.spans:
        return False
    if line.size < base_size * 0.9:
        return False
    words = WORD_RE.findall(line.text)
    if len(words) >= 5:                      # a sentence with a symbol in it
        return False
    if line.math_ratio > 0.30:
        return True
    if not words and line.math_ratio > 0.10:
        return True
    # An equation set in an ordinary italic face carries no math font, so its
    # only signal is relational structure: an equals sign, short, no prose.
    text = line.text.strip()
    if "=" in text and len(words) <= 6 and not text.endswith("."):
        return True
    return False


def find_display_formulas(pages_lines: dict[int, list[Line]], base_size: float) -> list[dict]:
    """Group vertically adjacent display-math lines into one numbered formula."""
    formulas: list[dict] = []
    by_page: dict[int, list[Line]] = {}
    for pno, lines in pages_lines.items():
        by_page[pno] = [ln for ln in lines if _is_display(ln, base_size)]

    counter = 0
    for pno in sorted(by_page):
        candidates = sorted(by_page[pno], key=lambda ln: ln.y0)
        group: list[Line] = []
        last_bottom = -1e9
        for line in candidates:
            if group and line.y0 - last_bottom > 1.8 * max(line.size, 1.0):
                if group:
                    counter = _emit(formulas, group, counter)
                group = [line]
            else:
                group.append(line)
            last_bottom = max(last_bottom, line.y1) if group else line.y1
        if group:
            counter = _emit(formulas, group, counter)
    return formulas


def _emit(formulas: list[dict], group: list[Line], counter: int) -> int:
    text = " ".join(line_markup(ln) for ln in group)
    match = EQ_NUMBER_RE.search(text)
    number = match.group(1) if match else None
    if match:
        text = text[: match.start()].strip()
    if not text.strip():
        return counter
    math_ratio = max(ln.math_ratio for ln in group)
    counter += 1
    formulas.append({
        "id": f"eq-{counter}",
        "page": group[0].page + 1,
        "bbox": [
            min(ln.x0 for ln in group),
            min(ln.y0 for ln in group),
            max(ln.x1 for ln in group),
            max(ln.y1 for ln in group),
        ],
        "equation_number": number,
        "markup": text,
        "plain": " ".join(ln.text for ln in group),
        "math_ratio": round(math_ratio, 3),
        "line_ids": [id(ln) for ln in group],
    })
    return counter


def inline_math_spans(ordered: list[Line]) -> list[dict]:
    """Inline mathematical runs inside body text, with page/bbox evidence."""
    out: list[dict] = []
    for line in ordered:
        if line.kind != "body" or len(line.spans) < 2:
            continue
        if line.math_ratio < 0.05:
            continue
        runs: list = []
        for span in line.spans:
            if span.is_math:
                runs.append(span)
            elif runs:
                out.append(_span_run(runs, line))
                runs = []
        if runs:
            out.append(_span_run(runs, line))
    return out


def _span_run(runs: list, line: Line) -> dict:
    return {
        "page": line.page + 1,
        "bbox": [
            min(s.x0 for s in runs),
            min(s.y0 for s in runs),
            max(s.x1 for s in runs),
            max(s.y1 for s in runs),
        ],
        "markup": _latexify("".join(s.text for s in runs)).strip(),
        "plain": "".join(s.text for s in runs).strip(),
        "containing_line": line.text[:200],
    }
