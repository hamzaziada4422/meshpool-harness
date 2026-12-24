"""D5: words that mean good, warning or bad are drawn in green, amber and red, in charts and in tables, whatever the
deck's palette, and they still work in black and white. The same for the other pairs that carry a meaning: profit and
loss, actual and plan, up and down.

The tests read the colour a reader sees (theme slots are looked up in the deck's own theme), so they do not fix how it
is stored. The last group holds the other side: colour words and negative numbers that are not a status stay as they are."""
import colorsys
import json
import re
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.oxml.ns import qn

from engines.forge import render as R
from engines.forge.component import _ratio, target_theme

FIX = Path(__file__).parent / "fixtures" / "forge_kb_briefs"
SOURCE = {"text": "Source: programme office"}
ALIAS = {"tx1": "dk1", "bg1": "lt1", "tx2": "dk2", "bg2": "lt2"}


# ------------------------------------------------------------------ reading the slide
def _hex(clr, theme):
    """The colour a reader sees for one a:schemeClr or a:srgbClr, its tint included."""
    if clr is None:
        return None
    val = clr.get("val")
    h = val if clr.tag == qn("a:srgbClr") else theme[ALIAS.get(val, val)]
    mod, off = clr.find(qn("a:lumMod")), clr.find(qn("a:lumOff"))
    if mod is None and off is None:
        return h.upper()
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    hu, li, sa = colorsys.rgb_to_hls(r, g, b)
    li = li * (int(mod.get("val")) / 1e5 if mod is not None else 1) + (int(off.get("val")) / 1e5 if off is not None else 0)
    return "".join(f"{round(v * 255):02X}" for v in colorsys.hls_to_rgb(hu, min(1.0, li), sa))


def _first(el, theme):
    """The first colour under an element: a solid fill, or the foreground of a pattern."""
    if el is None:
        return None
    return _hex(next((e for e in el.iter() if e.tag in (qn("a:schemeClr"), qn("a:srgbClr"))), None), theme)


def _hue(h):
    """"red", "amber", "green", or "other" for blues, greys, near blacks and near whites."""
    if not h:
        return "other"
    hu, li, sa = colorsys.rgb_to_hls(*(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)))
    deg = hu * 360
    if sa < 0.3 or not 0.12 <= li <= 0.93:
        return "other"
    return "red" if deg <= 15 or deg >= 345 else "amber" if 25 <= deg <= 60 else "green" if 80 <= deg <= 170 else "other"


def _sppr(ser, j=None):
    """The shape properties that paint point j of a series: its own, else the series'."""
    for d in ser.findall(qn("c:dPt")) if j is not None else ():
        if d.find(qn("c:idx")).get("val") == str(j) and d.find(qn("c:spPr")) is not None:
            return d.find(qn("c:spPr"))
    return ser.find(qn("c:spPr"))


def _paint(ser, theme, j=None):
    sp = _sppr(ser, j)
    if sp is None:
        return None
    fill = next((sp.find(qn(f"a:{t}")) for t in ("solidFill", "pattFill") if sp.find(qn(f"a:{t}")) is not None), None)
    return _first(fill if fill is not None else sp.find(qn("a:ln")), theme)


def _mark(ser):
    """What tells this series apart without colour: a pattern, or a letter or shape in its labels ("4 R", "4 ▲")."""
    out = {p.get("prst") for p in ser.iter(qn("a:pattFill"))}
    dl = ser.find(qn("c:dLbls"))
    if dl is not None:
        out |= set(re.findall(r'"\s*([^"\d\s%.,]+)\s*"', " ".join(e.get("formatCode", "") for e in dl.iter(qn("c:numFmt")))))
        out |= set(re.findall(r"[^\W\d]+|[■▲◆●▼✓✕!]", " ".join(t.text or "" for t in dl.iter(qn("a:t")))))
    return frozenset(out)


def _draw(slides, tmp_path, theme=None):
    out = tmp_path / "d.pptx"
    r = R.render([json.loads(json.dumps(s)) for s in slides], str(out), carry=False, density="balanced", fix_labels=False,
                 theme=theme)
    assert not r["errors"], r["errors"]
    sl = Presentation(str(out)).slides[0]
    return r, sl, target_theme(sl)


