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
        return [], ["this PDF has no form fields to fill. To change its text, make a Word copy with convert_document "
                    "(to: docx) and edit that"]
    by = {}
    for name, f in fields.items():
        for label in (name, name.rsplit(".", 1)[-1], f.get("/TU"), f.get("/TM")):
            if label:
                by.setdefault(key(label), name)
    for o in operations:
        given = o.get("fields")
        if o.get("op") != "fill_form" or not isinstance(given, dict) or not given:
            errors.append(f"{str(o.get('op'))[:40]}: in a PDF only fill_form{{fields: {{name: value}}}} works. Its fields: {_named(fields)}")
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
    other = {k: v for k, v in new.items() if not draws(v)}
    if other:                                              # Arabic and the like: the reader's own font draws it
        _by_reader(writer, other)
        form[NameObject("/NeedAppearances")] = BooleanObject(True)
    writer.write(str(target))
    return done, errors


def _by_reader(writer, values: dict) -> None:
    """Set values whose letters the form's font lacks: the drawn copy is taken out, so the PDF reader draws them."""
    from pypdf.generic import NameObject, TextStringObject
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
