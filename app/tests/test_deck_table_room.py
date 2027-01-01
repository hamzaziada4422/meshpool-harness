"""Table type uses the room on its own page."""
import sys
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.util import Inches

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP / "defaults" / "skills" / "slides"))
from deck import BODY, HEAD_LOW, MID, MIN, TABLE, TABLE_MID, Deck  # noqa: E402


def _rows(count):
    return [["Bay", "Crates"], *[[f"Bay {i}", str(21 + i)] for i in range(1, count + 1)]]


def _table_and_words(d, count):
    p = d.page("Stock moved to the upper bays", source="Stock tally")
    top, bottom = p.body.rows(1, 1)
    p.table(top, _rows(count), title="Crates by bay")
    p.text(bottom, "Use the upper racks first.", "Leave the lower racks clear.", head="Loading order")
    return p


def _crowded_deck():
    d = Deck()
    _table_and_words(d, 19)
    return d


def _save(d, tmp_path):
    path = tmp_path / "stock.pptx"
    d.save(path)
    return Presentation(str(path)).slides


def _sizes(sh):
    frames = [c.text_frame for c in sh.table.iter_cells()] if sh.has_table else [sh.text_frame] if sh.has_text_frame else []
    return {r.font.size.pt for f in frames for p in f.paragraphs for r in p.runs if r.font.size is not None}


def _layout(slide):
    return [(sh.name, sh.left, sh.top, sh.width, sh.height, tuple(sorted(_sizes(sh)))) for sh in slide.shapes]


def _tables(slide):
    return [sh for sh in slide.shapes if sh.has_table]


def _grid(table):
    return [c.width for c in table.columns], [r.height for r in table.rows]


# Geometry in EMUs from the original saved slides.
PAGE_SHAPES = [
    ("Title 1", 548640, 411480, 11094415, 731519, ()),
    ("Slide Number Placeholder 4", 11094415, 6382512, 548640, 256032, ()),
    ("Source", 548640, 6355080, 10362895, 310896, (10,)),
]


def test_small_table_uses_the_largest_size_despite_the_crowded_page(tmp_path):
    d = _crowded_deck()
    p = d.page("Five bays hold the new stock", source="Stock tally")
    p.table(p.body, _rows(5))
    _, light = _save(d, tmp_path)
    assert any(n == 1 and "more than fits" in msg for n, msg in d.faults)
    assert not [msg for n, msg in d.faults if n == 2]
    assert [_sizes(sh) for sh in _tables(light)] == [{TABLE}]


def test_crowded_page_keeps_its_original_sizes_and_positions(tmp_path):
    d = _crowded_deck()
    p = d.page("Five bays hold the new stock", source="Stock tally")
    p.table(p.body, _rows(5))
    full, _ = _save(d, tmp_path)
    assert _layout(full) == PAGE_SHAPES + [
        ("Heading", 548640, 1001268, 11094415, 243840, (16,)),
        ("Table", 548640, 1327404, 11094415, 6005779, (12,)),
        ("Text", 548640, 7979359, 11094415, 528320, (14,)),
        ("Heading", 548640, 7653223, 11094415, 243840, (16,)),
    ]
    assert _grid(_tables(full)[0].table) == ([4877054, 6217361], [237744] + [303580] * 19)


def test_table_grows_above_words_at_the_deck_size(tmp_path):
    d = _crowded_deck()
    p = _table_and_words(d, 5)
    slide = _save(d, tmp_path)[1]
    table, = _tables(slide)
    text = next(sh for sh in slide.shapes if sh.name == "Text")
    table_head, text_head = [sh for sh in slide.shapes if sh.name == "Heading"]
    assert _sizes(text) == {MID}
    assert _sizes(table_head) == _sizes(text_head) == {HEAD_LOW}
    assert table_head.top + table_head.height <= table.top
    assert table.top + table.height <= text_head.top
    assert text_head.top + text_head.height <= text.top
    assert text.top + text.height <= Inches(p.body.y + p.body.h)
    assert _sizes(table) == {TABLE}


