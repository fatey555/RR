"""Self-test: the draft must verify, and five kinds of bad introduction must fail.

Each negative case is a way an introduction misleads a reader:

  1. cite a work that is not in the corpus      -> unknown_citation
  2. restate a work in our own words            -> evidence_not_verbatim
  3. describe a work without citing it          -> claim_without_citation
  4. claim a contribution with nothing behind it -> contribution_unsupported
  5. open with importance boilerplate           -> boilerplate_background

    python tools/selftest.py
"""
from __future__ import annotations

import copy
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# 自测不得在 Skill 包内留下 __pycache__：包是只读产物。
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "examples"))

import group as group_mod      # noqa: E402
import make_demo_case          # noqa: E402
import materials as materials_mod  # noqa: E402
import verify as verify_mod    # noqa: E402
import write as write_mod      # noqa: E402


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="selftest-"))
    make_demo_case.build(work)
    loaded = materials_mod.load(work)
    groups = group_mod.build_groups(loaded["corpus"])
    draft = write_mod.compose(loaded["self"], loaded["corpus"], groups)
    report = verify_mod.verify(draft, loaded["corpus"], loaded["self"])

    failures: list[str] = []

    def check(condition: bool, message: str) -> None:
        if not condition:
            failures.append(message)

    corpus_claims = sum(1 for c in draft["claims"] if c["kind"] == "corpus")
    print(f"corpus={len(loaded['corpus'])} groups={len(groups)} claims={len(draft['claims'])} "
          f"(corpus_claims={corpus_claims})")
    print(f"verification={report['status']} errors={report['counts']['by_kind']} "
          f"coverage={report['coverage']} warnings={report['counts']['warnings']}")

    check(report["status"] == "pass", f"clean draft should verify, got {report['status']}")
    check(len(report["sections_present"]) == 4, "all four parts must be present")
    check(report["counts"]["errors"] == 0, "a clean draft has no errors")
    check(any(w["kind"] == "uncited_corpus_item" for w in report["warnings"]),
          "the metadata-only item must be reported as uncited, not silently restated")
    check(all(c["evidence"] for c in draft["claims"]),
          "every sentence must carry an evidence record")

    # ---- 1. a citation to a work that is not in the corpus ---------------
    tampered = copy.deepcopy(draft)
    victim = next(c for c in tampered["claims"] if c["section"] == "related")
    victim["text"] += "[99]"
    bad = verify_mod.verify(tampered, loaded["corpus"], loaded["self"])
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(unknown cite) -> {sorted(kinds)}")
    check("unknown_citation" in kinds, "citing an unprovided work must be caught")

    # ---- 2. a paraphrase instead of the source's words -------------------
    tampered = copy.deepcopy(draft)
    victim = next(c for c in tampered["claims"]
                  if c["kind"] == "corpus" and c["section"] == "related")
    for evidence in victim["evidence"]:
        if evidence.get("kind") == "corpus":
            evidence["snippet"] = "We put forward a completely different summary."
            break
    bad = verify_mod.verify(tampered, loaded["corpus"], loaded["self"])
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(paraphrase)   -> {sorted(kinds)}")
    check("evidence_not_verbatim" in kinds, "a paraphrase must be caught")

    # ---- 3. describing a work without citing it --------------------------
    tampered = copy.deepcopy(draft)
    victim = next(c for c in tampered["claims"]
                  if c["kind"] == "corpus" and c["section"] == "related")
    victim["text"] = "Some prior work studies this problem."
    bad = verify_mod.verify(tampered, loaded["corpus"], loaded["self"])
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(no citation)  -> {sorted(kinds)}")
    check("claim_without_citation" in kinds, "an uncited restatement must be caught")

    # ---- 4. a contribution with nothing behind it ------------------------
    tampered = copy.deepcopy(draft)
    tampered["claims"].append({
        "claim_id": "k999", "section": "contribution",
        "text": "贡献 9：本方法在所有场景下都更好。", "kind": "judgment",
        "evidence": [], "citation_numbers": [],
    })
    bad = verify_mod.verify(tampered, loaded["corpus"], loaded["self"])
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(contribution) -> {sorted(kinds)}")
    check("contribution_unsupported" in kinds, "an unsupported contribution must be caught")

    # ---- 5. importance boilerplate as the opening ------------------------
    tampered = copy.deepcopy(draft)
    tampered["claims"].append({
        "claim_id": "k998", "section": "background",
        "text": "近年来，该方向受到广泛关注。", "kind": "judgment",
        "evidence": [], "citation_numbers": [],
    })
    bad = verify_mod.verify(tampered, loaded["corpus"], loaded["self"])
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(boilerplate)  -> {sorted(kinds)}")
    check("boilerplate_background" in kinds, "importance boilerplate must be caught")

    print()
    if failures:
        print("SELFTEST FAILED")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("SELFTEST PASSED: draft verifies, five bad-introduction patterns are caught")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
