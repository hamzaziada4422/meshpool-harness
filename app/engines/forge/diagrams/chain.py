"""The value chain: the steps in order as chevrons, over each its figure, under each what happens there. Figures that
compare (one unit, none below zero) stand as bars on one scale, so the step that keeps the most is the tallest."""
from __future__ import annotations

import re

from . import MSO_ANCHOR, MSO_SHAPE, P, PP_ALIGN, R, TC, register, txt
from .. import judgement as J

CAP = 8
BAR_MAX = 2.6
CHEV = (0.22, 0.15)    # the point of a chevron, and the blunter one that leaves long names more room


def steps_of(part) -> list[dict]:
    raw = part.get("steps") or part.get("phases") or part.get("stages") or []
    return [st if isinstance(st, dict) else {"title": str(st)} for st in raw][:CAP]


def figure(st) -> str:
    v = next((st[k] for k in ("value", "figure", "share", "margin") if st.get(k) not in (None, "")), "")
    return txt({"text": v.get("value")} if isinstance(v, dict) and v.get("value") is not None else v)


def _amount(t: str):
    """(number, unit) of a figure: "$1.2M" -> (1.2, "$m"), "41%" -> (41, "%"). None when it holds no single number."""
    t = P._plain(t).replace("−", "-").strip()
    m = re.fullmatch(r"([^\d\-]*)(-?\d[\d,]*(?:\.\d+)?)\s*(.*)", t)
    return (float(m.group(2).replace(",", "")), (m.group(1).strip() + m.group(3).strip()).lower()) if m else None


def amounts(steps) -> list[float] | None:
    """The figures as numbers on one scale, or None when they do not compare."""
    got = [_amount(figure(st)) if figure(st) else None for st in steps]
    have = [g for g in got if g]
    if len(have) < 2 or len(have) != len([st for st in steps if figure(st)]) or len({u for _v, u in have}) > 1 or \
            any(v < 0 for v, _u in have) or max(v for v, _u in have) <= 0:
        return None
    return [g[0] if g else 0.0 for g in got]


def _check(p, i) -> list[str]:
    st = steps_of(p)
    if len(st) < 2:
        return [f"'steps' needs 2 to {CAP} entries {{title, value, text}} (got {len(st)})"]
    bad = [j for j, e in enumerate(st, 1) if not txt(e.get("title") or e.get("label"))]
    return [f"steps {bad} have no 'title' (the word in the chevron)"] if bad else []


def _marked(part, steps) -> int | None:
    for j, st in enumerate(steps):
        if st.get("highlight"):
            return j
    hl = part.get("highlight")
    hl = hl[0] if isinstance(hl, list) and len(hl) == 1 else hl
    if isinstance(hl, int) and not isinstance(hl, bool) and 0 <= hl < len(steps):
        return hl
    names = [P._plain(txt(st.get("title") or st.get("label"))).strip().lower() for st in steps]
    return names.index(hl.strip().lower()) if isinstance(hl, str) and hl.strip().lower() in names else None


