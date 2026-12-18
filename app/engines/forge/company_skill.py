"""The company skill: a client's slide master turned, once, into keyed indexes a deck builder can ask.

Onboarding reads a master (.potx / .pptx) with brand.learn and master_catalog, then `build` writes skill.json (and a
readable SKILL.md) beside the company profile. After that the builder never rescans anything: it asks the skill, and
every answer is one dictionary lookup.

    colors      role -> hex, the chart series order, the negative colour           (from the master's own theme)
    fonts       major / minor
    slide_types key -> the layout to use, the library category and kind to ask, what the slide is for and not for
    layouts     role -> {ltr: [layout names], rtl: [...]}, and name -> its slots
    parts       title, body, source, takeaway, footnote, tracker, kpi...: which layouts hold it, where, how big
    charts      kind -> when to use it, when not to, series limits, labels, the library style it borrows
    icons       concept -> icon name, the style family, and when icons belong on a slide and when they do not
    library     slide_type -> the library slide ids that suit it, best first (the slides stay in the library)
    rules       the template's checkable house rules

Hamza's deck rules are part of the skill: slides are dense reading pages, every title is a full-sentence conclusion,
the outline is dot-dash before any slide is made. Nothing here calls a model.
"""
from __future__ import annotations

import os
import hashlib
import json
import re
from pathlib import Path

VERSION = 1
FILE = "skill.json"
NOTE = "SKILL.md"

# ------------------------------------------------------------------ keys
_ALIASES = {
    "title": "cover", "title_slide": "cover", "front": "cover", "opening": "cover",
    "contents": "agenda", "toc": "agenda", "table_of_contents": "agenda", "agenda_toc": "agenda",
    "divider": "section", "section_divider": "section", "chapter": "section",
    "summary": "exec_summary", "executive_summary": "exec_summary", "exec": "exec_summary", "key_messages": "exec_summary",
    "bullets": "text", "text_layout": "text", "title_text": "text", "narrative": "text",
    "2col": "two_column", "twocol": "two_column", "two_columns": "two_column", "columns": "two_column",
    "side_by_side": "two_column", "pillars": "two_column",
    "graph": "chart", "chart_takeaway": "chart", "chart_with_takeaway": "chart", "exhibit": "chart",
    "grid": "table", "comps": "table", "financials": "table",
    "kpis": "kpi", "kpi_strip": "kpi", "metrics": "kpi", "key_figures": "kpi", "dashboard": "kpi",
    "image": "picture", "photo": "picture", "picture_left": "picture",
    "testimonial": "quote", "callout": "quote",
    "legal": "disclaimer", "disclosure": "disclaimer", "notes_and_sources": "disclaimer",
    "process_flow": "process", "steps": "process", "flow": "process", "chevrons": "process", "how_it_works": "process",
    "timeline_roadmap": "timeline", "roadmap": "timeline", "milestones": "timeline", "history": "timeline",
    "loop": "cycle", "flywheel": "cycle", "circular": "cycle",
    "matrix_framework": "matrix", "swot": "matrix", "2x2": "matrix", "matrix_2x2": "matrix", "framework": "matrix",
    "pyramid_funnel": "funnel", "conversion": "funnel", "pipeline": "funnel",
    "venn_overlap": "venn", "overlap": "venn",
    "gantt_chart": "gantt", "workplan": "gantt", "schedule": "gantt",
    "bar_chart": "bar", "column_chart": "column", "line_chart": "line", "pie_chart": "pie", "donut": "doughnut",
    "bridge": "waterfall", "walk": "waterfall", "football_field": "range", "valuation_range": "range",
    "stacked": "stacked_column", "100_stacked": "pct_stacked_column", "mekko": "marimekko", "market_map": "marimekko",
    "scatterplot": "scatter", "bubble_chart": "bubble", "butterfly": "tornado", "sensitivity": "tornado",
    "combo_chart": "combo", "dual_axis": "combo", "box_plot": "box_summary", "distribution": "histogram",
}


def key_of(text) -> str:
    """The skill's own spelling of a key: lower case, words joined with underscores, a known alias resolved."""
    k = re.sub(r"[^a-z0-9]+", "_", str(text or "").lower()).strip("_")
    if k in _ALIASES:
        return _ALIASES[k]
    if k.endswith("s") and k[:-1] in _ALIASES:
        return _ALIASES[k[:-1]]
    return k