def _series(sl):
    ch = next(sh for sh in sl.shapes if sh.has_chart).chart
    names = {}
    for s in ch._chartSpace.iter(qn("c:ser")):
        names["".join(v.text or "" for v in s.find(qn("c:tx")).iter(qn("c:v")))] = s
    return names


def _by_name(sl, word):
    return next(s for n, s in _series(sl).items() if word in n)


def _cell_hue(sl, theme, r, c):
    """The status colour of a table cell: its words, its fill, or a mark drawn over it."""
    fr = next(sh for sh in sl.shapes if sh.has_table)
    cell = fr.table.cell(r, c)
    got = {_hue(_first(rp.find(qn("a:solidFill")), theme)) for rp in cell._tc.iter(qn("a:rPr")) if rp.find(qn("a:solidFill")) is not None}
    pr = cell._tc.tcPr
    if pr is not None and pr.find(qn("a:solidFill")) is not None:
        got.add(_hue(_first(pr.find(qn("a:solidFill")), theme)))
    x0 = fr.left + sum(k.width for k in list(fr.table.columns)[:c])
    y0 = fr.top + sum(k.height for k in list(fr.table.rows)[:r])
    for sh in sl.shapes:
        if sh is fr or sh.has_table or sh.has_chart or sh.width is None:
            continue
        cx, cy = sh.left + sh.width / 2, sh.top + sh.height / 2
        if x0 <= cx <= x0 + fr.table.columns[c].width and y0 <= cy <= y0 + fr.table.rows[r].height:
            sp = sh._element.find(qn("p:spPr"))
            got.add(_hue(_first(sp.find(qn("a:solidFill")), theme)) if sp is not None else "other")
    got.discard("other")
    return got.pop() if len(got) == 1 else ("other" if not got else sorted(got))


def _body(sl):
    t = next(sh for sh in sl.shapes if sh.has_table).table
    return [[t.cell(r, c).text_frame.text for c in range(len(t.columns))] for r in range(len(t.rows))]


# ------------------------------------------------------------------ slides
def _chart(kind, cats, series, unit="", title="Projects by region and status", arche="bar_takeaway", **k):
    return {"archetype": arche, "id": "s", "node": "n", "title": title, "subtitle": k.pop("subtitle", "Number, March 2026"),
            "chart": {"kind": kind, "categories": cats, "series": [{"name": n, "values": v} for n, v in series], "unit": unit,
                      "decimals": 0, **k},
            "takeaway": {"text": "One region needs a plan first"}, "bullets": [{"text": "The rest can follow"}], "source": SOURCE}


def _table(cols, rows, title="Two of six streams need a decision", **k):
    return {"archetype": "table_focus", "id": "s", "node": "n", "title": title, "subtitle": k.pop("subtitle", "Status in March"),
            "table": {"columns": cols, "rows": rows, **k}, "takeaway": {"text": "Both need the committee this week"},
            "bullets": [{"text": "The rest can follow"}], "source": SOURCE}


REGIONS = ["North", "South", "East", "West"]
N3 = ([9, 14, 12, 11], [5, 3, 2, 4], [4, 1, 1, 2])
RAG = [("Green", N3[0]), ("Amber", N3[1]), ("Red", N3[2])]


# ------------------------------------------------------------------ status in charts
@pytest.mark.parametrize("theme", [None, "burgundy", "forest", "mono"])
@pytest.mark.parametrize("kind", ["stacked_bar", "stacked_column", "pct_stacked_column", "column"])
def test_green_amber_and_red_series_are_drawn_green_amber_and_red(kind, theme, tmp_path):
    _, sl, th = _draw([_chart(kind, REGIONS, RAG)], tmp_path, theme)
    seen = {w: _hue(_paint(_by_name(sl, w), th)) for w in ("Green", "Amber", "Red")}
    assert seen == {"Green": "green", "Amber": "amber", "Red": "red"}


@pytest.mark.parametrize("words", [("On track", "At risk", "Off track"), ("Complete", "In progress", "Delayed"),
                                   ("Positive", "Neutral", "Negative"), ("أخضر", "أصفر", "أحمر")])
