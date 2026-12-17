---
name: nanopub
description: "Turn a paper's conclusions into nanopublications: each conclusion split into atomic assertions with one controlled predicate, each assertion bound to a minimal verbatim evidence span with page, bbox and character offsets, and each nanopublication serialised as N-Quads, TriG and JSONL with assertion, provenance and publication-info graphs. Use when a case supplies a paper and asks for nanopublications, atomic claim extraction, evidence binding, RDF export, or a machine-readable claim table. Trigger on: nanopublication, 纳米出版物, 断言拆解, 原子断言, 证据绑定, 来源追溯, RDF 导出, N-Quads, TriG, atomic claims, claim extraction, evidence linking."
whenToUse: "The input is a paper (PDF) and the task asks for atomic claims, nanopublications, RDF/N-Quads/TriG export, evidence-bound assertions, or a machine-readable claim table with provenance."
---

# nanopub — 从论文到可机读的原子断言

把论文里的结论拆成**一条条能独立判断真假的断言**，每条绑定**最小充分证据**，
再导出成**N-Quads / TriG / JSONL** 三份结构。

核心立场：**拆不出来的话，就不硬拆。** 谓词对不上受控词表、或动词后没有客体的子句，
会被记入 `skipped_clauses` 并说明原因，而不是塞进一个看起来成立的断言。
宁可少一条，也不产出无法判断真假的一条。

## 何时用

- 论文要转成 nanopublication / 原子断言 / 可机读的知识单元
- 需要每条断言带证据片段、页码、bbox 与来源元数据
- 需要 RDF 导出（N-Quads / TriG），供下游程序直接解析

不适用：没有文字层且 OCR 不可用的扫描件、加密无密码 PDF、或任务要的是摘要而不是断言。

## 调用方式

> 输出目录必须传 `/app/output`（评测从该目录取 result.json 与产物）；Skill 通常安装在 `/skills/weekly-skill`；根目录与 `src/` 各有一份 `run_case.py` 入口。

```bash
python3 run_case.py --input /input --output /app/output [--max-claims N]
```

一次调用完成：解析 PDF → 分句 → 拆原子断言 → 绑定最小证据 → 构建纳米出版物 →
序列化 → 校验 → 导出。

| 产出 | 内容 |
|---|---|
| `nanopubs.nq` | N-Quads，一行一个四元组，机器可读的主格式 |
| `nanopubs.trig` | 同样的三元组按图分组，供 RDF 工具与人工阅读 |
| `nanopubs.jsonl` | 一行一个纳米出版物（断言/证据/来源/图名） |
| `assertions.csv` | 扁平断言表，便于表格工具审阅 |
| `verification.json` | 原子性、证据、可追溯、序列化检查 |
| `result.json` | 契约字段 + `status` + `uncertainty` |

依赖：`PyMuPDF`（必需）、`rapidocr-onnxruntime`（可选，扫描页 OCR）。

## 纳米出版物结构

每个纳米出版物有四张命名图：

| 图 | 内容 |
|---|---|
| `#head` | `np:hasAssertion` / `hasProvenance` / `hasPublicationInfo` 指向另外三张图 |
| `#assertion` | 主体 `npx:<relation>` 客体，外加断言的再化（subject/predicate/object/claimText/polarity/condition/quantity） |
| `#provenance` | `prov:wasDerivedFrom` 论文 IRI、证据引文、章节、页码、bbox、字符区间、证据类型、抽取规则 |
| `#pubinfo` | 生成时间、生成者、标题、作者、年份、DOI、文件摘要、版本 |

词表用本项目自己的 `npx:` 命名空间（`https://w3id.org/nanopub-lite/vocab#`），
不假借他人命名空间——用别人的 IRI 编造词项比自定义更糟。

标识符由「文件摘要 + 断言文本 + 证据片段」哈希得到，同一文件同一断言重复运行得到同一 IRI。

## 受控谓词（10 个）

`increases_with` `decreases_with` `outperforms` `consistent_with` `contradicts`
`is_defined_as` `measured_at` `applies_to` `does_not_apply_to` `reports_value`
`affects` `has_property` `split_into` `collected`

匹配不到的子句记 `skipped_clauses`，理由写清楚，不强行映射。

## 四项焦点与校验

| 题面焦点 | 机制 | 校验项 |
|---|---|---|
| **拆得细** | 一条断言 = 一个受控谓词 + 一个客体 + 无并列新主语 | `not_atomic` |
| **对得上** | 证据 = 该子句本身，是原句的逐字子串，且覆盖主体与客体的关键词 | `evidence_not_verbatim`、`evidence_does_not_cover_claim` |
| **追得回** | 标题/作者/年份/摘要齐全，每条都链接到论文 IRI | `missing_traceability` |
| **读得懂** | N-Quads 每行四元组、项合法、图为 IRI；四张图齐全 | `bad_nquads`、`missing_graph` |

另加两条针对"把正确结论变成过宽结论"的检查：

- `condition_dropped`：原句有前提/限定条件，断言没有保留；
- `evidence_location_missing`：缺页码或 bbox。

## 异常处理

| 情况 | 行为 |
|---|---|
| 输入无 PDF | `status: "failed"`，退出码 2 |
| PDF 解析崩溃 | `status: "failed"` + traceback，不产出半成品 |
| 谓词未映射 / 动词后无客体 | 记入 `skipped_clauses` + 原因；不硬造断言 |
| 断言非原子 | `not_atomic` 错误，`status: partial` |
| 序列化损坏 | `bad_nquads` 错误 |
| 来源缺年份/DOI | `missing_traceability` 错误 |

## 自查清单

1. `verification.status == "pass"`，`atomicity_rate == 1.0`。
2. `nanopubs.nq` 行数与 `verification.nquad_lines` 一致；每行 4 项 + `.`。
3. `nanopubs.jsonl` 行数 == `quality.nanopublications`。
4. 抽查 3 条断言，按 `page` + `bbox` 回原 PDF 核对证据片段。
5. `skipped_clauses` 逐条看理由，确认没有被硬拆的痕迹。

## 示例

`examples/make_demo_pdf.py` 现场生成一篇**合成论文**（不是官方案例），含 DOI 与年份、
带单位的数值、显式前提条件、以及"does not apply"式的否证句。
`tools/selftest.py` 一条命令验证干净结果通过、五类篡改被拦。复现见 `README.md`。
