"""Executive summaries and pages of words (swarm item SUMMARY, DK6). The 30 pages in fixtures/summary_text_pages were
drawn and looked at one by one; each test pins a defect a program can see on them. No rule names a page's words."""
import functools
import json
import re
import tempfile
from pathlib import Path

import pytest
from pptx import Presentation

from engines.forge import render as R

PAGES = json.loads((Path(__file__).parent / "fixtures" / "summary_text_pages" / "slides.json").read_text())
CHROME = re.compile(r"Title|TitleRule|Firm|Source|ov_Decision|rtl:mirrored")
IN = 914400


def _draw(spec, density="balanced"):
    with tempfile.TemporaryDirectory() as d:
        out = str(Path(d) / "d.pptx")
        R.render([json.loads(json.dumps(spec))], out, carry=False, density=density)
        return Presentation(out).slides[0]


@functools.lru_cache(maxsize=None)
def page(name):
    return _draw(PAGES[name])


def box(sh):
    return tuple(round((v or 0) / IN, 2) for v in (sh.left, sh.top, sh.width, sh.height))


def body(sl):
    return [sh for sh in sl.shapes if not CHROME.match(sh.name or "")]


def flat(t):
    return re.sub(r"\s+", " ", re.sub(r"\*\*", "", str(t))).strip()


def words(sl):
    """The words on the page (never the speaker notes)."""
    out = []
    for sh in sl.shapes:
        if sh.has_text_frame:
            out.append(sh.text_frame.text)
        elif getattr(sh, "has_table", False) and sh.has_table:
            out += [c.text for r in sh.table.rows for c in r.cells]
    return flat(" ".join(out))


def holding(sl, text):
    """The smallest body shape that carries `text`."""
    hits = [sh for sh in body(sl) if sh.has_text_frame and flat(text) in flat(sh.text_frame.text)]
    assert hits, f"not on the page: {text!r}"
    return min(hits, key=lambda sh: len(sh.text_frame.text))


def size_of(sh, text):
    """The type size of the paragraph that carries `text`."""
    for p in sh.text_frame.paragraphs:
        if flat(text)[:12] in flat(p.text):
            return max(r.font.size.pt for r in p.runs if r.font.size)
    raise AssertionError(f"no paragraph of {sh.name} says {text!r}")


def fill_behind(sl, text):
    """The colour of the filled shape a text stands on, or None on the bare page."""
    x, y, w, h = box(holding(sl, text))
    cx, cy = x + min(w / 2, 0.6), y + h / 2
    got = None
    for sh in body(sl):                                    # drawn later is on top
        bx, by, bw, bh = box(sh)
        if bx <= cx <= bx + bw and by <= cy <= by + bh:
            f = sh._element.spPr.find("{http://schemas.openxmlformats.org/drawingml/2006/main}solidFill") \
                if hasattr(sh._element, "spPr") else None
            if f is not None and len(f):
                got = (f[0].tag.split("}")[1], f[0].get("val"))
    return got


def form(sl, s):
    """What a reader sees as the page's design: how its claims are arranged, and the kinds of mark it is made of."""
    at = [box(holding(sl, p["lead"])) for p in s["points"][:4] if flat(p["lead"]) in words(sl)]
    where = (len({round(b[0], 1) for b in at}) > 1, len({round(b[1], 1) for b in at}) > 1)
    return where, frozenset(re.sub(r"[\d_]+$", "", sh.name) for sh in body(sl))


# ------------------------------------------------------------------ the summary's form follows its content
KINDS = ["sum_decision_figures", "sum_results", "sum_situation", "sum_options", "sum_status", "sum_history",
         "sum_two_sides", "sum_six_points"]


def test_eight_kinds_of_summary_take_at_least_six_forms():
    """A decision, a year's results, a situation, options, a status report, a history, for and against and a list of
    six all came out as the same rows of light cells."""
    forms = {}
    for k in KINDS:
        forms.setdefault(form(page(k), PAGES[k]), []).append(k)
    assert len(forms) >= 6, f"{len(forms)} forms: {sorted(forms.values())}"


@pytest.mark.parametrize("name", [k for k in PAGES if k.startswith("sum_") and k != "sum_same_proof"])
def test_every_point_of_a_summary_is_on_the_page(name):
    """The sixth point went nowhere: not on the page, not in the notes, no remark. Under "Six habits ..." stood five.
    (Whatever the case: a label or a tag that stands as a heading of its own starts with a capital.)"""
    said = words(page(name)).lower()
    lost = [p["lead"] for p in PAGES[name]["points"]
            if not all(w in said for w in flat(p["lead"]).lower().replace(":", " ").replace("(", " ").replace(")", " ").split())]
    assert not lost, lost


