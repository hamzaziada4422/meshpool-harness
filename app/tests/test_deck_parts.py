"""Tests for Page.compare and Page.timeline in app/defaults/skills/slides/deck.py."""
import sys
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.enum.dml import MSO_FILL
from pptx.oxml.ns import qn
from pptx.util import Emu

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP / "defaults" / "skills" / "slides"))
import deck as D  # noqa: E402
from deck import DARK, INK, MAIN, MARK, MIN, MUTED, TABLE_MIN, TINT, Deck  # noqa: E402


def _box_in(sh):
    return (Emu(sh.left).inches, Emu(sh.top).inches, Emu(sh.width).inches, Emu(sh.height).inches)


def _overlap(a, b, tol=0.01):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return min(ax + aw, bx + bw) - max(ax, bx) > tol and min(ay + ah, by + bh) - max(ay, by) > tol


def _render_first_page(pptx_path, png_path, tmp_path):
    from engines.forge.common import find_soffice, soffice_convert
    if not find_soffice():
        pytest.skip("LibreOffice is not available")
    pypdfium2 = pytest.importorskip("pypdfium2")
    pdf = soffice_convert(str(pptx_path), "pdf", str(tmp_path), 120)
    doc = pypdfium2.PdfDocument(str(pdf))
    try:
        img = doc[0].render(scale=2).to_pil()
        png_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(str(png_path))
    finally:
        doc.close()
    assert png_path.exists() and png_path.stat().st_size > 1000


# --------------------------------------------------------------------------------------------------- Page.compare
def test_compare_reopens_editable_table_and_made(tmp_path):
    d = Deck()
    p = d.page("Option B lowers five-year cost while keeping flexibility", source="Internal cost model, June 2027")
    opts = ["Keep lease", "Move West", "Buy site"]
    rows = [
        ("Upfront cost", "EUR 0.2m", "EUR 0.4m", "EUR 3.8m"),
        ("Annual rent", "EUR 0.9m", "EUR 0.6m", "None"),
        ("Five-year cash out", "EUR 4.7m", "EUR 3.4m", "EUR 4.1m"),
        ("Lead time", "Immediate", "6 months", "14 months"),
        ("Exit flexibility", "Low", "3-year break", "Resale needed"),
        ("Capacity headroom", "Tight", "35% spare", "50% spare"),
        ("Fit-out risk", "Minimal", "Low, turnkey", "High, structural"),
    ]
    p.compare(p.body, opts, rows, title="Site options compared", pick="Move West")
    assert len(p.made) == 1
    kind, box, given = p.made[0]
    assert kind == "compare" and box == p.body
    assert given == {"options": opts, "rows": [list(r) for r in rows], "title": "Site options compared", "pick": 1}

    out = tmp_path / "compare.pptx"
    faults = d.save(out)
    assert faults == []

    prs = Presentation(str(out))
    sl = prs.slides[0]
    tables = [sh for sh in sl.shapes if sh.has_table]
    assert len(tables) == 1
    t = tables[0].table
    assert len(t.rows) == 8 and len(t.columns) == 4
    assert [t.cell(0, c).text for c in range(4)] == ["", *opts]
    assert [t.cell(r, 0).text for r in range(1, 8)] == [row[0] for row in rows]
    assert t.cell(1, 2).text == "EUR\u00a00.4m"

    # Recommended column (index 1 -> table col 2) is tinted and its header is bold.
    for r in range(8):
        assert t.cell(r, 2).fill.type == MSO_FILL.SOLID
        assert t.cell(r, 2).fill.fore_color.theme_color == TINT
        for c in (0, 1, 3):
            assert t.cell(r, c).fill.type != MSO_FILL.SOLID
    assert all(run.font.bold for run in t.cell(0, 2).text_frame.paragraphs[0].runs)
    assert all(not run.font.bold for run in t.cell(0, 1).text_frame.paragraphs[0].runs)
    assert all(not run.font.bold for run in t.cell(0, 3).text_frame.paragraphs[0].runs)


