"""Composition for text-led slides: every slide carries a visual, and no block leaves dead space.

A slide whose evidence is words (argument_only, an exhibit_argument whose chart could not be drawn, the text
fallbacks) is laid out from the content it already has, never padded:
- 2-4 blocks that each lead with a sourced headline figure -> stat columns (the figure big, its sentence under it);
- blocks that are sequential steps (Step 1, Phase 2, Week 3, Q1 2027 ...) -> a process: numbered chevrons over
  the columns;
- otherwise -> one column per block (or one row per item), each marked by an icon chosen by its meaning
  (render.icon_name / render._icon), with hairlines between them.
The type steps up the scale until the blocks use the body; the so-what band follows the blocks at one gap and is as
tall as its text. `relayout` is the deterministic re-layout the build applies when a slide still shows dead space or
no visual after the content repairs.
"""
from __future__ import annotations

import re

from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN

from . import auto_icons as AI
from . import render as R
from . import spacing as SP

# meaning -> a Lucide icon that exists in the bundled set; the first family whose words appear in the text wins
MEANINGS = (
    (r"\brisks?\b|threat|downside|exposure|conflict|critic|break the case", "triangle-alert"),
    (r"fraud|secur|protect|safety|cyber|privacy", "shield-check"),
    (r"take rate|pricing|\bfees?\b|charges?\b|tariff|discount|price war|price cut", "tag"),
    (r"cross-border|global|international|countr|abroad|geograph|regions?\b|worldwide", "globe"),
    (r"payment|card|checkout|transaction|payout|wallet", "credit-card"),
    (r"volume|throughput|processed|transfers?\b", "chart-column"),
    (r"market share|\bshare of\b|mix\b|split\b", "chart-pie"),
    (r"antitrust|regulat|clearance|approval|legal|lawsuit|compliance|governance", "gavel"),
    (r"\beps\b|accreti|dilut|earnings per share", "chart-line"),
    (r"synerg", "combine"),
    (r"valuation|multiple|\bdcf\b|comps?\b|precedent|ev\s*/|premium|price per share|\bprice\b|offer", "gauge"),
    (r"debt|leverage|interest|financ|loan|bond|credit", "landmark"),
    (r"\bcash\b|capital|capex|fund|invest|cheque|check size|equity", "banknote"),
    (r"revenue|sales|backlog|bookings|pipeline|demand", "trending-up"),
    (r"decline|fall|drop|loss|shrink|dilutive", "trending-down"),
    (r"cost|margin|expense|spend", "receipt"),
    (r"customer|client|hyperscaler|user|tenant|shopper|consumer|buyer", "users"),
    (r"partner|deal\b|acqui|merger|takeover|buy\b|stake|ownership|shares", "handshake"),
    (r"integrat|combine|structure|licen", "puzzle"),
    (r"\bgw\b|power|energy|capacity|data cent|compute|gpu|chip|infrastructure", "zap"),
    (r"\btime\b|timing|weeks?\b|deadline|schedule|lead time", "clock"),   # not "year" or "month": every finance
    # line has one, and a clock beside "39.6% of the three-year budget" means nothing (blind review)
    (r"confirm|verify|diligence|check|review|test", "search-check"),
    (r"\bplans?\b|planning|planned|next step|action|roadmap|prepare|\brun\b", "list-checks"),
    (r"growth|scale|expand|grow|grew|rising|rose\b|up \d", "trending-up"),
    (r"supply|logistic|freight|shipping|deliver|warehouse|fleet", "truck"),
    (r"factory|\bplants?\b(?!-based)(?!.*(?:transpir|photosynth|leaves|forest|crops?\b|vegetation|soil))|manufactur"
     r"|production|assembly", "factory"),
    (r"retention|\bretain|loyal|churn|repeat|renewal|satisf", "repeat"),
    (r"brand|marketing|campaign|awareness|advertis", "megaphone"),
    (r"launch|new product|innovat|idea|pilot", "lightbulb"),
    (r"sustainab|carbon|\besg\b|emission|climate|green", "leaf"),
    (r"health|patient|clinic|hospital|nurs|care\b", "heart-pulse"),
    (r"data\b|analytics|insight|dashboard|measure", "database"),
    (r"speed|faster|slower|install time|cycle time|lead time|hours?\b|days?\b", "timer"),
    (r"quality|award|best[- ]in|winner", "award"),
    (r"people|team|talent|hire|hiring|recruit|clinicians?|headcount|workforce|staff", "users"),
    (r"goal|target|aim|objective|recommend|decision|approve", "target"),
    (r"market|competit|rival|peer", "store"),
    (r"technology|software|platform|\bai\b|model", "cpu"),
)
SEQ = re.compile(r"(?i)^\W*(\*\*)?\s*(step\s*\d|phase\s*\d|stage\s*\d|wave\s*\d|week\s*\d|month\s*\d|day\s*\d|"
                 r"q[1-4]\b|h[12]\b|(19|20)\d\d\b|\d+[.)]\s|first\b|second\b|third\b|then\b|next\b|finally\b)")
