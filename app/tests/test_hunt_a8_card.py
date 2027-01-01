"""Found in use, 1 January 2027, eighth round: what the approval card of an Office edit says about the file it writes. No network."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_hunt_b6 import budget, cell, colleague, shared  # noqa: E402,F401
from test_hunt_b7 import desk  # noqa: E402,F401

from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent import office_mcp_server as O  # noqa: E402


def _card(path, root, chat="", **args):
    return core.office_detail("mcp__meshpool_office__edit_office_file", {"path": str(path), "operations": [{"op": "set_cell", "cell": "B3", "value": 900}], **args}, root, *[chat][:bool(chat)]).split(core.DETAILS_MARK)[0].split("\n")[-1]


def test_the_card_says_what_is_written_when_the_file_is_open_or_not_kept(tmp_path):
    """Found in use 6.1-h3: over "Save your changes as a copy" stood "It changes the file itself. Undo can put it back."."""
    f = budget(tmp_path)
    itself, copy, kept = "It changes the file itself. Undo can put it back.", f"It saves a copy, {f.stem} (edited).xlsx; {f.name} stays as it is.", "It changes the file itself. Undo does not take this back."
    assert [_card(f.name, tmp_path), _card(f, tmp_path, in_place=True), _card(f, tmp_path, in_place=False)] == [itself, itself, copy]
    assert _card(f.name, tmp_path, output="New.xlsx") == f"It saves the result as New.xlsx; {f.name} stays as it is."
    for same in (f.name, f"./{f.name}", str(f)):              # an output that is the file itself: found by the review
        assert [_card(f.name, tmp_path, output=same), _card(f, tmp_path, output=same, in_place=False)] == [itself, itself]
    lock = tmp_path / f"~${f.name}"
    lock.write_bytes(b"")
    assert [_card(f.name, tmp_path), _card(f, tmp_path, in_place=True), _card(f.name, tmp_path, output=f.name)] == [copy] * 3
    lock.unlink()
    (tmp_path / "New.xlsx").write_bytes(f.read_bytes())
    (tmp_path / "~$New.xlsx").write_bytes(b"")
    assert _card(f.name, tmp_path, output="New.xlsx") == "It saves a copy, New (copy).xlsx; New.xlsx stays as it is."
    (tmp_path / ".gitignore").write_text("*.xlsx\n")         # the title says already that Undo does not keep it
    assert _card(f.name, tmp_path) == kept
    (tmp_path / "project").mkdir()
    assert _card(f, tmp_path / "project", in_place=True) == kept


def test_the_card_says_that_the_chats_own_copy_is_changed(desk, shared):  # noqa: F811
    """Since the chat goes on in its copy, "It saves a copy, Budget (edited) (edited).xlsx; Budget (edited).xlsx stays as it is" was wrong."""
    own, me = "It changes the copy this chat made. Undo does not take this back.", O._scope()
    one = desk.with_name("Budget 2027 (edited).xlsx")
    assert _card(desk, shared, me) == "It saves a copy, Budget 2027 (edited).xlsx; Budget 2027.xlsx stays as it is."
    assert not O.edit_office_file(str(desk), cell("B5", 2000))[1]
    assert _card(one, shared, me) == own and "stays as it is" in _card(desk, shared, me) and _card(one, shared, me, in_place=False) != own
    said, bad = O.edit_office_file(str(one), cell("B3", 900))
    assert not bad and "does not take this change back" in said and not one.with_name("Budget 2027 (edited) (edited).xlsx").exists()
    was = O._scope()
    assert _card(one, shared, "another-chat") == "It saves a copy, Budget 2027 (edited) (edited).xlsx; Budget 2027 (edited).xlsx stays as it is." and O._scope() == was
    lock = one.with_name(f"~${one.name}")
    lock.write_bytes(b"")
    assert "(edited) (edited)" in _card(one, shared, me)
    lock.unlink()
    colleague(one, lambda wb: wb["Costs"].__setitem__("B3", 7))
    assert "(edited) (edited)" in _card(one, shared, me)      # somebody changed it since: it is left alone


def test_the_card_a_chat_shows_knows_its_own_copy(desk, shared, monkeypatch):  # noqa: F811
    from test_approvals_019 import OFFICE, _agent
    a, asked = _agent(shared, monkeypatch, sandbox=False)
    monkeypatch.setattr(a, "_outside_path", lambda p: "")    # the person gave the file to the chat
    one = {"path": str(desk.with_name("Budget 2027 (edited).xlsx")), "operations": cell("B3", 900)}
    O._CALL.chat = a.id
    assert not O.edit_office_file(str(desk), cell("B5", 2000))[1]
    a._permit(OFFICE + "edit_office_file", one)
    assert "It changes the copy this chat made. Undo does not take this back." in asked[-1]["detail"]


def test_every_line_of_the_card_is_in_both_languages():
    d = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui" / "strings"
    en, ar = (json.loads((d / f"{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar"))
    for said in ("It changes the copy this chat made. Undo does not take this back.", "It changes the file itself. Undo does not take this back."):
        key = next(k for k, v in en.items() if v == said)
        assert key.startswith("ap.l_") and ar[key] != said
