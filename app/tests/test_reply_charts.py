r"""G4: charts in a reply. The model sends data and a kind of chart, the app draws it. The small calculator is in
test_reply_calculator.py.

THE CONTRACT

What a reply writes: the block make_pdf already knows (office_mcp_server._pdf_chart), so there is one form to learn.
    ```chart
    {"type": "column", "title": "Sales", "unit": "$", "labels": ["Q1", "Q2"], "values": [10, 20]}
    ```
  type    column, bar (lying), line, area, scatter, pie, ring, stacked, combined, histogram. "donut" and "doughnut" are
          a ring. A kind the app does not draw (radar, gauge) is drawn as columns, and the note says so.
  title   shown when it is there. Never made up.
  unit    "$", "%", "kg"... beside the numbers. A unit that stands in every value ("$1,200") is the same as this one.
  labels  one for each value.   values  one series.   series  several: {"North": [..], ...} or [{"name", "values",
          "type" (combined: column or line), "unit"}].
  points  scatter: [[x, y], ...]; "x" and "y" are the names of the axes.   histogram: values are the raw numbers.
  Read as the same thing: the fence chart, charts, json chart, or json holding exactly these keys; Chart.js's {type, data:
  {labels, datasets: [{label, data}]}}; lines of CSV; comments and commas too many. A Mermaid xychart or pie is read into
  the same data and drawn the same way: that was the plain pale chart, and it cut the axis where the model said.

Modules: ui/charts.js (reading: chartRead(source) -> data or {rows, why}; drawing; the chart's own CSS in charts.css),
ui/chart_api.py ("/api/chart" in routes_extra.AREAS and server.EXTRA_PREFIXES). app.js md() gets one line that makes
<div class="chart-box" data-chart="source">, the way it makes .mermaid-box. No library: SVG made with createElementNS and
textContent, so nothing a reply says is ever HTML or script. Nothing of the model runs, so the reply needs no frame; the
page "Open as artifact" makes is shown in the preview's sandboxed frame like every other page.

On the page: .chart-box[data-state = loading | drawn | table][data-kind = the kind DRAWN] holds
  .ch-title, .ch-legend > span (two series or more), svg.ch-svg (one for each unit, one under the other: never two scales
  in one picture) with [data-mark = col | bar | line | area | point | slice][data-s = series][data-i = label], .ch-tick
  on the axis texts, .ch-tip (what is hovered or chosen), .ch-note (at most one sentence), table.ch-table (always there;
  seen when the chart cannot be drawn or after "Show the numbers"), .ch-acts [data-ch = picture | artifact | numbers].
  [data-ch-plot] is one Tab stop; the arrows go from label to label (mirrored in Arabic), Home, End, Esc; what is chosen
  is in .ch-tip (aria-live).

Never misleads: columns, bars, areas and histograms start at zero whatever the block says; a pie only for parts that are
not negative, not all zero and, in %, add up to 100 (else bars, and the note says why); a missing value is a gap and
"No value", never zero; values that cannot be read, in two units or not as many as the labels are not guessed at: the
numbers as sent stand in the table under one plain sentence. More than 12 labels lie down as bars, more than 40 (or 8
series) are a table; a line, area or scatter takes any number of points.

While the reply is written the box is there at its final height (loading) and the code is never seen. A block the reply
stopped in is the table of the whole rows it had, and the note says so. The same block twice in a reply is shown once.

For Copy, export and G6, one function:  chartParts(source) -> Promise<{source, title, note, head, rows, png, svg}>
  png is a data: address, always on white, twice the size; null (as svg) when there is only a table. head and rows are the
  table's texts. source is the text of the block, trimmed: the key G6 uses in `rich.diagrams`.
Save as picture: POST /api/chart/save {name, png} -> {ok, path, name, size}, in Downloads (core/deliver), and the same
toast with "Show". Open as artifact: POST /api/chart/artifact {chat, name, html} -> {ok, root, path}: one page without
script in the chat's folder, opened in the preview beside the chat and listed on the Artifacts page.
"""
from __future__ import annotations

import base64
import io
import json
import re
import socket
import sys
from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api")
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]

from f1_support import App, new_page, sync_api  # noqa: E402
from test_ux018 import _fake_chat, _ratio  # noqa: E402

UI = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def pages(tmp_path_factory):
    """pages("en") and pages("ar"): one page each; the Arabic one starts when first asked for."""
    made, apps = {}, []
    with sync_api.sync_playwright() as pw:
        def get(lang="en"):
            if lang not in made:
                tmp = tmp_path_factory.mktemp("charts-" + lang)
                app = App(tmp, _port(), _port(), extra_env={"MH_UI_LANG": lang, "MH_DOWNLOADS_DIR": str(tmp / "Downloads")})
                apps.append(app)
                b, pg = new_page(pw, app, 1280, 800)
                pg.context.grant_permissions(["clipboard-read", "clipboard-write"])
                pg.down, pg.app, pg.asked = tmp / "Downloads", app, []
                pg.on("request", lambda r: pg.asked.append(r.url))
                made[lang] = pg
            pg = made[lang]
            pg.set_viewport_size({"width": 1280, "height": 800})
            pg.emulate_media(color_scheme="light")
            pg.evaluate("() => { delete window.hit; }")
            _fake_chat(pg)
            pg.asked.clear()
            return pg
        get("en")                      # now, not in the first test: conftest.py gives each test a dead model address and no key
        yield get
        for a in apps:
            a.stop()


