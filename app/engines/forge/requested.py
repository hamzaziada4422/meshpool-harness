"""Brand items the request spells out: hex colours, font names, the footer text, "confidential", stamps.

Daniel, 0.0.19: the brief asked for footer "Ridgeway Advisory | Confidential", navy #14304F, amber #E8A33D and Georgia
headings. The first pass had a page-number-only footer (none on slide 1), the default bright blue accent, Segoe UI and
a non-navy theme; only a follow-up turn fixed it. Now:

    spec = parse(request)                  # {"colors": {"primary": "14304F", "accent": "E8A33D"}, "fonts": {...},
                                           #  "footer": "Ridgeway Advisory | Confidential", ...}
    theme, brand = look(spec)              # forge theme overrides and render brand settings, applied before building
    problems = check(pptx, spec)           # the QA loop verifies them on the built file (rule P28)
    enforce(pptx, spec)                    # and fixes the file in the same job when one did not hold

Only what the request states is used; nothing is guessed from colour words alone.

"No gray text" (a rule the user set in the chat, meshpool_harness/chat_rules.py, which make_deck and office_task add
to the request as "Style rule from the user: no gray text anywhere."): the muted text colour becomes a near-black,
check() fails every run of text in a gray (P28) and enforce() recolours those runs to the text colour.
"""
from __future__ import annotations

import re
import zipfile

from meshpool_harness.numnorm import as_typed

HEX = re.compile(r"#([0-9A-Fa-f]{6})\b")
FONT_NAMES = ["Segoe UI", "Arial", "Georgia", "Calibri", "Cambria", "Helvetica Neue", "Helvetica", "Times New Roman",
              "Verdana", "Tahoma", "Garamond", "Century Gothic", "Franklin Gothic Book", "Gill Sans MT", "Gill Sans",
              "Aptos Display", "Aptos", "Trebuchet MS", "Palatino Linotype", "Palatino", "Book Antiqua", "Corbel",
              "Candara", "Constantia", "Inter", "Lato", "Roboto", "Open Sans", "Montserrat", "Source Sans Pro",
              "Merriweather", "Playfair Display", "Baskerville", "Futura", "Avenir", "Frutiger"]
_ROLE = [("accent", r"\baccents?\b|\bhighlights?\b|\bsecondary\b|\bemphasis\b|\bcallouts?\b"),
         ("background", r"\bbackgrounds?\b"),
         ("text", r"\b(?:body )?text colou?r\b|\bfont colou?r\b"),
         ("primary", r"\bprimary\b|\bmain colou?r\b|\bbrand colou?r\b|\bbase colou?r\b|\bdominant\b")]
_STAMPS = re.compile(r"(?i)^\s*(?:preliminary|draft|for discussion(?: only)?|indicative|work in progress|wip|"
                     r"(?:strictly )?confidential|not for distribution|internal|illustrative only)\s*$")


def _role(t: str) -> str | None:
    for name, rx in _ROLE:
        if re.search(rx, t or "", re.I):
            return name
    return None


def _colors(text: str) -> dict:
    out: dict = {}
    loose = []
    for m in HEX.finditer(text):
        h = m.group(1).upper()
        cut = r"[,.;\n]|\bwith\b|\band\b|\bplus\b|#[0-9A-Fa-f]{6}"
        after = re.split(cut, text[m.end():m.end() + 50], flags=re.I)[0]
        before = re.split(cut.replace(",.;", ",.;:"), text[max(0, m.start() - 70):m.start()], flags=re.I)[-1]
        head = " ".join(re.sub(r"^\W+", "", after).split()[:4])    # "#E8A33D as the accent", "#E8A33D accent"
        role = _role(head) or _role(before)
        if role and role not in out:
            out[role] = h
        elif not role:
            loose.append(h)
    for h in loose:                                      # unnamed colours: the first is the primary, then the accent
        slot = next((r for r in ("primary", "accent") if r not in out), None)
        if slot:
            out[slot] = h
    return out


