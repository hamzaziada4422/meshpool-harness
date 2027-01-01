"""What the second review of the page parts found, each case as the reviewer built it: a writer's own total, years that are counts, time words
in the next steps, the marks of Arabic, and names that lay across the lines of a two-by-two."""
import shutil

import pytest
from pptx.oxml.ns import qn

from deck_look import D, cells, charts, items, named, opened, plain, save, saying, shapes, tables

Deck = D.Deck
YEARS = ["2023", "2024", "2025"]
WHY = ("The lease was renewed at twice the price", "Two customers left because delivery took longer")
REASONS = (("The rent ends in June", "Both leases end on 30 June 2026 and need no notice."), ("The orders move to Leeds", "Leeds has room for the 1,200 orders a week."),
           ("The staff can follow", "26 of 38 have said that they would move."))


def _page(tmp_path, draw, title="Leeds costs more than it earns", panel=True, cols=(3, 2), source="June accounts", **kw):
    d = Deck(**kw)
    p = d.page(title, source=source)
    a, b = p.body.cols(*cols) if panel else (p.body, None)
    draw(p, a)
    if panel:
        p.panel(b, *WHY)
    faults, remarks = save(d, tmp_path / "a.pptx")
    prs = opened(tmp_path / "a.pptx")
    return prs.slides[0], faults, remarks, items(prs)


# ------------------------------------------------------------------------------------------------------------- totals
def _stack(tmp_path, total, pay=(500, 530, 560), **kw):
    return _page(tmp_path, lambda p, a: p.bars(a, YEARS, {"Rent": [400, 420, 440], "Pay": list(pay), "Total": list(total)}, title="Cost, EUR m", **{"stacked": True, **kw}))


def test_a_total_that_is_not_the_sum_is_printed_as_given_and_both_are_named(tmp_path):
    slide, faults, remarks, got = _stack(tmp_path, [909, 959, 1010])
    assert faults == [] and {v for n, v in got if "Total" in n} == {"909", "959", "1,010"}
    assert len([r for r in remarks if "909" in r and "900" in r]) == 1


def test_a_total_that_is_the_sum_as_it_is_rounded_is_not_remarked_on(tmp_path):
    slide, faults, remarks, _ = _page(tmp_path, lambda p, a: p.bars(a, YEARS, {"Rent": [3.4, 3.1, 3.0], "Pay": [6.4, 7.2, 8.1], "Total": [9.9, 10.4, 11.1]}, title="Cost, EUR m", stacked=True))
    assert faults == [] == [r for r in remarks if "empty under the panel" not in r]              # two short points leave half the page beside a chart


def test_a_total_with_a_word_more_is_not_added_to_its_own_parts(tmp_path):
    """"Total cost" was drawn as a part, under a total of the kit twice as high."""
    parts = {"Rent": [3.4, 3.1, 3.0], "Pay": [6.4, 7.2, 8.1]}
    for name, values, told in (("Total cost", [9.9, 10.4, 11.1], 0), ("Cost total", [9.9, 10.4, 11.1], 1), ("Total Energies", [2, 3, 4], 0)):
        slide, faults, remarks, got = _page(tmp_path, lambda p, a: p.bars(a, YEARS, {**parts, name: values}, title="Cost, EUR m", stacked=True))        # noqa: B023
        assert faults == [] and len([r for r in remarks if "call it Total" in r]) == told
        assert ("19.7" in {v for _, v in got}) is (name == "Cost total") and all(f"{v:.1f}" in {x for n, x in got if n.startswith(name) or name in n} for v in values)


def test_a_total_with_a_part_left_out_does_not_stand_on_the_stack_as_a_part(tmp_path):
    """It was drawn on top of its own parts, under a total of the kit: 2,100 for a cost of 1,200."""
    slide, faults, remarks, got = _stack(tmp_path, [1200, 1300, 1400])
    assert {v for n, v in got if "Total" in n} == {"1,200", "1,300", "1,400"} and any("1,200" in r and "900" in r and "Other" in r for r in remarks)


