"""The executive summary takes the form its points ask for (swarm item SUMMARY, DK6).

Every summary was the same numbered rows of light cells, whatever it said: a status report, a history, three options, for
and against. The content chooses here, by its structure and never by a deck's subject:

    status    points[].status is filled in      a row each with its status as a mark and a word
    history   every claim starts with a date    the dates large down a line, what happened beside them
    options   "Option A: ...", or one point is  a column each, the recommended one dark
              marked as recommended
    sides     two points                        two columns; "For:" and "Against:" head them
    story     every claim starts with a label   a column under each label; situation, complication and resolution
              ("Situation: ...")                follow one another on arrows
    list      six to eight points               a numbered grid
    lines     no point has a proof              each claim large on a line of its own
    answer    a decision to take                the decision large in a dark panel, its reasons beside it
    columns   up to four short points           a card each
    rows      everything else                   the numbered cells (render.a_executive_summary)

The last three suit the same summaries, so which of them a deck gets depends on its title, and "form" on the slide names
one of them. A form that does not hold the words at a readable size is not drawn: the rows are. The figures ("metrics")
stand in a strip over any of them but the answer.
"""
from __future__ import annotations

import re
import zlib

from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN

from . import notes as NT
from . import render as R
from . import spacing as SP
from .common import is_rtl

MOST = 8               # points a page holds
PAIRS = ((20, 24), (16, 20), (14, 16), (12, 14), (12, 12))      # type of the proofs and of the claims over them, largest first
PAD = 0.25             # the words of a card stand this far in from its edges
GAP = 0.08             # between the rows of one set

_LABEL = re.compile(r"^\s*([^:：.;!?]{1,30}?)\s*[:：]\s+(\S.*)$", re.S)
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_DATE = re.compile(rf"(?i)^(?:in |since |from |by |until |early |mid[- ]|late |around |c\. ?)*(?:(?:q[1-4]|h[12]|spring|summer|autumn|fall|winter"
                   rf"|{_MONTH}|\d{{1,2}} {_MONTH})[ ,]*)?(?:fy ?)?(?:1\d{{3}}|20\d{{2}})s?(?: ?(?:bc|ad|bce|ce))?"
                   rf"(?: ?(?:-|–|to|onwards?|and) ?(?:{_MONTH} )?(?:\d{{2,4}}s?|today|now)?)?$|^(?:q[1-4]|(?:day|week|month|year|hour) \d+(?: ?(?:-|–|to) ?\d+)?)$"
                   r"|^(?:عام|سنة|منذ|في)?\s*(?:1\d{3}|20\d{2})(?:\s*(?:-|–|إلى)\s*\d{2,4})?$")
_OPTION = re.compile(r"(?i)^(?:option|scenario|alternative|route|variant|choice|case|bid|offer|plan|الخيار|البديل|السيناريو)\s*\w{0,8}$")
_CHOSEN = re.compile(r"(?i)\s*[(\[]\s*(recommended|preferred|our choice|chosen|proposed|موصى به|الموصى به|المفضل)\s*[)\]]")
_STORY = re.compile(r"(?i)^(?:situation|complication|resolution|question|answer|problem|cause|causes|effect|impact|fix|solution|context|"
                    r"challenge|approach|response|result|results|outcome|finding|findings|implication|recommendation|today|tomorrow|now|next|"
                    r"later|then|before|after|الوضع|التحدي|الحل|المشكلة|السبب|الأثر|النتيجة|التوصية|الآن|لاحقا)$")
_MERIT = re.compile(r"(?i)^(?:for|pros?|benefits?|upside|advantages?|strengths?|مع|المزايا|الإيجابيات)$")
STATUS = (("done", r"done|complete[d]?|finished|closed|تم|مكتمل"),
          ("good", r"green|on[ -]?(?:track|plan|schedule|time|target)|good|ok|healthy|ahead|أخضر|على المسار"),
          ("watch", r"amber|yellow|orange|at[ -]?risk|watch|caution|some risk|أصفر|معرض للخطر"),
          ("bad", r"red|off[ -]?(?:track|plan|schedule|target)|late|delayed|behind|blocked|critical|missed|stopped|أحمر|متأخر"),
          ("open", r"grey|gray|not started|planned|open|pending|to do|لم يبدأ|مخطط"))
WORDS = {"done": ("Done", "مكتمل"), "good": ("On track", "على المسار"), "watch": ("At risk", "معرض للخطر"),
         "bad": ("Off track", "خارج المسار"), "open": ("Not started", "لم يبدأ")}