@pytest.mark.parametrize("hue,drawn", [(MAIN, MAIN), (MARK, DARK)], ids=["a colour that reads on the tint", "one of 3.9 to 1"])
def test_compare_pick_by_zero_and_hue_override(tmp_path, hue, drawn):
    d = Deck()
    hues = {"Alpha": hue, "Beta": MARK}
    d._hue = lambda name: hues.get(name)
    p = d.page("Alpha wins on speed and total cost", source="Project review, 2027")
    rows = [
        ("Cost", "EUR 0.4m once", "EUR 0.6m a year"),
        ("Timeline", "4 months", "9 months"),
        ("Risk", "Low", "Medium"),
        ("Staffing", "Internal", "Contractor"),
        ("Maintenance", "Minimal", "Quarterly"),
        ("Contract term", "2 years", "5 years"),
        ("Handover effort", "Two weekends", "Phased over Q3"),
    ]
    p.compare(p.body, ["Alpha", "Beta"], rows, title="Vendor decision", pick=0)
    out = tmp_path / "pick0.pptx"
    assert d.save(out) == []

    t = next(sh.table for sh in Presentation(str(out)).slides[0].shapes if sh.has_table)
    # Column 1 (option 0) is tinted and bold, in its own colour where that reads. The others are ink: a red name beside the pick reads as a warning.
    assert t.cell(0, 1).fill.type == MSO_FILL.SOLID
    assert t.cell(0, 1).fill.fore_color.theme_color == TINT
    assert t.cell(0, 2).fill.type != MSO_FILL.SOLID
    assert t.cell(0, 1).text_frame.paragraphs[0].runs[0].font.bold is True
    assert t.cell(0, 1).text_frame.paragraphs[0].runs[0].font.color.theme_color == drawn
    assert t.cell(0, 2).text_frame.paragraphs[0].runs[0].font.color.theme_color == INK


def test_compare_without_pick_and_four_options(tmp_path):
    d = Deck()
    p = d.page("Four regional options stand side by side", source="Operations study, 2027")
    opts = ["North", "South", "East", "West"]
    rows = [
        ("Lease cost", "EUR 0.5m", "EUR 0.6m", "EUR 0.4m", "EUR 0.7m"),
        ("Staff needed", "18", "22", "15", "24"),
        ("Opening date", "Q2 2027", "Q3 2027", "Q4 2027", "Q2 2027"),
        ("Rail access", "Direct", "Road link", "Direct", "None"),
        ("Floor area", "4,200 sqm", "5,100 sqm", "3,800 sqm", "5,500 sqm"),
        ("Power supply", "Upgraded", "Standard", "Upgraded", "Needs work"),
        ("Local grants", "EUR 0.1m", "None", "EUR 0.2m", "None"),
    ]
    p.compare(p.body, opts, rows, title="Regional sites")
    out = tmp_path / "four.pptx"
    assert d.save(out) == []
    t = next(sh.table for sh in Presentation(str(out)).slides[0].shapes if sh.has_table)
    assert len(t.columns) == 5
    for c in range(1, 5):
        assert t.cell(0, c).fill.type != MSO_FILL.SOLID
        assert t.cell(0, c).text_frame.paragraphs[0].runs[0].font.bold is True


@pytest.mark.parametrize("options,rows,pick", [
    (["Only one"], [("Cost", "EUR 1m")], None),
    (["A", "B", "C", "D", "E"], [("Cost", "1", "2", "3", "4", "5")], None),
    (["A", "B"], [], None),
    (["A", "B"], [("Cost", "EUR 1m")], None),
    (["A", "B"], [("Cost", "1", "2", "3")], None),
    (["A", "B"], [("Cost", "1", "2")], "Missing"),
    (["A", "B"], [("Cost", "1", "2")], 2),
    (["A", "B"], [("Cost", "1", "2")], -1),
])
def test_compare_wrong_lengths_or_pick_raise_value_error(options, rows, pick):
    d = Deck()
    p = d.page("Decision options", source="Study")
    with pytest.raises(ValueError) as exc:
        p.compare(p.body, options, rows, pick=pick)
    msg = str(exc.value)
    assert msg and "\n" not in msg