# ------------------------------------------------------------------ slide types
# key: master role that hosts it, library category/kind to ask (library_pick.KINDS), what it is for, what it is not for,
# icons (yes | optional | no) and why
SLIDE_TYPES = {
    "cover": dict(role="cover", cats=[], kind=None, use="The first slide: deck title, subtitle, date.",
                  avoid="Anything with content.", icons="no", why="A cover carries the name and the date, nothing else."),
    "agenda": dict(role="agenda", cats=["agenda_toc"], kind="agenda", use="Three to seven sections, in order.",
                   avoid="Fewer than three sections, or a deck under six slides.", icons="yes",
                   why="One icon per section, beside its number."),
    "section": dict(role="section", cats=[], kind=None, use="A break between parts of a long deck.",
                    avoid="Decks under ten slides.", icons="no", why="A divider is a number and a name."),
    "exec_summary": dict(role="text", cats=["text_layout"], kind="text",
                         use="The answer first: the governing thought and the three to five arguments that carry it.",
                         avoid="A list of topics. Every line is a conclusion with its figure.", icons="no",
                         why="A reading page of conclusions; symbols take room from the figures."),
    "text": dict(role="text", cats=["text_layout"], kind="text", use="One argument with its supporting facts as dash lines.",
                 avoid="A chart or a table would show it better.", icons="no", why="Dense reading text carries no icons."),
    "two_column": dict(role="twocol", cats=["text_layout"], kind="text",
                       use="Two things compared, or an argument beside its evidence.",
                       avoid="More than two sides: use a text layout of three or four blocks.", icons="yes",
                       why="One icon above each side."),
    "chart": dict(role="chart", cats=["chart"], kind=None, use="A message the numbers prove: the title states it, the chart shows it, a takeaway box says why it matters.",
                  avoid="Decoration, or fewer than three data points.", icons="no", why="The data is the picture."),
    "table": dict(role="table", cats=["table"], kind=None, use="Exact figures read across: comps, financials, scorecards.",
                  avoid="A trend a chart would show.", icons="no", why="Figures need alignment, not symbols."),
    "kpi": dict(role="kpi", cats=["chart"], kind=None, use="Three or four headline numbers, each with a one-line reading.",
                avoid="More than four figures: use a table.", icons="yes",
                why="One icon per KPI card naming what the figure measures."),
    "picture": dict(role="picture", cats=[], kind=None, use="A product, place or person the argument needs to see.",
                    avoid="Stock imagery for atmosphere.", icons="no", why="The picture is the visual."),
    "quote": dict(role="quote", cats=[], kind=None, use="One sourced statement from a customer, expert or filing.",
                  avoid="Unattributed or paraphrased quotes.", icons="no", why="Words only."),
    "disclaimer": dict(role="disclaimer", cats=[], kind=None, use="Legal text and sources notes at the end.",
                       avoid="Anything the reader needs to decide.", icons="no", why="Legal text."),
    "process": dict(role="text", cats=["process_flow", "timeline_roadmap"], kind="process",
                    use="Three to six ordered steps where the order is the point.", avoid="Steps with no order.",
                    icons="yes", why="A step icon helps the eye find its place; each step needs a distinct concrete meaning."),
    "timeline": dict(role="text", cats=["timeline_roadmap"], kind="timeline",
                     use="Dated milestones, three to six.", avoid="Undated steps: use a process.", icons="yes",
                     why="One icon per milestone, with its date."),
    "cycle": dict(role="text", cats=["cycle", "process_flow"], kind="cycle", use="A loop where the end feeds the start.",
                  avoid="A sequence that stops.", icons="yes", why="One icon per stage, inside or beside it."),
    "matrix": dict(role="text", cats=["matrix_framework"], kind="matrix", use="Four boxes: SWOT, 2x2 positioning.",
                   avoid="More than four cells.", icons="yes", why="One icon per quadrant, beside its label."),
    "funnel": dict(role="text", cats=["pyramid_funnel"], kind="funnel", use="A narrowing: pipeline, conversion, market sizing.",
                   avoid="Stages that do not narrow.", icons="yes", why="One icon per stage, beside its label."),
    "pyramid": dict(role="text", cats=["pyramid_funnel"], kind="pyramid", use="Layers that build on each other.",
                    avoid="Unordered lists.", icons="yes", why="One icon per layer, beside its label."),
    "venn": dict(role="text", cats=["venn_overlap"], kind="venn", use="Two to four sets and what they share.",
                 avoid="Sets that do not overlap.", icons="no", why="The overlap is the message."),
    "gantt": dict(role="text", cats=["gantt"], kind=None, use="Workstreams against dates.",
                  avoid="Fewer than three workstreams.", icons="no", why="Bars sit on dates; symbols add clutter."),
}
# a role missing from the master falls to the next that can host the slide
_FALLBACK = {"agenda": ("text",), "section": ("cover", "text"), "twocol": ("text",), "chart": ("text",),
             "table": ("text",), "kpi": ("text",), "picture": ("text",), "quote": ("text",), "disclaimer": ("text",),
             "cover": ("text",), "text": ()}

