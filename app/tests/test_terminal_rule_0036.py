"""Terminal growth (owner, 15 Dec 2026): a judgement, argued and shown with its sensitivity. meshpool's reference for the
currency is a deterministic benchmark; a rate far from it is flagged for the Cover to explain, never replaced."""
from openpyxl import Workbook
from openpyxl.workbook.defined_name import DefinedName

from engines.valuation import dcf_md, dcf_substance, terminal_rule as TR


def test_the_reference_is_the_same_every_run():
    for cur, ctry in (("USD", "US"), ("EUR", "DE"), ("GBP", "GB"), ("USD", "EG")):   # an Egyptian company in dollars too
        runs = {TR.rule(cur, ctry, 0.09)["value"] for _ in range(3)}
        assert runs == {0.025}
    assert "2.5%" in TR.rule("USD", "US")["reason"] and "reference" in TR.rule("USD", "US")["reason"]


def test_emerging_market_reference_is_capped_at_five_gdp_and_one_point_below_the_discount_rate():
    r = TR.rule("EGP", "EG", 0.22)
    assert r["market"] == "emerging" and r["value"] == 0.05 and r["value"] <= r["nominal_gdp"]
    assert TR.rule("EGP", "EG", 0.055)["value"] == 0.045
    assert TR.rule("", "Egypt")["currency"] == "EGP"
    for cur in ("EGP", "SAR", "INR", "TRY"):
        assert 0 < TR.rule(cur, "", 0.30)["value"] <= 0.05
    assert "reference" in r["reason"] and "not chosen per run" not in r["reason"]


def _book(tmp_path, g, cur="EGP", wacc=0.29, why="Egypt's long-run inflation near 7% plus 3% real growth, in pounds",
          cover=True, axis=(0.11, 0.13, 0.15, 0.17, 0.19)):
    wb = Workbook()
    ws = wb.active
    ws.title = "Inputs"
    ws["C1"] = "Source"
    for i, (k, v, s) in enumerate((("WACC", wacc, ""), ("Terminal growth", g, why), ("Currency", cur, "")), 2):
        ws.cell(i, 1, k)
        ws.cell(i, 2, v)
        ws.cell(i, 3, s)
    for n, c in (("dcf_wacc", "$B$2"), ("dcf_g", "$B$3"), ("dcf_currency", "$B$4")):
        wb.defined_names[n] = DefinedName(n, attr_text=f"Inputs!{c}")
    if cover is not None:
        c = wb.create_sheet("Cover", 0)
        if cover:
            c["A5"] = f"Terminal growth {g:.1%}: {why}, below the {wacc:.0%} WACC."
    s = wb.create_sheet("Sensitivity")
    s["A4"] = "Value per share: WACC against terminal growth"
    for j, x in enumerate(axis, 2):
        s.cell(5, j, x)
    for k, x in enumerate((0.26, 0.275, 0.29, 0.305, 0.32), 6):
        s.cell(k, 1, x)
    p = tmp_path / "m.xlsx"
    wb.save(p)
    return dcf_md._Book(str(p), values=__import__("openpyxl").load_workbook(p, data_only=True))


def test_an_argued_rate_inside_its_grid_passes_and_far_from_the_reference_is_a_review(tmp_path):
    ok = dcf_substance._terminal_growth(_book(tmp_path, 0.05, axis=(0.03, 0.04, 0.05, 0.06, 0.07)))
    assert ok["id"] == "M42" and ok["status"] == "pass" and ok["severity"] == "blocking" and "5.0%" in ok["detail"]
    far = dcf_substance._terminal_growth(_book(tmp_path, 0.15))
    assert far["status"] == "review" and "judgement" in far["detail"] and "reference for EGP is 5.0%" in far["detail"]
    assert dcf_substance._terminal_growth(_book(tmp_path, 0.025, "USD", 0.09, axis=(0.015, 0.02, 0.025, 0.03, 0.035)))[
        "status"] == "pass"


def test_no_reason_above_wacc_or_outside_the_grid_fails_and_no_cover_line_is_a_review(tmp_path):
    assert dcf_substance._terminal_growth(_book(tmp_path, 0.15, why="", cover=False))["status"] == "fail"
    it = dcf_substance._terminal_growth(_book(tmp_path, 0.05, cover=False, axis=(0.03, 0.04, 0.05, 0.06, 0.07)))
    assert it["status"] == "review" and "Cover" in it["detail"]                # argued on Inputs only
    assert dcf_substance._terminal_growth(_book(tmp_path, 0.30, wacc=0.29, axis=(0.2, 0.25, 0.3)))["status"] == "fail"
    out = dcf_substance._terminal_growth(_book(tmp_path, 0.15, axis=(0.02, 0.03, 0.04)))
    assert out["status"] == "fail" and "bracket" in out["detail"]


def test_the_dcf_instructions_keep_it_a_judgement():
    from meshpool_harness import dcf_agent
    n = dcf_agent.note("DCF of a listed company")
    assert "Terminal growth is your judgement" in n and "dcf_currency" in n and "centred on dcf_g" in n
    assert "never your choice" not in n and "—" not in n
    assert ("M42", "terminal_growth") in {(i[0], i[1]) for i in dcf_md.ITEMS}
    assert dcf_substance._terminal_growth in dcf_substance.CHECKS
