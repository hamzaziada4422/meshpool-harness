"""agent/handmade.py: what the person changed by hand and a model lost again is told and saved, with any tool, and also when the app was opened again."""
import io
import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from meshpool_harness.agent import content as C, core, handmade as HM  # noqa: E402

BASE = "Dear Mr Hill,\n\nThe work starts on 3 March.\nThe price is 4,200 EUR.\n\nCall 02 5550 100.\n\nSara\n"
MINE = BASE.replace("100", "999")


def _gone(old, person, final, ext=".md"):
    t = HM._theirs(old.encode(), person.encode(), ext)
    return [(e.was, e.now, got) for e, got in HM.missing(t, "x" + ext, final.encode())]


@pytest.mark.parametrize("ext,base,person,new", [
    # each made from the file as the person left it: every piece of theirs is there
    (".csv", "a,taxi,20\nb,hotel,90\n", "a,taxi,20\na,taxi,20\nb,hotel,90\n", "a,taxi,20\na,taxi,20\nb,hotel,95\n"),
    (".json", '{\n "a": 1,\n "b": 2\n}\n', '{\n "a": 5,\n "b": 2\n}\n', '{\n "a": 5,\n "b": 3\n}\n'),
    (".md", "The price is 4,200 EUR.\n", "The price is 4,300 EUR.\n", "The price is 4,730 EUR.\n"),
    (".md", "The price is 4,200 EUR.\n", "The price is 4,300 EUR.\n", "The price is 4,300 USD.\n"),
    (".md", "x\ny\n", "x\ny\nz\n", "y\nx\nz\n"),
    (".md", BASE, MINE, MINE.replace("Dear", "Hello")),
    (".md", BASE, MINE, MINE.replace("Call 02 5550 999.", "Our number is 02 5550 999, ask for Sara.")),
    (".md", BASE, BASE.replace("Call 02 5550 100.\n\n", ""), BASE.replace("Call 02 5550 100.\n\n", "").replace("Dear", "Hello")),
])
def test_an_edit_of_the_file_as_it_is_now_loses_nothing(ext, base, person, new):
    assert _gone(base, person, new, ext) == []


@pytest.mark.parametrize("base,person,new,want", [
    (BASE, MINE, BASE.replace("Dear", "Hello"), [("Call 02 5550 100.", "Call 02 5550 999.", "Call 02 5550 100.")]),
    (BASE, MINE, BASE.replace("Call 02 5550 100.", "Phone: 02 5550 100, mornings."), [("Call 02 5550 100.", "Call 02 5550 999.", "Phone: 02 5550 100, mornings.")]),
    (BASE, MINE, "Dear Mr Hill,\n", [("Call 02 5550 100.", "Call 02 5550 999.", "")]),
    (BASE, BASE + "Parking is free.\n", BASE, [("", "Parking is free.", "")]),
    (BASE, BASE.replace("The work starts on 3 March.\n", ""), BASE.replace("Dear", "Hello"), [("The work starts on 3 March.", "", "The work starts on 3 March.")]),
])
def test_what_is_gone_is_named_with_what_stands_there(base, person, new, want):
    assert _gone(base, person, new) == want


def test_ten_thousand_equal_rows_take_no_time():
    base = "yes,no,Paper\n" * 10_000
    t0 = time.process_time()
    assert _gone(base, base + "no,no,Ink\n", "a,b,c\n" + base + "no,no,Ink\n", ".csv") == []
    assert [x[1] for x in _gone(base, base + "no,no,Ink\n", "a,b,c\n" + base, ".csv")] == ["no,no,Ink"]
    assert time.process_time() - t0 < 3


@pytest.fixture()
def agent(tmp_path, monkeypatch):
    from meshpool_harness.checkpoints import Checkpoints
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_s")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.setattr(core.Agent, "_post", lambda *_: ({"choices": [{"message": {"content": "no"}, "finish_reason": "stop"}], "usage": {}}, False))      # its helpers
    monkeypatch.setattr(core.Agent, "_await_endpoint", lambda *a, **k: True)       # a helper that reached nobody marks the service as down
    root = tmp_path / "p"
    root.mkdir()
    (root / "letter.md").write_text(BASE)

    def fresh():
        a = core.Agent(str(root), mode="bypass")
        a.checkpoint = Checkpoints(str(root), tmp_path / "cp", mode="journal")
        return a
    a = fresh()
    a.fresh = fresh
    return a


def _call(a, name, **args):
    return str(a._repeat_guard({"id": "x", "function": {"name": name, "arguments": json.dumps(args)}}, {}))