MAX_ICONS = 6                     # rules.yaml icons.max_per_slide


_ROLE = (r"(?:C[EFOTMPRDIH]O|Chief [A-Z][\w ]{2,30} Officer|(?:Co-?)?[Ff]ounder|Chair(?:man|woman|person)?|President|"
         r"VP(?: of)? [A-Z][\w ]{2,24}|Head of [A-Z][\w ]{2,24}|Managing (?:Director|Partner)|(?:General )?Partner|"
         r"General Manager|Director(?: of [A-Z][\w ]{2,24})?)")
_NAME = r"([A-Z][\w'.-]+(?: [A-Z][\w'.-]+){0,2})"
_PERSON = (re.compile(r"^(" + _ROLE + r")\s*[:,\u2013\u2014-]\s*" + _NAME + r"$"),        # "CEO: Sara", "CTO - Omar"
           re.compile(r"^" + _NAME + r"\s*[:,\u2013\u2014-]\s*(" + _ROLE + r")$"),        # "Sara, CEO"
           re.compile(r"^" + _NAME + r"\s*\((" + _ROLE + r")\)$"),                       # "Sara (CEO)"
           re.compile(r"^(" + _ROLE + r")\s+" + _NAME + r"$"))                              # "CEO Sara"


def person(lead) -> tuple[str, str] | None:
    """(name, role) when a block's lead names one person and their role ("CEO: Sara", "Sara, CEO"), else None."""
    t = plain(lead).strip(" .")
    for k, rx in enumerate(_PERSON):
        m = rx.match(t)
        if m:
            return (m.group(2), m.group(1)) if k in (0, 3) else (m.group(1), m.group(2))
    return None


def plain(t) -> str:
    return re.sub(r"\*\*|\^\w+", "", "" if t is None else str(t)).strip()


def meaning_icon(text: str, taken=()) -> str | None:
    """The icon for a block's meaning, or None when nothing in the text names one (no meaningless dots). Icons
    already used on the slide (`taken`) are skipped, so each block gets its own."""
    t = plain(text).lower()
    ic = R.text_icon(t, 6)                                 # a known concept among the first words (the lexicon)
    if ic and ic not in taken:
        return ic
    hits = []
    for k, (pat, name) in enumerate(MEANINGS):            # the meaning named first in the text wins (a point about
        m = re.search(pat, t)                              # growth that mentions prices is about growth)
        if m:
            hits.append((m.start(), k, name))
    for pos, _, name in sorted(hits)[:1]:                 # its first meaning only, named early: a second choice or
        ic = R.icon_name(name)                             # a word deep in the line gave a clock to "fewer errors"
        if ic not in taken and len(t[:pos].split()) <= 6:  # and a shop to "shopped against the market" (blind
            return ic                                      # review); none is better: the slide then numbers its
    return None                                            # points


def item_icons(items) -> list[str | None]:
    """One distinct icon per item: chosen by its lead first, then by its detail."""
    out: list[str | None] = []
    if not AI.wanted():                                   # 0.0.37: a consulting page numbers its points
        return [None] * len(list(items))
    for it in items:
        ic = R.icon_concept(it.get("icon")) if it.get("icon") else None   # the writer's concept for the point
        if not ic or ic in out:
            ic = meaning_icon(it["lead"], out)            # the lead names it, or the point gets a number
        out.append(ic)
    return out


def headline_figure(text: str) -> tuple[str, str] | None:
    """The first bold phrase with a number: ("$132.5B", "backlog"). The figure as written, the phrase's words as
    its caption."""
    from .common import numbers as number_tokens
    for m in re.finditer(r"\*\*([^*]+)\*\*", text or ""):
        phrase = m.group(1)
        toks = number_tokens(phrase)
        if not toks:
            continue
        raw = toks[0][0]
        if len(raw) > 11:
            continue
        cap = re.sub(r"\s+", " ", phrase.replace(raw, " ")).strip(" ,:;-–—(")
        cap = re.sub(r"^(of|in|a|an|the|at|for)\s+", "", cap, flags=re.I)
        return raw, cap
    return None


def _items(s: dict) -> tuple[str, list[dict]]:
    """(intro, items): the blocks as items {lead, bullets, prov}; a single block's bullets become the items, its
    text the intro line."""
    blocks = [b for b in s.get("blocks") or [] if isinstance(b, dict) and (b.get("text") or b.get("bullets"))]
    norm = lambda b: b if isinstance(b, dict) else {"text": str(b)}  # noqa: E731
    if len(blocks) == 1 and len(blocks[0].get("bullets") or []) >= 2:
        intro = " ".join(x for x in (s.get("intro"), blocks[0].get("text")) if x)
        return intro, [{"lead": norm(b)["text"], "bullets": [], "prov": norm(b).get("prov")}
                       for b in blocks[0]["bullets"]]
    out = []
    for b in blocks:
        bl = [norm(x) for x in b.get("bullets") or []]
        lead = b.get("text") or (bl.pop(0)["text"] if bl else "")
        out.append({"lead": lead, "bullets": bl, "prov": b.get("prov") or next((x.get("prov") for x in bl
                                                                                 if x.get("prov")), None)})
    return s.get("intro") or "", out


