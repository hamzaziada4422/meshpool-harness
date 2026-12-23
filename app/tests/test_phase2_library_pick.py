"""Phase 2, item 2: a layout from the user's slide library is used only when it beats the engine's own drawing of
the slide (engines/forge/libcheck.py, library_pick.prefer). A real render of the library funnel had decorative
arrows pointing up inside a funnel that narrows down, gray template rims and a quarter of the page empty; the library
process had 22 pt callouts and near-invisible timeline dots. And a TAM, SAM and SOM slide is drawn as the native
market sizing diagram, never a library funnel.

Every layout here is synthetic and made in the test. Each test fails on the code before the change (prefer took the
best fitting layout without drawing or measuring it, and drew TAM/SAM/SOM funnels from the library)."""
import io
import sys
import warnings
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore")

from engines.forge import library as LIB  # noqa: E402
from engines.forge import library_pick as LP  # noqa: E402
from engines.forge import render as R  # noqa: E402

PN = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
SRC = {"text": "Company accounts 2021-2025"}


@pytest.fixture(autouse=True)
def _native_as_before(monkeypatch):
    monkeypatch.setenv("MH_PILLARS", "0")       # the native slide as before 0.0.41: these test the library mechanism


def _tb(sl, x, y, w, h, text, size=14, bold=False):
    tb = sl.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tb.text_frame.word_wrap = True
    tb.text_frame.text = text
    r = tb.text_frame.paragraphs[0].runs[0]
    r.font.size, r.font.bold = Pt(size), bold
    r.font.color.rgb = RGBColor(0x11, 0x11, 0x11)
    return tb


def _shape(sl, kind, x, y, w, h, rgb):
    s = sl.shapes.add_shape(kind, Inches(x), Inches(y), Inches(w), Inches(h))
    s.fill.solid()
    s.fill.fore_color.rgb = RGBColor(*rgb)
    s.line.fill.background()
    return s


def _funnel_layout(arrows=False, rims=False):
    def build(prs):
        sl = prs.slides.add_slide(prs.slide_layouts[5])
        sl.shapes.title.text = "Funnel kit"
        for i in range(3):
            y = 2.0 + i * 1.5
            _shape(sl, MSO_SHAPE.RECTANGLE, 3.0 + 0.5 * i, y, 4.0 - 1.0 * i, 1.2, (0x2E, 0x86, 0xC1))
            _tb(sl, 0.6, y + 0.2, 2.1, 0.8, "Lorem ipsum dolor sit", 12, True)
            _tb(sl, 7.6, y + 0.1, 5.0, 1.0, "Lorem ipsum dolor sit amet consectetur adipiscing elit sed do", 12)
            if rims:                                     # a gray rim on each band, as the template drew a bowl
                _shape(sl, MSO_SHAPE.OVAL, 3.0 + 0.5 * i, y - 0.15, 4.0 - 1.0 * i, 0.3, (0xC0, 0xC0, 0xC0))
        if arrows:                                       # arrows pointing up, inside a funnel that narrows down
            for y in (3.25, 4.75):
                _shape(sl, MSO_SHAPE.UP_ARROW, 4.7, y, 0.6, 0.5, (0x1F, 0x4E, 0x79))
        _tb(sl, 0.5, 7.0, 3, 0.3, "Keywords: funnels", 8)
    return build


def _process_layout(dots=False, big=False):
    def build(prs):
        sl = prs.slides.add_slide(prs.slide_layouts[5])
        sl.shapes.title.text = "Process kit"
        w = 11.6 / 4
        for i in range(4):
            x = 0.8 + i * w
            _shape(sl, MSO_SHAPE.CHEVRON, x, 2.3, w - 0.1, 1.0, (0x1F, 0x4E, 0x79))
            _tb(sl, x, 3.7, w - 0.3, 0.45, "Sample text", 14, True)
            _tb(sl, x, 4.25, w - 0.3, 2.3, "Lorem ipsum dolor sit" if big else
                "Lorem ipsum dolor sit amet, consectetur adipiscing elit sed do", 28 if big else 12)
            if dots:                                     # timeline dots in a tint too pale to see
                _shape(sl, MSO_SHAPE.OVAL, x + w / 2 - 0.08, 6.7, 0.16, 0.16, (0xF3, 0xF5, 0xF9))
        _tb(sl, 0.5, 7.0, 3, 0.3, "Keywords: process, steps", 8)
    return build


def _deck(path: Path, build):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    build(prs)
    prs.save(path)


def _library(tmp_path, monkeypatch, **layouts):
    monkeypatch.delenv("MESHPOOL_KB", raising=False)
    monkeypatch.setenv("MH_LIBRARY_THUMBS", "0")
    src = tmp_path / "src"
    src.mkdir()
    for name, build in layouts.items():
        _deck(src / f"{name}.pptx", build)
    LIB.import_path(src)