def turn(a, asked, *commands):
    """One message in the chat: the model runs the commands and says done. What the person reads."""
    seq = [{"content": "", "tool_calls": [{"id": f"c{i}", "type": "function", "function": {"name": "bash", "arguments": json.dumps({"command": c})}}]}
           for i, c in enumerate(commands)] + [{"content": "Done."}]
    a._post = lambda *_: ({"choices": [{"message": seq.pop(0) if len(seq) > 1 else seq[0], "finish_reason": "stop"}], "usage": {}}, False)
    a.checkpoint.begin_turn(asked)
    try:
        return a.send(asked)
    finally:
        a.checkpoint.end_turn()


def _write(text, name="letter.md"):
    return f"cat > {name} <<'E'\n{text}E"


def _copies(a):
    return sorted(p.name for p in Path(a.root).glob("*your version*"))


@pytest.mark.parametrize("reopened", [False, True])
@pytest.mark.parametrize("asked", ["Make the greeting friendlier", "Add a line on the password reset", "Undo nothing, just say Hello"])
def test_a_script_run_again_loses_the_edit_and_the_person_hears_it(agent, reopened, asked):
    f = Path(agent.root) / "letter.md"
    f.unlink()
    turn(agent, "Write a letter to Mr Hill", f"cat > build.sh <<'X'\n{_write(BASE)}\nX", "sh build.sh")
    assert f.read_text() == BASE
    f.write_text(MINE)
    a = agent.fresh() if reopened else agent
    out = turn(a, asked, "sed -i s/Dear/Hello/ build.sh && sh build.sh")
    assert ("Your change in letter.md is not in the file: you wrote \u201cCall 02 5550 999\u201d, and it says \u201cCall 02 5550 100\u201d. "
            "Your version is saved as letter (your version).md.") in out
    assert (f.parent / "letter (your version).md").read_text() == MINE and "was kept" not in out


def test_the_model_hears_it_in_the_answer_of_the_call_and_puts_it_right(agent):
    f = Path(agent.root) / "letter.md"
    turn(agent, "Write it", _write(BASE + "PS\n"))
    f.write_text(MINE)
    out = turn(agent, "Friendlier", _write(BASE.replace("Dear", "Hello")), "sed -i 's/5550 100/5550 999/' letter.md")
    told = [m["content"] for m in agent.messages if m["role"] == "tool" and "changed by the user" in str(m["content"])]
    assert len(told) == 1 and "it is \"Call 02 5550 100.\" now" in told[0]
    assert f.read_text() == MINE.replace("Dear", "Hello") and not _copies(agent) and "Your change" not in out


def test_a_model_that_read_the_new_text_and_drops_it_is_told_too(agent):
    f = Path(agent.root) / "letter.md"
    turn(agent, "Read it", "cat letter.md")
    f.write_text(MINE)
    assert "Your change in letter.md" in turn(agent, "Friendlier", "cat letter.md", _write(BASE.replace("Dear", "Hello")))


def test_an_edit_while_the_turn_runs_is_the_persons_too(agent):
    f = Path(agent.root) / "letter.md"
    agent.checkpoint.begin_turn("x")
    _call(agent, "bash", command="cat letter.md")
    f.write_text(MINE)
    assert "changed by the user" in _call(agent, "bash", command=_write(BASE.replace("Dear", "Hello")))


def test_the_models_own_steps_are_not_taken_for_the_persons(agent):
    f = Path(agent.root) / "letter.md"
    for new in ("Dear Ms", "Hi Ms", "Hello Ms", "Dear Mr"):
        out = turn(agent, "Next", _write(BASE.replace("Dear Mr", new)), "date")
        assert "Your change" not in out and f.read_text() == BASE.replace("Dear Mr", new)
    assert not _copies(agent) and not any("changed by the user" in str(m["content"]) for m in agent.messages if m["role"] == "tool")


def test_two_edits_in_two_turns_are_both_saved(agent):
    f = Path(agent.root) / "letter.md"
    old = BASE.replace("Dear", "Hello")
    turn(agent, "Write it", _write(old))
    f.write_text(old.replace("100", "999"))
    turn(agent, "Go on", _write(old + "PS\n"))
    f.write_text(old.replace("4,200", "4,350") + "PS\n")
    out = turn(agent, "Go on", _write(old + "PPS\n"))
    assert (f.parent / "letter (your version).md").read_text() == old.replace("100", "999")
    assert (f.parent / "letter (your version 2).md").read_text() == old.replace("4,200", "4,350") + "PS\n"
    assert "4,350" in out and "letter (your version 2).md" in out


