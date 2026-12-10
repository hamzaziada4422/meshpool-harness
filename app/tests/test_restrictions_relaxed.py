"""Restrictions audit (9 Dec 2026): style limits are off by default, and what is built still opens cleanly."""
import shutil
import subprocess
import zipfile

import pytest

from meshpool_harness.agent.core import Agent


def _agent(asked):
    a = Agent.__new__(Agent)
    a._asked_text = asked
    a.profile = "work"
    a.deck_followup = ""
    return a


def test_new_deck_written_in_code_goes_to_the_engine(monkeypatch):
    # owner, 10 Dec 2026: a one-slider built with python-pptx was "an absolute no"
    code = "from pptx import Presentation\nprs = Presentation()\nprs.slides.add_slide(prs.slide_layouts[6])"
    assert "make_deck" in Agent._slide_by_hand(_agent("make a 5 slide deck on water"), code)
    monkeypatch.setenv("MH_DECK_ENGINE_ONLY", "0")
    assert Agent._slide_by_hand(_agent("make a 5 slide deck on water"), code) == ""


def test_workbook_written_in_code_is_not_refused():
    assert Agent._HANDMADE.search("wb = Workbook()") and not Agent._dcf_by_hand(_agent("dcf of Acme"), "wb = Workbook()")


def test_hand_guard_can_be_turned_back_on(monkeypatch):
    monkeypatch.setenv("MH_HAND_GUARD", "1")
    code = "from pptx import Presentation\nprs = Presentation()\nprs.slides.add_slide(prs.slide_layouts[6])"
    assert "Not run" in Agent._slide_by_hand(_agent("make a 5 slide deck on water"), code)


def test_code_built_files_open_cleanly(tmp_path):
    from openpyxl import Workbook, load_workbook
    from pptx import Presentation
    wb = Workbook(); wb.active["A1"] = 2; wb.active["A2"] = "=A1*3"; wb.save(tmp_path / "m.xlsx")
    prs = Presentation(); prs.slides.add_slide(prs.slide_layouts[5]); prs.save(tmp_path / "d.pptx")
    for f in ("m.xlsx", "d.pptx"):
        assert zipfile.ZipFile(tmp_path / f).testzip() is None
    assert load_workbook(tmp_path / "m.xlsx").active["A2"].value == "=A1*3"
    assert len(Presentation(tmp_path / "d.pptx").slides) == 1
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice:
        r = subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(tmp_path / "o"),
                            str(tmp_path / "d.pptx"), str(tmp_path / "m.xlsx")], capture_output=True, timeout=180)
        assert (tmp_path / "o" / "d.pdf").exists() and (tmp_path / "o" / "m.pdf").exists(), r.stderr


def test_judgement_blockers_do_not_mark_a_deck_not_ready():
    from engines.forge import critics
    q = {"ready": True, "summary": "", "slides": [{"n": 1, "ok": True, "title": "", "problems": [], "codes": []}]}
    soft = critics.gate_add_content(q, {1: ["[read] x", "[restated] y", "[synthesis] z"]})
    assert soft["ready"] is True
    hard = critics.gate_add_content(q, {1: ["[P13] a figure has no source"]})
    assert hard["ready"] is False


def test_graphics_ask_allows_picture_slides():
    from meshpool_harness.office_intent import draws_slide_picture
    cmd = "from PIL import Image, ImageDraw\nImageDraw.Draw(img)\nimg.save('slide1.png')"
    assert not draws_slide_picture(cmd, "make a deck with some graphics and photos")


def test_layout_rework_rounds_default_to_zero():
    import yaml
    from pathlib import Path
    r = yaml.safe_load((Path(__file__).parent.parent / "engines/forge/rules.yaml").read_text())
    assert r["quality"]["gate"]["max_rounds"] == 0


def test_every_route_scans_workbooks_for_errors():
    import inspect
    src = inspect.getsource(Agent)
    assert "MH_XLSX_ERROR_SCAN" in src and "_formula_result_miss(getattr(self, \"_asked_text\"" in src