def test_the_figures_of_a_summary_are_on_the_page_and_large():
    sl, s = page("sum_results"), PAGES["sum_results"]
    claim = max(size_of(holding(sl, p["lead"]), p["lead"]) for p in s["points"])
    for m in s["metrics"]:
        v = size_of(holding(sl, m["value"]), m["value"])
        assert v >= 28 and v >= 1.3 * claim, f"{m['value']} is {v} pt beside claims of {claim} pt"


def test_a_figure_and_its_label_read_as_one():
    """0.3 in of air between "212,000" and "patients treated": the figure stood on the rule above it."""
    sl = page("sum_results")
    for m in PAGES["sum_results"]["metrics"]:
        v, lb = holding(sl, m["value"]), holding(sl, m["label"])
        if v.shape_id == lb.shape_id:
            continue
        foot = (v.top or 0) / IN + size_of(v, m["value"]) * 1.25 / 72
        lx, ly, lw, lh = box(lb)
        n_lines = max(1, R._need([{"text": m["label"], "size": size_of(lb, m["label"])}], lw))
        top = ly if str(lb.text_frame.vertical_anchor or "").startswith(("TOP", "None")) else ly + (lh - n_lines) / 2
        assert top - foot < 0.2, f"{m['value']}: {top - foot:.2f} in to its label"


def test_figures_that_size_a_decision_are_shown():
    """Three points with two proofs each: all three figures were moved to the notes, with half of the page free."""
    said = words(page("sum_decision_figures"))
    lost = [m["value"] for m in PAGES["sum_decision_figures"]["metrics"] if m["value"] not in said]
    assert not lost, lost


def test_one_new_figure_is_not_dropped_without_a_word():
    """A panel needs two new figures; a single new one vanished, from the page and from the notes."""
    s = json.loads(json.dumps(PAGES["sum_situation"]))
    s["metrics"] = [{"value": "1791", "label": "the oldest map"}, {"value": "22 months", "label": "to finish"},
                    {"value": "2.6B", "label": "pixels to store"}]
    sl = _draw(s)
    notes = sl.notes_slide.notes_text_frame.text if sl.has_notes_slide else ""
    assert "2.6B" in words(sl) + notes


def test_a_single_proof_has_no_bullet_dot():
    sl = page("sum_history")
    for p in PAGES["sum_history"]["points"]:
        sh = holding(sl, p["bullets"][0])
        assert not sh._element.xpath(".//a:buChar"), f"a dot before a single line: {p['bullets'][0]!r}"


def test_a_proof_says_what_its_claim_does_not():
    """Claim and proof side by side in the same words: what the proof adds is its figures."""
    sl = page("sum_same_proof")
    for p, fig in zip(PAGES["sum_same_proof"]["points"], ("9%", "12%", "7%")):
        assert fig in words(sl)
        claim = flat(p["lead"])
        texts = [flat(sh.text_frame.text) for sh in body(sl) if sh.has_text_frame and fig in sh.text_frame.text]
        assert not any(claim not in t and R.repeats(t, claim) for t in texts), texts


def test_a_shortened_proof_keeps_its_comparison():
    """ "Average use is 58%, against 80% in the best region" was cut to "Average use is 58%": the point was the gap."""
    said = words(page("sum_dense"))
    assert "58%" not in said or "80%" in said


def test_two_points_use_the_page():
    """For and against: the page stopped at two thirds, with nothing under it."""
    foot = max(b[1] + b[3] for b in map(box, body(page("sum_two_sides"))))
    assert foot >= R.BODY_B - 0.9, foot


def test_short_points_have_no_rules_that_start_mid_page():
    """Claims without proof: the hairlines kept the proof column's left edge and hung in the air."""
    sl = page("sum_short")
    left = min(box(holding(sl, p["lead"]))[0] for p in PAGES["sum_short"]["points"])
    rules = [box(sh) for sh in body(sl) if (sh.height or 0) < 0.03 * IN and (sh.width or 0) > 2 * IN]
    assert not [b for b in rules if b[0] > left + 0.3 and b[0] + b[2] > R.RIGHT - 0.1], rules


def test_the_recommended_option_stands_out():
    sl, s = page("sum_options"), PAGES["sum_options"]
    a, b, c = (fill_behind(sl, p["lead"].split(" (")[0]) for p in s["points"])
    assert a == c and a != b, (a, b, c)


