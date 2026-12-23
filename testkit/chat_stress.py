"""Several chats at once, each using all four engines, through the app's own job runner and office server code,
on a weak laptop's limits, while things break.

    python testkit/chat_stress.py [--chats 5] [--rounds 4] [--cgroup weak] [--out DIR] [--no-chaos]

Each chat has its own folder and starts, at the same time as the others:
  slides  a deck build (testkit/chaos_job.py deck: render, check with LibreOffice drawing every slide, slide pictures)
  sheets  a DCF build (chaos_job.py dcf: engines/sheets/scanned.build_dcf, recalculated in LibreOffice)
  data    an analysis (chaos_job.py data: pandas and matplotlib charts)
  docs    make_document (a long Word report) then convert_document to PDF, through office_mcp_server itself
The engine jobs run through office_jobs.start/run, as make_deck/make_spreadsheet/analyze_data start them, and stand in
for their model calls in the job's pulse. No model is called.

Chaos (unless --no-chaos): LibreOffice is killed every few seconds; one engine job of every chat is killed partway
through (the runner must resume it from its last round); one engine job in the whole run waits forever on a model call
(the runner's watch must end and resume it, well before the job's time limit).

Pass: every engine job delivered its file into its own chat's folder and no other, every document and PDF landed, each
killed job was resumed and none of its finished rounds was built again, the stuck job was ended by the watch and
resumed, each job left a trace with its model calls, a background job's end left a notice, no job thread outlived the
run, and no engine or LibreOffice process was left behind."""
from __future__ import annotations

import argparse
import json
import os
import random
import signal
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE.parent / "app"
sys.path.insert(0, str(APP))
sys.path.insert(0, str(HERE))
os.environ.setdefault("MH_ALLOW_SYSTEM_SOFFICE", "1")
os.environ.setdefault("OFFICE_CALL_HANG_S", "90")      # the stuck call is ended after 90 awake seconds, not 15 min

import engine_chaos as EC  # noqa: E402

ENGINES = (("slides", "deck", "Board_update.pptx"), ("sheets", "dcf", "Oriental_Weavers_DCF.xlsx"),
           ("data", "data", "sales_trend.png"))
DOC_MD = "# Quarterly review\n\n" + "\n\n".join(
    f"## Section {k + 1}\n\n" + "Revenue grew on volume and price; margins held as input costs eased. " * 8
    + "\n\n| Region | Sales | Growth |\n|---|---|---|\n| North | 1,240 | 4.1% |\n| South | 980 | 2.7% |"
    for k in range(10))


