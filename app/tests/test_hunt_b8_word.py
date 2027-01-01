"""Faults the standing hunt found in Word files, round 8: each test does what the person did."""
from __future__ import annotations

import docx
import pytest
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from test_hunt_b6 import shared  # noqa: F401

from meshpool_harness.agent import office_mcp_server as S


def arabic(folder, *lines, sz="24", cs="28", rtl=True):
    """A contract somebody typed in Word: text of 12 points, its Arabic of 14."""
    d = docx.Document()
    for t in lines:
        p = d.add_paragraph()
        p._p.get_or_add_pPr().append(OxmlElement("w:bidi"))
        rpr = p.add_run(t)._r.get_or_add_rPr()
        for tag, v in (("w:sz", sz), ("w:szCs", cs), ("w:rtl", "1" if rtl else None)):
            if v:
                el = OxmlElement(tag)
                el.set(qn("w:val"), v)
                rpr.append(el)
    d.save(folder / "عقد.docx")
    return folder / "عقد.docx"


def sizes(paragraphs):
    """(text size, size of its Arabic) of each run with words, in half points."""
    def of(r, tag):
        el = r._r.rPr.find(qn(tag)) if r._r.rPr is not None else None
        return None if el is None else el.get(qn("w:val"))
    return [(of(r, "w:sz"), of(r, "w:szCs")) for p in paragraphs for r in p.runs if r.text.strip()]


def edit(f, *ops):
    said, bad = S.edit_office_file(str(f), list(ops))
    return said, bad, docx.Document(f)


CLAUSES = ("المادة الأولى: مدة العقد سنتان.", "المادة الثانية: السعر ٥٠٠ جنيه.")


@pytest.mark.parametrize("op", [
    {"op": "insert_after", "find": "المادة الأولى", "text": "المادة الأولى مكرر: غرامة."},
    {"op": "insert_after", "find": "المادة الأولى", "text": "المادة الأولى مكرر: غرامة.", "tracked": True},
    {"op": "insert_before", "find": "المادة الثانية", "text": "المادة الأولى مكرر: **غرامة**."},
    {"op": "append_paragraph", "text": "المادة الثالثة: غرامة."}])
@pytest.mark.parametrize("cs", ["28", None])
def test_a_new_clause_has_the_arabic_size_of_its_neighbours(shared, op, cs):  # noqa: F811
    _said, bad, d = edit(arabic(shared, *CLAUSES, cs=cs), op)
    got = set(sizes(d.paragraphs)) or {("24", cs)}
    new = {(r.find(qn("w:rPr")).find(qn("w:sz")).get(qn("w:val")), None if (x := r.find(qn("w:rPr")).find(qn("w:szCs"))) is None else x.get(qn("w:val")))
           for r in d.element.body.iter(qn("w:r"))}
    assert not bad and got == new == {("24", cs)}


def test_a_size_asked_for_is_the_size_of_the_arabic_too(shared):  # noqa: F811
    f = arabic(shared, *CLAUSES)
    _said, _bad, d = edit(f, {"op": "format_text", "find": CLAUSES[0], "size": 16})
    assert sizes(d.paragraphs) == [("32", "32"), ("24", "28")]
    _said, _bad, d = edit(arabic(shared, *CLAUSES, cs=None), {"op": "format_text", "find": CLAUSES[0], "size": 16})
    assert sizes(d.paragraphs) == [("32", "32"), ("24", None)]
    _said, _bad, d = edit(arabic(shared, "The term is two years.", cs=None, rtl=False), {"op": "format_text", "find": "two", "size": 16})
    assert ("32", None) in sizes(d.paragraphs)


def test_bold_and_a_font_asked_for_show_on_arabic_too(shared):  # noqa: F811
    """"formatted ... in 1 place": Word showed the words as before, its Arabic has a bold and a font of its own."""
    f = arabic(shared, *CLAUSES)
    _said, bad, d = edit(f, {"op": "format_text", "find": "سنتان", "bold": True, "italic": True, "font": "Arial"})
    r = next(r for r in d.paragraphs[0].runs if r.text == "سنتان")
    assert not bad and (r.bold, r.font.cs_bold, r.italic, r.font.cs_italic) == (True,) * 4 and r._r.rPr.rFonts.get(qn("w:cs")) == "Arial"
    _said, _bad, d = edit(f, {"op": "format_text", "find": "سنتان", "bold": False})
    r = next(r for r in d.paragraphs[0].runs if "سنتان" in r.text)
    assert not r.bold and not r.font.cs_bold
    _said, _bad, d = edit(arabic(shared, "The term is two years.", cs=None, rtl=False), {"op": "format_text", "find": "two", "bold": True, "font": "Arial"})
    r = next(r for r in d.paragraphs[0].runs if r.text == "two")
    assert r.bold and r.font.cs_bold is None and r._r.rPr.rFonts.get(qn("w:cs")) is None


