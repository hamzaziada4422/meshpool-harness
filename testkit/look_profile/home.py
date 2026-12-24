"""Fills a MESHPOOL_HOME with Sara's three weeks: her 40 chats (chats.py), four projects bound to their folders, two
connected apps, two scheduled tasks with their past runs, memory and the cost of each call. Everything goes through the
app's own code where it has a function for it, so the format follows the app.

The story ends on 23 December 2026. On a later day the chats and files move forward by whole days, so "today" stays today.
A job that runs cannot be saved: look_shots.js starts it live against model.py."""
import datetime as dt
import json
import os
import random
import re
import shutil
import sys
import time
import uuid
from pathlib import Path

from .chats import CHATS, MEMORY, NOTICED, PROJECTS_TEXT, TASKS
from .facts import PROJECTS
from .kit import office_pdf

MODEL, GROUP = "deepseek-v4.1-flash", {"docx": "document", "xlsx": "spreadsheet", "pptx": "deck", "pdf": "pdf"}
LAST = dt.datetime(2026, 12, 23, 9, 45, tzinfo=dt.UTC).timestamp()
SHIFT = max(0, int((time.time() - LAST) // 86400)) * 86400


def when(at):
    """"12-21 16:50" as seconds, moved so that the last day of the story is today."""
    return dt.datetime.strptime("2026-" + at, "%Y-%m-%d %H:%M").replace(tzinfo=dt.UTC).timestamp() + SHIFT


def _steps(text, folder, code):
    """The steps of a turn as (tool name, arguments, output, ok, file it made)."""
    for ln in filter(None, (x.strip() for x in text.splitlines())):
        verb, _, what = ln.partition(" ")
        ext = what.rsplit(".", 1)[-1]
        if verb == "read":
            yield (("exec_command", {"cmd": f"cat '{what}'"}) if code else ("mcp__meshpool-office__read_document", {"path": what})) + (f"Read {what}", True, "")
        elif verb == "make" and ext in GROUP and not code:
            yield f"mcp__meshpool-office__make_{GROUP[ext]}", {"filename": what, "request": what}, f"Saved {folder}/{what}", True, what
        elif verb == "make" and ext in ("png", "zip", "ics"):
            yield "exec_command" if code else "shell", {"cmd": f"python3 make.py '{what}'"} if code else {"command": ["bash", "-lc", f"python3 make.py '{what}'"]}, f"[exit 0]\nSaved {what}", True, what
        elif verb == "make":
            yield "apply_patch", {"input": f"*** Begin Patch\n*** Add File: {what}\n+...\n*** End Patch"}, f"Success. Updated the following files:\nA {what}", True, what
        elif verb == "web":
            yield "mcp__meshpool-web__web_search", {"query": what}, "8 results", True, ""
        elif verb in ("mail", "drive"):
            yield {"mail": "mcp__microsoft-365__search-mail", "drive": "mcp__google-drive__search_files"}[verb], {"query": what}, "3 found", True, ""
        elif verb in ("run", "fail"):
            cmd, _, out = what.partition(" => ")
            out = out.replace("\\n", "\n")
            made = re.search(r"Saved (.+\.\w+)", out)
            yield ("exec_command" if code else "shell"), ({"cmd": cmd} if code else {"command": ["bash", "-lc", cmd]}), f"[exit {int(verb == 'fail')}]\n{out}", verb == "run", made[1] if made else ""
        else:
            raise ValueError(ln)


def _save_chat(c, n, folder, pid, tasks, app):
    """One chat as the app leaves it on disk: the messages, what the thread shows, what each reply changed, its cost."""
    code, end = c.kind == "code", when(c.at)
    turns, t = [], end
    for turn in reversed(c.turns):                       # the last reply came at c.at; the ones before it a few minutes earlier
        turns.append((turn, t - turn.secs, t))
        t -= turn.secs + 240 + 60 * (n % 5)
    turns.reverse()
    start = turns[0][1] - 2
    sid = dt.datetime.fromtimestamp(start, dt.UTC).strftime("%Y%m%d-%H%M%S-") + f"{n * 7919 % 65536:04x}"
    if not folder:
        folder = app.PS.new_scratch("")
        scratch = True
    else:
        scratch = False
    msgs, evs, marks, calls, used = [], [], [], [], {"in": 0, "cached": 0, "out": 0, "calls": 0, "cost": 0.0, "unpriced_calls": 0}
    for i, (turn, a, b) in enumerate(turns):
        steps = list(_steps(turn.steps, folder, code))
        clock = [a + (b - a) * k / (len(steps) + 2) for k in range(len(steps) + 3)]
        marks.append({"n": i + 1, "title": turn.ask[:80], "time": a, "message_index": len(msgs) + 1, "event_index": len(evs), "pre": {}, "post": {},
                      "changed": [{"path": s[4], "status": "added"} for s in steps if s[4]], "done": True, "mode": "journal"})
        msgs.append({"role": "user", "content": turn.ask})
        evs.append({"type": "user", "text": turn.ask, "images": [], "plan": False, "mi": len(msgs), "t": a})
        for k, (name, args, out, ok, _) in enumerate(steps):
            cid = f"call_{n}_{i}_{k}"
            msgs += [{"role": "assistant", "content": "", "tool_calls": [{"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}]},
                     {"role": "tool", "tool_call_id": cid, "content": out}]
            evs += [{"type": "tool_start", "id": cid, "name": name, "summary": app.summary(name, args), "mcp": name.startswith("mcp__"), "timeout_s": None, "diff": "", "t": clock[k]},
                    {"type": "tool_end", "id": cid, "name": name, "ok": ok, "denied": False, "output": out, "t": clock[k + 1]}]
        if turn.reply:
            msgs.append({"role": "assistant", "content": turn.reply})
            evs.append({"type": "assistant", "text": turn.reply, "streamed": True, "has_tools": False, "t": b})
        n_calls = len(steps) + 1
        tin, tout = round(turn.cost * 5.2e6), round(turn.cost * 2.4e5) + 60
        one = {"in": tin, "cached": tin * 3 // 5, "out": tout, "calls": n_calls, "cost": turn.cost, "unpriced_calls": 0}
        for k, v in one.items():
            used[k] = round(used[k] + v, 6)
        if turn.error:
            evs.append({"type": "error", "text": turn.error, "again": True, "t": b})
        evs.append({"type": "turn_end", "turn": one, "session": dict(used), "t": b})
        if turn.check:
            evs.append({"type": "checks_line", "text": "Checked · all good", "summary": "Checked the numbers, the text and that the file opens cleanly.", "items": [], "details": [], "t": b})
        row = {"ts": b, "chat": sid, "turn": i + 1, "spec": "code" if code else "docs", "lane": "task", "language": "", "chat_spec": "code" if code else "docs",
               "harness": "meshpool-code" if code else "meshpool-work", "model": MODEL, "secs": turn.secs, "tokens_in": tin, "tokens_cached": one["cached"], "tokens_out": tout,
               "calls": n_calls, "cost_usd": turn.cost, "unpriced_calls": 0, "nested_calls": 0, "reason": "", "error": bool(turn.error), "stopped": False, "review": None, "cost": turn.cost}
        app.outcome(row)
        evs.append({"type": "task_receipt", **{k: row[k] for k in ("chat", "secs", "tokens_in", "tokens_cached", "tokens_out", "calls", "cost", "unpriced_calls", "harness", "model", "reason", "spec", "error", "stopped")},
                    "turn": i, "ts": b, "cost_label": "", "harness_name": row["harness"].replace("-", " "), "review": None, "text": f"{turn.secs} s · ${turn.cost:.2g}", "t": b})
        evs.append({"type": "checkpoint", "turns": [{k: marks[-1][k] for k in ("n", "title", "time", "changed", "done", "message_index", "event_index")} | {"pruned": False}], "t": b})
        if i == len(turns) - 1:
            evs += [{"type": "insight", "t": b, "card": {"id": f"ins_{sid}_{k}", "type": "followup", "title": label, "body": label, "evidence": [], "action": {"kind": "send", "label": label, "payload": {"text": label}},
                     "score": .5, "confidence": .9, "where": "chat", "chat_id": sid}} for k, label in enumerate(turn.chips)]
        calls += [(a + (b - a) * (k + 1) / n_calls, tin // n_calls, tout // n_calls, turn.cost / n_calls, sid) for k in range(n_calls)]
    d = app.sessions / sid
    data = {"id": sid, "workdir": str(folder), "title": c.title, "created": start, "updated": end, "model": MODEL, "model_choice": None, "plan": False, "seen": {},
            "harness": "meshpool-code" if code else "meshpool-work", "kind": c.kind, "usage": used, "unfinished": False, "messages": msgs}
    app.SS.write_snapshot(d, data)
    app.SS.TranscriptLog(d).rewrite(evs, False)
    task = c.meta.get("task", "")
    (d / "meta.json").write_text(json.dumps({"kind": c.kind, "mode": "auto", "project_id": pid, "scratch": scratch, "style": "normal", "title": c.title, "renamed": True, "turn_seq": len(turns),
                                             "plan": False, "unread": bool(c.meta.get("unread")), "pinned": bool(c.meta.get("pinned")), **({"code_mode": True} if code else {}),
                                             **({"scheduled": tasks[task]["id"]} if task else {})}, ensure_ascii=False), encoding="utf-8")
    ck = d / "checkpoints"
    ck.mkdir()
    (ck / "turns.json").write_text(json.dumps({"seq": len(turns), "turns": marks}, ensure_ascii=False), encoding="utf-8")
    return sid, calls


def _app(home):
    """The app's own modules, working on this home."""
    os.environ["MESHPOOL_HOME"] = str(home)
    os.environ.pop("MESHPOOL_CONFIG", None)
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "app"))
    from types import SimpleNamespace

    from meshpool_harness import assistant, mcp_apps, memstore, project_store, session_store
    from meshpool_harness.agent import core
    from meshpool_harness.hrouter import outcomes
    from meshpool_harness.ui import account_api, previews, workbench
    return SimpleNamespace(A=assistant, MCP=mcp_apps, MS=memstore, PS=project_store, SS=session_store, W=workbench, PV=previews, ACC=account_api,
                           sessions=core.SESSIONS, summary=core._summary, outcome=outcomes._append)


def _page_pictures(docs, home, app):
    """The page pictures the app would have made when it checked each file, so no card waits for LibreOffice."""
    todo = {}
    for p in sorted(docs.rglob("*")):
        if p.suffix in (".docx", ".pptx", ".xlsx"):
            out = home / "previews" / app.PV._key(p)
            if not (out / "meta.json").exists():
                todo.setdefault(p.suffix, []).append((p, out))
    for ext, some in todo.items():
        tmp = home / "previews" / ("_" + ext[1:])
        for (_, out), pdf in zip(some, office_pdf([p for p, _ in some], tmp)):
            out.mkdir(parents=True, exist_ok=True)
            shutil.move(pdf, out / "doc.pdf")
            (out / "meta.json").write_text(json.dumps({"total": app.PV._pdf_pages(out / "doc.pdf")}))
        shutil.rmtree(tmp, ignore_errors=True)


def fill(home, docs, port=8911, lang="en"):
    """home: the MESHPOOL_HOME (its old chats go), docs: the folder with the four project folders."""
    home, docs = Path(home).resolve(), Path(docs).resolve()
    for name in ("runs", "projects", "chats", "memory", "routing", "usage", "schedules.json", "projects.json"):
        p = home / name
        shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)
    home.mkdir(parents=True, exist_ok=True)
    (home / "meshpool.config").write_text(f"MESHPOOL_BASE_URL=http://127.0.0.1:{port}/v1\nMESHPOOL_API_KEY=test-key-1234\nMH_ONBOARDED=1\nMH_UI_LANG={lang}\n")
    app, rnd = _app(home), random.Random(23)
    app.sessions.mkdir(parents=True, exist_ok=True)
    app.ACC.save_profile(name="Sara Haddad", address="Sara")

    pids = {}
    for k, look in enumerate(reversed(PROJECTS)):
        text, rules = PROJECTS_TEXT[look]
        folder = str(docs / PROJECTS[look])
        pids[look] = app.PS.create(PROJECTS[look], text, rules, link={"type": "folder", "path": folder})["id"]
        app.PS.update(pids[look], pinned=True)
        app.W.add_project(folder, PROJECTS[look])
    tasks = {}
    for key, (name, prompt, day, at, look) in TASKS.items():
        tasks[key] = app.A.add_task(name, prompt, "weekly", at, day, folder=str(docs / PROJECTS[look]) if look else "")

    calls, runs = [], {}
    for n, c in enumerate(CHATS):
        sid, some = _save_chat(c, n + 1, str(docs / PROJECTS[c.look]) if c.look else "", pids.get(c.look, ""), tasks, app)
        calls += some
        if c.meta.get("task"):
            runs.setdefault(c.meta["task"], (sid, when(c.at)))          # newest first in CHATS
    for look, pid in pids.items():                                      # a project was last used with its newest chat
        d = app.PS._dir(pid)
        m = app.PS._meta(d)
        m.update(created=when("12-02 09:00"), updated=max(when(c.at) for c in CHATS if c.look == look))
        app.PS._save_meta(d, m)
    rows = app.A.tasks()
    for r in rows:
        sid, at = runs[next(k for k, t in tasks.items() if t["id"] == r["id"])]
        r.update(last_thread=sid, last_run=at, created=when("12-04 11:00"))
    app.A._save_tasks(rows)

    facts, now = [], when("12-23 09:00")
    for text, kind, cat, look, days, pin in MEMORY:
        facts.append(app.MS._new(text, kind, cat, f"project:{pids[look]}" if look else "everywhere", "active", {"type": "chat" if kind == "learned" else "you"},
                                 created=now - days * 86400, pinned=pin, by="you" if kind == "stated" else "meshpool"))
    facts += [app.MS._new(t, "noticed", cat, "everywhere", "pending", {"type": "pattern"}, created=now - 3600, by="meshpool") for t, cat in NOTICED]
    app.MS.ensure()
    app.MS._save(facts)

    t0 = when("12-03 10:00")
    app.MCP._write(app.MCP._state_file(), {"device": {"microsoft-365": t0}, "enabled": {"microsoft-365": True, "google-drive": True}})
    app.MCP._write(app.MCP._auth_file(), {"google-drive": {"access_token": "test", "refresh_token": "", "expires_at": time.time() + 1e9, "connected": t0, "client": {}}})

    for day in range(2, 19):                                            # the days before the saved chats also cost something
        if dt.date(2026, 12, day).weekday() < 5:
            for _ in range(rnd.randint(6, 22)):
                calls.append((when(f"12-{day:02d} {rnd.randint(8, 18):02d}:{rnd.randint(0, 59):02d}"), rnd.randint(9000, 60000), rnd.randint(200, 1800), rnd.uniform(.003, .021), "earlier"))
    for ts, tin, tout, cost, sid in sorted(calls):
        f = home / "usage" / f"calls-{dt.datetime.fromtimestamp(ts, dt.UTC):%Y-%m}.jsonl"
        f.parent.mkdir(exist_ok=True)
        with f.open("a") as out:
            out.write(json.dumps({"v": 1, "id": uuid.uuid4().hex, "ts": ts, "chat": sid, "task": sid, "source": "chat", "model": MODEL, "host": f"127.0.0.1:{port}", "in": tin, "cached": tin * 3 // 5,
                                  "cache_write": 0, "out": tout, "reasoning": 0, "reported": True, "est": False, "cost": round(cost, 6), "budget_cost": round(cost, 6), "price_src": "table", "pid": 1, "saved": 0.0}) + "\n")
    (home / "usage" / "first_launch.json").write_text(json.dumps({"t": when("12-02 08:40")}))
    _page_pictures(docs, home, app)
    return len(CHATS)