_COLOUR = re.compile(r"(?i)^(?:green|amber|yellow|orange|red|gr[ea]y|ok|good|أخضر|أصفر|أحمر)$")


def plain(t) -> str:
    return re.sub(r"\*\*|\^\w+", "", R._txt(t)).strip()


def _cap(t: str) -> str:
    return t[:1].upper() + t[1:]


def label_of(lead: str) -> tuple[str, str]:
    """("Option A", "Keep the diesel fleet") of "Option A: keep the diesel fleet"; ("", lead) when nothing heads it."""
    m = _LABEL.match(plain(lead))
    if not m or len(m.group(1).split()) > 4:
        return "", plain(lead)
    return m.group(1).strip(), _cap(m.group(2).strip())


def status_of(p: dict) -> tuple[str, str] | None:
    """(kind, word) of a point's status, or None when it has none the reader would know."""
    said = plain(p.get("status") or "")
    for kind, pat in STATUS:
        if re.fullmatch(rf"(?i)\s*(?:{pat})\s*", said):
            return kind, WORDS[kind][is_rtl(plain(p.get("lead")))] if _COLOUR.match(said) else _cap(said)
    return None


def _stem(w: str) -> str:
    return re.sub(r"(?:es|s)$", "", w.lower().strip(".,;:!?\"'()"))


def adds(proof: str, claim: str) -> str:
    """What a proof says that the claim beside it does not: a proof in the claim's own words is cut to what follows them
    ("at 9% against 4%"), and "" when nothing does."""
    if not R.repeats(proof, claim, 0.99):
        return proof
    words = proof.split()
    known = {_stem(w) for w in claim.split()}
    last = max((i for i, w in enumerate(words) if _stem(w) in known), default=-1)
    tail = " ".join(words[last + 1:]).strip(" ,;:-–")
    if len(tail.split()) >= 2 and re.search(r"\d", tail):
        return _cap(tail)
    return "" if not (set(re.findall(r"\d[\d.,]*", proof)) - set(re.findall(r"\d[\d.,]*", claim))) else proof


def points(s: dict) -> list[dict]:
    """The slide's points as {"lead", "proofs", "prov", "label", "claim", "status", "chosen", "ref"}. What does not fit
    the page goes to the notes with a remark."""
    raw = [p if isinstance(p, dict) else {"lead": str(p)} for p in (s.get("points") or [])]
    raw = [p for p in raw if plain(p.get("lead")) or p.get("bullets")]
    if len(raw) > MOST:
        NT.qa(s, f"{len(raw) - MOST} summary points left out: a page holds {MOST}")
        NT.moved(s, [NT.prose(p) for p in raw[MOST:]])
        raw = raw[:MOST]
    refs = list(s.get("_pages") or [])
    refs = refs if len(refs) == len(raw) and len(raw) >= 2 else []
    out = []
    for k, p in enumerate(raw):
        lead = R._txt(p.get("lead"))
        proofs = []
        for b in (p.get("bullets") or [])[:3]:
            t = R._txt(b)
            said = adds(plain(t), plain(lead))
            if said:
                proofs.append({"text": t if said == plain(t) else said, "prov": (b.get("prov") if isinstance(b, dict) else None) or p.get("prov")})
            else:
                NT.qa(s, "a proof left out: it repeats its claim: " + plain(t))
        if len(p.get("bullets") or []) > 3:
            NT.moved(s, [R._txt(b) for b in p["bullets"][3:]])
        chosen = _CHOSEN.search(plain(lead))
        bare = _CHOSEN.sub("", lead) if chosen else lead
        label, claim = label_of(bare)
        out.append({"lead": bare, "proofs": proofs, "prov": p.get("prov"), "label": label, "claim": claim, "status": status_of(p),
                    "chosen": _cap(chosen.group(1)) if chosen else
                    ("موصى به" if is_rtl(plain(lead)) else "Recommended") if p.get("recommended") else "",
                    "ref": refs[k] if refs else ""})
    if not any(p["chosen"] for p in out) and all(_OPTION.match(p["label"]) for p in out):      # the ask names the option
        ask = plain(s.get("decision")).lower()
        named = [p for p in out if re.search(rf"\b{re.escape(p['label'].lower())}\b", ask)]
        if len(named) == 1:
            named[0]["chosen"] = "موصى به" if is_rtl(ask) else "Recommended"
    return out


def told(raw) -> bool:
    """Points that say how they belong together (a status each, options, dates, a story): one line each is enough."""
    labels = [label_of(R._txt(p.get("lead")))[0] for p in raw]
    return bool(raw) and (all(p.get("status") for p in raw) or all(labels))


