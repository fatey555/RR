"""Check the diagnostics, the repairs and the claim about compilation.

What is worth verifying here is not "did it print something" but:

  * ``diagnostic_incomplete`` — a finding without file, line, kind, message and root
    cause is not actionable, which is the whole point of the scanner;
  * ``repair_not_effective`` — a repair was logged but re-scanning still finds that
    fault, so the log is describing work that did not happen;
  * ``repair_unrecorded`` — the repaired text differs from the original but no repair
    explains the difference;
  * ``content_lost`` — repair dropped text that was not a repaired fragment;
  * ``compile_claim_without_engine`` — the result claims a build without an engine;
  * ``compile_failed`` — an engine ran and the log still has errors.
"""
from __future__ import annotations

import re

WORD = re.compile(r"[A-Za-z]{3,}")
COMMAND = re.compile(r"\\[A-Za-z]+\*?(?:\[[^\]]*\])?(?:\{[^{}]*\})?")
COMMENT = re.compile(r"(?<!\\)%.*")


def _words(text: str) -> dict[str, int]:
    """Prose words only: commands and comments are not content, and a repair that
    removes a duplicate ``\\usepackage`` must not look like lost text."""
    prose = COMMAND.sub(" ", COMMENT.sub("", text))
    counts: dict[str, int] = {}
    for word in WORD.findall(prose):
        counts[word] = counts.get(word, 0) + 1
    return counts


def verify(original: dict[str, str], repaired: dict[str, str], diagnostics_before: list[dict],
           diagnostics_after: list[dict], repairs: list[dict], build: dict,
           deferred: list[dict]) -> dict:
    errors: list[dict] = []
    warnings: list[dict] = []

    for diagnostic in diagnostics_before:
        missing = [field for field in ("file", "line", "kind", "message", "root_cause")
                   if not diagnostic.get(field) and diagnostic.get(field) != 0]
        if missing:
            errors.append({"kind": "diagnostic_incomplete", "owner":
                           f"{diagnostic.get('file')}:{diagnostic.get('line')}",
                           "detail": f"诊断缺少字段：{missing}"})

    repaired_kinds = {r["kind"] for r in repairs}
    remaining_kinds = {d["kind"] for d in diagnostics_after}
    for kind in repaired_kinds:
        if kind in remaining_kinds:
            errors.append({"kind": "repair_not_effective", "owner": kind,
                           "detail": f"{kind} 已记录修复，但重新扫描仍然存在"})

    changed_files = [name for name in original if original[name] != repaired.get(name)]
    if changed_files and not repairs:
        errors.append({"kind": "repair_unrecorded", "owner": ", ".join(changed_files),
                       "detail": "源码有改动但没有修复记录"})
    if repairs and not changed_files:
        errors.append({"kind": "repair_unrecorded", "owner": "all",
                       "detail": "有修复记录但源码未变"})

    for name in changed_files:
        before = _words(original[name])
        after = _words(repaired[name])
        lost = [w for w in before if after.get(w, 0) < before[w]]
        if lost:
            errors.append({"kind": "content_lost", "owner": name,
                           "detail": f"修复后丢失了正文词：{sorted(lost)[:8]}"})

    if build.get("attempted") and not build.get("engine"):
        errors.append({"kind": "compile_claim_without_engine", "owner": "build",
                       "detail": "声称执行了编译但没有记录引擎"})
    if build.get("attempted") and build.get("errors"):
        errors.append({"kind": "compile_failed", "owner": "build",
                       "detail": f"编译仍有 {len(build['errors'])} 条错误"})
    if not build.get("attempted"):
        warnings.append({"kind": "compile_not_attempted",
                         "detail": build.get("reason") or "未执行编译"})

    counts: dict[str, int] = {}
    for error in errors:
        counts[error["kind"]] = counts.get(error["kind"], 0) + 1

    return {
        "status": "pass" if not errors else "needs_fix",
        "diagnostics_before": len(diagnostics_before),
        "diagnostics_after": len(diagnostics_after),
        "repaired": len(repairs),
        "deferred": len(deferred),
        "compiled": bool(build.get("attempted")),
        "errors": errors,
        "warnings": warnings,
        "counts": {"errors": len(errors), "by_kind": counts, "warnings": len(warnings)},
    }
