"""Time pages (docs/plan/swarm/brief.md 8.1 and 8.2, DK7): timelines and Gantt plans drawn from their dates.

What a program can see of a good time page: marks stand where their dates are, the line of time runs across the page,
nothing the slide says is left out, and owners, dependencies, phases and today are drawn when they are given.

Fields read here, all optional: timeline part {"today": date, "phases": [{"label", "start", "end"}], "milestones":
[{"date", "label", "text", "owner"}]}; gantt {"today": period or date, "rows": [{..., "owner", "after": [labels of the
rows it waits for]}]}, where start, end, at and today may also be calendar dates inside the periods.
Names: a milestone's mark is ov_RoadMark<part>_<n>, a bar ov_GBar..., the today line has "Today" in its name."""
import json
import re
from datetime import date
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.enum.text import MSO_ANCHOR

from engines.forge import render as R

SRC = {"text": "Programme office, December 2026"}
WIDTH = R.RIGHT - R.LEFT
IN = 914400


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
    return [sh for sh in sl.shapes if re.search(pattern, sh.name)]


def _marks(sl):
    """Centre of each milestone's mark, in the order of the milestones."""
    out = {}
    for sh in _named(sl, r"^ov_(RoadMark|TLDot)\d+_\d+$"):
        x, y, w, h = _in(sh)
        out[int(sh.name.rsplit("_", 1)[1])] = (x + w / 2, y + h / 2)
    return [out[k] for k in sorted(out)]


def _words(sl):
    return " | ".join(re.sub(r"\s+", " ", sh.text_frame.text) for sh in sl.shapes if sh.has_text_frame)


# ------------------------------------------------------------------ timelines to scale
def _days(*ds):
    return [date(*d).toordinal() for d in ds]


SCALED = {
    "months": ([("Month 0", "Sign the co-manufacturer"), ("Month 9", "Launch in 1,200 stores"),
                ("Month 15", "Add online sales"), ("Month 24", "Decide on the plant")], [0, 9, 15, 24]),
    "weeks": ([("Week 1", "Book the garden and the band"), ("Week 2", "Send 120 invitations"),
               ("Week 6", "Confirm the menu"), ("Week 8", "The wedding day")], [1, 2, 6, 8]),
    "history": ([("1475", "First coffee house"), ("1645", "Coffee reaches Venice"), ("1773", "Boston drops tea"),
                 ("1901", "Instant coffee is patented"), ("2002", "Fairtrade goes worldwide")],
                [1475, 1645, 1773, 1901, 2002]),
    "days": ([("3 Aug 2026", "File the application"), ("21 Sep 2026", "Answer the questions"),
              ("12 Oct 2026", "Site inspection"), ("30 Dec 2026", "Licence granted")],
             _days((2026, 8, 3), (2026, 9, 21), (2026, 10, 12), (2026, 12, 30))),
    "quarters with words": ([("Q1 2027", "Design freeze", "Three concepts tested with 24 users"),
                             ("Q2 2027", "Tooling ordered", "$1.8M committed, 14 weeks to deliver"),
                             ("Q4 2027", "First shipment", "20,000 units to Germany and France")], [1, 2, 4]),
    "months with words": ([("Month 1", "Sign the contractor", "A fixed price of $42M"),
                           ("Month 3", "Close ward B", "Move 38 beds to the east building"),
                           ("Month 26", "Hand over the building", "The city signs the fire and gas tests"),
                           ("Month 30", "Admit the first patients", "Two floors first")], [1, 3, 26, 30]),
}


