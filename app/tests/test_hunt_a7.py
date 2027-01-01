"""Found in use, 1 January 2027, seventh round: what a chat has read and somebody changed since, figures of long tables, a colleague's
files at the end of a turn, Plan first, a drive that goes away. Scripted replies, invented papers, no network."""
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_look_review import _env, agent, proj  # noqa: E402,F401


# ---------- a file the chat only read ----------------------------------------------------------------------------------------------------------
def _offer(path, price, more=""):
    from docx import Document
    d = Document()
    d.add_paragraph(f"Dinner for 120 guests, EUR {price} a head.{more}")
    d.save(path)


class Chat:
    def __init__(self, root, monkeypatch):
        from meshpool_harness import config as C
        from meshpool_harness.agent import core, office_mcp_server as OS
        from meshpool_harness.checkpoints import Checkpoints
        monkeypatch.setattr(core, "SESSIONS", C.runs_dir() / "sessions")
        self.root, self.os = root, OS
        self.a, self.said = agent(root)
        self.a.dir.mkdir(parents=True, exist_ok=True)
        self.a.checkpoint = Checkpoints(str(root), self.a.dir / "checkpoints", mode="journal")
        monkeypatch.setenv("MESHPOOL_PROJECT", str(root))
        monkeypatch.setenv("MH_CHAT_ID", self.a.id)
        monkeypatch.chdir(root)

    def read(self, name):
        text, failed = self.os.read_document(str(name))
        assert not failed, text

    def note(self):
        return self.a._changed_outside()


@pytest.fixture()
def chat(proj, monkeypatch):  # noqa: F811
    return Chat(proj, monkeypatch)


def test_a_price_somebody_changed_since_the_chat_read_it_is_read_again(chat):
    _offer(chat.root / "Offer Lund.docx", 38)
    chat.read("Offer Lund.docx")
    assert chat.note() == ""
    _offer(chat.root / "Offer Lund.docx", 41)
    said = chat.note()
    assert '"Offer Lund.docx" was changed since you last read it' in said and "Read it again" in said
    chat.read("Offer Lund.docx")
    assert chat.note() == ""


def test_nothing_is_said_of_a_plain_save_a_deleted_or_an_unread_file(chat):
    for n in ("a.docx", "b.docx", "c.docx"):
        _offer(chat.root / n, 38)
    chat.read("a.docx")
    chat.read("b.docx")
    time.sleep(0.01)
    _offer(chat.root / "a.docx", 38)
    (chat.root / "b.docx").unlink()
    _offer(chat.root / "c.docx", 50)
    assert chat.note() == ""


@pytest.mark.parametrize("tool", ["write_file", "bash"])
def test_what_the_chat_wrote_itself_is_not_said_to_be_old(chat, tool):
    f = chat.root / "prices.csv"
    f.write_text("dinner,38\n")
    chat.read("prices.csv")
    cp = chat.a.checkpoint
    cp.begin_turn("put it up")
    with cp.tool(tool, {"path": str(f), "command": "sed -i s/38/41/ prices.csv"}):
        f.write_text("dinner,41\n")
    cp.end_turn()
    assert chat.note() == ""
    f.write_text("dinner,455\n")                       # and now somebody else did: one line, not two
    assert "after you last wrote it" in chat.note() and "last read" not in chat.note()


def test_a_write_that_changed_nothing_leaves_the_file_a_read_one(chat):
    f = chat.root / "prices.csv"
    f.write_text("dinner,38\n")
    chat.read("prices.csv")
    cp = chat.a.checkpoint
    cp.begin_turn("put it up")
    with cp.tool("edit", {"path": str(f)}):
        pass                                           # the words to replace were not there
    cp.end_turn()
    f.write_text("dinner,41\n")
    assert "last read" in chat.note()


