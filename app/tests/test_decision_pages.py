"""A deck of one to three pages for somebody who decides: a page for each decision, proved by two or three exhibits, with the
conditions and the worst case beside them, and nothing else inside the limit (engines/forge/decide.py, decision_page.py, exhibits.py)."""
import copy
import json
from pathlib import Path

import decision_briefs as B
import pytest
from pptx import Presentation

from engines.forge import decide as DE, decision_page as DP, exhibits as X, record as REC


class Writer:
    """A writer that hands in the given answers, one after the other."""

    def __init__(self, *answers):
        self.answers, self.said, self.tasks = list(answers), [], []

    def chat(self, *, model, messages, **kw):
        tid = str(kw.get("task_id") or "")
        self.tasks.append(tid)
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
        if sh.name in ("Source", "Firm") or sh.is_placeholder and sh.name.lower().startswith("title"):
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
        {"id": "Coverage!E9", "file": "m.xlsx", "name": "Coverage", "case": "Base", "date": "2030", "value": 1.08, "unit": "x", "format": "0.00", "from": "worked out"}]}))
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


def test_a_persons_own_template_gets_the_pages_and_no_closing_page(tmp_path):
    master = Path(__file__).resolve().parents[2] / "testkit" / "masters" / "hrc_master.pptx"
    res = make(B.LENDING, tmp_path, Writer({"pages": B.LENDING["pages"]}), template=str(master))
    prs = Presentation(res["pptx"])
    assert len(prs.slides) == 2 and res["mode"] == "decision"
    w, h = prs.slide_width, prs.slide_height
    for sl in prs.slides:
        for sh in sl.shapes:
            assert sh.left >= 0 and sh.top >= 0 and sh.left + sh.width <= w + 9144 and sh.top + sh.height <= h + 9144, sh.name
        assert min(s for s, _ in sizes(sl)) >= 12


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
    for brief in B.ALL.values():
        for p in brief["pages"]:
            assert DP.too_long(p) == []
    page = copy.deepcopy(B.LENDING["pages"][0])
    page["side"][0]["lines"] *= 5
    assert any("say the same in fewer words" in m for m in DP.too_long(page))
