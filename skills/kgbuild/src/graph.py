"""Assemble the graph, then verify it against the source text.

Assembly gives every node and edge a stable id, resolves relation endpoints to
those ids, and attaches the evidence collected during extraction.

Verification is the part that makes the graph checkable rather than merely
plausible:

  * every evidence quote must be a **verbatim substring** of the paragraph it
    cites — a paraphrase or a model-authored "quote" fails;
  * every ``source_id`` and ``paragraph_id`` must resolve to a real paragraph
    (the manifest is the only allowed non-paragraph locator);
  * every node and edge must carry at least one piece of evidence;
  * a node spanning several papers must have a recorded merge decision;
  * no field may claim a PDF page — the organiser locates text by JATS paragraph
    id and this corpus has no page numbers.
"""
from __future__ import annotations

import csv
import io
import json
import re

from align import normalize
from corpus import audit_positions, paragraph_index

MANIFEST_LOCATOR = "(manifest)"


def _norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", str(text)).strip()


def build(entities: list[dict], relations: list[dict], corpus: dict,
          alignment: dict) -> dict:
    nodes = alignment["nodes"]
    index: dict[tuple[str, str], list[dict]] = {}
    for node in nodes:
        index.setdefault((node["type"], node["key"]), []).append(node)

    out_nodes: list[dict] = []
    node_id_by_object: dict[int, str] = {}
    for counter, node in enumerate(nodes, start=1):
        node_id = f"n{counter:04d}"
        node_id_by_object[id(node)] = node_id
        out_nodes.append({
            "id": node_id,
            "type": node["type"],
            "key": node["key"],
            "canonical": node["canonical"],
            "surfaces": node["surfaces"],
            "aliases": node["aliases"],
            "papers": node["papers"],
            "cross_paper": node["cross_paper"],
            "merge_basis": node["merge_basis"],
            "evidence": node["evidence"],
        })

    # Resolve a mention by any recorded surface or alias, preferring the paper it
    # came from: "GBM" must reach the node whose canonical name is "Gradient
    # Boosting Model", and a paper reference must reach the paper by source id.
    surface_index: dict[str, list[dict]] = {}
    for node in nodes:
        for name in list(node["surfaces"]) + list(node["aliases"]) + [node["canonical"], node["key"]]:
            surface_index.setdefault(normalize(name), []).append(node)

    # Kinds that all name a scientific object; a relation endpoint recorded as a
    # generic "concept" must be able to reach a node classified as "method".
    NAMED_OBJECT = {"concept", "method", "material", "metric", "task", "dataset"}

    def resolve(surface: str, etype: str, source_id: str) -> tuple[str | None, str]:
        if etype == "paper":
            for node in nodes:
                if node["type"] == "paper" and source_id in node["papers"]:
                    return node_id_by_object.get(id(node)), "by_source_id"

        def compatible(node_type: str) -> bool:
            if node_type == etype:
                return True
            return etype in NAMED_OBJECT and node_type in NAMED_OBJECT

        candidates = [n for n in surface_index.get(normalize(surface), [])
                      if compatible(n["type"])]
        if not candidates:
            # "Linear Regression Model" in a relation names the same object as the
            # "Linear Regression" node: the trailing generic noun is not part of
            # the identity.
            trimmed = normalize(surface)
            for suffix in (" model", " method", " approach", " framework",
                           " algorithm", " system", " pipeline", " protocol"):
                if trimmed.endswith(suffix):
                    candidates = [n for n in surface_index.get(trimmed[: -len(suffix)], [])
                                  if compatible(n["type"])]
                    if candidates:
                        break
        if not candidates:
            return None, "unresolved"
        same_paper = [n for n in candidates if source_id in n["papers"]]
        chosen = (same_paper or candidates)[0]
        return node_id_by_object.get(id(chosen)), ("same_paper" if same_paper else "cross_paper_or_unique")

    out_edges: list[dict] = []
    unresolved: list[dict] = []
    for counter, relation in enumerate(relations, start=1):
        source_id = relation["source_id"]
        subject_id, subject_how = resolve(relation["subject"]["surface"],
                                          relation["subject"]["type"], source_id)
        object_id, object_how = resolve(relation["object"]["surface"],
                                        relation["object"]["type"], source_id)
        if not subject_id or not object_id:
            unresolved.append({
                "predicate": relation["predicate"],
                "subject": relation["subject"]["surface"],
                "object": relation["object"]["surface"],
                "source_id": source_id,
                "reason": "endpoint surface did not resolve to a node",
            })
            continue
        out_edges.append({
            "id": f"e{counter:04d}",
            "subject": subject_id,
            "predicate": relation["predicate"],
            "object": object_id,
            "source_id": source_id,
            "conditions": relation.get("conditions", []),
            "evidence": relation.get("evidence", []),
            "endpoint_resolution": {"subject": subject_how, "object": object_how},
        })

    # Re-id edges densely after dropping unresolved ones.
    for counter, edge in enumerate(out_edges, start=1):
        edge["id"] = f"e{counter:04d}"

    return {
        "schema": "kgbuild/v1",
        "location_convention": ("paragraph_id is the organiser's JATS paragraph id; "
                                "this corpus has no PDF page numbers and none are claimed"),
        "papers": corpus["papers"],
        "nodes": out_nodes,
        "edges": out_edges,
        "alignment_decisions": alignment["decisions"],
        "unresolved_endpoints": unresolved,
        "stats": {
            "nodes": len(out_nodes),
            "edges": len(out_edges),
            "node_types": _counts(n["type"] for n in out_nodes),
            "predicates": _counts(e["predicate"] for e in out_edges),
            "cross_paper_nodes": sum(1 for n in out_nodes if n["cross_paper"]),
        },
    }


