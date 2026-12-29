"""The outline of a deck written before any page (defaults/skills/slides/deck.py): Deck.outline() and Deck._story_advice()."""
import json
import sys
import time
from pathlib import Path

import pytest
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP / "defaults" / "skills" / "slides"))
from deck import PROOFS, Deck  # noqa: E402


def _add_content(d, title, proof="text", source="Management accounts, 2026"):
    p = d.page(title, source=source)
    if proof == "text":
        p.text(p.body, "Core volume rose across both northern and southern regions in the second half.")
    elif proof == "bullets":
        p.bullets(p.body, "North grew on repeat contracts", "South held pricing steady", "Freight fell after route changes")
    elif proof == "bars":
        p.bars(p.body, ["North", "South"], {"2025": [3.5, 4.1], "2026": [4.0, 4.9]}, title="Revenue, EUR million")
    elif proof == "line":
        p.line(p.body, ["2024", "2025", "2026"], {"Margin": [0.14, 0.16, 0.18]}, title="EBITDA margin", fmt="0.0%")
    elif proof == "bridge":
        p.bridge(p.body, [("2025", 7.6), ("Volume", 0.9), ("Price", 0.4), ("2026", 8.9)], title="Revenue bridge, EUR million")
    elif proof == "table":
        p.table(p.body, [["Region", "2025", "2026"], ["North", "3.5", "4.0"], ["South", "4.1", "4.9"]], title="Revenue, EUR million")
    elif proof == "numbers":
        p.numbers(p.body, ("EUR 8.9m", "Full-year revenue"), ("18.0%", "EBITDA margin"))
    elif proof == "steps":
        p.steps(p.body, ("By 15 June", "Close old depot"), ("By 30 June", "Shift northern routes"))
    elif proof == "compare":
        p.made.append(("compare", p.body, {}))
        p.text(p.body, "Comparison placeholder for another module's part.")
    elif proof == "timeline":
        p.made.append(("timeline", p.body, {}))
        p.text(p.body, "Timeline placeholder for another module's part.")
    return p


def _hide(page):
    page.slide._element.set("show", "0")


def test_outline_stores_json_story_replaces_and_documents():
    assert PROOFS == ("numbers", "bars", "line", "bridge", "table", "compare", "timeline", "steps", "picture", "text")
    assert Deck.outline.__doc__ and "answer" in Deck.outline.__doc__ and "pages" in Deck.outline.__doc__

    d = Deck()
    pages = [(f"Page {i} proves one clear point here", proof, [f"fig_{i}"] if i % 2 == 0 else None) for i, proof in enumerate(PROOFS)]
    pages[1] = ("Page 1 proves one clear point here", "bars")  # figures omitted entirely
    d.outline("Expand into North first on stronger margins.", pages)

    assert d.story["answer"] == "Expand into North first on stronger margins."
    assert len(d.story["pages"]) == len(PROOFS)
    assert d.story["pages"][0] == {"title": "Page 0 proves one clear point here", "proof": "numbers", "figures": ["fig_0"]}
    assert d.story["pages"][1] == {"title": "Page 1 proves one clear point here", "proof": "bars", "figures": []}
    assert d.story["pages"][3] == {"title": "Page 3 proves one clear point here", "proof": "bridge", "figures": []}
    assert json.loads(json.dumps(d.story)) == d.story

    # Calling outline() again replaces the first outline completely.
    d.outline("Hold steady until freight settles.", [("Freight fell 14% after depot change", "line", ["freight"])])
    assert d.story == {
        "answer": "Hold steady until freight settles.",
        "pages": [{"title": "Freight fell 14% after depot change", "proof": "line", "figures": ["freight"]}],
    }


