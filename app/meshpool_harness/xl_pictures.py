"""The pictures of a workbook: where they are, for who reads it, and which of them an edit left beside other words.

A picture lies over the cells and belongs to none. insert_rows, delete_rows and add_row move it with its row; words that are
written over move nothing. A price list with photos, written again sorted by price, had eleven of twelve photos beside
the wrong product, and nobody said so."""
from __future__ import annotations

import posixpath
import re
import zipfile

from meshpool_harness import xl_edit as XE
from meshpool_harness import xl_refs as R
from meshpool_harness.xl_cells import cell_list


def places(path) -> dict:
    """{sheet: [the cell each of its pictures begins in]}, read from the drawings alone: no sheet is opened."""
    from openpyxl.utils import get_column_letter
    from openpyxl.xml.functions import fromstring

    from meshpool_harness.xl_values import _sheet_parts
    out: dict = {}
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        if not any(n.startswith("xl/media/") for n in names):
            return out
        for sheet, part in _sheet_parts(z).items():
            folder, name = posixpath.split(part)
            rels = f"{folder}/_rels/{name}.rels"
            for target in re.findall(r'Target="([^"]*drawings/drawing[^"]*\.xml)"', z.read(rels).decode("utf-8", "replace")) if rels in names else ():
                drawing = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join(folder, target))
                for anchor in fromstring(z.read(drawing)) if drawing in names else ():
                    at = {x.tag.rpartition("}")[2]: x.text for e in anchor if e.tag.endswith("}from") for x in e}
                    if at and any(e.tag.endswith("}pic") for e in anchor.iter()):
                        out.setdefault(sheet, []).append(f"{get_column_letter(int(at['col']) + 1)}{int(at['row']) + 1}")
    return out


def line(cells: list) -> str:
    return f"[{len(cells)} picture{'' if len(cells) == 1 else 's'} over {cell_list(cells, 6)}]" if cells else ""


class Beside:
    """The words in the row of each picture before an edit, to compare with those after it."""

    def __init__(self, wb):
        self.was = [(ws, rows := XE._values_by_row(ws), [(i, rows.get(r, {})) for i in ws._images if (r := self._row(i))])
                    for ws in wb.worksheets if ws._images]

    @staticmethod
    def _row(image) -> int:
        start = getattr(image.anchor, "_from", None)
        return start.row + 1 if start is not None else 0

    def deleted(self, ws, row: int, n: int) -> None:
        """These rows are about to go: what a picture over them shows is gone as well."""
        for w, _, images in self.was:
            if w is ws:
                images[:] = [x for x in images if not row <= self._row(x[0]) < row + n]

    def others(self) -> list[str]:
        """A line for each sheet with pictures whose words went to another row, when no other words of its own (the employee, the item)
        still stand beside the picture. Words that are only new say nothing: a logo over the next invoice, names in another language."""
        def text(v):
            return isinstance(v, str) and bool(v.strip()) and not R._is_formula(v)
        out = []
        for ws, before, images in self.was:
            now, rows = XE._values_by_row(ws), []
            top, first = (min(x, default=0) for x in (before, now))
            if top < first and all(self._row(i) == top for i, _ in images) and {*filter(text, before[top].values())} & {*now[first].values()}:
                continue                                   # the title went out from under the logo and is the first line still
            old, new = ({} for _ in range(2))             # column -> text -> its rows
            for to, by_row in ((old, before), (new, now)):
                for r, cells in by_row.items():
                    for c, v in cells.items():
                        if text(v):
                            to.setdefault(c, {}).setdefault(v, []).append(r)
            for image, cells in images:
                r = self._row(image)
                one = {c: v for c, v in cells.items() if text(v) and len(old[c][v]) == 1}          # what tells this row from the others
                gone = {c: v for c, v in one.items() if now.get(r, {}).get(c) != v and not XE.reads_as_figure(v)}
                stays = any(c not in gone and not XE.reads_as_figure(v) for c, v in one.items())
                if not stays and any(v in new.get(c, {}) for c, v in gone.items()):
                    rows.append(r)
            if rows:
                n, lines = len(rows), cell_list([f"A{r}" for r in rows], 6).replace(":A", " to ").replace("A", "")
                out.append(f"{n} picture{'' if n == 1 else 's'} on {ws.title} did not move with the words: row{'' if len(set(rows)) == 1 else 's'} {lines} "
                           f"{'has' if len(set(rows)) == 1 else 'have'} other words now, so a photo may stand beside the wrong line. Words that are written over "
                           "move no picture; insert_rows, delete_rows and add_row do")
        return out
