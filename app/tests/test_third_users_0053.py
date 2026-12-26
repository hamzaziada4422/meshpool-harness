"""Third usability round, 24 December 2026: three clients made decks, a budget, a letter and a memo with the real model. What
they saw go wrong, one test each."""
import json
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

SITES = """Site,District,Rent SAR per sqm,Score,Opens,Status
NR-01,Al Narjis,1150,88,Mar 2027,Lease agreed
NR-03,Al Qirawan,980,81,Aug 2027,In talks
WR-02,Tuwaiq,720,71,Sep 2028,To visit
ER-04,Al Yarmuk,890,69,Oct 2028,To visit
SR-02,Al Shifa,650,66,Feb 2029,To visit
"""


def facts():
    rows = [r.split(",") for r in SITES.strip().splitlines()]
    return [{"id": f"F{i}", "text": "; ".join(f"{k}: {v}" for k, v in zip(rows[0], r))} for i, r in enumerate(rows[1:], 1)]


class Says:
    def __init__(self, edits):
        self.edits, self.asked = edits, []

    def chat(self, **k):
        self.asked.append(k["messages"][1]["content"])
        return {"choices": [{"message": {"content": json.dumps({"edits": self.edits, "items": [{"id": e["id"], "answer": "yes"} for e in self.edits]})}}]}


def deck():
    return [{"archetype": "bar_takeaway", "title": "Rent alone does not rank a site",
             "bullets": [{"text": "WR-02 scores 71, below SR-02 on a lower rent"}, {"text": "Al Narjis scores highest at 88"}],
             "footnotes": ["ER-04 rent and score inputs are missing.", "Scores as supplied."]}]


# ---- a sentence about the client's own table is read against it
def test_a_false_sentence_about_the_table_is_corrected_and_a_false_gap_goes():
    from engines.forge import data_claims as D
    s = deck()
    ids = {t: i for i, _, t in D.all_lines(s)}
    c = Says([{"id": ids["WR-02 scores 71, below SR-02 on a lower rent"], "text": "WR-02 scores 71, above SR-02 on a higher rent", "why": "66"}])
    rep = D.review(s, facts(), c, main_model="m")
    assert rep["changed"] == 2 and len(c.asked) == 2          # the reader, and the one who has to agree
    assert s[0]["bullets"][0]["text"] == "WR-02 scores 71, above SR-02 on a higher rent"
    assert s[0]["footnotes"] == ["Scores as supplied."]
    assert "Score, highest to lowest: NR-01 Al Narjis 88" in c.asked[0] and "every cell has a value" in c.asked[0]


def test_a_correction_with_a_figure_from_nowhere_is_refused_and_no_table_means_no_call():
    from engines.forge import data_claims as D
    s = deck()
    i = next(i for i, _, t in D.all_lines(s) if "highest at 88" in t)
    rep = D.review(s, facts(), Says([{"id": i, "text": "Al Narjis scores highest at 97"}]), main_model="m")
    assert rep["rejected"] and s[0]["bullets"][1]["text"].endswith("88")
    c = Says([])
    assert D.review(deck(), [{"id": "F1", "text": "A deck about our culture"}], c, main_model="m")["checked"] == 0 and not c.asked


def test_a_true_gap_note_stays():
    from engines.forge import data_claims as D
    f = facts()
    f[3]["text"] = f[3]["text"].replace("Rent SAR per sqm: 890", "Rent SAR per sqm: ")
    assert not D.false_gap("ER-04 rent is missing.", D.rows_of(f))
    assert D.false_gap("ER-04 rent is missing.", D.rows_of(facts()))


# ---- the page the engine adds by itself
def test_no_page_adds_up_scores(tmp_path):
    from engines.forge import data_pages as D
    p = tmp_path / "Site shortlist.csv"
    p.write_text(SITES, encoding="utf-8")
    assert D.pages("which sites to open first, ranked by site on score", [p]) == ([], [], [])
    q = tmp_path / "areas.csv"
    q.write_text("Area,Score\nNorth,80\nNorth,60\nSouth,50\nSouth,30\n", encoding="utf-8")
    pg, fa, ex = D.pages("average score by area", [q])
    assert ex[0]["series"] == {"Average score": [70, 40]}
    said = json.dumps([pg, fa])
    assert "of the total" not in said and "averaged per area" in said and "total" not in said


