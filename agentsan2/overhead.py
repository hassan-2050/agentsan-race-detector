"""What AgentSan costs. CPU only, no model, nothing is sent to Sentry.  python -m agentsan2.overhead
  record   extra time per tool call for the race.* attributes: the same Sentry span with and without them
  detect   time to analyse one finished trace (runs after the agents, so it adds nothing to a run)"""
import importlib
import json
import pathlib
import platform
import random
import statistics as st
import time

import sentry_sdk
from sentry_sdk.transport import Transport

from agentsan import telemetry

from .detector import findings
from .rules import judge


class Drop(Transport):
    def capture_envelope(self, envelope):
        pass


def pct(v, q):
    return sorted(v)[min(len(v) - 1, int(q * len(v)))]


def record(blocks=300, n=100):
    base = {"gen_ai.agent.name": "urgent_desk", "gen_ai.conversation.id": "x", "gen_ai.tool.name": "book_slot", "gen_ai.tool.call.arguments": '{"time": "09:00", "patient": "Maryam"}'}
    def race(i):        # built per call, as the engine does
        row = {"reads": [], "writes": ["db:schedule"], "links": ["a" * 16], "version_links": ["b" * 16]}
        return {"race.agent": "urgent_desk", "race.app": "appointments", "race.fix": 1, "race.schedule": "natural", "race.key": f"urgent_desk/book_slot#{i}",
                **{f"race.{k}": json.dumps(v) for k, v in row.items()}, "race.checked": "yes", "race.atomic": "no", "race.v1_sync": "version"}
    def block(on):
        t = time.perf_counter()
        for i in range(n):
            with telemetry.span("gen_ai.execute_tool", "execute_tool book_slot", root, **base, **(race(i) if on else {})) as s:
                s.set_attribute("gen_ai.tool.call.result", '"saved"')
        return (time.perf_counter() - t) / n * 1e6
    rng, diff, plain = random.Random(0), [], []
    telemetry.new_trace()
    with telemetry.span("gen_ai.invoke_agent", "bench") as root:
        block(True), block(False)
        for _ in range(blocks):         # paired blocks in random order, so drift in machine load cancels out
            first = rng.random() < .5
            a, b = block(first), block(not first)
            on, off = (a, b) if first else (b, a)
            diff.append(on - off)
            plain.append(off)
    return {"plain_span_us": st.median(plain), "extra_us_per_tool_call": st.median(diff), "extra_us_p95_block": pct(diff, .95), "extra_bytes_per_tool_call": sum(len(k) + len(str(v)) for k, v in race(1).items())}


def detect(folder="results2/main"):
    rows = [json.loads(x) for f in sorted(pathlib.Path(folder).glob("*.jsonl")) for x in f.read_text().splitlines()]
    rules, ms = {a: importlib.import_module(f"agentsan2.apps.{a}").APP.rules for a in {r["app"] for r in rows}}, []
    for r in rows:
        v = []
        for _ in range(5):
            t = time.perf_counter()
            judge(findings(r["spans"]), rules[r["app"]])
            v.append((time.perf_counter() - t) * 1e3)
        ms.append(st.median(v))
    calls = [len(r["spans"]) for r in rows]
    return {"traces": len(rows), "median_ms": st.median(ms), "p95_ms": pct(ms, .95), "max_ms": max(ms), "all_traces_ms": sum(ms), "median_tool_calls": st.median(calls), "median_run_s": st.median(r["wall_s"] for r in rows)}


def scale(sizes=(100, 1000, 3000), agents=10, resources=20):
    out, rng = {}, random.Random(0)
    for n in sizes:
        spans = [{"id": f"{i:016x}", "agent": f"a{i % agents}", "op": "t", "start": float(i), "reads": [f"db:{rng.randrange(resources)}"] if i % 2 else [], "writes": [] if i % 2 else [f"db:{rng.randrange(resources)}"],
                  "links": [], "version_links": [], "checked": False, "atomic": False, "v1_sync": None} for i in range(n)]
        t = time.perf_counter()
        k = len(findings(spans))
        out[n] = {"seconds": time.perf_counter() - t, "findings": k}
    return out


if __name__ == "__main__":
    sentry_sdk.init(dsn="https://0@localhost/1", transport=Drop, traces_sample_rate=1.0, trace_lifecycle="stream", auto_enabling_integrations=False)
    r, d = record(), detect()
    share = r["extra_us_per_tool_call"] * d["median_tool_calls"] / 1e6 / d["median_run_s"] * 100
    out = {"cpu": platform.processor() or platform.machine(), "python": platform.python_version(), "record": r, "detect": d, "extra_share_of_run_percent": share, "synthetic_10_agents_20_resources": scale()}
    pathlib.Path("results2/overhead.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))
