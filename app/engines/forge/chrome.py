"""Deck structure and chrome: the pieces around the content slides that make a deck look finished.

- cover variants that carry a brand graphic without a photo: "diagonal" (a bold colour block cut at an angle), "band"
  (a curved accent band under the title), "photo" (a full-bleed picture the user supplied under a large colour block);
  "dark" is the original navy cover (render.a_cover). Logos of the client and the advisor, date and client name.
- section dividers: a large numeral and the section name ("01. Transaction summary"), accent colour, a faint watermark.
- the table of contents' page ranges ("03 - 07"), computed from the deck as it was built (continuation pages count).
- running chrome: client and advisor logos in the header, "Strictly Private & Confidential" and a DRAFT tag in the top
  row, optional tracker tabs at the foot that show the current section.
Options come from the brand dict of render() (brand.render_kwargs, or chrome_look() from the request's words); defaults
are the banker's: confidentiality mark off unless the request, template or brand asks for it, draft off, tracker off, no dividers unless the deck is long or asked for.
Arabic decks: apply_rtl mirrors every shape of a slide whose title is Arabic; mirrored_align() fixes the text alignment
of the shapes drawn here so right-aligned numbers hug the new edge.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


CONF_TEXT = "Strictly Private & Confidential"
CONF_TEXT_AR = "سري للغاية"
DRAFT_TEXT = "DRAFT"
DRAFT_TEXT_AR = "مسودة"
STYLES = ("dark", "diagonal", "band", "photo")
DEFAULTS = {"confidential": False, "draft": False, "tracker": False, "cover_style": None, "cover_image": None,
            "client_logo": None, "advisor_logo": None, "client": None, "advisor": None, "dividers": None}
MARK_PT = 10                                    # overlay text is never below 10 pt (the diagram rule)
TRACK_Y, TRACK_H = 7.24, 0.22                    # tracker tabs: below the source line, above the slide's edge
HEAD_LOGO_Y, HEAD_LOGO_H = 0.22, 0.3            # header logos: right of the title, under the top row
PREFIXES = ("ov_Chrome", "ov_Agenda", "AgendaPage", "ov_Divider", "ov_Tracker", "role_subtitle_Head", "Firm")   # shapes whose alignment mirrors


# ------------------------------------------------------------------ options
def _brand():
    from . import render as R
    return R.BRAND


def conf_text(rtl: bool = False) -> str:
    v = _brand().get("confidential")
    if isinstance(v, str) and v.strip():
        return v.strip()
    return (CONF_TEXT_AR if rtl else CONF_TEXT) if v else ""


def draft_text(rtl: bool = False) -> str:
    v = _brand().get("draft")
    if isinstance(v, str) and v.strip():
        return v.strip()
    return (DRAFT_TEXT_AR if rtl else DRAFT_TEXT) if v else ""


def _rtl(s) -> bool:
    from .common import is_rtl
    return is_rtl(re.sub(r"\*\*", "", str((s or {}).get("title") or "")))


def _logo_paths() -> list[str]:
    """Client first, then advisor, each only when its file exists (a name alone is fetched once, never raises)."""
    out = []
    for key, name in (("client_logo", "client"), ("advisor_logo", "advisor")):
        p = _brand().get(key)
        if not p and _brand().get(name):
            try:
                from . import logos
                p = logos.fetch(str(_brand()[name]))
                if not p:                                     # not in the icon libraries (CI Capital, a regional
                    from . import site_logo                   # bank, a private client): from the company's own site
                    p = site_logo.find(str(_brand()[name]))
            except Exception:                                 # noqa: BLE001 - a logo never breaks a deck
                p = None
        if p and Path(str(p)).exists():
            out.append(str(p))
    return out


def chrome_look(task: str, options: dict | None = None) -> dict:
    """Brand-dict entries the request asks for: 'draft', 'no confidentiality mark', 'tracker tabs', 'diagonal / curved /
    photo cover', 'with section dividers'; options (a dict from the app) win over the words."""
    t = (task or "").lower()
    o = dict(options or {})
    out: dict = {}
    if re.search(r"\b(?:no|without|drop|remove|omit)\b[^.;]{0,24}\b(?:confidential\w*|private)\b", t):
        out["confidential"] = False
    elif re.search(r"\b(?:strictly\s+)?(?:private\s+(?:and|&)\s+)?confidential\b(?!\s+(?:data|information|figures))|\bmark(?:ed)?\s+(?:it\s+)?(?:as\s+)?private\b", t):
        out["confidential"] = True                         # only when the request asks for it: never from a template's own footer
    if re.search(r"\bdraft\b(?! (?:of|a|an|the|version))|\bwork in progress\b|\bfor discussion only\b", t):
        out["draft"] = True
    if re.search(r"\b(?:tracker|section|navigation|chapter)\s+tabs?\b|\btabs? (?:at|along) the (?:bottom|foot)\b", t):
        out["tracker"] = True
    for word, style in (("diagonal", "diagonal"), ("curved", "band"), ("curve", "band"), ("band cover", "band"),
                        ("photo cover", "photo"), ("picture cover", "photo")):
        if word in t:
            out["cover_style"] = style
            break
    if re.search(r"\b(?:section )?(?:dividers?|divider (?:slides|pages))\b", t) and not re.search(
            r"\b(?:no|without)\b[^.;]{0,16}\bdividers?\b", t):
        out["dividers"] = True
    elif re.search(r"\b(?:no|without)\b[^.;]{0,16}\bdividers?\b", t):
        out["dividers"] = False
    who = logo_asked(task)
    if who and not o.get("client") and user_named(who):
        out["client"] = who                                # its logo goes on the cover and the slide header
    for k in DEFAULTS:
        if k in o and o[k] not in (None, ""):
            out[k] = o[k]
    return out


