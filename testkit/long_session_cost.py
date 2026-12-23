"""What one more turn, one poll and the usual actions cost in a chat used for a week, at several lengths.

    python testkit/long_session_cost.py [--turns 50,500,2000] [--chats 1]

For each length a saved chat is written as the app itself leaves it (a transcript, the conversation after its last
compaction, the step trace, the Undo turns), opened with the real Session, and one scripted turn of six tool calls is
run in it (no model). Printed per action: bytes read, bytes written (Linux: /proc/self/io, page cache included), the
size sent to the page and the seconds. A number that grows with the length is work done over the whole chat."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "app"))
NOTE = ("[Earlier steps of this task were summarized to save space. The summary and the log facts below are accurate; "
        "the user's task above is unchanged.]\nDone: many steps.\n[End of summary. Continue from the messages below. "
        "Do not redo finished work.]")
SAID = ("Step {k}: update the price list in part{k}.md and tell me the new total of line {k}.",
        "الخطوة {k}: حدّث قائمة الأسعار في الملف part{k}.md وأخبرني بالمجموع الجديد للبند {k}.")


def write_chat(home: Path, work: Path, turns: int, sid: str = "20261202-153914-0001", tools: int = 2, keep: int = 20):
    """One saved chat of `turns` turns, the last `keep` of them still in the conversation."""
    from meshpool_harness import session_store as SS
    d = home / "runs" / "sessions" / sid
    d.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    evs, msgs, cps, trace = [], [], [], []
    t0, step = time.time() - turns * 300, 0
    for k in range(turns):
        t, text, name = t0 + k * 300, SAID[k % 5 == 4].format(k=k), f"part{k}.md"
        (work / name).write_text(f"line {k}\n", encoding="utf-8")
        turn = {"n": k + 1, "title": text[:120], "time": t, "message_index": None, "event_index": len(evs),
                "changed": [{"path": name, "status": "added"}], "done": True, "mode": "journal", "pruned": k < turns - 100}
        cps.append(turn)
        evs.append({"type": "user", "text": text, "images": [], "t": t})
        msgs.append({"role": "user", "content": text})
        trace.append({"t": t, "ev": "run", "turn_id": k + 1, "initiated_by": "user", "text": {"text": text}})
        for j in range(tools):
            step += 1
            cid, out = f"call_{k}_{j}", f"[exit 0]\n{name} line {j}\n" + "row of the output of this step\n" * 40
            evs += [{"type": "tool_start", "id": cid, "name": "bash", "summary": f"grep -n total {name}", "mcp": False,
                     "diff": "", "t": t}, {"type": "tool_end", "id": cid, "name": "bash", "ok": True, "denied": False,
                                           "output": out, "t": t}]
            msgs += [{"role": "assistant", "content": "", "tool_calls": [{"id": cid, "type": "function", "function": {
                "name": "bash", "arguments": json.dumps({"command": f"grep -n total {name}"})}}]},
                {"role": "tool", "tool_call_id": cid, "content": out}]
            trace.append({"t": t, "ev": "tool", "step_id": step, "turn_id": k + 1, "kind": "tool", "trigger": "agent",
                          "model": "m", "tool": "bash", "input_ref": "", "output_ref": "", "status": "ok",
                          "result_summary": "[exit 0]", "input_tokens": 900, "output_tokens": 40, "cost_usd": 0.001,
                          "duration_ms": 90})
        reply = f"The new total of line {k} is {k * 7}. I updated {name}."
        evs += [{"type": "assistant", "text": reply, "streamed": True, "has_tools": False, "t": t},
                {"type": "turn_end", "turn": {"in": 1000, "cached": 900, "out": 80, "calls": 4}, "t": t},
                {"type": "checkpoint", "turns": [{x: turn[x] for x in ("n", "title", "time", "changed", "done")}],
                 "t": t}]
        msgs.append({"role": "assistant", "content": reply})
        trace.append({"t": t, "ev": "turn", "turn_id": k + 1, "stop_reason": "completed", "totals": {"steps": tools}})
    per = 2 + 2 * tools
    if turns > keep:
        msgs = msgs[:1] + [{"role": "user", "content": NOTE}] + msgs[-per * keep:]
    now = time.time()
    SS.TranscriptLog(d).append(evs)                    # as a running app appends: its own limit applies
    SS.TranscriptLog(d).set_running(False)
    SS.write_snapshot(d, {"id": sid, "workdir": str(work), "title": "The price list", "created": t0, "updated": now,
                          "model": "m", "harness": "meshpool-work", "kind": "cowork", "unfinished": False,
                          "usage": {"in": 1, "cached": 0, "out": 1, "calls": 1}, "messages": msgs})
    (d / "trace.jsonl").write_text("".join(json.dumps(r) + "\n" for r in trace), encoding="utf-8")
    (d / "checkpoints").mkdir(exist_ok=True)
    (d / "checkpoints" / "turns.json").write_text(json.dumps({"seq": turns, "turns": [
        t if t["pruned"] else dict(t, pre={t["changed"][0]["path"]: None}, post={}) for t in cps]}), encoding="utf-8")
    (d / "meta.json").write_text(json.dumps({"kind": "cowork", "mode": "auto", "title": "The price list",
                                             "turn_seq": turns}), encoding="utf-8")
    return sid


def io() -> tuple[int, int]:
    try:
        rows = dict(ln.split(": ") for ln in Path("/proc/self/io").read_text().splitlines())
        return int(rows["rchar"]), int(rows["wchar"])
    except (OSError, KeyError, ValueError):
        return 0, 0


class Meter:
    def __init__(self):
        self.rows = []

    def __call__(self, name: str, fn, size=None):
        r0, w0, t = *io(), time.perf_counter()
        out = fn()
        s = time.perf_counter() - t
        r1, w1 = io()
        self.rows.append((name, r1 - r0, w1 - w0, size(out) if size else 0, s))
        return out


def run_call(body: dict, cmd: str, cid: str) -> dict:
    """A reply that runs cmd with the command tool this chat offers (exec_command, shell or bash)."""
    names = {(t.get("function") or {}).get("name") for t in body.get("tools") or []}
    name, args = (("exec_command", {"cmd": cmd}) if "exec_command" in names else
                  ("shell", {"command": ["bash", "-lc", cmd]}) if "shell" in names else ("bash", {"command": cmd}))
    return {"content": "", "tool_calls": [{"id": cid, "type": "function", "function": {
        "name": name, "arguments": json.dumps(args)}}]}


def scripted(n: int = 6):
    """Replies of a turn with n tool calls, then a last answer."""
    k = [0]

    def post(base, key, body, stream):
        k[0] += 1
        i = k[0]
        if i > n:
            k[0] = 0
            msg = {"content": "The new total is 42. I updated the price list."}
        else:
            msg = run_call(body, f"echo step {i} {time.time_ns()}", f"new_{i}_{time.time_ns()}")
        return {"choices": [{"message": msg, "finish_reason": "stop"}], "usage": {}}, False
    return post


def wait_idle(s, sec: float = 90) -> None:
    end = time.time() + sec
    while time.time() < end:
        if s.state == "idle" and not any(t for t in (getattr(s, "_flush", None),) if t):
            return
        time.sleep(0.02)
    raise SystemExit("the turn did not end")


def run_one(turns: int) -> list:
    home = Path(os.environ["MESHPOOL_HOME"])
    from meshpool_harness.ui import agent_api as A
    size = lambda v: len(json.dumps(v, default=str))                                          # noqa: E731
    m = Meter()
    sid = write_chat(home, home / f"work{turns}", turns, f"20261202-153914-{turns:04d}")
    m("list, first", A.listing)
    A.list_dirty()
    m("list, again", A.listing)
    m("search a word", lambda: A.search(f"line {turns - 2}"))
    m("search a word, again", lambda: A.search(f"line {turns - 2}"))
    s = m("open", lambda: A.get(sid))
    s._mcp_ready.wait(60)
    s.agent._post = scripted()
    n = len(s.events)
    m("page, whole chat", lambda: s.view(0), size)
    m("poll, nothing new", lambda: s.view(n), size)

    def turn():
        s.send("Step again: tell me the new total.")
        wait_idle(s)
    frames, rev = [0, 0], [None]

    def frame(ev):                                                     # as the page's open stream asks (server._event_stream)
        if ev.get("type") in ("tool_start", "tool_end"):
            v = s.view(len(s.events) - 1, rev[0])
            rev[0] = v["turns_rev"] if "turns" in v else rev[0]
            frames[0] += 1
            frames[1] += size(v)
    s.listeners.append(frame)
    m("one turn, 6 tools", turn)
    s.listeners.remove(frame)
    m.rows.append(("  page, per step", 0, 0, frames[1] // max(1, frames[0]), 0))
    time.sleep(1.5)                                                   # what runs after a turn is over
    m("save, one step", lambda: (s.agent.messages.append({"role": "assistant", "content": "ok"}), s.agent.save()))
    from meshpool_harness import chat_rewind as CR
    pts = m("rewind points", lambda: CR.points(sid))
    m("fork", lambda: CR.fork(sid))
    m("rewind", lambda: CR.rewind(sid, pts[-2]["message_index"], files=False))
    m("delete", lambda: (A.thread_action(sid, {"action": "delete"}), A._purge(sid, force=True)))
    return m.rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--turns", default="50,500,2000")
    a = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="mp-long-"))
    for k, v in {"MESHPOOL_HOME": tmp / "home", "MESHPOOL_API_KEY": "test-key", "MH_LEARN": "0", "MH_GRADER": "0",
                 "MH_FAILURES_LOG": "off", "MH_INCIDENTS": "off", "MH_ONLINE_LIBRARY": "0", "MH_SUMMARIES": "0",
                 "MH_PROBE_CONTEXT": "0", "MH_LOOK_REVIEW": "0"}.items():
        os.environ[k] = str(v)
    lengths = [int(x) for x in a.turns.split(",")]
    try:
        cols = [run_one(n) for n in lengths]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"{'':24}" + "".join(f"{str(n) + ' turns':>40}" for n in lengths))
    print(f"{'':24}" + "".join(f"{'read kB':>10}{'written':>10}{'to page':>10}{'ms':>10}" for _ in lengths))
    for rows in zip(*cols):
        print(f"{rows[0][0]:24}" + "".join(f"{r / 1000:10.0f}{w / 1000:10.0f}{p / 1000:10.0f}{s * 1000:10.0f}"
                                           for _, r, w, p, s in rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
