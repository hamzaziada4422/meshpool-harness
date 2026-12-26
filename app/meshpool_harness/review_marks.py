"""What an agent can change in a document that is not its words, for review_words: comments, the page, and how a table or a
paragraph is dressed (shading, borders, widths, link targets, tracked changes). Listed so that nothing goes, or comes
back, without the person being told."""
from __future__ import annotations

import copy

from lxml import etree

from meshpool_harness.review_ooxml import Conflict, canon, local, remove, rtype

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
ID = f"{{{W}}}id"
MARKS = ("commentRangeStart", "commentRangeEnd", "commentReference")


def _w(name) -> str:
    return f"{{{W}}}{name}"


# ---- how a block is dressed -------------------------------------------------------------------------------------------------
def dress(el, pkg, part) -> list:
    """What a paragraph or table shows beside its words and their fonts."""
    out = []
    for x in el.iter():
        n = local(x)
        if n in ("tblPr", "tblGrid", "trPr", "tcPr"):
            c = copy.deepcopy(x)
            for y in [y for y in c.iter() if local(y) in ("tblLook", "tblPrChange", "cnfStyle")]:
                if y.getparent() is not None:
                    y.getparent().remove(y)
            if len(c):
                out.append(canon(c))
        elif n in ("ins", "del", "moveFrom", "moveTo") and x.getparent() is not None and local(x.getparent()) not in ("rPr", "trPr"):
            out.append((n, "".join(t.text or "" for t in x.iter() if local(t) in ("t", "delText"))))
        elif n == "instrText":
            out.append((x.text or "").strip())
        elif n == "hyperlink":
            r = next((pkg.rel(part, v) for k, v in x.attrib.items() if k.endswith("}id")), None)
            out.append(("link", r.get("Target") if r is not None else x.get(_w("anchor"))))
        elif n == "pPr" and x.getparent() is not el:
            c = canon(x, drop=("rPr",))
            out.append(c) if len(x) else None
    return out


# ---- the page -----------------------------------------------------------------------------------------------------------------
def section(root):
    body = next((x for x in root if local(x) == "body"), None)
    return next((x for x in body if local(x) == "sectPr"), None) if body is not None else None


KEEP = ("headerReference", "footerReference", "printerSettings")


def page(root) -> list:
    s = section(root)
    return [canon(x) for x in s if isinstance(x.tag, str) and local(x) not in KEEP] if s is not None else []


def way(root) -> str:
    s = section(root)
    size = next((x for x in s if local(x) == "pgSz"), None) if s is not None else None
    if size is None:
        return "portrait"
    w, h = (int(float(size.get(_w(k)) or 0)) for k in ("w", "h"))
    return "landscape" if w > h or (w == h and size.get(_w("orient")) == "landscape") else "portrait"


def page_back(root, old, new) -> None:
    if page(root) != page(new):
        raise Conflict()
    s, was = section(root), section(old)
    if s is None or was is None:
        raise Conflict("whole")
    for x in [x for x in s if local(x) not in KEEP]:
        s.remove(x)
    refs = [x for x in s if local(x) != "printerSettings"]
    for x in reversed([x for x in was if local(x) not in KEEP]):
        if refs:
            refs[-1].addnext(copy.deepcopy(x))
        else:
            s.insert(0, copy.deepcopy(x))


# ---- comments -----------------------------------------------------------------------------------------------------------------
class Comments:
    """{id: (its words, the words it is about)} of a document."""

    def __init__(self, pkg, main: str):
        self.pkg, self.main = pkg, main
        self.part = next(iter(pkg.related(main, "comments")), "")
        self.els = {x.get(ID): x for x in pkg.tree(self.part) if local(x) == "comment"} if self.part else {}
        self.words = {i: "\n".join(t for t in ("".join(r.text or "" for r in p.iter() if local(r) == "t") for p in x.iter() if local(p) == "p") if t)
                      for i, x in self.els.items()}

    def about(self) -> dict:
        """What each comment is about: the words between its marks."""
        out: dict = {}
        live: set = set()
        for x in self.pkg.tree(self.main).iter():
            n = local(x)
            if n == "commentRangeStart":
                live.add(x.get(ID))
                out[x.get(ID)] = ""
            elif n == "commentRangeEnd":
                live.discard(x.get(ID))
            elif n == "t" and live:
                for i in live:
                    out[i] += x.text or ""
        return out

    def take(self, i) -> None:
        for x in [x for x in self.pkg.tree(self.main).iter() if local(x) in MARKS and x.get(ID) == i]:
            r = x.getparent()
            remove(r if local(x) == "commentReference" and local(r) == "r" else x)
        remove(self.els.pop(i))
        self.pkg.touch(self.main)
        self.pkg.touch(self.part)

    def give(self, i, src: "Comments", block) -> None:
        """The comment i of another version, about `block` (its words may have changed since)."""
        if not self.part:
            rel = next(r for r in src.pkg.rels(src.main) if rtype(r) == "comments")
            self.part = self.pkg.bring_part(src.pkg, src.part)
            self.pkg.add_rel(self.main, rel.get("Type"), self.part)
            root = self.pkg.tree(self.part)
            for x in list(root):
                root.remove(x)
        if i in self.els:
            raise Conflict("whole")                               # the number is another comment's now
        self.pkg.tree(self.part).append(copy.deepcopy(src.els[i]))
        self.els[i] = self.pkg.tree(self.part)[-1]
        mark(block, i)
        self.pkg.touch(self.main)
        self.pkg.touch(self.part)


def marked(el) -> set:
    return {x.get(ID) for x in el.iter() if local(x) == "commentReference"}


def mark(el, i) -> None:
    """Say that comment i is about this paragraph (or the first one in it)."""
    p = el if local(el) == "p" else next((x for x in el.iter() if local(x) == "p"), None)
    if p is None or i in marked(p):
        return
    for x in [x for x in p.iter() if local(x) in MARKS and x.get(ID) == i]:
        remove(x)
    a = etree.Element(_w("commentRangeStart"))
    a.set(ID, i)
    ppr = next((x for x in p if local(x) == "pPr"), None)
    ppr.addnext(a) if ppr is not None else p.insert(0, a)
    b = etree.SubElement(p, _w("commentRangeEnd"))
    b.set(ID, i)
    etree.SubElement(etree.SubElement(p, _w("r")), _w("commentReference")).set(ID, i)


def carry(old, new) -> None:
    """`new` takes the place of `old`: a comment that was only on `old` stays, on `new`."""
    for i in sorted(marked(old) - marked(new)):
        mark(new, i)


def tidy(pkg, main) -> None:
    """Marks of comments that are not in the file any more would make Word offer a repair."""
    part = next(iter(pkg.related(main, "comments")), "")
    ids = {x.get(ID) for x in pkg.tree(part) if local(x) == "comment"} if part else set()
    for x in [x for x in pkg.tree(main).iter() if local(x) in MARKS and x.get(ID) not in ids]:
        r = x.getparent()
        remove(r if local(x) == "commentReference" and local(r) == "r" else x)
        pkg.touch(main)


__all__ = ["Comments", "carry", "dress", "page", "page_back", "tidy", "way"]
