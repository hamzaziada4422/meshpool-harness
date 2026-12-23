"""Pages that are only words, each in the form its words ask for (swarm item SUMMARY, DK6): one statement, what someone
said, questions and their answers, two sides, before and after. They were all drawn as the same numbered list of points,
so a quote lost who said it, one sentence stood small in a corner with a "1" beside it, and the fourth question went to
the notes without its answer.

draw() looks at a page of words (a grid of text, callout, quote, statement and qa parts, or argument_only blocks) and
draws it when it is one of these; False leaves it to the composed argument layout (compose.py).
"""
from __future__ import annotations

import re

from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR

from . import notes as NT
from . import render as R
from . import summary_forms as SF
from .common import is_rtl

SAYS = 45              # words of the longest statement set as one
QA_ROWS, QA_MOST = 4, 8        # questions down one column, and on one page
_QUESTION = re.compile(r"[?؟]\s*$")
_WAY = r"(?: (?:way|process|model|system|setup|set-up|approach|method|rules?|plan|contract|structure|organi[sz]ation|routine))?$"
# (an old and a new way of doing one thing; "Old town" and "New town" are two places)
_THEN = (rf"before|then|yesterday|today|now|as is|as-is|current(?:ly)?|(?:the )?old{_WAY}|from|past|قبل|سابقا|اليوم|الآن|الوضع الحالي",
         rf"after|now|today|tomorrow|to be|to-be|future|(?:the )?new{_WAY}|to|next|(?:from|by|in|since) .*(?:\d|june|july|january|march|may|spring|summer|autumn|winter)\w*|بعد|حاليا|غدا|لاحقا|المستقبل|الوضع المستقبلي")
_MARKS = "\"“”„«»‟"


def _words(t) -> int:
    return len(SF.plain(t).split())


def is_change(a, b) -> bool:
    """Two heads that say a time and a later one: Before and After, 2022 and 2025."""
    a, b = SF.plain(a).lower().strip(" :"), SF.plain(b).lower().strip(" :")
    ya, yb = re.fullmatch(r"(?:in |fy ?)?((?:19|20)\d\d)", a), re.fullmatch(r"(?:in |fy ?)?((?:19|20)\d\d)", b)
    if ya and yb:
        return int(ya.group(1)) < int(yb.group(1))
    return a != b and max(len(a.split()), len(b.split())) <= 4 and \
        bool(re.match(rf"(?:{_THEN[0]})\b", a) and re.match(rf"(?:{_THEN[1]})\b", b))


def questions(s: dict) -> list[dict] | None:
    """The page's questions as [{"q", "a", "prov"}] when it holds nothing else, or None."""
    parts = [p for p in s.get("parts") or [] if isinstance(p, dict)]
    parts = [p for p in parts if p.get("type") != "callout"] if len(parts) > 1 else parts      # (its so-what: so_what())
    if s.get("archetype") == "grid":
        if len(parts) == 1 and parts[0].get("type") == "qa":
            return qa_items(parts[0])
        if len(parts) >= 2 and all(p.get("type") == "text" for p in parts):
            raw = [{"text": p.get("heading") or p.get("lead"), "prov": p.get("prov"), "bullets":
                    ([p["lead"]] if p.get("heading") and p.get("lead") else []) + ([p["text"]] if p.get("text") else []) + list(p.get("bullets") or [])}
                   for p in parts]
        else:
            return None
    else:
        raw = [b for b in s.get("blocks") or [] if isinstance(b, dict)]
    if len(raw) < 2 or any(b.get("figure") for b in parts) or not all(
            _QUESTION.search(SF.plain(b.get("text"))) and b.get("bullets") for b in raw):
        return None
    return [{"q": SF.plain(b["text"]), "a": " ".join(_sentence(R._txt(x)) for x in b["bullets"]), "prov": b.get("prov")} for b in raw]


def qa_items(part: dict) -> list[dict]:
    out = []
    for it in part.get("items") or []:
        if isinstance(it, dict) and (it.get("q") or it.get("question")):
            out.append({"q": SF.plain(it.get("q") or it["question"]), "a": R._txt(it.get("a") or it.get("answer") or ""),
                        "prov": it.get("prov") or part.get("prov")})
    return out


