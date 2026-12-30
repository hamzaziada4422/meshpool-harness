"""meshpool doctor read the settings files and said "No problems" on a computer where LibreOffice did not start, the disk was
full and the key was refused. It now has one line for each: fine, or what is wrong and what to do. The README too: sizes of
an old release, and a way to install scan reading that the apps already have."""
import json
import os
import re
import sys
import threading
import time
from collections import namedtuple
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from meshpool_harness import doctor as DR  # noqa: E402
from meshpool_harness import web_store as S  # noqa: E402
from test_doctor import home  # noqa: E402,F401
from test_soffice_no_orphan import _alive, _fake_soffice, _pids  # noqa: E402

posix_only = pytest.mark.skipif(os.name != "posix", reason="a stand-in LibreOffice written in bash")
REPO = Path(__file__).resolve().parents[2]
CLOSED = "http://127.0.0.1:9/v1"
KEY = "mk-abcdefghijklmnopqrstuvwxyz0123456789"
PARTS = {"LibreOffice": r"LibreOffice", "scans": r"\bscan", "disk": r"\bdisk\b|\bspace\b|\bfree\b", "connection": r"connect|sign|key|model service",
         "search": r"search"}


@pytest.fixture
def service(home, monkeypatch):  # noqa: F811
    """service(how) is the model service on this computer: "well", "refuses" the key, or "hangs". It keeps what was asked."""
    made = []

    def start(how="well"):
        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _do(self):
                made[-1].asked.append((self.command, self.path))
                if how == "hangs":
                    made[-1].gate.wait(60)
                    return
                body = b'{"error": {"message": "invalid key"}}' if how == "refuses" else b'{"data": [{"id": "stand-in"}]}'
                self.send_response(401 if how == "refuses" else 200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            do_GET = do_POST = do_HEAD = _do
        srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        srv.daemon_threads, srv.asked, srv.gate = True, [], threading.Event()
        made.append(srv)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{srv.server_address[1]}/v1"
        (home / "meshpool.config").write_text(f"MESHPOOL_API_KEY={KEY}\nMESHPOOL_BASE_URL={url}\nMH_MODEL=stand-in\n")
        monkeypatch.setenv("MESHPOOL_API_KEY", KEY)
        monkeypatch.setenv("MESHPOOL_BASE_URL", url)
        monkeypatch.setenv("MH_MODEL", "stand-in")
        return srv
    yield start
    for s in made:
        s.gate.set()
        s.shutdown()


@pytest.fixture
def office(tmp_path, monkeypatch):
    def use(body="exit 0"):
        exe = _fake_soffice(tmp_path, body)
        monkeypatch.setenv("MH_SOFFICE", str(exe))
        return exe
    return use


def _line(text, part):
    got = [x for x in text.splitlines() if re.search(PARTS[part], x, re.I)]
    assert got, f"nothing about {part}: {text}"
    return got[0]


@posix_only
def test_one_line_for_each_part(service, office, tmp_path):
    srv = service()
    office()
    text, code = DR.report(tmp_path)
    for part in PARTS:
        assert not re.search("—|MH_|Traceback", _line(text, part))
    assert code == 0 and KEY not in text and "No problems" in text
    assert not [x for x in srv.asked if x[0] != "GET"], "a list of models at most, never a paid call"


def test_no_libreoffice(service, tmp_path, monkeypatch):
    service()
    from meshpool_harness import office_runtime as OR
    monkeypatch.setattr(OR, "find_soffice", lambda: None)
    line = _line(DR.report(tmp_path)[0], "LibreOffice")
    assert re.search(r"not|missing|cannot|can't", line) and re.search(r"install|again|reinstall|download", line, re.I), line


def test_an_app_without_its_libreoffice(monkeypatch):
    from meshpool_harness import office_runtime as OR
    monkeypatch.setattr(OR, "find_soffice", lambda: None)
    monkeypatch.setattr(OR, "is_packaged", lambda: True)
    lvl, say = DR._office()
    assert lvl == "warning" and "missing from this install" in say and "Reinstall meshpool." in say


@posix_only
def test_what_hangs_is_given_up_on_and_ended(service, office, tmp_path):
    service("hangs")
    exe = office("exec sleep 300")
    exe.write_text(f'#!/bin/bash\necho $$ >> "{tmp_path}/pids"\nexec sleep 300\n')      # not even its version
    t0 = time.time()
    text, _ = DR.report(tmp_path)
    assert time.time() - t0 < 25
    for part in ("LibreOffice", "connection"):
        assert re.search(r"not|did not|didn't|no answer|slow", _line(text, part)), _line(text, part)
    assert not [p for p in _pids(tmp_path) if _alive(p)]


def test_a_refused_key_a_full_disk_and_a_resting_search(service, tmp_path, monkeypatch):
    service("refuses")
    use = namedtuple("usage", "total used free")
    monkeypatch.setattr("shutil.disk_usage", lambda p: use(500 * 10**9, 500 * 10**9 - 40 * 10**6, 40 * 10**6))
    S.trip("Bing", True)
    text, code = DR.report(tmp_path)
    assert re.search(r"key", _line(text, "connection"), re.I) and "Settings" in _line(text, "connection") or "setup" in _line(text, "connection")
    assert re.search(r"free up|delete|make room|full|little", _line(text, "disk"), re.I)
    assert "Bing" in _line(text, "search") and KEY not in text
    assert code == 0, "the exit code is about the settings files, as before"


def test_a_settings_problem_still_decides_the_exit_code(service, home, tmp_path):  # noqa: F811
    service()
    (home / "mcp.json").write_text("{not json")
    text, code = DR.report(tmp_path)
    assert code == 1 and "is not valid JSON" in text and _line(text, "disk")


def test_no_key_at_all(home, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr("meshpool_harness.providers.ready", lambda p: False)
    (home / "meshpool.config").write_text("")
    monkeypatch.delenv("MESHPOOL_API_KEY", raising=False)
    monkeypatch.setenv("MESHPOOL_BASE_URL", CLOSED)                         # nobody answers there, and nothing leaves this computer
    text, code = DR.report(tmp_path)
    assert "No API key yet. Run meshpool setup." in text and code == 0


# ---- the other ways each part can be ----
class _Web:
    """provider_setup._get, answering what it is told; asked keeps the addresses and headers."""
    def __init__(self, status=200, data=None, err=""):
        self.said, self.asked = (status, data, err), []

    def __call__(self, url, headers, timeout=15.0, body=None):
        assert body is None, "a paid call"
        self.asked.append((url, headers))
        return self.said


@pytest.fixture
def at(home, monkeypatch):  # noqa: F811
    """at(base, key, status, data, err) is the line about a service that answers so."""
    from meshpool_harness import provider_setup as PS

    def line(base="https://models.example.com/v1", key=KEY, status=200, data=None, err="", **env):
        for k in ("MESHPOOL_API_KEY", "MESHPOOL_BASE_URL", "OPENAI_API_KEY", "MH_PROVIDER"):
            monkeypatch.delenv(k, raising=False)
        (home / "meshpool.config").write_text("".join(f"{k}={v}\n" for k, v in {
            "MESHPOOL_API_KEY": key, "MESHPOOL_BASE_URL": base, **env}.items() if v))
        web = _Web(status, data, err)
        monkeypatch.setattr(PS, "_get", web)
        lvl, say = DR._connection()
        assert KEY not in say and "MH_" not in say and "—" not in say and "\n" not in say, say
        line.asked = web.asked
        return lvl, say
    return line


LIST = {"data": [{"id": "a"}]}


@pytest.mark.parametrize("base,key,status,data,has", [
    ("https://models.example.com/v1", KEY, 200, LIST, "answers with its list of models. A key is saved."),
    ("https://models.example.com/v1", KEY, 200, {"data": []}, "answers with its list"),
    ("https://models.example.com/v1", KEY, 200, [{"id": "a"}], "answers with its list"),
    ("https://models.example.com/v1", KEY, 429, None, "for a moment"),
    ("http://localhost:11434/v1", "", 200, LIST, "It needs no key."),
    ("https://acme.openai.azure.com", KEY, 401, None, "gives no list of models, so the key was not tested"),
    ("https://api.perplexity.ai", KEY, 404, {}, "gives no list of models, so the key was not tested")])
def test_a_healthy_service_raises_nothing(at, base, key, status, data, has):
    lvl, say = at(base, key, status, data)
    assert lvl == "ok" and has in say, say


def test_a_service_without_a_list_is_never_sent_the_key(at):
    at("https://acme.openai.azure.com", KEY, 401)
    assert at.asked and not any(KEY in str(h) for _, h in at.asked)


@pytest.mark.parametrize("status,data,err,level,has", [
    (401, None, "", "warning", "did not accept your key"),
    (403, {"error": KEY}, "", "warning", "refused access with your key"),
    (402, None, "", "warning", "no credit left"),
    (503, None, "", "warning", "on its side"),
    (200, None, "", "warning", "network may want you to sign in"),              # a hotel's sign-in page
    (302, None, "", "warning", "network may want you to sign in"),
    (407, None, "", "warning", "network may want you to sign in"),
    (404, {}, "", "info", "check the address in Settings"),
    (0, None, "refused", "warning", "Check your internet connection"),
    (0, None, "timeout", "warning", "Check your internet connection"),
    (0, None, "cert", "warning", "certificate"),
    (0, None, "tls", "warning", "HTTPS")])
def test_what_is_wrong_with_the_service_and_what_to_do(at, status, data, err, level, has):
    lvl, say = at(status=status, data=data, err=err)
    assert lvl == level and has in say, say


def test_a_local_model_program_that_is_not_running(at):
    lvl, say = at("http://localhost:11434/v1", "", 0, None, "refused")
    assert lvl == "warning" and "Start that program" in say and "internet" not in say


def test_a_local_model_program_that_wants_a_key(at):
    lvl, say = at("http://localhost:8000/v1", "", 401)
    assert lvl == "warning" and "asks for a key (401), and none is saved" in say


def test_a_key_set_in_the_shell_is_named_because_signing_in_does_not_help(at, monkeypatch):
    from meshpool_harness import config as C
    monkeypatch.setattr(C, "_INJECTED", set())
    at(status=401)
    monkeypatch.setenv("MESHPOOL_API_KEY", KEY)
    lvl, say = DR._connection()
    assert lvl == "warning" and "MESHPOOL_API_KEY in your shell" in say and "meshpool login" not in say and KEY not in say


def test_a_masked_key_is_said_without_asking_anybody(at):
    lvl, say = at(key="mk-abcdefgh•••••••")
    assert lvl == "warning" and "masked" in say and not at.asked and "abcdefgh" not in say


def test_an_expired_chatgpt_sign_in(at, monkeypatch):
    from meshpool_harness.core import chatgpt as CG
    monkeypatch.setattr(CG, "signin_state", lambda: {"ok": False, "reason": CG.EXPIRED_MSG})
    assert at(MH_PROVIDER="chatgpt") == ("warning", CG.EXPIRED_MSG)
    monkeypatch.setattr(CG, "signin_state", lambda: {"ok": True, "reason": ""})
    lvl, say = at(MH_PROVIDER="chatgpt", status=401)                    # asked without the sign-in: any answer will do
    assert lvl == "ok" and "you are signed in" in say and at.asked[0][1] == {}


def test_no_key_reaches_the_output(home, service, tmp_path, monkeypatch):  # noqa: F811
    """Not the saved one, not one an error repeats, and not one that was pasted into the settings file without its name."""
    service("refuses")
    alone = "Zm9vYmFyMTIzYmF6cXV4NDU2"
    with open(home / "meshpool.config", "a", encoding="utf-8") as f:
        f.write(f"{alone}==\nsk-{alone}\n")
    (home / "hooks.json").write_text(json.dumps({KEY: [], f"sk-{alone}": []}))
    text, code = DR.report(tmp_path)
    assert code == 1 and "looks like a key without its name" in text and "is not a hook event" in text
    assert KEY not in text and alone not in text and KEY[:12] not in text, text


@posix_only
@pytest.mark.parametrize("body,has", [
    ("echo 'Error: no display' >&2; exit 77", "exit code 77"),
    ("exit 0", "without making the file"),
    ("kill -SEGV $$", "stopped by the system")])
def test_a_libreoffice_that_does_not_work(office, body, has):
    office(body)
    lvl, say = DR._office()
    assert lvl == "warning" and has in say and say.count("..") == 0 and "again" in say, say


def test_a_libreoffice_at_work_is_not_called_broken(office, monkeypatch):
    from meshpool_harness import lo_run
    office("exit 1")
    monkeypatch.setattr(lo_run, "take_slot", lambda: None)
    monkeypatch.setattr(lo_run, "has_room", lambda: True)
    assert DR._office() == ("info", "LibreOffice was not tested, because it is at work on another file.")
    monkeypatch.setattr(lo_run, "has_room", lambda: False)
    lvl, say = DR._office()
    assert lvl == "info" and "short of memory" in say


def test_a_hang_is_not_written_down_as_an_incident(office, monkeypatch):
    from meshpool_harness import incidents as IN
    office("exec sleep 60")
    monkeypatch.setattr(DR, "PROGRAM_S", 1.0)
    monkeypatch.setattr(IN, "record", lambda *a, **k: pytest.fail("written in the incident log"))
    assert DR._office() == ("warning", DR.OFFICE_SLOW)


@pytest.mark.parametrize("packaged,system,level,has", [
    (True, "linux", "warning", "Reinstall meshpool"), (True, "win32", "warning", "Reinstall meshpool"),
    (True, "darwin", "info", "your model reads them"), (False, "linux", "info", "your model reads them")])
def test_scans_where_the_reader_is_not_there(monkeypatch, packaged, system, level, has):
    from meshpool_harness import ocr
    from meshpool_harness import office_runtime as OR
    monkeypatch.setattr(ocr, "installed", lambda: False)
    monkeypatch.setattr(OR, "is_packaged", lambda: packaged)
    monkeypatch.setattr(DR.sys, "platform", system)
    lvl, say = DR._scans()
    assert lvl == level and has in say, say


@pytest.mark.parametrize("prints,level,has", [
    ("print('read')", "ok", "can be read"), ("print('read, no Arabic')", "info", "not Arabic"),
    ("print('wrong')", "warning", "does not work"), ("import os; os.abort()", "warning", "does not work"),
    ("import no_such_module", "warning", "does not work"), ("import time; time.sleep(60)", "info", "could not be tested")])
def test_scans_where_the_reader_is_there(monkeypatch, prints, level, has):
    from meshpool_harness import ocr
    monkeypatch.setattr(ocr, "installed", lambda: True)
    monkeypatch.setattr(DR, "_READ_ONE", prints)
    monkeypatch.setattr(DR, "PROGRAM_S", 3.0)
    lvl, say = DR._scans()
    assert lvl == level and has in say, say


def _disks(monkeypatch, free, total=10**12):
    use = namedtuple("usage", "total used free")
    monkeypatch.setattr("shutil.disk_usage", lambda p: use(total, total - free, free))


def test_the_disk(home, tmp_path, monkeypatch):  # noqa: F811
    _disks(monkeypatch, 2 * 10**9)
    assert DR._disk(tmp_path) == ("ok", "Disk space is fine: 2.0 GB free.")
    _disks(monkeypatch, 900 * 10**6)
    lvl, say = DR._disk(tmp_path)
    assert lvl == "warning" and "900 MB free where meshpool's data are" in say
    _disks(monkeypatch, 0, total=0)                                             # a network folder that gives no size
    assert DR._disk(tmp_path)[0] == "info"


@pytest.mark.skipif(os.name != "posix" or not os.path.isdir("/proc"), reason="needs /proc, a file system that is always full")
def test_a_read_only_folder_is_not_a_full_disk(home):  # noqa: F811
    assert DR._disk("/proc")[0] == "ok"


def test_searches_that_rest(home, monkeypatch):  # noqa: F811
    from meshpool_harness import web
    for k in ("BRAVE_SEARCH_API_KEY", "MH_INTERNET"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(web, "_COOL", {})
    assert DR._search() == ("ok", "No search engine is resting.") and not S._path().exists()       # looking makes no file
    S.trip("Bing", True)
    lvl, say = DR._search()
    assert lvl == "ok" and "Bing" in say and "others" in say
    monkeypatch.setattr(web, "soonest_free", lambda: time.time() + 1800)
    lvl, say = DR._search()
    assert lvl == "warning" and "resting until" in say and "Settings" in say
    monkeypatch.setenv("MH_INTERNET", "0")
    assert DR._search()[0] == "info" and "switched off in Settings" in DR._search()[1]


def test_one_check_that_fails_or_never_ends_takes_no_other_along(monkeypatch, tmp_path):
    monkeypatch.setattr(DR, "ALL_S", 1.0)
    gate = threading.Event()

    def bad():
        raise RuntimeError(KEY)
    parts = {"_office": bad, "_scans": lambda: ("ok", "Scanned pages fine."), "_disk": lambda r: ("ok", "Disk fine."),
             "_connection": lambda: gate.wait(30), "_search": lambda: ("ok", "No search engine is resting.")}
    for name, f in parts.items():
        monkeypatch.setattr(DR, name, f)
    t0 = time.time()
    got = DR.machine(tmp_path)
    gate.set()
    assert time.time() - t0 < 5 and [x[0] for x in got] == ["info", "ok", "ok", "warning", "ok"]
    assert got[0][1] == "LibreOffice could not be checked (RuntimeError)." and "Check your internet connection" in got[3][1]


# ---- README ----------------------------------------------------------------------------------------------------------------
def test_the_readme_gives_no_size_that_goes_stale():
    text = (REPO / "README.md").read_text(encoding="utf-8")
    bad = [x for x in text.splitlines() if re.search(r"download", x, re.I) and re.search(r"\b\d+(\.\d+)?\s?(MB|GB)\b", x)]
    assert not bad, bad


def test_the_readme_says_which_apps_read_scans():
    text = (REPO / "README.md").read_text(encoding="utf-8")
    assert "pip install rapidocr" not in text and "OCR is optional" not in text
    built = (REPO / "packaging" / "requirements-ocr.txt").read_text(encoding="utf-8")
    assert "Windows and Linux" in built                                    # what the apps are really built with
    said = next(x for x in text.splitlines() if re.search(r"\bscan", x, re.I) and "Windows" in x and "Linux" in x and "Mac" in x)
    assert re.search(r"Mac[^.]*\b(not|without|no|doesn't|except)\b|\b(not|without|except)\b[^.]*Mac", said), said