def test_a_status_report_shows_each_status():
    """points[].status was ignored. A status is a mark and a word, never a colour alone."""
    marks = [sh for sh in body(page("sum_status")) if "Status" in (sh.name or "")]
    assert len(marks) >= 4, "no status mark"
    assert len({sh.text_frame.text.strip() for sh in marks if sh.has_text_frame and sh.text_frame.text.strip()}) == 3


def test_a_mirrored_summary_keeps_its_numbers_off_the_edge():
    """Arabic: the box was mirrored, its inset was not, so 01 touched the edge of its cell."""
    for sh in page("sum_ar").shapes:
        if (sh.name or "").startswith("role_numeral"):
            assert sh.text_frame.margin_right >= 0.1 * IN, (sh.name, sh.text_frame.margin_right)


# ------------------------------------------------------------------ statement and quote
@pytest.mark.parametrize("name", ["statement", "statement_blocks"])
def test_a_big_statement_is_big(name):
    """One sentence stood at 20 pt in a 3.5 in column of a 12 in box, with a "1" beside it."""
    sl, s = page(name), PAGES[name]
    text = (s.get("parts") or s["blocks"])[0]["text"]
    sh = holding(sl, text[:20])
    assert size_of(sh, text) >= 28
    assert box(sh)[2] >= 0.6 * R.CW
    assert not [b.name for b in body(sl) if (b.name or "").startswith("ov_Badge")], "a number on the only point"


QUOTES = ["quote_short", "quote_long", "quote_beside_text", "quote_ar"]


@pytest.mark.parametrize("name", QUOTES)
def test_a_quote_keeps_who_said_it(name):
    """The attribution was lost on every page of words: not on the page, not in the notes."""
    q = PAGES[name]["parts"][0]
    said = words(page(name))
    assert flat(q["text"]) in said and flat(q["attribution"]) in said


@pytest.mark.parametrize("name", QUOTES)
def test_a_quote_looks_like_a_quote(name):
    sl, q = page(name), PAGES[name]["parts"][0]
    assert re.search("[“”«»]", words(sl)), "no quotation mark"
    assert not [b.name for b in body(sl) if re.match(r"ov_(Badge|Icon)", b.name or "")], "a number or icon on a quote"
    if len(PAGES[name]["parts"]) == 1:
        sh = holding(sl, q["text"])
        assert box(sh)[2] >= 0.6 * R.CW
        assert size_of(sh, q["text"]) >= (28 if len(q["text"].split()) <= 20 else 22)


# ------------------------------------------------------------------ comparison, before and after
@pytest.mark.parametrize("name", ["comparison_two", "before_after_text"])
def test_two_sides_are_not_numbered(name):
    """ "01 Renting", "02 Buying": a number says there is an order."""
    assert not [sh.text_frame.text for sh in body(page(name))
                if sh.has_text_frame and re.match(r"0?[12]\b", sh.text_frame.text.strip())]


def test_after_looks_different_from_before():
    sl = page("before_after_text")
    assert fill_behind(sl, "Before") != fill_behind(sl, "After")


def test_every_row_of_a_before_and_after_is_shown():
    """Eight rows under "Eight things changed": six were drawn, two went nowhere."""
    said = words(page("before_after_many"))
    lost = [r["label"] for r in PAGES["before_after_many"]["parts"][0]["rows"] if r["label"] not in said]
    assert not lost, lost


def test_the_heads_of_a_before_and_after_are_not_its_smallest_words():
    sl = page("before_after")
    head, row = holding(sl, "Before"), holding(sl, "By phone, 9 to 5")
    assert size_of(head, "Before") >= size_of(row, "By phone, 9 to 5")


def test_the_arrow_of_a_mirrored_before_and_after_points_to_after():
    """Arabic reads right to left; the typed arrow still pointed right, from after to before."""
    assert "\u2192" not in words(page("before_after_ar"))


# ------------------------------------------------------------------ question and answer
@pytest.mark.parametrize("name", ["qa_four", "qa_seven"])
def test_every_question_and_its_answer_is_on_the_page(name):
    """Every page of words was cut to three blocks: the fourth question went to the notes without its answer."""
    said = words(page(name))
    lost = [b["text"] for b in PAGES[name]["blocks"]
            if flat(b["text"]) not in said or not all(flat(a) in said for a in b["bullets"])]
    assert not lost, lost


