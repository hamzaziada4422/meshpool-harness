"""More of the executive summary, the tracker and the case: other inputs that would break the same way, and right decks that must stay silent."""
import re

import pytest
from pptx.util import Inches

from deck_look import IDS, SIDES, drawn_right, faint, items, named, off_the_page, opened, plain, save, saying, shapes, words_over_words
import deck as D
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


# ------------------------------------------------------------------------------------------------------------------ the tracker
def _parts(names, n=12, **look):
    d = Deck(**look)
    each = n // len(names)
    for i in range(n):
        if i % each == 0 and i // each < len(names):
            d.section(names[i // each])
        _proof(d, f"Reason {i + 1} shows that Leeds has no future")
    return d


def _over(d, k):
    return [s.text for s in named(d.pages[k].slide, "Tracker")]


@pytest.mark.parametrize("names,want", [
    (["The north: sales of all stores in the last ten years", "The north: costs of all stores in the last ten years", "The south, and what it would take to hold it until the end of 2030"],
     "1 of 3, The north: sales of all stores in the last ten years"),                                     # cut, two of them would have one name
    (["Der Markt und die Lage der Kunden im ganzen Norden des Landes", "Die Kosten der Standorte und der Weg zu einer besseren Marge", "Der Plan für die Jahre bis zum Ende des Vertrags mit der Stadt"],
     "1 von 3, Der Markt und die Lage der Kunden im ganzen Norden des Landes")])
def test_names_that_do_not_fit_become_a_place(tmp_path, names, want):
    d = _parts(names, paper="A4")
    save(d, tmp_path / "x.pptx")
    assert _over(d, 1) == [want] and _over(d, -1)[0].startswith("3 ")


def test_names_are_cut_at_their_first_comma_when_they_are_too_long(tmp_path):
    d = _parts(["The offer: what the buyer wants to pay and what he leaves out", "Customers, contracts and what happens when the largest one leaves",
                "People: the managers who stay and those who go with the seller", "The plan until 10:30 on the last day of 2028"])
    save(d, tmp_path / "x.pptx")
    assert _over(d, 1) == ["The offer", "Customers", "People", "The plan until 10:30 on the last day of 2028"]


def test_a_logo_of_the_script_is_not_written_over(tmp_path):
    d = _parts(["Summary", "The offer", "The plan"])
    d.pages[1].slide.shapes.add_shape(1, Inches(0.6), Inches(0.1), Inches(1.4), Inches(0.3))               # where the names stand
    d.pages[2].slide.shapes.add_shape(1, Inches(11.8), Inches(0.1), Inches(0.9), Inches(0.3))              # beside them
    save(d, tmp_path / "x.pptx")
    assert _over(d, 1) == [] and _over(d, 2) == _over(d, 3) == ["Summary", "The offer", "The plan"]


def test_the_tracker_follows_the_deck_from_save_to_save(tmp_path):
    d = _parts(["Summary", "The offer"], 10)
    save(d, tmp_path / "a.pptx")
    assert _over(d, 1) == ["Summary", "The offer"]
    d.section("The plan")
    _proof(d, "The plan needs two more months than we have")
    save(d, tmp_path / "b.pptx")
    assert _over(d, 1) == _over(d, -1) == ["Summary", "The offer", "The plan"]
    for p in d.pages[1:4]:
        p.slide._element.set("show", "0")                                             # eight pages are left
    save(d, tmp_path / "c.pptx")
    assert not any(named(p.slide, "Tracker") for p in d.pages)


def test_pages_before_the_first_section_are_in_none(tmp_path):
    d = Deck()
    _proof(d, "We advise to close Leeds in June")
    for i in range(10):
        if i in (0, 5):
            d.section(("The offer", "The plan")[i // 5])
        _proof(d, f"Reason {i + 1} shows that Leeds has no future")
    save(d, tmp_path / "x.pptx")

    def bold(p):
        return [s.text for s in named(p.slide, "Tracker") if s.shape.text_frame.paragraphs[0].runs[0].font.bold]
    assert _over(d, 0) == ["The offer", "The plan"] and bold(d.pages[0]) == [] and bold(d.pages[2]) == ["The offer"] and bold(d.pages[-1]) == ["The plan"]


def test_a_high_page_number_is_no_figure(tmp_path):
    d = Deck()
    d.figures({"loss": "EUR 9.1m"})
    p = _page(d, "We advise to close Leeds in June")
    p.reasons(p.body, (*TWO[0], "Leeds loses {loss} by reason 12"), TWO[1])
    for i in range(12):
        if i in (0, 6):
            d.section("The loss" if not i else "The way out for EUR 7.7m")
        _proof(d, f"Leeds loses {{loss}} by reason {i + 1}")
    faults, _ = save(d, tmp_path / "x.pptx")
    assert faults == [] and _references(p) == ["page 15"] and [n for n, what in d.notes if "15" in what or "7.7" in what] == [9]
    assert [n for n in named(d.pages[2].slide, "Tracker") if "7.7" in n.text]
    assert [x.slide for x in D._slide_items(opened(tmp_path / "x.pptx")) if "7.7" in x.shown] == [9]         # on its own page, not on the twelve that name it


# -------------------------------------------------------------------------------------------------------------------- the case
CASE = ("The dairy sold milk under the names of others and had no say over the price.", ["Closed two halls that stood half empty", "Bought power for three years ahead", "Moved the night shift to the port"])
RESULT = (("31%", "of sales", "from 12% in 2022"), ("EUR 4m", "saved a year", "power and rent"), ("98%", "of customers stayed", "a year later"))


@pytest.mark.parametrize("look", SIDES, ids=IDS)
@pytest.mark.parametrize("n", [1, 2, 3])
def test_one_to_three_results_are_right(tmp_path, look, n):
    d = Deck(**look)
    p = _page(d, "A northern dairy tripled its own brand in three years")
    p.case(p.body, *CASE, *RESULT[:n])
    faults, _ = save(d, tmp_path / "x.pptx")
    assert faults == [] or look.get("paper") and all("empty" in f for f in faults)
    prs = opened(tmp_path / "x.pptx")
    assert words_over_words(prs.slides[0]) == [] and off_the_page(prs) == [] and faint(prs) == []
    boxes = [s for s in shapes(p.slide) if s.name == "Figure"]
    if not look.get("paper"):                                                          # one under the other, down to the foot of the lines
        assert len({round(s.x, 2) for s in boxes}) == 1 and all(a.b < b.y for a, b in zip(boxes, boxes[1:]))
    assert sorted(f for _, f in items(prs)) == sorted([r[0] for r in RESULT[:n]] + ["12%"])


@pytest.mark.parametrize("situation,done,results", [(CASE[0], "Closed two halls", RESULT[:1]), ([CASE[0], "It lost money."], CASE[1], ("31%",)), (CASE[0], (*CASE[1], None, ""), (["31%", None, None], None))])
def test_a_case_given_in_another_way_is_drawn_too(tmp_path, situation, done, results):
    d = Deck()
    p = _page(d, "A northern dairy tripled its own brand in three years")
    p.case(p.body, situation, done, *results)
    assert save(d, tmp_path / "x.pptx")[0] == [] and not saying(p.slide, "None") and len(named(p.slide, "Figure")) == 1


@pytest.mark.parametrize("given", [("", CASE[1]), (CASE[0], []), (None, None)])
def test_a_case_without_words_is_an_error_with_an_example(given):
    d = Deck()
    p = _page(d, "A northern dairy tripled its own brand in three years")
    with pytest.raises(ValueError, match=r"p\.case\(p\.body"):
        p.case(p.body, *given)
    with pytest.raises(TypeError, match="box"):
        p.case(*CASE, RESULT[0])


def test_figures_by_name_stand_in_a_case_and_a_case_with_figures_needs_a_source(tmp_path):
    for source in ("Project files, 2025", ""):
        d = Deck()
        d.figures({"share": "31%", "before": "12%"})
        p = _page(d, "A northern dairy tripled its own brand in three years", source)
        p.case(p.body, "The dairy sold {before} under its own name.", ["Raised its own share to {share}", "Closed two halls"], ("{share}", "of sales", "from {before}"))
        faults, _ = save(d, tmp_path / "x.pptx")
        assert [("no source" in f) for f in faults] == ([] if source else [True]) and not saying(p.slide, "{") and p.made[-1][2]["results"] == [["31%", "of sales", "from 12%"]]


def test_two_cases_on_a_page_and_one_beside_a_chart(tmp_path):
    d = Deck()
    p = _page(d, "Two dairies closed a site and kept their customers")
    for b in p.body.rows(1, 1):
        p.case(b, CASE[0], CASE[1][:2], RESULT[0])
    p = _page(d, "A northern dairy tripled its own brand in three years")
    a, b = p.body.cols(1, 1)
    p.bars(a, YEARS, {"Own brand": [12, 17, 24, 31]}, title="Own brand, % of sales")
    p.case(b, CASE[0], CASE[1][:2], RESULT[1])
    faults, _ = save(d, tmp_path / "x.pptx")
    assert faults == [] and all(words_over_words(p.slide) == [] for p in d.pages)


def test_three_cases_in_a_row_are_meant_to_look_alike(tmp_path):
    d = Deck()
    for town in ("Hull", "York", "Genk"):
        p = _page(d, f"A dairy in {town} tripled its own brand in three years", "Project files, 2025")
        p.case(p.body, f"The dairy in {town} sold milk under the names of others and had no say over the price that shops asked for it.", CASE[1], *RESULT[:2])
    assert save(d, tmp_path / "x.pptx") == ([], [])


# ------------------------------------------------------------------------------------------------------------- what the remarks know
def test_a_range_of_results_is_a_loss_when_all_of_it_is(tmp_path):
    d = Deck()
    p = _page(d, "Only Leeds loses money in every case")
    p.bars(p.body, ["Leeds", "Hull", "York"], {"Result": [-4, -1, 3]}, title="Result by site, EUR m")
    p.made[-1][2]["series"] = {"Result": [(-9, -2), (-1, 3), (2, 6)]}
    assert not [r for r in save(d, tmp_path / "x.pptx")[1] if "alone" in r]
    p.made[-1][2]["series"] = {"Result": [(-9, -2), (-3, -1), (2, 6)]}
    assert [r for r in save(d, tmp_path / "x.pptx")[1] if "alone" in r]


# ------------------------------------------------------------------------------------------------------------------ whole decks
def _strategy(**look):
    """Eleven pages in four parts that advise a choice, as a strategy team would hand them over."""
    ar = look.get("rtl")

    def w(en, arabic):
        return arabic if ar else en
    sites = [w("Leeds", "ليدز"), w("Hull", "هال"), w("York", "يورك"), w("Genk", "جنك"), w("Breda", "بريدا")]
    src = w("Management accounts, June 2026", "حسابات الإدارة، يونيو 2026")
    d = Deck(**look)
    d.cover(w("Two sites instead of three", "موقعان بدلًا من ثلاثة"), w("For the board", "لمجلس الإدارة"))
    t = [w("Leeds has lost money in each of the last four years", "خسر ليدز المال في كل من السنوات الأربع الماضية"), w("Hull stands half empty since the port has moved", "هال نصف فارغ منذ انتقال الميناء"),
         w("Closing in June costs less than any later date", "الإغلاق في يونيو أقل كلفة من أي موعد آخر")]
    d.section(w("Summary", "الملخص"))
    p = d.page(w("Close Leeds in June and serve its customers from Hull", "إغلاق ليدز في يونيو وخدمة عملائه من هال"), source=src)
    a, b = p.body.rows(3, 1) if look.get("paper") else p.body.cols(2, 1)
    p.reasons(a, (t[0], w("The rent went up twice, and the two largest customers followed the port. Nothing in the plan of the site brings them back.", "ارتفع الإيجار مرتين، ورحل أكبر عميلين مع الميناء. ولا شيء في خطة الموقع يعيدهما."), t[0]),
              (w("Hull can take all of the stock", "يتسع هال لكل المخزون"), w("The new hall was built for twice the volume, and its people know the goods.", "بُنيت القاعة الجديدة لضعف الحجم، والعاملون فيها يعرفون البضائع."), t[1]),
              (w("June is the only cheap moment", "يونيو هو الوقت الوحيد غير المكلف"), w("The lease ends then without a penalty. The next chance comes five years later.", "ينتهي العقد عندها دون غرامة. والفرصة التالية بعد خمس سنوات."), t[2]))
    if look.get("paper"):
        p.steps(b, ("12 May", "Tell the staff", "Head of staff"), ("1 June", "Move the stock", "COO"), ("30 June", "Hand back the keys", "CFO"))
    else:
        p.panel(b, w("Close Leeds by the end of June", "إغلاق ليدز قبل نهاية يونيو"), w("Offer every driver a place in Hull", "عرض مكان في هال على كل سائق"), w("Look again at York in a year", "مراجعة يورك بعد سنة"), head=w("What the board decides", "ما يقرره المجلس"))
    said = [w("The rent went up twice", "ارتفع الإيجار مرتين"), w("Two customers followed the port", "رحل عميلان مع الميناء"), w("Night shifts stayed as they were", "بقيت النوبات الليلية كما هي")]

    def bars(title, vals, name, wide=(3, 2), names=YEARS):
        p = d.page(title, source=src)
        a, b = p.body.cols(*(wide if not look.get("paper") else (3, 2)))
        p.bars(a, names, {name.split("،" if ar else ",")[0]: vals}, title=name)
        p.panel(b, *said, head=w("Why it is so", "السبب"))

    def line(title, vals, name):
        p = d.page(title, source=src)
        a, b = p.body.rows(3, 1)
        p.line(a, YEARS, {name.split("،" if ar else ",")[0]: vals}, title=name)
        p.bullets(b, *said, head=w("What changed", "ما الذي تغير"))

    def table(title, rows, name):
        p = d.page(title, source=src)
        p.table(p.body, rows, title=name)
    rows = [[w("Site", "الموقع"), w("Halls", "القاعات"), w("Staff", "الموظفون"), w("Rent, EUR m", "الإيجار، مليون يورو"), w("Result, EUR m", "النتيجة، مليون يورو")],
            *[[s, str(h), str(st), r, e] for s, h, st, r, e in zip(sites, (4, 6, 3, 5, 5), (112, 140, 77, 121, 118), ("2.1", "1.4", "0.9", "1.7", "1.6"), ("-4.0", "1.8", "0.4", "2.2", "2.9"))]]
    d.section(w("The loss", "الخسارة"))
    bars(t[0], [2.1, 2.6, 3.3, 4.0], w("Loss of Leeds, EUR m", "خسارة ليدز، مليون يورو"))
    line(w("Leeds sells less while its rent rises every year", "يبيع ليدز أقل بينما يرتفع إيجاره كل سنة"), [41, 38, 33, 29], w("Sales of Leeds, EUR m", "مبيعات ليدز، مليون يورو"))
    table(w("No other site loses money", "لا يخسر أي موقع آخر"), rows, w("The five sites in 2026", "المواقع الخمسة في 2026"))
    d.section(w("Room in Hull", "السعة في هال"))
    bars(t[1], [88, 71, 60, 52], w("Halls in use at Hull, %", "القاعات المستخدمة في هال، %"))
    line(w("Hull reaches nine in ten customers of Leeds within a day", "يصل هال إلى تسعة من كل عشرة من عملاء ليدز خلال يوم"), [80, 84, 88, 91], w("Customers reached in a day, %", "العملاء خلال يوم، %"))
    p = d.page(w("A dairy in the north did the same in ten weeks", "فعل مصنع ألبان في الشمال الأمر نفسه في عشرة أسابيع"), source=w("Project files, 2025", "ملفات المشروع، 2025"))
    p.case(p.body, w("Two of its sites did the work of one, and the smaller one had lost money for years. The owners feared that customers would leave.", "كان موقعان يؤديان عمل موقع واحد، وظل الأصغر يخسر لسنوات. وخشي الملاك أن يرحل العملاء."),
           [w("Told customers in person", "أبلغ العملاء شخصيًا"), w("Offered every driver a place on the larger site", "عرض على كل سائق مكانًا في الموقع الأكبر"), w("Moved the stock at night, hall by hall", "نقل المخزون ليلًا، قاعة بعد قاعة")],
           ("EUR 2.6m", w("saved a year", "وفر سنوي"), w("rent and power", "الإيجار والكهرباء")), ("98%", w("of customers stayed", "من العملاء بقوا"), w("a year later", "بعد سنة")))
    d.section(w("The way there", "الطريق إلى ذلك"))
    bars(t[2], [1.1, 3.0, 3.4, 3.9], w("Cost of closing, EUR m", "كلفة الإغلاق، مليون يورو"), (3, 2), [w("June", "يونيو"), w("July", "يوليو"), w("August", "أغسطس"), w("September", "سبتمبر")])
    table(w("Every hall of Leeds has a place to go", "لكل قاعة في ليدز مكان تنتقل إليه"), [[w("Goods", "البضائع"), w("From", "من"), w("To", "إلى"), w("Nights", "الليالي")],
          *[[g, sites[0], x, str(k)] for g, x, k in ((w("Milk", "الحليب"), sites[1], 4), (w("Cheese", "الجبن"), sites[1], 6), (w("Fruit", "الفاكهة"), sites[2], 3), (w("Fish", "السمك"), sites[3], 5), (w("Eggs", "البيض"), sites[4], 2))]], w("Moves by kind of goods", "النقل حسب نوع البضائع"))
    line(w("Most drivers of Leeds live closer to Hull than to the port", "يسكن معظم سائقي ليدز أقرب إلى هال من الميناء"), [51, 58, 63, 70], w("Drivers who live closer, %", "السائقون الأقرب، %"))
    p = d.page(w("The first steps fall in May, before the lease ends", "تقع الخطوات الأولى في مايو قبل انتهاء العقد"), source=src)
    a, b = p.body.rows(1, 1)
    p.timeline(a, (w("12 May", "12 مايو"), w("Staff told", "إبلاغ الموظفين")), (w("1 June", "1 يونيو"), w("Stock moves", "نقل المخزون"), "", "key"), (w("30 June", "30 يونيو"), w("Keys go back", "تسليم المفاتيح")))
    p.steps(b, (w("12 May", "12 مايو"), w("Tell the staff and the two unions", "إبلاغ الموظفين والنقابتين"), w("Head of staff", "مدير الموظفين")), (w("1 June", "1 يونيو"), w("Move the first two halls", "نقل أول قاعتين"), w("COO", "مدير العمليات")),
            (w("30 June", "30 يونيو"), w("Hand back the keys", "تسليم المفاتيح"), w("CFO", "المدير المالي")))
    return d


@pytest.mark.parametrize("look", SIDES, ids=IDS)
def test_a_strategy_recommendation_with_its_tracker_raises_nothing(tmp_path, look):
    d = _strategy(**look)
    d.outline("Close Leeds in June.", [(plain(d._story_title(p)), next(k for k, _, _ in p.made)) for p in d.pages if not p.cover])
    faults, remarks = save(d, tmp_path / "s.pptx")
    if look.get("paper"):                                                              # one chart is little for a whole sheet
        faults, remarks = ([x for x in found if "empty" not in x] for found in (faults, remarks))
    assert (faults, remarks) == ([], []), remarks
    prs = opened(tmp_path / "s.pptx")
    assert faint(prs) == [] and off_the_page(prs) == [] and all(words_over_words(s) == [] for s in prs.slides)
    assert [int(re.search(r"\d+", s.text)[0]) for s in named(prs.slides[2], "Page reference")] == [5, 9, 13]
    assert all(len(named(p.slide, "Tracker")) == (0 if p.cover else 4) for p in d.pages)
    if not look.get("paper"):
        drawn_right(tmp_path, "s.pptx")


def test_a_deck_without_any_data_raises_nothing(tmp_path):
    d = Deck()
    d.cover("How we work after the move", "For the teams of Leeds and Hull")
    p = d.page("Three rules hold from the first day in Hull")
    a, b = p.body.cols(2, 1)
    p.reasons(a, ("Nobody loses a place", "Every driver and every clerk of Leeds has an offer in writing before the first pallet leaves, and nobody has to answer within a week.", "Each move"),
              ("Customers hear it from us", "The person they know calls them, says what changes for them and who picks up the phone from June on.", "A dairy"),
              ("The night shift goes first", "It has the fewest customers at the door, so what goes wrong there can be put right by the morning."))
    p.panel(b, "Say by Friday which of the shifts you want", "Tell us whom your customers trust", "Bring what you need for the first week", head="What we ask of you")
    p = d.page("Each move has one person who answers for it")
    a, b = p.body.rows(3, 2)
    p.bullets(b, "Whoever has the name in the last column decides on the day and does not have to ask", "A date moves only when the four of them agree", head="What the names mean")
    p.steps(a, ("12 May", "Write to all of the staff", "Head of staff"), ("20 May", "Call the first customers", "Head of sales"), ("1 June", "Move the night shift", "COO"), ("30 June", "Hand back the keys", "CFO"))
    p = d.page("A dairy in the north kept its people the same way", source="Talk with its head of staff, May 2026")
    p.case(p.body, "Two of its sites did the work of one. The owners feared that people would leave before the move was over, as they had done at another firm the year before.",
           ["Told the staff before the papers knew", "Gave everybody a name to call", "Moved one hall at a time", "Kept the canteen open to the last day"], ("10", "weeks for the move", "one hall a week"), ("0", "drivers left", "in the year after"))
    assert save(d, tmp_path / "x.pptx") == ([], [])


def test_an_empty_page_of_reasons_or_a_case_is_not_told_to_replace_its_panels(tmp_path):
    d = Deck()
    p = _page(d, "We advise to close Leeds in June")
    p.reasons(p.body, "Leeds loses money", "June is cheap")
    p = _page(d, "A northern dairy tripled its own brand in three years")
    p.case(p.body, "It had no say over the price.", ["Closed two halls"], RESULT[0])
    empty = [r for r in save(d, tmp_path / "x.pptx")[1] if "is empty" in r]
    assert len(empty) == 2 and "under each claim" in empty[0] and "further result" in empty[1] and not any("panels" in r for r in empty)


def test_a_deck_of_one_page_raises_nothing(tmp_path):
    d = Deck()
    _proof(d, "Leeds lost more in each of the last four years")
    assert save(d, tmp_path / "x.pptx") == ([], [])


@pytest.mark.parametrize("first,n,told", [("line", 5, 1), ("table", 7, 1), ("line", 4, 0), ("line and words", 5, 0), ("reasons", 5, 0), ("numbers", 5, 0), ("compare", 5, 0), ("steps", 5, 0)])
def test_a_deck_that_begins_with_an_exhibit_alone_is_told_what_comes_first(tmp_path, first, n, told):
    d = Deck()
    p = _page(d, "Leeds has lost more in each of the last four years")
    if first == "reasons":
        p.reasons(p.body, *TWO)
    elif first == "numbers":
        p.numbers(p.body.rows(1, 3)[0], ("EUR 9.1m", "lost in 2026", "accounts"), ("6", "years of losses", "2021 to 2026"))
        p.line(p.body.rows(1, 3)[1], YEARS, {"Loss": [2.1, 3.4, 5.2, 9.1]}, title="Loss of Leeds, EUR m")
    elif first == "compare":
        p.compare(p.body, ["Close", "Keep"], [("Cost, EUR m", "1.1", "4.0"), ("Drivers", "move", "stay")], pick="Close")
    elif first == "steps":
        p.steps(p.body, ("12 May", "Tell the staff", "Head of staff"), ("1 June", "Move the stock", "COO"))
    elif first == "table":
        p.table(p.body, [["Site", "Result, EUR m"], ["Leeds", "-9.1"], ["Hull", "3.0"]], title="Result by site")
    else:
        a, b = p.body.cols(3, 2)
        p.line(a if "words" in first else p.body, YEARS, {"Loss": [2.1, 3.4, 5.2, 9.1]}, title="Loss of Leeds, EUR m")
        if "words" in first:
            p.panel(b, "Close Leeds in June", head="What we advise")
    for i in range(n - 1):
        _proof(d, f"Reason {i + 1} shows that Leeds has no future")
    remarks = save(d, tmp_path / "x.pptx")[1]
    assert sum("begins with a single exhibit" in r for r in remarks) == told, remarks