@pytest.fixture
def page(pages):
    return pages("en")


def block(spec, fence="chart") -> str:
    return f"```{fence}\n{spec if isinstance(spec, str) else json.dumps(spec, ensure_ascii=False)}\n```"


def reply(pg, text: str):
    """One finished answer, drawn by the page's own code."""
    pg.evaluate("""t => { S.cur.ready = true; applyEv({type: 'user', text: 'go', i: 0});
        applyEv({type: 'assistant', text: t, i: 1}); applyEv({type: 'turn_end', i: 2}); }""", text)
    settle(pg)


def settle(pg):
    if not pg.query_selector(".chart-box"):
        pg.wait_for_timeout(300)
    if not pg.query_selector(".chart-box"):
        pytest.fail("no chart in the reply; it shows: " + pg.evaluate("() => ($('.msg-ai')?.innerText || '').slice(0, 300)"))
    pg.wait_for_function("() => $$('.chart-box').every(b => /^(drawn|table)$/.test(b.dataset.state))", timeout=15000)


LOOK = """() => $$('.chart-box').map(b => {
  const txt = s => $$(s, b).map(n => n.textContent.trim()), box = n => { const r = n.getBoundingClientRect(); return {x: r.x, y: r.y, w: r.width, h: r.height}; };
  const seen = n => { const r = n.getBoundingClientRect(); return r.width > 2 && r.height > 2 && getComputedStyle(n).visibility !== 'hidden'; };
  const t = $('table.ch-table', b), fill = n => { const c = getComputedStyle(n); return /^(line)$/.test(n.dataset.mark) || c.fill === 'none' ? c.stroke : c.fill; };
  return {state: b.dataset.state, kind: b.dataset.kind, title: txt('.ch-title')[0] ?? null, note: txt('.ch-note').filter(Boolean),
    legend: txt('.ch-legend > span'), panels: $$('svg.ch-svg', b).length, ticks: txt('.ch-tick'), said: b.innerText, all: b.textContent,
    head: t ? [...t.rows[0].cells].map(c => c.textContent.trim()) : null, rows: t ? [...t.rows].slice(1).map(r => [...r.cells].map(c => c.textContent.trim())) : null,
    tableSeen: !!t && seen(t), box: box(b),
    marks: $$('[data-mark]', b).map(n => ({m: n.dataset.mark, s: +(n.dataset.s || 0), i: +(n.dataset.i || 0), color: fill(n), d: n.getAttribute('d') || '', ...box(n)}))}; })"""


def draw(pg, *specs) -> list[dict]:
    reply(pg, "\n\n".join(["Here:"] + [s if isinstance(s, str) else block(s) for s in specs]))
    return pg.evaluate(LOOK)


def one(pg, spec) -> dict:
    got = draw(pg, spec)
    assert len(got) == 1, [g["said"] for g in got]
    return got[0]


def num(s: str) -> float:
    return float(re.sub(r"[^\d.\-]", "", s.replace("\u2212", "-")))


def marks(c, kind=None):
    return [m for m in c["marks"] if m["m"] == kind or not kind]


CITIES = ["Cairo", "Dubai", "Oman"]
BASE = {"type": "column", "title": "Sales by city", "labels": CITIES, "values": [120, 95.5, 40]}
TWO = {"type": "column", "labels": CITIES, "series": {"2024": [10, 20, 30], "2025": [15, 18, 33]}}


# --------------------------------------------------------------------------------------- every kind, as it was sent
@pytest.mark.parametrize("kind,mark,n", [("column", "col", 3), ("bar", "bar", 3), ("line", "line", 1), ("area", "area", 1),
                                         ("pie", "slice", 3), ("ring", "slice", 3), ("donut", "slice", 3)])
def test_each_kind_is_drawn_with_the_numbers_sent(page, kind, mark, n):
    c = one(page, dict(BASE, type=kind))
    assert c["state"] == "drawn" and c["kind"] == {"donut": "ring"}.get(kind, kind) and c["title"] == "Sales by city"
    assert len(marks(c, mark)) == n and not c["note"]
    assert [r[0] for r in c["rows"]] == CITIES and [num(r[1]) for r in c["rows"]] == [120, 95.5, 40]
    assert not c["tableSeen"] and "{" not in c["all"]


def test_scatter_stacked_combined_and_histogram(page):
    s = one(page, {"type": "scatter", "x": "Price", "y": "Sold", "points": [[1, 9], [2, 7.5], [4, 3]]})
    assert len(marks(s, "point")) == 3 and s["head"] == ["Price", "Sold"] and [[num(v) for v in r] for r in s["rows"]] == [[1, 9], [2, 7.5], [4, 3]]
    assert "Price" in s["said"] and "Sold" in s["said"]                                         # the axes have their names
    _fake_chat(page)
    k = one(page, dict(TWO, type="stacked"))
    col = [m for m in marks(k, "col") if m["i"] == 0]
    assert len(marks(k, "col")) == 6 and len({round(m["x"]) for m in col}) == 1                 # one on the other
    assert abs(col[0]["y"] - col[1]["y"]) > 5
    _fake_chat(page)
    m = one(page, {"type": "combined", "labels": CITIES, "series": [{"name": "Sold", "values": [5, 7, 6], "type": "column"},
                                                                  {"name": "Plan", "values": [6, 6, 6], "type": "line"}]})
    assert len(marks(m, "col")) == 3 and len(marks(m, "line")) == 1 and m["panels"] == 1
    _fake_chat(page)
    h = one(page, {"type": "histogram", "values": [1, 2, 2, 3, 3, 3, 4, 4, 9]})
    assert h["state"] == "drawn" and sum(num(r[-1]) for r in h["rows"]) == 9                     # each number counted once


