# multistep 验收清单

> 用于人工或 Agent 复核一次提交是否达到题面要求。每条都能通过运行或阅读验证。

## 核心不变量

**五步有依赖地串通；每步记录输入/输出 sha256 与行数；报告里的数字全部来自上游产物（registry / analysis / figure manifest），不能手写；缺失只标记不填补，重复只报告不删除。**

由 `src/verify.py`（流水线 7 项）与 `src/verify_figures.py`（图件 9 项）机器检查。

## 交付物

- [ ] `SKILL.md` 合法 frontmatter
- [ ] `README.md` 输入输出、方法、限制、失败处理
- [ ] `environment/resources.yaml`
- [ ] `src/run_case.py` 端到端可运行
- [ ] `src/reproduce.py` 可复现
- [ ] `examples/make_pipeline_case.py` 现场生成合成数据
- [ ] `tools/selftest.py` 包外可运行且不污染包
- [ ] `CHECKLIST.md` 与 `SUBMISSION.md`

## 五段处理（逐项核）

- [ ] step1 导入：CSV/TSV/SQLite，字段画像、标识列、缺失/哨兵/重复计数、原始快照 sha
- [ ] step2 清洗：只标记不填补；重复只报告；rows_in/out 与 dropped 记录
- [ ] step3 分析：正态性/方差齐性→选检验；效应量与 95% CI；事后两两 Holm
- [ ] step4 可视化：按结构选图型；图元素清单；PNG 300dpi + PDF + SVG
- [ ] step5 报告：只从 registry 取值回填；含限制与不确定性

## 负例测试（必须全部被拦）

- [ ] 依赖哈希不符 → `step_dependency_broken`
- [ ] 行数不平 → `row_ledger_inconsistent`
- [ ] 报告凭空数字 → `report_number_not_traceable`
- [ ] 报告 p 与分析不符 → `report_value_mismatch`
- [ ] 图缺失 → `figure_missing`
- [ ] 图注未进报告 → `caption_missing`
- [ ] 登记值未落地 → `registry_value_missing`

## 异常输入

- [ ] 没有数据 → `status: "failed"`，退出码 2
- [ ] 某步失败 → 该步 failed，后续 skipped，不基于旧输入产出
- [ ] 缺失/哨兵 → 只标记不填补
- [ ] 无 scipy → 描述统计 + 说明

## 已知限制

- 单主数据集；跨表合并/主键对齐未做
- 独立样本设计；配对/重复测量按独立处理
- 未做长表透视与时间序列
- 报告为中文模板生成

## 与评分维度的对应

| 题面维度 | 本 Skill 的对应材料 | 自查方式 |
|---|---|---|
| 实际效果（40） | 五步 + 台账 + 报告回填 + 16 项校验 | 跑 `src/reproduce.py`，看校验全 true |
| 使用增益（25） | `tools/selftest.py` 七类负例 | 跑自测，确认断链被拦 |
| 创新增益（15） | 产物哈希血缘、报告数字 registry、图元素清单 | 读 `src/steps.py`、`src/verify.py` |
| 可靠体验（10） | 异常处理表 | 按「异常输入」逐条试 |
| 生态贡献（10） | SKILL/README/CHECKLIST/resources/合成样例 | 他人按 README 独立跑一次 |
