"""0.0.52: forms the owner's water deck showed badly: a dark block with only an icon in it, one card of three without its
icon, tall empty boxes round a figure, headings of peers in two sizes; and layout trials drawn again every round."""
import copy
import json

from pptx import Presentation

from engines.forge import libcheck as L
from engines.forge import render as R


def _draw(slides, path):
    R.render(copy.deepcopy(slides), str(path), carry=False, density="balanced")
    return [list(s.shapes) for s in Presentation(str(path)).slides]


def _text(lead, heading=None, **kw):
    return {"type": "text", "lead": lead, **({"heading": heading} if heading else {}), **kw}


def test_no_dark_block_holds_only_an_icon(tmp_path):
    s = {"archetype": "grid", "title": "Rules, not engineering, set what a dollar buys", "layout": "halves", "parts": [_text(
        "The same water delivers very different resilience depending on how rights are written", "Rules decide", conclusion=True,
        bullets=[{"text": "Rules that protect conserved water change what an identical trade achieves"},
                 {"text": "Gain comes from targeting the highest-value transactions rather than the cheapest cuts"}])]}
    page = _draw([s], tmp_path / "a.pptx")[0]
    cards = [h for h in page if (h.name or "").startswith("ov_PointSaid")]
    assert len(cards) == 2 and all(len(h.text_frame.text.split()) > 8 for h in cards)
    icons = [h for h in page if (h.name or "").startswith("ov_Icon_")]
    big = [h for h in page if h.has_text_frame and h.width * h.height > 4 * 914400 ** 2 and not h.text_frame.text.strip()
           and any(h.left <= i.left and i.left + i.width <= h.left + h.width and h.top <= i.top < h.top + h.height for i in icons)]
    assert icons and not big


def test_every_card_of_a_set_has_its_icon_or_none(tmp_path):
    s = {"archetype": "grid", "layout": "thirds", "title": "Scarcity comes from timing, not volume", "parts": [
        _text("Most freshwater sits close to the surface.", "Thin stock", icon="zzqx", figure={"value": "0.5 mile", "label": "depth"}),
        _text("The threat is present today.", "Already stressed", icon="people", figure={"value": "80%", "label": "face a threat"}),
        _text("The basin irrigates 2 million hectares.", "Material", icon="river", figure={"value": "40 million", "label": "people"})]}
    page = _draw([s], tmp_path / "a.pptx")[0]
    assert len([h for h in page if h.name.startswith("PillarCard")]) == 3
    assert len([h for h in page if h.name.startswith("ov_Icon_")]) in (0, 3)


def test_number_tiles_are_never_tall_and_narrow(tmp_path):
    tiles = [{"value": v, "label": t} for v, t in (("835,000 km³", "Accessible"), ("630,000 km³", "In groundwater"), ("205,000 km³", "In lakes"))]
    s = {"archetype": "grid", "layout": "halves", "title": "Groundwater holds most of the accessible pool", "parts": [
        {"type": "kpi_tiles", "heading": "By store", "items": tiles}, {"type": "kpi_tiles", "heading": "Context", "items": tiles}]}
    page = _draw([s], tmp_path / "a.pptx")[0]
    kpi = [h for h in page if h.name.startswith("ov_role_numeral_Kpi")]
    assert len(kpi) == 6 and all(h.width > 1.5 * h.height for h in kpi)
    assert min(h.text_frame.paragraphs[0].runs[0].font.size.pt for h in kpi) >= 28


def test_headings_of_a_summary_share_one_size(tmp_path):
    s = {"archetype": "grid", "layout": "quarters", "title": "Scarcity is about timing and allocation", "parts": [
        _text("Fast conveyor, not supply", bullets=[{"text": "Only 2.5% of water is freshwater; 1.2% of that is surface water, 68% ice and 30% groundwater"}]),
        _text("Warming shrinks snow buffer", bullets=[{"text": "Atmospheric holding capacity rises 7% per °C while precipitation rises 2-3%"},
                                                      {"text": "Snowfall is down 10-20% and snowmelt is 53% of western US runoff"}]),
        _text("Allocation sets resilience", bullets=[{"text": "Spending 8% more in the Colorado River nearly triples habitat gains"}, {"text": "Up to $7 trillion is needed by 2030"}]),
        {"type": "stats", "items": [{"value": "2.5%", "label": "Of water is fresh"}, {"value": "75%", "label": "Of it is groundwater"}, {"value": "80%", "label": "People facing threat"}]}]}
    page = _draw([s, dict(s, title="Again")], tmp_path / "a.pptx")[0]
    heads = {h.text_frame.paragraphs[0].runs[0].font.size.pt for h in page if h.name in ("Card1", "Card2", "Card3")}
    assert len(heads) == 1


