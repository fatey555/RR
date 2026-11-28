"""Deterministic polish rules, each of which must leave the claim profile intact.

The engine is the interesting part. For every candidate edit it computes the claim
profile (hedge strength, negation, causal vs correlational, quantifiers) before and
after; if the edit would change any of them, the edit is **rejected and recorded**
rather than applied. That is how "minimal edit" stops being an intention: a rule
that would quietly turn "may improve" into "improves" cannot get through.

Rules only touch wording that carries no claim: spacing, punctuation, doubled
words, articles, wordy phrases, and verb-noun collocations. Anything semantic —
softening an overclaim, removing a hedge — is emitted as an advisory for the
author, never applied.
"""
from __future__ import annotations

import re

WORDY = [
    (r"\bin order to\b", "to", "冗余：in order to → to"),
    (r"\bdue to the fact that\b", "because", "冗余：due to the fact that → because"),
    (r"\bin spite of the fact that\b", "although", "冗余：in spite of the fact that → although"),
    (r"\ba large number of\b", "many", "冗余：a large number of → many"),
    (r"\ba small number of\b", "a few", "冗余：a small number of → a few"),
    (r"\bin the event that\b", "if", "冗余：in the event that → if"),
    (r"\bat this point in time\b", "now", "冗余：at this point in time → now"),
    (r"\bit should be noted that\b", "note that", "冗余：it should be noted that → note that"),
    (r"\bthe majority of\b", "most", "冗余：the majority of → most"),
    (r"\bin close proximity to\b", "near", "冗余：in close proximity to → near"),
    (r"\bhas the ability to\b", "can", "冗余：has the ability to → can"),
    (r"\bmake use of\b", "use", "冗余：make use of → use"),
    (r"\bwith regard to\b", "regarding", "冗余：with regard to → regarding"),
    (r"\bprior to\b", "before", "冗余：prior to → before"),
    (r"\bsubsequent to\b", "after", "冗余：subsequent to → after"),
    (r"\butiliz(e|es|ed|ing)\b", {"e": "use", "es": "uses", "ed": "used", "ing": "using"},
     "用词：utilize → use"),
]

COLLOCATION = [
    # Subject-aware first: "The ablation do an experiment" also breaks agreement,
    # and repairing only the verb-noun pair would leave "The ablation conduct …".
    (r"\b(The|A|An)\s+([A-Za-z][A-Za-z\-]+)\s+do(?:es)?\s+an?\s+experiment\b",
     lambda m: f"{m.group(1)} {m.group(2)} conducts an experiment",
     "搭配与主谓一致：<单数主语> do an experiment → <单数主语> conducts an experiment"),
    (r"\bdo(es)? an? experiment\b", lambda m: f"conduct{'s' if m.group(1) else ''} an experiment",
     "搭配：do an experiment → conduct an experiment"),
    (r"\bmake a conclusion\b", lambda m: "draw a conclusion", "搭配：make a conclusion → draw a conclusion"),
    (r"\bperform a research\b", lambda m: "conduct research", "搭配：perform a research → conduct research"),
    (r"\bconduct an analysis\b", lambda m: "perform an analysis", "搭配：conduct an analysis → perform an analysis"),
    (r"\bpay attention on\b", lambda m: "pay attention to", "搭配：attention on → attention to"),
    (r"\bdepend of\b", lambda m: "depend on", "搭配：depend of → depend on"),
    (r"\bconsists in\b", lambda m: "consists of", "搭配：consists in → consists of"),
    # Wordy-phrase removal can leave "use an experiment", which is a new
    # collocation error. Repair it in the same pass rather than ship it.
    (r"\buse(s|d)?\s+an?\s+experiment\b",
     lambda m: f"conduct{m.group(1) or ''} an experiment",
     "搭配：use an experiment → conduct an experiment"),
]

VOWEL_EXCEPTIONS = ("uni", "use", "usu", "eu", "one", "once", "u")


def _a_an(text: str) -> tuple[str, str | None]:
    """Fix 'a' before a vowel sound and 'an' before a consonant sound."""
    before = text

    def maybe_an(match: re.Match) -> str:
        word = match.group(2)
        lower = word.lower()
        if lower.startswith(VOWEL_EXCEPTIONS):
            return match.group(0)
        return f"{match.group(1) or ''}an {word}"

    text = re.sub(r"\b(\w+\s)?a\s+([A-Za-z][A-Za-z\-]*)", maybe_an, text)
    text = re.sub(r"\b(\w+\s)?an\s+([bcdfgjklmnpqrstvwxyzBCDFGJKLMNPQRSTVWXYZ][A-Za-z\-]*)",
                  lambda m: f"{m.group(1) or ''}a {m.group(2)}", text)
    return text, (before if text != before else None)


