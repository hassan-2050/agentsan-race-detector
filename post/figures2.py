"""Draw the V2 charts and results page from results2/. Needs only Google Chrome.  python post/figures2.py"""
import html
import json
import pathlib
import subprocess
import sys

POST = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(POST.parent))
A = json.loads((POST.parent / "results2/main/analysis-sentry.json").read_text())
P = json.loads((POST.parent / "results2/posthoc/analysis-sentry.json").read_text())
INK, SOFT, GRID, V1, V2 = "#191919", "#666666", "#e7e7e7", "#f47230", "#257de0"
M0, M1, M2 = "B1 error monitoring", "B4 AgentSan V1", "B6 V2"
APPS = {"yearbook": "School yearbook", "inventory": "School-supplies shop", "appointments": "Clinic (held out)"}
MODELS = {"gemma-4-e4b": "Gemma 4 E4B", "qwen3-30b-a3b": "Qwen3-30B-A3B"}
FIX = {0: "Before", 1: "Fix 1", 2: "Fix 2", 3: "Fix 3", 4: "Fix 4*"}


def t(x, y, s, size=17, color=INK, anchor="start", weight=400):
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" text-anchor="{anchor}" font-weight="{weight}">{s}</text>'


def svg(w, h, body):
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" font-family="system-ui" style="background:#fff;display:block">{body}</svg>'


def bar(x, y, w, color):
    r = min(4, w)
    return f'<path d="M{x} {y}h{w - r}q{r} 0 {r} {r}v{16 - 2 * r}q0 {r} -{r} {r}h-{w - r}z" fill="{color}"/>' if w > 0 else ""


def score(name, m):
    return A["scores"][f"{name}|{m}"]


def found():
    s = lambda k: (score(k, M1), score(k, M2))
    out = [t(40, 46, "Harmful orders found from passing traces", 25, weight=700),
           f'<rect x="40" y="62" width="14" height="14" rx="3" fill="{V1}"/>' + t(62, 75, "V1", 16, SOFT),
           f'<rect x="106" y="62" width="14" height="14" rx="3" fill="{V2}"/>' + t(128, 75, "V2", 16, SOFT)]
    X, W, y = 430, 480, 112
    out.append(f'<path d="M{X} 100V346" stroke="#c2c2c2"/>')
    for label, k in (("Before any fix", "fix 0"), ("After fix 1: version checks", "fix 1"), ("After fix 2: one agent waits", "fix 2"), ("After fix 3: no double orders (shop)", "fix 3")):
        out.append(t(40, y + 23, label, 17))
        for i, (d, c) in enumerate(zip(s(k), (V1, V2))):
            n = d["tp"] + d["fn"]
            out.append(bar(X, y + i * 18, W * d["tp"] / n, c) + t(X + W * d["tp"] / n + 10, y + i * 18 + 13, f"{d['tp']} of {n}", 15))
        y += 60
    a, b = s("all")
    out += [t(40, 396, f"The price: false alarms, out of {a['fp'] + a['tn']} harmless orders", 19, weight=700)]
    for i, (d, c) in enumerate(((a, V1), (b, V2))):
        w = W * d["fp"] / (d["fp"] + d["tn"])
        out.append(t(40, 427 + i * 26, ("V1", "V2")[i], 16, SOFT) + bar(X, 414 + i * 26, w, c) + t(X + w + 10, 427 + i * 26, d["fp"], 15))
    return svg(1100, 476, "".join(out))


def fixes():
    rows = {(s["app"], s["model"], s["fix"]): s for s in A["summary"] + P["summary"]}
    out = [t(40, 46, "Forced runs that broke the app, before and after each fix", 25, weight=700)]
    for f, name in FIX.items():
        out.append(t(500 + f * 118 + 55, 92, name, 17, anchor="middle", weight=700))
    y = 108
    for a, an in APPS.items():
        for m, mn in MODELS.items():
            out.append((t(40, y + 26, an, 17, weight=600) if m == "gemma-4-e4b" else "") + t(290, y + 26, mn, 16, SOFT))
            for f in FIX:
                s, x = rows.get((a, m, f)), 500 + f * 118
                if not s:
                    out.append(t(x + 55, y + 26, "not needed", 13, "#9c9c9c", "middle"))
                    continue
                bad = s["forced"] - s["forced_ok"]
                share = bad / s["forced"]
                color = "#efefef" if not bad else "#fbdcdc" if share < .3 else "#f2a3a3" if share < .6 else "#dc3c3d"
                out.append(f'<rect x="{x}" y="{y}" width="110" height="40" rx="4" fill="{color}"/>' + t(x + 55, y + 26, f"{bad} of {s['forced']}", 16, "#fff" if share >= .6 else INK, "middle", 600))
            y += 44
        y += 12
    out.append(t(40, y + 22, "* Fix 4 was added after seeing the results: the web shop also waits for the restocker, as V2 advised. All normal runs passed.", 14, SOFT))
    return svg(1120, y + 42, "".join(out))