def test_a_file_outside_the_folder_is_named_with_its_place_and_several_together(chat, tmp_path, monkeypatch):
    far = tmp_path / "عروض 2027"
    far.mkdir()
    monkeypatch.setattr(chat.os, "_readable", lambda p: True)
    for f in (far / "Offer.docx", chat.root / "b.docx"):
        _offer(f, 38)
        chat.read(f)
        _offer(f, 41)
    said = chat.note()
    assert str(far / "Offer.docx") in said and '"b.docx"' in said and "were changed since you last read them" in said


def test_two_hundred_files_and_no_record_cost_nothing(chat):
    from meshpool_harness import seen_files as SF
    assert chat.note() == ""                           # no seen.json
    for i in range(200):
        f = chat.root / f"f{i}.csv"
        f.write_text("1")
        SF.note(chat.a.id, f)
        f.write_text("2,3")
    t = time.monotonic()
    assert "and 195 more" in chat.note() and time.monotonic() - t < 1.5
    (chat.a.dir / "seen.json").write_text("{broken")
    assert chat.note() == ""


# ---------- the figures of a long table ----------------------------------------------------------------------------------------------------------
def _table(path, prices):
    rows = [["item", "note", "price"], *(["Oak", f"row\n{i}", v] for i, v in enumerate(prices))]
    if path.suffix == ".xlsx":
        import openpyxl
        wb = openpyxl.Workbook()
        two = wb.create_sheet("Two")
        for i, r in enumerate(rows):
            (wb.active if i < 300 else two).append(r)
        wb.save(path)
        return
    import csv
    import io
    out = io.StringIO()
    german = path.stem == "Preise"
    csv.writer(out, delimiter=";" if german else ",").writerows([[x if not german or isinstance(x, str) else f"{x:.2f}".replace(".", ",") for x in r] for r in rows])
    path.write_bytes(("الصنف من المخزن\n" * path.stem.startswith("ar") + out.getvalue()).encode({"ar1256": "cp1256", "ar16": "utf-16"}.get(path.stem, "utf-8")))


def _asked(root, name, answer, monkeypatch):
    import types

    from meshpool_harness.agent import work_rule as WR
    monkeypatch.setattr(WR, "_off", lambda a: False)
    monkeypatch.setattr(WR, "_named", lambda a: [name])
    monkeypatch.setattr(WR, "_calls", lambda a, s: [1])
    a = types.SimpleNamespace(messages=[{"role": "user", "content": "Prices?"}], root=str(root), ws=types.SimpleNamespace(turn_files=None),
                              _turn_ask_is_own=lambda g: True)
    return WR.not_there(a, {}, answer)


@pytest.mark.parametrize("name", ["prices.csv", "Preise.csv", "ar1256.csv", "ar16.csv", "prices.xlsx", "prices.tsv"])
def test_the_figures_of_a_table_of_600_rows_are_checked_to_its_last_row(tmp_path, monkeypatch, name):
    prices = [round(1000 + (i * 7919 % 6000) + (i % 97) / 100, 2) for i in range(600)]
    if name.endswith(".tsv"):
        (tmp_path / name).write_text("item\tprice\n" + "\n".join(f"Oak\t{v}" for v in prices))
    else:
        _table(tmp_path / name, prices)
    say = (lambda v: f"{v:,.2f} €".translate(str.maketrans(",.", ".,"))) if name == "Preise.csv" else (lambda v: f"EUR {v:,.2f}")
    assert _asked(tmp_path, name, "\n".join(f"- Oak: {say(v)}" for v in prices[-40:]), monkeypatch) == []
    assert _asked(tmp_path, name, "- Oak: " + say(8123.45), monkeypatch) == [say(8123.45).removesuffix(" €")]


def test_all_600_items_is_no_invented_figure(tmp_path, monkeypatch):
    _table(tmp_path / "prices.csv", [5000 + i for i in range(600)])
    assert _asked(tmp_path, "prices.csv", "The list has 600 items.", monkeypatch) == []


def test_a_table_too_long_to_check_costs_no_time_and_doubts_nothing(tmp_path, monkeypatch):
    (tmp_path / "prices.csv").write_text("item,price\n" + "\n".join(f"Oak,{i}.5" for i in range(20000)))
    t = time.monotonic()
    assert _asked(tmp_path, "prices.csv", "- Oak: EUR 987,654.32", monkeypatch) == [] and time.monotonic() - t < 2


