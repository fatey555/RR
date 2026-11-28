"""Harvest machine-checkable facts from configs, logs, code and data notes.

The rubric's hardest requirement is that a parameter value in the prose must match
the config, the log or the code — and that nothing is invented to make a sentence
flow. So the writing pipeline never types a number: every value here is captured
from a source file with its line number and the exact text it came from, and the
draft is assembled only from these facts.

Sources recognised
  config  *.yaml *.yml *.json *.toml *.ini *.cfg   flattened to ``a.b.c = value``
  log     *.log *.out *.txt (looks like a run log)  seed / lr / batch / metric / version
  code    *.py *.sh                                 argparse defaults, constants, seeds
  data    *.md *.txt (looks like a data note)       dataset name / version / size / split

No third-party parser is used: the YAML subset here covers the flat and one-level
nested configs that experiment repositories actually ship, and anything it cannot
parse is reported rather than guessed.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

CONFIG_SUFFIXES = {".yaml", ".yml", ".json", ".toml", ".ini", ".cfg"}
LOG_SUFFIXES = {".log", ".out"}
CODE_SUFFIXES = {".py", ".sh", ".bash"}
NOTE_SUFFIXES = {".md", ".txt"}

# ------------------------------------------------------------------ patterns
LOG_PATTERNS = [
    ("random_seed", re.compile(r"(?i)\b(?:random[_ ]?seed|seed)\s*[=:]\s*(\d{1,9})")),
    ("epochs", re.compile(r"(?i)\b(?:num[_ ]?epochs|total[_ ]?epochs|epochs)\s*[=:]\s*(\d{1,5})")),
    ("epochs", re.compile(r"(?i)\bepoch\s+\d{1,5}\s*/\s*(\d{1,5})")),
    ("learning_rate", re.compile(r"(?i)\b(?:lr|learning[_ ]rate)\s*[=: ]\s*([0-9][0-9.eE+-]*)")),
    ("batch_size", re.compile(r"(?i)\b(?:batch[_ ]?size|bs)\s*[=: ]\s*(\d{1,6})")),
    ("optimizer", re.compile(r"(?i)\boptim(?:izer)?\s*[=:]\s*([A-Za-z][A-Za-z0-9_+-]*)")),
    ("metric_value", re.compile(r"(?i)\b(accuracy|acc|f1|auc|rmse|mae|loss|bleu|map)\b\s*[=: ]\s*([0-9]*\.?[0-9]+)")),
    ("software_version", re.compile(r"(?i)\b(torch|tensorflow|numpy|python|cuda|pytorch|jax)\b\s*[=: ]\s*v?([0-9]+\.[0-9]+(?:\.[0-9]+)?)")),
    ("hardware", re.compile(r"\b(A100|H100|V100|A800|RTX\s?\d{4}|TPU\s?v\d)\b")),
    ("wall_time", re.compile(r"(?i)\b(?:total[_ ]?time|elapsed|wall[_ ]?time)\s*[=: ]\s*([0-9.]+\s*(?:s|sec|min|h|hours?))")),
    ("repeats", re.compile(r"(?i)\b(?:repeats?|runs?|trials?|n[_ ]?seeds?)\s*[=: ]\s*(\d{1,3})")),
]

CODE_PATTERNS = [
    ("random_seed", re.compile(r"(?:manual_seed|random_seed|seed)\s*[=(]\s*(\d{1,9})")),
    ("random_seed", re.compile(r"random_state\s*=\s*(\d{1,9})")),
    ("learning_rate", re.compile(r"(?:learning_rate|lr)\s*[=:]\s*([0-9][0-9.eE+-]*)")),
    ("batch_size", re.compile(r"batch_size\s*[=:]\s*(\d{1,6})")),
    ("epochs", re.compile(r"(?:num_epochs|epochs)\s*[=:]\s*(\d{1,5})")),
    ("optimizer", re.compile(r"(?:optimizer|optim)\s*[=:]\s*['\"]?([A-Za-z][A-Za-z0-9_+-]*)")),
]

ARG_DEFAULT = re.compile(
    r"add_argument\(\s*['\"]--([\w-]+)['\"][^)]*?default\s*=\s*([^,)\s]+)", re.S
)
CONSTANT = re.compile(r"^([A-Z][A-Z0-9_]{2,})\s*=\s*(.+?)\s*(?:#.*)?$")

NOTE_PATTERNS = [
    ("dataset_name", re.compile(r"(?i)^\s*(?:dataset|benchmark|corpus)\s*[:\-]\s*(.+)$")),
    ("dataset_version", re.compile(r"(?i)\bversion\s*[:\-]?\s*v?([0-9][0-9.]*)\b")),
    ("dataset_size", re.compile(r"(?i)\b([0-9][0-9,]{2,})\s*(?:samples|images|records|examples|documents|videos|patients)\b")),
    ("split_ratio", re.compile(r"(?i)\b(?:split|ratio)\s*[:\-]?\s*([0-9]{1,3}\s*[/:]\s*[0-9]{1,3}(?:\s*[/:]\s*[0-9]{1,3})?)")),
    ("subset_use", re.compile(r"(?i)\b(train|validation|val|test)\s*(?:set|split)?\s*[:\-]?\s*([0-9][0-9,]*)\s*(?:samples|images|records|examples)?")),
    ("baseline_name", re.compile(r"(?i)\bbaselines?\s*[:\-]\s*(.+)$")),
    ("budget_condition", re.compile(r"(?i)((?:same|equal)\s+(?:compute\s+)?(?:budget|hyperparameters?|tuning|training\s+steps?))")),
    ("limitation", re.compile(r"(?i)\b(?:limitations?|caveats?|fails?|does\s+not\s+apply)\s*[:\-]?\s*(.+)$")),
    ("run_command", re.compile(r"(?i)\b(?:python3?|bash|sbatch|torchrun)\s+(\S+\.(?:py|sh))")),
]

UNIT_RE = re.compile(r"^\s*(-?[0-9][0-9.,eE+-]*)\s*([A-Za-z%/µμ]+)?\s*$")


def _is_log_file(path: Path) -> bool:
    if path.suffix.lower() in LOG_SUFFIXES:
        return True
    if path.suffix.lower() in NOTE_SUFFIXES:
        try:
            head = path.read_text(encoding="utf-8-sig", errors="replace")[:4000]
        except OSError:
            return False
        hits = sum(1 for _, pattern in LOG_PATTERNS if pattern.search(head))
        return hits >= 3
    return False


def _is_note_file(path: Path) -> bool:
    if path.suffix.lower() not in NOTE_SUFFIXES:
        return False
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return False
    hits = sum(1 for _, pattern in NOTE_PATTERNS if pattern.search(text))
    return hits >= 2


# ------------------------------------------------------------- YAML subset
def flatten_yaml(text: str) -> list[tuple[str, str, int]]:
    """Flat ``key = value`` pairs from a YAML subset: nested maps by indentation,
    scalars, and simple ``- item`` lists. Anything more exotic is skipped, and the
    caller sees it as a smaller fact set rather than a silent misparse."""
    out: list[tuple[str, str, int]] = []
    stack: list[tuple[int, str]] = []
    for lineno, raw in enumerate(text.splitlines(), start=1):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip())
        line = raw.strip()
        while stack and indent <= stack[-1][0]:
            stack.pop()
        if line.startswith("- "):
            item = line[2:].strip()
            prefix = ".".join(name for _, name in stack)
            out.append((f"{prefix}[{len([o for o in out if o[0].startswith(prefix + '[')])}]",
                        item.strip("'\""), lineno))
            continue
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        key = key.strip().strip("'\"")
        value = value.strip()
        if not value:
            stack.append((indent, key))
            continue
        prefix = ".".join(name for _, name in stack)
        full = f"{prefix}.{key}" if prefix else key
        out.append((full, value.strip("'\""), lineno))
    return out


def flatten_json(text: str) -> list[tuple[str, str, int]]:
    data = json.loads(text)
    out: list[tuple[str, str, int]] = []

    def walk(node, prefix):
        if isinstance(node, dict):
            for key, value in node.items():
                walk(value, f"{prefix}.{key}" if prefix else str(key))
        elif isinstance(node, list):
            for index, value in enumerate(node):
                walk(value, f"{prefix}[{index}]")
        else:
            out.append((prefix, str(node), 0))

    walk(data, "")
    return out


def flatten_ini(text: str) -> list[tuple[str, str, int]]:
    out: list[tuple[str, str, int]] = []
    section = ""
    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith(("#", ";")):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
            continue
        if "=" in line:
            key, _, value = line.partition("=")
            name = f"{section}.{key.strip()}" if section else key.strip()
            out.append((name, value.strip(), lineno))
    return out


# ------------------------------------------------------------------ harvest
def _fact(key: str, value: str, unit: str | None, path: Path, line: int,
          quote: str, kind: str) -> dict:
    return {
        "key": key.strip(),
        "value": str(value).strip(),
        "unit": unit,
        "source": {"file": path.name, "line": line, "quote": quote.strip()[:200], "kind": kind},
    }


def harvest_file(path: Path) -> list[dict]:
    facts: list[dict] = []
    suffix = path.suffix.lower()

    if suffix in CONFIG_SUFFIXES:
        try:
            text = path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            return facts
        pairs: list[tuple[str, str, int]] = []
        if suffix == ".json":
            try:
                pairs = flatten_json(text)
            except json.JSONDecodeError:
                pairs = []
        elif suffix in {".ini", ".cfg"}:
            pairs = flatten_ini(text)
        else:
            pairs = flatten_yaml(text)
        for key, value, line in pairs:
            if not key or value == "":
                continue
            match = UNIT_RE.match(value)
            unit = match.group(2) if match and match.group(2) else None
            facts.append(_fact(key, match.group(1) if match else value, unit, path, line,
                               f"{key}: {value}", "config"))
        return facts

    if suffix in CODE_SUFFIXES:
        try:
            text = path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            return facts
        for lineno, raw in enumerate(text.splitlines(), start=1):
            for key, pattern in CODE_PATTERNS:
                match = pattern.search(raw)
                if match:
                    facts.append(_fact(key, match.group(1), None, path, lineno, raw, "code"))
            match = ARG_DEFAULT.search(raw)
            if match:
                name = match.group(1).replace("-", "_")
                facts.append(_fact(name, match.group(2).strip("'\""), None, path, lineno,
                                   raw, "code"))
            match = CONSTANT.match(raw.strip())
            if match:
                facts.append(_fact(match.group(1).lower(), match.group(2).strip("'\""),
                                   None, path, lineno, raw, "code"))
        return facts

    if _is_log_file(path):
        try:
            text = path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            return facts
        for lineno, raw in enumerate(text.splitlines(), start=1):
            for key, pattern in LOG_PATTERNS:
                for match in pattern.finditer(raw):
                    if key == "metric_value":
                        name, value = match.group(1), match.group(2)
                        facts.append(_fact(f"metric.{name.lower()}", value, None, path,
                                           lineno, raw, "log"))
                    elif key == "software_version":
                        facts.append(_fact(f"version.{match.group(1).lower()}",
                                           match.group(2), None, path, lineno, raw, "log"))
                    else:
                        facts.append(_fact(key, match.group(1), None, path, lineno, raw, "log"))
        return facts

    if _is_note_file(path):
        try:
            text = path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            return facts
        for lineno, raw in enumerate(text.splitlines(), start=1):
            for key, pattern in NOTE_PATTERNS:
                match = pattern.search(raw)
                if not match:
                    continue
                value = match.group(match.lastindex) if match.lastindex else match.group(0)
                facts.append(_fact(key, value.strip(), None, path, lineno, raw, "data_note"))
        return facts

    return facts


TASK_FILE_NAMES = {"case.json", "input.json", "task.json", "task.md"}


def is_task_file(path: Path) -> bool:
    """The case definition is not experimental material.

    Its keys (case_id, output_contract, …) would otherwise become "parameters" and
    pollute the table with values that describe the task rather than the run.
    """
    if path.name.lower() in TASK_FILE_NAMES:
        return True
    if path.suffix.lower() == ".json":
        try:
            head = path.read_text(encoding="utf-8-sig", errors="replace")[:4000]
        except OSError:
            return False
        markers = ("case_id", "output_contract", "wenyon", "target_language")
        return any(marker in head for marker in markers)
    return False


def harvest(input_dir: Path, extra_dirs: list[Path] | None = None) -> dict:
    """Walk the material directories and return facts plus per-file status."""
    roots = [input_dir] + [p for p in (extra_dirs or []) if p and p.is_dir()]
    facts: list[dict] = []
    files: list[dict] = []
    seen: set[Path] = set()

    for root in roots:
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path in seen:
                continue
            suffix = path.suffix.lower()
            if suffix in {".pdf", ".png", ".jpg", ".zip", ".pkl", ".pt", ".ckpt"}:
                continue
            if is_task_file(path):
                seen.add(path)
                files.append({"file": path.name, "suffix": suffix, "facts": 0,
                              "kind": "task_definition (skipped)"})
                continue
            collected = harvest_file(path)
            seen.add(path)
            files.append({
                "file": path.name,
                "suffix": suffix,
                "facts": len(collected),
                "kind": (collected[0]["source"]["kind"] if collected else "unread"),
            })
            facts.extend(collected)

    return {
        "facts": facts,
        "files": files,
        "warnings": [] if facts else ["no facts could be harvested from the supplied materials"],
    }