def test_compare_rtl_puts_criteria_on_right_and_a4(tmp_path):
    d = Deck(rtl=True)
    p = d.page("الخيار الثاني يخفض التكلفة على خمس سنوات", source="تقدير داخلي، 2027")
    opts = ["الإبقاء على المقر", "الانتقال غرباً", "شراء الموقع"]
    rows = [
        ("التكلفة الأولية", "0.2 مليون", "0.4 مليون", "3.8 مليون"),
        ("الإيجار السنوي", "0.9 مليون", "0.6 مليون", "لا يوجد"),
        ("إجمالي خمس سنوات", "4.7 مليون", "3.4 مليون", "4.1 مليون"),
        ("مدة التنفيذ", "فورية", "6 أشهر", "14 شهراً"),
        ("مرونة التوسع", "محدودة", "عالية", "متوسطة"),
        ("المساحة المتاحة", "ضيقة", "فائض 35%", "فائض 50%"),
        ("مخاطر التجهيز", "طفيفة", "منخفضة", "مرتفعة"),
    ]
    p.compare(p.body, opts, rows, title="مقارنة الخيارات", pick=1)
    out = tmp_path / "compare_rtl.pptx"
    assert d.save(out) == []

    sl = Presentation(str(out)).slides[0]
    gf = next(sh for sh in sl.shapes if sh.has_table)
    assert gf.table._tbl.tblPr.get("rtl") is None and opts[0] in gf.table.cell(0, 2).text        # the columns are written from the right, see test_deck_look_joined.py
    x, y, w, h = _box_in(gf)
    assert x >= -0.01 and x + w <= D.W + 0.01 and y + h <= D.H - 0.55 + 0.02

    # A4 portrait sheet works cleanly with compare and timeline together.
    d_a4 = Deck(paper="A4")
    pa = d_a4.page("Two options and the transition schedule on one sheet", source="Cost review, 2027")
    r1, r2, r3, r4 = pa.body.rows(1, 3, 2, 2)
    pa.numbers(r1, ("EUR 0.4m", "Upfront fit-out"), ("EUR 0.3m", "Annual saving"), ("6 months", "Lead time"))
    pa.compare(r2, ["Lease", "Buy"], [
        ("Upfront outlay", "EUR 0.4m", "EUR 3.2m"),
        ("Annual cost", "EUR 0.6m", "EUR 0.1m"),
        ("Exit option", "3-year break", "Resale needed"),
        ("Fit-out time", "4 months", "12 months"),
        ("Space growth", "35% spare", "50% spare"),
        ("Balance sheet", "Light", "Heavy"),
        ("Maintenance", "Landlord", "Owner"),
        ("Control", "Shared", "Full"),
    ], title="Option comparison", pick="Lease")
    pa.timeline(r3, *_timeline_items(4))
    pa.bullets(r4,
               "Break notice must be issued before 31 March 2027 to avoid penalty",
               "Turnkey landlord fit-out caps upfront capital at EUR 0.4m",
               "Parallel run in autumn protects peak seasonal deliveries",
               "Handover closes the legacy lease with no dilapidation overrun",
               head="Execution safeguards")
    out_a4 = tmp_path / "compare_a4.pptx"
    assert d_a4.save(out_a4) == []
    t_a4 = next(sh.table for sh in Presentation(str(out_a4)).slides[0].shapes if sh.has_table)
    assert t_a4.cell(1, 1).text_frame.paragraphs[0].runs[0].font.size.pt in (D.TABLE, D.TABLE_MIN)


