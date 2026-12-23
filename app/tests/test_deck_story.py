"""DK14, the story of a deck: the plan and the writers are asked for the deck the person described. A wedding, a class, a
training day and a pitch were all planned as a strategy firm's explainer ("How it works", "The evidence", an executive
summary, charts, "Next steps"), a pitch was told not to ask for money, and a thin subject was filled with "a second
angle". No model: a stub records the prompts a build sends and stops the build at the first slide."""
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from engines.forge import brief as BR  # noqa: E402
from engines.forge import build as B  # noqa: E402
from engines.forge import frame as FR  # noqa: E402
from engines.forge import intent as IN  # noqa: E402
from test_slides_resume import Killed, _Client, deck_env  # noqa: E402,F401

WEDDING = ("Make a slideshow for our wedding reception: Leila and Omar. We met in 2016 at a pottery class in Lisbon, moved to "
           "Cairo in 2019, adopted a dog called Biscuit in 2021, and got engaged on Mount Sinai in March 2025. Thank our "
           "parents and the 140 guests who travelled from 11 countries. End with a toast.")
MEMORIAL = ("A slideshow for my grandmother's memorial. Rose Adler, 1934 to 2025, a nurse for 41 years in Leeds, mother of 4. "
            "She grew prize dahlias and sang in the chapel choir.")
CLASS = ("Make a presentation for my year 8 biology class about how photosynthesis works: light reactions, the Calvin cycle and "
         "why leaves are green. Why do plants need light? End with 3 quiz questions.")
TRAINING = ("Training day slides for new warehouse staff on manual handling and forklift safety. Never lift above 25 kg alone; "
            "walk only inside the yellow lines; report near misses within 24 hours. Last year we had 14 incidents.")
PITCH = ("Pitch deck for seed investors for Tidepool, an app that lets coastal towns share flood alerts. 38 towns pay us $400 a "
         "month, up from 9 a year ago; churn is 2% a month. We are raising $2.5m to reach 150 towns by the end of 2027.")
SALES = ("Sales deck for hotel owners: why switch to our linen service. We wash 40 tonnes a day, deliver before 10am, and hotels "
         "save 18% compared with an in-house laundry.")
THIN = "Slides about moving our team meeting from Monday to Tuesday. Monday clashes with the sales call and 5 of 12 people miss it."
BOARD = ("Board paper: should Northwind open a second plant in Poland? A Polish plant costs EUR 60m and saves EUR 11m a year; "
         "extending the German plant costs EUR 35m and saves EUR 4m. Recommend an option and the next steps.")
LIFE = {"wedding": WEDDING, "memorial": MEMORIAL}
ALL = {**LIFE, "class": CLASS, "training": TRAINING, "pitch": PITCH, "sales": SALES, "thin": THIN, "board": BOARD}


class _Planner(_Client):
    """Plans `planned` slides (the count asked for when None), keeps every prompt, and ends the build at the first slide."""

    def __init__(self, planned=None):
        super().__init__()
        self.prompts, self.planned = [], planned

    def chat(self, *, model, messages, **kw):
        sys_, user = messages[0]["content"], messages[1]["content"]
        self.prompts.append((sys_, user))
        if "ONE consulting slide" in sys_ or "ONE slide" in sys_:
            raise Killed("the prompts are all this test reads")
        if self.planned and ("engagement manager" in sys_ or "Storyboard:\n" in user):
            body = [{"node": f"1.{i}", "section": f"Part {i}", "title": f"Reason {i} is that Monday does not work", "archetype": a,
                     "visual": v, "evidence": ["F1"], "dashes": ["5 of 12 miss it (F1)", "Clash with the sales call (F1)"]}
                    for i, (a, v) in enumerate([("executive_summary", "summary"), ("bar_takeaway", "bar chart"),
                                                ("grid", "options vs criteria"), ("closing", "steps")][:self.planned - 1], 1)]
            return {"choices": [{"message": {"content": json.dumps({"slides": [
                {"node": "0", "archetype": "cover", "title": "Team meeting moves to Tuesday"}] + body})}}]}
        return super().chat(model=model, messages=messages, **kw)


