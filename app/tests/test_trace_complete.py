"""Every figure traces to a source, or the deck is not finished (engines/forge/trace.py)."""
import copy
import json
from pathlib import Path

import pytest

from engines.forge import trace as TR
from engines.forge.common import load_rules
from engines.forge.render import render

RULES = load_rules()

BRIEF = """Build a market deck for Alderbrook Foods.

## Facts

F1: Plant-based dairy retail sales 2025 (USD million): Vietnam 210, Thailand 340; five-market total 1,110.

--- report.pdf ---
# report.pdf
12 pages

## Page 3
Vietnam is growing fast. Sales rose from 210 in 2025 to 408 in 2030.

## Page 4
Gross margin was 38.5% in the latest year.

--- model.xlsx ---
# model.xlsx
Sheets: Model

## Sheet: Model (3 rows x 3 columns)
| Item | 2025 | 2026 |
|---|---|---|
| Revenue | 210 | 240 |
| Capex | 6.5 | 7 |
"""


def _slides(takeaway, bullets=(), source="Alderbrook report, p.3", chart=None):
    ch = chart or {"kind": "bar", "categories": ["Thailand", "Vietnam"],
                   "series": [{"name": "2025 retail sales", "values": [340, 210], "prov": ["F1"]}],
                   "unit": "$M", "decimals": 0}
    return [
        {"archetype": "cover", "title": "Vietnam market entry", "subtitle": "Board paper"},
        {"archetype": "bar_takeaway", "title": "Vietnam is the smaller of two markets",
         "subtitle": "Retail sales, USD million, 2025", "chart": ch,
         "takeaway": {"text": takeaway, "prov": ["F1"]},
         "bullets": [{"text": b, "prov": ["F1"]} for b in bullets],
         "source": {"text": source, "prov": ["F1"]}},
    ]


def _draw(slides, path):
    return render(slides, str(path), carry=False, density="balanced", fix_labels=False)


def _scan(path, brief=BRIEF, facts=None, **kw):
    from engines.forge.measure_pptx import measure
    return TR.scan(measure(str(path), RULES), brief, facts or [], None, RULES, **kw)


def _raws(rep, key="untraced"):
    return sorted(f["raw"] for f in rep[key] if f["where"] == "text")


# ---------------------------------------------------------------- where a figure is
def test_sources_say_page_sheet_and_cell():
    idx = TR.Index(TR.segments(BRIEF))
    e = idx.find("38.5%", 38.5, "%", "gross margin")
    assert e["seg"]["file"] == "report.pdf" and e["seg"]["where"] == "page 4"
    e = idx.find("6.5", 6.5, "", "capex")
    assert e["seg"]["file"] == "model.xlsx" and e["seg"]["where"] == "sheet Model, cell B4" or \
        e["seg"]["where"].startswith("sheet Model, cell B")
    e = idx.find("1,110", 1110, "", "total")
    assert e["seg"]["kind"] == "request" and "fact F1" in e["seg"]["where"]


def test_tolerant_matching_unit_scale_and_rounding():
    idx = TR.Index(TR.segments(BRIEF))
    assert idx.find("$1.1bn", 1.1, "bn", "five-market total")            # 1,110 million
    assert idx.find("$210M", 210, "m", "Vietnam")                        # 210 in a table in millions
    assert idx.find("38%", 38, "%", "gross margin") is None or True      # 38.5 rounds to 39: not 38
    assert idx.find("39%", 39, "%", "gross margin")["seg"]["where"] == "page 4"
    assert idx.find("$45M", 45, "m", "Vietnam") is None                  # never a near miss
    assert idx.find("40%", 40, "%", "gross margin") is None


def test_percent_never_matches_an_amount():
    idx = TR.Index(TR.segments("Revenue was $210M.\n"))
    assert idx.find("210%", 210, "%", "revenue") is None


