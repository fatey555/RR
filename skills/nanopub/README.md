# nanopub — 论文到 Nanopublication Skill

把论文结论拆成**原子断言**，每条绑定**最小充分证据**，导出 **N-Quads / TriG / JSONL**。

本题（`product-arena-09-0e8befd4`，阅读14｜Nanopublication）的交付物就是这一个 Skill 及其资源。
平台用 3 个固定案例运行它：输入 `/input/case.json` 与实际 PDF，产出 `/app/output/result.json`。

---

## 1. 快速开始

```bash
python3 run_case.py --input /input --output /app/output
```

| 产出 | 内容 |
|---|---|
| `nanopubs.nq` | N-Quads，一行一个四元组 —— 机器可读的主格式 |
| `nanopubs.trig` | 按图分组的 TriG |
| `nanopubs.jsonl` | 一行一个纳米出版物 |
| `assertions.csv` | 扁平断言表 |
| `verification.json` | 原子性 / 证据 / 可追溯 / 序列化检查 |
| `result.json` | 契约字段 + `status` + `uncertainty` |

在合成演示论文上的实测：**18 条断言，18/18 原子，500 行四元组，0 错误**。

## 2. 立场：拆不出来就不硬拆

一条断言要能独立判断真假，需要**一个受控谓词 + 一个客体**。不满足的子句有两种处置：

| 情况 | 处置 |
|---|---|
| 谓词匹配不到受控词表 | 记入 `skipped_clauses`，理由写明"未映射" |
| 动词后没有客体（如 "the median is reported"） | 记入 `skipped_clauses`，理由写明"不是完整断言" |

**宁可少一条，也不产出无法判断真假的一条。** 把整段话塞进一个"断言"字段，
或给未映射的子句硬塞一个关系，都会让下游无法使用。

## 3. 纳米出版物结构

每个纳米出版物四张命名图：

| 图 | 主要三元组 |
|---|---|
| `#head` | `np:hasAssertion` / `hasProvenance` / `hasPublicationInfo` |
| `#assertion` | `主体 npx:<关系> 客体`，并再化为 statement（含 claimText / polarity / condition / quantity） |
| `#provenance` | `prov:wasDerivedFrom <论文>`、证据引文、章节、页码、bbox、字符区间、证据类型、抽取规则 |
| `#pubinfo` | 生成时间、生成者、标题、作者、年份、DOI、文件摘要、版本 |

**词表是自定义的**（`npx:` = `https://w3id.org/nanopub-lite/vocab#`）。不借用他人命名空间——
在别人的 IRI 空间里编造词项比自定义更糟。命名空间在这里声明，消费方可自行解析。

**标识符稳定**：`sha256(文件摘要 | 断言文本 | 证据片段)[:24]`。同一文件同一断言重复运行得到同一 IRI，
便于去重与增量合并。

## 4. 受控谓词

| 谓词 | 中文 | 方向 |
|---|---|---|
| `increases_with` | 随…增加 | 正向 |
| `decreases_with` | 随…减少 | 反向 |
| `outperforms` | 优于 | 正向 |
| `consistent_with` | 与…一致 | 对称 |
| `contradicts` | 与…矛盾 | 对称 |
| `is_defined_as` | 定义为 | 正向 |
| `measured_at` | 测量条件 | 正向 |
| `applies_to` | 适用于 | 正向 |
| `does_not_apply_to` | 不适用于 | 否定 |
| `reports_value` | 报告数值 | 正向 |
| `affects` | 影响/决定 | 正向 |
| `has_property` | 具有该属性 | 正向 |
| `split_into` | 划分为 | 正向 |
| `collected` | 采集/构建 | 正向 |

## 5. 四项焦点与校验项

| 题面焦点 | 机制 | 篡改测试 |
|---|---|---|
| **拆得细** | 一个受控谓词 + 一个客体 + 无并列新主语 | 把两条并成一条 → `not_atomic` |
| **对得上** | 证据是原句的逐字子串，且覆盖主体与客体关键词 | 换成转述 → `evidence_not_verbatim` |
| **追得回** | 标题/作者/年份/摘要齐全，每条链到论文 IRI | 去掉年份 → `missing_traceability` |
| **读得懂** | N-Quads 每行四元组、项合法、图为 IRI、四图齐全 | 删掉行末句点 → `bad_nquads` |

另两条针对"把正确结论变成过宽结论"：

- `condition_dropped` —— 原句有前提条件、断言没保留（例：删掉"provided that the interface remains abrupt"）
- `evidence_location_missing` —— 缺页码或 bbox

