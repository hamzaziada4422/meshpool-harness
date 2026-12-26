"""A deck of one to three pages for somebody who decides: a page for each decision, proved by two or three exhibits, with the
conditions and the worst case beside them, and nothing else inside the limit (engines/forge/decide.py, decision_page.py, exhibits.py)."""
import copy
import json
import re
from pathlib import Path

import decision_briefs as B
import pytest
from pptx import Presentation

from engines.forge import decide as DE, decision_page as DP, exhibits as X, record as REC


class Writer:
    """A writer that hands in the given answers, one after the other. `settled` is what a reader says a settled answer comes to, `reads` what
    a second reader finds on the finished pages; those two calls are kept apart in `others`."""

    def __init__(self, *answers, settled=None, reads=(), touch=None):
        self.answers, self.said, self.tasks, self.settled, self.reads, self.others = list(answers), [], [], settled, list(reads), []
        self.touch, self.touched = touch or {"edits": []}, ""

    def chat(self, *, model, messages, **kw):
        tid = str(kw.get("task_id") or "")
        if tid.endswith(("-decided", "-read")):
            self.others.append((tid.rsplit("-", 1)[1], messages[1]["content"]))
            got = {"values": self.settled or {}} if tid.endswith("-decided") else {"problems": self.reads.pop(0) if self.reads else []}
            return {"choices": [{"message": {"content": json.dumps(got, ensure_ascii=False)}, "finish_reason": "stop"}], "usage": {}}
        self.tasks.append(tid)
        if tid.endswith("-touch"):
            self.touched = messages[1]["content"]
            return {"choices": [{"message": {"content": json.dumps(self.touch, ensure_ascii=False)}, "finish_reason": "stop"}], "usage": {}}
        if not tid.endswith("-pages"):
            raise AssertionError(f"a call nobody planned: {tid}")
        self.said.append((messages[0]["content"], messages[1]["content"]))
        got = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        return {"choices": [{"message": {"content": json.dumps(got, ensure_ascii=False)}, "finish_reason": "stop"}], "usage": {}}


def told(brief) -> str:
    """The request with every figure its pages use, as a person would attach them."""
    facts = []
    for p in brief["pages"]:
        facts += [t for e in p["exhibits"] for t in DE.exhibit_texts(e)] + DE.page_texts(p)[1:]
    return brief["ask"] + "\n\n" + "\n".join(facts)


def sheet(brief, folder, **kw):
    d = folder / ".meshpool"
    d.mkdir(parents=True, exist_ok=True)
    (d / "job.json").write_text(json.dumps({"v": 1, "from": "model", "files": [{"id": "f1", "kind": "deck", "what": "slides", "limit": brief["limit"], "unit": "slide",
                                "hard": True, "reader": "", "lang": brief.get("lang", "en"), "path": "", "state": "asked"}], "decisions": brief["decisions"],
                                "tasks": [], "terms": [], "assumed": [], "outline": [], "dropped": [], **kw}, ensure_ascii=False), encoding="utf-8")


def make(brief, tmp_path, client, **kw):
    from engines.forge import build as BU
    sheet(brief, tmp_path)
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    return BU.build(told(brief), str(out), brief["limit"], client=client, project=str(tmp_path), research=False, **kw)


def sizes(slide):
    """(size, words) of everything written in the body of a slide."""
    for sh in slide.shapes:
        if sh.name in ("Source", "Firm") or sh.is_placeholder:
            continue
        frames = [c.text_frame for r in sh.table.rows for c in r.cells] if sh.has_table else [sh.text_frame] if sh.has_text_frame else []
        for tf in frames:
            for p in tf.paragraphs:
                for r in p.runs:
                    if r.text.strip():
                        yield r.font.size.pt, r.text


