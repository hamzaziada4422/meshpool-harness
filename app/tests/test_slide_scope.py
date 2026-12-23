"""B7: which slides a follow-up asks to change (engines/forge/slide_scope.py). A slide it names may be the one to keep or
to follow, and what an earlier message named is not asked again. The model may pass no slide numbers."""
import json
import sys
from pathlib import Path

import pytest
from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engines.forge import engine as E  # noqa: E402
from engines.forge import slide_scope as SC  # noqa: E402
from engines.forge.units import latest_first, lead_with_user_words, with_user_words  # noqa: E402

N = 6
ALL = [1, 2, 3, 4, 5, 6]
SLIDES = [{"archetype": "cover", "title": "Kenyan tea"}, *({"archetype": "bar", "title": "Exports"} for _ in range(4)),
          {"archetype": "closing", "title": "Buyers"}]


def but(*kept):
    return [n for n in ALL if n not in kept]


@pytest.mark.parametrize("ask,want", [
    # all but some
    ("translate all slides except the last slide", but(6)), ("translate everything except the title slide", but(1)),
    ("less text on every slide but the cover slide", but(1)), ("translate the deck, not the last slide", but(6)),
    ("ترجم كل الشرائح ما عدا الشريحة الأخيرة", but(6)), ("كل الشرائح إلا الشريحة ٣", but(3)),
    ("العرض كله ما عدا صفحة العنوان", but(1)),
    # keep some, change the rest
    ("keep the first slide, shorten the rest", but(1)), ("Keep slides 1 and 2 as they are. Redo the others", but(1, 2)),
    ("don't touch the cover, shorten everything else", but(1)), ("without changing slide 1, make the deck more visual", but(1)),
    ("The first two slides are good but the rest is dense", but(1, 2)), ("shorten the whole deck, the last slide is fine", but(6)),
    ("I like the first slide. Make the others less busy", but(1)), ("slide 4 stays as is, everything else in French", but(4)),
    ("اترك الشريحة الأولى كما هي واختصر الباقي", but(1)), ("لا تغير الشريحة الأولى واختصر الباقي", but(1)),
    ("الشريحة الأولى ممتازة، لكن الباقي مزدحم", but(1)), ("احتفظ بالشريحة الأولى وغيّر الباقي", but(1)),
    # follow one
    ("make every slide look like the first slide", but(1)), ("make the rest of the deck match the second slide", but(2)),
    ("apply the style of slide 1 to the other slides", but(1)), ("اجعل كل الشرائح مثل الشريحة الثانية", but(2)),
    ("make slide 3 look like slide 1", [3]), ("use the layout of slide 3 on slide 5", [5]),
    ("make slide 4 consistent with the rest of the deck", [4]), ("اجعل الشريحة 3 مثل الشريحة 1", [3]),
    # the slide named is the one to change
    ("keep the last slide short", [6]), ("keep slide 2 but with less text", [2]), ("slide 3 is good but too long", [3]),
    ("I'd like the last slide shorter", [6]), ("I don't like slide 3", [3]), ("the last slide is not good", [6]),
    ("don't use gradients on the last slide", [6]), ("only change slide 3, leave the rest alone", [3]),
    ("don't change the title of slide 3, only the chart", [3]), ("I hate the look of slide 3", [3]),
    ("make slide 5 as good as slide 3", [5]), ("can we make slide 3 look as good as the others?", [3]),
    ("slide 4 looks different from the others", [4]), ("slide 3 has more text than the others, cut it", [3]),
    ("remove everything from slide 3 except the title", [3]), ("never mind slide 2, fix slide 3", [3]), ("on slide 6 change everything", [6]),
    ("the last slide of the deck is too busy", [6]), ("fix everything on slide 3", [3]),
    ('change the title of slide 2 to "Slide 3 is next"', [2]), ("the rest of the text on slide 3 is too small", [3]),
    ("خلي الشريحة الثالثة أقصر", [3]), ("غيّر الشريحة 3", [3]), ("لا تعجبني الشريحة الثالثة", [3]),
    ("حسّن الشريحة رقم 2 فقط واترك الباقي", [2]), ("احذف الشريحتين الأخيرتين", [5, 6]), ("the slide before last", [5]),
    # a number that counts something else
    ("make the slides two columns", ALL), ("make slides one colour", ALL), ("make all pages one font", ALL),
    ("make each slide one idea", ALL), ("every slide 3 bullets", ALL), ("slide one more time through the text", ALL),
    ("slides 2, 5 bullets each", [2]), ("slides two through five", [2, 3, 4, 5]), ("slide 2 needs three bullets", [2]),
    # the whole deck
    ("less text", ALL), ("I hate the colours", ALL), ("نص أقل", ALL), ("translate the deck to Arabic", ALL),
    ("less text everywhere, especially the last slide", ALL), ("translate slide 3 and the rest too", ALL)])
