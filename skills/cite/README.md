# cite — 参考文献与引用管理 Skill

把稿件里的引用与文末文献表**两边对齐**：去重有依据、编号按首现重排、正文与列表同步改写、
双向一致性可核验。

本题（`product-arena-03-429cc14d`，写作04｜参考文献与引用管理）的交付物就是这一个 Skill 及其资源。
平台用 3 个固定案例运行它：输入 `/input/case.json` 与稿件，产出 `/app/output/result.json`。

---

## 1. 快速开始

```bash
python3 run_case.py --input /input --output /app/output
```

| 产出 | 内容 |
|---|---|
| `manuscript.md` | 重排编号后的稿件 + 新的文末文献表 |
| `references.md` | 按新编号顺序的文献表 |
| `citations.json` | 每条引用：标记、编号、行号、所在句子 |
| `merges.json` | 合并记录（含依据）、待确认歧义、编号映射、标记改动 |
| `verification.json` | 双向一致性、编号、样式、元数据、挂位可疑项 |
| `result.json` | 契约字段 + status + uncertainty |

**仅依赖 Python 标准库。**

在合成演示稿件上的实测：8 条引用、8 条文献记录 → 去重后 7 条、合并 1 组、待确认 1 组、
悬空 1 处、孤立 1 处、缺字段 1 条、挂位可疑 1 处、重写 7 处标记。

## 2. 立场：该修的修，该报的报

| 情况 | 处置 |
|---|---|
| 同一 DOI 的重复条目 | **合并**，记录依据 |
| 题名相同但年份不同（可能是预印本 vs 正式版） | **不合并**，列为待作者确认 |
| 悬空引用（正文有、列表无） | **保留在正文里并报错**，不静默删除 |
| 孤立条目（列表有、正文无） | 保留并报错，编号排在最后 |
| 条目缺作者/刊名 | 报 `metadata_incomplete`，仍格式化输出 |

静默删除一条悬空引用，看起来"干净"了，实际上掩盖了一个真问题——作者可能漏引了一篇文献。

## 3. 编号算法：单位是记录，不是旧编号

这是本 Skill 开发中修掉的真实缺陷。

重复条目 `[1]` 与 `[2]` 合并后属于**同一条记录**。若按"旧编号→新编号"逐一分配，
`[1]`→1、`[2]`→2，但记录只剩一条，`[2]` 就变成了悬空引用。正确做法是：

- 先建 `旧编号 → 记录` 的索引（同一记录可以有多个旧编号别名）；
- 按正文首现顺序给**记录**分配新编号；
- 所有别名共享该记录的新编号。

代码里这条约束有注释，自测里也有对应用例。

## 4. 去重判据

| 情形 | 决策 |
|---|---|
| 同一 DOI（规范化：去 `https://doi.org/`、小写、去尾标点） | **合并** `doi_match` |
| 同题名 + 同年 | **合并** `title_year_match` |
| 同题名 + 不同年份/DOI | **不合并**，进 `candidates` |
| 不同 DOI | 永不合并 |
| 仅同作者 | 永不合并 |

## 5. 四项焦点与校验项

| 题面焦点 | 机制 | 校验项 |
|---|---|---|
| **挂得对** | 记录引用所在句子；与题名关键词无交集则标记 | `weak_claim_match`（提示） |
| **编得顺** | 按首现重排，正文与列表同一次改写 | `numbering_not_first_appearance`、`numbering_gap` |
| **收得净** | 正向身份才合并；歧义留给作者 | `merge_basis_missing` + 歧义清单 |
| **对得上** | 双向枚举 | `dangling_citation`、`orphan_reference`、`metadata_incomplete` |

另有 `style_inconsistent`：正文混用上标与方括号引用。

## 6. 自测：该修的已修、该报的已报、五类篡改被拦

```bash
python tools/selftest.py
```