@pytest.mark.parametrize("name", list(B.ALL))
def test_the_limit_holds_decisions_and_nothing_else(name, tmp_path, monkeypatch):
    brief = B.ALL[name]
    w = Writer({"pages": brief["pages"]})
    res = make(brief, tmp_path, w)
    assert res["mode"] == "decision" and w.tasks == ["forge-pages"], w.said[-1][1][-1500:]
    slides = list(Presentation(res["pptx"]).slides)
    assert len(slides) == brief["limit"] == res["slides"]
    for sl, page in zip(slides, brief["pages"]):
        assert sl._element.cSld.get("name").startswith("arch:decision")
        assert " ".join(sl.shapes.title.text_frame.text.split()) == page["title"]                  # whole, never cut to its first clause
        assert not [sh for sh in sl.shapes if "SectionNo" in sh.name]
        heads = [sh for sh in sl.shapes if sh.name.startswith("Exhibit") and sh.name.endswith("head")]
        assert len(heads) == len(page["exhibits"]) in (2, 3)
        real = [sh for sh in sl.shapes if sh.has_chart or sh.has_table and sh.name.startswith("Exhibit") or sh.name.endswith("payment 1")]
        assert len(real) == len(page["exhibits"])
        written = "".join(t for _, t in sizes(sl)).replace(" ", "")
        for part in page["side"]:
            assert part["head"].replace(" ", "") in written
            for t in part.get("lines") or []:
                assert t.replace(" ", "") in written
        assert min(s for s, _ in sizes(sl)) >= 12
    assert not res["unresolved"], res["unresolved"]
    assert res["rules"] and not [k for k, v in res["rules"].items() if v == "fail"], res["rules"]


def test_what_is_wrong_goes_back_to_the_writer_in_plain_words(tmp_path):
    good = B.LENDING["pages"]
    bad = copy.deepcopy(good)
    bad[0]["exhibits"][0]["rows"].append({"label": "Average", "value": "1.31x"})                    # an average in a row of years
    bad[0]["exhibits"][2]["rows"] = [{"label": "Loss", "value": 7.5}]                                 # one figure as a bar
    bad[1]["side"][1]["lines"] = ["The sponsor adds €6.3 million"]                                    # in no fact
    w = Writer({"pages": bad}, {"pages": good})
    res = make(B.LENDING, tmp_path, w)
    assert len(w.said) == 2 and not res["unresolved"]
    back = w.said[1][1]
    assert "a row of periods holds periods only; Average is none" in back
    assert "two figures are a sentence, not an exhibit" in back
    assert "6.3" in back.split("WHAT IS WRONG WITH THEM")[1]


def test_a_figure_from_nowhere_is_never_passed_off_as_sourced(tmp_path):
    """The writer keeps its invented figure: the file still comes, the deck's own check fails on it and the reply can say so."""
    bad = copy.deepcopy(B.LENDING["pages"])
    bad[1]["side"][1]["lines"] = ["The sponsor adds \u20ac6.3 million"]
    res = make(B.LENDING, tmp_path, Writer({"pages": bad}))
    qa = json.loads((tmp_path / "out" / "qa.json").read_text())
    assert res["rules"]["P13"] == "fail" and "6.3" in str(res["unresolved"]["2"])
    assert [f for f in qa["failures"] if f["rule"] == "P13" and f["slide"] == 2 and "6.3" in f["message"]]
    good = json.loads(Path(res["provenance"] if res.get("provenance") else tmp_path / "out" / "deck.provenance.json").read_text())["slides"]
    assert not [e for e in good["2"] if "6.3" in e["text"]]


def test_a_settled_answer_and_its_worst_case_are_carried(tmp_path):
    pages = copy.deepcopy(B.LENDING["pages"])
    pages[0]["side"][1]["lines"] = ["Coverage under 1.20x stops payments to the owner"]               # the loss of 19% gone; 7.5 still in the chart
    wrong = DE.review(pages, 2, [dict(B.LENDING["decisions"][0], worst="A loss of €9.9 million"), B.LENDING["decisions"][1]], None)
    assert any("its worst case" in m and "9.9" in m for m in wrong)
    assert any("no page carries" in m for m in DE.review([dict(p, decisions=["d1"]) for p in pages], 2, B.LENDING["decisions"], None))