def _counts(values) -> dict[str, int]:
    out: dict[str, int] = {}
    for value in values:
        out[value] = out.get(value, 0) + 1
    return dict(sorted(out.items()))


def verify(graph: dict, corpus: dict) -> dict:
    """Check evidence against the source text and the graph's own invariants."""
    paragraphs = paragraph_index(corpus)
    errors: list[dict] = []
    warnings: list[dict] = []
    checked = 0

    def check_evidence(owner_kind: str, owner_id: str, evidence: list[dict]) -> None:
        nonlocal checked
        if not evidence:
            errors.append({"kind": "missing_evidence", "owner": f"{owner_kind}:{owner_id}",
                           "detail": "element carries no evidence"})
            return
        for item in evidence:
            source_id = item.get("source_id")
            paragraph_id = item.get("paragraph_id")
            quote = item.get("quote") or ""
            if paragraph_id == MANIFEST_LOCATOR:
                if source_id not in {p["source_id"] for p in corpus["papers"]}:
                    errors.append({"kind": "unknown_source", "owner": f"{owner_kind}:{owner_id}",
                                   "detail": f"source_id {source_id!r} is not a known paper"})
                continue
            paragraph = paragraphs.get((source_id, paragraph_id))
            if paragraph is None:
                errors.append({"kind": "unknown_locator", "owner": f"{owner_kind}:{owner_id}",
                               "detail": f"({source_id}, {paragraph_id}) is not a paragraph in the corpus"})
                continue
            checked += 1
            if not quote:
                errors.append({"kind": "empty_quote", "owner": f"{owner_kind}:{owner_id}",
                               "detail": f"evidence in {paragraph_id} has no quote"})
                continue
            if _norm_ws(quote) not in _norm_ws(paragraph["text"]):
                errors.append({"kind": "quote_not_verbatim", "owner": f"{owner_kind}:{owner_id}",
                               "detail": f"quote not found verbatim in {paragraph_id}: {quote[:80]!r}"})

    for node in graph["nodes"]:
        check_evidence("node", node["id"], node.get("evidence", []))
    for edge in graph["edges"]:
        check_evidence("edge", edge["id"], edge.get("evidence", []))

    # A cross-paper node must be backed by a merge decision.
    merged = {d["surface"] for d in graph["alignment_decisions"] if d["decision"] == "merged"}
    for node in graph["nodes"]:
        if node["cross_paper"] and node["merge_basis"] != "same_acronym_expansion":
            errors.append({
                "kind": "unsupported_merge",
                "owner": f"node:{node['id']}",
                "detail": f"{node['canonical']!r} spans {node['papers']} without a merge decision",
            })
        if node["cross_paper"] and node["key"] not in merged:
            errors.append({
                "kind": "merge_decision_missing",
                "owner": f"node:{node['id']}",
                "detail": f"{node['canonical']!r} is cross-paper but has no recorded decision",
            })

    # Any paper-terminal node must resolve; anything else is a warning.
    for item in graph.get("unresolved_endpoints", []):
        warnings.append({"kind": "endpoint_unresolved", **item})

    page_claims = audit_positions(graph)
    for claim in page_claims:
        errors.append({"kind": "page_position_claimed", "owner": "graph", "detail": claim})

    dangling = [e["id"] for e in graph["edges"]
                if e["subject"] not in {n["id"] for n in graph["nodes"]}
                or e["object"] not in {n["id"] for n in graph["nodes"]}]
    for edge_id in dangling:
        errors.append({"kind": "dangling_edge", "owner": f"edge:{edge_id}",
                       "detail": "endpoint id not present in the node table"})

    return {
        "status": "pass" if not errors else "needs_fix",
        "quotes_checked": checked,
        "errors": errors,
        "warnings": warnings,
        "counts": {
            "errors": len(errors),
            "warnings": len(warnings),
            "by_kind": _counts(e["kind"] for e in errors),
        },
    }