# ------------------------------------------------------------------ process with detail
def test_a_process_names_who_does_each_step():
    """steps[].owner was ignored: not drawn, not in the notes."""
    said = words(page("process_detail"))
    lost = sorted({st["owner"] for st in PAGES["process_detail"]["parts"][0]["steps"] if st["owner"] not in said})
    assert not lost, lost


def test_every_step_of_a_process_is_on_the_page():
    """Under "Bread takes eight steps" stood six; the notes kept the other two's text without their names."""
    said = words(page("process_eight"))
    lost = [st["title"] for st in PAGES["process_eight"]["parts"][0]["steps"] if flat(st["text"]) not in said]
    assert not lost, lost


# ------------------------------------------------------------------ the writer can ask for them
def test_the_writer_can_ask_for_a_statement_and_for_questions():
    from engines.forge import build as B, parts as P
    for part in ({"type": "statement", "text": "Most of the delay is waiting, not work."},
                 {"type": "qa", "items": [{"q": "When do we move?", "a": "The weekend of 14 March."},
                                          {"q": "Is there parking?", "a": "60 spaces."}]}):
        assert P.part_errors(part, 1) == []
        assert re.search(rf"\b{part['type']} {{", B._ARCH), f"the prompt never offers {part['type']}"


# ------------------------------------------------------------------ how the form is chosen, and what does not fit
def one(s, **k):
    """The page of one slide that is not in the fixture, and what the drawing said."""
    with tempfile.TemporaryDirectory() as d:
        out = R.render([json.loads(json.dumps(s))], f"{d}/p.pptx", carry=False, **k)
        return Presentation(f"{d}/p.pptx").slides[0], out


def summary(points, title="The bakery should open on Sundays", **k):
    return {"archetype": "executive_summary", "title": title, "points": points, **k}


def test_a_summary_of_ten_points_says_what_it_left_out():
    pts = [{"lead": f"Reason {w} holds in every shop", "bullets": ["Seen in all nine"]} for w in "one two three four five six seven eight nine ten".split()]
    sl, out = one(summary(pts))
    said, notes = words(sl), sl.notes_slide.notes_text_frame.text
    assert "Reason eight" in said and "Reason nine" not in said
    assert "Reason nine" in notes and "Reason ten" in notes


def test_the_decision_names_the_recommended_option():
    from engines.forge import summary_forms as SF
    s = summary([{"lead": "Option A: stay closed"}, {"lead": "Option B: open until noon"}], decision="Decision today: take option B from May.")
    assert [bool(p["chosen"]) for p in SF.points(s)] == [False, True]


def test_a_word_for_a_colour_says_what_it_means():
    from engines.forge import summary_forms as SF
    assert SF.status_of({"lead": "Oven", "status": "Amber"}) == ("watch", "At risk")
    assert SF.status_of({"lead": "Oven", "status": "delayed"}) == ("bad", "Delayed")
    assert SF.status_of({"lead": "Oven", "status": "lovely"}) == ("own", "Lovely")      # its own word, in a mark of no side
    assert SF.status_of({"lead": "Oven", "status": "\U0001f534 Late"}) == ("bad", "Late")
    assert SF.status_of({"lead": "Oven", "status": " "}) is None and SF.status_of({"lead": "Oven", "status": "n/a"}) is None


def test_the_same_title_with_a_new_figure_keeps_its_form():
    from engines.forge import summary_forms as SF
    pts = [{"lead": f"Point {w}", "bullets": ["A short proof"]} for w in ("one", "two", "three")]
    def forms(title):
        s = summary(pts, title)
        return SF.kinds(s, SF.points(s), "", [])
    assert forms("Sales grew 9% in spring") == forms("Sales grew 11% in spring")
    titles = ("Open on Sundays", "Close two depots", "Lease the vans", "Move the archive", "Plant more trees", "Hire six nurses")
    assert len({forms(t)[0] for t in titles}) >= 2


@pytest.mark.parametrize("points", [[], [None, "", {}], ["One line only"], [{"lead": None, "bullets": ["x"]}], [{"lead": "A: b"}, 7]])
def test_odd_points_still_give_a_page(points):
    sl, _out = one(summary(points))
    assert "Sundays" in words(sl)


@pytest.mark.parametrize("density", ["read", "balanced", "present"])
def test_a_quote_is_never_shortened(density):
    said = PAGES["quote_long"]["parts"][0]["text"]
    sl, _out = one(PAGES["quote_long"], density=density)
    assert flat(said) in words(sl)


