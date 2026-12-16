"""Deck stress test: the real app, real models, the requests users actually type, measured.

Each case starts a fresh app server (own MESHPOOL_HOME, HOME and work folder), opens a work chat the way the page does
and sends its messages, answering approvals and questions the way a user who says "go ahead" would. It records, per
case: whether exactly the deliverable asked for landed in the folder (and nothing else), the time to the file, the
turn's own time, lost or failed office jobs, LibreOffice crashes and every other incident the app logged, errors shown
in the chat, and the final answer. Cases cover simple and vague asks, a company deck, the Ferrari board paper of the
Dec 2026 log, Arabic, attached data, one slide, a long deck, a follow-up edit, two decks at once in one app, Stop in
the middle, a damaged input file, and a low-memory laptop (MH_LOW_MEMORY=1, two CPU cores).

    python3 testkit/deck_stress.py --out DIR [--only a,b] [--parallel 2] [--model deepseek-v4.1-flash] [--budget 20]

The key is the literal "proxy-injected" (a network proxy supplies the real one). Spend comes from the gateway header.
"""
from __future__ import annotations

import argparse
import concurrent.futures as CF
import json
import os
import re
import shutil
import sys
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "testkit"))
import deck_matrix as DM

FERRARI = ("Should Ferrari acquire Pirelli? A board paper for Ferrari's CEO, at most 15 pages. Page one answers: acquire, "
           "partner or walk away, and why. Cover the strategic case, the effect on valuation and margins, the customer "
           "question (Pirelli supplies Ferrari's competitors), the path to control, price and financing, and real "
           "comparables. Every number tied to a dated source.")

CASES = [
    {"name": "simple", "messages": ["Make a 5-slide presentation about the history of coffee."]},
    {"name": "vague", "messages": ["can u make me some slides for my team meeting about our Q3 priorities"]},
    {"name": "company", "messages": ["Deck on Autodesk for our investment committee: should we own the stock?"]},
    {"name": "ferrari", "messages": [FERRARI], "limit": 3600},
    {"name": "arabic", "messages": ["اعمل عرض تقديمي من ٦ شرائح عن مستقبل الطاقة الشمسية في مصر"]},
    {"name": "data", "messages": ["Turn sales.xlsx into a 6-slide board update on how the year went."], "files": ["sales"]},
    {"name": "one-slide", "messages": ["One slide that shows TAM, SAM and SOM for EV charging in Europe."],
     "slides": 1, "max_seconds": 600},
    # common words that are also tickers or company names ("pool", "block", "match"): a market brief, not a company
    {"name": "one-slide-common-words", "messages": ["One slide sizing the market for public swimming pool maintenance in "
                                                    "Europe: TAM, SAM and SOM, with the block of assumptions underneath."],
     "slides": 1, "max_seconds": 600},
    # a fix asked after the deck exists stays in that deck: one file, not a new copy per fix
    {"name": "one-slide-fix", "messages": ["One slide with TAM, SAM and SOM for solar panels in Egypt.",
                                           "The text overlaps on the right side, fix it."], "slides": 1},
    {"name": "long", "messages": ["Make a 20-slide training deck for new analysts on how to build a DCF."], "limit": 3600},
    {"name": "follow-up", "messages": ["Make a 5-slide deck on remote work best practices for managers.",
                                       "Make slide 2 shorter and add a slide with a simple timeline for rollout."]},
    {"name": "damaged-input", "messages": ["Use notes.docx to make a 4-slide summary deck."], "files": ["broken_docx"]},
    {"name": "stop-restart", "messages": ["Make a 6-slide deck on supply chain risk in electronics."], "stop_after": 90,
     "then": "OK, build it again please, same request."},
    {"name": "two-at-once", "parallel_chats": ["Make a 5-slide deck about the history of tea.",
                                               "Make a 5-slide deck about the history of chocolate."]},
    {"name": "lowmem", "messages": ["Make a 6-slide pitch deck for a new budgeting app for students."], "lowmem": True},
    # faults: the office tools server killed mid-build (the build must be adopted, not lost), and LibreOffice killed
    # again and again while the deck renders (each conversion must recover)
    {"name": "kill-server", "messages": ["Make a 5-slide deck on how cities can cut traffic congestion."],
     "inject": "server", "inject_at": [75]},
    {"name": "kill-soffice", "messages": ["Make a 5-slide deck on the basics of personal investing."],
     "inject": "soffice", "inject_at": list(range(60, 1500, 40))},
]