def _prompts(env, tmp_path, brief, n, density="read", planned=None):
    c = _Planner(planned)
    with pytest.raises(Killed):
        env.build(brief, str(tmp_path / "out"), n, client=c, task_id="t", density=density)
    return c.prompts


def _story(env, tmp_path, brief, n, density="read"):
    s, u = _prompts(env, tmp_path, brief, n, density)[0]
    return s + "\n" + u


def _frame(brief, n):
    return FR.frame_brief(brief, n, IN.from_rules(brief, FR.kind_of(brief)))


# ------------------------------------------------------------------------------------- 1. the shape fits the occasion
@pytest.mark.parametrize("which", list(LIFE))
def test_a_family_occasion_is_not_framed_as_an_explanation(which):
    beats = " | ".join(_frame(LIFE[which], 7)["skeleton"])
    assert not re.search(r"(?i)how it works|the evidence|executive summary|the context the reader needs", beats), beats


def test_a_class_that_asks_why_is_not_a_diagnosis():
    """ "Why do plants need light?" made a biology class a diagnosis: the symptom sized, the root cause, owners and dates."""
    beats = " | ".join(_frame(CLASS, 8)["skeleton"])
    assert not re.search(r"(?i)symptom|root cause|owners", beats), beats


def test_a_pitch_is_framed_around_what_it_asks_for():
    beats = " | ".join(_frame(PITCH, 9)["skeleton"])
    assert re.search(r"(?i)\bask\b|\brais|funding|investment", beats), beats
    assert re.search(r"(?i)problem|need", beats) and re.search(r"(?i)traction|proof|customers", beats), beats


def test_a_training_day_is_framed_around_what_people_do_afterwards():
    beats = " | ".join(_frame(TRAINING, 8)["skeleton"])
    assert re.search(r"(?i)practi[sc]e|try it|exercise|check", beats), beats
    assert re.search(r"(?i)what to do|what you do|do (?:it|this) (?:at|on)|on the job", beats), beats


@pytest.mark.parametrize("which,n", [(k, 10) for k in ALL])
def test_no_beat_is_there_only_to_fill_the_count(which, n):
    """ "How it works (continued: a second angle with new evidence)", "Further evidence (a new angle, not a repeat)"."""
    pad = [b for b in _frame(ALL[which], n)["skeleton"] if re.search(r"(?i)second angle|new angle|further evidence|continued", b)]
    assert not pad, pad


# --------------------------------------------------------------------------------- 2. the prompts do not fight the request
def test_a_pitch_that_raises_money_is_not_told_to_ask_for_none(tmp_path, deck_env):  # noqa: F811
    text = _story(deck_env, tmp_path, PITCH, 9, "present")
    for wrong in (B.LAST_SLIDE_EXPLAINS, "recommend nothing", "nobody asked for a choice, funding or action",
                  "No decision, recommendation, options or plan"):
        assert wrong not in text, wrong


@pytest.mark.parametrize("which,end", [("wedding", "toast"), ("class", "quiz")])
def test_the_ending_the_request_names_is_the_ending_planned(tmp_path, deck_env, which, end):  # noqa: F811
    sys_ = _prompts(deck_env, tmp_path, ALL[which], 7)[0][0]
    count = next(x for x in sys_.splitlines() if re.match(r"(?:Exactly|At most|Up to) \d+ slides", x))
    assert end in count.lower(), count[:400]


@pytest.mark.parametrize("title", ["Raise a glass to Leila and Omar", "Three questions to check what you learned"])
def test_no_next_steps_slide_is_added_after_the_ending_the_request_names(title):
    brief = WEDDING if "glass" in title else CLASS
    plan = [{"node": "0", "archetype": "cover", "title": "x"}, {"node": "1", "archetype": "grid", "title": "y"},
            {"node": "2", "archetype": "grid", "title": title}]
    assert [x["title"] for x in B._enforce_bookends(plan, B.bookends(brief))][-1] == title


