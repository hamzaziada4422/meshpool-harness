"""One finance case in the real app, as a person would do it: a new chat with the case's files, its messages one after
another, and everything that came out in one folder.

    . testkit/swarm_env.sh
    python testkit/finance_case.py CASE_DIR --port 20400 --out DIR            an agent is the model: it answers with
                                                                              testkit/agent_model.py next DIR/model
    python testkit/finance_case.py CASE_DIR --port 20400 --out DIR --model-url http://127.0.0.1:8911/v1 --model-name mock

CASE_DIR/case.json: {"id": "...", "area": "...", "messages": [{"text": "...", "files": ["brief.docx"]}, ...]}, the files in
CASE_DIR/files. A message with "when": "running" (or "while_running": true) is sent while the one before it is still worked on ("after": seconds,
20 if not given). "answers": ["..."] are used in turn when the app asks something; then "Use your best judgement and go on."
Other keys (the hidden key of a case, for one) are never read here and never reach the app.

Start it as it is, not through heavy.sh: a run can wait for hours, and it takes one of the shared places itself to draw the pages.
DIR must be new. turns/N/ holds the files as they were after message N. In it at the end: result.json (time, calls by purpose, files, what failed), reply.md, events.json, files/
(what the app made or changed), pages/FILE/*.png (each page at full size), app.log, model/ (requests and answers) and home/.
The app gets its own home and data folders and an environment from testkit/no_paid_calls.sh, whatever shell this starts in.
"model" is "agent" when an agent answered: that is a test of the app and never a live result.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
R = HERE.parent
sys.path.insert(0, str(HERE))
import agent_model as AM
from ui_token import token

GO_ON = "Use your best judgement and go on."
QUIET = 6                                # seconds without a call after the last turn: the side calls are over too
SHOWN = (".docx", ".pptx", ".xlsx", ".xlsm", ".pdf")
OPEN = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def get(url, body=None, head=None, timeout=300):
    req = urllib.request.Request(url, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json", **(head or {})})
    with OPEN.open(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def clean_env() -> dict:
    """The environment of the app: this one after testkit/no_paid_calls.sh, so that no key and no way out is left in it."""
    out = subprocess.run(["bash", "-c", '. "$0" && env -0', str(HERE / "no_paid_calls.sh")], capture_output=True, check=True).stdout
    return dict(x.split("=", 1) for x in out.decode("utf-8", "surrogateescape").split("\0") if "=" in x)


def start_app(home: Path, port: int, url: str, extra: dict, log: Path):
    (home / "user").mkdir(parents=True)
    (home / "meshpool.config").write_text(f"MESHPOOL_BASE_URL={url}\nMESHPOOL_API_KEY=test-key-1234\n")
    env = {**clean_env(), "MESHPOOL_HOME": str(home), "HOME": str(home / "user"), "MH_UI_OPEN_PAGE": "1", "MESHPOOL_PRINT_LAUNCH_URL": "1",
           "MH_BROWSER_HEADLESS": "1", "MH_LEARN": "0", "MH_ALLOW_SYSTEM_SOFFICE": "1", "MH_FETCH_LOGOS": "0", **extra}
    with open(log, "w") as f:
        app = subprocess.Popen([sys.executable, "-m", "meshpool_harness", "ui", "--port", str(port), "--no-browser"], cwd=str(R / "app"),
                               env=env, stdout=f, stderr=subprocess.STDOUT)
    for _ in range(240):
        got = re.search(r"http://127\.0\.0\.1:(\d+)/", log.read_text(errors="replace"))
        if got:                                              # the app takes the next free port when this one is taken
            base = f"http://127.0.0.1:{got[1]}"
            try:
                OPEN.open(base + "/", timeout=2).close()
                return app, base
            except OSError:
                pass
        if app.poll() is not None:
            break
        time.sleep(0.5)
    app.kill()
    raise SystemExit("The app did not start:\n" + log.read_text(errors="replace")[-2000:])


class Chat:
    def __init__(self, base: str, case: dict, folder: Path, out: Path, limit: float):
        self.base, self.head, self.case, self.folder = base, {"X-Meshpool-Token": token(base)}, case, folder
        self.out, self.limit, self.answers, self.done, self.notes = out, limit, list(case.get("answers") or []), set(), []
        self.sid = self.call("/api/agent", {"workdir": "", "project_id": "", "harness": "meshpool-auto", "task": case["messages"][0]["text"]})["id"]

    def call(self, p, body=None):
        return get(self.base + p, body, self.head)

    def send(self, m: dict) -> None:
        files = [{"name": Path(f).name, "data": base64.b64encode((self.folder / f).read_bytes()).decode()} for f in m.get("files") or []]
        self.call(f"/api/agent/{self.sid}/send", {"text": m["text"], "since": 10 ** 9, **({"files": files} if files else {})})

    def look(self, since: int = 0) -> dict:
        """The chat as it is, after answering what it asks the person."""
        v = self.call(f"/api/agent/{self.sid}?since={since}")
        for e in v["events"]:
            if e["type"] == "approval" and e.get("id") in v["open"]["approvals"] and e["id"] not in self.done:
                self.done.add(e["id"])
                self.notes.append({"asked to allow": {k: e[k] for k in e if k not in ("i", "t", "id")}})
                self.call(f"/api/agent/{self.sid}/answer", {"id": e["id"], "decision": "yes"})
        q = v["open"]["question"]
        if q and q not in self.done:
            self.done.add(q)
            asked = next((e for e in v["events"] if e["type"] == "question" and e.get("id") == q), {})
            say = self.answers.pop(0) if self.answers else GO_ON
            self.notes.append({"asked": asked.get("questions"), "answered": say})
            self.call(f"/api/agent/{self.sid}/reply", {"question_id": q, "answers": say})
        return v

    def turn(self, m: dict, during: list) -> dict:
        """Sends one message and waits for the end of its turn. during: the messages the person sends meanwhile."""
        seen, t0, end = self.look(10 ** 9)["total"], time.time(), time.time() + self.limit
        self.send(m)
        later = [(t0 + float(x.get("after", 20)), x) for x in during]
        time.sleep(0.5)
        first = None
        while True:
            v = self.look(seen)
            if first is None and any(e["type"] in ("text_delta", "assistant") and str(e.get("text") or "").strip() for e in v["events"]):
                first = round(time.time() - t0, 1)
            while later and (time.time() >= later[0][0] or v["state"] in ("idle", "error")):
                self.send(later.pop(0)[1])
                time.sleep(0.5)
                v = self.look(seen)
            if v["state"] in ("idle", "error") and not later:
                break
            if time.time() > end:
                self.call(f"/api/agent/{self.sid}/stop", {})
                break
            time.sleep(0.5)
        if v["state"] == "idle":                             # what stands under the reply comes a moment after it
            time.sleep(2)
            v = {**self.look(seen), "state": v["state"]}
        evs = v["events"]
        under = [str(e.get("summary") or e["text"]) for e in evs if e["type"] in ("receipt", "checks_line") and e.get("text")]
        again = [i for i, e in enumerate(evs) if e["type"] == "reply_superseded"]           # the app had the answer written again
        evs = evs[again[-1] + 1:] if again else evs
        said = [str(e.get("text") or "").strip() for e in evs if e["type"] == "assistant" and not e.get("has_tools")]
        trimmed = [str(e.get("text") or "") for e in evs if e["type"] == "reply_trim"]     # the reply as the page shows it at the end
        said = said[:-1] + trimmed[-1:] if trimmed else said
        return {"text": m["text"], "sent_meanwhile": [x["text"] for x in during], "seconds": round(time.time() - t0, 1), "first_words": first,
                "state": "stopped by the runner" if v["state"] not in ("idle", "error") else v["state"], "reply": "\n\n".join(x for x in said if x),
                "under_the_reply": under, "sent_back_by_the_app": len(again),
                "notices": [str(e["text"])[:600] for e in v["events"] if e["type"] in ("error", "notice", "status_note", "steps_failed", "interrupted") and e.get("text")],
                "tools": [e.get("name") for e in v["events"] if e["type"] == "tool_start"]}


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def collect(work: Path, given: dict, out: Path) -> list[dict]:
    rows = []
    for p in sorted(work.rglob("*")):
        rel = p.relative_to(work)
        if not p.is_file() or p.is_symlink() or any(x.startswith(".") for x in rel.parts) or _sha(p) in given.values():
            continue
        to = out / "files" / rel
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, to)
        rows.append({"file": str(rel), "size": p.stat().st_size, **({"changed": True} if p.name in given else {})})
    return rows


def render(out: Path) -> dict:
    """Each finished file as PNG pages at 120 dpi, drawn with the converter and fonts of the app. Returns pages by file."""
    sys.path.insert(0, str(R / "app"))
    os.environ["MH_ALLOW_SYSTEM_SOFFICE"] = "1"
    from engines.forge.common import soffice_convert
    pages = {}
    for p in sorted((out / "files").rglob("*")):
        if p.suffix.lower() not in SHOWN or p.name.startswith("~$"):
            continue
        to = out / "pages" / p.relative_to(out / "files")
        to.mkdir(parents=True, exist_ok=True)
        try:
            pdf = p if p.suffix.lower() == ".pdf" else soffice_convert(str(p), "pdf", str(to))
            subprocess.run(["pdftoppm", "-r", "120", "-png", str(pdf), str(to / "page")], check=True, capture_output=True)
            pages[str(p.relative_to(out / "files"))] = len(list(to.glob("page*.png")))
        except Exception as e:  # noqa: BLE001 - a file that can't be drawn is a finding, not the end of the run
            pages[str(p.relative_to(out / "files"))] = f"could not be drawn: {str(e)[:200]}"
    return pages


def run(case_dir: Path, port: int, out: Path, model_url: str = "", model_name: str = "", minutes: float = 240, env=None) -> dict:
    case = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
    folder, out = case_dir / "files", out.resolve()
    missing = [f for m in case["messages"] for f in m.get("files") or [] if not (folder / f).is_file()]
    if missing:
        raise SystemExit(f"{case_dir}: these files are not there: {', '.join(missing)}")
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} is not empty: each run gets a folder of its own")
    (out / "files").mkdir(parents=True)
    desk, srv = out / "model", None
    if not model_url:
        srv = AM.Server(port + 1, desk)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        model_url = f"http://127.0.0.1:{port + 1}/v1"
    by_agent = get(f"{model_url.rstrip('/')}/models", head={"Authorization": "Bearer test-key-1234"}).get("served_by") == "agent"
    res = {"id": case.get("id") or case_dir.name, "area": case.get("area", ""), "model": "agent" if by_agent else model_name or model_url,
           "live": False if by_agent else None, "turns": []}
    app, base = start_app(out / "home", port, model_url, {**(AM.PATIENT if by_agent else {}), **(env or {})}, out / "app.log")
    print(f"{res['id']} runs on {base}, model: {res['model']}" + (f"\nAnswer with: python {HERE / 'agent_model.py'} next {desk}" if srv else ""), flush=True)
    chat, t0 = None, time.time()
    given = {Path(f).name: _sha(folder / f) for m in case["messages"] for f in m.get("files") or []}
    try:
        chat = Chat(base, case, folder, out, minutes * 60)
        msgs = list(case["messages"])
        while msgs:
            m, during = msgs.pop(0), []
            while msgs and (msgs[0].get("when") == "running" or msgs[0].get("while_running")):
                during.append(msgs.pop(0))
            t = chat.turn(m, during)
            res["turns"].append(t)
            t["files"] = [f["file"] for f in collect(Path(chat.look(10 ** 9)["workdir"]), given, out / "turns" / str(len(res["turns"])))]
            print(f"turn {len(res['turns'])}: {t['state']} after {t['seconds']:.0f} s, {len(t['tools'])} tool calls, {len(t['reply'])} characters", flush=True)
            if t["state"] != "idle":
                break
        still = time.time()
        while srv and time.time() - still < QUIET:               # a summary or a check that goes on after the last turn
            still = time.time() if AM.waiting(desk) else still
            time.sleep(0.3)
        v = chat.look()
        work = Path(v["workdir"])
        write = {"events.json": v["events"], "notes.json": chat.notes}
        for name, o in write.items():
            (out / name).write_text(json.dumps(o, indent=1, ensure_ascii=False), encoding="utf-8")
        res["files"], res["usage"] = collect(work, given, out), v.get("usage")
        res["asked_the_person"] = len(chat.notes)
    finally:
        res["seconds"] = round(time.time() - t0, 1)
        if srv:
            res["calls"] = AM.by_purpose(desk)
            AM.write(desk / "done.json", {"said": f"Look at {out}/pages and {out}/reply.md."})
        app.terminate()
        try:
            app.wait(20)
        except subprocess.TimeoutExpired:
            app.kill()
        if srv:
            srv.shutdown()
        (out / "reply.md").write_text("\n".join(f"## {t['text']}\n\n{t['reply']}\n\n" + "".join(f"> {n}\n" for n in t["notices"] + t["under_the_reply"]) for t in res["turns"]), encoding="utf-8")
        (out / "result.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    return res


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("case", type=Path)
    ap.add_argument("--port", type=int, help="for the app; the agent's model server takes the next one")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--model-url", default="")
    ap.add_argument("--model-name", default="", help="what result.json calls a model that is not an agent")
    ap.add_argument("--minutes", type=float, default=240, help="the longest one turn may take")
    ap.add_argument("--render", action="store_true", help="only draw the pages of a finished run: CASE_DIR is its folder")
    a = ap.parse_args()
    if a.render:
        got = render(a.case.resolve())
        (a.case / "pages.json").write_text(json.dumps(got, indent=1))
        return 0
    if not a.port or not a.out:
        ap.error("--port and --out are needed")
    res = run(a.case, a.port, a.out, a.model_url, a.model_name, a.minutes)
    subprocess.run(["bash", str(HERE / "heavy.sh"), sys.executable, __file__, str(a.out), "--render"], check=False)   # one of the shared places, for this only
    pages = json.loads((a.out / "pages.json").read_text()) if (a.out / "pages.json").exists() else {}
    for f in res.get("files", []):
        f["pages"] = pages.get(f["file"])
    (a.out / "result.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: res.get(k) for k in ("id", "model", "seconds", "calls", "files")}, ensure_ascii=False, indent=1))
    return 0 if res["turns"] and all(t["state"] == "idle" for t in res["turns"]) and len(res["turns"]) else 1


if __name__ == "__main__":
    sys.exit(main())
