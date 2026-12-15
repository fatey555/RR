#!/usr/bin/env python3
"""Root entry point: export_artwork.py <requirements.json> <figure_script.py> <output_dir>

The implementation lives in src/export_artwork.py. This wrapper lets the script be
called from the Skill root with the documented three arguments (or with no arguments:
it then discovers the requirement JSON and the figure script under /input and writes
to /app/output).
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _load():
    target = ROOT / "src" / "export_artwork.py"
    sys.path.insert(0, str(ROOT / "src"))
    spec = importlib.util.spec_from_file_location("figexport_impl", str(target))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    module = _load()
    return module.main(sys.argv[1:])


if __name__ == "__main__":
    raise SystemExit(main())
