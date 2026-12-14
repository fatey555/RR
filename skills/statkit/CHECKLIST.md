# statkit 验收清单

> 用于人工或 Agent 复核一次提交是否达到题面要求。每条都能通过运行或阅读验证。

## 核心不变量

**检验方法必须与它自己记录的假设一致；p 值必须能从数据重算出来；置信区间与显著性结论必须自洽；效应量与区间不能缺失；多重比较必须校正；解读不能越过 p 值说话。**

这些不变量由 `src/verify.py` 机器检查，违反即报错，不靠提示词自觉。

## 交付物

- [ ] `SKILL.md` 有合法 name/description frontmatter
- [ ] `README.md` 写明输入输出、方法、限制与失败处理
- [ ] `environment/resources.yaml` 声明入口、依赖与运行时工具
- [ ] `src/run_case.py` 端到端可运行
- [ ] `src/reproduce.py` 可从零复现演示数字
- [ ] `examples/make_demo_case.py` 现场生成合成表与 SQLite
- [ ] `tools/selftest.py` 可独立运行且不在包内留文件
- [ ] `CHECKLIST.md`（本文件）与 `SUBMISSION.md`

## 五类处理（逐项核）

- [ ] 描述统计：n、均值、SD、中位数、四分位、偏度；缺失与重复行计数
- [ ] 推断统计：正态性、方差齐性→检验选择（Student/Welch/Mann-Whitney；ANOVA/Welch ANOVA/Kruskal）
- [ ] 效应量：Hedges g、η²/ω²、ε²、rank-biserial、Cramér's V、r、R²
- [ ] 置信区间：均值差 CI、效应量 CI（方法记录在每个效应量对象里）
- [ ] 结果解释：区分统计显著与实际意义；不把 CI 读成个体范围；不宣称因果

## 负例测试（必须全部被拦）

- [ ] 正态性失败却用 ANOVA/Student t → `method_mismatch`
- [ ] p 值无法重算 → `p_not_reproducible`
- [ ] CI 排除 0 但 p ≥ 0.05 → `ci_inconsistent`
- [ ] 两样本比较缺效应量 → `effect_missing`
- [ ] 事后两两无 Holm 校正 → `multiplicity_uncorrected`
- [ ] 比较缺各组 n → `n_missing`
- [ ] p ≥ 0.05 却宣称显著 → `interpretation_unguarded`

## 异常输入

- [ ] 没有数据表/数据库 → `status: "failed"`，退出码 2
- [ ] 无 scipy/numpy → 仅描述统计，`status: partial`，`uncertainty` 说明
- [ ] 某组 n < 3 → 该比较 `not_testable`
- [ ] 标识列 → 不进入统计分析
- [ ] 哨兵值（如 -999）→ 按缺失处理并记录
- [ ] 缺失比例高 → 报告 n 与缺失行数，不填补

## 已知限制

- 只处理独立样本设计；配对/重复测量未实现
- 无分组列时才做相关/回归；混合设计不自动规划
- 未做 ANCOVA、混合效应模型、Q-Q 图
- 效应量 CI 方法不统一（bootstrap / 非中心 t / 近似），各自标注

## 与题面评分维度的对应

| 题面维度 | 本 Skill 的对应材料 | 自查方式 |
|---|---|---|
| 实际效果（40） | 描述/推断/效应量/区间/解释五环节 + 八项校验 | 跑 `src/reproduce.py`，看 `verification.checks` 全 true |
| 使用增益（25） | `tools/selftest.py` 七类负例 | 跑自测，确认篡改被拦 |
| 创新增益（15） | 按假设自动选检验、p 重算复核、护栏解读 | 读 `src/analyze.py`、`src/verify.py`、`src/interpret.py` |
| 可靠体验（10） | 异常处理表 | 按「异常输入」逐条试 |
| 生态贡献（10） | SKILL/README/CHECKLIST/resources/合成样例 | 他人按 README 独立跑一次 |
