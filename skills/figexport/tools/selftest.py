"""Self-test: a conforming export preflights clean; nine deviations must be caught.

  * preflight claims a dpi the file does not have   -> verify_consistency mismatch
  * requirement asks 300 dpi, file has 150          -> dpi check fails
  * truncated file                                  -> readable fails
  * RGB requirement, RGBA file                      -> color_mode fails
  * LZW requirement, uncompressed file              -> compression fails
  * file bigger than the limit                      -> file_size fails
  * unknown requirement field                       -> unrecognized check fails
  * a text placed outside the page                  -> content/overflow fails
  * a PDF missing an expected text                  -> content/missing fails
"""
from __future__ import annotations

import copy
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "examples"))
sys.dont_write_bytecode = True

import exporter              # noqa: E402
import make_demo_case        # noqa: E402
import measure as measure_mod  # noqa: E402
import preflight as pflt     # noqa: E402
import requirements as rq    # noqa: E402

CLIP_FIGURE = '''import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

def make_figure():
    fig, ax = plt.subplots(figsize=(3, 2))
    ax.plot([0, 1], [0, 1])
    fig.text(1.03, 0.5, "Clipped label outside the page")
    return fig
'''


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="figexport-selftest-"))
    case_dir = work / "case"
    make_demo_case.build(case_dir)
    failures: list[str] = []

    def check(condition: bool, message: str) -> None:
        if not condition:
            failures.append(message)

    def run_export(req_name: str, out_name: str) -> tuple[dict, dict, Path]:
        out = work / out_name
        subprocess.run([sys.executable, str(ROOT / "src" / "export_artwork.py"),
                        str(case_dir / req_name), str(case_dir / "figure.py"), str(out)],
                       check=True, capture_output=True, text=True, env={
                           **__import__("os").environ, "PYTHONDONTWRITEBYTECODE": "1"})
        preflight = json.loads((out / "preflight.json").read_text(encoding="utf-8"))
        raw = json.loads((case_dir / req_name).read_text(encoding="utf-8"))
        return preflight, raw, out

    pre_tiff, raw_tiff, out_tiff = run_export("requirements_tiff.json", "tiff")
    pre_pdf, raw_pdf, out_pdf = run_export("requirements_pdf.json", "pdf")
    pre_eps, raw_eps, out_eps = run_export("requirements_eps.json", "eps")
    print(f"tiff all_pass={pre_tiff['all_pass']} pdf all_pass={pre_pdf['all_pass']} "
          f"eps all_pass={pre_eps['all_pass']}")
    check(pre_tiff["all_pass"], "TIFF demo should preflight clean")
    check(pre_pdf["all_pass"], "PDF demo should preflight clean")
    check(pre_eps["all_pass"], "EPS demo should preflight clean")

    tiff_file = out_tiff / "Figure1.tiff"
    facts = measure_mod.measure(tiff_file)
    check(pflt.verify_consistency(pre_tiff, facts) == [], "clean preflight should be consistent")

    # 1. preflight's own number does not match the file
    fibbed = copy.deepcopy(pre_tiff)
    fibbed["metrics"]["dpi"]["measured"] = [600.0, 600.0]
    problems = pflt.verify_consistency(fibbed, facts)
    print(f"tamper(preflight dpi) -> {problems}")
    check(bool(problems), "a preflight number that differs from the file must be caught")

    # 2. requirement deviation: file has 150 dpi, requirement says 300
    from PIL import Image
    wrong_dpi = work / "dpi150.tiff"
    Image.open(tiff_file).save(wrong_dpi, dpi=(150, 150), compression="tiff_lzw")
    wrong_facts = measure_mod.measure(wrong_dpi)
    pre_wrong = pflt.build(raw_tiff, rq.normalize(raw_tiff), wrong_facts,
                           {"overflow_any": False},
                           {"fonts": ["DejaVu Sans"], "line_widths": [0.75]}, [], wrong_dpi)
    failed = [c["name"] for c in pre_wrong["checks"] if not c["pass"]]
    print(f"tamper(dpi=150) -> failed={failed}")
    check("dpi" in failed, "a dpi different from the requirement must fail")

    # 3. truncated file
    bad = work / "truncated.tiff"
    bad.write_bytes(tiff_file.read_bytes()[:60])
    bad_facts = measure_mod.measure(bad)
    print(f"tamper(truncated) -> readable={bad_facts['readable']} errors={bad_facts['errors'][:1]}")
    check(bad_facts["readable"] is False, "a truncated file must not be readable")

    # 4. colour mode: RGB requirement, RGBA file
    rgba = work / "rgba.tiff"
    Image.open(tiff_file).convert("RGBA").save(rgba, dpi=(300, 300), compression="tiff_lzw")
    rgba_facts = measure_mod.measure(rgba)
    req = rq.normalize(raw_tiff)
    pre_rgba = pflt.build(raw_tiff, req, rgba_facts, {"overflow_any": False},
                          {"fonts": ["DejaVu Sans"], "line_widths": [0.75]}, [], rgba)
    cm = [c for c in pre_rgba["checks"] if c["name"] == "color_mode"][0]
    print(f"tamper(RGBA) -> color_mode pass={cm['pass']} measured={cm['measured']}")
    check(cm["pass"] is False, "an RGBA file must fail an RGB requirement")

    # 5. compression: LZW requirement, uncompressed file
    raw_file = work / "raw.tiff"
    Image.open(tiff_file).save(raw_file, dpi=(300, 300), compression="raw")
    raw_facts = measure_mod.measure(raw_file)
    pre_raw = pflt.build(raw_tiff, req, raw_facts, {"overflow_any": False},
                         {"fonts": ["DejaVu Sans"], "line_widths": [0.75]}, [], raw_file)
    comp = [c for c in pre_raw["checks"] if c["name"] == "compression"][0]
    print(f"tamper(compression) -> pass={comp['pass']} measured={comp['measured']}")
    check(comp["pass"] is False, "an uncompressed file must fail an LZW requirement")

    # 6. file size over the limit
    tiny = copy.deepcopy(raw_tiff)
    tiny["max_file_mb"] = 0.01
    tiny_req = rq.normalize(tiny)
    pre_tiny = pflt.build(tiny, tiny_req, facts, {"overflow_any": False},
                          {"fonts": ["DejaVu Sans"], "line_widths": [0.75]}, [], tiff_file)
    size_check = [c for c in pre_tiny["checks"] if c["name"] == "max_file_mb"][0]
    print(f"tamper(limit) -> pass={size_check['pass']} measured={size_check['measured']}")
    check(size_check["pass"] is False, "a file over the size limit must fail")

    # 7. unknown requirement field
    weird = copy.deepcopy(raw_tiff)
    weird["mystery_flag"] = True
    pre_weird = pflt.build(weird, rq.normalize(weird), facts, {"overflow_any": False},
                           {"fonts": ["DejaVu Sans"], "line_widths": [0.75]}, [], tiff_file)
    unknown = [c for c in pre_weird["checks"] if c["name"] == "mystery_flag"][0]
    print(f"tamper(unknown) -> pass={unknown['pass']} note={unknown['note']}")
    check(unknown["pass"] is False and pre_weird["all_pass"] is False,
          "an unverified requirement field must not let all_pass stay true")

    # 8. a text outside the page
    clip_script = work / "clip_figure.py"
    clip_script.write_text(CLIP_FIGURE, encoding="utf-8")
    clip_req = {"file_name": "clip.tiff", "format": "TIFF", "width_inches": 3,
                "height_inches": 2, "dpi": 100, "color_mode": "RGB",
                "compression": "LZW", "max_file_mb": 2}
    clip_req_path = work / "requirements_clip.json"
    clip_req_path.write_text(json.dumps(clip_req), encoding="utf-8")
    clip_out = work / "clip"
    subprocess.run([sys.executable, str(ROOT / "src" / "export_artwork.py"),
                    str(clip_req_path), str(clip_script), str(clip_out)],
                   check=True, capture_output=True, text=True, env={
                       **__import__("os").environ, "PYTHONDONTWRITEBYTECODE": "1"})
    pre_clip = json.loads((clip_out / "preflight.json").read_text(encoding="utf-8"))
    content = [c for c in pre_clip["checks"] if c["name"] == "content"][0]
    print(f"tamper(overflow) -> content pass={content['pass']} overflow={content['measured']['overflow_any']}")
    check(content["pass"] is False, "a text outside the page must fail the content check")

    # 9. a PDF missing an expected text
    pdf_facts = measure_mod.measure(out_pdf / "Figure2.pdf")
    fake_expected = ["Time (s)", "THIS TEXT IS NOT IN THE PDF"]
    pre_missing = pflt.build(raw_pdf, rq.normalize(raw_pdf), pdf_facts,
                             {"overflow_any": False},
                             {"fonts": ["DejaVu Sans"], "line_widths": [0.75]},
                             fake_expected, out_pdf / "Figure2.pdf")
    content2 = [c for c in pre_missing["checks"] if c["name"] == "content"][0]
    print(f"tamper(missing text) -> missing={content2['measured']['missing_texts']} pass={content2['pass']}")
    check(content2["pass"] is False, "a PDF without an expected text must fail the content check")

    print()
    if failures:
        print("SELFTEST FAILED")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("SELFTEST PASSED: conforming exports preflight clean, nine deviations are caught")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
