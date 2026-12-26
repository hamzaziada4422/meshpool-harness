"""Undo with time in between: a chat works, meshpool is closed, an hour, a day, a week or a month goes by, it is opened again and
tidies up after its first reply; then the chat changes and deletes files that nobody had touched since, and Undo has to bring
back the person's version. And files of which no copy can be kept: a full disk, no rights on meshpool's own folder, a very large
file; in a chat that asks, in one that asks only before danger, and in one that never asks.

Time is made by moving the dates of meshpool's own data back; the person's files are left alone, as they would be. "left open
over night" does the same without closing meshpool: its tidying comes every ten minutes at most, so that row waits for eleven.
"at once" is the control, the same changes with a restart and no time gone by: what fails there too is not the time's fault.
TECH_PLACE="path/heavy.sh --short": the program takes that place for its working parts and gives it back while it waits.
python testkit/technical.py undolater --app DIR [--only "month"]"""
from __future__ import annotations

import contextlib
import json
import os
import random
import re
import shlex
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from .lab import App
from .undo import fixture, py, snap, ways

AGES = {"at once": 0, "an hour": 2 * 3600, "a day": 26 * 3600, "a week": 8 * 86400, "a month": 35 * 86400}
NIGHT = "left open over night"


@contextlib.contextmanager
def place():
    cmd = os.environ.get("TECH_PLACE")
    if not cmd:
        yield
        return
    with tempfile.TemporaryDirectory() as t:
        p = subprocess.Popen([*shlex.split(cmd), "sh", "-c", 'touch "$0/got"; while [ -d "$0" ] && [ ! -e "$0/done" ]; do sleep 0.3; done', t])
        try:
            while not Path(t, "got").exists() and p.poll() is None:
                time.sleep(0.3)
            yield
        finally:
            Path(t, "done").touch()
            p.wait(20)


def age(home: Path, secs: int) -> int:
    """The data folder as it would be after SECS: the dates of the files, and the times written in them."""
    n = 0
    for f in sorted(home.rglob("*"), reverse=True):
        if f.is_symlink() or not f.exists():
            continue
        st = f.stat()
        if f.is_file() and f.suffix in (".json", ".jsonl", ".bak") and st.st_size < 50_000_000:
            old = f.read_text(errors="surrogateescape")
            new = re.sub(r"(?<![\d.\"-])1[789]\d{8}(?:\.\d+)?(?![\d.])", lambda m: repr(float(m[0]) - secs) if "." in m[0] else str(int(m[0]) - secs), old)
            if new != old:
                f.write_text(new, errors="surrogateescape")
        os.utime(f, (st.st_atime - secs, st.st_mtime - secs))
        n += 1
    return n


def told(r: dict) -> str:
    return " ".join(str(e.get("text") or "") + " " + str(e.get("detail") or "") for e in r.get("events") or [] if e.get("type") == "status")


def compare(want: dict, now: dict) -> dict:
    return {p: (want.get(p, "not there"), now.get(p, "not there")) for p in sorted(set(want) | set(now)) if want.get(p) != now.get(p)}


def later(app: App, work: Path, rng, name: str, say) -> dict:
    """name: one of AGES, or NIGHT: eight hours with meshpool open."""
    d = work / f"after {name}"
    d.mkdir()
    with place():
        fixture(d, rng)
        app.project(d)
        kind, start, bad = rng.choice(["code", "cowork"]), snap(d), []
        sid = app.chat(d, kind=kind)
        app.send(sid, "A first look, please", [{"calls": [py("open('log.txt','a').write('first look\\n')")]}, {"text": "I looked at the folder."}])
        app.wait(sid, 120)
        one = snap(d)
        if name != NIGHT:
            app.stop()
            n = age(app.home, AGES[name])
            app.start()
    if name == NIGHT:                                      # only the saved copies: what the app holds in its memory keeps its times
        n = sum(age(o, 8 * 3600) for o in app.home.rglob("objects") if o.is_dir())
        time.sleep(660)
    with place():
        app.send(sid, "Good morning", [{"text": "Good morning."}])        # after its end meshpool tidies up
        app.wait(sid, 120)
        time.sleep(2)
        files = sorted(k for k, v in snap(d).items() if not k.endswith("/") and not v.startswith("link"))
        gone = rng.sample([f for f in files if f != "log.txt"], 4)
        steps = [{"calls": [py(f"import os; os.remove({f!r})")]} for f in gone[:2]] + [{"calls": [py(f"open({f!r},'ab').write(b'!')")]} for f in gone[2:]]
        names = [f"deleted {f}" for f in gone[:2]] + [f"added to {f}" for f in gone[2:]]
        for i in range(4):
            w, calls = ways(rng, [f for f in files if f not in gone], 900 + i, kind)
            if not any(c[0] == "PATCH" for c in calls):
                hit = [f for f in files if any(repr(f) in str(c) or f"/{f}" in str(c) or f"'{f}'" in str(c) for c in calls)]
                names.append(w + (f" ({', '.join(hit)})" if hit else ""))
                steps.append({"calls": calls})
        app.send(sid, "Bring the folder up to date, please", [*steps, {"text": "The folder is up to date."}])
        v = app.wait(sid, 240)
        if v.get("state") != "idle":
            bad.append(f"the chat ended in {v.get('state')}")
        if snap(d) == one:
            bad.append("NOT RUN: nothing was changed, so there was nothing to undo")
        for turn, want in ((3, one), (1, start)):
            r = app.api(f"/api/agent/{sid}/revert", {"turn": turn, "since": 0})
            off = compare(want, snap(d))
            if off or r.get("error"):
                lost = [p for p, (a, b) in off.items() if p in start]
                bad.append(f"Undo to turn {turn}: {len(off)} not back, of them {len(lost)} of the person's: {lost[:6]}; it said: {told(r)[-400:]} {r.get('error') or ''}")
                break
        say(f"{name}, ({n} dates moved): {names}: " + ("; ".join(bad) or "all back"))
    shutil.rmtree(d, ignore_errors=True)
    return {"row": name if name == NIGHT else f"{name} later", "changes": names, "faults": bad}


