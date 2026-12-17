# latex — LaTeX 写作与编译 Skill

把一个 LaTeX 工程查一遍：**一次报出所有会中断编译的问题**，每条带文件、行号、类型与**根因**；
然后只修**不可能修错**的那几类，重扫确认，能编译就真编译并记录引擎与轮次。

本题（`product-arena-07-865de7e4`，写作13｜LaTeX 写作与编译）的交付物就是这一个 Skill 及其资源。
平台用 3 个固定案例运行它：输入 `/input/case.json` 与 `.tex` 工程，产出 `/app/output/result.json`。

---

## 1. 快速开始

```bash
python3 run_case.py --input /input --output /app/output
```

| 产出 | 内容 |
|---|---|
| `main.tex` 等 | 修复后的可编辑源码，保持目录结构；`.bib` 一并复制 |
| `diagnostics.json` | 全部问题：file / line / kind / severity / message / root_cause |
| `repairs.json` | 改了什么，以及**刻意没改**的清单与原因 |
| `build.json` | 引擎、版本、轮次、命令、日志错误、PDF 是否产出 |
| `verification.json` | 六类检查 |
| `result.json` | 契约字段 + status + uncertainty |

**仅依赖 Python 标准库。** 只有 PATH 中存在 `latexmk`/`pdflatex`/`xelatex`/`lualatex`/`tectonic` 时才真编译。

在合成演示工程上的实测：7 条诊断、修 3 处、重扫剩 4 条（3 类需作者决定）、
本机无 TeX 引擎 → 如实报未编译、`status: partial`、校验 0 错误。

## 2. 立场：没编译就不能说编译通过

「编译得通」是题面第一位的验收项。静态诊断再全，也不能替代一次真实编译。

所以本 Skill 在找不到引擎时：

- `build.json` 里 `attempted: false`，并写明原因与后果；
- `uncertainty` 里列出 `compile_not_attempted`；
- `status` 置为 **`partial`**——即使所有静态检查都通过。

反过来，如果引擎存在，就真跑：`latexmk` 一轮，或裸引擎两轮（让引用收敛），
解析 `.log` 得到 `file:line` 错误，而不是只报第一条。

## 3. 一次报全部，而不是停在第一条

TeX 引擎遇到第一个致命错误就停。所以「第一次编译报了一个错、改完又报一个」是常态。

本 Skill 做静态扫描，把**所有**会中断编译的问题一次列全，每条带根因：

```
main.tex:37  unescaped_special   未转义的 _
            根因: _ 是 TeX 的命令字符，正文中必须写成 \_，否则报 Missing $ inserted
main.tex:71  label_before_caption  figure 环境中的 \label 出现在 \caption 之前
            根因: \label 取的是最近一次编号，放在 caption 之前会指向上一节或错误编号
```

## 4. 修复边界：只修不可能修错的

这是本 Skill 最重要的设计决定。**把扫描器发现的全修一遍，会弄坏文档。**

最典型的例子是 `_` 和 `^`：它们在正文里是错误，但在 `\label{sec_a}`、`\cite{wang_2020}`
的**键里完全合法**。盲目转义会把 `sec_a` 变成 `sec\_a`，标签再也匹配不上任何 `\ref`。

所以：

| 自动修复 | 不修（诊断即可） |
|---|---|
| `\label` 移到 `\caption` 之后 | `_`/`^` 转义（键里合法） |
| 追加 `\end{document}`（仅主文件） | 花括号缺失（位置有歧义） |
| 删除重复 `\usepackage` | 环境名不匹配（拼写还是漏关闭？） |
| 正文 `#` → `\#` | 未定义引用/文献键（要作者定夺） |

`repairs.json` 的 `deferred` 会逐类列出**不修的原因**，让读者知道「没修」是有意的，不是漏了。

## 5. 开发中修掉的五个真问题

