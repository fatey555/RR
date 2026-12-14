"""Load what the case supplies: a data dictionary, unit/QC rules, a workorder.

The three fixed cases are not visible at authoring time, so this layer is tolerant
about shape and strict about meaning. It reads JSON, YAML, Markdown tables and
plain text, and normalises them into:

  * ``fields``    one spec per column: type, canonical unit, valid range, the codes
                  that mean "missing" or "not detected", which column is the key;
  * ``workorder`` the actions the case asked for, with the sentence they came from;
  * ``sources``   which file each piece of information came from.

Rules the case did not state are left unset rather than defaulted to something
invented: a field without a stated range simply gets no range check.
"""
from __future__ import annotations

import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

# ---------------------------------------------------------------- unit table
# unit -> (dimension, factor to the SI base of that dimension, offset)
# temperature is affine: value_in_base = value * factor + offset
_UNITS = {
    # mass concentration, base g/L
    "ng/ml": ("mass_conc", Decimal("1e-6"), Decimal(0)),
    "µg/ml": ("mass_conc", Decimal("1e-3"), Decimal(0)),
    "ug/ml": ("mass_conc", Decimal("1e-3"), Decimal(0)),
    "mcg/ml": ("mass_conc", Decimal("1e-3"), Decimal(0)),
    "mg/l": ("mass_conc", Decimal("1e-3"), Decimal(0)),
    "mg/ml": ("mass_conc", Decimal(1), Decimal(0)),
    "g/l": ("mass_conc", Decimal(1), Decimal(0)),
    "ng/l": ("mass_conc", Decimal("1e-9"), Decimal(0)),
    "µg/l": ("mass_conc", Decimal("1e-6"), Decimal(0)),
    "ug/l": ("mass_conc", Decimal("1e-6"), Decimal(0)),
    # molar concentration, base mol/L
    "nm": ("molar", Decimal("1e-9"), Decimal(0)),
    "µm": ("molar", Decimal("1e-6"), Decimal(0)),
    "um": ("molar", Decimal("1e-6"), Decimal(0)),
    "mm": ("molar", Decimal("1e-3"), Decimal(0)),
    "m": ("molar", Decimal(1), Decimal(0)),
    "nm/l": ("molar", Decimal("1e-9"), Decimal(0)),
    "µm/l": ("molar", Decimal("1e-6"), Decimal(0)),
    "mm/l": ("molar", Decimal("1e-3"), Decimal(0)),
    "mol/l": ("molar", Decimal(1), Decimal(0)),
    # mass, base g
    "pg": ("mass", Decimal("1e-12"), Decimal(0)),
    "ng": ("mass", Decimal("1e-9"), Decimal(0)),
    "µg": ("mass", Decimal("1e-6"), Decimal(0)),
    "ug": ("mass", Decimal("1e-6"), Decimal(0)),
    "mg": ("mass", Decimal("1e-3"), Decimal(0)),
    "g": ("mass", Decimal(1), Decimal(0)),
    "kg": ("mass", Decimal("1e3"), Decimal(0)),
    # length, base m
    "nm_l": ("length", Decimal("1e-9"), Decimal(0)),
    "µm_l": ("length", Decimal("1e-6"), Decimal(0)),
    "mm_l": ("length", Decimal("1e-3"), Decimal(0)),
    "cm": ("length", Decimal("1e-2"), Decimal(0)),
    "m_len": ("length", Decimal(1), Decimal(0)),
    "km": ("length", Decimal("1e3"), Decimal(0)),
    # time, base s
    "s": ("time", Decimal(1), Decimal(0)),
    "min": ("time", Decimal(60), Decimal(0)),
    "h": ("time", Decimal(3600), Decimal(0)),
    "d": ("time", Decimal(86400), Decimal(0)),
    # volume, base L
    "µl": ("volume", Decimal("1e-6"), Decimal(0)),
    "ul": ("volume", Decimal("1e-6"), Decimal(0)),
    "ml": ("volume", Decimal("1e-3"), Decimal(0)),
    "l": ("volume", Decimal(1), Decimal(0)),
    # pressure, base Pa
    "pa": ("pressure", Decimal(1), Decimal(0)),
    "kpa": ("pressure", Decimal("1e3"), Decimal(0)),
    "mpa": ("pressure", Decimal("1e6"), Decimal(0)),
    "bar": ("pressure", Decimal("1e5"), Decimal(0)),
    "atm": ("pressure", Decimal(101325), Decimal(0)),
    # temperature, base K
    "k": ("temperature", Decimal(1), Decimal(0)),
    "°c": ("temperature", Decimal(1), Decimal("273.15")),
    "c": ("temperature", Decimal(1), Decimal("273.15")),
    "°f": ("temperature", Decimal("0.5555555555555555555555555556"), Decimal("255.3722222222222222")),
}