@pytest.mark.parametrize("kw,pay", [({"across": True}, (500, 530, 560)), ({"stacked": "100%"}, (500, 530, 560)), ({}, (500, -20, 560))], ids=["lying", "shares", "a loss"])
def test_a_total_that_has_no_place_is_said_to_be_left_out(tmp_path, kw, pay):
    total = [400 + pay[0], 420 + pay[1], 440 + pay[2]]
    slide, faults, remarks, got = _stack(tmp_path, total, pay, **kw)
    shown = {v for n, v in got if "Total" in n}
    assert faults == [] and (shown or len([r for r in remarks if '"Total" is left out' in r]) == 1)


@pytest.mark.parametrize("how", [{"mark": ["Total"]}, {"mark": [("2025", "Total")]}, {"highlight": ["Total"]}], ids=["mark", "one column", "highlight"])
def test_a_total_can_be_brought_out(tmp_path, how):
    slide, faults, remarks, _ = _stack(tmp_path, [900, 950, 1000], **how)
    assert faults == [] == [r for r in remarks if "empty under the panel" not in r]


def test_no_total_stands_over_a_column_of_one_part(tmp_path):
    slide, faults, _, _ = _page(tmp_path, lambda p, a: p.bars(a, YEARS, {"Rent": [3, 4, 5], "Pay": [None, 5, 6]}, title="Cost, EUR m", stacked=True))
    text = [x.text for x in charts(slide)[0]._chartSpace.iter(qn("a:t"))]
    assert faults == [] and "3" not in [t for t in text if t and t.strip() == "3"]


# ------------------------------------------------------------------------------------------------------------- limits
def test_the_name_of_a_limit_and_its_figure_are_told_apart(tmp_path):
    for across in (True, False):
        slide, faults, _, _ = _page(tmp_path, lambda p, a: p.bars(a, YEARS, {"Cost": [3, 4, 6], "Limit 2025": [5] * 3}, title="Cost, EUR m", across=across))        # noqa: B023
        said = [s.text for s in shapes(slide)] + [str(s.name) for c in charts(slide) for q in c.plots for s in q.series]
        assert faults == [] and any("Limit 2025: 5" in t for t in said) and not any("Limit 2025 5" in t for t in said)


def test_the_legend_of_three_lines_on_a_wall_keeps_its_room(tmp_path):
    slide, faults, _, _ = _page(tmp_path, lambda p, a: p.line(a, YEARS, {"Phase 1": [4, 4.5, 6], "Phase 2": [3, 3.5, 7], "Limit 2025": [5] * 3}, title="Cost, EUR m"), paper="wall")
    lay = charts(slide)[0].legend._element.find(qn("c:layout"))
    assert faults == [] and (lay is None or len(lay) == 0), "pinned for one row, it broke into two over the axis"


# ------------------------------------------------------------------------------------------------------------- points
POINTS = {"Leeds": (1950, 3.2), "Hull": (2010, 2.1), "York": (2080, 9), "Ghent": (1990, 4)}


@pytest.mark.parametrize("x,years", [("Employees", False), ("Price per m2, EUR", False), ("Orders a day", False), ("Units a year", False), ("Stores opened", False), ("Year-end staff", False), ("Sales last year", False),
                                     ("Opened", True), ("Opening year", True), ("Baujahr", True), ("Année d'ouverture", True), ("Year", True), ("Year of opening", True), ("سنة الافتتاح", True)])
def test_only_an_axis_that_says_so_holds_years(tmp_path, x, years):
    slide, faults, _, got = _page(tmp_path, lambda p, a: p.scatter(a, POINTS, x=x, y="Sales, EUR m"))
    assert faults == [] and ({"1,950", "2,010", "2,080", "1,990"} <= {v for _, v in got}) is not years
    assert all("1950" not in v for _, v in got)


