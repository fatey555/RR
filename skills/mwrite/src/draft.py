"""Compose the Methods and Experiments section from harvested facts only.

The generator never types a value. Every number in the output is interpolated from
a parameter-table row that carries its file and line, and every sentence records
which rows it used. A group with no backing facts is written as an explicit
"materials do not report this" sentence and appears in the confirmation list —
never as a plausible-looking default.

That constraint is what makes the section checkable: :mod:`verify` can take the
draft, extract every numeric token, and prove each one came from a source.
"""
from __future__ import annotations


def _cites(rows: list[dict]) -> str:
    """Citations for a set of rows, de-duplicated so one line is cited once."""
    seen = []
    for row in rows:
        for src in row.get("sources") or []:
            tag = f"〔{src['file']}:{src['line']}〕"
            if tag not in seen:
                seen.append(tag)
    return "".join(seen)


def _cite(row: dict) -> str:
    return _cites([row])


def _clause(row: dict, template: str) -> str:
    return template.format(value=row["value"], unit=f" {row['unit']}" if row.get("unit") else "")


class Drafter:
    def __init__(self, table: dict, elements: dict):
        self.table = table
        self.by_key = table["by_key"]
        self.elements = elements
        self.claims: list[dict] = []
        self._counter = 0

    def _row(self, key: str) -> dict | None:
        row = self.by_key.get(key)
        if row is None:
            return None
        if row["status"] == "conflict":
            return row
        return row

    def _sentence(self, text: str, rows: list[dict]) -> str:
        self._counter += 1
        self.claims.append({
            "claim_id": f"c{self._counter:03d}",
            "text": text,
            "facts": [
                {"parameter": row["parameter"], "value": row["value"],
                 "sources": [{"file": s["file"], "line": s["line"]} for s in row["sources"][:3]]}
                for row in rows if row
            ],
        })
        return text

    def _conflict_sentence(self, row: dict) -> str:
        parts = []
        for value, sources in row.get("conflict_values", {}).items():
            rendered = "、".join(f"〔{s['file']}:{s['line']}〕" for s in sources)
            parts.append(f"`{value}`（{rendered}）")
        text = (f"{row['label']}在材料中出现了不一致的取值：" + "；".join(parts)
                + "，此处并列报出，需作者确认采用哪一个。")
        return self._sentence(text, [row])

    def _missing(self, label: str) -> str:
        return f"材料未报告{label}，需作者补充后方可复现。"

    # ------------------------------------------------------------------ groups
    def setup(self) -> list[str]:
        out = []
        rows = []
        clauses = []

        row = self._row("hardware")
        if row and row["status"] != "conflict":
            clauses.append(_clause(row, "实验在 {value} 上完成"))
            rows.append(row)
        elif row:
            out.append(self._conflict_sentence(row))

        row = self._row("random_seed")
        if row and row["status"] != "conflict":
            clauses.append(_clause(row, "随机种子取 {value}"))
            rows.append(row)
        elif row:
            out.append(self._conflict_sentence(row))

        row = self._row("repeats")
        if row and row["status"] != "conflict":
            clauses.append(_clause(row, "每组设置重复 {value} 次"))
            rows.append(row)
        elif row:
            out.append(self._conflict_sentence(row))

        versions = [v for v in self.by_key if v.startswith("version")]
        for key in sorted(versions)[:4]:
            row = self.by_key[key]
            name = key.split(".")[-1]
            clauses.append(_clause(row, f"{name} 版本为 {{value}}"))
            rows.append(row)

        if clauses:
            text = "，".join(clauses) + "。"
            citations = _cites(rows)
            out.append(self._sentence(text[:-1] + citations + "。", rows))
        for label, key in (("硬件", "hardware"), ("随机种子", "random_seed"), ("重复次数", "repeats")):
            if key not in self.by_key:
                out.append(self._missing(label))
        return out

    def data(self) -> list[str]:
        out, rows, clauses = [], [], []
        for key, template in (
            ("dataset_name", "实验使用 {value} 数据集"),
            ("dataset_version", "版本为 {value}"),
            ("dataset_size", "{value} 个样本"),
            ("split_ratio", "按 {value} 划分"),
        ):
            row = self._row(key)
            if row is None:
                continue
            if row["status"] == "conflict":
                out.append(self._conflict_sentence(row))
                continue
            clauses.append(_clause(row, template))
            rows.append(row)
        if clauses:
            citations = _cites(rows)
            out.append(self._sentence("，".join(clauses) + citations + "。", rows))
        for label, key in (("数据集名称", "dataset_name"), ("数据集版本", "dataset_version"),
                           ("数据规模", "dataset_size"), ("划分比例", "split_ratio")):
            if key not in self.by_key:
                out.append(self._missing(label))
        return out

    def parameters(self) -> list[str]:
        out, rows, clauses = [], [], []
        for key, template in (
            ("optimizer", "优化器 {value}"),
            ("learning_rate", "学习率 {value}"),
            ("batch_size", "批大小 {value}"),
            ("epochs", "训练 {value} 轮"),
        ):
            row = self._row(key)
            if row is None:
                continue
            if row["status"] == "conflict":
                out.append(self._conflict_sentence(row))
                continue
            clauses.append(_clause(row, template))
            rows.append(row)
        if clauses:
            citations = _cites(rows)
            out.append(self._sentence("训练设置为：" + "，".join(clauses) + citations + "。", rows))
        for label, key in (("学习率", "learning_rate"), ("批大小", "batch_size"),
                           ("训练轮数", "epochs"), ("优化器", "optimizer")):
            if key not in self.by_key:
                out.append(self._missing(label))
        return out

    def baselines(self) -> list[str]:
        out, rows, clauses = [], [], []
        for key, template in (("baseline_name", "对照基线为 {value}"),
                              ("budget_condition", "对照条件为 {value}"),
                              ("metric", "评价指标为 {value}")):
            row = self._row(key)
            if row is None:
                hits = [k for k in self.by_key if k.startswith(key)]
                if hits:
                    row = self.by_key[hits[0]]
            if row is None:
                continue
            if row["status"] == "conflict":
                out.append(self._conflict_sentence(row))
                continue
            clauses.append(_clause(row, template))
            rows.append(row)
        if clauses:
            citations = _cites(rows)
            out.append(self._sentence("，".join(clauses) + citations + "。", rows))
        for label, key in (("基线对象", "baseline_name"), ("基线运行条件", "budget_condition")):
            if not any(k == key or k.startswith(key) for k in self.by_key):
                out.append(self._missing(label))
        return out

    def reproducibility(self) -> list[str]:
        out, rows = [], []
        row = self._row("run_command")
        if row and row["status"] != "conflict":
            out.append(self._sentence(f"复现入口命令为 `{row['value']}`{_cite(row)}。", [row]))
            rows.append(row)
        else:
            out.append(self._missing("复现命令"))
        return out

    def limitations(self) -> list[str]:
        hits = [k for k in self.by_key if "limitation" in k or "caveat" in k]
        if not hits:
            return [self._missing("限制条件与失效场景")]
        out, rows = [], []
        for key in sorted(hits)[:3]:
            row = self.by_key[key]
            out.append(self._sentence(f"限制：{row['value']}{_cite(row)}", [row]))
            rows.append(row)
        return out


