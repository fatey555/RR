"""Compose the four parts of an introduction, with an evidence record per sentence.

The writer does not paraphrase the corpus into flowing prose; it **quotes each work's
own sentence** and cites it, then adds connective text that carries no factual
content. That is why a restatement can be checked against the source at all: it is
the source's words, and the checker looks for exactly those words.

Every sentence is emitted with a claim record:

    {claim_id, section, text, kind, evidence: [{kind, id, field, snippet}]}

``kind`` is ``corpus`` (a cited work's own words), ``self`` (a field of this paper's
material) or ``judgment`` (the author must own it; never presented as fact).
"""
from __future__ import annotations

import re

import group as group_mod

SECTION_ORDER = [
    ("background", "研究背景"),
    ("related", "相关工作"),
    ("gap", "研究空白"),
    ("contribution", "贡献"),
]


class Writer:
    def __init__(self, self_material: dict, corpus: list[dict], groups: list[dict]):
        self.self_material = self_material
        self.corpus = corpus
        self.groups = groups
        self.by_id = {item["id"]: item for item in corpus}
        self.claims: list[dict] = []

    # ------------------------------------------------------------------ helpers
    def _add(self, section: str, text: str, kind: str, evidence: list[dict]) -> str:
        claim_id = f"k{len(self.claims) + 1:03d}"
        self.claims.append({
            "claim_id": claim_id,
            "section": section,
            "text": text,
            "kind": kind,
            "evidence": evidence,
            "citation_numbers": [e["number"] for e in evidence if e.get("number")],
        })
        return claim_id

    def _cite(self, item: dict) -> str:
        return f"[{item['number']}]"

    # ----------------------------------------------------------------- sections
    def background(self) -> list[str]:
        out: list[str] = []
        problem = (self.self_material.get("problem") or "").strip()
        routed = [g for g in self.groups if g["size"] >= 1]
        if not routed:
            return out

        # Anchor the background on the cited works themselves, not on importance talk.
        lead_items = [self.by_id[g["members"][0]["id"]] for g in routed[:2] if g["members"]]
        lead_items = [i for i in lead_items if i]
        if lead_items:
            refs = "".join(self._cite(item) for item in lead_items)
            route_names = "、".join(g["route"] for g in routed[:2])
            text = f"围绕这一问题，现有研究主要沿 {route_names} 两条路线展开{refs}。"
            out.append(text)
            self._add("background", text, "corpus", [
                # The snippet must be words the item actually contains; a route label
                # is our metadata, not the work's own statement.
                {"kind": "corpus", "id": item["id"], "number": item["number"],
                 "field": "title", "snippet": item["title"]}
                for item in lead_items
            ])
        if problem:
            text = f"本文关注的具体问题是：{problem}"
            out.append(text)
            self._add("background", text, "self",
                      [{"kind": "self", "field": "problem", "snippet": problem}])
        return out

    def related(self) -> list[str]:
        out: list[str] = []
        for group in self.groups:
            if not group["members"]:
                continue
            heading = f"在 {group['route']} 路线上，"
            first = group["members"][0]
            item = self.by_id[first["id"]]
            if first["claim"]:
                text = f"{heading}{item['title']} 报告了：{first['claim']}{self._cite(item)}"
                out.append(text)
                self._add("related", text, "corpus", [
                    {"kind": "corpus", "id": item["id"], "number": item["number"],
                     "field": "claim", "snippet": first["claim"]},
                ])
            for member in group["members"][1:]:
                item = self.by_id[member["id"]]
                if member["claim"]:
                    text = f"{item['title']} 则给出：{member['claim']}{self._cite(item)}"
                    out.append(text)
                    self._add("related", text, "corpus", [
                        {"kind": "corpus", "id": item["id"], "number": item["number"],
                         "field": "claim", "snippet": member["claim"]},
                    ])
            # Same dimension across the group: the conditions each claim depends on.
            conditional = [m for m in group["members"] if m["conditions"]]
            if len(conditional) >= 2:
                parts = []
                evidence = []
                for member in conditional[:2]:
                    item = self.by_id[member["id"]]
                    parts.append(f"{item['title']} 的结论限定于「{member['conditions'][0]}」{self._cite(item)}")
                    evidence.append({"kind": "corpus", "id": item["id"],
                                     "number": item["number"], "field": "conditions",
                                     "snippet": member["conditions"][0]})
                text = "就适用条件而言，" + "；".join(parts) + "。"
                out.append(text)
                self._add("related", text, "corpus", evidence)
            # Same dimension again: what each work says it does not cover.
            limited = [m for m in group["members"] if m["limitations"]]
            if limited:
                parts = []
                evidence = []
                for member in limited[:2]:
                    item = self.by_id[member["id"]]
                    parts.append(f"{item['title']} 也指出「{member['limitations'][0]}」{self._cite(item)}")
                    evidence.append({"kind": "corpus", "id": item["id"],
                                     "number": item["number"], "field": "limitation",
                                     "snippet": member["limitations"][0]})
                text = "就局限而言，" + "；".join(parts) + "。"
                out.append(text)
                self._add("related", text, "corpus", evidence)
        return out

    def gap(self) -> list[str]:
        out: list[str] = []
        limitations = group_mod.shared_limitations(self.groups)
        if not limitations:
            return out
        # The gap is the union of what the cited works say they cannot do.
        chosen = limitations[:2]
        parts = []
        evidence = []
        for entry in chosen:
            item = self.by_id[entry["id"]]
            parts.append(f"{item['title']} 受限于「{entry['text']}」{self._cite(item)}")
            evidence.append({"kind": "corpus", "id": item["id"], "number": item["number"],
                             "field": "limitation", "snippet": entry["text"]})
        text = "综合来看，" + "；".join(parts) + "。这些限制共同划出了尚未解决的部分。"
        out.append(text)
        self._add("gap", text, "corpus", evidence)

        method = (self.self_material.get("method") or "").strip()
        if method:
            text = f"本文以此为空白的切入点：{method}"
            out.append(text)
            self._add("gap", text, "self", [{"kind": "self", "field": "method", "snippet": method}])
        return out

    def contribution(self) -> list[str]:
        out: list[str] = []
        method = (self.self_material.get("method") or "").strip()
        if method:
            text = f"本文的方法为：{method}"
            out.append(text)
            self._add("contribution", text, "self",
                      [{"kind": "self", "field": "method", "snippet": method}])
        results = self.self_material.get("results") or []
        if isinstance(results, str):
            results = [{"name": "main result", "value": results}]
        for index, result in enumerate(results[:4], start=1):
            if isinstance(result, dict):
                name = result.get("name") or result.get("metric") or ""
                value = result.get("value") or result.get("result") or ""
                figure = result.get("figure") or result.get("table") or ""
                snippet = f"{name} {value}".strip()
                where = f"（对应 {figure}）" if figure else ""
                text = f"贡献 {index}：{name} 达到 {value}{where}。"
            else:
                snippet = str(result)
                text = f"贡献 {index}：{snippet}。"
            out.append(text)
            self._add("contribution", text, "self",
                      [{"kind": "self", "field": f"results[{index - 1}]", "snippet": snippet}])
        return out


def k(_: str) -> str:
    return ""


def compose(self_material: dict, corpus: list[dict], groups: list[dict]) -> dict:
    writer = Writer(self_material, corpus, groups)
    sections = {
        "background": writer.background(),
        "related": writer.related(),
        "gap": writer.gap(),
        "contribution": writer.contribution(),
    }

    lines = []
    title = (self_material.get("title") or "引言与相关工作").strip()
    lines.append(f"# {title}")
    lines.append("")
    lines.append("> 本草稿中每一句都带证据记录：引用落在语料条目上，转述是原文句子。"
                 "标注为「作者判断」的句子需作者确认后方可作为事实。")
    lines.append("")
    for index, (key, label) in enumerate(SECTION_ORDER, start=1):
        lines.append(f"## {index}. {label}")
        lines.append("")
        if not sections[key]:
            lines.append("材料不足以支撑该部分，未生成内容。")
            lines.append("")
            continue
        for sentence in sections[key]:
            lines.append(sentence)
        lines.append("")
    return {"markdown": "\n".join(lines).rstrip() + "\n",
            "claims": writer.claims, "sections": sections}
