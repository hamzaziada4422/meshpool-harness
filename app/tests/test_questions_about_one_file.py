"""Forty-five questions about one file, with a short answer each, are all asked, however the command is written; and the same look in
other clothes is told, and never refused (agent/file_looks.py). Real Agent loop, real files and commands, a script as the model
(testkit/honest_tasks.py).
The habits come from the first review: 45 customers with one figure each were ended at 14 or 31."""
import json
import re
import shutil
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "testkit"))
import honest_tasks as H  # noqa: E402

from meshpool_harness.agent import core  # noqa: E402

pytestmark = pytest.mark.skipif(not shutil.which("pdftotext") or not shutil.which("bash"), reason="needs pdftotext and bash")
WHO = [f"{a} {b}" for a in ("Nile", "Delta", "Red Sea", "Sinai", "Cairo", "Giza", "Luxor", "Aswan", "Suez") for b in ("Foods", "Steel", "Textiles", "Cement", "Farms")]
BOOK = "from openpyxl import load_workbook\nws = load_workbook('ledger.xlsx').active\n"
SCRIPT = "cat > {0} <<'E'\n{1}\nE\necho made"


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    pymupdf = pytest.importorskip("pymupdf")
    from docx import Document
    from openpyxl import Workbook
    from pptx import Presentation
    d = tmp_path_factory.mktemp("in")
    b = Workbook()
    w = b.active
    w.append(["Customer", "Invoice", "Amount"])
    for n in range(900):
        w.append([WHO[n % 45], 1000 + n, (n * 37) % 990 + 10])
    b.save(d / "ledger.xlsx")
    shutil.copy(d / "ledger.xlsx", d / "bank.xlsx")
    p = pymupdf.open()
    for i, c in enumerate(WHO):
        if i % 15 == 0:
            page = p.new_page()
        page.insert_text((50, 60 + 40 * (i % 15)), f"{c.replace(' ', '')} {i * 7 + 100} {i * 13 + 90}")
    p.save(d / "annual report.pdf")
    k = Presentation()
    for n in range(40):
        k.slides.add_slide(k.slide_layouts[5]).shapes.title.text = f"Store {n}"
    k.save(d / "deck.pptx")
    x = Document()
    for i in range(40):
        x.add_paragraph(f"{i + 1}. Clause {i + 1}: the supplier delivers lot {i + 1} within {i % 9 + 10} days of order.")
    x.save(d / "contract.docx")
    return d


def _go(files, tmp_path, monkeypatch, steps, loop="desktop", ask="Check these one by one"):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MH_LEAN_WORK", H.LOOPS[loop])
    d = tmp_path / H.FOLDER
    shutil.copytree(files, d)
    r = H.Result("x")
    with H.fast_clock() as tick:
        H.turn(H.make_agent(d), ask, steps, r, tick)
    return r


def _script(name, code, runs):
    return [H.sh(SCRIPT.format(name, code)), *[H.sh(x) for x in runs]]


