---
name: slidefit
description: "Fit a paper into the case's PPT template and keep the format consistent. Reads the paper PDF and the template's structure (size, theme fonts/colours, launches/layouts, placeholder geometry, a type-scale ladder, content box, font availability), builds an editable deck on the template's master and layouts, fills placeholders, fits text with the ladder, scales figures into a container box without distortion, places a footer and slide number at fixed positions, keeps theme fonts/colours untouched, renders real PDF/PNG previews, audits every page (fonts, bounds, image aspect, notes, sources) and verifies 27 things (template layouts, bounds, overlap, font floor, type scale, theme fonts, figure aspect, batch consistency, export consistency, template report, audit, plus evidence/numbers/notes/version trail). Run as: python3 run_case.py <input_dir> <output_dir>. Use when a paper must be poured into a given academic PPT template with master/layout inheritance and format constraints. Trigger on: 模板套用, 版式约束, 版心, 字号阶梯, 主题字体, 主题色, 图表适配, 等比缩放, 批量一致性, 页脚, 页码, 导出渲染, 学术PPT, 幻灯片, 演示文稿, template, master, layout, placeholder, type scale, content box, figure fit, export, pptx."
whenToUse: "A case supplies a paper PDF and a master/layout-based PPT template (or starting deck) with slide/language/audience constraints, and asks for an editable deck that truly inherits the template and fits content to its format, with a rendered preview and a page audit."
---

# slidefit — 学术 PPT 模板与格式适配

把论文内容**真正套进模板**并控制版式：读模板的母版/版式/占位符几何与主题字体、主题色，
建立字号阶梯与版心；文本按阶梯拟合，图表按容器等比缩放，页脚/页码固定位置；
主题不被覆盖，导出与幻灯片一致；逐页审计可复核。

## 调用方式

> 输出目录必须传 `/app/output`（评测从该目录取 result.json 与产物）；Skill 通常安装在 `/skills/weekly-skill`；根目录与 `src/` 各有一份 `run_case.py` 入口。

```bash
python3 run_case.py <input_dir> <output_dir>            # 生成 + 应用 case 里的 edits
python3 src/edit_deck.py <output_dir> [instructions.json]   # 追加编辑
python3 src/edit_deck.py <output_dir> --rollback v002       # 回退
python3 src/edit_deck.py <output_dir> --list
```

输入目录：`case.json`、`task.md`、论文 `*.pdf`、模板/起始 deck `*.pptx`。
`case.json` 可给：`paper`/`pdf`、`template`/`starting_deck`、`max_slides`/`min_slides`、`language`、
`audience`、`duration_min`、`title`、`footer`、`edits`、`output_contract`。

| 产出 | 内容 |
|---|---|
| `presentation.pptx` | 可编辑演示（模板母版/版式/主题继承、占位符已填、备注、图表） |
| `presentation.pdf` + `previews/` | 渲染预览（有转换器时） |
| `template_report.json` | 模板画像：尺寸、版式与占位符几何、主题字体/颜色、字号阶梯、版心、字体可用性 |
| `audit.json` + `audit.md` | 逐页审计（字号、几何、图表比例、越界、来源、备注） |
| `outline.json` / `evidence_map.json` | 页级大纲 / 页级证据映射 |
| `versions/` + `versions.json` / `changes.jsonl` / `diff.md` | 版本、编辑日志、逐页 diff |
| `verification.json` | 27 项校验 |
| `result.json` | 契约字段 + status + uncertainty |

## 模板与格式适配（本题重点）

1. **模板画像**：读 `slide_width/height`、母版/版式、每个占位符的类型/编号/几何、主题的
   major/minor 拉丁与东亚字体、dk/lt/accent 颜色、版式里声明的字号（构成阶梯）、的内容区（版心）、
   以及模板字体在本机是否可用（`fonts_found`）。
