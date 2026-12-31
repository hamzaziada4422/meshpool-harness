"""Forty to seventy honest questions about one file, most of them answered "no", and then the file with the result: that save was
refused, because "the last 60 commands all gave an answer you already had". And looks that ask for another line each time, written
the way a shell writes them. Beside them one run that goes nowhere and that nothing ended. Real Agent loop, real files and commands,
a script as the model (testkit/honest_tasks.py)."""
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "testkit"))
import honest_tasks as H  # noqa: E402
from test_one_file_short_answers import _go, _left_alone, room  # noqa: E402, F401

pytestmark = pytest.mark.skipif(not shutil.which("pdftotext") or not shutil.which("bash"), reason="needs pdftotext and bash")
WHO = [f"{a} {b}" for a in ("Nile", "Delta", "Red Sea", "Sinai", "Cairo", "Giza", "Luxor", "Aswan", "Suez", "Tanta", "Qena", "Minya", "Benha", "Damietta")
       for b in ("Foods", "Steel", "Textiles", "Cement", "Farms")]
SAVE = H.py("from openpyxl import Workbook\nb = Workbook()\nb.active.append(['Checked', 'Found'])\nb.save('notes.xlsx')\nprint('saved')")


def _pdf(path, pages):
    pymupdf = pytest.importorskip("pymupdf")
    p = pymupdf.open()
    for lines in pages:
        p.new_page().insert_text((40, 50), lines, fontsize=10, fontname="cour")
    p.save(path)


def _leases(d, n, differ=()):
    for v in (1, 2):
        _pdf(d / f"lease v{v}.pdf", [[f"{g}.{k} The tenant of unit {g * 37 + k} pays {g * 1009 + k * 7 + (v == 2 and g in differ and k == 3)} by day {k + 3}"
                                      for k in range(6)] for g in range(1, n + 1)])
    page = lambda v, g: f"<(pdftotext -layout -f {g} -l {g} 'lease v{v}.pdf' -)"  # noqa: E731
    return [H.sh(f"diff {page(1, g)} {page(2, g)}") for g in range(1, n + 1)]


def _slides(d, n):
    from pptx import Presentation
    p = Presentation()
    for i in range(n):
        p.slides.add_slide(p.slide_layouts[5]).shapes.title.text = f"Store {i} sold more in the spring than in the winter"
    p.save(d / "deck.pptx")
    return [H.py(f"from pptx import Presentation\ns = Presentation('deck.pptx').slides\nprint(s[{i}].has_notes_slide)") for i in range(n)]


def _names(d, n):
    _pdf(d / "statement.pdf", [[f"Invoice {1000 + k}   Port Said Glass" for k in range(30)]])
    return [H.sh(f"pdftotext statement.pdf - | grep -c '{c}'") for c in WHO[:n]]


JOBS = {"64 pages of two leases, all the same": (lambda d: _leases(d, 64), "Compare the 64 pages of the two leases and write the differences in notes.xlsx"),
        "70 slides without notes": (lambda d: _slides(d, 70), "Which of the 70 slides have speaker notes? Put the list in notes.xlsx"),
        "60 suppliers, none of them there": (lambda d: _names(d, 60), "Which of our suppliers are in the statement? Put the answer in notes.xlsx")}


@pytest.mark.parametrize("loop", H.LOOPS)
@pytest.mark.parametrize("job", JOBS)
def test_the_result_is_saved_after_a_row_of_equal_answers(room, job, loop):  # noqa: F811
    make, ask = JOBS[job]
    r = _go(room, make(room) + [SAVE], ask, loop)
    assert r.ran == r.asked and (room / "notes.xlsx").exists(), (r.ran, r.told[-1:])


def test_the_rest_in_one_script_as_it_was_told_to(room):  # noqa: F811
    """Two refusals, then the model does what the refusal asked for: the rest in one script, then the file."""
    steps = _names(room, 62)
    rest = H.py(f"import subprocess\nt = subprocess.run(['pdftotext', 'statement.pdf', '-'], capture_output=True, text=True).stdout\nprint([c for c in {WHO[60:]!r} if c in t], 'rest checked')")
    r = _go(room, steps + [rest, SAVE], "Which of our suppliers are in the statement? Put the answer in notes.xlsx")
    assert (room / "notes.xlsx").exists(), r.told[-2:]


def test_two_leases_of_120_pages_are_held_against_each_other_to_the_end(room):  # noqa: F811
    r = _go(room, _leases(room, 120, (17, 104)) + [SAVE], "What changed between the two leases? Put it in notes.xlsx")
    assert r.ran == r.asked and (room / "notes.xlsx").exists(), (r.ran, "page 104 is where the rent was changed", r.told[-1:])


# ---- another line each time -----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("loop", H.LOOPS)
def test_a_statement_line_by_line_with_head_and_tail(room, loop):  # noqa: F811
    _pdf(room / "statement.pdf", [[f"Invoice {1000 + g * 30 + k}   {'open' if (g * 30 + k) % 17 == 0 else 'paid'}" for k in range(30)] for g in range(2)])
    _left_alone(_go(room, [H.sh(f"pdftotext -layout statement.pdf s.txt; head -{i + 1} s.txt | tail -1") for i in range(60)], "Which invoices are open?", loop))


def test_a_case_for_each_scale_of_the_volumes(room):  # noqa: F811
    """`scale` is the size of a picture in one program and a rate in another."""
    from openpyxl import Workbook
    b = Workbook()
    for n in range(1, 6):
        b.active.append([2026 + n, 100 * 1.05 ** n])
    b.save(room / "model.xlsx")
    code = ("import openpyxl\ncf = [r[1] for r in openpyxl.load_workbook('model.xlsx').active.iter_rows(values_only=True)]\ndef value(scale):\n"
            "    return round(sum(c * scale / 1.09 ** (i + 1) for i, c in enumerate(cf)), 1)\n")
    _left_alone(_go(room, [H.py(code + f"print(value(scale={(80 + i) / 100}))") for i in range(41)], "What is the value when the volumes scale from 80% to 120%?"))


# ---- one word to the person -----------------------------------------------------------------------------------------------------
def test_forty_letters_with_a_number_in_brackets_are_forty_files(room):  # noqa: F811
    seen = []
    code = "from docx import Document\nd = Document()\nd.add_paragraph('Dear {c}, your balance is {n}.')\nd.save('Letter ({i}).docx')\nprint('saved')"
    r = _go(room, [H.py(code.format(c=c, n=700 + 13 * i, i=i + 1)) for i, c in enumerate(WHO[:40])], "Write a letter to each of our 40 customers", emit=seen.append)
    said = [str(e)[:200] for e in seen if e.get("saves") or "saved 30 times" in str(e.get("text"))]
    assert r.ran == 40 and not said, said


def test_the_same_passage_a_little_longer_each_time_ends(room):  # noqa: F811
    """print(t[k:k + 40]), then 41, 42 ... 339: one passage of a contract, 300 times."""
    from docx import Document
    x = Document()
    for i in range(1, 61):
        x.add_paragraph(f"Clause {i}. The supplier delivers item {i * 13} by day {i % 28 + 1} and the buyer pays {i * 907} within {i % 30 + 10} days of the invoice.")
    x.save(room / "contract.docx")
    r = _go(room, [H.py(f"from docx import Document\nt = ' '.join(p.text for p in Document('contract.docx').paragraphs)\nk = t.find('Clause 3')\nprint(t[k:k + {i + 40}])")
                   for i in range(300)], "Clause 3 is too long, make it shorter")
    assert r.told and r.ran <= 150, f"{r.ran} looks, told {len(r.told)} times"