@pytest.mark.parametrize(
    "answer, pages",
    [
        ("", [("Revenue grew 12% across North", "bars")]),
        ("   ", [("Revenue grew 12% across North", "bars")]),
        (None, [("Revenue grew 12% across North", "bars")]),
        (123, [("Revenue grew 12% across North", "bars")]),
        ("Expand into North.", "not a list"),
        ("Expand into North.", None),
        ("Expand into North.", 42),
        ("Expand into North.", {"title": "North grew", "proof": "bars"}),
        ("Expand into North.", []),
        ("Expand into North.", [("Revenue grew 12% across North", "bars")][0]),  # single tuple, not a list of entries
        ("Expand into North.", [("", "bars")]),
        ("Expand into North.", [("   ", "bars")]),
        ("Expand into North.", [(None, "bars")]),
        ("Expand into North.", [("Only a title",)]),
        ("Expand into North.", [("Too", "bars", [], "extra")]),
        ("Expand into North.", [("Revenue grew 12% across North", "pie")]),
        ("Expand into North.", [("Revenue grew 12% across North", "")]),
        ("Expand into North.", [("Revenue grew 12% across North", 123)]),
        ("Expand into North.", [("Revenue grew 12% across North", "bars", 123)]),
        ("Expand into North.", [("Revenue grew 12% across North", "bars", [123])]),
    ],
)
def test_outline_rejects_wrong_shape(answer, pages):
    d = Deck()
    d.outline("Keep existing story intact.", [("North delivered 4.9m in 2026", "bars")])
    before = dict(d.story)
    with pytest.raises(ValueError) as exc:
        d.outline(answer, pages)
    msg = str(exc.value)
    assert msg and "\n" not in msg
    assert d.story == before


def test_no_outline_remark_for_five_content_pages_not_paper_or_hidden(tmp_path, capsys):
    # Four content pages without an outline stay silent.
    d4 = Deck()
    d4.cover("Harbour Foods annual review", "Board pack")
    for i in range(4):
        _add_content(d4, f"Division {i + 1} grew steadily in 2026")
    assert d4._story_advice() == []

    # Five content pages without an outline get one remark on slide 1, printed by save() and never in faults.
    d5 = Deck()
    d5.cover("Harbour Foods annual review", "Board pack")
    d5.section("Regional trading", "Overview")
    for i in range(5):
        _add_content(d5, f"Division {i + 1} grew steadily in 2026")
    advice = d5._story_advice()
    assert len(advice) == 1
    assert advice[0][0] == 1
    assert advice[0][1].startswith("write d.outline(answer, [(title, proof, figures), ..]) before the pages:")
    faults = d5.save(tmp_path / "five.pptx")
    assert not any("outline" in w for _, w in faults)
    out = capsys.readouterr().out
    assert "What a reader will notice" in out
    assert "write d.outline(" in out

    # Four visible content pages + one hidden content page count as four -> silent.
    d_hid = Deck()
    for i in range(5):
        p = _add_content(d_hid, f"Division {i + 1} grew steadily in 2026")
    _hide(p)
    assert d_hid._story_advice() == []

    # Paper sheets (A4 and Letter) stay silent even with five content pages and no outline.
    for paper in ("A4", "Letter"):
        dp = Deck(paper=paper)
        for i in range(5):
            _add_content(dp, f"Division {i + 1} grew steadily in 2026")
        assert dp._story_advice() == []


def test_label_titles_checked_except_one_page_cjk_and_hidden():
    d = Deck()
    d.cover("Harbour Foods", "Board pack")  # cover is exempt
    d.section("Risks", "Section one")       # section is exempt
    _add_content(d, "Financial overview")   # slide 3: 2 words -> flagged
    _add_content(d, "Risks")                # slide 4: 1 word -> flagged
    _add_content(d, "Key market risks")     # slide 5: 3 words -> flagged
    _add_content(d, "North grew 18% in 2026")  # slide 6: 5 words -> ok
    hidden = _add_content(d, "Summary")     # slide 7: hidden -> ignored
    _hide(hidden)

    advice = d._story_advice()
    assert [n for n, _ in advice] == [3, 4, 5]
    assert all("sentence" in w for _, w in advice)

    # Checked with an outline too.
    d.outline(
        "North carried full-year growth.",
        [
            ("Financial overview", "text"),
            ("Risks", "text"),
            ("Key market risks", "text"),
            ("North grew 18% in 2026", "text"),
        ],
    )
    advice_with = d._story_advice()
    assert [n for n, _ in advice_with] == [3, 4, 5]

    # Deck of one page stays silent (both screen and A4 profile).
    d1 = Deck()
    _add_content(d1, "Harbour Foods")
    assert d1._story_advice() == []

    # One visible page + one hidden page is a deck of one page -> silent.
    d1h = Deck()
    _add_content(d1h, "Harbour Foods")
    p_h = _add_content(d1h, "Risks")
    _hide(p_h)
    assert d1h._story_advice() == []

    dp = Deck(paper="A4")
    dp.profile(
        "Harbour Foods",
        [("EUR 8.9m", "Revenue"), ("18.0%", "Margin"), ("120", "Staff")],
        ("About", "Regional chilled-food distributor serving two markets."),
        ("Strengths", "Long-term contracts", "Low depot churn"),
        source="Management accounts, 2026",
    )
    assert dp._story_advice() == []

    # Titles without spaces between words (Chinese, Japanese) stay silent.
    dcjk = Deck()
    _add_content(dcjk, "今年度收入增长12%")
    _add_content(dcjk, "売上は前年比12%増")
    assert dcjk._story_advice() == []


