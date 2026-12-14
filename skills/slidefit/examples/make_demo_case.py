"""Generate a synthetic paper PDF + PPTX template for the paperdeck demo."""
from __future__ import annotations

import json
import sys
from pathlib import Path

TITLE = "Synergistic Catalytic Conversion of Xylose to Furfural over Bifunctional Zeolite Catalysts"
AUTHORS = "A. Researcher, B. Colleague - Demo Institute"
ABSTRACT = ("Lignocellulosic biomass is an abundant feedstock, yet the selective conversion of xylose "
            "to furfural remains limited by competing side reactions. We report a bifunctional zeolite "
            "catalyst that combines Bronsted and Lewis acid sites. The furfural yield reached 87.4% at "
            "180 degC in 2.5 h with a selectivity of 91.2%. The catalyst retained 94.1% of its initial "
            "activity after five cycles. These results show that site balance controls the selectivity "
            "of xylose dehydration.")
INTRO = ("Lignocellulosic biomass is the most abundant renewable carbon source on Earth. Hemicellulose "
         "fractions are rich in xylose, which can be dehydrated to furfural, a platform chemical for "
         "bio-based fuels and polymers. However, the reaction network contains competing pathways, and "
         "the selectivity is difficult to control on conventional solid acids. A catalyst that balances "
         "Bronsted acidity and Lewis acidity could suppress side reactions and improve the yield. "
         "Previous work reported yields below 70%, and the role of the site balance remains unclear.")
METHODS = ("Bifunctional HZSM-5 catalysts were prepared by ion exchange. The Si/Al ratio was varied from "
           "25 to 100, and the total acid site density was measured by ammonia temperature-programmed "
           "desorption. Xylose dehydration was carried out in a batch reactor at 160 to 200 degC for 1 to "
           "4 h. Products were quantified by high-performance liquid chromatography with an internal "
           "standard. Catalyst stability was tested over five consecutive cycles. Phase purity was "
           "confirmed by X-ray diffraction, and the surface area was determined by nitrogen physisorption.")
RESULT1 = ("Fig. 1. Furfural yield and selectivity as a function of reaction time at 180 degC.")
RESULT1_TXT = ("As shown in Fig. 1, the furfural yield increased quickly and reached 87.4% at 180 degC "
               "in 2.5 h, while the selectivity remained above 90%. Extending the reaction to 4 h "
               "reduced the yield to 79.1% because of humin formation. The yield at 160 degC was only "
               "52.3% after 2.5 h, which indicates a strong temperature dependence.")
TABLE1 = "Table 1. Catalytic performance of the catalysts after 2.5 h at 180 degC."
TABLE1_TXT = ("Table 1 summarizes the performance of the catalysts. The bifunctional catalyst reached "
              "87.4% yield and 91.2% selectivity, compared with 61.2% yield for the parent HZSM-5. The "
              "catalyst with a Si/Al ratio of 50 gave the highest selectivity of 91.2%.")
DISCUSSION = ("The enhancement is attributed to the balance between Bronsted and Lewis acid sites. The "
              "Lewis sites promote xylose isomerisation, and the Bronsted sites catalyse dehydration. "
              "A limitation of this study is that the catalyst was tested only in a batch reactor, and the "
              "long-term stability under continuous flow remains unknown. Future work will address the "
              "scale-up of the catalyst and the regeneration procedure. The 94.1% activity retention "
              "after five cycles suggests that the framework is stable under the reaction conditions.")
CONCLUSION = ("A bifunctional zeolite catalyst delivered a furfural yield of 87.4% at 180 degC in 2.5 h. "
              "The site balance between Bronsted and Lewis acidity controls the selectivity. The catalyst "
              "retained 94.1% of its activity after five cycles. Continuous-flow operation is the next "
              "step toward practical application.")

FIG_ARRAYS = {
    "fig1": {"x": [0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0],
             "yield": [38.2, 55.1, 68.4, 78.9, 87.4, 85.2, 82.0, 79.1]},
    "table1": {"labels": ["Parent", "Si/Al 25", "Si/Al 50", "Si/Al 100"],
               "yield": [61.2, 78.5, 87.4, 80.1], "selectivity": [74.8, 85.1, 91.2, 84.6]},
}


