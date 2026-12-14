# slidefit 验收清单

> 用于复核一次提交是否达到题面要求。每条都能通过运行或阅读验证。

## 核心不变量

**模板被真实套用（母版/版式/占位符继承、主题字体与主题色不改）；内容来自论文原句且证据可回溯；字号在阶梯内、不低于下限；正文与图片在模板版心内且不重叠；图表等比缩放不变形；页脚/页码/标题逐页一致；导出与幻灯片一致；逐页审计可复核；编辑可追溯、可回退。**

由 `src/verify.py` 的 27 项检查基于保存后的真实 PPTX 与版本目录验证。

## 交付物

- [ ] `SKILL.md` 合法 frontmatter，写清用途/调用/输入输出/异常
- [ ] `README.md` 使用与方法说明、限制
- [ ] `environment/resources.yaml`
- [ ] `src/run_case.py`、`src/edit_deck.py`、`src/verify_output.py`
- [ ] `src/template_profile.py`（模板画像）、`src/audit`（逐页审计，在 run_case 中）
- [ ] `src/reproduce.py` 可复现
- [ ] `examples/make_demo_case.py` 现场生成合成论文、模板与编辑指令
- [ ] `tools/selftest.py` 可独立运行且不污染包
- [ ] `SUBMISSION.md`（好任务/好作品/好效果）与 `GITHUB_URL.txt` 在包根目录

## 题面维度对应

| 维度 | 本 Skill 的对应 | 自查 |
|---|---|---|
| 实际效果 40 | 模板套用、页序、证据、备注、导出、逐页审计 | `verification.json` 27 项 |
| 使用增益 25 | 一条命令论文+模板→pptx+PDF；自动版式与适配 | `src/reproduce.py` |
| 创新增益 15 | 模板画像与版式按占位符类型选择；字号阶梯；图表保比容器；批量一致与导出一致校验 | `template_report.json`、`audit.md` |
| 可靠体验 10 | 异常处理；缺字体/无模板/无渲染器都如实记录 | `uncertainty` |
| 生态贡献 10 | 模板准备规范、依赖、示例、限制、维护说明 | 本包文本资源 |

## 负例测试（必须全部被拦）

- [ ] 数字不在论文 → `numbers_traceable`
- [ ] 引用不存在的图 → `figure_refs_valid`
- [ ] 删备注 / 备注抄页面 → `notes_present` / `notes_not_repeated`
- [ ] 超页数 / 空标题 / 改主题 → `slide_count` / `placeholders_filled` / `template_preserved`
- [ ] 证据页码错 → `evidence_complete`；缺预览 → `render`
- [ ] 字号溢出框 → `text_fits`
- [ ] 缺版本快照 / 编辑无日志 / diff 缺页 → `versions` / `edits_logged` / `diff_consistent`
- [ ] 图片变形 → `figure_aspect`；形状越出页面/版心 → `layout_bounds`
- [ ] 字号低于下限 → `font_floor`；字号不在阶梯 → `type_scale`
- [ ] 显式非主题字体 → `theme_fonts`；形状重叠 → `no_overlap`
- [ ] 页脚几何不一致 → `batch_consistency`；PDF 尺寸/页数不符 → `export_consistent`
- [ ] 缺模板报告 → `template_profile`；缺逐页审计 → `audit`
- [ ] 回退到某版本后内容恢复且校验通过（动作测试）

## 异常输入

- [ ] 没有论文 PDF → `failed`
- [ ] 无模板 → 起始 deck 母版或默认主题并注明
- [ ] 模板字体本机不可用 → `fonts_found` + `uncertainty`
- [ ] 图表裁图失败 → 保留文字与引用并说明
- [ ] 无渲染器 → 标 `render.available=false`；可用 office 渲染器导出 PDF 后 `verify_output.py`
- [ ] 回退不存在的版本 → 明确报错，不改文件

## 已知限制

- 抽取式编辑；章节/图表识别启发式；特殊模板不支持；未在平台固定案例上运行
