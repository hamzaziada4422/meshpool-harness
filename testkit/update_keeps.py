"""A real older version is used for a while, then updates itself to this one: are the chats, files, settings and the sign-in still there?
update_flow.sh updates a copy of today's code; this one starts from the code of an older release.

    . testkit/swarm_env.sh
    python testkit/update_keeps.py v0.0.53 OUT [--new COMMIT] [--port 8820]      OUT is a new folder

It uses PORT to PORT+2 on this computer and nothing outside it: a local server stands in for GitHub, another for the model and the account.
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import os
import subprocess
import sys
import tarfile
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
R = HERE.parent
sys.path.insert(0, str(HERE))
import finance_case as FC
from ui_token import token


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def tree(commit: str, to: Path) -> str:
    """The app of one commit, as the release archive holds it. Returns its version."""
    to.mkdir(parents=True)
    got = subprocess.run(["git", "-C", str(R), "archive", "--prefix=meshpool-harness/", "-o", str(to / "src.tar.gz"), commit, "app"], capture_output=True, text=True)
    if got.returncode:
        raise SystemExit(got.stderr)
    with tarfile.open(to / "src.tar.gz") as t:
        t.extractall(to, filter="data")
    return (to / "meshpool-harness/app/meshpool_harness/__init__.py").read_text().split('__version__ = "')[1].split('"')[0]


def state(base: str, chats: list[str], home: Path) -> dict:
    head = {"X-Meshpool-Token": token(base)}
    call = functools.partial(FC.get, head=head)
    out = {"version": call(base + "/api/about")["version"], "settings": call(base + "/api/settings")}
    for sid in chats:
        v = call(f"{base}/api/agent/{sid}?since=0")
        out[sid] = [(e["type"], e.get("text")) for e in v["events"] if e["type"] in ("user", "assistant")]
    out["chosen"] = {f["key"]: f.get("value") for g in out["settings"]["fields"] for f in (g if isinstance(g, list) else [g]) if isinstance(f, dict) and f.get("key")}
    out["listed"] = sorted(c for c in chats if c in json.dumps(call(base + "/api/agent")))
    out["files"] = {str(p.relative_to(home)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((home / "chats").rglob("*")) if p.is_file()}
    out["signed in"] = (home / "meshpool.config").read_text()
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("old")
    ap.add_argument("out", type=Path)
    ap.add_argument("--new", default="HEAD")
    ap.add_argument("--port", type=int, default=8820)
    a = ap.parse_args()
    out = a.out.resolve()
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} is not empty: give it a new folder")
    was, new = tree(a.old, out / "old"), tree(a.new, out / "new")
    srv = out / "srv"
    srv.mkdir()
    (srv / "Meshpool-src.tar.gz").write_bytes((out / "new/src.tar.gz").read_bytes())
    (srv / "SHA256SUMS.txt").write_text(hashlib.sha256((srv / "Meshpool-src.tar.gz").read_bytes()).hexdigest() + "  Meshpool-src.tar.gz\n")
    web = f"http://127.0.0.1:{a.port + 2}"
    (srv / "latest.json").write_text(json.dumps({"tag_name": f"v{new}", "body": "Test", "html_url": web, "assets": [
        {"name": n, "browser_download_url": f"{web}/{n}"} for n in ("Meshpool-src.tar.gz", "SHA256SUMS.txt")]}))
    files = ThreadingHTTPServer(("127.0.0.1", a.port + 2), functools.partial(Quiet, directory=str(srv)))
    threading.Thread(target=files.serve_forever, daemon=True).start()
    mock = subprocess.Popen([sys.executable, str(HERE / "mock_llm.py"), str(a.port + 1), str(out / "mock.jsonl")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    FC.R, home = out / "old/meshpool-harness", out / "home"
    results = []

    def check(name: str, ok, why="") -> None:
        results.append(bool(ok))
        print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -> {str(why)[:600]}"), flush=True)

    app = None
    try:
        for _ in range(40):
            try:
                FC.get(f"http://127.0.0.1:{a.port + 1}/v1/models")
                break
            except OSError:
                time.sleep(0.25)
        app, base = FC.start_app(home, a.port, f"http://127.0.0.1:{a.port + 1}/v1", {"MESHPOOL_UPDATE_API": web + "/latest.json"}, out / "app.log")
        case_files = out / "given"
        case_files.mkdir()
        (case_files / "plan.csv").write_text("month,sales\nJan,120\nFeb,140\n")
        chats = []
        for text, more in (("Say hello to the finance team", "And once more, shorter"), ("Read the attached plan and tell me the total", "Which month was better?")):
            chat = FC.Chat(base, {"messages": [{"text": text}]}, case_files, out, 120)
            chat.turn({"text": text, "files": ["plan.csv"] if "plan" in text else []}, [])
            chat.turn({"text": more}, [])
            chats.append(chat.sid)
        head = {"X-Meshpool-Token": token(base)}
        asked = {"MH_MODEL": "mock", "MH_NOTIFY": "0"}
        FC.get(base + "/api/settings", {"values": asked}, head)
        before = state(base, chats, home)
        check(f"{was} is running, with two chats of two messages each", before["version"] == was and all(len([x for x in before[c] if x[0] == "user"]) == 2 for c in chats), before)
        check("the person's file is in the chat", any("plan.csv" in f for f in before["files"]) or "plan.csv" in str(sorted(home.rglob("plan.csv"))), list(before["files"])[:20])
        got = FC.get(base + "/api/update/check", {"force": True}, head)
        check(f"it finds {new}", got.get("newer"), got)
        got = FC.get(base + "/api/update/install", {}, head)
        check("it installs and restarts", got.get("ok") and got.get("action") == "restarting", got)
        end, after = time.time() + 120, {}
        while time.time() < end:
            time.sleep(1)
            try:
                after = state(base, chats, home)
                if after["version"] == new:
                    break
            except (OSError, ValueError, KeyError, SystemExit) as e:
                after = {"version": f"not back yet: {e}"}
        check(f"it comes back as {new}", after.get("version") == new, after.get("version"))
        if after.get("version") == new:
            for n, sid in enumerate(chats, 1):
                check(f"chat {n} has every message", after[sid] == before[sid], (before[sid], after[sid]))
            check("both chats are in the list", after["listed"] == before["listed"] == sorted(chats), after["listed"])
            gone = {k: v for k, v in before["files"].items() if after["files"].get(k) != v}
            check("every file is as it was", not gone, gone)
            kept = [k for k, v in before["chosen"].items() if v not in (None, "")]
            check("the settings the person chose stand", before["chosen"].get("MH_MODEL") == "mock" and all(after["chosen"].get(k) == before["chosen"][k] for k in kept if k in after["chosen"]),
                  {k: (before["chosen"][k], after["chosen"].get(k)) for k in kept})
            check("the sign-in stands", after["signed in"] == before["signed in"], "meshpool.config changed")
            chat = FC.Chat.__new__(FC.Chat)
            chat.__dict__.update(base=base, head={"X-Meshpool-Token": token(base)}, case={}, folder=case_files, out=out, limit=120, answers=[], done=set(), notes=[], sid=chats[0])
            t = chat.turn({"text": "Are you still there?"}, [])
            check("an old chat goes on", t["state"] == "idle" and t["reply"], t)
    finally:
        mine = str(out / "old")
        for p in Path("/proc").glob("[0-9]*"):                 # the restart replaced the process: found by the folder it runs in
            try:
                if os.readlink(p / "cwd").startswith(mine):
                    os.kill(int(p.name), 15)
            except (OSError, ValueError):
                pass
        if app and app.poll() is None:
            app.terminate()
        mock.terminate()
    print(f"\n{was} to {new}: {sum(results)}/{len(results)} passed")
    return 0 if results and all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
