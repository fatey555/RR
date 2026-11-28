# 十题提交总记录

更新时间：2026-11-28 22:58 (+08:00)

## 当前有效提交

| 题 | attempt | worker job | 状态 |
|---|---|---|---|
| 阅读01 文献文档解析 | 122103 | 95712 | queued |
| 阅读03 文献翻译 | 122105 | 95713 | queued |
| 阅读15 文献知识图谱 | 122106 | 95714 | queued |
| 写作09 方法与实验章节 | 122140 | 95754 | queued |
| 阅读10 文献总结与结构化笔记 | 122170 | 95782 | queued |
| 阅读14 Nanopublication | 122298 | 95870 | queued |
| 写作02 学术语言润色 | 122324 | 95890 | queued |
| 写作04 参考文献与引用管理 | 122386 | 95949 | queued |
| 写作08 引言与相关工作写作 | 122473 | 96028 | queued |
| 写作13 LaTeX 写作与编译 | **122546** | 96073 | queued |

十题均为 `human_review_only`（人工评审），全部经 CLI 提交，预检未报格式错。

## 本题（写作13）做了什么

题面四个焦点：编译得通、改得对、交得可用、复现得了。

两个核心立场：

**1. 没编译就不能说编译通过。** 本机 PATH 中没有 `latexmk`/`pdflatex`/`xelatex`/`lualatex`/`tectonic`。
「编译得通」是核心验收项，所以没引擎时返回 `attempted: false` + 原因，`status` 置 **partial**，
即使所有静态检查都通过。

**2. 只修不可能修错的。** 把扫描器发现的全修一遍会弄坏文档。最典型的是 `_` 与 `^`：
它们在正文里是错误，但在 `\label{sec_a}`、`\cite{wang_2020}` 的键里**完全合法**，
盲目转义会把标签改坏。

| 自动修复 | 刻意不修（附原因） |
|---|---|
| `\label` 移到 `\caption` 之后 | `_`/`^` 转义（键里合法） |
| 追加 `\end{document}`（仅主文件） | 花括号缺失（位置有歧义） |
| 删除重复 `\usepackage` | 环境名不匹配（拼写还是漏关闭？） |
| 正文 `#` → `\#` | 未定义引用/文献键（要作者定夺） |

## 一次报全部，而不是停在第一条

TeX 引擎遇到第一个致命错误就停，导致「改一个又报一个」。本 Skill 静态扫描，
把所有会中断编译的问题一次列全，每条带 `file`/`line`/`kind`/`root_cause`。

## 自测：修复有效 + 五类不诚实结果被拦

```
diagnostics before=7 (duplicate_package, unescaped_special, label_before_caption,
                      undefined_reference, undefined_citation, missing_end_document,
                      uncited_bib_entry)
repaired=3 after=4 deferred_kinds=3
verification=pass errors={} compiled=False
tamper(root cause)   -> ['diagnostic_incomplete']
tamper(repair log)   -> ['repair_not_effective']
tamper(no record)    -> ['repair_unrecorded']
tamper(content)      -> ['content_lost']
tamper(build claim)  -> ['compile_claim_without_engine']
SELFTEST PASSED
```

另断言两件事：**片段文件不得收到 `\end{document}`**、**未编译必须出现在 warnings**。

## 开发中修掉的五个真问题

| 问题 | 原因与修法 |
|---|---|
| 修复器给 `\input` 子文件也追加 `\end{document}` | 造出「有 `\end` 没 `\begin`」的新错；改为**只对主文件**追加 |
| `content_lost` 把 `\usepackage` 当正文词 | 删重复宏包后误报内容丢失；先剥命令、参数与注释再计词 |
| 未引用条目按文件重复报 | 覆盖率是**工程级**属性；改为工程级报一次 |
| 把 `\input` 片段当主文件 | 报「缺 `\begin{document}`」「缺 `\title`」；改为只有主文件才查文档结构与模板必填项 |
| `document` 未闭合与「缺 `\end{document}`」重复报 | 同一根因报两次；跳过 `document` 的通用未闭合报告 |

第一条是本题的核心教训：**修复本身会引入新错误**，所以修复后必须重扫并交叉校验。

## 交付目录（15 个 UTF-8 文本文件，88,047 字节）

```
SKILL.md                          Skill 本体
README.md                         四个焦点、修复边界、五个真问题、限制
requirements.txt                  仅标准库 + 可选引擎说明
environment/resources.yaml        资源入口：检查项、可修/不修清单、引擎顺序
src/texscan.py                    注释与 verbatim 感知的故障扫描（file/line/root cause）
src/repair.py                     四类安全修复 + 刻意不修的清单与理由
src/build.py                      引擎探测、轮次、日志解析成 file:line 错误
src/verify.py                     诊断完整性、修复有效性、内容丢失、编译声明诚实性
src/run_case.py                   端到端入口
src/reproduce.py                  ARM entrypoint：现场生成工程并复现数字
examples/make_demo_project.py     合成工程生成器（六类刻意缺陷）
examples/case.example.json        示例输入
examples/result.example.json      示例输出（标明为示例）
tools/selftest.py                 修复有效性 + 五类篡改
tools/preflight_deliverables.py   格式与体积自检
```

## 格式自检

```
files   : 15 / 50
total   : 88047 bytes / 2097152
suffixes: .json, .md, .py, .txt, .yaml
OK: every file is UTF-8 text with an allowed extension
```

## 仍未完成

1. **真实编译未被端到端验证**——本机无 TeX 引擎。`build.py` 的引擎探测/pass 循环/日志解析
   已实现，但在本环境只跑到"如实报告未编译"这一支。这条同时写进 README 与 resources.yaml 的限制。
2. `GITHUB_URL.txt` 十题都空缺——没有可公开访问的仓库。按规则该项计 0；填无效链接同样 0 分。

## 队列观察

十题全部 `queued`，无 changelog 异常。worker 队列积压（最早一批已超 26 小时），
评分在 worker 侧执行，客户端无法加速。
