"""B7: what a request says about a deck that exists, where no model reads it first (engines/forge/named_deck.py), and
what `meshpool run` does with a deck it is given: it never builds a new one over it."""
import sys
from pathlib import Path

import pytest
from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engines.forge import engine as E  # noqa: E402
from engines.forge import named_deck as ND  # noqa: E402


@pytest.mark.parametrize("ask,want", [
    ("the second slide is empty", [2]), ("slides 2 and 3 say the same", [2, 3]), ("slides 2 to 4 are dense", [2, 3, 4]),
    ("the last 3 slides are too long", [10, 11, 12]), ("the first two slides", [1, 2]), ("page 3 is wrong", [3]),
    ("the second and third slides", [2, 3]), ("the second to last slide", [11]), ("slide 2, 3 bullets at most", [2]),
    ("change the title on slide 2 to 5% growth", [2]), ("the title slide needs our name", [1]),
    ("cut the slides to 5", []), ("10 slides on tea", []), ("make the slides 16:9", []), ("every second slide", []),
    ("use the figures on page 12 of the annual report", []), ("page 3 of deck.pptx is wrong", [3]),
    ("استخدم الأرقام في صفحة 12 من التقرير", []), ("slide titles are too long", []), ("no slide numbers", []), ("less text", []),
    ("احذف آخر شريحة", [12]), ("الشريحة قبل الأخيرة", [11]), ("الشرائح ٢ و٣ و٥", [2, 3, 5]), ("الشريحتين 2 و3", [2, 3]),
    ("الشريحة الثانية والثالثة", [2, 3]), ("الشرائح 2 إلى 4", [2, 3, 4]), ("السلايد التاني", [2]),
    ("الشريحة الثانية عشرة", [12]), ("حوّله إلى صفحة واحدة", []), ("اجعلها 5 شرائح", []), ("أضف شريحة عن التسعير", [])])
def test_which_slides_are_named(ask, want):
    assert ND.named_slides(ask, 12) == want


@pytest.mark.parametrize("ask,want", [
    ("less text in deck.pptx", "change"), ("The second slide of deck.pptx is empty", "change"),
    ("Translate deck.pptx to Arabic", "change"), ("Can you make deck.pptx less busy?", "change"),
    ("The deck on tea in deck.pptx is too long", "change"), ("اجعل deck.pptx أقصر", "change"),
    ("add a slide on pricing to deck.pptx", "add"), ("Export deck.pptx as a PDF", "pdf"),
    ("صدّر deck.pptx بصيغة PDF", "pdf"), ("Is slide 4 of deck.pptx right?", "read"),
    ("هل الشريحة 4 في deck.pptx صحيحة؟", "read"), ("how many slides does board.pptx have", "read"), ("Make deck.pptx, 5 slides on tea", "new"),
    ("Use the numbers in deck.pptx for a new deck on pricing", "new"), ("5 slides on tea, same look as deck.pptx", "new"),
    # the deck is only the look or the source of another one
    ("اعمل عرض عن التوظيف بنفس شكل board.pptx", "new"), ("أنشئ عرضا تقديميا عن التوظيف باستخدام board.pptx", "new"),
    ("Pitch for a tea brand, look of board.pptx", "new"), ("investor pitch on tea using the template board.pptx", "new"),
    ("Q3 update for the board, in the look of board.pptx", "new"), ("one pager from board.pptx", "new"),
    ("Hiring plan based on board.pptx", "new"), ("خطة التوظيف بتصميم board.pptx", "new"),
    ("A shorter board version of deck.pptx", "new"), ("Turn board.pptx into a Word document", "new"),
    ("استخدم board.pptx كقالب لعرض عن التوظيف", "new"), ("استخدم board.pptx قالبا لعرض عن المبيعات", "new"),
    ("استعمل board.pptx مرجعا لعرض التوظيف", "new"), ("نفس board.pptx لكن عن التوظيف", "new"),
    ("Take board.pptx as the starting point for a deck on hiring", "new"), ("start from board.pptx for a deck on hiring", "new"),
    ("use board.pptx as inspiration, hiring plan", "new"), ("Do the same as board.pptx but for hiring", "new"),
    ("same as board.pptx but about Uganda", "new"), ("repeat board.pptx for the Egypt market", "new"), ("Create the Q4 version of board.pptx", "new"),
    ("Reply to board.pptx with a counter proposal deck", "new"), ("Take board.pptx and make a similar one for hiring", "new"),
    ("حوّل board.pptx إلى عرض عن التوظيف", "new"), ("خذ board.pptx واعمل واحد مثله عن التوظيف", "new"),
    # and here it is the deck to change
    ("from board.pptx remove the logo", "change"), ("can you work from board.pptx and tidy it", "change"),
    ("put another logo on slide 2 of board.pptx", "change"), ("use a similar chart on slide 3 of board.pptx", "change"),
    ("Fix board.pptx for a presentation on Monday", "change"), ("Shorten board.pptx for a presentation to the board", "change"),
    ("use slide 1 of board.pptx as the template for every slide", "change"), ("make all slides in board.pptx the same colour", "change"),
    ("I need board.pptx ready for a presentation about tea", "change"), ("اختصر board.pptx لعرض عن الشاي", "change"),
    ("Improve the look of board.pptx", "change"), ("I hate the style of board.pptx", "change"),
    ("use bigger fonts in board.pptx", "change"), ("Remove the logo from board.pptx", "change"),
    ("احذف الشريحة الأخيرة من board.pptx", "change"), ("حسّن تصميم board.pptx", "change"),
    ("Make board.pptx look like a McKinsey deck", "change"), ("Keep the style of board.pptx but less text", "change"),
    ("clean up the layout, colours of board.pptx", "change"), ("اجعل عرض board.pptx أقصر", "change"),
    ("Update board.pptx with the figures in a PDF I attached", "change"), ("Check board.pptx for typos, fix them", "change")])
