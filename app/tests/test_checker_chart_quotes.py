"""P14 on many ordinary lines (chart_quote_cases.py). Code stops no true line, whether it has the figures of the files or not. The false
ones it can't be sure of go to the reader of the finished files, with the chart as a table beside them."""
import copy

import pytest

import chart_quote_cases as Q
from engines.forge import chart_text as T
from engines.forge import quantity
from engines.forge import writer_rules as WR

SETS = {"tuned": Q.TUNED, "held": Q.HELD, "held2": Q.HELD2, "held3": Q.HELD3, "held4": Q.HELD4, "held5": Q.HELD5, "held6": Q.HELD6, "held7": Q.HELD7,
        "finance": Q.FINANCE, "finance_held": Q.FINANCE_HELD, "reviewed": Q.REVIEWED, "unseen": Q.UNSEEN}
# how many of the false lines code stops by itself: a figure in no file, a wrong unit or scale, another bar's value, a turned sign.
# Before, lists of verbs and of words for up and down stopped nine of ten here and one in eight of the lines nobody had written yet
BY_CODE = {"tuned": 9, "held": 15, "held2": 7, "held3": 3, "held4": 7, "held5": 11, "held6": 10, "held7": 4, "finance": 21, "finance_held": 11, "reviewed": 6, "unseen": 0}


def files(chart, true_lines) -> dict:
    """What a run knows: the figures its chart was drawn from and those of the true lines."""
    return {"known": [(float(v), None, None) for s in chart["series"] for v in s["values"] if v is not None] +
            [(v, f.kind, f.scale) for t in true_lines for f in quantity.read(t) for v in f.values]}


def page(chart, said):
    c = copy.deepcopy(chart)
    return {"archetype": "bar_takeaway", "title": "The order has held for years", "subtitle": c.pop("measure"), "chart": c,
            "bullets": [{"text": said, "prov": ["F1"]}], "source": {"text": "Own records", "prov": ["F1"]}}


@pytest.mark.parametrize("name", SETS)
def test_no_true_line_is_stopped(name):
    stopped = [(s, a) for c, ok, _no in SETS[name] for s in ok for a in ({}, files(c, ok)) if T.misquotes([c], [s], a, c["measure"])]
    assert stopped == []


@pytest.mark.parametrize("name", SETS)
def test_a_false_line_is_stopped_or_stands_before_the_reader_with_its_chart(name):
    caught = 0
    for c, ok, no in SETS[name]:
        for s in no:
            if T.misquotes([c], [s], files(c, ok), c["measure"]):
                caught += 1
                continue
            shown = T.tables([c], [s], c["measure"], files(c, ok))[0]
            assert shown[0][1:] == [str(x) for x in c["categories"]], s
            for se in c["series"]:
                assert [str(se.get("name") or ""), *("" if v is None else f"{v:.6g}" for v in se["values"])] in shown, s
    assert caught >= BY_CODE[name]


def test_the_drawn_page_gives_the_answer_the_plan_gave(tmp_path):
    """The rule runs on the slide's JSON before the draw and on the finished page: same lines, same verdicts."""
    import json
    from pathlib import Path
    from engines.forge.render import render
    from engines.forge.validate_pptx import load_rules, validate
    cases = Q.TUNED[:4]
    slides = [dict(page(c, s), id=f"{k}-{s[:20]}") for k, (c, ok, no) in enumerate(cases) for s in ok + no]
    slides = [dict(s, node=f"n{i}", archetype="bar_takeaway" if s["chart"]["kind"] == "bar" else "column_trend", takeaway={"text": "Nothing else has changed"})
              for i, s in enumerate(slides, 1)]
    rules = load_rules()
    rules["pptx"]["agreement"]["known"] = [(float(v), None, None) for c, _ok, _no in cases for se in c["series"] for v in se["values"]]
    out = tmp_path / "q.pptx"
    r = render(copy.deepcopy(slides), str(out), carry=False)
    lost = {int(e.split()[1]) for e in r.get("errors") or [] if e.startswith("slide ")}
    res = validate(str(out), rules, provenance=json.loads(Path(r["provenance"]).read_text()), render=False)
    drawn = {f["slide"] for f in res["failures"] if f["check"] == "text_chart_mismatch"}
    plan = {i for i, s in enumerate(slides, 1) if WR.unplotted(s, rules)}
    assert len(slides) - len(lost) >= 30 and len(plan) >= 3
    assert [slides[i - 1]["bullets"][0]["text"] for i in sorted((plan ^ drawn) - lost)] == []
    shown = {w for w, _about, _rows in T.slide_tables(out)}
    assert shown == {f"slide {i}" for i in range(1, len(slides) + 1) if i not in lost}               # the reader gets every page's chart


def test_a_large_value_is_written_out_for_the_reader():
    rows = T.tables([{"kind": "bar", "categories": ["Alder", "Birch"], "series": [{"name": "Sales", "values": [1250000, 830000.5]}]}], [])[0]
    assert rows[1] == ["Sales", "1,250,000", "830000"]


@pytest.mark.parametrize("steps", [[212, 21, 9, -12, 230], [40, -70, 10, -20], [100, -30, 70, 15, -25, 60]])
def test_a_drawn_bridge_is_told_by_its_steps(tmp_path, steps):
    """A bridge is drawn as stacked columns over an invisible base: the reader was told that 12 came where 12 went."""
    from engines.forge.render import render
    cats = ["2024", *(f"Step {i}" for i in range(1, len(steps) - 1)), "2025"]
    c = {"kind": "waterfall", "measure": "Staff", "unit": "", "categories": cats, "series": [{"name": "Staff", "values": steps, "prov": ["F1"]}]}
    r = render([dict(page(c, "The year moved in steps"), archetype="waterfall_bridge")], str(tmp_path / "b.pptx"))
    assert not r.get("errors")
    (_where, _about, rows), = T.slide_tables(tmp_path / "b.pptx")
    assert rows[1:] == [["Staff", *map(str, steps)]]


def test_the_reader_sees_what_the_files_say_of_a_figure(tmp_path):
    """"Services employ 190 people" beside a bar of 190 was read as a misquote of the bar: the line of the file settles it."""
    from engines.forge.render import render
    c = {"kind": "bar", "measure": "Revenue by segment, $m", "unit": "$m", "categories": ["Cloud", "Devices", "Services"], "series": [{"name": "Revenue", "values": [420, 310, 190], "prov": ["F1"]}]}
    facts = [{"id": "F1", "text": "Revenue $m; Cloud: 420; Devices: 310; Services: 190"}, {"id": "F2", "text": "Headcount at year end. Cloud 610 people, Services 190 people, Devices 270 people"},
             {"id": "F3", "text": "The lease runs to 2031 and costs 190 a month"}]
    out = tmp_path / "f.pptx"
    assert not render([page(c, s) for s in ("Services employ 190 people", "Devices contribute $420m", "Cloud leads")], str(out)).get("errors")
    shown = [[r[1] for r in rows if r[0] == "the files say"] for _w, _a, rows in T.slide_tables(out, facts)]
    assert shown[0] == [facts[1]["text"]]                                                    # the line that shares the most words
    assert shown[1] == [facts[0]["text"]] and shown[2] == []
