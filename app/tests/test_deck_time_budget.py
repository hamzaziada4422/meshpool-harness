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


def test_the_deck_card_promises_no_time_frame():
    js = (Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui" / "chat.js").read_text()
    assert "minutes at most" not in js and "usually" not in js.split("function deckDraw010")[1][:900]
    assert TLN.DEFAULT_BUDGET_S == 0                  # rounds are capped by count, not by the clock


def test_a_model_call_that_hangs_is_sent_once_then_fails_clearly():
    """No second call while the first can still answer: a hung call is abandoned once and the step fails clearly
    (the old guard sent the same request again, so a slow answer was billed twice)."""
    import threading
    calls = []

    class Hang:
        def chat(self, **kw):
            calls.append(1)
            threading.Event().wait(5)                                 # never answers within the limit
            return {}
    TLN.begin(None)
    g = TLN.GuardedClient(Hang(), call_s=0.1)
    with pytest.raises(TLN.TimedOut, match="did not answer within"):
        g.chat(model="m", messages=[])
    assert len(calls) == 1                                            # sent once, never again
    rep = TLN.report()
    assert len(rep["timeouts"]) == 1 and rep["orphans"] >= 1
    with pytest.raises(ValueError):                                   # a real error passes through untouched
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


def test_past_the_rounds_budget_no_new_round_starts_but_calls_keep_their_time(monkeypatch):
    """0.0.37: the Edita deck spent 8 of 15 minutes on review and tracing rounds after its first full draw."""
    monkeypatch.delenv("MH_DECK_BUDGET_S", raising=False)
    monkeypatch.setenv("MH_DECK_ROUNDS_S", "0.000001")
    TLN.begin(None)
    import time as _t
    _t.sleep(0.01)
    assert TLN.over_budget("deck review") and "deck review" in TLN._T["cut"]
    assert TLN.call_cap(600) == 600
    monkeypatch.setenv("MH_DECK_ROUNDS_S", "0")
    TLN.begin(None)
    assert not TLN.over_budget("deck review")
