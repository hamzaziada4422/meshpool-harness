"""F2: which files go in the zip of a reply, a chat and a project, and what is said of the zip of a reply. The contract is in test_bundle.py. Real Sessions; the model is a script (test_ws09_turns.Turns)."""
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


def _step(s, work, name="bash"):
    """work() as a step whose command names the files it writes, as a real one does: only that makes a file the chat's."""
    root, i = Path(s.workdir), f"w{len(s.events)}"

    def there():
        return {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in root.rglob("*") if p.is_file() and not p.is_symlink()}
    was = there()
    s.agent.emit({"type": "tool_start", "id": i, "name": name, "summary": "python3 - <<'X'"})
    work()
    new = [p.relative_to(root).as_posix() for p, v in there().items() if was.get(p) != v]
    next(e for e in s.events if e.get("id") == i)["summary"] += "".join(f"\nsave('{n}')" for n in new)
    s.agent.emit({"type": "tool_end", "id": i, "name": name, "ok": True, "output": ""})


def _chat(A, turns, folder=None, title="Bakery plan"):  # noqa: F811
    """A chat whose n-th reply writes the files of turns[n] ({name: text}, or a function)."""
    s = mk(A) if folder is None else A.Session(workdir=str(folder), harness="meshpool-code", kind="code")
    s.ctx_pending, s.state = False, "idle"
    A.LIVE[s.id] = s                                   # an open chat, as the app keeps it (its transcript is written later)
    A.write_meta(s.id, title=title, renamed=True)

    def work(n):
        step = turns[n][1]
        if step:
            _step(s, lambda: step(Path(s.workdir)) if callable(step) else _put(s.workdir, step))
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


# ------------------------------------------------------------------------------------------ the zip of a reply
def _last_files(s):
    evs = s.view(0)["events"]
    start = max(i for i, e in enumerate(evs) if e["type"] == "user")
    return next((e for e in evs[start:] if e["type"] == "files"), {"files": [], "missing": [], "broken": []})


def _zips(s):
    ev = _last_files(s)
    return [f for f in ev["files"] if f["name"].endswith(".zip") and f.get("new")], ev


def _model_zip(name, names, more=None):
    def work(root):
        _put(root, more or {})
        with zipfile.ZipFile(root / name, "w") as z:
            for n in names:
                z.write(root / n, n)
    return work


FIRST = ("write a memo and a letter", TWO, "Done.")


def _asked(A, ask, made=None, reply="The zip is below.", first=FIRST, folder=None):  # noqa: F811
    """(the chat, what each new zip of the last reply holds, its event)."""
    s = _chat(A, [first, (ask, made or {}, reply)], folder=folder)
    zips, ev = _zips(s)
    whole = [z for z in zips if not any(x["path"] == z["path"] and x.get("state") for x in (ev.get("bundle") or {}).get("zips") or [])]
    return s, [set(_zip(z["abs"])) for z in whole], ev


def _told(s):
    return "[meshpool] The app puts" in s.bodies[-1]


# 2. no zip and a plain ask for everything: the app makes it
@pytest.mark.parametrize("ask", ["zip these", "send me everything", "اضغط هذه الملفات"])
@pytest.mark.parametrize("reply", ["Both are in both.zip.", "I am not able to make zip files."])
def test_a_plain_ask_ends_with_a_zip_of_everything(A, down, ask, reply):  # noqa: F811
    s = _chat(A, [FIRST, ("and a list", {"list.csv": "a"}, "Done."), (ask, {}, reply)])
    zips, ev = _zips(s)
    assert len(zips) == 1 and _zip(zips[0]["abs"]) == {**TWO, "list.csv": "a"}
    assert ev["bundle"] == {"zips": [{"path": zips[0]["path"], "count": 3}], "left_out": []} and not ev["missing"] and not ev["broken"]
    assert zips[0]["name"] == ("both.zip" if "both.zip" in reply else "Bakery plan.zip"), "the reply names a file that is not there"
    assert any(c["path"] == zips[0]["path"] for c in s.view(0)["turns"][-1]["changed"]), "Undo leaves the zip behind"
    assert _told(s)


