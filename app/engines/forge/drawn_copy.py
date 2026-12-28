"""What LibreOffice draws wrongly in a file that is right is put right in a copy, and the copy is drawn. The file on the
person's disk is only read. Two things so far:

- A table that reads from the right (rtl_table.py).
- A bar under zero. A chart that does not say what becomes of negative values, or asks for another fill for them, is drawn by
  LibreOffice 26.2 and 26.8 with the bar standing up: a loss of 640 as a profit of 640. Charts made by scripts often do not
  say it. The app's own say it from the start (axis_ids.py own_side).
"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

from .axis_ids import own_side
from .rtl_table import A, marked, turn

PICTURES = ("pdf", "png", "jpg", "jpeg", "svg", "webp", "gif")
_SUFFIXES = (".pptx", ".pptm", ".ppsx", ".potx", ".xlsx", ".xlsm", ".xltx", ".docx", ".docm", ".dotx")
_RTL = re.compile(rb"<a:tblPr[^>]*\brtl=\"(?:1|true)\"")
_BARS = re.compile(rb"<(?:\w+:)?bar(?:3D)?Chart\b")
_FIGURE = re.compile(rb"<(?:\w+:)?v>")                          # openpyxl writes the format without a prefix
_UNDER_ZERO = re.compile(rb"<(?:\w+:)?v>\s*-")


def _tables(root) -> None:
    for tbl in root.iter(f"{A}tbl"):
        if marked(tbl):
            turn(tbl)
            tbl.find(f"{A}tblPr").attrib.pop("rtl", None)


def _repair(name: str, data: bytes):
    """What to do to this part of the file, or None."""
    if re.match(r"ppt/slides/[^/]+\.xml$", name) and _RTL.search(data):
        return _tables
    # a chart without kept figures reads them from the sheet: nobody knows here whether one is under zero
    if re.match(r"(?:ppt|xl|word)/charts/[^/]+\.xml$", name) and _BARS.search(data) and (_UNDER_ZERO.search(data) or not _FIGURE.search(data)):
        return lambda root: own_side(root, always=True)
    return None


def readable(src) -> bool:
    return Path(src).suffix.lower() in _SUFFIXES and zipfile.is_zipfile(src)


def for_libreoffice(src, folder) -> Path:
    """src itself, or a copy of the same name in `folder` that LibreOffice draws with the figures on their right side."""
    from lxml import etree
    src = Path(src)
    if not readable(src):
        return src
    with zipfile.ZipFile(src) as z:
        parts = [n for n in z.namelist() if re.match(r"ppt/slides/[^/]+\.xml$|(?:ppt|xl|word)/charts/[^/]+\.xml$", n)]
        new = {}
        for n in parts:
            data = z.read(n)
            if repair := _repair(n, data):
                root = etree.fromstring(data)
                was = etree.tostring(root)
                repair(root)
                if etree.tostring(root) != was:
                    new[n] = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
        if not new:
            return src
        out = Path(folder) / src.name
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as w:
            for info in z.infolist():
                w.writestr(info, new[info.filename] if info.filename in new else z.read(info.filename))
    return out


def drawn(src, folder) -> Path:
    """for_libreoffice(), and the file itself when it cannot be read here: that is LibreOffice's to judge."""
    try:
        return for_libreoffice(src, folder)
    except Exception:  # noqa: BLE001 - a file damaged in any way
        return Path(src)
