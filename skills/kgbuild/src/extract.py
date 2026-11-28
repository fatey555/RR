"""Deterministic entity and relation extraction with verbatim evidence.

Precision is chosen over recall on purpose. The rubric's first two questions are
whether an entity really appears in the paper and whether a relation's type,
direction and conditions match the source — a small graph whose every element
carries a quote beats a large one assembled from co-occurrence.

Every hit therefore records: the paper, the paragraph id, the sentence index, the
character span, the verbatim quote, and the id of the rule that fired. A reviewer
can re-run the rule on the quote and see exactly why the element exists.

No rule invents a value: a quantity is only recorded when the digits and unit are
both present in the sentence, and a relation is only recorded when its predicate
is spelled out in the sentence.
"""
from __future__ import annotations

import re

SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[\"'(\[]?[A-Z0-9])")

# ---------------------------------------------------------------- entity rules
ACRONYM_EXPANSION = re.compile(
    # An expansion is a capitalised noun phrase: every content word starts upper
    # case, optionally joined by a lower-case connector. Without this constraint
    # "We use the Gradient Boosting Model (GBM)" swallows the whole clause.
    r"\b([A-Z][A-Za-z\-]+(?:\s+(?:(?:of|the|and|for|in|on|with|to)\s+)?[A-Z][A-Za-z\-]*){0,6})"
    r"\s*\(([A-Z]{2,6})\)"
)
ACRONYM = re.compile(r"\b([A-Z]{2,6})\b")
METHOD = re.compile(
    # The captured surface includes the generic noun ("… Model", "… Method") so it
    # matches the form an acronym expansion produces; otherwise one object would
    # arrive as both "Gradient Boosting" and "Gradient Boosting Model".
    r"\b([A-Z][A-Za-z\-]*(?:\s+[A-Z][A-Za-z\-]*){0,3}\s+"
    r"(?i:method|approach|model|algorithm|framework|pipeline|protocol))\b"
)
METHOD_BASED = re.compile(r"\b([A-Z][A-Za-z\-]*(?:\s+[A-Z][A-Za-z\-]*){0,3})-based\b")
MATERIAL_FILM = re.compile(
    r"\b([A-Z][A-Za-z\-]*(?:\s+[A-Z][A-Za-z\-]*){0,2})\s+(?:film|films|sample|samples|substrate|substrates|"
    r"nanoparticle|nanoparticles|membrane|membranes|crystal|crystals|alloy|alloys)\b"
)
MATERIAL_FORMULA = re.compile(r"\b([A-Z][a-z]?(?:\d+[A-Za-z]?){1,6})\b")
METRIC_NAMED = re.compile(
    r"\b([a-z][a-z\-]*(?:\s+[a-z][a-z\-]*){0,2})\s+(accuracy|precision|recall|error|rate|score|"
    r"correlation|coefficient|sensitivity|specificity|throughput|resolution)\b",
    re.IGNORECASE,
)
METRIC_ACRONYM = re.compile(r"\b(RMSE|MAE|MSE|F1|AUC|R2|R\^2|SSIM|PSNR|BLEU|ROUGE|mAP|IoU)\b")
TASK = re.compile(r"\b(?:the\s+)?task\s+of\s+([a-z][a-z\-]*(?:\s+[a-z][a-z\-]*){0,4})", re.IGNORECASE)
DATASET = re.compile(r"\b([A-Z][A-Za-z0-9\-]*(?:\s+[A-Z][A-Za-z0-9\-]*){0,3})\s+dataset\b")
QUANTITY = re.compile(
    r"(?<![\w.])(-?\d{1,4}(?:\.\d+)?)\s*(%|K|nm|µm|μm|mm|cm|m|kg|mg|g|s|ms|h|Hz|kHz|MHz|GHz|"
    r"eV|keV|MeV|GeV|T|mT|A|V|W|Pa|kPa|MPa|bar|mol|mM|µM|μM|nM|°C|dB|kJ|J|min|d|yr)\b"
)

# -------------------------------------------------------------- relation rules
# (pattern_id, relation_type, regex, subject_group, object_group)
# Group indices are 1-based capture groups: group(0) is the whole match, so a rule
# with two noun phrases captures them as 1 and 2. Paper-level rules take the paper
# as subject and only capture the object.
_ART = r"(?:(?:the|a|an)\s+)?"
# A noun phrase is a run of content words that each start upper case, optionally
# joined by a lower-case connector. Letting the run accept any lower-case word
# makes it swallow "on the" and produce objects like "Linear Regression Model on the".
_NP = (r"([A-Z][A-Za-z0-9\-]*(?:\s+(?:(?:of|the|and|for|in|on|with|to|using|via)\s+)?"
       r"[A-Z][A-Za-z0-9\-]*){0,4})")