def test_figures_come_from_the_book_by_name(tmp_path):
    pages = copy.deepcopy(B.LENDING["pages"])
    pages[0]["exhibits"][0]["rows"][3]["value"] = "{{Coverage | Base | 2030}}"
    sheet(B.LENDING, tmp_path)
    (tmp_path / ".meshpool" / "book.json").write_text(json.dumps({"v": 1, "files": {}, "used": [], "figures": [
        {"id": "Coverage!E9", "file": "m.xlsx", "sheet": "Coverage", "section": "", "name": "Coverage", "case": "Base", "date": "2030", "value": 1.08, "unit": "x", "format": "0.00", "from": "worked out"}]}))
    w = Writer({"pages": pages})
    res = make(B.LENDING, tmp_path, w)
    assert "{{Coverage!E9}} Coverage | Base | 2030: 1.08x" in w.said[0][1]
    ch = next(sh.chart for sh in Presentation(res["pptx"]).slides[0].shapes if sh.has_chart)
    assert list(ch.plots[0].series[0].values)[3] == 1.08
    kept = json.loads((tmp_path / "out" / "decided.json").read_text())
    assert kept["used"] == [{"id": "Coverage!E9", "text": "1.08x"}] and kept["limit"] == 2


def test_a_name_that_is_not_in_the_book_goes_back():
    said, used, unknown = REC.fill("Cover falls to {{DSCR | Rents fall 30%}}", {"figures": []})
    assert unknown == ["DSCR | Rents fall 30%"] and not used and "{{" in said


def test_arabic_pages_read_from_the_right(tmp_path):
    res = make(B.ARABIC, tmp_path, Writer({"pages": B.ARABIC["pages"]}))
    sl = Presentation(res["pptx"]).slides[0]
    at = {sh.name: sh.left for sh in sl.shapes}
    assert at["Side 1"] < at["Exhibit 2 head"] and at["Exhibit 3 head"] < at["Exhibit 2 head"]


def client(tmp_path, name):
    """A client's own template, as the app hands it to a build."""
    import sys
    from engines.forge import brand as BR
    masters = Path(__file__).resolve().parents[2] / "testkit" / "masters"
    sys.path.insert(0, str(masters))
    import make_client_templates as MT
    f = masters / "hrc_master.pptx" if name == "hrc" else MT.make(name, tmp_path)
    kw = BR.render_kwargs(BR.learn([str(f)], folder=str(tmp_path / "look")))
    return {k: kw[k] for k in ("template", "brand", "theme") if k in kw}


@pytest.mark.parametrize("name, brief", [("hrc", B.LENDING), ("halden", B.BUDGET), ("corvo", B.ARABIC), ("bergmann", B.TREASURY)])
def test_a_persons_own_template_holds_the_pages_within_its_margins(name, brief, tmp_path):
    """The writer is told what does not fit that template's page; one that keeps it too full loses an exhibit and nothing lies over anything."""
    from engines.forge import client_frame as C
    kw = client(tmp_path, name)
    w = Writer({"pages": brief["pages"]})
    res = make(brief, tmp_path, w, **kw)
    prs = Presentation(res["pptx"])
    assert len(prs.slides) == brief["limit"] and res["mode"] == "decision"
    with C.on(kw["template"], kw["brand"], kw.get("theme")) as fr:
        x0, _y0, x1, _y1 = fr["body"]
    for sl, page in zip(prs.slides, brief["pages"]):
        mine = [sh for sh in sl.shapes if sh.name.startswith(("Exhibit", "Side", "Terms"))]
        assert mine and all(sh.left >= (x0 - 0.12) * 914400 and sh.left + sh.width <= (x1 + 0.12) * 914400 for sh in mine)
        assert min(s for s, _ in sizes(sl)) >= 12
        written = "".join(t for _, t in sizes(sl)).replace(" ", "")
        assert all(t.replace(" ", "") in written for p in page["side"] for t in p.get("lines") or [])       # conditions and worst case stay whatever goes
        source = next(sh for sh in sl.shapes if sh.name == "Source")
        assert max(sh.top + sh.height for sh in mine) <= source.top + 0.06 * 914400
    if any("in and has" in m for m in w.said[-1][1].splitlines()):
        assert "left out" in str(res["unresolved"])


