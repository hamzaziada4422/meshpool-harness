"""PR 6, A3: a file the chat made and somebody changed by hand since the last reply is named with the next message, so the
writer keeps that change (found.md p11), and a deck is not "it" when the chat made a newer file of another kind (p8). The
model is a script; what is checked is what it is sent. No network."""
import os
import re
import time

import pytest

from meshpool_harness import deck_state as DS
from tests.test_deck_state_followup import make_deck
from tests.test_found_a2 import ask, chat, proj  # noqa: F401
from tests.test_look_review import Model, call

OUTSIDE = re.compile(r"[^\n]*changed outside this chat[^\n]*")
TITLES = ["October: costs rose", "Cash is fine until June"]


# ---------- the stand-in's scripts and the person's hands ------------------------------------------------------------------
BOOK = ("import openpyxl\nwb = openpyxl.Workbook()\nws = wb.active\nfor r in [['Line', 'EGP'], ['Service', 1200], ['Parts', 800]]:\n"
        "    ws.append(r)\nwb.save('November.xlsx')\n")
LETTER = "import docx\nd = docx.Document()\nd.add_paragraph('Dear Ms Adel, the fee is EGP 1,200.')\nd.save('Letter.docx')\n"
DECK = ("from pptx import Presentation\np = Presentation()\nfor t in ['October: costs rose', 'Cash is fine until June']:\n"
        "    p.slides.add_slide(p.slide_layouts[5]).shapes.title.text = t\np.save('Board.pptx')\n")
TABLE = "open('sales.csv', 'w').write('branch,sales\\nMaadi,1250\\n')\n"


def runs(code, cid="r1"):
    """The model writes a Python script and runs it, with whatever shell the chat offers."""
    cmd = f"python3 - <<'EOF'\n{code}EOF"

    def pick(names):
        if "exec_command" in names:
            return call("exec_command", {"cmd": cmd}, cid)
        if "bash" in names:
            return call("bash", {"command": cmd}, cid)
        return call("shell", {"command": ["bash", "-lc", cmd]}, cid)
    return pick


def by_hand(path):
    """What a person does in Excel, Word, PowerPoint or a text editor: one change, saved."""
    ext = path.suffix
    if ext == ".xlsx":
        import openpyxl
        wb = openpyxl.load_workbook(path)
        wb.active["A2"] = "Service and montage"
        wb.save(path)
    elif ext == ".docx":
        import docx
        d = docx.Document(path)
        d.paragraphs[0].runs[0].text = "Dear Ms Adel, the fee is EGP 1,350."
        d.save(path)
    elif ext == ".pptx":
        from pptx import Presentation
        p = Presentation(path)
        p.slides[0].shapes.title.text = "October: costs rose by 4%"
        p.save(path)
    else:
        path.write_text(path.read_text(encoding="utf-8") + "Smouha,940\n", encoding="utf-8")


FILES = {"November.xlsx": BOOK, "Letter.docx": LETTER, "Board.pptx": DECK, "sales.csv": TABLE}


@pytest.fixture()
def made(proj, monkeypatch):  # noqa: F811
    """A chat that made these files with a script, and the model behind it."""
    def make(*names):
        m = Model(monkeypatch, [runs("".join(FILES[n] for n in names)), "Made it."])
        s = chat(proj)
        ask(s, m, "Please make what we talked about")
        assert all((proj / n).is_file() for n in names)
        return s, m
    return make


def told(s, m, text="One-page memo from it, please"):
    said = OUTSIDE.findall(ask(s, m, text))
    assert len(said) <= 1, said
    return said[0] if said else ""


# ---------- the line ----------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("name", FILES)
def test_a_file_changed_by_hand_is_named_with_the_next_message(made, proj, name):  # noqa: F811
    s, m = made(name)
    by_hand(proj / name)
    line = told(s, m)
    assert name in line and "script" in line and "as it is now" in line, line
    shown = [e["text"] for e in s.events if e.get("type") == "user"]
    assert "outside this chat" not in " ".join(shown), "the line is for the model only"


@pytest.mark.parametrize("name", ["November.xlsx", "Letter.docx"])
def test_also_after_the_app_was_closed_and_opened_again(made, proj, name):  # noqa: F811
    from meshpool_harness.ui import agent_api as A
    s, m = made(name)
    s.agent.save()
    by_hand(proj / name)
    assert name in told(A.Session(resume_id=s.id, no_mcp=True), m, "same as last time, for December")


