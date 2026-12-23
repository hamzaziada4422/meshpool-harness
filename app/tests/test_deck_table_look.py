"""How a table looks on the page (swarm item TABLES): room at the edges, a key for shading, honest shades, rules that run
the whole width, dashes with a reason, status marks, in-cell bars, long tables and Arabic tables. One deck is drawn once
and read back from the file; nothing here needs LibreOffice or a model.
"""
import colorsys
import copy
import re
import sys
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.enum.text import PP_ALIGN
from pptx.oxml.ns import qn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engines.forge import table_check as TC  # noqa: E402

IN = 914400
CROPS = ["Maize", "Cotton", "Wheat", "Olives", "Tomatoes", "Citrus", "Grapes", "Almonds"]
MARKETS = ["Austria", "Belgium", "Czechia", "Denmark", "Finland", "France", "Germany", "Greece", "Ireland", "Italy",
           "Netherlands", "Poland", "Portugal", "Spain", "Sweden"]


def _page(title, columns, rows, takeaway="The first line leads", **table):
    return {"archetype": "table_focus", "title": title, "subtitle": "Figures for 2025", "source": {"text": "Accounts"},
            "takeaway": {"text": takeaway}, "table": {"columns": columns, "rows": rows, **table}}


# Each page is found again by the first heading of its table, so every one of these is different.
PAGES = [
    # shading in the last column, a highlighted row that shares its value with another, a total
    _page("Grapes earn the most from a cubic metre of water", ["Crop", "Area (ha)", "Water (Mm3)", "Value per m3 ($)"],
          [[c, a, w, v] for c, a, w, v in zip(CROPS, ["390", "210", "330", "180", "70", "90", "85", "40"],
                                              ["46.2", "29.4", "18.9", "12.6", "10.5", "8.4", "6.3", "4.2"],
                                              ["0.20", "0.95", "0.22", "0.95", "1.60", "1.10", "1.85", "1.40"])]
          + [["Total", "1,395", "136.5", "0.58"]],
          highlight_rows=[1], total_row=True, heat={"3": [.20, .95, .22, .95, 1.6, 1.1, 1.85, 1.4]}),
    # two values that are almost the same beside two that are far apart
    _page("Rail is the quickest way to the port", ["Route", "Trips", "Delay (minutes)"],
          [["Rail", "310", "10.0"], ["Coast road", "280", "10.1"], ["Hill road", "150", "24.0"], ["Ferry", "90", "40.0"]],
          heat={"2": [10.0, 10.1, 24.0, 40.0]}),
    _page("Value per share stays above $18 in every case", ["Growth / WACC", "7.0%", "8.0%", "9.0%"],
          [["1.0%", "24.1", "20.8", "18.2"], ["2.0%", "28.3", "24.0", "20.6"], ["3.0%", "33.0", "27.4", "23.2"]],
          heat_grid={"center": 24.0, "base": [1, 1]}),
    # a figure beside words, a blank among the figures and one among the words
    _page("Two of five clinics miss the target", ["Clinic", "Patients", "Seen in time", "Target", "Site"],
          [["Northgate", "4,210", "91%", "95%", "City"], ["Riverside", "3,870", "96%", "95%", "City"],
           ["Old Town", "2,940", "88%", "95%", ""], ["Harbour", "2,115", "97%", "", "Coast"],
           ["Hillside", "1,480", "95%", "95%", "Coast"]], highlight_rows=[2]),
    # one owner of five is missing
    _page("Five jobs open the new library", ["Job", "Budget ($k)", "Owner"],
          [["Shelves", "40", "Amal Said"], ["Lights", "22", "Tom Reyes"], ["Signs", "9", ""],
           ["Paint", "14", "Ines Costa"], ["Moving", "31", "Lena Vogt"]]),
    # most owners are missing: the column goes, the four names it had stay on the page
    _page("Nine rooms reopen in the spring", ["Room", "Floor", "Owner"],
          [["Hall", "1", "Amal Said"], ["Studio", "1", "Tom Reyes"], ["Gallery", "2", "Ines Costa"],
           ["Archive", "3", "Lena Vogt"], ["Cafe", "1", ""], ["Shop", "1", ""], ["Office", "2", ""],
           ["Lab", "3", ""], ["Store", "3", ""]]),
    _page("Two of six workstreams are in trouble", ["Workstream", "Progress", "Status", "What is needed"],
          [["Data", "72%", "Green", "Nothing"], ["Payments", "41%", "Red", "A second supplier"],
           ["Mobile", "55%", "Amber", "A fixed scope"], ["Training", "80%", "Green", "Nothing"],
           ["Contact centre", "35%", "Red", "Twelve agents"], ["Security", "50%", "Amber", "An outside tester"]],
          highlight_rows=[1]),
    _page("Pharmacy checks gain the most years of life", ["Programme", "Years gained"],
          [["Pharmacy checks", "4.8"], ["School vaccination", "3.6"], ["Screening vans", "2.4"], ["Extra beds", "1.2"]],
          bars=[1], keep_table=True),
    _page("Income covers both kinds of cost", ["Line item", "2024", "2025"],
          [["Schools", "120.0", "131.0"], ["Libraries", "40.0", "44.0"], ["Subtotal", "160.0", "175.0"],
           ["Roads", "80.0", "82.0"], ["Total", "240.0", "257.0"]], total_row=True),
    _page("Alder is cheaper than its peers on both measures", ["Company", "2025E", "2026E", "2025E", "2026E"],
          [["Alder", "9.8x", "8.9x", "14.1x", "12.6x"], ["Birch", "12.4x", "11.2x", "18.3x", "16.0x"],
           ["Cedar", "11.7x", "10.8x", "17.2x", "15.5x"]],
          groups=[{"label": "EV / EBITDA", "span": 2}, {"label": "P / E", "span": 2}]),
    _page("Germany and France lead fifteen markets", ["Market", "Sales ($M)", "Growth (%)"],
          [[m, str(20 + 7 * i), f"{1.5 + i * .3:.1f}"] for i, m in enumerate(MARKETS)]),
    {**_page("الرياض تحقق أعلى مبيعات بين المناطق", ["المنطقة", "المبيعات", "النمو (%)"],
             [["الرياض", "420", "12.4"], ["جدة", "310", "8.1"], ["الدمام", "190", ""], ["أبها", "85", "2.2"]],
             takeaway="الرياض في المقدمة"), "subtitle": "المبيعات حسب المنطقة", "source": {"text": "الحسابات"}},
]


