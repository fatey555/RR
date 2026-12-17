"""Self-test: the nanopublications must verify, and five tamperings must fail.

Each negative case is a way an automated extraction quietly misleads a reader:

  1. glue two claims into one assertion        -> not_atomic
  2. replace the evidence with a paraphrase    -> evidence_not_verbatim
  3. drop the condition the sentence stated    -> condition_dropped
  4. corrupt the serialisation                 -> bad_nquads
  5. lose the paper's year                     -> missing_traceability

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

import make_demo_pdf        # noqa: E402
import nanopub as np_mod    # noqa: E402
import parse_pdf            # noqa: E402
import run_case as rc       # noqa: E402
import verify as verify_mod  # noqa: E402


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="selftest-"))
    work.mkdir(parents=True, exist_ok=True)
    pdf = make_demo_pdf.build(work / "demo-paper.pdf")

    model = parse_pdf.parse(pdf, do_ocr=False, tables=False)
    meta = rc.source_meta(model, pdf)
    nanopubs, assertions, skipped = rc.build_nanopubs(model, meta, None)
    nquads = np_mod.to_nquads(nanopubs)
    report = verify_mod.verify(nanopubs, nquads, meta)

    failures: list[str] = []

    def check(condition: bool, message: str) -> None:
        if not condition:
            failures.append(message)

    print(f"sections={len(model.get('sections', []))} nanopubs={len(nanopubs)} "
          f"skipped={len(skipped)}")
    print(f"verification={report['status']} atomic={report['atomic']}/{report['nanopublications']} "
          f"quads={report['nquad_lines']} errors={report['counts']['errors']}")

    check(report["status"] == "pass", f"clean nanopublications should verify, got {report['status']}")
    check(report["atomicity_rate"] == 1.0, "every assertion should be atomic")
    check(len(nanopubs) >= 10, f"expected at least 10 assertions, got {len(nanopubs)}")
    check(report["nquad_lines"] > 100, "the serialisation should carry real content")
    check(bool(meta.get("year")) and bool(meta.get("doi")),
          "the demo paper should expose a year and a DOI")

    # ---- 1. glue two claims into one assertion ---------------------------
    tampered = copy.deepcopy(nanopubs)
    tampered[0]["claim"]["text"] = ("Conductivity decreases with thickness and the "
                                    "conductivity falls from 92 W to 61 W")
    tampered[0]["claim"]["conjuncts"] = 2
    tampered[0]["claim"]["object"] = ""
    bad = verify_mod.verify(tampered, nquads, meta)
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(granularity) -> {sorted(kinds)}")
    check("not_atomic" in kinds, "a merged assertion must be caught")

    # ---- 2. paraphrase the evidence --------------------------------------
    tampered = copy.deepcopy(nanopubs)
    tampered[0]["evidence"]["quote"] = "a sentence the paper never contained"
    bad = verify_mod.verify(tampered, nquads, meta)
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(evidence)    -> {sorted(kinds)}")
    check("evidence_not_verbatim" in kinds, "a paraphrased quote must be caught")

    # ---- 3. drop a stated condition --------------------------------------
    tampered = copy.deepcopy(nanopubs)
    target = None
    for nanopub in tampered:
        if nanopub["claim"].get("conditions"):
            target = nanopub
            break
    if target is None:
        # No condition survived extraction: build the situation from a known sentence.
        target = tampered[0]
        target["evidence"]["sentence"] = ("The trend holds provided that the interface "
                                          "remains abrupt.")
    target["claim"]["conditions"] = []
    bad = verify_mod.verify(tampered, nquads, meta)
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(condition)   -> {sorted(kinds)}")
    check("condition_dropped" in kinds, "a dropped condition must be caught")

    # ---- 4. corrupt the serialisation ------------------------------------
    broken = nquads.splitlines()
    broken[0] = broken[0].replace(" .", "")          # drop the terminating dot
    bad = verify_mod.verify(nanopubs, "\n".join(broken) + "\n", meta)
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(nquads)      -> {sorted(kinds)}")
    check("bad_nquads" in kinds, "a malformed quad must be caught")

    # ---- 5. lose the paper's year ----------------------------------------
    bad_meta = dict(meta)
    bad_meta["year"] = None
    bad = verify_mod.verify(nanopubs, nquads, bad_meta)
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(traceability)-> {sorted(kinds)}")
    check("missing_traceability" in kinds, "a missing year must be caught")

    print()
    if failures:
        print("SELFTEST FAILED")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("SELFTEST PASSED: clean nanopublications verify, five tamperings are caught")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