def test_the_slides_a_request_is_about(ask, want):
    assert E.revise_slides_asked(ask, N, SLIDES) == want


@pytest.mark.parametrize("ask", [
    "make {} look good", "please make {} look perfect", "make {} work well on a projector", "make sure {} reads well", "let {} look nice",
    "get {} looking good", "have {} look great", "I want {} to look great", "I'd love it if {} looked good", "ensure {} is good",
    "rework it so that {} looks good", "tell me when {} is good", "does {} look good? make it better", "{} is fine?", "Do you think {} looks good?",
    "I like {}. Can you shorten its title?", "I like {}. Add a chart", "{} is great, make it blue", "{} is good except the title",
    "{} is fine apart from the chart", "I'm not happy with {}", "keep {} and shorten it", "keep {} as is but fix the title", "don't leave {} as is",
    "why don't we shorten {}?", "don't forget {}", "I like {}. Make {} shorter"])
@pytest.mark.parametrize("slide,n", [("slide 3", 3), ("the last slide", 6)])
def test_a_wish_or_a_question_is_not_praise(ask, slide, n):
    """"Make slide 3 look good" rewrote every slide but slide 3 and said it was done."""
    assert E.revise_slides_asked(ask.format(*[slide] * ask.count("{}")), N, SLIDES) == [n]


@pytest.mark.parametrize("ask", [
    "خلي الشريحة الثالثة جميلة", "اجعل الشريحة الثالثة ممتازة", "خلي السلايد الثالث حلو", "هل الشريحة الثالثة جيدة؟ حسنها", "خلي الشريحة الثالثة واضحة",
    "ابغى الشريحة الثالثة جميلة", "أريد أن تكون الشريحة الثالثة ممتازة", "الشريحة الثالثة ممتازة، غيّر عنوانها", "الشريحة الثالثة جميلة لكن طويلة",
    "خلي الشريحة الثالثة بس أقصر", "اترك الشريحة الثالثة وغير عنوانها"])
def test_nor_is_one_in_arabic(ask):
    assert E.revise_slides_asked(ask, N, SLIDES) == [3]


@pytest.mark.parametrize("ask,want", [
    # what is fine, except: the slide to change
    ("everything looks good except slide 3", [3]), ("all slides are fine except slide 3", [3]), ("all good except slide 4", [4]),
    ("everything is good apart from the second slide", [2]), ("the deck is great except the last slide, fix it", [6]),
    ("I love everything except the last slide", [6]), ("I'm happy with everything except slide 3", [3]), ("love it, except slide 3", [3]),
    ("everything looks good but slide 3", [3]), ("everything looks good, but not slide 3", [3]), ("all slides except the third are fine", [3]),
    ("Except for slide 4, the deck is great", [4]), ("slides 1 to 5 are good except slide 3", [3]), ("no complaints except slide 4", [4]),
    ("don't change anything except slide 3", [3]), ("leave everything as is except slide 3", [3]), ("no changes except slide 3", [3]),
    ("كل شيء جيد ما عدا الشريحة الأخيرة", [6]), ("كل الشرائح ممتازة إلا الشريحة الثالثة", [3]), ("كله تمام إلا السلايد الثالث", [3]),
    ("لا تغير إلا الشريحة الثالثة", [3]), ("اترك كل شيء كما هو ما عدا الشريحة الثالثة", [3]), ("ما عدا الشريحة 4 كل شيء ممتاز", [4]),
    # what to do, except: the slide to leave
    ("make everything look good except slide 3", but(3)), ("everything is too dense except slide 3", but(3)), ("clean slides except slide 3", but(3)),
    ("the slides are not good except slide 3", but(3)), ("Everything is great. Translate all slides except slide 3", but(3)),
    ("the text is good but shorten all slides except slide 1", but(1)), ("keep the text short except on slide 3", but(3)),
    ("Except for slide 4, translate everything", but(4)), ("translate everything except the last", but(6)),
    ("اجعل كل الشرائح جميلة ما عدا الشريحة الأولى", but(1)), ("كل الشرائح مش حلوة ما عدا الشريحة الأولى", but(1)),
    ("ترجم العرض للإنجليزية ما عدا الغلاف", but(1))])
