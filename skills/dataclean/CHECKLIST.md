# dataclean 验收清单

> 用于人工或 Agent 复核一次提交是否达到题面要求。每条都能通过运行或阅读验证。

## 核心不变量

**每个单元格要么解析成功、要么是明确的非值状态；任何非值单元格都不写值；写出的值都能由原始字符串按规则重新推出；报告数字与结果表一致；每一行的去向都有记录。**

这条不变量由校验器强制，违反时 `verification` 直接报错，而不是靠提示词自觉。

## 交付物

- [ ] `SKILL.md` 有合法 name/description frontmatter
- [ ] `README.md` 写明输入输出、方法、限制与失败处理
- [ ] `environment/resources.yaml` 声明入口、依赖与运行时工具
- [ ] `src/run_case.py` 端到端可运行
- [ ] `src/reproduce.py` 可从零复现演示数字
- [ ] `examples/make_demo_case.py` 现场生成合成表
- [ ] `tools/selftest.py` 可独立运行且不在包内留文件
- [ ] `CHECKLIST.md`（本文件）与 `SUBMISSION.md`

## 五类处理（逐项核）

- [ ] 缺失值：`missing`/`not_detected`/`below_lod` 状态互不混淆，均不填补
- [ ] 异常值：离群值用 Tukey 围栏标记不删除；超出字典 `[min,max]` 判 `invalid` 不截断
- [ ] 重复记录：按字典主键分组；完全一致合并；主键同而值不同保留非空最多并记差异；主键缺失保留标记
- [ ] 格式与单位：编码探测、mojibake 修复、分隔符嗅探、千分位/欧式小数、单元格内单位换算（记录系数）
- [ ] 数据质量报告：字段级清单，数字与 `cleaned.csv` 复核一致

## 负例测试（必须全部被拦）

- [ ] 给缺失单元格填值 → `value_invented`
- [ ] 两个保留行主键重复 → `duplicate_key_left`
- [ ] 写入值无法由原始字符串推出 → `value_not_derived`
- [ ] 改动报告计数 → `report_mismatch`
- [ ] 无记录地丢掉一行 → `row_unaccounted`
- [ ] 改动原始快照 → `snapshot_changed`

## 异常输入

- [ ] 找不到数据表 → `status: "failed"`，退出码 2
- [ ] 表文件无法读取 → `status: "failed"` + traceback
- [ ] 没有数据字典 → 只做格式规范化并在 `uncertainty` 说明
- [ ] 某列不在字典 → 仅格式规范化并列入 `uncertainty`
- [ ] 工单要求填补 → 拒绝并在 `provenance.workorder` 写明原因

## 已知限制

- 规则驱动、高精度：字典没声明范围就不做范围检查，不臆造阈值
- 缺失码/未检测码有通用默认值，字典可补充；中英文常见写法
- 日期歧义不猜，保留原文并标 `ambiguous`
- 主键冲突只做"保留非空最多 + 记录差异"，最终取舍需作者确认
- 不做统计建模、图表美化、数据库运维

## 与题面评分维度的对应

| 题面维度 | 本 Skill 的对应材料 | 自查方式 |
|---|---|---|
| 实际效果（40） | 五类处理 + 七项校验 | 跑 `src/reproduce.py`，看 `verification.checks` 全 true |
| 使用增益（25） | `tools/selftest.py` 六类负例 | 跑自测，确认篡改被拦 |
| 创新增益（15） | 六状态模型、按词 mojibake 修复、报告由表生成并复核 | 读 `src/dispose.py`、`src/io_snapshot.py`、`src/verify.py` |
| 可靠体验（10） | 异常处理表 | 按「异常输入」逐条试 |
| 生态贡献（10） | SKILL/README/CHECKLIST/resources/合成样例 | 他人按 README 独立跑一次 |
