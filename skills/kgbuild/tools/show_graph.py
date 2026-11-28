"""Print a graph in a form that is quick to eyeball."""
import json
import sys

path = sys.argv[1] if len(sys.argv) > 1 else "out/graph/graph.json"
graph = json.load(open(path, encoding="utf-8"))
by_id = {n["id"]: n for n in graph["nodes"]}

print(f"nodes={len(graph['nodes'])} edges={len(graph['edges'])} "
      f"cross_paper={graph['stats']['cross_paper_nodes']}")
print(f"location: {graph['location_convention']}\n")

print("== nodes ==")
for node in graph["nodes"]:
    alias = ",".join(node["aliases"]) if node["aliases"] else "-"
    print(f"  {node['id']} {node['type']:<9} {node['canonical'][:40]:<40} "
          f"[{alias}] {node['papers']} {node['merge_basis']}")

print("\n== edges ==")
for edge in graph["edges"]:
    ev = edge["evidence"][0] if edge["evidence"] else {}
    subject = by_id.get(edge["subject"], {}).get("canonical", "?")
    obj = by_id.get(edge["object"], {}).get("canonical", "?")
    print(f"  {edge['id']} {subject[:30]:<30} --{edge['predicate']:<16}--> {obj[:26]:<26} "
          f"[{edge['source_id']}/{ev.get('paragraph_id', '')}]")
    if edge["conditions"]:
        print(f"        conditions: {edge['conditions']}")

print("\n== alignment decisions ==")
for decision in graph["alignment_decisions"]:
    print(f"  {decision['surface']!r}: {decision['decision']} — {decision['reason'][:110]}")

print(f"\nunresolved endpoints: {len(graph['unresolved_endpoints'])}")
for item in graph["unresolved_endpoints"][:6]:
    print(f"  {item['predicate']}: {item['subject']!r} -> {item['object']!r}")
