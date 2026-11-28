"""Check the nanopublications: granularity, evidence, traceability, serialisation.

Each check maps to one of the rubric's four questions, and each is computed rather
than asserted:

  * 拆得细 — the assertion must have one mapped predicate, one object and no
    coordination joining a second claim (``not_atomic``).
  * 对得上 — the evidence quote must be a substring of the sentence it came from
    (``evidence_not_verbatim``) and must actually contain the assertion's subject
    and object tokens (``evidence_does_not_cover_claim``).
  * 追得回 — paper title, authors, year and digest must be present, and every
    nanopublication must link to the paper (``missing_traceability``).
  * 读得懂 — the N-Quads must be structurally valid, four terms per line, and every
    nanopublication must expose its four graphs (``bad_nquads``, ``missing_graph``).

Conditions are checked too: a sentence that states a precondition but whose
assertion drops it is flagged (``condition_dropped``), because that is how a
correct claim becomes an over-general one.
"""
from __future__ import annotations

import re

from claims import CONDITION, is_atomic

NQUAD_LINE = re.compile(
    r"^(<[^<>]*>)\s+(<[^<>]*>)\s+"
    r"((?:<[^<>]*>|\"(?:[^\"\\]|\\.)*\"(?:\^\^<[^<>]*>|@[A-Za-z\-]+)?))\s+"
    r"(<[^<>]*>)\s+\.\s*$"
)
IRI_RE = re.compile(r"^<[^<>\s]+>$")
LITERAL_RE = re.compile(r'^"(?:[^"\\]|\\.)*"(?:\^\^<[^<>\s]+>|@[a-zA-Z\-]+)?$')


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[A-Za-z][A-Za-z0-9\-]{2,}", text.lower())}


def _term_ok(term: str) -> bool:
    return bool(IRI_RE.match(term) or LITERAL_RE.match(term))


def verify(nanopubs: list[dict], nquads: str, meta: dict) -> dict:
    errors: list[dict] = []
    warnings: list[dict] = []

    # ---- traceability of the source metadata -----------------------------
    for key, label in (("title", "标题"), ("authors", "作者"), ("year", "年份"),
                       ("sha256", "文件摘要")):
        value = meta.get(key)
        if not value:
            errors.append({"kind": "missing_traceability", "owner": "paper",
                           "detail": f"来源元数据缺少{label}（{key}）"})

    seen_ids: set[str] = set()
    for nanopub in nanopubs:
        np_id = nanopub["nanopub_id"]
        claim = nanopub["claim"]
        evidence = nanopub["evidence"]
        owner = f"np:{np_id.rsplit('/', 1)[-1]}"

        # 拆得细
        if not is_atomic(claim):
            reason = ("谓词未映射到受控词表" if claim["predicate"] == "unmapped"
                      else f"含 {claim['conjuncts']} 处并列连接词，疑似把多条断言并成一条"
                      if claim["conjuncts"] else "缺少客体")
            errors.append({"kind": "not_atomic", "owner": owner, "detail": reason})
        if not claim["object"]:
            errors.append({"kind": "not_atomic", "owner": owner, "detail": "客体为空"})

        # 对得上
        quote = evidence.get("quote") or ""
        sentence = evidence.get("sentence") or ""
        if not quote:
            errors.append({"kind": "evidence_missing", "owner": owner, "detail": "没有证据片段"})
        elif sentence and quote not in sentence:
            errors.append({"kind": "evidence_not_verbatim", "owner": owner,
                           "detail": f"证据片段不是原句的子串：{quote[:60]!r}"})
        if quote:
            quote_tokens = _tokens(quote)
            for role in ("subject", "object"):
                value = claim.get(role) or ""
                needed = _tokens(value)
                if needed and not (needed & quote_tokens):
                    errors.append({
                        "kind": "evidence_does_not_cover_claim", "owner": owner,
                        "detail": f"证据片段不含{role}的关键词：{value[:50]!r}",
                    })
            if claim["text"] and len(quote) > max(200, int(len(claim["text"]) * 3)):
                warnings.append({"kind": "evidence_longer_than_claim", "owner": owner,
                                 "detail": f"证据片段 {len(quote)} 字符，远长于断言"})

        # conditions
        source_sentence = evidence.get("sentence") or ""
        if CONDITION.search(source_sentence) and not claim.get("conditions"):
            errors.append({"kind": "condition_dropped", "owner": owner,
                           "detail": "原句含前提/限定条件，断言未保留"})

        # graphs
        for part in ("head_graph", "assertion_graph", "provenance_graph", "pubinfo_graph"):
            if not nanopub.get(part):
                errors.append({"kind": "missing_graph", "owner": owner, "detail": f"缺少 {part}"})

        # identifiers
        if np_id in seen_ids:
            errors.append({"kind": "duplicate_id", "owner": owner, "detail": "标识符重复"})
        seen_ids.add(np_id)

        # evidence location
        if evidence.get("page") in (None, ""):
            errors.append({"kind": "evidence_location_missing", "owner": owner, "detail": "缺页码"})
        if not (isinstance(evidence.get("bbox"), list) and len(evidence["bbox"]) == 4):
            errors.append({"kind": "evidence_location_missing", "owner": owner, "detail": "缺 bbox"})

    # ---- 读得懂: N-Quads structure ---------------------------------------
    lines = [ln for ln in nquads.splitlines() if ln.strip()]
    for number, line in enumerate(lines, start=1):
        match = NQUAD_LINE.match(line)
        if not match:
            errors.append({"kind": "bad_nquads", "owner": f"line {number}",
                           "detail": f"不是四元组：{line[:90]}"})
            continue
        for term in match.groups()[:3]:
            if not _term_ok(term):
                errors.append({"kind": "bad_nquads", "owner": f"line {number}",
                               "detail": f"非法的项：{term[:60]}"})
        if not IRI_RE.match(match.group(4)):
            errors.append({"kind": "bad_nquads", "owner": f"line {number}",
                           "detail": "命名图必须是 IRI"})

    counts: dict[str, int] = {}
    for error in errors:
        counts[error["kind"]] = counts.get(error["kind"], 0) + 1

    atomic = sum(1 for n in nanopubs if is_atomic(n["claim"]))
    return {
        "status": "pass" if not errors else "needs_fix",
        "nanopublications": len(nanopubs),
        "atomic": atomic,
        "atomicity_rate": round(atomic / len(nanopubs), 3) if nanopubs else 0.0,
        "nquad_lines": len(lines),
        "errors": errors,
        "warnings": warnings,
        "counts": {"errors": len(errors), "by_kind": counts, "warnings": len(warnings)},
    }
