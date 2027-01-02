"""Office engine jobs (slides, sheets, data), shared by the built-in agent's office_task (agent/core.py) and the
Meshpool Office MCP server (agent/office_mcp_server.py): where the files go, how the engine process runs, and the
report the agent reads.

A job runs `python -P -m meshpool_harness run <request> --engine <engine> --out <folder>` in its own process and
prints its result as JSON on stdout. The job works in meshpool's own data folder (scratch_root: the chat's
office-jobs folder), and only its deliverable is copied into the user's folder, under its own name (deliver).
"""
from __future__ import annotations

import atexit
import contextlib
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from pathlib import Path


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


APP = Path(__file__).resolve().parents[2]
JOBS: dict[str, dict] = {}
REBUILD_LIMIT = int(os.environ.get("OFFICE_REBUILD_LIMIT", "3"))   # builds of one engine in a session before we say stop
REBUILD_WINDOW_S = 45 * 60
SIMILAR = 0.6                          # word-set overlap at which a new request counts as the same one again
_LOCK = threading.RLock()              # JOBS is shared by threads (parallel tool calls in one turn)
_PROCS: set = set()                    # engine processes running now: each leads its own process group
KEEP_DONE_S = 3600                     # a finished job's record (its engine output, report, files) is kept this long
_DELIVERED: dict = {}                  # scope -> {path: True}: files earlier jobs of a chat delivered (_own_earlier),
_DELIVERED_SCOPES = 500                # kept after their job's record is dropped; this many chats, the latest
_DELIVERED_PATHS = 1000                # and this many files per chat


KEEP_JOBS = [False]                    # set when this server crashed: its jobs run on and the next server adopts them


def kill_jobs() -> None:
    """End every engine job this process started, with all it started (LibreOffice, model-written scripts). A job
    runs in its own process group, so killing the Office MCP server's tree does not reach it: the server calls this
    when its client goes away (the app quitting), and at exit and on SIGTERM. Not after a crash of the server itself
    (KEEP_JOBS): those jobs finish and the next server delivers them (adopt).

    Quitting is the user's own act, so nothing is started again here. A build with finished steps, which were paid for,
    goes on at the next start; one with none is over, and says that meshpool was closed (_resume_dead)."""
    if KEEP_JOBS[0]:
        return
    ours = {p.pid for p in list(_PROCS)}
    for i, j in list(JOBS.items()):
        if not j.get("done") and (j.get("pid") in ours or not j.get("adopted")):   # not an engine another server started
            j["quit"] = j["bg"] = True         # on disk before the engine ends: this process may not live to say more
            _write_record(i)
    if not _PROCS:
        return
    from meshpool_harness.agent.mcp import kill_tree
    for p in list(_PROCS):
        kill_tree(p)
        try:
            p.kill()
        except OSError:
            pass


atexit.register(kill_jobs)


class AwakeClock:
    """Seconds the computer was awake since start. A laptop that sleeps with its lid closed comes back with the wall
    clock an hour on, and a deadline read from it killed a build that had run for minutes (time.monotonic stops in sleep
    on a Mac but not on Windows). A gap between two reads longer than `gap` counts as `gap`: the clock is read every
    second or so while a build runs, so only a sleep makes such a gap."""

    def __init__(self, gap: float = 5.0):
        self.gap, self.last, self.total = gap, time.time(), 0.0

    def elapsed(self) -> float:
        now = time.time()
        self.total += min(max(0.0, now - self.last), self.gap)
        self.last = now
        return self.total


def max_jobs() -> int:
    """How many engine builds run at once: OFFICE_MAX_JOBS, else from the computer's memory (an engine with LibreOffice
    and its model calls takes 400-700 MB): 3 with more than 8.5 GB, 2 with 8 GB, 1 with 4 GB."""
    try:
        v = int(os.environ.get("OFFICE_MAX_JOBS", "") or 0)
        if v > 0:
            return v
    except ValueError:
        pass
    try:
        from meshpool_harness import lowmem
        return {0: 3, 1: 2, 2: 1}.get(lowmem.level(), 3)
    except Exception:  # noqa: BLE001
        return 3


def _free_mb() -> float:
    """Memory free for a new process now, in MB (inf when it cannot be read)."""
    try:
        import psutil
        return psutil.virtual_memory().available / 2 ** 20
    except Exception:  # noqa: BLE001
        return float("inf")


_SLOTS = {"busy": 0}
_SLOT_CV = threading.Condition()


def _slot_dir() -> Path:
    from meshpool_harness import config as C
    return C.home() / "office-slots"


def _publish_slots() -> None:
    """This process's running builds, for the other office processes on this computer (the app's server and a CLI or
    a second window each counted only their own, so three builds each ran at once on a 4 GB laptop: 0.0.32 audit)."""
    try:
        d = _slot_dir()
        d.mkdir(parents=True, exist_ok=True)
        f = d / str(os.getpid())
        if _SLOTS["busy"]:
            f.write_text(str(_SLOTS["busy"]), encoding="utf-8")
        else:
            f.unlink(missing_ok=True)
    except OSError as e:
        swallowed(e, "agent.office_jobs.publish_slots")


def _others_busy() -> int:
    """Builds other live office processes on this computer run now."""
    n = 0
    try:
        for f in _slot_dir().glob("*"):
            if not f.name.isdigit() or int(f.name) == os.getpid():
                continue
            if not _pid_alive(int(f.name)):
                f.unlink(missing_ok=True)
                continue
            try:
                n += max(0, int(f.read_text(encoding="utf-8").strip() or 0))
            except (OSError, ValueError):
                continue
    except OSError:
        return 0
    return n


def _admit(j: dict, should_stop=None, wait_s: float | None = None) -> bool:
    """Wait for a build slot and for enough free memory before an engine starts (never an error: after `wait_s` the
    job starts anyway, one at a time). j["waiting"] says why while it waits, for office_job_status. False when the
    user stopped it while it waited."""
    wait_s = float(wait_s if wait_s is not None else os.environ.get("OFFICE_ADMIT_WAIT_S", "900"))
    need = float(os.environ.get("OFFICE_JOB_MIN_FREE_MB", "600") or 0)
    clock = AwakeClock()
    with _SLOT_CV:
        while True:
            if should_stop and should_stop():
                j.pop("waiting", None)
                return False
            here = _SLOTS["busy"] >= max_jobs()
            busy = _SLOTS["busy"] + _others_busy()
            full = busy >= max_jobs()
            low = busy > 0 and need and _free_mb() < need
            if not (full or low) or (clock.elapsed() > wait_s and not here):
                break                               # a slot is free, and memory too or we waited long enough for it
            j["waiting"] = ("waiting for another build to finish" if full else
                            "waiting for memory to free up (other programs and builds are using it)")
            _SLOT_CV.wait(timeout=1.0)
        _SLOTS["busy"] += 1
        _publish_slots()
    j.pop("waiting", None)
    return True


_STOP_AT: dict[str, float] = {}


def stop_scope(scope: str) -> int:
    """The user pressed Stop in this chat: every build of the chat that started before now ends, including one whose
    call returned long ago and runs on its own (Stop used to reach only a call still in flight). Returns how many."""
    if not scope:
        return 0
    _STOP_AT[str(scope)] = time.time()
    with _SLOT_CV:
        _SLOT_CV.notify_all()                   # a build still waiting for a slot sees it at once
    return sum(1 for j in list(JOBS.values()) if j.get("scope") == scope and not j.get("done"))


def scope_stopped(j: dict) -> bool:
    """Stop was pressed in the build's chat after it started. The office server of an outside agent (Codex, Pi) serves
    one chat and is not told: the chat's Stop stamp says it (harnesses.acp.stamp_stop, beside its office-jobs)."""
    at = _STOP_AT.get(str(j.get("scope") or ""), 0.0)
    try:
        at = max(at, float((scratch_root(j.get("scope", "")).parent / "stop").read_text(encoding="utf-8").strip() or 0))
    except (OSError, ValueError):
        pass                                    # never stopped
    return at >= float(j.get("started") or 0) > 0


def _release_slot() -> None:
    with _SLOT_CV:
        _SLOTS["busy"] = max(0, _SLOTS["busy"] - 1)
        _publish_slots()
        _SLOT_CV.notify_all()


_ZIPPED = (".pptx", ".xlsx", ".xlsm", ".docx")


def _sound_file(p: Path) -> bool:
    """A file an engine stopped mid-build can be half written: a deck, workbook or document must open as a zip."""
    if p.suffix.lower() in DATA_SUFFIXES:                  # an analysis's chart or table: whole once it has bytes
        return p.stat().st_size > 0
    if p.suffix.lower() not in _ZIPPED:
        return p.suffix.lower() == ".pdf" and p.stat().st_size > 0 and p.read_bytes()[:5] == b"%PDF-"
    import zipfile
    try:
        with zipfile.ZipFile(p) as z:
            return z.testzip() is None and any(n.startswith(("ppt/", "xl/", "word/")) for n in z.namelist())
    except (OSError, zipfile.BadZipFile, ValueError):
        return False


def _partial(j: dict, minutes: int, why: str = "", draft: bool = True) -> dict:
    """What a build that ran out of time had already saved: a result that delivers it as a draft, or {} when it had
    saved nothing that opens. (A timeout used to drop a deck the engine had finished writing.) draft: also write a deck
    from the slides in its journal (_draft); not while the build may still be tried once more."""
    out = Path(j["out"])
    found = [p for p in sorted(out.rglob("*"), key=lambda x: x.stat().st_mtime if x.exists() else 0, reverse=True)
             if p.is_file() and p.suffix.lower() in _kept_suffixes(j)
             and not any(x.startswith(".") for x in p.relative_to(out).parts)
             and not (p.parent == out and p.name in j.get("inputs", set())) and _sound_file(p)]
    if not found and draft and (made := _draft(j)):
        found = [made]
    if not found:
        return {}
    kind = found[0].suffix.lower()
    keep = [str(p) for p in found if p.suffix.lower() == kind][:1]
    if j.get("engine") == "data":                # an analysis is its charts and tables together
        keep = [str(p) for p in found][:20]
    return {"ok": False, "partial": True, "steps": [{"ok": False, "artifacts": keep, "reason": "timeout",
            "answer": (why or f"The build ran past {minutes} minutes and was stopped before its last checks")
                      + "; this is the file it had saved by then. Tell the user it is a draft to review, not a finished "
                      "file."}]}


def guard_from_env() -> None:
    """In an engine job's own process: end the job's whole process group once its deadline passes or the app is gone
    (a killed app cannot end it any more). run() passes both in the environment. The app, not the office server: a
    server that crashed or was stopped mid-build no longer takes the build with it; the next server adopts the job
    (adopt) and delivers its file."""
    try:                                      # the job's pulse and trace in its folder (heartbeat.py)
        from meshpool_harness import heartbeat as HB
        HB.start()
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "agent.office_jobs.heartbeat")
    try:                                      # taken out of the environment: not for processes the job starts
        deadline = float(os.environ.pop("MH_JOB_DEADLINE", "") or 0)
        parent = int(os.environ.pop("MH_JOB_PARENT", "") or 0)
    except ValueError:
        return
    if not deadline and not parent:
        return

    clock = AwakeClock()
    budget = max(0.0, deadline - time.time()) if deadline else 0.0
    if budget:                                # the agent loop wraps up before this kills it (core/loop.py)
        os.environ["MH_BUILD_ENDS_MONO"] = str(time.monotonic() + budget)

    def watch():
        while True:
            time.sleep(1)
            if (deadline and clock.elapsed() > budget) or (parent and not _pid_alive(parent)):
                try:                          # the runner reports this cause, not "ran short of memory"
                    from meshpool_harness import heartbeat as HB
                    HB.exit_reason("deadline" if deadline and clock.elapsed() > budget else "app_gone")
                except Exception:  # noqa: BLE001, S110
                    pass
                if os.name != "nt" and os.getpgrp() == os.getpid():
                    import signal
                    os.killpg(os.getpid(), signal.SIGKILL)
                os._exit(124)
    threading.Thread(target=watch, daemon=True, name="job-guard").start()


# What each engine builds. A request that names a Word-type deliverable and none of these goes to make_document.
_OWN = {
    "slides": r"deck|slides?|presentation|pptx|powerpoint|keynote|pitch",
    "sheets": r"spreadsheets?|workbooks?|excel|xlsx|sheets?|models?|budgets?|forecasts?|tables?|formulas?|p&l|"
              r"cash ?flows?|valuations?|dcf|financials?",
    "data": r"data|datasets?|charts?|analysis|analy[sz]e|csv|plots?|graphs?|statistics|dashboards?|trends?",
}
_WORDISH = re.compile(r"\b(word documents?|word docs?|docx|memos?|memorandum|letters?)\b", re.I)
_FILLER = {"placeholder", "test", "testing", "todo", "tbd", "xxx", "lorem", "ipsum", "example", "dummy", "na", "n/a",
           "none", "null", "request", "task", "here", "the", "a", "an"}


def check_request(engine: str, request: str) -> str | None:
    """Why an engine job should not start, or None. Checked before the job folder exists, so a refusal costs nothing
    and leaves nothing behind. In a 0.0.5 release run the Work agent sent sheets the request "placeholder" for a Word
    memo, and the engine spent 7 minutes and 50 turns inventing an unrelated valuation workbook."""
    text = (request or "").strip()
    words = re.findall(r"[\w&/$%.]+", text.lower())          # any script: an Arabic request is a request too
    if not [w for w in (x.strip(".") for x in words) if w not in _FILLER and len(w) > 1]:
        return (f"the request {text[:60]!r} does not describe a deliverable. Describe the whole file you want "
                "(what it is for, what goes in it, the numbers or sources to use) in `request`.")
    own = _OWN.get(engine)
    if own and _WORDISH.search(text) and not re.search(r"\b(" + own + r")\b", text, re.I):
        return (f"the request asks for a Word-type document ({_WORDISH.search(text).group(0)}), which the {engine} "
                "engine does not make. Make memos, letters, reports and other Word documents with make_document "
                "(or python-docx through bash); the engines make decks (slides), spreadsheets and models (sheets) "
                "and data analysis (data).")
    return None


def resolve_files(root: Path, files: list | None) -> tuple[list[str], str]:
    """Input files (relative to root, or absolute) -> (absolute paths, "" or the first file not found)."""
    paths = []
    for f in files or []:
        p = Path(str(f)).expanduser()
        p = p if p.is_absolute() else (Path(root) / p)
        if not p.exists():
            return [], str(f)
        paths.append(str(p.resolve()))
    return paths, ""


def _python_m() -> list[str]:
    """`python -m meshpool_harness` that keeps its working folder off sys.path: the engine runs in a job folder
    holding copies of the user's inputs, where a json.py would shadow Python's own (-P on 3.11+, a bootstrap on 3.10).
    Built here, not from the updater's relaunch command: in the Mac app that command is the launcher alone, and cutting
    this process's arguments off it left nothing, so every office_task build failed at once with
    "No such file or directory: 'run'" (Ferrari/Pirelli deck, Dec 2026). On Windows the app runs under pythonw.exe;
    an engine runs under python.exe (windowless through its creation flags) so its output is written."""
    exe = sys.executable or "python3"
    if os.name == "nt" and Path(exe).name.lower() == "pythonw.exe":
        w = Path(exe).with_name("python.exe")
        exe = str(w) if w.exists() else exe
    if sys.version_info >= (3, 11):
        return [exe, "-P", "-m", "meshpool_harness"]
    boot = ("import sys, runpy\n"
            "if sys.path and sys.path[0] in ('', '.'):\n    del sys.path[0]\n"
            "runpy.run_module('meshpool_harness', run_name='__main__', alter_sys=True)\n")
    return [exe, "-c", boot]