def test_a_layout_is_tried_once_for_a_slide_that_did_not_change(monkeypatch):
    seen = []
    monkeypatch.setattr(L, "compare", lambda *a, **k: seen.append(a[1]["title"]) or ["no"])
    monkeypatch.setattr(L, "_JUDGED", {})
    lib, own = {"item": "x", "title": "A"}, {"title": "A", "notes": "one"}
    assert L.judged(lib, own, []) == L.judged(lib, dict(own, notes="two", _qa=["said"]), []) == ["no"]
    assert len(seen) == 1
    L.judged(lib, dict(own, title="B"), [])
    monkeypatch.setitem(R.DENSITY, "mode", "another")
    L.judged(lib, own, [])
    assert seen == ["A", "B", "A"]
    got = L.judged(lib, own, [])
    got.append("mine")
    assert L.judged(lib, own, []) == ["no"] and json.dumps(L.judged(lib, own, []))


def test_a_title_is_not_cut_in_the_middle_of_its_list():
    whole = "Water cycle stages | Water moves in a loop through evaporation, condensation, precipitation, and collection and runoff"
    assert R._short_title(whole, 11.1) == "" and R._title_size(whole, 11.1)
    said = ("The water cycle recycles a fixed 2.5% freshwater stock quickly, but risk comes from depleting the 30% groundwater share, "
            "not from a global shortage")
    assert R._short_title(said, 11.1).endswith("the 30% groundwater share")


def test_every_figure_has_its_icon_when_one_is_named_that_does_not_exist(tmp_path):
    items = [{"value": v, "label": t, "icon": k} for v, t, k in (("11 days", "Turnover", "globe"), ("3,100", "Water held as vapor", "cloud"),
                                                                 ("280", "Evaporated each day", "sun"), ("4", "Daily rain", "zzqx"))]
    s = {"archetype": "grid", "layout": "halves", "title": "The atmosphere turns over every 11 days", "parts": [
        {"type": "stats", "heading": "Turnover", "items": items},
        _text("A conveyor", "What it means", bullets=[{"text": "The atmosphere cannot bank a wet season for a dry one"}, {"text": "Scarcity is about when and where water arrives"}])]}
    page = _draw([s], tmp_path / "a.pptx")[0]
    assert len([h for h in page if h.name.startswith("ov_Icon_")]) in (0, 4)
    assert R.icon_for_meaning("raindrop") == "cloud-rain"


def test_a_chart_of_three_bars_stands_beside_its_points(tmp_path):
    s = {"archetype": "grid", "layout": "full", "title": "Only 2.5% of water is fresh, and 68% of it is ice",
         "takeaway": {"text": "Liquid surface water is a fraction of the stock, so risk turns on which pool a user draws from"},
         "bullets": [{"text": "**Out of sight:** the groundwater stock is about 25 times the surface stock"}, {"text": "**Rivers** hold 0.49% of it"},
                     {"text": "**Salt water** is over 96% of all water"}],
         "parts": [{"type": "chart", "chart": {"kind": "bar", "categories": ["Ice", "Groundwater", "Surface"], "unit": "%",
                                               "series": [{"name": "Share", "values": [68, 30, 1.2]}]}}]}
    page = _draw([s], tmp_path / "a.pptx")[0]
    chart = next(h for h in page if h.has_chart)
    assert chart.height > 2.8 * 914400 and chart.width < 9 * 914400
    assert sum("which pool a user draws from" in h.text_frame.text for h in page if h.has_text_frame) == 1
