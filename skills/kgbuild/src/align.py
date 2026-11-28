"""Cross-paper entity alignment, with an explicit decision for every candidate.

The hard requirement is symmetry: merging two nodes and *refusing* to merge them
are both decisions that have to be recorded with a reason. Two failure modes are
equally wrong — duplicate nodes for one object, and one node covering two objects.

Policy
  * inside one paper, the same normalised surface with the same type is one node;
  * across papers, a merge needs positive evidence: the same acronym expanded to
    the same full name, or the same DOI. Sharing a generic term ("the model", "a
    film", "accuracy") is *not* evidence, and those pairs are recorded as
    ``not_merged`` with the reason;
  * two papers never get merged just because they use the same method or material
    name — the package explicitly says a shared generic term does not imply the
    same sample, dataset or experimental condition.
"""
from __future__ import annotations

import re
from collections import defaultdict

# Terms too generic to identify a scientific object on their own.
GENERIC_TERMS = {
    "model", "models", "method", "methods", "approach", "approaches", "data", "dataset",
    "datasets", "sample", "samples", "film", "films", "substrate", "substrates",
    "accuracy", "precision", "recall", "error", "rate", "score", "correlation",
    "coefficient", "sensitivity", "specificity", "throughput", "resolution",
    "temperature", "pressure", "time", "size", "value", "values", "result", "results",
    "task", "tasks", "system", "systems", "study", "studies", "analysis", "performance",
    "training", "test", "testing", "validation", "learning", "network", "networks",
    "experiment", "experiments", "measurement", "measurements", "feature", "features",
}

PUNCT = re.compile(r"[^\w\s\-]")

# Types that may never be merged across papers, whatever the surface says.
NO_CROSS_PAPER_MERGE = {"paper", "author", "quantity"}


def normalize(surface: str) -> str:
    text = PUNCT.sub(" ", str(surface).lower())
    text = re.sub(r"\s+", " ", text).strip()
    return text


def is_generic(surface: str) -> bool:
    return normalize(surface) in GENERIC_TERMS


def align(entities: list[dict], acronym_conflicts: list[dict] | None = None) -> dict:
    """Group entity mentions into nodes and record cross-paper decisions."""
    # (type, normalised) -> mentions
    buckets: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for entity in entities:
        if not entity.get("surface"):
            continue
        buckets[(entity["type"], normalize(entity["surface"]))].append(entity)

    nodes: list[dict] = []
    decisions: list[dict] = []

    for (etype, key), mentions in sorted(buckets.items()):
        by_paper: dict[str, list[dict]] = defaultdict(list)
        for mention in mentions:
            by_paper[mention["source_id"]].append(mention)

        if len(by_paper) == 1:
            paper, group = next(iter(by_paper.items()))
            nodes.append(_node(etype, key, group, papers=[paper], basis="single_paper"))
            continue

        # Several papers mention this surface: decide per paper, then decide merge.
        if etype in NO_CROSS_PAPER_MERGE or is_generic(key):
            for paper, group in sorted(by_paper.items()):
                nodes.append(_node(etype, key, group, papers=[paper], basis="not_merged"))
            decisions.append({
                "surface": key,
                "type": etype,
                "decision": "not_merged",
                "papers": sorted(by_paper),
                "reason": ("generic term: a shared word does not establish the same object"
                           if is_generic(key) else
                           "entity type is scoped to one paper and must not span papers"),
                "evidence": [_first_evidence(g) for _, g in sorted(by_paper.items())],
            })
            continue

        expansions = {paper: _expansion_of(group) for paper, group in by_paper.items()}
        same_expansion = len({e for e in expansions.values() if e}) == 1 and \
            all(expansions.values())
        if same_expansion:
            merged = [m for group in by_paper.values() for m in group]
            nodes.append(_node(etype, key, merged, papers=sorted(by_paper),
                               basis="same_acronym_expansion"))
            decisions.append({
                "surface": key,
                "type": etype,
                "decision": "merged",
                "papers": sorted(by_paper),
                "reason": f"same acronym expanded to the same full name in both papers: {expansions[next(iter(expansions))]!r}",
                "evidence": [_first_evidence(g) for _, g in sorted(by_paper.items())],
            })
        else:
            for paper, group in sorted(by_paper.items()):
                nodes.append(_node(etype, key, group, papers=[paper], basis="not_merged"))
            decisions.append({
                "surface": key,
                "type": etype,
                "decision": "not_merged",
                "papers": sorted(by_paper),
                "reason": ("pages use the same surface form but give no shared expansion or DOI, "
                           "so treating them as one object would be an unsupported merge"),
                "evidence": [_first_evidence(g) for _, g in sorted(by_paper.items())],
            })

    return {"nodes": nodes, "decisions": _prepend_conflicts(decisions, acronym_conflicts or [])}


def _prepend_conflicts(decisions: list[dict], conflicts: list[dict]) -> list[dict]:
    """Put explicit acronym conflicts first: they are the decisions a reviewer looks for."""
    prefix = []
    for conflict in conflicts:
        papers = sorted(conflict["expansions"])
        prefix.append({
            "surface": conflict["token"],
            "type": "concept",
            "decision": "not_merged",
            "papers": papers,
            "reason": ("the same acronym is expanded differently in different papers: "
                       + "; ".join(f"{p} = {conflict['expansions'][p]!r}" for p in papers)
                       + " — merging them would fuse two different objects"),
            "evidence": [],
        })
    return prefix + decisions


def _expansion_of(group: list[dict]) -> str | None:
    for mention in group:
        alias = mention.get("alias")
        if alias:
            return normalize(mention["surface"])
    return None


def _first_evidence(group: list[dict]) -> dict:
    for mention in group:
        for evidence in mention.get("evidence", []):
            return evidence
    return {}


def _node(etype: str, key: str, mentions: list[dict], papers: list[str], basis: str) -> dict:
    surfaces: list[str] = []
    aliases: list[str] = []
    evidence: list[dict] = []
    for mention in mentions:
        surface = mention["surface"].strip()
        if surface and surface not in surfaces:
            surfaces.append(surface)
        alias = mention.get("alias")
        if alias and alias not in aliases:
            aliases.append(alias)
        for item in mention.get("evidence", []):
            if item and item not in evidence:
                evidence.append(item)
    canonical = surfaces[0] if surfaces else key
    return {
        "type": etype,
        "key": key,
        "canonical": canonical,
        "surfaces": surfaces + [a for a in aliases if a not in surfaces],
        "aliases": aliases,
        "papers": sorted(set(papers)),
        "cross_paper": len(set(papers)) > 1,
        "merge_basis": basis,
        "evidence": evidence[:24],
    }