_NAME = r"(?P<n>(?:[A-Z0-9][\w&.\-]*|of|and|de|du|al|el)(?:\s+(?:[A-Z0-9][\w&.\-]*|of|and|de|du|al|el|&)){0,5})"
_LOGO_ASKS = (
    re.compile(r"\blogo\s+(?:of|for)\s+(?:the\s+)?" + _NAME),                       # "the logo of CI Capital"
    re.compile(r"(?:^|[^\w])" + _NAME + r"(?:'s|\u2019s)?\s+logos?\b"),             # "with CI Capital's logo"
)
_NOT_A_NAME = re.compile(r"(?i)^(?:the|a|an|our|my|their|its|your|this|that|company|client|firm|bank|add|use|with|put|"
                         r"include|insert|show|place|and|of|logo|a company|brand|new|same|official)$")


_GENERIC = {"the", "and", "of", "capital", "bank", "group", "holding", "holdings", "company", "co", "inc", "ltd", "llc",
            "plc", "sae", "industries", "partners", "securities", "investments", "investment", "international", "global",
            "financial", "finance", "food", "foods", "advisors", "advisory", "asset", "management", "corp", "corporation"}


def _norm_words(t: str) -> str:
    return " " + re.sub(r"[^a-z0-9]+", " ", str(t or "").lower()).strip() + " "


def user_named(name: str, words: str | None = None) -> bool:
    """True when the user themselves named this company: in their own words of this chat (units.user_words) or in the
    active company profile (Settings > Company). A firm the agent took from its memory or an earlier chat never lands
    on a deck: a sell-side deck for Edita carried CI Capital's logo and name on its cover, which no message of that
    chat had named (Dec 2026). With no user words known (the request is the user's own, e.g. `meshpool run`), True."""
    if words is None:
        try:
            from .units import user_words
            words = user_words()
        except Exception:  # noqa: BLE001 - no words known: the request is the user's own
            words = ""
    pool = str(words or "")
    try:
        from . import brand as B
        prof = B.active() or {}
        pool += " " + " ".join(str(prof.get(k) or "") for k in ("name", "footer", "client", "advisor"))
    except Exception as e:  # noqa: BLE001 - a broken profile store adds nothing
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "forge.chrome.user_named")
    if not str(words or "").strip():
        return True
    hay, nm = _norm_words(pool), _norm_words(name).strip()
    if not nm:
        return False
    if f" {nm} " in hay:
        return True
    toks = nm.split()
    acro = "".join(w[0] for w in toks if w not in ("of", "and", "the"))
    if len(acro) >= 2 and f" {acro} " in hay:                 # "CIB" for Commercial International Bank
        return True
    return any(len(w) >= 3 and w not in _GENERIC and f" {w} " in hay for w in toks)


def logo_asked(task: str) -> str:
    """The company whose logo the request asks for ("add CI Capital's logo", "with the logo of EFG Hermes"), or ""."""
    for rx in _LOGO_ASKS:
        for m in rx.finditer(task or ""):
            words = m.group("n").split()
            while words and (_NOT_A_NAME.match(words[0]) or words[0][:1].islower()):
                words = words[1:]                          # "with the CI Capital logo": the name starts at "CI"
            while words and (words[-1][:1].islower() or words[-1].lower() in ("logo", "&")):
                words = words[:-1]                         # "Commercial International Bank" keeps its "Bank"
            name = " ".join(words).strip(" .,'")
            if name and len(name) <= 60 and any(c.isupper() for c in name) and not _NOT_A_NAME.match(name):
                return name
    return ""


# ------------------------------------------------------------------ small drawing helpers
def _text(sl, x, y, w, h, name, blocks, anchor=MSO_ANCHOR.TOP):
    from . import render as R
    return R._write(R._box(sl, x, y, w, h, name, anchor), blocks)


