"""0.0.52: a client with a slide library of their own got every icon of the deck in the icon family nearest theirs, where
"cities" was a wrench ("building" was read as "build"), evaporation a badge with an A and runoff an empty square."""
import pytest

from engines.forge import render as R


@pytest.mark.parametrize("key,name", [("urban", "apartment"), ("evaporation", "sunny"), ("precipitation", "rainy"),
                                      ("farming", "agriculture"), ("wastewater", "recycling"), ("time", "schedule"),
                                      ("lucide:calculator", "calculate"), ("lucide:user-plus", "person-add")])
def test_an_object_keeps_its_picture_in_another_family(key, name):
    assert R.icon_ref(key, "material-rounded")[1] == name


def _deck(keys):
    from pptx import Presentation
    from pptx.enum.dml import MSO_THEME_COLOR
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    for i, k in enumerate(keys):
        R.draw_icon(sl, k, 1 + i, 1, 0.6, MSO_THEME_COLOR.ACCENT_1, k, icon_set="lucide")
    first = sl.shapes[0]._element.find(".//{http://schemas.openxmlformats.org/presentationml/2006/main}cNvPr")
    first.set("descr", f"icon:library:{keys[0]}")                  # this one came from the client's own library
    return prs


def _drawn(prs):
    out = []
    for sh in prs.slides[0].shapes:
        out.append(sh._element.find(".//{http://schemas.openxmlformats.org/presentationml/2006/main}cNvPr").get("descr").split(":")[1:3])
    return out


def test_a_family_without_a_picture_of_one_thing_is_not_used(monkeypatch):
    from engines.forge import icon_style
    monkeypatch.setattr(icon_style, "closest_set", lambda *a: "heroicons")          # it has no water drop, tree or tractor
    prs = _deck(["people", "farming", "water"])
    R._one_icon_family(prs)
    assert {s for s, _ in _drawn(prs)} == {"lucide"}
    monkeypatch.setattr(icon_style, "closest_set", lambda *a: "material-rounded")   # it has them all: the client's look is kept
    prs = _deck(["people", "farming", "urban"])
    R._one_icon_family(prs)
    assert _drawn(prs) == [["material-rounded", n] for n in ("group", "agriculture", "apartment")]


def test_a_stock_of_water_is_not_a_share_price():
    assert R.icon_concept("Turnover: daily flux equals 9.1% of the stock, a full replacement") == "refresh-cw"
    assert R.icon_concept("the stock price") == R.icon_concept("stock") == "chart-candlestick"
