"""The kinds of trouble of test_bring_reader.py on other files: every one gets one plain sentence with a next step, every
file with the wrong ending is read for what it is, and odd files that are right say nothing."""
from __future__ import annotations

import io
import json
import re
import time
from pathlib import Path

import pytest

from tests import bring_files as BF
from tests.test_bring_reader import BROKEN, DO, TECH
from meshpool_harness import docread
from meshpool_harness import docread_more as MORE


@pytest.fixture(autouse=True)
def _fresh(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))


def _one(tmp_path, table, case) -> Path:
    name, make, *_ = table[case]
    make(tmp_path / name)
    return tmp_path / name


# ---------------------------------------------------------------- what the person hears (for_person)
@pytest.mark.parametrize("case", BF.MORE_BROKEN)
def test_the_person_hears_one_sentence_with_a_next_step(tmp_path, case):
    p = _one(tmp_path, BF.MORE_BROKEN, case)
    said = MORE.for_person(p, False)
    if case == "odt with only a picture":                                  # known only when the whole file is read
        assert said == []
        return
    assert len(said) == 1 and p.name in said[0] and DO.search(said[0]) and not TECH.search(said[0]) and str(tmp_path) not in said[0], said


@pytest.mark.parametrize("case", BF.MORE_MISNAMED)
def test_the_person_hears_what_a_misnamed_file_really_is(tmp_path, case):
    p = _one(tmp_path, BF.MORE_MISNAMED, case)
    said = MORE.for_person(p)
    assert len(said) == 1 and p.name in said[0] and BF.MORE_MISNAMED[case][2] in said[0] and not TECH.search(said[0]), said


def test_the_person_hears_nothing_about_odd_files_that_are_right(tmp_path):
    for n, p in BF.more_right(tmp_path / "right").items():
        assert MORE.misnamed(p) == "" and MORE.for_person(p, True) == [] and MORE.for_person(p, False) == [], n


def test_an_old_kind_of_word_file_is_not_called_plain_text(tmp_path, monkeypatch):
    from meshpool_harness import office_runtime
    monkeypatch.setattr(office_runtime, "find_soffice", lambda *a, **k: None)      # with LibreOffice such a file is read
    (tmp_path / "plan.doc").write_bytes(BF.WORD_2003_XML)
    out = docread.extract(tmp_path / "plan.doc")
    assert "save it as .docx" in out and "plain text" not in out and "w:body" not in out
    said = MORE.for_person(tmp_path / "plan.doc")
    assert len(said) == 1 and "plain text" not in said[0]


def test_a_long_scan_says_both_and_a_mixed_one_says_some(tmp_path, monkeypatch):
    from pypdf import PdfReader, PdfWriter
    from meshpool_harness import ocr
    BF.scan(tmp_path / "s.pdf")
    BF.contract(tmp_path / "c.pdf", 4)
    page, text = PdfReader(str(tmp_path / "s.pdf")).pages[0], PdfReader(str(tmp_path / "c.pdf")).pages
    for name, pages in (("long scan.pdf", [page] * 90), ("mixed.pdf", [*text, page, page])):
        w = PdfWriter()
        for x in pages:
            w.add_page(x)
        w.write(str(tmp_path / name))
    monkeypatch.setattr(ocr, "installed", lambda: False)
    said = MORE.for_person(tmp_path / "long scan.pdf", False)
    assert len(said) == 2 and "90 pages" in said[0] and "Choose a model" in said[1]
    assert "some scanned pages" in MORE.for_person(tmp_path / "mixed.pdf", False)[0] and MORE.for_person(tmp_path / "mixed.pdf") == []
    monkeypatch.setattr(ocr, "installed", lambda: True)                     # read here without the model: less sure, not unread
    assert "may be read wrong" in MORE.for_person(tmp_path / "mixed.pdf", False)[0]


def test_it_never_raises_and_a_big_pdf_takes_under_a_second(tmp_path):
    (tmp_path / "folder.pdf").mkdir()
    assert MORE.for_person(tmp_path / "folder.pdf") == MORE.for_person(tmp_path / "gone.pdf") == MORE.for_person("") == []
    from pypdf import PdfReader, PdfWriter
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(BF._contract_bytes(30))))
    w.add_attachment("film.bin", b"\0" * (150 * 1024 * 1024))
    w.write(str(tmp_path / "good.pdf"))
    (tmp_path / "noise.pdf").write_bytes(b"%PDF-1.7\n" + b"\0" * (150 * 1024 * 1024))
    for name, n in (("good.pdf", 0), ("noise.pdf", 1)):
        t0 = time.perf_counter()
        said = MORE.for_person(tmp_path / name, False)
        assert len(said) == n and time.perf_counter() - t0 < 1, (name, said, time.perf_counter() - t0)


