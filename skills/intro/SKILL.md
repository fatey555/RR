---
name: intro
description: "Draft an Introduction and Related Work section from this paper's own material plus a corpus of prior work: group related work by technical route and compare members on the same dimensions (claim, conditions, limitation), derive the research gap from what the cited works say they cannot do, tie every contribution to a field of the paper's material, and keep an evidence record per sentence. Citations may only name corpus items and restatements must be the source's own verbatim sentences. Use when a case supplies a paper's facts and a literature corpus and asks for an introduction, related work, research gap, contributions or citation coverage. Trigger on: 引言, 相关工作, 研究背景, 研究空白, 贡献, 文献综述, introduction, related work, background, research gap, contributions, literature review."
whenToUse: "The input is this paper's material (title/method/results/figures) plus a corpus of related works with abstracts, and the task asks for an introduction and related-work section with citations."
---

# intro — 引言与相关工作写作

从**本文材料**与**相关文献库**出发，写出四部分可继续编辑的引言：
研究背景、相关工作、研究空白、贡献。每句都带证据记录。

核心立场：**转述他人工作，就用他人的原句。** 不把摘要改写成流畅的中文再声称是别人说的——
改写是误归属最容易藏身的地方。语料里没有的工作，一律不引。

## 何时用

- 要起草或重写引言与相关工作
- 要把一组文献按路线分组比较，并从其局限推出研究空白
- 要核对贡献条目是否与本文方法/图表/结果一一对应

不适用：没有文献库（无法支撑相关工作）、要求综述全领域（本 Skill 只处理给定语料）。

## 调用方式

> 输出目录必须传 `/app/output`（评测从该目录取 result.json 与产物）；Skill 通常安装在 `/skills/weekly-skill`；根目录与 `src/` 各有一份 `run_case.py` 入口。

```bash
python3 run_case.py --input /input --output /app/output
```

| 产出 | 内容 |
|---|---|
| `introduction.md` | 引言草稿：背景 / 相关工作 / 研究空白 / 贡献 |
| `claims.json` | 每句一份证据：语料片段、本文材料字段、或标为作者判断 |
| `groups.json` | 按路线分组，每组含各工作的结论、条件、局限 |
| `coverage.json` | 语料中哪些被引用、哪些没有 |
| `verification.json` | 引用、逐字、空白依据、贡献对照、空转铺垫检查 |
| `result.json` | 契约字段 + `status` + `uncertainty` |

**仅依赖 Python 标准库。**

## 四个焦点与本 Skill 的做法

| 题面焦点 | 做法 | 校验项 |
|---|---|---|
| **立得住** | 背景句锚定在具体被引工作的路线上，不写"近年来受到广泛关注" | `boilerplate_background` |
| **分得清** | 按路线分组，组内同一维度（结论/条件/局限）横向比较 | `groups.json` 结构 |
| **说得实** | 空白 = 已引工作自述局限的并集；本文切入点单列为 self 陈述 | `gap_without_basis` |
| **对得上** | 每条贡献指向本文材料的具体字段（方法/结果/图表） | `contribution_unsupported` |

另有 `unknown_citation`（引了语料外的工作）、`evidence_not_verbatim`（转述不是原文）、
`claim_without_citation`（描述他人工作却不给引用）。

## 证据模型

一句话只允许是三类之一：

| 类型 | 含义 | 检查方式 |
|---|---|---|
| `corpus` | 他人工作的原句 | 必须是该条目标题/摘要的**逐字子串** |
| `self` | 本文材料里的字段 | 必须指向 `method` / `results[i]` 等真实字段 |
| `judgment` | 作者判断 | 不伪装成事实，列入 `uncertainty.author_judgment` |

## 异常处理

| 情况 | 行为 |
|---|---|
| 没有文献库 | `status: "failed"`，退出码 2 |
| 文献条目无摘要 | 无法逐字转述 → 不引用，进 `coverage.uncited` 并说明 |
| 本文材料缺失 | 背景与贡献缺依据 → 相应部分说明"材料不足"，`status: partial` |
| 引用了语料外编号 | `unknown_citation` 错误 |
| 语料某条未被引用 | 警告而非错误——可能确实无关，作者应知道 |

## 自查清单

1. `verification.status == "pass"`，四个部分齐全。
2. `claims.json` 每条 `corpus` 证据的 `snippet` 都能在对应摘要里搜到。
3. `coverage.json` 的 `uncited` 逐条看：确实无关，还是漏引。
4. 每条贡献回到 `paper.json` 的字段与图表编号。
5. 通读背景首句：是否指向具体路线，而不是重要性铺垫。

## 示例

`examples/make_demo_case.py` 现场生成一份**合成案例**（不是官方案例）：三条技术路线各两篇、
多篇摘要含明确局限（用于推导空白）、一条只有题名没有摘要（无法逐字转述，须报为未引用）、
以及带图号的结果字段。`tools/selftest.py` 一条命令验证正面通过 + 五类坏引言被拦。
