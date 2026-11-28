"""Self-test: the notes must verify, and four kinds of tampering must fail.

The negative cases are the point — each one is a real way an automated summary
misleads a reader:

  1. paraphrase a note            -> quote_not_verbatim
  2. reorder the outline          -> outline_not_aligned
  3. point an anchor at nothing   -> anchor_unresolved
  4. mark a card field present without evidence -> card_field_unsupported

    python tools/selftest.py
"""
from __future__ import annotations

import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "examples"))

import make_demo_pdf           # noqa: E402
import notes as notes_mod      # noqa: E402
import parse_pdf               # noqa: E402
import verify as verify_mod    # noqa: E402


def main() -> int:
    work = ROOT / "out" / "selftest"
    work.mkdir(parents=True, exist_ok=True)
    pdf = make_demo_pdf.build(work / "demo-paper.pdf")

    model = parse_pdf.parse(pdf, do_ocr=False, tables=False)
    doc_title = ((model.get("metadata") or {}).get("title") or "").strip().lower()
    if doc_title and model["sections"] and \
            (model["sections"][0].get("title") or "").strip().lower() == doc_title:
        model["sections"] = model["sections"][1:]

    units = notes_mod.build_units(model)
    card = notes_mod.build_card(units)
    outline = notes_mod.build_outline(model, units)
    knowledge = notes_mod.build_knowledge_points(units)
    report = verify_mod.verify(model, units, card, outline, knowledge)

    failures: list[str] = []

    def check(condition: bool, message: str) -> None:
        if not condition:
            failures.append(message)

    print(f"sections={len(model['sections'])} units={len(units)} "
          f"notes={len(knowledge)} card={card['present']}/{card['total']}")
    print(f"verification={report['status']} anchors={report['anchors_checked']} "
          f"quotes={report['quotes_checked']} alignment={report['outline_alignment']:.0%} "
          f"errors={report['counts']['errors']}")

    check(report["status"] == "pass", f"clean notes should verify, got {report['status']}")
    check(report["outline_alignment"] == 1.0, "the outline must follow the paper's headings in order")
    check(card["present"] == card["total"], "the demo paper should fill every card field")
    check(len(knowledge) >= 5, "knowledge points should be extracted")
    check(all(n.get("anchor") for n in knowledge), "every note needs an anchor")

    # ---- 1. paraphrase a note -------------------------------------------
    tampered = copy.deepcopy(knowledge)
    tampered[0]["anchor"]["quote"] = "a sentence that is not in the paper at all"
    bad = verify_mod.verify(model, units, card, outline, tampered)
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(paraphrase) -> {sorted(kinds)}")
    check("quote_not_verbatim" in kinds, "a paraphrased note must be caught")

    # ---- 2. reorder the outline ------------------------------------------
    tampered_outline = copy.deepcopy(outline)
    if len(tampered_outline) >= 3:
        tampered_outline[1], tampered_outline[2] = tampered_outline[2], tampered_outline[1]
    bad = verify_mod.verify(model, units, card, tampered_outline, knowledge)
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(reorder)    -> {sorted(kinds)}")
    check("outline_not_aligned" in kinds, "an outline out of the paper's order must be caught")

    # ---- 3. break an anchor ----------------------------------------------
    tampered = copy.deepcopy(knowledge)
    tampered[0]["anchor"]["paragraph_index"] = 999
    bad = verify_mod.verify(model, units, card, outline, tampered)
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(anchor)     -> {sorted(kinds)}")
    check("anchor_unresolved" in kinds, "an anchor that points nowhere must be caught")

    # ---- 4. claim a field without evidence --------------------------------
    tampered_card = copy.deepcopy(card)
    for field in tampered_card["fields"]:
        if field["status"] == "present":
            field["anchors"] = []
            break
    bad = verify_mod.verify(model, units, tampered_card, outline, knowledge)
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(card)       -> {sorted(kinds)}")
    check("card_field_unsupported" in kinds, "an unsupported card field must be caught")

    print()
    if failures:
        print("SELFTEST FAILED")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("SELFTEST PASSED: clean notes verify, four tamperings are caught")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
