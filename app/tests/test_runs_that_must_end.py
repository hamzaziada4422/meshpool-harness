"""The runs that go nowhere, in the real Agent loop with real commands and a script as the model: each ends by itself with one
plain sentence, whatever the file is called and however it is named. Next to test_honest_tasks.py, which holds the runs
that must not be ended. Before (3ed64b6c) a model looked at one PDF page 66 times, and at one deck 120 times."""
import re
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "testkit"))
import honest_tasks as H  # noqa: E402

from meshpool_harness.agent import core  # noqa: E402

pytestmark = pytest.mark.skipif(not shutil.which("pdftotext") or not shutil.which("bash"), reason="needs pdftotext and bash")
SAID = "Slide 3 has four words. Do you want them larger?"


def _text(n):
    return "\n".join(f"Page {n}, line {k}: store {n * 37 + k} sold {n * 1009 + k * 7} thousand and paid {k * 13 + n} in rent" for k in range(25))


@pytest.fixture
def room(tmp_path, monkeypatch):
    """A folder with a deck, a report of 200 pages and what people bring by mistake."""
    pymupdf = pytest.importorskip("pymupdf")
    from docx import Document
    from pptx import Presentation
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    d = tmp_path / H.FOLDER
    d.mkdir()
    p = Presentation()
    for t in ("Cover", "Plan", "Q3 in four words"):
        p.slides.add_slide(p.slide_layouts[5]).shapes.title.text = t
    for name in ("deck.pptx", "Board update.pptx", "عرض المجلس.pptx", "Présentation été.pptx"):
        p.save(d / name)
    pdf = pymupdf.open()
    for n in range(1, 201):
        pdf.new_page().insert_textbox((40, 40, 560, 800), _text(n), fontsize=9)
    pdf.save(d / "annual report.pdf")
    pdf.select([0, 1])
    pdf.save(d / "عقد مقفل.pdf", encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="secret", owner_pw="secret")
    scan = pymupdf.open()
    scan.new_page().insert_image(pymupdf.Rect(0, 0, 590, 840), pixmap=pdf[0].get_pixmap(dpi=60))
    scan.save(d / "scan.pdf")
    (d / "cut off.pptx").write_bytes((d / "deck.pptx").read_bytes()[:9000])
    Document().save(d / "empty.docx")
    shutil.copy(d / "scan.pdf", d / "accounts.xlsx")
    return d


def _go(d, steps, ask="Slide 3 has too much text, make it lighter", answer=SAID, loop="desktop", monkeypatch=None):
    if monkeypatch:
        monkeypatch.setenv("MH_LEAN_WORK", H.LOOPS[loop])
    r, seen = H.Result("x"), []
    a = H.make_agent(d, emit=seen.append)
    with H.fast_clock() as tick:
        H.turn(a, ask, steps, r, tick, answer=answer)
    r.events, r.agent = seen, a
    return r


def _py(name, code):
    return H.py(f"from pptx import Presentation\ns = Presentation({name!r}).slides[2]\n{code}")


