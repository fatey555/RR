"""Run a statistics analysis that a reader can reproduce from the output alone.

    python3 src/run_case.py --input /input --output /app/output

Pipeline: load table(s) (CSV/TSV or SQLite) -> profile columns and missing/duplicates
-> build the analysis plan from the data shape (grouped comparisons, correlations, or
regression) -> test assumptions -> choose the test -> compute effect sizes and
intervals -> interpret with guards -> re-run every test to check the p-value ->
export.

Outputs (all text)
    result.json         contract fields + status + uncertainty
    analyses.json       every comparison: n, assumptions, test, effect, intervals, post-hoc
    descriptive.json    per-column summary, missing counts, duplicates
    interpretation.md   guarded sentences for a researcher
    verification.json   machine checks on the statistics
    provenance.json     inputs, versions, seed, decisions
    plan.json           what was analysed and why
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
import traceback
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import analyze as analyze_mod     # noqa: E402
import datasets as ds            # noqa: E402
import interpret as interpret_mod  # noqa: E402
import stats_core as sc          # noqa: E402
import verify as verify_mod      # noqa: E402

FIELD_MAP = {
    "analyses": "analyses", "results": "analyses", "statistics": "analyses", "tests": "analyses",
    "inference": "analyses", "descriptive": "descriptive", "summary": "descriptive",
    "interpretation": "interpretation", "report": "interpretation", "conclusions": "interpretation",
    "verification": "verification", "checks": "verification",
    "provenance": "provenance", "plan": "plan",
}
DEFAULT_FIELDS = ["analyses", "interpretation", "verification"]

FUZZY_HINTS = [
    (('analys', 'stat', 'test', 'result'), 'analyses'),
    (('descript', 'summary'), 'descriptive'),
    (('interpret', 'report', 'summary'), 'interpretation'),
    (('verif', 'check', 'validate'), 'verification'),
    (('prov',), 'provenance'),
    (('plan', 'request'), 'plan'),
]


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


def read_task_text(input_dir: Path) -> str:
    for name in ("task.md", "README.md", "workorder.md"):
        path = input_dir / name
        if path.is_file():
            return path.read_text(encoding="utf-8-sig")
    return ""


def recompute_p(analysis: dict, records: list[dict], profiles: dict | None = None) -> float | None:
    """Re-run the same test on the same complete cases; compare p with the report."""
    profiles = profiles or {}
    outcome = analysis.get("outcome")
    group_by = analysis.get("group")
    if not outcome or not group_by:
        return None
    pairs = []
    for record in records:
        g = record.get(group_by)
        if ds._is_missing(g):
            continue
        value = ds.numeric_value(record, outcome, profiles.get(outcome, {}))
        if value is None:
            continue
        pairs.append((str(g).strip(), value))
    names = sorted({g for g, _ in pairs})
    groups = [[v for gg, v in pairs if gg == name] for name in names]
    if len(groups) < 2:
        return None
    test_name = (analysis.get("test") or {}).get("test")
    try:
        if test_name == "student_t":
            return sc.student_t(groups[0], groups[1]).get("p")
        if test_name == "welch_t":
            return sc.welch_t(groups[0], groups[1]).get("p")
        if test_name == "mann_whitney_u":
            return sc.mann_whitney(groups[0], groups[1]).get("p")
        if test_name == "anova":
            return sc.anova(groups).get("p")
        if test_name == "welch_anova":
            return analyze_mod.welch_anova(groups).get("p")
        if test_name == "kruskal_wallis":
            return sc.kruskal(groups).get("p")
    except Exception:
        return None
    return None


def descriptive_block(loaded: dict) -> dict:
    out = {}
    for entry in loaded["datasets"]:
        profiles = entry["profile"]
        block = {"n_rows": entry["n_rows"], "columns": entry["columns"],
                 "duplicates": {k: entry["duplicates"][k]
                                for k in ("n_groups", "n_rows_in_groups", "n_redundant_rows")},
                 "fields": {}}
        for name, prof in profiles.items():
            item = {"kind": prof["kind"], "n_missing": prof["n_missing"],
                    "missing_rate": prof["missing_rate"], "n_unique": prof["n_unique"],
                    "n_present": prof["n_present"]}
            if prof["numeric"] and prof["values"]:
                item["descriptive"] = sc.descriptive(prof["values"])
            else:
                values = ds.unique_values(entry["_records"], name)
                item["levels"] = values[:12]
            block["fields"][name] = item
        out[entry["name"]] = block
    return out


def render_interpretation(statements: list[dict]) -> str:
    lines = ["# 统计分析与结果解读", "",
             "> 下列每句都绑定其统计量；统计显著不等同于实际重要性，置信区间描述估计精度而非个体范围。", ""]
    for statement in statements:
        lines.append(f"- {statement.get('text')}")
    lines += ["", "## 方法与限制", "",
              "- 检验按数据分布与方差选择：正态且方差齐 → Student t / ANOVA；方差不齐 → Welch；"
              "偏态 → Mann-Whitney / Kruskal-Wallis。",
              "- 多组两两比较与相关矩阵的 p 值经 Holm 校正。",
              "- 效应量给出点估计与 95% 置信区间（bootstrap 固定随机种子）。",
              "- 缺失值按可用完整观测处理，各组样本量见 analyses.json；未做任何填补。",
              "- 相关与回归只描述关联，不构成因果结论。"]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="Statistical analysis with reproducible evidence.")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    args = ap.parse_args()

    input_dir = Path(args.input)
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    logs: list[str] = []
    started = time.time()

    case = load_case(input_dir)
    task_text = read_task_text(input_dir)
    log(f"input={input_dir} output={output_dir}", logs)

    try:
        loaded = ds.load_all(input_dir)
    except Exception:
        loaded = {"datasets": [], "warnings": ["loader crashed"], "primary": None, "records": {}}
        log("loader crashed: " + traceback.format_exc(limit=3), logs)

    if not loaded["datasets"]:
        result = {"case_id": case.get("case_id") or case.get("id"), "status": "failed",
                  "reason": "输入目录中没有可读取的数据表或 SQLite 数据库",
                  "outputs": {}, "evidence": {}, "uncertainty": []}
        (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                                encoding="utf-8")
        (output_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
        log("FAILED: no data", logs)
        return 0

    log(f"datasets: {[(d['name'], d['n_rows']) for d in loaded['datasets']]}", logs)
    if not sc.HAVE_SCIPY:
        log("scipy/numpy 不可用：推断统计无法计算，仅输出描述统计", logs)

    descriptive = descriptive_block(loaded)
    plan = analyze_mod.build_plan(loaded, case, task_text)
    log(f"analyses: {len(plan['analyses'])}", logs)

    statements = interpret_mod.interpret(plan)

    # re-run every test and remember its p for the verifier
    recomputed: dict[str, float | None] = {}
    records_by_name = {entry["name"]: entry["_records"] for entry in loaded["datasets"]}
    profiles_by_name = {entry["name"]: entry["profile"] for entry in loaded["datasets"]}
    for analysis in plan["analyses"]:
        if analysis.get("kind") == "group_comparison" and analysis.get("status") == "tested":
            recomputed[analysis["id"]] = recompute_p(
                analysis, records_by_name.get(analysis.get("dataset"), []),
                profiles_by_name.get(analysis.get("dataset"), {}))
        elif analysis.get("kind") == "group_comparison":
            recomputed[analysis["id"]] = None

    duplicates_reported = all("duplicates" in d for d in loaded["datasets"])
    verification = verify_mod.verify(plan, statements, recomputed, loaded, duplicates_reported)
    log(f"verification: {verification['status']} errors={verification['counts']['errors']}", logs)

    # snapshot the raw inputs (text only in the bundle; copied as-is at runtime)
    raw_dir = output_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    for path in sorted(input_dir.rglob("*")):
        if path.is_file() and path.suffix.lower() in {".csv", ".tsv", ".txt", ".db", ".sqlite",
                                                      ".sqlite3", ".json", ".md"}:
            target = raw_dir / path.name
            if not target.exists():
                shutil.copy2(path, target)

    (output_dir / "plan.json").write_text(json.dumps(plan, indent=2, ensure_ascii=False),
                                          encoding="utf-8")
    (output_dir / "analyses.json").write_text(json.dumps(plan["analyses"], indent=2,
                                                         ensure_ascii=False), encoding="utf-8")
    (output_dir / "descriptive.json").write_text(json.dumps(descriptive, indent=2,
                                                           ensure_ascii=False), encoding="utf-8")
    (output_dir / "interpretation.md").write_text(render_interpretation(statements),
                                                  encoding="utf-8")
    (output_dir / "verification.json").write_text(json.dumps(verification, indent=2,
                                                             ensure_ascii=False), encoding="utf-8")

    provenance = {
        "inputs": [{"name": d["name"], "source": d["source"], "table": d.get("table"),
                    "n_rows": d["n_rows"], "n_cols": len(d["columns"]),
                    "duplicates": d["duplicates"]["n_redundant_rows"],
                    "missing_by_column": {k: v["n_missing"] for k, v in d["profile"].items()}}
                   for d in loaded["datasets"]],
        "request": plan["request"],
        "python": sys.version.split()[0],
        "numpy": getattr(sc.np, "__version__", None) if sc.HAVE_SCIPY else None,
        "scipy": getattr(sc.sps, "__version__", None) if sc.HAVE_SCIPY else None,
        "seed": sc.SEED,
        "alpha": sc.ALPHA,
        "skill": "statkit 1.0.0",
        "command": "python3 src/run_case.py --input <case> --output <out>",
    }
    (output_dir / "provenance.json").write_text(json.dumps(provenance, indent=2,
                                                            ensure_ascii=False), encoding="utf-8")

    uncertainty = []
    for entry in loaded["datasets"]:
        missing_cols = {k: v["n_missing"] for k, v in entry["profile"].items() if v["n_missing"]}
        if missing_cols:
            uncertainty.append({"kind": "missing_values",
                                "detail": f"{entry['name']} 存在缺失值，按可用观测分析，未填补",
                                "dataset": entry["name"], "by_column": missing_cols})
        if entry["duplicates"]["n_redundant_rows"]:
            uncertainty.append({"kind": "duplicate_rows",
                                "detail": f"{entry['name']} 有 {entry['duplicates']['n_redundant_rows']} "
                                          f"行完全重复，已报告但未自动删除",
                                "dataset": entry["name"]})
    not_tested = [a["id"] for a in plan["analyses"] if a.get("status") == "not_testable"]
    if not_tested:
        uncertainty.append({"kind": "not_testable", "detail": "样本不足未检验", "ids": not_tested})
    failed_method = [a["id"] for a in plan["analyses"]
                     if a.get("kind") == "group_comparison" and a.get("status") == "tested"
                     and not (a.get("assumption", {}).get("variance") or {}).get("available", True)]
    if failed_method:
        uncertainty.append({"kind": "assumption_test_unavailable",
                            "detail": "部分方差齐性检验不可用（scipy 缺失）", "ids": failed_method})
    if plan["analyses"] and all(a.get("kind") == "group_comparison" and a.get("status") == "tested"
                                for a in plan["analyses"]):
        pass
    if not sc.HAVE_SCIPY:
        uncertainty.append({"kind": "inference_unavailable",
                            "detail": "scipy/numpy 不可用，仅完成描述统计"})
    if not verification["checks"].get("method_matched", True):
        uncertainty.append({"kind": "method_check_failed", "detail": "检验方法与假设不一致"})

    values = {
        "analyses": plan["analyses"],
        "descriptive": descriptive,
        "interpretation": {"statements": statements,
                           "markdown": render_interpretation(statements)},
        "verification": verification,
        "provenance": provenance,
        "plan": {"request": plan["request"], "notes": plan["notes"],
                 "ids": [a.get("id") for a in plan["analyses"]]},
    }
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
    if not plan["analyses"]:
        status = "failed" if not sc.HAVE_SCIPY else "partial"
    if verification["counts"]["errors"]:
        status = "partial"

    result = {
        "case_id": case.get("case_id") or case.get("id"),
        "status": status,
        "dataset": {"primary": loaded["primary"],
                    "names": [d["name"] for d in loaded["datasets"]]},
        "outputs": outputs,
        "evidence": {
            "convention": "每个检验带 n、假设检验、检验统计量、p、效应量与 95% 置信区间；"
                          "p 值经重算复核",
            "analyses": len(plan["analyses"]),
            "tested": sum(1 for a in plan["analyses"] if a.get("status") == "tested"),
            "verification_checks": verification["checks"],
        },
        "uncertainty": uncertainty,
        "unresolved_fields": unresolved,
        "quality": {
            "datasets": len(loaded["datasets"]),
            "analyses": len(plan["analyses"]),
            "tested": sum(1 for a in plan["analyses"] if a.get("status") == "tested"),
            "verification_status": verification["status"],
        },
        "artifacts": {
            "analyses": "analyses.json", "descriptive": "descriptive.json",
            "interpretation": "interpretation.md", "verification": "verification.json",
            "provenance": "provenance.json", "plan": "plan.json",
        },
        "run": {"command": "python3 src/run_case.py --input <case> --output <out>",
                "seconds": round(time.time() - started, 2)},
    }
    (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                            encoding="utf-8")
    log(f"done in {round(time.time() - started, 2)}s status={status}", logs)
    (output_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
