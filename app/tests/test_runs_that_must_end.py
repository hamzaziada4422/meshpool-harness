"""The runs that go nowhere, in the real Agent loop with real commands and a script as the model. The same command again and again
ends with one plain sentence. Another command each time that shows nothing new is told so and goes on: no rule can tell it from
work, and the person has the card (agent/check_in.py). Next to test_honest_tasks.py, which holds the runs that must be left alone."""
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


# a few words with another figure in each, asked for in two ways in turn: no row of equal answers, so nothing is said
UNTOLD = ("how large the words are",)
# the name comes from a redirection, a pattern or a variable: no count of looks at one file, and no line about it
UNTIED = ("a name with a space and no quotes", "a pattern", "a variable", "a full path")
# the same lines of the same text (repeats._lines), a file that is not there, and one script with another number: these end as before
ENDS = {"one page over and over": 26, "one page, other words to ask for it": 26, "ten pages round and round": 60, "a letter wrong": 26, "a script that reads it": 70}


def _lines(r):
    return [e["text"] for e in r.events if "looked at 30 times so far, and the work goes on" in str(e.get("text"))]


@pytest.mark.parametrize("name", NAMES)
def test_looking_at_the_same_thing_in_another_way_each_time_is_told(room, name):
    r = _go(room, [NAMES[name](i) for i in range(125)])
    assert r.final.strip() == SAID and (r.ran <= ENDS[name] if name in ENDS else r.ran == 125), (r.ran, r.told[-1:])
    assert bool(r.told) == (name not in UNTOLD), r.told[:2]
    if name not in ENDS:                                 # nobody is there: one line in the record of the run, and it goes on
        assert len(_lines(r)) == (name not in UNTIED), _lines(r)


@pytest.mark.parametrize("step", [
    lambda i: H.sh(f"head -c 300 'store {i}/report.xlsx' | wc -c"),
    lambda i: H.py(f"from openpyxl import load_workbook\nprint(load_workbook('store {i}/report.xlsx').active['A1'].value)"),
    lambda i: H.sh(f"echo 'report.xlsx, try {i}'"), lambda i: H.sh(f"ls -l report.xlsx | cut -c1-{i + 5}"), lambda i: H.sh(f"grep -c report.xlsx notes.txt | head -{i + 1}"),
    lambda i: H.sh(f"head -c {i + 5} report.xlsx deck.pptx"), lambda i: H.sh(f"cd 'store {i}' && head -c 300 report.xlsx | wc -c"),
    lambda i: H.sh(f"head -c {i + 5} report.xlsx/x"),
], ids=["40 folders", "40 folders, a script", "echo", "ls", "grep", "two files", "another folder first", "it failed"])
def test_what_is_not_forty_looks_at_one_file_is_not_called_that(room, step):
    """"report.xlsx has been looked at 30 times" stood in the record for forty files of that name, each opened once, and for a name in an echo."""
    from openpyxl import Workbook
    for i in range(40):
        (room / f"store {i}").mkdir()
        Workbook().save(room / f"store {i}" / "report.xlsx")
    shutil.copy(room / "store 1" / "report.xlsx", room)
    (room / "notes.txt").write_text("see report.xlsx")
    assert not _lines(_go(room, [step(i) for i in range(40)], "Which store has no report?"))


def test_one_file_opened_by_two_paths_is_one_file(room):
    (room / "link").symlink_to(room, target_is_directory=True)
    r = _go(room, [H.sh(f"head -c {i + 5} {'link/' if i % 2 else ''}deck.pptx") for i in range(40)])
    assert _lines(r) == ["deck.pptx has been looked at 30 times so far, and the work goes on."]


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
    word when its tools are off it is asked twice more, and a workbook may be looked at longest (30). Only what it
    tries again word for word counts, so it takes a few tries more than when every look did."""
    r = _go(room, [H.sh(TRIES[i % len(TRIES)].format(f="'" + name + "'", n=40 + i)) for i in range(150)], ask, answer="الملف مقفل بكلمة سر. أرسل لي كلمة السر أو نسخة مفتوحة." if ar else "")
    assert r.ran <= (90 if name.endswith("xlsx") else 60), f"{r.ran} tries"
    shown = [str(e.get("text") or "") for e in r.events if e.get("type") in ("assistant", "error")]
    words = r.final if r.final.strip() and r.final.strip() != "(no reply)" else "\n".join(shown)
    assert len(words.strip()) > 20, shown
    if ar:
        assert re.search("[\u0600-\u06ff]{3}", words), words


def test_the_same_page_as_a_picture_in_every_size_is_not_held_back(room):
    """A model that can't see pictures asks for a sharper one, and a sharper one: it prints nothing, so nothing is known of it."""
    r = _go(room, [H.sh(f"pdftoppm -r {50 + 5 * i} -f 1 -l 1 -png scan.pdf p{i}") for i in range(40)], "What does this page say?")
    assert r.ran == 40 and r.final.strip() == SAID and not r.told


