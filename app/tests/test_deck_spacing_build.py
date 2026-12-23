"""The build holds the spacing rules itself: pages of many kinds, each short of words, come out with no finding of the
audit, and nothing that was drawn on a field ends up behind it."""
from __future__ import annotations

import re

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
    "names only": {"archetype": "closing", "title": "Lunch at one", "steps": [{"action": "Pick a table"}, {"action": "Meet someone new"}]},
    "lone chart": {"archetype": "column_trend", "title": "Bugs fell", "chart": {
        "kind": "column", "unit": "bugs", "categories": ["2025", "2026"], "series": [{"name": "Bugs", "values": [80, 41]}]}},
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
    bad = {n: said for n, sl in zip(names, Presentation(deck).slides) if (said := [f["code"] + " " + f["message"] for f in SP.audit_slide(sl)])}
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


def _add(sl, name, x, y, w, h, text="", fill=False):
    from pptx.util import Inches
    sh = sl.shapes.add_shape(1, *(Inches(v) for v in (x, y, w, h)))
    sh.name = name
    sh.fill.solid() if fill else sh.fill.background()
    if text:
        sh.text_frame.text = text
    return sh


def test_the_reading_order_never_puts_words_or_icons_behind_their_field():
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    _add(sl, "field", 1, 2.03, 4, 1, fill=True)
    _add(sl, "words", 1, 2.0, 4, 1, "Ten-year contract")
    _add(sl, "panel", 6, 2.5, 3, 3, fill=True)
    _add(sl, "card", 6.2, 2.45, 2.5, 2, fill=True)
    _add(sl, "icon", 6.4, 2.4, 0.5, 0.5, fill=True)
    _add(sl, "first", 1, 1.0, 4, 0.5, "Read first")
    R._reading_order(prs)
    names = [sh.name for sh in sl.shapes]
    assert names[0] == "first"
    assert names.index("field") < names.index("words") and names.index("panel") < names.index("card") < names.index("icon")


def test_a_box_keeps_the_room_of_the_icon_above_its_words():
    """The box was cut to the height of its words alone, so "01" was printed over the first of them."""
    from pptx.util import Inches
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    sh = _add(sl, "ov_PointCard1", 1, 2, 5, 2, "Drivers without a driveway")
    sh.line.fill.background()
    sh.text_frame.margin_top = Inches(0.7)
    it = RS._Item(sh)
    assert it.kind == "text" and it.b - it.a > 0.9


def test_steps_with_only_a_name_have_no_empty_field(deck):
    sl = dict(zip(PAGES, Presentation(deck).slides))["names only"]
    fields = [sh for sh in sl.shapes if re.match(r"ov_Step\d", sh.name)]       # two steps are two rows: number and name
    assert [sh.text_frame.text.split("\n") for sh in fields] == [["01", "Pick a table"], ["02", "Meet someone new"]]


def test_a_chart_with_nothing_beside_it_takes_the_page(deck):
    sl = dict(zip(PAGES, Presentation(deck).slides))["lone chart"]
    assert next(sh for sh in sl.shapes if sh.has_chart).width / 914400 > 11


def test_points_beside_a_pie_run_down_to_its_foot(deck):
    sl = dict(zip(PAGES, Presentation(deck).slides))["mix"]
    pie = next(sh for sh in sl.shapes if sh.has_chart)
    said = [sh for sh in sl.shapes if sh.has_text_frame and "back wall" in sh.text_frame.text]
    assert said[0].left >= pie.left + pie.width - 9144 and (said[0].top + said[0].height) / 914400 > R.BODY_B - 0.4


def test_points_of_a_few_words_are_large_columns_and_keep_their_icons(tmp_path):
    from engines.forge import libcheck as LC
    arg = {"archetype": "argument_only", "title": "Debt rises as revenue grows", "blocks": [
        {"text": "**Debt** is rising", "bullets": [{"text": "Debt nears $47B"}]},
        {"text": "**Revenue** is growing", "bullets": [{"text": "Revenue grew 168%"}]},
        {"text": "**Risk** is regulatory", "bullets": [{"text": "Antitrust review is likely"}]}]}
    steps = {"archetype": "grid", "title": "Launch runs in five steps", "parts": [
        {"type": "process", "steps": [{"title": f"Step {i}", "text": f"Short point {i}"} for i in range(1, 6)]}]}
    fig = {"archetype": "argument_only", "title": "Two figures say it", "blocks": [
        {"text": "**$2.46** standalone EPS", "prov": ["F1"]}, {"text": "**$1.0B** synergies", "prov": ["F2"]}]}
    out = tmp_path / "d.pptx"
    R.render([arg, steps], str(out), fix_labels=False)
    R.render([fig], str(tmp_path / "f.pptx"), fix_labels=False)
    a, b, c = [*Presentation(str(out)).slides, *Presentation(str(tmp_path / "f.pptx")).slides]
    assert sum(sh.name.startswith("ov_Icon") for sh in a.shapes) == 3
    heads = [sh for sh in b.shapes if sh.has_text_frame and re.fullmatch(r"0\d\s+Step \d", sh.text_frame.text)]
    assert len(heads) == 5 and len({sh.left for sh in heads}) == 1 and len({sh.height for sh in heads}) == 1     # even rows
    assert [sh.text_frame.text for sh in c.shapes if sh.name.startswith("ov_FigureBand")] == ["Standalone EPS", "Synergies"]
    assert not any(SP.audit_slide(sl) for sl in (a, b, c))
    for j, s in enumerate((arg, steps, fig)):
        R.render([s], str(tmp_path / f"{j}.pptx"), fix_labels=False)
        assert LC.hollow(str(tmp_path / f"{j}.pptx")) == 0


