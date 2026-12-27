"""Walkthrough video: one live broken night, then the Sentry pages, narrated and captioned.
python video.py voice   (needs kokoro-onnx, model folder in KOKORO)
python video.py film    (needs playwright and imageio-ffmpeg; AGENT_CMD runs agentsan.demo)"""
import base64
import json
import os
import pathlib
import re
import shlex
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
RAW = HERE / "raw"
W, H, STAGE = 1600, 900, 760
# picture, zoom (centre x %, centre y %, scale), narration. "spoken|shown" where the two differ.
SHOTS = [
    ("live", None, "Four AI agents finish a school yearbook overnight, sharing one small database. This is a real run on one graphics card. I am holding back one save, to force an unlucky order. Watch the result: a broken book, with too many pages."),
    ("2-green.jpg", None, "On normal nights that never happened. {Fifty|50} runs, {fifty|50} correct books. This is one of those runs in Sentry. Each bar is an agent, a model call, or a tool call, and everything looks fine."),
    ("2-green.jpg", (40, 38, 1.7), "But look closer. The page planner saves the page budget, and later the photo editor reads it. In this trace, nothing makes the photo editor wait. It just started later."),
    ("fig-idea.png", None, "That is a race. If a message makes B wait, the order is safe. If B was only later by luck, one slow night can flip it."),
    ("5-dashboard.jpg", (67.4, 0, 1.9), "Each tool call in Sentry also records what it read and wrote. So my detector went through the {fifty|50} good traces, and found nine pairs of steps with nothing keeping them in order."),
    ("fig-orders.png", None, "A prediction is only a guess, so I forced each of the nine orders five times. Six of them broke the book, every single time."),
    ("3-failed.jpg", None, "Here is one of those failures. The photo editor went first, and the planner read the budget only after that. The book ended up with {fifty two|52} pages, and the limit is {forty eight|48}."),
    ("3-failed.jpg", (96, 60, 1.7), "Sentry shows which order was forced, and that the book was not correct."),
    ("fig-orders.png", (62, 40, 1.35), "My first fix refused any save based on old data. Normal runs passed, and the detector went quiet. But when I forced the orders again, ten of {forty five|45} runs still broke. The detector had a blind spot."),
    ("4-fixed.jpg", None, "The second fix makes the photo editor wait for the planner. Here I held the planner back for a long time, and the photo editor simply waited for it."),
    ("fig-orders.png", None, "Now all {forty five|45} forced runs are correct, and so are {seventy|70} normal ones. It is one small team of agents on one computer, but the lesson was clear: a passing run can still be a lucky run."),
]
PAGE = f"""<body style="margin:0;background:#14202b;font-family:system-ui;overflow:hidden">
<div style="height:{STAGE}px;overflow:hidden;position:relative">
<img id=pic style="position:absolute;inset:0;width:100%;height:100%;object-fit:contain;display:none">
<div id=live style="padding:28px 70px;color:#e6edf3"><h2 style="margin:0 0 14px;font-size:30px">Yearbook night, running live</h2><pre id=out style="font:23px/1.32 monospace;margin:0"></pre></div></div>
<div id=cap style="height:{H - STAGE}px;display:flex;align-items:center;justify-content:center;background:#fff;color:#14202b;font:600 25px/1.3 system-ui;text-align:center;padding:0 60px;box-sizing:border-box"></div>"""


def text(s, shown):
    return re.sub(r"\{(.*?)\|(.*?)\}", r"\2" if shown else r"\1", s)


def voice():
    import soundfile as sf
    from kokoro_onnx import Kokoro
    RAW.mkdir(exist_ok=True)
    m = pathlib.Path(os.environ["KOKORO"])
    k = Kokoro(str(m / "kokoro-v1.0.onnx"), str(m / "voices-v1.0.bin"))
    out = []
    for n, (_, _, s) in enumerate(SHOTS):
        a, rate = k.create(text(s, False), voice="am_michael", speed=1.0, lang="en-us")
        sf.write(RAW / f"{n}.wav", a, rate)
        out.append(len(a) / rate)
    (RAW / "lengths.json").write_text(json.dumps(out))
    print([round(x, 1) for x in out], round(sum(out)), "s")


def film():
    """Every picture is held for exactly as long as its narration, so voice and picture cannot drift."""
    import imageio_ffmpeg
    from playwright.sync_api import sync_playwright
    secs = json.loads((RAW / "lengths.json").read_text())
    frames, at, now = [], [], 0.0
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome")
        page = b.new_page(viewport={"width": W, "height": H})
        page.set_content(PAGE)

        def shoot():
            shoot.n += 1
            f = RAW / f"frame{shoot.n}.png"
            page.screenshot(path=f)
            return f
        shoot.n = 0
        for n, (pic, zoom, s) in enumerate(SHOTS):
            page.evaluate("t => { cap.textContent = t }", text(s, True))
            at.append(now + .3)
            hold = secs[n] + .8
            if pic == "live":
                run = subprocess.Popen(shlex.split(os.environ.get("AGENT_CMD", "python -u -m agentsan.demo")),
                                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True)
                t0 = last = time.monotonic()
                f = shoot()
                for line in run.stdout:
                    t = time.monotonic()
                    page.evaluate("t => { out.textContent += t }", line)
                    frames.append((f, t - last))
                    f, last = shoot(), t
                if run.wait():
                    raise SystemExit("the live run failed")
                hold = max(4.5, hold - (last - t0))
                now += last - t0
            else:
                png = pic.endswith("png")
                src = f"data:image/{'png' if png else 'jpeg'};base64," + base64.b64encode((HERE / pic).read_bytes()).decode()
                page.evaluate("""([src, z, white]) => { live.style.display = 'none'; pic.style.display = 'block';
                    pic.style.background = white ? '#fff' : 'none';
                    if (z) pic.style.transformOrigin = z[0] + '% ' + z[1] + '%';
                    pic.style.transform = z ? 'scale(' + z[2] + ')' : 'none';
                    pic.src = src; return pic.decode() }""", [src, zoom, png])
                f = shoot()
            frames.append((f, hold))
            now += hold
        b.close()
    lst = "".join(f"file '{f}'\nduration {d:.3f}\n" for f, d in frames) + f"file '{frames[-1][0]}'\n"
    (RAW / "frames.txt").write_text(lst)
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(RAW / "frames.txt")]
    for n in range(len(SHOTS)):
        cmd += ["-i", str(RAW / f"{n}.wav")]
    graph = ";".join(f"[{n + 1}]adelay={int(s * 1000)}:all=1[a{n}]" for n, s in enumerate(at))
    graph += ";" + "".join(f"[a{n}]" for n in range(len(at))) + f"amix=inputs={len(at)}:normalize=0[a]"
    cmd += ["-filter_complex", graph, "-map", "0:v", "-map", "[a]", "-r", "25", "-c:v", "libx264", "-crf", "18", "-preset", "fast",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-t", f"{now + .5:.2f}", str(HERE / "walkthrough.mp4")]
    subprocess.run(cmd, check=True)
    (RAW / "at.json").write_text(json.dumps(at))
    print("wrote walkthrough.mp4", round(now), "s", [round(x, 1) for x in at])


{"voice": voice, "film": film}[sys.argv[1]]()
