"""Every app with a scripted stand-in for the model: fast, no GPU, no Sentry."""
import asyncio
import importlib
import pathlib

import pytest

from agentsan2 import baselines
from agentsan2.detector import conflicts, findings
from agentsan2.engine import Run, scripted
from agentsan2.rules import judge

APPS = sorted(p.stem for p in pathlib.Path("agentsan2/apps").glob("*.py") if p.stem != "__init__")


def go(name, **kw):
    app = importlib.import_module(f"agentsan2.apps.{name}").APP
    return app, asyncio.run(Run(app, "t", llm=scripted, speed=.02, **kw).run())


@pytest.mark.parametrize("name", APPS)
@pytest.mark.parametrize("fix", [0, 1, 2, 3, 4])
def test_normal_runs_pass(name, fix):
    _, r = go(name, fix=fix)
    assert r["ok"], r["problems"]
    assert r["conflicts"] == 0 and r["tool_errors"] == 0


@pytest.mark.parametrize("name", APPS)
def test_v2_finds_every_order_that_breaks_the_app_at_every_fix_level(name):
    broken_after = {}
    for fix in (0, 1, 2):
        app, r = go(name, fix=fix)
        found = {baselines.ident(p) for p in judge(findings(r["spans"]), app.rules)}
        bad = set()
        for _, _, _, p in conflicts(r["spans"]):
            _, f = go(name, fix=fix, force=(p["first"], p["second"]))
            assert f["applied"] != f["diverged"]
            if not f["ok"] and f["applied"]:     # an impossible order still delays a step, which can expose another pair
                bad.add(baselines.ident(p))
            assert fix < 2 or f["ok"], f["problems"]
        print(name, "fix", fix, "found", len(found), "harmful", len(bad), "missed", bad - found)
        assert bad <= found
        broken_after[fix] = len(bad)
    assert broken_after[0] > broken_after[1] >= broken_after[2] == 0


def test_v1_misses_the_order_bug_that_v2_reports():
    app, r = go("yearbook", fix=1)
    pair = ("db:page_budget", "page_planner/save_page_budget#1", "photo_editor/save_page_budget#1")
    assert pair not in baselines.b4_v1(r["spans"], app.rules, r)
    assert pair in baselines.b6_v2(r["spans"], app.rules, r)


def test_fix_3_keeps_one_order_per_customer():
    t = importlib.import_module("agentsan2.apps.inventory").APP.tools["record_order"]
    first, again = {"customer": "Web customer", "backpacks": 6}, {"customer": "Web customer", "backpacks": 2}
    assert len(t.apply([first], again)) == 2 and t.once([first], again) == [again]
