"""Reader remarks when the same amounts are assigned to different options."""
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP / "defaults" / "skills" / "slides"))
from deck import Deck  # noqa: E402

NAMES = ("Folded frame", "Raised tray", "Flat shell", "Woven cradle")
VALUES = ("83", "147", "256", "394")
SWAPPED = ("147", "83", "256", "394")


def _table(page, values=VALUES, names=NAMES, head="Profit", title=""):
    page.table(page.body, [("Option", head), *zip(names, values)], title=title)


def _remarks(deck):
    return [(n, w) for n, w in deck._reader_advice() if "may be swapped" in w]


def test_compare_and_table_match_by_worth_column_by_column(tmp_path, capsys):
    d = Deck()
    p = d.page("Profit by option", source="Trial ledger")
    p.table(p.body, [("Option", "Cost", "Profit"),
                     (NAMES[0], "EUR 870 k", "EUR 1.2m"),
                     (NAMES[1], "EUR 610 k", "EUR 0.85m"),
                     (NAMES[2], "EUR 390 k", "EUR 0.47m")])
    q = d.page("Profit by option", source="Trial ledger")
    q.compare(q.body, NAMES[:3], [("Profit", "850 k", "1,200 k", "470 k")])
    path = tmp_path / "choices.pptx"
    faults = d.save(path)
    assert path.exists() and not any("may be swapped" in w for _, w in faults)
    assert capsys.readouterr().out.count("may be swapped") == 1
    (n, said), = _remarks(d)
    assert n == q.n and 'Folded frame' in said and '850 k' in said and 'EUR 1.2m' in said and 'slide 1' in said


def test_bars_and_headline_numbers_can_show_the_same_swap():
    d = Deck()
    p = d.page("Profit by option", source="Trial ledger")
    p.bars(p.body, NAMES, {"Profit": [83, 147, 256, 394]})
    q = d.page("Profit by option", source="Trial ledger")
    q.numbers(q.body, *zip(SWAPPED, NAMES))
    (n, said), = _remarks(d)
    assert n == q.n and "Folded frame" in said and "147" in said and "83" in said and "slide 1" in said


def test_a_heading_can_supply_the_scale_for_a_column():
    d = Deck()
    p = d.page("Profit by option", source="Trial ledger")
    _table(p, ("1.2", "0.85", "0.47"), head="Profit, EUR m")
    q = d.page("Profit by option", source="Trial ledger")
    q.bars(q.body, NAMES[:3], {"Profit": [850, 1200, 470]}, title="Profit, EUR k")
    assert [n for n, _ in _remarks(d)] == [q.n]


def test_decimal_commas_and_accounting_negatives_match_by_worth():
    d = Deck()
    _table(d.page("Profit by option"), ("(3,4 k)", "(5,7 k)", "(8,9 k)"), NAMES[:3])
    q = d.page("Profit by option")
    _table(q, ("-5700", "-3400", "-8900"), NAMES[:3])
    assert [n for n, _ in _remarks(d)] == [q.n]


def test_a_column_scale_is_applied_before_comparing_precision():
    d = Deck()
    _table(d.page("Profit by option"), ("0.0000834", "0.000147", "0.000256"), NAMES[:3], head="Profit, EUR m")
    _table(d.page("Profit by option"), ("147", "83", "256"), NAMES[:3], head="Profit, EUR")
    assert _remarks(d) == []


@pytest.mark.parametrize("values, names", [
    (VALUES, NAMES),
    (VALUES[::-1], NAMES[::-1]),
    (("147", "83", "257", "394"), NAMES),
    (SWAPPED, (*NAMES[:-1], "Split mould")),
    (SWAPPED[:2], NAMES[:2]),
], ids=["same", "reordered", "different amount", "different name", "two options"])
def test_only_a_reassignment_of_the_whole_set_is_remarked(values, names):
    d = Deck()
    _table(d.page("Profit by option"), VALUES[:len(values)])
    _table(d.page("Profit by option"), values, names)
    assert _remarks(d) == []


@pytest.mark.parametrize("values, head", [
    (("83", "83.0", "256", "394"), "Profit"),
    (("1", "2", "3", "4"), ""),
    (("28", "29", "30", "31"), ""),
    (("1,201", "1,202", "1,203", "1,204"), ""),
    (("2", "7", "11", "16"), "Rank"),
    (("2021", "2024", "2025", "2027"), ""),
    (("83", "147", "256", None), "Profit"),
    (("83", "147", "256", "394 or 398"), "Profit"),
], ids=["equal amounts", "running numbers", "running numbers from 28", "grouped running numbers", "ranks", "years", "blank", "two amounts"])
def test_ambiguous_amounts_are_left_alone(values, head):
    d = Deck()
    _table(d.page("Options"), values, head=head)
    _table(d.page("Options"), (values[2], values[0], values[1], values[3]), head=head)
    assert _remarks(d) == []


@pytest.mark.parametrize("heads, titles, page_titles", [
    (("Cost", "Profit"), ("", ""), ("Options", "Options")),
    (("2025", "2026"), ("", ""), ("Profit by option", "Profit by option")),
    (("Profit", "Profit"), ("March", "April"), ("Options", "Options")),
    (("Amount", "Amount"), ("", ""), ("Costs by option", "Profit by option")),
    (("Profit", "Profit"), ("", ""), ("Profit in March", "Profit in April")),
    (("Profit 2025", "Profit 2026"), ("", ""), ("Options", "Options")),
    (("Profit 2025", "Profit 2025 and 2026"), ("", ""), ("Options", "Options")),
    (("Annual Cost", "Annual Profit"), ("", ""), ("Options", "Options")),
    (("Profit EUR", "Profit USD"), ("", ""), ("Options", "Options")),
    (("Profit A$", "Profit CAD"), ("", ""), ("Options", "Options")),
    (("Profit EUR k", "Profit EUR m"), ("", ""), ("Options", "Options")),
], ids=["measure", "year heads", "month titles", "slide measures", "slide months", "year and measure", "overlapping years",
        "shared qualifier", "currency", "prefixed currency", "scale"])
def test_different_measures_or_periods_stay_silent(heads, titles, page_titles):
    d = Deck()
    for values, head, title, page_title in zip((VALUES, SWAPPED), heads, titles, page_titles):
        _table(d.page(page_title), values, head=head, title=title)
    assert _remarks(d) == []


def test_different_currencies_stay_silent_with_negative_amounts():
    d = Deck()
    _table(d.page("Profit by option"), [f"EUR ({v})" for v in VALUES])
    _table(d.page("Profit by option"), [f"USD ({v})" for v in SWAPPED])
    assert _remarks(d) == []


def test_a_slide_title_can_say_that_the_figures_are_ranks():
    d = Deck()
    _table(d.page("Rank of each option"), ("2", "7", "11", "16"), head="")
    _table(d.page("Rank of each option"), ("7", "2", "11", "16"), head="")
    assert _remarks(d) == []


@pytest.mark.parametrize("hidden", [0, 1])
def test_a_hidden_slide_cannot_supply_either_side_of_a_swap(hidden):
    d = Deck()
    for i, values in enumerate((VALUES, SWAPPED)):
        p = d.page("Profit by option")
        _table(p, values)
        if i == hidden:
            p.slide._element.set("show", "0")
    assert _remarks(d) == []


def test_only_one_remark_on_the_later_slide():
    d = Deck()
    for _ in range(2):
        _table(d.page("Profit by option"), VALUES)
    q = d.page("Profit by option")
    _table(q, SWAPPED)
    assert [n for n, _ in _remarks(d)] == [q.n]
