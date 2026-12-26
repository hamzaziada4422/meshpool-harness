"""D6: the checker fails the engine's own good pages, and passes some bad ones. For each rule: ten pages it must let
through and ten it must stop, and the rule is right on at least 19 of the 20. The good pages (checker_cases.py) are drawn
by the engine and were looked at; the bad ones are the same pages spoiled after drawing, or pages that misquote their own
chart. Also here: the engine draws nothing that its own checker calls a drawing fault."""
import copy
import json
import re
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR
from pptx.util import Inches, Pt

import checker_cases as K
from engines.forge import table_check as TC
from engines.forge.common import soffice_convert
from engines.forge.render import render
from engines.forge.validate_pptx import know, load_rules, names_a_topic, validate

NEED = 0.95


def _draw(slides, path):
    r = render(copy.deepcopy(slides), str(path), carry=False, density="balanced")
    assert not r.get("errors"), r["errors"]
    return json.loads(Path(r["provenance"]).read_text())


def _failed(path, prov, check, draw=False, storyline=None, facts=()) -> dict:
    """{slide number: [messages]} of one check."""
    res = validate(str(path), know(load_rules(), list(facts)), provenance=prov, render=draw, density="balanced", storyline=storyline)
    out: dict = {}
    for f in res["failures"]:
        if f["check"] == check and f.get("status", "fail") == "fail":
            out.setdefault(f.get("slide"), []).append(f["message"])
    return out


@pytest.fixture(scope="module")
def good(tmp_path_factory):
    """Every good page in one deck, with its provenance map: {name: slide number}."""
    p = tmp_path_factory.mktemp("good") / "deck.pptx"
    prov = _draw(K.slides(*K.SLIDES), p)
    return p, prov, {k: i for i, k in enumerate(K.SLIDES, 1)}


def _spoil(good, tmp_path, how: dict):
    """The good deck with some pages spoiled: how = {name: fn(slide)}."""
    p, prov, no = good
    prs = Presentation(str(p))
    for k, fn in how.items():
        fn(prs.slides[no[k] - 1])
    out = tmp_path / "bad.pptx"
    prs.save(str(out))
    return out, prov


def _score(false_alarms: dict, missed: list, n: int):
    right = 1 - (len(false_alarms) + len(missed)) / n
    assert right >= NEED, f"right on {right:.0%} of {n} pages; stopped good pages {false_alarms}; let through bad pages {missed}"


def _rule(good, tmp_path, check, ok: list, how: dict):
    assert len(ok) == 10 and len(how) == 10
    p, prov, no = good
    f = _failed(p, prov, check)
    false = {k: f[no[k]][0][:140] for k in ok if no[k] in f}
    bad, prov = _spoil(good, tmp_path, how)
    f = _failed(bad, prov, check)
    _score(false, [k for k in how if no[k] not in f], 20)


# ---------------------------------------------------------------------------------------------- P7 off the grid
def _nudge(sl):
    """One text box, chart or table of the body, a tenth of an inch to the right of its column."""
    for sh in sl.shapes:
        if sh.top and sh.top > Inches(1.5) and not sh.name.startswith(("ov_", "Card", "Source", "Firm", "Heading", "Tab")) and \
                "Rule" not in sh.name and (sh.has_text_frame and sh.text_frame.text.strip() or sh.has_chart or sh.has_table) and \
                not sh.name.startswith("Action"):
            sh.left += Inches(0.1)
            return
    raise AssertionError("nothing to nudge")


def test_off_grid(good, tmp_path):
    ok = ["end_ward", "end_trip", "end_choir", "end_ar", "sum_club", "bridge_energy", "road_museum", "bar_library", "grid_shop", "table_ar"]
    _rule(good, tmp_path, "off_grid", ok, dict.fromkeys(
        ["end_ward", "end_trip", "bridge_staff", "bridge_clinic", "bar_library", "trend_farm", "arg_bus", "arg_blood", "grid_shop", "table_ar"], _nudge))


# ---------------------------------------------------------------------------------------------- P9 loose lines
def _line(x0, y0, x1, y1, pt):
    def fn(sl):
        c = sl.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x0), Inches(y0), Inches(x1), Inches(y1))
        c.name = "Straight Connector 77"
        c.line.width = Pt(pt)
        c.line.color.rgb = RGBColor(0x33, 0x33, 0x33)
    return fn