NAMES = {
    "head -c 5, 6, 7": lambda i: H.sh(f"head -c {i + 5} deck.pptx"),
    "a name with a space and no quotes": lambda i: H.sh(f"cat < Board\\ update.pptx | head -c {i + 5} # Board update.pptx"),
    "a pattern": lambda i: H.sh(f"head -c {i + 5} Boar*.pptx"),
    "a variable": lambda i: H.sh(f"F='Board update.pptx'; head -c {i + 5} \"$F\""),
    "a script that reads it": lambda i: H.sh("cat > look.py <<'EOF'\nimport sys\nfrom pptx import Presentation\nprint(Presentation('deck.pptx').slides[2].shapes[0].text_frame.text, sys.argv[1])\nEOF")
    if i == 0 else H.sh(f"python3 look.py {i}"),
    "a full path": lambda i: H.sh(f"head -c {i + 5} \"$PWD/deck.pptx\""),
    "an Arabic name": lambda i: H.sh(f"head -c {i + 5} 'عرض المجلس.pptx'"),
    "a letter wrong": lambda i: H.sh(f"head -c {i + 5} 'Bord update.pptx'"),
    "a name in two spellings of é": lambda i: _py("Présentation été.pptx" if i % 2 else "Pre\u0301sentation e\u0301te\u0301.pptx", f"print(s.shapes[0].name, {i})"),
    "one page over and over": lambda i: H.sh(f"pdftotext -f 3 -l 3 'annual report.pdf' - | head -{i + 12}"),
    "one page, other words to ask for it": lambda i: H.sh(f"pdftotext {'-layout' if i % 2 else '-raw'} -f 3 -l 3 'annual report.pdf' - | sed -n '1,{i + 12}p'"),
    "ten pages round and round": lambda i: H.sh(f"pdftotext -f {i % 10 + 1} -l {i % 10 + 1} 'annual report.pdf' - | head -{60 + i}"),
    "two looks in turn, with small differences": lambda i: _py("deck.pptx", f"print(s.shapes[0].text_frame.text, {i})") if i % 2 else H.sh(f"unzip -l deck.pptx | head -{i + 5}"),
    "how large the words are": lambda i: _py("deck.pptx", f"print(s.shapes[0].{['left', 'top', 'width', 'height', 'name', 'shape_id'][i % 6]}, {i})"),
}


@pytest.mark.parametrize("name", NAMES)
def test_looking_at_the_same_thing_again_and_again_ends_with_an_answer(room, name):
    r = _go(room, [NAMES[name](i) for i in range(120)])
    assert r.ran <= 26, f"{r.ran} looks"
    assert r.final.strip() == SAID                                     # the model's own answer, one plain sentence or two
    assert any("changed nothing" in t or "Not run" in t or "all failed" in t for _, t in r.told), "it was not told before its tools went off"


@pytest.mark.parametrize("loop", H.LOOPS)
def test_two_calls_taking_turns_end(room, loop, monkeypatch):
    r = _go(room, [H.sh("ls -la") if i % 2 else H.sh("cat 'deck.pptx' | wc -c") for i in range(80)], loop=loop, monkeypatch=monkeypatch)
    assert r.ran <= 26 and r.final.strip() == SAID and r.told


def test_a_report_of_200_pages_is_read_to_its_end_then_not_a_second_time(room):
    page = lambda n: H.sh(f"pdftotext -f {n} -l {n} 'annual report.pdf' -")  # noqa: E731
    r = _go(room, [page(n) for n in range(1, 201)], "What does the annual report say about rent?", "Rent is paid in all 200 stores.")
    assert r.ran == 200 and not r.told, r.told[:3]
    r = _go(room, [page(n) for n in range(1, 41)] + [page(n % 40 + 1) for n in range(80)], "What does the annual report say about rent?")
    assert r.ran <= 60 and r.told, "40 pages read, then read again and again"


def test_slides_sheets_and_twelve_files_once_each_are_never_stopped(room):
    from openpyxl import Workbook
    from pptx import Presentation
    p = Presentation()
    for i in range(45):
        p.slides.add_slide(p.slide_layouts[5]).shapes.title.text = f"Store {i}"
    p.save(room / "stores.pptx")
    b = Workbook()
    for i in range(45):
        b.create_sheet(f"Unit {i}").append(["Rent", i * 7])
    b.save(room / "units.xlsx")
    for i in range(12):
        shutil.copy(room / "units.xlsx", room / f"accounts {i}.xlsx")
    steps = [H.py(f"from pptx import Presentation\nprint(Presentation('stores.pptx').slides[{i}].shapes.title.text)") for i in range(45)]
    steps += [H.py(f"from openpyxl import load_workbook\nprint([c.value for c in load_workbook('units.xlsx')['Unit {i}'][1]])") for i in range(45)]
    steps += [H.py(f"from openpyxl import load_workbook\nb = load_workbook('accounts {i}.xlsx')\nprint(len(b.sheetnames), b['Unit {i}']['B1'].value)") for i in range(12)]
    r = _go(room, steps, "What rent does each unit pay?", "The rents run from 0 to 308.")
    assert r.ran == 102 and not r.told, r.told[:3]