def test_asked_twice_it_is_the_same_zip_and_a_later_file_makes_a_new_one(A, down):  # noqa: F811
    s = _chat(A, [FIRST, ("zip these", {}, "Ok."), ("zip these", {}, "Ok."), ("a list", {"list.csv": "a"}, "Done."), ("zip these", {}, "Ok.")])
    evs = [e for e in s.view(0)["events"] if e["type"] == "files"]
    assert [e["bundle"]["zips"][0]["path"] for e in evs if e.get("bundle")] == ["Bakery plan.zip", "Bakery plan.zip", "Bakery plan (2).zip"]
    assert set(_zip(_zips(s)[0][0]["abs"])) == {*TWO, "list.csv"}, "a zip in the zip, or a file is missing"


def test_what_the_model_did_to_pack_them_is_not_in_it(A, down):  # noqa: F811
    made = {"pack.py": "import zipfile", "package/Annual memo.md": "memo"}
    s, zips, _ = _asked(A, "zip these", made, "I could not run it.")
    assert zips == [set(TWO)]


def test_a_zip_the_person_had_is_never_written_over(A, down):  # noqa: F811
    _put(A.PROJ, {"both.zip": "mine", "Bakery plan.zip": "mine"})
    s, zips, _ = _asked(A, "zip these", reply="Both are in both.zip.")
    assert zips == [set(TWO)]
    assert (A.PROJ / "both.zip").read_text() == "mine" and (A.PROJ / "Bakery plan.zip").read_text() == "mine"


def test_one_file_and_everything_is_that_file(A, down):  # noqa: F811
    s = _chat(A, [("a memo", {"memo.md": "m"}, "Done."), ("send me everything", {}, "Here.")])
    assert [f["name"] for f in _last_files(s)["files"]] == ["memo.md"] and not _told(s)


def test_a_full_disk_is_said_and_the_reply_still_ends(A, down, monkeypatch):  # noqa: F811
    from meshpool_harness import bundle as B

    def full(*a, **k):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(B, "_write", full)
    s, zips, ev = _asked(A, "zip these", reply="Both are in both.zip.")
    assert zips == [] and "disk is full" in ev["bundle"]["error"]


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


# 2. in every other case it makes none, says so, and does not guess
@pytest.mark.parametrize("ask,made", [
    ("zip just the memo", {}), ("zip these but skip the letter", {}), ("zip the final versions", {}), ("write two invoices and zip them", {}),
    ("zip these, then translate the memo into Arabic", {"memo ar.md": "m"}), ("write a poster and zip it", {"poster.md": "p"}),
    ("zip the attached files", {}), ("zip the memo and the pricing sheet", {}), ("اضغط المذكرة", {})])
@pytest.mark.parametrize("reply", ["The zip is below.", "Both are in both.zip."])
def test_no_zip_is_said_and_none_is_guessed(A, down, ask, made, reply):  # noqa: F811
    s, zips, ev = _asked(A, ask, made, reply)
    assert zips == [] and ev["bundle"] == {"none": 2 + len(made)} and not ev["missing"] and not _told(s)
    assert not list(A.PROJ.glob("*.zip"))


@pytest.mark.parametrize("ask,reply", [
    ("Write an email asking my client to send me everything", "Dear client, please send me everything."),
    ("compare the documents in archive.zip", "I do not see archive.zip here."), ("My boss said send me everything", "Which files?"),
    ('Reply to him: "I will zip these and send them tomorrow"', "Sure: I will zip these and send them tomorrow."),
    ("what is my zip code?", "Which address?"), ("We need to send everything in a zip to the auditor by Friday. Write a plan for that.", "The plan is ready.")])
def test_a_message_that_asks_for_no_zip_hears_nothing_of_one(A, down, ask, reply):  # noqa: F811
    s, zips, ev = _asked(A, ask, reply=reply)
    assert zips == [] and "bundle" not in ev and not _told(s) and not list(A.PROJ.glob("*.zip"))


