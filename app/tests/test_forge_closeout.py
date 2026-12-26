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


def test_close_out_is_off_with_zero_rounds_and_a_long_title_is_no_failure(tmp_path, monkeypatch):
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
    assert g["status"] == "pass", g                     # a title of more words than we like was reported to the person until 0.0.55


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


def test_the_final_check_and_the_finish_step_say_the_same(tmp_path):
    """The final check had its own two rounds of messages beside the finish step (_gate_send_back). One message now holds
    everything (agent/finish_faults.py), and it is the same finding the person would read (0.0.55)."""
    from engines.forge.integrity import final_gate
    from meshpool_harness import office_finish as OF
    deck = _bad_deck(tmp_path)
    g = final_gate(deck)
    msg = OF.Gate(tmp_path, 0, request="A one-slide deck on the regional growth plan", before=set()).step("Saved board.pptx.")
    assert g["status"] == "fail" and "board.pptx" in msg
    assert any(p.split(":")[0] in msg for p in g["problems"]), (g, msg)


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
