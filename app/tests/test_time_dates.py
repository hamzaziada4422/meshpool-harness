"""How the dates of a time page are read together (engines/forge/timescale.py), and what the page draws from them: no year
the slide does not say, no bar or phase in the wrong year, equal steps when a date can mean two things."""
import re
from datetime import date

import pytest
from pptx import Presentation

from engines.forge import render as R
from engines.forge import timepage as TP
from engines.forge import timescale as TS
from engines.forge.diagrams import gantt as G

IN = 914400
SRC = {"text": "Programme office, December 2026"}


def _time(dates, phases=(), today=None):
    notes = {}
    part = {"today": today, "phases": [dict(zip(("label", "start", "end"), p)) for p in phases]}
    return TP._Time(part, [{"date": d, "label": "x"} for d in dates], notes), notes


def _draw(tmp_path, slide):
    out = tmp_path / "d.pptx"
    r = R.render([dict(slide, id="s1", node="n1", library=False)], str(out), carry=False, density="balanced")
    return r, Presentation(str(out)).slides[0]


def _timeline(ms, **part):
    return {"archetype": "grid", "layout": "full", "look": "minimal", "title": "The plan is on track", "source": SRC,
            "parts": [dict({"type": "timeline", "heading": "Plan", "milestones": [
                m if isinstance(m, dict) else dict(zip(("date", "label", "text"), m)) for m in ms]}, **part)]}


def _gantt(periods, rows, **kw):
    return dict({"archetype": "gantt", "title": "The plan is on track", "subtitle": "Work plan", "periods": periods,
                 "rows": rows, "source": SRC}, **kw)


def _in(sh):
    return sh.left / IN, sh.top / IN, sh.width / IN, sh.height / IN


def _named(sl, pattern):
    return [sh for sh in sl.shapes if re.search(pattern, sh.name or "")]


def _months(spans):
    return [(d.year, d.month) for d in (date.fromordinal(int(s.a)) for s in spans)]


# ------------------------------------------------------------------ years
@pytest.mark.parametrize("dates", [("Jan", "Mar", "Jul", "Dec"), ("Q1", "Q2", "Q4"), ("Oct", "Nov", "Jan", "Sep"), ("5 May", "12 Jun", "30 Nov"),
                                   ("يناير", "مارس", "ديسمبر")])
def test_a_year_the_slide_does_not_say_is_never_printed(dates):
    """The scale read "Q1 2001, Q2 2001": the year the reader used for its sums."""
    t, _ = _time(dates)
    assert t.ticks and not [w for _, w in t.ticks if re.search(r"\d{3}", w)], t.ticks


def test_today_names_the_year_of_dates_without_one():
    t, notes = _time(["Jan", "Mar", "Jul", "Dec"], today="15 May 2026")
    assert _months(t.spans) == [(2026, 1), (2026, 3), (2026, 7), (2026, 12)]
    assert t.at[1] < t.today < t.at[2] and not notes.get("_qa")
    t, _ = _time(["Oct", "Dec", "Mar"], today="15 Jan 2027")
    assert _months(t.spans)[0] == (2026, 10) and t.at[1] < t.today < t.at[2]


@pytest.mark.parametrize("dates", [("Mar 26", "Jun 27", "Dec 28"), ("Jan 24", "Jun 25", "Dec 26"), ("Nov 26", "Nov 27"), ("Mar 15", "Jun 15"),
                                   ("Jun 30", "Sep 30"), ("Mar 14", "Jun 16", "Sep 19")])
def test_dates_that_can_mean_two_things_keep_equal_steps_and_no_scale(dates):
    t, _ = _time(dates)
    assert t.ticks == [] and t.at == [k / (len(dates) - 1) for k in range(len(dates))]


@pytest.mark.parametrize("dates,others,unit", [
    (["Mar 26", "Jun 27", "Dec 28"], ["Q1 2026", "Q4 2028"], "month"),      # the slide names those years elsewhere
    (["Mar 26", "Jun 27", "Dec 28"], ["Mar 5"], "day"),                      # and here it writes days this way
    (["Sep 26", "Dec 26", "Mar 27"], [], "month"), (["Jan-Mar 26", "Apr-Jun 26"], [], "month"), (["Mar 45", "Jun 47"], [], "month"),
    (["Sep 10", "Sep 15", "Oct 12"], [], "day"), (["Mar 26-28", "Apr 26"], [], "day")])
