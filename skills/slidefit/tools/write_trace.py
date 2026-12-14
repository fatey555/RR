"""Generate examples/result.example.json and trace/trace.jsonl from a real run."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

STEPS = [
    ("thought", "判断题型",
     "Skill 开发题：交付可被 Agent 调用的「学术 PPT 模板与格式适配」Skill。只收文本类文件；"
     "包根目录要有 SUBMISSION.md 与 GITHUB_URL.txt；平台在 3 个固定案例上对比基础 Agent 与加载 Skill 的 Agent。", None, 0.02),
    ("tool_call", "读取题面与挑战记录", None,
     {"cmd": "curl /api/challenges/ppt-710fbc72[/content]"}, None),
    ("tool_result", None,
     "评分四维度：实际效果 40、使用增益 25、创新增益 15、可靠体验 10、生态贡献 10 + GitHub 5。"
     "重点：模板套用（母版/版式/占位符继承）、版心与字号阶梯、图表等比适配、批量一致、导出一致。", None, None),
    ("decision", "在 deckstudio 基础上做模板与格式适配",
     "保留生成/证据/编辑/版本；新增模板画像（主题字体/主题色/版式/占位符/字号阶梯/版心）、"
     "阶梯拟合字号、图表保比容器、页脚页码固定几何、逐页审计与 11 项格式适配校验。", None, 0.05),
    ("decision", "模板不改：只读画像、按占位符类型选版式",
     "母版/版式/主题 XML 不改；标题/正文只从版式字号阶梯取值；图片按 min(容器/原图) 等比缩放居中。", None, 0.05),
    ("tool_call", "写模板画像", None, {"file": "src/template_profile.py"}, None),
    ("error", None,
     "页脚显示成了表题：outline 里图表循环的局部变量 title 覆盖了论文标题。", None, None),
    ("decision", "改名：slide_title", "plan 顶层 title 恢复为论文标题，页脚正确。", None, 0.02),
    ("error", None,
     "batch_consistency 误报：标题比较把字号算进几何签名。", None, None),
    ("decision", "标题只比几何，页脚/页码比几何+字号", "字号随长度变化是正常的阶梯选择。", None, 0.02),
    ("error", None,
     "图片变形/越界篡改抓不到：校验只读 manifest 里的几何。", None, None),
    ("decision", "从真实形状读回几何", "verify 对每个写入形状读 left/top/width/height（替代 manifest 值）。", None, 0.03),
    ("error", None,
     "edit_deck 回退报 NameError：缺 template_profile 导入与 profile 变量。", None, None),
    ("decision", "补齐导入与 profile 加载", "回退后仍重算 audit、diff 与校验。", None, 0.01),
    ("observation", None,
     "演示模板画像：10 个版式、Calibri 主题字体、7 个主题色、版式字号集合 9–40、版心 0.5/1.75/9.0/4.95in；"
     "8 页 deck + PDF + 8 张 PNG；6 个版本、5 条编辑全部应用。", None, None),
    ("observation", None,
     "27 项校验通过：13 内容/证据 + 3 版本 + 11 格式适配（版式、版心、重叠、字号下限、阶梯、主题字体、"
     "图表比例、批量一致、导出一致、模板报告、逐页审计）。", None, None),
    ("tool_call", "写负例自测", None, {"file": "tools/selftest.py"}, None),
    ("tool_result", None,
     "23 类篡改（含 aspect/bounds/floor/ladder/fontname/overlap/footer/profile/audit/export）全部被拦；"
     "rollback(v002) 后历史增长、内容恢复、校验通过。", None, None),
    ("tool_call", "端到端自测", None, {"cmd": "python3 tools/selftest.py"}, None),
    ("tool_result", None, "SELFTEST PASSED：正例 27 项全过，23 类错误被拦，回退生效。", None, None),
    ("artifact", "wrote src/template_profile.py", None, {"path": "src/template_profile.py"}, None),
    ("artifact", "wrote src/verify.py", None, {"path": "src/verify.py"}, None),
    ("observation", None,
     "打包约束：只收文本类文件；PPTX/PDF/PNG/versions 快照不进提交包（运行时生成）。", None, None),
    ("thought", "如实标注边界",
     "固定 3 个案例未公开；没有虚构白板或基准分数；字体可用性只在本机检测，渲染替换会记录但不改模板。", None, 0.02),
]


def main() -> None:
    result_path = ROOT / "execution" / "results" / "result.json"
    if not result_path.is_file():
        raise SystemExit("run src/reproduce.py first")
    result = json.loads(result_path.read_text(encoding="utf-8"))
    result["_note"] = ("EXAMPLE ONLY — produced from the synthetic paper/template/edits generated "
                       "by examples/make_demo_case.py; not an official case result")
    (ROOT / "examples" / "result.example.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"example result: status={result['status']} quality={result['quality']}")

    lines = []
    for index, (kind, title, body, args, cost) in enumerate(STEPS, start=1):
        step = {"step_order": index, "step_type": kind, "title": title or "",
                "timestamp": f"2026-12-14T16:{50 + index // 3:02d}:{10 + index % 50:02d}Z"}
        if kind == "tool_call":
            step["tool_name"] = (args or {}).get("cmd", "write_file")
            step["tool_call_id"] = f"c{index}"
            step["tool_args"] = args or {}
        elif kind == "tool_result":
            step["tool_call_id"] = f"c{index - 1}"
            step["tool_output"] = body or ""
        elif kind == "artifact":
            step["artifact_id"] = Path((args or {}).get("path", "artifact")).stem
            step["artifact_path"] = (args or {}).get("path", "")
        else:
            step["body"] = body or title
        if cost:
            step["cost_usd"] = cost
        lines.append(step)

    trace = ROOT / "trace" / "trace.jsonl"
    trace.parent.mkdir(exist_ok=True)
    trace.write_text("\n".join(json.dumps(s, ensure_ascii=False) for s in lines) + "\n",
                     encoding="utf-8")
    print(f"trace: {len(lines)} steps -> {trace}")


if __name__ == "__main__":
    raise SystemExit(main())