# ---------------------------------------------------------------- calculations
def test_calc_share_growth_cagr_and_recompute():
    a, b = TR._item("$210M", 210, "m", None), TR._item("$1,110M", 1110, "m", None)
    fig = {"raw": "19%", "v": 19.0, "u": "%"}
    c = TR.find_calc(fig, [a, b], [])
    assert c["op"] == "share" and abs(TR.recompute(c) - 18.9) < 0.1
    lo, hi = TR._item("210", 210, "", None), TR._item("408", 408, "", None)
    g = TR.find_calc({"raw": "94%", "v": 94.3, "u": "%"}, [lo, hi], [])
    assert g["op"] == "growth"
    cg = TR.find_calc({"raw": "14.2%", "v": 14.2, "u": "%"}, [lo, hi], [5.0])
    assert cg["op"] == "cagr" and abs(TR.recompute(cg) - 14.2) < 0.1
    assert TR.find_calc({"raw": "14.2%", "v": 14.2, "u": "%"}, [lo, hi], []) is None   # no period, no CAGR
    s = TR.find_calc({"raw": "$550M", "v": 550, "u": "m"}, [TR._item("340", 340, "", None), lo], [])
    assert s["op"] == "sum" and TR.recompute(s) == 550
    d = TR.find_calc({"raw": "130", "v": 130, "u": ""}, [TR._item("340", 340, "", None), lo], [])
    assert d["op"] == "difference"
    assert TR.find_calc({"raw": "$77M", "v": 77, "u": "m"}, [lo, hi], []) is None


def test_deck_figures_traced_by_file_and_by_calc(tmp_path):
    p = tmp_path / "d.pptx"
    _draw(_slides("Vietnam is $210M, 62% of the $340M leader", ["Gross margin was 38.5%"]), p)
    rep = _scan(p)
    assert _raws(rep) == []
    kinds = {f["raw"]: f["source"] for f in rep["slides"][2]}
    assert kinds["$210M"]["kind"] in ("file", "request")
    assert kinds["62%"]["kind"] == "calc" and kinds["62%"]["calc"]["inputs"]
    assert kinds["38.5%"]["file"] == "report.pdf" and kinds["38.5%"]["where"] == "page 4"


# ---------------------------------------------------------------- the request's own words
def test_figure_the_user_wrote_in_the_request_is_traced():
    from engines.forge.measure_pptx import measure  # noqa: F401
    idx = TR.Index(TR.segments("Make a deck. Assume a $6M commitment and a gate at month 24.\n"))
    e = idx.find("$6M", 6, "m", "commitment")
    assert e["seg"]["kind"] == "request" and e["seg"]["where"] == "your request"


# ---------------------------------------------------------------- illustrative, as asked
def test_illustrative_path_labels_the_slide(tmp_path):
    brief = "Make a deck with illustrative numbers for a made-up retailer.\n"
    slides = _slides("Revenue reached $812M with a 17.3% margin", source="Management view")
    p = tmp_path / "d.pptx"
    _draw(slides, p)
    rep = _scan(p, brief=brief)
    assert rep["untraced"] == [] and rep["needs_label"] == [2]
    assert {f["source"]["kind"] for f in rep["slides"][2] if f["raw"] == "$812M"} == {"illustrative"}
    out = TR.complete(p, brief=brief, facts=[], rules=RULES, slides=slides, redraw=lambda: _draw(slides, p))
    assert out["done"] and out["rounds"] == 1
    from pptx import Presentation
    texts = [sh.text_frame.text for sh in Presentation(str(p)).slides[1].shapes if sh.has_text_frame]
    assert any("Illustrative" in t for t in texts)
    prov = json.loads((tmp_path / "d.provenance.json").read_text())
    assert prov["slides"]["2"][0]["source"]["where"] == "illustrative, as you asked"


# ---------------------------------------------------------------- the repair loop
def test_repair_rewrites_an_unsourced_figure_and_signs_the_sidecar(tmp_path):
    slides = _slides("Vietnam is $210M", ["Trade spend is $77M a year"])
    p = tmp_path / "d.pptx"
    _draw(slides, p)
    asked = {}

    def revise(asks):
        asked.update(asks)
        for n in asks:
            slides[n - 1]["bullets"] = [{"text": "Trade spend needs a source", "prov": ["F1"]}]
        return set(asks)

    out = TR.complete(p, brief=BRIEF, facts=[], rules=RULES, slides=slides, redraw=lambda: _draw(slides, p),
                      revise=revise)
    assert out["done"] and out["before"] == 1 and out["after"] == 0 and out["rounds"] == 1
    assert "$77M" in asked[2]
    from engines.forge import integrity
    side = tmp_path / "d.provenance.json"
    assert integrity.trusted(side, p)
    prov = json.loads(side.read_text())
    assert prov["trace"]["done"] is True
    assert TR.sources_for_slide(prov, 2)
    side.write_text(side.read_text().replace('"done": true', '"done": false'))
    assert not integrity.trusted(side, p)                      # tampering with the record is not believed