@pytest.mark.parametrize("count, expected", [(5, TABLE), (9, TABLE_MID)])
def test_two_tables_share_the_largest_size_that_fits_both(tmp_path, count, expected):
    d = _crowded_deck()
    p = d.page("Crates are split between racks", source="Stock tally")
    top, bottom = p.body.rows(1, 1)
    p.table(top, _rows(2))
    p.table(bottom, _rows(count))
    first, second = _tables(_save(d, tmp_path)[1])
    assert first.top + first.height <= second.top
    assert second.top + second.height <= Inches(p.body.y + p.body.h)
    assert _sizes(first) == _sizes(second) == {expected}


def test_deck_at_step_zero_keeps_its_original_sizes_and_positions(tmp_path):
    d = Deck()
    _table_and_words(d, 5)
    slide = _save(d, tmp_path)[0]
    assert d.faults == []
    assert _layout(slide) == PAGE_SHAPES + [
        ("Heading", 548640, 1001268, 11094415, 274320, (18,)),
        ("Table", 548640, 1357884, 11094415, 3284220, (16,)),
        ("Text", 548640, 5318760, 11094415, 853439, (BODY,)),
        ("Heading", 548640, 4962144, 11094415, 274320, (18,)),
    ]
    assert _grid(_tables(slide)[0].table) == ([4460295, 6634120], [316992] + [593445] * 5)


def test_table_with_a_shape_drawn_by_the_script_keeps_its_size_and_position(tmp_path):
    d = _crowded_deck()
    p = d.page("Stock is ready to load", source="Stock tally")
    p.table(p.body, _rows(5))
    p.slide.shapes.add_textbox(Inches(10), Inches(0.5), Inches(1), Inches(0.3)).text = "Checked"
    table, = _tables(_save(d, tmp_path)[1])
    assert (table.left, table.top) == (Inches(p.body.x), Inches(p.body.y))
    assert _sizes(table) == {TABLE_MID}


def test_tables_keep_one_size_when_parts_overlap_in_one_column(tmp_path):
    d = _crowded_deck()
    p = d.page("Both racks are ready to load", source="Stock tally")
    left, right = p.body.cols(1, 1)
    p.table(left, _rows(5))
    p.text(left, "Leave the lower racks clear.")
    p.table(right, _rows(5))
    first, second = _tables(_save(d, tmp_path)[1])
    assert any(n == 2 and "overlap" in msg for n, msg in d.faults)
    assert _sizes(first) == _sizes(second) == {TABLE_MID}


@pytest.mark.parametrize("beside, expected", [(True, TABLE), (False, TABLE_MID)])
def test_table_leaves_the_chart_its_least_height(tmp_path, beside, expected):
    d = _crowded_deck()
    p = d.page("The upper racks hold more crates", source="Stock tally")
    chart_box, table_box = p.body.cols(1, 1) if beside else p.body.rows(1, 1)
    p.bars(chart_box, ["Upper", "Lower"], {"Crates": [38, 24]}, title="Crates by rack")
    p.table(table_box, _rows(7))
    slide = _save(d, tmp_path)[1]
    chart = next(sh for sh in slide.shapes if sh.has_chart)
    table, = _tables(slide)
    assert chart.height >= Inches(1.7)
    if beside:
        assert chart.left + chart.width <= table.left
    else:
        assert chart.top + chart.height <= table.top
    assert max(chart.top + chart.height, table.top + table.height) <= Inches(p.body.y + p.body.h)
    assert _sizes(table) == {expected}


def test_table_can_take_the_middle_size_when_the_words_need_the_smallest(tmp_path):
    d = Deck()
    p = d.page("The upper bays have stock ready", source="Stock tally")
    top, bottom = p.body.rows(1, 1)
    p.table(top, _rows(5), title="Crates by bay")
    p.bullets(bottom, *[f"Bay {i} needs a clear aisle." for i in range(1, 9)])
    slide = _save(d, tmp_path)[0]
    table, = _tables(slide)
    text = next(sh for sh in slide.shapes if sh.name == "Text")
    assert d.faults == []
    assert _sizes(text) == {MIN}
    assert table.top + table.height <= text.top
    assert text.top + text.height <= Inches(p.body.y + p.body.h)
    assert _sizes(table) == {TABLE_MID}
