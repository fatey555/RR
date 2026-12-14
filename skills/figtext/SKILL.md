---
name: figtext
description: "Correct the text in a scientific figure and typeset it in the required language: read the case's label table (wrong text -> correct text, and a confirmed zh/en table), the target language (zh / en / bilingual) and the font rules; find each target label in the figure's SVG text elements; replace it with the exact required wording (never translating, never dropping scientific qualifiers); wrap long labels, keep a legible font size, and re-place multi-line blocks so nothing overlaps or leaves the canvas; keep every other element and every other label untouched; write the updated SVG and a PNG preview plus a per-label check. Use when a case supplies a figure with labels to fix (typos, missing scientific symbols, unit notation) or to render as Chinese/English/bilingual, with the correct wording given in the input. Trigger on: 文字修正, 错别字, 单位写法, 科学符号, 中英双语, 双语排版, 换行, 标签, 排版, proofread, typo, symbol, bilingual, label, typeset, wrap."
whenToUse: "A figure (SVG) carries labels that must be corrected or re-rendered in zh/en/bilingual, and the case supplies the correct text or a confirmed zh/en table plus font/typography rules."
---

# figtext — 文字修正与中英双语排版

给一张科研图稿、目标标签与正确文字（或已确认的中英对照表）、语言版本要求与字体要求，
产出更新后的图（相应语言版本）、逐标签的核对结果与 `result.json`。

核心立场：**文字只取案例给定的值，图形只改目标文字。**
替换文本必须来自对照表，不自行翻译、不删科学限定语；除目标标签外，元素、配色、结构、指示关系
逐属性保持不变——所以「不该改的没改」可以机检。

## 何时用

- 图中有拼写错误、科学符号遗漏、单位写法不规范，案例给了正确文本
- 需要把短标签换成长标签，或做中文/英文/中英双语版本
- 需要核对标签（逐条列出旧→新）并保证排版不重叠、不遮挡

不适用：**不自行翻译科学术语**；不创建科学内容；不重新绘制图形结构；
不因为提问用中文就把要求保持英文的图改成中文（语言版本严格按案例要求）。

## 调用方式

```bash
python3 src/run_case.py --input /input --output /app/output
```

| 产出 | 内容 |
|---|---|
| `figures/<id>.svg` | 更新后的可编辑图（只改目标文字元素，其余逐属性未动） |
| `figures/<id>.png` | 由 SVG 渲染的预览 |
| `label_check.json` | 每条标签：id、旧文字、新文字、语言、换行、字号、状态 |
| `verification.json` | 九项校验（含从输出 SVG 重新读取的目标文字） |
| `provenance.json` | 输入、语言模式、字体规则、符号映射 |
| `result.json` | 契约字段 + `status` + `uncertainty` |

核心只依赖标准库（`fontTools` 与 `Pillow` 用于预览选字体/光栅化，可选）；
PNG 预览优先 `cairosvg`，其次 `rsvg-convert`/`inkscape`/`magick`，否则用内置 PIL 光栅器
（按字形覆盖自动选字体，CJK、下标、`µ`、`°` 都能显示）。

## 输入如何被读取（自适应；字段名常见变体都能识别）

- `case.json` 可有：`target_language`/`language`/`lang`（`zh`/`en`/`bilingual`）、`bilingual`；
  `labels`/`label_table`/`corrections`/`texts`（每项 `id`、`old`/`wrong`/`from`、
  `zh`/`cn`、`en`/`english`、`new`/`correct`/`to`、`bbox`、`max_width`、`font_size`、`anchor`）；
  `font`/`font_requirements`（`family`、`min_size`、`max_size`）；`symbols`/`symbol_map`
  （错误写法→正确写法）；`figures`/`figure_list`；`output_contract`。
- 没给 `figures` 时，输入目录里的 `*.svg` 都当作图稿。
- 没有 `target_language` 时：有中英两列→双语；只有中文→中文；否则英文。