def test_an_edit_that_is_still_there_after_one_turn_is_watched_in_the_next(agent):
    f = Path(agent.root) / "letter.md"
    turn(agent, "Write it", _write(BASE + "PS\n"))
    f.write_text(MINE + "PS\n")
    assert "Your change" not in turn(agent, "Friendlier", "sed -i s/Dear/Hello/ letter.md")
    assert "Your change in letter.md" in turn(agent, "Shorter", _write(BASE))


def _docx(lines, table=(), bold=False, comment=""):
    from docx import Document
    d = Document()
    for x in lines:
        d.add_paragraph().add_run(x).bold = True if bold and x == lines[-1] else None
    if table:
        t = d.add_table(rows=len(table), cols=2)
        for i, r in enumerate(table):
            for j, v in enumerate(r):
                t.cell(i, j).text = v
    return _bytes(d)


def _bytes(d):
    f = io.BytesIO()
    d.save(f)
    return f.getvalue()


def _xlsx(rows, comment="", number=""):
    from openpyxl import Workbook
    from openpyxl.comments import Comment
    wb = Workbook()
    for r in rows:
        wb.active.append(r)
    if comment:
        wb.active["B1"].comment = Comment(comment, "Me")
    if number:
        wb.active["B1"].number_format = number
    return _bytes(wb)


def _pptx(titles, note="", sales=(100, 119)):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    d = Presentation()
    for x in titles:
        s = d.slides.add_slide(d.slide_layouts[5])
        s.shapes.title.text = x
    s.notes_slide.notes_text_frame.text = note
    c = CategoryChartData()
    c.categories = ["2024", "2025"]
    c.add_series("Sales", sales)
    s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, 0, 0, 3000000, 3000000, c)
    return _bytes(d)


R = [["Rent", 1200], ["Food", 500]]
T = [["Item", "Terms"], ["Margin", "450 bps"]]


@pytest.mark.parametrize("name,base,person,model,said", [
    ("o.docx", _docx(["Dear Mr Hill", "Call 100"]), _docx(["Dear Mr Hill", "Call 999"]), _docx(["Hello Mr Hill", "Call 100"]), "you wrote \u201cCall 999\u201d"),
    ("o.docx", _docx(["A memo"], T), _docx(["A memo"], [T[0], ["Margin", "475 bps"]]), _docx(["The memo"], T), "\u201cMargin / Terms: 475 bps\u201d"),
    ("o.docx", _docx(["A memo", "The price holds"]), _docx(["A memo", "The price holds"], bold=True), _docx(["My memo", "The price holds"]), "the format bold on: The price holds"),
    ("c.xlsx", _xlsx(R), _xlsx([["Rent", 1350], R[1]]), _xlsx([R[0], ["Food", 650]]), "you wrote \u201cRent: 1350\u201d"),
    ("c.xlsx", _xlsx(R), _xlsx(R + [["Ink", 80]]), _xlsx([R[0], ["Food", 650]]), "you had added \u201cInk\u201d, and it is gone; you had added \u201cInk: 80\u201d"),
    ("c.xlsx", _xlsx(R), _xlsx(R, comment="Agreed with the landlord"), _xlsx([R[0], ["Food", 650]]), "the comment: Agreed with the landlord"),
    ("c.xlsx", _xlsx(R), _xlsx(R, number="0.0%"), _xlsx([R[0], ["Food", 650]]), "the format number 0.0% on: Rent"),
    ("b.pptx", _pptx(["Costs rose", "Next"]), _pptx(["Costs rose", "Seats", "Next"]), _pptx(["Costs fell", "Next"]), "you had added \u201cSeats\u201d"),
    ("b.pptx", _pptx(["Costs rose", "Next"]), _pptx(["Costs rose", "Next"], sales=(100, 131)), _pptx(["Costs fell", "Next"]), "chart, Sales, 2025: 131"),
    ("b.pptx", _pptx(["Costs rose", "Next"], "Say hello"), _pptx(["Costs rose", "Next"], "Ask the chair"), _pptx(["Costs fell", "Next"], "Say hello"), "Ask the chair"),
    ("b.pptx", _pptx(["Costs rose", "Old one", "Next"]), _pptx(["Costs rose", "Next"]), _pptx(["Costs fell", "Old one", "Next"]), "you had taken out \u201cOld one\u201d, and it is back"),
])
def test_every_kind_of_edit_in_an_office_file(agent, tmp_path, name, base, person, model, said):
    f = Path(agent.root) / name
    (tmp_path / "base").write_bytes(base), (tmp_path / "model").write_bytes(model)
    turn(agent, "Make it", f"cp {tmp_path}/base {name}")
    f.write_bytes(person)
    out = turn(agent, "Change it", f"cp {tmp_path}/model {name}")
    assert f"Your change in {name} is not in the file" in out and said in out
    assert f.read_bytes() == model and (f.with_name(f"{f.stem} (your version){f.suffix}")).read_bytes() == person      # never put together by the app


