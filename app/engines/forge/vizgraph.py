"""A small graph of how a message becomes a picture: which chart kind, which slide composition and which annotations
prove which kind of point, and what a deck must do so its pages do not all look the same.

Nodes: intent (what the slide must prove), shape (what the data looks like), form (a slide composition), kind (a
chart kind), annotation (what makes a chart explain), layout (a built-in layout), constraint (a template or a brief
excluding something). Edges: fits (intent -> kind or form), needs (kind -> data shape, a hard gate generated from
chartforms.kind_problems), realised_by (kind -> form), pairs_with (kind -> annotation), conflicts, allowed_by
(strict template decks), instance_of (layout -> form). Every edge says where it comes from: "read" (taken from code or
data in this repo) or "inferred" (a judgement, with a confidence). The shipped prior is data/vizgraph.json, generated
by testkit/forge_vizgraph_build.py; what a user's own decks teach it lives in <home>/vizgraph.sqlite (Beta counts per
edge, updated by record()).

The selector (assign) takes the deck's storyline and gives each slide a form, a chart kind and annotations plus two
ranked alternatives, by a small beam search over the whole deck with rhythm rules: a hero page opens a section, at
most two dense pages in a row, no composition on more than about 30 percent of the slides, neighbours never share a
composition (mirrored grid layouts are different compositions).

    python -m engines.forge.vizgraph explain "revenue grew 17% a year"     # the path and why
    python -m engines.forge.vizgraph report                                # god nodes and communities
"""
from __future__ import annotations

import json
import math
import os
import re
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


HERE = Path(__file__).resolve().parent
DATA = HERE / "data" / "vizgraph.json"
PRIOR = 2.0                       # Beta(2, 2): no evidence leaves a weight where it was
MULT_MIN, MULT_MAX = 0.35, 1.6    # what learning can do to a prior weight
SHARE_CAP = 0.30                  # no composition on more than this share of a deck's slides
BEAM = 4
TOP = 7                           # candidates kept per slide

# ------------------------------------------------------------------------------------------------ the seed tables
# Intents: what a slide must prove. "re" reads the title, the visual and the needs line. Order matters (first hit).
INTENTS = {
    "bridge": ("a change between two totals, explained", r"\bfrom\b[^.]{0,40}\bto\b[^.]{0,30}(?:bridge|walk|adjust|driver|explain)|bridge|walk\b|waterfall|"
               r"adjust(?:ed|ment)s?\b|reconcil|ebitda from|\bless\b.{0,20}\bplus\b"),
    "valuation_range": ("a value as a range by method", r"football|valuation range|worth\b.{0,30}\$|value[sd]? between|"
                        r"range of value|methods? put|implied (?:value|ev|equity)"),
    "multiples": ("comps and multiples against peers", r"multiple|ev/ebitda|ev / ebitda|p/e\b|trading comps|comparables|"
                  r"precedent|peers? (?:trade|multiple)|vs\.? peers|benchmark"),
    "ranking": ("a ranking or a comparison across items", r"rank|largest|biggest|top \d|top (?:three|five|ten)|share of|best\b|worst\b|trails?\b|outperform|ahead of|"
                r"concentrat|leader|laggard|below (?:the )?(?:median|peers|average)|above (?:the )?(?:median|peers|average)|"
                r"carry \d+%|comparison|compared"),
    "correlation": ("one measure moves with another", r"correlat|higher growth earns|vs\.? growth|relationship between|scatter|"
                    r"regression|bubble"),
    "driver_sensitivity": ("which driver moves the answer most", r"tornado|sensitivit.{0,12}(?:driver|input|one-way)|"
                           r"biggest driver|swing factor|downside case|upside case"),
    "sensitivity_grid": ("a two-way grid of outcomes", r"irr.{0,25}(?:entry|exit|leverage)|sensitivity (?:table|grid|analysis)|"
                         r"heat ?map|two-way|entry (?:multiple|price).{0,30}exit"),
    "mix": ("a mix across two dimensions", r"mekko|marimekko|segment.{0,20}(?:x|by|and) region|mix by|market map"),
    "composition_change": ("how the parts of a total change over time", r"mix shift|composition|stacked|share (?:shift|gain)|"
                           r"by segment.{0,30}(?:over|20\d\d)|revenue by (?:segment|product|region)"),
    "part_whole": ("parts of one whole", r"part(?:s)? of|split|breakdown|makes? up|accounts? for \d+%|share of total|"
                   r"pie|doughnut|\bmix\b|\d+% of (?:revenue|sales|total)"),
    "risk": ("risks ranked by likelihood and impact", r"\brisks?\b|likelihood and impact|\bimpact\b.{0,12}\blikelihood"),
    "plan": ("a plan or a sequence in time", r"roadmap|timeline|phase|milestone|gantt|workplan|sequence|90-day|100-day|"
             r"next steps|rollout|launch plan|integration plan|by q[1-4]"),
    "process": ("steps that follow each other", r"process|steps?\b|workflow|how it works|approach|methodolog|journey|funnel"),
    "options": ("a choice between options on criteria", r"\boptions?\b|alternatives?|criteria|\bweigh\b|\bchoose\b|\bdecide\b|"
                r"recommend(?:ed)? (?:option|path)|harvey|2x2|matrix|prioriti"),
    "growth": ("change over time", r"grew|growth|cagr|per year|a year|p\.a\.|annual|trend|rose|increase[sd]?|"
               r"declin|fell|expand|trajectory|over time|quarter|margin (?:lift|expan)|momentum|ramp"),
    "deviation": ("a gap against a reference", r"below plan|above plan|versus (?:plan|budget|target)|vs\.? (?:plan|budget|"
                  r"target)|variance|miss(?:ed)?\b|shortfall|gap to|deviat"),
    "distribution": ("how values spread", r"distribution|cluster|spread|histogram|outlier|range of deal"),
    "from_to": ("the old way against the new, with the size of the shift", r"from.{0,25}to.{0,25}(?:cost|time|rate)|today.{0,10}"
                r"(?:vs|versus|to).{0,10}(?:target|future)|shift|before and after|old way|replace[sd]?"),
    "named_proof": ("named companies that prove a point", r"case stud|precedent deals?|named|customers? such as|references?|"
                    r"examples?: |proof points?|peers? such as|cases\b"),
    "headline_numbers": ("a few big numbers that size the case", r"big numbers?|key figures|at a glance|headline|kpis?\b|"
                         r"scorecard|by the numbers|sizes? the"),
    "structure": ("a metric or question broken into parts", r"driver tree|issue tree|break(?:s|ing)? down|decompos|"
                  r"what drives|hierarch|org(?:anisation|anization)?\b|layers?"),
    "problem_list": ("a few issues, each with its evidence", r"challenge|issue|finding|problem|pain point|barrier|"
                     r"obstacle|constraint|why now|driver"),
    "flow": ("a drop-off or a flow between stages", r"funnel|conversion|drop-?off|pipeline|sources? (?:and|&) uses|"
             r"cash (?:flow|conversion)|stage"),
    "market_size": ("a market sized from total to reachable", r"tam\b|sam\b|som\b|market siz|addressable"),
    "lookup": ("exact values the reader looks up across several columns", r"lookup|look up|exact values|scorecard table|"
               r"by (?:region|product|segment|year) table"),
    "argument": ("a point that needs words, not numbers", r"."),
}
_FIRST = ("bridge", "valuation_range", "risk", "plan", "process", "options", "multiples", "correlation", "driver_sensitivity",
          "sensitivity_grid", "mix", "composition_change", "part_whole", "from_to", "named_proof", "headline_numbers", "structure",
          "problem_list", "flow", "market_size", "ranking", "growth", "deviation", "distribution", "lookup")
INTENTS = {**{k: INTENTS[k] for k in _FIRST}, **{k: v for k, v in INTENTS.items() if k not in _FIRST}}   # first match wins
INTENT_ORDER = list(INTENTS)

# Chart kinds an intent fits (weight 0..1). Seeded from the research table; "inferred" in the graph.
FITS_KIND = {
    "growth": {"column": .95, "line": .80, "combo": .55, "area": .35, "stacked_column": .30},
    "bridge": {"waterfall": .98, "stacked_column": .25},
    "ranking": {"bar": .95, "column": .35, "stacked_bar": .2},
    "deviation": {"bar": .6, "column": .45, "tornado": .2},
    "part_whole": {"pct_stacked_bar": .75, "bar": .6, "stacked_bar": .5, "doughnut": .3, "pie": .25},
    "mix": {"marimekko": .9, "pct_stacked_column": .6},
    "composition_change": {"stacked_column": .9, "pct_stacked_column": .65, "stacked_area": .5, "pct_stacked_area": .35},
    "valuation_range": {"range": .98, "bar": .2},
    "multiples": {"bar": .75, "scatter": .5, "column": .35},
    "correlation": {"scatter": .95, "bubble": .85},
    "driver_sensitivity": {"tornado": .95, "bar": .4},
    "distribution": {"column": .5, "bar": .35},
    "flow": {"waterfall": .35, "stacked_bar": .4, "bar": .35},
    "headline_numbers": {"stats": .9, "column": .3},
    "market_size": {"bar": .4},
    "lookup": {"bar": .2, "column": .15},
}

# Annotations a kind carries (kind -> annotation -> weight), read from chartforms' grammar and widened by judgement.
PAIRS = {
    "column": {"cagr": .9, "highlight": .8, "deltas": .6, "value_line": .5, "totals": .0, "brackets": .3, "descriptors": .3},
    "bar": {"highlight": .9, "deltas": .55, "value_line": .1, "level_delta": .35, "descriptors": .45},
    "line": {"cagr": .6, "level_delta": .6, "deltas": .4, "value_line": .45, "highlight": .3},
    "combo": {"cagr": .5, "highlight": .5, "deltas": .3},
    "area": {"cagr": .4, "highlight": .3},
    "stacked_column": {"totals": .9, "cagr": .7, "brackets": .4, "highlight": .4, "deltas": .3},
    "stacked_bar": {"totals": .8, "highlight": .5, "deltas": .3},
    "pct_stacked_column": {"highlight": .5, "totals": .5},
    "pct_stacked_bar": {"highlight": .6, "totals": .5},
    "stacked_area": {"totals": .4, "highlight": .3},
    "pct_stacked_area": {"highlight": .3},
    "waterfall": {"highlight": .55, "brackets": .3},
    "pie": {"highlight": .6}, "doughnut": {"highlight": .6},
    "scatter": {"highlight": .5}, "bubble": {"highlight": .5}, "marimekko": {"highlight": .5, "totals": .5},
    "tornado": {"highlight": .4}, "range": {"marker": .9}, "stats": {},
}
# An intent asks for some annotations more than others (multiplies the pair weight)
INTENT_ANN = {
    "growth": {"cagr": 1.0, "highlight": .7, "value_line": .8, "deltas": .6},
    "ranking": {"highlight": 1.0, "deltas": .8, "value_line": .7, "descriptors": .6},
    "multiples": {"highlight": 1.0, "value_line": .9, "deltas": .6},
    "bridge": {"highlight": .9, "brackets": .6},
    "composition_change": {"totals": 1.0, "cagr": .8, "brackets": .5},
    "part_whole": {"highlight": 1.0, "totals": .6},
    "deviation": {"value_line": 1.0, "deltas": .8, "highlight": .6},
    "valuation_range": {"marker": 1.0},
}
ANN_CONFLICTS = [("cagr", "brackets"), ("cagr", "deltas"), ("brackets", "deltas"), ("level_delta", "cagr")]
ANN_KEYS = {"cagr": "cagr", "deltas": "deltas", "level_delta": "level_delta", "value_line": "value_line",
            "brackets": "brackets", "highlight": "highlight_categories", "descriptors": "descriptors", "totals": "totals",
            "marker": "marker"}
