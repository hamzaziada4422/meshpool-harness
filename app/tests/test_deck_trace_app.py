"""The trace at the end of a turn (meshpool_harness/deck_trace.py): it reads the finished .pptx, whoever made it, holds each
figure against the files of the chat, keeps the record with the chat's own files and says the honest count under the reply."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.util import Inches
from trace_fixture import APP, CSV, FACTS, HEAD, ROWS, book, deck_of, saved

sys.path.insert(0, str(APP))

from meshpool_harness import checks as CK  # noqa: E402
from meshpool_harness import figures_match as FM  # noqa: E402
from meshpool_harness import office_finish as OF  # noqa: E402

BAD = [["Revenue", "7.6", "8.8"], *ROWS[1:]]
CLEAN = "Checked the slide layout and text, and that the file opens cleanly. "          # what the line says before it counts the figures


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "1")
    monkeypatch.setenv("MH_OFFICE_GATE_RENDER", "0")
    monkeypatch.delenv("MH_CHECK_RUN", raising=False)
    (tmp_path / "home").mkdir()
    (tmp_path / "work").mkdir()
    yield tmp_path
    os.environ.pop("MH_CHECK_RUN", None)


def _hand(path, rows=ROWS, words="", head=HEAD, title="The year held up"):
    """A deck of one table, made with python-pptx and not with deck.py."""
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = title
    t = s.shapes.add_table(len(rows) + 1, len(head), Inches(1), Inches(1.6), Inches(8), Inches(2.5)).table
    for i, r in enumerate([head, *rows]):
        for j, v in enumerate(r):
            t.cell(i, j).text = v
    if words:
        s = prs.slides.add_slide(prs.slide_layouts[5])
        s.shapes.title.text = "What comes next"
        s.shapes.add_textbox(Inches(1), Inches(2), Inches(8), Inches(1)).text_frame.text = words
    prs.save(str(path))
    return path


def _turn(work, run, sent=("accounts.csv",), session=None, scope="", **more):
    """look, tell and close as the gate calls them: (report, the told text, the line under the reply)."""
    from meshpool_harness import deck_trace as DT
    CK.begin(run)
    since = time.time() - 60
    report = OF.review(work, since, render=False, sent=[str(work / n) for n in sent])
    DT.look(report, work, since, sent=[str(work / n) for n in sent], scope=scope, **more)
    told = DT.tell(report)
    DT.close(report, session or work.parent / f"session-{run}")
    return report, told, CK.summary(run)["line"]


def _old(path):
    """A file that was in the folder before the turn."""
    os.utime(path, (time.time() - 3600, time.time() - 3600))
    return path


def _csv(work, text=CSV, name="accounts.csv"):
    (work / name).write_text(text, encoding="utf-8")
    return _old(work / name)


def _wrongs(report):
    return [x["message"] for f in report["files"] for x in f["fails"] if x["rule"] == "figure:differs"]


# ------------------------------------------------------------------------------- what is wrong goes back
def test_a_wrong_figure_in_a_hand_made_deck_is_found(home):
    work = home / "work"
    _csv(work)
    _hand(work / "Year.pptx", BAD)
    report, told, line = _turn(work, "r1")
    wrong = _wrongs(report)
    assert len(wrong) == 1 and all(x in wrong[0] for x in ("lide 1", "8.8", "8.94", "accounts.csv")), report
    assert OF.fixable(report) and "8.94" in OF.fix_message(report)
    assert "All" not in line and "all good" not in " ".join(CK.footer("", CK.summary("r1")))


def test_a_right_hand_made_deck_raises_nothing(home):
    work = home / "work"
    _csv(work)
    _hand(work / "Year.pptx")
    report, told, line = _turn(work, "r2")
    assert not _wrongs(report) and told == "" and line == CLEAN + "8 figures traced."


def test_a_deck_of_the_script_is_judged_the_same(home, monkeypatch):
    work = home / "work"
    monkeypatch.chdir(work)
    saved(deck_of("swapped_rows", work, wrong=True), work / "Year.pptx")
    _old(work / "accounts.csv")
    report, _, _ = _turn(work, "r3")
    assert len(_wrongs(report)) == 2, report


# ------------------------------------------------------------------------------- the line under the reply
def test_some_are_not_traced(home):
    work = home / "work"
    _csv(work)
    _hand(work / "Year.pptx", words="The coast took 37% of all loads")
    report, told, line = _turn(work, "r4")
    assert "8 of 9 figures traced. Look at slide 2." in line and not _wrongs(report)
    assert "slide 2" in told and "37%" in told and "slide 1" not in told


def test_without_a_source_nothing_is_claimed(home):
    work = home / "work"
    _hand(work / "Year.pptx")
    report, _, line = _turn(work, "r5", sent=())
    assert not _wrongs(report) and "source" in line and not re.search(r"All \d+ figures|[1-9]\d* of \d+ figures", line), line
    assert "all good" not in " ".join(CK.footer("", CK.summary("r5")))


def test_a_file_that_cannot_be_read_is_named(home):
    work = home / "work"
    (work / "damaged.xlsx").write_bytes(b"PK\x03\x04 not a workbook")
    _old(work / "damaged.xlsx")
    _hand(work / "Year.pptx")
    report, _, line = _turn(work, "r6", sent=("damaged.xlsx",))
    assert not _wrongs(report) and "damaged.xlsx" in line and "All" not in line


def test_two_decks_are_counted_apart(home):
    work = home / "work"
    _csv(work)
    _hand(work / "Year.pptx")
    _hand(work / "Next.pptx", words="The coast took 37% of all loads")
    _, _, line = _turn(work, "r7")
    assert line == CLEAN + "Next.pptx: 8 of 9 figures traced. Look at slide 2. Year.pptx: 8 figures traced.", line


def test_two_chats_at_once_do_not_mix(home):
    lines, broke = {}, []

    def one(k):
        try:
            work = home / f"chat {k}"
            work.mkdir()
            _csv(work, CSV.replace("8.94", f"{k + 1}.94"))
            _hand(work / "Year.pptx", [["Revenue", "7.6", f"{k + 1}.9"], *ROWS[1:]])
            report, _, line = _turn(work, f"chat{k}", scope=f"c{k}")
            lines[k] = (line, _wrongs(report), len(list((home / f"session-chat{k}" / "figures").glob("*.json"))))
        except Exception as e:  # noqa: BLE001 - a thread's own failure is raised below
            broke.append(e)
    ts = [threading.Thread(target=one, args=(k,)) for k in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not broke, broke
    assert all(line == CLEAN + "8 figures traced." and not wrong and n == 1 for line, wrong, n in lines.values()), lines


# ------------------------------------------------------------------------------- who may accuse
def test_a_file_that_only_lies_in_the_folder_does_not_accuse(home):
    """Last year's accounts of another shop stand in the same folder: they are no source of this deck."""
    work = home / "work"
    _csv(work)
    _csv(work, "EUR m,2025,2026\nRevenue,3.10,3.30\nEBITDA,0.40,0.50\nNet debt,1.00,0.90\nCapital spending,0.10,0.20\n", "other shop.csv")
    _hand(work / "Year.pptx")
    report, told, line = _turn(work, "r8")
    assert not _wrongs(report) and line == CLEAN + "8 figures traced."


def test_a_lock_file_beside_the_workbook_is_no_source(home):
    work = home / "work"
    _csv(work)
    (work / "~$accounts.xlsx").write_bytes(b"\x05Owner")
    _hand(work / "Year.pptx")
    _, _, line = _turn(work, "r9")
    assert line == CLEAN + "8 figures traced." and "~$" not in line


# ------------------------------------------------------------------------------- the record
def test_the_record_stays_with_the_chat_and_opens_as_a_workbook(home):
    import openpyxl
    work = home / "work"
    _csv(work)
    _hand(work / "Year.pptx", words="The coast took 37% of all loads")
    before = sorted(x.name for x in work.iterdir())
    _turn(work, "r10", session=home / "session")
    assert sorted(x.name for x in work.iterdir()) == before
    kept = home / "session" / "figures"
    rows = json.loads((kept / "Year.json").read_text(encoding="utf-8"))
    said = json.dumps(rows, ensure_ascii=False)
    assert all(x in said for x in ("Revenue", "8.9", "accounts.csv", "8.94", "37%"))
    ws = openpyxl.load_workbook(kept / "Year.xlsx").active
    table = [[str(c or "") for c in r] for r in ws.iter_rows(values_only=True)]
    assert len(table[0]) >= 7 and len(table) == 1 + 9                     # slide, figure, value, state, source file, place, quoted words
    assert any("accounts.csv" in r and any("8.94" in c for c in r) for r in table[1:]), table[:3]