def _fonts(text: str) -> dict:
    names = "|".join(re.escape(f) for f in sorted(FONT_NAMES, key=len, reverse=True))
    out: dict = {}
    pats = [
        (r"\b(" + names + r")\b(?:\s+bold)?\s+(?:for\s+(?:all\s+|the\s+)?)?(headings?|titles?|headlines?)", "major"),
        (r"\b(headings?|titles?|headlines?)\s*(?:in|:|=|set in|use|using|should be|must be|are|in the)?\s*(?:the\s+)?(" +
         names + r")\b", "major"),
        (r"\b(" + names + r")\s+(?:for\s+(?:all\s+|the\s+)?)?(body(?: text)?|text|paragraphs?)\b", "minor"),
        (r"\b(body(?: text)?|paragraphs?)\s*(?:in|:|=|set in|use|using|should be|must be|is)?\s*(?:the\s+)?(" + names +
         r")\b", "minor"),
        (r"\b(" + names + r")\s+(fonts?|typefaces?|throughout|everywhere)\b", "both"),
        (r"\b(fonts?|typefaces?)\s*(?:is|:|=|in|of|should be|must be|use|using)?\s*(?:the\s+)?(" + names + r")\b", "both"),
    ]
    canon = {f.lower(): f for f in FONT_NAMES}
    for rx, role in pats:
        for m in re.finditer(rx, text, re.I):
            g = [x for x in m.groups() if x and x.lower() in canon]
            if not g:
                continue
            face = canon[g[0].lower()]
            for k in (("major", "minor") if role == "both" else (role,)):
                out.setdefault(k, face)
    return out


def _footer(text: str) -> str | None:
    q = r"['\"\u201c\u2018]([^'\"\u201d\u2019\n]{2,90})['\"\u201d\u2019]"
    m = re.search(r"(?i)\bfooters?\b[^'\"\u201c\u2018\n]{0,70}?" + q, text) or \
        re.search(q + r"(?i:\s+(?:in|on|as|at)\s+(?:the\s+|every\s+|each\s+|all\s+)?(?:slides?'?\s+)?footers?)", text)
    if not m:
        return None
    return re.sub(r"\s+", " ", m.group(1)).strip()


def parse(text: str) -> dict:
    """What the request asks for, explicitly. Empty dict when it names none of it."""
    t = str(text or "")
    out: dict = {}
    c = _colors(t)
    if c:
        out["colors"] = c
    f = _fonts(t)
    if f:
        out["fonts"] = f
    foot = _footer(t)
    conf = bool(re.search(r"(?i)(?<!not )\bconfidential\b", t))
    if not foot and conf:
        foot = "Confidential"
    if foot:
        out["footer"] = foot
    if conf:
        out["confidential"] = True
    if re.search(r"(?i)\b(?:slide|page) numbers?\b", t):
        out["numbers"] = True
    if no_gray_asked(t):
        out["no_gray_text"] = True
    return out


_NO_GRAY = re.compile(r"(?i)\bno\s+gr[ae]y\s+text\b")


def no_gray_asked(text: str) -> bool:
    """The request says no gray text: the line make_deck adds for a chat rule, or the user's own words."""
    if _NO_GRAY.search(str(text or "")):
        return True
    try:
        from meshpool_harness.chat_rules import detect
        return "no_gray_text" in detect(text)
    except Exception:  # noqa: BLE001 - the engines also run without the app
        return False


# ------------------------------------------------------------------ gray text
GRAY_TEXT_FIX = "262626"           # the colour gray text becomes: a near-black, never a gray
_SCHEME = {"tx1": "dk1", "tx2": "dk2", "bg1": "lt1", "bg2": "lt2"}


def is_gray(hexv: str) -> bool:
    """A neutral colour that is neither near-black nor white: what a reader calls gray text. Low chroma (under 16%)
    and contrast with white between 1.25 and 12 (#383838 and lighter). Slate tones such as #334155 and #64748B count:
    set thin, they read as gray (the release report)."""
    from .brand import chroma, contrast
    h = str(hexv or "").lstrip("#").upper()
    if not re.fullmatch(r"[0-9A-F]{6}", h):
        return False
    return chroma(h) <= 0.16 and 1.25 <= contrast(h, "FFFFFF") < 12


def _apply_mods(hexv: str, el) -> str:
    """lumMod, lumOff, tint and shade on a colour element, enough to tell a gray from a black."""
    import colorsys
    from .brand import _hex, _rgb
    r, g, b = _rgb(hexv)
    h, l, s_ = colorsys.rgb_to_hls(r, g, b)
    for m in el:
        name = m.tag.rsplit("}", 1)[-1]
        try:
            v = int(m.get("val", "100000")) / 100000
        except ValueError:
            continue
        if name == "lumMod":
            l *= v
        elif name == "lumOff":
            l += v
        elif name == "tint":
            l = l + (1 - l) * (1 - v)
        elif name == "shade":
            l *= v
    return _hex(colorsys.hls_to_rgb(h, max(0.0, min(1.0, l)), s_))


