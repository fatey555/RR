"""Profile what a sentence claims, so polishing can be checked against it.

The rubric's hardest requirement is that polishing must not secretly strengthen or
weaken a claim. Four things decide that, and all four are cheap to measure:

  * **hedge strength** — a scale from tentative ("may", "suggests") through firm
    ("shows", "indicates") to absolute ("proves", "always");
  * **negation** — how many negations a sentence carries;
  * **causal vs correlational** — "causes/leads to" is not "correlates with";
  * **quantifiers** — "all", "most", "some", "only".

A polish pass is only allowed to change wording, so the profile must come out
identical. The rule engine consults this before accepting an edit, and the
verifier consults it again on the finished text.
"""
from __future__ import annotations

import re

# Ordered strongest first: the level is the maximum marker present.
HEDGE_MARKERS = [
    (3, re.compile(r"(?i)\b(?:prove[sd]?|demonstrat\w*\s+(?:conclusively|clearly)|"
                   r"establishes?|confirms?|undoubtedly|certainly|definitely|"
                   r"unambiguously|always|never|invariably|must)\b")),
    (2, re.compile(r"(?i)\b(?:shows?|shown|indicates?|finds?|found|reports?|observes?|"
                   r"reveals?|demonstrat\w*|confirms?\s+that|we\s+conclude)\b")),
    # Tentative last in the list but checked before the firm level above, so a
    # modal lowers the strength instead of being outranked by its main verb.
    (1, re.compile(r"(?i)\b(?:suggests?|appears?\s+to|seems?\s+to|may|might|could|"
                   r"possibly|perhaps|likely|probably|presumably|we\s+speculate|"
                   r"is\s+consistent\s+with|tends?\s+to)\b")),
]
NEGATION = re.compile(
    r"(?i)\b(?:not|no|never|neither|nor|none|cannot|can't|doesn't|didn't|isn't|aren't|"
    r"wasn't|weren't|without|fail(?:s|ed)?\s+to|lack(?:s|ed)?|absence\s+of)\b"
)
CAUSAL = re.compile(
    r"(?i)\b(?:cause[sd]?|causes|causal|leads?\s+to|led\s+to|results?\s+in|"
    r"because|due\s+to|drives?|induces?|gives?\s+rise\s+to|attributable\s+to)\b"
)
CORRELATIONAL = re.compile(
    r"(?i)\b(?:correlat\w*|associated\s+with|related\s+to|co-?varies?|"
    r"in\s+line\s+with|consistent\s+with)\b"
)
QUANTIFIER = re.compile(
    r"(?i)\b(?:all|every|each|most|many|some|few|several|none|only|both|majority|"
    r"minority|entire)\b"
)
# Equivalent quantifiers map to one value, so "the majority of" -> "most" is a
# wording change rather than a strength change.
QUANT_CANON = {"majority": "most", "entire": "all", "each": "all", "every": "all"}


def hedge_level(text: str) -> int:
    """0 none, 1 tentative, 2 firm, 3 absolute.

    A modal dominates the main verb: "may indicate" is tentative even though
    "indicate" on its own is firm. Ranking by the maximum marker alone would call
    both firm and then miss a polish that deletes the "may".
    """
    if HEDGE_MARKERS[0][1].search(text):
        return 3
    if HEDGE_MARKERS[2][1].search(text):
        return 1
    if HEDGE_MARKERS[1][1].search(text):
        return 2
    return 0


def profile(text: str) -> dict:
    """Everything polish must preserve, as comparable values."""
    return {
        "hedge_level": hedge_level(text),
        "negations": len(NEGATION.findall(text)),
        "causal": bool(CAUSAL.search(text)),
        "correlational": bool(CORRELATIONAL.search(text)),
        "quantifiers": sorted({QUANT_CANON.get(m.group(0).lower(), m.group(0).lower())
                               for m in QUANTIFIER.finditer(text)}),
    }


def compare(before: dict, after: dict) -> list[dict]:
    """Differences that mean the claim changed, not just its wording."""
    problems: list[dict] = []

    if before["hedge_level"] != after["hedge_level"]:
        direction = "加强" if after["hedge_level"] > before["hedge_level"] else "削弱"
        problems.append({
            "kind": "hedge_strength_changed",
            "detail": f"限定强度从 {before['hedge_level']} 变为 {after['hedge_level']}（{direction}了结论）",
        })
    if before["negations"] != after["negations"]:
        problems.append({
            "kind": "negation_changed",
            "detail": f"否定数量从 {before['negations']} 变为 {after['negations']}",
        })
    if before["causal"] != after["causal"]:
        problems.append({
            "kind": "causality_changed",
            "detail": "因果表述被" + ("加上" if after["causal"] else "去掉"),
        })
    if before["correlational"] != after["correlational"]:
        problems.append({
            "kind": "correlation_changed",
            "detail": "相关性表述被" + ("加上" if after["correlational"] else "去掉"),
        })
    if before["quantifiers"] != after["quantifiers"]:
        problems.append({
            "kind": "quantifier_changed",
            "detail": f"量词从 {before['quantifiers']} 变为 {after['quantifiers']}",
        })
    return problems
