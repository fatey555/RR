"""Self-test: the chain verifies; seven ways to break it must be caught.

  * an artifact hash that does not fit the dependency      -> step_dependency_broken
  * rows that do not balance between steps                -> row_ledger_inconsistent
  * a number typed into the report that no artifact holds  -> report_number_not_traceable
  * a report p-value that differs from analyses.json        -> report_value_mismatch
  * a figure that is listed but does not exist              -> figure_missing
  * a caption that never reached the report                 -> caption_missing
  * a registered value that never reached the report        -> registry_value_missing
"""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "examples"))
sys.dont_write_bytecode = True

import make_pipeline_case     # noqa: E402
import verify as verify_mod   # noqa: E402


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="multistep-selftest-"))
    case_dir = work / "case"
    out_dir = work / "out"
    make_pipeline_case.build(case_dir)
    subprocess.run([sys.executable, str(ROOT / "src" / "run_case.py"),
                    "--input", str(case_dir), "--output", str(out_dir)],
                   check=True, capture_output=True, text=True, env={
                       **__import__("os").environ, "PYTHONDONTWRITEBYTECODE": "1"})

    read = lambda name: json.loads((out_dir / name).read_text(encoding="utf-8"))
    ledger = read("pipeline.json")["steps"]
    clean = read("step2_clean.json")
    analysis = read("step3_analyze.json")
    vis = read("step4_visualize.json")
    report = (out_dir / "report.md").read_text(encoding="utf-8")
    registry = read("step5_report.json")["registry"]
    figures = read("figure_manifest.json")

    def run(state):
        return verify_mod.verify(state["ledger"], state["clean"], state["analysis"],
                                 state["vis"], state["report"], state["registry"],
                                 state["figures"], out_dir)

    base = {"ledger": ledger, "clean": clean, "analysis": analysis, "vis": vis,
            "report": report, "registry": registry, "figures": figures}
    clean_report = run(base)

    failures: list[str] = []

    def check(condition: bool, message: str) -> None:
        if not condition:
            failures.append(message)

    print(f"steps={len(ledger)} analyses={len(analysis.get('analyses', []))} "
          f"figures={len(figures)}")
    print(f"verification={clean_report['status']} checks={clean_report['checks']}")
    check(clean_report["status"] == "pass", f"clean chain should verify, got {clean_report['status']}")
    for name, value in clean_report["checks"].items():
        check(value, f"clean run check failed: {name}")

    def tamper(mutate) -> list[str]:
        state = copy.deepcopy(base)
        mutate(state)
        return sorted(run(state)["counts"]["by_kind"])

    # 1. artifact hash not matching the dependency
    def break_dep(s):
        s["ledger"][1]["input_sha"] = "0" * 64
    kinds = tamper(break_dep)
    print(f"tamper(dependency) -> {kinds}")
    check("step_dependency_broken" in kinds, "a wrong input hash must be caught")

    # 2. rows that do not balance
    def break_rows(s):
        s["clean"]["rows_out"] = s["clean"]["rows_in"] + 5
    kinds = tamper(break_rows)
    print(f"tamper(rows)       -> {kinds}")
    check("row_ledger_inconsistent" in kinds, "unbalanced rows must be caught")

    # 3. a number typed into the report
    def fabricate(s):
        s["report"] += "\n额外结论：准确率提升了 42%。\n"
    kinds = tamper(fabricate)
    print(f"tamper(number)     -> {kinds}")
    check("report_number_not_traceable" in kinds, "a fabricated number must be caught")

    # 4. report p differs from analyses.json
    def change_p(s):
        for item in s["analysis"]["analyses"]:
            test = item.get("test") or {}
            if test.get("p") is not None:
                old = f"{test['p']:.4g}"
                s["report"] = s["report"].replace(old, "0.9999")
                break
    kinds = tamper(change_p)
    print(f"tamper(p)          -> {kinds}")
    check("report_value_mismatch" in kinds, "a report value differing from the analysis must be caught")

    # 5. a figure listed but absent
    def break_fig(s):
        if s["figures"]:
            s["figures"][0]["files"]["png"] = "figures/not_there.png"
    kinds = tamper(break_fig)
    print(f"tamper(figure)     -> {kinds}")
    check("figure_missing" in kinds, "a missing figure file must be caught")

    # 6. caption missing from the report
    def drop_caption(s):
        if s["figures"]:
            s["report"] = s["report"].replace(s["figures"][0]["caption"][:40], "")
    kinds = tamper(drop_caption)
    print(f"tamper(caption)    -> {kinds}")
    check("caption_missing" in kinds, "a caption absent from the report must be caught")

    # 7. a registered value that never reached the report
    def drop_registry(s):
        s["report"] = s["report"].replace("73", "?.?", 1) if "73" in s["report"] else s["report"]
        s["registry"] = dict(s["registry"], **{"__probe__": "987654321"})
    kinds = tamper(drop_registry)
    print(f"tamper(registry)   -> {kinds}")
    check("registry_value_missing" in kinds, "a registered value absent from the report must be caught")

    print()
    if failures:
        print("SELFTEST FAILED")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("SELFTEST PASSED: clean chain verifies, seven broken chains are caught")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