def test_a_large_mark_on_an_old_wide_page_leaves_the_words_their_room(tmp_path):
    """The words stood in a strip of 1.7 inches beside the logo and ran under the source line, with the page empty over the logo."""
    from PIL import Image
    from pptx.oxml.ns import qn
    from pptx.util import Inches as I

    from engines.forge import brand as BR
    prs = Presentation()
    prs.slide_width, prs.slide_height = I(10), I(7.5)
    for host in [prs.slide_master, *prs.slide_layouts]:
        for sh in host.placeholders:
            k = str(sh.placeholder_format.type)
            if "TITLE" in k and "SUB" not in k:
                sh.left, sh.top, sh.width, sh.height = I(0.5), I(0.4), I(9), I(1)
            elif "BODY" in k or "OBJECT" in k:
                sh.left, sh.top, sh.width, sh.height = I(0.5), I(1.7), I(9), I(4.9)
    Image.new("RGB", (600, 220), "#7A1F5C").save(tmp_path / "mark.png")
    ex = prs.slides.add_slide(prs.slide_layouts[1])
    ex.shapes.title.text, ex.placeholders[1].text = "Example title", "Example text"
    for lay in prs.slide_layouts:                                          # the mark stands on every layout
        pic = ex.shapes.add_picture(str(tmp_path / "mark.png"), I(6.9), I(4.6), I(2.5), I(0.92))._element
        pic.find(".//" + qn("a:blip")).set(qn("r:embed"), lay.part.get_or_add_image_part(str(tmp_path / "mark.png"))[1])
        lay.shapes._spTree.append(pic)
    theme = next(r.target_part for r in prs.slide_master.part.rels.values() if r.reltype.endswith("/theme"))
    for k, v in ((b"accent1", b"7A1F5C"), (b"accent2", b"F1E3EC")):         # a look of its own: a file in Office's colours is no template
        theme._blob = re.sub(b"(<a:%s>).*?(</a:%s>)" % (k, k), b'\\1<a:srgbClr val="%s"/>\\2' % v, theme.blob, flags=re.S)
    prs.save(tmp_path / "old.pptx")
    kw = BR.render_kwargs(BR.learn([str(tmp_path / "old.pptx")], folder=str(tmp_path / "look")))
    res = make(B.TREASURY, tmp_path, Writer({"pages": B.TREASURY["pages"]}), **{k: kw[k] for k in ("template", "brand", "theme") if k in kw})
    sl = Presentation(res["pptx"]).slides[0]
    box = {sh.name: [v / 914400 for v in (sh.left, sh.top, sh.left + sh.width, sh.top + sh.height)] for sh in sl.shapes if sh.name.startswith(("Exhibit", "Side", "Terms", "Source"))}
    words = [b for n, b in box.items() if n.startswith("Side ") and n != "Side rule"]
    assert len(words) == 2 and all(b[2] - b[0] > 2.4 and b[3] <= box["Source"][1] + 0.06 for b in words)
    assert all(b[2] <= 6.85 or b[3] <= 4.6 or b[1] >= 5.5 for n, b in box.items()), box                      # nothing on the mark
    assert any(b[0] > 6.8 for b in box.values())                                                               # and the room over it is used


def test_bad_news_is_not_red_on_a_page_that_is_red():
    from engines.forge import client_frame as C
    from unittest import mock
    with mock.patch.dict(C.NOW, {"frame": {"roles": {"accent1": ("accent1", (), "C5371A"), "tx1": ("tx1", (), "222222")}}}):
        assert C.same_colour(X.RED) == "accent1"
    with mock.patch.dict(C.NOW, {"frame": {"roles": {"accent1": ("accent1", (), "1F5FD8"), "tx1": ("tx1", (), "222222")}}}):
        assert C.same_colour(X.RED) != "accent1"


def test_which_requests_get_such_pages():
    sh = {"files": [], "decisions": B.LENDING["decisions"], "dropped": []}
    assert DE.wanted(1, sh, {"kind": "update"}) and DE.wanted(3, sh, None)
    assert not DE.wanted(4, sh, None) and not DE.wanted(2, sh, None, named=True) and not DE.wanted(2, sh, None, insert=True)
    assert not DE.wanted(1, None, {"kind": "explainer", "decision": ""}) and DE.wanted(1, None, {"kind": "decision", "decision": "Whether to lend"})


# ---- exhibits -------------------------------------------------------------------------------------------------------
def test_a_figure_is_read_as_it_is_written():
    assert X.number("1.31x") == (1.31, "x", 2) and X.number("(4.2)") == (-4.2, "", 1) and X.number("€12.5m")[0] == 12.5
    assert X.number("−18%") == (-18.0, "%", 0) and X.number("١٢٫٥٪") == (12.5, "%", 1) and X.number("n/a")[0] is None


