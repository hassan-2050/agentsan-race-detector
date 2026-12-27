"""Tool spans read back from Sentry, in the detector's format."""
import json
from collections import defaultdict

from dotenv import load_dotenv

from agentsan.sentry_read import query

FIELDS = ["span_id", "trace", "precise.start_ts", "precise.finish_ts", "race.agent", "gen_ai.tool.name", "race.reads", "race.writes", "race.links",
          "race.version_links", "race.checked", "race.atomic", "race.v1_sync", "race.key"]


def truth(v):
    return str(v).lower() in ("true", "1", "1.0")


def tool_spans(q="", period="14d"):
    load_dotenv()
    out = defaultdict(list)
    for r in query(f"span.op:gen_ai.execute_tool has:race.app {q}".strip(), FIELDS, period):
        out[r["trace"]].append({"id": r["span_id"], "agent": r["race.agent"], "op": r["gen_ai.tool.name"], "start": r["precise.start_ts"], "end": r["precise.finish_ts"],
                                **{k: json.loads(r[f"race.{k}"] or "[]") for k in ("reads", "writes", "links", "version_links")}, "checked": truth(r["race.checked"]),
                                "atomic": truth(r["race.atomic"]), "v1_sync": None if r["race.v1_sync"] in (None, "", "none") else r["race.v1_sync"], "key": r["race.key"]})
    return dict(out)
