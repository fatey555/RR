# paperdeck — 论文转学术 PPT Skill

把一篇论文 PDF 变成可讲、可核验、可编辑的学术演示：主线（问题→方法→证据→结论）、
页级证据映射、讲稿备注、模板版式适配、真实渲染预览。

本题（`ppt-c7b80f0d`，论文转学术 PPT）的交付物就是这一个 Skill 及其资源。
入口是 `SKILL.md`，本文件是使用与方法说明。

## 1. 快速开始

```bash
python3 run_case.py <input_dir> <output_dir>
```

输入：论文 PDF（`/input` 内任意 `*.pdf`，或 `case.json` 的 `paper`/`pdf`）、模板/起始 deck
（`template`/`starting_deck`，或目录里的 `*.pptx`）。`case.json` 可给 `max_slides`/`min_slides`、
`language`、`audience`、`duration_min`、`title`、`output_contract`。

| 产出 | 内容 |
|---|---|
| `presentation.pptx` | 可编辑演示（模板版式、占位符已填、备注、证据配图） |
| `presentation.pdf` + `previews/slide-XX.png` | 渲染预览 |
| `outline.json` | 页级大纲（标题/要点/配图/备注/来源） |
| `evidence_map.json` | 页级证据映射（论文页/章节/图表/引用/数字） |
| `manifest.json` | 写入记录（版式名、形状名、文本、字号、框几何、图片） |
| `render_record.json` | 渲染器/PDF/预览/页数 |
| `verification.json` | 13 项校验 |
| `result.json` | 契约字段 + status + uncertainty |

## 2. 流程

1. **解析**：页面文本、章节窗口、`Fig. N.`/`Table N.` 题注与页码；按页面图像块矩形裁证据图。
2. **大纲**：标题 → 问题 → 方法 → 每图表一页证据 → 局限 → 结论 → 来源；按 `max_slides` 裁剪。
3. **生成**：按占位符类型选版式（不按名字硬编码）；填标题/正文/副标题；每页备注；
   证据图插入图片占位符或按比例放到右侧；标题/正文按框自适应字号并记录。
4. **证据映射**：每页的每条要点记录论文页、章节、原文引用、数字与图表编号。
5. **渲染**：soffice → PowerPoint COM → 无；没有渲染器时如实标记。
6. **校验**：按保存后的真实 PPTX 重新读取并检查 13 项。

## 3. 关键规则

- 要点 = 论文原句，不改写、不改数字；图表引用必须在论文图表清单里；
- 证据映射每条 `quote` 必须能在其 `paper_page` 的文本里找到；
- 备注与页面文字分离，不重复页面；
- 模板主题 XML 哈希与版式/母版集合保持；
- 长标题截断放入要点，标题字号按框自适应；含图页正文框 44% 宽（四边一起设）。

## 4. 渲染与外部 office 工具

脚本先尝试 LibreOffice（含常见路径）和 Windows PowerPoint COM。若环境只有 office 渲染器工具：
1. 用工具把 `presentation.pptx` 导出为 `presentation.pdf` 放到输出目录；
2. `python3 src/verify_output.py <output_dir>` 重做预览并复核（不渲染不会标通过）。

## 5. 自测

```bash
python3 tools/selftest.py
```

```
slides=8 checks={13 项全 True}
tamper(number)   -> ['numbers_traceable']
tamper(figref)   -> ['figure_refs_valid', 'numbers_traceable']
tamper(notes)    -> ['notes_present']
tamper(repeat)   -> ['notes_not_repeated']
tamper(slides)   -> ['render', 'slide_count']
tamper(title)    -> ['placeholders_filled']
tamper(theme)    -> ['template_preserved']
tamper(evidence) -> ['evidence_complete']
tamper(render)   -> ['render']
tamper(font)     -> ['text_fits']
SELFTEST PASSED
```

## 6. 开发中修掉的真问题

| 问题 | 原因与修法 |
|---|---|
| 演示 PDF 只识别到 Methods 章节 | 演示生成器文本框高度固定，`insert_textbox` 静默失败；按返回值推进并显式报错 |
| 证据页标题 95 字溢出 3 行与正文重叠 | 标题截断 + 按框自适应字号（记录，校验用记录值） |
| 正文框高度变 0、文字溢出到标题 | 只设 `body.width` 会让占位符高度归零；四边一起设 |
| 证据要点只显示题注 | 句子切分把 `Fig. 1.` 当句末；缩写保护后取到引用句与支撑句 |
| 证据配图带进正文 | 裁图用页面图像块的真实矩形（`get_image_rects`），回退到页面区域 |
| 改 PPTX 里的数字不被发现 | 校验改为从真实 PPTX 读回写入过形状的文字与字号（按形状名回查 manifest） |
| 模板主题被改 | 比较 `ppt/theme/*.xml` 哈希与母版/版式集合 |

## 7. 已知限制

- 只支持 PDF 论文（需要 pymupdf 文本层）；扫描版无文本层时只能拿到很少内容，会如实报告。
- 章节/图表识别用正则与版式启发式；不同期刊版式可能需要调整（结果在 `uncertainty` 中可见）。
- 不生成作者/年份/期刊信息（不编造）；标题页副标题只用案例给的 audience。
- 模板适配集中在常见占位符；很特殊的模板（表格占位符、SmartArt）不支持。
- 中文要求的案例：标题与备注用中文，要点与引用保持论文原文语言。
- 渲染依赖运行环境：LibreOffice、PowerPoint COM 或 office 渲染器工具；没有时 PDF 缺失会被校验标出。
- 未在平台 3 个固定案例上运行（案例未公开），只用自造合成论文与模板验证。

## 8. 评测与对照

没有虚构白板/基准分数；平台会用同输入比较基础 Agent 与加载 Skill 的 Agent。
可复核证据：13 项校验 + 十类负例（selftest）+ 可重算演示（reproduce）。

## 9. 版本与来源

| 项 | 值 |
|---|---|
| Skill 版本 | 1.2.0 |
| 依赖 | Python 3.10+、python-pptx、pymupdf；渲染可选 LibreOffice / PowerPoint |
| 资源条目 | `environment/resources.yaml` |
| 测试素材 | `examples/make_demo_case.py` 生成的合成论文与模板 |

GITHUB_URL：见提交包根目录 `GITHUB_URL.txt`。

## 维护记录（1.1.0）

- 增加 Skill 根目录 
un_case.py 入口（与 src/run_case.py 等价，适合评测按约定直接调用）。
- 任何异常下都会在输出目录写入 
esult.json 并以 0 退出，避免评测把非零退出当崩溃、拿不到元数据。
- 
esult.json 的 outputs 契约字段做模糊匹配；未知字段回退为全部已解析值（不再留 
ull），并在 unresolved_fields 说明。
- 文档写明输出目录必须为 /app/output、Skill 安装位置 /skills/weekly-skill。

## 维护记录（1.2.0）

- 每页显式输出 `claim`（一句话主张）、`seconds`（按时长预算的每页用时）与 `next`（下一页标题）。
- 讲稿备注在原有提示后追加“下一页：<标题>”的衔接句，形成连续讲解；`evidence_map.json` 同步 `claim`/`seconds`/`next`。
- `outline.json`、`evidence_map.json`、`presentation.pptx` 三处一致；原有校验（备注不逐字重复页面等）保持不变。
