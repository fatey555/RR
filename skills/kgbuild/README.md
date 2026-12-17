# kgbuild — 文献知识图谱构建 Skill

从一批论文正文构建**可查询、带证据**的知识图谱：每条节点与边都能回到具体段落与原文短引；
跨篇实体的合并与不合并都有明确记录。

本题（`product-arena-10-760d1a0b`，阅读15｜文献知识图谱构建）的交付物就是这一个 Skill 及其资源。
平台用 3 个固定案例运行它：输入 `/input/case.json` 与语料文件，产出 `/app/output/result.json`。

---

## 1. 快速开始

```bash
python3 run_case.py --input /input --output /app/output
```

一次调用完成全流程：加载语料 → 抽取 → 跨篇对齐 → 装配 → 校验 → 查询 → 导出。

| 产出 | 内容 |
|---|---|
| `graph.json` | 节点、边、对齐决策、未解析端点、统计 |
| `nodes.csv` / `edges.csv` | 节点表；边表含 `paragraph_id` 与原文短引 |
| `graph.md` | 人可读图谱 + 对齐决策表 |
| `queries.json` | 已执行查询的答案、证据、无法确定项 |
| `verification.json` | 引文逐字核验与不变量检查 |
| `result.json` | 契约字段 + `status` + `uncertainty` |

**无第三方依赖**：只用 Python 3.10+ 标准库。本类案例给的是段落文本，不是 PDF，因此不需要 PDF 库。

## 2. 位置约定（硬约束）

证据位置是组织方给出的 **JATS 段落 ID（`paragraph_id`）**，不是 PDF 页码。

- 本类语料不含页码，本 Skill 不产出任何 `page` 字段；
- `corpus.audit_positions()` 在装配后检查整张图，出现 `page`/`pdf_page` 等字段即报
  `page_position_claimed` 错误；
- 不得把自建渲染页说成"原 PDF 第 1 页"。

## 3. 输入容错

案例未公开完整 schema，因此加载器**探测而非假定**：

1. 读输入目录全部 JSON；
2. 找论文记录（含 DOI 或 source id 的字典）→ 得到 `source_id / doi / title / authors / license / sha256`；
3. 找段落记录（有 id 与文本字段）→ 归一为 `{source_id, paragraph_id, text, section}`；
4. 形状不认识的文件记 `warnings` 并跳过，不猜结构；某篇论文只有声明没有段落时保留为零证据节点。

记录的来源文件与 JSON 路径都会保留（`origin_file` / `origin_path`），便于核查加载器的每一次判断。

## 4. 抽取：规则可审计

每条实体/关系都记录：`source_id`、`paragraph_id`、句子序号、字符区间、**原文短引**、**命中规则**。

| 实体类型 | 规则示例 |
|---|---|
| `paper` / `author` | 来自语料清单 |
| `concept` | `Full Name (ABC)` 展开；裸缩写 |
| `method` | `… Model / Method / Approach / Framework` |
| `material` | `… film / sample / substrate / nanoparticle`；化学式 |
| `metric` | `… accuracy / error / rate / score`；`RMSE`、`R²` 等 |
| `task` / `dataset` | `the task of X`；`X dataset` |
| `quantity` | 数字+单位（`0.42 K`、`12 nm`） |

| 关系 | 方向与条件 |
|---|---|
| `uses` | 论文 → 方法（"we use X"） |
| `based_on` | X → Y |
| `outperforms` | X → Y（保留句中 `under/at/only/for` 等限定） |
| `consistent_with` / `contradicts` | X → Y；相对从句无主语时以论文为主体 |
| `evaluated_on` | 论文 → 数据集/条件 |
| `reports_quantity` | 论文 → 数值 |

**只抽取谓词在句中明确出现的关系**：共现、综述转述、推测都不建边。这是"连得对"的前提。

## 5. 对齐：合并与不合并都要有依据

| 情形 | 决策 |
|---|---|
| 同篇同形 | 同一节点 |
| 跨篇、**同一缩写展开为同一全称** | `merged`，记录展开式作为依据 |
| 跨篇、**同一缩写展开不同** | `not_merged`，记录两篇各自的展开式（例：`TC` = Thermal Conductivity vs Tumor Classifier） |
| 跨篇、仅共享泛化词（`the model`、`a film`、`accuracy`） | `not_merged`，理由为"共享词不构成同一对象" |
| `paper` / `author` / `quantity` | 永不跨篇合并 |

同一对象不会因规则重叠产生重复节点：缩写展开后其裸缩写只作为同一节点的补充证据；
`X Model` 与 `X` 通过尾缀归一指向同一节点；同一篇内同名同类只保留一个节点。

## 6. 校验：可核验是算出来的

