"""Cut off: the app is killed at random moments of a job, and the network, the model service, the disk and the computer's
sleep let it down. Afterwards no file is broken, no message is lost, nothing was done twice, the chat says where it
stands or goes on, and Undo still brings the folder back.

python testkit/technical.py cutoff --app DIR [--seed N] [--only "kill|gateway|network|sleep|disk"]"""
from __future__ import annotations

import json
import os
import random
import re
import shutil
import signal
import subprocess
import time
import zipfile
from pathlib import Path

from .lab import App, new_tag
from .undo import fixture, py, snap

LINES = 5


def job(n: str) -> list[dict]:
    """A job of eleven steps: words, commands, a patch and office edits, about eight seconds long."""
    st = [{"text": f"I start with the notes of {n}, then the sheet, then the memo.", "wps": 40, "calls": [["shell", {"command": f"echo '{n} line 0' >> log.txt; sleep 0.3"}]]}]
    for i in range(1, LINES):
        st.append({"text": f"Now step {i} of the work." if i % 2 else "", "wps": 60, "calls": [["shell", {"command": f"echo '{n} line {i}' >> log.txt; sleep 0.{i}"}]]})
    st += [{"calls": [["edit_office_file", {"path": "plan.xlsx", "operations": [{"op": "set_cell", "sheet": "Plan", "cell": "B5", "value": 4242}]}]]},
           {"calls": [["edit_office_file", {"path": "Reports 2026/memo.docx", "operations": [{"op": "append_paragraph", "text": f"Added for {n}."}]}]]},
           {"calls": [py("import os\nwith open('big.csv','w') as f:\n  [f.write(f'{i},{i*7}\\n') for i in range(200000)]\nprint(1)")]},
           {"calls": [["make_document", {"markdown": f"# Report {n}\n\nRent rose.\n\n| a | b |\n|---|---|\n| 1 | 2 |", "filename": "report.docx"}]]},
           {"text": f"The work for {n} is done: " + "the notes, the sheet and the memo are changed. " * 6, "wps": 60}]
    return st


def broken(d: Path) -> list[str]:
    """Files that do not open, and what a half-finished write leaves lying about."""
    out = []
    for p in d.rglob("*"):
        if p.is_file() and p.suffix in (".xlsx", ".docx", ".pptx"):
            try:
                with zipfile.ZipFile(p) as z:
                    if z.testzip():
                        raise ValueError("a damaged part")
                if p.suffix == ".xlsx":
                    import openpyxl
                    openpyxl.load_workbook(p).close()
                elif p.suffix == ".docx":
                    import docx
                    docx.Document(str(p))
                else:
                    import pptx
                    pptx.Presentation(str(p))
            except Exception as e:  # noqa: BLE001
                out.append(f"{p.name} does not open: {type(e).__name__} {e}"[:160])
        if p.is_file() and re.search(r"\.part|\.tmp|~$", p.name):
            out.append(f"{p.relative_to(d)} is left over")
    return out


def said(v: dict) -> tuple[str, list]:
    ev = v.get("events") or []
    return " ".join(e.get("text", "") for e in ev if e.get("type") in ("assistant", "assistant_delta")), ev