@pytest.mark.parametrize("case", list(SCALED))
def test_milestones_stand_where_their_dates_are(tmp_path, case):
    """Months 0, 9, 15 and 24 stood at equal distances, so the page said that every step takes as long."""
    ms, at = SCALED[case]
    _, sl = _draw(tmp_path, _timeline(ms))
    pts = _marks(sl)
    assert len(pts) == len(ms)
    axis = max((0, 1), key=lambda a: abs(pts[-1][a] - pts[0][a]))
    pos = [(p[axis] - pts[0][axis]) / (pts[-1][axis] - pts[0][axis]) for p in pts]
    want = [(v - at[0]) / (at[-1] - at[0]) for v in at]
    assert max(abs(a - b) for a, b in zip(pos, want)) <= 0.03, (pos, want)


def test_an_arabic_timeline_is_to_scale_from_right_to_left(tmp_path):
    s = _timeline([("الشهر 0", "توقيع عقد التصنيع"), ("الشهر 9", "الإطلاق في 1,200 متجر"),
                   ("الشهر 15", "إضافة البيع الإلكتروني"), ("الشهر 24", "قرار بناء المصنع")], heading="خارطة الطريق")
    s.update(title="تصل الخطة إلى قرار المصنع خلال 24 شهرا", source={"text": "مكتب البرنامج"})
    _, sl = _draw(tmp_path, s)
    xs = [p[0] for p in _marks(sl)]
    assert xs == sorted(xs, reverse=True)
    pos = [(xs[0] - x) / (xs[0] - xs[-1]) for x in xs]
    assert max(abs(a - b) for a, b in zip(pos, (0, 9 / 24, 15 / 24, 1))) <= 0.03, pos


@pytest.mark.parametrize("case", ["months", "weeks", "history", "days"])
def test_the_line_of_time_ends_where_the_time_ends(tmp_path, case):
    """The last milestone stood at 60% of the page and the line ran on with nothing on it."""
    _, sl = _draw(tmp_path, _timeline(SCALED[case][0]))
    xs = [p[0] for p in _marks(sl)]
    assert max(xs) - min(xs) >= 0.8 * WIDTH, [round(x, 2) for x in xs]


def test_a_roadmap_of_years_runs_across_the_page(tmp_path):
    """Three years came out as three lines of text down the left half of the page. Each year is a phase: together they
    take the width."""
    _, sl = _draw(tmp_path, _timeline([("2026", "Launch the SME unit and start automation"),
                                       ("2027", "Close the first 20 branches and launch digital deposits"),
                                       ("2028", "Reach 55% cost-to-income and 12.7% ROE")]))
    drawn = [_in(sh) for sh in _named(sl, r"^ov_(Road|TL|Phase|Timeline)(?!Rule|Text|Date|Label)")]
    assert drawn
    assert max(x + w for x, _, w, _ in drawn) - min(x for x, *_ in drawn) >= 0.8 * WIDTH, drawn


@pytest.mark.parametrize("n", (7, 8))
def test_no_milestone_is_left_out(tmp_path, n):
    """The seventh of seven dates, the go-live the title is about, went to the speaker notes without a word."""
    ms = [("12 Jan 2027", "Kick-off"), ("29 Jan 2027", "Data map agreed"), ("5 Mar 2027", "Test system ready"),
          ("26 Mar 2027", "First parallel run"), ("30 Apr 2027", "Second parallel run"), ("28 May 2027", "Go or no-go"),
          ("1 Jul 2027", "First live payroll"), ("30 Sep 2027", "Old system off")][:n]
    _, sl = _draw(tmp_path, _timeline(ms))
    words = _words(sl)
    assert [lb for _, lb in ms if lb not in words] == []


def test_names_on_one_side_of_the_line_start_at_one_height(tmp_path):
    """Under the line a one-line name hung a line lower than its two-line neighbour, date and all."""
    _, sl = _draw(tmp_path, _timeline([("2020", "Open"), ("2021", "Coffee reaches Venice"), ("2022", "Close"),
                                       ("2023", "Fairtrade label goes worldwide in every country and in every large shop "
                                                "on five continents"), ("2024", "End")]))
    line = max(y for _, y in _marks(sl))
    seen = set()
    for sh in sl.shapes:
        if sh.has_text_frame and re.search(r"\b202\d\b", sh.text_frame.text) and sh.top / IN > line:
            assert sh.text_frame.vertical_anchor != MSO_ANCHOR.BOTTOM, sh.name
            seen.add(round(sh.top / IN, 1))
    assert len(seen) <= 1, seen


