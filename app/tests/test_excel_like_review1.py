"""One more of a kind (add_like): what the first round of review found. Each book is the smallest that shows the fault."""
from __future__ import annotations

import pytest

from tests import audit_books as AB
from tests.edit_books import edit, formulas, names_cell, refused
from tests.test_excel_roll import saved


def add(like, name, **given):
    return {"op": "add_like", "like": like, "name": name, **({"inputs": [{"sheet": k.partition("_")[0], "cell": k.partition("_")[2], "value": v} for k, v in given.items()]} if given else {})}


# ---------------------------------------------------------------- where it stands
def test_a_value_in_a_summary_is_mentioned_and_its_sheet_stays(tmp_path):
    p = saved(tmp_path, AB.book(M=[["USD m", 2025, 2026], ["US", 100, 110], ["EU", 50, 60], ["Total", "=B2+B3", "=C2+C3"]],
                                S=[["Total", "=M!C4"], ["US share", "=M!C2/M!C4"], ["Main market", "US"], ["Next market", "EU"]]))
    was = {k: v for k, v in formulas(p).items() if k[0] == "S"}
    msg = edit(p, add("US", "Asia"))
    now = {k: v for k, v in formulas(p).items() if k[0] == "S"}
    assert now == {**was, ("S", "B1"): "=M!C5", ("S", "B2"): "=M!C2/M!C5"} and names_cell(msg, "S", "B3")


@pytest.mark.parametrize("like", ["Tea", "Coffee"])
def test_a_list_of_entries_gets_no_line_whichever_is_named(tmp_path, like):
    sales = [["Product", "Month", "Amount"], ["Tea", "Jan", 5], ["Tea", "Feb", 6], ["Coffee", "Jan", 7], ["Milk", "Jan", 2]]
    p = saved(tmp_path, AB.book(Data=sales, R=[["Product", "Sales"], *[[n, f"=SUMIF(Data!$A$2:$A$5,A{i},Data!$C$2:$C$5)"] for i, n in enumerate(("Tea", "Coffee", "Milk"), 2)], ["Total", "=SUM(B2:B4)"]]))
    msg = edit(p, add(like, "Juice"))
    f = formulas(p)
    assert max(int(k[1][1:]) for k in f if k[0] == "Data") == 5 and "=SUM(B2:B5)" in f.values() and "Data is a list" in msg


def test_a_table_with_the_same_months_for_each_gets_the_lines_of_the_new_one(tmp_path):
    rows = [["Product", "Month", "Amount"], *[[n, m, 5] for n in ("Tea", "Coffee") for m in ("Jan", "Feb")]]
    p = saved(tmp_path, AB.book(Data=rows, R=[["Total", "=SUM(Data!C2:C5)"]]))
    edit(p, add("Coffee", "Juice"))
    f = formulas(p)
    assert [f["Data", f"{c}{r}"] for r in (6, 7) for c in "AB"] == ["Juice", "Jan", "Juice", "Feb"] and f["R", "B1"] == "=SUM(Data!C2:C7)"


def test_a_result_of_all_cases_that_stands_under_the_first_takes_the_new_one_in(tmp_path):
    p = saved(tmp_path, AB.book(S=[["Case", "Base", "Upside", "Downside"], ["Growth", .1, .15, .02], ["Sum", "=B2+C2+D2"], ["Worst", "=MIN(B2:D2)"]]))
    edit(p, add("Base", "Severe", S_B2=-.1))
    f = formulas(p)
    assert ("S", "E3") not in f and ("S", "E4") not in f and f["S", "B3"] == "=B2+C2+D2+E2" and f["S", "B4"] == "=MIN(B2:E2)"