def test_tomas_renames_a_line_in_excel_and_asks_for_a_memo(made, proj):  # noqa: F811
    """found.md p11: the writer ran the first script again and "Service and montage" was "Service" once more."""
    s, m = made("November.xlsx", "Board.pptx")
    by_hand(proj / "November.xlsx")
    line = told(s, m, "One-page memo")
    assert "November.xlsx" in line and "Board.pptx" not in line


def test_the_last_turn_that_changed_the_file_counts(made, proj):  # noqa: F811
    s, m = made("sales.csv")
    m.replies[:] = [runs("open('sales.csv', 'a').write('Zamalek,700\\n')\n", "r2"), "Added."]
    assert not told(s, m, "add Zamalek with 700")
    assert not told(s, m, "thanks, is that all?")
    by_hand(proj / "sales.csv")
    assert "sales.csv" in told(s, m, "now a memo")


def test_many_changed_files_make_one_short_line(proj, monkeypatch):  # noqa: F811
    code = "".join(f"open('branch {i}.csv', 'w').write('a,b\\n1,{i}\\n')\n" for i in range(9))
    m = Model(monkeypatch, [runs(code), "Made them."])
    s = chat(proj)
    ask(s, m, "one file per branch")
    for i in range(9):
        by_hand(proj / f"branch {i}.csv")
    assert 1 <= len(re.findall(r"branch \d\.csv", told(s, m, "now a memo"))) <= 5


# ---------- no line ---------------------------------------------------------------------------------------------------------------
def test_nothing_changed_no_line(made):
    s, m = made(*FILES)
    assert told(s, m) == ""


def test_opened_and_saved_with_the_same_content_is_no_change(made, proj):  # noqa: F811
    s, m = made("November.xlsx")
    p = proj / "November.xlsx"
    p.write_bytes(p.read_bytes())
    os.utime(p, (time.time() + 5, time.time() + 5))
    assert told(s, m) == ""


def test_the_line_allows_for_a_program_the_chat_left_running(made, proj):  # noqa: F811
    """A job started in the background writes its rows after the reply: "changed outside this chat" was not true of them."""
    s, m = made("sales.csv")
    with open(proj / "sales.csv", "a", encoding="utf-8") as f:
        f.write("Giza,5\n")
    assert "outside this chat after you last wrote it, or by a program this chat left running." in told(s, m)


def test_an_office_lock_file_beside_it_is_no_change(made, proj):  # noqa: F811
    s, m = made("November.xlsx")
    (proj / "~$November.xlsx").write_bytes(b"\x05Tomas" + b" " * 159)
    (proj / ".~lock.November.xlsx#").write_text(",tomas,pc,,;", encoding="utf-8")
    assert told(s, m) == ""


def test_a_deleted_file_is_not_called_changed(made, proj):  # noqa: F811
    s, m = made("November.xlsx")
    (proj / "November.xlsx").unlink()
    assert told(s, m) == ""


def test_their_own_file_the_chat_never_touched_is_theirs(made, proj):  # noqa: F811
    s, m = made("November.xlsx")
    (proj / "notes.md").write_text("Budget is in USD.\n", encoding="utf-8")
    assert told(s, m) == ""


def test_after_undo_there_is_no_line(made, proj):  # noqa: F811
    s, m = made("sales.csv")
    m.replies[:] = [runs("open('sales.csv', 'a').write('Zamalek,700\\n')\n", "r2"), "Added."]
    ask(s, m, "add Zamalek with 700")
    s.revert(s.cp.turns()[-1]["n"])
    assert "Zamalek" not in (proj / "sales.csv").read_text(encoding="utf-8")
    assert told(s, m, "now a memo") == ""
    s.revert(1)
    assert not (proj / "sales.csv").exists()
    assert told(s, m, "now a memo") == ""


def test_a_change_of_another_chat_is_not_called_the_persons(made, proj):  # noqa: F811
    s, m = made("sales.csv")
    other = chat(proj)
    m.replies[:] = [runs("open('sales.csv', 'a').write('Zamalek,700\\n')\n", "r2"), "Added."]
    ask(other, m, "add Zamalek with 700")
    line = told(s, m, "now a memo")
    assert not re.search(r"(?i)\b(user|person|they|their|he|she|by hand)\b", line), line


# ---------- p8: which file "it" is ---------------------------------------------------------------------------------------------------
IT = 'so "it", "the deck" and "slide 3" mean this file'
OWN = "If this message is about something else, ignore this note."