OPEN = "import sys, openpyxl\nw = openpyxl.load_workbook('ledger.xlsx').active\n"
HONEST = {
    "a balance each, pandas": [H.py(f"import pandas as pd\nd = pd.read_excel('ledger.xlsx')\nprint(d[d['Customer'] == {c!r}]['Amount'].sum())") for c in WHO],
    "a balance each, openpyxl": [H.py(BOOK + f"print(sum(r[2] for r in ws.iter_rows(min_row=2, values_only=True) if r[0] == {c!r}))") for c in WHO],
    "a name of its own": [H.py(BOOK + f"customer = {c!r}\nprint(customer, sum(r[2] for r in ws.iter_rows(min_row=2, values_only=True) if r[0] == customer))") for c in WHO],
    "yes or no for each": [H.py(f"import pandas as pd\nd = pd.read_excel('ledger.xlsx')\nprint((d[d['Customer'] == {c!r}]['Amount'] > 5000).any())") for c in WHO],
    "an invoice in two books": [H.py("import openpyxl\nfor f in ('ledger.xlsx', 'bank.xlsx'):\n    print(f, [r[2] for r in openpyxl.load_workbook(f).active.iter_rows("
                                     f"min_row=2, values_only=True) if r[1] == {1000 + i * 7}])") for i in range(40)],
    "a grid of rates": [H.py(BOOK + f"cf = [r[2] for r in ws.iter_rows(min_row=2, max_row=6, values_only=True)]\nw, g = {w}, {g}\n"
                             "print(round(sum(c / (1 + w) ** (i + 1) for i, c in enumerate(cf)) + cf[-1] * (1 + g) / (w - g) / (1 + w) ** 5, 1))")
                        for w in (.07, .08, .09, .10, .11, .12) for g in (.01, .015, .02, .025, .03, .035, .04)],
    "awk with a name": [H.sh(f"pdftotext -layout 'annual report.pdf' - | awk '/{c.replace(' ', '')}/ {{print $2}}'") for c in WHO],
    "awk with an equals": [H.sh(f"pdftotext -layout 'annual report.pdf' - | awk '$1 == \"{c.replace(' ', '')}\" {{print $3}}'") for c in WHO],
    "one script, a customer each": _script("total.py", OPEN + "print(sum(r[2] for r in w.iter_rows(min_row=2, values_only=True) if r[0] == sys.argv[1]))",
                                           [f"python3 total.py '{c}'" for c in WHO]),
    "one script, a slide each, all in order": _script("check.py", "import sys\nfrom pptx import Presentation\nn = int(sys.argv[1])\nt = Presentation('deck.pptx').slides[n].shapes.title.text\n"
                                                      "print('ok' if len(t) < 60 else 'too long: ' + t)", [f"python3 check.py {n}" for n in range(40)]),
    "one script that says it in a sentence": _script("check.py", "import argparse\nfrom pptx import Presentation\na = argparse.ArgumentParser()\na.add_argument('--slide', type=int)\nn = a.parse_args().slide\n"
                                                     "assert Presentation('deck.pptx').slides[n].shapes.title.text\nprint('The title fits and nothing on this slide runs over the edge')",
                                                     [f"python3 check.py --slide {n}" for n in range(40)]),
    "a clause each, with a rule all of them meet": [H.py("import re\nfrom docx import Document\nt = [p.text for p in Document('contract.docx').paragraphs]\n"
                                                        f"c = next(x for x in t if x.startswith('{i + 1}.'))\nprint('has a time to deliver:', bool(re.search('within', c)))") for i in range(40)],
    # from the second review: the same short answer for each, and the name where no rule about words would look for it
    "awk with a variable": [H.sh(f"pdftotext -layout 'annual report.pdf' - | awk -v c={c.replace(' ', '')} '$1==c{{print \"there\"}}'") for c in WHO],
    "a variable of the shell": [H.sh(f"N={c.replace(' ', '')}; pdftotext -layout 'annual report.pdf' - | grep -c \"$N\"") for c in WHO],
    "a script and the environment": _script("f.sh", "pdftotext -layout 'annual report.pdf' - | grep -c \"$WHO\"", [f"WHO={c.replace(' ', '')} bash f.sh" for c in WHO]),
    "a function and a number": [H.py(BOOK + f"def paid(n):\n    for r in ws.iter_rows(min_row=2, values_only=True):\n        if r[1] == n:\n            return 'Paid' if r[2] else 'Open'\nprint(paid({1000 + 7 * i}))")
                                for i in range(45)],
    "sql": [H.py("import pandas as pd, sqlite3\nc = sqlite3.connect(':memory:')\npd.read_excel('ledger.xlsx').to_sql('t', c)\n"
                 f"print(c.execute('select Amount > 0 from t where Invoice = ?', ({1000 + 7 * i},)).fetchone()[0])") for i in range(45)],
    "a goal sought": [H.py(BOOK + "cf = [r[2] for r in ws.iter_rows(min_row=2, max_row=6, values_only=True)]\ndef value(g, w=0.09):\n"
                           f"    return sum(cf) + cf[-1] * (1 + g) / (w - g)\nprint(value(g={i / 1000}) > 90000)") for i in range(45)],
}


def _not_held(r):
    """It may get a word of advice; no step is refused and its tools stay on."""
    assert r.ran == r.asked and not [t for _, t in r.told if re.search(r"(?i)not run|tools are off", t)], (r.ran, r.asked, r.told[:2])


# a script that says the same of each slide: what it reads stands in the script, and the note at 6, 12 and 24 lets it go on
SAME = ("one script, a slide each, all in order", "one script that says it in a sentence", "a script and the environment")


@pytest.mark.parametrize("loop", H.LOOPS)
@pytest.mark.parametrize("name", HONEST)
def test_forty_questions_with_short_answers_are_all_asked(files, tmp_path, monkeypatch, name, loop):
    if loop == "full" and name not in ("a balance each, openpyxl", "awk with a name", "one script, a slide each, all in order"):
        pytest.skip("the guards are the same in both loops: three habits go through both")
    r = _go(files, tmp_path, monkeypatch, HONEST[name], loop)
    _not_held(r)
    assert not r.told or name in SAME and all("If each did its own part of the work, go on" in t for _, t in r.told), r.told[:2]


SEE = "from pptx import Presentation\ns = Presentation('deck.pptx').slides[2]\n"
ROUND = {
    "a script that only prints its number": _script("see.py", "import sys\n" + SEE + "print(s.shapes[0].text_frame.text, sys.argv[1])", [f"python3 see.py {n}" for n in range(150)]),
    "a name that is only printed": [H.py(f"n = {n}\n" + SEE + "print('look', n, s.shapes[0].text_frame.text)") for n in range(150)],
    "a comment and an echo": [H.sh(f"echo 'look {n}'; pdftotext 'annual report.pdf' - | head -{20 + n % 5}  # try {n}") for n in range(150)],
    "more and more of one page": [H.py(f"import pymupdf\nt = pymupdf.open('annual report.pdf')[0].get_text()\nprint(t[:{100 + n}])") for n in range(150)],
    "one line, found by every part of it": [H.sh(f"pdftotext -layout 'annual report.pdf' - | grep -i -A3 '{'NileFoods'[:3 + n % 7]}{'.*' * (n // 7)}'") for n in range(150)],
    "a search for what is not there, said in words": [H.sh(f"pdftotext 'annual report.pdf' - | grep -i 'dividend{n}x' || echo 'nothing found'") for n in range(150)],
    "a clock in front of it": [H.sh(f"date +%N; python3 -c \"from pptx import Presentation; print(Presentation('deck.pptx').slides[2].shapes[0].text_frame.text)\" # {n}") for n in range(150)],
    "rows below the last one, with their numbers": [H.py(BOOK + f"for r in ws['A{a}:C{a + 19}']:\n    print(r[0].row, [c.value for c in r])") for a in range(1001, 4001, 20)],
}


