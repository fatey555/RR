"""Preflight the deliverables directory the way the platform will.

Checks the constraints the runtime contract states for skill resources:
  * every file is valid UTF-8 text
  * every file has an extension from the allow-list below
  * at most 50 files, 500 KB per file, 2 MB total
  * no symlinks, no empty files

The allow-list is deliberately narrow. Earlier rounds taught two lessons that are
encoded here rather than in a comment somewhere:

  * an extensionless file (``Dockerfile``) is rejected as an unsupported Skill
    resource — ship build instructions in ``README.md`` instead;
  * ``.jsonl`` is **not** a supported type. The run trace is passed to the CLI
    with ``--trace`` and packed by the CLI itself at the bundle root; putting a
    copy under ``outputs/`` makes the whole submission fail preflight.

Anything not listed is treated as unsupported, so a new file type is caught here
instead of costing a submission.

    python tools/preflight_deliverables.py deliverables
"""
from __future__ import annotations

import sys
from pathlib import Path

# Only types observed to be accepted. Add a type here only after the platform
# has accepted it once; guessing costs a submission, not just a re-run.
ALLOWED_SUFFIXES = {
    ".md", ".txt", ".py", ".json", ".yaml", ".yml",
}

MAX_FILES = 50
MAX_FILE_BYTES = 500 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: preflight_deliverables.py <dir>")
        return 2
    root = Path(sys.argv[1])
    if not root.is_dir():
        print(f"not a directory: {root}")
        return 2

    problems: list[str] = []
    files = sorted(p for p in root.rglob("*") if p.is_file() or p.is_symlink())

    for path in files:
        rel = path.relative_to(root).as_posix()
        if path.is_symlink():
            problems.append(f"symlink not allowed: {rel}")
            continue
        suffix = path.suffix.lower()
        if not suffix:
            problems.append(f"no extension (unsupported resource type): {rel}")
        elif suffix not in ALLOWED_SUFFIXES:
            problems.append(f"unsupported suffix {suffix!r}: {rel}")
        size = path.stat().st_size
        if size == 0:
            problems.append(f"empty file: {rel}")
        if size > MAX_FILE_BYTES:
            problems.append(f"file over 500 KB ({size} bytes): {rel}")
        try:
            text = path.read_bytes().decode("utf-8")
        except UnicodeDecodeError as exc:
            problems.append(f"not valid UTF-8 ({exc.reason} at byte {exc.start}): {rel}")
            continue
        # Control characters other than tab/newline/carriage return mean binary.
        bad = [ch for ch in text if ord(ch) < 32 and ch not in "\t\n\r"]
        if bad:
            problems.append(f"contains {len(bad)} control character(s): {rel}")

    total = sum(p.stat().st_size for p in files if p.is_file() and not p.is_symlink())
    if len(files) > MAX_FILES:
        problems.append(f"too many files: {len(files)} > {MAX_FILES}")
    if total > MAX_TOTAL_BYTES:
        problems.append(f"total size {total} > {MAX_TOTAL_BYTES}")

    print(f"files   : {len(files)} / {MAX_FILES}")
    print(f"total   : {total} bytes / {MAX_TOTAL_BYTES}")
    biggest = max((p for p in files if p.is_file()), key=lambda p: p.stat().st_size)
    print(f"largest : {biggest.relative_to(root).as_posix()} "
          f"({biggest.stat().st_size} bytes / {MAX_FILE_BYTES})")
    suffixes = sorted({(p.suffix.lower() or "(none)") for p in files})
    print(f"suffixes: {', '.join(suffixes)}")

    if problems:
        print("\nPROBLEMS:")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print("\nOK: every file is UTF-8 text with an allowed extension")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
