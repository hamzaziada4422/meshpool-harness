"""0.0.21: the terminal app's gaps against the desktop app (parity report): /retry, a message added to the running task,
undo of the conversation only, and /qa. Each runs the same Session action the app's button runs."""
import json
import types

import pytest

from meshpool_harness.agent import core
from meshpool_harness.agent import extras as EX
from meshpool_harness.agent import tui as T
from meshpool_harness.agent import tui_session as TS


def _term(lines):
    st = types.SimpleNamespace(dim=str, amber=str, cmd=str)
    return types.SimpleNamespace(st=st, p=lambda s="": lines.append(s), typeahead=[], on_steer=None,
                                 choose=lambda *a, **k: 0)


# ---------- adding to the running task -----------------------------------------------------------------------------
def test_a_plain_line_typed_while_the_agent_works_goes_to_the_running_task():
    lines, sent = [], []
    t = _term(lines)
    t.on_steer = lambda text: sent.append(text) or "added"
    t.typeahead = list("also add a test") + ["enter"]
    assert T.Terminal._typed_steer(t) is True
    assert sent == ["also add a test"] and t.typeahead == []
    assert "Added to the running task: also add a test" in lines[-1]


def test_backspace_and_a_paste_are_read_as_the_line_shows_them():
    sent = []
    t = _term([])
    t.on_steer = lambda text: sent.append(text) or "queued"
    t.typeahead = list("use pnpx") + ["backspace", "m", ("paste", " please"), "enter"]
    assert T.Terminal._typed_steer(t) is True and sent == ["use pnpm please"]


@pytest.mark.parametrize("keys", [list("/exit") + ["enter"], ["up", "enter"], list("half a line"), ["enter"]])
def test_commands_other_keys_and_unfinished_lines_wait_for_the_prompt(keys):
    sent = []
    t = _term([])
    t.on_steer = lambda text: sent.append(text) or "added"
    t.typeahead = list(keys)
    assert T.Terminal._typed_steer(t) is False and sent == [] and t.typeahead == keys


def test_a_line_that_cannot_be_added_waits_for_the_prompt():
    lines = []
    t = _term(lines)

    def fail(text):
        raise ValueError("the chat is closing")
    t.on_steer = fail
    t.typeahead = list("go on") + ["enter"]
    assert T.Terminal._typed_steer(t) is False
    assert t.typeahead == list("go on") + ["enter"] and "waits for the prompt" in lines[-1]


def test_the_session_steers_through_the_shared_chat_and_reports_how():
    calls = []
    s = types.SimpleNamespace(send=lambda text: calls.append(text) or {"queued": False, "added": True})
    sess = types.SimpleNamespace(s=s, agent=None)
    assert T.Session.steer(sess, "also update the docs") == "added" and calls == ["also update the docs"]
    s.send = lambda text: {"queued": True}
    assert T.Session.steer(sess, "then deploy") == "queued"


# ---------- /retry and undo of the conversation only ------------------------------------------------------------------
def test_retry_runs_the_apps_try_again():
    ran, lines = [], []
    fake = types.SimpleNamespace(term=_term(lines), s=types.SimpleNamespace(retry=lambda: ran.append("retry")),
                                 front=types.SimpleNamespace(run=lambda fn: fn()), _need_shared=lambda: True)
    TS.SharedCommands.cmd_retry(fake, "")
    assert ran == ["retry"]

    def none():
        raise ValueError("There is no message to send again.")
    fake.s.retry = none
    TS.SharedCommands.cmd_retry(fake, "")
    assert "no message to send again" in lines[-1]


def test_undo_chat_takes_back_the_conversation_and_leaves_the_files(monkeypatch):
    from meshpool_harness import chats
    calls, lines = [], []
    monkeypatch.setattr(chats, "session_action", lambda sid, act, b: calls.append((sid, act, b)) or {})
    fake = types.SimpleNamespace(term=_term(lines), s=types.SimpleNamespace(id="c1", cp=None),
                                 _need_shared=lambda: True, _turn_pick=lambda arg, title: int(arg or 1),
                                 _rebind=lambda: calls.append("rebind"))
    TS.SharedCommands.cmd_undo(fake, "3 chat")
    assert calls[0] == ("c1", "revert", {"turn": 3, "what": "chat"}) and calls[1] == "rebind"
    assert "files are unchanged" in lines[-1]


def test_the_new_commands_are_listed_and_have_handlers():
    names = {c[0] for c in T.COMMANDS}
    assert {"retry", "qa", "undo"} <= names
    for n in ("retry", "qa", "undo"):
        assert hasattr(T.Session, "cmd_" + n)


# ---------- /qa ---------------------------------------------------------------------------------------------------------
def test_qa_is_the_same_request_as_the_apps(tmp_path, monkeypatch):
    app_js = (core.Path(core.__file__).resolve().parents[1] / "ui" / "app.js").read_text(encoding="utf-8")
    assert "Do a UI and UX pass of" in EX.qa_prompt("") and "phone width (390x844)" in EX.qa_prompt("")
    assert "Do a UI and UX pass of the checkout page" in EX.qa_prompt("the checkout page")
    assert "Do not change any files." in app_js and "Do not change any files." in EX.qa_prompt("")
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_s")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    a = core.Agent(str(tmp_path), mode="auto")
    seen = []

    def post(base, key, body, stream):
        seen.append(body)
        return {"choices": [{"message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}],
                "usage": {}}, False
    a._post = post
    a.send("/qa the settings page")
    user = next(m["content"] for m in seen[0]["messages"] if m["role"] == "user")
    assert "Do a UI and UX pass of the settings page" in (user if isinstance(user, str) else json.dumps(user))