# ------------------------------------------------------------------ charts
# kind: use, avoid, limits, labels. "borrows" is library.STYLE_BORROW's library style type.
CHARTS = {
    "column": dict(use="Compare a measure across a few periods or categories (up to 8).", avoid="More than 12 bars, or parts of a whole.", series=(1, 3), labels="on top of each bar"),
    "bar": dict(use="Rank categories with long names (companies, products, regions).", avoid="Time series: use columns or a line.", series=(1, 2), labels="at the bar end"),
    "stacked_column": dict(use="Composition over time where the total also matters.", avoid="More than 5 segments; segments the reader must compare.", series=(2, 5), labels="inside each segment, total on top"),
    "stacked_bar": dict(use="Composition across categories with long names.", avoid="More than 5 segments.", series=(2, 5), labels="inside each segment"),
    "pct_stacked_column": dict(use="Mix shift over time when the total is not the point.", avoid="When absolute size matters.", series=(2, 5), labels="percentages inside segments"),
    "pct_stacked_bar": dict(use="Mix across categories, share of total.", avoid="When absolute size matters.", series=(2, 5), labels="percentages inside segments"),
    "line": dict(use="A trend over many periods (6 or more), or several trends against each other.", avoid="Fewer than four points; unordered categories.", series=(1, 5), labels="last point and the points the title cites"),
    "area": dict(use="A single cumulative or volume trend.", avoid="Several overlapping series.", series=(1, 1), labels="last point"),
    "stacked_area": dict(use="Composition of a total over a long period.", avoid="Fewer than six periods.", series=(2, 5), labels="end values"),
    "pct_stacked_area": dict(use="Share of a total drifting over a long period.", avoid="Fewer than six periods.", series=(2, 5), labels="end shares"),
    "combo": dict(use="A volume (columns) and a rate or margin (line) on one axis pair.", avoid="Two series of the same unit.", series=(2, 3), labels="both series, units in the legend"),
    "waterfall": dict(use="How a start value becomes an end value: bridges, EBITDA walks, price-volume-mix.", avoid="Steps that do not add up to the end value.", series=(1, 1), labels="every step and both totals"),
    "marimekko": dict(use="Share of a market by segment and by player at once.", avoid="More than 6 columns.", series=(2, 5), labels="segment shares"),
    "scatter": dict(use="Two measures across many entities (growth against margin).", avoid="Fewer than eight points.", series=(1, 1), labels="the outliers the title names"),
    "bubble": dict(use="Scatter with a third measure (size) such as market cap or revenue.", avoid="Fewer than six bubbles.", series=(1, 1), labels="the bubbles the title names"),
    "tornado": dict(use="Sensitivity: which assumption moves the value most.", avoid="Cases that are not ranked by effect.", series=(2, 2), labels="both ends of every bar"),
    "pie": dict(use="One whole split in at most four parts, one part is the point.", avoid="More than four slices; comparing slices across charts.", series=(1, 1), labels="percentages, focus slice highlighted"),
    "doughnut": dict(use="Like a pie, with a total in the middle.", avoid="More than four slices.", series=(1, 1), labels="percentages, total in the middle"),
    "diverging_bar": dict(use="Gains against losses, above and below a baseline.", avoid="All-positive data.", series=(1, 2), labels="at the bar end, sign shown"),
    "histogram": dict(use="The spread of one measure across many observations.", avoid="Fewer than twenty observations.", series=(1, 1), labels="bin counts"),
    "dot_plot": dict(use="Compare a measure across entities when bars would be too heavy.", avoid="One or two entities.", series=(1, 3), labels="the dots the title names"),
    "box_summary": dict(use="Median and range of a measure across groups.", avoid="Groups of fewer than five observations.", series=(1, 1), labels="median and quartiles"),
    "range": dict(use="Valuation ranges side by side: the football field.", avoid="A single point estimate.", series=(1, 1), labels="low and high of every bar, the current price as a line"),
    "stats": dict(use="A stack of summary statistics (mean, median, high, low) beside a table.", avoid="Stand-alone.", series=(1, 1), labels="each statistic"),
}
_CHART_NOTE = ("Colours come from the master: series take the accents in the order given in colors.chart_series, the "
               "negative colour is used only for negative values, no gridlines, data labels on.")