def _sentence(t: str) -> str:
    t = t.strip()
    return t if not t or t[-1] in ".!?؟:;" else t + "."


def _top(s) -> tuple[float, float]:
    return R.BODY_Y + 0.1, R.BODY_B


def _says(text: str) -> bool:
    """Does a page's only block say something whole? Four words with no stop ("36 bp in 2025") are a page with its content
    missing: set large they would hide that from the checks."""
    return _words(text) <= SAYS and (_words(text) > 5 or bool(text) and re.search(r"[.!\u06d4]\W*$", text) is not None)


def so_what(s, parts) -> tuple[list[dict], dict | None] | None:
    """(the page's parts without their so-what, that so-what as the bar under them or None): a callout beside other parts,
    or the slide's own callout or takeaway. None when there are two of them, which one bar does not hold."""
    calls = [p for p in parts if p.get("type") == "callout"] if len(parts) > 1 else []
    own = [c if isinstance(c, dict) else {"text": str(c)} for c in (s.get("callout"), s.get("takeaway")) if c]
    calls += [c for c in own if R._txt(c.get("text") or c.get("lead") or "").strip() or c.get("bullets")]
    if not calls:
        return parts, None
    if len(calls) > 1:
        return None
    c = {k: v for k, v in calls[0].items() if k in ("lead", "title", "text", "bullets", "prov") and v}
    bl = c.get("bullets") or []
    if len(bl) == 1 and not (c.get("text") or c.get("lead")):       # one line is a sentence, not a list of one
        c.update(text=R._txt(bl[0]), bullets=[], prov=c.get("prov") or (bl[0].get("prov") if isinstance(bl[0], dict) else None))
    return [p for p in parts if p is not calls[0]], dict(c, type="callout", _bar=True)


BAR_MOST = 1.3         # height of the tallest so-what under a page of words


def draw(ctx, s, sl, n) -> bool:
    from .parts import DEFAULT_LOOK, measure, render_part
    from . import spacing as SP
    parts = [p for p in s.get("parts") or [] if isinstance(p, dict)] if s.get("archetype") == "grid" else []
    blocks = [b for b in s.get("blocks") or [] if isinstance(b, dict)] if not parts else []
    got = so_what(s, parts)
    if s.get("footnotes") or s.get("impacts") or s.get("_condensed") or not got:
        return False
    parts, bar = got
    kinds = [p.get("type") for p in parts]
    y, foot = _top(s)
    x, w = R.LEFT, R.RIGHT - R.LEFT
    bh = measure(bar, w, DEFAULT_LOOK)[1] if bar else 0.0
    if bh > BAR_MOST:
        return False
    box = (x, y, w, foot - y - (bh + SP.GAP_BLOCK if bar else 0.0))
    job = None
    qa = questions(s)
    if qa:
        job = lambda: _qa(ctx, s, sl, n, qa, box)                                           # noqa: E731
    elif kinds in (["statement"], ["callout"]) and not parts[0].get("bullets"):
        p = parts[0]
        said = R._txt(p.get("text") or p.get("lead"))
        extra = R._txt(p.get("detail") or (p.get("lead") if p.get("text") else "") or "")
        if said and _words(said) <= SAYS:
            job = lambda: statement(ctx, sl, n, said, extra, box, p.get("prov"), _head(p))  # noqa: E731
    elif len(blocks) == 1 and s.get("archetype") == "argument_only" and len(blocks[0].get("bullets") or []) <= 1 \
            and _says(R._txt(blocks[0].get("text"))):
        b = blocks[0]
        job = lambda: statement(ctx, sl, n, R._txt(b["text"]), R._txt((b.get("bullets") or [""])[0]), box, b.get("prov"))   # noqa: E731
    elif parts and set(kinds) == {"quote"} and len(parts) <= 3:
        job = lambda: _quotes(ctx, sl, n, parts, box)                                       # noqa: E731
    elif sorted(map(str, kinds)) == ["quote", "text"]:
        job = lambda: _quote_and_text(ctx, sl, n, parts, box)                               # noqa: E731
    elif kinds == ["shift"] and not parts[0].get("heading"):
        job = lambda: _shift(ctx, s, sl, n, parts[0], box)                                  # noqa: E731
    elif kinds == ["text", "text"]:
        job = lambda: _two(ctx, s, sl, n, parts, box)                                       # noqa: E731
    if job is None:
        return False
    before = len(sl.shapes)
    R._header(ctx, s, sl, n)
    if job():
        if bar:                                            # what follows from it, across the page under it
            render_part(ctx, sl, n, bar, (x, foot - bh, w, bh), DEFAULT_LOOK, len(parts) + 1, s)
        ctx.composed = True
        return True
    for sh in list(sl.shapes)[before:]:                    # it does not fit: the page is drawn the other way
        sh._element.getparent().remove(sh._element)
    return False


