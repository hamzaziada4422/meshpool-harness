"""A figure on a slide that has another value in its source. Whether it was changed on purpose no program can know, so the check states two values and
judges nothing: the writer is asked once, and what stays is told to the person as it is. All companies and figures are invented."""
import os
import re

import deck_trace_cases as K
import pytest
from test_deck_trace_app import BAD, _csv, _hand, home  # noqa: F401 (home is a fixture)
from test_deck_trace_breaker import here  # noqa: F401 (a fixture)
from trace_fixture import BUILD, FACTS, HEAD, ROWS, Deck, saved

import deck as D
from meshpool_harness import checks as CK
from meshpool_harness import deck_trace as DT
from meshpool_harness import office_finish as OF

JUDGES = re.compile(r"(?i)\bwrong|\berrors?\b|mistake|correct|not right|before you send|خطأ|خاطئ|صحّح|صحيح|غلط")
ASKED = ("Are they the same figure? If so, take the file's value or say why not. If the slide's is for another month, part or case, keep it and say on the slide which.")
IF_ONE = r"If both are meant to be the same figure, one of them needs changing\."


def _gate(home, sent, run, request="Make a deck on the year"):
    import time
    CK.begin(run)
    return OF.Gate(home / "work", time.time() - 60, home / "session", render=False, request=request, sent=sent)


def _figures(text):
    """What a message says of the figures, without the lines on other things."""
    return "\n".join(x for x in text.splitlines() if "slide" in x.lower() and re.search(r"\d", x) or "another value" in x)


# ------------------------------------------------------------------------------- what is said
def test_the_owners_three_figures_are_told_with_both_values_and_the_right_deck_with_none(here):
    import runpy
    import sys
    (here / "facts.md").write_text(FACTS, encoding="utf-8")
    (here / "build.py").write_text(BUILD, encoding="utf-8")
    was = sys.argv
    try:
        for args, many in ((["bad"], 3), ([], 0)):
            sys.argv = ["build.py", *args]
            got = []
            real, D._trace = D._trace, lambda *a, _r=D._trace, **k: got.append(_r(*a, **k)) or got[-1]
            try:
                runpy.run_path("build.py")
            finally:
                D._trace = real
            said = [D._wrong_said(x) for x in got[-1].differs]
            assert len(said) == many, said
            assert not JUDGES.search(" ".join(said)) and all("facts.md" in x for x in said)
    finally:
        sys.argv = was


def test_save_asks_first_whether_the_two_are_the_same_figure(here):
    K.write_files(here, {"accounts.csv": "EUR m,2025,2026\nRevenue,7.62,8.94\nEBITDA,1.21,1.63\n"})
    d = Deck()
    d.given("accounts.csv")
    p = d.page("The year held up", source="accounts.csv")
    p.table(p.body, [["EUR m", "2025", "2026"], ["Revenue", "7.6", "8.8"], ["EBITDA", "1.2", "1.6"]], title="Key figures, EUR m")
    faults, said = saved(d, "a.pptx")
    line = [w for _, w in faults if "8.8" in w]
    assert len(line) == 1 and line[0].startswith("has 8.8 for Revenue, 2026; accounts.csv, ") and line[0].endswith(" has 8.94 (EUR m)") and not JUDGES.search(line[0]), faults
    assert f"slide 1 {line[0]}\n{ASKED}\n" in said and not JUDGES.search(said), said


# ------------------------------------------------------------------------------- the turn
def test_a_figure_that_differs_goes_back_once_and_stays_when_it_is_meant(home):
    work = home / "work"
    sent = str(_csv(work))
    _hand(work / "Year.pptx", BAD)
    g = _gate(home, [sent], "d1")
    msg = g.step("Done.")
    assert "8.8" in msg and "8.94" in msg and ASKED in msg and not JUDGES.search(msg), msg
    _hand(work / "Year.pptx", BAD, words="Revenue is shown without the shop in the north")          # the writer keeps the figure and says why
    kept = (work / "Year.pptx").read_bytes()
    assert g.step("Done.") == "" and g.rounds == 1
    assert (work / "Year.pptx").read_bytes() == kept, "the writer's reason was taken off the slide again"
    assert re.fullmatch(r"In Year\.pptx, slide 1 has 8\.8 for Revenue, 2026; accounts\.csv, \S.* has 8\.94 \(EUR m\)\. " + IF_ONE, g.note) and not JUDGES.search(g.note), g.note
    line = CK.summary("d1")["line"]
    assert "7 of 8 figures traced. Look at slide 1." in line and not JUDGES.search(line), line


