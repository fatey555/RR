---
name: latex
description: "Diagnose, repair and (when an engine exists) compile a LaTeX project: report every fault that will break the build at once with file, line, kind and root cause — unbalanced braces, mismatched or unclosed environments, unclosed math, unmatched \\left/\\right, undefined references and citations, duplicate labels, labels placed before their caption, packages loaded after \\begin{document}, unescaped specials — then repair only the cases that cannot be repaired wrongly, reload and re-scan, and record the engine, version, passes and command so the build is reproducible. Reports honestly when no TeX engine is installed instead of claiming a build. Use when a case supplies a LaTeX project and asks to make it compile, fix build errors, adapt it to a template, or verify references, tables and floats. Trigger on: LaTeX, .tex, 编译错误, 编译不过, 宏包, 导言区, 交叉引用, 参考文献, 模板适配, 三线表, 公式编号, compile, pdflatex, latexmk, TexLive."
whenToUse: "The input is a LaTeX project (.tex plus .bib and assets) and the task asks to fix compilation, locate build errors, adapt a template, or check references, citations, floats and package hygiene."
---

# latex — 诊断、修复、（能编译时）编译

把一个 LaTeX 工程查一遍：**一次报出所有会中断编译的问题**，每条带文件、行号、类型与**根因**；
然后只修**不可能修错**的那几类，重扫确认，能编译就真编译并记录引擎与轮次。

核心立场：**没编译就不能说编译通过。**

TeX 引擎不存在时，本 Skill 如实返回 `attempted: false` 与原因，`status` 置为 `partial`——
因为「编译得通」是核心验收项，静态诊断再全也不能替代它。

## 何时用

- 稿件编译不过，需要定位到具体文件与行号
- 迁入期刊模板后交叉引用、文献、浮动体出问题
- 想在建稿阶段就查掉必然出错的写法

不适用：需要视觉排版审查（页边距、字体观感）、或需要安装缺失宏包/字体的环境问题。

## 调用方式

> 输出目录必须传 `/app/output`（评测从该目录取 result.json 与产物）；Skill 通常安装在 `/skills/weekly-skill`；根目录与 `src/` 各有一份 `run_case.py` 入口。

```bash
python3 run_case.py --input /input --output /app/output [--main main.tex] [--no-compile]
```

| 产出 | 内容 |
|---|---|
| `main.tex` 等 | 修复后的可编辑源码（保持目录结构），`.bib` 一并复制 |
| `diagnostics.json` | 全部问题：file / line / kind / severity / message / root_cause |
| `repairs.json` | 改了什么（before/after/理由），以及**刻意没改**的清单与原因 |
| `build.json` | 引擎、版本、轮次、命令、日志解析出的错误、PDF 是否产出 |
| `verification.json` | 诊断完整性、修复有效性、内容丢失、编译声明诚实性 |
| `result.json` | 契约字段 + `status` + `uncertainty` |

**仅依赖 Python 标准库**；有 `latexmk`/`pdflatex`/`xelatex`/`lualatex`/`tectonic` 时才真编译。

## 检查项（一次全部报出）

| 类别 | 检查 |
|---|---|
| 结构 | 花括号不配对、环境未闭合、环境嵌套错序、缺 `\begin/\end{document}` |
| 数学 | `$` 数量为奇数、`\left`/`\right` 不配对 |
| 交叉引用 | `\ref` 无对应 `\label`、`\label` 重复、`\label` 出现在 `\caption` 之前 |
| 文献 | `\cite` 的键不在 `.bib` 中、`.bib` 条目未被引用 |
| 排版 | 正文未转义的 `#`/`_`/`^`（数学与表格环境内除外） |
| 导言区 | `\usepackage` 出现在正文之后、宏包重复加载 |
| 模板 | 缺 `\title`/`\author` |

只有**主文件**才检查文档结构与模板必填项——`\input` 进来的片段没有自己的导言区。

## 修复边界：只修不可能修错的

| 自动修复 | 理由 |
|---|---|
| `\label` 移到 `\caption` 之后 | 只有一种正确结果 |
| 追加 `\end{document}`（仅主文件） | 只有一种正确结果 |
| 删除重复的 `\usepackage` | 只有一种正确结果 |
| 正文 `#` → `\#` | 只有一种正确结果（宏定义内的 `#1` 除外） |

**刻意不修**（诊断即可），每条都写明原因：

| 不修 | 原因 |
|---|---|
| `_` 与 `^` 的转义 | 它们在 `\label{sec_a}`、`\cite{wang_2020}` 的键里**合法**，盲目转义会把标签改坏 |
| 花括号缺失 | 补哪个位置有歧义，猜错会改变文档结构 |
| 环境名不匹配 | 拼写错误与漏关闭难以区分 |
| 未定义的引用/文献键 | 需要作者确认是补标签还是改引用名 |

## 校验项

| 检查 | 含义 |
|---|---|
| `diagnostic_incomplete` | 诊断缺 file/line/kind/message/root_cause，不可行动 |
| `repair_not_effective` | 记录了修复但重扫仍存在，日志在描述没发生的事 |
| `repair_unrecorded` | 源码变了却没有修复记录（或反之） |
| `content_lost` | 修复把正文词弄丢了（命令行与注释不计） |
| `compile_claim_without_engine` | 声称编译了却没有引擎记录 |
| `compile_failed` | 引擎跑过但日志仍有错误 |

## 异常处理

| 情况 | 行为 |
|---|---|
| 无 `.tex` 文件 | `status: "failed"`，退出码 2 |
| 无 TeX 引擎 | `attempted: false` + 原因，`status: "partial"`，其余结果照常给 |
| 引擎调用失败 | 记录错误与日志尾部，不吞掉 |
| 扫描器/修复器崩溃 | 记录 traceback，仍输出可用的部分 |
| 诊断无法自动修复 | 进 `repairs.json` 的 `deferred`，附不修的理由 |

## 自查清单

1. `build.json` 的 `attempted` 与 `quality.compiled` 一致；为 `false` 时 `status` 必须是 `partial`。
2. `diagnostics.json` 每条都有 `root_cause`。
3. `repairs.json` 的 `applied` 逐条看 before/after，确认只改了该改的。
4. `deferred` 逐条看：确实该由作者决定。
5. 把 `main.tex` 与原文 diff，确认没有正文丢失。

## 示例

`examples/make_demo_project.py` 现场生成一个**合成工程**（不是官方案例），含重复宏包、
正文 `3_nm`、`\label` 在 `\caption` 之前、指向不存在标签的 `\ref`、不在 `.bib` 里的 `\cite`、
未被引用的 `.bib` 条目、以及缺失的 `\end{document}`。
`tools/selftest.py` 一条命令验证修复有效 + 五类不诚实结果被拦。