def _funnel(labels=("Leads", "Qualified", "Won"), values=("12,000", "3,100", "610")):
    return {"archetype": "funnel", "title": "One in twenty leads becomes a customer",
            "stages": [{"label": lab, "value": v, "text": f"What the {lab.lower()} stage counts in 2025"}
                       for lab, v in zip(labels, values)], "source": SRC}


def _process():
    return {"archetype": "grid", "layout": "full", "title": "Four steps take the pilot to every plant",
            "parts": [{"type": "process", "steps": [{"title": t, "text": f"{t} in the plants this year"}
                                                    for t in ("Pilot", "Prove", "Prepare", "Scale")]}],
            "source": SRC}


def _why(item_part: str) -> list:
    return [w for t, item, why in LP.LAST if item_part in item for w in why]


def test_a_clean_layout_is_still_used(tmp_path, monkeypatch):
    _library(tmp_path, monkeypatch, zz_funnel=_funnel_layout(), zz_steps=_process_layout())
    out = LP.prefer([_funnel(), _process()])
    assert [s["archetype"] for s in out] == ["library", "library"], LP.LAST


def test_arrows_against_the_funnel_lose_to_the_native_funnel(tmp_path, monkeypatch):
    _library(tmp_path, monkeypatch, zz_funnel=_funnel_layout(arrows=True))
    out = LP.prefer([_funnel()])
    assert out[0]["archetype"] == "funnel", out[0].get("item")
    assert any("against the diagram's order" in w for w in _why("zz_funnel")), LP.LAST