def test_the_record_and_the_arabic_note_judge_nothing_either(home):
    import json
    work = home / "work"
    sent = str(_csv(work))
    _hand(work / "Year.pptx", BAD)
    g = _gate(home, [sent], "d2", request="اعمل عرضا عن السنة من الملف")
    while g.step("تم."):
        assert g.rounds < 3
    assert "8.8" in g.note and "8.94" in g.note and "الشريحة 1" in g.note and not JUDGES.search(g.note), g.note
    data = json.loads(next((home / "session" / "figures").glob("*.json")).read_text(encoding="utf-8"))
    assert data["differs"] == 1 and not JUDGES.search(json.dumps(data, ensure_ascii=False)), data


def test_what_is_wrong_in_other_ways_is_still_called_not_right_yet(home):
    fail = {"rule": "text", "message": "Slide 2: the title is cut off", "scope": "content", "n": 1}
    other = {"rule": "figure:differs", "message": "Slide 1 has 8.8 for Revenue; a.csv, line 2 has 8.94", "scope": "content", "n": 1, "differs": {"file": "a.csv"}}
    msg = OF.fix_message({"files": [{"file": "Year.pptx", "tool": "check_deck", "fails": [other, fail], "unchecked": [], "error": ""}]})
    first, _, rest = msg.partition("This figure has another value elsewhere:")
    assert "not right yet" in first and "cut off" in first and "8.94" not in first and "8.94" in rest, msg


# ------------------------------------------------------------------------------- what is not found
def _told(home, run, words, files=()):
    work = home / "work"
    sent = [str(_csv(work))] + [str(_csv(work, text, name)) for name, text in files]
    _hand(work / "Year.pptx", words=words)
    g = _gate(home, sent, run)
    return g.step("Done.")


def test_a_figure_without_a_source_is_asked_for_and_not_taken_out(home):
    msg = _told(home, "n1", "The coast took 37% of all loads")
    assert "37%" in msg and "take out" not in msg and "ask the person where it comes from" in msg and "it is an assumption" in msg, msg


def test_a_figure_that_a_second_file_gives_is_not_in_none_of_the_sources(home):
    work = home / "work"
    sent = [str(_csv(work)), str(_csv(work, "After the audit revenue for 2026 comes out at EUR 8.8m.\n", "audit.md"))]
    _hand(work / "Year.pptx", BAD)
    msg = _gate(home, sent, "n2").step("Done.")
    assert "audit.md" in msg and "8.94" in msg and "were not found" not in msg, msg


# ------------------------------------------------------------------------------- where the match is open
@pytest.mark.parametrize("files, parts, title", [
    ({"budget 2025.csv": "EUR m,2025\nRevenue,260.0\nEBITDA,48.5\n"}, ("table", "Group, EUR m", [["", "2025"], ["Revenue", "247.7"], ["EBITDA", "44.6"]]), "How the year went"),
    ({"a.csv": "EUR m,2024\nRevenue,260.0\nEBITDA,48.5\n"}, ("table", "Key figures, EUR m", [["", "2025"], ["Revenue", "247.7"], ["EBITDA", "44.6"]]), "How the year went"),
    ({"a.csv": "CHF m,2025\nRevenue,260.0\nEBITDA,48.5\n"}, ("table", "Key figures, EUR m", [["", "2025"], ["Revenue", "247.7"], ["EBITDA", "44.6"]]), "How the year went"),
    ({"a.csv": "EUR m,2025\nInvoices outstanding,260.0\n"}, ("table", "Key figures, EUR m", [["", "2025"], ["Invoices", "247.7"]]), "How the year went"),
], ids=["budget and actual", "another year", "other money", "a near name"])
def test_where_it_is_open_whether_the_two_are_one_figure_nothing_is_told_as_differing(here, files, parts, title):
    from pptx import Presentation
    K.write_files(os.getcwd(), files)
    path = K.make(K.Case("one", "", "", {}, [(title, [parts])], made="plain", source="Company figures"), os.getcwd())
    with D._books_open():
        t = D._trace(Presentation(str(path)), [D._Source(n, n) for n in files], ())
    assert t.total and not t.differs, [D._wrong_said(x) for x in t.differs]


