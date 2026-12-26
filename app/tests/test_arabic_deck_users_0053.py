"""Fifth usability round, 24 December 2026: a client who writes in Arabic asked for three slides on the best sites of a table. The
deck was marked 1 of 10: a line ran through a value, bars had no names, the "best five" were not the best five, true figures were
reported as untraced, and the assistant spoke English. One test each."""
import copy
import json
import re
import sys
import time
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

ROWS = """Site,District,Square metres,Rent SAR per sqm,Homes within 1.5 km,Score,Status
NR-01,Al Narjis,1850,1150,14200,88,Lease agreed
NR-02,Al Arid,620,1050,9800,84,Lease agreed
ER-01,Qurtubah,590,1100,11600,83,Lease agreed
NR-03,Al Qirawan,610,980,8900,81,In talks
ER-02,Al Rimal,1780,870,15300,80,In talks
WR-01,Dhahrat Laban,600,760,12100,78,In talks
NR-04,Al Malqa,640,1420,10400,77,To visit
SR-01,Al Aziziyah,580,690,13900,70,To visit
"""


def facts():
    rows = [r.split(",") for r in ROWS.strip().splitlines()]
    return [{"id": f"F{i}", "text": "; ".join(f"{k}: {v}" for k, v in zip(rows[0], r))} for i, r in enumerate(rows[1:], 1)]


def best_five(cats=("NR-01", "NR-02", "ER-01", "NR-03", "ER-02"), vals=(88, 84, 83, 81, 80), title="أفضل خمسة مواقع تحصل على 80 درجة أو أكثر"):
    return {"archetype": "bar_takeaway", "title": title, "subtitle": "درجة الموقع، مرتبة من الأعلى إلى الأدنى",
            "chart": {"kind": "bar", "categories": list(cats), "series": [{"name": "الدرجة", "values": list(vals)}], "unit": "درجة", "decimals": 0,
                      "highlight_categories": [cats[0]], "deltas": [{"from": cats[0], "to": cats[-1], "format": "abs", "label": "8 درجات"}]},
            "takeaway": {"text": "الخمسة متقاربة والفارق 8 درجات فقط"},
            "insights": [{"lead": "الاتفاق جاهز", "text": "ثلاثة عقود متفق عليها"}, {"lead": "التفاوض", "text": "عقدان في التفاوض"}],
            "source": {"text": "قائمة المواقع المرشحة"}}


@pytest.fixture(scope="module")
def drawn(tmp_path_factory):
    from engines.forge import render as R
    p = tmp_path_factory.mktemp("ar") / "a.pptx"
    R.render([best_five()], str(p))
    return p


# ---- the chart of an Arabic slide reads from the right, and what is drawn on it stays on its bars
def test_the_chart_of_an_arabic_slide_reads_from_the_right(drawn):
    from pptx import Presentation

    from engines.forge import visual_check as V
    sl = Presentation(str(drawn)).slides[0]
    ch = next(sh for sh in sl.shapes if getattr(sh, "has_chart", False) and sh.has_chart)
    assert 'orientation val="maxMin"' in ch.chart._chartSpace.xml
    bars = V._bars(ch)
    assert bars and [b[4] for b in sorted(bars, key=lambda b: -b[0])] == ["NR-01", "NR-02", "ER-01", "NR-03", "ER-02"]
    first, last = bars[0], bars[-1]
    marks = [sh for sh in sl.shapes if (sh.name or "").startswith("ov_Delta")]
    assert marks
    x0, x1 = min(sh.left for sh in marks) / 914400, max(sh.left + sh.width for sh in marks) / 914400
    assert abs(x1 - (first[0] + first[2]) / 2) < 0.4 and abs(x0 - (last[0] + last[2]) / 2) < 0.4


def test_the_checks_of_the_drawn_page_find_nothing_on_it(drawn):
    from engines.forge.common import load_rules
    from engines.forge.validate_pptx import know, validate
    got = [f for f in validate(str(drawn), know(load_rules(), facts()), render=True)["failures"] if f["rule"] in ("P1", "P31") and f.get("status") == "fail"]
    assert not got, [f["message"] for f in got]


def test_a_chart_over_time_keeps_its_direction(tmp_path):
    from pptx import Presentation

    from engines.forge import render as R
    s = best_five(("2023", "2024", "2025"), (5, 6, 8), "ارتفعت المبيعات من 5 إلى 8")
    s["chart"].pop("deltas")
    R.render([s], str(tmp_path / "t.pptx"))
    ch = next(sh for sh in Presentation(str(tmp_path / "t.pptx")).slides[0].shapes if getattr(sh, "has_chart", False) and sh.has_chart)
    assert 'orientation val="maxMin"' not in ch.chart._chartSpace.xml


