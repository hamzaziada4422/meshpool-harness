"""Market sizing (TAM, SAM, SOM) and Venn diagrams, drawn with preset shapes in theme slots.

Market sizing: nested circles sharing one bottom point (the default; nested bars only when "form": "bars", which
build sets only when the request asks for bars), the focus tier in the accent and the others in tints of it (never a
gray), and for
every tier a row beside the circles: its name, its value large, the basis line that says what the number counts,
and its share of the tier above it (computed from the values: "12% of SAM"). Circle areas follow the values when
the bands between them stay readable; when a tier is too small to show to scale the rings are spaced evenly and a
note under the circles says so.

    {"archetype": "market_sizing", "title": "...", "unit": "$bn",
     "tiers": [{"label": "TAM", "name": "Total addressable market", "value": 18.6,
                "basis": "All SME credit demand in Egypt, 2025", "prov": ["F1"]}, ...],
     "highlight": 2, "takeaway": {...}, "bullets": [...]}

Venn: two or three overlapping circles, each set's title and line written into its circle where it does not overlap
the others, and the overlap's title in the shared middle.

    {"archetype": "venn", "sets": [{"title", "text"}, ...], "overlap": {"title", "text"}}

Design numbers (our own, set against the think-cell measures in docs and the reference sizing slides; nothing copied):
circles at most 0.48 of the box wide, tier rows 0.4 in from the largest circle, leaders 0.75 pt with a 0.07 in dot,
values 24 pt bold (the focus tier in accent1), basis lines 11 pt in the muted text slot.
"""
from __future__ import annotations

import math
import re

from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn

from .. import parts as P
from .. import render as R
from . import register
from .layers import _num
from .radial import _body, _ttl, fit_box

HAIR = 0.75
MIN_BAND = 0.34            # a ring's band must hold its tier name (inches)
MIN_FRAC = 0.24            # the smallest circle, as a share of the largest's diameter


_SHARE_ONLY = re.compile(r"(?i)^\W*(?:about |around |roughly |~)?\d+(?:\.\d+)?(?:\s*[-\u2013]\s*\d+(?:\.\d+)?)?\s*%\s+"
                         r"(?:share\s+)?of\s+(?:the\s+)?(?:[A-Z]{2,5}|tier above|one above)\W*$")


def _not_share(basis: str, j: int) -> str:
    """A tier's basis line that only restates its share of the tier above ("46% of TAM") is said once, by the share
    line computed from the values: the slide printed "46% of TAM" twice and "13% of SAM" over "12-13% of SAM" (p3
    battery)."""
    if j and _SHARE_ONLY.match(basis or ""):
        return ""
    if j:   # "20% of TAM; public and destination charging" printed under the computed "20% of TAM" (10 Dec 2026)
        m = re.match(r"\s*~?\d[\d.,]*\s*(?:-\s*\d[\d.,]*\s*)?%\s+of\s+(?:the\s+)?[A-Za-z]{2,4}\b\s*[;:,.\u2013\u2014-]\s*(.+)",
                     basis or "", re.S)
        if m and m.group(1).strip():
            rest = m.group(1).strip()
            return rest[0].upper() + rest[1:]
    return basis




# ------------------------------------------------------------------ values
_UNIT = re.compile(r"^\s*([A-Z]{1,2}[$€£¥]|[$€£¥]|[A-Z]{3})?\s*(bn|b|mn|mm|m|k|tn|t|thousand|million|billion|"
                   r"trillion)?\s*$", re.I)                   # "US$bn" reads US$56.8bn (a live run: "56.8 US$bn")
_MAG = {"b": "bn", "mm": "m", "mn": "m", "billion": "bn", "million": "m", "thousand": "k", "t": "tn",
        "trillion": "tn"}