def test_the_total_and_the_mean_of_a_long_column_follow_from_it(tmp_path, monkeypatch):
    prices = [round(1900 + i / 7, 2) for i in range(600)]                # some look like years
    _table(tmp_path / "prices.csv", prices)
    said = f"- Total: EUR {sum(prices):,.2f}\n- On average: EUR {sum(prices) / 600:,.2f}"
    assert _asked(tmp_path, "prices.csv", said, monkeypatch) == []


# ---------- a colleague's file at the end of a turn -------------------------------------------------------------------------------------------------
def _off_slide(path, note=""):
    from pptx import Presentation
    from pptx.util import Inches
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[6])
    s.shapes.add_textbox(Inches(9), Inches(1), Inches(4), Inches(1)).text_frame.text = "Logo Orda " + note
    p.save(path)


def _faults(chat, t0):
    chat.a._office_direct = lambda: True
    chat.a._asked_text = "when is the Lund wedding?"
    chat.a.messages = [{"role": "user", "content": "when is the Lund wedding?"}]
    told = chat.a._terms_fault({"t0": t0}, "On 12 June 2027.")
    from meshpool_harness import office_finish as OF
    gate = OF.changed(chat.root, t0, not_ours=lambda p: chat.a._not_ours(p, t0))
    return told, gate


def _begin(chat):
    chat.a.checkpoint.begin_turn("when is the Lund wedding?")
    return time.time()


def test_a_deck_a_colleague_saves_during_the_turn_is_not_the_turns_to_repair(chat):
    t0 = _begin(chat)
    _off_slide(chat.root / "Orda pitch.pptx")
    assert _faults(chat, t0) == ("", [])


@pytest.mark.parametrize("how", ["script", "renamed by meshpool", "no record", "program in the background", "a Word job between two steps"])
def test_a_deck_of_the_turn_itself_is_checked_as_before(chat, how):
    cp = chat.a.checkpoint
    if how == "no record":
        chat.a.checkpoint, t0 = None, time.time()
        _off_slide(chat.root / "Plan.pptx")
    else:
        t0 = _begin(chat)
        if how == "a Word job between two steps":
            from meshpool_harness.agent import office_jobs as OJ
            job = OJ.scratch_root(chat.a.id) / "20270101-document-ab"
            job.mkdir(parents=True)
            _off_slide(chat.root / "Plan.pptx")
            (job / "job.json").write_text('{"started": %f}' % time.time())
            (job / "delivered.json").write_text('{"files": ["%s"]}' % (chat.root / "Plan.pptx"))
        elif how == "program in the background":
            cp.window_open()
            _off_slide(chat.root / "Plan.pptx")
        else:
            with cp.tool("bash", {"command": "python make.py"}):
                _off_slide(chat.root / ("Plan.pptx" if how == "script" else "deck.pptx"))
            if how != "script":
                (chat.root / "deck.pptx").rename(chat.root / "Plan.pptx")
    told, gate = _faults(chat, t0)
    assert "Plan.pptx slide 1" in told and gate == ["Plan.pptx"]


@pytest.mark.parametrize("cmd", [
    "(sleep 2; python make.py Plan.pptx) >/dev/null 2>&1 & echo started", "python make.py Plan.pptx &", "nohup python make.py > log.txt 2>&1",
    "setsid python make.py", "python make.py & disown", "bash -lc 'python make.py &'", "cat > make.py <<'PY'\nx = 1\nPY\npython make.py &",
    'cmd /c start "" python make.py', 'start "" /b python make.py', "powershell -Command \"Start-Process python -ArgumentList make.py\"",
    "pwsh -c \"Start-Job { python make.py }\"", "$p = Start-Process python make.py -PassThru"])
