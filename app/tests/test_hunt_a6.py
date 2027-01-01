"""Found in use, 1 January 2027, sixth round: what a colleague does in the same folder while a chat works, commands of one's own, a
task whose folder moved, steps that could not save. Scripted replies, invented papers, no network."""
import io
import shutil
import sys
import threading
import time
from pathlib import Path

import pytest

from meshpool_harness.checkpoints import Checkpoints
from meshpool_harness.core import deliver as DL
from meshpool_harness.ui import agent_api as A

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_wf_ui018 import _fake_chat, app, page  # noqa: E402,F401


# ---------- a colleague's file, saved while a chat works in the folder -----------------------------------------------------------------------
def _letter(path):
    from docx import Document
    from docx.shared import Inches
    from PIL import Image
    png = io.BytesIO()
    Image.new("RGB", (30, 10), "navy").save(png, "PNG")
    d = Document()
    d.sections[0].header.paragraphs[0].text = "Deloitte | Audit 2026"
    d.sections[0].footer.paragraphs[0].add_run().add_picture(png, width=Inches(1))
    d.add_paragraph("The cash book agrees with the bank.")
    d.save(path)


def _whole(path) -> bool:
    from docx import Document
    s = Document(path).sections[0]
    return "Deloitte" in s.header.paragraphs[0].text and bool(s.footer._element.xpath(".//pic:pic"))


class Turn:
    """One turn of a chat in a shared folder, up to the cards under its answer. mode: how Undo keeps its record, None for no Undo."""

    def __init__(self, tmp_path, monkeypatch, mode, asked="when is the Lund wedding?"):
        from engines.forge import brand, units
        monkeypatch.setattr(brand, "active", lambda: {})
        monkeypatch.setattr(units, "user_words", lambda: "")
        monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "mh"))
        self.w = tmp_path / "Shared"
        self.w.mkdir(exist_ok=True)
        self.cp = Checkpoints(str(self.w), tmp_path / "cp", mode=mode, shared=tmp_path / "s") if mode else None
        self.s, self.sent, self.mode = A.Session.__new__(A.Session), [], mode
        self.s.__dict__.update(lock=threading.RLock(), workdir=str(self.w), kind="chat", id="x", cp=self.cp, _fs_mark=DL.snapshot(self.w),
                               _turn_t0=time.time(), events=[{"type": "user", "text": asked, "t": time.time()}])
        self.s.attachments_dir, self.s.emit = lambda *a, **k: tmp_path / "att", self.sent.append
        if self.cp:
            self.cp.begin_turn(asked)

    def step(self, summary, do, output="", name="bash"):
        n = len(self.s.events)
        self.s.events.append({"type": "tool_start", "id": n, "name": name, "summary": summary, "t": time.time()})
        if self.mode == "journal":
            with self.cp.tool(name, {"command": summary}):
                do()
        else:
            do()
        self.s.events.append({"type": "tool_end", "id": n, "name": name, "ok": True, "output": output, "t": time.time()})
        time.sleep(0.25)                             # the next file is clearly after the step

    def cards(self, reply="On 12 June 2027."):
        self.s.events.append({"type": "assistant", "text": reply, "t": time.time()})
        self.s._deliver_files()
        return sorted(f["name"] for e in self.sent if e["type"] == "files" for f in e["files"])


@pytest.mark.parametrize("mode", ["journal", "scan", None])
def test_a_letter_a_colleague_saves_meanwhile_stays_as_it_is(tmp_path, monkeypatch, mode):
    t = Turn(tmp_path, monkeypatch, mode)
    t.step("cat guests.csv", lambda: None, "Lund, 12 June")
    _letter(t.w / "Audit letter.docx")
    assert t.cards() == [] and _whole(t.w / "Audit letter.docx")


@pytest.mark.parametrize("mode", ["journal", "scan", None])
def test_a_letter_the_chat_made_is_cleaned_and_has_its_card_beside_a_colleagues(tmp_path, monkeypatch, mode):
    t = Turn(tmp_path, monkeypatch, mode, "write the letter to the bank")
    t.step("python make.py", lambda: _letter(t.w / "Bank letter.docx"), "Saved Bank letter.docx")
    _letter(t.w / "Audit letter.docx")
    assert t.cards("The letter is ready.") == ["Bank letter.docx"]
    assert _whole(t.w / "Audit letter.docx") and not _whole(t.w / "Bank letter.docx")