# ---- "the five best" are the five best, and a table shown in part says so
def test_the_order_of_every_column_is_a_fact():
    from engines.forge import data_claims as D
    text = "\n".join(f["text"] for f in D.derived_facts(facts()))
    assert re.search(r"Score.*1\. NR-01 88, 2\. NR-02 84, 3\. ER-01 83, 4\. NR-03 81, 5\. ER-02 80", text)


def test_five_best_that_are_not_the_five_best_are_sent_back():
    from engines.forge.data_claims import not_the_top
    assert not_the_top([best_five()], facts()) == {}
    wrong = best_five(("NR-01", "NR-02", "ER-01", "ER-02", "WR-01"), (88, 84, 83, 80, 78))
    assert "NR-03 81" in not_the_top([wrong], facts())[1][0]
    wrong["title"] = "أفضل خمسة مواقع: الدرجات تجعل NR-01 الأولوية الآن"       # "priority" in the title does not excuse it
    assert not_the_top([wrong], facts())
    wrong["title"] = "The five sites we recommend"                              # picked by judgement, and said so
    assert not_the_top([wrong], facts()) == {}


def test_a_table_shown_in_part_says_which_rows_are_left_out():
    from engines.forge.data_claims import not_the_top
    s = {"title": "The sites compared", "table": {"columns": ["Site", "Score"], "rows": [[n, "80"] for n in ("NR-01", "NR-02", "ER-01", "NR-03", "ER-02", "WR-01")]}}
    got = not_the_top([s], facts())
    assert got and "6 of the 8 rows" in got[1][0] and "NR-04" in got[1][0]
    assert not_the_top([dict(s, subtitle="The 6 of 8 sites with a score above 77")], facts()) == {}


# ---- a figure of the user's own file is not "in no file"
def test_a_figure_of_the_users_file_beside_a_chart_of_something_else_is_not_a_fault():
    """Homes beside a chart of scores are another fact. A figure that is in no file is a fault on the finished page and before the draw."""
    from engines.forge.build import number_checks
    from engines.forge.common import load_rules
    from engines.forge.validate_pptx import know, unplotted
    charts = [{"series": [{"values": [88, 84, 83]}], "categories": ["NR-01", "NR-02", "ER-01"], "formats": ["0"]}]
    a = know(load_rules(), facts())["pptx"]["agreement"]
    assert not unplotted(charts, ["NR-01 serves 14,200 homes"]) and not unplotted(charts, ["NR-01 serves 14,200 homes"], a)
    assert unplotted(charts, ["NR-01 serves 17,350 homes"], a) == ["17,350"]          # in no file: still a fault
    ids = [f["id"] for f in facts()]
    said = lambda t: number_checks([{"bullets": [{"text": t, "prov": ids}]}], facts(), load_rules())      # noqa: E731
    assert said("NR-01 serves 17,350 homes") and not said("NR-01 serves 14,200 homes")            # in no file: still a fault
    assert unplotted(charts, ["NR-01 scores 84"], a) == ["84"]                  # the chart gives 84 to NR-02: the bar misread
    from engines.forge.chart_text import tables
    assert tables(charts, ["NR-01 scores 78"], "", a) == [[["", "NR-01", "NR-02", "ER-01"], ["", "88", "84", "83"]]]      # 78 is another site's: the reader sees 88


