"""What a page of a PDF uses, and nothing else. A program often gives all pages one common list of pictures, fonts and forms (/Resources): whoever takes
one page out of such a file takes the pictures of all the others with it, and whoever takes one off leaves its pictures behind.

    missed = own_lists(pages, form)         # each page has a list of its own now, with what its content calls; the ones that could not be read
    forget_common(root)                     # no list stands above the pages any more

Followed: forms, in each other too, patterns, soft masks, drawn letters (Type3) and the looks of fields and notes. What is called but not there is looked
up one level further out, as the viewers do. In doubt an entry stays: a page looks as it did. Only pypdf is needed.
"""
from __future__ import annotations

import io
import re

_GAP = rb"(?:[\0\t\n\f\r ]|%[^\r\n]*)*"
_NAME = rb"/([^\0\t\n\f\r /<>\[\]()%{}]*)"
_END = rb"(?![^\0\t\n\f\r /<>\[\]()%{}])"
_CALLED = {"/XObject": rb"Do", "/ExtGState": rb"gs", "/Pattern": rb"(?:scn|SCN)", "/Shading": rb"sh"}
_CALLED = {kind: re.compile(_NAME + _GAP + by + _END) for kind, by in _CALLED.items()}      # the name stands right before the word that uses it
_NAMED = ("/Font", "/ColorSpace", "/Properties")     # a number can stand between, or the name is in a picture written into the page: any name counts


def _calls(data: bytes) -> set:
    """{(kind, name)}: what a piece of content asks its list for."""
    from pypdf.generic import NameObject
    names: dict = {}

    def name(raw: bytes) -> str:                      # as pypdf reads the same name in the list: /A#20B is "/A B"
        if raw not in names:
            names[raw] = str(NameObject.read_from_stream(io.BytesIO(b"/" + raw + b" "), None))
        return names[raw]
    got = {(kind, name(raw)) for kind, by in _CALLED.items() for raw in set(by.findall(data))}
    return got | {(kind, name(raw)) for raw in set(re.findall(_NAME, data)) for kind in _NAMED}


def _at(holder, key):
    """What stands there, not the reference to it; None for nothing."""
    from pypdf.generic import NullObject
    x = holder.get(key)
    x = x.get_object() if x is not None else None
    return None if isinstance(x, NullObject) else x


def _bytes(stream) -> bytes:
    data = stream.get_data()
    return data if isinstance(data, bytes) else data.encode("latin-1")


class _Lists:
    def __init__(self):
        self.done: dict = {}                          # id(form, pattern or font) -> what it calls and doesn't have; None: on the way, or not to be read

    def fit(self, holder, calls: set, key: str = "/Resources", above=None) -> set:
        """Leave in the holder's list only what is called, by name and through what is called; what the list doesn't have."""
        from pypdf.generic import DictionaryObject, NameObject
        res = _at(holder, key)
        res = above if res is None else res
        if not isinstance(res, DictionaryObject):
            return calls
        todo, seen, missing = list(calls), set(calls), set()
        while todo:
            kind, name = todo.pop()
            part = _at(res, kind)
            if not isinstance(part, DictionaryObject) or name not in part:
                missing.add((kind, name))
                continue
            more = self.inside(kind, part[name]) - seen
            seen |= more
            todo += more
        mine = DictionaryObject()
        for kind in res:
            part = _at(res, kind)
            if isinstance(part, DictionaryObject) and (kind in _CALLED or kind in _NAMED):
                left = [n for n in part if (kind, str(n)) in seen or n.startswith("/Default")]      # /DefaultRGB and the like work without being named
                if len(left) < len(part):
                    mine[NameObject(kind)] = DictionaryObject({NameObject(n): part.raw_get(n) for n in left})
                    continue
            mine[NameObject(kind)] = res.raw_get(kind)
        if any(mine.raw_get(kind) is not res.raw_get(kind) for kind in res):
            holder[NameObject(key)] = mine            # a new one: others may share the old one
        elif _at(holder, key) is None:
            holder[NameObject(key)] = res.indirect_reference or res
        return missing

    def inside(self, kind: str, x) -> set:
        """What a thing on the list calls in its turn and does not have itself."""
        from pypdf.generic import DictionaryObject, StreamObject
        if not isinstance(x, DictionaryObject):
            return set()
        if kind == "/XObject":
            return self.once(x, lambda: [x]) if isinstance(x, StreamObject) and x.get("/Subtype") == "/Form" else set()
        if kind == "/Font":
            drawn = _at(x, "/CharProcs") if x.get("/Subtype") == "/Type3" else None
            return self.once(x, lambda: [_at(drawn, n) for n in drawn]) if drawn else set()
        if kind == "/Pattern":
            return self.once(x, lambda: [x]) if isinstance(x, StreamObject) else self.inside("/ExtGState", _at(x, "/ExtGState"))
        out: set = set()
        if kind == "/ExtGState":
            mask, font = _at(x, "/SMask"), _at(x, "/Font")
            if isinstance(mask, DictionaryObject):
                out |= self.inside("/XObject", _at(mask, "/G"))
            if isinstance(font, list) and font:
                out |= self.inside("/Font", font[0].get_object())
        return out

    def once(self, x, contents) -> set:
        if id(x) not in self.done:
            self.done[id(x)] = None
            self.done[id(x)] = self.fit(x, _calls(b"\n".join(map(_bytes, contents()))))
        if self.done[id(x)] is None:
            raise ValueError("content that can't be followed")
        return self.done[id(x)]

    def looks(self, page) -> set:
        """What the looks of a page's fields and notes call and don't have."""
        from pypdf.generic import DictionaryObject, StreamObject
        out: set = set()
        for note in _at(page, "/Annots") or []:
            note = note.get_object()
            if isinstance(note, DictionaryObject) and _at(note, "/DA") is not None:      # the letters a field is written in
                out |= _calls(str(_at(note, "/DA")).encode("latin-1", "replace"))
            for key, which in (("/AP", ("/N", "/R", "/D")), ("/MK", ("/I", "/RI", "/IX"))) if isinstance(note, DictionaryObject) else ():
                for x in [_at(_at(note, key) or {}, k) for k in which]:
                    for one in [x] if isinstance(x, StreamObject) else [_at(x, k) for k in x or ()]:      # /N can hold one for each state
                        out |= self.once(one, lambda one=one: [one]) if isinstance(one, StreamObject) else set()
        return out


