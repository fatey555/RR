---
name: deckstudio
description: "Turn a paper PDF into an editable academic presentation, then edit it in rounds while keeping a version trail. Reads the case (paper PDF, template or starting deck, slide limit, language, audience), extracts sections, figures/tables with captions and page numbers, plans a narrative (title, research question, approach, one evidence slide per figure/table, limitations, takeaways, sources), builds a PPTX on the case's template using its layouts/placeholders without changing the theme, writes speaker notes and a page-level evidence map, applies edit instructions (compress/expand/audience/language/title or bullet replacement) extractively without rewriting paper facts, snapshots every applied edit as a version in versions/vNNN, logs changes in changes.jsonl, writes a per-page diff (diff.md), renders PDF+PNG previews and verifies the saved files (slide count, template preserved, placeholders, notes, quotes on their cited page, numbers traceable, figure references, text fit, editability, previews, version history, edit log, diff consistency). Run as: python3 run_case.py <input_dir> <output_dir>. Use when a paper plus a template/deck must become a presentable, editable, evidence-mapped deck that may be revised in rounds with a reviewable history. Trigger on: 学术PPT, 论文转PPT, 生成与编辑, 幻灯片, 演示文稿, 组会, 答辩, 逐页diff, 版本, 回退, 压缩, 扩写, 换受众, 中文, English, paper to slides, presentation, deck, pptx, template, speaker notes, evidence map, edit, version, rollback."
whenToUse: "A case supplies a paper PDF and (optionally) a .pptx template or starting deck plus slide/language/audience constraints, and asks for an editable academic presentation with page-level evidence mapping, notes, a rendered preview, and possibly further edit rounds with a reviewable version history."
---

# deckstudio — 学术 PPT 生成与编辑（组织页面，也保留证据映射）

把论文变成可讲、可核验、可编辑的演示，并支持**按指令改稿**：
生成（主线页序 + 原句要点 + 证据映射 + 讲稿备注 + 模板适配 + 渲染校验）
+ 编辑（压缩/扩写/换受众/换语言/改标题或要点）+ **版本历史、逐页 diff、运行日志、回退**。

## 调用方式

> 输出目录必须传 `/app/output`（评测从该目录取 result.json 与产物）；Skill 通常安装在 `/skills/weekly-skill`；根目录与 `src/` 各有一份 `run_case.py` 入口。

```bash
python3 run_case.py <input_dir> <output_dir>      # 生成 + 应用 case 里的 edits
python3 src/edit_deck.py <output_dir> [instructions.json]   # 追加一轮编辑
python3 src/edit_deck.py <output_dir> --rollback v002       # 回退到某版本
python3 src/edit_deck.py <output_dir> --list                # 查看版本与改动
```

输入目录：`case.json`、`task.md`、论文 `*.pdf`、模板/起始 deck `*.pptx`。
`case.json` 可给：`paper`/`pdf`、`template`/`starting_deck`、`max_slides`/`min_slides`、`language`、
`audience`、`duration_min`、`title`、`edits`/`edit_requests`/`instructions`、`output_contract`。

| 产出 | 内容 |
|---|---|
| `presentation.pptx` | 可编辑演示（模板版式、占位符已填、每页备注、证据配图） |
| `presentation.pdf` + `previews/slide-XX.png` | 真实渲染预览（有转换器时） |
| `outline.json` | 页级大纲（标题/要点/配图/备注/来源） |
| `evidence_map.json` | 页级证据映射（论文页/章节/图表/引用/数字） |
| `versions/vNNN/` + `versions.json` | 每个版本的可编辑源快照与历史 |
| `changes.jsonl` | 逐条编辑日志（改了什么、哪页、为什么、是否应用） |
| `diff.md` + `diff.json` | 逐页 diff（v001 → 当前） |
| `render_record.json` | 渲染器/PDF/预览/页数 |
| `verification.json` | 16 项校验 |
| `result.json` | 契约字段 + `status` + `uncertainty` |

## 生成（同 paperdeck 的方法）

