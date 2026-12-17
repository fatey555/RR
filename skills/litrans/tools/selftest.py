"""End-to-end self-test: the correct fixture must pass, the defective one must fail.

Both fixtures are translated versions of the same synthetic demo paper, so the
only difference between the two runs is the translation itself. If the defective
run reported zero errors the checker would be decorative; this test exists to make
that impossible to ship unnoticed.

    python tools/selftest.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# 自测不得在 Skill 包内留下 __pycache__：包是只读产物。
sys.dont_write_bytecode = True
PY = sys.executable
SRC = ROOT / "src" / "run_case.py"
DEMO = ROOT / "examples" / "make_demo_pdf.py"
GLOSSARY = ROOT / "examples" / "demo-glossary.txt"
GOOD = ROOT / "examples" / "demo-translations.json"
BAD = ROOT / "examples" / "demo-translations-defective.json"


def run(args: list[str]) -> subprocess.CompletedProcess:
    # 子进程也会写 __pycache__：必须显式注入，否则运行自测会污染 Skill 包。
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run([PY, *args], capture_output=True, text=True, encoding="utf-8", env=env)


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="litrans-selftest-"))
    pdf = work / "demo-paper.pdf"
    sys.path.insert(0, str(ROOT / "examples"))
    import make_demo_pdf
    make_demo_pdf.build(pdf)
    print(f"demo pdf: {pdf} ({pdf.stat().st_size} bytes)")

    failures: list[str] = []

    def finish(label: str, translations: Path, out: Path) -> dict:
        result = run([str(SRC), "--input", str(work), "--output", str(out),
                      "--pdf", str(pdf), "--glossary", str(GLOSSARY),
                      "--translations", str(translations)])
        if result.returncode not in (0, 1):
            print(result.stdout, result.stderr)
        return json.loads((out / "result.json").read_text(encoding="utf-8"))

    good = finish("good", GOOD, work / "good")
    good_verification = good["outputs"]["verification"] if good.get("outputs") else {}
    good_errors = good_verification.get("counts", {}).get("errors")
    good_compliance = good_verification.get("glossary", {}).get("compliance")
    print(f"\n[good]  status={good['status']} errors={good_errors} "
          f"compliance={good_compliance} coverage={good['quality']['coverage']}")
    if good["status"] != "ok":
        failures.append(f"good fixture should be ok, got {good['status']}")
    if good_errors != 0:
        failures.append(f"good fixture should have 0 errors, got {good_errors}")
    if good_compliance != 1.0:
        failures.append(f"good fixture should be fully compliant, got {good_compliance}")
    if good["quality"]["coverage"] != 1.0:
        failures.append("good fixture should cover every unit")

    bad = finish("defective", BAD, work / "defective")
    bad_verification = bad["outputs"]["verification"] if bad.get("outputs") else {}
    counts = bad_verification.get("counts", {})
    issues = set(counts.get("errors_by_issue", {})) | set(counts.get("review_by_issue", {}))
    print(f"[bad]   status={bad['status']} errors={counts.get('errors')} "
          f"review={counts.get('review')} issues={sorted(issues)}")
    if bad["status"] != "partial":
        failures.append(f"defective fixture should be partial, got {bad['status']}")

    expected = {
        "untranslated_unit",
        "placeholder_missing",
        "glossary_term_not_used",
        "negation_not_found_in_target",
    }
    missing = expected - issues
    if missing:
        failures.append(f"verifier missed defect classes: {sorted(missing)}")

    print()
    if failures:
        print("SELFTEST FAILED")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("SELFTEST PASSED: correct fixture clean, defective fixture caught "
          f"({len(issues)} issue classes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
