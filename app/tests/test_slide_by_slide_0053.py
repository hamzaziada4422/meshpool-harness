"""24 Dec 2026: the assistant's brief said slide by slide, in Arabic, what a three-slide deck holds (a table of the six best sites, a chart
of the regions, the decision). The engine read only English "Slide 1: ..." lines, so it built a cover, a summary and a plan: no table, no
chart. A client's first look at the deck was a 2 out of 10."""
from __future__ import annotations

from pathlib import Path

import pytest

from engines.forge import build as B
from engines.forge import data_claims as DC
from engines.forge import slide_by_slide as SBS
from engines.forge import vizgraph as VG

ARABIC = (Path(__file__).parent / "fixtures" / "arabic_three_slides_request.txt").read_text(encoding="utf-8")
STORY = [{"node": "0", "archetype": "cover", "title": "ستة مواقع تستحق التقدّم الآن: ثلاثة عقود مبرمة وثلاثة قيد التفاوض", "evidence": ["F9"]},
         {"node": "1", "archetype": "executive_summary", "title": "ستة مواقع تستحق التقدّم الآن: ثلاثة عقود مبرمة وثلاثة قيد التفاوض", "evidence": ["F10"]},
         {"node": "2", "archetype": "closing", "title": "نوقف السحافة ونعيد التفاوض على الياسمين والملقا ونوجّه الميزانية للشرق والغرب",
          "evidence": ["F17"]}]


def test_an_arabic_brief_that_goes_slide_by_slide_is_read():
    got = SBS.read(ARABIC)
    assert [x["label"] for x in got] == ["الخلاصة والتوصية", "أين القيمة", "القرار المطلوب"]
    assert got[1]["title"] == "شرق الرياض يعطي نفس جودة الشمال بإيجار أقل 24%"
    assert [SBS.exhibit(x) for x in got] == ["table", "chart", ""]
    assert "كثافة متوسطة" not in got[2]["text"]                       # what is said of the whole deck is not the last slide's
    assert B.asked_outline(ARABIC, 3) == [x["title"] for x in got] and B.asked_outline(ARABIC, 5) == []


def test_the_plan_holds_the_slides_that_were_asked_for():
    plan = SBS.settle(STORY, SBS.read(ARABIC))
    assert len(plan) == 3 and [x["archetype"] for x in plan][:2] == ["table_focus", "exhibit_argument"]
    assert not any(x["archetype"] in ("cover", "executive_summary") for x in plan)
    assert "جدول أو رسم للستة الأوائل" in plan[0]["the_request_says"] and "أعمدة تقارن" in plan[1]["the_request_says"]
    assert plan[2]["title"].startswith("نوقف السحافة") and plan[2]["archetype"] == "closing" and plan[2]["evidence"] == ["F17"]
    assert "table" in SBS.writer_note(plan[0]) and "chart" in SBS.writer_note(plan[1]) and SBS.writer_note({"title": "x"}) == ""


def test_the_named_table_keeps_its_place_in_the_visual_plan():
    plan = SBS.settle(STORY, SBS.read(ARABIC))
    facts = [{"id": "F9", "text": "North 77, East 77, West 74"}, {"id": "F10", "text": "2024 5, 2025 6, 2026 9"}, {"id": "F17", "text": "Rent 1,380"}]
    VG.assign(plan, facts, None, ARABIC)
    assert [x["archetype"] for x in plan][:2] == ["table_focus", "exhibit_argument"]


@pytest.mark.parametrize("brief", [
    'Make 3 slides.\n\nSlide 1 (Summary): Title: "Six sites are ready to go now". Content: a table of the six sites.\n\nSlide 2 (Value): Title: '
    '"The east costs 24% less". Chart: columns comparing rent by region.\n\nSlide 3 (Decision): Title: "Approve the first three". Three steps.\n\nNavy.',
    '3 slides\n**Slide 1:** "Six sites are ready to go now"\n- table of the six\n**Slide 2:** "The east costs 24% less"\n- bar chart of rent by region\n'
    '**Slide 3:** "Approve the first three"\n- three steps, no table\n',
    'Drei Folien.\nFolie 1: Titel: "Six sites are ready to go now". Tabelle.\nFolie 2: Titel: "The east costs 24% less". Diagramm.\n'
    'Folie 3: Titel: "Approve the first three".\n'])
