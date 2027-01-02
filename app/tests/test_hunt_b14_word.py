"""Rows added to the table of a Word quote: a total under the VAT that stands there, and a group of its own. Round 14 of the hunt."""
import docx
import pytest

from meshpool_harness.agent import office_mcp_server as O

QUOTE = [["Item", "Qty", "EUR"], ["Desk", "1", "200"], ["Lamp", "1", "50"]]
SUB, VAT, DUE, TOTAL = ["Subtotal", "", "250"], ["VAT 20%", "", "50"], ["Total due", "", "300"], ["Total", "", "250"]


def _names(tmp_path, rows, new, one=False):
    """(the first words of each row under the heading, those of them that are bold) after `new` was added"""
    d = docx.Document()
    t = d.add_table(rows=0, cols=len(rows[0]))
    for r in rows:
        for c, v in zip(t.add_row().cells, r):
            c.text = ""
            c.paragraphs[0].add_run(v).bold = "otal" in r[0] or None
    d.save(tmp_path / "Quote.docx")
    O.edit_office_file(path=str(tmp_path / "Quote.docx"), in_place=True, operations=[
        {"op": "add_row", "table": 1, "values": v} for v in ([new] if one else new)])
    cells = [r.cells[0] for r in docx.Document(tmp_path / "Quote.docx").tables[0].rows][1:]
    return [c.text for c in cells], [c.text for c in cells if any(r.bold for r in c.paragraphs[0].runs)]


@pytest.mark.parametrize("rows, new", [
    ([*QUOTE, SUB, VAT], DUE), ([*QUOTE, SUB, VAT], ["Total", "", "300"]), ([*QUOTE, SUB, ["VAT", "", "50"]], ["Grand total", "", "300"]),
    ([*QUOTE, ["Total HT", "", "250"], ["TVA 20%", "", "50"]], ["Total TTC", "", "300"]), ([*QUOTE, SUB, VAT], ["Discount 5%", "", "-12"]),
    ([*QUOTE, TOTAL, ["Paid", "", "-50"]], ["Balance due", "", "200"]),
    ([["البند", "عدد", "جنيه"], ["مكتب", "1", "200"], ["المجموع الفرعي", "", "200"], ["ضريبة 14%", "", "28"]], ["الإجمالي المستحق", "", "228"])])
def test_a_total_added_to_a_quote_goes_under_its_vat(tmp_path, rows, new):
    assert _names(tmp_path, rows, [new])[0] == [r[0] for r in [*rows[1:], new]]


@pytest.mark.parametrize("rows, new, want", [
    ([*QUOTE, SUB, VAT, DUE], ["Discount 5%", "", "-12"], ["Subtotal", "VAT 20%", "Discount 5%", "Total due"]),      # the total stays last
    ([*QUOTE, TOTAL], VAT, ["VAT 20%", "Total"]), ([*QUOTE, SUB, VAT], ["Tent", "2", "80"], ["Tent", "Subtotal", "VAT 20%"])])
def test_other_rows_keep_their_place(tmp_path, rows, new, want):
    assert _names(tmp_path, rows, [new])[0] == ["Desk", "Lamp", *want]
