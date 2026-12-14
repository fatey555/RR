"""Decide what each cell is, and never invent a value for one that has none.

A cell ends in exactly one status:

    ok            a value that parsed and passed the stated checks
    missing       empty, or one of the declared missing codes
    not_detected  "未检测" / "ND" — the instrument looked and saw nothing
    below_lod     "<0.05" — below the detection limit (not the same as zero)
    invalid       unparseable, or outside the range the dictionary states
    ambiguous     a date whose day/month order cannot be resolved from context

``missing``, ``not_detected``, ``below_lod`` and ``invalid`` never receive a value.
That is the rule the brief repeats: do not impute, and do not confuse “not detected”
with zero. Statistical outliers keep their value and carry a flag instead — flagging
is treated separately from validity because a real high reading is still a reading.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from spec import _UNITS, convert, _norm_unit  # noqa: F401

SPACE_CHARS = "\u00a0\u202f\u2009\u2007\u3000"
MINUS = "\u2212"
BELOW_LOD = re.compile(r"^\s*(<=|<|≤)\s*([0-9]+(?:\.[0-9]+)?(?:[eE][-+]?[0-9]+)?)\s*$")
CELL_UNIT = re.compile(
    r"^\s*([<>≤]?)\s*([-+\u2212]?[0-9][0-9.,\s]*(?:[eE][-+]?[0-9]+)?)\s*"
    r"([A-Za-zµμ°]+(?:/[A-Za-zµμ]+)?|%)?\s*$"
)
THOUSANDS = re.compile(r"^[-+\u2212]?\d{1,3}(,\d{3})+(\.\d+)?$")
EUROPEAN = re.compile(r"^[-+\u2212]?\d{1,3}(\.\d{3})+,\d{1,2}$")

DATE_PATTERNS = [
    (re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})(?:[ T](\d{2}):(\d{2})(?::(\d{2}))?(?:Z|[+-]\d{2}:?\d{2})?)?$"),
     "ymd"),
    (re.compile(r"^(\d{4})/(\d{1,2})/(\d{1,2})$"), "ymd"),
    (re.compile(r"^(\d{4})\.(\d{1,2})\.(\d{1,2})$"), "ymd"),
    (re.compile(r"^(\d{8})$"), "compact"),
    (re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$"), "slash_amb"),
    (re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})$"), "dot_amb"),
    (re.compile(r"^(\d{1,2})-(\d{1,2})-(\d{4})$"), "dash_amb"),
]


def _clean(raw: str) -> str:
    text = str(raw).replace("\ufeff", "")
    for char in SPACE_CHARS:
        text = text.replace(char, " ")
    return text.strip()


def parse_number(raw: str) -> tuple[Decimal | None, str | None, str | None]:
    """Return (value, embedded_unit, error). Accepts thousands and European forms."""
    text = _clean(raw).replace(MINUS, "-")
    text = re.sub(r"\s+", "", text)
    if not text:
        return None, None, "empty"
    unit = None
    match = CELL_UNIT.match(text)
    if not match:
        return None, None, f"not a number: {raw!r}"
    number_text, unit = match.group(2), match.group(3)
    if unit is not None:
        unit = unit.strip() or None
    if THOUSANDS.match(number_text):
        number_text = number_text.replace(",", "")
    elif EUROPEAN.match(number_text):
        number_text = number_text.replace(".", "").replace(",", ".")
    else:
        number_text = number_text.replace(",", "") if "," in number_text and "." in number_text else number_text
    try:
        return Decimal(number_text), unit, None
    except InvalidOperation:
        return None, unit, f"not a number: {raw!r}"


def parse_date(raw: str) -> tuple[str | None, list[str], str | None]:
    """Return (iso_value, notes, error). Ambiguity is reported, not guessed."""
    text = _clean(raw)
    for pattern, kind in DATE_PATTERNS:
        match = pattern.match(text)
        if not match:
            continue
        groups = match.groups()
        try:
            if kind == "ymd":
                year, month, day = int(groups[0]), int(groups[1]), int(groups[2])
                hh = int(groups[3]) if groups[3] else 0
                mm = int(groups[4]) if groups[4] else 0
                ss = int(groups[5]) if groups[5] else 0
                value = datetime(year, month, day, hh, mm, ss)
                return value.date().isoformat() if not any(groups[3:]) else value.isoformat(), [], None
            if kind == "compact":
                year, month, day = int(groups[0][:4]), int(groups[0][4:6]), int(groups[0][6:8])
                return date(year, month, day).isoformat(), [], None
            first, second, year = int(groups[0]), int(groups[1]), int(groups[2])
            if first <= 12 and second <= 12 and first != second:
                return text, ["date_ambiguous"], "day/month order cannot be resolved"
            if first > 12:
                return date(year, second, first).isoformat(), [], None
            return date(year, first, second).isoformat(), [], None
        except (ValueError, OverflowError) as exc:
            return None, [], f"invalid date: {exc}"
    return None, [], f"not a date: {raw!r}"


def _code_set(spec: dict) -> tuple[set[str], set[str]]:
    raw = spec.get("codes")
    missing = set()
    not_detected = set()
    if isinstance(raw, (list, tuple, set)):
        missing = {str(c).strip().lower() for c in raw}
    elif isinstance(raw, str):
        for part in re.split(r"[,;/、\s]+", raw):
            if part.strip():
                missing.add(part.strip().lower())
    # The common defaults always apply; a dictionary can add to them.
    missing |= {"", "na", "n/a", "nan", "null", "none", "-", "—", "--", "-999", "-9999", "-99"}
    not_detected |= {"未检测", "未检出", "nd", "not detected", "<lod", "nd.", "n.d."}
    return missing, not_detected


def _range(spec: dict) -> tuple[Decimal | None, Decimal | None]:
    low, high = spec.get("min"), spec.get("max")

    def _as_decimal(value):
        if value is None:
            return None
        try:
            return Decimal(str(value))
        except InvalidOperation:
            return None

    return _as_decimal(low), _as_decimal(high)


def classify(raw: str, spec: dict, header_unit: str | None) -> dict:
    """One cell -> value, status, rule, reason, conversion record."""
    text = _clean(raw)
    missing_codes, not_detected_codes = _code_set(spec)
    canonical_unit = spec.get("unit") or header_unit
    field_type = (spec.get("type") or "").lower()

    record = {
        "raw": raw,
        "value": None,
        "status": "ok",
        "rule_id": "R-OK",
        "reason": "",
        "flags": [],
        "conversion": None,
        "original_unit": None,
    }

    lowered = text.lower()
    if lowered in missing_codes:
        record.update(status="missing", rule_id="R-MISSING",
                      reason="空值或声明的缺失码；不填补")
        return record
    if lowered in not_detected_codes:
        record.update(status="not_detected", rule_id="R-NOT-DETECTED",
                      reason="仪器未检测到；与检测为 0 不同，不填补")
        return record
    lod = BELOW_LOD.match(text)
    if lod:
        record.update(status="below_lod", rule_id="R-BELOW-LOD",
                      reason=f"低于检出限（{lod.group(1)}{lod.group(2)}）；不填补")
        return record

    if field_type in {"number", "numeric", "float", "int", "integer", "double", "decimal"}:
        value, unit, error = parse_number(text)
        if error or value is None:
            record.update(status="invalid", rule_id="R-NUM-PARSE",
                          reason=f"无法解析为数值：{error}")
            return record
        if unit:
            record["original_unit"] = unit
            if canonical_unit and _norm_unit(unit) != _norm_unit(canonical_unit):
                try:
                    converted = convert(value, unit, canonical_unit)
                except (KeyError, ValueError) as exc:
                    record.update(status="invalid", rule_id="R-UNIT",
                                  reason=f"单位无法换算：{exc}")
                    return record
                value = converted["value"]
                record["conversion"] = {
                    "from": unit, "to": canonical_unit,
                    "factor": str(converted["factor"]) if converted["factor"] is not None else None,
                    "offset": str(converted["offset"]) if converted["offset"] is not None else None,
                }
                record["flags"].append("unit_converted")
        low, high = _range(spec)
        if (low is not None and value < low) or (high is not None and value > high):
            record.update(status="invalid", rule_id="R-RANGE",
                          reason=f"超出字典给定范围 [{low}, {high}]；按 QC 规则判为无效，不截断")
            record["value"] = None
            record["parsed"] = str(value)
            return record
        record["value"] = _format_decimal(value)
        record["rule_id"] = "R-UNIT" if record["conversion"] else "R-NUM-OK"
        record["reason"] = ("按记录的单位换算到字典口径" if record["conversion"]
                            else "数值解析通过")
        return record

    if field_type == "date" or field_type == "datetime":
        iso, notes, error = parse_date(text)
        if error and iso is None:
            record.update(status="invalid", rule_id="R-DATE-PARSE",
                          reason=f"无法解析为日期：{error}")
            return record
        if notes:
            record.update(status="ambiguous", rule_id="R-DATE-AMBIGUOUS",
                          value=None, reason="日/月顺序无法从上下文判定；保留原值待确认")
            record["flags"].extend(notes)
            record["raw"] = text
            return record
        record.update(value=iso, rule_id="R-DATE-OK", reason="日期规范化为 ISO 8601")
        return record

    # text / categorical / unknown type
    normalized = re.sub(r"\s+", " ", text)
    levels = spec.get("levels")
    if isinstance(levels, (list, tuple)) and levels:
        if normalized not in {str(x) for x in levels}:
            record.update(status="invalid", rule_id="R-LEVEL",
                          reason="取值不在字典声明的类别中")
            return record
    record.update(value=normalized, rule_id="R-TEXT-OK", reason="文本规范化（去首尾空白、压缩空格）")
    return record


def _format_decimal(value: Decimal) -> str:
    """Plain decimal string, no exponent, no gratuitous trailing zeros."""
    text = format(value.normalize(), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def flag_outliers(values: list[Decimal]) -> dict:
    """Tukey fences on the valid values; returns (low, high, n) or None."""
    clean = sorted(values)
    if len(clean) < 4:
        return None
    def median(items: list[Decimal]) -> Decimal:
        n = len(items)
        return items[n // 2] if n % 2 else (items[n // 2 - 1] + items[n // 2]) / 2
    mid = len(clean) // 2
    q1 = median(clean[:mid])
    q3 = median(clean[mid:])
    iqr = q3 - q1
    if iqr == 0:
        return None
    return {"low": q1 - Decimal("1.5") * iqr, "high": q3 + Decimal("1.5") * iqr,
            "q1": q1, "q3": q3, "iqr": iqr, "n": len(clean)}
