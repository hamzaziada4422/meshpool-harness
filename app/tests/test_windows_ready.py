"""Windows, out of the box (standard user, no admin, company-managed laptop). None of this runs Windows: the Windows
calls are faked, and the rules that must hold on every platform are checked with the platform patched.

Covers: Job Objects (the app's children die with it, a command has a memory ceiling), no console windows, the company
proxy found by script, plain messages for company rules (AppLocker, antivirus, OneDrive, protected folders, long
paths), a console that is not UTF-8, Arabic file names, no listening socket that is not on 127.0.0.1, and how many
questions a person sees on a computer with no command sandbox."""
import io
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from meshpool_harness import errors as ERR  # noqa: E402
from meshpool_harness import winjob, winproc, winproxy  # noqa: E402

APP = Path(__file__).resolve().parents[1] / "meshpool_harness"


# ---------------------------------------------------------------- Job Objects
class FakeK32:
    """kernel32 as far as winjob uses it: records the calls, hands out handles."""
    inside = 0

    def __init__(self, assign_ok=True, set_ok=True):
        self.calls, self.assign_ok, self.set_ok, self.n = [], assign_ok, set_ok, 100

    def CreateJobObjectW(self, *a):
        self.n += 1
        self.calls.append(("create", self.n))
        return self.n

    def SetInformationJobObject(self, job, cls, ref, size):
        info = ref._obj
        self.calls.append(("limits", job, cls, info.Basic.LimitFlags, info.JobMemoryLimit))
        return 1 if self.set_ok else 0

    def AssignProcessToJobObject(self, job, proc):
        self.calls.append(("assign", job, proc))
        return 1 if self.assign_ok else 0

    def GetCurrentProcess(self):
        return -1

    def IsProcessInJob(self, proc, job, out):
        out._obj.value = self.inside
        return 1

    def CloseHandle(self, h):
        self.calls.append(("close", h))
        return 1


@pytest.fixture(autouse=True)
def _fresh_job_state(monkeypatch):
    monkeypatch.delenv("MH_NO_JOB", raising=False)
    monkeypatch.delenv("MH_CMD_MEMORY_MB", raising=False)
    saved = dict(winjob._APP)
    winjob._APP.update(job=None, tried=False, breakaway=False, nested=False)
    yield
    winjob._APP.update(saved)


def test_the_app_joins_a_kill_on_close_job_that_no_child_may_leave():
    k = FakeK32()
    assert winjob.adopt_app("nt", k) is True
    limits = [c for c in k.calls if c[0] == "limits"][0]
    assert limits[2] == 9 and limits[3] & winjob.KILL_ON_JOB_CLOSE and not limits[3] & winjob.BREAKAWAY_OK
    assert ("assign", 101, -1) in k.calls                       # the app itself, so every child is in the job
    with winjob.door(k) as opened:
        assert opened
    assert [c[3] for c in k.calls if c[0] == "limits"][1:] == [winjob.KILL_ON_JOB_CLOSE | winjob.BREAKAWAY_OK,
                                                               winjob.KILL_ON_JOB_CLOSE]
    assert winjob.adopt_app("nt", FakeK32()) is True and winjob._APP["job"] == 101       # once only


def test_a_refusal_from_windows_changes_nothing_and_never_raises():
    k = FakeK32(assign_ok=False)
    assert winjob.adopt_app("nt", k) is False
    with winjob.door(k) as opened:
        assert not opened
    assert ("close", 101) in k.calls                            # the unused job is given back
    assert winjob.confine(subprocess.Popen([sys.executable, "-c", "pass"]), "nt", FakeK32(set_ok=False)) is False


def test_off_windows_and_when_switched_off_nothing_happens(monkeypatch):
    assert winjob.adopt_app("posix", FakeK32()) is False
    assert winjob.confine(object(), "posix", FakeK32()) is False
    monkeypatch.setenv("MH_NO_JOB", "1")
    k = FakeK32()
    assert winjob.adopt_app("nt", k) is False and k.calls == []


def test_a_command_gets_its_own_job_with_a_memory_ceiling():
    k = FakeK32()
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    p._handle = 777
    assert winjob.confine(p, "nt", k, cap=3 * 1024 ** 3) is True
    limits = [c for c in k.calls if c[0] == "limits"][0]
    assert limits[3] & winjob.JOB_MEMORY and limits[3] & winjob.KILL_ON_JOB_CLOSE and limits[4] == 3 * 1024 ** 3
    assert ("assign", 101, 777) in k.calls


