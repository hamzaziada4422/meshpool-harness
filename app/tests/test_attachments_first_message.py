"""Files attached to the first message of a new chat go into that chat's own folder; a folder that cannot be written
gives one friendly message and no empty chat; a delete finishes by itself after the page is gone.
F-34, X-03, F-35, M06-02."""
from __future__ import annotations

import base64
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest

from meshpool_harness.ui import agent_api as A
from meshpool_harness.ui import workbench as W
from tests import bring_files as BF

REPO = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------- unit
def _bare_session(workdir: str, monkeypatch):
    s = A.Session.__new__(A.Session)
    s.workdir, s.state, s.queue, s.events = workdir, "idle", [], []
    s.lock = threading.RLock()
    s.agent = object()
    s.id = "20261126-000000-bare"
    s.harness = {"type": "x", "id": "x"}
    started, emitted = [], []
    monkeypatch.setattr(A.Session, "_start_turn", lambda self, t, i, *a: started.append(t))   # *a: the turn token (ws09)
    s.emit = lambda e: emitted.append(e)
    return s, started, emitted


def _b64(t: str) -> str:
    return base64.b64encode(t.encode()).decode()


def test_send_keeps_files_with_the_chat_and_lists_them(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    from meshpool_harness import project_store as PS
    wd = Path(PS.new_scratch())
    s, started, _ = _bare_session(str(wd), monkeypatch)
    s.send("look", files=[{"name": "a.txt", "data": _b64("hello")}])
    assert not (wd / "a.txt").exists()                      # round 3 (Lina): kept with the chat, not in the folder
    assert (s.attachments_dir() / "a.txt").read_text() == "hello"
    assert started and "look" in started[0]
    assert str(s.attachments_dir() / "a.txt") in started[0] and "Attached files" in started[0]


def test_send_into_a_read_only_folder_keeps_the_file_with_the_chat(tmp_path, monkeypatch):
    ro = tmp_path / "ro"
    ro.mkdir()
    s, started, emitted = _bare_session(str(ro), monkeypatch)
    real_open = open

    def deny(p, mode="r", *a, **k):
        if str(p).startswith(str(ro)) and "x" in mode:
            raise PermissionError(13, "Permission denied")
        return real_open(p, mode, *a, **k)
    monkeypatch.setattr("builtins.open", deny)
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    s.send("hi", files=[{"name": "a.txt", "data": _b64("x")}])       # round 3: nothing is written in the folder
    assert started and not list(ro.iterdir())
    assert (s.attachments_dir() / "a.txt").read_text() == "x"


def test_attach_other_oserror_is_friendly(tmp_path, monkeypatch):
    import errno
    real_open = open

    def full(p, mode="r", *a, **k):
        if "x" in mode:
            raise OSError(errno.ENOSPC, "No space left on device")
        return real_open(p, mode, *a, **k)
    monkeypatch.setattr("builtins.open", full)
    with pytest.raises(ValueError) as e:
        W.attach_to(tmp_path, "b.txt", b"x")
    assert str(e.value).startswith("Couldn't save b.txt: No space")


# ---------------------------------------------------------------- what of the files goes with the message
def _sent(tmp_path, monkeypatch, names, words="Look at these"):
    """The note for a message with these files, kept with the chat: made by name, see tests/bring_files.py."""
    from meshpool_harness import docfigures as DF
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    monkeypatch.delenv("MH_RUNS_DIR", raising=False)
    src, wd = tmp_path / "from", tmp_path / "Deal"
    src.mkdir()
    wd.mkdir()
    for n in names:
        make = {"scan": BF.scan, "locked": BF.locked, "empty": BF.empty_word, "book": BF.plain_book, "half": BF.searchable_scan}.get(n.split(" ")[0].split(".")[0])
        make(src / n) if make else BF.contract(src / n, 1)
    s, _, _ = _bare_session(str(wd), monkeypatch)
    text = s._save_files(words, [{"name": n, "data": base64.b64encode((src / n).read_bytes()).decode()} for n in names])
    return DF.for_attachments(wd, text, False)[0], text


TEXT = "The text of the attached file {}:"


def test_of_twelve_files_the_ones_that_were_read_and_the_rest_are_named(tmp_path, monkeypatch):
    names = [f"lease {i}.pdf" for i in range(1, 11)] + ["book.xlsx", "report v1.2, final.pdf"]
    note, _ = _sent(tmp_path, monkeypatch, names, "What does lease 7 say?")
    last = note[note.index("[meshpool] Read at once"):].split("\n")[0]
    assert TEXT.format("lease 7.pdf") in note and note.count("The text of the attached file") == 2      # the one that is asked about
    assert last.startswith("[meshpool] Read at once, with the text above: lease 7.pdf; lease 1.pdf. Not read yet: lease 2.pdf;")
    assert all(n in last for n in names) and "read_document" in last


@pytest.mark.parametrize("names", [["lease.pdf"], ["lease.pdf", "report v1.2, final.pdf"]])
def test_when_all_was_read_nothing_is_said_about_the_rest(tmp_path, monkeypatch, names):
    note, _ = _sent(tmp_path, monkeypatch, names)
    assert all(TEXT.format(n) in note for n in names) and "Not read yet" not in note


def test_a_file_that_was_not_read_is_never_said_to_be(tmp_path, monkeypatch):
    note, _ = _sent(tmp_path, monkeypatch, ["locked.pdf", "lease.pdf", "scan.pdf"])
    assert "The attached file locked.pdf was not read: locked.pdf is password-protected" in note and TEXT.format("lease.pdf") in note
    assert "with the text above: lease.pdf. Not read yet: locked.pdf; scan.pdf." in note


def test_scanned_pages_are_left_to_the_reader_not_read_before_the_message_shows(tmp_path, monkeypatch):
    """Reading a scan takes a model or many seconds a page, and here the message is not even in the chat yet."""
    from meshpool_harness import scanread as SR
    monkeypatch.setattr(SR, "read_pdf", lambda *a, **k: pytest.fail("a scan was read before the message was kept"))
    note, text = _sent(tmp_path, monkeypatch, ["scan.pdf"])
    assert note == "" and "scan.pdf" in text and "read_document" in text              # the note on the file says how
    (tmp_path / "2").mkdir()
    note, _ = _sent(tmp_path / "2", monkeypatch, ["half scan.pdf"])
    assert TEXT.format("half scan.pdf") in note and "Pages 1, 2 may hold more than this text" in note


def test_a_line_that_names_another_file_of_the_computer_brings_nothing(tmp_path, monkeypatch):
    from meshpool_harness import docfigures as DF
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    wd, own = tmp_path / "Deal", tmp_path / "salaries.pdf"
    wd.mkdir()
    BF.contract(own, 1)
    for name in (own, "../salaries.pdf"):
        assert DF.for_attachments(wd, f"Sum up this mail:\n\nAttached files (in the project folder): {name}", True) == ("", [])


# ---------------------------------------------------------------- browser
sync_api = pytest.importorskip("playwright.sync_api")


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait(url: str, secs: int = 60) -> str:
    end = time.time() + secs
    while time.time() < end:
        try:
            with urllib.request.urlopen(url, timeout=3) as r:
                return r.read().decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            time.sleep(0.5)
    pytest.fail(f"nothing answered at {url} within {secs} s")


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("attfirst")
    home, mh, proj, ro = tmp / "home", tmp / "mh", tmp / "proj", tmp / "ro"
    for d in (home, mh, proj, ro):
        d.mkdir()
    mport, uport = _port(), _port()
    (mh / "meshpool.config").write_text(f"MESHPOOL_API_KEY=test-key-1234\nMESHPOOL_BASE_URL=http://127.0.0.1:{mport}/v1\n")
    env = {k: v for k, v in os.environ.items() if not re.match(r"(OPENAI_|CODEX_|GITHUB_|GH_)", k)}
    env.update(HOME=str(home), MESHPOOL_HOME=str(mh), PYTHONPATH=str(REPO / "app"), PYTHONUTF8="1", MH_CLARITY="0",
               MH_DELETE_GRACE_S="1.5")
    env.pop("MESHPOOL_CONFIG", None)
    env["MH_SLOTS_DIR"] = str(tmp / "slots")
    procs = [subprocess.Popen([sys.executable, str(REPO / "testkit" / "mock_llm.py"), str(mport), str(tmp / "mock.jsonl")],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)]
    log = open(tmp / "ui.log", "w")
    procs.append(subprocess.Popen([sys.executable, "-m", "meshpool_harness", "ui", "--no-browser", "--port", str(uport)],
                                  cwd=str(REPO / "app"), env=env, stdout=log, stderr=subprocess.STDOUT))
    base = f"http://127.0.0.1:{uport}"
    try:
        tok = re.search(r'token: "([^"]+)"', _wait(base + "/")).group(1)

        def call(path, body=None):
            req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                         headers={"X-Meshpool-Token": tok, "Content-Type": "application/json"})
            return json.loads(urllib.request.urlopen(req, timeout=30).read() or b"{}")
        call("/api/projects", {"action": "add", "path": str(proj)})
        yield {"base": base, "proj": str(proj), "ro": str(ro), "mh": mh, "call": call, "log": tmp / "ui.log"}
    finally:
        for p in procs:
            p.kill()
        log.close()
        subprocess.run(["chattr", "-i", str(ro)], capture_output=True)
        os.chmod(ro, 0o755)