def test_a_title_and_a_legend_only_when_there_is_something_to_say(page):
    c = one(page, {k: v for k, v in BASE.items() if k != "title"})
    assert c["title"] is None and c["legend"] == []
    _fake_chat(page)
    c = one(page, TWO)
    assert [x.strip() for x in c["legend"]] == ["2024", "2025"] and c["head"][1:] == ["2024", "2025"]


def test_numbers_are_written_for_people(page):
    c = one(page, {"type": "column", "unit": "$", "labels": ["2024", "2025"], "values": [1234567.5, 2000000]})
    assert [r[0] for r in c["rows"]] == ["2024", "2025"], "a year is not a quantity"
    assert c["rows"][0][1] == "$1,234,567.5", c["rows"]
    assert all(len(t) <= 8 for t in c["ticks"]), c["ticks"]                                      # $2M, not $2,000,000
    _fake_chat(page)
    assert "12.5%" in one(page, {"type": "column", "unit": "%", "labels": ["a", "b"], "values": [12.5, 8]})["rows"][0][1]


# ------------------------------------------------------------------------------------------------- never misleads
@pytest.mark.parametrize("kind,mark,side", [("column", "col", "h"), ("bar", "bar", "w")])
def test_bars_start_at_zero_whatever_was_asked(page, kind, mark, side):
    c = one(page, dict(BASE, type=kind, values=[100, 50, 25], min=20, yMin=20, options={"scales": {"y": {"min": 20, "beginAtZero": False}}}))
    a, b, d = (m[side] for m in marks(c, mark))
    assert abs(a / b - 2) < 0.06 and abs(b / d - 2) < 0.1, (a, b, d)


def test_a_mermaid_chart_is_the_same_good_chart(page):
    c = one(page, block('xychart-beta\n  title "Sales"\n  x-axis [Cairo, Dubai]\n  y-axis "k" 90 --> 130\n  bar [120, 100]', "mermaid"))
    a, b = marks(c, "col")
    assert c["title"] == "Sales" and abs(a["h"] / b["h"] - 1.2) < 0.03, "the axis is cut: 120 looks three times 100"
    _fake_chat(page)
    c = one(page, block('pie title Split\n  "A" : 60\n  "B" : 40', "mermaid"))
    assert c["kind"] == "pie" and [r[0] for r in c["rows"]] == ["A", "B"]


def test_a_mermaid_diagram_stays_a_diagram(page):
    page.evaluate("""t => { applyEv({type: 'user', text: 'go', i: 0}); applyEv({type: 'assistant', text: t, i: 1}); applyEv({type: 'turn_end', i: 2}); }""",
                  block("graph TD; A[Start]-->B[End];", "mermaid"))
    page.wait_for_selector(".mermaid-box.rendered svg", timeout=20000)
    assert not page.query_selector(".chart-box")


def test_negative_values_go_to_the_other_side_of_zero(page):
    c = one(page, dict(BASE, values=[50, -50, 25]))
    a, b, _ = marks(c, "col")
    assert abs(a["h"] - b["h"]) < 2 and b["y"] >= a["y"] + a["h"] - 2


@pytest.mark.parametrize("values,unit", [([60, -20, 60], ""), ([60, 50, 30], "%"), ([20, 10, 5], "%")])
def test_a_pie_that_would_lie_is_bars_and_says_why(page, values, unit):
    c = one(page, dict(BASE, type="pie", values=values, unit=unit))
    assert c["state"] == "drawn" and c["kind"] in ("bar", "column") and not marks(c, "slice")
    assert len(c["note"]) == 1 and [num(r[1]) for r in c["rows"]] == values


def test_a_missing_value_is_a_gap_and_not_a_zero(page):
    vals = [10, 20, None, 40, 50]
    c = one(page, {"type": "line", "labels": list("abcde"), "values": vals})
    assert sum(m["d"].upper().count("M") for m in marks(c, "line")) == 2, "the line is drawn over the gap"
    assert c["rows"][2][1] == "No value"
    _fake_chat(page)
    c = one(page, {"type": "column", "labels": list("abcde"), "values": [10, 20, "n/a", 40, 50]})
    assert [m["i"] for m in marks(c, "col")] == [0, 1, 3, 4] and c["rows"][2][1] == "No value"


def test_two_units_are_two_charts_one_under_the_other(page):
    c = one(page, {"type": "combined", "labels": CITIES, "series": [{"name": "Revenue", "unit": "$", "values": [900, 800, 700]},
                                                                  {"name": "Margin", "unit": "%", "type": "line", "values": [12, 14, 9]}]})
    assert c["panels"] == 2 and "$900" in c["rows"][0][1] and "12%" in c["rows"][0][2]


