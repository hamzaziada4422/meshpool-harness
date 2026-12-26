"""What the harness's final check fails goes back to the model before anyone sees "Not verified": inside the deck
engine after its late steps (close-out), and in the chat before the turn ends (Agent._gate_send_back). Three decks
asked for in the app (bank, Saudi cold chain, retail) shipped with titles over the limit, seven bullets and a slide
repeating another, each reported to the user as failed checks and never fixed."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_forge_panel as FP  # noqa: E402
from engines.forge import build as B  # noqa: E402
from engines.forge.common import load_rules  # noqa: E402

LONG = ("North revenue reached $120m in 2025 and it is now by a very wide margin the largest and fastest "
        "growing region of the group, ahead of the south, the east and the west combined by a wide margin")


def _short(body):
    if len((body.get("title") or "").split()) > 24:
        body["title"] = "North revenue reached $120m in 2025"
    return body


def _late_step_breaks_slide_2(monkeypatch):
    """A late step (here the figure tracer) rewrites slide 2's title past the limit after the last repair round."""
    def finish_build(pptx, r, res, *, slides, draw, **kw):
        slides[1]["title"] = LONG
        r, res = draw()
        return r, res, None
    from engines.forge import trace as TR
    monkeypatch.setattr(TR, "finish_build", finish_build)
    monkeypatch.setattr(B, "_review_on", lambda client, rules: False)


