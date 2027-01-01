"""Found in use, 1 January 2027, eleventh round. Stand-ins, no network, no model."""
import shutil
import sys
from pathlib import Path

import pytest

from meshpool_harness import chat_rewind as CR
from meshpool_harness import checkpoints as CP
from meshpool_harness import deck_state as DS
from meshpool_harness.agent import core
from meshpool_harness.ui import agent_api as A

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_ws09_turns import wait_for  # noqa: E402
from test_hunt_a5 import office  # noqa: E402,F401


# ---- Stop while a script saves over a good file -------------------------------------------------------------------------------------------
def _book(path, rows=3):
    import openpyxl
    wb = openpyxl.Workbook()
    for i in range(rows):
        wb.active.append([f"Job {i}", 100 + i])
    wb.save(path)


def _letter(path, text="Dear Mrs Lund"):
    import docx
    d = docx.Document()
    d.add_paragraph(text)
    d.save(path)


def _deck(path, text="Harbour"):
    from pptx import Presentation
    p = Presentation()
    p.slides.add_slide(p.slide_layouts[0]).shapes.title.text = text
    p.save(path)


def _half(path):
    Path(path).write_bytes(Path(path).read_bytes()[:-400])


def _locked(path):
    Path(path).write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 600 + "EncryptedPackage".encode("utf-16-le") + b"\0" * 600)


def _by(office, act, stop=True):  # noqa: F811
    """The next turn does this to the folder with a command, and is stopped (or not)."""
    def go(agent):
        office.act = lambda a: None
        with agent.checkpoint.tool("bash", {"command": "python w.py"}):
            act()
        if stop:
            agent.stop()
            raise core.Interrupted()
    office.act = go


def _last_files(s):
    return next((e for e in reversed(s.events) if e["type"] == "files"), {})


@pytest.mark.parametrize("make, name", [(_book, "Jobs 2026.xlsx"), (_letter, "Letter.docx"), (_deck, "Board.pptx")])
def test_stop_that_cut_a_file_off_says_that_undo_has_the_version_before(office, make, name):  # noqa: F811
    s, f = office.chat(office.project()), office.folder / name
    make(f)
    good = f.read_bytes()
    _by(office, lambda: _half(f))
    office.say(s, "add a column with 25% VAT")
    assert any(e["type"] == "interrupted" for e in s.events)
    assert [(Path(b["path"]).name, b.get("kept")) for b in _last_files(s)["broken"]] == [(name, True)]
    for _ in range(2):                                                          # the next message, and the one after it
        got = office.say(s, "never mind. two lines to my director to send it with")
        assert f'"{name}" was damaged when this chat last wrote it' in got and "Undo under the reply that damaged it" in got
    s.revert(next(t["n"] for t in s.cp.turns() if t["changed"]))
    assert f.read_bytes() == good
    assert "damaged" not in office.say(s, "and now?")


def _was_broken(f):
    f.write_bytes(b"PK no workbook")


@pytest.mark.parametrize("before, act, kept, told", [
    (_was_broken, _half, None, "No earlier version is kept"),                          # broken before: Undo brings back nothing that opens
    (None, lambda f: f.write_bytes(b"PK"), None, "No earlier version is kept"),         # a new file
    (_book, lambda f: _book(f, 9), None, ""),                                          # the save was through when Stop came
    (_book, lambda f: None, None, ""),
    (_book, _locked, None, ""),                                                        # a password was put on it: it opens
    (_locked, lambda f: f.write_bytes(b"PK"), True, "Undo under the reply"),
    (_book, lambda f: f.unlink(), None, ""),
])
def test_undo_is_named_only_where_it_brings_back_a_file_that_opens(office, before, act, kept, told):  # noqa: F811
    s, f = office.chat(office.project()), office.folder / "Jobs.xlsx"
    if before:
        before(f)
    if before is _was_broken:
        f.write_bytes(f.read_bytes() + b"x" * 900)
    _by(office, lambda: act(f))
    office.say(s, "add a column with 25% VAT")
    assert [b.get("kept") for b in _last_files(s).get("broken") or [] if b.get("kept")] == ([True] if kept else [])
    got = office.say(s, "thanks")
    assert (told in got and "damaged when" in got) if told else "damaged" not in got


