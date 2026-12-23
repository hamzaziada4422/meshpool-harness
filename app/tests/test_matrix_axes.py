"""The words of a matrix's axes (engines/forge/matrix_axes.py). Ends that were phrases took any width they asked for:
the two ends of the x axis printed on top of each other, the axis name broke into one letter per line and ran off the
slide, and its box got a negative width, which PowerPoint calls a damaged file."""
from itertools import combinations, product

import pytest
from pptx import Presentation

from engines.forge.matrix_axes import Axes, one_line
from engines.forge.ooxml_check import check
from engines.forge.render import _need_w, render

WORD = (("Hard", "Easy"), ("Low", "High"))
PHRASE = (("Rare: less than once in five years", "Likely: at least once every year"),
          ("Small: under $100k and no delay", "Severe: over $5M or a missed launch"))
ARABIC = (("نادر: أقل من مرة كل خمس سنوات", "مرجح: مرة واحدة على الأقل كل سنة"),
          ("صغير: أقل من مئة ألف ريال", "شديد: يتوقف المشروع عدة أسابيع"))
LONG = tuple(tuple(", ".join([t] * 4) for t in pair) for pair in PHRASE)
AR_LONG = tuple(tuple("، ".join([t] * 4) for t in pair) for pair in ARABIC)
ONE_WORD = (("Unconstitutionally" * 3, "Incomprehensibilities" * 3),) * 2


def _slides(ends, xname="Likelihood", yname="Impact"):
    ax = {"x_axis": dict(label=xname, low=ends[0][0], high=ends[0][1]),
          "y_axis": dict(label=yname, low=ends[1][0], high=ends[1][1])}
    items = [{"label": "Supplier delay", "x": 3, "y": 3}, {"label": "Data errors", "x": 1, "y": 2}]
    risk = {"type": "risk_matrix", "heading": "Risks", "items": items, **ax}
    two = {"type": "matrix2x2", "heading": "Choices", **ax,
           "quadrants": [{"title": t, "items": ["One step"]} for t in ("Quick wins", "Big bets", "Fill in", "Drop")]}
    text = {"type": "text", "lead": "Act on supply first", "bullets": ["A second supplier is ready in May"]}
    head = {"title": "Supplier delay is the risk to manage first"}
    return [dict(head, id="s1", node="n1", archetype="risk_matrix", items=items, takeaway={"text": "One risk leads"},
                 bullets=[{"text": "A second supplier is ready in May"}], **ax),
            dict(head, id="s2", node="n2", archetype="grid", layout="halves", parts=[risk, two]),
            dict(head, id="s3", node="n3", archetype="grid", layout="thirds", parts=[two, risk, text])]


def _boxes(slide):
    return {s.name: (s.left, s.top, s.left + s.width, s.top + s.height, s.text_frame.text) for s in slide.shapes
            if s.has_text_frame and s.name.startswith(("ov_M3", "ov_Mx", "ov_Quadrant")) and "Axis" not in s.name}


def _drawn(tmp_path, slides, density="balanced"):
    out = tmp_path / "deck.pptx"
    r = render(slides, str(out), carry=False, density=density)
    assert all("the axis text of part" in e for e in r["errors"]), r["errors"]     # reported like any other cut text
    assert check(out)["ok"]
    prs = Presentation(str(out))
    for sl in prs.slides:
        b = _boxes(sl)
        assert b and all(x1 > x0 and y1 > y0 and x0 >= 0 and y0 >= 0 and x1 <= prs.slide_width and y1 <= prs.slide_height
                         for x0, y0, x1, y1, _t in b.values()), b
        for (j, p), (k, q) in combinations(b.items(), 2):
            assert min(p[2], q[2]) - max(p[0], q[0]) < 9144 or min(p[3], q[3]) - max(p[1], q[1]) < 9144, (j, k)
    return r, prs


def _words(slide):
    return {v[4] for k, v in _boxes(slide).items()}


@pytest.mark.parametrize("density,ends,xname,yname", [
    ("read", PHRASE, "Likelihood", "Impact"), ("balanced", PHRASE, "Likelihood", "Impact"),
    ("present", PHRASE, "Likelihood", "Impact"), ("balanced", ARABIC, "احتمال الحدوث", "الأثر")],
    ids=["read", "balanced", "present", "arabic"])
def test_ends_that_are_phrases_stay_apart_and_on_the_slide(density, ends, xname, yname, tmp_path):
    r, prs = _drawn(tmp_path, _slides(ends, xname, yname), density)
    assert all(e.startswith("slide 3:") for e in r["errors"])            # a third of a slide can be too narrow for them
    for sl in list(prs.slides)[:2]:
        assert {*ends[0], *ends[1]} <= _words(sl)
        assert any(xname in t for t in _words(sl)) and any(yname in t for t in _words(sl))


@pytest.mark.parametrize("ends,low,high", [(LONG, "Low", "High"), (AR_LONG, "منخفض", "مرتفع"), (ONE_WORD, "Low", "High")],
                         ids=["long", "arabic", "one_word"])
def test_ends_too_long_to_draw_go_to_the_notes(ends, low, high, tmp_path):
    r, prs = _drawn(tmp_path, _slides(ends))
    assert len(r["errors"]) == 5                                     # one for each matrix
    for sl in prs.slides:
        words, notes = _words(sl), sl.notes_slide.notes_text_frame.text
        assert {low, high} <= words
        assert all({a, b} <= words or f"{a} / {b}" in notes for a, b in ends), notes


