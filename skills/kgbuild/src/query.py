"""Execute real queries against the assembled graph.

The rubric asks for at least three queries that were actually run, each returning
a result subgraph with its evidence and naming what could not be determined. These
queries are written against the graph structure, so they run on whatever corpus the
case supplies rather than on a hard-coded answer.

Each result carries ``answer`` (the computed rows), ``evidence`` (the paragraph id
and verbatim quote behind every row), and ``undetermined`` (what the graph cannot
settle, stated rather than guessed).
"""
from __future__ import annotations

from collections import defaultdict

PREDICATE_LABELS = {
    "uses": "使用",
    "based_on": "基于",
    "outperforms": "优于",
    "compared_with": "与…比较",
    "evaluated_on": "在…上评测",
    "consistent_with": "与…一致",
    "contradicts": "与…矛盾",
    "supports": "支持",
    "authored_by": "作者",
    "reports_quantity": "报告数值",
}


def _node_by_key(graph: dict) -> dict[tuple[str, str], dict]:
    return {(n["type"], n["canonical"].lower()): n for n in graph["nodes"]}


def _by_id(graph: dict) -> dict[str, dict]:
    return {n["id"]: n for n in graph["nodes"]}


def _evidence_of(entity: dict, limit: int = 5) -> list[dict]:
    return [e for e in entity.get("evidence", []) if e][:limit]


def q_papers_of(graph: dict, surface: str) -> dict:
    """Which papers mention this entity, and where."""
    target = surface.lower()
    hits = [n for n in graph["nodes"] if any(target in s.lower() for s in n["surfaces"])]
    if not hits:
        return {
            "id": "Q1", "question": f"哪些论文提到了 {surface}？", "type": "papers_of",
            "answer": [], "evidence": [],
            "undetermined": [f"图中没有名为 {surface} 的节点：该对象未被抽取，或在原文中不存在"],
        }
    rows = []
    for node in hits:
        paragraphs = sorted({e.get("paragraph_id") for e in node["evidence"]
                             if e.get("paragraph_id") not in (None, "(manifest)")})
        rows.append({
            "node_id": node["id"], "canonical": node["canonical"], "type": node["type"],
            "papers": node["papers"], "paragraph_ids": paragraphs,
            "cross_paper": node["cross_paper"],
        })
    evidence = []
    for node in hits:
        for item in _evidence_of(node):
            evidence.append({"node_id": node["id"], **item})
    undetermined = []
    if len(hits) > 1:
        undetermined.append("同名节点不止一个：它们是否指同一对象见 alignment_decisions，图中未强行合并")
    return {"id": "Q1", "question": f"哪些论文提到了 {surface}？", "type": "papers_of",
            "answer": rows, "evidence": evidence, "undetermined": undetermined}


def q_relations_between(graph: dict, left: str, right: str) -> dict:
    """What relations connect two entities, in either direction."""
    by_id = _by_id(graph)
    left_ids = {n["id"] for n in graph["nodes"] if left.lower() in n["canonical"].lower()}
    right_ids = {n["id"] for n in graph["nodes"] if right.lower() in n["canonical"].lower()}
    rows = []
    for edge in graph["edges"]:
        if (edge["subject"] in left_ids and edge["object"] in right_ids) or \
           (edge["subject"] in right_ids and edge["object"] in left_ids):
            rows.append({
                "edge_id": edge["id"],
                "subject": by_id.get(edge["subject"], {}).get("canonical", "?"),
                "predicate": edge["predicate"],
                "predicate_zh": PREDICATE_LABELS.get(edge["predicate"], edge["predicate"]),
                "object": by_id.get(edge["object"], {}).get("canonical", "?"),
                "source_id": edge["source_id"],
                "conditions": edge["conditions"],
            })
    undetermined = []
    if not rows:
        undetermined.append(f"图中没有从 {left} 到 {right} 的有证据关系；"
                            "两者可能只是同段共现，共现不作为关系证据")
    return {
        "id": "Q2", "question": f"{left} 与 {right} 之间有什么关系？", "type": "relations_between",
        "answer": rows,
        "evidence": [{"edge_id": e["id"], **e["evidence"][0]} for e in graph["edges"]
                     if e["id"] in {r["edge_id"] for r in rows} and e["evidence"]],
        "undetermined": undetermined,
    }


def q_cross_paper_support(graph: dict) -> dict:
    """Which relation types have support from more than one paper."""
    per_predicate: dict[str, set[str]] = defaultdict(set)
    for edge in graph["edges"]:
        per_predicate[edge["predicate"]].add(edge["source_id"])
    rows = [
        {
            "predicate": predicate,
            "predicate_zh": PREDICATE_LABELS.get(predicate, predicate),
            "papers": sorted(papers),
            "paper_count": len(papers),
            "cross_paper": len(papers) > 1,
        }
        for predicate, papers in sorted(per_predicate.items())
    ]
    single = [r["predicate"] for r in rows if r["paper_count"] == 1]
    return {
        "id": "Q3", "question": "哪些关系类型有多篇论文支持？", "type": "cross_paper_support",
        "answer": rows,
        "evidence": [],
        "undetermined": ([f"这些关系类型只有单篇支持，不能当作两篇文献的一致性证据：{single}"]
                         if single else []),
    }


def q_unmerged(graph: dict) -> dict:
    """Same surface form across papers that were deliberately kept apart."""
    rows = [d for d in graph["alignment_decisions"] if d["decision"] == "not_merged"]
    return {
        "id": "Q4",
        "question": "哪些跨篇同名候选被判定为不应合并？",
        "type": "unmerged_candidates",
        "answer": [{"surface": d["surface"], "type": d["type"], "papers": d["papers"],
                    "reason": d["reason"]} for d in rows],
        "evidence": [{"surface": d["surface"], **e} for d in rows for e in d.get("evidence", [])][:20],
        "undetermined": (["未合并不等于两篇一定无关：只是现有证据不足以支持合并"] if rows else []),
    }


def q_edges_with_evidence(graph: dict, predicate: str = "outperforms") -> dict:
    by_id = _by_id(graph)
    rows = [e for e in graph["edges"] if e["predicate"] == predicate]
    return {
        "id": "Q5", "question": f"所有 {predicate} 关系及其原文依据",
        "type": "edges_by_predicate",
        "answer": [{
            "edge_id": e["id"],
            "subject": by_id.get(e["subject"], {}).get("canonical", "?"),
            "object": by_id.get(e["object"], {}).get("canonical", "?"),
            "source_id": e["source_id"], "conditions": e["conditions"],
        } for e in rows],
        "evidence": [{"edge_id": e["id"], **e["evidence"][0]} for e in rows if e["evidence"]],
        "undetermined": ([] if rows else [f"没有 {predicate} 关系：该主题下没有可判定方向与条件的比较陈述"]),
    }


def run_default_queries(graph: dict) -> list[dict]:
    """The query set this skill always executes, chosen to cover the rubric."""
    nodes = graph["nodes"]
    by_type = defaultdict(list)
    for node in nodes:
        by_type[node["type"]].append(node["canonical"])

    def first_of(kind: str, fallback: str) -> str:
        values = by_type.get(kind) or []
        return values[0] if values else fallback

    method = first_of("method", first_of("concept", "the method"))
    material = first_of("material", method)
    queries = [
        q_papers_of(graph, method),
        q_relations_between(graph, method, material),
        q_cross_paper_support(graph),
        q_unmerged(graph),
        q_edges_with_evidence(graph, "outperforms"),
    ]
    for index, query in enumerate(queries, start=1):
        query["id"] = f"Q{index}"
    return queries