# 1. a zip the model made stays what it is. Each line is a case of a review in which a right zip was written over.
A3, A4 = {"Annual memo.md": "memo", "Plan.md": "plan", "Salary notes.md": "SALARY"}, {"Memo draft.md": "d", "Memo final.md": "f", "Plan draft.md": "pd", "Plan final.md": "pf"}
RIGHT = [
    ({"Marketing strategy.md": "m", "Layoff plan.md": "SECRET"}, "zip the marketing plan", ["Marketing strategy.md"]),
    ({"Market study.md": "m", "Salary report.md": "SECRET"}, "zip the market report", ["Market study.md"]),
    ({"Client proposal.md": "m", "Internal offer.md": "SECRET", "Terms.md": "t"}, "zip the client offer and the terms", ["Client proposal.md", "Terms.md"]),
    ({"Sales figures.csv": "m", "HR salary report.md": "SECRET"}, "zip the sales report", ["Sales figures.csv"]),
    ({"Client memo.md": "m", "Client plan.md": "p", "Salaries.csv": "SECRET"}, "zip everything for the client", ["Client memo.md", "Client plan.md"]),
    ({"Letter Sara.md": "m", "Letter Omar.md": "SECRET"}, "zip the letters for Sara", ["Letter Sara.md"]),
    ({"Letter Sara.md": "m", "Letter Omar.md": "p", "Letterhead costs.csv": "SECRET"}, "zip the letters", ["Letter Sara.md", "Letter Omar.md"]),
    ({"Memo.md": "m", "Plan.md": "p", "Costs.csv": "c"}, "zip the docs and the sheet", ["Memo.md", "Plan.md", "Costs.csv"]),
    ({"Memo.md": "m", "Memo.html": "p"}, "zip the memo as a web page", ["Memo.html"]),
    (A4, "zip the final memo and the final plan", ["Memo final.md", "Plan final.md"]), (A4, "zip the latest versions", ["Memo final.md", "Plan final.md"]),
    (A4, "zip the memo", ["Memo final.md"]), ({"Report old.md": "o", "Report new.md": "n", "Budget.csv": "b"}, "zip the new report and the budget", ["Report new.md", "Budget.csv"]),
    ({"Offer v1.md": "1", "Offer v2.md": "2", "Terms.md": "t"}, "zip the new version", ["Offer v2.md"]), (A3, "zip one file only", ["Plan.md"]),
    (A3, "zip these but skip the salary notes", ["Annual memo.md", "Plan.md"]), (A3, "zip all the files. Do not include the notes.", ["Annual memo.md", "Plan.md"]),
    ({"المذكرة مسودة.md": "1", "المذكرة النهائية.md": "2", "الرواتب.md": "3"}, "اضغط الملفات النهائية", ["المذكرة النهائية.md"])]


@pytest.mark.parametrize("files,ask,names", RIGHT)
def test_the_models_right_zip_is_never_made_again(A, down, files, ask, names):  # noqa: F811
    s, zips, ev = _asked(A, ask, _model_zip("all.zip", names), "It is in all.zip. The others are not in it.", ("write them", files, "Done."))
    assert zips == [set(names)] and ev["bundle"] == {"zips": [{"path": "all.zip", "count": len(names)}]}, ev
    assert [p.name for p in A.PROJ.glob("*.zip")] == ["all.zip"] and not _told(s)


NEW2 = {"Invoice 1.md": "1", "Invoice 2.md": "2"}


@pytest.mark.parametrize("ask,names", [
    ("write two invoices and zip them", list(NEW2)), ("I need two invoices and zip these", list(TWO)), ("zip these", [*TWO, *NEW2]),
    ("make the page offer all files in a zip", ["Invoice 1.md"])])
def test_new_files_or_older_ones_the_models_zip_decides(A, down, ask, names):  # noqa: F811
    s, zips, ev = _asked(A, ask, _model_zip("New.zip", names, NEW2), "All of it is in New.zip.")
    assert zips == [set(names)] and ev["bundle"] == {"zips": [{"path": "New.zip", "count": len(names)}]}


def test_two_zips_of_the_model_both_stay(A, down):  # noqa: F811
    def twice(root):
        for n in ("both.zip", "both again.zip"):
            _model_zip(n, list(TWO))(root)
    s, zips, ev = _asked(A, "zip these", twice, "Both are in both.zip.")
    assert zips == [set(TWO)] * 2 and {z["path"] for z in ev["bundle"]["zips"]} == {"both.zip", "both again.zip"}


# 4. what the reply says is in it, and is not; a zip that is empty or does not open
@pytest.mark.parametrize("ask,reply,lacks", [
    ("zip the memo and Costs.csv", "Annual memo.md and Costs.csv are in both.zip.", ["Costs.csv"]),
    ("zip the memo and the letter", "`Annual memo.md` and **خطاب.md** are in both.zip.", ["خطاب.md"]),
    ("zip the memo and the letter", "both.zip contains:\n\n- Annual memo.md\n- خطاب.md\n\nThe list.csv is still open.", ["خطاب.md"]),
    ("zip the memo and the plan", "I put the files Annual memo.md and Board plan.docx in the zip.", ["Board plan.docx"]),
    ("zip the memo", "Annual memo.md is in both.zip. خطاب.md is not in the zip.", None), ("zip the memo", "It is in both.zip, made with Node.js.", None),
    ("zip the memo", "I wrote خطاب.md before. The zip is below.", None), ("zip these", "Both are in both.zip.", ["letters/خطاب.md"])])