def scratch_root(scope: str = "") -> Path:
    """Where a chat's engine jobs work: meshpool's own data folder (<runs>/sessions/<chat>/office-jobs), never the
    user's folder. The job folder holds the build scripts, logs, transcripts, staged copies of the inputs and the
    research notes; only the deliverable is copied into the user's folder (deliver). Lina, Maya and Priya each found
    a "Meshpool outputs" folder in their own folder, full of job folders, stale copies and hidden .run folders."""
    from meshpool_harness import config as C
    name = re.sub(r"[^\w.-]", "_", str(scope or ""))[:80]
    if name and not name.startswith("pid"):
        return C.runs_dir() / "sessions" / name / "office-jobs"
    return C.runs_dir() / "office-jobs" / (name or f"pid{os.getpid()}")


def new_job(engine: str, request: str, paths: list[str], root: Path, scope: str = "",
            model: str | None = None, env_extra: dict | None = None, work: Path | None = None) -> str:
    """Register a job (its working folder, command and build number) and return its id; run() runs it. scope is the
    chat the job serves: build numbers, reuse and the rebuild stop are counted per scope, not per process. env_extra
    is added to the engine process's environment (the usage task it records into). root is the user's folder, where
    the deliverable lands; the job works in `work` (default scratch_root(scope)), in meshpool's own data."""
    with _LOCK:
        jid = uuid.uuid4().hex[:8]
        base = Path(work) if work else scratch_root(scope)
        out = base / f"{time.strftime('%Y%m%d-%H%M%S')}-{engine}-{jid}"   # one folder per job
        out.mkdir(parents=True, exist_ok=True)
        if len(request) > 2000 or len(str(out)) + sum(len(str(x)) for x in paths or []) > 6000:
            rf = out / "request.txt"            # Windows: a command line over 32,767 characters does not start at all
            rf.write_text(request, encoding="utf-8")   # (a long request with the chat's rules and the user's words)
            cmd = _python_m() + ["run", "--request-file", str(rf), "--engine", engine, "--out", str(out)]
        else:
            cmd = _python_m() + ["run", request, "--engine", engine, "--out", str(out)]
        if model:
            cmd += ["--model", model]
        if paths:
            cmd += ["--files", *paths]
        now = time.time()
        _prune(now)
        recent = [x for x in JOBS.values() if x["engine"] == engine and x.get("scope", "") == scope
                  and now - x["started"] < REBUILD_WINDOW_S]
        JOBS[jid] = {"engine": engine, "cmd": cmd, "out": out, "root": Path(root), "started": now,
                     "build_no": len(recent) + 1, "scope": scope, "request": request, "paths": _inputs(paths),
                     "event": threading.Event(), "inputs": _input_names(paths),
                     "env_extra": dict(env_extra or {})}
        _write_record(jid)
        return jid


def _prune(now: float) -> None:
    """Drop the records of jobs that finished more than KEEP_DONE_S ago (the app runs for days, and each record holds
    the engine's whole output). Kept: running jobs, every job inside the rebuild window (shorter than KEEP_DONE_S),
    and the latest job of each chat and engine (a memo follows the brand of the chat's last deck, _chat_brief). The files a dropped job
    delivered are remembered, so a later revision still replaces them (_own_earlier). Called under _LOCK."""
    latest: dict = {}
    for i, j in JOBS.items():
        k = (j.get("scope", ""), j.get("engine"))
        if k not in latest or j.get("started", 0) >= JOBS[latest[k]].get("started", 0):
            latest[k] = i
    keep = set(latest.values())
    for i, j in list(JOBS.items()):
        done = j.get("done")
        if not done or i in keep or now - done < KEEP_DONE_S:        # (the rebuild window is shorter than this)
            continue
        paths = [p for p, sha in (j.get("delivered_sha") or {}).items() if sha and not j.get("as_is")]
        if paths:
            scope = j.get("scope", "")
            mine = _DELIVERED.pop(scope, {})              # popped and put back: the chat is now the latest
            for p in paths:
                mine.pop(p, None)
                mine[p] = True
            while len(mine) > _DELIVERED_PATHS:
                mine.pop(next(iter(mine)))
            _DELIVERED[scope] = mine
            while len(_DELIVERED) > _DELIVERED_SCOPES:
                _DELIVERED.pop(next(iter(_DELIVERED)))
        del JOBS[i]


# A job's record on disk (job.json in its folder). The in-memory table dies with the office server: Edita, 0.0.29, the
# server restarted after 11 minutes, the deck job vanished ("No job with id"), and the user's "continue" built the
# whole deck again with nothing to say the first one was lost. The record lets a new server say what happened to a
# job (finished, still building under another process, or lost) and not start the same build twice.
_SELF_CTIME = [0.0]


def _self_ctime() -> float:
    _SELF_CTIME[0] = _ctime(os.getpid())
    return _SELF_CTIME[0]


def _job_ctime(j: dict) -> float:
    pid = int(j.get("pid") or 0)
    if pid and j.get("_ctime_pid") != pid:
        j["_ctime_pid"], j["_ctime"] = pid, _ctime(pid)
    return float(j.get("_ctime") or 0) if pid else 0.0


def _quitting(j: dict) -> bool:
    """meshpool is closing, or closed, on this build (a job or its record). The app says so with a file in the job's
    folder (mark_quit): the build may belong to another process, which writes the record itself."""
    if not j.get("quit") and j.get("out") and (Path(j["out"]) / ".quit").exists():
        j["quit"] = j["bg"] = True
    return bool(j.get("quit"))


def _records(scope: str) -> list[dict]:
    """The job.json records of a chat, each with its folder."""
    got = []
    for f in list(scratch_root(scope).glob("*/job.json")) if scope else []:
        try:
            got.append(dict(json.loads(f.read_text(encoding="utf-8")), out=str(f.parent)))
        except (OSError, ValueError):
            continue
    return got


def unfinished(scope: str) -> list[dict]:
    """The records of a chat's builds that run or wait for their turn now, whichever process holds them: this one, the
    office server every chat shares, or an outside agent's own."""
    return [r for r in _records(scope) if not r.get("done") and not r.get("stopped")
            and (int(r.get("server_pid") or 0) == os.getpid() and r.get("id") in JOBS
                 or _rec_alive(r, "server") or _rec_alive(r, "job"))]


def mark_quit(scopes) -> None:
    """meshpool is closing: what these chats still build ends as quit, however its office server ends (kill_jobs)."""
    for r in [r for sc in scopes for r in unfinished(sc)]:
        try:
            (Path(r["out"]) / ".quit").touch()
        except OSError as _e:
            swallowed(_e, "agent.office_jobs.mark_quit")


def settle(scope: str) -> None:
    """Every build of a chat that nothing runs any more gets an end: taken over (adopt), or failed with why when it is
    too old to start again without being asked. An outside agent's office server starts only with its next message, so
    until then the chat said nothing. Not one the user stopped, nor one of a version before 0.0.52 (no "quit")."""
    for r in _records(scope):
        if r.get("done") or r.get("stopped") or "quit" not in r or _rec_alive(r, "server") or r.get("id") in JOBS:
            continue
        old = time.time() - float(r.get("started") or 0) > REBUILD_WINDOW_S
        if old and not _rec_alive(r, "job") and not _engine_output(r):
            r["quit"], r["resumes"] = True, RESUMES
        adopt(r, restart=True, settle=True)


_REC_LOCK = threading.RLock()      # a record made before the user quit is never written over the one that says so


def _write_record(jid: str) -> bool:
    with _REC_LOCK:
        return _write_record_now(jid)