def test_except_turns_round_what_is_said(ask, want):
    """"Everything looks good except slide 3" rewrote every slide but the one complained about."""
    assert E.revise_slides_asked(ask, N, SLIDES) == want


@pytest.mark.parametrize("ask,want", [
    ("less text on slides 3 and 4, slide 5 is fine", [3, 4]), ("less text on slide 3, slide 4 and slide 5 are fine", [3]),
    ("shorten slide 3 and slide 4 is good", [3]), ("fix slides 3 and 4, slide 5 stays as is", [3, 4]), ("don't touch slide 1, slide 3 needs less text", [3]),
    ("make slide 2, slide 3 and slide 4 look good", [2, 3, 4]), ("make sure slide 2, slide 3 and slide 4 are good", [2, 3, 4]),
    ("اختصر الشريحتين 3 و4، الشريحة 5 جيدة", [3, 4]), ("less text, slide 5 is fine", but(5)), ("slide 5 is fine, less text", but(5)),
    # the language a slide is in and stays in
    ("translate slide 2 only, keep all other slides in English", [2]), ("translate slide 2 to Arabic and leave the rest in English", [2]),
    ("Translate only slide 2. All other slides remain in English.", [2]), ("translate slide 2 only, the others in English", [2]),
    ("Keep slide 1 in English and translate the rest", but(1)), ("translate the deck to Arabic, but leave the cover in English", but(1)),
    ("ترجم الشريحة 2 فقط وخلي الباقي بالإنجليزي", [2])])
def test_two_things_said_in_one_message(ask, want):
    assert E.revise_slides_asked(ask, N, SLIDES) == want


def led(*said, request=""):
    return lead_with_user_words(request or said[-1], latest_first(list(said)))


@pytest.mark.parametrize("said", [
    ("Make a 6 slide deck on Kenyan tea for the board. The last slide should say which buyers to sign.", "less text"),
    ("Make a deck on our Q3 results. The first slide is the headline number.", "I hate the colours"),
    ("the second slide is empty", "thanks. now translate the deck to Arabic"),
    ("اعمل عرضا من 6 شرائح عن الشاي. الشريحة الأخيرة عن المشترين", "نص أقل")])
def test_an_earlier_message_does_not_choose_the_slides(said):
    assert E.revise_slides_asked(led(*said), N, SLIDES) == ALL


def test_the_latest_message_and_the_request_do():
    first = "Make a 6 slide deck. The last slide says who buys."
    assert E.revise_slides_asked(led(first, "the second slide is empty"), N, SLIDES) == [2]
    assert E.revise_slides_asked(led(first, "yes, do that", request="Shorten the text on slide 3"), N, SLIDES) == [3]
    # the user's exception holds over the model's shorter request, and the model's numbers fill in "the next one"
    assert E.revise_slides_asked(led(first, "translate all slides except the last slide", request="Translate the deck"),
                                 N, SLIDES) == but(6)
    assert E.revise_slides_asked(led(first, "I like the first slide, now make the next one shorter",
                                     request="Shorten slide 2"), N, SLIDES) == [2]


