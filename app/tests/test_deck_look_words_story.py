"""The story of a deck: the executive summary that points to its pages, the line that says where the reader is, a case with its
result, and the remarks that know these parts."""
import time

import pytest
from pptx.oxml.ns import qn

from deck_look import (IDS, SIDES, Colours, drawn_right, faint, items, named, off_the_page, opened, plain, right, save, saying,
                       shapes, words_over_words)
import deck as D
from deck import Deck

KINDS = ("bars", "line", "table")
YEARS = ["2023", "2024", "2025", "2026"]


def _full(faults):
    """Without the word that a page is empty: a page made to try one thing holds little."""
    return [f for f in faults if "empty" not in f and "fills only" not in f]


def _content(d, i, title=None, ar=False):
    """One good page, no two in a row alike."""
    p = d.page(title or (f"السبب رقم {i} يوضح أن الشمال ينمو أسرع" if ar else f"Reason {i} shows that the north grows faster"), source="الحسابات، يونيو 2026" if ar else "Accounts, June 2026")
    a, b = p.body.cols(*((3, 2) if i % 3 else (2, 3)))
    if i % 3 == 1:
        a, b = p.body.rows(3, 1)
    vals = [i + 1, i + 2.5, i + 3.5, i + 6]
    name = "الإيراد، مليون يورو" if ar else "Revenue, EUR m"
    if i % 3 == 2:
        p.line(a, YEARS, {"الشمال" if ar else "North": vals}, title=name)
    else:
        p.bars(b if not i % 3 else a, YEARS, {"الشمال" if ar else "North": vals}, title=name)
    words = ("المتاجر الجديدة فتحت أبوابها", "الأسعار بقيت كما هي", "الموظفون بقوا معنا") if ar else ("New stores opened their doors", "Prices stayed where they were", "The staff stayed with us")
    p.bullets(a if not i % 3 else b, *words, head="ما الذي تغير" if ar else "What changed")
    return p


def _summary(reasons, after=("Leeds loses EUR 4m a year", "Hull has room for all of the stock", "The lease ends in June"), order=None, **look):
    d = Deck(**look)
    d.cover("Close Leeds in June", "For the board")
    p = d.page("We advise to close Leeds in June and move the stock to Hull", source="Accounts, June 2026")
    p.reasons(p.body, *reasons)
    pages = {}
    for i in order or range(len(after)):
        pages[after[i]] = _content(d, i + 1, after[i])
    return d, p, pages


THREE = (("Leeds loses money", "It has lost money in each of the last six years, and the rent doubles in July.", "Leeds loses"),
         ("Hull can take the stock", "The new hall stands half empty and lies forty minutes away.", "Hull has room"),
         ("June is the only cheap moment", "The lease ends then, and no penalty is due.", "The lease ends"))


def _reference(slide):
    """{the number written: the shape} of the page references."""
    import re
    return {int(m[1]): s for s in shapes(slide) if (m := re.fullmatch(r"(?:page|صفحة) (\d+)", s.text))}


def _linked_to(prs, s):
    """The number of the slide that a click on this shape opens."""
    to = s.shape.click_action.target_slide
    return next((n for n, sl in enumerate(prs.slides, 1) if to is not None and sl.slide_id == to.slide_id), None)


# ------------------------------------------------------------------------------------------------------ executive summary
@pytest.mark.parametrize("look", SIDES, ids=IDS)
def test_each_reason_points_to_the_page_that_proves_it(tmp_path, look):
    d, p, _ = _summary(THREE, **look)
    faults, _ = save(d, tmp_path / "r.pptx")
    assert _full(faults) == []
    prs = opened(tmp_path / "r.pptx")
    slide = prs.slides[1]
    refs = _reference(slide)
    assert sorted(refs) == [3, 4, 5]
    assert all(s.text.startswith("صفحة" if look.get("rtl") else "page") for s in refs.values())
    for n, s in refs.items():
        assert _linked_to(prs, s) == n
        assert not list(s.shape._element.txBody.iter(qn("a:hlinkClick")))             # PowerPoint would draw a linked run blue with a line under it
        claim = saying(slide, THREE[n - 3][0])[0]
        assert s.x < claim.mx if look.get("rtl") else s.r > claim.mx
        assert claim.y - 0.1 <= s.my <= claim.b
    assert words_over_words(slide) == [] and faint(prs) == [] and off_the_page(prs) == []
    assert not [x for x in D._slide_items(prs) if x.slide == 2]                        # the numbers of reasons and pages are no figures