def test_a_file_a_script_made_without_a_word_counts_as_the_chats(tmp_path, monkeypatch):
    t = Turn(tmp_path, monkeypatch, "journal", "write the letter to the bank")
    t.step("python make.py", lambda: _letter(t.w / "Bank letter.docx"))
    assert t.cards("It is ready.") == ["Bank letter.docx"] and not _whole(t.w / "Bank letter.docx")


def test_an_outside_agents_silent_script_still_gets_its_card(tmp_path, monkeypatch):
    t = Turn(tmp_path, monkeypatch, "scan", "write the letter to the bank")
    t.step("python make.py", lambda: _letter(t.w / "Bank letter.docx"))
    assert t.cards("It is ready.") == ["Bank letter.docx"]
    assert _whole(t.w / "Bank letter.docx")          # no step says who wrote it: shown, and not changed


def test_a_letter_the_chat_wrote_and_a_colleague_saved_again_stays_as_he_left_it(tmp_path, monkeypatch):
    t = Turn(tmp_path, monkeypatch, "journal", "write the letter to the bank")
    t.step("python make.py", lambda: (t.w / "Bank letter.docx").write_bytes(b"draft"), "Saved Bank letter.docx")
    _letter(t.w / "Bank letter.docx")
    assert t.cards("The letter is ready.") == ["Bank letter.docx"] and _whole(t.w / "Bank letter.docx")


def test_a_letter_the_chat_only_put_in_another_folder_stays_as_it_is(tmp_path, monkeypatch):
    (tmp_path / "Shared" / "Received").mkdir(parents=True)
    old = tmp_path / "Shared" / "From the auditor.docx"
    _letter(old)
    t = Turn(tmp_path, monkeypatch, "journal", "put the auditor's letter with the others")
    t.step("cp and rm", lambda: (shutil.copy(old, t.w / "Received" / "Audit 2026.docx"), old.unlink()))
    assert t.cards("It is there.") == ["Audit 2026.docx"] and _whole(t.w / "Received" / "Audit 2026.docx")


# ---------- a chat that goes from an outside agent to meshpool's own, and back --------------------------------------------------------------
def _moved(tmp_path, monkeypatch, mode, before=lambda s: None, after=lambda s: None):
    """A chat of the folder that changes its agent; then another chat there edits a file, alone, and takes it back."""
    from meshpool_harness import harnesses as HR
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "mh"))
    for holder in (A, __import__("meshpool_harness.agent.core", fromlist=["x"])):
        monkeypatch.setattr(holder, "SESSIONS", tmp_path / "runs" / "sessions")
    w, outside = tmp_path / "Shared", {"id": "stub", "name": "Stub", "type": "acp", "ready": True, "available": True}
    w.mkdir()
    (w / "Offer.docx").write_bytes(b"one")

    class Stub:
        def __init__(self, *a, **k):
            self.events, self.model = [], None
        save = close = lambda self: None
    monkeypatch.setattr(A, "ACPAgent", Stub)
    get = HR.get
    monkeypatch.setattr(HR, "get", lambda hid, *a: outside if hid == "stub" else get(hid, *a))
    monkeypatch.setattr(A.Session, "_start_mcp", lambda self: None)
    s = A.Session.__new__(A.Session)
    s.__dict__.update(lock=threading.RLock(), id="20270101-000000-move", workdir=str(w), kind="code", mode="auto", events=[], plan=False,
                      effort="", no_internet=False, scheduled=False, mcp=None, _mcp_ready=threading.Event(), emit=lambda e: None,
                      approve=lambda *a: ("yes", ""), agent=Stub(), harness=outside,
                      cp=Checkpoints(str(w), tmp_path / "a", mode=mode, shared=tmp_path / "s"))
    before(s)
    s.handoff("meshpool-code" if mode == "scan" else "stub")
    after(s)
    b = Checkpoints(str(w), tmp_path / "b", mode="journal", shared=tmp_path / "s")
    b.begin_turn("add the drinks")
    with b.tool("edit_office_file", {"path": "Offer.docx"}):
        (w / "Offer.docx").write_bytes(b"one, drinks EUR 9")
    b.end_turn()
    return s, w, b.revert_to_before(1)


