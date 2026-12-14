"""Self-test: a unified series verifies; eight wrong outcomes must fail.

  * an off-palette paint             -> palette_open
  * a non-series font                -> font_open
  * a stroke width outside the set   -> stroke_open
  * a removed element                -> content_changed
  * a changed label                  -> content_changed (labels)
  * an unmapped object class         -> asset_unresolved
  * a differing style hash           -> style_id_mismatch
  * a missing PNG preview            -> preview_missing
"""
from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "examples"))
sys.dont_write_bytecode = True

import make_demo_case        # noqa: E402
import svgtools               # noqa: E402
import verify as verify_mod  # noqa: E402


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="figstyle-selftest-"))
    case_dir = work / "case"
    out_dir = work / "out"
    make_demo_case.build(case_dir)
    subprocess.run([sys.executable, str(ROOT / "src" / "run_case.py"),
                    "--input", str(case_dir), "--output", str(out_dir)],
                   check=True, capture_output=True, text=True, env={
                       **__import__("os").environ, "PYTHONDONTWRITEBYTECODE": "1"})

    state = json.loads((out_dir / "figures_state.json").read_text(encoding="utf-8"))
    style, assets, figures = state["style"], state["assets"], state["figures"]

    clean = verify_mod.verify(figures, style, assets, out_dir)

    failures: list[str] = []

    def check(condition: bool, message: str) -> None:
        if not condition:
            failures.append(message)

    print(f"figures={len(figures)} checks={clean['checks']}")
    check(clean["status"] == "pass", f"clean series should verify, got {clean['status']}")
    for name, value in clean["checks"].items():
        check(value, f"clean run check failed: {name}")

    def tampered_verify(mutate_svg=None, mutate_figures=None) -> list[str]:
        workdir = Path(tempfile.mkdtemp(prefix="figstyle-tamper-"))
        figs = copy.deepcopy(figures)
        if mutate_svg:
            for fig in figs:
                src = Path(fig["svg_path"])
                dst = workdir / src.name
                text = src.read_text(encoding="utf-8")
                dst.write_text(mutate_svg(text), encoding="utf-8")
                fig["svg_path"] = str(dst)
        if mutate_figures:
            mutate_figures(figs)
        return sorted(verify_mod.verify(figs, style, assets, out_dir)["counts"]["by_kind"])

    kinds = tampered_verify(lambda t: t.replace('fill="#0072b2"', 'fill="#ff00ff"', 1))
    print(f"tamper(colour)   -> {kinds}")
    check("palette_open" in kinds, "an off-palette colour must be caught")

    kinds = tampered_verify(lambda t: t.replace(style["fonts"]["family"], "Arial", 1))
    print(f"tamper(font)     -> {kinds}")
    check("font_open" in kinds, "a non-series font must be caught")

    kinds = tampered_verify(lambda t: t.replace('stroke-width="2"', 'stroke-width="5"', 1))
    print(f"tamper(stroke)   -> {kinds}")
    check("stroke_open" in kinds, "a stroke outside the set must be caught")

    def drop_element(text: str) -> str:
        return re.sub(r"<rect[^>]*/>", "", text, count=1)
    kinds = tampered_verify(drop_element)
    print(f"tamper(element)  -> {kinds}")
    check("content_changed" in kinds, "a removed element must be caught")

    kinds = tampered_verify(lambda t: t.replace(">Sample<", ">Samples<", 1))
    print(f"tamper(label)    -> {kinds}")
    check("content_changed" in kinds, "a changed label must be caught")

    kinds = tampered_verify(lambda t: t.replace('data-class="process"', 'data-class="unknown_class"', 1)
                            if 'data-class=' in t else t.replace("<rect ", '<rect data-class="unknown_class" ', 1))
    print(f"tamper(asset)    -> {kinds}")
    check("asset_unresolved" in kinds, "an unmapped class must be caught")

    kinds = tampered_verify(lambda t: re.sub(r'data-style-hash="[^"]+"', 'data-style-hash="000"', t, count=1))
    print(f"tamper(style id) -> {kinds}")
    check("style_id_mismatch" in kinds, "a differing style hash must be caught")

    def drop_png(figs):
        figs[0]["png_path"] = str(Path(figs[0]["png_path"]).with_name("missing.png"))
    kinds = tampered_verify(mutate_figures=drop_png)
    print(f"tamper(preview)  -> {kinds}")
    check("preview_missing" in kinds, "a missing preview must be caught")

    print()
    if failures:
        print("SELFTEST FAILED")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("SELFTEST PASSED: unified series verifies, eight wrong outcomes are caught")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