def money(v: float, unit: str, dec: int) -> str:
    """12.4 with "$bn" -> "$12.4bn"; with "US$bn" -> "US$12.4bn"; with "EGP bn" -> "EGP 12.4bn"; with "users" ->
    "12.4 users"."""
    body = f"{v:,.{dec}f}"
    m = _UNIT.match(unit or "")
    if m and (m.group(1) or m.group(2)):
        cur, mag = m.group(1) or "", (m.group(2) or "").lower()
        mag = _MAG.get(mag, mag)
        up = {"k": "m", "m": "bn", "bn": "tn"}
        while mag in up and abs(v) >= 1000:               # EGP 1,900bn reads EGP 1.9tn
            v, mag = v / 1000, up[mag]
            body = f"{v:,.{max(1, dec) if abs(v) < 100 else dec}f}".replace(".0" if v == int(v) else "\0", "")
        sep = " " if len(cur) == 3 and cur.isalpha() else ""
        return f"{cur}{sep}{body}{mag}"
    return f"{body} {unit}".strip()


def _compact(v: float, dec: int) -> tuple[str, str]:
    """40000000000 -> ("40", "bn"); 80000000 -> ("80", "m"); 950 -> ("950", "")."""
    for div, mag in ((1e12, "tn"), (1e9, "bn"), (1e6, "m")):
        if abs(v) >= div:
            x = v / div
            body = f"{x:,.1f}" if abs(x) < 100 and abs(x * 10 - round(x * 10)) < 1e-6 and x != int(x) else f"{x:,.0f}"
            return body, mag
    return f"{v:,.{dec}f}", ""


def _shown(v, t: dict, unit: str, dec: int) -> str:
    """A tier's figure as a reader takes it in: "€40bn", never "40,000,000,000 EUR annual revenue / spend by 2030"
    (a live run, 10 Dec 2026: the long form crowded the row and the fit pass cut the figure off the slide). A value
    the writer gave as "€40bn" or "US$13.7bn" is shown as written; a plain number takes a unit that reads as money
    ("$bn", "EUR m"), else it is shortened and keeps the unit's currency or its first word."""
    raw = t.get("value")
    if isinstance(raw, str) and raw.strip() and re.search(r"[^\d.,\s+-]", raw.strip()):
        return P._plain(raw)
    if v is None:
        return P._plain(raw)
    if not unit or _UNIT.match(unit):
        return money(v, unit, dec)
    body, mag = _compact(v, dec)
    cur = re.match(r"\s*([A-Z]{1,2}[$€£¥]|[$€£¥]|[A-Z]{3})\b", unit) or re.match(r"\s*([$€£¥])", unit)
    word = re.search(r"\b(euros?|dollars?|pounds?|sterling)\b", unit, re.I)
    c = cur.group(1) if cur else {"e": "€", "d": "$", "p": "£", "s": "£"}[word.group(1)[0].lower()] if word else ""
    if c:
        return f"{c}{' ' if len(c) == 3 and c.isalpha() else ''}{body}{mag}"
    return f"{body}{mag} {unit}".strip() if len(unit) <= 14 else f"{body}{mag}"


def _tiers(p) -> list[dict]:
    return [t if isinstance(t, dict) else {"label": str(t)} for t in (p.get("tiers") or p.get("levels") or []) if t]


def _val(t):
    return _num(t.get("value"))


def _hl_index(hl, ts):
    """The tier a 'highlight' names: a 0-based index, or a tier label/name ('SOM', 'som', 'Reachable...') as the writer
    prompt describes it. None when it names nothing."""
    if isinstance(hl, bool) or hl is None:
        return None
    if isinstance(hl, int):
        return hl if 0 <= hl < len(ts) else None
    key = str(hl).strip().casefold()
    if not key:
        return None
    if key.lstrip("-").isdigit():
        j = int(key)
        return j if 0 <= j < len(ts) else None
    for j, t in enumerate(ts):
        if key in (str(t.get("label") or "").strip().casefold(), str(t.get("name") or "").strip().casefold()):
            return j
    return None


