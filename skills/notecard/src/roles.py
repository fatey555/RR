"""Assign a rhetorical role to each paragraph, from its section and its wording.

The rubric's first question is whether the notes' skeleton follows the paper's own
sections and argument order rather than a generic template. So the outline is
derived from the paper's headings, and each paragraph inside a section is labelled
with the role it plays in the argument: research question, data, method,
conditions, finding, limitation.

Roles are decided by cue patterns inside the sentence, and every assignment records
which cue fired. A paragraph that matches nothing keeps the role ``other`` instead
of being forced into a field, so a paper with an unusual structure does not get a
plausible-looking but wrong card.
"""
from __future__ import annotations

import re

# Section headings that imply a role for the paragraphs under them.
SECTION_ROLE_HINTS = [
    ("abstract", "summary"),
    ("introduction", "background"),
    ("related work", "background"),
    ("background", "background"),
    ("method", "method"),
    ("methods", "method"),
    ("approach", "method"),
    ("experiment", "finding"),
    ("experiments", "finding"),
    ("evaluation", "finding"),
    ("results", "finding"),
    ("analysis", "finding"),
    ("ablation", "finding"),
    ("discussion", "interpretation"),
    ("conclusion", "conclusion"),
    ("conclusions", "conclusion"),
    ("limitation", "limitation"),
    ("reference", "reference"),
]

# Cue patterns, most specific first. Each entry: (role, id, regex).
ROLE_CUES = [
    ("limitation", "limitation.explicit", re.compile(
        r"(?i)\b(?:limitation|drawback|caveat|remains?\s+(?:un)?resolved|"
        r"does\s+not\s+(?:apply|hold|generalise|generalize)|fails?\s+when|"
        r"only\s+valid\s+(?:for|when)|cannot\s+be\s+(?:applied|used))\b")),
    ("research_question", "question.explicit", re.compile(
        r"(?i)\b(?:we\s+(?:ask|address|study|investigate)|this\s+(?:paper|work|study)\s+"
        r"(?:asks|addresses|investigates|studies)|the\s+question\s+(?:is|we)|"
        r"we\s+aim\s+to|our\s+goal\s+is)\b")),
    ("data", "data.explicit", re.compile(
        r"(?i)\b(?:dataset|corpus|benchmark|we\s+collect|samples?\s+(?:were|are)|"
        r"data\s+(?:set|were|are)|training\s+(?:set|data))\b")),
    ("conditions", "conditions.explicit", re.compile(
        r"(?i)\b(?:under\s+(?:the\s+)?(?:condition|assumption|constraint)|"
        r"provided\s+that|assuming|for\s+(?:small|large|low|high)\s+\w+|"
        r"in\s+the\s+(?:limit|regime)\s+of|subject\s+to)\b")),
    ("method", "method.explicit", re.compile(
        r"(?i)\b(?:we\s+(?:use|used|apply|applied|employ|employed|propose|introduce|"
        r"train|fit)|our\s+(?:method|approach|model|algorithm)|"
        r"(?:is|are|was|were)\s+(?:trained|fitted|optimised|optimized)\s+(?:by|with|using))\b")),
    ("finding", "finding.explicit", re.compile(
        r"(?i)\b(?:we\s+(?:find|show|demonstrate|observe|report)|results?\s+(?:show|indicate|"
        r"suggest)|(?:improv|outperform|achiev|reduc|increas)\w*|"
        r"significan\w+|p\s*[<=]\s*0?\.\d+)\b")),
]

NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")
QUANTITY_RE = re.compile(
    r"(?<![\w.])(-?\d{1,6}(?:\.\d+)?)\s*"
    r"(%|K|nm|µm|μm|mm|cm|km|kg|mg|g|s|ms|h|Hz|kHz|MHz|GHz|eV|keV|MeV|GeV|T|mT|A|V|W|"
    r"Pa|kPa|MPa|bar|mol|mM|µM|μM|nM|°C|dB|kJ|J|min|d|yr|GB|MB)\b"
)


def section_role(heading: str) -> str:
    text = heading.strip().lower().lstrip("0123456789. )(")
    for hint, role in SECTION_ROLE_HINTS:
        if hint in text:
            return role
    return "other"


def classify_paragraph(text: str, heading: str) -> dict:
    """Return {role, cue, roles: [...]} for one paragraph."""
    matches = []
    for role, cue_id, pattern in ROLE_CUES:
        match = pattern.search(text)
        if match:
            matches.append({"role": role, "cue": cue_id, "span": match.group(0)})

    if matches:
        # One paragraph can carry several roles (data *and* its conditions). Keep
        # all of them: the card asks per field, and forcing one role per paragraph
        # loses whichever cue happened to be second.
        ordered: list[str] = []
        for match in matches:
            if match["role"] not in ordered:
                ordered.append(match["role"])
        primary = matches[0]
        return {
            "role": primary["role"],
            "roles": ordered,
            "cue": primary["cue"],
            "matched": primary["span"],
            "candidates": ordered,
        }

    fallback = section_role(heading)
    role = fallback if fallback != "other" else "other"
    return {
        "role": role,
        "roles": [role],
        "cue": f"section:{heading[:40]}" if heading else "none",
        "matched": "",
        "candidates": [],
    }


def extract_quantities(text: str) -> list[dict]:
    """Numbers with units, as (value, unit, span) — the findings a card must keep."""
    out = []
    for match in QUANTITY_RE.finditer(text):
        out.append({"value": match.group(1), "unit": match.group(2), "span": match.group(0)})
    return out


def has_number(text: str) -> bool:
    return bool(NUMBER_RE.search(text))
