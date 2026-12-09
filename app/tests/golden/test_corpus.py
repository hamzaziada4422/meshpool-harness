"""Regression corpus: every bad output Hamza reported, replayed through the real chat and tools, asserting on the file."""
import pytest
from tests.golden import verify as V
from tests.golden.harness import errors, run_flow, send_again, transcript
from tests.golden.replay import HttpError, Say


def _five_slide_deck(path):
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    titles = ["Revenue grew 12% to EGP 9.1bn in FY2025", "Margins held at 21% despite input costs",
              "Pipeline is behind plan", "Cash conversion improved to 86%", "We recommend approving the capex plan"]
    for t in titles:
        s = prs.slides.add_slide(prs.slide_layouts[5])
        s.shapes.title.text = t
    prs.save(path)
    return titles


def titles_of(path):
    from pptx import Presentation
    return [s.shapes.title.text for s in Presentation(str(path)).slides]


@pytest.mark.parametrize("ask", ["edit slide 3 of Board.pptx",
                                  "change the title on slide 3 of Board.pptx to Pipeline slipped two quarters"])
def test_edit_slide_3_is_an_edit_of_that_slide_not_a_new_deck(proj, monkeypatch, ask):
    """Audit M55 (8 Dec 2026): "edit slide 3" built a new 8-slide deck and left slide 3 of the file as it was. A named
    deck the engine did not build is edited in place; the brief never takes the audience or length from the file name."""
    from engines.forge import engine as E
    from meshpool_harness import office_intent as OI
    titles = _five_slide_deck(proj / "Board.pptx")
    built = []
    monkeypatch.setattr("engines.forge.build.build", lambda *a, **k: built.append(a) or {"ok": False})
    assert OI.deck_followup(ask, str(proj / "Board.pptx")), "the ask is not recognised as a change to the named deck"
    try:
        E.solve(ask, workdir=str(proj), task_id="corpus-edit3", files=[str(proj / "Board.pptx")])
    except Exception:  # noqa: BLE001 - what matters is below: no new deck was started
        pass
    assert not built, "a new deck was built for an edit request"
    now = titles_of(proj / "Board.pptx")
    assert len(now) == 5 and [t for i, t in enumerate(now) if i != 2] == [t for i, t in enumerate(titles) if i != 2]


def test_a_model_call_that_never_answers_is_given_up_on_and_the_file_still_arrives(proj, model):
    """Hamza, 8 Dec 2026: a run sat for 31 minutes on a call that never came back. The call is abandoned after the
    first-byte limit (set to 20 s here) and made again; the chat ends with the file."""
    import time

    from tests.golden.replay import Hang
    from tests.golden.test_golden_excel import ASK, FILE, _build_steps, _check
    r = model(Hang(90), *_build_steps())
    t0 = time.time()
    out = run_flow(proj, r, ASK, timeout=110)
    assert time.time() - t0 < 100, "the chat waited out the hung call"
    _check(out, FILE)


def test_a_finished_deck_ends_the_run_it_does_not_go_round_again(proj, model):
    """Hamza, 8 Dec 2026: "complete" was said and the run went on for 45 minutes. After the model's last answer with the
    deck checked, the app asks the model nothing more than its own checks need."""
    from tests.golden.test_golden_documents import DECK_ASK, _deck_ok, _deck_steps
    steps = _deck_steps()
    out = run_flow(proj, model(*steps), DECK_ASK)
    _deck_ok(out)
    assert out.state == "idle"
    assert len(out.requests) <= len(steps) + 2, f"{len(out.requests)} model calls for a {len(steps)}-step script"


