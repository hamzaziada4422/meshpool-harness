"""Old and new: a data folder that the last released version filled in a working day (chats of both kinds, files, a
stopped chat, a renamed and an archived one, projects, memory, settings) is opened by the new version, which goes on in
the old chats, undoes an old turn and starts twice. Nothing may be lost and nothing asked.

python testkit/technical.py oldnew --app DIR --only OLD_APP_DIR"""
from __future__ import annotations

import json
import random
import shutil
from pathlib import Path

from .cutoff import said
from .lab import App, Script
from .undo import fixture, snap


def shape(v: dict) -> list:
    """What a person sees of a chat: who said what, which steps ran, which files came out."""
    out = []
    for e in v.get("events") or []:
        t = e.get("type")
        if t in ("user", "assistant", "error"):
            out.append((t, str(e.get("text"))))
        elif t == "tool_end":
            out.append((t, e.get("name"), e.get("ok"), str(e.get("output"))[:400]))
        elif t in ("checkpoint", "files", "interrupted", "turn_end", "question", "approval_done"):
            out.append((t,))
    return out


def run(app_dir: Path, work: Path, seed: int = 1, amount: int = 1, only: str = "", say=print) -> dict:
    if not only:
        return {"state": "NOT RUN", "said": "give the app folder of the released version with --only"}
    rng, bad, model = random.Random(seed), [], Script()
    old = App(Path(only), work, model)
    keep: dict = {}
    dirs = []
    try:
        for k in range(3):
            d = work / f"client {k}"
            d.mkdir()
            fixture(d, rng)
            old.project(d)
            dirs.append(d)
        chats = {}
        for i, (kind, d) in enumerate((("cowork", dirs[0]), ("code", dirs[1]), ("cowork", dirs[2]), ("cowork", dirs[0]))):
            sid = old.chat(d, kind=kind, mode=("bypass", "bypass", "auto", "ask")[i])
            befores = []
            for t in range(3):
                befores.append(snap(d))
                calls = [["shell", {"command": f"echo turn {t} of chat {i} >> work-{i}.txt; ls"}]]
                if t == 1 and kind == "cowork":
                    calls = [["edit_office_file", {"path": "plan.xlsx", "operations": [{"op": "set_cell", "sheet": "Plan", "cell": f"B{i + 2}", "value": 7000 + i}]}]]
                if t == 2:
                    calls = [["shell", {"command": "false; cat not-there"}]]
                old.send(sid, f"Please do part {'abc'[t]} for client {'wxyz'[i]}", [{"text": "I look at it.", "calls": calls}, {"text": f"Part {'abc'[t]} is done.\n\n| a | b |\n|---|---|\n| 1 | إيجار |\n\n```python\nx = 1\n```"}])
                v = old.wait(sid, 90)
                if v.get("state") in ("approval", "waiting", "question"):
                    ap = [e for e in v["events"] if e.get("type") == "approval"]
                    old.api(f"/api/agent/{sid}/answer", {"id": ap[-1]["id"], "decision": "yes"}) if ap else None
                    old.wait(sid, 90)
            chats[sid] = (d, befores)
        ids = list(chats)
        old.api(f"/api/agent/{ids[2]}/rename", {"title": "The chat I renamed"})
        old.api("/api/memory", {"action": "add", "text": "Uses euros, never dollars"})
        old.api("/api/memory/add", {"text": "Uses euros, never dollars"})
        old.api("/api/settings", {"MH_KEEP_DAYS": "400"})
        keep = {s: old.view(s) for s in ids}
        pj = old.api("/api/projects")
        mem, sett = old.api("/api/memory"), old.api("/api/settings")
        folders = {str(d): snap(d) for d in dirs}
        old.kill()                                         # as an update does it: the old one is closed, not asked
        # what the old one shows after a start of its own is the measure: the new one has to show the same
        old.start()
        for s in ids:
            again = old.wait(s, 5) if s in keep else old.view(s)
            if shape(again) != shape(keep[s]):
                say(f"note: the old version itself shows chat {ids.index(s) + 1} differently after a new start")
            keep[s] = again
        old.kill()
    finally:
        if old.proc:
            old.stop()
    shutil.copytree(old.home, work / "home-as-the-old-one-left-it", symlinks=True)
    new = App(app_dir, work, model, start=False)
    try:
        for n in (1, 2):
            new.start()
            for s, v in keep.items():
                w = new.wait(s, 30)
                a, b = shape(v), shape(w)
                if a != b:
                    i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
                    bad.append(f"{'LOST' if len(b) < len(a) else 'WRONG'} start {n}: chat {ids.index(s) + 1} reads differently from entry {i}: {str(a[i:i + 1])[:160]} is {str(b[i:i + 1])[:160]}")
                for key in ("title", "workdir", "mode", "kind", "harness"):
                    if key in v and v.get(key) != w.get(key):
                        bad.append(f"WRONG start {n}: {key} of chat {ids.index(s) + 1} was {v.get(key)!r}, is {w.get(key)!r}")
                if w.get("state") not in ("idle", "error") and w.get("state") != v.get("state"):
                    bad.append(f"STUCK start {n}: an old chat stands at {w.get('state')}")
            if {str(d): snap(d) for d in dirs} != folders:
                bad.append("WRONG the person's files changed when the new version started")
            p2 = {str(p.get("path")) for p in (new.api("/api/projects").get("projects") or [])}
            lost = {str(p.get("path")) for p in pj.get("projects") or []} - p2
            if lost:
                bad.append(f"LOST projects {lost}")
            m2, s2 = json.dumps(new.api("/api/memory"), ensure_ascii=False), new.api("/api/settings")
            if "never dollars" in json.dumps(mem, ensure_ascii=False) and "never dollars" not in m2:
                bad.append("LOST a memory")
            flat = lambda x: {k: v for k, v in x.items() if isinstance(v, (str, int, bool)) and k not in ("version", "port", "token")} if isinstance(x, dict) else {}
            diff = {k: (v, flat(s2).get(k)) for k, v in flat(sett).items() if flat(s2).get(k) != v}
            if diff:
                say(f"note: settings that read differently in the new version: {str(diff)[:400]}")
            if n == 1:
                new.stop()
        s, (d, befores) = ids[1], chats[ids[1]]
        new.send(s, "Go on where we were, please", [{"calls": [["shell", {"command": "echo new >> new.txt"}]]}, {"text": "The new version went on."}])
        if "The new version went on." not in said(new.wait(s, 90))[0]:
            bad.append("STUCK an old chat does not go on")
        u = new.api(f"/api/agent/{s}/revert", {"turn": 1, "since": 0})
        now = snap(d)
        off = [p for p in sorted(set(now) | set(befores[0])) if now.get(p) != befores[0].get(p)]
        if off:
            bad.append(f"LOST Undo of a turn made by the old version did not bring back {off} {u.get('error') or ''}")
    finally:
        new.close()
        model.close()
    for b in bad:
        say("FIND " + b)
    counted = sum(len(shape(v)) for v in keep.values())
    mem_ok = "never dollars" in json.dumps(mem, ensure_ascii=False)
    return {"said": f"4 chats ({counted} entries), 3 projects, {'1 memory' if mem_ok else 'memory NOT RUN'}: {len(bad)} faults. The update itself (download and install) is NOT RUN here", "faults": bad, "pass": False if bad or not mem_ok else True}