def test_other_status_words_show_good_and_bad(words, tmp_path):
    _, sl, th = _draw([_chart("stacked_bar", REGIONS, list(zip(words, N3)))], tmp_path)
    good, middle, bad = (_hue(_paint(_by_name(sl, w), th)) for w in words)
    assert (good, bad) == ("green", "red")
    assert middle not in ("green", "red")                   # "in progress" and "neutral" may be amber or quiet


def test_the_colour_follows_the_word_and_not_the_order(tmp_path):
    _, sl, th = _draw([_chart("pct_stacked_column", ["Q1", "Q2", "Q3", "Q4"], list(reversed(RAG)))], tmp_path)
    assert [_hue(_paint(_by_name(sl, w), th)) for w in ("Red", "Amber", "Green")] == ["red", "amber", "green"]


@pytest.mark.parametrize("kind", ["doughnut", "pie", "column", "bar"])
def test_status_words_as_categories_colour_their_own_slice_or_bar(kind, tmp_path):
    s = _chart(kind, ["Green", "Amber", "Red"], [("Schools", [61, 27, 12])], "%" if kind in ("doughnut", "pie") else "",
               title="Twelve schools are late", highlight_categories=["Red"])
    _, sl, th = _draw([s], tmp_path)
    ser = next(iter(_series(sl).values()))
    assert [_hue(_paint(ser, th, j)) for j in range(3)] == ["green", "amber", "red"]


@pytest.mark.parametrize("kind", ["stacked_bar", "stacked_column"])
def test_a_status_chart_works_in_black_and_white_and_its_figures_read(kind, tmp_path):
    _, sl, th = _draw([_chart(kind, REGIONS, RAG)], tmp_path)
    marks = {w: _mark(_by_name(sl, w)) for w in ("Green", "Amber", "Red")}
    assert all(marks.values()) and len(set(marks.values())) == 3, marks     # a letter, a shape or a pattern on each part
    for w in ("Green", "Amber", "Red"):
        ser = _by_name(sl, w)
        ink = _first(ser.find(qn("c:dLbls")).find(qn("c:txPr")), th)
        assert _ratio(ink, _paint(ser, th)) >= 4.5, (w, ink, _paint(ser, th))


def test_a_company_template_draws_a_status_in_its_own_colours_too():
    """strict.py hands the chart the template's accents in order (`_palette`): the order must not win over the word."""
    from engines.forge import chartforms as CF
    from pptx.enum.dml import MSO_THEME_COLOR as TC
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    c = _chart("stacked_bar", REGIONS, RAG)["chart"]
    c.update(_palette=[TC.ACCENT_1, TC.ACCENT_2, TC.ACCENT_3, TC.ACCENT_4], _no_preset=True, style="classic", prov=["F1"])
    CF.draw(R.Ctx({}), sl, 1, c, 0.6, 1.9, 8.0, 4.0)
    th = target_theme(sl)
    assert [_hue(_paint(_by_name(sl, w), th)) for w in ("Green", "Amber", "Red")] == ["green", "amber", "red"]


def test_the_checker_accepts_the_status_colours(tmp_path):
    """P6 fails every colour that is not a theme slot. The status colours are the engine's own: drawn, and accepted."""
    from engines.forge.validate_pptx import load_rules, validate
    r, sl, th = _draw([_chart("stacked_bar", REGIONS, RAG)], tmp_path)
    assert _hue(_paint(_by_name(sl, "Red"), th)) == "red"
    res = validate(str(tmp_path / "d.pptx"), load_rules(), provenance=json.loads(Path(r["provenance"]).read_text()), render=False)
    assert not [f for f in res["failures"] if f["check"] == "hardcoded_color"]


def test_the_reference_decks_show_their_status_in_colour(tmp_path):
    pmi = json.loads((FIX / "04_post_merger_integration" / "slides.json").read_text())[3]
    _, sl, th = _draw([pmi], tmp_path)
    assert [_hue(_paint(_by_name(sl, w), th)) for w in ("Green", "Amber", "Red")] == ["green", "amber", "red"]
    esg = json.loads((FIX / "10_esg_assessment" / "slides.json").read_text())[4]
    _, sl, th = _draw([esg], tmp_path)
    rows = _body(sl)
    seen = {(r, rows[r][-1]): _cell_hue(sl, th, r, len(rows[r]) - 1) for r in range(1, len(rows))}
    assert all(hue == ("red" if "Red" in word else "amber") for (_, word), hue in seen.items()), seen


