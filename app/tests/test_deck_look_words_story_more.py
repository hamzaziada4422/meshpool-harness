"""More of the executive summary, the tracker and the case: other inputs that would break the same way, and right decks that must stay silent."""

import pytest

from deck_look import named, save, saying, shapes
from deck import Deck

YEARS = ["2023", "2024", "2025", "2026"]
TWO = (("Leeds loses money", "Six years in a row."), ("June is cheap", "No penalty is due then."))


def _page(d, title, source="Accounts, June 2026"):
    return d.page(title, source=source)


def _proof(d, title):
    p = _page(d, title)
    a, b = p.body.cols(3, 2)
    p.bars(a, YEARS, {"Loss": [2.1, 3.4, 5.2, 9.1]}, title="Loss of Leeds, EUR m")
    p.bullets(b, "The rent doubled", "Two customers left", "Night shifts stayed", head="Why")
    return p


def _pointing(words, titles, **look):
    d = Deck(**look)
    p = _page(d, "We advise to close one of our sites in June")
    p.reasons(p.body, (*TWO[0], words), TWO[1])
    pages = [_proof(d, t) for t in titles]
    return d, p, pages


def _references(p):
    return [s.text for s in named(p.slide, "Page reference")]


# ------------------------------------------------------------------------------------------------------ the page that is meant
@pytest.mark.parametrize("words,titles,at", [
    ("Site 1", ("Site 10 has room for more", "Site 1 loses money every year"), 3),                        # a word, not the letters of a longer one
    ("Leeds loses money", ("Leeds loses money every year now", "Leeds loses money"), 3),                  # the whole title, not the start of another
    ("The company's margin", ("The company’s margin fell for years", "Costs rose by a third since then"), 2),          # typed with another quotation mark
    ("Costs rose ..", ("The margin fell for four years", "Costs rose by a third since then"), 3),
    ("Leeds needs EUR 4m", ("Leeds needs EUR 4m for a new roof", "Hull has room for the stock"), 2)])          # held together with a space that does not break
def test_the_page_is_found_as_a_person_would_find_it(tmp_path, words, titles, at):
    d, p, _ = _pointing(words, titles)
    faults, _ = save(d, tmp_path / "x.pptx")
    assert faults == [] and _references(p) == [f"page {at}"]


@pytest.mark.parametrize("words,titles", [
    ("We advise to close", ("Leeds loses money every year", "Hull has room for the stock")),               # only the page of the reasons itself
    ("7", ("Leeds loses money every year", "Hull has room for the stock")),                                # a number is no title
    ("...", ("Leeds loses money every year", "Hull has room for the stock"))])
def test_what_is_no_title_is_a_fault_and_no_number(tmp_path, words, titles):
    d, p, _ = _pointing(words, titles)
    faults, _ = save(d, tmp_path / "x.pptx")
    assert len(faults) == 1 and f'reason 1 points to "{words}"' in faults[0] and _references(p) == []


def test_a_page_made_earlier_may_stand_for_itself(tmp_path):
    d = Deck()
    proofs = [_proof(d, "Leeds loses money every year"), _proof(d, "Leeds loses money every year")]
    p = _page(d, "We advise to close Leeds in June")
    p.reasons(p.body, (*TWO[0], proofs[1]), (*TWO[1], proofs[0]))
    assert save(d, tmp_path / "x.pptx")[0] == [] and _references(p) == ["page 2", "page 1"]
    other = Deck()
    q = _page(other, "We advise to close Leeds in June")
    q.reasons(q.body, (*TWO[0], proofs[1]), TWO[1])
    assert len(save(other, tmp_path / "y.pptx")[0]) == 1 and _references(q) == []


def test_a_hidden_page_proves_nothing_and_a_section_may(tmp_path):
    d, p, pages = _pointing("Leeds loses", ("Leeds loses money every year", "Hull has room for the stock"))
    pages[0].slide._element.set("show", "0")
    assert len(save(d, tmp_path / "x.pptx")[0]) == 1 and _references(p) == []
    d = Deck()
    p = _page(d, "We advise to close Leeds in June")
    p.reasons(p.body, (*TWO[0], "The loss"), (*TWO[1], "Room"))
    d.section("The loss of Leeds")
    _proof(d, "Leeds loses money every year")
    d.section("Room in Hull")
    _proof(d, "Room in Hull is enough for all of the stock")
    assert save(d, tmp_path / "y.pptx")[0] == [] and _references(p) == ["page 2", "page 5"]                 # the page before the section


def test_between_two_saves_a_page_may_come_go_and_move(tmp_path):
    d, p, _ = _pointing("Leeds loses", ("Hull has room for the stock",))
    assert len(save(d, tmp_path / "a.pptx")[0]) == 1 and _references(p) == []
    _proof(d, "Leeds loses money every year")
    assert save(d, tmp_path / "b.pptx")[0] == [] and _references(p) == ["page 3"]
    ids = d.prs.slides._sldIdLst
    ids.insert(1, ids[2])                                                              # moved by the script, with python-pptx
    assert save(d, tmp_path / "c.pptx")[0] == [] and _references(p) == ["page 2"]
    _proof(d, "Leeds loses money in summer too")
    faults, _ = save(d, tmp_path / "d.pptx")
    assert len(faults) == 1 and "slides 2 and 4" in faults[0] and _references(p) == []


