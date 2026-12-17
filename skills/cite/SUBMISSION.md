# SUBMISSION — cite

## 好任务

稿件投稿或改稿时，引用编号错位、文献重复、正文—文献表不对应、样式不统一是高频问题，手工核对成本高且易漏。本 Skill 端到端解析正文引用与文献表，完成去重、重排编号、更新正文与文末表，并给出双向一致性核验与待确认项。

## 好作品

输入 `/input`（稿件 + 文献库/文献表 + case.json），调用 `python3 run_case.py --input /input --output /app/output`。流程：`parse.py` 解析正文引用标记、行号与所在句子，以及文献表条目；`refs.py` 规范化元数据与样式；`renumber.py` 做去重合并（判据与依据写入 `merges.json`，歧义进"待作者确认"）、按新顺序重排编号并更新正文与文末表；`verify.py` 检查正文—文献表双向一致、编号连续、样式一致、元数据完整、引用挂位可疑项；`result.json` 按契约输出并附 uncertainty。

产出（均在 `/app/output`）：见 `README.md` 的产出表；`result.json` 含 `case_id`、`status`、按 `case.json` 的 `output_contract` 组织的字段、`outputs`、`unresolved_fields` 与 `uncertainty`。

## 好效果

本地演示与 `tools/selftest.py`：能报出故障并应用修复，5 类篡改（编号断号、正文—文献表不一致、重复条目、样式错误、依据缺失）被拦下；合并/歧义/编号映射均有记录，可人工复核。


### 说明与边界

- 固定案例由平台提供，本包不含预制答案或正式测试结果；`examples/` 仅为接口演示，示例输出均标注为示例。
- 本地 `tools/selftest.py` 用于验证"正确样本通过、错误/篡改样本被抓"，它不是与基础 Agent 的对照实验；平台固定案例上的基础 Agent 对照与增益以平台评测为准，本文件不虚构该数据。
- 运行依赖见 `environment/resources.yaml` 与 `requirements.txt`，全部脚本为纯文本、可离线审阅。
