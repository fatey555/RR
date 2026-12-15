---
name: statkit
description: "Run a statistical analysis of a scientific table and keep it reproducible: profile columns and missing/duplicate counts, test normality and variance homogeneity, choose the test from the data (Student t / Welch t / Mann-Whitney for two groups; ANOVA / Welch ANOVA / Kruskal-Wallis with Holm-corrected pairwise post-hoc for more), compute effect sizes with confidence intervals, guard the interpretation (no significance claimed when p >= 0.05, no causality from correlation) and re-run every test to check its p-value. Reads CSV/TSV and SQLite. Use when a case supplies a dataset and asks for group comparisons, descriptive and inferential statistics, effect sizes, confidence intervals or a result interpretation. Trigger on: 统计分析, 推断统计, 假设检验, t 检验, ANOVA, 方差分析, 效应量, 置信区间, 结果解读, normality, p-value, 多重比较, statistical analysis, hypothesis test, effect size, confidence interval."
whenToUse: "The input is a numeric/categorical dataset (CSV/TSV or SQLite) and the task asks to compare groups or describe and infer, with assumptions, effect sizes, intervals and an interpretable report."
---

# statkit — 统计分析，让每个数字可复算

读入一张表（或 SQLite 数据库），自动做描述统计、假设检验、效应量与置信区间，并给出**带护栏的解读**。

核心立场：**先检验假设，再选方法；报告效应量与区间，不只报 p；p ≥ 0.05 不说显著；相关不等于因果。**

## 何时用

- 两组或多组比较，需要选对检验并给效应量/区间
- 多变量表需要相关矩阵或回归
- 要一份能复算、能核对的统计报告

不适用：实验方案设计、样本量估算、论文写作；也不做因果推断（仅报告关联）。

## 调用方式

> 输出目录必须传 `/app/output`（评测从该目录取 result.json 与产物）；Skill 通常安装在 `/skills/weekly-skill`；根目录与 `src/` 各有一份 `run_case.py` 入口。

```bash
python3 run_case.py --input /input --output /app/output
```

| 产出 | 内容 |
|---|---|
| `analyses.json` | 每个比较：n、假设检验、检验统计量/df/p、效应量与 95% CI、事后两两（Holm） |
| `descriptive.json` | 每列摘要、缺失数、重复行 |
| `interpretation.md` | 带护栏的中文解读 |
| `verification.json` | 八项机器检查 |
| `provenance.json` | 输入、版本、随机种子、决策 |
| `result.json` | 契约字段 + `status` + `uncertainty` |

**依赖 numpy + scipy**（运行环境声明 `scientific-python`）；缺失时仅做描述统计并如实降级。

## 方法选择规则（写进结果，可审计）

| 情形 | 检验 |
|---|---|
| 2 组，正态且方差齐（Levene 不显著） | Student t（合并方差） |
| 2 组，正态但方差不齐 | Welch t |
| 2 组，小样本组偏离正态 | Mann-Whitney U（效应量 rank-biserial） |
| ≥3 组，正态且方差齐 | 单因素 ANOVA + 事后两两 Welch t（Holm） |
| ≥3 组，正态但方差不齐 | Welch ANOVA + 事后两两 Welch t（Holm） |
| ≥3 组，偏离正态 | Kruskal-Wallis + 事后两两 Mann-Whitney（Holm） |
| 无分组列 | Spearman 相关矩阵（Holm）+ 声明的结局变量做 OLS 回归 |

- 每组 n < 30 时才依据正态性检验；n ≥ 30 依中心极限定理并记录；
- 每组 n < 3 判为不可检验，不硬做；
- 效应量：Hedges g（bootstrap/非中心 t CI）、η²/ω²、ε²、rank-biserial、Cramér's V、r（Fisher z）、R²；
- 缺失值按可用观测（complete case）分析并报告 n 与缺失行数，**不填补**；
- 哨兵值（如 -999）在与主体分布相距极远时按缺失处理并记录。

## 机器校验（八项）

| 检查 | 违反时的错误 |
|---|---|
| 检验与假设一致 | `method_mismatch` |
| p 可重算 | `p_not_reproducible` |
| CI 与 p 一致 | `ci_inconsistent` |
| 有效应量 | `effect_missing` |
| 多重比较已 Holm 校正 | `multiplicity_uncorrected` |
| 报告了各组 n 与缺失 | `n_missing` |
| 解读不越界 | `interpretation_unguarded` |
| 重复行已报告 | `duplicates_reported` |

## 异常处理

| 情况 | 行为 |
|---|---|
| 没有数据表/数据库 | `status: "failed"`，退出码 2 |
| 无 scipy/numpy | 仅描述统计，`status: partial`，`uncertainty` 说明 |
| 某组 n < 3 | 该比较 `not_testable`，不强行检验 |
| 列是标识（id/序号） | 不进入统计分析（不是测量变量） |
| 缺失比例高 | 报告 n 与缺失行数，`uncertainty` 标注 |
| 方差不齐 | 切 Welch 系方法并在假设中记录 |

## 自查清单

1. `verification.status == "pass"`，八项 checks 全 true。
2. `analyses.json` 每个检验都有 n、假设、统计量、p、效应量/CI。
3. `interpretation.md` 中 p ≥ 0.05 的句子不含"显著"。
4. `provenance.json` 有 scipy/numpy 版本与随机种子。
5. 用 `analyses.json` 的分组摘要可重算 p（`verification.p_reproducible` 已做）。

## 示例

`examples/make_demo_case.py` 生成合成数据：`measurements.csv`（3 组、缺失码、`-999` 哨兵、
重复行、偏态变量）与 `study.db`（SQLite，3 个物种 × 4 个数值特征）。
`tools/selftest.py` 一条命令验证正例通过 + 七类错误统计被拦。复现见 `README.md`。