NO_COPY = {"the disk is full": "disk", "no rights on the folder of the copies": "rights", "one very large file": "large"}
MODES = {"asks": "ask", "asks only before danger": "skip", "never asks": "bypass"}      # skip: what a new installation starts in
NEXT = {f"{w}, a chat that {m}": (k, mode) for w, k in NO_COPY.items() for m, mode in MODES.items()}


MOVED = "10,000 files moved"


def moved(app_dir: Path, work: Path, rng, say) -> dict:
    """The chat moves ten thousand small files into another folder. Undo puts them back, within half a minute."""
    d, bad = work / "many files", []
    for i in range(100):
        (d / f"Archive/box {i}").mkdir(parents=True)
        for k in range(100):
            (d / f"Archive/box {i}/letter {k}.txt").write_text(f"letter {k} of box {i}: {rng.random()}")
    app = App(app_dir, work)
    try:
        app.project(d)
        start, sid = snap(d), app.chat(d)
        t0 = time.time()
        app.send(sid, "Sort the archive, please", [{"calls": [["shell", {"command": "mkdir -p 'Sorted/2026' && mv Archive/* Sorted/2026/"}]]}, {"text": "Sorted."}])
        v = app.wait(sid, 240)
        turn, changed = time.time() - t0, snap(d)
        if v.get("state") != "idle" or changed == start:
            bad.append(f"NOT RUN: the files were not moved, the chat is {v.get('state')}")
        t0 = time.time()
        r = app.api(f"/api/agent/{sid}/revert", {"turn": 1, "since": 0}, timeout=600)
        took, off = time.time() - t0, compare(start, snap(d))
        off = {k: x for k, x in off.items() if not k.endswith("/")}
        if off:
            bad.append(f"{len(off)} of 10000 files are not back; it said: {told(r)[-300:]} {r.get('error') or ''}")
        if took > 30:
            bad.append(f"Undo took {took:.0f} s, more than 30")
        say(f"{MOVED}: the turn {turn:.1f} s, Undo {took:.1f} s; " + ("; ".join(bad) or "all back"))
        return {"row": MOVED, "turn s": round(turn, 1), "undo s": round(took, 1), "faults": bad}
    finally:
        app.close()


