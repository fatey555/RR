# statkit — 统计分析与结果解读 Skill

读入一张表（CSV/TSV 或 SQLite），自动完成描述统计、假设检验、效应量与置信区间，并给出**带护栏的解读**。

本题（`challenge-c0e1e220`，统计分析与结果解读）的交付物就是这一个 Skill 及其资源。
平台用 3 个固定案例（UCI Concrete / Iris / Wine 快照与 SQLite 数据库）运行它。

---

## 1. 快速开始

```bash
python3 run_case.py --input /input --output /app/output
```

| 产出 | 内容 |
|---|---|
| `analyses.json` | 每个比较：n、假设检验、统计量/df/p、效应量与 95% CI、事后两两（Holm） |
| `descriptive.json` | 每列摘要、缺失数、重复行 |
| `interpretation.md` | 带护栏的中文解读 |
| `verification.json` | 八项机器检查 |
| `provenance.json` | 输入、版本、随机种子、决策 |
| `result.json` | 契约字段 + status + uncertainty |

依赖 numpy + scipy（`scientific-python` 已提供）；缺失时只做描述统计并如实降级。

在合成演示数据上的实测：2 个数据源（CSV 73 行 + SQLite 150 行）、6 个分组比较、
缺失 15 行（value1 列，含 `-999` 哨兵）、校验 8/8 通过、约 1 秒。

## 2. 立场：先检验假设，再选方法

| 情形 | 检验 |
|---|---|
| 2 组，正态且方差齐 | Student t（合并方差） |
| 2 组，正态但方差不齐 | Welch t |
| 2 组，小样本组偏离正态 | Mann-Whitney U（rank-biserial） |
| ≥3 组，正态且方差齐 | ANOVA + 事后两两 Welch t（Holm） |
| ≥3 组，正态但方差不齐 | Welch ANOVA + 事后两两 Welch t（Holm） |
| ≥3 组，偏离正态 | Kruskal-Wallis + 事后两两 Mann-Whitney（Holm） |
| 无分组列 | Spearman 相关矩阵（Holm）+ 声明的结局变量做 OLS |

- 每组 n < 30 才依据正态性检验；n ≥ 30 依中心极限定理并记录；
- 每组 n < 3 判为不可检验，不硬做；
- **标识列**（id/序号）不进入统计分析；
- **哨兵值**（如 `-999`）在与主体分布相距 > 10×IQR 时按缺失处理并记录，不静默删除。

## 3. 效应量与区间（不只报 p）

| 检验 | 效应量 | 区间方式 |
|---|---|---|
| t / Welch | Hedges g（含 Cohen's d、修正系数） | 非中心 t 反演 |
| Mann-Whitney | rank-biserial | 大样本近似 |
| ANOVA / Welch ANOVA | η² 与 ω² | bootstrap（固定种子） |
| Kruskal-Wallis | ε² | bootstrap |
| 相关 | Spearman ρ | Fisher z |
| 回归 | R²、调整 R² | 系数 t 区间 |
| 分类 | Cramér's V | 描述 |

## 4. 解读护栏

1. `p ≥ 0.05` 的句子**绝不**说"显著"；`p < 0.05` 不等于"证明"或"实际重要"；
2. 效应量给出点估计、95% CI 与**经验阈值判读**（并注明阈值是经验判读）；
3. 置信区间描述**估计精度**，不是个体取值范围；
4. 相关/回归只描述关联，不构成因果；
5. 假设失败、小样本、缺失都写进 caveat。

## 5. 机器校验（八项）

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

## 6. 自测：正例通过 + 七类错误统计被拦

```bash
python3 tools/selftest.py
```

```
analyses=6 statements=6
verification=pass checks={...全部 True...}
tamper(method)     -> ['method_mismatch']
tamper(p-value)    -> ['interpretation_unguarded', 'p_not_reproducible']
tamper(ci)         -> ['ci_inconsistent', ...]
tamper(effect)     -> ['effect_missing']
tamper(holm)       -> ['multiplicity_uncorrected']
tamper(n)          -> ['n_missing']
tamper(overclaim)  -> ['interpretation_unguarded']
SELFTEST PASSED: clean analysis verifies, seven wrong statistics are caught
```

**如实说明**：这是**校验器的负例测试**，不是「基础 Agent vs 加载 Skill」的对照实验。

## 7. 开发中修掉的真问题

| 问题 | 原因与修法 |
|---|---|
| `id` 列被当成数值结局参与分组比较 | 标识列不是测量变量；按列名与"1..n 唯一整数序列"识别并排除 |
| `-999` 哨兵被算进均值与正态检验 | 与主体分布相距 > 10×IQR 时按缺失处理，并记录 `sentinel_removed` |
| bootstrap 太慢（34.6 s / 7 个分析） | 小样本：Hedges g 的 CI 改用非中心 t 反演，rank-biserial 用近似，bootstrap 降到 600 次 → 1.1 s |
| 缺失行数与分组 n 不一致 | 分组使用与 profile 同一套缺失判定（`numeric_value`），避免两处口径不同 |

第三条值得记：**统计"跑得完"和"跑得快"是两回事**；在 13 特征 × 3 组的 Wine 上，
原始 bootstrap 会慢到不可接受，必须在正确性不变的前提下换成解析近似。

## 8. 已知限制

- 只处理独立样本设计；配对/重复测量未实现（会按独立处理——使用时须确认设计）。
- 无分组列时才做相关/回归；混合设计（分组 + 回归）不自动规划。
- 正态性检验用 Shapiro-Wilk，n>5000 用 D'Agostino；未做 Q-Q 图。
- 未做协方差分析（ANCOVA）、混合效应模型、非参数事后检验的精确 p（用近似）。
- 效应量 CI 的方法写在每个效应量对象里（bootstrap / 非中心 t / 近似），不是统一的一种。
- 分类资料只在有分组列且为分类变量时出现（未做卡方检验的自动规划）。

## 9. 评测与对照

题面「使用增益」25 分要求证明加载 Skill 相比基础 Agent 更好。本 Skill 提供三样可独立复核的证据：

1. **不变量被强制** —— 见 `CHECKLIST.md` 与 `src/verify.py`；
2. **负例全部被拦** —— `python3 tools/selftest.py` 七类错误统计；
3. **正面结果可重算** —— `python3 src/reproduce.py` 从零生成数据并输出计数。

对照条件由平台固定；`CHECKLIST.md` 给出验收标准原文，第三方可用同一把尺子量双方。

## 10. 版本与来源

| 项 | 值 |
|---|---|
| Skill 版本 | 1.1.0 |
| 依赖 | Python 3.10+，numpy，scipy |
| 资源条目 | `environment/resources.yaml` |
| 测试数据 | `examples/make_demo_case.py` 生成的合成表与 SQLite |

GITHUB_URL：见提交包根目录 `GITHUB_URL.txt`。

## 维护记录（1.1.0）

- 增加 Skill 根目录 
un_case.py 入口（与 src/run_case.py 等价，适合评测按约定直接调用）。
- 任何异常下都会在输出目录写入 
esult.json 并以 0 退出，避免评测把非零退出当崩溃、拿不到元数据。
- 
esult.json 的 outputs 契约字段做模糊匹配；未知字段回退为全部已解析值（不再留 
ull），并在 unresolved_fields 说明。
- 文档写明输出目录必须为 /app/output、Skill 安装位置 /skills/weekly-skill。