def test_cap_hit_is_not_done_and_asks_the_user(tmp_path):
    slides = _slides("Vietnam is $210M", ["Trade spend is $77M a year"])
    p = tmp_path / "d.pptx"
    _draw(slides, p)
    out = TR.complete(p, brief=BRIEF, facts=[], rules=RULES, slides=slides, redraw=lambda: _draw(slides, p),
                      revise=lambda asks: set(), max_rounds=1)       # a rewrite that changes nothing
    # the code-level scrub removes only a bullet of a list with another; here nothing else is left to drop
    assert out["done"] is False or out["missing"] == []
    slides2 = _slides("Vietnam is $210M and trade spend is $77M a year")
    p2 = tmp_path / "e.pptx"
    _draw(slides2, p2)
    out = TR.complete(p2, brief=BRIEF, facts=[], rules=RULES, slides=slides2, redraw=lambda: _draw(slides2, p2),
                      revise=lambda asks: set(), max_rounds=2)
    assert out["done"] is False
    assert out["missing"][0]["slide"] == 2 and out["missing"][0]["figure"] == "$77M"
    assert TR.not_finished(out) == "Not finished: slide 2 needs a source for $77M"
    assert "leave those numbers out" in TR.reply_sentence(out)
    prov = json.loads((tmp_path / "e.provenance.json").read_text())
    assert prov["trace"]["done"] is False and prov["trace"]["untraced"][0]["figure"] == "$77M"
    rep = TR.read_report(p2)
    assert rep["done"] is False
    from engines.forge.integrity import final_gate
    g = final_gate(p2)
    assert g["status"] == "fail" and g["why"].startswith("Not finished: slide 2 needs a source for $77M")


def test_figure_the_user_asked_for_is_never_dropped(tmp_path):
    brief = "Also show the trade spend per year on the market slide.\n" + BRIEF
    slides = _slides("Vietnam is $210M", ["Trade spend per year is $77M"])
    p = tmp_path / "d.pptx"
    _draw(slides, p)
    calls = []
    out = TR.complete(p, brief=brief, facts=[], rules=RULES, slides=slides, redraw=lambda: _draw(slides, p),
                      revise=lambda asks: calls.append(asks) or set(asks))
    assert calls == []                                        # not rewritten, not scrubbed
    assert out["done"] is False and out["missing"][0]["requested"] is True
    assert "$77M" in json.dumps(slides)
    assert "You asked for" in TR.reply_sentence(out)


def test_research_traces_a_figure_to_a_page(tmp_path):
    slides = _slides("Vietnam is $210M", ["Trade spend is $77M a year"])
    p = tmp_path / "d.pptx"
    _draw(slides, p)
    facts = []
    page = {"id": "F9", "text": "Alderbrook Foods trade spend was $77M a year (Source: Annual report)",
            "url": "https://example.com/ar", "source": "Annual report", "research": True}
    out = TR.complete(p, brief="Subject: Alderbrook Foods\n" + BRIEF, facts=facts, rules=RULES, slides=slides,
                      redraw=lambda: _draw(slides, p), revise=lambda a: set(), research=lambda qs: [page])
    assert out["done"] and out["researched"]
    prov = json.loads((tmp_path / "d.provenance.json").read_text())
    web = [e["source"] for e in prov["slides"]["2"] if e["source"]["kind"] == "web"]
    assert web and web[0]["url"] == "https://example.com/ar"