@pytest.mark.parametrize("tool", ["bash", "exec_command", "bash_many", "shell"])
def test_a_deck_that_a_program_left_running_saves_later_is_checked(chat, cmd, tool):
    t0, cp = _begin(chat), chat.a.checkpoint
    with cp.tool(tool, {"bash": {"command": cmd}, "exec_command": {"cmd": cmd}, "bash_many": {"commands": ["ls", cmd]},
                        "shell": {"command": ["bash", "-lc", cmd]}}[tool]):
        pass
    with cp.tool("bash", {"command": "ls"}):
        pass
    _off_slide(chat.root / "Plan.pptx")
    told, gate = _faults(chat, t0)
    assert "Plan.pptx slide 1" in told and gate == ["Plan.pptx"]
    cp.end_turn()
    assert not cp.turns()[0]["changed"]                # Undo still leaves it alone: it may be somebody else's
    t0 = _begin(chat)                                  # the next turn starts anew
    _off_slide(chat.root / "Orda pitch.pptx")
    assert "Orda pitch.pptx" not in _faults(chat, t0)[1]


@pytest.mark.skipif(os.name == "nt", reason="POSIX shell commands")
@pytest.mark.parametrize("cmd", ["(sleep 1.5; cp made.bin Plan.pptx) >/dev/null 2>&1 & echo started", "sh start.sh"])
def test_a_deck_that_lands_between_two_steps_is_checked(chat, cmd):
    import json
    _off_slide(chat.root / "made.pptx")
    (chat.root / "made.pptx").rename(chat.root / "made.bin")
    (chat.root / "start.sh").write_text("(sleep 1.5; cp made.bin Plan.pptx) &\necho started\n")          # the command doesn't say it
    t0 = _begin(chat)
    for c in (cmd, "ls"):
        out = chat.a._run_tool_raw({"id": c, "function": {"name": "shell", "arguments": json.dumps({"command": ["bash", "-c", c]})}})
        assert "ERROR" not in out and (c == "ls" or "started" in out), out
    assert not (chat.root / "Plan.pptx").exists()
    for _ in range(100):
        if (chat.root / "Plan.pptx").exists():
            break
        time.sleep(0.05)
    time.sleep(0.2)
    told, gate = _faults(chat, t0)
    assert "Plan.pptx slide 1" in told and gate == ["Plan.pptx"]


@pytest.mark.parametrize("cmd", [
    "python make.py 2>&1 | tail -3 && ls &> log.txt", "echo 'R & D'; grep \"a & b\" notes.txt", "cat nohup.out", "npm start", "ls |& cat",
    "python - <<'PY'\nd = df[(df.a > 1) & (df.b < 2)]\nPY", 'cmd /c "dir & type a.txt"', "powershell -Command \"& python make.py\"",
    "start /wait python make.py", "powershell -Command \"Start-Process python make.py -Wait\""])
def test_a_command_that_leaves_nothing_running_keeps_a_colleagues_deck_out(chat, cmd):
    t0 = _begin(chat)
    with chat.a.checkpoint.tool("bash", {"command": cmd}):
        pass
    _off_slide(chat.root / "Orda pitch.pptx")
    assert _faults(chat, t0) == ("", [])


def test_a_deck_only_renamed_or_changed_by_somebody_after_the_turn_wrote_it_is_left(chat):
    _off_slide(chat.root / "Old.pptx")
    os.utime(chat.root / "Old.pptx", (1, 1))
    t0 = _begin(chat)
    with chat.a.checkpoint.tool("bash", {"command": "cp Old.pptx New.pptx; rm Old.pptx; python make.py"}):
        (chat.root / "New.pptx").write_bytes((chat.root / "Old.pptx").read_bytes())
        (chat.root / "Old.pptx").unlink()
        _off_slide(chat.root / "Made.pptx")
    _off_slide(chat.root / "Made.pptx", "by Paul")
    told, gate = _faults(chat, t0)
    assert told == "" and gate == ["New.pptx"]