def test_the_stems_run_under_the_marks(tmp_path):
    """The stems below the line were drawn over the lower half of their diamonds."""
    _, sl = _draw(tmp_path, _timeline(SCALED["months"][0]))
    shapes = list(sl.shapes)
    for k, sh in enumerate(shapes):
        if not re.match(r"ov_RoadStem", sh.name):
            continue
        x, y, w, h = _in(sh)
        over = [m.name for m in shapes[:k] if re.match(r"ov_RoadMark", m.name) and _in(m)[0] < x < _in(m)[0] + _in(m)[2]
                and y < _in(m)[1] + _in(m)[3] - 0.02 and y + h > _in(m)[1] + 0.02]
        assert over == [], (sh.name, over)


@pytest.mark.parametrize("ms", [
    [("14 March 2027", "The regulator rules"), ("30 June 2027", "Shareholders vote")],
    SCALED["months"][0],
    [("2026", "Start the SME unit"), ("2027", "Close 20 branches"), ("2028", "Reach 55% cost-to-income")]])
def test_the_heading_stays_under_the_title(tmp_path, ms):
    """The heading moved down the page as the dates became fewer: 0.1 inch under the rule on one slide, 1.4 on the next."""
    _, sl = _draw(tmp_path, _timeline(ms))
    head = next(sh for sh in sl.shapes if sh.has_text_frame and sh.text_frame.text.strip() == "Plan")
    assert head.top / IN - R.BODY_Y <= 0.2, head.top / IN


# ------------------------------------------------------------------ owners, phases, today
OWNED = [{"date": "3 Aug 2026", "label": "File the application", "owner": "Legal"},
         {"date": "21 Sep 2026", "label": "Answer the regulator", "owner": "Compliance"},
         {"date": "12 Oct 2026", "label": "Site inspection", "owner": "Operations"},
         {"date": "30 Oct 2026", "label": "Licence granted", "owner": "Chief executive"}]


def test_a_timeline_names_the_owner_of_each_milestone(tmp_path):
    _, sl = _draw(tmp_path, _timeline(OWNED))
    words = _words(sl)
    assert [m["owner"] for m in OWNED if m["owner"] not in words] == []


def _today_x(sl):
    lines = [_in(sh) for sh in _named(sl, "Today") if sh.width / IN < 0.1]
    assert lines and "today" in _words(sl).lower(), "no today line"
    return lines[0][0] + lines[0][2] / 2


def test_a_timeline_marks_today_at_its_date(tmp_path):
    _, sl = _draw(tmp_path, _timeline(OWNED, today="28 Sep 2026"))
    x, xs = _today_x(sl), [p[0] for p in _marks(sl)]
    a, t, b = _days((2026, 9, 21), (2026, 9, 28), (2026, 10, 12))
    assert abs((x - xs[1]) / (xs[2] - xs[1]) - (t - a) / (b - a)) <= 0.08


def test_a_timeline_draws_its_phases_over_their_dates(tmp_path):
    _, sl = _draw(tmp_path, _timeline(OWNED, phases=[{"label": "Prepare", "start": "3 Aug 2026", "end": "21 Sep 2026"},
                                                     {"label": "Review", "start": "21 Sep 2026", "end": "30 Oct 2026"}]))
    ph = [[_in(sh) for sh in sl.shapes if sh.has_text_frame and sh.text_frame.text.strip() == t] for t in ("Prepare", "Review")]
    assert all(ph), "phases are not on the slide"
    (ax, _, aw, _), (bx, _, bw, _) = ph[0][0], ph[1][0]
    assert abs(aw / (aw + bw) - 49 / 88) <= 0.05 and abs(bx - (ax + aw)) <= 0.1