def test_a_file_the_person_changed_since_is_not_called_damaged_by_the_chat(office):  # noqa: F811
    s, f = office.chat(office.project()), office.folder / "Jobs.xlsx"
    _book(f)
    _by(office, lambda: _half(f))
    office.say(s, "add a column")
    f.write_bytes(b"something of theirs")
    got = office.say(s, "thanks")
    assert "damaged" not in got and '"Jobs.xlsx" was saved or changed outside this chat' in got


LFS = b"version https://git-lfs.github.com/spec/v1\noid sha256:4d7a\nsize 12345\n"


@pytest.mark.parametrize("name, holds", [
    ("~$Plan.xlsx", b"\x05Ann  "), ("~$Report.docx", b"\x05Ann  "), ("._Report.docx", b"\0\x05\x16\x07"),      # of the program that has it open
    ("deck.pptx", LFS), ("spec.pdf", LFS), ("Report.docx", b""), ("bad.xlsx", b"a,b\n1,2"), ("old.docx", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 3000)])
def test_a_file_that_no_stop_cut_off_and_that_never_opened_is_not_called_damaged(office, name, holds):  # noqa: F811
    s = office.chat(office.project())
    _by(office, lambda: (office.folder / name).write_bytes(holds), stop=False)
    office.say(s, "get the newest state")
    assert "damaged" not in office.say(s, "what is a lease?")
    if name[0] in "~.":
        _by(office, lambda: (office.folder / name).write_bytes(holds + b"2"))
        office.say(s, "again")                                                  # not after a Stop either
        assert "damaged" not in office.say(s, "what is a lease?")


@pytest.mark.parametrize("stop", [False, True])
def test_a_git_lfs_pointer_over_a_file_that_opened_is_not_called_damaged(office, stop):  # noqa: F811
    s, f = office.chat(office.project()), office.folder / "Jobs.xlsx"
    _book(f)
    _by(office, lambda: f.write_bytes(LFS), stop=stop)
    office.say(s, "go back to the pointers")
    assert "damaged" not in office.say(s, "what is a lease?")


def test_a_good_file_that_a_finished_turn_broke_is_told(office):  # noqa: F811
    s, f = office.chat(office.project()), office.folder / "Jobs.xlsx"
    _book(f)
    _by(office, lambda: _half(f), stop=False)
    office.say(s, "add a column")
    assert "Undo under the reply that damaged it" in office.say(s, "thanks")


def test_a_second_broken_save_still_leads_to_the_good_version(office):  # noqa: F811
    s, f = office.chat(office.project()), office.folder / "Jobs.xlsx"
    _book(f)
    for cut in (_half, lambda f: f.write_bytes(b"PK")):
        _by(office, lambda cut=cut: cut(f))
        office.say(s, "add a column")
    assert not [b for b in _last_files(s)["broken"] if b.get("kept")]                # Undo of this reply brings back the first half
    assert "Undo under the reply that damaged it" in office.say(s, "thanks")


# ---- a message added while it worked, and meshpool closed before it was read ----------------------------------------------------------------
PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
ASK = "write a one page memo in word about the year for the board"


def _closed(office, s, *added, quits=False, after=None):  # noqa: F811
    """meshpool is closed in the model's last call of a turn; the messages of `added` came one in each call. The chat, opened again."""
    at, keep, left = A.SESSIONS / s.id, A.SESSIONS.parent / "as it was", list(added)

    def call(agent):
        if left:
            x = left.pop(0)
            s.send(x) if isinstance(x, str) else s.send(**x)
        if not left and not keep.exists():
            if after:
                after(s)
            if quits:
                s.quitting()
                s.stop()
                raise core.Interrupted()
            shutil.copytree(at, keep)                                          # what a kill at this moment leaves on the disk
    office.act = call
    office.say(s, ASK)
    office.act = lambda agent: None
    s.close()
    A.LIVE.pop(s.id, None)
    if keep.exists():
        shutil.rmtree(at)
        keep.rename(at)
    return A.Session(resume_id=s.id, no_mcp=True)


def _asked(office, s, text):  # noqa: F811
    """The person's messages in the next request, as one text each."""
    got = []
    office.act = lambda agent: got.append([CR._text(m["content"]) for m in agent.messages if m["role"] == "user"])
    office.say(s, text)
    office.act = lambda agent: None
    return got[0]