def test_things_to_remember_are_not_headed_next_step(tmp_path, deck_env):  # noqa: F811
    """The closing the planner asked for ("things to remember, as statements, no actions") was drawn under the headings
    "Next step" and "What it involves": the last page of a wedding slideshow."""
    from pptx import Presentation

    class Couple(_Client):
        def chat(self, *, model, messages, **kw):
            sys_, user = messages[0]["content"], messages[1]["content"]
            if model == "main" and "engagement manager" in sys_:
                rows = [("0", "cover", "Leila and Omar"), ("1.1", "bar_takeaway", "Cairo became home in 2019"),
                        ("1.2", "closing", "Leila and Omar found each other over clay")]
                return {"choices": [{"message": {"content": json.dumps({"slides": [
                    {"node": n, "archetype": a, "title": t, "section": "Us", "evidence": []} for n, a, t in rows]})}}]}
            if model == "main" and "This slide: " in user and '"archetype": "closing"' in user.split("This slide: ", 1)[1].split("\n", 1)[0]:
                return {"choices": [{"message": {"content": json.dumps({
                    "node": "1.2", "archetype": "closing", "title": "Leila and Omar found each other over clay", "steps": [
                        {"action": "A class became a life", "detail": "They met in Lisbon in 2016."},
                        {"action": "Every move was made together", "detail": "Cairo came in 2019 and Biscuit in 2021."},
                        {"action": "You all came", "detail": "140 guests travelled from 11 countries."}]})}}]}
            return super().chat(model=model, messages=messages, **kw)
    res = deck_env.build(WEDDING, str(tmp_path / "out"), 3, client=Couple(), task_id="t")
    last = " | ".join(sh.text_frame.text for sh in list(Presentation(res["pptx"]).slides)[-1].shapes if sh.has_text_frame)
    assert "A class became a life" in last, last
    assert "Next step" not in last and "What it involves" not in last, last


def test_a_deck_to_present_is_not_told_that_it_is_read(tmp_path, deck_env):  # noqa: F811
    text = _story(deck_env, tmp_path, CLASS, 8, "present")
    assert "will be PRESENTED live" in text
    assert "Slides are READ, not presented" not in text


def test_the_title_length_is_said_once_and_the_same_way(tmp_path, deck_env):  # noqa: F811
    text = _story(deck_env, tmp_path, BOARD, 8)
    asked = re.findall(r"(?i)\b(1\d\s*(?:to|-)\s*\d+) words", " ".join(re.findall(r"(?i)[^.]*\btitles?\b[^.]*\.[^.]*\.", text)))
    assert not asked, f"beside the checker's own limit of 24 words the planner is also told {asked}"


@pytest.mark.parametrize("which", ["wedding", "memorial", "class"])
def test_a_deck_about_no_business_is_not_given_the_bankers_rules(tmp_path, deck_env, which):  # noqa: F811
    text = _story(deck_env, tmp_path, ALL[which], 7)
    found = [w for w in ("buyback", "EBITDA", "DCF", "Treasury yield", "recommendation has no defensible sizing",
                         "comps and precedents") if w in text]
    assert not found, found


# ----------------------------------------------------------------------------------- 3. what the plan is sent back for
def _plan(rows):
    return [{"archetype": "cover", "title": "x"}] + [
        {"archetype": a, "title": t, "visual": v, "dashes": ["a (F1)", "b (F2)"], "evidence": e} for a, t, v, e in rows]