ANN_NOTE = {
    "cagr": 'the chart takes "cagr": true (the growth arrow with its per-year rate)',
    "deltas": 'the chart takes "deltas": [{"from", "to", "format": "pct"|"abs"|"multiple"}] (a difference arrow)',
    "level_delta": 'the chart takes "level_delta": {"at", "from_series", "to_series"} (the gap between two series)',
    "value_line": 'the chart takes "value_line": {"value", "label"} (only a reference the facts or the brief state)',
    "brackets": 'the chart takes "brackets": [{"from", "to"}] (the sum over a run of columns)',
    "highlight": 'the chart takes "highlight_categories": [the one or two categories the title is about]',
    "descriptors": 'the chart takes "descriptors": [one short line per category]',
    "totals": "stacked charts draw their totals above each stack",
    "marker": 'the chart takes "marker": {"label", "value"} (the current price or the offer, as a vertical line)',
}

# Forms: slide compositions. pattern = what the page looks like (variety is judged on it, not on the archetype name).
# family: chart | table | numbers | text | diagram | process | layout. dens: air | mid | dense. role: the template role
# a strict (company master) deck draws it with, or None when strict mode cannot draw it.
def _f(arch, pattern, family, dens, hero=False, kinds=None, role=None, label="", grid=None, needs=(), intents=None):
    return {"arch": arch, "pattern": pattern, "family": family, "dens": dens, "hero": hero, "kinds": kinds,
            "role": role, "label": label or pattern, "grid": grid, "needs": list(needs), "intents": intents or {}}


_CH = ("bar", "column", "line", "area", "stacked_column", "stacked_bar", "pct_stacked_column", "pct_stacked_bar",
       "stacked_area", "pct_stacked_area", "waterfall", "combo", "marimekko", "scatter", "bubble", "tornado", "pie", "doughnut")
_TIME = ("column", "line", "area", "stacked_column", "stacked_area", "pct_stacked_column", "pct_stacked_area", "combo",
         "stacked_bar", "bar", "waterfall", "pie", "doughnut", "pct_stacked_bar", "marimekko", "scatter", "bubble", "tornado")
FORMS = {
    "chart_panel": _f("<by kind>", "chart:2/3+panel", "chart", "mid", kinds=_CH, role="chart",
                      label="chart with its takeaway beside it"),
    "chart_full": _f("grid", "chart:full-width", "chart", "air", hero=True, role=None, label="one big chart across the page",
                     kinds=("column", "bar", "line", "stacked_column", "stacked_bar", "area", "waterfall", "combo",
                            "pct_stacked_column"), grid={"layout": "full", "parts": ["chart"]}),
    "chart_numbers": _f("grid", "chart+big-numbers", "chart", "mid", role=None, label="chart with 2-3 big figures",
                        kinds=("column", "bar", "line", "stacked_column", "combo", "waterfall", "area"),
                        grid={"layout": "main_side", "parts": ["chart", "stats"]}),
    "chart_stack": _f("grid", "chart+stack", "chart", "dense", role=None, label="chart with figures and a so-what card",
                      kinds=("column", "bar", "line", "stacked_column", "waterfall", "combo"),
                      grid={"layout": "main_stack", "parts": ["chart", "stats", "callout"]}),
    "chart_pair": _f("grid", "chart:two-up", "chart", "mid", role=None, label="two charts side by side", needs=("n_series>=2",),
                     kinds=("column", "bar", "line", "stacked_column", "combo"),
                     grid={"layout": "halves", "parts": ["chart", "chart"]}),
    "chart_quad": _f("grid", "chart:2x2", "chart", "dense", role=None,
                     label="four small charts in a 2x2 (a dashboard of measures that moved together)",
                     kinds=("column", "bar", "line"), grid={"layout": "quarters", "parts": ["chart", "chart", "chart", "chart"]}),
    "chart_cards": _f("exhibit_argument", "chart+cards", "chart", "mid", role=None, label="chart with an argument in cards",
                      kinds=("bar", "column", "line", "bubble", "scatter")),
    "table_panel": _f("table_focus", "table:panel", "table", "dense", role="table", label="table with one row in focus"),
    "table_heat": _f("table_focus", "table:heat-grid", "table", "dense", role="table", label="heat-map grid", needs=("grid",)),
    "benchmark": _f("benchmark", "bench:panels", "chart", "mid", role=None, label="peer bars with a median", needs=("peers",)),
    "football": _f("football_field", "range:football", "chart", "mid", role=None, kinds=("range",), label="football field",
                   needs=("range",)),
    "icon_rows": _f("challenge_matrix", "rows:icons", "text", "dense", role="text", label="rows of issues with evidence"),
    "text_points": _f("argument_only", "text:points", "text", "dense", role="text", label="argument in words"),
    "big_numbers": _f("grid", "numbers:hero", "numbers", "air", hero=True, role="kpi", label="big numbers page",
                      grid={"layout": "halves", "parts": ["stats", "text"]}),
    "process": _f("grid", "process:steps", "process", "air", role=None, label="process steps",
                  grid={"layout": "full", "parts": ["process"]}),
    "roadmap": _f("grid", "timeline:roadmap", "process", "mid", role=None, label="roadmap",
                  grid={"layout": "full", "parts": ["timeline"]}),
    "gantt": _f("gantt", "diagram:gantt", "diagram", "mid", role=None, label="gantt"),
    "matrix2x2": _f("grid", "matrix:2x2", "diagram", "mid", role=None, label="2x2 matrix with a so-what", needs=("short_items",),
                    grid={"layout": "main_side", "parts": ["matrix2x2", "callout"]}),
    "harvey": _f("grid", "grid:harvey", "diagram", "dense", role=None, label="options against criteria",
                 grid={"layout": "main_side", "parts": ["harvey", "callout"]}),
    "shift": _f("grid", "shift:from-to", "diagram", "mid", role=None, label="from-to rows with the size of the shift",
                grid={"layout": "main_side", "parts": ["shift", "callout"]}),
    "evidence": _f("grid", "evidence:named", "diagram", "mid", role=None, label="named proof points with logos",
                   grid={"layout": "main_side", "parts": ["evidence", "callout"]}),
    "risk_matrix": _f("risk_matrix", "diagram:risk", "diagram", "mid", role=None, label="risk matrix", needs=("short_items",)),
    "issue_tree": _f("issue_tree", "diagram:tree", "diagram", "mid", role=None, label="driver tree"),
    "funnel": _f("funnel", "diagram:funnel", "diagram", "air", role=None, label="funnel", needs=("stages",)),
    "market_sizing": _f("market_sizing", "diagram:tam", "diagram", "mid", role=None, label="TAM, SAM, SOM"),
    "twocol": _f("comparison", "text:two-column", "text", "mid", role="twocol", label="two columns of words"),
    # drawn only when the storyline names them (named_form): no intent leads here by itself
    "cycle": _f("cycle", "diagram:cycle", "diagram", "mid", role=None, label="cycle diagram"),
    "hub_spoke": _f("hub_spoke", "diagram:hub", "diagram", "mid", role=None, label="hub and spokes"),
    "pyramid": _f("pyramid", "diagram:pyramid", "diagram", "mid", role=None, label="pyramid"),
    "venn": _f("venn", "diagram:venn", "diagram", "mid", role=None, label="venn diagram"),
    "org_chart": _f("org_chart", "diagram:org", "diagram", "mid", role=None, label="org chart"),
}
# A picture the storyline names in "visual" is drawn as named; first match wins. Charts are not here: their kind follows
# the data (a deck planned "cycle diagram" with the intent "structure" was drawn as a driver tree, Dec 2026).
NAMED = (("cycle", r"\bcycles?\b(?!\s+(?:times?|counts?|lengths?))|\bflywheel|\bcircular (?:flow|diagram|process)|\b(?:feedback|closed) loops?\b|\bloop\b"),
         ("gantt", r"\bgantt(?: chart)?\b"), ("org_chart", r"\borg(?:ani[sz]ation(?:al)?)?[ -]chart\b"),
         ("funnel", r"\bfunnel(?: chart)?\b"), ("pyramid", r"\bpyramid(?: chart)?\b"), ("venn", r"\bvenn\b"),
         ("hub_spoke", r"\bhub[ -]and[ -]spokes?\b|\bhub[ -]spokes?\b"),
         ("issue_tree", r"\b(?:issue|driver|decision|logic) tree\b|\btree diagram\b"),
         ("risk_matrix", r"\brisk matrix\b"), ("matrix2x2", r"\b2 ?x ?2\b"),
         ("harvey", r"\bharvey\b|\boptions? (?:vs\.?|versus|against) criteria\b"),
         ("shift", r"\bfrom[ -]to\b"), ("roadmap", r"\broadmap\b|\btimeline\b"),
         ("process", r"\bprocess(?: (?:flow|steps?|diagram|chart|map))?\b|\bflow ?chart\b|\bflow diagram\b|\bchevrons?\b|"
                     r"\b(?:numbered|sequential) steps\b|\bstep[ -]by[ -]step\b"))
_A_CHART = re.compile(r"(?i)\b(?:charts?|bars?|plot|waterfall|table|doughnut|pie|scatter|histogram|heat ?map|dashboard)\b")
_NEXT_PART = re.compile(r"[,;:(]|\b(?:with|beside|and|plus|showing|of|over|above|next to)\b")
NAMED_BONUS = 5.0      # over any guess from the intent, and under the rule that neighbours never share a composition


