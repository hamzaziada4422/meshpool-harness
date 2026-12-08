"""Golden: a deck build keeps a timeline of its steps, never repeats a one-time stage, stops starting review rounds
once its wall-clock budget is spent, and ships what it has (Dec 2026: a deck took 45 minutes after "2 to 5 minutes")."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from engines.forge import build as B  # noqa: E402
from engines.forge import timeline as TLN  # noqa: E402
from test_forge_panel import BRIEF, Stub, _scores, live  # noqa: E402,F401

ONCE = ("planning the storyline", "working out what the facts mean", "checking that every line reads clearly")


def _improving(who, target, text, n):
    if target == "storyboard":
        return {"scores": _scores(who, target, 9), "headline": "Ready"}
    return {"scores": _scores(who, target, 5 + n * 0.5), "issues": [
        {"severity": "major", "scope": "content", "where": "slide 2", "issue": f"round {n} issue", "fix": "improve it"}]}


def _kinds(tl):
    out = {}
    for s in tl["steps"]:
        out[s["kind"]] = out.get(s["kind"], 0) + 1
    return out


def test_the_timeline_lists_every_step_and_one_time_stages_run_once(live, tmp_path, monkeypatch):
    monkeypatch.setenv("MH_DECK_BUDGET_S", "0")
    monkeypatch.setenv("MH_REVIEW_ROUNDS", "4")
    res = B.build(BRIEF, str(tmp_path), slides_wanted=4, client=Stub(_improving), rules=live, task_id="t")
    tl = json.loads((tmp_path / "timeline.json").read_text())
    assert tl == res["timeline"] and tl["steps"] and all("secs" in s for s in tl["steps"])
    k = _kinds(tl)
    for name in ONCE:
        assert k.get(name, 0) <= 1, f"{name!r} repeated: {k}"
    assert k.get("reviewers read the deck", 0) <= 4                 # the round cap, never more
    assert tl["total_s"] < 120                                        # the mock model answers at once: no hidden waits


def test_past_the_budget_no_new_review_round_starts_and_the_cut_is_recorded(live, tmp_path, monkeypatch):
    monkeypatch.setenv("MH_DECK_BUDGET_S", "0.000001")
    monkeypatch.setenv("MH_REVIEW_ROUNDS", "10")
    res = B.build(BRIEF, str(tmp_path), slides_wanted=4, client=Stub(_improving), rules=live, task_id="t")
    rv = json.loads((tmp_path / "review.json").read_text())
    assert len(rv["rounds"]) == 1                                     # the first review always runs, then the budget stops it
    assert "deck review" in res["timeline"]["cut"]
    assert (tmp_path / "slides.json").exists() and Path(res["pptx"]).exists()   # a file always comes out


def test_the_estimate_matches_the_budget():
    js = (Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui" / "chat.js").read_text()
    assert "usually 2 to 5 minutes, " not in js and "usually 10 to 15 minutes" in js


def test_a_model_call_that_hangs_is_retried_once_then_fails_clearly():
    import threading
    calls = []

    class Hang:
        def chat(self, **kw):
            calls.append(1)
            threading.Event().wait(5)                                 # never answers within the limit
            return {}
    g = TLN.GuardedClient(Hang(), call_s=0.1)
    with pytest.raises(TLN.TimedOut, match="did not answer within"):
        g.chat(model="m", messages=[])
    assert len(calls) == 2                                            # one retry, then the clear failure

    class Ok:
        n = 0

        def chat(self, **kw):
            Ok.n += 1
            if Ok.n == 1:
                threading.Event().wait(5)
            return {"ok": 1}
    assert TLN.GuardedClient(Ok(), call_s=0.1).chat(model="m") == {"ok": 1}     # the retry answers: no failure
    with pytest.raises(ValueError):                                              # a real error passes through untouched
        class Bad:
            def chat(self, **kw):
                raise ValueError("x")
        TLN.GuardedClient(Bad(), call_s=1).chat(model="m")


def test_a_deck_still_ships_when_every_model_call_hangs(live, tmp_path, monkeypatch):
    import threading

    class Dead:
        def chat(self, **kw):
            threading.Event().wait(5)
    import time
    monkeypatch.setenv("MH_DECK_CALL_S", "0.05")
    t0 = time.monotonic()
    try:
        B.build(BRIEF, str(tmp_path), slides_wanted=4, client=Dead(), rules=live, task_id="t")
    except Exception as e:                                            # a clear failure, never a hang
        assert "did not answer" in str(e) or "no JSON" in str(e), str(e)[:200]
    assert time.monotonic() - t0 < 60


def test_a_simple_deck_gets_one_review_round_and_a_short_budget(live, tmp_path, monkeypatch):
    monkeypatch.delenv("MH_REVIEW_ROUNDS", raising=False)
    monkeypatch.delenv("MH_DECK_BUDGET_S", raising=False)
    res = B.build(BRIEF + "\n[simple deck]", str(tmp_path), slides_wanted=4, client=Stub(_improving), rules=live, task_id="t")
    rv = json.loads((tmp_path / "review.json").read_text())
    assert len(rv["rounds"]) == 1 and res["timeline"]["budget_s"] == 420
    assert "[simple deck]" not in json.dumps(json.loads((tmp_path / "slides.json").read_text()))


def test_make_deck_marks_only_a_plain_short_ask_as_simple(monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    sent = []
    monkeypatch.setattr(O, "_engine", lambda kind, brief, files, save_as=None: sent.append(brief) or ("ok", False))
    monkeypatch.setenv("MH_ASK_AUTO", "1")
    O.make_deck("Make a PowerPoint about the water cycle", brief_ok=True)
    O.make_deck("Make a deck on Q3 revenue of 120m", brief_ok=True)
    assert "[simple deck]" in sent[0] and "[simple deck]" not in sent[1]
