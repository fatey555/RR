"""Generate examples/result.example.json and trace/trace.jsonl from a real run."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

STEPS = [
    ("thought", "判断题型",
     "Skill 开发题：交付可被 Agent 调用的「学术 PPT 生成与编辑」Skill。只收文本类文件；"
     "包根目录要有 SUBMISSION.md 与 GITHUB_URL.txt；平台在 3 个固定案例上对比基础 Agent 与加载 Skill 的 Agent。", None, 0.02),
    ("tool_call", "读取题面与挑战记录", None,
     {"cmd": "curl /api/challenges/ppt-6ad93034[/content]"}, None),
    ("tool_result", None,
     "评分维度：实际效果 40、使用增益 25、创新增益 15、可靠体验 10、生态贡献 10 + GitHub 5。"
     "强调生成 + 编辑 + 版本可比对/可回退 + 逐页 diff + 运行日志。", None, None),
    ("decision", "在 paperdeck 基础上做生成 + 编辑 + 版本",
     "保留生成/证据映射/模板/渲染/13 项校验；新增编辑引擎（抽取式 compress/expand/audience/language/title）、"
     "版本快照 versions/vNNN、changes.jsonl、diff.md、--rollback、--list。", None, 0.05),
    ("decision", "抽取式编辑，不编造不改写",
     "压缩=保留前 N 条原句；扩写=从该页来源章节取下一句原文（排除标题行）；"
     "换受众只改标题页副标题；换语言只改标题与备注，要点保持论文原文（不翻译）。", None, 0.05),
    ("tool_call", "写版本与编辑模块", None, {"file": "src/versions.py"}, None),
    ("error", None,
     "版本校验 diff_consistent 报 4 条：diff.md 在 verify 之后才写。", None, None),
    ("decision", "先写 diff 再校验", "run_case 与 edit_deck.finalize 都调换顺序。", None, 0.02),
    ("error", None,
     "编辑指令 JSON 读不出来：Windows 下 Set-Content 带 BOM。", None, None),
    ("decision", "读取用 utf-8-sig", "edit_deck/verify_output 的 _read 改用 utf-8-sig。", None, 0.01),
    ("error", None,
     "扩写把论文标题行「Synergistic… A. Researcher」当成句子补进了要点。", None, None),
    ("decision", "扩写限定章节并排除标题",
     "source_pages.json 保存 sections；扩写从该页来源所在 section 取句，排除标题片段。", None, 0.03),
    ("observation", None,
     "演示：3 页合成论文 + 模板 + 5 条编辑 → 6 版本（v001..v006），5 条编辑全部应用"
     "（compress/expand/audience/set_title/一句话指令）。", None, None),
    ("observation", None,
     "独立编辑 x1（compress slide 6）→ v007 校验通过；--rollback v002 → v008，slide2 要点恢复为 1 条。", None, None),
    ("decision", "校验从真实文件读回",
     "目标文字、字号从 PPTX 对应形状读；证据引用核对到声称的那一页；版本校验比较当前文件与最新快照、"
     "changes 日志、diff 与 v001→当前的差异。", None, 0.04),
    ("tool_call", "写负例自测", None, {"file": "tools/selftest.py"}, None),
    ("tool_result", None,
     "tamper(number/figref/notes/repeat/slides/title/theme/evidence/render/font/snapshot/editlog/diff) "
     "全部被拦；rollback(v002) 后历史增长、内容恢复、校验通过。", None, None),
    ("tool_call", "端到端自测", None, {"cmd": "python3 tools/selftest.py"}, None),
    ("tool_result", None, "SELFTEST PASSED：正例 16 项全过，13 类错误被拦，回退生效。", None, None),
    ("artifact", "wrote src/edits.py", None, {"path": "src/edits.py"}, None),
    ("artifact", "wrote src/versions.py", None, {"path": "src/versions.py"}, None),
    ("observation", None,
     "打包约束：只收文本类文件；PPTX/PDF/PNG/versions 快照不进提交包（运行时生成）。", None, None),
    ("thought", "如实标注边界",
     "固定 3 个案例未公开；没有虚构白板或基准分数；编辑是抽取式，不重写不翻译。", None, 0.02),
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
                "timestamp": f"2026-12-14T16:{40 + index // 3:02d}:{10 + index % 50:02d}Z"}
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
