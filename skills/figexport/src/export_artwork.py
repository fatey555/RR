"""Export a matplotlib artwork to a technical specification and check the real file.

    python3 export_artwork.py <requirements.json> <figure_script.py> <output_dir>
    python3 export_artwork.py --input /input --output /app/output     (auto-discover)
    python3 export_artwork.py                                        (auto-discover, /app/output)

The script loads the case's ``make_figure()``, applies the requested physical size,
font, line width and transparency, writes the requested format (TIFF / PDF / EPS /
PNG), then **re-opens the written file** and measures it. ``preflight.json`` is built
only from those measurements; ``result.json`` records the contract fields, the
export settings and any limitation.

Nothing is claimed that was not read from the file: where a format cannot expose a
fact (fonts in a raster, text in an EPS), the report says so and marks it unverified.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
import traceback
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import matplotlib  # noqa: E402

matplotlib.use("Agg")

import exporter                # noqa: E402
import measure as measure_mod  # noqa: E402
import preflight as preflight_mod  # noqa: E402
import requirements as req_mod     # noqa: E402

FIELD_MAP = {
    "file": "file", "files": "file", "output": "file", "artwork": "file", "figure": "file",
    "export": "file", "preflight": "preflight", "preflight.json": "preflight",
    "checks": "preflight", "report": "preflight",
    "readable": "readable", "content": "content", "readability": "readable",
}
DEFAULT_FIELDS = ["file", "preflight"]


def log(message: str) -> None:
    print(f"[{datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S')}] {message}")


def contract_fields(case: dict) -> list[str]:
    contract = case.get("output_contract")
    if not contract:
        return []
    if isinstance(contract, dict):
        fields = contract.get("fields") or contract.get("required") or []
    elif isinstance(contract, list):
        fields = contract
    else:
        fields = []
    if isinstance(fields, dict):
        return list(fields)
    return [f if isinstance(f, str) else f.get("name", "") for f in fields if f]


def _candidate_case_files(requirements_path: Path | None) -> list[Path]:
    out: list[Path] = []
    env = os.environ.get("CASE_JSON")
    if env:
        out.append(Path(env))
    out.append(Path("/input/case.json"))
    out.append(Path("/app/work/case.json"))
    out.append(Path("/app/case.json"))
    out.append(Path("case.json"))
    if requirements_path is not None:
        out.append(requirements_path.parent / "case.json")
        out.append(requirements_path.parent.parent / "case.json")
        for folder in (requirements_path.parent, requirements_path.parent.parent):
            if folder.is_dir():
                out.extend(sorted(folder.glob("*/case.json")))
    return out


def find_case(requirements_path: Path | None) -> dict:
    for candidate in _candidate_case_files(requirements_path):
        if candidate.is_file():
            try:
                return json.loads(candidate.read_text(encoding="utf-8-sig"))
            except json.JSONDecodeError:
                continue
    return {}


def _discover(input_dir: Path) -> tuple[Path | None, Path | None]:
    """Find the requirement JSON and the figure script when not passed explicitly."""
    requirements = None
    figure_script = None
    if not input_dir.is_dir():
        return None, None
    for path in sorted(input_dir.rglob("*.json")):
        if path.name == "case.json":
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except Exception:
            continue
        if isinstance(data, dict) and any(k in data for k in ("file_name", "format", "dpi",
                                                             "file_name_", "output_format")):
            requirements = path
            break
    for path in sorted(input_dir.rglob("*.py")):
        try:
            text = path.read_text(encoding="utf-8-sig", errors="ignore")
        except Exception:
            continue
        if "def make_figure" in text:
            figure_script = path
            break
    # case.json may name the files explicitly
    case = find_case(requirements) or {}
    for key in ("requirements", "requirement", "requirement_file", "requirements_file",
                "requirements_json", "spec", "spec_file", "config_json"):
        value = case.get(key)
        if isinstance(value, str):
            candidate = input_dir / value
            if candidate.is_file():
                requirements = candidate
                break
    for key in ("figure_script", "figure", "script", "plot_script", "figure_file"):
        value = case.get(key)
        if isinstance(value, str):
            candidate = input_dir / value
            if candidate.is_file():
                figure_script = candidate
                break
    return requirements, figure_script


def model_facts(figure) -> dict:
    """What the figure itself can tell us (used where the format has no such table)."""
    from matplotlib.font_manager import findfont, FontProperties
    from matplotlib.text import Text
    families: list[str] = []
    widths: set[float] = set()
    for artist in figure.findobj(Text):
        try:
            family = artist.get_fontfamily()
        except Exception:
            continue
        for name in family if isinstance(family, (list, tuple)) else [family]:
            if name and name not in families:
                families.append(str(name))
    resolved: list[str] = []
    for name in families:
        try:
            path = findfont(FontProperties(family=[name]), fallback_to_default=False)
            from matplotlib.font_manager import get_font
            resolved.append(get_font(path).family_name)
        except Exception:
            resolved.append(name)
    for artist in figure.findobj():
        if hasattr(artist, "get_linewidth"):
            try:
                width = float(artist.get_linewidth())
            except Exception:
                continue
            if width > 0:
                widths.add(round(width, 4))
    return {"fonts": sorted(set(resolved)), "requested_fonts": families,
            "line_widths": sorted(widths)}


def _resolve_field(field: str) -> str | None:
    low = str(field).strip().lower()
    if low in FIELD_MAP:
        return FIELD_MAP[low]
    if any(word in low for word in ("preflight", "check", "verif", "audit", "required")):
        return "preflight"
    if any(word in low for word in ("file", "figure", "export", "image", "output", "artwork")):
        return "file"
    if any(word in low for word in ("read", "open")):
        return "readable"
    if any(word in low for word in ("content", "complete", "layout")):
        return "content"
    return None


def run(requirements_path: Path, figure_script: Path, out_dir: Path) -> int:
    raw_loaded = req_mod.load(requirements_path)
    raw = req_mod.unwrap(raw_loaded)
    case = find_case(requirements_path)
    req = req_mod.normalize(raw, figure_name=figure_script.stem)
    case_id = (raw.get("case_id") or raw.get("id") or case.get("case_id")
               or case.get("id") or requirements_path.stem)
    out_dir.mkdir(parents=True, exist_ok=True)

    log(f"case={case_id} format={req['format']} file={req['file_name']} "
        f"size={req['width_in']}x{req['height_in']}in dpi={req['dpi']} out={out_dir}")
    log(f"requirements used={req['used_keys']} unrecognized={req['unrecognized']}")

    status = "ok"
    uncertainty: list[dict] = []
    export_info: dict = {}
    try:
        figure = exporter.load_figure(figure_script)
        changes = exporter.apply_requirements(figure, req)
        layout = exporter.layout_report(figure)
        expected = exporter.drawn_texts(figure)
        model = model_facts(figure)
        log(f"applied changes={changes}")
        path = exporter.save_figure(figure, req, out_dir)
        export_info = {"path": str(path), "changes": changes,
                       "settings": {"dpi": req.get("dpi"), "compression": req.get("compression"),
                                    "transparent": req.get("transparent"),
                                    "embed_fonts": req.get("embed_fonts", True),
                                    "pdf.fonttype": int(matplotlib.rcParams["pdf.fonttype"]),
                                    "ps.fonttype": int(matplotlib.rcParams["ps.fonttype"])}}
        facts = measure_mod.measure(path)
        report = preflight_mod.build(raw, req, facts, layout, model, expected, path)
        (out_dir / "preflight.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

        # honesty: report where the file could not answer and rely on the model
        if not report["all_pass"]:
            failed = [c["name"] for c in report["checks"] if not c["pass"]]
            uncertainty.append({"kind": "preflight_failed_checks",
                                "detail": "以下检查未通过：" + ", ".join(failed)})
        for check in report["checks"]:
            if check["note"] and ("not_applicable" in str(check["measured"])
                                  or "无法" in check["note"] or "未回读" in check["note"]
                                  or "不支持" in check["note"]):
                uncertainty.append({"kind": "format_limitation",
                                    "detail": f"{check['name']}: {check['note']}"})
        if req["unrecognized"]:
            uncertainty.append({"kind": "unrecognized_requirements",
                                "detail": "要求文件中以下字段未被本 Skill 识别，未验证："
                                + ", ".join(req["unrecognized"])})
        if not layout.get("overflow_any", False):
            uncertainty.append({"kind": "text_presence_scope",
                                "detail": "文字存在性的回读范围见 content 检查的 method："
                                          "PDF 可回读；TIFF/EPS 仅校验布局溢出"})
        if facts.get("readable") is False:
            uncertainty.append({"kind": "unreadable_file", "detail": "导出文件未能被读取"})
            status = "failed"
        elif not report["all_pass"]:
            status = "partial"
    except Exception:
        truck = traceback.format_exc(limit=6)
        log("export failed:\n" + truck)
        facts = {"exists": False, "readable": False, "format": None, "bytes": None,
                 "errors": [truck]}
        report = {"preflight_version": "1.0", "file": req.get("file_name"),
                  "format": req.get("format"), "checks": [], "metrics": {},
                  "required": {}, "measured": {}, "pass": {}, "all_pass": False,
                  "readable": False, "error": truck}
        (out_dir / "preflight.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        status = "failed"
        uncertainty.append({"kind": "export_failed", "detail": truck[-400:]})

    file_info = {"name": req["file_name"], "path": req["file_name"],
                 "format": report.get("format"), "exists": facts.get("exists"),
                 "bytes": facts.get("bytes"), "readable": facts.get("readable"),
                 "fields": req_mod.describe(req)}
    values = {"file": file_info, "preflight": report,
              "readable": {"readable": facts.get("readable"), "method": facts.get("method")},
              "content": {c["name"]: c for c in report.get("checks", [])
                          if c["name"] == "content"}}
    requested = contract_fields(case) or DEFAULT_FIELDS
    outputs: dict = {}
    unresolved_fields: list[dict] = []
    for field in requested:
        key = _resolve_field(field)
        if key is None:
            # never leave a mandatory field null: give the preflight report and say so
            outputs[field] = report
            unresolved_fields.append({"field": field, "reason": "no resolver for this field name",
                                      "fallback": "preflight report"})
            continue
        outputs[field] = values[key]

    artifacts = {"preflight": "preflight.json", "result": "result.json"}
    if (out_dir / req["file_name"]).is_file():
        artifacts["export"] = req["file_name"]
    result = {
        "case_id": case_id,
        "status": status,
        "format": report.get("format"),
        "all_pass": report.get("all_pass"),
        "file": file_info,
        "preflight": {"all_pass": report.get("all_pass"),
                      "checks": {c["name"]: c["pass"] for c in report.get("checks", [])},
                      "file": report.get("file")},
        "preflight_report": report,
        "checks": {c["name"]: c["pass"] for c in report.get("checks", [])},
        "outputs": outputs,
        "evidence": {
            "convention": "preflight.json 的 required/measured/pass 全部来自对导出文件的重新读取；"
                          "checks 里的 method 写明读取方式",
            "measured": report.get("measured"),
            "all_pass": report.get("all_pass"),
            "export": export_info,
        },
        "uncertainty": uncertainty,
        "unresolved_fields": unresolved_fields,
        "quality": {"checks": len(report.get("checks", [])),
                    "failed": [c["name"] for c in report.get("checks", []) if not c["pass"]],
                    "all_pass": report.get("all_pass")},
        "artifacts": artifacts,
        "run": {"command": "python3 export_artwork.py <requirements.json> "
                           "<figure_script.py> <output_dir>",
                "output_dir": str(out_dir),
                "skill_version": "1.2.0",
                "schema_keys": sorted(raw_loaded) if isinstance(raw_loaded, dict) else "list",
                "generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds")},
    }
    (out_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                         encoding="utf-8")
    log(f"all_pass={report.get('all_pass')} status={status} "
        f"checks={len(report.get('checks', []))}")
    return 0


def _pick_paths(args) -> tuple[Path, Path, Path]:
    """Accept the documented 3 arguments, flags, or nothing (discover under /input)."""
    requirements = args.requirements or args.requirements_flag
    figure = args.figure_script or args.figure_flag
    output = args.output_dir or args.out_flag or args.output or "/app/output"
    input_dir = Path(args.input or "/input")

    # one argument that is a directory: input_dir [output_dir]
    positional = [p for p in (args.requirements, args.figure_script, args.output_dir) if p]
    if len(positional) == 1 and Path(positional[0]).is_dir():
        input_dir = Path(positional[0])
        requirements, figure = None, None
        positional = []
    elif len(positional) == 2 and Path(positional[0]).is_dir() \
            and not Path(positional[1]).is_dir():
        input_dir = Path(positional[0])
        output = positional[1]
        requirements, figure = None, None
        positional = []

    # swapped order (figure script first) is tolerated
    if requirements and figure and str(requirements).endswith(".py") \
            and str(figure).endswith(".json"):
        requirements, figure = figure, requirements

    if not requirements or not figure:
        discovered_req, discovered_fig = _discover(input_dir)
        requirements = requirements or (discovered_req and str(discovered_req))
        figure = figure or (discovered_fig and str(discovered_fig))
    if not requirements or not figure:
        raise SystemExit(
            "usage: python3 export_artwork.py <requirements.json> <figure_script.py> "
            "<output_dir>\n"
            "could not find the requirement JSON / figure script under " + str(input_dir))
    return Path(requirements), Path(figure), Path(output)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Export a matplotlib figure to a spec and preflight it.")
    ap.add_argument("requirements", nargs="?")
    ap.add_argument("figure_script", nargs="?")
    ap.add_argument("output_dir", nargs="?")
    ap.add_argument("--requirements", dest="requirements_flag")
    ap.add_argument("--figure", "--figure-script", dest="figure_flag")
    ap.add_argument("--out", "--output-dir", dest="out_flag")
    ap.add_argument("--input", "--input-dir", dest="input")
    ap.add_argument("--output", dest="output")
    args = ap.parse_args(argv)
    requirements, figure, output = _pick_paths(args)
    try:
        return run(requirements, figure, output)
    except SystemExit:
        raise
    except Exception:
        truck = traceback.format_exc(limit=6)
        log("fatal:\n" + truck)
        # last-resort report so the harness always finds deliverables in the output dir
        output.mkdir(parents=True, exist_ok=True)
        result = {"case_id": _case_id(requirements), "status": "failed", "error": truck,
                  "artifacts": {"result": "result.json"}}
        (output / "result.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        return 0


def _case_id(requirements: Path | None) -> str:
    try:
        case = find_case(requirements)
        if case.get("case_id") or case.get("id"):
            return str(case.get("case_id") or case.get("id"))
    except Exception:
        pass
    return requirements.stem if requirements else "unknown"


if __name__ == "__main__":
    raise SystemExit(main())