def kinds(s: dict, pts: list[dict], ask: str, mets: list) -> list[str]:
    """The forms that suit these points, best first; each may still turn out not to hold them."""
    n, labels = len(pts), [p["label"] for p in pts]
    if n < 2:
        return []
    many = max(len(p["proofs"]) for p in pts)
    if sum(1 for p in pts if p["status"]) * 2 > n:
        return ["status"]
    if n >= 3 and all(_DATE.match(x) for x in labels):
        return ["history"]
    if n <= 4 and (all(_OPTION.match(x) for x in labels) or sum(1 for p in pts if p["chosen"]) == 1):
        return ["options"]
    if n == 2:
        return ["sides"]
    if not many:
        return ["lines"]
    if n <= 4 and all(labels) and len(set(labels)) == n:
        return ["story"]
    if n >= 6:
        return ["list"]
    free = []
    short = all(len(plain(p["lead"]).split()) <= 12 and sum(len(plain(b).split()) for b in p["proofs"]) <= 34 for p in pts)
    if ask and not mets and many <= 2:
        free.append("answer")
    if short and n <= 4:
        free.append("columns")
    free.append("rows")
    asked = str(s.get("form") or "").strip().lower()
    if asked in ("answer", "columns", "rows"):
        return [asked] if asked in free or asked == "rows" else free
    seed = zlib.crc32(re.sub(r"[\W\d_]+", "", plain(s.get("title")).lower()).encode())     # a new figure in the title
    k = seed % len(free)                                                                   # does not redesign the page
    return free[k:] + free[:k]


# ------------------------------------------------------------------ measuring
def _proof_blocks(proofs, z, colour=None) -> list[dict]:
    return [{"text": b["text"], "size": z, "bullet": len(proofs) > 1, "space_before": 6 if k else 0, "prov": b.get("prov"),
             **({"color": colour} if colour is not None else {})} for k, b in enumerate(proofs)]


def _claim_block(text, z, prov=None, colour=None) -> dict:
    return {"text": text, "size": z, "bold": True, "numbers": False, "prov": prov, **({"color": colour} if colour is not None else {})}


def _whole(texts, z, w, bold=True) -> bool:
    """No word of these is broken at this size and width."""
    return all(R._need_w(wd, z, bold) <= w - 0.04 for t in texts for wd in plain(t).split())


def _pairs(most: int = 20):
    """The pairs of sizes to try, largest first. A deck to be presented never goes under 14 pt for its proofs if it can."""
    return [p for p in PAIRS if p[0] <= most]


def _need(blocks, w) -> float:
    """The height of these words, on the safe side. Arabic is set in a face the measure does not know, and runs wider."""
    if not blocks:
        return 0.0
    rtl = is_rtl(" ".join(str(b["text"]) for b in blocks))
    return R._need(blocks, w, 0.94 if not rtl else 0.74 if any(b.get("bold") for b in blocks) else 0.84)


def _ref(ctx, sl, n, p, i, x, y, w, h, colour=TC.ACCENT_6) -> None:
    if not p["ref"]:
        return
    b = R._box(sl, x, y, w, h, f"PageRef{i}", MSO_ANCHOR.MIDDLE)
    b.text_frame.word_wrap = False
    R._write(b, [{"text": ("p. " if "-" not in p["ref"] else "pp. ") + p["ref"], "size": R.T["label"], "numbers": False,
                  "color": colour, "align": PP_ALIGN.RIGHT}])


def _numeral(sl, i, x, y, w, h, anchor=MSO_ANCHOR.TOP, colour=TC.ACCENT_1, size=None, inset=0.0) -> None:
    b = R._box(sl, x, y, w, h, f"role_numeral_{i}", anchor)
    b.text_frame.word_wrap = False
    b.text_frame.margin_left = R.Inches(inset)
    R._write(b, [{"text": f"{i:02d}", "size": size or R.T["num"], "bold": True, "heading": True, "numbers": False, "color": colour}])


