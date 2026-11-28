# 玻尔科学空间 · 学术写作与阅读 Agent Skills

十个可被 Agent 调用的学术工作流 Skill，每个对应一项竞赛题目，在平台固定的 3 个案例上运行。

每个 Skill 都是独立、自包含的目录：`SKILL.md` 是入口，`src/` 是实际执行代码，
`environment/resources.yaml` 是资源清单，`tools/` 下是自测或对照工具。

## 十题一览

| # | 题目 | Skill 目录 | challenge id | attempt |
|---|---|---|---|---|
| 1 | 阅读01｜文献文档解析 | [`skills/pdflit`](skills/pdflit) | `product-arena-08-3027d350` | 122103 |
| 2 | 阅读03｜文献翻译 | [`skills/litrans`](skills/litrans) | `product-arena-01-5a9928c1` | 122105 |
| 3 | 阅读15｜文献知识图谱构建 | [`skills/kgbuild`](skills/kgbuild) | `product-arena-10-760d1a0b` | 122106 |
| 4 | 写作09｜方法与实验章节写作 | [`skills/mwrite`](skills/mwrite) | `product-arena-05-64faa4a2` | 122140 |
| 5 | 阅读10｜文献总结与结构化笔记 | [`skills/notecard`](skills/notecard) | `product-arena-06-6d8cf72b` | 122170 |
| 6 | 阅读14｜Nanopublication | [`skills/nanopub`](skills/nanopub) | `product-arena-09-0e8befd4` | 122298 |
| 7 | 写作02｜学术语言润色 | [`skills/polish`](skills/polish) | `product-arena-02-7051d92d` | 122324 |
| 8 | 写作04｜参考文献与引用管理 | [`skills/cite`](skills/cite) | `product-arena-03-429cc14d` | 122386 |
| 9 | 写作08｜引言与相关工作写作 | [`skills/intro`](skills/intro) | `product-arena-04-4b82ad21` | 122473 |
| 10 | 写作13｜LaTeX 写作与编译 | [`skills/latex`](skills/latex) | `product-arena-07-865de7e4` | 122546 |

## 共同设计原则

这十个 Skill 面对的是同一类风险：**自动产出看起来完整，但结论、数字、引用被悄悄改动**。
所以每个 Skill 都遵循同一条做法——

**把「不该变的东西」变成机器可判定的检查，而不是写在提示词里的自觉。**

| Skill | 不变的是 | 靠什么保证 |
|---|---|---|
| `pdflit` | 原文内容与位置 | 版面解析 + 表格/公式/OCR 的定位记录 |
| `litrans` | 单位边界与术语 | `⟦KIND⟨n⟩⟧` 占位符 + 术语表强制 |
| `kgbuild` | 每个三元组的出处 | 每节点/边绑定原文引文与位置 |
| `mwrite` | 事实只来自材料 | `〔file:line〕` 引用 + 虚构数字检查 |
| `notecard` | 引文逐字 | 锚点解析 + 逐字校验 |
| `nanopub` | 断言粒度与证据 | 受控谓词 + 最小证据片段 |
| `polish` | **限定强度** | 论断画像守卫，改变强度即拒绝 |
| `cite` | 引用与条目双向一致 | 双向枚举 + 合并依据 |
| `intro` | 转述逐字 | 他人工作引用原句，须为摘要子串 |
| `latex` | 正文与结构 | 修复后重扫比对 + 内容丢失检查 |

九个 Skill 提供 `tools/selftest.py`，都做两件事：**正面结果通过**，并且**篡改被拦下**。
（`pdflit` 例外：它的对照工具是 `tools/eval_compare.py`，用于与参考解析结果比对。）
只测一半会漏掉真实故障——只会说"通过"的校验器等于没有校验器。

## 使用方式

```bash
cd skills/<name>
python3 src/run_case.py --input /path/to/case --output /path/to/out
python3 tools/selftest.py          # 负例自测
python3 src/reproduce.py           # 从零复现演示数字
```

依赖：**仅 Python 3.10+ 标准库**（`pdflit` 及其复用者需要 PyMuPDF）。
各 Skill 的 `README.md` 写明输入输出、方法、限制与失败处理。

## 关于运行时产物

仓库中**不含**任何预生成的答案或正式案例结果。演示案例由 `examples/make_demo_*.py`
现场生成，运行时产物写入 `/app/output`。这不是省略，是题面要求：不能用预制答案代替实际运行。

## 已知局限

各 Skill 的 `README.md` 都有「已知限制」一节，逐条写明做不到什么。几处共同的：

- 规则驱动、高精度：宁可少产出，不产出无法核对的内容；
- 不做外部网络核验（DOI 真实性、文献是否存在）；
- `latex` 的真实编译需要运行环境装有 TeX 引擎，本仓库的开发环境没有，故该路径未端到端验证。

## 许可

未附许可文件。如需开源，请自行选择（MIT / Apache-2.0 / CC BY 4.0 等）后再发布。