## 文字与语言规则

| 规则 | 取值/做法 |
|---|---|
| 目标文字 | 取对照表：zh 模式用 `zh`，en 模式用 `en`，双语模式 `zh` + `en` 两段；缺变体→`unresolved`（不猜） |
| 不翻译 | 替换文本 100% 来自案例；`uncertainty` 里注明「未自行翻译」 |
| 科学符号 | 文本原样保留 Unicode 符号（`µ`、`°`、`₃`、`₂`、`±`、`%` 等）；`symbols` 映射只作用在替换文本 |
| 语言校验 | en 模式不得出现中文；zh 模式不得混入英文对照行；双语必须中英都在 |
| 匹配 | 按元素 `id`/`data-label`，或按原始旧文字（精确→包含），或按 `bbox` |
| 匹配与映射分离 | 用**原始** `old` 匹配；`symbols` 映射只用于替换文本（否则旧文字会被映射改掉而找不到） |

## 排版规则

| 规则 | 取值/做法 |
|---|---|
| 估宽 | CJK ≈ 1em，拉丁 ≈ 0.56em（大写 0.62em），空格 0.3em |
| 换行 | 拉丁按词断，CJK 按字断；每段按 `max_width`（标签给定值或画布 60% 或 bbox 宽） |
| 字号 | 取原字号或标签给定字号，限制在 `[min_size, max_size]`；不低于下限 |
| 位置 | 多行以原基线为中心（不向下无限扩张）；可用 `bbox` 定位 |
| 多行元素 | 每行一个 `<tspan>`，**写绝对 x/y** 与字号/填色/锚点（避免 `dy` 继承差异）；单行直接写 `text` |
| 重叠 | 校验只报「输出新增」的重叠（输入本来就重叠的不算）；超画布/字号过小也报 |

## 校验（九项）

`graphics_preserved`、`non_target_text_preserved`、`target_text_correct`、
`old_text_removed`、`language_mode`、`no_overlap`、`inside_canvas`、`font_floor`、`lines_fit`。

目标文字与旧文字残留检查**从输出 SVG 重新读取**，不信任内存里的中间结果。

## 异常处理

| 情况 | 行为 |
|---|---|
| 没有 `.svg` 图稿 | `status: "failed"`，退出码 2 |
| 标签在 SVG 里找不到 | 该条 `unmatched`，列入 `uncertainty` |
| 缺少要求的语言版本 | 该条 `unresolved`，不猜、不翻译 |
| 案例没有标签表 | 只做符号映射，`status: partial` 并在 `uncertainty` 说明 |
| 只有位图（PNG） | 无法属性重着色文字：不篡改像素，如实报告（见 `prompts.md` 的生图路线与验收） |
| 渲染失败 | SVG 已产出，PNG 缺失记 `previews_unavailable` |

## 生图模型路线（环境提供时）

文字替换与排版**优先用确定性 SVG 编辑**（准确、可核对）。
若案例只给位图，或环境要求用生图模型：按 `prompts.md` 的提示词与验收清单执行——
但**不得改变**遮挡/配色/结构，且必须逐条核对替换后的文字与语言版本；核对不过不得交付。

## 自查清单

1. `verification.status == "pass"`，九项 checks 全 true。
2. `label_check.json` 里每条状态 `replaced`，`new` 与案例给定文字逐字一致（含 `µ`、`°`、下标）。
3. 打开一张输出 SVG：目标标签是要求的语言版本；其它文字和图形没动；长标签换行、不重叠。
4. `language` 与案例要求一致，没有多余语言版本。

## 示例与运行

`examples/make_demo_case.py` 生成 1 张图（拼写错误、化学式 `H3PO4`、单位 `um/min`、温度）
与 4 条中英对照；`tools/selftest.py` 验证正例通过 + 八类错误被拦；`python3 src/reproduce.py` 从零重跑。
