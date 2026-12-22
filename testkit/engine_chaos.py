"""Engines failing mid-build: two long deck builds and one long DCF build at once, through the app's own job runner
(meshpool_harness/agent/office_jobs), while LibreOffice, an engine or the office server is killed partway through.

    python testkit/engine_chaos.py --scenario lo|engine|server|resume|dead|all [--rounds 6] [--cgroup weak] [--out DIR]

lo      LibreOffice (soffice.bin) is killed at random every few seconds while the three builds run.
engine  as lo, and one deck build's engine process (its whole process group) is killed partway through; the same
        request is then started again, as the agent does after a lost build.
server  the office server that started the builds is killed (SIGKILL) partway through; a new server adopts the
        builds (office_jobs.adopt_orphans) and delivers them.
resume  every build's engine is killed once partway through; the runner resumes it from its last finished round.
dead    the office server and all its engines are killed together; a new server resumes each build from its journal.
After each: every job ended (no hang), its result and its rounds, the files delivered into the user's folder, no job
record left "running", no engine or LibreOffice left behind. The jobs are testkit/chaos_job.py (no model is called).
The run fails (exit code 1, the reasons under "problems") when a job ends with neither its file nor an error for the
user, hangs, or leaves a process behind. Only LibreOffice started by this run is killed or counted.
With --cgroup NAME (Linux cgroup v1, cpu and memory) everything runs inside that group's limits."""
from __future__ import annotations

import argparse
import json
import os
import random
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE.parent / "app"
sys.path.insert(0, str(APP))
CGROUP = ""
JOBS3 = (("slides", "deck", "Two-slide board update"), ("slides", "deck", "Market entry deck"),
         ("sheets", "dcf", "Oriental Weavers DCF"))


def _own(pid: str) -> bool:
    """Started by this run: LibreOffice inherits its MESHPOOL_HOME. It used to kill every LibreOffice on the computer,
    the user's own and other test runs' included."""
    home = os.environ.get("MESHPOOL_HOME", "")
    with open(f"/proc/{pid}/environ", "rb") as f:
        return bool(home) and f"MESHPOOL_HOME={home}".encode() in f.read().split(b"\0")


def soffice() -> list[int]:
    out = []
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            if open(f"/proc/{d}/comm").read().strip() != "soffice.bin":
                continue
            if CGROUP and f"/{CGROUP}" not in open(f"/proc/{d}/cgroup").read():
                continue
            if not _own(d):
                continue
            out.append(int(d))
        except OSError:
            continue
    return out


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:
        return open(f"/proc/{pid}/stat").read().split()[2] != "Z"
    except OSError:
        return False


def make(OJ, root: Path, tag: str, rounds: int) -> list[str]:
    ids = []
    for i, (engine, kind, request) in enumerate(JOBS3):
        jid = OJ.new_job(engine, request, [], root, scope=f"chaos-{tag}-{i}")
        j = OJ.JOBS[jid]
        j["cmd"] = [sys.executable, "-P", str(HERE / "chaos_job.py"), kind, str(j["out"]), str(rounds)]
        OJ._write_record(jid)             # on disk too: a server killed right now left the real engine's command there
        ids.append(jid)
    return ids


def run_all(OJ, ids: list[str], timeout: float) -> dict:
    ths = {jid: threading.Thread(target=OJ.run, args=(jid,), kwargs={"timeout": timeout}, daemon=True) for jid in ids}
    for t in ths.values():
        t.start()
    return ths


def chaos_lo(stop: threading.Event, lo: tuple[float, float], killed: list) -> None:
    while not stop.wait(random.uniform(*lo)):
        ps = soffice()
        if ps:
            pid = random.choice(ps)
            try:
                os.kill(pid, signal.SIGKILL)
                killed.append(pid)
            except OSError:
                pass


def summary(OJ, jid: str) -> dict:
    j = OJ.JOBS[jid]
    res = j.get("result") or {}
    rounds = res.get("rounds") or []
    return {"job": jid, "request": j["request"], "done": bool(j.get("done")), "status": res.get("status") or "",
            "resumes": int(j.get("resumes") or 0), "rounds_kept": sum(1 for r in rounds if r.get("kept")),
            "seconds": round((j.get("done") or time.time()) - j["started"], 1),
            "rounds_ok": sum(1 for r in rounds if r.get("ok")), "rounds": len(rounds),
            "round_errors": [r["detail"][:1200] for r in rounds if not r.get("ok")][:4],
            "delivered": [Path(p).name for p in j.get("delivered") or []],
            "error": j.get("error") or "", "retried": bool(j.get("retried")),
            "stderr": (j.get("stderr") or "")[-300:], "stopped": bool(j.get("stopped"))}


