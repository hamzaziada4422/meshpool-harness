"""The library meshpool fetches is meshpool's own, not the client's (swarm item LIBRARY). Its layouts passed as the client's
house style, so agendas lost their page numbers to them and every slide paid for a search. The rest of the suite runs with
that library off and could not see it. And words set apart measured as if they were not: a takeaway lay on the last points."""
import json
import shutil
import sys
import warnings
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore")

from engines.forge import component, kb, libcheck, quadrants, visual_check  # noqa: E402
from engines.forge import library_online as LO  # noqa: E402
from engines.forge import library_pick as LP  # noqa: E402
from tests.test_library_kinds import _blocks_layout, _list_layout, _pillars  # noqa: E402
from tests.test_library_quadrants_0053 import NAMES, SHORT, _box, _draw, _four  # noqa: E402
from tests.test_phase2_library_pick import _library, _process, _process_layout  # noqa: E402

AGENDA = {"archetype": "agenda", "title": "The plan is set out in five parts",
          "sections": [{"no": str(i), "title": t, "detail": f"What the {t.lower()} asks of us"}
                       for i, t in enumerate(("Ambition", "Revenue", "Costs", "Roadmap", "Targets"), 1)]}
RAIL = (("Our maintenance crews keep 97% of trains in service on an average weekday, against 91% for peers",
         "The concession runs to 2041 with a price rise linked to inflation each January",
         "Cash of $420M covers all of the spending planned for the next two years"),
        ("Half of the fleet is older than 25 years and needs a full overhaul before 2029",
         "Ticket machines fail four times as often as those of the neighbouring network",
         "Overtime rose to 14% of all paid hours in the last financial year"),
        ("The new airport branch could bring 9 million extra trips a year from 2028",
         "Shops in 40 stations are let at rents below the market", "A regional pass would move commuters from cars to rail"),
        ("A rival bus operator starts on three of our busiest routes in the spring",
         "Power prices could add $30M to the yearly bill", "The regulator is reviewing fare rises for the whole sector"))
LONG_SAY = "Bring the overhaul forward to 2027 and pay for it from cash, before the airport branch opens and trips rise by 9 million"


@pytest.fixture
def fetched(tmp_path, monkeypatch):
    """The layouts stand in the folder of the fetched library, beside the built-in one; the client has none."""
    monkeypatch.setattr(LO, "refresh_soon", lambda: None)
    _library(tmp_path, monkeypatch, zz_blocks=_blocks_layout(3), zz_list=_list_layout(5), zz_steps=_process_layout())
    mine = kb.location()
    shutil.move(str(mine), str(kb.online_location()))
    monkeypatch.setenv("MH_ONLINE_LIBRARY", "https://example.invalid/library.zip")
    kb.forget()
    assert {o for o, _r in kb.roots()} == {kb.BUILTIN, kb.ONLINE}
    return [it["id"] for it in kb.search(scope="full_slide", limit=2000) if it.get("origin") == kb.ONLINE]


def test_a_fetched_layout_is_not_the_clients(fetched):
    assert fetched and not any(component._own(i) for i in fetched)
    assert libcheck.compare({"archetype": "library", "item": fetched[0], "form": "text"}, _pillars(3), []) == [libcheck.SETTLED]


def test_nothing_is_searched_where_our_page_is_the_better_one(fetched, monkeypatch):
    asked = []
    monkeypatch.setattr(LP, "choose", lambda s, used=None: asked.append(s["title"]))
    slides = [AGENDA, _pillars(3), _process()]
    assert LP.prefer(slides) == slides and not asked


def test_an_agenda_keeps_its_page_numbers(tmp_path, fetched):
    data = json.loads(next((ROOT / "tests/fixtures/deck_library_briefs").glob("04_*/slides.json")).read_text(encoding="utf-8"))
    sl = _draw(tmp_path, *(data if isinstance(data, list) else data["slides"])).slides[2]
    assert 3 not in LP.CHOSEN
    assert {"04", "08"} <= {sh.text_frame.text.strip() for sh in sl.shapes if sh.has_text_frame}


def test_a_swot_still_takes_its_quadrants(tmp_path, fetched):
    _draw(tmp_path, _four("Strong brand, thin margin", NAMES, SHORT))
    assert LP.CHOSEN and LP.CHOSEN[1] not in fetched, LP.LAST


def test_the_clients_own_layout_is_theirs(tmp_path, monkeypatch):
    _library(tmp_path, monkeypatch, zz_blocks=_blocks_layout(3))
    mine = [it["id"] for it in kb.search(scope="full_slide", limit=2000) if it.get("origin") == kb.USER]
    assert mine and all(component._own(i) for i in mine)


@pytest.mark.parametrize("names", [("Internal strengths", "Internal weaknesses", "External opportunities", "External threats"),
                                   ("S: Strengths", "W: Weaknesses", "O: Opportunities", "T: Threats"),
                                   ("Our strengths", "Our weaknesses", "Market opportunities", "Market threats")])
def test_a_swot_is_known_however_its_parts_are_named(names):
    assert quadrants.is_swot(list(names))


@pytest.mark.parametrize("mode", ["read", "balanced", "present"])
def test_a_long_takeaway_is_never_printed_on_a_full_swot(tmp_path, monkeypatch, mode):
    for k in ("MESHPOOL_KB", "MESHPOOL_BUILTIN_KB"):
        monkeypatch.delenv(k, raising=False)
    sl = _draw(tmp_path, _four("The rail operator is well funded but its fleet is old", NAMES, RAIL, takeaway=LONG_SAY), density=mode).slides[0]
    assert not [f for f in visual_check.layout_findings(str(tmp_path / "t.pptx")) if "overlaps" in f]
    assert not [sh.name for sh in sl.shapes if "custGeom" in sh._element.xml], "a ring stands in the middle of the words"
    assert all(_box(sl, n) is not None for n in NAMES)


def _under(tmp_path, gap):
    """Four points in a box, and a line of words that starts just below where they would end with no space between them."""
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    tf = sl.shapes.add_textbox(Inches(1), Inches(1), Inches(5), Inches(1.2)).text_frame
    tf.text = "First point"
    for t in ("Second point", "Third point", "Fourth point"):
        tf.add_paragraph().text = t
    for p in tf.paragraphs:
        p.runs[0].font.size, p.space_before = Pt(14), Pt(gap)
    say = sl.shapes.add_textbox(Inches(1), Inches(2.0), Inches(5), Inches(0.4)).text_frame
    say.text = "The takeaway"
    say.paragraphs[0].runs[0].font.size = Pt(14)
    p = tmp_path / "u.pptx"
    prs.save(str(p))
    return [f for f in visual_check.layout_findings(str(p)) if "overlaps" in f]


def test_the_space_between_points_counts_when_words_are_laid_over_words(tmp_path):
    assert not _under(tmp_path, 0)
    assert _under(tmp_path, 9)