- **解析**：页面文本、章节窗口、`Fig. N.`/`Table N.` 题注与页码；按页面图像块矩形裁证据图；标题取首页最大字号文本。
- **页序**：标题 → 研究问题 → 方法路线 → 每图表一页证据 → 局限 → 结论 → 来源；按 `max_slides` 裁剪。
- **要点**：论文原句，不改写、不改数字；证据页 = 题注 + 引用该图表的句子 + 支撑句（≤3 条）。
- **备注**：与页面文字分离（过渡/强调/被问到时指向哪页哪个图表）。
- **模板**：按占位符类型（title/subtitle/body/picture）选版式；主题 XML/母版/版式不改；
  标题/正文按框自适应字号（记录字号）；含图页正文框缩到 44% 宽并四边一起设。

## 编辑（按指令，抽取式，不编造）

| 动作 | 说明 |
|---|---|
| `compress`（`keep_bullets`） | 保留前 N 条要点（原文不动）；证据引用同步裁剪 |
| `expand`（`add_sentences`） | 从**该页来源所在章节**取下一句原文补入（不含标题行），≤3 条 |
| `audience`（`audience`） | 只改标题页副标题；“受众”不是改事实 |
| `language`（`language`: zh/en） | 标题与讲稿备注改用该语言；要点保持论文原文语言（不翻译） |
| `set_title`/`title` | 给定标题文本 |
| `set_bullets`/`bullets` | 给定要点文本（数字/引用由校验器对照论文核对） |

也接受一句话指令（如 `"compress slide 5 to 1 bullet"`）：解析 slide 编号、动作与参数；
无法识别的动作或参数记为 `unapplied` 并写明原因，不静默丢弃。

## 版本与 diff

- 基线 `v001` = 生成的 deck；每个**已应用**的编辑重建 deck 并快照为 `v002`、`v003`…；
  未应用的编辑只进日志（带原因）。
- `changes.jsonl` 每行一条记录：`id`、`action`、`slide`、`instruction`、`status`、`note`、`before`/`after`。
- `diff.md` 逐页列出 changed fields（title / bullets / notes / image / sources）与增删内容；
  `diff.json` 是同一 diff 的机器可读版。
- `--rollback vNNN` 恢复该版本源文件并记为**新版本**（历史不重写）；`--list` 查看历史。
- 每次 `edit_deck` 结束会重渲染并重新校验（diff 先写、再校验，避免读到旧 diff）。

## 校验（16 项，基于保存后的真实 PPTX 与版本目录）

`file_opens`、`slide_count`、`template_preserved`、`placeholders_filled`、`notes_present`、
`notes_not_repeated`、`evidence_complete`、`numbers_traceable`、`figure_refs_valid`、`text_fits`、
`editable`、`render`、`language_labels`，以及
`versions`（版本快照齐全且当前文件=最新版本）、`edits_logged`（每条请求的编辑都有日志）、
`diff_consistent`（v001→当前的每个改动页都出现在 diff.md）。

## 异常处理

| 情况 | 行为 |
|---|---|
| 没有论文 PDF | `status: failed`，退出码 2 |
| 编辑找不到页/参数缺失/动作未知 | 记为 `unapplied` + 原因，列入 `uncertainty`，不影响其余 |
| 未识别摘要/章节 | 取正文句子并说明 |
| 没有模板 | 用起始 deck 母版或默认主题，并注明 |
| 图表裁图失败 | 证据页保留文字与引用并说明 |
| 无渲染器 | `render.available=false`；用环境 office 渲染器导出 PDF 后 `src/verify_output.py` 复核 |
| 回退到不存在的版本 | 明确报错，不改文件 |

## 能力边界

不负责论文精读与综述、不重新设计科研图、不做写作润色；“压缩/扩写”是抽取式（保留原句），
“语言”只翻标题与备注；不虚构作者/年份/期刊；不新增科学数据。

## 示例与自测

`examples/make_demo_case.py` 生成合成论文（3 页、7 章节、Fig. 1 与 Table 1）、模板与 5 条编辑指令；
`python3 src/reproduce.py` 全流程；`tools/selftest.py` 验证正例通过 + 13 类错误被拦 + 回退生效。