def test_undo_works_in_the_other_chats_after_a_fallback_to_meshpools_agent(tmp_path, monkeypatch):
    def failed(s):
        s.cp.begin_turn("sort the guests")
        (Path(s.workdir) / "guests.txt").write_text("half")         # what the agent that failed left

    def goes_on(s):
        s._fallback_prepare([], 0)
        with s.cp.tool("write_file", {"path": "list.txt"}):
            (Path(s.workdir) / "list.txt").write_text("all")
        s.cp.end_turn()
    monkeypatch.setattr(A.Session, "_wait_mcp", lambda self, token: None)
    s, w, undone = _moved(tmp_path, monkeypatch, "scan", failed, goes_on)
    assert undone["restored"] == ["Offer.docx"] and not undone["kept"] and (w / "Offer.docx").read_bytes() == b"one"
    assert s.agent.checkpoint is s.cp and [c["path"] for c in s.cp.turns()[-1]["changed"]] == ["guests.txt", "list.txt"]
    s.cp.revert_to_before(1)                         # and its own Undo takes back the work of both
    assert sorted(p.name for p in w.iterdir()) == ["Offer.docx"]


@pytest.mark.parametrize("mode", ["scan", "journal"])
def test_undo_works_in_the_other_chats_after_the_agent_was_changed_between_two_messages(tmp_path, monkeypatch, mode):
    def turn(s):
        s.cp.begin_turn("a turn")
        s.cp.end_turn()
    s, w, undone = _moved(tmp_path, monkeypatch, mode, turn, turn)
    assert undone["restored"] == ["Offer.docx"] and not undone["kept"]
    assert s.cp.mode == ("journal" if mode == "scan" else "scan")


# ---------- commands: /review, /qa and those of one's own --------------------------------------------------------------------------------------
NOTES = "\n\n\u200bToday is Friday 1 January 2027.\n\n\u200bWrite plainly."


@pytest.fixture
def heard(tmp_path, monkeypatch):
    """Sends a message to meshpool's agent and gives what the model is sent of it."""
    from meshpool_harness.agent import core
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "mh"))
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "sessions")
    (tmp_path / "mh" / "commands").mkdir(parents=True)
    (tmp_path / "w").mkdir()
    a = core.Agent(str(tmp_path / "w"), approve=lambda *x: ("yes", ""), mode="auto")
    monkeypatch.setattr(core.Agent, "_chat", lambda self, turn: ({"role": "assistant", "content": "Right."}, False))

    def hear(text, **files):
        for name, body in files.items():
            (tmp_path / "mh" / "commands" / f"{name}.md").write_text(body)
        a.send(text)
        return next(str(m["content"]) for m in reversed(a.messages) if m["role"] == "user" and "Write plainly." in str(m["content"]))
    hear.agent = a
    return hear


@pytest.mark.parametrize("word", ["/review", "/review quick", "/review\ntill.py", "/qa", "/qa\tthe shop"])
def test_review_and_qa_look_and_change_nothing(heard, word):
    got = heard(word + NOTES)
    assert ("Do not edit any file." if "review" in word else "Do not change any files.") in got and "Make the edits" not in got
    assert got.index("Do not") < got.index("Today is Friday") and ("till.py" in got) == ("till" in word)


def test_an_own_command_runs_without_words_and_with_them_on_the_next_line(heard):
    assert heard("/today" + NOTES, today="Say what changed today.").startswith("Say what changed today." + NOTES)
    got = heard("/letter\nDear Ines,\nthe hall is free." + NOTES, letter="Translate into Dutch.")
    assert got.startswith("Translate into Dutch.\n\nDear Ines,\nthe hall is free." + NOTES)


def test_a_connected_apps_request_is_filled_with_the_persons_words_only(heard):
    given = []
    heard.agent.mcp = type("M", (), {"expand_prompt": lambda self, t: given.append(t) or "Review PR 12.", "__getattr__": lambda self, n: lambda *a, **k: []})()
    try:
        got = heard("/mcp__gh__review-pr 12 errors" + NOTES)
    finally:
        heard.agent.mcp = None
    assert given == ["/mcp__gh__review-pr 12 errors"] and got.startswith("Review PR 12.\n\n") and "Today is Friday" in got