def test_an_office_file_edited_as_it_is_now_brings_no_copy_and_no_sentence(agent, tmp_path):
    (tmp_path / "base").write_bytes(_xlsx(R + [["Total", "=B1+B2"]]))
    turn(agent, "Make it", f"cp {tmp_path}/base costs.xlsx")
    (Path(agent.root) / "costs.xlsx").write_bytes(_xlsx([["Rent", 1350], R[1], ["Total", "=B1+B2"]]))
    out = turn(agent, "Food is 650", f"{sys.executable} -c \"import openpyxl as o;w=o.load_workbook('costs.xlsx');w.active['B2']=650;w.save('costs.xlsx')\"")
    assert "in B2 (Food) \u201c500\u201d is now \u201c650\u201d" in out and "Your change" not in out and not _copies(agent)


def test_a_file_moved_or_deleted_or_binary_is_left_alone(agent):
    f = Path(agent.root) / "letter.md"
    turn(agent, "Write it", _write(BASE + "PS\n"))
    f.write_text(MINE)
    assert "Your change" not in turn(agent, "Rename it", "mv letter.md offer.md")
    assert (f.parent / "offer.md").read_text() == MINE
    (f.parent / "a.txt").write_bytes(b"\0\1\2")
    turn(agent, "x", "ls a.txt; echo b > a.txt")
    assert (f.parent / "a.txt").read_text() == "b\n" and not _copies(agent)


def test_a_write_of_the_app_itself_is_not_taken_for_the_persons(agent):
    f = Path(agent.root) / "letter.md"
    agent.checkpoint.begin_turn("x")
    _call(agent, "bash", command="cat letter.md")
    with agent.checkpoint.own_write(str(f)):
        f.write_text(MINE)
    assert "changed by the user" not in _call(agent, "bash", command=_write(BASE))


def test_undo_and_the_next_message(agent):
    f = Path(agent.root) / "letter.md"
    turn(agent, "Write it", _write(BASE + "PS\n"))
    turn(agent, "Friendlier", _write(BASE.replace("Dear", "Hello")))
    agent.checkpoint.revert_to_before(agent.checkpoint._load()["turns"][-1]["n"])
    assert f.read_text() == BASE + "PS\n"
    assert "Your change" not in turn(agent, "Shorter", _write(BASE.replace("Dear", "Hi")))          # what Undo put back is not the person's


def test_undo_takes_the_saved_copy_away_and_the_tidy_leaves_it(agent):
    from meshpool_harness.agent import tidy
    f = Path(agent.root) / "letter.md"
    turn(agent, "Write it", _write(BASE + "PS\n"))
    f.write_text(MINE)
    before = tidy.snapshot(agent.root)
    turn(agent, "Friendlier", _write(BASE.replace("Dear", "Hello")))
    assert _copies(agent) == ["letter (your version).md"] and not tidy.strays(agent.root, before, ["Friendlier"])
    agent.checkpoint.revert_to_before(agent.checkpoint._load()["turns"][-1]["n"])
    assert not _copies(agent) and f.read_text() == MINE


@pytest.mark.parametrize("lang,said", [
    ("en", "Your change in a.md is not in the file: you wrote \u201cCall 999\u201d, and it says \u201cCall 100\u201d; you had taken out \u201cHello\u201d, and it is back. Your version is saved as a (your version).md."),
    ("fr", "Votre modification de a.md n\u2019est pas dans le fichier : vous aviez écrit « Call 999 », et on lit « Call 100 »"),
    ("ar", "تعديلك في a.md ليس في الملف: كتبتَ «Call 999» والموجود «Call 100»"),
])
def test_the_person_reads_what_it_was_and_where_it_is_once(lang, said):
    st = HM.State()
    st.lost = [("a.md", [(C.Edit("line", "", "Call 100.", "Call 999."), "Call 100."), (C.Edit("line", "", "Hello", ""), "Hello")], "a (your version).md")]
    assert said in HM.line(st, lang) and HM.line(st, lang) == ""


def test_a_name_in_the_arguments_is_found_in_a_moment(agent):
    f = Path(agent.root) / "\u062e\u0637\u0627\u0628.md"
    f.write_text(BASE)
    assert HM.named(agent.root, json.dumps({"path": f.name})) == [f.resolve()]
    t0 = time.process_time()
    HM.named(agent.root, "a" * 20_000 + ".md" + "x." * 60_000)
    assert time.process_time() - t0 < 0.3
