import re

from pptx import Presentation

from engines.forge import build as B
from engines.forge import layoutcheck as LC
from engines.forge import template_ends as TE
from engines.forge.render import agenda_sections, render

NAMES = ["Academic events fill rooms while social events draw a quarter of the crowd",
         "The research competition loses half its sign-ups before the final",
         "External partnerships reach 3,500 students, 38 times any internal event",
         "The plan: bigger venues, shorter competition, redesigned socials"]


def _agenda_deck(tmp_path):
    sl = [{"archetype": "cover", "title": "T"}, {"archetype": "agenda", "title": "Agenda", "node": "0.1"}]
    for i, n in enumerate(NAMES):
        sl.append({"archetype": "argument_only", "title": f"Claim {i} drew 93", "section": n, "section_no": str(i + 1),
                   "bullets": ["a b c d e f g h i j k l"]})
    sl[1]["sections"] = agenda_sections(sl)
    out = tmp_path / "a.pptx"
    render(sl, str(out), fix_labels=False, brand={})
    return Presentation(str(out))


def test_agenda_names_are_whole_short_phrases_and_every_row_has_its_page(tmp_path):
    prs = _agenda_deck(tmp_path)
    t = {sh.name: sh.text_frame.text for sh in prs.slides[1].shapes if sh.name.startswith("Agenda") and sh.has_text_frame}
    for i in range(1, 5):
        assert t[f"AgendaName{i}"] and len(t[f"AgendaName{i}"].split()) <= 12
        assert not t[f"AgendaName{i}"].lower().endswith((" half", " one", " and", " the"))
        assert re.fullmatch(r"0\d", t[f"AgendaPage{i}"]), t
    assert t["AgendaName1"] == "Academic events fill rooms"


def test_no_confidentiality_mark_unless_asked(tmp_path):
    prs = _agenda_deck(tmp_path)
    assert all("ov_ChromeConfidential" not in {sh.name for sh in sl.shapes} for sl in prs.slides)
    from engines.forge import chrome as CH
    assert CH.chrome_look("Make a deck, strictly private and confidential") == {"confidential": True}
    assert CH.chrome_look("Make a deck on sales") == {}


def test_the_answer_on_the_agenda_and_cover_is_cut_at_a_clause_not_mid_sentence():
    gt = ("MADS should move the social-event budget to interdisciplinary seminars and industry talks, cap the research competition "
          "at one semester, and test one paired social, because academic events drew 60-93 attendees while social events drew 15-35")
    slides = [{"archetype": "cover", "title": "T?"}, {"archetype": "agenda", "title": "Agenda"}]
    B.carry_answer(slides, gt)
    t = slides[1]["title"]
    assert len(t.split()) <= 24 and not t.rstrip(",.").endswith(("one", "and", "test"))


def test_cover_title_prefers_the_storylines_own_and_never_ends_on_a_joining_word():
    assert TE.cover_words(None, ["x"], "", "MADS 2026: What Worked and What We Change in 2027")[0].startswith("MADS 2026")
    ttl, _ = TE.cover_words(None, ["MADS should shift its social-event budget to academic and industry events, cap the contest"], "", "")
    assert not ttl.lower().endswith((" and", " to", " academic")) and "(" not in ttl
    assert TE.cover_words(None, ["MADS's reach is carried by a few formats (the music seminar at 93, talks at 60"], "", "")[0] == "MADS's reach is carried by a few formats"


def test_two_short_points_with_the_same_figure_are_flagged(tmp_path):
    from pptx.util import Inches
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    s.shapes.add_textbox(Inches(1), Inches(1), Inches(5), Inches(1)).text_frame.text = "Math and Music drew 93"
    s.shapes.add_textbox(Inches(1), Inches(3), Inches(5), Inches(1)).text_frame.text = "Our best internal event drew 93"
    f = LC.repeated_points(prs)
    assert f and "same thing twice" in f[0][1]


def test_office_find_carries_the_deck_workflow_rules():
    from engines.office_kits.route import office_find
    t, _ = office_find("fill the attached client template with this report")
    assert "No text in all caps" in t and "No em dashes" in t and "DECK_WORKFLOW.md" in t