def test_a_path_with_spaces_and_arabic_letters(home):
    work = home / "ملفات العمل 2026"
    work.mkdir()
    _csv(work, name="حسابات السنة.csv")
    _hand(work / "عرض النتائج.pptx", BAD)
    report, _, _ = _turn(work, "r11", sent=("حسابات السنة.csv",), session=home / "session")
    assert len(_wrongs(report)) == 1 and "حسابات السنة.csv" in _wrongs(report)[0]
    assert (home / "session" / "figures" / "عرض النتائج.json").is_file()


# ------------------------------------------------------------------------------- figures_match and the words people read
THOUSANDS = [["EUR k", "2025", "2026"], ["Revenue", 7620, 8940], ["EBITDA", 1210, 1630], ["Net debt", 3080, 2790]]
SWAPPED = [["Revenue", "1,210", "1,630"], ["EBITDA", "7,620", "8,940"], ["Net debt", "3,080", "2,790"]]


def test_swapped_rows_are_not_called_a_match(home):
    """"Checked that the figures in the documents match the workbook" stood over a table whose two rows were swapped: every
    number of it stands somewhere in the workbook."""
    work = home / "work"
    book(work / "model.xlsx", THOUSANDS)
    _hand(work / "Year.pptx", SWAPPED, head=THOUSANDS[0])
    CK.begin("r12")
    FM.record([work / "model.xlsx"], [work / "Year.pptx"])
    assert "match the workbook" not in CK.summary("r12")["line"]


def test_swapped_rows_are_four_wrong_figures(home):
    work = home / "work"
    book(work / "model.xlsx", THOUSANDS)
    _hand(work / "Year.pptx", SWAPPED, head=THOUSANDS[0])
    report, _, line = _turn(work, "r13", sent=("model.xlsx",))
    assert len(_wrongs(report)) == 4 and "match the workbook" not in line