# ---------------------------------------------------------------- what takes it in
@pytest.mark.parametrize("like", ["Retail", "Wholesale"])
def test_one_plus_its_own_growth_holds_no_figure_of_another(tmp_path, like):
    p = saved(tmp_path, AB.book(In=[["Growth", "Rate"], ["Retail", .1], ["Wholesale", .05]],
                                M=[["", 2025, 2026], ["Retail", 100, "=B2*(1+In!$B$2)"], ["Wholesale", 50, "=B3*(1+In!$B$3)"], ["Total", "=B2+B3", "=C2+C3"]]))
    edit(p, add(like, "Online"))
    assert sorted(formulas(p)["M", "C5"][1:].split("+")) == ["C2", "C3", "C4"]


def test_a_second_case_beside_the_only_one_leaves_the_model_on_it(tmp_path):
    p = saved(tmp_path, AB.book(A=[["", "Base case"], ["Growth", .1], ["Margin", .3], ["Overheads", 5]],
                                M=[["", 2025, 2026], ["Sales", 100, "=B2*(1+A!$B$2)"], ["Profit", "=B2*A!$B$3-A!$B$4", "=C2*A!$B$3-A!$B$4"]]))
    was = {k: v for k, v in formulas(p).items() if k[0] == "M"}
    msg = edit(p, add("Base case", "Low case", A_B2=.05))
    f = formulas(p)
    assert {k: v for k, v in f.items() if k[0] == "M"} == was and f["A", "C2"] == .05 and "nothing reads Low case yet" in msg


def test_a_second_risk_premium_is_not_added_to_the_discount_rate(tmp_path):
    p = saved(tmp_path, AB.book(In=[["Item", "Value"], ["Risk-free rate", .04], ["Risk Egypt", .05], ["Beta", 1.1], ["Premium", .055]],
                                V=[["", 2026], ["Discount rate", "=In!$B$2+In!$B$3+In!$B$4*In!$B$5"], ["Value", "=10/(1+B2)"]]))
    msg = edit(p, add("Risk Egypt", "Risk Kenya", In_B3=.07))
    assert formulas(p)["V", "B2"] == "=In!$B$2+In!$B$3+In!$B$5*In!$B$6" and names_cell(msg.partition("is not part of")[2], "V", "B2")


def test_a_second_loan_joins_the_net_debt_the_first_stands_in(tmp_path):
    p = saved(tmp_path, AB.book(M=[["", 2025, 2026], ["Loan", 100, 90], ["Cash", 20, 30], ["Net debt", "=B2-B3", "=C2-C3"]]))
    msg = edit(p, add("Loan", "Second loan", M_B2=40, M_C2=40))
    f = formulas(p)
    assert f["M", "B5"] in ("=B2+B3-B4", "=B2-B4") and (f["M", "B5"] != "=B2-B4" or names_cell(msg.partition("is not part of")[2], "M", "B5"))


def test_costs_set_against_sales_say_when_the_new_cost_is_left_out(tmp_path):
    p = saved(tmp_path, AB.book(M=[["", 2025, 2026], ["Sales", 100, 110], ["Costs", 40, 44], ["Net", "=B2-B3", "=C2-C3"]]))
    msg = edit(p, add("Costs", "Rent", M_B3=5, M_C3=5))
    assert formulas(p)["M", "B5"] == "=B2-B3-B4" or "Rent is not part of M!B5:C5 (Net)" in msg


@pytest.mark.parametrize("formula, want", [("=(B2+B3)/2", "=(B2+B3+B4)/2"), ("=SUM(B2,B3)/2", "=SUM(B2,B3,B4)/2"), ("=(B2+B3)/1000", "=(B2+B3+B4)/1000")])
def test_a_typed_number_of_lines_stays_and_is_named(tmp_path, formula, want):
    p = saved(tmp_path, AB.book(M=[["", 2025], ["Shops", 60], ["Online", 40], [None], ["Average", formula]]))
    msg = edit(p, add("Online", "Wholesale", M_B3=20))
    assert formulas(p)["M", "B6"] == want
    assert ("M!B6" in msg and "by a typed 2: make it 3" in msg) == ("/2" in formula), msg


