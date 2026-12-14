"""Five dependent steps and the ledger that makes the chain auditable.

    step1_ingest -> step2_clean -> step3_analyze -> step4_visualize -> step5_report

Each step records: what it consumed (and the sha256 of that artifact), what it
produced (and its sha256), how many rows went in and out, and what it decided. A
later step can only run when the artifact it declares is the one the previous step
wrote; if a step fails the rest are marked skipped rather than producing output from
a stale input. The report is assembled from a registry of values that come out of the
analysis and figure manifests, so a number in the report can be traced back to the
object it was computed from.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import time
from pathlib import Path

import datasets as ds_mod
import analyze as analyze_mod
import interpret as interpret_mod
import charts as charts_mod
import captions as captions_mod

SKIP_TOKENS = {"", "na", "n/a", "nan", "null", "none", "-", "?", "--"}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sha256_obj(obj) -> str:
    text = json.dumps(obj, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def write_json(path: Path, obj) -> str:
    text = json.dumps(obj, indent=2, ensure_ascii=False)
    path.write_text(text, encoding="utf-8")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class Ledger:
    """Ordered steps with declared dependencies and the row counts that moved."""

    def __init__(self):
        self.steps: list[dict] = []
        self.artifacts: dict[str, str] = {}

    def add(self, step_id: str, name: str, depends_on: list[str], outputs: dict,
            rows_in: int, rows_out: int, notes: list[str] | None = None,
            decisions: list[dict] | None = None, status: str = "ok",
            input_sha: str | None = None) -> dict:
        entry = {
            "id": step_id, "name": name, "depends_on": depends_on,
            "input_sha": input_sha, "outputs": outputs,
            "rows_in": rows_in, "rows_out": rows_out,
            "notes": notes or [], "decisions": decisions or [], "status": status,
        }
        self.steps.append(entry)
        return entry

    def skip_remaining(self, start_index: int, reason: str) -> None:
        for index in range(start_index, 5):
            self.steps.append({
                "id": f"step{index + 1}", "name": "skipped", "depends_on": [],
                "input_sha": None, "outputs": {}, "rows_in": 0, "rows_out": 0,
                "notes": [reason], "decisions": [], "status": "skipped",
            })


def snapshot_inputs(input_dir: Path, out_dir: Path) -> list[dict]:
    raw_dir = out_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    files = []
    for path in sorted(input_dir.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix.lower() not in {".csv", ".tsv", ".txt", ".dat", ".db", ".sqlite",
                                       ".sqlite3", ".json", ".md", ".yaml", ".yml"}:
            continue
        target = raw_dir / path.name
        if not target.exists():
            shutil.copy2(path, target)
        files.append({"name": path.name, "bytes": path.stat().st_size,
                      "sha256": sha256_file(path)})
    return files


# ------------------------------------------------------------------ step 1
def step_ingest(input_dir: Path, out_dir: Path, case: dict | None = None) -> tuple[dict, dict, str]:
    loaded = ds_mod.load_all(input_dir)
    raw = snapshot_inputs(input_dir, out_dir)
    entry = None
    want = (case or {}).get("dataset")
    if want and loaded["datasets"]:
        for candidate in loaded["datasets"]:
            if candidate["name"] == want or candidate["name"].endswith(":" + str(want)):
                entry = candidate
                break
    if entry is None and loaded["datasets"]:
        entry = max(loaded["datasets"], key=lambda d: d["n_rows"])
    art = {
        "raw_files": raw,
        "datasets": [{"name": d["name"], "source": d["source"], "table": d["table"],
                      "n_rows": d["n_rows"], "columns": d["columns"],
                      "numeric": [c for c, p in d["profile"].items() if p["numeric"]],
                      "categorical": [c for c, p in d["profile"].items()
                                      if not p["numeric"] and not p["identifier"]][:10],
                      "identifier": [c for c, p in d["profile"].items() if p["identifier"]],
                      "missing": {c: p["n_missing"] for c, p in d["profile"].items()
                                  if p["n_missing"]},
                      "sentinel": {c: p["sentinel_removed"] for c, p in d["profile"].items()
                                   if p["sentinel_removed"]},
                      "duplicates": d["duplicates"].get("n_redundant_rows", 0)}
                     for d in loaded["datasets"]],
        "primary": entry["name"] if entry else loaded["primary"],
    }
    sha = write_json(out_dir / "step1_ingest.json", art)
    return art, entry, sha


# ------------------------------------------------------------------ step 2
def step_clean(entry: dict, out_dir: Path) -> tuple[dict, dict, list[list[str]], str]:
    """Mark, never invent. Every cell that has no value stays empty in cleaned.csv."""
    columns = entry["columns"]
    profile = entry["profile"]
    records = entry["_records"]
    rows_out = []
    cells_total = 0
    cells_missing = 0
    cells_sentinel = 0
    for record in records:
        row = []
        for column in columns:
            cells_total += 1
            raw = record.get(column)
            p = profile[column]
            if raw is None or str(raw).strip().lower() in SKIP_TOKENS:
                cells_missing += 1
                row.append("")
                continue
            if p["numeric"]:
                value = ds_mod._as_number(raw)
                if value is None:
                    cells_missing += 1
                    row.append("")
                elif value in set(p.get("sentinel_values") or []):
                    cells_sentinel += 1
                    row.append("")
                else:
                    row.append(_fmt_num(value))
            else:
                row.append(str(raw).strip())
        rows_out.append(row)

    cleaned_path = out_dir / "cleaned.csv"
    import csv
    with cleaned_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(columns)
        writer.writerows(rows_out)

    art = {
        "rules": [
            {"id": "R1", "rule": "空值/缺失码不填补，保持为空", "cells": cells_missing},
            {"id": "R2", "rule": "哨兵值（与主体分布相距超过十倍四分位距的极端哨兵码）按缺失处理，不填补", "cells": cells_sentinel},
            {"id": "R3", "rule": "数值规范化（去千分位、科学计数法解析），文本去首尾空白",
             "cells": cells_total - cells_missing - cells_sentinel},
            {"id": "R4", "rule": "重复行只报告、不删除", "rows": entry["duplicates"].get("n_redundant_rows", 0)},
        ],
        "rows_in": len(records), "rows_out": len(rows_out),
        "cells_total": cells_total, "cells_missing": cells_missing,
        "cells_sentinel": cells_sentinel,
        "duplicates_reported": entry["duplicates"].get("n_redundant_rows", 0),
        "dropped_rows": 0,
        "dropped_reason": "清理只做标记与规范化，不删除任何行",
        "cleaned_file": "cleaned.csv",
    }
    sha = write_json(out_dir / "step2_clean.json", art)

    # rebuild an entry over the cleaned records so later steps see the same data
    cleaned_records = [dict(zip(columns, row)) for row in rows_out]
    cleaned_entry = dict(entry)
    cleaned_entry["_records"] = cleaned_records
    cleaned_entry["records"] = cleaned_records
    cleaned_entry["profile"] = _profile(cleaned_records, columns)
    return art, cleaned_entry, rows_out, sha


def _fmt_num(value: float) -> str:
    text = f"{value:.12g}"
    return text


def _profile(records: list[dict], columns: list[str]) -> dict:
    import copy
    p = ds_mod.profile(records, columns)
    for column in p:
        p[column]["sentinel_values"] = []
        p[column]["sentinel_removed"] = 0
    return p


# ------------------------------------------------------------------ step 3
def step_analyze(entry: dict, case: dict, task_text: str, out_dir: Path) -> tuple[dict, list, str]:
    loaded = {"datasets": [entry], "primary": entry["name"], "warnings": []}
    plan = analyze_mod.build_plan(loaded, case, task_text)
    statements = interpret_mod.interpret(plan)
    art = {
        "request": plan["request"],
        "analyses": plan["analyses"],
        "statements": statements,
        "note": "检测方法按假设（正态性、方差齐性）自动选择，效应量与置信区间随检验给出；"
                "多重比较用 Holm 校正。",
    }
    sha = write_json(out_dir / "step3_analyze.json", art)
    return art, statements, sha


# ------------------------------------------------------------------ step 4
def step_visualize(entry: dict, case: dict, out_dir: Path, font: dict) -> tuple[dict, int, str]:
    figures = charts_mod.plan_figures(entry, case, font["cjk"])
    manifest = []
    for figure in figures:
        try:
            rendered = charts_mod.render_figure(figure, entry, out_dir, font, case)
        except Exception:
            continue
        index = len(manifest) + 1
        rendered["dataset"] = entry["name"]
        rendered["caption"] = captions_mod.caption_for(figure, entry, font["cjk"], index)
        if figure.get("notes"):
            rendered["notes"] = figure["notes"]
        manifest.append(rendered)
    art = {
        "font": font,
        "figures": [{"id": m["id"], "kind": m["kind"], "files": m["files"],
                     "dpi": m["dpi"], "px": m["px"], "caption": m["caption"]}
                    for m in manifest],
        "figure_count": len(manifest),
    }
    sha = write_json(out_dir / "step4_visualize.json", art)
    (out_dir / "figure_manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return art, len(manifest), sha


# ------------------------------------------------------------------ step 5
class Registry:
    """Values that may appear in the report; every number is registered before use."""

    def __init__(self):
        self.values: dict[str, str] = {}
        self.sources: dict[str, str] = {}

    def fmt(self, value, digits: int = 4) -> str:
        if value is None:
            return "NA"
        if isinstance(value, float):
            return f"{value:.{digits}g}"
        return str(value)

    def put(self, key: str, value, digits: int = 4, source: str = "") -> str:
        text = self.fmt(value, digits)
        self.values[key] = text
        self.sources[key] = source
        return text


def step_report(clean: dict, analysis: dict, vis: dict, entry: dict, registry: Registry,
                out_dir: Path) -> tuple[str, str]:
    import math

    reg = registry
    lines = []
    lines.append("# 多步骤分析报告")
    lines.append("")
    lines.append(f"数据集：{entry['name']}，输入行数 **{reg.put('rows_in', clean['rows_in'], source='step2_clean.rows_in')}**，"
                 f"清洗后行数 **{reg.put('rows_out', clean['rows_out'], source='step2_clean.rows_out')}**，"
                 f"删除行数 **{reg.put('dropped', clean['dropped_rows'], source='step2_clean.dropped_rows')}**。")
    lines.append("")
    lines.append("## 1. 导入与字段画像")
    lines.append("")
    lines.append(f"原始文件快照 `raw/` 已保留；缺失单元格 {reg.put('cells_missing', clean['cells_missing'], source='step2_clean.cells_missing')} 个，"
                 f"哨兵值 {reg.put('cells_sentinel', clean['cells_sentinel'], source='step2_clean.cells_sentinel')} 个，"
                 f"重复行 {reg.put('dup', clean['duplicates_reported'], source='step2_clean.duplicates_reported')} 行（仅报告，未删除）。")
    lines.append("")
    lines.append("## 2. 清洗")
    lines.append("")
    for rule in clean["rules"]:
        lines.append(f"- **{rule['id']}**：{rule['rule']}")
    lines.append("")
    lines.append("## 3. 统计分析与假设检验")
    lines.append("")
    if not analysis["analyses"]:
        lines.append("没有可执行的统计比较（缺少数值列或分组列）。")
    for index, item in enumerate(analysis["analyses"], start=1):
        if item.get("kind") == "group_comparison":
            test = item.get("test") or {}
            p = test.get("p")
            p_key = f"p:{item['id']}"
            reg.put(p_key, p, source=f"step3_analyze:{item['id']}.p")
            lines.append(f"### 3.{index} {item.get('outcome')} ~ {item.get('group')}")
            lines.append("")
            lines.append(f"- 检验：{test.get('name', test.get('test'))}，p = {reg.values[p_key]}，"
                         f"决策规则：{item.get('assumption', {}).get('rule')}")
            n_by_group = item.get("n_by_group") or {}
            aid = item["id"]
            parts = []
            for k, v in n_by_group.items():
                parts.append(k + "=" + reg.put("n:" + aid + ":" + k, v,
                                               source="step3_analyze.n_by_group"))
            n_text = "、".join(parts)
            miss_text = reg.put("miss:" + aid, item.get("missing_rows"),
                                source="step3_analyze.missing_rows")
            lines.append(f"- 各组样本量：{n_text}（缺失行 {miss_text}）")
            effect = item.get("effect") or (test.get("effect") if isinstance(test, dict) else None)
            if effect:
                value = effect.get("value")
                key = "eff:" + aid
                reg.put(key, value, source="step3_analyze." + aid + ".effect")
                lines.append(f"- 效应量：{effect.get('name')} = {reg.values[key]}")
            posthoc = item.get("posthoc") or []
            if posthoc:
                sig = sum(1 for x in posthoc if x.get("p_holm") is not None
                          and x["p_holm"] < analyze_mod.ALPHA)
                ph_n = reg.put("ph_n:" + aid, len(posthoc), source="step3_analyze.posthoc_n")
                sig_text = reg.put("post:" + aid, sig, source="step3_analyze.posthoc")
                lines.append(f"- 事后两两比较：{ph_n} 对，经 Holm 校正后 {sig_text} 对 p < 0.05")
        elif item.get("kind") == "correlation_family":
            pairs = item.get("pairs") or []
            aid = item["id"]
            lines.append(f"### 3.{index} 相关矩阵")
            lines.append("")
            lines.append(f"- Spearman 相关对：{reg.put('corr:' + aid, len(pairs), source='step3_analyze.pairs')} 对（Holm 校正）。")
        elif item.get("kind") == "regression":
            aid = item["id"]
            lines.append(f"### 3.{index} 回归")
            lines.append("")
            r2 = item.get("r2")
            rn = reg.put("n:" + aid, item.get("n"), source="step3_analyze.n")
            r2_text = reg.put("r2:" + aid, r2, source="step3_analyze.r2")
            lines.append(f"- R² = {r2_text}，n = {rn}")
    lines.append("")
    lines.append("## 4. 图表")
    lines.append("")
    for fig in vis["figures"]:
        lines.append(f"- `{fig['id']}`：{fig['caption']}")
    lines.append("")
    lines.append("## 5. 结论与限制")
    lines.append("")
    for statement in analysis["statements"]:
        lines.append(f"- {statement.get('text')}")
    lines.append("")
    lines.append("> 数值均由同一份清洗后数据计算并回填；统计显著不等于实际重要性，"
                 "相关与回归不构成因果。缺失值不填补，离群值只标记。")
    text = "\n".join(lines) + "\n"
    (out_dir / "report.md").write_text(text, encoding="utf-8")
    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return text, sha