def test_decorative_line(good, tmp_path):
    ok = ["bridge_energy", "bridge_staff", "bridge_clinic", "road_museum", "road_garden", "trend_farm", "arg_bus", "end_ward", "sum_club", "tiles_app"]
    _rule(good, tmp_path, "decorative_line", ok, {
        "bridge_energy": _line(9, 1.7, 12, 2.3, 1), "bridge_staff": _line(0.8, 6.2, 4.6, 6.2, 4), "road_museum": _line(8, 1.8, 12, 3.0, 2),
        "road_garden": _line(12.5, 3.5, 12.5, 6.5, 3), "end_ward": _line(5, 6.8, 8, 5.9, 1), "sum_club": _line(1, 6.8, 12, 6.8, 6),
        "bar_library": _line(8, 6.6, 12, 5.8, 0.75), "trend_farm": _line(0.8, 6.0, 4.5, 6.0, 3), "words_only": _line(2, 6.8, 5, 6.2, 1.5),
        "table_ar": _line(10, 6.6, 12.5, 6.0, 1)})


# ---------------------------------------------------------------------------------------------- P13 a figure with no source
def _retype(old, new):
    """A figure changed by hand after the page was drawn: nothing on record holds the new one."""
    def fn(sl):
        for sh in sl.shapes:
            for p in sh.text_frame.paragraphs if sh.has_text_frame else ():
                if old in p.text:
                    t = p.text.replace(old, new)
                    for r in p.runs[1:]:
                        r.text = ""
                    p.runs[0].text = t
                    return
        raise AssertionError(f"{old} is not on the page")
    return fn


def _note(text):
    def fn(sl):
        tb = sl.shapes.add_textbox(Inches(5), Inches(6.5), Inches(3), Inches(0.35))
        tb.text_frame.text = text
    return fn


NO_SOURCE = [
    {"archetype": "text_matrix", "title": "Three habits cut the heating bill", "columns": ["Habit", "Saving"], "rows": [
        {"label": "Doors", "cells": ["Shut doors save $1,870 a year"]}, {"label": "Timers", "cells": ["Timers save 23.4% at night"]},
        {"label": "Vents", "cells": ["Clean vents save $640"]}]},
    {"archetype": "cover", "title": "How we lost $7.7M in one summer", "subtitle": "Note to the owners", "date": "May 2026"},
]


def test_unsourced_number(good, tmp_path):
    """A figure is sourced when its own text, its block or the page's source line cites a fact, when the page's chart or
    another page's sourced figure gives it, or when it follows from those by a sum, a share or a difference. A minus sign
    written as a dash or as a minus is the same figure. A figure nobody wrote in the plan, or on a page that cites
    nothing, has no source."""
    ok = ["cover_figure", "sum_minus", "road_museum", "arg_bus", "arg_blood", "grid_shop", "bar_library", "bridge_energy", "tiles_app", "end_ward"]
    p, prov, no = good
    f = _failed(p, prov, "unsourced_number")
    false = {k: f[no[k]][0][:140] for k in ok if no[k] in f}
    how = {"end_ward": _retype("$2.4M", "$7.9M"), "sum_club": _retype("$3.1M", "$8.7M"), "sum_minus": _retype("11.6%", "77.9%"),
           "arg_bus": _retype("1,340", "7,730"), "grid_shop": _retype("$480K", "$871K"), "trend_farm": _note("CAGR +61.7%"),
           "bar_library": _retype("125K", "977K"), "road_museum": _retype("40%", "87.3%")}
    bad, prov = _spoil(good, tmp_path, how)
    f = _failed(bad, prov, "unsourced_number")
    missed = [k for k in how if no[k] not in f]
    prov2 = _draw(NO_SOURCE, tmp_path / "none.pptx")
    f = _failed(tmp_path / "none.pptx", prov2, "unsourced_number")
    missed += [s["title"] for i, s in enumerate(NO_SOURCE, 1) if i not in f]
    _score(false, missed, 20)


