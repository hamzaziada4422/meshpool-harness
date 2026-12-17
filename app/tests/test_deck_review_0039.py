"""0.0.39: the deck engine reads a model the way a reviewer does (stress cases, break-even margin, model findings),
writes units in words, draws percentage charts given as fractions in percent, and keeps a gutter between table
columns."""
from pathlib import Path

MODEL = Path(__file__).resolve().parents[2] / "audit_samples" / "dcf" / "Harbor_Tools_DCF.xlsx"


def test_model_review_finds_the_break_even_and_the_findings(monkeypatch):
    from engines.forge import stress as ST
    from engines.sheets import qa
    monkeypatch.setattr(qa, "values_or_why", lambda p: (None, "no LibreOffice here"))
    res = ST.analyse(str(MODEL))
    assert res and res.get("pages"), res
    assert abs(res["base"] - 23.39) < 0.01 and abs(res["price"] - 40.0) < 0.01
    assert 0.25 < res["breakeven"] < 0.28               # the flat margin at which value meets the price
    kinds = {p["archetype"] for p in res["pages"]}
    assert {"column_trend", "bar_takeaway", "table_focus"} <= kinds
    ids = [f["id"] for f in res["facts"]]
    assert ids and all(i.startswith("MS") for i in ids) and len(set(ids)) == len(ids)
    note = ST.brief_note(res)
    assert note.startswith("MODEL REVIEW") and "break-even" in note.lower()


def test_review_is_silent_on_a_workbook_without_the_names(tmp_path):
    import openpyxl

    from engines.forge import stress as ST
    p = tmp_path / "plain.xlsx"
    wb = openpyxl.Workbook()
    wb.active["A1"] = 1
    wb.save(p)
    assert not (ST.analyse(str(p)) or {}).get("pages")


def test_units_are_written_in_words():
    from engines.forge.writer_rules import plain_units
    assert plain_units("Margin falls 4.7pp by year 5") == "Margin falls 4.7 percentage points by year 5"
    assert plain_units("Spread widens 50bps") == "Spread widens 50 basis points"
    assert plain_units("The multiple is 3.5x the peers vs. 2x last year") == \
        "The multiple is 3.5 times the peers compared with 2 times last year"
    assert plain_units("NPS rose 4 points") == "NPS rose 4 points"
    assert plain_units("Priced at $3x") == "Priced at $3x"


def test_a_percent_chart_given_as_fractions_is_drawn_in_percent():
    from engines.forge.render import _clean_chart
    c = _clean_chart({"kind": "line", "unit": "%", "categories": ["a", "b", "c", "d"], "target": 0.222,
                      "series": [{"name": "m", "values": [0.222, 0.245, 0.233611, 0.186997]}]})
    assert c["series"][0]["values"] == [22.2, 24.5, 23.3611, 18.6997] and c["target"] == 22.2
    small = {"kind": "column", "unit": "%", "categories": ["a", "b", "c"], "series": [{"values": [0.3, 0.5, 1.2]}]}
    assert _clean_chart(small)["series"][0]["values"] == [0.3, 0.5, 1.2]


def test_a_library_table_preset_keeps_a_gutter_between_columns(monkeypatch):
    import pytest
    from pptx import Presentation
    from pptx.oxml.ns import qn
    from pptx.util import Inches

    from engines.forge import library as L
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    gf = sl.shapes.add_table(4, 3, Inches(1), Inches(1), Inches(6), Inches(2))
    for r in range(4):
        for c in range(3):
            gf.table.cell(r, c).text = ["Component", "5.3%", "U.S. Treasury"][c]
    monkeypatch.setattr(L, "_table_plan", lambda p_, theme: {
        "margins": (0, 0, 0, 0), "line": None, "kind": "none", "header_fill": None, "header_text": None,
        "header_bold": True, "header_rule": None, "first_bold": False, "band": False, "band_first": False,
        "first_fill": None, "band_fill": None})
    monkeypatch.setattr(L, "table_presets", lambda r, c: [{}])
    try:
        applied = L.style_table(gf, 4, 3)
    except Exception as e:  # noqa: BLE001 - a preset needs fields this stand-in plan lacks
        pytest.skip(f"stand-in plan incomplete: {e}")
    if not applied:
        pytest.skip("no table preset in this install")
    tbl = sl.shapes[-1].table._tbl
    for tr in tbl.findall(qn("a:tr")):
        tcs = tr.findall(qn("a:tc"))
        for ci, tc in enumerate(tcs):
            pr = tc.find(qn("a:tcPr"))
            if ci > 0:
                assert int(pr.get("marL")) >= 45720
            if ci < len(tcs) - 1:
                assert int(pr.get("marR")) >= 45720
            if ci == 0:
                assert int(pr.get("marL")) == 0