def test_the_parts_of_a_reason_have_their_sizes(tmp_path):
    d, p, _ = _summary(THREE)
    save(d, tmp_path / "s.pptx")

    def size(text):
        return next(r.font for s in saying(p.slide, text) for q in s.shape.text_frame.paragraphs for r in q.runs if text in plain(r.text))
    assert size("Leeds loses money").bold and size("Leeds loses money").size.pt == 18              # as large as on every other page when there is room
    assert 16 <= size("It has lost money").size.pt <= 18
    first = next(s for s in shapes(p.slide) if s.text == "1")
    run = first.shape.text_frame.paragraphs[0].runs[0]
    assert run.font.size.pt == 28 and run.font.bold and run.font.color.theme_color == D.MAIN


@pytest.mark.parametrize("words,after", [("Leeds wins", ("Leeds loses EUR 4m a year", "Hull has room for all")),
                                         ("Leeds", ("Leeds loses EUR 4m a year", "Leeds has no room left")),
                                         ("Leeds loses EUR 4m a year", ("Leeds loses EUR 4m a year", "Leeds loses EUR 4m a year"))], ids=["no page", "two pages", "one title twice"])
def test_a_reference_that_is_not_one_page_is_a_fault_and_writes_no_number(tmp_path, words, after):
    d, p, _ = _summary((("Leeds loses money", "Six years in a row.", words), ("June is cheap", "No penalty is due then.")), after)
    faults, _ = save(d, tmp_path / "x.pptx")
    assert len([f for f in faults if words in plain(f)]) == 1, faults
    assert _reference(p.slide) == {}


@pytest.mark.parametrize("words", ["leeds LOSES", "Leeds loses EUR 4m", "Leeds loses EUR 4m a year.", " Leeds loses "])
def test_the_first_words_of_a_title_find_it_however_they_are_typed(tmp_path, words):
    d, p, _ = _summary((("Leeds loses money", "Six years in a row.", words), ("June is cheap", "No penalty is due then.")))
    faults, _ = save(d, tmp_path / "w.pptx")
    assert not any("Leeds" in f for f in faults) and list(_reference(p.slide)) == [3]


def test_a_page_that_moves_takes_its_number_along(tmp_path):
    for order, want in (([0, 1, 2], {"Leeds loses money": 3, "June is the only": 5}), ([2, 1, 0], {"Leeds loses money": 5, "June is the only": 3})):
        d, p, _ = _summary(THREE, order=order)
        save(d, tmp_path / "m.pptx")
        refs = _reference(p.slide)
        for word, n in want.items():
            claim = saying(p.slide, word)[0]
            assert claim.y - 0.1 <= refs[n].my <= claim.b


def test_a_deck_saved_twice_has_its_references_once(tmp_path):
    d, p, _ = _summary(THREE)
    save(d, tmp_path / "a.pptx")
    once = len(shapes(p.slide))
    faults, _ = save(d, tmp_path / "b.pptx")
    assert _full(faults) == [] and len(shapes(p.slide)) == once and sorted(_reference(p.slide)) == [3, 4, 5]