# ------------------------------------------------------------------ icons
ICON_RULES = [
    "Icons only when the user asks for them (the default consulting look numbers steps and cards); then every step, "
    "stage, card, pillar, KPI, quadrant, section and option gets an icon.",
    "Each icon is one concrete object that pictures the idea beside it (truck for delivery, shield for risk, coins for "
    "cost, users for customers, clock for time), and no two icons on a slide are the same.",
    "Find it by searching: skill.icon(meaning) asks the concept table, then the user's icon library, then the built-in "
    "icon set; when nothing names the idea literally, use the nearest concrete object, never a blank.",
    "One style family on a deck (outline or solid), drawn in the first accent colour of the master.",
    "Never put an icon on a chart, a table, a title, a source line, a quote or a cover: there the data or the words are "
    "the picture.",
]
SEARCH_GUIDE = [
    "Slides: name the structure of the message first (process, cycle, timeline, 2x2 matrix, funnel, pyramid, cards, KPI "
    "row, agenda) and count its parts. The shape index files every template by structure and part count (ring|5 is a "
    "round diagram with five places for words, row|4 four slots side by side, col|3 three stacked, grid|4 a 2x2): "
    "skill.templates(type, n) looks it up. Plan the slide with exactly that many parts, short enough for the slots.",
    "Visuals: one exhibit per slide (or two to four small charts side by side when the point rests on several "
    "measures moving together), chosen from the message (the slide types above), never text alone when a process, "
    "cycle, matrix, cards or chart would show it.",
    "Charts: use one only when numbers prove the title, with at least three data points; pick the kind with "
    "skill.chart_for(series, points, intent) and read its use / not line. No chart for one or two numbers (use big "
    "numbers), for exact figures read across (use a table), or for an idea without data (use a diagram).",
    "Icons: skill.icon(meaning) for each part; required on every parallel item, never on charts, tables or covers.",
]
MAX_ICONS = 8
MIN_ICON_GROUP = 2

# ------------------------------------------------------------------ Hamza's deck rules
STANDARDS = [
    "Slides are dense reading pages: lots of text, data and charts, not sparse.",
    "Every title is a full-sentence action title that states the conclusion, no full stop, at most two lines.",
    "The outline is dot-dash first (dots are action titles, dashes are the supporting facts) and is made tight before any slide.",
    "Every exhibit has a source line and a takeaway; every number is sourced.",
    "No contradictions between slides: a figure that appears twice is the same figure.",
]


# ------------------------------------------------------------------ building
def _colors(profile: dict | None) -> dict:
    cols = dict((profile or {}).get("colors") or {})
    series = [k for k in ("accent1", "accent2", "accent3", "accent4", "accent5", "accent6") if k in cols]
    rules = (profile or {}).get("rules") or {}
    neg = rules.get("negative_accent") or None
    if neg and neg in series:
        series.remove(neg)
    elif not neg and len(series) > 1:
        neg = series[-1]                         # no rule: the last accent is kept for negative values
        series = series[:-1]
    return {"roles": cols, "chart_series": series, "negative": neg,
            "text": cols.get("dk1"), "background": cols.get("lt1")}


def _slots(lay) -> dict:
    out: dict = {}
    for s in lay.slots:
        out.setdefault(s.role, []).append({"idx": s.idx, "kind": s.kind, "box": [round(s.x, 3), round(s.y, 3), round(s.w, 3), round(s.h, 3)],
                                           "size": s.size, "name": s.name})
    return out


def _layout_indexes(cat) -> tuple[dict, dict, dict]:
    """roles -> {ltr, rtl}, names -> info, parts -> where each placeholder role lives."""
    roles: dict = {}
    names: dict = {}
    parts: dict = {}
    for lay in cat.layouts:
        if lay.hidden:
            continue
        side = "rtl" if lay.rtl else "ltr"
        if lay.role:
            roles.setdefault(lay.role, {"ltr": [], "rtl": []})[side].append(lay.name)
        names[lay.name] = {"role": lay.role, "rtl": lay.rtl, "master": lay.master_no, "slots": _slots(lay)}
        for srole, items in names[lay.name]["slots"].items():
            e = parts.setdefault(srole, {"layouts": {"ltr": [], "rtl": []}, "box": items[0]["box"], "size": items[0]["size"], "count": {}})
            e["layouts"][side].append(lay.name)
            e["count"][lay.name] = len(items)
    return roles, names, parts


