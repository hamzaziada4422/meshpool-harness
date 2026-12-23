"""A SWOT or 2x2 on a library layout, as a reviewer broke it (swarm item LIBRARY): a takeaway put it on a wheel over its own
words, three points a part sent it back to four columns, and any four blocks under a title with "matrix" became a 2x2."""
import json
import sys
import warnings
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.util import Inches

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore")

from engines.forge import density, libcheck, libcover, quadrants  # noqa: E402
from engines.forge import library_pick as LP  # noqa: E402
from engines.forge.render import render  # noqa: E402

SRC = "Source: company records, 2026"
NAMES = ("Strengths", "Weaknesses", "Opportunities", "Threats")
SHORT = (("Brand known by 84% of shoppers", "310 stores in 12 regions"), ("Margin of 3.1%, peers earn 5.4%", "Two depots are at capacity"),
         ("Own label can reach 35% of sales", "Online orders grew 21%"), ("Discounters open 60 stores a year", "Wages rise 7% in April"))
FULL = (("Brand known by 84% of shoppers in the region", "Loyalty card holds 2.1 million active members", "Leases on 200 stores run past 2032"),
        ("Margin of 3.1% trails the peer average of 5.4%", "Two of five depots are already at capacity", "Online losses reached $14M last year"),
        ("Own label can grow from 22% to 35% of sales", "Click and collect grew 21% in the last year", "Three rivals are closing stores in our towns"),
        ("Discounters open about 60 stores every year", "Wages rise by 7% from April", "A new packaging levy costs $9M a year"))
SAY = "Fix the margin before opening new stores"


@pytest.fixture(autouse=True)
def _default_library(monkeypatch):
    for k in ("MESHPOOL_KB", "MESHPOOL_BUILTIN_KB", "MH_LIBRARY_PICK", "MH_LIBRARY_CHECK"):
        monkeypatch.delenv(k, raising=False)


def _four(title, names, points, **k):
    return {"archetype": "grid", "layout": "quarters", "title": title, "source": SRC,
            "parts": [{"type": "text", "heading": n, "bullets": list(p)} for n, p in zip(names, points)], **k}


def _draw(tmp_path, *slides, density="balanced"):
    out = tmp_path / "t.pptx"
    render(json.loads(json.dumps(slides)), str(out), carry=False, density=density)
    return Presentation(str(out))


def _box(sl, text):
    return next(sh for sh in sl.shapes if sh.has_text_frame and sh.text_frame.text.startswith(text))


@pytest.mark.parametrize("key", ["takeaway", "callout"])
@pytest.mark.parametrize("say", [SAY, {"text": SAY}])
def test_the_so_what_of_a_swot_stands_under_its_full_width_quadrants(tmp_path, key, say):
    prs = _draw(tmp_path, _four("Strong brand, thin margin", NAMES, SHORT, **{key: say}))
    assert LP.CHOSEN, LP.LAST
    sl = prs.slides[0]
    s, w, o, t = (_box(sl, n) for n in NAMES)
    assert s.top == w.top < o.top == t.top
    assert s.left < 0.1 * prs.slide_width and w.left + w.width > 0.9 * prs.slide_width, "the cells do not span the page"
    assert _box(sl, SAY).top >= o.top + o.height, "the takeaway is not under the quadrants"
    assert not [sh.name for sh in sl.shapes if "custGeom" in sh._element.xml], "a drawing lies over the words"


def test_an_arabic_swot_with_a_so_what_is_mirrored_whole(tmp_path):
    names = ("نقاط القوة", "نقاط الضعف", "الفرص", "التهديدات")
    points = (("العلامة معروفة لدى 84%",), ("الهامش 3.1% فقط",), ("المنتجات الخاصة قد تصل إلى 35%",), ("المنافسون يفتحون 60 متجرا",))
    sl = _draw(tmp_path, _four("العلامة قوية لكن الهامش ضعيف", names, points, takeaway="يجب رفع الهامش أولا")).slides[0]
    assert LP.CHOSEN, LP.LAST
    s, w, o, t = (_box(sl, n) for n in names)
    assert s.top == w.top < o.top == t.top and s.left == o.left > w.left == t.left
    assert _box(sl, "يجب").top >= o.top + o.height and not [1 for sh in sl.shapes if "custGeom" in sh._element.xml]


@pytest.mark.parametrize("mode", ["balanced", "present", "read"])
def test_a_long_and_a_short_swot_are_both_quadrants_in_one_size(tmp_path, mode):
    prs = _draw(tmp_path, _four("SWOT of the retailer", NAMES, FULL), _four("SWOT of its rival", NAMES, SHORT),
                _four("SWOT of the retailer now", NAMES, FULL, takeaway=SAY), density=mode)
    assert len(LP.CHOSEN) == 3 and len(set(LP.CHOSEN.values())) == 1, LP.LAST
    top = libcheck.scale()["words"]
    sizes = [{r.font.size.pt for n in NAMES for p in _box(sl, n).text_frame.paragraphs for r in p.runs} for sl in prs.slides]
    assert sizes[0] == sizes[1] == sizes[2] and max(sizes[0]) <= top, sizes


