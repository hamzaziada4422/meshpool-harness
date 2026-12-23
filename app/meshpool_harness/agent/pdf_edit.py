"""The steps of edit_office_file on a PDF: a word, date or number changed where it stands, a form filled in, pages
taken out. The page keeps its fonts and layout, as only the letters that differ are written anew; text is not set
again, so a longer paragraph is a job for a new PDF.

pypdf holds the pages and writes them; pdfminer reads the fonts (which byte is which letter, and how wide)."""
from __future__ import annotations

import re

from meshpool_harness import textmatch as TM
from meshpool_harness.agent.word_edit import Miss, _num, _pick, _short, _was_now

_T, _I, _V = {"type": "string"}, {"type": "integer"}, {"type": "value"}
FIELDS = {**{k: _T for k in ("op", "find", "replace")}, "occurrence": _V, "page": _V, "pages": _V, "whole_word": _V,
          "fields": {"type": "object"}}
OPS = {"replace_text": "find replace occurrence page whole_word", "fill_form": "fields", "delete_pages": "pages"}
ALIASES = {"replace": "replace_text", "find_replace": "replace_text", "edit_text": "replace_text", "fill": "fill_form",
           "set_fields": "fill_form", "fill_fields": "fill_form", "delete_page": "delete_pages", "remove_pages": "delete_pages",
           "remove_page": "delete_pages"}
_ALSO = {"find": ("old", "old_text", "search"), "replace": ("new", "new_text", "text", "with"), "pages": ("page",),
         "fields": ("values",)}


def names(o: dict) -> dict:
    o = dict(o)
    op = str(o.get("op") or "").strip()
    o["op"] = ALIASES.get(op, op)
    for want in OPS.get(o["op"], "").split():
        for other in _ALSO.get(want, ()):
            if o.get(want) is None and o.get(other) is not None:
                o[want] = o.pop(other)
    return o


class _Glyph:
    """One letter: what it reads, its code, how far it moves on (thousandths of the type size), and where it is
    written: the text operation, the string in it, and its number there."""
    __slots__ = ("ch", "code", "width", "op", "item", "font")

    def __init__(self, ch, code, width, op, item, font):
        self.ch, self.code, self.width, self.op, self.item, self.font = ch, code, width, op, item, font


class _Font:
    def __init__(self, miner):
        self.m = miner
        self.two = bool(getattr(miner, "is_multibyte", lambda: False)())
        self.seen: dict[str, bytes] = {}
        base = str(getattr(miner, "basefont", "") or getattr(miner, "fontname", "") or "")
        self.name = base
        self.subset = bool(re.match(r"[A-Z]{6}\+", base))

    def read(self, raw: bytes) -> list[tuple[str, bytes, float]]:
        out = []
        step = 2 if self.two else 1
        for i, cid in enumerate(self.m.decode(raw)):
            code = raw[i * step:(i + 1) * step]
            try:
                ch = self.m.to_unichr(cid)
            except Exception:  # noqa: BLE001 - a letter the font gives no reading for
                ch = "\ufffd"
            out.append((ch, code, self.m.char_width(cid) * 1000))
            self.seen.setdefault(ch, code)
        return out

    def write(self, text: str) -> list[tuple[str, bytes, float]] | None:
        """The codes of `text` in this font, or None when the font (or the part of it in the file) lacks a letter."""
        out = []
        for ch in text:
            code = self.seen.get(ch)
            if code is None and not self.two and not self.subset:
                for c in range(32, 256):
                    try:
                        if self.m.to_unichr(c) == ch and self.m.char_width(c) > 0:
                            code = bytes([c])
                            break
                    except Exception:  # noqa: BLE001
                        continue
            if code is None:
                return None
            out.append(self.read(code)[0])
        return out


def _miner_pages(path):
    from pdfminer.pdfdocument import PDFDocument
    from pdfminer.pdfinterp import PDFResourceManager
    from pdfminer.pdfpage import PDFPage
    from pdfminer.pdfparser import PDFParser
    f = open(path, "rb")                                        # noqa: SIM115 - closed by the caller
    doc = PDFDocument(PDFParser(f))
    return f, PDFResourceManager(), list(PDFPage.create_pages(doc))


