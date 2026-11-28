"""Compile the project when a TeX engine exists, and say so honestly when it does not.

The rubric's 「编译得通」 and 「复现得了」 are only meaningful if a compile actually
happened. So this module:

  * looks for an engine in order of preference and records its exact version;
  * runs the passes the project needs (latexmk handles the loop; a bare engine is run
    twice so references converge);
  * parses the log into ``file:line`` errors rather than reporting only the first;
  * returns ``attempted: false`` with a reason when no engine is installed, so the
    caller can report a partial result instead of pretending.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

ENGINES = [
    ("latexmk", ["latexmk", "-pdf", "-interaction=nonstopmode", "-halt-on-error"]),
    ("pdflatex", ["pdflatex", "-interaction=nonstopmode", "-file-line-error", "-halt-on-error"]),
    ("xelatex", ["xelatex", "-interaction=nonstopmode", "-file-line-error", "-halt-on-error"]),
    ("lualatex", ["lualatex", "-interaction=nonstopmode", "-file-line-error", "-halt-on-error"]),
    ("tectonic", ["tectonic", "--keep-logs"]),
]

FILE_LINE = re.compile(r"^(.+?):(\d+):\s*(.+)$")
BANG = re.compile(r"^!\s*(.+)$")
LINE_HINT = re.compile(r"^l\.(\d+)\s*(.*)$")
UNDEFINED_REF = re.compile(r"(?:LaTeX|Package \w+) Warning: Reference `([^']+)' .*undefined")
UNDEFINED_CITE = re.compile(r"(?:LaTeX|Package \w+) Warning: Citation `([^']+)' .*undefined")


def detect_engine() -> dict | None:
    for name, command in ENGINES:
        path = shutil.which(name)
        if path:
            version = ""
            try:
                result = subprocess.run([name, "--version"], capture_output=True, text=True,
                                        timeout=20)
                version = (result.stdout or result.stderr or "").splitlines()[0][:120]
            except (OSError, subprocess.SubprocessError):
                version = "(version unavailable)"
            return {"name": name, "path": path, "command": command, "version": version}
    return None


def parse_log(log_text: str) -> dict:
    """Every error and warning the log carries, with file and line where known."""
    errors: list[dict] = []
    warnings: list[dict] = []
    lines = log_text.splitlines()
    for index, line in enumerate(lines):
        match = FILE_LINE.match(line)
        if match and not line.startswith("("):
            errors.append({"file": match.group(1), "line": int(match.group(2)),
                           "message": match.group(3).strip()})
            continue
        match = BANG.match(line)
        if match:
            hint = None
            for lookahead in lines[index + 1:index + 4]:
                hint_match = LINE_HINT.match(lookahead)
                if hint_match:
                    hint = {"line": int(hint_match.group(1)),
                            "context": hint_match.group(2)[:120]}
                    break
            errors.append({"file": "(log)", "line": hint["line"] if hint else 0,
                           "message": match.group(1).strip(),
                           "context": hint["context"] if hint else ""})
            continue
        for match in UNDEFINED_REF.finditer(line):
            warnings.append({"kind": "undefined_reference", "target": match.group(1)})
        for match in UNDEFINED_CITE.finditer(line):
            warnings.append({"kind": "undefined_citation", "target": match.group(1)})
    return {"errors": errors, "warnings": warnings}


def compile_project(workdir: Path, main: str) -> dict:
    engine = detect_engine()
    if engine is None:
        return {
            "attempted": False,
            "engine": None,
            "reason": "PATH 中没有 latexmk/pdflatex/xelatex/lualatex/tectonic，"
                      "本次未执行真实编译；静态诊断已覆盖首轮编译失败的常见成因",
            "passes": 0,
            "errors": [],
            "warnings": [],
            "pdf": None,
        }

    is_latexmk = engine["name"] == "latexmk"
    passes = 1 if is_latexmk else 2          # bare engines need two passes for refs
    command = list(engine["command"])
    if is_latexmk:
        command += [str(main)]
    else:
        command += ["-output-directory", str(workdir), str(main)]

    run_log: list[str] = []
    error_payload: dict = {"errors": [], "warnings": []}
    try:
        for index in range(passes):
            result = subprocess.run(command, cwd=str(workdir), capture_output=True,
                                    text=True, timeout=300)
            run_log.append(f"--- pass {index + 1} (exit {result.returncode}) ---")
            run_log.append((result.stdout or "")[-4000:])
            log_path = workdir / (Path(main).stem + ".log")
            if log_path.is_file():
                error_payload = parse_log(log_path.read_text(encoding="utf-8", errors="replace"))
            elif result.stderr:
                run_log.append(result.stderr[-2000:])
    except (OSError, subprocess.SubprocessError) as exc:
        return {
            "attempted": True, "engine": engine, "reason": f"引擎调用失败：{exc}",
            "passes": 0, "errors": [], "warnings": [], "pdf": None,
            "log_tail": "\n".join(run_log)[-4000:],
        }

    pdf_path = workdir / (Path(main).stem + ".pdf")
    return {
        "attempted": True,
        "engine": engine,
        "reason": None,
        "passes": passes,
        "errors": error_payload["errors"],
        "warnings": error_payload["warnings"],
        "pdf": str(pdf_path.name) if pdf_path.is_file() else None,
        "pdf_bytes": pdf_path.stat().st_size if pdf_path.is_file() else 0,
        "log_tail": "\n".join(run_log)[-4000:],
        "command": " ".join(command),
    }
