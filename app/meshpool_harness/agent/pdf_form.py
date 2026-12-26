"""Filling the form fields of a PDF in place: text, tick boxes, choices. The page itself is never redrawn."""
from __future__ import annotations

from meshpool_harness.agent.word_text import even

YES = {"true", "yes", "x", "on", "1", "checked", "tick", "ticked", "\u2713", "\u2714", "\u2611", "\u2612", "نعم"}
NO = {"false", "no", "off", "0", "", "unchecked", "none", "لا"}


def key(s) -> str:
    """A field name or a label as people compare them: "Full name *:" is "full name"."""
    return even(str(s).replace("_", " "), True)[0].strip(" :*.\u200f\u061f?-")


def _states(field) -> list[str]:
    return [str(s) for s in (field.get("/_States_") or []) if str(s) != "/Off"]


def _named(fields: dict) -> str:
    out = []
    for name, f in fields.items():
        kind = {"/Btn": "tick box", "/Ch": "choice", "/Sig": "signature"}.get(str(f.get("/FT")), "")
        if kind == "tick box" and len(_states(f)) > 1:
            kind = "one of " + ", ".join(s.lstrip("/") for s in _states(f)[:8])
        out.append(f"{name}{f' ({kind})' if kind else ''}")
    return ", ".join(out[:60]) + (f" and {len(out) - 60} more" if len(out) > 60 else "")


def fill(src, target, operations: list) -> tuple[list[str], list[str]]:
    """(what was filled, what was not and why); `target` is written only when something was filled."""
    import pypdf
    from pypdf.generic import BooleanObject, NameObject
    reader = pypdf.PdfReader(str(src))
    if reader.is_encrypted and not reader.decrypt(""):
        return [], ["the PDF is locked with a password: ask the user for a copy without one"]
    fields = {k: f for k, f in (reader.get_fields() or {}).items() if f.get("/FT")}
    done, errors, new = [], [], {}
    if not fields:
        return [], ["this PDF has no form fields to fill. To change words that stand in it, use replace_text{find, replace}; for "
                    "more, make a Word copy with convert_document (to: docx) and edit that"]
    by = {}
    for name, f in fields.items():
        for label in (name, name.rsplit(".", 1)[-1], f.get("/TU"), f.get("/TM")):
            if label:
                by.setdefault(key(label), name)
    for o in operations:
        given = o.get("fields")
        if o.get("op") != "fill_form" or not isinstance(given, dict) or not given:
            errors.append(f"{str(o.get('op'))[:40]}: in a PDF replace_text{{find, replace}} and fill_form{{fields: {{name: value}}}} work. Its fields: {_named(fields)}")
            continue
        for want, value in given.items():
            name = want if want in fields else by.get(key(want))
            if not name:
                errors.append(f"no field {str(want)[:60]!r}. The form's fields: {_named(fields)}")
                continue
            f, text = fields[name], "" if value is None else str(value)
            if str(f.get("/FT")) == "/Sig":
                errors.append(f"{name} is a signature field: the user signs it themselves")
                continue
            if str(f.get("/FT")) == "/Btn":
                states = _states(f)
                pick = next((s for s in states if key(s.lstrip("/")) == key(text)), None)
                if pick is None and (value is True or text.strip().lower() in YES) and len(states) == 1:
                    pick = states[0]
                if pick is None and (value is False or text.strip().lower() in NO):
                    pick = "/Off"
                if pick is None:
                    errors.append(f"{name}: {text[:40]!r} is not one of its values ({', '.join(s.lstrip('/') for s in states) or 'yes or no'})")
                    continue
                new[name] = pick
                done.append(f"{name}: {'cleared' if pick == '/Off' else 'ticked' if len(states) < 2 else pick.lstrip('/')}")
                continue
            if str(f.get("/FT")) == "/Ch":
                opts = [(str(x[0]), str(x[1])) if isinstance(x, list) and len(x) > 1 else (str(x), str(x)) for x in (f.get("/Opt") or [])]
                hit = next((a for a, b in opts if key(text) in (key(a), key(b))), None)
                if opts and hit is None and text and not int(f.get("/Ff", 0) or 0) & (1 << 18):
                    errors.append(f"{name}: {text[:40]!r} is not one of its choices ({', '.join(b for _, b in opts[:20])})")
                    continue
                text = hit if hit is not None else text
            new[name] = text
            done.append(f"{name}: {text[:80]!r}")
    if not new:
        return [], errors
    writer = pypdf.PdfWriter(clone_from=reader)
    form = writer._root_object["/AcroForm"].get_object()
    if "/XFA" in form:                                     # Acrobat shows the XFA copy of the form, which stays empty
        del form["/XFA"]

    def draws(v) -> bool:
        try:
            v.encode("cp1252")
            return True
        except UnicodeEncodeError:
            return False
    writer.update_page_form_field_values(None, {k: v for k, v in new.items() if draws(v)}, auto_regenerate=False)
    _pick_one(writer, new)
    other = {k: v for k, v in new.items() if not draws(v)}
    if other and not _drawn(writer, other):                # Arabic and the like: drawn here in a font that has the letters,
        form[NameObject("/NeedAppearances")] = BooleanObject(True)       # else left to the program that opens the form
    elif "/NeedAppearances" in form:
        del form["/NeedAppearances"]                       # every value is drawn: nothing to redraw in a lesser font
    writer.write(str(target))
    return done, errors