def _head(p) -> str:
    return SF.plain(p.get("heading") or p.get("title") or "")


# ------------------------------------------------------------------ one statement
def statement(ctx, sl, n, text, detail, box, prov=None, head="") -> bool:
    """One sentence, as large as it goes on a dark field, and what stands behind it in one line under a rule. head: what
    it is ("Finding from 1,204 interviews"), small at the top."""
    x, y, w, h = box
    tw = min(w - 1.4, 10.4)
    text = SF.plain(text)
    dz = 20 if h > 3 else 16
    db = [{"text": detail, "size": dz, "numbers": False, "color": TC.BACKGROUND_1, "prov": prov}] if detail else []
    dh = SF._need(db, tw) + 0.45 if db else 0.0
    hb = [{"text": head, "size": 16, "bold": True, "numbers": False, "color": TC.BACKGROUND_1, "prov": prov}] if head else []
    hh = SF._need(hb, tw) + 0.35 if hb else 0.0
    if hh > 0.3 * h:
        return False
    fy, fh = box[1], h                                     # the field; the words stand in what the heading leaves
    y, h = y + hh, h - hh
    bl = lambda z: [{"text": text, "size": z, "bold": True, "heading": True, "numbers": False, "color": TC.BACKGROUND_1, "prov": prov}]   # noqa: E731
    z = next((z for z in (96, 88, 80, 72, 66, 60, 54, 48, 44, 40, 36, 32, 28, 24, 20) if SF._whole([text], z, tw) and SF._need(bl(z), tw) <= min(0.66 * h, h - dh - 0.8)), None)
    if z is None:
        return False
    R._fill(sl, x, fy, w, fh, TC.TEXT_2, "ov_StatementField")
    th = SF._need(bl(z), tw) + 0.05
    ty = y + (h - th - dh) / 2
    R._fill(sl, x, fy, 0.12, fh, TC.ACCENT_1, "ov_StatementEdge")
    if hb:
        R._write(R._box(sl, x + 0.7, fy + 0.35, tw, hh - 0.33, "StatementHead1"), hb, ctx, n)
    R._write(R._box(sl, x + 0.7, ty, tw, th, "Statement1", MSO_ANCHOR.MIDDLE), bl(z), ctx, n)
    if db:
        R._rule(sl, x + 0.7, ty + th + 0.2, 1.2, TC.BACKGROUND_1, 1.5, "ov_StatementRule")
        R._write(R._box(sl, x + 0.7, ty + th + 0.38, tw, dh - 0.36, "StatementDetail1"), db, ctx, n)
    return True


# ------------------------------------------------------------------ what someone said
def _said(p) -> tuple[str, str]:
    text = SF.plain(p.get("text") or p.get("quote")).strip(_MARKS + " ")
    return text, SF.plain(p.get("attribution") or p.get("source") or "").lstrip("—–- ")


SAID = (48, 44, 40, 36, 32, 28, 24, 22, 20, 18, 16, 14)       # sizes of a quote


