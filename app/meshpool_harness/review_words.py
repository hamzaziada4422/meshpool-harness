"""What changed in a document or a deck, for review_edits: paragraphs, table cells and rows, slides, titles, notes, chart
numbers and pictures, each as one change that can go back on its own.

Both kinds hold their words in paragraphs, so they share one way of working: the pieces of the file before the reply are
matched with the pieces after it (review_ooxml.align), every difference is a Change, and a Change goes back by finding
its piece in the file as it is now and putting the old XML there. A piece that no longer reads as the agent left it is a
Conflict: somebody edited it since, and it is left alone."""
from __future__ import annotations

import copy
import hashlib

from lxml import etree

from meshpool_harness import review_marks as MK
from meshpool_harness.review_ooxml import (MC, Conflict, Package, align, canon, likeness, local, rels_name, remove, rtype,
                                           swap)

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
P14 = "http://schemas.microsoft.com/office/powerpoint/2010/main"
RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
PICTURE = {"drawing", "pict", "object"}


class Change:
    def __init__(self, where: dict, before: str = "", after: str = "", back=None, **facts):
        self.where, self.before, self.after, self.back, self.facts = where, before, after, back, facts


class Now:
    """The file as it is now, being put back: where each piece of the agent's version is in it."""

    def __init__(self, pkg: Package):
        self.pkg = pkg
        self.maps: dict = {}


# ---- words -----------------------------------------------------------------------------------------------------------------
def words(el) -> str:
    """The text of a paragraph as a reader sees it: tracked deletions, field codes and duplicate fallbacks left out."""
    out = []

    def walk(x):
        n = local(x)
        if n in ("t", "delText") or not n:
            if n == "t":
                out.append(x.text or "")
            return
        if n in ("instrText", "pPr", "rPr", "del", "moveFrom") or x.tag == f"{{{MC}}}Fallback":
            return
        if n in ("tab", "ptab"):
            out.append("\t")
        elif n in ("br", "cr"):
            out.append("\n")
        elif n == "noBreakHyphen":
            out.append("-")
        for c in x:
            walk(c)
    walk(el)
    return "".join(out).strip()


def pictures(el, pkg: Package, part: str) -> str:
    """A mark for the pictures and charts inside a piece: their content, not their ids."""
    out = []
    for x in el.iter():
        for k, v in x.attrib.items() if isinstance(x.tag, str) else ():
            if k.endswith(("}embed", "}pict", "}id")) and k.startswith("{http://schemas.openxmlformats.org/officeDocument"):
                r = pkg.rel(part, v)
                if r is not None and rtype(r) in ("image", "chart", "oleObject", "diagramData"):
                    t = pkg.target(part, r)
                    out.append(rtype(r) + hashlib.sha1(pkg.read(t)).hexdigest()[:10] if pkg.has(t) else t)
    return " ".join(out)


# ---- a run of blocks: paragraphs and tables, in a body, a cell, a header, a shape ---------------------------------------------
class Block:
    def __init__(self, el, pkg, part):
        self.el, self.part = el, part
        self.kind = "table" if local(el) == "tbl" else "p"
        self.rows = [Row(r) for r in el if local(r) == "tr"] if self.kind == "table" else []
        self.text = "\n".join(r.text for r in self.rows) if self.rows else words(el)
        self.pic = pictures(el, pkg, part) if self.kind == "p" and any(local(x) in PICTURE for x in el.iter()) else ""
        self.key = self.kind + ":" + self.text + (" [" + self.pic + "]" if self.pic else "")


class Row:
    def __init__(self, el):
        self.el = el
        self.cells = [c for c in el if local(c) == "tc"]
        self.texts = ["\n".join(t for t in (words(p) for p in c.iter() if local(p) == "p") if t) for c in self.cells]
        self.text = " | ".join(self.texts)


def blocks(box, pkg, part) -> list:
    out = []
    for x in box if box is not None else ():
        n = local(x)
        if n in ("p", "tbl"):
            out.append(Block(x, pkg, part))
        elif n in ("sdt", "sdtContent", "customXml", "ins", "moveTo", "footnote", "endnote"):
            out += blocks(x, pkg, part)
    return out


def _like(a: str, b: str) -> float:
    if a.partition(":")[0] != b.partition(":")[0]:
        return -9.0                                               # a paragraph never becomes a table
    return likeness(a.partition(":")[2], b.partition(":")[2])


def _heading(b: Block) -> bool:
    ppr = next((x for x in b.el if local(x) == "pPr"), None)
    if b.kind != "p" or not b.text or ppr is None:
        return False
    st = next((x for x in ppr if local(x) == "pStyle"), None)
    v = (st.get(f"{{{W}}}val") or "") if st is not None else ""
    return v.lower().startswith(("heading", "title")) or any(local(x) == "outlineLvl" for x in ppr)


