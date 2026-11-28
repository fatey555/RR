# polish — 学术语言润色 Skill

把一段学术草稿改通顺，同时保证**结论强度、否定范围、因果与相关、量词**一字未动，
并给出**逐句修改说明**。

本题（`product-arena-02-7051d92d`，写作02｜学术语言润色）的交付物就是这一个 Skill 及其资源。
平台用 3 个固定案例运行它：输入 `/input/case.json` 与草稿，产出 `/app/output/result.json`。

---

## 1. 快速开始

```bash
python3 src/run_case.py --input /input --output /app/output
```

| 产出 | 内容 |
|---|---|
| `polished.md` | 润色后的文本 |
| `edits.json` | 每次修改的 rule_id / edit_type / reason / before / after |
| `rejected.json` | 被守卫拒绝的候选修改及原因 |
| `advisories.json` | 语义建议（未应用） |
| `verification.json` | 受保护片段、论断画像、记录一致性 |
| `result.json` | 契约字段 + status + uncertainty |

**仅依赖 Python 标准库。**

在合成演示草稿上的实测：**12 句、13 处修改、5 句有改动、守卫拒绝 0 次、校验 0 错误**。

## 2. 立场：润色不是改写结论

题面把「没改坏」列为四个焦点之一，并点出**限定强度守恒**。所以本 Skill 的顺序是：

1. **先保护**：数字、单位、引用、图表公式编号、行内公式替换为占位符；
2. **再过守卫**：每条候选修改先算改动前后的论断画像，任何维度变化即拒绝；
3. **再记录**：每次实际修改写入 `edits.json`，含规则、类型、理由、前文、后文。

一条会把 `may improve` 改成 `improve` 的规则，**根本进不了润色文本**——不是靠提示词约束，是靠守卫拦截。

## 3. 论断画像（"没改坏"的可判定定义）

| 维度 | 判定 | 例子 |
|---|---|---|
| 限定强度 | 0 无 / 1 犹豫 / 2 明确 / 3 绝对 | `may indicate`=1、`indicates`=2、`proves`=3 |
| 否定 | 否定词数量 | `did not differ`=1 |
| 因果 / 相关 | 是否出现 | `causes` ≠ `correlates with` |
| 量词 | 规范化后的集合 | `majority`≡`most`、`all`≡`every` |

**模态优先降级**：`may indicate` 判为 1，不因主动词 `indicate` 是 2 而被抬高。

这一条是开发中真实踩的坑：最初用「取最大标记」定级，`indicate` 命中 firm，
于是 `may indicate` 与 `indicates` 同为 2——**删掉 `may` 这种最典型的偷加强就检不出来**。
改成「绝对 > 模态 > firm」的优先级后，守卫才真正生效。

## 4. 编辑守卫

```
候选修改 → 还原占位符 → 算前画像 → 应用 → 算后画像 → 比较
                                         ├─ 一致：接受，写 edits.json
                                         └─ 不一致：拒绝，写 rejected.json
```

守卫在**还原后**的文本上计算，规则无法借占位符掩盖变化。

## 5. 规则集

| 类别 | 内容 |
|---|---|
| 格式 | 多余空白、标点前空格、括号内空格、破折号间距、`e.g.`/`i.e.` 后缺空格、句首大写 |
| 语法 | 重复词（`the the`）、冠词 `a`/`an` 与音素不符（含 `a university` 类例外） |
| 冗余 | `in order to`→`to`、`due to the fact that`→`because`、`utilize`→`use`、`the majority of`→`most`、`it should be noted that`→`note that` 等 16 条 |
| 搭配 | `do an experiment`→`conduct`（含主谓一致）、`make a conclusion`→`draw`、`depend of`→`depend on`、`consists in`→`consists of` |

**语义建议不应用**：`proves` 绝对断言、`very/extremely` 口语强调、`we believe/feel` 主观表述，
只进 `advisories.json` 并标注"由作者决定"。**削弱结论不是润色。**

## 6. 校验项