def test_long_axis_names_wrap_too(tmp_path):
    name = "Ease of delivery for the plant teams in the first year of the programme"
    r, prs = _drawn(tmp_path, _slides(WORD, name, name))
    assert not [e for e in r["errors"] if not e.startswith("slide 3:")]
    assert all(sum(name in t for t in _words(sl)) >= 2 for sl in list(prs.slides)[:2])


def test_short_ends_keep_one_line():
    a = Axes(("Likelihood\u00a0→", "Hard", "Easy"), ("↑\u00a0Impact", "Low", "High"), 5.0, 4.0, 12, 12, 0.34, 0.1, 0.24, 0.32)
    assert a.lost == [] and a.top == 0.32 and a.foot == a.y_h == 0.24
    assert a.left == pytest.approx(max(_need_w(t, 12, True) for t in ("Low", "High")) + 0.34)
    assert [t[0] for t in a.x_words] == ["Low", "Name", "High"] and {t[3] for t in a.x_words} == {0.0}


@pytest.mark.parametrize("size", [12, 14, 16])
def test_every_word_is_drawn_or_noted_at_any_size_of_box(size):
    for ends, w, h in product((WORD, PHRASE, ARABIC, LONG, ONE_WORD), (2.4, 3.0, 4.2, 6.0, 12.0), (2.0, 3.0, 5.0)):
        a = Axes(("Likelihood\u00a0→", *ends[0]), ("↑\u00a0Impact", *ends[1]), w, h, size, size, 0.34, 0.1, 0.24, 0.32)
        room, where = w - a.left, (ends[0][0], size, w, h)
        assert room > 0.45 * w and a.top + a.foot + 0.2 < 0.6 * h, where
        assert 2 * a.y_h <= h - a.top - a.foot - 0.2, where
        assert all(ww > 0 and dx >= -1e-9 and dx + ww <= room + 1e-9 for _t, _s, dx, _dy, ww, _h in a.x_words), where
        given = {"Likelihood\u00a0→", "↑\u00a0Impact", *ends[0], *ends[1]}
        seen = " | ".join([*(t[1] for t in a.x_words), a.y_low, a.y_high, a.y_name, *a.lost])
        assert all(t in seen for t in given), where


def test_an_arrow_stays_on_the_line_of_its_name():
    """In half a slide the arrow stood alone under "Likelihood"."""
    a = Axes(("Likelihood\u00a0→", *PHRASE[0]), ("", "Low", "High"), 5.1, 3.9, 12, 12, 0.34, 0.1, 0.24, 0.32)
    name = next(t for t in a.x_words if t[0] == "Name")
    assert "\u00a0→" in name[1] and name[4] > _need_w("Likelihood →", 12, True)


@pytest.mark.parametrize("density,ends,xname,yname", [
    ("read", PHRASE, "Likelihood (per year)", "Impact ($M)"), ("balanced", PHRASE, "Likelihood (per year)", "Impact ($M)"),
    ("present", PHRASE, "Likelihood (per year)", "Impact ($M)"),
    ("balanced", ARABIC, "احتمال الحدوث (كل سنة)", "الأثر على المشروع")], ids=["read", "balanced", "present", "arabic"])
def test_a_line_break_in_an_axis_name_or_end_keeps_the_matrix(density, ends, xname, yname, tmp_path):
    """The font library cannot measure a line break: the whole matrix was replaced by numbered columns of text."""
    cut = lambda t: "\n".join(t.split(" ", 1))                                                            # noqa: E731
    slides = _slides([[cut(t) for t in pair] for pair in ends], cut(xname), cut(yname))[:2]
    plain = [dict(slides[0], x_axis=cut(xname), y_axis=cut(yname))]                    # an axis given as its name alone
    for deck in (slides, plain):
        r, prs = _drawn(tmp_path, deck, density)
        assert r["errors"] == []
        for sl in prs.slides:
            words = _words(sl)
            assert sum(s.name.startswith("ov_M3Cell") for s in sl.shapes) == 9
            assert ({"Low", "High"} if deck is plain else {*ends[0], *ends[1]}) <= words
            assert any(xname in t for t in words) and any(yname in t for t in words)


def test_an_axis_word_that_is_only_space_counts_as_not_given(tmp_path):
    r, prs = _drawn(tmp_path, _slides((("\n", " "), ("\t", "\r\n")), "\n", " \n"))
    assert r["errors"] == [] and {"Low", "High", "Likelihood\u00a0→"} <= _words(prs.slides[0])
    assert not [t for t in _words(prs.slides[1]) if t.strip() in ("↑", "→")]


def test_a_space_that_never_breaks_is_kept():
    assert one_line(" Under\n5\u00a0% \t a year ") == "Under 5\u00a0% a year"


@pytest.mark.parametrize("br", ["\n", "\r", "\r\n", "\v", "\x1c", "\x85", "\u2028", "\u2029"])
def test_every_kind_of_line_break_can_be_measured(br):
    assert one_line(f"Rare{br}once") == "Rare once" and _need_w(one_line(f"Rare{br}once"), 12, True) > 0