# ---- the deck's language
def test_an_arabic_message_makes_an_arabic_deck_whatever_the_brief_says():
    from engines.forge import units as U
    ar = "Latest message:\nاعمل عرض من 3 شرائح للإدارة عن أفضل المواقع في هذا الملف\n\nAttached files (in meshpool's attachments for this chat): /x/Site shortlist.csv"
    t = U.lead_with_user_words("3-slide management deck in English", ar)
    assert "LANGUAGE: the user writes in Arabic, so the whole deck is in Arabic" in t
    assert "LANGUAGE" not in U.lead_with_user_words("a deck", "Latest message:\nMake a 6 slide deck for the board")
    assert "LANGUAGE" not in U.lead_with_user_words("a deck", "Latest message:\nاعمل عرض باللغة الإنجليزية english عن المواقع")


def test_the_attached_table_goes_with_the_deck(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as M
    f = tmp_path / "Site shortlist.csv"
    f.write_text(SITES, encoding="utf-8")
    monkeypatch.setattr(M._CALL, "asked", f"Latest message:\nMake a deck\n\nAttached files (in meshpool's attachments for this chat): {f}", raising=False)
    assert M._with_attached_data(None) == [str(f)]
    assert M._with_attached_data(["other.xlsx"]) == ["other.xlsx"]


# ---- tables
def test_a_wide_table_is_not_squeezed_into_half_a_page():
    from engines.forge import parts as P
    cols = ["Site", "District", "Type", "Size (sqm)", "Rent (SAR/sqm)", "Homes nearby", "Score", "Status"]
    table = {"type": "table", "table": {"columns": cols, "rows": [["NR-01", "Al Narjis", "Supermarket", "1,850", "1,150", "14,200", "88", "Lease agreed"]] * 5}}
    stats = {"type": "stats", "items": [{"value": "14", "label": "Sites"}, {"value": "5", "label": "Over 80"}]}
    placed = P.compose([stats, table], "halves", "editorial", 1.6, 6.8)
    w = next(b[2] for _, b, p in placed if p["type"] == "table")
    assert w >= P.table_min_w(table) - 0.01 and w > 8


# ---- a slip in a guard, and what the person reads
def test_a_guard_that_slips_never_ends_the_turn():
    from meshpool_harness.agent.core import Agent

    def bad(*a):
        raise AttributeError("'tuple' object has no attribute 'get'")
    assert Agent._refused_by(bad, 1) == "" and Agent._refused_by(lambda: "no") == "no"
    src = "".join((APP / "meshpool_harness" / "agent" / f).read_text(encoding="utf-8") for f in ("review_loop.py",))
    assert '"look_sig"' not in src


def test_python_words_never_reach_the_chat():
    from meshpool_harness.core import errtext as ET
    plain, raw = ET.outside("'tuple' object has no attribute 'get'")
    assert "tuple" not in plain and "Send your message again" in plain and "tuple" in raw
    assert ET.outside("Your folder has no attribute list")[1] == ""


def test_a_style_only_check_is_not_told():
    from meshpool_harness.replytext import without_check_talk as w
    assert w("Totals update. The workbook check passed apart from one layout warning that the cells aren't in link colour.") == "Totals update."
    for keep in ("The workbook check passed except for a wrong total in B4.", "The deck check passed.", "I checked the colours."):
        assert w(keep) == keep


def test_helper_files_are_no_cards_beside_the_deck():
    from meshpool_harness.core.deliver import without_side_files as W
    rows = [{"path": "Best sites.pptx", "new": True}, {"path": "by_year.csv", "new": True}, {"path": "summary.png", "new": True}]
    assert [r["path"] for r in W(rows, "", "Make a deck")] == ["Best sites.pptx"]
    assert len(W(rows, "The figures are in by_year.csv.", "Make a deck")) == 2
    assert len(W(rows, "", "Make a deck, and give me the chart and a csv")) == 3
    assert len(W(rows[1:], "", "Look at this")) == 2


# ---- the workbook
@pytest.fixture
def book(tmp_path):
    import openpyxl
    from openpyxl.chart import BarChart, Reference
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Kit & costs"
    ws.append(["Item", "Goes to", "Note", "Unit cost (£)", "Line total (£)", "Who", "When", "Why"])
    for r in (["Desks", "Charity", "Collected", 180, 6840, "Ana", "March", "Old"], ["Total", None, None, "Total budget (£)", 6840]):
        ws.append(r)
    for c in "ABCDEFGH":
        ws.column_dimensions[c].width = 12
    ch = BarChart()
    ch.add_data(Reference(ws, min_col=5, min_row=1, max_row=2), titles_from_data=True)
    ws.add_chart(ch, "A8")
    p = tmp_path / "Kit.xlsx"
    wb.save(p)
    return p


def test_a_made_sheet_prints_one_page_wide_with_whole_words(book):
    import openpyxl
    from meshpool_harness import xl_charts as X
    assert X.print_one_page_wide(book) == 1 and X.print_one_page_wide(book) == 0
    ws = openpyxl.load_workbook(book).active
    assert ws.sheet_properties.pageSetUpPr.fitToPage and ws.page_setup.fitToWidth == 1 and ws.page_setup.fitToHeight == 0
    assert ws.page_setup.orientation == "landscape" and ws.column_dimensions["D"].width >= 16 and len(ws._charts) == 1


def test_the_viewer_has_the_sheets_charts(book, tmp_path):
    from meshpool_harness.ui import sheet_charts as C
    assert C.on_sheets(book) == {"Kit & costs": [0]}
    from engines.forge.common import find_soffice
    if find_soffice():
        assert C.png(book, 0, tmp_path / "c")[:8] == b"\x89PNG\r\n\x1a\n"
    js = (APP / "meshpool_harness" / "ui" / "preview.js").read_text(encoding="utf-8")
    assert "pv-charts" in js and "chart=${n}" in js


# ---- the claims check when the model has nothing to say
def test_an_empty_answer_is_not_a_clean_bill():
    from engines.forge import data_claims as D

    class Mute:
        n = 0

        def chat(self, **k):
            self.n += 1
            return {"choices": [{"finish_reason": "length", "message": {"content": ""}}]}
    c = Mute()
    rep = D.review(deck(), facts(), c, main_model="m")
    assert rep["status"] == "not_run" and rep["errors"] and c.n >= 2


def test_a_compared_line_stands_beside_its_rows_and_dates_are_ranked_as_dates():
    from engines.forge import data_claims as D
    rows = D.rows_of(facts())[0]
    near = D.beside("Al Qirawan and Tuwaiq; none opens before October 2027", rows)
    assert "NR-03 Al Qirawan" in near and "Opens Aug 2027 (2 of 5 from the earliest)" in near and "Al Shifa" not in near
    parts = D._parts([("s1", [], "Al Qirawan opens first"), ("s2", [], "Our plan for the year"), ("s3", [], "Cheaper sites cannot open as early")], [rows])
    assert len(parts) == 1 and len(parts[0]) == 1 and parts[0][0].startswith("s1")


# ---- "make slide 3 lighter"
@pytest.fixture
def full_deck(tmp_path):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Revenue passed plan in Q3"
    cd = CategoryChartData()
    cd.categories = ["Q1", "Q2", "Q3"]
    cd.add_series("Actual", (4.1, 4.6, 5.3))
    s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.5), Inches(2), Inches(5), Inches(4), cd)
    s.shapes.add_shape(1, Inches(6.5), Inches(2), Inches(3), Inches(1.5))
    t = s.shapes.add_textbox(Inches(6.5), Inches(4), Inches(3), Inches(2))
    t.text_frame.text = "Revenue came in at 5.3 million in the third quarter of the year"
    prs.save(tmp_path / "Board.pptx")
    return tmp_path / "Board.pptx"