@pytest.mark.parametrize("quits", [False, True])
def test_an_added_message_nobody_read_goes_along_once(office, quits):  # noqa: F811
    s = _closed(office, office.chat(office.project()), "and mention that the terrace was closed", quits=quits)
    got = _asked(office, s, A.RESUME_NEXT)
    assert got[-1] == A.RESUME_NEXT and [x for x in got if "terrace" in x] == ["[Added by the user while you were working] and mention that the terrace was closed"]
    assert got.index(next(x for x in got if "terrace" in x)) < len(got) - 1
    assert s.take_back() == {"text": None}
    assert sum("terrace" in x for x in _asked(office, s, "thanks")) == 1


def test_only_what_was_not_read_goes_along(office):  # noqa: F811
    s = _closed(office, office.chat(office.project()), "yes", "yes", "sort them")                    # two were read, one came in the last call
    got = [x for x in _asked(office, s, "go on") if x.startswith("[Added")]
    assert [x.split("] ")[1] for x in got] == ["yes", "yes", "sort them"]


def test_an_unread_message_waits_through_a_second_close_and_can_be_taken_back(office):  # noqa: F811
    s = _closed(office, office.chat(office.project()), "one", "two", "three")
    s.close()
    s = A.Session(resume_id=s.id, no_mcp=True)
    assert s.take_back()["text"] == "three" and s.take_back() == {"text": None}                        # the others were read
    s.close()
    s = A.Session(resume_id=s.id, no_mcp=True)
    assert not any("three" in x for x in _asked(office, s, A.RESUME_NEXT))


def test_taken_back_before_closing_it_does_not_come_back(office):  # noqa: F811
    s = _closed(office, office.chat(office.project()), "never mind the terrace", after=lambda s: s.take_back())
    assert not any("terrace" in x for x in _asked(office, s, A.RESUME_NEXT))


def test_sent_again_with_the_request_it_is_there_once(office):  # noqa: F811
    s = _closed(office, office.chat(office.project()), "and sort them by cost")
    back = next(e["resend"] for e in s.events if e["type"] == "interrupted")
    assert back == ASK + "\n\nand sort them by cost"
    got = _asked(office, s, back + "\n\nand who was the most expensive?")
    assert sum("sort them by cost" in x for x in got) == 1


def test_an_added_picture_goes_along_as_a_picture(office):  # noqa: F811
    s = _closed(office, office.chat(office.project()), {"text": "like this", "images": [{"name": "roof.png", "mime": "image/png", "data": PNG}]})
    back = next(e["resend"] for e in s.events if e["type"] == "interrupted")
    assert back.startswith(ASK + "\n\nlike this\n\nAttached files (in meshpool's attachments for this chat): ") and back.endswith("roof.png")
    office.say(s, A.RESUME_NEXT)
    m = next(m for m in s.agent.messages if CR._is_steer(m))
    assert [p["type"] for p in m["content"]] == ["text", "image_url"] and "like this" in m["content"][0]["text"] and "roof.png" in m["content"][0]["text"]


def test_an_edited_request_leaves_what_was_added_to_it_behind(office):  # noqa: F811
    s = _closed(office, office.chat(office.project()), "and sort them by cost")
    s.rewind(next(e["i"] for e in s.events if e["type"] == "user"))
    assert not any("sort them" in x for x in _asked(office, s, "another thing"))


def test_what_is_put_back_is_the_request_with_what_was_added(office):  # noqa: F811
    s = _closed(office, office.chat(office.project()), "one", "two", after=lambda s: s.take_back())
    resend = lambda s: [e["resend"] for e in s.events if e["type"] == "interrupted"][-1]  # noqa: E731
    assert resend(s) == ASK + "\n\none"
    (A.SESSIONS.parent / "as it was").exists() and shutil.rmtree(A.SESSIONS.parent / "as it was")
    s.events.append({"type": "user", "text": A.RESUME_NEXT, "i": len(s.events), "mi": 9})              # Continue was closed on too
    s._persist(running=True)
    s.close()
    assert resend(A.Session(resume_id=s.id, no_mcp=True)) == ASK + "\n\none"


# ---- a very long pasted text ------------------------------------------------------------------------------------------------------------------
DIARY = "\n".join(f"{d % 28 + 1}.3.2023 Arkivet, Støperiet AS, NOK {d * 7 % 900}" for d in range(3000))


def _block(n, text):                          # as the page sends a long paste (app.js sendNow)
    k = len(text.split("\n"))
    return f"\n\n[Pasted text {n} ({k} line{'s' if k > 1 else ''})]\n```\n{text}\n```"


def _said(s, which=-1):
    """(the saved files of the texts in a message as the model got it, the message)."""
    m = [str(m["content"]) for m in s.agent.messages if m["role"] == "user"][which]
    return [Path(x.split(". Work out")[0]) for x in m.split("so it is saved as a file too: ")[1:]], m


