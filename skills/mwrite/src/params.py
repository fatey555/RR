"""Collapse harvested facts into one parameter table, with conflicts surfaced.

Two facts with the same meaning but different spellings ("lr", "learning_rate",
"train.learning_rate") collapse to one row. Two facts that disagree about the
same parameter are **not** silently resolved: both values are kept, the row is
marked ``conflict``, and the draft has to mention the disagreement instead of
picking the one that reads better.
"""
from __future__ import annotations

import re
from collections import defaultdict

# Every spelling that means the same parameter, mapped to one canonical key.
SYNONYMS = {
    "lr": "learning_rate",
    "learning-rate": "learning_rate",
    "learningrate": "learning_rate",
    "learning_rate": "learning_rate",
    "bs": "batch_size",
    "batch-size": "batch_size",
    "batchsize": "batch_size",
    "batch_size": "batch_size",
    "num_epochs": "epochs",
    "n_epochs": "epochs",
    "epoch": "epochs",
    "epochs": "epochs",
    "seed": "random_seed",
    "random_seed": "random_seed",
    "manual_seed": "random_seed",
    "random_state": "random_seed",
    "optim": "optimizer",
    "optimizer": "optimizer",
    "opt": "optimizer",
    "model": "model_name",
    "arch": "model_name",
    "architecture": "model_name",
    "dataset": "dataset_name",
    "data": "dataset_name",
    "version": "dataset_version",
    "hardware": "hardware",
    "gpu": "hardware",
    "device": "hardware",
    "repeats": "repeats",
    "n_seeds": "repeats",
    "runs": "repeats",
    "trials": "repeats",
    "wall_time": "wall_time",
    "total_time": "wall_time",
}

# Display metadata for the rows a reader scans first.
DISPLAY = {
    "learning_rate": ("学习率", "训练"),
    "batch_size": ("批大小", "训练"),
    "epochs": ("训练轮数", "训练"),
    "optimizer": ("优化器", "训练"),
    "random_seed": ("随机种子", "环境"),
    "model_name": ("模型", "方法"),
    "dataset_name": ("数据集", "数据"),
    "dataset_version": ("数据集版本", "数据"),
    "dataset_size": ("数据规模", "数据"),
    "split_ratio": ("划分比例", "数据"),
    "hardware": ("硬件", "环境"),
    "repeats": ("重复次数", "评测"),
    "wall_time": ("运行时长", "环境"),
}

NUMERIC = re.compile(r"^-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?$")


def canonical(key: str) -> str:
    """Map a dotted config key onto a canonical parameter name.

    A known leaf name collapses to its canonical parameter, so "lr", "train.lr"
    and "learning_rate" are one row. An *unknown* leaf keeps its full dotted path:
    "model.name" and "experiment.name" are different parameters that merely share
    a leaf, and collapsing them would report a conflict that does not exist.
    """
    tail = key.split(".")[-1]
    tail = tail.split("[")[0]
    tail = re.sub(r"[^a-z0-9_\-]", "", tail.lower())
    if tail in SYNONYMS:
        return SYNONYMS[tail]
    if "learning" in tail and "rate" in tail:
        return "learning_rate"
    if "batch" in tail:
        return "batch_size"
    if "epoch" in tail:
        return "epochs"
    if "seed" in tail:
        return "random_seed"
    if tail.startswith("metric"):
        return tail
    if tail.startswith("version"):
        return tail
    if tail in {"dataset", "corpus", "benchmark"}:
        return "dataset_name"
    if "split" in tail:
        return "split_ratio"
    # Unknown leaf: keep the path so two different parents never merge.
    full = re.sub(r"[^a-z0-9_.\-]", "", str(key).lower())
    return full or tail


def _normalise_value(value: str) -> str:
    text = str(value).strip().strip("'\"")
    if NUMERIC.match(text):
        # Long integers are identifiers (seeds, dataset hashes), not quantities:
        # float() would turn 20260501 into 2.02605e+07 in the prose.
        if re.fullmatch(r"-?\d+", text) and len(text.lstrip("-")) >= 6:
            return text
        try:
            return f"{float(text):g}"
        except ValueError:
            return text
    return text.lower()


