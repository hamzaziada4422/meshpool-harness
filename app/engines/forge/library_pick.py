"""The slide planner's library step: a slide whose structure a layout in the user's slide library shows (a funnel, a
pyramid, a cycle, a numbered process) is drawn from that layout, natively and in the deck's theme (component.py),
with the slide's own words in its slots. The slide as written stays as the fallback: when the library is off, holds
no fitting layout, or the layout cannot be drawn, the slide is drawn exactly as before.

How a layout is read (structure): its text shapes, without its title, its "Keywords:" line and footer text, are
grouped into series: shapes of one type size in a row (same top or middle) or a column (same left or centre),
spaced apart. Series of the same length whose members line up form units (one per step or stage). A slide with N
items takes a layout with series of exactly N members: the series with the most room holds each item's text, a
shorter one its name (and value), a series of numbers ("01", "Step 1") is numbered. A layout is chosen only when
it holds no picture (pictures are not drawn, and a layout built around them would show holes), every text fits its shape at the type size the layout gets on the page (never cut), it fills at least two thirds of
the space's width and height and what shows on it (the texts, shapes that stand off the page) spans at least 75% of
its height and 60% of its width (an emptier page fails the empty-space checks), it was not used on another
slide of the deck, and its own words (title, keywords, file) say it is that kind of layout. Among those, the one
whose words share the most with the slide's title, then the best scored, wins; ties go by id, so the same deck
always gets the same layouts.

A layout that fits is then drawn alone and measured against the engine's own drawing of the same slide
(libcheck.py): it is used only when it passes every check the native slide passes, has no decorative arrow against
the diagram's order, no gray or ghost-tint template leftovers, no more empty space and type sizes inside the deck's
scale; otherwise the next fitting layout is tried, then the native slide is kept (MH_LIBRARY_CHECK=0 skips the
measuring). A TAM, SAM and SOM funnel is drawn as the native market sizing diagram, never from the library.

MH_LIBRARY_PICK=0 turns the step off. Nothing about the layout (its id, file or name) is written into the deck.
"""
from __future__ import annotations

import os
import re
import threading

from . import kb
from .quadrants import is_matrix
from meshpool_harness.core.swallowed import swallowed

EMU = 914400
NUM = re.compile(r"(?i)^\s*(?:(?:step|phase|stage|no\.?|#)\s*)?0?\d{1,2}\s*[.:)]?\s*$")
KEYWORDS = re.compile(r"(?i)^\s*(?:keywords?|tags?)\s*:")
# slide kind -> (library categories, words an item of that kind carries in its title, keywords or file name)
KINDS = {"funnel": (("pyramid_funnel",), r"funnel"),
         "pyramid": (("pyramid_funnel",), r"pyramid|layer|stack"),
         "cycle": (("cycle", "process_flow"), r"cycl|circ|loop|flywheel"),
         "process": (("process_flow", "timeline_roadmap"), r"process|step|phase|stage|flow|chevron"),
         # Text-only structures. A gantt (bars sit on dates) and a table (figures, alignment, a source per cell) are NOT
         # here on purpose: a layout fills words, never positions or numbers, so a library gantt would keep the
         # template's bars and a library table would lose the engine's own number formatting and checks.
         "timeline": (("timeline_roadmap",), r"timeline|roadmap|milestone|history|year|phase|stage|step|plan"),
         "matrix": (("matrix_framework",), r"matrix|swot|quadrant|block|2x2|framework|area"),
         "venn": (("venn_overlap",), r"venn|intersect|overlap|common|aspect|values|circle"),
         # a vertical list of text blocks (labelled "col<N>" by testkit/library_label.py) also lists sections
         "agenda": (("agenda_toc", "text_layout"), r"agenda|contents|schedule|toc|\bcol\d"),
         # two to four text blocks side by side ("three pillars", "key messages", "options"): any text layout
         "text": (("text_layout",), r"."),
         # 0.0.33: an executive summary's points as a list of blocks, a closing slide's next steps as a row of steps
         "summary": (("text_layout", "agenda_toc"), r"."),
         "next_steps": (("process_flow", "timeline_roadmap", "text_layout"), r"."),
         # 0.0.34: a slide of two to five headline figures: each figure's value heads a template block, its label
         # below it; the slide's words sit beside or under the layout
         "figures": (("text_layout", "process_flow", "matrix_framework", "other", "shape_basic"), r".")}
# each kind added after the first eight has its own switch, MH_LIBRARY_KIND_<NAME>=0 turns it off
# 0.0.34: list kinds that may also be drawn as a shape diagram with its points numbered beside it
STEPS_KINDS = ("figures", "summary", "next_steps", "text", "agenda")
KIND_SWITCH = {"text": "TEXT_LAYOUT", "timeline_part": "TIMELINE_PART", "agenda_list": "AGENDA_TOC",
               "summary": "EXEC_SUMMARY", "next_steps": "NEXT_STEPS", "figures": "FIGURES"}
# library items that drew badly with real content (see testkit/forge_pick_kinds.py): never picked. Pruned with
# testkit/library_winrate.py: an item tried at least 10 times that never won (Dec 2026, docs/deck-engine/library-report.md)
# 0.0.34: templates whose picture is a grid of 100 cells per figure. Drawn with real shares: the first round(share x
# cells) cells of each grid take the accent colour, the rest a quiet tint (component.data_fill), so the template
# shows the slide's own numbers, never the template's. order: how the cells fill (rows from the bottom, or columns
# from the left); cols: figures the template holds (a template with more grids than shares drops the extra ones)
RTL = re.compile(r"[\u0590-\u08FF\uFB1D-\uFDFF\uFE70-\uFEFF]")
DATA_GRIDS = {"ing_01_thinkcell_template_infographics_numbers_infog_s005": {"order": "bottom_up", "cols": 3}}
DENY: set = {
    "ing_shapes_diagrams_s061", "ing_shapes_diagrams_s052",                                    # a radial ring: step 1 landed on the ring, not on a label
    "ing_01_thinkcell_template_matrices_swot_analyses_mat_s002",   # 20 tries: gray template decoration
    "ing_shapes_diagrams_s053",        # 0.0.33: a 3-step cycle's middle label drawn white on the wheel's white hub
    "ing_01_thinkcell_template_diagrams_pyramids_core_ele_s011",   # a pyramid drawn without its pyramid: five lines on a slant
    "ing_01_thinkcell_template_useful_elements_diagrams_c_s005_d8e1f0",   # labels curved round a ring, piled in its middle
}
# 0.0.34: layouts whose shape carries a meaning of its own, kept off kinds that do not have it
_OFF = r"pyramid|funnel|team|contact|introduc|portrait|photo|picture|people|quote|testimon|org ?chart|hierarch"
OFF_MEANING = {"summary": re.compile(_OFF, re.I), "figures": re.compile(_OFF + r"|swot|matri|timeline|roadmap", re.I),
               "text": re.compile(_OFF, re.I), "next_steps": re.compile(_OFF, re.I),
               "agenda": re.compile(_OFF, re.I)}
# how many sets, sections or points a kind takes: the library holds layouts of those sizes only
SIZES = {"figures": (2, 6), "timeline": (3, 8), "matrix": (4, 4), "venn": (2, 4), "agenda": (3, 8), "text": (2, 8), "summary": (3, 6),
         "next_steps": (3, 6)}                     # two steps in a five-tier funnel left three tiers with nothing to say
DATEY = re.compile(r"(?i)^\s*(?:(?:19|20)\d{2}\b|q[1-4]\b|h[12]\b|fy\s?\d{2,4}|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b"
                   r"|(?:week|month|day|year)\s?\d+|(?:phase|stage|wave)\s?\d+\b)")
CONTENT_KEYS = ("stages", "levels", "steps", "parts", "layout", "look", "center", "hub", "spokes", "chart", "table",
                "blocks", "takeaway", "bullets", "sets", "overlap", "sections")
_STRUCT: dict = {}


class _Trial(threading.local):
    """Per thread: libcheck draws slides alone to measure them (depth > 0: no library step inside those), on the deck's
    own template (set by render._render while it plans its deck, then dropped). Process-wide, one chat's deck turned the
    library step off for another's, and a later deck was measured on an earlier deck's template (gone by then)."""

    def __init__(self):
        self.d = {"depth": 0}

    def get(self, k, default=None):
        return self.d.get(k, default)

    def __getitem__(self, k):
        return self.d[k]

    def __setitem__(self, k, v):
        self.d[k] = v

    def pop(self, k, default=None):
        return self.d.pop(k, default)


TRIAL = _Trial()
# layouts checked per slide (each is drawn and compared) before the native slide is kept; 0.0.34: 12, as every
# library is now searched (MH_LIBRARY_TRIES sets it)
TRIES = int(os.environ.get("MH_LIBRARY_TRIES", "12") or 12)
LAST: list = []                        # (slide title, item, why it lost) of the last deck: what prefer decided


def kind_on(name: str) -> bool:
    """A kind added after the first eight, unless its switch MH_LIBRARY_KIND_<NAME> is 0."""
    sw = KIND_SWITCH.get(name)
    return not sw or os.environ.get(f"MH_LIBRARY_KIND_{sw}", "1") != "0"


def on() -> bool:
    return os.environ.get("MH_LIBRARY_PICK", "1") != "0" and kb.available() and not TRIAL.get("depth")


# ------------------------------------------------------------------ what a slide holds
def _t(v) -> str:
    if isinstance(v, dict):
        v = v.get("text") or v.get("title") or v.get("label") or ""
    return re.sub(r"\s+", " ", str(v or "")).strip()


# what of a slide is not words on it: how it is drawn, where a figure comes from, what the speaker says. "center": a
# loop's hub, which the title already names
_NOT_WORDS = {"archetype", "type", "layout", "icon", "icons", "prov", "source", "sources", "notes", "node", "look", "style",
              "alternatives", "alt_visuals", "id", "fact", "facts", "kind", "library", "fallback", "center", "chart", "color",
              "colour", "tone", "emphasis", "visual", "variant", "size", "width", "height", "fmt", "format", "item", "own",
              "even", "nums", "no", "region", "text_place", "icon_items", "_asset", "adapt", "image", "alt", "archetype_hint",
              "rule", "span", "rows_h", "orientation", "direction", "weight", "align", "role", "status", "footnotes"}


def _words_on(v) -> list[str]:
    """The texts of a slide or part that a reader sees, one per field."""
    if isinstance(v, dict):
        if v.get("type") == "chart":
            return []
        return [x for k, w in v.items() if str(k) not in _NOT_WORDS and not str(k).startswith("_") for x in _words_on(w)]
    if isinstance(v, (list, tuple)):
        return [x for w in v for x in _words_on(w)]
    if isinstance(v, bool) or v is None:
        return []
    return [str(v)] if str(v).strip() else []


def said(s: dict) -> dict:
    """The slide without the one label a layout has no place for: the name over a challenge matrix's first column
    ("Risk"), which its title already gives. Every other column's name goes in front of its words (units_of)."""
    if s.get("archetype") == "challenge_matrix" and isinstance(s.get("columns"), list):
        return {**s, "columns": s["columns"][1:]}
    return s


_DRAWN = ("title", "subtitle", "heading", "slots", "steps", "takeaway", "bullets", "footnotes", "source", "share_words")


def shown(lib: dict) -> dict:
    """What a library page draws of a slide. The rest of the slide travels with it unseen: a summary's figures and its
    "Decision today" bar were counted as kept while the page showed neither."""
    return {k: lib[k] for k in _DRAWN if k in lib}


def drops(whole, drawn) -> list[str]:
    """The texts of `whole` (a slide or part as written) that `drawn` (what a library page was given of it) does not
    hold. A four-step plan lost its dates, figures, points and takeaway to a row of four arrows (0.0.52)."""
    def toks(x):
        return re.findall(r"[^\W_]+", x.lower())
    if isinstance(drawn, dict) and "slots" in drawn:
        drawn = shown(drawn)
    have = {w for x in _words_on(drawn) for w in toks(x)}
    out = []
    for x in _words_on(whole):
        ws = toks(x)
        gone = [w for w in ws if w not in have]
        if gone and (len(gone) > 0.3 * len(ws) or any(w[0].isdigit() for w in gone)):
            out.append(x)
    return out


