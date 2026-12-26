"""At once: five chats working side by side, each in its own folder, and two in one folder that write the same files.
Nothing of one shows up in another, the app keeps answering, and Undo of one leaves the other's work.

python testkit/technical.py together --app DIR [--scale 0.1]     full size: 60 minutes"""
from __future__ import annotations

import random
import re
import shutil
import threading
import time
from pathlib import Path

from .cutoff import broken, said
from .lab import App
from .undo import fixture, py, snap


def turn(name: str, k: int, rng) -> list[dict]:
    mark = f"{name}{k}"
    st = [{"text": f"{mark}w I begin.", "wps": 30, "calls": [["shell", {"command": f"echo {mark} >> {name}.txt; sleep {rng.random() * 2:.1f}"}]]},
          {"calls": [["edit_office_file", {"path": "plan.xlsx", "operations": [{"op": "set_cell", "sheet": "Plan", "cell": "D1", "value": mark}]}]]},
          {"calls": [["read_document", {"path": "plan.xlsx"}]]}]
    if rng.random() < .3:
        st.append({"fault": rng.choice(["drop", "503"])})
    if rng.random() < .3:
        st.append({"calls": [["make_document", {"markdown": f"# {mark}\n\nRent.", "filename": f"{name}.docx"}]]})
    return st + [{"text": f"{mark}w is done. " + "The rent and the margin are in the sheet. " * rng.randint(2, 30), "wps": 80}]


def five(app: App, work: Path, rng, seconds: float, say) -> list[str]:
    bad, names, lag, rss, turns = [], ["alpha", "bravo", "carol", "delta", "echos"], [], [], [0]
    stop = threading.Event()

    def watch():
        while not stop.wait(1):
            t = time.time()
            try:
                app.api("/api/projects", timeout=60)
                lag.append(time.time() - t)
            except OSError as e:
                bad.append(f"STUCK the app did not answer for {time.time() - t:.0f} s: {e}")
            rss.append(memory(app))

    def worker(name, r):
        d = work / f"at once {name}"
        d.mkdir()
        fixture(d, r)
        (d / "big.csv").unlink()
        app.project(d)
        sid, k, t0 = app.chat(d), 0, time.time()
        while time.time() - t0 < seconds or k < 2:
            k += 1
            app.send(sid, f"Round {name}, please", turn(name, k, r))
            v = app.wait(sid, 180)
            text = said(v)[0]
            turns[0] += 1
            if v.get("stuck") or f"{name}{k}w is done" not in text:
                bad.append(f"STUCK {name}, turn {k}: {v.get('state')}, its reply is not there")
                if v.get("stuck"):
                    return
            for o in names:
                if o != name and re.search(rf"{o}\d+w", text):
                    bad.append(f"WRONG words of {o} are in the chat {name}")
        lines = (d / f"{name}.txt").read_text().split()
        if lines != [f"{name}{i}" for i in range(1, k + 1)]:
            bad.append(f"WRONG {name}.txt holds {len(lines)} lines for {k} turns")
        bad.extend("LOST " + b for b in broken(d))
        other = [p for o in names if o != name for p in d.glob(o + "*")]
        if other:
            bad.append(f"WRONG files of another chat in {name}: {other}")
    w = threading.Thread(target=watch, daemon=True)
    w.start()
    ts = [threading.Thread(target=worker, args=(n, random.Random(rng.random())), daemon=True) for n in names]
    [t.start() for t in ts]
    [t.join(seconds + 900) for t in ts]
    stop.set()
    w.join(5)
    lag.sort()
    five.nums = {"turns": turns[0], "answers": len(lag), "slowest answer s": round(lag[-1], 2) if lag else None, "95% of answers within s": round(lag[int(len(lag) * .95)], 2) if lag else None,
                 "memory MB at the start": rss[3] if len(rss) > 3 else None, "memory MB at the end": rss[-1] if rss else None}
    say(f"five chats: {five.nums}, {len(bad)} faults")
    if lag and lag[-1] > 10:
        bad.append(f"STUCK the app took {lag[-1]:.0f} s to answer")
    return bad


def memory(app: App) -> int:
    """MB of the app and all it started."""
    kb = 0
    for p in app.programs():
        try:
            kb += int(re.search(r"VmRSS:\s+(\d+)", Path(f"/proc/{p}/status").read_text())[1])
        except (OSError, TypeError):
            pass
    return kb // 1024


