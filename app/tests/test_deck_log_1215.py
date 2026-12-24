"""The owner's Copilot slide chat, 15 Dec 2026: 29 minutes for one slide added to an existing deck.

A continue after a failed turn got no deck tools, "add a slide" with the deck attached was read as a plain edit, the
reply was followed by a list of files "not made" that were never deliverables, a design remark landed in the footnote,
and the review kept sending back the user's own slides."""
from __future__ import annotations

import base64
from pathlib import Path

import pytest

from meshpool_harness.agent.review_loop import other_slides_only
from meshpool_harness.core import deliver as DL
from meshpool_harness.office_intent import adds_slides

ASK = ("update this add a slide showing how meshpool is better than github copilot  and/or copilot\n\n"
       "Attached files (in meshpool's attachments for this chat): ~/Library/Application Support/Meshpool/runs/_uploads/"
       "chat-1/meshpool-deck.pptx")


def test_add_a_slide_to_an_attached_deck_brings_the_deck_tools():
    assert adds_slides(ASK)
    assert adds_slides("add two slides on pricing to board.pptx")
    assert adds_slides("insert a slide about hiring in my deck")
    assert not adds_slides("add a test for the slide parser in parser.py")
    assert not adds_slides("add a chart to slide 3")


def test_a_continue_carries_the_last_real_request_in_the_built_in_agent():
    from meshpool_harness.agent.core import Agent
    a = Agent.__new__(Agent)
    a._user_said = [ASK, "Continue where you left off.", "Continue where you left off."]
    a.messages = []
    assert a._ask_behind("Continue where you left off.") == ASK
    assert a._ask_behind("make it shorter") == "make it shorter"


def test_a_continue_carries_the_last_real_request_in_the_chat_session():
    import threading
    from meshpool_harness.ui.agent_api import Session, RESUME_NEXT
    s = Session.__new__(Session)
    s.lock = threading.RLock()
    s.events = [{"type": "user", "text": ASK}, {"type": "error", "text": "out of credit"},
                {"type": "user", "text": RESUME_NEXT}]
    assert s._ask_behind(RESUME_NEXT) == ASK
    assert s._ask_behind("something new") == "something new"


def test_the_false_missing_file_list_from_the_owners_chat_is_empty(tmp_path):
    (tmp_path / "meshpool-deck.pptx").write_bytes(b"x")
    reply = ("I made the deck and saved it. I read SKILL.md, meshpool-context.md and task.md, wrote request.txt and "
             "request3.txt, saved qa.json and addin-id.txt.\nSaved `=== meshpool-deck.pptx ===` in your folder. "
             "Created ~$meshpool-deck.pptx too.")
    assert DL.claims_missing(reply, tmp_path, [{"name": "meshpool-deck.pptx"}], "add a slide to meshpool-deck.pptx") == []
    # a real deliverable that is not there is still reported
    assert DL.claims_missing("I saved board.pptx in your folder.", tmp_path, [], "make a board deck") == ["board.pptx"]


def test_office_lock_files_are_never_a_deliverable(tmp_path):
    (tmp_path / "~$meshpool-deck.pptx").write_bytes(b"lock")
    good, bad = DL.verified([str(tmp_path / "~$meshpool-deck.pptx")], tmp_path)
    assert good == [] and bad == []
    assert DL._office_temp(".~lock.deck.pptx#") and not DL._office_temp("deck.pptx")


def test_review_findings_on_the_users_own_slides_are_left_out():
    assert other_slides_only("Slide 2's headline overflows its box", {8})
    assert other_slides_only("Slides 1-5 have no alt text", {8})
    assert not other_slides_only("Slides 2 and 8 use a title size other than 24pt", {8})
    assert not other_slides_only("The title is too long", {8})


def test_a_design_remark_never_reaches_the_slide():
    from engines.forge.render import _META_NOTE
    assert _META_NOTE.search("No company logos, colours or brand marks are used on this slide.")
    assert not _META_NOTE.search("For code completion inside GitHub, Copilot is the better tool.")