def test_compare_shrinks_type_overflow_and_checks_figures(tmp_path):
    # Figure check sees figures in compare table cells (_slide_refs) and title (_slide_texts).
    d = Deck()
    d.figures({"revenue": "EUR 8.9m"})
    p = d.page("Option B costs EUR 0.4m once against EUR 0.6m a year", source="Accounts, 2027")
    p.compare(p.body, ["Keep", "Move"], [
        ("What it costs", "EUR 0.6m a year", "EUR 0.4m once"),
        ("Lead time", "Now", "6 months"),
        ("Capacity", "Tight", "Ample"),
        ("Flexibility", "Low", "High"),
        ("Risk", "Medium", "Low"),
        ("Staff impact", "None", "15 min commute"),
        ("Maintenance", "Rising", "Landlord covered"),
    ], title="Costs compared", pick=1)
    assert d.save(tmp_path / "cmp_fig.pptx") == []
    assert d.notes == []

    # An untabled figure in compare title is caught by _slide_texts.
    d2 = Deck()
    d2.figures({"revenue": "EUR 8.9m"})
    p2 = d2.page("Options compared", source="Accounts, 2027")
    p2.compare(p2.body, ["Keep", "Move"], [
        ("Cost", "Low", "Medium"),
        ("Speed", "Fast", "Slow"),
        ("Scope", "Narrow", "Broad"),
        ("Risk", "Low", "High"),
        ("Fit", "Partial", "Full"),
        ("Support", "Internal", "Vendor"),
        ("Training", "One day", "One week"),
    ], title="Budget of EUR 7.7m")
    d2.save(tmp_path / "cmp_fig_bad.pptx")
    assert any("7.7m" in msg for _, msg in d2.notes), d2.notes

    # A tall compare table shrinks to TABLE_MIN via Page._add.
    d3 = Deck()
    p3 = d3.page("Many criteria tighten the comparison table", source="Study, 2027")
    many_rows = [(f"Criterion {i}", f"Option A detail {i} covering two lines of text", f"Option B detail {i} covering two lines of text") for i in range(1, 15)]
    p3.compare(p3.body, ["Option A", "Option B"], many_rows, title="Detailed matrix", pick=0)
    assert d3.save(tmp_path / "cmp_tight.pptx") == []
    t3 = next(sh.table for sh in Presentation(str(tmp_path / "cmp_tight.pptx")).slides[0].shapes if sh.has_table)
    assert t3.cell(1, 0).text_frame.paragraphs[0].runs[0].font.size.pt == TABLE_MIN

    # An overly tall compare table reports an overflow fault.
    d4 = Deck()
    p4 = d4.page("Too many criteria overflow the slide", source="Study, 2027")
    too_many = [(f"Criterion {i}", f"Option A long description number {i} that wraps", f"Option B long description number {i} that wraps") for i in range(1, 20)]
    p4.compare(p4.body, ["Option A", "Option B"], too_many)
    faults4 = d4.save(tmp_path / "cmp_over.pptx")
    assert any("more than fits" in msg for _, msg in faults4), faults4


# --------------------------------------------------------------------------------------------------- Page.timeline
def _timeline_items(n):
    base = [
        ("Jan 2027", "Board sign-off", "Approve scope and budget"),
        ("Mar 2027", "Give notice", "Formal letter to landlord", "key"),
        ("May 2027", "Select fit-out", "Pick contractor and schedule"),
        ("Jul 2027", "Start works", "Clear bays and fit power"),
        ("Sep 2027", "Test systems", "Run parallel dispatch"),
        ("Nov 2027", "Move stock", "Shift lines over two weekends"),
        ("Jan 2028", "Close old site", "Hand keys back cleanly"),
    ]
    return base[:n]