@pytest.mark.parametrize("ask, letters", [("اجعل الشريحة الثالثة أخف", "[\u0600-\u06ff]"), ("Make slide 3 lighter", "[a-z]")], ids=["ar", "en"])
def test_a_model_that_never_answers_in_words_is_answered_for(room, ask, letters):
    """It asks for tools while they are off: the app ends the turn itself, in the language of the person."""
    a = H.make_agent(room, emit=(seen := []).append)
    n = iter(range(1, 400))

    def post(base, key, body, stream, *x):
        i = next(n)
        return {"choices": [{"message": {"role": "assistant", "content": "", "tool_calls": [{"id": f"k{i}", "type": "function", "function": {
            "name": "shell", "arguments": '{"command": ["bash", "-lc", "head -c 9 \'عرض المجلس.pptx\'"]}'}}]}, "finish_reason": "tool_calls"}], "usage": {}}, False
    a._post = post
    final = a.send(ask)
    assert next(n) <= 40 and re.search(letters + "{3}", final), final
    assert any(e.get("type") == "error" and e.get("loop") for e in seen)
    _said_once(seen, final)


def _said_once(seen, final):
    """Why it ended stands in one line, with one next step, and not in the reply as well; no "agent", no "steer"."""
    line, = [e["text"] for e in seen if e.get("type") == "error" and e.get("loop")]
    assert not re.search(r"\b(?:agents?|steer)\b", line, re.I) and len(re.findall(r"[.؟!](?:\s|$)", line)) == 2, line
    words = lambda t: {w for w in re.findall(r"\w{4,}", t.lower())}  # noqa: E731
    assert len(words(line) & words(final)) < 3, (line, final)


# ---- polish: the file changes with every save, and nothing gets further
NEW_DECK = ("from pptx import Presentation\nfrom pptx.util import Pt, Inches\nfrom pptx.dml.color import RGBColor\n"
            "p = Presentation()\ns = p.slides.add_slide(p.slide_layouts[5])\n")
WAYS = ["growing", "rising", "climbing", "moving up", "going up", "up", "higher", "stronger"]


def _nudge(i):
    return H.py(NEW_DECK + f"s.shapes.title.text = 'Revenue rose 12% to 4.2 million'\nb = s.shapes.add_textbox(Pt({72 + i}), Pt(150), Inches(6), Inches(2))\n"
                "b.text_frame.text = 'From 3.75 million in the second quarter'\np.save('Q3 revenue.pptx')\nprint('saved')")


def _reword(i):
    return H.py(NEW_DECK + f"s.shapes.title.text = 'Revenue is {WAYS[i % 8]}{' and ' + WAYS[i // 8 % 8] if i > 7 else ''}: 12% to 4.2 million'\np.save('Q3 revenue.pptx')\nprint('saved')")


def _look(i):
    return H.sh("python3 -c \"from pptx import Presentation;print([x.text_frame.text for x in Presentation('Q3 revenue.pptx').slides[0].shapes])\"")


def _in_place(i, more=""):
    return H.py("from pptx import Presentation\np = Presentation('deck.pptx')\np.slides[2].shapes[0].text_frame.text = "
                f"'Q3: {WAYS[i % 8]} and {WAYS[i // 8 % 8]}{more}'\np.save('deck.pptx')\nprint('saved')")


POLISH = {"moved by a point": [_nudge(i) for i in range(70)], "other words": [_reword(i) for i in range(60)],
          "moved and looked at": [f(i) for i in range(60) for f in (_nudge, _look)], "one title of an open deck": [_in_place(i) for i in range(60)],
          "one title, another figure each time": [_in_place(i, f" by {i + 3}%") for i in range(60)]}