@pytest.mark.parametrize("texts", [
    [DIARY], [DIARY, DIARY.replace("2023", "2024")], [DIARY + "\n```\n\n[Pasted text 2 (1 line)]\n```\nx\n```\nlast"],
    ["\n" + DIARY.replace("Arkivet", "الأرشيف") + "\r\n\n"], ["one line, 4,5; " * 2000]])
def test_a_long_pasted_text_is_a_file_too(office, texts):  # noqa: F811
    s = office.chat(office.project())
    s.send("what did the Archive cost us?" + "".join(_block(i + 1, t) for i, t in enumerate(texts)) + _block(9, "short\none"),
           files=[{"name": "Pasted text 1.txt", "data": "aGVsbG8="}])
    wait_for(lambda: s.state == "idle" and len(s.agent.messages) > 2)
    files, m = _said(s)
    assert [f.read_bytes().decode() for f in files] == texts and all(f.parent == s.attachments_dir() for f in files)
    assert all(t in m for t in texts) and m.count("Work out sums") == len(texts)
    shown = next(e["text"] for e in s.events if e["type"] == "user")
    assert "saved as a file too" not in shown and shown.startswith("what did")


def test_a_short_paste_makes_no_file_and_a_long_one_back_in_the_box_does(office):  # noqa: F811
    s = office.chat(office.project())
    office.say(s, "what is this?" + _block(1, DIARY[:5000]))
    assert _said(s)[0] == [] and not s.attachments_dir().exists()
    office.say(s, "what did it cost?\n" + DIARY)                                              # a click on its chip: it is text in the box
    assert [f.read_text(encoding="utf-8") for f in _said(s)[0]] == ["what did it cost?\n" + DIARY]


def test_a_long_paste_sent_again_is_the_same_file_and_one_added_later_has_its_own(office):  # noqa: F811
    s = office.chat(office.project())
    office.act = lambda agent: (setattr(office, "act", lambda agent: None), s.send("and this year" + _block(1, DIARY.replace("2023", "2024"))))
    office.say(s, "what did it cost?" + _block(1, DIARY))
    first, added = _said(s, 1)[0], next(str(m["content"]) for m in s.agent.messages if CR._is_steer(m))
    assert "Pasted text 1 (2).txt" in added
    s.rewind(next(e["i"] for e in s.events if e["type"] == "user"))
    office.say(s, "what did it cost?" + _block(1, DIARY.replace("2023", "2024")))
    assert _said(s)[0] == [first[0].with_name("Pasted text 1 (2).txt")] and len(list(s.attachments_dir().iterdir())) == 2


def test_a_full_disk_does_not_hold_a_long_paste_back(office, monkeypatch):  # noqa: F811
    from meshpool_harness.ui import workbench as W
    monkeypatch.setattr(W, "attach_to", lambda *a, **k: (_ for _ in ()).throw(ValueError("The disk is full.")))
    s = office.chat(office.project())
    office.say(s, "what did it cost?" + _block(1, DIARY))
    assert _said(s)[0] == [] and DIARY in _said(s)[1]


# ---- a file of the chat that the person renamed or moved ------------------------------------------------------------------------------------
def _made(tmp_path, mode, *names, text="the plan\n"):
    d = tmp_path / "work"
    d.mkdir()
    for n in names:
        (d / n).write_text("before\n")
    cp = CP.Checkpoints(str(d), tmp_path / "store", mode=mode)
    cp.begin_turn("write it", 1, 0)
    with cp.tool("exec_command", {"cmd": "python make.py"}) if mode == "journal" else cp._lk:
        for n in names:
            (d / n).write_text(text, encoding="utf-8")
    cp.end_turn()
    return d, cp


def _rename(d):
    (d / "Year plan.md").rename(d / "خطة السنة.md")


def _move(d):
    (d / "Done" / "2026").mkdir(parents=True)
    (d / "Year plan.md").rename(d / "Done" / "2026" / "Year plan.md")


def _rename_and_write(d):
    _rename(d)
    (d / "خطة السنة.md").write_text("another\n", encoding="utf-8")


def _two(d):
    _rename(d)
    (d / "copy.md").write_text("the plan\n")


def _among_thousands(d):
    for i in range(4000):
        (d / f"note {i}.md").write_text(f"note {i:04}\n")
    _rename(d)


