"""What opened workbooks showed: charts without axes in Excel, labels cut off by the figure beside them."""
import re
import zipfile

from openpyxl import load_workbook

from engines.sheets import builder as B


def _budget(tmp_path):
    wb = B.banker_workbook("Budget", "Monthly budget")
    ws = wb["Calc"]
    B.header(ws, 3, ["Line item", "Jan", "Feb"])
    ws["A4"] = "Regular dividends (on average shares: buybacks spread over the year)"
    ws["A5"] = "Capital expenditure in the first forecast year"
    for r in (4, 5):
        ws[f"B{r}"], ws[f"C{r}"] = 10, 12
    B.widths(ws)
    B.chart(ws, "bar", (2, 3, 3, 5), (1, 4, 1, 5), "F3", "Budget", "usd")
    B.add_check(wb, "Months add up to the annual budget", "Calc!B4-10")
    wb.save(tmp_path / "b.xlsx")
    return tmp_path / "b.xlsx"


def test_a_chart_says_its_axes_are_shown(tmp_path):
    with zipfile.ZipFile(_budget(tmp_path)) as z:
        xml = z.read("xl/charts/chart1.xml").decode()
    axes = re.findall(r"<(?:\w+:)?(?:catAx|valAx)>.*?</(?:\w+:)?(?:catAx|valAx)>", xml, re.S)
    assert len(axes) == 2 and all(re.search(r'delete val="(?:0|false)"', a) for a in axes), axes


def test_a_label_is_not_cut_by_the_figure_beside_it(tmp_path):
    wb = load_workbook(_budget(tmp_path))
    assert wb["Checks"].column_dimensions["A"].width >= len("Months add up to the annual budget")
    assert wb["Calc"].column_dimensions["A"].width >= len("Capital expenditure in the first forecast year")
    assert wb["Calc"].column_dimensions["A"].width <= B.LABEL_MAX + 2         # a very long one does not push the figures away
    assert wb["Checks"].column_dimensions["G"].width >= len("none to review")