# ------------------------------------------------------------------ columns: cards, options, two sides, a story
def cards(ctx, sl, n, units, box, mark="number", arrows=False, name="Point", least_full=1.0) -> bool:
    """Two to four columns: a mark (the number, a head bar with the label, or the tag of the chosen one), the claim, a rule
    and the proofs, each level across the columns. A unit is {"label", "claim", "proofs", "prov", "dark", "tag", "ref",
    "head"}. False, with nothing drawn, when the words do not fit, or leave more than least_full of the cards empty."""
    x, y, w, h = box
    k = len(units)
    cw = (w - R.GUT * (k - 1)) / k
    tw = cw - 2 * PAD
    tags = any(u.get("tag") for u in units)
    head = 0.52 if mark == "head" or tags else 0.0        # the chosen one stands over the others by its tag
    top = PAD + (0.5 if mark == "number" else 0.0)
    foot = PAD + (0.3 if any(u.get("ref") for u in units) else 0.0)
    room = h - head - top - foot
    has = any(u["proofs"] for u in units)
    for z, lead in _pairs(20 if k <= 3 else 16):
        if not _whole([u["claim"] for u in units], lead, tw) or not _whole([b["text"] for u in units for b in u["proofs"]], z, tw - 0.2, False):
            continue
        claim = max(_need([_claim_block(u["claim"], lead)] if u["claim"] else [], tw) for u in units)
        proof = max(_need(_proof_blocks(u["proofs"], z), tw) for u in units)
        line = 0.4 if has and claim else 0.0               # the rule between the claim and its proofs
        if claim + proof + line <= room:
            break
    else:
        return False
    spare = room - claim - proof - line
    if spare > least_full * room:                          # a few words at the head of tall empty cards
        return False
    level = k == 2 and has and spare > 0.2 * room and not any(u.get("ref") for u in units)     # few words: a line each,
    if spare > 0.4 * h and not level:                      # level across the two sides; more cards end a little higher
        cut = min(spare - 0.4 * h, 0.4)
        h, spare = h - cut, spare - cut
    air = min(spare * 0.5, 0.8) if line else 0.0            # over and under the rule, the rest under the words
    if mark == "head":
        lw = max(R._need_w(plain(u["label"]), 20, True) for u in units)
        hz = 20 if lw <= cw - 0.8 else 16 if lw * 0.8 <= cw - 0.8 else 14
    for i, u in enumerate(units, 1):
        cx = x + (i - 1) * (cw + R.GUT)
        ink = TC.BACKGROUND_1 if u.get("dark") else TC.TEXT_1
        R._fill(sl, cx, y + head, cw, h - head, TC.TEXT_2 if u.get("dark") else TC.BACKGROUND_2, f"ov_{name}Pane{i}")
        if u.get("tag"):
            tg = R._fill(sl, cx, y, cw, head, TC.ACCENT_1, f"ov_{name}Tag{i}")
            R._shape_text(tg, [{"text": u["tag"], "size": 16, "bold": True, "numbers": False, "color": TC.BACKGROUND_1}],
                          ctx, n, (cx + PAD, y + 0.03, tw, head - 0.06), MSO_ANCHOR.MIDDLE)
        if mark == "head":
            bar = R._fill(sl, cx, y, cw, head, u.get("head", TC.TEXT_2), f"ov_{name}Head{i}", MSO_SHAPE.PENTAGON if arrows else MSO_SHAPE.RECTANGLE)
            if arrows:
                bar.adjustments[0] = min(0.5, 0.2 / head)
            R._shape_text(bar, [{"text": u["label"], "size": hz, "bold": True, "numbers": False, "color": u.get("head_ink", TC.BACKGROUND_1),
                                 "prov": u.get("prov")}], ctx, n, (cx + PAD, y + 0.03, cw - 2 * PAD - 0.1, head - 0.06), MSO_ANCHOR.MIDDLE)
        ty = y + head + PAD
        if mark == "number":
            _numeral(sl, i, cx + PAD, ty, tw, 0.42, colour=TC.BACKGROUND_1 if u.get("dark") else TC.ACCENT_1)
        ty = ry = y + head + top
        if u["claim"]:
            R._write(R._box(sl, cx + PAD, ty, tw, claim, f"Claim{i}"), [_claim_block(u["claim"], lead, u.get("prov"), ink)], ctx, n)
        if u["proofs"] and level:
            if claim:
                ry = ty + claim + 0.15
                R._rule(sl, cx + PAD, ry, tw, TC.ACCENT_5, 0.75, f"SummaryRule{i}")
            else:
                ry -= 0.15
            rows_ = max(len(v["proofs"]) for v in units)
            rh = min((y + h - 0.12 - ry) / rows_, 1.6)
            for q, b in enumerate(u["proofs"]):
                R._write(R._box(sl, cx + PAD, ry + q * rh + 0.05, tw, rh - 0.1, f"Evidence{i}_{q + 1}", MSO_ANCHOR.MIDDLE),
                         _proof_blocks([b], z, ink), ctx, n)
                if q:
                    R._rule(sl, cx + PAD, ry + q * rh, tw, TC.ACCENT_5, 0.5, f"ov_{name}Rule{i}_{q}")
        elif u["proofs"] and not claim:
            R._write(R._box(sl, cx + PAD, ty, tw, y + h - foot - ty, f"Evidence{i}"), _proof_blocks(u["proofs"], z, ink), ctx, n)
        elif u["proofs"]:
            ry = ty + claim + 0.12 + air / 2
            R._rule(sl, cx + PAD, ry, tw, TC.ACCENT_5, 0.75, f"SummaryRule{i}")
            R._write(R._box(sl, cx + PAD, ry + 0.2 + air / 2, tw, max(proof, y + h - foot - ry - 0.2 - air / 2), f"Evidence{i}"),
                     _proof_blocks(u["proofs"], z, ink), ctx, n)
        _ref(ctx, sl, n, {"ref": u.get("ref") or ""}, i, cx + PAD, y + h - 0.42, tw, 0.3, TC.BACKGROUND_1 if u.get("dark") else TC.ACCENT_6)
    return True