def _color_of(fill, cols: dict) -> str | None:
    """The hex colour of an a:solidFill (srgbClr, schemeClr through the theme, sysClr), or None."""
    if fill is None:
        return None
    for c in fill:
        name = c.tag.rsplit("}", 1)[-1]
        if name == "srgbClr":
            return _apply_mods(c.get("val", "000000"), c)
        if name == "schemeClr":
            slot = _SCHEME.get(c.get("val"), c.get("val"))
            base = cols.get(c.get("val")) or cols.get(slot)   # a dark master swaps the slots (its colour map)
            return _apply_mods(base, c) if base else None
        if name == "sysClr":
            return _apply_mods(c.get("lastClr") or "000000", c)
    return None


def _text_fills(root):
    """(run element, its a:solidFill, its text) for every run and field whose own properties set a solid colour, then
    the paragraph's and the text box's default run colour for runs that set none."""
    q = lambda e, p: e.find(p, {"a": A})                                        # noqa: E731
    out = []
    for body in root.iter(f"{{{A}}}txBody", "{http://schemas.openxmlformats.org/presentationml/2006/main}txBody",
                          "{http://schemas.openxmlformats.org/drawingml/2006/chart}txPr",
                          "{http://schemas.openxmlformats.org/drawingml/2006/chart}rich"):
        box = q(body, "a:lstStyle/a:lvl1pPr/a:defRPr/a:solidFill")
        for p in body.iter(f"{{{A}}}p"):
            par = q(p, "a:pPr/a:defRPr/a:solidFill")
            runs = [r for r in p if r.tag in (f"{{{A}}}r", f"{{{A}}}fld")]
            for r in runs:
                own = q(r, "a:rPr/a:solidFill")
                fill = own if own is not None else par if par is not None else box
                text = "".join(t.text or "" for t in r.iter(f"{{{A}}}t"))
                if fill is not None and text.strip():
                    out.append((r, fill, text))
            if not runs and par is not None and not body.tag.endswith("}txBody"):   # chart labels: the colour
                out.append((p, par, ""))                                           # sits on defRPr alone
    return out


