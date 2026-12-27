"""V2 walkthrough video, narrated and captioned. No Playwright: frames are drawn by Google Chrome.
python video2.py live   (records one real agentsan2.demo run; needs the model server)
python video2.py voice  (needs kokoro-onnx, model folder in KOKORO)
python video2.py film   (FFMPEG = path to ffmpeg)"""
import html
import json
import os
import pathlib
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = pathlib.Path(__file__).resolve().parent
RAW = HERE / "raw" / "v2"
W, H, STAGE, VOICE = 1600, 900, 760, "bm_george"
# picture, zoom (centre x %, centre y %, scale), narration. "{spoken|shown}" where the two differ.
SHOTS = [
    ("live", None, "Four AI agents run a small clinic's schedule. Every save is checked for stale data. This is a real run, but I am holding one step back, to force an unlucky order. The urgent patient loses the first slot."),
    ("6-clinic-green.jpg", None, "Normal runs never show this. This passing run looks fine in Sentry. But every tool call also records what it read and wrote, so I can ask a new question: did anything make these steps happen in this order?"),
    ("7-clinic-failed.jpg", None, "Here is that unlucky order in Sentry. The urgent desk is held back, the routine desk books first, and the result says failed."),
    ("fig-idea.png", None, "If a message makes B wait, the order is safe. If B was only later by luck, one slow night can flip it."),
    ("fig-v2-found.png", None, "My first detector trusted version checks, and that was its blind spot. After I added them, it found none of the {twenty five|25} orders that still broke things. The new detector found all {twenty five|25}."),
    ("fig-v2-scores.png", None, "Overall it found {eighty six|86} of {eighty seven|87} harmful orders. Two in three warnings were real, so I still force each one to check. Sentry's error monitoring raised nothing, even for {one hundred and ninety|190} runs that ended wrong, because nothing crashed. And the detector costs almost no time."),
    ("fig-v2-fixes.png", None, "I did that for three teams and two models: {six hundred and forty|640} runs. The clinic was written after I froze the detector, and it still found every harmful order there."),
    ("fig-v2-fixes.png", None, "The shop was the hard one. In an unlucky order, the models made new mistakes, like recording a sale twice. The detector still flagged those orders. When I followed its advice and made one more agent wait, all {forty eight|48} forced runs passed."),
    ("8-clinic-fixed.jpg", None, "The fix that lasts is simple: one agent waits for the other. In this trace I held the urgent desk back, and the routine desk waited for it. A passing run can still be a lucky run, and your traces can tell you which."),
]


def text(s, shown):
    return re.sub(r"\{(.*?)\|(.*?)\}", r"\2" if shown else r"\1", s)


def live():
    RAW.mkdir(parents=True, exist_ok=True)
    p, t0, rows = subprocess.Popen([sys.executable, "-u", "-m", "agentsan2.demo"], cwd=HERE.parent, stdout=subprocess.PIPE, text=True), time.monotonic(), []
    for line in p.stdout:
        rows.append((time.monotonic() - t0, line))
        print(line, end="")
    if p.wait():
        raise SystemExit("the live run failed")
    (RAW / "live.json").write_text(json.dumps(rows))


def voice():
    import soundfile as sf
    from kokoro_onnx import Kokoro
    m = pathlib.Path(os.environ["KOKORO"])
    k, out = Kokoro(str(m / "kokoro-v1.0.onnx"), str(m / "voices-v1.0.bin")), []
    for n, (_, _, s) in enumerate(SHOTS):
        a, rate = k.create(text(s, False), voice=VOICE, speed=1.0, lang="en-gb")
        sf.write(RAW / f"{n}.wav", a, rate)
        out.append(len(a) / rate)
    (RAW / "lengths.json").write_text(json.dumps(out))
    print([round(x, 1) for x in out], round(sum(out)), "s")