def _ours(home: Path):
    """This run's processes: those whose environment names its MESHPOOL_HOME."""
    import psutil
    for pr in psutil.process_iter(["pid", "cmdline"]):
        try:
            if pr.environ().get("MESHPOOL_HOME") == str(home):
                yield pr
        except Exception:  # noqa: BLE001, S112 - gone or not ours to read
            continue


def inject(kind: str, at: list, home: Path, stop: threading.Event, log: list) -> None:
    import signal
    t0 = time.time()
    for when in at:
        if stop.wait(max(0.0, t0 + when - time.time())):
            return
        for pr in _ours(home):
            argv = pr.info.get("cmdline") or []
            cmd = " ".join(argv)
            prog = os.path.basename(argv[0]) if argv else ""
            # LibreOffice itself, by its program name: matching "soffice" anywhere in the command line also hit the
            # deck build job (its arguments name soffice), so the job was killed every 40 seconds instead
            hit = ("office_mcp_server" in cmd) if kind == "server" else prog.startswith(("soffice", "oosplash"))
            if hit:
                try:
                    pr.send_signal(signal.SIGKILL)
                    log.append({"t": round(time.time() - t0), "killed": cmd[:160]})
                except Exception:  # noqa: BLE001, S110
                    pass

OFFICE = (".pptx", ".xlsx", ".docx", ".pdf")


class App(DM.App):
    """deck_matrix's app, with extra environment and an optional CPU limit (a small laptop: two cores)."""

    def __init__(self, root: Path, python: str, config: str, extra_env: dict | None = None, cores: str = ""):
        import re
        import socket
        import subprocess
        import urllib.request
        self.root = root
        self.home, self.fakehome = root / "home", root / "fakehome"
        for d in (self.home, self.fakehome):
            d.mkdir(parents=True, exist_ok=True)
        (self.home / "meshpool.config").write_text(config)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        env = {k: v for k, v in os.environ.items()
               if not re.match(r"^(CLAUDE_|ANTHROPIC_|OPENAI_|CODEX_|AWS_|GH_|GITHUB_|GOOGLE_|AZURE_|GEMINI_)", k)}
        env.update(HOME=str(self.fakehome), MESHPOOL_HOME=str(self.home), MH_BROWSER_HEADLESS="1",
                   MESHPOOL_PRINT_LAUNCH_URL="1", PYTHONPYCACHEPREFIX=str(root.parent / ".pycache"), **(extra_env or {}))
        self.log = open(root / "app.log", "w")  # noqa: SIM115 - closed in close()
        pre = ["taskset", "-c", cores] if cores and shutil.which("taskset") else []
        self.p = subprocess.Popen(pre + [python, "-m", "meshpool_harness", "ui", "--port", str(self.port), "--no-browser"],
                                  cwd=str(DM.a_app()), env=env, stdout=self.log, stderr=subprocess.STDOUT,
                                  start_new_session=True)
        self.base = f"http://127.0.0.1:{self.port}"
        end, page = time.time() + 120, ""
        while time.time() < end:
            try:
                k = re.search(r"\?k=([\w-]+)", (root / "app.log").read_text(errors="replace")).group(1)
                with urllib.request.urlopen(f"{self.base}/?k={k}", timeout=3) as r:
                    page = r.read().decode("utf-8", "replace")
                    break
            except Exception:  # noqa: BLE001
                if self.p.poll() is not None:
                    break
                time.sleep(1)
        m = re.search(r'token: "([^"]+)"', page)
        if not m:
            self.close()
            raise RuntimeError(f"the app did not start (see {root / 'app.log'})")
        self.tok = m.group(1)


