"""Verify the draft against the materials it claims to come from.

Three things are checked, and each is a real failure mode of machine-written
methods sections:

  * **invented numbers** — every numeric token outside a heading must appear among
    the harvested values. A fluent sentence with a plausible learning rate that is
    in no config file is the exact failure the rubric warns about.
  * **unresolvable citations** — every ``〔file:line〕`` must point at a file that
    exists in the material set and a line that exists in that file.
  * **unreported conflict** — when two materials disagree about a parameter, the
    draft must say so; silently picking one value is a failure even if the number
    is individually traceable.

Absences are not errors: a missing element is reported as a gap for the author,
which is the honest outcome. An absence that the draft *fills in* becomes an
invented number and fails here.
"""
from __future__ import annotations

import re
from pathlib import Path

NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")
CITATION_RE = re.compile(r"〔([^:〕]+):(\d+)〕")


def _numbers_in(text: str) -> list[str]:
    return NUMBER_RE.findall(text)


def _prose_only(text: str) -> str:
    """Drop citations before scanning for numbers.

    ``〔config.yaml:11〕`` carries a line number, and that 11 is a location, not a
    value: counting it would flag every citation as an invented number.
    """
    return CITATION_RE.sub(" ", text)


def _norm(number: str) -> str:
    try:
        return f"{float(number):g}"
    except ValueError:
        return number


def verify(draft: dict, table: dict, elements: dict, material_files: dict[str, int]) -> dict:
    """``material_files`` maps file name -> line count, for citation resolution."""
    errors: list[dict] = []
    warnings: list[dict] = []

    allowed: dict[str, str] = {}
    for row in table["rows"]:
        for token in str(row["value"]).split(";"):
            for number in _numbers_in(token):
                allowed[_norm(number)] = row["parameter"]
        for conflict_value in (row.get("conflict_values") or {}):
            for number in _numbers_in(conflict_value):
                allowed[_norm(number)] = row["parameter"]
    for fact in table.get("_raw_facts", []):
        for number in _numbers_in(str(fact["value"])):
            allowed.setdefault(_norm(number), fact["key"])

    checked = 0
    for claim in draft["claims"]:
        text = _prose_only(claim["text"])
        checked += len(_numbers_in(text))
        for number in _numbers_in(text):
            if _norm(number) not in allowed:
                errors.append({
                    "kind": "invented_number",
                    "claim_id": claim["claim_id"],
                    "detail": f"number {number!r} is not backed by any harvested fact",
                    "text": text[:160],
                })

    body_lines = [ln for ln in draft["markdown"].splitlines() if not ln.lstrip().startswith(("#", "|", ">"))]
    for line in body_lines:
        for number in _numbers_in(_prose_only(line)):
            checked += 1
            if _norm(number) not in allowed:
                # A number in prose outside a claim: still must be traceable.
                errors.append({
                    "kind": "invented_number",
                    "claim_id": None,
                    "detail": f"prose number {number!r} is not backed by any harvested fact",
                    "text": line[:160],
                })

    citations = 0
    for match in CITATION_RE.finditer(draft["markdown"]):
        citations += 1
        name, line = match.group(1), int(match.group(2))
        if name not in material_files:
            errors.append({"kind": "unresolvable_citation", "claim_id": None,
                           "detail": f"{name} is not a material file"})
            continue
        if material_files[name] and line > material_files[name]:
            errors.append({"kind": "unresolvable_citation", "claim_id": None,
                           "detail": f"{name}:{line} exceeds the file's {material_files[name]} lines"})

    for conflict in table["conflicts"]:
        if conflict["parameter"] not in draft["markdown"]:
            errors.append({
                "kind": "conflict_not_reported",
                "claim_id": None,
                "detail": f"{conflict['parameter']} disagrees across materials but the draft is silent",
            })

    gap_ids = {gap["element"] for gap in elements.get("gaps", [])}
    confirmation = "待确认清单" in draft["markdown"]
    if gap_ids and not confirmation:
        errors.append({"kind": "gaps_not_listed", "claim_id": None,
                       "detail": f"{len(gap_ids)} gap(s) exist but the draft has no confirmation list"})

    if not draft["claims"]:
        warnings.append({"kind": "empty_sections",
                         "detail": "no claim was drafted: the materials held no usable facts"})

    counts = {}
    for error in errors:
        counts[error["kind"]] = counts.get(error["kind"], 0) + 1

    return {
        "status": "pass" if not errors else "needs_fix",
        "numbers_checked": checked,
        "citations_checked": citations,
        "claim_count": len(draft["claims"]),
        "errors": errors,
        "warnings": warnings,
        "counts": {"errors": len(errors), "by_kind": counts, "warnings": len(warnings)},
    }


def material_file_sizes(input_dir: Path, extra_dirs: list[Path] | None = None) -> dict[str, int]:
    """File name -> line count, for citation resolution."""
    sizes: dict[str, int] = {}
    for root in [input_dir] + [p for p in (extra_dirs or []) if p and p.is_dir()]:
        if not root.is_dir():
            continue
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            if path.suffix.lower() in {".pdf", ".png", ".jpg", ".zip"}:
                continue
            try:
                sizes[path.name] = sum(1 for _ in path.open(
                    "r", encoding="utf-8-sig", errors="replace"))
            except OSError:
                sizes[path.name] = 0
    return sizes