def plan_markers(items: list[dict]) -> str:
    """'figures' when every item (2-4) leads with a sourced headline figure, 'process' when the items are
    sequential steps (3+), else 'icons'."""
    if 2 <= len(items) <= 4 and all(headline_figure(it["lead"]) and it.get("prov") for it in items):
        return "figures"
    if len(items) >= 3 and all(SEQ.match(it["lead"] or "") for it in items):
        return "process"
    return "icons"


def _band(ctx, s, sl, n, y, texts, dry=False) -> float:
    """The navy so-what band across the body, as tall as its text."""
    if not texts:
        return 0.0
    cbl = [{"text": t, "size": R.ARGUMENT["callout"] + 1, "bullet": len(texts) > 1, "space_before": 3,
            "color": TC.BACKGROUND_1} for t in texts[:3]]
    cw = R.RIGHT - R.LEFT - 0.5
    ch = min(1.7, R._need(cbl, cw) + 0.26)
    if not dry:
        band = R._fill(sl, R.LEFT, y, R.RIGHT - R.LEFT, ch, TC.TEXT_2, "ov_SoWhat")
        R._shape_text(band, cbl, ctx, n, (R.LEFT + 0.25, y + 0.06, cw, ch - 0.12), MSO_ANCHOR.MIDDLE)
    return ch


SIZES = ((0, 0), (3, 2), (3, 5), (5, 5))         # (lead, bullet) steps over the mode's intro/bullet sizes


def _col_blocks(it, z, figure):
    lead = it["lead"]
    out = []
    if lead:                                              # the column's lead: bold, the one weight step
        out.append({"text": lead, "size": R.ARGUMENT["intro"] + SIZES[z][0], "bold": True, "numbers": False,
                    "prov": it.get("prov")})
    if it.get("role"):                                    # a person's role, under their name, in the accent
        out.append({"text": it["role"], "size": R.ARGUMENT["bullet"] + SIZES[z][1], "bold": True, "numbers": False,
                    "color": TC.ACCENT_1, "space_before": 2})
    for b in it["bullets"]:
        out.append({"text": b["text"], "size": R.ARGUMENT["bullet"] + SIZES[z][1], "bullet": True,
                    "space_before": 4, "prov": b.get("prov")})
    foot = it.get("foot")
    if foot:                                              # who and when, in a band at the foot of the column: the
        fz = max(11, R.ARGUMENT["bullet"] + SIZES[z][1] - 2)   # owner in bold, the timing under it, both smaller
        parts = foot if isinstance(foot, list) else [foot]      # and lighter than the step
        for k_, f_ in enumerate(p_ for p_ in parts if p_):
            out.append({"text": f_, "size": fz, "bold": k_ == 0 and len(parts) > 1, "numbers": False,
                        "color": TC.TEXT_1 if k_ == 0 and len(parts) > 1 else TC.TEXT_2,
                        "space_before": 8 if k_ == 0 else 1})
    return out


def argument_layout(ctx, s, sl, n):
    """argument_only, composed: a visual marker per block, the type grown to use the body, the band after it."""
    R._header(ctx, s, sl, n)
    intro, items = _items(s)
    co = [b["text"] if isinstance(b, dict) else str(b) for b in (s.get("callout") or {}).get("bullets") or []]
    notes = s.get("footnotes") or []
    notes_h = R._notes_h(notes) if notes else 0
    bottom = R.FOOT_RULE_Y - 0.06 - notes_h if notes else R.BODY_B
    if notes:
        ctx.notes_top = R.FOOT_RULE_Y - 0.03 - notes_h
    if not items:
        return
    band_h = _band(ctx, s, sl, n, 0, co, dry=True)
    y = R.BODY_Y + 0.05
    if intro:
        ib = [{"text": intro, "size": R.ARGUMENT["intro"] + 3, "numbers": False}]
        ih = R._need(ib, R.RIGHT - R.LEFT) + 0.05
        R._write(R._box(sl, R.LEFT, y, R.RIGHT - R.LEFT, ih, "Intro"), ib, ctx, n)
        y += ih + 0.15
    avail = bottom - y - (band_h + 0.3 if band_h else 0)
    mode = plan_markers(items)
    last = getattr(ctx, "last_arg", (-9, ""))              # composition variety: two text-led slides in a row never
    form = "columns" if 2 <= len(items) <= 4 else "rows"    # share a form (columns of icons, then rows; or back)
    if last[0] == n - 1 and last[1] == form and form == "columns" and mode not in ("process", "figures"):
        form = "rows"
    elif last[0] == n - 1 and last[1] == "rows" and form == "rows" and 2 <= len(items) <= 4:
        form = "columns"
    ctx.last_arg = (n, form)
    if form == "columns":
        used = _columns(ctx, s, sl, n, items, mode, y, avail)
    else:
        used = _rows(ctx, s, sl, n, items, y, avail)
    if band_h:                                       # a thin page: the band keeps a larger gap (capped), not the foot
        gap = 0.3 + max(0.0, min(R.RHYTHM_MAX - 0.3, avail - used))
        _band(ctx, s, sl, n, min(y + used + gap, bottom - band_h), co)


