"""Gate 13, scrolling: the wheel over everything (wheel_audit.js), and the line being read while things happen
(scroll_rows.js), in Chromium and in WebKit, on a data folder that holds as much as a year of work.

python testkit/technical.py scrolling --app DIR [--quick] [--only REGEX]"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .lab import HERE, App, Script, clean_env

KIT = HERE.parent
MAKE = '''"""The files the previews show. python make.py deck|memo|sheet NAME TIME"""
import sys
what, name, t = sys.argv[1:4]
if what == "deck":
    from pptx import Presentation
    p = Presentation()
    for i in range(14):
        s = p.slides.add_slide(p.slide_layouts[1]); s.shapes.title.text = f"Rent rose {i + 3}% in region {i + 1}"
        s.placeholders[1].text = "Margin and cash\\nThe plan" + (f"\\nMade again {t}" if i == 11 else "")
    p.save(name)
elif what == "memo":
    import docx
    d = docx.Document()
    for i in range(160):
        d.add_paragraph(f"Line {i + 1} of part memo: rent, margin and cash, told once more so that the pages are filled. " * 2 + (f"Made again {t}." if i == 150 else ""))
    d.save(name)
else:
    from openpyxl import Workbook
    wb = Workbook()
    for k in range(40):
        ws = wb.active if not k else wb.create_sheet(); ws.title = f"Tab {k + 1}"
        for r in range(1, 160):
            ws.append([f"Row {r} of tab {k + 1}", r * 3, r * k, t if r == 150 else ""])
    wb.save(name)
'''


PANEL = "I am using the meshpool panel."      # such a chat can ask with a card


def _text(part, n):
    return "\n\n".join(f"Line {i + 1} of part {part}: rent, margin and cash for the month." for i in range(n))


def _table(part, rows, cols=4):
    head = "| Month of " + part + " | " + " | ".join(f"Column {c} of the plan" if cols > 5 else ("Rent", "Margin", "Cash")[c % 3] for c in range(cols - 1)) + " |"
    return head + "\n|" + "---|" * cols + "\n" + "\n".join(f"| {part} month {i + 1} | " + " | ".join(str(1000 * (c + 1) + i) for c in range(cols - 1)) + " |" for i in range(rows))


def long_chat(home: Path, sid: str, turns: int, workdir: Path):
    """A stored chat of 2 x turns messages, every line of its own."""
    d = home / "runs" / "sessions" / sid
    d.mkdir(parents=True)
    ev, t = [], time.time() - 86400 * 3
    for k in range(turns):
        ev.append({"type": "user", "text": f"Question {k + 1} of the long chat: what changed in the month?", "images": [], "plan": False, "t": t})
        body = _text(f"answer{k + 1}", 3 + k % 7) + ("\n\n" + _table(f"answer{k + 1}", 4) if k % 5 == 0 else "") + ("\n\n```python\n" + "\n".join(f"v{i} = {i}" for i in range(9)) + "\n```" if k % 6 == 1 else "")
        ev.append({"type": "assistant", "text": body, "streamed": True, "has_tools": False, "t": t + 5})
        ev.append({"type": "turn_end", "turn": {"in": 1000, "cached": 900, "out": 80, "calls": 1}, "session": {"in": 1000, "cached": 900, "out": 80, "calls": 1}, "context": None, "t": t + 6})
        t += 600
    s = {"id": sid, "workdir": str(workdir), "title": "Five hundred messages", "created": ev[0]["t"], "updated": t, "harness": "meshpool-work", "kind": "cowork",
         "usage": {"in": 1, "cached": 0, "out": 1, "calls": 1}, "events": ev, "messages": []}
    (d / "session.json").write_text(json.dumps(s))
    (d / "transcript.jsonl").write_text("".join(json.dumps(e) + "\n" for e in ev))
    (d / "transcript.state.json").write_text('{"running": false}')
    (d / "meta.json").write_text(json.dumps({"kind": "cowork", "mode": "auto", "model": "deepseek-v4.1-flash", "plan": False, "unread": False, "scratch": False}))


def seed(app_dir: Path, work: Path) -> tuple[App, dict]:
    """The heavy home of run_all.sh, with the chats and files scroll_rows.js reads in."""
    app = App(app_dir, work, start=False)
    seeds = app_dir.parent / "testkit" if (app_dir.parent / "testkit" / "seed_heavy.py").exists() else KIT
    for s in ("seed_heavy", "synth_long_session", "seed_memory"):
        r = subprocess.run([sys.executable, str(seeds / f"{s}.py"), str(app.home)], env=clean_env(app.home), capture_output=True, text=True, timeout=300)
        if r.returncode:
            raise RuntimeError(f"{s}: {r.stderr[-600:]}")
    folder, root = work / "Rents", app.home / "work"
    folder.mkdir()
    (folder / "make.py").write_text(MAKE)
    (folder / "notes.md").write_text("# Notes\n\n" + _text("notes", 40))
    for what, name in (("deck", "board.pptx"), ("memo", "memo.docx"), ("sheet", "plan.xlsx"), ("memo", "notes.docx")):
        subprocess.run([sys.executable, "make.py", what, name, "1"], cwd=folder, check=True)
    shutil.copy(folder / "notes.docx", root / "notes.docx")
    from PIL import Image
    Image.new("RGB", (900, 700), (40, 90, 140)).save(folder / "late.png")
    long_chat(app.home, "20261203-101010-0500", 250, folder)
    app.start()
    app.project(folder)

    def chat(turns, mode="bypass"):
        sid = app.chat(folder, mode=mode)
        for n, (say, steps) in enumerate(turns):
            app.send(sid, say, steps)
            v = app.wait(sid, 120)
            if v["state"] != "idle":
                raise RuntimeError(f"a chat to read in could not be made: {v['state']}")
        return sid
    look = {"calls": [["shell", {"command": "ls; cat notes.md"}]]}
    s = {"reader": chat([(f"Part {'abcdef'[k]}, please", [{"text": f"Line 1 of part first{k}: I look at the notes.", **look}, {"text": _text(f"answer{k}", 14) + "\n\n" + _table(f"answer{k}", 6) + "\n\n" + _text(f"close{k}", 6)}]) for k in range(5)]),
         "other": chat([("Something else, please", [{"text": _text("other", 40)}])]),
         "picture": chat([("The chart, please", [{"text": _text("before", 6) + "\n\n![Rents](late.png)\n\n" + _text("after", 40)}])]),
         "wide": chat([("A wide table and the code, please", [{"text": _text("wide", 12) + "\n\n" + _table("wide", 12, 14) + "\n\n" + _text("middle", 8) + "\n\n```python\n" + "\n".join(f"value_{i} = compute(month={i}, " + "rent=1000, " * (18 if i % 9 == 0 else 2) + ")" for i in range(90)) + "\n```\n\n" + _text("last", 30)}])]),
         "asker": chat([(PANEL + f" Part {'abc'[k]}, please", [{"text": _text(f"ask{k}", 25)}]) for k in range(3)]),
         "asks": chat([("Say hello", [{"text": _text("hello", 20)}])], mode="ask"),
         "long500": "20261203-101010-0500", "long": "20261202-153914-0128", "root": str(root),
         "previews": [["deck", "board.pptx", "python3 make.py deck board.pptx 2"], ["memo", "memo.docx", "python3 make.py memo memo.docx 2"], ["sheet", "plan.xlsx", "python3 make.py sheet plan.xlsx 2"]]}
    (work / "setup.json").write_text(json.dumps(s))
    return app, s


def node(script: str, *args, env=None, limit=1800) -> tuple[int, str]:
    root = subprocess.run(["npm", "root", "-g"], capture_output=True, text=True).stdout.strip()
    e = dict(os.environ, NODE_PATH=root, **(env or {}))
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
        e.pop(k, None)                                    # only the app on this computer is opened
    try:
        r = subprocess.run(["node", str(KIT / script), *map(str, args)], env=e, capture_output=True, text=True, timeout=limit)
        return r.returncode, r.stdout + r.stderr
    except subprocess.TimeoutExpired as x:
        return 124, (x.stdout or b"").decode("utf-8", "replace") + f"\nstopped after {limit} s"


FULL = [(e, s, z) for e in ("chromium", "webkit") for s in ("1000x560", "1440x900", "760x900") for z in ("1", "1.25", "2")]
QUICK = [("chromium", "1440x900", "1"), ("webkit", "1440x900", "1"), ("chromium", "760x900", "1"), ("chromium", "1000x560", "1.25")]
TESTS = ("test_page_scroll_0054 test_scroll_0035 test_steady_scroll_0043 test_smooth_0052 test_chat_place_kept_0052 test_jitter018 "
         "test_polish_motion test_ui_deck_viewer").split()


def finds(text: str) -> list[str]:
    return [x[5:].strip()[:400] for x in text.splitlines() if x.startswith("FIND")]


def verdict(code: int, text: str) -> tuple[str, str]:
    """An audit that stopped, or looked at nothing, has not passed."""
    import re
    m = re.findall(r"(\d+)/(\d+) passed", text)
    if not m or code not in (0, 1) or int(m[-1][1]) == 0:
        return "NOT RUN", "it stopped: " + " ".join(text.split())[-300:]
    return ("pass" if code == 0 and m[-1][0] == m[-1][1] else "FAIL"), f"{m[-1][0]} of {m[-1][1]}"


def tests(app_dir: Path, names, only="") -> list[dict]:
    """The app's own scroll tests, each file on its own. A skip is not a pass."""
    import re
    out = []
    for n in names:
        if not (app_dir / "tests" / f"{n}.py").exists():
            out.append({"what": n, "state": "NOT RUN", "said": "this version has no such test"})
            continue
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider", f"tests/{n}.py", *(["-k", only] if only else [])], cwd=app_dir, env=clean_env(Path("/nonexistent")) | {"HOME": os.environ["HOME"], "MESHPOOL_HOME": ""},
                           capture_output=True, text=True, timeout=1800)
        last = (r.stdout.strip().splitlines() or [""])[-1]
        skip = re.search(r"(\d+) skipped", last)
        out.append({"what": n, "state": "pass" if r.returncode == 0 and not skip else "NOT RUN" if r.returncode == 0 else "FAIL", "said": last.strip("= ") + ("" if r.returncode == 0 else " | " + " ".join(x for x in r.stdout.splitlines() if x.startswith(("FAILED", "E  ")))[:300])})
    return out


