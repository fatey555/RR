"""Self-test: a clean figure set must verify; eight wrong figures must fail.

  * a box statistic in the manifest that the data cannot reproduce -> panel_values_mismatch
  * an axis that excludes points it should show                    -> axis_does_not_cover_data
  * two series colours too close / no grayscale separation         -> palette_low_contrast
  * a font below the floor                                          -> font_too_small
  * dpi/px that does not match the file                             -> export_spec_mismatch
  * a caption without n                                             -> labels_missing
  * a pie chart for continuous data                                 -> chart_type_invalid
  * a missing PNG                                                   -> figure_file_broken

    python3 tools/selftest.py
"""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "examples"))
sys.dont_write_bytecode = True

import dataio              # noqa: E402
import make_demo_case      # noqa: E402
import verify as verify_mod  # noqa: E402


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="plotkit-selftest-"))
    case_dir = work / "case"
    out_dir = work / "out"
    make_demo_case.build(case_dir)

    subprocess.run([sys.executable, str(ROOT / "src" / "run_case.py"),
                    "--input", str(case_dir), "--output", str(out_dir)],
                   check=True, capture_output=True, text=True, env={
                       **__import__("os").environ, "PYTHONDONTWRITEBYTECODE": "1"})

    loaded = dataio.load_all(case_dir)
    manifest = json.loads((out_dir / "figure_manifest.json").read_text(encoding="utf-8"))
    clean = verify_mod.verify(manifest, loaded["datasets"], out_dir)

    failures: list[str] = []

    def check(condition: bool, message: str) -> None:
        if not condition:
            failures.append(message)

    print(f"figures={len(manifest)} checks={clean['checks']}")
    check(clean["status"] == "pass", f"clean figure set should verify, got {clean['status']}")
    for name, value in clean["checks"].items():
        check(value, f"clean run check failed: {name}")

    def tampered_verify(mutate) -> list[str]:
        copy_manifest = copy.deepcopy(manifest)
        mutate(copy_manifest)
        report = verify_mod.verify(copy_manifest, loaded["datasets"], out_dir)
        return sorted(report["counts"]["by_kind"])

    # 1. a box statistic the data cannot reproduce
    def heal_box(m):
        for fig in m:
            for panel in fig.get("panels", []):
                if panel["type"] == "boxplot":
                    group = next(iter(panel["stats"]))
                    panel["stats"][group]["median"] += 0.5
                    return
    kinds = tampered_verify(heal_box)
    print(f"tamper(value)     -> {kinds}")
    check("panel_values_mismatch" in kinds, "a wrong box statistic must be caught")

    # 2. axis excluding data
    def shrink_axis(m):
        for fig in m:
            for panel in fig.get("panels", []):
                if panel.get("axis", {}).get("ylim"):
                    panel["axis"]["ylim"] = [0, 0.0001]
                    return
    kinds = tampered_verify(shrink_axis)
    print(f"tamper(axis)      -> {kinds}")
    check("axis_does_not_cover_data" in kinds, "an axis excluding data must be caught")

    # 3. low-contrast palette
    def close_colours(m):
        for fig in m:
            if len(fig.get("palette", [])) > 1:
                fig["palette"][1]["hex"] = fig["palette"][0]["hex"]
                fig["contrast"]["min_delta_e"] = 0.0
                fig["contrast"]["min_gray_luminance_diff"] = 0.0
                return
    kinds = tampered_verify(close_colours)
    print(f"tamper(palette)   -> {kinds}")
    check("palette_low_contrast" in kinds, "a low-contrast palette must be caught")

    # 4. font below the floor
    def tiny_font(m):
        m[0]["font"]["min_pt"] = 4.0
    kinds = tampered_verify(tiny_font)
    print(f"tamper(font)      -> {kinds}")
    check("font_too_small" in kinds, "a too-small font must be caught")

    # 5. export spec / dpi
    def bad_dpi(m):
        m[0]["dpi"] = 72
    kinds = tampered_verify(bad_dpi)
    print(f"tamper(dpi)       -> {kinds}")
    check("export_spec_mismatch" in kinds, "a dpi below 300 must be caught")

    # 6. caption without n
    def no_n(m):
        m[0]["caption"] = "Figure without sample size."
    kinds = tampered_verify(no_n)
    print(f"tamper(caption)   -> {kinds}")
    check("labels_missing" in kinds, "a caption without n must be caught")

    # 7. invalid chart type
    def pie(m):
        m[0]["kind"] = "pie"
    kinds = tampered_verify(pie)
    print(f"tamper(charttype) -> {kinds}")
    check("chart_type_invalid" in kinds, "a pie chart for continuous data must be caught")

    # 8. missing PNG
    def missing_png(m):
        m[0]["files"]["png"] = "figures/does_not_exist.png"
    kinds = tampered_verify(missing_png)
    print(f"tamper(missingfile)-> {kinds}")
    check("figure_file_broken" in kinds, "a missing PNG must be caught")

    print()
    if failures:
        print("SELFTEST FAILED")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("SELFTEST PASSED: clean figures verify, eight wrong figures are caught")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