def _poly(sl, pts, color, name):
    """A filled polygon from points in inches."""
    fb = sl.shapes.build_freeform(Inches(pts[0][0]), Inches(pts[0][1]))
    fb.add_line_segments([(Inches(x), Inches(y)) for x, y in pts[1:]], close=True)
    shp = fb.convert_to_shape()
    shp.name = name
    from . import render as R
    R._strip_style(shp)
    shp.fill.solid()
    shp.fill.fore_color.theme_color = color
    shp.line.fill.background()
    return shp


def _to_back(sl, shp, at=2):
    el = shp._element
    el.getparent().remove(el)
    sl.shapes._spTree.insert(at, el)


# ------------------------------------------------------------------ the top row and header logos
def _col_left(x: float) -> float:
    """The nearest column start at or left of x (boxes sit on the 24-column grid, P7)."""
    from . import render as R
    return max([R.colx24(i) for i in range(R.COLS) if R.colx24(i) <= x + 1e-6] or [R.LEFT])


def _col_right(x: float, up: bool = False) -> float:
    """The nearest column end at or left of x (up: at or right of x)."""
    from . import render as R
    ends = [R.colx24(i) + R.CW for i in range(R.COLS)]
    if up:
        return min([e for e in ends if e >= x - 1e-6] or [R.RIGHT])
    return max([e for e in ends if e <= x + 1e-6] or [R.LEFT + R.CW])


def top_row(ctx, s, sl, light: bool = False, left_at: tuple | None = None) -> float:
    """The confidentiality mark and the DRAFT tag in the top row, right to left. Returns the x the row has used down
    to (RIGHT when nothing is drawn), so the deck's stamps start left of it. light: white ink (a dark page);
    left_at=(x, y): laid out left to right from there instead (a cover whose top right is a picture)."""
    from . import render as R
    rtl = _rtl(s)
    ink = TC.BACKGROUND_2 if light else TC.ACCENT_6
    tag = TC.BACKGROUND_1 if light else TC.TEXT_1
    ct, dt = conf_text(rtl), draft_text(rtl)
    cw = 0.14 + R._need_w(ct, MARK_PT) if ct else 0.0
    dw = 0.3 + R._need_w(dt, MARK_PT, True) if dt else 0.0
    y = left_at[1] if left_at else 0.02
    if left_at:                                            # left to right from x
        x = _col_left(left_at[0])
        d_l = x
        d_r = _col_right(d_l + dw, up=True) if dt else d_l
        c_l = (_col_right(d_r, up=True) + R.GUT if dt else x)
        c_l = _col_left(c_l + 0.05) if dt else x
        c_r = _col_right(c_l + cw, up=True) if ct else c_l
    else:                                                  # right to left from the margin
        c_r = R.RIGHT
        c_l = _col_left(c_r - cw) if ct else c_r
        d_r = _col_right(c_l - 0.1) if dt else c_l
        d_l = _col_left(d_r - dw) if dt else d_r
    if dt:
        box = R._fill(sl, d_l, y + 0.01, d_r - d_l, 0.19, TC.TEXT_2 if light else TC.BACKGROUND_1, "ov_ChromeDraftBox")
        box.line.fill.solid()
        box.line.color.theme_color = tag
        box.line.width = Inches(0.012)
        R._shape_text(box, [{"text": dt, "size": MARK_PT, "bold": True, "numbers": False, "color": tag,
                             "align": PP_ALIGN.CENTER}], None, None, (d_l, y + 0.01, d_r - d_l, 0.19),
                      MSO_ANCHOR.MIDDLE)
    if ct:
        _text(sl, c_l, y, c_r - c_l, 0.2, "ov_ChromeConfidential", [{"text": ct, "size": MARK_PT, "numbers": False,
              "color": ink, "align": PP_ALIGN.RIGHT if not left_at else PP_ALIGN.LEFT}], MSO_ANCHOR.MIDDLE)
    return (min(d_l, c_l) - 0.12) if not left_at else R.RIGHT


def head_logos(ctx, s, sl) -> float:
    """The client's and the advisor's logos at the top right, the advisor outermost, a hairline between. Returns the
    width used from the right margin (0 when no logo is drawn)."""
    from . import render as R
    paths = _logo_paths()
    if not paths:
        return 0.0
    x = R.RIGHT
    used = 0.0
    for k, p in enumerate(reversed(paths)):                    # advisor first (rightmost)
        try:
            w, h = R._logo_size(p, HEAD_LOGO_H, 1.5)
        except Exception:                                      # noqa: BLE001
            continue
        name = "client" if (k == 1 or len(paths) == 1 and not _brand().get("advisor_logo")) else "advisor"
        dw = R.logo_shape(sl, p, x - w, HEAD_LOGO_Y + (HEAD_LOGO_H - h) / 2, h, w / max(h, 1e-6),
                          f"ov_ChromeLogo_{name}", f"{name} logo", exact_w=w)
        if not dw:
            continue
        x -= dw
        used += dw
        if k == 0 and len(paths) == 2:
            R._rule(sl, x - 0.14, HEAD_LOGO_Y, 0.0, TC.ACCENT_5, 0.5, "ov_ChromeLogoSep")
            x -= 0.28
            used += 0.28
    return used