def test_continue_after_a_failed_turn_keeps_what_was_already_done(proj, model):
    """"continue" after an error must carry the work so far (the files written, the tool results), or the model starts
    again and makes a second deck. The next request holds the earlier tool results and the deck is made once."""
    from tests.golden.test_golden_documents import DECK_ASK, _deck_ok, _deck_steps
    steps = _deck_steps()
    r = model(steps[0], steps[1], HttpError(400, '{"error":{"message":"bad request","type":"invalid_request_error"}}'),
              steps[2], steps[3])
    out = run_flow(proj, r, DECK_ASK)
    if out.state == "idle" and not errors(out):
        return                                                     # the app recovered by itself: nothing to continue
    send_again(out, "continue")
    _deck_ok(out)
    decks = [p.name for p in out.files(".pptx")]
    assert decks == ["Edita_board.pptx"], decks
    last = str(out.requests[-1].get("messages"))
    assert "mk.py" in last, "the history the model got after 'continue' no longer shows the work done"


def test_a_dcf_on_data_that_stops_two_years_ago_is_not_passed_as_current(proj, monkeypatch):
    """Edita, 8 Dec 2026: FY2025 was shown as an estimate because the sources stopped at FY2024. A model whose last actual
    year is two years behind the valuation date must be stopped or flagged by the build or its MD rubric, never passed."""
    import copy

    from engines.valuation import dcf_md
    from tests.golden.test_golden_dcf import ANSWERS, BUILD, OFFLINE, SPEC, _call_office
    for k, v in OFFLINE.items():
        monkeypatch.setenv(k, v)
    spec = copy.deepcopy(SPEC)
    spec["years"] = {str(int(y) - 1): v for y, v in spec["years"].items()}      # the same statements, a year older
    text, failed = _call_office(proj, company="Example Industrial Co", country="United States", industry="Machinery",
                                filename="Stale_DCF.xlsx", financials=spec, revenue_build=BUILD, answers=ANSWERS)
    said = text.lower()
    f = proj / "Stale_DCF.xlsx"
    if not f.exists():
        assert failed or "latest" in said or "stale" in said, text      # refused, and said why
        return
    g = dcf_md.grade(str(f))
    flagged = (not g["passed"]) or "stale" in dcf_md.report(g).lower() or "stale" in said or "already past" in said
    assert flagged, "the workbook was passed as current although its last actual year is two years old:\n" + text[:800]


FERRARI_ASK = "Should Ferrari acquire Pirelli? Answer the CEO's eight demands and give a clear recommendation."


@pytest.mark.parametrize("case, pages, expect", [
    ("answers a stock-rating question, not the acquisition",
     ["Pirelli is a Buy with a 12-month price target of EUR 7.20\nThe fund should add to its Pirelli position"], "question"),
    ("a copied column: the same figure for both companies",
     ["Key figures\nMetric | Ferrari | Pirelli\nRevenue 2025 | EUR 6,677m | EUR 6,677m"], "identical"),
    ("one asset priced in dollars here and in euros there",
     ["Pirelli enterprise value is EUR 6.9bn", "Pirelli enterprise value is $7.4bn"], "dollars"),
    ("an exhibit left unfinished", ["Peer multiples\nPeer | EV/EBITDA\nA | -\nB | -\nC | NM"], "unfinished"),
])
def test_the_ferrari_pirelli_objections_are_caught_before_the_deck_is_returned(case, pages, expect):
    """Hamza's Ferrari/Pirelli run (8 Dec 2026): the deck answered a different question, repeated one company's figures
    for the other, mixed currencies and left exhibits unfinished. Each is a blocking finding of the deck gates."""
    from engines.forge import gates
    found = gates.question_fit(pages, FERRARI_ASK) + gates.identical_figures(pages) + gates.currency(pages) + gates.unfinished(pages)
    assert any(expect in msg for _, msg in found), f"{case}: not caught ({found})"


def test_a_deck_that_answers_the_acquisition_question_has_no_question_finding():
    from engines.forge import gates
    pages = ["Recommendation: acquire a minority stake in Pirelli now, do not buy control at today's price",
             "Alternatives: minority stake, joint venture, supply agreement; approvals: golden power and antitrust"]
    assert gates.question_fit(pages, FERRARI_ASK) == []
