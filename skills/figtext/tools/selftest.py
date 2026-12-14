"""Self-test: a correct figure verifies; eight wrong outcomes must be caught.

  * a changed non-text element    -> graphics_changed
  * an edited non-target label    -> non_target_text_changed
  * a wrong target label          -> target_text_wrong
  * the old wrong string left in  -> old_text_left
  * en-only mode with Chinese     -> language_wrong
  * two labels moved onto each other -> text_overlap
  * a font size below the floor   -> font_too_small
  * a line wider than allowed     -> line_too_long
"""
from __future__ import annotations

import copy
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "examples"))
sys.dont_write_bytecode = True

import caseio                    # noqa: E402
import make_demo_case            # noqa: E402
import run_case                  # noqa: E402
import svgtext                   # noqa: E402
import verify as verify_mod      # noqa: E402


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="figtext-selftest-"))
    case_dir = work / "case"
    out_dir = work / "out"
    make_demo_case.build(case_dir)
    subprocess.run([sys.executable, str(ROOT / "src" / "run_case.py"),
                    "--input", str(case_dir), "--output", str(out_dir)],
                   check=True, capture_output=True, text=True, env={
                       **__import__("os").environ, "PYTHONDONTWRITEBYTECODE": "1"})

    case = caseio.load_case(case_dir)
    labels = caseio.labels_from(case)
    mode = caseio.language_mode(case, labels)
    font = caseio.font_spec(case)
    before = (case_dir / "fig1.svg").read_text(encoding="utf-8")
    after = (out_dir / "figures" / "fig1.svg").read_text(encoding="utf-8")
    label_check = json.loads((out_dir / "label_check.json").read_text(encoding="utf-8"))
    viewbox = run_case.svgtools_viewbox(svgtext.parse(before))

    by_id = {label["id"]: label for label in labels}
    applied = []
    for row in label_check:
        if row["status"] != "replaced":
            continue
        applied.append({"label": by_id[row["id"]], "old_raw": by_id[row["id"]].get("old"),
                        "lines": row["lines"], "font_size": row["font_size"],
                        "max_width": row.get("max_width")})

    failures: list[str] = []

    def check(condition: bool, message: str) -> None:
        if not condition:
            failures.append(message)

    clean = verify_mod.verify(before, after, labels, mode, font, applied, viewbox)
    print(f"mode={mode} labels={len(labels)} checks={clean['checks']}")
    check(clean["status"] == "pass", f"clean figure should verify, got {clean['status']}")
    for name, value in clean["checks"].items():
        check(value, f"clean run check failed: {name}")

    def tamper(new_after=None, new_mode=None, new_applied=None) -> list[str]:
        result = verify_mod.verify(
            before, new_after or after, labels, new_mode or mode, font,
            new_applied or applied, viewbox)
        return sorted(result["counts"]["by_kind"])

    kinds = tamper(after.replace('stroke="#4a78a8"', 'stroke="#ff0000"', 1))
    print(f"tamper(graphics) -> {kinds}")
    check("graphics_changed" in kinds, "a changed shape must be caught")

    kinds = tamper(after.replace("Note: schematic only", "Note: edited"))
    print(f"tamper(other)    -> {kinds}")
    check("non_target_text_changed" in kinds, "a changed non-target label must be caught")

    kinds = tamper(after.replace("酪氨酸", "酪氨", 1))
    print(f"tamper(target)   -> {kinds}")
    check("target_text_wrong" in kinds, "a wrong target label must be caught")

    kinds = tamper(after.replace("Note: schematic only", "Tyrosin"))
    print(f"tamper(old)      -> {kinds}")
    check("old_text_left" in kinds, "a leftover old string must be caught")

    kinds = tamper(new_mode="en")
    print(f"tamper(language) -> {kinds}")
    check("language_wrong" in kinds, "Chinese in an en-only output must be caught")

    root = svgtext.parse(after)
    records = svgtext.text_records(root)
    target = [r for r in records if r["text"] != "Note: schematic only"]
    if len(target) >= 2:
        target[1]["element"].set("x", str(target[0]["x"]))
        target[1]["element"].set("y", str(target[0]["y"]))
    for span in root.iter():
        if svgtext.local(span.tag) == "tspan" and span.get("x"):
            pass
    moved = svgtext.serialize(root)
    kinds = tamper(moved)
    print(f"tamper(overlap)  -> {kinds}")
    check("text_overlap" in kinds, "overlapping labels must be caught")

    kinds = tamper(after.replace('font-size="14"', 'font-size="3"', 1))
    print(f"tamper(font)     -> {kinds}")
    check("font_too_small" in kinds, "a too-small font must be caught")

    narrow = copy.deepcopy(applied)
    for item in narrow:
        item["max_width"] = 10.0
    kinds = tamper(new_applied=narrow)
    print(f"tamper(width)    -> {kinds}")
    check("line_too_long" in kinds, "an over-wide line must be caught")

    print()
    if failures:
        print("SELFTEST FAILED")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("SELFTEST PASSED: correct figure verifies, eight wrong outcomes are caught")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