def judge(app: App, sid: str, d: Path, tag: str, name: str, before: dict, ended: bool = False) -> list[str]:
    """What is wrong with this chat and its folder after the app came back."""
    bad = []
    v = app.wait(sid, 90)
    text, ev = said(v)
    mine = [e for e in ev if e.get("type") == "user" and tag in str(e.get("text"))]
    if len(mine) != 1:
        bad.append(f"LOST the person's message is in the chat {len(mine)} times")
    if v.get("stuck") or v.get("state") not in ("idle", "error"):
        bad.append(f"STUCK the chat is '{v.get('state')}' 90 s after the restart")
    bad += ["LOST " + b if "open" in b else b for b in broken(d)]
    log = (d / "log.txt").read_text().splitlines() if (d / "log.txt").exists() else []
    twice = sorted({x for x in log if log.count(x) > 1})
    if twice:
        bad.append(f"WRONG a step was done twice: {twice}")
    if any(x and not re.fullmatch(re.escape(name) + r" line \d", x) for x in log):
        bad.append(f"WRONG a line that no step wrote: {log}")
    done = f"The work for {name} is done" in text
    after = ev[ev.index(mine[0]) + 1:] if mine else ev
    told = [e for e in after if e.get("type") in ("interrupted", "error") or e.get("type") == "status" and re.search(r"stop|clos|interrupt|continu|quit|carr", str(e.get("text")), re.I)]
    if not done and not told and not ended:
        bad.append("UGLY the chat does not say that it was cut off: its last events are " + str([(e.get("type"), str(e.get("text") or e.get("name") or "")[:50]) for e in ev[-3:]]))
    # it still works: a second message is answered
    r = app.send(sid, "Is it all there? Add one line, please", [{"calls": [["shell", {"command": "echo after >> after.txt"}]]}, {"text": "One line is added."}])
    w = app.wait(sid, 90)
    if "One line is added." not in said(w)[0] or not (d / "after.txt").exists():
        bad.append(f"STUCK the next message was not answered: {w.get('state')} {r.get('error') or ''}")
    elif (d / "after.txt").read_text() != "after\n":
        bad.append("WRONG the next step was done twice")
    # and Undo takes the whole job back
    if any(e.get("type") == "checkpoint" for e in said(w)[1]):
        u = app.api(f"/api/agent/{sid}/revert", {"turn": 1, "since": 0})
        now = snap(d)
        off = [p for p in sorted(set(now) | set(before)) if now.get(p) != before.get(p)]
        if off:
            told = [str(e.get("text", "")) + " " + str(e.get("detail") or "") for e in u.get("events") or [] if e.get("type") == "status"][-1:]
            bad.append(f"LOST Undo did not bring back {off[:6]} (now {[(d / p).stat().st_size if (d / p).is_file() else None for p in off[:6]]} bytes). It said: {u.get('error') or told}")
    return bad


def kill(app: App, work: Path, rng, amount: int, say) -> dict:
    """Four chats at once, killed at one random moment: four moments of four jobs."""
    faults, done, n = [], 0, 0
    span = None
    while done < amount:
        n += 1
        chats = []
        for k in range(1 if span is None else min(4, amount - done)):
            d = work / f"kill {n}-{k}"
            d.mkdir()
            fixture(d, rng)
            app.project(d)
            chats.append([app.chat(d), d, new_tag(), "abcdefghijklmnop"[n % 16] + "wxyz"[k] + "file", snap(d)])
        t0 = time.time()
        for c in chats:
            app.send(c[0], "Bring the folder up to date, please", job(c[3]), c[2])
            time.sleep(0 if span is None else rng.random())
        if span is None:                                   # once to its end: the job itself works and how long it takes
            v = app.wait(chats[0][0], 200)
            span = time.time() - t0
            bad = judge(app, chats[0][0], chats[0][1], chats[0][2], chats[0][3], chats[0][4])
            if bad or "is done" not in said(v)[0]:
                raise RuntimeError(f"the job does not run to its end even without a kill: {bad} {v.get('state')}")
            say(f"the whole job takes {span:.0f} s")
            continue
        at = rng.random() * (span * 1.6 + 1)
        time.sleep(max(0, t0 + at - time.time()))
        app.kill()
        up = app.start()
        for sid, d, tag, name, before in chats:
            done += 1
            for b in judge(app, sid, d, tag, name, before):
                faults.append({"round": n, "killed after": round(at, 2), "what": b})
                say(f"kill {n} after {at:.2f} s: {b}")
            shutil.rmtree(d, ignore_errors=True)
        say(f"{done} jobs cut off, {len(faults)} faults, back after {up:.0f} s")
    return {"jobs": done, "faults": faults}