def test_one_sourced_amount_does_not_vouch_for_every_other():
    """$7.9M passed on a page whose only source gives $2.4M: read in billions both are nearly nothing, and figures within
    0.05 of each other counted as the same (validate_pptx._close beside common.candidates)."""
    from engines.forge.validate_pptx import _candidates, _close
    same = lambda a, b: any(_close(x, y, 1e-9) for x in _candidates(*a) for y in _candidates(*b))  # noqa: E731
    assert not same((7.9, "m"), (2.4, "m")) and not same((977, "k"), (184, "k")) and not same((8.7, "bn"), (3.1, "m"))
    assert same((2.4, "m"), (2400, "k")) and same((2.4, "m"), (2.4, "")) and same((46, "%"), (0.46, ""))


def test_a_figure_not_in_the_cited_facts_is_still_told_before_drawing():
    """Whatever P13 lets through because the page names a source, the check on the plan still compares with the facts."""
    from engines.forge.build import number_checks
    s = copy.deepcopy(K.SLIDES["bar_library"])
    s["takeaway"]["text"] = "Children take 209K of 400K loans"
    facts = [{"id": "F17", "text": "Loans 2025 (thousand): children 184, adults 121, students 63, over 65 32, total 400."}]
    said = " ".join(m for v in number_checks([s], facts, load_rules()).values() for m in v)
    assert "209K" in said and "400K not" not in said


# ---------------------------------------------------------------------------------------------- P13 no source line
def _drop_source(sl):
    for sh in list(sl.shapes):
        if sh.name == "Source":
            sh._element.getparent().remove(sh._element)
            return
    raise AssertionError("no source line to drop")


def test_no_source_line(good, tmp_path):
    """A summary and the next steps restate figures that another page sources: they need no source line. A chart, a table or a page
    of figures does, and so does a summary or a closing page whose figures stand nowhere else: "Sign the $64m facility at 412 bps"
    passed, because the rule looked at the kind of page and never at the figures."""
    restating = ["end_ward", "end_trip", "end_choir", "end_ar", "sum_club", "sum_ar", "sum_minus"]
    figures = [t for k in restating for t in _lines(K.SLIDES[k]) if any(c.isdigit() for c in t)]
    tables = [{"archetype": "table_focus", "title": "The figures behind the paper", "table": {"columns": ["Figure", "Page"], "rows": [[t, "1"] for t in part], "prov": ["F1"]},
               "source": {"text": "Own records", "prov": ["F1"]}} for part in (figures[i:i + 8] for i in range(0, len(figures), 8))]
    prov = _draw([copy.deepcopy(K.SLIDES[k]) for k in restating] + tables, tmp_path / "with.pptx")
    f = _failed(tmp_path / "with.pptx", prov, "no_source_line")
    false = {k: f[i][0][:140] for i, k in enumerate(restating, 1) if i in f}
    p, prov, no = good
    f = _failed(p, prov, "no_source_line")
    false |= {k: f[no[k]][0][:140] for k in ("cover_figure", "words_only", "bar_library") if no[k] in f}
    missed = [k for k in ("end_ward", "sum_club", "sum_minus") if no[k] not in f]                    # the same pages, their figures on no other page
    how = dict.fromkeys(["bridge_energy", "bridge_staff", "bridge_clinic", "bar_library", "trend_farm", "arg_bus", "arg_blood", "grid_shop", "tiles_app", "table_ar"], _drop_source)
    bad, prov = _spoil(good, tmp_path, how)
    f = _failed(bad, prov, "no_source_line")
    _score(false, missed + [k for k in how if no[k] not in f], 23)


def _lines(node) -> list:
    if isinstance(node, dict):
        return [t for k, v in node.items() if k not in ("prov", "archetype", "title_prov") for t in _lines(v)]
    return [t for v in node for t in _lines(v)] if isinstance(node, list) else [node] if isinstance(node, str) else []