def _sizing_check(p, i) -> list[str]:
    ts = _tiers(p)
    errs = []
    if not 2 <= len(ts) <= 4:
        errs.append(f"'tiers' needs 2 to 4 entries, largest first (TAM, SAM, SOM), got {len(ts)}")
    nums = []
    for j, t in enumerate(ts):
        if not (t.get("label") or t.get("name")):
            errs.append(f"tier {j + 1} has no 'label' (TAM, SAM, SOM) or 'name'")
        v = _val(t)
        if v is None and not str(t.get("value") or "").strip():
            errs.append(f"tier {j + 1} has no 'value': every tier shows its number")
        if not str(t.get("basis") or t.get("text") or "").strip():
            errs.append(f"tier {j + 1} has no 'basis': one line on what the number counts (whose demand, which "
                        "year, which filter)")
        elif len(str(t.get("basis") or t.get("text")).split()) > 22:
            errs.append(f"tier {j + 1} basis is {len(str(t.get('basis') or t.get('text')).split())} words: keep it "
                        "to 22 or fewer")
        nums.append(v)
    ok = [v for v in nums if v is not None]
    if len(ok) == len(nums) and any(b > a for a, b in zip(ok, ok[1:])):
        errs.append("each tier must be at most the tier above it (TAM >= SAM >= SOM); check the numbers or the "
                    "order")
    if ok and len(ok) != len(nums):
        errs.append("give every tier a number (or none): the shares between tiers need them all")
    if any(v is not None and v <= 0 for v in nums):
        errs.append("tier values must be positive")
    hl = p.get("highlight")
    if hl is not None and _hl_index(hl, ts) is None:
        errs.append(f"'highlight' is {hl!r}: use a tier label ('TAM', 'SAM', 'SOM') or the 0-based index of a tier, "
                    "largest first")
    return errs


def _fills(k, focus):
    """(theme colour, brightness) per tier: the focus tier in the accent at full strength, the others in tints of the
    same accent, lightest outside (no gray: a live revision drew the SAM bar in the rule gray, and the user had asked
    for no gray). One accent tier; every tier reads as part of one family."""
    others = [j for j in range(k) if j != focus]
    out = []
    for j in range(k):
        if j == focus:
            out.append((TC.ACCENT_1, 0.0))
        else:
            g = others.index(j)
            step = 0.26 / max(1, len(others) - 1)
            out.append((TC.ACCENT_1, round(0.86 - step * g, 2)))
    return out


def _fill(shp, f):
    """Paint a shape with a (theme colour, brightness) tier fill."""
    shp.fill.solid()
    shp.fill.fore_color.theme_color = f[0]
    if f[1]:
        shp.fill.fore_color.brightness = f[1]
    return shp


def _on(f):
    """The text colour on a tier fill: white on the full accent, the text colour on a tint."""
    return TC.BACKGROUND_1 if not f[1] else TC.TEXT_1


# ------------------------------------------------------------------ which form: circles unless bars are asked for
_BARS = re.compile(r"(?i)\b(?:bars?|bar charts?|columns?)\b")
_NOT_BARS = re.compile(r"(?i)\b(?:no|not|never|without|instead of|rather than|replace|drop|lose|get rid of|"
                       r"away from)\s+(?:(?:the|any|those|these|as|with|using)\s+)?(?:\w+\s+)?(?:bars?|bar charts?|"
                       r"columns?)\b")
_CIRCLES = re.compile(r"(?i)\b(?:circles?|circular|bubbles?|concentric|venn|think[- ]?cell|mckinsey|bcg|bain|"
                      r"consult\w*|look(?:s|ing)? (?:better|nicer|good|great|professional|cleaner|sharper|plain|"
                      r"boring|bad|off|cheap)|better[- ]looking|prettier|nicer|polish\w*|more professional|elegant|"
                      r"ugly|boring)\b")


def form_asked(text: str) -> str:
    """"circles" when the request asks for circles or a better look ("make the funnel look better", "like
    think-cell"), "bars" when it asks for bars, else ""."""
    t = str(text or "")
    if _CIRCLES.search(t):
        return "circles"
    if _BARS.search(t) and not _NOT_BARS.search(t):
        return "bars"
    return ""


def set_form(slide, request: str, keep: bool = False) -> int:
    """Set "form" on every market_sizing part (or slide) of a spec: circles, the default, unless the request asks
    for bars. keep: a revision keeps the slide's form unless the follow-up asks for one (a real run drew plain bars
    nobody asked for; "make the funnel look better" turns them into circles). Returns how many it changed."""
    want = form_asked(request)
    n = 0

    def walk(node):
        nonlocal n
        if isinstance(node, dict):
            if node.get("type") in ("market_sizing", "tam_sam_som") or node.get("archetype") in (
                    "market_sizing", "tam_sam_som"):
                old = str(node.get("form") or "circles").lower()
                new = want or (old if keep else "circles")
                if new != old or "form" not in node:
                    n += new != old
                    node["form"] = new
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(slide)
    return n


