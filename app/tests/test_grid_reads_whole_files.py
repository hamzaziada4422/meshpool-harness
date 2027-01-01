"""The document grid reads the whole of each file and says "not found" only when it has looked everywhere (31 Dec 2026: the answer on page 110
of 120, an Arabic contract asked about in English, and a call that failed were all written as "Not found in the documents").

Doors: Corpus.add_file(path, whole=True, own=True), Source.path and Source.unread, grid.grid(...), Cell.state (found, not_found, failed,
unread) and Cell.quote, library.parse_numbers. The model is a stand-in (build_desk.Reader)."""
import json
import re

import pytest
from openpyxl import Workbook, load_workbook

import build_desk as D
from engines.research import grid as G
from engines.research import library as R

TERMINATION = "Break option. The lessee may hand the premises back after giving ninety days of written warning to the landlord. " * 2


def _asked(tmp_path, path, question, reader, **kw):
    c = R.Corpus(str(tmp_path / "store"), now="2026-12-31")
    s = D.whole(c, path, **kw)
    assert s is not None, c.failures
    return G.grid(c, {"Lease": [s.id]}, [question], client=reader, model="stand-in", workers=1).get(0, 0), c, s


# --------------------------------------------------------------------------------------------- nothing is left unread
def test_an_answer_after_page_80_is_found_with_its_page(tmp_path):
    p = D.long_pdf(tmp_path / "lease.pdf", 120, {110: "Deposit. The tenant pays a security deposit of EGP 64,500 on the day the lease is signed. " * 2})
    reader = D.Reader({"security deposit": ("EGP 64,500", "EGP 64,500", "a security deposit of EGP 64,500")})
    cell, c, _ = _asked(tmp_path, p, "How large is the security deposit?", reader)
    assert cell.ok and cell.answer == "EGP 64,500" and cell.state == "found", cell
    assert c.passage(cell.citations[0]).page == 110


