"""AgentSan V2 core. Knows nothing about any application or model.

Input: tool spans {id, agent, op, start, reads, writes, links, version_links, checked, atomic}.
  links          span ids of messages this step had to wait for (required order)
  version_links  the write a version check happened to follow (observed order only, never used as ordering here)
  checked        this write is refused if the data changed since the agent read it
  atomic         this write is a commutative append; two of them on one resource do not conflict

Two findings:
  race   unordered conflict that nothing protects: an update can be lost or a read can be stale
  order  every write involved is version-checked, so no update is lost, but nothing decides who goes first
V1 treated the second kind as safe. That is the blind spot its forced runs exposed.

Cost: O(n^2) pairs for n tool spans, plus clocks in O(n * agents). Sound only for the accesses that tools declare.
"""
from agentsan.detector import clocks, key


def protected_reads(spans):
    """Reads whose agent later makes a version-checked write to the same resource: a stale value is refused."""
    out = set()
    for a in spans:
        for r in a["reads"]:
            if any(b["agent"] == a["agent"] and b["start"] > a["start"] and b.get("checked") and r in b["writes"] for b in spans):
                out.add((a["id"], r))
    return out


def conflicts(spans):
    """Every cross-agent pair on one resource with at least one write. The candidate universe for ground truth."""
    spans = sorted(spans, key=lambda s: s["start"])
    names = key(spans)
    for n, a in enumerate(spans):
        for b in spans[n + 1:]:
            if a["agent"] == b["agent"]:
                continue
            for r in sorted((set(a["writes"]) & set(b["writes"] + b["reads"])) | (set(a["reads"]) & set(b["writes"]))):
                yield a, b, r, {"resource": r, "first": names[a["id"]], "second": names[b["id"]], "first_id": a["id"], "second_id": b["id"],
                                "kind": ("W" if r in a["writes"] else "R") + ("W" if r in b["writes"] else "R")}


def findings(spans, use_order=True):
    vc, index = clocks(spans)       # program order + required messages only
    safe, out = protected_reads(spans), []
    for a, b, r, pair in conflicts(spans):
        if use_order and (vc[b["id"]].get(a["agent"], 0) >= index[a["id"]] or vc[a["id"]].get(b["agent"], 0) >= index[b["id"]]):
            continue
        if a.get("atomic") and b.get("atomic") and pair["kind"] == "WW":
            continue
        guarded = all((r in s["writes"] and s.get("checked")) or (s["id"], r) in safe for s in (a, b))
        out.append({**pair, "finding": "order" if guarded else "race"})
    return out


def pair_id(p):
    return f"{p['resource']}|{p['first']}|{p['second']}"