def _write_record_now(jid: str) -> bool:
    """False when it could not be written (a full disk): a build that ended says so again later (_finish)."""
    j = JOBS.get(jid)
    if not j:
        return True
    try:
        rec = {"id": jid, "engine": j["engine"], "scope": j.get("scope", ""), "request": j.get("request", ""),
               "paths": [str(x[0]) if isinstance(x, (list, tuple)) else str(x) for x in j.get("paths") or []],
               "inputs_fp": [list(x) for x in j.get("paths") or [] if isinstance(x, (list, tuple))],
               "started": j["started"], "done": j.get("done") or 0, "server_pid": os.getpid(),
               "job_pid": int(j.get("pid") or 0), "out": str(j["out"]),
               "server_ctime": _SELF_CTIME[0] or _self_ctime(), "job_ctime": _job_ctime(j),
               "root": str(j["root"]) if j.get("root") is not None else "", "build_no": j.get("build_no", 1),
               "asked": str(j.get("asked") or "")[:3000], "stopped": bool(j.get("stopped")),
               "save_as": str(j.get("save_as") or ""), "cmd": list(j.get("cmd") or []),
               "resumes": int(j.get("resumes") or 0), "resumed_at": str(j.get("resumed_at") or ""),
               "retried": bool(j.get("retried")), "hang_restarts": int(j.get("hang_restarts") or 0),
               "hang_at": int(j.get("hang_at") or 0), "quit": _quitting(j), "lost": bool(j.get("lost")), "as_is": bool(j.get("as_is")),
               "delivered": [str(x) for x in _made(j)] if j.get("done") else []}
        if j.get("done"):                   # how it ended, for a server that reads it back (disk_job "ended")
            rec["outcome"] = _outcome(j)
        f = Path(j["out"]) / "job.json"     # whole or not at all: another server may be reading it
        tmp = f.with_name(f".job.json.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(rec), encoding="utf-8")
        os.replace(tmp, f)
        return True
    except Exception as _e:  # noqa: BLE001 - the record is a courtesy
        swallowed(_e, "agent.office_jobs.write_record")
        return False


def _outcome(j: dict) -> dict:
    """A finished job's ending in a few fields: a server restarted since reads a failed build, a question for the user
    or a Stop from these, instead of calling the job lost and telling the agent to build it again (0.0.32 audit)."""
    res = j.get("result") or {}
    steps = res.get("steps") or []
    ask = next((str(s.get("answer") or "") for s in steps if str(s.get("reason") or "") == "needs an answer"), "")
    why = " ".join(str(s.get("reason") or "") for s in steps if not s.get("ok")).strip() or str(res.get("reason") or "")
    said = next((str(s.get("answer") or "") for s in reversed(steps) if str(s.get("answer") or "").strip()), "")
    return {"ok": bool(res.get("ok")) and not j.get("error"), "error": str(j.get("error") or ""),
            "stopped": bool(j.get("stopped")), "partial": bool(res.get("partial")),
            "question": ask[:1500], "reason": (why or str(j.get("stderr") or "")[-300:])[:600], "answer": said[:1500]}


def _pid_alive(pid: int) -> bool:
    """Whether process pid runs. Never signals it: os.kill(pid, 0) on Windows is TerminateProcess, so the old check
    ended the very process it asked about."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0 or pid == os.getpid():
        return False
    if os.name == "nt":
        try:
            import ctypes
            k = ctypes.windll.kernel32
            h = k.OpenProcess(0x1000, False, pid)      # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                return k.GetLastError() == 5           # access denied: it exists
            code = ctypes.c_ulong()
            ok = k.GetExitCodeProcess(h, ctypes.byref(code))
            k.CloseHandle(h)
            return bool(ok) and code.value == 259      # STILL_ACTIVE
        except Exception:  # noqa: BLE001
            return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _ctime(pid) -> float:
    """When process pid started (0 when it cannot be read): with the pid it names one process, not a later one that was
    given the same number."""
    try:
        import psutil
        return round(psutil.Process(int(pid)).create_time(), 1) if int(pid or 0) > 0 else 0.0
    except Exception:  # noqa: BLE001
        return 0.0


def _rec_alive(r: dict, who: str) -> bool:
    """The record's server ("server") or engine ("job") still runs, and is the same process: a pid the system gave to
    another program since made a dead job look alive, so it was never adopted or resumed (0.0.32 audit)."""
    pid = int(r.get(f"{who}_pid") or 0)
    if not _pid_alive(pid):
        return False
    want = float(r.get(f"{who}_ctime") or 0)
    now = _ctime(pid) if want else 0.0
    return not (want and now and abs(now - want) > 2.0)


def disk_job(scope: str, jid: str = "", engine: str = "", request: str = "", paths=None) -> tuple[str, dict]:
    """(state, record) of a job this process does not hold, from job.json files: by id, or by the same request.
    state: "finished" (its deliverable still exists), "ended" (done with no deliverable left: it failed, asked the
    user a question, was stopped, or its file was moved since; record["outcome"] says which), "running" (the process
    that started it is alive and it is not done), "lost" (not done, and its server is gone), or "" (no such job)."""
    try:
        base = scratch_root(scope)
        recs = []
        for f in base.glob("*/job.json"):
            try:
                r = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            recs.append(r)
    except OSError:
        return "", {}
    now = time.time()
    want = [str(x[0]) if isinstance(x, (list, tuple)) else str(x) for x in paths or []]
    for r in sorted(recs, key=lambda r: -float(r.get("started") or 0)):
        if jid and r.get("id") != jid:
            continue
        if not jid and (r.get("engine") != engine or _norm(r.get("request", "")) != _norm(request)
                        or r.get("paths") != want or now - float(r.get("started") or 0) > REBUILD_WINDOW_S
                        or (r.get("inputs_fp") is not None and _rec_inputs(r) != _inputs(want))):
            continue                                      # (an input changed since: a new request)
        if r.get("id") in JOBS:
            continue                                      # this process holds it: its own table answers
        files = [x for x in r.get("delivered") or [] if Path(x).is_file()]
        if r.get("done") and files and not (r.get("engine") == "data" and not (r.get("outcome") or {}).get("ok", True)):
            return "finished", dict(r, delivered=files)
        if r.get("lost"):                                 # ended by settle, for the user: for the agent it is lost
            return "lost", r
        if r.get("done"):                                 # it ended: never "lost", which asks for a rebuild
            return "ended", r
        if not r.get("done") and (_rec_alive(r, "server") or _rec_alive(r, "job")
                                  or _engine_output(r)):
            return "running", r                           # its server or its engine still runs, or it is finished
        return "lost", r                                  # and not yet delivered (adopt delivers it)
    return "", {}


LOST_REBUILDS = int(os.environ.get("OFFICE_LOST_REBUILDS", "1"))   # fresh builds after a lost one before we stop


def lost_count(scope: str, engine: str, request: str, paths=None) -> int:
    """How many builds of this request (same chat, engine and inputs, the same or a reworded request, within the
    rebuild window) were lost:
    not done and their server gone. Read from the job.json records, so it survives the restarts that lose the jobs.
    The cap on rebuilds counted the in-memory table, which each restart emptied: Autodesk, Dec 2026, 7 silent rebuilds
    in 80 minutes, every one killed the same way."""
    try:
        base = scratch_root(scope)
        files = list(base.glob("*/job.json"))
    except OSError:
        return 0
    want = [str(x[0]) if isinstance(x, (list, tuple)) else str(x) for x in paths or []]
    w = _words(request)
    now, n = time.time(), 0
    for f in files:
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if (r.get("engine") != engine or r.get("paths") != want
                or now - float(r.get("started") or 0) > REBUILD_WINDOW_S or r.get("id") in JOBS):
            continue
        v = _words(r.get("request", ""))         # a reworded retry is the same request (the agent rewords after a loss)
        if _norm(r.get("request", "")) != _norm(request) and not (w and v and len(w & v) / min(len(w), len(v)) >= 0.8):
            continue
        if r.get("lost") or (not r.get("done") and not _rec_alive(r, "server")
                             and not _rec_alive(r, "job") and not _engine_output(r)):
            n += 1
    return n


def _input_names(paths) -> set[str]:
    """The names the user's inputs have in the job folder, never delivered back as results: each file's own name and,
    for a second input with the same name, the "<name> (2)" it is staged under (fsio.staged_names, S10)."""
    from meshpool_harness.fsio import staged_names
    paths = [str(p) for p in paths or []]
    return {Path(x).name for x in paths} | set(staged_names(paths))


def _inputs(paths) -> list:
    """The input files as (path, mtime, size), sorted: an input changed since an earlier build makes a new request."""
    out = []
    for p in paths or []:
        try:
            st = os.stat(p)
            out.append((str(p), st.st_mtime_ns, st.st_size))
        except OSError:
            out.append((str(p), None, None))
    return sorted(out, key=lambda x: x[0])


def _rec_inputs(rec: dict) -> list:
    """A job record's inputs as (path, mtime, size): as they were when it started, when the record has them. An
    adopted job's inputs were (path, None, None), and with no input files at all [] matched any new request of the
    chat, so a later, different request was answered with an orphan's deck (B8)."""
    fp = [tuple(x) for x in rec.get("inputs_fp") or [] if isinstance(x, (list, tuple)) and len(x) == 3]
    if fp:
        return sorted(fp, key=lambda x: x[0])
    return [(p, None, None) for p in rec.get("paths") or []]


def _norm(request: str) -> str:
    return " ".join((request or "").lower().split())


def _words(request: str) -> set[str]:
    return set(re.findall(r"[^\W_]+", (request or "").lower()))   # letters of any script (Arabic, Chinese, ...)


# What an engine job hands the user: the deliverable, never its build and check files (JSON, logs, scripts, research
# notes). A job that lists no artifacts delivers only Office files and PDFs.
BUILD_SUFFIXES = (".py", ".pyc", ".run", ".log", ".json", ".jsonl")
OFFICE_SUFFIXES = (".xlsx", ".xlsm", ".pptx", ".docx", ".pdf")
DATA_SUFFIXES = (".png", ".svg", ".csv", ".md", ".html")   # an analysis's charts, evidence table and write-up
_NOT_DELIVERED = re.compile(r"^(?:dossier|sources|report_sources|commands|transcript)\b|\.provenance\.", re.I)


def _job_files(j: dict) -> list[Path]:
    """The files a finished job made in its folder: the engine's own results, not the copies of the user's inputs,
    build scripts, logs or research notes."""
    out: Path = j["out"]
    res = j.get("result") or {}
    steps = res.get("steps") or []
    arts = [Path(a) if Path(a).is_absolute() else out / a for s in steps for a in s.get("artifacts") or []]
    if j.get("root") is not None and steps and j.get("engine") in ("slides", "sheets"):
        last = steps[-1].get("artifacts") or []                 # a research step's report.md is not the deck
        arts = [Path(a) if Path(a).is_absolute() else out / a for a in last] or arts

    def ok(p: Path) -> bool:
        return (p.suffix.lower() not in BUILD_SUFFIXES and not _NOT_DELIVERED.search(p.name)
                and not p.name.startswith(("~$", ".~lock")))
    have = sorted({a.resolve() for a in arts if a.is_file() and ok(a)})
    if have:
        return have
    return [p for p in sorted(out.rglob("*"))
            if p.is_file() and not any(x.startswith(".") for x in p.relative_to(out).parts)
            and not (p.parent == out and p.name in j.get("inputs", set())) and ok(p)
            and (j.get("root") is None or p.suffix.lower() in _kept_suffixes(j))]


def _kept_suffixes(j: dict) -> tuple:
    """What a job's folder may deliver when the engine listed nothing (it stopped early, or ran out of time): Office
    files, and for an analysis also its charts and tables (they were left in the job folder and the user was told
    nothing was saved)."""
    return OFFICE_SUFFIXES + (DATA_SUFFIXES if j.get("engine") == "data" else ())


def _made(j: dict) -> list[Path]:
    """The files a finished job made for the user: the ones delivered into their folder (deliver), and the file moved
    to the name the user asked for (save_as). A job from before delivery existed lists its folder's results. A build that
    ended with an error and no result made none: what lies in its folder is a file it was still writing."""
    saved = j.get("saved_as")
    if j.get("delivered") is not None:
        have = {Path(p).resolve() for p in j["delivered"] if Path(p).is_file()}
    elif j.get("error") and not j.get("result"):
        have = set()
    else:
        have = set(_job_files(j))
    if saved and Path(saved).is_file():           # the file was moved to the name the user asked for (save_as)
        have.add(Path(saved).resolve())
    return sorted(p for p in have if p.is_file())


def hollow_workbook(p: Path) -> tuple[int, int] | None:
    """(empty tabs, all tabs) when a workbook is a shell: no formula anywhere and at least half its tabs empty, as a
    build that stopped at its turn limit leaves it (the owner's Edita DCF, 14 Dec: twelve named tabs, a cover and a
    checks header, nothing else; it was reported as a built file and every repair was then refused). None otherwise,
    and for a file that cannot be read."""
    if Path(p).suffix.lower() not in (".xlsx", ".xlsm"):
        return None
    try:
        from meshpool_harness import xl_open
        wb = xl_open.open_rows(p, sized=False)
    except Exception as _e:  # noqa: BLE001 - not readable: judged elsewhere
        swallowed(_e, "agent.office_jobs.hollow")
        return None
    try:
        empty = formulas = 0
        names = wb.sheetnames
        for ws in wb.worksheets:
            n = 0
            for row in ws.iter_rows(values_only=True):
                for v in row:
                    if v is None or v == "":
                        continue
                    n += 1
                    if isinstance(v, str) and v.startswith("="):
                        formulas += 1
                if formulas:
                    return None
            empty += n == 0
        return (empty, len(names)) if not formulas and names and empty * 2 >= len(names) else None
    finally:
        wb.close()


def _hollow_made(j: dict) -> list[tuple[Path, int, int]]:
    if j.get("engine") != "sheets":
        return []
    out = []
    for m in _made(j):
        h = hollow_workbook(m)
        if h:
            out.append((m, h[0], h[1]))
    return out


def _sha_of(p: Path) -> str:
    import hashlib
    try:
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return ""


def _own_earlier(dest: Path, scope: str) -> bool:
    """dest is a file an earlier job of this chat delivered: a revision replaces it (the turn's checkpoint keeps the
    earlier version for Undo) instead of leaving "name (2).pptx" beside it and asking which one to keep (qa2). The
    file having been opened and saved since does not make it someone else's: it is still the chat's own deck. A draft the
    person kept is theirs: they go on with it, and nothing replaces it."""
    try:
        want = dest.resolve()
    except OSError:
        return False
    for x in list(JOBS.values()):
        if x.get("scope", "") != scope or x.get("as_is"):
            continue
        for p, sha in (x.get("delivered_sha") or {}).items():
            if Path(p) == want and sha:
                return True
    return any(Path(p) == want for p in list(_DELIVERED.get(scope, ())))     # jobs whose record was dropped (_prune)


def _free(p: Path) -> Path:
    stem, suf, i = p.stem, p.suffix, 2
    while p.exists():
        p = p.with_name(f"{stem} ({i}){suf}")
        i += 1
    return p


def _take(p: Path) -> Path:
    """p, or the next free name ("... v2.pptx"), taken with an empty file, so that no other build gets the same one."""
    at, n = p, 1
    while True:
        try:
            os.close(os.open(at, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666))
            return at
        except FileExistsError:
            n += 1
            at = p.with_name(f"{p.stem} v{n}{p.suffix}")


def _home_for(j: dict, f: Path, root: Path) -> Path:
    """The folder a deliverable lands in: next to the input it was made from when that input is in the user's folder
    ("Board deck (summary).docx" beside "Board deck.pptx"), else the top of the user's folder. Slides added to a deck are
    saved by the engine into that deck itself (engines/forge/engine.py deck_target), not delivered from here."""
    for p, *_ in j.get("paths") or []:
        src = Path(p)
        try:
            inside = src.resolve().parent == root.resolve() or root.resolve() in src.resolve().parents
        except OSError:
            inside = False
        if inside and f.stem.lower().startswith(src.stem.lower() + " ("):
            return src.parent
    return root


def _generic_name(name: str) -> bool:
    from meshpool_harness import outname
    return outname.is_generic(name)


def _described(j: dict, f: Path, home: Path) -> Path:
    """The name a generic deliverable (deck.pptx) gets in the user's folder: the name this chat's earlier delivery of the
    same kind already has (a rebuild replaces it), else one made from the request and the folder's own style, checked
    for a clash (meshpool_harness/outname.py)."""
    from meshpool_harness import outname
    for p in sorted(_DELIVERED.get(j.get("scope", ""), ()), key=lambda x: Path(x).stat().st_mtime if Path(x).exists() else 0,
                    reverse=True):
        pp = Path(p)
        if pp.suffix.lower() == f.suffix.lower() and pp.exists() and not outname.is_generic(pp.name) and pp.parent == home:
            return pp
    # the user's own words name the file, not the brief the agent expanded them into (0.0.36 gate: "An investment
    # committee deck answering one.pptx" for "Deck on Autodesk for our investment committee: should we own the stock?")
    from engines.forge.units import latest_of
    said = latest_of(str(j.get("asked") or "")).strip()      # "Latest message deck.pptx" (0.0.52)
    path, _note = outname.choose(home, f.name, f.suffix, said if outname.subject_of(said) else str(j.get("request") or ""))
    return path


# "12-slide", "20 page", "de 12 diapositives", "من 12 شريحة": how many there should be is no part of what a deck is about
_COUNTED = re.compile(r"(?:\b(?:of|de|with|avec|en)\s+|من\s+)?\b\d{1,3}[\s-]*(?:slides?|pages?|sheets?|diapos(?:itives)?|شرائح|شريحة|صفحات|صفحة)\b[\s-]*", re.I)
_ABOUT = re.compile(r"^.{0,60}?\b(?:deck|presentation|slides|report|document|memo|workbook|model|présentation|rapport|عرض|تقرير)\b.{0,20}?\s(?:on|about|sur|عن|حول)\s+(?=\S)", re.I)


def _draft_path(j: dict, f: Path, home: Path) -> Path:
    """The name of a part the person kept: what it is about, and how much of it there is. "12-slide board deck on Q3" with
    three slides in it says something that isn't so."""
    if str(APP) not in sys.path:
        sys.path.insert(0, str(APP))
    from engines.forge import draft
    from engines.forge.units import latest_of
    from meshpool_harness import outname
    stem = f.stem
    if _generic_name(f.name):
        said = latest_of(str(j.get("asked") or "")).strip()
        text = " ".join(_COUNTED.sub(" ", said if outname.subject_of(said) else str(j.get("request") or "")).split())
        stem = outname.subject_of(_ABOUT.sub("", text)) or outname.descriptive("", f.suffix)
        stem = stem[:1].upper() + stem[1:]
    n = of = 0
    if f.suffix.lower() == ".pptx":
        with contextlib.suppress(OSError, ValueError, zipfile.BadZipFile):
            with zipfile.ZipFile(f) as z:
                n = sum(1 for x in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", x))
            of = draft.finished(j["out"])[1]
    if re.search("[\u0600-\u06ff]", stem):
        what = f"مسودة، {n} من {of} شريحة" if 0 < n < of else "مسودة"
    else:
        what = f"draft, {n} of {of} slides" if 0 < n < of else "draft"
    return home / f"{stem} ({what}){f.suffix}"


def deliver(jid: str) -> list[Path]:
    """Copy a finished job's deliverables from its working folder (meshpool's own data) into the user's folder, under
    their own names, once. A name already taken by the user's file gets a free "name (2).ext"; a file this chat's
    earlier job delivered, unchanged since, is replaced. Undo covers the copy: office_task books its call and a job
    still running after its call keeps the turn's window open (agent/core.py)."""
    import shutil
    j = JOBS[jid]
    with _LOCK:
        if j.get("delivered") is not None or not (j.get("done") or j.get("finishing")):
            return _made(j) if j.get("delivered") is not None else []
        if j.get("root") is None or not j.get("result") or j.get("stopped"):
            return []
        j["delivered"] = []
        files = _job_files(j)
        root = Path(j["root"])
        out_dir = Path(j["out"]).resolve()
        got, shas = [], {}
        for f in files:
            if out_dir not in f.parents:              # the engine saved it in the user's folder itself (add_slides)
                got.append(f)
                shas[str(f.resolve())] = _sha_of(f)
                continue
            dest = _home_for(j, f, root) / f.name
            if j.get("as_is"):
                dest = _draft_path(j, f, dest.parent)
            elif _generic_name(f.name):                 # deck.pptx, model.xlsx: never what the user is shown
                dest = _described(j, f, dest.parent)
            if not j.get("as_is") and dest.exists() and not _own_earlier(dest, j.get("scope", "")):
                dest = _free(dest)
            tmp, mine = dest.with_name(f".{dest.name}.{jid}.part"), None
            try:
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, tmp)
                if j.get("as_is"):                      # never over a draft the person may have gone on with
                    dest = mine = _take(dest)
                try:
                    os.replace(tmp, dest)               # never a half-written file under the user's name
                except OSError:                         # the file is open in another program: a copy, said plainly
                    if mine or not dest.exists():
                        raise
                    keep = dest
                    dest = _free(dest)
                    os.replace(tmp, dest)
                    j.setdefault("copies", []).append((keep.name, dest.name))
            except OSError as e:                        # a full disk, a folder that went read-only, a synced folder
                for x in filter(None, (tmp, mine)):     # that refused the file: said in the report, never silent,
                    try:                                # and no .part file left in the user's folder
                        x.unlink()
                    except OSError:
                        pass
                j.setdefault("not_delivered", []).append((f.name, _why_not_saved(e)))
                continue
            got.append(dest)
            shas[str(dest.resolve())] = _sha_of(dest)
        j["delivered"], j["delivered_sha"] = [str(p) for p in got], shas
        note_delivered(jid)
        return _made(j)


def _why_not_saved(e: OSError) -> str:
    import errno
    if e.errno in (errno.ENOSPC, getattr(errno, "EDQUOT", -1)):
        return "the disk is full"
    if getattr(e, "winerror", 0) in (32, 33):                 # first: Windows gives these the errno of "not allowed" too
        return "another program is using the file"
    if e.errno in (errno.EACCES, errno.EPERM, errno.EROFS):
        return "the folder does not allow saving there"
    return "the copy into the folder failed"


def note_delivered(jid: str) -> None:
    """Which files in the user's folder this run made (delivered, or moved to the name the user asked for), kept in
    its job folder: a later "fix the funnel" finds the run's plan (engines/forge/engine.py source_run, chat_deck)."""
    j = JOBS.get(jid) or {}
    try:
        made = [str(p) for p in _made(j)]
        (Path(j["out"]) / "delivered.json").write_text(json.dumps({"files": made, **({"draft": True} if j.get("as_is") else {})}), encoding="utf-8")
    except (OSError, KeyError, TypeError):
        return
    shas = j.setdefault("delivered_sha", {})   # the file under its new name (save_as) is the chat's own too: a
    for f in made:                             # rebuild replaces it (_own_earlier) instead of writing "name (2)"
        try:
            k = str(Path(f).resolve())
            if not shas.get(k):
                shas[k] = _sha_of(Path(f))
        except OSError:
            pass


def engine_made(path: str | Path, scope: str = "", limit: int = 200, drafts: bool = True) -> bool:
    """Whether a file in the user's folder is one an engine job of this chat delivered (its delivered.json, newest job
    folders first): such a file is meshpool's own work, so a failed final check on it goes back to the model
    (agent/core.py _gate_send_back), where a deck the user brought is left as they made it. Only the chat's own jobs:
    two chats in one folder each see the other's new files, and one must not be told to fix the other's deck. drafts=False:
    not a draft that the person kept of a stopped build, which no build replaces."""
    try:
        want = str(Path(path).resolve())
        if not scope or str(scope).startswith("pid"):
            return False
        found = list(scratch_root(scope).glob("*/delivered.json"))
        for d in sorted(found, key=lambda x: x.stat().st_mtime, reverse=True)[:limit]:
            try:
                got = json.loads(d.read_text(encoding="utf-8"))
                files = got.get("files") or []
            except (OSError, ValueError):
                continue
            if any(str(Path(f).resolve()) == want for f in files):
                return drafts or not got.get("draft")
    except OSError:
        pass
    return False


def engine_built_since(path: str | Path, scope: str, since: float, engine: str = "slides") -> bool:
    """Whether a job of this chat's `engine` that started at or after `since` (this turn) delivered the file. Such a
    deck went through the engine's own review rounds a moment ago, and revise_slides refuses it in the same turn
    (office_mcp_server._revise_unasked): the end-of-turn checks report what is left instead of sending the model
    back, which rebuilt the whole deck twice in the stress run "vague" (30 minutes, two decks for one ask)."""
    try:
        want = str(Path(path).resolve())
        if not scope or str(scope).startswith("pid"):
            return False
        for d in scratch_root(scope).glob(f"*-{engine}-*/delivered.json"):
            try:
                job = json.loads((d.parent / "job.json").read_text(encoding="utf-8"))
                if float(job.get("started") or 0) < float(since or 0) - 1:
                    continue
                files = json.loads(d.read_text(encoding="utf-8")).get("files") or []
            except (OSError, ValueError, TypeError):
                continue
            if any(str(Path(f).resolve()) == want for f in files):
                return True
    except OSError:
        pass
    return False


def chat_deck(scope: str) -> str:
    """The deck the slides engine last delivered in this chat (its delivered.json in the chat's job folders), when it
    is still there; "" otherwise. A follow-up ("fix the funnel") is a revision of it (office_intent.deck_followup)."""
    try:
        base = scratch_root(scope)
        if not scope or str(scope).startswith("pid") or not base.is_dir():
            return ""
        for d in sorted((x for x in base.iterdir() if x.is_dir() and "-slides-" in x.name), key=lambda x: x.name,
                        reverse=True):
            try:
                files = json.loads((d / "delivered.json").read_text(encoding="utf-8")).get("files") or []
            except (OSError, ValueError):
                continue
            for f in files:
                if str(f).lower().endswith(".pptx") and Path(f).is_file():
                    return str(f)
    except OSError:
        pass
    return ""


def start(engine: str, request: str, paths: list[str], root: Path, scope: str = "",
          model: str | None = None, env_extra: dict | None = None, work: Path | None = None) -> tuple[str, str]:
    """(job id, how) for a request. One request is one engine run: the same request (same chat, engine and input
    files) while its job runs returns that job ("running": wait on its "event"); after it finished within the
    window, returns it again ("done": report it, nothing is rebuilt); otherwise a new job (""). A new request that
    only rewords an earlier finished build, once the chat has REBUILD_LIMIT builds of the engine, is not started:
    ("<earlier id>", "refused"; the text is refusal_text). X-04: a sales deck took 24.5 min for 1 request: 4 decks,
    3 engine runs."""
    if engine == "slides":                    # a style rule the user set in this chat ("no gray text ever") goes into
        try:                                  # every build of it, whatever the agent wrote (requested.py reads it)
            from meshpool_harness import chat_rules as CR
            line = CR.request_line(CR.for_chat(scope))
            if line and line not in str(request or ""):
                request = f"{request}\n{line}"
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "agent.office_jobs.start")
    inputs = _inputs(paths)
    key = (scope, engine, _norm(request), inputs)
    from meshpool_harness.core import build_model as BM
    picked = model if model and model == BM.chosen() else ""      # "Model for decks and financial models" is set
    now = time.time()
    with _LOCK:
        mine = [(i, j) for i, j in JOBS.items() if j.get("scope", "") == scope and j["engine"] == engine
                and now - j["started"] < REBUILD_WINDOW_S and "request" in j
                and not (picked and j.get("done") and picked not in (j.get("cmd") or []))]   # a deck of the model before it is made again
        for i, j in reversed(mine):
            if (scope, engine, _norm(j["request"]), j["paths"]) != key:
                continue
            if not j.get("done"):
                return i, "running"
            if j.get("result") and not j.get("stopped") and not _made(j) and j.get("not_delivered"):
                j["delivered"], j["not_delivered"] = None, []    # built, but the copy into the user's folder failed
                deliver(i)                                      # (a full disk): copy it again, never rebuild it
            if j.get("result") and not j.get("stopped") and _made(j) and not _failed_analysis(j) \
                    and not _hollow_made(j):          # a shell of empty tabs is built again, never handed back
                return i, "done"
        w = _words(request)
        for i, j in reversed(mine):          # a reworded retry while the build still runs: wait on that build
            v = _words(j["request"])          # (Lina: three "timed out" calls, three builds of one workbook)
            if not j.get("done") and not j.get("adopted") and j["paths"] == inputs and _repeat(w, v):
                return i, "running"
        if len(mine) >= REBUILD_LIMIT:
            for i, j in reversed(mine):
                v = _words(j["request"])
                if (j.get("done") and j.get("result") and j["paths"] == inputs and w and v
                        and len(w & v) / len(w | v) >= SIMILAR and _made(j) and not _hollow_made(j)):
                    return i, "refused"
        cut = next((j for _, j in reversed(mine) if j.get("done") and j["paths"] == inputs and not _made(j)
                    and engine in ("slides", "sheets") and (_norm(j["request"]) == key[2] or _repeat(w, _words(j["request"])))), None)
        if cut is None and engine in ("slides", "sheets"):      # the office server was started anew since: its record says it
            st, rec = disk_job(scope, engine=engine, request=request, paths=[p for p in paths or []])
            if st == "ended" and not rec.get("delivered") and rec.get("out") and not (rec.get("outcome") or {}).get("question"):
                cut = {"out": rec["out"], "request": rec.get("request") or request}
        jid = new_job(engine, cut["request"] if cut else request, paths, root, scope, model=model, env_extra=env_extra, work=work)
        if cut:
            _carry_on(cut, jid)
        return jid, ""