def test_a_reason_may_do_without_support_and_page(tmp_path):
    d, p, _ = _summary((("Leeds loses money in every month of the year",), ("Hull can take the stock", "", "Hull has room"), ("June is the only cheap moment", "No penalty is due.")))
    faults, _ = save(d, tmp_path / "o.pptx")
    assert _full(faults) == [] and list(_reference(p.slide)) == [4]
    assert [g for k, _, g in p.made if k == "reasons"][0]["items"][0][0] == "Leeds loses money in every month of the year"
    assert not [s for s in shapes(p.slide) if s.shape.has_text_frame and not s.text and s.shape.shape_type == 17]            # no empty text box


def test_one_reason_is_an_error_with_an_example():
    with pytest.raises(ValueError, match=r"reasons|p\.text"):
        _summary(THREE[:1])
    with pytest.raises(ValueError, match=r"reasons"):
        _summary(())


def test_five_reasons_are_too_many(tmp_path):
    d, p, _ = _summary([(f"Claim {w} of the board", "It is proved further on.") for w in ("one", "two", "three", "four", "five")])
    faults, _ = save(d, tmp_path / "5.pptx")
    assert any("four" in f or "reasons" in f for f in faults), faults


def test_reasons_take_figures_by_name(tmp_path):
    d = Deck()
    d.figures({"loss": "EUR 4m"})
    p = d.page("We advise to close Leeds in June", source="Accounts, June 2026")
    p.reasons(p.body, ("Leeds loses {loss} a year", "The rent alone is more than {loss}.", "Leeds costs {loss}"), ("Hull can take the stock", "The hall stands half empty."))
    _content(d, 1, "Leeds costs {loss} a year")
    faults, _ = save(d, tmp_path / "n.pptx")
    assert _full(faults) == [] and list(_reference(p.slide)) == [2] and saying(p.slide, "loses EUR 4m a year") and not saying(p.slide, "{")


@pytest.mark.parametrize("each,fine", [(34, True), (70, False)])
def test_a_page_of_reasons_may_hold_180_words(tmp_path, each, fine):
    support = " ".join(["The hall stands half empty and lies close by"] * 9).split()[:each]
    d, p, _ = _summary([(f"Hull has room for part {w}", " ".join(support) + ".") for w in ("one", "two", "three", "four")])
    _, remarks = save(d, tmp_path / "w.pptx")
    assert any(r.startswith("slide 2") and " words" in r for r in remarks) != fine, remarks


# ----------------------------------------------------------------------------------------------------- the section tracker
PARTS = ["Summary", "The offer", "The margin", "The plan"]


