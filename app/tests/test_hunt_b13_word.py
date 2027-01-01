"""Rows that close the table of a Word quote, added by steps, in the order of the steps. Round 13 of the hunt."""
import docx
import pytest

from meshpool_harness.agent import office_mcp_server as O

QUOTE = [["Item", "Qty", "Total"], ["Tray", "2", "3,000"], ["Box", "1", "4,400"]]
SUB, VAT, DUE = ["Subtotal", "", "7,400"], ["VAT", "", "1,036"], ["Total due", "", "8,436"]
TOTAL, GRAND, VASE = ["Total", "", "7,400"], ["Grand total", "", "8,436"], ["Vase", "1", "5"]
ARABIC = [["الصنف", "الكمية", "الإجمالي"], ["صينية", "10", "6200"]], [["المجموع الفرعي", "", "6200"], ["ضريبة 14%", "", "868"], ["الإجمالي المستحق", "", "7068"]]


def _names(tmp_path, rows, new, one: bool):
    """The first words of each row under the heading, after `new` was added in one step or a step each."""
    d = docx.Document()
    t = d.add_table(rows=0, cols=len(rows[0]))
    for r in rows:
        for c, v in zip(t.add_row().cells, r):
            c.text = v
    d.save(tmp_path / "Quote.docx")
    said, _ = O.edit_office_file(path=str(tmp_path / "Quote.docx"), in_place=True, operations=[
        {"op": "add_row", "table": 1, "values": v} for v in ([new] if one else new)])
    return [next((c.text for c in r.cells if c.text), "") for r in docx.Document(tmp_path / "Quote.docx").tables[0].rows][1:], said


def _two(rows):
    return [[r[0], r[2]] for r in rows]


@pytest.mark.parametrize("one", [False, True])
@pytest.mark.parametrize("rows, new", [
    (QUOTE, [SUB, VAT, DUE]), ([*QUOTE, SUB], [VAT, DUE]), ([*QUOTE, TOTAL], [VAT, GRAND]), (QUOTE, [TOTAL, VAT, GRAND]), ARABIC,
    (QUOTE, [["Subtotal", "-", "7,400"], ["VAT", "-", "1,036"], ["Total due", "-", "8,436"]]),
    ([*QUOTE, TOTAL], [VAT, ["Net payable", "", "8,436"]]), ([*QUOTE, TOTAL], [["Paid", "", "-400"], ["Balance due", "", "7,000"]]),        # the sum says it
    ([*QUOTE, SUB], [["Breakfast", "", "50"], DUE]), (_two(QUOTE), _two([SUB, VAT, DUE])), (_two([*QUOTE, SUB]), _two([["Service charge 12%", "", "9"], DUE])),
    (QUOTE, [VASE, SUB, VAT, DUE])])
def test_closing_rows_stand_in_the_order_they_were_given(tmp_path, rows, new, one):
    names, said = _names(tmp_path, rows, new, one)
    assert names == [r[0] for r in [*rows[1:], *new]] and "delete it and add it with `row`" not in said


@pytest.mark.parametrize("one", [False, True])
@pytest.mark.parametrize("rows, new, want", [
    (QUOTE, [SUB, VASE], ["Tray", "Box", "Vase", "Subtotal"]),                                     # an item goes above a subtotal
    (QUOTE, [SUB, VASE, VAT, DUE], ["Tray", "Box", "Vase", "Subtotal", "VAT", "Total due"]),
    ([*QUOTE, SUB, DUE], [["Discount 5%", "", "-370"], VAT], ["Tray", "Box", "Subtotal", "Discount 5%", "VAT", "Total due"]),
    ([*QUOTE, TOTAL], [VAT], ["Tray", "Box", "VAT", "Total"]),                                     # no new total follows
    ([*QUOTE, DUE], [SUB, VAT], ["Tray", "Box", "Subtotal", "VAT", "Total due"]),
    (_two([*QUOTE, SUB]), [["Shirt, 100% cotton", "5"]], ["Tray", "Box", "Shirt, 100% cotton", "Subtotal"]),
    ([*QUOTE, TOTAL, ["Prices hold for 30 days", "", ""]], [VAT, GRAND], ["Tray", "Box", "Total", "VAT", "Grand total", "Prices hold for 30 days"])])
def test_what_has_another_place_goes_there(tmp_path, rows, new, want, one):
    assert _names(tmp_path, rows, new, one)[0] == want


def test_a_row_to_come_that_is_no_row_of_this_table_does_not_count(tmp_path):
    d = docx.Document()
    for _ in range(2):
        t = d.add_table(rows=0, cols=3)
        for r in [*QUOTE, TOTAL]:
            for c, v in zip(t.add_row().cells, r):
                c.text = v
    d.save(tmp_path / "Quote.docx")
    O.edit_office_file(path=str(tmp_path / "Quote.docx"), in_place=True, operations=[{"op": "add_row", "table": 1, "values": VAT}, *(
        {"op": "add_row", **more} for more in ({"table": 2, "values": GRAND}, {"table": 9, "values": GRAND}, {"table": 1, "values": [*GRAND, "x"]}, {"table": 1}))])
    assert [r.cells[0].text for r in docx.Document(tmp_path / "Quote.docx").tables[0].rows][1:] == ["Tray", "Box", "VAT", "Total"]


@pytest.mark.parametrize("one", [False, True])
@pytest.mark.parametrize("rows, new", [
    *((_two(QUOTE), [[x, "5"], ["Chair", "100"], ["Total", "7,505"]]) for x in ("Tax", "Delivery", "Discount", "Shipping", "Deposit")),
    (QUOTE, [["Setup", "", "5"], ["Chair", "1", "100"], ["Total", "", "7,505"]]), (QUOTE, [["Delivery", "-", "5"], ["Chair", "1", "100"], ["Total", "-", "7,505"]])])
def test_a_total_goes_under_the_items_added_before_it(tmp_path, rows, new, one):
    assert _names(tmp_path, rows, new, one)[0] == [r[0] for r in [*rows[1:], *new]]


@pytest.mark.parametrize("one", [False, True])
@pytest.mark.parametrize("figures", [("500", "1,500"), ("1,000", "2,000")])
def test_items_without_a_quantity_whose_figures_happen_to_add_up(tmp_path, figures, one):
    rows = [QUOTE[0], ["Hall", "1", "400"], ["Band", "1", "600"], ["Total", "", "1,000"]]
    got = _names(tmp_path, rows, [["Photos", "", figures[0]], ["Flowers", "", figures[1]]], one)[0]
    assert got == ["Hall", "Band", "Photos", "Flowers", "Total"]


def test_a_row_with_its_number_between_rows_that_close_the_table(tmp_path):
    d = docx.Document()
    t = d.add_table(rows=0, cols=3)
    for r in QUOTE:
        for c, v in zip(t.add_row().cells, r):
            c.text = v
    d.save(tmp_path / "Quote.docx")
    O.edit_office_file(path=str(tmp_path / "Quote.docx"), in_place=True, operations=[
        {"op": "add_row", "table": 1, "values": SUB}, {"op": "add_row", "table": 1, "row": 5, "values": VAT}, {"op": "add_row", "table": 1, "values": DUE}])
    assert [r.cells[0].text for r in docx.Document(tmp_path / "Quote.docx").tables[0].rows][1:] == ["Tray", "Box", "Subtotal", "VAT", "Total due"]