def test_a_request_that_names_the_slide_wins_over_a_misreading():
    """Words no list has: the patterns keep slide 3, but the model read the message and asks for slide 3."""
    odd = "everything looks splendiferous except slide 3"
    assert SC.read(odd, N).slides == tuple(but(3))
    assert E.revise_slides_asked(led("Make a deck", odd, request="Improve slide 3"), N, SLIDES) == [3]
    assert E.revise_slides_asked(led("Make a deck", "I like slide 3. More colour", request="Add colour to slide 3"), N, SLIDES) == [3]
    assert E.revise_slides_asked(led("Make a deck", "I like slide 3. More colour"), N, SLIDES) == ALL      # not "all the others"


def test_the_brief_of_the_deck_is_no_follow_up():
    """The agent repairs the deck it just built: the only message is the request for that deck."""
    said = led("Make a 6 slide deck on tea. The last slide should say who buys.", request="Tighten the text")
    assert E.revise_slides_asked(said, N, SLIDES) == ALL


def test_the_look_of_the_whole_deck_after_a_slide_was_named():
    assert E.whole_deck_look(led("Here is Board.pptx, the last slide is our ask.", "make it look more professional"))
    assert E.whole_deck_look(led("Here is Board.pptx.", "redesign all slides except the last slide"))
    assert not E.whole_deck_look(led("Here is Board.pptx.", "make the last slide look more professional"))
    assert not E.whole_deck_look(led("Redesign the whole deck", "fix the typo in the title"))


def test_slides_added_to_a_deck():
    first = "add two slides on hiring after the last slide"
    assert E._asked_slides(led(first, "less text"), "", [5, 6], 6) == [5, 6]
    assert E._asked_slides(led(first, "less text on the last slide"), "", [5, 6], 6) == [6]
    assert E._asked_slides(led(first, "keep slide 5, shorten the rest"), "", [5, 6], 6) == [6]
    assert E._asked_slides(led(first, "slide 2 is empty"), "", [5, 6], 6) == [2]


@pytest.mark.parametrize("said,want", [("less text", ALL), ("translate all slides except the last slide", but(6)),
                                       ("the second slide is empty", [2]), ("make slide 3 look good", [3]),
                                       ("everything looks good except slide 3", [3])])
def test_the_engine_rewrites_those_slides(tmp_path, monkeypatch, said, want):
    """revise_slides as the office server calls it: the last messages ride on the request, no slide numbers."""
    from engines.forge import build as B
    proj, job, now = tmp_path / "proj", tmp_path / "jobs" / "20261130-100000-slides-a", tmp_path / "jobs" / "20261130-100500-slides-b"
    for d in (proj, job, now):
        d.mkdir(parents=True)
    prs = Presentation()
    for s in SLIDES:
        prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = s["title"]
    for p in (job / "tea.pptx", proj / "tea.pptx"):
        prs.save(str(p))
    for name, v in (("slides.json", SLIDES), ("facts.json", []), ("storyline.json", {})):
        (job / name).write_text(json.dumps(v))
    (job / "delivered.json").write_text(json.dumps({"files": [str(proj / "tea.pptx")]}))
    seen = []

    def build(*a, revise=None, **kw):
        seen.append(sorted(revise))
        raise KeyboardInterrupt
    monkeypatch.setattr(B, "build", build)
    first = "Make a 6 slide deck on Kenyan tea. The last slide should say which buyers to sign."
    with pytest.raises(KeyboardInterrupt):
        E.solve(with_user_words(f"[revise deck: {proj / 'tea.pptx'}] [slides: ] {said}", latest_first([first, said])),
                workdir=str(now), task_id="t", client=None, files=[str(proj / "tea.pptx")])
    assert seen == [want]


def test_a_slide_the_deck_does_not_have_says_nothing():
    assert SC.read("slide 15 is empty", N) == SC.Scope()


@pytest.mark.parametrize("ask", ["الشريحة الأولى والثانية و" * 200, "slide 1 and " * 300, "slides 2, 3, 4, " * 200, "use the look " * 400,
                                 "slide 3 is good, everything is good and nice " * 200 + "except slide 2", "very " * 1000 + "good except slide 3"])
def test_a_long_request_is_read_at_once(ask):
    """One separator could match in two ways, and thirty slides in a row took minutes."""
    import time
    start = time.monotonic()
    SC.read(ask, 40)
    assert time.monotonic() - start < 5