def test_the_rest_of_the_slide_says_what_mar_26_means(dates, others, unit):
    assert {s.unit for s in TS.read_all(dates, others)} == {unit}


@pytest.mark.parametrize("dates,phases,today,want", [
    (["Sep 26", "Dec 26", "Mar 27", "Jun 27"], [("Design", "Sep 26", "Dec 26"), ("Build", "Jan 27", "Jun 27")], "Jan 27", (2026, 9, 2027, 6)),
    (["Oct 2026", "Jan 2027", "Apr 2027"], [("Design", "Oct", "Dec"), ("Build", "Jan", "Apr")], "Feb", (2026, 10, 2027, 4))])
def test_phases_and_today_are_in_the_year_of_the_plan(dates, phases, today, want):
    """Each was read alone with the first milestone's year: the second phase stood before the first."""
    t, notes = _time(dates, phases, today)
    assert not notes.get("_qa")
    (a0, b0, n0), (a1, b1, n1) = t.phases
    assert (n0, n1) == ("Design", "Build") and a0 == 0.0 and abs(b0 - a1) < 0.01 and b1 == 1.0
    assert a1 < t.today < t.at[-1]
    lo, hi = date(want[0], want[1], 1).toordinal(), date(want[2], want[3] + 1, 1).toordinal()
    assert abs(a1 - (date(2027, 1, 1).toordinal() - lo) / (hi - lo)) < 0.01


def test_a_month_that_falls_twice_in_the_plan_is_not_guessed():
    t, notes = _time(["Jan 2026", "Dec 2027"], [("Build", "Mar", "Jun")], "May")
    assert t.phases == [] and t.today is None and len(notes["_qa"]) == 2
    t, _ = _time(["Jan 2026", "Dec 2027"], [("Build", "Nov 2026", "Feb")])       # but one end that says its year settles the other
    assert abs(t.phases[0][1] - t.phases[0][0] - 4 / 24) < 0.02


# ------------------------------------------------------------------ counts
@pytest.mark.parametrize("dates,at", [(("Day -7", "Day 7", "Day 30"), (-7, 7, 30)), (("Month -1", "Month 1", "Month 6"), (-1, 1, 6)),
                                      (("D-30", "D-7", "D+10"), (-30, -7, 10)), (("Week \u22124", "Week 0", "Week 2"), (-4, 0, 2)),
                                      (("Day-30", "Day-7", "Day 0"), (-30, -7, 0)), (("Day-1", "Day-30", "Day-90"), (1, 30, 90)),
                                      (("Year 0", "Year 1", "Year 5"), (0, 1, 5))])
def test_a_count_before_the_start_is_negative(dates, at):
    """"Day -7" and "Day 7" stood on one spot, and the scale read "Day - 10, Day - 15"."""
    t, _ = _time(dates)
    assert max(abs(a - (v - at[0]) / (at[-1] - at[0])) for a, v in zip(t.at, at)) < 0.01, t.at
    said = [int(re.search(r"-?\d+$", w).group()) for _, w in t.ticks]
    assert said == sorted(said) and all(at[0] <= v <= at[-1] for v in said) and not [w for _, w in t.ticks if "- " in w], t.ticks


# ------------------------------------------------------------------ one date, phases that meet
@pytest.mark.parametrize("part", [{}, {"today": "30 Jun 2027"}])
def test_a_timeline_of_one_date_is_drawn(tmp_path, part):
    """Nothing to divide by: the whole slide was lost, the text beside the timeline too."""
    s = _timeline([("30 Jun 2027", "Merger closes", "Both boards have approved")], **part)
    s.update(layout="halves", parts=[*s["parts"], {"type": "text", "heading": "What is left", "bullets": ["Tax ruling", "Staff consultation"]}])
    r, sl = _draw(tmp_path, s)
    words = " ".join(sh.text_frame.text for sh in sl.shapes if sh.has_text_frame)
    assert r["errors"] == [] and all(v in words for v in ("Merger closes", "30 Jun 2027", "Tax ruling"))
    assert len(_named(sl, "^ov_RoadMark")) == 1 and max(_in(_named(sl, "^ov_RoadBand")[0])[2:]) > 1.0


