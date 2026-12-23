"""F2: several files as one result. This file holds the contract of the whole item and the tests of the zip itself;
test_bundle_chat.py tests what goes in for a reply, a chat and a project, test_bundle_ui.py what a person sees.

THE DESIGN. No new tool for the model and no setting. The app knows which files a chat made, so the app makes the zip.

app/meshpool_harness/bundle.py (no model, no network, no server):
  write_zip(dst, items, root=None) -> {path, name, size, count, left_out: [{name, why}]}
      items: [(source path, name in the zip)]. root: when given, a source that resolves outside it, or that is or passes
      through a link or a hidden name, is left out with why "link" or "hidden".
      - Sources are opened with the builtin open(src, "rb") and copied in chunks; the zip is written to
        ".meshpool-<name>.part" beside dst and moved into place when whole. ZIP64 for a file over 1 GB.
      - Names: "/" between folders, Unicode NFC (a Mac gives NFD), the UTF-8 flag; characters, endings and device names
        Windows refuses are replaced; never absolute, never "..". Names that are the same without regard to case get
        " (2)", " (3)" before the ending. An empty file goes in.
      - A file that is not there: why "gone". One that cannot be opened or read to its end: why "locked"; nothing half
        written stays in the zip. When no file could go in: deliver.SaveError with one plain sentence, and no zip.
      - The move is os.replace. A full disk or a folder that may not be written: deliver.SaveError, no ".part" left.
  asks(text) -> "" | "all" | "these": does the message ask for the chat's files in one go ("send me everything",
      "zip these", the same in Arabic). A question about zip files, unpacking one, "everything you know about X", or a
      message with an exception ("all but the draft") is "": the model does those.

app/meshpool_harness/ui/bundle_api.py, one line in routes_extra.AREAS and one in server.EXTRA_PREFIXES:
  POST /api/bundle/save  {chat, turn?, folder? | page?}  or  {project}
      -> {ok, path, name, size, count, left_out}; the zip is in Downloads (deliver.downloads_dir), never over a file
         that is there, and may be shown with /api/fs/reveal. 400 {error} in plain words, 404 for an unknown chat.
      The page never sends a list of files. The server takes them from its own record: the "files" events (new ones)
      and the checkpoint turns of that chat, without build files (workbench.is_build_file) and without what the chat
      deleted, plus what a web page of that list loads (its css, scripts, pictures) inside the chat's folder; a file whose name
      only stands in the page's text, a comment or a sentence is not used by it (ui/bundle_pages.py).
      turn: only that reply (at: the same by the number of one of its events, before its checkpoint is there). folder: only what that reply made in that folder. page: a web page with what it uses.
      Names in the zip are the paths in the chat's folder; a file saved elsewhere (Desktop) is at the top.
      project: each chat's files in a folder named after the chat, the files added to the project in "Reference files".
      The linked folder itself is not copied: it is on the person's computer already.
      The zip is named after the chat, the folder or the project.
  zip_for_reply(session, turn events, good, missing, bad) -> called (by for_event) once in Session._deliver_files before the "files" event:
      when asks() says so and the turn has no zip that opens and holds every file meant, the app makes it in the chat's
      folder, named as the reply claimed ("Both are in both.zip"), else as the person asked, else after the chat. It is
      in the event as a file like any other and as "bundle": {path, count, left_out}, and Undo of the reply removes it.
      Which files: those named in the message, else for "these" the latest reply that made files (this one first), else
      all of the chat. A zip this reply made is not put in itself. No such files: nothing is done, the model answers.
      A message has up to three parts (bundle.request): what comes before the zip ("write two letters and"), the zip, and the
      next job ("then translate the memo"). "these" beside a next job are the files that were there. A name or a word that
      no file goes by is never answered with more files than asked: the app stays out, the model makes the zip. When there
      is then none and the reply speaks of one, the event's bundle is {path: "", why: "unclear" | "not_made"} and the page
      says so with one next step.
  The app chooses only when every word is understood (bundle_clear.py): each word of the request for the zip is a plain one or
      a file's, and what stands beside it is a job of a known kind. Else the model's own zip stays as it is, the model gets
      no note, and the app makes one only of what this very reply made ("now a poster, and zip it") when there is none.
      A word that chooses between versions (final, new, latest, old) is never filler (bundle_which.py): the app is certain
      only when the names of the files answer it (Memo final beside Memo draft). So is one file ("the memo", "the file")
      when there are more of them. Not certain: a zip the model made stays.
  What the app is certain of is held against the model's zip entry by entry: another file of the chat may be in it when no
      names were said, anything else means the zip is made again. In a zip whose choice is the model's, hidden files and the
      person's own files that the message does not speak of are taken out and named (ui/bundle_held.py); "zip this folder"
      is left alone.
  The event also says which files each web page uses ("uses"), for its one card.
  The model is told in a hidden note on such a message that the zip is made for it, so that it does not try commands.

app/meshpool_harness/ui/bundle.js, small calls from preview.js (pvTurnCards), app.js (panelOutputs), projects.js:
  "Download all" ([data-dlall]) in the card row of a reply with two or more files; #oAll in the Artifacts panel; #pjAll
  on a project's Files card. While it works the button says "Saving..." and cannot be pressed twice.
  Then "Saved <name> to Downloads" with Show; a file left out is named with the reason.
  A folder with three or more files of one kind, or more than six, of one reply, and a web page with what it uses, is one card ([data-bundle]) with one
  Download. A zip is a card too, with the number of files in it.
"""
from __future__ import annotations

