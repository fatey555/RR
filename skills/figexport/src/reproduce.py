"""ARM entry point: rebuild the demo figure+requirements, export TIFF/PDF/EPS, print checks.

    python3 src/reproduce.py --output execution/results
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", default="execution/results")
    args = ap.parse_args()
    out = Path(args.output)
    if not out.is_absolute():
        out = ROOT / out
    out.mkdir(parents=True, exist_ok=True)
    case_dir = out / "case"
    case_dir.mkdir(exist_ok=True)

    sys.path.insert(0, str(ROOT / "examples"))
    import make_demo_case
    make_demo_case.build(case_dir)
    print(f"generated case at {case_dir}")

    summary = {"note": "figure and requirements are synthetic: examples/make_demo_case.py",
               "exports": {}}
    for fmt in ("tiff", "pdf", "eps"):
        out_dir = out / f"export_{fmt}"
        code = subprocess.run([sys.executable, str(ROOT / "src" / "export_artwork.py"),
                               str(case_dir / f"requirements_{fmt}.json"),
                               str(case_dir / "figure.py"), str(out_dir)],
                              env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
                              capture_output=True, text=True)
        preflight = json.loads((out_dir / "preflight.json").read_text(encoding="utf-8"))
        summary["exports"][fmt] = {
            "file": preflight.get("file"),
            "all_pass": preflight.get("all_pass"),
            "readable": preflight.get("readable"),
            "checks": {c["name"]: c["pass"] for c in preflight.get("checks", [])},
            "measured": preflight.get("measured"),
        }
        print(f"export {fmt}: all_pass={preflight.get('all_pass')}")

    (out / "metrics.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False),
                                      encoding="utf-8")
    print("\n== summary ==")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