def test_an_unknown_kind_is_columns_and_says_so(page):
    c = one(page, dict(BASE, type="radar"))
    assert c["kind"] == "column" and len(marks(c, "col")) == 3 and len(c["note"]) == 1


def test_many_labels_can_all_be_read(page):
    labels = [f"District number {i}" for i in range(24)]
    c = one(page, {"type": "column", "labels": labels, "values": list(range(1, 25))})
    assert c["kind"] == "bar" and len(marks(c, "bar")) == 24
    assert all(x in c["ticks"] for x in labels), c["ticks"]
    _fake_chat(page)
    c = one(page, {"type": "column", "labels": [f"P{i}" for i in range(60)], "values": list(range(60))})
    assert c["state"] == "table" and c["tableSeen"] and len(c["rows"]) == 60 and len(c["note"]) == 1


# --------------------------------------------------------------------------------------------- what a weak model sends
GOOD = [("text numbers", {"type": "column", "labels": CITIES, "values": ["$1,200", "$950", "$40"]}, "chart"),
        ("arabic digits", {"type": "column", "unit": "$", "labels": CITIES, "values": ["١٢٠٠", "٩٥٠", "٤٠"]}, "chart"),
        ("chart.js", {"type": "bar", "data": {"labels": CITIES, "datasets": [{"label": "", "data": [1200, 950, 40]}]}}, "chart"),
        ("list of series", {"type": "column", "labels": CITIES, "series": [{"name": "Sales", "values": [1200, 950, 40]}]}, "chart"),
        ("json fence", {"type": "column", "labels": CITIES, "values": [1200, 950, 40]}, "json"),
        ("json chart fence", {"type": "column", "labels": CITIES, "values": [1200, 950, 40]}, "json chart"),
        ("comments and commas", '{"type": "column", // sales\n "labels": ["Cairo", "Dubai", "Oman",], "values": [1200, 950, 40,],}', "chart"),
        ("csv", "City,Sales\nCairo,1200\nDubai,950\nOman,40", "chart"),
        ("records", {"type": "column", "data": [{"city": "Cairo", "sales": 1200}, {"city": "Dubai", "sales": 950}, {"city": "Oman", "sales": 40}]}, "chart"),
        ("names to values", {"type": "column", "values": {"Cairo": 1200, "Dubai": "950", "Oman": 40}}, "chart"),
        ("a table", "| City | Sales |\n|---|---:|\n| Cairo | $1,200 |\n| Dubai | $950 |\n| Oman | $40 |", "chart"),
        ("lines of keys", 'type: column\ntitle: Sales\nlabels: [Cairo, Dubai, Oman]\nvalues: [1200, 950, 40]', "chart"),
        ("single quotes and bare keys", "{type: 'column', labels: ['Cairo', 'Dubai', 'Oman'], values: [1200, 950, 40]}", "chart"),
        ("thousands", {"type": "column", "labels": CITIES, "values": ["$1.2k", "$0.95k", "$40"]}, "chart"),
        ("blank lines", '{"type": "column",\n\n"labels": ["Cairo", "Dubai", "Oman"],\n\n"values": [1200, 950, 40]}', "chart")]


@pytest.mark.parametrize("what,spec,fence", GOOD, ids=[g[0] for g in GOOD])
def test_a_clumsy_block_is_still_the_right_chart(page, what, spec, fence):
    c = one(page, block(spec, fence))
    assert c["state"] == "drawn" and [r[0] for r in c["rows"]] == CITIES and [num(r[1]) for r in c["rows"]] == [1200, 950, 40]


def test_other_json_stays_code(page):
    page.evaluate("t => { applyEv({type: 'user', text: 'go', i: 0}); applyEv({type: 'assistant', text: t, i: 1}); }",
                  block({"type": "module", "name": "x", "values": [1, 2]}, "json"))
    assert page.query_selector(".msg-ai .codewrap") and not page.query_selector(".chart-box")


BAD = [("fewer values", {"type": "column", "labels": CITIES, "values": [120, 95]}, ["Cairo", "120", "95"]),
       ("more values", {"type": "column", "labels": CITIES, "values": [120, 95, 40, 7]}, ["Oman", "40", "7"]),
       ("uneven series", {"type": "line", "labels": CITIES, "series": {"A": [1, 2, 3], "B": [4, 5]}}, ["A", "B", "5"]),
       ("words", {"type": "column", "labels": CITIES, "values": ["high", "low", "about 40"]}, ["high", "about 40"]),
       ("two units", {"type": "column", "labels": CITIES, "values": ["$120", "95%", "40"]}, ["$120", "95%"]),
       ("ambiguous", {"type": "column", "labels": CITIES, "values": ["1.200,5", "2", "3"]}, ["1.200,5"]),
       ("1.200 is 1.2 or 1200", {"type": "column", "labels": CITIES, "values": ["1.200", "3.400", "2.100"]}, ["1.200", "3.400"]),
       ("nested", {"type": "column", "labels": CITIES, "values": [{"v": 120}, [95], 40]}, ["Cairo", "40"]),
       ("all zero pie", {"type": "pie", "labels": CITIES, "values": [0, 0, 0]}, ["Cairo", "0"]),
       ("all missing", {"type": "column", "labels": CITIES, "values": [None, None, None]}, ["Cairo"]),
       ("too many series", {"type": "line", "labels": ["a", "b"], "series": {f"S{i}": [i, i + 1] for i in range(12)}}, ["S0", "S11"])]


