# SUBMISSION — mwrite

## 好任务

方法与实验章节要写全步骤、设置、参数、数据集、对照与重复次数，同时不得发明数字或漏报缺口。现有做法常把材料里的数字写错、把"未报告"写成默认值，且缺少逐句来源。本 Skill 以"章节 + 参数表 + 句级来源"为核心，解决"写得全、写得对、回得去"。

## 好作品

输入 `/input`（实验材料：配置、日志、代码、数据集说明、草稿 + case.json），调用 `python3 run_case.py --input /input --output /app/output`。流程：`harvest.py` 从材料抽取数值/参数与行号；`params.py` 生成参数表（取值、单位、作用域、来源、一致性）；`elements.py` 按六类要素判定"已报告/未报告"并生成 `gaps.json`（逐条转成给作者的问题）；`draft.py` 写 `section.md`，每个数值后带 `〔文件:行〕`，并在材料缺失处写"材料未报告 X"；`verify.py` 检查是否出现材料外数字、引用是否可解析、冲突是否被报出；`result.json` 按契约输出并附 uncertainty。

产出（均在 `/app/output`）：见 `README.md` 的产出表；`result.json` 含 `case_id`、`status`、按 `case.json` 的 `output_contract` 组织的字段、`outputs`、`unresolved_fields` 与 `uncertainty`。

## 好效果

本地演示与 `tools/selftest.py`：正确草稿通过校验，3 类篡改（发明数字、破坏引用、隐藏冲突）被拦下。所有数字可回溯到来源行，未报告项显式进入 gaps 并要求作者确认。


### 说明与边界

- 固定案例由平台提供，本包不含预制答案或正式测试结果；`examples/` 仅为接口演示，示例输出均标注为示例。
- 本地 `tools/selftest.py` 用于验证"正确样本通过、错误/篡改样本被抓"，它不是与基础 Agent 的对照实验；平台固定案例上的基础 Agent 对照与增益以平台评测为准，本文件不虚构该数据。
- 运行依赖见 `environment/resources.yaml` 与 `requirements.txt`，全部脚本为纯文本、可离线审阅。