def test_a_question_beside_a_chart_keeps_its_answer():
    s = {"archetype": "grid", "title": "Most members pay the full fee", "layout": "main_side", "parts": [
        {"type": "chart", "heading": "Members", "chart": {"kind": "column", "categories": ["Full", "Half", "Free"], "series": [{"name": "Members", "values": [42, 19, 6]}]}},
        {"type": "qa", "items": [{"q": "When does it start?", "a": "On 1 September."}, {"q": "Is there help?", "a": "The office answers until six."}]}]}
    said = words(one(s)[0])
    assert all(w in said for w in ("When does it start?", "On 1 September.", "Is there help?", "The office answers until six."))


def test_two_heads_that_are_not_a_before_and_an_after_have_no_arrow():
    from engines.forge import text_pages as TP
    assert TP.is_change("Before", "After") and TP.is_change("2022", "2025") and TP.is_change("Today", "From 2027") and TP.is_change("قبل", "بعد")
    assert not TP.is_change("Renting", "Buying") and not TP.is_change("2025", "2022") and not TP.is_change("Fromagerie", "Bakery")


def test_lines_leave_a_long_list_from_its_end():
    """The longest line went first, wherever it stood: "Average use is 58%, against 80% in the best region"."""
    said = words(page("sum_dense"))
    assert all(p["bullets"][0].split(",")[0] in said for p in PAGES["sum_dense"]["points"])


def test_a_question_left_out_goes_to_the_notes_with_its_answer():
    s = {"archetype": "argument_only", "title": "Ten things new tenants ask", "blocks": [
        {"text": f"Who looks after the {w}?", "bullets": [f"The caretaker looks after the {w}, and is in from eight in the morning to four in the afternoon on every working day."]}
        for w in "roof lift bins garden boiler keys gate bikes post cellar".split()]}
    sl, _out = one(s)
    said, notes = words(sl), flat(sl.notes_slide.notes_text_frame.text)
    assert all(f"The caretaker looks after the {w}, and is in from eight in the morning to four in the afternoon on every working day." in said
               for w in ("roof", "bikes"))
    assert "Who looks after the cellar? The caretaker looks after the cellar" in notes


def test_one_statement_is_said_whole_when_the_deck_is_presented():
    said = "You do not need to know the answer. You need to know who to ask, and to ask within the hour."
    sl, _out = one({"archetype": "argument_only", "title": "What this training is about", "blocks": [{"text": said}]}, density="present")
    assert said in words(sl)


def test_an_arabic_line_is_not_narrowed_to_a_width_another_face_breaks():
    """The face Arabic is set in is up to a fifth wider than the one measured: a claim narrowed to its measured line took a
    third line and ran into the rule under it."""
    from engines.forge import last_line as LAST
    words_ = [(w, 0.8, 0.1) for w in ("\u0627\u0644\u062e\u064a\u0627\u0631", "\u0628", "\u0627\u0633\u062a\u0626\u062c\u0627\u0631", "\u0637\u0627\u0628\u0642\u064a\u0646")]
    give = LAST._give([(words_, 0.0)], 3.0, False)
    tall = lambda room: max(len(LAST._lines(words_, room * e)) for e in (1.0, 0.82))      # noqa: E731
    assert give is None or tall(3.0 - give) <= tall(3.0)


def test_a_page_of_four_words_is_not_dressed_up_as_a_statement():
    sl, _out = one({"archetype": "argument_only", "title": "Fee rate fell from 38 bp to 36 bp", "blocks": [{"text": "36 bp in 2025"}]})
    assert not any(sh.name.startswith("ov_StatementField") for sh in sl.shapes)
    sl, _out = one({"archetype": "argument_only", "title": "What we ask of you", "blocks": [{"text": "Say no more often."}]})
    assert any(sh.name.startswith("ov_StatementField") for sh in sl.shapes)


def test_a_share_is_shown_with_the_figure_it_is_a_share_of():
    from engines.forge import summary_forms as SF
    s = {"metrics": [{"value": "$43M", "label": "saved a year"}, {"value": "2.6%", "label": "of sales"}, {"value": "$21M", "label": "one-time cost"}]}
    pts = [{"lead": "Six categories hold $43M of savings", "bullets": ["$21M of one-time cost"]}]
    assert [m["value"] for m in SF.fresh(s, pts)] == ["$43M", "2.6%"]
    s["metrics"][1]["label"] = "average margin"
    assert [m["value"] for m in SF.fresh(s, pts)] == ["2.6%"]