def _spans(k):
    return {2: [(0, 11), (12, 23)], 3: [(0, 7), (8, 15), (16, 23)], 4: [(0, 5), (6, 11), (12, 17), (18, 23)],
            5: [(0, 3), (5, 8), (10, 13), (15, 18), (20, 23)]}[k]


_DATE = re.compile(r"(?i)\b(?:(\d{1,2})\s+)?(jan\w*|feb\w*|mar\w*|apr\w*|may|jun\w*|jul\w*|aug\w*|sep\w*|oct\w*|"
                   r"nov\w*|dec\w*)\s+(20\d\d)\b|\b(q[1-4])\s+(20\d\d)\b")


def columns_h(items, mode, avail) -> float:
    """The height _columns would fill for these items, without drawing: markers, the text at the largest step the
    columns allow, and the capped rhythm between lines (0.0.40 spacing: a closing page of four short steps drawn as
    columns ended halfway down the body; the caller picks rows instead)."""
    k = len(items)
    cols = [R.span24(a, b) for a, b in _spans(k)]
    mark_h = {"figures": 0.95, "process": 0.62, "icons": 0.72, "badges": 0.62, "people": 1.6}.get(mode, 0.62)
    need = 0.0
    for z in range({2: len(SIZES), 3: 3}.get(k, 2)):
        nz = max(R._need(_col_blocks(it, z, None), w * 0.94) for it, (_, w) in zip(items, cols))
        if nz > 0.9 * (avail - mark_h) and need:
            break
        need = nz
    lines_ = max(len(_col_blocks(it, 0, None)) for it in items)
    left = (avail - mark_h) - need
    rhythm = min(left * 0.85 / (lines_ - 1), 0.32, 12 / 72) * (lines_ - 2) if left > 0.4 and lines_ > 2 else 0.0
    return min(avail, mark_h + need + rhythm)


