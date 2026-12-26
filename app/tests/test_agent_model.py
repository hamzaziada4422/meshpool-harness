"""testkit/agent_model.py and testkit/finance_case.py: an agent is the model while the whole app runs. The agent here is a
script that reads each request and writes its answer with the same command an agent uses. No model, no way out."""
import importlib.util
import json
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

KIT = Path(__file__).resolve().parents[2] / "testkit"
OPEN = urllib.request.build_opener(urllib.request.ProxyHandler({}))
SHELL = {"type": "function", "function": {"name": "shell", "description": "Runs a command.", "parameters": {
    "type": "object", "required": ["command"], "properties": {"command": {"type": "array", "items": {"type": "string"}}, "workdir": {"type": "string"}}}}}


def load(name):
    sys.path.insert(0, str(KIT))
    try:
        spec = importlib.util.spec_from_file_location(f"{name}_under_test", KIT / f"{name}.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m
    finally:
        sys.path.remove(str(KIT))


AM = load("agent_model")


def cli(*a, code=0):
    r = subprocess.run([sys.executable, str(KIT / "agent_model.py"), *map(str, a)], capture_output=True, text=True, timeout=60)
    assert r.returncode == code, r.stdout + r.stderr
    return r.stdout + r.stderr


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setattr(AM, "PING_S", 0.3)
    srv = AM.Server(0, tmp_path / "model")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield tmp_path / "model", f"http://127.0.0.1:{srv.server_address[1]}/v1"
    srv.shutdown()


def post(url, messages, task="", timeout=60, path="/chat/completions", **kw):
    req = urllib.request.Request(url + path, json.dumps({"model": "m", "max_tokens": 1000, "messages": messages, **kw}).encode(),
                                 {"Content-Type": "application/json", "X-Harness-Task-Id": task})
    with OPEN.open(req, timeout=timeout) as r:
        return r.read().decode()


def ask(url, messages, task="", **kw):
    """A request on a thread of its own. Returns the list its answer lands in, and the thread."""
    got = []
    t = threading.Thread(target=lambda: got.append(post(url, messages, task, **kw)), daemon=True)
    t.start()
    return got, t


def settle(root, n):
    for _ in range(100):
        if len(AM.waiting(root)) == n:
            return
        time.sleep(0.05)
    raise AssertionError(f"{len(AM.waiting(root))} wait, not {n}")


def said(o):
    return json.loads(o)["choices"][0]["message"]


SYS, HI = {"role": "system", "content": "You are the assistant. " * 600}, {"role": "user", "content": "What is the covenant?"}


def test_words_come_back_with_usage_and_are_never_a_live_result(desk):
    root, url = desk
    assert json.loads(OPEN.open(url + "/models", timeout=5).read())["served_by"] == "agent"
    got, t = ask(url, [SYS, HI], "20261225-101010-abcd", tools=[SHELL])
    page = cli("next", root, "--wait", 20)
    assert "What is the covenant?" in page and "0001  chat" in page and "Tools: 1" in page
    assert len(page) < 3000 and "texts/system-" in page                    # the long system text is a file to read once
    assert "- command*: array" in next((root / "texts").glob("tools-*.md")).read_text()
    cli("answer", root, 1, "--text", "Net debt to EBITDA below 3.5x.", "--quiet")
    t.join(10)
    o = json.loads(got[0])
    assert said(got[0])["content"] == "Net debt to EBITDA below 3.5x." and o["model"] == "agent"
    assert o["usage"]["prompt_tokens"] > 3000 and o["usage"]["completion_tokens"] > 0
    row = json.loads((root / "calls.jsonl").read_text())
    assert (row["model"], row["purpose"], row["state"]) == ("agent", "chat", "answered")


def test_the_next_request_shows_only_what_is_new(desk):
    root, url = desk
    call = {"id": "c1", "type": "function", "function": {"name": "shell", "arguments": '{"command": ["ls"]}'}}
    got, t = ask(url, [SYS, HI], "20261225-101010-abcd", tools=[SHELL])
    settle(root, 1)
    assert AM.answer(root, 1, calls={"name": "shell", "arguments": {"command": ["ls"]}}) == []
    t.join(10)
    assert said(got[0])["tool_calls"][0]["function"] == {"name": "shell", "arguments": '{"command": ["ls"]}'}
    more = [SYS, HI, {"role": "assistant", "content": None, "tool_calls": [call]},
            {"role": "tool", "tool_call_id": "c1", "content": "loan.pdf" + " long" * 4000}]
    ask(url, more, "20261225-101010-abcd", tools=[SHELL])
    settle(root, 1)
    page = cli("next", root)
    assert "Goes on from 0001: the first 2 messages are the same." in page and "What is the covenant?" not in page
    assert "[call] shell" in page and "loan.pdf" in page and "As before." in page
    assert len(page) < 8000 and len((root / "0002" / "part-03.md").read_text()) > 20000
    assert json.loads((root / "0002" / "request.json").read_text())["messages"] == more


def test_a_streamed_answer_is_kept_alive_and_carries_tool_calls_and_usage(desk):
    root, url = desk
    got, t = ask(url, [HI], "20261225-101010-abcd", tools=[SHELL], stream=True)
    settle(root, 1)
    time.sleep(1)
    AM.answer(root, 1, "I look first.", [{"name": "shell", "arguments": {"command": ["ls"]}}, {"name": "shell", "arguments": {"command": ["pwd"]}}])
    t.join(10)
    lines = got[0].splitlines()
    assert lines.count(": the agent is thinking") >= 2 and lines[-2:] == ["data: [DONE]", ""] or "data: [DONE]" in lines[-2:]
    evs = [json.loads(x[6:]) for x in lines if x.startswith("data: {")]
    ch = [e["choices"][0] for e in evs if e["choices"]]
    assert "".join(c["delta"].get("content") or "" for c in ch) == "I look first."
    assert [c["index"] for x in ch for c in x["delta"].get("tool_calls") or []] == [0, 1]
    assert ch[-1]["finish_reason"] == "tool_calls" and evs[-1]["usage"]["total_tokens"] > 0


def test_several_requests_wait_at_once_and_say_what_they_are(desk):
    root, url = desk
    tasks = ("req-1-slides-story", "req-1-slides-c1.1", "req-1-slides-c1.2-tidy", "req-1-slides-panel", "file-review-3", "req-1-slides-novelty")
    runs = []
    for i, x in enumerate(tasks):
        runs.append(ask(url, [{"role": "user", "content": f"part {i}"}], x))
        settle(root, i + 1)
    page = cli("next", root)
    assert "part 0" in page and "deck: storyline" in page and "Also waiting: 2 deck: write the slides, 3 deck: correct the slides" in page
    for i in reversed(range(len(tasks))):
        cli("answer", root, i + 1, "--text", f"answer {i}", "--quiet")
    for i, (got, t) in enumerate(runs):
        t.join(10)
        assert said(got[0])["content"] == f"answer {i}"
    calls = AM.by_purpose(root)
    assert calls["deck: review of the slides"] == 1 and calls["second look at a file"] == 1 and calls["novelty"] == 1
    assert "Waiting: nothing" in cli("status", root)


def test_a_slip_of_the_agent_never_reaches_the_app(desk, tmp_path):
    root, url = desk
    got, t = ask(url, [HI], "20261225-101010-abcd", tools=[SHELL])
    settle(root, 1)
    c, text = tmp_path / "c.json", tmp_path / "script.py"
    c.write_text('{"name": "bash", "arguments": {}}')
    assert "there is no tool 'bash'" in cli("answer", root, 1, "--calls", c, code=2)
    c.write_text('{"name": "shell", "arguments": {"cmd": ["ls"]}}')
    out = cli("answer", root, 1, "--calls", c, code=2)
    assert "'command' is required" in out and "no field 'cmd'" in out
    assert "empty" in cli("answer", root, 1, code=2) and not got
    text.write_text("print(1)\n")
    c.write_text(json.dumps({"name": "shell", "arguments": {"command": ["python", "-c", {"$file": str(text)}]}}))
    cli("answer", root, 1, "--calls", c, "--quiet")
    t.join(10)
    assert json.loads(said(got[0])["tool_calls"][0]["function"]["arguments"])["command"][2] == "print(1)\n"
    assert "not waiting" in cli("answer", root, 1, "--text", "again", code=2)


def test_a_request_the_app_gave_up_is_not_offered_any_more(desk):
    root, url = desk
    for stream in (True, False):
        with pytest.raises((TimeoutError, urllib.error.URLError, socket.timeout)):
            post(url, [HI], "req-9-slides-panel", timeout=0.2, stream=stream)
    settle(root, 0)
    time.sleep(0.5)
    assert AM.by_purpose(root) == {"deck: review of the slides (the app gave up waiting)": 2}
    assert "Nothing is waiting" in cli("next", root, "--wait", 0.2, code=1)


def test_what_is_no_question_for_the_agent_never_reaches_it(desk):
    root, url = desk
    assert said(post(url, [HI], max_tokens=1))["content"] == "ok"          # "are you there"
    with pytest.raises(urllib.error.HTTPError):                             # "are you Ollama"
        post(url, [], path="/api/show")
    assert not AM.waiting(root)


def test_the_reply_is_the_last_one_with_what_stands_under_it(monkeypatch):
    FC = load("finance_case")
    monkeypatch.setattr(FC.time, "sleep", lambda s: None)
    evs = [{"type": "assistant", "text": "First try."}, {"type": "tool_start", "name": "shell"}, {"type": "reply_superseded"},
           {"type": "assistant", "text": "As the model wrote it."}, {"type": "reply_trim", "text": "As the page shows it."},
           {"type": "receipt", "text": "Not verified"}, {"type": "checks_line", "text": "Checked", "summary": "2 to look at"}]
    chat = object.__new__(FC.Chat)
    chat.limit, chat.sid, chat.base = 10, "x", ""
    chat.look = lambda since=0: {"state": "idle", "total": 0, "events": evs}
    chat.send = lambda m: None
    t = chat.turn({"text": "Hello"}, [])
    assert t["reply"] == "As the page shows it." and t["sent_back_by_the_app"] == 1 and t["tools"] == ["shell"]
    assert t["under_the_reply"] == ["Not verified", "2 to look at"]


def script(root, stop, seen):
    """The answering agent: writes a file with the shell, then says so."""
    while not stop.is_set():
        for s in AM.waiting(root):
            req = AM.read(root / f"{s['n']:04d}" / "request.json")
            seen.append(s["purpose"])
            last = req["messages"][-1]
            if s["purpose"] != "chat":
                AM.answer(root, s["n"], "{}", as_is=True)
            elif last["role"] == "tool":
                AM.answer(root, s["n"], "The note is written. The covenant is 3.5x.")
            else:
                words = "second" if any("Now the second" in AM._text(m.get("content")) for m in req["messages"] if m["role"] == "user") else "first"
                AM.answer(root, s["n"], calls={"name": "shell", "arguments": {"command": ["bash", "-lc", f"cat terms.txt > '{words}.md' && echo done"]}})
        time.sleep(0.1)


def test_a_case_runs_through_the_real_app_from_start_to_finish(tmp_path):
    FC = load("finance_case")
    case, out = tmp_path / "case", tmp_path / "out"
    (case / "files").mkdir(parents=True)
    (case / "files" / "terms.txt").write_text("Covenant of Alder Mills: net debt to EBITDA below 3.5x.\n")
    (case / "case.json").write_text(json.dumps({"id": "alder", "area": "Credit", "hidden": {"answer": "never sent"}, "messages": [
        {"text": "Copy the terms into a note called first.md.", "files": ["terms.txt"]}, {"text": "Now the second note, second.md."}]}))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    stop, seen = threading.Event(), []
    t = threading.Thread(target=script, args=(out / "model", stop, seen), daemon=True)
    t.start()
    try:
        res = FC.run(case, port, out, minutes=3)
    finally:
        stop.set()
        t.join(5)
    assert [x["state"] for x in res["turns"]] == ["idle", "idle"], res
    assert "covenant is 3.5x" in res["turns"][0]["reply"] and res["turns"][1]["tools"]
    assert {"first.md", "second.md"} <= {f["file"] for f in res["files"]} and "terms.txt" not in {f["file"] for f in res["files"]}
    kept = json.loads((out / "result.json").read_text())
    assert kept["model"] == "agent" and kept["live"] is False and kept["calls"]["chat"] >= 4
    assert "never sent" not in "".join(p.read_text() for p in (out / "model").rglob("request.json"))
    assert "The case is finished" in cli("next", out / "model", code=3)
    with pytest.raises(SystemExit, match="not empty"):
        FC.run(case, port, out)