# ------------------------------------------------------------------ status in tables
@pytest.mark.parametrize("theme", [None, "burgundy"])
@pytest.mark.parametrize("words", [("Green", "Amber", "Red"), ("On track", "At risk", "Off track"), ("أخضر", "أصفر", "أحمر")])
def test_a_status_column_is_marked_in_its_colours_and_keeps_its_words(words, theme, tmp_path):
    ar = words[0] == "أخضر"
    cols = ["المسار", "المسؤول", "الحالة", "الخطوة"] if ar else ["Stream", "Owner", "Status", "Next step"]
    rows = [[f"{'مسار' if ar else 'Stream'} {k + 1}", "سارة" if ar else "A. Silva", words[k % 3],
             "إقفال الميزانية" if ar else "Agree the plan"] for k in range(5)]
    _, sl, th = _draw([_table(cols, rows, highlight_rows=[2])], tmp_path, theme)          # a highlighted row as well
    assert [_cell_hue(sl, th, r, 2) for r in range(1, 6)] == ["green", "amber", "red", "green", "amber"]
    assert all(words[k % 3] in _body(sl)[k + 1][2] for k in range(5))                     # the word stays: black and white
    assert all(_cell_hue(sl, th, r, c) not in ("green", "amber") for r in range(1, 6) for c in (1, 3))


def test_a_status_table_in_a_grid_part_is_marked_too(tmp_path):
    s = {"archetype": "grid", "id": "s", "node": "n", "title": "Gates are on time except the data cutover", "layout": "halves",
         "parts": [{"type": "table", "heading": "Gate status", "table": {"columns": ["Gate", "Date", "Status"], "rows": [
             ["Design freeze", "1 March", "On track"], ["Data cutover", "30 June", "Delayed"], ["Go live", "1 Sept", "At risk"]]}},
                   {"type": "text", "heading": "What to do", "bullets": ["Move the cutover", "Test the backup", "Ask the board"]}],
         "source": SOURCE}
    _, sl, th = _draw([s], tmp_path)
    assert [_cell_hue(sl, th, r, 2) for r in (1, 2, 3)] == ["green", "red", "amber"]


def test_a_risk_rating_shows_high_as_bad(tmp_path):
    rows = [["Gas supply is cut", "High", "Sign a second supplier"], ["Staff strike", "Medium", "Open talks early"],
            ["Data loss", "Low", "Test the backup"], ["Boiler failure", "High", "Replace two boilers"]]
    _, sl, th = _draw([_table(["Risk", "Risk rating", "Action"], rows, title="Two risks need action", subtitle="Risk register")], tmp_path)
    assert [_cell_hue(sl, th, r, 1) for r in range(1, 5)] == ["red", "amber", "green", "red"]


def test_a_trend_cell_keeps_a_mark_and_shows_better_or_worse(tmp_path):
    """"▼ Better" was printed "down Better"."""
    rows = [["Calls answered in time", "71%", "83%", "▲ Better"], ["Complaints a month", "410", "365", "▼ Better"],
            ["Repairs done first time", "88%", "84%", "▼ Worse"], ["Staff turnover", "11%", "15%", "▲ Worse"]]
    _, sl, th = _draw([_table(["Measure", "2024", "2025", "Trend"], rows, title="Two measures got worse", subtitle="Scorecard")], tmp_path)
    cells = [r[3] for r in _body(sl)[1:]]
    assert not [c for c in cells if re.match(r"(?i)(up|down)\b", c)], cells
    assert [_cell_hue(sl, th, r, 3) for r in range(1, 5)] == ["green", "green", "red", "red"]


# ------------------------------------------------------------------ profit and loss, up and down
@pytest.mark.parametrize("kind", ["column", "diverging_bar"])
def test_losses_are_red_and_profits_are_not(kind, tmp_path):
    s = _chart(kind, ["Foods", "Drinks", "Retail", "Travel", "Online"], [("Operating profit", [84, 52, 31, -22, -35])], "$M",
               title="Two divisions lose money", subtitle="Operating result, USD million")
    _, sl, th = _draw([s], tmp_path)
    ser = next(iter(_series(sl).values()))
    hues = [_hue(_paint(ser, th, j)) for j in range(5)]
    assert hues[3:] == ["red", "red"] and not {"red", "amber"} & set(hues[:3]), hues