class Flow:
    """The blocks of one place (the body, a header, one shape of a slide) before and after, and what changed."""

    def __init__(self, name, a: list, b: list, old: Package, new: Package, find, where):
        self.name, self.a, self.b, self.old, self.new = name, a, b, old, new
        self.find = find                                          # find(now) -> (box, part): where this place is in it
        self.where = where                                        # where(blocks, index, "table"|"p") -> facts
        self.steps = align([x.key for x in a], [x.key for x in b], _like)
        self.looks: list = []                                     # (j, i): same words, another look

    def here(self, now: Now) -> list:
        """The element of each of our blocks in the file as it is now (None: it is gone or reads differently)."""
        if self.name not in now.maps:
            box, part = self.find(now)
            cur = blocks(box, now.pkg, part)
            got: list = [None] * len(self.b)
            for st in align([x.key for x in self.b], [x.key for x in cur], _like):
                if st[0] == "same" or (st[0] == "changed" and self.b[st[1]].kind == "table"):
                    got[st[1]] = cur[st[2]].el
            now.maps[self.name] = (got, box, part, cur)
        return now.maps[self.name]

    def changes(self) -> list:
        out = []
        for st in self.steps:
            if st[0] == "same":
                a, b = self.a[st[1]], self.b[st[2]]
                if self._redressed(a, b):
                    self.looks.append((st[2], st[1]))
            elif st[0] == "changed":
                a, b = self.a[st[1]], self.b[st[2]]
                if b.kind == "table":
                    out += self._table(st[1], st[2])
                else:
                    pic = "picture" if a.pic != b.pic and a.text == b.text else ""
                    out.append(Change(self.where(self.b, st[2], pic), a.text, b.text, self._swap(st[2], a)))
            elif st[0] == "added":
                run = [self.b[j] for j in st[2]]
                if not any(x.text or x.pic for x in run):
                    self.looks.append((st[2], None))
                    continue
                j = next(j for j in st[2] if self.b[j].text or self.b[j].pic)
                out.append(Change(self.where(self.b, j, _what(run)), "", _join(run), self._take_out(st[2])))
            else:
                run = [self.a[i] for i in st[1]]
                if not any(x.text or x.pic for x in run):
                    self.looks.append((st[2], st[1]))
                    continue
                i = next(i for i in st[1] if self.a[i].text or self.a[i].pic)
                out.append(Change(self.where(self.a, i, _what(run)), _join(run), "", self._put_in(st[2], run)))
        return out

    def _redressed(self, a: Block, b: Block) -> bool:
        """The same words, looking otherwise: fonts and spacing, a table's borders and colours, where a link leads."""
        links = any(local(x) == "hyperlink" for x in b.el.iter())
        if not links and (_same(a.el, b.el) or canon(a.el) == canon(b.el)):
            return False
        return _runs(a.el) != _runs(b.el) or MK.dress(a.el, self.old, a.part) != MK.dress(b.el, self.new, b.part)

    def _swap(self, j, a: Block):
        def back(now):
            got, _box, part, _cur = self.here(now)
            if got[j] is None:
                raise Conflict()
            new = now.pkg.bring(self.old, a.part, a.el, part)
            MK.carry(got[j], new)
            swap(got[j], new)
            got[j] = new
            now.pkg.touch(part)
        return back

    def _take_out(self, js):
        def back(now):
            got, _box, part, _cur = self.here(now)
            if any(self.b[j].text and (got[j] is None or Block(got[j], now.pkg, part).key != self.b[j].key) for j in js):
                raise Conflict()
            for j in js:
                if got[j] is None:
                    continue
                el, box = got[j], got[j].getparent()
                if local(box) in ("tc", "txBody", "txbxContent") and sum(local(x) in ("p", "tbl") for x in box) == 1:
                    for r in [x for x in el if local(x) in ("r", "br", "fld", "hyperlink", "ins")]:
                        el.remove(r)                              # a cell and a text box always keep one paragraph
                else:
                    remove(el)
                got[j] = None
            now.pkg.touch(part)
        return back

    def _put_in(self, j, run):
        """Old blocks go back between the neighbours they had: after the piece before them, else before the next one."""
        def back(now):
            got, box, part, cur = self.here(now)
            news = [now.pkg.bring(self.old, x.part, x.el, part) for x in run]
            prev = next((got[k] for k in range(j - 1, -1, -1) if got[k] is not None), None)
            direct = j > 0 and got[j - 1] is not None
            nxt = next((got[k] for k in range(j, len(got)) if got[k] is not None), None)
            if prev is not None and (direct or nxt is None):
                for x in reversed(news):
                    prev.addnext(x)
            elif nxt is not None:
                for x in news:
                    nxt.addprevious(x)
            elif box is not None and not any(x.text for x in cur):
                at = next((k for k, x in enumerate(box) if local(x) in ("p", "tbl", "sectPr")), len(box))
                for x in reversed(news):
                    box.insert(at, x)
                for x in cur:                                     # the empty paragraph that stood for "nothing"
                    if local(box) in ("txBody", "tc") and x.el.getparent() is box:
                        box.remove(x.el)
            else:
                raise Conflict()
            now.pkg.touch(part)
        return back

    # ---- tables
    def _table(self, i, j) -> list:
        a, b = self.a[i], self.b[j]
        wide = {len(r.cells) for r in a.rows} | {len(r.cells) for r in b.rows}
        if len(wide) > 1 and {len(r.cells) for r in a.rows} != {len(r.cells) for r in b.rows}:
            return [Change(self.where(self.b, j, "table"), a.text, b.text, self._whole_table(j, a, b))]
        out, twins = [], []
        steps = align([r.text for r in a.rows], [r.text for r in b.rows], _row_like)
        for st in steps:
            if st[0] in ("same", "changed") and len(a.rows[st[1]].cells) == len(b.rows[st[2]].cells):
                twins.append((st[2], a.rows[st[1]], b.rows[st[2]]))
        if (_table_look(a.el), [_row_look(x) for _r, x, _y in twins]) != (_table_look(b.el), [_row_look(y) for _r, _x, y in twins]):
            self.looks.append((self._dress_back(j, a, b, twins), "do"))
        for r, x, y in twins:                                     # a cell with the same words, written in bold now
            for c, (p, q) in enumerate(zip(x.cells, y.cells)):
                if x.texts[c] == y.texts[c] and not _same(p, q) and [_runs(z) for z in p if local(z) == "p"] != [_runs(z) for z in q if local(z) == "p"]:
                    self.looks.append((self._cell(j, r, c, x), "do"))
        for st in steps:
            if st[0] == "same":
                continue
            w = self.where(self.b, j, "table")
            if st[0] == "changed" and len(a.rows[st[1]].cells) == len(b.rows[st[2]].cells):
                ra, rb = a.rows[st[1]], b.rows[st[2]]
                out += [Change(w | {"row": st[2] + 1, "col": c + 1}, x, y, self._cell(j, st[2], c, ra), name=_cell_name(b, st[2], c))
                        for c, (x, y) in enumerate(zip(ra.texts, rb.texts)) if x != y]
            elif st[0] == "changed":
                return [Change(self.where(self.b, j, "table"), a.text, b.text, self._whole_table(j, a, b))]
            elif st[0] == "added":
                out += [Change(w | {"row": r + 1}, "", b.rows[r].text, self._row_out(j, r)) for r in st[2]]
            else:
                out.append(Change(w | {"row": st[2] + 1}, "\n".join(a.rows[r].text for r in st[1]), "",
                                  self._rows_in(j, st[2], [a.rows[r] for r in st[1]], a.part)))
        return out

    def _dress_back(self, j, a, b, twins):
        """Borders, colours and widths of a table whose words are changes of their own."""
        def back(now):
            rows, table, part = self._rows_now(now, j)
            if _table_look(table) != _table_look(b.el) or any(rows[r] is not None and _row_look(rows[r]) != _row_look(y) for r, _x, y in twins):
                raise Conflict()
            _settings(table, a.el, ("tblPr", "tblGrid"))
            for r, x, _y in twins:
                if rows[r] is not None:
                    _settings(rows[r].el, x.el, ("trPr", "tblPrEx"))
                    for c, old in zip(rows[r].cells, x.cells):
                        _settings(c, old, ("tcPr",))
            now.pkg.touch(part)
        return back

    def _rows_now(self, now, j) -> tuple:
        got, _box, part, _cur = self.here(now)
        key = (self.name, j)
        if got[j] is None:
            raise Conflict()
        if key not in now.maps:
            cur = [Row(r) for r in got[j] if local(r) == "tr"]
            rows: list = [None] * len(self.b[j].rows)
            for st in align([r.text for r in self.b[j].rows], [r.text for r in cur], _row_like):
                if st[0] in ("same", "changed"):
                    rows[st[1]] = cur[st[2]]
            now.maps[key] = rows
        return now.maps[key], got[j], part

    def _cell(self, j, r, c, old_row: Row):
        def back(now):
            rows, _t, part = self._rows_now(now, j)
            row, want = rows[r], self.b[j].rows[r].texts[c]
            if row is None or c >= len(row.cells) or row.texts[c] != want:
                raise Conflict()
            tc, new = row.cells[c], now.pkg.bring(self.old, self.a[0].part, old_row.cells[c], part)
            MK.carry(tc, new)
            for x in [x for x in tc if local(x) != "tcPr"]:
                tc.remove(x)
            keep = [x for x in new if local(x) != "tcPr"]
            if local(tc.getparent().getparent().getparent()) == "graphicData":        # DrawingML: tcPr comes last
                for x in reversed(keep):
                    tc.insert(0, x)
            else:
                tc.extend(keep)
            row.texts[c] = old_row.texts[c]
            now.pkg.touch(part)
        return back

    def _row_out(self, j, r):
        def back(now):
            rows, _t, part = self._rows_now(now, j)
            if rows[r] is None or rows[r].text != self.b[j].rows[r].text:
                raise Conflict()
            remove(rows[r].el)
            rows[r] = None
            now.pkg.touch(part)
        return back

    def _rows_in(self, j, at, olds, src_part):
        def back(now):
            rows, table, part = self._rows_now(now, j)
            news = [now.pkg.bring(self.old, src_part, x.el, part) for x in olds]
            prev = next((rows[k].el for k in range(at - 1, -1, -1) if rows[k] is not None), None)
            nxt = next((rows[k].el for k in range(at, len(rows)) if rows[k] is not None), None)
            if prev is not None:
                for x in reversed(news):
                    prev.addnext(x)
            elif nxt is not None:
                for x in news:
                    nxt.addprevious(x)
            else:
                table.extend(news)
            now.pkg.touch(part)
        return back

    def _whole_table(self, j, a: Block, b: Block):
        def back(now):
            got, _box, part, _cur = self.here(now)
            if got[j] is None or "\n".join(Row(r).text for r in got[j] if local(r) == "tr") != b.text:
                raise Conflict()
            new = now.pkg.bring(self.old, a.part, a.el, part)
            swap(got[j], new)
            got[j] = new
            now.pkg.touch(part)
        return back

    def looks_back(self, now) -> None:
        for j, i in self.looks:
            if i == "do":
                j(now)
            elif isinstance(j, int) and isinstance(i, int):
                self._swap(j, self.a[i])(now)
            elif i is None:
                self._take_out(j)(now)
            else:
                self._put_in(j, [self.a[k] for k in i])(now)


