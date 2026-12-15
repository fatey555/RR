---
name: plotkit
description: "Turn a scientific table into publication-grade figures while keeping every visual element traceable to the data: choose the chart type from the data shape (boxplot by group, histogram, Spearman heatmap, scatter with least-squares line), draw it at 183 mm / 300 dpi as PNG plus vector PDF and SVG, write captions that carry n and mark definitions, and record in figure_manifest.json the statistics, encoding, axis ranges, palette contrast (CIELAB ΔE and grayscale luminance) and font sizes of each element so they can be re-computed from the source data. Reads CSV/TSV and SQLite. Use when a case supplies data and asks for figures, plots, captions or publication export. Trigger on: 可视化, 绘图, 图表, 箱线图, 散点图, 热图, 图注, 配色, 可读性, 发表级, 导出, plot, figure, chart, boxplot, scatter, heatmap, caption, palette, publication."
whenToUse: "The input is a data table (CSV/TSV or SQLite) and the task asks to visualize it, choose the right chart, produce captions or export figures for a report or journal."
---

# plotkit — 科研数据可视化，图上的每个元素都能回到数据

读入一张表（CSV/TSV 或 SQLite），按数据结构选图型、渲染成发表级图件（300 dpi PNG + 矢量 PDF/SVG），
写出能独立读懂的图注，并把**每个视觉元素**的数值写进 `figure_manifest.json`，
由校验器用源数据重算比对。

核心立场：**图看起来漂亮不算数——每个箱体、每根柱、每个色块、每条拟合线都要能从源数据重算出来。**

## 何时用

- 要一组可以直接进投稿/正式报告的图件与图注
- 要按数据结构选图型并说明为什么不用别的图型
- 要可复核的配色（色盲友好 + 灰度可辨）与导出规格

不适用：实验设计、统计方法创新、图像后期美化、交互式可视化网页。

## 调用方式

> 输出目录必须传 `/app/output`（评测从该目录取 result.json 与产物）；Skill 通常安装在 `/skills/weekly-skill`；根目录与 `src/` 各有一份 `run_case.py` 入口。

```bash
python3 run_case.py --input /input --output /app/output
```

| 产出 | 内容 |
|---|---|
| `figures/*.png` `*.pdf` `*.svg` | 300 dpi 位图 + 矢量格式，宽 183 mm（双栏） |
| `figure_manifest.json` | 每张图：文件、尺寸、dpi、面板、统计量、编码、坐标轴、配色对比度、字号、图注 |
| `captions.md` | 可独立读懂的图注（含 n、误差/须线定义、数据来源） |
| `chart_plan.json` | 推荐的图型、理由、被否决的备选与原因 |
| `verification.json` | 九项机器检查 |
| `provenance.json` | 输入、版本、字体、配色、缺失与重复统计 |
| `result.json` | 契约字段 + `status` + `uncertainty` |

**依赖 matplotlib + numpy + scipy + pillow**（`scientific-python` 提供）。

## 图表选择

| 数据结构 | 推荐 | 为什么不用别的 |
|---|---|---|
| 分组列（2–5 类）+ 数值列 | 箱线图按组 | 柱+误差线掩盖分布形状；饼图角度夸大差异 |
| 无分组列 + 数值列 | 直方图 | 连续变量不能用角度/面积编码 |
| 多个数值列 | Spearman 相关热图（RdBu_r，−1..1） | 散点矩阵变量 >4 不可读；Pearson 对偏态/离群敏感 |
| 两个连续变量 | 散点 + 最小二乘线（标注 ρ、p、n） | 折线图会暗示不存在的顺序；柱状图丢掉分辨率 |

分组类别 >5 时不用分组配色（颜色无法在灰度下可靠区分），改用不分组图型并记录原因。

## 可读性（做成可计算的约束）

| 约束 | 实现 |
|---|---|
| 色盲友好 + 灰度可辨 | 从 Okabe–Ito 选 5 色子集，最小 CIELAB ΔE=35.1、最小灰度亮度差 0.123 |
| 字号下限 | 全部 ≥7pt（刻度 7、标目 8、图名 10） |
| 中文字体 | 自动探测 Noto Sans SC / Microsoft YaHei / SimHei 等；找不到则标签改用英文避免方框 |
| 导出规格 | 300 dpi、PNG 像素 = 宽×dpi、PDF 内嵌 TrueType（pdf.fonttype=42）、同时输出 SVG |
| 坐标轴 | 箱线图纵轴按数据范围（非零基线，不用于比例比较）；直方图纵轴自 0 起 |

## 校验（九项，全部机检）

| 检查 | 违反时的错误 |
|---|---|
| 图元素与源数据一致 | `panel_values_mismatch` |
| 坐标轴覆盖数据 | `axis_does_not_cover_data` |
| 配色 ΔE 与灰度亮度差达标 | `palette_low_contrast` |
| 字号下限 | `font_too_small` |
| DPI 与 PNG 像素尺寸匹配 | `export_spec_mismatch` |
| 图标注目齐全 | `labels_missing` |
| 图型与数据结构匹配 | `chart_type_invalid` |
| 图件文件可读 | `figure_file_broken` |
| 图注含 n | `captions_present` |

## 异常处理

| 情况 | 行为 |
|---|---|
| 没有数据表/数据库 | `status: "failed"`，退出码 2 |
| 某列全缺失或非数值 | 不进入绘图，记录在 `uncertainty` |
| 缺失值 | 按可用观测绘图，不填补，报告缺失列 |
| 哨兵值（如 -999） | 与主体相距 >10×IQR 时按缺失处理并记录 |
| 无中文字体 | 标签/图注改英文，`uncertainty` 说明 |
| 渲染失败 | 记录 traceback，跳过该图，不产出半成品 |

## 自查清单

1. `verification.status == "pass"`，九项 checks 全 true。
2. 打开 `figures/*.png` 看中文是否正常、标签是否被裁切。
3. `figure_manifest.json` 里每个面板都有 stats、axis、x_label、y_label。
4. `captions.md` 每条含 n 与定义（箱体/须线/拟合线）。
5. 抽查一个箱体：manifest 的 q1/median/q3 与源数据重算一致。

## 示例

`examples/make_demo_case.py` 生成合成数据：`measurements.csv`（3 站点、2 数值、缺失与 `-999`、重复行）
与 `study.db`（SQLite，3 物种 × 4 特征）。`tools/selftest.py` 一条命令验证正例通过 + 八类错误图件被拦。
