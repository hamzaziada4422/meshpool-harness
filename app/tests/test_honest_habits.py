"""One honest habit each, longer than any of the thirty tasks (test_honest_tasks.py), in the real Agent loop with real files:
forty clauses that are not in the contract, ninety statements that differ in their figures, thirty long scripts with the same
first page, fourteen saves that change no figure. Each was told off or ended as a loop. Next to them, the same habit when it
really goes nowhere: that still ends."""
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "testkit"))
import honest_tasks as H  # noqa: E402

from meshpool_harness.agent import core  # noqa: E402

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


def test_what_goes_nowhere_ends_in_the_other_guards_too(tmp_path):
    """The same habits without anything new: figures from nowhere, a failing search for one word, one timing after another."""
    for i, steps in enumerate(([H.sh(f"echo $(({n} * 7))") for n in range(200)],
                               [H.sh(f"grep -n 'x{n}' none.txt") for n in range(200)],
                               [H.sh(f"python3 -c \"print('size', {n}, 'took', {n} * 2, 's')\"") for n in range(200)])):
        (tmp_path / str(i)).mkdir()
        r = _go(tmp_path / str(i), steps, "Is this right?", files={"none.txt": "nothing\n"})
        assert r.ran < 130 and r.told, (i, r.ran)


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