def gray_text(path: str) -> list[dict]:
    """Every run of text (slides and charts) set in a gray: [{"slide", "text", "color", "part"}]."""
    from lxml import etree
    cols, _ = _theme(path)
    found = []
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        order = sorted((n for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                       key=lambda n: int(re.search(r"(\d+)\.xml$", n).group(1)))
        charts = {}
        for n in order:                                           # which slide shows each chart
            rels = n.replace("slides/", "slides/_rels/") + ".rels"
            if rels in names:
                for m in re.finditer(r'Target="\.\./charts/(chart\d+\.xml)"', z.read(rels).decode("utf-8", "replace")):
                    charts.setdefault("ppt/charts/" + m.group(1), int(re.search(r"(\d+)\.xml$", n).group(1)))
        for part in order + sorted(charts):
            try:
                root = etree.fromstring(z.read(part))
            except Exception:  # noqa: BLE001
                continue
            slide = int(re.search(r"(\d+)\.xml$", part).group(1)) if part in order else charts.get(part)
            for _el, fill, text in _text_fills(root):
                hexv = _color_of(fill, cols)
                if hexv and is_gray(hexv):
                    found.append({"slide": slide, "text": text.strip()[:40], "color": hexv, "part": part})
    return found


P_ = "http://schemas.openxmlformats.org/presentationml/2006/main"


def _box(el):
    """(x0, y0, x1, y1) in EMU of a shape's own a:xfrm, or None."""
    x = el.find(f"{{{P_}}}spPr/{{{A}}}xfrm")
    if x is None:
        return None
    off, ext = x.find(f"{{{A}}}off"), x.find(f"{{{A}}}ext")
    if off is None or ext is None:
        return None
    try:
        x0, y0 = int(off.get("x", 0)), int(off.get("y", 0))
        return x0, y0, x0 + int(ext.get("cx", 0)), y0 + int(ext.get("cy", 0))
    except ValueError:
        return None


def _shape_text(el) -> str:
    return "".join(t.text or "" for t in el.iter(f"{{{A}}}t")).strip()


def _gray_fill_hits(root, cols: dict) -> list:
    """(the a:solidFill, its colour, the text it sits behind) for every gray fill behind text on one slide: a shape
    with its own text, a shape another shape's text sits on (a label box over a bar), and a table cell with text."""
    shapes = list(root.iter(f"{{{P_}}}sp"))
    texts = [(b, t) for b, t in ((_box(sh), _shape_text(sh)) for sh in shapes) if b and t]
    out = []
    for sh in shapes:
        fill = sh.find(f"{{{P_}}}spPr/{{{A}}}solidFill")
        hexv = _color_of(fill, cols)
        if not hexv or not is_gray(hexv):
            continue
        text = _shape_text(sh)
        if not text:
            b = _box(sh)
            if b:
                for (x0, y0, x1, y1), t in texts:
                    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
                    if b[0] <= cx <= b[2] and b[1] <= cy <= b[3]:
                        text = t
                        break
        if text:
            out.append((fill, hexv, text))
    for tc in root.iter(f"{{{A}}}tc"):
        fill = tc.find(f"{{{A}}}tcPr/{{{A}}}solidFill")
        hexv = _color_of(fill, cols)
        text = _shape_text(tc.find(f"{{{A}}}txBody")) if tc.find(f"{{{A}}}txBody") is not None else ""
        if hexv and text and is_gray(hexv):
            out.append((fill, hexv, text))
    return out


def gray_fills(path: str) -> list[dict]:
    """Every shape or table cell filled gray behind text: [{"slide", "text", "color"}]. Under the user's "no gray"
    rule a gray box behind a label is gray on the slide too (a live revision drew the SAM bar in the rule gray)."""
    from lxml import etree
    cols, _ = _theme(path)
    found = []
    with zipfile.ZipFile(path) as z:
        for n in sorted((n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                        key=lambda n: int(re.search(r"(\d+)\.xml$", n).group(1))):
            try:
                root = etree.fromstring(z.read(n))
            except Exception:  # noqa: BLE001
                continue
            for _f, hexv, text in _gray_fill_hits(root, cols):
                found.append({"slide": int(re.search(r"(\d+)\.xml$", n).group(1)), "text": text[:40],
                              "color": hexv})
    return found


def _accent_fill(fill, hexv: str) -> None:
    """A gray fill becomes the theme's accent: a light tint for a light gray (its dark text stays readable), the
    accent itself for a dark gray (its light text stays readable)."""
    from lxml import etree
    from .brand import contrast
    for ch in list(fill):
        fill.remove(ch)
    c = etree.SubElement(fill, f"{{{A}}}schemeClr", val="accent1")
    if contrast(hexv, "FFFFFF") < 4.5:
        etree.SubElement(c, f"{{{A}}}lumMod", val="40000")    # a 60% tint: pale, and still a colour (a 75%
        etree.SubElement(c, f"{{{A}}}lumOff", val="60000")    # tint of a blue reads as gray)


def _unfill(path: str) -> int:
    """Fill every gray shape or table cell behind text with the accent (a tint for a light gray), in place."""
    from lxml import etree
    cols, _ = _theme(path)
    n = 0
    tmp = path + ".unfill"
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if re.match(r"ppt/slides/slide\d+\.xml$", item.filename):
                try:
                    root = etree.fromstring(data)
                except Exception:  # noqa: BLE001
                    root = None
                hits = _gray_fill_hits(root, cols) if root is not None else []
                for fill, hexv, _t in hits:
                    _accent_fill(fill, hexv)
                if hits:
                    n += len(hits)
                    data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
            zout.writestr(item, data)
    import os
    os.replace(tmp, path)
    return n


def _ungray(path: str) -> int:
    """Recolour every gray run (slides and charts) to the text colour, in place. Returns how many were changed."""
    from lxml import etree
    cols, _ = _theme(path)
    n = 0
    tmp = path + ".ungray"
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if re.match(r"ppt/(?:slides/slide|charts/chart)\d+\.xml$", item.filename):
                try:
                    root = etree.fromstring(data)
                except Exception:  # noqa: BLE001
                    root = None
                hit = 0
                for _el, fill, _t in (_text_fills(root) if root is not None else []):
                    hexv = _color_of(fill, cols)
                    if hexv and is_gray(hexv):
                        for ch in list(fill):
                            fill.remove(ch)
                        etree.SubElement(fill, f"{{{A}}}srgbClr", val=GRAY_TEXT_FIX)
                        hit += 1
                if hit:
                    n += hit
                    data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
            zout.writestr(item, data)
    import os
    os.replace(tmp, path)
    return n


def allowed_stamps(text: str) -> set[str]:
    """Status stamps ("Preliminary", "Draft") the request itself uses: only those may mark a slide."""
    t = str(text or "").lower()
    words = ["preliminary", "draft", "for discussion", "indicative", "work in progress", "confidential",
             "not for distribution", "internal", "illustrative"]
    return {w for w in words if re.search(r"\b" + re.escape(w) + r"\b", t)}


def is_stamp(tag: str) -> bool:
    return bool(_STAMPS.match(str(tag or "")))


def stamp_ok(tag: str, allowed: set[str]) -> bool:
    return not is_stamp(tag) or any(a in str(tag).lower() for a in allowed)


# ------------------------------------------------------------------ the look the request asks for
def look(spec: dict) -> tuple[dict, dict]:
    """(theme overrides for template.theme_spec, brand settings for render) from a parsed request."""
    from .brand import contrast, mix
    theme: dict = {}
    c = (spec or {}).get("colors") or {}
    p, a = c.get("primary"), c.get("accent")
    if p:
        theme["dk2"] = p                                  # the brand dark: cover field, bands, callouts
        if contrast(p, "FFFFFF") >= 7:                    # dark enough for titles and text
            theme["dk1"] = p
        theme["hlink"] = p
        theme["lt2"] = mix(p, "FFFFFF", 0.93)             # panels: a whisper of the brand colour
        theme["accent4"] = mix(p, "FFFFFF", 0.45)         # a second series
    if a:
        theme["accent1"] = a                              # emphasis: numbers, the highlighted series, rules
        theme["accent3"] = a                              # the focus item in a chart
        theme["accent2"] = mix(a, "FFFFFF", 0.72)         # the pale highlight row (dark text on it)
    if c.get("text"):
        theme["dk1"] = c["text"]
    if c.get("background"):
        theme["lt1"] = c["background"]
    if (spec or {}).get("no_gray_text"):                  # the muted text colour is not a gray: a near-black
        theme["accent6"] = theme["folHlink"] = GRAY_TEXT_FIX
    f = (spec or {}).get("fonts") or {}
    if f:
        from .template import default_fonts
        FONTS = default_fonts()
        theme["fonts"] = {"major": f.get("major") or FONTS["major"], "minor": f.get("minor") or FONTS["minor"]}
    brand: dict = {}
    if (spec or {}).get("footer"):
        brand = {"footer": spec["footer"], "footer_every": True}
    return theme, brand


def merge(look_: dict, spec: dict) -> dict:
    """forge build arguments (theme, brand, template) with the request's own brand items on top. A company master is
    dropped when the request names colours or fonts, as a named palette in the request already does."""
    if not spec:
        return look_
    theme, brand = look(spec)
    out = dict(look_ or {})
    if theme:
        base = out.get("theme")
        base = base if isinstance(base, dict) else ({"palette": base} if base else {})
        fonts = theme.get("fonts")
        if fonts and isinstance(base.get("fonts"), dict):   # a profile's body font stays when only headings are named
            fonts = {"major": (spec.get("fonts") or {}).get("major") or base["fonts"].get("major") or fonts["major"],
                     "minor": (spec.get("fonts") or {}).get("minor") or base["fonts"].get("minor") or fonts["minor"]}
        out["theme"] = {**base, **theme, **({"fonts": fonts} if fonts else {})}
        if spec.get("colors") or spec.get("fonts"):     # "no gray text" alone keeps the company master (enforce
            out.pop("template", None)                   # recolours its gray text after rendering)
    out["brand"] = {**(out.get("brand") or {}), **brand, "asked": spec}
    return out


# ------------------------------------------------------------------ verify and fix the built file
A = "http://schemas.openxmlformats.org/drawingml/2006/main"


def _theme(path: str) -> tuple[dict, dict]:
    with zipfile.ZipFile(path) as z:
        name = next((n for n in z.namelist() if re.match(r"ppt/theme/theme\d+\.xml$", n)), None)
        x = z.read(name).decode("utf-8", "replace") if name else ""
        mname = next((n for n in z.namelist() if re.match(r"ppt/slideMasters/slideMaster\d+\.xml$", n)), None)
        master = z.read(mname).decode("utf-8", "replace") if mname else ""
    cols = {}
    for slot in ("dk1", "dk2", "lt1", "lt2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6"):
        m = re.search(rf"<a:{slot}>\s*<a:(?:srgbClr val|sysClr[^>]*lastClr)=\"([0-9A-Fa-f]{{6}})\"", x)
        if m:
            cols[slot] = m.group(1).upper()
    for k, v in re.findall(r'\b(bg1|tx1|bg2|tx2)="(\w+)"', (re.search(r"<p:clrMap [^>]*>", master) or [""])[0]):
        if v in cols:                                     # "bg1" is the slot the master says it is: on a dark client
            cols[k] = cols[v]                             # template it is dk1 (P33 called white on black unreadable)
    fonts = {}
    for kind in ("major", "minor"):
        m = re.search(rf"<a:{kind}Font>\s*<a:latin typeface=\"([^\"]*)\"", x)
        if m:
            fonts[kind] = m.group(1)
    return cols, fonts


def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", as_typed(str(t or ""))).strip().lower()


def check(path: str, spec: dict) -> list[dict]:
    """Failures (rule P28) for every brand item of the request the file does not carry."""
    from .common import failure as F
    if not spec:
        return []
    out = []
    try:
        from meshpool_harness.numnorm import typed_deck
        prs = typed_deck(path)
        cols, fonts = _theme(path)
    except Exception as e:  # noqa: BLE001
        return [F("P28", "brand", f"The brand the request asks for could not be checked ({type(e).__name__}).",
                  status="not_run", severity="info", fix_scope="renderer")]
    c = spec.get("colors") or {}
    want = [("dk2", c.get("primary"), "the primary colour"), ("accent1", c.get("accent"), "the accent colour")]
    for slot, hexv, what in want:
        if hexv and cols.get(slot) != hexv.upper():
            out.append(F("P28", "brand_color", f"The theme does not use {what} #{hexv.upper()} the request asks for "
                         f"(it has #{cols.get(slot, 'none')}).", fix_scope="renderer"))
    for kind, face in (spec.get("fonts") or {}).items():
        if face and _norm(fonts.get(kind)) != _norm(face):
            out.append(F("P28", "brand_font", f"{'Headings' if kind == 'major' else 'Body text'} are not in {face} as "
                         f"the request asks (the theme has {fonts.get(kind) or 'none'}).", fix_scope="renderer"))
    if spec.get("no_gray_text"):
        try:
            grays = gray_text(path)
        except Exception as e:  # noqa: BLE001 - a rule that could not run is said, never a pass
            grays = []
            out.append(F("P28", "gray_text", f"Gray text could not be checked ({type(e).__name__}).",
                         status="not_run", severity="info", fix_scope="renderer"))
        if grays:
            where = sorted({g["slide"] for g in grays if g["slide"]})
            eg = "; ".join(f"\"{g['text']}\" in #{g['color']}" for g in grays[:3] if g["text"]) or \
                f"#{grays[0]['color']}"
            out.append(F("P28", "gray_text", f"The user asked for no gray text, and {len(grays)} piece"
                         f"{'s' if len(grays) != 1 else ''} of text {'are' if len(grays) != 1 else 'is'} gray"
                         f"{' on slide' + ('s ' if len(where) > 1 else ' ') + ', '.join(map(str, where)) if where else ''}"
                         f": {eg}. Make it near-black or a strong colour.", slide=where[0] if where else None,
                         fix_scope="renderer"))
        try:
            boxes = gray_fills(path)
        except Exception:  # noqa: BLE001 - checked as far as it could be; the text check above still stands
            boxes = []
        if boxes:
            where = sorted({g["slide"] for g in boxes})
            eg = "; ".join(f"\"{g['text']}\" on #{g['color']}" for g in boxes[:3])
            out.append(F("P28", "gray_fill", f"The user asked for no gray, and {len(boxes)} shape"
                         f"{'s' if len(boxes) != 1 else ''} behind text {'are' if len(boxes) != 1 else 'is'} filled "
                         f"gray on slide{'s' if len(where) > 1 else ''} {', '.join(map(str, where))}: {eg}. Fill it "
                         "with a tint of the accent colour instead.", slide=where[0], fix_scope="renderer"))
    foot = spec.get("footer")
    if foot:
        miss = []
        for i, sl in enumerate(prs.slides, 1):
            txt = " ".join(sh.text_frame.text for sh in sl.shapes if sh.has_text_frame)
            if _norm(foot) not in _norm(txt):
                miss.append(i)
        if miss:
            out.append(F("P28", "brand_footer", f"The footer '{foot}' the request asks for is missing on slide"
                         f"{'s' if len(miss) > 1 else ''} {', '.join(map(str, miss))}.", slide=miss[0],
                         fix_scope="renderer"))
    return out


def enforce(path: str, spec: dict) -> list[str]:
    """Fix the file in place: theme colours and fonts, and the footer text on every slide that lacks it. Returns what
    was changed, in plain words."""
    from lxml import etree
    from pptx import Presentation
    from pptx.enum.dml import MSO_THEME_COLOR
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Inches, Pt
    done = []
    theme, _ = look(spec)
    prs = Presentation(path)
    if theme:
        for m in prs.slide_masters:
            part = next((r.target_part for r in m.part.rels.values() if r.reltype.endswith("/theme")), None)
            if part is None:
                continue
            x = etree.fromstring(part.blob)
            cs = x.find(f".//{{{A}}}clrScheme")
            for el in cs if cs is not None else []:
                slot = etree.QName(el).localname
                if slot in theme and isinstance(theme[slot], str):
                    for ch in list(el):
                        el.remove(ch)
                    etree.SubElement(el, f"{{{A}}}srgbClr", val=theme[slot])
            fs = x.find(f".//{{{A}}}fontScheme")
            for kind in ("major", "minor"):
                face = (theme.get("fonts") or {}).get(kind)
                lat = fs.find(f"{{{A}}}{kind}Font/{{{A}}}latin") if fs is not None else None
                if face and lat is not None:
                    lat.set("typeface", face)
            part._blob = etree.tostring(x, xml_declaration=True, encoding="UTF-8", standalone=True)
        done.append("set the theme colours and fonts the request asks for")
    foot = spec.get("footer")
    if foot:
        W, H = prs.slide_width / 914400, prs.slide_height / 914400
        added = []
        for i, sl in enumerate(prs.slides, 1):
            txt = " ".join(sh.text_frame.text for sh in sl.shapes if sh.has_text_frame)
            if _norm(foot) in _norm(txt):
                continue
            old = next((sh for sh in sl.shapes if sh.has_text_frame and sh.name == "Firm"), None)
            num = old.text_frame.text.strip() if old is not None else ""
            num = num if re.fullmatch(r"\d{1,3}", num) else (str(i) if i > 1 else "")
            if old is not None:
                old._element.getparent().remove(old._element)
            tb = sl.shapes.add_textbox(Inches(W * 0.45), Inches(H - 0.44), Inches(W * 0.55 - 0.6), Inches(0.25))
            tb.name = "Firm"
            tf = tb.text_frame
            tf.margin_left = tf.margin_right = 0
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.RIGHT
            r = p.add_run()
            r.text = f"{foot}      {num}".rstrip()
            r.font.size = Pt(10)
            r.font.color.theme_color = MSO_THEME_COLOR.TEXT_1
            if num:
                from .render import page_field
                page_field(tb)
            added.append(i)
        if added:
            done.append(f"added the footer '{foot}' to slide{'s' if len(added) > 1 else ''} "
                        f"{', '.join(map(str, added))}")
    if done:
        prs.save(path)
    if spec.get("no_gray_text"):
        try:
            k = _ungray(path)
        except Exception:  # noqa: BLE001 - the check after this still reports what is left
            k = 0
        if k:
            done.append(f"recoloured {k} piece{'s' if k != 1 else ''} of gray text to near-black")
        try:
            k = _unfill(path)
        except Exception:  # noqa: BLE001 - the check after this still reports what is left
            k = 0
        if k:
            done.append(f"filled {k} gray shape{'s' if k != 1 else ''} behind text with the accent colour")
    return done