ROUTES = {"Portsmouth to Caen": (4.6, 3), "Dover to Calais": (8, 8), "Hull to Ghent": (4.9, 7), "Leeds": (2, 2), "Harwich to Hoek": (5.5, 5.4)}


def test_no_name_lies_across_the_lines_of_a_two_by_two():
    asked = {0: {"right": (5.1, 3, 6.5, 3.2), "left": (3.0, 3, 4.5, 3.2)}, 1: {"right": (4.8, 1, 5.6, 1.2)}}
    got, lost = D._free_places(asked, [((5, 0, 5, 10), None)], [], (0, 0, 10, 10), [])
    assert got[0] in ("left", "right") and lost == [1], "a name that has no other place is told, and not drawn over the line"


def test_a_two_by_two_with_long_names_keeps_them_in_their_corner(tmp_path):
    slide, faults, remarks, _ = _page(tmp_path, lambda p, a: p.scatter(a, ROUTES, x="Ease, 0 to 10", y="Saving, 0 to 10", corners=["Later", "Now", "Leave", "Refit"]))
    ser = next(s for s in charts(slide)[0].plots[0].series if s.name == "Portsmouth to Caen")
    assert faults == [] and ser._element.find(".//" + qn("c:dLblPos")).get("val") == "l" and not any("no room for the name" in r for r in remarks)


def test_the_ends_of_an_arabic_axis_are_written_in_arabic(tmp_path):
    slide, faults, _, _ = _page(tmp_path, lambda p, a: p.scatter(a, {"أ": (9, 6), "ب": (7, 3), "ج": (5.5, 21), "د": (4, 24)}, x="السهولة، 0 to 10", y="الهامش، %، من 0 إلى 30"),
                                title="العملاء الكبار يتركون ربحا قليلا في المدن", rtl=True)
    said = ["".join(x.text for x in t.iter(qn("a:t"))) for t in charts(slide)[0]._chartSpace.iter(qn("c:title"))]
    assert faults == [] and any("السهولة، من 0 إلى 10" in plain(t) for t in said) and any("من 0 إلى 30" in plain(t) for t in said)
    assert D._ends_in_arabic("Ease, 0 to 10") == "Ease, 0 to 10"


def test_judgements_without_a_source_are_asked_who_gave_the_marks(tmp_path):
    marks = {"Hull": (8, 8), "Leeds": (3, 2), "York": (4, 7), "Ghent": (7, 3)}
    for x, asked in (("Ease, 0 to 10", True), ("Saving, EUR m", False)):
        _, faults, _, _ = _page(tmp_path, lambda p, a: p.scatter(a, marks, x=x, y="Value, 0 to 10"), source="")          # noqa: B023
        assert len(faults) == 1 and ("who gave the marks" in faults[0]) is asked


# ------------------------------------------------------------------------------------------------------------- steps
WHEN = [("Now", "12 May", "Friday"), ("Before Friday", "Within two weeks", "By 31 January"), ("This week", "Today", "Next month"), ("Avant vendredi", "Sous deux semaines", "31 janvier"),
        ("Day 1", "Day 30", "Day 90"), ("Sofort", "Bis Freitag", "3.5."), ("12.05", "14.06.", "20/07"), ("2027", "End of 2027", "H1 2028")]
NEVER = [("Version 1.2", "Version 1.3", "Version 2.0"), ("1.1", "1.2", "2.1"), ("Phase 1", "Phase 2", "Phase 3"), ("2025 budget", "2026 budget", "2027 budget"), ("Step 1", "Step 2", "Step 3"), ("Release 12.05", "Release 12.06", "Release 12.07")]