@pytest.mark.parametrize("mode", ["journal", "scan"])
@pytest.mark.parametrize("does, now", [
    (_rename, "خطة السنة.md"), (_move, "Done/2026/Year plan.md"), (_among_thousands, "خطة السنة.md"), (_rename_and_write, ""), (_two, ""),
    (lambda d: (d / "copy.md").write_text("the plan\n"), ""), (lambda d: (d / "Year plan.md").unlink(), "")])
def test_a_renamed_file_is_known_under_its_new_name(tmp_path, mode, does, now):
    d, cp = _made(tmp_path, mode, "Year plan.md")
    does(d)
    line = DS.moved(cp.moved(DS.FILES))
    assert (f'"Year plan.md" is not there any more, and "{now}" holds the same' in line) if now else not line
    plan = cp.revert_to_before(1, dry=True)
    assert plan["moved"] == ({"Year plan.md": now} if now else {})
    r = cp.revert_to_before(1)
    assert r.get("moved", {}) == plan["moved"] and not (now and not (d / now).exists())
    msg, note = A.undo_message(r)[0], A.undo_note(r)
    assert ("holds the same as Year plan.md." in msg and f"{now} holds the same as Year plan.md" in note) if now else "holds the same" not in msg + note


@pytest.mark.parametrize("mode", ["journal", "scan"])
def test_of_the_chats_own_two_copies_the_deleted_one_was_not_renamed(tmp_path, mode):
    d, cp = _made(tmp_path, mode, "a.md", "b.md")
    (d / "a.md").unlink()
    assert cp.moved(DS.FILES) == []
    (d / "b.md").unlink()
    (d / "c.md").write_text("the plan\n")
    assert cp.moved(DS.FILES) == []                                    # which of the two it was, nobody knows


@pytest.mark.parametrize("mode", ["journal", "scan"])
@pytest.mark.parametrize("copy", [shutil.copy, shutil.copy2])
@pytest.mark.parametrize("source", ["Letter 2026.md", "templates/Letter.md"])
def test_the_file_a_deleted_copy_was_made_from_is_not_the_renamed_one(tmp_path, mode, copy, source):
    d, cp = _made(tmp_path, mode)
    (d / source).parent.mkdir(exist_ok=True)
    (d / source).write_text("Dear Mrs Lund\n")
    cp.begin_turn("copy it for 2027", 3, 2)
    with cp.tool("exec_command", {"cmd": "cp"}) if mode == "journal" else cp._lk:
        copy(d / source, d / "Letter 2027.md")
    cp.end_turn()
    (d / "Letter 2027.md").unlink()
    assert cp.moved(DS.FILES) == [] and "moved" not in cp.revert_to_before(2)


def test_a_backup_from_before_with_the_same_content_is_not_the_renamed_one(tmp_path):
    d, cp = _made(tmp_path, "journal")
    (d / "Plan backup.md").write_text("v2\n")
    cp.begin_turn("write it", 3, 2)
    with cp.tool("write_file", {"path": "Plan.md"}):                            # no command: nobody looked through the folder
        (d / "Plan.md").write_text("v2\n")
    cp.end_turn()
    (d / "Plan.md").rename(d / "Old plan.md")
    (d / "Plan backup.md").rename(d / "Plan backup 2.md")
    assert cp.moved(DS.FILES) == []                                             # two hold the same
    (d / "Old plan.md").unlink()
    assert cp.moved(DS.FILES) == []


def test_an_empty_file_is_not_looked_for_and_neither_is_one_the_chat_renamed(tmp_path):
    d, cp = _made(tmp_path, "scan", "Empty.txt", text="")
    (d / "Empty.txt").rename(d / "x.txt")
    assert cp.moved(DS.FILES) == []
    cp.begin_turn("rename", 3, 2)
    (d / "y.md").write_text("y\n")
    cp.end_turn()
    cp.begin_turn("rename", 5, 4)
    (d / "y.md").rename(d / "z.md")
    cp.end_turn()
    assert cp.moved(DS.FILES) == []


def test_the_next_message_tells_the_model_the_new_name(office):  # noqa: F811
    s = office.chat(office.project())
    root = Path(s.workdir)
    _by(office, lambda: _book(root / "Jobs.xlsx"), stop=False)
    office.say(s, "make the jobs list")
    (root / "Jobs.xlsx").rename(root / "Jobs 2026 final.xlsx")
    assert '"Jobs 2026 final.xlsx" holds the same' in office.say(s, "add the VAT to it")
