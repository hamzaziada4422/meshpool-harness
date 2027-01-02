"""A deck or a financial model made on an economy model comes out thin, and nothing said so or let the person choose another
one for that work alone. "Model for decks and financial models" is empty at first, and empty changes nothing.

The names and prices of the models are made up."""
import json
import re
import threading
from pathlib import Path

import pytest

from meshpool_harness import config as C
from meshpool_harness.agent import office_jobs as OJ
from meshpool_harness.agent import office_mcp_server as O
from meshpool_harness.agent.core import Agent
from meshpool_harness.core import usage as U
from test_ws09_turns import A, mk, wait_for  # noqa: F401

UI = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"
PRICES = {"tin-lite": {"in": 0.05, "cached": 0.01, "out": 0.2}, "tin-mini": {"in": 0.08, "cached": 0.01, "out": 0.3},
          "oak-large": {"in": 6, "cached": 0.6, "out": 30}, "elm-large": {"in": 9, "cached": 0.9, "out": 45}}
BUILDS = ["Make a deck on the water cycle, 6 slides", "Build a DCF model for Falcon Foods in Excel"]
OTHER = ["What is the capital of France?", "Write a Word memo on the coffee market", "Which files are in this folder?",
         "Read report.pdf and tell me the revenue of 2025"]


@pytest.fixture
def prices(tmp_path, monkeypatch):
    f = tmp_path / "prices.json"
    f.write_text(json.dumps({"models": PRICES, "hosts": {}}))
    monkeypatch.setattr(U, "_TABLE_FILE", f)


@pytest.fixture
def ask(A, prices, monkeypatch):  # noqa: F811
    """ask(text, chat's model, setting) runs one message in a new chat: the models its own steps were sent to, its events."""
    lock = threading.Lock()

    def run(text, model="tin-lite", setting=None, scheduled=False):
        sent = []

        def post(self, base, key, body, stream, tok=None):
            with lock:
                if body.get("tools"):
                    sent.append(body["model"])
            return {"choices": [{"message": {"role": "assistant", "content": "Done."}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 2}}, False
        monkeypatch.setattr(Agent, "_post", post)
        C.write({"MESHPOOL_API_KEY": "mk-123456789", "MESHPOOL_BASE_URL": "http://127.0.0.1:9/v1", "MH_MODEL": model,
                 "MH_BUILD_MODEL": setting or ""})
        s = mk(A)
        s.set_mode("bypass")
        if scheduled:
            s.scheduled, s._system_send = {"id": "t1"}, True
        s.send(text)
        wait_for(lambda: s.state == "idle" and any(e["type"] == "turn_end" for e in s.events), 40, "the turn")
        assert sent, "the model was never asked"
        return set(sent), [e for e in s.events if e.get("type") == "stronger_model"]
    return run


def test_it_is_a_setting_and_empty_at_first():
    row = next(f for f in C.FIELDS if f[0] == "MH_BUILD_MODEL")
    assert row[1] == "Model for decks and financial models" and row[2] == ""
    assert "—" not in row[3] and "chat" in row[3].lower()


# ---- the chat's own turn -----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text", BUILDS + OTHER)
def test_empty_changes_nothing(ask, text):
    assert ask(text)[0] == {"tin-lite"}


@pytest.mark.parametrize("text", BUILDS)
def test_a_turn_that_makes_one_runs_on_the_model_chosen_for_it(ask, text):
    assert ask(text, setting="oak-large")[0] == {"oak-large"}


@pytest.mark.parametrize("text", OTHER)
def test_other_turns_stay_on_the_chats_model(ask, text):
    assert ask(text, setting="oak-large")[0] == {"tin-lite"}


# ---- the engine's job --------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("engine,setting,chat,used", [
    ("slides", "", "tin-lite", "tin-lite"), ("slides", "", None, None), ("slides", "oak-large", "tin-lite", "oak-large"),
    ("slides", "oak-large", None, "oak-large"), ("docs", "oak-large", "tin-lite", "tin-lite"), ("data", "oak-large", "tin-lite", "tin-lite"),
    ("data", "", None, None)])
def test_the_job_is_started_with_the_right_model(tmp_path, monkeypatch, engine, setting, chat, used):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_BUILD_MODEL", setting)
    monkeypatch.setattr(OJ, "JOBS", {})
    monkeypatch.setattr(O, "JOBS", OJ.JOBS)
    monkeypatch.setattr(O, "_project", lambda: tmp_path)
    monkeypatch.setattr(O, "_scope", lambda: "chat-m")
    monkeypatch.setattr(OJ, "run", lambda jid, *a, **k: (OJ.JOBS[jid].update(done=1.0), OJ.JOBS[jid]["event"].set()))
    monkeypatch.setattr(O._CALL, "model", chat, raising=False)
    try:                                                                   # nothing is built: only the command is looked at
        O._engine(engine, "A deck on the water cycle for the board", [])
    except Exception as e:  # noqa: BLE001 - its report has nothing to report on
        assert OJ.JOBS, e
    job, = OJ.JOBS.values()
    cmd = job["cmd"]
    assert (cmd[cmd.index("--model") + 1] if "--model" in cmd else None) == used


# ---- the notice --------------------------------------------------------------------------------------------------------------
def test_an_economy_model_is_named_once_on_this_computer(ask):
    first, again = ask(BUILDS[0])[1], ask(BUILDS[1])[1]
    assert len(first) == 1 and first[0]["have"] == "tin-lite" and first[0]["offer"] in ("", "oak-large", "elm-large")
    assert again == []
    assert len(ask(BUILDS[0], model="tin-mini")[1]) == 1                   # another model: that one is named once too


@pytest.mark.parametrize("why,kw", [("a strong model", {"model": "oak-large"}), ("a price nobody knows", {"model": "ash-unknown"}),
                                    ("the person chose one", {"setting": "oak-large"}), ("nobody is there", {"scheduled": True})])
def test_and_not_where_there_is_nothing_to_say(ask, why, kw):
    assert ask(BUILDS[0], **kw)[1] == []


@pytest.mark.parametrize("text", OTHER)
def test_nor_for_other_work(ask, text):
    assert ask(text)[1] == []


def test_the_page_has_the_words_in_both_languages():
    js = (UI / "app.js").read_text(encoding="utf-8")
    assert 'case "stronger_model"' in js and "MH_BUILD_MODEL" in js
    en, ar = (json.loads((UI / "strings" / f"{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar"))
    keys = [k for k, v in en.items() if re.search(r"next (deck|build)", v, re.I) and k in js]
    assert keys and all(re.search("[\u0600-\u06ff]", ar.get(k, "")) for k in keys)