def compose(table: dict, elements: dict, title: str = "") -> dict:
    drafter = Drafter(table, elements)
    sections = [
        ("实验设置", drafter.setup()),
        ("数据集与划分", drafter.data()),
        ("训练参数", drafter.parameters()),
        ("对照实验", drafter.baselines()),
        ("复现方式", drafter.reproducibility()),
        ("限制与失效场景", drafter.limitations()),
    ]

    lines = []
    if title:
        lines.append(f"# {title}")
        lines.append("")
    lines.append("> 本草稿由材料事实生成：每个数值后标注来源（文件:行）。"
                 "材料未报告的要素以“材料未报告”显式标出，未作任何补写。")
    lines.append("")
    for index, (heading, paragraphs) in enumerate(sections, start=1):
        lines.append(f"## {index}. {heading}")
        lines.append("")
        if not paragraphs:
            lines.append("材料未提供该部分所需事实。")
            lines.append("")
            continue
        for paragraph in paragraphs:
            lines.append(paragraph)
            lines.append("")

    gaps = elements.get("gaps", [])
    if gaps:
        lines.append("## 待确认清单")
        lines.append("")
        lines.append("| 分组 | 要素 | 需要作者回答的问题 |")
        lines.append("|---|---|---|")
        for gap in gaps:
            lines.append(f"| {gap['group_label']} | {gap['element_label']} | {gap['question']} |")
        lines.append("")

    return {
        "markdown": "\n".join(lines).rstrip() + "\n",
        "claims": drafter.claims,
        "sections": [{"heading": heading, "paragraphs": paragraphs}
                     for heading, paragraphs in sections],
    }