def test_what_is_asked_of_a_named_deck(ask, want):
    assert ND.job(ask) == want


@pytest.fixture()
def deck(tmp_path):
    prs = Presentation()
    for t in ("Tea", "Exports", "Freight"):
        prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = t
    prs.save(str(tmp_path / "deck.pptx"))
    return tmp_path / "deck.pptx"


@pytest.fixture()
def calls(monkeypatch):
    """The paths a request can take, recorded: none of them runs."""
    from engines.forge import build as B
    seen = []

    def build(brief, workdir, *a, **kw):
        seen.append(("build", str(workdir)))
        raise KeyboardInterrupt                      # far enough: where a new deck would be written
    monkeypatch.setattr(B, "build", build)
    for name in ("add_to_deck", "revise_deck"):
        monkeypatch.setattr(E, name, lambda task, d, _n=name, **kw: seen.append((_n, str(d))) or {"ok": True})
    return seen


def run(ask, deck, **kw):
    try:
        return E.solve(ask, workdir=str(deck.parent), task_id="t", client=None, **kw)
    except KeyboardInterrupt:
        return None


def test_a_change_never_becomes_a_new_deck(deck, calls):
    for ask in ("less text in deck.pptx", "make the charts bigger in deck.pptx", "نص أقل في deck.pptx"):
        run(ask, deck)
    assert calls == [("revise_deck", str(deck))] * 3


def test_more_slides_go_into_the_named_deck(deck, calls):
    run("add a slide on pricing to deck.pptx", deck)
    assert calls == [("add_to_deck", str(deck))]


def test_a_new_deck_made_from_the_named_one_is_written_beside_it(deck, calls):
    run("Use the numbers in deck.pptx for a new deck on pricing", deck)
    assert calls == [("build", str(deck.parent / "new deck"))]


def test_a_deck_named_as_the_output_is_made_there(deck, calls):
    run("Make deck.pptx, 5 slides on tea", deck)
    assert calls == [("build", str(deck.parent))]


@pytest.mark.parametrize("ask", ["اعمل عرض عن التوظيف بنفس شكل board.pptx", "Pitch for a tea brand, look of board.pptx",
                                 "Q3 update for the board, in the look of board.pptx", "استخدم board.pptx كقالب لعرض عن التوظيف",
                                 "Take board.pptx as the starting point for a deck on hiring", "Do the same as board.pptx but for hiring",
                                 "Reply to board.pptx with a counter proposal deck"])
def test_a_deck_in_the_look_of_a_built_one_is_a_new_deck(deck, calls, ask):
    """board.pptx was built here, so the engine could rework it: it is asked for its look only."""
    deck.rename(deck.parent / "board.pptx")
    for name, text in (("slides.json", '[{"title": "Tea"}]'), ("facts.json", "[]"), ("storyline.json", "{}")):
        (deck.parent / name).write_text(text)
    run(ask, deck, files=[str(deck.parent / "board.pptx")])
    assert calls == [("build", str(deck.parent))]


def test_a_question_changes_nothing(deck, calls):
    got = run("Is slide 2 of deck.pptx right?", deck)
    assert not calls and not got["ok"] and "Nothing was changed" in got["answer"]


def test_an_export_leaves_the_deck_alone(deck, calls, monkeypatch):
    from engines.forge import common as C

    def convert(src, to, out_dir, **kw):
        Path(out_dir).mkdir(parents=True)
        out = Path(out_dir) / "deck.pdf"
        out.write_bytes(b"%PDF")
        return out
    monkeypatch.setattr(C, "soffice_convert", convert)
    before = deck.read_bytes()
    got = run("Export deck.pptx as a PDF", deck)
    assert not calls and got["artifacts"] == [str(deck.with_suffix(".pdf"))]
    assert deck.read_bytes() == before and sorted(p.name for p in deck.parent.iterdir()) == ["deck.pdf", "deck.pptx"]


def test_an_office_job_builds_what_the_model_called(deck, calls):
    """make_deck in a chat: the model chose a new deck, in the job's own folder, with a copy of the deck it names."""
    (deck.parent / "job.json").write_text("{}")
    run("A shorter board version of deck.pptx", deck)
    assert calls == [("build", str(deck.parent))]


def test_the_title_of_the_second_slide(deck, tmp_path):
    got = E.edit_slide_title("change the title of the second slide of deck.pptx to Slide 3 is next", str(deck),
                             workdir=str(tmp_path / "w"))
    assert got["ok"] and [s.shapes.title.text for s in Presentation(str(deck)).slides] == ["Tea", "Slide 3 is next", "Freight"]
