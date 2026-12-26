"""On an Arabic page every box is mirrored, and so is what its words keep clear of. Turned twice, it stands as it was, and the
"01" of a list lay over the text of its line."""
import copy

from pptx import Presentation

from engines.forge.render import render

PAGE = {"archetype": "bar_takeaway", "layout": "chart", "title": "الإيرادات ترتفع كل عام", "title_prov": ["F1"], "takeaway": {"text": "النمو مستمر", "prov": ["F1"]},
        "bullets": [{"text": "الأسعار ترتفع", "prov": ["F1"]}, {"text": "الطلب قوي", "prov": ["F1"]}], "source": {"text": "القوائم المالية", "prov": ["F1"]},
        "chart": {"kind": "column", "unit": "مليون ريال", "categories": ["2022", "2023", "2024", "2025"], "prov": ["F1"], "series": [{"name": "الإيرادات", "values": [200, 240, 300, 400]}]}}


def _margins(prs):
    return {sh.name: (sh.text_frame.margin_left, sh.text_frame.margin_right) for sh in prs.slides[0].shapes if sh.has_text_frame and not sh.is_placeholder}


def test_the_words_keep_clear_of_the_mark_on_the_other_side(tmp_path):
    from engines.forge import render as R
    keep, seen = R.apply_rtl, {}

    def spy(prs):
        seen.update(_margins(prs))
        return keep(prs)
    R.apply_rtl = spy
    try:
        render([copy.deepcopy(PAGE)], str(tmp_path / "a.pptx"))
    finally:
        R.apply_rtl = keep
    now = _margins(Presentation(str(tmp_path / "a.pptx")))
    uneven = {k: v for k, v in seen.items() if v[0] != v[1]}
    assert uneven, "no box of this page keeps its words clear of a mark"
    assert {k: now[k] for k in uneven} == {k: v[::-1] for k, v in uneven.items()}
