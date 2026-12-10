"""The library query layer (flag MH_LIBRARY_QUERY=1, off by default): two model choices around the keyed library.

1. QUERY: the model names the look it wants from a closed vocabulary (VOCAB: process chevrons, cycle, timeline, text blocks, 2x2
   matrix ...), aiming for the best look and steered away from the looks the deck already used (diversity, so it does not overfit
   to the same few pieces). Each key maps to code (library_pick.choose(kind=...)) that returns N fitting candidates from one area.
2. PICK: the N candidates are drawn into one scratch deck, rendered, and shown as ONE numbered contact sheet; the model picks the
   one it wants by look (or 0 to keep the engine's own drawing). The content is then written into that piece by the existing
   library step, so every check (fit, libcheck) still applies.

Nothing here invents a key or a piece: an answer outside the vocabulary or the sheet is ignored and the deterministic step runs.
"""
from __future__ import annotations

import io
import os
import re
import tempfile

from meshpool_harness.core.swallowed import swallowed

VOCAB = {
    "process": "numbered steps left to right (chevrons or arrows): a method, a sequence, a plan",
    "cycle": "a loop or flywheel: things that feed each other, a repeating cycle",
    "timeline": "dated milestones along a line: a roadmap, a history, a schedule (needs dates)",
    "text": "two to four framed blocks side by side: pillars, options, key messages",
    "matrix": "a 2x2 or four-quadrant grid: a framework, four areas",
    "funnel": "narrowing stages from wide to small",
    "pyramid": "layers from a base up: a hierarchy",
    "venn": "overlapping sets and what they share",
    "agenda": "a vertical list of sections",
}


class _State:
    client = None
    model = None
    task_id = "libq"
    template = None
    used: dict = {}


STATE = _State()


def on() -> bool:
    return os.environ.get("MH_LIBRARY_QUERY", "0") == "1" and STATE.client is not None


def set_client(client, model: str | None = None, task_id: str = "libq") -> None:
    STATE.client, STATE.model, STATE.task_id = client, model, task_id
    STATE.used = {}


def _ask(system: str, user: str, images: list | None = None, max_tokens: int = 200) -> str:
    content = [{"type": "text", "text": user}] + list(images or [])
    r = STATE.client.chat(model=STATE.model or "", messages=[{"role": "system", "content": system},
                                                            {"role": "user", "content": content if images else user}],
                          max_tokens=max_tokens, temperature=0.2, task_id=STATE.task_id, role="worker")
    return r["choices"][0]["message"].get("content") or ""


def ask_look(s: dict, options: tuple[str, ...]) -> str | None:
    """The look the model wants for this slide, one key of `options` (never outside it), steered to vary across the deck."""
    if len(options) < 2:
        return options[0] if options else None
    seen = ", ".join(f"{k} x{n}" for k, n in sorted(STATE.used.items())) or "none yet"
    menu = "\n".join(f"- {k}: {VOCAB.get(k, k)}" for k in options)
    ans = _ask("You choose the visual form of one consulting slide. Pick the look that makes this content easiest to read and best "
               "looking, and vary the looks across the deck: avoid a look the deck already used a lot. Reply with exactly one key "
               "from the list, nothing else.",
               f"Slide title: {s.get('title')}\nLooks the deck has used so far: {seen}\nOptions:\n{menu}")
    word = re.sub(r"[^a-z0-9_]+", " ", ans.lower()).split()
    return next((w for w in word if w in options), None)


