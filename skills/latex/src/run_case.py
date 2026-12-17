"""Diagnose, repair and (when possible) compile a LaTeX project.

    python src/run_case.py --input /input --output /app/output

Pipeline: read the sources and the .bib -> scan for everything that will break the
build, with file/line/root cause -> apply only the repairs that cannot corrupt the
document -> re-scan -> compile when an engine exists -> verify -> export.

Outputs
    main.tex              the repaired, editable source (same directory layout)
    diagnostics.json      every finding: file, line, kind, severity, root cause
    repairs.json          what was changed, before/after, and why; plus what was deferred
    build.json            engine, version, passes, parsed log errors, pdf availability
    verification.json    diagnostic completeness, repair effectiveness, content loss, build honesty
    result.json           contract-shaped answer plus status and uncertainty
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import time
import traceback
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import build as build_mod      # noqa: E402
import repair as repair_mod    # noqa: E402
import texscan                 # noqa: E402
import verify as verify_mod    # noqa: E402

BIB_ENTRY = re.compile(r"@(\w+)\s*\{\s*([^,\s]+)\s*,")
FIELD_MAP = {
    "source": "source", "tex": "source", "main_tex": "source", "manuscript": "source",
    "diagnostics": "diagnostics", "errors": "diagnostics", "issues": "diagnostics",
    "repairs": "repairs", "changes": "repairs", "fixes": "repairs",
    "build": "build", "compile": "build", "compilation": "build",
    "verification": "verification", "checks": "verification",
}
DEFAULT_FIELDS = ["source", "diagnostics", "repairs", "build", "verification"]


def log(message: str, sink: list[str]) -> None:
    line = f"[{time.strftime('%Y-%m-%dT%H:%M:%S')}] {message}"
    print(line)
    sink.append(line)


def load_case(input_dir: Path) -> dict:
    for name in ("case.json", "input.json", "task.json"):
        path = input_dir / name
        if path.is_file():
            try:
                return json.loads(path.read_text(encoding="utf-8-sig"))
            except json.JSONDecodeError as exc:
                return {"_case_error": f"{name} is not valid JSON: {exc}"}
    return {}


def find_sources(input_dir: Path, main_hint: str | None) -> tuple[dict[str, str], str | None]:
    """All .tex files, and which one is the main file."""
    sources: dict[str, str] = {}
    for path in sorted(input_dir.rglob("*.tex")):
        try:
            sources[path.relative_to(input_dir).as_posix()] = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            sources[path.relative_to(input_dir).as_posix()] = ""
    main = None
    if main_hint:
        for name in sources:
            if Path(name).name == Path(main_hint).name:
                main = name
                break
    if main is None:
        for name, content in sources.items():
            if "\\documentclass" in content:
                main = name
                break
    if main is None and sources:
        main = next(iter(sources))
    return sources, main


def bib_keys_of(input_dir: Path) -> tuple[set[str], str | None]:
    keys: set[str] = set()
    name = None
    for path in sorted(input_dir.rglob("*.bib")):
        try:
            text = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            continue
        keys.update(match.group(2) for match in BIB_ENTRY.finditer(text))
        name = name or path.name
    return keys, name


def contract_fields(case: dict) -> list[str]:
    contract = case.get("output_contract")
    if not contract:
        return []
    if isinstance(contract, dict):
        fields = contract.get("fields") or contract.get("required") or []
    elif isinstance(contract, list):
        fields = contract
    else:
        fields = []
    if isinstance(fields, dict):
        return list(fields)
    return [f if isinstance(f, str) else f.get("name", "") for f in fields if f]


def build_result(case, main, diagnostics, repairs, deferred, build, verification, artifacts):
    values = {
        "source": artifacts.get("source_content", ""),
        "diagnostics": diagnostics,
        "repairs": repairs,
        "build": build,
        "verification": verification,
    }
    FUZZY_HINTS = [
        (('source', 'tex', 'latex'), 'source'),
        (('diagnos', 'error', 'log', 'issue'), 'diagnostics'),
        (('repair', 'fix'), 'repairs'),
        (('build', 'compile', 'pdf'), 'build'),
        (('verif', 'check', 'validate'), 'verification'),
    ]

    requested = contract_fields(case) or DEFAULT_FIELDS
    outputs: dict[str, object] = {}
    unresolved: list[dict] = []
    for field in requested:
        key = FIELD_MAP.get(str(field).strip().lower())
        if key is None:
            low = str(field).strip().lower()
            for words, target in FUZZY_HINTS:
                if any(word in low for word in words):
                    key = target
                    break
        if key is None:
            outputs[field] = values
            unresolved.append({"field": field, "reason": "no resolver for this field name",
                               "fallback": "all resolved values"})
            continue
        outputs[field] = values[key]

    status = "ok"
    # A build is a core acceptance criterion, so not compiling cannot be reported as
    # a complete result even when every static check passes.
    if not build.get("attempted"):
        status = "partial"
    if verification["counts"]["errors"]:
        status = "partial"

    uncertainty = []
    if not build.get("attempted"):
        uncertainty.append({
            "kind": "compile_not_attempted",
            "detail": build.get("reason") or "未执行编译",
            "consequence": "编译通过只能由有 TeX 引擎的环境确认；本结果只保证静态诊断覆盖的问题已定位/修复",
        })
    if build.get("attempted") and build.get("errors"):
        uncertainty.append({"kind": "compile_errors_remain",
                            "detail": f"{len(build['errors'])} 条编译错误",
                            "errors": build["errors"][:5]})
    if deferred:
        uncertainty.append({
            "kind": "diagnostics_left_for_author",
            "detail": f"{len(deferred)} 类问题被刻意保留，未自动修复",
            "kinds": [d["kind"] for d in deferred],
        })
    if verification["counts"]["errors"]:
        uncertainty.append({"kind": "verification_errors",
                            "detail": f"{verification['counts']['errors']} 项检查未通过",
                            "by_kind": verification["counts"]["by_kind"]})

    return {
        "case_id": case.get("case_id") or case.get("id"),
        "status": status,
        "input": {"main": main},
        "outputs": outputs,
        "evidence": {
            "convention": "每条诊断带 file/line/kind/root_cause；每条修复带 before/after/理由；"
                          "编译记录引擎与轮次，未编译时明确说明",
            "diagnostics": len(diagnostics),
            "repaired": len(repairs),
            "by_kind": _counts(d["kind"] for d in diagnostics),
            "compiled": bool(build.get("attempted")),
        },
        "uncertainty": uncertainty,
        "unresolved_fields": unresolved,
        "quality": {
            "diagnostics": len(diagnostics),
            "repaired": len(repairs),
            "deferred_kinds": len(deferred),
            "compiled": bool(build.get("attempted")),
            "pdf_produced": bool(build.get("pdf")),
            "verification_status": verification["status"],
        },
        "artifacts": {k: v for k, v in artifacts.items() if k != "source_content"},
    }


def _counts(values) -> dict[str, int]:
    out: dict[str, int] = {}
    for value in values:
        out[value] = out.get(value, 0) + 1
    return dict(sorted(out.items()))


def main() -> int:
    ap = argparse.ArgumentParser(description="Diagnose, repair and compile a LaTeX project.")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--main", default=None, help="main .tex file name")
    ap.add_argument("--no-compile", action="store_true")
    args = ap.parse_args()

    input_dir = Path(args.input)
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    logs: list[str] = []
    started = time.time()

    case = load_case(input_dir)
    log(f"input={input_dir} output={output_dir}", logs)

    sources, main = find_sources(input_dir, args.main or case.get("main"))
    bib_keys, bib_name = bib_keys_of(input_dir)
    log(f"sources={list(sources)} main={main} bib={bib_name} bib_keys={len(bib_keys)}", logs)

    if not sources:
        result = {"case_id": case.get("case_id") or case.get("id"), "status": "failed",
                  "reason": "input 目录中没有 .tex 源文件",
                  "outputs": {}, "evidence": {}, "uncertainty": []}
        (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                                encoding="utf-8")
        (output_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
        log("FAILED: no .tex source", logs)
        return 0

    try:
        diagnostics_before = texscan.scan_project(sources, bib_keys, main)
    except Exception:
        diagnostics_before = []
        log("scanner crashed: " + traceback.format_exc(limit=3), logs)

    try:
        repaired, repairs, _deferred_unused = repair_mod.repair(sources, main)
    except Exception:
        repaired, repairs = dict(sources), []
        log("repairer crashed: " + traceback.format_exc(limit=3), logs)

    diagnostics_after = texscan.scan_project(repaired, bib_keys, main)
    deferred = repair_mod.deferred_by_kind(diagnostics_after)
    log(f"diagnostics: before={len(diagnostics_before)} after={len(diagnostics_after)} "
        f"repaired={len(repairs)} deferred_kinds={len(deferred)}", logs)

    # Write the editable project out, preserving the directory layout.
    for name, content in repaired.items():
        target = output_dir / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    for path in sorted(input_dir.rglob("*.bib")):
        shutil.copy2(path, output_dir / path.name)

    build_record: dict = {"attempted": False, "engine": None, "reason": "未请求编译",
                          "passes": 0, "errors": [], "warnings": [], "pdf": None}
    if not args.no_compile and main:
        build_record = build_mod.compile_project(output_dir, main)
        log(f"compile: attempted={build_record['attempted']} "
            f"engine={(build_record.get('engine') or {}).get('name')} "
            f"pdf={build_record.get('pdf')} errors={len(build_record.get('errors') or [])}", logs)

    verification = verify_mod.verify(sources, repaired, diagnostics_before, diagnostics_after,
                                     repairs, build_record, deferred)
    log(f"verification: {verification['status']} "
        f"(errors={verification['counts']['errors']})", logs)

    (output_dir / "diagnostics.json").write_text(
        json.dumps(diagnostics_before, indent=2, ensure_ascii=False), encoding="utf-8")
    (output_dir / "repairs.json").write_text(json.dumps({
        "applied": repairs, "deferred": deferred,
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    (output_dir / "build.json").write_text(json.dumps(build_record, indent=2, ensure_ascii=False),
                                           encoding="utf-8")
    (output_dir / "verification.json").write_text(
        json.dumps(verification, indent=2, ensure_ascii=False), encoding="utf-8")

    artifacts = {
        "source": main or "main.tex",
        "source_content": repaired.get(main, "") if main else "",
        "diagnostics": "diagnostics.json", "repairs": "repairs.json",
        "build": "build.json", "verification": "verification.json",
    }
    result = build_result(case, main, diagnostics_before, repairs, deferred, build_record,
                          verification, artifacts)
    result["run"] = {"command": "python src/run_case.py --input <case> --output <out>",
                     "seconds": round(time.time() - started, 2)}
    (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                            encoding="utf-8")
    log(f"done in {round(time.time() - started, 2)}s status={result['status']}", logs)
    (output_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
