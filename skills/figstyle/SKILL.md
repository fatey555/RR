---
name: figstyle
description: "Unify the visual style of a series of scientific figures and keep it reusable: read the given figures, object notes, assets and style rules; derive one closed style (palette roles, font stack, two stroke widths, four text sizes, one style hash); restyle every existing SVG by rewriting only fill/stroke/font/stroke-width (so every element and label is preserved); draw new or replacement figures from their object spec in the same style; map each object class to an asset (supplied file or a registered vector glyph) and reuse that map for new figures; render PNG previews; verify the palette/font/stroke closure, element-and-label preservation, asset resolution and style-hash consistency. Use when a case supplies a series of figures (or drafts), assets and reference style requirements and asks to make them consistent or add a figure in the same style. Trigger on: 系列图, 风格统一, 配色统一, 字体统一, 图标一致, 素材复用, 风格规范, 图稿, figure series, consistent style, palette, icon, asset reuse, style guide."
whenToUse: "The input is a series of figures (SVG or object descriptions), optional assets/icons and style requirements, and the task asks to make the series share one style or to add/replace a figure that follows it."
---

# figstyle — 系列图的素材与风格统一

给一组科研图稿、对象说明、可用素材和样式要求，产出一套**同一风格**的图：
统一调色板、字体、描边与字号；素材按对象类复用；新增或替换的图直接沿用这套规则。
交付**可编辑 SVG + PNG 预览 + 可复用的样式配置与素材映射**。

核心立场：**风格是闭集，内容不能动。** 重着色只改属性（fill/stroke/font-family/stroke-width/font-size），
不增删任何元素、不改任何文字——所以「内容保留」可以按元素数与文字多重集逐图机检。

## 何时用

- 同一系列的多张图配色、字体、描边、节点画法不一致，要统一
- 要新增/替换一张图，并且必须沿用已确认的素材与样式
- 要一份可复用的样式配置（调色板角色、字体栈、描边、字号）与素材映射表

不适用：**不创造科学内容**；不替换对象语义；不把「顶刊风格」或「去 AI 味」当唯一标准；
不负责图的科学正确性判定（对象含义与素材对应由输入给定）。

## 调用方式

> 输出目录必须传 `/app/output`（评测从该目录取 result.json 与产物）；Skill 通常安装在 `/skills/weekly-skill`；根目录与 `src/` 各有一份 `run_case.py` 入口。

```bash
python3 run_case.py --input /input --output /app/output
```

| 产出 | 内容 |
|---|---|
| `figures/<id>.svg` | 统一风格后的可编辑 SVG（每张带 `data-style` 与 `data-style-hash`） |
| `figures/<id>.png` | 由 SVG 渲染的预览（无渲染器时如实记录） |
| `style_config.json` | 可复用样式：调色板角色/十六进制、字体栈、四档字号、两种描边、样式哈希 |
| `assets_map.json` | object class → 素材文件 或 内置矢量字形（含来源） |
| `color_mapping.json` | 每张图：旧颜色 → 调色板颜色（可审计的映射） |
| `figures_state.json` | 每张图的重着色前后统计，供校验与复查 |
| `style_board.svg` / `.png` | 一页风格板：色板、字号、字形素材 |
| `verification.json` | 九项校验 |
| `result.json` | 契约字段 + `status` + `uncertainty` |

**核心只依赖标准库**；PNG 预览优先 `cairosvg`，其次 `rsvg-convert`/`inkscape`/`magick`，
都没有时用内置 PIL 光栅器（支持 rect/circle/ellipse/line/polygon/polyline/path/text/translate）。

## 输入如何被读取（自适应）

- `case.json` 可有 `style`（`palette` / `font_family` / `stroke` / `style_id`）、
  `figures`（`{id, file}` 或 `{id, objects, edges}`）、`assets`（`{class, file}`）、
  `new_figures` / `add_figures` / `replace_figures`、`output_contract`。