def note(monkeypatch, proj, files, text="make it shorter"):  # noqa: F811
    """files: names, the oldest first. Each is a file this chat made."""
    from tests.test_deck_state_followup import _own
    for i, n in enumerate(files):
        p = proj / n
        if n.endswith(".pptx"):
            make_deck(p, TITLES)
        elif n.endswith(".xlsx"):
            import openpyxl
            openpyxl.Workbook().save(p)
        elif n.endswith(".docx"):
            import docx
            docx.Document().save(p)
        else:
            p.write_bytes(b"x")
        os.utime(p, (1000 + 100 * i, 1000 + 100 * i))
    said, _ = _own(monkeypatch, proj, text, [proj / n for n in files])
    return next((x for x in said.split(DS.SEP) if "The deck in this chat: " in x), "")


@pytest.mark.parametrize("newer", ["Branches.xlsx", "Memo to the board.docx", "Minutes.pdf", "till export.csv"])
def test_a_newer_file_of_another_kind_takes_it_away_from_the_deck(proj, monkeypatch, newer):  # noqa: F811
    said = note(monkeypatch, proj, ["Board.pptx", newer])
    assert "Board.pptx" in said and TITLES[1] in said, "the deck is still named, with its slides"
    assert newer in said and IT not in said, said
    assert said.rstrip().endswith(OWN)


def test_two_newer_files_the_newest_is_named(proj, monkeypatch):  # noqa: F811
    said = note(monkeypatch, proj, ["Branches.xlsx", "Board.pptx", "Costs.xlsx", "Memo.docx"])
    assert "Memo.docx" in said and IT not in said


@pytest.mark.parametrize("files", [["Board.pptx"], ["Branches.xlsx", "Board.pptx"], ["Memo.docx", "Branches.xlsx", "Board.pptx"]])
def test_a_deck_made_last_is_still_it(proj, monkeypatch, files):  # noqa: F811
    said = note(monkeypatch, proj, files)
    assert IT in said and "Branches.xlsx" not in said and "Memo.docx" not in said


@pytest.mark.parametrize("left", ["deck1.py", "page-1.png", "Board.pdf"])
def test_a_script_a_picture_or_the_decks_own_pdf_is_no_newer_work(proj, monkeypatch, left):  # noqa: F811
    assert IT in note(monkeypatch, proj, ["Board.pptx", left])


def test_a_newer_file_that_is_gone_again_changes_nothing(proj, monkeypatch):  # noqa: F811
    from tests.test_deck_state_followup import _own
    make_deck(proj / "Board.pptx", TITLES)
    said, _ = _own(monkeypatch, proj, "make it shorter", [proj / "Board.pptx", proj / "Branches.xlsx"])
    assert IT in said


def test_the_deck_keeps_its_tools_and_stays_a_made_one(proj, monkeypatch):  # noqa: F811
    """agent/toolset.py asks deck_now how the deck came to be: that answer stays."""
    from tests.test_deck_state_followup import _own
    from tests.test_look_review import agent
    import openpyxl
    make_deck(proj / "Board.pptx", TITLES)
    os.utime(proj / "Board.pptx", (1000, 1000))
    openpyxl.Workbook().save(proj / "Branches.xlsx")
    files = [proj / "Board.pptx", proj / "Branches.xlsx"]
    _, names = _own(monkeypatch, proj, "make it shorter", files)
    assert "edit_office_file" in names and "revise_slides" not in names
    a, _ = agent(proj)
    monkeypatch.setattr(a, "_chat_touched", lambda: {str(p) for p in files})
    assert a.deck_now("make it shorter")[:2] == (str(proj / "Board.pptx"), "made")


def test_in_a_whole_chat_the_workbook_made_after_the_deck_is_it(made, proj):  # noqa: F811
    """Tarek: a slide on day 1, an Excel on day 2, then a message about "it"."""
    s, m = made("Board.pptx")
    os.utime(proj / "Board.pptx", (1000, 1000))
    m.replies[:] = [runs(BOOK, "r2"), "Made it."]
    ask(s, m, "now the same as an Excel file")
    said = ask(s, m, "make it shorter")
    assert IT not in said and "Board.pptx" in said and "November.xlsx" in said


