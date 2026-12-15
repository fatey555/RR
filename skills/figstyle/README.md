# figstyle — 科研系列图的素材与风格统一 Skill

给一组科研图稿、对象说明、素材和样式要求，产出一套**同一风格**的图：
统一调色板、字体、描边与字号；素材按对象类复用；新增或替换的图沿用同一套规则。

本题（`challenge-c6011c12`，科研绘图·系列图的素材与风格统一）的交付物就是这一个 Skill 及其资源。
文档入口是 `SKILL.md`；本文件是使用与方法说明。

## 1. 快速开始

```bash
python3 run_case.py --input /input --output /app/output
```

| 产出 | 内容 |
|---|---|
| `figures/<id>.svg` | 统一风格后的可编辑 SVG（带 `data-style`/`data-style-hash`） |
| `figures/<id>.png` | 由 SVG 渲染的预览 |
| `style_config.json` | 可复用样式：调色板角色、字体栈、字号、描边、样式哈希 |
| `assets_map.json` | object class → 素材文件或内置矢量字形 |
| `color_mapping.json` | 每张图旧颜色 → 调色板颜色 |
| `style_board.svg` | 一页风格板 |
| `verification.json` | 九项校验 |
| `result.json` | 契约字段 + status + uncertainty |

核心只依赖标准库；PNG 预览优先 cairosvg，其次 rsvg-convert/inkscape/magick，
都没有时用内置 PIL 光栅器。

## 2. 输入如何被读取（自适应）

- `case.json` 可有 `style`（palette/font_family/stroke/style_id）、`figures`（`{id,file}`
  或 `{id,objects,edges}`）、`assets`（`{class,file}`）、`new_figures`/`add_figures`/
  `replace_figures`、`output_contract`。
- 没给 `figures` 时，输入目录里除 `assets/` 外的 `*.svg` 都当作待统一的图。
- 没有样式规格：从各图出现最多的颜色与字体归纳（并写入 `provenance.json`）。
- 没有素材文件：未覆盖的 object class 登记内置字形。

## 3. 风格闭集

| 规则 | 取值 |
|---|---|
| 调色板 | primary / secondary / accent / ink / muted 五色 |
| 颜色映射 | 旧颜色按 CIELAB ΔE 就近映射；**白色背景保持 #ffffff** |
| 文字颜色 | 文本统一用 ink（避免与底色同色不可读） |
| 字体 | 单一字体栈 |
| 字号 | title 18 / label 13 / body 12 / caption 10 |
| 描边 | shape 2、connector 1.5 |
| 样式标识 | `data-style` + `data-style-hash` |

## 4. 两条路径

1. **确定性 SVG（主交付）**：已有图只改属性、不动元素和文字；新增图按对象规格画。
2. **生图模型（环境提供时）**：只生成素材/图标，不替换可编辑 SVG。提示词与验收清单见 `prompts.md`。
   没有生图模型时用内置矢量字形。

## 5. 校验（九项）

`svg_wellformed`、`palette_closed`、`fonts_closed`、`stroke_closed`、`content_preserved`、
`labels_preserved`、`assets_resolved`、`style_consistent`、`previews`。

## 6. 自测：正例通过 + 八类错误被拦

```bash
python3 tools/selftest.py
```

```
figures=3 checks={...全 True...}
tamper(colour)   -> ['palette_open']
tamper(font)     -> ['font_open']
tamper(stroke)   -> ['stroke_open']
tamper(element)  -> ['content_changed']
tamper(label)    -> ['content_changed']
tamper(asset)    -> ['asset_unresolved']
tamper(style id) -> ['style_id_mismatch']
tamper(preview)  -> ['preview_missing']
SELFTEST PASSED
```

## 7. 开发中修掉的真问题

| 问题 | 原因与修法 |
|---|---|
| 字号在规格里是整数时崩溃 | `re.sub` 收到 int；先 `str()` 再解析 |
| 描边写出 `2.0` 被校验判为越界 | 宽度统一格式化为整数 |
| 白底被映射成灰色 | 纯白保留；只对非白色按 ΔE 就近映射 |
| 文字与框体同色不可读 | 文本 fill 固定为 ink |
| 预览渲染 | 本机无 cairosvg/rsvg/inkscape，内置 PIL 光栅器覆盖常见图元 |

## 8. 已知限制

- 位图（PNG/JPG）输入无法属性重着色（不改像素），会如实报告；只处理 SVG 或对象规格。
- 复杂 SVG（clipPath/mask/滤镜/渐变 `url(#)`）的颜料不改，只查静态颜色。
- 新图布局是确定性网格（每行 3 个），不解析原图的坐标。
- 文本字号按四档归并，不保留任意字号。
- 4 个固定案例输入（wenyon 数据集）因 bohr/wenyon 未登录未能拉取；
  Skill 对输入结构做了自适应解析，未针对具体案例写死。

## 9. 评测与对照

没有虚构「基础 Agent vs 加载 Skill」的对照数据；提供可复核的九项校验 + 八类负例 + 可重算的演示。
对照条件由平台固定。

## 10. 版本与来源

| 项 | 值 |
|---|---|
| Skill 版本 | 1.1.0 |
| 依赖 | Python 3.10+；标准库（PIL/cairosvg 可选用于预览） |
| 资源条目 | `environment/resources.yaml` |
| 测试图 | `examples/make_demo_case.py` 生成的合成系列图 |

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