def one(app, work, rng, name, steps, before=None, during=None, limit=240, want=True, say=print) -> list[str]:
    d = work / f"fault {re.sub('[^a-z0-9]+', ' ', name)}"
    d.mkdir()
    fixture(d, rng)
    app.project(d)
    sid, tag, was = app.chat(d), new_tag(), snap(d)
    if before:
        before(d)
    t0 = time.time()
    r = app.send(sid, "Bring the folder up to date, please", steps, tag)
    if during:
        during(d, sid)
    v = app.wait(sid, limit)
    text, ev = said(v)
    bad = []
    if r.get("error"):
        bad.append(f"the message was not taken: {r['error']}")
    if v.get("stuck") or v.get("state") not in ("idle", "error"):
        bad.append(f"STUCK '{v.get('state')}' after {limit} s")
    notes = [str(e.get("text") or e.get("message") or "")[:140] for e in ev if e.get("type") in ("status", "error", "interrupted")]
    if want and "all three lines are written" not in text and not notes:
        bad.append("UGLY it neither finished nor said why")
    log = (d / "log.txt").read_text().splitlines() if (d / "log.txt").exists() else []
    if len(set(log)) != len(log):
        bad.append(f"WRONG a step was done twice: {log}")
    if "all three lines are written" in text and log != ["line 0", "line 1", "line 2"]:
        bad.append(f"WRONG it says all is done and the file holds {log}")
    if len([e for e in ev if e.get("type") == "user"]) != 1:
        bad.append("LOST the person's message is not there once")
    bad += broken(d)
    secrets = [x for x in notes + [text] if re.search(r"Traceback|Errno|HTTPError|urlopen|<html|sk-lab", x)]
    if secrets:
        bad.append(f"UGLY words of the program shown to the person: {secrets[0][:140]}")
    say(f"{name}: {round(time.time() - t0)} s, {'finished' if 'all three' in text else 'not finished'}, said {notes[-2:]}{' FAULT ' + '; '.join(bad) if bad else ''}")
    one.log.append({"what": name, "seconds": round(time.time() - t0), "finished": "all three" in text, "said": notes[-3:], "faults": bad})
    return bad


one.log = []


def three(fault: dict | None = None, at: int = 1) -> list[dict]:
    st = [{"text": "I write the lines.", "calls": [["shell", {"command": f"echo 'line {i}' >> log.txt"}]]} for i in range(3)] + [{"text": "Done, all three lines are written."}]
    if fault:
        st.insert(at, fault)
    return st


