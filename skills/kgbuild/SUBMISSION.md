# SUBMISSION — kgbuild

## 好任务

把论文语料变成可查询知识图谱的难点是：实体必须对应原文真实出现的科研对象、关系方向与适用条件正确、别名要归一、每个节点/边能回到原文位置、且支持基本查询。本 Skill 输出带证据位置与对齐决策的图谱，并对"未解析端点"如实记录。

## 好作品

输入 `/input`（论文段落 JSON/语料与材料 + case.json），调用 `python3 run_case.py --input /input --output /app/output`。流程：`corpus.py` 载入语料与材料；`extract.py` 从原文抽取实体与关系（不凭常识补全）；`align.py` 做别名归一与对齐决策（如作者、机构、数据集、指标同一性）并保留决策依据；`graph.py` 生成 `graph.json`（节点、边、对齐决策、未解析端点、统计）与 `graph.md`；`query.py` 执行 case 中要求的查询并输出 `queries.json`（答案、证据、无法确定项）；`verify.py` 做引文逐字核验、覆盖与不变量检查。

产出（均在 `/app/output`）：见 `README.md` 的产出表；`result.json` 含 `case_id`、`status`、按 `case.json` 的 `output_contract` 组织的字段、`outputs`、`unresolved_fields` 与 `uncertainty`。

## 好效果

本地演示与 `tools/selftest.py`：正确图谱通过校验，3 类篡改（证据引文被改、断开的端点被隐藏、覆盖不全）被拦下。每条边/节点带位置约定，未解析项显式列出而不是静默丢弃。


### 说明与边界

- 固定案例由平台提供，本包不含预制答案或正式测试结果；`examples/` 仅为接口演示，示例输出均标注为示例。
- 本地 `tools/selftest.py` 用于验证"正确样本通过、错误/篡改样本被抓"，它不是与基础 Agent 的对照实验；平台固定案例上的基础 Agent 对照与增益以平台评测为准，本文件不虚构该数据。
- 运行依赖见 `environment/resources.yaml` 与 `requirements.txt`，全部脚本为纯文本、可离线审阅。