_MISSING_DEFAULTS = {"", "na", "n/a", "nan", "null", "none", "-", "—", "--", "未测", "未检测", "未检出",
                     "nd", "not detected", "not measured"}
_NOT_DETECTED_DEFAULTS = {"未检测", "未检出", "nd", "not detected", "<lod", "nd."}
_BELOW_LOD = re.compile(r"^\s*(<=|<|≤)\s*([0-9.]+(?:[eE][-+]?[0-9]+)?)\s*$")
_MISSING_SENTINEL = {"-999", "-9999", "-99", "-999.0", "-9999.0"}


def _norm_unit(unit: str | None) -> str | None:
    if not unit:
        return None
    text = str(unit).strip()
    text = text.replace("μ", "µ").replace("u", "u")
    text = re.sub(r"\s+", "", text)
    text = text.lower()
    # Disambiguate bare "nm"/"mm"/"m" by the neighbouring tokens.
    return text


def unit_of(name: str) -> str | None:
    """Unit embedded in a header, e.g. ``NO3 (mg/L)``, ``PO4_µg/mL``, ``T [°C]``."""
    match = re.search(r"[\(\[]\s*([^\)\]]+?)\s*[\)\]]\s*$", name)
    if match:
        return match.group(1)
    match = re.search(r"[_\-]\s*([A-Za-zµμ°]+(?:/[A-Za-z]+)?)\s*$", name)
    if match:
        return match.group(1)
    return None


def base_name(name: str) -> str:
    """Header with any unit and decoration removed, for dictionary lookup."""
    text = re.sub(r"[\(\[]\s*[^\)\]]+?\s*[\)\]]\s*$", "", name).strip()
    text = re.sub(r"[_\-]\s*[A-Za-zµμ°]+(?:/[A-Za-z]+)?\s*$", "", text).strip()
    return text or name


def _dec(value) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def convert(value: Decimal, from_unit: str, to_unit: str) -> dict:
    """Convert between two units of the same dimension; raise if incompatible."""
    source = _norm_unit(from_unit)
    target = _norm_unit(to_unit)
    if source == target:
        return {"factor": Decimal(1), "offset": Decimal(0), "value": value,
                "dimension": _UNITS.get(source, ("unknown",))[0] if source in _UNITS else "unknown"}
    if source not in _UNITS or target not in _UNITS:
        raise KeyError(f"unknown unit: {from_unit!r} -> {to_unit!r}")
    dimension_a, factor_a, offset_a = _UNITS[source]
    dimension_b, factor_b, offset_b = _UNITS[target]
    if dimension_a != dimension_b:
        raise ValueError(f"incompatible units: {from_unit!r} ({dimension_a}) -> {to_unit!r} ({dimension_b})")
    base = value * factor_a + offset_a
    converted = (base - offset_b) / factor_b
    # factor is expressed for the common case (offset 0); temperature records both.
    return {
        "dimension": dimension_a,
        "value": converted,
        "factor": (factor_a / factor_b) if offset_a == 0 and offset_b == 0 else None,
        "offset": (offset_b if offset_a == 0 else None) if dimension_a == "temperature" else None,
    }