def run(app_dir: Path, work: Path, seed: int = 1, amount: int = 100, only: str = "", say=print) -> dict:
    rng, rx, out, faults = random.Random(seed), re.compile(only or "."), {}, []
    one.log = []
    app = App(app_dir, work)
    try:
        if rx.search("kill"):
            r = kill(app, work, rng, amount, say)
            out["kill"] = r
            faults += r["faults"]
        if rx.search("gateway"):
            for f in ("drop", "half", "empty", "nonsense", "html", "slow:12", "429", "500", "503"):
                for at in (0, 2):
                    faults += [{"what": f"gateway {f}, call {at + 1}: {b}"} for b in one(app, work, rng, f"gateway {f} at call {at + 1}", three({"fault": f}, at), say=say)]
        if rx.search("network"):
            for f, secs in (("drop", 25), ("503", 25), ("drop", 400)):
                def gone(d, sid, f=f, secs=secs):
                    time.sleep(0.8)
                    app.model.down = f
                    t = time.time()
                    while time.time() - t < secs and app.view(sid).get("state") not in ("idle", "error"):
                        time.sleep(1)
                    app.model.down = ""
                faults += [{"what": f"no model service for {secs} s: {b}"} for b in one(app, work, rng, f"no model service ({f}) for {secs} s", three({"delay": 1.5, "calls": [["shell", {"command": "true"}]]}, 1), during=gone, limit=500, say=say)]
        if rx.search("sleep"):
            def nap(d, sid):
                time.sleep(1.2)
                os.killpg(app.proc.pid, signal.SIGSTOP)
                time.sleep(45)
                os.killpg(app.proc.pid, signal.SIGCONT)
            faults += [{"what": f"the computer slept for 45 s: {b}"} for b in one(app, work, rng, "the computer sleeps for 45 s", three({"text": "words " * 60, "wps": 20, "calls": [["shell", {"command": "sleep 2"}]]}, 1), during=nap, say=say)]
        if rx.search("disk"):
            out["disk"] = disk(app_dir, work, rng, say)
            faults += [{"what": "disk full: " + b} for b in out["disk"].get("faults", [])]
    finally:
        app.close()
    lost = [f for f in faults if "LOST" in f["what"]]
    n = out.get("kill", {}).get("jobs", 0)
    bits = ([f"{n} jobs killed"] if n else []) + ([f"{len(one.log)} other failures"] if one.log else []) + [f"{len(faults)} faults, {len(lost)} of them lost work"]
    full = not only
    notrun = [k for k, v in out.items() if v.get("state") == "NOT RUN"]
    return {"said": ", ".join(bits) + (f"; NOT RUN: {', '.join(notrun)}" if notrun else "") + ("" if full else f" (only {only})"), "faults": faults, "log": one.log, **out, "pass": not faults and full and not notrun}


def disk(app_dir, work, rng, say) -> dict:
    """The project and the data folder on a disk of 60 MB that is filled up while the chat works."""
    m = work / "small disk"
    m.mkdir()
    if subprocess.run(["mount", "-t", "tmpfs", "-o", "size=90m", "tmpfs", str(m)], capture_output=True).returncode:
        return {"state": "NOT RUN", "why": "a small disk can't be mounted here"}
    app, bad = None, []
    try:
        app = App(app_dir, m)
        d = m / "folder"
        d.mkdir()
        fixture(d, rng)
        app.project(d)
        sid, tag, was = app.chat(d), new_tag(), snap(d)
        app.send(sid, "Say hello", [{"text": "Hello, the first reply."}])
        app.wait(sid, 60)

        def fill():
            with open(m / "full", "ab") as f:
                try:
                    while True:
                        f.write(b"x" * 65536)
                        f.flush()
                except OSError:
                    pass
        st = three()
        st[1]["wait"] = "full"
        st.insert(2, {"calls": [["edit_office_file", {"path": "plan.xlsx", "operations": [{"op": "set_cell", "sheet": "Plan", "cell": "B5", "value": 4242}]}]]})
        app.send(sid, "Bring the folder up to date, please", st, tag)
        time.sleep(2)
        fill()
        app.model.go("full")
        v = app.wait(sid, 120)
        text, ev = said(v)
        notes = [str(e.get("text") or "")[:160] for e in ev if e.get("type") in ("status", "error")]
        say(f"disk full: state {v.get('state')}, said {notes[-3:]}, {v.get('error') or ''}")
        bad += ["LOST " + b if "open" in b else b for b in broken(d)]
        live = app.alive()
        if not live:
            bad.append("STUCK the app itself went down")
        (m / "full").unlink()
        app.kill()
        app.start()
        v = app.wait(sid, 60)
        text, ev = said(v)
        if "Hello, the first reply." not in text:
            bad.append("LOST what was in the chat before the disk was full")
        if not any(tag in str(e.get("text")) for e in ev if e.get("type") == "user"):
            bad.append("LOST the person's message")
        app.send(sid, "And now?", [{"text": "Room again, it goes on."}])
        if "Room again" not in said(app.wait(sid, 60))[0]:
            bad.append("STUCK no answer after there is room again")
        return {"said": notes[-3:], "faults": bad}
    finally:
        if app:
            app.close()
        subprocess.run(["umount", "-l", str(m)], capture_output=True)