def scores():
    X = (560, 700, 830, 960)
    out = [t(40, 46, "Scores on 240 forced orders, 87 of them harmful", 25, weight=700)]
    out += [t(x, 92, h, 17, anchor="middle", weight=700) for x, h in zip(X, ("Found", "Precision", "Recall", "F1"))]
    y = 108
    for k, sub, rows in (("all", "All three apps", ((M0, "Sentry error monitoring"), (M1, "AgentSan V1"), (M2, "AgentSan V2"))), ("held-out app", "Clinic only (never seen before)", ((M1, "AgentSan V1"), (M2, "AgentSan V2")))):
        out.append(t(40, y + 24, sub, 15, SOFT))
        y += 36
        for m, name in rows:
            d, w = score(k, m), 700 if m == M2 else 400
            if m == M2:
                out.append(f'<rect x="28" y="{y}" width="1004" height="38" rx="6" fill="#e6f0fc"/>')
            out.append(t(40, y + 25, name, 18, weight=w))
            v = [f"{d['tp']} of {d['tp'] + d['fn']}"] + ["none" if d[q] is None else f"{d[q]:.2f}" for q in ("precision", "recall", "f1")]
            out += [t(x, y + 25, s, 18, anchor="middle", weight=w) for x, s in zip(X, v)]
            y += 40
        y += 8
    o = json.loads((POST.parent / "results2/overhead.json").read_text())
    out.append(t(40, y + 26, "190 forced runs gave a wrong result. Sentry issues created: 0", 18, weight=700))
    out.append(t(40, y + 54, f"Cost: about {o['record']['extra_us_per_tool_call']:.0f} microseconds per tool call, no extra tokens. Checking a trace: {o['detect']['median_ms']:.2f} ms", 16, SOFT))
    return svg(1060, y + 78, "".join(out))


def trace(tid, label=None):
    return f'<a href="https://kj-ro.sentry.io/explore/traces/trace/{tid}/">{label or tid[:12]}</a>'