def _said_in_arabic(line):
    """What the page does with the line: chkSay of ui/app.js itself, run in node with the real strings."""
    node = shutil.which("node")
    if not node:
        pytest.skip("no node")
    ui = APP / "meshpool_harness" / "ui"
    en, ar = (json.loads((ui / "strings" / f"{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar"))
    page = (ui / "app.js").read_text(encoding="utf-8")
    code = "\n".join(re.search(rf"^const {n} = .*$", page, re.M)[0] for n in ("CHK_KEYS", "chkPart", "chkSay"))
    prog = (f"globalThis.window = globalThis; globalThis.document = {{documentElement: {{}}}}; window.MP_STRINGS = {json.dumps({'lang': 'ar', 'en': en, 'cur': ar})};\n" + (ui / "i18n.js").read_text(encoding="utf-8")
            + f"\n{code}\nprocess.stdout.write(chkSay({json.dumps(line)}));")
    out = subprocess.run([node, "-"], input=prog, capture_output=True, text=True, timeout=30, encoding="utf-8")
    assert out.returncode == 0, out.stderr[-800:]
    return out.stdout


def test_the_line_is_said_in_arabic_too(home):
    work = home / "work"
    _csv(work)
    _hand(work / "Year.pptx", words="The coast took 37% of all loads")
    _, _, some = _turn(work, "r14")
    _hand(work / "Year.pptx")
    _, _, every = _turn(work, "r15")
    for line in (some, every):
        assert "figures traced" in line
        assert not re.search(r"[A-Za-z]{3,}", re.sub(r"\S+\.pptx|PowerPoint", "", _said_in_arabic(line))), _said_in_arabic(line)


def test_every_sentence_on_the_count_is_said_in_arabic_too():
    """"model.xlsx has another figure than slides 2 and 3, where it is worked out or assumed" had no string, and came out half in English."""
    from meshpool_harness import checks
    base = {"source": True, "total": 7, "done": 7, "slides": [], "differ": [], "unread": []}
    for more in ({}, {"done": 5, "slides": [4]}, {"done": 4, "slides": [2, 3, 7]}, {"total": 1, "done": 1}, {"total": 1, "done": 0, "slides": [2]}, {"source": False}, {"source": False, "unread": [("a.pdf", "x")]},
                 {"differ": [([2], "", "b.xlsx")]}, {"differ": [([2, 3], "", "b.xlsx")]}, {"differ": [([2], "a.csv", "b.csv")]}, {"differ": [([2, 3, 4], "a.csv", "b.csv"), ([5], "", "b.csv")]}):
        line = checks._traced_said({**base, **more})
        said = _said_in_arabic(line)
        assert not re.search(r"[A-Za-z]{3,}", re.sub(r"\b[ab]\.(?:xlsx|csv)", "", said)), (line, said)


NAMES = {"en": ("Revenue", "EBITDA", "Net debt"), "ar": ("الإيرادات", "الربح التشغيلي", "صافي الدين"), "fr": ("Chiffre d'affaires", "Résultat d'exploitation", "Dette nette"), "de": ("Umsatz", "Betriebsergebnis", "Nettoverschuldung")}
TITLES = {"en": "Results of the year", "ar": "النتائج", "fr": "Les résultats de l'année", "de": "Ergebnisse im Überblick"}
THERE = " Their names are in another language there, so check that each stands in the right row."


def _two_languages(home, book, slide, order=(0, 1, 2), names=None):
    """(the rows of the record, the line) of a slide of three rows in one language beside a file in another."""
    work, values = home / "work", [("231.4", "247.7"), ("7.1", "8.9"), ("40.0", "35.0")]
    _csv(work, "EUR m,2025,2026\n" + "".join(f"{n},{a},{b}\n" for n, (a, b) in zip(NAMES[book], values)), "fin.csv")
    _hand(work / "Year.pptx", [[n, *values[i]] for n, i in zip(names or NAMES[slide], order)], head=["EUR m", "2025", "2026"], title=TITLES[slide])
    report, _, line = _turn(work, "tl", sent=("fin.csv",), session=home / "session")
    return report["files"][0]["figures"], line


@pytest.mark.parametrize("order", [(0, 1, 2), (0, 2, 1)], ids=["right", "two rows changed places"])
def test_names_in_another_script_are_found_and_not_proved(home, order):
    """An English workbook, an Arabic slide, operating profit and net debt in each other's place: "6 figures traced", and nothing had compared the names."""
    g, line = _two_languages(home, "en", "ar", order)
    assert line == CLEAN + "6 of 6 figures found in your files." + THERE and not g["fails"] and g["untraced"] == 0, (line, g["rows"])
    assert g["found"] == 6 and not re.search(r"[A-Za-z]{3,}", re.sub(r"\S+\.pptx|PowerPoint", "", _said_in_arabic(line))), _said_in_arabic(line)
    import openpyxl
    states = {c.value for c in openpyxl.load_workbook(home / "session" / "figures" / "Year.xlsx").active["E"][1:]}
    assert states == {"موجود، واسمه بلغة أخرى"}, states


@pytest.mark.parametrize("slide", ["de", "fr"])
@pytest.mark.parametrize("order", [(0, 1, 2), (0, 2, 1)], ids=["right", "two rows changed places"])
def test_names_in_another_language_are_found_and_not_proved(home, slide, order):
    g, line = _two_languages(home, "en", slide, order)
    assert "figures traced" not in line and f"{g['found']} of 6 figures found in your files.{THERE}" in line and g["found"] >= 4 and not g["fails"], (line, g["rows"])


def test_a_name_that_both_have_is_still_proved_in_another_language(home):
    names = (NAMES["ar"][0], "EBITDA", NAMES["ar"][2])
    g, line = _two_languages(home, "en", "ar", names=names)
    assert line == CLEAN + "2 of 6 figures traced. 4 more found in your files." + THERE and not g["fails"], (line, g["rows"])
    g, line = _two_languages(home, "en", "ar", (0, 2, 1), names)
    assert len(g["fails"]) == 2 and "4 of 6 figures found in your files." in line, (line, g["rows"])


@pytest.mark.parametrize("lang", ["en", "ar", "fr", "de"])
def test_names_in_the_same_language_are_traced_as_before(home, lang):
    g, line = _two_languages(home, lang, lang)
    assert line == CLEAN + "6 figures traced." and g["found"] == 0, (line, g["rows"])
    g, line = _two_languages(home, lang, lang, (0, 2, 1))
    assert len(g["fails"]) == 4 and "2 of 6 figures traced." in line, (line, g["rows"])


@pytest.mark.parametrize("had, said", [
    (dict(total=6, done=6, found=6), "6 of 6 figures found in your files." + THERE), (dict(total=9, done=7, found=7, slides=[2], open_slides=[2]), "7 of 9 figures found in your files." + THERE + " Look at slide 2."),
    (dict(total=9, done=9, found=5), "4 of 9 figures traced. 5 more found in your files." + THERE),
    (dict(total=9, done=9, found=1), "8 of 9 figures traced. 1 more found in your files. Its name is in another language there, so check that it stands in the right row.")])
def test_what_was_only_found_is_never_all_good(home, had, said):
    CK.begin("fo")
    CK.passed("office_structure", "Year.pptx opens cleanly", 1, "Year.pptx")
    CK.traced("Year.pptx", **had)
    short, full = CK.footer("Checked as someone opening this file: found nothing to fix.", CK.summary("fo"))
    assert said in full and "all good" not in short and "nothing to fix" not in full, (short, full)
    assert not re.search(r"[A-Za-z]{3,}|[{}]", re.sub(r"Year\.pptx|PowerPoint", "", _said_in_arabic(full))), _said_in_arabic(full)


def test_the_writer_is_told_the_same_count(tmp_path):
    """What save() prints: 6 figures found, and none of them traced."""
    from meshpool_harness import deck_trace
    mod = deck_trace.lib()
    (tmp_path / "fin.csv").write_text("EUR m,2025,2026\nRevenue,231.4,247.7\nEBITDA,7.1,8.9\nNet debt,40.0,35.0\n", encoding="utf-8")
    for slide, said in (("ar", "6 of 6 figures found in the files." + THERE), ("en", "6 figures traced.")):
        _hand(tmp_path / "Year.pptx", [[n, *v] for n, v in zip(NAMES[slide], (("231.4", "247.7"), ("7.1", "8.9"), ("40.0", "35.0")))], head=["EUR m", "2025", "2026"], title=TITLES[slide])
        got = mod._trace(Presentation(str(tmp_path / "Year.pptx")), [mod._Source("fin.csv", str(tmp_path / "fin.csv"))])
        assert mod._count_said(got, True) == [said], mod._count_said(got, True)


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_the_person_is_told_which_slides_hold_a_wrong_figure(home, lang):
    work = home / "work"
    _csv(work)
    _hand(work / "Year.pptx", BAD)
    report, _, _ = _turn(work, "r16")
    note = OF.answer_note(report, lang)
    assert "Year.pptx" in note and "1" in note and "figure:differs" not in note and bool(re.search("[\u0600-\u06ff]", note)) == (lang == "ar")


def test_look_never_raises(home):
    from meshpool_harness import deck_trace as DT
    (home / "work" / "Year.pptx").write_bytes(b"not a deck")
    DT.look({"files": [{"file": "Year.pptx", "fails": [], "unchecked": [], "error": ""}]}, home / "work", 0)
    DT.look({"files": [{"file": "gone.pptx", "fails": [], "unchecked": [], "error": ""}]}, home / "work", 0)
    DT.look({}, home / "work", 0)


# ------------------------------------------------------------------------------- whose word counts
LINE = "The coast took 37% of all loads"


def _figures(report, name="Year.pptx"):
    return next(f["figures"] for f in report["files"] if f["file"] == name)


@pytest.mark.parametrize("ask", ["Use EUR 8.8m for Revenue in 2026, the file is old.", "please take 8.8 as revenue for 2026", "Revenue 2026 is EUR 8.8m"])
def test_what_the_person_wrote_is_a_source_and_beats_the_file(home, ask):
    """37% stands only in the chat; and "use EUR 8.8m" is the person's own word against the file's 8.94. The line names both."""
    work = home / "work"
    _csv(work)
    _hand(work / "Year.pptx", BAD, words=LINE)
    report, told, line = _turn(work, "w1", words=f"Make the deck. The coast took 37% of all loads. {ask}")
    assert not _wrongs(report) and told == "" and "9 figures traced. Two sources differ on slide 1: the chat was used, not accounts.csv." in line, line


def test_what_the_app_uses_of_deck_py_is_there():
    """deck.py is loaded by its path and its own names are used. One that is gone only shows as "Not checked" under the reply."""
    from meshpool_harness import deck_trace as DT
    used = set(re.findall(r"\bmod\.(_[a-z][a-z_]*)", Path(DT.__file__).read_text(encoding="utf-8")))
    mod = DT.lib()
    assert len(used) > 5 and [n for n in sorted(used) if not hasattr(mod, n)] == []


def test_the_name_of_a_file_is_not_the_persons_word(home):
    """The coast's 37% stands only in the name of an attachment, and in what the app wrote for the model."""
    from meshpool_harness import deck_trace as DT
    words = "Make the deck.\n\nAttached files (in /tmp/x): the coast took 37% of all loads.txt\n\n\u200b[The user attached the coast took 37% of all loads]"
    assert DT.said_by_the_person(words) == "Make the deck."
    work = home / "work"
    _csv(work)
    _hand(work / "Year.pptx", words=LINE)
    _, told, line = _turn(work, "w1c", words=words)
    assert "37%" in told and "8 of 9 figures traced" in line


@pytest.mark.parametrize("ask", ["The 8.8 on slide 1 is odd", "EBITDA for 2026 is 8.8", "Use 8.8 for Revenue in 2025"])
def test_another_figure_in_the_chat_does_not_excuse_a_wrong_one(home, ask):
    work = home / "work"
    _csv(work)
    _hand(work / "Year.pptx", BAD)
    report, _, _ = _turn(work, "w1b", words=ask)
    assert len(_wrongs(report)) == 1


def test_the_chat_alone_never_says_that_a_figure_is_wrong(home):
    work = home / "work"
    _hand(work / "Year.pptx", BAD)
    report, _, line = _turn(work, "w2", sent=(), words="Revenue 2026 was EUR 8.94m. EBITDA 2026 was EUR 1.6m. Net debt 2026 was EUR 2.8m.")
    assert not _wrongs(report) and "Look at slide 1" in line, line


def test_a_web_page_is_a_source_but_never_accuses(home):
    work = home / "work"
    _hand(work / "Year.pptx", BAD, words=LINE)
    report, told, _ = _turn(work, "w3", sent=(), heard=[("https://example.com/loads", "The coast took 37% of all loads.\nRevenue 2026: 8.94")])
    assert not _wrongs(report) and "37%" not in told and "8.8" in told
    row = next(r for r in _figures(report)["rows"] if r["shown"] == "37%")
    assert row["state"] == "traced" and row["source"] == "https://example.com/loads"


def test_a_note_the_agent_wrote_itself_proves_nothing(home):
    """The model writes 37% into notes.md and the same 37% on the slide: it stands twice and comes from nowhere."""
    work = home / "work"
    _csv(work)
    _hand(work / "Year.pptx", words=LINE)
    (work / "notes.md").write_text(LINE + "\n", encoding="utf-8")
    _, told, line = _turn(work, "w4")
    assert "8 of 9 figures traced. Look at slide 2." in line and "37%" in told


def test_a_workbook_made_in_this_turn_may_accuse(home):
    work = home / "work"
    book(work / "model.xlsx", [HEAD, ["Revenue", 7.62, 8.94], ["EBITDA", 1.21, 1.63], ["Net debt", 3.08, 2.79], ["Capital spending", 0.41, 0.68]])
    _hand(work / "Year.pptx", BAD)
    report, _, _ = _turn(work, "w5", sent=())
    assert len(_wrongs(report)) == 1 and "model.xlsx" in _wrongs(report)[0]


def test_a_file_of_the_folder_accuses_only_when_the_deck_comes_from_it(home):
    work = home / "work"
    _csv(work)
    _hand(work / "Year.pptx", BAD)
    report, _, _ = _turn(work, "w6", sent=())
    assert len(_wrongs(report)) == 1                                     # seven other figures stand in it under their names
    (work / "accounts.csv").unlink()
    _csv(work, "EUR m,2025,2026\nRevenue,3.10,3.30\nEBITDA,0.45,0.50\n", "other shop.csv")
    report, _, line = _turn(work, "w7", sent=())
    assert not _wrongs(report) and "All" not in line


def test_the_newer_copy_of_a_file_is_the_one_that_counts(home):
    """The person sends model.xlsx, the turn corrects it in the folder, and the deck follows the corrected one."""
    work, sent = home / "work", home / "sent"
    sent.mkdir()
    was = [HEAD, ["Revenue", 7.62, 8.10], ["EBITDA", 1.21, 1.63], ["Net debt", 3.08, 2.79], ["Capital spending", 0.41, 0.68]]
    _old(book(sent / "model.xlsx", was))
    book(work / "model.xlsx", [was[0], ["Revenue", 7.62, 8.94], *was[2:]])
    _hand(work / "Year.pptx")
    report, _, line = _turn(work, "w8", sent=(str(sent / "model.xlsx"),))
    assert not _wrongs(report) and line == CLEAN + "8 figures traced." and "differ" not in line, line


def test_an_email_the_person_sent_is_read(home):
    work = home / "work"
    (work / "loads.eml").write_text("From: a@example.com\nTo: b@example.com\nSubject: Loads\nContent-Type: text/plain; charset=utf-8\n\n" + LINE + ".\n", encoding="utf-8")
    _old(work / "loads.eml")
    _csv(work)
    _hand(work / "Year.pptx", words=LINE)
    report, told, line = _turn(work, "w9", sent=("accounts.csv", "loads.eml"))
    assert told == "" and line == CLEAN + "9 figures traced.", (line, _figures(report)["why_unread"])


def test_a_picture_is_read_on_this_computer_and_never_accuses(home, monkeypatch):
    """No picture reader is installed where the tests run, so its text is given here. The real one is not tested by this."""
    from PIL import Image

    from meshpool_harness import ocr
    work = home / "work"
    Image.new("RGB", (80, 40), "white").save(work / "board.png")
    _old(work / "board.png")
    _csv(work)
    _hand(work / "Year.pptx", words=LINE)
    _, told, line = _turn(work, "w10", sent=("accounts.csv", "board.png"))
    assert "board.png could not be read" in line and "37%" in told
    monkeypatch.setattr(ocr, "available", lambda: True)
    monkeypatch.setattr(ocr, "describe", lambda *a, **k: LINE + "\nRevenue 2026: 9.94")
    report, told, line = _turn(work, "w11", sent=("accounts.csv", "board.png"))
    assert not _wrongs(report) and told == "" and line == CLEAN + "9 figures traced." and "could not be read" not in line, line
    row = next(r for r in _figures(report)["rows"] if r["shown"] == "37%")
    assert row["source"] == "board.png" and "picture" in row["place"]


# ------------------------------------------------------------------------------- what was there before this turn
def test_what_stood_in_the_persons_deck_is_counted_and_not_sent_back(home):
    work = home / "work"
    _csv(work)
    before = _hand(home / "before.pptx", BAD, words=LINE).read_bytes()
    _hand(work / "Year.pptx", BAD, words=LINE + " and the north 12%")
    report, told, line = _turn(work, "b1", was=lambda p: before if Path(p).name == "Year.pptx" else None, there=("Year.pptx",))
    assert not _wrongs(report), "8.8 was the person's own"
    assert "12%" in told and "37%" not in told and "7 of 10 figures traced. Look at slides 1 and 2." in line, (told, line)


def test_a_wrong_figure_put_into_the_persons_deck_is_sent_back(home):
    work = home / "work"
    _csv(work)
    before = _hand(home / "before.pptx").read_bytes()
    _hand(work / "Year.pptx", BAD)
    report, _, _ = _turn(work, "b2", was=lambda p: before, there=("Year.pptx",))
    assert len(_wrongs(report)) == 1


def test_a_follow_up_does_not_ask_the_same_again(home):
    work = home / "work"
    _csv(work)
    _hand(work / "Year.pptx", words=LINE)
    _, first, _ = _turn(work, "b3", session=home / "session", kept=home / "session")
    _hand(work / "Year.pptx", words=LINE + " and the north 12%")
    _, second, line = _turn(work, "b4", session=home / "session", kept=home / "session")
    assert "37%" in first and "37%" not in second and "12%" in second and "8 of 10 figures traced" in line


# ------------------------------------------------------------------------------- the line, further
def test_two_sources_that_differ_are_named(home):
    work = home / "work"
    _csv(work)
    _csv(work, CSV.replace("8.94", "9.40"), "board.csv")
    _hand(work / "Year.pptx")
    report, _, line = _turn(work, "l1", sent=("accounts.csv", "board.csv"))
    assert not _wrongs(report) and "Two sources differ on slide 1: accounts.csv was used, not board.csv." in line, line
    assert "all good" not in CK.footer("", CK.summary("l1"))[0]


def test_a_deck_without_figures_has_no_line(home):
    work = home / "work"
    _csv(work)
    prs = Presentation()
    prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = "What comes next"
    prs.save(str(work / "Year.pptx"))
    _, told, line = _turn(work, "l2")
    assert told == "" and "traced" not in line and "source" not in line


def test_a_look_that_breaks_is_said_and_claims_nothing(home, monkeypatch):
    from meshpool_harness import deck_trace as DT
    work = home / "work"
    _csv(work)
    _hand(work / "Year.pptx", words="A page only this test has 41%")

    def broken(*a, **k):
        raise RuntimeError("broken on purpose")
    monkeypatch.setattr(DT.lib(), "_trace", broken)
    _, _, line = _turn(work, "l3")
    assert "Not checked" in line and "where the figures come from" in line and "figures traced" not in line
    assert "all good" not in CK.footer("", CK.summary("l3"))[0]


def test_stop_goes_through(home, monkeypatch):
    from meshpool_harness import deck_trace as DT
    from meshpool_harness.agent.core import Interrupted
    work = home / "work"
    _csv(work)
    _hand(work / "Year.pptx", words="Another page only this test has 42%")

    def stopped(*a, **k):
        raise Interrupted()
    monkeypatch.setattr(DT.lib(), "_trace", stopped)
    with pytest.raises(Interrupted):
        _turn(work, "l4")


def test_the_last_count_of_a_deck_is_the_one_that_stands(home):
    CK.begin("l5")
    CK.traced("Year.pptx", 9, 8, [2], [2], lines=["Slide 2: the figure 37% was not found in a source"])
    CK.traced("Year.pptx", 9, 9)
    sm = CK.summary("l5")
    assert sm["line"] == "9 figures traced." and "8 of 9" not in sm["line"] and not sm["details"]


LINES = [(dict(total=43, done=43), "43 figures traced.", True),
         (dict(total=43, done=41, slides=[4, 7], open_slides=[4, 7]), "41 of 43 figures traced. Look at slides 4 and 7.", False),
         (dict(total=43, done=30, slides=[2, 3, 4, 5, 9, 12], open_slides=[2]), "30 of 43 figures traced. Look at slides 2-5, 9 and 12.", False),
         (dict(total=1, done=1), "The one figure is traced.", True),
         (dict(total=1, done=0, slides=[2], open_slides=[2]), "The one figure is not traced. Look at slide 2.", False),
         (dict(total=43, done=0, slides=[4], open_slides=[4]), "0 of 43 figures traced. Look at slide 4.", False),
         (dict(total=43, done=0, source=False), "The figures were not traced: there was no source to compare them with.", False),
         (dict(total=43, done=0, source=False, unread=["a.xlsx"]), "The figures were not traced. a.xlsx could not be read.", False),
         (dict(total=43, done=43, unread=[f"{k}.xlsx" for k in "abcdef"]), "a.xlsx could not be read. b.xlsx could not be read. c.xlsx could not be read. 3 more files could not be read.", False),
         (dict(total=43, done=41, slides=[4], open_slides=[4], left_out=["a.xlsx"]), "41 of 43 figures traced. Look at slide 4. a.xlsx was left out, because it takes too long.", False),
         (dict(total=43, done=43, unread=["a.xlsx"], left_out=[f"{k}.xlsx" for k in "bcdef"]), "a.xlsx could not be read. b.xlsx was left out, because it takes too long. c.xlsx was left out, because it takes too long. d.xlsx was left out, because it takes too long. 2 more files were left out, because it takes too long.", False),
         (dict(total=43, done=0, source=False, left_out=["a.xlsx"]), "The figures were not traced. a.xlsx was left out, because it takes too long.", False),
         (dict(total=43, done=43, partly=["a.pdf"]), "43 figures traced. a.pdf could only be read in part.", False),
         (dict(total=43, done=43, differ=[([2], "a.md", "b.md")]), "Two sources differ on slide 2: a.md was used, not b.md.", False)]


@pytest.mark.parametrize("look", ["", "Checked as someone opening this file: found nothing to fix."])
@pytest.mark.parametrize("n", range(len(LINES)))
def test_the_line_and_the_footer_in_both_languages(home, n, look):
    had, said, clean = LINES[n]
    CK.begin(f"m{n}")
    CK.passed("office_structure", "Year.pptx opens cleanly", 1, "Year.pptx")
    CK.traced("Year.pptx", **had)
    short, full = CK.footer(look, CK.summary(f"m{n}"))
    assert said in full and full.count("traced") == 1, full
    assert ("all good" in short) == clean and (clean or "nothing to fix" not in full), (short, full)
    for text in (short, full):
        arabic = _said_in_arabic(text)
        assert not re.search(r"[A-Za-z]{3,}|[{}]", re.sub(r"\b[a-f]\.\w+|Year\.pptx|PowerPoint", "", arabic)), arabic


# ------------------------------------------------------------------------------- the record, further
def test_words_that_look_like_a_formula_stay_words_in_the_record(home):
    import openpyxl
    work = home / "work"
    _csv(work, CSV + '"=HYPERLINK(""http://example.com"",""x"")",0.5,0.9\n')
    _hand(work / "Year.pptx", [*ROWS, ['=HYPERLINK("http://example.com","x")', "0.5", "0.9"]])
    _turn(work, "k1", session=home / "session")
    ws = openpyxl.load_workbook(home / "session" / "figures" / "Year.xlsx").active
    cells = [c for r in ws.iter_rows() for c in r]
    assert any("HYPERLINK" in str(c.value) for c in cells) and not any(c.data_type == "f" for c in cells)


def test_two_decks_of_one_name_keep_two_records(home):
    work = home / "work"
    _csv(work)
    for d in ("north", "south"):
        (work / d).mkdir()
        _hand(work / d / "Year.pptx", BAD if d == "south" else ROWS)
    _, _, line = _turn(work, "k2", session=home / "session")
    assert sorted(x.name for x in (home / "session" / "figures").glob("*.json")) == ["north - Year.json", "south - Year.json"]
    assert "north/Year.pptx: 8 figures traced." in line and "south/Year.pptx: 7 of 8 figures traced." in line, line


def test_an_arabic_deck_has_an_arabic_record(home):
    import openpyxl
    work = home / "work"
    _csv(work, "مليون يورو,2025,2026\nالإيرادات,7.62,8.94\nصافي الدين,3.08,2.79\n")
    _hand(work / "Year.pptx", [["الإيرادات", "7.6", "8.9"], ["صافي الدين", "3.1", "2.8"]], head=["مليون يورو", "2025", "2026"])
    _, _, line = _turn(work, "k3", session=home / "session")
    ws = openpyxl.load_workbook(home / "session" / "figures" / "Year.xlsx").active
    assert ws.sheet_view.rightToLeft and ws["A1"].value == "الشريحة" and line == CLEAN + "4 figures traced.", line


def test_the_deck_that_was_to_be_changed_does_not_accuse(home):
    """Last year's deck is sent to be brought up to date: its old figures are what was to change."""
    work, sent = home / "work", home / "sent"
    sent.mkdir()
    _old(_hand(sent / "Year.pptx", [["Revenue", "6.9", "7.7"], ["EBITDA", "1.0", "1.1"], ["Net debt", "3.4", "3.3"], ["Capital spending", "0.3", "0.5"]]))
    _csv(work)
    _hand(work / "Year.pptx")
    report, _, line = _turn(work, "d1", sent=("accounts.csv", str(sent / "Year.pptx")))
    assert not _wrongs(report) and line == CLEAN + "8 figures traced.", (_wrongs(report), line)


OTHER_PLACES = {"years swapped": [["Revenue", "8,940", "7,620"], ["EBITDA", "1,630", "1,210"], ["Net debt", "2,790", "3,080"]],
                "one name on another row": [["EBITDA", "7,620", "8,940"], ["Net debt", "3,080", "2,790"]],
                "one figure copied down": [["Revenue", "7,620", "8,940"], ["EBITDA", "1,210", "8,940"], ["Net debt", "3,080", "2,790"]]}


@pytest.mark.parametrize("name", OTHER_PLACES)
def test_figures_in_other_places_are_no_match_and_are_wrong(home, name):
    work = home / "work"
    book(work / "model.xlsx", THOUSANDS)
    _hand(work / "Year.pptx", OTHER_PLACES[name], head=THOUSANDS[0])
    CK.begin("p1")
    FM.record([work / "model.xlsx"], [work / "Year.pptx"])
    assert "match the workbook" not in CK.summary("p1")["line"]
    report, told, line = _turn(work, "p2", sent=("model.xlsx",))
    assert "All" not in line and (_wrongs(report) or "8,940" in told and name == "one name on another row"), (told, line)          # two figures of one year: asked about


def test_a_right_deck_and_a_right_memo_are_both_said(home):
    """The memo keeps the check it had; the deck has its count."""
    work = home / "work"
    book(work / "model.xlsx", THOUSANDS)
    (work / "memo.md").write_text("Revenue rose from 7,620 to 8,940.\n", encoding="utf-8")
    _hand(work / "Year.pptx", [["Revenue", "7,620", "8,940"], ["EBITDA", "1,210", "1,630"]], head=THOUSANDS[0])
    CK.begin("p3")
    FM.record([work / "model.xlsx"], [work / "memo.md", work / "Year.pptx"])
    assert "match the workbook" in CK.summary("p3")["line"]
    report, _, line = _turn(work, "p4", sent=("model.xlsx",))
    assert not _wrongs(report) and line == CLEAN + "4 figures traced."


def _report(*values):
    return {"files": [{"file": "Year.pptx", "tool": "check_deck", "unchecked": [], "error": "", "fails": [
        {"rule": "figure:differs", "message": f"Slide {n} has {has} for Revenue, 2026; a.csv, line 2 has 8.94", "scope": "content", "n": 1,
         "differs": {"slide": n, "shown": has, "name": "Revenue, 2026", "file": "a.csv", "has": "8.94", "place": "line 2"}} for n, has in values]}]}


JUDGES = re.compile(r"(?i)wrong|error|mistake|correct|before you send|خطأ|خاطئ|صحّح|غلط")


@pytest.mark.parametrize("values, en, ar", [
    ([(3, "8.8")], ["In Year.pptx, slide 3 has 8.8 for Revenue, 2026; a.csv, line 2 has 8.94. If both are meant to be the same figure, one of them needs changing."],
     ["في «Year.pptx»: في الشريحة 3 القيمة 8.8 (Revenue, 2026)، وفي a.csv، line 2 القيمة 8.94. إذا كان المقصود بالقيمتين الرقم نفسه، فيجب تغيير إحداهما."]),
    ([(2, "8.8"), (4, "8.7")], ["slide 2 has 8.8", ". Slide 4 has 8.7", "Where both values are meant to be the same figure, one of them needs changing."], ["الشريحة 2", "الشريحة 4", "حيثما كان المقصود بالقيمتين الرقم نفسه"]),
    ([(1, "8.8"), (2, "8.7"), (3, "8.6"), (5, "8.5")], ["slide 1 has 8.8", "Slide 3 has 8.6", "One more figure has another value elsewhere."], ["الشريحة 1", "رقم آخر"]),
    ([(n, "8.8") for n in range(1, 9)], ["slide 1 has 8.8", "5 more figures"], ["الشريحة 1", "(5)"]),
])
def test_the_note_says_which_slide_has_which_value_and_what_the_file_has(home, values, en, ar):
    """No word on who is right: a figure may differ on purpose."""
    for lang, want in (("en", en), ("ar", ar)):
        note = OF.answer_note(_report(*values), lang)
        assert all(x in note for x in want) and not JUDGES.search(note) and "\u2014" not in note, note


# ------------------------------------------------------------------------------- the first review
@pytest.mark.parametrize("linked", [False, True])
def test_a_workbook_changed_in_this_turn_accuses_in_a_linked_folder_too(home, linked):
    """The folder was opened through a link, so nothing in it counted as lying in the folder, and the new workbook as an old copy."""
    work = home / "work"
    book(work / "accounts.xlsx", [["EUR m", "2025", "2026"], ["Revenue", 7.6, 8.9], ["EBITDA", 1.2, 1.6]])
    _hand(work / "Year.pptx", [["Revenue", "7.6", "8.8"], ["EBITDA", "1.2", "1.6"]])
    seen = work
    if linked:
        seen = home / "shortcut"
        seen.symlink_to(work, target_is_directory=True)
    report, _, _ = _turn(seen, f"ln{linked}", sent=("accounts.xlsx",))
    wrong = _wrongs(report)
    assert len(wrong) == 1 and "8.8" in wrong[0] and "8.9" in wrong[0], report


def test_a_number_of_the_persons_message_is_never_to_be_taken_out(home):
    """The person dictated it. The writer was told that it has no source and to take it out."""
    work = home / "work"
    _csv(work)
    _hand(work / "Year.pptx", words="The Aldebrook team handled 4,350 parcels, and the coast took 37% of all loads")
    _, told, _ = _turn(work, "own", words="Make a deck from accounts.csv. 4350 was the count at the depot.")
    gone, _, kept = told.partition("are in the person's message, so keep them")
    assert "37%" in gone and "4,350" not in gone and "4,350" in kept and "37%" not in kept, told
    assert "accounts.csv, the person's message" in gone, told
    from meshpool_harness import deck_trace as DT
    assert DT._stands_in("EUR 4,350", "we had 4350 of them") and not DT._stands_in("4,350", "14350 or 4350.5") and not DT._stands_in("some", "4350")


def test_the_older_question_leaves_out_what_the_trace_found(home):
    """A share worked out in the deck from the person's own file was put to them as "not in your files" under a deck that traced it."""
    from meshpool_harness.agent import honesty as H
    work = home / "work"
    _csv(work, "EUR m,2024,2025\nRevenue,200.0,248.0\nProfit,30.0,37.2\n")
    deck = _hand(work / "Year.pptx", rows=[["Revenue", "200.0", "248.0"], ["Profit", "30.0", "37.2"], ["Profit margin", "15.0%", "15.0%"]], head=["EUR m", "2024", "2025"])

    def nothing_is_there(system, user):
        ids = re.findall(r"^\[(\d+)\]", user, re.M)
        return json.dumps({"items": [{"id": int(i), "status": "unsupported"} for i in ids]})
    assert "not in your files" in H.verify_turn(work, [deck], [], "Done.", nothing_is_there)["line"]
    _turn(work, "r41")
    assert H.verify_turn(work, [deck], [], "Done.", nothing_is_there)["line"] == ""


def test_figures_that_were_found_are_no_source_of_their_own(home, monkeypatch):
    """Beside a turn without any source the older check asks no model. The figures the trace had found made it ask one."""
    from meshpool_harness import deck_trace as DT
    from meshpool_harness.agent import honesty as H
    work = home / "work"
    work.mkdir(exist_ok=True)
    deck = _hand(work / "Year.pptx", rows=[["Revenue", "200.0", "248.0"]], head=["EUR m", "2024", "2025"])
    monkeypatch.setattr(DT, "traced_figures", lambda d: ["200.0"])
    asked = []
    got = H.verify_turn(work, [deck], [], "Done.", lambda *a: asked.append(a) or "{}")
    assert not asked and got["result"]["status"] == "no_sources" and got["line"] == "", (asked, got)


def test_the_traced_figures_are_those_of_the_record_and_of_this_very_file(home):
    """honesty.py takes them for figures that are known to have a source: the ones that were traced, and none once the deck is another one."""
    from meshpool_harness import deck_trace as DT
    work = home / "work"
    (work / "accounts.csv").write_text(CSV, encoding="utf-8")
    deck = _hand(work / "Year.pptx", BAD)
    assert DT.traced_figures(deck) == []                          # nobody has looked yet
    since = time.time() - 60
    CK.begin("tf")
    report = OF.review(work, since, render=False, sent=[str(work / "accounts.csv")])
    DT.look(report, work, since, sent=[str(work / "accounts.csv")], scope="")
    got = DT.traced_figures(deck)
    assert got and "8.8" not in got and "7.6" in got, got         # the source has 8.94
    _hand(deck, BAD, words="Revenue was 99.9 in 2025")
    assert DT.traced_figures(deck) == []


# ------------------------------------------------------------------------------- what the cross review of 1 January found
def _orders(work, n, broken=True):
    """An export of orders; in the 21st row somebody typed an inch mark that opens a quotation nobody closes."""
    rows = [f"{10000 + i},{1 + i % 28:02}/{1 + i % 12:02}/2025,{chr(34) + 'steel pipe 12 inch' if broken and i == 20 else f'pipe {10 + i % 80} cm'},{i * 1.37 % 900:.2f}" for i in range(n)]
    return _csv(work, "Order,Date,Item,Amount\n" + "\n".join(rows), "orders.csv")


@pytest.mark.parametrize("sent", [("accounts.csv",), ("accounts.csv", "orders.csv")])
def test_a_quotation_mark_that_nobody_closed_holds_up_nothing(home, sent):
    """0.17 MB took 101 seconds, in one pattern that no Stop and no limit could reach."""
    work = home / "work"
    _csv(work)
    _orders(work, 5000)
    _hand(work / "Year.pptx", words="The coast took 37% of all loads")
    began = time.process_time()
    _, told, line = _turn(work, f"cq{len(sent)}", sent=sent)
    assert time.process_time() - began < 12 and "8 of 9 figures traced." in line, line
    assert ("orders.csv could only be read in part" in line) == (len(sent) > 1) and "could not be read" not in line, line


def test_a_part_that_was_not_read_is_said_and_proves_nothing(home):
    from meshpool_harness import deck_trace as DT
    work = home / "work"
    mod = DT.lib()
    facts, why, sure = mod._facts(mod._Source("orders.csv", str(_orders(work, 2000)), None, True, "file"))
    assert len(facts) >= 20 and not sure and "was not read" in why and "quotation mark" in why, (len(facts), why)
    facts, why, sure = mod._facts(mod._Source("orders.csv", str(_orders(work, 2000, broken=False)), None, True, "file"))
    assert len(facts) >= 2000 and sure and not why


@pytest.mark.parametrize("letters", ["1234567890", " ", ",", "a", "1 ", "1,", "1 234 ", "(", "$", "a. ", "\n"])
def test_no_reader_takes_time_by_the_square_of_a_cells_length(letters):
    from meshpool_harness import deck_trace as DT
    mod, text = DT.lib(), "x" + letters * (200_000 // len(letters)) + "1"
    began = time.process_time()
    for read in (mod._cell_of, lambda t: mod._cell_of(t[:32_000]), mod._heading, mod._amounts_in, lambda t: mod._csv_facts(f'Call,Notes\nA,"{t}"\n', False), lambda t: mod._prose(t[:60_000]), DT.said_by_the_person):
        read(text)
    assert time.process_time() - began < 12


def test_stop_and_the_limit_hold_inside_one_long_line(home, monkeypatch):
    """Both were only asked between two rows or lines."""
    from meshpool_harness import deck_trace as DT
    from meshpool_harness.agent.core import Interrupted
    work = home / "work"
    _csv(work)
    _csv(work, "revenue rose by EUR 3.4m in 2025, " * 60_000, "export.txt")          # 2 MB without a line break: some 20 seconds
    _hand(work / "Year.pptx", words="The coast took 37% of all loads")
    monkeypatch.setattr(DT, "LYING_S", 1.0)
    began = time.monotonic()
    _, told, _ = _turn(work, "cl1")
    assert time.monotonic() - began < 15 and "1 other file in the folder was not read." in told
    DT._DONE.clear()
    began = time.monotonic()
    with pytest.raises(Interrupted):
        _turn(work, "cl2", sent=("accounts.csv", "export.txt"), stopped=lambda: time.monotonic() - began > 2)
    assert time.monotonic() - began < 6
    for t in threading.enumerate():                              # and the work itself ends, soon after
        if t.name == "deck-trace":
            t.join(3)
            assert not t.is_alive()


def _dated(work, dates, form="dd/mm/yyyy", sheet="Summary", title=()):
    """A workbook whose columns are headed with real dates."""
    import datetime

    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet
    for row in title:
        ws.append([row])
    ws.append(["EUR m", *(datetime.datetime.strptime(d, "%d/%m/%Y") for d in dates)])
    for c in ws[ws.max_row][1:]:
        c.number_format = form
    for n, name in enumerate(("Revenue", "EBITDA")):
        ws.append([name, *(round(231.4 + 16.3 * i - 200 * n, 1) for i in range(len(dates)))])
    wb.save(work / "fin.xlsx")
    return _old(work / "fin.xlsx")


DATED = [["Revenue", "231.4", "247.7"], ["EBITDA", "31.4", "47.7"]]


@pytest.mark.parametrize("dates", [("31/12/2025", "31/12/2026"), ("31/03/2025", "31/03/2026")])
@pytest.mark.parametrize("form", ["dd/mm/yyyy", "d-mmm-yy", "csv"])
def test_year_ends_over_the_columns_are_years(home, dates, form):
    work = home / "work"
    if form == "csv":
        _csv(work, f"EUR m,{','.join(dates)}\nRevenue,231.4,247.7\nEBITDA,31.4,47.7\n", "fin.csv")
    else:
        _dated(work, dates, form)
    _hand(work / "Year.pptx", DATED, head=["EUR m", "2025", "2026"])
    report, _, line = _turn(work, "ye", sent=("fin.csv" if form == "csv" else "fin.xlsx",))
    assert line.endswith("4 figures traced.") and not _wrongs(report), report
    _hand(work / "Year.pptx", [["Revenue", "247.7", "231.4"], *DATED[1:]], head=["EUR m", "2025", "2026"])
    report, _, _ = _turn(work, "ye2", sent=("fin.csv" if form == "csv" else "fin.xlsx",))
    assert report["files"][0]["figures"]["traced"] == 2 and len(_wrongs(report)) == 2, report


@pytest.mark.parametrize("dates, form, title, head", [
    (("31/12/2025", "31/12/2026"), "dd/mm/yyyy", (), ["EUR m", "December 2025", "December 2026"]),          # the month is not the year
    (("31/12/2025", "31/12/2026"), "dd/mm/yyyy", (), ["EUR m", "Q4 2025", "Q4 2026"]),
    (("30/11/2025", "31/12/2025"), "dd/mm/yyyy", (), ["EUR m", "2024", "2025"]),                            # months, one after the other
    (("31/12/2025", "31/12/2026"), "mmm-yy", (), ["EUR m", "2025", "2026"]),                                # a reader sees Dec-25
    (("15/12/2025", "15/12/2026"), "dd/mm/yyyy", (), ["EUR m", "2025", "2026"]),                            # no end of anything
    (("31/12/2025", "31/12/2026"), "dd/mm/yyyy", ("December only",), ["EUR m", "2025", "2026"]),
    (("31/12/2025", "31/12/2026"), "dd/mm/yyyy", ("Three months ended",), ["EUR m", "2025", "2026"])])
def test_dates_that_are_no_year_ends_stay_what_they_are(home, dates, form, title, head):
    work = home / "work"
    _dated(work, dates, form, title=title)
    _hand(work / "Year.pptx", DATED, head=head)
    report, _, _ = _turn(work, "yn", sent=("fin.xlsx",))
    assert report["files"][0]["figures"]["traced"] == 0 and not _wrongs(report), report["files"][0]["figures"]["rows"]


PARTS = [("H2 2025", "H2 2026"), ("2025 H1", "2026 H1"), ("2H25", "2H26"), ("S2 2025", "S2 2026"), ("HJ2 2025", "HJ2 2026"), ("2. HJ 2025", "2. HJ 2026"), ("9M 2025", "9M 2026"), ("YTD 2025", "YTD 2026"), ("LTM 2025", "LTM 2026"),
         ("Q4 2025", "Q4 2026"), ("T4 2025", "T4 2026"), ("Second half 2025", "Second half 2026"), ("2. Halbjahr 2025", "2. Halbjahr 2026"), ("Deuxième semestre 2025", "Deuxième semestre 2026"),
         ("Segundo semestre 2025", "Segundo semestre 2026"), ("Nueve meses 2025", "Nueve meses 2026"), ("النصف الثاني 2025", "النصف الثاني 2026"), ("الربع الرابع 2025", "الربع الرابع 2026")]


@pytest.mark.parametrize("head", PARTS, ids=lambda h: h[1])
@pytest.mark.parametrize("dated", [True, False], ids=["dates", "years"])
def test_a_figure_of_the_year_is_not_traced_under_a_part_of_the_year(home, dated, head):
    """A workbook headed 31/12/2025 and 31/12/2026, or 2025 and 2026, and a slide headed "H2 2025 | H2 2026" with its figures: 4 of 4 were traced."""
    work = home / "work"
    _dated(work, ("31/12/2025", "31/12/2026"), "dd/mm/yyyy") if dated else _csv(work, "EUR m,2025,2026\nRevenue,231.4,247.7\nEBITDA,31.4,47.7\n", "fin.csv")
    _hand(work / "Part.pptx", DATED, head=["EUR m", *head])
    sent = ("fin.xlsx" if dated else "fin.csv",)
    report, _, _ = _turn(work, "pa", sent=sent)
    assert report["files"][0]["figures"]["traced"] == 0 and not _wrongs(report), report["files"][0]["figures"]["rows"]
    _hand(work / "Part.pptx", [["Revenue", "131.4", "147.7"], ["EBITDA", "31.4", "47.7"]], head=["EUR m", *head])           # its own value for that part is no fault either
    report, _, _ = _turn(work, "pa2", sent=sent)
    assert report["files"][0]["figures"]["traced"] == 0 and not _wrongs(report), report["files"][0]["figures"]["rows"]


@pytest.mark.parametrize("title, right", [("H2 results", False), ("Second half in figures", False), ("Ergebnis im 2. Halbjahr", False), ("First nine months", False), ("Les neuf premiers mois", False), ("النصف الثاني من العام", False),
                                         ("Q4 closed a record year", True), ("Results", True), ("Three quarters of sales come from the coast", True), ("Payback within three months", True), ("نصف الإيرادات من الساحل", True), ("Sales so far", True)])
def test_a_title_that_names_a_part_of_the_year_counts_as_a_heading(home, title, right):
    work = home / "work"
    _csv(work, "EUR m,2025,2026\nRevenue,231.4,247.7\nEBITDA,31.4,47.7\n", "fin.csv")
    _hand(work / "Part.pptx", DATED, title=title, head=["EUR m", "2025", "2026"])
    report, _, _ = _turn(work, "pt", sent=("fin.csv",))
    assert report["files"][0]["figures"]["traced"] == 4 * right and not _wrongs(report), report["files"][0]["figures"]["rows"]


@pytest.mark.parametrize("words, right", [
    ("Revenue in S2 2026 was EUR 247.7m", False), ("LTM revenue 2026 was EUR 247.7m", False), ("Half-year revenue 2026: EUR 247.7m", False), ("Revenue 2026 year to date: EUR 247.7m", False),
    ("Revenue in 2026: EUR 247.7m", True), ("H2 lifted revenue to EUR 247.7m in 2026", True), ("H2 was weak. Revenue 2026: EUR 247.7m", True)])
def test_a_sentence_that_names_a_part_of_the_year(home, words, right):
    work = home / "work"
    _csv(work, "EUR m,2025,2026\nRevenue,231.4,247.7\nEBITDA,31.4,47.7\n", "fin.csv")
    _hand(work / "Part.pptx", DATED, words=words, head=["EUR m", "2025", "2026"])
    report, _, _ = _turn(work, "pw", sent=("fin.csv",))
    said = [r["state"] for r in report["files"][0]["figures"]["rows"] if "table" not in r["where"]]
    assert said == (["traced"] if right else ["untraced"]) and not _wrongs(report), report["files"][0]["figures"]["rows"]


@pytest.mark.parametrize("name, text, traced", [
    ("fin.csv", "EUR m,H2 2025,H2 2026\n", 4), ("fin.csv", "EUR m,S2 2025,S2 2026\n", 4), ("fin.csv", "Second half\nEUR m,2025,2026\n", 4), ("fin.csv", "H2 results\nEUR m,2025,2026\n", 4),
    ("fin_H2.csv", "EUR m,2025,2026\n", 4), ("fin.csv", "EUR m,S1 2025,S1 2026\n", 0), ("fin.csv", "H1 results\nEUR m,2025,2026\n", 0)])
def test_the_half_year_is_traced_to_a_source_of_that_half(home, name, text, traced):
    work = home / "work"
    _csv(work, text + "Revenue,231.4,247.7\nEBITDA,31.4,47.7\n", name)
    _hand(work / "Part.pptx", DATED, head=["EUR m", "H2 2025", "H2 2026"])
    report, _, _ = _turn(work, "ph", sent=(name,))
    assert report["files"][0]["figures"]["traced"] == traced and not _wrongs(report), report["files"][0]["figures"]["rows"]


def _shops(path):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Shop", "Sales 2025", "Sales 2026"])
    for i in range(1, 901):
        ws.append([f"Shop {i}", 1000 + i * 7, 1100 + i * 7])
    wb.save(path)
    return path


SHOPS = [[f"Shop {i}", f"{1000 + i * 7:,}", f"{1100 + i * 7:,}"] for i in (3, 150, 500, 880)]


@pytest.fixture(scope="module")
def other_books(tmp_path_factory):
    """{".ods", ".xls"}: the workbook of 900 shops as LibreOffice writes it."""
    from meshpool_harness import lo_session, office_runtime
    exe, folder = office_runtime.find_soffice(), tmp_path_factory.mktemp("books")
    if not exe:
        pytest.skip("no LibreOffice")
    made = {x: lo_session.convert(exe, str(_shops(folder / "shops.xlsx")), x, str(folder)) for x in ("ods", "xls")}
    if not all(made.values()):
        pytest.skip("no LibreOffice session")
    return made


@pytest.mark.parametrize("kind", ["ods", "xls"])
def test_an_open_document_or_old_workbook_is_read_with_its_rows(home, other_books, kind):
    """Its text has one cell on a line: the sales of one shop stood for those of another. And an old workbook ended after 200 rows."""
    work, name = home / "work", f"shops.{kind}"
    shutil.copy(other_books[kind], work / name)
    _old(work / name)
    head = ["Shop", "Sales 2025", "Sales 2026"]
    _hand(work / "Year.pptx", SHOPS, head=head)
    report, _, line = _turn(work, f"ob{kind}", sent=(name,))
    rows = report["files"][0]["figures"]["rows"]
    assert "cleanly. 8 figures traced." in line and rows[-1]["place"].endswith("!C881") and rows[-1]["path"] == str(work / name), (line, rows[-1])
    _hand(work / "Year.pptx", [[a[0], b[1], b[2]] for a, b in zip(SHOPS, SHOPS[1:] + SHOPS[:1])], head=head)
    report, _, line = _turn(work, f"oc{kind}", sent=(name,))
    assert report["files"][0]["figures"]["traced"] == 0, report["files"][0]["figures"]["rows"]


def test_without_libreoffice_it_traces_nothing_and_is_named(home, monkeypatch):
    from meshpool_harness import office_runtime
    work = home / "work"
    (work / "shops.ods").write_bytes(b"PK\x03\x04 an open document")
    _old(work / "shops.ods")
    _hand(work / "Year.pptx", SHOPS, head=["Shop", "Sales 2025", "Sales 2026"])
    monkeypatch.setattr(office_runtime, "find_soffice", lambda: None)
    _, told, line = _turn(work, "ol", sent=("shops.ods",))
    assert "shops.ods could not be read." in line and "shops.ods can't be read as a table." in told


def test_an_xls_that_is_something_else_is_read_to_its_end(home):
    work = home / "work"
    os.rename(_shops(work / "new.xlsx"), work / "new.xls")
    (work / "page.xls").write_text("<html><table><tr><th>Shop</th><th>Sales 2025</th><th>Sales 2026</th></tr>" + "".join(
        f"<tr><td>Shop {i}</td><td>{1000 + i * 7}</td><td>{1100 + i * 7}</td></tr>" for i in range(1, 901)) + "</table></html>", encoding="utf-8")
    for name in ("new.xls", "page.xls"):
        _old(work / name)
        _hand(work / "Year.pptx", SHOPS, head=["Shop", "Sales 2025", "Sales 2026"])
        _, _, line = _turn(work, f"ox{name}", sent=(name,))
        assert "cleanly. 8 figures traced." in line, (name, line)


@pytest.mark.parametrize("state", ["hidden", "veryHidden"])
def test_a_hidden_sheet_is_credited_last_and_named_as_hidden(home, state):
    """Right figures were credited to "Draft v1!B2", a cell the person can't see in Excel."""
    import openpyxl
    work = home / "work"
    wb = openpyxl.Workbook()
    for name, more in (("Draft v1", ()), ("Summary", (["Staff cost", 61.3, 64.9], ["Rent", 12.7, 13.9]))):
        ws = wb.active if name == "Draft v1" else wb.create_sheet(name)
        ws.title = name
        for row in (["EUR m", 2025, 2026], ["Revenue", 231.4, 247.7], ["EBITDA", 31.4, 47.7], *more):
            ws.append(row)
    wb["Draft v1"].append(["Order book", 88.2, 93.6])
    wb["Draft v1"].sheet_state = state
    wb.active = 1
    wb.save(work / "fin.xlsx")
    _old(work / "fin.xlsx")
    _hand(work / "Year.pptx", [*DATED, ["Order book", "88.2", "93.6"]], head=["EUR m", "2025", "2026"])
    report, _, line = _turn(work, state, sent=("fin.xlsx",))
    g = report["files"][0]["figures"]
    assert line.endswith("6 figures traced.") and [r["place"].split("!")[0] for r in g["rows"]] == ["Summary"] * 4 + ["Draft v1"] * 2, g["rows"]
    assert g["rows"][-1]["place"] == "Draft v1!C4 (hidden sheet)"
    assert len(g["lines"]) == 2 and all("fin.xlsx, Draft v1!" in x and "(hidden sheet)" in x for x in g["lines"])


def test_a_note_of_an_older_script_or_another_chat_counts_for_nothing(home, monkeypatch):
    """A figure nobody had was believed for a note left in the temp folder long before, which also had its files read."""
    from meshpool_harness import deck_trace as DT
    work, mine, other = home / "work", home / "meshpool-scratch-mine", home / "meshpool-scratch-other"
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(home))
    mod, deck = DT.lib(), work / "Year.pptx"

    def note(folder, contents):
        f = Path(mod._claims_file(deck, str(folder)))
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"deck": str(deck), **contents, "given": [], "claims": [{"name": "staff", "text": "412 staff", "how": "counted by hand", "file": None, "cell": None, "value": 412}]}), encoding="utf-8")
    _hand(deck, words="The firm has 412 staff")
    now = mod._contents_of(deck)
    note(mine, {})                                              # as every version before this one wrote it
    assert not DT._claims_of(mod, deck)
    note(mine, {"contents": "another deck of this name"})
    assert not DT._claims_of(mod, deck)
    note(other, {"contents": now})
    assert not DT._claims_of(mod, deck) and not DT._claims_of(mod, deck, str(mine))
    note(home, {"contents": now})                               # an agent outside the app: the system's own temp folder
    assert DT._claims_of(mod, deck)["claims"] and not DT._claims_of(mod, deck, str(mine))
    note(mine, {"contents": now})
    assert DT._claims_of(mod, deck, str(mine))["claims"][0]["text"] == "412 staff"
    deck.replace(work / "Moved.pptx")
    assert DT._claims_of(mod, work / "Moved.pptx", str(mine))["claims"] and not DT._claims_of(mod, work / "Moved.pptx")
    _hand(deck, words="The firm has 413 staff")                 # written again, by another way, after the script
    assert not DT._claims_of(mod, deck, str(mine))


def test_after_stop_nothing_reads_slides_beside_what_comes_next(home):
    """The thread of the check read on beside the turn: two threads in python-pptx can mix up each other's files."""
    from meshpool_harness import deck_trace as DT
    from meshpool_harness.agent.core import Interrupted
    work = home / "work"
    _hand(work / "earlier.pptx", [[f"Shop {n}", f"{1000 + n * 7}", f"{1100 + n * 7}"] for n in range(400)], head=["Shop", "2025", "2026"])
    _old(work / "earlier.pptx")
    _hand(work / "Year.pptx", SHOPS, head=["Shop", "2025", "2026"])
    for wait in (0.1, 0.4, 0.8):
        DT._DONE.clear()
        began = time.monotonic()
        try:
            _turn(work, f"st{wait}", sent=("earlier.pptx",), stopped=lambda: time.monotonic() - began > wait)
        except Interrupted:
            assert time.monotonic() - began < wait + 3 and not any(t.name == "deck-trace" for t in threading.enumerate())
