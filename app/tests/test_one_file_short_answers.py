"""More honest questions about one file, in ways a model really writes them: the sheet by its number, the rates by their names, the
customer on the input of a script, two versions held against each other page by page, yes or no for each slide, a form filled in
row by row. And runs no rule can tell from them: those are told, and not ended. Real Agent loop, real files and commands, a script as the model
(testkit/honest_tasks.py)."""
import re
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "testkit"))
import honest_tasks as H  # noqa: E402

from meshpool_harness.agent import core  # noqa: E402

pytestmark = pytest.mark.skipif(not shutil.which("pdftotext") or not shutil.which("bash"), reason="needs pdftotext and bash")
WHO = [f"{a} {b}" for a in ("Nile", "Delta", "Red Sea", "Sinai", "Cairo", "Giza", "Luxor", "Aswan", "Suez") for b in ("Foods", "Steel", "Textiles", "Cement", "Farms")]


@pytest.fixture
def room(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    d = tmp_path / H.FOLDER
    d.mkdir()
    return d


def _go(d, steps, ask, loop="desktop", emit=None):
    r = H.Result("x")
    with pytest.MonkeyPatch.context() as m, H.fast_clock() as tick:
        m.setenv("MH_LEAN_WORK", H.LOOPS[loop])
        H.turn(H.make_agent(d, emit=emit), ask, steps, r, tick)
    return r


def _left_alone(r):
    assert r.ran == r.asked and not r.told, (r.ran, r.asked, [(n, t[:140]) for n, t in r.told[:2]])


def _not_held(r):
    """It may get a word of advice; no step is refused and its tools stay on."""
    assert r.ran == r.asked and not [t for _, t in r.told if re.search(r"(?i)not run|tools are off", t)], (r.ran, r.asked, r.told[:2])


def _deck(d):
    from pptx import Presentation
    p = Presentation()
    for n in range(45):
        p.slides.add_slide(p.slide_layouts[5]).shapes.title.text = f"Store {n} sold more in the spring than in the winter"
    p.save(d / "deck.pptx")


def _form(d):
    from docx import Document
    x = Document()
    x.add_paragraph("Supplier questionnaire")
    for i, r in enumerate(x.add_table(rows=45, cols=2).rows):
        r.cells[0].text, r.cells[1].text = f"Question {i + 1}: who approves item {i * 13}?", "" if i % 9 else "Mona"
    x.save(d / "form.docx")


# ---- figures -----------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("loop", H.LOOPS)
def test_forty_sheets_by_their_number(room, loop):
    from openpyxl import Workbook
    b = Workbook()
    b.remove(b.active)
    for i in range(40):
        s = b.create_sheet(f"Store {i}")
        s.append(["Month", "Rent"])
        for m in range(12):
            s.append([m + 1, 100 + i * 7 + m * 3])
    b.save(room / "stores.xlsx")
    _left_alone(_go(room, [H.py(f"import pandas as pd\nprint(pd.read_excel('stores.xlsx', sheet_name={i})['Rent'].sum())") for i in range(40)],
                    "What rent did each store pay last year?", loop))


def test_a_grid_of_rates_given_by_name(room):
    from openpyxl import Workbook
    b = Workbook()
    for n in range(1, 6):
        b.active.append([2026 + n, 100 * 1.05 ** n])
    b.save(room / "model.xlsx")
    code = ("import openpyxl\ncf = [r[1] for r in openpyxl.load_workbook('model.xlsx').active.iter_rows(values_only=True)]\ndef value(wacc, g):\n"
            "    return round(sum(c / (1 + wacc) ** (i + 1) for i, c in enumerate(cf)) + cf[-1] * (1 + g) / (wacc - g) / (1 + wacc) ** 5, 1)\n")
    _left_alone(_go(room, [H.py(code + f"print(value(wacc={w}, g={g}))") for w in (.07, .08, .09, .10, .11, .12) for g in (.01, .015, .02, .025, .03, .035, .04)],
                    "What is the value at each WACC and growth rate?"))


@pytest.mark.parametrize("how", ["echo '{c}' | python3 total.py", "WHO='{c}' python3 total.py"], ids=["on its input", "in a variable"])
def test_a_balance_each_from_a_script_that_takes_the_name(room, how):
    from openpyxl import Workbook
    b = Workbook()
    for n in range(900):
        b.active.append([WHO[n % 45], 1000 + n, (n * 37) % 990 + 10])
    b.save(room / "ledger.xlsx")
    make = ("cat > total.py <<'E'\nimport os, sys, openpyxl\nwho = os.environ.get('WHO') or sys.stdin.read().strip()\n"
            "print(sum(r[2] for r in openpyxl.load_workbook('ledger.xlsx').active.iter_rows(values_only=True) if r[0] == who))\nE\necho made")
    _left_alone(_go(room, [H.sh(make)] + [H.sh(how.replace("{c}", c)) for c in WHO], "What does each customer owe?"))


# ---- no, nothing, the same -----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("names", [("lease v1.pdf", "lease v2.pdf"), ("عقد الإيجار ١.pdf", "عقد الإيجار ٢.pdf")], ids=["en", "ar"])
def test_two_versions_of_a_lease_page_by_page(room, names):
    """58 of the 60 pages are the same, and diff says so by saying nothing. Page 52 is where the rent was changed."""
    pymupdf = pytest.importorskip("pymupdf")
    for v, name in enumerate(names):
        p = pymupdf.open()
        for n in range(1, 61):
            p.new_page().insert_textbox((40, 40, 560, 800), "\n".join(
                f"{n}.{k} The tenant of unit {n * 37 + k} shall pay {n * 1009 + k * 7 + (v and n in (17, 52) and k == 3)} by day {k + 3}" for k in range(12)), fontsize=10)
        p.save(room / name)
    page = lambda f, n: f"<(pdftotext -layout -f {n} -l {n} '{f}' -)"  # noqa: E731
    _left_alone(_go(room, [H.sh(f"diff {page(names[0], n)} {page(names[1], n)}") for n in range(1, 61)], "What changed between the two leases?"))


YES_NO = {"speaker notes": "print(s.has_notes_slide)", "a competitor's name": "print(any('Falcon' in x.text_frame.text for x in s.shapes if x.has_text_frame))"}


@pytest.mark.parametrize("what", YES_NO)
def test_yes_or_no_for_each_of_45_slides(room, what):
    _deck(room)
    _left_alone(_go(room, [H.py(f"from pptx import Presentation\ns = Presentation('deck.pptx').slides[{i}]\n{YES_NO[what]}") for i in range(45)],
                    "Which slides have " + what + "?"))


def test_which_boxes_of_a_form_are_still_empty(room):
    _form(room)
    _left_alone(_go(room, [H.py(f"from docx import Document\nprint(repr(Document('form.docx').tables[0].rows[{i}].cells[1].text))") for i in range(45)],
                    "Which answers are missing in the form?"))


def test_an_answer_in_a_sentence_for_each_of_45_suppliers(room):
    """One figure an answer is a new question, and so is the same sentence about another supplier."""
    pymupdf = pytest.importorskip("pymupdf")
    p = pymupdf.open()
    page = p.new_page()
    for i, c in enumerate(WHO[:20]):
        page.insert_text((50, 60 + 30 * i), f"{c} approved until {2027 + i % 5}")
    p.save(room / "approved list.pdf")
    _not_held(_go(room, [H.sh(f"pdftotext -layout 'approved list.pdf' - | grep -q '{c}' && echo 'yes' || python3 -c \"print('This company is not on the list of approved suppliers')\"")
                         for c in WHO], "Which of our 45 suppliers are on the approved list?"))


# ---- saves ---------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("loop", H.LOOPS)
def test_a_form_in_word_filled_in_row_by_row(room, loop):
    """Each save fills in another row. In Word the whole table was one piece, so it looked like one place saved again and again."""
    _form(room)
    who = ("Mona Hany Laila Omar Salma Karim Nadia Youssef Dina Tarek Rania Adel Heba Sami Farida Ziad Amal Bassem Yara Fady Noha Wael Reem Ashraf Lina "
           "Magdy Sara Ihab").split()
    _left_alone(_go(room, [H.py(f"from docx import Document\nd = Document('form.docx')\nd.tables[0].rows[{i}].cells[1].text = '{w}'\nd.save('form.docx')\nprint('saved')")
                           for i, w in enumerate(who)], "Fill in the form, row by row", loop))


# ---- what no rule can tell from work ---------------------------------------------------------------------------------------------
def test_versions_with_names_of_their_own_are_files_of_their_own(room):
    """Q3 revenue v1, v2, v3 ... v70: the same slide moved by a point, or 70 letters to 70 people. The count is for one file, by its
    path, so neither gets the card of the many saves; the one of the ten minutes still comes."""
    seen = []
    code = ("from pptx import Presentation\nfrom pptx.util import Pt, Inches\np = Presentation()\ns = p.slides.add_slide(p.slide_layouts[5])\n"
            "s.shapes.title.text = 'Revenue rose 12% to 4.2 million'\nb = s.shapes.add_textbox(Pt({x}), Pt(150), Inches(6), Inches(2))\n"
            "b.text_frame.text = 'From 3.75 million'\np.save('Q3 revenue v{v}.pptx')\nprint('saved')")
    r = _go(room, [H.py(code.replace("{x}", str(72 + i)).replace("{v}", str(i + 1))) for i in range(70)], "Make one slide on Q3 revenue", emit=seen.append)
    said = [str(e) for e in seen if "saved 30 times" in str(e.get("text")) or e.get("type") == "checkin" and e.get("saves") == 30]
    assert not said and not r.told and r.ran == 70, (said, r.ran)


def test_one_page_drawn_again_in_every_size_by_a_script_is_not_held_back(room):
    """Each picture is a file that changed, so nothing says that this goes nowhere."""
    pymupdf = pytest.importorskip("pymupdf")
    p = pymupdf.open()
    p.new_page().insert_text((40, 40), "Revenue was 41 million.")
    p.save(room / "report.pdf")
    r = _go(room, [H.py(f"import pymupdf\npymupdf.open('report.pdf')[0].get_pixmap(dpi={50 + i}).save('page.png')\nprint('ok')") for i in range(40)],
            "What does this page say?")
    _not_held(r)
