"""0.0.52: what a live water cycle deck (23 Dec 2026) had written and the page did not show, or showed wrong."""
from pptx import Presentation

from engines.forge import build as B
from engines.forge import render as R
from engines.forge import trace as T


def _page(tmp_path, *slides):
    f = tmp_path / "d.pptx"
    R.render(list(slides), str(f), carry=False, density="balanced", theme="navy")
    return Presentation(str(f))


def _words(sl):
    out = []
    for sh in sl.shapes:
        if sh.has_text_frame:
            out.append(sh.text_frame.text)
    return " ".join(" ".join(out).split())


FRESH = {"archetype": "grid", "title": "Freshwater is 2.5% of all water, and 30% of it sits underground", "layout": "halves", "parts": [
    {"type": "chart", "heading": "Freshwater, % of the total", "chart": {
        "kind": "bar", "categories": ["Ice and glaciers", "Groundwater", "Surface water"],
        "series": [{"name": "Share of freshwater", "values": [68, 30, 1.2]}], "unit": "% of freshwater", "decimals": 1}},
    {"type": "text", "heading": "The fresh slice is thin", "lead": "2.5% of all water is fresh",
     "bullets": [{"text": "Over 96% of all water is saline, held in the oceans"}]}],
    "callout": {"text": "Manage the shallow groundwater: ice is out of reach"}}


def test_a_grids_callout_is_on_the_page(tmp_path):
    assert "Manage the shallow groundwater" in _words(_page(tmp_path, FRESH).slides[0])


def test_a_ring_says_the_figures_it_was_given(tmp_path):
    xml = next(sh for sh in _page(tmp_path, FRESH).slides[0].shapes if sh.has_chart).chart._chartSpace.xml
    assert ">68%<" in xml and ">69%<" not in xml


def test_a_so_what_inside_a_diagram_part_is_on_the_page(tmp_path):
    steps = [{"title": t, "text": f"{t} moves the water on"} for t in ("Evaporation", "Condensation", "Precipitation", "Runoff")]
    s = {"archetype": "grid", "layout": "halves", "title": "The loop turns in eleven days", "parts": [
        {"type": "cycle", "heading": "The loop", "steps": steps, "takeaway": {"text": "Throughput, not storage"}},
        {"type": "chart", "heading": "Share over the oceans, %", "chart": {"kind": "column", "categories": ["Evaporation", "Rain", "Runoff"],
                                                                           "series": [{"name": "Share", "values": [86, 78, 40]}], "unit": "%"}}]}
    assert "Throughput, not storage" in _words(_page(tmp_path, s).slides[0])
    deck = [dict(s)]
    assert B.cyclify(deck, "a deck about the water cycle") == [] and len(deck[0]["parts"]) == 2      # its chart stays


def test_points_on_a_scale_read_from_low_to_high():
    def order(cats, kind="bar"):
        c = {"kind": kind, "categories": cats, "series": [{"name": "s", "values": list(range(len(cats)))}]}
        out = R.scale_order(c)
        return out["categories"], out["series"][0]["values"]
    assert order(["+4°C", "+2°C", "+1°C"]) == (["+1°C", "+2°C", "+4°C"], [2, 1, 0])
    assert order(["2025", "2024", "2023"])[0] == ["2023", "2024", "2025"]
    for kept in (["France", "Spain", "Italy"], ["+1°C", "+4°C", "+2°C"], ["4 kg", "3 lb", "2 oz"], ["4°C", "2°C"]):
        assert order(kept)[0] == kept
    assert order(["3", "2", "1"], "waterfall")[0] == ["3", "2", "1"]


def test_a_calculation_with_no_sources_named_uses_those_of_its_own_line(rules={"pptx": {"provenance": {"ignore_numbers": r"$^"}}}):
    facts = [{"id": "F37", "text": "86% of evaporation and 78% of precipitation occur over the oceans"}, {"id": "F1", "text": "12 sites"}]
    s = {"calcs": [{"id": "C1", "value": "22%", "formula": "100 - 78", "from": []}],
         "points": [{"lead": "The ocean runs the cycle", "bullets": [{"text": "Land gets 22%", "prov": ["F37", "C1"]}]}]}
    ok, bad = B.verify_calcs([s], facts, rules)
    assert not bad and ok[1][0]["id"] == "S1C1" and s["calcs"][0]["from"] == ["F37"]
    s = {"calcs": [{"id": "C1", "value": "21%", "formula": "100 - 79", "from": []}],
         "points": [{"bullets": [{"text": "Land gets 21%", "prov": ["F37", "C1"]}]}]}
    assert B.verify_calcs([s], facts, rules)[1]                 # 79 is in no source: still sent back


def test_a_summary_point_never_stands_without_its_line():
    def deck(title):
        pts = [{"lead": x, "prov": [f"F{i}"], "bullets": [{"text": t, "prov": [f"F{i}"]}]} for i, (x, t) in enumerate(
            [("Freshwater is thin", "2.5% is fresh"), ("The ocean runs the cycle", "Land gets 22% of rain"),
             ("Warming tightens supply", "7% per degree"), ("Basins act first", "4 tests")])]
        return [{"archetype": "executive_summary", "title": "t", "points": pts},
                {"archetype": "grid", "title": title, "bullets": [{"text": "78% of rain falls over oceans", "prov": ["F9"]}]}]
    d = deck("The ocean takes most of the rain in the cycle")
    assert T.scrub(d, 1, ["22%"])
    assert d[0]["points"][1]["bullets"] == [{"text": "78% of rain falls over oceans", "prov": ["F9"]}]
    d = deck("Costs of desalination plants")
    T.scrub(d, 1, ["22%"])
    assert [p["lead"] for p in d[0]["points"]] == ["Freshwater is thin", "Warming tightens supply", "Basins act first"]