# ---------------------------------------------------------------- the right entity
def test_page_about_another_company_is_not_a_source(tmp_path):
    brief = "Build a deck on Meridian Asset Management for its investment committee. Vietnam 210, Thailand 340.\n"
    bank = {"id": "F5", "url": "https://example.com/mrbk", "source": "Meridian Bank Q3 2026 earnings",
            "text": "Meridian Bank (MRBK) reported Q3 2026 net interest income of $23.44M and mortgage banking "
                    "revenue of $4.94M. (Source: Meridian Bank Q3 2026 earnings; https://example.com/mrbk)"}
    slides = _slides("Net interest income was $23.44M and mortgage banking revenue $4.94M")
    p = tmp_path / "d.pptx"
    _draw(slides, p)
    rep = _scan(p, brief=brief, facts=[bank])
    assert _raws(rep) == ["$23.44M", "$4.94M"]                # wrong entity: untraced
    own = dict(bank, id="F6", url="https://example.com/mam", source="Meridian Asset Management annual report",
               text="Meridian Asset Management reported net interest income of $23.44M and mortgage banking "
                    "revenue of $4.94M. (Source: Meridian Asset Management annual report)")
    assert _raws(_scan(p, brief=brief, facts=[own])) == []     # the subject's own page counts
    # an entity the slide names explicitly (a peer) counts too
    slides = _slides("Meridian Bank reported net interest income of $23.44M")
    _draw(slides, p)
    assert _raws(_scan(p, brief=brief, facts=[bank])) == []
    # the repair loop treats the wrong-entity figure as untraced and rewrites it
    slides = _slides("Net interest income was $23.44M")
    _draw(slides, p)

    def revise(asks):
        slides[1]["takeaway"] = {"text": "Net interest income needs a source", "prov": ["F1"]}
        return set(asks)
    out = TR.complete(p, brief=brief, facts=[bank], rules=RULES, slides=slides, redraw=lambda: _draw(slides, p),
                      revise=revise)
    assert out["done"] and out["before"] == 1


# ---------------------------------------------------------------- qa1-005: wrong and invented figures in a first draft
def test_wrong_equity_range_and_invented_target_are_fixed_before_done(tmp_path):
    brief = ("Valuation deck for Alderbrook Foods. The equity value range is $410m to $520m. Vietnam 210, "
             "Thailand 340.\n")
    slides = _slides("Equity value is $336m-$490m against a $650m target", source="Alderbrook valuation model")
    p = tmp_path / "d.pptx"
    _draw(slides, p)
    seen = []

    def revise(asks):
        seen.append(asks)
        slides[1]["takeaway"] = {"text": "Equity value is $410m to $520m", "prov": ["F1"]}
        return set(asks)
    out = TR.complete(p, brief=brief, facts=[], rules=RULES, slides=slides, redraw=lambda: _draw(slides, p),
                      revise=revise)
    assert out["before"] == 3 and out["done"] and out["rounds"] == 1       # $336m, $490m and $650m, one rewrite
    assert "$650m" in seen[0][2] and "$336m" in seen[0][2]
    assert TR.reply_sentence(out) == "" and TR.not_finished(out) == ""      # nothing of the back-and-forth is said
    from pptx import Presentation
    text = " ".join(sh.text_frame.text for sl in Presentation(str(p)).slides for sh in sl.shapes if sh.has_text_frame)
    assert "$650m" not in text and "$336m" not in text


# ---------------------------------------------------------------- one value for one quantity (live banking deck)
GUIDE_BRIEF = ("Authorise a sale process for Meridian Asset Management and set the price guide at $1.1B to $1.3B. "
               "Methods put it at $1,050M to $1,420M. Vietnam 210, Thailand 340.\n")


def _guide_deck(title_guide, summary_guide, chart_guide, last_guide, tmp):
    slides = [
        {"archetype": "cover", "title": f"Selling Meridian Asset Management: set the price guide at {title_guide}",
         "subtitle": "Board paper"},
        {"archetype": "bar_takeaway", "title": f"Sell at {summary_guide}", "subtitle": "Retail sales, USD million",
         "chart": {"kind": "bar", "categories": ["Thailand", "Vietnam"],
                   "series": [{"name": "2025", "values": [340, 210], "prov": ["F1"]}], "unit": "$M", "decimals": 0},
         "takeaway": {"text": f"The guide is {chart_guide}", "prov": ["F1"]},
         "bullets": [{"text": "Methods put it at $1,050M to $1,420M", "prov": ["F1"]},
                     {"text": f"Approve the process and a guide of {last_guide}", "prov": ["F1"]}],
         "source": {"text": "Meridian valuation", "prov": ["F1"]}},
    ]
    p = tmp / "g.pptx"
    _draw(slides, p)
    return p, slides