def _cell_name(table: Block, r: int, c: int) -> str:
    """What a table calls one of its cells: the first words of its row and the heading of its column."""
    from meshpool_harness.review_moved import joined
    row, head = table.rows[r].texts, table.rows[0].texts
    if not r or not c:
        return ""
    return joined(" ".join(row[0].split()), " ".join(head[c].split()) if len(head) == len(row) else "")


def _table_look(el) -> list:
    return [canon(x, drop=("tblLook",)) for x in el if local(x) in ("tblPr", "tblGrid")]


def _row_look(r: Row) -> list:
    return [canon(x, drop=("cnfStyle",)) for x in r.el if local(x) in ("trPr", "tblPrEx") and len(x)] + \
        [[canon(x, drop=("cnfStyle",)) for x in c if local(x) == "tcPr" and len(x)] for c in r.cells]


def _settings(el, old, names) -> None:
    """The settings of a table, row or cell as another version has them; they stand before the words, or in a slide after."""
    last = names == ("tcPr",) and "drawingml" in el.tag
    for x in [x for x in el if local(x) in names]:
        el.remove(x)
    new = [copy.deepcopy(x) for x in old if local(x) in names]
    for x in new if last else reversed(new):
        el.append(x) if last else el.insert(0, x)


def _row_like(a: str, b: str) -> float:
    x, y = a.split(" | "), b.split(" | ")
    if len(x) != len(y):
        return likeness(a, b)
    return max(sum(p == q for p, q in zip(x, y)) / len(x), likeness(a, b))