# Words that make a reworded request a change, not a repeat ("...in Arabic", "add a chart", "without the appendix").
_REVISION = {"add", "remove", "change", "instead", "without", "only", "also", "but", "more", "less", "fewer",
             "shorter", "longer", "bigger", "smaller", "replace", "drop", "update", "revise", "rename", "translate",
             "arabic", "english", "french", "spanish", "german", "chinese", "urdu", "turkish", "darker", "lighter",
             "colour", "color", "theme", "template", "font", "landscape", "portrait", "pdf", "excel", "word"}


def _repeat(w: set, v: set) -> bool:
    """New words w restate an earlier request v (a retry after a client timeout), not revise it. A request that adds
    words ("...with 5 slides", "in Arabic") or changes a number is a revision and gets its own build: it was attached
    to the earlier build and handed its deck back (0.0.32 review)."""
    if not w or not v:
        return False
    if w <= v:
        return True
    new = w - v
    if any(any(ch.isdigit() for ch in t) for t in new | (v - w)) or new & _REVISION:
        return False
    return len(w & v) / len(w | v) >= 0.8


def _failed_analysis(j: dict) -> bool:
    """A data analysis that ended without its checks passing (a stop, a timeout, rejected numbers) but with some charts
    saved. Asked again, it is run again: handing back the same failed result as "already built" made the retry the
    report asks for impossible (0.0.32 audit). A deck or workbook that failed its checks is still reused, because
    rebuilding it rarely clears them."""
    return j.get("engine") == "data" and not (j.get("result") or {}).get("ok")


def refusal_text(jid: str, rel_to: Path | None = None) -> str:
    j = JOBS[jid]
    files = ", ".join(str(m.relative_to(rel_to)) if rel_to and rel_to in m.parents else str(m) for m in _made(j))
    return (f"Not rebuilt: this chat already has {REBUILD_LIMIT} {j['engine']} builds and this request is nearly the "
            f"same as an earlier one, which made: {files}. Deliver the best build so far and tell the user which "
            "checks remain. Build again only for a materially different request (new content, not a rewording).")


MD_BRIEF_WAIT_S = 60.0          # the MD's brief may take this long; later, the build goes ahead without it


def _with_md_brief(j: dict) -> None:
    """The MD writes the maker's build brief first for banking work (one_review.banking), in a workbook: it is appended to the request the engine
    process gets, not to the job's own request (which is what reuse and rebuild limits compare). Runs in the job's
    thread, never blocks longer than MD_BRIEF_WAIT_S, and never fails the job."""
    from meshpool_harness.one_review import banking
    if j["engine"] != "sheets" or os.environ.get("MH_NO_INTERNET") == "1" \
            or os.environ.get("MH_OFFICE_FINISH_GATE", "1") == "0" or not banking(j["request"]):
        return
    box: list = []

    def work():
        try:
            if str(APP) not in sys.path:
                sys.path.insert(0, str(APP))
            from engines.review import maker_md
            from engines.sheets import scanned as _SN
            from meshpool_harness.core.models import reviewer_models
            client = _SN._review_client()
            if client is not None:
                box.append(maker_md.plan(client, reviewer_models()[0], j["request"], "excel", project=j.get("root")))
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "agent.office_jobs._with_md_brief")
    t = threading.Thread(target=work, daemon=True)
    t.start()
    t.join(MD_BRIEF_WAIT_S)
    if box and "MD BUILD BRIEF" not in j["request"]:
        from engines.review import maker_md
        try:
            i = j["cmd"].index("run") + 1
            j["cmd"][i] = maker_md.with_brief(j["cmd"][i], box[0])
        except (ValueError, IndexError):
            pass


_PARENT = [0]   # the app, as the office server saw its parent at start (office_mcp_server.main sets it)


def _app_pid() -> int:
    """The app a job outlives only as long as it runs: the office server's parent, recorded when the server started;
    in the app's own process (office_task), the app itself. It used to be this process's parent in every case, and in
    the Windows app that is the launcher, which exits once the app is up: the guard saw it gone and killed each
    engine office_task started within a second (0.0.32 audit)."""
    return _PARENT[0] or os.getpid()


def note_parent() -> None:
    """Called once by the office server at start: its parent is the app."""
    try:
        ppid = os.getppid()
    except OSError:
        ppid = 0
    if ppid > 1:
        _PARENT[0] = ppid


def _out_files(out) -> tuple[Path, Path]:
    return Path(out) / ".engine-stdout.txt", Path(out) / ".engine-stderr.txt"


def _engine_output(r: dict) -> bool:
    """The engine of record r ended with its result written (it finished while no server held it)."""
    try:
        o, _ = _out_files(r.get("out") or "")
        return bool(r.get("out")) and o.is_file() and bool(_last_json(o.read_text(encoding="utf-8", errors="replace")))
    except (OSError, ValueError):
        return False


def _read_output(j: dict) -> None:
    o, e = _out_files(j["out"])
    try:
        out = o.read_text(encoding="utf-8", errors="replace")
    except OSError:
        out = ""
    try:
        err = e.read_text(encoding="utf-8", errors="replace")
    except OSError:
        err = ""
    try:
        j["result"] = _last_json(out)
    except ValueError:
        j["result"] = {}
    j["stderr"] = (err or "")[-1500:]
    _r = j["result"] or {}
    j["engine_said"] = "" if _r.get("ok") else (_said(dict(j, stderr="")).strip())[:400]     # it ended by itself and said why


def _kill_pid_tree(pid: int) -> None:
    """End an engine this server did not start (adopted): its process group on macOS and Linux, its tree on Windows."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=20,
                           creationflags=0x08000000)
        else:
            import signal
            try:
                os.killpg(pid, signal.SIGKILL)  # run() starts each engine as the leader of its own group
            except (ProcessLookupError, PermissionError):
                os.kill(pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError) as e:
        swallowed(e, "agent.office_jobs.kill_pid_tree")


def adopt(rec: dict, restart: bool = False, settle: bool = False) -> str:
    """Take over a job whose server is gone: a server that crashed or was stopped mid-build no longer loses the build.
    While its engine still runs, a thread waits for it; once it has ended with a result, the file is delivered and
    checked as if this server had started it. Returns the job id, or "" when the record cannot be adopted (its engine
    is gone without a result: lost). restart, settle: see _resume_dead."""
    jid = str(rec.get("id") or "")
    if not jid or not rec.get("out") or rec.get("done"):
        return ""
    with _LOCK:
        if jid in JOBS:
            return jid
        if not _claim(rec["out"]):
            return ""                           # another live server took it over first
        if _quitting(rec):                      # the record says it from here on: the build may go on
            with _REC_LOCK:
                f = Path(rec["out"]) / "job.json"
                tmp = f.with_name(f".job.json.{os.getpid()}.tmp")
                tmp.write_text(json.dumps(rec), encoding="utf-8")
                os.replace(tmp, f)
            (Path(rec["out"]) / ".quit").unlink(missing_ok=True)
        pid = int(rec.get("job_pid") or 0)
        if not _rec_alive(rec, "job") and not _engine_output(rec):
            return _resume_dead(rec, restart, settle)
        j = {"engine": rec.get("engine", ""), "cmd": [str(x) for x in rec.get("cmd") or []], "out": Path(rec["out"]),
             "root": Path(rec["root"]) if rec.get("root") else None, "started": float(rec.get("started") or time.time()),
             "build_no": int(rec.get("build_no") or 1), "scope": rec.get("scope", ""), "request": rec.get("request", ""),
             "paths": _rec_inputs(rec), "event": threading.Event(),
             "inputs": _input_names(rec.get("paths")), "env_extra": {}, "pid": pid, "adopted": True, "bg": True,
             "resumes": int(rec.get("resumes") or 0)}
        for k in ("asked", "save_as", "retried", "hang_restarts", "hang_at"):
            if rec.get(k):
                j[k] = rec[k]
        JOBS[jid] = j

    def wait():
        from meshpool_harness.agent import busy
        busy.enter()                            # an adopted build holds its server too: the idle reaper stopped the
        held = False                            # adopting server a minute later and the build was lost again
        try:                                    # (0.0.32 audit); and the computer stays awake while it runs
            from meshpool_harness import awake
            awake.hold()
            held = True
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "agent.office_jobs.adopt.awake")
        try:
            _adopted_wait()
        finally:
            if held:
                try:
                    from meshpool_harness import awake
                    awake.release()
                except Exception as _e:  # noqa: BLE001
                    swallowed(_e, "agent.office_jobs.adopt.awake")
            busy.leave()

    def _adopted_wait():
        from meshpool_harness import heartbeat as HB
        clock, n = AwakeClock(), 0
        watch = HB.Watch(j["out"], clock)
        try:
            killed = 0                          # looks since a hung one was killed: one that cannot be ended is left behind
            while killed < 30 and _pid_alive(pid) and _rec_alive(rec, "job"):   # (a reused pid is not the job: it ended)
                if scope_stopped(j):            # Stop pressed in the chat: an adopted build ends too
                    _kill_pid_tree(pid)
                    j["result"], j["stopped"], j["stderr"] = {}, True, "Stopped."
                    break
                n += 1
                clock.elapsed()                 # read each second: a longer gap counts as sleep
                if killed or (n % 5 == 0 and (why := watch.look())):   # stuck: ended and started again, as run() does
                    if not killed:
                        j["hung"] = why
                        HB.trace_to(j["out"], "hung", why=why)
                        _kill_pid_tree(pid)
                    killed += 1
                time.sleep(1.0)
            else:
                _read_output(j)
                j["exit_why"] = HB.read_exit(j["out"]).get("why", "")
                if j["exit_why"] == "app_gone":      # the app it ended for is gone, but this server holds it now: it
                    j["exit_why"] = ""               # goes on like one the computer stopped
                if rec.get("quit") and not j.get("result"):      # it was still ending when this server started: the user
                    from meshpool_harness import checkpoint as CP     # had quit, so only finished steps go on
                    j["quit"] = not CP.has_journal(j["out"]) or int(j.get("resumes") or 0) >= RESUMES
                if not j.get("result"):
                    j["returncode"] = -9 if ("Traceback (most recent call last)" not in str(j.get("stderr"))
                                             or j.get("hung")) else 1
                    can = bool(j.get("cmd")) and not _disk_full(j)
                    again = can and _after_hang(jid)
                    if again or (can and _resumable(j) and not _hung_and_no_further(j)):  # it died with no result (the app quit, memory): go on from its
                        if not again:                    # last finished step in this server, as run() does
                            _note_resume(j)
                        from meshpool_harness import checks as CK
                        with CK.bind_chat(check_chat(j)):
                            _run(jid)                    # delivers and marks it done itself
                        return
                    j["result"] = _partial(j, 0, _QUIT_SAID if j.get("quit") else _stop_cause(j))
                if j.get("cmd") and _retry(j):       # no file: once more in this server, as run() does
                    from meshpool_harness import checks as CK
                    with CK.bind_chat(check_chat(j)):
                        _run(jid)
                    return
        except Exception as e:  # noqa: BLE001
            j["result"], j["stderr"] = {}, f"{type(e).__name__}: {e}"
        from meshpool_harness import checks as CK
        with CK.bind_chat(check_chat(j)):       # its checks go to its own chat's turn
            _finish(jid)
    threading.Thread(target=wait, daemon=True, name=f"adopt-{jid}").start()
    try:
        from meshpool_harness import incidents as _IN
        _IN.record("office", "job_adopted", j["engine"], msg=f"job {jid} taken over from a server that stopped",
                   recovered=True)
    except Exception:  # noqa: BLE001, S110
        pass
    return jid


def _claim(out) -> bool:
    """Take over a job folder for this server: two servers starting together both adopted the same job, ran its engine
    twice and delivered two files (0.0.32 audit). A claim by a server that is gone is taken over."""
    f = Path(out) / ".adopted"
    for _ in range(2):
        try:
            fd = os.open(str(f), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(f"{os.getpid()} {_SELF_CTIME[0] or _self_ctime()}")
            return True
        except FileExistsError:
            try:
                pid, ct = (f.read_text(encoding="utf-8").split() + ["0", "0"])[:2]
            except OSError:
                pid, ct = "0", "0"
            if int(pid or 0) == os.getpid():
                return True
            if _rec_alive({"x_pid": pid, "x_ctime": ct}, "x"):
                return False
            try:
                f.unlink()
            except OSError:
                return False
        except OSError:
            return True                         # a folder that cannot take the file: adopt as before
    return False


_QUIT_SAID = "The build stopped because meshpool was closed"


def _draft(j: dict) -> Path | None:
    """The deck as far as a slides build got, written from its journal: the slides it had drawn, or the ones it had
    written (engines/forge/draft.py). No model call. None when it had no slide yet."""
    from meshpool_harness import checkpoint as CP
    if j.get("engine") != "slides" or not CP.has_journal(j["out"]):
        return None
    try:
        if str(APP) not in sys.path:
            sys.path.insert(0, str(APP))
        from engines.forge import draft
        return draft.make(j["out"])
    except Exception as _e:  # noqa: BLE001 - no draft: the report says nothing was saved, as before
        swallowed(_e, "agent.office_jobs.draft")
        return None


def _as_is(jid: str) -> bool:
    """The user stopped a build and then asked for it: what it had made becomes a draft in their folder. True when it did."""
    j = JOBS[jid]
    if not (j.get("stopped") and j.get("done")) or j.get("as_is"):
        return bool(j.get("as_is"))
    if str(j.get("request") or "").startswith("[revise deck:"):   # the deck it was changing is still there, whole: a half-made
        return False                                            # "deck v2" next to it was one deck too many (24 December 2026)
    if _kept_already(j):
        return True
    got = _partial(j, 0, "The build was stopped by the user before it was finished")
    if not got:
        return False
    j.update(result=got, stopped=False, as_is=True, delivered=None, error="")
    deliver(jid)
    try:
        previews(j)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "agent.office_jobs.as_is")
    _write_record(jid)
    return True


def stopped_part(rec: dict) -> dict:
    """What a build the user stopped has to show: {"job", "what", "n", "of"} for the finished slides of a deck, {"job",
    "what"} for a file it had saved, {"unchanged": name} for a deck it was changing, or {} for nothing worth keeping."""
    asked = re.match(r"\s*\[revise deck:\s*([^\]]*)\]?", str(rec.get("request") or ""))
    if asked:
        return {"unchanged": Path(asked[1].strip().replace("\\", "/")).name}
    try:
        got = _partial(dict(rec, inputs=_input_names(rec.get("paths"))), 0, draft=False)
        if got:
            return {"job": rec["id"], "what": Path(got["steps"][0]["artifacts"][0]).name}
        if rec.get("engine") != "slides":
            return {}
        if str(APP) not in sys.path:
            sys.path.insert(0, str(APP))
        from engines.forge import draft
        n, of = draft.finished(rec["out"])
        return {"job": rec["id"], "what": f"{n} of {of} slides", "n": n, "of": of} if n else {}
    except Exception as _e:  # noqa: BLE001 - no offer
        swallowed(_e, "agent.office_jobs.stopped_part")
        return {}


def _kept_already(j: dict) -> bool:
    """The stopped build's part was kept as a draft from another process (the app and the office server both can)."""
    try:
        rec = json.loads((Path(j["out"]) / "job.json").read_text(encoding="utf-8"))
        files = [x for x in rec.get("delivered") or [] if Path(x).is_file()] if rec.get("as_is") else []
    except (OSError, ValueError):
        return False
    if files:
        j.update(stopped=False, as_is=True, error="", delivered=files, delivered_sha={}, result={
            "ok": False, "partial": True, "steps": [{"ok": False, "artifacts": files, "reason": "timeout",
            "answer": "The build was stopped by the user, who kept this part as a draft"}]})
    return bool(files)