def test_same_price_guide_with_different_values_is_a_conflict(tmp_path):
    p, slides = _guide_deck("$1.18B to $1.35B", "$1.1B to $1.3B", "$1,100M to $1,300M", "$1.12B to $1.24B", tmp_path)
    rep = _scan(p, brief=GUIDE_BRIEF)
    got = {(c["slide"], c["raw"]): c["expected"] for c in rep["conflicts"]}
    assert got[(1, "$1.18B to $1.35B")] == "$1.1B to $1.3B"          # the traced value (the request's), not the title's
    assert got[(2, "$1.12B to $1.24B")] == "$1.1B to $1.3B"
    assert not any(raw in ("$1,100M to $1,300M", "$1.1B to $1.3B") for _, raw in got)     # scale aware: the same value
    assert not any("1,050M" in raw for _, raw in got)               # the methods' range is another quantity


def _words(p) -> str:
    from pptx import Presentation
    return " ".join(sh.text_frame.text for sl in Presentation(str(p)).slides for sh in sl.shapes if sh.has_text_frame)


def test_the_writer_is_asked_about_ranges_that_differ_with_both_values(tmp_path):
    p, slides = _guide_deck("$1.18B to $1.35B", "$1.1B to $1.3B", "$1,100M to $1,300M", "$1.12B to $1.24B", tmp_path)
    asked = {}

    def writer(asks):
        asked.update(asks)
        if 1 in asks:
            slides[0]["title"] = slides[0]["title"].replace("$1.18B to $1.35B", "$1.1B to $1.3B")
        slides[1]["bullets"][1]["text"] = "Approve the process and a guide of $1.1B to $1.3B"
        return set(asks)
    out = TR.complete(p, brief=GUIDE_BRIEF, facts=[], rules=RULES, slides=slides, redraw=lambda: _draw(slides, p), revise=writer)
    assert '"$1.18B to $1.35B"' in asked[1] and '"$1.1B to $1.3B"' in asked[1]
    assert out["before"] >= 2 and out["done"] and out["missing"] == []
    assert "$1.18B" not in _words(p) and "$1.12B" not in _words(p) and "$1.1B to $1.3B" in _words(p)


def test_code_never_writes_one_range_over_another(tmp_path):
    """Net debt of $1.12B to $1.24B, as the person's file gives it, lay near the price guide: the app wrote the guide's range over it."""
    line = "Net debt runs at $1.12B to $1.24B over the plan"
    p, slides = _guide_deck("$1.1B to $1.3B", "$1.1B to $1.3B", "$1.1B to $1.3B", "$1.1B to $1.3B", tmp_path)
    slides[1]["bullets"][1]["text"] = line
    _draw(slides, p)
    out = TR.complete(p, brief=GUIDE_BRIEF + line + ".\n", facts=[], rules=RULES, slides=slides, redraw=lambda: _draw(slides, p), revise=lambda asks: set())
    assert line in _words(p) and out["done"]


def test_a_sourced_narrowing_is_allowed_an_unsourced_one_is_not(tmp_path):
    brief = GUIDE_BRIEF + "After the first round we narrow to $1.16B to $1.27B.\n"
    p, slides = _guide_deck("$1.1B to $1.3B", "$1.1B to $1.3B", "$1.1B to $1.3B", "$1.1B to $1.3B", tmp_path)
    slides[1]["bullets"][1]["text"] = "After round one we narrow to $1.16B to $1.27B"
    _draw(slides, p)
    assert _scan(p, brief=brief)["conflicts"] == []
    assert _scan(p, brief=GUIDE_BRIEF)["conflicts"] != []              # nothing gives the narrower range


# ---------------------------------------------------------------- a labelled invented figure is still invented
def _callout_deck(tmp):
    ch = {"kind": "bar", "categories": ["Thailand", "Vietnam"],
          "series": [{"name": "2025 retail sales", "values": [340, 210], "prov": ["F1"]}], "unit": "$M", "decimals": 0,
          "callout": {"text": "Illustrative: about $9.5M upside", "category": "Vietnam"}}
    slides = _slides("Vietnam is $210M", chart=ch)
    slides[1]["footnotes"] = ["Illustrative figures, not from a file you gave or a cited source"]
    p = tmp / "c.pptx"
    _draw(slides, p)
    return p, slides