def problems(rep: dict) -> list[str]:
    """Why a scenario's run fails: a job that ended with neither its file nor an error the user reads, one that never
    ended or was lost, a process left behind, or the scenario's own pass mark."""
    adopt = rep.get("adopt") or {}
    jobs = list(rep.get("jobs") or []) + list(adopt.get("jobs") or [])
    out = [f"{x['job']} ({x.get('request', '')}) ended without its file and without an error" for x in jobs
           if not x.get("delivered") and not x.get("error") and not x.get("stopped")]
    out += [f"{x['job']} never ended" for x in jobs if not x.get("done")]
    out += [f"{j} is still running" for j in rep.get("hung") or []]
    if adopt.get("error"):
        out.append(f"the new server failed: {adopt['error']}")
    done = {r["id"] for r in rep.get("records_after") or [] if r.get("done")} | {x["job"] for x in jobs}
    out += [f"{j} was lost with its server" for j in rep.get("jobs_started") or [] if j not in done]
    out += [f"left behind: {k} {v}" for k, v in (rep.get("leftover") or {}).items() if v]
    if rep.get("pass") is False:
        out.append("the scenario's own checks did not pass")
    return out


def leftovers(ids_pids: list[int]) -> dict:
    from meshpool_harness import lo_session, lo_shared      # the app quitting: its kept LibreOffice ends with it
    lo_session.close_all()
    lo_shared.stop()
    time.sleep(3)
    return {"soffice": soffice(), "engines": [p for p in ids_pids if p and alive(p)]}


def records(home: Path) -> list[dict]:
    out = []
    for f in home.rglob("job.json"):
        try:
            r = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        out.append({"id": r.get("id"), "done": bool(r.get("done")), "delivered": len(r.get("delivered") or [])})
    return out


def scenario_inproc(name: str, rounds: int, out: Path, lo: tuple[float, float], kill_engine: bool) -> dict:
    from meshpool_harness.agent import office_jobs as OJ
    root = out / f"user-{name}"
    root.mkdir(parents=True, exist_ok=True)
    ids = make(OJ, root, name, rounds)
    stop, killed = threading.Event(), []
    t0 = time.time()
    ths = run_all(OJ, ids, timeout=1200)
    ch = threading.Thread(target=chaos_lo, args=(stop, lo, killed), daemon=True)
    ch.start()
    rerun = ""
    if kill_engine:                                  # one deck build's engine dies partway through
        while time.time() - t0 < 600 and not OJ.JOBS[ids[0]].get("pid"):
            time.sleep(0.2)
        time.sleep(random.uniform(15, 30))
        pid = int(OJ.JOBS[ids[0]].get("pid") or 0)
        if pid and alive(pid):
            os.killpg(pid, signal.SIGKILL)
        ths[ids[0]].join(120)
        dead_end = time.time() - t0
        rerun = make(OJ, root, name + "-again", rounds)[0]     # the agent starts the same build again
        ths[rerun] = threading.Thread(target=OJ.run, args=(rerun,), kwargs={"timeout": 1200}, daemon=True)
        ths[rerun].start()
    for t in ths.values():
        t.join(1500)
    stop.set()
    hung = [jid for jid, t in ths.items() if t.is_alive()]
    pids = [int(OJ.JOBS[j].get("pid") or 0) for j in ths]
    rep = {"scenario": name, "seconds": round(time.time() - t0, 1), "lo_killed": len(killed), "hung": hung,
           "jobs": [summary(OJ, j) for j in ths], "leftover": leftovers(pids), "user_folder": sorted(
               p.name for p in root.iterdir())}
    if kill_engine:
        rep["killed_engine_job_ended_after_s"] = round(dead_end, 1)
        rep["rerun"] = rerun
    return rep