def revive(rec: dict) -> bool:
    """Put a build that ended in an earlier office server back in the job table, so that its draft can be made."""
    jid = str(rec.get("id") or "")
    if not jid or not rec.get("done") or not Path(str(rec.get("out") or "/nowhere")).is_dir():
        return False
    with _LOCK:
        JOBS.setdefault(jid, {
            "engine": rec.get("engine", ""), "cmd": [], "out": Path(rec["out"]), "done": float(rec["done"]),
            "root": Path(rec["root"]) if rec.get("root") else None, "started": float(rec.get("started") or 0),
            "build_no": int(rec.get("build_no") or 1), "scope": rec.get("scope", ""), "request": rec.get("request", ""),
            "paths": _rec_inputs(rec), "inputs": _input_names(rec.get("paths")), "env_extra": {}, "event": threading.Event(),
            "stopped": bool(rec.get("stopped")), "result": {}, "resumes": int(rec.get("resumes") or 0)})
    return True


def _carry_on(old: dict, jid: str) -> None:
    """The same request again after a build that ended without its file: the finished steps go into the new build's
    folder, so it goes on from there. The owner's deck was started from zero after 19 minutes of work (0.0.52)."""
    import shutil
    from meshpool_harness import checkpoint as CP
    new = JOBS[jid]
    try:
        if CP.has_journal(old["out"]):
            shutil.copytree(Path(old["out"]) / CP.DIR, Path(new["out"]) / CP.DIR, dirs_exist_ok=True)
            new["carry"] = True
    except OSError as _e:
        swallowed(_e, "agent.office_jobs.carry_on")


def draft_build(scope: str, asked: str, deck: Path | None = None) -> dict | None:
    """The record of the build that left a draft of this deck (of the chat's newest deck when none is named), when its
    finished steps are kept and the user has written again since. None once a later build finished that deck: "finish
    the deck off" was answered with "the full rebuild was not possible", over a build that had only its last steps to
    go (0.0.52, the first real build of the water cycle deck)."""
    from meshpool_harness import checkpoint as CP
    for r in sorted(_records(scope), key=lambda r: -float(r.get("started") or 0)):
        made = [Path(x) for x in r.get("delivered") or []]
        try:                                    # the name it was moved to since (save_as)
            made += [Path(x) for x in json.loads((Path(r["out"]) / "delivered.json").read_text(encoding="utf-8"))["files"]]
        except (OSError, ValueError, KeyError, TypeError):
            pass
        if r.get("engine") != "slides" or not r.get("done") or not made or "[revise deck:" in str(r.get("request") or ""):
            continue
        if deck is not None and Path(deck).resolve() not in [m.resolve() for m in made]:
            continue
        ok = (r.get("outcome") or {}).get("partial") and CP.has_journal(r["out"]) and str(r.get("asked") or "") != asked
        return r if ok else None
    return None


def go_on(rec: dict, model: str | None = None) -> str:
    """A new job that takes a draft's build up from its last finished step; its deck replaces the draft."""
    jid = new_job("slides", rec["request"], [str(x) for x in rec.get("paths") or []], Path(rec["root"]),
                  str(rec.get("scope") or ""), model=model)
    if rec.get("save_as"):
        JOBS[jid]["save_as"] = rec["save_as"]
    _carry_on({"out": rec["out"]}, jid)
    return jid


def _hung_and_no_further(rec: dict) -> bool:
    """It hung once, was started again, and has finished nothing since: another start, after its server went as well,
    would be the third, and most likely hang too. hang_at -1: the start it is owed has not happened yet."""
    from meshpool_harness import checkpoint as CP
    return bool(rec.get("hang_restarts")) and CP.summary(rec["out"])[0] <= int(rec.get("hang_at") or 0)


def _resume_dead(rec: dict, restart: bool = False, settle: bool = False) -> str:
    """A job whose server and engine are both gone, with no result but with finished steps: run its engine again in
    this server with MH_RESUME=1, so the build goes on from its last finished step instead of being lost. Called
    under _LOCK. "" when it cannot be resumed (no journal, no command, Stop pressed, or no restarts left). restart (a
    new server's start, adopt_orphans): a build that a crash took before its first finished step is run from the start,
    once. One that ended because the user quit is not: it is marked as failed, and says so. When the agent asks for the
    build again it is a lost one, as before: it says so and counts the losses. settle (the chat was opened): one that
    cannot go on is failed too, and says why."""
    from meshpool_harness import checkpoint as CP
    jid = str(rec.get("id") or "")
    cmd = [str(x) for x in rec.get("cmd") or []]
    fresh, quit_ = not CP.has_journal(rec["out"]), bool(rec.get("quit"))
    stuck, owed = _hung_and_no_further(rec), int(rec.get("hang_at") or 0) < 0
    over = int(rec.get("resumes") or 0) >= RESUMES or stuck or (     # (a build killed the same way again is not started
        fresh and (not restart or quit_ or (bool(rec.get("retried")) and not owed)))     # forever)
    if not cmd or rec.get("stopped") or (over and not (restart and (quit_ or settle or stuck))):
        return ""
    j = {"engine": rec.get("engine", ""), "cmd": cmd, "out": Path(rec["out"]),
         "root": Path(rec["root"]) if rec.get("root") else None, "started": float(rec.get("started") or time.time()),
         "build_no": int(rec.get("build_no") or 1), "scope": rec.get("scope", ""), "request": rec.get("request", ""),
         "paths": _rec_inputs(rec), "event": threading.Event(),
         "inputs": _input_names(rec.get("paths")), "env_extra": {}, "adopted": True,
         "bg": bool(restart), "resumes": int(rec.get("resumes") or 0)}      # bg: no call waits for it, so its end is said
    for k in ("asked", "save_as", "retried", "hang_restarts", "hang_at"):
        if rec.get(k):
            j[k] = rec[k]
    if scope_stopped(j):
        return ""
    JOBS[jid] = j
    if over:                                   # quit, and nothing to go on from: failed, with why (0.0.52)
        j.update(quit=quit_, lost=not quit_, bg=True, stderr="", returncode=0 if quit_ else -9)
        j["result"] = _partial(j, 0, _QUIT_SAID if quit_ else _stop_cause(j))
        _finish(jid)
        return ""
    if fresh:                                  # it was lost in silence: no file, no error, never marked ended (0.0.52)
        j["retried"] = True
    else:
        _note_resume(j)
    _write_record(jid)

    def go():
        from meshpool_harness.agent import busy
        busy.enter()                            # the idle reaper leaves this server alone while it builds
        try:
            run(jid)
        finally:
            busy.leave()
    threading.Thread(target=go, daemon=True, name=f"resume-{jid}").start()
    return jid


def adopt_orphans(max_age_s: float = REBUILD_WINDOW_S) -> list[str]:
    """At start: adopt every recent job of any chat whose server is gone but whose engine still runs or finished."""
    from meshpool_harness import config as C
    got, now = [], time.time()
    try:
        files = list((C.runs_dir() / "sessions").glob("*/office-jobs/*/job.json"))
        files += list((C.runs_dir() / "office-jobs").glob("*/*/job.json"))
    except OSError:
        return got
    for f in files:
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        age = now - float(r.get("started") or 0)
        if r.get("done") or _rec_alive(r, "server"):
            continue
        if age > max_age_s and not (age < 6 * 3600 and _rec_alive(r, "job")):
            continue                            # an engine still running is taken over however long it has built
        r.setdefault("out", str(f.parent))
        jid = adopt(r, restart=True)
        if jid:
            got.append(jid)
    return got


def check_chat(j: dict) -> str:
    """The chat whose turn gets a job's progress lines and checks ("" for a job of no chat: a server's own pid)."""
    sc = str(j.get("scope") or "")
    return "" if sc.startswith("pid") else sc


def run(jid: str, timeout: float | None = None, should_stop=None, env_extra: dict | None = None) -> None:
    """_run, its progress lines and checks bound to the job's own chat: it runs on a thread of its own in the office
    server, which serves every chat (Costco deck: they went to the chat that began a turn last)."""
    from meshpool_harness import checks as CK
    with CK.bind_chat(check_chat(JOBS[jid])):
        _run(jid, timeout=timeout, should_stop=should_stop, env_extra=env_extra)


