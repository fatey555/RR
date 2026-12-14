"""Export a matplotlib artwork to a technical specification and check the real file.

    python3 src/export_artwork.py <requirements.json> <figure_script.py> <output_dir>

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
    "readable": "readable", "content": "content",
    "readability": "readable", "readability": "readable",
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


def find_case(requirements_path: Path) -> dict:
    for candidate in (requirements_path.parent / "case.json",
                      requirements_path.parent.parent / "case.json",
                      Path("case.json")):
        if candidate.is_file():
            try:
                return json.loads(candidate.read_text(encoding="utf-8-sig"))
            except json.JSONDecodeError:
                continue
    return {}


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


def run(requirements_path: Path, figure_script: Path, out_dir: Path) -> int:
    raw = req_mod.load(requirements_path)
    case = find_case(requirements_path)
    req = req_mod.normalize(raw, figure_name=figure_script.stem)
    case_id = (raw.get("case_id") or raw.get("id") or case.get("case_id")
               or case.get("id") or requirements_path.stem)
    out_dir.mkdir(parents=True, exist_ok=True)

    log(f"case={case_id} format={req['format']} file={req['file_name']} "
        f"size={req['width_in']}x{req['height_in']}in dpi={req['dpi']}")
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
              "content": {c["name"]: c for c in report.get("checks", []) if c["name"] == "content"}}
    requested = contract_fields(case) or DEFAULT_FIELDS
    outputs: dict = {}
    unresolved_fields: list[dict] = []
    for field in requested:
        key = FIELD_MAP.get(str(field).strip().lower())
        if key is None:
            outputs[field] = None
            unresolved_fields.append({"field": field, "reason": "no resolver for this field name"})
            continue
        outputs[field] = values[key]

    artifacts = {"preflight": "preflight.json", "result": "result.json"}
    if (out_dir / req["file_name"]).is_file():
        artifacts["export"] = req["file_name"]
    result = {
        "case_id": case_id,
        "status": status,
        "format": report.get("format"),
        "preflight": {"all_pass": report.get("all_pass"),
                      "checks": {c["name"]: c["pass"] for c in report.get("checks", [])},
                      "file": report.get("file")},
        "outputs": outputs,
        "evidence": {
            "convention": "preflight.json 的 required/measured/pass 全部来自对导出文件的重新读取；"
                          "checks 里的 method 写明讀取方式",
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
        "run": {"command": "python3 src/export_artwork.py <requirements.json> "
                           "<figure_script.py> <output_dir>",
                "generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds")},
    }
    (out_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                         encoding="utf-8")
    log(f"all_pass={report.get('all_pass')} status={status} "
        f"checks={len(report.get('checks', []))}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Export a matplotlib figure to a spec and preflight it.")
    ap.add_argument("requirements", help="requirements.json")
    ap.add_argument("figure_script", help="python file defining make_figure()")
    ap.add_argument("output_dir", help="directory for the exported file, preflight.json, result.json")
    args = ap.parse_args()
    return run(Path(args.requirements), Path(args.figure_script), Path(args.output_dir))


if __name__ == "__main__":
    raise SystemExit(main())
