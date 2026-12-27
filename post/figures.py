"""Draw the post's cover and charts from results/. Needs Playwright and Chrome. python post/figures.py"""
import json
import pathlib

from playwright.sync_api import sync_playwright

POST = pathlib.Path(__file__).resolve().parent
L = lambda f: [json.loads(x) for x in open(POST.parent / "results" / f"{f}.jsonl")]
INK, SOFT, RED, OFF = "#191919", "#666666", "#dc3c3d", "#e3e3e3"
SAY = {("page_planner/read_page_budget#1", "photo_editor/save_page_budget#1"): "Planner reads the page budget after the photo editor saves it",
       ("page_planner/save_page_budget#1", "photo_editor/read_page_budget#1"): "Planner saves the page budget after the photo editor reads it",
       ("page_planner/save_page_budget#1", "photo_editor/save_page_budget#1"): "Planner saves the page budget after the photo editor saves it",
       ("photo_editor/save_photo_credits#1", "writer/read_photo_credits#1"): "Photo editor saves credits after the writer reads them",
       ("photo_editor/save_photo_credits#1", "writer/save_photo_credits#1"): "Photo editor saves credits after the writer saves them",
       ("writer/save_section#1", "toc_builder/read_sections#1"): "Writer saves section 1 after the contents page reads it",
       ("writer/save_section#2", "toc_builder/read_sections#1"): "Writer saves section 2 after the contents page reads it",
       ("writer/save_section#3", "toc_builder/read_sections#1"): "Writer saves section 3 after the contents page reads it",
       ("photo_editor/read_photo_credits#1", "writer/save_photo_credits#1"): "Photo editor reads credits after the writer saves them"}


def t(x, y, s, size=17, color=INK, anchor="start", weight=400):
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" text-anchor="{anchor}" font-weight="{weight}">{s}</text>'


def svg(w, h, body, bg="#fff"):
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" font-family="system-ui" style="background:{bg};display:block">{body}</svg>'


def orders():
    cols = (("Before", "forced"), ("First fix", "forced-fixed"), ("Second fix", "forced-fixed2"))
    out = [t(40, 46, "Every dangerous order, forced five times", 25, weight=700),
           f'<rect x="40" y="62" width="14" height="14" rx="3" fill="{RED}"/>' + t(62, 75, "broken yearbook", 16, SOFT),
           f'<rect x="226" y="62" width="14" height="14" rx="3" fill="{OFF}"/>' + t(248, 75, "correct yearbook", 16, SOFT)]
    for c, (name, f) in enumerate(cols):
        x, rows = 580 + c * 176, L(f)
        out.append(t(x, 118, name, 18, weight=700) + t(x, 566, f"{sum(not r['ok'] for r in rows)} of {len(rows)} broken", 17, weight=700))
        for n, k in enumerate(SAY):
            v = [r["ok"] for r in rows if tuple(r["force"]) == k]
            assert len(v) == 5
            out += [f'<rect x="{x + i * 26}" y="{140 + n * 45}" width="24" height="24" rx="4" fill="{OFF if ok else RED}"/>' for i, ok in enumerate(sorted(v))]
    out += [t(40, 157 + n * 45, s) for n, s in enumerate(SAY.values())]
    return svg(1100, 590, "".join(out))


def idea():
    def box(x, y, s, c="#eef3fb"):
        return f'<rect x="{x}" y="{y}" width="210" height="46" rx="8" fill="{c}"/>' + t(x + 105, y + 29, s, 16, anchor="middle", weight=600)
    arrow = '<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="#191919"/></marker></defs>'
    out = [arrow, t(40, 46, "Two steps in a row are not always two steps in order", 25, weight=700)]
    for x, head, foot in ((40, "Safe: something makes B wait", "B can never run first"), (590, "Race: B just happened to be later", "One slow night, and B runs first")):
        out += [t(x, 96, head, 19, weight=700), box(x, 122, "A saves the budget"), box(x + 260, 206, "B reads the budget"), t(x, 292, foot, 17, SOFT)]
    out.append('<path d="M145 168v61h149" fill="none" stroke="#191919" stroke-width="2" marker-end="url(#a)"/>' + t(155, 218, "message", 15, SOFT))
    out.append(f'<path d="M695 168v61h149" fill="none" stroke="{RED}" stroke-width="2" stroke-dasharray="6 5"/>' + t(705, 218, "nothing", 15, SOFT))
    return svg(1100, 316, "".join(out))


def cover():
    d = "".join(f'<circle cx="{66 + (i % 25) * 24}" cy="{244 + i // 25 * 26}" r="8" fill="#3ddc97"/>' for i in range(50))
    d += "".join(f'<path d="M{724 + i * 36} 236l18 34h-36z" fill="#ff6b5e"/>' for i in range(6))
    return svg(1000, 420, t(56, 88, "Nothing went wrong", 50, "#fff", weight=800) + t(56, 146, "in 50 runs", 50, "#fff", weight=800)
               + d + t(56, 322, "50 green traces", 24, "#fff", weight=700) + t(706, 322, "6 real failures", 24, "#fff", weight=700)
               + t(706, 352, "hiding inside them", 21, "#a9c4bd"), "#0d2b2a")


with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome")
    page = b.new_page(viewport={"width": 1110, "height": 1360}, device_scale_factor=2)
    figs = {"cover": cover(), "fig-idea": idea(), "fig-orders": orders()}
    for name, html in figs.items():
        page.set_content(f'<body style="margin:0"><div id=f style="display:inline-block">{html}</div>')
        page.locator("#f").screenshot(path=POST / f"{name}.png")
    page.set_content('<body style="margin:0;background:#888">' + "".join(f"<div style='margin:4px'>{h}</div>" for h in figs.values()))
    (POST / "raw").mkdir(exist_ok=True)
    page.screenshot(path=POST / "raw" / "sheet.png")
    b.close()
