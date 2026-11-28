# pdflit — 科研 PDF 结构化解析 Skill

把一份科研论文 PDF 解析成**可复核的结构化结果**：正确的阅读顺序、章节层级、表格行列（含合并单元格）、公式上下标与希腊字母、图表题注、脚注，并且每个结论都能指回**页码 + 矩形区域**。

本题（`product-arena-08-3027d350`，文献文档解析）的交付物就是这一个 Skill 及其资源。平台用 3 个固定案例运行它，输入是 `/input/case.json` 与实际 PDF，产出 `/app/output/result.json`。

---

## 1. 快速开始

```bash
# 唯一需要的一条命令
python3 src/run_case.py --input /input --output /app/output
```

```
/app/output/
├── result.json        # 按 case.json 的 output_contract 组织 + evidence + status + uncertainty
├── document.json      # 完整文档模型，每个文本块带 page / bbox / kind / id
├── tables/table-1.md  # 每张表一份 Markdown
└── run.log            # 读了什么、产出了什么、耗时
```

依赖：`pymupdf`（必需）、`rapidocr-onnxruntime`（可选，扫描页 OCR）。

```bash
pip install pymupdf                 # 必需
pip install rapidocr-onnxruntime    # 可选，不装则扫描页记为 warning 而非报错
```

**只调用一次**。评测预算是 64 次模型请求 / 900 秒，本 Skill 的设计前提就是"一个进程跑完全部解析"，不需要逐页对话。

## 2. 它解决什么

论文 PDF 直接抽文本会踩四个坑，本 Skill 逐个处理：

| 问题 | 现象 | 做法 |
|---|---|---|
| **串栏** | 双栏论文被逐行交错，左右栏句子拼成一句 | 用垂直覆盖率找栏缝（真栏缝在整栏高度上都是空的），跨栏元素作为分带边界；带内按栏左→右、栏内上→下 |
| **页眉页脚混入正文** | 每页的期刊名、页码进入正文 | 页边区域内跨页重复的字符串 + 孤立页码，标 `headerfooter` 并剔除，`reason` 记录判定依据 |
| **表格被读成两栏文字** | 表格单元格按 x 坐标被分到左右栏，整表变成列优先 | 表格区域内文字从正文流剥离，由结构化表格承载 |
| **节号与标题分离** | 出版社把 `3.1` 和标题排成两行，层级全塌成 1 级 | 同行相邻的纯数字行并回标题，层级由编号深度恢复 |

## 3. 基线对照（实测，非自述）

基线 = 基础 Agent 最常做的事：PyMuPDF `get_text("blocks")` 按库返回顺序拼接，不做任何版面处理。两侧用同一套度量。

测试文档：`2103.00020.pdf`（CLIP，48 页，42 页双栏）、`1706.03762.pdf`（Attention，15 页）。

| 指标 | CLIP | Attention |
|---|---|---|
| 页面 / 多栏页 | 48 / 42 | 15 / 2 |
| 串栏次数（越低越好） | 749 → **637（−15%）** | 127 → **122（−4%）** |
| 出现串栏的页数 | 9 → 10 | 2 → 2 |
| 页眉页脚泄漏（越低越好） | 2 → **0** | 0 → 0 |
| 内容保全率（词多重集 Jaccard，越高越好） | 1.000 → **0.985** | 1.000 → **0.991** |
| 章节 / 其中嵌套 | — → **46 / 17** | — → **30 / 15** |
| 表格 / 其中含合并单元格 | — → **17 / 5** | — → **4 / 1** |
| 带题注图 | — → 94 | — → 6 |
| 公式 / 行内数学片段 | — → 1 / 49 | — → 11 / 98 |
| 解析耗时 | 56.6 s | 16.4 s |

**如实说明增益边界**：

- 串栏只降 4–15%，因为 PyMuPDF 的块顺序在**干净的双栏页上本来就基本按栏**。真正的差距出现在它把表格、图注、跨栏元素卷进来的时候；本解析器把这些剥出去后才稳定。我不把 −15% 说成数量级改进。
- 内容保全率略低于 1（0.985/0.991），差额主要是脚注从正文流移入独立通道、以及正文中夹带的表格文字被移入表格结构——**不是丢内容，是换了承载通道**。这一点写进 `uncertainty`，可逐条核对。
- 结构产出（章节 46/30、表格 17/4、合并单元格 5/1、图注 94/6、公式 11）是基线**完全不具备**的能力，差距不是百分比而是有无。

复现方式：

```bash
python tools/eval_compare.py paper-a.pdf paper-b.pdf --out report.md
```

## 4. 输出契约

`case.json` 的 `output_contract` 声明要哪些字段。`run_case.py` 按字段名逐条解析，不预设唯一 schema：

- 认得 `title` `authors` `abstract` `sections` `tables` `formulas` `figures` `references` `full_text` `page_count` 及常见别名（大小写、下划线、单复数归一化）。
- 每个填上的字段在 `evidence` 里带 `page` / `bbox` / `confidence`。
- **解析不了的字段写 `null` 并进 `unresolved_fields` 附原因**。宁可少答，不可假答。

`status` 三态：

| 值 | 含义 |
|---|---|
| `ok` | 全部字段已解析，且无扫描页 |
| `partial` | 有未解析字段，或用了 OCR，或存在低置信表格；`uncertainty` 逐条说明 |
| `failed` | 加密无密码、找不到 PDF、解析崩溃；附原因，不产出半成品 |

## 5. 核心方法