def _runs(p) -> list:
    """The looks of a paragraph: its settings, and its words with theirs (neighbouring runs with the same look are one)."""
    out = [b"".join(canon(x) for x in p if local(x) == "pPr")]
    for r in p.iter():
        if local(r) not in ("r", "fld"):
            continue
        look = b"".join(canon(x) for x in r if local(x) == "rPr")
        text = words(r)
        rest = b"".join(canon(x) for x in r if local(x) in PICTURE)
        if not text and not rest:
            continue
        if len(out) > 1 and out[-1][0] == look and not rest and not out[-1][2]:
            out[-1] = (look, out[-1][1] + text, b"")
        else:
            out.append((look, text, rest))
    return out


def _what(run) -> str:
    if any(x.text for x in run if x.kind == "p"):
        return ""
    return "table" if any(x.kind == "table" for x in run) else "picture" if any(x.pic for x in run) else ""


def _join(run) -> str:
    return "\n".join(x.text for x in run if x.text)


# ---- documents ---------------------------------------------------------------------------------------------------------------
class Document:
    kind = "document"

    def __init__(self, old: bytes, new: bytes):
        self.old, self.new = Package(old), Package(new)
        self.flows, self.changes = [], []
        for part, place in self._parts():
            a, b = (blocks(self._box(p, part), p, part) if p.has(part) else [] for p in (self.old, self.new))
            if a or b:
                f = Flow(part, a, b, self.old, self.new, lambda now, part=part: (self._box(now.pkg, part) if now.pkg.has(part) else None, part),
                         lambda bs, i, what, place=place: self._where(bs, i, what, place))
                self.flows.append(f)
                self.changes += f.changes()
        self._comments()
        main = self._main(self.new)
        if MK.page(self.old.tree(self._main(self.old))) != MK.page(self.new.tree(main)):
            x, y = MK.way(self.old.tree(self._main(self.old))), MK.way(self.new.tree(main))

            def page(now):
                MK.page_back(now.pkg.tree(self._main(now.pkg)), self.old.tree(self._main(self.old)), self.new.tree(main))
                now.pkg.touch(self._main(now.pkg))
            self.changes.append(Change({"type": "setting", "what": "page", "how": "changed"} | ({"was": x, "now": y} if x != y else {}), back=page))
        self.other = self._other_parts()
        if any(f.looks for f in self.flows) or self.other:
            self.changes.append(Change({"type": "look"}, back=self._look_back))

    def _main(self, pkg) -> str:
        return (pkg.related("", "officeDocument") or ["word/document.xml"])[0]

    def _box(self, pkg, part):
        root = pkg.tree(part)
        return next((x for x in root if local(x) == "body"), None) if local(root) == "document" else root

    def _parts(self) -> list:
        out = [(self._main(self.new), "")]
        for pkg in (self.new, self.old):
            for kind in ("header", "footer"):
                out += [(p, kind) for p in pkg.related(self._main(pkg), kind)]
            for kind in ("footnotes", "endnotes"):                # only while there are the same notes: words in them
                for p in pkg.related(self._main(pkg), kind):
                    if self.old.has(p) and self.new.has(p) and len(self.old.tree(p)) == len(self.new.tree(p)):
                        out.append((p, "note"))
        return list(dict.fromkeys(out))

    @staticmethod
    def open(data: bytes) -> Now:
        return Now(Package(data))

    @staticmethod
    def finish(now) -> None:
        main = (now.pkg.related("", "officeDocument") or ["word/document.xml"])[0]
        if main in now.pkg.dirty:
            MK.tidy(now.pkg, main)

    def _comments(self) -> None:
        a, b = MK.Comments(self.old, self._main(self.old)), MK.Comments(self.new, self._main(self.new))
        if a.words == b.words:
            return
        were, are = a.about(), b.about()
        for i in sorted(a.words.keys() | b.words.keys(), key=lambda i: int(i or 0)):
            x, y = a.words.get(i, ""), b.words.get(i, "")
            if x == y and (i in a.words) == (i in b.words):
                continue
            on = " ".join((are if i in b.words else were).get(i, "").split())[:80]
            self.changes.append(Change({"type": "comment"} | ({"under": on} if on else {}), x, y, self._comment_back(i, a, b)))

    def _comment_back(self, i, a, b):
        def back(now):
            here = MK.Comments(now.pkg, self._main(now.pkg))
            if here.words.get(i) != b.words.get(i):
                raise Conflict()
            if i in a.words and i in b.words:
                new = copy.deepcopy(a.els[i])
                here.els[i].getparent().replace(here.els[i], new)
                now.pkg.touch(here.part)
            elif i in b.words:
                here.take(i)
            else:
                here.give(i, a, self._about(now, i))
        return back

    def _about(self, now, i):
        """The block the old comment i was on, in the file as it is now."""
        for f in self.flows:
            for st in f.steps:
                if st[0] in ("same", "changed") and i in MK.marked(f.a[st[1]].el):
                    here = f.here(now)[0][st[2]]
                    if here is not None:
                        return here
        raise Conflict("linked")                                  # its paragraph is gone, and comes back first

    @staticmethod
    def _where(bs, i, what, place) -> dict:
        kind = bs[i].kind
        n = sum(1 for x in bs[:i + 1] if x.kind == kind and (kind == "table" or x.text or x.pic))
        w: dict = {"type": "table" if kind == "table" else "paragraph", "n": n}
        if what == "picture":
            w["what"] = "picture"
        if place:
            w["in"] = place
        elif under := next((x.text for x in reversed(bs[:i]) if _heading(x)), ""):
            w["under"] = under[:80]
        return w

    def _other_parts(self) -> list:
        """Parts that carry looks or settings (styles, numbering, notes) and are not the same any more."""
        mine = {f.name for f in self.flows}
        out = []
        for n in self.new.names():
            if n in mine or not n.startswith("word/") or not n.endswith(".xml") or not self.old.has(n):
                continue
            if n.rpartition("/")[2] in ("settings.xml", "webSettings.xml", "fontTable.xml", "people.xml") or n.startswith("word/comments"):
                continue
            if self.old.read(n) != self.new.read(n) and canon(self.old.tree(n)) != canon(self.new.tree(n)):
                out.append(n)
        return out

    def _look_back(self, now) -> None:
        for n in self.other:
            if now.pkg.has(n) and canon(now.pkg.tree(n)) != canon(self.new.tree(n)):
                raise Conflict()
        for f in self.flows:
            f.looks_back(now)
        for n in self.other:
            now.pkg.put(n, self.old.read(n))


