"""A small change to a file, and after ten minutes no file has changed: a cell in a workbook took 2 hours 44 minutes, and the
chat showed steps going by. The person is told what was tried and what stands in the way, and can keep going, have what
there is, or stop. The work goes on meanwhile: nothing ends because of the clock.

Real sessions and the real agent; the model is a script on this computer. The ten minutes are three seconds here."""
import json
import re
import threading
import time
from pathlib import Path

import pytest

from meshpool_harness import capabilities as CAP
from meshpool_harness import config as C
from test_stop_hangs_up import serve  # noqa: F401
from test_stop_now import _call, _said  # noqa: F401
from test_ws09_turns import A, idle, mk, wait_for  # noqa: F401

UI = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"
SMALL = ["Fix the typo on slide 3 of board.pptx", "In plan.xlsx change cell B4 to 120", "Dans plan.xlsx, change la cellule B4 à 120",
         "غير الخلية في plan.xlsx (change B4 to 120)"]
NOT_SMALL = ["Make a deck on the water cycle", "Build a DCF for Falcon Foods in a new workbook", "What does plan.xlsx say about 2026?",
             "Read the three reports in this folder and tell me which supplier is the cheapest", "أنشئ عرضا عن دورة المياه",
             "Écris un rapport Word sur le marché du café"]


def test_the_ten_minutes_are_ten_minutes():
    from meshpool_harness.agent import check_in as CI
    assert CI.AFTER_S == 600 and CI.AGAIN_S == 1200


@pytest.fixture
def chat(A, serve, monkeypatch):  # noqa: F811
    """chat(steps) opens a chat whose model makes `steps` calls that only look, one each 0.3 s, and then says "Done."."""
    try:
        from meshpool_harness.agent import check_in as CI
    except ImportError:
        CI = None                                                          # not there yet: every test here says so by itself
    monkeypatch.setenv("MH_STALL_S", "2")                                  # its thread looks each half second
    proj = Path(A.PROJ)
    from openpyxl import Workbook
    from pptx import Presentation
    Presentation().save(proj / "board.pptx")
    Workbook().save(proj / "plan.xlsx")

    def open_(steps=20, act=None, after=3.0):
        if CI:
            monkeypatch.setattr(CI, "AFTER_S", after)
            monkeypatch.setattr(CI, "AGAIN_S", 2 * after)

        def script(n, h):
            h.headers_out()
            if n < steps and h_tools(srv, n):
                time.sleep(0.3)
                return _call(h, *(act(n) if act and act(n) else ("bash", {"command": f"echo looking at part {n}; ls"})), cid=f"c{n}")
            h.say("Done.")
            return h.end()
        srv = serve(script)
        C.write({"MESHPOOL_API_KEY": "mk-123456789", "MESHPOOL_BASE_URL": srv.url, "MH_MODEL": "stand-in"})
        s = mk(A)
        s.set_mode("bypass")
        s.srv, s.proj = srv, proj
        A.LIVE[s.id] = s
        return s
    return open_


def h_tools(srv, n):
    return "Tools are off" not in json.dumps(srv.asked[n][-2:])


def _over(s, t=40):
    wait_for(lambda: s.state == "idle" and _said(s, "turn_end"), t, "the turn")


@pytest.mark.parametrize("ask", SMALL)
def test_a_small_change_that_changes_nothing_is_said_once(chat, ask):
    assert CAP.edits(ask)                                                  # the app's own reading of the request
    s = chat()
    s.send(ask)
    _over(s)
    card, = _said(s, "checkin")
    assert card["id"] and isinstance(card["mins"], int) and card["blocked"].strip()
    assert 1 <= len(card["tried"]) <= 3 and all(x.strip() and "\n" not in x and len(x) < 160 for x in card["tried"])
    words = " ".join([*card["tried"], card["blocked"]])
    assert not re.search(r"[—–]|MH_|tool_|Traceback|\{", words), words
    assert any(e["text"] == "Done." for e in _said(s, "assistant")) and not _said(s, "interrupted")      # to its own end
    assert len(s.srv.asked) >= 21


@pytest.mark.parametrize("ask", NOT_SMALL)
def test_other_work_is_never_asked_about(chat, ask):
    assert not CAP.edits(ask)
    s = chat()
    s.send(ask)
    _over(s)
    assert not _said(s, "checkin")


def test_nor_is_a_change_that_was_made(chat):
    s = chat(26, act=lambda n: ("bash", {"command": "printf x >> plan.xlsx"}) if n == 0 else None, after=6.0)
    s.send("In plan.xlsx change cell B4 to 120")
    _over(s)
    assert (s.proj / "plan.xlsx").read_bytes().endswith(b"x") and not _said(s, "checkin")


