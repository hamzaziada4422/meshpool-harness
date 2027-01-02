"""A file is read by what is in it, not by its ending, and a file that can't be read gets plain words: what is wrong and
what to do. No class name, no path. A right file reads as before and is never called wrong."""
from __future__ import annotations

import io
import re
import time
import zipfile

import pytest

from tests import bring_files as BF
from meshpool_harness import docread
from meshpool_harness import pdfpages as PP

TECH = re.compile(r"\b\w+(?:Error|Exception|Found|File)\b:|Traceback|[/\\](?:tmp|home|Users|private)\b|\bNoneType\b|\bpypdf|\bzipfile|\bStream has")
DO = re.compile(r"\b(?:ask|save|download|copy|attach|send|remove|open|export|get|share|choose)\b", re.I)     # a next step


@pytest.fixture(autouse=True)
def _fresh(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))


def _half(p, data: bytes):
    p.write_bytes(data[:len(data) // 2])


def _saved(make) -> bytes:
    b = io.BytesIO()
    make(b)
    return b.getvalue()


def _word(b):
    import docx
    d = docx.Document()
    for _ in range(40):
        d.add_paragraph(BF.MEMO)
    d.save(b)


def _book(b):
    import openpyxl
    wb = openpyxl.Workbook()
    for i in range(300):
        wb.active.append([f"Item {i}", i * 7])
    wb.save(b)


BROKEN = {
    "locked": ("locked.pdf", BF.locked), "cut pptx": ("Board pack.pptx", BF.cut_deck), "half pdf": ("half.pdf", lambda p: _half(p, BF._contract_bytes())),
    "half docx": ("half.docx", lambda p: _half(p, _saved(_word))), "half xlsx": ("half.xlsx", lambda p: _half(p, _saved(_book))),
    "noise docx": ("odd.docx", lambda p: p.write_bytes(b"\x07\x9c\x00\x11" * 900)), "noise pdf": ("odd.pdf", lambda p: p.write_bytes(b"\x07\x9c\x00\x11" * 900)),
    "empty pdf": ("zero.pdf", lambda p: p.write_bytes(b"")), "empty xlsx": ("zero.xlsx", lambda p: p.write_bytes(b""))}


@pytest.mark.parametrize("case", BROKEN)
def test_a_broken_file_gets_plain_words_and_a_next_step(tmp_path, case):
    name, make = BROKEN[case]
    make(tmp_path / name)
    text = docread.extract(tmp_path / name)
    assert isinstance(text, docread.Unread), text[:300]
    assert name in text and DO.search(text) and not TECH.search(text), text[:300]


def test_an_empty_word_file_is_said_to_be_empty(tmp_path):
    BF.empty_word(tmp_path / "letter.docx")
    text = docread.extract(tmp_path / "letter.docx")
    assert re.search(r"no text|nothing in it|is empty", text, re.I), text


MISNAMED = {
    "pdf as docx": ("Supply agreement.docx", BF.pdf_named_docx, "PDF", "delivers the goods"),
    "word as pdf": ("memo.pdf", lambda p: p.write_bytes(_saved(_word)), "Word", "pack your desk"),
    "word as xlsx": ("memo.xlsx", lambda p: p.write_bytes(_saved(_word)), "Word", "pack your desk"),
    "book as csv": ("items.csv", lambda p: p.write_bytes(_saved(_book)), "Excel", "Item 3"),
    "book as docx": ("items.docx", lambda p: p.write_bytes(_saved(_book)), "Excel", "Item 3")}


@pytest.mark.parametrize("case", MISNAMED)
def test_a_file_with_the_wrong_ending_is_read_for_what_it_is(tmp_path, case):
    name, make, real, words = MISNAMED[case]
    make(tmp_path / name)
    text = docread.extract(tmp_path / name)
    assert words in text and not TECH.search(text), text[:300]
    assert len(re.findall(rf"\breally\b[^.\n]*{real}", text)) == 1, text[:300]


# ---------------------------------------------------------------- right files
WANT = {"contract": "delivers the goods", "landscape": "delivers the goods", "one_page": "delivers the goods", "word": "19 March 2027",
        "macro_word": "19 March 2027", "odt": "The office moves", "pk_csv": "Bolt", "book": "Rent", "deck": "Gross margin held", "names": "delivers the goods"}


@pytest.mark.parametrize("name", WANT)
def test_a_right_file_is_read_and_never_called_wrong(tmp_path, name):
    text = docread.extract(BF.right(tmp_path)[name])
    assert not isinstance(text, docread.Unread) and WANT[name] in text, text[:300]
    assert not re.search(r"\breally\b|cannot be trusted|damaged|could not|\bnot read", text), text[:300]      # "cannot read as text" is said of a drawn chart


@pytest.mark.parametrize("degrees", [0, 90, 180, 270])
def test_a_page_on_its_side_is_read_without_a_warning(tmp_path, degrees):
    BF.turned(tmp_path / "t.pdf", degrees)
    text = docread.extract(tmp_path / "t.pdf")
    assert "pack your desk" in text and "cannot be trusted" not in text, text[:300]


PROSE = {"contract": BF.CLAUSE * 5, "novel": "The road climbed slowly out of the valley and the lights of the town fell away behind them. Nobody spoke for "
         "a long time. When they reached the top the driver stopped the car and they all got out to look at the sea. " * 5,
         "secrecy clause": "Each party keeps confidential all information that the other party discloses to it under this agreement and does not use "
         "that information for any purpose other than the performance of its obligations. This duty continues for three years. " * 5,
         "french": "Le fournisseur livre les marchandises au lieu convenu dans un délai de dix jours ouvrables après chaque commande et informe "
         "l'acheteur de tout retard dès qu'il en a connaissance. " * 5,
         "arabic": "يلتزم المورد بتسليم البضائع إلى المستودع المحدد في الملحق الأول خلال عشرة أيام عمل من تاريخ كل طلب ويلتزم المشتري بفحصها عند الوصول. " * 6}


@pytest.mark.parametrize("name", PROSE)
def test_ordinary_sentences_are_words(name):
    """The words were counted after every space had been taken out, so a page with few commas had "almost no words"."""
    assert PP.layer_problem(PROSE[name]) == ""


def test_a_text_layer_with_no_words_is_still_found():
    assert PP.layer_problem("x7 4 9q 2 1 8 3z 5 " * 60) and PP.layer_problem("\ufffd" * 90 + "word" * 5)


# ---------------------------------------------------------------- what the person is told (docread_more.for_person)
def _told(p, sees=True):
    from meshpool_harness import docread_more
    return docread_more.for_person(p, sees)


@pytest.mark.parametrize("case", ["locked", "cut pptx", "half pdf", "half docx", "empty pdf"])
def test_the_person_hears_what_is_wrong_and_what_to_do(tmp_path, case):
    name, make = BROKEN[case]
    make(tmp_path / name)
    said = [str(x) for x in _told(tmp_path / name)]
    assert len(said) == 1 and name in said[0] and DO.search(said[0]) and not TECH.search(said[0]), said


def test_the_person_hears_about_a_wrong_ending_a_long_file_and_a_scan_nobody_can_see(tmp_path):
    f = BF.make(tmp_path, "misnamed", "empty_word", "scan")
    assert "PDF" in " ".join(map(str, _told(f["misnamed"]))) and len(_told(f["empty_word"])) == 1
    BF.contract(tmp_path / "long.pdf", 200)
    said = " ".join(map(str, _told(tmp_path / "long.pdf")))
    assert "80" in said and "200" in said
    assert _told(f["scan"], True) == [] and DO.search(" ".join(map(str, _told(f["scan"], False))))


def test_a_good_file_says_nothing_to_the_person(tmp_path):
    for n, p in BF.right(tmp_path).items():
        assert _told(p, True) == [] and _told(p, False) == [], n
    BF.turned(tmp_path / "t.pdf")
    assert _told(tmp_path / "t.pdf") == []


def test_a_file_of_150_mb_is_looked_at_in_a_second(tmp_path):
    with zipfile.ZipFile(tmp_path / "big.docx", "w", zipfile.ZIP_STORED) as z:
        for n, b in ((i.filename, zipfile.ZipFile(io.BytesIO(_saved(_word))).read(i)) for i in zipfile.ZipFile(io.BytesIO(_saved(_word))).infolist()):
            z.writestr(n, b)
        z.writestr("word/media/film.bin", b"\0" * (150 * 1024 * 1024))
    t0 = time.perf_counter()
    assert _told(tmp_path / "big.docx") == [] and time.perf_counter() - t0 < 1