def test_the_memory_ceiling_is_half_the_computer_between_two_and_eight_gigabytes(monkeypatch):
    gb = 1024 ** 3
    assert winjob.memory_cap_bytes(8 * gb) == 4 * gb
    assert winjob.memory_cap_bytes(2 * gb) == 2 * gb            # a small laptop still gets room to work
    assert winjob.memory_cap_bytes(64 * gb) == 8 * gb
    monkeypatch.setenv("MH_CMD_MEMORY_MB", "1500")
    assert winjob.memory_cap_bytes(64 * gb) == 1500 * 1024 ** 2
    monkeypatch.setenv("MH_CMD_MEMORY_MB", "0")
    assert winjob.memory_cap_bytes() == 0                       # off


# ---------------------------------------------------------------- no console windows, installer may leave the job
class FakePopen:
    seen: list = []
    fail_breakaway = False

    def __init__(self, *a, **kw):
        fl = kw.get("creationflags", 0)
        if self.fail_breakaway and fl & winjob.CREATE_BREAKAWAY_FROM_JOB:
            raise PermissionError("access denied")
        FakePopen.seen.append(fl)


def test_every_program_is_started_without_a_console_window():
    FakePopen.seen = []
    cls = type("P", (FakePopen,), {})
    assert winproc.install(cls, name="nt")
    cls(["git", "status"])
    cls(["x"], creationflags=0x200)
    assert all(f & winproc.CREATE_NO_WINDOW for f in FakePopen.seen) and len(FakePopen.seen) == 2
    assert winproc.install(cls, name="posix") is False


def test_a_detached_program_leaves_the_apps_job_so_the_updater_survives_the_app(monkeypatch):
    FakePopen.seen = []
    cls = type("P2", (FakePopen,), {})
    winproc.install(cls, name="nt")
    k = FakeK32()
    monkeypatch.setattr(winjob, "_kernel32", lambda: k)
    winjob._APP.update(job=55, breakaway=True)
    cls(["installer.exe"], creationflags=0x8 | 0x200)
    assert [c[3] for c in k.calls if c[0] == "limits"] == [winjob.KILL_ON_JOB_CLOSE | winjob.BREAKAWAY_OK,
                                                           winjob.KILL_ON_JOB_CLOSE]      # open for that start only
    assert FakePopen.seen[-1] & winjob.CREATE_BREAKAWAY_FROM_JOB and FakePopen.seen[-1] & 0x8
    cls.fail_breakaway = True                                   # the job does not allow it: start inside the job
    cls(["installer.exe"], creationflags=0x8)
    assert FakePopen.seen[-1] == 0x8
    winjob._APP.update(job=None, breakaway=False)
    cls.fail_breakaway = False
    cls(["installer.exe"], creationflags=0x8)
    assert FakePopen.seen[-1] == 0x8                            # no app job: nothing added


def test_a_program_the_user_opens_a_file_in_leaves_the_apps_job(monkeypatch):
    k = FakeK32()
    monkeypatch.setattr(winjob, "_kernel32", lambda: k)
    assert winjob.adopt_app("nt", k)
    k.calls.clear()
    opened = []
    start = winproc.outliving(lambda p, *a: opened.append((p, [c[3] for c in k.calls])))
    start("C:\\a\\deck.pptx")
    free = winjob.KILL_ON_JOB_CLOSE | winjob.BREAKAWAY_OK | winjob.SILENT_BREAKAWAY_OK
    assert opened == [("C:\\a\\deck.pptx", [free])]
    assert k.calls[-1][3] == winjob.KILL_ON_JOB_CLOSE           # closed again

    def gone(p):
        raise OSError("no app for this file")
    with pytest.raises(OSError):
        winproc.outliving(gone)("x.pptx")
    assert k.calls[-1][3] == winjob.KILL_ON_JOB_CLOSE


def test_a_helper_of_the_app_opens_files_through_file_explorer(monkeypatch, tmp_path):
    k = FakeK32()
    k.inside = 1
    monkeypatch.setattr(winjob, "_kernel32", lambda: k)
    assert winjob.adopt_app("nt", k) and winjob.nested()
    ran, direct = [], []
    monkeypatch.setattr(winproc.subprocess, "Popen", ran.append)
    f = tmp_path / "a, b.xlsx"
    f.write_text("x", encoding="utf-8")
    start = winproc.outliving(lambda p, *a: direct.append(p))
    start(str(f))
    start("https://example.com/?a=1,2")
    assert ran == [f'explorer.exe "{f}"'] and direct == ["https://example.com/?a=1,2"]