def test_a_wedding_is_not_sent_back_for_a_summary_and_charts():
    rows = [("grid", "Leila sat down next to Omar", "photo", ["F1"]), ("grid", "Cairo became home", "timeline", ["F2"]),
            ("grid", "Biscuit chose us", "quote", ["F3"]), ("grid", "The sun rose and he asked", "big statement", ["F4"]),
            ("grid", "You came from 11 countries", "map", ["F5"]), ("closing", "To Leila and Omar", "toast", ["F1"])]
    notes = B.story_variety(_plan(rows), WEDDING)
    assert not [m for m in notes if "executive_summary" in m or "chart" in m], notes


def test_a_question_in_a_class_does_not_call_for_a_page_of_options():
    rows = [("executive_summary", "Light builds sugar", "summary", ["F1"]), ("cycle", "Carbon goes round", "cycle", ["F2"]),
            ("grid", "Green light bounces off", "bar chart", ["F3"]), ("grid", "Leaves are thin for a reason", "labelled drawing", ["F4"]),
            ("line_trend", "More light, more sugar", "line chart", ["F5"]), ("closing", "Three questions", "quiz", ["F1"])]
    assert not [m for m in B.story_variety(_plan(rows), CLASS) if "decision" in m]


def test_a_plan_that_proves_one_point_again_and_again_is_sent_back():
    rows = [("executive_summary", "Revenue grew 18% because North opened stores", "summary", ["F1", "F2"]),
            ("bar_takeaway", "North drives growth with 18%", "bar chart", ["F1", "F2"]),
            ("column_trend", "Growth of 18% came from the North", "column chart", ["F1", "F2"]),
            ("waterfall_bridge", "The North explains the 18% growth", "waterfall", ["F1", "F2"]),
            ("benchmark", "South stands still at 2%", "benchmark bars", ["F3"]),
            ("closing", "Open two more stores in the North", "steps", ["F4"])]
    notes = " ".join(B.story_variety(_plan(rows), "Northwind growth"))
    assert re.search(r"(?i)same (?:facts?|evidence|proof|point)", notes), notes or "no notes at all"


def test_a_plan_with_topic_titles_is_sent_back():
    rows = [("executive_summary", "North opened stores and grew", "summary", ["F1"]), ("bar_takeaway", "Regional overview", "bar chart", ["F2"]),
            ("column_trend", "Market context", "column chart", ["F3"]), ("closing", "Open two more stores", "steps", ["F4"])]
    notes = " ".join(B.story_variety(_plan(rows), "Northwind growth"))
    assert "Regional overview" in notes or re.search(r"(?i)title", notes), notes or "no notes at all"


@pytest.mark.parametrize("title", ["Three floor rules separate people from forklifts", "Green light bounces off the leaf",
                                   "Nine of 14 incidents happened in the first month on the job", "Leila sat down next to Omar",
                                   "Coffee crossed the Red Sea in the 15th century"])
def test_a_sentence_about_everyday_things_is_not_called_a_topic_label(title):
    """The verb list is a business one (accrete, divest, reprice): plain sentences were sent back as topic labels."""
    from engines.forge.validate_pptx import _has_verb
    assert _has_verb(title)
    assert not _has_verb("Regional overview")


def test_one_figure_does_not_carry_slide_after_slide():
    """The pitch written to these prompts showed "38 towns" on seven of nine slides, in new words each time: only a line
    that reads 80% the same counts as a repeat. A figure is new proof once; the summary and the closing may recall it."""
    def stats(title, label):
        return {"archetype": "grid", "title": title, "parts": [{"type": "stats", "items": [{"value": "38", "label": label}]}]}
    slides = [{"archetype": "cover", "title": "Tidepool"},
              {"archetype": "executive_summary", "title": "38 towns pay for shared alerts", "points": []},
              stats("Alerts reach all 38 towns on the network", "towns that see each alert"),
              stats("At $400 a month, 38 towns bring in $182,400 a year", "paying customers"),
              stats("One feed replaces 38 separate warnings", "towns sharing one feed"),
              stats("Demand spreads along the coast", "towns today, from 9")]
    hits = B.repeat_checks(slides)
    assert hits and any("38" in m for ms in hits.values() for m in ms), hits
    assert 2 not in hits


