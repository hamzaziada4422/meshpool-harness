"""Undo with time in between: a chat works, meshpool is closed, an hour, a day, a week or a month goes by, it is opened again and
tidies up after its first reply; then the chat changes and deletes files that nobody had touched since, and Undo has to bring
back the person's version. And a disk that is full while the copy for Undo is being kept.

Time is made by moving the dates of meshpool's own data back; the person's files are left alone, as they would be. "left open
over night" does the same without closing meshpool: its tidying comes every ten minutes at most, so that row waits for eleven.
TECH_PLACE="path/heavy.sh --short": the program takes that place for its working parts and gives it back while it waits.
python testkit/technical.py undolater --app DIR [--only "month"]"""
from __future__ import annotations

import contextlib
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

AGES = {"an hour": 2 * 3600, "a day": 26 * 3600, "a week": 8 * 86400, "a month": 35 * 86400}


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
                names.append(w)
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


def full(app_dir: Path, work: Path, rng, say) -> dict:
    """meshpool's data on a small disk that has no room for one of the copies; the person's folder has room."""
    m, row = work / "small disk", "the disk is full while a copy is kept"
    m.mkdir()
    if subprocess.run(["mount", "-t", "tmpfs", "-o", "size=80m", "tmpfs", str(m)], capture_output=True).returncode:
        return {"row": row, "faults": ["NOT RUN: a small disk can't be mounted here"]}
    app, bad = None, []
    try:
        app = App(app_dir, m)
        d = work / "folder"
        d.mkdir()
        fixture(d, rng)
        for i in range(3):
            (d / f"scan {i + 1}.bin").write_bytes(rng.randbytes(6_000_000))
        app.project(d)
        start, sid = snap(d), app.chat(d)
        with open(m / "filler", "wb") as f:                       # room for about one of the three
            while shutil.disk_usage(m).free > 9_000_000:
                f.write(b"x" * 500_000)
                f.flush()
        app.send(sid, "Bring the folder up to date, please", [{"calls": [py("import pathlib\nfor i in (1, 2, 3):\n    p = pathlib.Path(f'scan {i}.bin'); p.write_bytes(p.read_bytes()[:3000000])\npathlib.Path('notes.md').write_text('new')")]}, {"text": "The folder is up to date."}])
        v = app.wait(sid, 240)
        was = [str(e.get("text") or "") + " " + str(e.get("detail") or "") for e in v.get("events") or [] if e.get("type") in ("status", "error")]
        changed = snap(d)
        (m / "filler").unlink()
        r = app.api(f"/api/agent/{sid}/revert", {"turn": 1, "since": 0})
        now, words = snap(d), told(r) + " " + " ".join(was)
        for p in compare(start, now):
            if now.get(p) not in (start.get(p), changed.get(p)):
                bad.append(f"LOST {p}: neither the person's version nor the new one")
            elif p not in words:
                bad.append(f"{p} did not come back and nothing says so")
        say(f"{row}: chat {v.get('state')}; not back: {list(compare(start, now))}; it said: {told(r)[-500:]}; " + ("; ".join(bad) or "all back, or named"))
        return {"row": row, "not back": list(compare(start, now)), "said": told(r)[-600:], "faults": bad}
    finally:
        if app:
            app.close()
        subprocess.run(["umount", "-l", str(m)], capture_output=True)


def run(app_dir: Path, work: Path, seed: int = 1, amount: int = 5, only: str = "", say=print) -> dict:
    rows, want = [], [n for n in [*AGES, NIGHT, "full"] if re.search(only or ".", n)]
    if set(want) - {"full"}:
        with place():
            app = App(app_dir, work)
        try:
            for n in [n for n in want if n != "full"]:
                rows.append(later(app, work, random.Random(f"{seed} {n}"), n, say))
        finally:
            app.close()
    if "full" in want:
        rows.append(full(app_dir, work, random.Random(f"{seed} full"), say))
    bad = [f"{r['row']}: {f}" for r in rows for f in r["faults"]]
    skipped = [b for b in bad if "NOT RUN" in b]
    return {"said": f"{sum(not r['faults'] for r in rows)} of {len(rows)} rows come back" + (f"; {len(skipped)} NOT RUN" if skipped else "") + (f" (only {only})" if only else ""),
            "rows": rows, "faults": bad, "pass": not bad and len(rows) == len(want)}
