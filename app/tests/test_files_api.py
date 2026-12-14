"""The in-app file browser and editor (ui/files_api.py, /api/fs/*): list, read, save, conflicts, path safety, and that
no click path asks the operating system to open anything."""
import json
from pathlib import Path
import os
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from meshpool_harness.ui import files_api as FA
from meshpool_harness.ui import server as S
from meshpool_harness.ui import workbench as W


@pytest.fixture
def proj(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("MESHPOOL_HOME", str(home))
    monkeypatch.setenv("MH_RUNS_DIR", str(home / "runs"))
    root = tmp_path / "proj"
    (root / "src").mkdir(parents=True)
    (root / ".git").mkdir()
    (root / "node_modules").mkdir()
    (root / "src" / "a.py").write_text("print('hi')\n")
    (root / "README.md").write_text("# Title\n")
    (root / "src" / "crlf.txt").write_bytes(b"one\r\ntwo\r\n")
    monkeypatch.setattr(W, "known_roots", lambda: [root])
    return root


@pytest.fixture
def http(proj):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), S.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]

    def call(method, route, body=None, **q):
        qs = "&".join(f"{k}={urllib.request.quote(str(v))}" for k, v in q.items())
        req = urllib.request.Request(f"http://127.0.0.1:{port}{route}" + (f"?{qs}" if qs else ""), method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"X-Meshpool-Token": S.TOKEN, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")
    yield call
    httpd.shutdown()


def test_list_is_lazy_and_hides_heavy_folders(proj, http):
    st, r = http("GET", "/api/fs/list", root=str(proj), path="")
    names = [e["name"] for e in r["entries"]]
    assert st == 200 and "src" in names and "README.md" in names
    assert ".git" not in names and "node_modules" not in names
    assert r["entries"][0]["dir"] is True                    # folders first
    st, r = http("GET", "/api/fs/list", root=str(proj), path="src")
    assert {e["path"] for e in r["entries"]} == {"src/a.py", "src/crlf.txt"}


def test_search_finds_files_by_name(proj, http):
    (proj / "node_modules" / "a.py").write_text("x")
    st, r = http("GET", "/api/fs/search", root=str(proj), q="a.py")
    assert [x["path"] for x in r["results"]] == ["src/a.py"]


def test_search_inside_files_returns_matching_lines(proj, http):
    (proj / "node_modules" / "x.js").write_text("print('hidden')")
    (proj / "blob.bin").write_bytes(b"print\0\1")
    st, r = http("GET", "/api/fs/search", root=str(proj), q="PRINT", content="1")
    assert st == 200 and r["lines"] == [{"name": "a.py", "path": "src/a.py", "line": 1, "text": "print('hi')"}]
    assert "lines" not in http("GET", "/api/fs/search", root=str(proj), q="print")[1]


def test_read_text_and_kinds(proj, http):
    st, r = http("GET", "/api/fs/read", root=str(proj), path="src/a.py")
    assert st == 200 and r["kind"] == "text" and r["text"] == "print('hi')\n" and len(r["sha"]) == 64
    (proj / "b.bin").write_bytes(b"\0\1\2")
    assert http("GET", "/api/fs/read", root=str(proj), path="b.bin")[1]["kind"] == "binary"
    (proj / "d.pdf").write_bytes(b"%PDF-1.4")
    assert http("GET", "/api/fs/read", root=str(proj), path="d.pdf")[1]["kind"] == "preview"
    st, r = http("GET", "/api/fs/read", root=str(proj), path="src/crlf.txt")
    assert r["text"] == "one\ntwo\n" and r["eol"] == "crlf"


def test_save_writes_keeps_line_endings_and_a_backup(proj, http):
    st, r = http("GET", "/api/fs/read", root=str(proj), path="src/a.py")
    st, s = http("POST", "/api/fs/save", {"root": str(proj), "path": "src/a.py", "text": "print('bye')\n", "base_sha": r["sha"]})
    assert st == 200 and s["ok"] and s["backup"].endswith("a.py.bak")
    assert (proj / "src" / "a.py").read_text() == "print('bye')\n"
    bak = list((FA.C.runs_dir() / "user-edits").rglob("*.bak"))
    assert len(bak) == 1 and bak[0].read_text() == "print('hi')\n"
    st, r = http("GET", "/api/fs/read", root=str(proj), path="src/crlf.txt")
    http("POST", "/api/fs/save", {"root": str(proj), "path": "src/crlf.txt", "text": "one\ntwo\nthree\n", "base_sha": r["sha"]})
    assert (proj / "src" / "crlf.txt").read_bytes() == b"one\r\ntwo\r\nthree\r\n"
    assert not [p for p in (proj / "src").iterdir() if p.name.endswith(".tmp")]


def test_save_refuses_when_the_file_changed_on_disk(proj, http):
    st, r = http("GET", "/api/fs/read", root=str(proj), path="src/a.py")
    (proj / "src" / "a.py").write_text("changed elsewhere\n")             # the agent, or another tool
    st, s = http("POST", "/api/fs/save", {"root": str(proj), "path": "src/a.py", "text": "mine\n", "base_sha": r["sha"]})
    assert st == 409 and s["conflict"] is True and s["current"]["sha"]
    assert (proj / "src" / "a.py").read_text() == "changed elsewhere\n"    # nothing was written
    st, s = http("POST", "/api/fs/save", {"root": str(proj), "path": "src/a.py", "text": "mine\n", "base_sha": r["sha"], "overwrite": True})
    assert st == 200 and (proj / "src" / "a.py").read_text() == "mine\n"


def test_stat_reports_changes(proj, http):
    st, r = http("GET", "/api/fs/read", root=str(proj), path="README.md")
    assert http("GET", "/api/fs/stat", root=str(proj), path="README.md")[1]["sha"] == r["sha"]
    (proj / "README.md").write_text("new")
    assert http("GET", "/api/fs/stat", root=str(proj), path="README.md")[1]["sha"] != r["sha"]


@pytest.mark.parametrize("bad", ["../outside.txt", "src/../../outside.txt", "/etc/passwd", "..", "src/\0x"])
def test_traversal_is_refused(proj, http, bad, tmp_path):
    (tmp_path / "outside.txt").write_text("secret")
    for route in ("/api/fs/read", "/api/fs/list", "/api/fs/stat"):
        st, r = http("GET", route, root=str(proj), path=bad)
        assert st == 400, (route, bad, st, r)
    st, r = http("POST", "/api/fs/save", {"root": str(proj), "path": bad, "text": "x"})
    assert st == 400
    assert (tmp_path / "outside.txt").read_text() == "secret"


def test_root_must_be_a_project(proj, http, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    (other / "f.txt").write_text("x")
    for route, kw in (("/api/fs/list", {"path": ""}), ("/api/fs/read", {"path": "f.txt"})):
        st, r = http("GET", route, root=str(other), **kw)
        assert st == 400 and "not one of your projects" in r["error"]
    assert http("POST", "/api/fs/save", {"root": str(other), "path": "f.txt", "text": "y"})[0] == 400


def test_symlinks_out_of_the_project_are_refused(proj, http, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("secret")
    try:
        os.symlink(outside, proj / "linkdir")
        os.symlink(outside / "secret.txt", proj / "linkfile.txt")
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available here")
    st, r = http("GET", "/api/fs/list", root=str(proj), path="")
    assert "linkdir" not in [e["name"] for e in r["entries"]] and "linkfile.txt" not in [e["name"] for e in r["entries"]]
    assert http("GET", "/api/fs/list", root=str(proj), path="linkdir")[0] == 400
    assert http("GET", "/api/fs/read", root=str(proj), path="linkdir/secret.txt")[0] == 400
    assert http("GET", "/api/fs/read", root=str(proj), path="linkfile.txt")[0] == 400
    assert http("POST", "/api/fs/save", {"root": str(proj), "path": "linkfile.txt", "text": "pwn"})[0] == 400
    assert http("GET", "/api/fs/search", root=str(proj), q="secret")[1]["results"] == []
    assert (outside / "secret.txt").read_text() == "secret"


def test_save_never_writes_through_a_link_that_stays_inside(proj, http):
    try:
        os.symlink(proj / "README.md", proj / "alias.md")
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available here")
    st, r = http("POST", "/api/fs/save", {"root": str(proj), "path": "alias.md", "text": "x"})
    assert st == 400 and "link" in r["error"]
    assert (proj / "README.md").read_text() == "# Title\n"


def test_meshpool_home_is_browsable_but_keys_stay_private(proj, http):
    home = FA.C.home()
    (home / "skills").mkdir(exist_ok=True)
    (home / "skills" / "x.md").write_text("skill")
    (home / "meshpool.config").write_text("MESHPOOL_API_KEY=sk-secret")
    st, r = http("GET", "/api/fs/home")
    assert st == 200 and r["skills"] == "skills"
    st, r = http("GET", "/api/fs/list", root=r["home"], path="")
    names = [e["name"] for e in r["entries"]]
    assert "skills" in names and "meshpool.config" not in names
    assert http("GET", "/api/fs/read", root=str(home), path="meshpool.config")[0] == 400
    assert http("GET", "/api/fs/read", root=str(home), path="skills/x.md")[1]["text"] == "skill"


def test_reveal_is_explicit_validated_and_never_called_by_other_routes(proj, http, monkeypatch):
    from meshpool_harness.ui import desktop as D
    shown = []
    monkeypatch.setattr(D, "show_in_folder", lambda p: shown.append(p))
    monkeypatch.setattr(D, "reveal", lambda p: shown.append(("OPENED", p)))
    http("GET", "/api/fs/read", root=str(proj), path="src/a.py")
    http("GET", "/api/fs/list", root=str(proj), path="")
    http("POST", "/api/fs/save", {"root": str(proj), "path": "src/a.py", "text": "x\n"})
    assert shown == []                                                  # reading, listing and saving never ask the system
    assert http("POST", "/api/fs/reveal", {"root": str(proj), "path": "../x"})[0] == 400
    assert shown == []
    assert http("POST", "/api/fs/reveal", {"root": str(proj), "path": "src/a.py"})[0] == 200
    assert shown == [(proj / "src" / "a.py").resolve()]


def test_the_old_open_routes_are_gone(http, proj):
    for route in ("/api/open-path", "/api/open-file", "/api/open-data"):
        assert http("POST", route, {"path": str(proj), "root": str(proj)})[0] == 404, route


def test_open_in_editor_no_longer_starts_a_program(proj, monkeypatch):
    import subprocess
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("a program was started"))
    r = W.open_editor(str(proj))
    assert r["ok"] and r["open"]["root"] == str(proj.resolve()) and "meshpool editor" in r["message"]


def test_the_terminal_app_never_launches_an_editor_or_a_viewer():
    from pathlib import Path
    import meshpool_harness.agent.tui as T
    src = Path(T.__file__).read_text(encoding="utf-8")
    for word in ("EDITOR", "VISUAL", "xdg-open", "startfile", "webbrowser", "\"open\"", "'open'", "osascript"):
        assert word not in src, word


def test_no_page_script_posts_to_a_removed_open_route():
    from pathlib import Path
    ui = Path(S.__file__).parent
    for js in ui.glob("*.js"):
        text = js.read_text(encoding="utf-8")
        for route in ("/api/open-path", "/api/open-file", "/api/open-data", "/api/open-editor", "/api/company/open"):
            assert route not in text, (js.name, route)


def test_search_leaves_out_what_git_ignores(tmp_path, monkeypatch):
    import subprocess
    from meshpool_harness.ui import files_api as FA2
    monkeypatch.setattr(FA2, "safe", lambda r, p: (Path(r), Path(r) / p))
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("build/\n*.log\n")
    (tmp_path / "build").mkdir()
    (tmp_path / "build" / "app_out.py").write_text("x")
    (tmp_path / "app.py").write_text("x")
    (tmp_path / "app.log").write_text("x")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app_util.py").write_text("x")              # untracked but not ignored: shown
    got = sorted(h["path"] for h in FA2.search(str(tmp_path), "app")["results"])
    assert got == ["app.py", "src/app_util.py"]
    monkeypatch.setenv("MH_PICKER_IGNORED", "1")
    assert "build/app_out.py" in [h["path"] for h in FA2.search(str(tmp_path), "app")["results"]]


def test_symbols_for_the_at_picker(tmp_path, monkeypatch):
    from meshpool_harness.ui import files_api as FA2
    monkeypatch.setattr(FA2, "safe", lambda r, p: (Path(r), Path(r) / p))
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "auth.py").write_text("class AuthClient:\n    def refresh_token(self):\n        pass\n\ndef login(u):\n    pass\n")
    (tmp_path / "src" / "ui.ts").write_text("export async function loadUser(id) {}\nexport const tokenStore = (x) => x;\ninterface TokenInfo {}\n")
    (tmp_path / "notes.md").write_text("def refresh_token in a doc does not count\n")
    got = {(h["name"], h["kind"], h["path"], h["line"]) for h in FA2.symbols(str(tmp_path), "token")["results"]}
    assert got == {("refresh_token", "def", "src/auth.py", 2), ("tokenStore", "function", "src/ui.ts", 2),
                   ("TokenInfo", "interface", "src/ui.ts", 3)}
    assert [h["name"] for h in FA2.symbols(str(tmp_path), "auth")["results"]] == ["AuthClient"]
    assert FA2.symbols(str(tmp_path), "a")["results"] == []                   # two letters at least


def test_open_in_office_opens_only_office_files_of_the_chat(proj, http, monkeypatch):
    """"Open in Excel" on a file card: the file goes to the person's own app, and nothing but an Office file can."""
    from meshpool_harness.ui import desktop as D
    (proj / "Budget.xlsx").write_bytes(b"PK")
    (proj / "run.sh").write_text("echo hi\n")
    got = []
    monkeypatch.setattr(D.subprocess, "Popen", lambda cmd, **k: got.append(cmd))
    monkeypatch.setattr(D.sys, "platform", "linux")
    monkeypatch.setattr(D.os, "name", "posix")
    st, r = http("POST", "/api/fs/open_in_office", {"root": str(proj), "path": "Budget.xlsx"})
    assert st == 200 and r == {"ok": True, "app": "Excel"}
    assert got == [["xdg-open", str((proj / "Budget.xlsx").resolve())]]
    for path in ("run.sh", "README.md", "../Budget.xlsx", "gone.docx"):
        st, r = http("POST", "/api/fs/open_in_office", {"root": str(proj), "path": path})
        assert st == 400, path
    assert len(got) == 1                                               # a script, a page, a path outside, a missing file: nothing opened
    assert "Only Excel, PowerPoint and Word" in http("POST", "/api/fs/open_in_office", {"root": str(proj), "path": "run.sh"})[1]["error"]


def test_open_in_office_asks_for_microsofts_app_on_a_mac(tmp_path, monkeypatch):
    from meshpool_harness.ui import desktop as D
    f = tmp_path / "Deck.pptx"
    f.write_bytes(b"PK")
    got = []
    monkeypatch.setattr(D.subprocess, "Popen", lambda cmd, **k: got.append(cmd))
    monkeypatch.setattr(D.sys, "platform", "darwin")
    real = D.Path.exists
    monkeypatch.setattr(D.Path, "exists", lambda p: str(p).endswith("Microsoft PowerPoint.app") or real(p))
    assert D.open_in_office(f) == "PowerPoint"
    assert got[-1] == ["open", "-a", "Microsoft PowerPoint", str(f)]
    monkeypatch.setattr(D.Path, "exists", lambda p: False if str(p).endswith(".app") else real(p))
    D.open_in_office(f)                                                # no Office installed: the system's app for .pptx
    assert got[-1] == ["open", str(f)]
    assert D.office_app("a.XLSX") == "Excel" and D.office_app("a.docm") == "Word" and D.office_app("a.html") == ""


def test_open_in_office_says_where_the_file_is_when_nothing_can_open_it(tmp_path, monkeypatch):
    from meshpool_harness.ui import desktop as D
    f = tmp_path / "Plan.docx"
    f.write_bytes(b"PK")
    monkeypatch.setattr(D.sys, "platform", "linux")
    monkeypatch.setattr(D.os, "name", "posix")

    def boom(cmd, **k):
        raise FileNotFoundError(2, "No such file or directory")
    monkeypatch.setattr(D.subprocess, "Popen", boom)
    with pytest.raises(ValueError, match="No app here opens .docx files.*The file is at"):
        D.open_in_office(f)