# ---------------------------------------------------------------- the company proxy
def test_winhttp_answers_become_one_proxy_address():
    assert winproxy.pick("proxy.corp:8080") == "http://proxy.corp:8080"
    assert winproxy.pick("a:1;b:2") == "http://a:1"
    assert winproxy.pick("http=a:80;https=b:443") == "http://b:443"
    assert winproxy.pick("http=a:80", "https") == ""
    assert winproxy.pick("") == "" and winproxy.pick("DIRECT") == ""


def test_a_proxy_found_by_script_is_set_for_the_model_address_and_local_addresses_bypass_it():
    env = {}
    got = winproxy.apply("https://llm.meshpool.ai/v1", name="nt", lookup=lambda url: "gw.bank.local:3128", env=env)
    assert got == "http://gw.bank.local:3128" and env["HTTPS_PROXY"] == env["HTTP_PROXY"] == got
    assert {"localhost", "127.0.0.1", "::1"} <= set(env["NO_PROXY"].split(","))


def test_a_proxy_the_person_or_their_it_team_already_set_is_never_replaced():
    env = {"HTTPS_PROXY": "http://mine:1"}
    assert winproxy.apply(name="nt", lookup=lambda u: "other:2", env=env) == "" and env["HTTPS_PROXY"] == "http://mine:1"


def test_no_proxy_found_or_a_lookup_that_fails_or_is_switched_off_sets_nothing():
    for lookup, extra in ((lambda u: "", {}), (lambda u: (_ for _ in ()).throw(OSError("winhttp")), {}),
                          (lambda u: "p:1", {"MESHPOOL_PROXY_AUTODETECT": "0"})):
        env = dict(extra)
        assert winproxy.apply(name="nt", lookup=lookup, env=env) == ""
        assert "HTTPS_PROXY" not in env
    assert winproxy.apply(name="posix", lookup=lambda u: "p:1", env={}) == ""


def test_system_certificates_are_trusted_so_a_company_that_inspects_tls_works():
    from meshpool_harness.core import http as H
    src = (APP / "core" / "http.py").read_text(encoding="utf-8")
    assert "truststore.inject_into_ssl()" in src and hasattr(H, "use_system_trust")
    assert "truststore" in (APP.parent / "requirements.txt").read_text(encoding="utf-8")
    assert "use_system_trust()" in (APP / "cli.py").read_text(encoding="utf-8")        # first thing at start-up


# ---------------------------------------------------------------- plain words for company rules
def _winerr(cls, code, path):
    e = cls(13, "x", path)
    e.winerror = code
    return e


@pytest.mark.parametrize("code", [1260, 4551, 225, 226])
def test_a_program_blocked_by_company_rules_is_said_plainly_and_names_it_team(code):
    said = ERR.os_error(_winerr(PermissionError, code, r"C:\Users\a\AppData\Local\Programs\meshpool\runtime\soffice.exe"))
    assert "IT team" in said and "not a problem with your file" in said
    assert "WinError" not in said and "AppLocker" not in said and "\\" not in said


@pytest.mark.parametrize("code", [362, 391, 393, 398])
def test_a_file_that_is_only_on_onedrive_says_how_to_download_it(code):
    said = ERR.os_error(_winerr(OSError, code, r"C:\Users\a\OneDrive - Bank\Documents\ميزانية.xlsx"))
    assert "OneDrive" in said and "Always keep on this device" in said and "ميزانية.xlsx" in said


def test_access_denied_with_nothing_open_points_at_windows_security_and_a_file_in_use_still_says_so():
    said = ERR.os_error(_winerr(PermissionError, 5, r"C:\Users\a\Documents\deck.pptx"))
    assert "Windows Security" in said and "deck.pptx" in said
    assert "open in another program" in ERR.os_error(_winerr(PermissionError, 32, r"C:\x\deck.pptx"))


def test_a_path_past_260_characters_is_said_plainly():
    deep = "C:\\Users\\a\\OneDrive - A Very Long Company Name\\" + "\\".join(["Quarterly board materials"] * 8) + "\\deck.pptx"
    assert len(deep) > 250
    said = ERR.os_error(_winerr(FileNotFoundError, 3, deep))
    assert "too long for Windows" in said and "shorter folder" in said
    assert "too long for Windows" in ERR.os_error(_winerr(OSError, 206, "x.xlsx"))
    assert "No file or folder" in ERR.os_error(_winerr(FileNotFoundError, 3, r"C:\short\a.xlsx"))     # a real missing file


def test_the_tool_card_text_gets_the_same_plain_words():
    raw = "ERROR: PermissionError: [WinError 1260] This program is blocked by group policy: 'C:\\x\\soffice.exe'"
    assert "IT team" in ERR.tool_card(raw)
    raw = "ERROR: PermissionError: [WinError 5] Access is denied: 'C:\\Users\\a\\Documents\\deck.pptx'"
    assert "Windows Security" in ERR.tool_card(raw)


