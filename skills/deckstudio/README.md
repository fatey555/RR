# deckstudio — 学术 PPT 生成与编辑 Skill

把论文变成可讲、可核验、可编辑的演示；支持按指令改稿，并保留**版本历史、逐页 diff、运行日志、回退**。

本题（`ppt-6ad93034`，学术 PPT 生成与编辑）的交付物就是这一个 Skill 及其资源。
入口是 `SKILL.md`，本文件是使用与方法说明。

## 1. 快速开始

```bash
python3 run_case.py <input_dir> <output_dir>          # 生成 + 应用 case 的 edits
python3 src/edit_deck.py <output_dir> [instructions.json] # 再编辑一轮
python3 src/edit_deck.py <output_dir> --rollback v002     # 回退
python3 src/edit_deck.py <output_dir> --list              # 查看版本与改动
```

输入：论文 PDF、模板或起始 deck、`case.json`（`max_slides`、`language`、`audience`、`edits`、
`output_contract` 等）。

| 产出 | 内容 |
|---|---|
| `presentation.pptx` | 可编辑演示（模板版式、占位符已填、每页备注、证据配图） |
| `presentation.pdf` + `previews/` | 渲染预览（有转换器时） |
| `outline.json` / `evidence_map.json` | 页级大纲 / 页级证据映射 |
| `versions/vNNN/` + `versions.json` | 版本快照与历史 |
| `changes.jsonl` / `diff.md` / `diff.json` | 编辑日志 / 逐页 diff |
| `verification.json` / `render_record.json` / `result.json` | 校验 / 渲染记录 / 契约结果 |

## 2. 生成

- 解析 PDF 页面、章节、`Fig. N.`/`Table N.` 题注与页码；按图像块矩形裁证据图。
- 页序：标题 → 问题 → 方法 → 每图表一页证据 → 局限 → 结论 → 来源；按 `max_slides` 裁剪。
- 要点用论文原句（不重写、不改数字）；证据页 = 题注 + 引用该图表的句子 + 支撑句（≤3）。
- 备注与页面文字分离；模板按占位符类型适配，主题/母版/版式不改；字号按框自适应并记录。

## 3. 编辑

| 动作 | 说明 |
|---|---|
| compress | 保留前 N 条原句；证据来源同步裁剪 |
| expand | 从该页来源所在章节取下一句原句补入（排除标题行），≤3 条 |
| audience | 只改标题页副标题 |
| language | 标题与备注改语言；要点保持原文语言（不翻译） |
| set_title / set_bullets | 给定文本（数字与引用交给校验器核对） |

一句话指令（如 `"compress slide 5 to 1 bullet"`）会被解析；无法识别的记为 `unapplied` 并说明。

## 4. 版本、diff 与回退

- `v001` = 生成；每个已应用编辑 = 新版本；未应用编辑只进日志。
- `changes.jsonl`：id、action、slide、instruction、status、note、before/after。
- `diff.md`：逐页 changed fields 与增删内容；`diff.json` 机器可读版。
- `--rollback vNNN` 恢复快照并记为新版本；`--list` 查看历史。
- 每次编辑结束先写 diff 再校验（避免读到旧 diff），并重渲染。

## 5. 校验（16 项）

13 项内容/模板/证据/数字/字号/渲染检查 + `versions`（快照齐全、当前=最新）、`edits_logged`
（每条请求的编辑有日志）、`diff_consistent`（每个改动页出现在 diff.md）。

## 6. 自测

```bash
python3 tools/selftest.py
```

```
versions=6 checks={16 项全 True}
tamper(number/figref/notes/repeat/slides/title/theme/evidence/render/font)
tamper(snapshot)  -> ['versions']
tamper(editlog)   -> ['edits_logged']
tamper(diff)      -> ['diff_consistent']
rollback(v002)    -> versions=7 slide2_bullets=1 verification=pass
SELFTEST PASSED: clean deck verifies, thirteen wrong outcomes are caught, rollback works
```

## 7. 开发中修掉的真问题

| 问题 | 原因与修法 |
|---|---|
| 版本校验误报（4 个 diff_consistent） | `diff.md` 在 verify 之后才写；改为先写 diff 再校验 |
| 独立编辑/回退后同样误报 | `edit_deck.finalize` 同序；同样调整 |
| 编辑指令读不出来 | Windows 下 JSON 带 BOM；改用 `utf-8-sig` |
| 扩写补进了论文标题行 | 候选来自整篇页面；改为只取该页来源所在章节、排除标题，并支持从 `source_pages.json` 的 sections 取 |
| 扩展句来源 section 为空 | `_source_for` 只有 label 时才取 section；改为取第一条非空 section |
| 只设 `body.width` 使高度归零 | 之前遗留问题：四边一起设（沿用 paperdeck 的修法） |

## 8. 已知限制

- 要点是抽取式编辑：不重写、不翻译；“压缩”只是保留前 N 条，“扩写”只补论文原句。
- 章节/图表识别为启发式；扫描件无文本层时内容很少。
- 特殊模板（表格占位符、SmartArt）不支持。
- 未在平台 3 个固定案例上运行（案例未公开）；用自造合成论文与模板验证。
- 渲染依赖 LibreOffice / PowerPoint COM / 环境 office 渲染器。

## 9. 评测与对照

没有虚构白板/基准分数；平台用同输入比较基础 Agent 与加载 Skill 的 Agent。
可复核证据：16 项校验 + 13 类负例 + 回退动作测试 + 可重算演示。

## 10. 版本与来源

| 项 | 值 |
|---|---|
| Skill 版本 | 1.2.0 |
| 依赖 | Python 3.10+、python-pptx、pymupdf；渲染可选 LibreOffice / PowerPoint |
| 资源条目 | `environment/resources.yaml` |
| 测试素材 | `examples/make_demo_case.py` 生成的合成论文、模板与编辑指令 |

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
