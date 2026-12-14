# plotkit 验收清单

> 用于人工或 Agent 复核一次提交是否达到题面要求。每条都能通过运行或阅读验证。

## 核心不变量

**图上每个视觉元素的数值都能从源数据重算出来；坐标轴覆盖数据；配色在色盲与灰度下可区分；字号≥7pt；导出规格与文件真实一致；图注含 n；图型与数据结构匹配。**

由 `src/verify.py` 机器检查。

## 交付物

- [ ] `SKILL.md` 有合法 name/description frontmatter
- [ ] `README.md` 写明输入输出、方法、限制与失败处理
- [ ] `environment/resources.yaml` 声明入口、依赖与运行时工具
- [ ] `src/run_case.py` 端到端可运行
- [ ] `src/reproduce.py` 可从零复现演示数字
- [ ] `examples/make_demo_case.py` 现场生成合成表与 SQLite
- [ ] `tools/selftest.py` 可独立运行且不在包内留文件
- [ ] `CHECKLIST.md` 与 `SUBMISSION.md`

## 五类处理（逐项核）

- [ ] 图表选择：按数据结构选图型，记下理由与被否决的备选（`chart_plan.json`）
- [ ] 编码方式：位置/颜色/分面映射写入 manifest；类别 >5 不分组配色
- [ ] 标注与图注：坐标轴标目、图例、须线定义、n、数据来源都在 `captions.md`
- [ ] 可读性：ΔE、灰度亮度差、字号下限、中文字体回退
- [ ] 发表级导出：300 dpi PNG（像素=宽×dpi）、PDF（内嵌字体）、SVG

## 负例测试（必须全部被拦）

- [ ] 箱体统计量与源数据不符 → `panel_values_mismatch`
- [ ] 坐标轴不含数据点 → `axis_does_not_cover_data`
- [ ] 配色过近或灰度不可分 → `palette_low_contrast`
- [ ] 字号低于下限 → `font_too_small`
- [ ] DPI < 300 或像素与宽×dpi 不符 → `export_spec_mismatch`
- [ ] 图注缺 n → `labels_missing`
- [ ] 图型与数据不符（如饼图） → `chart_type_invalid`
- [ ] 图件文件缺失/无法解析 → `figure_file_broken`

## 异常输入

- [ ] 没有数据表/数据库 → `status: "failed"`，退出码 2
- [ ] 缺失值 → 不填补，报告缺失列；按可用观测绘图
- [ ] 哨兵值 → 与主体相距 >10×IQR 时按缺失处理并记录
- [ ] 无中文字体 → 标签改英文并说明
- [ ] 渲染失败 → 记录 traceback，跳过该图

## 已知限制

- 只处理宽表；长表未自动透视
- 未做时间序列折线图（无日期识别）
- 单位需数据字典提供，缺失时图上不编造
- 未嵌入统计检验与显著性标记
- 分组类别 >5 时不分组配色

## 与题面评分维度的对应

| 题面维度 | 本 Skill 的对应材料 | 自查方式 |
|---|---|---|
| 实际效果（40） | 图件 + manifest + 图注 + 九项校验 | 跑 `src/reproduce.py`，看 `verification.checks` 全 true |
| 使用增益（25） | `tools/selftest.py` 八类负例 | 跑自测，确认篡改被拦 |
| 创新增益（15） | 图元素与数据一致性校验、配色/字号计算约束 | 读 `src/verify.py`、`src/charts.py` |
| 可靠体验（10） | 异常处理表 | 按「异常输入」逐条试 |
| 生态贡献（10） | SKILL/README/CHECKLIST/resources/合成样例 | 他人按 README 独立跑一次 |
