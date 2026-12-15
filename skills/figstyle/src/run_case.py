"""Unify a series of scientific figures: one style, one asset map, every figure editable SVG.

    python3 src/run_case.py --input /input --output /app/output

Pipeline: read the case and its figures/assets -> derive or read the series style
(palette, font stack, two stroke widths, four text sizes) -> restyle every existing
SVG by rewriting attributes only -> draw new/replacement figures from their object
spec -> map each object class to an asset (supplied file or a registered vector
glyph) -> render PNG previews -> verify that no figure leaves the style and no label
or element moved -> export.

Outputs (text)
    figures/<id>.svg        editable figures in the series style
    figures/<id>.png        preview rendered from the SVG (if a renderer was available)
    style_config.json       the reusable style (palette roles, font, stroke, sizes, hash)
    assets_map.json         object class -> asset or glyph, reusable for new figures
    color_mapping.json      per figure: which old colour became which palette colour
    style_board.svg/png     the style sheet (swatches, type scale, glyphs)
    verification.json       palette/font/stroke closure, content preserved, assets resolved
    result.json             contract fields + status + uncertainty
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
import xml.etree.ElementTree as ET
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import generate as generate_mod   # noqa: E402
import render as render_mod       # noqa: E402
import style as style_mod         # noqa: E402
import svgtools                   # noqa: E402
import verify as verify_mod       # noqa: E402

FIELD_MAP = {
    "figures": "figures", "figs": "figures", "svgs": "figures", "figure_files": "figures",
    "style": "style_config", "style_config": "style_config", "style_rules": "style_config",
    "assets": "assets_map", "assets_map": "assets_map", "asset_map": "assets_map",
    "mapping": "assets_map", "material_map": "assets_map",
    "verification": "verification", "checks": "verification",
    "style_board": "style_board", "color_mapping": "color_mapping",
}
DEFAULT_FIELDS = ["figures", "style_config", "assets_map", "verification"]

FUZZY_HINTS = [
    (('figure', 'svg', 'restyle'), 'figures'),
    (('style', 'palette', 'font', 'config'), 'style_config'),
    (('asset', 'material'), 'assets_map'),
    (('verif', 'check', 'validate'), 'verification'),
    (('board', 'sheet'), 'style_board'),
    (('color', 'colour'), 'color_mapping'),
]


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


def discover_figures(case: dict, input_dir: Path) -> tuple[list[dict], dict[str, Path]]:
    """Return (figure specs, figure file map). Figure specs come from the case or the files."""
    specs: list[dict] = []
    files: dict[str, Path] = {}
    case_figures = list(case.get("figures") or case.get("figure_list") or [])
    for extra in ("new_figures", "add_figures", "replace_figures", "figures_to_add"):
        if isinstance(case.get(extra), list):
            case_figures.extend(case[extra])
    if isinstance(case_figures, dict):
        case_figures = [{"id": k, **v} if isinstance(v, dict) else {"id": k, "file": v}
                        for k, v in case_figures.items()]
    for entry in case_figures if isinstance(case_figures, list) else []:
        if not isinstance(entry, dict):
            continue
        fid = str(entry.get("id") or entry.get("figure_id") or entry.get("name") or f"fig{len(specs) + 1}")
        file_value = entry.get("file") or entry.get("svg") or entry.get("path")
        objects = entry.get("objects") or entry.get("nodes")
        if objects:
            specs.append({"id": fid, "kind": "generated", "spec": dict(entry)})
            continue
        if file_value:
            path = Path(file_value)
            if not path.is_absolute():
                path = input_dir / path
            if path.is_file():
                specs.append({"id": fid, "kind": "restyled", "source": path})
                files[fid] = path
                continue
        specs.append({"id": fid, "kind": "unresolved", "entry": entry})
    if not specs:
        for path in sorted(input_dir.rglob("*.svg")):
            low = path.as_posix().lower()
            if "/assets/" in low or "/asset/" in low or path.name.lower().startswith("asset"):
                continue
            fid = path.stem
            specs.append({"id": fid, "kind": "restyled", "source": path})
            files[fid] = path
    return specs, files


def tag_assets(svg_text: str, asset_classes: dict) -> str:
    """Tag elements whose class matches an object class with the asset id they use."""
    root = svgtools.parse(svg_text)
    for element in root.iter():
        raw = (element.get("data-class") or element.get("class") or "").strip()
        if not raw:
            continue
        for token in raw.split():
            item = asset_classes.get(token)
            if item:
                element.set("data-asset", str(item.get("asset_id") or token))
                break
    return svgtools.serialize(root)


def main() -> int:
    ap = argparse.ArgumentParser(description="Unify the style of a figure series.")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    args = ap.parse_args()

    input_dir = Path(args.input)
    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)
    fig_dir = out_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    logs: list[str] = []
    started = time.time()

    case = load_case(input_dir)
    log(f"input={input_dir} output={out_dir}", logs)

    specs, files = discover_figures(case, input_dir)
    figure_texts: dict[str, str] = {}
    for fid, path in files.items():
        try:
            figure_texts[fid] = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            log(f"cannot read {path}", logs)

    style = style_mod.load_style(case, figure_texts)
    assets = style_mod.build_assets(case, input_dir, figure_texts)
    for spec in specs:
        if spec["kind"] == "generated":
            for obj in (spec["spec"].get("objects") or spec["spec"].get("nodes") or []):
                cls = str(obj.get("class") or obj.get("type") or "default")
                if cls not in assets["classes"]:
                    assets["classes"][cls] = {
                        "class": cls, "asset_id": cls, "source": "glyph", "file": None,
                        "glyph": style_mod.GLYPHS.get(cls.lower(), "roundrect")}
    log(f"style {style['style_id']} hash={style['hash']} palette={len(style['palette'])} "
        f"font={style['fonts']['family']}", logs)

    figures: list[dict] = []
    color_mappings: dict[str, dict] = {}
    for spec in specs:
        fid = spec["id"]
        svg_path = fig_dir / f"{fid}.svg"
        png_path = fig_dir / f"{fid}.png"
        try:
            if spec["kind"] == "restyled":
                before_text = figure_texts.get(fid, "")
                before = svgtools.stats(before_text) if before_text else None
                restyled, color_map = svgtools.restyle(before_text, style)
                restyled = tag_assets(restyled, assets["classes"])
                svg_path.write_text(restyled, encoding="utf-8")
                color_mappings[fid] = color_map
                render_info = render_mod.to_png(svg_path, png_path, target_width=1200)
                figures.append({"id": fid, "kind": "restyled", "source": spec["source"].name,
                                "svg_path": str(svg_path), "png_path": str(png_path),
                                "input_stats": before, "render": render_info,
                                "colors_before": sorted((before or {}).get("fills", {}))})
            elif spec["kind"] == "generated":
                svg_text, info = generate_mod.new_figure(spec["spec"], style, assets)
                svg_text = tag_assets(svg_text, assets["classes"])
                svg_path.write_text(svg_text, encoding="utf-8")
                objects = spec["spec"].get("objects") or spec["spec"].get("nodes") or []
                labels = [str(o.get("label", o.get("id"))) for o in objects]
                if spec["spec"].get("title"):
                    labels.append(str(spec["spec"]["title"]))
                render_info = render_mod.to_png(svg_path, png_path, target_width=1200)
                figures.append({"id": fid, "kind": "generated", "source": "object-spec",
                                "svg_path": str(svg_path), "png_path": str(png_path),
                                "expected_nodes": len(objects), "expected_labels": labels,
                                "render": render_info})
            else:
                log(f"figure {fid}: neither a file nor an object spec was found", logs)
        except Exception:
            log(f"figure {fid} failed: {traceback.format_exc(limit=3)}", logs)
            figures.append({"id": fid, "kind": "failed", "svg_path": str(svg_path),
                            "png_path": str(png_path), "error": traceback.format_exc(limit=3)[:400]})

    # style sheet
    try:
        board = generate_mod.style_board(style, assets)
        (out_dir / "style_board.svg").write_text(board, encoding="utf-8")
        render_mod.to_png(out_dir / "style_board.svg", out_dir / "style_board.png",
                          target_width=1400)
    except Exception:
        log("style board failed: " + traceback.format_exc(limit=2), logs)

    verification = verify_mod.verify(figures, style, assets, out_dir)
    log(f"verification: {verification['status']} errors={verification['counts']['errors']}", logs)

    (out_dir / "figures_state.json").write_text(
        json.dumps({"figures": figures, "style": style, "assets": assets}, indent=2,
                   ensure_ascii=False), encoding="utf-8")

    (out_dir / "style_config.json").write_text(json.dumps(style, indent=2, ensure_ascii=False),
                                               encoding="utf-8")
    (out_dir / "assets_map.json").write_text(json.dumps(assets, indent=2, ensure_ascii=False),
                                             encoding="utf-8")
    (out_dir / "color_mapping.json").write_text(
        json.dumps(color_mappings, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "verification.json").write_text(
        json.dumps(verification, indent=2, ensure_ascii=False), encoding="utf-8")

    provenance = {
        "inputs": [{"figure": f["id"], "source": f.get("source"), "kind": f.get("kind"),
                    "render": f.get("render")} for f in figures],
        "style_hash": style["hash"], "style_id": style["style_id"],
        "palette": style["palette"], "font": style["fonts"]["family"],
        "assets": {k: v.get("source") for k, v in assets["classes"].items()},
        "python": sys.version.split()[0],
        "skill": "figstyle 1.0.0",
        "command": "python3 src/run_case.py --input <case> --output <out>",
    }
    (out_dir / "provenance.json").write_text(json.dumps(provenance, indent=2, ensure_ascii=False),
                                             encoding="utf-8")

    uncertainty = []
    unresolved = [s for s in specs if s["kind"] == "unresolved"]
    if unresolved:
        uncertainty.append({"kind": "unresolved_figures",
                            "detail": f"{len(unresolved)} 个图既没有文件也没有对象规格",
                            "ids": [s["id"] for s in unresolved]})
    failed = [f["id"] for f in figures if f.get("kind") == "failed"]
    if failed:
        uncertainty.append({"kind": "failed_figures", "detail": "处理失败的图", "ids": failed})
    no_preview = [f["id"] for f in figures if not (f.get("render") or {}).get("ok", False)]
    if no_preview:
        uncertainty.append({"kind": "previews_unavailable",
                            "detail": "这些图未能生成 PNG 预览（SVG 已产出）", "ids": no_preview})
    glyph_classes = [k for k, v in assets["classes"].items() if v.get("source") == "glyph"]
    if glyph_classes:
        uncertainty.append({"kind": "glyph_assets",
                            "detail": "以下 object class 未提供素材，使用内置矢量字形占位",
                            "classes": glyph_classes})
    if verification["counts"]["errors"]:
        uncertainty.append({"kind": "verification_errors",
                            "detail": f"{verification['counts']['errors']} 项校验未通过",
                            "by_kind": verification["counts"]["by_kind"]})

    values = {
        "figures": [{"id": f["id"], "kind": f["kind"], "svg": f"figures/{f['id']}.svg",
                     "png": f"figures/{f['id']}.png", "render": f.get("render")}
                    for f in figures],
        "style_config": style,
        "assets_map": assets,
        "verification": verification,
        "style_board": "style_board.svg",
        "color_mapping": color_mappings,
    }
    requested = contract_fields(case) or DEFAULT_FIELDS
    outputs: dict[str, object] = {}
    unresolved_fields: list[dict] = []
    for field in requested:
        key = FIELD_MAP.get(str(field).strip().lower())
        if key is None:
            low = str(field).strip().lower()
            for words, target in FUZZY_HINTS:
                if any(word in low for word in words):
                    key = target
                    break
        if key is None:
            outputs[field] = values
            unresolved_fields.append({"field": field, "reason": "no resolver for this field name",
                           "fallback": "all resolved values"})
            continue
        outputs[field] = values[key]

    status = "ok"
    if not figures or failed or unresolved:
        status = "partial"
    if verification["counts"]["errors"]:
        status = "partial"
    if not figures:
        status = "failed"

    result = {
        "case_id": case.get("case_id") or case.get("id"),
        "status": status,
        "style": {"style_id": style["style_id"], "hash": style["hash"],
                  "palette": [t["hex"] for t in style["palette"].values()],
                  "font": style["fonts"]["family"]},
        "outputs": outputs,
        "evidence": {
            "convention": "颜色/字体/描边只能取 style_config 的闭集；图元只改属性、不改标签；"
                          "每张图带 data-style-hash 证明用同一份样式",
            "figures": len(figures),
            "checks": verification["checks"],
            "color_mapping": color_mappings,
        },
        "uncertainty": uncertainty,
        "unresolved_fields": unresolved_fields,
        "quality": {"figures": len(figures), "palette": len(style["palette"]),
                    "assets": len(assets["classes"]),
                    "verification_status": verification["status"]},
        "artifacts": {
            "figures": "figures/", "style_config": "style_config.json",
            "assets_map": "assets_map.json", "color_mapping": "color_mapping.json",
            "style_board": "style_board.svg", "verification": "verification.json",
            "provenance": "provenance.json",
        },
        "run": {"command": "python3 src/run_case.py --input <case> --output <out>",
                "seconds": round(time.time() - started, 2)},
    }
    (out_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                         encoding="utf-8")
    log(f"done in {round(time.time() - started, 2)}s status={status}", logs)
    (out_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
