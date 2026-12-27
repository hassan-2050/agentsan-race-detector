"""Tool spans read back from Sentry, in the detector's format.

Large span queries are answered from a 1-in-8 sample by default, and `sentry explore` does not say so. This asks for
sampling=HIGHEST_ACCURACY and refuses any page that was not a full scan."""
import json
import os
import shutil
import subprocess
import time
from collections import defaultdict
from urllib.parse import urlencode

from dotenv import load_dotenv

FIELDS = ["span_id", "trace", "precise.start_ts", "precise.finish_ts", "race.agent", "gen_ai.tool.name", "race.reads", "race.writes", "race.links",
          "race.version_links", "race.checked", "race.atomic", "race.v1_sync", "race.key"]


def truth(v):
    if v not in ("yes", "no"):
        raise ValueError(f"flag missing in Sentry: {v!r}")
    return v == "yes"


def query(q, fields, period="14d"):
    exe, rows, cursor = shutil.which("sentry") or os.path.expanduser("~/.local/bin/sentry"), [], None
    while True:
        params = [("dataset", "spans"), ("project", "-1"), ("query", f"project:{os.environ['SENTRY_PROJECT']} {q}"), ("statsPeriod", period), ("per_page", "1000"),
                  ("sort", "span_id"), ("sampling", "HIGHEST_ACCURACY"), *(("field", f) for f in fields), *([("cursor", cursor)] if cursor else [])]
        for wait in (2, 5, 15, 0):
            p = subprocess.run([exe, "api", f"organizations/{os.environ['SENTRY_ORG']}/events/?{urlencode(params)}", "--json"], capture_output=True, timeout=120)
            d = json.loads(p.stdout) if p.returncode == 0 and p.stdout.strip() else {}
            body = d.get("body") or {}
            if (body.get("meta") or {}).get("dataScanned") == "full":
                break
            if not wait:
                raise SystemExit(f"Sentry did not return a full scan: {(p.stderr or p.stdout)[:300]!r}")
            time.sleep(wait)
        rows += body["data"]
        page = d.get("pagination") or {}
        cursor = page.get("nextCursor") or page.get("next") or page.get("cursor")
        if len(body["data"]) < 1000:
            return rows
        if not isinstance(cursor, str):
            raise SystemExit(f"no cursor for the next page: {page!r}")


def tool_spans(q="", period="14d"):
    load_dotenv()
    out = defaultdict(list)
    for r in query(f"span.op:gen_ai.execute_tool has:race.checked {q}".strip(), FIELDS, period):
        out[r["trace"]].append({"id": r["span_id"], "agent": r["race.agent"], "op": r["gen_ai.tool.name"], "start": r["precise.start_ts"], "end": r["precise.finish_ts"],
                                **{k: json.loads(r[f"race.{k}"] or "[]") for k in ("reads", "writes", "links", "version_links")}, "checked": truth(r["race.checked"]),
                                "atomic": truth(r["race.atomic"]), "v1_sync": None if r["race.v1_sync"] in (None, "", "none") else r["race.v1_sync"], "key": r["race.key"]})
    return dict(out)
