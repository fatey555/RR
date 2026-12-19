# figexport 验收清单

> 用于复核一次提交是否达到题面要求。每条都能通过运行或阅读验证。

## 核心不变量

**导出按规范执行；`preflight.json` 的每个 `measured` 都来自对导出文件的重新读取，由 `required`/`measured`/`pass` 组成并以 `all_pass` 汇总；文件读不了的属性写「未验证」，不冒充通过；不把改 dpi 标签或插值放大说成恢复原生分辨率。**

由 `src/measure.py`（独立回读）+ `src/preflight.py`（比对）+ `verify_consistency`（报告 vs 重测）保证。

## 交付物

- [ ] `SKILL.md` 合法 name/description frontmatter
- [ ] `README.md` 输入输出、方法、限制
- [ ] `environment/resources.yaml`
- [ ] `export_artwork.py` 在 Skill 根目录（与 `src/`）存在，符合调用约定 `export_artwork.py <要求.json> <作图脚本.py> <输出目录>`，并支持 `--input/--output` 自动发现；输出写到 `/app/output`
- [ ] `preflight.json` 含每项 `required`/`measured`/`pass` 与 `all_pass`（`checks` 列表 + `metrics` 映射 + 同名顶层字段）
- [ ] `result.json` 含 `case_id`、`outputs` 契约字段、`all_pass`、`uncertainty`
- [ ] `src/reproduce.py` 可复现
- [ ] `examples/make_demo_case.py` 现场生成合成图与三份要求
- [ ] `tools/selftest.py` 可独立运行且不污染包
- [ ] `SUBMISSION.md`（好任务/好作品/好效果）与 `GITHUB_URL.txt` 在提交包根目录

## 题面四维度对应

| 题面维度 | 本 Skill 的对应 | 自查方式 |
|---|---|---|
| 文件是否符合技术要求 | 格式/尺寸/dpi/颜色模式/压缩/线宽/文件大小逐项 check | `preflight.json` 每个 `pass` |
| 文件能否正常显示且图文完整 | `readable` + 布局溢出 + PDF 文字抽取比对 | `content` check 与渲染 |
| 矢量/字体/图像属性保留 | 字体嵌入表（PDF/EPS）、`images`（矢量性）、背景 alpha | `embed_fonts`/`vector`/`transparent` |
| 预检报告真实准确 | measured 全部来自回读；`verify_consistency` 重测复核 | `tools/selftest.py` 第 1 项 |

## 负例测试（必须全部被拦）

- [ ] 预检数字与文件不符 → `verify_consistency` 报不一致
- [ ] dpi 不符 → `dpi` 失败
- [ ] 文件损坏 → `readable: false`
- [ ] 颜色模式不符 → `color_mode` 失败
- [ ] 压缩方式不符 → `compression` 失败
- [ ] 超过大小限制 → `file_size` 失败
- [ ] 未知要求字段 → 未验证且 `all_pass: false`
- [ ] 文字越出页面 → `content` 失败
- [ ] PDF 缺预期文字 → `content` 失败

## 异常输入

- [ ] 脚本无 `make_figure()` → `failed`，记 traceback
- [ ] 写不出/读不回 → `readable: false`、`all_pass: false`
- [ ] EPS 要求透明、栅格要求嵌入字体 → 对应 check `false` + note
- [ ] 无 PyMuPDF → 标准库回退；不可判断字段写 null/说明

## 已知限制

- 只支持 matplotlib `make_figure()`
- CMYK 仅 TIFF 支持；PDF/EPS 颜色模式只按内容流判断
- EPS 无 alpha
- 无渲染像素级 diff；无外部软件兼容性验证
- 4 个固定案例输入未能拉取（bohr/wenyon 未登录）
- [ ] 支持嵌套/列表型要求配置与带单位值；未识别字段先启发式归类，无法归类才标 unverified
- [ ] 要求 CMYK 的 PDF/EPS：有 Ghostscript 则转换后实测，无则如实判未通过
