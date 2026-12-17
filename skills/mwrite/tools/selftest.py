"""Self-test: the drafted section must pass, and tampering with it must fail.

The negative cases are the point. A verifier that only says "pass" would let an
invented learning rate through, which is exactly the failure the rubric names.

  1. inject a plausible number the materials never report -> invented_number
  2. point a citation at a line that does not exist        -> unresolvable_citation
  3. keep a material conflict out of the prose             -> conflict_not_reported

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

import draft as draft_mod        # noqa: E402
import elements as elements_mod  # noqa: E402
import harvest as harvest_mod    # noqa: E402
import make_demo_materials       # noqa: E402
import params as params_mod      # noqa: E402
import verify as verify_mod      # noqa: E402


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="selftest-"))
    make_demo_materials.build(work)

    harvested = harvest_mod.harvest(work)
    table = params_mod.build_table(harvested["facts"])
    table["_raw_facts"] = harvested["facts"]
    analysis = elements_mod.analyse(table)
    draft = draft_mod.compose(table, analysis, title="自测")
    sizes = verify_mod.material_file_sizes(work)
    report = verify_mod.verify(draft, table, analysis, sizes)

    failures: list[str] = []

    def check(condition: bool, message: str) -> None:
        if not condition:
            failures.append(message)

    print(f"facts={len(harvested['facts'])} parameters={len(table['rows'])} "
          f"conflicts={len(table['conflicts'])}")
    print(f"coverage={analysis['coverage']:.0%} gaps={len(analysis['gaps'])} "
          f"claims={len(draft['claims'])}")
    print(f"verification={report['status']} numbers={report['numbers_checked']} "
          f"errors={report['counts']['errors']}")

    check(report["status"] == "pass", f"clean draft should verify, got {report['status']}")
    check(report["numbers_checked"] > 10, "the draft should contain traceable numbers")
    check(len(draft["claims"]) >= 3, "the draft should make at least three sourced claims")
    check(any(c["parameter"] == "batch_size" for c in table["conflicts"]),
          "the config/log batch-size disagreement must be detected")
    check(any(g["element"] == "limitations" for g in analysis["gaps"]),
          "the missing limitation statement must be reported as a gap")

    # ---- tampering 1: a plausible number the materials never report ------
    tampered = copy.deepcopy(draft)
    tampered["claims"][0]["text"] += "学习率改为 0.0031。"
    tampered["markdown"] = tampered["markdown"].replace(
        "## 1. 实验设置\n", "## 1. 实验设置\n\n学习率改为 0.0031。\n")
    bad = verify_mod.verify(tampered, table, analysis, sizes)
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(number)   -> {sorted(kinds)}")
    check("invented_number" in kinds, "an invented number must be caught")

    # ---- tampering 2: a citation that cannot resolve ---------------------
    tampered = copy.deepcopy(draft)
    tampered["markdown"] = tampered["markdown"].replace(
        "〔run.log:", "〔no-such-file.log:", 1)
    bad = verify_mod.verify(tampered, table, analysis, sizes)
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(citation) -> {sorted(kinds)}")
    check("unresolvable_citation" in kinds, "an unresolvable citation must be caught")

    # ---- tampering 3: hide a material conflict ---------------------------
    tampered = copy.deepcopy(draft)
    tampered["markdown"] = "\n".join(
        line for line in tampered["markdown"].splitlines()
        if "不一致" not in line and "batch_size" not in line)
    bad = verify_mod.verify(tampered, table, analysis, sizes)
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(conflict) -> {sorted(kinds)}")
    check("conflict_not_reported" in kinds, "silently dropping a conflict must be caught")

    print()
    if failures:
        print("SELFTEST FAILED")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("SELFTEST PASSED: clean draft verifies, three tamperings are caught")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