def logo_reserve(s=None) -> float:
    """Width the header logos take from the title (0 without logos); the title and its rule keep clear of them."""
    from . import render as R
    tot, n = 0.0, 0
    for p in _logo_paths():
        try:
            tot += R._logo_size(p, HEAD_LOGO_H, 1.5)[0]
            n += 1
        except Exception as _e:                                      # noqa: BLE001
            swallowed(_e, "engines.forge.chrome.logo_reserve")
    return tot + (0.28 if n == 2 else 0) + 0.3 if n else 0.0


# ------------------------------------------------------------------ tracker tabs
def tracker(ctx, s, sl) -> None:
    """Tabs along the foot, one per section, the current one dark (the equity-research decks' navigator)."""
    from . import render as R
    if not _brand().get("tracker"):
        return
    secs = getattr(ctx, "sections", None) or []
    cur = str(s.get("section") or "").strip().lower()
    if len(secs) < 2 or not cur or s.get("archetype") in R.DIVIDERS:
        return
    secs = secs[:7]
    if cur not in [x["title"].strip().lower() for x in secs]:       # a page outside the sections (the summary)
        return
    k = len(secs)
    for i, sec in enumerate(secs):
        on = sec["title"].strip().lower() == cur
        a, b = i * R.COLS // k, (i + 1) * R.COLS // k - 1      # the columns this tab spans (the 24-column grid)
        x, w = R.colx24(a), R.colx24(b) + R.CW - R.colx24(a)
        tab = R._fill(sl, x, TRACK_Y, w, TRACK_H, TC.TEXT_1 if on else TC.BACKGROUND_2, f"ov_TrackerTab{i + 1}")
        label = f"{int(sec['no']):02d}  {sec['title']}" if str(sec["no"]).isdigit() else sec["title"]
        sz = MARK_PT
        while R._need_w(label, sz, on) > w - 0.12 and len(label.split()) > 2:
            label = " ".join(label.split()[:-1])             # never below 8 pt: the name is shortened, whole words
        R._shape_text(tab, [{"text": label, "size": sz, "bold": on, "numbers": False, "align": PP_ALIGN.CENTER,
                             "color": TC.BACKGROUND_1 if on else TC.ACCENT_6}], None, None,
                      (x + 0.04, TRACK_Y, w - 0.08, TRACK_H), MSO_ANCHOR.MIDDLE)


def one_line_source(blocks: list[dict], text: str, sw: float) -> list[dict]:
    """With tracker tabs under it the source keeps to one line: whole clauses, the rest goes to the checks."""
    from . import render as R
    if R._need(blocks, sw) <= 0.2:
        return blocks
    keep = ""
    for c in R._clauses(text):
        cand = (keep + c).rstrip(" ;,")
        if keep and R._need([{"text": cand, "size": R.T["src"] - 1, "numbers": False}], sw) > 0.2:
            break
        keep += c
    return [{"text": (keep or text).rstrip(" ;,"), "size": R.T["src"] - 1, "numbers": False}]


# ------------------------------------------------------------------ cover variants
def cover_style(s) -> str:
    """The cover's look: the brand's or the slide's choice, else photo when a picture was supplied, diagonal when the
    cover carries logos (the dark field hides logos drawn for white paper), else the original dark cover."""
    want = str(s.get("cover_style") or _brand().get("cover_style") or "").lower()
    img = _brand().get("cover_image")
    has_img = bool(img) and Path(str(img)).exists()
    if want in STYLES:
        return "diagonal" if want == "photo" and not has_img else want
    if has_img:
        return "photo"
    if _logo_paths():
        return "diagonal"
    return "dark"


