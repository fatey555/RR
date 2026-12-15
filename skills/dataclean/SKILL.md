---
name: dataclean
description: "Clean a scientific data table without inventing values: read the dictionary and per-metric QC rules, repair storage faults (BOM, mojibake, delimiter, thousands separators), classify every cell as ok / missing / not_detected / below_lod / invalid / ambiguous, convert units with a recorded factor, flag statistical outliers without deleting them, group duplicates by the declared primary key with an explicit keep/drop basis, and build a field-level QC report whose numbers are re-checked against the written table. Never imputes missing or invalid source values. Use when a case supplies a table plus a data dictionary and asks to clean it, dedupe it, convert units, standardise dates or produce a QC report. Trigger on: 数据清洗, 清洗数据, 数据质量, 缺失值, 异常值, 重复记录, 单位换算, 数据字典, QC report, data cleaning, dirty data, deduplicate, outlier flagging."
whenToUse: "The input is a table (CSV/TSV/TXT) with a data dictionary and per-metric QC / unit rules, and the task asks to clean it while keeping every original value and every decision auditable."
---

# dataclean — 清洗科研数据，不发明数据

读入一张表 + 数据字典 + 单位/QC 规则，输出**可复核的清洗表、逐格状态、去重决策记录与字段级质量报告**。

核心立场：**不填补、不截断、不静默删行。** 缺失、未检测、低于检出限、超范围、歧义
各有独立状态，永远不写值；离群值只加标记，值保留；每一行被丢掉的去向都有记录。

## 何时用

- 表格有存储/编码故障、缺失码混用、单位不一致、近似重复
- 需要一份"每个字段多少问题、每个单元格怎么处理"的质量报告
- 需要把清洗过程做成可复跑、可逐格核对的流水线

不适用：统计建模与假设检验、图表美化、数据库运维、实验方案设计。

## 调用方式

> 输出目录必须传 `/app/output`（评测从该目录取 result.json 与产物）；Skill 通常安装在 `/skills/weekly-skill`；根目录与 `src/` 各有一份 `run_case.py` 入口。

```bash
python3 run_case.py --input /input --output /app/output
```

| 产出 | 内容 |
|---|---|
| `cleaned.csv` | 保留的记录；非值单元格为空，绝不填补 |
| `cell_status.csv` | 每个单元格：原始值、规范化值、状态、规则、理由、标记、行的去向 |
| `qc_report.json` / `.md` | 字段级问题清单与重复/冲突统计，数字由 `cleaned.csv` 复核一致 |
| `duplicates.json` | 主键分组、保留/丢弃行、冲突差异、候选重复 |
| `unit_conversions.json` | 每次换算的原始值、原单位、目标单位、系数、结果 |
| `provenance.json` | 输入摘要、编码、分隔符、字段映射、工单动作、版本 |
| `verification.json` | 七项一致性检查 |
| `result.json` | 契约字段 + `status` + `uncertainty` |

**核心只依赖 Python 标准库**；YAML 字典在 `PyYAML` 可用时用 PyYAML，否则用内置降级解析。

## 单元格状态（六种，互不混淆）

| 状态 | 判定 | 是否写值 |
|---|---|---|
| `ok` | 解析通过且落在字典给定范围 | 是（规范化值） |
| `missing` | 空串或字典/默认缺失码（`NA`、`-`、`-999` 等） | **否** |
| `not_detected` | `未检测` / `ND` 等：仪器看了没看到 | **否** |
| `below_lod` | `<0.05` / `<LOD`：低于检出限，不等于 0 | **否** |
| `invalid` | 无法解析，或超出字典给定的 `[min, max]` | **否**（保留 `parsed`） |
| `ambiguous` | 日期日月顺序无法从上下文判定 | **否**（保留原文本） |

统计性离群值是 `ok` + `flags: ["outlier"]`，**保留值**。阈值由 Tukey 围栏在去重后的有效值上计算。

## 五类处理与本 Skill 的做法

| 类别 | 做法 |
|---|---|
| 缺失与异常 | 先按字典/默认码判定六种状态；离群值用 Tukey 围栏标记不删除；范围外值判 `invalid` 不截断 |
| 重复记录 | 按字典声明的**主键**分组；规范化键（去空白、小写）后比较；完全一致才合并；主键同而值不同 → 保留非空最多的一条并记差异；主键缺失的行保留并标记 |
| 格式与单位 | BOM/UTF-16/GBK/拉丁编码探测；UTF-8 被读成 latin-1 的乱码按词修复；分号/制表符分隔符嗅探；千分位与欧式小数；单元格内单位（如 `1200 ng/mL`）按系数换算并记录 |
| 质量报告 | 由 `cleaned.csv` 直接统计生成，verification 再读回 CSV 复核；报告数字与结果表**必然一致** |
| 字段级规则 | 规则外置在 `dictionary.json`（类型、单位、范围、缺失码、主键、类别）——不是写死在代码里 |

## 校验（七项，全部可机检）

| 检查 | 含义 |
|---|---|
| `no_imputation` | 非 `ok` 的单元格没有值（写值即报 `value_invented`） |
| `values_rederived` | 每个写入的值都能由原始字符串按规则重新推出（`value_not_derived`） |
| `report_matches_table` | 报告计数与 `cleaned.csv` 实际计数一致（`report_mismatch`） |
| `rows_accounted` | 每一行要么在保留列表、要么有去重去向；`kept` 行不得缺失 |
| `rules_recorded` | 每个单元格都有 rule_id 与 reason |
| `snapshot_intact` | 原始快照 sha256 与记录一致 |
| `keys_unique` | 保留行中不存在重复主键 |

## 异常处理

| 情况 | 行为 |
|---|---|
| 找不到数据表 | `status: "failed"`，退出码 2 |
| 表文件无法读取 | `status: "failed"` + traceback |
| 没有数据字典 | 只做格式规范化；`uncertainty` 说明字段级检查缺失 |
| 某列不在字典 | 仅格式规范化，并列入 `uncertainty.columns_not_in_dictionary` |
| 工单要求"填补" | **拒绝**并在 `provenance.workorder` 写明原因（题面禁止填补） |
| 主键冲突 | 保留非空最多的一条、记差异、标 `needs_review` |

## 自查清单

1. `verification.status == "pass"`，七项 checks 全为 true。
2. `cleaned.csv` 中缺失/未检测/低于检出限/无效/歧义处全部为空。
3. `qc_report.json` 的 `non_empty + empty == total` 每列成立（verification 已复核）。
4. `duplicates.json` 的每个 `dropped` 行都在 `disposition` 里有去向；冲突组有一条 `needs_review`。
5. `unit_conversions.json` 每条都有原单位、目标单位与系数。

## 示例

`examples/make_demo_case.py` 现场生成一份**合成表**（不是正式案例），含 BOM、分号分隔、
mojibake 表头、`-999`/`NA`/未检测/`<0.05`、单元格内单位、两种日期格式（一种歧义）、
完全重复行、主键冲突、超范围值与离群值、空主键行。
`tools/selftest.py` 一条命令验证正例通过 + 六类篡改被拦。复现见 `README.md`。