def _fracs(vals, k):
    """Diameter of each circle as a share of the largest: by area when every ring stays readable, else even steps."""
    if all(v is not None for v in vals) and vals[0]:
        f = [math.sqrt(v / vals[0]) for v in vals]
        ok = all(a - b >= 0.16 for a, b in zip(f, f[1:])) and f[-1] >= MIN_FRAC
        if ok:
            return f, True
    step = (1 - 0.34) / max(1, k - 1)
    return [1 - step * j for j in range(k)], False


def p_market_sizing(ctx, sl, n, part, box, look, i, s, card):
    x, y, w, h = box
    ts = _tiers(part)[:4]
    k = len(ts)
    vals = [_val(t) for t in ts]
    hl = part.get("highlight")
    focus = _hl_index(hl, ts)
    focus = k - 1 if focus is None else focus
    unit = str(part.get("unit") or "")
    nums = [v for v in vals if v is not None]
    dec = 0 if nums and all(abs(v - round(v)) < 1e-9 for v in nums) else (
        1 if nums and all(abs(v * 10 - round(v * 10)) < 1e-6 for v in nums) else 2)
    shown = [_shown(v, t, unit, dec) for v, t in zip(vals, ts)]
    fills = _fills(k, focus)
    if str(part.get("form") or "circles").lower() == "bars":
        return _bars(ctx, sl, n, part, box, i, s, ts, vals, shown, fills, focus)
    # the circles on the left, the tier rows on the right
    D = min(h - 0.35, w * 0.48, 5.2)
    fr, to_scale = _fracs(vals, k)
    cx = x + D / 2
    bottom = y + (h - 0.3 + D) / 2 if not to_scale else y + (h + D) / 2
    bottom = min(bottom, y + h - (0.3 if not to_scale else 0.0))
    rs = [D * f / 2 for f in fr]
    for j in range(k):
        r = rs[j]
        shp = _fill(P._shape(sl, MSO_SHAPE.OVAL, cx - r, bottom - 2 * r, 2 * r, 2 * r, f"ov_SizingCircle{i}_{j + 1}",
                             line=TC.BACKGROUND_1 if j else None, weight=1.5), fills[j])
        # the tier's short name in its band (the ring between this circle's top and the next one's)
        top = bottom - 2 * r
        nxt = bottom - 2 * rs[j + 1] if j + 1 < k else bottom
        band = (top, nxt) if j + 1 < k else (top + r * 0.55, bottom - r * 0.55)
        lab = P._plain(ts[j].get("label") or "")
        fg = _on(fills[j])
        size = R.bump(14) if j == k - 1 else R.bump(13)
        if lab and band[1] - band[0] >= R._pitch(size) / 72 + 0.06:
            oval_text(ctx, n, shp, [{"text": lab, "size": size, "bold": True, "numbers": False, "color": fg,
                                     "align": PP_ALIGN.CENTER}], (cx - r, band[0], 2 * r, band[1] - band[0]))
            shp.text_frame.word_wrap = False
    # rows: aimed at the middle of each band, pushed apart until each has room, kept inside the box
    tx = x + D + 0.55
    tw = x + w - tx
    rows = []
    for j, t in enumerate(ts):
        name = P._plain(t.get("name") or "")
        lab = P._plain(t.get("label") or "")
        head = f"**{lab}**  {name}" if lab and name else (f"**{lab or name}**")
        bl = [{"text": head, "size": R.bump(12), "numbers": False, "color": TC.TEXT_1},
              {"text": shown[j], "size": R.bump(22), "bold": True, "heading": True, "numbers": False,
               "color": TC.ACCENT_1 if j == focus else TC.TEXT_1, "prov": t.get("prov"), "line_spacing": 1.0,
               "space_before": 1}]
        basis = _not_share(P._plain(t.get("basis") or t.get("text") or ""), j)
        if j and vals[j] is not None and vals[j - 1]:
            pct = vals[j] / vals[j - 1] * 100
            share = f"{pct:.0f}%" if pct >= 9.5 else f"{pct:.1f}%"
            prev = P._plain(ts[j - 1].get("label") or ts[j - 1].get("name") or "the tier above")
            pv = list(dict.fromkeys((ts[j - 1].get("prov") or []) + (t.get("prov") or []))) or None
            bl.append({"text": f"{share} of {prev}", "size": R.bump(11), "bold": True, "numbers": False,
                       "color": TC.ACCENT_1 if j == focus else TC.TEXT_2, "prov": pv, "space_before": 1})
        if basis:
            bl.append({"text": basis, "size": R.bump(11), "numbers": False, "color": TC.ACCENT_6,
                       "space_before": 2, "prov": t.get("prov")})
        need = R._need(bl, 0.97 * (tw - 0.04)) + 0.08       # programs set lines a little wider than measured
        top = bottom - 2 * rs[j]
        nxt = bottom - 2 * rs[j + 1] if j + 1 < k else bottom
        aim = (top + nxt) / 2 if j + 1 < k else bottom - rs[j]
        rows.append([aim, need, bl, aim])
    gap = 0.12
    total = sum(r[1] for r in rows) + gap * (k - 1)
    scale = min(1.0, (h - 0.05) / total) if total > 0 else 1.0
    if scale < 1.0:
        for r in rows:
            for b in r[2]:
                b["size"] = max(10, b["size"] - 2)
            r[1] = R._need(r[2], 0.97 * (tw - 0.04)) + 0.08
    for _ in range(30):                                   # push overlapping rows apart, then back inside the box
        moved = False
        for a, b in zip(rows, rows[1:]):
            lo = a[0] + a[1] / 2 + gap / 2
            hi = b[0] - b[1] / 2 - gap / 2
            if lo > hi:
                d = (lo - hi) / 2
                a[0] -= d
                b[0] += d
                moved = True
        if rows[0][0] - rows[0][1] / 2 < y:
            dd = y - (rows[0][0] - rows[0][1] / 2)
            for r in rows:
                r[0] += dd
            moved = True
        if rows[-1][0] + rows[-1][1] / 2 > y + h:
            dd = rows[-1][0] + rows[-1][1] / 2 - (y + h)
            for r in rows:
                r[0] -= dd
            moved = True
        if not moved:
            break
    for j, (yc, need, bl, aim) in enumerate(rows):
        # the leader starts inside the tier's ring at its right side, at the band's middle height
        r, cy = rs[j], bottom - rs[j]
        half = math.sqrt(max(0.0, r * r - (aim - cy) ** 2))
        if j + 1 < k:
            rn, cyn = rs[j + 1], bottom - rs[j + 1]
            if abs(aim - cyn) < rn:                       # inside the next circle's height: start past its edge
                half = max(half, math.sqrt(max(0.0, rn * rn - (aim - cyn) ** 2)) + 0.12)
        inner_lab = R._need_w(P._plain(t.get("label") or "") if (t := ts[j]) else "", R.bump(14), True)
        sx = cx + max(0.06, half - 0.14) if j + 1 < k else cx + max(r * 0.45, min(r * 0.8, inner_lab / 2 + 0.12))
        dot = P._shape(sl, MSO_SHAPE.OVAL, sx - 0.035, aim - 0.035, 0.07, 0.07, f"ov_SizingDot{i}_{j + 1}",
                       fill=TC.TEXT_1)
        dot.name = f"ov_SizingDot{i}_{j + 1}"
        ex = tx - 0.12
        if abs(yc - aim) < 0.02:
            R._rule(sl, sx, aim, ex - sx, TC.TEXT_1, HAIR, f"ov_SizingLeader{i}_{j + 1}")
        else:                                             # a square elbow to its row (never a slanted line)
            mid = max(sx + 0.15, ex - 0.2)
            R._rule(sl, sx, aim, mid - sx, TC.TEXT_1, HAIR, f"ov_SizingLeader{i}_{j + 1}")
            P._vline(sl, mid, min(aim, yc), abs(yc - aim), TC.TEXT_1, HAIR, f"ov_SizingLeader{i}_{j + 1}b")
            R._rule(sl, mid, yc, ex - mid, TC.TEXT_1, HAIR, f"ov_SizingLeader{i}_{j + 1}c")
        tb = P._shape(sl, MSO_SHAPE.RECTANGLE, tx, yc - need / 2, tw, need, f"ov_SizingRow{i}_{j + 1}")
        fit_box(ctx, sl, n, s, tb, bl, tw, need, f"tier {j + 1} of part {i}", MSO_ANCHOR.MIDDLE,
                (0.02, 0.02, 0.02, 0.02))
    if not to_scale:
        R._write(R._box(sl, x, bottom + 0.06, D, 0.24, f"ov_SizingScale{i}"),
                 [{"text": "Circle areas not to scale", "size": 10, "numbers": False, "color": TC.ACCENT_6,
                   "align": PP_ALIGN.CENTER}])