- 没给 `figures` 时，输入目录中除 `assets/` 外的 `*.svg` 都当作待统一的图。
- 没有样式规格时，从各图出现最多的颜色与字体归纳出调色板与字体栈（并在 `provenance.json` 说明）。
- 没有素材文件时，给未覆盖的 object class 登记内置字形（roundrect/rect/circle/diamond/hexagon/parallelogram）。

## 风格闭集（可复用的规则）

| 规则 | 取值 |
|---|---|
| 调色板 | 5 色语义角色：primary / secondary / accent / ink / muted（十六进制） |
| 颜色映射 | 旧颜色按 CIELAB ΔE 就近映射到调色板；**白色背景保持 #ffffff** |
| 文字颜色 | 全部文本统一用 ink 色（避免与底色同色导致不可读） |
| 字体 | 单一字体栈，所有 `font-family` 改为该栈 |
| 字号 | 就近归到 title 18 / label 13 / body 12 / caption 10 |
| 描边 | 只允许 shape 2、connector 1.5 两档 |
| 样式标识 | 每张 SVG 根元素带 `data-style="<style_id>"` 与 `data-style-hash="<hash>"` |

## 两条路径：确定性 SVG 为主，生图模型为辅

1. **主路径（确定性）**：对已有 SVG 只改属性；对新增图按 `{objects:[{id,label,class}], edges:[[a,b]]}` 画。
   可编辑、可复算、逐元素可核对。**这是交付物的来源。**
2. **生图模型路径（环境提供时）**：只用来生成**素材/图标**或预览装饰，不直接替换可编辑 SVG。
   提示词模板见 `prompts.md`，生成后必须按验收清单检查：单色平涂、无渐变/阴影、透明背景、
   方形画布、描边与 style_config 一致、对象类命名与 assets_map 一致。
   生成素材放 `assets/<class>.svg` 后，`assets_map.json` 的对应条目改为 `source: "file"`。

## 校验（九项，全部可机检）

| 检查 | 违反时的错误 |
|---|---|
| SVG 可解析 | `svg_wellformed` |
| 颜色都在调色板（白/黑除外） | `palette_open` |
| 字体都是同一字体栈 | `font_open` |
| 描边在允许集合 | `stroke_open` |
| 元素数/形状数/节点数与输入一致 | `content_changed` |
| 文字标签多重集与输入/规格一致 | `content_changed`（labels） |
| 每个 object class 都有素材映射 | `asset_unresolved` |
| 所有图共用同一 style id/hash | `style_id_mismatch` |
| 每张图有 PNG 预览 | `preview_missing` |

## 异常处理

| 情况 | 行为 |
|---|---|
| 没有图稿也没有对象规格 | `status: "failed"` / 该图进 `uncertainty` |
| 图既无文件也无 `objects` | `unresolved_figures`，其余图照常处理 |
| 渲染失败 | SVG 仍产出，PNG 缺失记 `previews_unavailable`，不假装成功 |
| class 无素材 | 用内置字形并在 `uncertainty.glyph_assets` 列出 |
| SVG 含 `<style>`/渐变/`url(#)` | 不改这些 paint，`color_violations` 只查静态颜色 |
| 输入不是 SVG（位图） | 无法属性重着色；不篡改像素，如实报告限制 |

## 自查清单

1. `verification.status == "pass"`，九项 checks 全 true。
2. 打开一张 `figures/<id>.svg`：颜色只有调色板色、字体统一、字样未被改、元素数不变。
3. `style_config.json` 只含一套调色板/字体/描边，且与所有图的 `data-style-hash` 一致。
4. `assets_map.json` 覆盖所有出现的 object class；`color_mapping.json` 可逐色核对。
5. `style_board.svg` 能直接给作者看：色板、字号、字形。

## 示例与运行

`examples/make_demo_case.py` 生成 2 张风格不一致的 SVG（不同配色/字体/描边）、1 个素材、
1 张新增图，并附 `case.json`。`tools/selftest.py` 验证正例通过 + 八类错误被拦。
`python3 src/reproduce.py` 从零重跑并打印结果。
