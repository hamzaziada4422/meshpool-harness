"""Terminal growth by rule (owner, 15 Dec 2026): deterministic, never chosen by the model per run."""
from openpyxl import Workbook
from openpyxl.workbook.defined_name import DefinedName

from engines.valuation import dcf_md, dcf_substance, terminal_rule as TR


def test_developed_market_currency_is_two_and_a_half_percent_every_run():
    for cur, ctry in (("USD", "US"), ("EUR", "DE"), ("GBP", "GB"), ("USD", "EG")):   # an Egyptian company in dollars too
        runs = {TR.rule(cur, ctry, 0.09)["value"] for _ in range(3)}
        assert runs == {0.025}
        assert TR.DM_LOW <= 0.025 <= TR.DM_HIGH
    assert "2.5%" in TR.rule("USD", "US")["reason"]


def test_emerging_market_local_currency_is_capped_at_five_gdp_and_one_point_below_the_discount_rate():
    r = TR.rule("EGP", "EG", 0.22)
    assert r["market"] == "emerging" and r["value"] == 0.05 and r["value"] <= r["nominal_gdp"]
    assert TR.rule("EGP", "EG", 0.055)["value"] == 0.045                  # one point below the discount rate
    assert TR.rule("", "Egypt")["currency"] == "EGP"                     # no currency: the country's own
    for cur in ("EGP", "SAR", "INR", "TRY"):
        v = TR.rule(cur, "", 0.30)["value"]
        assert 0 < v <= 0.05
    assert "not chosen per run" in r["reason"] and "5.0%" in r["reason"]


def _book(tmp_path, g, cur="EGP", wacc=0.22):
    wb = Workbook()
    ws = wb.active
    ws.title = "Inputs"
    rows = [("WACC", wacc), ("Terminal growth", g), ("Currency", cur)]
    for i, (k, v) in enumerate(rows, 1):
        ws.cell(i, 1, k)
        ws.cell(i, 2, v)
    for n, c in (("dcf_wacc", "$B$1"), ("dcf_g", "$B$2"), ("dcf_currency", "$B$3")):
        wb.defined_names[n] = DefinedName(n, attr_text=f"Inputs!{c}")
    p = tmp_path / "m.xlsx"
    wb.save(p)
    return dcf_md._Book(str(p), values=__import__("openpyxl").load_workbook(p, data_only=True))


def test_the_rubric_fails_a_rate_the_rule_does_not_give(tmp_path):
    it = dcf_substance._terminal_rule(_book(tmp_path, 0.08))
    assert it["id"] == "M42" and it["status"] == "fail" and it["severity"] == "blocking"
    assert "5.0%" in it["detail"]
    assert dcf_substance._terminal_rule(_book(tmp_path, 0.05))["status"] == "pass"
    assert dcf_substance._terminal_rule(_book(tmp_path, 0.025, "USD", 0.09))["status"] == "pass"
    assert dcf_substance._terminal_rule(_book(tmp_path, 0.03, "USD", 0.09))["status"] == "fail"


def test_the_dcf_instructions_carry_the_rule():
    from meshpool_harness import dcf_agent
    n = dcf_agent.note("DCF of Oriental Weavers")
    assert "never your choice" in n and "dcf_currency" in n and "2.5%" in n


def _hand_book(tmp_path, g, unit="EGP m", cover_reason=None):
    """A DCF built by hand, as in the 0.0.36 gate runs: no names, a labelled growth row, the currency only in units."""
    import openpyxl
    wb = Workbook()
    ws = wb.active
    ws.title = "Inputs"
    for i, (k, v) in enumerate([("Revenue", 100), ("Unit", unit), ("Terminal growth rate (g)", g)], 1):
        ws.cell(i, 1, k)
        ws.cell(i, 2, v)
    if cover_reason is not None:
        cv = wb.create_sheet("Summary")
        cv.cell(1, 1, "Terminal growth (g)")
        cv.cell(1, 2, g)
        cv.cell(1, 3, cover_reason)
    p = tmp_path / "hand.xlsx"
    wb.save(p)
    return dcf_md._Book(str(p), values=openpyxl.load_workbook(p, data_only=True))


def test_a_hand_built_dcf_is_checked_by_its_labelled_growth_row_and_unit_currency(tmp_path):
    assert dcf_substance._terminal_rule(_hand_book(tmp_path, 0.025, "USD bn"))["status"] == "pass"
    assert dcf_substance._terminal_rule(_hand_book(tmp_path, 0.04, "USD bn"))["status"] == "fail"
    assert dcf_substance._terminal_rule(_hand_book(tmp_path, 0.05, "EGP m"))["status"] == "pass"


def test_two_currencies_in_the_labels_give_no_answer(tmp_path):
    assert dcf_substance._terminal_rule(_hand_book(tmp_path, 0.05, "EGP m, USD at 50.2"))["status"] == "review"


def test_the_cover_reason_may_sit_across_the_row(tmp_path):
    ok = _hand_book(tmp_path, 0.05, "EGP m", cover_reason="Emerging-market local-currency cap of 5%")
    assert dcf_substance._terminal_rule(ok)["status"] == "pass"
    bare = _hand_book(tmp_path, 0.05, "EGP m", cover_reason="")
    assert dcf_substance._terminal_rule(bare)["status"] == "fail"