@pytest.mark.parametrize("change, said", [
    (lambda e: e.update(rows=e["rows"][:1]), "two figures are a sentence"),
    (lambda e: e.pop("line"), "say what the path is held against"),
    (lambda e: e.update(head="Coverage"), "its head has to say"),
    (lambda e: e["rows"].append({"label": "Total", "value": "6.5x"}), "holds periods only"),
    (lambda e: e["rows"][0].update(value="42%"), "different units"),
    (lambda e: e["rows"][0].update(value="n/a"), "every row has a label and a figure"),
])
def test_an_exhibit_that_shows_nothing_is_refused(change, said):
    e = copy.deepcopy(B.LENDING["pages"][0]["exhibits"][0])
    assert X.faults(X.settle(e)) == []
    change(e)
    assert any(said in m for m in X.faults(X.settle(e)))


def test_a_bridge_adds_up_and_probabilities_too():
    e = copy.deepcopy(B.BUDGET["pages"][0]["exhibits"][0])
    e["steps"].pop()
    assert any("do not lead from 48.0 to 41.5" in m for m in X.faults(X.settle(e)))
    c = copy.deepcopy(B.EQUITY["pages"][0]["exhibits"][1])
    c["rows"][0]["chance"] = 40
    assert any("add up to 120%" in m for m in X.faults(X.settle(c)))


def test_a_sum_is_worked_out_and_checked():
    assert DE.work_out("3% * 55%")[0] == pytest.approx(0.0165) and DE.work_out("(48.0 - 41.5) / 48.0")[0] == pytest.approx(0.1354, abs=1e-4)
    assert DE.work_out("__import__('os')")[0] is None and DE.work_out("9 ** 9 ** 9")[0] is None


def test_every_exhibit_has_its_room():
    page = copy.deepcopy(B.LENDING["pages"][0])
    page["side"][0]["lines"] *= 5
    with DP.on_page():
        for brief in B.ALL.values():
            for p in brief["pages"]:
                assert DP.too_long(p) == []
        assert any("say the same in fewer words" in m for m in DP.too_long(page))


def test_measuring_a_page_leaves_the_typeface_and_the_margins_as_they_were():
    from engines.forge import render as R
    was = dict(R.FACE), R.LEFT, R.RIGHT
    with DP.on_page(theme={"fonts": "serif"}):
        assert R.FACE != was[0]
    assert (dict(R.FACE), R.LEFT, R.RIGHT) == was


@pytest.mark.parametrize("chart, said", [
    ({"kind": "bar", "unit": "%", "categories": ["Let", "Rest"], "series": [{"values": [78, 22]}]}, "one share"),
    ({"kind": "column", "categories": ["Debt", "Value", "Debt to value"], "series": [{"values": [40, 57.1, 70]}]}, "the ratio between them"),
    ({"kind": "bar", "categories": ["Loan"], "series": [{"values": [40]}]}, "one figure"),
    ({"kind": "column", "categories": ["2027", "2028", "2029"], "series": [{"values": [2, 4, 2]}]}, ""),
    ({"kind": "bar", "categories": ["North", "South", "East"], "series": [{"values": [120, 90, 60]}]}, ""),
    ({"kind": "waterfall", "categories": ["A", "B"], "series": [{"values": [5, 5]}]}, ""),
    (None, ""),
])
def test_one_figure_is_no_chart(chart, said):
    got = X.one_figure(chart)
    assert said in got and bool(said) == bool(got)


def test_a_limit_that_moves_is_held_against_each_period():
    e = {"kind": "path", "head": "Debt stays under a covenant that tightens", "unit": "Debt over EBITDA", "good": "below",
         "rows": [{"label": str(y), "value": v} for y, v in ((2027, "4.1x"), (2028, "3.9x"), (2029, "3.6x"))], "line": {"label": "Covenant", "each": ["4.5x", "4.0x", "3.5x"]}}
    st = X.settle(e)
    assert X.faults(st) == []
    _cats, series, _way = X._series(st, X.SLIDE_LOOK)
    bars, line = next(s for s in series if s["role"] == "bar"), next(s for s in series if s["role"] == "line")
    assert line["values"] == [4.5, 4.0, 3.5] and bars["colours"][:2] == [X.SLIDE_LOOK["main"]] * 2 and bars["colours"][2] == X.RED


