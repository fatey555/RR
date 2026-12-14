# deckstudio 验收清单

> 用于复核一次提交是否达到题面要求。每条都能通过运行或阅读验证。

## 核心不变量

**主线来自论文自身的章节与图表（问题→方法→证据→局限→结论），不是段落搬运；每条要点是论文原句、不改写、不改数字；每页有证据映射；讲稿备注与页面文字分离；模板主题/版式保持；编辑为抽取式、可追溯；每个已应用编辑进版本历史，可逐页 diff，可回退；输出是可编辑 PPTX 并有真实渲染预览。**

由 `src/verify.py` 的 16 项检查基于保存后的真实 PPTX 与版本目录验证。

## 交付物

- [ ] `SKILL.md` 合法 frontmatter，写清生成/编辑/版本/回退/异常
- [ ] `README.md` 使用与方法说明、限制
- [ ] `environment/resources.yaml`
- [ ] `src/run_case.py`（生成 + case.edits）
- [ ] `src/edit_deck.py`（追加编辑 / `--rollback` / `--list`）
- [ ] `src/verify_output.py`（外部渲染后复核）
- [ ] `src/reproduce.py` 可复现
- [ ] `examples/make_demo_case.py` 现场生成合成论文、模板与 5 条编辑指令
- [ ] `tools/selftest.py` 可独立运行且不污染包
- [ ] `SUBMISSION.md`（好任务/好作品/好效果）与 `GITHUB_URL.txt` 在包根目录

## 题面评分维度对应

| 维度 | 本 Skill 的对应 | 自查 |
|---|---|---|
| 实际效果 40 | 页数/页序/叙事角色/备注/导出件齐备；数字、图表、引用与论文一致 | `verification.json` 16 项 |
| 使用增益 25 | 一条命令从论文到 PPT+PDF；编辑按指令、无需手工重排 | `src/reproduce.py` |
| 创新增益 15 | 页级证据映射 + 校验；按占位符类型选版式；版本/逐页 diff/回退；抽取式编辑 | `evidence_map.json`、`versions.json`、`diff.md` |
| 可靠体验 10 | 异常处理；未识别指令记 `unapplied`；不渲染不标通过 | `uncertainty` |
| 生态贡献 10 | 文档、依赖、示例、限制、维护说明齐备 | 本包文本资源 |

## 负例测试（必须全部被拦）

- [ ] 改幻灯片数字（论文里没有）→ `numbers_traceable`
- [ ] 引用不存在的图 → `figure_refs_valid`
- [ ] 删除讲稿备注 → `notes_present`
- [ ] 备注抄页面文字 → `notes_not_repeated`
- [ ] 页数超过上限 → `slide_count`
- [ ] 标题为空 → `placeholders_filled`
- [ ] 主题/版式被改 → `template_preserved`
- [ ] 证据页码与引用不符 → `evidence_complete`
- [ ] 缺 PDF 预览 → `render`
- [ ] 字号溢出文本框 → `text_fits`
- [ ] 版本快照缺失 → `versions`
- [ ] 编辑没有日志 → `edits_logged`
- [ ] diff 漏掉改动页 → `diff_consistent`
- [ ] 回退到某版本后内容恢复且校验通过（动作测试）

## 异常输入

- [ ] 没有论文 PDF → `failed`
- [ ] 编辑找不到页/缺参数/未知动作 → `unapplied` + 原因
- [ ] 未识别章节/摘要 → 正文并记 `uncertainty`
- [ ] 无模板 → 起始 deck 母版或默认主题并记
- [ ] 图表裁图失败 → 保留文字与引用并记
- [ ] 无渲染器 → 标 `render.available=false`；可用 office 渲染器导出 PDF 后 `verify_output.py`
- [ ] 回退不存在的版本 → 明确报错，不改文件

## 已知限制

- 抽取式编辑（不重写/不翻译）；压缩=保留前 N 条，扩写=补论文原句
- 需 PDF 文本层；特殊模板不支持；不编造作者/年份/期刊
- 未在平台 3 个固定案例上运行
