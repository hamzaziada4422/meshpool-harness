"""The build holds the spacing rules itself: pages of many kinds, each short of words, come out with no finding of the
audit, and nothing that was drawn on a field ends up behind it."""
from __future__ import annotations

import pytest
from pptx import Presentation
from pptx.oxml.ns import qn

from engines.forge import render as R
from engines.forge import respace as RS
from engines.forge import spacing as SP
from engines.forge import typescale as TS


def _grid(title, *parts, layout="full"):
    return {"archetype": "grid", "layout": layout, "title": title, "library": False, "parts": list(parts)}


def _text(head, *bullets, **k):
    return {"type": "text", "heading": head, "bullets": list(bullets), **k}


BAR = {"kind": "column", "unit": "$M", "categories": ["2023", "2024", "2025", "2026"], "series": [{"name": "Revenue", "values": [31, 36, 44, 57]}]}
PAGES = {
    "one step": _grid("A list with one step", {"type": "process", "steps": [{"title": "Only step", "text": ""}]}),
    "one figure": _grid("We shipped", {"type": "stats", "items": [{"value": "12", "label": "releases"}]}),
    "three steps": _grid("Every store runs all three changes", {"type": "process", "steps": [
        {"title": t, "text": x, "when": w} for t, x, w in (("Plan", "Pick your window story", "January"), ("Train", "One morning per team", "February"),
                                                           ("Launch", "All three changes live", "March"))]}),
    "dated steps": _grid("Four dated steps settle the contract", {"type": "timeline", "milestones": [
        {"date": f"{d} 2027", "label": t, "text": "The committee signs"} for d, t in
        (("Jan", "Halden offer"), ("Feb", "Fuel hedge"), ("Mar", "Decision"), ("Jun", "Lyon review"))]}),
    "four figures": _grid("The base is sound in every other respect", *(
        {"type": "stats", "heading": h, "items": [{"value": v, "label": x}]} for h, v, x in
        (("Brand", "#2", "in architect surveys"), ("Safety", "0.3", "incidents per 1,000 lifts"), ("People", "7.1%", "engineer turnover"),
         ("Balance sheet", "0.8x", "net debt to EBITDA"))), layout="quarters"),
    "peers": _grid("Rivals already live from service", {"type": "benchmark_cards", "rows": ["Model", "Share serviced", "Result"], "cards": [
        {"name": n, "cells": [m, {"value": v, "caption": "of lifts sold"}, r]} for n, m, v, r in
        (("Rival A", "Ten-year contract", "81%", "19% margin"), ("Rival B", "Local firms", "64%", "15% margin"), ("Us", "Sold after handover", "38%", "9% margin"))]}),
    "phases": _grid("We take over in four steps", {"type": "process", "steps": [
        {"title": t, "text": x, "icon": i} for t, x, i in (("Map", "List every device and line", "search"), ("Stabilise", "Replace old servers", "wrench"),
                                                           ("Move", "Shift clinics in groups", "truck"), ("Run", "One desk, monthly review", "headphones"))]}),
    "mix": _grid("Knitwear is now a third of sales", {"type": "chart", "heading": "Sales mix, %", "chart": {
        "kind": "pie", "unit": "%", "categories": ["Knitwear", "Dresses", "Coats", "Other"], "series": [{"name": "Mix", "values": [33, 27, 24, 16]}]}},
        _text("For spring", "Two window stories on dresses", "Knitwear moves to the back wall", lead="Dresses take the lead"), layout="halves"),
    "loop": {"archetype": "cycle", "title": "One controller shares the gain", "library": False, "steps": [
        {"title": t, "text": x} for t, x in (("Charge", "Fill at night"), ("Hold", "Keep 30% for outages"), ("Sell", "Discharge at the peak"),
                                             ("Share", "Pay the shop 60%"))]},
    "founders": _grid("Four founders each own one decision", *(_text(r, f"Owns the {w}", lead=f"**{n}**") for r, n, w in
                      (("CEO", "Sara", "product"), ("CTO", "Omar", "technology"), ("CFO", "Lina", "money"), ("COO", "Karim", "operations")))),
    "chart": {"archetype": "column_trend", "title": "Revenue rose four years in a row", "chart": BAR, "takeaway": {"text": "Growth is speeding up"},
              "bullets": ["Two new plants opened in 2025", "Prices held in every region"]},
    "table": {"archetype": "table_focus", "title": "Leeds shows what the other stores can reach", "table": {
        "columns": ["Store", "Sales, £M", "Growth"], "rows": [["Leeds", "9.4", "+14%"], ["Bath", "6.8", "+12%"], ["Cardiff", "8.1", "+5%"], ["Norwich", "5.3", "+1%"]]},
        "takeaway": {"text": "Both stores ran all three changes"}, "bullets": ["Norwich ran none of them"]},
    "summary": {"archetype": "executive_summary", "title": "Profit came in ahead of plan", "points": [
        {"lead": a, "bullets": [b]} for a, b in (("Revenue grew 9.2% to $214M", "Parcel volumes rose 11% while price held"),
                                                 ("EBITDA reached $31.4M against a plan of $29.3M", "Lower cost offset wage inflation"),
                                                 ("The Halden contract is up for renewal", "It is worth $38M a year"))]},
    "closing": {"archetype": "closing", "title": "Tell us your start date by 15 January", "steps": [
        {"action": "Choose a start date", "detail": "Any week in January or February", "when": "15 January 2027"},
        {"action": "Book the training", "detail": "One morning, before opening hours", "when": "31 January 2027"}]},
}