def test_the_ways_people_write_it(brief):
    got = SBS.read(brief)
    assert [x["title"] for x in got] == ["Six sites are ready to go now", "The east costs 24% less", "Approve the first three"]
    assert [SBS.exhibit(x) for x in got] == ["table", "chart", ""]
    assert "Navy" not in got[2]["text"]


IN_ONE_LINE = ("اعرض للإدارة أفضل المواقع في الملف. الترتيب حسب عمود Score (من 88 إلى 61). اجعلها 3 شرائح فقط: شريحة افتتاحية تلخص المرشحين الأعلى "
               "(NR-01 Al Narjis بدرجة 88 و NR-02 Al Arid 84، وجميعها تفتح في 2027)، وشريحة بمقارنة مرئية بين أفضل 6 مواقع (Score مقابل الإيجار)، وشريحة "
               "توصية بما يجب على الإدارة أن تقرره: المواقع الثلاثة الأولى جاهزة. استخدم الأرقام الفعلية فقط. لكل شريحة عنوان يذكر الخلاصة.\n\nBrief: navy.")


@pytest.mark.parametrize("brief", [
    IN_ONE_LINE,
    "Make 3 slides for the board: an opening slide that summarises the best sites, a slide with a bar chart of rent, homes and score, and a "
    "slide with the decision. Use only the file.",
    "A three-slide deck: one slide summarizing the sites; a slide that visually compares the top six and a closing slide with the decision"])
def test_the_slides_named_in_one_sentence_are_the_slides(brief):
    """The last live deck of 24 Dec: the comparison chart its brief asked for on slide 2 was not in the deck."""
    got = SBS.read(brief)
    assert len(got) == 3 and [SBS.exhibit(x) for x in got] == ["", "chart", ""]
    assert "Use only" not in got[2]["text"] and "استخدم" not in got[2]["text"]
    assert [x["archetype"] for x in SBS.settle(STORY, got)] == ["executive_summary", "exhibit_argument", "closing"]
    assert B.asked_outline(brief, 3) and not B.asked_outline(brief, 5)


def test_arabic_digits_and_a_cover_that_was_asked_for():
    got = SBS.read("الشريحة ١: الغلاف\nالشريحة ٢: جدول المواقع\nالشريحة ٣: الخطوات التالية")
    assert len(got) == 3 and SBS.is_cover(got[0]) and SBS.is_closing(got[2]) and not SBS.is_cover(got[1])
    plan = SBS.settle(STORY, got)
    assert [x["archetype"] for x in plan] == ["cover", "table_focus", "closing"]


@pytest.mark.parametrize("brief", ["Make a 5-slide deck on pricing", "On slide 3 the chart is wrong. Slide 3: use columns.", "Slide 2: x\nSlide 3: y", "",
                                   "Make 5 slides: a title slide in navy, a slide on price", "3 slides on pricing: market size, competitors, and a rollout",
                                   "A 4 slide deck. The first slide: big numbers, a slide with a map"])
def test_other_requests_are_left_alone(brief):
    assert SBS.read(brief) == []


def test_a_page_without_the_table_it_was_asked_for_is_seen():
    assert SBS.holds({"table": {"columns": ["a"], "rows": [["1"]]}}, "table") and not SBS.holds({"blocks": []}, "table")
    assert SBS.holds({"archetype": "grid", "parts": [{"type": "chart", "chart": {"kind": "bar"}}]}, "chart") and not SBS.holds({"bullets": []}, "chart")


HEAD = ["Site", "District", "Square metres", "Rent SAR per sqm", "Homes within 1.5 km", "Score"]
ROWS = """NR-01|Al Narjis|1850|1150|14200|88
NR-02|Al Arid|620|1050|9800|84
ER-01|Qurtubah|590|1100|11600|83
NR-03|Al Qirawan|610|980|8900|81
ER-02|Al Rimal|1780|870|15300|80
WR-01|Dhahrat Laban|600|760|12100|78
NR-04|Al Malqa|640|1420|10400|77
ER-03|Al Munsiyah|1820|930|13700|76""".splitlines()
FACTS = [{"id": f"F{i}", "text": "; ".join(f"{h}: {v}" for h, v in zip(HEAD, r.split("|")))} for i, r in enumerate(ROWS, 1)] + [{"id": "F9", "text": ARABIC}]


def _tables():
    return DC.also_written([DC.with_worked_out(t) for t in DC.rows_of(FACTS)], FACTS)