def units_of(s: dict):
    """(kind, units [{"head", "value", "body", "prov"}], side {"takeaway", "bullets"}) of a slide the library can
    draw, or None."""
    a = s.get("archetype")
    side = {"takeaway": s.get("takeaway"), "bullets": s.get("bullets")}

    def items(lst, head, body):
        out = []
        for it in lst or []:
            if not isinstance(it, dict):
                it = {head: str(it)}
            out.append({"head": _t(it.get(head) or it.get("title") or it.get("label")),
                        "value": _t(it.get("value")) if it.get("value") not in (None, "") else "",
                        "body": _t(it.get(body) or it.get("detail")), "prov": it.get("prov"),
                        "icon": it.get("icon") if isinstance(it.get("icon"), str) else None})
        return out
    if a == "venn" and not s.get("fixed"):                 # the sets and what they share, in this order
        sets = items(s.get("sets"), "title", "text")
        ov = s.get("overlap")
        if isinstance(ov, dict) and (_t(ov.get("title")) or _t(ov.get("text"))):
            h_, l_ = _t(ov.get("title")), _t(ov.get("text"))   # what the sets share is not one more circle: beside them
            return "venn", sets, dict(side, takeaway={"text": ": ".join(x for x in (h_, l_) if x), "prov": ov.get("prov")})
        return "venn", sets, side
    if a == "challenge_matrix" and kind_on("text"):         # each row a block: what it is over what each column says of it
        cols = [_t(c) for c in s.get("columns") or []]
        blocks = []
        for row in s.get("rows") or []:
            row = row if isinstance(row, dict) else {"label": str(row)}
            said_ = []
            for j, c in enumerate(row.get("cells") or []):
                c = c if isinstance(c, dict) else {"lead": str(c)}
                ls = [x for x in [_t(c.get("lead") or c.get("text"))] + [_t(b) for b in c.get("bullets") or []] if x]
                if ls and j + 1 < len(cols) and cols[j + 1]:
                    ls[0] = f"**{cols[j + 1]}:** {ls[0]}"
                said_ += ls
            blocks.append({"head": _t(row.get("label") or row.get("title")), "value": "", "body": "\n".join(said_),
                           "prov": row.get("prov"), "icon": row.get("icon") if isinstance(row.get("icon"), str) else None})
        return "text", blocks, side
    if a == "executive_summary" and kind_on("summary"):    # each point's lead over its support; the metrics beside
        pts = [p for p in s.get("points") or [] if isinstance(p, dict)]
        units = [{"head": _t(p.get("lead") or p.get("title")), "value": "",
                  "body": "\n".join(_t(b) for b in p.get("bullets") or [] if _t(b)) or _t(p.get("text")),
                  "prov": p.get("prov"), "icon": p.get("icon") if isinstance(p.get("icon"), str) else None}
                 for p in pts]
        mets = [f"{_t(m.get('value'))}: {_t(m.get('label'))}" for m in s.get("metrics") or []
                if isinstance(m, dict) and _t(m.get("value"))][:3]
        return "summary", units, {"takeaway": None, "bullets": mets}
    if a == "closing" and kind_on("next_steps") and s.get("steps") and not any(   # owners and dates: the native
            isinstance(st, dict) and (st.get("owner") or st.get("timing") or st.get("date"))   # action plan has
            for st in s.get("steps")):                                                  # their columns
        units = [{"head": _t(st.get("action") or st.get("title")), "value": "",
                  "body": _t(st.get("detail") or st.get("text")), "prov": st.get("prov"),
                  "icon": st.get("icon") if isinstance(st.get("icon"), str) else None}
                 for st in s.get("steps") or [] if isinstance(st, dict)]
        return "next_steps", units, {"takeaway": None, "bullets": []}
    secs = [x for x in s.get("sections") or [] if isinstance(x, dict)]
    if a == "agenda" and not s.get("current") and not (secs and all(x.get("page") for x in secs)):
        return "agenda", items(s.get("sections"), "title", "detail"), side   # a tracker, or rows with their page
        # numbers (the native agenda shows each short name and its page; a template has no page slot), stays native
    if a == "funnel":
        return "funnel", items(s.get("stages"), "label", "text"), side
    if a == "pyramid":
        return "pyramid", items(s.get("levels"), "title", "text"), side
    if a == "cycle" and (not s.get("center") or os.environ.get("MH_LIBRARY_CYCLE_HUB", "1") != "0"):
        # 0.0.34: a cycle with a hub label ("Water cycle") also takes a ring template; the hub goes beside it as the
        # takeaway when the slide has none (the title already names the loop)
        hub = _t(s.get("center"))
        if hub and not _t(side.get("takeaway")) and not side.get("bullets"):
            side = dict(side, takeaway=None)
        return "cycle", items(s.get("steps"), "title", "text"), side
    if a == "grid":
        parts = [_as_drawn(p) for p in s.get("parts") or [] if isinstance(p, dict)]
        if any(p.get("type") == "stats" and str(p.get("style") or "").strip() for p in s.get("parts") or []
               if isinstance(p, dict)):
            return None                                    # figures the writer asked to draw a set way (rings,
        proc = [p for p in parts if p.get("type") == "process"]
        rest = [p for p in parts if p.get("type") != "process"]
        # 0.0.33: a process beside a callout and a few figures (the usual mixed slide) also takes a library layout;
        # the figures become side bullets ("97%: of Earth's water ..."), so templates are used, not only for pure slides
        if len(proc) == 1 and len(rest) <= 2 and all(p.get("type") in ("text", "callout", "stats") for p in rest) \
                and sum(p.get("type") == "stats" for p in rest) <= 1:
            tk_, bl_ = None, []
            for r_ in rest:
                h_, l_ = _t(r_.get("heading")), _t(r_.get("lead") or r_.get("text"))
                if h_ and tk_ is None and not (r_.get("type") != "stats" and l_):    # its heading heads the notes
                    tk_ = {"text": h_, "prov": r_.get("prov")}
                if r_.get("type") == "stats":
                    bl_ += [f"{_t(i.get('value'))}: {_t(i.get('label'))}" for i in r_.get("items") or []
                            if isinstance(i, dict) and (_t(i.get("value")) or _t(i.get("label")))][:3]
                else:
                    if tk_ is None and _t(r_.get("lead") or r_.get("text")):
                        tk_ = {"text": f"{h_}: {l_}" if h_ else l_, "prov": r_.get("prov")}
                    bl_ += [b_ for b_ in r_.get("bullets") or []]
            side = {"takeaway": tk_, "bullets": bl_[:4], "heading": _t(proc[0].get("heading"))}
            steps = items(proc[0].get("steps"), "title", "text")
            dated = bool(steps) and all(DATEY.match(u["head"] or "") for u in steps)
            return ("timeline" if dated else "process"), steps, side
        tl = [p for p in parts if p.get("type") == "timeline"]
        side_p = [p for p in parts if p.get("type") != "timeline"]
        if len(tl) == 1 and not proc and len(side_p) <= 1 and all(p.get("type") in ("text", "callout", "stats")
                                                                   for p in side_p) \
                and kind_on("timeline_part"):                # a roadmap part: each milestone's date, then what happens
            if side_p and side_p[0].get("type") == "stats":  # figures beside a roadmap: its notes, value first
                side = {"takeaway": None,
                        "bullets": [f"{_t(i.get('value'))}: {_t(i.get('label'))}" for i in side_p[0].get("items") or []
                                    if isinstance(i, dict) and _t(i.get("value"))][:4]}
            elif side_p:
                side = {"takeaway": {"text": _t(side_p[0].get("lead") or side_p[0].get("text") or ""),
                                     "prov": side_p[0].get("prov")},
                        "bullets": side_p[0].get("bullets") or []}
            else:
                side = {"takeaway": None, "bullets": []}
            if side_p and _t(side_p[0].get("heading")):      # the notes' own heading heads them
                h_, l_ = _t(side_p[0].get("heading")), _t(side.get("takeaway"))
                side["takeaway"] = {"text": f"{h_}: {l_}" if l_ else h_, "prov": side_p[0].get("prov")}
            side["heading"] = _t(tl[0].get("heading"))
            ms = [m for m in tl[0].get("milestones") or [] if isinstance(m, dict)]
            steps = [{"head": _t(m.get("date") or m.get("when")), "value": "",
                      "body": ": ".join(dict.fromkeys(t_ for t_ in (_t(m.get("label") or m.get("title")), _t(m.get("text"))) if t_)),
                      "prov": m.get("prov")}
                     for m in ms]
            if steps and all(DATEY.match(u["head"] or "") for u in steps):
                return "timeline", steps, side
        sh = _share_units(s, parts) if os.environ.get("MH_LIBRARY_SHARE_FIGS", "1") != "0" else None
        if sh and kind_on("figures"):                      # 0.0.34: shares of one whole (ocean / fresh, the
            return sh                                      # stores of fresh water) as a figures template
        figs = [p for p in parts if p.get("type") == "stats"]
        words_ = [p for p in parts if p.get("type") in ("text", "callout", "label_rows")]
        if len(figs) == 1 and len(figs) + len(words_) == len(parts) and len(words_) <= 1 and kind_on("figures"):
            its = [i for i in figs[0].get("items") or [] if isinstance(i, dict) and _t(i.get("value"))]
            units = [{"head": _t(i.get("label") or i.get("text")), "value": _t(i.get("value")), "body": "",
                      "prov": i.get("prov") or figs[0].get("prov"),
                      "icon": i.get("icon") if isinstance(i.get("icon"), str) else None} for i in its]
            if words_ and words_[0].get("type") == "label_rows":    # labelled rows beside the figures: bullets
                rows = [r for r in words_[0].get("rows") or [] if isinstance(r, dict)]
                side = {"takeaway": None, "bullets": [{"text": f"**{_t(r.get('label'))}:** {_t(r.get('text'))}",
                                                       "prov": r.get("prov") or words_[0].get("prov")}
                                                      for r in rows if _t(r.get("text"))][:4]}
            elif words_:
                w0 = words_[0]
                lead = _t(w0.get("lead") or w0.get("text") or w0.get("heading"))
                side = {"takeaway": {"text": lead, "prov": w0.get("prov")} if lead else None,
                        "bullets": list(w0.get("bullets") or [])[:4]}
            else:
                side = {"takeaway": None, "bullets": []}
            if units:
                return "figures", units, dict(side, heading=_t(figs[0].get("heading")))
        if 2 <= len(parts) <= 4 and all(p.get("type") == "stats" and p.get("heading") for p in parts) \
                and s.get("layout") in ("halves", "thirds", "quarters") and kind_on("text") \
                and os.environ.get("MH_LIBRARY_KPI_BLOCKS", "1") != "0":   # a dashboard of headed figure groups:
            blocks = []                                                    # one text block per group, its figures
            for p_ in parts:                                               # as lines, value first
                its = [i for i in p_.get("items") or [] if isinstance(i, dict) and _t(i.get("value"))]
                blocks.append({"head": _t(p_.get("heading")), "value": "",
                               "body": "\n".join(f"**{_t(i.get('value'))}** {_t(i.get('label'))}" for i in its),
                               "prov": p_.get("prov") or (its[0].get("prov") if its else None)})
            if all(b["body"] for b in blocks):
                return "text", blocks, {"takeaway": None, "bullets": []}
        if len(parts) == 1 and parts[0].get("type") == "badge_list" and kind_on("text") \
                and os.environ.get("MH_LIBRARY_KPI_BLOCKS", "1") != "0":   # a list of named actions with icons
            its = [i for i in parts[0].get("items") or [] if isinstance(i, dict) and _t(i.get("title"))]
            if 2 <= len(its) <= SIZES["text"][1]:
                return "text", [{"head": _t(i.get("title")), "value": "", "body": _t(i.get("text")),
                                 "prov": i.get("prov") or parts[0].get("prov"),
                                 "icon": i.get("icon") if isinstance(i.get("icon"), str) else None} for i in its], \
                    {"takeaway": None, "bullets": [], "heading": _t(parts[0].get("heading"))}
        quad = [p for p in parts if p.get("type") in ("text", "callout")]
        if 2 <= len(parts) <= 4 and len(quad) == len(parts) and kind_on("text") and not (
                is_matrix(s, parts)) \
                and s.get("layout") in ("halves", "thirds", "quarters") and not _team(quad):   # blocks side by side
            blocks = []
            for p_ in quad:
                bl = [_t(b) for b in p_.get("bullets") or []]
                head = _t(p_.get("heading") or p_.get("title") or p_.get("lead"))
                lead = _t(p_.get("lead")) if _t(p_.get("heading") or p_.get("title")) else ""
                body = "\n".join(x for x in [lead] + bl if x) or (_t(p_.get("text")) if head != _t(p_.get("text"))
                                                                   else "")
                blocks.append({"head": head, "value": "", "body": body, "prov": p_.get("prov"),
                               "icon": p_.get("icon") if isinstance(p_.get("icon"), str) else None})
            return "text", blocks, {"takeaway": None, "bullets": []}
        if len(parts) == 4 and len(quad) == 4 and is_matrix(s, parts):
            cells = []
            for p_ in quad:
                bl = [_t(b) for b in p_.get("bullets") or []]
                head = _t(p_.get("heading") or p_.get("lead") or p_.get("title"))
                lead = _t(p_.get("lead")) if _t(p_.get("heading")) else ""
                if lead and any(bl):                       # what the quadrant stands for, over its points and not one of them
                    lead = f"**{lead}**"
                cells.append({"head": head, "value": "",
                              "body": "\n".join(b for b in [lead] + bl if b) or _t(p_.get("text")), "prov": p_.get("prov"),
                              "icon": p_.get("icon") if isinstance(p_.get("icon"), str) else None})
            if not _t(side["takeaway"]):                   # the so-what under its other name (render._grid_strays)
                side = dict(side, takeaway=s.get("callout"))
            return "matrix", cells, side
    return None


def R_BODY_Y():
    from . import render as R
    return R.BODY_Y


def R_BODY_B():
    from . import render as R
    return R.BODY_B


def _advances(iid: str, f: dict, units: list) -> bool:
    """Whether the units' names sit left to right in the layout (each one's slot starts right of the one before)."""
    st = structure(iid) or {}
    xs = {str(sl_.get("k")): sl_.get("x") for sl_ in st.get("slots") or []}
    pos = []
    for u in units:
        h_ = _t(u["head"])
        k = next((k_ for k_, v in (f.get("slots") or {}).items()
                  if h_ and h_ in str(v.get("text") or "").replace("*", "")), None)
        if k is None or xs.get(str(k)) is None:
            return True                                    # cannot tell: as before
        pos.append(xs[str(k)])
    return all(b > a for a, b in zip(pos, pos[1:]))


SHARE_WORDS = re.compile(r"\bshare\b|%\s*of\b|\bper ?cent of\b|\bproportion\b", re.I)
PCT = re.compile(r"^\s*(\d{1,3}(?:\.\d+)?)\s*%\s*$")


def _num(v: float, dec: int) -> str:
    """v with up to dec decimals, trailing zeros after the point dropped (40, never 4; 2.5, never 2.50)."""
    t = f"{v:.{dec}f}"
    return t.rstrip("0").rstrip(".") if "." in t else t