@pytest.mark.parametrize("what,spec,kept", BAD, ids=[b[0] for b in BAD])
def test_what_cannot_be_drawn_is_a_table_and_one_sentence(page, what, spec, kept):
    c = one(page, spec)
    assert c["state"] == "table" and not c["marks"] and c["tableSeen"], c["state"]
    assert len(c["note"]) == 1 and re.fullmatch(r"[A-Z][^{}\[\]_]+\.", c["note"][0]), c["note"]
    for k in kept:
        assert k in c["said"], (k, c["said"])
    assert not re.search(r'[{}]|"labels"|undefined|NaN|\[object', c["all"])


@pytest.mark.parametrize("text", ["", "{}", "[]", "null", "please draw a chart", '{"type": "pie"}', '{"type": "pie", "labels": 5, "values": "x"}'])
def test_a_block_without_numbers_is_one_sentence(page, text):
    c = one(page, block(text))
    assert c["state"] == "table" and len(c["note"]) == 1 and not c["rows"] and "{" not in c["said"]
    assert not page.errors


def test_the_same_block_twice_is_one_chart(page):
    assert len(draw(page, BASE, BASE)) == 1
    _fake_chat(page)
    assert len(draw(page, BASE, dict(BASE, values=[1, 2, 3]))) == 2


def test_nothing_in_a_block_becomes_markup_or_script(page):
    evil = '<img src=x onerror="window.hit=1"><script>window.hit=1</script>'
    c = one(page, {"type": "column", "title": evil, "unit": "<b>", "labels": [evil, "javascript:hit=1", "</svg><b>x"], "values": [3, 2, 1],
                   "onclick": "window.hit=1", "url": "https://evil.example/x.js", "image": "https://evil.example/x.png"})
    page.wait_for_timeout(300)
    assert c["title"] == evil and c["rows"][0][0] == evil
    assert page.evaluate("() => window.hit === undefined && !$$('.chart-box img, .chart-box script, .chart-box b, .chart-box iframe, .chart-box a').length")
    assert not [u for u in page.asked if "evil.example" in u]


# ------------------------------------------------------------------------------------------------ while it is written
def _stream(pg, text, i0=1, step=7, look=None):
    pg.evaluate("""([t, n, k]) => { S.cur.ready = true; S.cur.view.state = 'working'; applyEv({type: 'user', text: 'go', i: 0}); window._parts = [];
        for (let a = 0; a < t.length; a += k) window._parts.push(t.slice(a, a + k)); window._i = n; }""", [text, i0, step])
    seen = []
    while pg.evaluate("() => { if (!_parts.length) return false; applyEv({type: 'text_delta', text: _parts.shift(), i: _i++}); return true; }"):
        pg.evaluate("() => new Promise(ok => requestAnimationFrame(() => setTimeout(ok, 15)))")
        seen.append(pg.evaluate(look))
    return seen


HEIGHT = """() => { const b = $('.chart-box'); return {said: $('.msg-ai')?.innerText || '', state: b?.dataset.state || '', h: b ? Math.round(b.getBoundingClientRect().height) : 0,
    same: b ? (window._b ||= b) === b : true}; }"""


def test_nothing_jumps_and_no_code_is_seen_while_it_streams(page):
    text = "Before.\n\n" + block(dict(BASE, labels=CITIES + ["Riyadh"], values=[1, 2, 3, 4])) + "\n\nAfter it."
    page.evaluate("() => { delete window._b; }")
    seen = _stream(page, text, look=HEIGHT)
    page.evaluate("t => { applyEv({type: 'assistant', text: t, i: 900}); S.cur.view.state = 'idle'; applyEv({type: 'turn_end', i: 901}); }", text)
    settle(page)
    seen.append(page.evaluate(HEIGHT))
    boxes = [s for s in seen if s["state"]]
    assert boxes, seen[-1]
    assert boxes[0]["state"] == "loading" and boxes[-1]["state"] == "drawn" and all(s["same"] for s in boxes)
    assert max(s["h"] for s in boxes) - min(s["h"] for s in boxes) <= 1, sorted({s["h"] for s in boxes})
    assert not [s["said"] for s in seen if re.search(r'"labels|\{|"values', s["said"])]


@pytest.mark.parametrize("end", ["turn_end", "interrupted", "reopened"])
def test_a_block_the_reply_stopped_in_says_so(page, end):
    half = '```chart\n{"type": "column", "title": "Sales", "labels": ["Cairo", "Dubai", "Oman"], "values": [120, 95'
    if end == "reopened":
        reply(page, "Here:\n\n" + half)
    else:
        _stream(page, "Here:\n\n" + half, look=HEIGHT)
        page.evaluate("""([t, end]) => { if (end === 'turn_end') applyEv({type: 'assistant', text: t, i: 900}); S.cur.view.state = 'idle';
            applyEv({type: end, text: 'Stopped.', i: 901}); }""", ["Here:\n\n" + half, end])
        settle(page)
    c = page.evaluate(LOOK)[0]
    assert c["state"] == "table" and not c["marks"] and len(c["note"]) == 1 and "{" not in c["said"]
    assert [r[0] for r in c["rows"]] == ["Cairo"], "95 may be the start of 950"
    assert num(c["rows"][0][1]) == 120


