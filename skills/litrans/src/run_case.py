"""Run the translation skill on one case.

Two modes, deliberately:

  prepare   (no translations supplied) — parse the PDF, build numbered units with
            page/bbox evidence, extract and write the glossary, and emit
            ``units.json`` as the work order plus a ``status: "needs_translation"``
            result. An agent then translates the units.
  finish    (translations supplied) — join the translations by ``unit_id``,
            enforce the locked glossary, run the machine checks, and write the
            bilingual deliverable plus ``result.json``.

Splitting it this way keeps one process invocation from depending on the model,
and makes a partial run an honest, resumable artifact instead of a failure.

    python run_case.py --input /input --output /app/output
    python run_case.py --input /input --output /app/output --translations t.json
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import assemble            # noqa: E402
import glossary as gl      # noqa: E402
import parse_pdf           # noqa: E402
import units as units_mod  # noqa: E402
import verify as verify_mod  # noqa: E402

WORK_ORDER = """# 翻译工作单（由 run_case.py 生成）

本文件只是给执行翻译的 Agent 的说明，不是答案。

## 步骤

1. 读 `units.json`。每个 unit 有 `unit_id`、`page`、`bbox`、`section`、`source`、`protected`。
2. **翻译 `protected` 字段，不要翻译 `source`**：`protected` 里的 `⟦CIT1⟧` / `⟦NUM2⟧` / `⟦REF1⟧`
   是占位符，代表文献引用、数字、图表公式编号；它们必须原样保留在译文里。
3. 先读 `glossary.tsv`，给每个术语确定译名并填进第二列。`glossary.tsv` 会被强制执行：
   只要某 unit 原文出现该术语，译文就必须包含锁定译名，否则 `verification.json` 报
   `glossary_term_not_used`。
4. 把译文写成 `{"units": {"u0000": "...", "u0001": "...", ...}}` 的 JSON。
5. 重新运行：
   `python src/run_case.py --input <case> --output <out> --translations <translations.json>`

## 硬性要求