def _covered(sl) -> list:
    """Words, icons and small marks with a larger filled shape in front of them."""
    sh = [s for s in sl.shapes if None not in (s.left, s.top, s.width, s.height) and not s._element.tag.endswith("}cxnSp")]
    out = []
    for i, t in enumerate(sh):
        size = t.width * t.height
        if not size or not (t.has_text_frame and t.text_frame.text.strip()) and size > 1.2 * 914400 ** 2:
            continue
        for f in sh[i + 1:]:
            pr = f._element.find(qn("p:spPr"))
            if pr is None or pr.find(qn("a:solidFill")) is None or f.width * f.height <= size:
                continue
            ox = min(t.left + t.width, f.left + f.width) - max(t.left, f.left)
            oy = min(t.top + t.height, f.top + f.height) - max(t.top, f.top)
            if ox > 0 and oy > 0 and ox * oy > 0.3 * size:
                out.append((t.name, f.name))
    return out


@pytest.fixture(scope="module")
def deck(tmp_path_factory):
    out = tmp_path_factory.mktemp("deck") / "all.pptx"
    r = R.render([dict(v) for v in PAGES.values()], str(out), carry=False)
    assert r["errors"] == []
    return str(out)


def test_a_deck_of_many_kinds_has_no_spacing_finding(deck):
    names = list(PAGES)
    bad = {names[p["n"] - 1]: [f["code"] + " " + f["message"] for f in p["findings"]] for p in SP.audit(deck) if p["findings"]}
    assert bad == {}


def test_nothing_drawn_on_a_field_ends_up_behind_it(deck):
    """Shapes are put in reading order by their top edge: words 0.03 in above their field, and the icons of a row of
    cards, went behind it and were lost."""
    assert {n: c for n, sl in zip(PAGES, Presentation(deck).slides) if (c := _covered(sl))} == {}


def test_every_word_of_a_page_drawn_another_way_is_still_there(deck):
    want = {"founders": ["Sara", "Omar", "Owns the money", "COO"], "four figures": ["Brand", "0.3", "net debt to EBITDA"],
            "peers": ["Ten-year contract", "64%", "9% margin"]}
    slides = dict(zip(PAGES, Presentation(deck).slides))
    for name, words in want.items():
        said = " ".join(sh.text_frame.text for sh in slides[name].shapes if sh.has_text_frame)
        assert [w for w in words if w not in said] == []


def test_another_composition_is_kept_only_when_it_breaks_fewer_rules(monkeypatch):
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    ctx, seen = R.Ctx({}), []

    def draw():
        seen.append(ctx.variant)
        sl.shapes.add_textbox(0, 0, 914400, 914400).name = f"form {ctx.variant}"
        ctx.overflow.append(ctx.variant)
    monkeypatch.setattr(RS, "respace", lambda *a: False)
    for faults, kept in (({0: 2, 1: 1}, 1), ({0: 1, 1: 1}, 0), ({0: 0, 1: 0}, 0)):
        RS._wipe(sl, 0)
        ctx.overflow, seen[:] = [], []
        monkeypatch.setattr(RS, "findings", lambda s: [{}] * faults[int([x.name for x in s.shapes][-1][-1])])
        RS.best_page(ctx, {}, sl, draw, 1.55, 6.62)
        assert [x.name for x in sl.shapes] == [f"form {kept}"] and ctx.overflow == [kept] and ctx.variant == 0
        assert seen == ([0] if not faults[0] else [0, 1])


def test_a_title_without_a_position_of_its_own_is_audited(tmp_path):
    prs = Presentation()
    prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = "Taken from the layout"
    prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = "No position anywhere"
    title = next(p for p in prs.slide_layouts[5].placeholders if p.placeholder_format.type in (1, 3))
    prs.save(tmp_path / "a.pptx")
    assert SP._title_box(prs.slides[0]) is not None
    for sh in (title, *(p for p in prs.slide_master.placeholders if p.placeholder_format.type in (1, 3))):
        x = sh._element.spPr.find(qn("a:xfrm"))
        if x is not None:
            sh._element.spPr.remove(x)
    prs.save(tmp_path / "b.pptx")
    assert len(SP.audit(str(tmp_path / "a.pptx"))) == 2 and len(SP.audit(str(tmp_path / "b.pptx"))) == 2


def test_the_type_scale_keeps_the_sizes_that_shrink_the_text_least():
    """The most used sizes were all small, so the few large words of a short page fell from 20 to 13 pt."""
    from collections import Counter
    c = Counter({12: 90, 13: 30, 14: 20, 20: 12})
    assert TS._least_shrink(c, {12}, 1) == {20}
    assert TS._least_shrink(c, {12}, 3) == {13, 14, 20}