# ------------------------------------------------------------------ nothing the writer gave is lost without a word
def P(lead, *proofs, **k):
    return {"lead": lead, "bullets": list(proofs), **k}


def everywhere(sl):
    """Page and speaker notes."""
    return words(sl), flat(sl.notes_slide.notes_text_frame.text) if sl.has_notes_slide else ""


def test_a_proof_is_cut_only_when_its_claim_says_all_that_goes():
    from engines.forge import summary_forms as SF
    for proof, claim in (("Churn fell from 9% to 4% in the north region against 12% nationally", "Churn fell in the north region"),
                         ("Late deliveries halved from 840 to 420 this year in 3 depots", "Late deliveries halved this year"),
                         ("Customers wait 14 days too long for a refund at 3 sites", "Customers wait too long for a refund"),
                         ("Rents rose after the new tram line in every district, by 6%", "Rents rose in every district"),
                         ("Rents did not rise in every district, by 6%", "Rents rise in every district"),
                         ("Rents rose in every district but the harbour", "Rents rose in every district")):
        assert SF.adds(proof, claim) == proof
    assert SF.adds("Tea sales grew faster than coffee sales in spring, at 9% against 4%", "Tea sales grew faster than coffee in spring") == "At 9% against 4%"
    assert SF.adds("Churn fell in the north region", "Churn fell in the north region") == ""


def test_every_figure_of_a_proof_reaches_the_page():
    pts = [P("Churn fell in the north region", "Churn fell from 9% to 4% in the north region against 12% nationally"),
           P("Late deliveries halved this year", "Late deliveries halved from 840 to 420 this year in 3 depots"),
           P("Customers wait too long for a refund", "Customers wait 14 days too long for a refund at 3 sites")]
    said = words(one(summary(pts, "Service got better where the new depots opened"))[0])
    assert all(f in said for f in ("9%", "4%", "12%", "840", "420", "3 depots", "14 days", "3 sites"))


@pytest.mark.parametrize("ask, want", [
    ("Decision today: reject option A and fund a study of the other two", None), ("Decision today: rule out option C", None),
    ("Decision today: drop Option A.", None), ("Decision today: choose any but option B", None), ("Do not approve option A", None),
    ("Decide whether to fund option C", None), ("Approve option A or B", None), ("Approve closing option A", None),
    ("Approve $2.4M for option B by June", "B"), ("Decision: option B", "B"), ("Reject option A and choose option B", "B"),
    ("The board is asked to approve option C", "C"), ("Back option C, not option A", "C")])
def test_only_the_option_the_decision_takes_is_recommended(ask, want):
    from engines.forge import summary_forms as SF
    pts = [P("Option A: Stay in the old building"), P("Option B: Move to the school hall"), P("Option C: Build new on Mill Road")]
    got = [p["label"][-1] for p in SF.points(summary(pts, decision=ask)) if p["chosen"]]
    assert got == ([want] if want else [])


def test_an_option_the_board_is_to_reject_looks_like_the_others():
    pts = [P("Option A: Stay in the old building", "Repairs cost $4.1M"), P("Option B: Move to the school hall", "Rent is $90K a year"),
           P("Option C: Build new on Mill Road", "It opens in 2029")]
    sl, _out = one(summary(pts, "The library should not stay where it is", decision="Decision today: reject option A and study the other two"))
    assert "Recommended" not in words(sl)
    assert len({fill_behind(sl, w) for w in ("Stay in the", "Move to", "Build new")}) == 1


STATES = [["In progress", "On track", "On hold", "Done", "At risk"], ["In progress", "In progress", "On hold", "Overdue"],
          ["With the city council", "Not yet started", "Cancelled"], ["On track", None, None, "Paused by the supplier in May", None]]


@pytest.mark.parametrize("states", STATES)
def test_every_status_is_on_the_page_in_its_own_words(states):
    names = ("Building works", "Staff rota", "IT network", "Patient transfer", "Pharmacy licence")
    sl, _out = one(summary([P(nm, "One line of proof", **({"status": st} if st else {})) for nm, st in zip(names, states)], "The hospital moves in June"))
    said = words(sl).lower()
    assert all(st.lower() in said for st in states if st), said


