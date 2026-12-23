"""F2: which files go in the zip of a reply, a chat and a project, and that "zip these" ends with a zip whatever the
model does. The contract is in test_bundle.py. Real Sessions; the model is a script (test_ws09_turns.Turns)."""
from __future__ import annotations

import json
import os
import sys
import threading
import urllib.error
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_ws09_turns import A, Turns, idle, mk, wait_for  # noqa: E402,F401


@pytest.fixture
def down(tmp_path, monkeypatch):
    d = tmp_path / "Downloads"
    monkeypatch.setenv("MH_DOWNLOADS_DIR", str(d))
    return d


@pytest.fixture
def save(A, down):  # noqa: F811
    from meshpool_harness.ui import server as S
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), S.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def call(**body):
        req = urllib.request.Request(f"http://127.0.0.1:{httpd.server_address[1]}/api/bundle/save", method="POST",
                                     data=json.dumps(body).encode(),
                                     headers={"X-Meshpool-Token": S.TOKEN, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")
    yield call
    httpd.shutdown()
    httpd.server_close()


def _put(root, files):
    for n, text in files.items():
        p = Path(root) / n
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")


def _chat(A, turns, folder=None, title="Bakery plan"):  # noqa: F811
    """A chat whose n-th reply writes the files of turns[n] ({name: text}, or a function)."""
    s = mk(A) if folder is None else A.Session(workdir=str(folder), harness="meshpool-code", kind="code")
    s.ctx_pending, s.state = False, "idle"
    A.LIVE[s.id] = s                                   # an open chat, as the app keeps it (its transcript is written later)
    A.write_meta(s.id, title=title, renamed=True)

    def work(n):
        step = turns[n][1]
        step(Path(s.workdir)) if callable(step) else _put(s.workdir, step)
    t = Turns(s, hold=False, on_send=work)
    for n, (ask, _, reply) in enumerate(turns):
        t.reply = reply
        s.send(ask)
        wait_for(lambda n=n: len(t.sent) == n + 1, what="the turn")
        idle(s)
        wait_for(lambda n=n: sum(e["type"] == "checkpoint" for e in s.view(0)["events"]) == n + 1, what="the checkpoint")
    s.bodies = t.sent
    return s


def _zip(path):
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        return {n: z.read(n).decode("utf-8", "replace") for n in z.namelist() if not n.endswith("/")}


TWO = {"Annual memo.md": "memo", "letters/خطاب.md": "letter"}


# ------------------------------------------------------------------------------------------ Download all
def test_a_reply_and_a_chat_are_saved_as_one_zip(A, save, down):  # noqa: F811
    s = _chat(A, [("write a memo and a letter", TWO, "Done."), ("and a list", {"list.csv": "a,b"}, "Done.")])
    st, r = save(chat=s.id, turn=1)
    assert st == 200, r
    assert _zip(r["path"]) == TWO and r["count"] == 2 and r["left_out"] == []
    assert Path(r["path"]).parent == down and r["name"] == "Bakery plan.zip"
    st, r2 = save(chat=s.id)
    assert st == 200 and _zip(r2["path"]) == {**TWO, "list.csv": "a,b"}
    assert r2["path"] != r["path"] and Path(r["path"]).exists(), "a second save went over the first"


def test_a_chat_that_is_not_open_is_saved_too(A, save):  # noqa: F811
    s = _chat(A, [("write a memo and a letter", TWO, "Done.")])
    s._persist()                                       # the app writes it within a second
    s.close()
    A.LIVE.pop(s.id)
    st, r = save(chat=s.id, turn=1)
    assert st == 200, r
    assert _zip(r["path"]) == TWO and r["name"] == "Bakery plan.zip"
    assert s.id not in A.LIVE, "a download started the chat's agent"


def test_what_the_chat_deleted_later_is_not_in_the_chats_zip(A, save):  # noqa: F811
    s = _chat(A, [("write a memo and a letter", TWO, "Done.")])
    s.emit({"type": "user", "text": "delete the memo"})
    s.emit({"type": "checkpoint", "turns": [{"n": 2, "changed": [{"path": "Annual memo.md", "status": "deleted"}]}]})
    (Path(s.workdir) / "Annual memo.md").unlink()
    st, r = save(chat=s.id)
    assert st == 200 and list(_zip(r["path"])) == ["letters/خطاب.md"] and r["left_out"] == [], r


def test_a_file_that_is_gone_is_named(A, save):  # noqa: F811
    s = _chat(A, [("write a memo and a letter", TWO, "Done.")])
    (Path(s.workdir) / "Annual memo.md").unlink()
    st, r = save(chat=s.id, turn=1)
    assert st == 200, r
    assert list(_zip(r["path"])) == ["letters/خطاب.md"]
    assert r["left_out"] == [{"name": "Annual memo.md", "why": "gone"}]
    (Path(s.workdir) / "letters/خطاب.md").unlink()
    st, r = save(chat=s.id, turn=1)
    assert st == 400 and r["error"].endswith("."), r


@pytest.mark.skipif(os.name == "nt", reason="links need rights on Windows")
def test_only_the_chats_own_files_get_in(A, save, tmp_path):  # noqa: F811
    _put(tmp_path, {"private/secret.md": "secret"})

    def work(root):
        _put(root, {**TWO, ".env": "KEY=1", "site/index.html":
                    '<link href="a.css"><img src="../.env"><img src="/etc/passwd"><img src="../../private/secret.md">',
                    "site/a.css": "b{}"})
        (root / "link.md").symlink_to(tmp_path / "private/secret.md")
        (root / "all").symlink_to(tmp_path / "private")
    _put(A.PROJ, {"mine before.md": "the person's own file"})
    s = _chat(A, [("write them", work, "Saved link.md and all/secret.md.")])
    st, r = save(chat=s.id)
    assert st == 200, r
    assert set(_zip(r["path"])) == {*TWO, "site/index.html", "site/a.css"}
    for bad in ({"folder": "../private"}, {"folder": "all"}, {"page": "../../private/secret.md"}):
        assert save(chat=s.id, turn=1, **bad)[0] in (400, 404), bad
    st, r = save(chat="no-such-chat")
    assert st == 404 and r["error"].lower() != "not found", "an unknown chat is said in words"


def test_a_website_and_a_folder_keep_their_structure(A, save):  # noqa: F811
    site = {"site/index.html": '<link rel=stylesheet href="css/main.css?v=2"><script src="./js/app.js"></script>'
                               '<img src="img/%D8%B4%D8%B9%D8%A7%D8%B1.svg"><a href="https://example.com/x.js">x</a>',
            "site/css/main.css": "@font-face{src:url('../fonts/a.woff2')}", "site/js/app.js": "1", "site/img/شعار.svg": "<svg/>",
            "site/fonts/a.woff2": "font"}
    letters = {f"letters/{i}.md": str(i) for i in range(3)}
    s = _chat(A, [("a site and three letters", {**site, **letters}, "Done.")])
    st, r = save(chat=s.id, turn=1, page="site/index.html")
    assert st == 200, r
    assert _zip(r["path"]) == site and r["name"] == "site.zip"
    st, r = save(chat=s.id, turn=1, folder="letters")
    assert st == 200 and _zip(r["path"]) == letters and r["name"] == "letters.zip"
    st, r = save(chat=s.id, turn=1)
    assert st == 200 and _zip(r["path"]) == {**site, **letters}


def test_a_project_is_one_zip_with_a_folder_for_each_chat(A, save):  # noqa: F811
    from meshpool_harness import project_store as PS
    p, q = PS.create("Q3 تقرير"), PS.create("Other")
    PS.knowledge_add(p["id"], "brief.md", b"brief")
    for pid, title, text in ((p["id"], "North", "n"), (p["id"], "South", "s"), (q["id"], "Else", "other")):
        s = _chat(A, [("write it", {"report.md": text}, "Done.")], folder=PS.new_scratch(pid), title=title)
        A.write_meta(s.id, project_id=pid)
    st, r = save(project=p["id"])
    assert st == 200, r
    assert _zip(r["path"]) == {"North/report.md": "n", "South/report.md": "s", "Reference files/brief.md": "brief"}
    assert r["name"] == "Q3 تقرير.zip"
    st, r = save(project=PS.create("Empty")["id"])
    assert st == 400 and r["error"].endswith("."), r


# ------------------------------------------------------------------------------------------ "zip these"
def _last_files(s):
    evs = s.view(0)["events"]
    start = max(i for i, e in enumerate(evs) if e["type"] == "user")
    return next((e for e in evs[start:] if e["type"] == "files"), {"files": [], "missing": [], "broken": []})


def _zips(s):
    ev = _last_files(s)
    return [f for f in ev["files"] if f["name"].endswith(".zip") and f.get("new")], ev


def _half(root):
    with zipfile.ZipFile(root / "both.zip", "w") as z:
        z.write(root / "Annual memo.md", "Annual memo.md")


@pytest.mark.parametrize("ask", ["zip these", "send me everything", "اضغط هذه الملفات"])
@pytest.mark.parametrize("model", ["claims it", "says it cannot", "half", "broken"])
def test_the_person_gets_the_zip_whatever_the_model_does(A, down, ask, model):  # noqa: F811
    work = {"half": _half, "broken": lambda r: (r / "both.zip").write_bytes(b"PK not a zip")}.get(model, {})
    reply = "I am not able to make zip files." if model == "says it cannot" else "Both are in both.zip."
    s = _chat(A, [("write a memo and a letter", TWO, "Done."), (ask, work, reply)])
    zips, ev = _zips(s)
    assert len(zips) == 1, f"the person asked for a zip and got {[f['name'] for f in ev['files']]}"
    assert _zip(zips[0]["abs"]) == TWO
    assert ev["bundle"]["count"] == 2 and ev["bundle"]["path"] == zips[0]["path"]
    assert not ev["missing"] and not ev["broken"]
    if model != "says it cannot":
        assert zips[0]["name"] == "both.zip", "the reply names a file that is not there"
    assert any(c["path"] == zips[0]["path"] for c in s.view(0)["turns"][-1]["changed"]), "Undo leaves the zip behind"


def test_files_made_and_zipped_in_one_message(A, down):  # noqa: F811
    s = _chat(A, [("a note", {"old note.md": "old"}, "Done."), ("write a memo and a letter and zip them", TWO, "Done.")])
    zips, _ = _zips(s)
    assert len(zips) == 1 and _zip(zips[0]["abs"]) == TWO


def test_only_the_files_the_person_named(A, down):  # noqa: F811
    s = _chat(A, [("three files", {**TWO, "list.csv": "a"}, "Done."), ("zip Annual memo.md and list.csv", {}, "Done.")])
    zips, _ = _zips(s)
    assert len(zips) == 1 and set(_zip(zips[0]["abs"])) == {"Annual memo.md", "list.csv"}


def test_a_good_zip_of_the_models_own_is_left_alone(A, down):  # noqa: F811
    def good(root):
        for name in ("both.zip", "both again.zip"):                       # and a model that does it twice
            with zipfile.ZipFile(root / name, "w") as z:
                for n in TWO:
                    z.write(root / n, n)
    s = _chat(A, [("write a memo and a letter", TWO, "Done."), ("zip these", good, "Both are in both.zip.")])
    zips, _ = _zips(s)
    assert {f["name"] for f in zips} == {"both.zip", "both again.zip"}, "a zip of the app's own on top"


def test_a_zip_the_person_had_is_never_written_over(A, down):  # noqa: F811
    _put(A.PROJ, {"both.zip": "mine", "Bakery plan.zip": "mine"})
    s = _chat(A, [("write a memo and a letter", TWO, "Done."), ("zip these", {}, "Both are in both.zip.")])
    zips, _ = _zips(s)
    assert len(zips) == 1 and _zip(zips[0]["abs"]) == TWO
    assert (A.PROJ / "both.zip").read_text() == "mine" and (A.PROJ / "Bakery plan.zip").read_text() == "mine"


def test_the_model_is_told_and_other_messages_are_left_alone(A, down):  # noqa: F811
    s = _chat(A, [("write a memo and a letter", TWO, "Done."), ("zip these", {}, "Here."), ("what is my zip code?", {}, "?")])
    assert "zip" in s.bodies[1].partition("\u200b")[2].lower(), "the model tries commands for a zip the app makes"
    assert "zip" not in s.bodies[2].partition("\u200b")[2].lower()
    assert _zips(s)[0] == []


@pytest.mark.skipif(os.name == "nt", reason="links need rights on Windows")
def test_a_link_to_someone_elses_new_file_stays_out(A, save, tmp_path):  # noqa: F811
    """A file written outside the folder during the turn, that no step reported, with a link to it in the folder."""
    def work(root):
        _put(root, TWO)
        _put(tmp_path, {"private/fresh secret.md": "secret"})
        (root / "link.md").symlink_to(tmp_path / "private/fresh secret.md")
    s = _chat(A, [("write them", work, "Saved link.md."), ("send me everything", {}, "Here.")])
    st, r = save(chat=s.id)
    assert st == 200 and set(_zip(r["path"])) == set(TWO), r
    assert _zip(_zips(s)[0][0]["abs"]) == TWO


def test_two_replies_with_one_file_each_are_both_meant(A, down):  # noqa: F811
    s = _chat(A, [("a memo", {"memo.md": "m"}, "Done."), ("a letter", {"letter.md": "l"}, "Done."), ("zip them", {}, "Ok.")])
    assert set(_zip(_zips(s)[0][0]["abs"])) == {"memo.md", "letter.md"}


def test_the_files_go_by_what_they_are(A, down):  # noqa: F811
    s = _chat(A, [("three", {"Sales memo.md": "m", "data.csv": "1", "notes.md": "n"}, "Done."),
                  ("bundle the memo and the spreadsheet together", {}, "Ok.")])
    assert set(_zip(_zips(s)[0][0]["abs"])) == {"Sales memo.md", "data.csv"}


def test_attached_files_are_what_these_means(A, down):  # noqa: F811
    s = _chat(A, [("a memo", {"memo.md": "m"}, "Done.")])
    box = s.attachments_dir()
    _put(box, {"a, b.txt": "1", "c.txt": "2"})
    _put(A.PROJ, {"list.csv": "3"})
    t = Turns(s, hold=False, reply="Ok.")
    s.send(f"zip these\n\nAttached files (in the project folder): list.csv\n\n"
           f"Attached files (in meshpool's attachments for this chat): {box / 'a, b.txt'}, {box / 'c.txt'}")
    wait_for(lambda: len(t.sent) == 1, what="the turn")
    idle(s)
    assert _zip(_zips(s)[0][0]["abs"]) == {"a, b.txt": "1", "c.txt": "2", "list.csv": "3"}


def test_a_file_the_chat_did_not_make_is_left_to_the_model(A, down):  # noqa: F811
    """Half of what was asked for is never delivered as if it were all of it."""
    _put(A.PROJ, {"budget.csv": "mine"})
    s = _chat(A, [("a memo", {"memo.md": "m"}, "Done."), ("zip memo.md and budget.csv", {}, "Ok."),
                  ("write a.md and b.md and zip them", {"a.md": "a"}, "Done.")])
    assert _zips(s)[0] == [] and "zip" not in s.bodies[1].partition("\u200b")[2].lower()


def test_the_persons_own_file_by_its_name_is_left_to_the_model(A, down):  # noqa: F811
    _put(A.PROJ, {"notes.txt": "mine"})
    s = _chat(A, [("a sheet", {"model.csv": "m", "plan.md": "p"}, "Done."),
                  ("bundle the spreadsheet and my notes together so I can email them", {}, "Ok.")])
    assert _zips(s)[0] == []


def test_one_file_and_everything_is_that_file(A, down):  # noqa: F811
    s = _chat(A, [("a memo", {"memo.md": "m"}, "Done."), ("send me everything", {}, "Here.")])
    assert [f["name"] for f in _last_files(s)["files"]] == ["memo.md"]


def test_a_full_disk_is_said_and_the_reply_still_ends(A, down, monkeypatch):  # noqa: F811
    from meshpool_harness import bundle as B
    s = _chat(A, [("write a memo and a letter", TWO, "Done.")])

    def full(*a, **k):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(B, "_write", full)
    t = Turns(s, hold=False, reply="Both are in both.zip.")
    s.send("zip these")
    wait_for(lambda: len(t.sent) == 1, what="the turn")
    idle(s)
    zips, ev = _zips(s)
    assert zips == [] and "disk is full" in ev["bundle"]["error"]


def test_a_website_says_which_files_belong_to_it(A, down):  # noqa: F811
    site = {"index.html": '<link rel=stylesheet href=style.css><img src="logo.svg">', "style.css": "b{}", "logo.svg": "<svg/>"}
    s = _chat(A, [("a site", {**site, "memo.md": "m"}, "Done.")])
    assert _last_files(s)["uses"] == {"index.html": ["style.css", "logo.svg"]}


# ------------------------------------------------------------------------------------------ a second job in the message
FIRST = ("write a memo and a letter", TWO, "Done.")


def _asked(A, ask, made=None, reply="The zip is below.", first=FIRST):  # noqa: F811
    s = _chat(A, [first, (ask, made or {}, reply)])
    zips, ev = _zips(s)
    return s, [set(_zip(z["abs"])) for z in zips], ev


@pytest.mark.parametrize("ask,made", [
    ("zip these and then write a summary of both", {"summary.md": "s"}),
    ("zip these, then translate the memo into Arabic", {"memo ar.md": "m"}),
    ("zip these, then translate Annual memo.md into Arabic", {"memo ar.md": "m"}),
    ("zip these and write a short email to Sara", {}), ("write a short email to Sara and zip these", {}),
    ("Zip the files and add a short note about what is in it", {}), ("zip these. Then summarize both as summary.md", {"summary.md": "s"}),
    ("send me everything in a zip and write a short email to Sara", {}), ("اضغط هذه الملفات ثم ترجم المذكرة", {"memo ar.md": "m"})])
def test_these_are_the_files_that_were_there_whatever_else_is_asked(A, down, ask, made):  # noqa: F811
    s, zips, ev = _asked(A, ask, made)
    assert zips == [set(TWO)], (zips, ev)
    assert "zip" in s.bodies[-1].partition("\u200b")[2]


@pytest.mark.parametrize("ask", ["zip them tonight please", "zip these real quick", "zip both and nothing else", "zip the new files",
                                 "zip the final versions", "zip just these two", "put them all in one zip and email it to me"])
def test_plain_ways_to_say_these(A, down, ask):  # noqa: F811
    assert _asked(A, ask)[1] == [set(TWO)]


def test_a_new_name_for_the_zip(A, down):  # noqa: F811
    s, zips, ev = _asked(A, "zip these and change the name to Bakery.zip")
    assert zips == [set(TWO)] and _zips(s)[0][0]["name"] == "Bakery.zip"


@pytest.mark.parametrize("ask,made,want", [
    ("zip the files and add a note about what is in it", {"note.md": "n"}, {*TWO, "note.md"}),
    ("zip the memo and add the letter", {}, set(TWO)),
    ("write a summary of the memo and zip both", {"summary.md": "s"}, {"Annual memo.md", "summary.md"}),
    ("translate the memo into Arabic and zip them", {"memo ar.md": "m"}, {"Annual memo.md", "memo ar.md"}),
    ("fix the date in the memo and zip these", {"Annual memo.md": "memo 2"}, set(TWO)),
    ("write two letters to my bank and put them in a zip", {"bank 1.md": "1", "bank 2.md": "2"}, {"bank 1.md", "bank 2.md"}),
    ("write a poster in a zip", {"poster.md": "1"}, {"poster.md"}), ("write a poster and zip it", {"poster.md": "1"}, {"poster.md"})])
def test_the_new_file_goes_in_when_it_is_meant(A, down, ask, made, want):  # noqa: F811
    assert _asked(A, ask, made)[1] == [want]


def test_a_zip_that_is_not_there_is_never_promised_in_silence(A, down):  # noqa: F811
    s, zips, ev = _asked(A, "write two invoices and zip them")
    assert zips == [] and ev["bundle"]["why"] == "not_made", ev
    assert "do not speak of a zip" in s.bodies[-1], "the model is told what to say when it made nothing"
    s, zips, ev = _asked(A, "zip just the pricing sheet")
    assert zips == [] and ev["bundle"]["why"] == "unclear", ev
    assert "zip" not in s.bodies[-1].partition("\u200b")[2].lower(), "the model may make it when the app cannot tell"
    s, zips, ev = _asked(A, "zip just the pricing sheet", reply="I do not see a pricing sheet, so I made no zip.")
    assert zips == [] and "bundle" not in ev


# ------------------------------------------------------------------------------------------ only what was asked for
@pytest.mark.parametrize("ask,want", [
    ("zip just the memo", "Annual memo.md"), ("zip the memo and nothing else", "Annual memo.md"), ("only zip the memo", "Annual memo.md"),
    ("zip only the letter", "letters/خطاب.md"), ("zip the letter", "letters/خطاب.md"), ("put just the letter in a zip", "letters/خطاب.md"),
    ("zip the memo alone please", "Annual memo.md"), ("make a zip with only the memo", "Annual memo.md"),
    ("zip just the memo, then write an email to Sara", "Annual memo.md")])
def test_only_one_file_is_only_that_file(A, down, ask, want):  # noqa: F811
    s, zips, _ = _asked(A, ask)
    assert zips == [{want}] and _zips(s)[0][0]["name"] == Path(want).stem + ".zip"


def test_a_word_that_fits_two_files_takes_the_one_that_fits_best(A, down):  # noqa: F811
    first = ("three", {"Sales memo.md": "m", "Sales data.csv": "1", "HR memo.md": "h"}, "Done.")
    assert _asked(A, "zip the sales memo", first=first)[1] == [{"Sales memo.md"}]


def test_a_name_no_file_goes_by_does_not_bring_the_others(A, down):  # noqa: F811
    assert _asked(A, "zip the memo and the pricing sheet", reply="Ok.")[1] == []


# ------------------------------------------------------------------------------------------ a file that is to stay out
THREE = {"Annual memo.md": "memo", "Plan.md": "plan", "Salary notes.md": "SALARY"}
OUT = """zip these but skip the salary notes|zip everything, don't include the salary notes|zip these minus the notes|zip these, no notes please|
zip these, leave the notes out|zip all files, ignoring Salary notes.md|zip these files, the notes are private so keep them out|
zip all the files. Do not include the notes.|Do not include the notes. Zip the rest.|zip these, salary notes stay here|zip these - salary notes|
zip everything bar the salary notes|zip these save for the salary notes|zip these sans salary notes|zip these (not the salary notes)|
The salary notes are just for me. Zip everything|zip these and send the salary notes separately|zip these. I'll send the salary notes myself|
zip these and make sure the salary notes stay home|zip these, then remove the salary notes from it|zip these, salary notes|zip both|
zip these. The salary notes can wait|zip everything Sara may see|zip everything except the salary notes|
اضغط كل الملفات من غير Salary notes.md|اضغط الملفات دون الملاحظات|اضغط كل الملفات ولا تضف Salary notes.md|اضغط الملفات ما عدا الملاحظات|
اضغط هذه الملفات بلا الملاحظات|اضغط هذه الملفات واترك الملاحظات|اضغط هذه الملفات، الملاحظات لي فقط""".replace("\n", "").split("|")


def _model_zip(name, names, more=None):
    def work(root):
        _put(root, more or {})
        with zipfile.ZipFile(root / name, "w") as z:
            for n in names:
                z.write(root / n, n)
    return work


@pytest.mark.parametrize("ask", OUT)
def test_a_file_that_is_to_stay_out_never_gets_in(ask):
    """Whatever the words: the app picks no files, so it writes no zip and tells the model nothing about one."""
    from meshpool_harness.ui import bundle_api as BA
    root = Path("/chat")
    none = {"files": {}, "dropped": set(), "zips": [], "attached": []}
    rs = [{**none, "files": {n: BA._row(root / n, n, root) for n in THREE}}]
    assert BA._pick(rs, none, ask, root, {}) == ({}, False)


@pytest.mark.parametrize("ask", [OUT[0], OUT[1], OUT[7], OUT[25]])
def test_the_models_zip_without_that_file_is_left_as_it_is(A, down, ask):  # noqa: F811
    first = ("three", THREE, "Done.")
    s, zips, ev = _asked(A, ask, _model_zip("all.zip", ["Annual memo.md", "Plan.md"]), "The two are in all.zip.", first)
    assert zips == [{"Annual memo.md", "Plan.md"}] and ev["bundle"] == {"path": "all.zip", "count": 2, "left_out": []}
    assert [p.name for p in A.PROJ.glob("*.zip")] == ["all.zip"] and "[meshpool] The app puts" not in s.bodies[-1]
    s, zips, ev = _asked(A, ask, None, "The zip is below, without the salary notes.", first)      # and it did nothing
    assert zips == [] and ev["bundle"]["why"] == "unclear"


def test_a_zip_with_more_than_the_named_files_is_made_again(A, down):  # noqa: F811
    s, zips, _ = _asked(A, "zip just the memo", _model_zip("all.zip", list(THREE)), "It is in all.zip.", ("three", THREE, "Done."))
    assert zips == [{"Annual memo.md"}]


def test_a_zip_is_not_named_after_a_file_that_is_not_in_it(A, down):  # noqa: F811
    s = _chat(A, [("three", THREE, "Done."), ("zip Annual memo.md and Plan.md", {}, "The zip is below.")], title="Salary notes")
    assert _zips(s)[0][0]["name"] == "Files.zip"


# ------------------------------------------------------------------------------------------ new files, in any words
NEW2 = {"Invoice 1.md": "1", "Invoice 2.md": "2"}


@pytest.mark.parametrize("own", [True, False])
@pytest.mark.parametrize("ask,made", [
    ("I need two invoices for my clients. Zip them.", NEW2), ("same letter for Ahmed and Mona, then zip them", NEW2),
    ("My clients want invoices. Zip them.", NEW2), ("احتاج فاتورتين لعملائي. اضغطهم", NEW2),
    ("merge the memo and the letter into one document and zip it", {"Merged.md": "m"}),
    ("combine them into one document and zip it", {"Merged.md": "m"}), ("finish the report and zip it", {"report.md": "r"}),
    ("redesign the memo as a poster and zip it", {"poster.md": "p"}), ("now a poster for the shop please, and zip it", {"poster.md": "p"})])
def test_new_files_are_what_is_zipped_however_they_were_asked_for(A, down, ask, made, own):  # noqa: F811
    s, zips, ev = _asked(A, ask, _model_zip("New.zip", list(made), made) if own else made, "All of it is in New.zip.")
    assert zips == [set(made)] and ev["bundle"]["count"] == len(made), ev
    assert _zips(s)[0][0]["name"] == "New.zip"


@pytest.mark.parametrize("ask", ["now a poster for the shop please, and zip it", "I need two invoices for my clients. Zip them.",
                                 "merge the memo and the letter into one document and zip it"])
def test_older_files_never_stand_in_for_new_ones(A, down, ask):  # noqa: F811
    s, zips, ev = _asked(A, ask)
    assert zips == [] and ev["bundle"]["why"] in ("not_made", "unclear")


def test_these_beside_new_files_can_be_either_and_the_models_zip_decides(A, down):  # noqa: F811
    ask = "I need two invoices and zip these"
    assert _asked(A, ask, _model_zip("old.zip", list(TWO), NEW2), "In old.zip.")[1] == [set(TWO)]
    assert _asked(A, ask, NEW2)[1] == [set(NEW2)]


def test_the_script_that_made_the_files_is_not_in_the_zip(A, down):  # noqa: F811
    s, zips, _ = _asked(A, "write two invoices and zip them", _model_zip("New.zip", list(NEW2), {**NEW2, "make.py": "x"}), "In New.zip.")
    assert zips == [set(NEW2)]


# ------------------------------------------------------------------------------------------ no zip nobody asked for
@pytest.mark.parametrize("ask,reply", [
    ("Write an email asking my client to send me everything", "Dear client, please send me everything."),
    ("compare the documents in archive.zip", "I do not see archive.zip here."), ("My boss said send me everything", "Which files?"),
    ('Reply to him: "I will zip these and send them tomorrow"', "Sure: I will zip these and send them tomorrow.")])
def test_a_message_that_asks_for_no_zip_gets_none(A, down, ask, reply):  # noqa: F811
    s, zips, ev = _asked(A, ask, reply=reply)
    assert zips == [] and "bundle" not in ev and "[meshpool] The app puts" not in s.bodies[-1]
    assert not list(A.PROJ.glob("*.zip"))


# ------------------------------------------------------------------------------------------ what a web page uses
PRIVATE = ["salaries.xlsx", "clients.csv", "passwords.txt", "passport.jpg", "plan.json"]
SAYS = {"text": "<p>Not the ones in \"salaries.xlsx\", \"clients.csv\", 'passwords.txt', \"passport.jpg\" or \"plan.json\".</p>",
        "attribute in text": "<p>src=\"passport.jpg\" href='salaries.xlsx' src=clients.csv</p>",
        "comment": "<!-- <img src=\"passport.jpg\"> \"salaries.xlsx\" --><script>// not \"passport.jpg\"\n/* 'clients.csv' */</script>",
        "script": "<script>const a = \"salaries.xlsx\", b = ['clients.csv', 'passwords.txt']; alert('not \"passport.jpg\"')</script>",
        "markup in a script": "<script>x.innerHTML = `<p>not \"passport.jpg\" or 'clients.csv'</p>`</script>",
        "title": "<p title=\"salaries.xlsx\" data-from=\"clients.csv\">a</p><meta name=description content=\"passport.jpg\">",
        "data": "<script type=\"application/json\">{\"note\": \"salaries.xlsx\", \"from\": \"clients.csv\"}</script>"}


@pytest.mark.parametrize("how", SAYS)
def test_a_private_file_a_page_only_names_stays_out(A, save, down, how):  # noqa: F811
    _put(A.PROJ, dict.fromkeys(PRIVATE, "PRIVATE"))
    page = {"index.html": f"<html><link rel=stylesheet href=style.css>{SAYS[how]}</html>", "style.css": "b{} /* url(passport.jpg) */"}
    s = _chat(A, [("a page", page, "Done."), ("zip these", {}, "Here.")])
    for kw in ({}, {"turn": 1}, {"turn": 1, "page": "index.html"}):
        st, r = save(chat=s.id, **kw)
        assert st == 200 and set(_zip(r["path"])) == set(page), (kw, r)
    assert set(_zip(_zips(s)[0][0]["abs"])) == set(page)


def test_what_a_page_loads_is_in(A, save):  # noqa: F811
    own = {n: "x" for n in ("price list.pdf", "a.csv", "b.csv", "c.json", "big.png", "bg.jpg", "pic.webp", "lib.js", "t.png", "share.png")}
    _put(A.PROJ, {**own, "other.pdf": "PRIVATE"})
    html = """<meta property="og:image" content="share.png"><a href="price%20list.pdf">Prices</a><img srcset="t.png 1x, big.png 2x">
      <div style="background:url('bg.jpg')"></div><script>const f = 'b.csv'; fetch("a.csv"); d3.csv(f);
      import("./lib.js"); fetch('https://x.org/y.json'); $.getJSON('c.json'); el.innerHTML = '<img src="pic.webp">';</script>"""
    s = _chat(A, [("a page", {"index.html": html}, "Done.")])
    st, r = save(chat=s.id, turn=1)
    assert st == 200 and set(_zip(r["path"])) == {*own, "index.html"}, r


def test_data_the_chat_made_for_its_page_is_part_of_it(A, save):  # noqa: F811
    s = _chat(A, [("a page", {"index.html": "<script>const files = ['sales.csv']; files.forEach(load)</script>", "sales.csv": "1"}, "Done.")])
    st, r = save(chat=s.id, turn=1, page="index.html")
    assert st == 200 and set(_zip(r["path"])) == {"index.html", "sales.csv"}


SITE = {"index.html": "<h1>x</h1>", "price.md": "p", "menu.md": "q"}


@pytest.mark.parametrize("ask", [
    "On the site, let visitors download everything as a zip", "add a download link to the page so people get all files in a zip",
    "make the page offer all files in a zip", "أضف رابطا في الصفحة لتحميل كل الملفات في ملف مضغوط"])
def test_a_zip_a_website_offers_is_the_websites(A, down, ask):  # noqa: F811
    work = _model_zip("files.zip", ["price.md", "menu.md"], {"index.html": "<a href=files.zip>Everything</a>"})
    s, zips, _ = _asked(A, ask, work, "The page links to files.zip.", ("a site", SITE, "Done."))
    assert set(_zip(A.PROJ / "files.zip")) == {"price.md", "menu.md"} and len(list(A.PROJ.glob("*.zip"))) == 1
    assert "[meshpool] The app puts" not in s.bodies[-1] and "Do not make a zip" not in s.bodies[-1]


@pytest.mark.parametrize("ask", ["We need to send everything in a zip to the auditor by Friday. Write a plan for that.",
                                 "I have to send everything in a zip by Friday. Write a plan for that."])
def test_a_plan_about_a_zip_is_a_plan(A, down, ask):  # noqa: F811
    s, zips, ev = _asked(A, ask, {"plan.md": "p"}, "The plan is ready. It says who sends the zip.")
    assert zips == [] and "bundle" not in ev and not list(A.PROJ.glob("*.zip"))
