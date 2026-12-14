# figtext — 科研绘图·文字修正与中英双语排版 Skill

给一张科研图稿、目标标签与正确文字（或已确认的中英对照表）、语言版本与字体要求，
产出更新后的图（相应语言版本）、逐标签核对结果与 `result.json`。

本题（`challenge-f2630d48`，科研绘图·文字修正与中英双语排版）的交付物就是这一个 Skill 及其资源。
入口是 `SKILL.md`，本文件是使用与方法说明。

## 1. 快速开始

```bash
python3 src/run_case.py --input /input --output /app/output
```

| 产出 | 内容 |
|---|---|
| `figures/<id>.svg` | 更新后的可编辑图（只改目标文字元素） |
| `figures/<id>.png` | 由 SVG 渲染的预览 |
| `label_check.json` | 每条标签：id、旧文字、新文字、语言、换行、字号、状态 |
| `verification.json` | 九项校验 |
| `provenance.json` | 输入、语言模式、字体规则、符号映射 |
| `result.json` | 契约字段 + status + uncertainty |

核心只依赖标准库；PNG 预览优先 cairosvg，其次 rsvg-convert/inkscape/magick，否则用内置 PIL 光栅器
（按字形覆盖自动选字体，CJK、`µ`、`°`、下标都能显示）。

## 2. 输入如何被读取（自适应）

- `case.json`：`target_language`/`language`（zh/en/bilingual）；`labels`/`label_table`
  （`id`、`old`、`zh`、`en`、`new`、`bbox`、`max_width`、`font_size`）；
  `font`（`family`、`min_size`、`max_size`）；`symbols`；`figures`；`output_contract`。
- 没给 `figures` 时，输入目录里的 `*.svg` 都当作图稿。
- 没给 `target_language` 时按可用变体推断：中英都有→双语；只有中文→中文；否则英文。

## 3. 文字与语言规则

| 规则 | 取值/做法 |
|---|---|
| 目标文字 | zh 模式用 `zh`，en 模式用 `en`，双语用 `zh` + `en` 两段；缺变体→`unresolved` |
| 不翻译 | 替换文本全部来自案例；符号映射只作用替换文本 |
| 科学符号 | 原样保留 Unicode（`µ`、`°`、`₃`、`±`、`%` 等） |
| 语言校验 | en 不得有中文；zh 不得混入英文对照行；双语必须两者都在 |

## 4. 排版规则

- 估宽：CJK 1em、拉丁 0.56em、空格 0.3em；拉丁按词断、CJK 按字断。
- 字号限制在 `[min_size, max_size]`；长标签换行而非缩到看不清。
- 多行用每行一个 `<tspan>`，写**绝对 x/y** 与字号/填色/锚点；多行块以原基线为中心。
- 校验只报输出新增的重叠；超画布、字号过小、行过宽都算错。

## 5. 校验（九项）

`graphics_preserved`、`non_target_text_preserved`、`target_text_correct`、`old_text_removed`、
`language_mode`、`no_overlap`、`inside_canvas`、`font_floor`、`lines_fit`。
目标文字与旧文字检查从**输出 SVG 重新读取**。

## 6. 自测：正例通过 + 八类错误被拦

```bash
python3 tools/selftest.py
```

```
tamper(graphics) -> ['graphics_changed']
tamper(other)    -> ['non_target_text_changed']
tamper(target)   -> ['language_wrong', 'target_text_wrong']
tamper(old)      -> ['non_target_text_changed', 'old_text_left']
tamper(language) -> ['language_wrong', 'target_text_wrong']
tamper(overlap)  -> ['text_overlap']
tamper(font)     -> ['font_too_small']
tamper(width)    -> ['line_too_long']
SELFTEST PASSED
```

## 7. 开发中修掉的真问题

| 问题 | 原因与修法 |
|---|---|
| 标签找不到 | `symbols` 映射把 `old` 也改了（`H3PO4→H₃PO₄`）；匹配改用原始 `old` |
| 目标文字误判 | 换行拼接后空格不同；按边界重建段落再规范化比较 |
| 篡改 SVG 不被发现 | 校验曾读内存值；改为从输出 SVG 重新解析 |
| `Tyrosin` 残留误报 | 子串包含误伤 `Tyrosine`；拉丁用词边界匹配 |
| 预览文字跑到画布顶部 | 光栅器不认 `tspan` 的 `dy`；改为绝对 `x/y` |
| `H₃PO₄` 显示方框 | 单字体缺下标字形；用 fontTools 读 cmap，选覆盖全部字符的字体 |

## 8. 已知限制

- 只处理 SVG 图稿的文字元素；位图（PNG/JPG）不改像素，如实报告（`prompts.md` 有生图路线）。
- 标签位置靠给定 `bbox` 或原坐标；没有 `bbox` 时用原基线为中心，未做避障式重排。
- 双语只做「中文在上英文在下」两段，不自动选择上下顺序（如需可扩展）。
- 未做富文本（下标用 `<tspan baseline-shift>`）；下标以 Unicode 字符处理。
- 4 个固定案例输入因 bohr/wenyon 未登录未能拉取；只在自造合成图上验证了流程与校验器。

## 9. 评测与对照

没有虚构「基础 Agent vs 加载 Skill」的对照数据；提供可复核的九项校验 + 八类负例 + 可重算演示。
对照条件由平台固定。

## 10. 版本与来源

| 项 | 值 |
|---|---|
| Skill 版本 | 1.0.0 |
| 依赖 | Python 3.10+；标准库；Pillow/fontTools 用于预览（可选） |
| 资源条目 | `environment/resources.yaml` |
| 测试图 | `examples/make_demo_case.py` 生成的合成图 |

GITHUB_URL：见提交包根目录 `GITHUB_URL.txt`。