def _columns(ctx, s, sl, n, items, mode, y, avail) -> float:
    """One column per item under its marker (figure, chevron or icon). Returns the height used."""
    k = len(items)
    cols = [R.span24(a, b) for a, b in _spans(k)]
    whens = [None] * k
    if mode == "process":                                 # a step bar carries each step's date (a row of bare
        short = [None] * k                                # digits says nothing: blind review); a short timing leaves
        for j, it in enumerate(items):                    # the foot, so it is said once; a long one keeps its words
            f_ = it.get("foot")                           # there and gives the bar its first date
            t_ = str(f_[-1]) if isinstance(f_, list) and len(f_) >= 2 and f_[-1] else ""
            m_ = _DATE.search(t_)
            if m_ and m_.group(4):                        # one date form across the bar: "16 Dec 2026", "Q2 2027"
                whens[j] = f"{m_.group(4).upper()} {m_.group(5)}"
            elif m_:
                whens[j] = (m_.group(1) + " " if m_.group(1) else "") + m_.group(2)[:3].capitalize() + " " + m_.group(3)
            elif t_ and len(t_) <= 26:
                whens[j] = t_
            short[j] = bool(t_) and (not m_ or len(t_) - len(m_.group(0)) <= 4)   # the timing is just the date
        if all(whens):
            items = [dict(it, foot=[x for x in it["foot"][:-1] if x]) if short[j] else it
                     for j, it in enumerate(items)]
        else:
            whens = [None] * k
    figs = [headline_figure(it["lead"]) for it in items] if mode == "figures" else [None] * k
    icons = item_icons(items)
    if mode == "icons" and sum(1 for i in icons if i) < k:
        mode = "badges"                                   # one shared look per slide: a number on every column
    who = [person(it["lead"]) for it in items]
    if k >= 2 and all(who) and mode != "process":        # a team: each person under their initials, name then role
        mode = "people"                                   # (p3 battery: "CEO Sara ..." came out as 1-4 in navy
        items = [dict(it, lead=nm, role=rl) for it, (nm, rl) in zip(items, who)]   # dots, roles lost)
    if getattr(ctx, "variant", 0) and mode != "process" and k <= 5 and not any(it.get("foot") for it in items):
        used = _tall_rows(ctx, s, sl, n, items, y, avail, mode == "people", figs if mode == "figures" else None)   # as columns the page broke a spacing rule: rows
        if used:
            return used
    mark_h = {"figures": 0.95, "process": 0.62, "icons": 0.72, "badges": 0.62, "people": 1.6}[mode]
    step_icons = mode == "process" and k >= 2 and all(icons) and len(set(icons)) == k   # each step pictured
    if step_icons:                                        # under its bar (Hamza, Dec 2026: icons barely used)
        mark_h += 0.5
    best = None
    # four columns grow one step at most: at +5 a 2.9 in column set 17 pt detail under a 16 pt lead and ran into the
    # footnote (0.0.38 Harbor deck); measured a little narrower than drawn, as the viewer wraps wider than measured
    for z in range({2: len(SIZES), 3: 3}.get(k, 2)):
        need = max(R._need(_col_blocks(it, z, f), w * 0.94) for it, f, (_, w) in zip(items, figs, cols))
        if need <= avail - mark_h or best is None:
            best = (z, need)
        if need > 0.9 * (avail - mark_h):
            break
    z, need = best
    body_h = min(avail - mark_h, need)
    # what the largest type still leaves goes into an even rhythm between the lines of each column, capped (BCG
    # benchmark: two short columns ended halfway down the body); never into the words
    extra_pt = 0.0
    lines_ = max(len(_col_blocks(it, z, f)) for it, f in zip(items, figs))
    left = (avail - mark_h) - need
    if left > 0.4 and lines_ > 1:
        extra_pt = min(left * 0.85 / (lines_ - 1), 0.32) * 72
        body_h = min(avail - mark_h, need + extra_pt / 72 * (lines_ - 1) + 0.05)
    grid, lead_h, foot_h = None, 0.0, 0.0
    if mode != "figures" and all(it.get("lead") for it in items):   # shared bands across the columns
        grid = []
        for it, f in zip(items, figs):
            bl_ = _col_blocks(it, z, f)
            nf = len([f_ for f_ in it["foot"] if f_]) if isinstance(it.get("foot"), list) else 1
            foot_b = bl_[-nf:] if it.get("foot") and len(bl_) > nf else []
            mid_b = bl_[1:len(bl_) - len(foot_b)]
            det = max([b_["size"] for b_ in mid_b] or [R.ARGUMENT["bullet"]])
            lead_b = [dict(bl_[0], size=min(det + 2, R.T["head"] + 2))] if bl_ else []   # the lead: one step over
                                                                                          # its detail, never under
            if extra_pt:                                  # one even rhythm in every column (capped), so the
                for b_ in mid_b[1:]:                      # columns use the body without ragged gaps
                    b_["space_before"] = (b_.get("space_before") or 0) + min(extra_pt, 12)
            grid.append((lead_b, mid_b, foot_b))
        # measured a little narrower than drawn: a bold lead that just fits two lines here took three in the viewer
        # and ran into its detail (0.0.37 Edita deck, closing page)
        lead_h = max(R._need(g[0], w * 0.92) for g, (_, w) in zip(grid, cols)) if grid else 0.0
        foot_h = max((R._need(g[2], w) for g, (_, w) in zip(grid, cols) if g[2]), default=0.0)
        room = avail - mark_h
        fixed = lead_h + (0.12 if foot_h else 0) + foot_h + 0.08
        mid_need = lambda: max((R._need(g[1], w * 0.94) for g, (_, w) in zip(grid, cols) if g[1]), default=0.0)  # noqa: E731
        if fixed + mid_need() > room:                     # the rhythm never costs a line: drop the extra spacing
            for g in grid:                                # before any detail would be cut
                for b_ in g[1][1:]:
                    b_["space_before"] = 4
        body_h = min(room, max(body_h, fixed + mid_need() + 0.04))   # the bands hold what the leads grew to
    if mode == "people":                                  # a short team row sits in the body's optical middle
        y += max(0.0, (avail - mark_h - body_h) * 0.45)
    for j, (it, (x, w)) in enumerate(zip(items, cols)):
        if mode == "people":
            d = 1.3
            nm = plain(it["lead"])
            ini = "".join(p_[0] for p_ in nm.split()[:2]).upper()
            b = R._fill(sl, x, y, d, d, TC.TEXT_2, f"ov_Avatar{j + 1}", MSO_SHAPE.OVAL)
            R._shape_text(b, [{"text": ini, "size": 24, "bold": True, "numbers": False, "color": TC.BACKGROUND_1,
                               "align": PP_ALIGN.CENTER}], ctx, n, (x, y, d, d), MSO_ANCHOR.MIDDLE)
        elif mode == "figures":
            val, cap = figs[j]
            R._write(R._box(sl, x, y, w, 0.62, f"role_numeral_Figure{j + 1}", MSO_ANCHOR.BOTTOM),
                     [{"text": val, "size": 34 if R.DENSITY["mode"] != "present" else 40, "bold": True,
                       "heading": True, "numbers": False, "color": TC.ACCENT_1, "line_spacing": 1.0,
                       "prov": it.get("prov")}], ctx, n)
            if cap:
                R._write(R._box(sl, x, y + 0.62, w, 0.26, f"FigureLabel{j + 1}"),
                         [{"text": cap[:60], "size": R.T["label"], "bold": True, "numbers": False,
                           "color": TC.TEXT_2}])
        elif mode == "process":
            shp = R._fill(sl, x, y + 0.06, w + (0.12 if j < k - 1 else 0), 0.32,     # a slim step bar, one
                          TC.ACCENT_1,                                                  # colour for every step
                          f"ov_Step{j + 1}", MSO_SHAPE.PENTAGON if j == 0 else MSO_SHAPE.CHEVRON)
            shp.adjustments[0] = 0.3
            no = "" if step_icons and AI.on() and not AI.numbers() else f"{j + 1}"   # an icon names the step
            R._shape_text(shp, [{"text": f"{no}   {whens[j]}".strip() if whens[j] else no, "size": R.T["label"],
                                 "bold": True, "numbers": False,
                                 "color": TC.BACKGROUND_1, "align": PP_ALIGN.CENTER}], ctx, n,
                          (x + 0.2, y + 0.06, w - 0.3, 0.32), MSO_ANCHOR.MIDDLE)
            if step_icons:
                R._icon(sl, icons[j], x, y + 0.56, 0.46, plain(it["lead"])[:60])
        elif mode == "icons" and icons[j]:
            R._icon(sl, icons[j], x, y, 0.52, plain(it["lead"])[:60])
        else:
            d = 0.46
            b = R._fill(sl, x, y + 0.03, d, d, TC.TEXT_2, f"ov_Badge{j + 1}", MSO_SHAPE.OVAL)
            R._shape_text(b, [{"text": str(j + 1), "size": R.T["head"], "bold": True, "numbers": False,
                               "color": TC.BACKGROUND_1, "align": PP_ALIGN.CENTER}], ctx, n,
                          (x, y + 0.03, d, d), MSO_ANCHOR.MIDDLE)
        R._rule(sl, x, y + mark_h - 0.1, w, TC.ACCENT_1, 0.75, f"ov_ColumnRule{j + 1}")
        if grid:                                          # shared bands: leads, then the detail from one line, then
            lead_b, mid_b, foot_b = grid[j]               # who and when on one bottom line in every column
            top_ = y + mark_h
            if lead_b:
                R._write(R._box(sl, x, top_, w, lead_h + 0.04, f"Column{j + 1}"), lead_b, ctx, n)
            mid_h = body_h - lead_h - foot_h - (0.12 if foot_h else 0) - 0.08
            if mid_b:
                bl, dropped = R._trim_to_fit(mid_b, w, mid_h + 0.02, 11)
                R._cut_note(s, dropped)
                R._write(R._box(sl, x, top_ + lead_h + 0.08, w, mid_h + 0.05, f"ColumnDetail{j + 1}"), bl, ctx, n)
            if foot_b:
                R._rule(sl, x, top_ + body_h - foot_h - 0.07, w, TC.ACCENT_5, 0.75, f"ov_FootRule{j + 1}")
                R._write(R._box(sl, x, top_ + body_h - foot_h, w, foot_h + 0.04, f"ColumnFoot{j + 1}"), foot_b,
                         ctx, n)
            continue
        blocks = _col_blocks(it, z, figs[j])
        if extra_pt:
            for b in blocks[1:]:
                b["space_before"] = (b.get("space_before") or 0) + extra_pt
        bl, dropped = R._trim_to_fit(blocks, w, body_h + 0.02, 11)
        R._cut_note(s, dropped)
        R._write(R._box(sl, x, y + mark_h, w, body_h + 0.05, f"Column{j + 1}"), bl, ctx, n)
    return mark_h + body_h