@pytest.mark.parametrize("dates,phases", [(("Jan 2027", "Mar 2027", "Dec 2027"), [("Prepare", "Jan 2027", "Mar 2027"), ("Build", "Mar 2027", "Dec 2027")]),
                                          (("Month 0", "Month 6", "Month 12"), [("Prepare", "Month 0", "Month 3"), ("Build", "Month 4", "Month 12")])])
def test_phases_that_follow_each_other_meet(dates, phases):
    """Both took all of March: two pale arrows on top of each other, one phase with two names."""
    t, _ = _time(dates, phases)
    (_, b, _n), (a, _b, _m) = t.phases
    assert abs(a - b) < 1e-9 and t.lanes == [0, 0]


def test_phases_at_the_same_time_stand_in_rows_of_their_own(tmp_path):
    ms = [("Jan 2027", "Start"), ("Jun 2027", "Pilot ends"), ("Dec 2027", "All sites live")]
    _, sl = _draw(tmp_path, _timeline(ms, phases=[{"label": "Design", "start": "Jan 2027", "end": "Jun 2027"},
                                                  {"label": "Hiring", "start": "Apr 2027", "end": "Sep 2027"},
                                                  {"label": "Roll-out", "start": "Jul 2027", "end": "Dec 2027"}]))
    ph = [_in(sh) for sh in _named(sl, "^ov_RoadPhase")]
    assert len(ph) == 3
    for j, (x, y, w, h) in enumerate(ph):
        for x1, y1, w1, h1 in ph[j + 1:]:
            assert x + w <= x1 + 0.01 or x1 + w1 <= x + 0.01 or y + h <= y1 + 0.01 or y1 + h1 <= y + 0.01, ph


def test_a_phase_arrow_has_room_for_its_own_date(tmp_path):
    """"Q3 2027" broke in two in the shortest arrow, beside neighbours on one line."""
    _, sl = _draw(tmp_path, _timeline([("Q1-Q2 2027", "Design", "Interviews in 12 sites"), ("Q3 2027", "Pilot", "Two sites run the new process"),
                                       ("Q4 2027-Q4 2028", "Roll-out", "Twelve sites in four waves of three")]))
    for sh in _named(sl, "^ov_RoadMark"):
        f = sh.text_frame
        room = (sh.width - f.margin_left - f.margin_right) / IN - sh.adjustments[0] * sh.height / IN / 2       # half its point is no room for words
        assert R._need_w(f.text, f.paragraphs[0].runs[0].font.size.pt, True) * 1.03 <= room, f.text


# ------------------------------------------------------------------ Gantt plans
Q8 = [f"Q{q} {y}" for y in (26, 27) for q in (1, 2, 3, 4)]


def _at(v, periods, side, rows=()):
    return G._when(v, periods, G._clock(periods, list(rows)), side)


def test_a_month_inside_quarters_is_in_its_own_year():
    """"Mar 27" was the 27th of March of the first year: the bar stood four quarters early and nothing said so."""
    assert _at("Mar 27", Q8, "start") == _at("Mar 2027", Q8, "start") and int(_at("Mar 27", Q8, "start")) == 4
    assert _at("Jun 27", Q8, "end") == _at("Jun 2027", Q8, "end") == 6.0
    assert _at("Jul 26", Q8, "start") == 2.0
    assert int(_at("Sep 5", ["Jul 26", "Aug 26", "Sep 26"], "start")) == 2       # and a day is still a day


def test_real_dates_stand_inside_months_written_with_two_figures(tmp_path):
    r, sl = _draw(tmp_path, _gantt(["Jul 26", "Aug 26", "Sep 26", "Oct 26"], [
        {"label": "Pack", "start": "Jul 26", "end": "Aug 26"}, {"label": "Move", "start": "12 Aug 2026", "end": "30 Sep 2026", "after": ["Pack"]},
        {"label": "Settle", "start": "Oct 26", "end": "Oct 26"}], today="1 Sep 2026"))
    assert r["errors"] == []
    bars = sorted((_in(sh) for sh in _named(sl, "^ov_GBar")), key=lambda b: b[1])
    head = {sh.text_frame.text: _in(sh) for sh in _named(sl, "^ov_GHead")}
    assert len(bars) == 3 and _named(sl, "^ov_GAfter") and _named(sl, "^ov_GToday")
    x, _, w, _ = head["Aug 26"]
    assert abs((bars[1][0] - x) / w - 11 / 31) < 0.04 and abs(bars[1][0] + bars[1][2] - head["Oct 26"][0]) < 0.05