def _title_block(ctx, s, sl, n, x, w, y_end, color, sub_color, size_opts=(44, 40, 36, 32, 28)):
    """The title in its placeholder, bottom-anchored on y_end, then the subtitle under it. Returns the y below."""
    from . import render as R
    from .common import wrap_lines
    clean = lambda t: re.sub(r"\*\*|\^\w+", "", t or "")      # noqa: E731
    title = clean(s.get("title"))
    f = R._font("head", True)
    size = next((z for z in size_opts if wrap_lines(title, w - 0.2, z, f, 0.97) <= 3), size_opts[-1])
    lines = wrap_lines(title, w - 0.2, size, f, 0.97)
    tw = w                                                 # a last line of one word: narrow the box until the lines
    if lines > 1:                                          # even out at the same count (as the dark cover does)
        for k in range(1, 16):
            cand = w - 0.2 * k
            if cand < 0.6 * w or wrap_lines(title, cand - 0.6, size, f, 0.97) != lines:
                break
            tw = cand
            if len(R._wrap_last(title, cand - 0.2, size, f).split()) >= 3:
                break
    th = lines * R._pitch(size, 1.05) / 72 + 0.3
    ty = y_end - th
    t = sl.shapes.title
    edge = min((R.colx24(i) + R.CW for i in range(R.COLS) if R.colx24(i) + R.CW >= x + tw - 0.05), default=x + tw)
    t.left, t.top, t.width, t.height = Inches(x), Inches(ty), Inches(edge - x), Inches(th)
    tf = t.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.BOTTOM
    tf.margin_left = tf.margin_right = Inches(0)
    tf.text = title
    ctx.track(n, title, s.get("title_prov"))
    for p in tf.paragraphs:
        p.alignment = PP_ALIGN.LEFT
        p.line_spacing = R.Pt(R._pitch(size, 1.05))
        for r in p.runs:
            R._set_font(r, size, color, True, heading=True)
    sub = clean(s.get("subtitle"))
    ctx.track(n, sub, s.get("subtitle_prov") or s.get("title_prov"))
    for ph in list(sl.placeholders):
        if ph.placeholder_format.idx == 1:
            if sub:
                ph.left, ph.top, ph.width, ph.height = Inches(x), Inches(y_end + 0.12), Inches(edge - x), Inches(0.6)
                ph.text_frame.word_wrap = True
                ph.text_frame.vertical_anchor = MSO_ANCHOR.TOP
                ph.text_frame.margin_left = Inches(0)
                ph.text = sub
                for p in ph.text_frame.paragraphs:
                    p.alignment = PP_ALIGN.LEFT
                    for r in p.runs:
                        R._set_font(r, 16, sub_color)
            else:
                ph._element.getparent().remove(ph._element)
    return y_end + 0.12 + (0.5 if sub else 0)


def _cover_logos(sl, x, y, plate: bool = False, align_right: bool = False) -> None:
    """Client and advisor logos side by side from x (or ending at x), on a white plate when asked."""
    from . import render as R
    paths = _logo_paths()
    if not paths:
        return
    sizes = []
    for p in paths:
        try:
            sizes.append(R._logo_size(p, 0.55, 2.2))
        except Exception:                                      # noqa: BLE001
            sizes.append(None)
    items = [(p, sz) for p, sz in zip(paths, sizes) if sz]
    if not items:
        return
    total = sum(sz[0] for _, sz in items) + 0.4 * (len(items) - 1)
    x0 = x - total if align_right else x
    if plate:
        R._fill(sl, x0 - 0.2, y - 0.12, total + 0.4, 0.79, TC.BACKGROUND_1, "ov_ChromeLogoPlate")
    for k, (p, (w, h)) in enumerate(items):
        name = "client" if k == 0 and len(items) == 2 or (len(items) == 1 and not _brand().get("advisor_logo")) \
            else "advisor"
        R.logo_shape(sl, p, x0, y + (0.55 - h) / 2, h, w / max(h, 1e-6), f"ov_ChromeLogo_{name}", f"{name} logo",
                     exact_w=w)
        x0 += w + 0.4


def _cover_foot(sl, s, x, w, color, name_color):
    clean = lambda t: re.sub(r"\*\*|\^\w+", "", t or "")      # noqa: E731
    parts = [p for p in (clean(s.get("date")), _brand().get("client") or "") if p]
    if parts:
        _text(sl, x, 6.62, w, 0.3, "Date", [{"text": "  |  ".join(parts), "size": 12, "numbers": False,
                                              "color": color}], MSO_ANCHOR.MIDDLE)