def test_a_finished_block_without_its_last_fence_is_the_whole_chart(page):
    reply(page, "Here:\n\n```chart\n" + json.dumps(BASE))
    c = page.evaluate(LOOK)[0]
    assert c["state"] == "drawn" and len(marks(c, "col")) == 3 and not c["note"]


def test_a_chart_written_again_is_not_shown_while_it_is_written(page):
    text = "One.\n\n" + block(BASE) + "\n\nAgain:\n\n" + block(BASE)
    seen = _stream(page, text, look="() => $$('.chart-box').filter(b => b.offsetHeight).length")
    assert max(seen) == 1, seen


def test_words_right_after_the_block_do_not_draw_it_again(page):
    """The text goes on in the same block: the chart above it is kept, not made again with each letter."""
    text = block(BASE) + "\nCairo leads, and Dubai comes second."
    seen = _stream(page, text, step=4, look="() => { const s = $('.ch-svg'); if (s) (window._s ||= []).includes(s) || _s.push(s); return (window._s || []).length; }")
    page.evaluate("() => { delete window._s; }")
    assert max(seen) == 1 and "comes second" in page.inner_text(".msg-ai"), seen


# ------------------------------------------------------------------------------------- hover, keyboard, screen reader
def _tip(pg) -> str:
    return pg.evaluate("() => { const t = $('.ch-tip'); return t && !t.hidden && getComputedStyle(t).visibility !== 'hidden' ? t.innerText.replace(/\\s+/g, ' ').trim() : ''; }")


def test_the_value_is_shown_on_hover(page):
    c = one(page, TWO)
    m = [x for x in marks(c, "col") if x["i"] == 1][0]
    page.mouse.move(m["x"] + m["w"] / 2, m["y"] + m["h"] / 2)
    page.wait_for_function("() => $('.ch-tip') && !$('.ch-tip').hidden && $('.ch-tip').innerText.trim()", timeout=5000)
    assert all(x in _tip(page) for x in ("Dubai", "2024", "20", "2025", "18")), _tip(page)
    page.mouse.move(2, 2)
    page.wait_for_timeout(300)
    assert not _tip(page)


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_the_arrows_walk_the_values(pages, lang):
    pg = pages(lang)
    one(pg, BASE)
    assert pg.evaluate("() => $$('.chart-box [tabindex=\"0\"]').length") == 1
    pg.focus("[data-ch-plot]")
    on, back = ("ArrowRight", "ArrowLeft") if lang == "en" else ("ArrowLeft", "ArrowRight")
    pg.keyboard.press("Home")
    assert "Cairo" in _tip(pg) and "120" in _tip(pg)
    pg.keyboard.press(on)
    assert "Dubai" in _tip(pg) and "95.5" in _tip(pg)
    pg.keyboard.press(back)
    assert "Cairo" in _tip(pg)
    pg.keyboard.press("End")
    assert "Oman" in _tip(pg)
    pg.keyboard.press("Escape")
    assert not _tip(pg) and pg.evaluate("() => document.activeElement.matches('[data-ch-plot]')")


def test_a_screen_reader_gets_the_table_and_a_name(page):
    one(page, BASE)
    r = page.evaluate("""() => { const p = $('[data-ch-plot]'), t = $('table.ch-table'); return {name: p.getAttribute('aria-label') || '', role: p.getAttribute('role'),
        live: $('.ch-tip').getAttribute('aria-live'), th: $$('th', t).map(x => x.scope), hidden: getComputedStyle(t).display === 'none' || !!t.closest('[aria-hidden=true], [hidden]')}; }""")
    assert "Sales by city" in r["name"] and r["role"] and r["live"] == "polite" and not r["hidden"]
    assert set(r["th"]) == {"col", "row"}


def test_show_the_numbers(page):
    one(page, BASE)
    b = page.locator("[data-ch=numbers]")
    assert b.get_attribute("aria-expanded") == "false" and b.inner_text().strip() == "Show the numbers"
    b.click()
    assert b.get_attribute("aria-expanded") == "true" and page.evaluate(LOOK)[0]["tableSeen"]


# ----------------------------------------------------------------------------------------- languages, themes and widths
def test_arabic_reads_from_the_right(pages):
    pg = pages("ar")
    c = one(pg, {"type": "column", "title": "المبيعات", "labels": ["القاهرة", "دبي", "عمان"], "values": [120, 95, -40]})
    xs = [m["x"] for m in marks(c, "col")]
    assert xs == sorted(xs, reverse=True), "the first label stands on the right"
    assert "120" in c["rows"][0][1] and "-40" in c["rows"][2][1].replace("\u2212", "-").replace("\u2066", "")
    assert not re.search(r"[A-Za-z]{3}", c["said"]), c["said"]
    _fake_chat(pg)
    c = one(pg, {"type": "bar", "labels": ["القاهرة", "دبي"], "values": [100, 50]})
    a, b = marks(c, "bar")
    assert abs((a["x"] + a["w"]) - (b["x"] + b["w"])) < 2, "bars grow from the right"


