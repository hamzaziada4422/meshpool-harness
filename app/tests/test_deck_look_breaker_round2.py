"""What the repairs after the first review changed too much, each seen on a saved or drawn page: a total that the writer gives, ranges below
one, a limit across lying bars with a long name, headings over version numbers, what grey says in a plan, a sign from right to left,
and counts from 1900 to 2100 that are no years."""
import subprocess

import pytest
from deck_look import D, cells, items, opened, save, shapes, tables

Deck = D.Deck
YEARS = ["2022", "2023", "2024", "2025"]
WHY = ["The lease was renewed at twice the price", "Two customers left because delivery took longer"]


def _page(tmp_path, draw, title="Leeds costs more than it earns", cut=(3, 2), **kw):
    d = Deck(**kw)
    p = d.page(title, source="June accounts")
    a, b = p.body.cols(*cut)
    draw(p, a)
    p.panel(b, *WHY)
    faults, remarks = save(d, tmp_path / "h.pptx")
    return opened(tmp_path / "h.pptx"), faults, remarks


# ------------------------------------------------------------------------------------------------------------- a total that is given
@pytest.mark.parametrize("pay, total, kw", [([1, -2, 3, 4], [5, 1, 5, 5], {}), ([1, 2, 3, 4], [5, 5, 5, 5], {}), ([1, 2, 4, 6], [5, 5, 6, 7], {"across": True}), ([1, 2, 4, 6], [5, 5, 6, 7], {})],
                         ids=["with a loss", "never moves", "lying", "standing"])
def test_a_total_that_the_writer_gives_is_not_lost(tmp_path, pay, total, kw):
    prs, faults, remarks = _page(tmp_path, lambda p, a: p.bars(a, YEARS, {"Rent": [4, 3, 2, 1], "Pay": pay, "Total": total}, title="Cost, EUR m", stacked=True, **kw))
    assert [f for n, f in items(prs) if n.startswith("Total")] or [x for x in faults + remarks if "Total" in x], "the total is not on the page and nothing says so"


def test_a_total_that_is_given_is_not_worked_out_again(tmp_path):
    """Parts of 900 under a total of 909: the page may show 909 or say that they differ. 900 stands in no file."""
    prs, faults, remarks = _page(tmp_path, lambda p, a: p.bars(a, YEARS[1:], {"Rent": [400, 420, 440], "Pay": [500, 530, 560], "Total": [909, 959, 1010]}, title="Cost, EUR m", stacked=True))
    shown = [f for n, f in items(prs) if n.startswith("Total")]
    assert "900" not in shown or [x for x in faults + remarks if "909" in x], shown


@pytest.mark.parametrize("mark", ["Total", ("2025", "Total")], ids=["series", "one column"])
def test_the_total_that_is_given_can_be_marked(tmp_path, mark):
    _, faults, _ = _page(tmp_path, lambda p, a: p.bars(a, YEARS, {"Rent": [4, 3, 2, 1], "Pay": [1, 2, 4, 6], "Total": [5, 5, 6, 7]}, title="Cost, EUR m", stacked=True, mark=[mark]))
    assert not [f for f in faults if "no such name" in f], faults


# ------------------------------------------------------------------------------------------------------------- ranges
@pytest.mark.parametrize("pairs, shown", [([(.31, .42), (.28, .55), (.35, .47)], {"0.31", "0.42", "0.28", "0.55", "0.35", "0.47"}), ([(162.5, 163.2), (150, 190), (170, 180)], {"162.5", "163.2"})],
                         ids=["below one", "close together"])
def test_the_ends_of_a_range_keep_their_places(tmp_path, pairs, shown):
    prs, _, _ = _page(tmp_path, lambda p, a: p.bars(a, ["Peers", "Past deals", "Cash flows"], {"Value": pairs}, title="Value, EUR bn"))
    assert shown <= {f for _, f in items(prs)}, items(prs)


# ------------------------------------------------------------------------------------------------------------- a limit across lying bars
@pytest.mark.parametrize("name", ["Ghent", "Distribution centre at Ghent north with the second hall and yard, which the city wants to buy back"], ids=["short", "long"])
def test_the_line_of_a_limit_stands_at_its_value_as_drawn(tmp_path, name):
    """The page as LibreOffice draws it: a target of 4.0 stands at four tenths of the bar that ends at 10."""
    fitz = pytest.importorskip("fitz")
    _page(tmp_path, lambda p, a: p.bars(a, ["Leeds", "Hull", "York", name], {"Saving": [4.1, -1.2, 2.6, 10], "Target": [4.0] * 4}, title="Saving, EUR m", across=True), cut=(2, 3))
    subprocess.run(["soffice", f"-env:UserInstallation=file://{tmp_path}/office", "--headless", "--convert-to", "pdf", "--outdir", str(tmp_path), str(tmp_path / "h.pptx")],
                   check=True, capture_output=True, timeout=180)
    drawn = fitz.open(tmp_path / "h.pdf")[0].get_drawings()
    bar = max((x["rect"] for x in drawn if x.get("fill") and 8 < x["rect"].height < 80 and x["rect"].x1 < 370), key=lambda r: r.width)
    line = next(x["rect"].x0 for x in drawn if (x.get("dashes") or "[] 0") != "[] 0" and x["rect"].width < 2 and x["rect"].height > 10)
    assert (line - bar.x0) / bar.width * 10 == pytest.approx(4.0, abs=0.3)