# ------------------------------------------------------------------------------------------------- 4. as long as it needs
def test_a_deck_with_no_count_given_may_be_shorter(tmp_path, deck_env):  # noqa: F811
    """The count the app filled in itself is a ceiling: a plan of five good slides is not sent back for seven more."""
    task = BR.complete(THIN)
    seen = _prompts(deck_env, tmp_path, task, BR.slide_count(task), planned=5)
    grow = [m for _, u in seen for m in re.findall(r"plan exactly \d+ slides; you planned \d+: add \d+ slide\(s\)[^\n]*", u)]
    assert not grow, grow


def test_a_count_the_person_gave_is_still_the_count(tmp_path, deck_env):  # noqa: F811
    assert re.search(r"Exactly 6 slides", _story(deck_env, tmp_path, BOARD + " 6 slides.", 6))


@pytest.mark.parametrize("which", ["wedding", "memorial", "thin"])
def test_little_to_say_is_not_filled_in_as_twelve_slides(which):
    assert BR.slide_count(BR.complete(ALL[which])) <= 8


def test_nobody_is_made_the_board_of_a_family_occasion():
    assert "Leadership or board" not in BR.complete("Make a slideshow for our wedding: Leila and Omar. End with a toast.")
    assert "Leadership or board" not in BR.complete(MEMORIAL)


# --------------------------------------------------------------------------------------- 5. each slide has its own proof
def test_each_sentence_of_the_request_is_a_fact_of_its_own():
    """One paragraph was one fact: every slide cited F1, so new proof on a slide could be neither planned nor checked."""
    facts = B.facts_from_brief(WEDDING)
    assert len(facts) >= 2, facts
    assert not any("2016" in f["text"] and "140 guests" in f["text"] for f in facts)


def test_what_the_person_said_without_a_number_is_a_fact_too():
    brief = "Memorial slideshow for my grandmother.\n- Rose Adler, 1934 to 2025\n- A nurse for 41 years\n- Sang in the chapel choir\n- Grew prize dahlias"
    text = " ".join(f["text"] for f in B.facts_from_brief(brief))
    assert "chapel choir" in text and "dahlias" in text, text


# --------------------------------------------------------------------------------------------------- 6. no more words
@pytest.mark.parametrize("which,n,most", [("board", 8, 93_700), ("wedding", 7, 93_800)])
def test_the_plan_costs_no_more_than_a_tenth_above_before(tmp_path, deck_env, which, n, most):  # noqa: F811
    """The planner's prompt was about 85,200 characters at 82657018 for either deck; the guard passes before the fix too."""
    s, u = _prompts(deck_env, tmp_path, ALL[which], n)[0]
    assert len(s) + len(u) <= most


# ------------------------------------------------------------------------------- 7. the finished slides are judged the same way
def _said_page(**k):
    return {"archetype": "grid", "layout": "full", "title": "Cairo became home", "parts": [{"type": "text", "lead": "We moved", "bullets": ["In 2019"]}], **k}


@pytest.mark.parametrize("density", ["read", "present"])
def test_a_wedding_page_is_not_sent_back_for_a_chart_or_more_words(density):
    slides = [_said_page(), {"archetype": "closing", "title": "To Leila and Omar", "steps": [{"action": "Thank you"}]},
              {"archetype": "column_trend", "title": "You came from far", "chart": {"kind": "column", "categories": ["a", "b"],
                                                                                    "series": [{"name": "x", "values": [1, 2]}]}}]
    notes = [m for ms in (B.fill_checks(slides, density, [], more=False), B.variety_checks(slides, charts=False)) for x in ms.values() for m in x]
    assert not [m for m in notes if re.search(r"(?i)chart|thin|detail|evidence|milestone", m)], notes
    assert B.fill_checks(slides, "read", [])                 # a business deck is still asked for its proof