def test_a_late_step_that_breaks_a_slide_is_sent_back_and_fixed(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_CLOSEOUT_ROUNDS", "2")   # off by default since 0.0.33; this test drives it
    _late_step_breaks_slide_2(monkeypatch)
    rules = load_rules()
    rules["repair"]["max_rounds"] = 0
    stub = FP.Stub(FP._signoff, fix=_short)
    res = B.build(FP.BRIEF, str(tmp_path), slides_wanted=4, client=stub, rules=rules, task_id="t", density="balanced")
    from pptx import Presentation
    deck = Path(res["pptx"]) if isinstance(res, dict) and res.get("pptx") else next(tmp_path.rglob("*.pptx"))
    titles = [sh.text_frame.text for s in Presentation(str(deck)).slides for sh in s.shapes
              if sh.has_text_frame and sh.text_frame.text.startswith("North revenue")]
    assert titles and all(len(t.split()) <= 24 for t in titles), titles
    assert any(LONG in f for f in stub.fixes)          # the writer was told about the long title
    from engines.forge.integrity import final_gate
    assert "P10" not in final_gate(deck).get("why", "")


def test_close_out_is_off_with_zero_rounds_and_the_failure_is_reported(tmp_path, monkeypatch):
    _late_step_breaks_slide_2(monkeypatch)
    monkeypatch.setenv("MH_CLOSEOUT_ROUNDS", "0")
    monkeypatch.setenv("MH_FIT", "0")                   # the fit step would cut the title (test_forge_fit.py)
    rules = load_rules()
    rules["repair"]["max_rounds"] = 0
    stub = FP.Stub(FP._signoff, fix=_short)
    res = B.build(FP.BRIEF, str(tmp_path), slides_wanted=4, client=stub, rules=rules, task_id="t", density="balanced")
    deck = Path(res["pptx"]) if isinstance(res, dict) and res.get("pptx") else next(tmp_path.rglob("*.pptx"))
    from engines.forge.integrity import final_gate
    g = final_gate(deck)
    assert g["status"] == "fail" and any("title" in p for p in g["problems"])   # reported by slide, in plain words


class _WS:
    def __init__(self, files, new):
        self.turn_files, self.turn_new = set(files), set(new)


def _agent(root, files, new=None):
    from meshpool_harness.agent.core import Agent
    a = Agent.__new__(Agent)
    a.root, a.ws, a._turn_started = str(root), _WS(files, files if new is None else new), 0
    return a


def _bad_deck(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[1])
    s.shapes.title.text = LONG
    s.placeholders[1].text_frame.text = "\n".join(f"Point {i} about the regional growth plan" for i in range(30))   # runs off its box
    path = tmp_path / "board.pptx"
    p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
    p.save(path)
    return path


def test_the_chat_model_gets_the_final_checks_problems_before_it_can_finish(tmp_path, monkeypatch):
    from meshpool_harness.agent.core import Agent
    deck = _bad_deck(tmp_path)
    a, g = _agent(tmp_path, [str(deck)]), {}
    msg = Agent._gate_send_back(a, g)
    assert msg.startswith("[meshpool] The job is not finished") and "board.pptx" in msg
    assert "revise_slides" in msg and "round 1 of 2" in msg
    assert "title" in msg.lower()                       # the problem itself, not just a rule name
    assert Agent._gate_send_back(a, g) == ""            # unchanged file: told once, the receipt reports the rest
    from pptx import Presentation
    p = Presentation(str(deck))
    p.slides[0].shapes.title.text = "North revenue reached $120m in 2025"
    p.save(deck)
    second = Agent._gate_send_back(a, g)               # changed but still failing: told again, with what is left
    assert "round 2 of 2" in second and "revenue reached" not in second.split("board.pptx", 1)[1].split("\n")[0]
    p.slides[0].placeholders[1].text_frame.text = "One more line"
    p.save(deck)
    assert Agent._gate_send_back(a, g) == ""            # the cap: two rounds at most


def test_a_passing_file_or_the_switch_sends_nothing_back(tmp_path, monkeypatch):
    from meshpool_harness.agent.core import Agent
    deck = _bad_deck(tmp_path)
    monkeypatch.setenv("MH_GATE_ROUNDS", "0")
    assert Agent._gate_send_back(_agent(tmp_path, [str(deck)]), {}) == ""
    monkeypatch.delenv("MH_GATE_ROUNDS")
    monkeypatch.setenv("MH_FINISH_CHECK", "0")
    assert Agent._gate_send_back(_agent(tmp_path, [str(deck)]), {}) == ""
    monkeypatch.delenv("MH_FINISH_CHECK")
    assert Agent._gate_send_back(_agent(tmp_path, []), {}) == ""
    (tmp_path / "notes.txt").write_text(json.dumps({"a": 1}))
    assert Agent._gate_send_back(_agent(tmp_path, [str(tmp_path / "notes.txt")]), {}) == ""


def test_a_users_own_deck_is_left_alone_and_an_engine_deck_is_sent_back(tmp_path, monkeypatch):
    """The user's deck with nine bullets is not rewritten because they asked for one word; a deck an engine job
    delivered (its delivered.json in meshpool's data) is meshpool's work, so it goes back even in a later turn."""
    from meshpool_harness.agent.core import Agent
    monkeypatch.setenv("MH_RUNS_DIR", str(tmp_path / "runs"))
    deck = _bad_deck(tmp_path)
    assert Agent._gate_send_back(_agent(tmp_path, [str(deck)], new=[]), {}) == ""
    job = tmp_path / "runs" / "sessions" / "chat1" / "office-jobs" / "20261206-1-slides-ab"
    job.mkdir(parents=True)
    (job / "delivered.json").write_text(json.dumps({"files": [str(deck)]}))
    a = _agent(tmp_path, [str(deck)], new=[])
    assert Agent._gate_send_back(a, {}) == ""           # no chat: nothing is meshpool's own
    a.mcp = type("M", (), {"chat": "chat2"})()
    assert Agent._gate_send_back(a, {}) == ""           # another chat's deck in the same folder: not this one's to fix
    a.mcp.chat = "chat1"
    assert "board.pptx" in Agent._gate_send_back(a, {})


def test_a_close_out_rewrite_that_makes_the_deck_worse_is_undone(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_CLOSEOUT_ROUNDS", "2")   # off by default since 0.0.33; this test drives it
    """The rewrite fixes the long title by copying the next slide's, so two slides now make the same point: one error
    becomes another on a slide nobody rewrote. The round is undone and the deck keeps the version with fewer errors."""
    _late_step_breaks_slide_2(monkeypatch)
    rules = load_rules()
    rules["repair"]["max_rounds"] = 0

    def copy_next(body):
        if len((body.get("title") or "").split()) > 24:
            body["title"] = "North grew 18% in 2025"
            body["bullets"] = []
        return body
    stub = FP.Stub(FP._signoff, fix=copy_next)
    res = B.build(FP.BRIEF, str(tmp_path), slides_wanted=4, client=stub, rules=rules, task_id="t", density="balanced")
    deck = Path(res["pptx"]) if isinstance(res, dict) and res.get("pptx") else next(tmp_path.rglob("*.pptx"))
    assert stub.fixes
    qa = json.loads(next(tmp_path.rglob("qa.json")).read_text())
    co = [r for r in _rounds(qa) if str(r.get("round", "")).startswith("closeout")]
    assert co and all(r["gate_errors"] <= r["before"] for r in co), co


def _rounds(x):
    if isinstance(x, dict):
        if isinstance(x.get("rounds"), list) and x["rounds"] and isinstance(x["rounds"][0], dict) and "round" in x["rounds"][0]:
            return x["rounds"]
        for v in x.values():
            got = _rounds(v)
            if got:
                return got
    if isinstance(x, list):
        for v in x:
            got = _rounds(v)
            if got:
                return got
    return []


def test_a_blocker_rewrite_that_makes_the_deck_worse_overall_is_undone(tmp_path, monkeypatch):
    """0.0.36 Autodesk gate: the blocker round took the deck from 22 blockers to 41 and the draft went to the agent.
    Undoing it slide by slide is not enough when new failures land where nobody rewrote (a figure that now differs
    between slides): when the deck is worse overall, the whole round is undone and the deck keeps its earlier version.
    Here every failure counts as a blocker, and three more per slide once the blocker rewrite has run."""
    monkeypatch.setenv("MH_CLOSEOUT_ROUNDS", "0")
    monkeypatch.setenv("MH_BLOCKER_ROUNDS", "1")
    _late_step_breaks_slide_2(monkeypatch)
    rules = load_rules()
    rules["repair"]["max_rounds"] = 0
    stub = FP.Stub(FP._signoff, fix=_short)
    worse = lambda: any("[blockers]" in f for f in stub.fixes)                   # noqa: E731
    monkeypatch.setattr(B, "_slide_score", lambda msgs: (len(msgs) + (3 if worse() else 0), len(msgs)))
    B.build(FP.BRIEF, str(tmp_path), slides_wanted=4, client=stub, rules=rules, task_id="t", density="balanced")
    assert worse(), "the blocker round ran"
    hist = json.loads(next(tmp_path.rglob("blockers.json")).read_text())
    assert hist and hist[-1].get("undone") is True, hist
