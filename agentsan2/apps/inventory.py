"""A school-supplies shop on a busy evening. Development app."""
from ..engine import Agent, App, Tool, fn

INT, STR = {"type": "integer"}, {"type": "string"}
START, RESTOCK, PREORDER, WEB = 10, 5, 8, 6


def problems(s):
    q = {}
    for o in s["orders"]:
        q[o["customer"]] = q.get(o["customer"], 0) + o["backpacks"]
    shipped, out = sum(q.values()), []
    if s["stock"] < 0 or shipped > START + RESTOCK:
        out.append(f"oversold:{shipped}")
    if s["stock"] != START + RESTOCK - shipped:
        out.append(f"stock_wrong:{s['stock']}!={START + RESTOCK - shipped}")
    if q.get("Green School") != PREORDER:
        out.append(f"preorder_short:{q.get('Green School', 0)}")
    if len(s["orders"]) != 2 or not q.get("Web customer"):
        out.append("order_missing_or_duplicate")
    if sorted(map(str, s["confirmed"])) != sorted(o["customer"] for o in s["orders"]):
        out.append("confirmation_stale")
    return out


def seller(customer, n):
    ship = lambda r: min(n, r["read_stock"]["backpacks"])
    return (f"{customer} wants {n} backpacks. First read the stock. Ship {n} backpacks, or everything that is left if there are fewer than {n}. "
            f"Save the stock with new_stock = backpacks minus the number you ship. Then record the order for '{customer}' with the number you ship.",
            ("read_stock", "save_stock", "record_order"),
            [("read_stock", None), ("save_stock", lambda r: {"new_stock": r["read_stock"]["backpacks"] - ship(r)}),
             ("record_order", lambda r: {"customer": customer, "backpacks": ship(r)})])


def make(name, start, customer, n):
    task, tools, script = seller(customer, n)
    return {name: Agent(task, tools, start, script)}


APP = App(
    name="inventory",
    place=" of a school-supplies shop",
    state={"stock": START, "orders": [], "confirmed": []},
    tools={
        "read_stock": Tool(fn("read_stock", "Read how many backpacks are in stock."), reads="stock", view=lambda v: {"backpacks": v}),
        "save_stock": Tool(fn("save_stock", "Save the new number of backpacks in stock.", new_stock=INT), writes="stock", apply=lambda v, a: int(a["new_stock"])),
        "record_order": Tool(fn("record_order", "Add one shipped order to the order list.", customer=STR, backpacks=INT), writes="orders", atomic=True,
                             apply=lambda v, a: v + [{"customer": a["customer"], "backpacks": int(a["backpacks"])}],
                             once=lambda v, a: [o for o in v if o["customer"] != a["customer"]] + [{"customer": a["customer"], "backpacks": int(a["backpacks"])}]),
        "read_orders": Tool(fn("read_orders", "Read all recorded orders."), reads="orders"),
        "save_confirmations": Tool(fn("save_confirmations", "Save the names of all customers who get a confirmation.", customers={"type": "array", "items": STR}),
                                   writes="confirmed", atomic=True, apply=lambda v, a: list(a["customers"])),
    },
    agents={
        **make("preorder_desk", 0, "Green School", PREORDER),
        "restocker": Agent(f"A delivery of {RESTOCK} backpacks arrived. Read the stock, add {RESTOCK}, and save the new stock.", ("read_stock", "save_stock"), 3,
                           [("read_stock", None), ("save_stock", lambda r: {"new_stock": r["read_stock"]["backpacks"] + RESTOCK})]),
        **make("web_shop", 6, "Web customer", WEB),
        "confirmer": Agent("Read all recorded orders, then save the customer names of all of them as confirmations.", ("read_orders", "save_confirmations"), 10,
                           [("read_orders", None), ("save_confirmations", lambda r: {"customers": [o["customer"] for o in r["read_orders"]]})]),
    },
    problems=problems,
    rules=[{"id": "preorder-comes-first", "kind": "limit", "resources": ["db:stock"], "says": "Everyone shares the stock, and the pre-order must be filled"},
           {"id": "confirm-after-orders", "kind": "precedes", "resources": ["db:orders"], "says": "Confirmations are written after all orders are recorded"}],
    waits={1: {"confirmer": ["preorder_desk", "web_shop"]}, 2: {"web_shop": ["preorder_desk"]},
           4: {"web_shop": ["preorder_desk", "restocker"]}},      # added after the counted runs, on V2's advice
)