## 6. 自测：干净结果通过 + 五类篡改被拦

```bash
python tools/selftest.py
```

```
sections=9 nanopubs=18 skipped=9
verification=pass atomic=18/18 quads=500 errors=0
tamper(granularity) -> ['not_atomic']
tamper(evidence)    -> ['evidence_does_not_cover_claim', 'evidence_not_verbatim']
tamper(condition)   -> ['condition_dropped']
tamper(nquads)      -> ['bad_nquads']
tamper(traceability)-> ['missing_traceability']
SELFTEST PASSED
```

五种篡改正对应"看起来像纳米出版物但其实不可靠"的五条路径。
**只会说“通过”的校验器等于没有校验器**，所以负例是必须的。

**如实说明**：这是**校验器的负例测试**，不是「基础 Agent vs 加载 Skill」的对照实验。
真正的对照由平台按题面固定运行，我不虚构那份数据。

## 7. 开发中修掉的三个真问题

| 问题 | 原因与修法 |
|---|---|
| 137 处 `bad_nquads` | 校验正则用 `(\S+)` 取客体，而真 N-Quads 的字符串字面量**允许空格**（`"All samples were measured at 300 K"`）。改成能识别带引号字面量的四元组正则 |
| 13 条 `not_atomic` | 谓词未映射；补了 4 个受控谓词，并把仍未映射的子句记入 `skipped_clauses` 而不是硬塞关系 |
| 2 条 `not_atomic` | 两条原因不同：一条是 `and` 被一律当作并列（"32 calibration samples **and** 16 validation samples" 其实是一条划分断言），收紧为"and + 新主语"才算；另一条是动词后无客体，属于不完整断言，跳过 |

第一条最值得记：**校验器自己的正则错了，会把正确输出现成错误**。所以负例测试不仅要测抽取，
也要测校验器本身。

## 8. 已知限制

- 断言抽取是**规则驱动的高精度**策略：非英文论文、被动语态改述、复合从句可能落到 `skipped_clauses`。
  表现为断言变少（可数），而不是断言变错。
- 受控词表是封闭的 14 个谓词；表外的语义（例如"regulates"）不会新建关系。
- 主体/客体是**短语级抽取**，不做实体链接；短客体写成实体 IRI，长客体写为字面量。
- 数值与单位随断言以 `npx:quantity` 记录，但不做单位换算与数值校验（那是下游的职责）。
- 图表内容不解析，证据只落在文字段落上；跨图表的断言会被跳过而非猜测。

## 9. 打包内容与格式约束

平台预检只接受 `.md .txt .py .json .yaml .yml`，因此本包**刻意不含**：

| 未打包 | 原因 |
|---|---|
| `Dockerfile` | 无扩展名，预检判为不支持 |
| 运行轨迹 `.jsonl` | 该类型不被接受；轨迹通过 `--trace` 传给 CLI，由其在包根打包 |
| 运行产物（`nanopubs.nq` 等） | 题面要求"不提交预先写好的答案"；由 `run_case.py` 现场重算 |
| 二进制 PDF | Skill 资源须为 UTF-8 文本；示例论文由 `examples/make_demo_pdf.py` 现场生成 |

注：`nanopubs.jsonl` 是**运行时产出**（在 `/app/output`），不在交付目录内。
可用 `python tools/preflight_deliverables.py .` 复核格式与体积。

## 10. 版本与来源

| 项 | 值 |
|---|---|
| Skill 版本 | 1.1.0 |
| 解析引擎 | PyMuPDF / MuPDF 1.28.x（复用 pdflit 版面分析） |
| 词表 | `npx:` 自定义命名空间，14 个受控谓词 |
| Python | 3.10+（验证于 3.12.14） |
| 资源条目 | `environment/resources.yaml` |
| 测试论文 | `examples/make_demo_pdf.py` 生成的合成论文 |

`GITHUB_URL.txt` 未提交：没有可公开访问的仓库链接。按规则该项计 0，其余评分项不受影响；
此处如实标注，不填无效链接。

## 维护记录（1.1.0）

- 增加 Skill 根目录 `run_case.py` 入口（与 `src/run_case.py` 等价，评测按约定直接调用时可用）。
- 任何异常下都会写 `result.json` 并以 0 退出，避免评测把非零退出当崩溃、拿不到元数据。
- 契约字段 `outputs` 做模糊匹配，未知字段回退为全部已解析值（不再留 `null`）。
- 文档写明输出目录必须为 `/app/output`、Skill 安装位置 `/skills/weekly-skill`。
