---
name: figexport
description: "Export a matplotlib figure to a technical specification and preflight the actual file. Reads the case's requirement JSON (file_name, format TIFF/PDF/EPS, physical size, dpi, colour mode, compression, font embedding, transparency, line width, file-size limit), imports the case's make_figure(), applies size/font/line-width/transparency, writes the requested format, then re-opens the written file and measures it (TIFF via PIL; PDF via PyMuPDF with a standard-library fallback; EPS via PostScript text), and writes preflight.json with required/measured/pass per requirement field plus all_pass, and result.json. Reports what a format cannot expose as unverified instead of passing it. Run as: python3 src/export_artwork.py <requirements.json> <figure_script.py> <output_dir>. Use when a figure script plus a requirements file must be exported to TIFF/PDF/EPS and a real-file preflight report is required. Trigger on: 导出, 规范导出, 预检, preflight, TIFF, PDF, EPS, dpi, 物理尺寸, 颜色模式, 压缩, 嵌入字体, 透明度, 线宽, export, print-ready, file check."
whenToUse: "A case gives a Python script with make_figure() plus a requirements JSON (format/size/dpi/colour/compression/font/transparency/line width/size limit) and wants the exported file and a truthful preflight report."
---

# figexport — 规范导出与文件检查

给一份技术要求和一份 `make_figure()` 作图脚本，导出 TIFF/PDF/EPS 文件，并**重新读取真实文件**
生成 `preflight.json`（每项要求的 `required`/`measured`/`pass` + `all_pass`）与 `result.json`。

核心立场：**预检必须来自对真实文件的实测**。只有导出之后再读回来，才写 `measured`；
读不到的属性（栅格里的字体、EPS 里的文字）写成未验证，绝不写成通过。

## 调用方式（务必把输出写到 /app/output）

本题的运行时调用约定是 **`export_artwork.py <要求.json> <作图脚本.py> <输出目录>`**。
脚本在 Skill 根目录与 `src/` 各有一份入口，两种写法等价（任选其一）：

```bash
# 1) 推荐：在 Skill 根目录按约定调用（Skill 通常安装在 /skills/weekly-skill）
python3 export_artwork.py /input/<要求>.json /input/<作图>.py /app/output

# 2) 也可：带参数或完全不传参，脚本会自动在 /input 下找要求 JSON 与含 make_figure 的脚本
python3 export_artwork.py --input /input --output /app/output
python3 export_artwork.py
```

**输出目录必须传 `/app/output`**（不要用 `out/` 或 `/app/work` 之类别的目录），
否则评测在 `/app/output` 找不到导出文件与 `preflight.json`。三个产出都在该目录：

| 产出 | 内容 |
|---|---|
| `/app/output/<file_name>` | 按要求导出的 TIFF / PDF / EPS 文件 |
| `/app/output/preflight.json` | 每项要求：`required`、`measured`、`pass`（`checks` 列表 + `metrics` 映射 + 同名顶层字段）；`all_pass`；读取方法 `method` |
| `/app/output/result.json` | `case_id` + 契约字段 `outputs` + `status` + `preflight` + `uncertainty` |

脚本退出码为 0（失败也会写 `result.json` 并在 `status`/`uncertainty` 说明），
不要在失败时静默放弃写 `/app/output/result.json`。

## 要求如何被读取（自适应）
**要求文件结构自适应**：扁平 dict、嵌套对象（`requirements`/`spec`/`config`/`size`/`font` 等）与列表型条目（`[{"key": "...", "required": ...}]`）都可读；值可写成带单位的字符串（`300 dpi`、`5 MB`、`0.75 pt`）；拼写不常见的键按 dpi/resolution、color/colour、compress、font/embed、line width、size limit 等语义自动归类，仍无法判断的字段在 preflight 中标为未验证（all_pass 为 false）。

**CMYK 的 PDF/EPS**：matplotlib 原生只能写 RGB；若要求 CMYK 且环境有 Ghostscript，脚本先用 Ghostscript 做 DeviceCMYK 转换，再对最终文件实测；没有 Ghostscript 时保留原文件，实测为 RGB 并在 preflight 判为未通过——绝不把 RGB 写成 CMYK 通过。


- 文件名：`file_name`/`filename`/`file`/`name`（没有扩展名时按格式补）；
- 格式：`format`/`file_format`/`type`（TIFF/PDF/EPS/PNG）；
- 物理尺寸：`width_inches`/`height_inches`、`width_cm`/`height_cm`、`width_mm`/`height_mm`、
  `width_pt`/`height_pt`、`size:{width,height,unit}`、`figsize:[w,h]`（默认英寸，单位可换算）；