def test_a_mirrored_page_leaves_the_templates_own_lines_where_they_are():
    """The title and the footer take their place from the layout. Moved sideways alone they fell to the top of the page, across each other."""
    from pptx import Presentation

    from engines.forge import render as R
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "نوصي بالشراء بمبلغ 120 مليون ريال"
    was = (s.shapes.title.top, s.shapes.title.width, s.shapes.title.height)
    R.apply_rtl(prs)
    t = s.shapes.title
    assert (t.top, t.width, t.height) == was and t.top > 0


# what the pages say against what was settled, and against their own charts
def declined():
    b = copy.deepcopy(B.LENDING)
    b["limit"], b["pages"] = 1, b["pages"][:1]
    b["decisions"] = [{"id": "d1", "question": "Do we lend €40 million to Talmere Cold Storage?", "options": ["Approve", "Decline"], "answer": "Decline the loan", "worst": "A loss of €7.5 million"}]
    return b


def test_a_settled_decline_never_goes_out_as_approve_in_silence(tmp_path):
    b = declined()
    w = Writer({"pages": b["pages"]}, settled={"d1": "Decline"})
    res = make(b, tmp_path, w)
    assert [k for k, _ in w.others][0] == "decided" and '"Decline"' in w.others[0][1]
    assert len(w.said) >= 2 and "with \"Approve\", and the decision is \"Decline\"" in w.said[1][1]
    assert any("the decision is \"Decline\"" in m for ms in res["unresolved"].values() for m in ms)


def test_a_title_that_carries_the_settled_answer_passes(tmp_path):
    b = declined()
    good = copy.deepcopy(b["pages"])
    good[0].update(title="Do not lend Talmere the €40 million: cash misses the covenant in 2030 and a loss of €7.5 million is possible", answers={"d1": "Decline"})
    w = Writer({"pages": b["pages"]}, {"pages": good}, settled={"d1": "Decline"})
    res = make(b, tmp_path, w)
    assert len(w.said) == 2 and not any("the decision is" in m for ms in res["unresolved"].values() for m in ms)
    assert Presentation(res["pptx"]).slides[0].shapes.title.text_frame.text.startswith("Do not lend")


HEAD = "Cash stays above the covenant in every year"


def contradicts(monkeypatch):
    monkeypatch.setattr("meshpool_harness.core.models.second_reader", lambda _w: "a-reader")
    b = copy.deepcopy(B.LENDING)
    b["limit"], b["decisions"], b["pages"] = 1, b["decisions"][:1], b["pages"][:1]
    b["pages"][0]["exhibits"][0]["head"] = HEAD
    return b, {"kind": "chart", "file": "deck.pptx", "quote": HEAD, "against": "", "values": ["1.08"], "fix": "2030 is 1.08x, under the 1.20x covenant"}


def test_a_heading_its_own_bars_deny_goes_back_and_is_put_right(tmp_path, monkeypatch):
    b, found = contradicts(monkeypatch)
    better = copy.deepcopy(b["pages"])
    better[0]["exhibits"][0]["head"] = "Cash falls below the covenant in 2030"
    w = Writer({"pages": b["pages"]}, {"pages": better}, settled={"d1": "Approve"}, reads=[[found]])
    res = make(b, tmp_path, w)
    seen = next(u for k, u in w.others if k == "read")
    assert "under the line \"Covenant\": 1 of 5 (2030)" in seen and "lowest: 2030 1.08x" in seen
    assert HEAD in w.said[1][1] and not any(HEAD in m for ms in res["unresolved"].values() for m in ms)
    assert "below the covenant in 2030" in " ".join(sh.text_frame.text for sh in Presentation(res["pptx"]).slides[0].shapes if sh.has_text_frame)


def test_a_heading_nobody_puts_right_is_told_to_the_person(tmp_path, monkeypatch):
    b, found = contradicts(monkeypatch)
    w = Writer({"pages": b["pages"]}, settled={"d1": "Approve"}, reads=[[found]])
    res = make(b, tmp_path, w)
    assert len(w.said) == 2 and any("covenant" in m for ms in res["unresolved"].values() for m in ms), res["unresolved"]


