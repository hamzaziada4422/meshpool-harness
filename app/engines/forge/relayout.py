"""Automatic re-layout of slides whose drawing has an overlap, a clipped label or text that hardly shows.

The rule checks find these on the rendered page (render_qa.py, P37, P31, P33, P1 collisions). They are the renderer's
to fix, not the writer's: nothing in the words is wrong. repair() takes each failing slide down a short ladder, draws
the deck again, keeps a step only when that slide has fewer findings, and puts the slide back when it does not:

    1. label_position   move the data labels (inside the bar, at its base, outside, above, below)
    2. form             the other composition of the same chart slide (column beside the chart, or cards under it)
    3. alternative      the next-ranked visual alternative the storyline gave this slide, if any
                        (slide["visual_alternatives"]: a list of {field: value} overrides, best first)

At most `max_rounds` rounds. A slide still failing after that is listed with the plain reason, so the answer can say
which slide could not be laid out cleanly. Never raises: a slide it cannot move is reported, not lost.
"""
from __future__ import annotations

import copy

from meshpool_harness.numnorm import as_typed

# the renderer-scope findings this module acts on: (rule, check); a check of None means every check of the rule
LAYOUT_CHECKS = {
    ("P1", "render_ink_through_text"), ("P1", "render_line_through_label"), ("P1", "render_low_contrast"),
    ("P1", "render_clipped"), ("P1", "render_text_cut"), ("P1", "render_items_dropped"), ("P1", "render_chart_text_collision"), ("P1", "render_collision"),
    ("P37", None), ("P31", None), ("P33", None),
}
LABEL_CHECKS = {"render_ink_through_text", "render_line_through_label", "render_low_contrast",
                "render_chart_text_collision", "overlay_clash"}
MAX_ROUNDS = 3
_COLUMNY = ("column", "stacked_column", "pct_stacked_column", "bar", "stacked_bar", "pct_stacked_bar", "waterfall")


def layout_failures(res: dict) -> dict[int, list[dict]]:
    """{slide: [failure, ...]} of the layout findings in a validation result."""
    out: dict[int, list[dict]] = {}
    for f in (res or {}).get("failures") or []:
        if f.get("status") != "fail" or f.get("fix_scope") != "renderer" or not f.get("slide"):
            continue
        if (f["rule"], f.get("check")) in LAYOUT_CHECKS or (f["rule"], None) in LAYOUT_CHECKS:
            out.setdefault(int(f["slide"]), []).append(f)
    return out


_LIST_KEYS = ("steps", "rows", "bullets", "items", "risks", "actions")
_LABEL_KEYS = ("title", "text", "action", "step", "name", "lead", "risk", "issue", "label")


def _norm(t: str) -> str:
    import re
    return re.sub(r"[^0-9a-z\u0600-\u06ff]+", "", (t or "").lower())


def _item_label(it) -> str:
    if isinstance(it, str):
        return it
    if isinstance(it, dict):
        for k in _LABEL_KEYS:
            if isinstance(it.get(k), str) and it[k].strip():
                return it[k]
    return ""


def dropped_items(slides: list[dict], pptx_path: str, skip=lambda i: False,
                  moved: dict | None = None) -> dict[int, list[str]]:
    """{slide: [item text, ...]}: list items the slide's JSON promised (steps, rows, bullets...) whose words appear
    nowhere on the drawn slide. Five steps promised and four drawn is the renderer losing one, never a style choice.
    moved: {slide: text} the renderer moved to the slide's notes on purpose (render()'s moved_to_notes); an item found
    there was cut and kept, not lost."""
    from pptx import Presentation
    out: dict[int, list[str]] = {}
    prs = Presentation(pptx_path)
    for n, (sl, s) in enumerate(zip(prs.slides, slides), 1):
        if skip(n - 1) or not isinstance(s, dict) or s.get("archetype") in ("cover", "agenda", "section_divider", "end"):
            continue
        drawn = []
        for sh in sl.shapes:
            if sh.has_text_frame:
                drawn.append(sh.text_frame.text)
            if getattr(sh, "has_table", False) and sh.has_table:
                drawn += [c.text for r in sh.table.rows for c in r.cells]
        blob = _norm(as_typed(" ".join(drawn))) + "|" + _norm(str((moved or {}).get(n) or (moved or {}).get(str(n)) or ""))
        lost = []
        for k in _LIST_KEYS:
            for it in s.get(k) or []:
                lab = _item_label(it)
                key = _norm(lab)[:14]
                if len(key) >= 8 and key not in blob:
                    lost.append(lab.strip()[:50])
        if lost:
            out[n] = lost
    return out


