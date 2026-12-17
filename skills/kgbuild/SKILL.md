---
name: kgbuild
description: "Build a queryable, evidence-bound knowledge graph from a corpus of research papers: extract entities (papers, authors, methods, materials, metrics, tasks, datasets, quantities) and relations (uses, based_on, outperforms, consistent_with, contradicts, evaluates_on) with the rule and the verbatim quote behind each, align entities across papers only on positive evidence, keep a recorded decision for every refused merge, and answer real queries with their source paragraphs. Use when a case supplies paper text and asks for a knowledge graph, entity/relation extraction, cross-paper alignment, evidence binding, or graph queries. Trigger on: 知识图谱, 文献图谱, 实体关系抽取, 实体对齐, 关系抽取, 证据绑定, 图谱查询, 增量更新, knowledge graph, entity linking, relation extraction, evidence grounding, graph query."
whenToUse: "The input is a corpus of one or more paper texts (JSON paragraph records or similar) and the task asks for entities, relations, a graph export, cross-paper entity alignment, evidence for each claim, or queries over the resulting graph."
---

# kgbuild — 文献知识图谱：抽得准、连得对、对得齐、回得去

把一批论文正文转成**带证据的节点与边**，并保证四件事：**抽得准、连得对、对得齐、查得到回得去**。

核心立场：宁可图小，也要每个元素都有原文依据；宁可记录"不合并"，也不做没有依据的合并。

## 何时用

- 从论文正文抽取实体（作者、方法、材料、指标、任务、数据集、数值）与关系
- 跨篇对齐别名/缩写，需要区分"该合并"与"同名不该合并"
- 每条节点/边都要能回到具体段落与原文短引
- 需要实际可跑的查询（哪些论文提到 X、A 与 B 什么关系、哪些关系有多篇支持）

不适用：只有图像没有文字、没有段落标识的纯自由文本、或任务其实要的是摘要/评价而非结构化。

## 调用方式

> 输出目录必须传 `/app/output`（评测从该目录取 result.json 与产物）；Skill 通常安装在 `/skills/weekly-skill`；根目录与 `src/` 各有一份 `run_case.py` 入口。

```bash
python3 run_case.py --input /input --output /app/output
```

一次调用完成：加载语料 → 抽取 → 跨篇对齐 → 装配 → 校验 → 查询 → 导出。

| 参数 | 默认 | 含义 |
|---|---|---|
| `--input DIR` | `/input` | 含 `case.json`、`corpus-manifest.json`、`material.json`、`primary/secondary-material.json` 等 |
| `--output DIR` | `/app/output` | 产出目录 |
| `--max-paragraphs N` | 全部 | 只处理前 N 段（试跑用） |

产出：

| 文件 | 内容 |
|---|---|
| `graph.json` | 节点、边、对齐决策、未解析端点、统计 |
| `nodes.csv` / `edges.csv` | 便于表格工具打开的节点表与边表（边表含 paragraph_id 与原文短引） |
| `graph.md` | 人可读图谱 + 对齐决策表 |
| `queries.json` | 已执行的查询：答案、证据、无法确定项 |
| `verification.json` | 引文逐字核验、覆盖与不变量检查 |
| `result.json` | 按 `case.json` 的 `output_contract` 组织的答案 + `status` + `uncertainty` |

## 位置约定（务必遵守）

**证据位置是组织方给出的 JATS 段落 ID（`paragraph_id`），不是 PDF 页码。** 本类语料不含页码，
因此本 Skill 不产出、也不允许任何 `page` 字段；`corpus.audit_positions()` 会在打包前拦下任何
试图写页码的实现。不得把自建渲染页称为"原 PDF 第 1 页"。

## 关键方法

1. **规则可审计**。每条实体/关系都记录命中规则（`acronym_expansion`、`outperforms`、
   `reports_quantity` …）、段落 ID、句子序号、字符区间与原文短引。评审可直接用规则复核。
2. **引文逐字校验**。`verify()` 要求每条证据的 `quote` 是其所属段落的**逐字子串**；
   改写、转述、"看起来像原文"的引文都会 `quote_not_verbatim`。
3. **跨篇对齐要正面证据**。同篇同形即同一节点；跨篇合并只在**同一缩写展开为同一全称**时进行。
   仅共享泛化词（"the model"、"a film"、"accuracy"）不构成合并依据，这类候选记为
   `not_merged` 并附原因。
4. **同一缩写不同展开 = 明确冲突**。如 `TC` 在一篇是 Thermal Conductivity、另一篇是
   Tumor Classifier，会生成一条 `not_merged` 冲突决策，而不是悄悄分成两个孤立节点。
5. **不做重复节点**。缩写已在同篇展开后，其后的裸缩写只作为同一节点的补充证据；
   "X Model" 与 "X" 通过尾缀归一指向同一节点。
6. **未解析端点不硬塞**。关系端点找不到节点时进 `unresolved_endpoints` 并在结果里报出，
   而不是挂到任意节点上凑数。
7. **不把共现当关系**。只抽取谓词在句中明确出现的关系；共现、综述转述、推测都不建边。

## 输出契约

`case.json` 的 `output_contract` 声明字段，`run_case.py` 按名解析：

`graph` / `nodes` / `entities` / `edges` / `relations` / `queries` / `alignment` /
`merges` / `papers` / `corpus` / `verification` / `checks` / `evidence` / `stats`。

未声明的字段名不猜，写 `null` 进 `unresolved_fields` 附原因。

`status` 三态：`ok`（校验无错误）/ `partial`（有警告、有未解析端点、语料有问题）/
`failed`（没有可用段落）。

## 异常处理

| 情况 | 行为 |
|---|---|
| 找不到段落记录 | `status: "failed"`，`reason` 说明，退出码 2 |
| 某篇论文声明了但没有段落 | `warnings` 记录，该篇保留为零证据节点 |
| JSON 形状不认识 | 该文件记 `warnings` 并跳过，不猜结构 |
| 关系端点无法解析 | 进 `unresolved_endpoints` + `uncertainty`，不硬连 |
| 引文非逐字 | `quote_not_verbatim` 错误，`status: partial` |
| 出现页码字段 | `page_position_claimed` 错误 |

## 自查清单

1. `verification.status == "pass"`，`quotes_checked > 0`。
2. `graph.json` 里没有任何 `page` 字段（位置一律 `paragraph_id`）。
3. `quality.nodes` 与 `stats.nodes` 一致；`edges` 每条都有证据。
4. `alignment_decisions` 里既能看到 `merged` 也能看到 `not_merged`，且各有理由。
5. `queries_executed >= 3`，每条查询都带 `evidence` 与 `undetermined`。
6. `uncertainty` 列出了未解析端点与语料警告。

## 依赖

仅需 Python 3.10+ 标准库（`re`、`json`、`csv`、`hashlib`）。**无第三方依赖，无需 PDF 库**：
本类案例提供的是段落文本，不是 PDF。

## 示例

`examples/make_demo_corpus.py` 现场生成一份**合成双论文语料**（不是官方案例），
刻意包含三种对齐结局：GBM 同展开可合并、TC 不同展开不可合并、以及泛化词不合并。
`tools/selftest.py` 一条命令验证正例通过并拦住三种篡改。复现见 `README.md`。