def _fig_note(value: str, label: str) -> str:
    """A figure as a note line: "34% of disaster deaths ...", "EUR 40bn+: cost of Europe's 2022 drought"."""
    if re.match(r"(?i)of\b", label):
        return f"{value} {label[0].lower() + label[1:]}"
    return f"{value}: {label[0].lower() + label[1:] if label[:2].istitle() and not label[:2].isupper() else label}"


def _stat_share_units(s: dict):
    """("figures", [one share], side) for a slide of figures led by a share of a whole ("30%" "of regional
    aquifers ..."): the share a dot grid, the other figures and the notes beside it. None otherwise."""
    parts = [p for p in s.get("parts") or [] if isinstance(p, dict)]
    st = [p for p in parts if p.get("type") == "stats"]
    words = [p for p in parts if p.get("type") in ("text", "callout")]
    if len(st) != 1 or len(st) + len(words) != len(parts) or len(words) > 1:
        return None
    its = [i for i in st[0].get("items") or [] if isinstance(i, dict) and _t(i.get("value"))]
    if not its:
        return None
    m = PCT.match(_t(its[0].get("value")))
    lab = _t(its[0].get("label"))
    if not m or not 0 < float(m.group(1)) <= 100 or not re.match(r"(?i)of\b", lab) or \
            any(PCT.match(_t(i.get("value"))) for i in its[1:]):
        return None                                        # one share leads; a second share would be a second grid
    unit = {"head": lab, "value": _t(its[0]["value"]).replace(" ", ""), "body": "",
            "prov": its[0].get("prov") or st[0].get("prov"), "icon": None, "share": float(m.group(1)) / 100}
    bullets = [{"text": "; ".join(_fig_note(_t(i["value"]), _t(i.get("label"))) for i in its[1:]),
                "prov": its[1].get("prov") or st[0].get("prov")}] if its[1:] else []   # the other figures, one row
    tk = None
    if words:
        w = words[0]
        tk = {"text": _t(w.get("heading") or w.get("lead") or w.get("text")), "prov": w.get("prov")}
        bullets += [b for b in w.get("bullets") or [] if (isinstance(b, dict) and _t(b.get("text"))) or
                    (isinstance(b, str) and b.strip())]
    if _t(st[0].get("heading")) and len(its) > 1:          # the figures lead the notes: their heading heads them
        tk = {"text": _t(st[0].get("heading")), "prov": st[0].get("prov")}
    if not tk or not tk["text"]:
        tk = {"text": _t(st[0].get("heading")), "prov": st[0].get("prov")} if _t(st[0].get("heading")) else None
    return "figures", [unit], {"takeaway": tk, "bullets": bullets[:5]}


def _share_units(s: dict, parts: list):
    """("figures", units, side) for a grid slide of one part-of-whole chart (2-5 shares, each a unit: its name, its
    share, what it is, and the same part on a second basis when a tiles part restates it) plus at most one note
    (label rows, text or a callout: the side bullets). None otherwise. Without it these slides were drawn natively
    and never offered a template (the user's ocean and fresh-water stores slides)."""
    from . import render as R
    charts = [p for p in s.get("parts") or [] if isinstance(p, dict) and p.get("type") == "chart"]
    others = [p for p in s.get("parts") or [] if isinstance(p, dict) and p.get("type") != "chart"]
    if not charts:
        return _stat_share_units(s)
    if len(others) > 1 or len(charts) > 1:
        return None
    c = charts[0].get("chart") if isinstance(charts[0].get("chart"), dict) else charts[0]
    cats = list(c.get("categories") or [])
    vals = list(((c.get("series") or [{}])[0]).get("values") or [])
    whole = bool(R.part_whole(c))
    if not whole:                                          # 0.0.34: shares each of its own whole (48% of land had
        sers = c.get("series") or []                       # extreme drought, 37% had drying soils): a grid each
        words = " ".join(str(x or "") for x in (charts[0].get("heading"), c.get("unit"), c.get("title"),
                                                 (sers[0] if sers else {}).get("name")))
        if len(sers) != 1 or not str(c.get("unit") or "").strip().startswith("%") or \
                not SHARE_WORDS.search(words) or not all(isinstance(v, (int, float)) and 0 < v <= 100 for v in vals):
            return None
    if not 2 <= len(cats) <= 5 or len(cats) != len(vals):
        return None
    if not all(isinstance(v, (int, float)) and v > 0 for v in vals):
        return None                                        # a zero share is an empty grid: it says nothing
    dec = c.get("decimals") if isinstance(c.get("decimals"), int) else 1
    dsc = list(c.get("descriptors") or [])
    o = others[0] if others else {}
    tiles = [t for t in o.get("items") or [] if isinstance(t, dict)] if o.get("type") in ("kpi_tiles", "stats") else []
    figs_side = []
    if tiles and (len(tiles) != len(cats) or not whole):   # figures of their own (what drought has cost): the
        figs_side, tiles = tiles, []                       # notes beside the grids, each led by its number
    basis = re.sub(r"^%\s*", "", str(c.get("unit") or ""))
    units = []
    for j, (k, v) in enumerate(zip(cats, vals)):
        body = [_t(dsc[j])] if j < len(dsc) and _t(dsc[j]) else []
        if tiles and _t(tiles[j].get("value")):
            hd = _t(o.get("heading")).lower()
            body.append(f"{_t(tiles[j]['value'])} of all water" if "all water" in hd else _t(tiles[j]["value"]))
        units.append({"head": _t(k), "value": _num(float(v), dec) + "%",
                      "body": "; ".join(body), "prov": charts[0].get("prov") or c.get("prov"), "icon": None,
                      "share": float(v) / 100})
    side = {"takeaway": None, "bullets": []}
    if o.get("type") == "label_rows":
        side["bullets"] = [{"text": f"**{_t(r.get('label'))}:** {_t(r.get('text'))}",
                            "prov": r.get("prov") or o.get("prov")}
                           for r in o.get("rows") or [] if isinstance(r, dict) and _t(r.get("text"))][:4]
    elif o.get("type") in ("text", "callout"):
        lead = _t(o.get("lead") or o.get("text"))
        side = {"takeaway": {"text": lead, "prov": o.get("prov")} if lead else None,
                "bullets": list(o.get("bullets") or [])[:4]}
    elif tiles:
        side = {"takeaway": None, "bullets": []}
    elif figs_side:
        side = {"takeaway": {"text": _t(o.get("heading")), "prov": o.get("prov")} if _t(o.get("heading")) else None,
                "bullets": [{"text": _fig_note(_t(t.get('value')), _t(t.get('label'))),
                             "prov": t.get("prov") or o.get("prov")} for t in figs_side if _t(t.get("value"))][:4]}
    elif o:
        return None
    if not whole and basis:
        side["basis"] = basis                              # what one grid of 100 dots stands for, in the note line
    if basis and not side["bullets"] and not side["takeaway"]:
        side["takeaway"] = {"text": f"Shares {basis}", "prov": charts[0].get("prov")}
    return "figures", units, side


def _as_drawn(p: dict) -> dict:
    """A chart part the renderer would draw as figures (render.chart_problems: one bar, a zero bar, mixed units) is
    read as those figures, so the library sees the slide as it will be drawn."""
    if p.get("type") != "chart":
        return p
    try:
        from . import render as R
        c = p.get("chart") if isinstance(p.get("chart"), dict) else {k: v for k, v in p.items()
                                                                      if k not in ("type", "heading")}
        c = R.part_whole(c) or c                           # 0.0.34: drawn as a doughnut, a chart, not figures
        if c.get("kind") in ("stats", "bubble") or not R.chart_problems(c):
            return p
        items = R.stat_stack(c).get("items") or []
        return {"type": "stats", "heading": p.get("heading"), "items": items, "prov": p.get("prov")} if items else p
    except Exception:                                      # noqa: BLE001 - read as written
        return p


def _team(parts: list) -> bool:
    """Parts that name people with their roles ("CEO" over "Sara"): the native slide draws them as a team (initials,
    names and roles), which no text layout does."""
    try:
        from .compose import person
    except ImportError:
        return False
    return bool(parts) and all(person(f"{_t(p.get('heading') or p.get('title'))}: {_t(p.get('lead'))}".replace("*", ""))
                               for p in parts)


# ------------------------------------------------------------------ how a layout is built
def _font_size(el) -> float:
    from .component import a
    sz = [int(r.get("sz")) / 100 for r in el.iter(a("rPr"), a("endParaRPr")) if r.get("sz")]
    return max(sz) if sz else 18.0


def structure(item_id: str) -> dict | None:
    """{"W", "H", "slots": [...], "series": [...], "bbox"} of a library layout, or None when it cannot be drawn."""
    from . import component as CP
    p = CP._path(item_id)
    if p is None:
        return None
    key = (str(p), p.stat().st_mtime_ns, os.environ.get("MH_LIBRARY_UNGROUP", "1"))
    if key in _STRUCT:
        return _STRUCT[key]
    res = None
    try:
        prs, slide, kept = CP._prepare(item_id)
        W, H = CP._dims(prs)
        pics = 0                                           # pictures are dropped when the layout is drawn: a
        for pic in slide.shapes._spTree.iter(CP.pn("pic")):  # layout built around them would show holes
            ext = pic.find(f"{CP.pn('spPr')}/{CP.a('xfrm')}/{CP.a('ext')}")
            if ext is not None and min(int(ext.get("cx") or 0), int(ext.get("cy") or 0)) >= 0.25 * EMU:
                pics += 1
        titles = set()
        for k, sh in enumerate(slide.shapes):
            try:
                if sh.is_placeholder and sh.placeholder_format.type in (1, 3):     # TITLE, CENTER_TITLE
                    titles.add(k)
            except Exception as _swx:                              # noqa: BLE001
                swallowed(_swx, "forge.library_pick.structure")
        slots, others, inked, allk = [], [], [], []
        for k, el in kept:
            r = CP._rect(el)
            if r is None:
                continue
            text = CP._text_of(el) if CP.local(el) == "sp" else ""
            if CP.local(el) == "sp" and text:
                cy = r[1] + r[3] / 2
                if k in titles or KEYWORDS.match(text) or (cy > 0.9 * H and r[3] < 0.08 * H) or \
                        (cy < 0.13 * H and r[2] > 0.5 * W):
                    continue                               # the layout's own title, keywords, footer: cleared
                paras = [p_ for p_ in el.iter(CP.a("p"))]
                bp = el.find(f"{CP.pn('txBody')}/{CP.a('bodyPr')}")
                ins = [int(bp.get(q) if bp is not None and bp.get(q) is not None else d_) for q, d_ in
                       (("lIns", 91440), ("tIns", 45720), ("rIns", 91440), ("bIns", 45720))]
                g = el.find(f"{CP.pn('spPr')}/{CP.a('prstGeom')}")
                fr = CP._own_fill_role(el)
                nv_ = el.find(f".//{CP.pn('cNvPr')}")
                slots.append({"k": k, "x": r[0], "y": r[1], "w": r[2], "h": r[3], "text": text,
                              "sid": nv_.get("id") if nv_ is not None else None,
                              "filled": fr is not None and fr != "bg1",
                              "size": _font_size(el), "lines": max(1, len(paras)), "num": bool(NUM.match(text)),
                              "ins": ins, "geom": CP.GEOM_FACTOR.get(g.get("prst"), 1.0) if g is not None else 1.0,
                              "grow": bp is not None and bp.get(CP.GROW) == "1" and CP._own_fill_role(el) is None})
            elif not CP._chrome(el, W, H) and CP.local(el) != "graphicFrame":
                others.append(r)
                ok_ = (k, r)
                allk.append(ok_)
                if _inked(el):
                    inked.append(r)
        rects = [(x["x"], x["y"], x["w"], x["h"]) for x in slots] + others
        if not slots or not rects:
            res = None
        else:
            x0, y0 = min(r[0] for r in rects), min(r[1] for r in rects)
            x1, y1 = max(r[0] + r[2] for r in rects), max(r[1] + r[3] for r in rects)
            ser = _series(slots)
            ser += [x for x in _label_series(item_id, slots)
                    if not any({m["k"] for m in x["members"]} == {m["k"] for m in y["members"]} for y in ser)]
            allk += [(x["k"], (x["x"], x["y"], x["w"], x["h"])) for x in slots]
            rings = _rings(slots, allk)
            ser = _label_regions(ser, rings, allk)
            res = {"W": W, "H": H, "slots": slots, "series": ser + _grids(ser) + rings,
                   "bbox": (x0, y0, x1 - x0, y1 - y0), "inked": inked, "pictures": pics}
    except Exception:                                      # noqa: BLE001 - a layout that cannot be read is not used
        res = None
    if len(_STRUCT) > 4096:                            # 0.0.34: the whole library is measured, keep it all
        _STRUCT.clear()
    _STRUCT[key] = res
    return res


def _inked(el) -> bool:
    """True when a shape (or a shape of a group) shows on the page: a fill or line that stands off white."""
    from . import component as CP
    for node in el.iter(CP.pn("sp"), CP.pn("cxnSp")):
        sp = node.find(CP.pn("spPr"))
        if sp is None:
            continue
        for f in (CP._fill_el(sp), sp.find(f"{CP.a('ln')}/{CP.a('solidFill')}")):
            if f is not None and CP.local(f) == "solidFill":
                c = CP._first_color(f)
                if c is not None and CP._ratio(CP._slot_hex(c.get("val"), CP.DEFAULT_THEME), "FFFFFF") >= 1.3:
                    return True
    return False