def with_drops(draw, slides: list[dict], pptx_path: str, skip=lambda i: False):
    """draw() that also reports dropped list items as renderer-scope findings (render_items_dropped)."""
    def wrapped():
        r, res = draw()
        try:
            lost = dropped_items(slides, pptx_path, skip, (r or {}).get("moved_to_notes") if isinstance(r, dict) else None)
        except Exception:  # noqa: BLE001 - a check that cannot run adds nothing
            lost = {}
        for n, items in lost.items():
            res.setdefault("failures", []).append({
                "rule": "P1", "check": "render_items_dropped", "status": "fail", "severity": "error",
                "fix_scope": "renderer", "slide": n, "measured": len(items),
                "message": f"Slide {n}: {len(items)} item(s) the slide promised are not drawn: "
                           + "; ".join(f"'{i}'" for i in items[:3]) + "."})
        return r, res
    return wrapped


def weight(fails: list[dict]) -> int:
    """How much is wrong on a slide: every clashing label counts, not every finding (one finding names several)."""
    return sum(max(1, int(f.get("measured") or 1)) for f in fails or [])


def _cycle(cur: str | None, order: list[str]) -> str | None:
    """The next position in `order` after the current one (None: the renderer's own default), or None at the end."""
    seq = [None] + order
    i = seq.index(cur) if cur in seq else 0
    return seq[i + 1] if i + 1 < len(seq) else None


def _ink_step(s: dict, fails: list[dict], tried: list[str] | None = None):
    """Text on a fill that hides it: flip the label colour of one series at a time (dark text first; the series that
    fails is not known from the page, so each is tried in turn and a flip that fixes nothing is put back)."""
    c = s.get("chart")
    if not any(f.get("check") == "render_low_contrast" for f in fails) or not isinstance(c, dict):
        return None
    ser = [x for x in c.get("series") or [] if isinstance(x, dict)]
    for k, se in enumerate(ser):
        tag = f"label_colour:dark:series{k + 1}"
        if (tried is not None and tag in tried) or se.get("label_ink"):
            continue
        new = copy.deepcopy(s)
        new["chart"]["series"][k]["label_ink"] = "dark"
        return new, tag
    return None


def _label_step(s: dict, fails: list[dict]):
    if not any(f.get("check") in LABEL_CHECKS for f in fails):
        return None
    new = copy.deepcopy(s)
    if isinstance(new.get("benchmark"), dict):                      # peer bars with a median line across them
        nxt = _cycle(new.get("label_pos"), ["inside_base", "outside_end"])
        if nxt:
            new["label_pos"] = nxt
            return new, f"label_position:{nxt}"
        return None
    c = new.get("chart")
    if isinstance(c, dict) and (c.get("kind") or "column") != "waterfall":
        horizontal = (c.get("kind") or "column") in ("bar", "stacked_bar", "pct_stacked_bar")
        order = ["inside_end", "inside_base", "outside_end"] if (c.get("kind") or "column") in (
            "bar", "column") else (["center"] if (c.get("kind") or "").startswith(("stacked", "pct")) else
                                   ["below", "right"])
        nxt = _cycle(c.get("label_pos"), order)
        if nxt:
            c["label_pos"] = nxt
            return new, f"label_position:{nxt}" + (" (bars across)" if horizontal else "")
    return None


def _form_step(s: dict, fails: list[dict]):
    try:
        from .render import _chart_kind
        kind = _chart_kind(s)
    except Exception:  # noqa: BLE001
        kind = None
    if kind not in ("flex", "short"):
        return None
    cur = s.get("layout")
    nxt = "band" if cur != "band" else "side"
    new = copy.deepcopy(s)
    new["layout"] = nxt
    return new, f"form:{nxt}"


def _columns_step(s: dict, fails: list[dict]):
    """Rows or steps that run out of room are drawn as columns (the engine's other composition for them)."""
    if not any(f.get("check") in ("render_items_dropped", "render_text_cut", "render_clipped") for f in fails):
        return None
    try:
        from .render import _flex_rows
        if not _flex_rows(s):
            return None
    except Exception:  # noqa: BLE001
        return None
    if s.get("_form") == "columns":
        return None
    new = copy.deepcopy(s)
    new["_form"] = "columns"
    return new, "form:columns"


