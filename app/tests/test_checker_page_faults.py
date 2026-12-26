"""Three faults of brief 8.1 a program can see, each on ten good and ten bad pages: a time line that is not to scale, a
decimal on whole numbers, and a hyphenated word or range broken over two lines of a cover."""
import pytest
from pptx import Presentation
from pptx.util import Inches, Pt

from engines.forge.common import soffice_convert
from engines.forge.measure_pptx import measure
from engines.forge.page_faults import false_time_scale, needless_decimals
from engines.forge.render import render
from engines.forge.render_text_check import broken_words


def _road(dates, at, down=False, mark=0.24, own_box=False):
    """A slide as measure() gives it: marks at these places (inches along the line) and their dates, over the words or in
    a box of their own as the engine's rows and columns have them."""
    shapes = []
    for i, (d, p) in enumerate(zip(dates, at), 1):
        x, y = (1.0, 1.6 + p) if down else (0.6 + p, 4.3)
        shapes += [{"name": f"ov_RoadMark1_{i}", "x": x, "y": y, "w": mark, "h": 0.24, "text": ""},
                   {"name": f"ov_RoadText1_{i}", "x": x + 0.1, "y": y + 0.4, "w": 2, "h": 1, "text": "What happens then" if own_box else f"{d}\nWhat happens then"}]
        shapes += [{"name": f"ov_RoadDate1_{i}", "x": x - 0.5, "y": y, "w": 1, "h": 0.4, "text": d}] if own_box else []
    return {"shapes": shapes}


EVEN3, EVEN4 = (0, 5, 10), (0, 3, 6, 9)
GOOD_ROADS = [
    (["Month 0", "Month 9", "Month 15", "Month 24"], (0, 3.75, 6.25, 10)),
    (["Month 0", "Month 6", "Month 12", "Month 18"], EVEN4),
    (["2026", "2027", "2028"], EVEN3),
    (["Q1 2026", "Q2 2026", "Q4 2026"], (0, 3.33, 10)),
    (["Mar 2026", "Sep 2026", "Mar 2027"], EVEN3),
    (["Now", "Next", "Later"], EVEN3),                     # steps without dates
    (["Month 0", "Launch", "Month 24"], EVEN3),            # a date that cannot be read: not judged
    (["Week 1", "Week 3", "Week 11"], (0, 1, 5)),
    (["الشهر 0", "الشهر 6", "الشهر 24"], (10, 7.5, 0)),    # right to left
    (["3 June 2026", "17 June 2026", "1 July 2026"], EVEN3),
]
BAD_ROADS = [
    (["Month 0", "Month 9", "Month 15", "Month 24"], EVEN4),
    (["Month 0", "Month 3", "Month 24"], EVEN3),
    (["2026", "2027", "2030"], EVEN3),
    (["Q1 2026", "Q2 2026", "Q4 2026"], EVEN3),
    (["Mar 2026", "Apr 2026", "Mar 2027"], EVEN3),
    (["Week 1", "Week 3", "Week 11"], EVEN3),
    (["الشهر 0", "الشهر 6", "الشهر 24"], (10, 5, 0)),
    (["3 June 2026", "10 June 2026", "1 October 2026"], EVEN3),
    (["Day 1", "Day 30", "Day 100"], EVEN3),
    (["Year 1", "Year 2", "Year 5", "Year 10"], EVEN4),
]


@pytest.mark.parametrize("own_box", [False, True])
@pytest.mark.parametrize("down", [False, True])
def test_a_time_line_is_to_scale(down, own_box):
    scale = 0.4 if down else 1.0
    judge = lambda r: bool(false_time_scale(_road(r[0], [p * scale for p in r[1]], down, own_box=own_box)))  # noqa: E731
    assert [r for r in GOOD_ROADS if judge(r)] == [] and [r for r in BAD_ROADS if not judge(r)] == []


def test_arrows_as_long_as_their_time_are_no_marks():
    assert false_time_scale(_road(["2026", "2027", "2030"], EVEN3, mark=3.0)) == []


# every way the engine draws a road: names above and below the line, rows down the page, columns under it, half a page
WORDS = "The council has given its consent and two contractors have bid for the work"
FORMS = {"both sides": (4, "", "full"), "rows": (4, WORDS, "full"), "three rows": (3, "", "full"), "columns": (6, WORDS, "full"), "half": (4, "", "halves")}