def named_form(visual) -> str:
    """The picture a storyline's "visual" names, as a form id; "" for a chart, a table, words or nothing."""
    v = str(visual or "").lower()
    for form, rx in NAMED:
        m = re.search(rx, v)
        if m:                                       # "cycle diagram beside a bar chart" is a cycle; "process bar chart" is a chart
            return "" if _A_CHART.search(v[:m.start()] + " " + _NEXT_PART.split(v[m.end():], 1)[0]) else form
    return ""


# Built-in layout categories offered as forms (layout ids are instances; the id is chosen at assignment).
LAYOUT_FORMS = {
    "kpi_metrics": ("numbers", "air", True, {"headline_numbers": .8}),
    "process_flow": ("process", "mid", False, {"process": .7, "plan": .5}),
    "matrix_framework": ("diagram", "mid", False, {"options": .6, "structure": .5, "problem_list": .4}),
    "comparison": ("diagram", "mid", False, {"options": .6, "from_to": .4}),
    "timeline_roadmap": ("process", "mid", False, {"plan": .8}),
    "quote_callout": ("text", "air", True, {"named_proof": .3, "argument": .3}),
    "cycle": ("diagram", "mid", False, {"process": .4, "structure": .3}),
    "hub_spoke": ("diagram", "mid", False, {"structure": .5}),
}
for _c, (_fam, _d, _h, _it) in LAYOUT_FORMS.items():
    FORMS[f"layout:{_c}"] = _f("layout", f"layout:{_c}", "layout", _d, hero=_h, role=None, label=f"built-in layout ({_c.replace('_', ' ')})",
                               intents=_it)

# intent -> form weights for forms that carry no chart kind (a chart intent reaches chart forms through its kinds).
FITS_FORM = {
    "multiples": {"benchmark": .85, "table_panel": .45},
    "ranking": {"table_panel": .35, "benchmark": .3},
    "sensitivity_grid": {"table_heat": .95, "table_panel": .4},
    "valuation_range": {"football": .95},
    "plan": {"roadmap": .9, "gantt": .75, "process": .5},
    "process": {"process": .9, "roadmap": .35},
    "options": {"harvey": .85, "matrix2x2": .8, "table_panel": .35},
    "from_to": {"shift": .9, "table_panel": .3},
    "named_proof": {"evidence": .85, "icon_rows": .3},
    "headline_numbers": {"big_numbers": .9, "chart_numbers": .6},
    "risk": {"risk_matrix": .9, "table_panel": .3, "icon_rows": .3},
    "structure": {"issue_tree": .8, "matrix2x2": .3, "icon_rows": .4},
    "problem_list": {"icon_rows": .85, "table_panel": .35, "twocol": .35, "text_points": .3},
    "flow": {"funnel": .6},
    "market_size": {"market_sizing": .9},
    "lookup": {"table_panel": .95, "table_heat": .3},
    "argument": {"text_points": .7, "twocol": .5, "icon_rows": .45, "big_numbers": .35},
    "distribution": {"table_panel": .3},
    "deviation": {"table_panel": .35},
    "composition_change": {"table_panel": .2},
    "part_whole": {"table_panel": .25, "big_numbers": .3},
    "growth": {"big_numbers": .25, "table_panel": .2},
}
# kind -> form (realised_by) weight: how well a chart form carries a kind
KIND_FORM = {"chart_panel": 1.0, "chart_full": .75, "chart_numbers": .7, "chart_stack": .6, "chart_pair": .45,
             "chart_cards": .6}
# an archetype the model plans that the selector keeps as it is (its data shape is specific)
PROTECTED = {"cover", "section_divider", "appendix_divider", "agenda", "end", "closing", "next_steps", "executive_summary",
             "layout", "library", "cases", "football_field", "benchmark", "risk_matrix", "matrix_3x3", "gantt", "issue_tree",
             "org_chart", "cycle", "hub_spoke", "pyramid", "funnel", "market_sizing", "tam_sam_som", "venn", "disclaimer"}
FIXED_PATTERN = {"cover": ("cover", "air", True), "section_divider": ("cover", "air", True), "executive_summary": ("summary", "mid", False),
                 "closing": ("closing", "mid", False), "next_steps": ("closing", "mid", False), "agenda": ("agenda", "air", False),
                 "end": ("cover", "air", True), "appendix_divider": ("cover", "air", True)}
KEEP_WITHOUT_EVIDENCE = {"bar_takeaway", "column_trend", "line_trend", "stacked_composition", "waterfall_bridge", "table_focus",
                         "table_highlight", "exhibit_argument"}   # a chart page with no facts to plan against stays as planned
# What has rendered clean (no renderer-scope failure, looked at by eye) on the frozen fixture decks and the live decks built
# with this engine. Everything else is a newer composition or kind: it may be chosen, but the prior trusts it less until
# the user's own decks (record()) show it passes.
PROVEN_FORMS = {"chart_panel", "chart_numbers", "table_panel", "benchmark", "football", "icon_rows", "text_points", "big_numbers",
                "process", "roadmap", "harvey", "shift", "evidence", "gantt", "funnel", "market_sizing", "issue_tree", "twocol",
                "cycle", "hub_spoke", "pyramid", "venn", "org_chart"}
PROVEN_KINDS = {"bar", "column", "line", "waterfall", "range", "stats", "stacked_column", "stacked_bar", "combo"}
UNPROVEN_FACTOR = 0.55
UNPROVEN_CONF = 0.4
ARCH_OF_KIND = {"bar": "bar_takeaway", "column": "column_trend", "line": "line_trend", "area": "line_trend",
                "waterfall": "waterfall_bridge"}
# what strict.py can draw: its chart kinds, no annotations, and the roles a company master has
STRICT_KINDS = ("bar", "column", "stacked_column", "stacked_bar", "line", "area", "pie", "doughnut", "stacked_area")
EXCLUDE_WORDS = {  # "no football field", "without pie charts"... brief or house rules -> a kind or a form to leave out
    "pie": ("kind", ("pie", "doughnut")), "doughnut": ("kind", ("doughnut",)), "waterfall": ("kind", ("waterfall",)),
    "football field": ("form", ("football",)), "football": ("form", ("football",)), "scatter": ("kind", ("scatter", "bubble")),
    "bubble": ("kind", ("bubble",)), "mekko": ("kind", ("marimekko",)), "gantt": ("form", ("gantt",)),
    "2x2": ("form", ("matrix2x2",)), "tornado": ("kind", ("tornado",)), "line chart": ("kind", ("line", "area")),
    "table": ("form", ("table_panel", "table_heat")), "stacked": ("kind", ("stacked_column", "stacked_bar", "stacked_area")),
    "icon": ("form", ("icon_rows",)), "big number": ("form", ("big_numbers",)), "funnel": ("form", ("funnel",)),
    "cycle diagram": ("form", ("cycle", "layout:cycle")),
}


# ------------------------------------------------------------------------------------------------ data-shape gate
def _probe_chart(kind: str, ncat: int = 4, nser: int = 1, signed: bool = False, points: int = 0, x: bool = False) -> dict:
    vals = [(-1 if signed and i % 2 else 1) * (10 + i) for i in range(ncat)]
    c = {"kind": kind, "categories": [f"C{i}" for i in range(ncat)],
         "series": [{"name": f"S{j}", "values": list(vals), **({"kind": "line"} if kind == "combo" and j == nser - 1 else {})}
                    for j in range(nser)]}
    if points:
        c["points"] = [{"x": i, "y": i * 2, "label": f"P{i}"} for i in range(points)]
    if x:
        c["x"] = [10 + i for i in range(ncat)]
    return c


def gate_problems(kind: str, shape: dict) -> list[str]:
    """Why a chart kind cannot draw this data shape (empty list: it can). Runs chartforms.kind_problems on a probe chart
    built from the shape, so the gate can never disagree with the code that draws or rejects the chart. A shape feature
    that is unknown (None) blocks nothing."""
    if kind in ("range", "stats"):
        return [] if kind == "stats" or shape.get("range") is not False else ["a football field needs low-high pairs"]
    from engines.forge import chartforms as CF
    n = shape.get("n_cat") or 4
    s = shape.get("n_series") or 1
    xy = bool(shape.get("xy"))
    c = _probe_chart(kind, ncat=max(2, min(n, 12)), nser=max(1, min(s, 4)), signed=bool(shape.get("signed")),
                     points=4 if xy and kind in ("scatter", "bubble") else 0)
    if kind == "tornado":
        c = _probe_chart(kind, ncat=max(2, min(n, 12)), nser=2)
        if shape.get("n_series") and shape["n_series"] != 2:
            return ["a tornado mirrors exactly two series"]
    if kind in ("marimekko", "pct_stacked_column", "pct_stacked_bar", "pct_stacked_area") and not (shape.get("n_series") or 0) >= 2:
        return [f"a {kind.replace('_', ' ')} needs two or more series (the parts of each whole); the facts show one measure"]
    if kind in ("pie", "doughnut"):
        parts = shape.get("n_parts")
        if parts is None or not 2 <= parts <= 4:
            return [f"a {kind} is drawn only for 2 to 4 shares of one whole (the facts show {parts if parts is not None else 'no clear'} "
                    "shares); a bar or 100% bar reads better"]
    if kind == "marimekko":
        c = _probe_chart(kind, ncat=max(2, min(n, 12)), nser=max(2, s))
    out = list(CF.kind_problems(c))
    if kind in ("scatter", "bubble") and not xy:
        out.append("a scatter needs x-y pairs; the facts give a list of one measure")
    if kind == "line" and (shape.get("periods") or 4) < 4 and shape.get("periods"):
        out.append("a line needs four or more periods; use columns for fewer")
    if kind == "waterfall" and shape.get("signed") is False and shape.get("bridge") is False:
        out.append("a waterfall needs a start, steps that add or take away, and an end")
    return out


_YEAR = re.compile(r"\b(?:19|20)\d\d\b|\bFY ?\d\d\b|\bQ[1-4][ '-]?(?:\d\d)?\b|\bH[12] ?\d\d\b")
_NUM = re.compile(r"(?<![\w.])[-+(]?\$?\d[\d,]*\.?\d*\s?(?:%|x|pp|bn|m|mm|k)?\)?", re.I)