def build_table(facts: list[dict]) -> dict:
    """Return {rows, conflicts, by_key} for the parameter table."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for fact in facts:
        groups[canonical(fact["key"])].append(fact)

    rows: list[dict] = []
    conflicts: list[dict] = []
    by_key: dict[str, dict] = {}

    for key, group in sorted(groups.items()):
        # Ignore facts whose value is empty or a placeholder.
        usable = [f for f in group if str(f["value"]).strip() not in {"", "none", "null", "~"}]
        if not usable:
            continue
        values = {}
        for fact in usable:
            values.setdefault(_normalise_value(fact["value"]), []).append(fact)

        unit = next((f.get("unit") for f in usable if f.get("unit")), None)
        label, scope = DISPLAY.get(key, (key, "其他"))
        sources = [
            {"file": f["source"]["file"], "line": f["source"]["line"],
             "kind": f["source"]["kind"], "quote": f["source"]["quote"]}
            for f in usable
        ]

        # One value that merely qualifies another ("demo-thermal" vs
        # "demo-thermal-v3") is the base name and its qualified form, not a
        # disagreement: keep the more specific spelling.
        if len(values) == 2:
            small, large = sorted(values, key=len)
            if small and small in large:
                values = {large: values[small] + values[large]}

        if len(values) == 1:
            facts_for_value = next(iter(values.values()))
            # Display the spelling the material used, so "A100" does not become "a100".
            row = {
                "parameter": key, "label": label, "scope": scope,
                "value": facts_for_value[0]["value"], "unit": unit,
                "status": "single", "sources": sources[:6],
                "source_kinds": sorted({f["source"]["kind"] for f in usable}),
            }
        elif key.startswith("metric"):
            # A metric logged several times (loss at epoch 1 and epoch 30) is a
            # series of observations, not a disagreement about a setting.
            observed = [facts_for_value[0]["value"] for facts_for_value in values.values()]
            row = {
                "parameter": key, "label": label, "scope": scope,
                "value": "; ".join(observed), "unit": unit,
                "status": "observed", "sources": sources[:6],
                "source_kinds": sorted({f["source"]["kind"] for f in usable}),
            }
        else:
            display = "; ".join(facts_for_value[0]["value"]
                                for facts_for_value in values.values())
            row = {
                "parameter": key, "label": label, "scope": scope,
                "value": display, "unit": unit,
                "status": "conflict",
                "conflict_values": {facts_for_value[0]["value"]: [f["source"] for f in facts_for_value][:3]
                                    for facts_for_value in values.values()},
                "sources": sources[:6],
                "source_kinds": sorted({f["source"]["kind"] for f in usable}),
            }
            conflicts.append({
                "parameter": key,
                "values": {facts_for_value[0]["value"]:
                           [{"file": f["source"]["file"], "line": f["source"]["line"]}
                            for f in facts_for_value][:4]
                           for facts_for_value in values.values()},
                "note": "same parameter carries different values in different materials; "
                        "the draft reports both and asks the author to confirm",
            })
        rows.append(row)
        by_key[key] = row

    return {"rows": rows, "conflicts": conflicts, "by_key": by_key}


def to_markdown(table: dict) -> str:
    lines = [
        "# 参数表",
        "",
        "| 参数 | 取值 | 单位 | 作用域 | 来源 | 一致性 |",
        "|---|---|---|---|---|---|",
    ]
    for row in table["rows"]:
        sources = ", ".join(
            f"`{s['file']}:{s['line']}`" for s in row["sources"][:3]
        ) or "—"
        status = "多处冲突" if row["status"] == "conflict" else "一致"
        lines.append(f"| {row['label']} (`{row['parameter']}`) | {row['value']} | "
                     f"{row['unit'] or '—'} | {row['scope']} | {sources} | {status} |")
    if table["conflicts"]:
        lines += ["", "## 冲突项（需作者确认）", ""]
        for conflict in table["conflicts"]:
            rendered = "; ".join(
                f"{value} ← " + ", ".join(f"`{s['file']}:{s['line']}`" for s in sources)
                for value, sources in conflict["values"].items()
            )
            lines.append(f"- `{conflict['parameter']}`: {rendered}")
    return "\n".join(lines) + "\n"


def to_csv(table: dict) -> str:
    import csv
    import io
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["parameter", "label", "value", "unit", "scope", "status",
                     "sources", "source_kinds"])
    for row in table["rows"]:
        writer.writerow([
            row["parameter"], row["label"], row["value"], row["unit"] or "",
            row["scope"], row["status"],
            "; ".join(f"{s['file']}:{s['line']}" for s in row["sources"]),
            "; ".join(row["source_kinds"]),
        ])
    return buffer.getvalue()
