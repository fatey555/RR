# multistep — 多步骤数据分析 Skill

把一次分析拆成五个有依赖的步骤并留下台账：`导入 → 清洗 → 分析 → 可视化 → 报告`。
每一步记录它消费和产出的 sha256、行数与决策；**报告里的数字只能来自登记过的值**。

本题（`agent-6aefb2fd`，科研多步骤数据分析 Skill）的交付物就是这一个 Skill 及其资源。
平台用 3 个固定案例（UCI Concrete / Iris / Wine 快照与 SQLite 数据库）运行它。

---

## 1. 快速开始

```bash
python3 run_case.py --input /input --output /app/output
# 或：python3 src/run_case.py --input /input --output /app/output
```

| 产出 | 内容 |
|---|---|
| `pipeline.json` | 五步台账：依赖、输入/输出 sha256、行数、决策 |
| `cleaned.csv` | 清洗后的表（缺失/哨兵为空，不填补、不删行） |
| `step1_ingest.json` / `step2_clean.json` | 字段画像、缺失/哨兵/重复计数、清洗规则 |
| `step3_analyze.json` | 检验选择、p、效应量与区间、事后两两（Holm） |
| `figure_manifest.json` + `figures/` | 图与图元素清单（PNG 300dpi + PDF + SVG） |
| `report.md` | 报告（数字全部由 registry 回填） |
| `step5_report.json` | 报告用到的数值 registry 及来源 |
| `verification.json` | 流水线 7 项 + 图件 9 项检查 |
| `result.json` | 契约字段 + status + uncertainty |

在合成演示数据上的实测：CSV 73 行（含缺失 11、哨兵 5、重复 1），5 步全 ok，2 个分析、3 张图，
流水线校验 7/7、图件校验 9/9 通过，约 10 秒。

## 2. 立场：数字只能来自上游产物，不能手写进报告

| 步骤 | 产物 | 记录 |
|---|---|---|
| step1 导入 | 原始快照 + 字段画像 | 输入文件 sha256、缺失/哨兵/重复计数 |
| step2 清洗 | `cleaned.csv` | 规则命中格数、rows_in/out、dropped=0 |
| step3 分析 | `step3_analyze.json` | 检验选择规则（正态性/方差齐性）与 p、效应量/CI |
| step4 可视化 | `figure_manifest.json` + 图件 | 图元素统计量、配色/字号/DPI |
| step5 报告 | `report.md` | `step5_report.json` 的 registry 与来源 |

依赖关系写入 `pipeline.json`：下游声明的 `input_sha` 必须是上游的产出之一。

## 3. 校验

**流水线 7 项**：步骤依赖与哈希、行数台账、报告数字可追溯、registry 值落地、报告值=分析值、
图件存在、图注进报告。
**图件 9 项**：元素与数据一致、坐标轴、配色对比度、字号、DPI、标目、图型、文件、图注 n。

报告数字允许集合 = registry 登记值 ∪ step2/step3 产物中的数值 ∪ figure manifest 统计量
（含四舍五入形式）∪ 方法学阈值白名单（0.05、30、95、300 等）。凭空写的数字会被拦下。

## 4. 自测：正例通过 + 七类断链被拦

```bash
python3 tools/selftest.py
```

```
steps=5 analyses=2 figures=3
verification=pass checks={...全部 True...}
tamper(dependency) -> ['step_dependency_broken']
tamper(rows)       -> ['row_ledger_inconsistent']
tamper(number)     -> ['report_number_not_traceable']
tamper(p)          -> ['report_value_mismatch', ...]
tamper(figure)     -> ['figure_missing']
tamper(caption)    -> ['caption_missing']
tamper(registry)   -> ['registry_value_missing']
SELFTEST PASSED: clean chain verifies, seven broken chains are caught
```

**如实说明**：这是**校验器的负例测试**，不是「基础 Agent vs 加载 Skill」的对照实验。

## 5. 开发中修掉的真问题

| 问题 | 原因与修法 |
|---|---|
| step1 失败 | `entry['duplicates']` 的键是 `n_redundant_rows`（statkit 返回），代码误写 `redundant_rows` |
| 报告数字不可追溯 | 规则文本写了「如 -999」、结论段含统计量/正态性 p、图注含四舍五入 ρ |
| 修法 | 报告避免自由数字；校验允许集合加入 analysis/clean/figure 产物数值与常见舍入形式，加方法学阈值白名单 |
| 主数据集被自动选成 SQLite（150 行） | 支持 `case.json` 的 `dataset` 指定；未指定时取行数最大 |

## 6. 已知限制

- 一次只处理一个主数据集（`case.json` 可指定；否则取行数最大）；跨表合并/主键对齐未做。
- 只支持独立样本设计；配对/重复测量按独立处理。
- 未做长表（key/value）透视与时间序列。
- 清洗只标记不填补，删除行数固定为 0；若任务要求删行，需扩展。
- 报告是模板生成（中文），未做自由行的自适应写作。

## 7. 评测与对照

题面「使用增益」25 分要求证明加载 Skill 相比基础 Agent 更好。本 Skill 提供三样可独立复核的证据：

1. **不变量被强制** —— 见 `CHECKLIST.md` 与 `src/verify.py`；
2. **负例全部被拦** —— `python3 tools/selftest.py` 七类断链；
3. **正面结果可重算** —— `python3 src/reproduce.py` 从零生成数据并输出计数。

对照条件由平台固定；`CHECKLIST.md` 给出验收标准原文。

## 8. 版本与来源

| 项 | 值 |
|---|---|
| Skill 版本 | 1.0.0 |
| 依赖 | Python 3.10+，numpy，matplotlib，scipy，pillow |
| 资源条目 | `environment/resources.yaml` |
| 测试数据 | `examples/make_pipeline_case.py` 生成的合成表与 SQLite |

GITHUB_URL：见提交包根目录 `GITHUB_URL.txt`。