def cover_designed(ctx, s, sl, n, style: str) -> None:
    """The brand-graphic covers. The title keeps the layout's title placeholder (outline view, accessibility)."""
    from . import render as R
    W, H = 13.333, 7.5
    if style == "diagonal":
        edge_top, edge_bot = 10.1, 7.4                         # the block's slanted edge, top and bottom
        _to_back(sl, _poly(sl, [(edge_top, 0), (W, 0), (W, H), (edge_bot, H)], TC.ACCENT_1, "ov_CoverBlock"))
        _to_back(sl, _poly(sl, [(edge_top - 0.55, 0), (edge_top - 0.25, 0), (edge_bot - 0.25, H),
                                (edge_bot - 0.55, H)], TC.ACCENT_3, "ov_CoverStripe"), 3)
        x, w = R.LEFT, 6.9
        _title_block(ctx, s, sl, n, x, w, 4.0, TC.TEXT_1, TC.TEXT_2)
        R._fill(sl, x, 4.0 - _est_h(s, w) - 0.2, R.span24(0, 1)[1], 0.06, TC.ACCENT_1, "CoverBar")
        _cover_logos(sl, R.LEFT, 0.55)
        _cover_foot(sl, s, x, 6.0, TC.TEXT_2, TC.TEXT_1)
    elif style == "band":
        pts_top = [(i * W / 40, 5.35 - 0.55 * math.sin(math.pi * (i / 40) * 1.15 + 0.35)) for i in range(41)]
        stripe = [(px, py - 0.32) for px, py in pts_top] + [(px, py - 0.22) for px, py in reversed(pts_top)]
        _to_back(sl, _poly(sl, stripe, TC.ACCENT_3, "ov_CoverStripe"))
        _to_back(sl, _poly(sl, pts_top + [(W, H), (0, H)], TC.ACCENT_1, "ov_CoverBlock"))
        x, w = R.LEFT, 9.2
        _title_block(ctx, s, sl, n, x, w, 3.4, TC.TEXT_1, TC.TEXT_2)
        R._fill(sl, x, 3.4 - _est_h(s, w) - 0.2, R.span24(0, 1)[1], 0.06, TC.ACCENT_1, "CoverBar")
        _cover_logos(sl, R.LEFT, 0.55)
        parts = [p for p in (re.sub(r"\*\*|\^\w+", "", s.get("date") or ""), _brand().get("client") or "") if p]
        if parts:
            _text(sl, R.LEFT, 6.55, 8.0, 0.35, "Date", [{"text": "  |  ".join(parts), "size": 13, "numbers": False,
                  "bold": True, "color": TC.BACKGROUND_1}], MSO_ANCHOR.MIDDLE)
    else:                                                      # photo: the picture, then a large colour block
        img = str(_brand().get("cover_image"))
        _picture(sl, img, 0, 0, W, H, "ov_CoverPicture")
        _to_back(sl, _poly(sl, [(0, 3.7), (9.4, 3.7), (8.6, H), (0, H)], TC.ACCENT_1, "ov_CoverBlock"), 3)
        _to_back(sl, R._fill(sl, 0, 3.58, 9.52, 0.08, TC.ACCENT_3, "ov_CoverStripe"), 4)
        x, w = R.LEFT, 7.6
        _title_block(ctx, s, sl, n, x, w, 5.7, TC.BACKGROUND_1, TC.BACKGROUND_2, (40, 36, 32, 28))
        _cover_logos(sl, W - 0.5, 0.45, plate=True, align_right=True)
        parts = [p for p in (re.sub(r"\*\*|\^\w+", "", s.get("date") or ""), _brand().get("client") or "") if p]
        if parts:
            _text(sl, R.LEFT, 6.75, 7.0, 0.3, "Date", [{"text": "  |  ".join(parts), "size": 12, "numbers": False,
                  "color": TC.BACKGROUND_2}], MSO_ANCHOR.MIDDLE)
    top_row_cover(ctx, s, sl, style)


def _est_h(s, w) -> float:
    from . import render as R
    from .common import wrap_lines
    title = re.sub(r"\*\*|\^\w+", "", s.get("title") or "")
    f = R._font("head", True)
    size = next((z for z in (44, 40, 36, 32, 28) if wrap_lines(title, w - 0.2, z, f, 0.97) <= 3), 28)
    return wrap_lines(title, w - 0.2, size, f, 0.97) * R._pitch(size, 1.05) / 72 + 0.3


def top_row_cover(ctx, s, sl, style: str) -> None:
    """Confidentiality mark and DRAFT tag on the cover too (the Beltone cover carries its DRAFT tag). On a diagonal
    cover the top right is the colour block (light ink); on a picture cover they sit at the foot of the colour block."""
    top_row(ctx, s, sl, light=style in ("photo", "diagonal"), left_at=(0.6, 7.13) if style == "photo" else None)


PICTURE_PX = 2600         # the longest side a picture is stored at: a slide is at most 1920 px wide on a screen


def _upright(path):
    """(file or bytes to embed, width, height): a phone photo turned the way it was taken (the slide ignores the photo's
    own turn mark), a huge one scaled down, and a kind PowerPoint cannot show (.webp) as PNG."""
    import io
    from PIL import Image, ImageOps
    with Image.open(path) as im:
        turned = im.getexif().get(274, 1) != 1
        if not turned and max(im.size) <= PICTURE_PX and im.format in ("JPEG", "PNG", "GIF"):
            return str(path), *im.size
        kind = "JPEG" if im.format == "JPEG" else "PNG"
        im = ImageOps.exif_transpose(im)
        im.thumbnail((PICTURE_PX, PICTURE_PX))
        out = io.BytesIO()
        im.convert("RGB" if kind == "JPEG" else "RGBA").save(out, kind, quality=88)
        out.seek(0)
        return out, *im.size