def _run(jid: str, timeout: float | None = None, should_stop=None, env_extra: dict | None = None) -> None:
    """Run a job's engine process to the end. Its output is read while it runs (a full pipe would block the engine
    until the timeout). should_stop() true: the process is killed and the job is marked stopped."""
    j = JOBS[jid]
    _with_md_brief(j)
    # no wall clock by default (Dec 2026: "stop at iterations, not time limits"): the engines bound their own rounds,
    # and a frozen engine or a call that never answers is caught by the heartbeat watch below, ended and resumed
    timeout = float(timeout if timeout is not None else os.environ.get("OFFICE_JOB_TIMEOUT_S", "0") or 0)
    env = dict(os.environ, PYTHONPATH=str(APP), PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    env.pop("MH_EVENT_LOG", None)
    env.pop("MH_BUSY_KEY", None)            # the server's own marker: an engine never clears it (busy.py)
    extra = env_extra or j.get("env_extra")
    if not extra:                           # a usage task is current (the Office MCP server of a chat): bill under it
        from meshpool_harness.core import usage
        cur = usage.current()[0]
        if cur is None and not str(j.get("scope") or "").startswith("pid"):
            cur = usage.chat_task(str(j.get("scope") or ""))    # one office process serves every chat: the job's own
        if cur is not None:
            extra = usage.child_env(usage.start_task(chat=cur.chat, parent=cur, label="office:" + j["engine"]),
                                    "engine:" + j["engine"])
    env.update(extra or {})
    try:                                    # PA-toplevel-23: the engine's checks go to the turn of the chat it serves,
        from meshpool_harness import checks as CK   # not to the chat that began a turn last
        env.update(CK.env_for(check_chat(j)))
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "agent.office_jobs.run")
    # the job ends itself after its deadline (a little after ours) or once this process is gone (guard_from_env)
    try:                                    # a chat with the internet off: its engines reach nothing either (offline.py)
        from meshpool_harness import offline as _OFF
        if _OFF.blocked_for(str(j.get("scope") or "")):
            env["MH_NO_INTERNET"] = "1"
    except Exception:  # noqa: BLE001
        env["MH_NO_INTERNET"] = "1"
    env.update(MH_JOB_PARENT=str(_app_pid()), MH_ENGINE_JOB="1", MH_JOB_OUT=str(j["out"]))
    env.setdefault("MPLBACKEND", "Agg")     # charts are files: plt.show() in a model's script opened a window and blocked
    #                                         until the command timed out (Windows; only the Mac app set it, 0.0.32 audit)              # its model calls wait out a 429, 5xx or dropped line (core/client.py)
    env.pop("MH_CHECKPOINT_ROOT", None)     # the chat's folder, which its Undo checkpoints cover: add_slides changes a
    if j.get("root") is not None:           # deck in place only inside it (engines/forge/engine.py deck_target)
        env["MH_CHECKPOINT_ROOT"] = str(Path(j["root"]).resolve())
    kw = {"creationflags": 0x08000000} if os.name == "nt" else {"start_new_session": True}   # no console flashes up;
    # its own process group, so Stop and the timeout end LibreOffice and model-written scripts too, not only the engine
    proc = None
    out_f, err_f = _out_files(j["out"])
    from meshpool_harness import checkpoint as CP
    slot = held = left = False
    first = should_stop

    def should_stop():                          # the call's own Stop, or a Stop pressed in the chat later on
        return bool(first and first()) or scope_stopped(j)
    try:
        slot = _admit(j, should_stop)
        if not slot and not scope_stopped(j) and _quitting(j):    # the quit ended the call: that is not the user's Stop
            left = CP.has_journal(j["out"]) and int(j.get("resumes") or 0) < RESUMES
            j["result"] = {}
            return
        if not slot:
            j["result"], j["stopped"], j["stderr"] = {}, True, "Stopped."
            return
        try:                                # the computer stays awake while a build runs, not only during the turn
            from meshpool_harness import awake
            awake.hold()
            held = True
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "agent.office_jobs.awake")
        # The engine writes to files in its job folder, not to pipes of this server: a server that dies mid-build
        # no longer breaks the engine's output (a closed pipe), and the next server reads what it wrote (adopt).
        # The deadline starts now, not before the wait for a slot: a job that waited 15 minutes for another build got
        # an engine that killed itself a second after it started, reported as "stopped by the computer" (0.0.32 audit).
        clock = AwakeClock()                # a laptop asleep mid-build does not use up its time
        while True:
            if _quitting(j):                # meshpool is closing: no engine starts now, also not one that had waited
                j["result"] = {}
                left = CP.has_journal(j["out"]) and int(j.get("resumes") or 0) <= RESUMES    # (this start is counted)
                if left:
                    return
                break
            if timeout:
                env["MH_JOB_DEADLINE"] = str(time.time() + max(60.0, timeout - clock.elapsed()) + 60)
            else:
                env.pop("MH_JOB_DEADLINE", None)
            again = bool(j.pop("retry_now", None))
            if j.get("resumes") or ((j.get("retried") or j.get("carry")) and CP.has_journal(j["out"])):
                env["MH_RESUME"] = "1"      # the engine reads its finished steps back (meshpool_harness/checkpoint.py)
            if j.get("retried"):            # a fresh LibreOffice for each step, never the kept or shared one
                env.update(MH_LO_SHARED="0", MH_LO_RESIDENT="0")
            from meshpool_harness import heartbeat as HB
            HB.clear(j["out"])              # this run's pulse and exit cause, not an earlier run's
            j.pop("hung", None)
            keep = "ab" if j.get("resumes") and not again else "wb"      # a retry never reads the failed run's result
            with open(out_f, keep) as fo, open(err_f, keep) as fe:
                proc = subprocess.Popen(j["cmd"], cwd=str(j["out"]), env=env, stdin=subprocess.DEVNULL,
                                        stdout=fo, stderr=fe, **kw)
            _PROCS.add(proc)
            j["pid"] = proc.pid
            if int(j.get("hang_at") or 0) < 0:       # the one new start after a hang, and the steps it has to pass
                j["hang_at"] = CP.summary(j["out"])[0]
            _write_record(jid)
            if _quitting(j):                # meshpool began to close while this engine started: kill_jobs missed it
                from meshpool_harness.agent.mcp import kill_tree
                kill_tree(proc)
                proc.kill()
            watch, looked = HB.Watch(j["out"], clock), clock.elapsed()
            while True:
                try:
                    proc.wait(timeout=0.5)
                    break
                except subprocess.TimeoutExpired:
                    if clock.elapsed() - looked >= 5:   # a frozen engine, a model call that never answers or a
                        looked = clock.elapsed()       # step that stopped moving is ended and resumed, not shown
                        why = watch.look()             # as "Still working" until the 30-minute limit (0.0.32)
                        if why:
                            _hung(j, proc, why)
                            break
                    stop = bool(should_stop and should_stop())
                    if stop and not scope_stopped(j) and _quitting(j):    # the quit ended the call, not the user's Stop
                        from meshpool_harness.agent.mcp import kill_tree
                        kill_tree(proc)
                        proc.wait()
                        break
                    if stop or (timeout and clock.elapsed() > timeout):
                        from meshpool_harness.agent.mcp import kill_tree
                        kill_tree(proc)
                        proc.kill()
                        proc.wait()
                        j["result"], j["stopped"] = ({}, True) if stop else (_partial(j, round(timeout / 60)), False)
                        j["stderr"] = ("Stopped." if stop else
                                       f"The engine took longer than {round(timeout / 60)} minutes and was stopped.")
                        j["exit_why"] = "stopped" if stop else "timeout"
                        return
            _PROCS.discard(proc)
            j["returncode"] = proc.returncode if not j.get("hung") else -9
            j["exit_why"] = HB.read_exit(j["out"]).get("why", "")
            _read_output(j)
            if not j.get("result"):
                if scope_stopped(j):        # Stop in an outside agent ends the engine itself, before this loop saw it
                    j["result"], j["stopped"], j["stderr"], j["exit_why"] = {}, True, "Stopped.", "stopped"
                    return
                if (_quitting(j) and CP.has_journal(j["out"]) and int(j.get("resumes") or 0) < RESUMES
                        and not (j.get("hung") and j.get("hang_restarts"))):
                    left = True             # its finished steps are kept: the next start goes on from them
                    if j.get("hung"):       # that start is the one a hung build gets
                        j.update(hang_restarts=1, hang_at=-1, retried=True)
                        _write_record(jid)
                    return
                full = _disk_full(j)        # it would only end the same way, at the cost of its model calls
                if not full and _after_hang(jid):      # it stopped answering: started again by itself, once
                    continue
                if not full and _resumable(j):         # stopped by the computer after finishing some steps: go on from there
                    _note_resume(j)
                    continue
                got = _partial(j, 0, _stop_cause(j), draft=False)     # what it had saved is delivered as a draft, as after a
                if got:                                  # timeout (0.0.32 audit), with the real cause
                    j["result"] = got
            if _retry(j):                   # it ended without its file: once more, in a fresh LibreOffice
                continue
            break
    except Exception as e:  # noqa: BLE001  report, never crash the caller
        j["result"], j["stderr"] = {}, f"{type(e).__name__}: {e}"
    finally:
        if proc is not None:
            _PROCS.discard(proc)
        if slot:
            _release_slot()
        if held:
            try:
                from meshpool_harness import awake
                awake.release()
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "agent.office_jobs.awake")
        if not left:
            _finish(jid)
        elif j.get("event"):
            j["event"].set()


RESUMES = int(os.environ.get("OFFICE_RESUMES", "2"))   # restarts of an engine the computer stopped, per job


def _hung(j: dict, proc, why: str) -> None:
    """End an engine that stopped moving (heartbeat.Watch said why). It counts as stopped by the computer, so a build
    with finished steps resumes from them; the reason is recorded and said."""
    from meshpool_harness.agent.mcp import kill_tree
    j["hung"] = why
    try:
        kill_tree(proc)
        proc.kill()
        proc.wait(timeout=30)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "agent.office_jobs.hung")
    try:
        from meshpool_harness import heartbeat as HB
        from meshpool_harness import incidents as _IN
        HB.trace_to(j["out"], "hung", why=why)
        _IN.record("office", "job_hung", j.get("engine", ""), msg=why[:300], recovered=True)
    except Exception:  # noqa: BLE001, S110
        pass


HANG_RESTARTS = 1       # a build that stopped answering is started again by itself this often in all, however often meshpool
#                         is closed and opened in between: the count is in the job's record


def _after_hang(jid: str) -> bool:
    """A build that was ended because it stopped answering (_hung) starts again by itself, once in all: from its last
    finished step where it has one, else from the start, with a LibreOffice of its own (the shared one may be what
    hung). The chat says so. A build the computer ended has its own count (_resumable)."""
    j = JOBS[jid]
    if (not j.get("hung") or j.get("result") or j.get("stopped") or j.get("quit") or scope_stopped(j)
            or int(j.get("hang_restarts") or 0) >= HANG_RESTARTS):
        return False
    from meshpool_harness import checkpoint as CP
    steps, last = CP.summary(j["out"])
    j.update(hang_restarts=int(j.get("hang_restarts") or 0) + 1, hang_at=-1, retried=True)      # -1: owed, not started yet
    if steps:
        j["resumes"], j["resumed_at"] = int(j.get("resumes") or 0) + 1, last
    else:
        j["retry_now"] = True
    _write_record(jid)                      # before the new start: closing meshpool now gives it no other one
    try:
        from meshpool_harness import checks as CK
        from meshpool_harness import incidents as _IN
        from meshpool_harness import job_notices as JN
        what = _NOUN.get(j.get("engine", ""), "The file")
        with CK.bind_chat(check_chat(j)):
            CK.stage(f"{_LABEL.get(j.get('engine', ''), 'Build')}: the build stopped answering; started again")
        JN.say(check_chat(j), jid, f"meshpool started {what[0].lower() + what[1:]} again, because the build stopped answering.")
        _IN.record("office", "job_restarted", j.get("engine", ""), msg=f"after a hang: {j['hung']}"[:300], recovered=True)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "agent.office_jobs.after_hang")
    return True


def _stop_cause(j: dict) -> str:
    """Why an engine ended without its result, in words for the user: what the report and a draft say."""
    if j.get("hung"):
        return f"The engine was ended because {j['hung']}" + (", for the second time" if j.get("hang_restarts") else "")
    why = j.get("exit_why") or ""
    if why == "deadline":
        return "The build ran past its time limit and was stopped"
    if why == "app_gone":
        return "The build stopped because meshpool was closed"
    if j.get("engine_said"):
        return "The build ran into an error partway through"
    if _killed(j):
        return "The engine was stopped partway through by the computer"
    if j.get("returncode") == 0:
        return "The engine ended without saying it had finished"
    err = [ln.strip() for ln in str(j.get("stderr") or "").splitlines() if ln.strip()]
    return "The engine stopped on an error partway through" + (f" ({err[-1][:200]})" if err else "")


def _killed(j: dict) -> bool:
    """The engine was ended by the computer (a signal, an out-of-memory kill, the interpreter crashing), not by an
    error of its own: Python prints a traceback for those, and a rerun would fail the same way."""
    rc = j.get("returncode")
    if not rc:
        return False
    if j.get("hung"):
        return True
    if j.get("engine_said"):
        return False                    # an error of its own, told in its result (0.0.52: read as "by the computer")
    if j.get("exit_why") in ("deadline", "app_gone"):
        return False                    # its own guard ended it: out of time, or no app to deliver to
    err = str(j.get("stderr") or "")
    if "MemoryError" in err or rc < 0 or rc in (134, 137, 139, 143) or (os.name == "nt" and rc >= 0xC0000000):
        return True
    return "Traceback (most recent call last)" not in err


def _resumable(j: dict) -> bool:
    """Restart this engine with MH_RESUME=1: the computer stopped it, not meshpool closing nor a hang (_after_hang), it had
    finished steps, and it has restarts left."""
    from meshpool_harness import checkpoint as CP
    return (not j.get("stopped") and not j.get("quit") and not j.get("hung") and _killed(j) and int(j.get("resumes") or 0) < RESUMES
            and CP.has_journal(j["out"]) and not scope_stopped(j))


def _note_resume(j: dict) -> None:
    from meshpool_harness import checkpoint as CP
    j["resumes"] = int(j.get("resumes") or 0) + 1
    n, last = CP.summary(j["out"])
    j["resumed_at"] = last
    label = _LABEL.get(j.get("engine", ""), "Build")
    try:
        from meshpool_harness import checks as CK
        with CK.bind_chat(check_chat(j)):
            CK.stage(f"{label}: the engine was stopped by the computer; resuming after "
                     f"{last.replace('_', ' ') or 'the start'} ({n} step{'s' if n != 1 else ''} kept)")
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "agent.office_jobs.resume")
    try:
        from meshpool_harness import incidents as _IN
        _IN.record("office", "job_resumed", j.get("engine", ""), msg=f"rc {j.get('returncode')}, after {last}",
                   recovered=True)
    except Exception:  # noqa: BLE001, S110
        pass


# A build that ends without its file is a failure, never "done" (0.0.52): LibreOffice killed during a deck build left a
# job marked done with an empty result, no file and no error. An engine that ended before its first finished step had
# nothing to resume from, and one that ended with exit code 0 and no result was taken as finished.
_NOUN = {"slides": "The deck", "sheets": "The workbook", "data": "The analysis"}
_LABEL = {"slides": "Deck", "sheets": "Workbook", "data": "Analysis"}
_LO_SAID = re.compile(r"LibreOffice (?:stopped|crashed|was stopped by the system|ended without|made no file|did not answer)"
                      r"|soffice\S* (?:timed out|died)", re.I)


def _no_file(j: dict) -> bool:
    """The job ended without the file it was to make. Not after Stop, a question for the user, a request that belongs
    to another tool, a file that was made and could not be copied, or an analysis whose findings are its answer."""
    if j.get("stopped"):
        return False
    res = j.get("result") or {}
    if not res:
        return True
    steps = res.get("steps") or []
    if j.get("not_delivered") or any(str(s.get("reason") or "") in ("needs an answer", "rerouted") for s in steps):
        return False
    if j.get("engine") == "data" and (res.get("ok") or len("".join(str(s.get("answer") or "") for s in steps)) > 200):
        return False
    return not (_made(j) if j.get("delivered") is not None else _job_files(j))


def _said(j: dict) -> str:
    """What the engine said about why it ended: its steps' reasons and answers, and an error it printed."""
    res = j.get("result") or {}
    said = [str(res.get("reason") or "")]
    said += [f"{s.get('reason') or ''} {s.get('answer') or ''}" for s in res.get("steps") or [] if not s.get("ok")]
    err = str(j.get("stderr") or "")
    return " ".join(x for x in (*said, err if "Traceback (most recent call last)" in err else "") if x.strip())


_PATH = re.compile(r"(?:(?<![\w.])/|\b[A-Za-z]:\\)(?:[^\n/\\:\"'`]+[/\\])+(?=[^\n/\\:\"'`]*\.\w{2,5}\b(?![/\\]))")
#   (the folders before a file's name)
_NOT_PLAIN = re.compile(r"[{}<>`|]|(?<!\w)/\w|\\|\bTraceback\b|\b\w*(?:Error|Exception|Failure)\b|\b[a-z]+_[a-z_]+\b(?!\.\w)|"
                        r"\b(?:the user|the agent|the model|the run|turn cap|nothing to deliver|no \w+ saved|"
                        r"exit(?:ed)? (?:code|with|status)|api key|HTTP \d+|line \d+, in)\b|"
                        r"\S{60,}", re.I)


def _own_reason(j: dict) -> str:
    """Why the engine itself says it made no file ("Board.pptx has 5 slides; there is no slide 9."), for the user: the
    first sentences of the failed step's answer, or of its reason, that hold no path, trace, or word to the agent."""
    for s in reversed((j.get("result") or {}).get("steps") or []):
        why = str(s.get("reason") or "")
        said = str(s.get("answer") or "").strip() or (why if len(why.split()) > 2 else "")
        if s.get("ok") or not said:
            continue
        said = re.sub(r"\s*\(\w*(?:Error|Exception)\)", "", _PATH.sub("", said))
        from meshpool_harness.core import errtext as ET
        if ET.outside(said)[1]:              # the model service's error, not an answer: another try may well work
            return ""
        out = ""
        for x in re.split(r"(?<=[.!?])\s+(?=[A-Z\"'])|\n+", said):
            if _NOT_PLAIN.search(x) or len(out) + len(x) > 240:
                break                        # what comes after it may lean on it
            out = f"{out} {x.strip()}".strip()
        return out if not out or out[-1] in ".!?" else out + "."
    return ""


def _libreoffice_stopped(j: dict) -> bool:
    """LibreOffice is why the job's last run has no file: the engine said so, a crash in that run was never made good, or
    the engine ended without a word after one (heartbeat's trace holds the crashes: incidents.record)."""
    said = _said(j)
    if _LO_SAID.search(said):
        return True
    from meshpool_harness import heartbeat as HB
    hits = HB.since_start(j["out"], "libreoffice")
    return bool(hits) and (not said.strip() or not hits[-1].get("recovered"))