# ------------------------------------------------------------------ Gantt plans
Q = ["Q1 26", "Q2 26", "Q3 26", "Q4 26", "Q1 27", "Q2 27", "Q3 27", "Q4 27"]
BANK = [{"label": "Choose the vendor", "start": 0, "end": 1, "owner": "Procurement"},
        {"label": "Map the data", "start": 2, "end": 2, "owner": "Data office", "after": ["Choose the vendor"]},
        {"label": "Build interfaces", "start": 3, "end": 4, "owner": "Technology", "after": ["Map the data"]},
        {"label": "Test with 40 branches", "start": 5, "end": 5, "owner": "Operations", "after": ["Build interfaces"]}]


def test_a_gantt_names_the_owner_of_each_row(tmp_path):
    _, sl = _draw(tmp_path, _gantt(Q, BANK))
    words = _words(sl)
    assert [r["owner"] for r in BANK if r["owner"] not in words] == []


def test_a_gantt_joins_a_row_to_the_rows_it_waits_for(tmp_path):
    """Real connectors, held by both bars, so that they follow when a bar is moved."""
    _, sl = _draw(tmp_path, _gantt(Q, BANK))
    bars = sorted(_named(sl, r"^ov_GBar"), key=lambda sh: sh.top)
    ids = [str(b.shape_id) for b in bars]
    ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    held = {(a.get("id"), b.get("id")) for sh in sl.shapes if sh._element.tag.endswith("cxnSp")
            for a in sh._element.iter(ns + "stCxn") for b in sh._element.iter(ns + "endCxn")}
    assert set(zip(ids, ids[1:])) <= held, held


def test_a_gantt_marks_today_in_its_period(tmp_path):
    _, sl = _draw(tmp_path, _gantt(Q, BANK, today="Q2 27"))
    x = _today_x(sl)
    hx, _, hw, _ = next(_in(sh) for sh in _named(sl, r"^ov_GHead") if sh.text_frame.text == "Q2 27")
    assert hx - 0.02 <= x <= hx + hw + 0.02


AUDIT = [{"label": "Collect documents", "start": "4 Jan 2027", "end": "22 Jan 2027"},
         {"label": "Field work", "start": "25 Jan 2027", "end": "26 Feb 2027"},
         {"label": "Draft report", "start": "1 Mar 2027", "end": "12 Mar 2027"}]


def test_a_gantt_takes_calendar_dates_inside_its_periods(tmp_path):
    """"4 Jan 2027" under the period "Jan 2027" was refused and the plan became a numbered list of its own fields."""
    r, sl = _draw(tmp_path, _gantt(["Jan 2027", "Feb 2027", "Mar 2027"], AUDIT))
    assert r["errors"] == []
    bars = [_in(sh) for sh in sorted(_named(sl, r"^ov_GBar"), key=lambda sh: sh.top)]
    head = {sh.text_frame.text: _in(sh) for sh in _named(sl, r"^ov_GHead")}
    assert len(bars) == 3
    x, _, w, _ = head["Jan 2027"]
    assert abs((bars[1][0] - x) / w - 24 / 31) <= 0.06                 # 25 January: 24 of 31 days in
    x, _, w, _ = head["Feb 2027"]
    assert abs((bars[1][0] + bars[1][2] - x) / w - 26 / 28) <= 0.06    # the end of 26 February


def test_a_plan_that_cannot_be_drawn_stays_on_its_page(tmp_path):
    """The words of a refused plan ran through the source line and off the slide, its period names among them as points."""
    rows = [dict(r, start="soon", end="later", owner="Finance") for r in AUDIT] + [{"label": "Sign-off", "start": "x", "end": "y"}]
    _, sl = _draw(tmp_path, _gantt(["Jan 2027", "Feb 2027", "Mar 2027"], rows))
    body = [sh for sh in sl.shapes if not re.match(r"(?i)title|source|firm|page|foot", sh.name)]
    assert max(sh.top / IN + sh.height / IN for sh in body) <= R.FOOT_RULE_Y + 0.02
    leads = [sh.text_frame.text.strip() for sh in sl.shapes if sh.has_text_frame]
    assert "Jan 2027" not in leads and "soon" not in leads