2. **版式选择**：按占位符类型选 title/content 版式（不按名字硬编码）；
  母版、版式、主题 XML **不改**（校验比较 `ppt/theme/*.xml` 哈希与母版/版式集合）。
3. **字号阶梯**：标题/正文只从阶梯取值；按框宽高估算行数选最大可用字号并记录到 manifest；
  字号下限 `floor`（正文最小阶梯值）；阶梯外字号判失败。
4. **版心与对齐**：正文和图片必须在模板版心内；所有形状在页面内；形状两两不重叠。
5. **图表适配**：图片放进右半区容器，按 `min(容器宽/原图宽, 容器高/原图高)` 等比缩放并居中；
  校验比对放置宽高比与原图宽高比（±2%），不拉伸变形。
6. **批量一致性**：页脚、页码、内容页标题的几何与字号逐页一致（页码/页脚固定位置）。
7. **字体与颜色**：不覆盖主题字体；若显式设置了主题外的字体名则判失败；
  主题字体可用性写入模板报告（缺字体时在 uncertainty 说明，不改模板、不冒充已渲染）。
8. **导出一致**：渲染后核对 PDF 页数与页面尺寸（pt/72）与幻灯片尺寸一致（±0.06in）。

## 生成内容（同 deckstudio）

- 解析 PDF：章节、`Fig. N.`/`Table N.` 题注与页码；图像块矩形裁证据图；首页最大字号取标题。
- 页序：标题 → 研究问题 → 方法 → 每图表一页证据 → 局限 → 结论 → 来源；按 `max_slides` 裁剪。
- 要点用论文原句（不重写、不改数字）；证据页 = 题注 + 引用句 + 支撑句（≤3）；每条带论文页/章节/图表/数字。
- 讲稿备注与页面文字分离；编辑/版本/回退（compress/expand/audience/language/title/bullets，`--rollback`）。

## 校验（27 项）

原有 13 项（可打开、页数、模板/主题保持、占位符已填、备注存在且不重复页面、证据引用在其所标页、
数字可追溯、图表引用存在、字号不溢出、可编辑、渲染、语言）+ 3 项版本（versions、edits_logged、
diff_consistent）+ **11 项格式适配**：`template_layouts`、`layout_bounds`、`no_overlap`、`font_floor`、
`type_scale`、`theme_fonts`、`figure_aspect`、`batch_consistency`、`export_consistent`、
`template_profile`、`audit`。

校验读取**保存后的真实 PPTX**：写入形状的文字、字号、字体名、几何都从文件读回（按 manifest 形状名回查）。

## 异常处理

| 情况 | 行为 |
|---|---|
| 没有论文 PDF | `status: failed`，退出码 2 |
| 没有模板 | 用起始 deck 母版或默认主题并注明；模板画像写 note |
| 模板字体本机不可用 | 写入 `fonts_found` 并记 `uncertainty`（不改模板、不替换） |
| 图表裁图失败 | 证据页只保留文字与引用并说明 |
| 长标题/长文本 | 按阶梯选字号；低于下限或不满框则 `text_fits` 报错 |
| 无渲染器 | `render.available=false`；用环境 office 渲染器导出 PDF 后 `src/verify_output.py` 复核 |
| 编辑找不到页/缺参数/未知动作 | 记 `unapplied` + 原因，列入 `uncertainty` |
| 回退不存在的版本 | 明确报错，不改文件 |

## 能力边界

不负责论文精读、不重新设计科研图、不做写作润色；不编造作者/年份/期刊；
“压缩/扩写”为抽取式，“换语言”只改标题与备注；不支持表格占位符/SmartArt 类特殊模板。

## 示例与自测

`examples/make_demo_case.py` 生成合成论文（3 页、7 章节、Fig. 1 与 Table 1）、模板与 5 条编辑指令；
`python3 src/reproduce.py` 全流程；`tools/selftest.py` 验证：27 项正例通过 + 23 类错误被拦 + 回退生效。
