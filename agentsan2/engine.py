"""Runs any App: agents share one versioned SQLite store, every tool call is a Sentry span that says what it touched.

fix 0  jobs start on a timetable, nothing orders them
fix 1  read-then-save writes are version-checked, plus the app's `waits[1]`
fix 2  the same, plus the app's `waits[2]`
fix 3  the same, plus idempotent tools where the app defines `once`: a retried job cannot be recorded twice
force=(hold, until): the step `hold` may not start before `until` has finished. If every other agent is finished or
waiting, that order is impossible and the run is marked diverged, without a timeout.
"""
import asyncio
import json
import os
import sqlite3
import time
import uuid
from dataclasses import dataclass, field

import httpx

from agentsan import telemetry

URL = os.getenv("AGENTSAN_LLM_URL", "http://127.0.0.1:11510")
MAX_TURNS = 16
REFUSED = "REFUSED: someone changed this after you read it. Read it again, recompute and save."
RULE = " Make exactly one tool call at a time and wait for its result. If a save is refused, read again and redo it. When finished, reply DONE."


def yes(b):
    """Sentry's Explore API returns booleans as null, so flags travel as text."""
    return "yes" if b else "no"


def fn(name, desc, **props):
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": props, "required": list(props)}}}


@dataclass
class Tool:
    spec: dict
    reads: str = None           # resource
    writes: str = None
    view: object = None         # read tools: stored value -> what the model sees
    apply: object = None        # write tools: (stored value, args) -> new stored value
    atomic: bool = False        # commutative append, never version-checked
    once: object = None         # fix 3: (stored value, args) -> new value that replaces an earlier call for the same job


@dataclass
class Agent:
    task: str
    tools: tuple
    start: float
    script: list                # [(tool, args(last_results) or None)]: the correct job, for tests without a model


@dataclass
class App:
    name: str
    state: dict
    tools: dict
    agents: dict
    problems: object            # final state -> list of strings. Ground truth, independent of detector and rules
    rules: list
    place: str = ""             # ends the system prompt's first sentence
    waits: dict = field(default_factory=dict)       # fix level -> {agent: agent it waits for}


class Store:
    def __init__(self, state):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("create table kv(k text primary key, v text, version integer, writer text)")
        self.db.executemany("insert into kv values(?,?,0,null)", [(k, json.dumps(v)) for k, v in state.items()])

    def get(self, k):
        v, version, writer = self.db.execute("select v,version,writer from kv where k=?", (k,)).fetchone()
        return json.loads(v), version, writer

    def put(self, k, v, writer, expected=None):
        n = self.db.execute("update kv set v=?, version=version+1, writer=? where k=? and (? is null or version=?)",
                            (json.dumps(v), writer, k, expected, expected)).rowcount
        self.db.commit()
        return n == 1

    def all(self):
        return {k: json.loads(v) for k, v in self.db.execute("select k,v from kv")}


async def llama(model, messages, tools, seed, run, agent):
    async with httpx.AsyncClient(timeout=120) as c:
        r = await c.post(f"{URL}/v1/chat/completions", json={
            "model": model, "messages": messages, "tools": tools, "temperature": 0, "seed": seed, "max_tokens": 600,
            "cache_prompt": False, "parallel_tool_calls": False, "chat_template_kwargs": {"enable_thinking": False}})
        r.raise_for_status()
        return r.json()