def _figure_bands(ctx, sl, n, items, figs, y, avail) -> float:
    """Points that each rest on a figure, as rows: the figure in a dark block, what it says on the light band."""
    from . import parts as P
    k = len(items)
    rh, lw = (avail - P.ROW_GAP * (k - 1)) / k, R.span24(0, 7)[1]
    w = R.RIGHT - R.LEFT - lw

    def said(it, fig):                                     # "**$2.46** standalone EPS" beside $2.46: the words alone
        rest = re.sub(r"^\*\*" + re.escape(fig[0]) + r"\*\*\s*", "", it["lead"].strip())
        return rest[:1].upper() + rest[1:] if rest and rest != it["lead"].strip() else it["lead"]
    leads = [said(it, f) for it, f in zip(items, figs)]
    items = [dict(it, lead=t) for it, t in zip(items, leads)]

    def words(it, z):
        return [{"text": it["lead"], "size": z + 2, "bold": True, "numbers": False, "prov": it.get("prov")}] + \
            [{"text": b["text"], "size": z, "bullet": len(it["bullets"]) > 1, "space_before": 6, "prov": b.get("prov")}
             for b in it["bullets"]]
    if rh >= SP.HOLLOW_MIN and min(R._need(words(it, 20), w - 0.7) for it in items) < SP.HOLLOW * rh:     # a tall band
        units = [{"head": it["lead"], "when": "", "bullets": it["bullets"], "prov": it.get("prov"),       # with a line in it
                  "figure": {"value": f[0], "label": "", "prov": it.get("prov")}} for it, f in zip(items, figs)]
        plan = P.step_columns_plan(units, R.RIGHT - R.LEFT, avail)
        if plan:
            P.draw_step_columns(ctx, sl, n, units, (R.LEFT, y, R.RIGHT - R.LEFT, avail), plan, name="Figure", count=False)
            return avail
    fz = next((z for z in (44, 40, 36, 32, 28, 24) if all(R._need_w(f[0], z, True) <= lw - 0.4 for f in figs)), None)
    z = next((z for z in (20, 18, 16, 14) if all(R._need(words(it, z), w - 0.7) <= 0.82 * rh for it in items)), None)
    if not fz or not z or fz * 1.2 / 72 > rh - 0.2:
        return 0.0
    for j, it in enumerate(items):
        ry = y + j * (rh + P.ROW_GAP)
        block = R._fill(sl, R.LEFT, ry, lw, rh, TC.TEXT_2, f"role_numeral_Figure{j + 1}")
        P._in_shape(block, [{"text": figs[j][0], "size": fz, "bold": True, "heading": True, "numbers": False,
                             "color": TC.BACKGROUND_1, "align": PP_ALIGN.CENTER, "prov": it.get("prov")}], ctx, n,
                    (0.15, 0.05, 0.15, 0.05), MSO_ANCHOR.MIDDLE)
        band = R._fill(sl, R.LEFT + lw, ry, w, rh, TC.BACKGROUND_2, f"ov_FigureBand{j + 1}")
        P._in_shape(band, words(it, z), ctx, n, (0.35, 0.06, 0.3, 0.06), MSO_ANCHOR.MIDDLE)
    return avail