def test_a_loss_series_is_red_beside_a_profit_series(tmp_path):
    s = _chart("column", ["2022", "2023", "2024"], [("Profit", [12, 44, 71]), ("Loss", [38, 15, 9])], "$M",
               title="Losses shrink each year", subtitle="Shops in profit and in loss, USD million")
    _, sl, th = _draw([s], tmp_path)
    assert _hue(_paint(_by_name(sl, "Loss"), th)) == "red" and _hue(_paint(_by_name(sl, "Profit"), th)) not in ("red", "amber")


def test_a_profit_bridge_shows_what_pulled_it_down_in_red(tmp_path):
    s = _chart("waterfall", ["2024", "Price", "Mix", "Freight", "Wages", "2025"], [("EBITDA", [62, 14, 8, -9, -4, 71])], "$M",
               title="Freight took back part of the gain", subtitle="EBITDA, USD million", arche="waterfall_bridge")
    _, sl, th = _draw([s], tmp_path)
    ser = _by_name(sl, "EBITDA")
    hues = [_hue(_paint(ser, th, j)) for j in range(6)]
    assert hues[3:5] == ["red", "red"] and "red" not in hues[:3] + hues[5:], hues


# ------------------------------------------------------------------ actual and plan
@pytest.mark.parametrize("theme", [None, "forest"])
@pytest.mark.parametrize("plan", ["Plan", "Budget", "Target"])
def test_actual_is_the_strong_colour_and_plan_the_quiet_one_in_any_order(plan, theme, tmp_path):
    act, pl = ("Actual", [42, 47, 45, 55]), (plan, [40, 44, 48, 52])
    seen = []
    for series in ([act, pl], [pl, act]):
        s = _chart("column", ["Q1", "Q2", "Q3", "Q4"], series, "$M", title="Sales passed the plan in three quarters of four",
                   subtitle="Sales, USD million")
        _, sl, th = _draw([s], tmp_path, theme)
        a, p = _paint(_by_name(sl, "Actual"), th), _paint(_by_name(sl, plan), th)
        quiet = p is None or _sppr(_by_name(sl, plan)).find(qn("a:pattFill")) is not None     # an outline or a pattern
        seen.append((a, p, quiet or _ratio(p, th["lt1"]) < _ratio(a, th["lt1"]) * 0.6))
    assert seen[0][:2] == seen[1][:2], f"the colours change with the order: {seen}"
    assert seen[0][2], f"the plan is as strong as the actual figures: {seen}"


def test_a_planned_line_is_dashed_and_the_actual_line_is_not(tmp_path):
    s = _chart("line", ["Jan", "Feb", "Mar", "Apr", "May", "Jun"], [("Actual", [31, 33, 34, 36, 35, 30]), ("Plan", [30, 32, 34, 37, 39, 41]),
                                                                   ("Forecast", [None, None, None, None, 35, 33])],
               title="Visits fall short of the plan", subtitle="Visits a month, thousand", arche="line_trend")
    _, sl, _ = _draw([s], tmp_path)

    def dash(w):
        d = _by_name(sl, w).find(qn("c:spPr")).find(qn("a:ln")).find(qn("a:prstDash"))
        return d is not None and d.get("val") != "solid"
    assert {w: dash(w) for w in ("Actual", "Plan", "Forecast")} == {"Actual": False, "Plan": True, "Forecast": True}


# ------------------------------------------------------------------ what is not a status stays as it is (these pass today)
@pytest.mark.parametrize("words", [("Red", "White", "Rosé"), ("Green tea", "Black tea", "Herbal tea"), ("High income", "Middle income", "Low income")])
def test_colour_and_level_words_that_name_things_get_no_status_colours(words, tmp_path):
    s = _chart("stacked_column", ["2022", "2023", "2024"], list(zip(words, ([30, 32, 35], [20, 22, 25], [8, 9, 12]))),
               title="Sales grew in all three groups", subtitle="Bottles sold, thousand")
    _, sl, th = _draw([s], tmp_path)
    assert {_hue(_paint(x, th)) for x in _series(sl).values()} == {"other"}


