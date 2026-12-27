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
  plain_ask(text) -> bool: is the WHOLE message a plain ask for every file ("send me everything", "zip these", the same in
      Arabic)? One word more ("the final files", "for Sara", an attached file) and it is not.
  wants_zip(text) -> bool: only for the sentence "There is no zip in this reply". It never changes a file.

app/meshpool_harness/ui/bundle_api.py, one line in routes_extra.AREAS and one in server.EXTRA_PREFIXES:
  POST /api/bundle/save  {chat, turn?, folder? | page?}  or  {project}
      -> {ok, path, name, size, count, left_out}; the zip is in Downloads (deliver.downloads_dir), never over a file
         that is there, and may be shown with /api/fs/reveal. 400 {error} in plain words, 404 for an unknown chat.
      The page never sends a list of files. The server takes them from its own record: the "files" events (new ones)
      and the checkpoint turns of that chat, without build files (workbench.is_build_file) and without what the chat
      deleted, plus what a web page of that list loads (its css, scripts, pictures) inside the chat's folder; a file whose name
      only stands in the page's text, a comment or a sentence is not used by it (ui/bundle_pages.py).
      turn: only that reply, with what its message had made until that turn ended (a message can have two turns). at, t: the
      same by the place and the time of its "files" event, before its checkpoint is there; the time decides, places move.
      A reply that is gone: 400 with gone: "reply", and the page offers the whole chat. folder: only what that reply made in that folder. page: a web page with what it uses.
      Names in the zip are the paths in the chat's folder; a file saved elsewhere (Desktop) is at the top.
      project: each chat's files in a folder named after the chat, the files added to the project in "Reference files".
      The linked folder itself is not copied: it is on the person's computer already.
      The zip is named after the chat, the folder or the project.
  THE RULE FOR ZIPS (the session lead's, after four reviews each found a new sentence that was read wrongly):
  1. The app never replaces, remakes or changes a zip the model made.
  2. The app makes a zip by itself only when the reply has none and plain_ask() is true. It holds every file the chat made.
     Only then does the model get a hidden note. In every other case the app makes none and does not guess: "Download all"
     and one plain sentence are the answer.
  3. Every zip the model made is held against the files of the chat (ui/bundle_held.py: size and checksum), never against
     the words of the message. The card names what the chat did not make and was not given. Hidden files and files that
     hold keys stay out of what the card's Download gives ({chat, zip: path}); they are named, with one click to have them
     too ({..., whole: true}). The zip on disk is not changed.
  4. A file that a sentence of the reply says is in the zip and is not, a zip that is empty, one that does not open: the
     card says so, from the list of contents.
  In the event: "bundle": {zips: [{path, count, state?, other?, others?, known?, differs?, hidden?, hiddens?, lacks?}],
  left_out?, error?, none?}. none: no zip where one was wanted, with the number of files the chat has.
  The event also says which files each web page uses ("uses"), for its one card.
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


@pytest.mark.parametrize("text", [
    "send me everything", "Can you give me all the files in one zip?", "zip everything please", "download all the files as a zip",
    "zip these", "Zip these files.", "zip all the files", "zip them up for me", "Great work. Zip them!", "Could you now zip these for me?",
    "put them all in one zip", "I need all of these as a zip", "I want everything as one download", "can you zip all this for me",
    "combine these into one zip", "send me all the files in one go", "اجمع هذه الملفات في ملف مضغوط واحد", "ارسلها لي في ملف مضغوط",
    "bundle these into one zip", "zip these as Bakery.zip", "make a zip of everything you made", "send me all the files in this chat",
    "أرسل لي كل الملفات", "أرسل لي كل شيء في ملف مضغوط", "اضغط هذه الملفات", "اضغطها", "ضع كل الملفات في ملف zip", "اضغط كل الملفات من فضلك"])
def test_a_plain_ask_for_everything(text, B):
    assert B.plain_ask(text)


OUT = """zip these but skip the salary notes|zip everything, don't include the salary notes|zip these minus the notes|zip these, no notes please|
zip these, leave the notes out|zip all files, ignoring Salary notes.md|zip these files, the notes are private so keep them out|
zip all the files. Do not include the notes.|Do not include the notes. Zip the rest.|zip these, salary notes stay here|zip these - salary notes|
zip everything bar the salary notes|zip these save for the salary notes|zip these sans salary notes|zip these (not the salary notes)|
The salary notes are just for me. Zip everything|zip these and send the salary notes separately|zip these. I'll send the salary notes myself|
zip these and make sure the salary notes stay home|zip these, then remove the salary notes from it|zip these, salary notes|zip both|
zip these. The salary notes can wait|zip everything Sara may see|zip everything except the salary notes|
اضغط كل الملفات من غير Salary notes.md|اضغط الملفات دون الملاحظات|اضغط كل الملفات ولا تضف Salary notes.md|اضغط الملفات ما عدا الملاحظات|
اضغط هذه الملفات بلا الملاحظات|اضغط هذه الملفات واترك الملاحظات|اضغط هذه الملفات، الملاحظات لي فقط""".replace("\n", "").split("|")


# Every message of the four reviews in which something narrows, or that is about another zip, or said to someone else.
@pytest.mark.parametrize("text", [
    *OUT, "zip the final memo and the final plan", "zip the latest versions", "zip the new files", "zip the marketing plan", "zip the market report",
    "zip the client offer and the terms", "zip everything for the client", "zip the letters for Sara", "zip the docs and the sheet",
    "zip the attached files", "zip my files", "zip the project files", "zip this folder", "zip it", "zip the memo as pdf", "zip the documents",
    "zip Annual memo.docx and Annual memo.pdf", "Write two letters to my landlord and zip them", "zip these, then turn the memo into a PDF",
    "zip these\n\nAttached files (in the project folder): list.csv", "send me everything you know about Cairo", "what is in data.zip?",
    "unzip photos.zip", "how do I zip a folder on a Mac?", "what is my zip code", "tell me everything", "don't zip them", "zip code for these",
    "Write an email asking my client to send me everything", "My boss said send me everything", "compress these", "archive these", "save everything",
    'Reply to him: "I will zip these and send them tomorrow"', "add these to the archive", 'Translate "send me everything" into French',
    "On the site, let visitors download everything as a zip", "build a page where clients get everything in one zip",
    "add a zip code column to clients.xlsx", "fix the function that zips the logs", "send me everything.\n> the salaries stay here",
    "كل شيء عن القاهرة", "فك ضغط الملف photos.zip", "قال مديري أرسل لي كل الملفات", "اضغط الملفات النهائية", "اضغط الملفات المرفقة",
    "اضغط الرسائل", "اضغط المذكرة والخطة", "اكتب رسالتين ثم اضغطهما", ""])
def test_anything_more_is_no_plain_ask(text, B):
    assert not B.plain_ask(text)


# "One file" is one merged document and "a folder" is a folder; "all of them" can answer a question of the model's.
@pytest.mark.parametrize("text", [
    "combine these into one file", "put them in one file", "combine all the files into one file", "turn these into one file", "put them in a folder",
    "save all these in a folder", "put everything in one file", "send me everything as one file", "give me all of it in a single file", "these in one file",
    "download all of it as one file", "export all files to a folder", "collect these into a new folder",
    "I want all of them", "give me all of these", "send them all", "I'd like all of it", "I need them all please",
    "اجمع هذه الملفات في ملف واحد", "ضعها في ملف واحد", "ضع كل الملفات في مجلد", "اجمعها في ملف واحد", "أرسل كلها", "أعطني الكل"])
def test_one_merged_file_or_a_folder_is_no_zip(text, B):
    assert not B.plain_ask(text) and not B.wants_zip(text)


@pytest.mark.parametrize("text,want", [
    ("zip the memo and the plan", True), ("write two invoices and zip them", True), ("put both of them in a zip", True),
    ("give me the letters as a zip", True), ("اضغط المذكرة والخطة", True), ("ضع الرسالتين في ملف مضغوط", True),
    ("what is my zip code?", False), ("add a zip code column to clients.xlsx", False), ("how do I zip a folder on a Mac?", False),
    ("unzip photos.zip", False), ("compare the documents in archive.zip", False), ("fix the function that zips the logs", False),
    ("Write an email asking my client to zip the files", False), ("My boss said zip these", False), ("كيف أضغط ملفا", False),
    ("Reply to him: I will zip these and send them tomorrow", False), ("On the site, let visitors download everything as a zip", False)])
def test_which_messages_are_told_that_there_is_no_zip(text, want, B):
    assert B.wants_zip(text) is want