# ---------------------------------------------------------------- long paths, Arabic names, a cp1252 console
def test_a_new_file_name_is_shortened_so_the_whole_path_fits_on_windows(tmp_path):
    from meshpool_harness.agent import office_mcp_server as O
    folder = tmp_path / ("x" * 100)
    name = "تقرير الأرباح الفصلي للبنك " * 8 + ".xlsx"
    lim = len(str(folder)) + 60                                            # the temp folder's depth differs by system
    fit = O._fit(folder / name, limit=lim)
    assert len(str(fit)) <= lim and fit.suffix == ".xlsx" and fit.parent == folder and fit.stem.startswith("تقرير")
    assert O._fit(folder / "short.xlsx", limit=lim) == folder / "short.xlsx"
    assert O._fit(folder / name, limit=0) == folder / name                 # not Windows: unchanged
    assert O._free(folder / name, limit=lim) == fit                        # a free name is the shortened one
    deep = tmp_path / ("d" * 235) / ("n" * 40 + ".xlsx")
    assert O._fit(deep, limit=len(str(deep.parent)) + 5) == deep                                 # the folder alone is too deep: left as is


def test_arabic_file_names_stay_whole_and_within_the_byte_limit():
    from meshpool_harness.agent import office_mcp_server as O
    n = O._safe_name("الميزانية العمومية.xlsx", "Workbook.xlsx", ".xlsx")
    assert n == "الميزانية العمومية.xlsx"
    long = O._safe_name("ا" * 400 + ".xlsx", "Workbook.xlsx", ".xlsx")
    assert len(long.encode("utf-8")) <= 160 and long.endswith(".xlsx")
    assert "_" in O._safe_name('a<b>:"c|d?.xlsx', "W.xlsx", ".xlsx") and "<" not in O._safe_name("a<b.xlsx", "W.xlsx", ".xlsx")


def test_a_cp1252_console_cannot_crash_the_app_on_arabic_or_the_interface_glyphs():
    from meshpool_harness.agent import tui_render as R
    raw = io.BytesIO()
    console = io.TextIOWrapper(raw, encoding="cp1252", errors="strict")
    with pytest.raises(UnicodeEncodeError):
        console.write("الميزانية")
    raw2 = io.BytesIO()
    console = io.TextIOWrapper(raw2, encoding="cp1252", errors="strict")
    saved = R.ASCII[0]
    try:
        assert R.prepare_streams([console]) is False
        console.write("الميزانية ❯ …")
        console.flush()
        assert "الميزانية".encode("utf-8") in raw2.getvalue()
    finally:
        R.ASCII[0] = saved


def test_crlf_files_are_read_the_same_as_lf_files():
    from meshpool_harness.agent.core import _norm_text
    assert _norm_text("a\r\nb\r\n") == _norm_text("a\nb\n")


# ---------------------------------------------------------------- no Windows Firewall prompt: loopback only
_LISTEN = re.compile(r"""(?:Server|HTTPServer|create_server|start_server)\s*\(\s*\(\s*["'](?P<host>[^"']*)["']|\.bind\(\s*\(\s*["'](?P<h2>[^"']*)["']""")


def test_every_listening_socket_is_on_127_0_0_1_or_ipv6_loopback():
    """A socket on 0.0.0.0 or "" makes Windows Firewall ask a person with no admin rights to allow the app."""
    bad, seen = [], 0
    for f in APP.rglob("*.py"):
        if "vendor" in f.parts or "__pycache__" in f.parts:
            continue
        for n, line in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            m = _LISTEN.search(line)
            if m:
                seen += 1
                if (m.group("host") if m.group("host") is not None else m.group("h2")) not in ("127.0.0.1", "::1", "localhost"):
                    bad.append(f"{f.relative_to(APP)}:{n}: {line.strip()[:100]}")
            if re.search(r"""host\s*=\s*["'](?:0\.0\.0\.0|)["']\s*[,)]""", line) and "accept" not in line:
                bad.append(f"{f.relative_to(APP)}:{n}: {line.strip()[:100]}")
    assert seen >= 6, "the check found too few servers: its pattern needs updating"
    assert bad == []


def test_the_apps_own_servers_report_a_loopback_address(tmp_path):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    srv = ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
    try:
        assert srv.server_address[0] == "127.0.0.1"
    finally:
        srv.server_close()
    src = (APP / "ui" / "server.py").read_text(encoding="utf-8")
    assert '_Server(("127.0.0.1", p), Handler)' in src and '_Server(("", ' not in src and '_Server(("0.0.0.0"' not in src