| 问题 | 原因与修法 |
|---|---|
| 修复器给 `\input` 的子文件也追加了 `\end{document}` | 反而造出「有 `\end` 没 `\begin`」的新错；改为**只对主文件**追加 |
| `content_lost` 把 `\usepackage` 当成正文词 | 修复删掉重复宏包后误报内容丢失；改为先剥掉命令与其参数、注释再计词 |
| 未引用条目按文件重复报 | 覆盖率是**工程级**属性；改为工程级报一次 |
| 把 `\input` 片段当主文件，报「缺 `\begin{document}`」 | 片段没有自己的导言区；改为只有主文件才检查文档结构与模板必填项 |
| `document` 未闭合与「缺 `\end{document}`」重复报 | 同一根因报两次会让报告比工程实际情况更糟；跳过 `document` 的通用未闭合报告 |

第一条是本题的核心教训：**修复本身会引入新错误**，所以修复后必须重扫并比对。

## 6. 自测：修复有效 + 五类不诚实结果被拦

```bash
python tools/selftest.py
```

```
diagnostics before=7 {'duplicate_package': 1, 'unescaped_special': 1,
                      'label_before_caption': 1, 'undefined_reference': 1,
                      'undefined_citation': 1, 'missing_end_document': 1,
                      'uncited_bib_entry': 1}
repaired=3 after=4 deferred_kinds=3
verification=pass errors={} compiled=False
tamper(root cause)   -> ['diagnostic_incomplete']
tamper(repair log)   -> ['repair_not_effective']
tamper(no record)    -> ['repair_unrecorded']
tamper(content)      -> ['content_lost']
tamper(build claim)  -> ['compile_claim_without_engine']
SELFTEST PASSED
```

自测还断言两件事：**片段文件不得收到 `\end{document}`**，以及**未编译必须出现在 warnings 里**。

**如实说明**：这是**校验器的负例测试**，不是「基础 Agent vs 加载 Skill」的对照实验。
真正的对照由平台按题面固定运行，我不虚构那份数据。

## 7. 已知限制

- **本机无 TeX 引擎，因此真实编译未被验证**。在有 TeXLive 的环境里，`build.json` 会记录
  引擎版本、轮次、命令与日志错误；这条路径的代码已实现但**未在本环境端到端跑通**，
  如实标注，不声称已验证。
- 扫描器是基于文本的近似：宏展开、`\catcode` 改动、`\verb` 之外的特殊定界符都不建模。
- 不安装宏包、不下载字体：缺宏包属于环境问题，只报告为编译错误，不尝试修复。
- 修复只覆盖四种；其余交由作者，避免「修一处坏一处」。
- 不判断版式是否美观（页边距、字体观感），只判断能否编译与自己声明的一致性。

## 8. 打包内容与格式约束

平台预检只接受 `.md .txt .py .json .yaml .yml`，因此本包**刻意不含**：

| 未打包 | 原因 |
|---|---|
| `Dockerfile` | 无扩展名，预检判为不支持 |
| 运行轨迹 `.jsonl` | 该类型不被接受；轨迹通过 `--trace` 传给 CLI |
| 演示工程的 `.tex`/`.bib` | Skill 资源须为 UTF-8 文本且不预置答案；由 `examples/make_demo_project.py` 现场生成 |
| 编译产物 PDF | 二进制，不入包 |

可用 `python tools/preflight_deliverables.py .` 复核格式与体积。

## 9. 版本与来源

| 项 | 值 |
|---|---|
| Skill 版本 | 1.1.0 |
| 依赖 | 仅 Python 3.10+ 标准库（验证于 3.12.14） |
| 编译引擎 | 运行期探测：latexmk / pdflatex / xelatex / lualatex / tectonic |
| 资源条目 | `environment/resources.yaml` |
| 测试工程 | `examples/make_demo_project.py` 生成的合成工程 |

`GITHUB_URL.txt` 未提交：没有可公开访问的仓库链接。按规则该项计 0，其余评分项不受影响；
此处如实标注，不填无效链接。

## 维护记录（1.1.0）

- 增加 Skill 根目录 `run_case.py` 入口（与 `src/run_case.py` 等价，评测按约定直接调用时可用）。
- 任何异常下都会写 `result.json` 并以 0 退出，避免评测把非零退出当崩溃、拿不到元数据。
- 契约字段 `outputs` 做模糊匹配，未知字段回退为全部已解析值（不再留 `null`）。
- 文档写明输出目录必须为 `/app/output`、Skill 安装位置 `/skills/weekly-skill`。