def test_figures_with_no_source_of_their_own():
    """A title or a subtitle is not covered by the page's source line, and another page vouches only for the same figure in the
    same unit. Before: "Net debt is $613m" in a subtitle passed, and the 455 stores of one page vouched for a $455m fine."""
    from engines.forge.sourced import Sources, cites_of
    chart = {"kind": "column", "categories": ["2023", "2024", "2025"], "unit": "$m", "series": [{"name": "Revenue", "values": [210, 228, 247]}], "prov": ["F1"]}
    page = {"archetype": "bar_takeaway", "title": "Revenue rose to $247m, up 8% in a year", "subtitle": "Net debt is $613m", "chart": chart,
            "bullets": [{"text": "The group has 455 stores", "prov": ["F1"]}], "source": {"text": "Company accounts", "prov": ["F1"]}}
    end = {"archetype": "closing", "title": "Two steps remain", "steps": [{"action": "Accept a fine of $455m"}, {"action": "Keep the 455 stores and $247m of revenue"}]}
    s = Sources({"cites": {"1": cites_of(page), "2": cites_of(end)}})
    has = lambda n, raw, v, u: s.has(n, raw, v, u)                                                  # noqa: E731
    assert has(1, "$247m", 247.0, "m") and has(1, "8%", 8.0, "%") and has(1, "455", 455.0, "") and not has(1, "$613m", 613.0, "m")
    assert has(2, "$247m", 247.0, "m") and has(2, "455", 455.0, "") and not has(2, "$455m", 455.0, "m")
    assert Sources({"cites": {"1": cites_of(dict(page, subtitle_prov=["F2"]))}}).has(1, "$613m", 613.0, "m")


# ---------------------------------------------------------------------------------------------- P14 text against chart
def test_text_chart_mismatch(good, tmp_path):
    """A figure from another fact (a cost, a count, a limit, a forecast) beside a chart is not a misquote of the chart.
    A wrong value for a bar the text names is one, percentages too. Six of ten stand out in code by the files' own figures; "The
    depot causes 73%" beside a bar of 58% can be 58 and 15 together, so the reader is told what the bar is."""
    ok = ["bar_library", "trend_farm", "arg_bus", "arg_blood", "grid_shop", "bar_tram", "trend_gifts", "bridge_energy", "bridge_staff", "bridge_clinic"]
    p, prov, no = good
    f = _failed(p, prov, "text_chart_mismatch")
    false = {k: f[no[k]][0][:200] for k in ok if no[k] in f}
    bad = K.misquoting()
    prov2 = _draw(bad, tmp_path / "mis.pptx")
    f = _failed(tmp_path / "mis.pptx", prov2, "text_chart_mismatch", facts=K.misquote_facts())
    assert not false and len(f) >= 6, (false, f)
    from engines.forge.chart_text import slide_tables
    told = {int(w.split()[1]) for w, _about, rows in slide_tables(tmp_path / "mis.pptx", K.misquote_facts()) if any(r[0] == "look at" for r in rows)}
    _score(false, [s["title"] for i, s in enumerate(bad, 1) if i not in f and i not in told], 20)


# ---------------------------------------------------------------------------------------------- P11 a title with no verb
SENTENCES = ["Children borrow almost half of all books", "The depot causes most late buses", "Older cows eat less and sleep more",
             "Volunteers clean the beach every Sunday", "Rain floods the lower car park twice a year", "Night trains lose money on three routes",
             "نبدأ التوسع في الرياض وجدة خلال الربع الأول", "نما عدد الزوار في كل المدن عدا المدينة الساحلية",
             "Sales grew in every region but one", "The new kiln burns a third less gas"]
LABELS = ["Market overview", "Three priorities for the fourth quarter", "Loans by group", "Next steps and owners", "Financial summary 2025",
          "Risks and mitigations", "Our team", "Regional results by quarter", "Background and context", "Key figures"]


def test_title_no_verb():
    _score({t: "" for t in SENTENCES if names_a_topic(t)}, [t for t in LABELS if not names_a_topic(t)], 20)


# ---------------------------------------------------------------------------------------------- P39 mixed units
def _grid(head, *rows):
    return TC.Grid(head, [list(r) for r in rows])


