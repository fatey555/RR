"""ARM entry point: rebuild the demo paper+template+edits, run the pipeline, print checks.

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

    code = subprocess.run([sys.executable, str(ROOT / "src" / "run_case.py"),
                           str(case_dir), str(out)],
                          env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}).returncode
    result_path = out / "result.json"
    if not result_path.is_file():
        print("no result.json was produced")
        return code or 1
    result = json.loads(result_path.read_text(encoding="utf-8"))
    verification = json.loads((out / "verification.json").read_text(encoding="utf-8"))
    outline = json.loads((out / "outline.json").read_text(encoding="utf-8"))
    versions = json.loads((out / "versions.json").read_text(encoding="utf-8"))
    changes = [json.loads(line) for line in (out / "changes.jsonl").read_text(
        encoding="utf-8").splitlines() if line.strip()]
    diff = json.loads((out / "diff.json").read_text(encoding="utf-8"))
    render = json.loads((out / "render_record.json").read_text(encoding="utf-8"))
    profile = json.loads((out / "template_report.json").read_text(encoding="utf-8"))
    audit = json.loads((out / "audit.json").read_text(encoding="utf-8"))

    summary = {
        "note": "paper, template and edits are synthetic: examples/make_demo_case.py",
        "status": result["status"],
        "quality": result["quality"],
        "template": {
            "size_in": profile.get("size_in"),
            "layouts": len(profile.get("layouts") or []),
            "theme_fonts": {k: v for k, v in (profile.get("theme") or {}).items()
                            if k in {"major_latin", "minor_latin", "major_ea", "minor_ea"}},
            "theme_colors": len((profile.get("theme") or {}).get("colors") or {}),
            "ladder": profile.get("ladder"),
            "content_box": profile.get("content_box"),
            "chosen": profile.get("chosen"),
            "fonts_found": profile.get("fonts_found"),
        },
        "slides": [{"index": s["index"], "kind": s["kind"], "title": s["title"],
                    "bullets": len(s["bullets"]), "sources": len(s["sources"]),
                    "has_image": bool(s["image"])} for s in outline["slides"]],
        "audit": [{"slide": s["slide"], "layout": s["layout"],
                   "fonts": s["font_sizes_pt"], "images": len(s["images"]),
                   "in_bounds": s["shapes_in_bounds"]} for s in audit["slides"]],
        "versions": [{"version": v["version"], "label": v["label"]} for v in versions],
        "changes": [{"id": c["id"], "action": c.get("action"), "slide": c.get("slide"),
                     "status": c["status"]} for c in changes],
        "diff_slides": [{"slide": d["slide"], "fields": d["changed_fields"]} for d in diff],
        "render": {"available": render.get("available"), "tool": render.get("tool"),
                   "pages": render.get("pages"), "previews": len(render.get("previews", []))},
        "verification": {"status": verification["status"], "checks": verification["checks"],
                         "errors": verification["counts"]},
    }
    (out / "metrics.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False),
                                      encoding="utf-8")
    print("\n== summary ==")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
