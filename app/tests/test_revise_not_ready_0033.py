"""0.0.33 e2e (water deck): a deck that failed checks that must pass could not be revised in the same turn, so it
shipped with titles running past their boxes; and a cycle step the model numbered itself read "1  1 Evaporation"."""
import re

from meshpool_harness.agent import office_mcp_server as S


def _jobs(monkeypatch, jobs, asked="make a deck on the water cycle"):
    monkeypatch.setattr(S.OJ, "JOBS", {str(i): j for i, j in enumerate(jobs)})
    monkeypatch.setattr(S, "_scope", lambda: "c1")
    monkeypatch.setattr(S._CALL, "asked", asked, raising=False)
    monkeypatch.delenv("MH_REVISE_GUARD", raising=False)
    return asked


def _job(asked, result, request="water cycle deck"):
    return {"scope": "c1", "engine": "slides", "asked": asked, "request": request, "done": True, "result": result}


def test_a_not_ready_deck_gets_one_revision(monkeypatch):
    a = "make a deck on the water cycle"
    _jobs(monkeypatch, [_job(a, "NOT READY TO SEND: this deck failed checks that must pass")])
    assert S._revise_unasked("water-cycle.pptx") == ""


def test_a_second_revision_is_refused(monkeypatch):
    a = "make a deck on the water cycle"
    _jobs(monkeypatch, [_job(a, "NOT READY TO SEND: failed"),
                        _job(a, "NOT READY TO SEND: failed", "[revise deck: water-cycle.pptx] fix titles")])
    assert S._revise_unasked("water-cycle.pptx").startswith("Not revised")


def test_a_deck_that_passed_is_not_revised_unasked(monkeypatch):
    a = "make a deck on the water cycle"
    _jobs(monkeypatch, [_job(a, "The deck is ready: 8 slides.")])
    assert S._revise_unasked("water-cycle.pptx").startswith("Not revised")


def test_a_self_numbered_cycle_step_is_not_numbered_twice():
    src = open(S.__file__.replace("meshpool_harness/agent/office_mcp_server.py",
                                  "engines/forge/diagrams/radial.py"), encoding="utf-8").read()
    assert 'own = [re.sub(rf"^\\s*{j + 1}' in src
    strip = lambda j, t: re.sub(rf"^\s*{j + 1}\s*[.):\-]?\s+", "", t)
    assert [strip(j, t) for j, t in enumerate(["1 Evaporation", "2. Transpiration", "Condensation", "40% runoff"])] \
        == ["Evaporation", "Transpiration", "Condensation", "40% runoff"]


def test_a_deck_whose_checks_flagged_items_gets_one_revision(monkeypatch):
    a = "make a deck on the water cycle"
    _jobs(monkeypatch, [_job(a, "Built deck.pptx: 10 slides. Checks that did not fully pass: nothing overlaps (3 items).")])
    assert S._revise_unasked("water-cycle.pptx") == ""
    _jobs(monkeypatch, [_job(a, "Built deck.pptx: 10 slides. Checks that did not fully pass: none.")])
    assert S._revise_unasked("water-cycle.pptx").startswith("Not revised")


def test_a_library_template_too_big_for_its_words_is_not_used():
    src = open(S.__file__.replace("meshpool_harness/agent/office_mcp_server.py",
                                  "engines/forge/library_pick.py"), encoding="utf-8").read()
    assert "tall.append(need < 0.2 * ih)" in src and "MH_LIBRARY_MIN_FILL" in src


def test_two_slides_with_the_same_figures_are_one_point():
    from engines.forge import validate_pptx as V
    import inspect
    assert "repeated_figures" in inspect.getsource(V)


def test_a_deck_check_deck_failed_this_turn_gets_one_revision(monkeypatch, tmp_path):
    """0.0.36 gate (one slide): the engine's checks passed, check_deck then found the title's arithmetic wrong, and
    revise_slides was refused four times, so the agent rebuilt the whole slide. One revision now goes through."""
    a = "One slide that shows TAM, SAM and SOM for EV charging in Europe."
    monkeypatch.setattr(S, "_DECK_CHECK_FAILED", set())
    monkeypatch.setattr(S, "_project", lambda: tmp_path)
    from pptx import Presentation
    deck = tmp_path / "ev.pptx"
    pr = Presentation()
    pr.slides.add_slide(pr.slide_layouts[6])
    pr.save(deck)
    _jobs(monkeypatch, [_job(a, "The deck is ready: 1 slide.")], asked=a)
    assert S._revise_unasked("ev.pptx").startswith("Not revised")
    S._note_deck_check(deck, ("1 thing to put right.\nPut right, in this order:\n- the title's 10% of US$28.8bn is not US$1.8bn", False))
    assert S._revise_unasked("ev.pptx") == ""
    _jobs(monkeypatch, [_job(a, "The deck is ready: 1 slide."),
                        _job(a, "done", "[revise deck: ev.pptx] fix the title")], asked=a)
    assert S._revise_unasked("ev.pptx").startswith("Not revised")          # once, not a loop
    S._DECK_CHECK_FAILED.clear()
    S._note_deck_check(deck, ("Nothing to put right.", False))                 # a passing check opens nothing
    _jobs(monkeypatch, [_job(a, "The deck is ready: 1 slide.")], asked=a)
    assert S._revise_unasked("ev.pptx").startswith("Not revised")