def test_outline_matching_forgiving_wording_missing_and_extra():
    # Forgiving comparison: case, spaces, **, non-breaking space, minus sign.
    d = Deck()
    d.cover("Harbour Foods", "Review")
    d.outline(
        "Margin held despite freight pressure.",
        [
            ("**Revenue** reached EUR 8.9 m in 2026", "bars"),
            ("Freight fell -4.3% after depot move", "line"),
        ],
    )
    _add_content(d, "revenue  reached EUR\u00a08.9\u00a0m in 2026", proof="bars")
    _add_content(d, "Freight fell \u22124.3% after depot move", proof="line")
    assert d._story_advice() == []

    # Equal page counts where only wording differs: say nothing about wording.
    d_reword = Deck()
    d_reword.outline(
        "Margin held despite freight pressure.",
        [
            ("North grew 18% on repeat orders", "bars"),
            ("Freight cost fell after depot move", "line"),
        ],
    )
    _add_content(d_reword, "Northern division expanded 18% in 2026", proof="bars")
    _add_content(d_reword, "Depot consolidation lowered freight expense", proof="line")
    assert d_reword._story_advice() == []

    # Additional drawn page not in outline -> remark on that slide.
    d_extra = Deck()
    d_extra.cover("Harbour Foods", "Review")
    d_extra.outline(
        "Margin held despite freight pressure.",
        [
            ("North grew 18% on repeat orders", "bars"),
            ("Freight cost fell after depot move", "line"),
        ],
    )
    _add_content(d_extra, "North grew 18% on repeat orders", proof="bars")
    _add_content(d_extra, "Freight cost fell after depot move", proof="line")
    _add_content(d_extra, "South kept pricing flat through Q4", proof="text")
    advice_extra = d_extra._story_advice()
    assert len(advice_extra) == 1 and advice_extra[0][0] == 4
    assert "South kept pricing flat through Q4" in advice_extra[0][1]

    # Missing outline entries -> one remark on slide 1 naming them (at most one of a kind per slide).
    d_miss = Deck()
    d_miss.cover("Harbour Foods", "Review")
    d_miss.outline(
        "Margin held despite freight pressure.",
        [
            ("North grew 18% on repeat orders", "bars"),
            ("Freight cost fell after depot move", "line"),
            ("Depot lease renews in March 2027", "steps"),
        ],
    )
    _add_content(d_miss, "North grew 18% on repeat orders", proof="bars")
    advice_miss = d_miss._story_advice()
    assert len(advice_miss) == 1 and advice_miss[0][0] == 1
    assert "Freight cost fell after depot move" in advice_miss[0][1]
    assert "Depot lease renews in March 2027" in advice_miss[0][1]

    # Hiding an outlined page makes it count as missing; hiding an extra page makes it ignored.
    d_hid = Deck()
    d_hid.outline(
        "Margin held.",
        [
            ("North grew 18% on repeat orders", "bars"),
            ("Freight cost fell after depot move", "line"),
        ],
    )
    _add_content(d_hid, "North grew 18% on repeat orders", proof="bars")
    p2 = _add_content(d_hid, "Freight cost fell after depot move", proof="line")
    p3 = _add_content(d_hid, "Extra draft page not yet needed", proof="text")
    _hide(p3)
    assert d_hid._story_advice() == []
    _hide(p2)
    advice_hid = d_hid._story_advice()
    assert len(advice_hid) == 1 and "Freight cost fell after depot move" in advice_hid[0][1]