def _plan(form, months):
    k, words, layout = FORMS[form]
    parts = [{"type": "timeline", "heading": "Plan", "milestones": [
        dict({"date": f"Month {m}", "label": f"Site {i} opens"}, **({"text": words} if words else {})) for i, m in enumerate(months[:k], 1)]}]
    if layout == "halves":
        parts.append({"type": "text", "heading": "Why", "bullets": ["The council has agreed", "The first site must break even"]})
    return {"archetype": "grid", "title": "The sites open within four years", "layout": layout, "look": "minimal", "parts": parts,
            "source": {"text": "Company plan"}}


def test_a_road_the_engine_draws_is_read_in_every_form(tmp_path):
    out = tmp_path / "r.pptx"
    render([_plan(f, (0, 9, 15, 24, 40, 47)) for f in FORMS], str(out), carry=False)
    pages = measure(str(out))["slides"]
    for form, p in zip(FORMS, pages):
        at = {s["name"]: s for s in p["shapes"] if str(s.get("name")).startswith("ov_RoadMark")}
        assert len(at) == FORMS[form][0], form
        k = [at[f"ov_RoadMark1_{i}"] for i in range(1, len(at) + 1)]
        side, size = ("x", "w") if abs(k[-1]["x"] - k[0]["x"]) > 1 else ("y", "h")
        months = (0, 9, 15, 24, 40, 47)[:len(k)]
        a, b = (q[side] + q[size] / 2 for q in (k[0], k[-1]))
        true = lambda i: a + (b - a) * months[i] / months[-1]  # noqa: E731
        even = lambda i: a + (b - a) * i / (len(k) - 1)  # noqa: E731
        for place, wrong in ((even, True), (true, False)):    # the engine's own marks, set evenly and set to scale
            for i, q in enumerate(k):
                q[side] = place(i) - q[size] / 2
            assert bool(false_time_scale(p)) == wrong, (form, wrong)


WHOLE = [[214, 176, 128, 94], [7, 7, 6], [1200, 900, 400], [3, 2, 1], [40, 30, 20, 10], [15, 13, 10], [100, 80, 60],
         [5, 4, 4, 3, 2], [0, 12, 31], [61, 98, 27]]
MIXED = [[3.8, 4.1, 4.6], [5.0, 5.3, 6.1], [10, 12.5, 14], [0.4, 1.0, 2.0], [99.9, 100, 100], [2, 2.5, 3], [7.0, 7.1, 7.0],
         [41.5, 60, 70], [12, 13, 13.4], [1.5, 2, 2]]


def test_whole_numbers_print_whole_beside_a_series_with_decimals(tmp_path):
    slides = [{"archetype": "column_trend", "title": f"Unit {i} has more managers than layers", "subtitle": "By unit",
               "chart": {"kind": "column", "categories": list("ABCDE")[:len(w)], "unit": "",
                         "series": [{"name": "Managers", "values": w}, {"name": "Average span", "values": (m * 2)[:len(w)]}]},
               "takeaway": {"text": "The units differ"}, "source": {"text": "HR system"}} for i, (w, m) in enumerate(zip(WHOLE, MIXED), 1)]
    out = tmp_path / "d.pptx"
    render(slides, str(out), carry=False)
    charts = [s["charts"][0] for s in measure(str(out))["slides"]]
    assert [needless_decimals(c) for c in charts] == [[]] * 10
    for c in charts:
        a, b = c["series"]
        assert ".0" not in a["label_format"] and ".0" in b["label_format"]      # 214 beside 3.8
        assert needless_decimals(dict(c, series=[dict(a, label_format="#,##0.0"), b])) == ["Managers"]


def _pair(kind, a, b, unit, names=("2024", "2025"), dec=None):
    c = {"kind": kind, "categories": list("ABCDE")[:len(a)], "unit": unit, "series": [{"name": n, "values": v} for n, v in zip(names, (a, b)) if v]}
    return c if dec is None else dict(c, decimals=dec)