def run(app_dir: Path, work: Path, seed: int = 1, amount: int = 1, only: str = "", say=print) -> dict:
    """only: a regex over 'engine size zoom part'; the parts are wheel, rows, smooth, motion, tests. "quick" is four
    windows in place of eighteen."""
    import re
    quick = only.startswith("quick")
    rx = re.compile(only.removeprefix("quick").strip() or ".")
    app, s = seed_(app_dir, work, say)
    rows = []

    def add(what, state, said, found=(), t0=None):
        rows.append({"what": what, "state": state, "said": said, "found": list(found), "seconds": round(time.time() - t0) if t0 else None})
        say(f"{state}: {what}: {said}" + "".join("\n     " + f for f in list(found)[:12]))
    try:
        for e, size, zoom in QUICK if quick else FULL:
            env = {"ENGINE": e, "SIZE": size, "ZOOM": zoom, "JOBS": "1" if e == "webkit" else "4", "FILES": s["root"]}
            for part, args in (("wheel", ("wheel_audit.js", app.port, work / "wheel.json")), ("rows", ("scroll_rows.js", app.port, app.model.port, work / "setup.json", work / "rows.json"))):
                name = f"{e} {size} {zoom} {part}"
                if rx.search(name):
                    t0 = time.time()
                    code, text = node(*args, env=env, limit=3600)
                    add(name, *verdict(code, text), finds(text), t0)
        if rx.search("smooth"):
            t0 = time.time()
            code, text = node("smooth_audit.js", app.port, work / "smooth.json", limit=1800)
            add("smooth, processor slowed four times", *verdict(code, text), finds(text), t0)
        if rx.search("motion"):
            t0 = time.time()
            code, text = node("motion_audit.js", work / "motion", app.port, limit=1200)
            f = work / "motion" / "motion.json"
            add("motion", "pass" if code == 0 and f.exists() else "NOT RUN", " ".join(text.split())[-300:], (), t0)
        if rx.search("tests"):
            for r in tests(app_dir, TESTS):
                rows.append(r)
                say(f"{r['state']}: {r['what']}: {r['said']}")
    finally:
        app.close()
    n = {k: sum(r["state"] == k for r in rows) for k in ("pass", "FAIL", "NOT RUN")}
    bad = [f"{r['what']}: {f}" for r in rows for f in r.get("found", [])]
    return {"said": f"{n['pass']} parts pass, {n['FAIL']} fail, {n['NOT RUN']} NOT RUN; {len(bad)} findings" + (" (quick)" if quick else ""), "rows": rows, "faults": bad,
            "pass": not only and n["FAIL"] == n["NOT RUN"] == 0}


def seed_(app_dir, work, say):
    t0 = time.time()
    r = seed(app_dir, work)
    say(f"a data folder of a year's work is made ({time.time() - t0:.0f} s)")
    return r
