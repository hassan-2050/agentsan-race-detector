"""Every method sees the same spans and returns a set of (resource, first, second)."""
from agentsan.detector import races as v1_races

from . import detector, rules

WINDOW = 1.0        # seconds; B2 flags conflicts that ran closer together than this


def ident(p):
    return p["resource"], p["first"], p["second"]


def b1_errors(spans, app_rules, run):
    return set()    # an error monitor reports failed runs; a passing trace contains no error to point at


def b2_timestamps(spans, app_rules, run):
    return {ident(p) for a, b, _, p in detector.conflicts(spans) if b["start"] - a["end"] < WINDOW}


def b3_rules_only(spans, app_rules, run):
    return set()    # rules evaluated on the final state of a passing run: nothing is violated


def b4_v1(spans, app_rules, run):
    old = [{**s, "links": s["links"] + s["version_links"], "sync": s["v1_sync"]} for s in spans]
    return {ident(p) for p in v1_races(old)}


def b5_v2_no_rules(spans, app_rules, run):
    return {ident(p) for p in detector.findings(spans)}


def b6_v2(spans, app_rules, run):
    return {ident(p) for p in rules.judge(detector.findings(spans), app_rules)}


METHODS = {"B1 error monitoring": b1_errors, "B2 timestamps": b2_timestamps, "B3 rules only": b3_rules_only,
           "B4 AgentSan V1": b4_v1, "B5 V2 without rules": b5_v2_no_rules, "B6 V2": b6_v2}
