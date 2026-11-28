---
name: notecard
description: "Turn a research paper PDF into section-aligned, evidence-anchored structured notes: an outline that follows the paper's own headings in order, a six-field paper card (research question, data, method, preconditions, findings, limitations), and searchable knowledge points — every entry a verbatim sentence with its section, page, bbox and paragraph index. Use when a case supplies a paper and asks for a summary, structured notes, a paper card, section summaries, knowledge points, or a comparable record across papers. Trigger on: 文献总结, 结构化笔记, 论文卡片, 章节总结, 知识点, 阅读笔记, 笔记模板, structured notes, paper card, section summary, literature notes."
whenToUse: "The input is a research paper PDF and the task asks for a summary, structured or reusable notes, a face-value paper card, per-section summaries, or knowledge points that must be traceable back to the text."
---

# notecard — 文献总结与结构化笔记

把一篇论文变成**与章节对齐、可逐条回原文**的笔记：大纲跟着论文自己的标题走，
卡片六个字段各有出处，知识点是原文句子加锚点。

核心立场：**笔记是抽取式的。** 每条笔记都是原文里的一句话，附章节、页码、段落序号与 bbox。
改写过的"看起来像原文"的句子会被校验判错——这是「找得回」能成立的前提。

## 何时用

- 一篇论文要出结构化笔记 / 论文卡片 / 章节摘要 / 知识点清单
- 多篇论文要能并排比较（同一套字段）
- 笔记要能被下一次阅读或写作直接检索、引用

不适用：输入不是 PDF 或没有文字层且 OCR 不可用、加密无密码、或任务要的是对论文的学术评价而非笔记。

## 调用方式

```bash
python3 src/run_case.py --input /input --output /app/output [--title "笔记标题"]
```

一次调用完成：解析 PDF → 段落单元（带章节上下文）→ 修辞角色 → 六字段卡片 →
章节对齐大纲 → 知识点 → 索引 → 校验 → 导出。

| 产出 | 内容 |
|---|---|
| `notes.md` | 人读版：卡片表 + 章节大纲 + 知识点 |
| `card.json` | 六字段卡片，每字段带锚点或显式标记未报告 |
| `outline.json` | 每章节一条，**按论文原顺序** |
| `notes.jsonl` | 一行一条笔记，便于检索与下游复用 |
| `index.json` | 词 → 笔记 id |
| `verification.json` | 锚点、逐字引文、大纲顺序、卡片支撑 |
| `result.json` | 契约字段 + `status` + `uncertainty` |

依赖：`PyMuPDF`（必需）、`rapidocr-onnxruntime`（可选，扫描页 OCR）。

## 锚点格式

每条笔记、每个卡片字段都带同一结构的锚点：

```json
{"section": "Results", "section_index": 5, "page": 2,
 "bbox": [64.0, 320.1, 531.0, 372.8], "paragraph_index": 0,
 "unit_id": "s06-p01", "quote": "原文里的这一句"}
```

锚点可被双重核对：引文必须是该段落的**逐字子串**，且该段落必须位于所称的页码与矩形内。

## 关键方法

1. **对得上**：大纲从论文自身的标题派生，并校验它们是否按论文顺序构成**有序子序列**。
   套用通用模板、或把章节重排，都会触发 `outline_not_aligned`。
2. **留得住**：六字段卡片（研究问题、数据、方法、前提条件、主要发现、局限）逐字段找证据；
   找不到就标 `not_reported` 并保留**给读者的问题**，不补写。
   一个段落可以同时承载多个角色（同一段既述数据又述前提条件），角色判定按段落而非全文。
3. **找得回**：每条笔记与每个字段都带章节 + 页码 + 段落序号 + bbox + 逐字引文。
4. **用得上**：`notes.jsonl` 一行一条、`index.json` 词到笔记的映射，可直接被检索或被下一篇论文复用。

## 校验项

| 检查 | 含义 |
|---|---|
| `quote_not_verbatim` | 笔记文本不是所指段落的逐字子串（改写/编造） |
| `anchor_unresolved` | 锚点的章节或段落不存在，或缺页码/bbox |
| `anchor_missing` | 笔记完全没有锚点 |
| `outline_not_aligned` | 大纲章节不是论文标题的有序子序列 |
| `card_field_unsupported` | 字段标为已记录却无锚点，或标为未报告却没有给读者问题 |

## 异常处理

| 情况 | 行为 |
|---|---|
| 输入目录无 PDF | `status: "failed"`，`reason` 说明，退出码 2 |
| PDF 解析崩溃 | 写 `status: "failed"` + traceback，不产出半成品笔记 |
| 某卡片字段无证据 | 标 `not_reported` + 问题，`status: partial` |
| 大纲未能完全对齐 | 记 `outline_alignment` 并进 `uncertainty` |
| 扫描页 | 走 OCR，引文来源标注为识别文本；整体 `partial` |

## 自查清单

1. `verification.status == "pass"`，`quotes_checked > 0`。
2. `verification.outline_alignment == 1.0`（大纲与论文顺序一致）。
3. `quality.card_fields_present` 与卡片实际状态一致；缺的字段都带问题。
4. 抽查 3 条笔记，按 `page` + `bbox` 回原 PDF 核对位置。
5. `notes.jsonl` 行数 == `quality.notes`；`index.json` 能搜到关键术语。

## 示例

`examples/make_demo_pdf.py` 现场生成一篇**合成论文**（不是官方案例），章节顺序刻意设计为
Abstract → … → Limitations → Conclusion，每类角色各有一段，另有数值与定义供知识点锚定。
`tools/selftest.py` 一条命令验证干净笔记通过、四类篡改被拦。复现见 `README.md`。