def page(figs):
    raw = {}
    for f in (POST.parent / "results2").glob("*/*.jsonl"):
        if f.parent.name in ("main", "posthoc"):
            raw.update({r["run_id"]: r for r in map(json.loads, f.read_text().splitlines())})
    runs = list(raw.values())
    td = lambda *c: "<tr>" + "".join(f"<td>{x}</td>" for x in c) + "</tr>"
    ci = lambda d, k: "n/a" if d[k] is None else f"{d[k]:.2f} <small>({d[k + '_ci'][0]:.2f}–{d[k + '_ci'][1]:.2f})</small>"
    names = {"B1 error monitoring": "Error monitoring", "B2 timestamps": "Close timestamps", "B3 rules only": "Rules on the final state", M1: "V1 detector", "B5 V2 without rules": "V2 without rules", M2: "V2 detector"}
    def table(k):
        return "<table><tr><th>Method<th>Found<th>Missed<th>False alarms<th>Precision<th>Recall<th>F1</tr>" + "".join(
            td(n, (d := score(k, m))["tp"], d["fn"], d["fp"], ci(d, "precision"), ci(d, "recall"), ci(d, "f1")) for m, n in names.items()) + "</table>"
    summ = "".join(td(APPS[s["app"]], MODELS[s["model"]], FIX[s["fix"]], f"{s['normal_ok']}/{s['normal']}", f"{s['forced_ok']}/{s['forced']}", s["diverged"], s["diverged_failed"], f"{s['harmful_pairs']}/{s['pairs']}", f"{s['wall_s']} s") for s in A["summary"] + P["summary"])
    ex = []
    for a in APPS:
        for f in range(5):
            g = [r for r in runs if r["app"] == a and r["fix"] == f and r["model"].startswith("qwen")]
            n = next((r for r in g if not r["force"]), None)
            bad = next((r for r in g if r["force"] and r["applied"] and not r["ok"]), None)
            imp = next((r for r in g if r["force"] and r["diverged"] and r["ok"]), None)
            if n:
                ex.append(td(APPS[a], FIX[f], trace(n["trace_id"]), trace(bad["trace_id"]) + "<br><small>" + html.escape(", ".join(bad["problems"])) + "</small>" if bad else "none", trace(imp["trace_id"]) if imp else "none"))
    cs = "".join(td(APPS[c["app"]], MODELS[c["model"]], FIX[c["fix"]], html.escape(" → ".join(c["pair"])), "harmful" if c["harmful"] else "impossible" if not c["applied"] else "harmless", "yes" if c["flags"][M1] else "", "yes" if c["flags"][M2] else "") for c in A["cases"] + P["cases"])
    return f"""<!DOCTYPE html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>AgentSan V2 results</title>
<style>body{{font:16px/1.55 system-ui;color:{INK};max-width:1120px;margin:0 auto;padding:32px 20px}}h1{{font-size:30px}}h2{{margin-top:44px}}table{{border-collapse:collapse;font-size:14px;width:100%}}th,td{{text-align:left;padding:6px 10px;border-bottom:1px solid {GRID};vertical-align:top}}small,.s{{color:{SOFT}}}svg{{max-width:100%;height:auto}}.w{{overflow-x:auto}}a{{color:#1b64be}}</style>
<h1>AgentSan V2 results</h1>
<p>{len([r for r in runs if r['fix'] < 4])} counted runs: 3 apps, 2 models, every conflicting pair of steps forced into the opposite order. The methods saw only passing runs, read back from Sentry. A further {len([r for r in runs if r['fix'] == 4])} runs tested fix 4, which was decided after seeing these results.</p>
<div class=w>{figs['fig-v2-found']}</div><div class=w>{figs['fig-v2-fixes']}</div>
<h2>Every method, all apps</h2><div class=w>{table('all')}</div>
<p class=s>In brackets: 95% bootstrap intervals over cases. The same pairs recur across fixes and models, so the real uncertainty is larger. Error monitoring and rules on the final state find nothing by design, because the traces all passed. Close timestamps means under 1 second apart; I chose the start times, so that comparison is weak.</p>
<p>190 of the forced runs gave a wrong result. Sentry created no issue for any of them, because nothing threw an exception.</p>
<h2>The clinic only (written after the detector was frozen)</h2><div class=w>{table('held-out app')}</div>
<h2>Every group of runs</h2><div class=w><table><tr><th>App<th>Model<th>Version<th>Normal runs OK<th>Forced runs OK<th>Order impossible<th>Of those, failed anyway<th>Harmful orders<th>Median time</tr>{summ}</table></div>
<p class=s>"Failed anyway": the order could not happen, but holding a step back exposed another problem. These are not counted as harmful orders.</p>
<h2>Example traces in Sentry (Qwen)</h2><p class=s>The links open only for members of the Sentry organisation.</p><div class=w><table><tr><th>App<th>Version<th>Normal run<th>Forced order that broke it<th>Order now impossible</tr>{''.join(ex)}</table></div>
<h2>Every case</h2><details><summary>{len(A['cases']) + len(P['cases'])} forced orders</summary><div class=w><table><tr><th>App<th>Model<th>Version<th>Order that was reversed<th>Result<th>V1 flagged<th>V2 flagged</tr>{cs}</table></div></details></html>"""


if __name__ == "__main__":
    figs = {"fig-v2-found": found(), "fig-v2-fixes": fixes(), "fig-v2-scores": scores()}
    raw = POST / "raw"
    raw.mkdir(exist_ok=True)
    for name, s in figs.items():
        w, h = (int(s.split(f'{k}="')[1].split('"')[0]) for k in ("width", "height"))
        (raw / f"{name}.html").write_text(f'<meta charset=utf-8><body style="margin:0">{s}')
        subprocess.run(["google-chrome", "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=2", f"--window-size={w},{h}", f"--user-data-dir={raw / 'chrome'}",
                        f"--screenshot={POST / (name + '.png')}", f"file://{raw / (name + '.html')}"], check=True, capture_output=True, timeout=60)
    (POST / "results.html").write_text(page(figs))
    print("wrote", *figs, "results.html")