def test_only_what_is_unfinished_goes_back_on_a_deck_with_few_words():
    from engines.forge import occasion as OC
    thin = "[P20] Slide 4: 30% of the body is one empty block. Fill it with substance the slide is missing (more evidence)."
    name = "[P29] Slide 3: the name 'ATP' are in neither the sources nor the request."
    long_ = "[P5] text 'x' does not fit: shorten it by about 4 words"
    assert OC.wanted([thin, name, long_], "teaching") == [long_]
    assert OC.wanted([thin, name, long_], "occasion") == [name, long_]


def test_dates_that_look_back_are_not_a_plan_in_the_past():
    import datetime
    today = datetime.date(2026, 12, 23)
    recall = {"archetype": "closing", "title": "To Leila and Omar", "recalls": True, "steps": [
        {"action": "Mount Sinai", "detail": "One question in March 2025"}]}
    story = _said_page(parts=[{"type": "timeline", "milestones": [{"date": "March 2025", "label": "Engaged"}]}])
    assert B.date_checks([recall, story], today) == {}
    plan = dict(recall, recalls=False, steps=[{"action": "Sign", "timing": "March 2025"}])
    assert "in the past" in B.date_checks([plan], today)[1][0]
    roadmap = dict(story, title="The roadmap starts with the pilot")
    assert "in the past" in B.date_checks([roadmap], today)[1][0]


def test_the_family_is_not_the_source_of_its_own_wedding(tmp_path, deck_env):  # noqa: F811
    _, (sys_, _u) = _prompts(deck_env, tmp_path, WEDDING, 5)[0], _prompts(deck_env, tmp_path / "w", WEDDING, 5)[-1]
    assert "Every data slide has a source" not in sys_ and 'Leave "source" out' in sys_
    from engines.forge import occasion as OC
    slides = [_said_page(source={"text": "Leila and Omar"})]
    assert not OC.names_source(WEDDING) and OC.drop_sources(slides) == 1 and "source" not in slides[0]
    assert OC.names_source("Slides for my class on bees, from the book The Buzz") and OC.names_source("x\n--- log.csv ---\n1")


@pytest.mark.parametrize("brief,who", [(PITCH, "seed investors"), (CLASS, "my year 8 biology class"), (SALES, "hotel owners"),
                                       (TRAINING, "new warehouse staff"), (WEDDING, "the family and their guests")])
def test_the_reader_is_read_from_ordinary_wording(brief, who):
    assert IN.from_rules(brief, FR.kind_of(brief))["reader"] == who
    assert _frame(brief, 7)["audience"] == who


# ------------------------------------------------------------------------------------- 8. which occasion, and which is none
@pytest.mark.parametrize("brief,kind", [
    ("Market study of the wedding venue business in Egypt", "explainer"),
    ("Should we fund a training programme for new staff?", "decision"),
    ("Deck for the board to approve raising $5m", "decision"),
    ("Deck on Autodesk for our investment committee", "decision"),
    ("A deck on the asset class for clients", "explainer"),
    ("Q3 2025 results deck for investors", "results"),
    ("\u0627\u0639\u0645\u0644 \u0639\u0631\u0636\u0627 \u0644\u062d\u0641\u0644 \u0632\u0641\u0627\u0641 \u0633\u0627\u0631\u0629", "occasion"),
    ("\u062f\u0631\u0633 \u0639\u0646 \u0627\u0644\u0628\u0646\u0627\u0621 \u0627\u0644\u0636\u0648\u0626\u064a", "teaching")])
def test_an_occasion_is_told_from_the_business_around_it(brief, kind):
    assert FR.kind_of(brief) == kind