def test_a_deck_edit_that_would_lose_a_slide_is_not_kept(tmp_path, monkeypatch):
    from pptx import Presentation
    from meshpool_harness.agent import office_mcp_server as O
    deck = tmp_path / "d.pptx"
    prs = Presentation()
    for _ in range(3):
        prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = "Hello"
    prs.save(str(deck))
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    real = Presentation

    def short(path=None):
        p = real(path)
        if path and ".part" in str(path):         # the saved copy reads back one slide short
            lst = p.slides._sldIdLst
            lst.remove(lst[-1])                    # a save that would drop the last slide
        return p
    monkeypatch.setattr("pptx.Presentation", short)
    before = deck.read_bytes()
    fn = getattr(O, "_edit_office_file_impl", None) or getattr(O, "edit_office_file")
    out = fn(path=str(deck), operations=[{"op": "set_notes", "slide": 1, "text": "Sources: x"}])
    text = out[0] if isinstance(out, tuple) else str(out)
    assert "was not kept" in text
    assert deck.read_bytes() == before
    assert len(real(str(deck)).slides) == 3


def test_a_dropped_file_names_the_users_own_path(tmp_path):
    import threading
    from meshpool_harness.ui.agent_api import Session
    own = tmp_path / "mine" / "deck.pptx"
    own.parent.mkdir()
    own.write_bytes(b"PK-deck")
    s = Session.__new__(Session)
    s.lock = threading.RLock()
    s.workdir = str(tmp_path / "chat")
    Path(s.workdir).mkdir()
    s.attachments_dir = lambda: tmp_path / "box"
    out = s._save_files("add a slide", [{"name": "deck.pptx", "data": base64.b64encode(b"PK-deck").decode(),
                                         "orig": str(own)}])
    assert str(own) in out and "do not search" in out
    out2 = s._save_files("add a slide", [{"name": "deck.pptx", "data": base64.b64encode(b"other").decode(),
                                          "orig": str(own)}])
    assert str(own) not in out2                     # not the same file: the path is not passed on


def _stock_theme_deck(path):
    """A deck in PowerPoint's stock theme whose slides are drawn in their own ink, blue and font (like a PDF import)."""
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    for i in range(4):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        tb = s.shapes.add_textbox(Inches(0.6), Inches(0.5), Inches(9), Inches(0.6))
        r = tb.text_frame.paragraphs[0].add_run()
        r.text, r.font.size, r.font.name = f"Title of slide {i + 1} says the point", Pt(24), "Inter"
        r.font.color.rgb = RGBColor(0x05, 0x1C, 0x2C)
        body = s.shapes.add_textbox(Inches(0.6), Inches(2), Inches(6), Inches(2))
        r = body.text_frame.paragraphs[0].add_run()
        r.text, r.font.size, r.font.name = "Body text in the deck's own ink colour and font." * 2, Pt(14), "Inter"
        r.font.color.rgb = RGBColor(0x05, 0x1C, 0x2C)
        box = s.shapes.add_shape(1, Inches(8), Inches(2), Inches(3), Inches(1))
        box.fill.solid()
        box.fill.fore_color.rgb = RGBColor(0x22, 0x51, 0xFF)
        empty = s.shapes.add_textbox(Inches(1), Inches(6), Inches(1), Inches(0.3)).text_frame.paragraphs[0].add_run()
        empty.text, empty.font.name = "", "Times New Roman"
    prs.save(str(path))


def test_a_stock_theme_does_not_win_over_what_the_slides_use(tmp_path):
    from engines.forge import brand as B
    d = tmp_path / "imported.pptx"
    _stock_theme_deck(d)
    prof = B.learn([str(d)], folder=str(tmp_path / "look"))
    assert prof["colors"]["dk1"] == "051C2C"
    assert prof["colors"]["accent1"] == "2251FF"
    assert prof["fonts"] == {"major": "Inter", "minor": "Inter"}


