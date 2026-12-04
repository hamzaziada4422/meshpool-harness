"""A small real deck and the folder an engine job leaves for it, for the deck viewer's tests and screenshots.

make_deck() writes a finance-looking .pptx (python-pptx); plant_job() writes the job folder meshpool keeps for it
(<home>/runs/sessions/<chat>/office-jobs/<job>-slides-x/): the preview index, slides.json with the other ways to show
a slide, the fact sheet, and the provenance file, signed the way the engine signs it (engines/forge/integrity.py)."""
from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path

NAVY = (0x0B, 0x2A, 0x4A)
TEAL = (0x1F, 0x6F, 0xD0)
GREY = (0x5A, 0x64, 0x70)

TITLES = ["SME lending: the case to grow", "Where we are today", "Revenue is compounding", "Margins held through the cycle",
          "Credit quality stays inside appetite", "Three markets drive the next phase", "Capital and funding plan",
          "Risks we are watching", "What we ask the committee to approve"]
FIGURES = {2: [("$412M", "Loan book at year end"), ("18.4%", "Yield on the book")],
           3: [("$61.2M", "Revenue, last twelve months"), ("27%", "Growth on the year before")],
           4: [("41%", "Net interest margin"), ("2.1x", "Cover on operating costs")],
           5: [("1.3%", "Loans more than 90 days late")],
           7: [("$150M", "New funding line"), ("9.5%", "Cost of the new line")]}


def make_deck(path: Path, n: int = 9, title_suffix: str = "") -> Path:
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Emu, Inches, Pt
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    blank = prs.slide_layouts[6]

    def text(sl, x, y, w, h, s, size=18, bold=False, color=GREY):
        tb = sl.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = tb.text_frame; tf.word_wrap = True
        r = tf.paragraphs[0].add_run(); r.text = s; r.font.size = Pt(size); r.font.bold = bold; r.font.color.rgb = RGBColor(*color)
        return tb

    for i in range(1, n + 1):
        sl = prs.slides.add_slide(blank)
        ttl = (TITLES[(i - 1) % len(TITLES)] + (title_suffix if i == 2 else ""))
        if i == 1:
            bg = sl.shapes.add_shape(1, 0, 0, prs.slide_width, prs.slide_height); bg.fill.solid(); bg.fill.fore_color.rgb = RGBColor(*NAVY); bg.line.fill.background()
            text(sl, 0.9, 2.6, 11.5, 1.6, ttl, 44, True, (255, 255, 255))
            text(sl, 0.9, 4.4, 11, 0.6, "Investment committee, first quarter", 20, False, (0xBF, 0xD4, 0xEE))
            continue
        bar = sl.shapes.add_shape(1, 0, 0, prs.slide_width, Inches(0.12)); bar.fill.solid(); bar.fill.fore_color.rgb = RGBColor(*TEAL); bar.line.fill.background()
        text(sl, 0.7, 0.45, 11.9, 1.0, ttl, 30, True, NAVY)
        figs = FIGURES.get(i, [])
        for k, (big, lab) in enumerate(figs[:2]):
            x = 0.7 + k * 3.2
            card = sl.shapes.add_shape(1, Inches(x), Inches(1.9), Inches(2.9), Inches(1.7)); card.fill.solid(); card.fill.fore_color.rgb = RGBColor(0xF2, 0xF6, 0xFB); card.line.color.rgb = RGBColor(0xD5, 0xDF, 0xEC)
            text(sl, x + 0.2, 2.05, 2.6, 0.8, big, 36, True, TEAL)
            text(sl, x + 0.2, 2.95, 2.6, 0.6, lab, 13, False, GREY)
        cd = CategoryChartData(); cd.categories = ["2022", "2023", "2024", "2025", "2026"]
        cd.add_series("Revenue", (28 + i, 36 + i, 44 + i, 52 + i, 61 + i))
        gf = sl.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(7.1), Inches(1.7), Inches(5.6), Inches(4.4), cd)
        ch = gf.chart; ch.has_legend = False; ch.plots[0].series[0].format.fill.solid(); ch.plots[0].series[0].format.fill.fore_color.rgb = RGBColor(*TEAL)
        for j, line in enumerate(["Origination volume grew in every region", "Pricing discipline kept spreads stable", "Funding costs fell for a third year"]):
            text(sl, 0.7, 3.9 + j * 0.62, 6.0, 0.6, "•  " + line, 17)
        text(sl, 0.7, 6.85, 8, 0.4, "Source: company filings, internal management accounts", 10)
    prs.save(str(path))
    return Path(path)


def plant_job(home: Path, chat: str, deck: Path, n: int = 9, alternatives: dict | None = None, facts: list | None = None,
              prov: dict | None = None, sign: bool = True, job: str = "20260101-000000-slides-demo") -> Path:
    """The job folder for `deck` (a copy of it sits in the folder, as an engine job leaves it). Needs MESHPOOL_HOME to be
    `home` while it runs, so the signature uses the key the app reads."""
    old = os.environ.get("MESHPOOL_HOME"); os.environ["MESHPOOL_HOME"] = str(home)
    try:
        from engines.forge import integrity as IG
        d = Path(home) / "runs" / "sessions" / chat / "office-jobs" / job
        (d / "preview").mkdir(parents=True, exist_ok=True)
        jd = d / deck.name
        shutil.copy2(deck, jd)
        (d / "preview" / "index.json").write_text(json.dumps({"deck": str(jd), "slides": n, "images": [], "t": time.time()}))
        (d / "delivered.json").write_text(json.dumps({"files": [str(deck)]}))
        slides = [{"n": i, **({"alternatives": (alternatives or {}).get(str(i))} if (alternatives or {}).get(str(i)) else {})} for i in range(1, n + 1)]
        (d / "slides.json").write_text(json.dumps(slides))
        facts = facts if facts is not None else [
            {"id": "F1", "text": "Loan book = $412M (Portfolio.xlsx, Book!C14)"},
            {"id": "F2", "text": "Yield = 18.4% (Portfolio.xlsx, Book!C20)"},
            {"id": "F3", "text": "Revenue, last twelve months = $61.2M (Annual report 2025.pdf, page 12)"},
            {"id": "F4", "text": "Growth = 27%", "url": "https://www.example.com/news/lender-growth", "source": "https://www.example.com/news/lender-growth"},
            {"id": "F5", "text": "Net interest margin = 41%"}]
        (d / "facts.json").write_text(json.dumps(facts))
        (d / "storyline.json").write_text(json.dumps({"nodes": []}))
        prov = prov if prov is not None else {"slides": {
            "2": [{"text": "$412M", "prov": "F1"}, {"text": "18.4%", "prov": "F2"}],
            "3": [{"text": "$61.2M", "prov": "F3"}, {"text": "27%", "prov": "F4"}],
            "4": [{"text": "41%", "prov": "F5"}, {"text": "2.1x", "prov": "calc"}]}}
        pf = jd.with_suffix("").with_name(jd.stem + ".provenance.json")
        pf.write_text(json.dumps(prov))
        if sign:
            IG.sign(pf, jd)
            IG.sign(d / "facts.json", jd)
        return d
    finally:
        if old is None:
            os.environ.pop("MESHPOOL_HOME", None)
        else:
            os.environ["MESHPOOL_HOME"] = old
