"""Tables that read from the right. PowerPoint keeps the columns as they are and marks the table rtl="1"; LibreOffice does not
know the mark, so the app's preview and every PDF made from a person's own Arabic deck showed the first column on the left
(seen on 26 Dec 2026). A copy with the columns turned is what LibreOffice gets; the person's file is not touched."""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def marked(tbl) -> bool:
    pr = tbl.find(f"{A}tblPr")
    return pr is not None and pr.get("rtl") in ("1", "true")


def turn(tbl) -> None:
    """The columns change places, with their widths, margins and lines."""
    def swap(el, one, two):
        x, y = el.get(one), el.get(two)
        for k, v in ((one, y), (two, x)):
            if v is not None:
                el.set(k, v)
            else:
                el.attrib.pop(k, None)
    pr, grid = tbl.find(f"{A}tblPr"), tbl.find(f"{A}tblGrid")
    if grid is None:
        return
    if pr is not None:
        swap(pr, "firstCol", "lastCol")
    for c in list(grid.findall(f"{A}gridCol")):
        grid.insert(0, c)
    for tr in tbl.findall(f"{A}tr"):
        groups = []                                          # a cell over several columns keeps its covered cells after it
        for tc in tr.findall(f"{A}tc"):
            if tc.get("hMerge") in ("1", "true") and groups:
                groups[-1].append(tc)
            else:
                groups.append([tc])
        for at, tc in enumerate(c for g in reversed(groups) for c in g):
            tr.remove(tc)
            tr.insert(at, tc)
            tp = tc.find(f"{A}tcPr")
            if tp is not None:
                swap(tp, "marL", "marR")
                left, right = tp.find(f"{A}lnL"), tp.find(f"{A}lnR")
                for ln, tag in ((left, "lnR"), (right, "lnL")):
                    if ln is not None:
                        ln.tag = f"{A}{tag}"
                if right is not None and (left is not None):
                    tp.insert(0, right)                      # the format wants the left line first
                    right.addnext(left)


def for_libreoffice(src, folder) -> Path:
    """src itself, or a copy in `folder` whose marked tables have their columns turned."""
    from lxml import etree
    src = Path(src)
    if src.suffix.lower() != ".pptx":
        return src
    with zipfile.ZipFile(src) as z:
        todo = {n: z.read(n) for n in z.namelist() if re.match(r"ppt/slides/[^/]+\.xml$", n)}
        todo = {n: d for n, d in todo.items() if re.search(rb"<a:tblPr[^>]*\brtl=\"(?:1|true)\"", d)}
        if not todo:
            return src
        out = Path(folder) / src.name
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as w:
            for info in z.infolist():
                data = z.read(info.filename)
                if info.filename in todo:
                    root = etree.fromstring(data)
                    for tbl in root.iter(f"{A}tbl"):
                        if marked(tbl):
                            turn(tbl)
                            tbl.find(f"{A}tblPr").attrib.pop("rtl", None)
                    data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
                w.writestr(info, data)
    return out
