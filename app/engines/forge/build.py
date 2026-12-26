"""Forge deck builder: brief -> storyline -> slide JSON -> native render -> validate -> repair (<= 3 rounds).

    python -m engines.forge.build brief.md out_dir [--slides 12]

The model writes only JSON: a storyline (ghost deck), then slide content in schemas/slide.schema.json. The renderer
owns layout. validate_pptx decides; its content-scope failures go back to the model slide by slide. Anything still
failing after the last round is written into qa.json and the engine's answer (never into the speaker notes, which
hold presenter prose only: engines/forge/notes.py). Nothing passes silently.
"""
from __future__ import annotations

import functools
import json
import os
import re
import sys
import time
import uuid
from pathlib import Path
from meshpool_harness.core.swallowed import swallowed

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from engines.forge.chart_auto import growth_years  # noqa: E402
from engines.forge.common import a_check, load_rules  # noqa: E402
from engines.forge.density import DEFAULT as DEFAULT_DENSITY, FILL, STORY, WRITE, normalize as _density  # noqa: E402
from engines.forge.render import _PERIOD, ARCHETYPES, firm_mode, render  # noqa: E402
from engines.forge.common import numbers as _numbers  # noqa: E402
from engines.forge.validate_pptx import validate  # noqa: E402
from engines.forge import fit as FT  # noqa: E402
from engines.forge import vizgraph as VG  # noqa: E402
from engines.forge import writer_rules as WR  # noqa: E402
from engines.forge import table_skill as TS  # noqa: E402
from engines.forge import brief as BRF  # noqa: E402
from engines.forge import occasion as OC  # noqa: E402
from engines import max_turns as _cap  # noqa: E402

from meshpool_harness.core.models import role_model  # noqa: E402
MODEL = role_model("write", os.environ.get("FORGE_MODEL") or "")
STORY_MODEL = role_model("plan", os.environ.get("FORGE_MODEL") or "")
FAST_BUDGET_S = 420              # the fast profile's wall clock: past it no new review or quality round starts

_COVER_LINE = """"date" (today's month and year; an occasion only when the brief names one)."""
_COVER_METRICS = """
  "metrics": 2-3 of {"value", "label" (<= 6 words), "prov"}: the figures that size the decision, shown on the cover."""

_ARCH = """The standard is the reference decks a top bank or consulting firm sends: every content slide pairs an exhibit with
its argument. A slide that is only a chart rarely meets it: put the chart beside two or three numbered points or a framed
takeaway that say what it shows, why, and what it means for the reader (exhibit_argument, or grid main_side with a
chart part and a callout or label_rows part). A chart alone is right only when its annotations make the point.
A figure is stated at most twice on a slide: once in the title or the exhibit, once in the commentary. A chart that
shows a CAGR arrow needs no callout or bullet repeating that growth rate; use the space for a point the chart cannot make.
Archetypes (pick the one that best PROVES the title; never more than 3 of the same in a row). The
renderer applies a strict consulting design; you only fill fields.
- cover: title, subtitle, "date" (today's month and year; an occasion only when the brief names one).
- grid: a slide assembled from PARTS on a grid when one exhibit is not enough (or too much). "layout": full, halves,
  halves_v, thirds, quarters, main_side (2/3 + 1/3), side_main, main_stack (left half + two stacked quarters right),
  stack_main; "look": panel (the default; leave it out) | editorial | boxed | minimal | bold; "parts": one per region, each {"type", "heading", ...}:
  chart {"chart": as above}; table {"table": as above}; stats {"items": [{"value": "34%", "label", "delta"}]};
  text {"lead", "bullets", "figure": optional {"value": the one number that sizes it, "label": <= 8 words}};
  callout {"text" or "bullets"}; process {"steps": [{"title", "text", "when": optional period such as "Q1 2027",
  "figure": optional {"value", "label"}, "bullets": optional 2-3 short actions}]};
  timeline {"milestones": [{"date", "label", "text": 1-2 lines on what happens or is decided then}]}; matrix2x2 {"x_axis", "y_axis", "quadrants": 4 x {"title", "items"}};
  harvey {"criteria": [...], "rows": [{"label", "scores": [0-4 per criterion]}]}; quote {"text", "attribution"};
  shift {"from_head", "to_head", "rows": 2-4 x {"label": 2-4 words, "from": {"text": how it is done today, <= 8
  words, "value": what it costs or takes, e.g. ">$100K/yr"}, "to": {"text", "value"}, "prov"}} - a change in how
  something is done, shown as from -> to with the size of the shift (cost, time, rate) on both sides;
  evidence {"items": 3-5 x {"name": a real company or unit, "text": what it achieved, one line with its figure,
  "prov"}} - named proof points (their logos are drawn).
__PANEL_DOC__  Panel headings read as ONE argument left to right (the BCG panel story): e.g. "While cost drivers are falling..."
  | "... revenue potential is rising for AI-first firms" | "Firms set up early capture the most value". A callout
  part adds the so-what the panels lead to; it never restates them.
  Parts are ideas, not rules: use one only where it proves the title; a part can fill a quarter, a half or the slide.
  Several charts on one slide when the message needs them: two measures behind one point (e.g. revenue grew AND
  margin fell) are two chart parts side by side ("halves"), each with a "heading" naming its measure and unit; the
  same measure for 3-4 groups is small multiples ("thirds" or "quarters"), one chart part per group, same kind and
  unit (they share one scale). The title still states ONE message that the charts prove together.
  Insights beside the charts (0.0.41): give a chart slide (a grid of 1-4 chart parts, or a chart archetype below)
  "insights": 2-4 of {"lead": the finding, <= 7 words, "text": the number behind it, one line, "icon": one concrete
  noun for it (rocket, scissors, lock, users, building), a different one each, "prov"} and
  "metrics": 2-3 of {"value", "label" (<= 5 words), "prov"}; the charts are condensed on the left and a panel on the
  right carries the figures, the takeaway as its headline and the numbered insights. Each insight says something the
  chart does not show by itself (a cause, a split, a comparison); never read the bars back.
  Consulting grammar (0.0.42, every content slide): "topic": 1-4 words naming what the slide is about ("Segment
  mix", "Case example"); it heads the title as "Topic | message" in the accent colour, so the title itself stays
  the message. A case example is a grid "thirds" of text "Context", text "Actions taken" (2-3 bullets) and stats
  "Impact" (2-3 figures): the impact column is tinted. Mark the one part that concludes an argument
  "conclusion": true. "impacts": 2-4 of {"figure", "text": <= 8 words, "prov"} draws a strip of typical impacts
  under the exhibits (use it for results across cases, not to repeat the chart).
- executive_summary: the answer first, right after the cover. "title": the governing thought (the recommendation or
  answer, with a verb); "points": one per section of the deck, in the sections' order (point k is section k, so the
  section number on every later slide points back to it; 3-5 sections), each {"lead": the claim that section proves
  (<= 12 words), "bullets":
  1-2 evidence lines with their numbers, "prov"}; "decision": optional one line, the decision being requested
  today, written "Decision today: <approve / choose / fund what, by when>"; it must NOT restate the title (the title
  is the answer, the decision line is the ask) - leave it out when there is no decision to take; "metrics": 2-3 of
  {"value": the figure as shown, e.g. "$13.3B", "label": what it is, <= 8 words, "prov"} - the numbers that size the
  decision, shown large in a panel beside the points (always give them when the answer has a size).
- closing: the last slide when the deck ends on action. "title" (the call to action, with a verb), "steps": 3-5 of
  {"action": imperative, <= 8 words, "detail": what it involves and why, <= 25 words, with its numbers,
  "milestones": 1-3 short lines (first milestones, decision gates, the measure of success), "owner": who, only
  when the brief or the facts name the owner, "timing": when, only a date the brief or the facts give (leave
  owner and timing out otherwise: never invent them, and a "proposed" footnote does not make them sourced),
  "prov": [fact ids]}.
- challenge_matrix: numbered rows x two lenses. "columns": [row header, lens A, lens B] (e.g. ["Challenge",
  "A - Today", "B - Outlook"]); "rows": 3-5 of {"icon": one word meaning (e.g. money, congestion, store, people,
  safety, growth, risk, time), "label": "**Key word** rest of label" (<= 6 words), "cells": [A, B]} where each
  cell is {"lead": one bold sentence (<= 10 words), "bullets": 1-3 evidence lines (<= 22 words) each starting
  with its number}. Use for 'N issues/challenges/drivers, each with evidence'.
- exhibit_argument: left = one exhibit, right = the argument. "title" (the slide's action title across the top, a
  complete sentence with its number, never ending in "…"), "title_right" (the heading of the argument panel, <= 9
  words, a complete sentence: the implication or the counter-point), "exhibit": {"title": what is shown,
  "unit": measure and period}, "chart" (bar/column/line, or bubble with points[{x,y,size,label,focus}],
  x_range, y_range, x_major, y_major, x_cross, y_cross, x_title), "blocks": 2-3 of {"label": a 2-4 word header
  naming the point (e.g. "Scale beats price"), "text": intro sentence with **bold key phrases**, "bullets": 1-3
  lines with the numbers as **bold phrases**}, or 4 short ones (a label and one line of <= 14 words, no bullets),
  drawn as a 2x2 of boxes (each block is drawn as a card with an icon and its header), "callout": {"bullets": 2-3
  one-line 'so what' points with **bold** lead words}.
- table_focus: a ranked/benchmark table with ONE highlighted row. "subtitle": measure, source table, year;
  "table": {"groups": optional [{"label","span"}] over value columns, "columns": [...], "rows": [[...]],
  "highlight_rows": [index of the focus row], "italic_rows": [benchmark/average rows], "total_row": bool,
  "heat": optional {"column index": [all numeric values of that column]} for heat-map shading,
  "size": 12 (10 if more than 14 rows)}; "takeaway": {"text": one bold line}; "bullets": 2-4 lines interpreting
  the table (required when it has fewer than 12 rows: a short table sits beside them).
- bar_takeaway / column_trend / line_trend / waterfall_bridge: "subtitle" (measure, unit, period), one "chart"
  {kind, categories, series[{name, values}], unit, decimals, highlight_categories, "target": a goal value drawn as a
  dashed line, only a target the facts or the brief state as one (a reference such as an average takes
  "target_label": "Average 47%"), "delta": {"from": category, "to": category, "label": optional, e.g. "25-35x"} drawn as an arrow
  with the multiple or gap in a pill, "descriptors": [one short line per category saying what it is]} on the left
  2/3, a "takeaway"
  {"text"} (bold lead) and "bullets" [2-3 {"text","prov"}] interpreting it on the right 1/3.
  Chart kinds: column, bar, stacked_column, stacked_bar (parts of a total: the total is drawn above each stack),
  pct_stacked_column, pct_stacked_bar (shares of each whole, the absolute total above), line, area, stacked_area,
  pct_stacked_area, waterfall, combo (columns plus one series with "kind": "line" and its own "unit", on a second
  axis; only when the request asks for a second axis), marimekko (columns as wide as their totals; "axis": "unit" with "x" widths for a cost-per-unit Mekko),
  pie and doughnut (one series, 2-6 slices, shares of one whole; doughnut "center" text), tornado (two series,
  left and right, e.g. low and high case), scatter ("points" [{x, y, label}]), bubble. Annotations, on any column,
  bar or line form, computed from the data: "cagr": true or {"from", "to", "style": "arrow" for "+8% p.a."}, only on an
  amount over years one step apart, never on a multiple, a margin or a rate, and never write an average as one of the years; bars that count
  things (stores, staff) say "measure": "count", in place of a unit;
  "deltas": [{"from", "to", "series", "format": "pct" | "abs" | "multiple", "implied": true for a dashed one}];
  "level_delta": {"at", "from_series", "to_series"} (the gap between two lines or bars); "value_line": {"value",
  "label"}; "brackets": [{"from", "to"}] (the sum over a run of columns); stacked columns of years:
  "segment_cagr": true (each segment's CAGR in a column beside the last stack); "shares": true (each segment reads "120 (28%)"); "rows": [{"label", "values": one
  per category}] (1-2 rows of figures under the axis the bars do not show, e.g. "Number of deals"). "style": "focus" draws one accent
  series on grey context with 14 pt labels. Use only annotations the title needs: one or two per chart.
  The engine adds the obvious ones itself from the data and your takeaway (the largest bridge step, the categories
  the title names, a CAGR arrow, a gap between two bars, the average of the others); you only write the words:
  "callout": {"text": the so-what in at most 12 words, "category": the one it points at}, placed in clear space.
  Also: diverging_bar (signed gaps against a reference), histogram ("values": 8 or more raw numbers, optional
  "bins"), dot_plot (where items sit on a scale, 2-3 series are the points), box_summary ("stats": [{min, q1,
  median, q3, max}] per category). "auto": false switches the engine's own annotations off.
- benchmark: companies (or deals) compared on 1-3 metrics: {"benchmark": {"companies": [...], "panels": [{"title":
  "EV / EBITDA (x)", "unit": "x" | "%", "values": [one per company, null = not meaningful], "median", "p25",
  "p75"}], "highlight": [index of the subject company], "logos": optional {company: image path}}, "takeaway",
  "bullets"}. Bars in one order across panels, a Median bar and median line: use it instead of a multiples table.
- football_field: valuation ranges by method: "chart" {"categories": methods, "series": [{"name": "Low", "values"},
  {"name": "High", "values"}], "unit": "$", "decimals": 2, "marker": {"label": "Current price", "value"}}.
- Sensitivity grids and other value grids: table_focus with "table": {..., "heat_grid": {"center": base value,
  "base": [row, col]}} shades every cell by its distance from the base case.
- Diagrams (each also a grid part type of the same name, so it can fill a region beside a chart or text). Every one
  takes "subtitle" (what is shown), "takeaway" {"text"} and 3 "bullets" (12-18 words each, with numbers) for the
  side column, and "source":
  risk_matrix: "items": [{"label", "x": likelihood 1-3 or low/medium/high, "y": impact 1-3, "prov"}] (<= 12; x_axis,
  y_axis optional). matrix_3x3: the same with your own "x_axis"/"y_axis" ("Ease, low -> high") and optional "cells"
  (3 rows of 3 zone names, top row first). gantt: "periods" ["Q1 26", ...] and "rows" [{"label", "start", "end"
  (period index or name, inclusive), "group", "milestones": [{"at", "label"}], "highlight"}] (<= 14 rows).
  issue_tree: "root" (the question or metric) and "branches" [{"label", "value", "children": [...]}] (<= 3 levels,
  <= 12 leaves). org_chart: "root" {"label", "role"} and "children" [{"label", "role", "children"}] (<= 3 levels).
  cycle: "steps" [{"title", "text"}] (3-6) and an optional "center". hub_spoke: "hub" and "spokes" [{"title", "text"}]
  (3-8). pyramid: "levels" [{"title", "text"}] (3-5, top first). funnel: "stages" [{"label", "value", "text"}]
  (3-6, widest first). market_sizing (also tam_sam_som): "tiers" [{"label": "TAM", "name": "Total addressable
  market", "value": number, "basis": one line on what the number counts (whose demand, where, which year), "prov"}]
  (2-4, largest first, each at most the one above), "unit" (e.g. "$bn", "EGP bn"), "highlight" (the tier the slide
  is about, default the last), "form": "circles" (default) or "bars"; the share of each tier in the one above is
  computed and drawn. venn: "sets" [{"title", "text"}] (2-3) and "overlap" {"title", "text"}.
  cases: "rows" [{"company": real company name, "value": the figure, "text": what it did,
  "prov"}] (2-6; their logos are fetched and drawn as shapes, else the name is shown). Use a diagram only when its
  structure IS the message: risks to rank -> risk_matrix; a plan
  over time with workstreams -> gantt; a metric broken into drivers or a question into sub-questions -> issue_tree;
  who reports to whom -> org_chart; a loop that feeds itself -> cycle; one centre with dependents -> hub_spoke; a
  hierarchy of needs or layers -> pyramid; drop-off between stages -> funnel; a market sized from total to
  reachable (TAM, SAM, SOM) -> market_sizing; what two or three groups share -> venn; named companies that prove a point
  with one figure each -> cases.
- layout: one of Forge's built-in consulting layouts (agendas, SWOTs, KPI tiles, frameworks, process and roadmap
  layouts drawn natively). "layout": its id from the slide_layouts tool or the list below, "slots": {"1": text, ...}
  with every slot filled within its word limit, plus "takeaway" and 3 "bullets" when the layout leaves room. Use it
  only when the layout's structure is the message.
Choose the exhibit by the comparison (Zelazny): ranking -> bar or benchmark; change over time -> column or line;
parts of a whole -> stacked or waterfall; a bridge from one total to another -> waterfall; ranges -> football field;
two-way sensitivity -> heat map; qualitative scores -> grid with a harvey part. A table only when the reader needs
to look up exact values across many columns.
{fill}
Text markup: **bold phrase**; a bold phrase containing a number is shown in the emphasis colour; ^1 is a
superscript footnote marker. Numbers in bullets are emphasised automatically. Footnotes go in "footnotes"."""
from .panels import PROMPT_DOC as _PANEL_DOC  # noqa: E402 - the panel parts, documented beside their code

_ARCH = _ARCH.replace("__PANEL_DOC__", _PANEL_DOC + "\n")



_NOT_WORDS = {"notes", "prov", "title_prov", "_qa", "_viz", "alternatives", "source", "footnotes", "id", "node",
              "archetype", "layout", "icon", "section", "section_icon", "topic", "type", "kind"}


def slide_words(s) -> int:
    """Words a slide shows on the page (its title and body, not its notes, sources or plan)."""
    if isinstance(s, dict):
        return sum(slide_words(v) for k, v in s.items() if k not in _NOT_WORDS and not str(k).startswith("_"))
    if isinstance(s, list):
        return sum(slide_words(v) for v in s)
    return len(re.findall(r"\w+", s)) if isinstance(s, str) else 0

def arch_help(density: str = "read") -> str:
    """The archetype guide with the density mode's FILL targets (density.py)."""
    arch = _ARCH.replace("{fill}", FILL[density])
    if os.environ.get("MH_COVER_METRICS") == "1":      # opt in: headline figures on the cover's right half
        arch = arch.replace(_COVER_LINE, _COVER_LINE + _COVER_METRICS, 1)
    return arch


ARCH_HELP = arch_help("read")                     # the dense send-ahead guide (kept for callers that import it)

SLIDE_SHAPE = """Slide JSON: {"id","node" (from the storyline),"archetype","title","title_prov":[fact ids],
 ...archetype fields..., "source": {"text": the report's title or the file's name, "prov": [ids]}, "footnotes": [...],
 "tags": optional ["Non-exhaustive"] (a stamp such as "Preliminary" or "Draft" only when the brief asks for one),
 "notes": 40 to 120 words, plain sentences the presenter reads aloud}.
The reader has only this file: no word on the page, in the notes or in a source about how it was made, an earlier version or what changed since.
Notes are for the presenter only: no fact, calc or option ids, no "prov", no JSON, no remarks about the brief, the
storyline, the facts or corrections, no instructions to yourself.
Every text element that holds numbers carries "prov": [fact ids] (bullets as {"text","prov"}; cells as
{"lead","bullets":[{"text","prov"}],"prov"}). Use ONLY fact values; if a number is missing write [GAP: what].
__TITLE_RULE__ Every data slide has a source.
ONE chart = ONE measure in ONE unit. Line charts need >= 4 periods. Sort bars largest first.

A number the facts do not state but that follows from them by arithmetic (an offer price from the unaffected price
and the premium, a change, a ratio, a share) goes in "calcs": [{"id": "C1", "value": "$65.37", "formula":
"48.42 * (1 + 0.35)", "from": ["F33"]}] and is cited by its C id in prov. The formula uses only numbers written in the
"from" facts (plus 1, 2, 4, 12, 100, 1000), + - * / and parentheses; the engine recomputes every calc and rejects one
that does not match. Never estimate: no calc, no number.
Only a decision deck (DECK FRAME kind: decision) recommends. Its recommendation must be sized. The sizes the board would choose between (a buyback amount, a reserve in months of
capex, a payout ratio, a price) are not facts: declare them as "options": [{"id": "O1", "value": "$5B", "label":
"buyback size proposed"}], cite them by O id, label them as options or illustrative choices on the page, and use them
in calcs with facts ("20.21 - 5" from F5 and O1) to show what each choice implies. Recommend one, with the reason."""

LAST_SLIDE = """The last slide is the decision and the next steps, unless the request lists the deck's contents without a decision
  or next steps: then each slide is the topic it was planned for (a risks slide shows the risks), and no slide asks
  for an approval."""
LAST_SLIDE_EXPLAINS = "The last slide is the takeaway: what to remember about the subject. No slide asks for a decision, money or action."

# The house style every deck gets without being asked: how a top strategy firm's slide reads.
CONSULTING = """House style (always, whatever the brief says about look):
- Answer first. The titles, read in order, tell the whole story; each title is the slide's takeaway in plain words,
  not a topic label ("North drives 38% of growth", never "Regional overview"); the topic goes in "topic", which
  heads the title ("Regions | North drives 38% of growth").
- One message per slide. If a title needs "and" to join two ideas, it is two slides.
- Show, then tell: every slide has an exhibit (chart, table, numbered steps, icon rows, big numbers, 2x2). A slide
  of bullets only is a failed slide; pick the grid archetype with parts instead.
- Every data slide states its "so what" on the page: a takeaway line, a stat or a callout that says what the
  evidence means for the reader's decision.
- Emphasise one thing per exhibit (highlight_categories, the focus row) and leave the rest muted. Label values
  directly; no legends where labels fit.
- Short text: phrases inside exhibits, bullets of one line where possible. Sentence case everywhere, no capitals for
  emphasis, no em dashes, no typed arrows ("→", "↑", "->": write "to", "up"; the renderer draws arrows as shapes),
  no jargon, no filler (the WRITING RULES list the words the checker refuses; "synergies" in merger maths and
  "leverage" as debt are fine).
- Icons carry meaning: every step, option, driver, pillar, point of an argument and block beside an exhibit gets
  "icon": one concrete noun that pictures the idea (stethoscope, warehouse, handshake, coins, shield, users, truck,
  rocket, scale, calendar), so the renderer draws a line icon from its library. Leave it out when no object
  pictures the idea; never an abstract word ("value", "insight") and never the same icon twice on a slide.
- A money decision shows its economics: when the reader must invest, return cash, buy or sell, set the returns side
  by side as calcs from the facts (return on capital = operating income after tax / (equity + debt); a buyback's
  return = EPS / share price; idle cash earns the Treasury yield), and any score in a grid follows from numbers shown
  on the page, never asserted. One recommendation, the same amount on every slide.
- An action the user did not ask for is a recommendation with its reason ("We recommend reopening the rent on ..."), never a
  decision already taken; and it carries no limit, target, price or date that nobody gave.
- What the source gives a code and a name (NR-01, Al Narjis) goes by its name, in titles too; the code may follow in brackets.
- Fact, calc and option ids (F7, S2O1) go in prov only, never in the words the reader sees.
- Never invent a number. Missing evidence is marked [GAP: what] for the checks and is not worded as N/A on the slide.
- Write no caveats about anything the request did not ask about (how many plants a board member oversees, what the
  report does not cover). Never write "N/A", "not available" or "not stated" on a slide. Missing data is left
  out of the slide, or said once in plain words ("The report gives no 2019 figure.") where the decision rests on it.
- __TITLE_RULE__ Use
  an active verb that carries the point (falls, drives, pays back, doubles); not the same title pattern twice.
- The most important number is a big number with a short label, never buried in a sentence.
- Inside a block: a bold label, then the detail in regular weight; 25 words or fewer per block; bold only the one or
  two words that matter.
- Parallel items (drivers, pillars, options, risks) are 3-4 equal cards; steps in order are a numbered process; a
  plan is a roadmap whose every milestone says what happens; results are big numbers.
- One exhibit across the page with its so-what under it is the norm. Put an argument beside the exhibit only when it
  has 3-4 points of its own; give each point a 2-4 word header. Blocks side by side share their top and bottom
  edges: never a column that stops short of the one beside it.
- The last slide is the decision and the next steps, unless the request lists the deck's contents without a decision
  or next steps: then each slide is the topic it was planned for (a risks slide shows the risks), and no slide asks
  for an approval. An owner, a date, a target or a meeting appears only where the brief or the facts give it; never
  invent one.
- Source lines name the report's title, the file's name or the cited web page, never "fact base", "dossier" or fact ids,
  and never a report, survey or study the facts do not give. With no file and no fact for a figure, make the point
  without the figure (an illustrative figure is labelled so on the slide).
- Never write about the evidence on the page ("not stated", "the sources do not say", "not a stated fact"): a gap in
  a table is left out (no row or column of N/A); what a number rests on goes in one short footnote or in the notes.
- At most four big numbers on a slide; the most important one comes first and the rest support it. Two figures
  compared with each other (renewal +22% against new quotes +9%, before and after, ours against a peer) are a chart
  with the gap drawn on it ("delta"), never two big numbers side by side.
- Keep one order for the same categories on every chart of the deck (UK then Germany everywhere, or Germany then
  UK everywhere).
- Concise is not thin. Every slide carries enough evidence to stand on its own: a chart plots every comparable value
  the facts hold (every year, every peer, every segment), never two or three lonely bars; a short chart sits beside
  3-4 points that add what it cannot show (the driver, the comparison, the implication, each with its number). A
  slide to present has one clear message and a chart that carries it (highlight, target, the change); a slide to
  send ahead carries the whole argument on the page, densely.
- Say each fact once. On a slide, a number appears in one place (the title or the exhibit or one card), and a callout
  adds the so-what the cards lead to, never restates them. Across the deck, a point made on one slide is not made
  again; later slides build on it with new evidence (the executive summary is the only place that sums up).
- One value per fact across the deck (the same target, cost and date everywhere), every date in a plan after today,
  and no N/A in the cell the slide's comparison rests on.
- Put the insight ON the exhibit, the think-cell way: the gap or multiple as an arrow ("delta"), the goal as a target
  line, what each category is in a short descriptor under it; then the side panel adds what the chart cannot show.
- Explain what each thing is: a label alone ("Digitally enhanced") gets a short line saying what it means.
- Titles pass the implication test: cover the numbers and a judgement must remain ("is a bet on margin", "none is
  strong enough to lift the value"); "Revenue was X in year Y" is a readout, not a title.
  Vary the shape across the deck: a colon ("The equity is a bet on margin: ..."), a contrast ("..., but ..."), a plain
  statement; never end every title with ", so ...". Every number in a title appears on its slide's exhibit.
- In titles and sentences write "percentage points" (never "pp", "pts" or a bare "points"), "3.5 times" (not
  "3.5x") and "compared with" (not "vs."); the short forms are for axis labels, table cells and chart pills only.
- The executive summary reads alone as the whole story: 3 to 5 numbered points in situation, complication,
  resolution order (what happened, what changed or is assumed, what it is worth or what to do, what could break it),
  each a full sentence with its number. The engine prints the pages each point is proved on.
- Commentary beside an exhibit interprets it, never repeats it: each point opens with a bold lead-in naming the part
  of the exhibit it explains ("**Break-even:**", "**Price-led growth:**"), and its numbers are worked out from the
  exhibit (a share, a gap, a multiple, a break-even, a per-unit sensitivity), never a bar's value read back.
- Highlight only what the title names: that bar, row or series in the accent colour, everything else grey. Two
  things in the accent colour means neither stands out. The risk colour is for bad news only (a loss, a value below
  the price, a risk).
- Every chart slide carries a unit line under the title ("subtitle"): the measure, the unit and the period, e.g.
  "Value per share, USD, at a flat EBITDA margin".
- No dual-axis charts unless the request asks for one: show the second measure as a labelled row of values above the
  columns, or as a second chart beside the first.
- One framing per comparison: a gap is "42% below" or "1.7 times", never both on one slide.
- Vary how slides close: a side panel on chart slides, an insight band under a cash cycle or equation, a dark panel of
  gates under scenarios, nothing under a table that speaks for itself.
- From a model (a DCF, an LBO, a budget): never trust its text notes over its numbers; lead with the base value and
  the one input the answer rests on, not with the most flattering method; turn the break-even into a gate (the
  metric, the threshold, when to check it, what to do if it is crossed) in the next steps; findings about the model
  go in an appendix table with their effect on the value."""
# One title rule, with the checker's own numbers (rules.yaml titles, P11): the storyline was told 24 words and the
# writers 15 while the checker allowed 24, so the writers rewrote what the planner had written.
SLIDE_SHAPE = SLIDE_SHAPE.replace("__TITLE_RULE__", WR.title_rule())
CONSULTING = CONSULTING.replace("__TITLE_RULE__", WR.title_rule())
SLIDE_SHAPE_BASE = SLIDE_SHAPE


def _title_room(rules: dict, template, brand, theme) -> dict:
    """The rules with the title limit of this client's template, when its title box holds fewer words than ours."""
    try:
        from engines.forge import client_frame as CLF
        n = CLF.title_words(template, brand, theme if isinstance(theme, dict) else None)
    except Exception as _tx:  # noqa: BLE001 - a template that cannot be measured keeps the usual limit
        swallowed(_tx, "forge.build._title_room")
        n = None
    t = rules["pptx"]["titles"]
    if not n or n >= int(t["max_words"]):
        return rules
    return {**rules, "pptx": {**rules["pptx"], "titles": {**t, "max_words": n, "template_room": True}}}


def deck_guide() -> str:
    """The deck guide (DECK_GUIDE.md): which visual fits which message, and shaping slides so the template library
    can draw them. Loaded into every deck prompt (0.0.33; the owner: "write up something that autoloads when making
    these that actually gives good advice"). MH_DECK_GUIDE=0 leaves it out."""
    if os.environ.get("MH_DECK_GUIDE", "1") == "0":
        return ""
    try:
        return (Path(__file__).with_name("DECK_GUIDE.md")).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


CONSULTING = CONSULTING + ("\n\n" + deck_guide() if deck_guide() else "")
CONSULTING_BASE = CONSULTING

OPENERS = ("cover", "section_divider", "end")            # title pages: only where the storyline plans them

# The exhibit forms a senior partner mixes; the storyline names one per slide and the deck must vary them.
SIDE_PANEL = {"bar_takeaway", "column_trend", "line_trend", "stacked_composition", "waterfall_bridge", "table_focus",
              "table_highlight", "benchmark"}
def layout_catalogue() -> str:
    """The built-in layouts the storyline may pick (engines/forge/layouts.py), one compact line each, then the
    user's slide library in a few lines when there is one (engines/forge/library.py agent_note)."""
    try:
        from engines.forge.library import agent_note
        lib = agent_note()
    except Exception:                                        # noqa: BLE001 - no library, the prompt as before
        lib = ""
    cat = _builtin_catalogue()
    return (cat + "\n" + lib).strip() if lib else cat


def _builtin_catalogue() -> str:
    try:
        from engines.forge import layouts as LY
        items = LY.offered()                                 # only the layouts that render clean
    except Exception:                                        # noqa: BLE001 - no catalogue, no built-in layouts
        return ""
    lines = [f"{x['id']}: {x['n']} ({x['u'][:70].rstrip('.')})" for x in items if isinstance(x, dict) and x.get("id")]
    if not lines:
        return ""
    return ("Built-in layouts: a slide whose message fits one of these classic consulting layouts uses it: archetype "
            '"layout" and "layout": its id (the slide is drawn natively with the deck\'s look; its slots are filled '
            "when the slide is written). Named companies that each prove a point with one figure use archetype "
            '"cases" (their logos are fetched in their own colours).\n' + "\n".join(lines))


VISUALS = """Visual plan: give every slide a "visual" naming its exhibit form, chosen from the message, the way a senior
partner storyboards: ranking -> "bar chart"; change over time -> "column chart" or "line chart"; parts of a whole or
a bridge -> "waterfall"; peers -> "benchmark bars"; a choice between options -> "options vs criteria" (grid with a
harvey part, options as rows) or "2x2 matrix" (grid matrix2x2); a sequence or plan -> "roadmap" (grid timeline) or
"process steps" (grid process); a few headline numbers -> "big numbers" (grid stats beside a chart or text); issues or
drivers with evidence -> "icon rows" (challenge_matrix); a loop that comes back to its start -> "cycle diagram" (cycle); a change from the old way to the new with its size ->
"from-to rows" (grid shift part); named companies as proof -> "evidence list" (grid evidence part, or cases); a chart and its argument -> "exhibit + argument"
(exhibit_argument); lookup values -> "table". Rules: slide 2 (after the cover) is the executive_summary; never the same
visual on two slides in a row; at most two chart-plus-side-panel slides (bar_takeaway, column_trend, line_trend,
waterfall_bridge, table_focus, benchmark) in a row; in 8 or more slides use at least 5 different visuals; when the
brief asks a question or a decision, one slide weighs the options against criteria; when it ends on action, the
plan is a roadmap or process (or the closing steps), not bullets. The storyline: situation, complication, then the
answer on slide 2; 2-4 sections, each one claim its slides prove, most important first. A slide whose point rests on
two measures, or on one measure across a few groups, shows several charts ("two charts" or "small multiples": a grid
with chart parts); every slide still makes exactly one point."""


TEXT_LED = {"challenge_matrix", "text_matrix", "argument_only", "table_focus"}
CHART_LED = {"bar_takeaway", "column_trend", "line_trend", "stacked_composition", "waterfall_bridge", "benchmark",
             "football_field", "exhibit_argument"}


_NO_TITLE = ("cover", "agenda", "section_divider", "end", "closing", "next_steps")


def story_proof(slides: list, kind: str = "") -> list[str]:
    """What is wrong with the story itself, whatever the deck is for: slides that rest on the same facts, and titles that name
    a topic where they should say what is true. Slide numbers 1-based."""
    from engines.forge.validate_pptx import names_a_topic
    msgs: list[str] = []
    body = [(i, x) for i, x in enumerate(slides, 1) if isinstance(x, dict) and x.get("archetype") not in
            _NO_TITLE + ("executive_summary",)]
    by: dict[frozenset, list[int]] = {}
    for i, x in body:
        ev = frozenset(str(e) for e in x.get("evidence") or [] if str(e).strip())
        if ev:
            by.setdefault(ev, []).append(i)
    for ev, at in by.items():
        if len(at) > 1:
            msgs.append(f"slides {', '.join(map(str, at))} rest on the same facts ({', '.join(sorted(ev))}): keep the slide that "
                        "says it best and give each of the others a fact the deck has not used, or merge them")
    topics = [i for i, x in body if names_a_topic(x.get("title"))] if kind != "occasion" else []
    if topics:
        msgs.append("the titles of slides " + ", ".join(f"{i} (\"{str(slides[i - 1].get('title'))[:60]}\")" for i in topics)
                    + " name a topic: write each as a full sentence that says what the slide proves")
    return msgs


def story_variety(slides: list, brief: str = "", kind: str = "", facts: list | None = None) -> list[str]:
    """What a senior partner would send back about the storyboard, slide numbers 1-based. A class, a training day and a
    family occasion are not asked for a summary, charts or a page of options: a wedding was sent back for all three."""
    from engines.forge.frame import kind_of
    kind = kind or kind_of(brief)
    story, plain = story_proof(slides, kind), OC.plain(kind)
    body = [x for x in slides if isinstance(x, dict) and x.get("archetype") not in ("cover", "agenda", "section_divider")]
    msgs = []
    if len(slides) >= 6 and not plain and kind not in OC.ASKS and not any(x.get("archetype") == "executive_summary" for x in slides[:3]):
        msgs.append("slide 2 must be the executive_summary (the answer and the 3-5 claims that prove it)")
    thin = [i for i, x in enumerate(slides, 1) if isinstance(x, dict) and x.get("archetype") not in
            ("cover", "agenda", "section_divider", "end", "closing", "next_steps")
            and len([d for d in x.get("dashes") or [] if str(d).strip()]) < 2]
    if thin and len(slides) >= 4 and not plain:
        msgs.append(f"slides {', '.join(map(str, thin))} have fewer than 2 dashes: add the supporting facts (with fact ids) "
                    "that prove each title, or merge the slide into a neighbour")
    vis = [(x.get("visual") or x.get("archetype") or "").strip().lower() for x in slides]
    arch = [x.get("archetype") for x in slides]
    for i in range(1, len(slides)):
        if vis[i] and vis[i] == vis[i - 1] and arch[i] not in ("cover", "agenda", "section_divider"):
            msgs.append(f"slides {i} and {i + 1} use the same visual ({vis[i]}); change one")
    run = 0
    for i, a in enumerate(arch, 1):
        run = run + 1 if a in SIDE_PANEL else 0
        if run == 3:
            msgs.append(f"slides {i - 2}-{i} are three chart-plus-side-panel pages in a row; make slide {i - 1} "
                        "another form (big numbers, 2x2, options vs criteria, roadmap, icon rows, exhibit + argument)")
    if plain:
        return story + msgs
    if len(body) >= 7 and len({v for v in vis if v}) < 5:
        msgs.append(f"only {len({v for v in vis if v})} different visuals in {len(slides)} slides; use at least 5")
    content = [(i, x) for i, x in enumerate(slides, 1) if isinstance(x, dict) and x.get("archetype") not in
               ("cover", "agenda", "section_divider", "executive_summary", "closing", "next_steps", "end")]
    wordy = [i for i, x in content if x.get("archetype") in TEXT_LED or
             re.search(r"text|words|bullets|icon rows|argument only", (x.get("visual") or "").lower())]
    charts = [i for i, x in content if x.get("archetype") in CHART_LED or
              re.search(r"chart|bars?\b|waterfall|bridge|football|line|column", (x.get("visual") or "").lower())]
    if len(content) >= 2 and len(wordy) > 1:            # the deck reads as the same page of words again and again
        msgs.append(f"slides {', '.join(map(str, wordy))} are pages of words; keep at most one and turn the others "
                    "into exhibits from the facts (a bar or column chart, a waterfall bridge, a benchmark)")
    figures = None if facts is None else sum(bool(re.search(r"\d", str(f.get("text") or ""))) for f in facts if isinstance(f, dict))
    if len(content) >= 2 and len(charts) * 3 < len(content) and (figures is None or figures >= 3):   # with figures to plot
        msgs.append(f"only {len(charts)} of {len(content)} content slides show a chart; at least a third must plot "
                    "the facts (bar, column, line, waterfall, benchmark)")
    if (kind == "decision" or re.search(r"\bshould (?:we|the|it|they|i)\b|\bwhether\b|\boptions?\b|\bdecide\b|\bchoose\b", brief or "", re.I)) \
            and kind not in OC.ASKS and len(body) >= 6 \
            and not any(re.search(r"option|criteria|2x2|matrix|harvey", v) for v in vis):
        msgs.append("the brief asks for a decision: add one slide that weighs the options against criteria "
                    "(options vs criteria or a 2x2 matrix)")
    return story + msgs


_AGENDA_RE = re.compile(r"(?i)\bagenda\b|\btable of contents\b|\bcontents (?:slide|page)\b")
_NO_AGENDA_RE = re.compile(r"(?i)\b(?:no|without(?: an?| the)?|skip(?:ping)?(?: the)?|drop(?: the)?|not? (?:need|want)(?: an?"
                           r"| the)?)\s+(?:[\w-]+\s+(?:or|and|nor)\s+)?(?:agenda|table of contents|contents (?:slide|page))\b")


def keep_inside(pptx: str) -> list[str]:
    """Move (and when wider or taller than the slide, shrink) every shape that reaches past the slide's edge back
    inside it, and save. A one-slide TAM/SAM/SOM deck shipped a row 1% past the right edge; the chat's end-of-turn
    check then sent the agent back to hand-edit an engine deck, and each edit became a new file (8 decks for 1)."""
    from pptx import Presentation
    prs = Presentation(pptx)
    W, H = int(prs.slide_width or 0), int(prs.slide_height or 0)
    if not W or not H:
        return []
    moved = []
    for i, slide in enumerate(prs.slides, 1):
        for sh in slide.shapes:
            x, y, w, h = sh.left, sh.top, sh.width, sh.height
            if None in (x, y, w, h):
                continue
            nx, ny, nw, nh = int(x), int(y), int(w), int(h)
            if nw > W:
                nw = W
            if nh > H:
                nh = H
            nx = min(max(nx, 0), W - nw)
            ny = min(max(ny, 0), H - nh)
            if (nx, ny, nw, nh) != (x, y, w, h):
                sh.left, sh.top, sh.width, sh.height = nx, ny, nw, nh
                moved.append(f"slide {i} {sh.name}")
    if moved:
        prs.save(pptx)
    return moved


def wants_agenda(brief: str, slides_wanted: int, insert: bool = False) -> bool:
    """An agenda after the cover: when the brief asks for one, and by default in any deck of 10 slides or more (the
    reader of a long deck needs the map). Never when slides are added to a deck the user already has."""
    if insert or _NO_AGENDA_RE.search(brief or ""):        # p3 battery: "One chart slide only, no agenda or closing
        return False                                       # slides" matched "agenda" and built an agenda page anyway
    return bool(_AGENDA_RE.search(brief or "")) and slides_wanted >= 2 or slides_wanted >= 10


def add_agenda(plan: list) -> list:
    """The agenda slide goes right after the cover; it is built from the storyline's sections, not by a model."""
    at = 1 if plan and plan[0].get("archetype") == "cover" else 0
    if len(plan) > at and plan[at].get("archetype") == "executive_summary":
        at += 1                                  # answer first, then the map of the deck
    return plan[:at] + [{"node": "0.1", "section": "", "title": "Agenda", "archetype": "agenda", "evidence": []}] + plan[at:]


def carry_answer(slides: list, thought) -> None:
    """The cover and the contents page carry the answer (the governing thought), not a question or a bare label."""
    gt = re.sub(r"\s+", " ", str(thought or "")).strip()
    if not gt:
        return
    for s in slides:
        if s.get("archetype") == "cover" and (str(s.get("title") or "").rstrip().endswith("?") or not s.get("subtitle")):
            s["subtitle"] = gt if len(gt) <= 170 else __import__("engines.forge.template_ends", fromlist=["_whole"])._whole(gt, 26)
        elif s.get("archetype") == "agenda" and str(s.get("title") or "Agenda") == "Agenda":
            from engines.forge.template_ends import _whole as _wh
            # an aside in the middle ("..., not total volume, determine supply") goes before the end does: cut at its comma, the
            # contents page read "so the cycle's timing and distribution" with nothing said of them (0.0.52)
            short = re.sub(r",\s+(?:not|rather than|instead of|unlike|as well as)\s[^,;:.]+,\s", " ", gt)
            s["title"] = _wh(short if len(gt.split()) > 24 else gt, 24)   # a whole phrase: no bracket left open, no cut mid-clause


KEEP_IN_COUNT = ("cover", "executive_summary", "closing", "next_steps", "end")


def fit_count(plan: list, n: int) -> tuple[list, list]:
    """Trim a storyline to n slides: section dividers go first (they carry no evidence), then the content slides with
    the least evidence (the later one on a tie); the cover, the executive summary and the closing slide stay.
    Returns (plan, titles cut)."""
    plan = list(plan)
    cut = []
    while len(plan) > max(1, n):
        cands = [i for i, x in enumerate(plan) if x.get("archetype") not in KEEP_IN_COUNT and not x.get("asked")]
        if not cands:
            break
        div = [i for i in cands if x_arch(plan[i]) == "section_divider"]
        i = div[-1] if div else min(cands, key=lambda k: (len(plan[k].get("evidence") or []), -k))
        cut.append(plan.pop(i).get("title") or "")
    return plan, cut


def x_arch(x) -> str:
    return (x or {}).get("archetype") or ""


def fill_agenda(slides: list, plan: list) -> list:
    """Each slide keeps its storyline section; the agenda and every section divider get the section list, and a
    divider shows its own section highlighted (the section tracker)."""
    from engines.forge.render import agenda_sections
    for s, x in zip(slides, plan):
        if isinstance(s, dict) and isinstance(x, dict):
            s.setdefault("section", x.get("section") or "")
            if x.get("section_icon"):
                s.setdefault("section_icon", x["section_icon"])
    secs = agenda_sections(slides)
    for i, s in enumerate(slides):
        if s.get("archetype") == "agenda":
            s["sections"] = secs
        elif s.get("archetype") == "section_divider" and len(secs) >= 2:
            nxt = next((t.get("section") for t in slides[i + 1:] if t.get("section")), s.get("section") or "")
            cur = next((x for x in secs if x["title"].lower() == (nxt or "").lower()), None)
            if cur:
                s.update(sections=secs, current=cur["no"], title=cur["title"])
    return slides


_OPEN_RE = re.compile(r"(?i)\b(title|cover|opening|intro(?:duction|ductory)?)\s+(slide|page)\b|\bagenda\b|"
                      r"\bstart (?:with|on) (?:a |the )?(?:title|cover)\b")
_CLOSE_RE = re.compile(r"(?i)\b(closing|ending|end|final|last|conclusion|concluding|summary|thank[- ]you|q&a)\s+"
                       r"(slide|page)\b|\bnext steps\b|\b(?:close|end|finish|conclude|wrap up) (?:with|on)\b|"
                       r"\bcall to action\b")


_NO_OPEN_RE = re.compile(r"(?i)\b(?:no|without(?: a| an| the)?|skip(?:ping)?(?: the)?|drop(?: the)?)\s+"
                         r"(?:title|cover|opening|intro(?:duction)?|agenda)(?:\s+(?:slide|page))?\b")
_NO_CLOSE_RE = re.compile(r"(?i)\b(?:no|without(?: a| an| the)?|skip(?:ping)?(?: the)?|drop(?: the)?)\s+"
                          r"(?:closing|ending|final|summary|thank[- ]you|next steps?)(?:\s+(?:slide|page))?\b")


def bookends(brief: str) -> dict:
    """Opening and closing slides the brief asks for. When asked for, they must be in the deck (P16). "No cover
    slide" asks for none (a live two-slide build got a cover because "cover slide" matched)."""
    b = brief or ""
    named = OC.ending(b)                                  # "End with a toast" names the last slide: no next steps after it
    return {"opening": bool(_OPEN_RE.search(b)) and not _NO_OPEN_RE.search(b),
            "closing": bool(_CLOSE_RE.search(b)) and not _NO_CLOSE_RE.search(b) and not named,
            **({"ending": named} if named else {})}


_OUTLINE_RE = re.compile(r"(?im)^[ \t]*(?:[-*][ \t]*)?slide[ \t]+(\d{1,2})[ \t]*[-\u2013\u2014:.)][ \t]*(.+)$")
_TOPICS_RE = re.compile(r"(?i)\b(\d{1,2})[- ]slides?\b[^:\n]{0,240}:\s*([^\n]+)")


def asked_outline(brief: str, n: int) -> list[str]:
    """The topic of each slide when the request names them all: "Slide 1 - Market size: ..." lines, or "a 5-slide
    deck on X: market size, competitors, pain points, business model, and a rollout". [] when it names fewer or more
    than n. p3 battery: a 5-slide deck asked for those five topics came back as a cover, an executive summary and
    three of them; the reply still listed all five."""
    req = (brief or "").split("\n--- ", 1)[0]
    from engines.forge import slide_by_slide as SBS       # titles, tables and charts named slide by slide, in any language
    said = SBS.read(brief)
    if len(said) == n:
        return [SBS.topic(x) for x in said]
    items: dict[int, str] = {}
    for m in _OUTLINE_RE.finditer(req):
        items.setdefault(int(m.group(1)), m.group(2))
    if items and sorted(items) == list(range(1, len(items) + 1)) and len(items) == n:
        return [re.split(r":\s|(?<=[a-z0-9)])\.\s", items[k], 1)[0].strip()[:140] for k in sorted(items)]
    m = _TOPICS_RE.search(req)
    if m and int(m.group(1)) == n:
        head = re.split(r"(?<=[a-z0-9)])\.\s", m.group(2), 1)[0]
        parts = [p.strip(" ,.;") for p in re.split(r",\s*(?:and\s+)?|;\s*|\s+and\s+(?=an?\s|the\s|\w+\s*$)", head)]
        parts = [p for p in parts if p]
        if len(parts) == n:
            return [p[:140] for p in parts]
    from engines.forge.plan_b import topics               # numbered lines, or "storyline: cover; executive summary; ..."
    named = topics(req)
    return [t[:140] for t in named] if len(named) == n else []


_NEXT_ASKED = re.compile(r"(?i)\bnext steps?\b|\bcall to action\b")


def no_cover(brief: str) -> bool:
    """The brief says there is no cover ("No cover slide", "without a title page"); a silent brief keeps the cover."""
    return bool(_NO_OPEN_RE.search(brief or ""))


def _enforce_bookends(plan: list, ends: dict) -> list:
    plan = list(plan)
    if ends["opening"] and (not plan or plan[0].get("archetype") != "cover"):
        plan.insert(0, {"node": "0", "section": "", "title": plan[0].get("title", "") if plan else "", "archetype": "cover",
                        "evidence": [], "needs": "cover: deck title, subtitle, date"})
    if ends.get("ending") and len(plan) > 1 and not plan[-1].get("asked"):
        plan[-1] = dict(plan[-1], asked="the ending the request names")      # the count never costs the deck its ending
    if ends["closing"] and (not plan or plan[-1].get("archetype") not in ("closing", "end")):
        last = plan[-1] if plan else {}
        if last.get("asked") == "closing takeaway":
            plan[-1] = dict(last, archetype="closing")            # an explainer closes on its takeaway, not on next steps
        elif re.search(r"(?i)next|act|recommend|priorit|plan|should|must|now", last.get("title", "")):
            plan[-1] = dict(last, archetype="closing")            # the last slide already is the call to action
        else:
            plan.append({"node": "9.9", "section": "Next steps", "title": "Next steps", "archetype": "closing",
                         "evidence": [], "needs": "closing: the next steps the argument implies"})
    return plan


def _planning_extra(model: str, story: bool = False) -> dict:
    """JSON planning calls on a Claude model run at low reasoning effort: a hidden-thinking Sonnet spent 24,000 tokens and
    250 s per storyline attempt with no content (ferrari11a, 8 Dec 2026). MH_FORGE_EFFORT overrides; "" sends none."""
    extra = {"response_format": {"type": "json_object"}}
    eff = os.environ.get("MH_FORGE_EFFORT", "medium" if story else "low")
    if eff and str(model).lower().startswith(("claude", "anthropic")):
        extra["reasoning_effort"] = eff
    return extra


def _call(client, model, system, user, task_id, max_tokens=12000, as_said=False) -> dict:
    """One JSON answer. How long it may take is by what the call is for (timeline.CALL_CAPS). as_said: an answer that is no plan of slides, whose
    fields are never put into a slide's shape (shape.py made a list of one that is called "values")."""
    user += f"\n<run id=\"{uuid.uuid4().hex[:8]}\"/>"
    r = client.chat(model=model, messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                    max_tokens=max_tokens, temperature=0.2, task_id=task_id, role="worker",
                    extra=_planning_extra(model, "-story" in task_id or task_id.endswith("deepq")))
    ch = r["choices"][0]
    txt = ch["message"].get("content") or ""
    if "{" not in txt:                  # a reasoning model can spend the whole budget thinking: say so, never "{}"
        raise RuntimeError(f"{model} returned no JSON (finish_reason {ch.get('finish_reason')!r}, "
                           f"{len(txt)} chars of content)")
    return loads_lenient(txt[txt.find("{"): txt.rfind("}") + 1]) if as_said else read_json(txt)


class Mended(dict):
    """An answer that could only be read by dropping what was broken in it: something may be missing."""


def read_json(txt: str) -> dict:
    cut = txt[txt.find("{"): txt.rfind("}") + 1]
    got = _settled(loads_lenient(cut))
    try:
        json.loads(cut)
    except ValueError:
        return Mended(got) if isinstance(got, dict) else got
    return got


def plan_slides(story) -> list:
    return [x for x in story.get("slides") or [] if isinstance(x, dict)] if isinstance(story, dict) else []


def whole_plan(ask, tries: list, wanted: int) -> dict:
    """The storyline from the first of `tries` that gives one. `ask(how, budget)`. A plan that broke off and came back short of the count
    asked for is asked for again, with more room; the fullest is kept. Four slides of a six slide deck were made from one (25 Dec 2026)."""
    best: dict = {}
    while tries:
        how, budget = tries.pop(0)
        story = ask(how, budget)
        if story is None:
            continue
        n = len(plan_slides(story))
        if n > len(plan_slides(best)) or not best:
            best = story
        if n and (n >= wanted or not isinstance(story, Mended)):
            break
    return best


_wait = time.sleep                     # tests make the outage waits instant


def _model_down(e: BaseException) -> bool:
    """A failed call worth waiting out: the model service is down, overloaded or unreachable (5xx, a dropped line, a
    429), not an answer it gave that could not be used. A call the build's own deadline already cut twice is not one:
    that model is slow, not down."""
    from engines.forge import timeline as _TL
    return _TL.model_down(e)


def _through_outage(fn, what: str, until: float | None = None):
    """fn() again while the model service is down, until `until` (time.time()). The client already retries a few
    times; a gateway outage that outlasts those retries failed the whole deck at the storyline, the one step a deck
    cannot be built without (0.0.32 audit, S4). Waits 10, 20, 40, then 60 s; MH_STORY_OUTAGE_S sets the default
    wait (300 s). Inside build() every model stage gets this wait from the guard (timeline.GuardedClient); this is
    for a caller with a plain client."""
    if until is None:
        until = time.time() + float(os.environ.get("MH_STORY_OUTAGE_S") or 300)
    n = 0
    while True:
        try:
            return fn()
        except Exception as e:  # noqa: BLE001 - only an outage is waited out; anything else is raised as it was
            if not _model_down(e):
                raise
            n += 1
            pause = min(60.0, 10.0 * 2 ** (n - 1))
            if time.time() + pause > until:
                raise
            _stage(f"{what}: the model service is not answering, trying again in {int(pause)} s")
            _wait(pause)


# The rounds after the first draw, in the order the build runs them. Each kept round holds the whole deck state, so a
# resumed build loads the newest one and skips every step up to it (build(), save_state / load_state).
_STATE_PHASES = {"drawn": 0, "repair": 0, "layout": 1, "review": 2, "quality": 3, "trace": 4, "closeout": 5,
                 "blockers": 6}
_END = 10 ** 6                                           # "review:end": after the last review round


def _state_rank(step: str) -> tuple[int, int] | None:
    """Where a kept round sits in the build: (phase, round), or None for a step that is not a round."""
    head, _, k = str(step).partition(":")
    if head not in _STATE_PHASES:
        return None
    return _STATE_PHASES[head], (0 if not k else _END if k == "end" else int(k) if k.isdigit() else -1)


def _state_file(step: str) -> str:
    return re.sub(r"[^\w.-]+", "_", f"state-{step}")


def _close_open(t: str) -> str:
    """A reply cut off at the output cap: drop the unfinished tail after the last complete item and close what is still open
    (ferrari11b and ferrari12 lost a whole build to a storyline cut inside its last slide)."""
    stack, in_str, esc, last_ok = [], False, False, 0
    for i, ch in enumerate(t):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "{[":
            stack.append("}" if ch == "{" else "]")
        elif ch in "}]":
            if stack:
                stack.pop()
            last_ok = i + 1
            if not stack:
                break
    if not stack:
        return t
    head = t[:last_ok] if last_ok else t
    # recompute the stack for the kept head
    st2, in_s, es = [], False, False
    for ch in head:
        if in_s:
            if es:
                es = False
            elif ch == "\\":
                es = True
            elif ch == '"':
                in_s = False
            continue
        if ch == '"':
            in_s = True
        elif ch in "{[":
            st2.append("}" if ch == "{" else "]")
        elif ch in "}]" and st2:
            st2.pop()
    return re.sub(r",\s*$", "", head.rstrip()) + "".join(reversed(st2))


def loads_lenient(txt: str):
    """json.loads that mends what models actually get wrong in long JSON: a missing comma between items, a trailing comma,
    an unclosed bracket at the end. Sonnet's 12 KB storyline had one missing comma and the whole build stopped (8 Dec
    2026). Raises the original error when nothing mends it."""
    try:
        return json.loads(txt)
    except ValueError as first:
        t = re.sub(r",\s*([}\]])", r"\1", txt)
        for _ in range(60):
            try:
                return json.loads(t)
            except json.JSONDecodeError as e:
                if e.msg.startswith("Expecting ',' delimiter") and 0 < e.pos <= len(t):
                    t = t[:e.pos] + "," + t[e.pos:]
                    continue
                break
        closed = _close_open(t)
        if closed != t:
            try:
                return json.loads(closed)
            except ValueError:
                pass
        raise first


ID_LISTS = ("prov", "title_prov", "evidence", "from", "highlight_categories", "highlight_rows")


def _settled(x):
    """A model's reply as every later step expects it: each field in its shape (shape.py), ids flat."""
    from engines.forge.shape import settle
    return _flat_ids(settle(x))


def _flat_ids(x):
    """Lists of ids or names come back nested from some models ([["F1"], "F2"]): flatten them, keep scalars only, so
    every later set() or 'in' test works (a nested list crashed a GLM-written build with 'unhashable type: list')."""
    if isinstance(x, dict):
        out = {}
        for k, v in x.items():
            if k in ID_LISTS and isinstance(v, list):
                flat, stack = [], list(v)
                while stack:
                    e = stack.pop(0)
                    if isinstance(e, list):
                        stack[:0] = e
                    elif isinstance(e, (str, int, float)) and not isinstance(e, bool):
                        flat.append(e)
                out[k] = flat
            else:
                out[k] = _flat_ids(v)
        return out
    if isinstance(x, list):
        return [_flat_ids(e) for e in x]
    return x


def _user_words() -> str | None:
    """What the user themselves typed, when the harness says where it is (MH_USER_WORDS_FILE); None when unknown."""
    f = os.environ.get("MH_USER_WORDS_FILE")
    if not f:
        return None
    try:
        return Path(f).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _in_sources(line: str, pool: str) -> bool:
    """Every material number of the line is a number in the pool (a user file, an OCR page, a fetched passage or the
    user's own words), in any formatting the research library accepts."""
    from engines.research.library import parse_numbers, same_number
    want = [n for n in parse_numbers(line, keep_years=False)
            if n.unit or n.scale != 1.0 or n.decimals or abs(n.value) >= 100]
    if not want:
        return True
    have = _pool_numbers(pool)
    return all(any(same_number(w, h) for h in have) for w in want)


_POOL_CACHE: dict = {}


def _pool_numbers(pool: str) -> list:
    """The pool's numbers, parsed once per pool (a research pool runs to megabytes and is asked once per line)."""
    from engines.research.library import parse_numbers
    k = (len(pool), hash(pool))
    if k not in _POOL_CACHE:
        _POOL_CACHE.clear()
        _POOL_CACHE[k] = parse_numbers(pool, keep_years=True)
    return _POOL_CACHE[k]


UNSOURCED_TAG = " [unsourced: not in the user's files or words; do not state it as fact, leave a [GAP] or label it an assumption]"
CITED_TAG = (" [from research the agent read this session, or stated as an assumption: keep each figure with its source, "
             "and label an assumption or a conversion as one on the slide]")
_ASSUMED = re.compile(r"(?i)\b(assum(?:ed|ption|ptions|e|es|ing)|illustrative|hypothetical|scenario|base case)\b")


def _research_text(max_pages: int = 300, max_chars: int = 4_000_000) -> str:
    """The pages the agent and the engines read in recent research (the app's shared research cache, the last
    MH_FACTS_RESEARCH_HOURS hours, 12 by default): a figure the agent found there is sourced, not invented. A live run
    (10 Dec 2026) sized Europe's EV charging TAM from a page it had read ($58.4bn by 2030), the brief's line was
    tagged unsourced, and the review rounds turned every figure on the slide into a gap. MH_FACTS_RESEARCH=0 off."""
    # 0 stops the slides engine counting recently researched pages as sources for the brief's figures
    if os.environ.get("MH_FACTS_RESEARCH", "1") == "0":
        return ""
    try:
        import time
        from engines.research import cache as _RC
        hours = float(os.environ.get("MH_FACTS_RESEARCH_HOURS", "12") or 12)
        cut = time.time() - hours * 3600
        files = sorted((_RC.folder() / "page").glob("*.json"), key=lambda q: q.stat().st_mtime, reverse=True)
        out, n = [], 0
        for q in files[:max_pages]:
            if q.stat().st_mtime < cut:
                break
            try:
                v = json.loads(q.read_text(encoding="utf-8")).get("v")
            except (OSError, ValueError):
                continue
            t = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
            out.append(t)
            n += len(t)
            if n > max_chars:
                break
        return "\n".join(out)
    except Exception:  # noqa: BLE001 - no cache: the user's files and words stay the only sources
        return ""


def _partly_sourced(line: str, pool: str) -> bool:
    """At least half the material numbers of the line are in the pool (a researched figure with its conversion or a
    share of it beside it)."""
    from engines.research.library import parse_numbers, same_number
    want = [n for n in parse_numbers(line, keep_years=False)
            if n.unit or n.scale != 1.0 or n.decimals or abs(n.value) >= 100]
    if not want:
        return False
    have = _pool_numbers(pool)
    hit = sum(1 for w in want if any(same_number(w, h) for h in have))
    return hit >= 1 and 2 * hit >= len(want)             # one real figure beside two invented ones stays unsourced


def _tag(f: dict, line: str, pool: str, research: str) -> None:
    """A brief line not found in the user's files or words: sourced by research or stated as an assumption (kept,
    to be shown with its source or label), else the agent's own assertion (kept out of every trusted set)."""
    if research and _in_sources(line, research):
        f["agent_cited"] = True
        f["text"] = line + CITED_TAG
    elif (research and _partly_sourced(line, research)) or _ASSUMED.search(line):
        f["agent_cited"] = True
        f["text"] = line + CITED_TAG
    else:
        f["agent_asserted"] = True
        f["text"] = line + UNSOURCED_TAG


from engines.forge.frame import _LABELS as _LABELLED  # noqa: E402 - the lines the app puts round the user's words


def told_facts(text: str, head: bool = True) -> list[str]:
    """The facts a request tells, each on its own: a line of a list whether or not it holds a number, and the sentences of a
    paragraph (one paragraph was one fact, so every slide cited F1 and new proof could be neither planned nor checked).
    Not the asking itself, the line of settled answers, or a heading. head: the request has no Facts heading of its own."""
    out: list[str] = []
    for raw in str(text or "").splitlines():
        line = _LABELLED.sub("", raw).strip().lstrip("-*• ").strip()
        if not line or line.startswith("Brief: ") or line.startswith("#") and not re.search(r"\d", line):
            continue
        listed = bool(re.match(r"\s*(?:[-*•]|\d{1,2}[.)])\s", raw))
        if listed or not head:
            if re.search(r"\d", line) or listed and len(line.split()) >= 3 and not line.endswith(":"):
                out.append(line)
            continue
        plain = OC.sentences(line)
        said = set(OC.said(line)) if len(plain) > 1 else set()
        for s in plain:
            if OC.asks_ending(s):                          # the ask it ends on ("another $6m by June 2027") is given too
                s = OC.ending_fact(s)
            if s and (re.search(r"\d", s) or s in said) and not OC.only_length(s):
                out.append(s)
    return list(dict.fromkeys(out))                        # the user's words and the agent's request often say the same


MAX_NAMED_ROWS = 60        # of one table; a longer one keeps its bare rows, under a line that names the columns


def _named_cells(lines: list[str]) -> list[str]:
    """The rows of an attached table with each cell under its column's name: "| SR-01 | 580 | 690 | 74 | Visited |" alone told the
    writer nothing, and a deck called 870 the lowest rent of a list that held 650 (24 December 2026)."""
    def cells(x):
        return [c.strip() for c in x.strip().strip("|").split("|")]
    out, i = [], 0
    while i < len(lines):
        head = lines[i]
        if not (head.strip().startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s:|-]+\|$", lines[i + 1].strip())):
            out.append(head)
            i += 1
            continue
        names, rows, i = cells(head), [], i + 2
        while i < len(lines) and lines[i].strip().startswith("|"):
            rows.append(lines[i])
            i += 1
        if not any(re.search(r"[^\W\d_]", n) for n in names):       # no names to give
            out += [head, *rows]
        elif len(rows) > MAX_NAMED_ROWS:
            out += [f"{len(rows)} rows with the columns: " + " | ".join(names), *rows]
        else:
            for r in rows:
                cs = cells(r)
                out.append("; ".join(f"{n}: {c}" if n else c for n, c in zip(names, cs) if c) if len(cs) == len(names) else r)
    return out


def facts_from_brief(text: str, user_words: str | None = None) -> list[dict]:
    """Every '- <what> = <value> (...)' line under a Facts heading becomes F1..Fn; without one, what the request tells
    (told_facts); then the numeric lines of the attached files.
    A numeric line the request part of the brief adds (before the first attached "--- file ---") must be found in an
    attached file or in the user's own words; otherwise it is the agent's own assertion: tagged agent_asserted and kept
    out of every trusted set (an invented peer multiple is not a fact). When neither files nor the user's words are
    known, nothing can be judged and the lines stay as they were."""
    facts = []
    head, sep, tail = text.partition("\n--- ")
    files_text = (sep + tail) if sep else ""
    words = user_words if user_words is not None else _user_words()
    known = bool(files_text) or words is not None
    pool = files_text + "\n" + (words or "")
    research = _research_text() if known else ""
    part = re.split(r"(?im)^\W*facts\W*$", text)
    body = part[1] if len(part) > 1 else text
    told, rest = body.split("\n--- ", 1)[0], "\n--- ".join([""] + body.split("\n--- ", 1)[1:])
    lines = [(x, True) for x in told_facts(told, head=len(part) == 1)] + [
        (x.strip().lstrip("-*• ").strip(), False) for x in _named_cells(rest.splitlines()) if re.search(r"\d", x)]
    for line, of_request in lines:
        if not line or re.fullmatch(r"\d+ rows x \d+ columns", line):      # the reader's own note on a table
            continue
        f = {"id": f"F{len(facts) + 1}", "text": line}
        if known and of_request and not _in_sources(line, pool):
            _tag(f, line, pool, research)
        elif of_request and words is not None and " ".join(line.split()).lower() not in " ".join(words.split()).lower():
            f["agent_said"] = True                       # the assistant's own words about the job: no source of anything
        facts.append(f)
    if len(part) > 1:                                    # the ask above the Facts heading states figures too: "set the
        for line in part[0].splitlines():                # price guide at $1.1B to $1.3B" failed P13 on every slide
            line = line.strip().lstrip("-*• ").strip()   # that quoted it, and the writer drifted to other ranges
            if (not line or line.startswith("#") or not re.search(r"\d", line)
                    or re.match(r"(?i)(format|length|audience|density|deadline|date)\b", line)
                    or re.search(r"(?i)\b\d+[\s-]+(?:slides?|pages?)\b", line)):
                continue
            if any(line == x["text"] for x in facts):
                continue
            f = {"id": f"F{len(facts) + 1}", "text": line, "kind": "request"}
            if known and not _in_sources(line, pool):
                _tag(f, line, pool, research)
            facts.append(f)
    return facts


_DECLARED = re.compile(r"\(\s*(?:[^()]*?,\s*)?(?:US)?\$\s?(M|m|mn|MM|million|millions|B|bn|billion|billions)\s*\)|"
                       r"\bin\s+\$\s?(millions|billions|m|bn)\b|\(\s*\$\s?(millions|billions)\s*\)")


def fact_numbers(text: str) -> list:
    """A fact's numbers, a bare figure read in the unit the fact declares: "Valuation by method (equity value, $M):
    trading comparables 1,050 to 1,240" gives $1,050M, so a slide's "$1.05B" matches it. Years stay bare."""
    nums = _numbers(text, None)
    m = _DECLARED.search(text or "")
    if not m:
        return nums
    u = (m.group(1) or m.group(2) or m.group(3) or "").lower()
    unit = "b" if u.startswith("b") else "m"
    out = []
    for raw, v, uu in nums:
        if not uu and not re.fullmatch(r"(?:19|20)\d\d", raw.strip("+-")) and "%" not in raw:
            out.append((("-" if raw.startswith("-") else "") + f"${raw.lstrip('+-')}{unit.upper()}", v, unit))
        else:
            out.append((raw, v, uu))
    return out


def _fact_values(facts, ids, ignore) -> list[tuple[float, str]]:
    return [(abs(v), u) for f in facts if f["id"] in ids and not f.get("agent_asserted")
            for _, v, u in fact_numbers(f["text"])]


def _same_number(raw: str, v: float, u: str, fv: float, fu: str) -> bool:
    """Is the quoted number (raw, v, unit u) the fact's value (fv, fu)? Within 0.6% or the rounding of the decimals
    shown ($7m matches $7.2m, never $45m), and only through same-unit scalings ($7.2m = 7,200,000; never $7.2bn)."""
    v = abs(v)
    m = re.search(r"\.(\d+)", raw)
    half = 0.5 * 10 ** -(len(m.group(1)) if m else 0) + 1e-9   # a figure shown with d decimals is rounded to d
    # (the epsilon: 3.6 - 3.55 is 0.0500000000000003 in floating point, and 3.6x was refused for 7.1 / 2)
    pct = ("%", "pp")
    if (u in pct) != (fu in pct):
        if u and fu:                                          # a percentage is never a $ amount or a multiple
            return False
        if u in pct:                                          # 35% against a fact written 0.35
            return abs(v / 100 - fv) <= max(0.006 * fv, half / 100)
        return abs(v - fv / 100) <= max(0.006 * fv / 100, half)
    ok = lambda a, b, tol: abs(a - b) <= max(0.006 * abs(b), tol)  # noqa: E731
    s, fs = _RANGE_SCALE.get(u, 1), _RANGE_SCALE.get(fu, 1)
    if (u == fu or not u or not fu) and ok(v, fv, half):        # the same figure as written
        return True
    return ok(v * s, fv * fs, half * s)                         # the same amount in another scale


@a_check(dict)
def number_checks(slides, facts, rules) -> dict[int, list[str]]:
    """Pre-render: every number in a text element must be one of the cited facts' values (P13 honesty)."""
    ignore = re.compile(rules["pptx"]["provenance"]["ignore_numbers"])
    out: dict[int, list[str]] = {}

    def check(n, where, text, prov):
        if not text or "[GAP" in text:
            return
        nums = _numbers(text, ignore)
        if not nums:
            return
        if not prov:
            out.setdefault(n, []).append(f"{where}: numbers {', '.join(r for r, _, _ in nums)} have no fact id in prov")
            return
        vals = _fact_values(facts, set(prov), ignore)
        bad = [raw for raw, v, u in nums if not any(_same_number(raw, v, u, fv, fu) for fv, fu in vals)]
        if bad:
            out.setdefault(n, []).append(f"{where}: {', '.join(bad)} not found in cited facts {', '.join(prov)}; "
                                         "use the fact's value or a [GAP] marker")
    def walk(n, node, where, prov=None):
        if isinstance(node, dict):
            p = node.get("prov") or prov
            for k in ("text", "lead", "label"):
                if isinstance(node.get(k), str):
                    check(n, where, node[k], p)
            for k, v in node.items():
                if k in ("chart", "charts", "table", "prov", "text", "lead", "label", "source", "footnotes", "notes",
                         "title", "title_prov", "exhibit", "heat"):
                    continue
                walk(n, v, where + "." + k, p)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                if isinstance(v, str):
                    check(n, where, v, prov)
                else:
                    walk(n, v, f"{where}[{i}]", prov)
    for n, s in enumerate(slides, 1):
        check(n, "title", s.get("title"), s.get("title_prov"))
        walk(n, s, "slide")
    return out


_AP_SKIP = {"notes", "source", "footnotes", "prov", "title_prov", "id", "node", "archetype", "section", "section_icon",
            "tags", "layout", "look", "icon", "kind", "type", "unit", "date", "owner", "timing", "calcs", "calc", "_qa",
            "_viz", "alternatives", "style", "color", "colour", "align", "form", "options", "emphasis", "values",
            "highlight_rows", "italic_rows", "size", "title", "subtitle", "evidence", "fixed", "tracker", "section_no",
           "topic", "impacts_label"}


_AP_STOP = {"the", "and", "for", "with", "from", "that", "this", "was", "were", "are", "its", "into", "over", "than",
            "per", "year", "yea", "has", "had", "have", "will", "can", "not", "but", "all", "one", "two", "three", "who",
            "which", "what", "when", "our", "their", "they", "them", "about", "after", "before", "more", "less", "most",
            "each", "only", "also", "out", "now", "new", "total", "between", "against", "while", "since", "end"}


def auto_prov(slides, facts, rules) -> list[str]:
    """Pre-render, deterministic: a number in a text element whose prov does not cover it, held by exactly one fact
    (and only figures with a unit or a decimal, never a bare count), gets that fact's id added to the element's prov.
    The writer was told "31% is in F2: add F2" and rewrote the line instead (live bank build); citing the one fact
    that states the figure is mechanical, so code does it. Two facts holding the figure stay for the writer."""
    ignore = re.compile(rules["pptx"]["provenance"]["ignore_numbers"])
    usable = [f for f in facts if not f.get("agent_asserted") and isinstance(f.get("text"), str)]
    once = {}                                            # the user's words and the agent's request often hold the same
    for f in usable:                                     # paragraph: one fact written twice is one source, not two
        once.setdefault(re.sub(r"\W+", " ", f["text"]).strip().lower(), f)
    fnums = [(f["id"], fact_numbers(f["text"])) for f in once.values()]
    done: list[str] = []

    ftext = {f["id"]: f["text"] for f in usable}

    def words(t: str) -> set[str]:
        return {w.rstrip("s") for w in re.findall(r"[a-z][a-z-]{2,}", str(t).lower())} - _AP_STOP

    def holders(raw, v, u, ctx_words):
        # the same number in a fact about something else is no source: "$1.1B" (the price guide) is also the wealth
        # platform's net flows; a fact is a holder only when it shares a word with what the page says around it
        return sorted({fid for fid, ns in fnums if any(_same_number(raw, v, u, fv, fu) for _, fv, fu in ns)
                       and words(ftext[fid]) & ctx_words})

    def fix(n, where, text, prov, ctx="") -> list[str]:
        if not isinstance(text, str) or "[GAP" in text:
            return []
        nums = _numbers(text, ignore)
        if not nums:
            return []
        vals = _fact_values(facts, set(prov or []), ignore)
        add = []
        for raw, v, u in nums:
            if any(_same_number(raw, v, u, fv, fu) for fv, fu in vals):
                continue
            if not (u or "." in raw):                    # "3 plants" could be anything; "31%" or "$4.2B" is a figure
                continue
            ids = holders(raw, v, u, words(f"{text} {ctx}"))
            if len(ids) == 1 and ids[0] not in add and ids[0] not in (prov or []):
                add.append(ids[0])
                done.append(f"slide {n} {where}: {raw} cited to {ids[0]}")
        return add

    def texts_of(node) -> list[tuple[str, str]]:        # (text, what names it) the renderer tracks under this prov
        own = " ".join(str(node.get(k)) for k in ("label", "heading", "name", "lead") if isinstance(node.get(k), str))
        out_ = []
        for k, v in node.items():
            if k in _AP_SKIP:
                continue
            if isinstance(v, str):
                out_.append((v, own))
            elif isinstance(v, list) and k == "rows" and any(isinstance(r, list) for r in v):   # a table's cells,
                heads = [str(c.get("text") if isinstance(c, dict) else c) for c in node.get("columns") or []]
                for r in v:                                                    # named by their row and column
                    cells = [str(c.get("lead") or c.get("text") or "") if isinstance(c, dict) else str(c)
                             for c in (r if isinstance(r, list) else [r])]
                    for ci, c in enumerate(cells):
                        out_.append((c, " ".join(cells[:1] + heads[ci:ci + 1])))
            elif isinstance(v, list):
                out_ += [(x, own) for x in v if isinstance(x, str)]
        return out_

    def walk(n, node, where, prov=None, top=False):
        if isinstance(node, dict):
            own = node.get("prov") if isinstance(node.get("prov"), list) else None
            p = own or prov
            add: list[str] = []
            for t_, ctx_ in ([] if top else texts_of(node)):
                add += [x for x in fix(n, where, t_, list(p or []) + add, ctx_) if x not in add]
            if add:
                node["prov"] = list(p or []) + add
                p = node["prov"]
            for k, v in node.items():
                if k in _AP_SKIP or k == "rows" and any(isinstance(r, list) for r in v or []):
                    continue
                walk(n, v, where + "." + k, p)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                if not isinstance(v, str):               # a bare string is read with the dict that holds the list
                    walk(n, v, f"{where}[{i}]", prov)
    for n, s in enumerate(slides, 1):
        if not isinstance(s, dict):
            continue
        tp = s.get("title_prov") if isinstance(s.get("title_prov"), list) else []
        add = fix(n, "title", s.get("title"), tp, str(s.get("subtitle") or ""))
        if add:
            s["title_prov"] = tp + add
        walk(n, s, "slide", top=True)
    return done


UNIT_HINT = re.compile(r"\(([^)]*)\)|%|\bLQ\b|thousand|million|billion|\$", re.I)


_SKIP_KEYS = {"title", "subtitle", "source", "notes", "footnotes", "prov", "title_prov", "id", "node", "archetype",
              "section", "tags", "layout", "look", "chart", "visual", "icon", "date", "owner", "timing", "columns",
              "calcs", "calc", "section_icon", "table", "rows", "options"}


def _lines(v, out: list) -> list:
    """Every substantive line of a slide's content (bullets, leads, cards, cells, callouts, takeaways)."""
    if isinstance(v, str):
        if len(re.sub(r"\*\*", "", v).split()) >= 5:
            out.append(v)
    elif isinstance(v, list):
        for x in v:
            _lines(x, out)
    elif isinstance(v, dict):
        for k, x in v.items():
            if k not in _SKIP_KEYS:
                _lines(x, out)
    return out


def _today():
    import datetime as _dt
    v = os.environ.get("MH_TODAY")                       # tests pin the date
    return _dt.date.fromisoformat(v) if v else _dt.date.today()


def _user_prefs() -> str:
    """The user's standing preferences, learned by the harness from their feedback (meshpool_harness.learn)."""
    try:
        from meshpool_harness import learn as LRN
        p = LRN.preferences()
        return "\n\n" + p if p else ""
    except Exception:  # noqa: BLE001 - installed without the harness: no preferences
        return ""


def today_line() -> str:
    d = _today()
    return (f"- Today is {d.day} {d:%B %Y}. The cover date is {d:%B %Y} (or the meeting date the brief gives); every date "
            f"in a plan, roadmap or next step is after today, and only a date the brief or the facts give.")


_MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov",
                                       "dec"), 1)}
_WHEN = re.compile(r"(?i)\b(?:(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?|(q[1-4])|(h[12]))\s+"
                   r"((?:19|20)\d\d)\b")
_PLANS = ("closing", "next_steps", "gantt", "gantt_plan")
_PLAN_SAID = re.compile(r"(?i)\b(?:plans?|planned|roadmap|roll-?out|next|schedule[ds]?|will|launch(?:es)?|start(?:s|ing)?|from now|"
                        r"deadlines?|milestones?|by (?:q[1-4]|20\d\d))\b")


@a_check(dict)
def date_checks(slides, today=None) -> dict[int, list[str]]:
    """A plan never schedules work in the past: a month, quarter or half that ended before today goes back."""
    today = today or _today()
    now = today.year * 12 + today.month
    out: dict[int, list[str]] = {}
    for i, s in enumerate(slides, 1):
        if not isinstance(s, dict):
            continue
        looks_back = bool(s.get("recalls"))                 # a closing that recalls: "Cairo, March 2025" is what happened
        planned = s.get("archetype") in _PLANS and not looks_back or any(
            isinstance(p, dict) and p.get("type") in ("timeline", "process", "gantt") for p in s.get("parts") or [])
        if not planned:
            continue
        def ends(m):
            y = int(m.group(4))
            return (y * 12 + _MONTHS[m.group(1).lower()[:3]] if m.group(1) else
                    y * 12 + 3 * int(m.group(2)[1]) if m.group(2) else y * 12 + 6 * int(m.group(3)[1]))
        lines = _lines(s, []) + [str(x) for x in _strs(s)]
        dated = [ends(m) for line in lines for m in _WHEN.finditer(line)]
        if s.get("archetype") not in _PLANS and dated and max(dated) < now and not _PLAN_SAID.search(
                f"{s.get('title') or ''} {s.get('section') or ''} {s.get('subtitle') or ''}"):
            continue                                       # a timeline that ends before today is history, not a plan
        for line in lines:
            for m in _WHEN.finditer(line):
                if ends(m) < now:
                    out.setdefault(i, []).append(f"\"{m.group(0)}\" is in the past (today is {today:%B %Y}): "
                                                 "every date in the plan comes after today")
        steps = [st for st in s.get("steps") or [] if isinstance(st, dict)]   # the steps run in date order: a
        firsts = []                                        # step bar reading Dec, 29 Jan, 26 Feb, Jan looks wrong
        for st in steps:
            m = _WHEN.search(str(st.get("timing") or ""))
            if m:
                y = int(m.group(4))
                firsts.append(y * 12 + (_MONTHS[m.group(1).lower()[:3]] if m.group(1) else
                                        3 * int(m.group(2)[1]) - 2 if m.group(2) else 6 * int(m.group(3)[1]) - 5))
            else:
                firsts.append(None)
        known = [f for f in firsts if f is not None]
        if len(known) >= 3 and any(b < a for a, b in zip(known, known[1:])):
            out.setdefault(i, []).append("the steps are not in date order: put them in the order they start (a "
                                         "recurring review goes last, timed from its first occurrence)")
    for k in out:
        out[k] = list(dict.fromkeys(out[k]))
    return out


def _strs(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from _strs(x)
    elif isinstance(v, list):
        for x in v:
            yield from _strs(x)


def drop_repeats(slides) -> int:
    """The writer's last word on repetition: a bullet that repeats an earlier slide, or a line already on its own
    slide, is removed when its list keeps another item (leads, titles and table cells are never touched). Returns
    the number removed."""
    from engines.forge.render import repeats
    seen: list[str] = []
    dropped = 0

    def plain(x):
        return (x.get("text") if isinstance(x, dict) else x) if isinstance(x, (str, dict)) else None

    def walk(v, mine):
        nonlocal dropped
        if isinstance(v, dict):
            for k, x in v.items():
                if k in _SKIP_KEYS:
                    continue
                if k == "bullets" and isinstance(x, list):
                    keep = []
                    for b in x:
                        tx = plain(b)
                        long_ = isinstance(tx, str) and len(tx.replace("**", "").split()) >= 5
                        if long_ and any(repeats(tx, o, 0.8) for o in seen + mine):
                            continue
                        keep.append(b)
                        if long_:
                            mine.append(tx)
                    if not keep and x and not (v.get("text") or v.get("lead")):   # a list that carries the block
                        keep = [x[0]]                                               # keeps its first item
                    dropped += len(x) - len(keep)
                    v[k] = keep
                else:
                    walk(x, mine)
        elif isinstance(v, list):
            for x in v:
                walk(x, mine)
        elif isinstance(v, str) and len(v.replace("**", "").split()) >= 5:
            mine.append(v)

    for s in slides:
        if not isinstance(s, dict) or s.get("archetype") in ("cover", "section_divider", "agenda", "end") \
                or s.get("fixed"):
            continue
        mine: list[str] = []
        if s.get("archetype") != "executive_summary":
            walk(s, mine)
            seen += mine
        else:                                                # the summary: repeats within itself only
            outer, seen = seen, []
            walk(s, mine)
            seen = outer
    return dropped


@a_check(dict)
def tracker_checks(slides) -> dict[int, list[str]]:
    """The executive summary's numbered points are the deck's sections, in order (the section number on each later
    slide refers back to its point): a summary whose point count differs from the number of sections goes back."""
    for i, s in enumerate(slides, 1):
        if isinstance(s, dict) and s.get("archetype") == "executive_summary":
            secs = list(dict.fromkeys(str(x.get("section") or "").strip().lower() for x in slides[i:]
                                      if isinstance(x, dict) and x.get("section")
                                      and x.get("archetype") not in ("cover", "agenda", "section_divider", "end")))
            pts = [p_ for p_ in s.get("points") or [] if isinstance(p_, dict)]
            if len(secs) >= 2 and pts and len(pts) != len(secs):
                return {i: [f"the summary has {len(pts)} points for {len(secs)} sections: give one point per section, "
                            "in the sections' order, so the section numbers on later slides refer back to them"]}
            return {}
    return {}


@a_check(dict)
def repeat_checks(slides) -> dict[int, list[str]]:
    """A point made once is not made again: a line on a slide that repeats a line of an earlier slide goes back to
    the writer (the executive summary sums up the deck by design, so it is neither checked nor checked against)."""
    from engines.forge.render import repeats
    out: dict[int, list[str]] = {}
    seen: list[tuple[int, str]] = []
    for i, s in enumerate(slides, 1):
        if not isinstance(s, dict) or s.get("archetype") in ("cover", "section_divider", "agenda", "end") \
                or s.get("fixed"):
            continue
        mine = _lines(s, [])
        summary = s.get("archetype") == "executive_summary"   # it sums up the deck: checked only within itself
        sums_up = summary or s.get("archetype") == "closing"  # (the plan restates the decisions it acts on)
        for j, line in enumerate(mine):
            hit = None if sums_up else next((k for k, prev in seen if repeats(line, prev, 0.8)), None)
            if hit:
                out.setdefault(i, []).append(f"\"{line.replace('**', '')[:80]}\" repeats slide {hit}: make "
                                             "a new point with evidence the deck has not used, or drop it")
            elif any(repeats(line, prev, 0.8) for prev in mine[:j]):
                out.setdefault(i, []).append(f"\"{line.replace('**', '')[:80]}\" says again what this slide "
                                             "already says: one fact in one place; a callout adds the so-what")
        if not summary:
            seen += [(i, x) for x in mine]
    for i, msg in carried_figures(slides).items():
        out.setdefault(i, []).append(msg)
    return out


_BARE = re.compile(r"(?<![\w.,])(\d{1,3}(?:,\d{3})+|\d+)(?![\w.,%]*\d|\s?%)(?=((?:\s+[A-Za-z][\w'-]*){0,4}))")


def _headline_figures(s: dict) -> dict[tuple, str]:
    """What a slide puts in large type: the figures of its title and of its big numbers, with what each one counts.
    {(kind, value, noun): as written}. Years, and a bare number of one digit, are not proof by themselves."""
    said = [(str(s.get("title") or ""), "")]
    for p in [s] + [p for p in s.get("parts") or [] if isinstance(p, dict)]:
        if p is s and s.get("archetype") == "grid" or p is not s and p.get("type") not in ("stats", "stat", "kpi_tiles"):
            continue
        for it in (p.get("items") if p is not s else p.get("metrics")) or []:
            if isinstance(it, dict) and it.get("value") is not None:
                said.append((str(it["value"]), str(it.get("label") or "")))
    out: dict[tuple, str] = {}
    for text, label in said:
        for kind, v, _d, raw in _figs(text):
            out[(kind, v, "")] = raw
        for m in _BARE.finditer(text.replace("**", "")):
            v = float(m.group(1).replace(",", ""))
            if v < 10 or 1500 <= v <= 2100 and "," not in m.group(1) or re.search(r"[$€£]\s?$", text[:m.start()]):
                continue
            for w in re.findall(r"[a-z]{3,}", f"{m.group(2) or ''} {label}".lower()):
                if w not in _AP_STOP:
                    out[("", v, w.rstrip("s"))] = m.group(1)
    return out


def carried_figures(slides) -> dict[int, str]:
    """One figure in large type on slide after slide, in new words each time ("38 towns" on seven slides of nine). It is new
    proof once and may be used once more; from the third slide on it goes back. The summary and the ending recall it."""
    out: dict[int, str] = {}
    at: dict[tuple, list[int]] = {}
    last = len(slides or [])
    for i, s in enumerate(slides or [], 1):
        if not isinstance(s, dict) or s.get("fixed") or s.get("archetype") in _NO_TITLE + ("executive_summary",) or (
                i == last and s.get("asked")):
            continue
        for key, raw in _headline_figures(s).items():
            before = at.setdefault(key, [])
            if len(before) >= 2 and i not in out:
                noun = f" ({key[2]}...)" if key[2] else ""
                out[i] = (f"the figure {raw}{noun} already carries slides {', '.join(map(str, before))}: show proof the deck has not "
                          "used yet in the title and the large numbers, or say this point on one of those slides")
            before.append(i)
    return out


def _words(v) -> int:
    if isinstance(v, dict):
        return sum(_words(x) for x in v.values() if isinstance(x, (str, list, dict)))
    if isinstance(v, list):
        return sum(_words(x) for x in v)
    return len(str(v).split()) if isinstance(v, str) else 0


EXHIBIT_PARTS = ("chart", "table", "image", "stats", "process", "timeline", "matrix2x2", "harvey", "shift", "evidence",
                 "label_rows", "kpi_tiles", "chevrons", "badge_list", "benchmark_cards", "impact_flow", "insights")


def _lists(s) -> list[list]:
    """Every bullet list on a slide (slide bullets, block bullets, cell bullets, part bullets, callout bullets)."""
    out = [s.get("bullets") or []]
    out += [b.get("bullets") or [] for b in s.get("blocks") or [] if isinstance(b, dict)]
    out += [c.get("bullets") or [] for r in s.get("rows") or [] if isinstance(r, dict)
            for c in r.get("cells") or [] if isinstance(c, dict)]
    out += [p.get("bullets") or [] for p in s.get("parts") or [] if isinstance(p, dict)]
    if isinstance(s.get("callout"), dict):
        out.append(s["callout"].get("bullets") or [])
    return [x for x in out if isinstance(x, list)]


@a_check(dict)
def fill_checks(slides, density: str = "read", facts=None, more: bool = True) -> dict[int, list[str]]:
    """Pre-render: does the slide carry what its density mode needs? In 'read' (dense send-ahead) a thin slide is
    sent back for more evidence (or a merge), never stretched by the renderer to look full. 'balanced' asks for less;
    'present' never asks for MORE text: it asks for an exhibit and a takeaway, and sends back slides that are too
    busy to present (the detail belongs in the speaker notes)."""
    density = _density(density) or "read"
    out: dict[int, list[str]] = {}
    for n, s in enumerate(slides, 1):
        a, msgs = s.get("archetype"), []
        if density == "present":
            msgs += [m for m in _present_checks(s, a) if more or m.startswith("too busy")]
        elif more:
            msgs += _fill_targets(s, a, density)
        c = s.get("chart") or {}
        charts = [c] + [p.get("chart") if isinstance(p.get("chart"), dict) else p for p in s.get("parts") or []
                        if isinstance(p, dict) and p.get("type") == "chart"]
        for ch in charts if more else []:
            if (isinstance(ch, dict) and ch.get("kind") == "column" and 2 <= len(ch.get("categories") or []) <= 4
                    and len(ch.get("series") or []) == 1 and not ch.get("delta") and ch.get("target") is None
                    and not (len(ch.get("categories") or []) >= 3
                             and all(_PERIOD.match(str(x)) for x in ch.get("categories") or []))):
                msgs.append("a short column chart must show its point on the chart: add \"delta\" {from, to} so the "
                            "multiple or gap is drawn as an arrow, or \"target\" for the goal line, and "
                            "\"descriptors\" saying what each category is")
                break
        thin = [ch for ch in charts if isinstance(ch, dict) and ch.get("kind") in ("bar", "column")
                and len(ch.get("categories") or []) == 3 and len(ch.get("series") or []) == 1
                and not ch.get("delta") and ch.get("target") is None
                and not all(_PERIOD.match(str(x)) for x in ch.get("categories") or [])]   # a trend gets its CAGR
        if thin and more and density != "present":
            msgs.append("a chart of three bars is thin evidence: plot every comparable value the facts hold (each "
                        "year, peer, segment or site, or a second series such as the target or the benchmark), or "
                        "say in a footnote that the facts hold no more; never add a value the facts do not give")
        for ch in charts:                                  # a bar of 0 among others plots nothing: a "held flat"
            if (isinstance(ch, dict) and ch.get("kind") in ("bar", "column") and len(ch.get("series") or []) == 1
                    and len(ch.get("categories") or []) >= 3
                    and not all(_PERIOD.match(str(x)) for x in ch.get("categories") or [])):
                vals = [v for v in (ch["series"][0] or {}).get("values") or [] if isinstance(v, (int, float))]
                if 0 in vals and any(v for v in vals):
                    msgs.append("a bar of 0 is not evidence (it reads as a missing bar): drop that category from the "
                                "chart and say it held flat in a descriptor, a block or a footnote")
                    break
        for p_ in s.get("parts") or []:                 # a big number must be a number ("None" in 40 pt reads as
            if isinstance(p_, dict) and p_.get("type") in ("stats", "stat"):   # a blank or an error)
                words_ = [str((it or {}).get("value") or "") for it in p_.get("items") or [] if isinstance(it, dict)]
                pairs_ = [it for it in p_.get("items") or [] if isinstance(it, dict) and re.search(
                    r"(?i)\b(up|down) from\b|\bfrom [\d$£€]|\bbefore\b|\bwas \d", " ".join(
                        str(it.get(k_) or "") for k_ in ("label", "delta")))]
                if more and len(pairs_) >= 2 and not any(isinstance(q_, dict) and q_.get("type") == "chart"
                                                for q_ in s.get("parts") or []):
                    msgs.append("these figures are before/after pairs ('151, up from 92'): show them as a chart, "
                                "each measure's before and after as bars with the change drawn on it ('delta'), and "
                                "keep at most one big figure beside it")
                fact_nums = {v for f_ in facts or [] for _, v, _u in _numbers(str(f_.get("text") or ""), None)}
                for w_ in words_:                          # "1 of 4" is a count claim: both numbers come from the
                    m_ = re.fullmatch(r"\s*(\d+)\s+of\s+(\d+)\s*", w_)   # facts (the page check skips small
                    if m_ and facts and not {float(m_.group(1)), float(m_.group(2))} <= fact_nums:   # numbers)
                        msgs.append(f"the figure '{w_}' is not in the facts: show only counts the facts give")
                if any(w_ and not re.search(r"\d", w_) for w_ in words_):
                    msgs.append("every stat value is a figure ('0', '140', '+1.5 pts'), never a word such as 'None' "
                                "or 'All': say it with its number, or move it to the label of another stat")
        notes_ = [str(x.get("text") if isinstance(x, dict) else x) for x in s.get("footnotes") or []]
        if notes_ and density != "present":                # a footnote explains a figure on the page; one that cites
            body_ = json.dumps({k: v for k, v in s.items()   # a figure the page never shows reads as left over (blind
                                if k not in ("footnotes", "notes", "calcs", "source", "options")},   # review: "£4.2M"
                               ensure_ascii=False)          # under a plan that never mentions it)
            page = [v for _, v, _u in _numbers(body_, None)]
            page += [v for f_ in facts or [] for _, v, _u in _numbers(str(f_.get("text") or ""), None)]   # a fact
            # quoted in a note is context; a derived one is not
            stray_ = [raw for t_ in notes_ for raw, v, u in _numbers(t_, None)
                      if (u or abs(v) >= 100 or "." in raw) and not any(abs(abs(v) - abs(pv)) <= 1e-6 + 0.006 * abs(v)
                                                                         for pv in page)]
            if stray_:
                msgs.append(f"a footnote cites {', '.join(dict.fromkeys(stray_[:3]))}, which the slide does not show: "
                            "a footnote explains a figure on the page (how it was worked out, what it covers); show "
                            "that figure on the slide or drop the note")
        if a not in ("cover", "executive_summary", "closing", "next_steps", "agenda", "section_divider", "end") \
                and s.get("title"):                        # the title's figures are proved on the page: a title
            body_t = json.dumps({k: v for k, v in s.items() if k not in ("title", "notes", "calcs", "source",
                                                                          "title_prov")}, ensure_ascii=False)
            shown = [v for _, v, _u in _numbers(body_t, None)]
            for ch_ in [s.get("chart")] + [p_.get("chart") for p_ in s.get("parts") or [] if isinstance(p_, dict)]:
                for se_ in (ch_ or {}).get("series") or [] if isinstance(ch_, dict) else []:
                    vv = [float(x) for x in (se_ or {}).get("values") or [] if isinstance(x, (int, float)) and x]
                    for a_ in vv:                          # what the bars show between them: the change, the
                        for b_ in vv:                      # multiple, the gap ("grew 20%" over two bars is shown)
                            if a_ != b_:
                                shown += [(b_ / a_ - 1) * 100, b_ / a_, b_ - a_]
            missing = [raw for raw, v, u in _numbers(re.sub(r"\*\*", "", str(s["title"])), None)
                       if (u or abs(v) >= 10 or "." in raw or re.search(re.escape(raw) + r"\s*(?:points|pts|times)\b",
                                                                        str(s["title"])))
                       and not any(abs(abs(v) - abs(pv)) <= 0.5 * 10 ** -len((raw.split(".") + [""])[1].strip("%xX"))
                                   + 0.006 * abs(v) for pv in shown)]
            if missing:                                    # promising a 5-point staff gap over a rent-only chart
                msgs.append(f"the title states {', '.join(missing[:3])}, which the slide never shows: put that "
                            "figure on the exhibit (a bar, a label, a figure tile) or make the title say what the "
                            "slide proves")
        pts_ = [p for p in s.get("points") or [] if isinstance(p, dict)]
        if more and a == "executive_summary" and density != "present" and len(pts_) >= 3 and \
                sum(len(p.get("bullets") or []) <= 1 for p in pts_) * 2 > len(pts_):
            msgs.append("the summary rows are thin: give each point two evidence lines (each with its number) taken "
                        "from the section it summarises, so every row reads as a claim and its proof")
        if more and c.get("kind") in ("bar", "column") and len(c.get("categories") or []) == 2 and len(c.get("series") or []) == 1 \
                and not c.get("delta"):                    # two figures with their gap drawn is the comparison chart
            # the house style asks for (22% against 9%, the 13 points on the arrow), not a thin one
            msgs.append("a two-bar chart is a thin exhibit: show the breakdown behind it (3+ categories), the same "
                        "split over time, or a comparison with a benchmark")
        if msgs:
            out[n] = msgs
    return out


def _present_checks(s, a) -> list[str]:
    """Present mode: minimums are an exhibit and a takeaway; the rest is a cap (detail goes to the notes)."""
    msgs = []
    if a in ("bar_takeaway", "column_trend", "line_trend", "waterfall_bridge", "stacked_composition"):
        if not (s.get("takeaway") or {}).get("text") and not s.get("bullets"):
            msgs.append("give the chart a takeaway: one bold line (<= 12 words) that says what it shows")
        cats_ = (s.get("chart") or {}).get("categories") or [] if isinstance(s.get("chart"), dict) else []
        if 0 < len(cats_) <= 3:
            msgs.append(f"the chart has only {len(cats_)} bars: plot every comparable value the facts give (all "
                        "years, peers or segments), or show the point as a grid with a second chart or big numbers "
                        "beside it; a few bars alone do not fill a slide")
    elif a in ("table_focus", "table_highlight"):
        if not (s.get("takeaway") or {}).get("text"):
            msgs.append("give the table a takeaway: one bold line (<= 12 words) that says what it shows")
    elif a == "exhibit_argument":
        if not s.get("blocks"):
            msgs.append("the argument is missing: give 1-2 short points (an intro line, one bullet) beside the exhibit")
    elif a == "grid":
        parts = [p for p in s.get("parts") or [] if isinstance(p, dict)]
        if parts and not any(p.get("type") in EXHIBIT_PARTS + ("quote",) for p in parts) and len(parts) < 3:
            msgs.append("a presented slide needs one exhibit: show the point as a chart, 2-4 big numbers (stats), a "
                        "process, a timeline or a 2x2, with at most one short text part beside it")
        tls = [p for p in parts if p.get("type") == "timeline"]
        if tls and len(parts) == 1:
            msgs.append("a roadmap alone fills half the slide: add a second part under it, the targets each phase "
                        "delivers (a stats part with 2-4 numbers) or the cost or volume per phase (a chart part), and "
                        "use layout halves_v")
        if tls and len(parts) <= 2 and any(not (m or {}).get("text") for t_ in tls
                                           for m in (t_.get("milestones") or t_.get("items") or [])
                                           if isinstance(m, dict)):
            msgs.append("the roadmap is thin: give every milestone a 'text' (1-2 lines: what happens, what is decided, "
                        "the measure of success) so the plan fills the slide")
    elif a == "challenge_matrix":
        if any(not (c or {}).get("lead") for r in s.get("rows") or [] if isinstance(r, dict)
               for c in r.get("cells") or [] if isinstance(c, dict)):
            msgs.append("every cell needs a 'lead': one short line (<= 10 words); evidence goes in 'notes'")
    elif a == "closing":
        if any(not st.get("action") for st in s.get("steps") or [] if isinstance(st, dict)):
            msgs.append("every step needs an 'action' (imperative, <= 8 words)")
    busy = [len(x) for x in _lists(s) if len(x) > 3]
    long_ = [b for x in _lists(s) for b in x if _words(b) > 16]
    if busy or long_ or len(s.get("rows") or []) > 4 or len(s.get("parts") or []) > 4:
        msgs.append("too busy to present: at most 3 bullets per list, each a headline of <= 12 words, at most 4 rows "
                    "or parts; move the full sentences and evidence to 'notes' (the speaker notes)")
    return msgs


DIAGRAM_FILL = {"risk_matrix": ("items", 3), "matrix_3x3": ("items", 3), "gantt": ("rows", 3),
                "issue_tree": ("branches", 2), "org_chart": ("children", 2), "cycle": ("steps", 3),
                "hub_spoke": ("spokes", 3), "pyramid": ("levels", 3), "funnel": ("stages", 3),
                "market_sizing": ("tiers", 2), "tam_sam_som": ("tiers", 2), "venn": ("sets", 2)}


def _diagram_count(s, key) -> int:
    v = s.get(key)
    if key == "children" and isinstance(s.get("root"), dict) and not v:
        v = s["root"].get("children")
    return len(v) if isinstance(v, list) else 0


def _fill_targets(s, a, density) -> list[str]:
    """Read: today's dense targets. Balanced: the same shapes with lighter minimums."""
    light = density == "balanced"
    msgs = []
    if a == "challenge_matrix":
        need = 1 if light else 2
        thin = [i + 1 for i, r in enumerate(s.get("rows") or []) if isinstance(r, dict)
                for c in (r.get("cells") or []) if isinstance(c, dict) and len(c.get("bullets") or []) < need]
        if thin:
            msgs.append(f"rows {sorted(set(thin))}: each cell needs a lead and "
                        + ("1-2 evidence bullets; add the evidence, or drop the row" if light else
                           "2-3 evidence bullets so the matrix fills the slide; add the evidence, or drop the row"))
    elif a in ("table_focus", "table_highlight"):
        rows = len((s.get("table") or {}).get("rows") or [])
        if rows < 12 and len(s.get("bullets") or []) < (1 if light else 2):
            msgs.append(f"the table has {rows} rows: add 'bullets' ({'1-3' if light else '2-4'} lines interpreting it, "
                        "with numbers); they sit beside a table this short. Or show it as a chart in exhibit_argument")
    elif a in ("bar_takeaway", "column_trend", "line_trend", "waterfall_bridge", "stacked_composition"):
        if len(s.get("bullets") or []) < 2 or _words(s.get("bullets")) < (28 if light else 35):
            msgs.append("the takeaway column is thin: give " + ("2-3 bullets (10-18 words each" if light else
                        "3 bullets (15-25 words each") + ", with the numbers) that interpret the chart: the driver, "
                        "the comparison, the implication")
    if a == "exhibit_argument":
        if len(s.get("blocks") or []) < 2 or _words(s.get("blocks")) < (35 if light else 60):
            msgs.append("the argument is thin: give 2-3 blocks, each an intro sentence and "
                        + ("1-2 bullets" if light else "2-3 bullets") + " with numbers, so the right half is full")
    elif a in DIAGRAM_FILL:
        key, least = DIAGRAM_FILL[a]
        k = _diagram_count(s, key)
        if k < least:
            msgs.append(f"the {a.replace('_', ' ')} has {k} {key}: give at least {least}, or show the point with "
                        "another archetype")
        side = len(s.get("bullets") or [])
        if not s.get("takeaway") or side < 3 or _words(s.get("bullets")) < (35 if light else 50):
            msgs.append("the column beside the diagram is thin: give a 'takeaway' and 3 bullets (" +
                        ("12-18" if light else "15-25") + " words each, with the numbers) that say what the diagram "
                        "means for the reader: the driver, the comparison, the implication")
    elif a == "layout":
        try:
            from engines.forge import layouts as LY
            spec = LY.get(s.get("layout") or "")
        except Exception:                                    # noqa: BLE001
            spec = None
        if spec:
            raw = s.get("slots") or {}
            given = ({str(k) for k, v in raw.items() if str(v).strip()} if isinstance(raw, dict) else
                     {str(x.get("k") or x.get("slot")) for x in raw if isinstance(x, dict) and str(x.get("text", "")).strip()})
            empty = [k for k in range(1, len(spec.get("slots") or []) + 1) if str(k) not in given]
            if empty:
                msgs.append(f"layout {s.get('layout')}: slots {', '.join(map(str, empty[:8]))} are empty; fill every "
                            "slot with its content, or choose a layout with fewer slots")
    elif a == "closing":
        if any(not st.get("detail") or (not light and not st.get("milestones"))
               for st in s.get("steps") or [] if isinstance(st, dict)):
            msgs.append("every step needs a 'detail' (what it involves, with numbers)"
                        + ("" if light else " and 1-3 'milestones'"))
    if light and a != "executive_summary":            # the summary has its own caps (130 words, 8 lines)
        busy = [len(x) for x in _lists(s) if len(x) > 5]
        if busy or _words({k: v for k, v in s.items() if k in ("bullets", "blocks", "rows", "parts", "callout")}) > 180:
            msgs.append("too dense for a balanced slide: at most 4-5 bullets per list and about 60-110 words on the "
                        "slide; move secondary detail to 'notes'")
    return msgs


_FIG = re.compile(r"(?<![\w.])([$€£]\s?)?(\d+(?:,\d{3})*(?:\.\d+)?)\s?(%|pp|bp|x\b|[MBK]\b|bn\b|m\b)?", re.I)
_RS_SKIP = {"source", "footnotes", "notes", "prov", "title_prov", "id", "node", "archetype", "section", "section_icon",
            "tags", "layout", "look", "icon", "kind", "type", "unit", "date", "calcs", "calc", "_qa", "_viz",
            "alternatives", "style", "form", "options", "values", "series", "categories", "rows", "columns", "table",
            "descriptors", "heading", "tracker", "section_no", "subtitle", "evidence", "highlight_categories",
            "topic", "impacts_label"}


_RS_NAMES = {"parts": "the panels", "bullets": "the bullets", "points": "the summary points", "metrics": "the big numbers",
             "blocks": "the blocks", "steps": "the steps", "decision": "the decision box", "callout": "the callout",
             "takeaway": "the takeaway", "lead": "the lead", "text": "the text", "items": "the items"}


def _figs(text: str) -> list[tuple[str, float, int, str]]:
    """(kind, value, decimals, as written) for each figure with a unit: 8%, $1,960M, 8.4x, 150bp."""
    out = []
    for m in _FIG.finditer(re.sub(r"\*\*", "", str(text or ""))):
        cur, num, unit = m.group(1), m.group(2), (m.group(3) or "").lower()
        if not (cur or unit):
            continue
        kind = ("$" if cur else "") + {"bn": "b", "m": "m"}.get(unit, unit)
        v = float(num.replace(",", ""))
        out.append((kind, v, len(num.split(".")[1]) if "." in num else 0, m.group(0).strip()))
    return out


CYCLIC = re.compile(r"(?i)\b(?:cycl\w*|loop\w*|circular|flywheel|round[- ]trip|recurr\w*|repeat\w* process)\b")


def cyclify(slides, brief: str = "") -> list[str]:
    """A deck about a cycle shows it as a circle: when the request or the deck says cycle or loop and no slide is drawn
    as one, the slide whose steps tell the stages in order (a process of 3 to 6 steps) becomes a cycle diagram, with
    the same steps, sources and icons; what else it held becomes its takeaway and lines. Nothing is rewritten. (The
    water cycle deck, Dec 2026, drew evaporation to collection as five columns in a row: no circle anywhere.)"""
    if not isinstance(slides, list) or any(isinstance(s, dict) and (s.get("archetype") == "cycle" or any(
            isinstance(p_, dict) and p_.get("type") == "cycle" for p_ in s.get("parts") or [])) for s in slides):
        return []                                          # a cycle beside a chart is one too: redrawing it lost the chart
    head = " ".join([str(brief or "").split("\n--- ", 1)[0][:600]] +
                    [str(s.get("title") or "") for s in slides[:2] if isinstance(s, dict)])
    best, score = None, 0
    for n, s in enumerate(slides):
        if not isinstance(s, dict) or s.get("fixed") or s.get("archetype") != "grid":
            continue
        proc = [p_ for p_ in s.get("parts") or [] if isinstance(p_, dict) and p_.get("type") == "process"]
        if len(proc) != 1 or not 3 <= len(proc[0].get("steps") or []) <= 6:
            continue
        own = " ".join(str(s.get(k) or "") for k in ("title", "section", "section_icon", "subtitle"))
        sc = 2 * len(CYCLIC.findall(own)) + (1 if CYCLIC.search(head) else 0) + (1 if re.search(r"(?i)stage|step", own) else 0)
        if sc > score and (CYCLIC.search(own) or CYCLIC.search(head)):
            best, score = n, sc
    if best is None:
        return _cycle_from_stages(slides, brief) if CYCLIC.search(head) else []
    s = slides[best]
    parts = [p_ for p_ in s.get("parts") or [] if isinstance(p_, dict)]
    proc = next(p_ for p_ in parts if p_.get("type") == "process")
    steps = []
    for st in proc.get("steps") or []:
        st = st if isinstance(st, dict) else {"title": str(st)}
        steps.append({k: v for k, v in {"title": st.get("title") or st.get("label") or "", "text": st.get("text") or "",
                                         "prov": st.get("prov"), "icon": st.get("icon")}.items() if v})
    take = s.get("takeaway")
    lines = [b for b in s.get("bullets") or []]
    for p_ in parts:
        if p_ is proc:
            continue
        if p_.get("type") == "callout" and not take:
            take = {"text": p_.get("text") or p_.get("lead") or "", "prov": p_.get("prov")}
        elif p_.get("type") == "text":
            if p_.get("lead") and not take:
                take = {"text": p_["lead"], "prov": p_.get("prov")}
            lines += [b for b in p_.get("bullets") or []]
        elif p_.get("type") == "stats":
            lines += [{"text": f"{it.get('value')} {it.get('label')}".strip(), "prov": it.get("prov")}
                      for it in p_.get("items") or [] if isinstance(it, dict) and it.get("value")]
    s["archetype"] = "cycle"
    s["steps"] = steps
    for k in ("parts", "layout"):
        s.pop(k, None)
    if take:
        s["takeaway"] = take
    if lines:
        s["bullets"] = lines[:3]
    return [f"slide {best + 1}: drawn as a cycle of {len(steps)} stages (the deck is about a cycle)"]


def loop_alone(slides) -> list[str]:
    """A cycle of five or six explained stages has the page to itself: the lines beside it go to the notes. With them,
    the page held the ring, a list of the same stages and a panel, all small (0.0.52)."""
    from engines.forge import notes as NT_
    out = []
    for n, s in enumerate(slides if isinstance(slides, list) else [], 1):
        steps = [x for x in s.get("steps") or [] if isinstance(x, dict)] if isinstance(s, dict) else []
        if (isinstance(s, dict) and s.get("archetype") == "cycle" and len(steps) >= 5 and s.get("bullets") and s.get("takeaway")
                and all(x.get("text") for x in steps)):
            NT_.moved(s, [b.get("text") if isinstance(b, dict) else b for b in s.pop("bullets")])
            out.append(f"slide {n}: the lines beside the cycle went to the notes, so its {len(steps)} stages have the page")
    return out


def _cycle_from_stages(slides, brief) -> list[str]:
    """No slide holds a process: the first that lists the stages the request names, in a tree, rows or cards, is drawn as
    the cycle. (The deck of Dec 2026 had them nowhere but in the request, on a slide written as a driver tree.)"""
    from engines.forge import asked as ASK
    names = ASK.stages(brief)
    for n, s in enumerate(slides if names else []):
        if isinstance(s, dict) and not s.get("fixed") and s.get("archetype") not in ("cover", "agenda", "executive_summary", "closing", "end"):
            if len(ASK.stage_steps(s, names)) >= 3:
                s_ = ASK.as_picture(s, {"stages": names})
                s.clear()
                s.update(s_)
                return [f"slide {n + 1}: drawn as a cycle of {len(s_['steps'])} stages (the deck is about a cycle)"]
    return []


def trim_restated(slides) -> list[str]:
    """Said in code, not asked of the writer: a figure the chart's callout or its CAGR arrow repeats from the title,
    the takeaway or the bullets goes from the exhibit (the investor update said 9% four times on one page after three
    rewrites). The commentary keeps it; the exhibit keeps its data."""
    done = []
    for n, s in enumerate(slides, 1):
        ch = s.get("chart") if isinstance(s, dict) else None
        if not isinstance(ch, dict) or s.get("fixed"):
            continue
        for _ in range(2):
            msgs = restated_figures([s]).get(1) or []
            hit = [m for m in msgs if " is stated " in m]
            if not hit:
                break
            if any("the chart callout" in m for m in hit) and ch.get("callout"):
                co = ch.pop("callout")
                done.append(f"slide {n}: the chart callout '{(co.get('text') if isinstance(co, dict) else co)!s:.60}' "
                            "repeated a figure the slide already states")
                continue
            if any("the CAGR arrow" in m for m in hit) and ch.get("cagr") is not False:
                ch["cagr"] = False
                done.append(f"slide {n}: the CAGR arrow repeated a growth rate the slide already states")
                continue
            break
    return done


def _evidence(t: dict, most: int = 2) -> list[dict]:
    """A slide's own sourced lines, whatever its layout: bullets, points, text parts, stat tiles, a chart's callout."""
    out: list[dict] = []

    def add(text, prov):
        text = str(text or "").strip()
        if text and all(text != o["text"] for o in out):
            out.append({"text": text, "prov": list(prov or [])})
    for b in t.get("bullets") or []:
        if isinstance(b, dict):
            add(b.get("text"), b.get("prov"))
    for pt in t.get("points") or []:
        for b in (pt.get("bullets") or []) if isinstance(pt, dict) else []:
            if isinstance(b, dict):
                add(b.get("text"), b.get("prov"))
    for part in t.get("parts") or []:
        if not isinstance(part, dict):
            continue
        for b in part.get("bullets") or []:
            if isinstance(b, dict):
                add(b.get("text"), b.get("prov"))
        for it in part.get("items") or []:
            if isinstance(it, dict) and it.get("value") and it.get("label"):
                add(f"{it['value']}: {it['label']}", it.get("prov"))
        co = (part.get("chart") or {}).get("callout") if isinstance(part.get("chart"), dict) else None
        if isinstance(co, dict):
            add(co.get("text"), part.get("prov"))
    co = (t.get("chart") or {}).get("callout") if isinstance(t.get("chart"), dict) else None
    if isinstance(co, dict):
        add(co.get("text"), t.get("title_prov"))
    return out[:most]


_SW = set("the and but for with from that this into over than are was were has have its their our your a an of to in on at by is as".split())


def _terms(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9$%.]+", str(text).lower().replace("**", ""))
    return {w.strip(".") for w in words if w.strip(".") and w.strip(".") not in _SW and (len(w) > 3 or re.search(r"\d", w))}


def fill_summary(slides) -> list[str]:
    """An executive summary with fewer points than the deck has sections gets one point per section it does not yet
    cover, built from that section's own first slide: its title as the claim, its first two sourced lines (whatever the
    page's layout) as the evidence. Nothing new is written, so nothing can be invented (the investor update shipped
    one point for three sections: 80% of the page blank). A point the writer already made counts for the section
    whose title it shares most of its words and figures with."""
    out = []
    for i, s in enumerate(slides):
        if not isinstance(s, dict) or s.get("archetype") != "executive_summary" or s.get("fixed"):
            continue
        order, first = [], {}
        for t in slides[i + 1:]:
            sec = str((t or {}).get("section") or "").strip()
            if not sec or t.get("archetype") in ("agenda", "section_divider", "end", "executive_summary", "closing"):
                continue
            if sec not in first:
                order.append(sec)
                first[sec] = t
        pts = [p if isinstance(p, dict) else {"lead": str(p)} for p in (s.get("points") or [])]
        if len(order) < 2 or len(pts) >= len(order):
            continue
        covered = set()
        for p_ in pts:
            lead = _terms(p_.get("lead", ""))
            if not lead:
                continue
            best, score = None, 0.0
            for sec in order:
                sc = len(lead & (_terms(first[sec].get("title")) | _terms(sec))) / len(lead)
                if sc > score and sec not in covered:
                    best, score = sec, sc
            if best is not None and score >= 0.5:
                covered.add(best)
        new = []
        for sec in order:
            if sec in covered:
                continue
            t = first[sec]
            new.append({"lead": str(t.get("title") or sec).strip(), "bullets": _evidence(t),
                        "prov": list(t.get("title_prov") or []), "_from": t.get("id")})
        if new:
            s["points"] = (pts + new)[:5]           # after the writer's own points, in the deck's section order
            out.append(f"slide {i + 1}: {len(new)} summary point{'s' if len(new) > 1 else ''} added from the sections' "
                       "own slides")
    return out


@a_check(dict)
def restated_figures(slides, most: int = 2) -> dict[int, list[str]]:
    """A figure stated more than `most` times on one slide (title, takeaway, callout, CAGR arrow, bullets, tiles): the
    reader is told 8% four times. Once in the title or the exhibit and once in the commentary is enough."""
    out: dict[int, list[str]] = {}
    for n, s in enumerate(slides, 1):
        if not isinstance(s, dict) or s.get("archetype") in ("agenda", "section_divider"):
            continue                                       # the cover counts: title and subtitle say a figure twice at most
        texts: list[tuple[str, str]] = []

        def walk(node, where):
            if isinstance(node, str):
                texts.append((where, node))
            elif isinstance(node, list):
                for x in node:
                    walk(x, where)
            elif isinstance(node, dict):
                for k, v in node.items():
                    if (k in _RS_SKIP and not (k == "subtitle" and s.get("archetype") == "cover")) or k.startswith("_"):
                        continue
                    if k == "chart" and isinstance(v, dict):
                        co = v.get("callout")
                        if isinstance(co, dict):
                            walk(co.get("text"), "the chart callout")
                        ser = [se for se in v.get("series") or [] if isinstance(se, dict)]
                        vals = (ser[0].get("values") or []) if ser else []
                        yrs = growth_years(v)              # the renderer draws the arrow by the same rule
                        if v.get("cagr") is not False and yrs and len(ser) == 1 and v.get("kind", "column") in (
                                "column", "line") and all(isinstance(x, (int, float)) and x > 0 for x in (vals[0], vals[-1])):
                            g = (vals[-1] / vals[0]) ** (1 / yrs) - 1
                            texts.append(("the CAGR arrow", f"{g * 100:.1f}%"))
                        continue
                    walk(v, "the title" if k == "title" and where == "slide" else where if where != "slide" else k)
        walk(s, "slide")
        groups: list[dict] = []
        for where, t in texts:
            seen_here = set()
            for kind, v, dec, raw in _figs(t):
                g = next((g_ for g_ in groups if g_["kind"] == kind
                          and abs(g_["v"] - v) <= 0.5 * 10 ** -min(g_["dec"], dec) + 1e-9), None)
                if g is None:
                    g = {"kind": kind, "v": v, "dec": dec, "raw": raw, "where": []}
                    groups.append(g)
                if id(g) in seen_here:
                    continue
                seen_here.add(id(g))
                g["where"].append(where)
        for t in [s.get("table")] + [p_.get("table") if isinstance(p_.get("table"), dict) else p_
                                     for p_ in s.get("parts") or [] if isinstance(p_, dict) and
                                     (p_.get("type") == "table" or isinstance(p_.get("table"), dict))]:
            rows = [r for r in (t or {}).get("rows") or [] if isinstance(r, list)] if isinstance(t, dict) else []
            cols = (t or {}).get("columns") or [] if isinstance(t, dict) else []
            for ci in range(1, max([len(r) for r in rows] or [0])):
                cells = [re.sub(r"\*\*", "", str((r[ci].get("text") or r[ci].get("lead") or "") if isinstance(r[ci], dict)
                                                 else r[ci])).strip() for r in rows if ci < len(r)]
                if len(cells) >= 3 and len(set(cells)) == 1 and len(cells[0].split()) >= 2:
                    head = cols[ci] if ci < len(cols) else f"column {ci + 1}"
                    head = head.get("text") if isinstance(head, dict) else head
                    out.setdefault(n, []).append(
                        f"the table column '{head}' says the same thing in every row ('{cells[0][:60]}'): state it "
                        "once (in a note or the column heading) and use the column for what differs between the rows")
        cap = most + 1 if s.get("archetype") in ("executive_summary", "exec_summary") else most
        for g in groups:
            if len(g["where"]) > cap:
                places = ", ".join(dict.fromkeys(_RS_NAMES.get(w, w) for w in g["where"]))
                out.setdefault(n, []).append(
                    f"{g['raw']} is stated {len(g['where'])} times on this slide ({places}): say a figure at most "
                    f"{cap} times, once in the title or the exhibit and once in the commentary. Cut the other "
                    "mentions, or use that space for a different point")
    return out


@a_check(dict)
def lone_exhibits(slides) -> dict[int, list[str]]:
    """A content slide whose body is one chart and nothing else: the reference decks pair every exhibit with its
    argument (what to read off it, why it matters), so the reader is never left to work out the point alone."""
    out: dict[int, list[str]] = {}
    talk = ("bullets", "takeaway", "callout", "text", "items", "stats", "metrics", "points", "body", "insight", "rows")
    for n, s in enumerate(slides, 1):
        if not isinstance(s, dict) or s.get("archetype") in ("cover", "agenda", "section_divider", "appendix") \
                or s.get("fixed"):
            continue
        parts = [p for p in s.get("parts") or [] if isinstance(p, dict)]
        charts = ([s["chart"]] if isinstance(s.get("chart"), dict) else []) + \
                 [p for p in parts if p.get("type") == "chart" or isinstance(p.get("chart"), dict)]
        others = [p for p in parts if not (p.get("type") == "chart" or isinstance(p.get("chart"), dict))]
        said = any(s.get(k) for k in talk) or any(any(p.get(k) for k in talk) or p.get("type") not in (None, "chart")
                                                  for p in others)
        if len(charts) == 1 and not said:
            out[n] = ["the body is one chart and nothing else: pair the exhibit with its argument (a takeaway box or "
                      "two or three short points beside it saying what to read off the chart and why it matters), "
                      "without restating the chart's figures more than once"]
    return out


@a_check(dict)
def chart_checks(slides) -> dict[int, list[str]]:
    """Pre-render chart sanity: one measure in one unit per chart, enough points for the chart kind."""
    out: dict[int, list[str]] = {}
    seen: dict = {}                                      # chart data -> the slide that drew it first
    plotted: list = []                                   # (slide, the values a chart there plots)
    tile_sets: list = []                                 # (slide, the figures of a row of three or more tiles)
    for n, s in enumerate(slides, 1):
        charts = [c for c in ([s.get("chart")] + list(s.get("charts") or [])
                              + [p.get("chart") for p in s.get("parts") or [] if isinstance(p, dict)])
                  if isinstance(c, dict)]
        tiles = [it for p in s.get("parts") or [] if isinstance(p, dict) and p.get("type") == "stats"
                 for it in p.get("items") or []] + list(s.get("metrics") or [])
        figs = []
        for it in tiles:
            for raw_, v_, u_ in _numbers(str(it.get("value") if isinstance(it, dict) else it or ""), None):
                figs.append(v_ * (1000 if str(u_).lower() in ("b", "bn", "billion") else 1))
        if len(tiles) >= 3 and len(figs) == len(tiles):
            tile_sets.append((n, figs))
        labels = [str(it.get("label") or "").strip() if isinstance(it, dict) else "" for it in tiles]
        if len(tiles) >= 4 and all(re.fullmatch(r"(?:FY|CY)?\s?(?:19|20)\d\d[AEFP]?", lb) for lb in labels):
            out.setdefault(n, []).append(
                f"{len(tiles)} big numbers labelled only by year ({labels[0]} to {labels[-1]}) are a time series "
                "shown as tiles: the reader has to compare them one by one. Plot them as a line or column chart, "
                "or keep only the first and last figure and say what changed")
        for it in tiles:
            v = str(it.get("value") if isinstance(it, dict) else it or "").strip()
            if re.fullmatch(r"(?:FY|[QH][1-4]\s*)?(?:19|20)\d\d|(?:Month|Week|Day|Year)\s+\d{1,2}|[QH][1-4]", v, re.I):
                out.setdefault(n, []).append(
                    f"big number '{v}' is a date, not a figure: a year in a stat tile reads as a quantity. Put the "
                    "amount it refers to in the tile (and the year in its label), or move the date to the text")
        for c in charts:
            cats = [str(x) for x in c.get("categories") or []]
            series = [se for se in c.get("series") or [] if isinstance(se, dict)]
            kind = c.get("kind", "column")
            sig = (tuple(cats), tuple(tuple(se.get("values") or []) for se in series))
            flat = tuple(v for se in series for v in se.get("values") or [])
            if len(flat) >= 4 and (kind, flat) in seen and seen[(kind, flat)] != n:
                sig = (kind, flat)                       # the same values under reworded categories ("2025 EBITDA")
            if len(cats) >= 3 and series:
                if sig in seen and seen[sig] != n:
                    out.setdefault(n, []).append(
                        f"chart repeats the chart on slide {seen[sig]} (same categories and values): the reader sees "
                        "the same exhibit twice. Show different evidence here, or refer to that slide in the text")
                seen.setdefault(sig, n)
                if len(flat) >= 4:
                    seen.setdefault((kind, flat), n)
                    plotted.append((n, {round(float(v), 6) for v in flat if isinstance(v, (int, float))}))
            vals = [abs(float(v)) for se in series for v in se.get("values") or [] if isinstance(v, (int, float)) and v]
            hints = {m.group(0).lower() for cat in cats for m in UNIT_HINT.finditer(cat)}
            if len(hints) > 1 or (len(series) == 1 and vals and max(vals) / max(min(vals), 1e-9) > 40 and kind != "waterfall"
                                  and len(cats) <= 4):
                out.setdefault(n, []).append("chart mixes different measures or units in one series "
                                             f"({', '.join(cats[:4])}); show one measure in one unit, or use kpi_tiles "
                                             "for unrelated headline numbers")
            if kind == "line" and len(cats) < 4:
                out.setdefault(n, []).append(f"line chart has {len(cats)} points; use a column chart for fewer than 4 periods")
            if kind in ("stacked_column", "stacked_bar", "pct_stacked_column") and len(cats) < 2:
                out.setdefault(n, []).append("stacked chart with one category is unreadable; use a bar chart of the parts, "
                                             "sorted, with the key part highlighted")
            if len(series) == 1 and len(cats) < 2 and kind != "waterfall":
                out.setdefault(n, []).append("chart with a single bar shows nothing; use kpi_tiles or add comparators")
            periods = [bool(re.fullmatch(r"(?:FY)?\s*(?:19|20)\d\d\s*[A-Za-z ]{0,6}", cat.strip())) for cat in cats]
            two = [v for v in (series[0].get("values") or []) if isinstance(v, (int, float))] if series else []
            if len(series) == 1 and len(cats) == 2 and all(periods) and kind not in ("waterfall", "range") \
                    and not c.get("cagr") and len(two) == 2 and abs(two[1] - two[0]) < 0.2 * max(map(abs, two)):
                out.setdefault(n, []).append(
                    f"chart plots one measure for only two periods ({cats[0]}, {cats[1]}) that barely differ: two "
                    "near-equal bars say no more "
                    "than the sentence beside them. Chart a series the facts give for 3 or more periods, or a "
                    "comparison across peers or segments; else give the two figures as a stat with the change")
            for se in series:
                v = [x for x in se.get("values") or [] if isinstance(x, (int, float))]
                if len(series) > 1 and len(v) >= 3 and len(set(v)) == 1:
                    out.setdefault(n, []).append(
                        f"series '{se.get('name') or ''}' is {v[0]:g} in every period: a flat line carries no "
                        "information; drop it from the chart and state the figure in the text or a label")
            if kind == "range" or s.get("archetype") == "football_field":
                kind = "range"
                if len(cats) < 2:
                    out.setdefault(n, []).append(
                        f"a football field with {len(cats)} method is not a valuation range; it needs >= 2 methods "
                        "(ideally 3+) in the same unit as the offer; with fewer, state the one range in the text")
            if kind != "range":
                pct = [bool(re.search(r"%|percent|\bpp\b", cat, re.I)) for cat in cats]
                if any(pct) and not all(pct):
                    out.setdefault(n, []).append(
                        f"chart puts a percentage ({cats[pct.index(True)]}) on the same axis as amounts "
                        f"({cats[pct.index(False)]}); one chart, one unit: state the percentage in the text or a "
                        "stat, and chart only the comparable amounts")
                qtr = [bool(re.search(r"\bQ[1-4]\b|\bH[12]\b|quarter", cat, re.I)) for cat in cats]
                ann = [bool(re.search(r"\bFY|\bfull[- ]year|annual|^\s*(19|20)\d\dE?\s*$", cat, re.I)) for cat in cats]
                if any(qtr) and any(ann):
                    out.setdefault(n, []).append(
                        f"chart mixes quarterly and annual figures ({', '.join(cats[:4])}); a quarter next to a full "
                        "year is not comparable: chart one period type, and give the annual figure in the text")
            missing = [cats[i] if i < len(cats) else str(i) for se in series
                       for i, v in enumerate(se.get("values") or [])
                       if not isinstance(v, (int, float)) and kind != "line"]
            if missing:
                out.setdefault(n, []).append(
                    f"chart has no value for {', '.join(map(str, missing[:4]))}; never draw an empty bar: chart only "
                    "categories the facts give a number for (>= 3), or switch to an archetype that fits what is known "
                    "(kpi tiles, argument) and fill the slide with the evidence that exists")
    for n, figs in tile_sets:                            # big numbers that are another slide's chart, re-read
        for m, vals in plotted:
            if m != n and all(round(f, 6) in vals for f in figs):
                out.setdefault(n, []).append(
                    f"the big numbers repeat the values the chart on slide {m} plots: the reader sees that exhibit "
                    "twice. Give this slide its own evidence, or make the point in words that refer to that slide")
                break
    return out


_CONSTS = {1.0, 2.0, 4.0, 12.0, 100.0, 1000.0}


def _safe_eval(formula: str):
    """Arithmetic only: numbers, + - * /, parentheses. Returns (value, literals) or raises ValueError."""
    import ast
    tree = ast.parse(formula.replace(",", "").replace("×", "*").replace("÷", "/").replace("−", "-"), mode="eval")
    lits: list[float] = []

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            lits.append(float(n.value))
            return float(n.value)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            v = ev(n.operand)
            return -v if isinstance(n.op, ast.USub) else v
        if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            a, b = ev(n.left), ev(n.right)
            return {ast.Add: a + b, ast.Sub: a - b, ast.Mult: a * b}.get(type(n.op)) if not isinstance(n.op, ast.Div) \
                else a / b
        raise ValueError("only numbers, + - * / and parentheses")
    return ev(tree), lits


@a_check(lambda: ({}, {}))
def _calc_sources(s: dict, cid, known: dict) -> list[str]:
    """The facts cited in the same place as calc `cid`: what it is worked out from, when the writer named none."""
    out: list[str] = []

    def walk(node):
        if isinstance(node, dict):
            for k in ("prov", "title_prov"):
                if isinstance(node.get(k), list) and cid in node[k]:
                    out.extend(x for x in node[k] if x != cid and x in known and not known[x].get("calc") and x not in out)
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(s)
    return out[:6]


def verify_calcs(slides, facts, rules) -> tuple[dict[int, list[dict]], dict[int, list[str]]]:
    """Each slide's "calcs" are recomputed: every literal must be a number in the facts it cites (or a small
    constant), and the stated value must match the result as rounded. Verified calcs become facts the slide can cite
    (ids made unique per slide: S2C1); the rest are failures sent back to the writer."""
    ignore = re.compile(rules["pptx"]["provenance"]["ignore_numbers"])
    by_id = {f["id"]: f for f in facts if not f.get("agent_asserted")}   # an unsourced line is never trusted
    ok_out: dict[int, list[dict]] = {}
    bad_out: dict[int, list[str]] = {}
    for n, s in enumerate(slides, 1):
        calcs = [c for c in s.get("calcs") or [] if isinstance(c, dict)]
        opts = [o for o in s.get("options") or [] if isinstance(o, dict) and str(o.get("value") or "").strip()]
        if not calcs and not opts:
            continue
        ren = {}
        for o in opts:                                        # O1 -> S<n>O1: a choice put to the board, not a claim
            oid = str(o.get("id") or "")
            if oid and not re.match(r"S\d+O", oid):
                ren[oid] = f"S{n}{oid if oid.startswith('O') else 'O' + oid}"
                o["id"] = ren[oid]
        for c in calcs:                                       # C1 on every slide -> S<n>C1, prov rewritten to match
            cid = str(c.get("id") or "")
            if cid and not re.match(r"S\d+C", cid):
                ren[cid] = f"S{n}{cid if cid.startswith('C') else 'C' + cid}"
                c["id"] = ren[cid]
        if ren:
            def fix(node):
                if isinstance(node, dict):
                    for k in ("prov", "title_prov", "from"):
                        if isinstance(node.get(k), list):
                            node[k] = [ren.get(x, x) for x in node[k]]
                    for v in node.values():
                        fix(v)
                elif isinstance(node, list):
                    for v in node:
                        fix(v)
            fix(s)
        local = dict(by_id)
        for o in opts:                                        # options are labelled as choices on the page and in notes
            if not _numbers(str(o.get("value")), None):
                bad_out.setdefault(n, []).append(f"option {o.get('id')}: value '{o.get('value')}' has no number")
                continue
            fact = {"id": o.get("id"), "text": f"{o['value']} (option for the board to choose: "
                    f"{str(o.get('label') or 'a choice, not a fact')[:120]})", "option": True}
            local[fact["id"]] = fact
            ok_out.setdefault(n, []).append(fact)
        for c in calcs:
            cid, formula, value = c.get("id"), str(c.get("formula") or ""), str(c.get("value") or "")
            src = [x for x in c.get("from") or [] if x in local]
            if not src:                                      # the facts the line beside it cites hold the figures: "100 - 78"
                src = _calc_sources(s, cid, local)           # with none named took a right, sourced line off the page
                if src:
                    c["from"] = src
            try:
                res, lits = _safe_eval(formula)
            except Exception as e:                               # noqa: BLE001
                bad_out.setdefault(n, []).append(f"calc {cid} '{formula}': not plain arithmetic ({e})")
                continue
            pool = [(abs(v), u) for x in src for _, v, u in _numbers(local[x]["text"], None)]   # every number the fact
            # gives is a source (the ignore pattern is for page text: '92 to 151' lost its 92, a live relay build)
            stray = [f"{v:g}" for v in lits if abs(v) not in _CONSTS
                     and not any(_same_number(f"{v:g}", abs(v), "", fv, fu) or _same_number(f"{v:g}", abs(v), "", fv, "")
                                 for fv, fu in pool)]
            if not src or stray:
                bad_out.setdefault(n, []).append(
                    f"calc {cid} '{formula}': " + (f"{', '.join(stray)} not in the cited facts {', '.join(src)}"
                                                   if src else "cites no facts (from: [fact ids])"))
                continue
            nums = _numbers(value, ignore) or _numbers(value, None)
            if not nums:
                bad_out.setdefault(n, []).append(f"calc {cid}: value '{value}' has no number")
                continue
            raw, v, u = nums[0]
            pct = u in ("%", "pp")                               # a formula may or may not carry the *100 itself
            if not any(_same_number(raw, v, u, abs(r), u if pct else "") for r in ((res, res * 100) if pct else (res,))):
                bad_out.setdefault(n, []).append(f"calc {cid}: '{formula}' = {res:,.4g}, not {value}; fix the value "
                                                 "or the formula")
                continue
            fact = {"id": cid, "text": f"{value} (calculated: {formula}; from {', '.join(src)})", "calc": True}
            local[cid] = fact
            ok_out.setdefault(n, []).append(fact)
    return ok_out, bad_out


def _strings(node, where=""):
    if isinstance(node, str):
        yield where, node
    elif isinstance(node, dict):
        for k, v in node.items():
            if k not in ("prov", "notes", "chart", "charts", "node", "id", "archetype", "layout", "look", "kind",
                         "title_prov", "highlight_categories", "type", "icon"):
                yield from _strings(v, f"{where}.{k}" if where else k)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _strings(v, f"{where}[{i}]")


_TIE_STOP = {"of", "is", "at", "the", "a", "an", "and", "to", "on", "in", "its", "for", "by", "with", "from", "was",
             "are", "be", "this", "that", "only", "about", "around", "just", "now", "still", "after-tax", "pre-tax"}


PER_SHARE = {"dividend", "dividends", "payout", "price", "eps", "earnings", "buyback", "return", "distribution",
             "book", "value", "cash"}


CONSISTENCY_RECOMPUTE = """ Recompute derived figures from the deck's own inputs and flag any that disagree: a
per-share amount times the share count against the stated total, a quarterly figure times four against the annual
one, a total divided by shares against the per-share figure ("$1.47 a quarter on 443.1M shares" is about $2.6B a year,
not $2.46B)."""   # opt in with MH_CONSISTENCY_RECOMPUTE=1: it adds to the consistency prompt, never replaces it

CONSISTENCY = """You check a board deck for figures that disagree. Below is every line a reader sees, slide by slide,
including footnotes and chart values. List each place where the SAME quantity (same metric, entity and period) is
given different values on different lines or slides, where a footnote or label contradicts a figure or chart value,
or where one figure is shown at different precisions that change its value (1.9% on one page, 1.88% on another: pick
one). Trailing zeros are not a conflict: 2% and 2.0%, 4 and 4.0 are the same value (a chart shows every bar at one
precision); neither is "twice" against 2.1x when the line rounds the multiple in words. Also flag two
statements of the SAME effect that reach different conclusions (each $1B "adds 4 cents of EPS" on one slide and nets
"-3 cents a share" on another; "funded from cash" on one, "needs debt" on another): say which statement the deck's own
figures support. Do not flag different quantities that merely look alike. Return ONLY JSON:
{"conflicts": [{"slides": [<slide numbers>], "quantity": "<what is measured>", "values": ["<as written>", ...],
"use": "<that one value exactly as it should be written, e.g. $6.93B>",
"fix": "<the one value to use everywhere and why, from the deck's own figures>"}]}  ([] when every figure agrees)"""
_NUMTOK = re.compile(r"^[$€£]?-?\d[\d,]*(?:\.\d+)?\s?(?:%|pp|x|bn|[BMK])?$")


def _same_figure(a: str, b: str, rel: float = 0.03) -> bool:
    """Two tokens that can be one figure written two ways: the same unit and within 3% ($6.92B and $6.93B, 1.88% and
    1.9%). 0.0.37: the checker called a 12-15% volume forecast and a 6.9% reported quarter one quantity, and the
    replace wrote "12-6.9%" on the Edita deck; values that far apart are a finding for the writer, never a swap."""
    def parts(t):
        m = re.search(r"-?\d[\d,]*(?:\.\d+)?", t)
        if not m:
            return None, ""
        try:
            v = float(m.group(0).replace(",", ""))
        except ValueError:
            return None, ""
        return v, re.sub(r"[\d,.\s-]", "", t).lower()
    va, ua = parts(a)
    vb, ub = parts(b)
    if va is None or vb is None or (ua != ub and ua and ub):   # a bare "3.4" may take the unit of "$3.4B"
        return False
    return abs(va - vb) <= rel * max(abs(va), abs(vb), 1e-9)


def unify_figures(slides, client, models: list[str], task_id: str = "consistency", near: bool = False) -> list[str]:
    """Apply the checker's mechanical fixes before a render: where it names the one value to use and the others are
    plain figures ($6.92B for $6.93B, 1.9% for 1.88%), those exact tokens are replaced on the slides it names, in
    reader-facing text only (never chart data or notes). Returns what was replaced."""
    consistency_checks(slides, client, models, task_id, same_draw=near)        # fills the cache for this text
    got = _CONSISTENCY_CACHE.get(_consistency_key(slides)) or _near_read(_consistency_text(slides)) or {}
    done = []
    for c in got.get("conflicts") or []:
        use = str(c.get("use") or "").strip() if isinstance(c, dict) else ""
        if not _NUMTOK.match(use):
            continue
        olds = [str(v).strip() for v in c.get("values") or [] if _NUMTOK.match(str(v).strip()) and str(v).strip() != use
                and _same_figure(str(v).strip(), use)]
        ns = {int(x) for x in c.get("slides") or [] if str(x).isdigit() and 1 <= int(x) <= len(slides)}
        for v in olds:
            at = use.find(v)                                       # "52" -> "52%", "3.4" -> "$3.4B": never again
            head, tail = (use[:at], use[at + len(v):]) if at >= 0 else ("", "")   # where it already reads $3.4B
            pat = re.compile(r"(?<![\d.,])" + re.escape(v) + r"(?![\d])")

            def one(m, head=head, tail=tail):
                t_ = m.string
                if at >= 0 and t_[max(0, m.start() - len(head)):m.start()] == head and \
                        t_[m.end():m.end() + len(tail)] == tail:
                    return m.group(0)
                return use

            def sub(node):
                if isinstance(node, str):
                    return pat.sub(one, node)
                if isinstance(node, list):
                    return [sub(x) for x in node]
                if isinstance(node, dict):
                    return {k: (x if k in ("chart", "charts", "notes", "prov", "title_prov", "calcs", "options")
                                else sub(x)) for k, x in node.items()}
                return node
            for n in ns:
                if slides[n - 1].get("fixed"):
                    continue
                new = sub(slides[n - 1])
                if new != slides[n - 1]:
                    slides[n - 1].clear()
                    slides[n - 1].update(new)
                    done.append(f"slide {n}: {v} -> {use}")
    return done


def _stable_key(text: str) -> str:
    """A cache key that is the same in every process: a resumed build reads the checks its first run already paid for
    (str hash() changes from one Python process to the next)."""
    import hashlib
    return hashlib.sha1(text.encode("utf-8", "surrogatepass")).hexdigest()


def _consistency_key(slides) -> str:
    return _stable_key(_consistency_text(slides))
_CONSISTENCY_CACHE: dict[str, dict] = {}
_LAST_READ: dict = {}                                    # the last deck a model read for figures that disagree: its lines, its key


def _near_read(text: str) -> dict | None:
    """The findings of the read made just before this draw, for a text the tidy steps changed in a few lines (a source
    line, a trimmed repeat): the deck was read twice per draw, two to four minutes each on a model that thinks at length.
    A conflict counts only while two of its values are still on the slides."""
    old, new = _LAST_READ.get("lines") or set(), set(text.splitlines())
    if not old or len(old ^ new) > 0.3 * len(old | new):
        return None
    got = _CONSISTENCY_CACHE.get(_LAST_READ.get("key")) or {}
    return {**got, "conflicts": [c for c in got.get("conflicts") or [] if isinstance(c, dict)
                                 and sum(str(v).strip() in text for v in c.get("values") or []) >= 2]}


def _consistency_prompt() -> str:
    if os.environ.get("MH_CONSISTENCY_RECOMPUTE") != "1":
        return CONSISTENCY
    head, sep, tail = CONSISTENCY.partition(" Do not flag different quantities")
    return head + CONSISTENCY_RECOMPUTE + sep + tail


@a_check(dict)
def consistency_checks(slides, client, models: list[str], task_id: str = "consistency", same_draw=False,
                       wait: float | None = None) -> dict[int, list[str]]:
    """One metric, one value, across lines, footnotes and charts: a cheap model reads the whole deck once (cached on
    its text) and lists disagreements the regex tie check cannot key (different wording, a footnote against a chart
    label). Each conflict goes to every slide it names after the first, as a failure the writer must fix."""
    if client is None or not models or os.environ.get("FORGE_CONSISTENCY", "1") == "0":
        return {}
    text = _consistency_text(slides)
    if not text:
        return {}
    key = _stable_key(text)
    if key not in _CONSISTENCY_CACHE:
        _harvest_read()
        got = _near_read(text) if same_draw else None
        if got is None:
            if not (_READ.get("thread") and _READ["thread"].is_alive()):
                _start_read(client, models, text, key, task_id)
            if wait is None:
                wait = float(os.environ.get("MH_DECK_READ_WAIT_S") or READ_WAIT_S)
            _harvest_read(wait)
            if key in _CONSISTENCY_CACHE:
                return _conflict_msgs(_CONSISTENCY_CACHE[key], len(slides))
            return _conflict_msgs(_near_read(text) or {}, len(slides))       # still reading: the next draw takes it up
        _CONSISTENCY_CACHE[key] = got or {}
    _LAST_READ.update(key=key, lines=set(text.splitlines()))
    return _conflict_msgs(_CONSISTENCY_CACHE[key], len(slides))


# The deck-wide read of its figures runs beside the drawing (0.0.52). It took one to four and a half minutes a time on a
# model that thinks at length, and every draw waited for it: over half of a 44-minute build. A draw now waits READ_WAIT_S
# for it at most, goes on, and the next draw takes up what it found.
READ_WAIT_S = 30
_READ: dict = {}


def _start_read(client, models: list[str], text: str, key: str, task_id: str) -> None:
    import contextvars
    import threading
    box: dict = {}

    def go():
        for m in models:
            try:
                box["got"] = _call(client, m, _consistency_prompt(), text[:40000], task_id, max_tokens=3000)
                return
            except Exception:  # noqa: BLE001 - a checker that cannot run adds nothing
                continue
        box["got"] = {}
    ctx = contextvars.copy_context()
    t = threading.Thread(target=lambda: ctx.run(go), daemon=True, name="deck-figure-read")
    _READ.update(thread=t, box=box, key=key, lines=set(text.splitlines()))
    t.start()


def _harvest_read(wait: float = 0.0) -> None:
    """Take up a read that has ended (or ends within `wait` seconds)."""
    t = _READ.get("thread")
    if t is None:
        return
    t.join(max(0.0, wait))
    if "got" in _READ["box"]:
        _CONSISTENCY_CACHE[_READ["key"]] = _READ["box"]["got"] or {}
        _LAST_READ.update(key=_READ["key"], lines=_READ["lines"])
        _READ.clear()
    elif not t.is_alive():
        _READ.clear()


def _consistency_text(slides) -> str:
    from engines.forge.render import normalize
    pages = []
    for n, sl in enumerate(slides, 1):
        if sl.get("archetype") in ("section_divider", "agenda"):
            continue
        nz = normalize(sl)
        lines_ = [t for _, t in _strings(nz) if re.search(r"\d", t)]
        for c in [sl.get("chart")] + [p.get("chart") for p in sl.get("parts") or [] if isinstance(p, dict)]:
            if isinstance(c, dict):
                for se in c.get("series") or []:
                    if not isinstance(se, dict):
                        continue
                    lines_.append("chart " + str(se.get("name", "")) + ": " + ", ".join(
                        f"{k} = {v}" for k, v in zip(c.get("categories") or [], se.get("values") or [])))
        if lines_:
            pages.append(f"Slide {n}:\n" + "\n".join(f"- {re.sub(r'[*^]', '', t)}" for t in lines_))
    return "\n\n".join(pages)


def _conflict_msgs(got: dict, n_slides: int) -> dict[int, list[str]]:
    out: dict[int, list[str]] = {}
    for c in (got.get("conflicts") or [])[:12]:
        if not isinstance(c, dict):
            continue
        ns = sorted({int(x) for x in c.get("slides") or [] if str(x).isdigit() and 1 <= int(x) <= n_slides})
        q = str(c.get("quantity") or "")
        yrs = set(re.findall(r"\b(?:19|20)\d\d\b", q))
        vs = [str(v) for v in c.get("values") or [] if re.search(r"\d", str(v))]   # "trails peers (no figure)": none
        if yrs:                                            # "$97M (2026 EBITDA plan)" is not a 2025 EBITDA figure
            vs = [v for v in vs if not (set(re.findall(r"\b(?:19|20)\d\d\b", v)) - yrs)
                  or set(re.findall(r"\b(?:19|20)\d\d\b", v)) & yrs]
        num = {re.sub(r"[^\d.]", "", re.split(r"\s\(", v)[0]).rstrip(".") for v in vs}
        bare = any(re.fullmatch(r"\s*\d[\d,.]*\s*", re.split(r"\s\(", v)[0]) for v in vs)
        if len(num) < 2 and bare:                          # "64%" and the chart's 64: one figure, a chart plots
            continue                                       # the number without its unit
        raw = [re.sub(r"[\s*]", "", v).lower() for v in vs]
        if len(set(raw)) < 2 or re.search(r"\bno (?:conflict|disagreement|change needed)\b|\bconsistent\b",
                                          str(c.get("fix", "")), re.I):
            continue                                       # the model listed a figure that agrees with itself
        vals = ", ".join(vs)
        msg = (f"{c.get('quantity', 'a figure')} is given as {vals} across slides {', '.join(map(str, ns))}; use one "
               f"value and one precision everywhere: {c.get('fix', '')}")[:400]
        for n in (ns[1:] or ns):
            out.setdefault(n, []).append(msg)
    return out


_AMT = r"(\$\s?\d[\d,]*(?:\.\d+)?\s?(?:B|bn|billion|M|m|million|K)?\b|\d[\d,]*(?:\.\d+)?\s?%)"
_ARITH = re.compile(_AMT + r"[^.;$%\d]{0,40}?\b(less|minus|after paying|after|funds|covers|pays for|plus|and)\b[^.;$%\d]{0,40}?"
                    + _AMT + r"[^.;$%\d]{0,50}?\b(leaves|leaving|left|is|are|=|equals|gives|giving|totals?|to)\b"
                    r"[^.;$%\d]{0,25}?" + _AMT, re.I)


def _amount(t: str):
    """($ value in billions or % value, kind) for a figure as written, or None."""
    t = t.replace(",", "").strip()
    m = re.match(r"(\$)?\s?(\d+(?:\.\d+)?)\s?(B|bn|billion|M|m|million|K|%)?$", t, re.I)
    if not m:
        return None
    v, u = float(m.group(2)), (m.group(3) or "").lower()
    if u == "%":
        return v, "%"
    if not m.group(1):
        return None
    return v * {"m": 1e-3, "million": 1e-3, "k": 1e-6}.get(u, 1.0), "$"


@a_check(dict)
def arith_checks(slides) -> dict[int, list[str]]:
    """Arithmetic stated in prose must hold: "$15.82B funds $7.5B capex and leaves $6B" is wrong ($8.32B) and a
    reviewing MD circles it first. A less/minus/funds/covers B leaves C, and A plus B is C, are checked to the
    rounding shown; the slide fails with the right figure."""
    from engines.forge.render import normalize
    out: dict[int, list[str]] = {}
    for n, sl in enumerate(slides, 1):
        if sl.get("fixed"):
            continue
        for _, t in _strings(normalize(sl)):
            for m in _ARITH.finditer(re.sub(r"\*\*|\^\d+", "", t)):
                a, op, b, c = _amount(m.group(1)), m.group(2).lower(), _amount(m.group(3)), _amount(m.group(5))
                if not (a and b and c) or len({a[1], b[1], c[1]}) != 1:
                    continue
                if op == "and" and m.group(4).lower() not in ("is", "are", "=", "equals", "totals", "total", "gives"):
                    continue
                want = a[0] + b[0] if op in ("plus", "and") else a[0] - b[0]
                dec = len((re.search(r"\.(\d+)", m.group(5)) or [None, ""])[1])
                tol = max(0.5 * 10 ** -dec * (1 if c[1] == "%" else 1), 0.006 * abs(want))
                if abs(want - c[0]) > tol + 1e-9:
                    unit = "%" if c[1] == "%" else "B"
                    shown = f"{want:,.{max(dec, 1 if unit == 'B' else 0)}f}{unit}" if unit == "%" else \
                        f"${want:,.{max(dec, 2)}f}B"
                    out.setdefault(n, []).append(
                        f"arithmetic in the text does not hold: '{m.group(0).strip()[:120]}' - {m.group(1)} "
                        f"{'+' if op in ('plus', 'and') else '-'} {m.group(3)} is {shown}, not {m.group(5)}. Fix the "
                        "figure (or add the missing step as a calc) so every sum on the page adds up")
    return out


_MONEY = r"\$\s?\d[\d,]*(?:\.\d+)?\s?(?:B|bn|billion|M|m|million|K|k)?\b"
_TIMES = re.compile(rf"({_MONEY})(?:\s+[\w-]+){{0,6}}?\s+(?:times|multiplied by|x)\s+(?:the\s+|a\s+)?(?:[\w-]+\s+){{0,3}}?"
                    rf"(\d+(?:\.\d+)?)\s?x\b(?:\s+[\w-]+){{0,5}}?\s+(?:is|gives|equals|=|implies|comes to|makes)\s+"
                    rf"(?:about\s+|roughly\s+|around\s+|c\.\s?|some\s+)?({_MONEY})", re.I)
_WORTH = re.compile(rf"({_MONEY})[^.;:$]{{0,40}}?,?\s+(?:worth|valued at|a value of)\s+(?:about\s+|roughly\s+)?({_MONEY})\s+"
                    rf"at\s+(?:the\s+|a\s+)?(?:[\w-]+\s+){{0,3}}?(\d+(?:\.\d+)?)\s?x\b", re.I)


@a_check(dict)
def multiple_checks(slides) -> dict[int, list[str]]:
    """A multiple applied in prose must hold: "$97M of EBITDA times the 11.4x median is about $97M" (the Meridian deck)
    and "worth $97M at the 11.4x median" are wrong ($1,106M). Checked to 5%; the slide fails with the right figure."""
    from engines.forge.render import normalize
    out: dict[int, list[str]] = {}
    for n, sl in enumerate(slides, 1):
        if sl.get("fixed"):
            continue
        for _, t in _strings(normalize(sl)):
            t = re.sub(r"\*\*|\^\d+", "", t)
            hits = [(m.group(1), m.group(2), m.group(3), m.group(0)) for m in _TIMES.finditer(t)]
            hits += [(m.group(1), m.group(3), m.group(2), m.group(0)) for m in _WORTH.finditer(t)]
            for base, mult, res, said in hits:
                a, c = _qty(base), _qty(res)
                if not (a and c) or a[0] <= 0:
                    continue
                want = a[0] * float(mult)
                if abs(want - c[0]) > 0.05 * want:
                    shown = f"${want / 1e9:,.2f}B" if want >= 1e9 else f"${want / 1e6:,.0f}M"
                    out.setdefault(n, []).append(
                        f"a multiple in the text does not hold: '{said.strip()[:120]}' - {base.strip()} x {mult}x is "
                        f"about {shown}, not {res.strip()}. Fix the figure so the multiple and the value agree")
    return out


_AT_MULT = re.compile(r"\b(?:at|x|times)\s+(?:the\s+)?(\d+(?:\.\d+)?)\s?x\b", re.I)
_BASE_METRIC = re.compile(r"\b(ebitda|ebit|ebita|revenue|sales|earnings|net income|profit|cash flow|fcf|nav|book value)\b",
                          re.I)
_HEAD_SCALE = re.compile(r"\(\s*\$?\s?(B|bn|M|m|mm|K|k)\s*\)|\$\s?(bn|m|mm|k)\b", re.I)


def _head_scale(h: str) -> float:
    m = _HEAD_SCALE.search(h or "")
    u = (m.group(1) or m.group(2) or "").lower() if m else ""
    return {"b": 1e9, "bn": 1e9, "m": 1e6, "mm": 1e6, "k": 1e3}.get(u, 1.0)


def _cell_amount(cell, head: str) -> float | None:
    q = _qty(cell)
    if not q or "[GAP" in str(cell):
        return None
    txt = str(cell.get("text") if isinstance(cell, dict) else cell)
    scaled = re.search(r"\d\s?(B|bn|billion|M|m|million|MM|K|k)\b", txt)
    return q[0] if scaled else q[0] * _head_scale(head)


@a_check(dict)
def table_multiple_checks(slides) -> dict[int, list[str]]:
    """A table column headed "Equity value at 11.4x ($M)" must be its base column times 11.4 on every row: the
    Meridian downside row showed $88M of EBITDA and the plan's $1,106M beside it (88 x 11.4 is $1,003M). The base
    is the nearest column to the left named for a metric (EBITDA, revenue, earnings ...). Checked to 3%."""
    from engines.forge.render import normalize
    out: dict[int, list[str]] = {}
    for n, sl in enumerate(slides, 1):
        if not isinstance(sl, dict) or sl.get("fixed"):
            continue
        ns = normalize(sl)
        tables = [ns["table"]] if isinstance(ns.get("table"), dict) else []
        for prt in ns.get("parts") or []:
            if isinstance(prt, dict) and prt.get("type") == "table":
                tables.append(prt["table"] if isinstance(prt.get("table"), dict) else prt)
        for t in tables:
            heads = [str(c.get("text") if isinstance(c, dict) else c or "") for c in t.get("columns") or []]
            for j, h in enumerate(heads):
                m = _AT_MULT.search(h)
                if not m:
                    continue
                base = next((i for i in range(j - 1, -1, -1) if _BASE_METRIC.search(heads[i]) and not
                             _AT_MULT.search(heads[i])), None)
                if base is None:
                    continue
                mult = float(m.group(1))
                for r in t.get("rows") or []:
                    if not isinstance(r, list) or len(r) <= max(j, base):
                        continue
                    a, c = _cell_amount(r[base], heads[base]), _cell_amount(r[j], h)
                    if a is None or c is None or a <= 0:
                        continue
                    want = a * mult
                    if abs(want - c) > 0.03 * want:
                        lab = re.sub(r"\*\*", "", str(r[0].get("text") if isinstance(r[0], dict) else r[0]))[:40]
                        sc = _head_scale(h)
                        shown = (f"{want / sc:,.0f}" if sc > 1 and not re.search(r"\d\s?[MBK]", str(r[j]))
                                 else (f"${want / 1e9:,.2f}B" if "B" in str(r[j]) else f"${want / 1e6:,.0f}M"))
                        out.setdefault(n, []).append(
                            f"table row '{lab}': '{heads[j]}' must be '{heads[base]}' x {m.group(1)}x, so "
                            f"{str(r[base]).strip()} gives about {shown}, not {str(r[j]).strip()}. Fix the cell, or "
                            "the base figure, so every row holds the multiple its header states")
    return out


_RNUM = r"(\d[\d,]*(?:\.\d+)?)\s?(B|bn|billion|M|m|million|K|k)?"
_FACT_RANGE = re.compile(rf"([A-Za-z][A-Za-z /&'-]{{2,60}}?)\s+\$?\s?{_RNUM}\s*(?:to|-|\u2013|\u2014)\s*\$?\s?{_RNUM}"
                         r"(?![\d.]*\s?(?:x|%|bp|times)\b)", re.I)
_SLIDE_RANGE = re.compile(rf"\$\s?{_RNUM}\s*(?:to|-|\u2013|\u2014)\s*\$?\s?{_RNUM}\b(?!\s?(?:x|%))", re.I)
_RANGE_STOP = {"the", "and", "of", "value", "values", "equity", "method", "methods", "valuation", "by", "for", "from",
               "range", "between", "at", "is", "are", "give", "gives", "with", "on", "in", "a", "an", "to"}
_RANGE_ALIAS = {"dcf": "discounted cash flow", "comps": "comparables", "trading multiples": "trading comparables"}
_RANGE_SCALE = {"b": 1e9, "bn": 1e9, "billion": 1e9, "m": 1e6, "million": 1e6, "k": 1e3}


def _rwords(t: str) -> set[str]:
    t = t.lower()
    for a, b in _RANGE_ALIAS.items():
        t = re.sub(rf"\b{a}\b", b, t)
    return {w[:-1] if w.endswith("s") and len(w) > 4 else w for w in re.findall(r"[a-z][a-z-]+", t)
            if w not in _RANGE_STOP and len(w) > 2}


def _fact_ranges(facts) -> list[tuple[str, set, float, float, str]]:
    """Labelled money ranges in the facts: "trading comparables 1,050 to 1,240" under "($M)" ->
    ('trading comparables', {...}, 1.05e9, 1.24e9, 'F8')."""
    out = []
    for f in facts or []:
        text = str(f.get("text") or "") if isinstance(f, dict) else str(f)
        head = text.split(":")[0] if text.count(":") > 1 else text.split(":")[0] if ":" in text[:120] else ""
        hint = re.search(r"\$\s?(B|bn|billion|M|m|million|K)\b|(?:US)?\$\s?(?:in\s+)?(billion|million)s?", text)
        hint_s = _RANGE_SCALE.get(((hint.group(1) or hint.group(2)) if hint else "").lower(), None)
        body = text[len(head) + 1:] if head and head != text else text
        for seg in re.split(r"[;:]|(?<=\D)\.(?=\s)", body):
            for m in _FACT_RANGE.finditer(seg):
                if not ("$" in seg[m.start(2) - 3:m.start(2) + 1] or hint_s):
                    continue
                words = _rwords(m.group(1))
                if not words or (not (m.group(3) or m.group(5)) and all(
                        re.fullmatch(r"(19|20)\d\d", g) for g in (m.group(2), m.group(4)))):
                    continue                                 # "2025 to 2026" is a span of years, not a range
                u2 = (m.group(5) or m.group(3) or "").lower()
                u1 = (m.group(3) or m.group(5) or "").lower()
                lo = float(m.group(2).replace(",", "")) * _RANGE_SCALE.get(u1, hint_s or 1)
                hi = float(m.group(4).replace(",", "")) * _RANGE_SCALE.get(u2, hint_s or 1)
                out.append((m.group(1).strip(), words, lo, hi, (f.get("id") if isinstance(f, dict) else "") or ""))
    return out


def _shown_tol(num: str, unit: str | None) -> float:
    dec = len((re.search(r"\.(\d+)", num) or [None, ""])[1])
    return 0.5 * 10 ** -dec * _RANGE_SCALE.get((unit or "").lower(), 1)


@a_check(dict)
def range_checks(slides, facts) -> dict[int, list[str]]:
    """A money range shown under a method's name must be that method's range in the facts. The Meridian deck showed
    '$1.2B to $1.4B' under discounted cash flow and under trading comparables, both copied from the precedent range
    (the facts give 1,120 to 1,350 and 1,050 to 1,240). Checked to the precision shown."""
    from engines.forge.render import normalize
    known = _fact_ranges(facts)
    out: dict[int, list[str]] = {}
    if not known:
        return out
    for n, sl in enumerate(slides, 1):
        if sl.get("fixed"):
            continue
        norm = normalize(sl)
        texts = []
        for p in norm.get("parts") or []:
            if isinstance(p, dict) and p.get("type") in ("stats", "kpi_tiles", "benchmark_cards", "label_rows"):
                for it in p.get("items") or p.get("rows") or []:
                    if isinstance(it, dict):
                        texts.append(" ".join(str(it.get(k) or "") for k in ("value", "label", "lead", "text", "name")
                                              if isinstance(it.get(k), str)))
            if isinstance(p, dict) and isinstance(p.get("rows"), list) and p.get("type") == "table":
                texts += [" ; ".join(str(c.get("text", "") if isinstance(c, dict) else c) for c in r)
                          for r in p["rows"] if isinstance(r, list)]
        tab = norm.get("table")
        if isinstance(tab, dict):
            texts += [" ; ".join(str(c.get("text", "") if isinstance(c, dict) else c) for c in r)
                      for r in tab.get("rows") or [] if isinstance(r, list)]
        texts += [t for w, t in _strings(norm) if ".items[" not in w and ".rows[" not in w and not w.startswith("table")
                  and not w.startswith("_")]
        seen = set()
        for t in texts:
            t = re.sub(r"\*\*|\^\d+", "", t).lower()
            for x, y in _RANGE_ALIAS.items():
                t = re.sub(rf"\b{x}\b", y, t)
            rngs = [m for m in _SLIDE_RANGE.finditer(t)]
            if not rngs:
                continue
            labs = []                                        # (position, fact range) of every method named
            for k in known:
                pat = r"[\s-]+".join(re.escape(w) + r"[a-z]*" for w in re.findall(r"[a-z][a-z-]+", k[0].lower())
                                      if w not in _RANGE_STOP)
                labs += [((lm.start() + lm.end()) / 2, k) for lm in re.finditer(r"\b" + pat, t)] if pat else []
            if not labs:
                continue

            def gap(pos, m):                                 # distance in the same clause, else none
                lo, hi = sorted((int(pos), m.start() if pos < m.start() else m.end()))
                return None if re.search(r";|\.\s|\n", t[lo:hi]) else abs(hi - lo)
            for m in rngs:
                near = [(g, k) for pos, k in labs if (g := gap(pos, m)) is not None]
                if not near:
                    continue
                g, (label, words, lo, hi, fid) = min(near, key=lambda z: z[0])
                if any(gap(pos, o) is not None and gap(pos, o) < g for pos, k in labs if k[0] == label
                       for o in rngs if o is not m):
                    continue                                 # the label sits closer to another range: that one is its
                u1, u2 = m.group(2) or m.group(4), m.group(4) or m.group(2)
                slo = float(m.group(1).replace(",", "")) * _RANGE_SCALE.get((u1 or "").lower(), 1)
                shi = float(m.group(3).replace(",", "")) * _RANGE_SCALE.get((u2 or "").lower(), 1)
                if abs(slo - lo) <= _shown_tol(m.group(1), u1) + 0.005 * lo and \
                        abs(shi - hi) <= _shown_tol(m.group(3), u2) + 0.005 * hi:
                    continue
                key = (label.lower(), m.group(0))
                if key in seen:
                    continue
                seen.add(key)
                fmt = (lambda v: f"${v / 1e9:,.2f}B" if v >= 1e9 else f"${v / 1e6:,.0f}M")
                said = re.sub(r"(?<=\d)([bmk])\b", lambda z: z.group(1).upper(), m.group(0).strip())
                out.setdefault(n, []).append(
                    f"the range '{said}' "
                    f"is shown for {label.lower()}, but the facts give {label.lower()} "
                    f"{fmt(lo)} to {fmt(hi)}{f' ({fid})' if fid else ''}. Show each method's own range; do not copy "
                    "one method's figures onto another")
    return out


@a_check(dict)
def tile_checks(slides) -> dict[int, list[str]]:
    """Each tile in a row of figures carries its own number. The Meridian summary showed '$97M 2026 plan EBITDA' beside
    '$97M 2026 EBITDA at the precedent median' (that tile should have been the value, about $1,106M): one figure twice
    under two labels is either a wrong figure or a wasted tile."""
    out: dict[int, list[str]] = {}
    for n, sl in enumerate(slides, 1):
        if sl.get("fixed"):
            continue
        groups = [p.get("items") for p in sl.get("parts") or [] if isinstance(p, dict)
                  and p.get("type") in ("stats", "kpi_tiles", "benchmark_cards")]
        groups += [sl.get("stats")] if isinstance(sl.get("stats"), list) else []
        for items in groups:
            seen: dict[str, str] = {}
            for it in items or []:
                if not isinstance(it, dict):
                    continue
                v = re.sub(r"[\s*,]", "", str(it.get("value") or "")).lower()
                lab = str(it.get("label") or "").strip()
                if not re.search(r"\d", v):
                    continue
                if v in seen and seen[v].lower() != lab.lower():
                    out.setdefault(n, []).append(
                        f"two tiles show the same figure {it.get('value')}: '{seen[v][:60]}' and '{lab[:60]}'. Each "
                        "tile carries its own number; compute the one that is wrong (a multiple applied, a sum) or "
                        "replace the tile with a different fact")
                seen.setdefault(v, lab)
    return out


def _qty(cell) -> tuple[float, str] | None:
    """A table cell as (value, kind): '$3.0B' -> (3e9, '$'), '2.7M' or '2.7M shares' -> (2.7e6, 'n')."""
    if isinstance(cell, dict):                          # {"text"} or {"lead", "bullets"}: the lead is the value
        cell = cell.get("lead") or cell.get("text") or cell.get("value") or ""
    t = re.sub(r"\*\*|\^\d+", "", str(cell)).replace(",", "")
    m = re.search(r"(\$)?\s?(-?\d+(?:\.\d+)?)\s?(B|bn|billion|M|m|million|K|k)?\b", t)
    if not m:
        return None
    mult = {"b": 1e9, "bn": 1e9, "billion": 1e9, "m": 1e6, "million": 1e6, "k": 1e3}.get((m.group(3) or "").lower(), 1)
    return float(m.group(2)) * mult, "$" if m.group(1) else "n"


@a_check(dict)
def table_checks(slides) -> dict[int, list[str]]:
    """Option tables must be internally consistent: where a table has an amount column ($) and a shares column, every
    row implies one share price (amount / shares). '$3.0B retires 2.7M shares' beside '$4.0B retires 3.6M' is the
    MD's first circle. The writer gets the price the other rows imply and the share count it gives."""
    out: dict[int, list[str]] = {}
    for n, sl in enumerate(slides, 1):
        if sl.get("fixed"):
            continue
        tabs = [sl.get("table")] + [p.get("table") if isinstance(p.get("table"), dict) else p
                                    for p in sl.get("parts") or [] if isinstance(p, dict) and p.get("type") == "table"]
        for t in tabs:
            if not isinstance(t, dict):
                continue
            cols = [str(c if not isinstance(c, dict) else c.get("text", "")).lower() for c in t.get("columns") or []]
            si = next((i for i, c in enumerate(cols) if "share" in c and ("retire" in c or "bought" in c
                                                                             or "repurchas" in c)), None)
            if si is None:
                continue
            implied = []
            for r in t.get("rows") or []:
                cells = r if isinstance(r, list) else []
                if len(cells) <= si:
                    continue
                sh = _qty(cells[si])
                amt = next((q for j, c in enumerate(cells) if j != si and (q := _qty(c)) and q[1] == "$"
                            and q[0] >= 1e7), None)
                if sh and sh[1] == "n" and sh[0] > 0 and amt:
                    implied.append((amt[0] / sh[0], amt[0], cells))
            if len(implied) < 2:
                continue
            prices = sorted(x[0] for x in implied)
            mid = prices[len(prices) // 2]
            for price, amt, cells in implied:
                if abs(price - mid) / mid > 0.03:
                    out.setdefault(n, []).append(
                        f"table row '{' | '.join(str(c) for c in cells)[:90]}' implies a share price of ${price:,.0f} "
                        f"while the other rows imply ${mid:,.0f}; at ${mid:,.0f} that amount retires "
                        f"{amt / mid / 1e6:,.2f}M shares. Fix the row so every option uses one price")
    return out


@a_check(dict)
def tie_checks(slides) -> dict[int, list[str]]:
    """One metric, one value across the deck: '22.2% return on capital' on one slide and '21.8% return on capital' on
    another is the first thing a reviewing MD circles. Only rate metrics (returns, yields, margins, rates, costs of
    capital: the ones a company has one of), keyed on the two words either side of the figure plus any year in the
    clause; values that agree at the coarser precision shown (22% and 22.2%) are the same. The later slide fails."""
    from engines.forge.render import normalize
    rate = re.compile(r"\b(return|returns|yield|margin|rate|wacc|roic|roe|irr|hurdle|payout|coupon)\b")
    seen: dict[str, tuple[float, int, int, str]] = {}
    out: dict[int, list[str]] = {}
    for n, sl in enumerate(slides, 1):
        if sl.get("fixed"):
            continue
        for _, t in _strings(normalize(sl)):
            for clause in re.split(r"[;:!?()\n]|[.,](?=\s|$)|\s[-–]\s|\bvs\.?\b|\bversus\b|\bagainst\b|\bbeats?\b|\bthan\b",
                                   re.sub(r"\*\*", "", t)):
                hits = [(m, m.group(1), "%") for m in re.finditer(r"(-?\d+(?:\.\d+)?)%", clause)]
                hits += [(m, m.group(1).replace(",", ""), " per share") for m in
                         re.finditer(r"\$(\d[\d,]*(?:\.\d+)?)\s*(?:per|a)\s+share\b", clause)]
                for m, num, unit in hits:
                    if unit == "%" and (re.match(r"\s*(?:to|-|–)\s*-?\d+(?:\.\d+)?%", clause[m.end():])
                                        or re.search(r"\d%\s*(?:to|-|–)\s*$", clause[:m.start()])):
                        continue                           # "margin 14.1% to 16.8%": a change over time, not one value
                    yr = " ".join(re.findall(r"\b(?:19|20)\d\d\b", clause))
                    def words(txt):
                        return [w for w in re.findall(r"[a-z][a-z'-]*", txt.lower()) if w not in _TIE_STOP]
                    keys = []
                    after, before = words(clause[m.end():])[:2], words(clause[:m.start()])[-2:]
                    if unit == "%":
                        for ws in (after, before):
                            if len(ws) == 2 and rate.search(" ".join(ws)):
                                keys.append(" ".join(ws) + (f" {yr}" if yr else ""))
                    else:                                  # "$2.26 per share": what is paid or priced per share
                        near = words(clause[m.end():])[:3] + words(clause[:m.start()])[-3:][::-1]
                        near = ["dividend" if w in ("pay", "pays", "paid", "paying") else w for w in near]
                        what = [w for w in near if w in PER_SHARE][:1]
                        if what:
                            keys.append(f"{what[0]} per share" + (f" {yr}" if yr else ""))
                    dec = len(num.split(".")[1]) if "." in num else 0
                    v = float(num)
                    for key in keys:
                        if key not in seen:
                            seen[key] = (v, dec, n, num)
                            continue
                        v0, d0, n0, raw0 = seen[key]
                        d = min(dec, d0)
                        if n != n0 and round(v, d) != round(v0, d) and abs(v - v0) > 0.05:
                            u = "%" if unit == "%" else ""
                            num_, raw0_ = (num, raw0) if unit == "%" else (f"${num}", f"${raw0}")
                            msg = (f"'{key}' is {num_}{u} here but {raw0_}{u} on slide {n0}: one metric, one value across "
                                   "the deck (use the same fact or calc; if it really changed, name what changed)")
                            if msg not in out.get(n, []):
                                out.setdefault(n, []).append(msg)
    return out


@a_check(dict)
def prose_checks(slides) -> dict[int, list[str]]:
    """Sentences as the reader will see them (after gap removal): a phrase said twice in one title, unbalanced bold
    markers, a sentence ending on 'but'/'and', stacked punctuation, left-over placeholders."""
    from engines.forge.render import normalize
    out: dict[int, list[str]] = {}
    for n, s in enumerate(slides, 1):
        if s.get("fixed"):
            continue
        sn = normalize(s)
        title = re.sub(r"\*\*", "", str(sn.get("title") or "")).lower()
        w = re.findall(r"[a-z0-9$%.-]+", title)
        grams = [" ".join(w[i:i + 3]) for i in range(len(w) - 2)]
        rep = sorted({g for g in grams if grams.count(g) > 1})
        if rep:
            out.setdefault(n, []).append(f"title repeats itself ('{rep[0]}' twice); say it once")
        for where, t in _strings(sn):
            if t.count("**") % 2:
                out.setdefault(n, []).append(f"{where}: unbalanced ** bold markers in '{t[:60]}'")
            if re.search(r"\b(but|and|or|of|because|while)\s*[.!?]?\s*$", t.strip(), re.I) and len(t.split()) > 3:
                out.setdefault(n, []).append(f"{where}: sentence breaks off ('...{t.strip()[-40:]}'); finish it or cut it")
            if re.search(r"(?:^|[.;:]\s+)[A-Z][a-z]+\.\s*$", t.strip()) and len(t.split()) > 3:   # "... Franchise."
                out.setdefault(n, []).append(f"{where}: ends on a one-word fragment ('...{t.strip()[-30:]}'); "
                                             "finish the sentence or cut it")
            if re.search(r"[,;:]\s*[.!?]|\bTBD\b|\bXX+\b|lorem|\[\s*\]|\{\w+\}", t, re.I) \
                    or re.search(r"[$€£][XYZ]\b|\b(?:EUR|USD|GBP)\s?[XYZ]\b|\b[XYZ]\s?%|\b[XYZ]\s?(?:bp|pp)\b", t):
                out.setdefault(n, []).append(f"{where}: broken or placeholder text ('{t.strip()[:60]}')")
            ids = re.findall(r"\b(?:S\d+[OC]\d+|S\d{3,}|[FW]\d{1,3})\b", t)
            if ids and not where.startswith(("calcs", "options")) and not where.endswith((".from", ".prov")) \
                    and not re.search(r"\.from\[\d+\]$|prov\[\d+\]$", where):   # working data, never on the page                                            # the board cannot look up the deck's working ids
                out.setdefault(n, []).append(f"{where}: internal reference {', '.join(dict.fromkeys(ids))} in the "
                                             "text; name the figure or its source instead (ids belong in prov only)")
    return out


WORDS_LED = {"argument_only", "challenge_matrix", "text_matrix"}     # pages of words, however they are arranged
NO_VARIETY = {"cover", "section_divider", "agenda", "executive_summary", "closing", "next_steps", "end"}


def _form(s: dict) -> str:
    """The slide's visual form, for variety: its archetype, with a grid of only words counted as text-led."""
    a = s.get("archetype") or ""
    if a in ("bar_takeaway", "column_trend", "line_trend", "stacked_composition", "waterfall_bridge") and VG.enabled():
        return "chart_panel"                      # one composition whatever the kind: the chart beside its takeaway
    if a == "grid":
        kinds = sorted({str(p.get("type") or "text") for p in s.get("parts") or [] if isinstance(p, dict)})
        return "argument_only" if kinds and set(kinds) <= {"text", "callout", "quote"} else "grid:" + "+".join(kinds)
    return a


@a_check(dict)
def variety_checks(slides, charts: bool = True) -> dict[int, list[str]]:
    """What a partner sends back first: pages that all look the same. Two content slides in a row with the same
    form, or more than a third of the content slides led by words, each go back to the writer with the forms to
    choose from (chart from the facts, table, figures, 2x2, options vs criteria, process, timeline)."""
    out: dict[int, list[str]] = {}
    body = [(i, s) for i, s in enumerate(slides, 1) if isinstance(s, dict) and s.get("archetype") not in NO_VARIETY
            and not s.get("fixed")]
    forms = [_form(s) for _, s in body]
    ask = ("make this slide a different exhibit than its neighbours: a chart of the numeric facts (bar_takeaway, "
           "column_trend, waterfall_bridge), a table (table_focus), big figures beside a chart (grid with stats + "
           "chart), a 2x2 or options vs criteria (grid matrix2x2 / harvey), a process or timeline, or a benchmark")
    for k in range(1, len(body)):
        if forms[k] == forms[k - 1]:
            out.setdefault(body[k][0], []).append(
                f"slides {body[k - 1][0]} and {body[k][0]} use the same layout ({forms[k]}); {ask}")
    if not charts:
        ask = ("show this one another way, whichever suits it: a timeline, steps, one big number, two things side by side, a "
               "quote the request gives or cards")
        for i in list(out):
            out[i] = [f"slides {i - 1} and {i} use the same layout; {ask}"]
    words = [i for (i, _), f in zip(body, forms) if f in WORDS_LED] if charts else []
    if body and len(words) > max(1, len(body) // 3):
        for i in words[max(1, len(body) // 3):]:
            out.setdefault(i, []).append(f"{len(words)} of {len(body)} content slides are words with icons; {ask}")

    side = [i for i, s in body if s.get("archetype") in ("exhibit_argument", "bar_takeaway", "column_trend",
                                                         "line_trend", "waterfall_bridge")]
    for i in side[1:] if charts else []:               # a chart beside numbered cards, once per deck: on every chart
        out.setdefault(i, []).append(               # slide it reads as one generated template (blind review)
            f"slides {side[0]} and {i} both put a chart beside a column of points; give this one another "
            "composition: a grid with the chart across the top and 2-3 big figures (stats) or a from-to (shift) "
            "under it, two charts side by side with a so-what callout, a table, or a 2x2")

    def plots(s):
        return bool(s.get("chart") or s.get("charts") or any(isinstance(p, dict) and p.get("type") == "chart"
                                                             for p in s.get("parts") or []))
    charted = [i for i, s in body if plots(s)]
    if charts and len(body) >= 2 and len(charted) * 3 < len(body):  # at least a third of the content pages plot the facts
        need = -(-len(body) // 3) - len(charted)
        for i, s in [(i, s) for i, s in body if not plots(s)][:need]:
            out.setdefault(i, []).append(f"only {len(charted)} of {len(body)} content slides show a chart; make this "
                                         "one plot its numeric facts (bar_takeaway, column_trend, waterfall_bridge, "
                                         "benchmark, or a grid with a chart part) and keep the point in the title")
    seen: dict[str, int] = {}                          # a big number shown twice says nothing new the second time
    for i, s in body:
        if s.get("archetype") == "executive_summary":
            continue
        for p_ in s.get("parts") or []:
            if not isinstance(p_, dict) or p_.get("type") != "stats":
                continue
            for it in p_.get("items") or []:
                v = str((it or {}).get("value") or "").strip() if isinstance(it, dict) else ""
                if not v:
                    continue
                if v in seen and seen[v] != i:
                    out.setdefault(i, []).append(f"the big number {v} is already a big number on slide {seen[v]}; "
                                                 "show a different measure here, or drop it")
                seen.setdefault(v, i)
    return out


def _chart_unit(c: dict) -> str:
    u = str(c.get("unit") or "")
    if "%" in u:
        return "%"
    for pat, code in ((r"\bbn\b|\bB\b|billion", "bn"), (r"\bm\b|\bM\b|\bmm\b|million", "m"), (r"\bx\b|multiple", "x"),
                      (r"\bk\b|thousand", "k")):
        if re.search(pat, u):
            return code
    return ""


@a_check(dict)
def chart_fact_checks(slides, facts, rules) -> dict[int, list[str]]:
    """Every plotted value must be a figure in the facts (or the midpoint of a range the facts give): a chart is
    evidence, so a number drawn as a bar needs the same source as a number in a sentence. Catches invented
    football-field ranges and estimated bars that the text checks cannot see."""
    pool: list[tuple[float, str]] = []
    for f in facts:
        nums = _numbers(f["text"], None)                     # every figure a fact gives is a source ('92 to 151':
        pool += [(abs(v), u) for _, v, u in nums]            # the small-ordinal filter is for page text only)
        pool += [((abs(a[1]) + abs(b[1])) / 2, a[2] or b[2]) for a, b in zip(nums, nums[1:])]   # 13.0-13.3 -> 13.15
    out: dict[int, list[str]] = {}
    for n, s in enumerate(slides, 1):
        if s.get("fixed"):                                   # model pages are computed, not quoted
            continue
        charts = [c for c in ([s.get("chart")] + list(s.get("charts") or [])
                              + [p.get("chart") for p in s.get("parts") or [] if isinstance(p, dict)])
                  if isinstance(c, dict)]
        for c in charts:
            u = _chart_unit(c)
            label = " ".join(str(x or "") for x in (c.get("unit"), s.get("subtitle"), (s.get("exhibit") or {}).get("unit")
                                                     if isinstance(s.get("exhibit"), dict) else ""))
            per_share = bool(re.search(r"per share|/\s*sh\b|\$/sh", label, re.I))
            bad = []
            mism = []
            for se in c.get("series") or []:
                for v in (se.get("values") or []) if isinstance(se, dict) else []:
                    if not isinstance(v, (int, float)) or not v:
                        continue
                    hits = [fu for fv, fu in pool if _same_number(f"{v:g}", float(v), u, fv, fu)]
                    if not hits:
                        bad.append(f"{v:g}")
                    elif per_share and all(_RANGE_SCALE.get(fu, 1) > 1 for fu in hits):
                        mism.append(f"{v:g}")                   # a $4.9B deal value drawn on a $ per share axis
            if mism:
                out.setdefault(n, []).append(
                    f"chart is in $ per share but plots {', '.join(mism[:6])}, which the facts give as totals "
                    "($ millions/billions); per-share and total values never share an axis")
            if bad:
                out.setdefault(n, []).append(
                    f"chart plots {', '.join(bad[:6])}{' ...' if len(bad) > 6 else ''}, which are not figures in the "
                    "facts; plot only values the facts state (no estimates, no illustrative ranges), or drop the "
                    "chart and make the point with the figures that exist")
    return out


_GATE_RE = re.compile(r"sits on top of|is unreadable on its fill|overlap|empty filled box|table is taller than its frame|no data to draw|"
                      r"about half of the page body is empty|say the same thing twice|rendered text overlaps|broken across two lines|is cut off|shows the same data as the chart")


# what a slide says about itself, not to its reader: these are left out when its body is weighed
_NOT_BODY = {"id", "node", "archetype", "topic", "title", "title_prov", "subtitle", "subtitle_prov", "section", "section_no",
             "section_icon", "columns", "icon", "notes", "source", "footnotes", "prov", "calcs", "kind", "layout", "type",
             "unit", "headline", "heading", "highlight_rows", "highlight_categories", "decimals", "fallback"}


def blank_body(s: dict) -> bool:
    """A slide with nothing under its title: fewer than three words or figures in its rows, points, chart and parts. A
    live deck kept a page of two boxes that read "Step 1" and "Step 2" over a full rewrite: with no figure that can fail,
    the empty one had fewer faults."""
    n, left = 0, [v for k, v in s.items() if k not in _NOT_BODY] if isinstance(s, dict) else []
    while left and n < 3:
        v = left.pop()
        if isinstance(v, dict):
            left += [x for k, x in v.items() if k not in _NOT_BODY]
        elif isinstance(v, (list, tuple)):
            left += v
        elif isinstance(v, str):
            n += len(v.split())
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            n += 1
    return n < 3


def _slide_score(msgs) -> tuple[int, int]:
    """A slide's open failures as (content blockers, all): the blockers are what keep a deck from being ready."""
    from engines.forge.critics import CONTENT_BLOCKERS
    tags = tuple(CONTENT_BLOCKERS)
    from engines.forge.critics import is_blank
    blank = any(is_blank(m) for m in msgs)
    # a slide with no body has no figure that can fail, so it would score as the cleanest version of itself: an
    # empty slide is never kept over one that says something
    return sum(1 for m in msgs if str(m).startswith(tags)) + (100 if blank else 0), len(msgs)


def _slide_worse(after, before) -> bool:
    """A rewrite left the slide worse: more blockers, or as many with a figure among them that has no source and was not
    there before (a rival's invented "$999m" in exchange for a missing source line)."""
    loose = lambda msgs: {raw for m in msgs if str(m).startswith("[P13]") and "without a source: " in str(m)      # noqa: E731
                          for raw, _v, _u in _numbers(str(m).split("without a source: ", 1)[1], None)}
    return _slide_score(after)[0] > _slide_score(before)[0] or bool(loose(after) - loose(before))


@a_check(dict)
def _content_failures(res: dict, facts=None) -> dict[int, list[str]]:
    out: dict[int, list[str]] = {}
    for f in res["failures"]:
        if f["status"] == "fail" and f["fix_scope"] == "content" and f.get("slide"):
            msg = f"[{f['rule']}] {f['message']}"
            if f["rule"] == "P13" and facts and "without a source" in msg:   # name the fact that gives it: told only
                hints = []                                 # "no source", the writer deleted £5.2B and 27% (facts it
                for raw, v, u in _numbers(msg.split("source:", 1)[-1], None):   # had) instead of citing them
                    ids = [x["id"] for x in facts if any(_same_number(raw, v, u, fv, fu)
                                                         for _, fv, fu in fact_numbers(str(x.get("text") or "")))]
                    if ids:
                        hints.append(f"{raw} is in {ids[0]}: add {ids[0]} to that element's prov")
                if hints:
                    msg += " (" + "; ".join(hints[:4]) + "; keep the figure)"
            out.setdefault(int(f["slide"]), []).append(msg)
    return out


def _why_not_run(rv: dict) -> str:
    """Why a partner review did not run, in plain words (the gateway refusing the key, a render failure, ...)."""
    errs = " ".join(str(e) for e in (rv or {}).get("errors") or [])
    if re.search(r"\b401\b|invalid or missing api key|unauthori[sz]ed", errs, re.I):
        return "gateway refused the key"
    if re.search(r"\b429\b|rate limit", errs, re.I):
        return "gateway rate limit"
    if errs.startswith("render") or "no slides rendered" in errs:
        return "the deck could not be rendered for review"
    return (errs[:120] or "no reviewer response")


def review_verdict(reviews: list) -> dict | None:
    """The deck's partner-review verdict for the answer and qa.json: the final review's, or, when the final review
    did not run (every batch refused, say), the first review's, with a plain note that the final one did not run and
    why. A review that never ran at all says so too: the score never disappears silently."""
    if not reviews:
        return None
    from engines.forge import review as RV
    last = reviews[-1]
    v = RV.deck_verdict(last)
    if v.get("status") != "not_run":
        if last.get("status") == "partial" and last.get("not_run"):
            v["note"] = (f"partner review partial: slides {', '.join(map(str, last['not_run']))} not reviewed "
                         f"({_why_not_run(last)})")
        return v
    why = _why_not_run(last)
    earlier = next((r for r in reversed(reviews[:-1]) if RV.deck_verdict(r).get("status") != "not_run"), None)
    if earlier is None:
        return dict(v, note=f"partner review not run: {why}")
    v = RV.deck_verdict(earlier)
    v["final_status"] = "not_run"
    v["note"] = (f"final partner review not run: {why}; the score is the first review's, before the repairs it "
                 "asked for")
    return v


def used_fact_ids(slides) -> set:
    """Fact ids the deck cites anywhere: every prov and title_prov list, and the facts each calc is computed from."""
    used: set = set()

    def walk(v):
        if isinstance(v, dict):
            for k, x in v.items():
                if k in ("prov", "title_prov") and isinstance(x, list):
                    used.update(str(i) for i in x if i)
                elif k == "calcs" and isinstance(x, list):
                    for c in x:
                        if isinstance(c, dict):
                            used.update(str(i) for i in c.get("from") or [] if i)
                            if c.get("id"):
                                used.add(str(c["id"]))
                else:
                    walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    walk(slides)
    return used


THIN_TAGS = ("[P20]", "[fill]", "[thin]", "[quality]")


def gate_on(rules: dict | None = None) -> bool:
    """The quality gate (whitespace.quality) is on unless MH_QUALITY_GATE=0 or rules quality.gate.enabled is false."""
    if os.environ.get("MH_QUALITY_GATE") == "0":
        return False
    g = ((rules or {}).get("quality") or {}).get("gate") or {}
    return bool(g.get("enabled", True))


@a_check(dict)
def gate_checks(slides, pptx_path, rules=None, attempts: dict | None = None, more: bool = True) -> dict[int, list[str]]:
    """Q1, after a render: the slides the quality gate fails (dead space, thin evidence, words only, unframed), each
    with a specific rework instruction (critics.gate_instruction): {slide number: ["[quality] ..."]}."""
    from engines.forge import critics, whitespace
    try:
        recs = whitespace.quality(str(pptx_path), [s_.get("archetype") for s_ in slides], rules)
    except Exception:  # noqa: BLE001 - a gate that cannot read the file blocks nothing, and says so nowhere else
        return {}
    out: dict[int, list[str]] = {}
    for r in recs:
        if r.get("ok") or not 0 < r["n"] <= len(slides):
            continue
        if not more:                                         # only what is unfinished: few words are right on this deck
            r = dict(r, problems=[p for p in r["problems"] if p.get("code") == "placeholder"])
            if not r["problems"]:
                continue
        n = r["n"]
        prev_t = slides[n - 2].get("title") if n >= 2 else None
        next_t = slides[n].get("title") if n < len(slides) else None
        out[n] = [critics.gate_instruction(slides[n - 1], r["problems"], prev_t, next_t, (attempts or {}).get(n, 0) + 1)]
    return out


def substance_hint(slides, facts, limit: int = 14) -> str:
    """For a thin slide: the facts the deck has NOT used yet, numeric ones first, and what to build from them."""
    used = used_fact_ids(slides)
    left = [f for f in facts if f.get("id") and f["id"] not in used]
    if not left:
        return ("Every fact is already used in the deck: make the slide denser with what it has (a stats row of its "
                "own numbers, the comparison or the implication as a callout), or merge it with its neighbour.")
    num = [f for f in left if re.search(r"\d", f.get("text", ""))]
    pick = (num + [f for f in left if f not in num])[:limit]
    return ("The slide is thin: the page ends well above its foot. Add ONE real part built from facts the deck has "
            "NOT used yet (cite them in prov), never filler: a chart when 3+ of them are numbers in one unit, a stats "
            "row (2-4 figures with labels) for unrelated headline numbers, or an implication callout that says what "
            "they mean for the decision. Unused facts:\n" + "\n".join(f"  {f['id']}: {f['text']}" for f in pick)
            + (f"\n  (+{len(left) - len(pick)} more unused)" if len(left) > len(pick) else ""))


def _has_standard() -> bool:
    """The user has added reference decks (Settings, quality bar): the reviewers hold every slide to them."""
    try:
        from engines.forge import refbar as RB
        return bool(RB.references())
    except Exception:  # noqa: BLE001
        return False


def _reader_on(client) -> bool:
    """The reader check runs on every live build (one text call per deck state, cached): MH_READER=0 turns it off,
    MH_READER=1 turns it on for any client (tests)."""
    env = os.environ.get("MH_READER", "").strip()
    if env in ("0", "1"):
        return env == "1"
    try:
        from meshpool_harness.core.client import LiveClient
    except Exception:  # noqa: BLE001
        return False
    return isinstance(client, LiveClient)


def _review_on(client, rules) -> bool:
    """The partner review runs on live builds (it needs a vision model): off with MH_REVIEW=0 or rules review.enabled
    false, and for stub clients in tests."""
    env = os.environ.get("MH_REVIEW", "").strip()
    if env == "0" or (env != "1" and not (rules.get("review") or {}).get("enabled", True) and not _has_standard()):
        return False                  # MH_REVIEW=1 turns it on for a build even while rules have it off, and so does
                                      # a reference deck the user added: decks are then held to it by the reviewers
    try:
        from meshpool_harness.core.client import LiveClient
    except Exception:  # noqa: BLE001
        return False
    return isinstance(client, LiveClient)


def replan_storyline(client, story_sys: str, story: dict, panel: dict, new_facts: list, research: dict | None,
                     brief: str, facts: list, n: int, task_id: str) -> dict | None:
    """The storyline again, with the reviewers' issues, their cuts, merges and additions, and the facts research
    found (or did not find). Same JSON, same slide count. None when the call fails or returns no slides."""
    issues = "\n".join(f"- [{i['severity']}, {i['scope']}, {i.get('persona')}] {i.get('where') or 'storyline'}: "
                       f"{i['issue']} -> {i.get('fix') or ''}" for i in panel.get("issues") or [])
    cm = "\n".join(f"- {c.get('action')} slides {c.get('slides')}: {c.get('title') or ''}"
                   for r in panel.get("reviews") or [] for c in r.get("cut_or_merge") or [])
    from engines.review.personas import coaching
    from engines.forge.critics import NAMES as _N
    coach = coaching(panel.get("reviews") or [], _N)
    found = "\n".join(f"- {f['id']}: {f['text']}" for f in new_facts)
    none = "\n".join(f"- {q['question']}" for q in (research or {}).get("questions") or []
                     if isinstance(q, dict) and q.get("status") != "found")
    skipped = (research or {}).get("skipped")
    head = ("REVISION. A senior partner and a bank MD reviewed your storyboard and did not sign it off. Re-plan it: fix "
            "every blocking and major issue below, apply the cuts, merges and additions that keep the slide count, "
            "and use the new facts (cite their ids in evidence) where they carry a point. Where research found "
            "nothing, do not plan a slide that needs that number: merge the point or make it with the facts in hand. "
            "Never invent a fact. Keep exactly the number of slides asked for, the opening and closing rules and the "
            "house style. Return the full storyboard JSON.\n\n")
    user = (f"Brief:\n{brief[:12000]}\n\nFacts (cite by id):\n" + "\n".join(f"{f['id']}: {f['text']}" for f in facts)
            + f"\n\nCurrent storyboard ({len(story.get('slides') or [])} slides, must stay {n}):\n{json.dumps(story)}"
            + f"\n\nReviewers' issues:\n{issues or '- none listed'}"
            + (f"\n\nReviewers' coaching (keep what works; make the changes that reach an 8):\n{coach}" if coach else "")
            + (f"\n\nCut, merge or add:\n{cm}" if cm else "")
            + (f"\n\nNew facts from research:\n{found}" if found else "")
            + (f"\n\nResearch found nothing for:\n{none}" if none else "")
            + (f"\n\nResearch was not run ({skipped}): plan only what the facts in hand support." if skipped else ""))
    try:
        again = _call(client, STORY_MODEL, head + story_sys, user, task_id, 6000)
    except Exception:  # noqa: BLE001
        return None
    sl = [x for x in again.get("slides") or [] if isinstance(x, dict)] if isinstance(again, dict) else []
    if len(sl) < max(2, n - 2):
        return None
    again["slides"] = sl
    return again


REPLAN_DECK = """You are the engagement manager. A senior partner and a bank MD reviewed the built deck below and
raised storyline issues. Re-plan ONLY what the issues need: retitle a slide so the titles tell the story, reorder,
merge two slides into one, cut one, or add a missing slide in the place a cut or merge freed. The deck keeps exactly
the same number of slides. Locked slides (marked) stay exactly as they are; the cover stays first and the closing slide
stays last. Return JSON {"slides": [{"from": [original slide numbers], "title": str, "archetype": str,
"needs": "what the page must show"}]} listing every slide in the new order: "from" is the slide whose content the
new slide keeps (one number), two numbers to merge them, [] for a new slide (only where a cut or merge freed the
slot). Titles: the takeaway in one sentence with a verb, using only numbers the slides already show."""


def check_replan(entries, slides: list, locked) -> tuple[list, str]:
    """A deck re-plan is applied only when it keeps the count, every locked page once and unchanged, the cover first
    and the closing slide last, and uses no slide twice. Returns (entries, "") or ([], why)."""
    n = len(slides)
    if not isinstance(entries, list) or len(entries) != n:
        return [], f"re-plan has {len(entries) if isinstance(entries, list) else 0} slides, the deck {n}"
    out, used = [], []
    for e in entries:
        if not isinstance(e, dict):
            return [], "re-plan entry is not an object"
        src = [int(x) for x in e.get("from") or [] if isinstance(x, (int, float, str)) and str(x).strip().isdigit()]
        if any(not 1 <= k <= n for k in src):
            return [], f"re-plan names a slide outside 1-{n}"
        if not src and (e.get("archetype") not in ARCHETYPES or e.get("archetype") in ("cover", "agenda")
                        or not str(e.get("title") or "").strip()):
            return [], "a new slide needs a title and a content archetype"
        used += src
        out.append(dict(e, **{"from": src}))
    if len(used) != len(set(used)):
        return [], "re-plan uses a slide twice"
    for i in range(n):
        if locked(i) and not any(e["from"] == [i + 1] for e in out):
            return [], f"locked slide {i + 1} moved, merged or cut"
    if slides[0].get("archetype") == "cover" and out[0]["from"] != [1]:
        return [], "the cover must stay first"
    if slides[-1].get("archetype") in ("closing", "end") and n not in out[-1]["from"]:
        return [], "the closing slide must stay last"
    return out, ""


def panel_report(sb: dict, deck_hist: list, final: dict | None, research_log: list, on: bool, insert: bool) -> dict:
    """The reviewers' record for qa.json and the answer: every storyboard and deck round (scores, verdicts, what was
    done), the research done, the final verdict line, and, when they could not run, why. Never a made-up score."""
    if not on:
        return {"status": "off", "why": sb.get("off") or "reviewers off"}
    from engines.forge import critics

    def rnd(e, extra=()):
        pn = e.get("panel") or {}
        d = {"round": e.get("round"), "score": e.get("score"), "signed_off": e.get("signed_off"),
             "scores": pn.get("scores"), "verdicts": {r["persona"]: r.get("verdict") for r in pn.get("reviews") or []},
             "not_run": pn.get("not_run"), "issues": len(pn.get("issues") or [])}
        if pn.get("not_run"):
            d["why_not_run"] = critics.why_not_run(pn)
        for k in extra:
            if e.get(k) is not None:
                d[k] = e[k]
        return d
    sbr = sb.get("rounds") or []
    sb_last = sbr[-1]["panel"] if sbr else None
    if final is None and not deck_hist and not sbr:
        status = "off"                            # no round was planned (rules.yaml: max_review_rounds 0): nobody failed to answer
    elif final is None or not any(r.get("status") == "ok" for r in final.get("reviews") or []):
        status = "not_run"
    elif final.get("signed_off"):
        status = "signed_off" if not final.get("not_run") else "partial"
    else:
        status = "revise"
    return {
        "status": status, "line": critics.verdict_line(final),
        "storyboard": {"rounds": [dict(rnd(e, ("replanned",)), new_facts=[f["id"] for f in e.get("new_facts") or []],
                                       research=[{k: q.get(k) for k in ("question", "status", "facts")}
                                                 for q in (e.get("research") or {}).get("questions") or []
                                                 if isinstance(q, dict)] or (e.get("research") or {}).get("skipped"))
                                  for e in sbr],
                       "signed_off": sb.get("signed_off"), "final": critics.compact(sb_last),
                       "line": critics.verdict_line(sb_last, "storyboard")},
        "deck": {"rounds": [rnd(e, ("reverted_to", "kept", "actions", "note")) for e in deck_hist],
                 "final": critics.compact(final)},
        "research": {"allowed": sb.get("research_allowed"), "why_not": sb.get("why_no_research"),
                     "steps": [{"step": r.get("step"), "seconds": r.get("seconds"),
                                "questions": [{k: q.get(k) for k in ("question", "status", "facts", "sources")}
                                              for q in r.get("questions") or []],
                                "new_facts": [{k: f.get(k) for k in ("id", "text", "url")} for f in r.get("facts") or []]}
                               for r in research_log]},
    }


def revise_whole_deck(client, slides: list[dict], asks: dict, facts: list[dict], density: str,
                      is_fixed=lambda i: False, task_id: str = "forge-revise", model: str | None = None) -> list[int] | None:
    """The reviewers' revisions applied to the whole deck in one call: slide-by-slide fixes broke what tied
    across pages (cash on slide 2 vs slide 5, a recommendation hedged on one page and sized on another),
    and every live review round scored lower than the one before. Edits `slides` in place and returns the slides
    changed (1-based), or None to fall back to per-slide repair (unreadable reply, wrong count)."""
    deck = [{k: v for k, v in s.items() if k != "notes"} for s in slides]
    notes = "\n".join(f"Slide {n}:\n- " + "\n- ".join(m) for n, m in sorted(asks.items()))
    try:
        got = _call(client, model or MODEL, f"""You are revising a whole consulting deck after a senior partner's and a
bank MD's review. Apply every revision below, then make the deck consistent as one document: every number that
appears on more than one slide ties (same value, same basis, reconciled when it changes, e.g. cash before and after a
payout); the recommendation is stated once, sized and unhedged, and every slide supports it; titles read top to bottom
as the storyline. Keep the slide count, each slide's node and order, and leave slides marked "fixed" exactly as they
are. Change words, numbers (only from the facts, calcs and options), archetype choice or items; never layout.
Read the Facts list before writing: never say a figure is unavailable or "not in the fact base" when a fact states
it. Market facts (share price, 52-week range, beta, Treasury yield) go wherever the reviewers ask for valuation or a
per-share figure: shares bought back = amount / the share price fact, yield = dividend per share / the share price,
each as a calc citing the facts. A per-share figure that is not amount / shares or amount / price is wrong.
Return ONLY JSON: {{"slides": [the full slide JSON for every slide, in order]}}.
{CONSULTING}
{WRITE[density]}
{SLIDE_SHAPE}
{WR.block(density, deck=True)}
{arch_help(density)}""", "Revisions:\n" + notes + "\n\nDeck:\n" + json.dumps(deck) + "\n\nFacts:\n" +
                    "\n".join(f"{f['id']}: {f['text']}" for f in facts), task_id, 16000)
    except Exception:  # noqa: BLE001
        return None
    new = got.get("slides") if isinstance(got, dict) else None
    if not isinstance(new, list) or len(new) != len(slides):
        return None
    changed = []
    for i, (old_s, new_s) in enumerate(zip(slides, new)):
        if is_fixed(i) or not isinstance(new_s, dict) or new_s.get("archetype") not in ARCHETYPES:
            continue                              # a computed page is never rewritten; a bad slide is skipped
        for k in ("section", "section_icon", "notes"):
            if old_s.get(k) and not new_s.get(k):
                new_s[k] = old_s[k]
        if new_s != old_s:
            slides[i] = new_s
            changed.append(i + 1)
    return changed


def _small_deck(n) -> bool:
    """A deck of one or two slides: the build skips the analysis stage (synthesis and the MD consult) and, unless asked
    for, the peer set, so it takes minutes rather than the 8 a one-slide deck took in 0.0.35. MH_DECK_SMALL_FAST=0 off."""
    try:
        return 0 < int(n or 0) <= 2 and os.environ.get("MH_DECK_SMALL_FAST", "1") != "0"
    except (TypeError, ValueError):
        return False


def _stage(text: str) -> None:
    """What the deck build is doing now, for the chat's working line (checks.stage; a no-op outside a chat)."""
    try:
        from engines.forge import timeline as _TLN
        _TLN.mark(text)
    except Exception:  # noqa: BLE001, S110 - a timer never breaks a build
        pass
    try:
        from meshpool_harness import checks as CK
        CK.stage("Deck: " + text)
    except Exception:  # noqa: BLE001, S110 - a progress line never breaks a build
        pass


def _nums(text: str) -> list[float]:
    t = re.sub(r"\b\d+(?:st|nd|rd|th)\b", " ", str(text or ""))       # "25th percentile" is not a 25
    return [float(x.replace(",", "")) for x in re.findall(r"-?\d[\d,]*(?:\.\d+)?", t)]


def drop_mislabelled_stats(slides: list, facts: list) -> list[str]:
    """A big number that cites model facts (W ids) but appears in none of them is mislabelled: review, Dec 2026, a
    "25%" tile labelled "peer median EV / adj. EBITDA" cited the fact that gave 30.1x. The tile goes."""
    by_id = {str(f.get("id")): str(f.get("text") or "") for f in facts or [] if isinstance(f, dict)}
    log = []
    for si, sl_ in enumerate(slides or []):
        for part in [sl_] + [p for p in sl_.get("parts") or [] if isinstance(p, dict)]:
            items = part.get("items") if part.get("type") == "stats" or "items" in part else None
            if not isinstance(items, list):
                continue
            keep = []
            for it in items:
                prov = [str(x) for x in (it.get("prov") or [])] if isinstance(it, dict) else []
                cited = [by_id[x] for x in prov if x in by_id]
                v = _nums(it.get("value")) if isinstance(it, dict) else []
                if v and prov and all(x.startswith("W") for x in prov) and len(cited) == len(prov) and not any(
                        abs(v[0] - y) <= max(0.051, abs(y) * 0.006) or abs(v[0] - y * 100) <= 0.051
                        for t in cited for y in _nums(t)):
                    log.append(f"slide {si + 1}: dropped '{it.get('value')} {it.get('label', '')}' (not in {prov})")
                    continue
                keep.append(it)
            if len(keep) != len(items):
                part["items"] = keep
        if sl_.get("fixed"):
            continue
        deal = any(x.get("fixed") for x in slides or [] if isinstance(x, dict))
        parts = [p for p in sl_.get("parts") or [] if isinstance(p, dict)]
        if sl_.get("chart") and isinstance(sl_["chart"], dict):
            parts.append({"type": "chart", "chart": sl_["chart"], "prov": sl_.get("title_prov"), "_slide": True})
        for part in list(parts):                       # review round 3: a writer-drawn IRR sensitivity chart quoted
            if part.get("type") != "chart":            # 36.0% and 28.6% where the model had 31.5% and 26.4%
                continue
            c = part.get("chart") if isinstance(part.get("chart"), dict) else part
            prov = [str(x) for x in (part.get("prov") or c.get("prov") or [])]
            for se in c.get("series") or []:
                prov += [str(x) for x in (se.get("prov") or [])] if isinstance(se, dict) else []
            if deal:                                   # a deck built on a model: a chart the writer drew must
                cited = " ".join(by_id.values())       # hold figures the facts give (review: made-up revenue bars)
            elif not prov or not all(x.startswith("W") for x in prov):
                continue
            else:
                cited = " ".join(by_id.get(x, "") for x in prov)
            have = _nums(cited)
            vals = [float(v) for se in c.get("series") or [] if isinstance(se, dict)
                    for v in se.get("values") or [] if isinstance(v, (int, float))]
            miss = [v for v in vals if not any(abs(v - y) <= max(0.051, abs(y) * 0.006) or abs(v - y * 100) <= 0.051
                                               or abs(v * 100 - y) <= 0.051 for y in have)]
            if vals and len(miss) > len(vals) / 2:
                if part.get("_slide"):                 # a chart archetype: its words stay, the chart goes
                    sl_.pop("chart", None)
                    sl_["archetype"] = "argument_only"
                sl_["parts"] = [p for p in sl_.get("parts") or [] if p is not part]
                log.append(f"slide {si + 1}: dropped a chart whose values are not in the model ({prov})")
    return log


VALUATION_ARCHETYPES = {"football_field", "benchmark", "waterfall_bridge"}
_VALUE_BRIDGE = re.compile(r"(?i)\b(?:valu\w*|enterprise|equity|per share|EV|DCF|worth|price)\b")


# how a planned slide on a topic the user named reads (engine.EXHIBITS labels)
TOPIC_WORDS = {"situation overview": r"overview|situation|the (?:asset|target|company|business)|\b\$?\d+m\b.*revenue|"
                                     r"growing|grows",
               "risks": r"risk|downside|could (?:cut|break|hurt)|threat|challenge_matrix",
               "trading comps": r"peer|comps|comparable|benchmark", "football field": r"football|methods put",
               "LBO returns": r"irr|sponsor|returns?", "DCF": r"\bdcf\b|discounted",
               "precedent transactions": r"precedent|deals paid"}


def kit_template(template, brand) -> str | None:
    """The file the kit builds on: the attached deck itself (brand.template_file) when there is one, else the learned master.
    The learned master has none of the deck's slides, so the template's own cover and closing cannot come from it (ds10, ds11)."""
    tf = (brand or {}).get("template_file") if isinstance(brand, dict) else None
    return tf or template


_MODEL_CHARTS = ("football_field", "waterfall_bridge")


def _repeats_model_page(slides: list, fixed: list) -> set:
    """Indexes of writer pages that draw the same exhibit as a model page: a football field or a bridge (as the
    page's archetype or as a chart part on a grid) with two or more of its categories (methods, bridge steps) in
    common, by name or by their first word ("52-week trading range" and "52-week range"). The model page is the one
    traced to the workbook."""
    kinds = {"range": "football_field", "football_field": "football_field", "waterfall": "waterfall_bridge",
             "bridge": "waterfall_bridge", "waterfall_bridge": "waterfall_bridge"}

    def charts(p):
        out_ = [p.get("chart")] + [x.get("chart") if isinstance(x.get("chart"), dict) else x
                                   for x in p.get("parts") or [] if isinstance(x, dict) and x.get("type") == "chart"]
        return [c for c in out_ if isinstance(c, dict)]

    def exhibits(p):
        got = {}
        for c in charts(p):
            k = kinds.get(str(c.get("kind") or "")) or (p.get("archetype") if p.get("archetype") in _MODEL_CHARTS
                                                         else None)
            if k and c.get("categories"):
                got.setdefault(k, set()).update(
                    re.sub(r"\W+", " ", str(x)).strip().lower() for x in c.get("categories") or [])
        return got

    def same(a, b):
        return len(a & b) >= 2 or len({x.split()[0] for x in a if x} & {x.split()[0] for x in b if x}) >= 2
    model = [exhibits(f) for f in fixed]
    out = set()
    for i, s_ in enumerate(slides):
        if s_.get("fixed"):
            continue
        for k, mine in exhibits(s_).items():
            if any(k in m and same(mine, m[k]) for m in model):
                out.add(i)
    return out


def _hollow_pages(slides: list, fixed: list) -> set:
    """Indexes of writer pages with nothing to draw: the body is only charts that carry no data (0.0.37 Edita
    deck, slide 5: a heading over an empty page), or a table whose cells are mostly [GAP] markers while a model
    page already draws a table from the workbook (slide 10: a sensitivity grid of dashes beside the model's)."""
    def has_data(c):
        c = c.get("chart") if isinstance(c.get("chart"), dict) else c
        return bool(c.get("_gap") or any(v for k, v in c.items() if isinstance(v, (list, dict)) and k not in (
            "prov", "title_prov", "callout", "annotations", "series")) or any(
            isinstance(se, dict) and se.get("values") for se in c.get("series") or []))

    def gap_share(t):
        cells = [str(x) for r in (t or {}).get("rows") or [] if isinstance(r, list) for x in r[1:]]
        return sum("[GAP" in x for x in cells) / len(cells) if cells else 0.0
    model_table = any(f.get("table") or any(isinstance(p, dict) and p.get("table") for p in f.get("parts") or [])
                      for f in fixed)
    out = set()
    for i, s_ in enumerate(slides):
        if s_.get("fixed") or s_.get("archetype") in ("cover", "agenda", "closing", "section", "divider"):
            continue
        parts = [p for p in s_.get("parts") or [] if isinstance(p, dict)]
        charts = [p for p in parts if p.get("type") == "chart"]
        if isinstance(s_.get("chart"), dict):
            charts.append(s_["chart"])
        body = [p for p in parts if p.get("type") != "chart"] + [s_.get(k) for k in (
            "table", "bullets", "points", "takeaway", "items", "columns", "stats", "body") if s_.get(k)]
        if charts and not body and not any(has_data(c) for c in charts):
            out.add(i)
        tables = [s_.get("table")] + [p.get("table") for p in parts]
        if model_table and any(isinstance(t, dict) and gap_share(t) > 0.5 for t in tables):
            out.add(i)
    return out


_PLAIN_DECK = [False]                      # this build's prompts are not the strategy firm's (occasion.py)


def _one_deck(fn):
    """What one deck switched on for its own prompts ends with it, also when the build fails."""
    @functools.wraps(fn)
    def run(*a, **k):
        global CONSULTING, SLIDE_SHAPE
        try:
            return fn(*a, **k)
        finally:
            from engines.forge import synthesis as SY_
            SY_.begin(False)
            CONSULTING = CONSULTING.replace(LAST_SLIDE_EXPLAINS, LAST_SLIDE).replace(
                "The last slide is the ask the request makes.", LAST_SLIDE)
            if _PLAIN_DECK[0]:                             # a deck with no business reader had its own rules
                _PLAIN_DECK[0], CONSULTING, SLIDE_SHAPE = False, CONSULTING_BASE, SLIDE_SHAPE_BASE
    return run


@_one_deck
def build(brief: str, out_dir: str, slides_wanted: int = 12, client=None, rules=None, task_id="forge",
          theme=None, density: str | None = None, fixed_pages: list | None = None,
          extra_facts: list | None = None, template: str | None = None, brand: dict | None = None,
          insert: bool = False, research: bool | None = None, design: str | None = None,
          design_images=None, data_expectations: list | None = None, revise: dict | None = None,
          required_topics: list | None = None, strict: bool = False, house_rules: str | None = None,
          project: str | None = None) -> dict:
    """project: the folder whose engagement record names the DCF workbook the deck quotes (default: the output folder).
    strict / house_rules: build on the company's own master exactly, and follow the rules text that came with it.
    research: allow the reviewers' research step (None: on for live builds, see research.allowed()).
    design: "image" | "auto" | "archetype" (None: env MH_DESIGN, then rules design.mode): content slides drawn
    design-first (an image model designs the page, a vision model reads it back, the page is rebuilt natively;
    engines/forge/design.py), the archetype renderer as the fallback per slide. design_images: an image client
    (tests pass a stub).
    density: "present" (presenter-led), "balanced" (default) or "read" (dense send-ahead); see density.py. It
    steers the storyline and content prompts, the fill checks, the renderer's type scale and the P10/P20 limits.
    revise: {slide number: what the user asks} with FORGE_START_FROM (a deck this engine built): those slides are
    rewritten as asked, in the same layout family unless the user names another form, and every check runs again
    (the sizing arithmetic included). engine.revise_deck uses it for "fix the funnel", "no gray text", "the numbers
    don't add up"."""
    global MODEL, STORY_MODEL                          # a resumed build is pinned to the model its first run used
    try:                                               # the built-in library as a download (off unless set);
        from meshpool_harness import library_asset as _LA   # once per process, never stops the build
        _LA.ensure_once()
    except Exception as e:                             # noqa: BLE001
        swallowed(e, "forge.build.library_asset")
    from engines.forge import library_index as _LX
    _LX.warm()                                         # read while the model plans, not when the first slide is drawn
    density = _density(density) or DEFAULT_DENSITY
    from engines.forge import parts as _PT
    help_ = arch_help(density) + _PT.picture_help()
    global CONSULTING                                  # the decision type's playbook joins the house style for
    from engines.forge.playbooks import playbook_for   # every writer prompt of this build (storyline, slides,
    from engines.review import memory as _MEM          # and the partner's and MD's masterclass, every model
    CONSULTING = CONSULTING_BASE + ("\n" + playbook_for(brief) if playbook_for(brief) else "") + \
        ("\n\n" + _MEM.load("slides") if _MEM.load("slides") else "") + ("\n\n" + _MEM.load("analyst") if _MEM.load("analyst") else "") + "\n" + today_line() + _user_prefs()
    from meshpool_harness.core.client import LiveClient
    client = client or LiveClient("forge_build")
    rules = rules or load_rules()
    global SLIDE_SHAPE
    SLIDE_SHAPE = SLIDE_SHAPE_BASE
    rules = _title_room(rules, template, brand, theme)     # a client's narrow title box: the writers know it from the start
    if rules["pptx"]["titles"].get("template_room"):
        CONSULTING = CONSULTING.replace(WR.title_rule(), WR.title_rule(rules))
        SLIDE_SHAPE = SLIDE_SHAPE.replace(WR.title_rule(), WR.title_rule(rules))
    if str(STORY_MODEL).lower().startswith(("claude", "anthropic")) or str(MODEL).lower().startswith(("claude", "anthropic")):
        # a Claude model may think for minutes while the wire sends only keep-alives: every stage waits for the first token
        # (the author's storyline call timed out at 120 s in both Ferrari runs, 8 Dec 2026)
        os.environ.setdefault("MH_STREAM_FIRST_S", "300")
        os.environ.setdefault("MH_STREAM_IDLE_S", "180")
    try:        # the decision the client actually asked ("should Ferrari acquire Pirelli?") leads the whole build (gates.py)
        from engines.forge import gates as _GT
        _fr = _GT.decision_frame(brief)
        if _fr and not revise:
            brief += (f"\n\nTHE DECISION (answer exactly this, on page one, before any evidence): should {_fr['actor']} "
                      f"{_fr['verb']} {_fr['target']}? Page one says acquire, partner or walk away, and why. The deck is "
                      f"written for {_fr['actor']}'s own board or CEO, never as a fund's position, a stock rating or a "
                      f"watch-list. Cover: the alternatives (full purchase, minority stake, joint venture, supply or "
                      f"development agreement); the effect on {_fr['actor']}'s own valuation, margins, multiple and "
                      f"shareholders; the target's other customers and what ownership does to them; the path to control "
                      f"(who sells, terms, approvals, timing); price and financing (standalone value that reconciles, a "
                      f"control premium, the walk-away price, effect on EPS and the balance sheet); real comparables and "
                      f"precedent transactions. Every number ties to the company's own filing or a dated source, never "
                      f"an exchange, forum or aggregator; two companies never share a figure unless it is true of both; "
                      f"no page is left unfinished.")
    except Exception as _gx:  # noqa: BLE001
        swallowed(_gx, "forge.build.decision_frame")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    from engines.forge import record as _REC
    _folder = project or out                               # where the chat keeps what was asked (job.json) and its figures (book.json)
    if not insert and not revise and (_len := _REC.limit(_REC.sheet(_folder), "deck")) and _len[1] in ("slide", "page", ""):
        slides_wanted = max(1, int(_len[0]))               # the length asked for, from the first step on: never planned longer and cut
    from engines.forge import timeline as TLN
    # THE JOURNAL (meshpool_harness/checkpoint.py, docs/dev/RESUME_DESIGN.md): every finished step is written to
    # out/.checkpoint. A build the computer stopped is run again with MH_RESUME=1 in the same folder and goes on from
    # its last finished step: no model call is made again for a kept step. A fresh build starts a fresh journal.
    from meshpool_harness import checkpoint as CP
    cp = CP.Checkpoint(out)
    if not CP.resuming():
        cp.clear()
    cp.bind(CP.fingerprint("slides", re.sub(r"\(Today is [^)]*\)", "", brief), slides_wanted, density, insert, revise,
                           strict, house_rules, theme, brand, template, fixed_pages, extra_facts, required_topics,
                           data_expectations, design, research, os.environ.get("FORGE_START_FROM") or "",
                           os.environ.get("MH_DECK_PROFILE", "fast"), os.environ.get("MH_DECK_MODE", "slide")))
    _meta = cp.meta()
    if cp.read and _meta.get("model"):                 # FORGE_MODEL is read when this module is imported, which can be
        MODEL = _meta["model"]                         # before the engine sets it: the resumed run writes with the
        STORY_MODEL = _meta.get("story_model") or MODEL   # model the first run wrote with, never a mix of two
    else:
        cp.set_meta(engine="slides", model=MODEL, story_model=STORY_MODEL)
    resumed_from = cp.steps()[-1] if cp.read and cp.steps() else ""
    # THE FAST PROFILE (default; MH_DECK_PROFILE=full is the old loop). The build that took over an hour in the Dec 2026
    # logs spent it in review loops: up to 3 storyboard rounds with re-research, an MD consult on the storyline, up to 10
    # deck review rounds with two reviewers, quality rounds and a layout look. The strong part stays: research, the
    # synthesis with its MD check, one storyline, the slide writers and every rule check and repair. Then ONE review of
    # the finished deck by the senior partner, ONE pass that applies it, and the deck ships. The budget is 7 minutes,
    # after which no new review or quality round starts.
    fast = os.environ.get("MH_DECK_PROFILE", "fast") != "full"
    TLN.begin(None, spent=cp.spent())   # rounds are capped by count, never by the clock (a budget only via MH_DECK_BUDGET_S)
    import threading as _threading
    _ck_lock, _ck_t = _threading.Lock(), [TLN.elapsed()]

    def ck(step: str, payload, files=()):
        """Record a finished step, and the time it took, so a resumed build continues the same budget. The slide
        writers call it from their threads."""
        with _ck_lock:
            cp.put(step, payload, files)
            now_ = TLN.elapsed()
            cp.add_spent(now_ - _ck_t[0])
            _ck_t[0] = now_
    # one call policy for every model stage (timeline.GuardedClient): a deadline that leaves the client's own backoff
    # room, no second call while an abandoned one can still answer, outages waited out for every stage, the per-build
    # call and cost budget, and every answered call kept in the journal so a resumed build pays for none of them again
    client = TLN.GuardedClient(client)
    TLN.bind_journal(cp.get, ck)
    TLN._T["stage"] = _stage

    def _keep_notes(notes: dict) -> None:
        with _ck_lock:                                # the same lock as ck: both write the journal's meta
            cp.set_meta(notes=notes)
    if cp.read:
        TLN.restore(_meta.get("notes"))
    else:
        ck("look", {"theme": theme, "density": density, "template": template, "brand": brand})   # what a draft is drawn in (draft.py)
    TLN._T["persist"] = _keep_notes
    WR.reset()
    facts = facts_from_brief(brief) + [dict(f) for f in extra_facts or []]
    try:                          # "the top six cost 5.57 million" in the assistant's own request was the sum of five of them
        from engines.forge import data_claims as DC_
        tables_ = [DC_.with_worked_out(t_) for t_ in DC_.rows_of(facts) if len(t_) <= DC_.MAX_ROWS]
        head_, sep_, files_ = brief.partition("\n--- ")
        said_ = DC_.right_totals(head_, tables_) if tables_ else head_
        if said_ != head_:
            brief = said_ + sep_ + files_
            facts = facts_from_brief(brief) + [dict(f) for f in extra_facts or []]
        from engines.forge import truth as TT
        TT.bear_out(facts, brief.partition("\n--- ")[2], _user_words())      # the assistant's own sums, when the table bears them out
    except Exception as _rt:  # noqa: BLE001 - the request as it was written
        swallowed(_rt, "forge.build.right_totals")
    start = Path(os.environ["FORGE_START_FROM"]) if os.environ.get("FORGE_START_FROM") else None
    if start:                     # build on a previous run: its facts, storyline and slides; only the review loop runs
        facts = json.loads((start / "facts.json").read_text())
        facts = facts.get("facts", facts) if isinstance(facts, dict) else facts
        start_story = json.loads((start / "storyline.json").read_text())
        start_slides = json.loads((start / "slides.json").read_text())
        start_slides = start_slides.get("slides", start_slides) if isinstance(start_slides, dict) else start_slides
        if os.environ.get("MH_RESEARCH_GUIDANCE", "1") != "0":
            try:                  # the computed economics and the primary-filing plans may be newer than the run
                from engines.forge.research import economics_facts, next_fact_no
                have = {(f.get("company"), f.get("label")) for f in facts if f.get("derived")}
                facts += [f for f in economics_facts(facts, next_fact_no(facts))
                          if (f["company"], f["label"]) not in have]
                from engines.research.guidance import guidance_facts
                from engines.sheets import spreading as SP
                cos = {f.get("company") for f in facts if f.get("company") and f.get("research")}
                tick = json.loads(SP._get(SP.TICKERS, SP.default_user_agent()))
                rows = list(tick.values()) if isinstance(tick, dict) else tick
                for co in list(cos)[:2]:
                    hit = next((r for r in rows if str(r.get("title", "")).lower() == str(co).lower()), None)
                    if hit and not any(f.get("label") in ("dividend", "share repurchase plan") for f in facts):
                        facts += guidance_facts(str(hit["cik_str"]), co, next_fact_no(facts))
            except Exception as _swx:  # noqa: BLE001
                swallowed(_swx, "forge.build.build")
    fixed = [dict(p, fixed=True) for p in fixed_pages or []]
    agenda = wants_agenda(brief, slides_wanted, insert)
    if agenda and not _AGENDA_RE.search(brief or "") and asked_outline(brief, slides_wanted):
        agenda = 0                                 # the request names every slide and none of them is an agenda
    # the brief's count is the count (P16): a two-page memo is two slides (a floor of 3 built a third one, live build)
    narrative_n = max(1, slides_wanted - len(fixed) - agenda) if not insert else max(1, slides_wanted)
    from engines.forge import chrome as _CH
    # a long deck's dividers sit inside the count: the storyline leaves them their pages, or they would be paid for with
    # slides it has planned (a 27-slide strategy lost its cash, risk and milestone pages to four dividers)
    div_room = 4 if not insert and not fixed and _CH.want_dividers(brief, slides_wanted, brand) and narrative_n > 12 else 0
    fixed_txt = ("\nThese data pages are already built from the model and will be inserted as a section before the "
                 "closing slide; do NOT plan slides that repeat them, build the argument around them and cite their "
                 "facts (W ids) where you use their numbers. Your slides carry no valuation tables, grids or charts of "
                 "their own (the pages below have them, computed from the model); never estimate or interpolate a "
                 "number the model does not state:\n" + "\n".join(f"- {p['title']}" for p in fixed)
                 if fixed else "")
    methods = [c for p in fixed if p.get("archetype") == "football_field"
               for c in ((p.get("chart") or {}).get("categories") or [])]
    if fixed and any(p.get("archetype") in ("football_field", "benchmark") or "sponsor earns" in
                     str(p.get("title", "")).lower() for p in fixed):
        # independent review, Dec 2026: a next-steps slide told the MD to "approve the $1,125m bid" nobody asked for,
        # and gave equity of $562.5m against the model's $741m
        fixed_txt += ("\nPresent the analysis; do not recommend a bid, a price, an approval or any other decision "
                      "the request does not ask for. Quote the model's figures exactly as the W facts state them, with "
                      "the same label (which hurdle goes with which price, which year, EV or equity); never compute a "
                      "new figure from them. Say which hurdle the base case clears and which it does not; describe "
                      "growth and margins the way the model runs them (e.g. 25% today, fading to 10%); say where the "
                      "price sits against each valuation method, not against the range as a whole.")
    if methods:                                 # a live summary named a DCF and precedents the model did not have
        fixed_txt += ("\nThe valuation methods in the model are exactly these: " + "; ".join(methods) + ". Name no "
                      "other method (no DCF, precedent transactions, sum-of-the-parts or any other unless listed).")
    ends = bookends(brief) if not insert else {"opening": False, "closing": False}
    bare = not insert and no_cover(brief)
    outline = asked_outline(brief, narrative_n) if not insert and not fixed else []
    from engines.forge import slide_by_slide as SBS
    each_asked = SBS.read(brief) if outline else []            # what the request says about each slide, for its plan and its writer
    each_asked = each_asked if len(each_asked) == len(outline) else []
    if outline:                                   # the user named every slide: those slides, in that order
        bare = bare or not (SBS.is_cover(each_asked[0]) if each_asked else
                            re.match(r"(?i)^\W*(?:title|cover)(?:\s+(?:slide|page))?\W*(?:$|:)", outline[0]))
        summed = any(SBS.is_summary(x) for x in each_asked) or any(re.search(r"(?i)\bsummary\b", t) for t in outline)
    if each_asked:                                # nothing is put before or after the slides the request names
        ends = dict(ends, opening=not bare, closing=ends["closing"] and SBS.is_closing(each_asked[-1]))
    opening = ('slide 1 MUST be the cover (node "0", archetype cover; the brief asks for an opening slide); '
               if ends["opening"] else "no cover slide (the brief says so); " if bare
               else 'slide 1 is the cover (node "0"); ')
    from engines.forge.frame import kind_of as _kind_of
    from engines.forge import intent as _IN, synthesis as _SY0
    deck_kind = _kind_of(brief)
    # 0.0.40: what the deck is for, read once before research and planning: the reader, the decision in front of them,
    # the one question and the questions they will ask (engines/forge/intent.py). The keyword kind is its floor.
    intent, intent_calls = cp.get("intent"), 0
    if not isinstance(intent, dict):
        if _SY0.on(client) and not insert:
            _stage("reading what the deck is for")
            intent = _IN.read(lambda sy_, us_, mt_: _call(client, STORY_MODEL, sy_, us_, f"{task_id}-intent", mt_),
                              brief, deck_kind)
            intent_calls = 1 if intent.get("source") == "model" else 0
        else:
            intent = _IN.from_rules(brief, deck_kind)
        ck("intent", intent)
    (out / "intent.json").write_text(json.dumps(intent, indent=1))
    deck_kind = intent.get("kind") or deck_kind
    intent_txt = _IN.block(intent)
    from engines.forge import asked as ASK                 # what the request asks an explainer to show (asked.py)
    asked_for = ASK.wants(brief, intent) if not insert and not start and not fixed else {}
    plain_deck = OC.plain(deck_kind) and not fixed
    _SY0.begin(bool(asked_for) or plain_deck)
    at_most = BRF.ceiling(brief) and not insert and not fixed    # the count is the most, not the number asked for
    bank_rules = OC.finance(deck_kind, brief) or bool(fixed)     # valuation, comparables, returns, the MD's demands
    if plain_deck or not bank_rules:                 # a wedding's prompt held "buyback" 18 times and the MD's checklist
        house_ = CONSULTING_BASE.replace(WR.title_rule(), WR.title_rule(rules))
        taught = CONSULTING.removeprefix(house_)     # the playbook, the masterclass, today's date and the user's own rules
        if not bank_rules:
            own_ = _MEM.learned("slides")            # what this user taught meshpool about decks stays
            taught = ("\n\n" + own_ if own_ else "") + "\n" + today_line() + _user_prefs()
            help_, house_ = OC.without(help_), OC.without(house_)
        CONSULTING = (OC.style(WR.title_rule(rules)) if plain_deck else house_) + taught
        SLIDE_SHAPE = OC.slide_shape(SLIDE_SHAPE) if plain_deck else OC.without(SLIDE_SHAPE)
        _PLAIN_DECK[0] = True
    if asked_for or deck_kind in OC.ASKS:
        CONSULTING = CONSULTING.replace(LAST_SLIDE, LAST_SLIDE_EXPLAINS if asked_for else "The last slide is the ask the request makes.")
    rubric = (lambda _t: "") if plain_deck or deck_kind in OC.ASKS and not bank_rules else (lambda t_: SY.rubric_block(t_))   # the partner's and the MD's checklist
    wr_block = (lambda *a_, **k_: WR.block(*a_, **k_)) if bank_rules else (lambda *a_, **k_: OC.without(WR.block(*a_, **k_)))
    closing = ("the LAST slide MUST be archetype closing with the next steps (the brief asks for a closing slide)."
               if ends["closing"] else "end with what to do next." if deck_kind in ("decision", "diagnosis", "update")
               else "end with what to watch: the outlook and risks the sources state (no recommendation, no plan)."
               if deck_kind == "results" else "end with what it means for the reader.")
    if asked_for:
        closing = ("the LAST slide MUST be archetype closing: the takeaway, its \"steps\" being the things to remember, "
                   "as statements, no actions." if ends["closing"] and not _NEXT_ASKED.search(brief)
                   else closing if ends["closing"] else "end with the takeaway: what to remember about the subject.")
    named_end = ends.get("ending") or ""
    if deck_kind in OC.KINDS or named_end:
        closing = OC.ending_text(deck_kind, named_end) if named_end or not ends["closing"] else closing
    if deck_kind in OC.KINDS and not fixed:
        fixed_txt += OC.rule(deck_kind)
    elif deck_kind != "decision" and not fixed:
        # the Edita FY2025 release: a results deck came out as a board decision on a capital plan nobody mentioned
        fixed_txt += ("\nThis deck reports; it does not decide. Declare no options and recommend nothing (no plan, no "
                      "approval, no budget, no buffer) unless the user's words ask for a decision; every number comes "
                      "from the facts or a calc on them.")
    fixed_txt += ASK.prompt(asked_for) if deck_kind == "explainer" else ""
    if outline:
        opening = ("the request names every slide, so plan exactly these, one slide per topic, in this order, each "
                   "titled with its point on that topic: "
                   + "; ".join(f"slide {i} = {t}" for i, t in enumerate(outline, 1))
                   + ". No other slide: no cover, no executive summary, no agenda, " * (bare and not summed)
                   + ". No other slide: no agenda, " * (not bare or summed) +
                   "no closing slide of its own; ")
        closing = ""
    _room0 = narrative_n - (0 if bare else 1)
    if required_topics and fixed and not insert and len(required_topics) < max(2, _room0 - 1):
        # 0.0.37: one or two named exhibits in a longer deck are slides the deck must hold, not the whole deck (an
        # Edita "about 15 slides ... from my DCF workbook" came back as 4 slides)
        fixed_txt += ("\nThe deck must hold one slide on each of these, among the others: "
                      + "; ".join(str(t) for t in required_topics) + ".")
    elif required_topics and fixed and not insert:
        # the user listed the deck's contents (owner, Dec 2026: "include: situation overview, comps, football field,
        # LBO returns and key risks" came back with an executive summary and next steps instead of the overview and
        # the risks): the computed pages cover some, these slides the rest, and nothing else is planned
        room = narrative_n - (0 if bare else 1)
        topics = list(required_topics)[:max(1, room)]
        opening = (("" if bare else 'slide 1 is the cover (node "0"); ')
                   + "then exactly these slides, one per topic, in this order, each titled with its point on that "
                   "topic: " + "; ".join(f"{t}" for t in topics)
                   + ". No executive summary, no agenda and no closing or next-steps slide of their own "
                   "(the user's list leaves no room for them); ")
        closing = ""
        narrative_n = len(topics) + (0 if bare else 1)
    if insert:     # slides added to a deck the user already has: its own cover, agenda and close stay as they are
        opening = ("these slides go into an existing deck after its own slides: NO cover, NO agenda, NO divider and "
                   "NO closing slide, only content slides (charts, tables, comparisons) that make the brief's points; ")
        closing = ""
    # ---- stage 1b: the dossier. Research the company BEFORE planning: what changed in the business, the latest
    # results, guidance, deals, news (engines/research/dossier.py). Its facts join the brief's; its list of structural
    # changes and unanswered questions goes to the planner.
    dossier = None
    subjects: list[str] = []                           # the companies the brief is about: research stays on them
    kept = cp.get("research")
    if isinstance(kept, dict):                         # resumed: the dossier and the peers as the first run found them
        dossier, subjects[:] = kept.get("dossier"), list(kept.get("subjects") or [])
        facts[:] = list(kept.get("facts") or facts)
    elif not insert and not start and os.environ.get("MH_DOSSIER", "1") != "0":
        from engines.forge import critics as _CR, research as _RS
        ok_, why_ = _RS.allowed(client, rules, brief, research)
        if ok_ and deck_kind == "occasion" and research is not True:   # a family's names are nobody's to search for
            ok_, why_ = False, "research off for this request: a family occasion"
        if not ok_:                                   # never silent: a deck with no researched numbers says why
            print(f"RESEARCH: skipped ({why_})", file=sys.stderr)
            (out / "research_skipped.json").write_text(json.dumps({"why": why_}))
            TLN.fallback("research dossier", why_)
            if not _RS.user_choice(why_):             # the reply says so, unless the user turned research off
                TLN.lost("Outside research", why_)
        if ok_:
            from engines.research.dossier import build_dossier
            # research sized to the deck: one slide spent 6 of its 12 minutes here (live run, Dec 2026), a 12-slide
            # deck 330 s of a 20-minute build (release gate, 0.0.36). The stage is named, so the user sees it.
            _few = slides_wanted <= 2
            _stage("researching the subject")
            dossier = build_dossier(brief, facts, client=client,
                                    models=_CR.text_models(_CR.settings(rules)) or [MODEL], out_dir=str(out),
                                    rules=rules, task_id=f"{task_id}-dossier",
                                    max_questions=6 if _few else 10 if slides_wanted <= 5 else 12,
                                    time_budget_s=60 if _few else 75)           # 270 s held the Edita deck (0.0.37)
            facts.extend(dossier["facts"])
            _dfail = [f for f in dossier.get("failures") or [] if isinstance(f, str)]   # its own steps, not a blocked page
            if _dfail:
                TLN.lost("Part of the research", "; ".join(_dfail[:2]))
            from engines.research.dossier import sec_filer     # SEC and US quotes only for US-listed subjects
            subjects[:] = [c.get("short") or c.get("name") for c in (dossier.get("identity") or {}).get("companies")
                           or [] if isinstance(c, dict) and sec_filer(c)]
        # peers and their multiples, computed in code: without a comparison the synthesis can only say "own it, the
        # cash is fine" (engines/forge/peers.py; MH_PEERS=0 off). One model call names the peers, the SEC file checks them.
        from engines.forge import peers as _PEL        # a subject listed outside the US: its regional peers too
        _ids = [c for c in ((dossier.get("identity") or {}).get("companies") or []) if isinstance(c, dict)] \
            if ok_ and isinstance(dossier, dict) else []
        _mkt = str(((dossier.get("identity") or {}).get("market") or {}).get("name") or "") if _ids else ""
        _local = not subjects and len(_ids) == 1 and _PEL.local_subject(_mkt, str(_ids[0].get("ticker") or ""))
        # a one- or two-slide deck skips the peer set unless the request is about a comparison: the peer call and its SEC
        # checks were part of the fixed minutes a one-slide deck spent (about 8 minutes live, 0.0.35)
        _peers_asked = re.search(r"(?i)\bpeers?\b|compar|competit|multiples?\b|valuation|versus|\bvs\.?\b", brief.split("\n--- ", 1)[0])
        if (len(subjects) == 1 or _local) and os.environ.get("MH_PEERS", "1") != "0" and (not _small_deck(slides_wanted) or _peers_asked):
            from engines.forge import peers as _PE
            from engines.forge.research import next_fact_no as _nf
            try:
                pf, pused = _PE.peer_facts(
                    subjects[0] if subjects else str(_ids[0].get("short") or _ids[0].get("name") or ""), facts,
                    lambda sy, us: _call(client, MODEL, sy, us, f"{task_id}-peers", 1500), _nf(facts),
                    market=_mkt, local=bool(_local))      # an SEC filer keeps US peers
                if pf:
                    facts.extend(pf)
                    dossier["facts"] = list(dossier.get("facts") or []) + pf
                    dossier["peers"] = pused
            except Exception as _pe:  # noqa: BLE001 - no comparison is a thinner deck, never a failed build
                swallowed(_pe, "forge.build.peers")    # an outage was already waited out by the guard: say what was lost
                TLN.lost("the peer comparison", f"{type(_pe).__name__}: {_pe}")
        ck("research", {"dossier": dossier, "subjects": subjects, "facts": facts})
    from engines.forge import thin as _THIN
    _thin_tpl = kit_template(template, brand)
    if _THIN.on(client, insert, start, fixed_pages, revise, _thin_tpl, house_rules, strict):
        _stage("writing the deck (thin path)")
        try:                                   # answer first, then the pages in parallel; any failure falls through to the full pipeline
            _res = _THIN.run(client, MODEL, brief, facts, out, task_id,
                             lambda sy_, us_, mt_: _call(client, STORY_MODEL, sy_, us_, f"{task_id}-answer", mt_),
                             theme=json.dumps(theme or brand or {}) if (theme or brand) else "",
                               template=_thin_tpl, palette=_THIN.palette_from(theme))
            if _res:
                _res["density"] = density
                return _res
            TLN.fallback("thin deck path", "no deck came out; the full pipeline took over")
        except Exception as _te:  # noqa: BLE001 - a file always comes out
            swallowed(_te, "forge.build.thin")
            TLN.fallback("thin deck path", f"{type(_te).__name__}: the full pipeline took over")
    from engines.forge import synthesis as SY
    kept_f = cp.get("facts")                     # resumed after the facts were gathered: none of it is fetched again
    if not isinstance(kept_f, dict):
        kept_f = None
    if not insert and not start and not fixed_pages and dossier and len(subjects) == 1 and SY.on(client) and kept_f is None:
        try:                                     # filings, guidance, street targets, news with source and date (packfacts.py)
            from engines.forge import packfacts as _PK
            from engines.forge.research import next_fact_no as _nf3
            _co = next((c for c in (dossier.get("identity") or {}).get("companies") or [] if isinstance(c, dict)), None)
            _pf, _ps = _PK.facts(_co, _nf3(facts))
            if _pf:
                facts.extend(_pf)
                dossier["facts"] = list(dossier.get("facts") or []) + _pf
            dossier["pack"] = _ps
        except Exception as _ke:  # noqa: BLE001 - a thinner deck, never a failed build
            swallowed(_ke, "forge.build.packfacts")
    # the DCF this engagement built: its headline figures enter as facts read from the workbook's named cells, so the deck
    # quotes the model and never a number a writer typed (engines/review/engagement.py, forge/peers.workbook_facts)
    if not insert and not start and kept_f is None:
        try:
            from engines.review import engagement as _EG
            from engines.forge import peers as _PE2
            from engines.forge.research import next_fact_no as _nf2
            _wb = _EG.workbook(project or out)
            if _wb:
                facts.extend(_PE2.workbook_facts(_wb, _nf2(facts)))
        except ImportError:                            # the engagement record is not in this build
            pass
        except Exception as _we:  # noqa: BLE001
            swallowed(_we, "forge.build.workbook_facts")
    calls = intent_calls
    findings = ""
    if dossier:
        from engines.research.dossier import brief_block
        findings = brief_block(dossier)
    # ---- stage 1c: a sized market. A request for TAM, SAM and SOM (or a market size) is answered with figures: the
    # researched ones, else bands sized from labelled assumptions with the method on the slide (a live build that
    # found nothing delivered "the evidence gives no sized TAM, SAM or SOM"). Bands the facts give that do not nest,
    # and sums in a fact that do not hold, go to the planner as notes (engines/forge/sizing.py).
    from engines.forge import sizing as SZ
    request_txt = brief.split("\n--- ", 1)[0]
    sizing_on = SZ.sizing_asked(request_txt) and not insert
    bands_on = SZ.bands_asked(request_txt) and not insert
    sizing_method = None
    if bands_on:
        findings = (findings + "\n\n" if findings else "") + SZ.BANDS_NOTE
    if sizing_on:
        mk, geo = SZ.market_of(request_txt)
        ident = (dossier or {}).get("identity") or {}
        if isinstance(ident.get("market"), dict) and ident["market"].get("name"):
            mk, geo = ident["market"]["name"], ident["market"].get("geography") or geo
        words = re.findall(r"[A-Za-z]{3,}", f"{mk} {geo}")
        if SZ.sized_by(facts, words):
            sizing_method = "sourced"
        elif not start and kept_f is None:
            from engines.forge import critics as _CR
            from engines.forge.research import next_fact_no as _nfn
            what = (f"{mk} in {geo}" if mk and geo else mk) or request_txt[:300]
            try:
                got = SZ.assumption_facts(what, client, _CR.text_models(_CR.settings(rules)) or [MODEL], _nfn(facts),
                                          task_id=f"{task_id}-sizing", known=SZ.market_facts(facts, words))
            except Exception:  # noqa: BLE001 - no assumptions: the slide check still refuses an empty sizing
                got = []
            if got:
                facts.extend(got)
                sizing_method = "assumptions"
                findings = (findings + "\n\n" if findings else "") + SZ.SIZING_NOTE
    fact_notes = SZ.fact_notes(facts)
    if fact_notes:
        findings = (findings + "\n\n" if findings else "") + (
            "The facts' market sizes do not reconcile; plan around it (use bands that nest, sums that hold):\n"
            + "\n".join(f"- {m}" for m in fact_notes[:6]))
    if strict and house_rules and house_rules.strip():     # the template's own rules go to the planner
        findings = (findings + "\n\n" if findings else "") + (
            "The company's template comes with house rules. Write every slide so it follows them:\n"
            + house_rules.strip()[:4000])
    fact_txt = "\n".join(f"{f['id']}: {f['text']}" for f in facts)

    # ---- stage 1b+: DEEP RESEARCH (MH_DECK_AUTHOR=md|vp). First principles: the deck that scored 8.0 stood on 205 sourced
    # facts, ours on 9 to 18. The model lists what a 10 needs (from the request and the MD playbook), and every question is
    # researched from primary sources in parallel, widened caps, before any plan is made.
    answer_hyp = ""
    if os.environ.get("MH_DECK_AUTHOR", "") in ("md", "vp") and not start and not insert and kept_f is None:
        try:
            from engines.forge import research as _RSD, critics as _CRD
            _okd, _whyd = _RSD.allowed(client, rules, brief, research)
            if _okd:
                _stage("researching from primary sources")
                _ap = _RSD.answer_plan(lambda sy_, us_, mt_: _call(client, STORY_MODEL, sy_, us_, f"{task_id}-answer", mt_), brief, deck_kind)
                calls += 1 if _ap else 0
                answer_hyp = _RSD.answer_text(_ap)                    # the answer first; research then fetches exactly its numbers
                (out / "answer_plan.json").write_text(json.dumps(_ap, indent=1))
                _dq = _RSD.deep_questions(lambda sy_, us_, mt_: _call(client, STORY_MODEL, sy_, us_, f"{task_id}-deepq", mt_),
                                          brief, deck_kind, facts, int(os.environ.get("MH_DEEP_QUESTIONS") or 30))
                calls += 1
                _dq = (_RSD.answer_questions(_ap) + (_dq or []))[:int(os.environ.get("MH_DEEP_QUESTIONS") or 30) + 8]
                if _dq:
                    _rd = _RSD.investigate(_dq, facts, client=client, models=_CRD.text_models(_CRD.settings(rules)) or [MODEL],
                                           out_dir=str(out), rules=_RSD.deep_rules(rules, len(_dq)), task_id=f"{task_id}-research-deep",
                                           names=subjects if dossier is not None else None)
                    _keep = _RSD.drop_secondary(_rd["facts"], 12)
                    _rd["dropped_secondary"] = len(_rd["facts"]) - len(_keep)
                    facts.extend(_keep)
                    (out / "deep_research.json").write_text(json.dumps({"questions": _rd.get("questions"), "new_facts": len(_keep), "dropped_secondary": _rd["dropped_secondary"]},
                                                                      indent=1, default=str))
        except Exception as _de:  # noqa: BLE001 - thinner facts, never a failed build
            swallowed(_de, "forge.build.deep_research")
            TLN.lost("The research from primary sources", f"{type(_de).__name__}: {_de}")
    if kept_f is not None:
        facts[:] = list(kept_f.get("facts") or facts)
        findings, sizing_method = str(kept_f.get("findings") or ""), kept_f.get("sizing_method")
        fact_notes, answer_hyp = list(kept_f.get("fact_notes") or []), str(kept_f.get("answer_hyp") or "")
        dossier, calls = kept_f.get("dossier", dossier), int(kept_f.get("calls") or 0)
    else:                                         # the facts as the slides will use them, on disk from here on
        if not any(str(f.get("id") or "").startswith("W") and f.get("calc") for f in facts):
            from engines.forge.data_claims import derived_facts     # size x rate for every row: a true 456,000 was "in no fact",
            facts.extend(derived_facts(facts))                      # and three slides were written again for it
        (out / "facts.json").write_text(json.dumps(facts, indent=1))
        ck("facts", {"facts": facts, "findings": findings, "sizing_method": sizing_method, "fact_notes": fact_notes,
                     "answer_hyp": answer_hyp, "dossier": dossier, "calls": calls}, files=[out / "facts.json"])
    from engines.forge.validate_pptx import know as _know
    _know(rules, facts)                           # which figures are the user's own: the check of words against charts needs them
    # ---- a deck of one to three pages for somebody who decides: a page for each decision, from the record of what was asked, and no
    # cover, agenda or closing page inside the limit (engines/forge/decide.py). Anything it cannot write goes the longer way below.
    from engines.forge import decide as _DEC, decision_page as _DPG, exhibits as _XH, notes as _NTD

    def _page():                                  # the page the slides are drawn on, for the room their words have
        return _DPG.on_page(template, brand, theme, off=strict and firm_mode() == "strict")
    def _reads(what_, sy_, us_):                  # somebody who did not write the pages; what an answer comes to may be read by their writer
        from meshpool_harness.core.models import second_reader
        model_ = second_reader(STORY_MODEL) or (STORY_MODEL if what_ == "decided" else "")
        try:
            return _call(client, model_, sy_, us_, f"{task_id}-{what_}", 4000, as_said=True) if model_ else None
        except Exception as _rx:  # noqa: BLE001 - nobody read it: the reply says so
            swallowed(_rx, "forge.build.reads")
            return None
    if _DEC.wanted(slides_wanted, _REC.sheet(_folder), intent, insert=insert, start=start, fixed=fixed, named=bool(each_asked), plain=plain_deck):
        _stage("writing the pages the decision needs")
        try:
            _res = _DEC.run(lambda sy_, us_, mt_: _call(client, STORY_MODEL, sy_, us_, f"{task_id}-pages", mt_), brief, facts, out, slides_wanted,
                            lambda sl_, path_: render(sl_, path_, template=template, theme=theme, density=density, brand=brand, carry=False, strict=False,
                                                      notes=_NTD.wanted(brief.split("\n--- ", 1)[0])),
                            lambda path_, nodes_, r_: validate(path_, rules, brief={"slide_count": slides_wanted, "opening": False, "closing": False},
                                                               provenance=json.loads(Path(r_["provenance"]).read_text()), storyline={"nodes": nodes_},
                                                               render=True, density=density), folder=_folder, intent=intent,
                            words=int(rules["pptx"]["titles"]["max_words"]), frame=_page, read=_reads)
        except Exception as _dx:  # noqa: BLE001 - a file always comes out
            swallowed(_dx, "forge.build.decide")
            _res = None
        if _res:
            _res.update(density=density, calls=_res["calls"] + calls)
            return _res
        TLN.fallback("pages planned from the decision", "no page came of it; the full pipeline took over")
    # a longer deck starts from the decisions: their pages are written first and open it, and the others are planned around them
    lead: dict = {}
    lead_n = _DEC.leading(slides_wanted, _REC.sheet(_folder)) if not (insert or start or fixed or each_asked or outline or plain_deck) else 0
    if lead_n:
        lead = cp.get("lead") or {}
        if not lead:
            _stage("writing the pages the decision needs")
            try:
                lead = _DEC.lead(lambda sy_, us_, mt_: _call(client, STORY_MODEL, sy_, us_, f"{task_id}-lead", mt_), brief, facts, lead_n, slides_wanted,
                                 folder=_folder, intent=intent, words=int(rules["pptx"]["titles"]["max_words"]), frame=_page, read=_reads) or {}
            except Exception as _dx:  # noqa: BLE001 - the storyline carries the decisions then
                swallowed(_dx, "forge.build.lead")
            calls += lead.get("calls", 0)
            if lead:
                ck("lead", lead)
            else:
                TLN.fallback("pages that open the deck with the decisions", "none could be written; the storyline carries the decisions")
        narrative_n = max(1, narrative_n - len(lead.get("slides") or []))
        fixed_txt += _DEC.lead_txt(lead.get("slides") or [], _REC.sheet(_folder))
        if lead and not ends["closing"]:
            closing = "end with what happens before the money moves, the work starts or the plan is signed: each step with who does it and by when."
    # ---- stage 1c: synthesis. The analysis the deck argues, before any slide is planned (engines/forge/synthesis.py):
    # the question, the governing thought, 3-5 arguments with evidence, reasoning and implication, the drivers,
    # causes, risks, scenarios and surprises, the counter-argument and the recommendation
    from engines.forge import synthesis as SY
    synthesis_on = SY.on(client) and not insert and not _small_deck(slides_wanted) and deck_kind != "occasion"   # a one-pager is planned from the facts
    syn: dict = {}
    kept = cp.get("synthesis") if synthesis_on and not start else None
    if isinstance(kept, dict):                   # resumed: the analysis the first run worked out
        syn, calls = dict(kept.get("analysis") or {}), max(calls, int(kept.get("calls") or 0))
    elif synthesis_on and not start:
        _stage("working out what the facts mean")
        syn, syn_log = SY.synthesize(lambda sys_, user_, tid_, budget_: _call(client, STORY_MODEL, sys_, user_, tid_,
                                                                              budget_),
                                     (brief + "\n\n" + intent_txt) if intent_txt else brief, facts, findings, task_id)
        calls += syn_log.get("calls", 0)
        if syn_log.get("error"):      # the storyline is planned without the analysis: the reply says so
            TLN.lost("The analysis step (what the facts mean together)", syn_log["error"])
        try:                          # what the MD objected to teaches the next deck (the team's lasting rules)
            _md = (syn_log.get("consult") or {})
            if _md and not _md.get("accept") and _md.get("objections"):
                from engines.review import memory as _MEM2
                _l2 = [f"Before building, the MD pushed back on an analysis: {o}" for o in _md["objections"][:3]]
                _MEM2.record("slides", _l2, "md one-on-one")
                _MEM2.record("analyst", _l2, "md one-on-one")
        except Exception as _swx:  # noqa: BLE001 - lessons are best effort
            swallowed(_swx, "forge.build.consult_lessons")
        (out / "synthesis.json").write_text(json.dumps({"analysis": syn, "log": syn_log}, indent=1))
        ck("synthesis", {"analysis": syn, "calls": calls}, files=[out / "synthesis.json"])
    elif start and (out / "synthesis.json").exists():
        try:
            syn = json.loads((out / "synthesis.json").read_text()).get("analysis") or {}
        except Exception as _sx:  # noqa: BLE001 - a resumed run without its analysis
            swallowed(_sx, "forge.build.synthesis_resume")
    syn_txt = SY.block(syn)
    if syn_txt and intent_txt:                       # the planners and writers read what the deck is for first
        syn_txt = intent_txt + "\n\n" + syn_txt

    # ---- stage 2: storyline (ghost deck)
    viz_cons = VG.constraints_for(template, strict and firm_mode() == "strict", brief, house_rules)   # what a company master or the brief rules out
    _md_top = ""
    if bank_rules and not plain_deck and os.environ.get("MH_DECK_AUTHOR", "") not in ("md", "vp") and os.environ.get("MH_MD_PLAYBOOK_TOP", "1") != "0":
        try:                                           # the MD's most frequent demands reach every planner, not only the
            from engines.forge import md_playbook as _MDP0     # MD-as-author path (which gets the whole playbook)
            _md_top = _MDP0.top(int(os.environ.get("MH_MD_PLAYBOOK_TOP_N") or 5))
        except Exception as _mx:  # noqa: BLE001 - the planner plans without it
            swallowed(_mx, "forge.build.md_top")
    visuals_ = VISUALS                                 # a pitch opens on the company and its proof, not on a summary page
    if deck_kind in OC.ASKS or lead:
        visuals_ = VISUALS.replace("slide 2 (after the cover) is the executive_summary; ", "")
    count_txt = f"{'At most' if at_most else 'Exactly'} {narrative_n - div_room} slides" + (
        " (the request gives no number: as few as say everything it has to say, each with a point of its own)" if at_most else "")
    read_txt = {"present": "Slides are PRESENTED: one exhibit and few words carry each title, the detail goes in the notes.",
                "balanced": "Each slide can be read alone, without crowding it."}.get(
                    density, "Slides are READ, not presented: dense, with the full text, data and charts that prove the title.")
    story_sys = f"""You are an engagement manager at a top strategy firm. Plan the storyline
before any slide exists. Return JSON: {{"governing_thought": str, "structure": "SCR",
"slides": [{{"node": "1.1", "section": str, "section_no": "1", "section_icon": "one-word meaning", "title": str,
"archetype": str, "visual": str, "intent": str, "evidence": [fact ids], "needs": "what the slide must show",
"dashes": ["a supporting fact or number that proves the title, with its fact id, e.g. 'FCF margin 36% (F12)'"]}}]}}.
This is a DOT-DASH: each title is a dot (the key message) and its dashes are the supporting facts under it. Make the logic tight here, before any slide is written: read the dots alone as the story, and check every dot is proved by its dashes. At least 2 dashes on every content slide.
Section names are one-line CLAIMS of at most 14 words, each stating what that section proves ("Peers pay 30% less for the same cash flow"), never bare topic labels; they become the agenda lines. Do NOT
plan an agenda slide: the engine adds it from your sections. The executive summary has one point per section, in the
same order: the section numbers on the later slides refer back to its numbered points (the BCG tracker).
{count_txt}: {opening}then the argument in {"exactly 4" if div_room else "3-4"} sections; {closing} Use the archetypes below.{fixed_txt}
{STORY[density]}
{CONSULTING}
{visuals_}
{VG.menu(viz_cons)}
{layout_catalogue()}{rubric("storyboard")}
Each slide must have the evidence its point needs. Plan ONLY slides whose evidence
is in the facts: a table needs >= 3 comparable rows of facts, a chart >= 3 data
points in one unit. If the facts are thin on a point, merge it into another slide instead of planning a gap. Read top to bottom, the titles alone must tell the whole story; no two titles
make the same point. Titles are ACTION TITLES stating the conclusion the slide proves, with a number where a fact
supports it (never "The effect of X on Y": "X raises Y by 12% because ..."), under the title rule below. {read_txt} Choose varied archetypes that prove each title.{SY.story_rules() if syn_txt else ""}
{wr_block(density, deck=True, rules=rules)}{_md_top}
{help_}"""
    if plain_deck:
        story_sys = OC.story_prompt(deck_kind, count_txt, opening, closing, fixed_txt, density == "present",
                                    CONSULTING, wr_block(density, deck=True, rules=rules), VG.menu(viz_cons), help_)
    story_sys += _DEC.LEFT_OPEN + 'Here "ask" stands beside "slides" in the JSON, and what a slide has to say of a corrected figure stands in its "needs".\n'
    from engines.forge.frame import frame_block, frame_brief   # the deck's shape, fixed before any model plans it
    frame = cp.get("frame")
    if not isinstance(frame, dict):
        frame = frame_brief(brief, slides_wanted - len(lead.get("slides") or []), intent)
        if lead:                                          # the opening pages are the summary
            frame["skeleton"] = [b_ for b_ in frame["skeleton"] if not b_.startswith("Executive summary")] or frame["skeleton"]
        if each_asked:                                    # the request's own slides, not the stock ones of this kind of deck
            frame.update(no_cover=bare, skeleton=[SBS.topic(x) for x in each_asked[0 if bare else 1:]])
        ck("frame", frame)
    frame_txt = frame_block(frame)
    (out / "frame.json").write_text(json.dumps(frame, indent=1))
    # MD AS AUTHOR (MH_DECK_AUTHOR=md; owner Dec 2026: the builder and the grader disagreed, so the grader writes the plan):
    # the MD persona and its own rubric are the author of the storyline, page by page, including the exhibit and library
    # layout of each page; the partner re-plan, storyboard loop and MD one-on-one are skipped because the author is the MD
    author_md = os.environ.get("MH_DECK_AUTHOR", "") in ("md", "vp") and not start and not insert
    if author_md:
        from engines.review import personas as _PS
        from engines.forge import md_playbook as _MDP
        try:
            from engines.forge import company_skill as _CS0
            _skb = (_CS0.active() or _CS0.Skill(_CS0.build(None))).brief()[:2500]
        except Exception:  # noqa: BLE001 - no skill index: the author plans without it, the code writer still asks it
            _skb = ""
        _who = (_PS.PERSONAS["md"]["who"] + " " + _PS.PERSONAS["md"]["voice"]
                + "\n\nYou are not reviewing this deck, you are WRITING it: you author the page plan that you will later "
                  "grade, so write the deck you would give 10/10. Your own checklist, which you apply to others, is the spec:\n"
                if os.environ.get("MH_DECK_AUTHOR") == "md" else
                "You are a vice president at a bulge-bracket bank who builds the decks an MD signs. The MD has handed you "
                "everything they know: their full checklist below and what a 10 looks like. You are building a 10; a different "
                "MD, who has not seen your work being made, will grade it. The MD's checklist is your spec:\n")
        story_sys = (_who
                     + _PS.rubric_text("storyboard") + "\n\nWHAT THE MD ALWAYS DEMANDS (from every past review, most frequent first):\n" + _MDP.load()
                     + ("\n\nTHE HOUSE SKILL INDEX (slide types, library kinds, charts, icons):\n" + _skb if _skb else "")
                     + "\n\n" + story_sys
                     + '\nFor every slide ALSO decide its exhibit, in a field "exhibit": {"kind": one of cycle, process, '
                       'timeline, funnel, pyramid, matrix, venn, chart, table, kpi, text, "library_kind": the library layout '
                       'kind to draw it with when one fits (cycle, process_flow, funnel, pyramid, matrix, timeline, venn) or "", '
                       '"chart_kind": the chart kind when a chart, "why": one line}. Prefer a library layout or a chart over '
                       'a plain table on every page where the evidence allows; vary the exhibits so no two pages repeat a layout. '
                       'Every number in a title or dash must carry a fact id from the facts; use primary sources over wiki pages; '
                       'one quantity has one value on every page.')
    kept_st = cp.get("storyline") if not start else None
    if not (isinstance(kept_st, dict) and isinstance(kept_st.get("story"), dict) and kept_st["story"].get("slides")):
        kept_st = None
    story, why = (start_story if start else kept_st["story"] if kept_st else {}), ""
    made_here = False                                      # the plan came from plan_b.py: the model gave none
    if not start and not kept_st:
        _stage("planning the storyline")
    from engines.forge import plan_b as PB
    # in full, once more with room when the answer could not be read, then as a short request a model answers at once;
    # a model that thought itself out of room on the full request does the same on it again, so that goes straight to
    # the short one (0.0.52: 19 minutes, no plan, no deck)
    tries = [] if start or kept_st else [("full", b_) for b_ in ((min(32000, 10000 + 2000 * narrative_n),) * 2 if author_md
                                                                 else (8000, 16000))] + [("short", 6000)]
    down = None

    def ask_plan(how, budget):
        nonlocal why, down, calls, tries
        got = None
        try:
            fact_txt = "\n".join(f"{f['id']}: {f['text']}" for f in facts)       # the facts as they are NOW: the deep research came after the first list
            if how == "short":
                s_sys, s_user = PB.short_request(brief, narrative_n - div_room, frame_txt, facts, opening, closing)
                got = _call(client, STORY_MODEL, s_sys + fixed_txt, s_user, task_id + "-story-short", budget)
            else:
                got = _call(                # an outage is waited out by the guard, as for every stage
                client, STORY_MODEL, story_sys, f"{frame_txt}\n\n{intent_txt}\n\nBrief:\n{brief[:14000]}\n\nFacts (cite by id):\n{fact_txt}\n\n{answer_hyp}"
                + (f"\n\n{findings}" if findings else "")
                + (f"\n\nTHE ANALYSIS:\n{syn_txt}" if syn_txt else ""), task_id + "-story", budget)
        except (RuntimeError, ValueError, OSError) as e:
            why, down = str(e), e if _model_down(e) else None
            if down is not None or isinstance(e, TLN.BudgetSpent):
                tries.clear()                 # nothing answers: asking in other words would only wait it out again
                return None
            if isinstance(e, TLN.TimedOut) or "returned no JSON" in why:
                tries[:] = [t_ for t_ in tries if t_[0] == "short"]
        calls += 1
        return got
    if tries:
        story = whole_plan(ask_plan, tries, 0 if at_most or insert else narrative_n - div_room)
        if plan_slides(story):
            down = None                       # an earlier answer holds, whatever became of the next one
    if not (isinstance(story, dict) and [x for x in story.get("slides") or [] if isinstance(x, dict)]):
        if down is not None or start:                   # the service itself is down, or a resumed run lost its storyline
            raise RuntimeError(f"storyline came back empty from {STORY_MODEL}: {why or 'no slides'}")
        # the one step a deck could not be built without: the plan is made from the request and the facts (plan_b.py)
        made_here = True
        story = PB.plan(brief, narrative_n - div_room, frame, facts, cover=not bare, closing=ends["closing"], at_most=at_most)
        TLN.fallback("storyline", why or "no slides")
    if syn.get("governing_thought") and isinstance(story, dict) and not story.get("governing_thought"):
        story["governing_thought"] = syn["governing_thought"]
    def variety(sl_):                                 # the pages of the decisions stand where a summary would: none is asked for beside them
        return [m_ for m_ in story_variety(sl_, brief, deck_kind, facts) if not (lead and "must be the executive_summary" in m_)]

    def story_notes(sl_):
        """The visual plan's faults and what the request asks for that no slide holds: one revision for both."""
        return variety(sl_) + ASK.missing(sl_, asked_for)
    notes = variety([x for x in story.get("slides", []) if isinstance(x, dict)]) if not insert else []
    if notes:                                    # alone, a missing ask costs no call: cover_plan puts it in below
        notes += ASK.missing([x for x in story.get("slides", []) if isinstance(x, dict)], asked_for)
    planned = [x for x in story.get("slides", []) if isinstance(x, dict) and x.get("archetype") != "agenda"]
    short_by = narrative_n - div_room - len(planned) if not insert and not at_most else 0
    if short_by > 0:                              # the brief's count is the count (P16): a short storyboard grows
        notes.append(f"plan exactly {narrative_n - div_room} slides; you planned {len(planned)}: add {short_by} slide(s) "
                     "from evidence the deck has not used yet, each with its own exhibit")
    keep_txt = "" if at_most else "the number of slides, "
    if notes and not author_md and not kept_st and (len(story.get("slides") or []) >= 4 or short_by > 0):
        try:                                     # the partner's read of the storyboard, sent back once
            again = _call(client, STORY_MODEL, f"You revise {'a' if plain_deck else 'a consulting'} storyboard. Keep the governing "
                          f"thought, {keep_txt}the order of the argument and the evidence; change archetypes, "
                          "visuals and, where needed, titles so every point below is fixed. Return the same JSON shape.\n"
                          + (OC.VISUALS if plain_deck else VISUALS) + "\n" + help_, "Fix:\n- " + "\n- ".join(notes) + "\n\nStoryboard:\n"
                          + json.dumps(story), task_id + "-story2", 12000)   # 6000 cut a plan of six slides short
            calls += 1
            n_again = len([x for x in again.get("slides") or [] if isinstance(x, dict)
                           and x.get("archetype") != "agenda"]) if isinstance(again.get("slides"), list) else 0
            closer = short_by > 0 and abs(n_again - narrative_n + div_room) < short_by
            if isinstance(again.get("slides"), list) and (closer or (
                    (at_most and 3 <= n_again <= narrative_n or abs(len(again["slides"]) - len(story["slides"])) <= 1) and
                    len(story_notes(again["slides"])) < len(notes))):
                story = again
        except Exception as _swx:
            swallowed(_swx, "forge.build.build")

    # ---- stage 2b: the storyboard loop. The senior partner and the MD read the ghost deck before any slide is
    # written; what they say is missing goes to a focused research step, and the storyline is re-planned with their
    # issues and the new facts, until both sign off or the round cap (engines/forge/critics.py, research.py)
    from engines.forge import critics, research as RS
    cfg = critics.settings(rules)
    cfg["analysis"] = syn_txt or intent_txt            # the reviewers read the deck against its intent and synthesis
    panel_on = critics.personas_on(client, rules) and not insert
    rs_ok, rs_why = RS.allowed(client, rules, brief, research)
    rcaps = RS.caps(rules)
    research_steps = 0
    research_log: list[dict] = []
    sb: dict = {"rounds": [], "research_allowed": rs_ok, "why_no_research": rs_why or None}
    if kept_st:                                        # resumed: the storyboard as the first run left it
        sb = dict(kept_st.get("sb") or sb)
    elif panel_on and not start and not author_md and not fast:   # a resumed run keeps its storyline; the deck panel still runs
        max_sb = _cap(max(1, int(os.environ.get("MH_STORYBOARD_ROUNDS") or cfg["max_storyboard_rounds"])))
        for rnd in range(1, max_sb + 1):
            if rnd > 1 and TLN.over_budget("storyboard review"):
                break
            _stage(f"reviewers read the storyline (round {rnd})")
            mat = critics.storyboard_material(story, facts, brief, narrative_n, agenda=agenda)
            if syn_txt:
                mat += ("\n\nTHE ANALYSIS the deck must argue (fail a storyline that drops an argument, the "
                        "recommendation, or turns insights into descriptions of the data):\n" + syn_txt)
            pn = critics.run_panel(client, "storyboard", mat, critics.text_models(cfg), bar=cfg["bar"],
                                   timeout=float(cfg["timeout_s"]), task_id=f"{task_id}-sb{rnd}", who=cfg["who"])
            calls += len(pn["reviews"])
            entry = {"round": rnd, "storyline": story, "panel": pn, "score": critics.score(pn),
                     "signed_off": pn["signed_off"]}
            sb["rounds"].append(entry)
            if len(pn["not_run"]) == len(pn["reviews"]):
                sb["reviewers_down"] = critics.why_not_run(pn)   # the deck panel of this build does not wait again
                sb["_down_errors"] = {r.get("persona"): r.get("error") for r in pn["reviews"]}
            if pn["signed_off"] or len(pn["not_run"]) == len(pn["reviews"]) or rnd == max_sb:
                break
            new: list[dict] = []
            qs = RS.questions_from(pn, int(os.environ.get("MH_RESEARCH_QUESTIONS") or rcaps["max_questions"]))
            if qs and rs_ok and research_steps < int(rcaps["max_research_steps"]):
                res_ = RS.investigate(qs, facts, client=client, models=critics.text_models(cfg), out_dir=str(out),
                                      rules=rules, task_id=f"{task_id}-research-sb{rnd}",
                                      names=subjects if dossier is not None else None)
                research_steps += 1
                new = res_["facts"]
                facts.extend(new)
                entry["research"] = res_
                research_log.append(dict(res_, step=f"storyboard round {rnd}"))
            elif qs:
                entry["research"] = {"skipped": rs_why or "research step cap reached",
                                     "questions": [q["question"] for q in qs]}
            entry["new_facts"] = new
            again = replan_storyline(client, story_sys, story, pn, new, entry.get("research"), brief, facts,
                                     narrative_n, f"{task_id}-story-r{rnd}")
            calls += 1
            if not again:
                entry["replanned"] = False
                break
            entry["replanned"] = True
            story = again
        sb["signed_off"] = bool(sb["rounds"]) and sb["rounds"][-1]["signed_off"]
        critics.dump(out / "storyboard.json", sb)
    else:
        sb["off"] = ("slides added to an existing deck" if insert else
                     "fast profile: the storyline is reviewed on the finished deck" if fast and panel_on else
                     "reviewers off (offline client, MH_REVIEW=0, MH_PERSONAS=0 or rules)")
    if story.get("slides") and not insert and not author_md and not fast and not kept_st:   # the MD sees the finished storyline with the whole engagement in view
        try:
            from engines.review import deck_md as _DM
            from engines.review import engagement as _EG
            _proj = os.environ.get("MH_PROJECT") or str(out.parent)
            _EG.note(_proj, "plan", f"deck: {(syn or {}).get('governing_thought') or brief[:200]}", "deck")
            _mdv = _DM.story_consult(lambda sys_, user_, tid_, b_: _call(client, STORY_MODEL, sys_, user_, tid_, b_),
                                     story, brief, _proj, SY.block(syn) if syn else "", task_id)
            calls += 1 if _mdv else 0
            if _mdv and not _mdv["accept"]:
                _again = replan_storyline(client, story_sys, story, _DM.as_panel(_mdv), [], None, brief, facts,
                                          narrative_n, f"{task_id}-story-md")
                calls += 1
                if _again and len(_again.get("slides") or []) >= 1:
                    story = _again
                from engines.review import memory as _MEM3
                _lines = [f"The MD sent a storyline back: {o['issue']} Fix: {o.get('fix', '')}"[:260]
                          for o in _mdv["objections"][:3]]
                _MEM3.record("slides", _lines, "md one-on-one")
                _MEM3.record("analyst", _lines, "md one-on-one")
        except Exception as _mdx:  # noqa: BLE001 - supervision is advice; the build goes on
            swallowed(_mdx, "forge.build.md_story")
            TLN.lost("The MD's read of the storyline", f"{type(_mdx).__name__}: {_mdx}")
    if author_md and rs_ok and story.get("slides") and not kept_st:
        # PLAN-DRIVEN RESEARCH: the author named what each page must prove; every page whose dashes carry fewer than two figures
        # with a fact id gets a targeted primary-source question now, before the writer starts (the storyboard loop that did
        # this is skipped in author mode). water11: the plan asked for fluxes the facts never held.
        try:
            _qs, _thin = [], []
            for _i, _s in enumerate(story["slides"], 1):
                if not isinstance(_s, dict) or _s.get("archetype") in ("cover", "agenda", "section_divider", "closing"):
                    continue
                _nums = [d for d in _s.get("dashes") or [] if re.search(r"\d", str(d)) and re.search(r"\bF\d+\b", str(d))]
                if len(_nums) < 2:
                    _thin.append({"n": _i, "title": _s.get("title"), "needs": _s.get("needs")})
                    _qs.append({"question": f"{_s.get('needs') or _s.get('title')}: the figures (value, unit, year) from a primary "
                                            "source (agency dataset, filing, or the study itself)", "why": str(_s.get("title") or "")[:160]})
            if _thin:                                   # one quantity per question: a search finds one thing at a time
                _atom = RS.page_questions(lambda sy_, us_, mt_: _call(client, STORY_MODEL, sy_, us_, f"{task_id}-pageq", mt_),
                                          _thin, brief)
                calls += 1 if _atom else 0
                _qs = (_atom + _qs) if _atom else _qs
            if _qs:
                _res = RS.investigate(_qs[:max(int(rcaps["max_questions"]), 36)], facts, client=client, models=critics.text_models(cfg),
                                      out_dir=str(out), rules=rules, task_id=f"{task_id}-research-plan",
                                      names=subjects if dossier is not None else None)
                facts.extend(_res["facts"])
                research_log.append(dict(_res, step="plan-driven research"))
                # PER-PAGE GATE: a page is covered when its own questions returned at least two facts. An uncovered page gets a
                # second pass aimed at the company's own annual report and investor pages, then is named in facts_gate.json
                # and in a build note, so the writer states a judgement there and never prints a missing number.
                def _cover(res_):
                    got_ = {}
                    for q_ in res_.get("questions") or []:
                        m_ = re.match(r"page (\d+)", str(q_.get("why") or ""))
                        if m_:
                            got_[int(m_.group(1))] = got_.get(int(m_.group(1)), 0) + len(q_.get("facts") or [])
                    return got_
                _cov = _cover(_res)
                _unc = [t_ for t_ in _thin if _cov.get(t_["n"], 0) < 2]
                if _unc:
                    _who = ", ".join(str(n_) for n_ in (subjects if dossier is not None and subjects else [])[:3])
                    _q2 = [{"question": f"{_who + ' ' if _who else ''}{t_.get('needs') or t_.get('title')}: annual report, investor "
                                        "relations or official statistics page, figures with units and years",
                            "why": f"page {t_['n']}"} for t_ in _unc]
                    _res2 = RS.investigate(_q2, facts, client=client, models=critics.text_models(cfg), out_dir=str(out), rules=rules,
                                           task_id=f"{task_id}-research-plan2", names=subjects if dossier is not None else None)
                    facts.extend(_res2["facts"])
                    research_log.append(dict(_res2, step="plan-driven research, second pass"))
                    for n_, c_ in _cover(_res2).items():
                        _cov[n_] = _cov.get(n_, 0) + c_
                    _unc = [t_ for t_ in _thin if _cov.get(t_["n"], 0) < 2]
                (out / "page_coverage.json").write_text(json.dumps({"covered": _cov, "uncovered": [t_["n"] for t_ in _unc]}))
                if _unc:
                    facts.append({"id": f"F{len(facts) + 1}", "text": "Build note: figures for page(s) " + ", ".join(str(t_["n"]) for t_ in _unc)
                                  + " could not be found in primary sources. Make those pages a reasoned judgement with the figures "
                                  "that ARE in the facts; never print that a figure is missing and never invent one."})
        except Exception as _pe2:  # noqa: BLE001 - thinner facts, never a failed build
            swallowed(_pe2, "forge.build.plan_research")
            TLN.lost("The research for pages short of figures", f"{type(_pe2).__name__}: {_pe2}")
    if author_md and story.get("slides") and not kept_st:         # the answer first, the conclusion last: a rule, not a hope
        try:
            from engines.forge import storycheck as _SC
            _added = _SC.bookends(story, int(slides_wanted or 0))
            if _added:
                research_log.append({"step": "story bookends", "added": _added})
        except Exception as _bx:  # noqa: BLE001
            swallowed(_bx, "forge.build.bookends")
    if not (out / "page_coverage.json").exists():                 # say why there is no per-page coverage, never leave it silent
        (out / "page_coverage.json").write_text(json.dumps({"covered": {}, "uncovered": [], "skipped": {
            "author_md": bool(author_md), "research_ok": bool(rs_ok), "slides": len(story.get("slides") or [])}}))
    if asked_for and not kept_st:                                 # the same record holds what the request itself asked for
        try:
            cov_ = json.loads((out / "page_coverage.json").read_text())
            cov_.update(ASK.cover_plan(story, asked_for, can_draw=VG._allowed(asked_for["form"], None, viz_cons),
                                       may_add=not outline, room=narrative_n))
            (out / "page_coverage.json").write_text(json.dumps(cov_, indent=1))
        except Exception as _ax:  # noqa: BLE001 - the storyline as the model wrote it
            swallowed(_ax, "forge.build.asked_for")
    (out / "storyline.json").write_text(json.dumps(story, indent=1))
    if kept_st:                                        # the facts the storyboard's research added, and its log
        facts[:] = list(kept_st.get("facts") or facts)
        research_log[:] = list(kept_st.get("research_log") or [])
        research_steps, calls = int(kept_st.get("research_steps") or 0), max(calls, int(kept_st.get("calls") or 0))
    elif not start:
        ck("storyline", {"story": story, "facts": facts, "sb": sb, "research_log": research_log,
                         "research_steps": research_steps, "calls": calls}, files=[out / "storyline.json"])
    nodes = [{"id": s.get("node"), "title": s.get("title")} for s in story.get("slides", [])]

    # ---- stage 3: content, one call per slide (in parallel), each with only its own facts
    from concurrent.futures import ThreadPoolExecutor
    plan = _enforce_bookends([x for x in story.get("slides", []) if isinstance(x, dict)
                              and x.get("archetype") != "agenda"
                              and not (bare and x.get("archetype") == "cover")
                              and not (outline and not summed and x.get("archetype") == "executive_summary")
                              and not (lead and x.get("archetype") == "executive_summary" and len(story["slides"]) > narrative_n)], ends)
    # a brief that says "no cover" gets none, even when the model plans one (live build)
    if each_asked and not start:                 # each slide as the request describes it, with the words it uses for it
        plan = SBS.settle([x for x in story.get("slides", []) if isinstance(x, dict) and x.get("archetype") != "agenda"], each_asked)
    if fixed and required_topics and len(plan) > narrative_n:
        # the user's list decides what stays: the cover, then the slides on the topics they named (a live trim kept
        # the executive summary and dropped the situation overview the request listed first)
        keep = [x for x in plan if x.get("archetype") == "cover"][:1]
        for t in required_topics:
            pat = TOPIC_WORDS.get(t, re.escape(t))
            hit = next((x for x in plan if x not in keep and x.get("archetype") not in ("cover", "executive_summary",
                                                                                       "agenda", "closing")
                        and re.search(pat, f"{x.get('title', '')} {x.get('archetype', '')}", re.I)), None)
            if hit:
                keep.append(hit)
        rest = [x for x in plan if x not in keep]
        plan = [x for x in plan if x in keep] + rest[:max(0, narrative_n - len(keep))]
    if fixed and len(plan) > narrative_n:
        # The model often plans more than asked when model pages exist, and the extra slides restate (or worse,
        # re-estimate) those pages' numbers. Keep the opening slides and the closing one, at the asked length.
        plan = plan[:narrative_n - 1] + plan[-1:]
    # The brief's slide count is a hard limit (P16): the storyline model often plans one or two slides more than
    # asked, and the bookends add one; the agenda and the executive summary fit inside the count, never on top.
    if fixed:                                    # the model's pages are the only valuation exhibits (final review: a
        for x in plan:                           # writer-planned football field drew $900m-$900m bars and a hurdle
            if x.get("archetype") in VALUATION_ARCHETYPES and not (   # claim the model contradicts)
                    x.get("archetype") == "waterfall_bridge" and not _VALUE_BRIDGE.search(str(x.get("title") or ""))):
                x["archetype"] = "argument_only"          # 0.0.37: a net debt or cash bridge stays a waterfall
    from engines.forge import chrome as CH            # section dividers (chrome.py): inside the asked slide count
    div_k = CH.divider_count(plan) if not insert and CH.want_dividers(brief, slides_wanted, brand) else 0
    if div_k and not CH.dividers_asked(brief, brand) and len(plan) + div_k > narrative_n:
        div_k = 0                                      # nobody asked for dividers: they never replace a planned slide
    if agenda and not _AGENDA_RE.search(brief or "") and \
            len({str(x.get("section") or "").strip().lower() for x in plan} - {""}) < 2:
        agenda, narrative_n = 0, narrative_n + 1       # an agenda of no sections is an empty page: its place goes to a slide
    if agenda and at_most and not _AGENDA_RE.search(brief or "") and len(plan) < 9:
        agenda = 0                                     # the plan came out short: no map for a deck of a few pages
    plan, cut = fit_count(plan, narrative_n - div_k)
    if cut:
        story["cut_to_fit_count"] = cut
        (out / "storyline.json").write_text(json.dumps(story, indent=1))
    if agenda:
        plan = add_agenda(plan)
    viz_by_node: dict = {}
    if not start and not insert and VG.enabled():   # the deck's visual plan: a form, a chart kind and annotations per slide, by
        try:                                # intent and rhythm, with two other ways to show each (engines/forge/vizgraph.py)
            VG.assign(plan, facts, viz_cons, brief)
            viz_by_node = {str(x.get("node")): x["_viz"] for x in plan if isinstance(x.get("_viz"), dict)}
            (out / "viz_plan.json").write_text(json.dumps([{"node": x.get("node"), "title": x.get("title"),
                                                            **x.get("_viz", {})} for x in plan], indent=1))
        except Exception as _vx:  # noqa: BLE001 - the plan as the storyline made it
            swallowed(_vx, "forge.build.viz_assign")
    if div_k:
        plan = CH.add_dividers(plan, div_k)
    nodes = [{"id": x.get("node"), "title": x.get("title")} for x in plan]

    sizing_txt = ""
    if sizing_on or fact_notes:                    # every writer sees what a sized market must hold
        sizing_txt = ("\n\nA market sizing on this slide: the bands nest (SOM a part of SAM, SAM a part of TAM, each "
                      "no larger than the one above, in one unit, and each band says what it is a part of), and every "
                      "sum, gap, share and conversion stated in the title or a callout holds.")
        if bands_on:
            sizing_txt += " " + SZ.BANDS_NOTE
        if sizing_method == "assumptions":
            sizing_txt += " " + SZ.SIZING_NOTE
        if fact_notes:
            sizing_txt += "\nThe facts as given do not reconcile:\n" + "\n".join(f"- {m}" for m in fact_notes[:6])

    # every writer sees the figures the storyline fixed (writer_rules.figure_sheet), so six writers in parallel quote
    # one value per quantity; and every written slide gets the checker's own rules applied before the draw: fixed in
    # code where it can be, else one targeted call (writer_rules.check_slide), so the repair rounds start with less
    fig_sheet = WR.figure_sheet(plan, syn)
    known_txt = brief + "\n" + "\n".join(str(f.get("text") or "") for f in facts)
    prechecked: list[dict] = []
    tidied: list = []

    def tidy_slide(x, r, rel):
        if not isinstance(r, dict) or os.environ.get("MH_DECK_PRECHECK", "1") == "0":
            return r

        def retry(found, s_):
            tidied.append(x.get("node"))
            return _call(client, MODEL, WR.RETRY + "\n" + WR.block(density, s_.get("archetype"), rules)
                         + TS.block(s_, failures=found) + "\n" + SLIDE_SHAPE,
                         "Problems to fix:\n- " + "\n- ".join(found) + f"\n\nSlide:\n{json.dumps(s_)}\n\nFacts (cite by id):\n"
                         + "\n".join(f"{f['id']}: {f['text']}" for f in rel), f"{task_id}-c{x.get('node')}-tidy", 6000)
        try:
            r, rep_ = WR.check_slide(r, density, rules, known_txt, retry=retry)
            if rep_:
                prechecked.append(dict(rep_, node=x.get("node")))
        except Exception as _wx:  # noqa: BLE001 - the slide as written goes on to the draw and the checks
            swallowed(_wx, "forge.build.precheck")
        return r

    one_slide = {"teaching": "slide of a lesson", "training": "slide of a training session",
                 "occasion": "slide of a family occasion's slideshow"}.get(deck_kind if plain_deck else "", "consulting slide")

    def one(x):
        if x.get("archetype") in ("agenda", "section_divider"):   # built from the storyline, no model call
            return {k: x.get(k) for k in ("node", "archetype", "title", "section") if x.get(k) is not None}
        ev = set(x.get("evidence") or [])
        rel = [f for f in facts if f["id"] in ev] or facts
        if x.get("archetype") in ("executive_summary", "closing"):
            rel = facts                       # they sum up the whole deck: every fact, or they write gaps for known numbers
        spec_txt = ""
        if x.get("archetype") == "layout":                    # the chosen built-in layout's slots, to fill exactly
            try:
                from engines.forge import layouts as LY
                spec = LY.get(x.get("layout") or "")
            except Exception:                                    # noqa: BLE001
                spec = None
            if spec:
                spec_txt = (f'\nThis slide uses built-in layout {spec["id"]} ("{spec["n"]}": {spec["st"]}). Write '
                            '{"archetype": "layout", "layout": "' + spec["id"] + '", "title", "slots": {number: text}, '
                            '"takeaway", "bullets", "source"} and fill EVERY slot, within its words:\n' +
                            "\n".join(f"{k}: {role}: {holds} (<= {mw} words)"
                                       for k, (role, holds, mw) in enumerate(spec["slots"], 1)))
        try:
            from meshpool_harness.assistant import HONESTY
            r_ = _call(client, MODEL, f"""You write ONE {one_slide} as JSON for a renderer that owns all
design. {HONESTY} A number that is not in the facts is written [GAP: what is missing] (a marker for the checks; do not word it as N/A on the slide).
{CONSULTING}
{OC.SPOKEN if plain_deck and density == "present" else WRITE[density]}
{SLIDE_SHAPE}
{SY.writer_rules() if syn_txt and not plain_deck else ""}{rubric("deck")}
{wr_block(density, x.get("archetype"), rules)}{TS.block(x)}
{help_}{spec_txt}{VG.spec_text(x)}{SBS.writer_note(x)}""", (f"The deck's analysis (what this slide's insight serves):\n{syn_txt}\n\n"
                                         if syn_txt else "")
                + "Storyline (whole deck, for context):\n" + "\n".join(f"{y.get('node')}: {y.get('title')}" for y in plan)
                + f"\n\n{fig_sheet}"
                + f"This slide: {json.dumps({k_: v_ for k_, v_ in x.items() if k_ != '_viz'})}\n\nFacts (cite by id):\n"
                + "\n".join(f"{f['id']}: {f['text']}" for f in rel) + sizing_txt, f"{task_id}-c{x.get('node')}", 6000)
        except Exception as e:
            # the model's error is for the log and the chat, never for the user's file (a live deck carried
            # "content failed: claude-sonnet returned no JSON ..." in slide 1's speaker notes)
            if _model_down(e):
                dead_[0] = e
            content_failed.append({"node": x.get("node"), "title": x.get("title", ""), "error": str(e)[:300]})
            print(f"slide {x.get('node')} content failed: {e}", file=sys.stderr)
            return {"archetype": "cover", "node": x.get("node"), "title": x.get("title", "")}
        return tidy_slide(x, r_, rel)
    retried, content_failed = [], []
    dead_: list = [None]                             # the service itself gave up on a slide (not an answer that was no use)

    def one_as_planned(x):
        """The slide as the storyline planned it: a body slide that comes back as a cover or divider (a live build
        drew a planned options table as a dark title page) is written once more, told its archetype."""
        if lead_n and x.get("archetype") == "decision":       # a page of numbered exhibits: its own writer and review (decide.py)
            try:
                got_ = _DEC.proof(lambda sy_, us_, mt_: _call(client, STORY_MODEL, sy_, us_, f"{task_id}-p{x.get('node')}", mt_), x, brief, facts, slides_wanted,
                                  folder=_folder, intent=intent, words=int(rules["pptx"]["titles"]["max_words"]), frame=_page)
            except Exception as _px:  # noqa: BLE001 - the usual writer takes the page
                swallowed(_px, "forge.build.proof")
                got_ = None
            if got_:
                lead.setdefault("proofs", {})[x.get("node")] = got_["left"]
                lead.setdefault("ask", []).extend(got_["ask"])
                return got_["slide"]
            x = dict(x, archetype="exhibit_argument")
        r = one(x)
        if lead_n and isinstance(r, dict) and (one_ := _XH.one_figure(r.get("chart"))):     # one figure as a chart: asked for once more
            retried.append(x.get("node"))
            r2 = one(dict(x, needs=(x.get("needs") or "") + f" The chart written for this slide was no exhibit: {one_}. Say that figure in the title or a line, and "
                      "show what it is held against: each case, period, driver or peer."))
            if isinstance(r2, dict) and r2.get("archetype") not in OPENERS and not _XH.one_figure(r2.get("chart")):
                r = r2
            elif any(r.get(k) for k in ("blocks", "bullets", "points")):      # still one figure: its words stay, the chart goes
                r = dict({k: v for k, v in r.items() if k != "chart"}, archetype="argument_only")
        planned = x.get("archetype")
        if isinstance(r, dict) and planned not in OPENERS and r.get("archetype") in OPENERS:
            retried.append(x.get("node"))
            r2 = one(dict(x, needs=(x.get("needs") or "") + f" This slide MUST be archetype {planned} with its "
                      "exhibit; it is not a cover, title or divider page."))
            if isinstance(r2, dict) and r2.get("archetype") not in OPENERS:
                r = r2
        if planned == "cycle" and isinstance(r, dict) and r.get("archetype") not in ("cycle", *OPENERS):
            got_ = ASK.as_picture(r, x) if len(ASK.stage_steps(r, x.get("stages") or [])) >= 3 else None
            if got_ is None:                         # the stages are not on the page: asked for once more, then drawn by name
                retried.append(x.get("node"))
                r2 = one(dict(x, needs=(x.get("needs") or "") + ' This slide MUST be archetype "cycle" with its "steps", the '
                              "stages in order; not a tree, a table or cards."))
                got_ = r2 if isinstance(r2, dict) and r2.get("archetype") == "cycle" else ASK.as_picture(r, x)
            r = got_ or r
        want_ = x.get("exhibit_asked")
        if want_ and isinstance(r, dict) and r.get("archetype") not in OPENERS and not SBS.holds(r, want_):
            retried.append(x.get("node"))                 # the request names a table and the page came back without one
            r2 = one(dict(x, needs=(x.get("needs") or "") + f" The request asks for a {want_} on this slide and your last reply had none."))
            if isinstance(r2, dict) and r2.get("archetype") not in OPENERS and SBS.holds(r2, want_):
                r = r2
        if isinstance(r, dict) and planned not in OPENERS and planned != "agenda" and r.get("archetype") not in OPENERS \
                and blank_body(r):
            retried.append(x.get("node"))
            r2 = one(dict(x, needs=(x.get("needs") or "") + " Your last reply had a title and nothing under it: write the "
                      "whole body, every row and point with its words and figures from the facts."))
            if isinstance(r2, dict) and not blank_body(r2):
                return r2
        if isinstance(r, dict) and planned not in OPENERS and planned != "agenda" and r.get("archetype") in OPENERS:
            lost_ = [c for c in content_failed if c.get("node") == x.get("node")]
            own_ = PB.page(x, facts) if lost_ else {}    # its point with the facts that prove it, never a dark title page
            if own_:
                for c in lost_:
                    c["from_facts"] = True
                return own_
        return r
    def write_whole_deck():
        """FREE-WRITE path (MH_DECK_MODE=free, the default for live builds with a capable writer): ONE author writes every
        slide in one call, so a figure is worked out once and quoted the same everywhere. The per-slide writers (six in
        parallel, none seeing the others' pages) put one event at 2% on the cover and 0.35% on page 9, and a blind MD
        scored a plain model writing the deck freely 7.75 against this pipeline's 5.25 on the same facts (8 Dec 2026,
        /mnt/project-files/head-to-head/blind_review.md). The model is the build's (core/models.py, role "write").
        Returns the slides, or None to fall back to one call per slide (call failed, wrong count)."""
        nonlocal calls
        body = [x for x in plan if x.get("archetype") not in ("agenda", "section_divider")]
        skill_txt, hints = "", {}
        try:                                  # the client's slide master as a keyed skill (engines/forge/company_skill.py)
            from engines.forge import company_skill as CS
            sk = CS.active()
            if sk is not None:
                skill_txt = "\n\nCOMPANY SKILL (the client's master; follow it):\n" + sk.brief()[:7000]
                for x in body:
                    pl = sk.plan({"archetype": x.get("archetype"), "title": x.get("title")})
                    hints[str(x.get("node"))] = {k_: pl[k_] for k_ in ("layout", "use", "avoid", "warnings") if pl.get(k_)}
        except Exception as _ce:  # noqa: BLE001 - no skill is the plain path
            swallowed(_ce, "forge.build.company_skill")
        try:
            from meshpool_harness.assistant import HONESTY
            got = _call(client, MODEL, f"""You write a WHOLE {'' if plain_deck else 'consulting '}deck as JSON for a
renderer that owns all design: one author, so every figure is worked out once and is the same wherever it appears.
{HONESTY} A number that is not in the facts is either derived by arithmetic you show in a footnote, or written [GAP: what is missing].
{read_txt} Each title is a full-sentence action title
stating what its page proves. Before writing, settle every figure the deck uses in one list (name, value, basis, fact ids)
and quote only from that list; the same quantity has one value on one basis on every page.
{CONSULTING}
{WRITE[density]}
{SLIDE_SHAPE}
{SY.writer_rules() if syn_txt and not plain_deck else ""}{rubric("deck")}
{wr_block(density, deck=True, rules=rules)}{TS.block(*body)}
{help_}{skill_txt}{next((SBS.writer_note(x_) for x_ in body if x_.get("the_request_says")), "")}
Return ONLY JSON: {{"figures": [{{"name": str, "value": str, "basis": str, "facts": [ids]}}], "slides": [one slide JSON
for each planned slide below, in order, with its node]}}. Planned slides that are agendas or section dividers are
built by the engine: do not write them.""",
                (f"The deck's analysis:\n{syn_txt}\n\n" if syn_txt else "")
                + "Storyline with the dashes under each title (write each slide to prove its title with them):\n"
                + "\n".join(json.dumps({**{k_: v_ for k_, v_ in x.items() if k_ != "_viz"},
                                       **({"skill": hints[str(x.get("node"))]} if hints.get(str(x.get("node"))) else {})})
                           for x in body)
                + "\n\nFacts (cite by id):\n" + "\n".join(f"{f['id']}: {f['text']}" for f in facts) + sizing_txt,
                f"{task_id}-deck", 30000)
        except Exception as e:  # noqa: BLE001 - one call per slide is the fallback
            print(f"whole-deck write failed: {e}", file=sys.stderr)
            TLN.fallback("whole-deck writer", f"{type(e).__name__}: {e}")
            return None
        calls += 1
        new = [x for x in (got.get("slides") if isinstance(got, dict) else None) or [] if isinstance(x, dict)]
        if len(new) != len(body) or any(x.get("archetype") not in ARCHETYPES for x in new):
            TLN.fallback("whole-deck writer", f"it returned {len(new)} usable slides for {len(body)} planned")
            return None
        by_node = {str(b.get("node")): n for b, n in zip(body, new)}
        out_ = []
        for x in plan:
            if x.get("archetype") in ("agenda", "section_divider"):
                out_.append(one(x))
            else:
                n_ = by_node[str(x.get("node"))]
                n_.setdefault("node", x.get("node"))
                out_.append(tidy_slide(x, n_, facts))
        if isinstance(got.get("figures"), list):
            (out / "figures.json").write_text(json.dumps(got["figures"], indent=1))
        return out_

    if not start and os.environ.get("MH_DECK_MODE", "slide") == "code":
        # CODE MODE: the model writes a python-pptx script against engines/forge/kit.py (engines/forge/codedeck.py); a
        # file always comes out, its lint findings go back for repair rounds and are reported, never block.
        from engines.forge import codedeck as CDK
        kept_cf = cp.get("code-facts")            # resumed after the research gate: its second research is not redone
        if isinstance(kept_cf, list):
            facts[:] = kept_cf
        elif not insert and not fixed_pages and os.environ.get("MH_DOSSIER", "1") != "0":
            # research is a pipeline step, not an option: a deck about facts starts only with sourced figures in hand
            from engines.forge import research as _RS2, critics as _CR
            _ok, _have, _need = _RS2.gate(client, facts, deck_kind, slides_wanted)
            if not _ok:                                        # skipped or thin (search runs differ: 3 vs 10 figures): once more
                try:
                    _why = _RS2.allowed(client, rules, brief, True)
                    if _why[0]:
                        from engines.research.dossier import build_dossier as _bd
                        dossier = _bd(brief, facts, client=client, models=_CR.text_models(_CR.settings(rules)) or [MODEL],
                                      out_dir=str(out), rules=rules, task_id=f"{task_id}-dossier2")
                        _have_t = {str(f.get('text')) for f in facts}
                        facts.extend(f for f in dossier["facts"] if str(f.get('text')) not in _have_t)
                    else:
                        TLN.fallback("research rescue", _why[1])
                except Exception as _re:  # noqa: BLE001
                    swallowed(_re, "forge.build.research_rescue")
                _ok, _have, _need = _RS2.gate(client, facts, deck_kind, slides_wanted)
            (out / "facts_gate.json").write_text(json.dumps({"figures": _have, "need": _need, "ok": _ok}))
            if not _ok:
                # a file always comes out: build with the figures in hand, flag the gap for the team (never for the user
                # as a failure), and tell the writer to leave unsourced numbers out rather than invent them
                TLN.fallback("research gate", f"only {_have} sourced figures, {_need} wanted: built with what was found")
                facts.append({"id": f"F{_RS2.next_fact_no(facts)}", "source": "build note",
                              "text": f"Research found only {_have} sourced figures for this deck. Use only the figures given; "
                                      "where a figure is missing say what would be measured and by when. Invent nothing."})
                if os.environ.get("MH_DECK_STRICT_FACTS") == "1":
                    raise _RS2.NeedFacts(f"Only {_have} sourced figures found, {_need} needed")
            ck("code-facts", facts)
        _stage("writing the deck as code")
        def _cd_chat(system, user, mt):
            # a strong writer may think for minutes before its first token: the default first-token wait (120 s) cut the
            # Ferrari run's Sonnet call at 121 s and the build fell back to the structured path (8 Dec 2026)
            # DeepSeek answers at once, so 90 s of silence means a stall; Claude models may think for minutes while the wire only sends
            # keep-alives (ferrari3: the 184 s Sonnet call was cut at 90 s twice and the build fell back, 8 Dec 2026)
            os.environ.setdefault("MH_STREAM_FIRST_S", "300" if str(MODEL).lower().startswith(("claude", "anthropic")) else "90")
            os.environ.setdefault("MH_STREAM_IDLE_S", "120")
            long_ = {"_call_s": TLN.call_cap(600)} if isinstance(client, TLN.GuardedClient) else {}      # the guard's 240 s is for short calls
            msgs_ = [{"role": "system", "content": system}, {"role": "user", "content": user}]
            got_ = ""
            for part_ in range(3):             # a script cut off at the output cap is continued, never thrown away
                r_ = client.chat(model=MODEL, messages=msgs_, max_tokens=mt,
                                 temperature=0.2, task_id=f"{task_id}-code" + (f"-cont{part_}" if part_ else ""), role="worker",
                                 **({"extra": {"reasoning_effort": os.environ.get("MH_WRITER_EFFORT", "medium")}}
                                    if os.environ.get("MH_WRITER_EFFORT", "medium") and str(MODEL).lower().startswith(("claude", "anthropic")) else {}), **long_)
                ch_ = r_["choices"][0]
                got_ += ch_["message"].get("content") or ""
                if ch_.get("finish_reason") != "length":
                    break
                msgs_ = msgs_[:2] + [{"role": "assistant", "content": got_},
                                     {"role": "user", "content": "The reply stopped at the length limit. Continue the script exactly where it stopped, "
                                                                 "with no repetition and no commentary, and close the code block at the end."}]
            return got_
        def _cd_review(pp):                       # the partner and MD read the rendered pages, as on every other path
            if not panel_on:
                return None, []
            pn_ = critics.deck_panel(client, str(pp), CDK.slides_of(pp), str(out / "review"), cfg, task_id=f"{task_id}-panel")
            if not [r_ for r_ in pn_.get("reviews") or [] if r_.get("status") == "ok"]:
                raise RuntimeError(critics.why_not_run(pn_))
            (out / "code_review.json").write_text(json.dumps(pn_, indent=1, default=str))
            try:                                  # the playbook counts every major objection, so frequency ranks the demands
                from engines.forge import md_playbook as _MDP2
                _MDP2.append(pn_.get("issues") or [])
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "forge.build.optional_step")
            try:                                  # self-learning: what the partner and MD objected to becomes a stored rule
                from engines.review import memory as _MEM2
                got_ = _MEM2.learn("slides", pn_.get("reviews") or [], client, (critics.text_models(cfg) or [MODEL])[0], f"{task_id}-memory")
                if got_:
                    (out / "learned.json").write_text(json.dumps(got_, indent=1))
            except Exception as e_:  # noqa: BLE001 - a lesson that cannot be saved is reported, never fatal
                print(f"LEARN: could not store lessons: {type(e_).__name__}", file=sys.stderr)
                TLN.lost("Saving what this review taught for the next deck", type(e_).__name__)
            found_ = [(critics.P.slide_of(i_.get("where", "")) or 0, f"({i_.get('persona')}, {i_.get('severity')}) {i_['issue']} -> {i_.get('fix') or ''}")
                      for i_ in pn_.get("issues") or [] if i_.get("severity") in ("blocking", "major")]
            _raw = critics.score(pn_)
            # the panel scored 6.2 to 6.5 where a blind MD gave 4 to 5 (water9 to water11): its score is calibrated down so the
            # in-app gate is honest (MH_PANEL_CALIBRATION, points; 0 off). The raw score stays in code_review.json.
            _cal = float(os.environ.get("MH_PANEL_CALIBRATION", "2.0") or 0)
            return (max(1.0, _raw - _cal) if _raw is not None else _raw), found_
        try:                                      # the team's stored rules (MD and user comments) are loaded into every deck
            from engines.review import memory as _MEM3
            lessons_ = "\n\n".join(x for x in (_MEM3.load("slides"), _MEM3.load("analyst")) if x)
        except Exception:  # noqa: BLE001
            lessons_ = ""
        if author_md:                       # the builder never builds blind: the grader's own checklist and what a 10 is
            from engines.review import personas as _PS2
            lessons_ = (lessons_ + "\n\n" if lessons_ else "") + (
                "YOU ARE BUILDING A 10/10. The reviewer who will grade this deck, independently and without seeing how it was "
                "made, looks for exactly this; build to it:\n" + _PS2.rubric_text("deck")
                + "\n\nWHAT THE MD ALWAYS DEMANDS (every past review, most frequent first):\n" + __import__("engines.forge.md_playbook", fromlist=["load"]).load()
                + "\nThe reference pages in the notes above are what a 10 looks like: match their density, structure and "
                  "evidence per page. Use each page's planned exhibit (library layout or chart) as written in the outline.")
        cd = cp.get("code")                       # resumed after the deck was written as code: not written again
        if not (isinstance(cd, dict) and cd.get("pptx") and Path(str(cd["pptx"])).is_file()):
            with _THIN.client_master(kit_template(template, brand), theme):   # each model call inside is journalled,
                cd = CDK.write(_cd_chat, MODEL, brief=brief, analysis=syn_txt, outline=plan, facts=facts, out_dir=out, skill=lessons_, want_slides=len(plan) + (0 if any(x.get('archetype') == 'cover' for x in plan) else 1),
                               theme=json.dumps(theme or brand or {}) if (theme or brand) else "", review=_cd_review)
            if cd:                                # so a stop inside the write resumes without paying for them again
                ck("code", cd, files=[cd["pptx"]])
        if not cd and os.environ.get("MH_DECK_STRICT") == "1":      # bench runs: a failure is a failure, not a costly structured deck
            raise RuntimeError("code-mode deck writer produced no deck (MH_DECK_STRICT=1: no fallback to the structured writers)")
        if not cd:                       # never silent: the structured writers take over, and the run says so
            TLN.fallback("code-mode deck writer", "no script ran after the model call(s); the structured slide writers were used")
            print("FALLBACK: code-mode deck writer produced no deck; using the structured slide writers", file=sys.stderr)
            (out / "fallback.json").write_text(json.dumps({"from": "code", "to": "structured",
                                                           "model": MODEL}))
        if cd:
            calls += cd["calls"]
            (out / "code_deck.json").write_text(json.dumps({k: v for k, v in cd.items()}, indent=1, default=str))
            _tl_rep = TLN.write(out)                                                        # the run's timeline, as on every path
            try:                                          # the slide map beside the deck: later edits find pages exactly
                from engines.forge import deckedit as _DE
                (out / "slide_map.json").write_text(json.dumps(_DE.Deck(cd["pptx"]).slide_map(), indent=1))
            except Exception as _e:  # noqa: BLE001 - a map is a convenience; the deck stands without it
                swallowed(_e, "forge.build.slide_map")
            (out / "facts.json").write_text(json.dumps(facts, indent=1))        # so a later "change slide 3" finds this run
            (out / "storyline.json").write_text(json.dumps({"slides": plan}, indent=1))   # (engine.source_run) and edits
            (out / "slides.json").write_text(json.dumps(plan, indent=1))                  # its script, not a rebuild
            return {"timeline": _tl_rep, "pptx": cd["pptx"], "calls": calls, "rounds": 0, "rules": {}, "density": density, "not_checked": [],
                    "unresolved": {f"slide {n}": t for n, t in cd["issues"]}, "review": None, "panel": None,
                    "trace": None, "quality": None, "slides": len(plan), "design": None, "illustrative": [],
                    "illustrative_some": [], "sizing": None, "source_files": bool(re.search(r"(?i)\.(xlsx?|pdf|docx?|csv)\b", brief)),
                    "web_sources": any("http" in str(f.get("text") or "") for f in facts if isinstance(f, dict)),
                    "content_failed": [], "mode": "code"}
    if start:
        content = {"slides": [dict(x) for x in start_slides]}
    else:
        _stage(f"writing {len(plan)} slides")
        free = None
        if os.environ.get("MH_DECK_MODE", "slide") == "free":
            free = cp.get("slide:all")                # resumed: the whole deck as its one author wrote it
            if not (isinstance(free, list) and len(free) == len(plan)):
                free = write_whole_deck()
                if free is not None:
                    ck("slide:all", free)
        if free is not None:
            content = {"slides": free}
        else:
            kept_n: list[int] = []

            def write_slide(ix):
                """One slide, kept the moment its call returns: eight are written at a time, so a build stopped mid-way
                keeps the slides already written and writes only the rest when it is resumed."""
                i, x = ix
                key, which = f"slide:{i + 1:02d}", [x.get("node"), x.get("title")]
                got = cp.get(key)
                if isinstance(got, dict) and got.get("plan") == which and isinstance(got.get("slide"), dict):
                    kept_n.append(i)
                    return got["slide"]
                r = one_as_planned(x)
                if x.get("archetype") not in ("agenda", "section_divider") and isinstance(r, dict) \
                        and not any(c.get("node") == x.get("node") for c in content_failed):
                    ck(key, {"plan": which, "slide": r})      # a slide whose call failed is written again on resume
                return r
            with ThreadPoolExecutor(8) as ex:
                content = {"slides": list(ex.map(write_slide, enumerate(plan)))}
            calls += len(plan) - len(kept_n) + len(retried) + len(tidied)
            body_ = [x for x in plan if x.get("archetype") not in OPENERS + ("agenda",)]
            if body_ and {x.get("node") for x in body_} <= {c.get("node") for c in content_failed} and dead_[0] is not None:
                raise RuntimeError(f"the model service did not answer for any slide: {dead_[0]}")   # not a deck of titles
            bare_ = [s_ for x, s_ in zip(plan, content["slides"]) if x.get("archetype") not in OPENERS + ("agenda",)
                     and not (isinstance(s_, dict) and s_.get("archetype") not in OPENERS)]
            if body_ and len(bare_) == len(body_) and {x.get("node") for x in body_} <= {c.get("node") for c in content_failed}:
                # the model answered every request with nothing and the request holds no facts to set in its place
                raise RuntimeError("the model wrote nothing for this deck: " + ("the storyline came back empty and so did "
                                   if made_here else "") + f"every slide. {content_failed[-1]['error']}")
        if prechecked:                                   # what the pre-check found and fixed before the first draw
            (out / "precheck.json").write_text(json.dumps({"stats": WR.stats(), "slides": prechecked}, indent=1,
                                                          default=str))
    slides = [_settled(s) for s in content.get("slides", []) if isinstance(s, dict)]     # also those kept by an older build
    for _s in slides:                    # a grid whose parts sit inside a "grid" object came out blank on the page
        _g = _s.get("grid")
        if _s.get("archetype") == "grid" and isinstance(_g, dict) and not _s.get("parts") and _g.get("parts"):
            _s["parts"] = _g["parts"]
            _s.setdefault("layout", _g.get("layout"))
            _s.pop("grid", None)
    for s_ in slides:                                          # the planned annotations the data allows (a growth arrow)
        if viz_by_node.get(str(s_.get("node"))):
            try:
                VG.apply_to_slide(s_, viz_by_node[str(s_.get("node"))])
            except Exception as _vx:  # noqa: BLE001
                swallowed(_vx, "forge.build.viz_apply")
    if not start:                                              # TAM, SAM, SOM as nested circles unless the request
        from engines.forge.diagrams.sizing import set_form     # asks for bars (a live build drew plain bars)
        for s_ in slides:
            set_form(s_, brief)
    if not insert:                                             # a writer page that redraws a model page's chart
        dup = (_repeats_model_page(slides, fixed) if fixed else set()) | _hollow_pages(slides, fixed or [])
        if len(slides) - len(dup) < 3:                         # (its own football field beside the model's) goes,
            dup = set()                                        # and so does a page with nothing to draw
        if dup:                                                # 0.0.37 Edita deck, slides 11 and 12
            print(f"dropped {len(dup)} page(s) that repeat a model page or have nothing to draw: "
                  + "; ".join(str(slides[i].get("title", ""))[:60] for i in dup), file=sys.stderr)
            if len(plan) == len(slides):
                plan[:] = [x for i, x in enumerate(plan) if i not in dup]
            slides[:] = [x for i, x in enumerate(slides) if i not in dup]
    if fixed:                                                  # model pages go in before the closing slide
        at = len(slides) - 1 if slides and slides[-1].get("archetype") in ("closing", "next_steps", "end") \
            else len(slides)
        last_t = (required_topics or [None])[-1]
        if last_t and len(slides) > 1 and at == len(slides) and re.search(
                TOPIC_WORDS.get(last_t, re.escape(last_t)), f"{slides[-1].get('title', '')} "
                                                            f"{slides[-1].get('archetype', '')}", re.I):
            at = len(slides) - 1                               # "... LBO returns, and key risks": the risks close it
        slides[at:at] = fixed
        plan[at:at] = [{"node": p.get("node"), "title": p.get("title"), "archetype": p.get("archetype")} for p in fixed]
        nodes = [{"id": x.get("node"), "title": x.get("title")} for x in plan]
    if lead:                                                   # the decisions come first: right after the cover, before the map of the rest
        at = 1 if slides and slides[0].get("archetype") == "cover" else 0
        slides[at:at] = [dict(s_) for s_ in lead["slides"]]
        plan[at:at] = [{"node": s_["node"], "title": s_["title"], "archetype": "decision"} for s_ in lead["slides"]]
        nodes = [{"id": x.get("node"), "title": x.get("title")} for x in plan]
        _DEC.number_exhibits(slides)
        (out / "decided.json").write_text(json.dumps(lead, indent=1, ensure_ascii=False), encoding="utf-8")
    _DEC.say_rounding(slides, _DEC._tongue(_REC.sheet(_folder), brief) or "en")
    fill_agenda(slides, plan)
    if not insert:
        carry_answer(slides, (story or {}).get("governing_thought"))
    is_fixed = lambda i: bool(slides[i].get("fixed")) or slides[i].get("archetype") in ("agenda", "section_divider")  # noqa: E731
    # Resumed after the first draw: the newest kept round (drawn, repair:k, layout, review:k, quality, trace,
    # closeout, blockers) holds the deck as drawn and everything the later steps read. It is loaded just before the
    # repair rounds, and every step up to it is skipped (load_state, save_state below).
    at_state, at_rank = None, (-1, 0)
    for s_ in reversed(cp.kept("")):
        rk_ = _state_rank(s_)
        p_ = cp.get(s_) if rk_ is not None else None
        if isinstance(p_, dict) and isinstance(p_.get("slides"), list) and (cp.dir / f"{_state_file(s_)}.pptx").is_file():
            at_state, at_rank = (s_, p_), rk_
            break
    from engines.forge import clarity                          # a second, smaller model reads every line once
    from engines.forge import data_claims                      # and what the lines say about the user's table, against it
    clear, read_lines = [], set()                              # its reports, and the lines it has read in this build
    from engines.forge import truth as TRU
    doubted: set[str] = set()                                  # lines both readers call false that no correction could put right

    from engines.forge import workings as WK                   # every line with its working shown, run on the table in code
    worked: dict = {}
    wk_errors: list[str] = []

    def known_true():
        src_ = TRU.sources(facts, brief.partition("\n--- ")[2], _user_words())
        src_.proved = worked
        return src_

    def work_out(slides_):
        """The lines not worked out yet: nothing to do, and no call, when the files hold no table."""
        nonlocal calls
        src_ = known_true()
        if src_:
            had = len(worked)
            WK.judge(slides_, src_, WK.asker(client, MODEL, task_id + "-workings", wk_errors), worked)
            calls += len(worked) > had

    def work_quietly(slides_):
        try:
            work_out(slides_)
        except Exception as _wx:  # noqa: BLE001 - the rules in code still read every line
            swallowed(_wx, "forge.build.workings")
            wk_errors.append(type(_wx).__name__)

    def true_to_table(only, tag):
        """The lines read against the user's table (nothing to do, and no call, when the files hold none)."""
        nonlocal calls
        got_ = data_claims.review(slides, facts, client, only=only, main_model=MODEL, task_id=f"{task_id}-claims{tag}",
                                  files_text=brief.partition("\n--- ")[2])
        doubted.update(got_.get("doubted") or ())
        if got_["checked"]:
            clear.append(got_)
            calls += 1
        if got_.get("status") == "not_run":
            TLN.lost("The check of the slides' sentences against the table", "; ".join(got_["errors"][:2]))
    kept_cl = cp.get("clarity") if at_state is None else None
    if isinstance(kept_cl, dict) and isinstance(kept_cl.get("slides"), list) and len(kept_cl["slides"]) == len(slides):
        slides[:] = kept_cl["slides"]                          # resumed: the lines as the clarity read left them
        clear.append(kept_cl.get("report") or {})
    elif at_state is None:
        _stage("checking that every line reads clearly")
        consistency_checks(slides, client, critics.text_models(critics.settings(rules)), f"{task_id}-consistency", wait=0)
        clear.append(clarity.review(slides, client, seen=read_lines, main_model=MODEL, task_id=task_id + "-clarity"))
        calls += 1
        _cl = clear[-1] or {}
        true_to_table(None, "")
        ck("clarity", {"slides": slides, "report": _cl})
        if _cl.get("status") == "not_run" and not any("no reviewer model" in str(e) for e in _cl.get("errors") or []):
            TLN.lost("The clarity read of every line", "; ".join(str(e) for e in (_cl.get("errors") or [])[:2]))
    wk_ahead = _threading.Thread(target=lambda s_=json.loads(json.dumps(slides, default=str)): work_quietly(s_), daemon=True)      # while the pages are drawn and looked at
    wk_ahead.start()
    gate_tries: dict[int, int] = {}                        # slide -> rework attempts by the quality gate (Q1)

    _gate_deep = [False]                                   # the rendered-text check runs in the close-out rounds only (one more render each)
    def collect(r, res):                                   # every content check, after a render
        fails = _content_failures(res, facts)
        calcs_ok, calcs_bad = verify_calcs(slides, facts, rules)
        for n, msgs in calcs_bad.items():
            fails.setdefault(n, []).extend(f"[calc] {m}" for m in msgs)
        known = facts + [f for v in calcs_ok.values() for f in v]
        for n, msgs in number_checks(slides, known, rules).items():
            fails.setdefault(n, []).extend(f"[P13] {m}" for m in msgs)
        for n, msgs in fill_checks(slides, density, facts, more=not plain_deck).items():
            fails.setdefault(n, []).extend(f"[fill] {m}" for m in msgs)
        for n, msgs in chart_checks(slides).items():
            fails.setdefault(n, []).extend(f"[chart] {m}" for m in msgs)
        for n, msgs in data_claims.not_the_top(slides, facts).items():      # "the five best" that are not, a row left out unsaid
            fails.setdefault(n, []).extend(f"[P14] {m}" if m.startswith("the slide says") else f"[chart] {m}" for m in msgs)
        try:
            for b_ in TRU.problems(slides, known_true(), doubted):
                if not is_fixed(b_.slide - 1):
                    fails.setdefault(b_.slide, []).append(f'[truth] "{b_.text[:140]}": {b_.why}. Say only what the table and the request say, or leave it out')
            for b_ in TRU.exhibits(slides, known_true()):
                if not is_fixed(b_.slide - 1):
                    fails.setdefault(b_.slide, []).append(f"[truth] the chart or table shows {b_.text}, and {b_.why}. Write the file's figure, or say on the slide which case, year or unit this one is")
        except Exception as _swx:  # noqa: BLE001 - the last check before the file is written runs again
            swallowed(_swx, "forge.build.truth")
        for n, msgs in restated_figures(slides).items():
            fails.setdefault(n, []).extend(f"[restated] {m}" for m in msgs)
        for n, msgs in lone_exhibits(slides).items():
            fails.setdefault(n, []).extend(f"[exhibit] {m}" for m in msgs)
        # the finished file read the way a client reads it, cold; not after the last round, which nothing would act on
        if _reader_on(client) and not (rounds and TLN.rounds_over()):
            try:
                from engines.forge import reader as RD
                intents_ = {str(x.get("node")): x.get("title") for x in (story.get("slides") or [])
                            if isinstance(x, dict)} if isinstance(story, dict) else {}
                for n, msgs in RD.read(pptx, slides, client, critics.text_models(critics.settings(rules)) or [MODEL],
                                       intents=intents_, call=_call, task_id=f"{task_id}-reader").items():
                    if not is_fixed(n - 1):
                        fails.setdefault(n, []).extend(f"[read] {m}" for m in msgs)
            except Exception as _swx:  # noqa: BLE001 - a reader that cannot run adds nothing
                swallowed(_swx, "forge.build.reader")
        for n, msgs in chart_fact_checks(slides, known, rules).items():
            fails.setdefault(n, []).extend(f"[P13] {m}" for m in msgs)
        for n, msgs in prose_checks(slides).items():
            fails.setdefault(n, []).extend(f"[prose] {m}" for m in msgs)
        for n, msgs in variety_checks(slides, charts=not plain_deck).items():
            fails.setdefault(n, []).extend(f"[variety] {m}" for m in msgs)
        if _gate_deep[0] or os.environ.get("MH_LAYOUT_GATE", "1") == "1":   # the drawn page itself: overprints, half-empty bodies, repeats
            try:
                from engines.forge import layoutcheck as _LCg
                from engines.forge import deck_gates as _DGg
                found_ = list(_LCg.findings(pptx, _DGg.source_texts(slides, nodes)))
                if _gate_deep[0] and os.environ.get("MH_RENDER_TEXT_CHECK", "1") != "0":
                    from engines.forge import render_text_check as _RTCg
                    found_ += _RTCg.findings(pptx)
                for n, m in found_:
                    if 0 < n <= len(slides) and _GATE_RE.search(m) and slides[n - 1].get("archetype") not in ("agenda", "cover", "closing", "end") \
                            and not is_fixed(n - 1):
                        fails.setdefault(n, []).append(f"[layout] {m}")
            except Exception as _swx:  # noqa: BLE001 - a gate that cannot run adds nothing
                swallowed(_swx, "forge.build.layout_gate")
        for n, msgs in repeat_checks(slides).items():
            fails.setdefault(n, []).extend(f"[repeat] {m}" for m in msgs)
        for n, msgs in date_checks(slides).items():
            fails.setdefault(n, []).extend(f"[date] {m}" for m in msgs)
        for n, msgs in tracker_checks(slides).items():
            fails.setdefault(n, []).extend(f"[tracker] {m}" for m in msgs)
        for n, msgs in tie_checks(slides).items():
            fails.setdefault(n, []).extend(f"[tie] {m}" for m in msgs)
        from engines.forge import consistency as _K     # claims against numbers, headline against headline
        for n, msgs in _K.check(slides).items():
            if not is_fixed(n - 1):
                fails.setdefault(n, []).extend(msgs)
        if synthesis_on:                                # pages that restate data, no thesis, no recommendation
            for n, msgs in SY.deck_checks(slides).items():
                if not is_fixed(n - 1):
                    fails.setdefault(n, []).extend(msgs)
        for n, msgs in arith_checks(slides).items():
            fails.setdefault(n, []).extend(f"[calc] {m}" for m in msgs)
        for n, msgs in multiple_checks(slides).items():
            fails.setdefault(n, []).extend(f"[calc] {m}" for m in msgs)
        for n, msgs in table_multiple_checks(slides).items():
            fails.setdefault(n, []).extend(f"[calc] {m}" for m in msgs)
        for n, msgs in range_checks(slides, facts).items():
            fails.setdefault(n, []).extend(f"[tie] {m}" for m in msgs)
        for n, msgs in tile_checks(slides).items():
            fails.setdefault(n, []).extend(f"[tie] {m}" for m in msgs)
        sized = SZ.slide_checks(slides, sizing_on, bands_on)    # bands that nest, sums that hold (P34 on the file)
        for n, msgs in sized.items():
            fails[n] = [m for m in fails.get(n, []) if not m.startswith("[P34]")] + [f"[sizing] {m}" for m in msgs]
        from engines.forge import quantifiers as QT             # "most", "half" in a title hold for its chart (P35)
        for n, msgs in QT.slide_checks(slides).items():
            fails[n] = [m for m in fails.get(n, []) if not m.startswith("[P35]")] + [f"[claim] {m}" for m in msgs]
        for n, msgs in QT.arith_slide_checks(slides).items():   # "A added X of the Y rise" holds for its chart (P36)
            fails.setdefault(n, []).extend(f"[calc] {m}" for m in msgs)
        if os.environ.get("MH_TABLE_PRICE_CHECK") == "1":      # opt in: option rows must imply one share price
            for n, msgs in table_checks(slides).items():
                fails.setdefault(n, []).extend(f"[calc] {m}" for m in msgs)
        from engines.forge.playbooks import playbook_checks
        for n, msgs in playbook_checks(slides, brief).items():
            fails.setdefault(n, []).extend(msgs)
        for n, msgs in consistency_checks(slides, client, critics.text_models(critics.settings(rules)),
                                          f"{task_id}-consistency", same_draw=True, wait=5).items():
            fails.setdefault(n, []).extend(f"[tie] {m}" for m in msgs)
        if gate_on(rules) and not insert:
            for n, msgs in gate_checks(slides, pptx, rules, gate_tries, **({"more": False} if plain_deck else {})).items():
                if not is_fixed(n - 1):                        # computed pages are not rewritten; the result says so
                    fails.setdefault(n, []).extend(msgs)
        for e in r["errors"]:
            m = re.match(r"slide (\d+): rows carried", e)
            if m and int(m.group(1)) - 1 < len(slides):
                fails.setdefault(int(m.group(1)), []).append(
                    "[P5] the content is longer than one slide (rows spilled onto a continuation slide); cut every "
                    "bullet to <= 16 words and keep at most 2 bullets per cell")
            m = re.match(r"slide (\d+): (.+?) does not fit at the minimum size; cut about (\d+) words", e)
            if m and int(m.group(1)) - 1 < len(slides):  # text the renderer had to cut ("...") is the writer's to
                fails.setdefault(int(m.group(1)), []).append(   # shorten, never shipped with its end missing
                    f"[P5] {m.group(2)} does not fit and its end was cut off: shorten it by about {m.group(3)} words")
        from engines.forge.render import normalize, schema_errors
        for i, sl_ in enumerate(slides, 1):
            for e in schema_errors(normalize(sl_)) if sl_.get("archetype") not in ("cover", "section_divider") else []:
                fails.setdefault(i, []).append("[schema] " + e)
            if sl_.get("archetype") not in OPENERS and sl_.get("archetype") != "agenda" and blank_body(sl_) \
                    and not any(critics.is_blank(m_) for m_ in fails.get(i, [])):
                fails.setdefault(i, []).append("[schema] 'rows' is missing or empty: the slide says nothing under its title")
        for i in range(len(slides)):                         # computed pages are not rewritten by a model
            if is_fixed(i):
                fails.pop(i + 1, None)
        if plain_deck:
            fails = {n: kept_ for n, m in fails.items() if (kept_ := OC.wanted(m, deck_kind))}
        return fails

    rounds = []
    pptx = out / "deck.pptx"
    # design-first pages (engines/forge/design.py): an image model designs each content slide, a vision model reads
    # it back as a layout spec, and the renderer rebuilds it natively; the archetype draws any slide it cannot
    from engines.forge import design as DZ
    dmode = DZ.resolve_mode(design, rules)
    designer = None
    if not insert and (dmode == "image" or (dmode == "auto" and isinstance(client, LiveClient))):
        designer = DZ.Designer(client, rules, str(out), theme=theme, density=density, mode=dmode,
                               images=design_images, task_id=task_id)

    def designed():
        seen = slides
        if designer:                                         # with the source lines the deck will be handed over with: put right
            seen = _copy.deepcopy(slides)                    # only at the end (truth.py), each picture was drawn, and paid, twice
            TRU.right_sources(seen, brief, facts)
            seen = [slides[i] if is_fixed(i) else x for i, x in enumerate(seen)]
        specs = designer.specs(seen) if designer else {}
        return specs, [dict(s_, _design=specs[i]) if i in specs else s_ for i, s_ in enumerate(slides)]

    unified: list[str] = []

    def content_check(res, path):             # P22: a chart of the deck must hold the data the request asks for
        if data_expectations:
            from engines.forge.data_pages import check_data
            bad = check_data(str(path), data_expectations)
            res["failures"] = list(res["failures"]) + bad
            res["rules"]["P22"] = "fail" if bad else "pass"
        return res

    from engines.forge import requested as RQ
    asked = (brand or {}).get("asked") or None              # brand items the request spells out (requested.py)
    stamps_ok = sorted(RQ.allowed_stamps(brief.split("\n--- ", 1)[0]))   # the request, not the attached files
    from engines.forge import notes as _NT
    notes_words = _NT.limit_for(brief.split("\n--- ", 1)[0])           # notes of about 40 to 120 words a slide

    from engines.forge import grounded as GR
    grounded_log: list[str] = []
    illustrative: list[int] = []                  # slides whose figures nothing gives (a deck with no source file)
    illus_some: list[int] = []                    # ... of those, the slides where only some figures are unsourced

    def tidy():
        """What the brief did not ask for never reaches the page: a "Preliminary" or "Draft" stamp the brief does not
        use, and section numbers on slides added to a deck that has its own (Daniel, 0.0.19); a target line, owners,
        dates and an occasion the sources and the request do not give (Daniel, round 2: grounded.py); a source line
        that names the working files instead of the report."""
        OC.mark_closing(slides, deck_kind, bool(_NEXT_ASKED.search(OC.head(brief))), named_end)
        if plain_deck and not OC.names_source(brief, facts):
            OC.drop_sources(slides)
        if deck_kind == "occasion":
            OC.unnumbered(slides)
        try:
            grounded_log[:] = GR.ground(slides, GR.sources(brief, facts), GR.request_of(brief), _today())
        except Exception as e:  # noqa: BLE001 - the check after rendering still reports what is left
            grounded_log[:] = [f"grounding skipped: {type(e).__name__}"]
        try:                                  # a unit no source gives, and callouts that restate the request,
            from engines.forge import units as UN  # come off before drawing (units.py, p3 battery: "GBP m" on a
            words = UN.user_words()           # bridge the user gave without units, "5 milestones" as a big number)
            grounded_log.extend(UN.drop_invented_units(slides, GR.request_of(brief), GR.sources(brief, facts),
                                                       words, facts))
            grounded_log.extend(UN.drop_filler_stats(slides, GR.request_of(brief) + "\n" + words))
            grounded_log.extend(drop_mislabelled_stats(slides, facts))
        except Exception as e:  # noqa: BLE001 - a check that cannot run changes nothing
            grounded_log.append(f"unit check skipped: {type(e).__name__}")
        from engines.forge import trace as _TRI   # labelled illustrative only when the user asked for it
        if not GR.has_sources(brief) and _TRI.asked_illustrative(GR.request_of(brief)):
            try:
                illus_some.clear()
                illustrative[:] = GR.label_unsourced(slides, GR.sources(brief, facts), GR.request_of(brief), _today(),
                                                     mixed=illus_some)
            except Exception as e:  # noqa: BLE001 - P29 after rendering still flags what is left
                grounded_log.append(f"illustrative labels skipped: {type(e).__name__}")
        try:
            from engines.forge.render import plain_sources
            plain_sources(slides, brief)
        except Exception as _swx:  # noqa: BLE001
            swallowed(_swx, "forge.build.tidy")
        try:                                  # notes by default (40 to 120 words a slide); "no notes" turns them off
            _NT.ensure(slides, brief.split("\n--- ", 1)[0], notes_words)
        except Exception as _swx:  # noqa: BLE001
            swallowed(_swx, "forge.build.tidy")
        for s_ in slides:
            if isinstance(s_.get("tags"), list):
                s_["tags"] = [t for t in s_["tags"] if not isinstance(t, str) or RQ.stamp_ok(t, set(stamps_ok))]
            if insert:
                for k in ("section", "section_no", "tracker"):
                    s_.pop(k, None)

    _last_v: dict = {}                      # what the last draw checked against, for the fit step's re-checks
    _named = {"done": False}

    def draw():
        _stage("drawing and checking the slides")
        try:                                  # one value per figure across the deck, fixed in code where mechanical
            unified.extend(unify_figures(slides, client, critics.text_models(critics.settings(rules)),
                                         f"{task_id}-consistency", near=not rounds))   # the first draw: read since the clarity step
        except Exception as _swx:  # noqa: BLE001 - a checker that cannot run changes nothing
            swallowed(_swx, "forge.build.draw")
        tidy()
        if not _named["done"]:                # the sketch's nouns: every list item that takes an icon gets a concrete
            _named["done"] = True             # one, in one call for the deck (engines/forge/sketch.py)
            try:
                from engines.forge import sketch as _SK
                n_ = _SK.name_icons(slides, lambda sy, us: _call(client, MODEL, sy, us, f"{task_id}-icons", 2500)) \
                    if client is not None else 0
                if n_:
                    grounded_log.append(f"Icons named for {n_} items")
            except Exception as _swx:  # noqa: BLE001 - no nouns: the nearest icon in the engine
                swallowed(_swx, "forge.build.icons")
        try:                                  # repeats and a thin summary, fixed in code (never left to a rewrite)
            grounded_log.extend(f"Fixed: {m_}" for m_ in ASK.plain(slides, asked_for) + cyclify(slides, brief) + loop_alone(slides)
                                + trim_restated(slides) + fill_summary(slides))
        except Exception as _swx:  # noqa: BLE001 - a repair that cannot run changes nothing
            swallowed(_swx, "forge.build.trim")
        try:                                  # a figure held by exactly one fact is cited to it in code
            for m_ in auto_prov(slides, facts, rules):
                grounded_log.append(f"Source added: {m_}")
        except Exception as _swx:  # noqa: BLE001 - a repair that cannot run changes nothing
            swallowed(_swx, "forge.build.auto_prov")
        qbrief = {"slide_count": len(slides) if fixed or at_most and len(slides) <= slides_wanted else slides_wanted, **ends,
                  "stamps": stamps_ok, "no_source_lines": plain_deck and not OC.names_source(brief, facts),
                  **({"brand": asked} if asked else {}), "corpus": GR.sources(brief, facts),
                  "request": GR.request_of(brief), "today": _today().isoformat()}
        guarded, restored_ = 0, []
        LP_ = None
        for _ in range(6):                    # a designed page that fails its checks is redrawn by its archetype
            specs, view_ = designed()
            r = render(view_, str(pptx), carry=False, theme=theme, density=density, template=template,
                       brand=brand, notes_words=notes_words, strict=strict and firm_mode() == "strict",
                       house_rules=house_rules, notes=_NT.wanted(brief.split("\n--- ", 1)[0]))   # the brief's slide count is a hard limit
            r.setdefault("remarks", []).extend(grounded_log)
            prov = json.loads(Path(r["provenance"]).read_text())
            follow_ = {"template": template, "rules": house_rules} if strict and firm_mode() == "strict" else None
            res = validate(str(pptx), rules, brief=qbrief, provenance=prov, storyline={"nodes": nodes}, render=True,
                           density=density, follow=follow_)
            _last_v.update(qbrief=qbrief, prov=prov, follow=follow_)
            if asked and res["rules"].get("P28") == "fail":   # the request's brand did not hold: fixed in this job,
                done = RQ.enforce(str(pptx), asked)            # then checked again
                if done:
                    r.setdefault("remarks", []).extend(f"brand fixed after rendering: {d}" for d in done)
                    res = validate(str(pptx), rules, brief=qbrief, provenance=prov, storyline={"nodes": nodes},
                                   render=True, density=density, follow=follow_)
            content_check(res, pptx)
            if guarded == 1:                  # the native redraw no better (as empty, as many findings): the library
                guarded = 2                   # layout goes back, and the rewrite fills it (library_pick.restore)
                try:
                    back_ = LP_.restore(res)
                except Exception as _swx:  # noqa: BLE001 - the guard never breaks a deck
                    swallowed(_swx, "forge.build.library_restore")
                    back_ = []
                if back_:
                    for n_ in back_:
                        slides[n_ - 1].pop("library", None)
                    restored_ = back_
                    grounded_log.append("Library layout kept, the native drawing was no fuller: slide"
                                        + ("s " if len(back_) > 1 else " ") + ", ".join(map(str, back_)))
                    continue
            elif guarded == 2 and restored_:  # a restored layout that drew differently and broke a layout rule
                guarded = 3
                bad_ = LP_.hard_failed(res, restored_)
                if bad_:
                    for n_ in bad_:
                        slides[n_ - 1]["library"] = False
                    continue
            if not guarded:                   # a library layout that brought a layout finding: that slide is drawn
                guarded = 1                   # natively and the deck checked again, before any rewrite is asked for
                try:
                    from engines.forge import library_pick as LP_
                    bad_ = [n_ for n_ in LP_.regressed(res) if 0 < n_ <= len(slides)]
                    kept_ = set(LP_.CHOSEN)   # library slides of this pass; the native ones stay native on the
                except Exception as _swx:  # noqa: BLE001 - the guard never breaks a deck
                    swallowed(_swx, "forge.build.library_guard")
                    bad_, kept_ = [], set()
                if bad_:                      # redraw (a freed layout must not land, unchecked, on another slide)
                    for i_, s_ in enumerate(slides):
                        if isinstance(s_, dict) and (i_ + 1 not in kept_ or i_ + 1 in bad_):
                            s_["library"] = False
                    grounded_log.append("Drawn natively after a library layout failed a layout check: slide"
                                        + ("s " if len(bad_) > 1 else " ") + ", ".join(map(str, bad_)))
                    continue
            if not specs or not designer.check(str(pptx), r, res, slides, specs):
                break
        return r, res

    def repair(fails, tag):                                    # one call per failing slide, all in parallel
        nonlocal calls
        _stage(f"fixing {len(fails)} flagged slide{'s' if len(fails) != 1 else ''}")

        def fix_one(item):
            n, msgs = item
            s = slides[n - 1]
            ev = set(next((x.get("evidence", []) for x in story.get("slides", []) if x.get("node") == s.get("node")), []))
            rel = [f for f in facts if f["id"] in ev] or facts
            if any(m.startswith(("[P20]", "[fill]", "[schema]", "[review]", "[variety]", "[sizing]", "[P34]", "[quality]"))
                   for m in msgs):
                rel = facts                                  # a thin slide needs the whole evidence base to fill
            if not plain_deck and any(m.startswith(THIN_TAGS) for m in msgs):   # ... and to know which of it is still unused
                msgs = list(msgs) + [substance_hint(slides, facts)]
            sys_ = f"""Fix this one {one_slide}. Change only words, numbers, archetype
choice or the number of items; never layout. Keep node and keep the point of the title. Return the full slide JSON.
{CONSULTING}
{WRITE[density]}
{SLIDE_SHAPE}
{wr_block(density, s.get("archetype"), rules)}{TS.block(s, failures=msgs)}
{help_}"""
            user_ = (f"{fig_sheet}Failures to fix:\n- " + "\n- ".join(msgs) + f"\n\nSlide:\n{json.dumps(s)}\n\nFacts:\n"
                     + "\n".join(f"{f['id']}: {f['text']}" for f in rel))
            why_ = ""
            for k_ in range(2):                  # an outage was already waited out by the guard; an answer that was
                try:                             # not usable JSON is asked for once more, then the loss is reported
                    return n, _call(client, MODEL, sys_, user_, f"{task_id}-fix{n}-{tag}" + (f"-again{k_}" if k_ else ""), 6000)
                except (TLN.TimedOut, TLN.BudgetSpent) as e:
                    why_ = str(e)
                    break
                except Exception as e:  # noqa: BLE001
                    why_ = f"{type(e).__name__}: {e}"
            lost_fix.append((n, why_))
            return n, None
        repaired = set()
        lost_fix: list[tuple[int, str]] = []
        todo = [(n, m) for n, m in sorted(fails.items()) if n - 1 < len(slides) and not is_fixed(n - 1)]
        if not todo:
            return repaired
        for n, m in todo:                                       # the gate's rework attempts per slide
            if any(x.startswith("[quality]") for x in m):
                gate_tries[n] = gate_tries.get(n, 0) + 1
        with ThreadPoolExecutor(min(8, max(1, len(todo)))) as ex:
            for n, fixed_ in ex.map(fix_one, todo):
                calls += 1
                if isinstance(fixed_, dict) and fixed_.get("archetype") in ARCHETYPES:
                    was_, now_ = slide_words(slides[n - 1]), slide_words(fixed_)
                    if was_ >= 40 and now_ < 0.6 * was_:
                        # 0.0.50: a rework that throws away most of the slide's evidence is no fix: a four-row bear
                        # case matrix came back as four headings with one line each and shipped half empty (the
                        # user's Autodesk slide 10). The richer slide stays.
                        TLN.lost(f"The rework of slide {n}", f"it cut the slide from {was_} to {now_} words")
                        continue
                    for k in ("section", "section_icon"):          # the agenda's page numbers follow the section
                        if slides[n - 1].get(k):
                            fixed_.setdefault(k, slides[n - 1][k])
                    slides[n - 1] = fixed_
                    repaired.add(n - 1)
        if lost_fix:                                            # said in the reply: these slides kept their findings
            ns_ = sorted({n for n, _ in lost_fix})
            TLN.lost(f"The rewrite of slide{'s' if len(ns_) > 1 else ''} {', '.join(map(str, ns_))}",
                     lost_fix[0][1])
        if repaired:                                            # repaired slides get the same clarity read
            clear.append(clarity.review(slides, client, seen=read_lines, only=repaired, main_model=MODEL,
                                        task_id=f"{task_id}-clarity-{tag}"))
            calls += 1
            true_to_table(repaired, f"-{tag}")
        return repaired

    def user_revise(asks):                                   # the user's own words on a slide of a built deck
        nonlocal calls
        _stage(f"revising {len(asks)} slide{'s' if len(asks) != 1 else ''} as asked")

        def one_(item, strict=False):
            n, ask = item
            s = slides[n - 1]
            keep = s.get("archetype")
            alt = VG.alt_from_ask(s, ask)                    # "show this as <label>": one of the slide's other ways
            if alt:
                ask = ask + "\n" + VG.alt_spec_text(alt)
            try:
                return n, _call(client, MODEL, f"""Revise this one consulting slide as the user asks.
Keep its archetype ({keep}): the same layout family, drawn by the same renderer, unless the user names another form
of exhibit.{" Do NOT change the archetype." if strict else ""} Keep node, the point of the title and every figure with
its prov ids unless the user says a figure is wrong. When the user says the numbers do not add up or do not
reconcile, make them reconcile from the facts (each tier inside the one above it, shares and differences computed
from the values, one unit) and state the basis. Change what the user asks for, keep everything else. Return the full
slide JSON.
{CONSULTING}
{WRITE[density]}
{SLIDE_SHAPE}
{WR.block(density, keep, rules)}{TS.block(s)}
{help_}""", f"The user asks:\n{ask}\n\nSlide:\n{json.dumps(s)}\n\nFacts:\n" +
                    "\n".join(f"{f['id']}: {f['text']}" for f in facts), f"{task_id}-revise{n}", 6000)
            except Exception as e:  # noqa: BLE001 - the user is told which slide was not revised, and why
                TLN.lost(f"The revision of slide {n} you asked for", f"{type(e).__name__}: {e}")
                return n, None
        done = set()
        todo = [(n, a) for n, a in sorted(asks.items()) if 0 < n <= len(slides) and not is_fixed(n - 1)]
        for n, ask in todo:
            n_, got = one_((n, ask))
            calls += 1
            # another form asked for ("as a bar chart", "turn it into a table", "use circles instead"), not the
            # diagram named by what the user calls it ("make the funnel look better")
            named = VG.alt_from_ask(slides[n - 1], ask) or re.search(r"(?i)\b(?:as|into|use|using|switch to|change (?:it |this )?to|make it|redraw it as|"
                              r"show it as|instead of the)\s+(?:a |an |the )?(?:\w+ ){0,2}?(?:chart|table|bars?|"
                              r"columns?|funnel|pyramid|circles?|venn|matrix|timeline|process|steps|waterfall|map|"
                              r"grid|cards?|quadrants?)\b|\binstead\b", ask)
            # a slide never turns into a cover, divider or closing page it was not (0.0.36 gate: slide 2 came back
            # as a second cover while "a clean timeline" counted as naming another form)
            frame_ = isinstance(got, dict) and got.get("archetype") != slides[n - 1].get("archetype") and \
                got.get("archetype") in ("cover", "end", "agenda", "section_divider", "closing", "next_steps")
            if isinstance(got, dict) and got.get("archetype") != slides[n - 1].get("archetype") and (not named or frame_):
                n_, again = one_((n, ask), strict=True)      # the layout family stays unless the user names another
                calls += 1
                got = again if isinstance(again, dict) and again.get("archetype") == slides[n - 1].get("archetype") \
                    else (None if frame_ else got)
                if got is None:
                    TLN.lost(f"The revision of slide {n} you asked for",
                             "it came back as a different kind of page, so the slide was kept as it was")
            if isinstance(got, dict) and got.get("archetype") in ARCHETYPES:
                for k in ("node", "section", "section_icon"):
                    if slides[n - 1].get(k) and not got.get(k):
                        got[k] = slides[n - 1][k]
                if VG.alt_from_ask(slides[n - 1], asks[n]):  # the picked way becomes the slide's form; the old one is an alternative
                    got.pop("alternatives", None)
                else:
                    for k in ("_viz", "alternatives"):
                        if slides[n - 1].get(k) and not got.get(k):
                            got[k] = slides[n - 1][k]
                from engines.forge.diagrams.sizing import set_form   # "make the funnel look better" on a sizing
                set_form(got, ask, keep=True)                         # slide: circles; "as bars": bars
                slides[n - 1] = got
                done.add(n - 1)
        if done:
            clear.append(clarity.review(slides, client, seen=read_lines, only=done, main_model=MODEL, task_id=f"{task_id}-clarity-rev"))
            calls += 1
            true_to_table(done, "-rev")
        return done

    if revise and start:
        asked_ = {int(k) - 1 for k in revise}
        fixed_ = is_fixed
        # the slides the user did not ask about stay as they are: a repair round rewrote slide 3 of the timeline deck
        # when only slide 2 was to become a Gantt (p3 battery)
        is_fixed = lambda i: fixed_(i) or i not in asked_  # noqa: E731
        if at_state is None:
            user_revise({int(k): str(v) for k, v in revise.items()})
    pre = {n: [f"[sizing] {m}" for m in v] for n, v in
           (SZ.slide_checks(slides, sizing_on, bands_on) if (not start or revise) and at_state is None else {}).items()}
    from engines.forge import quantifiers as QT              # a title's "most" or "half" against its own chart
    for n, v in (QT.slide_checks(slides) if (not start or revise) and at_state is None else {}).items():
        if not is_fixed(n - 1):
            pre.setdefault(n, []).extend(f"[claim] {m}" for m in v)
    for n, v in (QT.arith_slide_checks(slides) if (not start or revise) and at_state is None else {}).items():   # "added 20m of the 30m rise"
        if not is_fixed(n - 1):
            pre.setdefault(n, []).extend(f"[calc] {m}" for m in v)
    if pre:                                                  # checked on the spec before anything is drawn: the
        kept_sz = cp.get("sizing-repair")                    # writer gets the exact error
        if isinstance(kept_sz, dict) and isinstance(kept_sz.get("slides"), list) and len(kept_sz["slides"]) == len(slides):
            slides[:] = kept_sz["slides"]                    # resumed: the repair is not paid for again
        else:
            repair(pre, "sizing")
            ck("sizing-repair", {"slides": slides})
    import copy as _copy
    import shutil as _shutil
    # what the rounds below leave for the ones after them (set here, so a resumed build can load them all at once)
    r, res, fails = {}, {}, {}
    layout_left: dict[int, list[str]] = {}
    layout_report = None
    reviews: list = []
    deck_hist: list[dict] = []
    panel_final = None
    quality = None
    trace_rep = None
    bl_hist: list = []
    co_ran = False

    def save_state(step: str, **extra) -> None:
        """Keep a finished round: the deck as drawn (a copy in .checkpoint) and everything the later steps read. A
        resumed build loads the newest one and makes no model call again for the rounds before it."""
        name, files = _state_file(step), []
        try:
            cp.dir.mkdir(parents=True, exist_ok=True)
            if not pptx.is_file():
                return
            _shutil.copy2(pptx, cp.dir / f"{name}.pptx")
            files.append(cp.dir / f"{name}.pptx")
            prov_ = (r or {}).get("provenance")
            if prov_ and Path(prov_).is_file():
                _shutil.copy2(prov_, cp.dir / f"{name}.prov.json")
        except OSError as e_:                                # no copy of the deck, no kept round: it is redone
            swallowed(e_, "forge.build.save_state")
            return
        from engines.forge import reader as _RDc
        ck(step, {"slides": slides, "nodes": nodes, "r": r, "res": res, "fails": fails, "rounds": rounds,
                  "clear": clear, "calls": calls, "last_v": _last_v, "gate_tries": gate_tries,
                  "grounded_log": grounded_log, "unified": unified, "illustrative": illustrative,
                  "illus_some": illus_some, "facts": facts, "research_log": research_log,
                  "research_steps": research_steps, "layout_left": layout_left, "layout_report": layout_report,
                  "reviews": reviews, "deck_hist": deck_hist, "panel_final": panel_final, "quality": quality,
                  "trace_rep": trace_rep, "bl_hist": bl_hist, "co_ran": co_ran, "gate_deep": _gate_deep[0],
                  "caches": {"consistency": _CONSISTENCY_CACHE, "reader": _RDc._CACHE}, **extra}, files=files)
        for old_ in cp.dir.glob("state-*"):                 # only the newest round is ever loaded: the older copies
            if old_.name.split(".", 1)[0] != name:           # of the deck would only fill the disk
                old_.unlink(missing_ok=True)

    def load_state(step: str, p: dict) -> None:
        """The kept round back in place: the deck file, the slides and every result the later steps read."""
        nonlocal r, res, fails, calls, research_steps, layout_report, panel_final, quality, trace_rep, co_ran
        name = _state_file(step)
        _shutil.copy2(cp.dir / f"{name}.pptx", pptx)
        r, res = dict(p.get("r") or {}), dict(p.get("res") or {})
        if r.get("provenance") and (cp.dir / f"{name}.prov.json").is_file():
            _shutil.copy2(cp.dir / f"{name}.prov.json", r["provenance"])
        ints = lambda d: {int(k): v for k, v in (d or {}).items() if str(k).lstrip("-").isdigit()}   # noqa: E731
        slides[:] = list(p.get("slides") or [])
        nodes[:] = list(p.get("nodes") or [])
        fails = {k: list(v) for k, v in ints(p.get("fails")).items()}
        rounds[:] = list(p.get("rounds") or [])
        clear[:] = list(p.get("clear") or [])
        calls = max(calls, int(p.get("calls") or 0))
        _last_v.clear()
        _last_v.update(p.get("last_v") or {})
        gate_tries.clear()
        gate_tries.update(ints(p.get("gate_tries")))
        for into, k in ((grounded_log, "grounded_log"), (unified, "unified"), (illustrative, "illustrative"),
                        (illus_some, "illus_some"), (facts, "facts"), (research_log, "research_log"),
                        (reviews, "reviews"), (deck_hist, "deck_hist"), (bl_hist, "bl_hist")):
            into[:] = list(p.get(k) or ([] if k != "facts" else facts))
        research_steps = int(p.get("research_steps") or 0)
        layout_left.clear()
        layout_left.update(ints(p.get("layout_left")))
        layout_report, panel_final, quality = p.get("layout_report"), p.get("panel_final"), p.get("quality")
        trace_rep, co_ran, _gate_deep[0] = p.get("trace_rep"), bool(p.get("co_ran")), bool(p.get("gate_deep"))
        from engines.forge import reader as _RDc
        _CONSISTENCY_CACHE.update((p.get("caches") or {}).get("consistency") or {})
        _RDc._CACHE.update((p.get("caches") or {}).get("reader") or {})

    if at_state is not None:
        load_state(*at_state)
        _stage(f"resumed after {at_state[0].replace(':', ' ')}: the rounds before it are kept")
    max_repair = _cap(rules["repair"]["max_rounds"])     # MH_ENGINE_MAX_TURNS caps it (engines.max_turns)
    # One deck, improved in place. The storyline and the visual plan fix what each slide says and shows before
    # anything is written; each round then fixes what the checks flag on that same deck. A rewrite that leaves a slide
    # worse than it was (more blockers, or its exhibit gone) is undone at once and the writer is told why, so the
    # deck only ever moves forward: no pile of versions to choose from at the end.
    undone: dict[int, list[str]] = {}                        # slide -> what its undone rewrite had broken
    prev_slides, prev_score, prev_msgs, edited = None, {}, {}, []
    rnd0, kept_round = (at_rank[1], True) if at_state is not None and at_rank[0] == 0 else (0, False)
    for rnd in range(rnd0, max_repair + 1) if at_rank < (1, 0) else ():
        if kept_round:                                       # resumed: this round's deck and findings are the kept ones
            kept_round = False
        else:
            r, res = draw()
            fails = collect(r, res)
            back = []
            if edited and prev_slides is not None and len(prev_slides) == len(slides):
                back = [i_ for i_ in edited if _slide_score(fails.get(i_ + 1, []))[0] > prev_score.get(i_, (0, 0))[0]]
                for i_ in back:
                    old_ = set(prev_msgs.get(i_ + 1, []))
                    undone[i_ + 1] = [m for m in fails.get(i_ + 1, []) if m not in old_][:4]
                    slides[i_] = prev_slides[i_]
                if back:
                    r, res = draw()
                    fails = collect(r, res)
            cf_ = sum(len(v) for v in fails.values())
            for n_, why in undone.items():                       # the writer sees what its last attempt broke
                if n_ in fails and why:
                    fails[n_].append("[undone] your last rewrite of this slide was undone because it introduced: "
                                     + " | ".join(w[:160] for w in why)
                                     + ". Fix the issues above on this version and keep its exhibit and argument")
            undone = {}
            rounds.append({"round": rnd, "rules": res["rules"], "content_failures": cf_,
                           "undone": [i_ + 1 for i_ in back]})
            save_state("drawn" if rnd == 0 else f"repair:{rnd}")
        if not fails or rnd == max_repair or (rnd >= 1 and TLN.over_budget("repair rounds")):
            break
        if len(rounds) >= 3 and rounds[-1]["content_failures"] >= rounds[-3]["content_failures"]:
            break                                            # two rounds without progress: stop paying for repairs
        prev_slides = _copy.deepcopy(slides)
        prev_msgs = {k: list(v) for k, v in fails.items()}
        prev_score = {i_: _slide_score(fails.get(i_ + 1, [])) for i_ in range(len(slides))}
        repair(fails, f"r{rnd}")
        edited = [i_ for i_ in range(min(len(slides), len(prev_slides)))
                  if json.dumps(slides[i_], sort_keys=True, default=str)
                  != json.dumps(prev_slides[i_], sort_keys=True, default=str)]
    if at_rank < (1, 0) and any("[repeat]" in m for v in fails.values() for m in v):
        keep_d = (_copy.deepcopy(slides), r, res, fails)
        cut = drop_repeats(slides)                           # what the writer left repeated is cut, not shipped
        if cut:
            r, res = draw()
            fails = collect(r, res)
            rounds.append({"round": f"dedupe={cut}", "rules": res["rules"],
                           "content_failures": sum(len(v) for v in fails.values())})
            blk = lambda f: sum(_slide_score(v)[0] for v in f.values())   # noqa: E731
            if (blk(fails), sum(len(v) for v in fails.values())) > (blk(keep_d[3]),
                                                                       sum(len(v) for v in keep_d[3].values())):
                slides[:] = keep_d[0]                        # the cuts left thin pages and new failures: the
                r, res = draw()                              # repeat is the smaller fault (live bank: 20 -> 28)
                fails = collect(r, res)
                rounds.append({"round": "dedupe-undone", "rules": res["rules"],
                               "content_failures": sum(len(v) for v in fails.values())})

    # layout repair (V3): the rule checks above send only content failures back to the writer. What the drawn page
    # shows wrong (a line through a label, text that hardly stands out, a label cut off) is the renderer's to fix:
    # engines/forge/relayout.py moves labels, flips a label colour, tries the other composition or the slide's next
    # alternative, keeps a step only when the slide has fewer findings, and names any slide it could not lay out
    if at_rank < (1, 0) and os.environ.get("MH_RELAYOUT", "1") != "0" and (rules.get("relayout") or {}).get("enabled", True):
        try:
            from engines.forge import relayout as RL
            _stage("moving labels and lines that overlap")
            draw_l = RL.with_drops(draw, slides, str(pptx), is_fixed)   # a promised list item not drawn counts too
            layout_report = RL.repair(slides, draw_l, skip=is_fixed, max_rounds=int((rules.get("relayout") or {}).get(
                "max_rounds", RL.MAX_ROUNDS)), first=draw_l())
            r, res = draw()
            fails = collect(r, res)
            rounds.append({"round": "layout", "rules": res["rules"], "layout_findings": layout_report["after"],
                           "content_failures": sum(len(v) for v in fails.values())})
            for n_, msg_ in layout_report["unresolved"].items():
                layout_left.setdefault(n_, []).append(msg_)
        except Exception as _swx:  # noqa: BLE001 - a re-layout that cannot run changes nothing
            swallowed(_swx, "forge.build.layout_repair")
            TLN.lost("Moving labels and lines that overlap", f"{type(_swx).__name__}: {_swx}")
    if at_rank < (1, 0):
        save_state("layout")

    # the review panel: the senior partner and the MD read the rendered pages; every issue goes to the step that can
    # fix it (content and data -> the writer, layout -> a re-layout or an archetype instruction, storyline -> a re-plan
    # of the affected slides, research -> a research step and a rewrite); re-render, re-validate, review again until
    # both sign off, the round cap, or two rounds without a better score. The best-scoring version is kept.
    if at_rank >= (2, _END):
        pass                                                 # resumed after the review: its verdict is in the kept round
    elif panel_on:
        import copy

        def ids_for(text):                                   # a slide for a question that names none: the title
            from engines.research.library import tokens       # sharing most of its words
            qt = set(tokens(text))
            best_n, best_k = None, 1
            for i, s_ in enumerate(slides):
                if is_fixed(i) or s_.get("archetype") in ("cover", "agenda", "section_divider"):
                    continue
                k = len(qt & set(tokens(str(s_.get("title") or ""))))
                if k > best_k:
                    best_n, best_k = i + 1, k
            return best_n

        def replan_deck(issues, tag):
            nonlocal calls
            outline = "\n".join(f"{i}. [{s_.get('archetype')}] {s_.get('title')}" + (" (locked)" if is_fixed(i - 1) else "")
                                 for i, s_ in enumerate(slides, 1))
            try:
                d = _call(client, STORY_MODEL, REPLAN_DECK + "\n" + CONSULTING + "\n" + VISUALS + "\n"
                          + WR.block(density, deck=True, rules=rules) + rubric("deck"),
                          f"Deck ({len(slides)} slides):\n{outline}\n\nStoryline issues:\n"
                          + "\n".join(f"- [{i['severity']}, {i.get('persona')}] {i.get('where') or 'storyline'}: "
                                      f"{i['issue']} -> {i.get('fix') or ''}" for i in issues),
                          f"{task_id}-replan-{tag}", 4000)
                calls += 1
            except Exception as e:  # noqa: BLE001
                TLN.lost("The re-plan of the storyline the reviewers asked for", f"{type(e).__name__}: {e}")
                return {"status": "failed", "why": str(e)[:200]}, None, {}
            plan2, why = check_replan(d.get("slides") if isinstance(d, dict) else None, slides, is_fixed)
            if why:
                return {"status": "rejected", "why": why}, None, {}
            old, new_, asks_ = list(slides), [], {}
            remap = {}
            for k, e in enumerate(plan2):
                src, title, arch = e["from"], str(e.get("title") or "").strip(), e.get("archetype")
                if len(src) == 1:
                    s_ = old[src[0] - 1]
                    remap[src[0]] = k + 1
                    if is_fixed(src[0] - 1) or ((not title or title == s_.get("title"))
                                                and (not arch or arch == s_.get("archetype"))):
                        new_.append(s_)
                        continue
                    new_.append(dict(s_))
                    asks_[k + 1] = [f"[review] (storyline) This page now makes the point: '{title or s_.get('title')}'"
                                    + (f", as a {arch} page" if arch in ARCHETYPES and arch != s_.get("archetype") else "")
                                    + f". Rewrite it to prove that title{': ' + e['needs'] if e.get('needs') else ''}."]
                elif src:
                    base = dict(old[src[0] - 1])
                    remap[src[0]] = k + 1
                    others = [old[j - 1] for j in src[1:]]
                    new_.append(base)
                    asks_[k + 1] = [f"[review] (storyline) Merge: this page now carries slides {', '.join(map(str, src))} "
                                    f"as one, titled '{title}'. Keep the strongest evidence of both. The other slide: "
                                    + json.dumps([{k_: v for k_, v in o.items() if k_ not in ('notes',)} for o in others])[:3000]]
                else:
                    x = {"node": f"R{k + 1}", "section": "", "title": title, "archetype": arch,
                         "needs": e.get("needs") or "", "evidence": []}
                    s_ = one(x)
                    calls += 1
                    s_.setdefault("node", x["node"])
                    new_.append(s_)
            slides[:] = new_
            fill_agenda(slides, [{} for _ in slides])
            nodes[:] = [{"id": s_.get("node"), "title": s_.get("title")} for s_ in slides]
            return {"status": "applied", "plan": [{"from": e["from"], "title": e.get("title")} for e in plan2]}, remap, asks_

        def apply_panel(pn, tag):
            nonlocal calls, research_steps
            rt = critics.route(pn, slides, is_fixed)
            act: dict = {"content": sorted(rt["content"]), "layout": sorted(rt["layout"]), "unplaced": len(rt["unplaced"])}
            asks: dict[int, list[str]] = {}
            if rt["storyline"] and tag == "panel1":           # later rounds never re-plan: 12 bench runs showed every
                act["storyline"], remap, extra = replan_deck(rt["storyline"], tag)   # round after the first re-sampled the deck
                if remap is not None:                         # issues follow their slide to its new place
                    rt["content"] = {remap[n]: m for n, m in rt["content"].items() if n in remap}
                    rt["layout"] = {remap[n]: m for n, m in rt["layout"].items() if n in remap}
                    for n, m in extra.items():
                        asks.setdefault(n, []).extend(m)
            qs = RS.questions_from(pn, int(os.environ.get("MH_RESEARCH_QUESTIONS") or rcaps["max_questions"]))
            if qs and rs_ok and research_steps < int(rcaps["max_research_steps"]):
                res_ = RS.investigate(qs, facts, client=client, models=critics.text_models(cfg), out_dir=str(out),
                                      rules=rules, task_id=f"{task_id}-research-{tag}",
                                      names=subjects if dossier is not None else None)
                research_steps += 1
                facts.extend(res_["facts"])
                research_log.append(dict(res_, step=f"deck review {tag}"))
                act["research"] = {"questions": [{k: q[k] for k in ("question", "status", "facts")} for q in res_["questions"]],
                                   "new_facts": [f["id"] for f in res_["facts"]]}
                for q in res_["questions"]:
                    if not q["facts"]:
                        continue
                    n = critics.P.slide_of(q.get("where", "")) or ids_for(q["question"])
                    if n and not is_fixed(n - 1):
                        asks.setdefault(n, []).append(
                            f"[review] (research) The reviewers asked: {q['question']}. New sourced facts "
                            f"{', '.join(q['facts'])} answer it: use them where they prove or correct this page, cite "
                            "them in prov and add their source to the source line.")
            elif qs:
                act["research"] = {"skipped": rs_why or "research step cap reached",
                                   "questions": [q["question"] for q in qs]}
            fixed_layout = {}
            for n, its in rt["layout"].items():
                done = critics.relayout(slides[n - 1], its)
                if done:
                    fixed_layout[n] = done
                else:
                    asks.setdefault(n, []).extend(critics.layout_instruction(its))
            act["layout_fixed"] = fixed_layout
            for n, msgs in rt["content"].items():
                asks.setdefault(n, []).extend(msgs)
            for n in asks:                                     # with the slide's open rule failures, fixed together
                asks[n] += [m for m in fails.get(n, []) if m not in asks[n]]
            for r in (pn.get("reviews") or []) if tag == "panel1" else []:   # the reviewers' coaching: their path to an 8 goes in
                who = critics.NAMES.get(r.get("persona"), r.get("persona"))   # as asks, what works is protected
                for t in r.get("to_8") or []:
                    n = critics.P.slide_of(t) or 1
                    if n <= len(slides) and not is_fixed(n - 1):
                        asks.setdefault(n, []).append(f"[review] {who}, to reach an 8"
                                                      + ("" if critics.P.slide_of(t) else " (deck-wide)") + f": {t}")
                for x in r.get("strengths") or []:
                    n = critics.P.slide_of(x.get("where", ""))
                    if n and n in asks:
                        asks[n].append(f"[keep] {who} says this works, keep it: {x.get('what')}")
            act["to_writer"] = sorted(asks)
            whole = revise_deck(asks, tag) if asks and tag == "panel1" and os.environ.get("MH_DECK_REVISE", "1") != "0" else None
            if whole is not None:                         # one pass over the whole deck keeps numbers and story tied
                act["rewritten"], act["revision"] = whole, "whole deck"
            else:
                act["rewritten"] = sorted(i + 1 for i in repair(asks, tag)) if asks else []
                act["revision"] = "per slide"
            return act

        def revise_deck(asks: dict, tag: str) -> list[int] | None:
            nonlocal calls
            changed = revise_whole_deck(client, slides, asks, facts, density, is_fixed, f"{task_id}-revise-{tag}")
            if changed is None:
                return None
            calls += 1
            if changed:
                clear.append(clarity.review(slides, client, seen=read_lines, only={c - 1 for c in changed}, main_model=MODEL,
                                            task_id=f"{task_id}-clarity-{tag}"))
                calls += 1
                true_to_table({c - 1 for c in changed}, f"-{tag}")
            return changed

        best = None
        stall = 0
        max_rv = _cap(max(0, int(os.environ.get("MH_REVIEW_ROUNDS") or cfg["max_review_rounds"] or 0)))
        if fast and max_rv:                               # one review by the senior partner, then one pass that applies it
            max_rv = 1
            cfg["who"] = list(os.environ.get("MH_FAST_REVIEWER", "partner").split(","))
        rv0 = 1
        if at_rank[0] == 2:                               # resumed inside the review: the rounds so far are kept
            best, stall = at_state[1].get("best"), int(at_state[1].get("stall") or 0)
            rv0 = max_rv + 1 if at_state[1].get("review_done") else at_rank[1] + 1
        if sb.get("reviewers_down") and max_rv:          # nobody answered the storyboard review in this build: the
            who_ = list(cfg.get("who") or ["partner", "md"])     # deck panel would sit through the same wait
            deck_hist.append({"round": rv0, "score": None, "signed_off": False,
                              "panel": {"target": "deck", "signed_off": False, "issues": [], "research_requests": [],
                                        "scores": {w: None for w in who_}, "not_run": who_,
                                        "reviews": [{"persona": w, "target": "deck", "status": "not_run",
                                                     "verdict": None, "overall": None, "scores": {}, "issues": [],
                                                     "error": str((sb.get("_down_errors") or {}).get(w)
                                                                  or sb["reviewers_down"])} for w in who_]},
                              "note": "reviewers did not run: " + str(sb["reviewers_down"])})
            max_rv = 0
        for rnd in range(rv0, max_rv + 1):
            if rnd > 1 and TLN.over_budget("deck review"):
                break
            _stage(f"reviewers read the deck (round {rnd})")
            n_samples = max(1, int(os.environ.get("MH_DECK_REVIEW_SAMPLES") or 1))
            if n_samples == 1:                                # the default: one panel, exactly as before
                pn = critics.deck_panel(client, str(pptx), slides, str(out / ".review" / f"r{rnd}"), cfg,
                                        task_id=f"{task_id}-panel{rnd}")
                calls += len(pn["reviews"]) * int(pn.get("batches") or 1)
            else:    # one reviewer reply moves by up to 2 points: the panel with the median score is the verdict
                pns = [critics.deck_panel(client, str(pptx), slides, str(out / ".review" / f"r{rnd}" / f"s{k}"), cfg,
                                          task_id=f"{task_id}-panel{rnd}" + (f"s{k}" if k else ""))
                       for k in range(n_samples)]
                calls += sum(len(x["reviews"]) * int(x.get("batches") or 1) for x in pns)
                scored = sorted(pns, key=lambda x: critics.score(x) if critics.score(x) is not None else -1)
                pn = dict(scored[len(scored) // 2], samples=[critics.score(x) for x in pns])
            sc = critics.score(pn)
            entry = {"round": rnd, "panel": pn, "score": sc, "signed_off": pn["signed_off"]}
            deck_hist.append(entry)
            if sc is None:                                    # nobody could review: say so, never score
                entry["note"] = "reviewers did not run: " + critics.why_not_run(pn)
                save_state(f"review:{rnd}", best=best, stall=stall, review_done=True)
                break
            if best is None or sc >= best["score"]:
                improved = best is None or sc > best["score"]
                best = {"score": sc, "slides": copy.deepcopy(slides), "round": rnd, "panel": pn,
                        "nodes": copy.deepcopy(nodes)}
                stall = 0 if improved else stall + 1
            else:                                             # worse than the best version: back to it
                stall += 1
                slides[:] = copy.deepcopy(best["slides"])
                nodes[:] = copy.deepcopy(best["nodes"])
                entry["reverted_to"] = best["round"]
                r, res = draw()
                fails = collect(r, res)
            if pn["signed_off"] or (rnd == max_rv and not fast) or stall >= int(cfg.get("max_stall") or 3):
                save_state(f"review:{rnd}", best=best, stall=stall, review_done=True)
                break
            open_before = sum(len(v) for v in fails.values())
            entry["actions"] = apply_panel(best["panel"] if entry.get("reverted_to") else pn, f"panel{rnd}")
            r, res = draw()
            fails = collect(r, res)
            if fails and repair(fails, f"panel{rnd}-rules"):   # the rewrites pass the rule checks again
                r, res = draw()
                fails = collect(r, res)
            rounds.append({"round": f"panel{rnd}", "rules": res["rules"],
                           "content_failures": sum(len(v) for v in fails.values())})
            if fast and sum(len(v) for v in fails.values()) <= open_before:   # the review was applied once: keep the
                best = dict(best, slides=copy.deepcopy(slides), nodes=copy.deepcopy(nodes))   # revision unless it broke
                entry["kept_revision"] = True                                  # more rules than the version reviewed
            save_state(f"review:{rnd}", best=best, stall=stall, review_done=fast)
            if fast:
                break
        if best is not None and slides != best["slides"]:   # keep the best-scoring version
            slides[:] = copy.deepcopy(best["slides"])
            nodes[:] = copy.deepcopy(best["nodes"])
            r, res = draw()
            fails = collect(r, res)
            deck_hist[-1]["kept"] = best["round"]
        panel_final = best["panel"] if best is not None else (deck_hist[-1]["panel"] if deck_hist else None)
        (out / "review.json").write_text(json.dumps({"rounds": deck_hist, "kept_round": best["round"] if best else None,
                                                     "bar": cfg["bar"]}, indent=1, default=str))
        try:                                           # commit what this review taught to the team's memory
            from engines.review import memory as _MEM
            last = (deck_hist[-1]["panel"] if deck_hist else {}) or {}
            learned = _MEM.learn("slides", last.get("reviews") or [], client,
                                 (critics.text_models(cfg) or [MODEL])[0], f"{task_id}-memory")
            if learned:
                (out / "learned.json").write_text(json.dumps(learned, indent=1))
        except Exception as _lx:  # noqa: BLE001 - best-effort, never fatal; said in the reply
            swallowed(_lx, "forge.build.memory_learn")
            TLN.lost("Saving what this review taught for the next deck", type(_lx).__name__)
        save_state("review:end")
    elif _review_on(client, rules) and not (insert and os.environ.get("MH_REVIEW", "").strip() != "1"):
        # Slides added to the user's own deck skip it: the rule checks and the layout pass still run (the owner, 15 Dec
        # 2026: "too many reviews that all sucked", and an added slide "needs to be super super super quick").
        # The single generic partner review (review.personas.enabled false): content complaints go back to the
        # writer once, then the deck is reviewed again for the verdict (engines/forge/review.py)
        from engines.forge import review as RV
        ref_on, ref_k = RV.references_on(rules)             # golden library pictures beside each slide (off)
        _stage("partner review")
        rv = RV.review_deck(str(pptx), slides=slides, client=client, out_dir=str(out / ".review"),
                            task_id=f"{task_id}-review", references=ref_k if ref_on else 0)
        reviews.append(rv)
        calls += 1
        asks = RV.as_failures(rv, scopes=("content",))
        if asks:
            for n, msgs in asks.items():                     # with the slide's open rule failures, fixed together
                asks[n] = list(msgs) + [m for m in fails.get(n, []) if m not in msgs]
            if repair(asks, "review"):
                r, res = draw()
                fails = collect(r, res)
                rounds.append({"round": "review", "rules": res["rules"],
                               "content_failures": sum(len(v) for v in fails.values())})
                rv = RV.review_deck(str(pptx), slides=slides, client=client, out_dir=str(out / ".review"),
                                    task_id=f"{task_id}-review-final", references=ref_k if ref_on else 0)
                reviews.append(rv)
                calls += 1
        for n, msgs in RV.as_failures(rv, severities=("high",)).items():   # what is still high goes to the notes
            fails.setdefault(n, []).extend(m for m in msgs if m not in fails.get(n, []))
        for n, msgs in RV.as_failures(rv, severities=("high", "medium"), scopes=("layout",)).items():
            layout_left.setdefault(n, []).extend(m for m in msgs if m not in layout_left.get(n, []))   # kept, not dropped
        (out / "review.json").write_text(json.dumps(reviews, indent=1, default=str))
        save_state("review:end")
    # Q1, the quality gate: a slide that is mostly blank, carries one or two figures, is only text or has loose text
    # blocks goes back for rework with a specific instruction (merge it into a neighbour, rebuild it as a richer
    # exhibit, move it into framed panels), a bounded number of times; what still fails is reported per slide in
    # result["quality"] and the deck is not marked ready (critics.gate_report)
    if gate_on(rules) and not insert and at_rank < (3, 0):
        import copy as _cp
        g_max = (min if fast else max)(1 if fast else 0, _cap(int(os.environ.get("MH_QUALITY_ROUNDS") or (((rules.get("quality") or {}).get("gate") or {})
                                                                         .get("max_rounds", 0)))))
        n_bad = lambda f: sum(1 for v in f.values() if any(m.startswith("[quality]") for m in v))  # noqa: E731
        g_best = None                                        # (failing slides, slides): a rework can make it worse
        pre_g = (_cp.deepcopy(slides), {n: list(v) for n, v in fails.items()})
        for k in range(g_max + 1):
            qf = {n: [m for m in v if m.startswith("[quality]")] for n, v in fails.items()
                  if any(m.startswith("[quality]") for m in v) and not is_fixed(n - 1)}
            if g_best is None or len(qf) < g_best[0]:
                g_best = (len(qf), _cp.deepcopy(slides))
            if not qf or k == g_max or TLN.over_budget("quality rework"):
                break
            for n in qf:                                     # the slide's other open failures are fixed together
                qf[n] += [m for m in fails.get(n, []) if m not in qf[n]]
            repair(qf, f"gate{k}")
            r, res = draw()
            fails = collect(r, res)
            rounds.append({"round": f"gate{k}", "rules": res["rules"],
                           "content_failures": sum(len(v) for v in fails.values())})
        if g_best is not None and n_bad(fails) > g_best[0]:
            slides[:] = _cp.deepcopy(g_best[1])              # the reworks left it worse: keep the best version
            r, res = draw()
            fails = collect(r, res)
        same = len(slides) == len(pre_g[0]) and all(a.get("node") == b.get("node") for a, b in zip(slides, pre_g[0]))
        worse = [n for n in range(1, len(slides) + 1)
                 if same and _slide_worse(fails.get(n, []), pre_g[1].get(n, []))]
        if worse:                                            # a rework for the look never costs a page its facts:
            for n in worse:                                  # the live bank deck went from 18 failures to 30
                slides[n - 1] = _cp.deepcopy(pre_g[0][n - 1])
            r, res = draw()
            fails = collect(r, res)
            rounds.append({"round": f"gate-kept={','.join(map(str, worse))}", "rules": res["rules"],
                           "content_failures": sum(len(v) for v in fails.values())})
        try:
            from engines.forge import critics as _CQ, whitespace as _WS
            quality = _CQ.gate_report(_WS.quality(str(pptx), [s_.get("archetype") for s_ in slides], rules), slides)
            quality["rework_rounds"] = {str(n): t for n, t in sorted(gate_tries.items())}
        except Exception as e:  # noqa: BLE001 - the gate could not read the file: never mark it ready
            quality = {"ready": False, "slides": [], "summary": f"The quality check could not run ({type(e).__name__}).",
                       "rework_rounds": {}}
        save_state("quality")
    from engines.forge import trace as TR                    # every figure traces to a source, or the deck is not done

    def trace_research(qs_):
        # 0.0.37: tracing ran 108 s of web lookups six minutes into the Edita build; it gets 45 s (MH_TRACE_RESEARCH_S)
        rv = dict((rules or {}).get("review") or {})
        rv["research"] = dict(rv.get("research") or {}, time_budget_s=float(os.environ.get("MH_TRACE_RESEARCH_S") or 45))
        got = RS.investigate(qs_, facts, client=client, models=critics.text_models(critics.settings(rules)),
                             out_dir=str(out), rules=dict(rules or {}, review=rv), task_id=f"{task_id}-research-trace",
                             names=subjects if dossier is not None else None)
        research_log.append(dict(got, step="figure tracing"))
        return got["facts"]
    if at_rank < (4, 0):
        r, res, trace_rep = TR.finish_build(pptx, r, res, slides=slides, brief=brief, facts=facts, rules=rules,
                                            draw=draw, revise=user_revise, research_fn=trace_research, rs_ok=rs_ok)
        if trace_rep and not trace_rep.get("done", True):
            fails = {n: list(v) for n, v in fails.items()}
            for x in trace_rep["missing"]:
                fails.setdefault(x["slide"], []).append(f"[P13] Not finished: slide {x['slide']} needs a source for {x['figure']}")
    if _review_on(client, rules) and not fast and at_rank < (4, 0) and \
            os.environ.get("MH_LAYOUT_LOOK", "0") == "1":   # the layout-only look at the final pages (contact sheets); 0.0.33: off,
                                                            # the layout pass (settle.py) fixes what it would flag
        try:
            from engines.forge import review as RV
            _stage("looking at how the slides are laid out")
            lr = RV.layout_review(str(pptx), client=client, out_dir=str(out / ".layout"), task_id=f"{task_id}-layout")
            calls += max(1, len(lr.get("slides") or {}) // 4)
            (out / "layout_look.json").write_text(json.dumps(lr, indent=1, default=str))
            for n, msgs in RV.layout_notes(lr).items():
                layout_left.setdefault(n, []).extend(m for m in msgs if m not in layout_left.get(n, []))
        except Exception as _swx:  # noqa: BLE001 - the look is a hint; its failure never stops a deck
            swallowed(_swx, "forge.build.layout_look")
            TLN.lost("The look at how the final pages are laid out", f"{type(_swx).__name__}: {_swx}")
    if at_rank < (4, 0):
        save_state("trace")
    # what is left goes to qa.json, slides.json and the engine's answer: nothing passes silently, and nothing of it
    # goes into the speaker notes, which are for the presenter only (engines/forge/notes.py)
    # close-out: the panel rewrites, the quality gate and figure tracing all run after the last full repair round, and
    # nothing sent what they broke back to the writer. Three decks asked for in the app (bank, cold chain, retail)
    # shipped with titles over the limit, seven bullets and a slide that repeats another (P10, P11, P15), which the
    # harness's final check (integrity.final_gate) then reported to the user as failed. The same errors go back to the
    # writer here, a bounded number of times; a rewrite that leaves a slide with more errors is undone.
    def gate_errors(res_):
        out_: dict[int, list[str]] = {}
        for f in res_.get("failures") or []:
            if f.get("status") == "fail" and f.get("severity") == "error" and f.get("fix_scope", "content") == "content" \
                    and str(f.get("slide") or "").isdigit() and 0 < int(f["slide"]) <= len(slides) \
                    and not is_fixed(int(f["slide"]) - 1):
                out_.setdefault(int(f["slide"]), []).append(f"[{f['rule']}] {f['message']}")
        return out_
    co_max = 0 if insert or at_rank >= (5, 0) else _cap(max(0, int(os.environ.get("MH_CLOSEOUT_ROUNDS") or 0)))
    ge = gate_errors(res)
    for k in range(co_max):
        if not ge or TLN.over_budget("the final rewrite of slides over a limit"):
            break
        before, n_before = _copy.deepcopy(slides), sum(len(v) for v in ge.values())
        # the writer was told "cut to 130" and came back with 131: these already survived earlier rounds, so it is
        # asked for a clear margin under each limit, keeping what the slide argues and shows
        repair({n: list(v) + ["[final pass] these checks still fail after earlier rewrites. Land clearly inside every "
                              "limit (about 15% under a word, line or bullet limit), keep the slide's argument, its "
                              "exhibit and every source"] for n, v in ge.items()}, f"closeout{k}")
        co_ran = True
        r, res = draw()
        ge2 = gate_errors(res)
        if len(slides) == len(before):
            worse = [n for n in range(1, len(slides) + 1) if len(ge2.get(n, [])) > len(ge.get(n, []))]
            if worse:                                        # the deck only moves forward
                for n in worse:
                    slides[n - 1] = _copy.deepcopy(before[n - 1])
                r, res = draw()
                ge2 = gate_errors(res)
        if sum(len(v) for v in ge2.values()) > n_before:     # worse overall (a new repeat across slides): undo it all
            slides[:] = _copy.deepcopy(before)
            r, res = draw()
            ge2 = gate_errors(res)
        rounds.append({"round": f"closeout{k}", "rules": res["rules"], "gate_errors": sum(len(v) for v in ge2.values()),
                       "before": n_before})
        if sum(len(v) for v in ge2.values()) >= n_before:   # no progress: stop paying for rewrites
            ge = ge2
            break
        ge = ge2
    if co_ran:                                               # what is left is measured on the deck as it now stands
        fails = collect(r, res)
        if trace_rep and not trace_rep.get("done", True):
            for x in trace_rep["missing"]:
                fails.setdefault(x["slide"], []).append(
                    f"[P13] Not finished: slide {x['slide']} needs a source for {x['figure']}")
    if co_max:
        save_state("closeout")
    # blocker close-out. The checks already flag what the MD flags (78% of the 106 slides the MD marked blocking or major
    # in 18 saved decks were open failures of these checks), but the build handed the deck over anyway with "not ready"
    # in the reply. A figure with no source, a number that differs between slides, a calculation that does not hold
    # and a page that only restates data go back to the writer, slide by slide, until none is left or a round stops
    # helping; a rewrite that leaves a slide with more blockers is undone. MH_BLOCKER_ROUNDS=0 turns it off.
    bl_max = 0 if insert or at_rank >= (6, 0) else _cap(max(0, int(os.environ.get("MH_BLOCKER_ROUNDS") or 1)))
    _gate_deep[0] = True
    for k in range(bl_max):
        fails = collect(r, res)
        open_ = {n: list(v) for n, v in fails.items() if 0 < n <= len(slides) and not is_fixed(n - 1)
                 and _slide_score(v)[0] > 0}
        if not open_ or TLN.over_budget("the rewrite of slides with open blockers"):
            break
        before, n_before = _copy.deepcopy(slides), sum(_slide_score(v)[0] for v in open_.values())
        repair({n: v + ["[blockers] fix every item above on this slide: every figure cites a fact id in prov or goes; "
                        "a figure that appears on another slide is the same number on the same basis; the title states "
                        "the conclusion and the page proves it. Never invent a figure."] for n, v in open_.items()},
               f"blockers{k}")
        r, res = draw()
        fails2 = collect(r, res)
        if len(slides) == len(before):
            for n in range(1, len(slides) + 1):
                if _slide_worse(fails2.get(n, []), fails.get(n, [])):
                    slides[n - 1] = _copy.deepcopy(before[n - 1])
            r, res = draw()
            fails2 = collect(r, res)
        n_after = sum(_slide_score(v)[0] for n, v in fails2.items() if 0 < n <= len(slides) and not is_fixed(n - 1))
        if n_after > n_before:                               # worse overall (a figure now differs between slides): undo it
            slides[:] = _copy.deepcopy(before)               # all. The Autodesk gate deck went from 22 blockers to 41
            r, res = draw()                                  # and was handed over as a draft (0.0.36)
            fails2 = collect(r, res)
            n_after = sum(_slide_score(v)[0] for n, v in fails2.items() if 0 < n <= len(slides) and not is_fixed(n - 1))
            bl_hist.append({"round": k + 1, "before": n_before, "after": n_after, "undone": True})
            rounds.append({"round": f"blockers{k}", "rules": res["rules"], "blockers": n_after, "before": n_before})
            fails = fails2
            break
        bl_hist.append({"round": k + 1, "before": n_before, "after": n_after})
        rounds.append({"round": f"blockers{k}", "rules": res["rules"], "blockers": n_after, "before": n_before})
        fails = fails2
        if n_after >= n_before:                              # no progress: stop paying for rewrites
            break
    if bl_hist:
        (out / "blockers.json").write_text(json.dumps(bl_hist, indent=1))
    if bl_max:
        save_state("blockers")
    # the last word on the facts: what the rewrites left, or brought in, that nothing bears out is put right from the user's own
    # table or taken out. In code, after every rewrite, so no round, time limit or silent model can let it through (truth.py)
    truth_rep = None
    try:
        for k in range(2):                                   # drawing again may touch the text once more (one value per figure)
            before = _copy.deepcopy(slides)
            wk_ahead.join(240)
            work_quietly(slides)                            # what the rewrites changed since
            got_ = TRU.gate(slides, known_true(), doubted)
            got_["edits"] = got_["edits"] + TRU.right_sources(slides, brief, facts)        # no figure put right: not counted in what the person is told
            for i_, s_ in enumerate(before):
                if is_fixed(i_):                             # the user's own page
                    slides[i_] = s_
            truth_rep = got_ if truth_rep is None else dict(got_, edits=truth_rep["edits"] + got_["edits"], changed=truth_rep["changed"] + got_["changed"],
                                                            removed=truth_rep["removed"] + got_["removed"])
            if slides == before:
                break
            _stage("taking out what the file does not bear out")
            r, res = draw()
        if wk_errors and not worked and known_true():
            TLN.lost("The working out of every statement on the table", "; ".join(dict.fromkeys(wk_errors[:3])))
        if worked:
            (out / "workings.json").write_text(json.dumps([{"slide": n_, "line": t_, "says": v_.says or "open", "why": v_.why} for (n_, t_), v_ in worked.items()], indent=1, ensure_ascii=False))
        if truth_rep and truth_rep["edits"]:
            (out / "truth.json").write_text(json.dumps(truth_rep, indent=1, ensure_ascii=False))
        fails = {n: [m for m in v if not str(m).startswith("[truth]")] for n, v in fails.items()}
        for x_ in (truth_rep or {}).get("left") or []:
            fails.setdefault(int(x_["id"][1:]), []).append(f'[truth] "{x_["text"][:140]}": {x_["issue"]}')
    except Exception as _tx:  # noqa: BLE001 - said in the reply: the deck was not read one last time
        swallowed(_tx, "forge.build.truth_gate")
        TLN.lost("The last check of every statement against the file", f"{type(_tx).__name__}: {_tx}")
    # fit: what the writer still could not bring inside a limit (a title, words, bullets, text that overflows or was
    # shrunk below the floor, boxes that overlap or text that collides on the page) is cut in the drawn file itself,
    # the cut text kept in qa.json (engines/forge/fit.py). Nothing redraws the deck after this point.
    fit_max = 0 if os.environ.get("MH_FIT", "1") == "0" else 3
    fit_ran = False
    for k in range(fit_max):
        todo = FT.fixable(res, skip=lambda i: i < len(slides) and bool(slides[i].get("fixed")))   # the user's own pages
        if not todo or not _last_v:
            break
        try:
            done_ = FT.apply(str(pptx), todo, rules)
        except Exception as _swx:  # noqa: BLE001 - a fit that cannot run leaves the deck as checked
            swallowed(_swx, "forge.build.fit")
            break
        if not done_:
            break
        fit_ran = True
        _stage("fitting the text to the slides")
        res = validate(str(pptx), rules, brief=_last_v["qbrief"], provenance=_last_v["prov"],
                       storyline={"nodes": nodes}, render=True, density=density, follow=_last_v["follow"])
        content_check(res, pptx)
        rounds.append({"round": f"fit{k}", "rules": res["rules"], "fixed": done_,
                       "left": len(FT.fixable(res))})
        r.setdefault("remarks", []).extend(f"fitted: {d}" for d in done_)
    if _last_v and os.environ.get("MH_SETTLE", "1") != "0":   # no text overlaps other text, a table or a chart
        try:
            from engines.forge import settle as ST

            def _recheck():
                res_ = validate(str(pptx), rules, brief=_last_v["qbrief"], provenance=_last_v["prov"],
                                storyline={"nodes": nodes}, render=True, density=density, follow=_last_v["follow"])
                content_check(res_, pptx)
                return res_
            st_done, res = ST.settle_checked(str(pptx), _recheck, res,
                                             skip=lambda i: i < len(slides) and bool(slides[i].get("fixed")))
            if st_done:
                fit_ran = True
                _stage("laying the slides out so nothing overlaps")
                rounds.append({"round": "settle", "rules": res["rules"], "fixed": st_done})
                r.setdefault("remarks", []).extend(f"laid out: {d}" for d in st_done)
        except Exception as _sx:  # noqa: BLE001 - a deck that cannot be settled stays as checked, and says so
            swallowed(_sx, "forge.build.settle")
            TLN.lost("The final layout pass that keeps text from overlapping", f"{type(_sx).__name__}: {_sx}")
    try:                                                     # nothing ships past the slide's edge
        moved = keep_inside(str(pptx))
        if moved:
            r.setdefault("remarks", []).extend(f"moved inside the slide: {m}" for m in moved)
    except Exception as _kx:  # noqa: BLE001 - a deck that cannot be reopened stays as checked
        swallowed(_kx, "forge.build.keep_inside")
    if fit_ran:                                              # what is left is measured on the fitted deck
        fails = collect(r, res)
        if trace_rep and not trace_rep.get("done", True):
            for x in trace_rep["missing"]:
                fails.setdefault(x["slide"], []).append(
                    f"[P13] Not finished: slide {x['slide']} needs a source for {x['figure']}")
    left = {n: list(v) for n, v in fails.items()}
    if lead_n:                                              # what the opening pages still have wrong is said like any other slide's
        _DEC.add_left(left, slides, lead)
    for tag_, check_ in (("[restated]", restated_figures), ("[exhibit]", lone_exhibits)):   # the slides as shipped:
        for n, msgs in check_(slides).items():              # a late step (tracing, a kept version) can change them
            if not is_fixed(n - 1):                         # after the last full check
                left.setdefault(n, []).extend(f"{tag_} {m}" for m in msgs if f"{tag_} {m}" not in left.get(n, []))
    for n, msgs in layout_left.items():                     # what the re-layout and the look could not clear
        left.setdefault(n, []).extend(m for m in msgs if m not in left.get(n, []))
    if quality is not None:                                 # a deck with a figure that is wrong is not ready either
        quality = critics.gate_add_content(quality, left)
    open_review = critics.review_notes(panel_final, len(slides)) if panel_final else {}
    if left or open_review:
        from engines.forge.notes import QA_KEY
        for n, msgs in list(left.items()) + list(open_review.items()):
            if 0 < n <= len(slides):
                slides[n - 1][QA_KEY] = list(dict.fromkeys(list(slides[n - 1].get(QA_KEY) or []) + list(msgs)))
    try:       # the visual plan stays with each slide (its alternatives are the "other ways to show this"), and the graph learns
        for s_ in slides:
            v_ = viz_by_node.get(str(s_.get("node")))
            if v_ and s_.get("archetype") != "agenda":
                s_["_viz"] = dict(v_, pattern_drawn=VG.pattern_of(s_))
                s_["alternatives"] = VG.alternatives_for_ui(v_)    # "other ways to show this" in the deck screen
        VG.learn_from_build(task_id, slides, res, reviews, rounds, left, (r or {}).get("drawn_kinds"))
    except Exception as _vx:  # noqa: BLE001 - learning never fails a build
        swallowed(_vx, "forge.build.viz_record")
    (out / "slides.json").write_text(json.dumps(slides, indent=1))
    (out / "facts.json").write_text(json.dumps(facts + [f for v in verify_calcs(slides, facts, rules)[0].values()
                                                         for f in v], indent=1))
    res.pop("measurement", None)
    (out / "qa.json").write_text(json.dumps(dict(res, rounds=rounds, unresolved=left,   # what the renderer could not
                                                 render_errors=list((r or {}).get("errors") or [])),   # draw, kept:
                                            indent=1, default=str))   # p3 battery lost why a chart became words
    (out / "clarity.json").write_text(json.dumps(clear, indent=1, default=str))
    verdict = review_verdict(reviews)
    panel = panel_report(sb, deck_hist, panel_final, research_log, panel_on, insert)
    qa = json.loads((out / "qa.json").read_text())
    if verdict is not None:                                  # the verdict travels with the QA record too
        qa["review"] = verdict
    qa["panel"] = panel                                      # the reviewers' history, scores and open issues
    if quality is not None:
        qa["quality"] = quality                              # per-slide gate result (critics.gate_report)
    dz = None
    if designer:                                             # which path drew each slide, and why
        dz = designer.report()
        (out / "design.json").write_text(json.dumps(dz, indent=1, default=str))
        qa["design"] = dz
    (out / "qa.json").write_text(json.dumps(qa, indent=1, default=str))
    timeline_rep = TLN.write(out)
    from .validate_pptx import unchecked_list as _unchecked_list
    return {"timeline": timeline_rep, "pptx": str(pptx), "calls": calls, "rounds": rounds, "rules": res["rules"], "density": density,
            "not_checked": _unchecked_list(res.get("failures") or []),   # checks that could not run (LibreOffice)
            "unresolved": {k: v for k, v in left.items()}, "review": verdict, "panel": panel, "trace": trace_rep,
            "quality": quality, "truth": {k: truth_rep[k] for k in ("changed", "removed", "asks")} if truth_rep else None,
            "asks": _DEC.asks(story, lead, *(lead or {}).get("pages") or []),
            "slides": len(slides), "design": dz, "illustrative": list(illustrative), "illustrative_some": list(illus_some), "sizing": sizing_method,
            "source_files": GR.has_sources(brief), "web_sources": any("http" in str(f.get("text") or "") for f in facts
                                                                 if isinstance(f, dict)),
            "content_failed": list(dict.fromkeys(
                f"slide {c['node']} ({c['title']}): the model's answer could not be used, so it "
                + ("shows the facts behind its point as plain lines" if c.get("from_facts") else "is a title-only slide")
                for c in content_failed)),
            "resumed": resumed_from or None}      # the last step kept from a run that was stopped, when this one resumed


if __name__ == "__main__":
    import argparse
    import warnings
    warnings.filterwarnings("ignore")
    ap = argparse.ArgumentParser()
    ap.add_argument("brief")
    ap.add_argument("out_dir")
    ap.add_argument("--slides", type=int, default=12)
    ap.add_argument("--density", choices=["present", "balanced", "read"], default=None)
    ap.add_argument("--design", choices=["archetype", "image", "auto"], default=None)
    ap.add_argument("--style", default=None, help="style pack (engines/forge/styles.py); default look when omitted")
    ap.add_argument("--frame", choices=["band"], default=None, help="band: the dark title band look (template.FRAMES)")
    ap.add_argument("--best-of", type=int, default=None, help="build N decks and keep the best graded (select.py)")
    a = ap.parse_args()
    theme = None
    if a.style:
        from engines.forge import styles
        try:
            theme = styles.theme(a.style)
        except KeyError:
            ap.error(f"unknown style {a.style!r}; styles: {', '.join(styles.names())}")
    if a.frame:
        theme = dict(theme or {"palette": "navy"}, frame=a.frame)
    from engines.forge import pick_select as SEL
    n_best = a.best_of or SEL.wanted()
    if n_best > 1:
        r = SEL.best_of(Path(a.brief).read_text(), a.out_dir, n_best, build, slides_wanted=a.slides,
                        density=a.density, design=a.design, theme=theme)
    else:
        r = build(Path(a.brief).read_text(), a.out_dir, a.slides, density=a.density, design=a.design, theme=theme)
    print(json.dumps(r, indent=1, default=str))
