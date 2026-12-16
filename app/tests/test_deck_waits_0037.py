"""0.0.37: a deck build sat through reviewer timeouts model after model, and its progress read "starting" for nine
minutes on every status call (Edita deck, 0.0.36)."""
import time

from engines.forge import critics


def test_a_reviewer_that_timed_out_is_not_asked_again_on_another_model(monkeypatch):
    asked = []

    def review(client, persona, target, material, m, **_):
        asked.append(m)
        raise TimeoutError("timed out after 300 s")

    monkeypatch.setattr(critics.P, "review", review)
    from meshpool_harness.core import modelcaps as MC
    monkeypatch.setattr(MC, "is_missing", lambda *a, **k: False)
    r = critics.review_one(None, "partner", "deck", {}, ["m1", "m2", "m3"], timeout=5)
    assert asked == ["m1"] and r["status"] == "not_run"


def test_a_reviewer_that_answered_badly_tries_the_next_model(monkeypatch):
    asked = []

    def review(client, persona, target, material, m, **_):
        asked.append(m)
        if m == "m1":
            return {"persona": persona, "target": target, "status": "error", "error": "unparseable reply"}
        return {"persona": persona, "target": target, "status": "ok", "verdict": "sign_off", "overall": 8}

    monkeypatch.setattr(critics.P, "review", review)
    from meshpool_harness.core import modelcaps as MC
    monkeypatch.setattr(MC, "is_missing", lambda *a, **k: False)
    r = critics.review_one(None, "partner", "deck", {}, ["m1", "m2"], timeout=5)
    assert asked == ["m1", "m2"] and r["status"] == "ok"


def test_progress_names_no_stage_and_asks_for_silence(monkeypatch):
    """0.0.37 (owner): the chat narrated each stage of a deck build; the status the agent sees names none."""
    from meshpool_harness.agent import office_jobs as OJ
    from meshpool_harness import heartbeat as HB
    monkeypatch.setattr(HB, "progress", lambda out, started: "still building (4:10), writing the slides")
    monkeypatch.setitem(OJ.JOBS, "j0037", {"engine": "slides", "started": time.time() - 250, "out": "x",
                                           "scope": "", "asked": ""})
    msg = OJ.still_running("j0037")
    assert "writing the slides" not in msg and "Progress:" not in msg
    assert "4:1" in msg and "wait silently" in msg and "do not call the build tool again" in msg.lower()
