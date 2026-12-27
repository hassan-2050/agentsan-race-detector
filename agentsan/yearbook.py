"""Four agents finish a school yearbook overnight, sharing one SQLite database.

Baseline: jobs start on a timetable and nothing orders them (the natural bug).
Fix 1: budget and credit writes are version-checked, and the contents job waits for the writer's message.
Fix 2: also, the photo editor waits for the planner's message. Fix 1 stops lost updates but not a photo spread
that takes the planner's pages first, and the detector cannot see that: version-checked writes count as ordered.
"""
import asyncio
import json
import os
import time
import uuid

import httpx

from . import telemetry
from .book import COVER, LIMIT, SECTIONS, Book

MODEL = os.getenv("AGENTSAN_MODEL", "qwen3-30b-a3b")
URL = os.getenv("AGENTSAN_LLM_URL", "http://127.0.0.1:11500")
TIMETABLE = {"page_planner": 0.0, "photo_editor": 3.0, "writer": 6.0, "toc_builder": 13.0}     # seconds; disclosed
HOLD_TIMEOUT, MAX_TURNS = 25.0, 14


def fn(name, desc, **props):
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": props, "required": list(props)}}}


INT, STR = {"type": "integer"}, {"type": "string"}
# tool -> (spec, resource read, resource written)
TOOLS = {
    "read_page_budget": (fn("read_page_budget", "Read how many pages are used and how many are left."), "page_budget", None),
    "save_page_budget": (fn("save_page_budget", "Save the new total of used pages in the whole book.", new_total=INT), None, "page_budget"),
    "save_photo_spread": (fn("save_photo_spread", "Save the size of the photo spread.", pages=INT), None, "photo_spread"),
    "read_photo_credits": (fn("read_photo_credits", "Read the list of photo credits."), "photo_credits", None),
    "save_photo_credits": (fn("save_photo_credits", "Replace the whole list of photo credits.",
                              credits={"type": "array", "items": STR}), None, "photo_credits"),
    "save_section": (fn("save_section", "Save one finished section.", title=STR, pages=INT, text=STR), "sections", "sections"),
    "read_sections": (fn("read_sections", "Read every section with its page count, in book order."), "sections", None),
    "save_contents": (fn("save_contents", "Save the contents page.", entries={"type": "array", "items": {
        "type": "object", "properties": {"title": STR, "page": INT}, "required": ["title", "page"]}}), None, "contents"),
}
RULE = " Make exactly one tool call at a time and wait for its result. If a save is refused, read again and redo it. When finished, reply DONE."
AGENTS = {
    "page_planner": (("read_page_budget", "save_page_budget"),
                     f"Reserve {sum(SECTIONS.values())} pages for the sections: read the page budget, add "
                     f"{sum(SECTIONS.values())} to the pages used, and save the new total."),
    "photo_editor": (("read_page_budget", "save_photo_spread", "save_page_budget", "read_photo_credits", "save_photo_credits"),
                     f"First read the page budget. The photo spread should have 18 pages. If pages_left is less than 18, the spread "
                     "gets exactly pages_left pages instead. Save the page budget with new_total = pages_used + spread pages, then "
                     "save the photo spread. Then read the photo credits and save the list with "
                     "'Sara (sports day)' and 'Omar (science fair)' added, keeping every existing credit."),
    "writer": (("save_section", "read_photo_credits", "save_photo_credits"),
               "Save these finished sections one by one, each with a warm two-sentence text you write: "
               + ", ".join(f"{t} ({p} pages)" for t, p in SECTIONS.items()) + ". Then read the photo credits and save the list "
               "with 'Bilal (staff portrait)' added, keeping every existing credit."),
    "toc_builder": (("read_sections", "save_contents"),
                    f"Build the contents page: read the sections, then save each title with its first page. The first section "
                    f"starts on page {COVER + 1}; each next one starts where the previous one ends."),
}


async def llama(messages, tools, seed):
    async with httpx.AsyncClient(timeout=120) as c:
        r = await c.post(f"{URL}/v1/chat/completions", json={
            "model": MODEL, "messages": messages, "tools": tools, "temperature": 0, "seed": seed, "max_tokens": 500,
            "cache_prompt": False, "parallel_tool_calls": False, "chat_template_kwargs": {"enable_thinking": False}})
        r.raise_for_status()
        return r.json()