def _columns(ctx, s, sl, n, pts, box, ask) -> bool:
    return cards(ctx, sl, n, [dict(p, claim=p["lead"]) for p in pts], box, least_full=0.33)


def _options(ctx, s, sl, n, pts, box, ask) -> bool:
    return cards(ctx, sl, n, [dict(p, claim=p["lead"], dark=bool(p["chosen"]), tag=p["chosen"]) for p in pts], box, mark="tag", name="Option")


def _sides(ctx, s, sl, n, pts, box, ask) -> bool:
    if not all(p["label"] for p in pts):
        return cards(ctx, sl, n, [dict(p, claim=p["lead"]) for p in pts], box, mark="none", name="Side")
    first = 1 if _MERIT.match(pts[1]["label"]) else 0      # the side that speaks for it takes the accent
    return cards(ctx, sl, n, [dict(p, head=TC.ACCENT_1 if k == first else TC.TEXT_2) for k, p in enumerate(pts)], box, mark="head", name="Side")


def _story(ctx, s, sl, n, pts, box, ask) -> bool:
    told = all(_STORY.match(p["label"]) for p in pts)      # one leads to the next: the last is the answer
    return cards(ctx, sl, n, [dict(p, head=TC.ACCENT_1 if told and k == len(pts) - 1 else TC.TEXT_2) for k, p in enumerate(pts)], box,
                 mark="head", arrows=told, name="Story")


# ------------------------------------------------------------------ rows: status, history, lines, the answer
def _row_type(pts, cols, h, claim_of, both=False):
    """(proof size, claim size) for rows of one height, or None. cols: the widths of the claim and of the proofs; both: the
    proofs stand under the claim in one column."""
    rh = h / len(pts)
    for z, c in _pairs(20 if len(pts) <= 4 else 16):
        if not _whole([claim_of(p) for p in pts], c, cols[0]):
            continue
        need = [((_need([_claim_block(claim_of(p), c)], cols[0]), _need(_proof_blocks(p["proofs"], z), cols[1]))) for p in pts]
        if max(sum(q) + 0.05 if both else max(q) for q in need) <= rh - 0.22:
            return z, c
    return None


def _status(ctx, s, sl, n, pts, box, ask) -> bool:
    x, y, w, h = box
    refs = any(p["ref"] for p in pts)
    cx, cw = R.span24(0, 6)
    px, pw = R.span24(7, 10)
    dx, _ = R.span24(11, 23)
    dw = x + w - dx - (0.9 if refs else 0.0)
    pw = min(pw, 1.75)
    got = _row_type(pts, (cw, dw), h, lambda p: p["lead"])
    if not got or max(R._need_w(p["status"][1], 14, True) for p in pts if p["status"]) > pw - 0.2:
        return False
    z, c = got
    rh = h / len(pts)
    look = {"done": (TC.BACKGROUND_2, TC.TEXT_1), "good": (TC.BACKGROUND_2, TC.TEXT_1), "open": (TC.BACKGROUND_1, TC.TEXT_1),
            "watch": (TC.ACCENT_1, TC.BACKGROUND_1), "bad": (TC.TEXT_2, TC.BACKGROUND_1)}
    for i, p in enumerate(pts, 1):
        ry = y + (i - 1) * rh
        R._write(R._box(sl, cx, ry + 0.06, cw, rh - 0.12, f"Claim{i}", MSO_ANCHOR.MIDDLE), [_claim_block(p["lead"], c, p["prov"])], ctx, n)
        if p["status"]:
            fill, ink = look[p["status"][0]]
            pill = R._fill(sl, px, ry + rh / 2 - 0.2, pw, 0.4, fill, f"ov_Status{i}")
            if p["status"][0] == "open":
                pill.line.color.theme_color, pill.line.width = TC.ACCENT_6, R.Pt(1)
            R._shape_text(pill, [{"text": p["status"][1], "size": 14, "bold": True, "numbers": False, "color": ink, "align": PP_ALIGN.CENTER}],
                          ctx, n, (px + 0.05, ry + rh / 2 - 0.17, pw - 0.1, 0.34), MSO_ANCHOR.MIDDLE)
        if p["proofs"]:
            R._write(R._box(sl, dx, ry + 0.06, dw, rh - 0.12, f"Evidence{i}", MSO_ANCHOR.MIDDLE), _proof_blocks(p["proofs"], z), ctx, n)
        _ref(ctx, sl, n, p, i, x + w - 0.8, ry + 0.06, 0.8, rh - 0.12)
        if i < len(pts):
            R._rule(sl, x, ry + rh, w, TC.ACCENT_5, 0.75, f"SummaryRule{i}")
    return True


