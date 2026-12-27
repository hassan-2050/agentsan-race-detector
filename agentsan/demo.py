"""One live night with a dangerous order forced, printed as it happens. Not part of the experiment, not sent to Sentry.
python -m agentsan.demo [--fixed 2]"""
import asyncio
import sys
import time

from .yearbook import Night

FORCE = ("page_planner/save_page_budget#1", "photo_editor/save_page_budget#1")


class Loud(Night):
    async def access(self, agent, op, *a, **kw):
        out = await super().access(agent, op, *a, **kw)
        print(f"{time.perf_counter() - T0:5.1f} s  {agent:13} {op}", flush=True)
        return out


async def main():
    fixed = int(sys.argv[2]) if "--fixed" in sys.argv else 0
    print("Forced: the planner saves the page budget after the photo editor does\n", flush=True)
    m = await Loud("demo", fixed=fixed, force=FORCE).run()
    print("\nYearbook correct: " + ("yes" if m["ok"] else "NO"))
    for p in m["problems"]:
        kind, what = p.split(":", 1)
        print("  " + {"overflow": f"{what} pages in a 48-page book", "budget_wrong": "page budget says " + what.replace("!=", ", the book has ")}.get(kind, p), flush=True)


T0 = time.perf_counter()
asyncio.run(main())