def make_files(work: Path, kinds: list[str]) -> None:
    for k in kinds:
        if k == "sales":
            import openpyxl
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Sales"
            ws.append(["Month", "Revenue ($k)", "Plan ($k)", "New customers", "Churned"])
            import random
            random.seed(7)
            for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]):
                ws.append([m, 410 + i * 22 + random.randint(-30, 30), 420 + i * 25, 30 + random.randint(-8, 12),
                           6 + random.randint(-3, 4)])
            wb.save(work / "sales.xlsx")
        elif k == "sales_csv":
            import random
            random.seed(11)
            rows = ["month,region,sales"] + [f"2025-{m:02d},{r},{900 + m * 15 * (i + 1) + random.randint(-40, 40)}"
                                             for m in range(1, 13) for i, r in enumerate(("North", "South", "East"))]
            (work / "sales.csv").write_text("\n".join(rows) + "\n")
        elif k == "broken_docx":
            (work / "notes.docx").write_bytes(b"PK\x03\x04 this is not really a word file" * 20)


def snapshot(work: Path) -> set[str]:
    return {str(p.relative_to(work)) for p in work.rglob("*") if p.is_file()}


def incidents(home: Path) -> list[dict]:
    out = []
    for p in home.rglob("incidents*.jsonl"):
        for ln in p.read_text(errors="replace").splitlines():
            try:
                out.append(json.loads(ln))
            except ValueError:
                pass
    return out


def jobs(home: Path, work: Path) -> list[dict]:
    out = []
    for base in (home, work):
        for p in base.rglob("job.json"):
            try:
                j = json.loads(p.read_text())
                out.append({k: j.get(k) for k in ("id", "engine", "state", "status", "error", "started", "ended",
                                                  "not_delivered", "delivered", "minutes", "result") if k in j})
            except (OSError, ValueError):
                pass
    return out


def summarize_turn(app, sid: str, n0: int) -> dict:
    v = app.api(f"/api/agent/{sid}?since=0")
    evs = [e for e in (v.get("events") or []) if e.get("i", 0) >= n0]
    return {
        "tools": [e.get("name") for e in evs if e.get("type") == "tool_start"],
        "errors": [str(e.get("text") or "")[:400] for e in evs if e.get("type") == "error"],
        "assistant": [str(e.get("text") or "")[:20000] for e in evs if e.get("type") == "assistant" and e.get("text")],
        "statuses": [str(e.get("text") or "")[:200] for e in evs if e.get("type") == "status"][-30:],
        "usage": v.get("usage"),
    }


def send_and_wait(app, sid: str, msg: str, limit: float, rec: dict, work: Path, stop_after: float | None = None):
    cur = app.api(f"/api/agent/{sid}?since=0")
    n0 = cur.get("total") or len(cur.get("events") or [])
    t0 = time.time()
    app.api(f"/api/agent/{sid}/send", {"text": msg, "since": 10**9})
    turn = {"text": msg, "first_office_file_s": None}
    if stop_after:
        time.sleep(stop_after)
        app.api(f"/api/agent/{sid}/stop", {})
        turn["stopped_at_s"] = stop_after
        limit = 120
    sub = {"approvals": [], "questions": [], "timed_out": False, "first_pptx_s": None}
    DM.wait_turn(app, sid, n0, limit, sub, grace=0, watch=[str(work)])
    turn.update(seconds=round(time.time() - t0, 1), timed_out=sub["timed_out"], first_pptx_s=sub["first_pptx_s"],
                approvals=sub["approvals"], questions=sub["questions"], **summarize_turn(app, sid, n0))
    rec["turns"].append(turn)
    return turn