def test_mixed_units():
    """A table with one measure per row (a scorecard) mixes units down its columns by design, whatever its first heading
    says: each row reads across in one unit. A column of one measure in two units is still a fault."""
    ok = [
        _grid(["Area", "Metric", "Us", "Others", "Status"], ("Safety", "Accidents per 1,000 trips", "1.9", "1.2", "Red"), ("People", "Women drivers", "19%", "27%", "Red"),
              ("Service", "On time", "91%", "88%", "Green"), ("Rating", "Score out of 10", "7.4", "8.1", "Amber")),
        _grid(["Topic", "Measure", "2024", "2025"], ("Water", "Lost in pipes", "23%", "19%"), ("Water", "Price per m3", "$1.40", "$1.55"), ("Power", "Uptime", "99.1%", "99.4%")),
        _grid(["Theme", "Indicator", "School", "City"], ("Pupils", "Per teacher", "17.2", "19.8"), ("Pupils", "On free lunch", "31%", "24%"), ("Results", "Pass rate", "84%", "79%")),
        _grid(["Metric", "Plan", "Actual"], ("Revenue", "$4.0M", "$4.3M"), ("Margin", "31%", "29%"), ("Staff", "210", "204")),
        _grid(["Group", "KPI", "North", "South"], ("Cost", "Per visit", "$42", "$51"), ("Quality", "Return visits", "8%", "11%"), ("Speed", "Days to first visit", "6", "9")),
        _grid(["Shop", "Sales", "Growth"], ("Harbour", "$1.2M", "8%"), ("Station", "$0.7M", "3%"), ("Airport", "$0.3M", "-2%")),
        _grid(["Year", "Visitors", "Income"], ("2023", "410", "$1.1M"), ("2024", "455", "$1.3M"), ("2025", "502", "$1.6M")),
        _grid(["City", "Rent", "Vacant"], ("Oslo", "$38.9", "4%"), ("Bergen", "$24.2", "7%"), ("Tromso", "$21.4", "5%")),
        _grid(["Side", "Check", "Limit", "Today"], ("Bank", "Debt to income", "60%", "48%"), ("Bank", "Cash", "$2.0M", "$2.6M"), ("League", "Home players", "8", "11")),
        _grid(["Crop", "Tonnes", "Price"], ("Rye", "410", "$190"), ("Wheat", "980", "$210"), ("Oats", "150", "$175")),
    ]
    bad = [
        _grid(["Shop", "Sales"], ("Harbour", "$1.2M"), ("Station", "EUR 0.7M"), ("Airport", "$0.3M")),
        _grid(["Shop", "Sales", "Growth"], ("Harbour", "$1.2M", "8%"), ("Station", "$700K", "3%"), ("Airport", "$0.3M", "2%")),
        _grid(["City", "Share"], ("Oslo", "41%"), ("Bergen", "33"), ("Tromso", "26%")),
        _grid(["Year", "Income"], ("2023", "$1.1M"), ("2024", "$1.3B"), ("2025", "$1.6M")),
        _grid(["Metric", "Plan", "Actual"], ("Revenue", "$4.0M", "$4.3M"), ("Margin", "31%", "0.29")),
        _grid(["Crop", "Price"], ("Rye", "$190"), ("Wheat", "€210"), ("Oats", "$175")),
        _grid(["Team", "Pay", "Staff"], ("Day", "$51K", "14"), ("Night", "$58K", "22"), ("Weekend", "54", "9")),
        _grid(["Line", "Riders"], ("One", "74K"), ("Two", "1.1M"), ("Three", "38K")),
        _grid(["Measure", "2024", "2025"], ("Waste", "11.6%", "5.4"), ("Loaves", "2,100", "2,340")),
        _grid(["Route", "Late"], ("North", "12%"), ("South", "9%"), ("East", "31")),
    ]
    _score({"/".join(g.header): TC.formats(g)[0][1][:140] for g in ok if TC.formats(g)}, ["/".join(g.header) for g in bad if not TC.formats(g)], 20)


# ---------------------------------------------------------------------------------------------- one line each: what fired on a good page
def test_a_multiple_is_read_in_its_own_bullet(tmp_path):
    """P34 ran the bullets of a box together and held the multiple in the first against the amount in the second. A
    wrong multiple inside one sentence is still told."""
    def page(i, *bullets):
        return {"archetype": "grid", "id": f"s{i}", "node": f"n{i}", "title": "Extra rent does not change the price we should pay", "layout": "halves",
                "look": "minimal", "source": K.src("Rent model", "F1"), "parts": [
                    {"type": "text", "heading": "Rent", "bullets": ["Two shops pay more from May", "The rest are fixed until 2029"]},
                    {"type": "callout", "heading": "So what", "bullets": list(bullets)}]}
    prov = _draw([page(1, "$4.0M of extra rent adds about 0.12x to our multiple", "Refits of $9M take two years", "Patience is what we control"),
                  page(2, "The $12M fund is 0.5x the $40M market", "It opens in May")], tmp_path / "m.pptx")
    f = _failed(tmp_path / "m.pptx", prov, "market_sizes")
    assert set(f) == {2}, f