def doc_work(O, root: Path, res: dict) -> None:
    O._CALL.project = str(root)
    t0 = time.time()
    try:
        text, failed = O.make_document(DOC_MD, filename="Quarterly_review.docx", title="Quarterly review")
        res["make"] = {"failed": bool(failed), "s": round(time.time() - t0, 1), "text": str(text)[:200]}
        t1 = time.time()
        text, failed = O.convert_document(str(root / "Quarterly_review.docx"), "pdf")
        res["convert"] = {"failed": bool(failed), "s": round(time.time() - t1, 1), "text": str(text)[:200]}
    except Exception as e:  # noqa: BLE001 - the failure is the finding
        res["error"] = f"{type(e).__name__}: {e}"[:400]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chats", type=int, default=5)
    ap.add_argument("--rounds", type=int, default=4)
    ap.add_argument("--cgroup", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--lo-kill", default="6,12")
    ap.add_argument("--no-chaos", action="store_true")
    a = ap.parse_args()
    if a.cgroup:
        EC.CGROUP = a.cgroup
        for ctl in ("cpu", "memory"):
            Path(f"/sys/fs/cgroup/{ctl}/{a.cgroup}/tasks").write_text(str(os.getpid()))
    out = Path(a.out or tempfile.mkdtemp(prefix="chat-stress-"))
    os.environ.update(MESHPOOL_HOME=str(out / "home"), MESHPOOL_BASE_URL="http://127.0.0.1:9/v1",
                      MESHPOOL_API_KEY="none",                     # never a model call
                      MH_LO_SHARED_DIR=str(out / "lo"))            # its own shared LibreOffice: it is stopped at the end
    os.chdir(str(APP))
    from meshpool_harness import heartbeat as HB
    from meshpool_harness import job_notices as JN
    from meshpool_harness.agent import office_jobs as OJ
    from meshpool_harness.agent import office_mcp_server as O
    OJ.note_parent()

    chats = [f"stress-chat-{k}" for k in range(a.chats)]
    roots = {c: out / "users" / c for c in chats}
    for r in roots.values():
        r.mkdir(parents=True, exist_ok=True)
    jobs, docs = {}, {}
    hang_job = ""
    for k, c in enumerate(chats):
        for engine, kind, final in ENGINES:
            jid = OJ.new_job(engine, f"{kind} for {c}", [], roots[c], scope=c)
            j = OJ.JOBS[jid]
            j["cmd"] = [sys.executable, "-P", str(HERE / "chaos_job.py"), kind, str(j["out"]), str(a.rounds)]
            j["bg"] = True                         # its caller is gone: its end must leave a notice
            if not a.no_chaos and not hang_job and kind == "deck":
                j["env_extra"] = {"CHAOS_HANG_ROUND": "1"}
                hang_job = jid
            jobs[jid] = (c, engine, kind, final)
    t0 = time.time()
    ths = {jid: threading.Thread(target=OJ.run, args=(jid,), kwargs={"timeout": 1500}, daemon=True) for jid in jobs}
    for t in ths.values():
        t.start()
    for c in chats:
        docs[c] = {}
        t = threading.Thread(target=doc_work, args=(O, roots[c], docs[c]), daemon=True)
        ths["doc-" + c] = t
        t.start()
    stop, lo_killed = threading.Event(), []
    if not a.no_chaos:
        lo = tuple(float(x) for x in a.lo_kill.split(","))
        threading.Thread(target=EC.chaos_lo, args=(stop, lo, lo_killed), daemon=True).start()
    from meshpool_harness import checkpoint as CP
    to_kill = {} if a.no_chaos else {c: random.choice([j for j, v in jobs.items() if v[0] == c and j != hang_job])
                                     for c in chats}
    killed = {}
    while time.time() - t0 < 1800 and any(t.is_alive() for t in ths.values()):
        for c, jid in list(to_kill.items()):
            j = OJ.JOBS[jid]
            pid = int(j.get("pid") or 0)
            if j.get("done"):
                to_kill.pop(c)
            elif pid and EC.alive(pid) and CP.summary(j["out"])[0] >= max(1, a.rounds // 2):
                try:
                    os.killpg(pid, signal.SIGKILL)
                    killed[jid] = round(time.time() - t0, 1)
                except OSError:
                    pass
                to_kill.pop(c)
        time.sleep(0.5)
    for t in ths.values():
        t.join(60)
    stop.set()
    seconds = round(time.time() - t0, 1)

    rows, problems = [], []
    for jid, (c, engine, kind, final) in jobs.items():
        s = EC.summary(OJ, jid)
        j = OJ.JOBS[jid]
        trace = (Path(j["out"]) / HB.TRACE)
        tr = trace.read_text(encoding="utf-8") if trace.is_file() else ""
        s.update(chat=c, engine=engine, calls=tr.count('"kind": "call"'), hung_seen='"kind": "hung"' in tr,
                 killed=jid in killed)
        rows.append(s)
        if final not in s["delivered"] or not (roots[c] / final).is_file():
            problems.append(f"{jid} ({c} {kind}) did not deliver {final}: {s['stderr'] or s['status']}")
        if s["rounds"] != a.rounds or s["rounds_ok"] != a.rounds:
            problems.append(f"{jid} ({c} {kind}) rounds {s['rounds_ok']}/{s['rounds']} of {a.rounds}: "
                            f"{s['round_errors'][:2]}")
        if jid in killed and s["resumes"] < 1:
            problems.append(f"{jid} ({c} {kind}) was killed but not resumed")
        if jid == hang_job and not (s["hung_seen"] and s["resumes"] >= 1):
            problems.append(f"{jid} (the stuck job) was not ended by the watch and resumed")
        if not s["calls"]:
            problems.append(f"{jid} ({c} {kind}) left no model calls in its trace")
        if not any(r.get("jid") == jid for r in JN.pending(c)):
            problems.append(f"{jid} ({c} {kind}) left no notice")
    for c in chats:
        d = docs[c]
        if d.get("error") or (d.get("make") or {}).get("failed") or (d.get("convert") or {}).get("failed"):
            problems.append(f"{c} document: {d}")
        for name in ("Quarterly_review.docx", "Quarterly_review.pdf"):
            if not (roots[c] / name).is_file():
                problems.append(f"{c} has no {name}")
        others = {f for f in os.listdir(roots[c])} - {"Quarterly_review.docx", "Quarterly_review.pdf"} \
            - {v[3] for v in jobs.values()}
        stray = [f for f in others if not f.startswith(".") and f.split(".")[-1] in ("pptx", "xlsx", "png", "docx")]
        if stray:
            problems.append(f"{c} folder has files of another build: {stray}")
    alive_threads = [k for k, t in ths.items() if t.is_alive()]
    if alive_threads:
        problems.append(f"still running after the run: {alive_threads}")
    from meshpool_harness import lo_session, lo_shared      # the app quitting: its kept LibreOffice ends with it
    lo_session.close_all()
    lo_shared.stop()
    left = EC.leftovers([int(OJ.JOBS[j].get("pid") or 0) for j in jobs])
    if left["engines"] or left["soffice"]:
        problems.append(f"left behind: {left}")
    rep = {"chats": a.chats, "rounds": a.rounds, "seconds": seconds, "lo_killed": len(lo_killed),
           "engines_killed": killed, "stuck_job": hang_job, "docs": docs, "jobs": rows, "leftover": left,
           "problems": problems, "pass": not problems}
    (out / "chat_stress.json").write_text(json.dumps(rep, indent=1))
    print(json.dumps({k: rep[k] for k in ("chats", "seconds", "lo_killed", "engines_killed", "stuck_job", "pass",
                                          "problems")}, indent=1))
    print(f"report: {out / 'chat_stress.json'}")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
