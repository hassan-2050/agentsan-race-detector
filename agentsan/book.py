"""The shared yearbook database, and the checker that decides whether the finished book is correct."""
import json
import sqlite3

LIMIT, COVER = 48, 4
SECTIONS = {"Sports": 10, "Teachers": 8, "Clubs": 12}
CREDITS = ["Sara (sports day)", "Omar (science fair)", "Bilal (staff portrait)"]


class Book:
    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path)
        self.db.execute("create table kv(k text primary key, v text, version integer, writer text)")
        for k, v in {"page_budget": COVER, "photo_credits": [], "photo_spread": 0, "contents": [],
                     "sections": [{"title": t, "pages": 8} for t in SECTIONS]}.items():      # last year's template
            self.db.execute("insert into kv values(?,?,0,null)", (k, json.dumps(v)))

    def get(self, k):
        v, version, writer = self.db.execute("select v,version,writer from kv where k=?", (k,)).fetchone()
        return json.loads(v), version, writer

    def put(self, k, v, writer, expected=None):
        """Plain write, or version-checked when `expected` is given. Returns False on a version conflict."""
        cur = self.db.execute("update kv set v=?, version=version+1, writer=? where k=? and (? is null or version=?)",
                              (json.dumps(v), writer, k, expected, expected))
        self.db.commit()
        return cur.rowcount == 1

    def problems(self):
        budget, credits, spread, toc, sections = (self.get(k)[0] for k in
                                                  ("page_budget", "photo_credits", "photo_spread", "contents", "sections"))
        actual = COVER + sum(s["pages"] for s in sections) + spread
        out = []
        if actual > LIMIT:
            out.append(f"overflow:{actual}")
        if budget != actual:
            out.append(f"budget_wrong:{budget}!={actual}")
        for c in CREDITS:
            if credits.count(c) != 1:
                out.append(f"credit_{'missing' if c not in credits else 'duplicate'}:{c}")
        want, page = {}, COVER + 1
        for s in sections:
            want[s["title"]] = page
            page += s["pages"]
        if {e.get("title"): e.get("page") for e in toc} != want:
            out.append("contents_stale")
        if {s["title"]: s["pages"] for s in sections} != SECTIONS or not spread:
            out.append("work_missing")
        return out