def run_case(case: dict, out: Path, a, guard: dict) -> dict:
    root = out / "runs" / case["name"]
    shutil.rmtree(root, ignore_errors=True)
    work = root / "work"
    work.mkdir(parents=True)
    make_files(work, case.get("files", []))
    rec = {"name": case["name"], "turns": [], "model": a.model, "want_slides": case.get("slides"),
           "max_seconds": case.get("max_seconds")}
    if guard.get("stop"):
        rec["skipped"] = guard["stop"]
        return rec
    before = snapshot(work)
    t_start = time.time()
    lowmem = case.get("lowmem")
    app = App(root, a.python, a.config, extra_env={"MH_LOW_MEMORY": "1"} if lowmem else None,
              cores="0,1" if lowmem else "")
    try:
        limit = case.get("limit", a.limit)
        chats = case.get("parallel_chats")
        if chats:
            sids = []
            for i, msg in enumerate(chats):
                w = work / f"chat{i + 1}"
                w.mkdir()
                v = app.api("/api/agent", {"workdir": str(w), "harness": "meshpool-auto", "kind": "cowork", "mode": "auto",
                                           "task": msg})
                sids.append((v.get("id"), w, msg))
            res = {}

            def go(sid, w, msg):
                sub = {"turns": []}
                send_and_wait(app, sid, msg, limit, sub, w)
                res[sid] = sub["turns"][0]
            ths = [threading.Thread(target=go, args=x) for x in sids if x[0]]
            [t.start() for t in ths]
            [t.join() for t in ths]
            rec["turns"] = [res.get(s) for s, _, _ in sids]
        else:
            v = app.api("/api/agent", {"workdir": str(work), "harness": "meshpool-auto", "kind": "cowork", "mode": "auto",
                                       "task": case["messages"][0]})
            if "id" not in v:
                rec["create_error"] = v
                return rec
            sid = v["id"]
            rec.update(session=sid, chat_model=v.get("model"), harness=(v.get("harness") or {}).get("id"))
            stop_inj, inj_log = threading.Event(), []
            if case.get("inject"):
                threading.Thread(target=inject, args=(case["inject"], case["inject_at"], app.home, stop_inj, inj_log),
                                 daemon=True).start()
            for i, msg in enumerate(case["messages"]):
                send_and_wait(app, sid, msg, limit, rec, work, stop_after=case.get("stop_after") if i == 0 else None)
            stop_inj.set()
            rec["injected"] = inj_log
            if case.get("then"):
                send_and_wait(app, sid, case["then"], limit, rec, work)
        rec["seconds_total"] = round(time.time() - t_start, 1)
        after = snapshot(work)
        new = sorted(after - before)
        rec["new_visible_files"] = [f for f in new if not any(part.startswith(".") for part in Path(f).parts)]
        rec["deliverables"] = [f for f in rec["new_visible_files"] if f.lower().endswith(OFFICE)]
        rec["decks"] = DM.find_decks([work], t_start)
        rec["decks"] = [d for d in rec["decks"] if "/." not in d["path"].replace(str(work), "")]
        rec["incidents"] = [{k: i.get(k) for k in ("component", "code", "step", "msg", "recovered", "action")}
                            for i in incidents(app.home)]
        rec["jobs"] = jobs(app.home, work)
    except Exception as e:  # noqa: BLE001
        rec["harness_error"] = f"{type(e).__name__}: {e}"
    finally:
        app.close()
    return rec


def verdict(r: dict) -> tuple[str, list[str]]:
    """PASS only when every turn ended in time, without an error, with the decks expected and nothing stray."""
    why = []
    if r.get("skipped") or r.get("create_error") or r.get("harness_error"):
        return "NOT RUN", [str(r.get("skipped") or r.get("create_error") or r.get("harness_error"))[:200]]
    turns = [t for t in r.get("turns") or [] if t]
    for t in turns:
        if t.get("timed_out"):
            why.append(f"turn timed out after {t['seconds']:.0f} s")
        for e in t.get("errors") or []:
            why.append("error shown: " + e[:160])
    want = 2 if r["name"] == "two-at-once" else 0 if r["name"] == "damaged-input" else 1
    decks = r.get("decks") or []
    if r["name"] == "damaged-input":            # the file is not a Word file: no deck, and the reply says it cannot be read
        said = " ".join(" ".join(t.get("assistant") or []) for t in turns).lower()
        if decks:
            why.append(f"{len(decks)} deck(s) made from an unreadable file")
        if not re.search(r"can(?:'|no)t be (?:opened|read)|isn't a (?:real|valid)|not a (?:real|valid)|damaged|corrupt",
                         said):
            why.append("the reply does not say the file cannot be read")
    elif len(decks) < want:
        why.append(f"{len(decks)} deck(s) in the folder, {want} expected")
    extra = [f for f in r.get("new_visible_files") or [] if not f.lower().endswith(".pptx")]
    if extra:
        why.append(f"{len(extra)} other file(s) left in the folder: {extra[:6]}")
    if len([d for d in decks]) > want and r["name"] not in ("follow-up", "stop-restart"):
        why.append(f"{len(decks)} decks for {want} asked")
    for d in decks:
        if not isinstance(d.get("slides"), int) or d["slides"] < 1:
            why.append(f"deck unreadable: {d.get('slides')}")
        elif r.get("want_slides") and d["slides"] != r["want_slides"]:
            why.append(f"{d['slides']} slides for {r['want_slides']} asked")
    if r.get("max_seconds") and turns and turns[0].get("seconds", 0) > r["max_seconds"]:
        why.append(f"first turn took {turns[0]['seconds']:.0f} s (at most {r['max_seconds']} s)")
    bad = [i for i in r.get("incidents") or [] if i.get("recovered") is not True]    # the goal is zero engine failures
    if bad:
        why.append("unrecovered incidents: " + "; ".join(f"{i['component']}/{i['code']}" for i in bad[:6]))
    lost = [j for j in r.get("jobs") or [] if str(j.get("state") or j.get("status")) in ("lost", "failed", "error")]
    if lost:
        why.append(f"{len(lost)} office job(s) lost or failed")
    return ("PASS" if not why else "FAIL"), why