def test_a_short_plan_fills_the_body(tmp_path):
    """A plan of three rows ended a fifth of the page above the foot."""
    _, sl = _draw(tmp_path, _gantt([f"Wk {k}" for k in range(1, 10)], [
        {"label": "Pack and label", "start": 0, "end": 2}, {"label": "Fit out the new floor", "start": 1, "end": 6},
        {"label": "Move 180 desks", "start": 7, "end": 8, "highlight": True}]))
    g = [_in(sh) for sh in _named(sl, r"^ov_G")]
    top, low = min(b[1] for b in g), max(b[1] + b[3] for b in g)
    assert low - top >= 0.85 * (R.BODY_B - R.BODY_Y - 0.4), (top, low)


def _named_milestones(tmp_path):
    _, sl = _draw(tmp_path, _gantt(Q[:6], [
        {"label": "Hire and train the team", "start": 0, "end": 2, "milestones": [{"at": 2, "label": "Team ready"}]},
        {"label": "Run the pilot", "start": 2, "end": 4},
        {"label": "Decide on the rollout", "start": 4, "end": 5, "milestones": [{"at": 5, "label": "Board approves"}]}]))
    marks = sorted((_in(sh) for sh in _named(sl, r"^ov_GMilestone")), key=lambda b: b[1])
    labels = [next(_in(sh) for sh in sl.shapes if sh.has_text_frame and sh.text_frame.text.strip() == t)
              for t in ("Team ready", "Board approves")]
    return sl, marks, labels


def test_a_milestone_stands_beside_its_name(tmp_path):
    """The diamond stood in the middle of the bar and its name past the far end of it, up to a period away."""
    _, marks, labels = _named_milestones(tmp_path)
    for (mx, _, mw, _), (lx, _, lw, _) in zip(marks, labels):
        assert max(lx - (mx + mw), mx - (lx + lw)) <= 0.3, (mx, lx, lw)


def test_a_milestone_name_does_not_erase_the_grid(tmp_path):
    """The white box behind a name was as high as its row and cut the lines above and below it."""
    sl, _, labels = _named_milestones(tmp_path)
    rules = [_in(sh)[1] for sh in _named(sl, r"^ov_G(Row|TopRule)")]
    for _, y, _, h in labels:
        assert not [r for r in rules if y - 0.005 <= r <= y + h + 0.005], (y, h, rules)


# ------------------------------------------------------------------ what the writer is told, and the library
def test_the_writer_is_told_about_owners_dependencies_phases_and_today():
    from engines.forge import build as B
    gantt = B._ARCH.split("gantt: ", 1)[1].split("issue_tree:", 1)[0]
    line = B._ARCH.split("timeline {", 1)[1].split("matrix2x2", 1)[0]
    assert [w for w in ('"owner"', '"after"', '"today"') if w not in gantt] == []
    assert [w for w in ('"owner"', '"phases"', '"today"') if w not in line] == []
    schema = json.loads((Path(R.__file__).parent / "schemas" / "slide.schema.json").read_text())
    assert [w for w in ("owner", "after") if w not in schema["properties"]["rows"]["description"]] == []


def test_a_library_layout_never_spaces_uneven_dates_evenly():
    """A layout holds words, never positions: its marks are as far apart as it was drawn, whatever the dates say."""
    from engines.forge import library_pick as LP
    s = _timeline([("Q1 2027", "Design freeze"), ("Q2 2027", "Tooling ordered"), ("Q4 2027", "First shipment")])
    s["title"] = "The product ships in the fourth quarter"
    assert LP.choose(s) is None


