"""F2: what a zip of the model holds that is not the chat's, or that can hold a key. It is named before the download and
nothing in the zip is changed, whatever the words of the message. The rule is in test_bundle.py (3)."""
from __future__ import annotations

import os
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_bundle_chat import (A, _asked, _chat, _model_zip, _put, _step, _zip, _zips, down, save)  # noqa: E402,F401

OWN = {".env": "API_KEY=secret", "salaries.csv": "Sara,900", "sub/old.md": "old", ".ssh/id": "key"}
MADE = {"Annual memo.md": "memo", "Plan.md": "plan"}


def _whole_folder(root):
    out = root.parent / "t.zip"
    with zipfile.ZipFile(out, "w") as z:
        for dp, _, fn in os.walk(root):
            for f in fn:
                z.write(os.path.join(dp, f), os.path.relpath(os.path.join(dp, f), root))
    out.replace(root / "all.zip")


def _mine(A, tmp_path, ask, work, reply="Both files are in all.zip.", own=OWN):  # noqa: F811
    root = tmp_path / "Mine"
    root.mkdir()
    _put(root, own)
    s, zips, ev = _asked(A, ask, work, reply, ("write a memo and a plan", MADE, "Done."), folder=root)
    return s, zips, ev["bundle"]["zips"][0]


# The words of every review, those that got a private file through among them.
@pytest.mark.parametrize("ask", [
    "zip these", "send me everything", "zip the memo and the plan", "zip the attached files", "zip the uploaded documents", "zip the project files",
    "zip the documents of the project", "zip these files in this folder", "zip this folder", "zip my files", "I want everything as one download",
    "zip the latest versions", "zip these but not the salary notes", "pack it", "اضغط هذه الملفات", "اضغط الملفات المرفقة"])
def test_the_whole_folder_in_a_zip_is_named_and_no_key_is_handed_over(A, save, down, tmp_path, ask):  # noqa: F811
    s, zips, z = _mine(A, tmp_path, ask, _whole_folder)
    assert zips == [{*OWN, *MADE}], "the zip on disk was changed"
    assert set(z["other"]) == {"salaries.csv", "sub/old.md"} and z["others"] == 2 and z["known"] is True
    assert set(z["hidden"]) == {".env", ".ssh/id"} and z["hiddens"] == 2 and z["count"] == 6
    st, r = save(chat=s.id, zip="all.zip")
    assert st == 200 and set(_zip(r["path"])) == {*MADE, "salaries.csv", "sub/old.md"} and Path(r["path"]).parent == down
    assert {(x["name"], x["why"]) for x in r["left_out"]} == {(".env", "hidden"), (".ssh/id", "hidden")}
    st, r = save(chat=s.id, zip="all.zip", whole=True)
    assert st == 200 and set(_zip(r["path"])) == {*OWN, *MADE}
    st, r = save(chat=s.id)                          # Download all packs the chat's own files, never that zip
    assert st == 200 and set(_zip(r["path"])) == set(MADE) and r["left_out"] == [{"name": "all.zip", "why": "other"}]


def test_a_zip_saved_outside_the_folder_is_checked_too(A, save, down, tmp_path):  # noqa: F811
    from test_ws09_turns import Turns, idle, wait_for
    root, desk = tmp_path / "Mine", tmp_path / "Desktop"
    for d in (root, desk):
        d.mkdir()
    _put(root, OWN)
    s = _chat(A, [("write them", MADE, "Done.")], folder=root)

    def work(n):
        _whole_folder(root)
        (root / "all.zip").replace(desk / "all.zip")
        s.emit({"type": "tool_end", "ok": True, "name": "shell", "output": f"Saved {desk / 'all.zip'}"})
    t = Turns(s, hold=False, on_send=work, reply="It is on your desktop.")
    s.send("zip these on my desktop")
    wait_for(lambda: len(t.sent) == 1, what="the turn")
    idle(s)
    z = _zips(s)[1]["bundle"]["zips"][0]
    assert z["path"] == str(desk / "all.zip") and set(z["other"]) == {"salaries.csv", "sub/old.md"} and set(z["hidden"]) == {".env", ".ssh/id"}
    st, r = save(chat=s.id, zip=z["path"])
    assert st == 200 and ".env" not in _zip(r["path"]) and (desk / "all.zip").exists()


def test_only_a_zip_the_chat_made_is_handed_over(A, save, down, tmp_path):  # noqa: F811
    s, _, _ = _mine(A, tmp_path, "zip these", _whole_folder)
    _put(s.workdir, {"private.zip": "PK"})
    for bad in ("private.zip", "../t.zip", "Plan.md", "/etc/passwd"):
        assert save(chat=s.id, zip=bad)[0] == 400, bad


KEYS = {"server.pem": "x", "id_rsa": "x", "certs/a.p12": "x", "prod.env": "A=1", "credentials.json": "{}", "deploy.key": "abc",
        "notes.txt": "-----BEGIN OPENSSH PRIVATE KEY-----\nabc", "__MACOSX/._a": "x"}


