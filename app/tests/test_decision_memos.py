"""Memos that carry decisions: the table on top, charts Word can edit, what the writer hears back, and what never leaves the page."""
import re
import sys
import zipfile
from pathlib import Path

import pytest
from docx import Document

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).resolve().parents[1])]

import decision_memos as M                                  # noqa: E402
from engines.forge import doc_exhibits as DX, memo as MM    # noqa: E402
from engines.review import doc_md                           # noqa: E402
from meshpool_harness.agent import office_mcp_server as OM  # noqa: E402


def sheet(b):
    return {"v": 1, "files": [{"id": "f", "kind": "document", "limit": b["limit"], "unit": "page"}], "decisions": b["decisions"]}


def saved(tmp_path, b, md=None, name=None):
    f = tmp_path / (name or b["file"])
    text, err = OM.make_document(md or b["md"], f.name, b["title"], _path=f)
    assert not err, text
    return f, text


@pytest.mark.parametrize("which", list(M.ALL))
def test_a_good_memo_passes_and_its_charts_are_words_own(which, tmp_path):
    b = M.ALL[which]
    assert MM.faults(b["md"], sheet(b), b["limit"], asked=b["ask"]) == []
    f, said = saved(tmp_path, b)
    assert said.strip().splitlines() == [f"Saved the Word document: {f}."]
    with zipfile.ZipFile(f) as z:
        names = z.namelist()
        charts = [n for n in names if re.fullmatch(r"word/charts/chart\d+\.xml", n)]
        assert len(charts) == sum(len(DX.read(m.group(1))[0]) for m in DX.FENCE.finditer(b["md"]))
        assert sum(n.startswith("word/embeddings/") for n in names) == len(charts)           # the figures behind each can be edited
        doc = z.read("word/document.xml").decode()
        assert doc.count("<c:chart ") == len(charts) and '"kind"' not in doc
        for c in charts:
            rid = re.search(rb'externalData[^>]*r:id="([^"]+)"', z.read(c)).group(1).decode()
            assert f'Id="{rid}"' in z.read(f"word/charts/_rels/{Path(c).name}.rels").decode()
    d = Document(f)
    assert d.tables[0].rows[0].cells[0].text and len(d.tables[0].rows) == len(b["decisions"]) + 1
    sizes = [r.font.size.pt for t in d.tables for row in t.rows for c in row.cells for p in c.paragraphs for r in p.runs if r.font.size]
    assert min(sizes + [r.font.size.pt for p in d.paragraphs for r in p.runs if r.font.size]) >= 10
    assert d.sections[0].left_margin.mm == pytest.approx(25.4, abs=0.1)


@pytest.mark.parametrize("which", list(M.ALL))
def test_a_good_memo_is_within_its_length(which, tmp_path):
    f, _ = saved(tmp_path, M.ALL[which])
    n = OM._pages_of(f)
    if not n:
        pytest.skip("nothing here draws a Word file")
    assert n <= M.ALL[which]["limit"]


@pytest.mark.parametrize("change, said", [
    (lambda t: re.sub(r"(?m)^\|.*\n", "", t, count=4), "opens without its decisions"),
    (lambda t: t.replace("## The rents carry the loan, except in 2030", "## Financing"), "name a subject: Financing"),
    (lambda t: t.replace("signs a €4.0 million reserve", "signs a reserve").replace("A reserve of €4.0 million", "A reserve"), "a condition is missing"),
    (lambda t: t.replace("€7.5 million", "a sum").replace("7.5", "7.4"), "7.5"),
    (lambda t: DX.FENCE.sub("", t), "it shows no chart"),
    (lambda t: t.replace("That covers", "The LTV is low. That covers"), "written out the first time they are used: LTV"),
])
def test_the_writer_hears_what_a_busy_reader_would_miss(change, said):
    got = MM.faults(change(M.LENDING["md"]), sheet(M.LENDING), 2, asked=M.LENDING["ask"])
    assert any(said in g for g in got), got


def test_an_abbreviation_explained_once_and_a_currency_are_fine():
    t = "The internal rate of return (IRR) is 12%. An IRR over 10% is enough. We pay SAR 120 million, or 32 USD a share."
    assert MM._abbreviations(t, "") == []
    assert MM._abbreviations("The DSCR falls.", "what is the DSCR") == []


def test_over_the_limit_the_writer_hears_where_the_length_is_and_what_stays():
    got = MM.faults(M.LENDING["md"], sheet(M.LENDING), 1, over=True, asked=M.LENDING["ask"])
    assert any("where the length is" in g and "never a condition, a limit, a fee or a risk" in g for g in got)


def test_a_document_without_decisions_is_left_alone():
    assert MM.faults("# Minutes\n\n## Attendance\n\nThe KPMG team came.", None) == []


def test_an_exhibit_that_cannot_be_drawn_gives_its_figures_and_never_its_code(tmp_path):
    md = "# Note\n\n" + M.block({"kind": "table", "head": "Three banks answered our request", "columns": ["Bank", "Offer"], "rows": [["A", "4.1%"], ["B", "4.3%"]]}) \
        + "\n\n```exhibits\n{not json\n```\n\nThe end."
    f, _ = saved(tmp_path, {"file": "n.docx", "title": None}, md)
    d = Document(f)
    assert [c.text for c in d.tables[0].rows[1].cells] == ["A", "4.1%"]
    assert "json" not in "\n".join(p.text for p in d.paragraphs)


