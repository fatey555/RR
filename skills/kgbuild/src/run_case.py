"""Build and query a knowledge graph from a multi-paper corpus in one case.

    python src/run_case.py --input /input --output /app/output

Pipeline: load corpus -> extract entities/relations with verbatim evidence ->
align across papers (merging only on positive evidence) -> assemble graph ->
verify every quote against the source -> run the default query set -> export.

Outputs
    graph.json         nodes, edges, alignment decisions, unresolved endpoints
    nodes.csv          one row per node
    edges.csv          one row per edge with its paragraph id and quote
    graph.md           human-readable graph plus the alignment table
    queries.json       the executed queries with answers, evidence, undetermined
    verification.json  quote checks, coverage, and any invariant violations
    result.json        contract-shaped answer plus status and uncertainty
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import align as align_mod      # noqa: E402
import corpus as corpus_mod    # noqa: E402
import extract as extract_mod  # noqa: E402
import graph as graph_mod      # noqa: E402
import query as query_mod      # noqa: E402

FIELD_MAP = {
    "graph": "graph",
    "nodes": "nodes",
    "entities": "nodes",
    "edges": "edges",
    "relations": "edges",
    "queries": "queries",
    "alignment": "alignment",
    "alignment_decisions": "alignment",
    "merges": "alignment",
    "papers": "papers",
    "corpus": "papers",
    "verification": "verification",
    "checks": "verification",
    "evidence": "evidence",
    "stats": "stats",
}

DEFAULT_FIELDS = ["graph", "nodes", "edges", "queries", "verification", "papers"]


def log(message: str, sink: list[str]) -> None:
    line = f"[{time.strftime('%Y-%m-%dT%H:%M:%S')}] {message}"
    print(line)
    sink.append(line)


def load_case(input_dir: Path) -> dict:
    for name in ("case.json", "input.json", "task.json"):
        path = input_dir / name
        if path.is_file():
            try:
                return json.loads(path.read_text(encoding="utf-8-sig"))
            except json.JSONDecodeError as exc:
                return {"_case_error": f"{name} is not valid JSON: {exc}"}
    return {}


def contract_fields(case: dict) -> list[str]:
    contract = case.get("output_contract")
    if not contract:
        return []
    if isinstance(contract, dict):
        fields = contract.get("fields") or contract.get("required") or []
    elif isinstance(contract, list):
        fields = contract
    else:
        fields = []
    if isinstance(fields, dict):
        return list(fields)
    return [f if isinstance(f, str) else f.get("name", "") for f in fields if f]


def build_result(case: dict, graph: dict, queries: list[dict], verification: dict,
                 corpus: dict, artifacts: dict) -> dict:
    values = {
        "graph": graph,
        "nodes": graph["nodes"],
        "edges": graph["edges"],
        "queries": queries,
        "alignment": graph["alignment_decisions"],
        "papers": corpus["papers"],
        "verification": verification,
        "stats": graph["stats"],
        "evidence": {
            "convention": graph["location_convention"],
            "nodes_with_evidence": sum(1 for n in graph["nodes"] if n["evidence"]),
            "edges_with_evidence": sum(1 for e in graph["edges"] if e["evidence"]),
            "quotes_verified": verification.get("quotes_checked", 0),
        },
    }

    FUZZY_HINTS = [
        (('graph', 'kg', 'network'), 'graph'),
        (('node', 'entity'), 'nodes'),
        (('edge', 'relation'), 'edges'),
        (('quer',), 'queries'),
        (('align',), 'alignment'),
        (('paper', 'corpus'), 'papers'),
        (('verif', 'check', 'validate'), 'verification'),
        (('stat',), 'stats'),
        (('evidence',), 'evidence'),
    ]

    requested = contract_fields(case) or DEFAULT_FIELDS
    outputs: dict[str, object] = {}
    unresolved: list[dict] = []
    for field in requested:
        key = FIELD_MAP.get(str(field).strip().lower())
        if key is None:
            low = str(field).strip().lower()
            for words, target in FUZZY_HINTS:
                if any(word in low for word in words):
                    key = target
                    break
        if key is None:
            outputs[field] = values
            unresolved.append({"field": field, "reason": "no resolver for this field name",
                               "fallback": "all resolved values"})
            continue
        outputs[field] = values[key]

    errors = verification.get("counts", {}).get("errors", 0)
    status = "ok"
    if not graph["nodes"]:
        status = "failed"
    elif errors or verification.get("warnings") or corpus.get("warnings"):
        status = "partial"

    uncertainty = []
    if errors:
        uncertainty.append({
            "kind": "verification_errors",
            "detail": f"{errors} invariant violation(s) in the graph; see verification.json",
            "by_kind": verification.get("counts", {}).get("by_kind", {}),
        })
    for warning in corpus.get("warnings", []):
        uncertainty.append({"kind": "corpus_warning", "detail": warning})
    for warning in verification.get("warnings", [])[:20]:
        uncertainty.append({"kind": warning.get("kind", "graph_warning"),
                            "detail": warning.get("reason", "")})
    if graph.get("unresolved_endpoints"):
        uncertainty.append({
            "kind": "unresolved_relation_endpoints",
            "detail": f"{len(graph['unresolved_endpoints'])} relation(s) named an endpoint "
                      f"that is not a node; they were dropped rather than attached to a guess",
        })
    not_merged = [d for d in graph["alignment_decisions"] if d["decision"] == "not_merged"]
    if not_merged:
        uncertainty.append({
            "kind": "not_merged_candidates",
            "detail": f"{len(not_merged)} same-surface candidate(s) were deliberately not merged; "
                      f"see alignment_decisions for the reason behind each",
            "surfaces": [d["surface"] for d in not_merged][:20],
        })

    return {
        "case_id": case.get("case_id") or case.get("id"),
        "status": status,
        "outputs": outputs,
        "evidence": values["evidence"],
        "uncertainty": uncertainty,
        "unresolved_fields": unresolved,
        "location_convention": graph["location_convention"],
        "quality": {
            "papers": len(corpus["papers"]),
            "paragraphs": len(corpus["paragraphs"]),
            "nodes": len(graph["nodes"]),
            "edges": len(graph["edges"]),
            "cross_paper_nodes": graph["stats"]["cross_paper_nodes"],
            "queries_executed": len(queries),
            "verification_status": verification.get("status"),
            "quotes_verified": verification.get("quotes_checked", 0),
        },
        "artifacts": artifacts,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Build a knowledge graph from a paper corpus.")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--max-paragraphs", type=int, default=None)
    args = ap.parse_args()

    input_dir = Path(args.input)
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    logs: list[str] = []
    started = time.time()

    case = load_case(input_dir)
    log(f"input={input_dir} output={output_dir}", logs)
    log(f"case keys: {sorted(case)[:10] if case else 'none'}", logs)

    try:
        corpus = corpus_mod.load_corpus(input_dir)
    except Exception:
        corpus = {"papers": [], "paragraphs": [],
                  "warnings": ["corpus loader crashed", traceback.format_exc(limit=3)]}
        log("corpus loader crashed", logs)

    if args.max_paragraphs:
        corpus["paragraphs"] = corpus["paragraphs"][: args.max_paragraphs]

    log(f"papers={len(corpus['papers'])} paragraphs={len(corpus['paragraphs'])}", logs)
    for warning in corpus.get("warnings", []):
        log(f"warning: {warning}", logs)

    if not corpus["paragraphs"]:
        result = {
            "case_id": case.get("case_id") or case.get("id"),
            "status": "failed",
            "reason": "no usable paragraphs were found in the input corpus",
            "outputs": {}, "evidence": {},
            "uncertainty": [{"kind": "missing_input",
                             "detail": "; ".join(corpus.get("warnings", []))[:600]}],
        }
        (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                                encoding="utf-8")
        (output_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
        log("FAILED: no paragraphs", logs)
        return 0

    extraction = extract_mod.extract(corpus)
    log(f"entities={len(extraction['entities'])} relations={len(extraction['relations'])}", logs)

    alignment = align_mod.align(extraction["entities"], extraction.get("acronym_conflicts"))
    merged = sum(1 for d in alignment["decisions"] if d["decision"] == "merged")
    not_merged = sum(1 for d in alignment["decisions"] if d["decision"] == "not_merged")
    log(f"alignment: merged={merged} not_merged={not_merged}", logs)

    graph = graph_mod.build(extraction["entities"], extraction["relations"], corpus, alignment)
    log(f"graph: nodes={graph['stats']['nodes']} edges={graph['stats']['edges']} "
        f"cross_paper_nodes={graph['stats']['cross_paper_nodes']}", logs)

    verification = graph_mod.verify(graph, corpus)
    log(f"verification: {verification['status']} "
        f"(quotes_checked={verification['quotes_checked']}, "
        f"errors={verification['counts']['errors']})", logs)

    queries = query_mod.run_default_queries(graph)
    log(f"queries executed: {len(queries)}", logs)

    (output_dir / "graph.json").write_text(graph_mod.to_json(graph), encoding="utf-8")
    (output_dir / "nodes.csv").write_text(graph_mod.nodes_csv(graph), encoding="utf-8")
    (output_dir / "edges.csv").write_text(graph_mod.edges_csv(graph), encoding="utf-8")
    (output_dir / "graph.md").write_text(graph_mod.to_markdown(graph), encoding="utf-8")
    (output_dir / "queries.json").write_text(
        json.dumps(queries, indent=2, ensure_ascii=False), encoding="utf-8")
    (output_dir / "verification.json").write_text(
        json.dumps(verification, indent=2, ensure_ascii=False), encoding="utf-8")

    artifacts = {
        "graph_json": "graph.json", "nodes_csv": "nodes.csv", "edges_csv": "edges.csv",
        "graph_markdown": "graph.md", "queries": "queries.json",
        "verification": "verification.json",
    }
    result = build_result(case, graph, queries, verification, corpus, artifacts)
    result["run"] = {
        "command": "python src/run_case.py --input <case> --output <out>",
        "seconds": round(time.time() - started, 2),
    }
    (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                            encoding="utf-8")
    log(f"done in {round(time.time() - started, 2)}s status={result['status']}", logs)
    (output_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