def test_a_colleagues_figure_is_not_called_untraced_under_another_answer(chat, monkeypatch):
    import openpyxl

    from meshpool_harness.agent import honesty as H
    def book(name, van):
        wb = openpyxl.Workbook()
        wb.active.append(["Van", van])
        wb.save(chat.root / name)
    seen = []
    monkeypatch.setattr(H, "verify_turn", lambda root, files, *a, **k: seen.extend(Path(f).name for f in files) or {"line": "", "result": {}, "figures": 0})
    t0 = _begin(chat)
    book("Budget 2027.xlsx", 990)
    with chat.a.checkpoint.tool("bash", {"command": "python make.py"}):
        book("Mine.xlsx", 41)
    chat.a.messages = [{"role": "user", "content": "take the line out"}]
    chat.a._claims_gate({"t0": t0, "msg0": 0}, "It is out.")
    assert seen == ["Mine.xlsx"]


def test_one_figure_is_it_and_the_line_under_the_reply_still_knows_the_sentence():
    from meshpool_harness import checks as CK
    from meshpool_harness.agent import honesty as H
    one = [{"file": "B.xlsx", "line": "Van, 990", "id": 1}]
    for bad, lang, words in ((one, "en", "so make sure of it before"), (one * 2, "en", "so make sure of them before"),
                             (one, "ar", "فتأكد منه قبل"), (one * 2, "ar", "فتأكد منها قبل")):
        said = H.compare_reply({"status": "checked", "unsupported": bad}, "Done.", lang=lang)
        assert words in said and CK._FLAGGED.search(said)


# ---------- Plan first, and a drive that goes away ---------------------------------------------------------------------------------------------------
PLAN = "1. Read her last letter.\n2. Write five questions.\n3. Saved as `Call checklist.docx`."


def test_a_plan_that_names_its_file_is_not_told_to_make_it(chat):
    _begin(chat)
    chat.a.messages = [{"role": "user", "content": "Make a one-page checklist for the phone call"}]
    chat.a.plan = True
    assert chat.a._claimed_not_there({}, PLAN, False) == []
    chat.a.plan = False                                # the plan was accepted, and the file is not there
    assert chat.a._claimed_not_there({}, "Saved as `Call checklist.docx`.", False) == ["Call checklist.docx"]


def _page_turn(root, tmp_path, plan, reply, gone=False):
    import threading
    import types

    from meshpool_harness.ui import agent_api as A
    s, sent = A.Session.__new__(A.Session), []
    s.__dict__.update(lock=threading.RLock(), workdir=str(root), kind="chat", id="x", cp=None, _fs_mark={}, _turn_t0=time.time(),
                      agent=types.SimpleNamespace(_folder_gone=gone),
                      events=[{"type": "user", "text": "Make a checklist", "plan": plan}, {"type": "assistant", "text": reply}])
    s.attachments_dir, s.emit = lambda *a, **k: tmp_path / "att", sent.append
    s._deliver_files()
    return [e["missing"] for e in sent if e["type"] == "files"]


def test_the_page_says_nothing_of_a_missing_file_under_a_plan(tmp_path):
    root = tmp_path / "w"
    root.mkdir()
    assert _page_turn(root, tmp_path, False, "Saved as `Call checklist.docx`.") == [["Call checklist.docx"]]
    assert _page_turn(root, tmp_path, True, PLAN) == []


@pytest.mark.parametrize("how, away", [("drive", True), ("drive, its empty folder stays", True), ("renamed by the person", False),
                                       ("one gone, one made", False), ("deleted as asked", False), ("moved as asked", False), ("empty at the start", False),
                                       ("no record", False), ("still there", False)])