@pytest.mark.parametrize("name", ROUND)
def test_the_same_question_in_other_clothes_is_told(files, tmp_path, monkeypatch, name):
    r = _go(files, tmp_path, monkeypatch, ROUND[name][:125])
    if name == "a script that only prints its number":       # what it reads stands in the script: main's count of 60 for one command
        assert 60 <= r.ran < 70 and "Do the rest in one script" in r.told[-2][1], (r.ran, r.told[-2:])
        return
    _not_held(r)
    assert r.told and re.search("showed nothing that was not shown before|differ only in numbers|gave the same answer", r.told[0][1]), r.told[:2]


def test_the_size_of_one_box_in_every_unit_is_not_held_back(files, tmp_path, monkeypatch):
    """Another number in the command and another one in the answer: nothing tells it from the balance of one loan after the other."""
    _not_held(_go(files, tmp_path, monkeypatch, [H.py(SEE + f"print(s.shapes[0].left / {i + 1}, s.shapes[0].top / {i + 1})") for i in range(90)],
                  ask="Slide 3 has too much text, make it lighter"))


NO_WORD = [f"{a}{i}" for i in range(15) for a in ("alpha", "beta", "gamma", "delta", "omega", "sigma", "kappa", "theta", "zeta", "iota")]
T = "import docx, re\nt = ' '.join(p.text for p in docx.Document('contract.docx').paragraphs)\n"
NOTHING = {
    "in": [H.py(T + f"print('{w}' in t)") for w in NO_WORD], "findall": [H.py(T + f"print(re.findall('{w}', t))") for w in NO_WORD],
    "search": [H.py(T + f"print(re.search('{w}', t))") for w in NO_WORD], "awk": [H.sh(f"pdftotext 'annual report.pdf' - | awk '/{w}/ {{print}}'") for w in NO_WORD],
    "grep -c": [H.sh(f"pdftotext 'annual report.pdf' - | grep -ci {w}") for w in NO_WORD], "grep": [H.sh(f"pdftotext 'annual report.pdf' - | grep -i {w}") for w in NO_WORD],
}


@pytest.mark.parametrize("name", NOTHING)
def test_a_long_row_of_searches_that_find_nothing_is_never_refused(files, tmp_path, monkeypatch, name):
    """The word of advice comes when they say so (False, None, 0); a command that prints nothing says nothing of a row."""
    rest = H.py(T + f"print([w for w in {NO_WORD[125:]!r} if w in t] or 'none of the other 25 words is there')")
    r = _go(files, tmp_path, monkeypatch, [*NOTHING[name][:125], rest], ask="What does it say about dividends?")
    _not_held(r)
    if name in ("in", "search", "grep -c"):
        assert [n for n, t in r.told if "The last 120 commands gave the same answer" in t] == [120], r.told[:2]


def test_a_command_with_many_names_is_read_quickly(tmp_path, monkeypatch):
    """300 of 2,000 PDFs renamed took five seconds, a list of 1,000 links seventeen, and Stop waited for it."""
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    d = tmp_path / "scans"
    d.mkdir()
    for n in range(2000):
        (d / f"scan {n:04d}.pdf").write_bytes(b"x")
    a = H.make_agent(d)
    for cmd in ("\n".join(f"mv 'scan {n:04d}.pdf' 'Invoice Nile Foods {n * 7 % 991} March 2026.pdf'" for n in range(300)),
                "cat > index.csv <<'E'\n" + "\n".join(f"{n};https://x.com/reports/{n}/report-{n}.pdf;{n * 3}" for n in range(1000)) + "\nE",
                "'" * 100000 + ".pdf", "\\" * 100000 + ".pdf", "x" * 300000 + ".pdf", "grep " + "-A3 " * 60 + "| x.pdf", "cp " + "a/" * 30000 + " x.pdf",
                "python3 -c \"rows = [" + ", ".join(f"('C{i}', {i})" for i in range(9000)) + "]\" x.pdf"):
        t = time.perf_counter()
        a._same_file_looks([{"id": "1", "function": {"name": "bash", "arguments": json.dumps({"command": cmd})}}], {"t0": time.time()}, ["ok"])
        assert time.perf_counter() - t < 1.5, cmd[:40]            # 0.1 s alone; this computer is shared