def test_a_figure_that_rounds_to_the_source_is_traced(here):
    K.write_files(os.getcwd(), {"a.csv": "EUR m,2025,2026\nRevenue,7.62,8.94\n"})
    from pptx import Presentation
    path = K.make(K.Case("one", "", "", {}, [("The year", [("table", "Key figures, EUR m", [["", "2025", "2026"], ["Revenue", "7.6", "8.9"]])])], made="plain", source="a.csv"), os.getcwd())
    with D._books_open():
        t = D._trace(Presentation(str(path)), [D._Source("a.csv", "a.csv")], ())
    assert len(t.traced) == t.total == 2


# ------------------------------------------------------------------------------- one figure in the person's words and in the writer's
def _states(sources, words, title="Close the store"):
    from pptx import Presentation
    path = K.make(K.Case("one", "", "", {}, [(title, [("words", [words])])], made="plain", source="Company figures"), os.getcwd())
    with D._books_open():
        t = D._trace(Presentation(str(path)), sources, ())
    return [(x.item.shown, x.state) for x in t.found]


@pytest.mark.parametrize("chat, slide", [
    ("The store loses EUR 1.4 m per year.", "Close the store by 31 March to cut losses of EUR 1.4 m per year."), ("The store loses EUR 1.4 m.", "Close the store to cut losses of EUR 1.4 m"),
    ("The store made a loss of EUR 1.4 m per year.", "Close the store to cut losses of EUR 1.4 m per year."),
])
def test_what_to_do_about_a_loss_is_no_name_of_it(here, chat, slide):
    assert _states([D._Source("the chat", text=chat, accuse=False, kind="chat")], slide) == [("EUR 1.4 m", "traced")]


def test_a_row_called_growth_is_that_of_the_row_over_it(here):
    K.write_files(os.getcwd(), {"m.csv": "EUR,2025\nRevenue,4200000\nGrowth,12.5%\nDiscount rate,8%\n"})
    assert _states([D._Source("m.csv", "m.csv")], "Revenue grew 12.5% to EUR 4,200,000 in 2025", "The year") == [("12.5%", "traced"), ("EUR 4,200,000", "traced")]
    assert _states([D._Source("m.csv", "m.csv")], "Staff grew 12.5% in 2025", "The year") == [("12.5%", "untraced")]


def test_a_sentence_whose_first_clause_has_no_figure_of_its_own_is_read(here):
    chat = "Revenue grew by EUR 16.7m in 2025, EBITDA by EUR 3.4m."
    assert _states([D._Source("the chat", text=chat, accuse=False, kind="chat")], chat, "The year") == [("EUR 16.7m", "traced"), ("EUR 3.4m", "traced")]


# ------------------------------------------------------------------------------- the same deck, the same answer
AGAIN = '''
import sys
sys.path[:0] = [{slides!r}, {tests!r}]
import deck as D
import deck_trace_cases as K
from pptx import Presentation
ROWS = [["EUR m", "2024", "2025"], ["Revenue", "410.0", "440.0"], ["EBIT", "31.0", "32.4"], ["Staff cost", "82.0", "88.0"]]
for source, words in (("north.csv", ""), ("north.csv", "Staff cost grew to EUR 84m in 2025"), ("Company figures", "Sales cost EUR 82.0m in the north and south"), ("north.csv, south.csv", "Turnover of the group and its shops rose 7.3%")):
    for names in (["north.csv"], ["north.csv", "south.csv", "west.csv"]):
        path = K.make(K.Case("one", "", "", {{}}, [("Revenue and EBIT", [("table", "Revenue and EBIT, EUR m", ROWS), *([("words", [words])] if words else [])])], made="plain", source=source), ".")
        with D._books_open():
            t = D._trace(Presentation(str(path)), [D._Source(n, n) for n in names], ())
        for x in t.found:
            print(x.item.shown, x.state, x.should, x.why, x.fact and (x.fact.file, x.fact.place), [(o.file, o.place) for o in x.others], sep="|")
'''