@pytest.mark.parametrize("loop", H.LOOPS)
@pytest.mark.parametrize("name", POLISH)
def test_one_slide_saved_again_and_again_is_put_to_the_person(room, name, loop, monkeypatch):
    """The same slide saved 70 times, each time a little different. Before (3ed64b6c) building went off after 6 saves, and then after
    12 that went over the same pieces; both counts also ended a form filled in row by row and 24 bars coloured one a step. Now the
    person is told, and decides; the model hears nothing and building stays on."""
    r = _go(room, POLISH[name], "Make one slide on Q3 revenue. It went from 3.75 to 4.2 million.", "Here is your slide.", loop, monkeypatch)
    said = [e for e in r.events if "saved 30 times" in str(e.get("text")) or e.get("type") == "checkin" and e.get("saves") == 30]
    assert len(said) == 1 and r.ran == r.asked and not r.told, (said, r.ran, r.told[:2])
    assert r.final.strip()


CHART = "from pptx.enum.chart import XL_LABEL_POSITION\nch = [x for x in p.slides[0].shapes if x.has_chart][0].chart\npl = ch.plots[0]\n"
SETTINGS = ["ch.has_legend = False", "pl.gap_width = 60", "pl.has_data_labels = True", "pl.data_labels.number_format = '#,##0.0'\npl.data_labels.number_format_is_linked = False",
            "pl.data_labels.font.size = Pt(14)", "ch.value_axis.visible = False", "ch.value_axis.has_major_gridlines = False", "ch.category_axis.tick_labels.font.size = Pt(12)",
            "pl.series[0].format.fill.solid()\npl.series[0].format.fill.fore_color.rgb = RGBColor(0, 51, 102)",
            "pt = pl.series[0].points[3]\npt.format.fill.solid()\npt.format.fill.fore_color.rgb = RGBColor(230, 120, 0)", "ch.has_title = True\nch.chart_title.text_frame.text = 'Revenue, EGP billion'",
            "ch.category_axis.format.line.color.rgb = RGBColor(150, 150, 150)", "pl.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END", "ch.font.name = 'Calibri'",
            "ch.value_axis.minimum_scale = 0", "ch.category_axis.has_major_gridlines = False"]


def _chart(at):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Pt
    p, d = Presentation(), CategoryChartData()
    d.categories = [f"M{i}" for i in range(24)]
    d.add_series("Revenue", [3 + i / 10 for i in range(24)])
    s = p.slides.add_slide(p.slide_layouts[5])
    s.shapes.title.text = "Revenue"
    s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Pt(60), Pt(140), Pt(600), Pt(320), d)
    p.save(at)


def _edit(name, code):
    return H.py(f"from pptx import Presentation\nfrom pptx.util import Pt\nfrom pptx.dml.color import RGBColor\np = Presentation('{name}')\n{code}\np.save('{name}')\nprint('saved')")


@pytest.mark.parametrize("name", ["slide after slide", "words, then sizes, then colours", "a cell after a cell", "a paragraph after a paragraph", "a table filled cell by cell", "a line after a line in one box", "one script that grows",
                                  "24 bars of one chart", "16 settings of one chart", "16 settings, each looked at"])