class _Stream:
    """The text operations of one page or one form drawn on it."""
    def __init__(self, holder, writer, page: bool, fonts: dict):
        from pypdf.generic import ContentStream
        self.holder, self.page, self.fonts = holder, page, fonts
        self.cs = ContentStream(holder.get_contents() if page else holder, writer)
        self.ops = self.cs.operations
        self.glyphs: list[_Glyph] = []
        self.plan: dict = {}                                    # glyph number -> what stands there after
        font = None
        stack = []
        for n, (args, op) in enumerate(self.ops):
            if op == b"q":
                stack.append(font)
            elif op == b"Q" and stack:
                font = stack.pop()
            elif op == b"Tf" and args:
                font = fonts.get(str(args[0]).lstrip("/"))
            elif op in (b"Tj", b"TJ", b"'", b'"') and font is not None and args:
                items = args[0] if op == b"TJ" else [args[-1]]
                for i, s in enumerate(items):
                    raw = _bytes(s)
                    if raw is not None:
                        self.glyphs += [_Glyph(ch, code, w, n, i, font) for ch, code, w in font.read(raw)]


def _bytes(s) -> bytes | None:
    if isinstance(s, bytes):
        return bytes(s)
    if isinstance(s, str) and hasattr(s, "original_bytes"):
        return s.original_bytes
    return None


def _streams(path, writer) -> list[list[_Stream]]:
    """Per page: its own stream and those of the forms it draws (a letterhead, a stamp)."""
    from pdfminer.pdftypes import resolve1
    f, rsrc, pages = _miner_pages(path)
    made: dict = {}

    def fonts(res) -> dict:
        out = {}
        for name, spec in (resolve1((resolve1(res) or {}).get("Font")) or {}).items():
            key = getattr(spec, "objid", None) or id(spec)
            if key not in made:
                try:
                    made[key] = _Font(rsrc.get_font(getattr(spec, "objid", None), resolve1(spec)))
                except Exception:  # noqa: BLE001 - a font that cannot be read: its text is left alone
                    made[key] = None
            if made[key] is not None:
                out[name] = made[key]
        return out

    done: set = set()

    def forms(obj, res, up: dict, depth=0) -> list:
        out = []
        xo = resolve1((resolve1(res) or {}).get("XObject")) or {}
        try:
            theirs = obj["/Resources"]["/XObject"] if "/XObject" in obj.get("/Resources", {}) else {}
        except (KeyError, TypeError):
            return out
        for name, spec in xo.items():
            form = theirs.get("/" + name)
            form = form.get_object() if form is not None else None
            if form is None or form.get("/Subtype") != "/Form" or id(form) in done or depth > 4:
                continue
            done.add(id(form))
            r = resolve1(getattr(resolve1(spec), "attrs", {}).get("Resources")) or res
            have = fonts(r) or up
            out.append(_Stream(form, writer, False, have))
            out += forms(form, r, have, depth + 1)
        return out
    try:
        out = []
        for page, mine in zip(writer.pages, pages):
            have = fonts(mine.resources)
            out.append(([_Stream(page, writer, True, have)] if page.get_contents() is not None else [])
                       + forms(page, mine.resources, have))
        return out
    finally:
        f.close()


def _find(st: _Stream, find: str, case: bool = True) -> list[tuple[int, int]]:
    """(first glyph, end glyph) of every place that reads as `find`. A PDF often has no spaces, only gaps, so spaces
    are left out on both sides. `case` False: other capitals too, where they cannot be another word."""
    hay, at = [], []
    for i, g in enumerate(st.glyphs):
        for c in TM.canon(g.ch)[0]:
            if not c.isspace():
                hay.append(c)
                at.append(i)
    out = []
    for given in dict.fromkeys(TM.canon(x)[0].strip() for x in (find, TM.unmark(find))):
        needle, s = re.sub(r"\s", "", given), "".join(hay)
        seen = s
        if not case and len(s.lower()) == len(s):
            s, needle = s.lower(), needle.lower()
        k = s.find(needle) if needle else -1
        while k >= 0:
            letters = iter(seen[k:k + len(needle)])
            if case or TM.reads_as(given, "".join(" " if c.isspace() else next(letters) for c in given), seen[max(0, k - 6):k]):
                out.append((at[k], at[k + len(needle) - 1] + 1))
            k = s.find(needle, k + len(needle))
        if out:
            break
    return out