# ---- decks --------------------------------------------------------------------------------------------------------------------
SHAPES = ("sp", "pic", "graphicFrame", "cxnSp", "contentPart")


class Shape:
    def __init__(self, el, pkg, part):
        self.el, self.part, self.tag = el, part, local(el)
        nv = next((x for x in el.iter() if local(x) == "cNvPr"), None)
        self.id, self.name = (nv.get("id"), nv.get("name")) if nv is not None else ("", "")
        ph = next((x for x in el.iter() if local(x) == "ph"), None)
        self.ph = (ph.get("type") or "body") if ph is not None else ""
        self.box = next((x for x in el if local(x) == "txBody"), None)
        self.table = next((x for x in el.iter() if local(x) == "tbl"), None) if self.tag == "graphicFrame" else None
        chart = next((x for x in el.iter() if local(x) == "chart" and x.get(RID)), None) if self.tag == "graphicFrame" else None
        rel = pkg.rel(part, chart.get(RID)) if chart is not None else None
        self.chart = pkg.target(part, rel) if rel is not None else ""
        self.pic = pictures(el, pkg, part) if self.tag == "pic" else ""
        self.kind = "chart" if self.chart else "table" if self.table is not None else "picture" if self.pic else self.tag
        if self.table is not None:
            self.blocks = blocks([self.table], pkg, part)
        else:
            self.blocks = blocks(self.box, pkg, part)
        self.text = "\n".join(b.text for b in self.blocks if b.text) or (chart_words(pkg, self.chart) if self.chart else "")

    @property
    def place(self) -> str:
        return "title" if self.ph in ("title", "ctrTitle") else self.kind if self.kind in ("chart", "table", "picture") else ""


def _series(pkg, part) -> list:
    """[(name, what stands under each figure, the figures)] of a chart."""
    out = []
    for ser in (x for x in pkg.tree(part).iter() if local(x) == "ser") if pkg.has(part) else ():
        def of(name, ser=ser):
            box = next((x for x in ser if local(x) == name), None)
            return [(v.text or "") for v in box.iter() if local(v) == "v"] if box is not None else []
        out.append((" ".join(of("tx")), of("cat"), [_num(v) for v in of("val") or of("yVal")]))
    return out


def chart_words(pkg, part) -> str:
    """The numbers of a chart, a line for each series: "Sales: 10, 20, 30"."""
    return "\n".join(f"{name}: {', '.join(vals)}" for name, _cats, vals in _series(pkg, part))


def one_figure(old: list, new: list) -> dict:
    """The name and both sides of the only figure of a chart that changed ("Sales, 2027": 10 to 12), or nothing."""
    if [(n, c, len(v)) for n, c, v in old] != [(n, c, len(v)) for n, c, v in new]:
        return {}
    hits = [(n, c, k, x, y) for (n, c, va), (_n, _c, vb) in zip(old, new) for k, (x, y) in enumerate(zip(va, vb)) if x != y]
    if len(hits) != 1 or len(hits[0][1]) != len(old[0][2]):
        return {}
    from meshpool_harness.review_moved import joined
    n, cats, k, x, y = hits[0]
    return {"name": joined(n, cats[k]), "shown": [x, y]}


def _num(v: str) -> str:
    try:
        return f"{float(v):.15g}"
    except ValueError:
        return v


class Slide:
    def __init__(self, el, pkg, part):
        self.el, self.pkg, self.part, self.id = el, pkg, part, el.get("id")
        self.root = pkg.tree(part)
        self.shapes = [Shape(x, pkg, part) for x in self._tree().iter() if local(x) in SHAPES]
        self.notes = next(iter(pkg.related(part, "notesSlide")), "")
        self.text = "\n".join(s.text for s in self.shapes if s.text)
        self.key = self.text + " [" + " ".join(s.pic for s in self.shapes if s.pic) + "]"

    def _tree(self):
        return next(x for x in self.root.iter() if local(x) == "spTree")

    def notes_box(self):
        return notes_box(self.pkg, self.notes) if self.notes else None

    def rest(self) -> bytes:
        """The slide without its shapes: background, transition, timing."""
        def bare(el):
            out = etree.Element(el.tag, el.attrib)
            for x in el:
                if local(x) == "cSld":
                    out.append(bare(x))
                elif local(x) != "spTree":
                    out.append(copy.deepcopy(x))
            return out
        return canon(bare(self.root))


def notes_box(pkg, part):
    if not pkg.has(part):
        return None
    for sp in (x for x in pkg.tree(part).iter() if local(x) == "sp"):
        if any(local(x) == "ph" and x.get("type") == "body" for x in sp.iter()):
            return next((x for x in sp if local(x) == "txBody"), None)
    return None


def slides(pkg) -> list:
    main = (pkg.related("", "officeDocument") or ["ppt/presentation.xml"])[0]
    out = []
    for x in (x for x in pkg.tree(main).iter() if x.tag == f"{{{P}}}sldId"):
        r = pkg.rel(main, x.get(RID))
        if r is not None and pkg.has(pkg.target(main, r)):
            out.append(Slide(x, pkg, pkg.target(main, r)))
    return out


