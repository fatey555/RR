---
name: mwrite
description: "Write a Methods and Experiments section from the experimental materials themselves — configs, run logs, training code and data notes — so every parameter value in the prose traces to a file and line. It harvests facts from those sources, builds a parameter table that surfaces disagreements instead of resolving them silently, checks the six required element groups (steps, setup, parameters, data, baselines, reproducibility and limitations), drafts the section from harvested facts only, and verifies that no number in the draft is invented. Use when a case supplies experiment materials and asks for a Methods/Experiments write-up, a parameter table, a reproducibility checklist, or a gap list for the author. Trigger on: 方法章节, 实验章节, 方法写作, 实验设置, 参数表, 可复现性, 复现清单, 写作方法与实验, methods section, experimental setup, parameter table, reproducibility checklist."
whenToUse: "The case provides experimental materials (config, log, code, dataset note, or a draft) and asks for a Methods/Experiments section, a parameter table with sources, a reproducibility list, or an explicit list of what the materials fail to report."
---

# mwrite — 方法与实验章节：每个数字都能回溯

从**配置、运行日志、训练代码、数据说明**里抽事实，写成可执行的方法与实验章节，
并保证「写得全、写得准、做得着、说得住」。

核心立场：**正文不产生任何材料里没有的数字。** 写不出就写"材料未报告"，并进待确认清单——
这比补一个看起来合理的数值诚实得多，也正是本题「写得准」的考点。

## 何时用

- 手里有实验材料（config / log / code / data note），要写方法与实验章节
- 要一张带来源的参数表，且能看出哪些参数在不同材料里打架
- 要复现清单，以及"材料还缺什么"的明确问题列表
- 要核对一份既有草稿里的数值有没有脱离材料

不适用：材料里只有一份成品论文（没有配置/日志/代码可对齐）、或任务要的是摘要/引言类非方法章节。

## 调用方式

> 输出目录必须传 `/app/output`（评测从该目录取 result.json 与产物）；Skill 通常安装在 `/skills/weekly-skill`；根目录与 `src/` 各有一份 `run_case.py` 入口。

```bash
python3 run_case.py --input /input --output /app/output [--title "方法与实验"]
```

一次调用完成：收割事实 → 参数表（含冲突）→ 六类要素覆盖与缺口 → 生成正文 → 校验 → 导出。

| 产出 | 内容 |
|---|---|
| `section.md` | 章节草稿，每个数值后带 `〔文件:行〕` |
| `params.md` / `params.csv` | 参数表：取值、单位、作用域、来源、一致性 |
| `claims.json` | 每句话依赖哪些事实（句子 → 事实映射） |
| `gaps.json` | 材料未报告的要素，逐条转成给作者的问题 |
| `verification.json` | 发明数字、引用可解析性、冲突是否被报出 |
| `result.json` | 契约字段 + `status` + `uncertainty` |

**无第三方依赖**：仅 Python 3.10+ 标准库（自带 YAML 子集解析，不依赖 PyYAML）。

## 关键方法

1. **事实带位置**。每条事实记录：值、单位、来源文件、行号、原文片段、来源类型
   （config / log / code / data_note）。正文的每个数值后就是这些位置。
2. **参数归并要有分寸**。`lr`、`learning_rate`、`train.lr` 归为同一参数；
   但 `model.name` 与 `experiment.name` **不归并**——共享叶名不等于同一参数，
   否则会报出根本不存在的冲突。
3. **冲突不私自裁决**。同一参数在不同材料里取值不同时，两处并列报出、参数行标 `conflict`、
   正文写明"需作者确认采用哪一个"。校验会检查这条冲突是否真的出现在正文里。
4. **基名/全名不算冲突**。`demo-thermal` 与 `demo-thermal-v3` 是同一数据集的两种写法，
   取更具体的一个，不制造假冲突。
5. **缺口转成问题**。六类要素（步骤、设置、参数、数据、对照、复现与限制）逐项判定，
   缺什么就给出一个**能照着材料回答的具体问题**，而不是留空或套话。
6. **数字必须可回溯**。校验从正文抽取所有数字（先剔除引用里的行号），逐个检查是否来自
   某条事实；不在其中即 `invented_number`。

## 六类要素与判定

| 分组 | 检查的要素 |
|---|---|
| 方法步骤 | 数据准备、训练流程、评测流程 |
| 实验设置 | 硬件、软件版本、随机种子、重复次数 |
| 参数 | 学习率、批大小、训练轮数、优化器 |
| 数据集与划分 | 名称、版本、规模、划分比例 |
| 对照实验 | 基线对象、同等预算条件、评价指标 |
| 可复现性与限制 | 复现命令、运行环境、限制条件 |

要素"存在"的判定标准是**有事实支撑**，不是正文里出现了这个词。

## 异常处理

| 情况 | 行为 |
|---|---|
| 材料里没有任何可用事实 | `status: "failed"`，说明没有可写依据，退出码 2 |
| 某要素材料未报告 | 正文写"材料未报告 X"，并进 `gaps.json`；`status: partial` |
| 同参数多来源冲突 | 参数行 `conflict`，正文并列报出，进 `uncertainty` |
| 引用指向不存在的文件/行 | `unresolvable_citation` 错误 |
| 正文出现材料外数字 | `invented_number` 错误，`status: partial` |
| 任务定义文件 | `case.json` / `task.md` 等按内容识别并跳过，不当作实验配置 |

## 自查清单

1. `verification.status == "pass"` 且 `numbers_checked > 0`。
2. `params.csv` 每行都有 `sources`；`status=conflict` 的行在正文里能找到对应说明。
3. `gaps.json` 与正文的「待确认清单」条数一致。
4. 抽查 3 个数值，按 `〔文件:行〕` 回原文件核对。
5. `quality.element_coverage` 与 `gaps` 数量之和应等于要素总数。

## 示例

`examples/make_demo_materials.py` 现场生成一套**合成材料**（config / train.py / run.log / 数据说明），
刻意含三类情形：多源一致、**配置与日志对批大小不一致**、以及材料完全未报告的限制条件。
`tools/selftest.py` 一条命令验证干净稿通过、三类篡改被拦。复现见 `README.md`。