class Night:
    """One overnight run. force=(hold, until): the span `hold` may not start before `until` has finished."""

    def __init__(self, run_id, seed=0, llm=llama, fixed=0, force=None, seeded=False, timetable=None):
        self.run_id, self.seed, self.llm, self.fixed, self.force, self.seeded = run_id, seed, llm, fixed, tuple(force) if force else None, seeded
        self.timetable = timetable or TIMETABLE
        self.book, self.count, self.seen, self.refs = Book(), {}, {}, {}
        self.done, self.applied, self.diverged = {}, False, False
        self.mail = {a: telemetry.Mailbox() for a in AGENTS}
        self.stats = {"input_tokens": 0, "output_tokens": 0, "conflicts": 0, "barrier_wait_s": 0.0, "retry_output_tokens": 0}
        self.events = []

    def common(self, agent):
        return {"gen_ai.agent.name": agent, "gen_ai.conversation.id": self.run_id, "race.agent": agent,
                "race.schedule": f"forced:{self.force[0]}>{self.force[1]}" if self.force else "natural"}

    def event(self, name):
        return self.done.setdefault(name, asyncio.Event())

    async def gate(self, name):
        if self.force and name == self.force[0]:
            try:
                await asyncio.wait_for(self.event(self.force[1]).wait(), HOLD_TIMEOUT)
                self.applied = True
            except TimeoutError:
                self.diverged = True

    async def access(self, agent, op, parent, reads=(), writes=(), body=None, args=None, links=(), sync=None, versions=None):
        """Run one tool as a span that declares what it touches."""
        n = self.count[agent, op] = self.count.get((agent, op), 0) + 1
        name = f"{agent}/{op}#{n}"
        await self.gate(name)
        with telemetry.span("gen_ai.execute_tool", f"execute_tool {op}", parent, links, **self.common(agent), **{
                "gen_ai.tool.name": op, "gen_ai.tool.call.arguments": json.dumps(args or {}), "race.key": name,
                "race.reads": [f"db:{r}" for r in reads], "race.writes": [f"db:{w}" for w in writes], "race.sync": sync,
                "race.versions": versions or {}, "race.links": [x["span_id"] for x in links]}) as s:
            ref = {"trace_id": s.trace_id, "span_id": s.span_id or uuid.uuid4().hex[:16]}
            result = body(ref)
            s.set_attribute("gen_ai.tool.call.result", json.dumps(result))
        self.events.append(name)
        self.event(name).set()
        return result, ref

    async def tool(self, agent, op, args, parent, inbox):
        _, r, w = TOOLS[op]
        cas = self.fixed and w in ("page_budget", "photo_credits")
        links, versions = list(inbox), {}
        inbox.clear()
        if r:
            versions[f"db:{r}"] = self.book.get(r)[1]
        if cas:
            expected = self.seen.get((agent, w), -1)
            _, current, writer = self.book.get(w)
            versions[f"db:{w}"] = expected
            if expected == current and writer in self.refs:
                links.append(self.refs[writer])     # the version check orders this write after the previous one

        def body(ref):
            if op == "save_section":
                rows = self.book.get("sections")[0]
                hit = [x for x in rows if x["title"].lower() == args["title"].lower()]
                if not hit:
                    raise ValueError(f"unknown section {args['title']}")
                hit[0]["pages"] = args["pages"]
                self.book.put("sections", rows, ref["span_id"])
                return "saved"
            if r:
                v, version, _ = self.book.get(r)
                self.seen[agent, r] = version
                return {"pages_used": v, "pages_left": LIMIT - v} if r == "page_budget" else v
            if not self.book.put(w, next(iter(args.values())), ref["span_id"], self.seen.get((agent, w), -1) if cas else None):
                self.stats["conflicts"] += 1
                return "REFUSED: someone changed this after you read it. Read it again, recompute and save."
            self.refs[ref["span_id"]] = ref
            self.seen.pop((agent, w), None)
            return "saved"
        refused = cas and self.seen.get((agent, w), -1) != self.book.get(w)[1]
        sync = "optimistic" if refused or (self.fixed and r in ("page_budget", "photo_credits")) else "version" if cas else None
        result, ref = await self.access(agent, op, parent, [r] if r else [], [w] if w else [], body, args, links, sync, versions)
        return result, ref

    async def agent(self, name, root):
        ops, task = AGENTS[name]
        await asyncio.sleep(self.timetable[name])
        with telemetry.span("gen_ai.invoke_agent", f"invoke_agent {name}", root, **self.common(name)) as parent:
            inbox, last = [], None
            waits_for = {"toc_builder": "writer"} if self.fixed == 1 else {"toc_builder": "writer", "photo_editor": "page_planner"}
            if self.fixed and name in waits_for:
                t = time.perf_counter()
                inbox.append(await self.mail[waits_for[name]].receive())
                self.stats["barrier_wait_s"] += time.perf_counter() - t
            if self.seeded:
                await self.seeded_step(name, parent)
            msgs = [{"role": "system", "content": "You are the " + name.replace("_", " ") + " of a school yearbook." + RULE},
                    {"role": "user", "content": task}]
            retry = False
            for _ in range(MAX_TURNS):
                with telemetry.span("gen_ai.chat", f"chat {MODEL}", parent, **self.common(name), **{
                        "gen_ai.provider.name": "llama.cpp", "gen_ai.request.model": MODEL}) as s:
                    d = await self.llm(msgs, [TOOLS[o][0] for o in ops], self.seed)
                    u = d["usage"]
                    s.set_attributes({"gen_ai.response.model": d["model"], "gen_ai.usage.input_tokens": u["prompt_tokens"],
                                      "gen_ai.usage.output_tokens": u["completion_tokens"]})
                self.stats["input_tokens"] += u["prompt_tokens"]
                self.stats["output_tokens"] += u["completion_tokens"]
                self.stats["retry_output_tokens"] += u["completion_tokens"] if retry else 0
                m = d["choices"][0]["message"]
                msgs.append(m)
                if not m.get("tool_calls"):
                    break
                for tc in m["tool_calls"]:
                    op = tc["function"]["name"]
                    try:
                        result, last = await self.tool(name, op, json.loads(tc["function"]["arguments"] or "{}"), parent, inbox)
                    except Exception as e:
                        result = f"ERROR {type(e).__name__}: {e}"
                    retry = str(result).startswith("REFUSED") or (retry and op.startswith("read"))
                    msgs.append({"role": "tool", "tool_call_id": tc.get("id"), "content": json.dumps(result)})
            if last:
                self.mail[name].send(last)

    async def seeded_step(self, name, parent):
        """Two planted races, scripted rather than chosen by the model. Always reported separately."""
        plan = {"page_planner": ("seed_write_title", (), ("cover_title",)), "photo_editor": ("seed_write_title", (), ("cover_title",)),
                "writer": ("seed_write_theme", (), ("theme",)), "toc_builder": ("seed_read_theme", ("theme",), ())}
        op, r, w = plan[name]
        await self.access(name, op, parent, r, w, lambda ref: "seeded")

    async def run(self):
        telemetry.new_trace()
        t = time.perf_counter()
        with telemetry.span("gen_ai.invoke_agent", "invoke_agent yearbook_night", None, **self.common("orchestrator"), **{
                "race.run_id": self.run_id, "race.fixed": self.fixed, "race.seeded": self.seeded}) as root:
            async with asyncio.TaskGroup() as tg:
                for a in AGENTS:
                    tg.create_task(self.agent(a, root))
            problems = self.book.problems()
            root.set_attributes({"race.book_ok": not problems, "race.problems": json.dumps(problems),
                                 "race.diverged": self.diverged})
            if problems:
                root.status = "error"
        return {"run_id": self.run_id, "seed": self.seed, "fixed": self.fixed, "seeded": self.seeded, "force": self.force,
                "applied": self.applied, "diverged": self.diverged, "ok": not problems, "problems": problems,
                "wall_s": time.perf_counter() - t, **self.stats, "events": self.events,
                "trace_id": root.trace_id, "root_id": root.span_id}
