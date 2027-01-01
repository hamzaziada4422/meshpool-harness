"""Found in use, 1 January 2027, eleventh round. Stand-ins, no network, no model."""
import sys
from pathlib import Path

import pytest

from meshpool_harness.agent import core

sys.path.insert(0, str(Path(__file__).resolve().parent))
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


def test_a_second_broken_save_still_leads_to_the_good_version(office):  # noqa: F811
    s, f = office.chat(office.project()), office.folder / "Jobs.xlsx"
    _book(f)
    for cut in (_half, lambda f: f.write_bytes(b"PK")):
        _by(office, lambda cut=cut: cut(f))
        office.say(s, "add a column")
    assert not [b for b in _last_files(s)["broken"] if b.get("kept")]                # Undo of this reply brings back the first half
    assert "Undo under the reply that damaged it" in office.say(s, "thanks")
