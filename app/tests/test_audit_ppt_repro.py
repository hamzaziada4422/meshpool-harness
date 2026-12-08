"""Failing reproductions for the PowerPoint audit (AUDIT_RESULTS_PPT.md).

These tests describe the behaviour a user should get. They fail on the current tree.
"""
from __future__ import annotations

import shutil
import sys
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore")

XLSX = Path(__file__).resolve().parents[2] / "testkit/dcf_runs/r5/adsk/Autodesk_DCF_Valuation.xlsx"
EMU = 914400


def test_edit_slide_3_is_recognised_as_a_revision():
    """'edit slide 3' is the sentence a non-expert types. The verb 'edit' has to count as a revision.
    ('change' already does; 'edit' does not, so this request never reaches revise_deck.)"""
    from meshpool_harness.office_intent import deck_followup
    assert deck_followup("edit slide 3 of Board.pptx", "Board.pptx")
    assert deck_followup("edit slide 3 of my existing pptx", "Board.pptx")


def test_change_title_on_slide_3_does_not_build_a_new_deck(tmp_path, monkeypatch):
    """A file the user already has is edited on slide 3. It is not briefed as a new 8-slide deck."""
    from pptx import Presentation
    from pptx.util import Inches

    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    board = tmp_path / "Board.pptx"
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    layout = prs.slide_layouts[6] if len(prs.slide_layouts) > 6 else prs.slide_layouts[-1]
    for title in ("Cover", "Results", "Pipeline is behind plan", "Risks", "Ask"):
        sl = prs.slides.add_slide(layout)
        box = sl.shapes.add_textbox(Inches(0.6), Inches(0.4), Inches(12), Inches(1.2))
        box.text_frame.text = title
    prs.save(str(board))
    called = {}

    def fake_build(*args, **kwargs):
        called["slides_wanted"] = args[2] if len(args) > 2 else kwargs.get("slides_wanted")
        called["brief"] = str(args[0])[:240] if args else ""
        out = Path(args[1])
        out.mkdir(parents=True, exist_ok=True)
        shutil.copy(board, out / "deck.pptx")
        return {"pptx": str(out / "deck.pptx"), "calls": 0, "rounds": 0, "rules": {},
                "not_checked": [], "unresolved": {}, "review": None, "panel": {"status": "off"},
                "trace": {"done": True}, "quality": None, "slides": 5, "illustrative": [],
                "illustrative_some": [], "sizing": None, "content_failed": []}

    monkeypatch.setattr("engines.forge.build.build", fake_build)
    from engines.forge.engine import solve
    solve("change the title on slide 3 of Board.pptx to Pipeline slipped two quarters",
          workdir=str(tmp_path / "job"), task_id="audit", client=object(), files=[str(board)])
    assert not called, (
        "slide 3 of the user's deck was not edited; a new deck was briefed instead: "
        + str(called))
    titles = [next((sh.text_frame.text for sh in sl.shapes if sh.has_text_frame), "")
              for sl in Presentation(str(board)).slides]
    assert titles[2] == "Pipeline slipped two quarters"
    assert titles[0] == "Cover" and titles[4] == "Ask"


def test_market_sizing_highlight_by_tier_name_stays_on_the_slide(tmp_path):
    """The writer prompt says highlight is the tier ('SOM'). That slide must show the three values
    and must not run off the page."""
    from engines.forge.render import render
    from pptx import Presentation

    out = tmp_path / "m.pptx"
    render([{
        "archetype": "market_sizing",
        "title": "The reachable market is $420m, about 3% of the $14.2bn total",
        "subtitle": "Workflow software, 2025",
        "tiers": [
            {"label": "TAM", "name": "All manufacturers", "value": 14.2, "basis": "IDC, 2025"},
            {"label": "SAM", "name": "Mid-market", "value": 3.1, "basis": "200 to 2,000 staff"},
            {"label": "SOM", "name": "Reachable in three years", "value": 0.42, "basis": "Named accounts"},
        ],
        "unit": "$bn", "highlight": "SOM",
        "source": {"text": "IDC Workflow Software Tracker, 2025"},
    }], str(out), carry=False, fix_labels=False)
    prs = Presentation(str(out))
    slide_h = prs.slide_height
    off = []
    body = []
    for sh in prs.slides[0].shapes:
        if sh.has_text_frame and sh.name != "Title 1":
            body.append(sh.text_frame.text)
        try:
            if sh.top is not None and sh.top + sh.height > slide_h + 20000:
                off.append((sh.name, round((sh.top + sh.height) / EMU, 2)))
        except Exception:
            pass
    text = "\n".join(body)
    assert not off, f"shapes run off a 7.5in slide: {off}"
    assert "3.1" in text and ("0.42" in text or "420" in text), (
        "TAM/SAM/SOM values were not drawn; body was:\n" + text[:500])


def test_a_growth_claim_that_contradicts_the_series_is_not_drawn(tmp_path):
    """10 to 12 is 20%, not 40%. The false sentence must not be the slide the user gets."""
    from engines.forge.render import render
    from pptx import Presentation

    out = tmp_path / "w.pptx"
    render([{
        "archetype": "column_trend",
        "title": "Revenue grew last year",
        "chart": {"kind": "line", "categories": ["2024", "2025"],
                  "series": [{"name": "Revenue", "values": [10, 12]}], "unit": "$m"},
        "takeaway": {"text": "Revenue grew 40% which is not what the chart shows"},
        "bullets": ["Revenue grew 40% last year even though the series only goes from 10 to 12"],
        "source": {"text": "Accounts"},
    }], str(out), carry=False, fix_labels=False)
    blob = " ".join(sh.text_frame.text for sl in Presentation(str(out)).slides
                    for sh in sl.shapes if sh.has_text_frame)
    assert "40%" not in blob, blob[:400]


def test_deck_ties_does_not_read_the_next_row_as_the_wacc(tmp_path):
    """A correct market-check table (58.8% is the EBITDA margin the market needs; WACC needed is 5.7%)
    must not fail M22 as '58.8% WACC'."""
    from engines.forge.finance_pages import pages_from_workbook
    from engines.forge.render import render
    from engines.valuation import dcf_md

    pages, _ = pages_from_workbook(str(XLSX))
    out = tmp_path / "ties.pptx"
    render(pages, str(out), carry=False, density="read", fix_labels=False)
    res = dcf_md.grade(str(XLSX), deck=str(out))
    item = next(i for i in res["items"] if i["key"] == "deck_ties")
    assert item["status"] != "fail", item["detail"]
    assert "58.8%" not in item["detail"]


def test_soffice_that_exits_zero_without_a_file_does_not_crash_the_dcf_pages(tmp_path, monkeypatch):
    """LibreOffice can print 'source file could not be loaded' and still exit 0. The deck pages
    must fall back to the values saved in the workbook, not raise FileNotFoundError."""
    fake = tmp_path / "soffice"
    fake.write_text("#!/bin/sh\nexit 0\n")
    fake.chmod(0o755)
    monkeypatch.setenv("MH_SOFFICE", str(fake))
    monkeypatch.delenv("MH_ALLOW_SYSTEM_SOFFICE", raising=False)
    import pytest
    from engines.forge.finance_pages import pages_from_workbook
    try:
        pages, _facts = pages_from_workbook(str(XLSX))
    except FileNotFoundError as e:
        pytest.fail("a LibreOffice run that exited 0 and wrote no file crashed the deck pages "
                    f"instead of using the values saved in the workbook: {e}")
    assert pages, "a failed recalculation must still return the pages from the saved values"