def _slide_like(a: str, b: str) -> float:
    x, y = set(a.split()), set(b.split())
    return 2 * len(x & y) / (len(x) + len(y)) if x and y else 0.0


class Deck:
    kind = "deck"

    def __init__(self, old: bytes, new: bytes):
        self.old, self.new = Package(old), Package(new)
        self.a, self.b = slides(self.old), slides(self.new)
        self.changes, self.looks, self.loose = [], [], set()
        gone, added = [], []
        for st in align([s.key for s in self.a], [s.key for s in self.b], _slide_like, 0.3):
            if st[0] in ("same", "changed"):
                self._slide(st[1], st[2])
            elif st[0] == "gone":
                gone += [(i, st[2], len(self.changes)) for i in st[1]]
            else:
                added += [(j, len(self.changes)) for j in st[2]]
        late = []                                                 # (where it belongs in the list, the change)
        for j, at in added:
            i = next((i for i, _j, _a in gone if self.a[i].key == self.b[j].key), None)
            if i is not None:
                gone = [g for g in gone if g[0] != i]
                late.append((at, Change({"type": "slide", "n": j + 1, "was": i + 1}, "", "", self._move_back(i, j), title=self._title(self.b[j]))))
                self._slide(i, j)
            else:
                late.append((at, Change({"type": "slide", "n": j + 1, "whole": True}, "", self.b[j].text, self._slide_out(j))))
        for i, j, at in gone:
            late.append((at, Change({"type": "slide", "n": i + 1, "whole": True}, self.a[i].text, "", self._slide_in(i, j))))
        for _k, (at, c) in sorted(enumerate(late), key=lambda x: (-x[1][0], -x[0])):
            self.changes.insert(at, c)
        self.other = [n for n in self.new.names() if n.startswith("ppt/") and n.endswith(".xml") and self.old.has(n)
                      and n.split("/")[1] in ("slideMasters", "slideLayouts", "theme") and self.old.read(n) != self.new.read(n)
                      and canon(self.old.tree(n)) != canon(self.new.tree(n))]
        size = [next((x for x in p.tree(self._main(p)) if local(x) == "sldSz"), None) for p in (self.old, self.new)]
        if None not in size and [size[0].get(k) for k in ("cx", "cy")] != [size[1].get(k) for k in ("cx", "cy")]:
            self.changes.append(Change({"type": "setting", "what": "size", "how": "changed"}, back=self._size_back(*size)))
        if self.loose or _sections(self.old, self._main(self.old)) != _sections(self.new, self._main(self.new)):
            self.changes.append(Change({"type": "setting", "what": "other", "how": "changed"} | ({"slides": sorted(self.loose)} if self.loose else {})))
        if self.looks or self.other:
            self.changes.append(Change({"type": "look"} | ({"slides": sorted({n for n, _ in self.looks})} if self.looks else {}),
                                       back=self._look_back))

    open = staticmethod(Document.open)

    @staticmethod
    def _title(s: Slide) -> str:
        return next((x.text for x in s.shapes if x.place == "title"), "")[:80]

    def _here(self, now) -> list:
        """Each of our slides in the deck as it is now."""
        if "slides" not in now.maps:
            cur, got = slides(now.pkg), [None] * len(self.b)
            for st in align([s.key for s in self.b], [s.key for s in cur], _slide_like, 0.3):
                if st[0] in ("same", "changed"):
                    got[st[1]] = cur[st[2]]
            left = {id(s) for s in cur} - {id(s) for s in got if s is not None}
            for j, s in enumerate(self.b):                        # a slide the person moved, found by its number in the file
                if got[j] is None:
                    got[j] = next((c for c in cur if id(c) in left and c.id == s.id), None)
            now.maps["slides"] = got
        return now.maps["slides"]

    def _shape_here(self, now, j, s: Shape):
        sl = self._here(now)[j]
        if sl is None:
            raise Conflict()
        same = [x for x in sl.shapes if x.kind == s.kind]
        hit = next((x for x in same if (x.id, x.name) == (s.id, s.name)), None) or next((x for x in same if x.text and x.text == s.text), None)
        if hit is None or hit.el.getparent() is None:
            raise Conflict()
        return hit

    def _slide(self, i, j) -> None:
        a, b = self.a[i], self.b[j]
        pairs, left = [], list(a.shapes)
        rest = []
        for test in (lambda x, y: (x.id, x.name, x.kind) == (y.id, y.name, y.kind) and (x.text == y.text or likeness(x.text, y.text) > 0.2 or bool(x.ph)),
                     lambda x, y: x.kind == y.kind and bool(x.text) and x.text == y.text,
                     lambda x, y: (x.id, x.name, x.kind) == (y.id, y.name, y.kind),
                     lambda x, y: x.kind == y.kind and x.ph == y.ph and likeness(x.text, y.text) >= 0.34):
            done = {id(y) for _x, y in pairs}
            for y in b.shapes:
                x = next((x for x in left if test(x, y)), None) if id(y) not in done else None
                if x is not None:
                    pairs.append((x, y))
                    left.remove(x)
        of = {id(y): x for x, y in pairs}
        for y in b.shapes:
            x = of.get(id(y))
            if x is None:
                rest.append((y, None))
            else:
                self._shape(j, x, y)
        w = {"type": "slide", "n": j + 1}
        for y, _ in rest:
            if y.text or y.pic:
                self.changes.append(Change(w | ({"part": y.place} if y.place else {}), "", y.text, self._shape_out(j, y)))
            else:
                self.looks.append((j + 1, self._shape_out(j, y)))
        for x in left:
            if x.text or x.pic:
                self.changes.append(Change(w | ({"part": x.place} if x.place else {}), x.text, "", self._shape_in(j, x)))
            elif not x.ph:
                self.looks.append((j + 1, self._shape_in(j, x)))
        na, nb = (blocks(s.notes_box(), s.pkg, s.notes) for s in (a, b))
        if [x.key for x in na] != [x.key for x in nb] and (b.notes or a.notes):
            if b.notes:
                self._flow(("notes", j), na, nb, w | {"part": "notes"},
                           lambda now: self._notes_here(now, j))
            else:                                                 # the notes page itself is gone
                self.changes.append(Change(w | {"part": "notes"}, "\n".join(x.text for x in na if x.text), "", self._notes_in(j, a)))
        if not _same(a.root, b.root) and a.rest() != b.rest():
            self.looks.append((j + 1, self._rest_back(j, a)))

        # what has no way back of its own is listed all the same, and goes back with the old deck (review_edits._build)
        place = {id(x): k for k, x in enumerate(a.shapes)}
        seats = [place[id(of[id(y)])] for y in b.shapes if id(y) in of]
        if seats != sorted(seats) or _groups(a) != _groups(b) or _remarks(a) != _remarks(b):
            self.loose.add(j + 1)

    def _size_back(self, old, new):
        def back(now):
            main = self._main(now.pkg)
            here = next((x for x in now.pkg.tree(main) if local(x) == "sldSz"), None)
            if here is None or canon(here) != canon(new):
                raise Conflict()
            swap(here, copy.deepcopy(old))
            now.pkg.touch(main)
        return back

    def _notes_here(self, now, j) -> tuple:
        s = self._here(now)[j]
        if s is None or not s.notes:
            raise Conflict()
        return notes_box(now.pkg, s.notes), s.notes

    def _notes_in(self, j, a: Slide):
        def back(now):
            s = self._here(now)[j]
            if s is None or s.notes:
                raise Conflict()
            part = now.pkg.bring_part(self.old, a.notes, {a.part: s.part})
            uri = next(r.get("Type") for r in self.old.rels(a.part) if rtype(r) == "notesSlide")
            now.pkg.add_rel(s.part, uri, part)
        return back

    def _flow(self, name, a, b, where, find) -> None:
        f = Flow(name, a, b, self.old, self.new, find, lambda bs, i, what: where)
        self.changes += f.changes()
        if f.looks:
            self.looks.append((where["n"], f.looks_back))

    def _shape(self, j, x: Shape, y: Shape) -> None:
        w = {"type": "slide", "n": j + 1} | ({"part": y.place} if y.place else {})
        if y.kind == "picture":
            if x.pic != y.pic:
                self.changes.append(Change(w, "", "", self._shape_swap(j, x, y)))
                return
        elif y.kind == "chart":
            if x.text != y.text:
                self.changes.append(Change(w, x.text, y.text, self._shape_swap(j, x, y),
                                           **one_figure(_series(self.old, x.chart), _series(self.new, y.chart))))
                return
            if x.chart and y.chart and self.old.has(x.chart) and self.new.has(y.chart) and canon(self.old.tree(x.chart)) != canon(self.new.tree(y.chart)):
                self.looks.append((j + 1, self._shape_swap(j, x, y)))
                return
        elif [p.key for p in x.blocks] != [p.key for p in y.blocks]:
            self._flow((j, id(y)), x.blocks, y.blocks, w, lambda now: self._box_here(now, j, y))
            if not _same(x.el, y.el) and _place(x.el) != _place(y.el):
                self.looks.append((j + 1, self._place_back(j, x, y)))
            return
        if not _same(x.el, y.el) and _frame(x.el) != _frame(y.el):
            self.looks.append((j + 1, self._shape_swap(j, x, y)))

    def _box_here(self, now, j, y: Shape) -> tuple:
        s = self._shape_here(now, j, y)
        return ([s.table] if s.table is not None else s.box), self._here(now)[j].part

    def _shape_swap(self, j, x: Shape, y: Shape):
        def back(now):
            s, sl = self._shape_here(now, j, y), self._here(now)[j]
            if s.text != y.text or s.pic != y.pic:
                raise Conflict()
            new = now.pkg.bring(self.old, x.part, x.el, sl.part)
            swap(s.el, new)
            sl.shapes[sl.shapes.index(s)] = Shape(new, now.pkg, sl.part)
            now.pkg.touch(sl.part)
        return back

    def _place_back(self, j, x: Shape, y: Shape):
        """Where the shape stands, its size and its fill; the words are changes of their own."""
        def back(now):
            s, part = self._shape_here(now, j, y), self._here(now)[j].part
            if _place(s.el) != _place(y.el):
                raise Conflict()
            for old, new in zip(_place_els(x.el), _place_els(s.el)):
                swap(new, now.pkg.bring(self.old, x.part, old, part))
            now.pkg.touch(part)
        return back

    def _shape_out(self, j, y: Shape):
        def back(now):
            s = self._shape_here(now, j, y)
            if s.text != y.text or s.pic != y.pic:
                raise Conflict()
            remove(s.el)
            now.pkg.touch(self._here(now)[j].part)
        return back

    def _shape_in(self, j, x: Shape):
        def back(now):
            sl = self._here(now)[j]
            if sl is None:
                raise Conflict()
            new = now.pkg.bring(self.old, x.part, x.el, sl.part)
            used = {n.get("id") for n in sl.root.iter() if local(n) == "cNvPr"}
            nv = next((n for n in new.iter() if local(n) == "cNvPr"), None)
            if nv is not None and nv.get("id") in used:
                nv.set("id", str(max(int(u) for u in used if (u or "").isdigit()) + 1))
            tree = sl._tree()
            ext = next((e for e in tree if local(e) == "extLst"), None)
            ext.addprevious(new) if ext is not None else tree.append(new)
            now.pkg.touch(sl.part)
        return back

    def _rest_back(self, j, a: Slide):
        def back(now):
            sl = self._here(now)[j]
            if sl is None or sl.rest() != self.b[j].rest():
                raise Conflict()
            new = now.pkg.bring(self.old, a.part, a.root, sl.part)
            swap(next(x for x in new.iter() if local(x) == "spTree"), sl._tree())
            now.pkg.trees[sl.part] = sl.root = new
            now.pkg.touch(sl.part)
        return back

    # ---- whole slides
    @staticmethod
    def _main(pkg) -> str:
        return (pkg.related("", "officeDocument") or ["ppt/presentation.xml"])[0]

    def _slide_out(self, j):
        def back(now):
            s = self._here(now)[j]
            if s is None or s.key != self.b[j].key:
                raise Conflict()
            main = self._main(now.pkg)
            for x in [x for x in now.pkg.tree(main).iter() if x.tag == f"{{{P14}}}sldId" and x.get("id") == s.id]:
                remove(x)                                         # the deck's sections name their slides too
            r = now.pkg.rel(main, s.el.get(RID))
            r.getparent().remove(r)
            remove(s.el)
            now.pkg.touch(main)
            now.pkg.touch(rels_name(main))
            if s.notes:
                now.pkg.drop(s.notes)
            now.pkg.drop(s.part)
            self._here(now)[j] = None
        return back

    def _slide_in(self, i, j):
        def back(now):
            got, main, a = self._here(now), self._main(now.pkg), self.a[i]
            lst = next((x for x in now.pkg.tree(main) if local(x) == "sldIdLst"), None)
            if lst is None:
                raise Conflict()
            part = now.pkg.bring_part(self.old, a.part)
            uri = next(r.get("Type") for r in self.old.rels(self._main(self.old)) if rtype(r) == "slide")
            used = {int(x.get("id")) for x in lst if (x.get("id") or "").isdigit()}
            sid = a.id if a.id and int(a.id) not in used else str(max(used | {255}) + 1)
            el = etree.Element(f"{{{P}}}sldId", nsmap=lst.nsmap)
            el.set("id", sid)
            el.set(RID, now.pkg.add_rel(main, uri, part))
            prev = next((got[k] for k in range(j - 1, -1, -1) if got[k] is not None), None)
            nxt = next((got[k] for k in range(j, len(got)) if got[k] is not None), None)
            just = now.maps.get(("in", j))                        # the slide before it, put back at this place a moment ago
            now.maps[("in", j)] = el
            if just is not None:
                just.addnext(el)
            elif prev is not None:
                prev.el.addnext(el)
            elif nxt is not None:
                nxt.el.addprevious(el)
            else:
                lst.append(el)
            by = prev or nxt
            for x in [x for x in now.pkg.tree(main).iter() if x.tag == f"{{{P14}}}sldId" and by is not None and x.get("id") == by.id]:
                x.addnext(etree.Element(f"{{{P14}}}sldId", id=sid))
            now.pkg.touch(main)
        return back

    def _move_back(self, i, j):
        def back(now):
            got = self._here(now)
            s = got[j]
            if s is None:
                raise Conflict()
            order = {k: self._new_of(k) for k in range(len(self.a))}
            prev = next((got[order[k]] for k in range(i - 1, -1, -1) if order[k] is not None and got[order[k]] is not None), None)
            nxt = next((got[order[k]] for k in range(i + 1, len(self.a)) if order[k] is not None and got[order[k]] is not None), None)
            if prev is not None:
                prev.el.addnext(s.el)
            elif nxt is not None:
                nxt.el.addprevious(s.el)
            else:
                raise Conflict()
            now.pkg.touch(self._main(now.pkg))
        return back

    def _new_of(self, i):
        """Where slide i of the old deck is in the new one."""
        if not hasattr(self, "_of"):
            self._of = {}
            for st in align([s.key for s in self.a], [s.key for s in self.b], _slide_like, 0.3):
                if st[0] in ("same", "changed"):
                    self._of[st[1]] = st[2]
            taken = set(self._of.values())
            for k, s in enumerate(self.a):
                if k not in self._of:
                    m = next((n for n, t in enumerate(self.b) if n not in taken and t.key == s.key), None)
                    if m is not None:
                        self._of[k] = m
                        taken.add(m)
        return self._of.get(i)

    def _look_back(self, now) -> None:
        for n in self.other:
            if now.pkg.has(n) and canon(now.pkg.tree(n)) != canon(self.new.tree(n)):
                raise Conflict()
        for _n, fn in self.looks:
            fn(now)
        for n in self.other:
            now.pkg.put(n, self.old.read(n))


