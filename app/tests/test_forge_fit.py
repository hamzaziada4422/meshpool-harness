"""The fit step (engines/forge/fit.py): what the writer could not bring inside a limit is cut in the drawn deck itself,
so a delivered deck has no title over the limit, no text over its box or below the size floor and no boxes on top of
each other. Decks asked for in the app shipped with 96 words where 45 fit, 10pt text where 12pt is the floor and
overlapping text after four rounds of rewrites."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from pptx import Presentation  # noqa: E402
from pptx.util import Inches, Pt  # noqa: E402

from engines.forge import fit as FT  # noqa: E402
from engines.forge.common import load_rules  # noqa: E402
from engines.forge.validate_pptx import validate, _has_verb  # noqa: E402

LONG = ("North revenue reached $120m in 2025 and it is now by a very wide margin the largest and fastest growing "
        "region of the group, ahead of the south, the east and the west combined by a wide margin")
POINT = ("the regional growth plan adds new stores across the north, while the south holds flat because rents rose "
         "sharply in 2025.")


def _deck(path):
    p = Presentation()
    p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
    s = p.slides.add_slide(p.slide_layouts[5])
    s.shapes.title.text = LONG
    tb = s.shapes.add_textbox(Inches(0.6), Inches(1.6), Inches(6), Inches(2.5))
    tb.text_frame.word_wrap = True
    for i in range(9):
        para = tb.text_frame.paragraphs[0] if i == 0 else tb.text_frame.add_paragraph()
        para.text = f"Point {i}: {POINT}"
    low = s.shapes.add_textbox(Inches(0.6), Inches(3.6), Inches(6), Inches(2))
    low.text_frame.word_wrap = True
    low.text_frame.text = "Margins widened by 3 points as freight costs fell and private label reached 28% of sales."
    small = s.shapes.add_textbox(Inches(7.2), Inches(1.6), Inches(5.4), Inches(2))
    small.text_frame.word_wrap = True
    small.text_frame.text = "Detail: " + "small print about the regional plan and its costs " * 6
    for r in small.text_frame.paragraphs[0].runs:
        r.font.size = Pt(9)
    p.save(path)
    return path


def _fit(path, rules, rounds=3):
    done = []
    for _ in range(rounds):
        todo = FT.fixable(validate(str(path), rules, render=False))
        if not todo:
            break
        done += FT.apply(str(path), todo, rules)
    return done


def test_a_slide_over_every_limit_is_cut_to_fit_and_the_cut_text_is_kept(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_FIT_CUT", "1")   # the old cutting, kept behind a flag (0.0.33 default: never cut)
    rules = load_rules()
    deck = _deck(tmp_path / "d.pptx")
    before = FT.fixable(validate(str(deck), rules, render=False))
    assert {f["check"] for f in before} >= {"title_words", "body_words", "font_below_minimum", "overlap"}
    assert _fit(deck, rules)
    assert FT.fixable(validate(str(deck), rules, render=False)) == []
    s = Presentation(str(deck)).slides[0]
    title = s.shapes.title.text_frame.text
    assert len(title.split()) <= 24 and _has_verb(title) and title.startswith("North revenue reached $120m")
    texts = [sh.text_frame.text for sh in s.shapes if sh.has_text_frame and sh.text_frame.text.strip()]
    for t in texts:                                     # no cut ends on a joining word or half a number
        assert t.split()[-1].lower().strip(".,;:") not in FT._TAIL, t
    notes = s.notes_slide.notes_text_frame.text
    assert FT.NOTE_HEAD in notes and "Full title: " + LONG in notes and "Point 8" in notes   # nothing is lost
    sizes = [r.font.size.pt for sh in s.shapes if sh.has_text_frame for p in sh.text_frame.paragraphs
             for r in p.runs if r.font.size is not None]
    assert min(sizes) >= 12


def test_overlapping_boxes_are_pulled_apart(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_FIT_CUT", "1")   # the old cutting, kept behind a flag (0.0.33 default: never cut)
    rules = load_rules()
    p = Presentation()
    p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
    s = p.slides.add_slide(p.slide_layouts[6])
    up = s.shapes.add_textbox(Inches(0.6), Inches(1.5), Inches(6), Inches(2.4))
    up.text_frame.word_wrap = True
    up.text_frame.text = "Revenue grew 12% in 2025 as the north opened 14 stores."
    low = s.shapes.add_textbox(Inches(0.6), Inches(3.2), Inches(6), Inches(1.5))
    low.text_frame.word_wrap = True
    low.text_frame.text = "Costs held flat because freight fell."
    p.save(tmp_path / "o.pptx")
    assert any(f["check"] == "overlap" for f in FT.fixable(validate(str(tmp_path / "o.pptx"), rules, render=False)))
    _fit(tmp_path / "o.pptx", rules)
    res = validate(str(tmp_path / "o.pptx"), rules, render=False)
    assert not [f for f in res["failures"] if f["check"] == "overlap" and f["status"] == "fail"]
    a, b = list(Presentation(str(tmp_path / "o.pptx")).slides[0].shapes)
    assert a.top + a.height < b.top


def test_many_small_boxes_lose_their_small_print_not_their_names(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_FIT_CUT", "1")   # the old cutting, kept behind a flag (0.0.33 default: never cut)
    """An agenda of five sections, each with a name, a number and a line of detail, over its word limit: the details
    go whole instead of every box being cut to three words."""
    rules = load_rules()
    p = Presentation()
    p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
    s = p.slides.add_slide(p.slide_layouts[5])
    s.shapes.title.text = "The plan has five parts"
    for i in range(5):
        y = Inches(1.6 + i * 1.1)
        no = s.shapes.add_textbox(Inches(0.6), y, Inches(0.6), Inches(0.5))
        no.text_frame.text = f"0{i + 1}"
        nm = s.shapes.add_textbox(Inches(1.4), y, Inches(4), Inches(0.5))
        nm.text_frame.text = f"Section {i + 1} results"
        for r in nm.text_frame.paragraphs[0].runs:
            r.font.size = Pt(20)
        dt = s.shapes.add_textbox(Inches(5.6), y, Inches(7), Inches(0.9))
        dt.text_frame.word_wrap = True
        dt.text_frame.text = "What moved the numbers this year, the drivers behind them and what they mean next"
        for r in dt.text_frame.paragraphs[0].runs:
            r.font.size = Pt(12)
    p.save(tmp_path / "a.pptx")
    todo = [{"slide": 1, "rule": "P10", "check": "body_words", "status": "fail", "measured": 110, "limit": 45}]
    FT.apply(str(tmp_path / "a.pptx"), todo, rules)
    texts = [sh.text_frame.text for sh in Presentation(str(tmp_path / "a.pptx")).slides[0].shapes if sh.has_text_frame]
    assert all(f"Section {i} results" in texts for i in range(1, 6)) and all(f"0{i}" in texts for i in range(1, 6))
    assert not any("drivers" in t for t in texts)


def test_cuts_end_at_a_sentence_or_clause():
    t = ("Data and customer ownership must be settled before signing, because the licence and reporting rules are "
         "fixed but the commercial terms are not.")
    assert FT.shorten(t, 12) == "Data and customer ownership must be settled before signing"
    assert FT.shorten(LONG, 15, floor=5) == "North revenue reached $120m in 2025"
    assert FT.shorten("Short enough.", 5) == "Short enough."
    assert FT.shorten("Revenue grew in 2025 to the highest level of the", 9).split()[-1] not in FT._TAIL


def _late_long_title(monkeypatch):
    import test_forge_closeout as CO
    CO._late_step_breaks_slide_2(monkeypatch)


def test_the_build_fits_what_the_writer_left_over_the_limit(tmp_path, monkeypatch):
    """The writer never shortens the title a late step made too long (close-out off): the fit step cuts it in the
    deck; with the fit off it stays as written. The final check says nothing either way: how long a title may be is house
    style, an opinion since 0.0.55, and no fault in the file (before, a long title failed the check)."""
    import test_forge_panel as FP
    from engines.forge import build as B
    from engines.forge.integrity import final_gate
    _late_long_title(monkeypatch)
    monkeypatch.setenv("MH_CLOSEOUT_ROUNDS", "0")
    rules = load_rules()
    rules["repair"]["max_rounds"] = 0
    for on, d in (("1", tmp_path / "on"), ("0", tmp_path / "off")):
        monkeypatch.setenv("MH_FIT", on)
        d.mkdir()
        res = B.build(FP.BRIEF, str(d), slides_wanted=4, client=FP.Stub(FP._signoff), rules=rules, task_id="t", density="balanced")
        deck = Path(res["pptx"]) if isinstance(res, dict) and res.get("pptx") else next(d.rglob("*.pptx"))
        g = final_gate(deck)
        assert not any(("title" in p_ and "words" in p_) for p_ in g.get("problems") or []), g
        titles = [sh.text_frame.text for s in Presentation(str(deck)).slides for sh in s.shapes
                  if sh.has_text_frame and sh.text_frame.text.startswith("North revenue")]
        long_title = any(len(x.split()) > rules["pptx"]["titles"]["max_words"] for x in titles)
        qa = json.loads(next(d.rglob("qa.json")).read_text())
        if on == "1":
            assert not long_title, g
            assert "fit0" in json.dumps(qa)
            notes = " ".join(s.notes_slide.notes_text_frame.text for s in Presentation(str(deck)).slides
                             if s.has_notes_slide)
            assert "Full title: " + "North revenue reached $120m in 2025" in notes
        else:
            assert long_title, g


def test_a_box_is_never_left_as_a_stub(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_FIT_CUT", "1")   # the old cutting, kept behind a flag (0.0.33 default: never cut)
    """Live Edita deck: a card cut three rounds running ended as the single word "The". A box that cannot keep at
    least three words goes, its text to the notes; a title is never cut below six words."""
    rules = load_rules()
    p = Presentation()
    p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
    s = p.slides.add_slide(p.slide_layouts[6])
    s.shapes.add_textbox(Inches(0.6), Inches(0.4), Inches(12), Inches(0.8)).text_frame.text = "Cash covers the plan"
    tb = s.shapes.add_textbox(Inches(1), Inches(3), Inches(4), Inches(1))
    tb.name = "Card4"
    tb.text_frame.text = "The plan is EGP 1.5bn, close to the EGP 1,392.8mn already spent."
    p.save(tmp_path / "s.pptx")
    todo = [{"slide": 1, "rule": "P5", "check": "text_overflow", "status": "fail", "shape": "Card4", "measured": 12,
             "limit": 1}]
    done = FT.apply(str(tmp_path / "s.pptx"), todo, rules)
    assert any("taken off the slide" in d for d in done), done
    sl = Presentation(str(tmp_path / "s.pptx")).slides[0]
    assert [sh.text_frame.text for sh in sl.shapes if sh.has_text_frame] == ["Cash covers the plan"]
    assert "The plan is EGP 1.5bn" in sl.notes_slide.notes_text_frame.text
    assert not FT._clean_cut("The plan is EGP 1.5bn, close to the EGP 1,392.8mn already spent.",
                             "The plan is EGP 1.5bn, close")
    assert FT._clean_cut(LONG, "North revenue reached $120m in 2025")


def _two_boxes(path, long_text, short_text):
    p = Presentation()
    p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
    s = p.slides.add_slide(p.slide_layouts[5])
    s.shapes.title.text = "North leads the group"
    a = s.shapes.add_textbox(Inches(0.6), Inches(1.6), Inches(6), Inches(2))
    a.text_frame.word_wrap = True
    a.text_frame.text = long_text
    b = s.shapes.add_textbox(Inches(0.6), Inches(3.4), Inches(6), Inches(1))
    b.text_frame.word_wrap = True
    b.text_frame.text = short_text
    p.save(path)
    return a.name, b.name


def _notes(path):
    s = Presentation(path).slides[0]
    return s.notes_slide.notes_text_frame.text if s.has_notes_slide else ""


def test_text_that_grows_off_the_slide_is_cut_and_kept_in_the_notes(tmp_path):
    deck = tmp_path / "g.pptx"
    long_text = " ".join(f"Sentence {i} explains the regional plan and what it costs in 2025." for i in range(12))
    name, _ = _two_boxes(deck, long_text, "Margins widened by 3 points.")
    before = len(long_text.split())
    done = FT.apply(str(deck), [{"rule": "P5", "check": "autogrow_off_slide", "status": "fail", "slide": 1,
                                 "shape": name}], load_rules())
    box = next(sh for sh in Presentation(deck).slides[0].shapes if sh.name == name)
    after = len(box.text_frame.text.split())
    assert done and after <= int(before * 0.7) and after > 0
    assert FT.NOTE_HEAD in _notes(deck)


def test_text_that_runs_into_other_text_on_the_page_is_cut_by_a_third(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_FIT_CUT", "1")   # the old cutting, kept behind a flag (0.0.33 default: never cut)
    deck = tmp_path / "c.pptx"
    long_text = ("North revenue reached $120m in 2025, the largest region of the group. Store openings added 14 sites. "
                 "Rents rose sharply in the south, which held flat. Online orders doubled in the second half.")
    short_text = "Margins widened by 3 points."
    name, other = _two_boxes(deck, long_text, short_text)
    msg = "Rendered text collides: 'North revenue reached' x 'Margins widened by'"
    done = FT.apply(str(deck), [{"rule": "P1", "check": "render_collision", "status": "fail", "slide": 1,
                                 "message": msg}], load_rules())
    shapes = {sh.name: sh for sh in Presentation(deck).slides[0].shapes}
    assert done and "ran into other text" in done[0]
    assert len(shapes[name].text_frame.text.split()) <= int(len(long_text.split()) * 0.67) + 1
    assert shapes[other].text_frame.text == short_text                  # the shorter of the two is left alone
    assert FT.NOTE_HEAD in _notes(deck)


def test_the_fit_step_takes_every_failure_it_can_fix_and_only_those():
    kinds = [("P11", "title_words"), ("P11", "title_lines"), ("P10", "body_words"), ("P10", "bullets"),
             ("P5", "text_overflow"), ("P5", "font_below_minimum"), ("P5", "autogrow_off_slide"), ("P8", "overlap"),
             ("P1", "render_collision")]
    res = {"failures": [{"rule": r, "check": c, "status": "fail", "slide": 2} for r, c in kinds]
           + [{"rule": "P13", "check": "source", "status": "fail", "slide": 2},          # a missing source: not cut
              {"rule": "P10", "check": "bullets", "status": "pass", "slide": 2},
              {"rule": "P10", "check": "bullets", "status": "fail", "slide": "deck"}]}
    assert [(f["rule"], f["check"]) for f in FT.fixable(res)] == kinds
    assert FT.fixable(res, skip=lambda i: i == 1) == []                                 # the user's own page