def shape_of(text: str, facts: list | None = None) -> dict:
    """What the data looks like, read from the slide's own evidence facts (plus its title and needs line). Every key is
    None when it cannot be known, so a gate blocks only on evidence."""
    t = text or ""
    ft = " ".join(f.get("text", "") for f in facts or [] if isinstance(f, dict))
    allt = f"{t} {ft}"
    years = sorted(set(m.group(0) for m in _YEAR.finditer(ft)))
    nums = [m.group(0) for m in _NUM.finditer(ft) if not _YEAR.fullmatch(m.group(0).strip())]
    pcts = [n for n in nums if "%" in n]
    sh = {"n_facts": len(facts or []), "n_numbers": len(nums), "periods": len(years) or None,
          "n_cat": len(years) if len(years) >= 3 else (len(facts or []) or None), "n_series": None, "signed": None,
          "xy": None, "range": None, "peers": None, "grid": None, "stages": None, "bridge": None}
    if re.search(r"(?i)(?<![\w])-\$?\d|\(\$?\d[\d.,]*\)|\bloss(?:es)?\b|\bnegative\b", ft):
        sh["signed"] = True
    if len(pcts) >= 3 and re.search(r"(?i)share|mix|split|%\s*of|breakdown", allt):
        sh["parts"] = True
        sh["n_parts"] = len(pcts)
    words = [len(f.get("text", "").split()) for f in facts or [] if isinstance(f, dict)]
    sh["short_items"] = (max(words) <= 22) if words else None       # a 2x2 or risk matrix sets each item in a small box
    if re.search(r"(?i)\d[\d.,]*\s?[a-z$%]{0,3}\s?(?:to|-|–|and)\s?\$?\d|low\b.{0,25}\bhigh|range|between", ft):
        sh["range"] = True
    if re.search(r"(?i)peer|compar|vs\.?\b|versus|competitor", allt) and len(nums) >= 3:
        sh["peers"] = True
    if re.search(r"(?i)growth.{0,40}multiple|multiple.{0,40}growth|\bvs\.? (?:growth|margin)|against (?:growth|margin)", allt):
        sh["xy"] = True
    if re.search(r"(?i)sensitiv|entry.{0,20}exit|irr", allt):
        sh["grid"] = True
    if re.search(r"(?i)funnel|stage|conversion|drop-?off", allt):
        sh["stages"] = True
    if re.search(r"(?i)margin|ebitda|\bgross\b", ft) and re.search(r"(?i)revenue|sales", ft) and years:
        sh["n_series"] = 2
    if sh["bridge"] is None and re.search(r"(?i)bridge|walk|from .{1,30} to .{1,30}|adjust", allt):
        sh["bridge"] = True
    return sh


# ------------------------------------------------------------------------------------------------ building the graph
def _node(g, nid, typ, label="", **attrs):
    g["nodes"][nid] = {"id": nid, "type": typ, "label": label or nid, **attrs}


def _edge(g, s, t, typ, w=1.0, tag="inferred", conf=0.6, **attrs):
    if typ in ("fits", "realised_by", "pairs_with") and tag == "inferred":
        for end in (s, t):
            kind, _, name = end.partition(":")
            if (kind == "form" and name not in PROVEN_FORMS) or (kind == "kind" and name not in PROVEN_KINDS):
                conf = min(conf, UNPROVEN_CONF)         # a form or kind that has not rendered clean yet is trusted less
    g["edges"].append({"s": s, "t": t, "type": typ, "w": round(w, 3), "tag": tag, "conf": round(conf, 2), **attrs})


def _layout_data() -> tuple[list, set]:
    try:
        from engines.forge import layouts as LY
        return list(LY.load()), set(LY.offered_ids())
    except Exception:                                    # noqa: BLE001 - no layouts, no layout nodes
        return [], set()


def build_graph() -> dict:
    """The prior graph, from this repo's code and data. Deterministic: the same repo gives the same JSON."""
    from engines.forge import chartforms as CF
    g: dict = {"version": 1, "nodes": {}, "edges": []}
    for k, (desc, rx) in INTENTS.items():
        _node(g, f"intent:{k}", "intent", desc, rx=rx)
    kinds = list(CF.CHART_KINDS) + list(CF.INTERNAL_KINDS)
    for k in kinds:
        _node(g, f"kind:{k}", "kind", k, native=k in CF.CHART_KINDS, proven=k in PROVEN_KINDS)
    for a in ANN_KEYS:
        _node(g, f"annotation:{a}", "annotation", a, key=ANN_KEYS[a])
    for fid, f in FORMS.items():
        _node(g, f"form:{fid}", "form", f["label"], proven=fid in PROVEN_FORMS,
              **{k: f[k] for k in ("arch", "pattern", "family", "dens", "hero", "kinds", "role", "grid", "needs")})
    lays, offered = _layout_data()
    for lay in lays:
        if lay.get("c") in LAYOUT_FORMS and lay["id"] in offered:
            _node(g, f"layout:{lay['id']}", "layout", lay.get("n", lay["id"]), category=lay["c"], dens=lay.get("dn", "medium"))
            _edge(g, f"layout:{lay['id']}", f"form:layout:{lay['c']}", "instance_of", 1.0, "read", 1.0)
    for shape_tag in ("n_series>=2", "signed", "cats>=7", "cats<=2", "xy", "range", "peers", "grid", "stages", "parts", "periods>=4"):
        _node(g, f"shape:{shape_tag}", "shape", shape_tag)
    _node(g, "constraint:strict_template", "constraint", "company master: only roles it has, only what strict.py draws")
    _node(g, "constraint:brief_exclusion", "constraint", "a brief or house rule that leaves a form out")
    # fits: intent -> kind and intent -> form (inferred from the banking chart-choice table in the research)
    for it, ks in FITS_KIND.items():
        for k, w in ks.items():
            if f"kind:{k}" in g["nodes"]:
                _edge(g, f"intent:{it}", f"kind:{k}", "fits", w, "inferred", 0.7)
    for it, fs in FITS_FORM.items():
        for f, w in fs.items():
            _edge(g, f"intent:{it}", f"form:{f}", "fits", w, "inferred", 0.7)
    for f, d in FORMS.items():
        for it, w in d["intents"].items():
            _edge(g, f"intent:{it}", f"form:{f}", "fits", w, "inferred", 0.6)
    # realised_by: which chart forms carry which kinds (read from the archetype code)
    for f, d in FORMS.items():
        for k in d["kinds"] or ():
            _edge(g, f"kind:{k}", f"form:{f}", "realised_by", KIND_FORM.get(f, .8), "read", 0.95)
    # needs: the hard gate, probed from chartforms.kind_problems (read: code decides, not a judgement)
    base = dict(ncat=4, nser=1)
    probes = {"n_series>=2": dict(ncat=4, nser=2), "signed": dict(ncat=4, nser=1, signed=True), "cats>=7": dict(ncat=8, nser=1),
              "cats<=2": dict(ncat=2, nser=1), "xy": dict(ncat=4, nser=1, points=4)}
    for k in CF.CHART_KINDS:
        b_ok = not CF.kind_problems(_probe_chart(k, **base))
        for tag, kw in probes.items():
            ok = not CF.kind_problems(_probe_chart(k, **kw))
            if b_ok and not ok:
                _edge(g, f"kind:{k}", f"shape:{tag}", "conflicts", 1.0, "read", 1.0, why="chartforms.kind_problems rejects it")
            elif not b_ok and ok:
                _edge(g, f"kind:{k}", f"shape:{tag}", "needs", 1.0, "read", 1.0, why="chartforms.kind_problems needs it")
    _edge(g, "kind:range", "shape:range", "needs", 1.0, "read", 1.0, why="a football field plots low-high pairs")
    _edge(g, "kind:scatter", "shape:xy", "needs", 1.0, "read", 1.0, why="a scatter plots x-y pairs")
    _edge(g, "kind:line", "shape:periods>=4", "needs", 0.8, "inferred", 0.6, why="a line reads with four or more periods")
    for f, d in FORMS.items():
        for tag in d["needs"]:
            if f"shape:{tag}" in g["nodes"]:
                _edge(g, f"form:{f}", f"shape:{tag}", "needs", 1.0, "inferred", 0.7)
    # pairs_with: kind -> annotation (read: the grammar chartforms draws; the weights are judgement)
    for k, anns in PAIRS.items():
        for a, w in anns.items():
            if w > 0:
                _edge(g, f"kind:{k}", f"annotation:{a}", "pairs_with", w, "inferred", 0.65)
    for a, b in ANN_CONFLICTS:
        _edge(g, f"annotation:{a}", f"annotation:{b}", "conflicts", 1.0, "read", 0.9, why="think-cell style: one explanation per chart")
    for f in FORMS:
        _edge(g, f"form:{f}", f"form:{f}", "conflicts", 1.0, "read", 1.0, why="the same composition on neighbouring slides")
    # allowed_by: what a strict template deck can draw (read from strict.py's chart kinds and master_catalog roles)
    for f, d in FORMS.items():
        if d["role"]:
            _edge(g, f"form:{f}", "constraint:strict_template", "allowed_by", 1.0, "read", 0.95, role=d["role"])
    for k in STRICT_KINDS:
        _edge(g, f"kind:{k}", "constraint:strict_template", "allowed_by", 1.0, "read", 0.95)
    g["edges"].sort(key=lambda e: (e["type"], e["s"], e["t"]))
    return g


@lru_cache(maxsize=1)
def graph() -> dict:
    """The shipped prior (data/vizgraph.json); built on the fly when the file is not there."""
    try:
        return json.loads(DATA.read_text())
    except (OSError, ValueError):
        return build_graph()


def write_prior(path: Path | None = None) -> Path:
    p = Path(path or DATA)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(build_graph(), indent=1, sort_keys=True) + "\n")
    graph.cache_clear()
    return p


# ------------------------------------------------------------------------------------------------ per-user evidence
def enabled() -> bool:
    """FORGE_VIZGRAPH=0 builds a deck the way it was built before the graph (to measure what the graph changes)."""
    return os.environ.get("FORGE_VIZGRAPH", "1").strip().lower() not in ("0", "off", "false", "no")


def db_path() -> Path:
    p = os.environ.get("FORGE_VIZGRAPH_DB")
    if p:
        return Path(p)
    try:
        from meshpool_harness import config as C
        return C.home() / "vizgraph.sqlite"
    except Exception:                                    # noqa: BLE001 - the engine runs without the app
        return Path.home() / ".meshpool" / "vizgraph.sqlite"


def _db() -> sqlite3.Connection:
    p = db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(p, timeout=20)
    con.execute("CREATE TABLE IF NOT EXISTS edge_stats(edge TEXT PRIMARY KEY, good REAL NOT NULL DEFAULT 0, bad REAL NOT NULL DEFAULT 0)")
    con.execute("CREATE TABLE IF NOT EXISTS slide_use(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, deck TEXT, slide TEXT, "
                "intent TEXT, form TEXT, kind TEXT, drawn_kind TEXT, annotations TEXT, layout TEXT, good REAL, bad REAL, outcome TEXT)")
    return con