# ------------------------------------------------------------------------------------------------------------- headings of steps
@pytest.mark.parametrize("first, dated", [(("Version 1.2", "Version 1.3", "Version 2.0"), False), (("1.1", "1.2", "2.1"), False), (("Day 1", "Day 30", "Day 90"), True), (("12 May", "20 May", "June"), True)],
                         ids=["versions", "numbers", "days", "dates"])
def test_date_stands_over_dates_alone(tmp_path, first, dated):
    d = Deck()
    p = d.page("Three steps bring the export to all customers", source="Release plan")
    p.steps(p.body, *zip(first, ("Fix the login page", "Add the export", "Move to the new server"), ("CFO", "COO", "CEO")))
    save(d, tmp_path / "h.pptx")
    assert (cells(tables(opened(tmp_path / "h.pptx").slides[0])[0])[0][0] == "Date") is dated


# ------------------------------------------------------------------------------------------------------------- grey in a plan
@pytest.mark.parametrize("gate", ["Contract signed", "Go live"])
def test_a_plan_does_not_say_that_work_is_undecided_when_its_gate_is_no_decision(tmp_path, gate):
    """The page says that both savings are signed, and the kit writes "grey: not decided yet" over the bars."""
    d = Deck()
    p = d.page("Both savings are signed and under way", source="Project plan")
    p.plan(p.body, {"Rent": [("Close the office", "Jan", "Feb", "HR"), ("Move out of Leeds", "Mar", "Jun", "COO")], "Staff": [("Retrain 40 people", "Apr", "Sep", "HR")]}, gates=[("Jan", gate)])
    save(d, tmp_path / "h.pptx")
    assert not [s.text for s in shapes(opened(tmp_path / "h.pptx").slides[0]) if "not decided" in s.text]


# ------------------------------------------------------------------------------------------------------------- right to left
@pytest.mark.parametrize("title, start", [("-35% في وقت التسليم بعد نقل المخزن", "-35% في وقت"), ("الربح هبط -35% في الجيزة وحدها", "الربح هبط -35%"), ("الربح هبط 35% في الجيزة وحدها", "الربح هبط 35%")],
                         ids=["sign first", "sign inside", "no sign"])
def test_a_reason_finds_a_title_with_a_sign(tmp_path, title, start):
    d = Deck(rtl=True)
    p = d.page("سببان يكفيان لإغلاق مصنع الجيزة", source="حسابات يونيو")
    p.reasons(p.body, ("التسليم أسرع", "تم نقل المخزن إلى قاعة أقرب", start), ("الإيجار ارتفع", "العقد الجديد أغلى من القديم", "الإيجار تضاعف"))
    for t in (title, "الإيجار تضاعف عند تجديد العقد"):
        q = d.page(t, source="حسابات يونيو")
        q.bars(q.body, YEARS, {"القيمة": [4, 3, 2.5, 1.5]}, title="القيمة، مليون يورو")
    faults, _ = save(d, tmp_path / "h.pptx")
    assert not [f for f in faults if "points to" in f], faults


@pytest.mark.parametrize("figure", ["USD -5.2m", "USD 5.2m"], ids=["loss", "gain"])
def test_dollars_do_not_pass_for_euros_from_right_to_left(tmp_path, figure):
    d = Deck(rtl=True)
    p = d.page("الربح هبط بعد تجديد عقد الإيجار", source="حسابات يونيو")
    p.numbers(p.body, (figure, "الربح", ""))
    save(d, tmp_path / "h.pptx")
    prs = opened(tmp_path / "h.pptx")
    assert ("الربح", figure) in items(prs), items(prs)
    assert not D._trace(prs, [D._Source("chat", text=f"الربح: {figure.replace('USD', 'EUR')}", kind="chat")]).traced


# ------------------------------------------------------------------------------------------------------------- counts that look like years
def test_a_count_between_1900_and_2100_on_an_axis_is_a_figure(tmp_path):
    staff = {"Leeds": (1950, 3.2), "Hull": (2010, 2.1), "York": (2050, 9), "Ghent": (1990, 4)}
    prs, _, _ = _page(tmp_path, lambda p, a: p.scatter(a, staff, x="Employees", y="Sales, EUR m"))
    assert {f.replace(",", "") for n, f in items(prs) if "Employees" in n} == {"1950", "2010", "2050", "1990"}, items(prs)
