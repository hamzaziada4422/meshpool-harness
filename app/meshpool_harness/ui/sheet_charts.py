"""The charts of a workbook as pictures for the viewer.

The viewer shows a sheet's rows and columns. A budget "with a chart" therefore opened with no chart in it, and its reader took it
for missing (24 December 2026). The charts are drawn by LibreOffice from a copy that holds each one on a page of its own; the
file itself is only read.
"""
from __future__ import annotations

import io
import re
import tempfile
import threading
import zipfile
from pathlib import Path

MAX_CHARTS = 12
_LOCK = threading.Lock()


def on_sheets(path) -> dict[str, list[int]]:
    """{sheet name: numbers of its charts, from 0 over the whole workbook}; {} when there are none or it cannot be read."""
    try:
        with zipfile.ZipFile(path) as z:
            if not any(re.match(r"xl/charts/chart\d+\.xml$", n) for n in z.namelist()):
                return {}
        wb = _open(path)
        out, k = {}, 0
        for ws in wb.worksheets:
            n = len(ws._charts)
            if n:
                out[ws.title] = [i for i in range(k, k + n) if i < MAX_CHARTS]
            k += n
        return {t: ns for t, ns in out.items() if ns}
    except Exception:  # noqa: BLE001 - the rows and columns are still shown
        return {}


def _open(path):
    import openpyxl
    return openpyxl.load_workbook(path)


def _alone(path, out: Path) -> int:
    """A copy with each chart on a sheet of its own, one page each, and every other sheet hidden. Returns how many."""
    from engines.forge.axis_ids import sheet_side
    wb = _open(path)
    old, charts = list(wb.worksheets), []
    for ws in old:
        for ch in ws._charts:
            ch.width, ch.height = _size(ch)
            charts.append(ch)
        ws._charts = []
        ws._images = []
    for i, ch in enumerate(charts[:MAX_CHARTS]):
        ws = wb.create_sheet(f"chart page {i + 1}"[:31])
        ch.plot_visible_only = False                       # its figures stand on a sheet that is hidden here
        ch.anchor = "A1"
        sheet_side(ch, always=True)                        # LibreOffice draws a loss as a profit without it
        ws.add_chart(ch)
        ws.page_setup.orientation = "landscape"
        ws.page_setup.fitToWidth = ws.page_setup.fitToHeight = 1
        ws.sheet_properties.pageSetUpPr = _fit()
        ws.oddHeader.center.text = ws.oddFooter.center.text = None
    wb.active = len(old)
    for ws in old:
        ws.sheet_state = "hidden"
    wb.save(out)
    return min(len(charts), MAX_CHARTS)


def _fit():
    from openpyxl.worksheet.properties import PageSetupProperties
    return PageSetupProperties(fitToPage=True)


def _size(ch) -> tuple[float, float]:
    """The chart's own size in cm when its place states one, else a usual one."""
    ext = getattr(getattr(ch, "anchor", None), "ext", None)
    w, h = (ext.width / 360000, ext.height / 360000) if ext is not None and ext.width and ext.height else (16.0, 8.5)
    return max(8.0, min(24.0, w)), max(5.0, min(16.0, h))


def _trimmed(png: bytes) -> bytes:
    from PIL import Image, ImageChops
    im = Image.open(io.BytesIO(png)).convert("RGB")
    box = ImageChops.difference(im, Image.new("RGB", im.size, "white")).point(lambda v: 255 if v > 8 else 0).getbbox()
    if box:
        im = im.crop((max(0, box[0] - 6), max(0, box[1] - 6), min(im.width, box[2] + 6), min(im.height, box[3] + 6)))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def png(path: Path, number: int, folder: Path) -> bytes:
    """Chart `number` (from 0) as a PNG, kept in `folder` (the cache folder of this version of the file)."""
    f = folder / f"chart{number}.png"
    if not 0 <= number < MAX_CHARTS:
        raise ValueError("No such chart.")
    with _LOCK:                                             # all of them are drawn at once, the first time one is asked for
        if not f.exists():
            from engines.forge.common import soffice_convert
            from meshpool_harness.ui.previews import _page_count, _render
            folder.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix="charts_") as d:
                n = _alone(path, Path(d) / "charts.xlsx")
                pdf = Path(soffice_convert(str(Path(d) / "charts.xlsx"), "pdf", d)) if n else None
                for i in range(min(n, _page_count(pdf, "")) if n else 0):
                    (folder / f"chart{i}.png").write_bytes(_trimmed(_render(pdf, i, 1600)))
    if not f.exists():
        raise ValueError("No such chart.")
    return f.read_bytes()