async def scripted(model, messages, tools, seed, run, agent):
    """Stands in for the model: does the job correctly from what it has read. Used by tests, never by results."""
    await asyncio.sleep(.002)
    spec, script = run.app.tools, run.app.agents[agent].script
    log = [(m["tool_calls"][0]["function"]["name"], json.loads(messages[i + 1]["content"])) for i, m in enumerate(messages) if m.get("tool_calls")]
    n, last = 0, {}
    for op, r in log:
        if not str(r).startswith("REFUSED"):
            last[op] = r
            n += n < len(script) and op == script[n][0]
    op, args = script[n] if n < len(script) else (None, None)
    if log and str(log[-1][1]).startswith("REFUSED"):
        op, args = next(o for o in run.app.agents[agent].tools if spec[o].reads == spec[log[-1][0]].writes), None
    tc = [{"id": "1", "type": "function", "function": {"name": op, "arguments": json.dumps(args(last) if args else {})}}] if op else None
    return {"model": "script", "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            "choices": [{"message": {"role": "assistant", "content": "" if op else "DONE", "tool_calls": tc}}]}


class Run:
    def __init__(self, app, run_id, model="script", seed=0, llm=llama, fix=0, force=None, speed=1.0):
        self.app, self.run_id, self.model, self.seed, self.llm, self.fix = app, run_id, model, seed, llm, fix
        self.force, self.speed = tuple(force) if force else None, speed
        self.store, self.count, self.seen, self.refs = Store(app.state), {}, {}, {}
        self.done, self.applied, self.diverged = {}, False, False
        self.mail, self.idle = {a: telemetry.Mailbox() for a in app.agents}, set()
        self.waits = {k: v for level in range(1, fix + 1) for k, v in app.waits.get(level, {}).items()}
        self.stats = {"input_tokens": 0, "output_tokens": 0, "conflicts": 0, "barrier_wait_s": 0.0, "tool_errors": 0}
        self.spans = []

    def common(self, agent):
        return {"gen_ai.agent.name": agent, "gen_ai.conversation.id": self.run_id, "race.agent": agent, "race.app": self.app.name,
                "race.fix": self.fix, "race.schedule": f"forced:{self.force[0]}>{self.force[1]}" if self.force else "natural"}

    async def gate(self, name, agent):
        if not (self.force and name == self.force[0]):
            return
        while self.force[1] not in self.done:
            if self.idle >= set(self.app.agents) - {agent}:     # nobody left who could still take that step
                self.diverged = True
                return
            await asyncio.sleep(.02)
        self.applied = True

    async def tool(self, agent, op, args, parent, inbox):
        n = self.count[agent, op] = self.count.get((agent, op), 0) + 1
        name, t = f"{agent}/{op}#{n}", self.app.tools[op]
        await self.gate(name, agent)
        links, vlinks, sync = list(inbox), [], None
        inbox.clear()
        checked = bool(self.fix and t.writes and not t.atomic)
        if checked:
            expected, (_, current, writer) = self.seen.get((agent, t.writes), -1), self.store.get(t.writes)
            if expected == current and writer in self.refs:
                vlinks.append(self.refs[writer])
            sync = "version" if expected == current else "optimistic"
        elif self.fix and t.reads and any(self.app.tools[o].writes == t.reads and not self.app.tools[o].atomic for o in self.app.agents[agent].tools):
            sync = "optimistic"         # how V1 labels the same step
        row = {"agent": agent, "op": op, "reads": [f"db:{t.reads}"] if t.reads else [], "writes": [f"db:{t.writes}"] if t.writes else [],
               "links": [x["span_id"] for x in links], "version_links": [x["span_id"] for x in vlinks], "checked": checked,
               "atomic": t.atomic, "v1_sync": sync}
        with telemetry.span("gen_ai.execute_tool", f"execute_tool {op}", parent, links, **self.common(agent), **{
                "gen_ai.tool.name": op, "gen_ai.tool.call.arguments": json.dumps(args), "race.key": name,
                **{f"race.{k}": json.dumps(row[k]) for k in ("reads", "writes", "links", "version_links")},
                "race.checked": yes(checked), "race.atomic": yes(t.atomic), "race.v1_sync": sync or "none"}) as s:
            ref = {"trace_id": s.trace_id, "span_id": s.span_id or uuid.uuid4().hex[:16]}
            row.update(id=ref["span_id"], start=time.time())
            if t.reads:
                v, version, _ = self.store.get(t.reads)
                self.seen[agent, t.reads] = version
                result = t.view(v) if t.view else v
            else:
                new = (t.once if self.fix >= 3 and t.once else t.apply)(self.store.get(t.writes)[0], args)
                if self.store.put(t.writes, new, ref["span_id"], self.seen.get((agent, t.writes), -1) if checked else None):
                    self.refs[ref["span_id"]] = ref
                    self.seen.pop((agent, t.writes), None)
                    result = "saved"
                else:
                    self.stats["conflicts"] += 1
                    result = REFUSED
            s.set_attribute("gen_ai.tool.call.result", json.dumps(result))
        self.spans.append({**row, "key": name, "end": time.time()})
        self.done[name] = True
        return result, ref

    async def agent(self, name, root):
        a = self.app.agents[name]
        await asyncio.sleep(a.start * self.speed)
        inbox, last = [], None
        with telemetry.span("gen_ai.invoke_agent", f"invoke_agent {name}", root, **self.common(name)) as parent:
            for w in self.waits.get(name, ()):
                t = time.perf_counter()
                self.idle.add(name)
                inbox.append(await self.mail[w].receive())
                self.idle.discard(name)
                self.stats["barrier_wait_s"] += time.perf_counter() - t
            msgs = [{"role": "system", "content": f"You are the {name.replace('_', ' ')}{self.app.place}." + RULE}, {"role": "user", "content": a.task}]
            for _ in range(MAX_TURNS):
                with telemetry.span("gen_ai.chat", f"chat {self.model}", parent, **self.common(name), **{
                        "gen_ai.provider.name": "llama.cpp", "gen_ai.request.model": self.model}) as s:
                    d = await self.llm(self.model, msgs, [self.app.tools[o].spec for o in a.tools], self.seed, self, name)
                    u = d["usage"]
                    s.set_attributes({"gen_ai.response.model": d["model"], "gen_ai.usage.input_tokens": u["prompt_tokens"],
                                      "gen_ai.usage.output_tokens": u["completion_tokens"]})
                self.stats["input_tokens"] += u["prompt_tokens"]
                self.stats["output_tokens"] += u["completion_tokens"]
                m = d["choices"][0]["message"]
                msgs.append(m)
                if not m.get("tool_calls"):
                    break
                for tc in m["tool_calls"]:
                    try:
                        if tc["function"]["name"] not in a.tools:
                            raise ValueError("unknown tool")
                        result, last = await self.tool(name, tc["function"]["name"], json.loads(tc["function"]["arguments"] or "{}"), parent, inbox)
                    except Exception as e:
                        self.stats["tool_errors"] += 1
                        result = f"ERROR {type(e).__name__}: {e}"
                    msgs.append({"role": "tool", "tool_call_id": tc.get("id"), "content": json.dumps(result)})
        self.mail[name].send(last or {"trace_id": parent.trace_id, "span_id": parent.span_id or "0" * 16})
        self.idle.add(name)

    async def run(self):
        telemetry.new_trace()
        t = time.perf_counter()
        with telemetry.span("gen_ai.invoke_agent", f"invoke_agent {self.app.name}", None, **self.common("orchestrator"), **{
                "race.run_id": self.run_id, "race.model": self.model}) as root:
            async with asyncio.TaskGroup() as tg:
                for a in self.app.agents:
                    tg.create_task(self.agent(a, root))
            state = self.store.all()
            problems = self.app.problems(state)
            root.set_attributes({"race.result": "failed" if problems else "ok", "race.order": "impossible" if self.diverged else "forced" if self.applied else "natural", "race.ok": not problems, "race.problems": json.dumps(problems), "race.applied": self.applied, "race.diverged": self.diverged})
            if problems:
                root.status = "error"
        return {"run_id": self.run_id, "app": self.app.name, "model": self.model, "seed": self.seed, "fix": self.fix, "force": self.force,
                "applied": self.applied, "diverged": self.diverged, "ok": not problems, "problems": problems, "state": state,
                "wall_s": time.perf_counter() - t, **self.stats, "trace_id": root.trace_id, "root_id": root.span_id, "spans": self.spans}
