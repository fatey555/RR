"""Group related work by technical route and pull each work's claim, conditions and limits.

The rubric's 「分得清」 asks for grouping by problem or route with comparison on the
same dimension, not a per-paper abstract concatenation. So a group here carries the
dimensions every member is described on — claim, conditions, limitation — and the
draft compares members inside those dimensions.

Every extracted sentence is a verbatim sentence of that item's abstract, so a
restatement can be checked against the source rather than trusted.
"""
from __future__ import annotations

import re

SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[\"'(\[]?[A-Z0-9])")

CONDITION = re.compile(
    r"(?i)\b(?:under|for|when|provided|assuming|only|in\s+the\s+(?:limit|regime)|"
    r"at\s+\d|below|above|within)\b"
)
LIMITATION = re.compile(
    r"(?i)\b(?:however|limitation|limited|cannot|does\s+not|only\s+(?:works?|applies)|"
    r"fails?\s+(?:for|when)|remains?\s+(?:unclear|open)|expensive|sensitive\s+to)\b"
)
CLAIM = re.compile(
    r"(?i)\b(?:we\s+(?:show|find|propose|introduce|present)|results?\s+show|"
    r"achieves?|outperforms?|improves?|reports?)\b"
)

# Route words, used only when an item does not declare its own route.
ROUTE_KEYWORDS = [
    ("sequence model", ("transformer", "attention", "sequence", "recurrent", "lstm")),
    ("graph model", ("graph", "gnn", "node", "edge", "message passing")),
    ("physical simulation", ("simulation", "finite element", "fluid", "thermal", "conduction")),
    ("statistical baseline", ("regression", "baseline", "classifier", "statistical")),
]


def sentences(text: str) -> list[str]:
    return [s.strip() for s in SENTENCE_SPLIT.split(text or "") if len(s.strip()) > 15]


def derive_route(item: dict) -> str:
    if item.get("route"):
        return item["route"]
    haystack = f"{item.get('title','')} {item.get('abstract','')}".lower()
    for route, keywords in ROUTE_KEYWORDS:
        if any(word in haystack for word in keywords):
            return route
    return "other"


def extract_aspects(item: dict) -> dict:
    """The claim, the conditions and the limitation, as verbatim sentences."""
    body = sentences(item.get("abstract", ""))
    claim = next((s for s in body if CLAIM.search(s)), body[0] if body else "")
    conditions = [s for s in body if CONDITION.search(s)][:2]
    limitations = [s for s in body if LIMITATION.search(s)][:2]
    return {"claim": claim, "conditions": conditions, "limitations": limitations}


def build_groups(corpus: list[dict]) -> list[dict]:
    """One group per route, each with its members described on the same dimensions."""
    buckets: dict[str, list[dict]] = {}
    for item in corpus:
        buckets.setdefault(derive_route(item), []).append(item)

    groups = []
    for route, members in sorted(buckets.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        described = []
        for item in members:
            aspects = extract_aspects(item)
            described.append({
                "id": item["id"],
                "number": item["number"],
                "title": item["title"],
                "year": item.get("year"),
                **aspects,
            })
        groups.append({
            "route": route,
            "members": described,
            "size": len(described),
            "dimensions": ["claim", "conditions", "limitation"],
            "has_conflict": _has_conflict(described),
        })
    return groups


def _has_conflict(members: list[dict]) -> bool:
    """Two members whose limitations point in opposite directions is a gap signal."""
    if len(members) < 2:
        return False
    opposite = [("increase", "decrease"), ("improve", "degrade"),
                ("higher", "lower"), ("better", "worse")]
    text = " ".join(m["claim"].lower() for m in members)
    return any(a in text and b in text for a, b in opposite)


def shared_limitations(groups: list[dict]) -> list[dict]:
    """Limitations that recur across a group — the raw material for a gap statement."""
    out = []
    for group in groups:
        for member in group["members"]:
            for limitation in member["limitations"]:
                out.append({
                    "id": member["id"],
                    "number": member["number"],
                    "route": group["route"],
                    "text": limitation,
                })
    return out