def test_added_slides_get_the_decks_title_size(tmp_path):
    from pptx import Presentation
    from pptx.util import Pt
    from engines.forge.merge import _title_shape, deck_title_pt, match_title_size
    d = tmp_path / "deck.pptx"
    _stock_theme_deck(d)
    prs = Presentation(str(d))
    for r in [r for p in _title_shape(prs.slides[2]).text_frame.paragraphs for r in p.runs]:
        r.font.size = Pt(25)
    prs.save(str(d))
    assert deck_title_pt(str(d)) == 24.0
    assert match_title_size(str(d), [3], 24.0) == 1
    t = _title_shape(Presentation(str(d)).slides[2])
    assert {r.font.size.pt for p in t.text_frame.paragraphs for r in p.runs} == {24.0}


def test_added_slides_carry_the_decks_logo_rule_and_slide_number(tmp_path):
    import io
    from PIL import Image
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge.merge import carry_chrome, insert
    d = tmp_path / "deck.pptx"
    _stock_theme_deck(d)
    prs = Presentation(str(d))
    buf = io.BytesIO()
    Image.new("RGB", (40, 20), (34, 81, 255)).save(buf, "PNG")
    for i, s in enumerate(prs.slides, 1):
        buf.seek(0)
        s.shapes.add_picture(buf, Inches(11.3), Inches(0.3), Inches(1.4), Inches(0.5))       # the logo
        s.shapes.add_connector(1, Inches(0.6), Inches(1.4), Inches(12.7), Inches(1.4))     # the title rule
        s.shapes.add_textbox(Inches(12.5), Inches(7.0), Inches(0.3), Inches(0.2)).text_frame.text = str(i)
    prs.save(str(d))
    eng = Presentation()
    eng.slide_width, eng.slide_height = prs.slide_width, prs.slide_height
    eng.slides.add_slide(eng.slide_layouts[6]).shapes.add_textbox(Inches(1), Inches(2), Inches(5), Inches(1)).text_frame.text = "New"
    eng.save(str(tmp_path / "eng.pptx"))
    insert(str(d), str(tmp_path / "eng.pptx"), str(tmp_path / "out.pptx"), 3)
    assert carry_chrome(str(tmp_path / "out.pptx"), [3]) == 3
    new = Presentation(str(tmp_path / "out.pptx")).slides[2]
    assert any(sh.shape_type == 13 for sh in new.shapes)                     # the picture
    assert any(sh.has_text_frame and sh.text_frame.text == "3" for sh in new.shapes)
    assert carry_chrome(str(tmp_path / "out.pptx"), [3]) == 0                # never twice
    ids = [sh.shape_id for sh in new.shapes]
    assert len(ids) == len(set(ids))


def test_added_slides_are_laid_out_at_the_decks_body_size(tmp_path, monkeypatch):
    """The owner's deck sets its body text at 14pt; the added slide came out at 12pt (the engine's reading scale).
    The engine now builds at the type scale whose body is the deck's."""
    from engines.forge import engine as E
    from engines.forge.merge import deck_body_pt, density_for_body
    d = tmp_path / "deck.pptx"
    _stock_theme_deck(d)
    assert deck_body_pt(str(d)) == 14.0 and density_for_body(14.0) == "balanced"
    assert density_for_body(16) == "present" and density_for_body(12) is None and density_for_body(None) is None
    seen = {}

    class Stop(Exception):
        pass

    def build(*a, **k):
        seen["density"] = k.get("density")
        raise Stop
    monkeypatch.setattr("engines.forge.build.build", build)
    (tmp_path / "w").mkdir()
    for task, want in (("Add one slide on the pilot results", "balanced"),
                       ("Add one slide on the pilot results, density: present", "present")):
        with pytest.raises(Stop):
            E.add_to_deck(task, str(d), workdir=str(tmp_path / "w"), task_id="t")
        assert seen["density"] == want


def test_a_stock_theme_master_is_not_followed_exactly(tmp_path):
    """Following a PDF import's stock master exactly kept its green, black and Arial on the added slide."""
    from engines.forge import brand as B
    d = tmp_path / "imported.pptx"
    _stock_theme_deck(d)
    prof = B.learn([str(d)], folder=str(tmp_path / "look"))
    assert not prof["strict_master"] and B.render_kwargs(prof).get("strict") is not True
    assert B.render_kwargs(prof)["theme"]["accent1"] == "2251FF"


