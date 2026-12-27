import contextlib
import json
import os
from collections import deque

import sentry_sdk
from dotenv import load_dotenv
from sentry_sdk.traces import new_trace, start_span  # noqa: F401


def init(**kw):
    load_dotenv()
    dsn = kw.pop("dsn", None) or os.getenv("SENTRY_DSN")
    if dsn:
        sentry_sdk.init(dsn=dsn, traces_sample_rate=1.0, trace_lifecycle="stream", auto_enabling_integrations=False,
                        release=os.getenv("AGENTSAN_RELEASE"), **kw)
    return bool(dsn)


@contextlib.contextmanager
def span(op, name, parent=None, links=(), **attrs):
    a = {"sentry.op": op}
    if op.startswith("gen_ai."):
        a["gen_ai.operation.name"] = op.removeprefix("gen_ai.")
    a.update({k: json.dumps(v) if isinstance(v, (list, dict)) else v for k, v in attrs.items() if v is not None})
    s = start_span(name, attributes=a, parent_span=parent, active=False, links=list(links) or None)
    try:
        yield s
    except BaseException as e:
        s.status = "error"
        s.set_attribute("error.type", type(e).__name__)
        raise
    finally:
        s.end()


class Mailbox:
    """A message carries its producer's span, so the consumer can link back to it."""
    def __init__(self):
        import asyncio
        self.items, self.ready = deque(), asyncio.Event()

    def send(self, ref):
        self.items.append(ref)
        self.ready.set()

    async def receive(self):
        await self.ready.wait()
        return self.items[-1]