def _long(n, parts=PARTS, **look):
    """n content pages, spread over sections with these names."""
    d = Deck(**look)
    d.cover("Close Leeds in June", "For the board")
    each = max(1, n // max(1, len(parts)))
    for i in range(n):
        if parts and i % each == 0 and i // each < len(parts):
            d.section(parts[i // each])
        _content(d, i + 1, ar=bool(look.get("rtl")))
    return d


def _tracker(slide):
    return named(slide, "Tracker")


@pytest.mark.parametrize("look,parts", [({}, PARTS), ({"rtl": True}, ["الملخص", "العرض", "هامش الربح", "الخطة"])], ids=IDS[:2])
def test_a_long_deck_says_on_each_page_where_it_is(tmp_path, look, parts):
    d = _long(12, parts, **look)
    faults, remarks = save(d, tmp_path / "t.pptx")
    assert faults == [] and not any("section" in r for r in remarks)
    prs = opened(tmp_path / "t.pptx")
    at, part = {}, 0
    for n, slide in enumerate(prs.slides, 1):
        if slide.slide_layout.name == "Section":
            part += 1
            at[parts[part - 1]] = n
    here = 0
    for n, slide in enumerate(prs.slides, 1):
        names = _tracker(slide)
        if slide.slide_layout.name != "Page":
            here += slide.slide_layout.name == "Section"
            assert names == []
            continue
        assert [s.text for s in sorted(names, key=lambda s: s.x, reverse=bool(look.get("rtl")))] == parts
        assert len({round(s.y, 2) for s in names}) == 1 and names[0].y == pytest.approx(0.17, abs=0.03) and max(s.b for s in names) <= 0.46
        bold = [s.text for s in names if any(r.font.bold for q in s.shape.text_frame.paragraphs for r in q.runs)]
        assert bold == [parts[here - 1]]
        assert {s.text: _linked_to(prs, s) for s in names} == at
        assert not any(list(s.shape._element.txBody.iter(qn("a:hlinkClick"))) for s in names)
        assert not any(s.r > t.x + 0.01 for s, t in zip(sorted(names, key=lambda s: s.x), sorted(names, key=lambda s: s.x)[1:]))
    assert faint(prs) == [] and off_the_page(prs) == []
    assert not [x for x in items(prs) if x[1] in parts]


@pytest.mark.parametrize("n,parts", [(1, []), (3, []), (9, PARTS), (10, PARTS[:1]), (12, [])])
def test_a_short_deck_or_one_without_parts_has_no_tracker(tmp_path, n, parts):
    d = _long(n, parts)
    faults, remarks = save(d, tmp_path / "n.pptx")
    assert faults == [] and not any(_tracker(p.slide) for p in d.pages)
    assert sum("section" in r for r in remarks) == (1 if n >= 10 and not parts else 0), remarks


def test_a_deck_saved_twice_has_its_tracker_once(tmp_path):
    d = _long(12)
    save(d, tmp_path / "a.pptx")
    save(d, tmp_path / "b.pptx")
    assert {len(_tracker(p.slide)) for p in d.pages if not p.cover} == {4}


LONG = ["Where the company stands today, and how it came to this", "The offer: what the buyer wants to pay and what he leaves out", "The margin of the northern stores in the last ten years",
        "Customers, contracts and what happens when the largest one leaves", "Buildings and leases", "People: the managers who stay and those who go with the seller",
        "Risks, and what each of them would cost in the first two years", "The plan until the end of 2028"]


@pytest.mark.parametrize("look", SIDES, ids=IDS)
def test_forty_pages_with_eight_long_names_keep_the_tracker_on_one_line(tmp_path, look):
    d = _long(40, LONG, **look)
    save(d, tmp_path / "f.pptx")
    prs = opened(tmp_path / "f.pptx")
    wide = prs.slide_width / 914400
    for slide in prs.slides:
        if slide.slide_layout.name == "Page":
            names = _tracker(slide)
            assert names and len({round(s.y, 2) for s in names}) == 1
            assert min(s.x for s in names) >= D.EDGE - 0.02 and max(s.r for s in names) <= wide - D.EDGE + 0.02
            for s in names:
                size = s.shape.text_frame.paragraphs[0].runs[0].font.size.pt
                assert D._lines(s.text, size, s.w + 0.02, True) == 1, s.text
    assert off_the_page(prs) == []


def test_the_tracker_costs_little_time(tmp_path):
    took, drawn = ([], []), []
    for _ in range(3):                                                                 # in turn, and the time of this process alone: the machine may be busy
        for parts, times in zip(([], PARTS), took):
            d = _long(40, parts)
            t = time.process_time()
            save(d, tmp_path / "time.pptx")
            times.append(time.process_time() - t)
            drawn.append(len(_tracker(d.pages[-1].slide)))
    assert drawn[:2] == [0, 4]
    assert min(took[1]) <= 1.5 * min(took[0]), took


# ------------------------------------------------------------------------------------------------------------------- a case
DONE = ["Closed two halls that stood half empty", "Bought power for three years ahead", "Moved the night shift to the port"]
RESULT = (("31%", "of sales", "from 12% in 2022"), ("EUR 4m", "saved a year", "power and rent"))
WORDS = {"en": ("Situation", "Approach", "Result"), "ar": ("الوضع", "النهج", "النتيجة"), "fr": ("Situation", "Démarche", "Résultat")}


def _case(title="A northern dairy tripled its own brand in three years", situation="The dairy sold milk under the names of others and had no say over the price.", done=DONE, results=RESULT, **look):
    d = Deck(**look)
    p = d.page(title, source="Project files, 2025")
    p.case(p.body, situation, list(done), *results)
    return d, p


@pytest.mark.parametrize("look", SIDES, ids=IDS)
def test_a_case_shows_situation_approach_and_result(tmp_path, look):
    d, p = _case(**look)
    faults, _ = save(d, tmp_path / "c.pptx")
    assert _full(faults) == []
    prs = opened(tmp_path / "c.pptx")
    heads = [next(s for s in shapes(p.slide) if s.text == w) for w in WORDS["en"]]
    if look.get("paper"):
        assert [round(s.y, 9) for s in heads] == sorted({round(s.y, 9) for s in heads})            # one under the other
    else:
        assert len({round(s.y, 2) for s in heads}) == 1
        xs = [s.x for s in heads]
        assert xs == sorted(xs, reverse=bool(look.get("rtl")))
    colours = Colours(prs)
    figs = named(prs.slides[0], "Figure")
    assert [s.text for s in figs] == ["31%", "EUR 4m"]
    assert not named(prs.slides[0], "Panel") and {colours.behind(prs.slides[0], s) for s in figs} == {colours.page(prs.slides[0])}          # no boxes
    assert [k for k, _, _ in p.made] == ["case"]
    assert words_over_words(prs.slides[0]) == [] and faint(prs) == [] and off_the_page(prs) == []
    got = dict((f, k) for k, f in items(prs))
    assert got["31%"].startswith("of sales") and got["EUR 4m"].startswith("saved a year")
    assert sum(f == "EUR 4m" for _, f in items(prs)) == 1


@pytest.mark.parametrize("lang,title,situation,rtl", [
    ("en", "A dairy tripled its own brand in three years", "The dairy sold milk under other names.", False),
    ("fr", "Une laiterie a triplé sa marque en trois ans", "La laiterie vendait son lait sous d'autres marques et n'avait pas de prise sur les prix.", False),
    ("ar", "ضاعف مصنع الألبان علامته ثلاث مرات في ثلاث سنوات", "كان المصنع يبيع الحليب بأسماء الآخرين.", True)])
def test_the_headings_of_a_case_are_in_the_language_of_the_deck(tmp_path, lang, title, situation, rtl):
    d, p = _case(title, situation, rtl=rtl)
    save(d, tmp_path / "l.pptx")
    said = [s.text for s in shapes(p.slide)]
    assert all(w in said for w in WORDS[lang]), said


@pytest.mark.parametrize("n,fine", [(1, True), (5, True), (6, False)])
def test_more_than_five_things_done_are_too_many(tmp_path, n, fine):
    d, p = _case(done=[f"Step {w} closed a hall" for w in ("one", "two", "three", "four", "five", "six")[:n]])
    faults, _ = save(d, tmp_path / "d.pptx")
    assert (not any("five" in f or "done" in f for f in faults)) == fine, faults


@pytest.mark.parametrize("results", [(), (("Better", "for the staff", ""),)])
def test_a_case_without_a_figure_is_remarked_on_and_no_fault(tmp_path, results):
    d, p = _case(results=results)
    faults, remarks = save(d, tmp_path / "z.pptx")
    assert not any("figure" in f for f in faults) and any("figure" in r for r in remarks), (faults, remarks)


@pytest.mark.parametrize("part", ["reasons", "case"])
def test_these_parts_right_across_under_an_exhibit_are_a_summary_at_the_foot(tmp_path, part):
    d = Deck()
    p = d.page("Leeds lost more in each of the last four years", source="Accounts, June 2026")
    top, low = p.body.rows(1, 1)
    p.bars(top, YEARS, {"Loss": [2.1, 3.4, 5.2, 9.1]}, title="Loss of Leeds, EUR m")
    if part == "reasons":
        p.reasons(low, ("The rent doubled",), ("Two customers left",))
    else:
        p.case(low, "The rent doubled.", ["Closed the hall"], ("EUR 4m", "saved", ""))
    faults, _ = save(d, tmp_path / "foot.pptx")
    assert any("summary" in f for f in faults), faults


# ------------------------------------------------------------------------------------------------ what the remarks know
def test_the_proofs_are_those_of_the_guide():
    assert D.PROOFS == ("numbers", "bars", "line", "scatter", "bridge", "table", "compare", "reasons", "case", "plan", "timeline", "steps", "picture", "text")


def test_an_outline_takes_the_new_proofs(tmp_path):
    def remarks(first):
        d = Deck()
        d.outline("Close Leeds in June.", [("We advise to close Leeds in June", first), ("A dairy tripled its own brand in three years", "case")])
        p = d.page("We advise to close Leeds in June", source="Accounts, June 2026")
        p.reasons(p.body, *[x[:2] for x in THREE])
        p = d.page("A dairy tripled its own brand in three years", source="Project files, 2025")
        p.case(p.body, "The dairy sold milk under the names of others.", DONE, *RESULT)
        return [r for r in save(d, tmp_path / "o.pptx")[1] if "proof" in r]
    assert remarks("reasons") == []
    assert len(remarks("case")) == 1


def test_advice_said_in_a_reason_is_not_late(tmp_path):
    d = Deck()
    d.options("Close Leeds", "Keep Leeds")
    d.limits([])
    d.outline("Close Leeds.", [("The board has one question to answer", "reasons"), ("Hull has room for all of the stock", "bars"), ("Close Leeds in June, when the lease ends", "bars")])
    p = d.page("The board has one question to answer", source="Accounts, June 2026")
    p.reasons(p.body, ("We should close Leeds in June", "It has lost money for six years."), ("Hull can take the stock", "The hall stands half empty."))
    _content(d, 1, "Hull has room for all of the stock")
    _content(d, 2, "Close Leeds in June, when the lease ends")
    _, remarks = save(d, tmp_path / "late.pptx")
    assert not any("open until" in r for r in remarks), remarks


def test_a_figure_told_in_the_new_parts_counts(tmp_path):
    d = Deck()
    p = d.page("Leeds loses EUR 4.2m a year and should close", source="Accounts, June 2026")
    p.reasons(p.body, ("Leeds loses EUR 4.2m a year", "No other site loses money."), ("The rent alone is EUR 4.2m", "It doubles in July."), ("Closing saves EUR 4.2m", "The stock moves to Hull."))
    _, remarks = save(d, tmp_path / "thrice.pptx")
    assert any("three times" in r for r in remarks), remarks


def test_every_look_bears_a_range(tmp_path):
    """The bars of a valuation hold pairs: whatever walks the series of a chart must not stop at them."""
    d = Deck()
    d.options("Accept", "Refuse")
    d.limits([])
    for i in range(3):
        p = d.page(f"The offer is fair by method {'ABC'[i]}", source="Valuation, June 2026")
        p.bars(p.body, ["Peers", "Deals", "Cash"], {"Offer": [176, 176, 170]}, title="Value, EUR m")
        p.made[-1][2]["series"] = {"Value": [(167, 211), (178, 222), (172, 214)], "Offer": [176, 176, None]}
    save(d, tmp_path / "pairs.pptx")                                                    # it asserts that no look broke


@pytest.mark.parametrize("part", ["panel", "reasons", "case"])
def test_pages_that_are_read_take_the_middle_size(tmp_path, part):
    d = Deck()
    p = d.page("Leeds lost more in each of the last four years", source="Accounts, June 2026")
    if part == "panel":
        a, b = p.body.cols(2, 1)
        p.bars(a, YEARS, {"Loss": [2.1, 3.4, 5.2, 9.1]}, title="Loss of Leeds, EUR m")
        p.panel(b, "The rent doubled", "Two customers left", "Night shifts stay", head="Why")
    elif part == "reasons":
        p.reasons(p.body, *[x[:2] for x in THREE])
    else:
        p.case(p.body, "The dairy sold milk under other names.", DONE, *RESULT)
    save(d, tmp_path / "m.pptx")
    sizes = {r.font.size.pt for s in shapes(p.slide) if s.text and not s.shape.is_placeholder and s.name not in ("Source", "Figure") and not s.text.isdigit()
             for q in s.shape.text_frame.paragraphs for r in q.runs}
    assert sizes and max(sizes) <= 18 and min(sizes) >= 11, sizes                            # as large as on every other page


# ------------------------------------------------------------------------------------------------------------- whole decks
@pytest.mark.parametrize("look", SIDES, ids=IDS)
def test_a_board_paper_raises_nothing(tmp_path, look):
    """The answer with its reasons, their proofs, and a case. No outline is asked for below five pages."""
    ar = look.get("rtl")

    def w(en, arabic):
        return arabic if ar else en
    titles = [w("Leeds loses EUR 4m a year", "يخسر موقع ليدز 4 ملايين يورو في السنة"), w("Hull has room for all of the stock", "يتسع موقع هال لكل المخزون")]
    d = Deck(**look)
    d.cover(w("Close Leeds in June", "إغلاق ليدز في يونيو"), w("For the board", "لمجلس الإدارة"))
    p = d.page(w("We advise to close Leeds in June and move the stock to Hull", "ننصح بإغلاق ليدز في يونيو ونقل المخزون إلى هال"), source=w("Accounts, June 2026", "الحسابات، يونيو 2026"))
    a, b = p.body.rows(2, 1) if look.get("paper") else p.body.cols(2, 1)
    p.reasons(a, (w("Leeds loses money every year", "ليدز يخسر كل سنة"),
                  w("It has lost money for six years in a row, and the rent doubles in July. No customer would leave with it, since all of them are served from Hull already.",
                    "يخسر الموقع منذ ست سنوات متتالية، ويتضاعف الإيجار في يوليو. ولن يرحل معه أي عميل، لأن جميع العملاء يُخدمون من هال منذ الآن."), titles[0]),
              (w("Hull can take the stock", "هال يتسع للمخزون"),
               w("The new hall stands half empty and lies forty minutes away from the port. Its managers have moved a warehouse twice before, and both times within one weekend.",
                 "القاعة الجديدة نصف فارغة وتبعد أربعين دقيقة عن الميناء. وقد نقل مديروها مستودعًا مرتين من قبل، وفي كل مرة خلال عطلة أسبوع واحدة."), titles[1]),
              (w("June is the only cheap moment", "يونيو هو الوقت الأقل كلفة"),
               w("The lease ends then, and no penalty is due to the landlord. A year later the closure would cost as much as it saves.",
                 "ينتهي العقد عندها ولا تُدفع أي غرامة للمالك. وبعد سنة ستكلف عملية الإغلاق بقدر ما توفر.")))
    if look.get("paper"):
        p.steps(b, (w("1 June", "1 يونيو"), w("Tell the staff", "إبلاغ الموظفين"), w("Head of staff", "مدير الموظفين")), (w("12 June", "12 يونيو"), w("Move the stock", "نقل المخزون"), w("COO", "مدير العمليات")),
                (w("30 June", "30 يونيو"), w("Hand back the keys", "تسليم المفاتيح"), w("CFO", "المدير المالي")))
    else:
        p.panel(b, w("Approve the closure of Leeds by the end of June", "الموافقة على إغلاق ليدز قبل نهاية يونيو"), w("Release the money for the move", "صرف المال اللازم للنقل"),
                w("Let the managers offer every driver a place in Hull", "السماح للمديرين بعرض مكان في هال على كل سائق"), head=w("What the board decides", "ما يقرره المجلس"))
    _content(d, 1, titles[0], ar)
    _content(d, 2, titles[1], ar)
    p = d.page(w("A dairy in the north closed a site in ten weeks", "أغلق مصنع ألبان في الشمال موقعًا خلال عشرة أسابيع"), source=w("Project files, 2025", "ملفات المشروع، 2025"))
    p.case(p.body, w("Two of its sites did the work of one, and the smaller one had lost money for years. The owners feared that customers and drivers would leave when it closed.",
                     "كان موقعان يؤديان عمل موقع واحد، وظل الأصغر يخسر لسنوات. وكان الملاك يخشون أن يرحل العملاء والسائقون عند إغلاقه."),
           [w("Told customers in person, before the papers wrote about it", "أبلغ العملاء شخصيًا قبل أن تكتب الصحف عن ذلك"), w("Offered every driver a place on the larger site", "عرض على كل سائق مكانًا في الموقع الأكبر"),
            w("Moved the stock at night, hall by hall", "نقل المخزون ليلًا، قاعة بعد قاعة"), w("Let the smaller site to a neighbour", "أجّر الموقع الأصغر لأحد الجيران")],
           ("EUR 2.6m", w("saved a year", "وفر سنوي"), w("rent and power", "الإيجار والكهرباء")), ("98%", w("of customers stayed", "من العملاء بقوا"), w("a year later", "بعد سنة")))
    faults, remarks = save(d, tmp_path / "board.pptx")
    if look.get("paper"):                                                              # a case is little for a whole sheet
        faults, remarks = _full(faults), _full(remarks)
    assert (faults, remarks) == ([], []), (faults, remarks)
    prs = opened(tmp_path / "board.pptx")
    assert faint(prs) == [] and off_the_page(prs) == [] and all(words_over_words(s) == [] for s in prs.slides)
    if not look.get("paper"):
        drawn_right(tmp_path, "board.pptx")


def test_a_training_deck_raises_nothing(tmp_path):
    d = Deck()
    d.cover("How we answer a customer who is angry", "Training for new colleagues")
    p = d.page("Three habits calm nearly every customer")
    p.reasons(p.body, ("Listen until they stop", "Nobody hears an answer while they still talk. Take a note, say nothing yet, and let them come to the end of the story, also when you know the order and have the reply ready from the first sentence on.", "Listening"),
              ("Say back what you heard", "They want to know that you understood what went wrong and what it meant for their day. One sentence is enough, in their own words, and it must hold nothing that sounds like an excuse for us.", "Saying it back"),
              ("Promise only what you can keep", "A small promise that is kept is worth more than a large one. Say who does what, and by when, then write it down where the next colleague finds it, and call back even when there is no news to give."))
    p = d.page("Listening tells you which of five cases you have", source="Training notes, May 2026")
    p.table(p.body, [["What they say", "What it often means", "What you do first"], ["Where is my order?", "Nobody told them about a delay", "Look up the driver and call back"],
                     ["This is the wrong thing", "Two orders were mixed up", "Ask what the label says"], ["It is broken", "They need a new one today", "Send one, then ask how it happened"],
                     ["I want my money back", "They have asked before", "Read the notes of the last call"], ["Let me talk to your boss", "They feel that nobody listens", "Say back what you heard"]])
    p = d.page("Saying it back shows that you understood them", source="Call log, May 2026")
    p.case(p.body, "A baker got no flour on a Saturday morning, with a queue at the door. The driver had gone to the old address, and nobody at the depot had told him about the move.",
           ["Said back what was missing, and since when", "Called the driver at once, with the baker on the line", "Offered nothing that we could not keep", "Rang the baker again at noon"],
           ("40 min", "until the flour came", "from the first call on"), ("3", "calls in all", "two of them by us"))
    right(d, tmp_path / "t.pptx")