class Plan:
    def __init__(self, plan):
        self.plan = plan

    def chat(self, **k):
        return {"choices": [{"message": {"content": json.dumps(self.plan)}}]}


def test_lighter_takes_things_off_and_never_adds(full_deck):
    from engines.forge import lighten as L
    from pptx import Presentation
    prs = Presentation(full_deck)
    box, chart, words = (next(s for s in prs.slides[0].shapes if L._kind(s) == k and s != prs.slides[0].shapes.title) for k in ("empty box", "chart", "text"))
    words = [s for s in prs.slides[0].shapes if s.has_text_frame and "came in" in s.text_frame.text][0]
    d = L.lighten(prs, 1, "lighter", Plan({"remove": [box.shape_id, chart.shape_id], "shorten": [{"id": words.shape_id, "p": 0, "text": "Revenue hit 9.9 million"}]}), "m")
    assert d == {"removed": ["empty box"], "shortened": 0, "words": (13, 13)}            # the chart stays, a new figure is refused
    d = L.lighten(prs, 1, "lighter", Plan({"shorten": [{"id": words.shape_id, "p": 0, "text": "5.3 million in the third quarter"}]}), "m")
    assert d["shortened"] == 1 and d["words"] == (13, 6)
    assert "came in at 5.3 million" in prs.slides[0].notes_slide.notes_text_frame.text
    d = L.lighten(prs, 1, "lighter", Plan({"remove": [words.shape_id]}), "m")
    left = list(prs.slides[0].shapes)
    assert [L._kind(s) for s in left] == ["text", "chart"] and left[1].width > 5 * 914400