def _picture(sl, path, x, y, w, h, name, alt="Cover picture", back=True):
    """A user-supplied picture, cropped to fill the box (the owner supplied it, so the zero-image default does not
    apply to it)."""
    data, iw, ih = _upright(path)
    pic = sl.shapes.add_picture(data, Inches(x), Inches(y), Inches(w), Inches(h))
    want, have = w / h, iw / max(ih, 1)
    if have > want:                                            # too wide: crop the sides
        c = (1 - want / have) / 2
        pic.crop_left = pic.crop_right = c
    elif have < want:
        c = (1 - have / want) / 2
        pic.crop_top = pic.crop_bottom = c
    pic.name = name
    from . import render as R
    R._alt(pic, alt)
    if back:
        _to_back(sl, pic, 2)
    return pic


# ------------------------------------------------------------------ section dividers
def section_no(s, ctx) -> str:
    cur = str(s.get("current") or s.get("section_no") or "").strip()
    if cur:
        return cur
    name = str(s.get("section") or s.get("title") or "").strip().lower()
    for sec in getattr(ctx, "sections", None) or []:
        if sec["title"].strip().lower() == name:
            return str(sec["no"])
    return ""


def a_divider(ctx, s, sl, n):
    """A section divider: the numeral large in the accent colour, then the section's name; a rule, the claim the
    section proves, a faint watermark (the firm's name, else the numeral). No footer: a divider is not a content page."""
    from . import render as R
    from .common import wrap_lines
    clean = lambda t: re.sub(r"\*\*|\^\w+", "", t or "")      # noqa: E731
    title = clean(s.get("title"))
    no = section_no(s, ctx)
    num = f"{int(no):02d}" if no.isdigit() else no
    rtl = _rtl(s)
    f = R._font("head", True)
    full = f"{num}. {title}" if num else title   # (Arabic: no full stop after the numeral)
    w = 10.6
    size = next((z for z in (60, 54, 48, 44, 40, 36, 32) if wrap_lines(full, w, z, f, 0.95) <= 2), 32)
    lines = wrap_lines(full, w, size, f, 0.95)
    th = lines * R._pitch(size, 1.05) / 72 + 0.3
    ty = 3.15 - th / 2
    _to_back(sl, R._fill(sl, 0, 0, 0.32, 7.5, TC.ACCENT_1, "ov_DividerBar"))
    mark = _watermark(sl, s, num)
    t = sl.shapes.title
    tr = _col_right(R.LEFT + w)                           # on the column grid
    t.left, t.top, t.width, t.height = Inches(R.LEFT), Inches(ty), Inches(tr - R.LEFT), Inches(th)
    tf = t.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.margin_left = tf.margin_right = Inches(0)
    tf.text = ""
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.LEFT
    p.line_spacing = R.Pt(R._pitch(size, 1.05))
    if num:
        R._rich(p, num + ("  " if rtl else ". "), size, TC.ACCENT_1, True, numbers=False, heading=True)
    R._rich(p, title, size, TC.TEXT_1, True, numbers=False, heading=True)
    ctx.track(n, title, s.get("title_prov"))
    for ph in list(sl.placeholders):
        if ph.placeholder_format.idx == 1:
            ph._element.getparent().remove(ph._element)
    R._fill(sl, R.LEFT, ty + th + 0.12, 1.2, 0.06, TC.ACCENT_1, "ov_DividerRule")
    claim = next((sec.get("detail") for sec in (s.get("sections") or getattr(ctx, "sections", None) or [])
                  if str(sec.get("no")) == no and sec.get("detail")), "")
    if claim:
        _text(sl, R.LEFT, ty + th + 0.3, 9.6, 0.9, "ov_DividerClaim",
              [{"text": clean(claim), "size": 18, "numbers": False, "color": TC.TEXT_2}])
    top_row(ctx, s, sl)
    ct = conf_text(rtl)
    if ct:
        _text(sl, R.LEFT, 7.1, _col_right(R.LEFT + 5.0) - R.LEFT, 0.22, "ov_ChromeConfidentialFoot",
              [{"text": ct, "size": MARK_PT, "numbers": False, "color": TC.ACCENT_6}], MSO_ANCHOR.MIDDLE)
    return mark


def _watermark(sl, s, num: str):
    """The faint oversized word behind the page: the firm's name when the brand has one, else the numeral."""
    from . import render as R
    from .common import text_width_in
    word = str(_brand().get("firm") or "").strip() or num
    if not word:
        return None
    f = R._font("head", True)
    size = 220 if not _brand().get("firm") else 200
    while size > 60 and text_width_in(word, size, f) > 11.6:
        size -= 10
    h = min(size * 1.2 / 72, 4.2)
    box = R._box(sl, 0.6, 7.5 - h, 12.4, h, "ov_DividerWatermark", MSO_ANCHOR.BOTTOM)
    R._write(box, [{"text": word, "size": size, "bold": True, "heading": True, "numbers": False,
                    "color": TC.ACCENT_2, "align": PP_ALIGN.RIGHT}])
    _to_back(sl, box, 2)
    return box