def test_nor_a_quick_one(chat):
    s = chat(1, after=15.0)
    s.send("In plan.xlsx change cell B4 to 120")
    _over(s)
    assert not _said(s, "checkin")


@pytest.mark.parametrize("why", ["a scheduled run", "a goal", "a question to the person"])
def test_nor_where_nobody_is_there_or_the_chat_waits_for_them(chat, why):
    s = chat()
    if why == "a scheduled run":
        s.scheduled, s._system_send = {"id": "t1"}, True                   # as the scheduler sends it
    elif why == "a goal":
        s._goal_turn_start = lambda text: (setattr(s, "_goal_turn", True), setattr(s.agent, "goal_active", True), False)[-1]
    else:
        real = s.srv.script
        s.srv.script = lambda n, h: (setattr(s.agent, "_awaiting_user", True), real(n, h))[-1]
    s.send("In plan.xlsx change cell B4 to 120")
    _over(s)
    assert not _said(s, "checkin")


def test_a_build_that_runs_is_no_wait(chat, monkeypatch, tmp_path):
    from meshpool_harness.agent import office_jobs as OJ
    monkeypatch.setattr(OJ, "JOBS", {})
    s = chat()
    OJ.JOBS["j1"] = {"engine": "slides", "scope": s.id, "started": time.time(), "out": tmp_path, "event": threading.Event()}
    s.send("Fix the typo on slide 3 of board.pptx")
    _over(s)
    assert not _said(s, "checkin")


# ---- what the person answers -------------------------------------------------------------------------------------------------
def _card(s, n=1):
    wait_for(lambda: len(_said(s, "checkin")) >= n, 20, "the card")
    return _said(s, "checkin")[n - 1]


def test_keep_going_asks_again_only_after_the_longer_time(chat, A):  # noqa: F811
    s = chat(50)
    s.send("In plan.xlsx change cell B4 to 120")
    one = _card(s)
    t0 = time.time()
    A.session_action(s.id, "checkin", {"id": one["id"], "choice": "keep"})
    two = _card(s, 2)
    assert time.time() - t0 >= 5 and two["id"] != one["id"]
    _over(s)
    assert not _said(s, "interrupted") and any(e["text"] == "Done." for e in _said(s, "assistant"))


def test_have_what_there_is_gets_one_answer_and_no_more_steps(chat, A):  # noqa: F811
    s = chat(200)
    s.send("In plan.xlsx change cell B4 to 120")
    A.session_action(s.id, "checkin", {"id": _card(s)["id"], "choice": "have"})
    n = len(s.srv.asked)
    _over(s, 15)
    assert len(s.srv.asked) <= n + 3, "it went on working"
    assert _said(s, "assistant")[-1]["text"].strip()
    assert not s.agent.root.joinpath("plan (draft).xlsx").exists()


def test_stop_stops(chat, A):  # noqa: F811
    s = chat(200)
    s.send("In plan.xlsx change cell B4 to 120")
    A.session_action(s.id, "checkin", {"id": _card(s)["id"], "choice": "stop"})
    idle(s, 10)
    assert _said(s, "interrupted")


def test_an_answer_that_comes_too_late_or_twice_does_nothing(chat, A):  # noqa: F811
    s = chat()
    s.send("In plan.xlsx change cell B4 to 120")
    card = _card(s)
    _over(s)
    for choice in ("stop", "stop", "have", "nonsense"):
        try:
            A.session_action(s.id, "checkin", {"id": card["id"], "choice": choice})
        except ValueError as e:
            assert "no longer" in str(e) or "over" in str(e) or choice == "nonsense", e
    n = len(s.events)
    s.srv.script = lambda i, h: (h.headers_out(), h.say("Paris."), h.end())[-1]
    s.send("Capital?")
    wait_for(lambda: s.state == "idle" and any(e.get("text") == "Paris." for e in s.events[n:]), 20, "the next answer")
    assert not [e for e in s.events[n:] if e["type"] in ("interrupted", "checkin")]


def test_the_card_is_in_the_page_in_both_languages():
    js = (UI / "app.js").read_text(encoding="utf-8")
    assert 'case "checkin"' in js and "/checkin" in js
    en, ar = (json.loads((UI / "strings" / f"{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar"))
    keys = [k for k in en if k.startswith("checkin.")]
    assert len(keys) >= 4 and all(re.search("[\u0600-\u06ff]", ar.get(k, "")) for k in keys)
    assert not [en[k] for k in keys if re.search("[—–]", en[k])]