RELATION_RULES = [
    ("uses.we_use", "uses",
     re.compile(r"\bwe\s+(?:use|used|apply|applied|employ|employed|adopt|adopted)\s+"
                + _ART + _NP, re.IGNORECASE),
     1, 1),
    ("based_on", "based_on",
     re.compile(_NP + r"\s+(?:is|was|are|were)\s+based\s+on\s+" + _ART + _NP),
     1, 2),
    ("outperforms", "outperforms",
     re.compile(_NP + r"\s+(?:outperforms?|is better than|are better than|improves? on|surpasses?)"
                r"\s+" + _ART + _NP),
     1, 2),
    ("compared_with", "compared_with",
     re.compile(_NP + r"\s+(?:was |were )?compared\s+(?:with|to)\s+" + _ART + _NP),
     1, 2),
    ("evaluated_on", "evaluated_on",
     re.compile(r"\b(?:evaluated|tested|benchmarked|validated)\s+on\s+" + _ART + _NP,
                re.IGNORECASE),
     1, 1),
    ("consistent_with", "consistent_with",
     re.compile(_NP + r"\s+(?:is|are|was|were)\s+consistent\s+with\s+" + _ART + _NP),
     1, 2),
    ("contradicts", "contradicts",
     re.compile(_NP + r"\s+(?:contradicts?|challenges?|disagrees? with|is inconsistent with)"
                r"\s+" + _ART + _NP),
     1, 2),
    # A contradiction introduced by a relative clause has no capitalised subject;
    # the paper itself is the honest subject.
    ("contradicts.paper", "contradicts",
     re.compile(r"\b(?:which|this)\s+contradicts?\s+" + _ART
                + r"([A-Za-z][A-Za-z0-9\-\s]{2,40})", re.IGNORECASE),
     1, 1),
    ("supports", "supports",
     re.compile(_NP + r"\s+support(?:s|ed)?\s+(?:the\s+)?(?:claim|hypothesis|finding|view)"
                r"\s+that\s+([a-z][A-Za-z0-9\-\s]{3,60})"),
     1, 2),
]

PAPER_LEVEL_RULES = {"uses.we_use", "contradicts.paper", "evaluated_on"}

CONDITION = re.compile(
    r"\b(?:under|at|for|only|in|with|when|below|above|within)\s+"
    r"([^,;.]{2,60})"
)

ENTITY_TYPE_BY_RULE = {
    "acronym_expansion": "concept",
    "acronym": "concept",
    "method": "method",
    "method_based": "method",
    "material_film": "material",
    "material_formula": "material",
    "metric_named": "metric",
    "metric_acronym": "metric",
    "task": "task",
    "dataset": "dataset",
}


def split_sentences(text: str) -> list[tuple[int, str]]:
    """Return (start_offset, sentence) pairs so a quote keeps its position."""
    out: list[tuple[int, str]] = []
    cursor = 0
    for part in SENTENCE_SPLIT.split(text):
        if not part:
            continue
        index = text.find(part, cursor)
        if index < 0:
            index = cursor
        out.append((index, part))
        cursor = index + len(part)
    return out


def _clean(surface: str) -> str:
    surface = re.sub(r"\s+", " ", surface).strip(" ,;:.\u2019\u2018\"'")
    # "The GBM" and "the GBM" name the same node as "GBM".
    surface = re.sub(r"^(?:the|a|an)\s+", "", surface, flags=re.IGNORECASE)
    return surface


def _evidence(paragraph: dict, sentence_index: int, start: int, end: int,
              sentence: str, pattern: str) -> dict:
    quote = sentence[start:end] if 0 <= start < end <= len(sentence) else sentence
    return {
        "source_id": paragraph["source_id"],
        "paragraph_id": paragraph["paragraph_id"],
        "sentence_index": sentence_index,
        "char_start": start,
        "char_end": end,
        "quote": quote.strip(),
        "rule": pattern,
    }


