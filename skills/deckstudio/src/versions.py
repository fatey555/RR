"""Version store for the deck: snapshots, per-page diffs and rollback.

A version is a copy of the editable source at a point in time (PPTX + outline +
manifest + evidence map). ``versions.json`` is the ordered history, ``changes.jsonl``
is the edit log (what changed, on which slide, why, and whether it was applied), and
``diff.md`` is the human-readable per-page difference between the first version and
the current one. Rollback restores a version's files and records itself as a new
version, so the history is never rewritten.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import shutil
from pathlib import Path

SNAPSHOT_FILES = ("presentation.pptx", "outline.json", "manifest.json", "evidence_map.json")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _now() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def load_versions(out_dir: Path) -> list[dict]:
    path = out_dir / "versions.json"
    if path.is_file():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return []
    return []


def write_versions(out_dir: Path, versions: list[dict]) -> None:
    (out_dir / "versions.json").write_text(
        json.dumps(versions, indent=2, ensure_ascii=False), encoding="utf-8")


def append_change(out_dir: Path, record: dict) -> None:
    path = out_dir / "changes.jsonl"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def snapshot(out_dir: Path, label: str, note: str = "", changes: list[dict] | None = None) -> dict:
    versions = load_versions(out_dir)
    number = len(versions) + 1
    name = f"v{number:03d}"
    folder = out_dir / "versions" / name
    folder.mkdir(parents=True, exist_ok=True)
    files = []
    for filename in SNAPSHOT_FILES:
        source = out_dir / filename
        if source.is_file():
            shutil.copy2(source, folder / filename)
            files.append(filename)
    entry = {"version": name, "label": label, "note": note, "created_at": _now(),
             "files": files, "changes": changes or [],
             "presentation_sha256": sha256(folder / "presentation.pptx")
             if (folder / "presentation.pptx").is_file() else None}
    versions.append(entry)
    write_versions(out_dir, versions)
    return entry


def frame(plan: dict) -> dict[int, dict]:
    """Per-slide fields that matter for a diff."""
    out = {}
    for slide in plan.get("slides", []):
        out.setdefault(int(slide["index"]), {
            "title": slide.get("title", ""), "bullets": slide.get("bullets", []),
            "notes": slide.get("notes", ""), "image": slide.get("image"),
            "sources": len(slide.get("sources") or [])})
    return out


def diff_plans(old: dict, new: dict) -> list[dict]:
    a, b = frame(old), frame(new)
    out = []
    for index in sorted(set(a) | set(b)):
        left, right = a.get(index), b.get(index)
        changed: list[str] = []
        if left is None or right is None:
            changed = ["slide"]
        else:
            for field in ("title", "bullets", "notes", "image", "sources"):
                if left.get(field) != right.get(field):
                    changed.append(field)
        if changed:
            out.append({"slide": index, "changed_fields": changed,
                        "before": left, "after": right})
    return out


def write_diff(out_dir: Path, old: dict, new: dict, label: str = "") -> list[dict]:
    diffs = diff_plans(old, new)
    lines = [f"# 逐页 diff {label}".strip(), "",
             f"生成时间：{_now()}", ""]
    if not diffs:
        lines.append("两个版本在所有页面的标题、要点、备注、配图与证据数上一致。")
    for item in diffs:
        slide = item["slide"]
        lines.append(f"## slide {slide}")
        lines.append("")
        lines.append("changed fields: " + ", ".join(item["changed_fields"]))
        before, after = item.get("before") or {}, item.get("after") or {}
        if "title" in item["changed_fields"]:
            lines.append(f"- title: {before.get('title')!r} -> {after.get('title')!r}")
        if "bullets" in item["changed_fields"]:
            lines.append(f"- bullets: {len(before.get('bullets') or [])} -> "
                         f"{len(after.get('bullets') or [])}")
            for bullet in (before.get("bullets") or []):
                if bullet not in (after.get("bullets") or []):
                    lines.append(f"  - removed: {bullet[:110]}")
            for bullet in (after.get("bullets") or []):
                if bullet not in (before.get("bullets") or []):
                    lines.append(f"  + added: {bullet[:110]}")
        if "notes" in item["changed_fields"]:
            lines.append(f"- notes: {before.get('notes', '')[:80]!r} -> "
                         f"{after.get('notes', '')[:80]!r}")
        if "image" in item["changed_fields"]:
            lines.append(f"- image: {before.get('image')} -> {after.get('image')}")
        if "sources" in item["changed_fields"]:
            lines.append(f"- sources: {before.get('sources')} -> {after.get('sources')}")
        lines.append("")
    (out_dir / "diff.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return diffs


def rollback(out_dir: Path, target_version: str) -> dict:
    versions = load_versions(out_dir)
    target = next((v for v in versions if v["version"] == target_version), None)
    if target is None:
        raise ValueError(f"version {target_version} not found")
    folder = out_dir / "versions" / target_version
    restored = []
    for filename in SNAPSHOT_FILES:
        source = folder / filename
        if source.is_file():
            shutil.copy2(source, out_dir / filename)
            restored.append(filename)
    previous = versions[-1]["version"] if versions else None
    record = {"id": f"rollback-{target_version}", "action": "rollback",
              "status": "applied", "slide": None,
              "instruction": f"rollback to {target_version}",
              "from": previous, "to": target_version,
              "note": "restored snapshot files; history kept"}
    append_change(out_dir, record)
    entry = snapshot(out_dir, label=f"rollback to {target_version}",
                     note=f"restored {restored}", changes=[record])
    return {"record": record, "entry": entry}