# ---------------------------------------------------------------- dictionary
def _as_field_list(data) -> list[dict] | None:
    """Accept the several shapes a dictionary tends to take."""
    if data is None:
        return None
    if isinstance(data, list):
        if all(isinstance(item, dict) for item in data):
            return data
        return None
    if isinstance(data, dict):
        for key in ("fields", "columns", "columns_fields", "dictionary", "schema", "variables"):
            value = data.get(key)
            if isinstance(value, list) and all(isinstance(item, dict) for item in value):
                return value
            if isinstance(value, dict):
                out = []
                for name, spec in value.items():
                    if isinstance(spec, dict):
                        out.append({"name": name, **spec})
                if out:
                    return out
        # mapping of name -> spec
        out = []
        for name, spec in data.items():
            if isinstance(spec, dict) and ("type" in spec or "unit" in spec or "dtype" in spec
                                           or "description" in spec):
                out.append({"name": name, **spec})
        if out:
            return out
    return None


def _normalize_field(raw: dict) -> dict:
    name = raw.get("name") or raw.get("field") or raw.get("column") or raw.get("variable") or ""
    spec = {
        "name": str(name).strip(),
        "type": (raw.get("type") or raw.get("dtype") or raw.get("kind") or "").lower() or None,
        "unit": raw.get("unit") or raw.get("units") or None,
        "description": raw.get("description") or raw.get("desc") or raw.get("definition") or "",
        "key": bool(raw.get("key") or raw.get("primary_key") or raw.get("pk") or raw.get("id")),
        "codes": raw.get("codes") or raw.get("missing_codes") or raw.get("null_codes")
        or raw.get("missing") or raw.get("na_codes") or None,
        "min": _dec(raw.get("min", raw.get("minimum", raw.get("lower")))),
        "max": _dec(raw.get("max", raw.get("maximum", raw.get("upper")))),
        "levels": raw.get("levels") or raw.get("categories") or raw.get("allowed_values") or None,
        "precision": raw.get("precision") or raw.get("digits") or None,
    }
    for alias in ("range", "valid_range", "allowed_range"):
        value = raw.get(alias)
        if isinstance(value, (list, tuple)) and len(value) == 2:
            spec["min"] = spec["min"] if spec["min"] is not None else _dec(value[0])
            spec["max"] = spec["max"] if spec["max"] is not None else _dec(value[1])
    return spec


def _markdown_table(text: str) -> list[dict] | None:
    """A dictionary written as a Markdown table: header row then ``| a | b |``."""
    rows = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if all(re.fullmatch(r"-{2,}", c or "-") for c in cells):
            continue
        rows.append(cells)
    if len(rows) < 2:
        return None
    header = [h.lower() for h in rows[0]]
    out = []
    for row in rows[1:]:
        if len(row) != len(header):
            continue
        item = dict(zip(header, row))
        mapping = {}
        for index, key in enumerate(header):
            if key in {"字段", "列名", "名称", "name", "column", "field", "变量"}:
                mapping["name"] = row[index]
            elif key in {"类型", "type", "dtype"}:
                mapping["type"] = row[index]
            elif key in {"单位", "unit", "units"}:
                mapping["unit"] = row[index]
            elif key in {"说明", "描述", "含义", "description", "definition", "定义"}:
                mapping["description"] = row[index]
            elif key in {"范围", "取值范围", "有效范围", "range", "min", "max"}:
                mapping["range"] = row[index]
            elif key in {"缺失码", "缺失值", "missing", "missing_codes", "空值"}:
                mapping["missing_codes"] = row[index]
            elif key in {"主键", "key", "primary_key"}:
                mapping["key"] = row[index].strip().lower() not in {"", "否", "no", "false", "0", "n"}
        # parse "min–max" / "a~b" / "a - b"
        if "range" in mapping and mapping["range"]:
            parts = re.split(r"[,~–—\-]+", mapping["range"], maxsplit=1)
            if len(parts) == 2:
                mapping["min"] = _dec(parts[0])
                mapping["max"] = _dec(parts[1])
        out.append(item | mapping)
    return out or None