@pytest.fixture()
def page(app):
    with sync_api.sync_playwright() as pw:
        exe = os.environ.get("MH_TEST_CHROMIUM")
        try:
            b = pw.chromium.launch(**({"executable_path": exe} if exe else {}))
        except Exception as e:  # noqa: BLE001
            if os.environ.get("CI"):
                raise
            pytest.skip(f"no Chromium for Playwright here: {e}")
        pg = b.new_page(viewport={"width": 1280, "height": 860})
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.add_init_script("try { localStorage.setItem('mp_onbDone', '1'); } catch (e) {}")
        pg.goto(app["base"] + "/")
        pg.wait_for_selector("#newThread", timeout=30000)
        pg.wait_for_function("() => typeof S === 'object' && S.projects && S.projects.length > 0", timeout=30000)
        pg.errors = errors
        yield pg
        b.close()


def _threads(app):
    return app["call"]("/api/agent")


def _rows(r):
    return r["sessions"]


def _attach_text(pg, name="note.txt", body="hello attach"):
    pg.evaluate("""([n, b]) => addAttachments([new File([b], n, {type: 'text/plain'})])""", [name, body])
    pg.wait_for_function("() => S.attachments.length === 1")


def test_file_on_the_first_message_lands_in_the_new_chats_own_folder(page, app):
    before = len(_rows(_threads(app)))
    page.click("#newThread")
    _attach_text(page)
    page.fill("#input", "Read my note")
    page.press("#input", "Enter")
    page.wait_for_function("() => S.cur && S.cur.view && S.cur.view.workdir", timeout=60000)
    wd = Path(page.evaluate("S.cur.view.workdir"))
    page.wait_for_function("() => document.querySelector('#conv, #col') && document.body.innerText.includes('note.txt')", timeout=30000)
    assert not (wd / "note.txt").exists()                      # round 3 (Lina): kept with the chat, not copied in
    kept = Path(app["mh"]) / "runs" / "_uploads" / f"chat-{page.evaluate('S.cur.id')}" / "note.txt"
    assert kept.read_text() == "hello attach"
    assert wd.parent.name == "chats"
    page.wait_for_timeout(800)
    assert len(_rows(_threads(app))) == before + 1
    assert page.errors == []


