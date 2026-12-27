"""Scores every method on the same traces.  python -m agentsan2.analyse results2/main [--source sentry]

A case is one (app, model, fix level, conflicting pair). Harmful = the opposite order was applied and broke the app in at
least half of the applied repetitions. Pairs never applied are infeasible and count as not harmful. Methods see only passing
normal runs; a case is flagged if at least half of those runs flag it. Intervals resample cases (bootstrap, 95%)."""
import argparse
import importlib
import json
import pathlib
import random
import statistics as st
from collections import defaultdict

from .baselines import METHODS, ident
from .bench import load
from .detector import conflicts


def prf(rows):
    tp = sum(f and h for f, h in rows)
    fp, fn = sum(f and not h for f, h in rows), sum(h and not f for f, h in rows)
    p, r = tp / (tp + fp) if tp + fp else None, tp / (tp + fn) if tp + fn else None
    return {"tp": tp, "fp": fp, "fn": fn, "tn": len(rows) - tp - fp - fn, "precision": p, "recall": r, "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None}


def boot(rows, k, n=2000):
    rng, out = random.Random(0), []
    for _ in range(n):
        v = prf([rows[rng.randrange(len(rows))] for _ in rows])[k]
        if v is not None:
            out.append(v)
    out.sort()
    return [out[int(.025 * len(out))], out[int(.975 * len(out)) - 1]] if out else None


def cases(folder, read_back=None):
    out, summary = [], []
    for path in sorted(pathlib.Path(folder).glob("*.jsonl")):
        groups = defaultdict(list)
        for r in load(path):
            groups[r["app"], r["model"], r["fix"]].append(r)
        for (app, model, fix), rows in sorted(groups.items()):
            rules = importlib.import_module(f"agentsan2.apps.{app}").APP.rules
            natural, forced = [r for r in rows if not r.get("force")], [r for r in rows if r.get("force")]
            good = [r for r in natural if r.get("ok")]
            spans = [read_back[r["trace_id"]] if read_back is not None else r["spans"] for r in good if read_back is None or len(read_back.get(r["trace_id"], [])) == len(r["spans"])]
            by = defaultdict(list)
            for r in forced:
                by[tuple(r["force"])].append(r)
            resource, votes = {}, {m: defaultdict(int) for m in METHODS}
            for s in spans:
                for c in conflicts(s):
                    resource[c[3]["first"], c[3]["second"]] = c[3]["resource"]
                for m, f in METHODS.items():
                    for i in f(s, rules, None):
                        votes[m][i] += 1
            n = 0
            for pair, rs in by.items():
                if pair not in resource:
                    continue
                applied = [r for r in rs if r.get("applied")]
                bad = [r for r in applied if not r.get("ok")]
                i = (resource[pair], *pair)
                case = {"app": app, "model": model, "fix": fix, "pair": pair, "resource": i[0], "reps": len(rs), "applied": len(applied), "failed": len(bad),
                        "harmful": bool(bad) and 2 * len(bad) >= len(applied), "problems": sorted({q.split(":")[0] for r in bad for q in r.get("problems", ["error"])}),
                        "flags": {m: 2 * votes[m][i] >= len(spans) > 0 for m in METHODS}}
                out.append(case)
                n += case["harmful"]
            summary.append({"app": app, "model": model, "fix": fix, "normal_ok": len(good), "normal": len(natural), "traces_used": len(spans), "forced_ok": sum(bool(r.get("ok")) for r in forced),
                            "forced": len(forced), "diverged": sum(bool(r.get("diverged")) for r in forced), "diverged_failed": sum(bool(r.get("diverged")) and not r.get("ok") for r in forced),
                            "errors": sum("error" in r for r in rows), "pairs": len(by), "harmful_pairs": n, "in_sentry": sum(bool(r.get("sentry")) for r in rows),
                            **{k: round(st.median(r[k] for r in natural if k in r), 1) for k in ("wall_s", "input_tokens", "output_tokens") if natural}})
    return out, summary


def main():
    a = argparse.ArgumentParser()
    a.add_argument("folder")
    a.add_argument("--source", choices=["local", "sentry"], default="local")
    a = a.parse_args()
    read_back = None
    if a.source == "sentry":
        from .sentry_read import tool_spans
        read_back = tool_spans()
    cs, summary = cases(a.folder, read_back)
    print(f"spans from: {a.source}\n")
    for s in summary:
        print(f"{s['app']:13}{s['model']:15} fix {s['fix']}  normal {s['normal_ok']}/{s['normal']}  forced {s['forced_ok']}/{s['forced']}  impossible {s['diverged']}  "
              f"harmful pairs {s['harmful_pairs']}/{s['pairs']}  errors {s['errors']}  {s['wall_s']} s  {s['input_tokens']:.0f}+{s['output_tokens']:.0f} tokens")
    scores = {}
    slices = {"all": lambda c: True, "development apps": lambda c: c["app"] != "appointments", "held-out app": lambda c: c["app"] == "appointments",
              **{f"fix {f}": (lambda c, f=f: c["fix"] == f) for f in sorted({c['fix'] for c in cs})}, **{m: (lambda c, m=m: c["model"] == m) for m in sorted({c["model"] for c in cs})}}
    for name, keep in slices.items():
        sub = [c for c in cs if keep(c)]
        print(f"\n{name}: {len(sub)} cases, {sum(c['harmful'] for c in sub)} harmful")
        for m in METHODS:
            rows = [(c["flags"][m], c["harmful"]) for c in sub]
            if rows:
                s = scores[f"{name}|{m}"] = {**prf(rows), **{f"{k}_ci": boot(rows, k) for k in ("precision", "recall", "f1")}}
                f = lambda k: "  n/a             " if s[k] is None else f"{s[k]:.2f} [{s[k + '_ci'][0]:.2f}, {s[k + '_ci'][1]:.2f}]"
                print(f"  {m:22} tp {s['tp']:3} fp {s['fp']:3} fn {s['fn']:3} tn {s['tn']:3}   precision {f('precision')}   recall {f('recall')}   F1 {f('f1')}")
    out = pathlib.Path(a.folder) / f"analysis-{a.source}.json"
    out.write_text(json.dumps({"summary": summary, "scores": scores, "cases": cs}, indent=1))
    print("\nwrote", out)


if __name__ == "__main__":
    main()