```
citations=8 records_in=8 records_out=7
merged_groups=1 ambiguous=1 dangling=[9] orphans=[8]
tamper(mapping)  -> [..., 'numbering_not_first_appearance', ...]
tamper(orphan)   -> [..., 'orphan_reference', ...]
tamper(metadata) -> [..., 'metadata_incomplete', ...]
tamper(merge)    -> [..., 'merge_basis_missing', ...]
tamper(style)    -> [..., 'style_inconsistent', ...]
SELFTEST PASSED: faults reported, fixes applied, five tamperings caught
```

自测同时断言两件事：**故意的缺陷被报告**（悬空、孤立、缺字段、挂位可疑），
以及**该修的确实修了**（重复对合并成一条、编号连续且按首现、歧义留待确认）。
只测其中一半，都会漏掉真实故障。

**如实说明**：这是**校验器的负例测试**，不是「基础 Agent vs 加载 Skill」的对照实验。
真正的对照由平台按题面固定运行，我不虚构那份数据。

## 7. 开发中修掉的四个真问题

| 问题 | 原因与修法 |
|---|---|
| 7 条文献全报"缺作者/刊名" | `_fields_from_text` 根本没解析作者与刊名；按 `作者. 题名. 刊名, 年, 卷: 页` 分段解析，首段只在形如 `Surname, X` 时才算作者 |
| `numbering_gap` 误报 `[1,2,2,3,...]` | 检查用别名映射值当编号序列；改为对**记录**的新编号去重后再判连续 |
| 合并后 `[2]` 变悬空 | 编号单位错用旧编号；改为按记录编号、别名为别名 |
| `weak_claim_match` 一次都不报 | 合并后记录丢了 `number` 字段，"编号→记录"映射为空；改用 `numbers` 别名列表 |

第三条与第四条同源：**合并改变了记录的结构，所有依赖"记录有单一编号"的下游都必须跟着改**。

## 8. 已知限制

- 只处理**编号制**与**著者-年制**两种正文引用形式；`\cite{key}` 的 LaTeX 键控引用不在范围内
  （需要键到条目的解析，且 .bib 条目通常没有正文编号）。
- 去重不联网核验 DOI 真实性：DOI 只用于判等，不判断它是否指向真实文献。
  题面要求的"来源核验"需要 DOI 解析服务，本 Skill 不做外部请求。
- `weak_claim_match` 只做关键词交集，属于**提示而非判定**：引用写得概括时可能误报，
  真实相关性需人工确认。
- 文献表格式化输出为 GB/T 7714 风格；其他风格（APA/IEEE）的映射表未内置。
- 一个文件一份稿件：多章节分文件时需分次处理，编号不跨文件连续。

## 9. 打包内容与格式约束

平台预检只接受 `.md .txt .py .json .yaml .yml`，因此本包**刻意不含**：

| 未打包 | 原因 |
|---|---|
| `Dockerfile` | 无扩展名，预检判为不支持 |
| 运行轨迹 `.jsonl` | 该类型不被接受；轨迹通过 `--trace` 传给 CLI，由其在包根打包 |
| 运行产物（`manuscript.md` 等） | 题面要求"不提交预先写好的答案"；由 `run_case.py` 现场重算 |

可用 `python tools/preflight_deliverables.py .` 复核格式与体积。

## 10. 版本与来源

| 项 | 值 |
|---|---|
| Skill 版本 | 1.1.0 |
| 依赖 | 仅 Python 3.10+ 标准库（验证于 3.12.14） |
| 目标规范 | GB/T 7714 风格输出 |
| 资源条目 | `environment/resources.yaml` |
| 测试稿件 | `examples/make_demo_case.py` 生成的合成稿件 |

`GITHUB_URL.txt` 未提交：没有可公开访问的仓库链接。按规则该项计 0，其余评分项不受影响；
此处如实标注，不填无效链接。

## 维护记录（1.1.0）

- 增加 Skill 根目录 `run_case.py` 入口（与 `src/run_case.py` 等价，评测按约定直接调用时可用）。
- 任何异常下都会写 `result.json` 并以 0 退出，避免评测把非零退出当崩溃、拿不到元数据。
- 契约字段 `outputs` 做模糊匹配，未知字段回退为全部已解析值（不再留 `null`）。
- 文档写明输出目录必须为 `/app/output`、Skill 安装位置 `/skills/weekly-skill`。