def test_the_steps_of_a_scoring_key_need_no_source(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches

    from engines.forge.deck_gates import numbers_unsupported
    prs = Presentation()
    for text in ("Score: 85+ = 4; 80-84 = 3; 76-79 = 2; below 76 = 1", "The site brings 4,321 visits a day and rent of 1150"):
        sl = prs.slides.add_slide(prs.slide_layouts[6])
        sl.shapes.add_textbox(Inches(1), Inches(1), Inches(8), Inches(1)).text_frame.text = text + ". " + "word " * 45
    prs.save(tmp_path / "k.pptx")
    got = numbers_unsupported(tmp_path / "k.pptx", facts())
    assert [n for n, _ in got] == [2] and "4,321" in got[0][1]


# ---- what neither the table nor the request says is not told as a fact
def test_a_claim_from_nowhere_is_read_against_the_only_sources():
    from engines.forge import data_claims as D
    fs = facts() + [{"id": "R1", "text": "Make 3 slides on the best sites in this file"}]
    assert D.given_words(fs) == "Make 3 slides on the best sites in this file"
    assert D.given_words([*fs, {"id": "X", "text": "Rents rise 8% in 2027", "url": "https://example.com"}]) is None

    class Reader:
        def __init__(self):
            self.said = []

        def chat(self, **k):
            self.said.append(k["messages"][0]["content"] + k["messages"][1]["content"])
            e = [{"id": self.id, "text": "ER-02 and WR-01 are in talks", "why": "no rise in either"}]
            return {"choices": [{"message": {"content": json.dumps({"edits": e, "items": [{"id": self.id, "answer": "yes"}]})}}]}
    s = [{"archetype": "bar_takeaway", "title": "Sites", "bullets": [{"text": "ER-02 and WR-01 close ahead of the rent rise"}]}]
    c = Reader()
    c.id = next(i for i, _, t in D.all_lines(s) if "rent rise" in t)
    D.review(s, fs, c, main_model="m")
    assert s[0]["bullets"][0]["text"] == "ER-02 and WR-01 are in talks" and "GIVEN\nMake 3 slides" in c.said[0]


# ---- a deck that took minutes is handed over
def test_a_long_build_is_not_run_again_for_what_nobody_sees(monkeypatch, tmp_path):
    from meshpool_harness.agent import office_jobs as OJ
    from meshpool_harness.agent import office_mcp_server as S
    deck = tmp_path / "sites.pptx"
    deck.write_bytes(b"x")
    monkeypatch.setattr(S, "_resolve", lambda p, **k: Path(p))
    monkeypatch.setattr(S, "_scope", lambda: "c1")
    monkeypatch.setattr(S._CALL, "asked", "make the deck", raising=False)
    now = time.time()
    job = {"scope": "c1", "engine": "slides", "asked": "make the deck", "request": "make the deck", "started": now - 560, "done": now,
           "result": "NOT READY TO SEND: this deck failed checks (a figure its chart does not show)."}
    monkeypatch.setattr(OJ, "JOBS", {"a": job})
    assert "Finish now" in S._revise_unasked(str(deck))
    job["started"] = now - 90
    assert S._revise_unasked(str(deck)) == ""                                   # a quick one may still be put right
    job.update(started=now - 560, result="Done. Checks that did not fully pass: the title overlaps the chart")
    assert S._revise_unasked(str(deck)) == ""                                   # and so may one the reader would see


# ---- the assistant speaks the user's language from its first line
def test_the_first_message_says_which_language_the_user_reads():
    from meshpool_harness.replytext import language_note
    ar = "اعمل عرض من 3 شرائح للإدارة عن أفضل المواقع في هذا الملف\n\nAttached files (in meshpool's attachments for this chat): /tmp/a/b c/Site shortlist.csv"
    assert "their language" in language_note(ar) and "save_as" in language_note(ar)
    assert not language_note("Make a deck of 3 slides") and not language_note("اعمل عرض بالإنجليزية عن أفضل المواقع في هذا الملف")


def test_the_words_people_meet_every_day_have_arabic():
    ui = APP / "meshpool_harness" / "ui"
    en, ar = (json.loads((ui / "strings" / f"{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar"))
    for k in en:
        if k.startswith(("look.", "keys.")) or k in ("shell.no_chats", "shell.all_above", "shell.no_sessions"):
            assert re.search(r"[\u0600-\u06ff]", ar[k]), k
    page = (ui / "settings.js").read_text(encoding="utf-8")
    page = page[page.index("function appearancePage"):page.index("Models and providers > Connection")]
    assert not re.search(r'setRow\("[A-Z]', page)


def test_a_long_arabic_title_loses_a_whole_clause_and_a_unit_is_said_once():
    from engines.forge import render as R
    from engines.forge.unit_style import _comma
    long_ = "نثبّت خمسة مواقع في شمال وشرق الرياض بسقف 1,150 ريال، ونؤجل أربعة مواقع أخرى حتى الربع الثاني، ونستبعد الثلاثة الباقية من القائمة"
    got = R._short_title(long_, 6.0)
    assert got and long_.startswith(got.rstrip(" .،؛")) and "1,150" in got and not got.rstrip().endswith("،")
    assert _comma("الإيجار") == "،" and _comma("Rent") == ","


def test_a_wait_for_the_model_is_said_once_and_goes_when_it_is_over():
    app = (APP / "meshpool_harness" / "ui" / "app.js").read_text(encoding="utf-8")
    status = app[app.index('case "status"'):app.index('case "gate"')]
    assert "/^Waiting: the model is busy with other requests/.test(ev.text" in status
    from meshpool_harness.core.gateway import wait_line
    assert wait_line(1, 2).startswith("Waiting: the model is busy with other requests")