def quote_panel(ctx, sl, n, p, box, k=1, sizes=SAID, z=None, foot=False):
    """A quote on a light field: the mark large, the words, a short rule and who said it. Returns the size it is set in
    (dry when z is None and sl is None), or None when it does not fit."""
    x, y, w, h = box
    text, by = _said(p)
    side = 0.6 if w > 8 else 0.4
    pad = min(side, 0.4) if h < 4.2 else side              # over a so-what the field is lower: less air, not smaller words
    tw = w - 2 * side
    mz = 96 if w > 8 else 72
    mh = 0.62 if w > 8 else 0.5
    az = 16 if w > 5 else 14
    ab = [{"text": by, "size": az, "bold": True, "numbers": False, "color": TC.TEXT_2}] if by else []
    ah = SF._need(ab, tw) + 0.32 if ab else 0.0
    hb = [{"text": _head(p), "size": az, "bold": True, "numbers": False, "color": TC.ACCENT_1}] if _head(p) else []
    fy, fh = y, h                                          # the field; a heading ("Ward 4, night shift") stands at its top
    if hb:
        hh = SF._need(hb, tw) + 0.1
        y, h = y + hh, h - hh
    bl = lambda q: [{"text": text, "size": q, "heading": True, "numbers": False, "color": TC.TEXT_1, "prov": p.get("prov")}]    # noqa: E731
    fits = lambda q: SF._whole([text], q, tw, False) and SF._need(bl(q), tw) <= (1.0 if foot else 0.78 if h >= 4.2 else 0.95) * (h - mh - ah - 2 * pad + 0.2)    # noqa: E731
    size = z or next((q for q in sizes if fits(q)), None)
    if sl is None or size is None:
        return size
    th = SF._need(bl(size), tw) + 0.05
    R._fill(sl, x, fy, w, fh, TC.BACKGROUND_2, f"ov_QuoteField{k}")
    if hb:
        R._write(R._box(sl, x + side, fy + pad - 0.15, tw, hh, f"QuoteHead{k}"), hb, ctx, n)
    top = y + max(pad - 0.1, (h - mh - th - ah - 0.1) / 2) if not foot else y + pad - 0.1
    mark = R._box(sl, x + side - 0.04, top, R._need_w("“", mz, True) + 0.12, mh, f"ov_QuoteMark{k}")
    R._write(mark, [{"text": "”" if is_rtl(text) else "“", "size": mz, "bold": True, "heading": True, "numbers": False,
                     "color": TC.ACCENT_1, "line_spacing": 0.9}])
    R._write(R._box(sl, x + side, top + mh + 0.1, tw, th, f"Quote{k}"), bl(size), ctx, n)
    if ab:
        ay = top + mh + 0.1 + th + 0.18 if not foot else y + h - pad - ah + 0.3
        R._rule(sl, x + side, ay, 0.6, TC.ACCENT_1, 2.25, f"ov_QuoteRule{k}")
        R._write(R._box(sl, x + side, ay + 0.1, tw, ah - 0.2, f"QuoteBy{k}"), ab, ctx, n)
    return size


def _quotes(ctx, sl, n, parts, box) -> bool:
    x, y, w, h = box
    k = len(parts)
    cw = (w - R.GUT * (k - 1)) / k
    boxes = [(x + j * (cw + R.GUT), y, cw, h) for j in range(k)]
    sizes = [quote_panel(ctx, None, n, p, b, foot=k > 1, sizes=[q for q in SAID if q <= (48, 36, 28)[k - 1]]) for p, b in zip(parts, boxes)]     # beside each other: who said
    if any(z is None for z in sizes) or not all(_said(p)[0] for p in parts):
        return False
    for j, (p, b) in enumerate(zip(parts, boxes), 1):
        quote_panel(ctx, sl, n, p, b, j, z=min(sizes), foot=k > 1)        # it on one line across them
    return True