def test_no_program_runs_a_script_file_that_a_restricted_execution_policy_would_refuse():
    """-Command text is not blocked by Restricted or AllSigned; a .ps1 run with -File is, unless Bypass is given."""
    bad = []
    for f in list(APP.rglob("*.py")) + [p for p in (APP.parents[1] / "packaging").rglob("*") if p.suffix in (".nsh", ".nsi")]:
        if "vendor" in f.parts:
            continue
        for n, line in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if re.search(r"powershell", line, re.I) and re.search(r'["\s]-File["\s]', line) and "ExecutionPolicy" not in line:
                bad.append(f"{f.name}:{n}")
    assert bad == []


# ---------------------------------------------------------------- how many questions on a computer with no sandbox
from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402
from meshpool_harness.core import sandbox as SB  # noqa: E402

OFFICE = "mcp__meshpool_office__"


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.setenv("MH_SANDBOX_AUTO", "1")
    monkeypatch.delenv("MH_SANDBOX", raising=False)
    home = tmp_path / "home"
    proj = home / "Deals"
    proj.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    for n in ("report.pdf", "deck.pptx", "statement.xlsx", "model.py", "notes.md"):
        (proj / n).write_bytes(b"x")
    return proj


def _agent(proj, monkeypatch, sandbox: bool, answer="always", mode="ask"):
    monkeypatch.setattr(SB, "available", lambda *a, **k: sandbox)
    asked = []

    def ap(kind, title, detail, scope=""):
        asked.append({"kind": kind, "title": title, "scope": scope})
        return (answer, "")
    return Agent(str(proj), mode=mode, approve=ap), asked


TASKS = {
    "deck from a PDF": [("read_file", {"path": "report.pdf"}), (OFFICE + "read_document", {"path": "report.pdf"}),
                        ("bash", {"command": "python extract_tables.py report.pdf > tables.json"}),
                        (OFFICE + "make_deck", {"filename": "Deck.pptx", "slides": []}),
                        (OFFICE + "check_deck", {"path": "Deck.pptx"}),
                        ("bash", {"command": "soffice --headless --convert-to pdf Deck.pptx"}),
                        ("edit", {"path": "notes.md", "old": "x", "new": "y"})],
    "Arabic statement into Excel": [(OFFICE + "read_document", {"path": "statement.xlsx"}),
                                    (OFFICE + "make_spreadsheet", {"filename": "الميزانية.xlsx", "sheets": []}),
                                    (OFFICE + "check_workbook", {"path": "الميزانية.xlsx"}),
                                    ("write_file", {"path": "spread.py", "content": "print(1)"}),
                                    ("bash", {"command": "python spread.py statement.xlsx"})],
    "revise a deck": [(OFFICE + "read_document", {"path": "deck.pptx"}),
                      (OFFICE + "edit_office_file", {"path": "deck.pptx", "edits": []}),
                      (OFFICE + "check_deck", {"path": "deck.pptx"}),
                      ("bash", {"command": "soffice --headless --convert-to pdf deck.pptx"})],
    "DCF model": [("write_file", {"path": "dcf2.py", "content": "import openpyxl"}), ("bash", {"command": "python dcf2.py"}),
                  (OFFICE + "make_spreadsheet", {"filename": "DCF.xlsx", "sheets": []}),
                  (OFFICE + "check_workbook", {"path": "DCF.xlsx"}),
                  ("bash", {"command": "python -m pytest -q"}), ("edit", {"path": "model.py", "old": "x", "new": "b"})],
}
# most questions a person sees in one chat once they pick "Allow for this whole chat" on the first one
ASKS_NO_SANDBOX = {"deck from a PDF": 1, "Arabic statement into Excel": 1, "revise a deck": 0, "DCF model": 1}


@pytest.mark.parametrize("task", list(TASKS))
def test_questions_per_task_on_windows_are_few_and_the_same_everywhere_else_is_zero(task, folder, monkeypatch):
    a, asked = _agent(folder, monkeypatch, sandbox=False)
    for name, args in TASKS[task]:
        assert a._permit(name, dict(args))[0], (name, args)
    assert len(asked) == ASKS_NO_SANDBOX[task], asked
    b, asked_b = _agent(folder, monkeypatch, sandbox=True)
    for name, args in TASKS[task]:
        assert b._permit(name, dict(args))[0]
    assert asked_b == []


