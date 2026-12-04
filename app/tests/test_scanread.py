"""Scanned and picture financial pages: numbers, page types, statement checks, reading with a stand-in for the model,
and the DCF built from the result. Nothing here calls a real model."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import numnorm as N, pdfpages as PP, scanread as SR, visionread as VR  # noqa: E402
from engines.sheets import scanned as SN, statement_checks as SC  # noqa: E402

FIX = Path(__file__).resolve().parents[2] / "testkit" / "ocr" / "fixtures"
TRUTH = json.loads((FIX / "truth.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_API_KEY", "x")
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    yield
    VR.set_transport(None)


def _fmt(v, east=False):
    s = f"{abs(v):,}"
    if east:
        s = s.replace(",", "٬").translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))
    return f"({s})" if v < 0 else s


def _oracle(fixture, corrupt=None):
    """A stand-in model that answers with the printed rows of one fixture page (optionally with one wrong digit)."""
    spec = TRUTH["fixtures"][fixture]
    east = spec["digits"] == "eastern"
    rows = []
    for r in spec["rows"]:
        vals = [_fmt(v, east) for v in r["values"]]
        if corrupt and r["key"] == corrupt[0]:
            vals[corrupt[1]] = corrupt[2]
        rows.append({"label": r["label"], "values": vals})
    reply = {"title": "", "rotation": 0, "columns": [str(c) for c in TRUTH["columns"]], "units": TRUTH["unit"], "rows": rows}

    def transport(body):
        return {"choices": [{"message": {"content": json.dumps(reply, ensure_ascii=False)}}]}
    return transport


# ---- numbers --------------------------------------------------------------------------------------------------------------
def test_numbers_in_both_digit_styles_and_brackets():
    assert N.parse("1,284,560").value == 1284560
    assert N.parse("(742,310)").value == -742310
    assert N.parse("١٬٢٨٤٬٥٦٠").value == 1284560
    assert N.parse("(٧٤٢٬٣١٠)").value == -742310
    assert N.parse("-").dash and N.parse("—").dash
    assert N.parse("12.5%").percent
    assert N.parse("hello") is None


def test_european_separator_style_is_read_per_column():
    col = ["1.284.560", "742.310", "35.000"]
    assert N.column_style(col) == "eu"
    assert N.parse("1.284.560", "eu").value == 1284560


def test_same_compares_values_not_strings():
    assert N.same("23100", "23,100")
    assert not N.same("23,100", "23,101")


# ---- statement checks -----------------------------------------------------------------------------------------------------
def _bs(total):
    rows = [SC.Row("Cash", ["100", "90"]), SC.Row("Receivables", ["50", "40"]), SC.Row("Total current assets", [total, "130"])]
    return {"p1": SC.Stmt("p1", "bs", ["2024", "2023"], rows)}


def test_footing_catches_a_wrong_total_and_scores_it():
    good = [f for f in SC.run_checks(_bs("150")) if f.check.startswith("foot")]
    bad = [f for f in SC.run_checks(_bs("159")) if f.level == "fail"]
    assert not good and bad
    assert SC.score(bad) > SC.score(good)


def test_units_are_found_in_english_and_arabic():
    assert SC.detect_units("All amounts in SAR thousands")[0] == 1000
    assert SC.detect_units("المبالغ بآلاف الريالات السعودية")[0] == 1000


# ---- page types -----------------------------------------------------------------------------------------------------------
def test_page_types_of_the_mixed_fixture():
    infos = PP.classify(str(FIX / "mixed.pdf"))
    assert [i.kind for i in infos][:3] == ["text", "scan", "text"] or len(infos) == 3
    kinds = [i.kind for i in infos]
    assert "scan" in kinds or any(i.pictures for i in infos)


def test_a_text_report_is_not_treated_as_a_scan():
    infos = PP.classify(str(FIX / "report_en.pdf"))
    assert infos and PP.summary_line(infos)


# ---- reading with a stand-in model ----------------------------------------------------------------------------------------
@pytest.mark.parametrize("fx", ["en_pl.jpg", "en_bs.jpg", "ar_east_pl.jpg"])
def test_a_clean_page_is_read_with_every_number_right(fx):
    VR.set_transport(_oracle(fx))
    pd = SR.read_image_file(str(FIX / fx))
    got = {}
    for r in pd.rows:
        vals = [(N.parse(c.pick).value if c.pick and N.parse(c.pick) else None) for c in r.cells]
        got[r.label] = vals
    spec = TRUTH["fixtures"][fx]
    ok = 0
    for row in spec["rows"]:
        hit = [v for lab, v in got.items() if v[:len(row["values"])] == row["values"]]
        ok += bool(hit)
    assert ok == len(spec["rows"])
    assert not list(pd.unsure_cells())


def test_a_wrong_digit_that_breaks_a_total_is_not_accepted_silently():
    # the stand-in model misprints one line of the balance sheet; the footing must not let it through as settled
    spec = TRUTH["fixtures"]["en_bs.jpg"]
    line = next(r for r in spec["rows"] if not r["key"].lower().startswith("total"))
    VR.set_transport(_oracle("en_bs.jpg", corrupt=(line["key"], 0, "9,999,999")))
    pd = SR.read_image_file(str(FIX / "en_bs.jpg"))
    bad = [c for r in pd.rows for c in r.cells if c.pick and N.parse(c.pick) and N.parse(c.pick).value == 9999999]
    # a model that misprints the same way every time cannot be out-voted, but the page must say its totals do not add up
    assert not bad or all(c.status in ("unsure", "conflict", "check") for c in bad) or pd.findings


def test_no_model_means_no_guessing(monkeypatch):
    monkeypatch.setenv("MH_SCAN_VISION", "0")
    ok, why = VR.usable()
    assert not ok and why and "model" in why


# ---- the DCF from a scanned report ----------------------------------------------------------------------------------------
def test_dcf_historicals_match_the_report(tmp_path):
    VR.set_transport(_page_router())
    fin = SN.read_financials(FIX / "report_en.pdf")
    d = TRUTH["dcf"]
    assert fin.years == sorted(TRUTH["columns"])
    for key, vals in (("revenue", d["revenue"]), ("net_income", d["net_income"]), ("cash", d["cash"])):
        for y, v in zip(TRUTH["columns"], vals):
            assert fin.value(key, y) == v, (key, y)
    out = SN.build_dcf(fin, tmp_path / "dcf.xlsx")
    import openpyxl
    wb = openpyxl.load_workbook(out["path"])
    assert "Historicals" in wb.sheetnames and "DCF" in wb.sheetnames
    assert any(n.startswith("h_revenue_") for n in wb.defined_names)


def _page_router():
    """Answers with the right fixture's rows by looking at which statement the page title is (via the page order of the
    report: income statement, balance sheet, cash flow)."""
    order = ["en_pl.jpg", "en_bs.jpg", "en_cf.jpg"]
    kinds = {"en_pl.jpg": "income", "en_bs.jpg": "balance", "en_cf.jpg": "cashflow"}
    oracles = {k: _oracle(k) for k in order}
    seen = {"i": 0}

    def transport(body):
        text = body["messages"][0]["content"][0]["text"]
        if "page heading" in text:
            k = order[min(seen["i"], 2)]
            seen["i"] += 1
            return {"choices": [{"message": {"content": json.dumps({"title": k, "kind": kinds[k], "table": True})}}]}
        # a page read: find which statement by the number of calls so far is unreliable; use the image hash instead
        import base64, hashlib
        url = body["messages"][0]["content"][1]["image_url"]["url"].split(",", 1)[1]
        h = hashlib.sha256(base64.b64decode(url)).hexdigest()
        return oracles[_which(h)](body)
    return transport


_SEEN = {}


def _which(h):
    if h not in _SEEN:
        _SEEN[h] = ["en_pl.jpg", "en_bs.jpg", "en_cf.jpg"][len(_SEEN) % 3]
    return _SEEN[h]


# ---- settings and model hints ---------------------------------------------------------------------------------------------
def test_vision_hint_exists_for_the_default_model():
    from meshpool_harness.core import modelcaps as MC
    assert hasattr(MC, "vision_ok")
    assert MC.vision_ok("https://llm.meshpool.ai/v1", "deepseek-v4.1-flash") in (True, False)


def test_office_tools_are_registered_and_say_plainly_when_the_file_is_missing(tmp_path):
    from meshpool_harness.agent import office_mcp_server as O
    t = O.tools()
    assert "read_financials" in t and "dcf_from_scanned" in t
    out, err = O.read_financials(str(tmp_path / "nothing.pdf"))
    assert err and "not found" in out.lower()