def test_millions_follow_the_way_billions_are_written(tmp_path):
    from engines.forge import unit_style as US
    prs = Presentation()
    for t in ("Revenue of $3.66B", "Debt of $47B", "Interest of $846M", "Capex of EGP 400m"):
        _add(prs.slides.add_slide(prs.slide_layouts[6]), "w", 1, 1, 5, 1, t)
    US.one_style(prs)
    said = [sh.text_frame.text for sl in prs.slides for sh in sl.shapes]
    assert said[2:] == ["Interest of $846M", "Capex of EGP 400M"]


def test_the_name_of_a_step_gets_an_icon_that_means_it():
    """"Close" drew an x, "Find out" an exit sign and "Volume" a loudspeaker: buttons of a window, not what the step does."""
    from engines.forge import render as R
    want = {"Close": "circle-check-big", "Volume": "chart-column", "Fix": "wrench", "Find out": "search", "Go live": "rocket",
            "Delete old files": "trash-2", "Agree": "handshake", "Train drivers": "graduation-cap"}
    assert {k: R.icon_for_meaning(k) for k in want} == want
    assert R.icon_concept("volume") == "chart-column"
    for k in ("Close", "Fix", "Open", "Find out", "Volume", "Win back service", "Stop"):
        for got in (R.icon_concept(k), R.nearest_icon(k)):
            assert got is None or not R._UI_ICON.match(got), (k, got)
    assert R.icon_for_meaning("Freight train") != "graduation-cap"


def test_a_client_title_never_leaves_a_word_alone_on_its_second_line():
    from engines.forge import client_frame as CF
    for text in ("Lyon recovers in four steps, and the first two are already done",
                 "Back the Halden offer and settle fuel cover before the March decision"):
        w = next(w / 10 for w in range(130, 40, -1) if CF._wraps(text, w / 10, 24, True) == 2)      # one word goes over
        one, two = CF.two_lines(text, w, 24, True)
        assert one + " " + two == text and len(two.split()) >= 3
    assert CF.two_lines("Revenue grew", 10, 24, True) == ("Revenue grew", "")


def test_the_risk_grids_ends_stand_clear_of_the_arrow_heads(tmp_path):
    part = {"type": "risk_matrix", "items": [{"label": "Renewal lost", "x": 2, "y": 3}, {"label": "New toll rules", "x": 3, "y": 1}]}
    R.render([_grid("Two risks could move the result this year", part)], str(tmp_path / "m.pptx"), fix_labels=False)
    by = {sh.name: sh for sh in Presentation(str(tmp_path / "m.pptx")).slides[0].shapes}
    heads = [sh for k, sh in by.items() if k.startswith("ov_Head_ov_M3")]
    ends = [sh for k, sh in by.items() if k.startswith(("ov_M3XHigh", "ov_M3YHigh", "ov_M3YLow"))]
    assert len(heads) == 2 and len(ends) == 3
    for h in heads:
        for e in ends:
            assert (h.left + h.width <= e.left or e.left + e.width <= h.left or h.top + h.height <= e.top or e.top + e.height <= h.top), e.name


def test_few_words_in_a_layouts_tall_cards_grow_and_stand_in_the_middle(tmp_path):
    from lxml import etree
    from pptx.util import Inches, Pt

    from engines.forge import component as C
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    placed = []
    for i, t in enumerate(("All 22 driver posts filled", "New route plan live", "On-time delivery back")):
        sh = sl.shapes.add_shape(1, Inches(0.5 + 3 * i), Inches(2), Inches(2.8), Inches(3))
        sh.text_frame.text = t
        sh.text_frame.paragraphs[0].runs[0].font.size = Pt(11)
        placed.append((i, etree.fromstring(etree.tostring(sh._element))))
    C._fill_cards(placed)
    sizes = {int(r.get("sz")) for _i, el in placed for r in el.iter(C.a("rPr"))}
    assert len(sizes) == 1 and min(sizes) > 1300
    assert all(el.find(f"{C.pn('txBody')}/{C.a('bodyPr')}").get("anchor") == "ctr" for _i, el in placed)
