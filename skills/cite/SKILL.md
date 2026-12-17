---
name: cite
description: "Manage a manuscript's references and citations end to end: parse in-text markers and the reference list, deduplicate entries on positive identity (same DOI, or same title plus year) with a recorded basis, leave preprint-vs-published ambiguity for the author instead of guessing, renumber by first appearance and rewrite the body and the list together, and verify both directions — every citation resolves, every entry is cited, numbers are consecutive, markers are one style, metadata is complete. Use when a case supplies a manuscript and asks for citation management, reference cleanup, renumbering, deduplication, format conversion or a consistency check. Trigger on: 参考文献, 引用管理, 编号更新, 文献去重, 条目归并, 引用一致性, citation management, reference list, renumber citations, deduplicate references, bibliography cleanup."
whenToUse: "The input is a manuscript with in-text citations plus a reference list or bibliography (.bib/.json), and the task asks to clean, deduplicate, renumber, reformat or verify the citations and references."
---

# cite — 参考文献与引用管理

把稿件里的引用与文末文献表**两边对齐**：去重有依据、编号按首现重排、正文与列表同步改写、
双向一致性可核验。

核心立场：**该修的修，该报的报，绝不替作者决定。** 同一 DOI 的重复条目合并；
题名相同但年份不同的（预印本 vs 正式版）**不合并**，列为待作者确认；
悬空引用保留在正文里并报错，不静默删除。

## 何时用

- 稿件引用编号乱了、文献表有重复、条目格式不统一
- 插入/删除文献后需要重排编号并同步正文
- 需要一份"每条引用对不对得上"的核查清单

不适用：只有 PDF 没有可编辑稿件、或文献库是 `\cite{key}` 键控且需要键解析（见限制）。

## 调用方式

> 输出目录必须传 `/app/output`（评测从该目录取 result.json 与产物）；Skill 通常安装在 `/skills/weekly-skill`；根目录与 `src/` 各有一份 `run_case.py` 入口。

```bash
python3 run_case.py --input /input --output /app/output
```

| 产出 | 内容 |
|---|---|
| `manuscript.md` | 重排编号后的稿件 + 新的文末文献表 |
| `references.md` | 按新编号顺序的文献表 |
| `citations.json` | 每条引用：标记、编号、行号、所在句子 |
| `merges.json` | 合并记录（含依据）、待作者确认的歧义、编号映射、标记改动 |
| `verification.json` | 双向一致性、编号、样式、元数据、挂位可疑项 |
| `result.json` | 契约字段 + `status` + `uncertainty` |

**仅依赖 Python 标准库**，不需要文献管理软件。

## 四个焦点与本 Skill 的做法

| 题面焦点 | 做法 | 可核验 |
|---|---|---|
| **挂得对** | 记录每条引用所在的**句子**；引用句与被引题名关键词无交集时标记 `weak_claim_match` | 提示（需人工判断） |
| **编得顺** | 按首现重排，正文标记与文末列表**同一次改写**；映射表可查 | `numbering_not_first_appearance`、`numbering_gap` |
| **收得净** | 同 DOI 或同题名+同年才合并；题名同、年份不同 → 待确认，不合并 | `merge_basis_missing` + 歧义清单 |
| **对得上** | 悬空引用、孤立条目、缺字段逐条报告 | `dangling_citation`、`orphan_reference`、`metadata_incomplete` |

## 编号算法（合并后仍成立）

编号的**单位是记录，不是旧编号**。重复条目合并后，旧的 `[1]` 与 `[2]` 属于同一条记录，
两者都映射到同一个新编号——否则 `[2]` 会变成悬空引用。这条是本 Skill 开发中修掉的真实缺陷。

## 去重判据

| 情形 | 决策 |
|---|---|
| 同一 DOI（规范化后） | **合并**，依据 `doi_match` |
| 同题名 + 同年 | **合并**，依据 `title_year_match` |
| 同题名 + 不同年份/DOI | **不合并**，记为待作者确认（预印本 vs 正式版） |
| 不同 DOI | 永不合并 |
| 仅同作者 | 永不合并（同名作者的不同文献） |

## 校验项

| 检查 | 含义 |
|---|---|
| `dangling_citation` | 正文引用的编号在文献表中不存在 |
| `orphan_reference` | 文献表条目从未被引用 |
| `numbering_not_first_appearance` | 编号未按正文首现顺序 |
| `numbering_gap` | 重排后编号不连续 |
| `style_inconsistent` | 上标与方括号混用 |
| `metadata_incomplete` | 条目缺作者/题名/年份/刊名 |
| `merge_basis_missing` | 合并了条目却没给依据 |
| `weak_claim_match`（提示） | 引用句与被引题名无共同关键词，可能挂错位置 |

## 异常处理

| 情况 | 行为 |
|---|---|
| 找不到稿件 | `status: "failed"`，退出码 2 |
| 没有文献表也没有 .bib/.json | `status: "failed"`，说明缺什么 |
| 引用编号无法解析 | 保留在正文中并报 `dangling_citation`，不删除 |
| 条目缺字段 | `metadata_incomplete`，仍格式化输出，缺失处以 `n.d.` 等占位 |
| 题名相同年份不同 | 不合并，进 `uncertainty.ambiguous_duplicates` |

## 自查清单

1. `verification.status == "pass"`（或只剩需作者处理的项，且 `uncertainty` 已列出）。
2. 正文最大编号 == 文献表条目数（无悬空/孤立时）。
3. `merges.json` 的 `mapping` 里没有把两个不同记录映射到同一编号以外的情况。
4. 抽查 3 条 `citations.json`，按行号回原稿确认位置。
5. `candidates` 逐条看：确实只有作者能定夺。

## 示例

`examples/make_demo_case.py` 现场生成一份**合成稿件**（不是官方案例），刻意含：
首引即 `[3]`（须重排）、`[1]`/`[2]` 同 DOI 重复（须合并）、题名同而年份不同的一对
（须留待确认）、悬空 `[9]`、孤立 `[8]`、一条缺作者、一处上标混用、以及一处故意挂错的引用。
`tools/selftest.py` 一条命令验证该修的已修、该报的已报、五类篡改被拦。复现见 `README.md`。