def sheet(cands: list[dict]) -> tuple[bytes, int] | None:
    """The candidates drawn in one scratch deck, rendered, as one numbered contact sheet (png bytes, count)."""
    try:
        from PIL import Image, ImageDraw
        from . import render as R
        from .library_pick import TRIAL
        from .review import render_pngs
        d = tempfile.mkdtemp(prefix="libq_")
        p = os.path.join(d, "c.pptx")
        TRIAL["depth"] = TRIAL.get("depth", 0) + 1
        try:
            R._render([dict(c) for c in cands], p, STATE.template or R.default_template(), carry=False)
        finally:
            TRIAL["depth"] -= 1
        pngs = render_pngs(p, d, width_px=640)
        if not pngs:
            return None
        tiles = [Image.open(x[1]).convert("RGB") for x in pngs]
        w, h = tiles[0].size
        cols = 2 if len(tiles) > 1 else 1
        rows = (len(tiles) + cols - 1) // cols
        sh = Image.new("RGB", (cols * (w + 8) + 8, rows * (h + 8) + 8), "#888888")
        dr = ImageDraw.Draw(sh)
        for i, t in enumerate(tiles):
            x, y = 8 + (i % cols) * (w + 8), 8 + (i // cols) * (h + 8)
            sh.paste(t, (x, y))
            dr.rectangle([x, y, x + 46, y + 40], fill="#C00000")
            dr.text((x + 14, y + 12), str(i + 1), fill="white")
        b = io.BytesIO()
        sh.save(b, "PNG")
        return b.getvalue(), len(tiles)
    except Exception as e:  # noqa: BLE001
        swallowed(e, "forge.library_query.sheet")
        return None


def pick(s: dict, cands: list[dict]) -> dict | None:
    """The candidate the model chooses by look from one contact sheet; None keeps the deterministic choice."""
    if len(cands) < 2:
        return cands[0] if cands else None
    got = sheet(cands)
    if not got:
        return None
    png, n = got
    from .review import image_part
    ans = _ask("You look at a numbered contact sheet of layouts for one slide and pick the one that looks best for this content: "
               "clear structure, balanced, easy to read. Reply with the number only; 0 if none is good.",
               f"Slide title: {s.get('title')}\nChoose 1-{n}, or 0.", [image_part(png)], 20)
    m = re.search(r"\d+", ans or "")
    k = int(m.group(0)) if m else 0
    return cands[k - 1] if 1 <= k <= n else None


def pick_for(s: dict, used: set, tried: set, n: int = 4) -> dict | None:
    """The slide drawn from the library by the two model choices, or None (the deterministic step then runs)."""
    from . import library_pick as LP
    got = LP.units_of(s)
    if not got:
        return None
    options = tuple(k for k in LP.FAMILY.get(got[0], (got[0],)) if k in VOCAB)
    look = ask_look(s, options) or got[0]
    cands = LP.choose(s, used | tried, kind=look, many=n)
    if not cands:
        return None
    chosen = pick(s, cands)
    if chosen:
        STATE.used[look] = STATE.used.get(look, 0) + 1
    return chosen


# ----------------------------------------------------------------------------------------------------- charts and icons
# Chart kinds one chart's data can take safely (same data shape, same reading): the vocabulary is company_skill.CHARTS, the code
# keeps to these families and to each kind's series limits, and the model picks by what the kind is for, varying across the deck.
CHART_FAMILY = {"column": ("column", "bar", "line"), "bar": ("bar", "column"), "line": ("line", "column", "area"),
                "stacked_column": ("stacked_column", "stacked_bar"), "stacked_bar": ("stacked_bar", "stacked_column"),
                "pct_stacked_column": ("pct_stacked_column", "pct_stacked_bar"),
                "pct_stacked_bar": ("pct_stacked_bar", "pct_stacked_column"), "pie": ("pie", "doughnut"),
                "doughnut": ("doughnut", "pie")}


def chart_options(kind: str, n_series: int, n_points: int) -> tuple[str, ...]:
    from .company_skill import CHARTS
    out = []
    for k in CHART_FAMILY.get(kind, (kind,)):
        lo, hi = CHARTS.get(k, {}).get("series", (1, 9))
        if not lo <= max(1, n_series) <= hi:
            continue
        if k == "line" and n_points < 5:                        # a line needs a trend to draw
            continue
        if k in ("area", "stacked_area") and n_points < 6:
            continue
        out.append(k)
    return tuple(out) if kind in out else (kind,) + tuple(out)


def ask_chart(title: str, options: tuple[str, ...]) -> str | None:
    from .company_skill import CHARTS
    if len(options) < 2:
        return None
    seen = ", ".join(f"{k} x{n}" for k, n in sorted(STATE.used.items())) or "none yet"
    menu = "\n".join(f"- {k}: {CHARTS[k]['use']}" for k in options if k in CHARTS)
    ans = _ask("You choose the chart form for one slide. Pick the form that reads best for this message and vary the forms across "
               "the deck. Reply with exactly one key from the list, nothing else.",
               f"Slide title: {title}\nChart forms the deck has used so far: {seen}\nOptions:\n{menu}")
    return next((w for w in re.sub(r"[^a-z0-9_]+", " ", ans.lower()).split() if w in options), None)


def _walk(o, fn):
    if isinstance(o, dict):
        fn(o)
        for v in o.values():
            _walk(v, fn)
    elif isinstance(o, list):
        for v in o:
            _walk(v, fn)


def diversify_charts(slides: list) -> list:
    """Each chart of the deck takes the form the model picks from its family (kept to the kind's rules); only when 2+ are valid."""
    for s in slides:
        if not isinstance(s, dict) or s.get("fixed"):
            continue

        def one(d, s=s):
            ch = d.get("chart") if isinstance(d.get("chart"), dict) else None
            if not ch or not ch.get("kind") or ch.get("fixed"):
                return
            ser = ch.get("series")
            n_ser = len(ser) if isinstance(ser, (list, dict)) else 1
            n_pts = len(ch.get("categories") or [])
            opts = chart_options(str(ch["kind"]), n_ser, n_pts)
            k = ask_chart(str(s.get("title") or ""), opts)
            STATE.used[k or ch["kind"]] = STATE.used.get(k or ch["kind"], 0) + 1
            if k:
                ch["kind"] = k
        _walk(s, one)
    return slides


def icon_alternatives(concept: str, used: dict, n: int = 6) -> list[str]:
    """Distinct icon names for a concept: the deck's own meaning first, then the icon library's search by that meaning."""
    from . import render as R
    out: list[str] = []
    first = R.icon_concept(concept)
    if first:
        out.append(first)
    try:
        from engines import icons as IC
        for r in IC.search(concept, limit=n * 2):
            nm = r.get("name") if isinstance(r, dict) else None
            if nm and nm not in out:
                out.append(nm)
    except Exception as e:  # noqa: BLE001
        swallowed(e, "forge.library_query.icons")
    return [x for x in out if used.get(x, 0) < 2][:n] or out[:1]


def diversify_icons(slides: list) -> list:
    """A concept whose icon the deck already used twice is offered other icons for the same meaning and the model picks one by name."""
    used: dict = {}
    for s in slides:
        if not isinstance(s, dict) or s.get("fixed"):
            continue

        def one(d, s=s):
            c = d.get("icon")
            if not isinstance(c, str) or not c.strip():
                return
            from . import render as R
            cur = R.icon_concept(c) or c
            if used.get(cur, 0) < 2:
                used[cur] = used.get(cur, 0) + 1
                return
            alts = icon_alternatives(c, used)
            if len(alts) < 2:
                return
            ans = _ask("You choose an icon for a slide element. Pick the icon name that pictures the idea best and has not been "
                       "used much in the deck. Reply with exactly one name from the list.",
                       f"Element: {str(d.get('title') or d.get('label') or d.get('heading') or c)[:80]}\nIcons: {', '.join(alts)}\n"
                       f"Used so far: {', '.join(f'{k} x{v}' for k, v in used.items())}", None, 20)
            pick = next((a for a in alts if a in ans), None)
            if pick:
                d["icon"] = pick
                used[pick] = used.get(pick, 0) + 1
        _walk(s, one)
    return slides


def diversify(slides: list) -> list:
    """The deck-level query step (charts, icons) before drawing; the layout looks are chosen later, at the library step."""
    if not on():
        return slides
    for fn in (diversify_charts, diversify_icons):
        try:
            slides = fn(slides)
        except Exception as e:  # noqa: BLE001 - the deck is drawn as written
            swallowed(e, f"forge.library_query.{fn.__name__}")
    return slides