def test_an_arabic_status_that_is_not_known_is_shown():
    pts = [P("\u0627\u0644\u0628\u0646\u0627\u0621", "\u0633\u062a\u0629 \u0623\u062c\u0646\u062d\u0629", status="\u0642\u064a\u062f \u0627\u0644\u062a\u0646\u0641\u064a\u0630"),
           P("\u0627\u0644\u062a\u0648\u0638\u064a\u0641", "410", status="\u0645\u0643\u062a\u0645\u0644"), P("\u0627\u0644\u0646\u0642\u0644", "2", status="\u0645\u062a\u0623\u062e\u0631")]
    sl, _out = one(summary(pts, "\u0627\u0644\u0645\u0634\u0631\u0648\u0639 \u064a\u0633\u064a\u0631"))
    assert len([sh for sh in body(sl) if "Status" in sh.name]) == 3 and "\u0642\u064a\u062f \u0627\u0644\u062a\u0646\u0641\u064a\u0630" in words(sl)


def test_a_status_as_long_as_a_sentence_is_a_line_of_its_row():
    long = "Waiting for the regulator to answer our second letter"
    sl, _out = one(summary([P("Licence", "Filed in May", status=long), P("Works", "Six wards painted", status="On track"), P("Rota", "410 of 520", status="Done")]))
    assert long in words(sl)
    assert sorted(sh.text_frame.text for sh in body(sl) if "Status" in sh.name) == ["Done", "On track", "Waiting"]      # its first word is the mark


PORT = [P("1869: The canal opened and ships stopped here for coal", "486 ships in the first year"), P("1956: The canal was nationalised", "The port worked again in five months"),
        P("1975: It opened again after eight years closed"), P("2004: A container terminal", "2.5 million boxes a year by 2009", "The first private operator"),
        P("2015: A second lane of 35 km", "It took one year"), P("2021: The Ever Given blocked it for six days", "Trade of $9.6B a day waited")]


@pytest.mark.parametrize("pts", [PORT, PORT + [P("2023: A record year", "26,434 ships", "$10.3B in fees"), P("2025: Traffic halves", "Ships go round the Cape", "Fees of $4B")]])
def test_six_to_eight_dates_with_two_proofs_are_still_a_history(pts):
    sl, _out = one(summary(pts, "How the port grew in 150 years"))
    assert len([sh for sh in body(sl) if sh.name.startswith("ov_HistoryDot")]) == len(pts)
    said = words(sl)
    assert all(b in said for p in pts for b in p["bullets"])
    assert max(sum(box(sh)[1::2]) for sh in body(sl)) <= R.BODY_B + 0.01


def test_the_cells_of_numbered_rows_are_one_set():
    """The last cell ended on its own second line, and a claim without a proof had no cell."""
    pts = [P("The canal opened and ships stopped here for coal", "486 ships in the first year"), P("It opened again after eight years closed"),
           P("A container terminal", "2.5 million boxes a year by 2009", "The first private operator"), P("A second lane of 35 km was dug beside the first one", "It took one year"),
           P("A ship as long as a tower is high blocked it for six days", "Trade of $9.6B a day waited")]
    cells = [box(sh) for sh in body(one(summary(pts, "How the port grew", form="rows"))[0]) if sh.name.startswith("ov_ClaimCell")]
    assert len(cells) == len(pts) and max(c[3] for c in cells) - min(c[3] for c in cells) <= 0.02, cells


SO = "One record would free 40 minutes per shift"
QUOTE = {"type": "quote", "text": "I write the same thing three times before I see the patient.", "attribution": "Head nurse, Ward 4"}
SAY = {"type": "statement", "text": "Half of our patients work until five, and we close at four."}
BEHIND = {"type": "text", "heading": "What stands behind it", "bullets": ["Three systems hold the same data", "None of them talks to the others"]}


@pytest.mark.parametrize("density", ["read", "balanced", "present"])
@pytest.mark.parametrize("parts, extra", [([QUOTE, {"type": "callout", "text": SO}], {}), ([QUOTE], {"takeaway": SO}), ([dict(QUOTE, heading="Ward 4, night shift")], {"takeaway": {"text": SO}}),
                                          ([SAY], {"takeaway": SO}), ([dict(SAY, heading="From 1,204 interviews"), {"type": "callout", "text": SO}], {}),
                                          ([QUOTE, BEHIND, {"type": "callout", "text": SO}], {}), ([QUOTE, dict(QUOTE, text="Nobody asked us.")], {"takeaway": SO})])
