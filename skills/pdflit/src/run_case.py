"""One-shot runner: case directory in, result.json out.

    python run_case.py --input /input --output /app/output

The whole parse happens in this single process, which is what keeps the run
inside a small request budget: the agent calls this once instead of walking the
document through a series of model turns.

Writes:
    <output>/result.json      contract fields + evidence + status
    <output>/document.json    full document model (every block with page+bbox)
    <output>/tables/<id>.md   one Markdown file per recovered table
    <output>/run.log          what was read and what was produced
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

import contract  # noqa: E402
import parse_pdf  # noqa: E402


def log(message: str, sink: list[str]) -> None:
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
    line = f"[{stamp}] {message}"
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


def main() -> int:
    ap = argparse.ArgumentParser(description="Run the pdf paper parse skill on one case.")
    ap.add_argument("--input", default="/input", help="case directory holding case.json and the PDF")
    ap.add_argument("--output", default="/app/output", help="where result.json and artifacts go")
    ap.add_argument("--pdf", default=None, help="override the PDF path")
    ap.add_argument("--no-ocr", action="store_true", help="disable the OCR fallback")
    ap.add_argument("--max-pages", type=int, default=None)
    args = ap.parse_args()

    input_dir = Path(args.input)
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    log_lines: list[str] = []
    started = time.time()

    case = load_case(input_dir)
    log(f"input={input_dir} output={output_dir}", log_lines)
    log(f"case keys: {sorted(case)[:12] if case else 'none'}", log_lines)

    pdf = Path(args.pdf) if args.pdf else contract.detect_pdf([input_dir], case)
    if pdf is None:
        result = {
            "case_id": case.get("case_id") or case.get("id"),
            "status": "failed",
            "reason": "no PDF found in the input directory and the case declares none",
            "outputs": {},
            "evidence": {},
            "uncertainty": [{"kind": "missing_input", "detail": "no readable PDF was supplied"}],
        }
        (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        (output_dir / "run.log").write_text("\n".join(log_lines) + "\n", encoding="utf-8")
        log("FAILED: no PDF found", log_lines)
        return 2

    log(f"pdf={pdf} ({pdf.stat().st_size} bytes)", log_lines)

    artifacts = {"document_model": "document.json"}
    try:
        model = parse_pdf.parse(pdf, do_ocr=not args.no_ocr, max_pages=args.max_pages)
    except Exception:
        model = {
            "source": {"path": str(pdf), "filename": pdf.name},
            "status": "failed",
            "warnings": ["parser crashed", traceback.format_exc(limit=4)],
            "quality": {},
        }
        log("parser crashed; writing a failed result rather than a guess", log_lines)

    document_path = output_dir / "document.json"
    document_path.write_text(json.dumps(model, indent=2, ensure_ascii=False), encoding="utf-8")
    log(f"wrote {document_path.name} ({document_path.stat().st_size} bytes)", log_lines)

    tables_dir = output_dir / "tables"
    if model.get("tables"):
        tables_dir.mkdir(exist_ok=True)
        for table in model["tables"]:
            (tables_dir / f"{table['id']}.md").write_text(table["markdown"], encoding="utf-8")
        artifacts["tables_dir"] = "tables/"
        log(f"wrote {len(model['tables'])} table file(s) under tables/", log_lines)

    if model.get("status") == "ok" and model.get("blocks"):
        result = contract.build_result(case, model, artifacts)
    else:
        result = {
            "case_id": case.get("case_id") or case.get("id"),
            "status": "failed",
            "document": {"file": pdf.name, "path": str(pdf)},
            "outputs": {},
            "evidence": {},
            "uncertainty": [{"kind": "parse_failed", "detail": "; ".join(model.get("warnings", []))[:500]}],
            "artifacts": artifacts,
        }

    result.setdefault("run", {})
    result["run"] = {
        "command": "python src/run_case.py --input <case> --output <out>",
        "seconds": round(time.time() - started, 2),
        "parser": model.get("parser"),
        "ocr_enabled": not args.no_ocr,
    }

    result_path = output_dir / "result.json"
    result_path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    log(f"wrote {result_path.name}: status={result.get('status')}", log_lines)
    quality = model.get("quality", {})
    log(
        "quality: pages={pages} lines={lines_total} sections={sections} tables={tables} "
        "formulas={display_formulas} figures={figures}".format(
            pages=quality.get("pages"),
            lines_total=quality.get("lines_total"),
            sections=quality.get("sections"),
            tables=quality.get("tables"),
            display_formulas=quality.get("display_formulas"),
            figures=quality.get("figures"),
        ),
        log_lines,
    )
    log(f"done in {round(time.time() - started, 2)}s", log_lines)
    (output_dir / "run.log").write_text("\n".join(log_lines) + "\n", encoding="utf-8")
    return 0 if result.get("status") != "failed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
