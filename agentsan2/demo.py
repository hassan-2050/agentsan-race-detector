"""One live clinic run with a dangerous order forced, printed as it happens. Not part of the results, not sent to Sentry.
python -m agentsan2.demo [--fix 1]"""
import asyncio
import sys
import time

from .apps.appointments import APP
from .engine import Run

FORCE = ("urgent_desk/book_slot#1", "routine_desk/book_slot#1")


class Loud(Run):
    async def tool(self, agent, op, args, *a):
        out = await super().tool(agent, op, args, *a)
        note = " ".join(str(v) for v in args.values() if isinstance(v, str)) + ("  REFUSED, data changed" if str(out[0]).startswith("REFUSED") else "")
        print(f"{time.perf_counter() - T0:5.1f} s  {agent.replace('_', ' '):18} {op.replace('_', ' '):15} {note}", flush=True)
        return out


async def main():
    fix = int(sys.argv[2]) if "--fix" in sys.argv else 1
    print("Every save is version-checked. Forced: the routine desk books before the urgent desk\n", flush=True)
    r = await Loud(APP, "demo", model="qwen3-30b-a3b", fix=fix, force=FORCE).run()
    print(f"\n09:00 went to {r['state']['schedule']['09:00']}. The urgent patient is Maryam.", flush=True)
    print("Clinic correct: " + ("yes" if r["ok"] else "NO"), flush=True)


T0 = time.perf_counter()
asyncio.run(main())
