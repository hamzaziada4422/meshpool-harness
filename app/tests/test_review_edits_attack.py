"""Putting changes back (review_edits.py) in the less tidy cases: old text encodings, renames, empty files and new folders,
two chats in one folder, and Undo of a later reply after an earlier one was put back."""
from __future__ import annotations

import docx
import review_support as R

from meshpool_harness import review_edits as RE
from meshpool_harness.checkpoints import Checkpoints


def _turn(cp, edit) -> int:
    cp.begin_turn("a reply")
    with cp.tool("shell", {"command": ["edit"]}):
        edit()
    cp.end_turn()
    return cp.turns()[-1]["n"]


def _chat(tmp_path, d, name="a") -> Checkpoints:
    return Checkpoints(str(d), tmp_path / f"store-{name}", mode="journal", shared=tmp_path / "shared")


def _para(p, i, text) -> None:
    d = docx.Document(p)
    d.paragraphs[i].runs[0].text = text
    d.save(p)


def test_odd_text_files_renames_and_new_folders_go_back_exactly(tmp_path):
    d = tmp_path / "Shop"
    (d / "old").mkdir(parents=True)
    files = {"latin.txt": "caf\xe9\nx\n".encode("latin-1"), "empty.txt": b"", "no newline.txt": b"a\nb", "crlf.txt": b"a\r\nb\r\nc\r\n",
             "wide.txt": "hi\nyo\n".encode("utf-16"), "letter.txt": b"Dear Sara\n", "old/x y'&<b>.txt": b"1\n2\n"}
    for n, data in files.items():
        (d / n).write_bytes(data)

    def edit():
        for n in ("latin.txt", "no newline.txt", "crlf.txt"):
            (d / n).write_bytes(files[n].replace(b"a", b"A") + b"more")
        (d / "empty.txt").write_bytes(b"new\n")
        (d / "wide.txt").write_bytes("hi\nya\n".encode("utf-16"))
        (d / "letter.txt").rename(d / "Letter 2.txt")
        (d / "old/x y'&<b>.txt").unlink()
        (d / "old").rmdir()
        (d / "new").mkdir()
        (d / "new/a.md").write_text("q")
    cp = _chat(tmp_path, d)
    n = _turn(cp, edit)
    after = {p.relative_to(d).as_posix(): p.read_bytes() for p in d.rglob("*") if p.is_file()}
    assert not RE.put_back(cp, n)["why"]
    assert {p.relative_to(d).as_posix(): p.read_bytes() for p in d.rglob("*") if p.is_file()} == files and not (d / "new").exists()
    assert not RE.put_back(cp, n, again=True)["why"]
    assert {p.relative_to(d).as_posix(): p.read_bytes() for p in d.rglob("*") if p.is_file()} == after


def test_two_chats_in_one_folder_each_put_back_only_their_own(tmp_path):
    d = tmp_path / "Shop"
    d.mkdir()
    R.make_files(d)
    f = d / "Proposal.docx"
    one, two = _chat(tmp_path, d, "a"), _chat(tmp_path, d, "b")
    a = _turn(one, lambda: _para(f, 1, "From the first chat."))
    b = _turn(two, lambda: _para(f, 3, "From the second chat."))
    assert not RE.put_back(one, a)["why"]
    assert R.doc_text(f) == [*R.PARAS[:3], "From the second chat."]
    assert not RE.put_back(two, b)["why"]
    assert R.doc_text(f) == R.PARAS


def test_undo_of_a_later_reply_keeps_what_was_put_back_in_an_earlier_one(tmp_path):
    d = tmp_path / "Shop"
    d.mkdir()
    R.make_files(d)
    f, cp = d / "Proposal.docx", _chat(tmp_path, d)
    a = _turn(cp, lambda: _para(f, 1, "The price is 120 pounds a month."))
    b = _turn(cp, lambda: _para(f, 3, "Payment is due in 14 days."))
    RE.put_back(cp, a)
    assert not cp.revert_to_before(b)["kept"]
    assert R.doc_text(f) == R.PARAS
