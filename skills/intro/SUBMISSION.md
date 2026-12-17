# SUBMISSION — intro

## 好任务

引言与相关工作最怕"空转铺垫"、把相关工作写成流水账、把研究空白说成无依据的断言。本 Skill 基于本文材料 + 相关工作语料，按研究路线分组并横向比较结论/条件/局限，输出研究空白与贡献，并为每句保留证据或标为作者判断。

## 好作品

输入 `/input`（本文材料与相关论文语料 + case.json），调用 `python3 run_case.py --input /input --output /app/output`。流程：`materials.py` 读取本文标题/方法/结果/贡献等证据字段；`group.py` 按路线分组语料，输出 `groups.json`（每组含各工作的结论、条件、局限）；`write.py` 写 `introduction.md`（背景 / 相关工作 / 研究空白 / 贡献）；`claims.json` 逐句标注证据（语料片段、本文材料字段或"作者判断"）；`coverage.json` 列出语料中哪些被引用、哪些未用；`verify.py` 检查引用是否存在、逐字断言、研究空白是否有依据、贡献与结果是否对应、是否有空转铺垫。

产出（均在 `/app/output`）：见 `README.md` 的产出表；`result.json` 含 `case_id`、`status`、按 `case.json` 的 `output_contract` 组织的字段、`outputs`、`unresolved_fields` 与 `uncertainty`。

## 好效果

本地演示与 `tools/selftest.py`：正确引言通过校验，5 类坏模式（无依据空白、漏引语料、贡献与结果不符、空转铺垫、引用不存在）被拦下。


### 说明与边界

- 固定案例由平台提供，本包不含预制答案或正式测试结果；`examples/` 仅为接口演示，示例输出均标注为示例。
- 本地 `tools/selftest.py` 用于验证"正确样本通过、错误/篡改样本被抓"，它不是与基础 Agent 的对照实验；平台固定案例上的基础 Agent 对照与增益以平台评测为准，本文件不虚构该数据。
- 运行依赖见 `environment/resources.yaml` 与 `requirements.txt`，全部脚本为纯文本、可离线审阅。
