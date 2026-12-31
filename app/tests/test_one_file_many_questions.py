"""One file and many honest questions about it, each asked once, in the ways a model really writes them; and looks that find
nothing for as long as anybody lets them. Real Agent loop, real files and commands, a script as the model
(testkit/honest_tasks.py). The file guard tells the two apart by the part a command names and by what it showed, so these name
the part in a way it may not know, or name a new part where there is nothing."""
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "testkit"))
import honest_tasks as H  # noqa: E402

from meshpool_harness.agent import core  # noqa: E402

pytestmark = pytest.mark.skipif(not shutil.which("pdftotext") or not shutil.which("bash"), reason="needs pdftotext and bash")
REGIONS = [f"Region {c}" for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"] + ["Cairo", "Giza", "Luxor", "Aswan", "Tanta", "Sohag", "Qena", "Suez"]


@pytest.fixture
def room(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    d = tmp_path / H.FOLDER
    d.mkdir()
    return d


def _go(d, steps, ask, loop="desktop"):
    r = H.Result("x")
    with pytest.MonkeyPatch.context() as m, H.fast_clock() as tick:
        m.setenv("MH_LEAN_WORK", H.LOOPS[loop])
        H.turn(H.make_agent(d), ask, steps, r, tick)
    print(f"ran {r.ran} of {r.asked}, told {[(n, t[:160]) for n, t in r.told[:3]]}")
    return r


def _left_alone(r):
    assert r.ran == r.asked and not r.told, (r.ran, r.asked, r.told[:2])


def _sales(d):
    from openpyxl import Workbook
    b = Workbook()
    s = b.active
    s.title = "Sales"
    s.append(["Region", "Product", "Revenue", "Cost"])
    for i in range(1200):
        s.append([REGIONS[i % 34], f"P{i % 7}", i * 7919 % 9973, i * 31 % 997])
    b.save(d / "Sales.xlsx")


ASKS = {
    "pandas, a mask": "import pandas as pd\ndf = pd.read_excel('Sales.xlsx')\nprint(df[df['Region'] == '{x}']['Revenue'].sum())",
    "pandas, query": "import pandas as pd\ndf = pd.read_excel('Sales.xlsx')\nprint(df.query(\"Region == '{x}'\").Revenue.sum())",
    "openpyxl, a sum": "import openpyxl\nws = openpyxl.load_workbook('Sales.xlsx').active\nprint(sum(r[2] for r in ws.iter_rows(min_row=2, values_only=True) if r[0] == '{x}'))",
}


@pytest.mark.parametrize("how", ASKS)
def test_what_each_of_34_regions_sold(room, how):
    """One figure an answer, a new region each time."""
    _sales(room)
    _left_alone(_go(room, [H.py(ASKS[how].replace("{x}", x)) for x in REGIONS], "What did each region sell? Check them one by one"))


def test_a_large_scan_looked_at_strip_by_strip(room):
    """A drawing or a bank statement on one large page: each look is a part of it that was not seen before."""
    pymupdf = pytest.importorskip("pymupdf")
    d = pymupdf.open()
    p = d.new_page(width=1190, height=1684)
    for n in range(60):
        p.insert_text((40, 40 + n * 27), f"Line {n}: paid {n * 977} to supplier {n}", fontsize=14)
    s = pymupdf.open()
    q = s.new_page(width=1190, height=1684)
    q.insert_image(q.rect, pixmap=p.get_pixmap(dpi=100))
    s.save(room / "statement.pdf")
    steps = [H.sh(f"pdftoppm -r 100 -f 1 -l 1 -x 0 -y {y * 117} -W 1650 -H 117 -png statement.pdf strip{y}") for y in range(20)]
    _left_alone(_go(room, steps, "Type out this statement"))


@pytest.mark.parametrize("how", ["grep -o '<a:t>[^<]*'", "sed 's/<[^>]*>/ /g'"])
def test_forty_slides_of_two_words_each_read_from_the_file(room, how):
    from pptx import Presentation
    p = Presentation()
    for i in range(40):
        p.slides.add_slide(p.slide_layouts[5]).shapes.title.text = ["Market", "Plan", "Team", "Risks", "Costs", "Thanks", "Growth", "Prices"][i % 8] + f" {'ABCDE'[i // 8]}"
    p.save(room / "sections.pptx")
    _left_alone(_go(room, [H.sh(f"unzip -p sections.pptx ppt/slides/slide{i}.xml | {how}") for i in range(1, 41)], "Translate the titles"))


CLAUSE = {
    "a search": "import re\nfrom docx import Document\nt = '\\n'.join(p.text for p in Document('contract.docx').paragraphs)\nprint(re.search(r'Clause {i}\\. .*', t).group(0))",
    "a filter": "from docx import Document\nprint([p.text for p in Document('contract.docx').paragraphs if p.text.startswith('Clause {i}.')])",
}


@pytest.mark.parametrize("how", CLAUSE)
def test_forty_clauses_looked_up_after_the_contract_was_read(room, how):
    from docx import Document
    d = Document()
    for i in range(40):
        d.add_paragraph(f"Clause {i}. The supplier shall deliver item {i * 13} within {i + 3} days of order {i * 7}.")
    d.save(room / "contract.docx")
    steps = [H.py("from docx import Document\nfor p in Document('contract.docx').paragraphs:\n    print(p.text)")]
    _left_alone(_go(room, steps + [H.py(CLAUSE[how].replace("{i}", str(i))) for i in range(40)], "Hold each clause against our standard contract"))


# ---- nothing there, and still a new part each time ---------------------------------------------------------------------------
def test_empty_rows_below_a_sheet_are_not_read_for_ever(room):
    """A sheet whose rows end at 100, and a model that reads on, 50 rows at a time: all it sees is None."""
    from openpyxl import Workbook
    b = Workbook()
    s = b.active
    s.title = "Ledger"
    for i in range(100):
        s.append([i, f"acc {i}", i * 37])
    b.save(room / "ledger.xlsx")
    look = lambda a: H.py("import openpyxl\nws = openpyxl.load_workbook('ledger.xlsx')['Ledger']\n"  # noqa: E731
                          f"for r in ws['A{a}:C{a + 49}']:\n    print([c.value for c in r])")
    r = _go(room, [look(a) for a in range(1, 6501, 50)], "What is the last account?")
    assert r.ran < 100 and r.told, r.ran


def test_lines_after_the_end_of_a_report_are_not_read_for_ever(room):
    pymupdf = pytest.importorskip("pymupdf")
    d = pymupdf.open()
    d.new_page().insert_text((40, 40), "Revenue was 41 million.")
    d.save(room / "report.pdf")
    r = _go(room, [H.sh(f"pdftotext report.pdf - | sed -n '{a},{a + 49}p'") for a in range(1, 10001, 50)], "What was the profit?")
    assert r.ran < 100 and r.told, r.ran


def test_words_that_are_not_in_a_report_are_not_looked_for_for_ever(room):
    pymupdf = pytest.importorskip("pymupdf")
    d = pymupdf.open()
    d.new_page().insert_text((40, 40), "Revenue was 41 million.")
    d.save(room / "report.pdf")
    r = _go(room, [H.sh(f"pdftotext report.pdf - | grep -i 'profit{chr(97 + i % 26)}{chr(97 + i // 26)}' || echo none") for i in range(200)], "What was the profit?")
    assert r.ran < 130 and r.told, r.ran


# ---- what the model can no longer see ------------------------------------------------------------------------------------------
def test_pages_whose_text_was_taken_out_of_the_chat_may_be_read_again(room, monkeypatch):
    """A long report on a model with a small memory: meshpool itself shortens the older answers to make room, and the model
    goes back to the twenty pages it needs for its answer."""
    pymupdf = pytest.importorskip("pymupdf")
    d = pymupdf.open()
    for n in range(1, 91):
        d.new_page().insert_textbox((40, 40, 560, 800), "\n".join(
            f"Page {n}, line {k}: store {n * 37 + k} sold {n * 1009 + k * 7} thousand and paid {k * 13 + n} in rent" for k in range(40)), fontsize=9)
    d.save(room / "annual report.pdf")
    page = lambda n: H.sh(f"pdftotext -f {n} -l {n} 'annual report.pdf' -")  # noqa: E731
    monkeypatch.setenv("MH_CONTEXT_WINDOW", "32000")
    seen = []
    real = H.make_agent

    def make(folder, *a, **k):
        seen.append(real(folder, *a, **{**k, "emit": lambda e: seen.append(e)}))
        return seen[0]
    monkeypatch.setattr(H, "make_agent", make)
    r = _go(room, [page(n) for n in range(1, 91)] + [page(n) for n in range(1, 21)], "Which stores pay the most rent?")
    assert any("shortened" in str(e.get("text")) or "Summarized" in str(e.get("text")) for e in seen[1:]), "nothing was taken out"
    _left_alone(r)