def scenario_resume(rounds: int, out: Path, lo: tuple[float, float]) -> dict:
    """Every build's engine is killed (its whole process group, as the system does when memory runs out) once,
    partway through: the runner resumes each from its last finished round. Pass: every job delivers, each was resumed
    once, and no finished round was built again (kept + built = rounds)."""
    from meshpool_harness.agent import office_jobs as OJ
    root = out / "user-resume"
    root.mkdir(parents=True, exist_ok=True)
    ids = make(OJ, root, "resume", rounds)
    stop, killed = threading.Event(), []
    t0 = time.time()
    ths = run_all(OJ, ids, timeout=1200)
    threading.Thread(target=chaos_lo, args=(stop, lo, killed), daemon=True).start()
    from meshpool_harness import checkpoint as CP
    pending = set(ids)
    engine_kills = {}
    while pending and time.time() - t0 < 900:
        for jid in list(pending):
            j = OJ.JOBS[jid]
            pid = int(j.get("pid") or 0)
            if j.get("done"):
                pending.discard(jid)
            elif pid and alive(pid) and CP.summary(j["out"])[0] >= random.randint(1, max(1, rounds - 2)):
                try:
                    os.killpg(pid, signal.SIGKILL)
                    engine_kills[jid] = round(time.time() - t0, 1)
                except OSError:
                    pass
                pending.discard(jid)
        time.sleep(0.5)
    for t in ths.values():
        t.join(1500)
    stop.set()
    jobs = [summary(OJ, j) for j in ids]
    pids = [int(OJ.JOBS[j].get("pid") or 0) for j in ids]
    return {"scenario": "resume", "seconds": round(time.time() - t0, 1), "lo_killed": len(killed),
            "engine_killed_at_s": engine_kills, "hung": [j for j, t in ths.items() if t.is_alive()], "jobs": jobs,
            "pass": all(x["delivered"] and x["resumes"] >= (1 if x["job"] in engine_kills else 0)
                        and x["rounds"] == rounds for x in jobs),
            "leftover": leftovers(pids), "user_folder": sorted(p.name for p in root.iterdir())}