# right to left
def arrow_ends(sl):
    """(x of the tail, x of the head) of each payment's arrow, as it is drawn."""
    from pptx.oxml.ns import qn
    out = []
    for sh in sl.shapes:
        ln = sh._element.find(".//" + qn("a:ln"))
        if sh._element.tag.endswith("cxnSp") and ln is not None and (ln.find(qn("a:tailEnd")) is not None and ln.find(qn("a:tailEnd")).get("type") not in (None, "none")):
            flip = sh._element.find(".//" + qn("a:xfrm")).get("flipH") in ("1", "true")
            out.append((sh.left + sh.width, sh.left) if flip else (sh.left, sh.left + sh.width))
    return out


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_a_payment_points_at_the_one_who_is_paid(lang, tmp_path):
    names = {"en": ("Lender", "Company", "Loan of 40"), "ar": ("البنك", "الشركة", "قرض 40")}[lang]
    b = copy.deepcopy(B.ARABIC if lang == "ar" else B.LENDING)
    b["limit"], b["decisions"], b["pages"] = 1, b["decisions"][:1], b["pages"][:1]
    b["pages"][0]["exhibits"][-1] = {"kind": "flow", "head": "البنك يدفع القرض كاملا إلى الشركة" if lang == "ar" else "The lender pays the whole loan to the company", "unit": "", "parties": [{"name": names[0]}, {"name": names[1]}],
                                     "payments": [{"from": names[0], "to": names[1], "what": names[2]}]}
    sl = Presentation(make(b, tmp_path, Writer({"pages": b["pages"]}))["pptx"]).slides[0]
    at = {sh.text_frame.text.split("\n")[0]: sh.left + sh.width / 2 for sh in sl.shapes if sh.has_text_frame and sh.text_frame.text.split("\n")[0] in names[:2]}
    (tail, head), = arrow_ends(sl)
    assert (tail < head) == (at[names[0]] < at[names[1]]) and at[names[0]] != at[names[1]]


def test_a_long_arabic_title_stays_inside_its_box(tmp_path):
    from engines.forge.common import wrap_lines
    b = copy.deepcopy(B.ARABIC)
    b["pages"][0]["title"] = "لا ننقل الملكية قبل رد الهيئة المكتوب: النقل الآن قد يكلف 47.5 مليون ريال ضريبة لا يغطيها توفير السنوات الثلاث"
    t = Presentation(make(b, tmp_path, Writer({"pages": b["pages"]}))["pptx"]).slides[0].shapes.title
    size = next(r.font.size.pt for p in t.text_frame.paragraphs for r in p.runs)
    lines = wrap_lines(t.text_frame.text.replace("\x0b", "\n"), t.width / 914400, size, "bold", 0.84)      # joined letters set up to 18% wider than measured
    assert lines * size * 1.2 / 72 <= t.height / 914400 + 0.02, (lines, size, t.height / 914400)


def test_what_a_check_finds_goes_back_in_any_language(tmp_path, monkeypatch):
    """A check that fails on the drawn page (P1: text over text) goes to the writer, and to the person when it stays."""
    from engines.forge import build as BU
    real, says = BU.validate, "Text overlaps on the page: 'x' x 'y'"

    def check(*a, **kw):
        qa = real(*a, **kw)
        qa["failures"] = [*qa.get("failures", []), {"rule": "P1", "kind": "overlap", "status": "fail", "slide": 1, "message": says}]
        qa["rules"]["P1"] = "fail"
        return qa
    monkeypatch.setattr(BU, "validate", check)
    w = Writer({"pages": B.ARABIC["pages"]})
    res = make(B.ARABIC, tmp_path, w)
    assert says in w.said[1][1] and any(says in m for ms in res["unresolved"].values() for m in ms) and res["rules"]["P1"] == "fail"


