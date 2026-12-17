# SUBMISSION — nanopub

## 好任务

论文结论要变成机器可读、可追溯的纳米出版物，核心难点是断言粒度（一条只含一个主张）、证据绑定（引文必须逐字可核验）、来源可追溯与序列化可用性。本 Skill 解析论文→拆断言→绑证据→导出 RDF 系列格式并自检。

## 好作品

输入 `/input`（论文 PDF + case.json），调用 `python3 run_case.py --input /input --output /app/output`。流程：`parse_pdf.py` 解析论文文本与位置；`claims.py` 抽取结论并拆成原子断言（一条一主张），保留来源页码/位置；`nanopub.py` 组装纳米出版物（断言/证据/来源/图名），导出 `nanopubs.jsonl` 与 N-Quads/TriG 等；`verify.py` 校验原子性（一句一主张）、证据引文逐字匹配、可追溯性（页码/位置存在）、序列化可解析；`result.json` 按契约输出并附 uncertainty。

产出（均在 `/app/output`）：见 `README.md` 的产出表；`result.json` 含 `case_id`、`status`、按 `case.json` 的 `output_contract` 组织的字段、`outputs`、`unresolved_fields` 与 `uncertainty`。

## 好效果

本地演示与 `tools/selftest.py`：正确纳米出版物通过校验，5 类篡改（复合断言、证据不匹配、来源缺失、序列化损坏、重复/空断言）被拦下。


### 说明与边界

- 固定案例由平台提供，本包不含预制答案或正式测试结果；`examples/` 仅为接口演示，示例输出均标注为示例。
- 本地 `tools/selftest.py` 用于验证"正确样本通过、错误/篡改样本被抓"，它不是与基础 Agent 的对照实验；平台固定案例上的基础 Agent 对照与增益以平台评测为准，本文件不虚构该数据。
- 运行依赖见 `environment/resources.yaml` 与 `requirements.txt`，全部脚本为纯文本、可离线审阅。