def test_nothing_is_made_again_when_the_folders_drive_went_away(chat, how, away):
    f = chat.root / "Budget 2027.xlsx"
    if how != "empty at the start":
        f.write_text("x")
    chat.a._begin_turn_state()
    _begin(chat)
    cp = chat.a.checkpoint
    if how == "empty at the start":
        with cp.tool("bash", {"command": "python make.py"}):
            f.write_text("x")
        f.unlink()
    elif how in ("deleted as asked", "moved as asked"):
        with cp.tool("bash", {"command": "rm *.xlsx"}):
            f.rename(chat.root.parent / "b.xlsx") if "moved" in how else f.unlink()
    elif how == "drive":
        chat.root.rename(chat.root.parent / "unplugged")
    elif how == "renamed by the person":
        f.rename(chat.root / "Budget 2028.xlsx")
    elif how != "still there":
        f.unlink()
    if how == "one gone, one made":
        with cp.tool("bash", {"command": "python make.py"}):
            _offer(chat.root / "Report.docx", 38)
    if how == "no record":
        chat.a.checkpoint = None
    chat.a.messages = [{"role": "user", "content": "raise the van"}, {"role": "assistant", "content": "I saved Budget 2027.xlsx."}]
    assert chat.a._folder_away() is away
    back, said = chat.a._finish_faults({"t0": time.time(), "msg0": 0}, "I saved Budget 2027.xlsx.", {}, False)
    if away:
        assert not back and "connect it again" in said and len(chat.a.messages) == 2
    else:
        assert "connect it again" not in said


def test_a_deck_of_the_turn_is_checked_when_the_person_renames_the_only_other_file(chat):
    f = chat.root / "Notes.docx"
    f.write_text("x")
    chat.a._begin_turn_state()
    _begin(chat)
    t0 = time.time()
    with chat.a.checkpoint.tool("bash", {"command": "python make.py"}):
        _off_slide(chat.root / "Plan.pptx")
    f.rename(chat.root / "Notes old.docx")
    chat.a._office_direct = lambda: True
    chat.a._asked_text = "make the plan deck"
    chat.a.messages = [{"role": "user", "content": "make the plan deck"}]
    back, _ = chat.a._finish_faults({"t0": t0, "msg0": 0}, "Saved Plan.pptx.", {}, False)
    assert back and "past the edge of the slide" in chat.a.messages[-1]["content"]


def test_the_page_offers_to_make_nothing_when_the_drive_went_away(tmp_path):
    root = tmp_path / "w"
    root.mkdir()
    assert _page_turn(root, tmp_path, False, "Saved as `Budget 2027.xlsx`.") == [["Budget 2027.xlsx"]]
    assert _page_turn(root, tmp_path, False, "Saved as `Budget 2027.xlsx`.", gone=True) == []


# ---------- "build the deck" after an edit that failed -----------------------------------------------------------------------------------------------
TWO = "In Plan 2027.pptx change the title of slide 3, and raise the van to 900 in the budget"


@pytest.mark.parametrize("asked, there, changed, noted", [
    (TWO, ["Plan 2027.pptx"], "Plan 2027.pptx", False),
    (TWO, ["Plan 2027.pptx", "Old.pptx"], "Old.pptx", True),
    (TWO, [], "", True),                                                                                       # it is to be made
    ("Use Template.pptx and make me a new deck for the Q3 board meeting", ["Template.pptx"], "", True),
    ("Make a deck like Old pitch.pptx for Orda", ["Old pitch.pptx"], "", True),
    ("Make a deck for the board from Offer.docx", ["Offer.docx"], "Offer.docx", True)])
def test_a_deck_that_was_named_and_changed_is_not_to_be_built(chat, asked, there, changed, noted):
    import json
    for n in [*there, "Stock.xlsx"]:
        (chat.root / n).write_text("x")
    chat.a._begin_turn_state()                                              # the files were saved a moment before the turn
    if changed:
        os.utime(chat.root / changed, (time.time() + 1,) * 2)
    chat.a._asked_text, chat.a._user_said = asked, [asked]
    chat.a.messages = [{"role": "user", "content": asked}]
    said = chat.a._scope_note("edit_office_file", {"function": {"arguments": json.dumps({"path": "Stock.xlsx"})}})
    assert ("asked for a deck;" in said) is noted


