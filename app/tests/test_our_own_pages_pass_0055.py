"""What meshpool's own slide kit draws has no fault by meshpool's own check. A buyout paper made with the kit was sent back
because three right two-line titles "overflow by 1 line": the check did not read the margins the title has from its layout."""
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(APP), str(APP / "defaults" / "skills" / "slides")]

from meshpool_harness import office_finish as OF  # noqa: E402
from meshpool_harness.office_runtime import find_soffice  # noqa: E402

YEARS = ["FY24", "FY25", "FY26", "FY27"]


def _deck(path, **look):
    from deck import Deck
    d = Deck(**look)
    d.cover("Project Alder: investment committee paper", "Alder Software, SEK m, for the deal team")
    p = d.page("Bid up to SEK 2,170m: at SEK 2,350m the base case returns 17.4%, below our 20% target", source="Deal team model")
    top, low = p.body.rows(1, 3)
    p.numbers(top, ("17.4%", "Base IRR at the ask"), ("2.23x", "Money multiple"), ("1.32x", "Downside multiple"))
    a, b = low.cols(3, 2)
    p.line(a, YEARS, {"Base case": [13.8, 15.7, 17.4, 19.1], "Target": [20, 20, 20, 20]}, title="Base IRR by exit multiple, %")
    b, c = b.rows(1, 1)
    p.callout(b, "The base case exits at 14.0x and reaches 20% only at 15.6x, above the 15.9x we pay.", head="Why no at the ask")
    p.table(c, [["Case", "Base", "Downside"], ["Exit multiple", "14.0x", "11.0x"], ["IRR", "17.4%", "5.8%"]], title="Both cases")
    p = d.page("Growth earns SEK 2.5bn of the gain; the lower exit multiple gives back SEK 574m of it", source="Deal team model")
    a, b = p.body.cols(3, 2)
    p.bridge(a, [("Money in", 1693), ("Growth", 2500), ("Exit multiple", -574), ("Debt paid down", 459), ("Proceeds", 4078)], title="Base case, SEK m")
    p.bullets(b, "Entry is 15.9x and exit 14.0x on the same EBITDA", "Debt falls by SEK 459m over five years", head="What it rests on")
    p = d.page("We would pay 21.0x the EBITDA the lender sizes on", source="Seller budget, September 2026")
    a, b = p.body.cols(1, 1)
    p.bars(a, YEARS, {"As reported": [63, 87, 115, 148], "After capitalised development": [45, 62, 83, 112]}, title="EBITDA, SEK m")
    p.steps(b, ("Send the plan", "The email names it, the files do not hold it"), ("Confirm the covenant", "With or without the note"))
    d.save(str(path))


@pytest.mark.skipif(not find_soffice(), reason="LibreOffice draws the pages")
@pytest.mark.parametrize("look", [{}, {"font": "Arial"}, {"paper": "A4"}])
def test_a_deck_of_the_kit_has_no_fault(tmp_path, look):
    _deck(tmp_path / "Alder.pptx", **look)
    r = OF.check_file(tmp_path, "Alder.pptx", render=True, request="Make the committee paper for Alder")
    assert not r.get("error"), r
    assert [x["message"] for x in r["fails"] if OF.proved(x)] == []


def test_a_title_that_really_runs_over_is_still_a_fault(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    _deck(tmp_path / "Alder.pptx")
    prs = Presentation(str(tmp_path / "Alder.pptx"))
    title = prs.slides[1].shapes.title
    title.left, title.top, title.width, title.height = Inches(0.6), Inches(0.45), Inches(4), Inches(0.8)
    prs.save(str(tmp_path / "Alder.pptx"))
    r = OF.check_file(tmp_path, "Alder.pptx", render=False, request="Make the committee paper for Alder")
    assert any("overflows" in x["message"] and OF.proved(x) for x in r["fails"])