def test_every_new_sentence_is_in_both_languages_word_for_word(tmp_path):
    strings = Path(docread.__file__).parent / "ui" / "strings"
    en, ar = (json.loads((strings / f"{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar"))

    def fill(v):
        if getattr(v, "bits", None):
            return "".join(en[k].format(**{a: fill(b) for a, b in vals.items()}) if k in en else t for t, k, vals in v.bits)
        return str(v)
    seen = set()
    for table in (BF.MORE_BROKEN, BF.MORE_MISNAMED, BROKEN):
        for case in table:
            for s in MORE.for_person(_one(tmp_path, table, case), False):
                keys = {k for _, k, _ in s.bits if k}
                seen |= keys
                assert keys and keys <= set(en) and keys <= set(ar) and not re.search("—|the user", en[next(iter(keys))])
                if not keys & {"read.damaged", "read.office_locked", "read.office_renamed", "read.office_old"}:       # the model's words differ
                    assert fill(s) == str(s)
    assert {"read.cut", "read.pdf_locked", "read.file_locked", "read.no_text", "read.really"} <= seen
    assert all(MORE._name_of(k).bits[0][1] in en and MORE._name_of(k).bits[0][1] in ar for k in MORE.IS)


# ---------------------------------------------------------------- what the reader gives (extract)
@pytest.mark.parametrize("case", BF.MORE_BROKEN)
def test_the_reader_gives_one_sentence_without_a_class_name_or_a_path(tmp_path, case):
    p = _one(tmp_path, BF.MORE_BROKEN, case)
    out = docread.extract(p)
    assert isinstance(out, docread.Unread) and out.strip().count("\n") == 0 and p.name in out and DO.search(out), out
    assert not TECH.search(out) and str(tmp_path) not in out and "meshpool-read-" not in out, out
    assert case == "odt with only a picture" or [str(x) for x in MORE.for_person(p)] == [str(out)]           # the person hears the same


@pytest.mark.parametrize("case", BF.MORE_MISNAMED)
def test_a_misnamed_file_is_read_and_said_once(tmp_path, case):
    p = _one(tmp_path, BF.MORE_MISNAMED, case)
    before = p.read_bytes()
    out = docread.extract(p)
    _, _, kind, words = BF.MORE_MISNAMED[case]
    assert words in out and len(re.findall(rf"\b(?:really|is only)\b[^.\n]*{kind}", out)) == 1 and out.startswith(f"# {p.name}\n"), out[:400]
    assert not TECH.search(out) and "meshpool-read-" not in out and str(tmp_path) not in out and p.read_bytes() == before
    assert not re.search(rf"\b{re.escape(p.stem)}\.(?!{p.suffix[1:]}\b)\w+", out)                 # nor the name of the copy it was read under
    assert docread.is_document(p) and docread.opens_as_text(p)


def test_odd_files_that_are_right_are_read_without_a_remark(tmp_path):
    files = BF.more_right(tmp_path / "right")
    has = {"secured.pdf": "delivers the goods", "line before.pdf": "delivers the goods", "bytes after.pdf": "delivers the goods",
           "drawing.ai": "delivers the goods", "macro.xlsm": "Item 3", "template.dotx": "pack your desk", "show.ppsx": "Three branches",
           "files.zip": "notes.txt", "with office inside.zip": "letter.docx", "book.epub": "Chapter one", "letter.rtf": "Dear Sara",
           "pdf notes.txt": "up to you", "tags.csv": "<table>", "backs.pdf": "19 March 2027", "photo.docx": "[Figures] photo.docx has figures that are pictures", "GIF89a.csv": "Bolt", "page.html": "Move on Friday", "source.txt": "Kept as text"}
    for n, p in files.items():
        out = docread.extract(p)
        assert has.get(n, "") in out and not re.search(r"is really|cannot be trusted|damaged|not a ", out[:600]), (n, out[:300])


@pytest.mark.parametrize("main", ["application/vnd.ms-word.document.macroEnabled.main+xml", "application/vnd.ms-word.template.macroEnabledTemplate.main+xml",
                                  "application/vnd.openxmlformats-officedocument.wordprocessingml.template.main+xml"])
@pytest.mark.parametrize("name", ["memo.docm", "memo.docx", "memo.pdf"])
def test_a_word_file_with_macros_or_a_template_is_read_whatever_its_name(tmp_path, main, name):
    """A .docm was never read: python-docx refuses the type written inside it."""
    import zipfile
    raw = BF._bytes_of(BF.word)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        types = z.read("[Content_Types].xml").replace(b"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml", main.encode())
    with zipfile.ZipFile(io.BytesIO(raw)) as z, zipfile.ZipFile(tmp_path / name, "w") as new:
        for n in z.namelist():
            new.writestr(n, types if n == "[Content_Types].xml" else z.read(n))
    out = docread.extract(tmp_path / name)
    assert "pack your desk" in out and "limit of the reader" not in out and ("is really" in out) == (name == "memo.pdf")


@pytest.mark.parametrize("case", ["locked odt", "locked pdf"])
def test_turning_a_locked_file_into_another_kind_says_the_same(tmp_path, case):
    from meshpool_harness import convert_notes
    name, make = {"locked pdf": ("a.pdf", BF.locked), **BF.MORE_BROKEN}[case]
    make(tmp_path / name)
    said = convert_notes.locked(tmp_path / name)
    assert said == str(docread.extract(tmp_path / name)) and "password-protected" in said and DO.search(said)


def test_a_file_nobody_may_open_says_so(tmp_path, monkeypatch):
    BF.contract(tmp_path / "a.pdf", 1)

    def no(*a, **k):
        raise PermissionError(13, "Permission denied", str(tmp_path / "a.pdf"))
    monkeypatch.setattr(docread, "_pdf_read", no)
    out = docread.extract(tmp_path / "a.pdf")
    assert "not allowed to open" in out and "Close the program" in out and not TECH.search(out) and str(tmp_path) not in out


def test_the_readers_limit_and_a_missing_part_name_no_class(tmp_path, monkeypatch):
    BF.word(tmp_path / "a.docx")

    def limit(*a, **k):
        raise ValueError(f"boom at {tmp_path}")

    def gone(*a, **k):
        raise ImportError("No module named 'docx'")
    for fake, said in ((limit, "limit of the reader, not a damaged file"), (gone, "a part of this install is missing")):
        monkeypatch.setattr(docread, "_docx", fake)
        out = docread.extract(tmp_path / "a.docx")
        assert said in out and not TECH.search(out) and "No module" not in out and str(tmp_path) not in out, out


def test_a_pdf_only_browsers_open_is_read(tmp_path, monkeypatch):
    from meshpool_harness import pdfium_lock as PL
    BF.contract(tmp_path / "a.pdf", 2)

    def no(*a, **k):
        raise ValueError("invalid literal")
    monkeypatch.setattr(PL, "reader", no)
    out = docread.extract(tmp_path / "a.pdf")
    assert "delivers the goods" in out and "## Page 2" in out and "2 pages" in out


# ---------------------------------------------------------------- a long PDF
def test_the_part_that_was_read_is_said_after_every_cut(tmp_path):
    from meshpool_harness.agent import office_mcp_server as OS
    p = tmp_path / "long.pdf"
    BF.contract(p, 120)
    out = docread.extract(p)
    assert "Showing pages 1 to 80; 40 more pages" in out
    short = docread.extract(p, max_chars=20_000)
    last = int(re.search(r"Showing pages 1 to (\d+); (\d+) more pages", short)[1])
    assert f"## Page {last + 1}" in short and f"## Page {last + 2}" not in short and f'pages="{last + 1}-' in short.split("[... cut")[1]
    cut = OS._capped(out, p)
    note = cut.split("characters not shown here")[1]
    assert "pages 1 to 80" in note and "40 pages after" in note and 'pages="81-120"' in note
    assert "whole text" in OS._capped("a\n" * 9000, p)


# ---------------------------------------------------------------- a scan, and text that is no scan
def test_a_model_that_cannot_look_is_not_told_to_look(tmp_path, monkeypatch):
    from meshpool_harness import ocr, scanread, visionread
    from meshpool_harness.core import modelcaps as MC
    BF.scan(tmp_path / "s.pdf")
    BF.picture(tmp_path / "p.png")
    monkeypatch.setattr(ocr, "available", lambda: False)
    assert "Look at the picture with view_output" in docread.extract(tmp_path / "p.png")          # a model that can see: as before
    monkeypatch.setattr(MC, "vision_ok", lambda *a: False)
    monkeypatch.setattr(visionread, "usable", lambda: (False, "the model you chose cannot look at pictures"))
    monkeypatch.setattr(scanread, "default_opts", lambda: {"vision": False, "local": False})
    for n in ("s.pdf", "p.png"):
        out = docread.extract(tmp_path / n)
        assert "choose a model that can" in out and "copy with real text" in out, out
        assert "view_output" not in out and "Look at the pages" not in out and "Settings, Features" not in out, out


GOOD_TEXT = {
    "sentences": BF.CLAUSE * 4,
    "contents": "\n".join(f"{i}. Terms of payment {'.' * 90} {i + 3}" for i in range(1, 25)),
    "form": "\n".join(f"Name of the tenant: {'_' * 60}" for _ in range(20)),
    "table of figures": "\n".join("Revenue 1,250 1,310 1,402 (18.3%)" for _ in range(20)),
    "Chinese": "本合同由双方于二零二五年签订并自签字之日起生效" * 30,
    "German": "Die Lieferantenbewertungsrichtlinie gilt für Einkaufsgenossenschaften. " * 12,
    "Arabic": "يلتزم المورد بتسليم البضاعة خلال عشرة أيام من تاريخ الطلب. " * 12,
    "lost its spaces": "TheSupplierdeliversthegoodstothewarehouse." * 20}


@pytest.mark.parametrize("case", GOOD_TEXT)
def test_real_text_is_trusted(case):
    from meshpool_harness import pdfpages
    assert pdfpages.layer_problem(GOOD_TEXT[case]) == ""


@pytest.mark.parametrize("text", ["x7 4 9q 2 1 8 3z 5 " * 60, "ab�� c�d�� " * 60, "#$ %& *( )@ !~ ^| " * 60, "a b c d e f g h " * 60])
def test_a_damaged_layer_is_still_seen(text):
    from meshpool_harness import pdfpages
    assert pdfpages.layer_problem(text)


# ---------------------------------------------------------------- damaged bytes in a workbook that still opens as a zip
def _turned(data: bytes, part: str, at: float) -> bytes:
    """Two bytes of one part of a zip turned round, `at` of the way through it."""
    import zipfile
    i = zipfile.ZipFile(io.BytesIO(data)).getinfo(part)
    k = i.header_offset + 30 + len(part) + int(i.compress_size * at)
    return data[:k] + bytes([data[k] ^ 255, data[k + 1] ^ 255]) + data[k + 2:]


@pytest.mark.parametrize("rows", [30, 3000])                                # more than the 200 that are read first
@pytest.mark.parametrize("part", ["xl/worksheets/sheet1.xml", "xl/styles.xml", "xl/theme/theme1.xml", "xl/workbook.xml", "docProps/core.xml"])
def test_damaged_bytes_in_a_workbook_are_said_to_the_person_and_the_model(tmp_path, part, rows):
    """The model got "Error -3 while decompressing data", and the person nothing."""
    p = tmp_path / "Budget.xlsx"
    BF._save(p, {"S": [["Item", "EGP"]] + [[f"Line {n}", n * 37] for n in range(rows)]})
    good = p.read_bytes()
    assert MORE.for_person(p) == []
    want = f"Could not read {p.name}: it is damaged or only a part of it is here"
    for at in (0.1, 0.35, 0.6, 0.9):
        p.write_bytes(_turned(good, part, at))
        said, read = MORE.for_person(p), docread.extract(p)
        assert len(said) == 1 and said[0].startswith(want) and read == said[0], (at, said, read[:200])
        assert docread.xlsx_range(p, "S!A1:B2") == said[0]                 # a range of it was asked for


def test_a_workbook_whose_picture_is_damaged_is_read_and_not_called_damaged(tmp_path):
    from openpyxl.drawing.image import Image
    from PIL import Image as PI
    PI.effect_noise((60, 60), 50).save(tmp_path / "logo.png")
    p = tmp_path / "Budget.xlsx"
    BF._save(p, {"S": [["Item", "EGP"], ["Rent", 5400]]}, lambda wb: wb["S"].add_image(Image(str(tmp_path / "logo.png")), "D2"))
    p.write_bytes(_turned(p.read_bytes(), "xl/media/image1.png", 0.5))
    assert MORE.for_person(p) == [] and "| Rent | 5400 |" in docread.extract(p)


# ---------------------------------------------------------------- the pages that are asked for
@pytest.mark.parametrize("asked, got", [("5", [5]), ("3-4,7", [3, 4, 7]), ("3–4", [3, 4]), ("p. 5", [5]), ("pages 3 to 5", [3, 4, 5]), ("pp. 3 — 4; page 7", [3, 4, 7]), ("3;5", [3, 5]),
                                        ("last", [9]), ("7-last", [7, 8, 9]), ("8-", [8, 9]), ("-2", [1, 2]), ("4-3", [3, 4]), ("8-40", [8, 9]), ("٣", [3])])
def test_pages_are_asked_for_as_people_write_them(tmp_path, asked, got):
    """"121–122" and "p. 121" made a sound PDF "damaged or only a part of it is here"."""
    BF.contract(tmp_path / "a.pdf", 9)
    assert [int(x) for x in re.findall(r"(?m)^## Page (\d+)", docread.extract(tmp_path / "a.pdf", pages=asked))] == got


@pytest.mark.parametrize("asked, said", [("400", "There is no page 400, it has 9 pages."), ("3,12", "There is no page 12, it has 9 pages."), ("0", "There is no page 0, it has 9 pages."),
                                         ("the annex", "The pages are written like 3-7,12; this PDF has 9 pages."), ("1.5", "The pages are written like 3-7,12; this PDF has 9 pages."),
                                         ("-", "The pages are written like 3-7,12; this PDF has 9 pages.")])
def test_pages_that_cannot_be_told_or_are_not_there_are_said(tmp_path, monkeypatch, asked, said):
    from meshpool_harness import pdfium_lock as PL
    p = tmp_path / "a.pdf"
    BF.contract(p, 9)
    assert docread.extract(p, pages=asked) == said

    def no(*a, **k):
        raise RuntimeError("the other reader")
    monkeypatch.setattr(PL, "reader", no)                                 # the second way of reading it says the same
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    assert docread.extract(p, pages=asked) == said


def test_the_pictures_that_go_along_are_those_of_the_same_pages(tmp_path):
    from meshpool_harness import docfigures
    BF.contract(tmp_path / "a.pdf", 9)
    assert [docfigures._page_set(x, tmp_path / "a.pdf") for x in ("p. 5", "3–4", "last", "the annex", "400", "", None)] == [{5}, {3, 4}, {9}, set(), {400}, None, None]


def test_slides_are_asked_for_in_the_same_ways(tmp_path):
    from pptx import Presentation
    prs = Presentation()
    for i in range(3):
        prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = f"Title {'abc'[i]}"
    prs.save(str(tmp_path / "a.pptx"))
    out = docread.extract(tmp_path / "a.pptx", pages="slides 2 to 3")
    assert "Title b" in out and "Title c" in out and "Title a" not in out
    assert docread.extract(tmp_path / "a.pptx", pages="7") == "There is no slide 7, it has 3 slides."
    assert docread.extract(tmp_path / "a.pptx", pages="all of it") == "The slides are written like 3-7,12; this presentation has 3 slides."


def test_a_fault_of_the_reader_does_not_make_a_sound_pdf_damaged(tmp_path, monkeypatch):
    BF.scan(tmp_path / "s.pdf")

    def no(*a, **k):
        raise ValueError("invalid literal for int() with base 10: 'x'")
    monkeypatch.setattr(docread, "_pdf_read", no)
    out = docread.extract(tmp_path / "s.pdf")
    assert "The file itself opens" in out and "damaged or only" not in out and "invalid literal" not in out
    (tmp_path / "cut.pdf").write_bytes((tmp_path / "s.pdf").read_bytes()[:900])
    assert "it is damaged or only a part of it is here" in docread.extract(tmp_path / "cut.pdf")


def test_a_later_part_of_a_long_pdf_is_not_called_the_whole_text(tmp_path):
    """81-160 was asked for, the kept file ended on page 143, and it was called "the whole text"."""
    from meshpool_harness.agent import office_mcp_server as OS
    p = tmp_path / "long.pdf"
    BF.contract(p, 60)
    cut = docread.extract(p, pages="21-60", max_chars=20_000)
    last = [int(x) for x in re.findall(r"(?m)^## Page (\d+)", cut)][-1]
    note = re.search(r"characters not shown here\. (.*)", OS._capped(cut, p, "21-60"))[1]
    assert f"The text of the pages you asked for, up to page {last - 1} (page {last} only in part, and nothing of the pages after it) is in" in note and f'Ask for the rest with pages="{last}-60"' in note, note
    assert "whole text" not in note and last < 60
    note = re.search(r"characters not shown here\. (.*)", OS._capped(docread.extract(p, pages="21-40"), p, "21-40"))[1]
    assert "The text of the pages you asked for, and of no other, is in" in note
    assert "whole text" not in OS._capped("a\n" * 9000 + "\n[... cut at 18000 characters of 30000. Ask for specific pages or sheets.]", p)