def _quote_and_text(ctx, sl, n, parts, box) -> bool:
    """The quote large on the side it was given, what stands behind it beside it."""
    x, y, w, h = box
    q, t = sorted(parts, key=lambda p: p.get("type") != "quote")
    qw = R.span24(0, 13)[1]
    tw = w - qw - 2 * R.GUT
    left = parts[0] is q
    qx, tx = (x, x + w - tw) if left else (x + w - qw, x)
    head = R._txt(t.get("heading") or t.get("lead"))
    rest = ([R._txt(t["lead"])] if t.get("heading") and t.get("lead") else []) + ([R._txt(t["text"])] if t.get("text") else []) + list(t.get("bullets") or [])
    rest = [{"text": R._txt(b), "prov": (b.get("prov") if isinstance(b, dict) else None) or t.get("prov")} for b in rest]
    if not rest and not head:
        return False
    for z in (20, 16, 14, 12):
        hb = [SF._claim_block(head, z + 4, t.get("prov"))] if head else []
        bl = [dict(b, space_before=10 if i else 0) for i, b in enumerate(SF._proof_blocks(rest, z))]
        hh = SF._need(hb, tw) if hb else 0.0
        if hh + 0.35 + (SF._need(bl, tw) if bl else 0.0) <= 0.86 * h:
            break
    else:
        return False
    if not _said(q)[0] or quote_panel(ctx, sl, n, q, (qx, y, qw, h), sizes=SAID[4:]) is None:
        return False
    if hb:
        R._write(R._box(sl, tx, y + 0.1, tw, hh, "TextHead1"), hb, ctx, n)
        R._rule(sl, tx, y + 0.1 + hh + 0.12, tw, TC.ACCENT_5, 0.75, "ov_TextRule1")
    if bl:
        R._write(R._box(sl, tx, y + hh + (0.45 if hb else 0.1), tw, h - hh - 0.5, "Text1"), bl, ctx, n)
    return True


