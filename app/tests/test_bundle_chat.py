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
