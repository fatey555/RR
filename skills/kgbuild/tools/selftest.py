"""Self-test: the graph must pass, and tampering with it must fail.

The interesting assertions are the negative ones. A verifier that only ever says
"pass" proves nothing, so this test takes a clean graph and breaks it three ways:

  1. replace an evidence quote with a paraphrase -> the verbatim check must fire;
  2. claim a PDF page position -> the position audit must fire;
  3. mark a node cross-paper without a merge decision -> the merge check must fire.

    python tools/selftest.py
"""
from __future__ import annotations

import copy
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# 自测不得在 Skill 包内留下 __pycache__：包是只读产物。
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "examples"))

import align as align_mod      # noqa: E402
import corpus as corpus_mod    # noqa: E402
import extract as extract_mod  # noqa: E402
import graph as graph_mod      # noqa: E402
import make_demo_corpus        # noqa: E402
import query as query_mod      # noqa: E402


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="selftest-"))
    make_demo_corpus.build(work)
    corpus = corpus_mod.load_corpus(work)
    extraction = extract_mod.extract(corpus)
    alignment = align_mod.align(extraction["entities"], extraction.get("acronym_conflicts"))
    graph = graph_mod.build(extraction["entities"], extraction["relations"], corpus, alignment)
    queries = query_mod.run_default_queries(graph)
    verification = graph_mod.verify(graph, corpus)

    failures: list[str] = []

    def check(condition: bool, message: str) -> None:
        if not condition:
            failures.append(message)

    print(f"papers={len(corpus['papers'])} paragraphs={len(corpus['paragraphs'])}")
    print(f"nodes={graph['stats']['nodes']} edges={graph['stats']['edges']} "
          f"queries={len(queries)}")
    print(f"verification={verification['status']} quotes_checked={verification['quotes_checked']}")

    check(verification["status"] == "pass", f"clean graph should verify, got {verification['status']}")
    check(len(queries) >= 3, f"at least 3 queries must run, got {len(queries)}")
    check(all(node["evidence"] for node in graph["nodes"]), "every node needs evidence")
    check(all(edge["evidence"] for edge in graph["edges"]), "every edge needs evidence")
    check(all("paragraph_id" in (e or {}) for edge in graph["edges"] for e in edge["evidence"]),
          "every edge evidence needs a paragraph_id")

    # The two alignment outcomes this corpus is built to force.
    decisions = {(d["surface"], d["decision"]) for d in graph["alignment_decisions"]}
    print(f"decisions={sorted(decisions)}")
    check(("TC", "not_merged") in decisions,
          "TC expands differently across papers and must not be merged")
    check(("gradient boosting model", "merged") in decisions,
          "GBM expands identically and should merge")

    # ---- tampering 1: paraphrase instead of quote ------------------------
    # Pick an edge bound to a real paragraph: manifest-level evidence has no
    # paragraph text to compare against by design.
    tampered = copy.deepcopy(graph)
    victim = next(e for e in tampered["edges"]
                  if e["evidence"] and e["evidence"][0].get("paragraph_id") != "(manifest)")
    victim["evidence"][0]["quote"] = "this sentence never appeared in the paper"
    report = graph_mod.verify(tampered, corpus)
    kinds = {e["kind"] for e in report["errors"]}
    print(f"tamper(quote)   -> {sorted(kinds)}")
    check("quote_not_verbatim" in kinds, "a paraphrased quote must be caught")

    # ---- tampering 2: a claimed PDF page --------------------------------
    tampered = copy.deepcopy(graph)
    tampered["nodes"][0]["page"] = 1
    report = graph_mod.verify(tampered, corpus)
    kinds = {e["kind"] for e in report["errors"]}
    print(f"tamper(page)    -> {sorted(kinds)}")
    check("page_position_claimed" in kinds, "a claimed PDF page must be caught")

    # ---- tampering 3: unsupported cross-paper node ----------------------
    tampered = copy.deepcopy(graph)
    node = tampered["nodes"][0]
    node["cross_paper"] = True
    node["merge_basis"] = "claimed"
    node["papers"] = ["pa-0001", "pb-0002"]
    report = graph_mod.verify(tampered, corpus)
    kinds = {e["kind"] for e in report["errors"]}
    print(f"tamper(merge)   -> {sorted(kinds)}")
    check({"unsupported_merge", "merge_decision_missing"} & kinds,
          "an unsupported cross-paper merge must be caught")

    print()
    if failures:
        print("SELFTEST FAILED")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("SELFTEST PASSED: clean graph verifies, three tamperings are caught")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