import builtins
import io
import os
import tracemalloc
import unicodedata
import zipfile

import pytest

from meshpool_harness.core import deliver as DL


@pytest.fixture
def B():
    try:
        from meshpool_harness import bundle
    except ImportError:
        pytest.fail("meshpool cannot put several files in one zip: there is no meshpool_harness.bundle")
    return bundle


def _names(path):
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        return z.namelist()


def test_names_in_every_script_survive_on_windows_and_mac(tmp_path, B):
    given = ["مذكرة الاجتماع.docx", "报告.pdf", "résumé.txt", "خطابات/خطاب ١.docx"]
    items = []
    for n in given:
        p = tmp_path / "src" / n
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(n, encoding="utf-8")
        items.append((p, unicodedata.normalize("NFD", n)))              # as macOS hands them over
    r = B.write_zip(tmp_path / "all.zip", items)
    assert sorted(_names(r["path"])) == sorted(given) and r["count"] == 4 and r["left_out"] == []
    with zipfile.ZipFile(r["path"]) as z:
        assert all(i.flag_bits & 0x800 for i in z.infolist()), "Windows reads a name without the UTF-8 flag as noise"
        assert z.read("مذكرة الاجتماع.docx").decode() == "مذكرة الاجتماع.docx"


def test_names_windows_refuses_are_made_safe_and_nothing_climbs_out(tmp_path, B):
    p = tmp_path / "a.txt"
    p.write_text("x")
    bad = ['Q1: plan?.txt', "con.txt", "folder. /a.txt", "../../up.txt", "/etc/abs.txt", "C:\\x\\y.txt", 'a"b<c>|*.txt']
    names = _names(B.write_zip(tmp_path / "z.zip", [(p, n) for n in bad])["path"])
    assert len(names) == len(bad)
    for n in names:
        assert not n.startswith("/") and not set(n) & set(':*?"<>|\\'), n
        for part in n.split("/"):
            assert part not in ("", ".", "..") and part == part.rstrip(" .") and part.split(".")[0].lower() != "con", n


def test_two_files_of_the_same_name_both_arrive(tmp_path, B):
    items = []
    for i, n in enumerate(["Report.docx", "report.docx", "Report.docx"]):       # one folder on Windows and Mac
        p = tmp_path / str(i) / "f"
        p.parent.mkdir()
        p.write_text(str(i))
        items.append((p, n))
    path = B.write_zip(tmp_path / "z.zip", items)["path"]
    names = _names(path)
    assert len({n.lower() for n in names}) == 3 and all(n.lower().endswith(".docx") for n in names), names
    with zipfile.ZipFile(path) as z:
        assert sorted(z.read(n) for n in names) == [b"0", b"1", b"2"]


def test_a_gone_or_locked_file_is_named_and_the_rest_arrives(tmp_path, B, monkeypatch):
    for n in ("a.txt", "locked.txt", "half.txt", "empty.txt"):
        (tmp_path / n).write_text("" if n == "empty.txt" else n)
    real = builtins.open

    class Half(io.BytesIO):                      # a network drive that goes away after the first piece
        def read(self, *a):
            if self.tell():
                raise OSError(5, "Input/output error")
            return super().read(3)

    def fake(f, *a, **k):
        if str(f).endswith("locked.txt"):
            raise PermissionError(13, "The process cannot access the file because it is being used by another process")
        return Half(b"half a file") if str(f).endswith("half.txt") else real(f, *a, **k)
    monkeypatch.setattr(B, "open", fake, raising=False)
    names = ["half.txt", "a.txt", "gone.txt", "locked.txt", "empty.txt"]
    r = B.write_zip(tmp_path / "z.zip", [(tmp_path / n, n) for n in names])
    assert sorted(_names(r["path"])) == ["a.txt", "empty.txt"] and r["count"] == 2
    assert {x["name"]: x["why"] for x in r["left_out"]} == {"gone.txt": "gone", "locked.txt": "locked", "half.txt": "locked"}


def test_nothing_to_put_in_is_a_sentence_and_no_zip(tmp_path, B):
    with pytest.raises(DL.SaveError) as e:
        B.write_zip(tmp_path / "z.zip", [(tmp_path / "gone.txt", "gone.txt")])
    assert str(e.value).endswith(".") and "Errno" not in str(e.value)
    assert list(tmp_path.iterdir()) == []


def test_a_full_disk_leaves_nothing_behind(tmp_path, B, monkeypatch):
    (tmp_path / "a.txt").write_text("x")
    out = tmp_path / "out"
    out.mkdir()

    def full(*a, **k):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(B.os, "replace", full)
    with pytest.raises(DL.SaveError, match="disk is full"):
        B.write_zip(out / "z.zip", [(tmp_path / "a.txt", "a.txt")])
    assert list(out.iterdir()) == []