def test_the_rows_at_the_end_of_a_long_sheet_are_read(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.append(["Shop", "Rent"])
    for n in range(1, 900):
        ws.append([f"Shop {n}", 1000 + n])
    ws.append(["Fayoum kiosk", 77123])
    wb.save(tmp_path / "rents.xlsx")
    reader = D.Reader({"Fayoum": ("77123", "77123", "77123")})
    cell, *_ = _asked(tmp_path, tmp_path / "rents.xlsx", "What is the rent of the Fayoum kiosk?", reader)
    assert cell.ok and cell.answer == "77123", cell


def test_a_file_whose_end_can_not_be_read_is_never_not_found(tmp_path, monkeypatch):
    from meshpool_harness import docread
    p, real = D.long_pdf(tmp_path / "lease.pdf", 120, {}), docread.extract

    def torn(path, *a, pages=None, **k):
        if pages and any(int(n) > 80 for n in docread.re.findall(r"\d+", str(pages))):
            raise OSError("the page tree is damaged")
        return real(path, *a, pages=pages, **k)
    monkeypatch.setattr(docread, "extract", torn)
    cell, _, s = _asked(tmp_path, p, "How large is the security deposit?", D.Reader({}))
    assert not cell.ok and cell.answer != G.NOT_FOUND, cell
    assert cell.state == "unread" and "81" in D.said(s.unread) and "damaged" in D.said(s.unread), s


def test_a_scan_whose_reading_fails_is_named_and_not_called_not_found(tmp_path, monkeypatch):
    """The sentence of the failed call stood in the place of the page's text, so every page counted as read (review, 1 Jan 2027)."""
    from meshpool_harness import docread
    real = docread.extract

    def extract(path, *a, pages=None, **k):
        text = real(path, *a, pages=pages, **k)
        return text.replace("## Page 3", "## Page 3 (scanned, could not be read)\nThe model call failed: RuntimeError: HTTP 500", 1) if "## Page 3" in text else text
    monkeypatch.setattr(docread, "extract", extract)
    p = D.pdf(tmp_path / "lease.pdf", [D.FILLER.format(n=n) * 3 for n in (1, 2)] + [""])
    c = R.Corpus(str(tmp_path / "store"), now="2027-01-01")
    s = D.whole(c, p)
    assert len(s.unread) == 1 and "page 3" in s.unread[0], s.unread
    assert not [x for x in c.passages.values() if "HTTP 500" in x.text]
    cell = G.grid(c, {"Lease": [s.id]}, ["Monthly rent"], client=D.Reader({}), model="stand-in").get(0, 0)
    assert cell.state == "unread" and cell.answer == G.UNREAD and "page 3" in cell.note, cell


# ------------------------------------------------------------------------------- a question in other words, another language
@pytest.mark.parametrize("name", ["other words", "Arabic, short", "Arabic, long"])
def test_the_model_is_asked_although_no_word_of_the_question_is_in_the_file(name, tmp_path):
    ar = "يحق للمستأجر إنهاء هذا العقد بعد إخطار المالك كتابة قبل ٩٠ يوما من التاريخ المطلوب. "
    other = "يلتزم الطرفان بالمحافظة على المكان وإبلاغ الطرف الآخر بأي تلف يحدث فيه خلال مدة التعاقد. "
    if name == "other words":
        p, words = D.long_pdf(tmp_path / "lease.pdf", 60, {41: TERMINATION}), "ninety days of written warning"
        answer = "After ninety days of written warning"
    else:
        body = [other * 6 for _ in range(1 if name.endswith("short") else 120)]
        p, words, answer = D.word(tmp_path / "عقد.docx", *body, ar * 2, *body), "قبل ٩٠ يوما", "90 days"
    reader = D.Reader({"tenant leave": (words, answer, words)})
    cell, *_ = _asked(tmp_path, p, "How can the tenant leave early?", reader)
    assert reader.asked, "the model was never asked"
    assert cell.ok and cell.answer == answer, cell


def test_not_found_is_said_after_every_passage_was_read(tmp_path):
    """The right file: a contract without the clause stays "Not found", and by then the model has seen all of it."""
    p = D.long_pdf(tmp_path / "lease.pdf", 60, {41: TERMINATION})
    reader = D.Reader({})
    cell, c, _ = _asked(tmp_path, p, "Is there a cap on service charges?", reader)
    assert cell.answer == G.NOT_FOUND and not cell.ok, cell
    seen = D._flat(" ".join(reader.asked))
    assert [q.id for q in c.passages.values() if D._flat(q.text)[:120] not in seen] == []
    assert cell.state == "not_found", cell


def test_the_words_of_a_short_slide_are_read(tmp_path):
    """The lines right under a heading were taken for the heading: a slide of one sentence was in no passage (31 Dec 2026)."""
    got = R.split_passages("# plan.pptx\n2 slides\n\n## Slide 1: Deposit\nEGP 5,000 for each kiosk\n\n## Slide 2: End\nThe term ends in 2031")
    text = "\n".join(t for t, _, _ in got)
    assert "EGP 5,000 for each kiosk" in text and "The term ends in 2031" in text and [s for t, _, s in got if "5,000" in t] == ["Slide 1: Deposit"], got


def test_a_row_of_a_table_is_never_cut_in_two():
    rows = [f"| Shop {n}. Main street | Cairo | {1000 + n}.5 |" for n in range(200)]
    got = R.split_passages("# rents.xlsx\nSheets: Rents\n\n## Sheet: Rents (201 rows x 3 columns)\n" + "\n".join(rows))
    assert [line for t, _, _ in got for line in t.split("\n") if line.startswith("|")] == rows
    assert {s for t, _, s in got if "Shop" in t} == {"Sheet: Rents (201 rows x 3 columns)"}


# --------------------------------------------------------------------------------------------- whose answer it is
def test_two_files_with_the_same_text_are_two_sources(tmp_path):
    text = "The monthly rent is EGP 12,000 and is paid in advance on the first day of each month to the landlord's account. " * 2
    c = R.Corpus(str(tmp_path / "store"))
    ids = []
    for n in ("a.txt", "b.txt"):
        (tmp_path / n).write_text(text, encoding="utf-8")
        ids.append(D.whole(c, tmp_path / n).id)
    assert len(set(ids)) == 2
    g = G.grid(c, {"a.txt": [ids[0]], "b.txt": [ids[1]]}, ["Monthly rent"], client=D.Reader({"Monthly rent": ("EGP 12,000", "EGP 12,000", "EGP 12,000")}), model="stand-in")
    assert [g.get(i, 0).citations[0].split(".")[0] for i in (0, 1)] == ids
    assert [str(c.sources[i].path).endswith(n) for i, n in zip(ids, ("a.txt", "b.txt"))] == [True, True]


def test_a_call_that_failed_is_not_an_answer(tmp_path):
    def boom(_):
        raise ConnectionError("the line was cut")
    p = D.word(tmp_path / "lease.docx", TERMINATION)
    cell, *_ = _asked(tmp_path, p, "How much warning does the lessee give?", D.Reader({}, boom))
    assert cell.answer != G.NOT_FOUND and cell.answer.startswith("Not answered") and not cell.ok and cell.state == "failed", cell
    assert (cell.answer + cell.note).strip() != "Not answered"           # with the reason


def test_not_there_not_read_and_failed_read_differently_to_the_person(tmp_path, monkeypatch):
    """In the grid and in the workbook: three rows with no answer, for three reasons, are three different sentences."""
    from openpyxl import load_workbook
    from meshpool_harness import docread
    whole, torn, cut = D.long_pdf(tmp_path / "whole.pdf", 3, {}), D.long_pdf(tmp_path / "torn.pdf", 90, {}), D.word(tmp_path / "cut.docx", TERMINATION)
    real = docread.extract

    def extract(path, *a, pages=None, **k):
        if "torn" in str(path) and pages and any(int(n) > 80 for n in docread.re.findall(r"\d+", str(pages))):
            raise OSError("the page tree is damaged")
        return real(path, *a, pages=pages, **k)

    def boom(said):
        if "ninety days" in said:
            raise ConnectionError("the line was cut")
    monkeypatch.setattr(docread, "extract", extract)
    c = R.Corpus(str(tmp_path / "store"), now="2026-12-31")
    g = G.grid(c, {n: [D.whole(c, p).id] for n, p in (("whole", whole), ("torn", torn), ("cut", cut))}, ["What does each clause say about damage?"], client=D.Reader({}, boom), model="stand-in")
    ws = load_workbook(G.to_excel(g, c, str(tmp_path / "g.xlsx"))).worksheets[0]
    for texts in ([g.get(i, 0).answer for i in range(3)], [ws.cell(i, 2).value for i in (2, 3, 4)]):
        assert texts[0] == G.NOT_FOUND and len(set(texts)) == 3, texts


@pytest.mark.parametrize("quote, good", [("giving ninety days of written warning", True), ("giving  ninety days\nof written warning", True),
                                         ("giving sixty days of written warning", False), ("the tenant may leave whenever it likes", False)])
def test_the_words_quoted_stand_in_the_passage(quote, good, tmp_path):
    p = D.word(tmp_path / "lease.docx", TERMINATION)
    reader = D.Reader({"give warning": ("ninety days", "With written warning", quote)})
    cell, *_ = _asked(tmp_path, p, "How does the lessee give warning?", reader)
    assert cell.ok == good, cell
    if good:
        assert D._flat(cell.quote) == D._flat(quote)
    else:
        assert "With written warning" not in cell.answer


# ------------------------------------------------------------------------------------------------- Arabic figures
@pytest.mark.parametrize("text, value, unit", [("١٬٢٥٠", 1250, ""), ("١٢٬٣٤٥٬٦٧٨", 12345678, ""), ("١٢٫٥٪", 12.5, "%"), ("١٢٫٥ ٪", 12.5, "%"), ("۱٬۲۵۰", 1250, ""), ("١٢٥٠", 1250, "")])
def test_arabic_digits_are_one_number(text, value, unit):
    got = R.parse_numbers(f"الإيجار {text} شهريا")
    assert [(n.value, n.unit) for n in got] == [(value, unit)], got


def test_a_right_answer_in_either_digits_is_accepted_and_a_wrong_one_is_not():
    given = {"S1.p1": "الإيجار الشهري ١٬٢٥٠ جنيها ويزيد ٧٫٥٪ كل سنة"}
    for answer in ("1,250", "١٬٢٥٠", "7.5%", "٧٫٥٪"):
        assert G.check_cell(answer, ["S1.p1"], given) is None, answer
    for answer in ("1,350", "250", "١٬٣٥٠", "8.5%"):
        assert G.check_cell(answer, ["S1.p1"], given), answer


@pytest.mark.skipif(not __import__("engines.forge.common", fromlist=["x"]).find_soffice(), reason="LibreOffice not installed")
def test_arabic_digits_of_a_pdf_are_read_in_their_order(tmp_path):
    """A PDF that LibreOffice made of an Arabic contract: 12,500 came out of the text layer as 00521 (docread, 31 Dec 2026)."""
    import subprocess
    from engines.forge.common import find_soffice
    d = D.word(tmp_path / "عقد.docx", "قيمة الإيجار الشهري ١٢٬٥٠٠ جنيه تدفع مقدما في أول كل شهر إلى حساب المالك في البنك المذكور أدناه. " * 2)
    subprocess.run([find_soffice(), f"-env:UserInstallation={(tmp_path / 'lo').as_uri()}", "--headless", "--convert-to", "pdf", "--outdir", str(tmp_path), d], check=True, capture_output=True, timeout=120)
    c = R.Corpus(str(tmp_path / "store"))
    s = D.whole(c, tmp_path / "عقد.pdf")
    got = {n.value for p in c.passages.values() if p.source_id == s.id for n in R.parse_numbers(p.text)}
    assert 12500 in got, got


# ------------------------------------------------------------------------------------------ what is right today stays
def test_the_numbers_of_an_english_text_are_read_as_before():
    got = [(n.value, n.unit) for n in R.parse_numbers("Revenue of $12.4 billion, up 9%, at 3.2x and 1,250 shops in 2025")]
    assert got == [(12.4e9, "USD"), (9, "%"), (3.2, "x"), (1250, "")]


def test_a_store_written_before_opens(tmp_path):
    old = {"created": "2026-11-13", "queries": [], "failures": [], "sources": [{"id": "S1", "title": "Alpha 10-K", "url": None, "publisher": "Alpha", "date": None, "retrieved": "2026-11-13",
           "tier": 1, "kind": "provided document", "sha": "abc", "duplicate_of": None, "n_passages": 1, "note": None}],
           "passages": [{"id": "S1.p1", "source_id": "S1", "text": "Alpha revenue was $12.4 billion.", "page": 3, "section": None}]}
    (tmp_path / R.STORE).write_text(json.dumps(old), encoding="utf-8")
    c = R.Corpus(str(tmp_path))
    assert not c.load_error and c.passage("S1.p1").page == 3
    c.save()
    assert R.Corpus(str(tmp_path)).sources["S1"].title == "Alpha 10-K"


def test_without_own_the_same_text_is_still_one_source(tmp_path):
    """Research counts a copied article once: only a grid's files are each their own."""
    c = R.Corpus(str(tmp_path / "store"))
    text = "The monthly rent is EGP 12,000 and is paid in advance on the first day of each month to the landlord's account. " * 2
    for n in ("a.txt", "b.txt"):
        (tmp_path / n).write_text(text, encoding="utf-8")
    assert c.add_file(tmp_path / "a.txt").id == c.add_file(tmp_path / "b.txt").id


# ------------------------------------------------------------------------- an agent that reads for itself: "not found" only of what it was given
ASK = "What are the capital commitments?"
FAR = "Orders placed and not yet delivered came to 61.3 at the year end."


def _long(path, at=None, n=400):
    """A long text; the answer stands far down, in words that are not those of the question."""
    paras = [f"Paragraph {k} speaks of matters of the ordinary course of trade and of nothing else that anyone could want to know about it here." for k in range(n)]
    if at is not None:
        paras[at] = FAR
    path.write_text("\n\n".join(paras), encoding="utf-8")


def _empty(folder, name, **kw):
    text, bad = D.office("document_grid", folder, model=None, files=[name], questions=[ASK], answers=[{"file": name, "question": ASK, "answer": "", "quote": ""}], **kw)
    assert not bad, text
    return text


def test_an_empty_answer_is_not_not_found_while_a_part_was_never_handed_out(tmp_path):
    _long(tmp_path / "long.txt", at=333)
    text, bad = D.office("document_grid", tmp_path, model=None, files=["long.txt"], questions=[ASK])
    assert not bad and FAR not in text, "the answer must stand in a part that does not come at once"
    seen, n = {text.split("Open:")[1]}, 0
    while FAR not in text:
        text, n = _empty(tmp_path, "long.txt", save_as="o.xlsx"), n + 1
        assert G.NOT_FOUND not in text and "not found in the documents" not in text and G.SO_FAR in text and re.search(r"not read yet: about \d+% of its text", text), text[:900]
        assert text.split("Open:")[1] not in seen and n < 20, "the same part came again"
        seen.add(text.split("Open:")[1])
    ws = load_workbook(tmp_path / "o.xlsx")["Grid"]
    assert ws["B2"].value == G.SO_FAR and "not read yet" in ws["B2"].comment.text
    text, bad = D.office("document_grid", tmp_path, model=None, files=["long.txt"], questions=[ASK], answers=[{"file": "long.txt", "question": ASK, "answer": "61.3", "quote": FAR}])
    assert not bad and "1 answered" in text, text


def test_a_long_file_that_was_handed_out_to_its_end_is_not_found(tmp_path):
    _long(tmp_path / "long.txt", n=150)
    text = D.office("document_grid", tmp_path, model=None, files=["long.txt"], questions=[ASK])[0]
    given = text
    for _ in range(10):
        text = _empty(tmp_path, "long.txt")
        if G.NOT_FOUND in text:
            break
        given += text
    assert G.NOT_FOUND in text and "not read yet" not in text, text[:600]
    assert all(f"Paragraph {k} speaks" in given for k in range(150)), "it was called read, and a part never came"


def test_an_empty_answer_for_a_long_file_that_never_came_is_not_taken(tmp_path):
    _long(tmp_path / "long.txt", at=333)
    text = _empty(tmp_path, "long.txt")
    assert G.NOT_FOUND not in text and "has not handed out the text of the file" in text and "Paragraph 0 speaks" in text, text[:900]


def test_the_pages_that_were_not_read_are_named(tmp_path):
    D.pdf(tmp_path / "L.pdf", [f"Part {k} of the lease. " + " ".join(f"Clause {k}.{n} is about the upkeep of the stairs of house {n} and says nothing else." for n in range(12)) for k in range(1, 21)])
    D.office("document_grid", tmp_path, model=None, files=["L.pdf"], questions=[ASK])
    text = _empty(tmp_path, "L.pdf")
    assert re.search(r"not read yet: pages? \d+(?: to 20)?", text) and G.NOT_FOUND not in text, text[:900]


def test_the_words_with_the_text_do_not_say_that_a_part_is_the_whole_file(tmp_path):
    _long(tmp_path / "long.txt", at=333)
    text = D.office("document_grid", tmp_path, model=None, files=["long.txt"], questions=[ASK])[0]
    assert "the text below does not say it" in text and "you read the whole file" not in text, text[:900]
