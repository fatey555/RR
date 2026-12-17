---
name: litrans
description: "Translate a research paper PDF into a paragraph-aligned bilingual document while keeping terminology, citations, numbers, units and cross-references verifiable. It segments the source into numbered units with page and bbox locators, extracts a glossary and enforces it on every paragraph, protects citation/number/reference spans with placeholders so they survive translation byte for byte, and runs machine checks that separate hard errors from items a human must confirm. Use when a case supplies a PDF and asks for its translation, a bilingual side-by-side, a glossary-consistent rendering, or a check of an existing translation. Trigger on: 文献翻译, 论文翻译, 双语对照, 术语表, 术语一致, 长文翻译, 逐段翻译, 翻译核验, 译文校对, translate this paper, bilingual alignment, terminology consistency, glossary-driven translation."
whenToUse: "The input is a research paper PDF (or a paragraph range of one) and the task asks for a translation, a bilingual alignment, terminology control, or verification that an existing translation preserved citations, numbers, units, formulas and negation."
---

# litrans — 文献翻译：术语锁定、逐段对齐、可核验

把一篇论文 PDF 翻成**逐段双语对照**的成果，并保证四件事：**术语稳、段落全、关系准、可核验**。

关键区别：术语表不是写在提示里的建议，而是**被执行**的约束——某段原文出现锁定术语、译文里没有对应译名，该段直接判为错误。

## 何时用

- 把论文（或指定章节/段落区间）翻译成目标语言，要逐段对照
- 需要全篇术语统一（标题、摘要、正文、图注、结论同译名）
- 需要核对既有译文有无漏段、漏引用、数字单位错、否定丢失
- 需要每段译文能指回原文页码与位置

不适用：纯图片无文字层且无 OCR、加密 PDF（无密码）、或任务其实是要总结/评价而非翻译。

## 调用方式

> 输出目录必须传 `/app/output`（评测从该目录取 result.json 与产物）；Skill 通常安装在 `/skills/weekly-skill`；根目录与 `src/` 各有一份 `run_case.py` 入口。
（两段式，可中断可续跑）

评测预算 64 次模型请求 / 900 秒，因此**解析与翻译分离**：脚本负责切段、术语、校验，Agent 负责译文本身。

### 第一步：切段（确定性，毫秒级）

```bash
python3 run_case.py --input /input --output /app/output
```

产出：

| 文件 | 内容 |
|---|---|
| `units.json` | 段落单元：`unit_id` / `page` / `bbox` / `section` / `source` / `protected` / `tokens` |
| `glossary.tsv` | 候选术语表（抽自原文），第二列待填译名 |
| `WORK-ORDER.md` | 给翻译 Agent 的操作说明 |
| `result.json` | `status: "partial"`，`next_step` 指明如何续跑 |
| `run.log` | 读了什么、切了多少段 |

### 第二步：翻译并回填

1. 给 `glossary.tsv` 每个术语填译名（锁定的译名会被强制执行）。
2. 翻译每段的 **`protected` 字段**（不是 `source`）：`⟦CIT1⟧` / `⟦NUM2⟧` / `⟦UNIT1⟧` / `⟦REF1⟧` 是占位符，代表文献引用、数字、数字+单位、图表公式编号，**必须原样保留**。
3. 写成 `{"units": {"u0000": "...", ...}}` 的 JSON。
4. 带译文重跑：

```bash
python3 run_case.py --input /input --output /app/output \
  --glossary glossary.tsv --translations translations.json --target-lang zh
```

产出 `bilingual.md`、`translations.json`、`verification.json`、`result.json`（`status` 为 `ok` / `partial`）。