def test_amounts_in_an_own_command_stay_amounts(heard):
    body = "List what is in $ARGUMENTS over $500, not under $50 or $1,200.50. Add a fee of $5. Ask $1 first."
    got = heard("/chase invoices.csv" + NOTES, chase=body)
    assert got.startswith("List what is in invoices.csv over $500, not under $50 or $1,200.50. Add a fee of $5. Ask invoices.csv first." + NOTES)
    assert heard("/fee a" + NOTES, fee="$1: $1.50, $1.5k, $1,200.50 or $1k").startswith("a: $1.50, $1.5k, $1,200.50 or $1k\n\na" + NOTES)
    assert heard("/two one" + NOTES, two="From $1 to $2.").startswith("From one to .\n\none" + NOTES)
    assert heard("/pay $1 to $2 now" + NOTES, pay="Pay $ARGUMENTS").startswith("Pay $1 to $2 now" + NOTES)


@pytest.mark.parametrize("body, said, want", [
    ("Open reports/$1_summary.xlsx and $1_$2.csv", "2027 03", "Open reports/2027_summary.xlsx and 2027_03.csv"),
    ("Read report.$1.2027.xlsx and $1.03.csv", "march", "Read report.march.2027.xlsx and march.03.csv"),
    ("ترجم $1و$2", "أ ب", "ترجم أوب"), ("Save as $ARGUMENTS_final.docx", "offer", "Save as offer_final.docx"),
    ("Put $ARGUMENTS2027 in $1/$2-$1.pdf", "a b", "Put a b2027 in a/b-a.pdf"),
])
def test_the_persons_words_are_filled_in_also_inside_a_name(heard, body, said, want):
    assert heard(f"/c {said}{NOTES}", c=body).startswith(want)


# ---------- a command that writes over a file that is open in Office -------------------------------------------------------------------------
OPEN = ["Budget 2027.xlsx", "ميزانية 2027.xlsx", "Paul's offer (final).docx"]


@pytest.fixture
def desk(tmp_path):
    w = tmp_path / "Shared files"
    (w / "To do").mkdir(parents=True)
    for n in (*OPEN, "Old Budget 2027.xlsx", "new.xlsx", "To do/Menu May.pptx", "To do/Plan 2027.xlsx", "Plan 2027.xlsx"):
        (w / n).write_bytes(b"x")
    for n in ("~$Budget 2027.xlsx", ".~lock.ميزانية 2027.xlsx#", "~$ul's offer (final).docx", "To do/~$Menu May.pptx", "To do/~$Plan 2027.xlsx"):
        (w / n).write_bytes(b"x")
    return w


@pytest.mark.parametrize("name", OPEN)
def test_a_command_over_an_open_file_asks_also_when_the_name_has_a_space(desk, name):
    import shlex

    from meshpool_harness.core import permrules as PR
    for cmd in (f'cp new.xlsx "{name}"', f"cp new.xlsx {shlex.quote(name)}", "cp new.xlsx " + "".join("\\" + c if c in " '()" else c for c in name),
                f"python3 - <<'X'\nimport openpyxl\nwb = openpyxl.load_workbook(\"{name}\")\nwb.save(\"{name}\")\nX",
                f'echo "New {name}"; mv "$TMPDIR/out.xlsx" "{desk / name}"', f'sh -c "cd . && cp new.xlsx {shlex.quote(name)}"',
                f'python3 - <<X\nfor n in """\n{name}\n""".split(): wb.save(n)\nX', f'printf "new.xlsx, {name}" > jobs.txt',
                f'mv "$TMPDIR/out.xlsx" "{desk / name}"', f'cp new.xlsx "./{name}"', f'D=.; cp new.xlsx "$D/{name}"'):
        assert PR.open_office_write(cmd, desk) == name, cmd