def edge_keys(intent, form, kind, anns) -> list[str]:
    """The edges a slide's choice stands on: the learning is charged to the choice, not to the intent."""
    ks = []
    if intent and kind:
        ks.append(f"fits|{intent}|kind:{kind}")
    if intent and form:
        ks.append(f"fits|{intent}|form:{form}")
    if kind and form:
        ks.append(f"realised_by|kind:{kind}|form:{form}")
    for a in anns or ():
        if kind:
            ks.append(f"pairs_with|kind:{kind}|annotation:{a}")
    return ks


def _load_stats() -> dict:
    try:
        con = _db()
        rows = con.execute("SELECT edge, good, bad FROM edge_stats").fetchall()
        con.close()
        return {r[0]: (r[1], r[2]) for r in rows}
    except sqlite3.Error:
        return {}


def multiplier(key: str, stats: dict | None = None) -> float:
    """Learned factor on an edge's prior weight: 1.0 with no evidence, E[Beta(2+good, 2+bad)] over its prior mean."""
    g, b = (stats if stats is not None else _load_stats()).get(key, (0.0, 0.0))
    if not g and not b:
        return 1.0
    return max(MULT_MIN, min(MULT_MAX, ((PRIOR + g) / (2 * PRIOR + g + b)) / 0.5))


def outcome_weights(o: dict) -> tuple[float, float]:
    """(good, bad) from what happened to one slide after it was drawn and reviewed."""
    good, bad = 1.0, 0.0
    o = o or {}
    if o.get("renderer_failures"):              # overlap, dead space, off the page: the composition's fault
        bad += min(2.0, 0.7 * len(o["renderer_failures"]))
    if o.get("content_failures"):
        bad += min(1.0, 0.25 * len(o["content_failures"]))
    bad += min(1.0, 0.4 * float(o.get("repair_rounds") or 0))
    sev = o.get("review_severity")
    bad += {"high": 1.0, "medium": 0.5, "low": 0.1}.get(sev, 0.0)
    if o.get("libcheck") == "fail":
        bad += 1.0
    if o.get("drawn_kind") and o.get("kind") and o["drawn_kind"] != o["kind"]:
        bad += 0.5                              # the renderer changed the kind: the plan did not fit the data
    u = o.get("user")
    if u == "keep":
        good += 2.0
    elif u in ("undo", "swap"):
        bad += 2.0
    if bad > 0:
        good = max(0.0, good - min(1.0, bad))
    return good, bad


def record(deck: str, items: list[dict]) -> int:
    """Teach the graph what happened to a deck's slides. Each item: {"slide", "intent", "form", "kind", "drawn_kind",
    "annotations", "layout", "outcome": {renderer_failures, content_failures, repair_rounds, review_severity, libcheck,
    user}}. Never raises: learning is a side effect of building."""
    n = 0
    try:
        con = _db()
        for it in items or []:
            o = dict(it.get("outcome") or {}, kind=it.get("kind"), drawn_kind=it.get("drawn_kind"))
            if not it.get("form") and not it.get("kind"):
                continue
            good, bad = outcome_weights(o)
            for key in edge_keys(it.get("intent"), it.get("form"), it.get("drawn_kind") or it.get("kind"), it.get("annotations")):
                con.execute("INSERT INTO edge_stats(edge, good, bad) VALUES(?,?,?) ON CONFLICT(edge) DO UPDATE SET "
                            "good=good+excluded.good, bad=bad+excluded.bad", (key, good, bad))
            con.execute("INSERT INTO slide_use(ts, deck, slide, intent, form, kind, drawn_kind, annotations, layout, good, bad, "
                        "outcome) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                        (time.time(), deck, str(it.get("slide")), it.get("intent"), it.get("form"), it.get("kind"),
                         it.get("drawn_kind"), json.dumps(it.get("annotations") or []), it.get("layout"), good, bad,
                         json.dumps(o, default=str)))
            n += 1
        con.commit()
        con.close()
    except Exception:                                    # noqa: BLE001 - evidence is best effort
        return n
    return n


# ------------------------------------------------------------------------------------------------ reading a slide
def intent_of(s: dict, brief: str = "") -> tuple[str, str]:
    """(intent, where it came from): the storyline's own "intent" when valid, else read from its title, visual and needs."""
    v = str(s.get("intent") or "").strip().lower().replace(" ", "_").replace("-", "_")
    if v in INTENTS:
        return v, "storyline"
    arch = s.get("archetype") or ""
    arch_intent = {"exhibit_argument": "ranking", "table_focus": "lookup", "table_highlight": "lookup", "argument_only": "argument",
                   "text_matrix": "problem_list","waterfall_bridge": "bridge", "football_field": "valuation_range", "benchmark": "multiples",
                   "challenge_matrix": "problem_list", "text_matrix": "problem_list", "risk_matrix": "risk", "gantt": "plan",
                   "issue_tree": "structure", "funnel": "flow", "market_sizing": "market_size", "line_trend": "growth",
                   "column_trend": "growth", "bar_takeaway": "ranking", "stacked_composition": "composition_change",
                   "cases": "named_proof"}
    vis = f"{s.get('visual') or ''} {s.get('title') or ''} {s.get('needs') or ''}".lower()
    strong = {"waterfall_bridge", "football_field", "benchmark", "challenge_matrix", "risk_matrix", "gantt", "issue_tree", "funnel",
              "market_sizing", "stacked_composition", "cases", "line_trend", "column_trend", "table_focus", "table_highlight"}
    if arch in strong:                                     # the planner's own exhibit says what the slide proves
        return arch_intent[arch], "archetype"
    for it in INTENT_ORDER[:-1]:
        if re.search(INTENTS[it][1], vis):
            return it, "title"
    if arch in arch_intent:
        return arch_intent[arch], "archetype"
    return "argument", "default"


class _Idx:
    """The shipped graph as lookups: what the selector reads (the weights come from the data file, not from this module)."""

    def __init__(self, g: dict):
        self.fk: dict = defaultdict(dict)      # intent -> kind -> weight
        self.ff: dict = defaultdict(dict)      # intent -> form -> weight
        self.pairs: dict = defaultdict(dict)   # kind -> annotation -> weight
        self.forms: dict = {}
        self.kind_form: dict = defaultdict(dict)
        for nid, n in g["nodes"].items():
            if n["type"] == "form":
                self.forms[nid[5:]] = n
        for e in g["edges"]:
            t, a, b = e["type"], e["s"], e["t"]
            if t == "fits" and a.startswith("intent:"):
                (self.fk if b.startswith("kind:") else self.ff)[a[7:]][b.split(":", 1)[1]] = e["w"]
            elif t == "pairs_with":
                self.pairs[a[5:]][b[11:]] = e["w"]
            elif t == "realised_by":
                self.kind_form[a[5:]][b[5:]] = e["w"]


@lru_cache(maxsize=2)
def _idx_for(key: int) -> _Idx:
    return _Idx(graph())


def idx() -> _Idx:
    return _idx_for(id(graph()))


def constraints_for(template: str | None = None, strict: bool = False, brief: str = "", house_rules: str | None = None) -> dict:
    """What this deck may not use: for a strict template deck, the forms its master has a role for and the kinds strict.py
    draws; for any deck, the forms and kinds a brief or the house rules rule out ("no football field")."""
    c: dict = {"strict": bool(strict), "roles": None, "forms": None, "kinds": None, "no_forms": set(), "no_kinds": set(),
               "annotations": True}
    text = f"{brief or ''}\n{house_rules or ''}".lower()
    for m in re.finditer(r"(?:\bno\b|\bwithout\b|\bnever\b|\bavoid\b|\bdo not use\b|\bdon't use\b|\bskip\b)(?: any| the| a)? "
                         r"(?:[\w-]+ ){0,2}?(" + "|".join(re.escape(w) for w in sorted(EXCLUDE_WORDS, key=len, reverse=True)) + ")",
                         text):
        typ, vals = EXCLUDE_WORDS[m.group(1)]
        (c["no_kinds"] if typ == "kind" else c["no_forms"]).update(vals)
    if strict:
        c["annotations"] = False
        c["kinds"] = {k for k in STRICT_KINDS if k != "waterfall"}
        roles = {"text"}
        if template:
            try:
                from pptx import Presentation
                from engines.forge import master_catalog as MC
                cat = MC.catalogue(Presentation(template))
                roles = {r for r in MC.ROLES if cat.of_role(r)} | {"text"}
            except Exception:                              # noqa: BLE001 - an unreadable master: words only plus a chart
                roles = {"text", "chart", "table"}
        c["roles"] = roles
        c["forms"] = {f for f, d in FORMS.items() if d["role"] and d["role"] in roles}
    return c


def _allowed(form: str, kind: str | None, cons: dict) -> bool:
    if form in cons.get("no_forms", ()):
        return False
    if cons.get("forms") is not None and form not in cons["forms"]:
        return False
    if kind and kind in cons.get("no_kinds", ()):
        return False
    if kind and cons.get("kinds") is not None and kind not in cons["kinds"]:
        return False
    return True


def _arch_for(form: str, kind: str | None) -> str:
    a = idx().forms[form]["arch"]
    if a != "<by kind>":
        return a
    if kind in ARCH_OF_KIND:
        return ARCH_OF_KIND[kind]
    return "stacked_composition" if kind and ("stack" in kind or kind in ("pie", "doughnut", "marimekko")) else "column_trend"


def _pick_annotations(kind: str, intent: str, shape: dict, cons: dict, facts_text: str, k: int = 2) -> list[tuple[str, float]]:
    if not cons.get("annotations", True) or not kind:
        return []
    pairs = idx().pairs.get(kind, {})
    scored = []
    for a, w in pairs.items():
        if w <= 0:
            continue
        iw = INTENT_ANN.get(intent, {}).get(a, 0.35)
        if a == "cagr" and shape.get("periods") is not None and shape["periods"] < 3:
            continue
        if a == "level_delta" and (shape.get("n_series") or 1) < 2:
            continue
        if a == "value_line" and not re.search(r"(?i)target|plan|budget|guidance|average|median|benchmark|hurdle|goal", facts_text):
            continue
        if a == "brackets" and (shape.get("n_cat") or 0) < 4:
            continue
        scored.append((a, w * iw))
    scored.sort(key=lambda x: -x[1])
    out: list[tuple[str, float]] = []
    for a, sc in scored:
        if sc < 0.25 or any((a, b) in ANN_CONFLICTS or (b, a) in ANN_CONFLICTS for b, _ in out):
            continue
        out.append((a, sc))
        if len(out) >= k:
            break
    return out