def test_a_line_that_names_a_row_in_arabic_is_read_beside_its_values():
    got = DC.beside("القيروان لا يدخل الستة الأوائل، وظهرة لبن بعده", _tables()[0])
    assert "NR-03 Al Qirawan (القيروان)" in got and "WR-01 Dhahrat Laban (ظهرة لبن)" in got and "Score 81" in got
    assert "NR-02" in DC.beside("نحول الميزانية للعارض", _tables()[0])


@pytest.mark.parametrize("line,false", [
    ("القيروان لا يدخل الستة الأوائل بإيجار 980 ريال/م²، بل يأتي سابعًا", True), ("القيروان لا يدخل الستة الأوائل إلا بإيجار 930 أو أقل", True),
    ("Al Qirawan is not in the top six", True), ("Al Qirawan enters the top 6 only if rent falls to 930", True), ("NR-03 misses the top six", True),
    ("الملقا لا يدخل الستة الأوائل", False), ("كل الستة الأوائل في الشمال إلا قرطبة", False), ("Qurtubah is not the cheapest of the top six", False),
    ("Al Qirawan is not in the top six by homes nearby", False), ("Al Qirawan completes the top six", False)])
def test_a_site_among_the_first_six_is_not_said_to_be_outside_them(line, false):
    assert DC.false_rank(line, _tables()) is false


@pytest.mark.parametrize("line,right", [
    ("الستة الأوائل تجمع 5.57 مليون ريال سنوياً من إجمالي 13.72 مليون", "الستة الأوائل تجمع 6.03 مليون ريال سنوياً من إجمالي 13.72 مليون"),
    ("The top six cost SAR 5.57 million a year", "The top six cost SAR 6.03 million a year"), ("The top six cost 5,573,900 a year", "The top six cost 6,029,900 a year"),
    ("The top five cost 5.57 million a year", None), ("The top six cost 6.03 million a year", None), ("The top six score 88 to 78", None),
    ("Of the top six, five already cost 5.57 million", None), ("Rent is 5.57 million", None)])
def test_the_total_of_the_top_six_is_the_sum_of_six(line, right):
    assert DC.right_totals(line, _tables()) == (right or line)


class _Quiet:
    def chat(self, **kw):
        return {"choices": [{"message": {"content": '{"edits": [], "items": []}'}}]}


def test_the_false_rank_leaves_the_slide_and_the_total_is_put_right():
    slides = [{"title": "القرار", "steps": [{"action": "أكمل التفاوض", "detail": "القيروان 980", "milestones": ["القيروان لا يدخل الستة الأوائل بإيجار 980"]}],
               "footnotes": ["الستة الأوائل تجمع 5.57 مليون ريال سنوياً."]}]
    rep = DC.review(slides, FACTS, _Quiet())
    assert slides[0]["steps"][0]["milestones"] == [] and slides[0]["footnotes"] == ["الستة الأوائل تجمع 6.03 مليون ريال سنوياً."]
    assert rep["changed"] == 2


def test_the_card_shows_the_slides_as_they_are_after_an_edit(monkeypatch, tmp_path):
    """The assistant changed the deck after the build; the card under its reply still showed the slides from before."""
    import json
    import os
    import time

    from meshpool_harness.agent import office_jobs as OJ
    job = tmp_path / "20261224-1-slides-ab" / "preview"
    job.mkdir(parents=True)
    deck = tmp_path / "d.pptx"
    deck.write_bytes(b"x")
    built = time.time() - 60
    (job / "index.json").write_text(json.dumps({"deck": str(deck), "t": built, "images": ["slide_01.png"], "slides": 1}))
    drawn = []

    def draw(d, out):
        drawn.append(d)
        (out / "index.json").write_text(json.dumps({"deck": str(d), "t": time.time(), "images": ["slide_01.png", "slide_02.png"], "slides": 2}))
    monkeypatch.setattr(OJ, "scratch_root", lambda s: tmp_path)
    monkeypatch.setattr(OJ, "_draw_slides", draw)
    os.utime(deck, (built, built))
    assert len(OJ.turn_previews("c", 0)[0]["images"]) == 1 and not drawn
    os.utime(deck, (built + 30, built + 30))
    got = OJ.turn_previews("c", 0)[0]
    assert got["slides"] == 2 and len(got["images"]) == 2 and len(drawn) == 1
    OJ.turn_previews("c", 0)
    assert len(drawn) == 1