def want_dividers(brief: str, slides_wanted: int, brand: dict | None = None) -> bool:
    """Dividers between the sections: when asked for; by default in a deck of 16 slides or more (in a short deck they
    would take a third of its pages)."""
    ask = (brand or {}).get("dividers")
    if ask is not None and ask != "":
        return bool(ask)
    if re.search(r"(?i)\b(?:no|without)\b[^.;]{0,16}\bdividers?\b", brief or ""):
        return False
    return dividers_asked(brief, brand) or slides_wanted >= 16


def dividers_asked(brief: str, brand: dict | None = None) -> bool:
    """The request or the saved look asks for section dividers in so many words."""
    return bool((brand or {}).get("dividers")) or bool(
        re.search(r"(?i)\bsection (?:dividers?|break (?:slides|pages))\b|\bdivider (?:slides|pages)\b", brief or ""))


def divider_count(plan: list) -> int:
    """How many dividers the plan's sections would add: one per section, only with three or more, at most five."""
    names = []
    if any(x.get("archetype") == "section_divider" for x in plan):      # the storyline planned its own
        return 0
    for x in plan:
        nm = str(x.get("section") or "").strip().lower()
        if nm and x.get("archetype") not in ("cover", "agenda", "section_divider", "end", "executive_summary") \
                and nm not in names:
            names.append(nm)
    return min(len(names), 5) if len(names) >= 3 else 0


def add_dividers(plan: list, limit: int = 5) -> list:
    """One divider before the first slide of each section (the sections of the plan, three or more), at most `limit`;
    built from the storyline, no model call."""
    seen: list[str] = []
    out = []
    n_div = 0
    if any(x.get("archetype") == "section_divider" for x in plan):
        return plan
    names = [str(x.get("section") or "").strip().lower() for x in plan
             if x.get("archetype") not in ("cover", "agenda", "section_divider", "end", "executive_summary")
             and str(x.get("section") or "").strip()]
    if len(dict.fromkeys(names)) < 3:
        return plan
    for x in plan:
        nm = str(x.get("section") or "").strip()
        if nm and nm.lower() not in seen and x.get("archetype") not in ("cover", "agenda", "section_divider", "end",
                                                                         "executive_summary"):
            seen.append(nm.lower())
            if n_div < limit:
                out.append({"node": f"{len(seen)}.0", "section": nm, "title": nm, "archetype": "section_divider",
                            "evidence": []})
                n_div += 1
        out.append(x)
    return out


# ------------------------------------------------------------------ the agenda's page ranges
def page_ranges(pages: list[tuple[int, str]]) -> dict[str, tuple[int, int]]:
    """{section name lowercased: (first page, last page)} from (page, section) of the deck as built."""
    out: dict[str, tuple[int, int]] = {}
    for pg, name in pages:
        k = str(name or "").strip().lower()
        if not k:
            continue
        a, b = out.get(k, (pg, pg))
        out[k] = (min(a, pg), max(b, pg))
    return out


def range_text(a: int, b: int) -> str:
    return f"{a:02d}" if a == b else f"{a:02d} - {b:02d}"


def finish_agendas(ctx) -> None:
    """Write the page range of every agenda row now that every page is known (continuation pages included)."""
    rng = page_ranges(getattr(ctx, "pages", []))
    for slot in getattr(ctx, "agenda_slots", []):
        hit = rng.get(slot["key"])
        if not hit:
            continue
        _text(slot["sl"], slot["x"], slot["y"], slot["w"], slot["h"], slot["name"],
              [{"text": range_text(*hit), "size": slot["size"], "numbers": False, "align": PP_ALIGN.RIGHT,
                "color": slot["color"]}], MSO_ANCHOR.MIDDLE)
    ctx.agenda_slots = []


def mirrored_insets(sh) -> None:
    """On a mirrored (Arabic) slide the room at the start of a line and the room at its end change places too: the words of a
    heading stood 0.12 in inside the line under them."""
    if not sh.has_text_frame:
        return
    bp = sh.text_frame._txBody.bodyPr
    left, right = bp.get("lIns"), bp.get("rIns")
    if left == right:
        return
    for k, v in (("lIns", right), ("rIns", left)):
        if v is None:
            v = "91440"                                    # what a frame that does not say keeps
        bp.set(k, v)


def mirrored_align(sh) -> None:
    """On a mirrored (Arabic) slide the text of a shape drawn here keeps hugging the edge it hugged: l <-> r."""
    if not (sh.name or "").startswith(PREFIXES) or not sh.has_text_frame:
        return
    from .common import is_rtl
    for p in sh.text_frame.paragraphs:
        if is_rtl(p.text):
            continue
        a = p.alignment
        if a == PP_ALIGN.RIGHT:
            p.alignment = PP_ALIGN.LEFT
        elif a in (None, PP_ALIGN.LEFT):
            p.alignment = PP_ALIGN.RIGHT