def _cut(st: _Stream, a: int, b: int) -> bool:
    """The place starts or ends inside a longer word or number."""
    g = st.glyphs

    def joined(x, y):
        return g[x].op == g[y].op and g[x].ch[-1:].isalnum() and g[y].ch[:1].isalnum()
    num = a > 1 and g[a - 1].op == g[a].op and g[a - 1].ch in ".," and g[a - 2].ch.isdigit() and g[a].ch.isdigit()
    num = num or b + 1 < len(g) and g[b - 1].op == g[b].op and g[b].ch in ".," and g[b + 1].ch.isdigit() and g[b - 1].ch.isdigit()
    return bool(a and joined(a - 1, a)) or bool(b < len(g) and joined(b - 1, b)) or bool(num)


def _spaced(st: _Stream, a: int, b: int, find: str) -> str:
    """The words at a..b as `find` spaces them (the glyphs alone may have no spaces)."""
    has = "".join(g.ch for g in st.glyphs[a:b])
    return has if re.search(r"\s", has) or not re.search(r"\s", find.strip()) else ""


def _standard(font: _Font) -> str:
    """The standard font nearest to one of the file's: serif or not, one width or not, bold, slanted."""
    n, flags = font.name.lower(), int(getattr(font.m, "flags", 0) or 0)
    bold = "bold" in n or "black" in n or "heavy" in n or bool(flags & (1 << 18))
    slant = "ital" in n or "obli" in n or bool(flags & (1 << 6))
    if flags & 1 or any(x in n for x in ("cour", "mono", "consol")):
        base, tilt = "Courier", "Oblique"
    elif "sans" not in n and (flags & 2 or any(x in n for x in ("times", "serif", "georgia", "cambria", "caladea", "garamond", "roman", "palatino", "book antiqua",
                                                       "century", "tinos", "gelasio", "minion", "charter"))):
        return "Times-" + (("Bold" if bold else "") + ("Italic" if slant else "") or "Roman")
    else:
        base, tilt = "Helvetica", "Oblique"
    style = ("Bold" if bold else "") + (tilt if slant else "")
    return base + ("-" + style if style else "")


def _swap(st: _Stream, a: int, b: int, new: str) -> float:
    """The glyphs a..b are to read `new`; how much wider that is, in thousandths of the type size."""
    g = st.glyphs
    font = g[a].font
    codes, other = font.write(new), None
    if codes is None:
        try:
            other = new.encode("cp1252")
        except UnicodeEncodeError:
            raise Miss(f"the file's fonts have no letters for {new[:40]!r}, so it cannot be written there; make a new "
                       "PDF with make_pdf") from None
    for i in range(a, b):                                       # what follows on a later piece of the line keeps its place
        st.plan[i] = -g[i].width if g[i].op != g[a].op else None
    st.plan[a] = ("own", b"".join(k for _c, k, _w in codes)) if codes is not None else ("other", other)
    was = sum(x.width for x in g[a:b])
    if codes is not None:
        return sum(w for _c, _k, w in codes) - was
    from reportlab.pdfbase.pdfmetrics import stringWidth
    return stringWidth(new, _standard(font), 1000) - was


def _written(st: _Stream, op: int) -> list:
    """One text operation written again with its planned changes. A letter the font lacks is set in a standard font of
    its kind, in the same place and size."""
    from pypdf.generic import ArrayObject, ByteStringObject, FloatObject, NameObject
    args, name = st.ops[op]
    mine: dict = {}
    for i, x in enumerate(st.glyphs):
        if x.op == op:
            mine.setdefault(x.item, []).append(i)
    runs: list = [[]]                                           # arrays for TJ, split where the font changes

    def add(x):
        if isinstance(x, bytes) and runs[-1] and isinstance(runs[-1][-1], bytes):
            runs[-1][-1] += x
        elif x != b"":
            runs[-1].append(x)
    for k, s in enumerate(args[0] if name == b"TJ" else [args[-1]]):
        if _bytes(s) is None:
            add(float(s))
        for i in mine.get(k, []):
            what = st.plan.get(i, st.glyphs[i].code)
            if isinstance(what, tuple) and what[0] == "other":
                runs += [what, []]
            elif what is not None:
                add(what[1] if isinstance(what, tuple) else what)
    new = []
    if name in (b"'", b'"'):                                    # both also go to the next line first
        if name == b'"':
            new += [([args[0]], b"Tw"), ([args[1]], b"Tc")]
        new.append(([], b"T*"))
    size, tag = _font_at(st, op)
    for run in runs:
        if isinstance(run, tuple):
            alias = _add_font(st, _standard(next(st.glyphs[i].font for k in mine.values() for i in k)))
            new += [([NameObject(alias), size], b"Tf"), ([ByteStringObject(run[1])], b"Tj"), ([tag, size], b"Tf")]
        elif run:
            new.append(([ArrayObject([ByteStringObject(x) if isinstance(x, bytes) else FloatObject(x) for x in run])], b"TJ"))
    return new