def page(cap, pic=None, zoom=None, out=""):
    body = f'<div style="padding:26px 60px;color:#e6edf3"><h2 style="margin:0 0 12px;font-size:30px">Clinic front desk, running live</h2><pre style="font:22px/1.3 monospace;margin:0">{html.escape(out)}</pre></div>'
    if pic:
        z = f"transform-origin:{zoom[0]}% {zoom[1]}%;transform:scale({zoom[2]});" if zoom else ""
        body = f'<img src="{HERE / pic}" style="position:absolute;inset:0;width:100%;height:100%;object-fit:contain;{"background:#fff;" if pic.endswith("png") else ""}{z}">'
    return f"""<meta charset=utf-8><body style="margin:0;background:#14202b;font-family:system-ui;overflow:hidden"><div style="height:{STAGE}px;overflow:hidden;position:relative">{body}</div>
<div style="height:{H - STAGE}px;display:flex;align-items:center;justify-content:center;background:#fff;color:#14202b;font:600 24px/1.3 system-ui;text-align:center;padding:0 60px;box-sizing:border-box">{html.escape(cap)}</div>"""


def shoot(job):
    n, content = job
    f, src = RAW / f"frame{n:03}.png", RAW / f"frame{n:03}.html"
    src.write_text(content)
    subprocess.run(["google-chrome", "--headless=new", "--disable-gpu", "--hide-scrollbars", "--allow-file-access-from-files", f"--window-size={W},{H}", f"--user-data-dir={RAW / f'chrome{n % 4}'}",
                    f"--screenshot={f}", f"file://{src}"], check=True, capture_output=True, timeout=60)


def film():
    """Every picture is held for as long as its narration, so voice and picture cannot drift."""
    secs, rows = json.loads((RAW / "lengths.json").read_text()), json.loads((RAW / "live.json").read_text())
    pages, holds, at, now = [], [], [], 0.0
    for n, (pic, zoom, s) in enumerate(SHOTS):
        cap, hold = text(s, True), secs[n] + .8
        at.append(now + .3)
        if pic == "live":
            out, last = "", 0.0
            for when, line in rows:
                pages.append(page(cap, out=out)); holds.append(when - last)
                out, last = out + line, when
            pages.append(page(cap, out=out)); holds.append(max(4.5, hold - last))
            now += last + holds[-1]
        else:
            pages.append(page(cap, pic, zoom)); holds.append(hold)
            now += hold
    jobs = list(enumerate(pages))
    with ThreadPoolExecutor(4) as ex:       # each worker keeps to its own Chrome profile
        list(ex.map(lambda k: [shoot(j) for j in jobs[k::4]], range(4)))
    frames = [RAW / f"frame{n:03}.png" for n in range(len(pages))]
    (RAW / "frames.txt").write_text("".join(f"file '{f}'\nduration {d:.3f}\n" for f, d in zip(frames, holds)) + f"file '{frames[-1]}'\n")
    cmd = [os.environ.get("FFMPEG", "ffmpeg"), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(RAW / "frames.txt")]
    for n in range(len(SHOTS)):
        cmd += ["-i", str(RAW / f"{n}.wav")]
    graph = ";".join(f"[{n + 1}]adelay={int(s * 1000)}:all=1[a{n}]" for n, s in enumerate(at)) + ";" + "".join(f"[a{n}]" for n in range(len(at))) + f"amix=inputs={len(at)}:normalize=0[a]"
    cmd += ["-filter_complex", graph, "-map", "0:v", "-map", "[a]", "-r", "25", "-c:v", "libx264", "-crf", "18", "-preset", "fast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
            "-movflags", "+faststart", "-t", f"{now + .5:.2f}", str(HERE / "walkthrough-v2.mp4")]
    subprocess.run(cmd, check=True)
    print("wrote walkthrough-v2.mp4", round(now), "s", [round(x, 1) for x in at])


if __name__ == "__main__":
    {"live": live, "voice": voice, "film": film}[sys.argv[1]]()