def test_the_same_deck_gets_the_same_answer_in_every_start_of_python(here):
    """The words of a name are a set, and a set comes in another order in every start: the file name in the source line was read in two ways."""
    import subprocess
    import sys
    from pathlib import Path
    text = "EUR m,2024,2025\nRevenue,410.0,440.0\nEBIT,31.0,35.0\nStaff cost,82.0,84.0\n"
    K.write_files(here, {"north.csv": text, "south.csv": text.replace("35.0", "36.0"), "west.csv": text.replace("410.0", "411.0")})
    (here / "again.py").write_text(AGAIN.format(slides=str(Path(D.__file__).parent), tests=str(Path(K.__file__).parent)), encoding="utf-8")
    got = set()
    for seed in range(1, 7):
        r = subprocess.run([sys.executable, "again.py"], capture_output=True, text=True, encoding="utf-8", env={**os.environ, "PYTHONHASHSEED": str(seed), "PYTHONIOENCODING": "utf-8"})
        assert r.returncode == 0, r.stderr
        got.add(r.stdout)
    assert len(got) == 1 and "32.4" in next(iter(got)), got


# ------------------------------------------------------------------------------- what the writer reads of the sources
def _reads(why_unread=(), sources=(("file", "hr.xlsx"),), partly=()):
    figure = {"slide": 2, "shown": "385", "label": "عدد الموظفين", "told": False}
    return DT.tell({"files": [{"file": "d.pptx", "figures": {"tell": [figure], "sources": [{"kind": k, "name": n} for k, n in sources], "why_unread": [list(x) for x in why_unread], "partly": list(partly)}}]})


def test_a_figure_that_was_not_found_is_not_said_to_be_in_no_source():
    """Nine headcounts of an Arabic deck stood in the English workbook, and the writer read that they stand in none of the sources."""
    said = _reads()
    assert "were not found under the name they have on the slide (looked at: hr.xlsx)" in said and "none of the sources" not in said and "Not looked at" not in said


def test_files_nobody_gave_are_counted_and_not_named():
    """The writer read names such as "my-passwords.txt" of files that only lie in the folder."""
    said = _reads([("big1.xlsx", DT._TOO_SLOW), ("big2.xlsx", DT._TOO_SLOW), ("old.xlsx", "is locked with a password")], [("file", "hr.xlsx"), ("folder", "big1.xlsx"), ("folder", "big2.xlsx"), ("folder", "old.xlsx")])
    assert "(looked at: hr.xlsx)" in said and "3 other files in the folder were not read." in said and not any(n in said for n in ("big1", "big2", "old.xlsx"))
    said = _reads([("hr.xlsx", "is locked with a password"), ("scan.pdf", DT._TOO_SLOW)], [("sent", "hr.xlsx"), ("sent", "scan.pdf"), ("folder", "my-passwords.txt"), ("folder", "plan.csv")])
    assert "(looked at: 2 other files in the folder)" in said and "hr.xlsx is locked with a password." in said and "scan.pdf was left out" in said and "passwords" not in said
    near = {"slide": 2, "shown": "385", "label": "Staff", "told": False, "near": "plan.csv has 385, but for 2024"}
    said = DT.tell({"files": [{"file": "d.pptx", "figures": {"tell": [near], "sources": [{"kind": "folder", "name": n} for n in ("my-passwords.txt", "plan.csv")], "why_unread": [], "partly": []}}]})
    assert "(looked at: plan.csv, 1 other file in the folder)" in said and "passwords" not in said
    alone = _reads([("big1.xlsx", DT._TOO_SLOW)], [("folder", "big1.xlsx")])
    assert "have no source: no file could be looked at" in alone and "1 other file in the folder was not read." in alone
    assert "have no source: no file was given for them" in _reads((), ())


# ------------------------------------------------------------------------------- what the writer and the person read, in both languages
def _differ(n=1, shown="EUR 48.2m", name="net sales, 2025", file="fin.xlsx", place="Group!C4", has="455.1 (EUR m)"):
    return {"slide": n, "shown": shown, "name": name, "file": file, "place": place, "has": has}


def _message(*differs):
    fails = [{"rule": "figure:differs", "scope": "content", "n": 1, "differs": d, "message": f"Slide {d['slide']} has {d['shown']} for {d['name']}; " + (
        f"{d['file']}, {d['place']} has {d['has']}" if d["file"] else f"its sum gives {d['has']}")} for d in differs]
    return OF.fix_message({"files": [{"file": "Year.pptx", "tool": "check_deck", "fails": fails, "unchecked": [], "error": ""}]})


