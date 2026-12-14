"""Further edit rounds / rollback / version listing on an existing output directory.

    python3 src/edit_deck.py <output_dir> [instructions.json]
    python3 src/edit_deck.py <output_dir> --rollback v002
    python3 src/edit_deck.py <output_dir> --list

Each applied edit rebuilds the deck on the original template, becomes a new snapshot
(versions/vNNN), and is written to changes.jsonl and diff.md. Rollback restores a
snapshot as the active deck and records itself as a new version; history is kept.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import edits as edits_mod      # noqa: E402
import render as render_mod    # noqa: E402
import run_case as run_mod     # noqa: E402
import verify as verify_mod    # noqa: E402
import versions as versions_mod  # noqa: E402
import template_profile  # noqa: E402


def _read(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def _merge(report: dict, extra: dict) -> dict:
    report["checks"].update(extra["checks"])
    report["errors"].extend(extra["errors"])
    counts: dict[str, int] = {}
    for error in report["errors"]:
        counts[error["kind"]] = counts.get(error["kind"], 0) + 1
    report["counts"] = {"errors": len(report["errors"]), "by_kind": counts}
    report["status"] = "pass" if not report["errors"] else "needs_fix"
    return report


def finalize(out: Path, plan: dict, source: dict, manifest: dict, template: Path | None,
             baseline_plan: dict, profile: dict | None = None) -> dict:
    render_info = render_mod.render(out / "presentation.pptx", out)
    render_info["recorded_at"] = __import__("datetime").datetime.now().astimezone().isoformat(
        timespec="seconds")
    (out / "render_record.json").write_text(
        json.dumps(render_info, indent=2, ensure_ascii=False), encoding="utf-8")
    cons = plan.get("constraints") or {"min_slides": 3, "max_slides": 99, "language": "en"}
    audit = run_mod.write_audit(out, plan, manifest, profile)
    (out / "audit.json").write_text(json.dumps(audit, indent=2, ensure_ascii=False),
                                     encoding="utf-8")
    (out / "audit.md").write_text(run_mod.render_audit_md(audit, plan), encoding="utf-8")
    diffs = versions_mod.write_diff(out, baseline_plan, plan, label="(v001 -> current)")
    (out / "diff.json").write_text(json.dumps(diffs, indent=2, ensure_ascii=False),
                                   encoding="utf-8")
    report = verify_mod.verify(out, plan, cons, source, manifest, template, render_info)
    report = _merge(report, verify_mod.verify_versions(out, plan))
    (out / "verification.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    result = _read(out / "result.json", {})
    if isinstance(result, dict):
        result["status"] = "ok" if report["status"] == "pass" else "partial"
        result.setdefault("quality", {})["verification"] = report["status"]
        result["quality"]["render"] = bool(render_info.get("available"))
        result["quality"]["versions"] = len(versions_mod.load_versions(out))
        if isinstance(result.get("outputs"), dict):
            values = {"verification": report, "render_record": render_info,
                      "versions": versions_mod.load_versions(out), "diff": diffs}
            for key in list(result["outputs"]):
                mapped = run_mod.FIELD_MAP.get(str(key).strip().lower())
                if mapped in values:
                    result["outputs"][key] = values[mapped]
        (out / "result.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description="Edit / rollback / list deck versions.")
    ap.add_argument("output_dir")
    ap.add_argument("instructions", nargs="?", default=None,
                    help="JSON file with edit instructions (list or {edits: [...]})")
    ap.add_argument("--rollback", default=None, help="restore a version, e.g. v002")
    ap.add_argument("--list", action="store_true", help="list versions and changes")
    args = ap.parse_args()

    out = Path(args.output_dir)
    versions = versions_mod.load_versions(out)
    if args.list:
        print(json.dumps({"versions": versions}, indent=2, ensure_ascii=False))
        return 0

    plan = _read(out / "outline.json")
    source = _read(out / "source_pages.json", {"pages": [], "numbers": [], "evidence": []})
    manifest = _read(out / "manifest.json", {"slides": []})
    if not plan:
        print("no outline.json in", out)
        return 2
    template = Path(manifest["template"]) if manifest.get("template") and \
        Path(manifest["template"]).is_file() else None
    deck = Path(manifest["starting_deck"]) if manifest.get("starting_deck") and \
        Path(manifest["starting_deck"]).is_file() else None
    profile = template_profile.load_report(out) or None

    if args.rollback:
        versions_mod.rollback(out, args.rollback)
        plan = _read(out / "outline.json")
        manifest = _read(out / "manifest.json", {"slides": []})
        print(f"rolled back to {args.rollback}")

    if args.instructions:
        path = Path(args.instructions)
        raw = _read(path, None)
        if raw is None:
            print("cannot read instructions:", path)
            return 2
        requested = edits_mod.load_edits({"edits": raw}, path.parent)
        change_records = []
        for edit in requested:
            record = edits_mod.apply(edit, plan, source)
            change_records.append(record)
            if record["status"] == "applied":
                manifest = run_mod.rebuild_and_update(plan, template, deck, out, source,
                                                       profile=profile)
                versions_mod.append_change(out, record)
                versions_mod.snapshot(out, label=f"edit: {record['action']}",
                                      note=record.get("note", ""), changes=[record])
            else:
                versions_mod.append_change(out, record)
        existing = _read(out / "edit_requests.json", [])
        existing.extend(requested)
        (out / "edit_requests.json").write_text(
            json.dumps(existing, indent=2, ensure_ascii=False), encoding="utf-8")
        for record in change_records:
            print(f"edit {record['id']} {record['action']} slide {record.get('slide')}: "
                  f"{record['status']} — {record.get('note')}")

    baseline_plan = _read(out / "versions" / versions[0]["version"] / "outline.json", plan) \
        if versions else plan
    report = finalize(out, plan, source, manifest, template, baseline_plan, profile)
    print(f"verification: {report['status']} errors={report['counts']['errors']} "
          f"{report['counts']['by_kind']} versions={len(versions_mod.load_versions(out))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