def _history(ctx, s, sl, n, pts, box, ask) -> bool:
    x, y, w, h = box
    refs = any(p["ref"] for p in pts)
    tx, _ = R.span24(6, 23)
    tw = x + w - tx - (0.9 if refs else 0.0)
    dw = R.span24(0, 4)[1]
    got = _row_type(pts, (tw, tw), h, lambda p: p["claim"], both=True)
    if not got:
        return False
    z, c = got
    dz = next((q for q in (28, 24, 20, 16) if all(R._need_w(p["label"], q, True) <= dw - 0.05 for p in pts)), None)
    if dz is None:
        dz = 16
        if max(_need([_claim_block(p["label"], dz)], dw) for p in pts) > h / len(pts) - 0.1:
            return False
    rh = h / len(pts)
    lx = R.colx24(5) + R.CW / 2
    for i, p in enumerate(pts, 1):
        ry = y + (i - 1) * rh
        db = R._box(sl, x, ry + 0.06, dw, rh - 0.12, f"role_numeral_Date{i}", MSO_ANCHOR.MIDDLE)
        R._write(db, [{"text": p["label"], "size": dz, "bold": True, "heading": True, "numbers": False, "color": TC.ACCENT_1, "prov": p["prov"]}], ctx, n)
        if i > 1:                                          # from the dot above to this one
            R._fill(sl, lx - 0.0125, ry - rh / 2 + 0.12, 0.025, rh - 0.24, TC.ACCENT_5, f"ov_HistoryLine{i - 1}")
        dot = R._fill(sl, lx - 0.09, ry + rh / 2 - 0.09, 0.18, 0.18, TC.ACCENT_1, f"ov_HistoryDot{i}", MSO_SHAPE.OVAL)
        dot.line.color.theme_color, dot.line.width = TC.BACKGROUND_1, R.Pt(1.5)
        bl = _proof_blocks(p["proofs"], z)
        if bl:
            bl[0]["space_before"] = 3
        R._write(R._box(sl, tx, ry + 0.06, tw, rh - 0.12, f"Claim{i}", MSO_ANCHOR.MIDDLE), [_claim_block(p["claim"], c, p["prov"])] + bl, ctx, n)
        _ref(ctx, sl, n, p, i, x + w - 0.8, ry + 0.06, 0.8, rh - 0.12)
    return True


def _lines(ctx, s, sl, n, pts, box, ask) -> bool:
    x, y, w, h = box
    k = len(pts)
    rh = min((h - GAP * (k - 1)) / k, SP.HOLLOW_MIN - 0.05)
    refs = any(p["ref"] for p in pts)
    tw = w - 1.15 - PAD - (0.9 if refs else 0.0)
    z = next((z for z in (24, 20, 16, 14, 12) if max(_need([_claim_block(p["lead"], z)], tw) for p in pts) <= rh - 0.2), None)
    if z is None:
        return False
    for i, p in enumerate(pts, 1):
        ry = y + (i - 1) * (rh + GAP)
        band = R._fill(sl, x, ry, w, rh, TC.BACKGROUND_2, f"ov_LineBand{i}")
        R._shape_text(band, [_claim_block(p["lead"], z, p["prov"])], ctx, n, (x + 1.15, ry + 0.05, tw, rh - 0.1), MSO_ANCHOR.MIDDLE)
        _numeral(sl, i, x, ry + 0.05, R.span24(0, 1)[1], rh - 0.1, MSO_ANCHOR.MIDDLE, size=min(28, z + 4), inset=PAD)
        _ref(ctx, sl, n, p, i, x + w - 0.8 - PAD, ry + 0.06, 0.8, rh - 0.12)
    return True