def test_added_titles_take_the_decks_weight(tmp_path):
    from pptx import Presentation
    from engines.forge.merge import _title_shape, deck_title_bold, match_title_size
    d = tmp_path / "deck.pptx"
    _stock_theme_deck(d)
    prs = Presentation(str(d))
    for s in list(prs.slides)[:3]:
        for p in _title_shape(s).text_frame.paragraphs:
            for r in p.runs:
                r.font.bold = False
    for r in [r for p in _title_shape(prs.slides[3]).text_frame.paragraphs for r in p.runs]:
        r.font.bold = True
    prs.save(str(d))
    assert deck_title_bold(str(d)) is False
    assert match_title_size(str(d), [4], 24.0, False) == 1
    assert not any(r.font.bold for p in _title_shape(Presentation(str(d)).slides[3]).text_frame.paragraphs for r in p.runs)


def test_the_engines_own_copy_of_the_logo_goes_when_the_decks_is_carried(tmp_path):
    import io
    from PIL import Image
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge.merge import carry_chrome
    buf = io.BytesIO()
    Image.new("RGB", (40, 20), (34, 81, 255)).save(buf, "PNG")
    d = tmp_path / "deck.pptx"
    _stock_theme_deck(d)
    prs = Presentation(str(d))
    for s in prs.slides:
        s.shapes.add_picture(io.BytesIO(buf.getvalue()), Inches(11.3), Inches(0.3), Inches(1.2), Inches(0.6))
    new = prs.slides.add_slide(prs.slide_layouts[6])               # the engine's slide: its logo at the bottom right
    new.shapes.add_picture(io.BytesIO(buf.getvalue()), Inches(12.2), Inches(7.0), Inches(0.6), Inches(0.3))
    prs.save(str(d))
    assert carry_chrome(str(d), [5]) >= 1
    pics = [sh for sh in Presentation(str(d)).slides[4].shapes if sh.shape_type == 13]
    assert len(pics) == 1 and round(pics[0].left / 914400, 1) == 11.3


def test_a_master_with_no_title_layout_still_takes_an_added_slide():
    """A deck converted from PDF has one master per slide and no layout with a title: adding a slide failed with
    "template has no layout like 'Title Only'"."""
    from pptx import Presentation
    from engines.forge.brand import P, find_layout
    prs = Presentation()
    for lay in prs.slide_masters[0].slide_layouts:
        for ph in list(lay.placeholders):
            if (ph._element.find(f".//{{{P}}}ph").get("type") or "body") in ("title", "ctrTitle"):
                ph._element.getparent().remove(ph._element)
    for name in ("Title Only", "Title Slide"):
        lay = find_layout(prs, name)
        assert prs.slides.add_slide(lay).shapes.title is not None


def test_a_theme_the_slides_never_use_is_not_the_look():
    """A custom theme whose accents appear nowhere on the slides is the converter's or a default, not the brand; a
    theme whose accents the slides use is the brand."""
    from collections import Counter
    from engines.forge.brand import stock_theme
    theme = {"accent1": "7A2E8C", "accent2": "2E8C6A", "accent3": "8C6A2E"}
    assert stock_theme(theme, Counter({"2251FF": 40, "051C2C": 90})) is True
    assert stock_theme(theme, Counter({"7A2E8C": 12, "051C2C": 90})) is False
    assert stock_theme(theme) is False


def test_slides_added_to_a_deck_skip_the_partner_review(tmp_path, monkeypatch):
    """Adding a slide or two must be quick: the partner review does not run on slides added to a deck (MH_REVIEW=1
    still turns it on)."""
    import inspect
    from engines.forge import build as B
    src = inspect.getsource(B.build)
    assert 'elif _review_on(client, rules) and not (insert and os.environ.get("MH_REVIEW", "").strip() != "1"):' in src