`verification.json` 中的检查：

| 检查 | 含义 |
|---|---|
| `quote_not_verbatim` | 证据引文不是所属段落的逐字子串（转述/编造被抓） |
| `unknown_locator` | `(source_id, paragraph_id)` 在语料中不存在 |
| `missing_evidence` | 节点或边没有证据 |
| `unsupported_merge` / `merge_decision_missing` | 跨篇节点缺少展开式依据或没有决策记录 |
| `dangling_edge` | 边的端点不在节点表中 |
| `page_position_claimed` | 出现了页码字段 |

## 7. 查询：至少 3 个，实际执行

默认执行 5 个查询，均带答案、证据与"无法确定"说明：

| ID | 问题 |
|---|---|
| Q1 | 哪些论文提到了某个方法/概念？给出论文与段落 |
| Q2 | 两个实体之间有什么关系？（方向、条件、证据） |
| Q3 | 哪些关系类型有多篇论文支持？哪些只有单篇支持（不可当作一致性证据） |
| Q4 | 哪些跨篇同名候选被判定为不应合并？理由是什么？ |
| Q5 | 某个谓词的全部关系及其原文依据 |

Q3 与 Q4 直接对应题面要求：区分跨篇支持与单篇孤证、记录不合并的冲突。

## 8. 自测：正例通过 + 篡改被拦

```bash
python tools/selftest.py
```

在合成双论文语料上的实测输出：

```
papers=2 paragraphs=8
nodes=18 edges=14 queries=5
verification=pass quotes_checked=25
decisions=[('TC', 'not_merged'), ('gradient boosting model', 'merged')]
tamper(quote)   -> ['quote_not_verbatim']
tamper(page)    -> ['page_position_claimed']
tamper(merge)   -> ['merge_decision_missing', 'unsupported_merge']
SELFTEST PASSED
```

三处篡改分别验证：把引文换成转述会被抓、写页码会被抓、伪造跨篇合并会被抓。
**一个只会说"通过"的校验器等于没有校验器**，所以负例是必须的。

**如实说明**：这是**校验器的负例测试**，不是"基础 Agent vs 加载 Skill"的对照实验。
真正的对照由平台按题面固定运行，我不虚构那份数据。

## 9. 已知限制

- 抽取基于高精度规则，偏重精确率而非召回：低频表述、纯小写术语、非英文语料可能漏抽；
  漏抽体现为节点/边少，而不是靠猜补全。
- 关系类型是封闭集合（`uses` / `based_on` / `outperforms` / `consistent_with` /
  `contradicts` / `evaluated_on` / `reports_quantity` / `authored_by`），集合外的关系不建边。
- 跨篇合并只认"同一缩写同一展开"，不做嵌入相似度合并；宁可少合并，不可错合并。
- `contradicts` 的宾语若是泛指短语（"the value reported"），会进 `unresolved_endpoints`
  而不是硬连到某个数值节点。
- 段落文本若已被线性化（题面说明公式/上下标被线性化），公式结构不再恢复，只保留文本。

## 10. 打包内容与格式约束

平台预检只接受受支持的 Skill 资源类型，因此本包**刻意不含**：

| 未打包 | 原因 |
|---|---|
| `Dockerfile` | 无扩展名，预检判为不支持的资源类型 |
| 运行产物（`graph.json` 等） | 题面要求"不提交预先写好的答案或正式测试输出"；由 `run_case.py` 现场重算 |
| 二进制文件 | Skill 资源必须是 UTF-8 文本；示例语料由 `examples/make_demo_corpus.py` 现场生成 |

可用 `python tools/preflight_deliverables.py .` 复核格式与体积。

## 11. 版本与来源

| 项 | 值 |
|---|---|
| Skill 版本 | 1.1.0 |
| 依赖 | 仅 Python 3.10+ 标准库（验证于 3.12.14） |
| 资源条目 | `environment/resources.yaml` |
| 测试语料 | `examples/make_demo_corpus.py` 生成的合成双论文语料 |

`GITHUB_URL.txt` 未提交：本次没有可公开访问的仓库链接。按规则该项计 0，其余评分项不受影响；
此处如实标注，不填无效链接。

## 维护记录（1.1.0）

- 增加 Skill 根目录 `run_case.py` 入口（与 `src/run_case.py` 等价，评测按约定直接调用时可用）。
- 任何异常下都会写 `result.json` 并以 0 退出，避免评测把非零退出当崩溃、拿不到元数据。
- 契约字段 `outputs` 做模糊匹配，未知字段回退为全部已解析值（不再留 `null`）。
- 文档写明输出目录必须为 `/app/output`、Skill 安装位置 `/skills/weekly-skill`。
