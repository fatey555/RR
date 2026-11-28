"""Split paper sentences into atomic, independently checkable assertions.

The rubric's first question is granularity: a conclusion should become several
assertions each of which can be true or false on its own, not the whole paragraph
in one field. So every assertion here has exactly one subject, one predicate from a
closed vocabulary, and one object, plus whatever conditions the source sentence
attached to it.

Splitting is deliberately conservative. A sentence is only split where the syntax
gives an independent clause; a compound phrase stays one assertion and is reported
with its conjunct count so the checker can flag it rather than silently accept it.
"""
from __future__ import annotations

import re

# ------------------------------------------------------------------ vocabulary
# Free wording is mapped onto this closed set; anything unmatched stays "unmapped"
# rather than being forced into a relation the author did not write.
RELATIONS = [
    ("increases_with", "随…增加", "正向", re.compile(
        r"(?i)\b(?:increas\w*|ris(e|es|ing)|grow(s|ing|th)?|higher|rise)\b")),
    ("decreases_with", "随…减少", "反向", re.compile(
        r"(?i)\b(?:decreas\w*|fall(s|ing)?|drop(s|ped)?|reduc\w*|lower|declin\w*)\b")),
    ("outperforms", "优于", "正向", re.compile(
        r"(?i)\b(?:outperform\w*|better\s+than|surpass\w*|improv\w*\s+on)\b")),
    ("consistent_with", "与…一致", "对称", re.compile(
        r"(?i)\b(?:consistent\s+with|agrees?\s+with|in\s+line\s+with|matches)\b")),
    ("contradicts", "与…矛盾", "对称", re.compile(
        r"(?i)\b(?:contradict\w*|conflicts?\s+with|inconsistent\s+with|disagrees?\s+with)\b")),
    ("is_defined_as", "定义为", "正向", re.compile(
        r"(?i)\b(?:is|are)\s+(?:defined\s+as|the\s+ratio|a\s+measure)\b|\brefers?\s+to\b")),
    ("measured_at", "测量条件", "正向", re.compile(
        r"(?i)\b(?:measured|recorded|obtained|collected)\s+(?:at|under|with)\b")),
    ("applies_to", "适用于", "正向", re.compile(
        r"(?i)\b(?:holds?\s+(?:for|when|provided)|applies?\s+to|is\s+valid\s+(?:for|when))\b")),
    ("does_not_apply_to", "不适用于", "否定", re.compile(
        r"(?i)\b(?:does\s+not\s+(?:apply|hold)|cannot\s+be\s+(?:applied|used)|"
        r"fails?\s+(?:for|when)|not\s+valid\s+(?:for|when))\b")),
    ("reports_value", "报告数值", "正向", re.compile(
        r"(?i)\b(?:report\w*|find|found|observ\w*|achiev\w*|yield\w*)\b")),
    ("affects", "影响/决定", "正向", re.compile(
        r"(?i)\b(?:control\w*|determin\w*|govern\w*|sets?|set\b|influence\w*|affect\w*)\b")),
    ("has_property", "具有该属性", "正向", re.compile(
        r"(?i)\b(?:show\w*|exhibit\w*|display\w*|present\w*)\b")),
    ("split_into", "划分为", "正向", re.compile(
        r"(?i)\b(?:split\s+into|divided\s+into|consists?\s+of|composed\s+of)\b")),
    ("collected", "采集/构建", "正向", re.compile(
        r"(?i)\b(?:we\s+(?:collected|gathered|compiled)|samples?\s+were\s+collected)\b")),
]
RELATION_IDS = {rel[0] for rel in RELATIONS}