STEPS = {"archetype": "grid", "title": "Three calls decide who may give a refund", "layout": "thirds", "look": "boxed", "source": K.src("Shop rules", "F1"),
         "parts": [{"type": "text", "heading": "Price list", "lead": "One price list", "bullets": ["Set it once a year", "Print it at the till"]},
                   {"type": "process", "heading": "Approval steps", "steps": [{"title": "Small refunds", "text": "Any seller"},
                    {"title": "Large refunds", "text": "Shop manager"}, {"title": "Disputes", "text": "Head office"}]},
                   {"type": "callout", "heading": "Monthly review", "bullets": ["Refunds by shop", "Reasons given", "Lessons for sellers"]}]}


def test_a_panel_heading_icon_is_not_the_first_steps_icon(tmp_path):
    """P24 took the icon of the panel's heading for an icon of the first step under it: "1 of 3 items have an icon"."""
    prov = _draw([STEPS], tmp_path / "s.pptx")
    names = [sh.name for sh in Presentation(str(tmp_path / "s.pptx")).slides[0].shapes]
    assert sum(n.startswith("ov_HeadIcon") for n in names) == 3 and sum(bool(re.match(r"ov_Step\d_\d$", n)) for n in names) == 3, names
    assert _failed(tmp_path / "s.pptx", prov, "partial_icons") == {}


def test_years_do_not_make_two_pages_the_same_point(tmp_path):
    """P12 counted 2026 and 2027 among the figures two pages share."""
    def page(i, title, a, b):
        return {"archetype": "text_matrix", "id": f"s{i}", "node": f"n{i}", "title": title, "columns": ["When", "What"], "source": K.src("Plan", "F1"),
                "rows": [{"label": "Early", "cells": [a]}, {"label": "Late", "cells": [b]}, {"label": "After", "cells": ["The team hands over"]}]}
    two = [page(1, "Trees come first and paths later", "Plant 340 trees in 2026", "Lay 1.8 km of paths in 2027"),
           page(2, "Volunteers take the work over", "Train them on the 340 trees in 2026", "Give them the 1.8 km loop in 2027")]
    prov = _draw(two, tmp_path / "y.pptx")
    assert _failed(tmp_path / "y.pptx", prov, "repeated_figures") == {}


def test_covers_do_not_leave_a_word_alone(tmp_path):
    """P26: "solar-heated" may break at its hyphen, so nothing stands alone there; a cover that really leaves one word on
    its last line is drawn again, not reported by the checker."""
    titles = ["Bringing Geneva solar-heated pools to four schools", "Harbour Rovers stadium assessment", "North Quay flooding investigation",
              "A better bus for everybody", "Opening the riverside swimming pool"]
    prov = _draw([{"archetype": "cover", "title": t, "subtitle": "Paper for the board", "date": "June 2026"} for t in titles], tmp_path / "c.pptx")
    assert _failed(tmp_path / "c.pptx", prov, "orphan_word") == {}


def test_the_engine_draws_nothing_its_checker_calls_a_drawing_fault(good):
    p, prov, no = good
    by = {v: k for k, v in no.items()}
    res = validate(str(p), load_rules(), provenance=prov, render=False, density="balanced")
    got = sorted({(by.get(f.get("slide")), f["rule"], f["check"]) for f in res["failures"]
                  if f.get("status", "fail") == "fail" and f["fix_scope"] == "renderer"}, key=str)
    assert got == []


def test_arabic_and_percent_do_not_collide_when_drawn(tmp_path):
    """P1 read the drawn Arabic line twice, in two orders, and said a word overlaps itself."""
    prov = _draw(K.slides("sum_ar", "end_ar", "end_trip"), tmp_path / "a.pptx")
    try:
        soffice_convert(str(tmp_path / "a.pptx"), "pdf", str(tmp_path), 240)
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"no LibreOffice here: {e}")
    assert _failed(tmp_path / "a.pptx", prov, "render_collision", draw=True) == {}