@pytest.mark.parametrize("periods,start,end,want", [
    (["W1-2", "W3-4", "W5-6", "W7-8"], "Week 1", "Week 2", (0, 1)), (["W1-2", "W3-4", "W5-6", "W7-8"], "Week 3", "Week 4", (1, 2)),
    (["W1-2", "W3-4", "W5-6", "W7-8"], "Week 5", "Week 8", (2, 4)), (["Month 0-3", "Month 4-6", "Month 7-9"], "Month 4", "Month 9", (1, 3)),
    (["Month 0-3", "Month 4-6", "Month 7-9"], "Month 0", "Month 3", (0, 1)), (["5 Jan 2026", "12 Jan 2026", "19 Jan 2026"], "14 Jan 2026", "25 Jan 2026", (1 + 2 / 7, 3)),
    (["Jan 2027", "Mar 2027", "May 2027"], "Feb 2027", "Apr 2027", (31 / 59, 2)), (["Oct", "Nov", "Dec", "Jan"], "Nov", "15 Jan 2027", (1, 3 + 15 / 31))])
def test_a_bar_starts_when_its_first_period_starts(periods, start, end, want):
    """A counted start was taken at the end of its week: every bar began a week late. And a column headed "5 Jan" or
    "Jan, Mar" runs on to the next heading."""
    row = {"label": "x", "start": start, "end": end}
    got = G._ends(row, periods, G._clock(periods, [row]))
    assert max(abs(a - b) for a, b in zip(got, want)) < 0.01, got


@pytest.mark.parametrize("group", ["الموظفون", "المستفيدون"])
def test_an_arabic_workstream_name_stays_on_one_line(tmp_path, group):
    """The Arabic face that draws it can be a fifth wider than the one that measures it."""
    s = _gantt([f"الربع {k}" for k in (1, 2, 3, 4)], [
        {"label": "تنظيف بيانات الموردين", "start": 0, "end": 0, "group": "البيانات", "owner": "المشتريات"},
        {"label": "تدريب الموظفين", "start": 2, "end": 3, "group": group, "owner": "الموارد البشرية"}], title="ينتهي المشروع في الربع الرابع")
    _, sl = _draw(tmp_path, s)
    for sh in _named(sl, "^ov_(GGroup|GOwner)"):
        f, r = sh.text_frame, sh.text_frame.paragraphs[0].runs[0]
        room = (sh.width - f.margin_left - f.margin_right) / IN
        assert max(R._need_w(v, r.font.size.pt, bool(r.font.bold)) for v in f.text.split()) * 1.22 <= room, f.text


@pytest.mark.parametrize("dates,read", [(("26 Dec", "5 Jul", "22 Jun", "3 Jan"), False), (("Q3 2026", "Q4", "Q1", "Q2", "Q3", "Q4", "Q1"), True),
                                        (("Oct", "Nov", "Jan"), True)])
def test_dates_out_of_order_are_not_made_into_years(dates, read):
    """Four dates of one year in the wrong order were spread over four years."""
    assert bool(TS.read_all(dates)) == read


def test_today_is_drawn_before_the_only_date():
    t, notes = _time(["30 Jun 2027"], today="1 Mar 2027")
    assert t.at == [1.0] and t.today == 0.0 and t.ticks and not notes.get("_qa")


def test_a_bar_of_one_month_says_it_once(tmp_path):
    _, sl = _draw(tmp_path, _gantt(Q8, [{"label": "Build it", "start": "Q1 26", "end": "Q1 27"}, {"label": "Go live", "start": "Jun 27", "end": "Jun 27"}]))
    words = [sh.text_frame.text for sh in sl.shapes if sh.has_text_frame]
    assert "Jun 27" in words and not [w for w in words if "Jun 27 - " in w]