def test_an_open_file_in_a_folder_the_command_goes_to_or_names(desk):
    from meshpool_harness.core import permrules as PR
    for cmd in ('cp new.pptx "To do/Menu May.pptx"', 'cd "To do" && cp ../new.pptx "Menu May.pptx"', "cd To\\ do && mv x.pptx Menu\\ May.pptx",
                "python3 -c \"import os; p.save(os.path.join('To do', 'Menu May.pptx'))\"", f'cp new.pptx "{desk}/To do/Menu May.pptx"'):
        assert PR.open_office_write(cmd, desk) == "Menu May.pptx", cmd


def test_other_files_and_commands_that_only_read_ask_nothing(desk):
    from meshpool_harness.core import permrules as PR
    for cmd in ('cp new.xlsx "New Budget 2027.xlsx"', "python make.py > 'Draft - Budget 2027.xlsx'", "cp new.xlsx New\\ Budget\\ 2027.xlsx",
                "python3 -c \"wb.save('To do/Plan (2) Budget 2027.xlsx')\"", 'cp new.xlsx "نسخة ميزانية 2027.xlsx"', 'cp new.xlsx "Re Paul\'s offer (final).docx"',
                'cp new.xlsx "Old Budget 2027.xlsx"', 'cp new.xlsx "Budget 2028.xlsx"', 'cp new.xlsx "Plan 2027.xlsx"', 'cp new.xlsx "To do/Budget 2027.xlsx"',
                'cat "Budget 2027.xlsx" | wc -c', "python3 -c \"import openpyxl; print(openpyxl.load_workbook('Budget 2027.xlsx').sheetnames)\"",
                'unzip -l "Budget 2027.xlsx"', "cp a.csv b.csv"):
        assert PR.open_office_write(cmd, desk) == "", cmd


# ---------- a scheduled task whose folder was renamed --------------------------------------------------------------------------------------------
def test_a_task_whose_folder_is_gone_gets_a_new_one_in_its_edit_window(page):  # noqa: F811
    from meshpool_harness.ui import hub
    gone, there = page.app["work"] + "/Reports 2026", page.app["work"] + "/alpha"
    row = hub._task_row({"id": "x1", "name": "Weekly report", "prompt": "Write it", "when": "weekly", "time": "16:45", "day": "fri", "folder": gone}, {}, {})
    assert row["folder_gone"] and not hub._task_row({"id": "x2", "when": "daily", "folder": there}, {}, {})["folder_gone"]

    def edit(pick=None):
        page.evaluate("([t, there]) => { S.projects = [{path: there, name: 'Alpha', exists: true}]; window._p = taskDialog(t); }", [row, there])
        shown = page.evaluate("() => $('#tkFolder').selectedOptions[0].textContent")
        if pick is not None:
            page.select_option("#tkFolder", pick)
            page.wait_for_function("() => $('#tkFolder').value !== '?'")
        return shown, page.evaluate("() => { document.querySelector('.dlg [data-a=\"1\"]').click(); return window._p; }")
    assert edit() == ("Reports 2026 (Not found)", {"name": "Weekly report", "prompt": "Write it", "when": "weekly"})     # nothing sent unasked
    assert edit(there)[1]["folder"] == there and edit("")[1]["folder"] == ""
    page.evaluate("p => { window.pickProject = async () => ({picked: p}); }", page.app["work"] + "/beta")                    # Choose a folder...
    assert edit("?")[1]["folder"] == page.app["work"] + "/beta"


# ---------- "I have saved the list", and nothing was saved ------------------------------------------------------------------------------------------
EDIT, LS = ("mcp__meshpool_office__edit_office_file", "prices.xlsx", False, "ERROR: prices.xlsx can't be saved: the folder is read-only."), \
    ("bash", "ls -la", True, "prices.xlsx")


def _after(tmp_path, monkeypatch, *steps, more=(), mode="journal", did=None):
    """The warning over the answer of a turn with these steps: (tool, what it was asked, whether it worked, what it said)."""
    t = Turn(tmp_path, monkeypatch, mode, "raise the price of the brioche and save the list")
    for i, (name, asked, ok, said, *denied) in enumerate(steps):
        t.s.events += [{"type": "tool_start", "id": i, "name": name, "summary": asked},
                       {"type": "tool_end", "id": i, "name": name, "ok": ok, "output": said, **({"denied": True} if denied else {})}]
    if did:
        with t.cp.tool("bash", {"command": did}):
            (t.w / did).write_text("x")
    t.s.events += [*more, {"type": "assistant", "text": "I have changed the price and saved the list."}]
    t.s.incognito, t.s._ck_run = False, ""
    t.s._turn_finish()
    return [e for e in t.sent if e["type"] == "steps_failed"]


