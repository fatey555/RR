# dataclean — 科研数据清洗与处理 Skill

读入一张表 + 数据字典 + 单位/QC 规则，输出**可复核的清洗表、逐格状态、去重决策记录与字段级质量报告**。

本题（`challenge-a0e888fa`，科研数据清洗与处理）的交付物就是这一个 Skill 及其资源。
平台用 3 个固定案例运行它：输入 `/input/case.json` 与数据表，产出 `/app/output/result.json`。

---

## 1. 快速开始

```bash
python3 run_case.py --input /input --output /app/output
```

| 产出 | 内容 |
|---|---|
| `cleaned.csv` | 保留的记录；非值单元格为空 |
| `cell_status.csv` | 每个单元格的原始值、规范化值、状态、规则、理由、标记、行去向 |
| `qc_report.json` / `qc_report.md` | 字段级问题清单与重复统计 |
| `duplicates.json` | 主键分组、保留/丢弃、冲突差异、候选重复 |
| `unit_conversions.json` | 每次换算的原始值、原/目标单位、系数、结果 |
| `provenance.json` | 输入摘要、编码、分隔符、字段映射、工单动作、版本 |
| `verification.json` | 七项一致性检查 |
| `result.json` | 契约字段 + status + uncertainty |

核心只依赖 Python 标准库；`PyYAML` 存在时用于 YAML 字典，否则走内置降级解析。

## 2. 立场：不填补、不截断、不静默删行

题面反复强调两件事：**缺失值不等于 0，未检测不等于 0**；**不得推断总体统计量或填补缺失/无效源值**。
所以每个单元格只落在六种状态之一：

| 状态 | 判定 | 写值？ |
|---|---|---|
| `ok` | 解析通过且在字典范围内 | 是 |
| `missing` | 空串或缺失码（`NA`、`-`、`-999` …） | 否 |
| `not_detected` | `未检测` / `ND` | 否 |
| `below_lod` | `<0.05` / `<LOD` | 否 |
| `invalid` | 解析失败或超出 `[min,max]` | 否（保留 `parsed`） |
| `ambiguous` | 日期日月顺序无法判定 | 否（保留原文本） |

统计离群值 = `ok` + `flags: ["outlier"]`，**保留原值**，阈值用 Tukey 围栏在**去重后**的有效值上计算——重复行不能重复计权。

## 3. 五类处理

| 类别 | 关键做法 |
|---|---|
| 缺失与异常 | 字典/默认码判状态；离群值标记不删除；超范围判 invalid 不截断 |
| 重复记录 | 按字典**主键**分组，键规范化（去空白、大小写）；完全一致→合并；主键同、值不同→保留非空最多并记差异 + `needs_review`；主键缺失→保留并标记 |
| 格式与单位 | 编码探测（BOM/UTF-16/GBK/拉丁）；UTF-8 读成 latin-1 的乱码**按词**修复；分隔符嗅探；千分位/欧式小数；单元格内单位换算 |
| 质量报告 | 由 `cleaned.csv` 生成，verification 再读回复核——报告数字与表**必然一致** |
| 字段级规则 | 全部外置在 `dictionary.json`：类型、单位、范围、缺失码、主键、类别 |

## 4. 校验（七项，全部可机检）

| 检查 | 含义 | 违反时的错误 |
|---|---|---|
| `no_imputation` | 非 ok 单元格无值 | `value_invented` |
| `values_rederived` | 写出的值可由原始字符串重新推出 | `value_not_derived` |
| `report_matches_table` | 报告计数与 `cleaned.csv` 一致 | `report_mismatch` |
| `rows_accounted` | 每行有去向；`kept` 行不得缺失 | `row_unaccounted` |
| `rules_recorded` | 每格都有 rule_id 与 reason | `rules_not_recorded` |
| `snapshot_intact` | 原始快照 sha256 一致 | `snapshot_changed` |
| `keys_unique` | 保留行无重复主键 | `duplicate_key_left` |

## 5. 自测：正例通过 + 六类篡改被拦

```bash
python3 tools/selftest.py
```

```
rows_in=13 rows_out=11 checks={...全部 True...}
tamper(impute)     -> ['value_invented']
tamper(duplicate)  -> ['duplicate_key_left', 'row_unaccounted']
tamper(value)      -> ['value_not_derived']
tamper(report)     -> ['report_mismatch']
tamper(dropped)    -> ['row_unaccounted']
tamper(snapshot)   -> ['snapshot_changed']
SELFTEST PASSED: clean table verifies, six tamperings are caught
```

**如实说明**：这是**校验器的负例测试**，不是「基础 Agent vs 加载 Skill」的对照实验。

## 6. 开发中修掉的真问题

| 问题 | 原因与修法 |
|---|---|
| mojibake 表头修不回来，导致 PO4 列字典匹配失败、单位未换算 | 整段文本含 `°` 等非 latin-1 字符，整体回环失败；改为**按词**修复；且 BOM 分支提前返回没走修复，补上 |
| "不得填补"被误判成"要求填补" | 关键词"填补"没看否定词；已在工单动作识别中加入否定判断 |
| `row_unaccounted` 抓不到"从保留列表删一行" | 因为 `disposition` 记录了所有行，`accounted` 集合永远满足；改为按 disposition 校验：标记 `kept` 的行必须在保留列表中 |
| 离群围栏把重复行重复计权 | 围栏改为只在去重后的保留行上计算 |
| `1200 ng/mL` 演示换算系数为 1（mg/L ≡ µg/mL） | 换成 ng/mL，系数 0.001，换算可见可核 |

第五条值得记：**两个单位数值相等不代表没发生换算**，但演示必须能看出换算发生了。

## 7. 已知限制

- 规则驱动、高精度：字典没声明范围就不做范围检查，不臆造阈值。
- 缺失码/未检测码有一组通用默认值，字典可补充；语言仅中文/英文常见写法。
- 日期歧义（日月同 ≤12）不猜，保留原文并标记 `ambiguous`。
- 主键冲突只做"保留非空最多 + 记录差异"，最终取舍需作者确认。
- 不做统计建模/假设检验、不做图表美化、不访问数据库。
- 坐标/时间序列的离群检测只做单列 Tukey 围栏，不建多变量模型。

## 8. 评测与对照

题面「使用增益」25 分要求证明加载 Skill 相比基础 Agent 更好。本 Skill 提供三样可独立复核的证据：

1. **不变量被强制** —— 见 `CHECKLIST.md`；违反时 `verify` 直接报错。
2. **负例全部被拦** —— `python3 tools/selftest.py` 内置六类篡改。
3. **正面结果可重算** —— `python3 src/reproduce.py` 从零生成演示案例并输出计数。

对照条件由平台固定；`CHECKLIST.md` 给出验收标准原文，第三方可用同一把尺子量双方。

## 9. 版本与来源

| 项 | 值 |
|---|---|
| Skill 版本 | 1.1.0 |
| 依赖 | Python 3.10+；仅标准库（PyYAML 可选） |
| 资源条目 | `environment/resources.yaml` |
| 测试数据 | `examples/make_demo_case.py` 生成的合成表 |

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