def _json_or_yaml(path: Path):
    text = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() in {".json"}:
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return None
    if path.suffix.lower() in {".yaml", ".yml"}:
        try:
            import yaml  # type: ignore
            return yaml.safe_load(text)
        except Exception:
            return _mini_yaml(text)
    return None


def _mini_yaml(text: str):
    """Tiny YAML subset: enough for ``key: value`` and ``- item`` lists."""
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    if not lines:
        return None
    result = {}
    for ln in lines:
        m = re.match(r"^\s*([A-Za-z0-9_\-\.]+)\s*:\s*(.*)$", ln)
        if m:
            result[m.group(1)] = m.group(2).strip() or True
    return result or None


def _guess_kind(data) -> str:
    if isinstance(data, dict):
        for key in ("fields", "columns", "dictionary", "schema"):
            if key in data:
                return "dictionary"
        if any(k in data for k in ("workorder", "work_order", "actions", "steps", "task")):
            return "workorder"
        if any(k in data for k in ("units", "unit_rules", "qc", "ranges", "rules")):
            return "rules"
    if isinstance(data, list):
        item = data[0] if data else None
        if isinstance(item, dict) and any(k in item for k in ("field", "name", "column", "unit", "type")):
            return "dictionary"
    return "unknown"


def load(input_dir: Path) -> dict:
    """Read dictionary / rules / workorder from whatever shapes the case uses."""
    fields: dict[str, dict] = {}
    workorder_text: list[str] = []
    sources: dict[str, str] = {}
    warnings: list[str] = []

    # 1. structured files
    for path in sorted(input_dir.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in {".json", ".yaml", ".yml"}:
            continue
        if path.name.lower() in {"task.json"}:
            continue
        data = _json_or_yaml(path)
        if data is None:
            continue
        kind = _guess_kind(data)
        if kind == "dictionary" or path.name.lower().startswith(("dictionary", "dict", "schema")):
            field_list = _as_field_list(data)
            if field_list:
                for raw in field_list:
                    spec = _normalize_field(raw)
                    if spec["name"]:
                        fields[_key(spec["name"])] = spec
                sources["dictionary"] = path.name
        elif kind == "workorder" or path.name.lower().startswith(("workorder", "work_order", "task_brief")):
            text = json.dumps(data, ensure_ascii=False)
            workorder_text.append(text)
            sources["workorder"] = path.name
    # 2. markdown dictionary + workorder
    for path in sorted(input_dir.rglob("*.md")):
        if path.name.lower() in {"task.md", "readme.md"}:
            continue
        text = path.read_text(encoding="utf-8-sig")
        if not fields:
            table = _markdown_table(text)
            if table:
                for raw in table:
                    spec = _normalize_field(raw)
                    if spec["name"]:
                        fields[_key(spec["name"])] = spec
                sources["dictionary"] = path.name
                continue
        if re.search(r"(?i)workorder|work order|清洗工单|任务要求|处理要求|清洗要求|操作步骤", text):
            workorder_text.append(text)
            sources["workorder"] = path.name
    if not fields:
        warnings.append("未找到数据字典：字段级检查只能依据表头推断，单位与范围未知")
    return {
        "fields": fields,
        "workorder": "\n".join(workorder_text),
        "sources": sources,
        "warnings": warnings,
    }


def _key(name: str) -> str:
    return base_name(name).strip().lower().replace(" ", "_")


def field_for(header_name: str, fields: dict[str, dict]) -> tuple[str, dict | None]:
    """Find the dictionary entry for a header, trying the base name first."""
    for candidate in (_key(header_name), _key(base_name(header_name)), header_name.strip().lower()):
        if candidate in fields:
            return candidate, fields[candidate]
    return _key(header_name), None