- 每个 `unit_id` 都要有译文，不能漏、不能多、不能重排。
- 占位符数量必须与原文一致（漏一个 `⟦NUM1⟧` 就是错误，不是建议）。
- 译文里不要保留未替换的占位符以外的英文原文段落。
"""


def log(message: str, sink: list[str]) -> None:
    line = f"[{time.strftime('%Y-%m-%dT%H:%M:%S')}] {message}"
    print(line)
    sink.append(line)


def load_case(input_dir: Path) -> dict:
    for name in ("case.json", "input.json", "task.json"):
        path = input_dir / name
        if path.is_file():
            try:
                return json.loads(path.read_text(encoding="utf-8-sig"))
            except json.JSONDecodeError as exc:
                return {"_case_error": f"{name} is not valid JSON: {exc}"}
    return {}


def find_pdf(input_dir: Path, case: dict) -> Path | None:
    if case:
        for value in _walk(case):
            if isinstance(value, str) and value.lower().endswith(".pdf"):
                for candidate in (input_dir / value, input_dir / Path(value).name):
                    if candidate.is_file():
                        return candidate
    pdfs = sorted(input_dir.rglob("*.pdf")) if input_dir.is_dir() else []
    return pdfs[0] if pdfs else None


def _walk(node):
    if isinstance(node, dict):
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)
    else:
        yield node


def load_translations(path: Path | None) -> dict[str, str]:
    if path is None or not Path(path).is_file():
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if isinstance(data, dict) and "units" in data and isinstance(data["units"], dict):
        return {str(k): str(v) for k, v in data["units"].items()}
    if isinstance(data, dict):
        return {str(k): str(v) for k, v in data.items() if isinstance(v, str)}
    if isinstance(data, list):
        out = {}
        for row in data:
            if isinstance(row, dict):
                uid = row.get("unit_id") or row.get("id")
                if uid:
                    out[str(uid)] = str(row.get("target") or row.get("translation") or "")
        return out
    return {}


def main() -> int:
    ap = argparse.ArgumentParser(description="Run the literature translation skill on one case.")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--pdf", default=None)
    ap.add_argument("--translations", default=None)
    ap.add_argument("--glossary", default=None)
    ap.add_argument("--target-lang", default="zh")
    ap.add_argument("--no-ocr", action="store_true")
    ap.add_argument("--max-pages", type=int, default=None)
    ap.add_argument("--tables", action="store_true", help="also recover table geometry (slower)")
    args = ap.parse_args()

    input_dir = Path(args.input)
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    logs: list[str] = []
    started = time.time()

    case = load_case(input_dir)
    log(f"input={input_dir} output={output_dir} target_lang={args.target_lang}", logs)
    log(f"case keys: {sorted(case)[:10] if case else 'none'}", logs)

    pdf = Path(args.pdf) if args.pdf else find_pdf(input_dir, case)
    if pdf is None:
        (output_dir / "result.json").write_text(json.dumps({
            "case_id": case.get("case_id") or case.get("id"),
            "status": "failed",
            "reason": "no PDF found in the input directory and the case declares none",
            "outputs": {}, "evidence": {}, "uncertainty": [
                {"kind": "missing_input", "detail": "no readable PDF was supplied"}],
        }, indent=2, ensure_ascii=False), encoding="utf-8")
        (output_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
        log("FAILED: no PDF found", logs)
        return 2

    log(f"pdf={pdf} ({pdf.stat().st_size} bytes)", logs)
    try:
        model = parse_pdf.parse(pdf, do_ocr=not args.no_ocr, max_pages=args.max_pages,
                                tables=args.tables)
    except Exception:
        model = {"source": {"path": str(pdf), "filename": pdf.name}, "status": "failed",
                 "warnings": ["parser crashed", traceback.format_exc(limit=4)], "quality": {},
                 "blocks": [], "sections": []}
        log("parser crashed; writing a failed result rather than a guess", logs)

    if model.get("status") != "ok" or not model.get("blocks"):
        result = {
            "case_id": case.get("case_id") or case.get("id"),
            "status": "failed",
            "document": {"file": pdf.name, "path": str(pdf)},
            "outputs": {}, "evidence": {},
            "uncertainty": [{"kind": "parse_failed",
                             "detail": "; ".join(model.get("warnings", []))[:600]}],
        }
        (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                                encoding="utf-8")
        (output_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
        return 1

    units = units_mod.build_units(model)
    stats = units_mod.unit_stats(units)
    log(f"units={stats['units']} words={stats['words']} "
        f"protected_tokens={stats['protected_tokens']} pages={stats['pages_covered']}", logs)

    candidates = gl.extract_candidates(units)
    supplied = gl.load_glossary(
        Path(args.glossary) if args.glossary else _first_existing(
            input_dir / "glossary.tsv", input_dir / "glossary.json", input_dir / "termbase.tsv")
    )
    termbase = gl.merge(candidates, supplied)
    log(f"glossary: {len(termbase)} entries ({sum(1 for g in termbase if g.get('target'))} locked, "
        f"{len(supplied)} supplied)", logs)

    (output_dir / "units.json").write_text(json.dumps({
        "target_language": args.target_lang,
        "document": model.get("source"),
        "stats": stats,
        "units": units,
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    (output_dir / "glossary.tsv").write_text(gl.to_tsv(termbase), encoding="utf-8")
    (output_dir / "WORK-ORDER.md").write_text(WORK_ORDER, encoding="utf-8")
    log("wrote units.json, glossary.tsv, WORK-ORDER.md", logs)

    translations = load_translations(
        Path(args.translations) if args.translations else _first_existing(
            input_dir / "translations.json", output_dir / "translations.json")
    )

    artifacts: dict[str, str] = {
        "units": "units.json",
        "glossary_tsv": "glossary.tsv",
        "work_order": "WORK-ORDER.md",
        "document_model": "document.json",
    }
    (output_dir / "document.json").write_text(json.dumps(model, indent=2, ensure_ascii=False),
                                              encoding="utf-8")

    if not translations:
        result = assemble.build_result(case, model, units, {}, termbase, {
            "status": "needs_fix", "counts": {"errors": len(units), "review": 0},
            "needs_human_review": [], "glossary": {"compliance": 0.0},
        }, artifacts)
        result["status"] = "partial"
        result["next_step"] = ("translate units.json (keep every ⟦...⟧ placeholder), fill "
                               "glossary.tsv, then re-run with --translations <file>")
        (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                                encoding="utf-8")
        log("no translations supplied: wrote a resumable work order, status=partial", logs)
    else:
        glossary_report = gl.enforce(units, translations, termbase)
        verification = verify_mod.verify(units, translations, glossary_report)
        rows = assemble.alignment_rows(units, translations)
        artifacts.update(assemble.write_outputs(
            output_dir, rows, termbase, verification, units, translations,
            (model.get("metadata") or {}).get("title") or pdf.stem, args.target_lang))
        result = assemble.build_result(case, model, units, translations, termbase,
                                       verification, artifacts)
        (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                                encoding="utf-8")
        log(f"translated {len(translations)}/{len(units)} units; "
            f"glossary compliance={glossary_report['compliance']}; "
            f"verification={verification['status']} "
            f"(errors={verification['counts']['errors']}, review={verification['counts']['review']})", logs)

    result_payload = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
    result_payload["run"] = {
        "command": "python src/run_case.py --input <case> --output <out> [--translations <file>]",
        "seconds": round(time.time() - started, 2),
        "target_language": args.target_lang,
    }
    (output_dir / "result.json").write_text(json.dumps(result_payload, indent=2, ensure_ascii=False),
                                            encoding="utf-8")
    log(f"done in {round(time.time() - started, 2)}s status={result_payload.get('status')}", logs)
    (output_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
    return 0 if result_payload.get("status") != "failed" else 1


def _first_existing(*paths: Path) -> Path | None:
    for path in paths:
        if path and Path(path).is_file():
            return Path(path)
    return None


if __name__ == "__main__":
    raise SystemExit(main())
