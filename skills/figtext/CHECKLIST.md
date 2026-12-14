# figtext 验收清单

> 用于复核一次提交是否达到题面要求。每条都能通过运行或阅读验证。

## 核心不变量

**替换文字只取案例给定的正确文本/中英对照表；语言版本严格按案例要求；除目标标签外，元素、配色、结构、指示关系逐属性保持不变；长标签换行、字号不低于下限、不重叠、不出画布。**

由 `src/verify.py` 九项检查机器验证（目标文字与旧文字从输出 SVG 重新读取）。

## 交付物

- [ ] `SKILL.md` 合法 name/description frontmatter
- [ ] `README.md` 输入输出、方法、限制
- [ ] `prompts.md` 生图模型路线与验收清单
- [ ] `environment/resources.yaml`
- [ ] `src/run_case.py` 端到端可运行
- [ ] `src/reproduce.py` 可复现
- [ ] `examples/make_demo_case.py` 现场生成合成图与标签表
- [ ] `tools/selftest.py` 可独立运行且不污染包
- [ ] `SUBMISSION.md`（好任务 / 好作品 / 好效果）与 `GITHUB_URL.txt` 在提交包根目录

## 题面四维度对应

| 题面维度 | 本 Skill 的对应 | 自查方式 |
|---|---|---|
| 文字、数字和符号准确 | 替换文本 = 案例给定值；`symbols` 映射；`target_text_correct` / `old_text_removed` | 看 `label_check.json` 与校验 |
| 语言版本符合要求 | `zh`/`en`/`bilingual` 严格按案例；`language_mode` | 看输出 SVG 与 `language` 字段 |
| 排版清楚易读 | 估宽换行、字号下限、多行居中、重叠/画布/行宽校验 | 打开 SVG/PNG 预览 |
| 不该改的图形和关系保持原样 | 只改目标 `<text>`；非文本签名与非目标文字签名比对 | `graphics_preserved` / `non_target_text_preserved` |

## 负例测试（必须全部被拦）

- [ ] 改图形属性 → `graphics_changed`
- [ ] 改非目标文字 → `non_target_text_changed`
- [ ] 目标文字错误 → `target_text_wrong`
- [ ] 旧文字残留 → `old_text_left`
- [ ] en 版本出现中文 → `language_wrong`
- [ ] 文字重叠 → `text_overlap`
- [ ] 字号过小 → `font_too_small`
- [ ] 行超过可用宽度 → `line_too_long`

## 异常输入

- [ ] 没有 SVG → `failed`
- [ ] 标签在图中找不到 → `unmatched` 并列入 `uncertainty`
- [ ] 缺少所需语言版本 → `unresolved`，不猜、不翻译
- [ ] 案例没有标签表 → 只做符号映射，`partial`
- [ ] 渲染失败 → SVG 仍产出，记录 `previews_unavailable`

## 已知限制

- 只处理 SVG 图稿的文字元素；位图不改像素
- 无 `bbox` 时不做避障式重排
- 双语固定「中文在上英文在下」
- 下标用 Unicode 字符而非 tspan 位移
- 4 个固定案例输入未能拉取（bohr/wenyon 未登录）