# ------------------------------------------------------------------ questions and answers
def _qa(ctx, s, sl, n, items, box) -> bool:
    x, y, w, h = box
    if len(items) > QA_MOST:
        NT.qa(s, f"{len(items) - QA_MOST} questions left out: a page holds {QA_MOST}")
        NT.moved(s, [f"{it['q']} {it['a']}" for it in items[QA_MOST:]])
        items = items[:QA_MOST]
    k = len(items)
    q = lambda it, z: [{"text": it["q"], "size": z, "bold": True, "heading": True, "numbers": False, "color": TC.ACCENT_1, "prov": it["prov"]}]   # noqa: E731
    a = lambda it, z: [{"text": it["a"], "size": z, "numbers": False, "prov": it["prov"]}]                  # noqa: E731
    if k <= QA_ROWS:                                       # the question on the left, its answer beside it
        (_x, qw), (ax, aw) = R.span24(0, 8), R.span24(9, 23)
        gap = 0.16 if k <= 3 else 0.0                      # few of them: each on a band of its own
        rh = min((h - gap * (k - 1)) / k, 1.45 if gap else 9)
        if gap:
            qw, aw = qw - 0.3, aw - 0.3
        for z, c in SF.PAIRS[:-1]:
            if SF._whole([it["q"] for it in items], c, qw) and \
                    max(max(SF._need(q(it, c), qw), SF._need(a(it, z), aw)) for it in items) <= rh - 0.3:
                break
        else:
            return False
        for i, it in enumerate(items, 1):
            ry = y + (i - 1) * (rh + gap)
            if gap:
                R._fill(sl, x, ry, w, rh, TC.BACKGROUND_2, f"ov_QaBand{i}")
            elif i > 1:                                    # (the first stands under the title's own rule)
                R._rule(sl, x, ry, w, TC.ACCENT_5, 0.75, f"ov_QaRule{i}")
            R._write(R._box(sl, x + (0.3 if gap else 0), ry + 0.1, qw, rh - 0.2, f"Question{i}", MSO_ANCHOR.MIDDLE), q(it, c), ctx, n)
            R._write(R._box(sl, ax, ry + 0.1, aw, rh - 0.2, f"Answer{i}", MSO_ANCHOR.MIDDLE), a(it, z), ctx, n)
        return True
    rows = -(-k // 2)                                      # read down the left column, then the right one
    cols = [R.span24(0, 11), R.span24(12, 23)]
    rh = h / rows
    for z, c in SF._pairs(16):
        bl = [q(it, c) + [dict(a(it, z)[0], space_before=4)] for it in items]
        if max(SF._need(b, cols[0][1] - 0.1) for b in bl) <= rh - 0.3:
            break
    else:
        return False
    for i, b in enumerate(bl):
        cx, cw = cols[i // rows]
        ry = y + i % rows * rh
        if i % rows:
            R._rule(sl, cx, ry, cw, TC.ACCENT_5, 0.75, f"ov_QaRule{i + 1}")
        R._write(R._box(sl, cx, ry + 0.14, cw - 0.1, rh - 0.2, f"Question{i + 1}"), b, ctx, n)
    return True


# ------------------------------------------------------------------ two sides; before and after
def _two(ctx, s, sl, n, parts, box) -> bool:
    from . import compose as CO
    units = []
    for p in parts:
        head = SF.plain(p.get("heading") or p.get("title") or p.get("lead"))
        lead = R._txt(p.get("lead")) if p.get("lead") and SF.plain(p["lead"]) != head else ""
        if not head or p.get("figure") or len(head) > 40 or CO.person(f"{head}: {SF.plain(lead)}") or \
                any(isinstance(b, dict) and int(b.get("level", 0) or 0) for b in p.get("bullets") or []):
            return False
        rest = ([p["text"]] if p.get("text") else []) + list(p.get("bullets") or [])
        units.append({"label": head, "claim": lead, "prov": p.get("prov"), "proofs":
                      [{"text": R._txt(b), "prov": (b.get("prov") if isinstance(b, dict) else None) or p.get("prov")} for b in rest]})
    if not all(u["proofs"] or u["claim"] for u in units):
        return False
    change = is_change(units[0]["label"], units[1]["label"])
    first = 0 if SF._MERIT.match(units[0]["label"]) else None
    for k, u in enumerate(units):
        u["head"] = TC.ACCENT_1 if (change and k == 1) or k == first else TC.TEXT_2
    if not SF.cards(ctx, sl, n, units, box, mark="head", arrows=change, name="Change" if change else "Side"):
        return False
    return True


def _shift(ctx, s, sl, n, part, box) -> bool:
    """A from-to table with the page to itself: what changes at the left, how it was, an arrow, how it is now on a light
    column of its own, the figures large. (Beside something else it is parts.p_shift.)"""
    from .parts import SHIFT_MOST, _side
    x, y, w, h = box
    rows = [r for r in part.get("rows") or [] if isinstance(r, dict)]
    if not rows:
        return False
    if len(rows) > SHIFT_MOST:
        NT.qa(s, f"{len(rows) - SHIFT_MOST} from-to rows left out: a page holds {SHIFT_MOST}")
        NT.moved(s, [NT.prose(r) for r in rows[SHIFT_MOST:]])
        rows = rows[:SHIFT_MOST]
    k = len(rows)
    heads = [SF.plain(part.get("from_head")), SF.plain(part.get("to_head"))]
    (lx, lw), (fx, fw), (tx, tw) = R.span24(0, 4), R.span24(5, 13), R.span24(15, 23)
    hh = 0.52 if any(heads) else 0.0
    rh = min((h - hh) / k, 1.6)

    def side(v, now, head, z, vz):
        text, val = _side(v)
        if val and text and head and set(re.findall(r"\w+", text.lower())) <= set(re.findall(r"\w+", head.lower())):
            text = ""                                      # "Before" under the head "Before" says it twice
        prov = v.get("prov") if isinstance(v, dict) else None
        return ([{"text": val, "size": vz, "bold": True, "heading": True, "numbers": False, "prov": prov,
                  "color": TC.ACCENT_1 if now else TC.TEXT_1}] if val else []) + \
               ([{"text": text, "size": z, "numbers": False, "prov": prov, "color": TC.TEXT_1}] if text else [])

    for z, vz in ((20, 32), (16, 28), (16, 24), (14, 20), (12, 16), (12, 12)):
        lab = [[{"text": R._txt(r.get("label")), "size": min(z + 2, 20) if z > 14 else z, "bold": True, "numbers": False, "color": TC.TEXT_1}] for r in rows]
        a = [side(r.get("from"), False, heads[0], z, vz) for r in rows]
        b = [side(r.get("to"), True, heads[1], z, vz) for r in rows]
        ok = all(SF._whole([q["text"] for q in bl], max(q["size"] for q in bl), cw) and SF._need(bl, cw) <= rh - 0.12
                 for col, cw in ((lab, lw), (a, fw), (b, tw - 0.4)) for bl in col if bl)
        if ok and all(R._need_w(bl[0]["text"], vz, True) <= tw - 0.5 for bl in a + b if len(bl) > 1):
            break
    else:
        return False
    top = y + hh
    R._fill(sl, tx, top, tw, rh * k, TC.BACKGROUND_2, "ov_ShiftNow")
    for q, (hx, hw, ht) in enumerate(((fx, fw, heads[0]), (tx, tw, heads[1])), 1):
        if ht:
            hd = R._fill(sl, hx, y, hw, hh, TC.ACCENT_1 if q == 2 else TC.TEXT_2, f"ov_ShiftHead1_{q}")
            R._shape_text(hd, [{"text": ht, "size": 20, "bold": True, "numbers": False, "color": TC.BACKGROUND_1}], ctx, n,
                          (hx + 0.2, y + 0.03, hw - 0.4, hh - 0.06), MSO_ANCHOR.MIDDLE)
    aw = 0.36
    ax = (fx + fw + tx - aw) / 2
    for i, r in enumerate(rows, 1):
        ry = top + (i - 1) * rh
        for bl in (a[i - 1], b[i - 1]):
            for q in bl:
                q["prov"] = q["prov"] or r.get("prov")
        R._write(R._box(sl, lx, ry + 0.05, lw, rh - 0.1, f"ov_ShiftTile1_{i}", MSO_ANCHOR.MIDDLE), lab[i - 1], ctx, n)
        R._write(R._box(sl, fx + 0.2, ry + 0.05, fw - 0.2, rh - 0.1, f"ov_ShiftFrom1_{i}", MSO_ANCHOR.MIDDLE), a[i - 1], ctx, n)
        R._fill(sl, ax, ry + rh / 2 - 0.13, aw, 0.26, TC.ACCENT_1, f"ov_ShiftArrow1_{i}", MSO_SHAPE.RIGHT_ARROW)
        R._write(R._box(sl, tx + 0.2, ry + 0.05, tw - 0.4, rh - 0.1, f"ov_ShiftTo1_{i}", MSO_ANCHOR.MIDDLE), b[i - 1], ctx, n)
        if i < k:
            R._rule(sl, x, ry + rh, w, TC.ACCENT_5, 0.75, f"ov_ShiftRule1_{i}")
    return True


# ------------------------------------------------------------------ the parts of a mixed page
def p_statement(ctx, sl, n, part, box, look, i, s, card) -> None:
    if not statement(ctx, sl, n, R._txt(part.get("text")), R._txt(part.get("detail") or ""), box, part.get("prov")):
        bl = [{"text": R._txt(part.get("text")), "size": R.T["body"], "bold": True, "numbers": False, "prov": part.get("prov")}]
        R._write(R._box(sl, *box, f"Statement{i}"), bl, ctx, n)


def _qa_blocks(part, z):
    out = []
    for k, it in enumerate(qa_items(part)[:QA_MOST]):
        out.append({"text": it["q"], "size": z + 2, "bold": True, "numbers": False, "color": TC.ACCENT_1, "space_before": 10 if k else 0, "prov": it["prov"]})
        out.append({"text": it["a"], "size": z, "numbers": False, "space_before": 2, "prov": it["prov"]})
    return out


def p_qa(ctx, sl, n, part, box, look, i, s, card) -> None:
    """Questions in a region beside something else: one under the other, each over its answer."""
    x, y, w, h = box
    z = next((z for z in (16, 14, 12) if SF._need(_qa_blocks(part, z), w) <= h), 12)
    from .parts import _fit_trim
    R._write(R._box(sl, x, y, w, h, f"Questions{i}"), _fit_trim(_qa_blocks(part, z), w, h, s, f"the questions of part {i}", ctx, n), ctx, n)


def part_h(part, w) -> float:
    if part.get("type") == "qa":
        return SF._need(_qa_blocks(part, R.T["body"]), w) + 0.1
    return 2.4