@pytest.mark.parametrize("when", WHEN + NEVER, ids=lambda w: w[0])
@pytest.mark.parametrize("who", [("CFO", "COO", "CEO"), ("The CFO", "The COO", "Team lead"), ("Anna Berg, CFO and head of finance", "Bo Lund, COO", "Cy Ek")], ids=["roles", "the", "names"])
def test_steps_have_all_their_headings_or_none(tmp_path, when, who):
    slide, faults, _, _ = _page(tmp_path, lambda p, a: p.steps(a, *zip(when, ("Call the bank about the loan", "Sign the lease of the hall", "Pick the person for the site"), who)), panel=False)
    table = tables(slide)[0]
    head = cells(table)[0]
    assert faults == [] and (head[1:] != ["Call the bank about the loan", who[0]]) is (when in WHEN) and (when not in WHEN or all(head))
    heavy = [ln for ln in table._tbl.iter(qn("a:lnT"), qn("a:lnB")) if int(ln.get("w") or 0) >= 12700]
    assert bool(heavy) is (when in WHEN), "a heavy line with no headings over it says nothing"


def test_arabic_steps_stand_from_the_right_in_every_program(tmp_path):
    """LibreOffice and its PDF draw a table that only says that it runs right to left the other way round."""
    rows = [("12 مايو", "توقيع عقد القاعة", "مدير العمليات"), ("20 مايو", "نقل 40 موظفا إلى المبنى", "مدير الموارد"), ("1 يونيو", "إغلاق الموقع القديم", "المدير المالي")]
    slide, faults, remarks, got = _page(tmp_path, lambda p, a: p.steps(a, *rows), title="ثلاث خطوات تنقل العمل إلى القاعة الجديدة", panel=False, rtl=True)
    table = tables(slide)[0]
    assert faults == [] and cells(table)[0] == list(D._STEP_HEADS["ar"]) and cells(table)[1] == list(rows[0]) and plain(table.cell(1, 2).text) == rows[0][0]
    assert table._tbl.tblPr.get("rtl") is None and not any("mirror" in r for r in remarks)
    assert [(n.partition(",")[0], v) for n, v in got] == [("20 مايو", "40")], "the check of the figures reads it from the right"


# ------------------------------------------------------------------------------------------------------------- plan
@pytest.mark.parametrize("title,items_,first,month,kw", [
    ("نفتتح القاعة في يونيو بعد تجهيز المبنى", [("تجهيز القاعة", "Jan", "May", "مدير العمليات"), ("نقل المخزون", "June", "Aug", "مدير المخزن")], "المسار", "يناير", {"rtl": True}),
    ("Nous ouvrons la halle en juin et le stock est transféré", [("Aménager la halle", "Jan", "May", "DG"), ("Transférer le stock", "June", "Aug", "DG")], "Chantier", "janv.", {}),
    ("The site closes in June and the stock is moved", [("Empty the hall", "janvier", "mai", "COO"), ("Move the stock", "juin", "août", "COO")], "Workstream", "Jan", {}),
], ids=["ar", "fr", "en"])
def test_a_plan_speaks_the_language_of_its_deck_whatever_its_months_are(tmp_path, title, items_, first, month, kw):
    slide, faults, _, _ = _page(tmp_path, lambda p, a: p.plan(a, {items_[0][0].split()[-1]: items_}), title=title, panel=False, **kw)
    head = cells(tables(slide)[0])[0]
    assert faults == [] and first in head and month in head


# ------------------------------------------------------------------------------------------------------------- figures and marks
def test_a_mark_of_direction_does_not_hide_the_currency(tmp_path):
    for figure in ("USD -5.2m", "-USD 5.2m", "$-5m", "-35%"):
        slide, _, _, got = _page(tmp_path, lambda p, a: p.numbers(a, (figure, "الربح", "")), title="الربح هبط بعد تجديد عقد الإيجار في الجيزة", panel=False, rtl=True)          # noqa: B023
        assert got == [("الربح", figure)] and named(slide, "Figure")[0].shape.text_frame.text.startswith("\u200e")