BAR_AIR = 0.42           # inches between a tier's note and the next bar


def _bars(ctx, sl, n, part, box, i, s, ts, vals, shown, fills, focus):
    """Nested bars: one per tier, left-aligned, as long as its value, the value and the tier's name on the bar (beside
    it when the bar is too short to hold them), its share of the tier above and its basis line under it."""
    x, y, w, h = box
    k = len(ts)
    rh = min(1.7, (h + BAR_AIR) / k)                         # the last tier needs no air under it
    bh = max(min(0.5, rh * 0.42), rh - BAR_AIR - R._need([{"text": "A", "size": R.bump(11)}] * 2, w))
    y0 = y + max(0.0, h + BAR_AIR - rh * k) / 2
    top = vals[0] or 1.0
    for j, t in enumerate(ts):
        ry = y0 + j * rh
        lab = P._plain(t.get("label") or t.get("name") or "")
        need = 0.9 + R._need_w(f"{shown[j]}  {lab}", R.bump(14), True)
        scaled = w * ((vals[j] or 0) / top) if vals[j] else w * 0.5
        # every bar to scale (a live revision drew US$1.1bn as long as US$13.7bn, the label's width as its floor):
        # a bar too short for its label carries it beside the bar, as think-cell does
        bw = min(w, max(0.12, scaled))
        inside = bw >= need
        fg = _on(fills[j])
        bar = _fill(P._shape(sl, MSO_SHAPE.RECTANGLE, x, ry, bw, bh, f"ov_SizingBar{i}_{j + 1}"), fills[j])
        tx = [{"text": f"**{shown[j]}**  {lab}", "size": R.bump(14), "numbers": False,
               "color": fg if inside else TC.TEXT_1, "prov": t.get("prov")}]
        if inside:
            R._shape_text(bar, tx, ctx, n, (x + 0.12, ry, bw - 0.2, bh), MSO_ANCHOR.MIDDLE)
            bar.text_frame.word_wrap = False
        else:
            side = P._shape(sl, MSO_SHAPE.RECTANGLE, x + bw + 0.08, ry, max(0.5, w - bw - 0.08), bh,
                            f"ov_SizingLabel{i}_{j + 1}")
            R._shape_text(side, tx, ctx, n, (x + bw + 0.08, ry, max(0.5, w - bw - 0.08), bh), MSO_ANCHOR.MIDDLE)
            side.text_frame.word_wrap = False
        bl = []
        if j and vals[j] is not None and vals[j - 1]:
            pct = vals[j] / vals[j - 1] * 100
            prev = P._plain(ts[j - 1].get("label") or ts[j - 1].get("name") or "the tier above")
            pv = list(dict.fromkeys((ts[j - 1].get("prov") or []) + (t.get("prov") or []))) or None
            bl.append({"text": f"{pct:.0f}% of {prev}" if pct >= 9.5 else f"{pct:.1f}% of {prev}",
                       "size": R.bump(11), "bold": True, "numbers": False, "color": TC.TEXT_2, "prov": pv})
        basis = _not_share(P._plain(t.get("basis") or t.get("text") or ""), j)
        if basis:
            bl.append({"text": basis, "size": R.bump(11), "numbers": False, "color": TC.ACCENT_6,
                       "prov": t.get("prov")})
        if bl:
            tb = P._shape(sl, MSO_SHAPE.RECTANGLE, x, ry + bh + 0.02, w, rh - bh - 0.06, f"ov_SizingNote{i}_{j + 1}")
            fit_box(ctx, sl, n, s, tb, bl, w, rh - bh - 0.06, f"tier {j + 1} of part {i}", MSO_ANCHOR.TOP,
                    (0.02, 0.02, 0.02, 0.02))