@pytest.mark.parametrize("n", [3, 5, 7])
@pytest.mark.parametrize("rtl", [False, True])
def test_timeline_positions_even_distances_no_overlap_and_names(tmp_path, n, rtl):
    d = Deck(rtl=rtl)
    p = d.page("Seven steps take the move from approval to handover" if not rtl else "خطوات الانتقال من الاعتماد حتى التسليم",
               source="Transition plan, 2027")
    top, bot = p.body.rows(1, 1)
    items = _timeline_items(n)
    p.timeline(top, *items)
    p.bullets(bot,
              "Notice must reach the landlord in writing before 31 March 2027",
              "Contractor bids close in April with fixed-price liquidated damages",
              "Parallel dispatch in autumn protects peak orders without overtime",
              "Dilapidation inspection in December clears the deposit return",
              head="Critical controls")

    assert p.made[0][0] == "timeline" and p.made[0][1] == top
    assert p.made[0][2] == {"items": [[str(x) for x in it] for it in items]}

    out = tmp_path / f"tl_{n}_{'rtl' if rtl else 'ltr'}.pptx"
    faults = d.save(out)
    assert faults == [], faults

    prs = Presentation(str(out))
    sl = prs.slides[0]
    lines = [sh for sh in sl.shapes if sh.name == "Timeline line"]
    markers = [sh for sh in sl.shapes if sh.name == "Timeline marker"]
    dates = [sh for sh in sl.shapes if sh.name == "Timeline date"]
    texts = [sh for sh in sl.shapes if sh.name == "Timeline text"]
    assert len(lines) == 1
    assert len(markers) == n and len(dates) == n and len(texts) == n

    # No shadow or outline from the theme on line and markers.
    for sh in [*lines, *markers]:
        assert sh._element.find(qn("p:style")) is None
        assert sh.line.fill.type == MSO_FILL.BACKGROUND

    # The key date (index 1) has the one accent of the deck, the others are grey: on a page only what matters has colour.
    for i, m in enumerate(markers):
        assert m.fill.fore_color.theme_color == (MAIN if i == 1 else MUTED)

    # Every shape stays inside the slide and above the source line.
    for sh in [*lines, *markers, *dates, *texts]:
        x, y, w, h = _box_in(sh)
        assert x >= -0.01 and y >= -0.01 and x + w <= D.W + 0.01 and y + h <= D.H - 0.55 + 0.02

    # Marker centers are evenly spaced and run LTR or RTL.
    cxs = [Emu(m.left + m.width // 2).inches for m in markers]
    diffs = [cxs[i + 1] - cxs[i] for i in range(n - 1)]
    if rtl:
        assert all(df < 0 for df in diffs), cxs
    else:
        assert all(df > 0 for df in diffs), cxs
    assert max(abs(abs(df) - abs(diffs[0])) for df in diffs) < 0.01, diffs

    # Horizontal line spans from first marker center to last marker center, vertically centered on markers.
    lx, ly, lw, lh = _box_in(lines[0])
    assert abs(lx - min(cxs)) < 0.02 and abs((lx + lw) - max(cxs)) < 0.02
    line_cy = ly + lh / 2
    for m in markers:
        _, my, _, mh = _box_in(m)
        assert abs((my + mh / 2) - line_cy) < 0.01

    # Dates sit above markers (bold), texts sit below markers, no two textboxes overlap.
    for dt_sh, m, tx_sh in zip(dates, markers, texts):
        dx, dy, dw, dh = _box_in(dt_sh)
        _, my, _, mh = _box_in(m)
        tx, ty, tw, th = _box_in(tx_sh)
        assert dy + dh <= my + 0.005
        assert ty >= my + mh - 0.005
        assert all(r.font.bold for r in dt_sh.text_frame.paragraphs[0].runs)
        assert all(r.font.bold for r in tx_sh.text_frame.paragraphs[0].runs)
    all_text_boxes = [_box_in(sh) for sh in [*dates, *texts]]
    for i, a in enumerate(all_text_boxes):
        for b in all_text_boxes[i + 1:]:
            assert not _overlap(a, b), (a, b)


def test_timeline_faults_for_too_many_items_and_long_word(tmp_path):
    # More than seven items triggers a page fault.
    d = Deck()
    p = d.page("Eight milestones crowd one line", source="Plan, 2027")
    eight = [(f"M{i} 2027", f"Step {i}", "Short note") for i in range(1, 9)]
    p.timeline(p.body, *eight)
    faults = d.save(tmp_path / "tl_eight.pptx")
    assert any("seven" in msg.lower() for _, msg in faults), faults

    # A column too narrow for its longest word triggers a page fault.
    d2 = Deck()
    p2 = d2.page("Long words break inside narrow columns", source="Plan, 2027")
    items = [
        ("Jan 2027", "Kickoff", "Start work"),
        ("Mar 2027", "Reconceptualisation", "Major change"),
        ("May 2027", "Build", "Run tests"),
        ("Jul 2027", "Check", "Verify output"),
        ("Sep 2027", "Launch", "Go live"),
        ("Nov 2027", "Review", "Check results"),
        ("Jan 2028", "Close", "Wrap up"),
    ]
    p2.timeline(p2.body, *items)
    faults2 = d2.save(tmp_path / "tl_long.pptx")
    assert any("narrow" in msg.lower() or "wide" in msg.lower() for _, msg in faults2), faults2


def test_timeline_shrinks_type_overflow_and_checks_figures(tmp_path):
    # Figure check sees timeline words via _slide_texts.
    d = Deck()
    d.figures({"budget": "EUR 1.2m"})
    p = d.page("Key milestones through 2027", source="Plan, 2027")
    top, bot = p.body.rows(1, 1)
    p.timeline(top,
               ("Jan 2027", "Approve", "Budget of EUR 1.2m"),
               ("Jun 2027", "Lease ends", "Penalty of EUR 9.5m", "key"),
               ("Dec 2027", "Handover", "Final inspection"))
    p.bullets(bot,
              "All dates reflect the signed heads of terms with the landlord",
              "Deposit release follows the joint December walkthrough",
              "Site security stays active until keys are signed over",
              head="Notes")
    d.save(tmp_path / "tl_fig.pptx")
    assert any("9.5m" in msg for _, msg in d.notes), d.notes
    assert not any("1.2m" in msg for _, msg in d.notes), d.notes

    # Tight slide drops timeline type from BODY to MIN.
    d2 = Deck()
    p2 = d2.page("Dense page forces smaller timeline text", source="Plan, 2027")
    top2, bot2 = p2.body.rows(1, 2)
    p2.timeline(top2, *_timeline_items(5))
    p2.bullets(bot2, *[f"Operational requirement number {i} that adds vertical lines to fill the body box tightly across the entire page width and wrap cleanly." for i in range(1, 7)], head="Details")
    d2.save(tmp_path / "tl_tight.pptx")
    dates = [sh for sh in Presentation(str(tmp_path / "tl_tight.pptx")).slides[0].shapes if sh.name == "Timeline date"]
    assert dates[0].text_frame.paragraphs[0].runs[0].font.size.pt == MIN

    # Overflowing slide with timeline reports a height fault.
    d3 = Deck()
    p3 = d3.page("Overflowing timeline slide", source="Plan, 2027")
    t3, b3 = p3.body.rows(1, 2)
    p3.timeline(t3, *_timeline_items(5))
    p3.bullets(b3, *[f"Long operational requirement {i} explaining every detail of the facility transition so the slide clearly runs past the bottom margin." for i in range(1, 12)], head="Overflow")
    faults3 = d3.save(tmp_path / "tl_over.pptx")
    assert any("more than fits" in msg for _, msg in faults3), faults3


# --------------------------------------------------------------------------------------------------- drawn pages
def test_drawn_compare_and_timeline_ltr_and_rtl(tmp_path):
    # 1. Compare LTR
    d1 = Deck()
    d1._hue = lambda name: {"Keep lease": D.TC.ACCENT_6, "Move West": MAIN, "Buy site": MARK}.get(name)
    p1 = d1.page("Moving to West Park saves EUR 0.3m a year with room to grow", source="Property review, June 2027")
    p1.compare(p1.body, ["Keep lease", "Move West", "Buy site"], [
        ("Upfront cost", "EUR 0.2m", "EUR 0.4m", "EUR 3.8m"),
        ("Annual rent", "EUR 0.9m", "EUR 0.6m", "None"),
        ("Five-year cash out", "EUR 4.7m", "EUR 3.4m", "EUR 4.1m"),
        ("Lead time", "Immediate", "6 months", "14 months"),
        ("Capacity headroom", "Tight", "35% spare", "50% spare"),
        ("Exit flexibility", "Low", "3-year break", "Resale needed"),
        ("Fit-out risk", "Minimal", "Low, turnkey", "High, structural"),
    ], title="Site decision matrix", pick="Move West")
    f1 = tmp_path / "compare_ltr.pptx"
    assert d1.save(f1) == []
    _render_first_page(f1, tmp_path / "compare_ltr.png", tmp_path)

    # 2. Compare RTL
    d2 = Deck(rtl=True)
    p2 = d2.page("الانتقال غرباً يوفر 0.3 مليون سنوياً مع مساحة للتوسع", source="مراجعة العقارات، يونيو 2027")
    p2.compare(p2.body, ["الإبقاء على المقر", "الانتقال غرباً", "شراء الموقع"], [
        ("التكلفة الأولية", "0.2 مليون", "0.4 مليون", "3.8 مليون"),
        ("الإيجار السنوي", "0.9 مليون", "0.6 مليون", "لا يوجد"),
        ("إجمالي خمس سنوات", "4.7 مليون", "3.4 مليون", "4.1 مليون"),
        ("مدة التنفيذ", "فورية", "6 أشهر", "14 شهراً"),
        ("مساحة التوسع", "محدودة", "فائض 35%", "فائض 50%"),
        ("مرونة الخروج", "منخفضة", "شرط 3 سنوات", "بيع الأصل"),
        ("مخاطر التجهيز", "طفيفة", "منخفضة", "مرتفعة"),
    ], title="مقارنة الخيارات", pick="الانتقال غرباً")
    f2 = tmp_path / "compare_rtl.pptx"
    assert d2.save(f2) == []
    _render_first_page(f2, tmp_path / "compare_rtl.png", tmp_path)

    # 3. Timeline LTR
    d3 = Deck()
    p3 = d3.page("Notice in March 2027 unlocks a clean handover by January 2028", source="Transition plan, 2027")
    top3, bot3 = p3.body.rows(1, 1)
    p3.timeline(top3,
                ("Jan 2027", "Board sign-off", "Approve budget and site lease"),
                ("Mar 2027", "Lease notice", "Deadline for break clause", "key"),
                ("Jul 2027", "Fit-out works", "Power, racks and dock doors"),
                ("Oct 2027", "Parallel run", "Test orders across both sites"),
                ("Jan 2028", "Handover", "Close old depot cleanly"))
    l3, r3 = bot3.cols(1, 1)
    p3.bullets(l3,
               "Break notice must be served in writing by 31 March 2027",
               "Parallel run protects Q4 seasonal shipments without overtime",
               "Fit-out deposit of EUR 0.4m is covered from operating cash",
               head="Key dependencies")
    p3.bullets(r3,
               "Fixed-price fit-out contract caps capital overrun risk",
               "Two-weekend stock transfer keeps customer lead times intact",
               "Joint dilapidation sign-off in December secures deposit return",
               head="Risk controls")
    f3 = tmp_path / "timeline_ltr.pptx"
    assert d3.save(f3) == []
    _render_first_page(f3, tmp_path / "timeline_ltr.png", tmp_path)

    # 4. Timeline RTL
    d4 = Deck(rtl=True)
    p4 = d4.page("الإخطار في مارس 2027 يضمن تسليماً سلساً بحلول يناير 2028", source="خطة الانتقال، 2027")
    top4, bot4 = p4.body.rows(1, 1)
    p4.timeline(top4,
                ("يناير 2027", "اعتماد المجلس", "الموافقة على الميزانية"),
                ("مارس 2027", "إخطار الإخلاء", "آخر موعد لشرط الإنهاء", "key"),
                ("يوليو 2027", "تجهيز الموقع", "الكهرباء والرفوف والأرصفة"),
                ("أكتوبر 2027", "تشغيل موازٍ", "اختبار الشحن قبل النقل"),
                ("يناير 2028", "تسليم المقر", "إغلاق المستودع القديم"))
    l4, r4 = bot4.cols(1, 1)
    p4.bullets(l4,
               "يجب تسليم إخطار الإنهاء خطياً قبل 31 مارس 2027",
               "التشغيل الموازي يحمي شحنات الموسم دون توقف",
               "تكلفة التجهيز مغطاة بالكامل من السيولة التشغيلية",
               head="الضوابط الأساسية")
    p4.bullets(r4,
               "عقد التجهيز بسعر ثابت يحد من مخاطر تجاوز الميزانية",
               "نقل المخزون خلال عطلتين يحافظ على مواعيد التسليم",
               "الفحص المشترك في ديسمبر يضمن استرداد مبلغ التأمين",
               head="إدارة المخاطر")
    f4 = tmp_path / "timeline_rtl.pptx"
    assert d4.save(f4) == []
    _render_first_page(f4, tmp_path / "timeline_rtl.png", tmp_path)