def _series(slots: list[dict]) -> list[dict]:
    """Rows and columns of same-size text shapes, spaced apart: [{"orient", "members"}], 2 or more members."""
    tol = 0.13 * EMU
    out = []
    for orient in ("row", "col"):
        n = len(slots)
        parent = list(range(n))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        for i in range(n):
            for j in range(i + 1, n):
                a, b = slots[i], slots[j]
                if abs(a["size"] - b["size"]) > 1.5:
                    continue
                if orient == "row":
                    same = abs(a["y"] - b["y"]) <= tol or abs((a["y"] + a["h"] / 2) - (b["y"] + b["h"] / 2)) <= tol
                    same = same and min(a["h"], b["h"]) >= 0.5 * max(a["h"], b["h"])
                else:
                    same = abs(a["x"] - b["x"]) <= tol or abs((a["x"] + a["w"] / 2) - (b["x"] + b["w"] / 2)) <= tol
                    same = same and min(a["h"], b["h"]) >= 0.4 * max(a["h"], b["h"])
                if same:
                    parent[find(i)] = find(j)
        groups: dict = {}
        for i in range(n):
            groups.setdefault(find(i), []).append(slots[i])
        for g in groups.values():
            if len(g) < 2:
                continue
            g.sort(key=lambda s_: s_["x"] if orient == "row" else s_["y"])
            ok = all((b["x"] >= a["x"] + 0.6 * a["w"]) if orient == "row" else (b["y"] >= a["y"] + 0.6 * a["h"])
                     for a, b in zip(g, g[1:]))
            if ok:
                out.append({"orient": orient, "members": g})
    return out


TEXT_ROLES = ("label", "body", "number", "kpi_value")


def _label_series(item_id: str, slots: list[dict]) -> list[dict]:
    """The series the layout's labels name (assets/library_labels.jsonl: which shapes make each unit, and each
    shape's role): one series a text role every unit has exactly once, in reading order (clockwise from the top for
    a round layout). Measured series can miss these: steps that drift, staggered rows, a ring of uneven labels."""
    import math
    if os.environ.get("MH_LIBRARY_LABEL_SERIES", "1") == "0":
        return []
    try:
        from .assets import registry as RG
        lab = RG.label_of(item_id)
    except Exception as _swx:                              # noqa: BLE001
        swallowed(_swx, "forge.library_pick.label_series")
        return []
    units = (lab or {}).get("units") or []
    if len(units) < 2 or not lab.get("usable", True):
        return []
    role = {str(x.get("id")): x.get("role") for x in lab.get("shapes") or []}
    by_sid = {}
    for s_ in slots:
        if s_.get("sid") is not None:
            by_sid.setdefault(str(s_["sid"]), s_)
    per_role: dict = {}
    for r_ in TEXT_ROLES:
        mem = []
        for u in units:
            got = [by_sid[str(i)] for i in u if role.get(str(i)) == r_ and str(i) in by_sid]
            if len(got) != 1:
                break
            mem.append(got[0])
        else:
            if len({m["k"] for m in mem}) == len(mem):
                per_role[r_] = mem
    if not per_role:
        return []
    first = next(iter(per_role.values()))
    cs = [(m["x"] + m["w"] / 2, m["y"] + m["h"] / 2) for m in first]
    xs, ys = [c[0] for c in cs], [c[1] for c in cs]
    layout = lab.get("layout")
    if layout == "radial" and len(cs) >= 3:
        cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
        ang = [(math.degrees(math.atan2(y - cy, x - cx)) + 90) % 360 for x, y in cs]
        order = sorted(range(len(cs)), key=lambda i: ang[i])
        return [{"orient": "ring", "members": [m[i] for i in order], "region": None,
                 "angles": [ang[i] for i in order], "labelled": True} for m in per_role.values()]
    if layout == "grid" and len(cs) == 4:
        order = sorted(range(4), key=lambda i: (round(cs[i][1] / (0.5 * EMU)), cs[i][0]))
        orient = "grid"
    else:
        orient = "row" if (max(xs) - min(xs)) >= (max(ys) - min(ys)) else "col"
        order = sorted(range(len(cs)), key=lambda i: cs[i][0] if orient == "row" else cs[i][1])
    return [{"orient": orient, "members": [m[i] for i in order], "labelled": True} for m in per_role.values()]