def _answer(ctx, s, sl, n, pts, box, ask) -> bool:
    x, y, w, h = box
    pw = R.span24(0, 7)[1]
    label, said = label_of(ask)
    tw = pw - 0.6
    lb = [{"text": label, "size": 14, "bold": True, "numbers": False, "color": TC.BACKGROUND_1}] if label else []
    lh = 0.45 if label else 0.0
    z = next((z for z in (32, 28, 24, 20) if _whole([said], z, tw) and _need([_claim_block(said, z)], tw) <= h - lh - 0.7), None)
    if z is None or _need([_claim_block(said, z)], tw) + lh < 0.42 * h:       # too long for it, or an empty box
        return False
    nx, nw = R.span24(8, 8)
    tx = R.colx24(9)
    refs = any(p["ref"] for p in pts)
    cw = x + w - tx - (0.9 if refs else 0.0)
    got = _row_type(pts, (cw, cw), h, lambda p: p["lead"], both=True)
    if not got or got[0] < 14 <= R.T["body"]:
        return False
    pz, c = min(got, (16, 20))
    panel = R._fill(sl, x, y, pw, h, TC.TEXT_2, "ov_AnswerPanel")
    R._shape_text(panel, [_claim_block(said, z, None, TC.BACKGROUND_1)], ctx, n, (x + 0.3, y + 0.3 + lh, tw, h - lh - 0.6), MSO_ANCHOR.MIDDLE)
    if lb:
        R._write(R._box(sl, x + 0.3, y + 0.28, tw, 0.34, "ov_AnswerLabel"), lb, ctx, n)
        R._rule(sl, x + 0.3, y + 0.68, 0.6, TC.ACCENT_1, 2.25, "ov_AnswerRule")
    rh = h / len(pts)
    for i, p in enumerate(pts, 1):
        ry = y + (i - 1) * rh
        _numeral(sl, i, nx, ry + 0.06, nw, rh - 0.12, MSO_ANCHOR.MIDDLE)
        bl = _proof_blocks(p["proofs"], pz)
        if bl:
            bl[0]["space_before"] = 4
        R._write(R._box(sl, tx, ry + 0.06, cw, rh - 0.12, f"Claim{i}", MSO_ANCHOR.MIDDLE), [_claim_block(p["lead"], c, p["prov"])] + bl, ctx, n)
        _ref(ctx, sl, n, p, i, x + w - 0.8, ry + 0.06, 0.8, rh - 0.12)
        if i < len(pts):
            R._rule(sl, nx, ry + rh, x + w - nx, TC.ACCENT_5, 0.75, f"SummaryRule{i}")
    return True


