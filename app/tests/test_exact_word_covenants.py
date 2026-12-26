"""A covenant table in a facility agreement that somebody else is working on: footnote, comment, tracked change, link,
header, two tables. One figure changes and the rest of the file says what it said, in English, French and Arabic."""
from __future__ import annotations

import pytest
from docx import Document
from docx.oxml import OxmlElement, parse_xml
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml.ns import nsdecls, qn

from meshpool_harness.agent import office_mcp_server as O
from tests.exact_parts import differs, parts, says

WORDS = {
    "en": ("Northfield Cold Storage Limited", "Leverage", "Net debt to EBITDA must not exceed 3.50x at any test date.", "3.50x", "3.25x", "Covenant", "Limit",
           "Interest cover", "2.00x"),
    "fr": ("Entrepôts Valmy SAS", "Levier", "Le ratio dette nette / EBITDA ne dépasse pas 3,50x à chaque date de test.", "3,50x", "3,25x", "Engagement", "Seuil",
           "Couverture des intérêts", "2,00x"),
    "ar": ("شركة وادي النخيل للتبريد", "الرافعة المالية", "يجب ألا يتجاوز صافي الدين إلى الأرباح 3.50x في أي تاريخ اختبار.", "3.50x", "3.25x", "التعهد", "الحد",
           "تغطية الفوائد", "2.00x"),
}


def agreement(path, lang):
    name, lev, rule, was, _new, head, limit, cover, two = WORDS[lang]
    d = Document()
    d.sections[0].header.paragraphs[0].text = name
    d.add_heading(lev, 1)
    p = d.add_paragraph()
    a, b = rule.split(was)
    p.add_run(a)
    p.add_run(was).bold = True
    r = p.add_run(b)
    if lang == "ar":
        p._p.get_or_add_pPr().append(OxmlElement("w:bidi"))
    r._r.append(parse_xml(f'<w:footnoteReference {nsdecls("w")} w:id="2"/>'))
    notes = "".join(f'<w:footnote {k} w:id="{i}"><w:p><w:r>{x}</w:r></w:p></w:footnote>' for i, k, x in (
        (0, 'w:type="separator"', "<w:separator/>"), (1, 'w:type="continuationSeparator"', "<w:continuationSeparator/>"),
        (2, "", "<w:footnoteRef/><w:t> Schedule 4</w:t>")))
    d.part.relate_to(Part(PackURI("/word/footnotes.xml"), "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml",
                          f'<w:footnotes {nsdecls("w")}>{notes}</w:footnotes>'.encode(), d.part.package),
                     "http://schemas.openxmlformats.org/officeDocument/2006/relationships/footnotes")
    d.add_comment(p.runs[1], text="Agreed with counsel?", author="Lina")
    ins = parse_xml(f'<w:ins {nsdecls("w")} w:id="77" w:author="Marc" w:date="2026-11-02T09:00:00Z"><w:r><w:t xml:space="preserve"> (tested quarterly)</w:t></w:r></w:ins>')
    p._p.append(ins)
    for rows in ([(head, limit), (lev, was), (cover, two)], [("Fee", "%"), ("Arrangement", was)]):
        t = d.add_table(rows=len(rows), cols=2, style="Table Grid")
        for i, row in enumerate(rows):
            for j, v in enumerate(row):
                t.cell(i, j).text = v
        t.cell(1, 1).paragraphs[0].runs[0].bold = True
        t.cell(1, 1)._tc.get_or_add_tcPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:fill="FFF2CC"/>'))
        d.add_paragraph()
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), d.part.relate_to("https://example.com/facility", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", is_external=True))
    link.append(parse_xml(f'<w:r {nsdecls("w")}><w:t>facility</w:t></w:r>'))
    d.add_paragraph()._p.append(link)
    d.save(path)


@pytest.fixture()
def doc(tmp_path, monkeypatch, request):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    monkeypatch.setattr(O._CALL, "asked", None, raising=False)
    agreement(tmp_path / "Facility.docx", request.param)
    return tmp_path / "Facility.docx", WORDS[request.param]


def only_these_words_moved(was: bytes, now, old: str, new: str, times: int):
    assert differs(was, now) == {"word/document.xml"}
    a, b = says(parts(was)["word/document.xml"]), says(parts(now)["word/document.xml"])
    changed = [i for i, (x, y) in enumerate(zip(a.split(b"<w:t"), b.split(b"<w:t"))) if x != y]
    assert len(changed) == times and a.count(b"<w:r>") == b.count(b"<w:r>")
    assert b.replace(new.encode(), old.encode()) == a


@pytest.mark.parametrize("doc", list(WORDS), indirect=True)
def test_one_limit_in_the_covenant_table(doc):
    path, w = doc
    was = path.read_bytes()
    msg, err = O.edit_office_file(path.name, [{"op": "set_table_cell", "table": 1, "row": 2, "column": w[6], "text": w[4]}])
    assert not err and "Not done" not in msg, msg
    only_these_words_moved(was, path, w[3], w[4], 1)
    assert [[c.text for c in r.cells] for r in Document(path).tables[0].rows][1] == [w[1], w[4]]
    assert Document(path).tables[0].cell(1, 1).paragraphs[0].runs[0].bold


@pytest.mark.parametrize("doc", list(WORDS), indirect=True)
def test_the_clause_sent_back_whole_changes_one_figure(doc):
    path, w = doc
    was = path.read_bytes()
    msg, err = O.edit_office_file(path.name, [{"op": "replace_text", "find": w[2], "replace": w[2].replace(w[3], w[4])}])
    assert not err and "Not done" not in msg, msg
    only_these_words_moved(was, path, w[3], w[4], 1)


@pytest.mark.parametrize("doc", ["en", "fr"], indirect=True)
def test_a_redline_marks_the_figure_and_not_the_clause(doc):
    path, w = doc
    O.edit_office_file(path.name, [{"op": "tracked_replace", "find": w[2], "replace": w[2].replace(w[3], w[4])}])
    body = Document(path).element.body
    assert ["".join(t.text for t in x.iter(qn("w:delText"))) for x in body.iter(qn("w:del"))] == [w[3]]
    assert ["".join(t.text for t in x.iter(qn("w:t"))) for x in body.iter(qn("w:ins"))] == [w[4], " (tested quarterly)"]


@pytest.mark.parametrize("doc", list(WORDS), indirect=True)
def test_a_column_for_the_next_test_date(doc):
    path, w = doc
    msg, err = O.edit_office_file(path.name, [{"op": "add_column", "table": 1, "values": ["Q4 2027", "3.00x", "2.25x"]}])
    assert not err, msg
    t = Document(path).tables[0]
    assert [[c.text for c in r.cells] for r in t.rows] == [[w[5], w[6], "Q4 2027"], [w[1], w[3], "3.00x"], [w[7], w[8], "2.25x"]]
    assert t.cell(1, 2).paragraphs[0].runs[0].bold and len(Document(path).tables[1].columns) == 2