@pytest.mark.parametrize("out", ["ERROR: no such cell", "ERROR (tool call failed): No space left on device"])
def test_no_word_of_a_change_after_a_step_that_failed(chat, monkeypatch, out):
    a = chat.a
    monkeypatch.setattr(a, "_guarded_tool_inner", lambda c, g, cut=False: out)
    monkeypatch.setattr(a, "_scope_note", lambda short, c: " CHANGED")
    call = {"id": "1", "function": {"name": "mcp__meshpool-office__edit_office_file", "arguments": "{}"}}
    assert "CHANGED" not in a._guarded_tool(call, {})
    out = "Changed Stock.xlsx"
    monkeypatch.setattr(a, "_guarded_tool_inner", lambda c, g, cut=False: out)
    assert "CHANGED" in a._guarded_tool(call, {})


# ---------- the data folder was moved ----------------------------------------------------------------------------------------------------------------
SID, HEX = "20261231-211731-e575", "0123456789ab"


@pytest.fixture
def moved(tmp_path, monkeypatch):
    """The present data folder, with this chat's attachments and its own folder in it, and the place they were at before (gone)."""
    from meshpool_harness import config as C
    new = tmp_path / "new home"
    monkeypatch.setenv("MESHPOOL_HOME", str(new))
    monkeypatch.delenv("MH_RUNS_DIR", raising=False)
    box = C.runs_dir() / "_uploads" / f"chat-{SID}"
    (new / "chats" / HEX).mkdir(parents=True)
    box.mkdir(parents=True)
    (box / "Till report.xlsx").write_text("x")
    return new, box


@pytest.mark.parametrize("old", ["/Volumes/Old disk/mesh pool", "/home/مريم/بيانات", r"C:\Users\Jane Doe\AppData\meshpool"])
def test_what_a_saved_chat_says_of_its_files_follows_the_data_folder(moved, old):
    import json

    from meshpool_harness import project_store as PS
    new, box = moved
    sep = "\\" if "\\" in old else "/"
    up = sep.join([old, "runs", "_uploads", f"chat-{SID}"])
    mine = sep.join([old, "chats", HEX])
    args = json.dumps({"path": up + sep + "Till report.xlsx", "cwd": mine})
    ask = f"See /docs and the rest.\n\nAttached files (in meshpool's attachments for this chat): {up}{sep}Till report.xlsx, {up}{sep}b.csv"
    data = {"workdir": str(new / "chats" / HEX), "messages": [
        {"role": "user", "content": ask}, {"role": "user", "content": [{"type": "text", "text": ask}]},
        {"role": "assistant", "content": f"Read {up}{sep}Till report.xlsx", "tool_calls": [{"function": {"name": "x", "arguments": args}}]}]}
    got = PS.moved_files(data, SID)["messages"]
    want = f"See /docs and the rest.\n\nAttached files (in meshpool's attachments for this chat): {box}{sep}Till report.xlsx, {box}{sep}b.csv"
    assert got[0]["content"] == want and got[1]["content"][0]["text"] == want
    assert got[2]["content"] == f"Read {box}{sep}Till report.xlsx"
    assert json.loads(got[2]["tool_calls"][0]["function"]["arguments"]) == {"path": f"{box}{sep}Till report.xlsx", "cwd": str(new / "chats" / HEX)}
    assert data["messages"][0]["content"] == ask                                   # the record itself is not written over


def test_nothing_else_in_a_saved_chat_is_touched(moved, tmp_path):
    from meshpool_harness import project_store as PS
    new, box = moved
    here, linked = tmp_path / "still here", tmp_path / "linked"
    (here / "runs" / "_uploads" / f"chat-{SID}").mkdir(parents=True)
    linked.symlink_to(new)
    for said in (f"{here}/runs/_uploads/chat-{SID}/a.csv", f"{linked}/runs/_uploads/chat-{SID}/a.csv", "/gone/runs/_uploads/chat-20261231-211731-ffff/a.csv",
                 f"/gone/runs/_uploads/chat-{SID}-2/a.csv", "/gone/chats/ffffffffffff/a.csv", "/gone/project/a.csv", f"the folder runs/_uploads/chat-{SID} is meshpool's",
                 f"cp /docs/a.txt sub/runs/_uploads/chat-{SID}/a.txt", f"{box}/Till report.xlsx"):
        data = {"workdir": "/gone/project", "messages": [{"role": "user", "content": said}]}
        assert PS.moved_files(data, SID) is data, said


