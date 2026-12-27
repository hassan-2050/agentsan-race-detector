"""The V1 yearbook, on the V2 engine. Development app."""
from ..engine import Agent, App, Tool, fn

INT, STR = {"type": "integer"}, {"type": "string"}
LIMIT, COVER, SECTIONS = 48, 4, {"Sports": 10, "Teachers": 8, "Clubs": 12}
CREDITS = ["Sara (sports day)", "Omar (science fair)", "Bilal (staff portrait)"]


def save_section(rows, a):
    if a["title"] not in SECTIONS:
        raise ValueError(f"unknown section {a['title']}")
    return [{**x, "pages": a["pages"]} if x["title"] == a["title"] else x for x in rows]


def pages(sections):
    out, page = {}, COVER + 1
    for s in sections:
        out[s["title"]], page = page, page + s["pages"]
    return out


def problems(s):
    actual, out = COVER + sum(x["pages"] for x in s["sections"]) + s["photo_spread"], []
    if actual > LIMIT:
        out.append(f"overflow:{actual}")
    if s["page_budget"] != actual:
        out.append(f"budget_wrong:{s['page_budget']}!={actual}")
    out += [f"credit_missing:{c}" for c in CREDITS if s["photo_credits"].count(c) != 1]
    if {e.get("title"): e.get("page") for e in s["contents"]} != pages(s["sections"]):
        out.append("contents_stale")
    if {x["title"]: x["pages"] for x in s["sections"]} != SECTIONS or not s["photo_spread"]:
        out.append("work_missing")
    return out


spread = lambda r: min(18, r["read_page_budget"]["pages_left"])
APP = App(
    name="yearbook",
    place=" of a school yearbook",
    state={"page_budget": COVER, "photo_credits": [], "photo_spread": 0, "contents": [], "sections": [{"title": t, "pages": 8} for t in SECTIONS]},
    tools={
        "read_page_budget": Tool(fn("read_page_budget", "Read how many pages are used and how many are left."), reads="page_budget",
                                 view=lambda v: {"pages_used": v, "pages_left": LIMIT - v}),
        "save_page_budget": Tool(fn("save_page_budget", "Save the new total of used pages in the whole book.", new_total=INT), writes="page_budget",
                                 apply=lambda v, a: int(a["new_total"])),
        "save_photo_spread": Tool(fn("save_photo_spread", "Save the size of the photo spread.", pages=INT), writes="photo_spread", atomic=True,
                                  apply=lambda v, a: int(a["pages"])),
        "read_photo_credits": Tool(fn("read_photo_credits", "Read the list of photo credits."), reads="photo_credits"),
        "save_photo_credits": Tool(fn("save_photo_credits", "Replace the whole list of photo credits.", credits={"type": "array", "items": STR}),
                                   writes="photo_credits", apply=lambda v, a: list(a["credits"])),
        "save_section": Tool(fn("save_section", "Save one finished section.", title=STR, pages=INT, text=STR), writes="sections", atomic=True, apply=save_section),
        "read_sections": Tool(fn("read_sections", "Read every section with its page count, in book order."), reads="sections"),
        "save_contents": Tool(fn("save_contents", "Save the contents page.", entries={"type": "array", "items": {
            "type": "object", "properties": {"title": STR, "page": INT}, "required": ["title", "page"]}}), writes="contents", atomic=True, apply=lambda v, a: a["entries"]),
    },
    agents={
        "page_planner": Agent("Reserve 30 pages for the sections: read the page budget, add 30 to the pages used, and save the new total.",
                              ("read_page_budget", "save_page_budget"), 0,
                              [("read_page_budget", None), ("save_page_budget", lambda r: {"new_total": r["read_page_budget"]["pages_used"] + 30})]),
        "photo_editor": Agent("First read the page budget. The photo spread should have 18 pages. If pages_left is less than 18, the spread gets exactly pages_left "
                              "pages instead. Save the page budget with new_total = pages_used + spread pages, then save the photo spread. Then read the photo credits "
                              "and save the list with 'Sara (sports day)' and 'Omar (science fair)' added, keeping every existing credit.",
                              ("read_page_budget", "save_photo_spread", "save_page_budget", "read_photo_credits", "save_photo_credits"), 3,
                              [("read_page_budget", None), ("save_page_budget", lambda r: {"new_total": r["read_page_budget"]["pages_used"] + spread(r)}),
                               ("save_photo_spread", lambda r: {"pages": spread(r)}), ("read_photo_credits", None),
                               ("save_photo_credits", lambda r: {"credits": r["read_photo_credits"] + CREDITS[:2]})]),
        "writer": Agent("Save these finished sections one by one, each with a warm two-sentence text you write: Sports (10 pages), Teachers (8 pages), Clubs (12 pages). "
                        "Then read the photo credits and save the list with 'Bilal (staff portrait)' added, keeping every existing credit.",
                        ("save_section", "read_photo_credits", "save_photo_credits"), 7,
                        [("save_section", lambda r, t=t, p=p: {"title": t, "pages": p, "text": "x"}) for t, p in SECTIONS.items()]
                        + [("read_photo_credits", None), ("save_photo_credits", lambda r: {"credits": r["read_photo_credits"] + CREDITS[2:]})]),
        "toc_builder": Agent(f"Build the contents page: read the sections, then save each title with its first page. The first section starts on page {COVER + 1}; "
                             "each next one starts where the previous one ends.", ("read_sections", "save_contents"), 14,
                             [("read_sections", None), ("save_contents", lambda r: {"entries": [{"title": t, "page": p} for t, p in pages(r["read_sections"]).items()]})]),
    },
    problems=problems,
    rules=[{"id": "book-has-48-pages", "kind": "limit", "resources": ["db:page_budget"], "says": "The sections and the photo spread share 48 pages"},
           {"id": "every-credit-kept", "kind": "complete", "resources": ["db:photo_credits"], "says": "No photo credit may be lost"},
           {"id": "contents-after-sections", "kind": "precedes", "resources": ["db:sections"], "says": "The contents page is built from finished sections"}],
    waits={1: {"toc_builder": ["writer"]}, 2: {"photo_editor": ["page_planner"]}},
)