# ---------- p11: others of the same kind -------------------------------------------------------------------------------------
def test_a_report_in_a_subfolder_with_an_arabic_name_changed_in_the_apps_own_editor(proj, monkeypatch):  # noqa: F811
    from meshpool_harness.ui import workbench as W
    m = Model(monkeypatch, [runs("import os\nos.makedirs('تقارير', exist_ok=True)\n"
                                 "open('تقارير/تقرير نوفمبر.md', 'w', encoding='utf-8').write('# نوفمبر\\nالإيجار 1200\\n')\n"), "Made it."])
    s = chat(proj)
    ask(s, m, "write the November report")
    assert told(s, m, "is it good?") == ""
    monkeypatch.setattr(W, "known_roots", lambda: [proj])
    W.write_file(str(proj), "تقارير/تقرير نوفمبر.md", "# نوفمبر\nالإيجار 1350\n")
    assert "تقرير نوفمبر.md" in told(s, m, "now a memo")


def test_a_file_put_in_its_place_under_the_same_name(made, proj):  # noqa: F811
    """They sent the workbook to a colleague and saved the answer over it, with the older date the mail gave it."""
    import openpyxl
    s, m = made("November.xlsx")
    (proj / "November.xlsx").unlink()
    wb = openpyxl.Workbook()
    wb.active.append(["Line", "Checked by Petra"])
    wb.save(proj / "November.xlsx")
    os.utime(proj / "November.xlsx", (1_000_000, 1_000_000))
    assert "November.xlsx" in told(s, m)


def test_the_line_stays_until_the_chat_works_in_the_changed_file(made, proj):  # noqa: F811
    s, m = made("sales.csv")
    by_hand(proj / "sales.csv")
    assert "sales.csv" in told(s, m, "how many branches are there?")
    assert "sales.csv" in told(s, m, "and in total?"), "the old script would still write over it"
    m.replies[:] = [runs("open('sales.csv', 'a').write('Zamalek,700\\n')\n", "r2"), "Added."]
    assert "sales.csv" in told(s, m, "add Zamalek with 700")
    text = (proj / "sales.csv").read_text(encoding="utf-8")
    assert "Smouha,940" in text and "Zamalek,700" in text
    assert told(s, m, "thanks") == ""


def test_undo_gives_the_persons_version_back_and_it_is_still_named(made, proj):  # noqa: F811
    s, m = made("sales.csv")
    by_hand(proj / "sales.csv")
    m.replies[:] = [runs(TABLE, "r2"), "Done."]                    # a writer that runs the old script all the same
    ask(s, m, "one more time")
    assert "Smouha" not in (proj / "sales.csv").read_text(encoding="utf-8")
    s.revert(s.cp.turns()[-1]["n"])
    assert "Smouha" in (proj / "sales.csv").read_text(encoding="utf-8")
    assert "sales.csv" in told(s, m, "so, a memo")


def test_in_a_code_chat_a_programs_own_result_is_left_out(proj, monkeypatch):  # noqa: F811
    from tests.test_found_a2 import KINDS
    m = Model(monkeypatch, [runs(TABLE + "open('report.py', 'w').write('x = 1\\n')\n"), "Made it."])
    s = chat(proj, KINDS[1])
    ask(s, m, "write report.py and run it")
    (proj / "report.py").write_text("x = 2\n", encoding="utf-8")
    assert told(s, m, "next") == "", "source code is read again before it is changed"
    by_hand(proj / "sales.csv")
    line = told(s, m, "now the tests")
    assert "sales.csv" in line and "report.py" not in line and line.endswith(DS.OWN_RESULT)


# ---------- p11: what must stay quiet -----------------------------------------------------------------------------------------
def test_what_the_app_itself_writes_at_the_end_of_a_reply_is_no_change(proj, monkeypatch):  # noqa: F811
    """A script leaves formulas without results; the app writes the results in before the reply ends."""
    code = ("import openpyxl\nwb = openpyxl.Workbook()\nws = wb.active\nws.append(['Line', 'EGP'])\nws.append(['Rent', 1200])\n"
            "ws.append(['Parts', 800])\nws.append(['Total', '=SUM(B2:B3)'])\nwb.save('Costs.xlsx')\n")
    m = Model(monkeypatch, [runs(code), "Made it."])
    s = chat(proj)
    ask(s, m, "a workbook with a total")
    assert told(s, m) == ""


def test_a_file_written_before_stop_is_the_chats_own(proj, monkeypatch):  # noqa: F811
    from tests.test_found_a2 import stopped
    m = Model(monkeypatch, [runs(TABLE), stopped(None), "Stopped."])
    s = chat(proj)
    m.replies[1] = stopped(s)
    ask(s, m, "a table of the branches")
    assert (proj / "sales.csv").is_file()
    assert told(s, m, "give me what you have") == ""