def _font_at(st: _Stream, op: int):
    from pypdf.generic import FloatObject, NameObject
    stack, now = [], (FloatObject(1), NameObject("/F1"))
    for args, name in st.ops[:op]:
        if name == b"q":
            stack.append(now)
        elif name == b"Q" and stack:
            now = stack.pop()
        elif name == b"Tf":
            now = (args[1], args[0])
    return now


def _add_font(st: _Stream, base: str) -> str:
    from pypdf.generic import DictionaryObject, NameObject
    res = st.holder.get("/Resources")
    res = res.get_object() if res is not None else DictionaryObject()
    if st.holder.get("/Resources") is None:
        st.holder[NameObject("/Resources")] = res
    fonts = res.get("/Font")
    fonts = fonts.get_object() if fonts is not None else DictionaryObject()
    if res.get("/Font") is None:
        res[NameObject("/Font")] = fonts
    alias = "/MP" + base.replace("-", "")
    fonts[NameObject(alias)] = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/" + base), NameObject("/Encoding"): NameObject("/WinAnsiEncoding")})
    return alias


def _save(st: _Stream, writer) -> None:
    from pypdf.generic import DecodedStreamObject, NameObject
    touched = {st.glyphs[i].op for i in st.plan}
    ops = []
    for n, one in enumerate(st.ops):
        ops += _written(st, n) if n in touched else [one]
    st.cs.operations = ops
    if st.page:
        new = DecodedStreamObject()
        new.set_data(st.cs.get_data())
        st.holder[NameObject("/Contents")] = writer._add_object(new.flate_encode())
    else:
        st.holder.set_data(st.cs.get_data())


def _replace(path, writer, o: dict) -> tuple[str, str]:
    find, new = str(o.get("find") or ""), " ".join(TM.spans(str(o.get("replace") or ""))[0].split())
    if not find.strip():
        raise Miss("give `find`: the words to look for")
    pages = _streams(path, writer)
    if not any(st.glyphs for p in pages for st in p):
        raise Miss("the pages are pictures (a scan) with no text in them to change")
    only = None if o.get("page") is None else _pick(_num(o["page"], "page"), len(pages), "page")
    hits = []
    for case in (True, False) if len(find.strip()) >= 4 else (True,):        # "due on" for "Due on"
        hits = hits or [(n, st, a, b) for n, sts in enumerate(pages) if only in (None, n) for st in sts
                        for a, b in _find(st, find, case)]
    if not hits:
        lines = [x for p in writer.pages for x in (p.extract_text() or "").splitlines() if x.strip()]
        near = TM.nearest(lines, find)
        raise Miss(f"text not found: {find[:60]!r}." + (f" The nearest line is: {near.strip()[:200]!r}" if near else ""))
    whole = [h for h in hits if not _cut(*h[1:])]
    if o.get("whole_word") in (False, "false", 0):
        whole = hits
    if not whole:
        raise Miss(f"{find[:40]!r} stands only inside longer words or numbers. Use the whole word, or whole_word=false")
    if o.get("occurrence") is not None and str(o["occurrence"]).lower() != "all":
        whole = [whole[_pick(_num(o["occurrence"], "occurrence"), len(whole), "place")]]
    wider = 0.0
    was = _short("".join(g.ch for g in whole[0][1].glyphs[whole[0][2]:whole[0][3]]))
    given = new
    for _n, st, a, b in reversed(whole):
        new = TM.recase(find, given, "".join(g.ch for g in st.glyphs[a:b]))
        old = _spaced(st, a, b, find)
        cuts = [(a, b, new)]
        if old and all(len(g.ch) == 1 for g in st.glyphs[a:b]):       # only the letters that differ
            cuts = []
            for x, y, s in TM.pieces(old, new):
                if x == y:                                      # letters put in: written with the one next to them
                    x, s = (x - 1, old[x - 1] + s) if x else (x, s)
                    y, s = (y, s) if x < y else (y + 1, s + old[y:y + 1])
                cuts.append((a + x, a + y, s))
        grew = 0.0
        for x, y, s in reversed(cuts):
            grew += _swap(st, x, y, s)
        wider = max(wider, grew)
    for sts in pages:
        for st in sts:
            if st.plan:
                _save(st, writer)
    nums = sorted({n + 1 for n, *_ in whole})
    where = f"page {nums[0]}" if len(nums) == 1 else f"pages {', '.join(map(str, nums))}"
    lent = any(isinstance(x, tuple) and x[0] == "other" for sts in pages for st in sts for x in st.plan.values())
    note = (" The file's own font lacks some of these letters, so they are in the nearest standard one." if lent else "")
    note += ("" if wider < 1500 else " The new words are wider than the old ones and a PDF may not move the rest of "
            "the line: look at the page (view_output) before you say it is done.")
    return f"replace_text {find[:30]!r}: {len(whole)} place(s) on {where}.{note}", \
        _was_now(was if was.count(" ") else find, new) + (f" ({len(whole)} places)" if len(whole) > 1 else f" on page {nums[0]}")