# ------------------------------------------------------------------------------------------------ candidates
def candidates(intent: str, shape: dict, cons: dict, facts_text: str = "", stats: dict | None = None,
               model_arch: str = "", layout_pool: list | None = None, named: str = "") -> list[dict]:
    """Every (form, kind, annotations) that can prove this intent on this data, best first, each with its path. named: the
    picture the storyline asked for by name, first when this deck can draw it."""
    G, I = graph(), idx()
    FORMS_ = I.forms
    stats = stats if stats is not None else _load_stats()
    out = []

    def add(form, kind, base, hops, why):
        if not _allowed(form, kind, cons):
            return
        if kind:
            probs = gate_problems(kind, shape)
            if probs:
                return
        for tag in FORMS_[form]["needs"]:
            if shape.get(tag.split(">=")[0]) is False or (tag == "short_items" and shape.get("short_items") is None and shape.get("n_facts")):
                return
        ann = _pick_annotations(kind, intent, shape, cons, facts_text) if kind else []
        ann_names = [a for a, _ in ann]
        score = math.log(max(base, 1e-3))
        for key in edge_keys(intent, form, kind, ann_names):
            score += 0.5 * math.log(multiplier(key, stats))
        score += 0.25 * sum(w for _, w in ann)
        unproven = (not FORMS_[form].get("proven", True)) or (kind is not None and not G["nodes"].get(f"kind:{kind}", {}).get("proven", True))
        if unproven:
            score += math.log(UNPROVEN_FACTOR)
            hops = tuple(hops) + (UNPROVEN_CONF,)
        f = FORMS_[form]
        arch = _arch_for(form, kind)
        if model_arch and arch == model_arch:
            score += 0.2                                     # the storyline's own pick, kept when it fits
            why = why + " (the storyline's own choice)"
        out.append({"form": form, "kind": kind, "annotations": ann_names, "score": round(score, 4), "conf": round(min(hops), 2),
                    "arch": arch, "pattern": f["pattern"], "family": f["family"], "dens": f["dens"], "hero": f["hero"],
                    "label": f["label"], "why": why, "layout": None})

    for k, w in I.fk.get(intent, {}).items():
        for form, kw in I.kind_form.get(k, {}).items():
            d = FORMS_[form]
            hops = (0.7, 0.95)
            add(form, k, w * kw, hops, f"{intent} fits a {k.replace('_', ' ')} ({w:.2f}), shown as {d['label']}")
    for form, w in I.ff.get(intent, {}).items():
        add(form, None, w, (0.7,), f"{intent} fits {FORMS_[form]['label']} ({w:.2f})")
    if named in FORMS_:
        add(named, None, 1.0, (0.9,), f"the storyline names it: {FORMS_[named]['label']}")
        for c in out[-1:]:
            if c["form"] == named and c["kind"] is None:
                c["score"] = round(c["score"] + NAMED_BONUS, 4)
    best = {}
    for c in out:
        key = (c["form"], c["kind"])
        if key not in best or c["score"] > best[key]["score"]:
            best[key] = c
    res = sorted(best.values(), key=lambda c: -c["score"])
    if not res and cons.get("forms") is None:                # nothing fits: words, which every deck can draw
        add("text_points", None, 0.4, (0.3,), "no picture fits this point; it is argued in words")
        res = out[:]
    return res[:TOP * 2]


# ------------------------------------------------------------------------------------------------ the deck beam search
def _rhythm(prev: list[dict], c: dict, n_slides: int, counts: Counter, kinds: Counter, section_start: bool) -> tuple[float, list[str]]:
    pen, notes = 0.0, []
    if prev and prev[-1]["pattern"] == c["pattern"]:
        pen -= 6.0
        notes.append("same composition as the slide before")
    elif len(prev) >= 2 and prev[-2]["pattern"] == c["pattern"]:
        pen -= 0.8
    if len(prev) >= 2 and prev[-1]["family"] == c["family"] == prev[-2]["family"] and c["family"] in ("chart", "text", "table"):
        pen -= 1.1
        notes.append(f"third {c['family']} page in a row")
    elif prev and prev[-1]["family"] == c["family"] and c["family"] in ("text", "table"):
        pen -= 0.4
    if c["dens"] == "dense" and len(prev) >= 2 and prev[-1]["dens"] == "dense" and prev[-2]["dens"] == "dense":
        pen -= 4.0
        notes.append("third dense page in a row")
    elif c["dens"] == "dense" and prev and prev[-1]["dens"] == "dense":
        pen -= 0.35
    if c["family"] == "diagram" and counts[c["pattern"]] >= 1:
        pen -= 2.5                                           # a risk matrix or a 2x2 once, not on every other page
    cap = max(2, int(SHARE_CAP * n_slides + 0.5))
    if counts[c["pattern"]] >= cap:
        pen -= 3.0 * (counts[c["pattern"]] - cap + 1)
        notes.append(f"over {int(SHARE_CAP * 100)}% of the deck")
    elif counts[c["pattern"]] >= 1:
        pen -= 0.25 * counts[c["pattern"]]
    if c["kind"]:
        if prev and prev[-1].get("kind") == c["kind"]:
            pen -= 0.7
        if kinds[c["kind"]] >= 2:
            pen -= 0.55 * (kinds[c["kind"]] - 1)
        elif kinds[c["kind"]] == 0:
            pen += 0.15                                      # a kind the deck has not used yet
    if section_start:
        pen += 0.9 if c["hero"] else -0.1
        if c["hero"]:
            notes.append("hero page opens the section")
    elif c["hero"]:
        pen -= 0.25
    return pen, notes


def assign(plan: list[dict], facts: list[dict], constraints: dict | None = None, brief: str = "", stats: dict | None = None,
           beam: int = BEAM) -> list[dict]:
    """Give every selectable slide in the storyline plan a form, a chart kind, annotations and two alternatives. Mutates
    and returns the plan (each entry gets "_viz", and "archetype", "visual", "grid" and "chart_kind" set to the choice).
    Slides the model planned with a specific data shape (diagrams, benchmark, football field, layouts) keep their form but
    still take part in the rhythm."""
    cons = constraints or constraints_for(None, False, brief)
    stats = stats if stats is not None else _load_stats()
    fmap = {f.get("id"): f for f in facts or [] if isinstance(f, dict)}
    n = len(plan)
    slots = []                                   # per slide: list of candidates (a fixed slide has one)
    meta = []
    prev_sec = None
    layout_used: set = set()
    for i, s in enumerate(plan):
        arch = s.get("archetype") or ""
        sec = s.get("section_no") or s.get("section")
        start = bool(sec) and sec != prev_sec and i > 1
        prev_sec = sec or prev_sec
        ev = [fmap[e] for e in (s.get("evidence") or []) if e in fmap]
        intent, src = intent_of(s, brief)
        ftxt = " ".join(f.get("text", "") for f in ev)
        shape = shape_of(f"{s.get('title', '')} {s.get('needs', '')}", ev)
        if src == "default":                                 # no words gave it away: the data shape does
            if (shape.get("periods") or 0) >= 3:
                intent, src = "growth", "data"
            elif shape.get("parts"):
                intent, src = "part_whole", "data"
            elif shape.get("peers"):
                intent, src = "multiples", "data"
            elif (shape.get("n_numbers") or 0) >= 3 and arch in ("grid", "exhibit_argument"):
                intent, src = "headline_numbers", "data"
        meta.append({"intent": intent, "src": src, "shape": shape, "start": start, "ftxt": ftxt})
        if arch in FIXED_PATTERN:
            p, d, h = FIXED_PATTERN[arch]
            slots.append([{"form": None, "kind": None, "annotations": [], "score": 0.0, "conf": 1.0, "arch": arch, "pattern": p,
                           "family": "fixed", "dens": d, "hero": h, "label": arch, "why": "fixed page", "layout": None}])
        elif arch in PROTECTED or s.get("fixed") or (not ev and arch in KEEP_WITHOUT_EVIDENCE):
            slots.append([{"form": None, "kind": None, "annotations": [], "score": 0.0, "conf": 1.0, "arch": arch,
                           "pattern": f"{arch}:{s.get('layout') or ''}", "family": "diagram" if arch not in ("benchmark", "football_field")
                           else "chart", "dens": "mid", "hero": False, "label": arch, "why": "the storyline's own form is kept",
                           "layout": s.get("layout")}])
        else:
            cs = candidates(intent, shape, cons, ftxt, stats, model_arch=arch, named=named_form(s.get("visual")))
            slots.append(cs or [{"form": "text_points", "kind": None, "annotations": [], "score": -1.0, "conf": 0.3, "arch": "argument_only",
                                 "pattern": "text:points", "family": "text", "dens": "dense", "hero": False, "label": "words",
                                 "why": "nothing else is allowed here", "layout": None}])
    # beam search over the deck
    states = [(0.0, [], Counter(), Counter())]
    for i, cs in enumerate(slots):
        nxt = []
        for score, seq, counts, kinds in states:
            for c in cs[:TOP + 2]:
                pen, notes = _rhythm([x for x, _ in seq], c, n, counts, kinds, meta[i]["start"])
                nc, nk = Counter(counts), Counter(kinds)
                nc[c["pattern"]] += 1
                if c["kind"]:
                    nk[c["kind"]] += 1
                nxt.append((score + c["score"] + pen, seq + [(c, notes)], nc, nk))
        nxt.sort(key=lambda t: -t[0])
        states = nxt[:beam]
    best = states[0][1] if states else []
    pats_all = [c["pattern"] for c, _ in best]
    for i, (s, (c, notes)) in enumerate(zip(plan, best)):
        m = meta[i]
        alts = []
        for alt in slots[i]:
            if alt is c or alt["pattern"] == c["pattern"] or any(a["pattern"] == alt["pattern"] and a["kind"] == alt["kind"] for a in alts):
                continue
            if i > 0 and pats_all[i - 1] == alt["pattern"] or i + 1 < n and pats_all[i + 1] == alt["pattern"]:
                continue
            alts.append(alt)
            if len(alts) == 2:
                break
        if len(alts) < 2:                                    # same pattern, another chart kind is still another way
            for alt in slots[i]:
                if alt is not c and alt not in alts and (alt["kind"] != c["kind"]):
                    alts.append(alt)
                    if len(alts) == 2:
                        break
        layout_id = c.get("layout")
        if c["form"] and c["form"].startswith("layout:"):
            layout_id = _choose_layout(c["form"].split(":", 1)[1], s, layout_used)
            layout_used.add(layout_id)
            if not layout_id:                                # no built-in layout of this kind is on offer
                c = dict(c, form="text_points", arch="argument_only", pattern="text:points", family="text", dens="dense")
        why = [c["why"]] + notes
        vz = {"intent": m["intent"], "intent_from": m["src"], "form": c["form"], "pattern": c["pattern"], "kind": c["kind"],
              "annotations": list(c["annotations"]), "layout": layout_id, "label": c["label"], "confidence": c["conf"],
              "why": why, "alternatives": [_alt(a) for a in alts]}
        s["_viz"] = vz
        if c["form"] is not None:                            # a form chosen here; fixed and protected slides stay as planned
            s["archetype"] = c["arch"]
            s["visual"] = c["label"]
            if c["kind"]:
                s["chart_kind"] = c["kind"]
            if idx().forms[c["form"]]["grid"]:
                s["grid"] = dict(idx().forms[c["form"]]["grid"])
            else:
                s.pop("grid", None)
            if layout_id and c["arch"] == "layout":
                s["layout"] = layout_id
    return plan