def test_a_fall_that_is_good_news_is_not_red(tmp_path):
    s = _chart("waterfall", ["2025", "Solar power", "Electric trucks", "2030"], [("Emissions", [763, -120, -155, 488])], "kt",
               title="Two levers cut emissions by a third", subtitle="Emissions, kt", arche="waterfall_bridge")
    _, sl, th = _draw([s], tmp_path)
    ser = _by_name(sl, "Emissions")
    assert "red" not in [_hue(_paint(ser, th, j)) for j in range(4)]


def test_a_column_of_paint_colours_is_not_a_status_column(tmp_path):
    rows = [["Kitchen", "Green", "12"], ["Hall", "Blue", "9"], ["Bathroom", "Red", "7"], ["Study", "White", "15"]]
    _, sl, th = _draw([_table(["Room", "Wall colour", "Litres"], rows, title="Four rooms need 43 litres of paint", subtitle="Paint order")],
                      tmp_path)
    assert [_cell_hue(sl, th, r, 1) for r in range(1, 5)] == ["other"] * 4


# ------------------------------------------------------------------ how the words are read (engines/forge/meaning.py)
@pytest.mark.parametrize("names, about, want", [
    (["Critical", "High", "Medium", "Low"], "Open defects by severity", ["bad", "bad", "warn", "good"]),
    (["High", "Medium", "Low"], "Risk rating", ["bad", "warn", "good"]),
    (["High", "Medium", "Low"], "Confidence", ["good", "warn", "bad"]),       # the same words, the other way up
    (["Good", "Fair", "Poor"], "Condition of the bridges", ["good", "warn", "bad"]),
    (["Projects on track", "Projects delayed"], "Programme", ["good", "bad"]),
    (["Pass", "Fail"], "Audit", ["good", "bad"]),
    (["High", "Medium", "Low"], "Income group", None),
    (["Red ocean", "Blue ocean"], "Strategy", None),
    (["Rich", "Poor"], "Households", None),
    (["Open", "Closed"], "Tickets", None),
    (["Positive", "Negative"], "Covid test results", None)])
def test_a_scale_is_read_from_all_its_words_and_from_what_is_measured(names, about, want):
    from engines.forge import meaning as MG
    got = MG.statuses(names, about)
    assert (got and [k for k, _ in got]) == want


def test_a_trend_arrow_is_good_or_bad_by_what_it_measures():
    from engines.forge import meaning as MG
    rows, got = MG.mark_cells(["Measure", "Change"], [["Revenue", "▲ 5%"], ["Costs", "▲ 4%"], ["Churn", "▼ 2%"], ["Rainfall", "▲ 9%"]], "")
    assert [got[i, 1] for i in range(4)] == ["good", "bad", "good", "quiet"] and rows[0][1] == "▲ 5%"


def test_a_walk_from_revenue_to_profit_is_not_a_row_of_losses(tmp_path):
    s = _chart("waterfall", ["Revenue", "Materials", "Staff", "Operating profit"], [("USD million", [100, -45, -30, 25])], "$M",
               title="Materials take almost half of revenue", subtitle="From revenue to operating profit", arche="waterfall_bridge")
    _, sl, th = _draw([s], tmp_path)
    ser = next(x for n, x in _series(sl).items() if "million" in n)
    assert "red" not in [_hue(_paint(ser, th, j)) for j in range(4)]


def test_a_status_mark_leaves_room_for_the_figure_in_its_column(tmp_path):
    s = _chart("pct_stacked_column", ["Q1", "Q2", "Q3", "Q4"], [("Red", [52, 38, 21, 8]), ("Amber", [30, 34, 33, 24]), ("Green", [18, 28, 46, 68])],
               "%", title="Most sites are ready", subtitle="Share of sites by readiness, %")
    _, sl, _ = _draw([s], tmp_path)
    assert next(sh for sh in sl.shapes if sh.has_chart).chart.plots[0].gap_width <= 120