def _fill(reader, writer, o: dict) -> tuple[str, str]:
    from pypdf.generic import NameObject
    want = o.get("fields") or {}
    have = reader.get_fields() or {}
    if not have:
        raise Miss("the PDF has no form fields; use replace_text")
    low = {TM.canon(k)[0].strip().lower(): k for k in have}
    vals, odd = {}, []
    for k, v in want.items():
        name = low.get(TM.canon(str(k))[0].strip().lower())
        if name is None:
            odd.append(str(k))
            continue
        if have[name].get("/FT") == "/Btn":
            states = [s for s in have[name].get("/_States_", []) if s != "/Off"]
            on = v is True or str(v).strip().lower() in ("true", "yes", "on", "x", "1", "checked")
            pick = next((s for s in states if s.lstrip("/").lower() == str(v).lower()), None)
            v = NameObject(pick or (states[0] if on and states else "/Yes" if on else "/Off"))
        else:
            v = "" if v is None else str(v)
        vals[name] = v
    if odd or not vals:
        raise Miss((f"the form has no field {', '.join(map(repr, odd))}. " if odd else "give `fields`: {name: value}. ")
                   + "Its fields are: " + ", ".join(list(have)[:60]))
    for page in writer.pages:
        if "/Annots" in page:
            writer.update_page_form_field_values(page, vals, auto_regenerate=any(ord(c) > 255 for v in vals.values() for c in v))
    return f"filled {len(vals)} field(s): {', '.join(vals)}", "filled in " + ", ".join(vals)


def _delete(writer, o: dict) -> tuple[str, str]:
    n = len(writer.pages)
    gone: set = set()
    for part in re.split(r"[,\s]+", str(o.get("pages")).strip("[] ")):
        a, _, b = part.partition("-") if not part.startswith("-") else (part, "", "")
        lo = _pick(_num(a, "pages"), n, "page")
        gone |= set(range(lo, (_pick(_num(b, "pages"), n, "page") if b else lo) + 1))
    if len(gone) >= n:
        raise Miss("those are all its pages")
    for i in sorted(gone, reverse=True):
        writer.remove_page(i)
    what = ", ".join(str(i + 1) for i in sorted(gone))
    return f"took out page(s) {what}; {n - len(gone)} left", f"took out page {what}"


def run(path, ops: list, part) -> tuple[list, list, list]:
    """Do the steps on a copy at `part`: (what was done, what was not, the changes in words for the person)."""
    from pypdf import PdfReader, PdfWriter
    done, errors, said = [], [], []
    src = str(path)
    for o in ops:
        try:
            if o["op"] not in OPS:
                raise Miss(f"unknown op {o['op']!r} ({', '.join(OPS)})")
            reader = PdfReader(src)
            if reader.is_encrypted and not reader.decrypt(""):
                raise Miss("the PDF needs a password to be changed")
            writer = PdfWriter(clone_from=reader)
            did, now = (_replace(src, writer, o) if o["op"] == "replace_text" else
                        _fill(reader, writer, o) if o["op"] == "fill_form" else _delete(writer, o))
            tmp = part.with_name(part.name + ".next")
            with open(tmp, "wb") as f:
                writer.write(f)
            tmp.replace(part)                                   # the next step reads what this one wrote
            src = str(part)
            done.append(did)
            said.append(now)
        except Miss as e:
            errors.append(f"{o['op']} not run: {e}")
    return done, errors, said