def _cp(tmp_path, name="one"):
    from meshpool_harness.checkpoints import Checkpoints
    root = tmp_path / "folder"
    root.mkdir(exist_ok=True)
    return root, Checkpoints(str(root), tmp_path / name, mode="journal", shared=tmp_path / "shared")


def _turn(cp, write, end=True):
    cp.begin_turn("t")
    with cp.tool("bash", {}):
        write()
    if end:
        cp.end_turn()


def _named(cp):
    return cp.changed_since(DS.FILES)


def test_after_a_crash_nothing_is_said_about_the_file_that_was_being_written(tmp_path):
    root, cp = _cp(tmp_path)
    f = root / "a.csv"
    _turn(cp, lambda: f.write_text("1"), end=False)
    f.write_text("1, and the rest the script wrote after the app was killed")
    _, again = _cp(tmp_path)
    again.begin_turn("continue")
    assert _named(again) == []
    with again.tool("bash", {}):
        f.write_text("2")
    again.end_turn()
    f.write_text("3")
    assert _named(again) == [("a.csv", True)], "once written again it is known again"


def test_a_file_undo_could_not_take_back_is_still_the_chats_own(tmp_path, monkeypatch):
    """Excel held the file during Undo: it keeps the text of the turn that is gone from the list."""
    from meshpool_harness import winlock
    root, cp = _cp(tmp_path)
    a, b = root / "a.csv", root / "b.csv"
    _turn(cp, lambda: (a.write_text("1"), b.write_text("1")))
    _turn(cp, lambda: (a.write_text("2"), b.write_text("2")))
    monkeypatch.setattr(winlock, "held", lambda p: str(p).endswith("a.csv"))
    with pytest.raises(ValueError):
        cp.revert_to_before(2)
    assert _named(cp) == []
    cp.revert_to_before(2)
    assert (a.read_text(), b.read_text()) == ("2", "1") and _named(cp) == []
    a.write_text("their own")
    assert _named(cp) == [("a.csv", True)]


@pytest.mark.parametrize("rule", ["*.csv\n", ""])
def test_a_file_undo_does_not_track_is_not_named_nor_one_deleted_by_the_chat(tmp_path, rule):
    root, cp = _cp(tmp_path)
    (root / ".gitignore").write_text(rule, encoding="utf-8")
    f = root / "a.csv"
    _turn(cp, lambda: f.write_text("1"))
    if not rule:
        _turn(cp, f.unlink)
    f.write_text("theirs")
    assert _named(cp) == []


@pytest.mark.parametrize("name", FILES)
def test_the_message_sent_again_names_the_file_the_page_said_it_kept(made, proj, name):  # noqa: F811
    """Try again under a reply: back to before the message, then the same message again."""
    s, m = made(name)
    by_hand(proj / name)
    theirs = (proj / name).read_bytes()
    got = s.rewind(next(i for i, e in enumerate(s.events) if e.get("type") == "user"))
    assert got["undo"]["kept"] == [name] and (proj / name).read_bytes() == theirs
    line = told(s, m, "Please make what we talked about")
    assert name in line and "as it is now" in line, line


@pytest.mark.parametrize("then", ["Try again", "Undo to the first message"])
def test_a_file_kept_by_undo_because_the_person_changed_it_is_named(tmp_path, then):
    """The page says "Kept as it is: sales.csv, because it changed after the agent's edit". The next message went without a word of it and
    the writer ran its script again over the person's figure."""
    root, cp = _cp(tmp_path)
    a, b = root / "first.csv", root / "sales.csv"
    _turn(cp, lambda: a.write_text("1"))
    _turn(cp, lambda: (b.write_text("Asyut,1500"), (root / "same.csv").write_text("1")))
    b.write_text("Asyut,1400")
    assert cp.revert_to_before(2 if then == "Try again" else 1)["kept"] == ["sales.csv"]
    assert _named(cp) == [("sales.csv", True)]
    _, again = _cp(tmp_path)
    assert _named(again) == [("sales.csv", True)], "after a restart too"
    _turn(again, lambda: b.write_text("Asyut,1400\nQena,900"))
    assert _named(again) == [], "the chat has worked on it since: it is the chat's own again"
    b.write_text("Asyut,1300")
    assert _named(again) == [("sales.csv", True)]
    again.revert_to_before(again.turns()[-1]["n"])
    assert _named(again) == [("sales.csv", True)]


