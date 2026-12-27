"""The benchmark. Resumable: one JSON line per run, finished run IDs are skipped.
  python -m agentsan2.bench --model gemma-4-e4b --out results2/main [--apps a,b] [--natural 8] [--reps 2] [--dry]

For each app and fix level: normal runs first, then EVERY cross-agent conflict seen in them is forced into the opposite
order, whether a detector flagged it or not. That gives labels for misses as well as for false alarms."""
import argparse
import asyncio
import importlib
import json
import os
import pathlib
import shutil
from collections import Counter

import sentry_sdk

from agentsan import telemetry

from .detector import conflicts
from .engine import Run


def load(path):
    return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []


def universe(rows):
    """Conflicting pairs that at least half of the normal runs contain."""
    rows = [r for r in rows if "spans" in r]
    n = Counter((p["first"], p["second"]) for r in rows for p in {(c[3]["first"], c[3]["second"]): c[3] for c in conflicts(r["spans"])}.values())
    return sorted(p for p, k in n.items() if k * 2 >= len(rows))


async def one(path, done, app, run_id, **kw):
    if run_id in done:
        return
    if shutil.disk_usage(".").free < 8e9:
        raise SystemExit("stopping: less than 8 GB of disk left")
    try:
        row = await asyncio.wait_for(Run(app, run_id, **kw).run(), 240)
    except Exception as e:
        row = {"run_id": run_id, "app": app.name, **kw, "error": repr(e)[:300]}
    row["sentry"] = sentry_sdk.is_initialized()
    with path.open("a") as f:
        f.write(json.dumps(row) + "\n")
    done[run_id] = row
    await asyncio.to_thread(sentry_sdk.flush, 10)
    print(run_id, "ok" if row.get("ok") else row.get("problems", row.get("error")), "DIVERGED" if row.get("diverged") else "", f"{row.get('wall_s', 0):.1f}s", flush=True)


async def main():
    a = argparse.ArgumentParser()
    a.add_argument("--model", required=True)
    a.add_argument("--out", required=True)
    a.add_argument("--apps", default="yearbook,inventory,appointments")
    a.add_argument("--fixes", default="0,1,2")
    a.add_argument("--natural", type=int, default=8)
    a.add_argument("--reps", type=int, default=2)
    a.add_argument("--dry", action="store_true", help="do not send anything to Sentry")
    a = a.parse_args()
    if not a.dry and not telemetry.init():
        raise SystemExit("SENTRY_DSN is not set. Use --dry for a local pilot.")
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for name in a.apps.split(","):
        app = importlib.import_module(f"agentsan2.apps.{name}").APP
        path = out / f"{name}.{a.model}.jsonl"
        done = {r["run_id"]: r for r in load(path)}
        for fix in map(int, a.fixes.split(",")):
            tag = f"{name}-{a.model}-f{fix}"
            for i in range(a.natural):
                await one(path, done, app, f"{tag}-n{i}", model=a.model, seed=i, fix=fix)
            for k, pair in enumerate(universe([r for i, r in done.items() if i.startswith(f"{tag}-n")])):
                for i in range(a.reps):
                    await one(path, done, app, f"{tag}-p{k}-{i}", model=a.model, seed=i, fix=fix, force=pair)


if __name__ == "__main__":
    asyncio.run(main())