@pytest.mark.parametrize("mode", ["journal", "scan"])
def test_failed_saves_are_said_over_the_answer_also_when_a_reading_step_worked(tmp_path, monkeypatch, mode):
    got = _after(tmp_path, monkeypatch, EDIT, LS, EDIT, mode=mode)
    assert [(e["text"], e["n"], e["unsaved"]) for e in got] == [("Nothing was saved", 2, True)] and "read-only" in got[0]["why"]


@pytest.mark.parametrize("steps, more, did", [
    ([EDIT, LS, (*EDIT[:2], True, "Changed prices.xlsx")], (), None),                          # a later try worked
    ([EDIT, LS, ("bash", "python3 fix.py", True, "ok")], (), "prices 2.csv"),                   # a script did it
    ([EDIT, LS, ("bash", "cp prices.xlsx ~/Desktop/", True, "")], (), None),                    # perhaps, and outside the folder
    ([EDIT, LS, ("mcp__sheets__update_row", "brioche", True, "done")], (), None),               # in a connected app
    ([LS, (*EDIT[:2], False, "The user denied this action.", "denied")], (), None),
    ([EDIT, LS], [{"type": "interrupted", "text": "Stopped."}], None),
    ([LS, ("bash", "pytest -q", False, "[exit 1]\n1 failed in 0.1s")], (), None),                # nothing was to be saved
    ([LS, ("mcp__crm__create_contact", "Ines", False, "ERROR: no access")], (), None),
    ([("mcp__meshpool_office__convert_document", "a.pdf", False, "ERROR: no LibreOffice"), ("mcp__meshpool_office__read_document", "a.docx", True, "text")], (), None),
])
def test_no_warning_when_something_may_have_done_the_work_or_the_person_ended_it(tmp_path, monkeypatch, steps, more, did):
    assert _after(tmp_path, monkeypatch, *steps, more=more, did=did) == []


def test_the_page_says_that_nothing_was_saved_in_both_languages(page):  # noqa: F811
    _fake_chat(page, "t-a6-unsaved")
    got = page.evaluate("""() => { let i = 1; for (const e of [{type: 'user', text: 'raise it'}, {type: 'tool_start', id: 1, name: 'edit', summary: 'a.csv'},
        {type: 'tool_end', id: 1, name: 'edit', ok: false, output: 'ERROR'}, {type: 'tool_start', id: 2, name: 'bash', summary: 'ls'},
        {type: 'tool_end', id: 2, name: 'bash', ok: true, output: 'a.csv'}, {type: 'assistant', text: 'I saved it.'},
        {type: 'steps_failed', n: 1, unsaved: true, text: 'Nothing was saved', why: 'The folder is read-only.'}]) applyEv({...e, i: i++});
        return {warn: document.querySelector('.stepwarn').textContent, all: document.querySelectorAll('[data-allbad]').length, ar: MP_STRINGS.ar?.['chat.nothing_saved']}; }""")
    assert got["warn"] == "Nothing was savedThe folder is read-only." and got["all"] == 0, got


def test_adding_a_folder_nothing_can_be_saved_in_says_so(page, tmp_path, monkeypatch):  # noqa: F811
    from meshpool_harness.ui import server
    assert server._as_project({}, str(tmp_path)) == {}
    monkeypatch.setattr(server.os, "access", lambda p, how: False)
    note = server._as_project({}, str(tmp_path))["note"]
    assert note.startswith(f"meshpool can't save files in {tmp_path}: it is read-only.")
    shown = note.replace(str(tmp_path), "/srv/Shared")         # the page shortens a temporary path
    page.route("**/api/projects", lambda r: r.fulfill(json={"projects": [], "picked": "/r", "note": shown}))
    page.evaluate("() => pickProject()")
    assert shown in page.evaluate("() => $('#toasts').textContent")
