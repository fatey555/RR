# SUBMISSION — latex

## 好任务

真实科研稿件在模板与 TeX 发行版下经常编译失败，报错往往只停在第一条、根因跨文件；修复还容易悄悄改变公式、表格或模板必填项。本 Skill 把"一次报出全部问题→只做低风险修复→可验证地编译→如实报告"做成可复用流程，解决"编译得通、改得对、复现得了"三个高频痛点。

## 好作品

输入 `/input`（.tex 工程 + case.json），调用 `python3 run_case.py --input /input --output /app/output`。流程：`texscan.py` 扫描全部源文件，输出带 file/line/kind/severity/root_cause 的 `diagnostics.json`；`repair.py` 只修不可能修错的项（如缺 \end{document}、明显语法笔误），并生成 `repairs.json`（含 before/after/理由与\"刻意没改\"清单）；`build.py` 在引擎存在时按轮次编译，记录引擎、版本、命令与日志解析，写 `build.json`；`verify.py` 检查诊断完整性、修复有效性、内容丢失与\"编译声明诚实性\"；`result.json` 按 `case.json` 的 output_contract 输出并附 uncertainty。引擎缺失时明确标注未编译，不假装编译通过。

产出（均在 `/app/output`）：见 `README.md` 的产出表；`result.json` 含 `case_id`、`status`、按 `case.json` 的 `output_contract` 组织的字段、`outputs`、`unresolved_fields` 与 `uncertainty`。

## 好效果

本地演示与 `tools/selftest.py`：正确修复结果通过校验，5 类"不诚实/错误结果"（如声称已编译、丢失内容、假修复）被拦下。诊断一次报全、修复带理由、每个结论可回溯到文件行，显著降低"只看第一条报错反复试错"的成本。


### 说明与边界

- 固定案例由平台提供，本包不含预制答案或正式测试结果；`examples/` 仅为接口演示，示例输出均标注为示例。
- 本地 `tools/selftest.py` 用于验证"正确样本通过、错误/篡改样本被抓"，它不是与基础 Agent 的对照实验；平台固定案例上的基础 Agent 对照与增益以平台评测为准，本文件不虚构该数据。
- 运行依赖见 `environment/resources.yaml` 与 `requirements.txt`，全部脚本为纯文本、可离线审阅。