@pytest.fixture(scope="module")
def company(tmp_path_factory):
    """A status chart and a status table on a company's own designed master."""
    from engines.forge.strict import render_strict
    masters = Path(__file__).resolve().parents[2] / "testkit" / "masters"
    out = tmp_path_factory.mktemp("company") / "d.pptx"
    slides = [_chart("stacked_column", REGIONS, RAG),
              _table(["Stream", "Owner", "Status"], [["Finance", "A", "Green"], ["Legal", "B", "Amber"], ["Sites", "C", "Red"]]),
              _chart("stacked_bar", REGIONS, [("Complete", N3[0]), ("In progress", N3[1]), ("Delayed", N3[2])], title="Three packages are late"),
              _chart("column", REGIONS, [("Plan", [40, 44, 48, 52]), ("Actual", [42, 47, 45, 55])], title="Sales passed the plan")]
    render_strict(slides, str(out), str(masters / "hrc_master.pptx"), (masters / "HRC_rules.md").read_text(encoding="utf-8"),
                  date="4 December 2026")
    return out, [sl for sl in Presentation(str(out)).slides if any(sh.has_chart or sh.has_table for sh in sl.shapes)]


def test_a_company_master_shows_the_status_in_charts_and_tables(company):
    company = company[1]
    chart = next(sl for sl in company if any(sh.has_chart for sh in sl.shapes))
    table = next(sl for sl in company if any(sh.has_table for sh in sl.shapes))
    th = target_theme(chart)
    assert [_hue(_paint(_by_name(chart, w), th)) for w in ("Green", "Amber", "Red")] == ["green", "amber", "red"]
    assert [_cell_hue(table, th, r, 2) for r in range(1, 4)] == ["green", "amber", "red"]
    assert [row[2] for row in _body(table)[1:]] == ["● Green", "▲ Amber", "■ Red"]


def test_a_company_master_keeps_its_loss_colour_for_losses_and_its_checker_accepts_the_status(company):
    """The master's rules keep accent 5 (brick) for negative numbers: work in progress is drawn in its grey."""
    from engines.forge import master_check as MK
    out, slides = company
    late = next(sl for sl in slides if any(sh.has_chart and "In progress" in str(_series(sl)) for sh in sl.shapes))
    ser, th = _by_name(late, "In progress"), target_theme(late)
    assert _hue(_paint(ser, th)) == "other"
    assert _ratio(_first(ser.find(qn("c:dLbls")).find(qn("c:txPr")), th), _paint(ser, th)) >= 4.5      # its figures read on the grey
    masters = Path(__file__).resolve().parents[2] / "testkit" / "masters"
    said = MK.plain(MK.check(str(out), str(masters / "hrc_master.pptx"), (masters / "HRC_rules.md").read_text(encoding="utf-8")), 40)
    assert not re.search(r"fixed colour|reserved colour|template's order", said), said


def test_the_legend_has_room_for_a_dashed_key(tmp_path):
    """The second name fell out of a legend sized for short keys."""
    wide = []
    for names in (("Actual", "Budget"), ("Europe", "Gulf")):
        s = _chart("line", ["Q1", "Q2", "Q3", "Q4"], list(zip(names, ([42, 47, 45, 55], [40, 44, 48, 52]))), title="Sales grew all year")
        _, sl, _ = _draw([s], tmp_path)
        cs = next(sh for sh in sl.shapes if sh.has_chart).chart._chartSpace
        legend = cs.find(".//" + qn("c:legend"))
        w = legend.find(".//" + qn("c:w"))
        assert legend.find(qn("c:overlay")).get("val") == "0"
        wide.append(None if w is None else float(w.get("val")))
    assert wide == [None, None] or wide[0] > wide[1] * 1.2      # no width of ours: Office makes the room its keys and names need


def test_a_status_chart_keeps_the_bars_as_thick_as_any_other_chart(tmp_path):
    """The gap came from another preset once the colours were set by the words, and five bars were drawn as slabs."""
    gap = []
    for names in (("Green", "Amber", "Red"), ("Doctors", "Nurses", "Managers")):
        s = _chart("stacked_bar", [*REGIONS, "Head office"], list(zip(names, ([6, 4, 7, 4, 5], [2, 2, 2, 2, 1], [0, 1, 1, 2, 1]))))
        _, sl, _ = _draw([s], tmp_path)
        gap.append(next(sh for sh in sl.shapes if sh.has_chart).chart.plots[0].gap_width)
    assert gap[0] == gap[1]
