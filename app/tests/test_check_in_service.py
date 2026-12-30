"""A small change while the model service is busy, out, silent or says nothing: one line about that and then an end or the answer,
and never a check-in on top of it. Real sessions; the service is a script on this computer, and minutes are seconds here."""
import json
import socket
import time
from pathlib import Path

import pytest

from meshpool_harness import config as C
from meshpool_harness.agent import check_in as CI
from meshpool_harness.agent.core import Agent
from test_stop_hangs_up import serve  # noqa: F401
from test_stop_now import _said
from test_ws09_turns import A, mk  # noqa: F401

PROBE = Agent._probe                     # the real one: conftest.py puts another in its place for every test
ASK = "In plan.xlsx change cell B4 to 120"
UI = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"


@pytest.fixture
def ask(A, serve, monkeypatch):  # noqa: F811
    """ask(script): the turn of a small change, with the file open in another program and a card due after two seconds."""
    from openpyxl import Workbook
    monkeypatch.setenv("MH_STALL_S", "2")
    monkeypatch.setattr(CI, "AFTER_S", 2.0)
    Workbook().save(Path(A.PROJ) / "plan.xlsx")
    (Path(A.PROJ) / "~$plan.xlsx").write_text("x")

    def go(script, url="", scheduled=False):
        srv = serve(script)
        C.write({"MESHPOOL_API_KEY": "mk-123456789", "MESHPOOL_BASE_URL": url or srv.url, "MH_MODEL": "stand-in"})
        s = mk(A)
        s.set_mode("bypass")
        A.LIVE[s.id] = s
        if scheduled:
            s.scheduled, s._system_send = {"id": "t1"}, True
        s.send(ASK)
        s.waits, end = [], time.time() + 45
        while time.time() < end and not (_said(s, "turn_end") and s.state == "idle"):
            s.waits.append(s.view(10 ** 9)["rate_wait"])
            time.sleep(0.1)
        assert s.state == "idle" and _said(s, "turn_end"), "it did not end"
        return s
    return go


def _busy(until):
    def script(n, h):
        if time.time() > until:
            h.headers_out()
            h.say("B4 is 120 now.")
            return h.end()
        body = json.dumps({"error": {"message": "Too many requests", "type": "rate_limit_error"}}).encode()
        h.send_response(429)
        h.send_header("Content-Length", str(len(body)))
        h.end_headers()
        h.wfile.write(body)
        return "done"
    return script


def test_refused_for_a_while_it_waits_says_so_and_goes_on(ask, monkeypatch):
    monkeypatch.setenv("MH_RATE_LIMIT_WAIT_S", "40")
    s = ask(_busy(time.time() + 8))
    assert any(w and w["why"] == "busy" for w in s.waits)                  # what the page counts down
    assert any(e["text"] == "B4 is 120 now." for e in _said(s, "assistant")) and not _said(s, "error") and not _said(s, "checkin")


@pytest.mark.parametrize("scheduled", [False, True], ids=["in a chat", "a scheduled run"])
def test_refused_for_good_it_ends_with_a_plain_sentence_and_no_check_in(ask, monkeypatch, scheduled):
    monkeypatch.setenv("MH_RATE_LIMIT_WAIT_S", "6")
    monkeypatch.setenv("MH_AUTO_RESUME", "0")
    s = ask(_busy(time.time() + 900), scheduled=scheduled)
    err = _said(s, "error")[-1]
    assert err["again"] and not _said(s, "checkin") and "Traceback" not in err["text"]


@pytest.mark.parametrize("url", ["http://127.0.0.1:9", "https://api.falcon-foods.invalid/v1"], ids=["nobody there", "no internet"])
def test_a_service_that_is_gone_is_said_once_and_ends(ask, monkeypatch, url):
    monkeypatch.setenv("MH_RECOVER_MIN", "0.1")
    monkeypatch.setattr(Agent, "_probe", PROBE)
    s = ask(lambda n, h: None, url=url)
    assert _said(s, "error")[-1]["again"] and "reach" in _said(s, "error")[-1]["text"] and not _said(s, "checkin")


def test_a_connection_that_drops_goes_on(ask, monkeypatch):
    monkeypatch.setattr(CI, "AFTER_S", 600)

    def script(n, h):
        h.headers_out()
        if n < 2:
            h.say("Cell ")
            h.connection.shutdown(socket.SHUT_RDWR)
            return "done"
        h.say("B4 is 120 now.")
        return h.end()
    s = ask(script)
    assert any(e["text"] == "B4 is 120 now." for e in _said(s, "assistant")) and not _said(s, "error")


def test_nothing_at_all_is_said_in_the_sentence_the_page_knows(ask, monkeypatch):
    monkeypatch.setattr(CI, "AFTER_S", 600)
    s = ask(lambda n, h: (h.headers_out(), h.end())[-1])
    en, ar = (json.loads((UI / "strings" / f"{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar"))
    # the page finds the Arabic by the exact English words ("or switch to another model" was shown in English)
    assert _said(s, "error")[-1]["text"] == en["err.empty"] and ar["err.empty"]


def test_a_model_that_takes_long_is_waited_for_with_the_card_standing(ask):
    def script(n, h):
        h.headers_out()
        time.sleep(5)
        h.say("B4 is 120 now.")
        return h.end()
    s = ask(script)
    assert any(e["text"] == "B4 is 120 now." for e in _said(s, "assistant")) and len(_said(s, "checkin")) == 1