def two(app: App, work: Path, rng, rounds: int, say) -> list[str]:
    bad = []
    for r in range(rounds):
        d = work / f"one folder {r}"
        d.mkdir()
        fixture(d, rng)
        (d / "big.csv").unlink()
        app.project(d)
        a, b, before = app.chat(d), app.chat(d), snap(d)
        g = lambda who: [{"calls": [py(f"import time\nfor i in range(6):\n  open('shared.txt','a').write('{who}%d\\n' % i); time.sleep(.2)")]},
                         {"calls": [["edit_office_file", {"path": "plan.xlsx", "operations": [{"op": "set_cell", "sheet": "Plan", "cell": f"{'E' if who == 'ann' else 'F'}{k + 1}", "value": f"{who}{k}"} for k in range(3)]}]]},
                         {"calls": [["shell", {"command": f"echo {who} > only-{who}.txt"}]]}, {"text": f"{who} is done."}]
        app.send(a, "Do your part, please", g("ann"))
        time.sleep(rng.random() * 1.5)
        app.send(b, "Do your part, please", g("bob"))
        va, vb = app.wait(a, 120), app.wait(b, 120)
        t = (d / "shared.txt").read_text().split() if (d / "shared.txt").exists() else []
        if sorted(t) != sorted([f"{w}{i}" for w in ("ann", "bob") for i in range(6)]):
            bad.append(f"LOST lines of one of the two: {t}")
        import openpyxl
        ws = openpyxl.load_workbook(d / "plan.xlsx")["Plan"]
        have = {ws[f"{c}{k + 1}"].value for c in "EF" for k in range(3)}
        want = {f"{w}{k}" for w in ("ann", "bob") for k in range(3)}
        if have != want:
            bad.append(f"LOST both edited one workbook, and {sorted(want - have)} is gone. Said: {[e.get('text') for e in said(va)[1] + said(vb)[1] if e.get('type') == 'status'][-2:]}")
        bad += ["LOST " + x for x in broken(d)]
        # Undo in the first chat: its own file goes, the other's stays
        mid = snap(d)
        u = app.api(f"/api/agent/{a}/revert", {"turn": 1, "since": 0})
        now = snap(d)
        if "only-bob.txt" not in now:
            bad.append("LOST Undo in one chat took away the other chat's file")
        if "only-ann.txt" in now:
            bad.append(f"WRONG Undo left a file that only this chat wrote (two chats worked at once). It said: {u.get('error') or [str(e.get('text', '')) + ' ' + str(e.get('detail') or '') for e in u.get('events') or [] if e.get('type') == 'status'][-1:]}")
        s2 = (d / "shared.txt").read_text().split() if (d / "shared.txt").exists() else []
        if not all(f"bob{i}" in s2 for i in range(6)):
            bad.append(f"LOST Undo in one chat took the other's lines out of a file both wrote: left {s2}, said {[e.get('text', '') + ' ' + str(e.get('detail') or '') for e in u.get('events') or [] if e.get('type') == 'status'][-1:]}")
        ws = openpyxl.load_workbook(d / "plan.xlsx")["Plan"]
        if {ws[f"F{k + 1}"].value for k in range(3)} != {f"bob{k}" for k in range(3)} and "bob0" in have:
            bad.append("LOST Undo in one chat took the other's cells out of the workbook both edited")
        # and in the second: all as it was
        app.api(f"/api/agent/{b}/revert", {"turn": 1, "since": 0})
        end = snap(d)
        off = [p for p in sorted(set(end) | set(before)) if end.get(p) != before.get(p)]
        two.after = off
        say(f"two in one folder, round {r + 1}: {len(bad)} faults so far; after both were undone, not as before: {off}")
        del mid
        shutil.rmtree(d, ignore_errors=True)
    return bad


def run(app_dir: Path, work: Path, seed: int = 1, amount: int = 3600, only: str = "", say=print) -> dict:
    rng, bad = random.Random(seed), []
    app = App(app_dir, work)
    five.nums = {}
    try:
        if not only or "two" in only:
            bad += two(app, work, rng, 6 if amount > 600 else 2, say)
        if not only or "five" in only:
            bad += five(app, work, rng, amount, say)
        if not app.alive():
            bad.append("STUCK the app went down")
    finally:
        app.close()
    n = five.nums
    for b in dict.fromkeys(bad):
        say("FIND " + b)
    return {"said": f"{n.get('turns', 0)} turns of five chats in {amount / 60:.0f} min, slowest answer of the app {n.get('slowest answer s')} s; {len(bad)} faults", **n, "faults": bad, "pass": not bad and not only}