def test_the_rows_of_a_2x2_start_at_the_same_height(tmp_path):
    """The row with one point a cell stood in the middle of its cells under a row that started at the top."""
    sl = _draw(tmp_path, _four("SWOT of the ferry line", NAMES, (*SHORT[:2], SHORT[2][:1], SHORT[3][:1]))).slides[0]
    assert LP.CHOSEN, LP.LAST
    assert len({str(_box(sl, n).text_frame.vertical_anchor) for n in NAMES}) == 1


@pytest.mark.parametrize("title, names", [
    ("The decision matrix favours the Lyon site", ("Cost", "Staff", "Transport", "Risk")),
    ("The skills matrix shows four teams short of people", ("Data", "Security", "Design", "Finance")),
    ("We lead the top quadrant in four regions", ("North", "South", "East", "West")),
    ("Four moves follow from the SWOT", ("Price", "Stores", "Online", "Depots"))])
def test_four_topics_are_not_quadrants_because_the_title_says_matrix(title, names):
    assert LP.units_of(_four(title, names, SHORT))[0] == "text"


@pytest.mark.parametrize("title, names", [
    ("Impact against effort: a 2x2 for the clinic", ("Quick wins", "Big bets", "Fill-ins", "Leave it")),
    ("The effort matrix puts booking first", ("High impact, low effort", "High impact, high effort", "Low impact, low effort", "Low impact, high effort")),
    ("Die Marke ist stark, die Marge schwach", ("Stärken", "Schwächen", "Chancen", "Risiken")),
    ("Where the vineyard stands", ("Strengths", "Opportunities", "Weaknesses", "Threats"))])
def test_crossed_scales_and_a_swot_are_quadrants(title, names):
    assert LP.units_of(_four(title, names, SHORT))[0] == "matrix"


def test_a_swot_needs_each_of_its_four_names():
    assert not quadrants.is_swot(["Strengths", "Strengths of staff", "Opportunities", "Threats"])


def _page(tmp_path, points):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    tb = sl.shapes.add_textbox(Inches(1), Inches(3), Inches(4), Inches(0.5))
    tb.text_frame.text = "Two depots are at capacity"
    fb = sl.shapes.build_freeform(Inches(points[0][0]), Inches(points[0][1]))
    fb.add_line_segments([(Inches(x), Inches(y)) for x, y in points[1:]])
    sh = fb.convert_to_shape()
    sh.fill.solid()
    from pptx.dml.color import RGBColor
    sh.fill.fore_color.rgb = RGBColor(0x1D, 0x5B, 0xD8)
    p = tmp_path / "p.pptx"
    prs.save(str(p))
    return libcheck.measure(str(p))["hidden"]


def test_a_shape_through_a_line_of_words_hides_it_whatever_its_box_is(tmp_path):
    """A ring's segment ran through "Two depots" while its box covered less than half of the words."""
    assert _page(tmp_path, [(1, 1), (1.9, 1), (1.9, 6), (1, 6)]) == 1
    assert _page(tmp_path, [(3.2, 1), (6, 1), (6, 6), (5.6, 6), (5.6, 1.4), (3.2, 1.4)]) == 0      # its box reaches the words, it does not


def test_an_outline_follows_a_flip_and_a_ring_has_a_hole():
    ring = [[(0, 0), (4, 0), (4, 4), (0, 4)], [(1, 1), (3, 1), (3, 3), (1, 3)]]
    assert libcover._in(ring, 0.5, 2) and not libcover._in(ring, 2, 2)


def test_the_word_budget_takes_points_from_the_fullest_part():
    """One quadrant lost two of its three points and the other three kept all of theirs."""
    long = [[f"{w} {k} rises to {i}{j}% of sales across all of the northern regions of the country" for j, w in enumerate(("Margin", "Volume", "Price"))]
            for i, k in enumerate(("first", "second", "third", "fourth"))]
    s = density.condense(_four("SWOT of the group", NAMES, long), "balanced")
    left = [len(p["bullets"]) for p in s["parts"]]
    assert sum(left) < 12 and max(left) - min(left) <= 1, left


def test_a_layout_of_drawn_segments_is_not_mirrored():
    assert LP._freeform("ing_shapes_diagrams_s037_c02")
    assert not LP._freeform("ing_01_thinkcell_template_matrices_swot_analyses_mat_s003")
