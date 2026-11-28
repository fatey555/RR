"""Renumber citations by first appearance and rewrite the body and the list together.

The rubric's 「编得顺」 is a synchronization problem: after an insert, a delete or a
reorder, the in-text numbers and the end list must move as one. Doing it by hand is
where numbering drifts, so it is done here as an explicit mapping that can be
checked afterwards — the mapping is the artifact, not a side effect.

Rules
  * numbers are assigned by first appearance in the body, so a reader meets [1]
    before [2];
  * uncited entries keep a number but are placed after the cited ones, and are
    reported as orphans rather than silently dropped;
  * a cited number with no entry gets no new number: it is reported as dangling and
    left visible in the text, because quietly deleting a citation hides a real bug.
"""
from __future__ import annotations

import re

MARKER = re.compile(r"\[\s*(\d{1,3}(?:\s*[,;–—-]\s*\d{1,3})*)\s*\]")
RANGE = re.compile(r"(\d{1,3})\s*[–—-]\s*(\d{1,3})")


def expand(raw: str) -> list[int]:
    numbers: list[int] = []
    for part in re.split(r"\s*[,;]\s*", raw):
        match = RANGE.fullmatch(part.strip())
        if match:
            start, end = int(match.group(1)), int(match.group(2))
            if start <= end and end - start <= 40:
                numbers.extend(range(start, end + 1))
        elif part.strip().isdigit():
            numbers.append(int(part.strip()))
    return numbers


def compress(numbers: list[int]) -> str:
    """Sorted numbers back to a marker body, collapsing runs of 3+ into a range."""
    values = sorted(set(numbers))
    if not values:
        return ""
    parts: list[str] = []
    start = previous = values[0]
    for value in values[1:]:
        if value == previous + 1:
            previous = value
            continue
        parts.append(_part(start, previous))
        start = previous = value
    parts.append(_part(start, previous))
    return ",".join(parts)


def _part(start: int, end: int) -> str:
    if end - start >= 2:
        return f"{start}–{end}"
    if end - start == 1:
        return f"{start},{end}"
    return str(start)


def build_mapping(body: str, records: list[dict]) -> dict:
    """Assign new numbers per *record*, not per old number.

    Two old numbers can name the same record after deduplication ("[1]" and "[2]"
    were the same DOI). Numbering per old number would leave one of them dangling,
    so the record is the unit and every alias maps onto its new number.
    """
    number_to_record: dict[int, int] = {}
    for index, record in enumerate(records):
        numbers = record.get("numbers") or ([record["number"]] if record.get("number") is not None else [])
        for number in numbers:
            number_to_record[number] = index

    order: list[int] = []            # record indices, in first-appearance order
    dangling: list[int] = []
    for match in MARKER.finditer(body):
        for number in expand(match.group(1)):
            record_index = number_to_record.get(number)
            if record_index is None:
                if number not in dangling:
                    dangling.append(number)
            elif record_index not in order:
                order.append(record_index)

    record_number = {index: position + 1 for position, index in enumerate(order)}
    next_number = len(order) + 1
    for index in range(len(records)):
        if index not in record_number:
            record_number[index] = next_number
            next_number += 1

    mapping = {old: record_number[index] for old, index in number_to_record.items()}
    orphans = sorted(n for n, index in number_to_record.items()
                     if index not in order)
    # A merged record has no single "number": its aliases live in "numbers", so the
    # order list must read the first alias rather than a field that no longer exists.
    first_appearance = []
    for index in order:
        aliases = records[index].get("numbers") or []
        first_appearance.append(aliases[0] if aliases else None)
    return {
        "mapping": mapping,
        "record_number": record_number,
        "number_to_record": number_to_record,
        "first_appearance": first_appearance,
        "first_appearance_records": order,
        "dangling": sorted(dangling),
        "orphans": orphans,
    }


def rewrite_body(body: str, mapping: dict) -> tuple[str, list[dict]]:
    """Replace every numeric marker; return the new body and a change record."""
    changes: list[dict] = []

    def replace(match: re.Match) -> str:
        old_numbers = expand(match.group(1))
        new_numbers = []
        unmapped = []
        for number in old_numbers:
            if number in mapping["mapping"]:
                new_numbers.append(mapping["mapping"][number])
            else:
                unmapped.append(number)
        if unmapped:
            # Keep the dangling number visible; do not invent an entry for it.
            new_numbers.extend(unmapped)
        new_marker = f"[{compress(new_numbers)}]"
        if new_marker != match.group(0):
            changes.append({"before": match.group(0), "after": new_marker,
                            "old_numbers": old_numbers, "new_numbers": new_numbers})
        return new_marker

    return MARKER.sub(replace, body), changes


def order_records(records: list[dict], mapping: dict) -> list[dict]:
    """Records in new-number order, each carrying its new number."""
    numbered = []
    for index, record in enumerate(records):
        numbered.append({
            **record,
            "new_number": mapping["record_number"].get(index),
            "old_number": record.get("number"),
            "old_numbers": record.get("numbers") or ([record["number"]]
                                                    if record.get("number") is not None else []),
        })
    return sorted(numbered, key=lambda r: (r["new_number"] is None, r["new_number"] or 10_000))
