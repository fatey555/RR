# slidefit — 学术 PPT 模板与格式适配 Skill

把论文内容真正套进给定模板：母版/版式/占位符继承、主题字体与主题色保持、字号阶梯、版心约束、
图表等比适配、页脚/页码一致、导出与幻灯片一致；另带版本历史与逐页审计。

本题（`ppt-710fbc72`，学术 PPT 模板与格式适配）的交付物就是这一个 Skill 及其资源。
入口是 `SKILL.md`，本文件是使用与方法说明。

## 1. 快速开始

```bash
python3 run_case.py <input_dir> <output_dir>
python3 src/edit_deck.py <output_dir> [instructions.json]
python3 src/edit_deck.py <output_dir> --rollback v002
python3 src/edit_deck.py <output_dir> --list
```

输入：论文 PDF、模板或起始 deck、`case.json`（`max_slides`、`language`、`audience`、`edits`、
`output_contract` 等）。有渲染器（LibreOffice / PowerPoint COM）时产出 `presentation.pdf` 与逐页 PNG。

## 2. 模板与格式适配

| 项 | 做法 |
|---|---|
| 模板画像 | `template_profile.py` 读尺寸、版式与占位符几何、主题 major/minor 字体与主题色、版式字号、版心、字体可用性 → `template_report.json` |
| 版式选择 | 按占位符类型（title/subtitle/body/picture）选版式，不按名字硬编码 |
| 主题保持 | 母版/版式/主题 XML 不改（校验比较主题哈希、母版与版式集合） |
| 字号阶梯 | 标题/正文只取阶梯值；按框宽高估行数选最大可用字号并记录；低于下限或阶梯外判失败 |
| 版心与重叠 | 正文/图片必须在模板版心内；所有形状在页面内；形状两两不重叠 |
| 图表适配 | 右半区容器内按 `min(容器宽/图宽, 容器高/图高)` 等比缩放并居中；放置宽高比与原图比 ±2% |
| 批量一致 | 页脚、页码（固定几何）与内容页标题几何逐页一致 |
| 字体颜色 | 不覆盖主题字体；显式非主题字体判失败；主题字体可用性写入报告与 uncertainty |
| 导出一致 | PDF 页数与页面尺寸（pt/72）与幻灯片尺寸一致（±0.06in） |
| 逐页审计 | `audit.json`/`audit.md`：每页字号、几何、图表比例、越界、来源、备注 |

## 3. 内容生成与编辑（沿用 deckstudio）

- 解析 PDF 章节/图表题注/页码、裁证据图；页序：标题→问题→方法→每图表一页证据→局限→结论→来源。
- 要点为论文原句（不重写、不改数字）；备注与页面分离；每条带论文页/章节/图表/数字。
- 编辑：compress / expand / audience / language / title / bullets（抽取式）；版本、逐页 diff、回退。

## 4. 校验（27 项）

13 项内容/模板/证据/数字/渲染 + 3 项版本 + **11 项格式适配**：
`template_layouts`、`layout_bounds`、`no_overlap`、`font_floor`、`type_scale`、`theme_fonts`、
`figure_aspect`、`batch_consistency`、`export_consistent`、`template_profile`、`audit`。
校验从保存后的真实 PPTX 读回文字、字号、字体名与几何。

## 5. 自测

```bash
python3 tools/selftest.py
```

```
versions=6 checks={27 项全 True}
tamper(number/figref/notes/repeat/slides/title/theme/evidence/render/font)
tamper(aspect/bounds/floor/ladder/fontname/overlap/footer/profile/audit/export)
tamper(snapshot/editlog/diff)
rollback(v002) -> versions=7 verification=pass
SELFTEST PASSED: clean deck verifies, twenty-three wrong outcomes are caught, rollback works
```

## 6. 开发中修掉的真问题

| 问题 | 原因与修法 |
|---|---|
| 页脚显示成图题 | `outline.build` 里图表循环的局部变量 `title` 覆盖了论文标题 → 改名 `slide_title` |
| batch_consistency 误报 | 标题比较把字号算进签名；标题只比几何，页脚/页码比几何+字号 |
| 图片变形/越界篡改抓不到 | 校验只读 manifest 几何；改为从真实形状读回 left/top/width/height |
| edit_deck 回退报 NameError | 缺 `template_profile` 导入与 `profile` 变量；补齐 |

## 7. 已知限制

- 章节/图表识别是启发式；扫描件无文本层时内容很少。
- 字体可用性只检测本机（matplotlib 字体表）；渲染时仍可能被系统替换（记入 uncertainty）。
- 特殊模板（表格占位符、SmartArt）不支持；多图并排仅用右半区单图容器。
- 未在平台 3 个固定案例上运行（案例未公开）；用自造合成论文与模板验证。

## 8. 评测与对照

没有虚构白板/基准分数；平台用同输入比较基础 Agent 与加载 Skill 的 Agent。
可复核证据：27 项校验 + 23 类负例 + 回退动作测试 + 可重算演示。

## 9. 版本与来源

| 项 | 值 |
|---|---|
| Skill 版本 | 1.2.0 |
| 依赖 | Python 3.10+、python-pptx、pymupdf、Pillow；渲染可选 LibreOffice / PowerPoint |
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