@pytest.mark.parametrize("loop", H.LOOPS)
def test_work_saved_piece_by_piece_is_not_polish(room, name, loop, monkeypatch):
    if loop == "full" and "chart" not in name and "settings" not in name:
        pytest.skip("the count of saves is the same in both loops: two cases go through both")
    from docx import Document
    from openpyxl import Workbook
    from pptx import Presentation
    p = Presentation()
    for i in range(30):
        s = p.slides.add_slide(p.slide_layouts[1])
        s.shapes.title.text, s.placeholders[1].text = f"Store {i}", "To be written"
    p.save(room / "stores.pptx")
    b = Workbook()
    b.active.append(["Store", "Rent", "Sales"])
    b.save(room / "rents.xlsx")
    Document().save(room / "memo.docx")
    _chart(room / "Q3.pptx")
    at = lambda i: f"p.slides[{i}].shapes"  # noqa: E731
    steps = {
        "slide after slide": [_edit("stores.pptx", f"{at(i)}[1].text_frame.text = 'Store {i} sold more in spring'") for i in range(30)],
        "words, then sizes, then colours": [x for i in range(12) for x in (
            _edit("stores.pptx", f"{at(i)}[1].text_frame.text = 'Store {i} sold more in spring'"),
            _edit("stores.pptx", f"{at(i)}[1].text_frame.paragraphs[0].runs[0].font.size = Pt({14 + i % 3})"),
            _edit("stores.pptx", f"{at(i)}[0].text_frame.paragraphs[0].runs[0].font.color.rgb = RGBColor(0, 40, 90)"))],
        "a cell after a cell": [H.py(f"from openpyxl import load_workbook\nb = load_workbook('rents.xlsx')\nb.active['{'ABC'[i % 3]}{i // 3 + 2}'] = {i * 7}\nb.save('rents.xlsx')\nprint('saved')") for i in range(36)],
        "a paragraph after a paragraph": [H.py(f"from docx import Document\nd = Document('memo.docx')\nd.add_paragraph('Point {i}: the rent of store {i} rises in May.')\nd.save('memo.docx')\nprint('saved')") for i in range(30)],
        "a table filled cell by cell": [_edit("stores.pptx", "s = p.slides[0].shapes\nt = next((x for x in s if x.has_table), None) or s.add_table(8, 3, Pt(40), Pt(150), Pt(600), Pt(300))\n"
                                              f"t.table.cell({i // 3}, {i % 3}).text = 'cell {'abcdefgh'[i // 3]}{'xyz'[i % 3]}'") for i in range(24)],
        "a line after a line in one box": [_edit("stores.pptx", f"t = p.slides[0].shapes[1].text_frame\nt.add_paragraph().text = 'The {w} store sold more'")
                                           for w in ("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth north south east west upper lower old new").split()],
        "one script that grows": [H.py(NEW_DECK + "".join(f"s = p.slides.add_slide(p.slide_layouts[5])\ns.shapes.title.text = 'Store {k} sold more'\n" for k in range(i + 1)) + "p.save('all.pptx')\nprint('saved')") for i in range(24)],
        "24 bars of one chart": [_edit("Q3.pptx", CHART + f"pt = pl.series[0].points[{i}]\npt.format.fill.solid()\npt.format.fill.fore_color.rgb = RGBColor({i * 10}, 80, 120)") for i in range(24)],
        "16 settings of one chart": [_edit("Q3.pptx", CHART + x) for x in SETTINGS],
        "16 settings, each looked at": [y for x in SETTINGS for y in (_edit("Q3.pptx", CHART + x), H.sh("python3 -c \"from pptx import Presentation;print(len(Presentation('Q3.pptx').slides))\""))],
    }[name]
    r = _go(room, steps, "Write these out one by one", "All are written.", loop, monkeypatch)
    assert r.ran == len(steps) and not r.told, (r.ran, r.told[:2])


WATCHED = {     # the same command each time, sent again every 45 seconds; what it answers
    "a build log that grows": ("sleep 0.1; sh count.sh; cat n.log", True),
    "an upload, another figure every third look": ("sleep 0.1; sh count.sh; echo uploaded $(( $(wc -l < n.log) / 3 * 5 ))%", True),
    "a file that is there at last": ("sleep 0.1; sh count.sh; [ $(wc -l < n.log) -ge 6 ] && echo export.csv || echo not yet", True),
    "the same answer every time": ("sleep 0.1; sh count.sh; echo still building", False),
    "the same answer, in another time": ("sleep 0.1; sh count.sh; echo 1 failed in 1.$(wc -l < n.log)s", False),
}


@pytest.mark.parametrize("name", WATCHED)
@pytest.mark.parametrize("loop", H.LOOPS)
def test_waiting_for_something_goes_on_while_its_answer_is_new(room, tmp_path, name, loop, monkeypatch):
    """Nine looks at an upload in six minutes, and its tools were off with the rest of the work undone."""
    command, goes_on = WATCHED[name]
    log = tmp_path / "elsewhere"                                 # not in the chat's folder: nothing there has changed
    log.mkdir()
    (log / "count.sh").write_text("echo compiled >> n.log\n")
    steps = [H.sh(f"cd '{log}'; {command}")] * (9 if "at last" in name else 20) + [H.sh(f"echo done {i} > done{i}.txt") for i in range(5)]
    r = _go(room, steps, "Wait until it is ready, then write the notes", "It is ready.", loop, monkeypatch)
    off = [t for _, t in r.told if "Tools are off now" in t]
    assert (r.ran == len(steps) and not off) if goes_on else (r.ran <= 9 and off), (r.ran, r.told)


def test_asking_how_far_a_running_command_is_never_counts(tmp_path):
    a, g = core.Agent(str(tmp_path), mode="auto"), {"edits0": 0}
    call = lambda name: [{"function": {"name": name, "arguments": '{"session_id": 1}'}}]  # noqa: E731
    for _ in range(90):
        a._track_progress(call("write_stdin"), ["still running"], g)
    assert not g.get("np") and not a._loop_tripped(g)
    for _ in range(7):
        a._track_progress(call("read_file"), ["the same page\n[meshpool] You have read this."], g)
    assert (g["np"], g["np_x"]) == (7, 6)
