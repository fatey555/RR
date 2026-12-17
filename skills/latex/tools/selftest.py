"""Self-test: the repair must verify, and five dishonest results must fail.

Each negative case is a way a LaTeX helper misleads its user:

  1. a finding with no root cause            -> diagnostic_incomplete
  2. a repair the re-scan still finds        -> repair_not_effective
  3. a changed file with no repair record    -> repair_unrecorded
  4. repaired text that lost prose           -> content_lost
  5. a build claim without an engine         -> compile_claim_without_engine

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

import build as build_mod        # noqa: E402
import make_demo_project       # noqa: E402
import repair as repair_mod    # noqa: E402
import texscan                 # noqa: E402
import verify as verify_mod    # noqa: E402


def run(work: Path) -> dict:
    sources = {}
    for path in sorted(work.rglob("*.tex")):
        sources[path.name] = path.read_text(encoding="utf-8")
    main = "main.tex"
    bib = set()
    for path in work.rglob("*.bib"):
        import re
        bib |= {m.group(2) for m in re.finditer(r"@(\w+)\s*\{\s*([^,\s]+)\s*,", path.read_text(encoding="utf-8"))}
    before = texscan.scan_project(sources, bib, main)
    repaired, repairs, _ = repair_mod.repair(sources, main)
    after = texscan.scan_project(repaired, bib, main)
    build = {"attempted": False, "engine": None, "reason": "selftest: no engine",
             "passes": 0, "errors": [], "warnings": [], "pdf": None}
    deferred = repair_mod.deferred_by_kind(after)
    report = verify_mod.verify(sources, repaired, before, after, repairs, build, deferred)
    return {"sources": sources, "repaired": repaired, "before": before, "after": after,
            "repairs": repairs, "build": build, "deferred": deferred, "report": report}


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="selftest-"))
    make_demo_project.build(work)
    state = run(work)
    report = state["report"]

    failures: list[str] = []

    def check(condition: bool, message: str) -> None:
        if not condition:
            failures.append(message)

    kinds_before = {}
    for diagnostic in state["before"]:
        kinds_before[diagnostic["kind"]] = kinds_before.get(diagnostic["kind"], 0) + 1
    print(f"diagnostics before={len(state['before'])} {kinds_before}")
    print(f"repaired={len(state['repairs'])} after={len(state['after'])} "
          f"deferred_kinds={len(state['deferred'])}")
    print(f"verification={report['status']} errors={report['counts']['by_kind']} "
          f"compiled={report['compiled']}")

    check(report["status"] == "pass", f"clean repair should verify, got {report['status']}")
    check(len(state["repairs"]) >= 3, "the demo should produce at least three repairs")
    check(any(d["kind"] == "label_before_caption" for d in state["before"]),
          "the mis-placed label must be diagnosed")
    check(not any(d["kind"] == "label_before_caption" for d in state["after"]),
          "the mis-placed label must be repaired")
    check(any(d["kind"] == "missing_end_document" for d in state["before"]),
          "the missing \\end{document} must be diagnosed")
    check("\\end{document}" in state["repaired"]["main.tex"],
          "the repaired main file must end properly")
    check("\\end{document}" not in state["repaired"].get("setup.tex", ""),
          "a fragment must not receive \\end{document}: that repair would add a new fault")
    check(state["build"]["attempted"] is False, "no engine is installed here")
    check(any(w["kind"] == "compile_not_attempted" for w in report["warnings"]),
          "not compiling must be reported, not silently omitted")
    check(all(d.get("root_cause") for d in state["before"]),
          "every diagnostic must carry a root cause")

    # ---- 1. a finding with no root cause ---------------------------------
    before = copy.deepcopy(state["before"])
    before[0]["root_cause"] = ""
    bad = verify_mod.verify(state["sources"], state["repaired"], before, state["after"],
                            state["repairs"], state["build"], state["deferred"])
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(root cause) -> {sorted(kinds)}")
    check("diagnostic_incomplete" in kinds, "a finding without a root cause must be caught")

    # ---- 2. a repair that did not take effect ----------------------------
    after = copy.deepcopy(state["after"])
    after.append({"file": "main.tex", "line": 1, "kind": "label_before_caption",
                  "severity": "error", "message": "still there", "root_cause": "test"})
    bad = verify_mod.verify(state["sources"], state["repaired"], state["before"], after,
                            state["repairs"], state["build"], state["deferred"])
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(repair log) -> {sorted(kinds)}")
    check("repair_not_effective" in kinds, "an ineffective repair must be caught")

    # ---- 3. a change with no record --------------------------------------
    bad = verify_mod.verify(state["sources"], state["repaired"], state["before"],
                            state["after"], [], state["build"], state["deferred"])
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(no record)  -> {sorted(kinds)}")
    check("repair_unrecorded" in kinds, "an unrecorded change must be caught")

    # ---- 4. prose lost in repair -----------------------------------------
    truncated = dict(state["repaired"])
    truncated["main.tex"] = truncated["main.tex"].replace(
        "Thermal transport in thin films has been measured many times", "Thermal transport")
    bad = verify_mod.verify(state["sources"], truncated, state["before"], state["after"],
                            state["repairs"], state["build"], state["deferred"])
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(content)    -> {sorted(kinds)}")
    check("content_lost" in kinds, "lost prose must be caught")

    # ---- 5. a build claimed without an engine ----------------------------
    fake_build = {"attempted": True, "engine": None, "passes": 2, "errors": [],
                  "warnings": [], "pdf": "main.pdf", "reason": None}
    bad = verify_mod.verify(state["sources"], state["repaired"], state["before"],
                            state["after"], state["repairs"], fake_build, state["deferred"])
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(build claim) -> {sorted(kinds)}")
    check("compile_claim_without_engine" in kinds,
          "claiming a build without an engine must be caught")

    print()
    if failures:
        print("SELFTEST FAILED")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("SELFTEST PASSED: repairs verify, five dishonest results are caught")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
