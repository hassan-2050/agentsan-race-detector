"""Predict races from a trace that passed.

Input: tool spans as dicts {id, agent, op, start, reads, writes, links, sync}. `links` are span ids this span
waited for. Happens-before = program order inside an agent + links. Spawn and join edges connect every
agent to the orchestrator only, so they order nothing between siblings and need no clock entry here;
spans of the orchestrator itself carry spawned_before / joined_after through `links` like any other.
Two spans race if they touch the same resource, at least one writes, and neither happens before the other.
"""
from collections import defaultdict


def clocks(spans):
    """Vector clock per span id: {agent: number of that agent's events known to have happened}."""
    by_id, prev, index = {s["id"]: s for s in spans}, {}, {}
    lanes = defaultdict(list)
    for s in sorted(spans, key=lambda s: s["start"]):
        lane = lanes[s["agent"]]
        prev[s["id"]] = lane[-1] if lane else None
        lane.append(s["id"])
        index[s["id"]] = len(lane)
    vc, active = {}, set()

    def visit(i):
        if i in vc:
            return vc[i]
        if i in active:
            raise ValueError(f"cycle in happens-before at {i}")
        active.add(i)
        c = {}
        for p in [prev[i], *by_id[i].get("links", ())]:
            if p in by_id:
                for a, n in visit(p).items():
                    c[a] = max(c.get(a, 0), n)
        c[by_id[i]["agent"]] = index[i]
        active.discard(i)
        vc[i] = c
        return c
    for i in by_id:
        visit(i)
    return vc, index


def key(spans):
    """Stable identity across runs: agent/tool#occurrence."""
    seen, out = defaultdict(int), {}
    for s in sorted(spans, key=lambda s: s["start"]):
        k = f"{s['agent']}/{s['op']}"
        seen[k] += 1
        out[s["id"]] = f"{k}#{seen[k]}"
    return out


def races(spans):
    """Unordered conflicting pairs, `first` being the one that ran first in this trace."""
    spans = sorted(spans, key=lambda s: s["start"])
    vc, index = clocks(spans)
    names, out = key(spans), []
    for n, a in enumerate(spans):
        for b in spans[n + 1:]:
            if a["agent"] == b["agent"]:
                continue
            # Optimistic reads are re-validated by the version check of the write that follows them.
            if "optimistic" in (a.get("sync"), b.get("sync")):
                continue
            hit = (set(a["writes"]) & set(b["writes"] + b["reads"])) | (set(a["reads"]) & set(b["writes"]))
            ordered = vc[b["id"]].get(a["agent"], 0) >= index[a["id"]] or vc[a["id"]].get(b["agent"], 0) >= index[b["id"]]
            if hit and not ordered:
                for r in sorted(hit):
                    out.append({"resource": r, "first": names[a["id"]], "second": names[b["id"]],
                                "first_id": a["id"], "second_id": b["id"],
                                "kind": ("W" if r in a["writes"] else "R") + ("W" if r in b["writes"] else "R")})
    return out


def pair_id(p):
    return f"{p['resource']}|{p['first']}|{p['second']}"
