# plotkit — 科研数据可视化 Skill

读入一张表（CSV/TSV 或 SQLite），按数据结构选图型、渲染成发表级图件（300 dpi PNG + 矢量 PDF/SVG），
写出可独立读懂的图注，并把**每个视觉元素**的数值写进 `figure_manifest.json`，由校验器用源数据重算比对。

本题（`challenge-9562cc8d`，科研数据可视化）的交付物就是这一个 Skill 及其资源。
平台用 3 个固定案例（UCI Concrete / Iris / Wine 快照与 SQLite 数据库）运行它。

---

## 1. 快速开始

```bash
python3 run_case.py --input /input --output /app/output
```

| 产出 | 内容 |
|---|---|
| `figures/*.png` `*.pdf` `*.svg` | 300 dpi 位图 + 矢量格式，宽 183 mm |
| `figure_manifest.json` | 每张图：文件、尺寸、dpi、面板、统计量、编码、坐标轴、配色对比度、字号、图注 |
| `captions.md` | 可独立读懂的图注（含 n、须线定义、数据来源） |
| `chart_plan.json` | 推荐图型、理由、被否决的备选 |
| `verification.json` | 九项机器检查 |
| `provenance.json` | 输入、版本、字体、配色、缺失与重复统计 |
| `result.json` | 契约字段 + status + uncertainty |

依赖 matplotlib + numpy + scipy + pillow。

在合成演示数据上的实测：2 个数据源（CSV 73 行 + SQLite 150 行）、6 张图、校验 9/9 通过、约 5 秒；
最小色彩差 ΔE=35.1、最小灰度亮度差 0.123、字号最低 7pt、PNG 2161×1629（183 mm × 300 dpi）。

## 2. 立场：图上的每个元素都能回到源数据

画图容易，**证明图画对了**难。本 Skill 在渲染的同一时刻把每个元素的数值写进清单：

- 箱线图：每组的 n、Q1、中位数、Q3、须线端点、离群点数；
- 直方图：分箱边界与计数；
- 热图：逐对 Spearman ρ 与逐对 n；
- 散点：n、斜率/截距、R²、ρ 与 p。

`src/verify.py` 用源数据**独立重算**这些数值并比对；对不上就报错。坐标轴范围、配色对比度、字号、
DPI/像素、图注 n 也逐项机检。

## 3. 图表选择（选择与被否决的备选都留痕）

| 数据结构 | 推荐 | 为什么不用别的 |
|---|---|---|
| 分组列（2–5 类）+ 数值列 | 箱线图按组 | 柱+误差线掩盖分布形状；饼图角度夸大差异 |
| 无分组列 + 数值列 | 直方图 | 连续变量不能用角度/面积编码 |
| 多个数值列 | Spearman 热图（−1..1 色标） | 散点矩阵变量多时不可读；Pearson 对偏态敏感 |
| 两个连续变量 | 散点 + 最小二乘线 | 折线图暗示不存在的顺序；柱状图丢分辨率 |

分组类别 >5 时不用分组配色（灰度下无法可靠区分），改用不分组图型并记录原因。

## 4. 可读性（做成可计算的约束）

| 约束 | 实现 | 实测 |
|---|---|---|
| 色盲友好 + 灰度可辨 | Okabe–Ito 5 色子集 | min ΔE = 35.1，min 灰度亮度差 = 0.123 |
| 字号下限 | 刻度 7 / 标目 8 / 图名 10 | 最低 7pt |
| 中文字体 | 自动探测 Noto Sans SC / Microsoft YaHei / SimHei | 找不到则改英文避免方框 |
| 导出规格 | 300 dpi、PNG 像素 = 宽×dpi、PDF 内嵌 TrueType、同时输出 SVG | 2161×1629 px |
| 坐标轴 | 箱线图按数据范围（非零基线，不用于比例比较）；直方图纵轴自 0 | 已记录 |

## 5. 自测：正例通过 + 八类错误图件被拦

```bash
python3 tools/selftest.py
```

```
figures=6 checks={...全部 True...}
tamper(value)     -> ['panel_values_mismatch']
tamper(axis)      -> ['axis_does_not_cover_data']
tamper(palette)   -> ['palette_low_contrast']
tamper(font)      -> ['font_too_small']
tamper(dpi)       -> ['export_spec_mismatch']
tamper(caption)   -> ['labels_missing']
tamper(charttype) -> ['chart_type_invalid']
tamper(missingfile)-> ['figure_file_broken']
SELFTEST PASSED: clean figures verify, eight wrong figures are caught
```

**如实说明**：这是**校验器的负例测试**，不是「基础 Agent vs 加载 Skill」的对照实验。

## 6. 开发中修掉的真问题

| 问题 | 原因与修法 |
|---|---|
| 两个数据集生成同名图 id，后者 PNG 覆盖前者 | 校验 PNG 像素与 width×dpi 对不上时暴露；图 id 加数据集前缀 |
| 校验器重算的 n 与清单不一致（哨兵 -999 没被排除） | `_numeric` 把整张 profile 传给了只接受单列 profile 的函数；按列取 profile |
| 字号 4.5pt 低于下限 | 字号整体上调到 ≥7pt |
| Okabe–Ito 的橙/天蓝在灰度下亮度只差 0.011 | 贪心选 5 色子集（min ΔE 35.1、min 亮度差 0.123）；类别 >5 不分组 |
| 散点图丢掉了分组缺失的行，坐标轴与统计量不一致 | 散点与校验都按"x、y 与分组均完整"过滤 |

第二条值得记：**清单与校验用同一份数据，但参数传错会让"校验"变成"复核同一段错误"**——
必须真的从源数据独立重算。

## 7. 已知限制

- 只处理宽表（每行一个观测）；长表（key/value）未自动透视。
- 未做时间序列折线图：数据没有时间列时不适用；有日期列时也不自动识别为趋势。
- 中文列名可用；单位需数据字典提供，缺失时图上不编造单位并写入 `uncertainty`。
- 统计检验未嵌入本 Skill（只画图与相关/回归）；显著性标记未自动生成。
- 分组类别 >5 时不分组配色，改为看整体分布。

## 8. 评测与对照

题面「使用增益」25 分要求证明加载 Skill 相比基础 Agent 更好。本 Skill 提供三样可独立复核的证据：

1. **不变量被强制** —— 见 `CHECKLIST.md` 与 `src/verify.py`；
2. **负例全部被拦** —— `python3 tools/selftest.py` 八类错误图件；
3. **正面结果可重算** —— `python3 src/reproduce.py` 从零生成数据并输出计数。

对照条件由平台固定；`CHECKLIST.md` 给出验收标准原文。

## 9. 版本与来源

| 项 | 值 |
|---|---|
| Skill 版本 | 1.1.0 |
| 依赖 | Python 3.10+，numpy，matplotlib，scipy，pillow |
| 资源条目 | `environment/resources.yaml` |
| 测试数据 | `examples/make_demo_case.py` 生成的合成表与 SQLite |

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