@pytest.mark.skipif(os.name == "nt", reason="links need rights on Windows")
def test_links_hidden_files_and_files_outside_stay_out(tmp_path, B):
    root, other = tmp_path / "chat", tmp_path / "other"
    for d in (root / ".git", other):
        d.mkdir(parents=True)
    for p in (root / "a.txt", root / ".env", root / ".git" / "config", other / "secret.txt"):
        p.write_text(p.name)
    (root / "link.txt").symlink_to(other / "secret.txt")
    (root / "dir").symlink_to(other)
    rels = ["a.txt", ".env", ".git/config", "link.txt", "dir/secret.txt", "../other/secret.txt"]
    r = B.write_zip(tmp_path / "z.zip", [(root / x, x) for x in rels], root=root)
    assert _names(r["path"]) == ["a.txt"]
    assert "link.txt" in {x["name"] for x in r["left_out"]}


def test_a_huge_result_does_not_fill_the_memory(tmp_path, B):
    big = tmp_path / "video.mp4"
    with open(big, "wb") as f:
        f.truncate(150_000_000)
    tracemalloc.start()
    try:
        r = B.write_zip(tmp_path / "z.zip", [(big, "video.mp4")])
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 20_000_000, f"{peak // 1_000_000} MB held for one file"
    with zipfile.ZipFile(r["path"]) as z:
        assert z.getinfo("video.mp4").file_size == 150_000_000


@pytest.mark.parametrize("text,want", [
    ("send me everything", "all"), ("Can you give me all the files in one zip?", "all"), ("zip everything please", "all"),
    ("download all of it as one file", "all"), ("أرسل لي كل الملفات", "all"), ("أرسل لي كل شيء في ملف مضغوط", "all"),
    ("zip these", "these"), ("Put both of them in a zip", "these"), ("zip them up for me", "these"),
    ("Write two letters to my landlord and zip them", "these"), ("zip Annual memo.docx and Annual memo.pdf", "these"),
    ("اضغط هذه الملفات", "these"), ("ضع الملفين في ملف zip", "these"),
    ("send me everything you know about Cairo", ""), ("what is in data.zip?", ""), ("unzip photos.zip", ""),
    ("how do I zip a folder on a Mac?", ""), ("what is my zip code", ""), ("add a zip code column to clients.xlsx", ""),
    ("fix the function that zips the logs", ""), ("the zipper on my bag broke, write a complaint", ""),
    ("zip everything except the draft", ""), ("tell me everything", ""), ("don't zip them", ""),
    ("كل شيء عن القاهرة", ""), ("فك ضغط الملف photos.zip", ""), ("", "")])
def test_which_messages_ask_for_one_zip(text, want, B):
    assert B.asks(text) == want


@pytest.mark.parametrize("text", [
    "Write an email asking my client to send me everything", "My boss said send me everything",
    'Reply to him: "I will zip these and send them tomorrow"', "Reply to him: I will zip these and send them tomorrow",
    "Write a polite message asking them to zip the files", "Draft a reply to Sara that says I will zip the files tonight",
    "compare the documents in archive.zip", "summarize the reports in archive.zip", "summarize the reports in the zip file",
    "read these files in the zip I attached", "add these to the archive", "tell Sara to check the numbers and zip these",
    "translate this email:\nHi, please zip these and send them back", "The client wrote:\nHello,\nsend me everything.\nBob",
    'Translate "send me everything" into French', "Hi Sam, please zip these files.\nThanks, Bob\n\nWrite a reply",
    "My assistant will zip these tomorrow", "I will zip these later", "قال مديري أرسل لي كل الملفات",
    "اكتب رسالة لسارة: اضغط الملفات", "قارن المستندات في archive.zip", "اكتب رسالة أطلب منها فيها أن تضغط الملفات",
    "On the site, let visitors download everything as a zip", "add a download link to the page so people get all files in a zip",
    "We need to send everything in a zip to the auditor by Friday. Write a plan for that.",
    "Write a FAQ answer on how customers can download all files as a zip", "build a page where clients get everything in one zip"])
def test_what_is_said_to_someone_else_or_about_a_zip_is_no_request(text, B):
    assert B.asks(text) == ""


@pytest.mark.parametrize("text", [
    "My boss asked for these, so please zip them", "Write an email to Sara and zip these", "Files look good, zip them",
    "I need all of these as a zip", "put these in bakery.zip", "Could you now zip these for me?", "Great work. Zip them!",
    "zip these, then turn the memo into a PDF", "zip these and translate the memo without changing the numbers",
    "Write two emails: one to my bank, one to my landlord, and zip them", "I'd like you to zip these",
    "zip these and write a script for the call", 'zip "Annual memo.docx" and "Plan.docx"', "اكتب رسالتين ثم اضغطهما"])
def test_a_request_beside_other_words_is_still_one(text, B):
    assert B.asks(text) == "these"