def test_the_files_the_app_writes_itself_never_ask_inside_the_project(folder, monkeypatch):
    a, asked = _agent(folder, monkeypatch, sandbox=False)
    for tool in ("make_deck", "make_spreadsheet", "make_document", "make_pdf", "add_slides", "convert_document"):
        assert a._permit(OFFICE + tool, {"filename": "x.pptx"})[0], tool
    assert a._permit("edit", {"path": "notes.md", "old": "x", "new": "y"})[0]
    assert a._permit("write_file", {"path": "new.md", "content": "hi"})[0]
    assert a._permit("bash", {"command": "soffice --headless --convert-to pdf deck.pptx"})[0]
    assert asked == []


def test_what_leaves_the_project_deletes_or_goes_online_still_asks_with_no_sandbox(folder, monkeypatch, tmp_path):
    a, asked = _agent(folder, monkeypatch, sandbox=False, answer="no")
    other = tmp_path / "elsewhere" / "x.md"
    other.parent.mkdir()
    risky = [("write_file", {"path": str(other), "content": "x"}),
             ("edit", {"path": "../home/../elsewhere.md", "old": "", "new": "x"}),
             ("bash", {"command": "rm -rf notes.md"}), ("bash", {"command": "curl https://example.com/x -o x"}),
             ("bash", {"command": "pip install pandas"}), ("bash", {"command": "cp report.pdf ~/Desktop/"}),
             ("bash", {"command": "soffice --headless --convert-to pdf ~/Documents/other.docx"}),
             ("bash", {"command": "soffice --headless --convert-to pdf deck.pptx --outdir ~/Documents"}),
             ("bash", {"command": "python x.py && soffice --headless --convert-to pdf deck.pptx"})]
    for name, args in risky:
        assert a._permit(name, dict(args))[0] is False, (name, args)
    assert len(asked) == len(risky)


def test_a_file_open_in_excel_asks_before_it_is_changed_and_the_yes_is_not_a_folder_yes(folder, monkeypatch):
    (folder / "~$statement.xlsx").write_bytes(b"")
    a, asked = _agent(folder, monkeypatch, sandbox=False, answer="always")
    assert a._permit(OFFICE + "edit_office_file", {"path": "statement.xlsx", "in_place": True, "operations": []})[0]
    assert len(asked) == 1 and asked[0]["scope"] == "once"
    assert a._permit("bash", {"command": "python x.py"})[0] and len(asked) == 2     # a shell step still asks once


def test_every_question_is_one_plain_sentence_without_jargon(folder, monkeypatch):
    a, asked = _agent(folder, monkeypatch, sandbox=False, answer="no")
    for name, args in [("bash", {"command": "python x.py"}), ("bash", {"command": "rm -rf notes.md"}),
                       ("bash", {"command": "pip install pandas"}), ("write_file", {"path": "/etc/x", "content": "x"})]:
        a._permit(name, dict(args))
    for q in asked:
        text = q["title"] + " " + q["scope"]
        assert not re.search(r"sandbox|policy|isolated|bubblewrap|seatbelt|job object|token", text, re.I), text
        assert "\n" not in q["title"] and len(q["title"]) < 160
    assert asked[0]["scope"] == "ordinary steps in this folder"


def test_the_internet_switch_still_stops_a_command_that_goes_online_when_nothing_can_cut_the_network(folder):
    from meshpool_harness import offline as OFF
    for cmd in ("curl https://example.com", "pip install requests", "git clone https://github.com/a/b",
                "powershell -Command \"Invoke-WebRequest https://example.com\"", "winget install x"):
        assert OFF.screen(cmd), cmd
    assert not OFF.screen("python build_deck.py")


# ---------------------------------------------------------------- a command never leaves its job (0.0.52)
def test_a_command_waits_until_it_is_in_its_job(monkeypatch):
    """It starts paused, joins its job, and only then runs; also when Windows refuses the job."""
    order = []
    k = FakeK32()
    monkeypatch.setattr(k, "AssignProcessToJobObject", lambda *a: order.append("job") or 1)
    monkeypatch.setattr(winjob, "_let_go", lambda p: order.append("go"))
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    p._handle = 777
    assert winjob.confine(p, "nt", k) is True and order == ["job", "go"]
    order.clear()
    assert winjob.confine(p, "nt", FakeK32(set_ok=False)) is False and order == ["go"]
    assert winjob.held("nt") == 0x4 and winjob.held("posix") == 0
    monkeypatch.setenv("MH_NO_JOB", "1")
    assert winjob.held("nt") == 0


def test_every_command_started_paused_is_let_go():
    """A command started with held() and never given to confine() would hang for ever: each use has its confine."""
    for f, n in (("core/tools.py", 2), ("proctree.py", 2)):
        src = (APP / f).read_text(encoding="utf-8")
        starts = [m.start() for m in re.finditer(r"held\(\)", src)
                  if not re.search(r"(?:def _|return winjob\.)$", src[max(0, m.start() - 20):m.start()])]
        assert len(starts) == n, (f, starts)
        for i in starts:
            assert re.search(r"subprocess\.Popen\((?:.|\n)*?confine\(p", src[i:i + 2600]), (f, i)


