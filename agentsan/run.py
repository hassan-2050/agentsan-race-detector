"""Experiments. Resumable: one JSON line per run in results/.
  natural --n 50 [--fixed] [--seeded]     runs on the normal timetable
  predict                                 detector over natural traces in Sentry -> results/pairs.json, race.pair spans
  forced --reps 5 [--fixed]               every predicted pair, dangerous order forced
  report                                  confirmed / predicted, divergence, cost of the fix"""
import argparse
import asyncio
import json
import pathlib
import statistics as st
import time

import sentry_sdk

from . import telemetry
from .detector import pair_id, races

R = pathlib.Path("results")


def load(name):
    p = R / f"{name}.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


async def batch(name, jobs):
    from .yearbook import Night
    R.mkdir(exist_ok=True)
    done = {r["run_id"] for r in load(name)}
    for run_id, kw in jobs:
        if run_id in done:
            continue
        try:
            row = await Night(run_id, **kw).run()
        except Exception as e:
            sentry_sdk.capture_exception(e)
            row = {"run_id": run_id, **kw, "error": repr(e)[:300]}
        with (R / f"{name}.jsonl").open("a") as f:
            f.write(json.dumps(row) + "\n")
        sentry_sdk.flush(10)
        print(run_id, row.get("ok"), row.get("problems", row.get("error")), f"{row.get('wall_s', 0):.1f}s",
              "DIVERGED" if row.get("diverged") else "", flush=True)


def predict(name="natural", out="pairs", need=50):
    """Uses the first `need` runs that Sentry holds in full: it can lose a run."""
    from .sentry_read import tool_spans
    runs = {r["trace_id"]: r for r in load(name) if "error" not in r}
    for wait in (15, 30, 45, *[120] * 90, 0):        # Sentry needs a moment to index new spans
        traces = {t: s for t, s in tool_spans().items() if t in runs}
        missing = {t: [len(traces.get(t, [])), len(runs[t]["events"])] for t in runs if len(traces.get(t, [])) != len(runs[t]["events"])}
        if not missing or len(runs) - len(missing) >= need:
            print("incomplete in Sentry, left out:", [runs[t]["run_id"] for t in missing])
            keep = [t for t in runs if t not in missing][:need]
            runs, traces = {t: runs[t] for t in keep}, {t: traces[t] for t in keep}
            break
        if not wait:
            raise SystemExit(f"{len(missing)} of {len(runs)} traces are incomplete in Sentry, [found, sent]: {missing}")
        time.sleep(wait)
    pairs = {}
    for t, spans in traces.items():
        for p in races(spans):
            e = pairs.setdefault(pair_id(p), {**p, "traces": 0, "example_trace": t})
            e["traces"] += 1
    (R / f"{out}.json").write_text(json.dumps(pairs, indent=1))
    telemetry.new_trace()
    with telemetry.span("race.report", f"race report {name}", None, **{"race.pairs": len(pairs), "race.runs": len(runs)}) as root:
        for i, p in pairs.items():
            links = [{"trace_id": p["example_trace"], "span_id": p[k]} for k in ("first_id", "second_id")]
            with telemetry.span("race.pair", f"race.pair {i}", root, links, **{
                    "race.pair_id": i, "race.resource": p["resource"], "race.kind": p["kind"], "race.first": p["first"],
                    "race.second": p["second"], "race.example_trace": p["example_trace"], "race.seen_in": p["traces"]}):
                pass
    sentry_sdk.flush(10)
    print(f"{len(runs)} runs, {sum(r['ok'] for r in runs.values())} passed, {len(pairs)} distinct predicted races")
    for i, p in pairs.items():
        print(f"  {p['kind']} {i}  (in {p['traces']} traces)")


def report():
    nat, forced = load("natural"), load("forced")
    print(f"natural: {sum(r.get('ok', False) for r in nat)}/{len(nat)} passed")
    by = {}
    for r in forced:
        by.setdefault(tuple(r["force"]), []).append(r)
    ok = 0
    for f, rs in by.items():
        bad = [r for r in rs if r.get("applied") and not r.get("ok")]
        ok += bool(bad)
        print(f"  {f[0]} after {f[1]}: failed {len(bad)}/{len(rs)}, diverged {sum(r.get('diverged', True) for r in rs)}",
              sorted({p.split(':')[0] for r in bad for p in r["problems"]}))
    print(f"confirmed {ok}/{len(by)} predicted races")
    for tag in ("fixed", "fixed2"):
        fx = load(f"natural-{tag}")
        if not (fx and nat):
            continue
        print(f"--- {tag}")
        for k in ("wall_s", "output_tokens", "barrier_wait_s", "retry_output_tokens", "conflicts"):
            print(f"{k}: before {st.median(r[k] for r in nat if k in r):.2f}, fixed {st.median(r[k] for r in fx if k in r):.2f}")
        print(f"fixed: {sum(r.get('ok', False) for r in fx)}/{len(fx)} passed; forced+fixed: "
              f"{sum(r.get('ok', False) for r in load('forced-' + tag))}/{len(load('forced-' + tag))}")


def main():
    a = argparse.ArgumentParser()
    a.add_argument("mode", choices=["natural", "predict", "forced", "report"])
    a.add_argument("--n", type=int, default=50)
    a.add_argument("--reps", type=int, default=5)
    a.add_argument("--fixed", type=int, default=0, choices=[0, 1, 2])
    a.add_argument("--seeded", action="store_true")
    a.add_argument("--prefix", default="")
    a = a.parse_args()
    if a.mode == "report":
        return report()
    telemetry.init()
    tag = a.prefix + a.mode + ("-seeded" if a.seeded else "") + {0: "", 1: "-fixed", 2: "-fixed2"}[a.fixed]
    if a.mode == "natural":
        asyncio.run(batch(tag, [(f"{tag}-{i}", {"seed": i, "fixed": a.fixed, "seeded": a.seeded}) for i in range(a.n)]))
    elif a.mode == "predict":
        src = a.prefix + "natural" + ("-seeded" if a.seeded else "") + {0: "", 1: "-fixed", 2: "-fixed2"}[a.fixed]
        predict(src, "pairs" if src == "natural" else f"pairs-{src}")
    else:
        pairs = json.loads((R / "pairs.json").read_text()).values()
        asyncio.run(batch(tag, [(f"{tag}-{n}-{i}", {"seed": i, "fixed": a.fixed, "force": [p["first"], p["second"]]})
                                for n, p in enumerate(pairs) for i in range(a.reps)]))


if __name__ == "__main__":
    main()
