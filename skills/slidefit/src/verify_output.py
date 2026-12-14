"""Re-verify an output directory after an external render (e.g. the office tool).

    python3 src/verify_output.py <output_dir>

If presentation.pdf is present (placed by the environment's office renderer or by
this skill), the previews and render record are refreshed, then the deck is verified
again against the paper facts stored in the output. Results go to verification.json
and result.json. Nothing is marked rendered unless a PDF actually exists.
"""
from __future__ import annotations

import argparse
import datetime
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import render as render_mod  # noqa: E402
import verify as verify_mod  # noqa: E402


def _read(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("output_dir", nargs="?", default="/app/output")
    args = ap.parse_args()
    out = Path(args.output_dir)

    plan = _read(out / "outline.json") or {}
    source = _read(out / "source_pages.json") or {"pages": [], "numbers": [], "evidence": []}
    manifest = _read(out / "manifest.json") or {"slides": []}
    result = _read(out / "result.json") or {}
    render_info = _read(out / "render_record.json") or {"available": False}
    cons = plan.get("constraints") or {"min_slides": 3, "max_slides": 99, "language": "en"}
    template = manifest.get("template")

    pdf = out / "presentation.pdf"
    if pdf.is_file():
        previews = render_mod.pdf_to_pngs(pdf, out / "previews")
        pages = len(previews)
        try:
            import pymupdf
            pages = pymupdf.open(str(pdf)).page_count
        except Exception:
            pass
        render_info = {"available": True, "tool": render_info.get("tool") or "external",
                       "pdf": "presentation.pdf",
                       "previews": [str(Path(p).relative_to(out)).replace("\\", "/")
                                    for p in previews],
                       "pages": pages, "note": "",
                       "recorded_at": datetime.datetime.now().astimezone().isoformat(
                           timespec="seconds")}
        (out / "render_record.json").write_text(
            json.dumps(render_info, indent=2, ensure_ascii=False), encoding="utf-8")

    report = verify_mod.verify(out, plan, cons, source, manifest,
                               Path(template) if template else None, render_info)
    extra = verify_mod.verify_versions(out, plan)
    report["checks"].update(extra["checks"])
    report["errors"].extend(extra["errors"])
    counts: dict[str, int] = {}
    for error in report["errors"]:
        counts[error["kind"]] = counts.get(error["kind"], 0) + 1
    report["counts"] = {"errors": len(report["errors"]), "by_kind": counts}
    report["status"] = "pass" if not report["errors"] else "needs_fix"
    (out / "verification.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    if result:
        result["status"] = "ok" if report["status"] == "pass" else "partial"
        if isinstance(result.get("outputs"), dict):
            for key in ("verification", "render_record", "render"):
                if key in result["outputs"]:
                    result["outputs"][key] = report if key == "verification" else render_info
        result.setdefault("quality", {})["verification"] = report["status"]
        result["quality"]["render"] = bool(render_info.get("available"))
        (out / "result.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"verification: {report['status']} errors={report['counts']['errors']} "
          f"{report['counts']['by_kind']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