@pytest.mark.parametrize("brief,end", [
    (WEDDING, "a toast"), (CLASS, "3 quiz questions"), (BOARD, ""), ("Results deck. Close with next steps.", ""),
    ("Update for the team. The contract ends with a penalty of 5%.", ""),
    ("\u062f\u0631\u0633 \u0639\u0646 \u0627\u0644\u0645\u0627\u0621. \u0627\u062e\u062a\u0645 \u0628\u062b\u0644\u0627\u062b\u0629 \u0623\u0633\u0626\u0644\u0629",
     "\u062b\u0644\u0627\u062b\u0629 \u0623\u0633\u0626\u0644\u0629")])
def test_the_ending_is_only_one_the_request_names(brief, end):
    from engines.forge import occasion as OC
    assert OC.ending(brief) == end


def test_the_lines_taken_out_of_a_plain_prompt_are_still_in_the_prompts():
    """occasion.without() names lines of the house style, the deck guide and the archetypes: reworded, they would stay in."""
    from engines.forge import occasion as OC
    from engines.forge import writer_rules as WR
    text = "\n\n".join([B.CONSULTING_BASE, B.arch_help("read"), WR.block("read", deck=True), B.SLIDE_SHAPE_BASE])
    assert not [rx for rx in OC._OUT if not re.search(rx, text)]
    assert not [a for a, _ in OC._SWAPS if a not in text] and OC._SOURCE_LINE in text


def test_the_next_deck_gets_the_business_rules_back(tmp_path, deck_env):  # noqa: F811
    _prompts(deck_env, tmp_path / "a", WEDDING, 5)
    text = _story(deck_env, tmp_path / "b", BOARD, 8)
    assert "A money decision shows its economics" in text and "this one is not for business" not in text


@pytest.mark.parametrize("which,n,most", [("board", 8, 83_500), ("wedding", 7, 40_000)])
def test_a_slide_writer_costs_no_more_than_a_tenth_above_before(tmp_path, deck_env, which, n, most):  # noqa: F811
    """About 76,000 characters a slide at 82657018, for either deck."""
    s, u = _prompts(deck_env, tmp_path, ALL[which], n)[-1]
    assert "This slide: " in u and len(s) + len(u) <= most


@pytest.mark.parametrize("words", ["To clay on our hands, a dog on the sofa and all of you around us",
                                   "\u0627\u0644\u0644\u0647\u0645 \u0627\u062c\u0639\u0644 \u0639\u0644\u0645\u0647\u0627 \u0646\u0627\u0641\u0639\u0627"])
def test_a_toast_is_said_large_and_not_numbered(tmp_path, words):
    from pptx import Presentation
    from engines.forge.render import render
    out = tmp_path / "d.pptx"
    render([{"archetype": "cover", "title": "Leila and Omar"}, {"archetype": "grid", "layout": "full", "title": "Please raise your glasses",
                                                                 "parts": [{"type": "quote", "text": words}]}], str(out))
    page = [x for x in Presentation(str(out)).slides[1].shapes if x.has_text_frame]
    sh = [x for x in page if words[:12] in x.text_frame.text]
    assert sh and max(r.font.size.pt for r in sh[0].text_frame.paragraphs[0].runs) >= 24
    assert "1" not in [x.text_frame.text.strip() for x in page]


def test_an_attached_example_of_a_ceiling_is_not_the_request():
    assert BR.ceiling("Deck on tea, up to 8 slides") and BR.ceiling(BR.complete(THIN))
    assert not BR.ceiling("Deck on tea, 8 slides") and not BR.ceiling("Tea, 8 slides\n--- a.txt ---\nup to 9 slides")


def test_a_lesson_keeps_the_cover_title_its_writer_gave():
    from engines.forge import asked as ASK
    story = {"slides": [{"node": "0", "archetype": "cover", "title": "How plants make sugar out of light"},
                        {"node": "1", "archetype": "grid", "title": "A plant makes its own food"}]}
    ASK.cover_plan(story, ASK.wants(CLASS, IN.from_rules(CLASS, "teaching")))
    assert story["slides"][0]["title"] == "How plants make sugar out of light"