def report(recs: list[dict]) -> str:
    rows = ["| case | verdict | seconds | first deck (s) | decks (slides) | other files | jobs | incidents | why |",
            "|---|---|---|---|---|---|---|---|---|"]
    for r in recs:
        v, why = verdict(r)
        turns = [t for t in r.get("turns") or [] if t]
        first = next((t.get("first_pptx_s") for t in turns if t.get("first_pptx_s")), None)
        decks = ", ".join(str(d.get("slides")) for d in r.get("decks") or []) or "-"
        other = len([f for f in r.get("new_visible_files") or [] if not f.lower().endswith(".pptx")])
        inc = len(r.get("incidents") or [])
        rows.append(f"| {r['name']} | {v} | {r.get('seconds_total', 0):.0f} | {first or '-'} | {decks} | {other} | "
                    f"{len(r.get('jobs') or [])} | {inc} | {'; '.join(why)[:400]} |")
    return "\n".join(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--base-url", default="https://llm.meshpool.ai/v1")
    ap.add_argument("--model", default="deepseek-v4.1-flash")
    ap.add_argument("--limit", type=float, default=1800, help="seconds a turn may take before it counts as timed out")
    ap.add_argument("--budget", type=float, default=20)
    ap.add_argument("--parallel", type=int, default=2)
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    os.environ["DECK_MATRIX_APP"] = str(DM.APP)
    os.environ.setdefault("MH_ALLOW_SYSTEM_SOFFICE", "1")
    a.config = f"MESHPOOL_BASE_URL={a.base_url}\nMESHPOOL_API_KEY=proxy-injected\nMH_MODEL={a.model}\n"
    todo = [c for c in CASES if not a.only or c["name"] in a.only.split(",")]
    s0 = DM.spend(a.base_url, a.model)
    print(f"spend at start: {s0}", flush=True)
    guard, lock = {}, threading.Lock()

    def one(c):
        with lock:
            s = DM.spend(a.base_url, a.model)
            if s is not None and s0 is not None and s - s0 > a.budget:
                guard["stop"] = f"budget: spent {s - s0:.2f} USD"
        t = time.time()
        rec = run_case(c, out, a, guard)
        rec["spend_after"] = DM.spend(a.base_url, a.model)
        (out / "raw").mkdir(exist_ok=True)
        (out / "raw" / f"{c['name']}.json").write_text(json.dumps(rec, indent=1, default=str, ensure_ascii=False))
        v, why = verdict(rec)
        print(f"{c['name']}: {v} {time.time() - t:.0f}s {why[:3]}", flush=True)
        return rec

    with CF.ThreadPoolExecutor(a.parallel) as ex:
        list(ex.map(one, todo))
    recs = [json.loads((out / "raw" / f"{c['name']}.json").read_text()) for c in CASES
            if (out / "raw" / f"{c['name']}.json").exists()]
    (out / "report.md").write_text(report(recs) + "\n")
    print(report(recs))
    print(f"spend at end (may lag): {DM.spend(a.base_url, a.model)} (start {s0})")


if __name__ == "__main__":
    main()