def _library_index(types: dict) -> dict:
    """slide_type -> ids of the library slides that suit it, best first. The slides stay in the library."""
    out: dict = {}
    try:
        from . import kb
        if not kb.available():
            return out
        for key, t in types.items():
            ids: list = []
            for cat in t["cats"]:
                for it in kb.search(category=cat, scope="full_slide", limit=16):
                    if it["id"] not in ids and it.get("usable") != 0 and (it.get("quality") or 5) > 2:
                        ids.append(it["id"])
            if ids:
                out[key] = ids[:24]
    except Exception:  # noqa: BLE001 - a library that cannot be read leaves the lookup to kb.search at query time
        return out
    return out


def _icons_index() -> dict:
    p = Path(__file__).resolve().parent / "data" / "icon_concepts.json"
    try:
        concepts = json.loads(p.read_text("utf-8"))
    except (OSError, ValueError):
        concepts = {}
    return {"concepts": concepts, "rules": ICON_RULES, "max_per_slide": MAX_ICONS, "min_group": MIN_ICON_GROUP,
            "families": ["outline", "solid"], "colour_role": "accent1"}


def _sha(path: str | None) -> str:
    try:
        return hashlib.sha256(Path(str(path)).read_bytes()).hexdigest()[:16]
    except OSError:
        return ""


def build(master: str | None, profile: dict | None = None) -> dict:
    """The skill for one company: from its master (.potx / .pptx / .pptm, or None for a look with no master) and its
    brand profile (colours, fonts, rules, name). Returns the skill dict; save() writes it."""
    from . import master_catalog as MC
    notes: list = []
    roles: dict = {}
    names: dict = {}
    parts: dict = {}
    size = None
    table_style = None
    rtl = False
    if master and Path(master).exists():
        try:
            from .common import open_pptx
            prs = open_pptx(master)
            cat = MC.catalogue(prs)
            roles, names, parts = _layout_indexes(cat)
            size, table_style, rtl = list(cat.size), cat.table_style, cat.has_rtl
        except Exception as e:  # noqa: BLE001 - a master that cannot be read still gives the colours and the indexes
            notes.append(f"The master's layouts could not be read ({type(e).__name__}); the skill holds colours, fonts and the knowledge indexes only.")
    elif master:
        notes.append("The master file is missing; the skill holds colours, fonts and the knowledge indexes only.")
    rules = MC.parse_rules((profile or {}).get("rules_text"))
    prof = dict(profile or {})
    prof["rules"] = rules
    slide_types = {}
    for key, t in SLIDE_TYPES.items():
        host = t["role"]
        chain = (host,) + _FALLBACK.get(host, ())
        got = next((r for r in chain if r in roles), None)
        slide_types[key] = {**{k: v for k, v in t.items() if k != "role"}, "role": host, "layout_role": got,
                            "native": got == host}
        if roles and got is None:
            notes.append(f"The master has no layout for '{key}'.")
    charts = {k: {**c, "series": list(c["series"]), "borrows": _borrow(k), "layout_role": "chart"} for k, c in CHARTS.items()}
    skill = {
        "version": VERSION, "name": (profile or {}).get("name") or "", "source": {"file": Path(master).name if master else "", "sha": _sha(master)},
        "size": size, "rtl": rtl, "table_style": table_style,
        "colors": _colors(prof), "fonts": dict((profile or {}).get("fonts") or {}),
        "layouts": roles, "layout_info": names, "parts": parts, "slide_types": slide_types,
        "charts": {"kinds": charts, "note": _CHART_NOTE}, "icons": _icons_index(),
        "library": _library_index(SLIDE_TYPES), "rules": {k: v for k, v in rules.items() if k != "text"},
        "rules_text": rules.get("text", ""), "standards": STANDARDS, "notes": notes,
    }
    skill["counts"] = {"layouts": len(names), "slide_types": len(slide_types), "parts": len(parts), "chart_kinds": len(charts),
                       "icon_concepts": len(skill["icons"]["concepts"]), "library_keys": len(skill["library"])}
    return skill


def _borrow(kind: str) -> str | None:
    try:
        from .library import STYLE_BORROW
        t, mode = STYLE_BORROW.get(kind, (None, "native"))
        return f"{t} ({mode})" if t else "native"
    except Exception:  # noqa: BLE001
        return None


# ------------------------------------------------------------------ storing
def save(skill: dict, folder: str | Path) -> Path:
    d = Path(folder)
    d.mkdir(parents=True, exist_ok=True)
    p = d / FILE
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(skill, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)
    (d / NOTE).write_text(describe(skill), encoding="utf-8")
    return p