# --------------------------------------------------------------------- exports

def to_json(graph: dict) -> str:
    return json.dumps(graph, indent=2, ensure_ascii=False)


def nodes_csv(graph: dict) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["id", "type", "canonical", "aliases", "papers", "cross_paper",
                     "merge_basis", "evidence_count"])
    for node in graph["nodes"]:
        writer.writerow([node["id"], node["type"], node["canonical"],
                         "; ".join(node["aliases"]), "; ".join(node["papers"]),
                         node["cross_paper"], node["merge_basis"], len(node["evidence"])])
    return buffer.getvalue()


def edges_csv(graph: dict) -> str:
    by_id = {n["id"]: n for n in graph["nodes"]}
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["id", "subject_id", "subject", "predicate", "object_id", "object",
                     "source_id", "paragraph_id", "conditions", "quote"])
    for edge in graph["edges"]:
        evidence = edge["evidence"][0] if edge["evidence"] else {}
        writer.writerow([
            edge["id"], edge["subject"], by_id.get(edge["subject"], {}).get("canonical", "?"),
            edge["predicate"], edge["object"], by_id.get(edge["object"], {}).get("canonical", "?"),
            edge["source_id"], evidence.get("paragraph_id", ""),
            "; ".join(edge["conditions"]), evidence.get("quote", ""),
        ])
    return buffer.getvalue()


def to_markdown(graph: dict) -> str:
    stats = graph["stats"]
    lines = ["# 文献知识图谱", ""]
    lines.append(f"- 节点 {stats['nodes']}，边 {stats['edges']}，跨篇合并节点 {stats['cross_paper_nodes']}")
    lines.append(f"- 位置约定：{graph['location_convention']}")
    lines.append("")
    lines.append("## 论文")
    lines.append("")
    lines.append("| source_id | DOI | 标题 | 段落数 |")
    lines.append("|---|---|---|---|")
    for paper in graph["papers"]:
        lines.append(f"| {paper['source_id']} | {paper.get('doi') or '—'} | "
                     f"{(paper.get('title') or '—')} | {paper.get('paragraph_count', 0)} |")
    lines.append("")
    lines.append("## 节点")
    lines.append("")
    lines.append("| id | 类型 | 名称 | 别名 | 论文 | 合并依据 |")
    lines.append("|---|---|---|---|---|---|")
    for node in graph["nodes"]:
        lines.append(f"| {node['id']} | {node['type']} | {node['canonical']} | "
                     f"{', '.join(node['aliases']) or '—'} | {', '.join(node['papers'])} | "
                     f"{node['merge_basis']} |")
    lines.append("")
    lines.append("## 关系（含原文证据）")
    lines.append("")
    lines.append("| id | 主体 | 关系 | 客体 | 论文 | 段落 | 原文短引 |")
    lines.append("|---|---|---|---|---|---|---|")
    by_id = {n["id"]: n for n in graph["nodes"]}
    for edge in graph["edges"]:
        evidence = edge["evidence"][0] if edge["evidence"] else {}
        quote = (evidence.get("quote") or "").replace("|", "\\|")
        if len(quote) > 90:
            quote = quote[:90] + "…"
        lines.append(f"| {edge['id']} | {by_id.get(edge['subject'], {}).get('canonical', '?')} | "
                     f"{edge['predicate']} | {by_id.get(edge['object'], {}).get('canonical', '?')} | "
                     f"{edge['source_id']} | {evidence.get('paragraph_id', '')} | {quote} |")
    lines.append("")
    lines.append("## 跨篇对齐决策")
    lines.append("")
    lines.append("| 表面形式 | 类型 | 决策 | 论文 | 依据 |")
    lines.append("|---|---|---|---|---|")
    for decision in graph["alignment_decisions"]:
        lines.append(f"| {decision['surface']} | {decision['type']} | {decision['decision']} | "
                     f"{', '.join(decision['papers'])} | {decision['reason']} |")
    return "\n".join(lines) + "\n"