| 参数 | 默认 | 含义 |
|---|---|---|
| `--input DIR` | `/input` | 放 `case.json` 与 PDF 的目录 |
| `--output DIR` | `/app/output` | 产出目录 |
| `--pdf PATH` | 自动发现 | 直接指定 PDF |
| `--translations PATH` | 自动找 `translations.json` | 译文 JSON |
| `--glossary PATH` | 自动找 `glossary.tsv/.json` | 术语表 |
| `--target-lang` | `zh` | 目标语言标签 |
| `--no-ocr` | 关 | 禁用扫描页 OCR |
| `--max-pages N` | 全部 | 只处理前 N 页 |
| `--tables` | 关 | 同时恢复表格几何（更慢） |

## 关键方法（为什么它比"直接让模型翻"强）

1. **段号即连接键**。每个段落有稳定 `unit_id`，译文按 id 回填。漏一段、多一段、重排段都会在 `verification.json` 里成为错误，而不是悄悄消失。
2. **术语表强制执行**。`glossary.enforce()` 对每个含锁定术语的段落检查译名；缺一个即 `glossary_term_not_used`。返回 `compliance` 比率，可量化。
3. **受保护 span 用占位符**。文献引用 `[12]`、图表公式编号 `Fig. 2 / Eq. (1) / Table 1`、数字与单位 `0.42 K / 30 nm`、行内公式，全部替换为 `⟦KIND<n>⟧` 再翻译。这不是"请保留"的礼貌请求，而是结构性保护：数量不一致就是错误。
4. **两类结果分开**。`errors` 是算出来的硬事实（漏段、占位符缺失、术语未用）；`needs_human_review` 是机器能标记但不能裁决的（否定/限定词在译文中找不到对应、译文长度比例异常、句子数骤降）。后者不会被伪装成"通过"。
5. **段落续接**。页内换行、跨栏、跨页造成的断段，用"前段无句末标点 + 后段小写开头"合并，避免把一句话拆成两段。
6. **扫描页**。文字层不足的页渲染 200 dpi 走 OCR，原文标注 `source: ocr`，译文随之标为不可靠来源。

## 异常处理

| 情况 | 行为 |
|---|---|
| 找不到 PDF | `status: "failed"`，`reason` 说明，退出码 2 |
| PDF 加密且空密码打不开 | `status: "failed"`，不产出假内容 |
| 未提供译文 | `status: "partial"`，写出可续跑的 `units.json` + `WORK-ORDER.md`，不假装完成 |
| 有段落未译 | `status: "partial"`，`untranslated_unit` 逐段列出 |
| 占位符丢失/重复 | `placeholder_missing` / `placeholder_duplicated_or_unknown` |
| 术语未按锁定译名 | `glossary_term_not_used`，`compliance` 下降 |
| 否定/限定词疑似丢失 | `needs_human_review`，不判错也不放行 |
| 解析崩溃 | `status: "failed"` + traceback |

## 自查清单

产出后按序核对：

1. `result.json` 的 `status` 与 `verification.counts.errors` 一致（有错误就不该是 `ok`）。
2. `quality.coverage` 是否为 1.0；不是则看 `untranslated_unit` 列表。
3. `verification.glossary.compliance` 是否为 1.0；不是则看 `glossary_term_not_used`。
4. `units_total` 与 `units_with_locator` 是否相等（每段都能指回原文）。
5. 抽查 `bilingual.md` 中 3 段，用 `page` + `bbox` 回原 PDF 核对文字位置。
6. `needs_human_review` 非空时，逐条人工确认——这部分机器不替你决定。

## 依赖

`PyMuPDF`（必需）；`rapidocr-onnxruntime`（可选，扫描页 OCR）。不需要任何翻译 API：译文由加载本 Skill 的 Agent 提供。

## 示例

`examples/` 是**合成示例**，不是官方案例结果：

- `make_demo_pdf.py` 现场生成一份含引用、数字单位、图表公式编号、脚注、表头的英文论文
- `demo-glossary.txt` 演示术语表的锁定
- `demo-translations.json` 演示一份合格译文（占位符完整、术语合规）
- `demo-translations-defective.json` **故意含四类缺陷**，用于证明校验器不是摆设

复现见 `README.md`。