OVER = """() => { const b = $('.chart-box'), r = b.getBoundingClientRect(), t = $$('.ch-tick', b).map(n => [n.textContent, n.getBoundingClientRect()]).filter(x => x[1].width), bad = [];
  for (const [s, a] of t) { if (a.left < r.left - 1 || a.right > r.right + 1) bad.push('out: ' + s); for (const [u, c] of t) if (s !== u && a.left < c.right - 1 && c.left < a.right - 1 && a.top < c.bottom - 2 && c.top < a.bottom - 2) bad.push(s + ' / ' + u); }
  return bad.concat(b.scrollWidth > b.clientWidth + 1 ? ['wider than its box'] : []); }"""


@pytest.mark.parametrize("lang", ["en", "ar"])
@pytest.mark.parametrize("width", [1280, 420])
@pytest.mark.parametrize("kind", ["column", "bar", "line", "pie"])
def test_no_words_run_into_each_other(pages, lang, width, kind):
    pg = pages(lang)
    pg.set_viewport_size({"width": width, "height": 700})
    c = one(pg, {"type": kind, "labels": [f"Quarter {i} of the year" for i in range(1, 9)], "values": [1200000, 2, 3, 4, 5, 6, 7, 800000]})
    assert c["state"] == "drawn" and pg.evaluate(OVER) == []


def test_a_chart_follows_the_width_of_the_window(page):
    one(page, BASE)
    page.set_viewport_size({"width": 420, "height": 700})
    page.wait_for_timeout(500)
    assert page.evaluate(OVER) == []


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_series_can_be_told_apart_in_both_themes(page, scheme):
    page.emulate_media(color_scheme=scheme)
    c = one(page, {"type": "column", "labels": ["a", "b"], "series": {f"Series {i}": [i + 1, i + 2] for i in range(8)}})
    colours = [m["color"] for m in marks(c, "col") if m["i"] == 0]
    assert len(set(colours)) == 8
    bg, ink = page.evaluate("() => [getComputedStyle(document.body).backgroundColor, getComputedStyle($('.ch-tick')).fill]")
    assert _ratio(ink, bg) >= 4.5
    low = 3 if scheme == "dark" else 1.9                                    # light yellow is paler: its number is in the table
    assert all(_ratio(x, bg) >= low for x in colours), [(x, round(_ratio(x, bg), 2)) for x in colours]
    # neighbours stay apart for the three kinds of colour blindness (Machado 2009, linear light, then OKLab)
    assert min(_apart(a, b) for a, b in zip(colours, colours[1:])) >= 5, colours


def _apart(a: str, b: str) -> float:
    see = (((1, 0, 0), (0, 1, 0), (0, 0, 1)),
           ((.152286, 1.052583, -.204868), (.114503, .786281, .099216), (-.003882, -.048116, 1.051998)),
           ((.367322, .860646, -.227968), (.280085, .672501, .047413), (-.011820, .042940, .968881)),
           ((1.255528, -.076749, -.178779), (-.078411, .930809, .147602), (.004733, .691367, .303900)))

    def lab(c, m):
        v = [float(x) / 255 for x in re.findall(r"[\d.]+", c)[:3]]
        v = [x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in v]
        r, g, b_ = (min(1, max(0, sum(p * q for p, q in zip(row, v)))) for row in m)
        l_, m_, s_ = ((.4122214708 * r + .5363325363 * g + .0514459929 * b_) ** (1 / 3), (.2119034982 * r + .6806995451 * g + .1073969566 * b_) ** (1 / 3),
                      (.0883024619 * r + .2817188376 * g + .6299787005 * b_) ** (1 / 3))
        return (.2104542553 * l_ + .793617785 * m_ - .0040720468 * s_, 1.9779984951 * l_ - 2.428592205 * m_ + .4505937099 * s_,
                .0259040371 * l_ + .7827717662 * m_ - .808675766 * s_)
    return min(100 * sum((p - q) ** 2 for p, q in zip(lab(a, m), lab(b, m))) ** .5 for m in see)


# ------------------------------------------------------------------------------------------------- keeping a chart
def _picture(data: bytes):
    Image = pytest.importorskip("PIL.Image")
    im = Image.open(io.BytesIO(data))
    im.load()
    return im.convert("RGB")


def test_save_as_picture(page):
    page.emulate_media(color_scheme="dark")
    one(page, BASE)
    assert page.inner_text("[data-ch=picture]").strip() == "Save as picture"
    page.click("[data-ch=picture]")
    page.wait_for_function("() => /Downloads/.test(document.body.innerText)", timeout=15000)
    f = page.down / "Sales by city.png"
    im = _picture(f.read_bytes())
    assert im.width >= 1000 and im.getpixel((2, 2)) == (255, 255, 255), "a picture is for paper and slides: white"
    assert len(im.getcolors(1 << 24)) > 20, "it is empty"


@pytest.mark.parametrize("body,why", [({"name": "x", "png": "data:text/html;base64,PGI+"}, "not a picture"), ({"name": "x"}, "nothing"),
                                      ({"name": "../../evil", "png": "ok"}, "a name is not a path")])
def test_the_save_route_takes_only_a_picture_and_only_to_downloads(page, body, why):
    one(page, BASE)
    if body.get("png") == "ok":
        body = dict(body, png=page.evaluate("s => chartParts(s).then(r => r.png)", json.dumps(BASE)))
    r = page.evaluate("""async b => { const r = await fetch('/api/chart/save', {method: 'POST', headers: {'X-Meshpool-Token': MP.token, 'Content-Type': 'application/json'}, body: JSON.stringify(b)});
        return [r.status, await r.json()]; }""", body)
    if "evil" in body["name"]:
        assert r[0] == 200 and Path(r[1]["path"]).parent == page.down, r
    else:
        assert r[0] == 400 and r[1]["error"].endswith("."), r


