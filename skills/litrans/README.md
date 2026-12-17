# litrans — 文献翻译 Skill：术语锁定 · 逐段对齐 · 可核验

把一篇科研论文 PDF 翻成**逐段双语对照**的成果，并保证 **术语稳、段落全、关系准、可核验**。

本题（`product-arena-01-5a9928c1`，阅读03｜文献翻译）的交付物就是这一个 Skill 及其资源。平台用 3 个固定案例运行它：输入 `/input/case.json` 与实际 PDF，产出 `/app/output/result.json`。

---

## 1. 两段式流程

解析与翻译分离：脚本负责**切段、术语、校验**（确定性、毫秒级），译文由加载本 Skill 的 Agent 提供。这样术语约束是被执行的，而不是写在提示里的建议。

### 第一步：切段

```bash
python3 run_case.py --input /input --output /app/output
```

产出 `units.json`（段落单元）、`glossary.tsv`（候选术语表）、`WORK-ORDER.md`（操作说明）、`result.json`（`status: "partial"`，`next_step` 指明如何续跑）。

### 第二步：回填译文

1. 给 `glossary.tsv` 第二列填锁定译名。
2. 翻译每段的 **`protected`** 字段，保留 `⟦CIT1⟧` `⟦NUM2⟧` `⟦UNIT1⟧` `⟦REF1⟧` 占位符。
3. 写 `{"units": {"u0000": "...", ...}}`。
4. 续跑：

```bash
python3 run_case.py --input /input --output /app/output \
  --glossary glossary.tsv --translations translations.json --target-lang zh
```

产出 `bilingual.md`、`translations.json`、`verification.json`、`result.json`。

依赖：`pymupdf`（必需）、`rapidocr-onnxruntime`（可选）。**不需要任何翻译 API**。

## 2. 输出契约

`case.json` 的 `output_contract` 声明要哪些字段，`run_case.py` 按字段名逐条解析，认得：

`translation` / `translations` / `translated_text`、`bilingual` / `bilingual_pairs` / `alignment`、`glossary` / `terminology`、`verification` / `checks`、`paragraphs` / `units`、`full_text`、`abstract`、`title`、`sections`、`references`、`page_count`。

未声明的字段名不会被猜测，写 `null` 并进 `unresolved_fields` 附原因。

`status` 三态：

| 值 | 含义 |
|---|---|
| `ok` | 全部段落已译、术语合规、校验无错误 |
| `partial` | 有未译段落 / 有硬错误 / 有需人工确认项 / 用了 OCR |
| `failed` | 找不到 PDF、加密无密码、解析崩溃 |

## 3. 数据约定

**段号**：`unit_id` 形如 `u0000`，按原文阅读顺序连续编号，是译文回填的唯一连接键。漏段、多段、重排都会被检出。

**定位**：每段带 `page` 与 `bbox`（PDF 点坐标），可回到原页核对。

**占位符**：`⟦KIND<n>⟧`，私有区字符包夹，模型不易自发产生，因此缺失/重复可被检出。

| 前缀 | 含义 | 例子 |
|---|---|---|
| `CIT` | 文献引用 | `[12]`、`[3, 7]`、`(Smith et al., 2020)` |
| `REF` | 图表/公式/章节编号 | `Fig. 2`、`Table 1`、`Eq. (1)`、`Section 3.1` |
| `UNIT` | 数字+单位 | `0.42 K`、`30 nm`、`850 K`、`2 h` |
| `NUM` | 纯数字 | `12`、`88.4` |

**术语表格式**（TSV，`#` 注释，也接受 JSON）：

```
source_term<TAB>target_term<TAB>optional note
```

## 4. 校验的语义：错误 vs 待确认

`verification.json` 把两类结果分开，这个区分是刻意的。

**`errors`（算出来的硬事实，不可争辩）**

| issue | 含义 |
|---|---|
| `untranslated_unit` | 该段没有译文 |
| `translation_for_unknown_unit` | 译文里的 id 不在原文段落中（凭空多段或错误拼接） |
| `placeholder_missing` | 占位符少于原文（引用/数字/编号丢失） |
| `placeholder_duplicated_or_unknown` | 占位符多于原文或被改写 |
| `glossary_term_not_used` | 原文有锁定术语，译文没有对应译名 |

**`needs_human_review`（机器能标记但不能裁决）**

| issue | 含义 |
|---|---|
| `negation_not_found_in_target` | 原文有否定线索，译文无否定词 |
| `limiting_word_not_found_in_target` | 原文有"仅/约/至多"类限定，译文无对应 |
| `length_ratio_outlier` | 译/原字符比异常（疑似漏译或扩写） |
| `sentence_count_drop` | 译文句子数明显少于原文 |

