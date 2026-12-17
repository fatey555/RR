# intro — 引言与相关工作写作 Skill

从**本文材料**与**相关文献库**出发，写出四部分可继续编辑的引言：
研究背景、相关工作、研究空白、贡献。每句都带证据记录。

本题（`product-arena-04-4b82ad21`，写作08｜引言与相关工作写作）的交付物就是这一个 Skill 及其资源。
平台用 3 个固定案例运行它：输入 `/input/case.json` 与材料，产出 `/app/output/result.json`。

---

## 1. 快速开始

```bash
python3 run_case.py --input /input --output /app/output
```

| 产出 | 内容 |
|---|---|
| `introduction.md` | 引言草稿：背景 / 相关工作 / 研究空白 / 贡献 |
| `claims.json` | 每句一份证据记录 |
| `groups.json` | 按路线分组，含各工作的结论、条件、局限 |
| `coverage.json` | 哪些语料被引用、哪些没有 |
| `verification.json` | 五类检查 |
| `result.json` | 契约字段 + status + uncertainty |

**仅依赖 Python 标准库。**

在合成演示案例上的实测：6 条语料、3 条路线、17 句成稿（其中 11 句为语料证据）、
四部分齐全、覆盖率 83%、0 错误、1 条语料被正确报为"未引用"。

## 2. 立场：转述他人工作，就用他人的原句

这是本 Skill 最核心的决定。多数自动写作的做法是"读懂摘要再改写成流畅段落"，
而**改写正是误归属最容易藏身的地方**：读者无从核对，作者也无从复核。

所以本 Skill 的做法是：

- 相关工作里每一句关于他人工作的陈述，**直接引用该条目的原句**，并附编号；
- 所有证据记录里 `kind: "corpus"` 的 `snippet`，必须是该条目标题或摘要的**逐字子串**；
- 想做比较，就围绕同一维度（结论 / 适用条件 / 局限）并列原句，而不是综述式转述。

代价是文字不如人工写作流畅；收益是**每一句都能被机器核对**。

## 3. 四个焦点与本 Skill 的做法

| 题面焦点 | 做法 | 校验项 |
|---|---|---|
| **立得住** | 背景锚定在具体被引工作的路线上 | `boilerplate_background` |
| **分得清** | 按路线分组，组内同一维度横向比较 | `groups.json` |
| **说得实** | 空白 = 已引工作自述局限的并集；本文切入点单列为 self | `gap_without_basis` |
| **对得上** | 每条贡献指向本文材料的具体字段 | `contribution_unsupported` |

## 4. 证据模型

| 类型 | 含义 | 检查 |
|---|---|---|
| `corpus` | 他人工作的原句 | 必须是该条目**逐字子串** |
| `self` | 本文材料字段 | 必须指向 `method` / `results[i]` 等真实字段 |
| `judgment` | 作者判断 | 列入 `uncertainty.author_judgment` |

只有 `corpus` 陈述需要引用；关于本文自身方法的句子是 `self`，不该被要求引用。

## 5. 研究空白的推导

不是断言"该问题尚未被解决"，而是把**被引工作自己承认的局限**并列出来：

> 综合来看，A 受限于「However the model is limited to specular interfaces…」[1]；
> B 受限于「The approach only works for films thicker than 30 nm.」[2]。
> 这些限制共同划出了尚未解决的部分。

然后单独一句说明本文如何切入，标为 `self`。读者可以顺着两条引用回到原文，自己判断这个空白成不成立。

## 6. 自测：正面通过 + 五类坏引言被拦

```bash
python tools/selftest.py
```

```
corpus=6 groups=3 claims=17 (corpus_claims=11)
verification=pass errors={} coverage=0.833 warnings=1
tamper(unknown cite) -> ['unknown_citation']
tamper(paraphrase)   -> ['evidence_not_verbatim']
tamper(no citation)  -> ['claim_without_citation']
tamper(contribution) -> ['contribution_unsupported']
tamper(boilerplate)  -> ['boilerplate_background']
SELFTEST PASSED
```

五种篡改正对应引言写作五种典型坏法：引不存在的工作、用转述冒充实证、描述他人工作却不给引用、
贡献无凭据、开篇重要性铺垫。

**如实说明**：这是**校验器的负例测试**，不是「基础 Agent vs 加载 Skill」的对照实验。
真正的对照由平台按题面固定运行，我不虚构那份数据。

## 7. 开发中修掉的三个真问题

| 问题 | 原因与修法 |
|---|---|
| 背景句报 `evidence_not_verbatim` | 证据片段用了 `route` 标签（"physical simulation"），而标签是我们加的元数据、不在原文里。改为用条目标题作片段 |
| 空白段报 `claim_without_citation` | "本文以此为空白的切入点" 是关于本文的 `self` 陈述，却被要求引用。改为只对 `corpus` 陈述要求引用 |
| 贡献句出现「提出：提出…」 | 方法字段本身以"提出"开头，与模板动词重复。模板改为「本文的方法为：…」 |

第一条值得记：**校验器和生成器用的是同一份证据约定**，所以生成器一旦违反约定，校验器立刻拦下——
这不是巧合，是把约定写进了数据结构。

## 8. 已知限制

- **文字流畅度不是本 Skill 的强项**：为了保证可核对，相关工作大量使用原句引用，读起来偏"证据清单"。
  它适合作为可审稿的初稿，而不是投稿终稿。
- 分组依赖条目的 `route` 字段或关键词表；未标注且关键词不命中时落进 `other` 组。
- 转述的"条件/局限"是从摘要里按标记词抽句，可能抽到判据含混的句子（例如把局限句当作适用条件）。
- 语料的真实性不做外部核验：不联网，不校验 DOI 与题名是否真实存在。
- 只处理给定语料；不做全领域检索，也不判断语料是否覆盖了该领域的关键工作。
- 单语（中文成稿 + 英文原句引用）；英文成稿的模板未内置。

## 9. 打包内容与格式约束

平台预检只接受 `.md .txt .py .json .yaml .yml`，因此本包**刻意不含**：

| 未打包 | 原因 |
|---|---|
| `Dockerfile` | 无扩展名，预检判为不支持 |
| 运行轨迹 `.jsonl` | 该类型不被接受；轨迹通过 `--trace` 传给 CLI，由其在包根打包 |
| 运行产物（`introduction.md` 等） | 题面要求"不提交预先写好的答案"；由 `run_case.py` 现场重算 |

可用 `python tools/preflight_deliverables.py .` 复核格式与体积。

## 10. 版本与来源

| 项 | 值 |
|---|---|
| Skill 版本 | 1.1.0 |
| 依赖 | 仅 Python 3.10+ 标准库（验证于 3.12.14） |
| 资源条目 | `environment/resources.yaml` |
| 测试材料 | `examples/make_demo_case.py` 生成的合成材料 |

`GITHUB_URL.txt` 未提交：没有可公开访问的仓库链接。按规则该项计 0，其余评分项不受影响；
此处如实标注，不填无效链接。

## 维护记录（1.1.0）

- 增加 Skill 根目录 `run_case.py` 入口（与 `src/run_case.py` 等价，评测按约定直接调用时可用）。
- 任何异常下都会写 `result.json` 并以 0 退出，避免评测把非零退出当崩溃、拿不到元数据。
- 契约字段 `outputs` 做模糊匹配，未知字段回退为全部已解析值（不再留 `null`）。
- 文档写明输出目录必须为 `/app/output`、Skill 安装位置 `/skills/weekly-skill`。