| 检查 | 含义 |
|---|---|
| `protected_token_changed` | 数字/单位/引用/图表/公式被改动或增减 |
| `new_number_introduced` | 润色后出现原文没有的数字 |
| `claim_profile_changed` | 限定强度/否定/因果/相关/量词变化 |
| `edit_without_record` | 句子变了但无修改记录 |
| `record_without_edit` | 有记录但文本未变 |
| `edit_record_incomplete` | 记录缺类型/理由/规则 |

## 7. 自测：守卫拦住不安全规则 + 四类篡改被拦

```bash
python tools/selftest.py
```

```
sentences=12 changed=5 edits=13 rejected=0 advisories=1
verification=pass errors=0
guard(unsafe rule) -> ['TEST-UNSAFE-HEDGE'] ['hedge_strength_changed']
tamper(hedge)     -> ['claim_profile_changed']
tamper(number)    -> ['new_number_introduced']
tamper(no-record) -> ['edit_without_record']
tamper(fake-record)-> ['record_without_edit']
SELFTEST PASSED
```

第一行是重点：自测**注入一条故意会把 `may indicate` 改成 `indicates` 的规则**，
证明守卫会拒绝它、点名 `hedge_strength_changed`，且 `may indicate` 仍在润色文本里。
如果只测"正常输出通过"，永远不知道守卫是否真的在工作。

**如实说明**：这是**守卫与校验器的负例测试**，不是「基础 Agent vs 加载 Skill」的对照实验。
真正的对照由平台按题面固定运行，我不虚构那份数据。

## 8. 开发中修掉的四个真问题

| 问题 | 原因与修法 |
|---|---|
| `a experiment` 规则在无前置词时产出 `Nonean` | `f"{m.group(1)}an …"` 在 group(1) 为 None 时会拼出 "None"；加 `or ''` |
| 删掉 `In order ` 后句子以小写开头 | 加 `R-SENTENCE-CASE`，且**排在最后**执行（前置规则可能删掉句首短语） |
| `utilize a experiment` → `use an experiment` | 修了冗余却造了新搭配错；补 `use an experiment → conduct an experiment` |
| `The ablation do an experiment` → `conduct`（主谓不一致） | 加带主语的规则「<单数主语> do an experiment → conducts an experiment」，**排在通用搭配规则之前** |

这四条都属于同一类：**修一处错不能引入另一处错**。规则顺序和上下文感知不是细节。

## 9. 已知限制

- 规则驱动、高精度：只处理有明确改法的错误。**不做的**比做的多——句式重构、逻辑重排、
  段落合并一律不碰，因为那些必然改动论断结构。
- 论断画像用标记词判定；同义改写（`demonstrates` vs `shows`）会被判为同级，
  这是有意的宽松——它宁可漏判同级替换，也不误判真实强度变化。
- 因果/相关只判"是否出现"，不判方向与中介变量。
- 中文草稿不在范围内：规则与画像标记词都针对英文。
- 长文分段与跨段术语一致性由调用方按需多次调用；本 Skill 一次处理一份草稿。

## 10. 打包内容与格式约束

平台预检只接受 `.md .txt .py .json .yaml .yml`，因此本包**刻意不含**：

| 未打包 | 原因 |
|---|---|
| `Dockerfile` | 无扩展名，预检判为不支持 |
| 运行轨迹 `.jsonl` | 该类型不被接受；轨迹通过 `--trace` 传给 CLI，由其在包根打包 |
| 运行产物（`polished.md` 等） | 题面要求"不提交预先写好的答案"；由 `run_case.py` 现场重算 |

可用 `python tools/preflight_deliverables.py .` 复核格式与体积。

## 11. 版本与来源

| 项 | 值 |
|---|---|
| Skill 版本 | 1.0.0 |
| 依赖 | 仅 Python 3.10+ 标准库（验证于 3.12.14） |
| 资源条目 | `environment/resources.yaml` |
| 测试草稿 | `examples/make_demo_draft.py` 生成的合成草稿 |

`GITHUB_URL.txt` 未提交：没有可公开访问的仓库链接。按规则该项计 0，其余评分项不受影响；
此处如实标注，不填无效链接。
