---
name: paperdeck
description: "Turn a research paper PDF into an editable academic presentation that keeps a page-level evidence trail. Reads the case (paper PDF, template or starting deck, slide limit, language), extracts sections, figures/tables with captions and page numbers, plans a narrative (title, research question, approach, one evidence slide per figure/table, limitations, takeaways, sources), builds a PPTX on the case's template using its layouts/placeholders without changing the theme, writes speaker notes per slide, writes evidence_map.json (every slide -> paper page, section, figure/table label, verbatim quote, numbers), renders PDF+PNG previews when a converter exists, and verifies the saved files: slide count, template/theme preserved, placeholders filled, notes present and not repeating the slide, quotes found on their cited page, numbers traceable to the paper, figure references existing, text fitting its box, editability, previews. Run as: python3 run_case.py <input_dir> <output_dir>. Use when a paper (PDF) plus a template/deck must become a presentable, editable, evidence-mapped slide deck. Trigger on: 论文转PPT, 学术汇报, 幻灯片, 演示文稿, 主讲, 组会, 页级证据, 讲稿备注, paper to slides, presentation, deck, pptx, template, speaker notes, evidence map."
whenToUse: "A case supplies a paper PDF and (optionally) a .pptx template or starting deck with a slide limit / language / audience, and asks for an editable academic presentation with page-level evidence mapping, notes and a rendered preview."
---

# paperdeck — 论文转学术 PPT（组织页面，也保留证据映射）

把一篇论文变成**可讲、可核验、可编辑**的演示文稿：主线（问题→方法→证据→结论）成立，
每页一个主张，每条要点都是**论文原句**，并挂到论文页/章节/图表编号；
用案例给定的模板（母版/版式/主题不动）生成可编辑 PPTX，每页有讲稿备注，
产出 `evidence_map.json`、`presentation.pptx`、`presentation.pdf` + 逐页 PNG、`result.json`。

## 调用方式

> 输出目录必须传 `/app/output`（评测从该目录取 result.json 与产物）；Skill 通常安装在 `/skills/weekly-skill`；根目录与 `src/` 各有一份 `run_case.py` 入口。

```bash
python3 run_case.py <input_dir> <output_dir>
# 例：python3 run_case.py /input /app/output
```

输入目录：`case.json`、`task.md`、论文 `*.pdf`、模板 `*.pptx`（或起始 deck；都没有时用内置默认主题）。
`case.json` 可给：`paper`/`pdf`、`template`/`starting_deck`、`max_slides`/`slide_count`、`min_slides`、
`language`、`audience`、`duration_min`、`title`、`required_sections`、`output_contract`。

| 产出 | 内容 |
|---|---|
| `presentation.pptx` | 可编辑演示文件（模板版式、占位符已填、每页备注、证据配图） |
| `presentation.pdf` + `previews/slide-XX.png` | 真实渲染预览（有转换器时） |
| `outline.json` | 页级大纲：标题、要点、配图、备注、来源 |
| `evidence_map.json` | **页级证据映射**：每页 → 论文页、章节、图表编号、原文引用、数字 |
| `manifest.json` | 写入清单：版式名、形状名、文本、字号、框几何、图片；模板路径 |
| `render_record.json` | 渲染器、PDF/预览、页数；不可用时如实说明 |
| `verification.json` | 13 项校验 |
| `result.json` | 契约字段 + `status` + `uncertainty` |

## 主线如何组织（不是切段落）

1. **解析论文**：按页面抽文本；识别章节（abstract/introduction/methods/results/discussion/limitations/conclusion）；
   识别 `Fig. N.` / `Table N.` 题注（记录页码/题注/所在页面区域），并用页面图像块的真实矩形裁出证据图。
2. **页序骨架**：标题页 → 研究问题 → 方法路线 → 每个图/表一页证据 → 局限 → 结论 → 来源；
   证据页数量按 `max_slides` 预算裁剪；页数不足上限时再加来源页。
3. **要点**：一律取论文原句（不重写、不改数字）；证据页 = 题注 + 引用该图表的句子 + 紧随其后的支撑句（≤3 条）。
4. **讲稿备注**：与页面文字分离（过渡/强调/被问到时指向哪页哪个图表），每页都有。
5. **模板适配**：按**占位符类型**（title/subtitle/body/picture）选择版式，不按版式名硬编码；
   主题 XML/母版/版式集合不改；超长标题按框大小自适应字号（记录到 manifest，校验用记录值）；
   含图的证据页把正文框缩到 44% 宽并四边一起设（只改 width 会让高度归零）。

## 证据与数字规则（校验器逐条回查）

| 规则 | 做法 |
|---|---|
| 引用必须真在那一页 | `evidence_map.json` 每条有 `paper_page` + `quote`；校验时在**该页文本**里找 |
| 数字不重打 | 要点来自论文原句；校验器收集幻灯片数字，逐个在论文全文中查找 |
| 图表引用必须存在 | 幻灯片里的 `Fig. N`/`Table N` 必须出现在论文抽取到的图表清单里 |
| 备注不重复页面 | 备注与页面文字不同（并写明过渡/强调/备用证据） |
| 模板不被覆盖 | 输出与模板的 `ppt/theme/theme0.xml` 哈希一致、母版/版式集合包含模板的 |

## 校验（13 项，基于保存后的真实 PPTX）

`file_opens`、`slide_count`、`template_preserved`、`placeholders_filled`、`notes_present`、
`notes_not_repeated`、`evidence_complete`、`numbers_traceable`、`figure_refs_valid`、`text_fits`、
`editable`、`render`、`language_labels`。
文字与字号**从真实 PPTX 的对应形状读回**（按 manifest 形状名回查），不信任内存模型。

## 渲染

`src/run_case.py` 依次尝试：LibreOffice（soffice/libreoffice，含常见安装路径）→ Windows 上的
PowerPoint COM → 都没有则记录 `render.available=false`（不假装有预览）。

如果运行环境提供 **office 渲染器工具** 而脚本未能转换：
1. 用该工具把 `<output>/presentation.pptx` 导出为 `<output>/presentation.pdf`；
2. 运行 `python3 src/verify_output.py <output>` —— 它会重做 PNG 预览并重新校验（不渲染就不标通过）。

## 异常处理

| 情况 | 行为 |
|---|---|
| 没有论文 PDF | `status: failed`，退出码 2 |
| 未识别摘要/章节 | 取正文句子，并在 `uncertainty` 说明 |
| 没有模板 | 用起始 deck 的母版；都没有就用默认主题并注明 |
| 图表裁图失败 | 证据页保留文字与引用，`uncertainty` 说明 |
| 页数超限 | 先裁证据页，再省略“来源”页；仍超则校验报 `slide_count` |
| 长标题/长文本 | 按框自适应字号并记录；低于下限仍溢出则 `text_fits` 报错 |
| 要求中文 | 标题/备注用中文；要点与引用保持论文原文语言并在 `uncertainty` 说明（不擅自翻译） |
| 无渲染器 | 记录不可用；按上面两步用环境工具补渲染并复核 |

## 能力边界

不负责论文精读结论、不重新设计科研图、不做学术写作润色；不虚构作者/年份/期刊；
只对“论文内容如何变成可讲、可核验、可编辑的学术 PPT”负责。未见作者信息时不编造。

## 示例与自测

`examples/make_demo_case.py` 生成合成论文 PDF（3 页、7 章节、Fig. 1 与 Table 1）与模板 PPTX；
`python3 src/reproduce.py` 全流程重跑；`tools/selftest.py` 验证正例通过 + 十类错误被拦。