def test_the_reply_names_what_is_still_open_and_what_nobody_checked(tmp_path):
    from engines.forge import engine as E
    b = declined()
    b["pages"] = copy.deepcopy(b["pages"])
    b["pages"][0]["exhibits"].append({"kind": "cases", "head": "This one cannot be drawn since its figures are words", "unit": "€ million", "rows": [{"label": "A", "value": "about four"}, {"label": "B", "value": 2}]})
    res = make(b, tmp_path, Writer({"pages": b["pages"]}, settled={"d1": "Decline"}))
    said = E.open_points(res)
    assert 'the decision is "Decline"' in said and "This one cannot be drawn since its figures are words" in said and "about four" in said
    assert "whether each heading says what its chart shows was not checked (nobody but their writer has read the pages)" in E.checked_phrase(res)


def test_an_answer_that_begins_with_its_option_is_held_against_the_page_when_nobody_can_be_asked(tmp_path):
    res = make(declined(), tmp_path, Writer({"pages": declined()["pages"]}))
    assert any("the decision is \"Decline\"" in m for ms in res["unresolved"].values() for m in ms)
    assert DE.valued([{"id": "a", "answer": "Do not approve it", "options": ["Approve", "Decline"]}])[0]["value"] is None
    assert DE.valued([{"id": "a", "answer": "Approver les comptes", "options": ["Approve", "Decline"]}])[0]["value"] is None


def test_a_limit_never_runs_through_the_figures_of_a_range():
    from pptx.enum.chart import XL_LABEL_POSITION as P
    ex = {"kind": "support", "head": "The price is over two of three measures", "unit": "€ a share", "line": {"label": "Offer", "value": 14.5},
          "rows": [{"label": "Cash flows", "low": 11.8, "high": 14.1}, {"label": "Comparable companies", "low": 12.2, "high": 13.9}, {"label": "Past deals", "low": 13.4, "high": 15.6}]}

    def words(e):
        ch = X.chart(Presentation().slides.add_slide(Presentation().slide_layouts[6]).shapes, e, 1, 1, 8, 2.2).chart
        return next(s for p in ch.plots for s in p.series if s.points[0].data_label.has_text_frame and "\u2013" in s.points[0].data_label.text_frame.text)
    d = [p.data_label for p in (words(ex).points[i] for i in range(3))]
    up = [float(y.get("val")) if (y := p._dLbl.find(".//{*}manualLayout/{*}y")) is not None else 0 for p in d]
    assert up[0] < 0 and up[1] < up[0] and up[2] == 0 and {p.position for p in d} == {P.ABOVE}              # lifted over the line, as far as each needs
    high = {**ex, "rows": [{"label": "Cash flows", "low": 8, "high": 14.1}, {"label": "Comparable companies", "low": 9, "high": 14.2}]}
    assert {words(high).points[i].data_label.position for i in range(2)} == {P.BELOW}                        # in the bars where all of them have room


def test_what_only_the_person_can_say_comes_back_as_a_question(tmp_path):
    """The files give what moved and not why. The page says what moved; the question goes to the person, and never onto the page."""
    from engines.forge import engine as E
    res = make(B.REPORT, tmp_path, Writer({"pages": B.REPORT["pages"]}, settled={"d1": "Hold"}))
    asked = B.REPORT["pages"][0]["ask"]
    assert not res["unresolved"], res["unresolved"]
    assert all(a in E.questions(res) for a in asked) and not any(a in E.open_points(res) for a in asked)
    sl = list(Presentation(res["pptx"]).slides)
    texts = [sh.text_frame.text for s in sl for sh in s.shapes if sh.has_text_frame] + [s.notes_slide.notes_text_frame.text for s in sl if s.has_notes_slide]
    assert not any("hotel" in t or "head of shops" in t for t in texts)
    assert sum("Rounded: shown figures" in t for t in texts) == 1                            # 42.0 - 18.5 - 12.2 is 11.3, shown as 11.4


def test_every_planner_hears_what_to_do_with_what_the_files_leave_open():
    """The writer of decision pages and the planner of every other deck: a cause that is not there, the points an earlier report left open, a corrected figure."""
    from engines.forge import build as BU
    assert DE.LEFT_OPEN in DE.SYSTEM.replace("{{", "{").replace("}}", "}") and '"ask"' in DE.LEFT_OPEN
    src = Path(BU.__file__).read_text(encoding="utf-8")
    assert "story_sys += _DEC.LEFT_OPEN" in src