def test_a_long_deck_check_deck_failed_is_not_revised_unasked(monkeypatch, tmp_path):
    """A revision redraws the whole deck: on a 12-slide deck a check_deck content finding does not open one."""
    from pptx import Presentation
    a = "Deck on Autodesk for our investment committee: should we own the stock?"
    monkeypatch.setattr(S, "_DECK_CHECK_FAILED", set())
    monkeypatch.setattr(S, "_project", lambda: tmp_path)
    deck = tmp_path / "adsk.pptx"
    pr = Presentation()
    for _ in range(12):
        pr.slides.add_slide(pr.slide_layouts[6])
    pr.save(deck)
    assert S._slide_count(deck) == 12
    _jobs(monkeypatch, [_job(a, "The deck is ready: 12 slides.")], asked=a)
    S._note_deck_check(deck, ("1 thing to put right.\nPut right, in this order:\n- Slide 2: 130 words of body text", False))
    assert S._revise_unasked("adsk.pptx").startswith("Not revised")


def test_a_deck_its_result_calls_not_ready_in_sentence_case_gets_one_revision(monkeypatch):
    """0.0.36 gate: "Not ready to send: 1 slide not ready" and "Open in the file (1)" were not read as flagged."""
    a = "One slide that shows TAM, SAM and SOM for EV charging in Europe."
    r = ("The slides engine finished; its quality checks passed. Open in the file (1): slide 1: the text 'SAM' is cut "
         "off. Not ready to send: 1 slide not ready: slide 1 (a figure on the page has no source).")
    _jobs(monkeypatch, [_job(a, r)], asked=a)
    assert S._revise_unasked("ev.pptx") == ""
    _jobs(monkeypatch, [_job(a, r), _job(a, "done", "[revise deck: ev.pptx] fix it")], asked=a)
    assert S._revise_unasked("ev.pptx").startswith("Not revised")


def test_a_second_revision_refusal_tells_the_agent_to_finish(monkeypatch):
    """0.0.36 gate (Autodesk): told only "not revised" after its one revision, the agent tried deck_fill and copies of
    the deck for a minute. The refusal now says to stop and report what is still open."""
    a = "make a deck on the water cycle"
    _jobs(monkeypatch, [_job(a, "NOT READY TO SEND: failed"),
                        _job(a, "NOT READY TO SEND: failed", "[revise deck: water-cycle.pptx] fix titles")])
    why = S._revise_unasked("water-cycle.pptx")
    assert "already had its one revision" in why and "deck_fill" in why and "still open" in why


def test_the_finish_gate_knows_the_chat_of_an_outside_harness(tmp_path, monkeypatch):
    """0.0.36 gate (Autodesk): MH_CHAT_ID is set only in the office server's env, so OF.run did not know the chat, took
    the engine's deck for the agent's own and sent it back to fix what revise_slides then refused."""
    from meshpool_harness import office_finish as OF
    seen = []
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "1")
    monkeypatch.delenv("MH_CHAT_ID", raising=False)
    monkeypatch.setattr(OF, "review", lambda *a, **k: seen.append(a[-1] if len(a) > 5 else k.get("scope")) or
                        {"files": []})
    monkeypatch.setattr(OF.Gate, "_md", lambda self: None)
    monkeypatch.setattr(OF, "answer_note", lambda r: "")
    OF.run(tmp_path, 0, lambda m: None, scope="20261215-143343-4183")
    assert seen == ["20261215-143343-4183"]
    for f in ("meshpool_harness/harnesses/acp.py", "meshpool_harness/harnesses/pi_rpc.py"):
        src = open(S.__file__.replace("meshpool_harness/agent/office_mcp_server.py", f), encoding="utf-8").read()
        assert 'scope=str(getattr(self, "id", "") or "")' in src


def test_style_findings_on_a_finished_deck_are_named_not_rebuilt(monkeypatch):
    """0.0.37 (owner: "it gave me the deck created way too many times"): word counts, repeated figures and layout
    variety on a finished deck are told to the user; only a deck not ready to send or with visible defects is redone."""
    a = "make a deck on Edita"
    _jobs(monkeypatch, [_job(a, "Built deck.pptx: 15 slides. Checks that did not fully pass: slides are not too dense; "
                                "slides vary in form (4 items).")], asked=a)
    assert S._revise_unasked("edita.pptx").startswith("Not revised")
    _jobs(monkeypatch, [_job(a, "NOT READY TO SEND: this deck failed checks that must pass. Built deck.pptx: 15 slides.")], asked=a)
    assert S._revise_unasked("edita.pptx") == ""


def test_the_agent_fixing_its_own_deck_redraws_only_flagged_slides(monkeypatch):
    a = "make a deck on Edita"
    _jobs(monkeypatch, [_job(a, "NOT READY TO SEND. Slide 14: the text quotes figures the chart does not plot. "
                                "Slides 9 and 12 show the same figures.")], asked=a)
    got = {}
    monkeypatch.setattr(S, "_not_a_deck", lambda d, t: "")
    monkeypatch.setattr(S, "_engine", lambda eng, req, files: got.setdefault("req", req) or ("ok", False))
    S.revise_slides("edita.pptx", "fix the findings", slides=list(range(2, 16)))
    assert "[slides: 9,12,14]" in got["req"], got