@pytest.mark.parametrize("title", ["-35% في وقت التسليم بعد نقل المخزن", "الربح هبط -35% في الجيزة وحدها"])
def test_an_outline_finds_its_pages_from_right_to_left(tmp_path, title):
    d = Deck(rtl=True)
    d.outline("الربح هبط في الجيزة", [(title, "text")])
    d.page(title, source="الحسابات")
    d.page("التكلفة ثابتة", source="الحسابات")
    faults, remarks = save(d, tmp_path / "a.pptx")
    assert not any("not drawn" in x for x in faults + remarks), (faults, remarks)
    assert D._unmarked(d.pages[0].slide.shapes.title.text_frame.text).replace("\u2212", "-") == title and d._story_title(d.pages[0]).replace("\u2212", "-") == title


@pytest.mark.parametrize("text,held", [("ربح 5 مليون ريال في 2025", "5~مليون~ريال"), ("نحو 26 ألف درهم", "26~ألف~درهم"), ("3 ملايين يورو", "3~ملايين~يورو"), ("12 مليار جنيه", "12~مليار~جنيه"),
                                       ("3,2 millions d'euros en 2025", "3,2~millions~d'euros"), ("20 milliards", "20~milliards"), ("4 Mio. Euro Umsatz", "4~Mio.~Euro"), ("1,2 Mrd. EUR", "1,2~Mrd.~EUR"),
                                       ("20 Tausend", "20~Tausend"), ("5 million euros", "5~million~euros")])
def test_a_figure_keeps_its_unit_in_the_languages_of_the_kit(text, held):
    assert held in D._held(text).replace("\u00a0", "~") and D._held(text).replace("\u00a0", " ") == text


def test_a_bridge_rounds_halves_as_the_chart_beside_it(tmp_path):
    steps = [("Budget 2025", 834.5), ("Price", 122.5), ("Cost", -260.5), ("Actual 2025", 696.5)]
    slide, faults, _, got = _page(tmp_path, lambda p, a: p.bridge(a, steps, title="EBITDA, EUR k"))
    said = next(s for s in slide.shapes if s.has_chart)._element.nvGraphicFramePr.cNvPr.get("descr")
    assert faults == [] and [v for _, v in got] == ["835", "+123", "-261", "697"] and "835" in said and "697" in said and "834" not in said
    assert D._writer("{:.1f}x")(0.25) == "0.3x" and D._writer("{:.0%}")(0.125) == "13%"


def test_a_gap_that_is_named_by_its_size_is_right(tmp_path):
    """"EUR 5m - EUR 8m = EUR 3m", "Short", is right as people read it. Under "Left" it is not, and a label in a language that is not known is a remark."""
    def strip(last, label, a, b, title="The cash is not enough for what the bank asks"):
        return _page(tmp_path, lambda p, x: p.numbers(x.rows(1, 3)[0], (a, "Cash", ""), "-", (b, "Need", ""), "=", (last, label, "")), panel=False, title=title)[1:3]
    for label in ("Short", "Still to find", "Funding gap", "Es fehlen", "Il manque", "العجز"):
        assert not any("the page says" in x for part in strip("EUR 3m", label, "EUR 5m", "EUR 8m") for x in part), label
    faults, _ = strip("EUR 3m", "Left", "EUR 5m", "EUR 8m")
    assert [f for f in faults if "is -EUR 3m, the page says EUR 3m: write the sign" in plain(f).replace("\u00a0", " ")], faults
    faults, remarks = strip("EUR 3m", "Brakuje", "EUR 5m", "EUR 8m", title="Gotówka nie wystarcza na spłatę banku")
    assert not any("the page says" in f for f in faults) and any("which way" in r for r in remarks)
    for wrong in ("-EUR 3m", "EUR 4m"):
        faults, _ = strip(wrong, "Left", "EUR 8m", "EUR 5m")
        assert any("is EUR 3m" in plain(f).replace("\u00a0", " ") for f in faults), faults