# Splitters: only where the syntax starts an independent clause.
CLAUSE_SPLIT = re.compile(
    r"(?<=[.;])\s+(?=[A-Z])"          # sentence end handled upstream; here ';'
    r"|\s+(?:whereas|while|but|although|however)\s+"
    r"|\s+and\s+(?=(?:the|this|these|those|it|they|we|our|its)\b)",  # "… and the median is reported"
    re.IGNORECASE,
)
CONJUNCT = re.compile(
    # Only `and` that starts a new subject counts as joining a second claim.
    # "32 calibration samples and 16 validation samples" is one assertion about a
    # split, not two; "we collected X and the dataset is split into Y" is two.
    r"(?i)\b(?:and|as\s+well\s+as)\s+(?=(?:the|this|these|those|it|they|we|our|its|their)\b"
    r"|[A-Z][a-z]+\s+(?:is|are|was|were|has|have|had|can|may|does|do|shows?|uses?|reports?|"
    r"finds?|holds?|falls?|rises?)\b)"
)
CONDITION = re.compile(
    r"(?i)\b(?:provided\s+that|assuming|under\s+[^,;.]{2,50}|at\s+\d[^,;.]{0,30}|"
    r"for\s+(?:small|large|low|high|thin|thick)\s+\w+|in\s+the\s+(?:limit|regime)\s+of\s+[^,;.]{2,40}|"
    r"below\s+\d[^,;.]{0,20}|above\s+\d[^,;.]{0,20}|only\s+(?:when|for|if)\b)",
)
QUANTITY = re.compile(
    r"(?<![\w.])(-?\d{1,6}(?:\.\d+)?)\s*(%|K|nm|µm|μm|mm|cm|km|kg|mg|g|s|ms|h|Hz|kHz|MHz|GHz|"
    r"eV|keV|MeV|GeV|T|mT|A|V|W|Pa|kPa|MPa|bar|mol|mM|µM|μM|nM|°C|dB|kJ|J|min|d|yr|GB|MB)\b"
)
NEGATION = re.compile(
    r"(?i)\b(?:not|no|never|neither|nor|cannot|can't|doesn't|didn't|isn't|aren't|"
    r"without|fails?\s+to|lack\w*)\b"
)
SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[\"'(\[]?[A-Z0-9])")
# A candidate subject: a noun phrase before the predicate verb.
SUBJECT_RE = re.compile(
    r"^\s*(?:(?:The|This|These|Those|A|An|Our|Its|Their|We)\s+)?"
    r"([A-Za-z][A-Za-z0-9\-]*(?:\s+(?:of|the|and|in|on|for|with)?\s*[A-Za-z][A-Za-z0-9\-]*){0,6})"
)


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in SENTENCE_SPLIT.split(text) if len(s.strip()) > 20]


def split_clauses(sentence: str) -> list[str]:
    parts = [p.strip() for p in CLAUSE_SPLIT.split(sentence) if p and p.strip()]
    return [p for p in parts if len(p.split()) >= 4] or [sentence.strip()]


def map_relation(text: str) -> tuple[str, str, str]:
    """Return (relation_id, label, direction); 'unmapped' when nothing matches."""
    for relation_id, label, direction, pattern in RELATIONS:
        if pattern.search(text):
            return relation_id, label, direction
    return "unmapped", "未映射", "未知"


def extract_object(text: str, relation_match_end: int = 0) -> str:
    """The phrase after the predicate is the object; take the rest of the clause."""
    tail = text[relation_match_end:] if relation_match_end else text
    tail = re.sub(r"^\s*(?:to|with|for|by|at|in|on|of|the|a|an)\s+", "", tail.strip(),
                  flags=re.IGNORECASE)
    tail = tail.strip(" .,;:")
    return tail[:120]


def extract_subject(text: str) -> str:
    match = SUBJECT_RE.match(text)
    candidate = (match.group(1) if match else text[:60]).strip(" .,;:")
    return candidate[:80]


def atomic_claims(sentence: str) -> list[dict]:
    """Break one sentence into claim candidates with subject/predicate/object."""
    claims = []
    for clause in split_clauses(sentence):
        relation_id, label, direction = map_relation(clause)
        relation_match = None
        for rid, _lbl, _dir, pattern in RELATIONS:
            if rid == relation_id:
                relation_match = pattern.search(clause)
                break
        subject = extract_subject(clause)
        obj = extract_object(clause, relation_match.end() if relation_match else 0)
        conditions = [m.group(0).strip() for m in CONDITION.finditer(clause)][:3]
        quantities = [{"value": m.group(1), "unit": m.group(2)} for m in QUANTITY.finditer(clause)]
        claims.append({
            "text": clause.strip(),
            "subject": subject,
            "predicate": relation_id,
            "predicate_label": label,
            "direction": direction,
            "object": obj,
            "conditions": conditions,
            "quantities": quantities,
            "negated": bool(NEGATION.search(clause)),
            "conjuncts": len(CONJUNCT.findall(clause)),
            "polarity": "negative" if NEGATION.search(clause) else "positive",
        })
    return claims


def is_atomic(claim: dict) -> bool:
    """One predicate, one object, no coordination joining a second claim."""
    return claim["predicate"] != "unmapped" and claim["conjuncts"] == 0 and bool(claim["object"])