def _groups(s: Slide) -> list:
    return [canon(x) for g in s._tree().iter() if local(g) == "grpSp" for x in g if local(x) == "grpSpPr"]


def _remarks(s: Slide) -> list:
    """The comments people see beside a slide."""
    return ["".join(x.itertext()).strip() for kind in ("comments", "comment") for p in s.pkg.related(s.part, kind) for x in s.pkg.tree(p)]


def _sections(pkg, main) -> list:
    return [x.get("name") for x in pkg.tree(main).iter() if x.tag == f"{{{P14}}}section"]


def _same(a, b) -> bool:
    """Written the same, letter for letter: the quick answer for the many pieces an edit does not touch."""
    return etree.tostring(a, with_tail=False) == etree.tostring(b, with_tail=False)


def _place_els(el) -> list:
    return [x for x in el if local(x) in ("spPr", "xfrm", "style")]


def _place(el) -> list:
    return [canon(x) for x in _place_els(el)]


def _frame(el) -> tuple:
    """A shape's look: everything but the words, which are compared on their own, and the ids of its links."""
    box = next((x for x in el if local(x) == "txBody"), None)
    looks = [_runs(x) if local(x) == "p" else canon(x) for x in box] if box is not None else []
    bare = copy.deepcopy(el)
    for x in bare.iter():
        for k in [k for k, v in x.attrib.items() if k.startswith(RID[:-2]) and v.startswith("rId")]:
            del x.attrib[k]
    return canon(bare, drop=("txBody",)), looks