def test_files_that_hold_keys_are_known_by_name_or_by_what_is_in_them(tmp_path):
    from meshpool_harness.ui import bundle_held as BH
    with zipfile.ZipFile(tmp_path / "in.zip", "w") as z:
        z.writestr("a/.env", "k")
    with zipfile.ZipFile(tmp_path / "a.zip", "w") as z:
        for n, v in {**KEYS, "Deck.key": "PK\x03\x04 a Keynote file", "Key results.md": "x", "secrets of tea.md": "x", "environment.md": "x"}.items():
            z.writestr(n, v)
        z.write(tmp_path / "in.zip", "in.zip")
    assert set(BH.check(tmp_path / "a.zip", [])["hidden"]) == {*KEYS, "in.zip"}
    before = (tmp_path / "a.zip").read_bytes()
    r = BH.without(tmp_path / "a.zip", tmp_path / "b.zip")
    assert set(_zip(tmp_path / "b.zip")) == {"Deck.key", "Key results.md", "secrets of tea.md", "environment.md"} and r["count"] == 4
    assert (tmp_path / "a.zip").read_bytes() == before


def test_a_zip_of_nothing_but_keys_is_said_in_words(A, save, down, tmp_path):  # noqa: F811
    s, _, z = _mine(A, tmp_path, "zip my keys", _model_zip("all.zip", [".env"]))
    assert z["hidden"] == [".env"]
    st, r = save(chat=s.id, zip="all.zip")
    assert st == 400 and "nothing else to save" in r["error"] and not list(down.glob("*"))


def test_a_file_from_elsewhere_is_not_said_to_have_been_in_the_folder(A, down, tmp_path):  # noqa: F811
    """A readme the model wrote straight into the zip, or a file from another folder: neither is known to be anyone's."""
    def work(root):
        _model_zip("all.zip", list(MADE))(root)
        with zipfile.ZipFile(root / "all.zip", "a") as z:
            z.writestr("Read me.txt", "Two files.")
    s, zips, z = _mine(A, tmp_path, "zip these", work)
    assert zips == [{*MADE, "Read me.txt"}] and z["other"] == ["Read me.txt"] and "known" not in z


def test_a_file_made_again_after_it_was_packed_is_named(A, down, tmp_path):  # noqa: F811
    def work(root):
        _model_zip("all.zip", list(MADE))(root)
        _put(root, {"Plan.md": "a better plan"})
    s, zips, z = _mine(A, tmp_path, "zip these", work)
    assert z["differs"] == ["Plan.md"] and "other" not in z


def test_what_the_chat_was_given_and_an_earlier_zip_are_not_strangers(A, down, tmp_path):  # noqa: F811
    root = tmp_path / "Mine"
    root.mkdir()
    _put(root, {"list.csv": "3"})
    ask = "zip these\n\nAttached files (in the project folder): list.csv"
    s = _chat(A, [("write them", MADE, "Done."), ("zip these", {}, "Ok."), (ask, _whole_folder, "All in all.zip.")], folder=root)
    zips, ev = _zips(s)
    assert ev["bundle"] == {"zips": [{"path": "all.zip", "count": 4}]}, "the attached file and the first zip are the chat's"


def test_a_zip_under_a_password_is_read_by_its_names(tmp_path):
    from meshpool_harness.ui import bundle_held as BH
    p = tmp_path / "a.zip"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("Plan.md", "plan")
        z.writestr(".env", "k")
    raw = bytearray(p.read_bytes())                  # the mark of an entry under a password, in both of its headers
    for sig, at in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        i = raw.find(sig)
        while i >= 0:
            raw[i + at] |= 1
            i = raw.find(sig, i + 4)
    p.write_bytes(raw)
    _put(tmp_path, {"Plan.md": "plan"})
    c = BH.check(p, [(tmp_path / "Plan.md", "Plan.md")])
    assert c["state"] == "" and c["hidden"] == [".env"] and c["other"] == []


def test_an_arabic_name_written_without_its_mark_is_read(tmp_path):
    from meshpool_harness.ui import bundle_held as BH
    i = zipfile.ZipInfo("خطاب.md")
    i.orig_filename, i.flag_bits = "خطاب.md".encode().decode("cp437"), 0
    assert BH.name_of(i) == "خطاب.md"


def test_a_zip_of_a_stopped_reply_is_checked_too(A, down, tmp_path):  # noqa: F811
    from test_ws09_turns import Turns, idle, wait_for
    root = tmp_path / "Mine"
    root.mkdir()
    _put(root, OWN)
    s = _chat(A, [("write them", MADE, "Done.")], folder=root)
    t = Turns(s, hold=True, on_send=lambda n: _step(s, lambda: _whole_folder(root)))
    s.send("zip these and write a long report")
    wait_for(lambda: (root / "all.zip").exists(), what="the zip")
    s.stop()
    t.release()
    idle(s)
    z = _zips(s)[1]["bundle"]["zips"][0]
    assert set(z["hidden"]) == {".env", ".ssh/id"} and set(z["other"]) == {"salaries.csv", "sub/old.md"}


def test_a_zip_made_again_by_a_later_reply_is_checked_again(A, down, tmp_path):  # noqa: F811
    root = tmp_path / "Mine"
    root.mkdir()
    _put(root, OWN)
    s = _chat(A, [("write them", MADE, "Done."), ("zip the memo", _model_zip("all.zip", ["Annual memo.md"]), "It is in all.zip."),
                  ("add the rest", _whole_folder, "Done.")], folder=root)
    seen = [e["bundle"]["zips"][0] for e in s.view(0)["events"] if e.get("bundle")]
    assert "hidden" not in seen[0] and set(seen[1]["hidden"]) == {".env", ".ssh/id"}