register("market_sizing", p_market_sizing, ("tiers",), _sizing_check, min_h=3.2,
         archetypes=("market_sizing", "tam_sam_som"))


# ------------------------------------------------------------------ Venn
def _venn_check(p, i) -> list[str]:
    sets = p.get("sets")
    errs = []
    if not isinstance(sets, list) or not 2 <= len(sets) <= 3:
        errs.append(f"'sets' needs 2 or 3 entries (got {len(sets) if isinstance(sets, list) else 0}): a Venn of "
                    "more circles cannot be read; use a table")
        sets = sets if isinstance(sets, list) else []
    for j, d in enumerate(sets):
        t = _ttl(d)
        if not t:
            errs.append(f"set {j + 1} has no 'title'")
        elif len(t.split()) > 5:
            errs.append(f"set {j + 1} title is {len(t.split())} words: keep it to 5 or fewer")
        if len(_body(d).split()) > 14:
            errs.append(f"set {j + 1} text is {len(_body(d).split())} words: keep it to 14 or fewer")
    ov = p.get("overlap")
    if ov is not None and not _ttl(ov):
        errs.append("'overlap' needs a 'title': what the sets share")
    return errs


def oval_text(ctx, n, shp, blocks, area, anchor=MSO_ANCHOR.MIDDLE):
    """Write text into an ellipse so it sits in `area`: an ellipse's text frame starts at its inscribed rectangle
    (14.6% in from each side), so the insets are measured from there and the area is kept inside it."""
    E = 914400
    sx, sy, sw, sh = shp.left / E, shp.top / E, shp.width / E, shp.height / E
    k = 0.1464
    ix0, iy0, ix1, iy1 = sx + k * sw, sy + k * sh, sx + (1 - k) * sw, sy + (1 - k) * sh
    x, y, w, h = area
    x0, y0, x1, y1 = max(x, ix0), max(y, iy0), min(x + w, ix1), min(y + h, iy1)
    if y1 - y0 < 0.2:                                     # a band above the inscribed rectangle: its top edge
        y0, y1 = iy0, iy0 + max(0.2, h)
    tf = shp.text_frame
    tf.word_wrap = True
    bp = tf._txBody.find(qn("a:bodyPr"))
    for c in list(bp):
        bp.remove(c)
    for a in list(bp.attrib):
        del bp.attrib[a]
    from pptx.util import Inches
    tf.margin_left, tf.margin_top = Inches(max(0.0, x0 - ix0)), Inches(max(0.0, y0 - iy0))
    tf.margin_right, tf.margin_bottom = Inches(max(0.0, ix1 - x1)), Inches(max(0.0, iy1 - y1))
    tf.vertical_anchor = anchor
    for b in blocks:
        b.setdefault("align", PP_ALIGN.CENTER)
    R._write(shp, blocks, ctx, n)
    return x1 - x0, y1 - y0


