# 提交说明

## 好任务

科研图在作图软件里预览正常，导出后却可能出问题：边缘文字被裁、特殊符号缺失、文件打不开；
物理尺寸、分辨率、颜色模式、字体、线宽、压缩方式或文件大小不符合要求，也会影响交付。
这些问题在投稿或印刷环节才暴露，返工成本高。

本题要求做一个可复用的 Skill：给定技术要求 JSON 与 `make_figure()` 作图脚本，
导出 TIFF/PDF/EPS，并**基于真实生成的文件**产出预检报告（每项 `required`/`measured`/`pass` + `all_pass`），
以及 `result.json`。

## 好作品

`figexport` Skill：

1. **解析要求**：文件名、格式、物理尺寸（in/cm/mm/pt/figsize）、dpi、颜色模式、压缩、
   字体与字体嵌入、透明度、线宽、文件大小等；常见字段别名都能识别；元数据键跳过；
   不认识的字段列为未验证并让 `all_pass=false`。
2. **导出**：调用 `make_figure()`；设置尺寸/字体/线宽（`linewidth` 与 `markeredgewidth` 都设）/
   透明度；按格式写 TIFF（位图→颜色模式转换→压缩→dpi 标签）、PDF（矢量、`pdf.fonttype`）、
   EPS（矢量、`ps.fonttype`）；保持物理尺寸（不用 `bbox_inches='tight'`）。
3. **真实回读**：TIFF 用 PIL 读 dpi/mode/compression/角像素 alpha；PDF 用 PyMuPDF 读页面尺寸、
   字体表与嵌入、绘图线宽、图像数、文字、渲染角像素 alpha（无 PyMuPDF 时标准库回退）；
   EPS 解析 BoundingBox、字体族、`%%EndProlog` 后内容区的线宽与颜色算子。
4. **预检**：逐字段比对生成 `checks`/`metrics`，`all_pass` 汇总；补充 `readable` 与 `content`
   （布局溢出；PDF 可回读文字并与模型文字比对）。
5. **诚实原则**：TIFF 无字体表、EPS 无可回读文字、矢量无 dpi 等都在 note/method 说明，
   不写成通过；无外部软件验证就不声称兼容。

### 适用条件

- 输入：`requirements.json` + 含 `make_figure()` 的 Python 作图脚本
- 目标：导出 TIFF/PDF/EPS 并产出真实预检报告

### 不适用

- 非 matplotlib 图稿
- 不负责新增科学数据分析或重新设计内容
- 不做位图「伪高清」：不靠改 dpi 标签或插值放大冒充原生分辨率

## 好效果

**没有虚构的对照数据。** 平台会分别运行「基础 Agent」与「加载 Skill 的 Agent」；本作品不替它生成基线。

可以独立复核的证据：

1. **回读与重测一致**：`preflight` 的 `measured` 全部来自导出后的重新读取；selftest 把预检里的 dpi
   改成 600 会被 `verify_consistency` 抓成「报告与重新测量不一致」；
2. **负例全部被拦**：`python3 tools/selftest.py` 的九类偏差（dpi 不符、文件截断、RGBA 当 RGB、
   压缩不符、超大小、未知要求、文字越界、PDF 缺文本、预检数字造谣）；
3. **可复算**：`python3 src/reproduce.py` 从零生成合成图与三份要求，导出 TIFF/PDF/EPS，
   三份 `preflight.json` 的 `all_pass` 均为 true（TIFF 12 项、PDF 13 项、EPS 10 项检查），
   PDF 渲染完整（标题、µ 标签、图例、图例刻度）。

**如实说明**：4 个固定案例输入（wenyon 数据集）因 bohr/wenyon 未登录未能拉取，
未在真实案例上验证；仅在自造合成图上验证了流程与校验器。这是局限，不是已验证的结论。

### 1.2.0 更新

- 要求配置支持扁平/嵌套/列表结构与带单位值；未知拼写按语义归类，空配置不再虚假 all_pass。
- CMYK 的 PDF/EPS：有 Ghostscript 则转换后实测，否则如实判未通过。