@pytest.mark.skipif(os.name == "nt", reason="a folder is made read-only here with Linux/macOS permission bits, which Windows does not have")
def test_unwritable_folder_gives_one_toast_no_empty_chat_and_keeps_the_text(page, app):
    os.chmod(app["ro"], 0o555)
    immutable = False
    if os.geteuid() == 0:                          # root ignores mode bits: make the folder immutable instead
        immutable = subprocess.run(["chattr", "+i", app["ro"]], capture_output=True).returncode == 0
        if not immutable:
            pytest.skip("root can write to a read-only folder here")
    before = len(_rows(_threads(app)))
    page.click("#newThread")                       # a draft, not a chat from an earlier test that waits for approval
    page.evaluate("p => { S.draft.project = p; S.draft.mode = 'auto'; renderHero(); }", app["ro"])
    _attach_text(page)
    page.evaluate("window.__toasts = []; new MutationObserver(ms => ms.forEach(m => m.addedNodes.forEach(n => { if (n.className && String(n.className) === 'toast') window.__toasts.push(n.innerText); }))).observe(document.body, {childList: true, subtree: true})")
    page.fill("#input", "Read my note")
    page.press("#input", "Enter")
    page.wait_for_function("() => window.__toasts.length > 0", timeout=30000)
    page.wait_for_timeout(1500)
    toasts = page.evaluate("window.__toasts")
    assert toasts == ["Attached note.txt"], toasts            # round 3: the file is kept with the chat, not written
    assert len(_rows(_threads(app))) == before + 1             # in the read-only folder, so the chat starts
    if immutable:
        subprocess.run(["chattr", "-i", app["ro"]])


def test_delete_finishes_on_the_server_after_a_reload(page, app):
    r = app["call"]("/api/agent", {"workdir": "", "harness": "meshpool-auto", "task": "x"})
    sid, wd = r["id"], Path(r["workdir"])
    sess = Path(app["mh"]) / "sessions" / sid
    page.reload()
    page.wait_for_function("() => typeof S === 'object' && S.booted", timeout=30000)
    page.evaluate("id => threadAct(id, 'delete')", sid)
    page.wait_for_timeout(300)
    page.reload()
    end = time.time() + 6
    while time.time() < end and (sess.exists() or wd.exists()):
        time.sleep(0.3)
    assert not sess.exists() and not wd.exists()
    assert sid not in [t["id"] for t in _rows(_threads(app))]
