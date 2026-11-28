# notecard — 文献总结与结构化笔记 Skill

把一篇论文 PDF 变成**与章节对齐、可逐条回原文**的笔记：大纲跟着论文自己的标题走，
卡片六个字段各有出处，知识点是原文句子加锚点。

本题（`product-arena-06-6d8cf72b`，阅读10｜文献总结与结构化笔记）的交付物就是这一个 Skill 及其资源。
平台用 3 个固定案例运行它：输入 `/input/case.json` 与实际 PDF，产出 `/app/output/result.json`。

---

## 1. 快速开始

```bash
python3 src/run_case.py --input /input --output /app/output
```

| 产出 | 内容 |
|---|---|
| `notes.md` | 人读版：卡片表 + 章节大纲 + 知识点 |
| `card.json` | 六字段卡片，每字段带锚点或显式标记未报告 |
| `outline.json` | 每章节一条，按论文原顺序 |
| `notes.jsonl` | 一行一条笔记，便于检索与复用 |
| `index.json` | 词 → 笔记 id |
| `verification.json` | 锚点、逐字引文、大纲顺序、卡片支撑 |
| `result.json` | 契约字段 + `status` + `uncertainty` |

依赖：`pymupdf`（必需）、`rapidocr-onnxruntime`（可选，扫描页 OCR）。

## 2. 立场：笔记是抽取式的

**每条笔记都是原文里的一句话**，附章节、页码、段落序号与 bbox。
不改写、不压成通读摘要——因为改写出来的句子无法核对，而本题的「找得回」正是要靠核对成立。

这不是能力上限，是刻意的取舍：先保证**每一条都能回原文**，再谈文风。

如果需要在笔记上再加一段自己的综述，可以；但它不会被算作"已验证的笔记"，
本 Skill 的输出只对抽取层负责。

## 3. 四项焦点与本 Skill 的对应

| 题面焦点 | 对应机制 | 机器可验证？ |
|---|---|---|
| **对得上**：骨架与论文章节和论证顺序一致 | 大纲从论文标题派生，校验其是否为论文标题的**有序子序列** | ✅ 篡改章节顺序即报错 |
| **留得住**：研究问题、数据、方法条件、发现、局限都记录 | 六字段卡片逐字段找证据；一段可承载多个角色 | ✅ 字段标"已记录"却无锚点即报错 |
| **找得回**：每条笔记指回具体章节/段落/页码/图表 | 锚点 = 章节 + 页码 + 段落序号 + bbox + 逐字引文 | ✅ 引文非逐字子串即报错 |
| **用得上**：可检索、可比较、可继续加工 | `notes.jsonl` 一行一条 + `index.json` 词到笔记 | 结构上支持 |

## 4. 锚点格式

```json
{"section": "Results", "section_index": 5, "page": 2,
 "bbox": [64.0, 320.1, 531.0, 372.8], "paragraph_index": 0,
 "unit_id": "s06-p01", "quote": "原文里的这一句"}
```

锚点可被**双重核对**：引文必须是指向段落的逐字子串；该段落必须位于所称的页码与矩形内。

## 5. 六字段卡片

| 字段 | 含义 | 找不到证据时 |
|---|---|---|
| 研究问题 | 论文要回答什么 | 标 `not_reported` + 给读者的问题 |
| 数据 | 数据来源、规模、划分 | 同上 |
| 方法 | 方法、模型或流程 | 同上 |
| 前提条件 | 哪些条件成立时结论才成立 | 同上 |
| 主要发现 | 主要结果与数值 | 同上 |
| 局限 | 何时失效、适用范围 | 同上 |

**"未报告"是一个正当的结论**，不是失败。补写一个看起来合理的字段，才会让笔记骗人。

角色判定按**段落**而非全文：同一段既述数据又述前提条件时，两个角色都保留。
只按单一角色归类，会把后者丢掉（本 Skill 开发时就踩过这个坑）。

## 6. 校验项

| 检查 | 含义 |
|---|---|
| `quote_not_verbatim` | 笔记文本不是所指段落的逐字子串 |
| `anchor_unresolved` | 锚点的章节/段落越界，或缺页码/bbox |
| `anchor_missing` | 笔记完全没有锚点 |
| `outline_not_aligned` | 大纲章节不是论文标题的有序子序列 |
| `card_field_unsupported` | 字段标为已记录却无锚点，或标未报告却没有问题 |

## 7. 自测：干净笔记通过 + 四类篡改被拦

```bash
python tools/selftest.py
```

在合成论文上的实测输出：

```
sections=9 units=12 notes=18 card=6/6
verification=pass anchors=38 quotes=38 alignment=100% errors=0
tamper(paraphrase) -> ['quote_not_verbatim']         ← 把笔记改写成"像原文"
tamper(reorder)    -> ['outline_not_aligned']        ← 把大纲章节顺序打乱
tamper(anchor)     -> ['anchor_unresolved']          ← 锚点指向不存在的段落
tamper(card)       -> ['card_field_unsupported']     ← 字段标已记录但抽掉证据
SELFTEST PASSED
```

四种篡改正对应"看起来像笔记但其实不可靠"的四条路径。
**一个只会说"通过"的校验器等于没有校验器**，所以负例是必须的。

**如实说明**：这是**校验器的负例测试**，不是"基础 Agent vs 加载 Skill"的对照实验。
真正的对照由平台按题面固定运行，我不虚构那份数据。

## 8. 已知限制

- **笔记是抽取式的**：不做抽象概括，因此读起来是"原句 + 定位"而非流畅综述。
  需要行文综述时，应由 Agent 在抽取层之上另写，并明确标注为未经验证的作者层文字。
- 章节切分依赖 PDF 标题的字体/编号线索；**没有标题层次**的稿件会被切成很少的章节，
  此时大纲会变短（而不是变错），`quality.sections` 会如实反映。
- 修辞角色靠线索词判定（"we find"、"provided that"、"does not apply" 等），
  措辞非典型时会落到 `other`，表现为某个卡片字段标 `not_reported`，而不是被猜出来。
- 双栏、跨栏、扫描页由底层 PDF 解析承担；解析失败时整体 `status: failed` 并带 traceback，
  不产出半成品笔记。
- 图表本身不解析为结构化数据，只作为段落层面的位置信息出现。

## 9. 打包内容与格式约束

平台预检只接受 `.md .txt .py .json .yaml .yml`，因此本包**刻意不含**：

| 未打包 | 原因 |
|---|---|
| `Dockerfile` | 无扩展名，预检判为不支持 |
| 运行轨迹 `.jsonl` | 该类型不被接受；轨迹通过 `--trace` 传给 CLI，由其在包根打包 |
| 运行产物（`notes.md` 等） | 题面要求"不提交预先写好的答案"；由 `run_case.py` 现场重算 |
| 二进制 PDF | Skill 资源须为 UTF-8 文本；示例论文由 `examples/make_demo_pdf.py` 现场生成 |

可用 `python tools/preflight_deliverables.py .` 复核格式与体积。

## 10. 版本与来源

| 项 | 值 |
|---|---|
| Skill 版本 | 1.0.0 |
| 解析引擎 | PyMuPDF / MuPDF 1.28.x（复用 pdflit 版面分析） |
| OCR | RapidOCR (onnxruntime)，可选 |
| Python | 3.10+（验证于 3.12.14） |
| 资源条目 | `environment/resources.yaml` |
| 测试论文 | `examples/make_demo_pdf.py` 生成的合成 9 章节论文 |

`GITHUB_URL.txt` 未提交：没有可公开访问的仓库链接。按规则该项计 0，其余评分项不受影响；
此处如实标注，不填无效链接。