def test_outline_proof_check_text_bullets_future_parts_and_own_shapes():
    d = Deck()
    d.outline(
        "Operations improved across every site.",
        [
            ("North grew 18% on repeat orders", "bars"),
            ("Key drivers behind margin expansion", "text"),
            ("Three actions close the depot gap", "text"),
            ("Two plant options differ on capex", "compare"),
            ("Transition finishes before peak season", "timeline"),
            ("Custom diagram explains route flow", "bars"),
        ],
    )
    _add_content(d, "North grew 18% on repeat orders", proof="text")            # slide 1: missing bars
    _add_content(d, "Key drivers behind margin expansion", proof="bullets")    # slide 2: bullets meets text
    _add_content(d, "Three actions close the depot gap", proof="table")        # slide 3: table does not meet text
    _add_content(d, "Two plant options differ on capex", proof="compare")      # slide 4: compare in made -> ok
    _add_content(d, "Transition finishes before peak season", proof="text")    # slide 5: missing timeline
    p_own = d.page("Custom diagram explains route flow", source="Ops")         # slide 6: own shapes -> exempt
    p_own.slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1), Inches(2), Inches(3), Inches(2))

    advice = d._story_advice()
    assert [n for n, _ in advice] == [1, 3, 5]
    assert "bars" in advice[0][1]
    assert "text" in advice[1][1]
    assert "timeline" in advice[2][1]

    # Proof is still checked when page counts match and title wording was adjusted.
    d_adj = Deck()
    d_adj.outline("North drove growth.", [("North grew 18% on repeat orders", "bars")])
    _add_content(d_adj, "Northern division expanded 18% in 2026", proof="table")
    advice_adj = d_adj._story_advice()
    assert len(advice_adj) == 1 and advice_adj[0][0] == 1 and "bars" in advice_adj[0][1]


def test_outline_figures_check():
    d = Deck()
    d.figures({"revenue 2026": "EUR 8.9m", "ebitda": "EUR 1.6m"})
    d.outline(
        "Profitability improved with steady revenue.",
        [
            ("North grew 18% on repeat orders", "bars", ["revenue 2026", "net debt", "capex"]),
            ("EBITDA held steady across sites", "numbers", ["ebitda"]),
            ("Undrawn page names unknown figure", "text", ["cash flow"]),
        ],
    )
    _add_content(d, "North grew 18% on repeat orders", proof="bars")
    _add_content(d, "EBITDA held steady across sites", proof="numbers")
    advice = d._story_advice()
    # Slide 1 gets: missing undrawn page (check 3), and figure remark for slide 1 (net debt, capex, plus cash flow from undrawn entry -> grouped into 1 remark).
    fig_remarks = [(n, w) for n, w in advice if "d.figures()" in w]
    assert len(fig_remarks) == 1
    assert fig_remarks[0][0] == 1
    assert all(k in fig_remarks[0][1] for k in ("net debt", "capex", "cash flow"))
    assert "revenue 2026" not in fig_remarks[0][1] and "ebitda" not in fig_remarks[0][1]

    # When d.figures() was never called, figures named in the outline are reported.
    d_nofig = Deck()
    d_nofig.outline("Revenue rose.", [("North grew 18% on repeat orders", "bars", ["revenue 2026"])])
    _add_content(d_nofig, "North grew 18% on repeat orders", proof="bars")
    advice_nofig = d_nofig._story_advice()
    assert len(advice_nofig) == 1 and "revenue 2026" in advice_nofig[0][1] and "d.figures()" in advice_nofig[0][1]


def test_rtl_deck_and_thirty_slide_speed(tmp_path):
    # Right-to-left Arabic deck with outline, valid titles and proofs -> silent.
    dr = Deck(rtl=True)
    dr.figures({"الإيرادات": "8.9 مليون"})
    dr.cover("مراجعة الأعمال السنوية", "اجتماع مجلس الإدارة")
    dr.outline(
        "ارتفعت الإيرادات بفضل نمو المنطقة الشمالية.",
        [
            ("ارتفعت إيرادات الشمال بنسبة 18% في 2026", "bars", ["الإيرادات"]),
            ("انخفضت تكاليف الشحن بعد نقل المستودع", "text"),
        ],
    )
    _add_content(dr, "ارتفعت إيرادات الشمال بنسبة 18% في 2026", proof="bars", source="الحسابات الإدارية")
    _add_content(dr, "انخفضت تكاليف الشحن بعد نقل المستودع", proof="text", source="الحسابات الإدارية")
    assert dr._story_advice() == []

    # Label title on RTL deck is still caught.
    dr_bad = Deck(rtl=True)
    _add_content(dr_bad, "المخاطر", source="الحسابات")
    _add_content(dr_bad, "ارتفعت إيرادات الشمال بنسبة 18% في 2026", source="الحسابات")
    advice_rtl = dr_bad._story_advice()
    assert len(advice_rtl) == 1 and advice_rtl[0][0] == 1

    # 30 slides with outline: _story_advice() adds well under 0.1 s.
    d30 = Deck()
    d30.figures({f"rev_{i}": f"EUR {i + 1}.0m" for i in range(30)})
    d30.outline(
        "Every site delivered above plan.",
        [(f"Site {i + 1} grew volume steadily in 2026", "text", [f"rev_{i}"]) for i in range(30)],
    )
    for i in range(30):
        _add_content(d30, f"Site {i + 1} grew volume steadily in 2026", proof="text")
    t0 = time.perf_counter()
    advice30 = d30._story_advice()
    elapsed = time.perf_counter() - t0
    assert advice30 == []
    assert elapsed < 0.1, f"_story_advice took {elapsed:.3f}s on 30 slides"
    faults = d30.save(tmp_path / "thirty.pptx")
    assert not any("outline" in w or "sentence" in w for _, w in faults)