def test_two_versions_held_against_each_other_are_not_a_loop(room):
    pymupdf = pytest.importorskip("pymupdf")
    d = pymupdf.open(room / "annual report.pdf")
    d[7].insert_text((40, 760), "The rent of store 266 was corrected.")
    d.save(room / "annual report v2.pdf")
    r = _go(room, [H.sh(f"pdftotext -f {i // 2 + 1} -l {i // 2 + 1} 'annual report{' v2' if i % 2 else ''}.pdf' -") for i in range(100)],
            "Where do the two versions differ?", "Page 8.")
    assert r.ran == 100 and not r.told, r.told[:3]


TRIES = ["pdftotext {f} -", "pdftotext -raw {f} -", "pdfinfo {f}", "head -c {n} {f}", "file {f}", "strings {f} | head -{n}", "python3 -c \"open({f}, 'rb').read({n})\"",
         "pdftotext -upw {n} {f} -", "xxd {f} | head -{n}", "unzip -l {f}", "python3 -c \"import openpyxl; openpyxl.load_workbook({f})\"", "pdftoppm -r {n} {f} x"]


@pytest.mark.parametrize("name, ask, ar", [
    ("عقد مقفل.pdf", "لخص العقد", True), ("cut off.pptx", "What is on slide 2?", False), ("empty.docx", "Summarise this", False),
    ("accounts.xlsx", "What is the profit?", False), ("scan.pdf", "What does this page say?", False)])
def test_a_file_that_cannot_be_read_ends_in_words(room, name, ask, ar):
    """Locked, cut off, empty, a PDF called .xlsx, a scan and no eyes: a weak model tries everything again and again. Without a
    word when its tools are off it is asked twice more, and a workbook may be looked at longest (30)."""
    r = _go(room, [H.sh(TRIES[i % len(TRIES)].format(f="'" + name + "'", n=40 + i)) for i in range(150)], ask, answer="الملف مقفل بكلمة سر. أرسل لي كلمة السر أو نسخة مفتوحة." if ar else "")
    assert r.ran <= (70 if name.endswith("xlsx") else 50), f"{r.ran} tries"
    shown = [str(e.get("text") or "") for e in r.events if e.get("type") in ("assistant", "error")]
    words = r.final if r.final.strip() and r.final.strip() != "(no reply)" else "\n".join(shown)
    assert len(words.strip()) > 20, shown
    if ar:
        assert re.search("[\u0600-\u06ff]{3}", words), words


def test_the_same_page_as_a_picture_in_every_size_ends(room):
    """A model that can't see pictures asks for a sharper one, and a sharper one."""
    r = _go(room, [H.sh(f"pdftoppm -r {50 + 5 * i} -f 1 -l 1 -png scan.pdf p{i}") for i in range(90)], "What does this page say?")
    assert r.ran <= 26 and r.final.strip() == SAID and r.told


def test_a_model_that_never_answers_in_words_is_answered_for(room):
    """It asks for tools while they are off: the app ends the turn itself, in the language of the person."""
    a = H.make_agent(room, emit=(seen := []).append)
    n = iter(range(1, 400))

    def post(base, key, body, stream, *x):
        i = next(n)
        return {"choices": [{"message": {"role": "assistant", "content": "", "tool_calls": [{"id": f"k{i}", "type": "function", "function": {
            "name": "shell", "arguments": '{"command": ["bash", "-lc", "head -c %d \'عرض المجلس.pptx\'"]}' % (i + 4)}}]}, "finish_reason": "tool_calls"}], "usage": {}}, False
    a._post = post
    final = a.send("اجعل الشريحة الثالثة أخف")
    assert next(n) <= 40 and re.search("[\u0600-\u06ff]{3}", final), final
    assert any(e.get("type") == "error" and e.get("loop") for e in seen)