- 分辨率：`dpi`/`resolution`/`dpi_x`/`resolution_dpi`；
- 颜色模式：`color_mode`/`colorspace`/`mode`（RGB/RGBA/CMYK/L/1）；
- 压缩：`compression`/`compress`（LZW/ZIP/JPEG/none/packbits）；
- 字体：`font`/`font_family`/`fonts`；`embed_fonts`/`font_embedding`；
- 透明度：`transparent`/`transparency`/`alpha`；
- 线宽：`line_width`/`linewidth`/`max_line_width`；
- 文件大小：`max_file_mb`/`max_file_size_mb`/`max_file_kb`/`max_file_bytes`/`max_size`；
- 其他：`vector`（保留矢量）、`min_dpi`、`background`；
- 元数据键（`case_id`、`_note`、`output_contract` 等）不参与检查；
- **不认识的要求字段**会单独列为未验证并让 `all_pass=false`（不假装通过）。

## 导出做法

| 格式 | 做法 |
|---|---|
| TIFF | 以要求 dpi 渲染成位图 → 按颜色模式转换（RGB/CMYK/L/1/RGBA）→ 用要求压缩保存，写入与像素一致的 dpi 标签 |
| PDF | 矢量；`pdf.fonttype=42` 嵌入真字体，=3 用 Type 3；物理尺寸 = `figsize`，**不用 `bbox_inches='tight'`**（会改尺寸） |
| EPS | 矢量 PostScript；`ps.fonttype` 同上；EPS 没有 alpha 通道（要求透明时如实报不满足） |
| PNG | 同上尺寸/dpi/transparent |

- 物理尺寸用 `set_size_inches` + `savefig.bbox=None`；字体对全部 Text artist 设置；
- 线宽同时设 `set_linewidth` 与 `set_markeredgewidth`（刻度是 marker，后者才生效）；
- 前景/背景透明用 `savefig(transparent=...)`；
- 导出前做布局检查：任何**真正会被绘制的**文字越出页面即报警（轴外 tick 不算）。

## 测量（真实读回）

| 格式 | 读取 |
|---|---|
| TIFF/PNG | PIL：像素、`info['dpi']`、mode、`info['compression']`、角像素 alpha |
| PDF | PyMuPDF：页面尺寸（/72）、字体表 + `extract_font` 判嵌入、`get_drawings().width` 线宽、`get_images`、`get_text`、`get_pixmap(alpha=True)` 角像素；无 PyMuPDF 时用标准库回退（MediaBox、FontFile、zlib 解流找 `w` 算子） |
| EPS | 文本：`%%BoundingBox`、`/FamilyName`、`%%EndProlog` 之后内容区的 `setlinewidth`、`setrgbcolor`/`setcmykcolor`/`setgray`、`colorimage` |

## 预检判定

- 每个要求字段 → 一条 check，`name` 用**要求文件里的原字段名**（`metrics` 用规范名）；
- `all_pass = 所有 check 的 pass 都为 true`；
- 说明性检查 `readable`（能否打开/读取）与 `content`（文字/布局是否完整），
  `content` 的 `measured.missing_texts` 仅在 PDF 能回读文字时给出，其他格式写 `null` 并在 `note` 说明；
- 容差：尺寸 ±1.5%（且不松于 0.02 in）、dpi ±1%（且不松于 0.5）、线宽 ±0.01 pt；
  EPS 的刻度标记由 PS 后端以 `%.1f` 写出（0.75→0.8），相差 ≤0.06 pt 时在 note 说明后通过，
  `marker_widths` 与 `file_widths` 都列在 measured 里；
- 无法回读的属性（TIFF 的字体表、EPS 的文字、矢量格式的 dpi）写进 `note`，不冒充已验证。

## 异常处理

| 情况 | 行为 |
|---|---|
| 作图脚本没有 `make_figure()` | `status: failed`，`preflight.error` 记 traceback，`all_pass: false` |
| 文件写不出/读不回 | `readable: false`，`all_pass: false`，`uncertainty` 说明 |
| 设置无法满足（EPS 透明、栅格嵌入字体） | 对应 check `pass: false` + `note`，不假造 |
| 要求字段不认识 | 该字段 check `pass: false`，`all_pass: false` |
| 文字越出页面 | `content.pass: false` + `layout.outside_texts` |
| 缺 PyMuPDF | 标准库回退；回退无法判断的字段写 null/说明 |

## 自查清单

1. `preflight.json` 的每个 `measured` 都能在文件里重测出来（`verify_consistency` 复核，selftest 验证）；
2. `all_pass` 为 true 时没有任何 `pass: false`，未知要求字段为空；
3. `readable` 为 true；`content` 的 note 说明哪些格式无法回读文字；
4. 重新打开导出文件确认能渲染、文字不被裁。

## 示例

`examples/make_demo_case.py` 生成 `figure.py`（matplotlib，含 µ、°C、标题、图例）+ 三份要求
（TIFF：6.5×4in/300dpi/RGB/LZW/≤8MB；PDF：嵌入字体/矢量；EPS：嵌入字体/矢量）。
`python3 src/reproduce.py` 全部重跑；`tools/selftest.py` 验证九类偏差被拦。