# (chart, does each series print a decimal): one measure has one precision, a count prints whole
PRECISION = [
    (_pair("column", [4, 7, 2, 5], [4.3, 7.2, 2.9, 5.1], "$M", dec=1), [True, True]),
    (_pair("bar", [12, 15, 9, 11], [12.4, 15.6, 8.7, 11.2], "%", dec=1), [True, True]),
    (_pair("column", [4, 7, 2, 5], [4.3, 7.2, 2.9, 5.1], ""), [True, True]),
    (_pair("column", [8, 9, 7], [8.4, 9.1, 7.5], "hours", ("Plan", "Actual")), [True, True]),
    (_pair("line", [3, 4, 5, 6], [3.5, 4.1, 5.2, 6.3], "x", dec=1), [True, True]),
    (_pair("stacked_column", [12, 15, 9, 11], [2.4, 3.6, 1.7, 2.2], "$M", ("Products", "Services"), 1), [True, True]),
    (_pair("stacked_bar", [120, 150, 90], [2.4, 3.6, 1.7], "tonnes", ("Paper", "Glass")), [True, True]),
    (_pair("stacked_column", [12, 15, 9], [2.4, 3.6, 1.7], "", ("Full time", "Average part time")), [True, True]),
    (_pair("bar", [4, 3, 2], None, "$M", dec=1), [True]),
    (_pair("column", [3, 4, 5, 6], None, "%", dec=1), [True]),
    (_pair("column", [214, 176, 128], [3.8, 4.1, 4.6], "", ("Managers", "Average span")), [False, True]),
    (_pair("bar", [12, 7, 3], None, "companies", dec=1), [False]),
    (_pair("stacked_column", [12, 7, 3], [4, 2, 1], "shops", ("Owned", "Leased"), 1), [False, False]),
    (_pair("column", [12, 7, 3], [4, 2, 1], "", ("Owned", "Leased"), 1), [False, False]),
]


def test_one_measure_has_one_precision_and_the_checker_agrees(tmp_path):
    import json
    from pathlib import Path
    from engines.forge.validate_pptx import load_rules, validate
    slides = [{"id": f"s{i}", "node": f"n{i}", "archetype": "column_trend", "title": f"Place {i} leads the others", "subtitle": "By place", "chart": c,
               "takeaway": {"text": "The places differ"}, "source": {"text": "Company accounts"}} for i, (c, _d) in enumerate(PRECISION, 1)]
    out = tmp_path / "p.pptx"
    r = render(slides, str(out), carry=False)
    drawn = [[".0" in (q["label_format"] or "") for q in s["charts"][0]["series"]] for s in measure(str(out))["slides"]]
    assert [i for i, (d, (_c, want)) in enumerate(zip(drawn, PRECISION)) if d != want] == [], drawn
    res = validate(str(out), load_rules(), provenance=json.loads(Path(r["provenance"]).read_text()), render=False)
    assert [f["message"] for f in res["failures"] if f["check"] == "needless_decimals"] == []


SPLIT = ["plant-based", "2026-28", "end-to-end", "post-merger", "re-entry", "2026–28", "low-carbon", "cost-to-serve", "mid-market", "on-time"]


def test_a_cover_never_breaks_a_word_or_range_at_its_hyphen(tmp_path):
    from engines.forge.common import font_file, text_width_in
    face = font_file("Arial")[0]
    prs = Presentation()
    for k, word in enumerate(SPLIT * 2):
        head = word[:max(word.rfind("-"), word.rfind("–")) + 1]
        sl = prs.slides.add_slide(prs.slide_layouts[6])
        wide = 8.5 if k < 10 else 0.2 + (text_width_in(head, 40, face) + text_width_in(word, 40, face)) / 2   # too narrow for the word,
        tf = sl.shapes.add_textbox(Inches(0.5), Inches(1), Inches(wide), Inches(3)).text_frame              # wide enough to its hyphen
        tf.word_wrap = True
        r = tf.paragraphs[0].add_run()
        r.text, r.font.size, r.font.name = f"{word} growth" if k >= 10 else f"Strategy for {word} growth", Pt(40), "Arial"
    p = tmp_path / "c.pptx"
    prs.save(str(p))
    said = {n for n, _w in broken_words(Presentation(str(p)), soffice_convert(str(p), "pdf", str(tmp_path)))}
    assert said == set(range(11, 21))