def _kind_alts(s: dict) -> list[dict]:
    """The visual graph's ranked alternatives (slides.json "alternatives", full entries in "_viz") that only change the
    chart kind of a slide that already has a chart: safe to apply without rewriting the slide's text."""
    v = s.get("_viz") if isinstance(s.get("_viz"), dict) else {}
    ch = s.get("chart") if isinstance(s.get("chart"), dict) else None
    if not ch:
        return []
    out = []
    for a in v.get("alternatives") or []:
        k = a.get("kind") if isinstance(a, dict) else None
        if k and k != ch.get("kind") and (a.get("form") in (None, v.get("form"))):
            out.append({"chart": dict(ch, kind=k)})
    return out


def _alt_step(s: dict, tried: list[str]):
    alts = s.get("visual_alternatives")
    if not isinstance(alts, list):
        alts = _kind_alts(s)
        if not alts:
            return None
        for k, alt in enumerate(alts):
            tag = f"alternative:{k + 1}"
            if tag not in tried:
                return dict(copy.deepcopy(s), **alt), tag
        return None
    for k, alt in enumerate(alts):
        tag = f"alternative:{k + 1}"
        if tag in tried or not isinstance(alt, dict):
            continue
        new = copy.deepcopy({kk: vv for kk, vv in s.items() if kk != "visual_alternatives"})
        new.update({kk: vv for kk, vv in alt.items() if kk not in ("id", "node")})
        new["visual_alternatives"] = [a for j, a in enumerate(alts) if j != k]
        return new, tag
    return None


def next_step(s: dict, tried: list[str], fails: list[dict]):
    """(new slide, step name) for the next untried step that applies, or None."""
    for fn in (lambda: _ink_step(s, fails, tried), lambda: _label_step(s, fails), lambda: _form_step(s, fails), lambda: _columns_step(s, fails), lambda: _alt_step(s, tried)):
        try:
            got = fn()
        except Exception:  # noqa: BLE001 - a step that cannot apply is skipped
            got = None
        if got and got[1] not in tried:
            return got
    return None


def plain(n: int, fails: list[dict], tried: list[str]) -> str:
    """The sentence that says a slide could not be laid out cleanly (for the answer and qa.json)."""
    what = "; ".join(dict.fromkeys(f["message"].split(": ", 1)[-1].rstrip(".") for f in fails))[:220]
    return (f"[layout] Slide {n} could not be laid out cleanly after {len(tried)} automatic "
            f"attempt{'s' if len(tried) != 1 else ''} ({what}). Check it by eye before it goes out.")


def repair(slides: list[dict], draw, skip=lambda i: False, max_rounds: int = MAX_ROUNDS, first=None) -> dict:
    """Re-lay out the failing slides in place. `draw()` renders the deck from `slides` and returns (render, result).
    Returns {"before", "after", "fixed": [slide numbers], "steps": {slide: [...]}, "unresolved": {slide: sentence},
    "rounds"}. `first`: the (render, result) of the deck as it stands, when the caller has it. The caller draws once
    more afterwards."""
    r, res = first if first else draw()
    cur = layout_failures(res)
    rep = {"before": sum(weight(v) for v in cur.values()), "after": None, "fixed": [], "steps": {}, "unresolved": {},
           "rounds": 0, "slides_before": sorted(cur)}
    tried: dict[int, list[str]] = {}
    for _ in range(max_rounds):
        todo = [n for n in sorted(cur) if cur[n] and not skip(n - 1) and 0 < n <= len(slides)]
        saved, changed = {}, {}
        for n in todo:
            got = next_step(slides[n - 1], tried.setdefault(n, []), cur[n])
            if got is None:
                continue
            saved[n] = slides[n - 1]
            slides[n - 1], changed[n] = got
            tried[n].append(got[1])
        if not changed:
            break
        rep["rounds"] += 1
        r, res = draw()
        now = layout_failures(res)
        for n, step in changed.items():
            if weight(now.get(n, [])) < weight(cur.get(n, [])):
                rep["steps"].setdefault(n, []).append(step)
            else:
                slides[n - 1] = saved[n]                            # no better: the slide goes back
        cur = now
        reverted = [n for n, step in changed.items() if slides[n - 1] is saved[n]]
        if reverted:
            r, res = draw()
            cur = layout_failures(res)
    rep["after"] = sum(weight(v) for v in cur.values())
    rep["fixed"] = sorted(n for n in rep["slides_before"] if not cur.get(n))
    for n, fs in cur.items():
        if fs and not skip(n - 1):
            rep["unresolved"][n] = plain(n, fs, tried.get(n, []))
    return rep