def load(folder: str | Path) -> "Skill | None":
    p = Path(folder) / FILE
    try:
        data = json.loads(p.read_text("utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("version") != VERSION:
        return None
    return Skill(data)


def for_profile(prof: dict | None) -> "Skill | None":
    """The stored skill of a brand profile (the profile's skill file, or skill.json in its folder)."""
    if not prof:
        return None
    for cand in (prof.get("skill"), (Path(prof["template"]).parent / FILE) if prof.get("template") else None):
        if cand and Path(cand).exists():
            return load(Path(cand).parent)
    return None


def active() -> "Skill | None":
    from . import brand
    return for_profile(brand.active())


def build_for_profile(prof: dict, folder: str | Path | None = None) -> dict:
    """Build and store the skill of a brand profile; returns the profile with its "skill" path set."""
    folder = Path(folder) if folder else (Path(prof["template"]).parent if prof.get("template") else None)
    if folder is None:
        from . import brand
        d = brand._safe_dir(prof.get("id"))
        folder = d
    if folder is None:
        return prof
    sk = build(prof.get("template"), prof)
    prof = dict(prof)
    prof["skill"] = str(save(sk, folder))
    return prof


# ------------------------------------------------------------------ asking

# --- learned overrides: a user's or MD's preference, kept beside the skill and applied on top of it (never in the built
# file, so a rebuild from a changed master or library keeps them)
def _ov_path() -> Path:
    return Path(os.environ.get("MESHPOOL_HOME") or Path.home() / ".meshpool") / "company_skill_overrides.json"


def overrides() -> dict:
    try:
        d = json.loads(_ov_path().read_text("utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def learn_override(kind: str, key: str, value) -> dict:
    """kind: "icons" (slide type -> "no"|"yes"), "colors" (role -> hex), "chart" (intent word -> kind), "notes" (list)."""
    d = overrides()
    if kind == "notes":
        d.setdefault("notes", [])
        if value not in d["notes"]:
            d["notes"].append(value)
    else:
        d.setdefault(kind, {})[key] = value
    p = _ov_path(); p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, indent=1), "utf-8")
    return d


def learn_from_request(text: str) -> list[str]:
    """Plain-language comments that carry a lasting preference: "no icons", "always use icons", "primary colour #1A2B3C"."""
    t = str(text or "").lower(); got = []
    if re.search(r"\bno icons\b|\bwithout icons\b|\bremove (all )?(the )?icons\b", t):
        learn_override("icons", "*", "no"); got.append("no icons")
    elif re.search(r"\b(always|more) (use )?icons\b", t):
        learn_override("icons", "*", "yes"); got.append("icons wanted")
    m = re.search(r"(primary|main|accent)\s+colou?r\s*(?:is|to|:)?\s*#?([0-9a-f]{6})\b", t)
    if m:
        learn_override("colors", "primary" if m.group(1) != "accent" else "accent", m.group(2).upper()); got.append("colour " + m.group(2).upper())
    return got


# --- reference pages: worked examples shipped with the app (data/reference_pages.json), the closest one per slide type
_REF: list | None = None


def reference_pages() -> list:
    global _REF
    if _REF is None:
        try:
            _REF = json.loads((Path(__file__).parent / "data" / "reference_pages.json").read_text("utf-8"))
        except (OSError, ValueError):
            _REF = []
    return _REF


def example(slide_type: str, text: str = "") -> dict | None:
    """The closest reference page for a slide type: same type first, then the most words in common with `text`, then the
    densest. {"deck", "page", "type", "title", "layout": "kind WxH at x,y: text; ..."}. None when the set is empty."""
    t = key_of(slide_type)
    pool = [r for r in reference_pages() if r["type"] == t] or [r for r in reference_pages() if r["type"] == "chart"]
    if not pool:
        return None
    w = set(re.findall(r"[a-z]{4,}", str(text).lower()))
    best = max(pool, key=lambda r: (len(w & set(re.findall(r"[a-z]{4,}", r["title"].lower()))), r["words"]))
    lay = "; ".join(f"{x['kind']} {x['w']}x{x['h']} at {x['x']},{x['y']}" + (f": {x['text'][:40]}" if x["text"] else "")
                    for x in best["shapes"][:10])
    return {"deck": best["deck"], "page": best["page"], "type": best["type"], "title": best["title"], "words": best["words"],
            "layout": lay}


class Skill:
    """Keyed lookups over a built skill. Every method is a dictionary get plus, at most, one library query."""

    def __init__(self, data: dict):
        self.d = data

    # --- plain lookups
    def color(self, role: str) -> str | None:
        return self.d["colors"]["roles"].get(role)

    def series_colors(self, n: int | None = None) -> list:
        s = [self.color(r) for r in self.d["colors"]["chart_series"]]
        return s[:n] if n else s

    def slide_type(self, key) -> dict | None:
        return self.d["slide_types"].get(key_of(key))

    def layout(self, key, rtl: bool = False) -> str | None:
        """The layout name for a slide type (or a master role). Arabic decks get the right-to-left layout when the
        master has one."""
        k = key_of(key)
        t = self.d["slide_types"].get(k)
        role = (t or {}).get("layout_role") or k
        got = self.d["layouts"].get(role)
        if not got:
            return None
        names = (got["rtl"] or got["ltr"]) if rtl else (got["ltr"] or got["rtl"])
        return names[0] if names else None

    def part(self, key) -> dict | None:
        return self.d["parts"].get(key_of(key))

    def slots(self, layout_name: str) -> dict:
        return (self.d["layout_info"].get(layout_name) or {}).get("slots", {})

    def chart(self, key) -> dict | None:
        return self.d["charts"]["kinds"].get(key_of(key))

    def chart_for(self, n_series: int = 1, n_points: int = 0, intent: str = "") -> str:
        """The chart kind for a message, by intent words first, then by the data's shape."""
        words = key_of(intent)
        for k in self.d["charts"]["kinds"]:
            if k in words.split("_") or k == words:
                return k
        pairs = {"bridge": "waterfall", "walk": "waterfall", "valuation": "range", "share": "pie", "mix": "pct_stacked_column",
                 "composition": "stacked_column", "trend": "line", "rank": "bar", "sensitivity": "tornado", "growth": "column",
                 "margin": "combo", "market": "marimekko", "distribution": "histogram", "correlation": "scatter"}
        for w, k in pairs.items():
            if w in words:
                return k
        if n_points >= 7 and n_series <= 5:
            return "line"
        return "column" if n_series <= 1 else "stacked_column"

    # --- icons
    def icon(self, meaning: str) -> dict | None:
        """{"concept", "name", "source"} for a meaning, or None when nothing honest fits (then use no icon). The skill's
        own concept table answers first (one lookup), then the icon library's search by meaning."""
        k = re.sub(r"[^a-z0-9 ]+", " ", str(meaning or "").lower()).strip()
        if not k:
            return None
        concepts = self.d["icons"]["concepts"]
        for cand in [k] + [w for w in k.split() if len(w) > 2]:
            if cand in concepts:
                return {"concept": cand, "name": concepts[cand], "source": "concepts"}
        try:
            from . import library
            row = library.icon_search(k)
        except Exception:  # noqa: BLE001 - no library: no icon
            row = None
        if row:
            return {"concept": k, "name": row.get("name") or row.get("file"), "source": "library", "file": row.get("file")}
        try:                                               # 0.0.33: the built-in icon set, then the nearest object
            from . import render as R
            got = R.icon_for_meaning(k) or R.nearest_icon(k)
        except Exception:                                  # noqa: BLE001
            got = None
        if got:
            return {"concept": k, "name": got, "source": "builtin"}
        return None

    def icons_ok(self, slide_type, n_items: int = 0, meanings: list | None = None) -> tuple[bool, str]:
        """Whether icons belong on this slide, and why."""
        t = self.slide_type(slide_type)
        if not t:
            return False, "Unknown slide type: no icons."
        if t["icons"] == "no":
            return False, t["why"]
        if n_items and n_items > self.d["icons"]["max_per_slide"]:
            return False, f"More than {self.d['icons']['max_per_slide']} items: split the slide, then one icon each."
        return True, t["why"]                              # 0.0.33: required; icon() always finds the nearest object

    # --- library
    def library(self, key, limit: int = 8) -> list:
        """Library slide ids for a slide type, best first (the keyed index, else a live library query)."""
        k = key_of(key)
        ids = list(self.d["library"].get(k, []))
        if not ids:
            t = self.d["slide_types"].get(k)
            if t:
                try:
                    from . import kb
                    for cat in t["cats"]:
                        ids += [i["id"] for i in kb.search(category=cat, scope="full_slide", limit=limit)]
                except Exception as e:  # noqa: BLE001
                    from meshpool_harness.core.swallowed import swallowed
                    swallowed(e, "company_skill.library_ids")
        return ids[:limit]

    def templates(self, key, n: int, limit: int = 6) -> list:
        """Template slides from the shape index that hold this slide type with n parts (one lookup per structure):
        [{"id", "key", "category", "quality"}], best first. engines/forge/library_index.py."""
        try:
            from . import library_index as LX
            return LX.search(key_of(key), int(n), limit)
        except Exception:                                  # noqa: BLE001 - no library: no templates
            return []

    # --- one slide
    def plan(self, spec: dict, rtl: bool = False) -> dict:
        """What to use for a slide: its type, layout, library candidates, chart advice and icon decision.
        spec: slide_type (or archetype / kind), title, chart_kind, n_series, n_points, n_items, meanings."""
        stype = key_of(spec.get("slide_type") or spec.get("archetype") or spec.get("kind") or "text")
        if stype not in self.d["slide_types"]:
            ck = self.chart(stype)
            stype = "chart" if ck else "text"
        warnings: list = []
        t = self.d["slide_types"][stype]
        lay = self.layout(stype, rtl)
        if not lay and self.d["layouts"]:
            warnings.append(f"The master has no layout for '{stype}'.")
        out = {"slide_type": stype, "layout": lay, "slots": self.slots(lay) if lay else {}, "use": t["use"], "avoid": t["avoid"],
               "library": self.library(stype), "library_kind": t["kind"]}
        if spec.get("n_items"):
            out["templates"] = [x["id"] for x in self.templates(stype, int(spec["n_items"]))]
        if stype in ("chart", "kpi") or spec.get("chart_kind"):
            ck = spec.get("chart_kind") or self.chart_for(int(spec.get("n_series") or 1), int(spec.get("n_points") or 0), str(spec.get("intent") or ""))
            c = self.chart(ck)
            if c:
                n = int(spec.get("n_series") or 0)
                if n and not c["series"][0] <= n <= c["series"][1]:
                    warnings.append(f"A {ck} chart takes {c['series'][0]} to {c['series'][1]} series; this has {n}.")
                out["chart"] = {"kind": key_of(ck), **{k: c[k] for k in ("use", "avoid", "labels", "borrows")}, "colors": self.series_colors(max(n, 1))}
            else:
                warnings.append(f"Unknown chart kind '{ck}'.")
        ok, why = self.icons_ok(stype, int(spec.get("n_items") or 0), spec.get("meanings"))
        ov_ = overrides().get("icons") or {}
        if ov_.get(stype) == "no" or ov_.get("*") == "no":
            ok, why = False, "The client asked for no icons."
        out["icons"] = {"allowed": ok, "why": why}
        if ok and spec.get("meanings"):
            out["icons"]["items"] = [self.icon(m) for m in spec["meanings"]]
        if spec.get("title") and not _action_title(str(spec["title"])):
            warnings.append("The title is a topic label; state the conclusion as a full sentence.")
        out["warnings"] = warnings
        return out

    def summary(self) -> dict:
        d = self.d
        return {"name": d["name"], "source": d["source"], "counts": d["counts"], "rtl": d["rtl"], "colors": d["colors"],
                "fonts": d["fonts"], "slide_types": {k: {"layout": self.layout(k), "icons": v["icons"], "native": v["native"]} for k, v in d["slide_types"].items()},
                "notes": d["notes"]}

    def brief(self) -> str:
        """The skill in the words a deck builder reads before it plans: colours, layouts per slide type, chart and icon rules."""
        return describe(self.d)


def _action_title(t: str) -> bool:
    w = t.split()
    return len(w) >= 6 and not t.rstrip().endswith(":")


def describe(sk: dict) -> str:
    L = [f"# Company skill: {sk.get('name') or 'company'}", "", "Ask this skill before planning a slide. Keys are exact; every answer is a lookup.", ""]
    L += ["## Standards", *[f"- {s}" for s in sk["standards"]], ""]
    c = sk["colors"]
    L += ["## Look", f"- Chart series, in order: {', '.join(c['chart_series'])}. Negative: {c['negative']}.",
          f"- Fonts: {sk['fonts'].get('major', '')} (headings), {sk['fonts'].get('minor', '')} (body).", ""]
    L += ["## Slide types (key: layout, library kind, icons)"]
    for k, t in sk["slide_types"].items():
        lay = (sk["layouts"].get(t["layout_role"] or "") or {}).get("ltr") or []
        L.append(f"- {k}: layout {lay[0] if lay else 'none in the master'}; library {', '.join(t['cats']) or 'none'}; icons {t['icons']}. Use: {t['use']} Not: {t['avoid']}")
    L += ["", "## Charts (kind: use / not)"]
    for k, ch in sk["charts"]["kinds"].items():
        L.append(f"- {k}: {ch['use']} Not: {ch['avoid']}")
    L += ["", "## Icons", *[f"- {r}" for r in sk["icons"]["rules"]], ""]
    L += ["## How to search", *[f"- {r}" for r in SEARCH_GUIDE], ""]
    if sk.get("rules_text"):
        L += ["## The company's own rules", sk["rules_text"][:3000], ""]
    return "\n".join(L)