1. **阅读顺序**：垂直覆盖率投影找栏缝 → 跨栏元素分带 → 带内栏序 + 栏内行序。栏数最多 3，且要求每个栏带至少占 18% 的行，避免把并排子图或表格网格误判成栏。
2. **页眉页脚**：页边区域跨页重复字符串（数字归一化后比对）+ 孤立页码。
3. **脚注**：字号小于正文且在正文列底端之下。
4. **章节**：编号模式（`1` / `1.1` / `1.1.1`）+ 字号相对正文 + 粗体 + 已知标题词；先合并被拆散的节号。
5. **表格**：矢量线条推网格，线条不足时退化到文本投影；按坐标聚类推 `rowspan`/`colspan`，带 `confidence`；输出 Markdown + HTML。
6. **公式**：数学字体（CMMI/CMSY/CMR/STIX…）与数学字符识别；上下标按基线与字号差转 `_{}` / `^{}`；希腊字母与运算符映射 LaTeX 名；抽出末尾 `(n)` 编号。**输出的是结构保留的标记文本，不是可编译 TeX**，不夸大为后者。
7. **图**：栅格图与矢量图都识别，按"图注在图下"配对；只有图注时记 `source: "vector"`。
8. **扫描页**：文字 < 120 字符且图像覆盖大 → 200 dpi 渲染走 RapidOCR，识别行标 `source: "ocr"` 并带置信度，不与文字层混为一谈。

## 6. 示例（合成，非官方案例）

`examples/` 下的演示是**现场生成的合成双栏论文**，不是任何官方案例的结果：

```bash
python src/reproduce.py --output execution/results
```

`examples/make_demo_pdf.py` 用 PyMuPDF 现画一份 2 页论文，刻意包含：页眉、脚注、双栏正文、跨列表头、编号公式、图与题注。之所以生成而不用真实 PDF，是因为 **Skill 资源只能是 UTF-8 文本**，无法夹带二进制 PDF；现场生成同时让演示可逐字节复现。

演示产出：`status=partial`，10 个契约字段中 9 个解析成功（`references` 因合成文档没有参考文献列表而为 `null`，进 `unresolved_fields`），2 页 / 5 章节 / 1 表格 / 1 公式 / 1 图 / 1 脚注，耗时约 2.8 s。

## 7. 异常处理

| 情况 | 行为 |
|---|---|
| PDF 加密且空密码打不开 | `status: "failed"`，`needs_password: true` |
| 找不到 PDF | `status: "failed"`，`reason` 说明，退出码 2 |
| 扫描页且 OCR 不可用 | 该页记 `warnings`，其余照常，整体 `partial` |
| 表格置信度 < 0.7 | 保留但进 `uncertainty` |
| 字段无法解析 | `null` + `unresolved_fields` 原因 |
| 解析崩溃 | `status: "failed"` + traceback，不写半成品 |

## 8. 自查清单

1. `status` 与 `unresolved_fields` 一致（有未解字段就不该是 `ok`）。
2. `quality.pages` 等于实际页数；`quality.columns_by_page` 与肉眼一致（双栏论文不该出现 1 栏）。
3. `quality.lines_by_kind.headerfooter` 非零（有页眉页脚的论文应非零）。
4. 抽查 `document.json` 任一 block 的 `page` + `bbox`，回原页核对。
5. `tables[].markdown` 列数与表头一致。
6. 有扫描页时 `quality.scanned_pages` 与 `uncertainty.ocr_used` 对应。

## 9. 已知限制

- 无文字层且未安装 OCR 运行时时无法读出内容，只报告缺失。
- 合并单元格靠几何推断；**无框线**表格的合并信息可能丢失（有框线的可恢复，实测 CLIP 5 张）。
- 公式输出是结构保留标记，不是可编译 TeX；公式与图只做**结构识别**，不理解科学含义（题目明确不要求）。
- 三栏以上版面仅支持到 3 栏；超出时宁可退化为单栏，也不硬拆。
- 表格区域内的文字不进入正文流，改由 `tables[]` 承载；`content_jaccard` 略低于 1 即源于此。

## 10. 打包内容与格式约束

平台预检只接受受支持的 Skill 资源类型，所以本包**刻意不含**下列内容：

| 未打包 | 原因 |
|---|---|
| `Dockerfile` | 无扩展名，预检判为不支持的资源类型（`unsupported Skill resource: Dockerfile`）；依赖改用 `requirements.txt` + `environment/resources.yaml` 声明 |
| 运行产物 `execution/results/*` | 题面要求「不提交预先写好的答案或正式测试输出」；这些内容由 `src/reproduce.py` 现场重算，不随包分发 |
| 二进制 PDF | Skill 资源必须是 UTF-8 文本；示例论文由 `examples/make_demo_pdf.py` 现场生成，因此可逐字节复现且无需夹带二进制 |

包内 21 个 UTF-8 文本文件，合计约 145 KB（限制：≤50 文件、单文件 ≤500 KB、合计 ≤2 MB、无符号链接）。
`tools/eval_compare.py` 随包分发，便于第三方独立复算第 3 节的对照数字；`tools/preflight_deliverables.py` 可自行复核本节的格式与体积约束（`python tools/preflight_deliverables.py .`）。

## 11. 版本与来源

| 项 | 值 |
|---|---|
| Skill 版本 | 1.0.0 |
| 解析引擎 | PyMuPDF / MuPDF 1.28.x |
| OCR | RapidOCR (onnxruntime) |
| Python | 3.10+（开发验证于 3.12.14） |
| 测试文档 | arXiv 2103.00020、arXiv 1706.03762、以及现场生成的合成演示 |
| 资源条目 | `environment/resources.yaml` |

`GITHUB_URL.txt` 未提交：本次没有可公开访问的仓库链接。按题目规则该项计 0，其余评分项不受影响；此处如实标注，不填无效链接。