def scenario_dead(rounds: int, out: Path, lo: tuple[float, float]) -> dict:
    """The office server and every engine it started are killed together (the app quit or crashed): a new server
    resumes each build from its last finished round (office_jobs._resume_dead)."""
    root = out / "user-dead"
    root.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    srv = subprocess.Popen([sys.executable, __file__, "--serve", "dead", "--rounds", str(rounds), "--root", str(root)],
                           stdout=subprocess.PIPE, text=True, env=os.environ)
    first = json.loads(srv.stdout.readline())
    home = Path(os.environ["MESHPOOL_HOME"])
    from meshpool_harness import checkpoint as CP
    while time.time() - t0 < 600:                    # until every build has finished two rounds
        recs = [json.loads(f.read_text()) for f in home.rglob("job.json")]
        mine = [r for r in recs if r.get("id") in first["jobs"]]
        if len(mine) == len(first["jobs"]) and all(CP.summary(r["out"])[0] >= 2 for r in mine):
            break
        time.sleep(1)
    os.kill(srv.pid, signal.SIGKILL)
    for r in mine:
        try:
            os.killpg(int(r.get("job_pid") or 0), signal.SIGKILL)
        except OSError:
            pass
    srv.wait()
    killed_at = round(time.time() - t0, 1)
    new = subprocess.run([sys.executable, __file__, "--adopt"], capture_output=True, text=True, env=os.environ,
                         timeout=1800)
    try:
        got = json.loads(new.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        got = {"error": (new.stderr or new.stdout)[-800:]}
    jobs = got.get("jobs") or []
    return {"scenario": "dead", "seconds": round(time.time() - t0, 1), "killed_at_s": killed_at, "adopt": got,
            "pass": len(jobs) == len(first["jobs"]) and all(x["delivered"] and x["rounds_kept"] >= 2
                                                            and x["rounds"] == rounds for x in jobs),
            "leftover": leftovers([]), "user_folder": sorted(p.name for p in root.iterdir())}


def serve(tag: str, rounds: int, root: str) -> None:
    """The office server's part: start the three builds and wait (killed from outside partway through)."""
    from meshpool_harness.agent import office_jobs as OJ
    ids = make(OJ, Path(root), tag, rounds)
    print(json.dumps({"server": os.getpid(), "jobs": ids}), flush=True)
    ths = run_all(OJ, ids, timeout=1200)
    for t in ths.values():
        t.join()


def adopt_and_wait() -> None:
    """A new office server: adopt the builds whose server is gone, wait for them, print what was delivered."""
    from meshpool_harness.agent import office_jobs as OJ
    got = OJ.adopt_orphans()
    t0 = time.time()
    while time.time() - t0 < 1500 and not all(OJ.JOBS[j].get("done") for j in got):
        time.sleep(1)
    print(json.dumps({"adopted": got, "jobs": [summary(OJ, j) for j in got]}), flush=True)


def scenario_server(rounds: int, out: Path, lo: tuple[float, float]) -> dict:
    root = out / "user-server"
    root.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    srv = subprocess.Popen([sys.executable, __file__, "--serve", "server", "--rounds", str(rounds), "--root", str(root)],
                           stdout=subprocess.PIPE, text=True, env=os.environ)
    first = json.loads(srv.stdout.readline())
    stop, killed = threading.Event(), []
    threading.Thread(target=chaos_lo, args=(stop, lo, killed), daemon=True).start()
    time.sleep(random.uniform(25, 40))
    os.kill(srv.pid, signal.SIGKILL)                 # the office server dies mid-build
    srv.wait()
    killed_at = round(time.time() - t0, 1)
    recs = records(Path(os.environ["MESHPOOL_HOME"]))
    new = subprocess.run([sys.executable, __file__, "--adopt"], capture_output=True, text=True, env=os.environ,
                         timeout=1800)
    stop.set()
    try:
        got = json.loads(new.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        got = {"error": (new.stderr or new.stdout)[-800:]}
    return {"scenario": "server", "seconds": round(time.time() - t0, 1), "server_killed_at_s": killed_at,
            "lo_killed": len(killed), "jobs_started": first["jobs"], "records_at_kill": recs, "adopt": got,
            "records_after": records(Path(os.environ["MESHPOOL_HOME"])), "leftover": leftovers([]),
            "user_folder": sorted(p.name for p in root.iterdir())}


def main() -> None:
    global CGROUP
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", default="all")
    ap.add_argument("--rounds", type=int, default=6)
    ap.add_argument("--lo-kill", default="4,9", help="seconds between LibreOffice kills: min,max")
    ap.add_argument("--cgroup", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--serve", default="")
    ap.add_argument("--root", default="")
    ap.add_argument("--adopt", action="store_true")
    a = ap.parse_args()
    if a.serve:
        return serve(a.serve, a.rounds, a.root)
    if a.adopt:
        return adopt_and_wait()
    CGROUP = a.cgroup
    if a.cgroup:
        for ctl in ("cpu", "memory"):
            Path(f"/sys/fs/cgroup/{ctl}/{a.cgroup}/cgroup.procs").write_text(str(os.getpid()))
    out = Path(a.out or tempfile.mkdtemp(prefix="chaos-"))
    out.mkdir(parents=True, exist_ok=True)
    os.environ.update(MESHPOOL_HOME=str(out / "home"), MH_LO_RESIDENT="0", MH_LO_SHARED="0",
                      MH_ALLOW_SYSTEM_SOFFICE="1", OFFICE_MAX_JOBS="3", MH_INCIDENTS=str(out / "incidents.jsonl"),
                      MESHPOOL_BASE_URL="http://127.0.0.1:9/v1", MESHPOOL_API_KEY="none",      # never a model call
                      MH_LO_SHARED_DIR=str(out / "lo"))     # its own shared LibreOffice, not the one this computer uses
    lo = tuple(float(x) for x in a.lo_kill.split(","))
    reps = []
    todo = ["lo", "engine", "server"] if a.scenario == "all" else a.scenario.split(",")
    for s in todo:
        rep = (scenario_server(a.rounds, out, lo) if s == "server" else
               scenario_resume(a.rounds, out, lo) if s == "resume" else
               scenario_dead(a.rounds, out, lo) if s == "dead" else
               scenario_inproc(s, a.rounds, out, lo, kill_engine=(s == "engine")))
        rep["problems"] = problems(rep)
        reps.append(rep)
        print(json.dumps(rep, indent=1), flush=True)
        (out / "chaos.json").write_text(json.dumps(reps, indent=1))
    if any(r["problems"] for r in reps):
        print("FAILED: " + "; ".join(p for r in reps for p in r["problems"]), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