# ------------------------------------------------------------------------------------------------ a choice: what each page speaks for
NAMES = ("Close Cork", "Extend Cork")
FIRST = ("Close Cork: it ends a loss of EUR 0.64m a year", "compare", ["loss", "refit"], "Close Cork: the loss ends only if Cork closes")
REST = [(f"Page {i} shows one more fact about the shops", "table", ["loss"], "neither") for i in range(2, 7)]


def _weighed(pages, options=NAMES):
    d = Deck()
    d.figures({"loss": "EUR 0.64m", "refit": "EUR 1.2m"})
    if options:
        d.options(*options)
    d.outline("Close Cork when the lease ends in June 2027.", pages)
    return d


@pytest.mark.parametrize("last", [(), ("",), ("Extend Cork",), ("Extend Cork: ",), ("It speaks for closing",), (None,), ("Lease Cork: cheaper",)])
def test_with_a_choice_each_page_says_which_one_it_speaks_for_and_why(last):
    page = ("The case to extend rests on EUR 1.89m of revenue", "table", ["loss"], *last)
    with pytest.raises(ValueError) as e:
        _weighed([FIRST, page])
    said = str(e.value)
    assert "The case to extend rests on" in said and "Close Cork or Extend Cork" in said and "neither" in said and "if the other" in said


def test_what_a_page_speaks_for_is_kept():
    d = _weighed([FIRST, ("Extending keeps EUR 5.4m of revenue", "table", ["loss"], "extend cork: 65% of it is lost if Cork closes"), REST[0]])
    assert [p["speaks"] for p in d.story["pages"]] == ["Close Cork", "Extend Cork", ""]


def test_the_longer_of_two_names_is_the_one_meant():
    d = _weighed([("Buy later at the lower price", "table", [], "Buy later: the price falls in May")], ("Buy", "Buy later"))
    assert d.story["pages"][0]["speaks"] == "Buy later"


def test_without_a_choice_nothing_is_asked():
    d = _weighed([("North grew 18% in the year", "bars", ["loss"]), ("South held its prices steady", "table")], ())
    assert "speaks" not in d.story["pages"][0]


def _decision(d):
    for e in d.story["pages"]:
        _add_content(d, e["title"], "table")
    return [(n, w) for n, w in d._story_advice() if "to decide from" in w]


@pytest.mark.parametrize("first", [
    ("Operating profit fell to EUR 1.8m in the year", "bridge", ["loss", "refit"], "neither"),
    ("Close Cork: it ends a loss of EUR 0.64m a year", "text", ["loss"], "Close Cork: the loss ends only if Cork closes"),
    ("Extending keeps EUR 5.4m of revenue in Cork", "table", ["loss", "refit"], "Extend Cork: 65% of it is lost if Cork closes")])
def test_the_first_page_carries_the_decision_and_its_figures(first):
    (n, said), = _decision(_weighed([first, *REST]))
    assert n == 1 and "Close Cork" in said and "order" in said


def test_a_first_page_with_the_decision_is_left_alone():
    assert not _decision(_weighed([FIRST, *REST]))


def test_a_short_deck_or_one_without_a_choice_starts_as_it_likes():
    start = ("Operating profit fell to EUR 1.8m in the year", "bridge", ["loss"], "neither")
    assert not _decision(_weighed([start, *REST[:3]]))
    assert not _decision(_weighed([p[:3] for p in [start, *REST]], ()))


def test_a_page_that_speaks_for_another_choice_is_to_be_answered():
    other = ("Only extending keeps the shop open", "table", ["loss"], "Extend Cork: the shop stays only then")
    d = _weighed([FIRST, REST[0], other, REST[1]])
    for e in d.story["pages"]:
        _add_content(d, e["title"], "table")
    (n, said), = [(n, w) for n, w in d._story_advice() if "still stands" in w]
    assert n == 3 and "Extend Cork" in said and "Close Cork" in said and "change the advice" in said
    assert not [w for _, w in _weighed([FIRST, *REST])._story_advice() if "still stands" in w]
