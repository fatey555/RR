"""Build nanopublications and serialise them to N-Quads and TriG.

A nanopublication has a fixed shape: a head graph that points at three named
graphs — assertion, provenance, publication info. Each assertion carries its
subject, the controlled predicate, its object and its conditions; the provenance
carries the evidence quote with its page, bbox and character span; the publication
info carries the paper, authors, year and the digest of the file the claim came
from.

Two serialisations are emitted on purpose:

  * **N-Quads** — one triple per line, four terms, trivial for any downstream
    program to parse and for a checker to validate term by term.
  * **TriG** — the same triples grouped by graph, for humans and RDF tooling.

The vocabularies are local (`npx:`) because inventing IRIs in someone else's
namespace would be worse than defining ours and saying so. The namespace is
declared in the SKILL and README so a consumer can resolve it.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone

NANOPUB_BASE = "https://w3id.org/nanopub-lite"
NPX = "https://w3id.org/nanopub-lite/vocab#"
PROV = "http://www.w3.org/ns/prov#"
NP = "http://www.nanopub.org/nschema#"
DCT = "http://purl.org/dc/terms/"
XSD = "http://www.w3.org/2001/XMLSchema#"

SLUG = re.compile(r"[^a-z0-9]+")


def slug(text: str, limit: int = 48) -> str:
    cleaned = SLUG.sub("-", str(text).lower()).strip("-")
    return (cleaned[:limit] or "term")


def _escape_literal(value: str) -> str:
    text = str(value)
    text = text.replace("\\", "\\\\").replace('"', '\\"')
    text = text.replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")
    return text


def literal(value: str, datatype: str | None = None) -> str:
    body = f'"{_escape_literal(value)}"'
    return f"{body}^^<{datatype}>" if datatype else body


def iri(value: str) -> str:
    return f"<{value}>"


def paper_iri(meta: dict) -> str:
    digest = (meta.get("sha256") or "unknown")[:16]
    return f"{NANOPUB_BASE}/paper/{digest}"


def agent_iri(name: str = "nanopub-lite") -> str:
    return f"{NANOPUB_BASE}/agent/{slug(name)}"


def nanopub_iri(paper_sha: str, claim_text: str, quote: str) -> str:
    """Stable identifier: the same claim from the same file keeps the same IRI."""
    digest = hashlib.sha256(
        f"{paper_sha}|{claim_text}|{quote}".encode("utf-8")).hexdigest()[:24]
    return f"{NANOPUB_BASE}/np/{digest}"


def build(nanopublication_id: str, claim: dict, evidence: dict, meta: dict,
          created: str | None = None) -> dict:
    """One nanopublication object, before serialisation."""
    created = created or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    subject_iri = f"{NANOPUB_BASE}/entity/{slug(claim['subject'])}"
    relation_iri = f"{NPX}{claim['predicate']}"
    object_is_short = len(claim["object"]) <= 60 and " " not in claim["object"].strip()
    object_term = (iri(f"{NANOPUB_BASE}/entity/{slug(claim['object'])}")
                   if object_is_short else literal(claim["object"]))
    statement_iri = f"{nanopublication_id}#assertion"

    return {
        "nanopub_id": nanopublication_id,
        "head_graph": f"{nanopublication_id}#head",
        "assertion_graph": f"{nanopublication_id}#assertion",
        "provenance_graph": f"{nanopublication_id}#provenance",
        "pubinfo_graph": f"{nanopublication_id}#pubinfo",
        "claim": claim,
        "evidence": evidence,
        "meta": meta,
        "terms": {
            "subject": subject_iri,
            "predicate": relation_iri,
            "object": object_term,
            "statement": statement_iri,
        },
        "created": created,
    }


def _triples(nanopub: dict) -> list[tuple[str, str, str, str]]:
    """(subject, predicate, object, graph) for one nanopublication."""
    claim = nanopub["claim"]
    evidence = nanopub["evidence"]
    meta = nanopub["meta"]
    target = nanopub["terms"]
    head = iri(nanopub["head_graph"])
    assertion = iri(nanopub["assertion_graph"])
    provenance = iri(nanopub["provenance_graph"])
    pubinfo = iri(nanopub["pubinfo_graph"])
    article = iri(nanopub["nanopub_id"])

    out: list[tuple[str, str, str, str]] = [
        # head
        (article, iri(f"{NP}hasAssertion"), assertion, head),
        (article, iri(f"{NP}hasProvenance"), provenance, head),
        (article, iri(f"{NP}hasPublicationInfo"), pubinfo, head),
        # assertion: the direct triple plus its reification
        (iri(target["subject"]), iri(f"{target['predicate']}"), target["object"], assertion),
        (iri(target["statement"]), iri(f"{NPX}hasSubject"), iri(target["subject"]), assertion),
        (iri(target["statement"]), iri(f"{NPX}hasPredicate"), iri(target["predicate"]), assertion),
        (iri(target["statement"]), iri(f"{NPX}hasObject"), target["object"], assertion),
        (iri(target["statement"]), iri(f"{NPX}claimText"), literal(claim["text"]), assertion),
        (iri(target["statement"]), iri(f"{NPX}polarity"), literal(claim["polarity"]), assertion),
    ]
    for condition in claim.get("conditions") or []:
        out.append((iri(target["statement"]), iri(f"{NPX}condition"), literal(condition), assertion))
    for quantity in claim.get("quantities") or []:
        out.append((iri(target["statement"]), iri(f"{NPX}quantity"),
                    literal(f"{quantity['value']} {quantity['unit']}".strip()), assertion))

    # provenance
    article_paper = iri(paper_iri(meta))
    out.append((article, iri(f"{PROV}wasDerivedFrom"), article_paper, provenance))
    out.append((article, iri(f"{PROV}wasGeneratedBy"), iri(f"{NANOPUB_BASE}/activity/extraction"), provenance))
    out.append((iri(f"{NANOPUB_BASE}/activity/extraction"), iri(f"{PROV}used"), article_paper, provenance))
    out.append((article, iri(f"{NPX}hasEvidenceQuote"), literal(evidence["quote"]), provenance))
    out.append((article, iri(f"{NPX}hasSection"), literal(evidence.get("section") or ""), provenance))
    out.append((article, iri(f"{NPX}hasPage"),
                literal(str(evidence.get("page")), f"{XSD}integer"), provenance))
    bbox = evidence.get("bbox") or []
    out.append((article, iri(f"{NPX}hasBBox"),
                literal(",".join(f"{float(v):.1f}" for v in bbox) if len(bbox) == 4 else "",
                        f"{XSD}string"), provenance))
    out.append((article, iri(f"{NPX}hasCharSpan"),
                literal(f"{evidence.get('char_start', 0)}-{evidence.get('char_end', 0)}"), provenance))
    out.append((article, iri(f"{NPX}evidenceType"),
                literal(evidence.get("evidence_type", "direct")), provenance))
    out.append((article, iri(f"{NPX}extractionRule"), literal(evidence.get("rule", "")), provenance))

    # publication info
    out.append((article, iri(f"{PROV}generatedAtTime"),
                literal(nanopub["created"], f"{XSD}dateTime"), pubinfo))
    out.append((article, iri(f"{PROV}wasAttributedTo"), iri(agent_iri()), pubinfo))
    out.append((article, iri(f"{DCT}title"), literal(meta.get("title") or ""), pubinfo))
    for author in meta.get("authors") or []:
        out.append((article, iri(f"{NPX}author"), literal(author), pubinfo))
    if meta.get("year"):
        out.append((article, iri(f"{DCT}issued"), literal(str(meta["year"])), pubinfo))
    if meta.get("doi"):
        out.append((article, iri(f"{NPX}doi"), literal(meta["doi"]), pubinfo))
    out.append((article, iri(f"{NPX}paperSha256"), literal(meta.get("sha256") or ""), pubinfo))
    out.append((article, iri(f"{NPX}paperVersion"), literal(meta.get("version") or "v1"), pubinfo))
    return out


def to_nquads(nanopubs: list[dict]) -> str:
    lines = []
    for nanopub in nanopubs:
        for subject, predicate, obj, graph in _triples(nanopub):
            lines.append(f"{subject} {predicate} {obj} {graph} .")
    return "\n".join(sorted(lines)) + ("\n" if lines else "")


def to_trig(nanopubs: list[dict]) -> str:
    lines = [
        f"@prefix np: <{NP}> .",
        f"@prefix prov: <{PROV}> .",
        f"@prefix npx: <{NPX}> .",
        f"@prefix dct: <{DCT}> .",
        f"@prefix xsd: <{XSD}> .",
        "",
    ]
    for nanopub in nanopubs:
        grouped: dict[str, list[tuple[str, str, str]]] = {}
        for subject, predicate, obj, graph in _triples(nanopub):
            grouped.setdefault(graph, []).append((subject, predicate, obj))
        for graph, triples in grouped.items():
            lines.append(f"{graph} {{")
            for subject, predicate, obj in triples:
                lines.append(f"  {subject} {predicate} {obj} .")
            lines.append("}")
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def to_jsonl(nanopubs: list[dict]) -> str:
    import json
    rows = []
    for nanopub in nanopubs:
        claim = nanopub["claim"]
        evidence = nanopub["evidence"]
        meta = nanopub["meta"]
        rows.append({
            "nanopub_id": nanopub["nanopub_id"],
            "claim": {
                "text": claim["text"],
                "subject": claim["subject"],
                "predicate": claim["predicate"],
                "predicate_label": claim["predicate_label"],
                "object": claim["object"],
                "conditions": claim.get("conditions", []),
                "quantities": claim.get("quantities", []),
                "polarity": claim["polarity"],
            },
            "evidence": {
                "quote": evidence["quote"],
                "section": evidence.get("section"),
                "page": evidence.get("page"),
                "bbox": evidence.get("bbox"),
                "char_start": evidence.get("char_start"),
                "char_end": evidence.get("char_end"),
                "evidence_type": evidence.get("evidence_type", "direct"),
                "rule": evidence.get("rule"),
            },
            "source": {
                "title": meta.get("title"),
                "authors": meta.get("authors"),
                "year": meta.get("year"),
                "doi": meta.get("doi"),
                "sha256": meta.get("sha256"),
                "version": meta.get("version"),
            },
            "created": nanopub["created"],
            "graphs": {
                "head": nanopub["head_graph"],
                "assertion": nanopub["assertion_graph"],
                "provenance": nanopub["provenance_graph"],
                "pubinfo": nanopub["pubinfo_graph"],
            },
        })
    return "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + ("\n" if rows else "")