def p_value_chain(ctx, sl, n, part, box, look, i, s, card):
    x, y, w, h = box
    steps = steps_of(part)
    k = len(steps)
    hl = _marked(part, steps)
    gap = 0.05
    ins = 0.03                                           # a chevron's text area already ends where its two points begin
    vals = amounts(steps)
    figs = [figure(st) for st in steps]

    def body(st, z):
        t = txt(st.get("text") or st.get("lead"))
        bl = [{"text": t, "size": 12 + z, "color": TC.TEXT_1, "prov": st.get("prov")}] if t else []
        return bl + [{"text": txt(b), "size": 12 + z, "bullet": True, "space_before": 4 if bl or q else 0, "color": TC.TEXT_1,
                      "prov": b.get("prov") if isinstance(b, dict) else None} for q, b in enumerate(st.get("bullets") or [])]

    def names(z):
        return [[{"text": txt(st.get("title") or st.get("label")), "size": z, "bold": True, "numbers": False,
                  "color": TC.BACKGROUND_1, "align": PP_ALIGN.CENTER}] for st in steps]
    nz = 0
    for c in CHEV:
        pitch_ = (w - c + gap) / k                       # the last chevron is as wide as the others
        tw_ = pitch_ - gap - c - 2 * ins
        z = next((z for z in range(18, 9, -1) if all(max(J.word_w(wd, z, True) for wd in b[0]["text"].split() or [""]) <= 0.96 * tw_
                                                     and R._need(b, tw_) <= (0.75 if z > 12 else 0.95) for b in names(z))), 0)
        if not nz or z > nz:
            nz, chev, pitch, tw = z, c, pitch_, tw_
        if nz >= 13:
            break
    nz = nz or 10
    colw = pitch - 0.12
    labs = names(nz)
    ch = min(1.0, max(0.6, max(R._need(b, tw) for b in labs) + 0.16))
    fz = next((z for z in range(28, 13, -2) if all(R._need_w(t, z, True) <= colw - 0.05 for t in figs)), 14)
    fh = R._pitch(fz, 1.0) / 72 + 0.08 if any(figs) else 0.0
    least = fh + (0.9 if vals else 0.0)
    text_w = colw - 0.2
    z = next((z for z in range(4, 0, -1) if max(R._need(body(st, z), text_w) for st in steps) <= min(0.4 * h, h - ch - least - 0.3)), 0)
    th = max(R._need(body(st, z), text_w) if body(st, z) else 0.0 for st in steps)
    th = min(th, h - ch - least - 0.15)
    top = h - ch - (th + 0.15 if th > 0 else 0.0)         # what the figures and their bars share
    bar = min(BAR_MAX, max(0.0, top - fh - 0.12)) if vals else 0.0
    used = fh + bar + (0.12 if fh else 0.0)
    cy = y + min(top, used + max(0.0, top - used) * 0.35)  # what is left over is shared above and below, never a hole
    for j, st in enumerate(steps):
        sx = x + j * pitch
        bx = sx + pitch - colw                           # over the middle of the chevron, whose left side is hollow
        on = j == hl
        if figs[j]:
            bh = max(0.03, bar * vals[j] / max(vals)) if vals else 0.0
            if vals:
                b = P._shape(sl, MSO_SHAPE.RECTANGLE, bx + 0.14 * colw, cy - 0.1 - bh, 0.72 * colw, bh, f"ov_ChainBar{i}_{j + 1}",
                             fill=TC.ACCENT_1)
                if not on and hl is not None:
                    J.tinted(b, TC.ACCENT_1, 0.6)
                R._alt(b, f"{labs[j][0]['text']}: {figs[j]}")
            R._write(R._box(sl, bx, cy - 0.1 - bh - fh, colw, fh, f"ov_ChainFigure{i}_{j + 1}", MSO_ANCHOR.BOTTOM),
                     [{"text": figs[j], "size": fz, "bold": True, "numbers": False, "align": PP_ALIGN.CENTER, "line_spacing": 1.0,
                       "color": TC.ACCENT_1 if on or hl is None else TC.TEXT_1, "prov": st.get("value_prov") or st.get("prov")}])
        sw = pitch + chev - gap
        shp = P._shape(sl, MSO_SHAPE.PENTAGON if j == 0 else MSO_SHAPE.CHEVRON, sx, cy, sw, ch, f"ov_ChainStep{i}_{j + 1}",
                       fill=TC.ACCENT_1 if on else TC.TEXT_2)
        shp.adjustments[0] = min(1.0, chev / min(sw, ch))
        # (the first one's text area reaches half way into its point: it is kept clear of it)
        ml, mr = (0.08, chev / 2 + ins) if j == 0 else (ins, ins)
        lab = P._fit_trim(labs[j], tw if j else sw - 0.08 - chev - ins, ch - 0.06, s, f"the name of step {j + 1} of part {i}", ctx, n)
        P._in_shape(shp, lab, ctx, n, (ml, 0.03, mr, 0.03), MSO_ANCHOR.MIDDLE)
        bl = body(st, z)
        if bl:
            bl = P._fit_trim(bl, text_w, th + 0.02, s, f"step {j + 1} of part {i}", ctx, n)
            R._write(R._box(sl, sx + 0.05, cy + ch + 0.15, text_w, th + 0.02, f"ov_ChainText{i}_{j + 1}"), bl, ctx, n)


register("value_chain", p_value_chain, ("steps", "phases", "stages"), _check, min_h=2.6, archetypes=("value_chain",))