def test_a_quote_or_a_statement_stays_large_over_its_so_what(parts, extra, density):
    sl, _out = one({"archetype": "grid", "title": "Nurses want one record per patient", "parts": parts, **extra}, density=density)
    said, p = words(sl), parts[0]
    assert SO in said and all(p[k] in said for k in ("heading", "attribution") if p.get(k))
    sh = holding(sl, p["text"])
    assert size_of(sh, p["text"]) >= (28 if len(parts) == 1 or parts[1]["type"] == "callout" else 24)
    assert not [b.name for b in body(sl) if re.match(r"ov_(Badge|Icon)\d", b.name or "")]
    bar = holding(sl, SO)
    assert box(bar)[1] >= box(sh)[1] + box(sh)[3] and sum(box(bar)[1::2]) <= R.BODY_B + 0.01


@pytest.mark.parametrize("callout", [{"text": SO}, {"bullets": [SO]}])
def test_the_callout_of_a_page_of_words_is_drawn_under_it(callout):
    """A callout given as "text" was dropped under a statement and under questions, without a word."""
    for blocks in ([{"text": SAY["text"]}], [{"text": "When does it start?", "bullets": ["At 8:15"]}, {"text": "Is there a late club?", "bullets": ["Yes, until 17:30"]}]):
        sl, _out = one({"archetype": "argument_only", "title": "What changes for families", "blocks": blocks, "callout": callout})
        assert SO in words(sl) and blocks[0]["text"] in words(sl)


FULL = [P("Six providers today cost $3.2M a year and none of them reports in the same format or on the same day", "Finance spends 11 days a month on bringing the files together", "Two countries paid late in 2024, which cost $240K in fines"),
        P("One provider covers all six countries, with local filing in each of them and one contract", "Quotes run from $1.9M to $2.3M a year", "References from three groups of our size are good"),
        P("The move takes nine months and needs a parallel run of two months in every country", "Egypt and Jordan go first, the Gulf follows in autumn"),
        P("The main risk is the quality of employee data, which must be cleaned before the move starts", "8% of records have a wrong bank code today")]


@pytest.mark.parametrize("pages", [None, ["3-5", "6-8", "9", "10-12"]])
def test_the_figures_that_size_a_decision_stay_on_a_full_summary(pages):
    mets = [{"value": "$1.1M", "label": "saved every year from 2027"}, {"value": "5 months", "label": "to pay it back"}]
    s = summary(FULL, "Moving payroll to one provider saves money and removes the risk of late pay in all six countries", metrics=mets,
                decision="Decision today: approve $420K for the move and name one owner in Finance", **({"_pages": pages} if pages else {}))
    sl, _out = one(s)
    said, notes = everywhere(sl)
    assert all(m["value"] in said and m["label"] in said for m in mets)
    assert all(size_of(holding(sl, m["value"]), m["value"]) >= 20 for m in mets)
    assert all(b in said or b in notes for p in FULL for b in p["bullets"]) and all(p["bullets"][0] in said for p in FULL)
    figs, rest = [box(holding(sl, m["value"])) for m in mets], [box(sh) for sh in body(sl) if re.match(r"Evidence|Claim|PageRef|SummaryRule", sh.name)]
    assert min(f[0] for f in figs) >= max(b[0] + b[2] for b in rest), "the figures stand on the points"


def test_an_old_and_a_new_place_are_not_a_before_and_an_after():
    from engines.forge import text_pages as TP
    assert TP.is_change("Old process", "New process") and TP.is_change("Old", "New") and not TP.is_change("Old town", "New town")


def test_arabic_speaker_notes_are_kept():
    """Every line without a Latin letter was dropped: an Arabic deck had no notes, and what left its pages was gone."""
    from engines.forge import notes as NT
    said = "\u062a\u0623\u062e\u0631\u062a \u0627\u0644\u0631\u0648\u0627\u062a\u0628 \u0641\u064a \u062f\u0648\u0644\u062a\u064a\u0646 \u0639\u0627\u0645 2024"
    assert NT.clean(said) == said + "." and NT.clean("12.5 | 2024") == ""


def test_a_fifth_figure_is_said_in_the_notes():
    """Four figures have room over the points; the fifth was on no page and in no note."""
    mets = [{"value": v, "label": k} for v, k in (("48,200", "families fed"), ("$1.9M", "raised"), ("$39", "cost per family"), ("11%", "wasted"), ("640", "volunteers"))]
    sl, _ = one(summary([{"lead": "Demand rose in every district", "bullets": ["Queues are longest on Fridays"]}, {"lead": "Waste fell", "bullets": ["Two fridges now keep fresh food"]}], metrics=mets))
    assert "640" not in " ".join(words(sl)) and sl.notes_slide.notes_text_frame.text.count("640: volunteers") == 1