def test_the_one_function_for_copy_and_export(page):
    src = json.dumps(BASE)
    r = page.evaluate("s => chartParts(s)", "\n" + src + "\n")
    assert r["source"] == src and r["title"] == "Sales by city" and r["head"][1:] and len(r["head"]) == 2
    assert [x[0] for x in r["rows"]] == CITIES and r["svg"].startswith("<svg") and "<script" not in r["svg"]
    assert _picture(base64.b64decode(r["png"].split("base64,", 1)[1])).width >= 1000
    r = page.evaluate("s => chartParts(s)", json.dumps(dict(BASE, values=[1, 2])))
    assert r["png"] is None and r["svg"] is None and r["note"] and r["rows"]


def test_a_copied_reply_carries_the_picture_and_the_table(page):
    one(page, BASE)
    page.click(".racts010 [data-ra=copy]")
    page.wait_for_timeout(1500)
    html, text = page.evaluate("""async () => { const i = (await navigator.clipboard.read())[0], g = async t => (await i.getType(t)).text(); return [await g('text/html'), await g('text/plain')]; }""")
    assert "data:image/png;base64," in html and "<table" in html and "Cairo" in html
    assert "Cairo\t120" in text and "Sales by city" in text
    for x in ('"labels"', "Save as picture", "Show the numbers"):
        assert x not in html and x not in text, x


def test_read_aloud_does_not_read_the_code(page):
    said = page.evaluate("t => readLines(t).join(' ')", "Look at this.\n\n" + block(BASE) + "\n\nCairo leads.")
    assert "Look at this" in said and "Cairo leads" in said and "labels" not in said and "values" not in said


def test_open_as_artifact(page):
    """In a real chat with the scripted model (testkit/mock_llm.py, "chart demo"), on a page of its own."""
    app, page = page.app, page.context.browser.new_page(viewport={"width": 1280, "height": 800})
    page.add_init_script("try { localStorage.setItem('mp_onbDone', '1'); localStorage.removeItem('mp_last_chat'); } catch (e) {}")
    page.goto(app.base + "/")
    page.wait_for_selector("#newThread", timeout=30000)
    page.evaluate("() => { newThread(); }")
    page.wait_for_selector("#input")
    page.fill("#input", "chart demo")
    page.click("#sendBtn")
    try:
        page.wait_for_function("() => !!$('.msg-ai') && !cfg().busy && /That is the chart/.test($('#col').innerText)", timeout=30000)
    except sync_api.TimeoutError:
        pytest.fail("the scripted model did not answer; the page shows: " + page.evaluate("() => document.body.innerText.slice(-900)"))
    settle(page)
    page.click("[data-ch=artifact]")
    page.wait_for_selector(".pv-frame", timeout=15000)
    f = page.query_selector(".pv-frame")
    assert "allow-same-origin" not in (f.get_attribute("sandbox") or "allow-same-origin")
    fr = f.content_frame()
    fr.wait_for_selector("svg")
    assert "Cairo" in fr.inner_text("table") and not fr.query_selector("script")
    names = [a["name"] for a in app.api("/api/hub/artifacts")["artifacts"]]
    assert "Sales by city.html" in names, names
    page.close()


# --------------------------------------------------------------------------------------------- the model is told of it
def test_the_model_knows_the_block():
    """It guessed at Mermaid's beta chart before: no prompt said that a reply can hold a chart."""
    from meshpool_harness.agent import core
    for text in (core._codex_prompt(lean=True, work=True), core.WORK_SYSTEM):
        assert "```chart" in text and '"labels"' in text and '"values"' in text


def test_the_words_are_in_both_languages():
    en, ar = (json.loads((UI / "strings" / f"{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar"))
    keys = [k for k in en if k.startswith("chart.")]
    assert len(keys) >= 8 and all(ar.get(k) and ar[k] != en[k] for k in keys)


def test_a_page_of_a_chart_stays_in_artifacts_and_is_not_made_twice(tmp_path, monkeypatch):
    from meshpool_harness.ui import agent_api as A, chart_api as CA
    root = tmp_path / "work"
    root.mkdir()
    monkeypatch.setattr(A, "SESSIONS", tmp_path / "s")
    (tmp_path / "s" / "c1").mkdir(parents=True)
    monkeypatch.setattr(A, "get", lambda sid: type("S", (), {"workdir": str(root)})())
    ask = lambda html, name="Sales": CA.artifact({"chat": "c1", "name": name, "html": "<!doctype html>" + html})["path"]  # noqa: E731
    (root / "Sales.html").write_text("mine", encoding="utf-8")
    assert ask("a") == "Sales (2).html" == ask("a") and ask("b") == "Sales (3).html"
    assert (root / "Sales.html").read_text(encoding="utf-8") == "mine", "a file of the person is never written over"
    assert [c["path"] for t in CA.made("c1") for c in t["changed"]] == ["Sales (2).html", "Sales (3).html"]
    assert ask("c", "../../x/evil") == "x evil.html" and (root / "x evil.html").is_file()
    with pytest.raises(ValueError):
        ask("<script>1</script>")