KIND_WORDS = {"bar": "Bar chart", "column": "Column chart", "line": "Line chart", "area": "Area chart",
              "stacked_column": "Stacked column chart", "stacked_bar": "Stacked bar chart",
              "pct_stacked_column": "100% column chart", "pct_stacked_bar": "100% bar chart", "stacked_area": "Stacked area chart",
              "pct_stacked_area": "100% area chart", "waterfall": "Bridge (waterfall) chart", "combo": "Columns with a line",
              "marimekko": "Market map (variable-width columns)", "scatter": "Scatter chart", "bubble": "Bubble chart",
              "tornado": "Tornado chart", "pie": "Pie chart", "doughnut": "Doughnut chart", "range": "Football field"}
ANN_WORDS = {"cagr": "with a growth-rate arrow", "highlight": "with the key item highlighted", "deltas": "with a difference arrow",
             "value_line": "with a target line", "totals": "with totals on top", "level_delta": "with the gap marked",
             "brackets": "with a sum bracket", "marker": "with the current price marked"}
FORM_WORDS = {"chart_full": "across the full page", "chart_numbers": "with big figures beside it", "chart_stack": "with figures and a so-what box",
              "chart_pair": "next to a second chart", "chart_cards": "with the argument in cards", "chart_panel": "with its takeaway beside it"}


def plain_label(form: str | None, kind: str | None, anns=()) -> str:
    """What a banker would call this way of showing a slide, in plain words."""
    if kind and form in FORM_WORDS:
        txt = f"{KIND_WORDS.get(kind, kind.replace('_', ' ').title())} {FORM_WORDS[form]}"
        if form == "chart_panel" and anns:
            txt = f"{KIND_WORDS.get(kind, kind)} {ANN_WORDS.get(anns[0], '')}".strip()
        return txt
    if kind and form == "football":
        return "Football field"
    if (form or "").startswith("layout:"):
        return {"kpi_metrics": "Key figures in tiles", "process_flow": "Process flow", "matrix_framework": "Framework grid",
                "comparison": "Side-by-side comparison", "timeline_roadmap": "Timeline", "quote_callout": "Big quote",
                "cycle": "Cycle diagram", "hub_spoke": "Hub and spokes"}.get(form[7:], "Built-in slide layout")
    lab = (FORMS.get(form or "") or {}).get("label") or (form or "").replace("_", " ")
    return lab[:1].upper() + lab[1:]


def visual_id(form: str | None, kind: str | None) -> str:
    return f"{form}/{kind}" if kind else str(form)


def _alt(a: dict) -> dict:
    return {"form": a["form"], "kind": a["kind"], "annotations": a["annotations"], "label": plain_label(a["form"], a["kind"], a["annotations"]),
            "visual": visual_id(a["form"], a["kind"]), "pattern": a["pattern"], "arch": a["arch"], "why": a["why"]}


def alternatives_for_ui(v: dict) -> list[dict]:
    """The slide's "alternatives" key: at most two {"label", "visual"}, in plain words, best first."""
    return [{"label": a.get("label") or plain_label(a.get("form"), a.get("kind")), "visual": a.get("visual") or visual_id(a.get("form"), a.get("kind"))}
            for a in (v.get("alternatives") or [])[:2]]


def alt_from_ask(s: dict, ask: str) -> dict | None:
    """The alternative a revise request names ("On slide 3, show this as <label> instead."), by its label or visual id."""
    t = (ask or "").lower()
    for a in (s.get("alternatives") or []) if isinstance(s, dict) else []:
        if isinstance(a, str):
            continue
        if a.get("visual") and str(a["visual"]).lower() in t or a.get("label") and str(a["label"]).lower() in t:
            full = next((x for x in (s.get("_viz") or {}).get("alternatives") or [] if x.get("visual") == a.get("visual")), None)
            return dict(full or {}, label=a.get("label"), visual=a.get("visual"))
    return None


def alt_spec_text(alt: dict) -> str:
    """The instruction a rewrite gets when the user picked an alternative: the archetype, grid parts and chart kind to use."""
    form, kind = alt.get("form"), alt.get("kind")
    if form not in FORMS:
        v = str(alt.get("visual") or "")
        form, _, kind = v.partition("/")
        kind = kind or None
    if form not in FORMS:
        return ""
    f = FORMS[form]
    arch = _arch_for(form, kind)
    bits = [f'The user picked this way to show the slide: "{alt.get("label") or f["label"]}". Change the archetype to {arch}.']
    if f["grid"]:
        bits.append(f'Write it as archetype "grid" with "layout": "{f["grid"]["layout"]}" and parts in this order: {", ".join(f["grid"]["parts"])}.')
    if kind:
        bits.append(f'The chart "kind" is "{kind}"; use the slide\'s own facts for the data.')
    for a in alt.get("annotations") or []:
        if a in ANN_NOTE:
            bits.append(f"Annotation: {ANN_NOTE[a]}.")
    return " ".join(bits)


def _choose_layout(category: str, s: dict, used: set) -> str | None:
    try:
        from engines.forge import layouts as LY
        pool = [x for x in LY.offered() if x.get("c") == category and x["id"] not in used]
        if not pool:
            return None
        hits = LY.search(f"{s.get('title', '')} {s.get('needs', '')}", category=category, limit=8)
        ids = {x["id"] for x in pool}
        for h in hits:
            if h["id"] in ids:
                return h["id"]
        return pool[0]["id"]
    except Exception:                                        # noqa: BLE001
        return None


# ------------------------------------------------------------------------------------------------ plugging into build.py
def menu(cons: dict | None = None) -> str:
    """The storyline prompt's intent list: the model names what each slide must prove; code picks the form."""
    if not enabled():
        return ""
    cons = cons or {}
    lines = [f"{k}: {v[0]}" for k, v in INTENTS.items() if k != "argument"]
    return ('Give every slide an "intent": what it must prove, one of\n' + "\n".join(f"- {x}" for x in lines)
            + "\n- argument: a point that needs words, not numbers\n"
            "The engine chooses the exhibit form, chart kind and annotations from the intent and the deck's rhythm; keep \"archetype\" "
            "and \"visual\" as your best guess. A picture named in \"visual\" (cycle diagram, process flow, funnel, timeline, pyramid, "
            "driver tree) is drawn as named.")


def spec_text(x: dict) -> str:
    """The visual plan of one slide for its writer: fixed by the deck planner, to be filled, not changed."""
    v = x.get("_viz") if isinstance(x, dict) else None
    steps = ('Write "steps": 3 to 6 stages in the order they follow each other, the last leading back to the first, each {"title": its '
             'name, 1 to 3 words, "text": what happens there with its figure, at most 9 words, "icon", "prov"}, and "center": 1 to 3 words.')
    if x.get("asked") and x.get("archetype") == "cycle" and not (v or {}).get("form"):
        return "\nThe request asks for this picture: write archetype \"cycle\", not a tree, a table or cards. " + steps
    if not v or not v.get("form") or not enabled():
        return ""
    bits = [f"\nVisual plan for this slide (fixed by the deck planner for the deck's rhythm; do not change it): archetype "
            f"{x.get('archetype')}, {v['label']}."]
    g = x.get("grid")
    if g:
        bits.append(f'Write it as archetype "grid" with "layout": "{g["layout"]}" and parts in this order: {", ".join(g["parts"])}.')
    if v.get("kind"):
        bits.append(f'The chart "kind" is "{v["kind"]}"' + (" (and shows the range as low and high bars)" if v["kind"] == "range" else "") + ".")
    if x.get("archetype") == "grid" and any(t in (g or {}).get("parts", []) for t in ("matrix2x2",)) or v.get("form") == "risk_matrix":
        bits.append("Each matrix item is at most 6 words: the boxes are small.")
    if v.get("form") == "table_heat":
        bits.append('Write it as archetype "table_focus" with "table": {"columns", "rows", "heat_grid": {"center": the base-case value, '
                    '"base": [row, column]}}: a grid of values shaded by distance from the base case. Do not draw a chart.')
    if v.get("form") == "cycle":
        bits.append(steps)
    if v.get("kind") in ("pie", "doughnut"):
        bits.append("At most 4 slices (group the rest as Other), and the figures sit in the slice labels, not beside them.")
    for a in v.get("annotations") or []:
        if a in ANN_NOTE:
            bits.append(f"Annotation: {ANN_NOTE[a]}; use it only if the facts support it.")
        if a == "value_line":
            bits.append("Keep the reference-line label to 3 words so it does not run into the chart heading.")
    return " ".join(bits)


def apply_to_slide(s: dict, v: dict | None = None) -> list[str]:
    """After the writer: put the planned annotations on the chart where the data allows it (a growth arrow on a
    year-by-year column chart), and note what kind it really holds. Returns what it did."""
    v = v if isinstance(v, dict) else (s.get("_viz") if isinstance(s, dict) else None)
    if not isinstance(v, dict):
        return []
    done = []
    charts = [c for c in ([s.get("chart")] if isinstance(s.get("chart"), dict) else []) + [
        p.get("chart") for p in s.get("parts") or [] if isinstance(p, dict) and isinstance(p.get("chart"), dict)]]
    if not charts:
        return done
    c = charts[0]
    v["drawn_kind"] = c.get("kind") or "column"
    cats = [str(x) for x in c.get("categories") or []]
    kind = c.get("kind") or "column"
    if "cagr" in (v.get("annotations") or []) and kind in ("column", "line", "stacked_column") and c.get("cagr") is None:
        from .chart_auto import growth_allowed
        from .chart_math import auto_growth
        rows = [se.get("values") or [] for se in c.get("series") or [] if isinstance(se, dict)]
        whole = all(len(r) == len(cats) and all(isinstance(x, (int, float)) and x > 0 for x in r) for r in rows)
        if whole and rows and (len(rows) == 1 or kind == "stacked_column") \
                and auto_growth(cats, [sum(col) for col in zip(*rows)], c.get("unit"), [se.get("name") for se in c["series"]]) \
                and growth_allowed(c, s):
            c["cagr"] = True                               # over real dates, no target, no peak, nothing the title denies
            done.append("cagr")
    return done