@pytest.mark.parametrize("title,support,rtl,word", [
    ("Wir raten, den Standort im Juni zu schließen", "Der Standort verliert seit Jahren Geld, und die Miete steigt im Juli.", False, "Seite"),
    ("Nous conseillons de fermer le site en juin", "Le site perd de l'argent et le loyer double en juillet.", False, "page"),
    ("Proponemos cerrar la planta en junio", "La planta pierde dinero y el alquiler se dobla en los meses de verano.", False, "página"),
    ("אנו ממליצים לסגור את האתר ביוני", "האתר מפסיד כסף כל שנה.", True, "עמוד")])
def test_the_word_before_the_number_is_in_the_language_of_the_page(tmp_path, title, support, rtl, word):
    d = Deck(rtl=rtl)
    p = _page(d, title)
    p.reasons(p.body, ("Leeds", support, "Hull"), ("Hull", support))
    _proof(d, "Hull has room for all of the stock")
    save(d, tmp_path / "x.pptx")
    assert _references(p) == [f"{word} 2"]


# ------------------------------------------------------------------------------------------------------- how reasons are given
@pytest.mark.parametrize("given", [("Leeds loses money", "June is cheap"), (["Leeds loses money"], ["June is cheap", None, None]), (("Leeds loses money", "", ""), None, ("", ""), ("", "June is cheap"))])
def test_reasons_with_less_in_them_are_drawn_with_what_they_have(tmp_path, given):
    d = Deck()
    p = _page(d, "We advise to close Leeds in June")
    p.reasons(p.body, *given)
    assert save(d, tmp_path / "x.pptx")[0] == []
    assert [s.text for s in shapes(p.slide) if s.name == "Number"] == ["1", "2"] and not [s for s in shapes(p.slide) if s.name == "Text" and s.text in ("", "None")]
    assert p.made[-1][2]["items"] == [["Leeds loses money", ""], ["June is cheap", ""]]


@pytest.mark.parametrize("given", [([("Leeds loses money", "Six years"), ("June is cheap", "No penalty")],), (("a", "b", "c", "d"), ("a", "b")), (("Leeds", ["one", "two"]), ("June", "")), (3, 4)])
def test_reasons_of_another_form_are_an_error_with_an_example(given):
    d = Deck()
    p = _page(d, "We advise to close Leeds in June")
    with pytest.raises(ValueError, match=r"p\.reasons\(p\.body"):
        p.reasons(p.body, *given)
    with pytest.raises(TypeError, match="box"):
        p.reasons(*TWO)


@pytest.mark.parametrize("over", ["numbers", "text", "panel beside"])
def test_reasons_may_stand_under_what_leads_up_to_them(tmp_path, over):
    d = Deck()
    p = _page(d, "We advise to close Leeds in June and move the stock to Hull")
    top, low = p.body.rows(1, 3)
    if over == "text":
        p.text(top, "The board asked in March whether both sites are needed after the move of the port.")
    else:
        p.numbers(top, ("EUR 9.1m", "lost in 2026", "accounts"), ("EUR 2.6m", "saved a year", "rent and power"), ("6", "years of losses", "2021 to 2026"))
    if over == "panel beside":
        low, b = low.cols(2, 1)
        p.panel(b, "Close Leeds in June", "Offer every driver a place in Hull", head="What the board decides")
    p.reasons(low, *TWO, ("Hull can take the stock", "The new hall stands half empty."))
    assert save(d, tmp_path / "x.pptx") == ([], [])


def test_reasons_over_a_table_do_not_draw_it_into_the_last_one(tmp_path):
    d = Deck(paper="A4")
    p = _page(d, "We advise to close Leeds in June")
    a, b = p.body.rows(2, 1)
    p.reasons(a, *TWO, ("Hull can take the stock", "The new hall stands half empty."))
    p.steps(b, ("1 June", "Tell the staff", "Head of staff"), ("12 June", "Move the stock", "COO"))
    save(d, tmp_path / "x.pptx")
    said = [s for s in shapes(p.slide) if s.name == "Text"]
    assert named(p.slide, "Table")[0].y - said[-1].b >= (said[-1].y - said[-2].b) / 2 - 0.12


def test_the_first_claim_is_level_with_the_heading_of_the_panel(tmp_path):
    d = Deck()
    p = _page(d, "We advise to close Leeds in June")
    a, b = p.body.cols(2, 1)
    p.reasons(a, *TWO, ("Hull can take the stock", "The new hall stands half empty."))
    p.panel(b, "Close Leeds in June", "Offer every driver a place in Hull", head="What the board decides")
    save(d, tmp_path / "x.pptx")
    assert saying(p.slide, "Leeds loses money")[0].y == pytest.approx(saying(p.slide, "What the board decides")[0].y, abs=0.02)
