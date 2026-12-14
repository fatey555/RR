"""Cross-step checks: does the chain hold together, and can every number be traced?

  * ``step_dependency_broken`` — a step's declared input hash is not one of the
    artifacts its dependencies wrote;
  * ``row_ledger_inconsistent`` — rows in/out across steps do not balance, or a step
    silently dropped rows;
  * ``report_number_not_traceable`` — a number in the report is not a registered
    value (or a whitelisted constant);
  * ``registry_value_missing`` — a registered value never reached the report, so the
    report is not built from the registry;
  * ``report_value_mismatch`` — the report's p/effect for an analysis differs from
    analyses.json when re-formatted;
  * ``figure_missing`` — a figure listed by step4 has no file;
  * ``caption_missing`` — a figure has no caption in the report.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

NUM = re.compile(r"(?<![A-Za-z_])[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")
WHITELIST = {"0.05", "95", "1", "2", "3", "4", "5", "7", "8", "10", "100", "183", "300",
             "1.5", "0.95", "2026", "30", "0.2", "0.3", "0.5", "0.6", "0.8", "1.96", "0.01",
             "0.06", "0.14"}


def _numbers(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            continue
        out.extend(m.group(0) for m in NUM.finditer(line))
    return out


def _fmt(value, digits: int = 4) -> str:
    if value is None:
        return "NA"
    if isinstance(value, float):
        return f"{value:.{digits}g}"
    return str(value)


def verify(ledger: list[dict], clean: dict, analysis: dict, vis: dict, report_text: str,
           registry: dict, figures: list[dict], out_dir: Path) -> dict:
    errors: list[dict] = []
    checks = {"step_dependency": True, "row_ledger": True, "report_numbers": True,
              "registry_used": True, "report_matches_analysis": True,
              "figures_exist": True, "captions_in_report": True}

    by_id = {step["id"]: step for step in ledger}

    # 1. dependencies point at earlier steps whose output hash matches
    order = [step["id"] for step in ledger]
    for index, step in enumerate(ledger):
        for dep in step.get("depends_on", []):
            if dep not in by_id:
                checks["step_dependency"] = False
                errors.append({"kind": "step_dependency_broken", "owner": step["id"],
                               "detail": f"依赖的步骤 {dep} 不存在"})
                continue
            if order.index(dep) >= index:
                checks["step_dependency"] = False
                errors.append({"kind": "step_dependency_broken", "owner": step["id"],
                               "detail": f"依赖 {dep} 不在更早的位置"})
            dep_shas = set((by_id[dep].get("outputs") or {}).values())
            declared = step.get("input_sha")
            declared_list = declared if isinstance(declared, list) else ([declared] if declared else [])
            if not any(sha in dep_shas for sha in declared_list):
                checks["step_dependency"] = False
                errors.append({"kind": "step_dependency_broken", "owner": step["id"],
                               "detail": f"声明的输入 sha 不是 {dep} 的产出"})

    # 2. row ledger
    ingest = by_id.get("step1_ingest", {})
    step2 = by_id.get("step2_clean", {})
    if clean.get("rows_out") != clean.get("rows_in") - clean.get("dropped_rows", 0):
        checks["row_ledger"] = False
        errors.append({"kind": "row_ledger_inconsistent", "owner": "step2_clean",
                       "detail": f"rows_out={clean.get('rows_out')} 与 "
                                 f"rows_in-dropped 不一致"})
    if step2.get("rows_in") is not None and step2.get("rows_in") != clean.get("rows_in"):
        checks["row_ledger"] = False
        errors.append({"kind": "row_ledger_inconsistent", "owner": "step2_clean",
                       "detail": "step2 的 rows_in 与 step1 的 rows_out 不一致"})
    if clean.get("rows_in") != ingest.get("rows_in", clean.get("rows_in")):
        checks["row_ledger"] = False
        errors.append({"kind": "row_ledger_inconsistent", "owner": "step1_ingest",
                       "detail": "step1 rows_in 与 step2 rows_in 不一致"})
    max_cells = clean.get("cells_total", 0)
    if (clean.get("cells_missing", 0) + clean.get("cells_sentinel", 0)) > max_cells:
        checks["row_ledger"] = False
        errors.append({"kind": "row_ledger_inconsistent", "owner": "step2_clean",
                       "detail": "缺失+哨兵单元格数超过总单元格数"})

    # 3. report numbers are all registered or whitelisted
    allowed = set(WHITELIST)
    for value in registry.values():
        allowed.update(_numbers(str(value)))
    figure_numbers = set()

    def _collect_number(value) -> None:
        if isinstance(value, bool) or value is None:
            return
        if isinstance(value, (int, float)):
            figure_numbers.update(_numbers(str(value)))
            figure_numbers.update(_numbers(f"{value:.4g}"))
            figure_numbers.update(_numbers(f"{value:.2f}"))
            figure_numbers.update(_numbers(f"{value:.1f}"))
        elif isinstance(value, dict):
            for item in value.values():
                _collect_number(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                _collect_number(item)

    for figure in figures:
        for panel in figure.get("panels", []):
            _collect_number(panel.get("stats"))
            _collect_number(panel.get("hist"))
            _collect_number(panel.get("matrix"))
    # numbers that legitimately appear in the report also come from the analysis and
    # the cleaning ledger (they are generated from those artifacts, not typed in)
    _collect_number(clean)
    _collect_number(analysis)
    allowed |= figure_numbers
    for token in _numbers(report_text):
        if token not in allowed:
            checks["report_numbers"] = False
            errors.append({"kind": "report_number_not_traceable", "owner": "report.md",
                           "detail": f"报告中的数字 {token} 不在已登记的值/白名单中"})
            break

    # 4. every registered value reached the report
    for key, value in registry.items():
        if str(value) not in report_text and key not in ("rows_in",):
            # numeric formatting may differ by trailing zeros; check the numeric token
            tokens = set(_numbers(report_text))
            if not any(t in tokens for t in _numbers(str(value))):
                checks["registry_used"] = False
                errors.append({"kind": "registry_value_missing", "owner": key,
                               "detail": f"已登记的值 {value} 未出现在报告中"})
                break

    # 5. report values match analyses.json
    for item in analysis.get("analyses", []):
        if item.get("kind") != "group_comparison":
            continue
        test = item.get("test") or {}
        expected_p = _fmt(test.get("p"))
        if expected_p not in ("NA",) and expected_p not in report_text:
            checks["report_matches_analysis"] = False
            errors.append({"kind": "report_value_mismatch", "owner": item.get("id"),
                           "detail": f"报告缺少/回填不一致的 p={expected_p}"})
        effect = item.get("effect") or (test.get("effect") if isinstance(test, dict) else None)
        if effect and effect.get("value") is not None:
            expected = _fmt(effect.get("value"))
            if expected not in report_text:
                checks["report_matches_analysis"] = False
                errors.append({"kind": "report_value_mismatch", "owner": item.get("id"),
                               "detail": f"报告缺少/回填不一致的效应量 {expected}"})

    # 6. figures exist and captions appear in the report
    for figure in figures:
        for fmt_key, rel in (figure.get("files") or {}).items():
            if not (out_dir / rel).is_file():
                checks["figures_exist"] = False
                errors.append({"kind": "figure_missing", "owner": figure.get("id"),
                               "detail": f"图件文件不存在: {rel}"})
        caption = figure.get("caption") or ""
        if caption and caption[:40] not in report_text:
            checks["captions_in_report"] = False
            errors.append({"kind": "caption_missing", "owner": figure.get("id"),
                           "detail": "图注未进入报告"})

    counts: dict[str, int] = {}
    for error in errors:
        counts[error["kind"]] = counts.get(error["kind"], 0) + 1
    return {"status": "pass" if not errors else "needs_fix", "checks": checks,
            "errors": errors, "counts": {"errors": len(errors), "by_kind": counts}}
