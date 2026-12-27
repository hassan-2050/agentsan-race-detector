"""Application rules, kept outside the detector as plain data.

{"id": ..., "kind": ..., "resources": [...], "says": ...}
  limit      a shared capacity: whoever comes first can take what others need     -> order matters
  exclusive  something only one party may hold                                     -> order matters
  precedes   one job must finish before another                                    -> order matters
  complete   nothing may be lost, any order is fine                                -> order does not matter
"""
ORDER_MATTERS = {"limit", "exclusive", "precedes"}


def judge(findings, rules):
    """Keep every race. Keep an `order` finding only where a rule says that order matters. Attach the rules at stake."""
    out = []
    for f in findings:
        hit = [r for r in rules if f["resource"] in r["resources"]]
        if f["finding"] == "race" or any(r["kind"] in ORDER_MATTERS for r in hit):
            out.append({**f, "rules": [r["id"] for r in hit], "advice": advise(f, hit)})
    return out


def advise(f, rules):
    """Deterministic advice. It is a proposal until forced runs validate it."""
    if f["finding"] == "order" or any(r["kind"] == "precedes" for r in rules):
        return "required dependency: make one agent wait for the other's message"
    if any(r["kind"] in ORDER_MATTERS for r in rules):
        return "version check, plus a required dependency if one agent has priority"
    return "version check or atomic append" if "W" in f["kind"][1] or f["kind"] == "WR" else "required dependency"