_NO_SPACE = re.compile(r"no space left on device|not enough space on the disk|disk quota exceeded|\[(?:Errno 28|WinError 112)\]", re.I)


def _disk_full(j: dict) -> bool:
    """The disk that holds the job's folder takes no more: the engine said so before it ended, or 64 KB do not fit now.
    An engine on a full disk cannot even write why it ends, which read as "the computer stopped the build", three times."""
    if not j.get("disk_full"):
        probe = Path(j["out"]) / f".space.{os.getpid()}.tmp"
        try:
            if _NO_SPACE.search(_said(j)):
                j["disk_full"] = True
            else:
                probe.write_bytes(os.urandom(65536))
        except OSError as e:
            import errno
            j["disk_full"] = e.errno in (errno.ENOSPC, getattr(errno, "EDQUOT", -1)) or getattr(e, "winerror", 0) == 112
        finally:
            try:
                probe.unlink(missing_ok=True)
            except OSError as _e:
                swallowed(_e, "agent.office_jobs.disk_full")
    return bool(j.get("disk_full"))


def _retry(j: dict) -> bool:
    """Run a job that ended without its file once more. Only for an end another run can change: LibreOffice stopped, or
    the engine was ended, or ended without a result, with nothing said. Its own error would only come back."""
    if j.get("quit") or j.get("retried") or not _no_file(j) or scope_stopped(j) or j.get("exit_why"):
        return False
    if (j.get("hung") and not j.get("result")) or _disk_full(j):     # a hung one's restart is _after_hang's
        return False
    lo = _libreoffice_stopped(j)
    quiet = not j.get("result") and not j.get("returncode")
    if not (lo or quiet or (_killed(j) and not j.get("result") and not j.get("resumes"))):
        return False
    j["retried"] = j["retry_now"] = True
    try:
        from meshpool_harness import checks as CK
        from meshpool_harness import heartbeat as HB
        from meshpool_harness import incidents as _IN
        label = _LABEL.get(j.get("engine", ""), "Build")
        why = "LibreOffice stopped" if lo else "the build stopped"
        with CK.bind_chat(check_chat(j)):
            CK.stage(f"{label}: {why}; trying once more")
        HB.trace_to(j["out"], "retry", why=why, rc=j.get("returncode"))
        _IN.record("office", "job_retried", j.get("engine", ""), msg=f"no file, rc {j.get('returncode')}: {why}")
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "agent.office_jobs.retry")
    return True


def _why_no_file(j: dict) -> str:
    """The sentence the user reads when a job ended without its file, "" when it made one or did not fail."""
    if not _no_file(j):
        return ""
    head = f"{_NOUN.get(j.get('engine', ''), 'The file')} could not be finished"
    if re.search(r"no api key|meshpool_api_key", str(j.get("stderr") or ""), re.I):
        return f"{head} because no model is connected. Sign in or add a key under Settings, Keys, then try again."
    if j.get("exit_why") in ("deadline", "timeout"):
        return f"{head} in the time it had. Try again."
    if j.get("exit_why") == "app_gone" or (j.get("quit") and not j.get("result")):
        return f"{head} because meshpool was closed. Try again."
    if _disk_full(j):
        return f"{head} because the disk is full. Free some space, then ask for it again."
    if j.get("hung") and not j.get("result"):
        return f"{head} because the build stopped answering" + (
            " twice, so close meshpool, open it again and ask for it once more." if j.get("hang_restarts") else ". Try again.")
    if _libreoffice_stopped(j):
        return f"{head} because LibreOffice stopped. Try again."
    if not j.get("result") and _killed(j):
        return f"{head} because the computer stopped the build. Try again."
    if not j.get("result") and not j.get("returncode"):
        return f"{head} because the build stopped early. Try again."
    why = _own_reason(j)                 # an error of its own: trying again may not help, so its words, not "Try again"
    if not why:
        from meshpool_harness import heartbeat as HB
        if HB.read(j["out"]).get("down"):       # the engine's last pulse: its model service was out of reach
            return f"{head} because the model can't be reached. Check the internet connection, then ask for it again."
    return f"{head}: {why}" if why else f"{head}."


def failed_text(error: str) -> str:
    """The agent's report of a job that was already run twice and still has no file."""
    return (f"{error} Nothing was saved. meshpool already ran this build twice, so do not call the build tool again in this "
            "turn. Tell the user this in one plain sentence, and that they can ask for it again.")


def failed_jobs(scope: str, since: float) -> list[dict]:
    """The builds of this chat that ended without a file since a time, oldest first: [{"job", "engine", "error", "retried"}].
    One whose engine made a file later on is left out."""
    base, rows = scratch_root(scope), []
    for f in base.glob("*/job.json") if scope and base.is_dir() else []:
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if float(r.get("done") or 0) >= since:
            rows.append(r)
    rows.sort(key=lambda r: float(r["done"]))
    made = {r.get("engine"): float(r["done"]) for r in rows if r.get("delivered")}
    return [{"job": str(r.get("id") or ""), "engine": str(r.get("engine") or ""), "error": r["outcome"]["error"],
             "retried": bool(r.get("retried"))}
            for r in rows if (r.get("outcome") or {}).get("error") and made.get(r.get("engine"), 0) < float(r["done"])]


def _say_ended(jid: str) -> None:
    """The call that started this build is gone: its end is told by a notice (job_notices), once."""
    j = JOBS[jid]
    with _REC_LOCK:
        if j.get("told_end"):
            return
        j["told_end"] = True
    try:
        from meshpool_harness import job_notices as JN
        res = j.get("result") or {}
        made = [str(m) for m in _made(j)]
        why = j.get("error") or ("" if res.get("ok") else (_outcome(j).get("reason") or ""))
        if j.get("hung") and res.get("partial") and made:
            why = (f"{_NOUN.get(j.get('engine', ''), 'The file')} could not be finished because the build stopped answering "
                   "twice, so a draft is in your folder. Ask meshpool to finish it.")
        ok = bool(res.get("ok")) and bool(made) and not j.get("stopped")
        j["told_end"] = JN.post(check_chat(j), jid, j.get("engine", ""), ok, "stopped" if j.get("stopped") else why, made)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "agent.office_jobs.notice")


def _finish(jid: str) -> None:
    """Deliver a job whose engine has ended, run its checks, make its previews and mark it done (on disk too)."""
    j = JOBS[jid]
    try:                                # it ended on an error with slides already written: they are a draft, not lost
        if j.get("engine") == "slides" and not j.get("quit") and _no_file(j) and (kept := _partial(j, 0, _stop_cause(j))):
            j["result"] = kept
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "agent.office_jobs.keep_draft")
    try:                                # deliver the file and run its checks before anyone reads the report, so
        j["finishing"] = True           # a waiting call only formats text (it never runs past its client's timeout)
        deliver(jid)
        _qa(j)
    except Exception as _e:  # noqa: BLE001  the report says what is missing
        swallowed(_e, "agent.office_jobs.run")
    try:                                # pictures of the slides for the chat (kept in the job folder)
        previews(j)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "agent.office_jobs.run")
    try:
        j["error"] = _why_no_file(j)
        if j["error"]:
            from meshpool_harness import incidents as _IN
            _IN.record("office", "job_failed", j.get("engine", ""), msg=f"{j['error']} rc {j.get('returncode')}. "
                       f"{_said(j)}"[:600], recovered=False)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "agent.office_jobs.why_no_file")
    if j.get("bg"):                     # before the record says done: nothing looks at a done build again, so a note that
        _say_ended(jid)                 # came after it was lost when meshpool closed in between
    j["done"] = time.time()
    kept = _write_record(jid)
    if j.get("bg"):                     # the call left while this ran (still_running)
        _say_ended(jid)
    if j.get("event"):
        j["event"].set()
    if (not kept or (j.get("bg") and not j.get("told_end"))) and _disk_full(j):     # it took no record and no notice:
        threading.Thread(target=_say_later, args=(jid,), daemon=True, name=f"late-{jid}").start()     # nobody heard


def _say_later(jid: str, every: float = 10.0, tries: int = 360) -> None:
    """Write a build's end again until the disk takes it, for an hour."""
    j = JOBS[jid]
    for _ in range(tries):
        time.sleep(every)
        if jid not in JOBS:
            return
        kept = _write_record(jid)
        if j.get("bg"):
            _say_ended(jid)
        if kept and (not j.get("bg") or j.get("told_end")):
            return


PREVIEW_SLIDES = 6
PREVIEW_WIDTH = 640


def previews(j: dict) -> list[str]:
    """Thumbnails of the deck a slides job made or changed, for the chat (phase 2, item 4): the first slides drawn by
    LibreOffice as PNGs in the job's own folder (<job>/preview/, meshpool's data, never the user's folder), listed in
    preview/index.json with the deck and the time. A deck LibreOffice cannot draw gets an index with no pictures and
    the reason. MH_DECK_PREVIEW=0 turns it off."""
    if os.environ.get("MH_DECK_PREVIEW", "1") == "0" or j.get("engine") != "slides" or j.get("stopped"):
        return []
    decks = [m for m in _made(j) if m.suffix.lower() == ".pptx"]
    return _draw_slides(decks[0], Path(j["out"]) / "preview") if decks else []


def _draw_slides(deck: Path, out: Path) -> list[str]:
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("slide_*.png"):
        old.unlink()
    idx = {"deck": str(deck), "t": time.time(), "images": [], "slides": 0}
    try:
        from pptx import Presentation
        every = list(Presentation(str(deck)).slides)
        idx["hidden"] = sum(s._element.get("show") in ("0", "false") for s in every)     # the pictures leave these out too: "7 slides"
        idx["slides"] = len(every) - idx["hidden"]                                         # stood over a strip and a viewer of 6
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "agent.office_jobs.previews")
    try:
        if str(APP) not in sys.path:
            sys.path.insert(0, str(APP))
        from engines.forge.review import render_pngs
        n = idx["slides"] or PREVIEW_SLIDES
        got = render_pngs(str(deck), str(out), PREVIEW_WIDTH, pages=list(range(1, min(n, PREVIEW_SLIDES) + 1)))
        idx["images"] = [p.name for _, p in got if Path(p).is_file()]
        for f in out.glob("*.pdf"):                   # the PDF it drew them from is not kept
            f.unlink()
    except Exception as e:  # noqa: BLE001 - no LibreOffice: the chat says the pictures could not be drawn
        idx["why"] = "Slide pictures could not be made on this computer" if "office" in str(e).lower() or \
            isinstance(e, (FileNotFoundError, OSError)) else "Slide pictures could not be made"
        logging.getLogger("meshpool.office").info("slide preview failed: %s: %s", type(e).__name__, e)
    (out / "index.json").write_text(json.dumps(idx), encoding="utf-8")
    return idx["images"]