def test_the_pdf_shows_the_figures_of_an_exhibit_and_never_its_code(tmp_path, monkeypatch):
    from pypdf import PdfReader
    monkeypatch.setattr(OM, "_project", lambda: tmp_path)
    text, err = OM.make_pdf(M.BUDGET["md"], str(tmp_path / "b.pdf"), M.BUDGET["title"])
    assert not err, text
    f = tmp_path / "b.pdf"
    said = "\n".join(p.extract_text() for p in PdfReader(f).pages)
    assert "Freight" in said and '"kind"' not in said


def test_the_free_check_takes_a_table_of_decisions_as_the_answer_and_still_wants_one(tmp_path):
    f, _ = saved(tmp_path, M.LENDING)
    rules = lambda p: {x["rule"] for x in doc_md.grade(str(p), "memo", "a memo")["fails"]}      # noqa: E731
    assert not rules(f) & {"W2", "W9", "W13"}
    slow = "# Site\n\nFounded in 1990, the site has six stores.\n\n| Year | Rent | Costs |\n|---|---|---|\n| 2026 | 11 | 3 |\n| 2027 | 12 | 4 |\n\n" + "The stores are cold and large. " * 40
    f, _ = saved(tmp_path, {"file": "slow.docx", "title": None}, slow)
    assert {"W2", "W13"} <= rules(f)


def test_a_figure_is_never_struck_through_by_the_limit(tmp_path):
    """1.08x under a covenant of 1.20x: the figure goes inside its column, measured in the document's own typeface."""
    import zipfile
    f = tmp_path / "talmere_memo.docx"
    OM.make_document(M.LENDING["md"], f.name, M.LENDING["title"], _path=f)
    with zipfile.ZipFile(f) as z:
        charts = [z.read(n).decode() for n in z.namelist() if n.startswith("word/charts/chart") and n.endswith(".xml")]
    cover = next(c for c in charts if "1.42" in c and "2030" in c)
    assert 'c:dLblPos val="inEnd"' in cover


def test_a_memo_is_in_one_language_whatever_one_of_its_charts_shows(tmp_path):
    """The first chart had figures with a decimal comma, the second had none and came out with "From, To, What is paid"."""
    first = '```exhibits\n[{"kind": "cases", "head": "Le rendement passe sous le coût du capital", "unit": "Rendement", "rows": [{"label": "Offre actuelle", "value": "8,9 %"}, {"label": "Offre relevée", "value": "6,8 %"}]}]\n```'
    flow = '```exhibits\n[{"kind": "flow", "head": "Le prix est payé en deux fois", "parties": ["Nous", "Vendeur"], "payments": [{"from": "Nous", "to": "Vendeur", "label": "90 M€ en janvier"}]}]\n```'
    for lang, heads in (("", ("From", "What is paid")), ('"lang": "fr", ', ("De", "Ce qui est versé"))):
        f = tmp_path / f"m{len(lang)}.docx"
        text, err = OM.make_document(f"## Le rendement baisse\n\n{first.replace('[{', '[{' + lang)}\n\n{flow}\n", f.name, "Offre sur Vauquelin", _path=f)
        cells = [c.text for t in Document(f).tables for r in t.rows for c in r.cells]
        assert not err and "Vendeur" in cells and all((h in cells) == bool(lang) for h in heads), cells
        assert all(any(c.text for c in t.rows[0].cells) for t in Document(f).tables), "an empty row of heads"


def test_what_turns_the_answer_and_its_ratio_are_on_the_page_that_shows_how():
    """The example for a decision that turns on a date: a reader with the page alone gets every figure again, and meets the date before the first chart."""
    md = M.FERRY["md"]
    parts = {k: float(re.search(p, md).group(1).replace(",", "")) for k, p in {
        "riders": r"Passengers \| ([\d,]+)", "seats": r"of ([\d,]+) seats", "each": r"passenger \| £([\d.]+)", "costs": r"route \| £([\d,]+)", "aid": r"council \| £([\d,]+)", "then": r"to £([\d,]+) a year"}.items()}
    need = lambda aid, each: (parts["costs"] - aid) / each                                                                            # noqa: E731
    pct = lambda n: f"{n / parts['seats']:.1%}"                                                                                       # noqa: E731
    assert [pct(parts["riders"]), pct(need(parts["aid"], parts["each"])), pct(need(parts["then"], parts["each"])), pct(need(parts["then"], parts["each"] + 1))] == ["61.0%", "58.3%", "66.7%", "60.0%"]
    gain = parts["riders"] * parts["each"] - (parts["costs"] - parts["aid"])
    assert f"lose {gain / parts['each'] / parts['riders']:.1%} of" in md and f"only {gain / (parts['each'] + 3) / parts['riders']:.1%} if" in md
    assert f"keep {need(parts['then'], parts['each'] + 1) / parts['riders']:.1%} of" in md
    assert [r["value"] for r in M._RESULT["rows"]] == [round((parts["riders"] * e - parts["costs"] + a) / 1000) for a, e in ((parts["aid"], 9), (parts["then"], 9), (parts["then"], 10))]
    assert md.index("turns on 1 July 2027") < md.index("```exhibits") < md.index("by 26 February 2027")
