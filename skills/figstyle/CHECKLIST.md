# figstyle 验收清单

> 用于复核一次提交是否达到题面要求。每条都能通过运行或阅读验证。

## 核心不变量

**所有图共用一套闭集样式（调色板、字体栈、两种描边、四档字号，同一 style hash）；重着色只改属性、不增删元素、不改文字；每个 object class 都有素材映射；新增图沿用同一规则。**

由 `src/verify.py` 九项检查机器验证。

## 交付物

- [ ] `SKILL.md` 有合法 name/description frontmatter
- [ ] `README.md` 输入输出、方法、限制
- [ ] `prompts.md` 生图模型提示词与验收清单
- [ ] `environment/resources.yaml`
- [ ] `src/run_case.py` 端到端可运行
- [ ] `src/reproduce.py` 可复现
- [ ] `examples/make_demo_case.py` 现场生成合成系列图
- [ ] `tools/selftest.py` 可独立运行且不污染包
- [ ] `SUBMISSION.md`（好任务 / 好作品 / 好效果）与 `GITHUB_URL.txt` 在提交包根目录

## 题面四维度对应

| 题面维度 | 本 Skill 的对应 | 自查方式 |
|---|---|---|
| 指定对象和素材是否用对 | `assets_map.json`（class → 素材/字形）、`data-asset` 标注 | 看 `assets_map.json` 与 `verification.assets_resolved` |
| 画法、配色、字体是否统一 | 闭合调色板、字体栈、描边、字号、`data-style-hash` | `palette_closed` / `fonts_closed` / `stroke_closed` / `style_consistent` |
| 需要保留的内容是否完整准确 | 属性重写不改元素与文字 | `content_preserved` / `labels_preserved` |
| 图稿和配置是否符合交付 | 可编辑 SVG + PNG 预览 + 可复用样式配置 | `previews`、产出文件清单 |

## 负例测试（必须全部被拦）

- [ ] 离调色板的颜色 → `palette_open`
- [ ] 非统一字体 → `font_open`
- [ ] 描边越界 → `stroke_open`
- [ ] 删除元素 → `content_changed`
- [ ] 改文字 → `content_changed`
- [ ] class 未映射 → `asset_unresolved`
- [ ] style hash 不一致 → `style_id_mismatch`
- [ ] PNG 预览缺失 → `preview_missing`

## 异常输入

- [ ] 没有图稿 → `failed`
- [ ] 图无文件也无对象规格 → `unresolved_figures`，其余照常
- [ ] 渲染失败 → SVG 仍产出，记录 `previews_unavailable`
- [ ] class 无素材 → 内置字形并列出 `glyph_assets`
- [ ] 位图输入 → 不改像素，如实报告

## 已知限制

- 只处理 SVG 与对象规格；位图只读不重着色
- 复杂 SVG 滤镜/渐变不改
- 新图布局为确定性网格
- 字号按四档归并
- 4 个固定案例输入未能拉取（bohr/wenyon 未登录）