def _figure_png(kind: str, out_path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    if kind == "fig1":
        fig, ax = plt.subplots(figsize=(5.2, 3.0))
        ax.plot(FIG_ARRAYS["fig1"]["x"], FIG_ARRAYS["fig1"]["yield"], marker="o", color="#0072b2")
        ax.set_xlabel("Reaction time (h)")
        ax.set_ylabel("Furfural yield (%)")
        ax.set_title("Yield at 180 degC")
        fig.tight_layout()
    else:
        fig, ax = plt.subplots(figsize=(5.2, 3.0))
        data = FIG_ARRAYS["table1"]
        x = range(len(data["labels"]))
        ax.bar([i - 0.2 for i in x], data["yield"], width=0.4, label="Yield", color="#0072b2")
        ax.bar([i + 0.2 for i in x], data["selectivity"], width=0.4, label="Selectivity",
               color="#e69f00")
        ax.set_xticks(list(x))
        ax.set_xticklabels(data["labels"])
        ax.set_ylabel("Percent (%)")
        ax.legend(frameon=False)
        fig.tight_layout()
    fig.savefig(out_path, dpi=160)
    plt.close(fig)


def _paper_pdf(out_path: Path, work_dir: Path) -> None:
    import pymupdf

    work_dir.mkdir(parents=True, exist_ok=True)
    _figure_png("fig1", work_dir / "fig1.png")
    _figure_png("table1", work_dir / "table1.png")
    doc = pymupdf.open()
    W, H = 595, 842

    def page():
        p = doc.new_page(width=W, height=H)
        return p, 56.0

    def write(p, y, text, size=10.5, gap=8, width=None):
        height = 500
        rect = pymupdf.Rect(56, y, (width or 480) + 56, y + height)
        left = p.insert_textbox(rect, text, fontsize=size, fontname="helv", lineheight=1.35)
        if left < 0:
            raise RuntimeError("demo text does not fit: " + text[:40])
        return y + (height - left) + gap

    def heading(p, y, text):
        height = 60
        left = p.insert_textbox(pymupdf.Rect(56, y, 540, y + height), text,
                                fontsize=12, fontname="hebo", lineheight=1.3)
        if left < 0:
            raise RuntimeError("demo heading does not fit: " + text)
        return y + (height - left) + 4

    p, y = page()
    left = p.insert_textbox(pymupdf.Rect(56, y, 540, y + 80), TITLE, fontsize=17,
                            fontname="hebo", lineheight=1.25)
    if left < 0:
        raise RuntimeError("demo title does not fit")
    y += 80 - left + 10
    left = p.insert_textbox(pymupdf.Rect(56, y, 540, y + 30), AUTHORS, fontsize=10.5, fontname="helv")
    y += 30 - left + 14
    y = heading(p, y, "Abstract")
    y = write(p, y, ABSTRACT)
    y = heading(p, y, "1 Introduction")
    y = write(p, y, INTRO)
    p, y = page()
    y = heading(p, y, "2 Methods")
    y = write(p, y, METHODS)
    y = heading(p, y, "3 Results")
    p.insert_image(pymupdf.Rect(120, y, 470, y + 190), filename=str(work_dir / "fig1.png"))
    y += 196
    y = write(p, y, RESULT1, size=9.5, gap=4)
    y = write(p, y, RESULT1_TXT)
    p, y = page()
    p.insert_image(pymupdf.Rect(120, y, 470, y + 190), filename=str(work_dir / "table1.png"))
    y += 196
    y = write(p, y, TABLE1, size=9.5, gap=4)
    y = write(p, y, TABLE1_TXT)
    y = heading(p, y, "4 Discussion")
    y = write(p, y, DISCUSSION)
    if y > 700:
        p, y = page()
    y = heading(p, y, "5 Conclusion")
    y = write(p, y, CONCLUSION)
    doc.save(str(out_path))
    doc.close()


def _template_pptx(out_path: Path) -> None:
    from pptx import Presentation
    prs = Presentation()
    # keep the template's own slide size and master: the deck code must fit into it
    title_layout = prs.slide_layouts[0]
    title_layout.name = "Deck Title"
    content_layout = prs.slide_layouts[1]
    content_layout.name = "Deck Content"
    picture_layout = prs.slide_layouts[8] if len(prs.slide_layouts) > 8 else content_layout
    if picture_layout is not content_layout:
        picture_layout.name = "Deck Picture"
    # theme marker: a custom theme name so the demo can check theme preservation
    prs.save(str(out_path))


CASE = {
    "case_id": "demo-slidefit",
    "_note": "EXAMPLE ONLY — synthetic paper and template generated by examples/make_demo_case.py",
    "paper": "paper.pdf",
    "template": "template.pptx",
    "language": "en",
    "audience": "lab meeting",
    "duration_min": 8,
    "max_slides": 8,
    "edits": [
        {"id": "e1", "slide": 2, "action": "compress", "keep_bullets": 1},
        {"id": "e2", "slide": 2, "action": "expand", "add_sentences": 1},
        {"id": "e3", "action": "audience", "audience": "review panel"},
        {"id": "e4", "slide": 4, "action": "set_title",
         "title": "Fig. 1: Yield reaches 87.4% at 180 degC"},
        {"id": "e5", "instruction": "compress slide 5 to 1 bullet"},
    ],
    "output_contract": {"fields": ["presentation", "evidence_map", "template_report", "audit", "verification"]},
}


def build(out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    _paper_pdf(out_dir / "paper.pdf", out_dir / "_figs")
    _template_pptx(out_dir / "template.pptx")
    (out_dir / "case.json").write_text(json.dumps(CASE, indent=2, ensure_ascii=False),
                                       encoding="utf-8")
    (out_dir / "task.md").write_text(
        "# Demo task\n\nTurn the paper into an editable academic presentation that uses the given "
        "template, apply the edit instructions (compress/expand/audience/title), keep a version "
        "history with a per-page diff, and render a preview.\n",
        encoding="utf-8")
    return out_dir


if __name__ == "__main__":
    print(build(Path(sys.argv[1] if len(sys.argv) > 1 else "demo-case")))