def test_the_writer_is_asked_whether_the_two_are_the_same_figure():
    one = _message(_differ())
    assert f"This figure has another value elsewhere:\n- Year.pptx, slide 1 has EUR 48.2m for net sales, 2025; fin.xlsx, Group!C4 has 455.1 (EUR m).\n{ASKED}" in one and not JUDGES.search(one), one
    two = _message(_differ(), _differ(3))
    assert "These figures have another value elsewhere:" in two and "For each of these: are they the same figure? If so, take the file's value or say why not." in two and not JUDGES.search(two), two
    worked = _message(_differ(file="", place="", has="455.1"))
    assert "its sum gives 455.1" in worked and "If so, take the value worked out or say why not." in worked and "the file's value" not in worked, worked
    assert "take the file's value, or the one worked out, or say why not" in _message(_differ(), _differ(file="", place=""))


def test_the_person_reads_both_values_and_what_follows_if_they_are_one_figure():
    from meshpool_harness.filereply import differs_said
    assert differs_said([_differ()]) == ("slide 1 has EUR 48.2m for net sales, 2025; fin.xlsx, Group!C4 has 455.1 (EUR m). "
                                         "If both are meant to be the same figure, one of them needs changing.")
    assert differs_said([_differ()], "ar") == "في الشريحة 1 القيمة EUR 48.2m (net sales, 2025)، وفي fin.xlsx، Group!C4 القيمة 455.1 (EUR m). إذا كان المقصود بالقيمتين الرقم نفسه، فيجب تغيير إحداهما."
    for lang in ("en", "ar"):
        for many in ([_differ()], [_differ(file="", place="")], [_differ(n) for n in (1, 2)], [_differ(n) for n in range(1, 5)], [_differ(n) for n in range(1, 9)]):
            assert not JUDGES.search(differs_said(many, lang)), differs_said(many, lang)


@pytest.mark.parametrize("there_before", [False, True])
@pytest.mark.parametrize("file", ["fin.xlsx", ""])
def test_the_details_are_said_in_arabic_too(file, there_before):
    """The details were in English on an Arabic page. figSay of ui/chat.js says such a line through TW of ui/i18n.js."""
    import json
    import shutil
    import subprocess
    from pathlib import Path

    from meshpool_harness.filereply import differs_said
    if not (node := shutil.which("node")):
        pytest.skip("no node")
    line = differs_said([_differ(file=file, place="Group!C4" if file else "")])
    line = "Year.pptx: " + line[0].upper() + line[1:] + " This figure was there before this turn." * there_before
    ui = Path(OF.__file__).parent / "ui"
    en, ar = (json.loads((ui / "strings" / f"{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar"))
    code = re.search(r"^const isFig = .*$", (ui / "chat.js").read_text(encoding="utf-8"), re.M)[0]
    prog = (f"globalThis.window = globalThis; globalThis.document = {{documentElement: {{}}}}; window.MP_STRINGS = {json.dumps({'lang': 'ar', 'en': en, 'cur': ar})};\n" + (ui / "i18n.js").read_text(encoding="utf-8")
            + f"\n{code}\nprocess.stdout.write(JSON.stringify([isFig({json.dumps(line)}), isFig('Year.pptx: slide 3: a chart has no title'), figSay({json.dumps(line)})]));")
    out = subprocess.run([node, "-"], input=prog, capture_output=True, text=True, timeout=30, encoding="utf-8")
    assert out.returncode == 0, out.stderr[-800:]
    yes, no, said = json.loads(out.stdout)
    said = re.sub("[\u2066-\u2069]", "", said)
    assert yes and not no and "إذا كان المقصود بالقيمتين الرقم نفسه" in said and ("قبل هذه الرسالة" in said) == there_before
    assert not re.search(r"[A-Za-z]{3,}", re.sub(r"Year\.pptx|fin\.xlsx|Group!C4|EUR|net sales", "", said)), said


def test_the_receipt_does_not_call_a_figure_that_differs_a_problem(home):
    """"Not verified: meshpool's own check found problems" stood over two values that may both be right."""
    from meshpool_harness.agent.core import Agent
    _hand(home / "work" / "Year.pptx", BAD)
    f = str(home / "work" / "Year.pptx")
    a = type("A", (), {"_GATE_EXT": Agent._GATE_EXT})()
    clean = Agent._final_gate_line(a, [f], "")
    a._office_left = [{"file": "Year.pptx", "fails": [{"rule": "figure:differs", "message": "Slide 1 has 8.8", "scope": "content", "n": 1, "differs": _differ()}]}]
    assert Agent._final_gate_line(a, [f], "") == clean