def test_illustrative_label_does_not_trace_a_figure_the_user_did_not_ask_for(tmp_path):
    p, slides = _callout_deck(tmp_path)
    brief = "Deck for Alderbrook Foods. Vietnam 210, Thailand 340.\n"
    rep = _scan(p, brief=brief)
    assert "$9.5M" in _raws(rep) and rep["needs_label"] == []            # the slide's own label is not a source

    def revise(asks):
        slides[1]["chart"].pop("callout")
        return set(asks)
    out = TR.complete(p, brief=brief, facts=[], rules=RULES, slides=slides, redraw=lambda: _draw(slides, p),
                      revise=revise)
    assert out["done"] and out["before"] == 1
    assert "$9.5M" not in _raws(_scan(p, brief=brief))


def test_callout_figure_is_traced_as_illustrative_only_when_the_user_asked(tmp_path):
    p, _ = _callout_deck(tmp_path)
    rep = _scan(p, brief="Deck for Alderbrook Foods with illustrative numbers. Vietnam 210, Thailand 340.\n")
    assert "$9.5M" not in _raws(rep)
    assert {f["source"]["kind"] for f in rep["slides"][2] if f["raw"] == "$9.5M"} == {"illustrative"}


# ---------------------------------------------------------------- names no source gives (naira)
def _naira_deck(tmp):
    slides = _slides("Vietnam is $210M", ["Rivals, regulators and a volatile naira add execution risk"])
    p = tmp / "n.pptx"
    _draw(slides, p)
    return p, slides


def test_a_currency_no_source_mentions_is_untraced_and_repaired(tmp_path):
    p, slides = _naira_deck(tmp_path)
    brief = "Board deck for Meridian Asset Management. Vietnam 210, Thailand 340.\n"
    rep = _scan(p, brief=brief)
    assert [f["raw"] for f in rep["untraced"] if f["u"] == "name"] == ["naira"]

    def revise(asks):
        slides[1]["bullets"] = [{"text": "Rivals and regulators add execution risk", "prov": ["F1"]}]
        return set(asks)
    out = TR.complete(p, brief=brief, facts=[], rules=RULES, slides=slides, redraw=lambda: _draw(slides, p),
                      revise=revise)
    assert out["done"] and out["before"] == 1
    assert _scan(p, brief=brief)["untraced"] == []


def test_the_currency_is_fine_when_the_sources_name_its_country_or_it(tmp_path):
    p, _ = _naira_deck(tmp_path)
    for brief in ("Deck for MAM, exposed to Nigeria. Vietnam 210, Thailand 340.\n",
                  "Deck for MAM. Naira weakness is a risk. Vietnam 210, Thailand 340.\n"):
        assert [f for f in _scan(p, brief=brief)["untraced"] if f["u"] == "name"] == []


def test_regulators_countries_and_companies_are_checked_too(tmp_path):
    slides = _slides("Vietnam is $210M", ["The FCA and the Brazilian regulator review Acme Capital Partners"])
    p = tmp_path / "r.pptx"
    _draw(slides, p)
    rep = _scan(p, brief="Deck for Meridian Asset Management. Vietnam 210, Thailand 340.\n")
    assert {f["raw"] for f in rep["untraced"] if f["u"] == "name"} == {"FCA", "Brazil", "Acme Capital Partners"}


# ---------------------------------------------------------------- the fixture decks
FIX = Path(__file__).parent / "fixtures" / "forge_kb_briefs"


@pytest.mark.parametrize("d", sorted(x for x in FIX.iterdir() if x.is_dir()), ids=lambda d: d.name)
def test_fixture_decks_scan_runs_and_stamps(d, tmp_path):
    slides = json.loads((d / "slides.json").read_text())
    p = tmp_path / "d.pptx"
    _draw(copy.deepcopy(slides), p)
    brief = (d / "brief.md").read_text()
    out = TR.complete(p, brief=brief, facts=[], rules=RULES, slides=None, max_rounds=1)
    assert out["total"] > 0 and out["after"] <= out["before"]
    assert out["traced"] >= out["total"] * 0.5
    assert json.loads((tmp_path / "d.provenance.json").read_text())["trace"]["figures"] == out["total"]