def _alpha(shp, pct):
    """A see-through fill, so where the circles overlap reads darker."""
    sf = shp._element.find(".//" + qn("a:solidFill"))
    clr = sf[0] if sf is not None and len(sf) else None
    if clr is not None:
        clr.append(clr.makeelement(qn("a:alpha"), {"val": str(int(pct * 1000))}))


def p_venn(ctx, sl, n, part, box, look, i, s, card):
    x, y, w, h = box
    sets = [d if isinstance(d, dict) else {"title": str(d)} for d in part.get("sets") or []][:3]
    k = len(sets)
    lines = (TC.TEXT_2, TC.ACCENT_1, TC.ACCENT_6)
    if k == 2:
        d = min(h - 0.1, w / 1.62)
        off = d * 0.62
        cy = y + h / 2
        x0 = x + (w - d - off) / 2
        centres = [(x0 + d / 2, cy), (x0 + off + d / 2, cy)]
        regions = [(x0 + 0.12 * d, cy - d * 0.3, off - 0.16 * d, d * 0.6),
                   (x0 + d + 0.04 * d, cy - d * 0.3, off - 0.16 * d, d * 0.6)]
        mid = (x0 + off, cy - d * 0.22, d - off, d * 0.44)
    else:
        off = 0.58
        d = min(h / (1 + off * 0.87), w / (1 + off))
        off *= d
        gx = x + (w - d - off) / 2
        gy = y + (h - d - off * 0.87) / 2
        centres = [(gx + d / 2, gy + d / 2), (gx + off + d / 2, gy + d / 2), (gx + off / 2 + d / 2,
                                                                             gy + off * 0.87 + d / 2)]
        regions = [(gx + 0.15 * d, gy + 0.16 * d, off - 0.17 * d, 0.36 * d),
                   (gx + d + 0.02 * d, gy + 0.16 * d, off - 0.17 * d, 0.36 * d),
                   (gx + off / 2 + 0.2 * d, gy + off * 0.87 + d * 0.56, d * 0.6, d * 0.28)]
        mid = (gx + off / 2 + d * 0.35, gy + d * 0.525, d * 0.3, d * 0.27)      # inside all three lines, not across them
    written = []
    for j, (sd, (cx, cy)) in enumerate(zip(sets, centres)):
        shp = P._shape(sl, MSO_SHAPE.OVAL, cx - d / 2, cy - d / 2, d, d, f"ov_VennSet{i}_{j + 1}",
                       fill=TC.BACKGROUND_2, line=lines[j], weight=2.0)
        _alpha(shp, 55)
        rx, ry, rw, rh = regions[j]
        bl = [{"text": _ttl(sd), "size": R.bump(14) + (4 if h > 4 else 0), "bold": True, "numbers": False, "color": lines[j],
               "align": PP_ALIGN.CENTER}]
        if _body(sd):
            bl.append({"text": _body(sd), "size": R.bump(11) + (3 if h > 4 else 0), "numbers": False, "color": TC.TEXT_1,
                       "align": PP_ALIGN.CENTER, "space_before": 3, "prov": sd.get("prov")})
        k_ = 0.1464 * d                                   # kept inside the ellipse's inscribed rectangle
        cx0, cy0 = cx - d / 2 + k_, cy - d / 2 + k_
        rx, ry = max(rx, cx0), max(ry, cy0)
        rw, rh = min(rw, cx0 + d - 2 * k_ - rx), min(rh, cy0 + d - 2 * k_ - ry)
        bl, ok = R._fit(bl, rw, rh, 10)
        if not ok:
            ctx.miss(n, f"set {j + 1} of part {i}", 4)
        written.append((shp, bl, (rx, ry, rw, rh)))
    for shp, bl, area in written:                          # one size for the titles, one for the lines under them
        for q, b in enumerate(bl):
            b["size"] = min(o[q]["size"] for _, o, _ in written if len(o) > q)
        if len(bl) > 1:
            bl[1]["size"] = min(bl[1]["size"], bl[0]["size"] - 1)
        oval_text(ctx, n, shp, bl, area)
    ov = part.get("overlap")
    if isinstance(ov, dict) and _ttl(ov):
        mx, my, mw, mh = mid
        bl = [{"text": _ttl(ov), "size": R.bump(13), "bold": True, "numbers": False, "color": TC.ACCENT_1,
               "align": PP_ALIGN.CENTER}]
        if _body(ov):
            bl.append({"text": _body(ov), "size": R.bump(10, 0.5), "numbers": False, "align": PP_ALIGN.CENTER,
                       "space_before": 2, "prov": ov.get("prov")})
        tb = P._shape(sl, MSO_SHAPE.RECTANGLE, mx, my, mw, mh, f"ov_VennOverlap{i}")
        fit_box(ctx, sl, n, s, tb, bl, mw, mh, f"the overlap of part {i}", MSO_ANCHOR.MIDDLE,
                (0.02, 0.02, 0.02, 0.02))


register("venn", p_venn, ("sets",), _venn_check, min_h=2.6, archetypes=("venn",))