def test_a_total_divided_by_the_typed_number_of_lines_is_named(tmp_path):
    p = saved(tmp_path, AB.book(M=[["", 2025], ["Shops", 60], ["Online", 40], ["Total", "=SUM(B2:B3)"], ["Per channel", "=B4/2"], ["In millions", "=B4/1000"]]))
    msg = edit(p, add("Online", "Wholesale", M_B3=20))
    part = next(x for x in msg.partition("\n")[0].split(";") if "by a typed 2" in x)
    assert names_cell(part, "M", "B6") and not names_cell(part, "M", "B7")


# ---------------------------------------------------------------- loans
def loans(rate_beside=False, sweep=False):
    rows = [["EGP k", 2025, 2026], [None]]
    for name, more, rate in (("Bank loan", [], .08), ("Vendor loan", ["Fee"], .05)):
        r = len(rows) + 1
        rows += [[name, *([None, None, None, "Rate", rate] if rate_beside else [])], ["Opening", None, f"=B{r + 3 + len(more)}"], ["Repayment", None, -50], *[[m, None, -5] for m in more],
                 ["Closing", 400, f"=SUM(C{r + 1}:C{r + 2 + len(more)})"], ["Interest", None, f"=C{r + 1}*" + (f"$F${r}" if rate_beside else str(rate))], [None]]
    a, b = 6, 13
    rows += [["Total debt", *[f"={c}{a}+{c}{b}" for c in "BC"]], ["Total interest", None, f"=C{a + 1}+C{b + 1}"], *([["Fees paid", None, "=C12"]] if sweep else [])]
    return AB.book(Debt=rows)


def test_totals_take_a_loan_whose_block_is_longer_than_the_other(tmp_path):
    p = saved(tmp_path, loans())
    msg = edit(p, add("Vendor loan", "Owner loan", Debt_B13=600))
    f = formulas(p)
    assert f["Debt", "A23"] == "Total debt" and f["Debt", "C23"] == "=C6+C13+C20" and f["Debt", "C24"] == "=C7+C14+C21"
    assert names_cell(msg.partition("typed number of Vendor loan's own")[2], "Debt", "C21") or "=C16*0.05" not in f.values()


def test_a_rate_at_the_end_of_the_heading_line_comes_along(tmp_path):
    p = saved(tmp_path, loans(rate_beside=True))
    edit(p, add("Vendor loan", "Owner loan", Debt_B13=600, Debt_F9=.12))
    f = formulas(p)
    assert f["Debt", "E16"] == "Rate" and f["Debt", "F16"] == .12 and f["Debt", "C21"] == "=C17*$F$16"


def test_a_line_only_one_loan_has_and_the_model_goes_on_with_is_refused(tmp_path):
    book = loans(sweep=True)
    book["Debt"]["C12"] = "=-MIN(5,C10+C11)"
    p = saved(tmp_path, book)
    assert "only Vendor loan has a line 'fee'" in refused(p, add("Vendor loan", "Owner loan"))
    edit(p, add("Bank loan", "Owner loan"))


# ---------------------------------------------------------------- what is given
def test_a_list_as_an_input_is_answered_in_words(tmp_path):
    p = saved(tmp_path, AB.book(M=[["", 2025], ["Shops", 60], ["Online", 40], ["Total", "=SUM(B2:B3)"]]))
    assert "B3 in `inputs` needs one value" in refused(p, {"op": "add_like", "like": "Online", "name": "Trade", "inputs": [{"cell": "B3", "value": [1, 2]}]})


def test_a_nought_written_as_a_formula_is_copied(tmp_path):
    p = saved(tmp_path, AB.book(M=[["", 2025, 2026], ["Shops", "=0", 60], ["Online", "=0", 40], ["Total", "=SUM(B2:B3)", "=SUM(C2:C3)"]]))
    msg = edit(p, add("Online", "Trade"))
    assert formulas(p)["M", "B4"] == "=0" and not names_cell(msg.partition("\n")[0].partition("wait for figures")[2], "M", "B4")
