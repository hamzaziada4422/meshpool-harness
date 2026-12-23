"""Try again on a reply that hangs: what is finished stays finished. A mail went out twice and a message added meanwhile
was lost, because the whole request ran once more. Real chat, scripted model, a mailbox over MCP (testkit/mock_mcp_http)."""
import json
import sys
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "testkit"))
import mock_mcp_http as MB  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent.mcp import Manager  # noqa: E402
from test_rescore2_behaviour import _idle, _until, chat, home  # noqa: E402,F401

SEND = "mcp__mailbox__send_mail"


@pytest.fixture
def mailbox():
    MB.SENT.clear()
    MB.DELAY[0] = 0.0
    srv = ThreadingHTTPServer(("127.0.0.1", 0), MB.H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield {"mailbox": {"url": f"http://127.0.0.1:{srv.server_address[1]}/mcp", "headers": {"Authorization": MB.TOKEN}}}
    MB.DELAY[0] = 0.0
    srv.shutdown()


def _call(name, args):
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": f"c{time.time_ns()}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


def _open(chat, monkeypatch, model, mode, mailbox=None):
    """A chat whose model is `model(n, messages)`: a message, or None for a reply that never comes. Permission cards are
    answered with yes, as a person would."""
    A, proj, made = chat
    seen = []

    def post(self_, base, key, body, stream):
        n = len(seen)
        seen.append(json.loads(json.dumps(body["messages"])))
        out = model(n, seen[-1])
        while out is None:
            self_._check_stop()
            time.sleep(0.05)
        return {"choices": [{"message": out, "finish_reason": "stop"}], "usage": {"prompt_tokens": 9, "completion_tokens": 3}}, False
    monkeypatch.setattr(core.Agent, "_post", post)
    v = A.create({"kind": "code", "harness": "meshpool-code", "task": "send the mail", "workdir": str(proj), "mode": mode})
    made.append(v["id"])
    s = A.LIVE[v["id"]]
    if mailbox:
        s.mcp = s.agent.mcp = Manager(roots=[str(proj)], extra=mailbox).start(timeout=20)
        assert s.mcp.has(SEND)

    def yes():
        while A.LIVE.get(s.id) is s:
            for aid in list(s.pendings):
                s.answer(aid, "yes")
            time.sleep(0.05)
    threading.Thread(target=yes, daemon=True).start()
    return A, s, seen


def _users(s):
    return [e["text"] for e in s.events if e.get("type") == "user"]


def _said(messages):
    return json.dumps(messages, ensure_ascii=False)


@pytest.mark.parametrize("mode", ["ask", "auto", "bypass"])
def test_a_mail_that_went_out_does_not_go_out_again(chat, monkeypatch, mailbox, mode):
    def model(n, ms):
        if not any(m["role"] == "tool" for m in ms):
            return _call(SEND, {"to": "Ann", "subject": "Invoice"})
        return None if n == 1 else {"role": "assistant", "content": "The mail is sent."}
    A, s, seen = _open(chat, monkeypatch, model, mode, mailbox)
    s.send("Send the invoice to Ann")
    assert _until(lambda: len(seen) == 2, 30)
    A.session_action(s.id, "retry", {})
    assert _until(lambda: any(e.get("text") == "The mail is sent." for e in s.events), 30), s.events[-6:]
    _idle(s)
    assert len(MB.SENT) == 1, MB.SENT
    assert _users(s)[0] == "Send the invoice to Ann"
    assert any(m["role"] == "tool" and "Mail sent to Ann" in str(m["content"]) for m in seen[-1])   # the model knows
    assert not any(e.get("type") == "question" for e in s.events)      # nothing is unsure: nobody is asked
    assert "Send a message to continue" not in json.dumps(s.events)     # it goes on by itself


def test_a_finished_step_of_any_kind_is_not_done_again(chat, monkeypatch):
    def model(n, ms):
        if not any(m["role"] == "tool" for m in ms):
            return _call("bash", {"command": "echo once >> done.log"})
        return None if n == 1 else {"role": "assistant", "content": "Finished."}
    A, s, seen = _open(chat, monkeypatch, model, "bypass")
    s.send("log it")
    assert _until(lambda: len(seen) == 2, 30)
    A.session_action(s.id, "retry", {})
    assert _until(lambda: len(seen) == 3, 30)
    _idle(s)
    assert sum(p.read_text().count("once") for p in Path(s.workdir).rglob("done.log")) == 1


def test_a_message_added_meanwhile_stays_in_the_chat_and_in_the_request(chat, monkeypatch):
    def model(n, ms):
        if n == 0:                                    # long enough to add a message
            assert _until(lambda: s.agent.has_steers(), 20)
            return _call("bash", {"command": "ls"})
        return None if n == 1 else {"role": "assistant", "content": "Voila."}
    A, s, seen = _open(chat, monkeypatch, model, "bypass")
    s.send("write the plan")
    assert _until(lambda: len(seen) == 1, 30)
    s.send("and in French")
    assert _until(lambda: len(seen) == 2, 30)
    A.session_action(s.id, "retry", {})
    assert _until(lambda: len(seen) == 3, 30)
    _idle(s)
    assert "and in French" in _said(seen[-1]) and "and in French" in _users(s), _users(s)


def test_a_message_added_before_anything_was_done_stays_too(chat, monkeypatch):
    def model(n, ms):
        return None if n == 0 else {"role": "assistant", "content": "Voila."}
    A, s, seen = _open(chat, monkeypatch, model, "auto")
    s.send("write the plan")
    assert _until(lambda: len(seen) == 1, 30)
    s.send("and in French")
    A.session_action(s.id, "retry", {})
    assert _until(lambda: len(seen) == 2, 30)
    _idle(s)
    assert "and in French" in _said(seen[-1]) and "and in French" in _users(s)


@pytest.mark.parametrize("mode", ["ask", "auto", "bypass"])
@pytest.mark.parametrize("again", [False, True])
def test_a_mail_that_may_have_gone_out_is_asked_about_first(chat, monkeypatch, mailbox, mode, again):
    MB.DELAY[0] = 60.0                                # the mail is out; the answer never comes

    def model(n, ms):
        if n == 0:
            return _call(SEND, {"to": "Ann", "subject": "Invoice"})
        if again and n == 1:
            return _call(SEND, {"to": "Ann", "subject": "Invoice"})
        return {"role": "assistant", "content": "All right."}
    A, s, seen = _open(chat, monkeypatch, model, mode, mailbox)
    s.send("Send the invoice to Ann")
    assert _until(lambda: len(MB.SENT) == 1, 30)
    A.session_action(s.id, "retry", {})
    q = _until(lambda: next((e for e in s.events if e.get("type") == "question"), None), 30)
    assert q and q["questions"][0]["question"] == "The mail to Ann may have been sent already. Send it again?", s.events[-6:]
    time.sleep(0.5)
    assert len(seen) == 1 and s.state == "waiting"      # nothing goes on before the person has said
    MB.DELAY[0] = 0.0
    labels = [o["label"] for o in q["questions"][0]["options"]]
    s.reply(q["id"], [{"selected": [labels[1 if again else 0]], "other": ""}])
    assert _until(lambda: any(e.get("text") == "All right." for e in s.events), 30), s.events[-6:]
    _idle(s)
    assert len(MB.SENT) == (2 if again else 1), MB.SENT
    result = next(m for m in seen[1] if m["role"] == "tool")["content"]
    assert "may or may not have gone through" in result and "Not run" not in result, result
    told = str(seen[1][-1]["content"])
    assert ("said to do it again" if again else "Do not do it again") in told, told


def test_a_look_that_was_still_running_goes_on_without_a_question(chat, monkeypatch, mailbox):
    MB.DELAY[0] = 60.0

    def model(n, ms):
        return _call("mcp__mailbox__list_mail", {}) if n == 0 else {"role": "assistant", "content": "Two mails."}
    A, s, seen = _open(chat, monkeypatch, model, "bypass", mailbox)
    s.send("what is in my mailbox?")
    assert _until(lambda: s.agent._open_calls, 30)
    time.sleep(0.5)
    A.session_action(s.id, "retry", {})
    assert _until(lambda: len(seen) == 2, 30)
    _idle(s)
    assert not any(e.get("type") == "question" for e in s.events)


def test_try_again_that_comes_just_as_the_work_is_done_starts_nothing(chat, monkeypatch, mailbox):
    def model(n, ms):
        return _call(SEND, {"to": "Ann"}) if n == 0 else {"role": "assistant", "content": "The mail is sent."}
    A, s, seen = _open(chat, monkeypatch, model, "auto", mailbox)
    s.send("Send the invoice to Ann")
    assert _until(lambda: len(seen) == 2, 30)
    _idle(s)
    assert A.session_action(s.id, "retry", {})["sent"] == {"retrying": False, "finished": True}
    time.sleep(0.5)
    assert len(MB.SENT) == 1 and len(seen) == 2 and s.state == "idle"


def test_after_stop_the_history_does_not_say_that_a_started_mail_was_not_sent(chat, monkeypatch, mailbox):
    MB.DELAY[0] = 60.0

    def model(n, ms):
        return _call(SEND, {"to": "Ann"}) if n == 0 else {"role": "assistant", "content": "I will look first."}
    A, s, seen = _open(chat, monkeypatch, model, "auto", mailbox)
    s.send("Send the invoice to Ann")
    assert _until(lambda: len(MB.SENT) == 1, 30)
    s.stop()
    _idle(s)
    s.send("go on")
    _idle(s)
    result = next(m for m in seen[-1] if m["role"] == "tool")["content"]
    assert "may or may not have gone through" in result and "Not run" not in result, result


@pytest.mark.parametrize("cmd,left", [
    ("ls -la", False), ("python3 build.py", False), ("cat notes.txt > copy.txt", False), ("zip -q a.zip notes.txt", False),
    ("git commit -m 'send the mail via curl'", False), ("git fetch", False), ("pip install pandas", False),
    ("curl -s https://example.com/data.csv -o data.csv", False),
    ("curl -X POST https://example.com -d '{}'", True), ("git push", True), ("sendmail ann@example.com < m.txt", True),
    ("python3 send.py", True), ("python3 gone.py", True), ("scp a.txt host:", True), ("aws s3 cp a.txt s3://b", True)])
def test_which_commands_may_have_left_the_computer(tmp_path, cmd, left):
    from meshpool_harness.agent import outside as OUT
    (tmp_path / "build.py").write_text("print(1)\n")
    (tmp_path / "send.py").write_text("import smtplib\nsmtplib.SMTP('x').sendmail('a', 'b', 'c')\n")
    assert OUT.command_leaves(cmd, tmp_path) is left