def test_small_print_put_into_an_arabic_contract_is_small(shared):  # noqa: F811
    _said, bad, d = edit(arabic(shared, *CLAUSES), {"op": "insert_after", "find": "المادة الثانية", "text": "| المنطقة | المبيعات |\n|---|---|\n| أوروبا | 5 |\n\n*الجدول الأول: المبيعات*"})
    assert not bad and sizes([p for p in d.paragraphs if "الجدول" in p.text]) == [("18", "18")]
    cells = sizes([p for c in d.tables[0]._cells for p in c.paragraphs])
    assert all(cs in (None, sz) for sz, cs in cells)


def test_a_new_arabic_document_still_has_a_size_for_its_arabic(shared):  # noqa: F811
    assert not S.make_document("# تقرير\n\nالمبيعات زادت.\n\n| المنطقة | المبيعات |\n|---|---|\n| أوروبا | 5 |\n\n*الجدول الأول: المبيعات*", "تقرير.docx")[1]
    d = docx.Document(next(shared.glob("*.docx")))
    assert ("18", "18") in sizes(d.paragraphs)
    assert d.styles["Heading 1"].element.rPr.find(qn("w:szCs")).get(qn("w:val")) == d.styles["Heading 1"].element.rPr.find(qn("w:sz")).get(qn("w:val"))


# ---------- the nearest text ----------

@pytest.mark.parametrize("find,near", [("المادة الاولى", CLAUSES[0]), ("الماده الأولى مدة العقد", CLAUSES[0]), ("فاتورة الكهرباء", ""), ("السعر ٥٠٠ جنية", CLAUSES[1])])
def test_arabic_typed_without_its_hamza_names_the_nearest_text(shared, find, near):  # noqa: F811
    f = arabic(shared, *CLAUSES)
    said, bad, d = edit(f, {"op": "replace_text", "find": find, "replace": "البند"})
    assert bad and (f"The nearest text in the file is {near!r}" in said if near else "nearest" not in said)
    assert [p.text for p in d.paragraphs] == list(CLAUSES)


# ---------- the language a made document says it is in ----------

def language(f):
    el = docx.Document(f).styles.element.find(f"{qn('w:docDefaults')}/{qn('w:rPrDefault')}/{qn('w:rPr')}/{qn('w:lang')}")
    return [el.get(qn(f"w:{k}")) for k in ("val", "eastAsia", "bidi")]


@pytest.mark.parametrize("text,tags", [
    ("Dear Ms Hale,\n\nThank you for your letter. We have looked at the invoice and will send the credit note this week.", ["en-US", "en-US", "ar-SA"]),
    ("Sehr geehrte Frau Hale,\n\nvielen Dank für Ihr Schreiben. Wir senden die Gutschrift diese Woche.", [None, "en-US", "ar-SA"]),
    ("Wir haben die Rechnung geprüft und senden die Gutschrift diese Woche, damit die Zahlung noch im März erfolgen kann.\n\n" * 4 +
     'Im Vertrag steht "the terms of use and this licence".', [None, "en-US", "ar-SA"]),
    ("Madame,\n\nNous avons vérifié la facture et nous enverrons l'avoir cette semaine.", [None, "en-US", "ar-SA"]),
    ("Уважаемая госпожа, спасибо за письмо.", [None, "en-US", "ar-SA"]), ("Αγαπητή κυρία, ευχαριστούμε για το γράμμα.", ["el-GR", "en-US", "ar-SA"]),
    ("زادت المبيعات بنسبة ٢٢٪ في مارس.", [None, "en-US", "ar-SA"]), ("שלום רב, תודה על המכתב.", [None, "en-US", "he-IL"]),
    ("三月三日付のお手紙ありがとうございます。", [None, "ja-JP", "ar-SA"]), ("感谢您三月三日的来信。", [None, None, "ar-SA"]),
    ("زادت المبيعات في مارس.\n\nThe sales of the company went up and we will pay the rest this year.", ["en-US", "en-US", "ar-SA"])])
def test_a_document_says_the_language_it_is_in_or_none(shared, text, tags):  # noqa: F811
    """A German letter was marked English (US): a red line under every word of it in Word."""
    said, bad = S.make_document(text, "note.docx")
    assert not bad, said
    assert language(next(shared.glob("*.docx"))) == tags


def test_a_research_report_says_it_too(tmp_path):
    from engines.research import library as L
    assert language(L._to_docx("# Der Markt\n\nWir haben die Zahlen geprüft.", tmp_path / "a.docx"))[0] is None
    assert language(L._to_docx("# The market\n\nThe sales of this year are up and it is good.", tmp_path / "b.docx"))[0] == "en-US"


def test_the_persons_own_file_keeps_its_language(shared):  # noqa: F811
    f = arabic(shared, "Der Vertrag läuft zwei Jahre.", cs=None, rtl=False)
    was = language(f)
    edit(f, {"op": "append_paragraph", "text": "Die Kündigung ist schriftlich."})
    assert language(f) == was == ["en-US", "en-US", "ar-SA"]
