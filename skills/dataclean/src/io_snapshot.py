"""Read a data file into rows, keeping the exact bytes it came from.

Storage and encoding faults are the point of this task, so nothing here may lose
information. Every read produces:

  * a byte-for-byte snapshot with its sha256 (the original is never modified);
  * the decoding that was chosen and why (BOM, strict utf-8, fallbacks, mojibake
    repair), recorded so a reader can tell "this was repaired" from "this was
    already clean";
  * the delimiter, chosen by which one splits the lines into a consistent number
    of fields — not assumed;
  * rows as plain lists of strings, with the raw text of every cell preserved.

Mojibake is detected, not guessed: text that round-trips through latin-1/cp1252
back to utf-8 and comes out cleaner is flagged as repaired.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
from pathlib import Path

MOJIBAKE_MARKERS = ("Ã", "Â", "Î", "Ð", "â€", "ï»¿", "æ", "å", "ç", "è", "é")


def snapshot(path: Path, out_dir: Path) -> dict:
    """Copy the raw bytes into the output tree and record their digest."""
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    snap_dir = out_dir / "raw"
    snap_dir.mkdir(parents=True, exist_ok=True)
    target = snap_dir / path.name
    target.write_bytes(data)
    return {
        "source": path.name,
        "bytes": len(data),
        "sha256": digest,
        "snapshot": f"raw/{path.name}",
    }


def _try_decode(data: bytes, encodings: list[str]) -> tuple[str, str] | None:
    for encoding in encodings:
        try:
            return data.decode(encoding), encoding
        except (UnicodeDecodeError, LookupError):
            continue
    return None


def _repair_mojibake(text: str) -> tuple[str, bool]:
    """Undo utf-8-read-as-latin/cp1252 corruption when that yields cleaner text.

    The repair is attempted on the whole text first; if some character in the file
    is legitimately outside latin-1 (``°`` survives, but a genuine Chinese cell
    would not), the whole-text round trip fails, so it falls back to repairing
    word by word. ``PO4_Âµg/mL`` inside an otherwise Chinese file is exactly that
    case: only the header token is corrupted.
    """
    whole, changed = _repair_segment(text)
    if changed:
        return whole, True
    if not any(marker in text for marker in MOJIBAKE_MARKERS):
        return text, False
    parts = re.split(r"([\s;,|\t\n]+)", text)
    out = []
    any_changed = False
    for part in parts:
        repaired, did = _repair_segment(part)
        out.append(repaired)
        any_changed = any_changed or did
    return "".join(out), any_changed


def _repair_segment(segment: str) -> tuple[str, bool]:
    if not any(marker in segment for marker in MOJIBAKE_MARKERS):
        return segment, False
    for encoding in ("latin-1", "cp1252"):
        try:
            candidate = segment.encode(encoding).decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            continue
        before = sum(segment.count(m) for m in MOJIBAKE_MARKERS)
        after = sum(candidate.count(m) for m in MOJIBAKE_MARKERS)
        if after < before:
            return candidate, True
    return segment, False


def decode(data: bytes) -> dict:
    """Decode bytes to text, recording which path was taken."""
    if data.startswith(b"\xef\xbb\xbf"):
        text = data.decode("utf-8-sig")
        repaired, changed = _repair_mojibake(text)
        return {"text": repaired, "encoding": "utf-8-sig", "bom": "utf-8",
                "mojibake_repaired": changed,
                "note": "UTF-8 BOM stripped" + ("，并修复了 utf-8 被当作 latin-1 读取的乱码"
                                                if changed else "")}
    if data.startswith(b"\xff\xfe") or data.startswith(b"\xfe\xff"):
        encoding = "utf-16" if data.startswith(b"\xff\xfe") else "utf-16-be"
        try:
            return {"text": data.decode(encoding), "encoding": encoding,
                    "bom": "utf-16", "note": "UTF-16 BOM"}
        except UnicodeDecodeError:
            pass
    for encoding in ("utf-8", "gb18030", "big5", "cp1252", "latin-1"):
        result = _try_decode(data, [encoding])
        if result is None:
            continue
        text, used = result
        repaired, changed = _repair_mojibake(text)
        if changed:
            return {"text": repaired, "encoding": used, "bom": None,
                    "mojibake_repaired": True,
                    "note": f"decoded as {used}, then repaired utf-8-as-{used} mojibake"}
        return {"text": text, "encoding": used, "bom": None,
                "mojibake_repaired": False, "note": f"decoded as {used}"}
    raise ValueError("could not decode the file with any supported encoding")


def sniff_delimiter(text: str) -> tuple[str, dict]:
    """Pick the delimiter that makes the most lines have the same field count."""
    lines = [ln for ln in text.splitlines() if ln.strip()][:50]
    best = (",", -1.0)
    detail = {}
    for delimiter in (",", ";", "\t", "|"):
        counts = [len(_split_line(line, delimiter)) for line in lines]
        if not counts:
            continue
        mode = max(set(counts), key=counts.count)
        consistency = counts.count(mode) / len(counts)
        detail[delimiter] = {"fields": mode, "consistency": round(consistency, 3)}
        score = consistency * (1 + min(mode, 20) / 20.0)
        if mode >= 2 and score > best[1]:
            best = (delimiter, score)
    return best[0], detail


def _split_line(line: str, delimiter: str) -> list[str]:
    return next(csv.reader([line], delimiter=delimiter), [])


def read_table(path: Path) -> dict:
    """Parse a delimited table into header + rows, with every cell as raw text."""
    data = path.read_bytes()
    decoded = decode(data)
    text = decoded["text"]
    delimiter, evidence = sniff_delimiter(text)
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows = [row for row in reader]
    rows = [row for row in rows if any(cell.strip() for cell in row)]   # drop empty lines
    if not rows:
        return {"header": [], "rows": [], **decoded, "delimiter": delimiter,
                "delimiter_evidence": evidence, "empty": True}
    header = rows[0]
    body = rows[1:]
    width = len(header)
    ragged = [index for index, row in enumerate(body) if len(row) != width]
    return {
        "header": header, "rows": body, "encoding": decoded["encoding"],
        "bom": decoded.get("bom"), "mojibake_repaired": decoded.get("mojibake_repaired", False),
        "note": decoded["note"], "delimiter": delimiter,
        "delimiter_evidence": evidence, "ragged_rows": ragged[:20],
        "ragged_count": len(ragged),
    }


def normalize_header(cells: list[str]) -> list[str]:
    """Trim, collapse internal whitespace, strip BOM remnants and trailing colons."""
    out = []
    for cell in cells:
        name = (cell or "").replace("\ufeff", "").strip()
        name = re.sub(r"\s+", " ", name)
        name = name.rstrip(":：")
        out.append(name)
    return out


def slug(name: str) -> str:
    """A stable key for matching a header to its dictionary entry."""
    lowered = name.replace("\ufeff", "").strip().lower()
    lowered = re.sub(r"\s+", " ", lowered)
    lowered = lowered.replace("（", "(").replace("）", ")").replace("／", "/")
    return lowered


def discover_tables(input_dir: Path) -> list[Path]:
    """Candidate data tables: delimited text files under the input directory."""
    out = []
    for path in sorted(input_dir.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix.lower() in {".csv", ".tsv", ".txt", ".dat"}:
            out.append(path)
        elif path.suffix.lower() in {".xlsx", ".xlsm"}:
            out.append(path)
    return out