def _tall_rows(ctx, s, sl, n, items, y, avail, people=False, figs=None, columns=True) -> float:
    """Two to five points as rows that share the whole height: the marker and the lead on the left, the detail on the
    right in lines of a readable length, in two columns when there is much of it. 0 when they do not fit."""
    k = len(items)
    if figs:
        return _figure_bands(ctx, sl, n, items, figs, y, avail)
    if k <= 3 and not people:   # few points: a dark block and a light band for each
        from . import parts as P
        units = P.step_units([{"title": it["lead"], "bullets": it["bullets"], "prov": it.get("prov")} for it in items])
        icons = item_icons(items)
        icons = icons if all(icons) and len(set(icons)) == k else None
        box = (R.LEFT, y, R.RIGHT - R.LEFT, avail)
        plan = P.step_columns_plan(units, box[2], avail, icons) if columns else None
        if plan:
            P.draw_step_columns(ctx, sl, n, units, box, plan, name="Point", count=False, icons=icons)
            return avail
        plan = P.step_rows_plan(units, box[2], avail) if max(len(it["bullets"]) for it in items) <= 4 else None
        if plan:
            P.draw_step_rows(ctx, sl, n, units, box, plan, name="Point", count=False, icons=icons)
            return avail
    rh = avail / k
    icons = item_icons(items)
    use_icons = k <= MAX_ICONS and all(icons) and not people
    lx, lw = R.span24(2 if people else 1, 8)
    dx, dw = R.span24(9, 23)
    dw -= 0.2
    two = max(len(it["bullets"]) for it in items) >= 4
    cw = (dw - R.GUT) / 2 if two else dw

    def halves(it):
        b = it["bullets"]
        return [b[:(len(b) + 1) // 2], b[(len(b) + 1) // 2:]] if two else [b]

    def detail(bs, z):
        return [{"text": b["text"], "size": z, "bullet": len(bs) > 1 or two, "space_before": 5 if q else 0,
                 "prov": b.get("prov")} for q, b in enumerate(bs)]
    for z in (18, 17, 16, 15, 14, 13, 12):
        lead = [[{"text": it["lead"], "size": z + 2, "bold": True, "numbers": False, "prov": it.get("prov")}]
                + ([{"text": it["role"], "size": z, "bold": True, "numbers": False, "color": TC.ACCENT_1}] if it.get("role") else [])
                for it in items]
        if all(R._need(ld, lw - 0.4) <= rh - 0.2 and all(R._need(detail(h, z), cw * 0.96) <= rh - 0.24 for h in halves(it) if h)
               for ld, it in zip(lead, items)):
            break
    else:
        return 0.0
    for j, it in enumerate(items):
        ry, d = y + j * rh, min(0.9, rh - 0.24) if people else 0.5
        R._fill(sl, R.LEFT, ry + 0.05, R.RIGHT - R.LEFT, rh - 0.1, TC.BACKGROUND_2, f"ov_ArgumentRow{j + 1}")
        if use_icons:
            R._icon(sl, icons[j], R.LEFT + 0.2, ry + (rh - d) / 2, d, plain(it["lead"])[:60])
        else:                                              # a person's initials, else the row's number
            b = R._fill(sl, R.LEFT + 0.2, ry + (rh - d) / 2, d, d, TC.TEXT_2, f"ov_{'Avatar' if people else 'Badge'}{j + 1}",
                        MSO_SHAPE.OVAL)
            ini = "".join(p_[0] for p_ in plain(it["lead"]).split()[:2]).upper()
            R._shape_text(b, [{"text": ini if people else str(j + 1), "size": 20 if people else R.T["body"] + 2, "bold": True, "numbers": False,
                               "color": TC.BACKGROUND_1, "align": PP_ALIGN.CENTER}], ctx, n,
                          (R.LEFT + 0.2, ry + (rh - d) / 2, d, d), MSO_ANCHOR.MIDDLE)
        R._write(R._box(sl, lx + 0.4, ry, lw - 0.4, rh, f"RowLead{j + 1}", MSO_ANCHOR.MIDDLE), lead[j], ctx, n)
        for q, h in enumerate(halves(it)):
            if h:
                R._write(R._box(sl, dx + q * (cw + R.GUT), ry, cw, rh, f"RowDetail{j + 1}_{q + 1}", MSO_ANCHOR.MIDDLE),
                         detail(h, z), ctx, n)
    return avail


def _rows(ctx, s, sl, n, items, y, avail) -> float:
    """One row per item: its marker, its lead (bold) on the left, its detail on the right; hairlines between."""
    k = len(items)
    icons = item_icons(items)
    use_icons = k <= MAX_ICONS and all(icons)
    lx, lw = R.span24(1, 8)
    dx, dw = R.span24(9, 23)
    has_detail = any(it["bullets"] for it in items)
    if not has_detail:
        lx, lw = R.span24(1, 23)
    best = None
    for z in range(len(SIZES)):
        hs = []
        for it in items:
            lead = [{"text": it["lead"], "size": R.ARGUMENT["intro"] + SIZES[z][0], "numbers": False}]
            det = [{"text": b["text"], "size": R.ARGUMENT["bullet"] + SIZES[z][1], "bullet": True, "space_before": 3}
                   for b in it["bullets"]]
            hs.append(max(R._need(lead, lw), R._need(det, dw) if det else 0, 0.5) + 0.2)
        if sum(hs) <= avail or best is None:
            best = (z, hs)
        if sum(hs) > 0.9 * avail:
            break
    z, hs = best
    spare = max(0.0, avail - sum(hs))
    if k <= 5 and spare - 0.3 * k > SP.FILL_GAP * avail and not any(it.get("foot") for it in items):
        figs = [headline_figure(it["lead"]) for it in items] if plan_markers(items) == "figures" else None
        used = _tall_rows(ctx, s, sl, n, items, y, avail, figs=figs, columns=False)     # short rows would end high on the page
        if used:
            return used
    gap = min(0.3, spare / max(1, k))                      # a little air per row, never stretched rows
    ry = y
    for j, (it, h) in enumerate(zip(items, hs)):
        h += gap
        if use_icons:
            R._icon(sl, icons[j], R.LEFT, ry + 0.08, 0.44, plain(it["lead"])[:60])
        else:
            d = 0.4
            b = R._fill(sl, R.LEFT, ry + 0.08, d, d, TC.TEXT_2, f"ov_Badge{j + 1}", MSO_SHAPE.OVAL)
            R._shape_text(b, [{"text": str(j + 1), "size": R.T["body"], "bold": True, "numbers": False,
                               "color": TC.BACKGROUND_1, "align": PP_ALIGN.CENTER}], ctx, n,
                          (R.LEFT, ry + 0.08, d, d), MSO_ANCHOR.MIDDLE)
        lead = [{"text": it["lead"], "size": R.ARGUMENT["intro"] + SIZES[z][0], "numbers": False, "prov": it.get("prov")}]
        R._write(R._box(sl, lx, ry + 0.06, lw, h - 0.1, f"RowLead{j + 1}"), lead, ctx, n)
        if it["bullets"]:
            det = [{"text": b["text"], "size": R.ARGUMENT["bullet"] + SIZES[z][1], "bullet": True, "space_before": 3,
                    "prov": b.get("prov")} for b in it["bullets"]]
            det, dropped = R._trim_to_fit(det, dw, h - 0.1, 11)
            R._cut_note(s, dropped)
            R._write(R._box(sl, dx, ry + 0.06, dw, h - 0.1, f"RowDetail{j + 1}"), det, ctx, n)
        if j < k - 1:
            R._rule(sl, R.LEFT, ry + h, R.RIGHT - R.LEFT, TC.ACCENT_5, 0.5, f"ov_RowRule{j + 1}")
        ry += h
    return ry - y