def test_a_request_for_less_goes_to_the_slide_itself(full_deck, tmp_path):
    from engines.forge import engine as E
    from engines.forge import lighten as L
    r = E.redraw_slides("Make slide 1 lighter, there is too much on it", full_deck, "1", workdir=str(tmp_path / "w"), task_id="t",
                        client=Plan({"remove": [], "shorten": []}), model="m", root=str(tmp_path))
    assert r["ok"] and "nothing added" in r["answer"] and r["artifacts"] == [str(full_deck)]
    for yes in ("slide 2 is too busy", "simplify slide 4", "less text on slide 3 please", "خفف الشريحة 3، فيها كلام كثير"):
        assert L.asked(yes), yes
    for no in ("make the blue lighter on slide 2", "use a lighter background", "simplify slide 4 and add the Q4 figures", "fix the chart on slide 3",
               "translate slide 2", "a lighter shade of green"):
        assert not L.asked(no), no


# ---- what the checks say
def test_a_difference_of_two_figures_side_by_side_is_traced():
    from meshpool_harness.agent import honesty as H
    src = [("Board.pptx", "Actual: Q1 4.1, Q2 4.6, Q3 5.3\nPlan: Q1 4.0, Q2 4.7, Q3 5.0\n")]

    def ok(s):
        return H._worked_out({"nums": H._numbers(s)}, src)
    assert ok("Q3 beat plan by $0.3 million") and ok("up 15.2% on Q2")
    assert not ok("beat plan by $0.9 million") and not ok("a margin of 41.5%") and not ok("$3 million ahead")


def test_the_details_hold_nothing_only_we_can_see():
    """A list of words kept such findings out of the details; now only what is proven gets there (0.0.55)."""
    from engines.forge.findings import proven
    fs = [{"rule": "P20", "check": x, "status": "fail", "severity": "error", "message": m} for x, m in (
        ("outline", "Slide 5: node D1 is not in the approved outline."), ("hex", "Slide 2: 1 hardcoded colours (C02020); use theme colour slots."))]
    assert proven(fs, {"P20": "fail", "P0": "pass"}) == ({"P20": "warn", "P0": "pass"}, {})
    fs = [{"rule": "X5", "check": "error_value", "status": "fail", "severity": "error", "message": "Rent!B4: evaluates to #REF! (X5)"}]
    assert proven(fs, {"X5": "fail"}) == ({"X5": "fail"}, {"X5": "Rent!B4: evaluates to #REF!"})