def test_both_readers_of_a_saved_chat_give_the_new_place(moved, monkeypatch):
    from meshpool_harness import session_store as SS
    from meshpool_harness.agent import core as K
    from meshpool_harness.ui import agent_api as A
    new, box = moved
    monkeypatch.setattr(A, "SESSIONS", new / "runs" / "sessions")
    monkeypatch.setattr(K, "SESSIONS", new / "runs" / "sessions")
    ask = f"One page.\n\nAttached files (in meshpool's attachments for this chat): /old disk/runs/_uploads/chat-{SID}/Till report.xlsx"
    SS.write_snapshot(new / "runs" / "sessions" / SID, {"id": SID, "workdir": f"/old disk/chats/{HEX}", "harness": "meshpool-work", "created": 1, "updated": 1,
                                                        "messages": [{"role": "user", "content": ask}, {"role": "assistant", "content": "Done."}]})
    assert f"{box}/Till report.xlsx" in A._saved(SID)["messages"][0]["content"]
    a = K.Agent.resume(str(new / "chats" / HEX), SID, emit=lambda e: None)
    assert f"{box}/Till report.xlsx" in a.messages[1]["content"]


# ---------- a letter copied in a folder of many letters ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("how, whole", [("copied", True), ("copied and filled in", True), ("made by the chat", False), ("made, and one file cannot be read", True),
                                        ("made, and one is empty", False), ("made, and one has a password", False)])
def test_the_letterhead_of_a_copied_letter_stays_in_a_folder_of_many(tmp_path, monkeypatch, how, whole):
    import shutil

    import docx

    from test_hunt_a6 import Turn, _letter, _whole
    w = tmp_path / "Shared"
    w.mkdir()
    docx.Document().save(w / "a.docx")
    for i in range(60):
        shutil.copy(w / "a.docx", w / f"Minutes {i:02}.docx")
    if "cannot be read" in how:
        _letter(w / "b.docx")
        torn = (w / "b.docx").read_bytes()
        at = torn.index(b"word/document.xml") + 60
        (w / "b.docx").write_bytes(torn[:at] + b"\0" * 40 + torn[at + 40:])
    if "empty" in how:
        (w / "b.docx").write_bytes(b"")
    if "password" in how:                                                # a stand-in: the header of an encrypted file
        (w / "b.docx").write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 2000 + "EncryptedPackage".encode("utf-16-le"))
    if "copied" in how:
        _letter(w / "Zeta letter.docx")
        os.utime(w / "Zeta letter.docx", (time.time() - 900,) * 2)
    t = Turn(tmp_path, monkeypatch, "journal", "write the letter to the bank")

    def make():
        new = w / "Bank letter.docx"
        if "copied" not in how:
            return _letter(new)
        shutil.copy(w / "Zeta letter.docx", new)
        if "filled" in how:
            d = docx.Document(new)
            d.add_paragraph("Dear Ms Lund,")
            d.save(new)
    t.step("python make.py", make, "Saved Bank letter.docx")
    assert t.cards("Saved as Bank letter.docx.") == ["Bank letter.docx"]
    assert _whole(w / "Bank letter.docx") is whole


def test_reading_the_marks_of_a_folder_of_thousands_stops_in_time(tmp_path, monkeypatch):
    from engines.forge import brand_guard as G
    (tmp_path / "a.docx").write_bytes(b"PK")
    now = iter(range(0, 10_000))
    monkeypatch.setattr(time, "monotonic", lambda: next(now))
    assert G.marks([tmp_path / "gone.docx"] * 9000, secs=3)["all"] is False
    assert next(now) < 20
    assert G.marks([], secs=3)["all"] is True