def test_a_file_the_reply_names_and_the_zip_lacks_is_named(A, down, ask, reply, lacks):  # noqa: F811
    s, zips, ev = _asked(A, ask, _model_zip("both.zip", ["Annual memo.md"]), reply)
    assert zips == [{"Annual memo.md"}] and ev["bundle"]["zips"][0].get("lacks") == lacks, ev


def _cut(root):
    with zipfile.ZipFile(root / "both.zip", "w") as z:
        z.writestr("Annual memo.md", "memo " * 50)
    raw = (root / "both.zip").read_bytes()
    (root / "both.zip").write_bytes(raw.replace(b"memo memo", b"XXXX XXXX"))


@pytest.mark.parametrize("work,state", [
    (lambda r: (r / "both.zip").write_bytes(b"PK not a zip"), "broken"), (_cut, "broken"), (lambda r: (r / "both.zip").write_bytes(b""), "empty"),
    (lambda r: zipfile.ZipFile(r / "both.zip", "w").close(), "empty")])
@pytest.mark.parametrize("ask", ["zip the memo and the letter", "zip these"])
def test_an_empty_or_broken_zip_is_a_card_that_says_so(A, down, ask, work, state):  # noqa: F811
    s, _, ev = _asked(A, ask, work, "Both are in both.zip.")
    assert [f["name"] for f in ev["files"]] == ["both.zip"] and not ev["broken"] and not ev["missing"]
    assert ev["bundle"] == {"zips": [{"path": "both.zip", "count": 0, "state": state}]}


def test_a_broken_zip_of_the_persons_own_is_not_the_replys(A, down):  # noqa: F811
    _put(A.PROJ, {"data.zip": "PK mine"})
    s, zips, ev = _asked(A, "what is in data.zip?", reply="data.zip does not open.")
    assert zips == [] and "bundle" not in ev


def test_a_website_says_which_files_belong_to_it(A, down):  # noqa: F811
    site = {"index.html": '<link rel=stylesheet href=style.css><img src="logo.svg">', "style.css": "b{}", "logo.svg": "<svg/>"}
    s = _chat(A, [("a site", {**site, "memo.md": "m"}, "Done.")])
    assert _last_files(s)["uses"] == {"index.html": ["style.css", "logo.svg"]}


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
    assert not _told(s)


# ------------------------------------------------------------------------------------------ one merged file is no zip
@pytest.mark.parametrize("ask", ["combine these into one file", "put them in one file", "save all these in a folder", "اجمع هذه الملفات في ملف واحد"])
@pytest.mark.parametrize("made", [{}, {"Combined.md": "memo letter"}])
def test_one_merged_file_gets_no_zip_and_no_note(A, down, ask, made):  # noqa: F811
    s, zips, ev = _asked(A, ask, made, "All of it is in Combined.md." if made else "Which order?")
    assert zips == [] and "bundle" not in ev and not _told(s) and not list(A.PROJ.glob("*.zip"))
    assert [f["name"] for f in ev["files"]] == list(made)


def test_a_key_in_the_apps_own_zip_is_said_like_in_any_other(A, save, down):  # noqa: F811
    s = _chat(A, [("a tool", {"list.md": "x", "server.md": "-----BEGIN PRIVATE KEY-----", "notes.md": "n"}, "Done."), ("zip these", {}, "Ok."), ("zip these", {}, "Ok.")])
    ev = _zips(s)[1]
    assert ev["bundle"]["zips"][0] == {"path": "Bakery plan.zip", "count": 3, "hidden": ["server.md"], "hiddens": 1}
    assert len(list(A.PROJ.glob("*.zip"))) == 1
    assert set(_zip(save(chat=s.id, zip="Bakery plan.zip")[1]["path"])) == {"list.md", "notes.md"}
    st, r = save(chat=s.id)
    assert st == 200 and r["left_out"] == [], "the app's own zip was called a zip of someone else's files"