def _pick_one(writer, new: dict) -> None:
    """The choice of a group of buttons is kept by the group: with it on the button alone, readers show none chosen."""
    from pypdf.generic import NameObject
    for page in writer.pages:
        for a in page.get("/Annots") or []:
            a = a.get_object()
            group = a["/Parent"].get_object() if a.get("/Parent") and not a.get("/T") else None
            if group is None or str(group.get("/FT")) != "/Btn":
                continue
            names, at = [], group
            while at is not None:
                if at.get("/T"):
                    names.insert(0, str(at["/T"]))
                at = at["/Parent"].get_object() if at.get("/Parent") else None
            pick = new.get(".".join(names))
            if pick is None:
                continue
            group[NameObject("/V")] = NameObject(pick)
            on = (a.get("/AP") or {}).get("/N") or {}
            a[NameObject("/AS")] = NameObject(pick if pick in on.get_object() else "/Off")
            if "/V" in a:
                del a["/V"]


def _picture_of(text: str, wide: float, high: float, asked: float, lines: bool, side: int, box: dict):
    """The text drawn in the field's box, as a page: in a font that has its letters, right to left where it reads so,
    made smaller until it fits. None when no font here can draw it."""
    import io

    import pypdf
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.pdfgen import canvas

    from meshpool_harness import rtl as RTL
    from meshpool_harness.agent import doc_pdf as DP
    from meshpool_harness.agent import office_mcp_server as O
    font = O._pdf_font(text)[0]
    if not all(DP._draws(font, ch) for ch in RTL.shape(text) if not ch.isspace()):
        return None
    size = asked or max(6.0, min(12.0, high * 0.62))
    while True:
        rows: list[str] = []
        for para in text.split("\n") if lines else [text.replace("\n", " ")]:
            row = ""
            for w in para.split(" "):
                more = f"{row} {w}" if row else w
                if lines and row and stringWidth(RTL.shape(more), font, size) > wide - 4:
                    rows.append(row)
                    more = w
                row = more
            rows.append(row)
        if size <= 5 or (max(stringWidth(RTL.shape(r), font, size) for r in rows) <= wide - 4 and
                         (len(rows) == 1 or len(rows) * size * 1.2 <= high - 2)):
            break
        size -= 0.5
    out = io.BytesIO()
    c = canvas.Canvas(out, pagesize=(wide, high))
    for part, stroke in (("/BG", 0), ("/BC", 1)):          # the box's own ground and edge
        v = [float(x) for x in box.get(part) or []]
        if len(v) in (1, 3, 4):
            rgb = v * 3 if len(v) == 1 else v if len(v) == 3 else [(1 - x) * (1 - v[3]) for x in v[:3]]
            (c.setStrokeColorRGB if stroke else c.setFillColorRGB)(*rgb)
            c.rect(0.5 * stroke, 0.5 * stroke, wide - stroke, high - stroke, stroke=stroke, fill=1 - stroke)
    c.setFillColorRGB(0, 0, 0)
    c.setFont(font, size)
    y = high - size - 1 if lines else (high - size) / 2 + size * 0.22
    for r in rows:
        shown = RTL.visual(r)
        if side == 1:
            c.drawCentredString(wide / 2, y, shown)
        elif side == 2 or RTL.is_rtl(text):
            c.drawRightString(wide - 2, y, shown)
        else:
            c.drawString(2, y, shown)
        y -= size * 1.2
    c.save()
    return pypdf.PdfReader(out).pages[0]


def _drawn(writer, values: dict) -> bool:
    """Set values whose letters the form's own font lacks, each with its picture; False when one could not be drawn (its
    old picture is taken out, so the program that opens the form draws it)."""
    import re

    from pypdf.generic import ArrayObject, DictionaryObject, FloatObject, NameObject, StreamObject, TextStringObject
    every = True
    for page in writer.pages:
        for a in page.get("/Annots") or []:
            a = a.get_object()
            at, names = a, []
            while at is not None:
                if at.get("/T"):
                    names.insert(0, str(at["/T"]))
                at = at["/Parent"].get_object() if at.get("/Parent") else None
            name = ".".join(names)
            if name in values:
                holder = a if a.get("/T") or not a.get("/Parent") else a["/Parent"].get_object()
                holder[NameObject("/V")] = TextStringObject(values[name])
                if "/AP" in a:
                    del a["/AP"]
                x0, y0, x1, y1 = (float(v) for v in a["/Rect"])
                wide, high = abs(x1 - x0), abs(y1 - y0)
                look = str(a.get("/DA") or holder.get("/DA") or "")
                m = re.search(r"([\d.]+)\s+Tf", look)
                try:
                    pic = _picture_of(values[name], wide, high, float(m.group(1)) if m else 0,
                                      bool(int(holder.get("/Ff", 0) or 0) & (1 << 12)), int(a.get("/Q", holder.get("/Q", 0)) or 0),
                                      a.get("/MK") or {})
                except Exception as e:  # noqa: BLE001 - the value is set; the reader draws it
                    from meshpool_harness.core.swallowed import swallowed
                    swallowed(e, "pdf_form.picture")
                    pic = None
                if pic is None:
                    every = False
                    continue
                form = StreamObject()
                form.set_data(b"/Tx BMC\nq\n" + pic.get_contents().get_data() + b"\nQ\nEMC")
                form[NameObject("/Type")], form[NameObject("/Subtype")] = NameObject("/XObject"), NameObject("/Form")
                form[NameObject("/BBox")] = ArrayObject([FloatObject(0), FloatObject(0), FloatObject(wide), FloatObject(high)])
                form[NameObject("/Resources")] = pic["/Resources"].clone(writer)
                a[NameObject("/AP")] = DictionaryObject({NameObject("/N"): writer._add_object(form)})
    return every