def check_deck(slides: list[dict]) -> list[str]:
    """Rhythm problems of a written deck, by composition (what a viewer sees), 1-based slide numbers. Empty when fine."""
    msgs = []
    pats = []
    for s in slides:
        v = s.get("_viz") if isinstance(s, dict) else None
        pats.append((v or {}).get("pattern") or s.get("archetype"))
    for i in range(1, len(pats)):
        if pats[i] and pats[i] == pats[i - 1] and slides[i].get("archetype") not in FIXED_PATTERN:
            msgs.append(f"slides {i} and {i + 1} share a composition ({pats[i]})")
    cap = max(2, int(SHARE_CAP * len(pats) + 0.5))
    for p, k in Counter(x for x in pats if x).items():
        if k > cap and p not in ("cover", "closing", "summary"):
            msgs.append(f"{k} of {len(pats)} slides use the composition {p}")
    return msgs


def deck_stats(slides: list[dict]) -> dict:
    """Distinct compositions and chart kinds in a written deck, for measuring variety."""
    pats, kinds = [], []
    for s in slides:
        if not isinstance(s, dict) or s.get("archetype") in ("cover", "section_divider", "agenda", "executive_summary", "closing",
                                                              "next_steps", "end"):
            continue
        pats.append(pattern_of(s))
        for c in _charts(s):
            kinds.append(c.get("kind") or "column")
        if s.get("archetype") == "football_field":
            kinds.append("range")
    n = max(1, len(pats))
    return {"content_slides": len(pats), "patterns": len(set(pats)), "kinds": len(set(kinds)),
            "patterns_per_10": round(10 * len(set(pats)) / n, 1), "kinds_per_10": round(10 * len(set(kinds)) / n, 1),
            "pattern_list": sorted(set(pats)), "kind_list": sorted(set(kinds)), "top_share": round(
                max(Counter(pats).values()) / n, 2) if pats else 0.0}


def _charts(s: dict) -> list[dict]:
    out = [s["chart"]] if isinstance(s.get("chart"), dict) else []
    out += [c for c in s.get("charts") or [] if isinstance(c, dict)]
    out += [p["chart"] for p in s.get("parts") or [] if isinstance(p, dict) and isinstance(p.get("chart"), dict)]
    return out


def pattern_of(s: dict) -> str:
    """The composition a written slide really has (not what the planner meant): by archetype, grid layout and parts."""
    a = s.get("archetype") or ""
    if a == "grid":
        parts = [p.get("type") for p in s.get("parts") or [] if isinstance(p, dict)]
        return f"grid:{s.get('layout') or 'main_side'}:{'+'.join(parts)}"
    if a == "layout":
        lay = None
        try:
            from engines.forge import layouts as LY
            lay = (LY.get(s.get("layout") or "") or {}).get("c")
        except Exception as _e:                                    # noqa: BLE001
            swallowed(_e, "engines.forge.vizgraph.pattern_of")
        return f"layout:{lay or s.get('layout')}"
    if a in ("bar_takeaway", "column_trend", "line_trend", "stacked_composition", "waterfall_bridge"):
        return "chart:2/3+panel"
    if a in ("table_focus", "table_highlight"):
        return "table:heat-grid" if isinstance(s.get("table"), dict) and s["table"].get("heat_grid") else "table:panel"
    return {"exhibit_argument": "chart+cards", "benchmark": "bench:panels", "football_field": "range:football",
            "challenge_matrix": "rows:icons", "text_matrix": "rows:icons", "argument_only": "text:points"}.get(a, f"{a}")


def learn_from_build(deck: str, slides: list[dict], res: dict | None, reviews: list | None = None, rounds: list | None = None,
                     left: dict | None = None, drawn: dict | None = None) -> int:
    """record() for a finished build: what failed on each slide, how many repair rounds, what the review said."""
    items = []
    fails_by = defaultdict(lambda: {"renderer": [], "content": []})
    for f in (res or {}).get("failures") or []:
        if not isinstance(f, dict) or not f.get("slide"):
            continue
        if f.get("status") == "not_run":
            continue
        fails_by[int(f["slide"])]["renderer" if f.get("fix_scope") == "renderer" else "content"].append(f.get("rule"))
    sev = {}
    for rv in reviews or []:
        for sl in (rv or {}).get("slides") or [] if isinstance(rv, dict) else []:
            for c in sl.get("complaints") or []:
                if c.get("severity") in ("high", "medium"):
                    cur = sev.get(int(sl["slide"]))
                    if cur != "high":
                        sev[int(sl["slide"])] = c["severity"]
    repairs = Counter()
    for r in rounds or []:
        for n in (r.get("repaired") or []) if isinstance(r, dict) else []:
            repairs[int(n)] += 1
    for n, msgs in (left or {}).items():                    # what was still open at the end
        for m in msgs or []:
            if str(m).startswith("[review]"):
                sev[int(n)] = "high"
            elif not str(m).startswith(("[variety]", "[repeat]")):
                fails_by[int(n)]["content"].append(str(m)[:40])
    for i, s in enumerate(slides, 1):
        v = s.get("_viz") if isinstance(s, dict) else None
        if not isinstance(v, dict) or not v.get("form"):
            continue
        lib = None
        if (s.get("_qa") or []) and any("libcheck" in str(m) for m in s["_qa"]):
            lib = "fail"
        dk = ((drawn or {}).get(str(i)) or [None])[0] or v.get("drawn_kind")
        items.append({"slide": s.get("node") or i, "intent": v.get("intent"), "form": v.get("form"), "kind": v.get("kind"),
                      "drawn_kind": dk, "annotations": v.get("annotations"), "layout": v.get("layout"),
                      "outcome": {"renderer_failures": fails_by[i]["renderer"], "content_failures": fails_by[i]["content"],
                                  "repair_rounds": repairs.get(i, 0), "review_severity": sev.get(i), "libcheck": lib}})
    return record(deck, items)


# ------------------------------------------------------------------------------------------------ debugging tools
def _w(e: dict, stats: dict) -> float:
    return e["w"]


def explain(message: str, shape_text: str = "") -> str:
    """The path from a message to a picture, and why: intent, the kinds and forms it fits, the gates, the annotations."""
    G = graph()
    intent, src = intent_of({"title": message})
    shape = shape_of(message, [{"text": shape_text}] if shape_text else [])
    cons = constraints_for(None, False, message)
    stats = _load_stats()
    lines = [f'message: "{message}"', f"intent: {intent} ({INTENTS[intent][0]}), read from the {src}",
             "data shape: " + (", ".join(f"{k}={v}" for k, v in shape.items() if v not in (None, False) and k != "n_facts") or "unknown"), ""]
    cs = candidates(intent, shape, cons, message, stats)
    for c in cs[:6]:
        tag = "inferred" if any(e["tag"] == "inferred" for e in G["edges"] if e["s"] == f"intent:{intent}"
                                and e["t"] in (f"kind:{c['kind']}", f"form:{c['form']}")) else "read"
        lines.append(f"  intent:{intent} -fits-> {('kind:' + c['kind'] + ' ') if c['kind'] else ''}-realised_by-> form:{c['form']}"
                     f"   score {c['score']:+.2f}  weakest hop {c['conf']}  [{tag}]")
        lines.append(f"      why: {c['why']}")
        if c["annotations"]:
            lines.append("      annotations: " + ", ".join(c["annotations"]) +
                         "  (pairs_with kind:" + str(c["kind"]) + ")")
    gated = [k for k in idx().fk.get(intent, {}) if gate_problems(k, shape)]
    for k in gated:
        lines.append(f"  blocked kind:{k}: " + "; ".join(gate_problems(k, shape)))
    if not cs:
        lines.append("  no candidate: this point is argued in words")
    return "\n".join(lines)


def report(g: dict | None = None) -> str:
    """God nodes (the most connected), edge counts by tier, and communities (label propagation), as a short report."""
    g = g or graph()
    deg = Counter()
    adj = defaultdict(set)
    for e in g["edges"]:
        if e["s"] == e["t"]:
            continue
        deg[e["s"]] += 1
        deg[e["t"]] += 1
        adj[e["s"]].add(e["t"])
        adj[e["t"]].add(e["s"])
    tiers = Counter(e["tag"] for e in g["edges"])
    types = Counter(n["type"] for n in g["nodes"].values())
    lab = {n: n for n in g["nodes"]}
    for _ in range(12):                                     # label propagation, deterministic order
        changed = False
        for n in sorted(adj):
            c = Counter(lab[m] for m in adj[n])
            if not c:
                continue
            top = max(sorted(c), key=lambda k: c[k])
            if lab[n] != top and c[top] > c.get(lab[n], 0):
                lab[n] = top
                changed = True
        if not changed:
            break
    comm = defaultdict(list)
    for n, l in lab.items():
        comm[l].append(n)
    out = ["Visualization graph", f"  nodes: {sum(types.values())} (" + ", ".join(f"{k} {v}" for k, v in types.most_common()) + ")",
           f"  edges: {len(g['edges'])} (read {tiers.get('read', 0)}, inferred {tiers.get('inferred', 0)})", "", "God nodes (most connected):"]
    for n, d in deg.most_common(8):
        out.append(f"  {n}  degree {d}")
    out += ["", "Communities:"]
    for l, ms in sorted(comm.items(), key=lambda kv: -len(kv[1]))[:6]:
        if len(ms) >= 3:
            ex = sorted(ms, key=lambda m: -deg[m])[:6]
            out.append(f"  {len(ms)} nodes around {ex[0]}: " + ", ".join(ex[1:]))
    return "\n".join(out)


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    if not a or a[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if a[0] == "explain":
        print(explain(" ".join(a[1:]) or "revenue grew 17% a year"))
    elif a[0] == "report":
        print(report())
    elif a[0] == "build":
        print(write_prior())
    else:
        print("usage: python -m engines.forge.vizgraph explain \"<message>\" | report | build")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