# ------------------------------------------------------------------------------------------------------------- pages
@pytest.mark.parametrize("n", [1, 2, 3, 4])
@pytest.mark.parametrize("cut", [(2, 1), (3, 2), (1, 1)])
def test_figures_in_a_tall_column_stand_under_each_other_and_fill_it(tmp_path, n, cut):
    figures = [("EUR 4m", "saved a year"), ("20 months", "to pay back the fee"), ("from 2028", "no rent at all"), ("38", "people")][:n]
    d = Deck()
    p = d.page("Two sites carry the loss and both can be closed by June", source="Accounts, 2025")
    a, b = p.body.cols(*cut)
    p.reasons(a, *REASONS)
    p.numbers(b, *figures)
    faults, _ = save(d, tmp_path / "a.pptx")
    panels = [s for s in named(opened(tmp_path / "a.pptx").slides[0], "Figure") if s.x > b.x - 0.1]
    assert faults == [] and len({round(s.x, 2) for s in panels}) == 1 and len({round(s.y, 2) for s in panels}) == n


def test_a_chart_over_a_panel_fills_an_upright_sheet(tmp_path):
    d = Deck(paper="A4")
    p = d.page("Rent drives the cost up in all three sites", source="Accounts")
    a, b = p.body.rows(3, 1)
    p.bars(a, YEARS, {"Rent": [3, 4, 6]}, title="Rent, EUR m")
    p.panel(b, "Leeds lost its lease and pays more", "A new lease starts only in 2027")
    assert save(d, tmp_path / "a.pptx")[0] == []


def test_the_words_of_a_company_file_have_the_font_of_its_theme(tmp_path):
    from pathlib import Path
    master = Path(__file__).resolve().parents[2] / "testkit" / "masters" / "hrc_master.pptx"
    slide, _, _, _ = _page(tmp_path, lambda p, a: p.bars(a, YEARS, {"Rent": [3, 4, 6]}, title="Rent, EUR m"), template=str(master))
    usual = slide.part.package.presentation_part._element.find(qn("p:defaultTextStyle"))
    for n in range(1, 10):
        run = usual.find(qn(f"a:lvl{n}pPr") + "/" + qn("a:defRPr"))
        assert [run.find(qn(f"a:{k}")).get("typeface") for k in ("latin", "ea", "cs")] == ["+mn-lt", "+mn-ea", "+mn-cs"]


# ------------------------------------------------------------------------------------------------------------- the look at the finished file
AXES = ["المبيعات، مليون ريال", "مبيعات 2025، مليون ريال، 0 to 10", "سهولة التنفيذ، من 0 إلى 10"]


def test_two_pieces_of_one_text_are_no_collision_and_two_texts_are():
    from engines.forge.render_qa import _one_text
    texts = [AXES[0], "الهامش", "أبريل", "مايو"]
    on = (1.0, 5.0, 2.0, 5.2)
    assert _one_text(("مليون ريال", on), ("المبيعات", (1.9, 5.01, 2.6, 5.2)), texts)
    assert not _one_text(("أبريل", on), ("مايو", (1.9, 5.0, 2.6, 5.2)), texts), "two months on each other"
    assert not _one_text(("مليون ريال", on), ("المبيعات", (1.0, 5.1, 2.0, 5.3)), texts), "half a line lower"
    assert not _one_text(("أبريل", on), ("أبريل", on), ["أبريل", "أبريل"]), "the same name twice"
    assert not _one_text(("Rent", on), ("Rent and pay", on), ["Rent and pay"]), "words from the left come back as one piece"


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice draws the page")
@pytest.mark.parametrize("x", AXES)
def test_an_arabic_axis_name_does_not_overlap_itself(tmp_path, x):
    from deck_look import drawn_right
    _page(tmp_path, lambda p, a: p.scatter(a, {"أ": (9.2, 6), "ب": (7.5, 3), "ج": (5.1, 21), "د": (4.4, 24)}, x=x, y="الهامش، %، من 0 إلى 30"), title="العملاء الكبار يتركون ربحا قليلا في المدن", rtl=True)
    drawn_right(tmp_path, "a.pptx")
