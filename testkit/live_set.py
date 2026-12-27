"""Run the live set (testkit/asks/live_set.json) through the real app and keep what came out: the "before" and "after"
of the look and quality work. The model is reached only through testkit/live_run.py, which must be running.

    . testkit/swarm_env.sh
    python testkit/live_set.py --app WORKTREE --arm before --model deepseek-v4.1-flash --out DIR [--door PORT]
                               [--asks id,id] [--repeats N] [--stop-at 4.00]

Each run is a new home, a new folder and a new chat, so no run learns from another. Kept in DIR/MODEL/ASK/N: reply.md,
files/ (500 KB or less each), and one line of numbers in DIR/results.json. A run already in results.json is not run
again. An ask that takes too many calls or too long is stopped and marked. Questions from the app get one fixed answer.
"""
import argparse
import base64
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from ui_token import token  # noqa: E402

ANSWER = "Use your best judgement and go on."
MAX_CALLS = {"deck": 150, "workbook": 100, "report": 100}          # an ask past these is taken to be looping
MAX_SECONDS = {"deck": 2400, "workbook": 1200, "report": 1200}
KEEP = 500_000
OPEN = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def get(url, body=None, head=None, timeout=300):
    req = urllib.request.Request(url, None if body is None else json.dumps(body).encode(),
                                 {"Content-Type": "application/json", **(head or {})})
    with OPEN.open(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def ledger_calls(path: Path, skip: int) -> list[dict]:
    """The calls after line `skip` of the ledger, each at its last state."""
    last = {}
    for line in path.read_text().splitlines()[skip:] if path.exists() else []:
        row = json.loads(line)
        last[row["id"]] = row
    return list(last.values())


def lines(path: Path) -> int:
    return len(path.read_text().splitlines()) if path.exists() else 0


def run(a, ask: dict, n: int) -> dict:
    door = f"http://127.0.0.1:{a.door}"
    tmp = Path(tempfile.mkdtemp(prefix=f"live-{ask['id']}-"))
    home, folder = tmp / "home", tmp / ask.get("folder", "Work")
    (home / "user").mkdir(parents=True)
    folder.mkdir()
    (home / "meshpool.config").write_text(f"MESHPOOL_BASE_URL={door}/v1\nMESHPOOL_API_KEY=not-a-key\nMH_MODEL={a.model}\n")
    inputs = {f["name"]: base64.b64decode(f["base64"]) for f in ask.get("files", [])}
    attached = ask.get("attach", False)
    if not attached:
        for name, data in inputs.items():
            (folder / name).write_bytes(data)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = dict(os.environ, MESHPOOL_HOME=str(home), HOME=str(home / "user"), MH_UI_OPEN_PAGE="1",
               MESHPOOL_PRINT_LAUNCH_URL="1", MH_BROWSER_HEADLESS="1", MH_RECOVER_MIN="0")
    base = f"http://127.0.0.1:{port}"
    app = subprocess.Popen([sys.executable, "-m", "meshpool_harness", "ui", "--port", str(port), "--no-browser"],
                           cwd=str(Path(a.app) / "app"), env=env, stdout=open(tmp / "app.log", "w"), stderr=subprocess.STDOUT)
    out = {"model": a.model, "ask": ask["id"], "kind": ask["kind"], "n": n, "arm": a.arm, "turns": [], "notes": []}
    replies = []
    try:
        for _ in range(200):
            try:
                OPEN.open(base + "/", timeout=2).close()
                break
            except OSError:
                time.sleep(0.3)
        head = {"X-Meshpool-Token": token(base)}

        def call(p, body=None):
            return get(base + p, body, head)

        get(door + "/tag", {"tag": f"{ask['id']}-{n}/{a.arm}"})
        first_line = lines(a.ledger)
        if not ask.get("plain"):                                   # plain: a new chat without a folder, as New chat opens
            call("/api/projects", {"action": "add", "path": str(folder)})
        chat = call("/api/agent", {"workdir": "" if ask.get("plain") else str(folder), "project_id": "", "harness": "meshpool-auto", "task": ask["say"][0]})
        sid, stopped = chat["id"], ""
        out["harness"], out["mode"] = (chat.get("harness") or {}).get("id"), chat.get("mode")
        for i, text in enumerate(ask["say"]):
            seen = call(f"/api/agent/{sid}?since=0")["total"]
            at, t0 = lines(a.ledger), time.time()
            body = {"text": text, "since": 10 ** 9}
            if i == 0 and attached:
                body["files"] = [{"name": k, "data": base64.b64encode(v).decode()} for k, v in inputs.items()]
            call(f"/api/agent/{sid}/send", body)
            sign = word = None
            handled, events = set(), []
            while True:
                v = call(f"/api/agent/{sid}?since={seen}")
                now, events = time.time() - t0, v["events"]
                if sign is None and any(e["type"] not in ("user", "turn_end", "usage") for e in events):
                    sign = now
                if word is None and any(e["type"] in ("text_delta", "assistant") and str(e.get("text") or "").strip()
                                        for e in events):
                    word = now
                for e in events:
                    if e["type"] == "approval" and str(e.get("id")) in map(str, v["open"]["approvals"]) and e["id"] not in handled:
                        handled.add(e["id"])
                        what = json.dumps({k: e[k] for k in e if k not in ("i", "t", "id")}, ensure_ascii=False)
                        ok = not re.search(r"/home/|/root/|sudo ", what.replace(str(tmp), "(run)"))
                        out["notes"].append(f"approval, {'allowed' if ok else 'refused'}: {what[:300]}".replace(str(tmp), ""))
                        call(f"/api/agent/{sid}/answer", {"id": e["id"], "decision": "yes" if ok else "no"})
                q = v["open"]["question"]
                if q and q not in handled:
                    handled.add(q)
                    asked = next((e for e in events if e["type"] == "question" and e.get("id") == q), {})
                    out["notes"].append("asked: " + json.dumps(asked.get("questions"), ensure_ascii=False)[:400])
                    call(f"/api/agent/{sid}/reply", {"question_id": q, "answers": ANSWER})
                if v["state"] in ("idle", "error") and not (now < 1 and not events):
                    break
                used = len(ledger_calls(a.ledger, first_line))
                if not stopped and (now > MAX_SECONDS.get(ask["kind"], 600) or used > MAX_CALLS.get(ask["kind"], 50)):
                    stopped = f"stopped by the runner after {now:.0f} s and {used} calls"
                    call(f"/api/agent/{sid}/stop", {})
                    t_stop = now
                if stopped and now > t_stop + 60:
                    break
                time.sleep(0.05)
            took = time.time() - t0
            said = "\n\n".join(str(e.get("text") or "").strip() for e in events
                               if e["type"] == "assistant" and not e.get("has_tools") and str(e.get("text") or "").strip())
            replies.append(f"## {text}\n\n{said}\n")
            errors = [str(e.get("text") or e.get("message") or "")[:300] for e in events if e["type"] == "error"]
            out["turns"].append({"say": text, "seconds": round(took, 1), "first_sign": sign and round(sign, 2),
                                 "first_text": word and round(word, 2), "state": v["state"], "errors": errors,
                                 "reply_chars": len(said), "tools": [e.get("name") for e in events if e["type"] == "tool_start"],
                                 "calls_by_the_end": len(ledger_calls(a.ledger, at)),
                                 # what the page said about files: the cards, and the names it called missing or broken
                                 "cards": [{k: [f.get("name") or f.get("path") if isinstance(f, dict) else f for f in e.get(k) or []]
                                            for k in ("files", "missing", "broken")} for e in events if e["type"] == "files"]})
            if stopped:
                break
        quiet, count = time.time(), lines(a.ledger)                # the summary and other calls after the answer
        while time.time() - quiet < 6:
            time.sleep(0.5)
            if lines(a.ledger) != count:
                quiet, count = time.time(), lines(a.ledger)
    finally:
        app.terminate()
        try:
            app.wait(20)
        except subprocess.TimeoutExpired:
            app.kill()
    time.sleep(1)
    calls = ledger_calls(a.ledger, first_line)
    out.update(calls=len(calls), tokens_in=sum(c["tokens_in"] for c in calls),
               counted_in=sum(c.get("counted_in", c["tokens_in"]) for c in calls), tokens_out=sum(c["tokens_out"] for c in calls),
               counted_out=sum(c.get("counted_out", c["tokens_out"]) for c in calls),
               cached=sum(c["cached"] for c in calls), cost=round(sum(c["cost"] for c in calls), 6),
               not_settled=sum(c["state"] != "settled" for c in calls), stopped=stopped,
               finished=not stopped and all(t["state"] == "idle" and not t["errors"] and t["reply_chars"] for t in out["turns"]))
    keep = a.out / a.model / ask["id"] / str(n)
    shutil.rmtree(keep, ignore_errors=True)
    (keep / "files").mkdir(parents=True)
    (keep / "reply.md").write_text("\n".join(replies).replace(str(tmp), ""), encoding="utf-8")
    out["files"] = []
    roots = [folder] + ([home / "chats", home / "runs"] if attached else [])
    for p in sorted(x for r in roots if r.exists() for x in r.rglob("*")):
        rel = p.relative_to(folder if folder in p.parents else home)
        if not p.is_file() or p.is_symlink() or any(x.startswith(".") for x in rel.parts):
            continue
        if folder not in p.parents and p.suffix.lower() not in (".docx", ".xlsx", ".pptx", ".pdf", ".png", ".csv"):
            continue
        data = p.read_bytes()
        if inputs.get(p.name) == data or "sessions" in rel.parts:          # the app's own pictures of the pages it looked at
            continue
        small = len(data) <= KEEP
        out["files"].append({"name": str(rel), "size": len(data), "kept": small, **({"changed": True} if p.name in inputs else {})})
        if small:
            to = keep / "files" / rel
            to.parent.mkdir(parents=True, exist_ok=True)
            to.write_bytes(data)
    if not a.keep_home:
        shutil.rmtree(tmp, ignore_errors=True)
    else:
        out["home"] = str(tmp)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--app", required=True)
    ap.add_argument("--arm", required=True, choices=("before", "after"))
    ap.add_argument("--model", default="deepseek-v4.1-flash")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--door", type=int, default=8920)
    ap.add_argument("--ledger", type=Path, help="default: the one ledger")
    ap.add_argument("--asks", default="")
    ap.add_argument("--set", type=Path, default=HERE / "asks" / "live_set.json", help="another file of asks")
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--stop-at", type=float, help="start no ask once the ledger's total is here: 4.00 for before, 9.50 for after")
    ap.add_argument("--keep-home", action="store_true")
    a = ap.parse_args()
    a.stop_at = a.stop_at or {"before": 4.00, "after": 9.50}[a.arm]
    if a.ledger is None:
        from live_run import main_ledger
        a.ledger = main_ledger()
    asks = {x["id"]: x for x in json.loads(a.set.read_text(encoding="utf-8"))["asks"]}
    book = a.out / "results.json"
    results = json.loads(book.read_text()) if book.exists() else []
    for aid in a.asks.split(",") if a.asks else asks:
        for n in range(1, a.repeats + 1):
            if any((r["model"], r["ask"], r["n"]) == (a.model, aid, n) for r in results):
                continue
            st = get(f"http://127.0.0.1:{a.door}/status")
            if st["spent"] >= a.stop_at or st["fails"] >= 3:
                raise SystemExit(f"stopped before {aid}: {st}")
            r = run(a, asks[aid], n)
            results.append(r)
            a.out.mkdir(parents=True, exist_ok=True)
            book.write_text(json.dumps(results, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
            print(f"{a.model} {aid} {n}: finished={r['finished']} calls={r['calls']} in={r['tokens_in']} out={r['tokens_out']} "
                  f"cached={r['cached']} usd={r['cost']} s={[t['seconds'] for t in r['turns']]} files={[f['name'] for f in r['files']]} "
                  f"{r['stopped']} {[t['errors'] for t in r['turns'] if t['errors']]}", flush=True)


if __name__ == "__main__":
    main()