def _double_word(text: str) -> tuple[str, str | None]:
    before = text
    text = re.sub(r"\b(\w+)\s+\1\b", r"\1", text, flags=re.IGNORECASE)
    return text, (before if text != before else None)


def _spacing(text: str) -> tuple[str, str | None]:
    before = text
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)
    text = re.sub(r"\(\s+", "(", text)
    text = re.sub(r"\s+\)", ")", text)
    text = re.sub(r"\s*—\s*", " — ", text)
    return text, (before if text != before else None)


def _latin(text: str) -> tuple[str, str | None]:
    before = text
    text = re.sub(r"\b(e\.g\.|i\.e\.|cf\.)(?=[A-Za-z])", r"\1 ", text)
    return text, (before if text != before else None)


def _sentence_case(text: str) -> tuple[str, str | None]:
    """Capitalise the first letter. A rule that deletes a leading phrase ("In order to"
    → "to") would otherwise leave the sentence starting in lower case."""
    before = text
    stripped = text.lstrip()
    if stripped and stripped[0].islower():
        offset = len(text) - len(stripped)
        text = text[:offset] + stripped[0].upper() + stripped[1:]
    return text, (before if text != before else None)


SENTENCE_CASE = {"id": "R-SENTENCE-CASE", "type": "format", "apply": _sentence_case,
                 "reason": "句首字母大写（前置短语删除后可能被留在小写）"}

RULES = [
    {"id": "R-SPACING", "type": "format", "apply": _spacing,
     "reason": "空白与标点间距规范化"},
    {"id": "R-DOUBLE-WORD", "type": "grammar", "apply": _double_word,
     "reason": "重复词（the the）"},
    {"id": "R-A-AN", "type": "grammar", "apply": _a_an,
     "reason": "冠词 a/an 与后接词的音素不一致"},
    {"id": "R-LATIN", "type": "format", "apply": _latin,
     "reason": "e.g./i.e. 后缺空格"},
]

# Semantic advisories: reported, never applied, because applying them changes the claim.
ADVISORY = [
    (re.compile(r"(?i)\bproves?\b|\bdemonstrates?\s+conclusively\b"),
     "overclaiming",
     "使用 proves / conclusively demonstrates 属于绝对断言，通常需要更强证据；"
     "是否改为 indicates/suggests 由作者决定，本 Skill 不自行削弱结论"),
    (re.compile(r"(?i)\bclearly\b|\bobviously\b|\bof course\b"),
     "assertive_filler",
     "clearly/obviously 属断言性填充词，删去会改变论证语气，交由作者判断"),
    (re.compile(r"(?i)\bvery\s+\w+|\bextremely\s+\w+"),
     "informal_intensifier",
     "very/extremely 属口语化强调，学术文体通常回避；替换会改变强调程度，需作者确认"),
    (re.compile(r"(?i)\bwe\s+believe\b|\bwe\s+feel\b"),
     "informal_stance",
     "we believe/feel 属主观表述，学术文体多用 we argue/we suggest；直接替换会改变立场强度"),
]


def wordy_rules() -> list[dict]:
    rules = []
    for pattern, replacement, reason in WORDY:
        def make(pattern=pattern, replacement=replacement, reason=reason):
            def apply(text: str):
                before = text
                if isinstance(replacement, dict):
                    text = re.sub(pattern, lambda m: replacement.get(m.group(1), m.group(0)),
                                  text, flags=re.IGNORECASE)
                else:
                    text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
                return text, (before if text != before else None)
            return apply
        rules.append({"id": f"R-WORDY-{re.sub(r'[^A-Za-z]+', '-', pattern)[:24]}",
                      "type": "concision", "apply": make(), "reason": reason})
    return rules


def collocation_rules() -> list[dict]:
    rules = []
    for pattern, replacement, reason in COLLOCATION:
        def make(pattern=pattern, replacement=replacement, reason=reason):
            def apply(text: str):
                before = text
                text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
                return text, (before if text != before else None)
            return apply
        rules.append({"id": f"R-COLLOC-{re.sub(r'[^A-Za-z]+', '-', pattern)[:24]}",
                      "type": "collocation", "apply": make(), "reason": reason})
    return rules


# Sentence casing runs last: earlier rules may remove a leading phrase.
ALL_RULES = RULES + wordy_rules() + collocation_rules() + [SENTENCE_CASE]


def advisories(text: str) -> list[dict]:
    out = []
    for pattern, kind, reason in ADVISORY:
        for match in pattern.finditer(text):
            out.append({"kind": kind, "span": match.group(0), "reason": reason})
    return out