def _label_regions(ser: list, rings: list, allk: list) -> list:
    """A ring the labels name carries its drawing's region, as a measured ring does: the same wheel measured is kept
    instead (it has the region), and otherwise the region of the drawing group all its members share. Without it a
    slide of wheels (the same wheel at 2 to 8 segments) was drawn whole for one cycle."""
    out = []
    for x in ser:
        if x.get("orient") != "ring" or x.get("region"):
            out.append(x)
            continue
        ks = {m["k"] for m in x["members"]}
        if any({m["k"] for m in r["members"]} == ks for r in rings):
            continue
        gs = {k // 1000 for k in ks if k >= 1000}
        if len(gs) == 1 and all(k >= 1000 for k in ks):
            x = {**x, "region": _region_of(gs.pop(), allk)}
        out.append(x)
    return out


def _region_of(g: int, allk: list) -> tuple | None:
    """The bounding box (EMU) of every shape of drawing group g (ungrouped shapes carry k = g * 1000 + i)."""
    rs = [r for k, r in allk if k >= 1000 and k // 1000 == g]
    if not rs:
        return None
    x0, y0 = min(r[0] for r in rs), min(r[1] for r in rs)
    return (x0, y0, max(r[0] + r[2] for r in rs) - x0, max(r[1] + r[3] for r in rs) - y0)


def _rings(slots: list[dict], allk: list) -> list[dict]:
    """Text shapes of one type size set around a common centre (a cycle, a wheel, petals): [{"orient": "ring",
    "members" (clockwise from the top), "region"}]. A slide of circular diagrams often holds one diagram per group
    (the same wheel at 2 to 8 segments, shapes library s022): each group is read on its own and carries its region, so
    only that diagram is drawn. 0.0.33: the picker read rows and columns only, and no ring ever matched a cycle."""
    import math
    out = []
    groups: dict = {}
    for x in slots:
        groups.setdefault(x["k"] // 1000 if x["k"] >= 1000 else -1, []).append(x)
    for g, mem in groups.items():
        region = _region_of(g, allk) if g >= 0 else None
        buckets: list = []
        for x in sorted(mem, key=lambda m: m["size"]):
            for b in buckets:
                if abs(b[0]["size"] - x["size"]) <= 1.5 and b[0]["num"] == x["num"]:
                    b.append(x)
                    break
            else:
                buckets.append([x])
        for b in buckets:
            n = len(b)
            if not 3 <= n <= 12:
                continue
            pts = [(m["x"] + m["w"] / 2, m["y"] + m["h"] / 2) for m in b]
            if region and (region[0] < 0 or region[1] < 0 or not 0.7 <= region[2] / max(1, region[3]) <= 1.45):
                continue                                    # 0.0.33: a round diagram is about as tall as wide and
            if region:                                      # on the page (ribbons that bleed off it are not one)
                cx, cy = region[0] + region[2] / 2, region[1] + region[3] / 2
            else:
                cx, cy = sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n
            d = [math.hypot(p[0] - cx, p[1] - cy) for p in pts]
            if min(d) < 0.15 * EMU or min(d) < 0.6 * max(d):
                continue                                    # 0.0.33: round means near one radius
            if any(m["x"] <= cx <= m["x"] + m["w"] and m["y"] <= cy <= m["y"] + m["h"] for m in b) or \
                    any(math.hypot(m["w"], m["h"]) > 1.6 * max(d) for m in b):
                continue                                    # a box over the centre, or as big as the ring: a panel
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            spread_w, spread_h = max(xs) - min(xs), max(ys) - min(ys)
            if n >= 4 and not 0.5 <= (spread_w + 1) / (spread_h + 1) <= 2.0:
                continue                                    # a flat band of labels, not a circle
            ang = [(math.degrees(math.atan2(p[1] - cy, p[0] - cx)) + 90) % 360 for p in pts]   # 0 = top, clockwise
            srt = sorted(ang)
            gaps = [(srt[(i + 1) % n] - srt[i]) % 360 for i in range(n)]
            if max(gaps) > 1.5 * 360 / n or min(gaps) < 0.4 * 360 / n:
                continue                                    # not spread around the centre: a row, a column, a cluster
            order = sorted(range(n), key=lambda i: ang[i])
            out.append({"orient": "ring", "members": [b[i] for i in order], "region": region,
                        "angles": [ang[i] for i in order]})
    return out


def _grids(series: list[dict]) -> list[dict]:
    """Rows of the same size and length stacked in a block (a 2x2 or 2x3 matrix: two rows of two) read as one series
    in reading order, so a matrix's four quadrants take four items: [{"orient": "grid", "members"}]."""
    rows = [s_ for s_ in series if s_["orient"] == "row" and len(s_["members"]) in (2, 3)]
    out = []
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            ma, mb = a["members"], b["members"]
            if len(ma) != len(mb) or {x["k"] for x in ma} & {x["k"] for x in mb}:
                continue
            if abs(ma[0]["size"] - mb[0]["size"]) > 1.5 or mb[0]["y"] <= ma[0]["y"] + 0.5 * ma[0]["h"]:
                continue
            if all(abs(x["x"] - y["x"]) <= 0.13 * EMU for x, y in zip(ma, mb)):
                out.append({"orient": "grid", "members": ma + mb})
    return out


def _aligned(a: dict, b: dict) -> bool:
    """Two series of one orientation whose i-th members belong to the same unit."""
    if a["orient"] != b["orient"] or len(a["members"]) != len(b["members"]):
        return False
    if {x["k"] for x in a["members"]} & {x["k"] for x in b["members"]}:
        return False
    if a["orient"] == "ring":                               # each member sits at its partner's angle
        if a.get("region") != b.get("region"):
            return False
        half = 180.0 / len(a["members"])
        return all(min(abs(p - q), 360 - abs(p - q)) <= half for p, q in zip(a["angles"], b["angles"]))
    if a["orient"] == "grid":                               # each member sits in the same cell as its partner
        return all(abs((p["x"] + p["w"] / 2) - (q["x"] + q["w"] / 2)) <= 0.5 * max(p["w"], q["w"]) and
                   abs((p["y"] + p["h"] / 2) - (q["y"] + q["h"] / 2)) <= 0.5 * max(p["h"], q["h"])
                   for p, q in zip(a["members"], b["members"]))
    c = (lambda s_: s_["x"] + s_["w"] / 2) if a["orient"] == "row" else (lambda s_: s_["y"] + s_["h"] / 2)
    ca, cb = [c(x) for x in a["members"]], [c(x) for x in b["members"]]
    pitch = (ca[-1] - ca[0]) / max(1, len(ca) - 1) or EMU
    return all(abs(p - q) <= 0.45 * pitch for p, q in zip(ca, cb))


def _room(x: dict) -> float:
    return x["w"] * x["h"] / EMU ** 2


# ------------------------------------------------------------------ fitting a slide to a layout
def _numbered(template: str, i: int) -> str:
    m = re.search(r"\d+", template)
    if not m:
        return str(i)
    d = m.group(0)
    pre, post = template[:m.start()], template[m.end():]
    if os.environ.get("MH_LIBRARY_BARE_NUMBERS", "1") != "0":   # 0.0.34: no template words survive ("Step 1",
        pre = "" if re.search(r"[^\W\d_]", pre) else pre        # "Phase 2" read as dummy text): the number
        post = "" if re.search(r"[^\W\d_]", post) else post     # keeps its own marks ("01.", "(1)") only
    return (pre + str(i).zfill(len(d)) + post).strip()


WHY: dict = {}                         # item -> why fit() last turned it down (the trace and the picker's report)


def _no(item_id: str, why: str):
    WHY[item_id] = why
    return None


def fit(item_id: str, units: list[dict], box: tuple, grid: bool = False, st: dict | None = None, own: bool = False) -> dict | None:
    """How these units fill the layout inside box (x, y, w, h inches): {"slots": {k: {"text", "prov"}}, "unused":
    n, "aspect"}, or None when it does not take them (no series of the right length, or a text that would not fit).
    st: the structure of the adapted layout (assets/adapt.to_structure) instead of the layout as drawn. own: the client's own
    page, which may be lower than the space (their pages often are)."""
    st = st or structure(item_id)
    if not st or not units or st.get("pictures"):      # a picture slot no step fills would leave a gap
        return _no(item_id, "no structure or pictures")
    n = len(units)
    fams = []
    cand = [s_ for s_ in st["series"] if len(s_["members"]) == n and (s_["orient"] == "grid") == grid]   # a matrix reads in blocks
    for s_ in cand:
        fam = [s_] + [t for t in cand if t is not s_ and _aligned(s_, t)]
        fams.append(fam)
    if not fams:
        return _no(item_id, "no series of the right length")
    fam = max(fams, key=lambda f: (len([x for x in f if not all(m["num"] for m in x["members"])]),
                                   sum(_room(m) for x in f for m in x["members"])))
    nums = [x for x in fam if all(m["num"] for m in x["members"])]
    words = [x for x in fam if x not in nums]
    if not words and nums:                                 # numbers only: the first becomes the text series
        words, nums = nums[:1], nums[1:]
    have_val = any(u["value"] for u in units)
    have_body = any(u["body"] for u in units)
    words.sort(key=lambda x: sum(_room(m) for m in x["members"]))
    if own and len(words) == 2 and have_body and [all(m.get("filled") for m in x["members"]) for x in words] == [False, True]:
        words.reverse()                                    # names in the coloured bands, what they mean beside them
    roles: dict = {}
    if len(words) >= 3 and have_val and have_body:
        body = words[-1]
        rest = words[:-1]
        value = max(rest, key=lambda x: (x["members"][0]["size"], -sum(_room(m) for m in x["members"])))
        head = next(x for x in rest if x is not value)
        roles = {"head": head, "value": value, "body": body}
    elif len(words) >= 2 and have_body:
        roles = {"head": words[0], "body": words[-1]}
    elif len(words) >= 2 and have_val:
        value = max(words[:2], key=lambda x: x["members"][0]["size"])
        roles = {"value": value, "head": next(x for x in words[:2] if x is not value)}
    else:
        roles = {"all": words[-1]}
    if roles.get("head") and roles.get("body") and any(    # an eight-part wheel read as eight points: names right of
            a["x"] - (b["x"] + b["w"]) > 0.2 * st["bbox"][2]   # it, their texts left of it
            for a, b in zip(roles["head"]["members"], roles["body"]["members"])):
        return _no(item_id, "a point's text sits across the drawing from its name")
    options = []
    filled = [x for x in words if all(m.get("filled") for m in x["members"])]
    if filled and not have_val and os.environ.get("MH_LIBRARY_IN_SHAPES", "1") != "0":
        options.append(({"all": max(filled, key=lambda x: sum(_room(m) for m in x["members"]))}, True))
    options.insert(0 if own else len(options), (roles, False))                         # 0.0.33: the words in the shapes first (a lead in bold
    bx, by, bw, bh = box                                   # over its text), else the template's own text boxes
    region = fam[0].get("region") if fam and fam[0]["orient"] == "ring" else None
    x0, y0, w0, h0 = region or st["bbox"]
    scale = min(bw * EMU / max(1, w0), bh * EMU / max(1, h0), 1.6)
    if scale < (0.3 if region and os.environ.get("MH_LIBRARY_RING_SCALE", "1") != "0" else 0.45):
        return _no(item_id, "scaled below 0.45")           # 0.0.34: a ring of shapes scales cleanly to 0.3 (its
                                                           # text is checked on its own below)
    if w0 * scale / EMU < 0.65 * bw or h0 * scale / EMU < (0.4 if own else 0.65) * bh:
        return _no(item_id, "fills under two thirds of the space")                                        # a third of the body left empty: the checks fail it (P20)
    out, inshape = None, False
    for roles, inshape in options:                         # (own: each header keeps its place over its card)
        for joined in (False, True):                       # a name and its value on two lines, else on one
            out = _texts(units, roles, nums, joined, lead=inshape)
            if _fits(out, scale, QUAD_PT if grid and not own else 44.0):
                break
            out = None
        if out is not None:
            break
    if out is None:
        return _no(item_id, "a text does not fit its shape")
    used = {id(x) for x in roles.values()}
    keys = set(out)
    inside = (lambda r_: region is None or (region[0] <= r_[0] + r_[2] / 2 <= region[0] + region[2] and
                                           region[1] <= r_[1] + r_[3] / 2 <= region[1] + region[3]))
    ink = [(m["x"], m["y"], m["w"], m["h"]) for m in (v["_m"] for v in out.values())] + \
        [r_ for r_ in (st.get("inked") or []) if inside(r_)]
    iy0, iy1 = min(r_[1] for r_ in ink), max(r_[1] + r_[3] for r_ in ink)
    ix0, ix1 = min(r_[0] for r_ in ink), max(r_[0] + r_[2] for r_ in ink)
    if (iy1 - iy0) * scale / EMU < (0.4 if own else 0.75) * bh or (ix1 - ix0) * scale / EMU < 0.6 * bw:
        return _no(item_id, "what shows leaves a big empty block")                                        # what shows (text, visible shapes) leaves a big empty block
    unused = sum(1 for x in st["series"] if id(x) not in used and x not in nums
                 and not ({m["k"] for m in x["members"]} & keys) and all(inside((m["x"], m["y"], m["w"], m["h"]))
                                                                         for m in x["members"]))
    loose = sum(1 for s_ in st["slots"] if s_["k"] not in out and inside((s_["x"], s_["y"], s_["w"], s_["h"])))
    slots = {str(k): {"text": v["text"], **({"prov": v["prov"]} if v.get("prov") else {})} for k, v in out.items()}
    even = [[m["k"] for m in x["members"]] for x in list(roles.values()) + nums]
    vbig = ("value" in roles and "head" in roles and
            roles["value"]["members"][0]["size"] >= 1.4 * max(1.0, roles["head"]["members"][0]["size"]))
    return {"slots": slots, "unused": unused, "loose": loose, "aspect": w0 / max(1, h0), "scale": scale, "even": even,
            "nums": [str(m["k"]) for x in nums for m in x["members"] if str(m["k"]) in slots],
            "value_big": vbig,
            "value_pt": roles["value"]["members"][0]["size"] * scale if "value" in roles else 0,
            "region": list(region) if region else None, "inshape": inshape}


def _texts(units, roles, nums, joined: bool, lead: bool = False) -> dict:
    """{k: {"text", "prov", "_m", "_role"}} for every slot the units fill (and the numbered series). lead: a head
    over a body in one shape is marked **bold** (component._write_slot sets it so)."""
    out = {}
    for i, u in enumerate(units):
        texts = {}
        if "all" in roles:
            first = " ".join(t for t in (u["value"], u["head"]) if t)
            if first and u["body"]:                       # a lead over its text: the lead in bold
                first = f"**{first}**"
            texts["all"] = "\n".join(t for t in (first, u["body"]) if t)
        else:
            if "value" in roles:
                texts["value"] = u["value"]
            if "head" in roles:
                texts["head"] = u["head"] if "value" in roles or not u["value"] else \
                    (f"{u['head']} {u['value']}" if joined else f"{u['value']}\n{u['head']}")
                if "body" in roles and u["body"] and texts["head"] and "\n" not in texts["head"]:
                    texts["head"] = f"**{texts['head']}**"         # 0.0.33: a step's name in bold over its text
            if "body" in roles:
                texts["body"] = u["body"]
        for role, txt in texts.items():
            if txt:
                m = roles[role]["members"][i]
                out[m["k"]] = {"text": txt, "prov": u.get("prov"), "_m": m, "_role": role}
    for x in nums:                                         # a series of numbers is numbered
        for i, m in enumerate(x["members"]):
            out[m["k"]] = {"text": _numbered(m["text"], i + 1), "prov": None, "_m": m, "_role": "num"}
    return out


QUAD_PT = 14.0                          # a quadrant's points may be set this small: a template's 18 to 20 pt is more than the
#                                         deck sets its words in, and held to it a SWOT of full sentences fitted no layout


def _fits(out: dict, scale: float, most: float = 44.0) -> bool:
    """Every text fits its shape at the size the layout gets on the page, measured as component._fit_shape does
    (the shape's insets, tight on a small badge, the room inside its geometry): nothing would be cut."""
    from . import render as R
    tall = []                                              # the tall text boxes: is each under a fifth full?
    from .component import lib_floor
    floor = lib_floor()                                    # 0.0.34: text lifted to the deck's floor, not shrunk
    for v in out.values():
        m = v["_m"]
        w, h = m["w"] / EMU * scale, m["h"] / EMU * scale
        ins = [q * scale for q in m.get("ins") or (91440, 45720, 91440, 45720)]
        if min(w, h) < 0.7:
            ins = [min(q, 18288) for q in ins]
        f = m.get("geom", 1.0)
        iw, ih = w * f - (ins[0] + ins[2]) / EMU, h * f - (ins[1] + ins[3]) / EMU
        size = max(floor, min(most, m["size"] * scale))
        lines = [ln for ln in v["text"].split("\n") if ln.strip()]
        room = ih + 0.04 if not m.get("grow") else max(ih + 0.04, 2.2 * ih, 0.45)   # a box that grows with its text
        need = R._need([{"text": ln, "size": size, "bold": False} for ln in lines], iw) if iw > 0.1 else 9e9
        if iw <= 0.1 or need > room:
            return False
        if ih >= 2.5:
            tall.append(need < 0.2 * ih)
        if any(1.08 * R._need_w(wd, size, False) > iw for ln in lines for wd in ln.split()):
            return False                                   # a word broken mid-way ("Condensati / on"), 0.0.33
    if tall and len(tall) <= 2 and all(tall) and os.environ.get("MH_LIBRARY_MIN_FILL", "1") != "0":
        return False      # 0.0.33 e2e: two 4.8 in boxes holding three lines each left a near-empty slide; the
    return True           # slide keeps its own layout (columns of three or more read as a designed grid)


# ------------------------------------------------------------------ the planner step
HEAD_H = 0.5                            # the band over a layout for the name of the exhibit it draws ("Entry roadmap")


def _boxes(side: bool, below: bool, tk=None, bullets=None, heading=""):
    from . import parts as P
    from . import render as R
    if heading:
        x, y, w, h = _boxes(side, below, tk, bullets)
        return (x, y + HEAD_H, w, h - HEAD_H)
    if not side:
        return P.regions("full", R.BODY_Y + 0.05, R.BODY_B)[0]
    if below:
        from .component import below_band
        x, y, w, h = P.regions("full", R.BODY_Y + 0.05, R.BODY_B)[0]
        return (x, y, w, h - below_band(_t(tk), list(bullets or []), w, h) - P.GAP)
    return P.regions("main_side", R.BODY_Y + 0.05, R.BODY_B)[0]


def _narrow_box(item_id: str):
    """0.0.34: the body's left part sized to a square or tall layout's own shape, the slide's words beside it in the
    rest (text_place "split"), or None when the layout is wide enough for the usual two thirds."""
    if os.environ.get("MH_LIBRARY_SPLIT", "1") == "0":
        return None
    st = structure(item_id)
    if not st:
        return None
    rings = [x.get("region") for x in st["series"] if x.get("orient") == "ring" and x.get("region")]
    x0, y0, w0, h0 = rings[0] if rings else st["bbox"]
    from . import parts as P
    from . import render as R
    x, y, w, h = P.regions("full", R.BODY_Y + 0.05, R.BODY_B)[0]
    main = (w - P.GAP) * 2 / 3
    want = w0 / max(1, h0) * h
    if want >= 0.7 * main:                                 # fit() turns a layout down under 0.65 of the width
        return None
    return (x, y, max(0.38 * w, min(want * 1.04, main)), h)


def _steps_box(side: bool = False):
    """The left part of the body for a round diagram whose steps are listed beside it (text_place "steps"); with
    the slide's own notes as a third column, a narrower one (component.draw splits the body the same way)."""
    from . import parts as P
    from . import render as R
    x, y, w, h = P.regions("full", R.BODY_Y + 0.05, R.BODY_B)[0]
    return (x, y, steps_left(w, h, side), h)


def steps_left(w: float, h: float, side: bool) -> float:
    return min(0.36 * w, 1.0 * h) if side else min(0.5 * w, 1.2 * h)


def _words(t: str) -> set:
    return {w[:-1] if len(w) > 4 and w.endswith("s") else w for w in re.findall(r"[a-z]{3,}", (t or "").lower())}


def _registry_on() -> bool:
    if os.environ.get("MH_ASSET_REGISTRY", "1") == "0":
        return False
    try:
        from .assets import registry as RG
        return RG.on()
    except Exception:                                      # noqa: BLE001 - no registry: the item search below
        return False


REG_SIZES = {"timeline": (2, 8), "matrix": (4, 4), "venn": (2, 4), "agenda": (2, 8), "text": (2, 5), "process": (2, 8),
             "funnel": (2, 7), "pyramid": (2, 7), "cycle": (3, 8), "figures": (2, 6)}


def choose_registry(s: dict, kind: str, units: list, side: dict, used: set | None = None) -> dict | None:
    """The registry's lookup order for s: 1 exact signature, 2 same job re-counted, 3 a part scaled into the body
    (re-counted when it must be). Each candidate is fitted against the geometry it will have after adapting
    (assets/adapt.py); the first step with a fitting candidate wins, inside it the best by title words, unused
    series, quality. LAST_MISS keeps why each candidate failed when none fits."""
    from .assets import adapt as AD
    from .assets import registry as RG
    from .assets import signature as SG
    d = SG.describe(s)
    job = SG.JOB_OF.get(kind, kind)
    tk = side.get("takeaway")
    has_side = bool(_t(tk) or side.get("bullets"))
    sig = SG.make(job, len(units), d["density"], SG.VISUAL_OF.get(kind, "plain"), "nodata",
                  "part" if has_side else "full", d["slots"], "square" if has_side else "wide")
    title = " ".join(str(s.get(k) or "") for k in ("title", "subtitle"))
    cands = RG.lookup(sig, used=used, text=title, limit=60, steps=(1, 2, 3))
    cands = [c for c in cands if (RG.asset(c["asset_id"]) or {}).get("job") == job]
    pat = KINDS.get(kind, ((), r"."))[1]
    title_w = _words(title)
    why: list = []
    best = None
    for c in cands:
        if best is not None and c["step"] > best[0][0]:
            break                                          # an earlier step that fits beats any later one
        a = RG.asset(c["asset_id"]) or {}
        item = a.get("item")
        if not item or item in DENY or (used and item in used):
            continue
        blob = (a.get("text") or "").lower()
        if kind in ("funnel", "pyramid") and not re.search(pat, blob):
            why.append(f"{c['asset_id'][:8]}: not a {kind}")
            continue
        st0 = structure(item)
        rec = RG.recipe(c["asset_id"]) if c["op"] != "whole" or True else None
        if not st0 or not rec:
            why.append(f"{c['asset_id'][:8]}: cannot be read")
            continue
        ops = c.get("ops") or {}
        rkind = ops.get("recount_kind") or ""
        keep = c.get("keep")
        units_r = rec.get("units") or []
        for below in ((False, True) if has_side else (False,)):
            box = _boxes(has_side, below, tk, side.get("bullets"))
            asp = box[2] / max(0.1, box[3])
            n_want = len(units) if c["op"] in ("recount", "part+recount") else None
            adapt = None
            if c["op"] == "whole" and not keep:
                f = fit(item, units, box, kind == "matrix")
                if not f and rkind:                        # the same layout re-spaced to the box
                    adapt = {"units": units_r, "kind": rkind, "n": None, "box_aspect": asp, "keep": None}
            else:
                adapt = {"units": units_r, "kind": rkind, "n": n_want, "box_aspect": asp if rkind else None,
                         "keep": keep}
                f = None
            if adapt is not None:
                rects = AD.rects_of(item)
                pl = AD.plan(rects, adapt["units"], adapt["kind"], adapt["n"], adapt["box_aspect"], adapt["keep"])
                if pl is None:
                    why.append(f"{c['asset_id'][:8]}: cannot be adapted ({c['op']})")
                    break
                st1 = AD.to_structure(st0, pl, rec.get("pictures") or [])
                f = fit(item, units, box, kind == "matrix", st=st1) if st1 else None
            if not f:
                why.append(f"{c['asset_id'][:8]}: step {c['step']} {c['op']}: the words do not fit or the body stays empty")
                continue
            if has_side and not below and f["aspect"] > 2.1:
                continue
            match = len(title_w & _words(blob))
            key = (c["step"], -match, f["unused"], f["loose"], -(a.get("golden") or 0), -(a.get("quality") or 0),
                   below, c["asset_id"])
            if best is None or key < best[0]:
                best = (key, c, f, below, adapt)
            break
    if not best:
        LAST_MISS.append((str(s.get("title") or ""), sig, "; ".join(why[:12]) or "no candidate in the registry"))
        try:
            RG.log_miss(sig, "1-3", "; ".join(why[:20]) or "no candidate")
        except Exception as _swx:                          # noqa: BLE001
            swallowed(_swx, "forge.library_pick.miss")
        return None
    _, c, f, below, adapt = best
    a = RG.asset(c["asset_id"]) or {}
    lib = {k: v for k, v in s.items() if k not in CONTENT_KEYS and k != "archetype"}
    lib.update({"archetype": "library", "item": a["item"], "slots": f["slots"], "nums": f.get("nums") or [],
                "fallback": dict(s), "form": kind})
    if adapt is None:
        lib["even"] = f["even"]
    else:
        lib["adapt"] = adapt
    lib["_asset"] = {"id": c["asset_id"], "step": c["step"], "op": c["op"] if adapt or c["op"] != "whole"
                     else "whole", "level": a.get("level")}
    if _t(tk):
        lib["takeaway"] = tk if isinstance(tk, dict) else {"text": _t(tk)}
    if side.get("bullets"):
        lib["bullets"] = side["bullets"]
    if below and has_side:
        lib["text_place"] = "below"
    return lib


LAST_MISS: list = []                   # (slide title, signature, why each candidate failed) of the last deck


def choose(s: dict, used: set | None = None) -> dict | None:
    """The library slide for s ({"archetype": "library", "item", "slots", ..., "fallback": s}), or None: the shape
    index search first; when it finds nothing and MH_ASSET_REGISTRY_PICK=1, the asset registry's lookup order (exact,
    re-counted, a part), under the same rules for what stays native. By default this is the search alone."""
    from . import client_pages as CPG
    lib = CPG.choose(s, used or (), TRIAL.get("tried") or ())   # the client's own page of this kind comes first
    if lib is None:
        got = units_of(s)
        if got and got[0] == "timeline":
            from .library_fit import evenly_dated
            if not evenly_dated(got[1]):
                LAST.append((str(s.get("title") or ""), "", ["its dates are not evenly apart: drawn to scale by the engine"]))
                return None
        lib = _choose_index(s, used)
    if lib is not None or os.environ.get("MH_ASSET_REGISTRY_PICK", "1") != "1" or not _registry_on():
        return lib
    try:                                                   # the sketch searched every library for what the slide
        from . import sketch as SK                         # needs: no second lookup without its rules (a pyramid
        if SK.on():                                        # for a funnel, a layout drawn as a picture)
            return None
    except Exception as _swx:                              # noqa: BLE001
        swallowed(_swx, "forge.library_pick.sketch_on")                                         # 0.0.34: the registry fallback is opt-in; on 20 frozen
                                                           # briefs it added one slide and one failed rule (P15)
    if RTL.search(" ".join(str(s.get(k) or "") for k in ("title", "subtitle"))) and \
            os.environ.get("MH_LIBRARY_RTL", "0") != "1":
        return None
    if s.get("archetype") in ("cycle", "pyramid") and os.environ.get("MH_LIBRARY_DIAGRAMS", "1") != "1":
        return None
    if str(s.get("look") or "panel") != "panel":
        return None
    got = units_of(s)
    if not got:
        return None
    kind, units, side = got
    lo, hi = REG_SIZES.get(kind, (0, 0))
    if not lo <= len(units) <= hi or not all(u.get("head") or u.get("body") for u in units):
        return None
    try:
        return choose_registry(s, kind, units, side, used)
    except Exception as _swx:                              # noqa: BLE001 - the planner never breaks a deck
        swallowed(_swx, "forge.library_pick.registry")
        return None


def _freeform(iid: str) -> bool:
    """Whether a layout holds a shape drawn point by point. The page is mirrored for Arabic by moving its shapes, so the
    segments of a ring change places without turning and the ring comes apart."""
    from . import component as CP
    try:
        return any(e.find(f".//{CP.a('custGeom')}") is not None for _k, e in CP._prepare(iid)[2])
    except Exception as _swx:                              # noqa: BLE001 - unreadable: fit() turns it down
        swallowed(_swx, "forge.library_pick.freeform")
        return False


def _choose_index(s: dict, used: set | None = None) -> dict | None:
    """The shape index search (0.0.34): the library slide for s, or None."""
    if RTL.search(" ".join(str(s.get(k) or "") for k in ("title", "subtitle"))) and \
            os.environ.get("MH_LIBRARY_RTL", "0") != "1" and _read(s)[0] != "matrix":   # (a 2x2 mirrors with the page)
        return None                                        # a template is drawn left to right; the native slide
    if s.get("archetype") in ("cycle", "pyramid") and os.environ.get("MH_LIBRARY_DIAGRAMS", "1") != "1":
        return None                                        # a cycle (glued arrows closing the ring) and a pyramid
                                                           # are drawn natively, fitted by measurement; their
                                                           # templates are opt-in (MH_LIBRARY_DIAGRAMS=1)
    rtl = bool(RTL.search(str(s.get("title") or "")))
    sk_plan = None
    try:                                                   # the sketch (sketch.py): what the slide needs and the
        from . import sketch as SK                         # layouts from every library that hold it
        sk_plan = SK.plan(s, used or ()) if SK.on() else None
    except Exception as _swx:                              # noqa: BLE001 - no sketch: the search below alone
        swallowed(_swx, "forge.library_pick.sketch")
    sk_fits = [c for c in (sk_plan or {}).get("found") or [] if c["fits"]]
    if sk_plan is not None and not sk_fits:                # why the slide may stay native: recorded like a loss
        need = sk_plan.get("needs") or {}
        LAST.append((str(s.get("title") or ""), "", [f"no library layout holds a {need.get('kind')} of "
                                                     f"{need.get('count')} parts and fits the body"]))
    if str(s.get("look") or "panel") != "panel" and not sk_fits:
        return None                                        # a look the writer chose (minimal, editorial, boxed,
                                                           # bold) is drawn by the engine; a template has its own;
                                                           # a layout the sketch found that fits comes first
    got = units_of(s)                                      # mirrors for Arabic and Hebrew
    if not got:
        return None
    kind, units, side = got
    lo, hi = SIZES.get(kind, (2, 8))
    if kind == "figures" and len(units) == 1 and isinstance(units[0].get("share"), float):
        lo = 1                                             # one share of a whole: a dot grid of its own
    if not lo <= len(units) <= hi or not all(u["head"] or u["body"] for u in units):
        return None
    from . import client_pages as CPG
    from . import library_fit as LF
    cats, pat = KINDS[kind]
    tk, hd = side.get("takeaway"), side.get("heading") or ""
    has_side = bool(_t(tk) or side.get("bullets"))
    title_w = _words(" ".join(str(s.get(k) or "") for k in ("title", "subtitle")))
    best, best_key = None, None
    seen = set()
    labs = SK._labels() if sk_plan is not None else {}
    pool = []                                              # (item, proven): proven = the shape index found the
    try:                                                   # structure in it, so its title words do not matter
        from . import library_index as LX
        for iid in (LX.candidates(kind, len(units)) if LX.on() else []):
            it = kb.item(iid)
            if it:
                pool.append((it, True))
    except Exception as _swx:                              # noqa: BLE001 - no index: search by category only
        swallowed(_swx, "forge.library_pick.choose")
    sk_rank: dict = {}                                     # the sketch's finds: layouts from every library that
    for c in sk_fits:                                      # hold this exhibit and fit its words, plain ones first;
        it = kb.item(c["item"])                            # tried before the rest, in its order
        if it and c["item"] not in sk_rank:
            sk_rank[c["item"]] = len(sk_rank)
            pool.insert(len(sk_rank) - 1, (it, True))
    if kind in STEPS_KINDS and os.environ.get("MH_LIBRARY_STEPS_ALL", "1") != "0":
        cats = tuple(cats) + tuple(c for c in ("cycle", "shape_basic") if c not in cats)
    for cat in cats:
        if kind == "agenda" and cat == "text_layout" and not kind_on("agenda_list"):
            continue
        pool += [(it, False) for it in kb.search(category=cat, scope="full_slide", limit=400)]
    if sk_rank and os.environ.get("MH_SKETCH_ONLY", "1") != "0":
        try:                                               # the sketch decides: its finds, and a library the user
            labs_ = SK._labels()                           # imported (no labels yet: the old checks below judge it)
            pool = pool[:len(sk_rank)] + [(it, p_) for it, p_ in pool[len(sk_rank):] if it["id"] not in labs_]
        except Exception as _swx:                          # noqa: BLE001
            swallowed(_swx, "forge.library_pick.sketch_pool")
    shares = [u.get("share") for u in units]
    share_mode = kind == "figures" and all(isinstance(v, float) for v in shares)
    if share_mode and os.environ.get("MH_LIBRARY_DATA_GRIDS", "1") != "0":
        grids = [kb.item(g_) for g_, sp in DATA_GRIDS.items() if sp["cols"] + 1 >= len(units) >= 1]
        pool = [(it, True) for it in grids if it] + pool
    for it, proven in pool:
        iid = it["id"]
        if iid in seen or iid in DENY or (used and iid in used and (
                iid in (TRIAL.get("tried") or ()) or not (share_mode and iid in DATA_GRIDS))):
            continue                                       # a data grid may repeat: the same picture for the same
                                                           # kind of number (all water, then fresh water) reads as one
        seen.add(iid)
        if LF.refused(it) or rtl and _freeform(iid):
            continue
        if sk_plan is not None and iid not in sk_rank and not (share_mode and iid in DATA_GRIDS):   # the sketch decides what the slide needs: a layout
            try:                                           # labelled as another structure (a pyramid for a
                lab_ = SK._labels().get(iid)               # funnel) or drawn as a picture (birds, a road) is
                if (lab_ and (lab_.get("kind") not in SK.LABEL_KINDS.get(kind, (lab_.get("kind"),))
                              or (kind in SK.LABEL_KINDS and SK._score(lab_, kind, len(units), False, False) is None))) \
                        or SK.pictorial(iid) >= 2:         # not used (an unlabelled layout keeps the old checks)
                    continue
            except Exception as _swx:                      # noqa: BLE001
                swallowed(_swx, "forge.library_pick.sketch_kind")
        blob = " ".join(str(it.get(k) or "") for k in ("title", "subcategory", "source", "descr")).lower()
        if not proven and not re.search(pat, blob.replace("_", " ")):
            continue
        if (kind == "matrix" and it.get("category") not in cats) or (kind == "cycle" and it.get("category") != "cycle"):
            continue                                       # a SWOT or 2x2 is a matrix: a text layout found by
                                                           # structure would lose the four quadrants' meaning;
                                                           # a cycle takes a ring, never a row of phases
        if kind != "cycle" and it.get("category") == "cycle" and not re.search(r"section|segment|part", blob):
            continue                                       # 0.0.34: a list may take a sectioned ring, never a loop
        grid = share_mode and iid in DATA_GRIDS
        if kind in OFF_MEANING and not grid and OFF_MEANING[kind].search(blob.replace("_", " ")):
            continue                                   # 0.0.34: a shape that means something else (a pyramid for a
                                                       # summary, team photos for figures) is never used
        modes = [(b_, False) for b_ in ((False, True) if has_side else (False,))]
        if kind == "matrix" and has_side:
            modes = [(True, False)]                        # four cells squeezed into the left half left the right half
        nb = _narrow_box(iid) if has_side and not hd and kind != "matrix" else None     # empty but for one line
        if nb:
            modes.insert(0, ("split", False))              # a round or tall layout at its own width, words beside
        if hd:
            pass                                           # its name goes over the drawing alone: no list beside it
        elif kind == "cycle" and not has_side:          # 0.0.33: a round diagram beside its numbered steps
            modes.append((False, True))
        elif kind in ("cycle", "process") and has_side and os.environ.get("MH_LIBRARY_STEPS_SIDE", "1") != "0":
            modes.append((False, True))                 # 0.0.34: diagram, its numbered steps, then the slide's notes
        elif kind in STEPS_KINDS and os.environ.get("MH_LIBRARY_STEPS_ALL", "1") != "0":
            modes.append((False, True))                 # 0.0.34: any list slide may be a shape diagram, its points
                                                        # numbered beside it (the user: "all slides use shapes like this")
        if grid:                                           # a dot grid: name and share on the grid, what each part
            gsp = DATA_GRIDS[iid]                          # is goes beside it; spare grids take a blank figure and
            gunits = [dict(u, body="") for u in units] + [   # are removed when drawn
                {"head": "-", "value": "0%", "body": "", "prov": None, "icon": None}] * (gsp["cols"] - len(units))
            if len(units) > gsp["cols"] + 1:
                continue
            gunits = gunits[:gsp["cols"]]                  # one share more than grids: drawn as a copy of the last
                                                           # grid (data_fill), its words written there
            gside = dict(side)
            if not gside.get("bullets"):
                gside["bullets"] = [{"text": f"**{u['head']}:** {u['body']}", "prov": u.get("prov")}
                                    for u in units if u.get("body")]
            if len(units) > gsp["cols"]:                   # a grid more than the template: the grids across the
                f = fit(iid, gunits, _boxes(bool(_t(gside.get("takeaway")) or gside.get("bullets")), True,
                                            gside.get("takeaway"), gside.get("bullets")), False)   # body, notes below
                gbelow = True
            elif len(units) < gsp["cols"]:                 # fewer figures than grids: the spare grid is dropped and
                from . import parts as P                   # the kept ones spread over the left part (data_fill), the
                bx_, by_, bw_, bh_ = P.regions("full", R_BODY_Y() + 0.05, R_BODY_B())[0]   # words in the column
                f = None                                   # beside them
                if gside.get("bullets") or _t(gside.get("takeaway")):
                    f = fit(iid, gunits, (bx_, by_, 0.8 * bw_, bh_), False)
                    if f:                                  # one grid: half the body, the notes as numbered rows
                        f["split"] = (0.68 if len(units) > 1 else 0.46) * bw_   # down the other half
                        gbelow = "split"
                        if len(units) == 1 and len(gside.get("bullets") or []) >= 3:
                            gside["takeaway"] = None
                if not f:
                    f = fit(iid, gunits, _boxes(bool(_t(gside.get("takeaway")) or gside.get("bullets")), True,
                                                gside.get("takeaway"), gside.get("bullets")), False)
                    gbelow = True
            else:
                f = fit(iid, gunits, _boxes(bool(_t(gside.get("takeaway")) or gside.get("bullets")), False,
                                            gside.get("takeaway"), gside.get("bullets")), False)
                gbelow = False
            if not f and len(units) == gsp["cols"]:
                f = fit(iid, gunits, _boxes(bool(_t(gside.get("takeaway")) or gside.get("bullets")), True,
                                            gside.get("takeaway"), gside.get("bullets")), False)
                gbelow = True
            if f:
                side = gside
                tk = side.get("takeaway")
                has_side = bool(_t(tk) or side.get("bullets"))
                best_key, best = (-1,), (iid, f, gbelow, False, None)
                break
            continue
        for below, steps in modes:
            adapt = None
            if steps:
                heads = [dict(u, head=u["value"] or u["head"], value="", body="") if kind == "figures"
                         else dict(u, body="") for u in units]   # a figure's number goes in its shape
                f = fit(iid, heads, _steps_box(has_side), False, own=CPG.is_own(it))
                if f and f["slots"] and any("\n" in str(v.get("text")) for v in f["slots"].values()):
                    f = None
            elif below == "split":
                f = fit(iid, units, nb, kind == "matrix")
                if f:
                    f["split"] = nb[2]
            else:
                got_ = LF.fitted(iid, kind, units, _boxes(has_side, below, tk, side.get("bullets"), hd), labs.get(iid))
                f, adapt = got_ or (None, None)
            if not f:
                continue
            if not steps and _small_figure(kind, f):
                break                                  # a figure is the largest text on its block, 18 pt or more
            if kind in ("process", "timeline") and not steps and not adapt and not _advances(iid, f, units):
                continue                               # steps stacked in one column (a cause-and-effect list):
                                                       # a process reads left to right
            if has_side and below is False and f["aspect"] > 2.1:
                continue                               # a wide layout squeezed beside the text: below instead
            match = len(title_w & _words(blob))
            ring = kind == "cycle" and bool(f.get("region"))   # a round slide drawn round, first
            key = (-grid, not CPG.is_own(it), sk_rank.get(iid, 99), -ring, -bool(f.get("inshape")), -match, f["unused"], f["loose"], -(it.get("golden") is not None), -(it.get("quality") or 0),
                   -(it.get("score") or 0), str(below), steps, iid)
            if best_key is None or key < best_key:
                best_key, best = key, (iid, f, below, steps, adapt)
            break
    if not best or (share_mode and best[0] not in DATA_GRIDS and os.environ.get("MH_LIBRARY_DATA_GRIDS", "1") != "0"):
        return None                                        # shares: a data grid, else the native picture (a row of
    iid, f, below, steps, adapt = best                     # chevrons says "steps", not "parts of a whole")
    lib = {k: v for k, v in s.items() if k not in CONTENT_KEYS and k != "archetype"}
    lib.update({"archetype": "library", "item": iid, "slots": f["slots"], "nums": f["nums"],
                "fallback": dict(s), "own": CPG.is_own(kb.item(iid)), "form": kind})
    lib.update({"adapt": adapt} if adapt else {"even": f["even"]})
    if hd:
        lib["heading"] = hd
    if f.get("region"):
        lib["region"] = f["region"]
    lib["icon_items"] = [[u.get("icon"), u["head"], u["body"]] for u in units]   # the template's icons become these
    if share_mode and iid in DATA_GRIDS:
        lib["shares"] = shares
        lib["share_words"] = [[u["value"], u["head"]] for u in units]
        if side.get("basis"):                              # what a grid stands for, and the chart's words for its
            fn = [re.sub(r"\bBars\b", "The grids", re.sub(r"\bbars\b", "grids", str(x)))   # own marks
                  for x in (s.get("footnotes") or [])]
            lib["footnotes"] = [f"Each grid of 100 dots is all {re.sub(r'^of ', '', side['basis'])}; "
                                f"one dot is 1%."] + fn
    if _t(tk):
        lib["takeaway"] = tk if isinstance(tk, dict) else {"text": _t(tk)}
    if side.get("bullets"):
        lib["bullets"] = side["bullets"]
    if below == "split":
        lib["text_place"], lib["split"] = "split", round(f["split"], 3)
    elif below and has_side:
        lib["text_place"] = "below"
    if steps:                                              # the list beside the diagram: number, name, text
        lib["text_place"] = "steps"
        lib["steps"] = [{"title": (u["value"] if kind == "figures" and u["value"] else u["head"] or u["value"]),
                         "text": (u["head"] if kind == "figures" and u["value"] else u["body"]), "prov": u.get("prov")}
                        for u in units]
    return lib


_SIZING = re.compile(r"(?i)^\s*(?:TAM|SAM|SOM)\b|\b(?:total|serviceable)\s+(?:addressable|available|obtainable)\b"
                     r"|\bobtainable market\b")
_MONEY = re.compile(r"^\s*(?P<cur>[$\u20ac\u00a3\u00a5]|[A-Z]{3}\s?)?\s*(?P<num>\d[\d,]*(?:\.\d+)?)\s*"
                    r"(?P<mag>tn|trillion|bn|billion|b|mn|million|m|k|thousand)?\s*$", re.I)


def market_sizing(s: dict) -> dict | None:
    """A funnel or pyramid whose stages are TAM, SAM and SOM, as the engine's own market sizing diagram (nested
    circles with each tier's value, basis and share of the tier above), or None. Phase 2: for a TAM/SAM/SOM slide
    the native market_sizing diagram beats a library funnel."""
    if not isinstance(s, dict) or s.get("archetype") not in ("funnel", "pyramid"):
        return None
    items = s.get("stages") if s.get("archetype") == "funnel" else s.get("levels")
    items = [it for it in items or [] if isinstance(it, dict)]
    if not 2 <= len(items) <= 4:
        return None
    heads = [_t(it.get("label") or it.get("title")) for it in items]
    if sum(1 for h in heads if _SIZING.search(h)) < 2:
        return None
    tiers, units = [], set()
    for it, head in zip(items, heads):
        m = _MONEY.match(_t(it.get("value")))
        if not m:
            return None
        mag = (m.group("mag") or "").lower()
        mag = {"trillion": "tn", "billion": "bn", "b": "bn", "million": "m", "mn": "m", "thousand": "k"}.get(mag, mag)
        cur = (m.group("cur") or "").strip()
        units.add(f"{cur}{' ' if len(cur) == 3 else ''}{mag}".strip())
        short = re.match(r"(?i)\s*(TAM|SAM|SOM)\b", head)
        tiers.append({"label": short.group(1).upper() if short else head,
                      "name": head if not short or len(head) > 4 else "",
                      "value": float(m.group("num").replace(",", "")),
                      "basis": _t(it.get("text") or it.get("detail")),
                      **({"prov": it["prov"]} if it.get("prov") else {})})
    if len(units) != 1:
        return None
    out = {k: v for k, v in s.items() if k not in ("stages", "levels", "archetype")}
    out.update({"archetype": "market_sizing", "unit": units.pop(), "tiers": tiers, "highlight": len(tiers) - 1})
    return out


def _order_texts(s: dict) -> list[str]:
    """The texts that must show, in order: each unit's name; for text blocks every line of each block as well (a
    block that loses a bullet loses to the native slide)."""
    got = units_of(s)
    if not got:
        return []
    out = [u["head"] or u["value"] for u in got[1]]
    if got[0] == "text":
        out += [ln for u in got[1] for ln in (u["body"] or "").split("\n") if ln.strip()]
    return out


def _off_sketch(s: dict, iid: str) -> bool:
    """True when the sketch rules a layout out for this slide: drawn as pictures (birds, a road, 3-D blocks) or
    labelled as another structure than the slide's (a pyramid for a funnel)."""
    try:
        from . import sketch as SK
        if not SK.on():
            return False
        if SK.pictorial(iid) >= 2:
            return True
        got = units_of(s)
        lab = SK._labels().get(iid)
        return bool(got and lab and got[0] in SK.LABEL_KINDS and lab.get("kind") not in SK.LABEL_KINDS[got[0]])
    except Exception as _swx:                              # noqa: BLE001
        swallowed(_swx, "forge.library_pick.off_sketch")
        return False


def _read(s) -> tuple:
    """units_of(), or ("", [], {}) for a slide that cannot be read: the planner never breaks a deck."""
    try:
        return units_of(s) or ("", [], {})
    except Exception as _swx:                              # noqa: BLE001 - drawn natively, which reports what is wrong
        swallowed(_swx, "forge.library_pick.read")
        return "", [], {}


def _ours_only() -> bool:
    """Only meshpool's own libraries are there (the one in the installer, the one it fetches), and their layouts are
    compared with the engine's own pages."""
    return os.environ.get("MH_LIBRARY_CHECK", "1") != "0" and all(o in (kb.BUILTIN, kb.ONLINE) for o, _root in kb.roots())


def native_best(s: dict) -> bool:
    """Whether no layout is searched for: only meshpool's own libraries are there, and the engine's own page draws this
    kind of content better than any layout in them (libcheck.settled). The search alone took a fifth of a deck's drawing."""
    if not _ours_only():
        return False                                       # the client's own pages are always looked at
    from . import libcheck
    kind, units, _side = _read(s)
    return libcheck.settled({"form": kind, "shares": [u["share"] for u in units if isinstance(u.get("share"), float)]}, own=False)


def prefer(slides: list) -> list:
    """The planner step over a deck: each slide a library layout fits is drawn from it (its fallback is the slide as
    written), but only when the layout beats the engine's own drawing of the slide (libcheck.compare: every check
    the native slide passes, no arrow against the diagram's order, no gray or ghost template leftovers, no more empty
    space, type sizes inside the deck's scale). A layout is used once per deck. A TAM/SAM/SOM funnel is drawn as
    the native market sizing diagram. Slides it does not fit are returned as they are."""
    if TRIAL.get("depth"):
        return slides
    out, used = [], set()
    LAST.clear()
    LAST_MISS.clear()
    CHOSEN.clear()
    OWN.clear()
    PART_USED.clear()
    for s in slides:
        ms = market_sizing(s) if isinstance(s, dict) and not s.get("fixed") else None
        if ms:
            out.append(ms)
            continue
        lib = None
        tried: set = set()
        native: dict = {}                                  # the slide's own drawing, measured once for all its trials
        TRIAL["tried"] = tried
        look = on() and isinstance(s, dict) and not s.get("fixed") and s.get("library") is not False
        if look and native_best(s):
            from . import libcheck
            LAST.append((str(s.get("title") or ""), "", [libcheck.SETTLED]))
            look = False
        again = look and _read(s)[0] == "matrix"           # our SWOT and theirs, cell against cell: the same layout twice
        whole = s
        if again:
            s = _in_budget(s)
        for _ in range(TRIES if look else 0):              # the best fitting layout, then the next, at most TRIES
            try:
                lib = choose(s, tried if again else used | tried)
            except Exception:                              # noqa: BLE001 - the planner never breaks a deck
                lib = None
            if lib and drops(said(s), lib):                # the page has no room for all that the slide says: the next
                LAST.append((str(s.get("title") or ""), lib["item"], ["it leaves out words of the slide"]))
                tried.add(lib["item"])
                lib = None
                continue
            if lib and _off_sketch(s, lib["item"]):
                LAST.append((str(s.get("title") or ""), lib["item"], ["drawn as a picture or another structure"]))
                tried.add(lib["item"])
                lib = None
                continue
            if not lib or os.environ.get("MH_LIBRARY_CHECK", "1") == "0":
                break
            from . import libcheck
            from .client_pages import faults
            why = faults(lib, libcheck.judged(lib, s, _order_texts(s), TRIAL.get("template"), native))
            if not why:
                break
            LAST.append((str(s.get("title") or ""), lib["item"], why))
            tried.add(lib["item"])
            lib = None
            if why == [libcheck.SETTLED]:                  # nor would the next one be: none is drawn
                break
        if lib:
            used.add(lib["item"])
            CHOSEN[len(out) + 1] = lib["item"]
            if lib.get("own"):
                OWN.add(len(out) + 1)
            out.append(lib)
        else:
            out.append(whole)
    return out


def _in_budget(s: dict) -> dict:
    """The slide at its density mode's limits before its words go into a layout, as the native page gets it. Cut afterwards, a
    quadrant was one long line to the budget and lost all its points but the first; uncut, the layout broke the cap."""
    from . import render as R
    from .density import DEFAULT, condense
    from .density import normalize as mode
    try:
        return {**condense(s, mode(s.get("density") or R.DENSITY.get("deck")) or DEFAULT), "_in_budget": True}
    except Exception as _swx:                              # noqa: BLE001 - as the writer gave it
        swallowed(_swx, "forge.library_pick.in_budget")
        return s


CHOSEN: dict = {}                      # slide number -> library item, of the last deck prefer() planned
OWN: set = set()                       # of those, the slides drawn on a page of the client's own library

# what a library slide may never bring to a deck: the render checks, empty space, overlaps, overflow
GUARD = re.compile(r"^(?:P1|P5|P6|P9|P12|P17|P20|P37)$")


GUARD_SEEN: dict = {}                     # slide -> (hard findings, empty share %) of its library drawing


def _guard_score(res: dict, n: int) -> tuple[int, int]:
    """(layout findings other than P20, the largest empty share in % P20 reports) of slide n in `res`."""
    hard, empty = 0, 0
    for f in res.get("failures") or []:
        f = f if isinstance(f, dict) else getattr(f, "__dict__", {})
        if f.get("slide") != n or not GUARD.match(str(f.get("rule") or "")):
            continue
        if f.get("rule") == "P20":
            m = re.search(r"(\d+)% of (?:the body|it blank)", str(f.get("message") or ""))
            empty = max(empty, int(m.group(1)) if m else 100)
        else:
            hard += 1
    return hard, empty


def regressed(res: dict) -> list[int]:
    """Slide numbers drawn from the library that failed a layout check in `res` (validate_pptx's result). The build
    draws those slides natively and checks again, so a library layout never costs the deck a finding."""
    GUARD_SEEN.clear()
    if not CHOSEN or os.environ.get("MH_LIBRARY_GUARD", "1") == "0":
        return []
    bad = set()
    for f in res.get("failures") or []:
        f = f if isinstance(f, dict) else getattr(f, "__dict__", {})
        n = f.get("slide")
        if isinstance(n, int) and n in CHOSEN and GUARD.match(str(f.get("rule") or "")) \
                and not (n in OWN and f.get("rule") == "P20"):      # the client's own page keeps its white space: the
            bad.add(n)                                              # rewrite may fill it, their design is not dropped
    GUARD_SEEN.update({n: _guard_score(res, n) for n in bad})
    return sorted(bad)


def restore(res: dict) -> list[int]:
    """Slides `regressed` sent to native drawing whose native drawing, checked in `res`, is no better: no fewer layout
    findings and at least as much empty body. Thin content leaves the same void under either drawing (the 20-deck
    run, 14 Dec: library 29/49/22% empty, native 54/58/54%), so the library layout goes back and a rewrite fills it.
    MH_LIBRARY_RESTORE=0 keeps every guarded slide native."""
    if os.environ.get("MH_LIBRARY_RESTORE", "1") == "0":
        return []
    back = []
    for n, (hard, empty) in GUARD_SEEN.items():
        h2, e2 = _guard_score(res, n)
        if hard == 0 and h2 >= hard and e2 >= empty:
            back.append(n)
    return sorted(back)


def hard_failed(res: dict, slides: list[int]) -> list[int]:
    """Of `slides`, those with a layout finding other than P20 in `res`."""
    return [n for n in slides if _guard_score(res, n)[0]]


# ------------------------------------------------------------------ library shapes as parts of a native slide
# A grid slide (a chart beside a process, figures over a roadmap) keeps its own layout; each process, roadmap or row of
# figures in it may be drawn with a library shape fitted to that part's own box, not only whole slides (the user,
# 13 Dec: "make sure we are using the shapes not only as full slides"). The guard in build.draw sends a slide whose
# library part brought a layout finding back to native drawing (s["library"] is False), like a library slide.
PART_USED: set = set()
PART_KIND = {"process": "process", "timeline": "timeline", "stats": "figures"}
PART_SIZES = {"process": (2, 6), "timeline": (3, 6), "figures": (2, 4)}


def _named(ms: list) -> bool:
    """Milestones with a name and what happens then: a library drawing holds the name alone and lost the rest, so the
    roadmap is drawn natively."""
    return any(_t(m.get("label") or m.get("title")) and _t(m.get("text")) for m in ms)


def part_units(part: dict):
    """(kind, units) of a grid part a library shape can draw, or None."""
    t = part.get("type") if isinstance(part, dict) else None
    if t == "process":
        steps = [st if isinstance(st, dict) else {"title": str(st)} for st in part.get("steps") or []]
        units = [{"head": _t(st.get("title") or st.get("label")), "value": "", "body": _t(st.get("text") or st.get("detail")),
                  "prov": st.get("prov"), "icon": st.get("icon") if isinstance(st.get("icon"), str) else None}
                 for st in steps]
        kind = "timeline" if units and all(DATEY.match(u["head"] or "") for u in units) else "process"
    elif t == "timeline":
        ms = [m for m in part.get("milestones") or part.get("items") or [] if isinstance(m, dict)]
        units = [{"head": _t(m.get("date") or m.get("when")), "value": "",
                  "body": _t(m.get("label") or m.get("text") or m.get("title")), "prov": m.get("prov"), "icon": None}
                 for m in ms]
        if _named(ms):
            return None
        if not units or not all(DATEY.match(u["head"] or "") for u in units):
            return None
        kind = "timeline"
    elif t == "stats" and not str(part.get("style") or "").strip():
        its = [i for i in part.get("items") or [] if isinstance(i, dict) and _t(i.get("value"))]
        if not its or not all(re.search(r"\d", _t(i.get("value"))) for i in its):
            return None                                    # words for figures are drawn as points, natively
        units = [{"head": _t(i.get("label") or i.get("text")), "value": _t(i.get("value")), "body": "",
                  "prov": i.get("prov") or part.get("prov"), "icon": i.get("icon") if isinstance(i.get("icon"), str) else None}
                 for i in its]
        kind = "figures"
    else:
        return None
    lo, hi = PART_SIZES[kind]
    if not lo <= len(units) <= hi or not all(u["head"] or u["body"] or u["value"] for u in units):
        return None
    if drops({k: v for k, v in part.items() if k in ("steps", "milestones", "items")}, units):
        return None                                        # a step's date, figure or points have no slot in it
    return kind, units


def _off_part(kind: str, iid: str, n: int = 0) -> bool:
    """The sketch's rules for a part: no layout drawn as pictures, none labelled as another structure, none the
    sketch's search would not offer (ornament, wordless parts, another part count)."""
    try:
        from . import sketch as SK
        if not SK.on():
            return False
        lab = SK._labels().get(iid)
        if SK.pictorial(iid) >= 2:
            return True
        if lab and kind in SK.LABEL_KINDS:
            return SK._score(lab, kind, n, False, False) is None if n else lab.get("kind") not in SK.LABEL_KINDS[kind]
        return False
    except Exception as _swx:                              # noqa: BLE001
        swallowed(_swx, "forge.library_pick.off_part")
        return False


def _small_figure(kind: str, f: dict) -> bool:
    """A figure is the largest text on its block, 18 pt or more: the rule for a whole slide (_choose_index)."""
    return kind == "figures" and (not f.get("value_big") or (f.get("value_pt") or 0) < 18)


def pick_part(part: dict, box: tuple, s: dict | None):
    """A library shape for one part of a native slide: (item id, slots), or None (the part is drawn natively).
    MH_LIBRARY_PARTS=0 turns it off."""
    if os.environ.get("MH_LIBRARY_PARTS", "1") != "1" or not on() or TRIAL.get("depth"):
        return None
    s = s if isinstance(s, dict) else {}
    if s.get("library") is False or s.get("fixed"):
        return None
    if RTL.search(" ".join(str(s.get(k) or "") for k in ("title", "subtitle"))) and \
            os.environ.get("MH_LIBRARY_RTL", "0") != "1":
        return None
    got = part_units(part)
    if not got or box[2] < 2.5 or box[3] < 1.2:
        return None                                        # a sliver of a region: the native part reads better
    kind, units = got
    from . import client_pages as CPG
    mine = CPG.part(kind, units, box, s, PART_USED | set(CHOSEN.values()))
    if mine:                                               # the client's own page of this kind comes first
        return mine
    from .libcheck import settled
    if _ours_only() and settled({"form": kind}, own=False):
        return None                                        # a slanted list of six steps stood in for the engine's six rows
    from . import library_fit as LF
    cats, pat = KINDS[kind]
    pool = []
    try:
        from . import library_index as LX
        pool += [(kb.item(i), True) for i in (LX.candidates(kind, len(units)) if LX.on() else [])]
    except Exception as _swx:                              # noqa: BLE001 - no index: search by category only
        swallowed(_swx, "forge.library_pick.pick_part")
    for cat in cats:
        pool += [(it, False) for it in kb.search(category=cat, scope="full_slide", limit=300)]
    title_w = _words(" ".join(str(s.get(k) or "") for k in ("title", "subtitle")))
    best, seen = None, set()
    for it, proven in pool:
        if not it:
            continue
        iid = it["id"]
        if iid in seen or iid in DENY or iid in PART_USED or iid in CHOSEN.values() \
                or _off_part(kind, iid, len(units)):
            continue
        seen.add(iid)
        if LF.refused(it):
            continue
        blob = " ".join(str(it.get(k) or "") for k in ("title", "subcategory", "source", "descr")).lower()
        if not proven and not re.search(pat, blob.replace("_", " ")):
            continue
        if it.get("category") == "cycle" and not re.search(r"section|segment|part", blob):
            continue                                       # a list never takes a closed loop
        if kind in OFF_MEANING and OFF_MEANING[kind].search(blob.replace("_", " ")):
            continue
        try:
            f, adapt = LF.fitted(iid, kind, units, box) or (None, None)
        except Exception as _swx:                          # noqa: BLE001 - one unreadable layout: the next
            swallowed(_swx, "forge.library_pick.pick_part.fit")
            f, adapt = None, None
        if not f or f.get("unused") or _small_figure(kind, f):
            continue                                       # a slot left empty reads as a gap in a small part
        key = (not proven, bool(adapt), f.get("loose") or 0, -len(title_w & _words(blob)), -(it.get("quality") or 0), iid)
        if best is None or key < best[0]:
            best = (key, iid, f, adapt)
    if best is None:
        return _part_registry(kind, units, box, title_w)
    return best[1], best[2]["slots"], {**({"adapt": best[3]} if best[3] else {"even": best[2]["even"]}), "nums": best[2]["nums"]}


def _part_registry(kind: str, units: list, box: tuple, title_w: set):
    """The registry's re-count step for a part: a layout of the same job re-counted to the part's units and re-spaced
    to the part's box (assets/adapt.py). (item, slots, adapt) or None."""
    if not _registry_on():
        return None
    from .assets import adapt as AD
    from .assets import registry as RG
    from .assets import signature as SG
    try:
        if not RG.ready():
            return None                                    # a part never starts the registry's build (whole slides do)
    except Exception as _swx:                              # noqa: BLE001
        swallowed(_swx, "forge.library_pick.part_registry.ready")
        return None
    job = SG.JOB_OF.get(kind, kind)
    asp = box[2] / max(0.1, box[3])
    sig = SG.make(job, len(units), "light", SG.VISUAL_OF.get(kind, "plain"), "nodata", "part", (),
                  "wide" if asp > 1.6 else "square")
    try:
        cands = RG.lookup(sig, used=PART_USED | set(CHOSEN.values()), limit=40, steps=(1, 2, 3))
    except Exception as _swx:                              # noqa: BLE001 - no registry: the native part
        swallowed(_swx, "forge.library_pick.part_registry")
        return None
    best = None
    for c in cands:
        a = RG.asset(c["asset_id"]) or {}
        item = a.get("item")
        if a.get("job") != job or not item or item in DENY:
            continue
        blob = (a.get("text") or "").lower()
        if kind in OFF_MEANING and OFF_MEANING[kind].search(blob.replace("_", " ")):
            continue
        st0 = structure(item)
        rec = RG.recipe(c["asset_id"])
        if not st0 or not rec:
            continue
        rkind = (c.get("ops") or {}).get("recount_kind") or ""
        if not rkind:
            continue                                       # only a layout the registry can re-count and re-space
        adapt = {"units": rec.get("units") or [], "kind": rkind, "n": len(units), "box_aspect": asp,
                 "keep": c.get("keep")}
        try:
            pl = AD.plan(AD.rects_of(item), adapt["units"], rkind, adapt["n"], asp, adapt["keep"])
            st1 = AD.to_structure(st0, pl, rec.get("pictures") or []) if pl else None
            f = fit(item, units, box, False, st=st1) if st1 else None
        except Exception as _swx:                          # noqa: BLE001 - one unreadable layout: the next
            swallowed(_swx, "forge.library_pick.part_registry.fit")
            f = None
        if not f or f.get("unused") or _small_figure(kind, f):
            continue
        key = (c["step"], f.get("loose") or 0, -len(title_w & _words(blob)), -(a.get("quality") or 0), c["asset_id"])
        if best is None or key < best[0]:
            best = (key, item, f, adapt)
    if best is None:
        return None
    return best[1], best[2]["slots"], {"adapt": best[3], "nums": best[2]["nums"]}
