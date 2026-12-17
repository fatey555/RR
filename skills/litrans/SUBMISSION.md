# SUBMISSION — litrans

## 好任务

科研论文翻译常见问题是术语前后不一致、长文分段后上下文断裂、公式/引用/编号在译文中损坏、译文与原文段落无法对齐核验。本 Skill 把"确定性切段→术语锁定→逐段翻译→对齐与合规核验"拆成可复跑的两步流程。

## 好作品

输入 `/input`（论文 PDF + 可选术语表/译文 + case.json），调用 `python3 run_case.py --input /input --output /app/output [--translations 译文.json]`。第一步 `prepare`：`parse_pdf.py` 解析段落/页码/bbox/章节，`units.py` 生成 `units.json`（含受保护 token：公式、引用、编号）与 `WORK-ORDER.md`；第二步：填好译文后重跑，`glossary.py` 强制术语表合规，`assemble.py` 输出逐段对照（`bilingual`/`translation_units` 等）与 `glossary.tsv`，`verify.py` 校验单位对齐、术语合规、受保护 token 未损坏、漏译与多余译文。

产出（均在 `/app/output`）：见 `README.md` 的产出表；`result.json` 含 `case_id`、`status`、按 `case.json` 的 `output_contract` 组织的字段、`outputs`、`unresolved_fields` 与 `uncertainty`。

## 好效果

本地演示与 `tools/selftest.py`：正确译文样例通过校验，缺陷样例中 4 类问题（术语违规、对齐缺失、受保护 token 被改、漏译）被检出。术语与受保护 token 的一致性不依赖模型自觉，而是脚本硬校验。


### 说明与边界

- 固定案例由平台提供，本包不含预制答案或正式测试结果；`examples/` 仅为接口演示，示例输出均标注为示例。
- 本地 `tools/selftest.py` 用于验证"正确样本通过、错误/篡改样本被抓"，它不是与基础 Agent 的对照实验；平台固定案例上的基础 Agent 对照与增益以平台评测为准，本文件不虚构该数据。
- 运行依赖见 `environment/resources.yaml` 与 `requirements.txt`，全部脚本为纯文本、可离线审阅。
