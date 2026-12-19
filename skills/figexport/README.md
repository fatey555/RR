# figexport — 科研绘图·规范导出与文件检查 Skill

给一份技术要求（JSON）和一份 `make_figure()` 作图脚本，导出 TIFF/PDF/EPS，
然后**重新读取真实文件**生成 `preflight.json` 与 `result.json`。

本题（`challenge-aa714625`，科研绘图·规范导出与文件检查）的交付物就是这一个 Skill 及其资源。
入口是 `SKILL.md`，本文件是使用与方法说明。

## 1. 快速开始

```bash
# 约定的三参数调用（导出脚本在 Skill 根目录）
python3 export_artwork.py <requirements.json> <figure_script.py> /app/output
# 或让脚本自己在 /input 下找要求 JSON 与含 make_figure() 的脚本（输出默认 /app/output）
python3 export_artwork.py --input /input --output /app/output
python3 export_artwork.py
```

**输出必须写到 `/app/output`**（`<file_name>`、`preflight.json`、`result.json` 都在该目录）。
`export_artwork.py` 在 Skill 根目录与 `src/` 各有一个入口；退出码为 0（失败也写 `result.json` 记录）。

| 产出 | 内容 |
|---|---|
| `<file_name>` | 按要求导出的 TIFF/PDF/EPS |
| `preflight.json` | 每项要求 `required`/`measured`/`pass` + `all_pass`，含读取方法；并列给出 `checks` 列表与 `metrics` 映射、同名顶层字段 |
| `result.json` | `case_id` + 契约字段 `outputs` + `all_pass` + `preflight` + `uncertainty` |

## 2. 输入如何被读取（自适应）

- 文件名：`file_name`/`filename`/`file`/`name`；
- 格式：`format`/`file_format`/`type` → TIFF/PDF/EPS/PNG；
- 物理尺寸：`width_inches`/`height_inches`、`*_cm`、`*_mm`、`*_pt`、`size:{width,height,unit}`、`figsize`；
- 分辨率：`dpi`/`resolution`；颜色模式：`color_mode`/`colorspace`/`mode`；
- 压缩：`compression`/`compress`；字体：`font`/`font_family`、`embed_fonts`；
- 透明度：`transparent`/`transparency`/`alpha`；线宽：`line_width`/`linewidth`/`max_line_width`；
- 文件大小：`max_file_mb`/`max_file_kb`/`max_file_bytes`/`max_size`；
- 其他：`vector`、`min_dpi`、`background`；元数据键（`case_id`、`_note`、`output_contract`）不检查；
- 不认识的字段单列为未验证，`all_pass=false`。

## 3. 导出

| 格式 | 做法 |
|---|---|
| TIFF | 按 dpi 渲染 → 按颜色模式转换（RGB/CMYK/L/1/RGBA）→ 按要求压缩保存，写入一致的 dpi 标签 |
| PDF | 矢量；`pdf.fonttype=42` 嵌入字体 / 3 用 Type 3；`bbox_inches` 不变（保持物理尺寸） |
| EPS | 矢量；`ps.fonttype`；EPS 无 alpha 通道 |
| PNG | 同上尺寸/dpi/transparent |

线宽同时设 `linewidth` 与 `markeredgewidth`（刻度是 marker）。

## 4. 测量（真实读回）

| 格式 | 读取 |
|---|---|
| TIFF/PNG | PIL：像素、dpi、mode、compression、角像素 alpha |
| PDF | PyMuPDF：页面尺寸、字体表+`extract_font`、`get_drawings().width`、`get_images`、`get_text`、`get_pixmap(alpha=True)`；无 PyMuPDF 时标准库回退 |
| EPS | `%%BoundingBox`、`/FamilyName`、`%%EndProlog` 后内容区的 `setlinewidth`、颜色算子 |

## 5. 预检判定

- 每个要求字段一条 check（`name` 用原字段名），`metrics` 用规范名；
- `all_pass = 所有 check 的 pass 均为 true`；
- 补充 `readable` 与 `content`（文字/布局完整）；`content.missing_texts` 仅 PDF 可回读；
- 容差：尺寸 ±1.5%（≥0.02 in）、dpi ±1%（≥0.5）、线宽 ±0.01 pt；EPS 刻度标记按 PS 后端 `%.1f` 取整容差 0.06 pt 并写明；
- 读不到就写未验证/说明，不冒充通过。