def test_gray_template_rims_lose(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_LIBRARY_VISIBLE_MARKS", "0")    # 0.0.34 recolours them (test below); off, they lose
    _library(tmp_path, monkeypatch, zz_funnel=_funnel_layout(rims=True))
    assert LP.prefer([_funnel()])[0]["archetype"] == "funnel"
    assert any("gray" in w for w in _why("zz_funnel")), LP.LAST


def test_ghost_dots_lose(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_LIBRARY_VISIBLE_MARKS", "0")
    _library(tmp_path, monkeypatch, zz_dots=_process_layout(dots=True))
    assert LP.prefer([_process()])[0]["archetype"] == "grid", LP.LAST
    assert any("too pale" in w for w in _why("zz_dots")), LP.LAST


def test_a_library_page_with_big_sample_text_is_drawn_in_the_decks_own_sizes(tmp_path, monkeypatch):
    """0.0.52: its 28 pt words made the page lose. They are set in the deck's size now, never larger than their name."""
    from engines.forge import libcheck as LC
    from engines.forge import render as R
    from pptx import Presentation
    monkeypatch.setenv("MH_LIBRARY_VISIBLE_MARKS", "0")
    _library(tmp_path, monkeypatch, zz_big=_process_layout(big=True))
    s = LP.prefer([_process()])[0]
    assert s["archetype"] == "library", LP.LAST
    R.render([{"archetype": "cover", "title": "Plan"}, s], str(tmp_path / "d.pptx"), fix_labels=False)
    said = [(r.font.size.pt, r.font.bold) for sh in Presentation(str(tmp_path / "d.pptx")).slides[1].shapes
            if sh.name.startswith("ov_Lib") and sh.has_text_frame for p in sh.text_frame.paragraphs for r in p.runs]
    names, words = [z for z, b in said if b], [z for z, b in said if not b]
    assert names and words and max(words) <= min(names) and max(words) <= LC.scale()["words"], said
    native = {"scale": {"words": 16, "figures": 28.0, "floor": 12}, "sizes": [(14, False)]}      # a page over the scale still loses
    assert any("larger than the deck's scale" in w for w in LC.verdict({"sizes": [(28, False)]}, native))
    assert not LC.verdict({"sizes": [(16, False)]}, native)


def test_gray_rims_and_ghost_dots_are_recoloured_not_refused(tmp_path, monkeypatch):
    """0.0.34: a template's gray rims and pale dots take the deck's mid accent, so they no longer cost the layout."""
    _library(tmp_path, monkeypatch, zz_funnel=_funnel_layout(rims=True), zz_dots=_process_layout(dots=True))
    LP.prefer([_funnel()])
    LP.prefer([_process()])
    assert not any("gray" in w for w in _why("zz_funnel")), LP.LAST
    assert not any("too pale" in w for w in _why("zz_dots")), LP.LAST


def test_measure_reads_arrows_dots_and_empty_space(tmp_path):
    from engines.forge import libcheck as LC
    p = tmp_path / "m.pptx"

    def build(prs):
        sl = prs.slides.add_slide(prs.slide_layouts[6])
        for i, t in enumerate(("TAM", "SAM", "SOM")):
            _tb(sl, 1, 2 + 1.4 * i, 3, 0.6, t, 16)
        a = _shape(sl, MSO_SHAPE.DOWN_ARROW, 5, 3, 0.5, 0.5, (0x1F, 0x4E, 0x79))
        a._element.spPr.xpath("./a:xfrm")[0].set("flipV", "1")          # a down arrow flipped: it points up
        _shape(sl, MSO_SHAPE.OVAL, 7, 6, 0.15, 0.15, (0xF3, 0xF5, 0xF9))
    _deck(p, build)
    m = LC.measure(str(p), ["TAM", "SAM", "SOM"])
    assert m["order"][1] > 0.9 and m["arrows_against"] == 1 and m["ghost"] == 1
    assert m["empty"] > 0.3 and m["missing"] == 0


def test_tam_sam_som_is_the_native_market_sizing_diagram(tmp_path, monkeypatch):
    _library(tmp_path, monkeypatch, zz_funnel=_funnel_layout())
    tam = _funnel(("TAM", "SAM", "SOM"), ("$120B", "$40B", "$6B"))
    got = LP.prefer([tam])[0]
    assert got["archetype"] == "market_sizing", got
    assert got["unit"] == "$bn" and [t["value"] for t in got["tiers"]] == [120.0, 40.0, 6.0]
    assert [t["label"] for t in got["tiers"]] == ["TAM", "SAM", "SOM"] and got["tiers"][0]["basis"]
    out = tmp_path / "d.pptx"
    R.render([tam], str(out), carry=False, density="balanced")
    arch = Presentation(str(out)).slides[0]._element.find(f"{PN}cSld").get("name")
    assert "arch:market_sizing" in arch, arch
    monkeypatch.setenv("MH_LIBRARY_PICK", "0")                 # the library off: the same
    assert LP.prefer([tam])[0]["archetype"] == "market_sizing"
    mixed = _funnel(("TAM", "SAM", "SOM"), ("$120B", "EGP 40bn", "$6B"))
    assert LP.prefer([mixed])[0]["archetype"] == "funnel", "values in different units stay a funnel"


@pytest.mark.parametrize("off", ["MH_LIBRARY_CHECK"])
def test_the_check_can_be_turned_off(tmp_path, monkeypatch, off):
    _library(tmp_path, monkeypatch, zz_funnel=_funnel_layout(arrows=True))
    monkeypatch.setenv(off, "0")
    assert LP.prefer([_funnel()])[0]["archetype"] == "library"


def test_us_dollar_units_read_as_money():
    """A live run's market sizing read "56.8 US$bn"."""
    from engines.forge.diagrams.sizing import money
    assert money(56.8, "US$bn", 1) == "US$56.8bn" and money(12.4, "$bn", 1) == "$12.4bn"
    assert money(1900, "EGP bn", 0) == "EGP 1.9tn"


def test_sizing_checks_read_a_market_sizing_diagrams_own_numbers():
    """Live revision (turn 2): a grid with a market sizing part ({"value": 56.8} in "US$bn") was flagged "the bands
    carry no figure", and a repair round was spent on it. The numbers are read with the diagram's unit now, and a
    SOM larger than its SAM is still caught."""
    from engines.forge import sizing as SZ
    part = {"type": "market_sizing", "unit": "US$bn", "form": "bars",
            "tiers": [{"label": "TAM", "value": 56.8, "basis": "MSME credit demand"},
                      {"label": "SAM", "value": 13.7, "basis": "MSME lending market"},
                      {"label": "SOM", "value": 1.1, "basis": "An 8% share of the SAM"}]}
    slide = {"archetype": "grid", "title": "Egypt's SME lending prize is US$1.1bn", "parts": [part]}
    assert [k for k, _ in SZ.tiers_from_slide(slide)] == ["TAM", "SAM", "SOM"]
    assert SZ.slide_checks([slide], True, True) == {}
    part["tiers"][2]["value"] = 20.0
    got = SZ.slide_checks([slide], True, True)
    assert got and "do not nest" in got[1][0]


def test_sizing_bars_are_drawn_to_scale(tmp_path):
    """Live revision: in the bars form US$1.1bn was drawn about as long as US$13.7bn (the label's width was the bar's
    floor). Bars follow the values now; a bar too short for its label has the label beside it."""
    slide = {"archetype": "market_sizing", "title": "Egypt's SME lending prize is US$1.1bn", "unit": "US$bn",
             "form": "bars", "highlight": 2, "source": SRC,
             "tiers": [{"label": "TAM", "value": 56.8, "basis": "MSME credit demand"},
                       {"label": "SAM", "value": 13.7, "basis": "MSME lending market"},
                       {"label": "SOM", "value": 1.1, "basis": "An 8% share of the SAM"}]}
    out = tmp_path / "bars.pptx"
    R.render([slide], str(out), carry=False, density="balanced")
    sh = {s.name: s for s in Presentation(str(out)).slides[0].shapes}
    bars = [sh[k] for k in sorted(sh) if k.startswith("ov_SizingBar")]
    assert len(bars) == 3
    assert abs(bars[1].width / bars[0].width - 13.7 / 56.8) < 0.01
    assert bars[2].width < 0.05 * bars[0].width
    side = [k for k in sh if k.startswith("ov_SizingLabel")]
    assert side and "US$1.1bn" in " ".join(sh[k].text_frame.text for k in side)