class Page:
    def __init__(self, slide, table, theme):
        self.slide, self.shape, self.table, self.theme = slide, table, table.table, theme
        self.cells = [list(r.cells) for r in self.table.rows]
        self.head = next(i for i, r in enumerate(self.cells) if r[0].text.strip())     # past a row of group headings
        self.body = self.cells[self.head + 1:]

    def row(self, label):
        return next(r for r in self.body if any(c.text == label for c in (r[0], r[-1])))

    def words(self):
        """What the page says outside its table: shape by shape."""
        return [sh.text_frame.text for sh in self.slide.shapes if sh.has_text_frame and sh.text_frame.text.strip()]


def _shade(cell, theme):
    """A cell's fill as the reader sees it, (r, g, b), or None."""
    fill = cell._tc.tcPr.find(qn("a:solidFill")) if cell._tc.tcPr is not None else None
    if fill is None:
        return None
    c = fill[0]
    hexv = c.get("val") if c.tag == qn("a:srgbClr") else theme[{"bg1": "lt1", "bg2": "lt2", "tx1": "dk1", "tx2": "dk2"}.get(c.get("val"), c.get("val"))]
    rgb = [int(hexv[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    h, light, s = colorsys.rgb_to_hls(*rgb)
    mod, off = c.find(qn("a:lumMod")), c.find(qn("a:lumOff"))
    light = light * (int(mod.get("val")) / 1e5 if mod is not None else 1) + (int(off.get("val")) / 1e5 if off is not None else 0)
    return tuple(round(v * 255) for v in colorsys.hls_to_rgb(h, min(1, light), s))


def _line(cell, side):
    """The colour slot of one edge of a cell, None when no line is drawn there."""
    ln = cell._tc.tcPr.find(qn(f"a:{side}")) if cell._tc.tcPr is not None else None
    clr = ln.find(f"{qn('a:solidFill')}/*") if ln is not None and int(ln.get("w") or 12700) else None
    return clr.get("val") if clr is not None else None


def _dark(slot):
    return slot in ("tx1", "dk1", "tx2", "dk2", "accent1")


@pytest.fixture(scope="module")
def deck(tmp_path_factory):
    from engines.forge.component import target_theme
    from engines.forge.render import render
    out = tmp_path_factory.mktemp("tables") / "deck.pptx"
    r = render(copy.deepcopy(PAGES), str(out), density="balanced")
    assert not r.get("errors"), r["errors"]
    pages = {}
    for sl in Presentation(str(out)).slides:
        for sh in sl.shapes:
            if getattr(sh, "has_table", False) and sh.has_table:
                p = Page(sl, sh, target_theme(sl))
                first = p.cells[p.head][0].text if p.cells[p.head][0].text != "النمو (%)" else p.cells[p.head][-1].text
                pages.setdefault(first, []).append(p)
    return pages


# ------------------------------------------------------------------------------------------------ room
def test_words_and_figures_stand_off_the_edge_of_a_coloured_cell(deck):
    """09 slide 4: the last column's figures touched the edge of their shade, and the marked row's name the edge of
    its tint."""
    tight = []
    for name, pages in deck.items():
        for p in pages:
            for r in p.body:
                for c in r:
                    shade = _shade(c, p.theme)
                    side = c.margin_right if c.text_frame.paragraphs[0].alignment == PP_ALIGN.RIGHT else c.margin_left
                    if c.text.strip() and shade and min(shade) < 254 and side < 0.07 * IN:
                        tight.append((name, c.text, round(side / IN, 2)))
    assert not tight, tight


def test_a_column_of_words_keeps_clear_of_the_figures_before_it(deck):
    """03, 06 and 10: "8.3%  Medium" stood 0.2 in apart and read as one cell."""
    close = []
    for name, pages in deck.items():
        for p in pages:
            for a, b in zip(p.cells[p.head], p.cells[p.head][1:]):
                if a.text_frame.paragraphs[0].alignment == PP_ALIGN.RIGHT and b.text_frame.paragraphs[0].alignment in (PP_ALIGN.LEFT, None):
                    gap = (a.margin_right + b.margin_left) / IN
                    if gap < 0.32:
                        close.append((name, a.text, b.text, round(gap, 2)))
    assert not close, close


# ------------------------------------------------------------------------------------------------ shading
@pytest.mark.parametrize("name", ["Crop", "Growth / WACC"])
def test_a_shaded_table_says_what_its_shades_mean(deck, name):
    p = deck[name][0]
    said = [t for t in p.words() if re.search(r"(?i)\b(darker|lighter|dark|light|shad\w+|higher|lower|highest|lowest|above|below)\b", t)
            and "every case" not in t]
    assert said, p.words()


def test_the_marked_row_keeps_its_shade(deck):
    """Cotton (marked) and Olives (not) both earn $0.95: one value, one shade."""
    p = deck["Crop"][0]
    assert _shade(p.row("Cotton")[3], p.theme) == _shade(p.row("Olives")[3], p.theme)


def test_shades_follow_the_values_and_not_their_rank(deck):
    """10.0 and 10.1 are the same to a reader; four even bands by rank gave them two shades, and 12.8% and 12.9% too
    (03 slide 7)."""
    p = deck["Route"][0]
    rail, coast, hill, ferry = (_shade(p.row(x)[2], p.theme) for x in ("Rail", "Coast road", "Hill road", "Ferry"))
    assert sum(abs(a - b) for a, b in zip(rail, coast)) < 12, (rail, coast)
    assert sum(rail) > sum(hill) > sum(ferry), (rail, hill, ferry)


def test_a_sensitivity_grid_shows_how_far_below_the_base_a_cell_is(deck):
    """$18.2 is nearly as far below the base of $24 as $28.3 is above it; it was as pale as $23.2 beside it."""
    p = deck["Growth / WACC"][0]
    low, near = _shade(p.body[0][3], p.theme), _shade(p.body[2][3], p.theme)
    assert sum(abs(a - b) for a, b in zip(low, near)) > 90, (low, near)


# ------------------------------------------------------------------------------------------------ rules and totals
def test_the_rules_of_a_table_run_its_whole_width(deck):
    """White gutters between shaded cells wiped out the heading's rule above them and the total's rule under them."""
    broken = []
    for name in ("Crop", "Route"):
        p = deck[name][0]
        for ci, c in enumerate(p.body[0]):
            if _line(c, "lnT") == "bg1" or not _line(p.cells[p.head][ci], "lnB"):
                broken.append((name, "under the headings", p.cells[p.head][ci].text))
        for ci, c in enumerate(p.body[-1]):
            if not _dark(_line(c, "lnB")):
                broken.append((name, "at the foot", p.cells[p.head][ci].text, _line(c, "lnB")))
    assert not broken, broken


@pytest.mark.parametrize("name,label", [("Crop", "Total"), ("Line item", "Total"), ("Line item", "Subtotal")])
def test_a_total_stands_under_a_rule_and_is_bold(deck, name, label):
    p = deck[name][0]
    i = next(i for i, r in enumerate(p.body) if r[0].text == label)
    assert all(run.font.bold for c in p.body[i] for run in c.text_frame.paragraphs[0].runs), "figures not bold"
    over = [_line(c, "lnT") if _dark(_line(c, "lnT")) else _line(up, "lnB") for c, up in zip(p.body[i], p.body[i - 1])]
    assert all(_dark(x) for x in over), over


def test_two_groups_of_columns_do_not_share_one_line(deck):
    """The rule under "EV / EBITDA" ran on into the rule under "P / E": the reader cannot see where a group ends."""
    p = deck["Company"][0]
    top = p.cells[0]
    ends = next(i for i, c in enumerate(top) if c.text == "P / E")
    gap = (not _line(top[ends - 1], "lnB")) or "bg1" in (_line(top[ends], "lnL"), _line(top[ends - 1], "lnR"), _line(top[ends - 2], "lnR"))
    assert gap, [(_line(c, "lnB"), _line(c, "lnL"), _line(c, "lnR")) for c in top]


# ------------------------------------------------------------------------------------------------ gaps
def test_no_cell_is_left_empty(deck):
    blank = [(name, p.cells[p.head][ci].text, r[0].text) for name, pages in deck.items() for p in pages
             for r in p.body for ci, c in enumerate(r) if not c.text.strip()]
    assert not blank, blank


@pytest.mark.parametrize("name,words", [("Clinic", r"^[–-]\s+\w"), ("المنطقة", r"^[–-]\s+[\u0600-\u06ff]")])
def test_a_dash_is_explained_once_in_the_language_of_the_slide(deck, name, words):
    p = deck[name][0]
    lines = [ln.strip() for t in p.words() for ln in t.splitlines()]
    assert len([ln for ln in lines if re.search(words, ln)]) == 1, lines


def test_one_missing_owner_does_not_cost_the_other_four(deck):
    p = deck["Job"][0]
    assert [c.text for c in p.cells[p.head]] == ["Job", "Budget ($k)", "Owner"]
    assert [r[2].text for r in p.body] == ["Amal Said", "Tom Reyes", "–", "Ines Costa", "Lena Vogt"]


def test_the_note_for_a_dropped_column_names_everyone_it_had(deck):
    """The note stopped after three names: the fourth was on no part of the page."""
    p = deck["Room"][0]
    said = " ".join(p.words() + [c.text for r in p.body for c in r])
    assert [n for n in ("Amal Said", "Tom Reyes", "Ines Costa", "Lena Vogt") if n not in said] == []


# ------------------------------------------------------------------------------------------------ marks and bars
def _marks(p, r, ci):
    """Every colour that marks one cell: its fill, its text, and any shape drawn inside it."""
    c = p.body[r][ci]
    x0 = p.shape.left + sum(col.width for col in list(p.table.columns)[:ci])
    y0 = p.shape.top + sum(row.height for row in list(p.table.rows)[:p.head + 1 + r])
    x1, y1 = x0 + p.table.columns[ci].width, y0 + p.table.rows[p.head + 1 + r].height
    out = {("text", el.get("val")) for el in c._tc.iter(qn("a:schemeClr"), qn("a:srgbClr")) if el.getparent().getparent().tag == qn("a:rPr")}
    for sh in p.slide.shapes:
        if sh.shape_id != p.shape.shape_id and sh.width and x0 <= sh.left + sh.width / 2 <= x1 and y0 <= sh.top + sh.height / 2 <= y1:
            out |= {("mark", el.get("val")) for el in sh._element.iter(qn("a:schemeClr"), qn("a:srgbClr"))}
    return out


def test_a_status_word_carries_a_mark_in_its_own_colour(deck):
    """10 slide 5 printed "Red" in blue and "Amber" in black. The word stays: colour is never the only sign."""
    p = deck["Workstream"][0]
    ci = [c.text for c in p.cells[p.head]].index("Status")
    by = {}
    for i, r in enumerate(p.body):
        assert r[ci].text.split()[-1] in ("Green", "Amber", "Red"), r[ci].text
        by.setdefault(r[ci].text.split()[-1], []).append(_marks(p, i, ci))
    own = {w: set.intersection(*m) for w, m in by.items()}                # on every cell with that word
    others = {w: set.union(*(x for v, m in by.items() if v != w for x in m)) for w in by}
    assert all(own[w] - others[w] for w in by), by


def test_a_column_can_carry_bars_as_long_as_its_figures(deck):
    """"bars": [column] draws each figure's bar in its cell, native: a hard stop in the cell's fill, or a shape named
    "Cell bar ..." over it."""
    p = deck["Programme"][0]
    got = []
    y = p.shape.top + sum(r.height for r in list(p.table.rows)[:p.head + 1])
    for i, r in enumerate(p.body):
        stops = [int(g.get("pos")) for g in r[1]._tc.tcPr.iter(qn("a:gs"))] if r[1]._tc.tcPr is not None else []
        h = p.table.rows[p.head + 1 + i].height
        bar = [sh.width for sh in p.slide.shapes if (sh.name or "").startswith("Cell bar") and y <= sh.top + sh.height / 2 <= y + h]
        y += h
        mid = [s for s in stops if 0 < s < 100000]
        got.append(bar[0] if bar else mid[0] if mid else 0)
        assert r[1].text == ["4.8", "3.6", "2.4", "1.2"][i]               # the figure stays
    assert got[0] and [round(g / got[0], 2) for g in got] == [1.0, 0.75, 0.5, 0.25], got


# ------------------------------------------------------------------------------------------------ long and Arabic tables
def test_fifteen_rows_are_all_on_the_page(deck):
    """A slide holds 15 rows (P40), but the balanced setting cut a table at 12: Portugal, Spain and Sweden went to the
    notes under a title that says fifteen markets."""
    shown = [r[0].text for p in deck["Market"] for r in p.body]
    assert shown == MARKETS


def test_an_arabic_table_starts_on_the_right(deck):
    """The names of the rows stood in the leftmost column. PowerPoint turns a table with rtl="1" around, LibreOffice (our
    pictures and PDFs) does not, so the columns may also be written in reverse; one of the two, never both."""
    p = deck["المنطقة"][0]
    heads = [c.text for c in p.cells[p.head]]
    turned = p.table._tbl.tblPr.get("rtl") in ("1", "true")
    assert (heads[0] if turned else heads[-1]) == "المنطقة", (turned, heads)


# ------------------------------------------------------------------------------------------------ the checker
SPEND = TC.Grid(["Item", "Amount ($)", "Share (%)", "Change on 2024 (%)"],
                [["Housing", "1,520", "47.5", "4.1"], ["Food", "960", "30.0", "6.8"], ["Transport", "720", "22.5", "-1.2"],
                 ["Total", "3,200", "100.0", "3.6"]])


def test_a_change_or_a_figure_per_unit_is_not_added_up():
    """P38 told the writer to replace a right total: 3.6% growth with 9.7, 0.48 dollars per m3 with 1.40."""
    assert TC.totals(SPEND) == []
    water = TC.Grid(["Crop", "Water (Mm3)", "Income per m3 ($)"],
                    [["Maize", "46.2", "0.21"], ["Cotton", "29.4", "0.34"], ["Olives", "12.6", "0.85"], ["Total", "88.2", "0.34"]])
    assert TC.totals(water) == []


def test_columns_that_name_their_own_units_are_checked_down_and_not_across():
    """A first heading "Item" made P39 compare dollars with percentages in one row ("1,520" beside "47.5")."""
    assert TC.formats(SPEND) == []
