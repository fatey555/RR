---
name: multistep
description: "Run a scientific analysis as a five-step chain — ingest, clean, analyse, visualise, report — and keep every step auditable: each step records the sha256 of what it consumed and produced, its row counts and its decisions in pipeline.json; cleaning marks missing/sentinel cells and never imputes or silently drops rows; the statistics choose the test from normality/variance checks and report effect sizes with confidence intervals and Holm-corrected post-hoc; the figures carry a manifest tying every mark to the data; and the report is assembled from a registry of values so every number can be traced back to the analysis object it came from. Reads CSV/TSV and SQLite. Use when a case supplies raw tables and asks for an end-to-end analysis with a report. Trigger on: 多步骤, 工作流, 流水线, 端到端分析, 报告生成, 数字回填, 编排, pipeline, multi-step, workflow, end-to-end analysis, report, reproducible analysis."
whenToUse: "The input is one or more raw tables (CSV/TSV or SQLite) and the task asks to go from the raw data through cleaning, statistics and figures to a report that can be rerun and checked."
---

# multistep — 多步骤数据分析，从原始表到可复核的报告

把一次分析拆成**五个有依赖的步骤**并留下台账：
`导入 → 清洗 → 分析 → 可视化 → 报告`。每一步都记录它消费和产出的 sha256、行数与决策；
报告只允许使用登记过的数值。

核心立场：**数字只能来自上游产物，不能手写进报告。** 报告里的每个数字都先在 registry 里登记，
再回填；校验器检查报告里的数字全部可追溯、每步哈希对得上、行数不平即报错。

## 何时用

- 给一批原始表 + 一句需求，要求端到端产出清洗表、统计、图和报告
- 需要每一步的行数变化、口径和决策都可追溯
- 需要报告数字与结果表/图同源、可回算

不适用：需要人工交互式来回确认的探索式分析、统计方法创新、论文写作。

## 调用方式

```bash
python3 run_case.py --input /input --output /app/output
# 或：python3 src/run_case.py --input /input --output /app/output
```

| 产出 | 内容 |
|---|---|
| `pipeline.json` | 五步台账：依赖、输入/输出 sha256、行数、决策 |
| `cleaned.csv` | 清洗后的表（缺失/哨兵为空，不填补、不删行） |
| `step1_ingest.json` / `step2_clean.json` | 字段画像、缺失/哨兵/重复计数、清洗规则 |
| `step3_analyze.json` | 假设检验、检验选择规则、效应量与区间、事后两两（Holm） |
| `figure_manifest.json` + `figures/*.png|pdf|svg` | 图与图元素清单 |
| `report.md` | 报告（数字全部由 registry 回填） |
| `step5_report.json` | 报告用到的数值 registry 及来源 |
| `verification.json` | 流水线 7 项 + 图件 9 项检查 |
| `result.json` | 契约字段 + `status` + `uncertainty` |

**依赖：matplotlib + numpy + scipy + pillow**（`scientific-python` 提供）。

## 五步与依赖

| 步骤 | 做了什么 | 记录 |
|---|---|---|
| step1 导入 | CSV/TSV/SQLite 读入、原始快照、字段画像（类型、缺失、哨兵、重复、标识列） | 输入文件 sha256 |
| step2 清洗 | 缺失/哨兵保持为空（不填补）、数值规范化、重复只报告不删除 | 每类规则命中格数、rows_in/out、dropped=0 |
| step3 分析 | 正态性+方差齐性→选检验；效应量与 95% CI；事后两两 Holm | 每个检验的选择规则与 p |
| step4 可视化 | 按结构选图型；300 dpi PNG + PDF + SVG；图元素清单 | 每张图的文件与统计量 |
| step5 报告 | 只从 registry 取值回填；附限制与不确定性 | 报告 sha256 + registry 来源 |

依赖关系写入 `pipeline.json`；下游步骤声明的 `input_sha` 必须是上游步骤的产出之一。

## 跨步校验（9 项）

| 检查 | 违反时的错误 |
|---|---|
| 步骤依赖与哈希 | `step_dependency_broken` |
| 行数台账 | `row_ledger_inconsistent` |
| 报告数字可追溯 | `report_number_not_traceable` |
| registry 值落地 | `registry_value_missing` |
| 报告值=分析值 | `report_value_mismatch` |
| 图件存在 | `figure_missing` |
| 图注进报告 | `caption_missing` |

图件另有 9 项检查（元素与数据一致、坐标轴、配色对比度、字号、DPI、标目、图型、文件、图注 n）。

## 异常处理

| 情况 | 行为 |
|---|---|
| 没有数据表/数据库 | `status: "failed"`，退出码 2 |
| 某步失败 | 记录 traceback，该步 `failed`，后续步骤标记 `skipped`，不基于旧输入产出 |
| 缺失/哨兵 | 只标记不填补，`uncertainty` 列明 |
| 重复行 | 只报告不删除 |
| 无 scipy | 仅描述统计，`uncertainty` 说明 |
| 无中文字体 | 图注改英文 |

## 自查清单

1. `verification` 里 pipeline 7 项与 figures 9 项全 true。
2. `pipeline.json` 每步的 `input_sha` 是上游产出；`rows_in/out` 连续（删除=0）。
3. `report.md` 的每个数字都能在 `step5_report.json` 的 registry、`step3_analyze.json`、
   `step2_clean.json` 或 `figure_manifest.json` 中找到。
4. `uncertainty` 里列出缺失/哨兵/重复/假设提示。

## 示例

`examples/make_pipeline_case.py` 生成合成数据：`measurements.csv`（3 站点、缺失哨兵、重复行）
与 `study.db`（SQLite，3 物种 × 4 特征）；`case.json` 指定主数据集为 `measurements.csv`。
`tools/selftest.py` 验证正例通过 + 七类断链被拦。
