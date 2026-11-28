---
name: pdflit
description: "Parse a research paper PDF into a structured, page-located document model: reading order across two/three-column layouts, running headers and footers removed, footnotes separated, section hierarchy reconstructed, tables recovered as markdown plus HTML with merged cells, display and inline formulas kept with sub/superscript structure and Greek letters, figures paired with captions, and OCR fallback for scanned pages. Use when a case hands you a PDF (or a path to one) and asks for its text, sections, tables, formulas, figures, references, metadata, or any structured extraction of it — especially when the answer must cite the page and block it came from. Trigger on: 文献解析, 论文解析, PDF 解析, 提取全文, 提取表格, 提取公式, 章节结构, 双栏阅读顺序, 扫描件 OCR, parse this paper, extract the tables, read this PDF."
whenToUse: "The input contains a PDF research paper and the task asks for its content as data — full text, structure, tables, formulas, figures, references, or metadata — or asks a question that must be answered with page evidence from it."
---

# pdflit — 科研 PDF 结构化解析

把一份科研论文 PDF 解析成**可复核的结构化结果**：正文按正确阅读顺序、章节层级、表格行列、公式上下标、图表题注，并且**每个结论都能指回页码与矩形区域**。

## 何时用

输入里有 PDF 论文，且任务要的是它的**内容结构**，而不是对它的评价：

- 提取全文 / 指定章节 / 摘要 / 参考文献
- 提取表格（含合并单元格）成 Markdown / HTML / 结构化数据
- 提取公式，保留上下标与希腊字母，按编号对照
- 提取图表与题注、作者与单位、页眉页脚脚注
- 回答基于原文的问题，且要求给出页码/区块依据

不适用：PDF 是不可解析的加密文件（无密码）、纯图片且无 OCR 运行时、或任务其实要的是对论文的科学判断而非解析。

## 调用方式（一次调用，一次产出）

评测预算有限（64 次模型请求 / 900 秒），因此**不要**用多轮对话逐页翻 PDF。整个解析在一进程内完成：

```bash
python3 src/run_case.py --input /input --output /app/output
```

参数：

| 参数 | 默认 | 含义 |
|---|---|---|
| `--input DIR` | `/input` | 放 `case.json` 与 PDF 的目录 |
| `--output DIR` | `/app/output` | 产出目录 |
| `--pdf PATH` | 自动发现 | 直接指定 PDF，绕过 `case.json` 里的路径 |
| `--no-ocr` | 关闭 | 禁用 OCR 兜底（更快，但扫描页会没有文字） |
| `--max-pages N` | 全部 | 只解析前 N 页（大文件试跑用） |

产出：

| 文件 | 内容 |
|---|---|
| `result.json` | 按 `case.json` 的 `output_contract` 组织的答案 + `evidence` + `status` + `uncertainty` |
| `document.json` | 完整文档模型：每个文本块带 `page` / `bbox` / `kind` / `id` |
| `tables/<id>.md` | 每张表一份 Markdown |
| `run.log` | 读了什么、产出了什么、耗时 |

## 输出契约怎么满足

`case.json` 里的 `output_contract` 声明了要哪些字段。`run_case.py` **按字段名逐条解析**，不预设唯一 schema：

- 认得 `title` `authors` `abstract` `sections` `tables` `formulas` `figures` `references` `full_text` `page_count` 及其常见别名（大小写、下划线、复数都归一化）。
- 每个填上的字段在 `evidence` 里带 `page` / `bbox` / `confidence`。
- **解析不了的字段写 `null` 并进 `unresolved_fields`，附原因**，绝不编造。这是故意的：宁可少答，不可假答。

若 `case.json` 没有 `output_contract`，默认输出上述全部字段。

## 关键方法（为什么它比直接抽文本强）

1. **阅读顺序**：先从垂直覆盖率找出栏间空白（真栏缝在整栏高度上都是空的），再把跨栏元素当作分带边界，带内按栏左→右、栏内上→下。避免双栏被逐行交错。
2. **页眉页脚**：在页边区域内跨页重复的字符串，以及孤立的页码，标为 `headerfooter` 并从正文流剔除（`reason` 记录判定依据）。
3. **脚注**：字号小于正文且在正文列底端之下者，标为 `footnote`，保留但不混入正文。
4. **章节**：由编号模式（`1` / `1.1` / `1.1.1`）、字号相对正文、粗体、已知标题词共同判定层级；输出层级与页码。
5. **表格**：优先用矢量线条推定网格，线条不足时退化到文本投影；单元格按坐标聚类，能推出跨行跨列时写 `rowspan`/`colspan`，同时给 `confidence`。表格区域内的文字从正文流剥离，避免表格被读成左右两栏。
6. **公式**：按数学字体（CMMI/CMSY/CMR/STIX…）与数学字符识别；跨行的上下标按基线与字号差转成 `_{}` / `^{}`；希腊字母与运算符映射为 LaTeX 名；末尾 `(n)` 作为公式编号抽出。**不声称输出可直接编译的 TeX**，只保证结构可继续处理。
7. **图**：栅格图与矢量图都识别，按"图注在图下方"配对；只有图注没有图时记为 `vector` 来源。
8. **扫描页**：一页文字不足 120 字符且图像覆盖面积大时，渲染 200 dpi 走 RapidOCR，识别行标 `source: "ocr"` 并带置信度，**不与文字层混为一谈**。

## 异常处理

| 情况 | 行为 |
|---|---|
| PDF 加密且空密码打不开 | `status: "failed"`，`needs_password: true`，不产出假内容 |
| 找不到 PDF | `status: "failed"`，`reason` 说明"输入目录无 PDF"，退出码 2 |
| 扫描页且 OCR 不可用 | 该页记 `warnings`，其他页照常，整体 `status: "partial"` |
| 表格置信度低 | 保留但标 `low_confidence_table`，进 `uncertainty` |
| 字段无法解析 | 写 `null` + `unresolved_fields` 原因 |
| 解析器崩溃 | 写 `status: "failed"` 与 traceback，不写半成品 |

`status` 三态：`ok` / `partial` / `failed`。**`partial` 必须能看出缺什么**。

## 自查清单

产出后按顺序核对：

1. `result.json` 的 `status` 与 `unresolved_fields` 是否一致（有未解字段就不该是 `ok`）。
2. `quality.pages` 是否等于 PDF 实际页数；`quality.columns_by_page` 是否符合肉眼所见（双栏论文不该出现 1 栏）。
3. `quality.lines_by_kind.headerfooter` 是否非零（有页眉页脚的论文应当非零）。
4. 抽查 `document.json` 任一 block 的 `page` + `bbox`，回原页确认文字位置。
5. `tables[].markdown` 的列数是否与表头一致。
6. 有扫描页时 `quality.scanned_pages` 是否与 `uncertainty` 中 `ocr_used` 对应。

## 依赖

`PyMuPDF`（必需）、`rapidocr-onnxruntime`（可选，OCR 兜底）、`jsonschema`（仅在本地校验 manifest 时需要）。版本与安装见 `README.md`；`environment/resources.yaml` 声明运行时入口。

## 示例

`examples/case.example.json` 与 `examples/result.example.json` 是一组**示例输入输出**，用 `examples/make_demo_pdf.py` 现场生成的合成双栏论文演示，**不是官方案例结果**。复现方式见 `README.md`。