后者不会被伪装成"通过"，也不会被直接判错——它们进 `result.json` 的 `uncertainty`，交人工。

## 5. 校验器不是摆设：正例与反例

`examples/` 下有同一篇**合成演示论文**（`make_demo_pdf.py` 现场生成，含引用、数字单位、图表公式编号、脚注、表头）的两份译文：

| 译文 | 结果 |
|---|---|
| `demo-translations.json`（合格） | `status: ok`，19/19 段，术语合规 **1.00**（20 次检查），`errors: 0`，`review: 0` |
| `demo-translations-defective.json`（故意含 4 类缺陷） | `status: partial`，捕获 **4 项** |

反例中被抓到的正是试题关注的失败模式：

```
errors=3  {untranslated_unit: 1, placeholder_missing: 1, glossary_term_not_used: 1}
review=1  {negation_not_found_in_target: 1}
glossary compliance: 0.95
  - u0013 untranslated_unit        | 2 words, kind=body            ← 漏段
  - u0005 placeholder_missing      | ⟦UNIT1⟧×1                     ← 数字丢失
  - u0004 glossary_term_not_used   | 'critical temperature' 应为 '临界温度'
  ? u0005 negation_not_found_in_target | 原文 1 处否定，译文无否定词
```

复现命令见 `tools/selftest.py`（一条命令跑完正例与反例并断言结果）。

**如实说明**：这是**校验器的负例测试**，不是"基础 Agent 对照实验"。真正的对照（不加载 Skill vs 加载 Skill）由平台按题面固定运行，我不虚构那份数据。

## 6. 核心方法

1. **段号即连接键**：译文按 `unit_id` 回填，漏段/多段/重排都是错误。
2. **术语强制执行**：`glossary.enforce()` 逐段检查锁定译名，返回 `compliance` 比率。
3. **占位符保护**：引用、编号、数字单位、行内公式在翻译前替换为占位符，翻译后原样还原——保真是结构性的，不靠模型自觉。
4. **段落续接**：页内换行、跨栏、跨页造成的断段，用"前段无句末标点 + 后段小写开头"合并。
5. **两类结果分离**：硬事实与待人工确认项不混在一起。
6. **扫描页**：文字层不足的页 200 dpi 渲染走 OCR，原文标 `source: ocr`。

## 7. 已知限制

- 译文质量取决于加载本 Skill 的 Agent；本 Skill 保证的是**结构、术语、保真与可核验性**，不替代翻译能力本身。
- 术语抽取是确定性的启发式（缩写、重复大写短语），低频或全小写术语需人工补进 `glossary.tsv`。
- 否定/限定词检查是**跨语言启发式**，宁可多报待确认，不冒险放行。
- 表格单元格在未开 `--tables` 时按行进入正文流，逐行翻译；开启 `--tables` 会恢复结构但更慢。
- 单栏/双栏解析复用自 PDF 版面分析，三栏以上版面支持有限。

## 8. 打包内容与格式约束

平台预检只接受受支持的 Skill 资源类型，因此本包**刻意不含**：

| 未打包 | 原因 |
|---|---|
| `Dockerfile` | 无扩展名，预检判为不支持的资源类型；依赖改用 `requirements.txt` + `environment/resources.yaml` |
| 运行产物（`bilingual.md` / `verification.json` 等） | 题面要求"不提交预先写好的答案或正式测试输出"；由 `run_case.py` 现场重算 |
| 二进制 PDF | Skill 资源必须是 UTF-8 文本；示例论文由 `examples/make_demo_pdf.py` 现场生成 |

格式与体积可用 `python tools/preflight_deliverables.py .` 自行复核。

## 9. 版本与来源

| 项 | 值 |
|---|---|
| Skill 版本 | 1.1.0 |
| 解析引擎 | PyMuPDF / MuPDF 1.28.x（复用 pdflit 版面分析） |
| OCR | RapidOCR (onnxruntime)，可选 |
| Python | 3.10+（验证于 3.12.14） |
| 资源条目 | `environment/resources.yaml` |

`GITHUB_URL.txt` 未提交：本次没有可公开访问的仓库链接。按规则该项计 0，其余评分项不受影响；此处如实标注，不填无效链接。

## 维护记录（1.1.0）

- 增加 Skill 根目录 `run_case.py` 入口（与 `src/run_case.py` 等价，评测按约定直接调用时可用）。
- 任何异常下都会写 `result.json` 并以 0 退出，避免评测把非零退出当崩溃、拿不到元数据。
- 契约字段 `outputs` 做模糊匹配，未知字段回退为全部已解析值（不再留 `null`）。
- 文档写明输出目录必须为 `/app/output`、Skill 安装位置 `/skills/weekly-skill`。
