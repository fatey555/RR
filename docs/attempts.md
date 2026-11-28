# 十题提交总记录

更新时间：2026-11-29 00:20 (+08:00)

公开仓库：**https://github.com/fatey555/RR**

## 当前有效提交（含 GitHub 链接）

| 题 | attempt | job | GitHub 链接 |
|---|---|---|---|
| 阅读01 文献文档解析 | **122779** | 96233 | [skills/pdflit](https://github.com/fatey555/RR/tree/main/skills/pdflit) |
| 阅读03 文献翻译 | **122781** | 96234 | [skills/litrans](https://github.com/fatey555/RR/tree/main/skills/litrans) |
| 阅读15 文献知识图谱 | **122782** | 96235 | [skills/kgbuild](https://github.com/fatey555/RR/tree/main/skills/kgbuild) |
| 写作09 方法与实验章节 | **122783** | 96236 | [skills/mwrite](https://github.com/fatey555/RR/tree/main/skills/mwrite) |
| 阅读10 文献总结与结构化笔记 | **122784** | 96237 | [skills/notecard](https://github.com/fatey555/RR/tree/main/skills/notecard) |
| 阅读14 Nanopublication | **122785** | 96238 | [skills/nanopub](https://github.com/fatey555/RR/tree/main/skills/nanopub) |
| 写作02 学术语言润色 | **122786** | 96239 | [skills/polish](https://github.com/fatey555/RR/tree/main/skills/polish) |
| 写作04 参考文献与引用管理 | **122787** | 96240 | [skills/cite](https://github.com/fatey555/RR/tree/main/skills/cite) |
| 写作08 引言与相关工作写作 | **122788** | 96241 | [skills/intro](https://github.com/fatey555/RR/tree/main/skills/intro) |
| 写作13 LaTeX 写作与编译 | **122789** | 96242 | [skills/latex](https://github.com/fatey555/RR/tree/main/skills/latex) |

十题全部 `status=submitted`、`state=queued`，预检未报格式错。

**已被取代的旧提交**（无 GitHub 链接）：
122103 / 122105 / 122106 / 122140 / 122170 / 122298 / 122324 / 122386 / 122473 / 122546。
平台无法撤回，但它们不再代表最终版本。

## GitHub 链接是怎么填的

题面要求：

> 请在提交目录根路径放置 `GITHUB_URL.txt`，第一行写 GitHub 链接。
> 如需指定作品文件，可在第二行写本次提交目录中的相对文件路径。
> 如一个仓库包含多个作品，请直接链接到本题作品所在位置。

一个仓库装十题，所以每题链接都**指到自己的子目录**，不是仓库首页：

```
https://github.com/fatey555/RR/tree/main/skills/latex
SKILL.md
```

包里落在 `outputs/GITHUB_URL.txt`（与 `SKILL.md` 同级），`results/` 下按 CLI 规则同步一份。

### 验证记录（未登录 HTTP 请求）

| 检查 | 结果 |
|---|---|
| 仓库首页 | 200 |
| `/tree/main/skills` | 200 |
| 十个 `skills/<name>` 目录 | 全部 200 |
| 十个 `skills/<name>/SKILL.md` | 全部 200 |
| 抽验 `SKILL.md` 内容 | `latex` 3985 B / `nanopub` 3740 B / `pdflit` 4397 B，frontmatter `name` 与目录名一致 |

推送前仓库只有自动生成的 `README.md`（4 字节 `# RR`）；现已替换为完整仓库树：
**186 个文件 / 2 个 commit**，含 `skills/`（十题）、`docs/attempts.md`、`tools/make_github_url.py`、`.gitattributes`（锁 LF）。

## 十题回顾

| Skill | 不变的是 | 靠什么保证 |
|---|---|---|
| `pdflit` | 原文内容与位置 | 版面解析 + 表格/公式/OCR 定位记录 |
| `litrans` | 单位边界与术语 | `⟦KIND⟨n⟩⟧` 占位符 + 术语表强制 |
| `kgbuild` | 每个三元组的出处 | 每节点/边绑定原文引文与位置 |
| `mwrite` | 事实只来自材料 | `〔file:line〕` 引用 + 虚构数字检查 |
| `notecard` | 引文逐字 | 锚点解析 + 逐字校验 |
| `nanopub` | 断言粒度与证据 | 受控谓词 + 最小证据片段 |
| `polish` | **限定强度** | 论断画像守卫，改变强度即拒绝 |
| `cite` | 引用与条目双向一致 | 双向枚举 + 合并依据 |
| `intro` | 转述逐字 | 他人工作引用原句，须为摘要子串 |
| `latex` | 正文与结构 | 修复后重扫比对 + 内容丢失检查 |

每题都有 `tools/selftest.py`（`pdflit` 用 `tools/eval_compare.py`），做两件事：
**正面结果通过** + **篡改被拦下**。只会说"通过"的校验器等于没有校验器。

这是**校验器的负例测试**，不是「基础 Agent vs 加载 Skill」的对照实验——
真正的对照由平台按题面固定运行，我不虚构那份数据。

## 仍未完成

**真实编译未被端到端验证**（写作13）：本机 PATH 中没有
`latexmk`/`pdflatex`/`xelatex`/`lualatex`/`tectonic`。`build.py` 的引擎探测、pass 循环、
日志解析已实现，但在本环境只跑到"如实报告未编译"这一支。该题 `status=partial` 即为实情。

## 队列观察

十题全部 `queued`，无 changelog 异常。worker 队列积压（最早一批已超 27 小时），
评分在 worker 侧执行，客户端无法加速。