# ------------------------------------------------------------------ a numbered grid
def _list(ctx, s, sl, n, pts, box, ask) -> bool:
    x, y, w, h = box
    k = len(pts)
    cols = 3 if k <= 6 else 4
    rows = -(-k // cols)
    cw = (w - R.GUT * (cols - 1)) / cols
    vg = 0.25
    rh = (h - vg * (rows - 1)) / rows
    num = 0.75 if cols < 4 else 0.0                        # beside the words, or over them in narrow columns
    tw = cw - num - 0.1
    refs = any(p["ref"] for p in pts)
    room = rh - 0.2 - (0.0 if num else 0.5) - (0.3 if refs else 0.0)
    for z, c in _pairs():
        if not _whole([p["lead"] for p in pts], c, tw):
            continue
        claim = max(_need([_claim_block(p["lead"], c)], tw) for p in pts)
        proof = max(_need(_proof_blocks(p["proofs"], z), tw) for p in pts)
        if claim + proof + 0.12 <= room:
            break
    else:
        return False
    for i, p in enumerate(pts, 1):
        cx, cy = x + (i - 1) % cols * (cw + R.GUT), y + (i - 1) // cols * (rh + vg)
        if cy > y:                                         # (the first row stands under the title's own rule)
            R._rule(sl, cx, cy, cw, TC.ACCENT_5, 0.75, f"ov_ListRule{i}")
        _numeral(sl, i, cx, cy + 0.16, 0.7, 0.45, size=28 if z >= 14 and num else R.T["num"])
        bl = _proof_blocks(p["proofs"], z)
        if bl:
            bl[0]["space_before"] = 8
        R._write(R._box(sl, cx + num, cy + 0.2 + (0.0 if num else 0.45), tw, rh - 0.2 - (0.0 if num else 0.45) - (0.3 if refs else 0.0), f"Claim{i}"),
                 [_claim_block(p["lead"], c, p["prov"])] + bl, ctx, n)
        _ref(ctx, sl, n, p, i, cx + num, cy + rh - 0.3, tw, 0.28)
    return True


# ------------------------------------------------------------------ the figures
_SHARE = re.compile(r"(?i)(?:of|\u0645\u0646)\s")


def fresh(s: dict, pts_raw) -> list[dict]:
    """The figures the points do not already give: one that repeats them says it twice."""
    said = " ".join(plain(x) for p in pts_raw or [] if isinstance(p, dict) for x in [p.get("lead") or ""] + list(p.get("bullets") or []))
    mets = [m for m in (s.get("metrics") or []) if isinstance(m, dict) and str(m.get("value") or "").strip()]
    new = [not re.search(rf"(?<![\d.,]){re.escape(plain(m['value']))}(?![\d])", said) for m in mets]
    for i in range(1, len(mets)):                         # "$43M savings", "2.6% of sales": the second is a share of the
        if new[i] and _SHARE.match(plain(mets[i].get("label"))):      # first and says nothing without it
            new[i - 1] = True
    return [m for m, k in zip(mets, new) if k][:4]


def room(pts, h: float) -> bool:
    """Is there room for a strip of figures over these points at the smallest size of the rows?"""
    lw, dw = R.span24(1, 9)[1] - 0.24, R.span24(10, 23)[1]
    return sum(max(_need([_claim_block(whole(p), 15)], lw), _need(_proof_blocks(p["proofs"], 12), dw)) + 0.2 for p in pts) <= h - 1.35


def whole(p: dict) -> str:
    """A point's claim with its status or its tag in words, for the rows, which have no place of their own for them."""
    said = p["chosen"].lower() if p["chosen"] else p["status"][1].lower() if p["status"] else ""
    return p["lead"] + (f" ({said})" if said else "")


def strip(ctx, s, sl, n, mets, y, cols=0) -> float:
    """The figures large in one row across the page, each with its label right under it; one alone has it beside. cols:
    the columns under them, whose edges they keep. Returns the height they take."""
    x, w = R.LEFT, R.RIGHT - R.LEFT
    k = len(mets)
    vals = [R.MINUS.sub("\u2212", plain(m["value"])) for m in mets]
    cols = max(k, cols if cols <= 4 else 0)
    cw = (w - R.GUT * (cols - 1)) / cols
    tw = cw - (0.2 if k > 1 else 0.0)
    z = min(R._one_line_size(v, 36, tw if k > 1 else 0.4 * w, 20) for v in vals)
    lz = 14 if R.T["body"] <= 14 else 16
    lab = [[{"text": R._txt(m.get("label")), "size": lz, "numbers": False, "prov": m.get("prov")}] for m in mets]
    vh = z * 1.2 / 72
    h = vh + 0.1 if k == 1 else vh + max(_need(b, tw) for b in lab) + 0.06
    R._fill(sl, x, y, w, h, TC.BACKGROUND_2, "ov_MetricsPanel")
    for i, (m, v) in enumerate(zip(mets, vals), 1):
        cx = x + (i - 1) * (cw + R.GUT)
        val = {"text": v, "size": z, "bold": True, "heading": True, "numbers": False, "color": TC.ACCENT_1, "line_spacing": 1.12}
        ctx.track(n, v, m.get("prov") or s.get("title_prov"))
        if k == 1:
            vw = R._need_w(v, z, True) * 1.08 + 0.1
            at = next((q for q in range(1, 20) if R.colx24(q) - R.GUT >= x + vw), 20)      # the label on the next column
            vw, lx = R.colx24(at) - R.GUT - x, R.colx24(at)
            R._write(R._box(sl, x, y, vw, h, "role_numeral_Metric1", MSO_ANCHOR.MIDDLE), [val])
            R._write(R._box(sl, lx, y, x + w - lx, h, "MetricLabel1", MSO_ANCHOR.MIDDLE), [dict(lab[0][0], size=20)], ctx, n)
            continue
        R._write(R._box(sl, cx, y, cw, h, f"role_numeral_Metric{i}"), [val] + lab[i - 1], ctx, n)
    return h


FORMS = {"status": _status, "history": _history, "options": _options, "sides": _sides, "story": _story, "lines": _lines,
         "answer": _answer, "columns": _columns, "list": _list}


def draw(ctx, s, sl, n, pts, ask, mets, box, forms) -> bool:
    """The first of these forms that holds the points, drawn in box; False when none does (the rows are drawn)."""
    for f in forms:
        if f == "rows":
            return False
        if FORMS[f](ctx, s, sl, n, pts, box, ask):
            ctx.composed = True
            return True
    return False