def test_every_outside_engine_gets_a_job_of_its_own():
    """Hermes, Pi, Codex and the others start commands by themselves. Without a job, Stop missed what those started."""
    for f in ("harnesses/acp.py", "harnesses/pi_rpc.py"):
        src = (APP / f).read_text(encoding="utf-8")
        assert "proctree.popen_owned(" in src and "self._p = subprocess.Popen(" not in src, f


GIT_BASH = next((p for p in (r"C:\Program Files\Git\bin\bash.exe", r"C:\Program Files\Git\usr\bin\bash.exe") if os.path.exists(p)), "")
WIN_GIT = pytest.mark.skipif(os.name != "nt" or not GIT_BASH, reason="needs Windows and Git for Windows")
PRE = r'''
import os, subprocess, sys, time, psutil
from pathlib import Path
sys.path.insert(0, sys.argv[1])
BASH, TMP = sys.argv[2], Path(sys.argv[3])
MARK = "mark" + str(os.getpid())
# the bundled Git's own kind of sleep: a script that hands over to PowerShell (packaging/build_all.py)
(TMP / "bin").mkdir(exist_ok=True)
(TMP / "bin" / "wait97").write_bytes(b"#!/bin/sh\nexec powershell -NoProfile -Command \"Start-Sleep -Seconds 97; '" + MARK.encode() + b"'\"\n")
os.environ["PATH"] = str(TMP / "bin") + os.pathsep + os.environ["PATH"]
def left():
    out = []
    for q in psutil.process_iter(["name", "cmdline"]):
        c = " ".join(q.info["cmdline"] or [])
        if MARK in c or (q.info["name"] or "").lower() == "sh.exe" and "wait97" in c:
            out.append(q)
    return out
def running(n, s=40):
    end = time.time() + s
    while time.time() < end and len(left()) < n:
        time.sleep(0.2)
    print("running", len(left()) >= n, flush=True)
def report():
    time.sleep(1.5)
    q = left()
    print("left", len(q), flush=True)
    for x in q:
        x.kill()
'''


def _on_windows(tmp_path, code):
    f = tmp_path / "run.py"
    f.write_text(PRE + code, encoding="utf-8")
    r = subprocess.run([sys.executable, str(f), str(APP.parent), GIT_BASH, str(tmp_path)],
                       capture_output=True, text=True, timeout=150)
    return r.stdout + r.stderr


@WIN_GIT
def test_what_an_outside_engine_runs_ends_with_stop(tmp_path):
    '''Hermes, Pi and Codex start commands by themselves; Stop leaves the engine itself running.'''
    out = _on_windows(tmp_path, r'''
from meshpool_harness.harnesses.acp import ACPAgent
from meshpool_harness import proctree
ENGINE = "import subprocess,sys,time\nfor i in range(4): subprocess.Popen([sys.argv[1], '-c', 'wait97; echo x'], stdout=-3, stderr=-3)\ntime.sleep(99)"
start = getattr(proctree, "popen_owned", subprocess.Popen)
a = ACPAgent.__new__(ACPAgent)
a._p = start([sys.executable, "-c", ENGINE, BASH], creationflags=0x08000000)
running(4); time.sleep(1)
a._kill_new_children(set())
report()
print("engine alive", a._p.poll() is None)
proctree.kill_tree(a._p)
''')
    assert "running True" in out and "left 0" in out and "engine alive True" in out, out


@WIN_GIT
def test_what_an_outside_engine_runs_ends_with_the_app(tmp_path):
    '''No job of its own for the command here: the app's job alone must hold everything it starts.'''
    out = _on_windows(tmp_path, r'''
CODE = "import subprocess, sys, time; sys.path.insert(0, sys.argv[1]); import meshpool_harness\n" \
       "for i in range(4): subprocess.Popen([sys.argv[2], '-c', 'wait97; echo x'], stdout=-3, stderr=-3)\ntime.sleep(99)"
app = subprocess.Popen([sys.executable, "-c", CODE, sys.argv[1], BASH])
running(4); time.sleep(1)
app.kill(); app.wait()
report()
''')
    assert "running True" in out and "left 0" in out, out


