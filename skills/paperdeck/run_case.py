#!/usr/bin/env python3
"""Root entry point: python3 run_case.py <input_dir> <output_dir>

Delegates to src/run_case.py. If anything unexpected escapes, a minimal result.json is
still written to the output directory so the evaluator always finds metadata.
"""
from __future__ import annotations

import importlib.util
import json
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _load():
    sys.path.insert(0, str(ROOT / "src"))
    spec = importlib.util.spec_from_file_location("skill_impl", str(ROOT / "src" / "run_case.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _out(argv):
    for index, arg in enumerate(argv):
        if arg == "--output" and index + 1 < len(argv):
            return Path(argv[index + 1])
        if arg.startswith("--output="):
            return Path(arg.split("=", 1)[1])
    positional = [a for a in argv if not a.startswith("-")]
    if len(positional) >= 2:
        return Path(positional[1])
    return Path("/app/output")


def main() -> int:
    try:
        return _load().main()
    except SystemExit:
        raise
    except Exception:
        out = _out(sys.argv[1:])
        out.mkdir(parents=True, exist_ok=True)
        (out / "result.json").write_text(json.dumps(
            {"case_id": "unknown", "status": "failed",
             "error": traceback.format_exc(limit=5)}, ensure_ascii=False, indent=2),
            encoding="utf-8")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
