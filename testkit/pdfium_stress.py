"""Run in one process what the app does from several threads at once: preview pages (ui/previews), document page
renders (pdfpages.render), figure renders (docfigures._render_pdf) and page classification (pdfpages.classify).
Usage: python pdfium_stress.py APP_DIR SECONDS. Exit code -11 means PDFium crashed the process."""
import sys, threading, time, tempfile, os
from pathlib import Path
sys.path.insert(0, sys.argv[1])
secs = float(sys.argv[2])
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
d = Path(tempfile.mkdtemp())
pdfs = []
for n in range(4):
    p = d / f"doc{n}.pdf"
    c = canvas.Canvas(str(p), pagesize=A4)
    for i in range(6):
        for k in range(40):
            c.setFillColorRGB((k % 7) / 7, (i % 3) / 3, 0.4)
            c.drawString(40, 800 - k * 19, f"Page {i} line {k} with colour runs and text to parse " * 2)
        c.setFillGray(0.5); c.rect(80, 80, 300, 200, fill=1)
        c.showPage()
    c.save(); pdfs.append(p)
from meshpool_harness import pdfpages as PP, docfigures as DF
from meshpool_harness.ui import previews as PV
stop = time.time() + secs
count = [0]; errs = [0]
def loop(fn):
    i = 0
    while time.time() < stop:
        try:
            fn(pdfs[i % len(pdfs)], i % 6); count[0] += 1
        except Exception:
            errs[0] += 1
        i += 1
jobs = [lambda p, i: PV._render(p, i, 900), lambda p, i: PP.render(p, i, dpi=100),
        lambda p, i: DF._render_pdf(p, [i], 600), lambda p, i: PP.classify(p, [i])]
ts = [threading.Thread(target=loop, args=(jobs[k % 4],), daemon=True) for k in range(8)]
[t.start() for t in ts]; [t.join() for t in ts]
print(f"ok: {count[0]} renders, {errs[0]} python errors, no crash")
