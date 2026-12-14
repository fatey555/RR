# paperdeck 验收清单

> 用于复核一次提交是否达到题面要求。每条都能通过运行或阅读验证。

## 核心不变量

**主线来自论文自身的章节与图表（问题→方法→证据→局限→结论），不是段落搬运；每条要点是论文原句、不改写、不改数字；每页有证据映射（论文页/章节/图表编号/引用）；讲稿备注与页面文字分离；模板主题/版式保持；输出是可编辑 PPTX 并有真实渲染预览。**

由 `src/verify.py` 的 13 项检查基于保存后的真实 PPTX 验证。

## 交付物

- [ ] `SKILL.md` 合法 name/description frontmatter，写清用途/调用/输入输出/异常
- [ ] `README.md` 使用与方法说明、限制
- [ ] `environment/resources.yaml`
- [ ] `src/run_case.py` 端到端可运行（论文 PDF + 模板 → PPTX + PDF + JSON）
- [ ] `src/verify_output.py` 外部渲染后复核
- [ ] `src/reproduce.py` 可复现
- [ ] `examples/make_demo_case.py` 现场生成合成论文与模板
- [ ] `tools/selftest.py` 可独立运行且不污染包
- [ ] `SUBMISSION.md`（好任务/好作品/好效果）与 `GITHUB_URL.txt` 在包根目录

## 题面评分维度对应

| 维度 | 本 Skill 的对应 | 自查 |
|---|---|---|
| 实际效果 40 | 主线页序、逐条原句要点、证据映射、模板版式、备注、渲染预览 | `verification.json` 13 项 |
| 使用增益 25 | 一条命令从论文到 PPT+PDF；无需手工排版 | `src/reproduce.py` |
| 创新增益 15 | 页级证据映射（页码+图表+引用+数字）与自动校验；按占位符类型选版式；备注与页面分离 | `evidence_map.json`、`verify.py` |
| 可靠体验 10 | 异常处理表；不渲染不标通过；未知章节/无模板都有记录 | `uncertainty` |
| 生态贡献 10 | 文档、模板要求、示例、限制、维护说明齐备 | 本包全部文本资源 |

## 负例测试（必须全部被拦）

- [ ] 改幻灯片数字（论文里没有）→ `numbers_traceable`
- [ ] 引用不存在的图（Fig. 9）→ `figure_refs_valid`
- [ ] 删除讲稿备注 → `notes_present`
- [ ] 备注抄页面文字 → `notes_not_repeated`
- [ ] 页数超过上限 → `slide_count`
- [ ] 标题为空 → `placeholders_filled`
- [ ] 主题/版式被改 → `template_preserved`
- [ ] 证据页码与引用不符 → `evidence_complete`
- [ ] 缺 PDF 预览 → `render`
- [ ] 字号溢出文本框 → `text_fits`

## 异常输入

- [ ] 没有论文 PDF → `failed`
- [ ] 未识别章节/摘要 → 用正文并记 `uncertainty`
- [ ] 无模板 → 起始 deck 母版或默认主题，并记 `uncertainty`
- [ ] 图表裁图失败 → 保留文字与引用并记录
- [ ] 页数超限 → 先裁证据页再到来源页；仍超则校验报错
- [ ] 无渲染器 → 标 `render.available=false`，不假造预览

## 已知限制

- 需 PDF 文本层；扫描件基本取不到内容
- 章节/图表识别是启发式；特殊模板（表格占位符/SmartArt）不支持
- 不编造作者/年份/期刊
- 语言：标题/备注按要求的语言，引用保持原文语言
- 未在平台 3 个固定案例上运行（案例未公开）
