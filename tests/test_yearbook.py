import asyncio
import json

import pytest

from agentsan import yearbook
from agentsan.detector import pair_id, races
from agentsan.yearbook import Night

FAST = {"page_planner": 0, "photo_editor": .15, "writer": .35, "toc_builder": .6}


async def script(messages, tools, seed):
    """Stands in for the model and does each job correctly from what it has read."""
    await asyncio.sleep(.005)
    role = messages[0]["content"]
    log = [(m["tool_calls"][0]["function"]["name"], json.loads(messages[i + 1]["content"]))
           for i, m in enumerate(messages) if m.get("tool_calls")]
    names = [n for n, r in log if not str(r).startswith("REFUSED")]
    refused = log and str(log[-1][1]).startswith("REFUSED")
    last = dict(log)
    if "page planner" in role:
        seq = ["read_page_budget", "save_page_budget"]
        args = {"save_page_budget": lambda: {"new_total": last["read_page_budget"]["pages_used"] + 30}}
    elif "photo editor" in role:
        seq = ["read_page_budget", "save_page_budget", "save_photo_spread", "read_photo_credits", "save_photo_credits"]
        size = lambda: min(18, last["read_page_budget"]["pages_left"])
        args = {"save_page_budget": lambda: {"new_total": last["read_page_budget"]["pages_used"] + size()}, "save_photo_spread": lambda: {"pages": size()},
                "save_photo_credits": lambda: {"credits": last["read_photo_credits"] + ["Sara (sports day)", "Omar (science fair)"]}}
    elif "writer" in role:
        seq = ["save_section"] * 3 + ["read_photo_credits", "save_photo_credits"]
        args = {"save_section": lambda: dict(zip(("title", "pages", "text"), [*list(yearbook.SECTIONS.items())[len(names)], "t"])),
                "save_photo_credits": lambda: {"credits": last["read_photo_credits"] + ["Bilal (staff portrait)"]}}
    else:
        seq = ["read_sections", "save_contents"]

        def toc():
            page, out = 5, []
            for x in last["read_sections"]:
                out.append({"title": x["title"], "page": page})
                page += x["pages"]
            return {"entries": out}
        args = {"save_contents": toc}
    if refused:
        op = log[-1][0].replace("save", "read")
    else:
        done, n = [], 0
        for op, r in log:       # a re-read after a refusal does not advance the job
            if n < len(seq) and op == seq[n] and not str(r).startswith("REFUSED"):
                n += 1
        op = seq[n] if n < len(seq) else None
    tc = [{"id": "1", "function": {"name": op, "arguments": json.dumps(args.get(op, dict)())}}] if op else None
    return {"model": "script", "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            "choices": [{"message": {"role": "assistant", "content": "" if op else "DONE", "tool_calls": tc}}]}


def night(monkeypatch=None, **kw):
    n = Night("t", llm=script, timetable=FAST, **kw)
    spans, access = [], n.access

    async def spy(agent, op, parent, reads=(), writes=(), body=None, args=None, links=(), sync=None, versions=None):
        slot = {"agent": agent, "op": op, "reads": list(reads), "writes": list(writes), "links": [x["span_id"] for x in links], "sync": sync}
        out = await access(agent, op, parent, reads, writes, lambda ref: (slot.update(id=ref["span_id"], start=len(spans)), spans.append(slot), body(ref))[2],
                           args, links, sync, versions)
        return out
    n.access = spy
    return asyncio.run(n.run()), spans


def test_natural_run_passes_but_races_are_predicted():
    r, spans = night()
    assert r["ok"], r["problems"]
    assert {p["resource"] for p in races(spans)} == {"page_budget", "photo_credits", "sections"}


@pytest.mark.parametrize("hold,until,symptom", [
    ("page_planner/save_page_budget#1", "photo_editor/read_page_budget#1", "overflow"),
    ("photo_editor/save_photo_credits#1", "writer/read_photo_credits#1", "credit_missing"),
    ("writer/save_section#1", "toc_builder/read_sections#1", "contents_stale")])
def test_forcing_a_predicted_pair_breaks_the_book_and_the_fix_holds(hold, until, symptom, monkeypatch):
    predicted = {(p["first"], p["second"]) for p in races(night()[1])}
    assert (hold, until) in predicted
    r, _ = night(force=(hold, until))
    assert r["applied"] and any(p.startswith(symptom) for p in r["problems"]), r["problems"]
    monkeypatch.setattr(yearbook, "HOLD_TIMEOUT", .8)
    r, spans = night(force=(hold, until), fixed=1)
    assert r["ok"], r["problems"]
    assert races(spans) == [], [pair_id(p) for p in races(spans)]


def test_fixed_natural_run_is_quiet():
    r, spans = night(fixed=1)
    assert r["ok"] and races(spans) == [] and r["conflicts"] == 0


def test_seeded_races_are_found():
    _, spans = night(seeded=True)
    assert {"cover_title", "theme"} <= {p["resource"] for p in races(spans)}


def test_a_real_race_can_be_harmless():
    """No section starts after the last one, so reading before it is saved changes nothing."""
    r, _ = night(force=("writer/save_section#3", "toc_builder/read_sections#1"))
    assert r["applied"] and r["ok"]


def test_impossible_schedule_is_recorded_as_diverged(monkeypatch):
    monkeypatch.setattr(yearbook, "HOLD_TIMEOUT", .3)
    r, _ = night(force=("page_planner/read_page_budget#1", "page_planner/save_page_budget#1"))
    assert r["diverged"] and not r["applied"]


PLANNER_LAST = ("page_planner/read_page_budget#1", "photo_editor/save_page_budget#1")


def test_fix_1_stays_quiet_but_misses_the_order_and_fix_2_prevents_it(monkeypatch):
    r, spans = night(force=PLANNER_LAST, fixed=1)
    assert r["applied"] and r["problems"] == ["overflow:52"] and races(spans) == []      # known detector blind spot
    monkeypatch.setattr(yearbook, "HOLD_TIMEOUT", .5)
    r, spans = night(force=PLANNER_LAST, fixed=2)
    assert r["diverged"] and r["ok"] and races(spans) == []


def test_fix_2_natural_run():
    r, spans = night(fixed=2)
    assert r["ok"] and races(spans) == []
