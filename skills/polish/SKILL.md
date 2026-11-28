---
name: polish
description: "Polish an academic draft without moving its claims: numbers, units, citations, figure/table/equation references and inline math are held out as placeholders and restored unchanged, every candidate edit is checked against a claim profile (hedge strength, negation, causal vs correlational, quantifiers) and refused if it would shift any of them, and every applied edit is recorded with rule id, type, before, after and reason. Use when a case supplies an academic draft and asks for language polishing, grammar correction, register improvement, concision, terminology consistency, or an edit log. Trigger on: 学术润色, 语言润色, 润色, 改写, 语法修正, 语气, 语域, 术语一致, 修改说明, academic polishing, language editing, proofreading, copy-editing, edit log."
whenToUse: "The input is academic prose (markdown, plain text or a LaTeX fragment) and the task asks to improve wording, grammar, register or concision while preserving meaning — especially when the claim strength must not move."
---

# polish — 学术润色，但不许动结论

把一段学术草稿改通顺，同时保证**结论强度、否定范围、因果与相关、量词**一字未动，
并给出**逐句修改说明**。

核心立场：**规则只碰不承载论断的措辞**。数字、单位、引用、图表公式编号先被占位保护；
任何会改变论断画像的候选修改，都会被引擎**拒绝并记录**，不会写进润色文本。

## 何时用

- 学术草稿要润色：语法、搭配、冗余、语气、术语一致
- 要一份可判断"该不该改"的逐句修改清单
- 特别在意"别把 may improve 改成 improve"的场合

不适用：纯内容问答（不该擅自改写）、要求整段重写换结构的任务、或需要补实验数据的情形。

## 调用方式

```bash
python3 src/run_case.py --input /input --output /app/output
```

| 产出 | 内容 |
|---|---|
| `polished.md` | 润色后的文本（保持段落边界） |
| `edits.json` | 每条修改：rule_id / edit_type / reason / before / after |
| `rejected.json` | 被守卫拒绝的候选修改及原因 |
| `advisories.json` | 语义建议（过度断言、口语化强调等），**未应用** |
| `verification.json` | 受保护片段、论断画像、修改记录一致性 |
| `result.json` | 契约字段 + `status` + `uncertainty` |

**仅依赖 Python 标准库**，不需要第三方包。

## 论断画像：什么算"没改坏"

| 维度 | 判定 | 例 |
|---|---|---|
| **限定强度** | 0 无 / 1 犹豫 / 2 明确 / 3 绝对 | may indicate(1) ≠ indicates(2) ≠ proves(3) |
| **否定** | 否定词数量 | did not differ 保持 1 个 |
| **因果 / 相关** | 是否出现因果或相关表述 | causes ≠ correlates with |
| **量词** | 规范化后的量词集合 | majority ≡ most；all ≡ every |

**模态优先降级**：`may indicate` 判为 1（犹豫），不因为主动词 `indicate` 是 2 而被抬高。
否则删掉 `may` 这种最典型的偷加强就检不出来——这是本 Skill 开发中真实踩过的坑。

## 编辑守卫

每条候选修改都要过一遍：先算修改前的画像，再算修改后的画像，**任何维度变化即拒绝**，
并把拒绝原因写入 `rejected.json`。守卫在**还原后**的文本上计算（数字与引用都回到原位），
所以规则不能借占位符掩盖变化。

这也是"最小编辑"从口号变成事实的方式：一条会把 `may` 删掉的规则根本进不来。

## 规则集

| 类别 | 规则 |
|---|---|
| 格式 | 多余空白、标点前空格、括号内空格、破折号间距、e.g./i.e. 后缺空格、句首大写 |
| 语法 | 重复词（the the）、冠词 a/an 与音素不符 |
| 冗余 | in order to→to、due to the fact that→because、utilize→use、the majority of→most 等 16 条 |
| 搭配 | do an experiment→conduct（含主谓一致）、make a conclusion→draw、depend of→depend on 等 |

**语义建议（不应用）**：`proves` 这类绝对断言、`very/extremely` 这类口语强调、
`we believe/feel` 这类主观表述，一律只报告，交由作者决定——**削弱结论不是润色**。

## 校验项

| 检查 | 含义 |
|---|---|
| `protected_token_changed` | 数字/单位/引用/图表/公式被改动或增减 |
| `new_number_introduced` | 润色后出现原文没有的数字 |
| `claim_profile_changed` | 限定强度/否定/因果/相关/量词发生变化 |
| `edit_without_record` | 句子变了但没有修改记录 |
| `record_without_edit` | 有修改记录但文本未变 |
| `edit_record_incomplete` | 记录缺类型/理由/规则 |

## 异常处理

| 情况 | 行为 |
|---|---|
| 输入目录无草稿 | `status: "failed"`，退出码 2 |
| 草稿非 UTF-8 | `status: "failed"`，不猜编码 |
| 草稿无句子 | `status: "failed"` |
| 引擎崩溃 | `status: "failed"` + traceback，不产出半改稿 |
| 规则命中 0 条 | 保留原文，`uncertainty` 标注"无改进" |
| 候选修改改变论断 | 拒绝 + 记录，`uncertainty` 列出被拒条目 |

## 自查清单

1. `verification.status == "pass"`，`edits_applied > 0`（否则等于没润色）。
2. `rejected.json` 与 `advisories.json` 逐条看：被拒的确实该拒，建议的确实该由作者定。
3. 抽查 3 条 `edits.json`，确认 `before` 能在原文中找到、`after` 能在润色稿中找到。
4. 对比原文与润色稿的所有数字/引用/图表编号，逐一相同。
5. 找出原文的每一处 `may/might/suggests`，确认润色稿中仍在。

## 示例

`examples/make_demo_draft.py` 现场生成一份**合成草稿**（不是官方案例），刻意含：
重复词、冠词错误、冗余短语、搭配错误、空白问题，以及必须保住的数字/引用/公式、
一处 `may indicate` 与一处 `did not differ`，还有一处 `proves`（应只报告不修改）。
`tools/selftest.py` 一条命令验证守卫与四类篡改。复现见 `README.md`。
