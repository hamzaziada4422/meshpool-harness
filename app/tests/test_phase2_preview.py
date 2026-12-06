"""Phase 2, item 4: when a turn makes or changes a deck, the reply area shows the slides (thumbnails the job draws into
its own folder in meshpool's data, never the user's folder) and the checks that ran, with what was not checked said
plainly; the terminal prints one short line. The browser side is in test_phase2_ui.py.

Each test fails on the code before the change. No network, no model, no LibreOffice (the drawing is stubbed)."""
import io
import json
import sys
import threading
import time
from pathlib import Path

import pytest
from PIL import Image
from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("MH_DECK_PREVIEW", raising=False)
    return tmp_path


def _job(tmp_path, chat="20261130-150000-pv"):
    from meshpool_harness.agent import office_jobs as OJ
    proj = tmp_path / "proj"
    proj.mkdir(exist_ok=True)
    deck = proj / "egypt.pptx"
    prs = Presentation()
    for _ in range(2):
        prs.slides.add_slide(prs.slide_layouts[6])
    prs.save(str(deck))
    out = OJ.scratch_root(chat) / f"{time.strftime('%Y%m%d-%H%M%S')}-slides-abcd1234"
    out.mkdir(parents=True)
    j = {"engine": "slides", "out": out, "root": proj, "delivered": [str(deck)], "result": {"ok": True}}
    return j, deck, chat


def _fake_render(calls):
    def render(pptx, out_dir, width_px=1500, pages=None, pdf_path=None):
        calls.append((pptx, out_dir, width_px, list(pages or [])))
        got = []
        for n in pages:
            p = Path(out_dir) / f"slide_{n:02d}.png"
            Image.new("RGB", (64, 36), "white").save(p)
            got.append((n, p))
        (Path(out_dir) / "egypt.pdf").write_bytes(b"%PDF")
        return got
    return render


def test_a_slides_job_draws_its_thumbnails_in_its_own_folder(home, monkeypatch):
    from engines.forge import review as RV
    from meshpool_harness.agent import office_jobs as OJ
    calls = []
    monkeypatch.setattr(RV, "render_pngs", _fake_render(calls))
    j, deck, chat = _job(home)
    got = OJ.previews(j)
    assert got == ["slide_01.png", "slide_02.png"] and calls[0][2] == OJ.PREVIEW_WIDTH and calls[0][3] == [1, 2]
    idx = json.loads((j["out"] / "preview" / "index.json").read_text())
    assert idx["deck"] == str(deck) and idx["slides"] == 2 and idx["images"] == got
    assert not list((j["out"] / "preview").glob("*.pdf")), "the PDF it drew them from is not kept"
    assert sorted(p.name for p in deck.parent.iterdir()) == ["egypt.pptx"], "nothing lands in the user's folder"
    seen = OJ.turn_previews(chat, time.time() - 60)
    assert seen and seen[0]["images"] == [f"{j['out'].name}/preview/slide_01.png", f"{j['out'].name}/preview/slide_02.png"]
    assert OJ.turn_previews(chat, time.time() + 60) == [], "a deck made in an earlier turn is not shown again"
    assert OJ.preview_file(chat, seen[0]["images"][0]).is_file()
    for bad in ("../../meta.json", f"{j['out'].name}/preview/index.json", "/etc/passwd", ""):
        assert OJ.preview_file(chat, bad) is None, bad
    assert OJ.preview_file("another-chat", seen[0]["images"][0]) is None


def test_no_libreoffice_says_so_and_the_switch_turns_it_off(home, monkeypatch):
    from engines.forge import review as RV
    from meshpool_harness.agent import office_jobs as OJ

    def broken(*a, **k):
        raise FileNotFoundError("soffice")
    monkeypatch.setattr(RV, "render_pngs", broken)
    j, _, chat = _job(home)
    assert OJ.previews(j) == []
    got = OJ.turn_previews(chat, 0)[0]
    assert got["images"] == [] and got["why"] == "Slide pictures could not be made on this computer"
    monkeypatch.setenv("MH_DECK_PREVIEW", "0")
    assert OJ.previews(j) == []
    assert OJ.previews(dict(j, engine="sheets")) == []


def test_the_session_shows_the_slides_and_the_checks_after_the_turn(home, monkeypatch):
    from engines.forge import review as RV
    from meshpool_harness import checks as CK
    from meshpool_harness.agent import office_jobs as OJ
    from meshpool_harness.ui import agent_api as A
    monkeypatch.setattr(RV, "render_pngs", _fake_render([]))
    j, deck, chat = _job(home)
    OJ.previews(j)
    run = f"{chat}:1"
    CK.begin(run)
    CK.rules_ran("deck_rules", "design rules", {"P5": "pass", "P8": "pass"})
    CK.not_checked("render", "how the slides look when drawn", "LibreOffice did not start")
    CK.end(run)
    s = A.Session.__new__(A.Session)
    s.id, s.t_turn, s.lock = chat, time.time() - 30, threading.RLock()
    got = []
    s.emit = got.append
    s._deck_preview(run)
    assert len(got) == 1 and got[0]["type"] == "deck_preview", got
    ev = got[0]
    assert ev["deck"] == "egypt.pptx" and ev["slides"] == 2 and len(ev["images"]) == 2
    assert ev["checks"].startswith("Checked") and "Not checked: how the slides look when drawn" in ev["checks"]
    assert ev["not_checked"] and "—" not in ev["checks"]
    got.clear()
    s.t_turn = time.time() + 60
    s._deck_preview(run)
    assert got == [], "a turn that made no deck shows none"


def test_the_terminal_prints_one_short_line(home):
    from meshpool_harness.agent.tui import Terminal
    out, info = io.StringIO(), io.StringIO()
    t = Terminal.__new__(Terminal)
    t.print_mode, t.out, t.info, t._held, t._text_open = True, out, info, None, False
    t._flush_text = lambda: None
    t._write = lambda s_, to=None: (to or out).write(s_)
    from meshpool_harness.agent import tui_render as R
    t.st = R.Style(0)
    t.emit({"type": "deck_preview", "deck": "egypt.pptx", "slides": 1, "images": ["j/preview/slide_01.png"],
            "checks": "Checked the deck. Not checked: how the slides look when drawn (LibreOffice did not start).",
            "not_checked": ["how the slides look when drawn (LibreOffice did not start)"]})
    line = info.getvalue().strip()
    assert line.startswith("Slides: egypt.pptx, 1 slide; 1 preview picture in meshpool's data. Checked the deck.")
    assert line.count("Not checked") == 1 and "\n" not in line and out.getvalue() == ""