# ------------------------------------------------------------------ found by eye while drawing them
def _ends(c):
    """Where a connector starts and ends on the page, its turn and flips applied as PowerPoint does."""
    xf = next(c._element.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}xfrm"))
    x, y, w, h = _in(c)
    out = []
    for px, py in ((-w / 2, -h / 2), (w / 2, h / 2)):
        px, py = px * (-1 if xf.get("flipH") == "1" else 1), py * (-1 if xf.get("flipV") == "1" else 1)
        for _ in range(int(xf.get("rot") or 0) // 5400000):
            px, py = -py, px
        out.append((x + w / 2 + px, y + h / 2 + py))
    return out


@pytest.mark.parametrize("arabic", [False, True])
def test_a_wait_runs_from_the_foot_of_one_bar_to_the_next(tmp_path, arabic):
    """On a mirrored page the lines moved with the bars but were not turned over: they ran away from them."""
    names = ("اختيار المورد", "بناء النظام", "التشغيل الكامل") if arabic else ("Choose the vendor", "Build it", "Go live")
    periods = [f"الربع {k}" for k in (1, 2, 3, 4)] if arabic else ["Q1 27", "Q2 27", "Q3 27", "Q4 27"]
    _, sl = _draw(tmp_path, _gantt(periods, [
        {"label": names[0], "start": 0, "end": 0}, {"label": names[1], "start": 1, "end": 2, "after": [names[0]]},
        {"label": names[2], "start": 2, "end": 3, "after": [names[1]]}], title="ينتهي المشروع في الربع الرابع" if arabic else "It ends in Q4"))
    bars = {sh.shape_id: _in(sh) for sh in _named(sl, "^ov_GBar")}
    waits = _named(sl, "^ov_GAfter")
    assert len(waits) == 2
    for c in waits:
        ids = [int(next(c._element.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}" + k)).get("id")) for k in ("stCxn", "endCxn")]
        for (px, py), k in zip(_ends(c), ids):
            x, y, w, h = bars[k]
            assert min(abs(px - x), abs(px - x - w), abs(px - x - w / 2)) < 0.03 and y - 0.03 <= py <= y + h + 0.03, (px, py, bars[k])


def test_a_plan_that_cannot_be_drawn_is_a_table_of_its_tasks(tmp_path):
    s = _gantt(["Q1 27", "Q2 27", "Q3 27"], [{"label": "Choose the vendor", "start": 0, "end": 1, "owner": "Procurement"},
                                              {"label": "Build it", "start": "Q9 27", "end": "Q9 27"}])
    s = {"archetype": "grid", "layout": "full", "title": s["title"], "source": SRC,
         "parts": [{"type": "gantt", "heading": "Work plan", "periods": s["periods"], "rows": s["rows"]}]}
    _, sl = _draw(tmp_path, s)
    tb = next(sh.table for sh in sl.shapes if sh.has_table)
    assert [[c.text for c in r.cells] for r in tb.rows] == [
        ["Task", "Start", "End", "Owner"], ["Choose the vendor", "Q1 27", "Q2 27", "Procurement"], ["Build it", "Q9 27", "Q9 27", "-"]]


def test_phase_arrows_and_a_callout_keep_their_shape_side_by_side(tmp_path):
    """The step that spreads a thin page made the arrows higher, their points longer, and "Q4 2026" took two lines; the
    callout's sign stayed behind when its box grew."""
    s = _timeline([("Q4 2026", "Permit filed"), ("2027", "Construction and review"), ("2028", "Revenue reaches $400M")])
    s.update(layout="halves_v", parts=[*s["parts"], {"type": "callout", "heading": "Main risk",
             "text": "24 critical roles hold knowledge of large claims. Secure their retention before any announcement."}])
    _, sl = _draw(tmp_path, s)
    box, sign = (_in(_named(sl, p)[0]) for p in ("^Callout", "^ov_BannerIcon"))
    assert abs(box[1] + box[3] / 2 - sign[1] - sign[3] / 2) < 0.03, (box, sign)
    marks = _named(sl, "^ov_RoadMark")
    assert len(marks) == 3 and all(sh.height / IN <= 0.65 for sh in marks)
    for sh in marks:
        assert R._need_w(sh.text_frame.text, sh.text_frame.paragraphs[0].runs[0].font.size.pt, True) <= \
            sh.width / IN - sh.text_frame.margin_left / IN - sh.text_frame.margin_right / IN


@pytest.mark.parametrize("dates,months", [(("Nov 26", "Jan 27"), True), (("Mar 5", "Mar 26"), False), (("Nov 26", "Dec 14"), False)])
def test_a_month_and_two_figures_is_read_as_the_writer_means_it(dates, months):
    from engines.forge import timescale as TS
    assert {s.unit for s in TS.read_all(dates)} == {"month" if months else "day"}


def test_the_word_today_stands_clear_of_the_heading(tmp_path):
    """With every name under the band, "Today" was written over the band and across the heading's own line."""
    s = _timeline([("Jan 2026", "Diagnostic complete"), {"date": "Mar 2026", "label": "Corridors approved", "owner": "CEO"},
                   ("Sep 2026", "Pilot readout"), ("Jan 2027", "National launch")], today="Jun 2026")
    s.update(layout="halves", look="boxed", parts=[*s["parts"], {"type": "text", "heading": "Why it matters", "bullets": [
        "Two regions carry most of the gap", "Discounts grew faster than prices", "The pilot covers 14% of sales"]}])
    _, sl = _draw(tmp_path, s)
    word = _in(_named(sl, "^ov_RoadTodayText")[0])
    heads = [_in(sh) for sh in _named(sl, "^(ov_)?Heading")]
    assert heads and not [h for h in heads if h[1] - 0.01 < word[1] + word[3] and word[1] < h[1] + h[3] + 0.01
                          and h[0] < word[0] + word[2] and word[0] < h[0] + h[2]], (word, heads)


def test_a_milestone_on_the_highlighted_bar_has_a_colour_of_its_own(tmp_path):
    _, sl = _draw(tmp_path, _gantt(["Q1 27", "Q2 27", "Q3 27", "Q4 27"], [
        {"label": "Build it", "start": 0, "end": 2}, {"label": "Go live", "start": 3, "end": 3, "highlight": True,
                                                      "milestones": [{"at": 3, "label": "Old system off"}]}]))
    bar = max(_named(sl, "^ov_GBar"), key=lambda sh: sh.top)
    mark = _named(sl, "^ov_GMilestone")[0]
    assert mark.fill.fore_color.theme_color != bar.fill.fore_color.theme_color


def test_an_arabic_workstream_name_has_room_for_its_longest_word(tmp_path):
    """The Arabic face sets wider than it measures: a name of one word broke in the middle of it."""
    s = _gantt([f"الربع {k}" for k in (1, 2, 3, 4)], [
        {"label": "اختيار المورد", "start": 0, "end": 0, "group": "الإعداد", "owner": "المشتريات"},
        {"label": "التشغيل الكامل", "start": 3, "end": 3, "group": "التشغيل", "owner": "التقنية"}], title="ينتهي المشروع في الربع الرابع")
    _, sl = _draw(tmp_path, s)
    cells = _named(sl, "^ov_(GGroup|GOwner)")
    assert len(cells) >= 4
    for sh in cells:
        f, r = sh.text_frame, sh.text_frame.paragraphs[0].runs[0]
        room = (sh.width - f.margin_left - f.margin_right) / IN
        assert max(R._need_w(v, r.font.size.pt, bool(r.font.bold)) for v in f.text.split()) * 1.06 <= room, f.text