def test_every_phrase_of_the_checks_line_has_arabic():
    from meshpool_harness import checks as C
    en, ar = (json.loads((APP / "meshpool_harness" / "ui" / "strings" / f"{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar"))
    said = {v: k for k, v in en.items() if k.startswith("chk.")}
    for x in {*C._WHAT.values(), "Things to look at:", "One thing to look at:"}:
        assert x in said, x
        assert any("\u0600" <= ch <= "\u06ff" for ch in ar[said[x]]), x


def test_a_source_line_names_each_source_once(tmp_path):
    from pptx import Presentation
    from engines.forge import render as R
    slide = {"archetype": "bar_takeaway", "title": "Riyadh leads at 42", "takeaway": {"text": "Riyadh leads"},
             "chart": {"kind": "column", "categories": ["Riyadh", "Jeddah"], "unit": "", "series": [{"name": "Stores", "values": [42, 30]}]},
             "source": {"text": "Sites.csv, Notes.md; Sites.csv, Notes.md"}}
    R.render([slide], str(tmp_path / "d.pptx"))
    said = " ".join(x.text_frame.text for x in Presentation(tmp_path / "d.pptx").slides[0].shapes if x.has_text_frame)
    assert said.count("Sites.csv") == 1


FOUR = [("NR-03", "Al Qirawan", 610, 980, 8900, 81, "In talks"), ("WR-01", "Dhahrat Laban", 600, 760, 12100, 78, "In talks"),
         ("SR-01", "Al Aziziyah", 580, 690, 13900, 74, "Visited"), ("SR-02", "Al Shifa", 600, 650, 12600, 66, "To visit")]


def _site_facts():
    return [{"id": f"F{i}", "text": f"Site: {s}; District: {d}; Square metres: {m}; Rent SAR per sqm: {r}; Homes within 1.5 km: {h}; Score: {c}; Status: {t}"}
            for i, (s, d, m, r, h, c, t) in enumerate(FOUR)]


def test_size_times_rate_is_worked_out_and_traced(tmp_path):
    from pptx import Presentation
    from engines.forge import data_claims as D, deck_gates as G
    got = D.derived_facts(_site_facts())
    assert any("NR-03" in f["text"] and "597,800" in f["text"] for f in got)
    assert any("SR-01" in f["text"] and "28.8" in f["text"] for f in got)
    p = Presentation(); s = p.slides.add_slide(p.slide_layouts[1])
    s.shapes.title.text = "NR-03 costs 597,800 a year"
    s.placeholders[1].text = "5.3 = 85 for the agreed sites minus 79.7"
    p.save(tmp_path / "d.pptx")
    assert G.numbers_unsupported(tmp_path / "d.pptx", _site_facts() + got) == []


def test_a_rate_for_one_is_not_told_as_per_thousand():
    from engines.forge import data_claims as D
    slides = [{"title": "T", "bullets": [{"text": "SR-01 costs **29** riyals per 1,000 homes"}, {"text": "WR-01 costs 38 riyals per 1,000 homes"}]}]
    D.right_scale(slides, [D.with_worked_out(t) for t in D.rows_of(_site_facts())])
    assert [b["text"] for b in slides[0]["bullets"]] == ["SR-01 costs **29** riyals per home", "WR-01 costs 38 riyals per home"]


def test_a_correction_needs_a_second_reader():
    import copy
    from engines.forge import data_claims as D
    deck = [{"title": "Sites", "bullets": [{"text": "Pause SR-02 and renegotiate WR-01, the worst value"}, {"text": "SR-01 is cheaper than SR-02"}]}]

    class Client:
        def __init__(self, agree): self.agree = agree
        def chat(self, messages, **_k):
            if "second reader" in messages[0]["content"]:
                body = {"items": [{"id": i, "answer": "yes" if self.agree else "no"} for i in ("s1.0", "s1.1", "s1.2", "s1.3")]}
            else:
                body = {"edits": [{"id": i, "text": "SR-02 is cheaper than SR-01", "why": "650 is below 690"} for i in ("s1.0", "s1.1", "s1.2", "s1.3")
                                  if f"{i}: SR-01 is cheaper" in messages[1]["content"]]}
            return {"choices": [{"message": {"content": json.dumps(body)}}]}
    for agree in (True, False):
        s = copy.deepcopy(deck)
        D.review(s, _site_facts(), Client(agree), main_model="m")
        assert (s[0]["bullets"][1]["text"] == "SR-02 is cheaper than SR-01") is agree


def test_a_chart_never_hides_the_note_under_a_table(tmp_path):
    from openpyxl import Workbook, load_workbook
    from openpyxl.chart import BarChart, Reference
    from meshpool_harness import xl_charts as X
    wb = Workbook(); ws = wb.active
    for r in (("Category", "Total"), ("Desks", 5), ("Chairs", 7)):
        ws.append(r)
    ws["A5"] = "Unit costs are rough estimates in pounds; change them on the first sheet and the totals follow"
    ch = BarChart(); ch.add_data(Reference(ws, min_col=2, min_row=1, max_row=3), titles_from_data=True); ws.add_chart(ch, "C5")
    wb.save(tmp_path / "b.xlsx")
    assert X.free_charts(tmp_path / "b.xlsx") == 1
    at = load_workbook(tmp_path / "b.xlsx").active._charts[0].anchor._from
    assert (at.col, at.row) == (2, 6)


def test_the_reply_does_not_quote_the_check_or_point_below():
    from meshpool_harness.replytext import without_check_talk as W
    assert W('It covers the move. The last check reported: "checked that the file opens. No problems found."\n\nPlease confirm the date.') == \
        "It covers the move.\n\nPlease confirm the date."
    assert W("The rest is as it was. The deck is saved at the path below.") == "The rest is as it was."
    said = "The check found three errors in the totals, no errors in the rest."
    assert W(said) == said


def test_the_new_reply_reader_keeps_what_test_users_asked_for():
    """The Markdown reader replaced the old one: a figure cell keeps to one line, a file is named once, the name of the writer stays."""
    js = (Path(__file__).resolve().parents[1] / "meshpool_harness/ui/markdown.js").read_text(encoding="utf-8")
    assert "MD_FIGURE_RX.test" in js and "MD_TWICE_RX" in js and ':scope > .who' in js
