"""Tool spans, read back from Sentry. The detector never sees local data."""
import json
import os
import shutil
import subprocess
import time
from collections import defaultdict

FIELDS = ["span_id", "trace", "precise.start_ts", "race.agent", "gen_ai.tool.name", "race.reads", "race.writes",
          "race.links", "race.sync", "race.key", "race.schedule"]


def query(q, fields, period="14d"):
    exe = shutil.which("sentry") or os.path.expanduser("~/.local/bin/sentry" + (".exe" if os.name == "nt" else ""))
    cmd = [exe, "explore", f"{os.environ['SENTRY_ORG']}/{os.environ['SENTRY_PROJECT']}", "--dataset", "spans", "-q", q,
           "-t", period, "-n", "1000", "--sort", "span_id", "--fresh", "--json"]
    for f in fields:
        cmd += ["-F", f]
    rows, cursor = [], None
    while True:
        for wait in (2, 5, 15, 30, 0):
            p = subprocess.run(cmd + (["--cursor", cursor] if cursor else []), capture_output=True, timeout=120)
            d = json.loads(p.stdout) if p.returncode == 0 and p.stdout.strip() else None
            if d and (d.get("meta") or {}).get("dataScanned") != "partial":
                break
            if not wait:
                raise SystemExit(f"Sentry query failed: {(p.stderr or p.stdout)[:400]!r}")
            time.sleep(wait)
        rows += d["data"]
        cursor = d.get("nextCursor")
        if not (d.get("hasMore") and cursor):
            return rows


def tool_spans(q="", period="14d"):
    """{trace_id: [span, ...]} in the detector's format."""
    out = defaultdict(list)
    for r in query(f"span.op:gen_ai.execute_tool has:race.key {q}".strip(), FIELDS, period):
        out[r["trace"]].append({"id": r["span_id"], "agent": r["race.agent"], "op": r["gen_ai.tool.name"],
                                "start": r["precise.start_ts"], "reads": json.loads(r["race.reads"] or "[]"),
                                "writes": json.loads(r["race.writes"] or "[]"), "links": json.loads(r["race.links"] or "[]"),
                                "sync": r["race.sync"], "key": r["race.key"]})
    return dict(out)
