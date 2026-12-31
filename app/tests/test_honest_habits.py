"""One honest habit each, longer than any of the thirty tasks (test_honest_tasks.py), in the real Agent loop with real files:
forty clauses that are not in the contract, ninety statements that differ in their figures, thirty long scripts with the same
first page, fourteen saves that change no figure. Each was told off or ended as a loop. Next to them, the same habit when it
really goes nowhere: that ends when it is the same call, and is told when no rule can tell."""
import re
import shutil
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "testkit"))
import honest_tasks as H  # noqa: E402

from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent import repeats as RP  # noqa: E402
from meshpool_harness.agent import review_loop as RL  # noqa: E402

pytestmark = pytest.mark.skipif(not (shutil.which("pdftotext") and shutil.which("soffice") and shutil.which("bash")),
                                reason="needs pdftotext, soffice and bash")


@pytest.fixture(autouse=True)
def _own_place(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")


# ---- what the repeat, timing and failure guards took for a loop ---------------------------------------------------------------
def _go(tmp_path, steps, ask, loop="desktop", files=None):
    d = tmp_path / H.FOLDER
    d.mkdir()
    for name, text in (files or {}).items():
        (d / name).write_text(text, encoding="utf-8")
    r = H.Result("habit")
    with pytest.MonkeyPatch.context() as m, H.fast_clock() as tick:
        m.setenv("MH_LEAN_WORK", H.LOOPS[loop])
        H.turn(H.make_agent(d), ask, steps, r, tick)
    return r


def _left_alone(r):
    assert r.ran == r.asked and not r.told, (r.ran, r.asked, r.told[:2])


@pytest.mark.parametrize("loop", H.LOOPS)
def test_ninety_statements_that_differ_only_in_their_numbers(tmp_path, loop):
    """One form filled in ninety times: the answers are alike but for the figures, and the figures are the work."""
    form = "".join(f"Statement {n}\nOpening {n * 311}\nPaid in {n * 47}\nPaid out {n * 29}\nFees {n % 7}\nInterest {n % 11}\nClosing {n * 329}\n" for n in range(1, 91))
    _left_alone(_go(tmp_path, [H.sh(f"sed -n '{7 * n + 1},{7 * n + 7}p' statements.txt") for n in range(90)], "Which of the statements don't add up?", loop,
                    {"statements.txt": form}))


def test_eighty_rows_of_a_list_looked_up_one_by_one(tmp_path):
    """One figure an answer, from a file: every row is a new one."""
    rows = "".join(f"C{n:03d};{n * 977}\n" for n in range(1, 81))
    _left_alone(_go(tmp_path, [H.sh(f"awk -F';' '$1==\"C{n:03d}\" {{print $2}}' balances.csv") for n in range(1, 81)], "Do these balances agree with the letters?",
                    files={"balances.csv": rows}))


def test_a_hundred_rows_that_are_all_in_order(tmp_path):
    """The same word a hundred times, each time about another row."""
    rows = "".join(f"{n};{n * 3}\n" for n in range(1, 101))
    steps = [H.sh(f"sed -n '{n}p' balances.csv | awk -F';' '{{print ($2 == $1 * 3) ? \"in order\" : \"wrong\"}}'") for n in range(1, 101)]
    _left_alone(_go(tmp_path, steps, "Is each line right?", files={"balances.csv": rows}))


@pytest.mark.parametrize("unit", ["ran 45 s", "opened in the 1990s", "stopped 3 min 20 s", "answered in 12 ms"])
def test_pages_that_speak_of_seconds_are_not_timing_runs(tmp_path, unit):
    log = "".join(f"Line {n}: machine {n % 9} {unit}, {n * 13} bottles, {n * 7 % 50} thrown out\n" for n in range(1, 41))
    _left_alone(_go(tmp_path, [H.sh(f"python3 -c \"print(open('log.txt').read().splitlines()[{n}])\"") for n in range(40)], "Write up the stops of November",
                    files={"log.txt": log}))


def test_words_that_are_not_in_the_contract_are_answers(tmp_path):
    words = ("indexation", "penalty", "exclusivity", "assignment", "audit", "escrow", "warranty", "indemnity", "insurance", "arbitration", "set-off", "force majeure",
             "change of control", "liquidated", "guarantee", "retention", "governing", "counterparts", "waiver", "severability")
    steps = [H.sh(f"grep -n -i '{w}' contract.txt") for w in words] + [H.sh("wc -l contract.txt")] + [H.sh(f"cat contract.txt | grep -c '{w}'") for w in words]
    _left_alone(_go(tmp_path, steps, "Which of our usual clauses are missing?", files={"contract.txt": "The supplier delivers linen each Monday.\n"}))


def test_two_lists_held_against_each_other_differ_each_time(tmp_path):
    """diff says "different" with exit code 1."""
    files = {f"{side} {n}.txt": f"store {n}\nrent {n * 100 + (side == 'new')}\n" for n in range(20) for side in ("old", "new")}
    _left_alone(_go(tmp_path, [H.sh(f"diff 'old {n}.txt' 'new {n}.txt'") for n in range(20)] + [H.sh(f"cmp 'old {n}.txt' 'new {n}.txt'") for n in range(20)],
                    "What changed in each store?", files=files))


@pytest.mark.parametrize("loop", H.LOOPS)
def test_long_scripts_with_the_same_beginning_are_different_scripts(tmp_path, loop):
    top = "\n".join(f"ACCOUNT_{n} = 'account number {n} of the ledger, in thousands'" for n in range(60))
    _left_alone(_go(tmp_path, [H.py(f"{top}\nprint('check', {n}, {n} * 41 + 7, 'stands in the ledger')") for n in range(30)], "Check the ledger", loop))


def test_what_goes_nowhere_in_the_other_guards(tmp_path):
    """Figures from nowhere end, and so does one timing after another. A search for one word after another is not a failure."""
    for i, steps in enumerate(([H.sh(f"echo $(({n} * 7))") for n in range(125)],
                               [H.sh(f"grep -n 'x{n}' none.txt") for n in range(60)],
                               [H.sh(f"python3 -c \"print('size', {n}, 'took', {n} * 2, 's')\"") for n in range(60)])):
        (tmp_path / str(i)).mkdir()
        r = _go(tmp_path / str(i), steps, "Is this right?", files={"none.txt": "nothing\n"})
        if i == 1:
            assert r.ran == r.asked and not r.told, (r.ran, r.told[:2])
        else:
            assert r.ran < (70 if i == 0 else 40) and r.told, (i, r.ran)
        if i == 0:
            assert r.told[0][0] == 50 and "one script" in r.told[0][1], r.told[:2]          # told ten steps before it is refused


# ---- the guards the thirty tasks found: saves, office tools, checks -----------------------------------------------------------
def _book(d, sheets=8):
    from openpyxl import Workbook
    b = Workbook()
    for n in range(sheets):
        s = b.create_sheet(f"Store {n}")
        s.append(["Rent", 100 + n])
        s.append(["Value per share", 12.5])
    b.save(d / "stores.xlsx")


def _steps_on_a_book(tmp_path, steps, ask, loop="desktop"):
    d = tmp_path / "in"
    d.mkdir()
    _book(d)
    return _go(tmp_path, [H.sh("cp ../in/stores.xlsx ."), *steps], ask, loop)


def test_colours_put_on_a_workbook_sheet_by_sheet_are_not_a_build_that_stands_still(tmp_path):
    """No figure moves in fourteen saves, and none should: building was off after the fifth."""
    paint = [H.py(f"from openpyxl import load_workbook\nfrom openpyxl.styles import PatternFill\nb = load_workbook('stores.xlsx')\nb['Store {n % 8}']['{'AB'[n // 8]}1'].fill = "
                  f"PatternFill('solid', fgColor='DDEEFF')\nb.save('stores.xlsx')\nprint('done')") for n in range(14)]
    _left_alone(_steps_on_a_book(tmp_path, paint, "Give each sheet a blue heading"))


def test_the_same_save_again_and_again_still_ends(tmp_path):
    same = [H.py(f"# try {n}\nfrom openpyxl import load_workbook\nb = load_workbook('stores.xlsx')\nb['Store 1']['B1'] = 101\nb.save('stores.xlsx')") for n in range(30)]
    r = _steps_on_a_book(tmp_path, same, "Correct the rent of store 1")
    assert r.ran <= 10 and any("building is off" in t for _, t in r.told), (r.ran, r.told)


@pytest.mark.parametrize("loop", H.LOOPS)
def test_a_workbook_recalculated_after_each_change_keeps_its_answers(tmp_path, loop):
    """The eighth answer that is the same as the last was kept from the model, though the file was another one."""
    steps = [x for n in range(10) for x in (
        H.py(f"from openpyxl import load_workbook\nb = load_workbook('stores.xlsx')\nb['Store 2']['A{n + 5}'] = 'Note {n}'\nb.save('stores.xlsx')"),
        H.tool("recalc_and_read", path="stores.xlsx"))]
    _left_alone(_steps_on_a_book(tmp_path, steps, "Add the notes, and tell me if a formula breaks", loop))


def test_a_file_made_again_from_a_changed_one_was_not_made_twice(tmp_path):
    steps = [x for n in range(3) for x in (H.make_memo("Note.docx", ["The rent goes up. " * (9 - n)]), H.tool("convert_document", path="Note.docx", to="pdf"))]
    _left_alone(_steps_on_a_book(tmp_path, steps, "One page, as a PDF"))
    (tmp_path / "again").mkdir()
    r = _steps_on_a_book(tmp_path / "again", [steps[0], steps[1], H.sh("ls"), steps[1]], "One page, as a PDF")
    assert any("exact call" in t for _, t in r.told), "made twice from the same file: that is worth a word"


def test_the_same_edit_twice_and_the_same_work_on_a_changed_file(tmp_path):
    a = H.make_agent(tmp_path)
    (tmp_path / "in.docx").write_text("one")

    def call(name, args, does):
        a.__dict__.setdefault("_named_before", {})[threading.get_ident()] = RP.named_files(a.root, args)
        does()
        return bool(a._repeat_note(name, args, True))
    make = lambda: (tmp_path / "out.pdf").write_text((tmp_path / "in.docx").read_text() * 2)  # noqa: E731
    args = {"path": "in.docx", "output": "out.pdf"}
    assert not call("mcp__x__convert", args, make)
    (tmp_path / "in.docx").write_text("one, corrected")
    assert not call("mcp__x__convert", args, make)
    assert call("mcp__x__convert", args, make)                    # nothing changed in between
    row = {"file": "in.docx", "row": "Rent"}
    add = lambda: (tmp_path / "in.docx").write_text((tmp_path / "in.docx").read_text() + " Rent")  # noqa: E731
    assert not call("mcp__x__append_row", row, add) and call("mcp__x__append_row", row, add)
    assert not call("mcp__x__book_room", {"room": "2"}, str) and call("mcp__x__book_room", {"room": "2"}, str)


def test_a_finished_deck_checked_slide_by_slide_is_not_told_to_stop(tmp_path):
    from pptx import Presentation
    p = Presentation()
    for n in range(9):
        p.slides.add_slide(p.slide_layouts[5]).shapes.title.text = f"Store {n}"
    (tmp_path / "in").mkdir()
    p.save(tmp_path / "in" / "deck.pptx")
    save = H.py("from pptx import Presentation\np = Presentation('../in/deck.pptx')\np.save('deck.pptx')")
    look = [H.py(f"from pptx import Presentation\nassert Presentation('deck.pptx').slides[{n}].shapes.title.text == 'Store {n}'\nprint('ok {n}')") for n in range(9)]
    _left_alone(_go(tmp_path, [save, *look], "Check each slide of the deck"))
    (tmp_path / "b" / "in").mkdir(parents=True)
    p.save(tmp_path / "b" / "in" / "deck.pptx")
    r = _go(tmp_path / "b", [save, *[H.py(f"from pptx import Presentation\nassert Presentation('deck.pptx').slides[0].shapes.title.text == 'Store 0'\nprint('ok')") for n in range(9)]],
            "Check the deck")
    assert r.told, "the first slide checked nine times"


def test_what_is_the_same_call_and_what_is_the_same_file(tmp_path):
    long = "x = 1\n" * 900
    a, b, c = (RP.call_key("bash", long + t) for t in ("print(1)", "print(2)", "print(y)"))
    assert len({a, b, c}) == 3 and a == RP.call_key("bash", long + "print(1)")
    kind = [re.sub(r"\d+", "#", k) for k in (a, b, c)]
    assert kind[0] == kind[1] != kind[2]                          # only its numbers changed; another line
    (tmp_path / "data 1.csv").write_text("a;1")
    (tmp_path / "calc.py").write_text("print(1)")
    for cmd, yes in (("sed -n 4p 'data 1.csv'", True), ("sed -n 4p data\\ 1.csv", True), ("python3 -c \"print(open('data 1.csv').read())\"", True),
                     ("python3 calc.py 'data 1.csv' 4", False), ("time wc -l 'data 1.csv'", False), ("echo 4", False), ("cat none.csv", False)):
        assert RP.looks_at_file(tmp_path, cmd) is yes, cmd
    st = {}
    assert [RL.note_rebuild(st, "d", "f", None, m, False) for m in "abcdefgh"] == [0] * 8          # eight new versions, no checker
    assert [RL.note_rebuild(st, "d", "f", None, "h", False) for _ in range(3)] == [1, 2, 3]          # the last one, saved again
    st = {}
    assert [RL.note_rebuild(st, "d", "f", 4, m, True) for m in "abcdef"] == [0, 1, 2, 3, 4, 5]      # a checker found as much each time


# ---- files that make a long task longer ---------------------------------------------------------------------------------------
def test_a_list_of_120000_rows_is_read_to_its_end(tmp_path):
    (tmp_path / "in").mkdir()
    make = H.py("from openpyxl import Workbook\nb = Workbook(write_only=True)\ns = b.create_sheet('Sales')\nfor n in range(120000):\n    s.append([n, f'Store {n % 90}', n * 7 % 1000])\n"
                "b.save('sales.xlsx')\nprint('made')")
    look = [H.py(f"from openpyxl import load_workbook\nws = load_workbook('sales.xlsx', read_only=True)['Sales']\nr = list(ws.iter_rows(min_row={a}, max_row={a + 9}, values_only=True))\nprint(r)")
            for a in range(1, 9000, 1000)]
    out = H.py("import csv\nfrom openpyxl import load_workbook\nw = csv.writer(open('sales.csv', 'w'))\n[w.writerow(r) for r in load_workbook('sales.xlsx', read_only=True)['Sales'].iter_rows(values_only=True)]\nprint('out')")
    lines = [H.sh(f"sed -n '{a},{a + 1999}p' sales.csv | awk -F, '{{s += $3}} END {{print NR, s}}'") for a in range(1, 120000, 2000)]
    pages = [H.sh(f"sed -n '{a},{a + 99}p' sales.csv") for a in range(1, 6000, 100)]
    _left_alone(_go(tmp_path, [make, *look, out, *lines, *pages], "What did each store sell?"))


def test_an_arabic_scan_with_a_vague_request_in_a_follow_up(tmp_path):
    """No text in it at all: page after page as a picture, strip after strip, and nothing printed but sizes."""
    pymupdf = pytest.importorskip("pymupdf")
    d = tmp_path / H.FOLDER
    d.mkdir()
    page = pymupdf.open(H.HERE / "finance_cases" / "sector-page-gulf-cement" / "files" / "نشرة المبيعات أكتوبر 2026.pdf")[0]
    scan = pymupdf.open()
    for n in range(12):
        pix = page.get_pixmap(dpi=40, clip=pymupdf.Rect(0, n * 9, page.rect.width, page.rect.height))
        scan.new_page().insert_image(pymupdf.Rect(0, 0, 590, 840), pixmap=pix)
    scan.save(d / "كشف ممسوح.pdf")
    steps = [x for n in range(1, 13) for x in (
        H.sh(f"pdftotext -f {n} -l {n} 'كشف ممسوح.pdf' -"), H.sh(f"pdftoppm -r 60 -f {n} -l {n} -png 'كشف ممسوح.pdf' ص"),
        *[H.py(f"from PIL import Image\nim = Image.open('ص-{n:02d}.png')\nw, h = im.size\nim.crop((0, h * {k} // 3, w, h * {k + 1} // 3)).save('ص-{n:02d}-{k}.png')\nprint('ok')") for k in range(3)])]
    first, r = H.Result("one"), H.Result("two")
    with H.fast_clock() as tick:
        a = H.make_agent(d)
        H.turn(a, "إيه الملف ده؟", [H.sh("ls -la")], first, tick)
        H.turn(a, "طيب شوفه كده", steps, r, tick)
    _left_alone(r)