@WIN_GIT
def test_the_updaters_installer_still_outlives_the_app(tmp_path):
    out = _on_windows(tmp_path, r'''
CODE = "import sys, time; sys.path.insert(0, sys.argv[1])\nfrom meshpool_harness.autoupdate import _launch_detached\n" \
       "_launch_detached([sys.executable, '-c', \"import time,sys; time.sleep(8); open(sys.argv[1], 'w').write('done')\", sys.argv[2]])\n" \
       "print('up', flush=True); time.sleep(99)"
flag = TMP / "installed.txt"
app = subprocess.Popen([sys.executable, "-c", CODE, sys.argv[1], str(flag)], stdout=subprocess.PIPE)
app.stdout.readline(); time.sleep(1); app.kill(); app.wait()
print("early", flag.exists()); time.sleep(12); print("finished", flag.exists())
''')
    assert "early False" in out and "finished True" in out, out


@WIN_GIT
@pytest.mark.parametrize("who", ["app", "helper"])
def test_the_program_a_file_opens_in_outlives_the_app(tmp_path, who):
    '''A deck opened in PowerPoint from the app: closing the app ended PowerPoint, and with it unsaved work.'''
    out = _on_windows(tmp_path, "WHO = " + repr(who) + r'''
import winreg
ext = ".mp" + MARK
prog, f = TMP / "viewer.py", TMP / ("a, b" + ext)
prog.write_text("import sys,time\nfor i in range(60): open(sys.argv[1] + '.beat', 'a').write('x'); time.sleep(0.25)\n")
f.write_text("x")
def key(k, v):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, "Software\\Classes\\" + k) as h:
        winreg.SetValueEx(h, None, 0, winreg.REG_SZ, v)
key(ext, MARK); key(MARK + "\\shell\\open\\command", '"%s" "%s" "%%1"' % (sys.executable, prog))
def size():
    b = Path(str(f) + ".beat")
    return b.stat().st_size if b.exists() else 0
HEAD = "import os,subprocess,sys,time; sys.path.insert(0, sys.argv[1]); import meshpool_harness; from meshpool_harness import winjob\n"
code = HEAD + ("winjob._APP['nested'] = False\n" if WHO == "app" else "") + "os.startfile(sys.argv[2]); time.sleep(60)"
if WHO == "helper":
    code = HEAD + "subprocess.Popen([sys.executable, '-c', " + repr(code) + ", *sys.argv[1:]]); time.sleep(60)"
try:
    app = subprocess.Popen([sys.executable, "-c", code, sys.argv[1], str(f)])
    end = time.time() + 30
    while size() < 3 and time.time() < end:
        time.sleep(0.1)
    print("opened", size() > 0)
    app.kill(); app.wait(); time.sleep(1); a = size(); time.sleep(2)
    print("goes on", size() > a)
finally:
    for k in (ext, MARK + "\\shell\\open\\command", MARK + "\\shell\\open", MARK + "\\shell", MARK):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, "Software\\Classes\\" + k)
        except OSError:
            pass
''')
    assert "opened True" in out and "goes on True" in out, out


ESCAPES = r'''
import subprocess, sys, time, psutil
sys.path.insert(0, sys.argv[1])
from meshpool_harness import winjob, winproc
winproc.install()
assert winjob.adopt_app()
if sys.argv[3] == "old":                    # as it was: started, then put in its job a moment later
    winjob.held = lambda *a: 0
    late = 0.05
else:
    late = 0.05                             # the same busy computer
ps = []
for i in range(20):
    p = subprocess.Popen([sys.argv[2], "-c", "sleep 97; echo slept"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=0x200 | 0x08000000 | winjob.held())
    time.sleep(late * (i % 5))
    assert winjob.confine(p)
    ps.append(p)
time.sleep(4)
def sleeps():
    out = 0
    for q in psutil.process_iter(["cmdline"]):
        c = " ".join(q.info["cmdline"] or [])
        out += "sleep" in c and c.rstrip().endswith("97")
    return out
print("running", sleeps())
for p in ps:
    winjob.terminate(p)
time.sleep(1)
print("left", sleeps())
for q in psutil.process_iter(["cmdline"]):
    c = " ".join(q.info["cmdline"] or [])
    if "sleep" in c and c.rstrip().endswith("97"):
        q.kill()
'''


@WIN_GIT
def test_stop_ends_what_a_git_bash_command_started_on_a_busy_computer(tmp_path):
    """The device check of 23 December: a chat's "sleep 25" went on after Stop and after the app had closed."""
    f = tmp_path / "escapes.py"
    f.write_text(ESCAPES, encoding="utf-8")
    r = subprocess.run([sys.executable, str(f), str(APP.parent), GIT_BASH, "new"], capture_output=True, text=True, timeout=120)
    assert "running 20" in r.stdout and "left 0" in r.stdout, r.stdout + r.stderr