def test_a_file_kept_by_undo_is_named_only_while_it_is_the_persons(tmp_path):
    root, cp = _cp(tmp_path)
    f = root / "sales.csv"
    _turn(cp, lambda: f.write_text("1500"))
    f.write_text("1400")
    cp.revert_to_before(1)
    f.write_text("1500")
    assert _named(cp) == [], "what the chat had left"
    f.unlink()
    assert _named(cp) == []
    _turn(cp, lambda: f.write_text("1600"), end=False)              # the app is killed while the script writes on
    f.write_text("1600, and the rest")
    _, again = _cp(tmp_path)
    again.begin_turn("continue")
    assert _named(again) == []


def test_only_the_rights_of_a_file_changed(tmp_path):
    root, cp = _cp(tmp_path)
    f = root / "a.csv"
    _turn(cp, lambda: f.write_text("1"))
    f.chmod(0o600)
    assert _named(cp) == []


def test_two_chats_at_work_in_one_folder(tmp_path):
    """The record of a step holds what the other chat wrote during it: such a file is not surely this chat's."""
    root, one = _cp(tmp_path)
    _, two = _cp(tmp_path, "two")
    mine, other = root / "mine.csv", root / "other.csv"
    one.begin_turn("t")
    two.begin_turn("t")
    with one.tool("bash", {}):
        with two.tool("bash", {}):
            mine.write_text("1")
            other.write_text("1")
    one.end_turn()
    two.end_turn()
    mine.write_text("2")
    other.write_text("2")
    assert sorted(_named(one)) == [("mine.csv", False), ("other.csv", False)]


def test_of_two_chats_files_only_the_one_this_chat_speaks_of_is_named(proj):  # noqa: F811
    from tests.test_look_review import agent
    a, _ = agent(proj)
    a.checkpoint = type("Cp", (), {"changed_since": lambda self, kinds: [("مبيعات.csv", False), ("other.csv", False)]})()
    a.messages.append({"role": "assistant", "content": None, "tool_calls": [
        {"id": "1", "type": "function", "function": {"name": "bash", "arguments": '{"command": "python3 make.py > \\u0645\\u0628\\u064a\\u0639\\u0627\\u062a.csv"}'}}]})
    line = a._changed_outside()
    assert "مبيعات.csv" in line and "other.csv" not in line


# ---------- p8: others of the same kind ----------------------------------------------------------------------------------------
@pytest.mark.parametrize("newer", ["تكاليف الفروع.xlsx", "Model.XLSM", "minutes.md", "Board pack.pdf"])
def test_also_these_newer_files(proj, monkeypatch, newer):  # noqa: F811
    said = note(monkeypatch, proj, ["Board.pptx", newer])
    assert f'"{newer}"' in said and IT not in said and "under the same name, and keep the look" in said


@pytest.mark.parametrize("left", ["~$Costs.xlsx", ".~lock.Costs.xlsx", "chart data.json", "index.html"])
def test_these_are_no_newer_work(proj, monkeypatch, left):  # noqa: F811
    assert IT in note(monkeypatch, proj, ["Board.pptx", left])


def test_a_scratch_table_outside_the_folder_is_no_newer_work(proj, monkeypatch, tmp_path):  # noqa: F811
    make_deck(proj / "Board.pptx", TITLES)
    os.utime(proj / "Board.pptx", (1000, 1000))
    (tmp_path / "scratch.csv").write_text("1", encoding="utf-8")
    from tests.test_deck_state_followup import _own
    assert IT in _own(monkeypatch, proj, "make it shorter", [proj / "Board.pptx", tmp_path / "scratch.csv"])[0]


def test_a_deck_changed_after_the_workbook_is_it_again(made, proj):  # noqa: F811
    s, m = made("Board.pptx", "November.xlsx")
    os.utime(proj / "Board.pptx", (1000, 1000))
    m.replies[:] = [runs(DECK.replace("Cash is fine until June", "Cash is fine until May"), "r2"), "Changed it."]
    ask(s, m, "the second slide: until May")
    assert IT in ask(s, m, "make it shorter")


def test_the_words_that_are_taken_out_are_still_in_the_note():
    """note() swaps one sentence of MADE; when MADE is written anew, this says so."""
    assert DS.MADE.count(DS.IT) == 1 and IT in DS.IT and IT not in DS.NOT_IT


def test_their_own_deck_and_one_of_the_engine_read_as_before(proj):  # noqa: F811
    make_deck(proj / "Board.pptx", TITLES)
    for how in ("sent", "engine"):
        assert "Costs.xlsx" not in DS.note(str(proj / "Board.pptx"), proj, "", how, newer="Costs.xlsx")