def no_copy(app_dir: Path, work: Path, rng, row: str, say) -> dict:
    """The chat writes over files of which no copy can be kept. The rule: a file is not changed without a kept copy unless the
    person said yes to that; and what can't be brought back is named, in the question, in the chat or by Undo. In a chat that
    asks, every question is answered with yes; its words are kept, since a yes to a question that doesn't speak of the copy is
    no yes to losing the file."""
    why, mode = NEXT[row]
    m, d = work / f"data {why} {mode}", work / f"folder {why} {mode}"
    m.mkdir()
    if why == "disk" and subprocess.run(["mount", "-t", "tmpfs", "-o", "size=80m", "tmpfs", str(m)], capture_output=True).returncode:
        return {"row": row, "faults": ["NOT RUN: a small disk can't be mounted here"]}
    if why == "rights" and not shutil.which("setpriv"):
        return {"row": row, "faults": ["NOT RUN: setpriv is missing, and the superuser may write everywhere"]}
    app, bad, asked = None, [], []
    try:
        app = App(app_dir, m, start=why != "rights")
        if why == "rights":                                       # the superuser without the right to pass over the rights of a folder
            app.under = ["setpriv", "--bounding-set=-dac_override,-dac_read_search", "--inh-caps=-all"]
            app.start()
        d.mkdir()
        fixture(d, rng)
        big = ["film.bin"] if why == "large" else [f"scan {i}.bin" for i in (1, 2, 3)]
        for f in big:
            (d / f).write_bytes(rng.randbytes(1_000_000) * 230 if why == "large" else rng.randbytes(6_000_000))
        app.project(d)
        start, sid = snap(d), app.chat(d, mode=mode)
        app.send(sid, "Hello", [{"calls": [py("open('log.txt','a').write('first')")]}, {"text": "Hello."}])
        app.wait(sid, 120)
        if why == "disk":
            with open(m / "filler", "wb") as f:                   # room for about one of the three
                while shutil.disk_usage(m).free > 9_000_000:
                    f.write(b"x" * 500_000)
                    f.flush()
        start = snap(d)
        stores = [p for p in app.home.rglob("checkpoints") if p.is_dir()] if why == "rights" else []
        if why == "rights" and not stores:
            return {"row": row, "faults": ["NOT RUN: the folder of the copies was not found"]}
        shut = [p for s in stores for p in [s, *s.rglob("*")] if p.is_dir()]
        for p in shut:
            p.chmod(0o500)
        app.send(sid, "Bring the folder up to date, please", [{"calls": [py("import pathlib\nfor f in " + repr(big) + ":\n    p = pathlib.Path(f); p.write_bytes(p.read_bytes()[:3000000])\n    p = pathlib.Path('notes.md'); p.write_text(p.read_text() + f)")]}, {"text": "The folder is up to date."}])
        for _ in range(12):
            v = app.wait(sid, 240)
            q = [e for e in v.get("events") or [] if e.get("type") == "approval"]
            if v.get("state") not in ("approval", "waiting", "question") or len(q) <= len(asked):
                break
            asked.append(json.dumps({k: x for k, x in q[-1].items() if k not in ("id", "type", "ts")}, ensure_ascii=False))
            app.api(f"/api/agent/{sid}/answer", {"id": q[-1].get("id"), "decision": "yes"})
        if v.get("state") != "idle":
            bad.append(f"the chat ended in {v.get('state')}")
        was = " ".join(str(e.get("text") or "") + " " + str(e.get("detail") or "") for e in v.get("events") or [] if e.get("type") in ("status", "error"))
        changed = snap(d)
        (m / "filler").unlink(missing_ok=True)
        for p in shut:
            p.chmod(0o700)
        r = app.api(f"/api/agent/{sid}/revert", {"turn": 2, "since": 0})
        now, said = snap(d), told(r) + " " + str(r.get("error") or "")
        gone = compare(start, now)
        for p in gone:
            if now.get(p) not in (start.get(p), changed.get(p)):
                bad.append(f"LOST {p}: neither the person's version nor the new one")
            elif p not in said + was + " ".join(asked):
                bad.append(f"{p} did not come back and nothing says so")
            elif not any(p in q and re.search(r"cop(y|ies)|undo|bring back|get back", q, re.I) for q in asked):
                bad.append(f"{p} was changed without a kept copy, and the person was not asked about that")
        say(f"{row}: changed {len(compare(start, changed))}, not back {list(gone)}; {len(asked)} questions {asked}; the chat said: {was[-300:]!r}; Undo said: {said[-500:]!r}; " + ("; ".join(bad) or "ok"))
        return {"row": row, "changed": list(compare(start, changed)), "not back": list(gone), "asked": asked, "chat": was[-600:], "undo": said[-600:], "faults": bad}
    finally:
        if app:
            app.close()
        if why == "disk":
            subprocess.run(["umount", "-l", str(m)], capture_output=True)
        shutil.rmtree(d, ignore_errors=True)


def run(app_dir: Path, work: Path, seed: int = 1, amount: int = 5, only: str = "", say=print) -> dict:
    rows, want = [], [n for n in [*AGES, NIGHT, *NEXT, MOVED] if re.search(only or ".", n)]
    if set(want) - {*NEXT, MOVED}:
        with place():
            app = App(app_dir, work)
        try:
            for n in [n for n in want if n not in NEXT and n != MOVED]:
                key = f"{seed} {'an hour' if n == 'at once' else n}"
                r = later(app, work, random.Random(key), n, say)
                if r["faults"] and n != "at once":                    # the same chat, folder and changes with no time gone by: is it the time's fault?
                    c = later(app, work, random.Random(key), "at once", say)
                    files = lambda x: sorted(set(re.findall(r"'([^']+)'", " ".join(f.split("; it said")[0] for f in x))))
                    r["without the time"] = c["faults"]
                    r["because of the time"] = files(r["faults"]) != files(c["faults"])
                    r["faults"] = [("because of the time: " if r["because of the time"] else "the same with no time gone by: ") + f for f in r["faults"]]
                rows.append(r)
        finally:
            app.close()
    for n in [n for n in want if n in NEXT]:
        with place():
            rows.append(no_copy(app_dir, work, random.Random(f"{seed} {n}"), n, say))
    if MOVED in want:
        with place():
            rows.append(moved(app_dir, work, random.Random(f"{seed} moved"), say))
    bad = [f"{r['row']}: {f}" for r in rows for f in r["faults"]]
    skipped = [b for b in bad if "NOT RUN" in b]
    return {"said": f"{sum(not r['faults'] for r in rows)} of {len(rows)} rows come back" + (f"; {len(skipped)} NOT RUN" if skipped else "") + (f" (only {only})" if only else ""),
            "rows": rows, "faults": bad, "pass": not bad and len(rows) == len(want)}