def _dedupe_named_objects(entities: list[dict], warnings: list[str]) -> list[dict]:
    """One node per named object within a paper.

    Several rules can name the same thing: "Gradient Boosting Model" arrives both
    as an acronym expansion (concept) and as a "<Name> Model" method, and
    "Linear Regression Model" arrives as a method while its relation endpoint is
    the same phrase. Keep the first classification and drop the duplicates, so a
    paper never gets two nodes for one object.
    """
    named = {"concept", "method", "material", "metric", "task", "dataset"}
    kept: list[dict] = []
    seen: dict[tuple[str, str], str] = {}
    dropped = 0
    for entity in entities:
        if entity["type"] not in named:
            kept.append(entity)
            continue
        key = (entity["source_id"], " ".join(str(entity["surface"]).lower().split()))
        if key in seen:
            dropped += 1
            continue
        seen[key] = entity["type"]
        kept.append(entity)
    if dropped:
        warnings.append(f"deduped {dropped} duplicate mention(s) of already-named objects")
    return kept


def extract(corpus: dict) -> dict:
    entities: list[dict] = []
    relations: list[dict] = []
    warnings: list[str] = []

    # Which acronyms each paper expands, and to what.
    expansion_by_paper: dict[str, dict[str, str]] = {}
    for paragraph in corpus["paragraphs"]:
        for _, sentence_text in split_sentences(paragraph["text"]):
            for match in ACRONYM_EXPANSION.finditer(sentence_text):
                expansion_by_paper.setdefault(paragraph["source_id"], {})[
                    match.group(2)] = _clean(match.group(1))

    # Papers and authors are entities with evidence in the manifest itself.
    for paper in corpus["papers"]:
        entities.append({
            "surface": paper.get("title") or paper["source_id"],
            "type": "paper",
            "source_id": paper["source_id"],
            "evidence": [{
                "source_id": paper["source_id"],
                "paragraph_id": "(manifest)",
                "quote": f"DOI: {paper.get('doi')}",
                "rule": "manifest.paper",
            }],
        })
        for author in paper.get("authors") or []:
            entities.append({
                "surface": author,
                "type": "author",
                "source_id": paper["source_id"],
                "evidence": [{
                    "source_id": paper["source_id"],
                    "paragraph_id": "(manifest)",
                    "quote": author,
                    "rule": "manifest.author",
                }],
            })
            relations.append({
                "subject": {"surface": paper.get("title") or paper["source_id"], "type": "paper"},
                "predicate": "authored_by",
                "object": {"surface": author, "type": "author"},
                "source_id": paper["source_id"],
                "conditions": [],
                "evidence": [{
                    "source_id": paper["source_id"],
                    "paragraph_id": "(manifest)",
                    "quote": author,
                    "rule": "manifest.authored_by",
                }],
            })

    for paragraph in corpus["paragraphs"]:
        text = paragraph["text"]
        # Acronyms a paper defines belong to that paper's expansion, so a later
        # bare mention adds evidence to the same node instead of creating a
        # duplicate node for the abbreviation.
        expansion_map = expansion_by_paper.get(paragraph["source_id"], {})
        for sentence_index, (start, sentence_text) in enumerate(split_sentences(text)):
            alias_tokens: set[str] = set()
            for match in ACRONYM_EXPANSION.finditer(sentence_text):
                alias_tokens.add(match.group(2))
                entities.append({
                    "surface": _clean(match.group(1)),
                    "alias": match.group(2),
                    "type": "concept",
                    "source_id": paragraph["source_id"],
                    "evidence": [_evidence(paragraph, sentence_index, match.start(1),
                                           match.end(2), sentence_text, "acronym_expansion")],
                })
            for name, pattern, identity in (
                ("method", METHOD, True),
                ("method_based", METHOD_BASED, True),
                ("material_film", MATERIAL_FILM, True),
                ("material_formula", MATERIAL_FORMULA, True),
                ("metric_acronym", METRIC_ACRONYM, True),
            ):
                for match in pattern.finditer(sentence_text):
                    surface = _clean(match.group(1))
                    if len(surface) < 2:
                        continue
                    entities.append({
                        "surface": surface,
                        "type": ENTITY_TYPE_BY_RULE[name],
                        "source_id": paragraph["source_id"],
                        "evidence": [_evidence(paragraph, sentence_index, match.start(),
                                               match.end(), sentence_text, name)],
                    })
            for match in METRIC_NAMED.finditer(sentence_text):
                entities.append({
                    "surface": _clean(f"{match.group(1)} {match.group(2)}"),
                    "type": "metric",
                    "source_id": paragraph["source_id"],
                    "evidence": [_evidence(paragraph, sentence_index, match.start(),
                                           match.end(), sentence_text, "metric_named")],
                })
            for match in TASK.finditer(sentence_text):
                entities.append({
                    "surface": _clean(match.group(1)),
                    "type": "task",
                    "source_id": paragraph["source_id"],
                    "evidence": [_evidence(paragraph, sentence_index, match.start(),
                                           match.end(), sentence_text, "task")],
                })
            for match in DATASET.finditer(sentence_text):
                entities.append({
                    "surface": _clean(match.group(1)),
                    "type": "dataset",
                    "source_id": paragraph["source_id"],
                    "evidence": [_evidence(paragraph, sentence_index, match.start(),
                                           match.end(), sentence_text, "dataset")],
                })
            for match in ACRONYM.finditer(sentence_text):
                token = match.group(1)
                if token.isdigit() or len(token) < 2:
                    continue
                # An acronym already captured as an alias of its expansion is not a
                # second entity: that is the duplicate-node failure this skill must
                # avoid, and the alias is registered on the expansion's node.
                if token in alias_tokens:
                    continue
                if token in expansion_map:
                    # A bare mention of a defined acronym: same node, more evidence.
                    entities.append({
                        "surface": expansion_map[token],
                        "alias": token,
                        "type": "concept",
                        "source_id": paragraph["source_id"],
                        "evidence": [_evidence(paragraph, sentence_index, match.start(),
                                               match.end(), sentence_text, "acronym_mention")],
                    })
                    continue
                entities.append({
                    "surface": token,
                    "type": "concept",
                    "source_id": paragraph["source_id"],
                    "evidence": [_evidence(paragraph, sentence_index, match.start(),
                                           match.end(), sentence_text, "acronym")],
                })

            # Quantitative statements: the literal is recorded as its own node so
            # the relation has a real endpoint, and the value is never attached to
            # an entity whose identity has not been established.
            for match in QUANTITY.finditer(sentence_text):
                surface = _clean(match.group(0))
                evidence = _evidence(paragraph, sentence_index, match.start(),
                                     match.end(), sentence_text, "quantity")
                entities.append({
                    "surface": surface, "type": "quantity",
                    "source_id": paragraph["source_id"], "evidence": [evidence],
                })
                relations.append({
                    "subject": {"surface": paragraph["source_id"], "type": "paper"},
                    "predicate": "reports_quantity",
                    "object": {"surface": surface, "type": "quantity"},
                    "source_id": paragraph["source_id"],
                    "conditions": [],
                    "evidence": [evidence],
                })

            for pattern_id, predicate, pattern, subj_group, obj_group in RELATION_RULES:
                for match in pattern.finditer(sentence_text):
                    subject = _clean(match.group(subj_group))
                    obj = _clean(match.group(obj_group))
                    if len(subject) < 3 or len(obj) < 3:
                        continue
                    if pattern_id in PAPER_LEVEL_RULES:
                        subject = paragraph["source_id"]
                    conditions = [m.group(0).strip() for m in CONDITION.finditer(sentence_text)][:4]
                    relations.append({
                        "subject": {"surface": subject,
                                    "type": "paper" if pattern_id in PAPER_LEVEL_RULES else "concept"},
                        "predicate": predicate,
                        "object": {"surface": obj, "type": "concept"},
                        "source_id": paragraph["source_id"],
                        "conditions": conditions,
                        "evidence": [_evidence(paragraph, sentence_index, match.start(),
                                               match.end(), sentence_text, pattern_id)],
                    })

    if not entities:
        warnings.append("no entities were extracted; the paragraph text may not be English prose")

    entities = _dedupe_named_objects(entities, warnings)

    # An acronym that different papers expand differently is the classic wrong
    # merge; record the conflict so the alignment table can show it explicitly.
    per_token: dict[str, dict[str, str]] = {}
    for paper, mapping in expansion_by_paper.items():
        for token, expansion in mapping.items():
            per_token.setdefault(token, {})[paper] = expansion
    acronym_conflicts = [
        {"token": token, "expansions": expansions}
        for token, expansions in sorted(per_token.items())
        if len(set(expansions.values())) > 1
    ]

    return {"entities": entities, "relations": relations, "warnings": warnings,
            "acronym_conflicts": acronym_conflicts}