def _common(page):
    """The list that stands above the page and counts for it, as it has none."""
    at, seen = page, 0
    while at is not None and seen < 50:
        if _at(at, "/Resources") is not None:
            return _at(at, "/Resources")
        at, seen = _at(at, "/Parent"), seen + 1
    return None


def own_lists(pages, form=None) -> list:
    """Give each page, and each form, pattern, soft mask and field on it, a /Resources with only what its content calls. The pages, from 0, that can't be
    followed: those keep all they had, so nothing that is seen goes. form: the file's /AcroForm, whose common list is cut down as well."""
    from pypdf.generic import NameObject, StreamObject
    lists, missed, out = _Lists(), [], set()
    for at, page in enumerate(pages):
        above = _common(page)
        try:
            content = _at(page, "/Contents")
            parts = [x.get_object() for x in (content if isinstance(content, list) else [content]) if x is not None]
            more = lists.looks(page)
            out |= more
            lists.fit(page, _calls(b"\n".join(_bytes(x) for x in parts if isinstance(x, StreamObject))) | more, above=above)
        except Exception as e:  # noqa: BLE001 - whatever is odd about it, the page must look as it did
            from meshpool_harness.docread import swallowed
            swallowed(e, "pdf_used.own_lists")
            missed.append(at)
            if above is not None and _at(page, "/Resources") is None:
                page[NameObject("/Resources")] = above.indirect_reference or above
    if form is not None and _at(form, "/DR") is not None:
        try:
            has = _at(form, "/DR")                    # its plain letters stay, for a field that is filled in later
            fonts = {("/Font", str(n)) for n, x in (_at(has, "/Font") or {}).items() if x.get_object().get("/Subtype") != "/Type3"}
            lists.fit(form, out | fonts | _calls(str(_at(form, "/DA") or "").encode("latin-1", "replace")) | {("/ColorSpace", str(n)) for n in _at(has, "/ColorSpace") or ()}, "/DR")
        except Exception as e:  # noqa: BLE001
            from meshpool_harness.docread import swallowed
            swallowed(e, "pdf_used.own_lists")
            missed.append(-1)
    return missed


def forget_common(root) -> None:
    """Take out the lists above the pages, once each page has its own."""
    from pypdf.generic import NameObject
    todo, seen = [root["/Pages"]], set()
    while todo:
        node = todo.pop()
        if id(node) in seen or "/Kids" not in node:
            continue
        seen.add(id(node))
        node.pop(NameObject("/Resources"), None)
        todo += [kid.get_object() for kid in node["/Kids"]]