def turn_previews(scope: str, since: float) -> list[dict]:
    """The decks slides jobs of this chat made or changed since a time (a turn's start), newest first: [{"job",
    "deck", "slides", "images": [paths relative to the chat's job folder], "why"}]."""
    base = scratch_root(scope)
    out = []
    if not scope or not base.is_dir():
        return out
    for d in sorted((x for x in base.iterdir() if x.is_dir() and "-slides-" in x.name), key=lambda x: x.name,
                    reverse=True):
        try:
            idx = json.loads((d / "preview" / "index.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if float(idx.get("t") or 0) < since:
            continue
        deck = str(idx.get("deck") or "")
        if not Path(deck).is_file():                   # moved to the name the user asked for (save_as) since
            try:
                deck = next((f for f in json.loads((d / "delivered.json").read_text(encoding="utf-8")).get("files") or []
                             if str(f).lower().endswith(".pptx")), deck)
            except (OSError, ValueError):
                pass
        try:                                          # changed after the build, by an edit in the same turn: the card showed the
            if os.path.getmtime(deck) > float(idx["t"]) + 1 and idx.get("images"):       # slides as they were before it
                _draw_slides(Path(deck), d / "preview")
                idx = json.loads((d / "preview" / "index.json").read_text(encoding="utf-8"))
        except Exception as _e:  # noqa: BLE001 - the pictures there are
            swallowed(_e, "agent.office_jobs.turn_previews")
        out.append({"job": d.name, "deck": deck, "slides": idx.get("slides", 0), "hidden": idx.get("hidden", 0),
                    "images": [f"{d.name}/preview/{n}" for n in idx.get("images") or []],
                    **({"why": idx["why"]} if idx.get("why") else {})})
    return out


def slide_alternatives(scope: str, job: str, limit: int = 2) -> dict:
    """The other ways to show a slide, ranked, from the job's slides.json: {"4": [{"label": "A bar chart", "visual":
    "bar"}]}. A slide carries them under "alternatives" (or "alt_visuals"), each a string or {"label"|"visual"|"name"}.
    A deck whose slides carry none gets {}. Never raises: the card just has no control."""
    try:
        base = scratch_root(scope).resolve()
        f = (base / str(job)).resolve() / "slides.json"
        if base not in f.parents or not f.is_file():
            return {}
        data = json.loads(f.read_text(encoding="utf-8"))
        slides = data.get("slides") if isinstance(data, dict) else data
        out = {}
        for i, sl in enumerate(slides if isinstance(slides, list) else []):
            if not isinstance(sl, dict):
                continue
            raw = sl.get("alternatives") or sl.get("alt_visuals") or []
            alts = []
            for a in raw if isinstance(raw, list) else []:
                if isinstance(a, str):
                    lab, vis = a, a
                elif isinstance(a, dict):
                    vis = str(a.get("visual") or a.get("name") or a.get("label") or "")
                    lab = str(a.get("label") or a.get("name") or a.get("visual") or "")
                else:
                    continue
                lab = " ".join(lab.replace("_", " ").replace("-", " ").split())[:60]
                if lab and lab.lower() not in {x["label"].lower() for x in alts}:
                    alts.append({"label": lab[:1].upper() + lab[1:], "visual": vis[:60]})
            if alts:
                n = sl.get("n") or sl.get("slide") or i + 1
                out[str(n if isinstance(n, int) else i + 1)] = alts[:limit]
        return out
    except (OSError, ValueError, TypeError):
        return {}


def preview_file(scope: str, rel: str) -> Path | None:
    """A preview picture of this chat's jobs (GET /api/deck-preview), or None: only a .png under the chat's own job
    folder, never anything else."""
    base = scratch_root(scope).resolve()
    try:
        p = (base / str(rel or "")).resolve()
    except (OSError, ValueError):
        return None
    if p.suffix.lower() != ".png" or base not in p.parents or p.parent.name != "preview" or not p.is_file():
        return None
    return p


def still_running(jid: str) -> str:
    """The handle a call returns when its job outlives it: the job keeps building and its file lands when it is done.
    Never a timeout while the job is still writing, and no reason to start the build again (Lina: three "timed out"
    calls, three builds, the same build approved twice, 45 minutes)."""
    j = JOBS[jid]
    j["bg"] = True                                # its end is posted as a notice if no call is waiting (job_notices)
    if j.get("done"):                             # it ended since the call looked
        _say_ended(jid)
    sec = int(time.time() - j["started"])
    try:
        from meshpool_harness import heartbeat as HB
        pulse = HB.progress(j["out"], j["started"]) if not j.get("waiting") else ""
    except Exception:  # noqa: BLE001
        pulse = ""
    if pulse.startswith("no word"):              # the runner ends it soon (heartbeat.Watch); never "nothing failed"
        return (f"The {j['engine']} job may be stuck: {pulse}. meshpool ends and resumes a stuck engine by itself. "
                f"Job id: {jid}. Call office_job_status with this id to wait for it; do not call the build tool again.")
    # 0.0.37 (owner): the chat narrated every stage ("drawing and checking the slides", "fixing 2 flagged slides"),
    # which read as noise. The agent gets the elapsed time only, and is told to say nothing until the file lands.
    return (f"Still working: the {j['engine']} job is building ({sec // 60}:{sec % 60:02d} elapsed); nothing failed. "
            f"Job id: {jid}. Call office_job_status with this id to wait for it; it needs no approval. Do not tell the "
            f"user about progress or stages while it builds: wait silently and reply once the file is ready. Do not "
            f"call the build tool again for this request: that starts no new build and only asks the user again. The "
            f"file lands in the user's folder when the job is done.")


def _qa(j: dict) -> str:
    """Forge QA on every delivered deck/workbook, run once per job and kept (never fails the job)."""
    if j.get("qa") is not None:
        return j["qa"]
    qa = ""
    try:
        if str(APP) not in sys.path:
            sys.path.insert(0, str(APP))
        from engines.forge.tools import qa_summary
        files = [str(m) for m in _made(j) if m.suffix in (".pptx", ".xlsx")]
        qa = qa_summary(files)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "agent.office_jobs._qa")
    if j.get("result"):
        j["qa"] = qa
    return qa


DECK_REPLY = ("Your reply about a deck or workbook that is ready is two to four short plain sentences: what was made, one "
              "line on what was checked, and only what needs the user's decision, as a question they can answer with "
              "a click. Ask at most one question, and only when the task is blocked without the answer; when it is "
              "not blocked, ask none. No headings, no lists of what is in the file, no folder paths (the result card "
              "under your reply shows the file), nothing about how it was built. If meshpool can fix a problem itself, fix it "
              "instead of telling the user to. A revision changes the same file; never offer to rename or move it.")


def report(jid: str, rel_to: Path | None = None, reused: str = "", as_is: bool = False) -> tuple[str, bool]:
    """(the text the agent reads, failed). Files are listed relative to rel_to when given, else absolute. as_is: asked for
    after the build (office_job_status): one the user stopped gives what it had made, as a draft."""
    j = JOBS[jid]
    if not j.get("done"):
        return still_running(jid), False
    if as_is:
        _as_is(jid)
    if j.get("stopped"):                     # it was reported as stopped by the computer, short of memory (0.0.52)
        return ("The user stopped this build before it had a file, so there is nothing to show from it. Its finished steps are "
                "kept: the same tool with the same request goes on from there. Do that only if the user asks for the file. "
                "Say so in one plain sentence; never show pictures or a file from another chat in its place."), True
    if j.get("bg"):
        try:
            from meshpool_harness import job_notices as JN
            JN.ack(check_chat(j), jid)
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "agent.office_jobs.notice")
    res = j.get("result") or {}
    deliver(jid)
    made = _made(j)
    if j.get("error") and j.get("disk_full"):
        return (f"{j['error']} Nothing was saved. Do not call the build tool again before the user says there is space: its "
                "finished steps are kept, and it goes on from there. Tell the user this in one plain sentence."), True
    if j.get("error") and j.get("retried"):
        return failed_text(j["error"]), True
    if not res:
        err = str(j.get("stderr", ""))
        if re.search(r"no api key|meshpool_api_key|\.config", err, re.I):    # never hand the user a config-file path
            return ("No model is connected, so this file was not built. Tell the user to sign in or add a key under "
                    "Settings, Keys, then ask again.", True)
        rc = j.get("returncode")
        if j.get("hung") or j.get("exit_why") in ("deadline", "app_gone"):
            return (f"The {j['engine']} engine did not finish: {_stop_cause(j)[0].lower() + _stop_cause(j)[1:]}, and "
                    "nothing was saved. Call the same tool again once with the same request; if it stops the same "
                    "way again, tell the user in plain words what happened."), True
        if isinstance(rc, int) and (rc < 0 or rc in (137, 124)) and (not err.strip() or _killed(j)):
            # killed from outside with nothing said (chaos run, Dec 2026: the report read only "The slides engine
            # failed."): on a small laptop that is the system ending it for memory
            if (lost := _lost_again(j)):
                return lost, True
            return (f"The {j['engine']} engine was stopped partway through by the computer (most likely it ran short "
                    "of memory), so nothing was saved. Call the same tool again once with the same request; if it stops "
                    "again, tell the user in plain words that the build kept being stopped and that closing other "
                    "programs, or building one file at a time, should help."), True
        if j.get("exit_why") == "timeout":
            return f"The {j['engine']} engine failed. {err}", True
        tail = [ln for ln in err.splitlines() if ln.strip()]
        return (f"The {j['engine']} engine stopped on an error and saved nothing"
                + (f": {tail[-1].strip()[:400]}" if tail else ".")
                + " Call the same tool again once; if the same error comes back, tell the user plainly."), True
    notes = "\n".join((s.get("answer") or "") for s in res.get("steps") or []).strip()
    if not made and not res.get("ok"):
        asked = [str(s.get("answer") or "").strip() for s in res.get("steps") or []
                 if str(s.get("reason") or "") == "needs an answer" and str(s.get("answer") or "").strip()]
        moved = [str(s.get("answer") or "").strip() for s in res.get("steps") or []
                 if str(s.get("reason") or "") == "rerouted" and str(s.get("answer") or "").strip()]
        if moved:                                    # not this tool's company: the agent goes on, the user is not asked
            return f"Nothing was built by this tool. {moved[0]}", False
        if asked:                                    # a recipe's one question (engines/sheets/pipeline.Ask): not a failure to retry
            return (f"Nothing was built yet: the person has to answer one question first. Ask them this with ask_user, in "
                    f"these words, and call the same tool again with their answer added to the request: {asked[0]}"), False
        # Priya: the engine stopped after one step (a slow model call) and saved nothing, and the report read "finished;
        # its quality checks did not all pass (review the file). Files:" with no file. The agent then checked a file
        # that did not exist, three times, and wrote it with a script. Say what happened and what to do.
        from meshpool_harness.core import errtext as ET
        why = " ".join(str(s.get("reason") or "") for s in res.get("steps") or [] if not s.get("ok")).strip() \
            or str(res.get("reason") or "")
        plain = ET.outside(why)[0] if why else ""
        if j.get("engine") == "data" and len(notes) > 200:   # its findings are the deliverable: never thrown away
            return (f"The data analysis stopped before its own checks passed" + (f" ({plain})" if plain else "")
                    + ". What it found so far is below, unchecked: give it to the user and say plainly that the "
                    "numbers and quotes were not verified. Do not run the analysis again unless they ask.\n\n"
                    + notes[:6000]), False
        if _own_reason(j):                           # said by the engine itself: the same request ends the same way
            said = next(x for s in reversed(res.get("steps") or []) if not s.get("ok")
                        and (x := str(s.get("answer") or s.get("reason") or "").strip()))
            return (f"The {j['engine']} engine made no file and nothing was saved. Why: {said[:1500]} Do not send the same "
                    "request again, it would end the same way. Put right what it names and call the tool with that, or "
                    "tell the user in one plain sentence what is needed."), True
        return (f"The {j['engine']} engine stopped before it made the file, so nothing was saved and there is nothing "
                f"to check." + (f" Why: {plain}" if plain else "") + " Call the same tool again once with the same "
                "request; a stop like this usually does not happen twice. If it stops again, make the file another "
                "way and tell the user in plain words."), True
    qa = _qa(j)
    # "passed" only when nothing is flagged: an engine's ok means "a file was made", and a headline saying "passed"
    # above a list of failing rules sent the agent into rebuild after rebuild (seen live: 8 deck builds, 20 minutes).
    flagged = "Checks that did not fully pass:" in notes or "still to put right:" in qa
    if not res.get("ok"):
        checks = "finished, but not everything in the file came out right"
    elif flagged:
        checks = "finished. The file is built and usable; what could still be better in it is listed below, for you"
    else:
        checks = "finished and the file is ready"

    def show(p: Path) -> str:
        try:
            return str(p.relative_to(rel_to)) if rel_to else str(p)
        except ValueError:
            return str(p)
    if j.get("engine") == "slides" and made and not res.get("ok") and str(res.get("reason") or "") == "":
        checks = "built and saved the deck; what is left is told to the user, not rebuilt"
    lines = [f"The {j['engine']} engine {checks}.", "Files:"] + [f"- {show(m)}" for m in made]
    steps = res.get("steps") or []
    why = (" ".join(str(s.get("reason") or "") for s in steps if not s.get("ok")).strip()
           or str(res.get("reason") or ""))
    if (not res.get("ok") and made and why and why != "needs an answer" and j.get("engine") != "data"
            and not any(s.get("artifacts") for s in steps)):    # (an analysis's findings have their own wording above)
        # The engine stopped on an error and listed no file: what is above was found in its folder. Before, it went
        # out as the result with no word of the error (0.0.32 audit, S5); it is a draft, and the reason is said.
        from meshpool_harness.core import errtext as ET
        plain, detail = ET.outside(why)
        plain = " ".join(str(detail or plain).split())[:300]      # the error itself (keys taken out), not "try again"
        lines[0] = f"The {j['engine']} engine stopped on an error before it finished."
        lines.append("DRAFT, NOT FINISHED: the file above is what the engine had saved when it stopped"
                     + (f" ({plain.rstrip('.')})" if plain else "") + ", and its later checks did not run. Give it to "
                     "the user as a draft and say in plain words why it is not finished; do not call it done.")
    if res.get("partial") and made:                               # it read "finished; its quality checks did not all pass"
        lines[0] = f"The {j['engine']} engine stopped before it finished. The file below is a DRAFT."
        if j.get("engine") == "slides" and not j.get("stopped") and "[revise deck:" not in str(j.get("request") or ""):
            lines.append("Its finished steps are kept: when the user asks to finish it, call revise_slides on this file and "
                         "the build goes on from there. Offer that in one short sentence.")
    for m, empty, total in _hollow_made(j):
        lines[0] = f"The {j['engine']} engine stopped before it wrote the model."
        lines.append(f"EMPTY SHELL, NOT A MODEL: {show(m)} has {empty} of {total} tabs empty and no formulas at all. "
                     "Never give it to the user as a model and never check it. Build it again now with the same tool and "
                     "request; it replaces this file. If that fails too, tell the user plainly that no model was built.")
    for name, why in j.get("not_delivered") or []:
        lines.append(f"NOT SAVED to the user's folder: {name}, because {why}. Tell the user this plainly and what to "
                     "do (free some space, or pick another folder), then call the same tool once more with the same "
                     "request: the file is kept and only copied again, not rebuilt. Do not say the file is ready.")
    if j.get("resumes"):
        lines.append(f"The computer stopped the engine partway through {j['resumes']} time"
                     f"{'s' if j['resumes'] != 1 else ''}; meshpool resumed it from its last finished step each time, "
                     "so the file is whole. Mention it in one plain sentence only if the user asks why it took longer.")
    if reused == "done":
        lines.insert(0, "This request was already built in this chat; here is that build again (nothing was rebuilt). "
                        "To build again, ask with the changes you want in the request.")
    if notes:
        lines.append("What the build did (for you; tell the user in your own words): " + _plain_notes(notes)[:2500])
    if qa:
        lines += ["The files, as they stand (for you):", qa]
    for keep, copy in j.get("copies") or []:
        lines.append(f"Say this plainly: \"{keep}\" is open in another program, so the new version was saved as "
                     f"\"{copy}\". Close the first and the new one can take its place.")
    lines.append(DECK_REPLY)
    lines.append("Telling the user: say in plain words what was checked (for a workbook, the totals and formulas). "
                 "A check is worth telling only when it is a real problem in their file, said in plain words; rule "
                 "ids, check counts and rules that do not apply to this kind of file mean nothing to the user, and "
                 "neither do the engine, its notes, its checker or other names it gave the file: describe the file "
                 "itself. meshpool stores the calculated values in the file after the turn, so the values are not "
                 "missing. The file is in their folder under the name above: nothing else to copy, move or delete. "
                 "The users are not technical: keep the reply to a few short plain sentences about the file, in "
                 "their words, with no check files, LibreOffice, rendering, check names or counts in it.")
    m_nf = re.search(r"Not finished: [^.\n]+", notes)
    if m_nf:
        lines.append(f"{m_nf.group(0)}. The deck is NOT done: do not say it is finished or ready. Tell the user "
                     "plainly which figure on which slide has no source, and ask which file and page it comes from "
                     "(or whether to take it out). Do not rebuild to hide it and do not invent a source.")
    if _UNSOURCED.search(notes + "\n" + qa):
        lines.append("Some figures in this file are not from the user's files or a cited source (illustrative, or "
                     "flagged as found in neither): say so and name the slides. Never write that you made none up, "
                     "invented nothing, or that every figure is sourced.")
    n = j.get("build_no", 1)
    shell = any(ln.startswith("EMPTY SHELL") for ln in lines)
    if (flagged or not res.get("ok")) and n < REBUILD_LIMIT and not shell:
        lines.append("Deliver this file: rebuilding the same request rarely clears what is listed.")
    if n >= REBUILD_LIMIT:
        lines.append(f"This is build {n} from the {j['engine']} engine in this chat. If you are rebuilding to clear "
                     "what is left on that list, stop here: rebuilding again rarely clears the rest. Deliver the best build so "
                     "far. Build again only for a new request from the user.")
    return "\n".join(lines), not made


# The engine's model writes its notes for itself: "I did not recalculate the workbook, so the check cells will show
# their results when it is opened in Excel." meshpool fills the values after the turn (xl_values), and the sentence
# went into the reply as "I did not recalculate it" (Priya, Lina).
_RECALC = re.compile(r"[^.\n]*\b(?:did not|didn't|not|without|could not|couldn't) (?:re)?calculat[^.\n]*\.?[ \t]*"
                     r"|[^.\n]*\bwill show (?:their|its|the) (?:results?|values?) when [^.\n]*opened[^.\n]*\.?[ \t]*",
                     re.I)


# A build whose figures are not all sourced: forge's illustrative slides, or P29 ("nothing invented") still failing.
UNSOURCED = _UNSOURCED = re.compile(r"(?i)\bare illustrative\b|\bare not from a file the user gave\b|\b(?:is|are) in neither\b|"
                                    r"did not fully pass:[^\n]*no number the sources do not support")


def _lost_again(j: dict) -> str:
    """The stop to say when this request was already built and stopped before in this chat: a third try dies the same way."""
    same = [x for x in JOBS.values() if x is not j and x.get("started", 0) < j.get("started", 0)
            and x.get("scope") == j.get("scope") and x.get("engine") == j.get("engine")
            and _norm(x.get("request", "")) == _norm(j.get("request", "")) and x.get("done") and not x.get("result")
            and not x.get("stopped") and x.get("returncode") not in (None, 0)]   # killed: not a Stop, not an error
    if len(same) < LOST_REBUILDS:
        return ""
    return (f"Not to be built again: this request was stopped partway through {len(same) + 1} times, so another try would "
            "most likely stop the same way. Nothing was saved. Tell the user plainly that the build kept being stopped by "
            "the computer (most likely short of memory), and that closing other programs or building one file at a time "
            "should help. Do not call the build tool again for this request in this turn.")


def _plain_notes(notes: str) -> str:
    """The engine's notes without its rule codes, counts of checks and what it says about itself."""
    notes = re.sub(r"Checks that did not fully pass: ([^\n]*?) \(\d+ items?; the details are in qa\.json[^)]*\)", r"Could still be better: \1", notes)
    notes = re.sub(r" ?\bAll checks (?:that ran )?passed\.", "", notes)
    notes = re.sub(r"(?m)^Forge workbook rules: .*\n?", "", notes)
    notes = re.sub(r"(?m)^Remaining warnings \(\d+\):", "Smaller points:", notes)
    return _RECALC.sub("", notes).strip()


def _last_json(out: str) -> dict:
    """The result object the engine printed last: log or progress lines (which may contain braces) can come before it."""
    out = (out or "").rstrip()
    dec = json.JSONDecoder()
    starts = [m.start() for m in re.finditer(r"^\{", out, flags=re.M)]
    for i in reversed(starts):
        try:
            obj, end = dec.raw_decode(out[i:])
        except ValueError:
            continue
        if not out[i + end:].strip() and isinstance(obj, dict):
            return obj
    return json.loads(out[out.find("{"):]) if "{" in out else {}