## 6. 自测：正例通过 + 九类偏差被拦

```bash
python3 tools/selftest.py
```

```
tiff all_pass=True pdf all_pass=True eps all_pass=True
tamper(preflight dpi) -> 报告与重新测量不一致
tamper(dpi=150)       -> dpi 检查失败
tamper(truncated)     -> readable=False
tamper(RGBA/RGB)      -> color_mode 失败
tamper(compression)   -> compression 失败
tamper(limit)         -> file_size 失败
tamper(unknown)       -> 未验证字段，all_pass=False
tamper(overflow)      -> content 失败
tamper(missing text)  -> content 失败
SELFTEST PASSED
```

## 7. 开发中修掉的真问题

| 问题 | 原因与修法 |
|---|---|
| all_pass 被 `_note`/`case_id`/`output_contract` 拉成 false | 它们是元数据不是要求；归类跳过 |
| PDF `transparent=False` 判成 True | 网格线 alpha（ExtGState CA=0.4）被当成背景透明；改为渲染页面读角像素 alpha |
| 线宽 0.8 | 刻度线是 marker，用 `markeredgewidth`；一并设置 |
| EPS 仍 0.8 | PS 后端 `%.1f` 写出 marker 线宽（0.75→0.8），且字形程序里也有 `setlinewidth`；只统计 `%%EndProlog` 后内容区，marker 单列并注明 |
| 文字误报越界/缺失 | 轴外 tick 的 `get_visible()` 仍为 True；按 `tick.get_loc()` 是否在 `get_view_interval()` 内判断 |
| 载入字体 | `pick_font`：按字形覆盖选字体（预览用） |

## 8. 已知限制

- 只支持 matplotlib 的 `make_figure()`；不支持任意绘图库。
- PDF/EPS 的颜色模式按内容流里的 `DeviceRGB/DeviceCMYK/DeviceGray` 判断，不做色彩空间转换（CMYK 仅 TIFF 支持）。
- EPS 不含 alpha，要求透明时判不满足。
- 不生成 `preflight` 之外的视觉比对（无渲染像素级 diff）；`content` 对填充/裁剪只做布局与可回读文字检查。
- 没有外部软件（Ghostscript/Illustrator/Acrobat）验证，报告中不会声称「已验证某软件兼容」。
- 4 个固定案例输入因 bohr/wenyon 未登录未能拉取；仅用自造合成图验证了流程与校验器。

## 9. 评测与对照

没有虚构「基础 Agent vs 加载 Skill」的对照数据；提供可复核的 preflight 与 `verify_consistency`
（重新测量比较）+ 九类负例 + 可重算演示。对照条件由平台固定。

## 10. 版本与来源

| 项 | 值 |
|---|---|
| Skill 版本 | 1.2.0 |
| 依赖 | Python 3.10+、matplotlib、Pillow；PyMuPDF 可选（无则标准库回退） |
| 资源条目 | `environment/resources.yaml` |
| 测试素材 | `examples/make_demo_case.py` 生成的合成图与三份要求 |

GITHUB_URL：见提交包根目录 `GITHUB_URL.txt`。

## 维护记录（1.2.0）

- 要求文件解析增强：支持扁平 dict、嵌套对象（`requirements`/`spec`/`config`/`size` 等）、列表型条目（`[{key, required}]`），值与键可带单位（`300 dpi`、`5 MB`、`0.75 pt`）；对未见过拼写的键做启发式归类（如含 dpi/resolution/color/compress/font/embed/line width/size limit 的键）。
- 预检覆盖增强：未识别字段不再直接让整份报告只写 unrecognized，而是先尝试启发式归类；若一个可校验字段都识别不出，会显式写出 `requirements_parsed` 失败，避免"空要求也 all_pass"。
- PDF/EPS 的颜色模式：当要求 CMYK 且系统装有 Ghostscript 时，用 Ghostscript 转成 DeviceCMYK 后再对最终文件实测；没有 Ghostscript 时保留原文件，预检如实测得 RGB 并判未通过（不伪造 CMYK）。
- 根目录 `export_artwork.py` 入口、`--input/--output` 自动发现、`/app/output` 输出说明、`result.json` 兜底与模糊契约字段（1.1.0 起）。
