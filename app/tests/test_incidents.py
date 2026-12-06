"""The incident log (incidents.py): each failure class is injected and must be recorded, recovered from where meshpool
can, and kept free of secrets, paths and content."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest

from meshpool_harness import incidents as IN

TESTKIT = Path(__file__).resolve().parents[2] / "testkit"
posix = pytest.mark.skipif(os.name == "nt", reason="stand-in LibreOffice is a shell script")


@pytest.fixture
def log(tmp_path, monkeypatch):
    p = tmp_path / "logs" / "incidents.jsonl"
    monkeypatch.setenv("MH_INCIDENTS", str(p))
    IN.reset()
    yield p
    IN.reset()


def rows(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


# ---------------------------------------------------------------- the line itself
def test_a_line_has_the_fields_and_no_secrets_paths_or_content(log):
    try:
        raise RuntimeError("failed on /Users/sam/Clients/Acme Q3.xlsx with key sk-ant-abcdefghijklmnopqrstuvwxyz123 "
                           "for sam@acme.com at https://api.acme.com/v1?token=zzz quoting "
                           "'Dear board, our confidential revenue forecast for next year is attached'")
    except RuntimeError as e:
        IN.record("libreoffice", "exit", "convert", e, recovered=False, action="said why")
    (r,) = rows(log)
    for k in ("v", "ts", "component", "code", "step", "exc", "where", "msg", "recovered", "action", "app", "os",
              "arch", "py", "fp"):
        assert k in r
    assert r["component"] == "libreoffice" and r["code"] == "exit" and r["exc"] == "RuntimeError"
    assert r["recovered"] is False and r["where"] == []        # raised in the test, not in meshpool's code
    for leak in ("/Users", "Acme Q3", "sk-ant", "sam@acme.com", "api.acme.com", "zzz", "confidential"):
        assert leak not in json.dumps(r), leak
    assert len(r["msg"]) <= IN.MSG_MAX


def test_where_names_meshpool_frames_only(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_INCIDENTS", "off")
    try:
        IN.recover(lambda: 1 / 0, component="app", code="uncaught", tries=1)
    except ZeroDivisionError as e:
        w = IN.where(e)
    assert w == ["meshpool_harness.incidents:recover"]


def test_off_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_INCIDENTS", "off")
    IN.reset()
    assert IN.record("app", "uncaught") is None and not IN.enabled()
    assert "off" in IN.report()


def test_a_folder_that_cannot_be_written_never_raises(tmp_path, monkeypatch):
    f = tmp_path / "file"
    f.write_text("x")
    monkeypatch.setenv("MH_INCIDENTS", str(f / "sub" / "incidents.jsonl"))     # a file where a folder should be
    IN.reset()
    assert IN.record("app", "uncaught") is None


def test_same_failure_same_fingerprint_different_message(log):
    a = IN.record("mcp", "died", "github", msg="pid 123 exited")
    b = IN.record("mcp", "died", "github", msg="pid 456 exited")
    c = IN.record("mcp", "died", "files", msg="pid 456 exited")
    assert a["fp"] == b["fp"] != c["fp"]


# ---------------------------------------------------------------- recover, count, digest
def test_recover_records_one_recovered_episode(log):
    n = []

    def flaky():
        n.append(1)
        if len(n) == 1:
            raise ConnectionError("reset")
        return "ok"
    assert IN.recover(flaky, component="engine", code="error", step="slides") == "ok"
    (r,) = rows(log)
    assert r["recovered"] is True and r["exc"] == "ConnectionError" and r["step"] == "slides"


def test_recover_gives_up_at_once_on_a_failure_that_would_repeat(log):
    calls = []

    def bad():
        calls.append(1)
        raise ValueError("bad request")
    with pytest.raises(ValueError):
        IN.recover(bad, component="engine", code="error", give_up=lambda e: isinstance(e, ValueError))
    assert len(calls) == 1 and rows(log)[0]["recovered"] is False


def test_count_and_tripped_include_earlier_processes(log):
    for _ in range(2):
        IN.record("libreoffice", "session-broken")
    IN.reset()                                       # a new process: the file is read again
    assert IN.count("libreoffice", "session-broken") == 2
    assert not IN.tripped("libreoffice", ("session-broken", "session-start"), 3)
    IN.record("libreoffice", "session-start")
    assert IN.tripped("libreoffice", ("session-broken", "session-start"), 3)
    assert IN.count("libreoffice", "session-broken", within_s=0) == 0


def test_digest_groups_and_puts_unrecovered_first(log):
    for _ in range(3):
        IN.record("ui", "route-error", "/api/x", recovered=True)
    for _ in range(2):
        IN.record("libreoffice", "crash", "convert", recovered=False)
    g = IN.digest()
    assert [x["code"] for x in g] == ["crash", "route-error"]
    assert g[0]["count"] == 2 and g[0]["unrecovered"] == 2 and g[0]["auto"] and g[0]["fix"]
    text = IN.report()
    assert "libreoffice/crash" in text and "meshpool does:" in text


# ---------------------------------------------------------------- LibreOffice: crash, hang, exit
def _fake_soffice(tmp_path: Path, body: str) -> str:
    exe = tmp_path / "soffice"
    exe.write_text("#!/bin/sh\n" + body)
    exe.chmod(0o755)
    return str(exe)


@posix
def test_libreoffice_crash_runs_once_more_and_is_recorded(log, tmp_path):
    from meshpool_harness import lo_run
    mark = tmp_path / "ran"
    exe = _fake_soffice(tmp_path, f'if [ -f "{mark}" ]; then echo done; exit 0; fi\ntouch "{mark}"\nkill -SEGV $$\n')
    lo_run.mark_warm(exe)
    r = lo_run.run_soffice([exe, "--convert-to", "pdf"], 20)
    assert r.returncode == 0 and "done" in r.stdout
    (row,) = rows(log)
    assert (row["component"], row["code"], row["recovered"]) == ("libreoffice", "crash", True)
    assert "SIGSEGV" in row["msg"]


@posix
def test_libreoffice_that_crashes_every_time_is_recorded_unrecovered(log, tmp_path):
    from meshpool_harness import lo_run
    exe = _fake_soffice(tmp_path, "kill -ABRT $$\n")
    lo_run.mark_warm(exe)
    r = lo_run.run_soffice([exe], 20)
    assert r.returncode < 0
    assert rows(log)[0]["recovered"] is False


@posix
def test_libreoffice_hang_is_stopped_and_recorded(log, tmp_path):
    from meshpool_harness import lo_run
    exe = _fake_soffice(tmp_path, "sleep 30\n")
    lo_run.mark_warm(exe)
    with pytest.raises(subprocess.TimeoutExpired):
        lo_run.run_soffice([exe], 0.5)
    (row,) = rows(log)
    assert row["code"] == "hang" and row["recovered"] is False


@posix
def test_libreoffice_error_exit_is_recorded_not_retried(log, tmp_path):
    from meshpool_harness import lo_run
    n = tmp_path / "n"
    exe = _fake_soffice(tmp_path, f'echo x >> "{n}"\necho "Error: source file could not be loaded" >&2\nexit 1\n')
    lo_run.mark_warm(exe)
    assert lo_run.run_soffice([exe], 20).returncode == 1
    assert n.read_text().count("x") == 1
    (row,) = rows(log)
    assert row["code"] == "exit" and "could not be loaded" in row["msg"]


def test_crashed_tells_a_crash_from_a_stop():
    from meshpool_harness import lo_run
    assert lo_run.crashed(-11) and lo_run.crashed(-6)
    assert not lo_run.crashed(-9) and not lo_run.crashed(-15) and not lo_run.crashed(0) and not lo_run.crashed(1)


# ---------------------------------------------------------------- LibreOffice: the kept session
def _session(monkeypatch, send):
    from meshpool_harness import lo_session as LS
    s = object.__new__(LS.Session)
    s.broken_until, s.starts = 0.0, 0
    monkeypatch.setattr(s, "alive", lambda: True, raising=False)
    monkeypatch.setattr(s, "_stop", lambda: None, raising=False)
    monkeypatch.setattr(s, "_start", lambda: setattr(s, "starts", s.starts + 1), raising=False)
    monkeypatch.setattr(s, "_send", send, raising=False)
    return s


def test_kept_session_broken_link_restarts_and_records_recovery(log, monkeypatch):
    from meshpool_harness import lo_session as LS
    n = []

    def send(*a):
        n.append(1)
        if len(n) == 1:
            raise LS.ConvertError("com.sun.star.lang.DisposedException: Binary URP bridge already disposed")
    s = _session(monkeypatch, send)
    s._convert("a", "b", "pdf", "", "", "", False, 10)
    assert s.starts == 1 and len(n) == 2
    assert rows(log)[0]["code"] == "session-broken" and rows(log)[0]["recovered"] is True


def test_kept_session_stuck_is_recorded(log, monkeypatch):
    from meshpool_harness import lo_session as LS

    def send(*a):
        raise LS.ConvertError(LS.STUCK)
    s = _session(monkeypatch, send)
    with pytest.raises(LS.ConvertError):
        s._convert("a", "b", "pdf", "", "", "", False, 10)
    assert rows(log)[0]["code"] == "session-stuck"


def test_kept_session_that_cannot_start_is_recorded(log, monkeypatch):
    from meshpool_harness import lo_session as LS
    s = _session(monkeypatch, lambda *a: None)
    monkeypatch.setattr(s, "alive", lambda: False, raising=False)

    def no(*a):
        raise OSError("no uno")
    monkeypatch.setattr(s, "_start", no, raising=False)
    with pytest.raises(OSError):
        s._convert("a", "b", "pdf", "", "", "", False, 10)
    assert rows(log)[0]["code"] == "session-start" and s.broken_until > time.time()


def test_kept_session_turns_itself_off_after_breaking_three_times(log, monkeypatch):
    from meshpool_harness import lo_session as LS
    monkeypatch.setenv("MH_LO_RESIDENT", "")
    monkeypatch.setattr(LS, "enabled", lambda: True)
    monkeypatch.setattr(LS, "real_office", lambda exe: True)
    monkeypatch.setattr(LS, "lo_python", lambda exe: "/usr/bin/python3")
    monkeypatch.setattr(LS, "_SESSIONS", {})
    monkeypatch.setattr(LS, "_OFF_SAID", [])
    assert LS.session("/x/soffice") is not None
    for code in ("session-broken", "session-stuck", "session-start"):
        IN.record("libreoffice", code)
    assert LS.session("/x/soffice") is None                      # one-off conversions from now on
    assert [r["code"] for r in rows(log)].count("session-off") == 1
    assert LS.session("/x/soffice") is None
    assert [r["code"] for r in rows(log)].count("session-off") == 1    # said once
    monkeypatch.setenv("MH_LO_RESIDENT", "1")                    # set by hand: kept on regardless
    assert LS.session("/x/soffice") is not None


# ---------------------------------------------------------------- MCP servers
def _mcp(tmp_path):
    from meshpool_harness.agent import mcp as M
    return M, M.Server("files", {"command": "true"}, tmp_path, [str(tmp_path)])


def test_mcp_server_that_died_is_restarted_and_recorded(log, tmp_path, monkeypatch):
    M, s = _mcp(tmp_path)
    monkeypatch.setattr(M, "_Stdio", lambda *a, **k: type("T", (), {"close": lambda self: None})())
    monkeypatch.setattr(s, "_handshake", lambda timeout: None)
    s._restart_stdio(0, 5)
    assert s._gen == 1
    (r,) = rows(log)
    assert (r["component"], r["code"], r["step"], r["recovered"]) == ("mcp", "died", "files", True)


def test_mcp_server_that_will_not_restart_is_recorded_unrecovered(log, tmp_path, monkeypatch):
    M, s = _mcp(tmp_path)
    monkeypatch.setattr(M, "_Stdio", lambda *a, **k: type("T", (), {"close": lambda self: None})())

    def boom(timeout):
        raise M.MCPError("server exited")
    monkeypatch.setattr(s, "_handshake", boom)
    with pytest.raises(M.MCPError):
        s._restart_stdio(0, 5)
    assert rows(log)[0]["recovered"] is False


def test_mcp_server_that_fails_to_start_is_recorded(log, tmp_path):
    from meshpool_harness.agent import mcp as M
    s = M.Server("broken", {"command": sys.executable, "args": ["-c", "import sys; sys.exit(3)"]}, tmp_path,
                 [str(tmp_path)])
    s.start(timeout=20)
    assert s.status == "error"
    r = [x for x in rows(log) if x["code"] == "start"]
    assert r and r[0]["step"] == "broken" and r[0]["recovered"] is False


# ---------------------------------------------------------------- engines
def test_engine_dropped_connection_runs_once_more(log, tmp_path, monkeypatch):
    from meshpool_harness import cli
    n = []

    class Flaky:
        @staticmethod
        def solve(*a, **k):
            n.append(1)
            if len(n) == 1:
                raise ConnectionResetError("connection reset by peer")
            return {"ok": True, "answer": "done", "artifacts": []}
    monkeypatch.setattr(cli, "_engine", lambda name: Flaky)
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "mh"))
    monkeypatch.setenv("MESHPOOL_API_KEY", "sk-test")
    res = cli.run_request("write a memo", [], str(tmp_path / "out"), engine="general", workdir=str(tmp_path))
    assert res["ok"] and len(n) == 2
    r = rows(log)[0]
    assert (r["component"], r["code"], r["step"], r["recovered"]) == ("engine", "error", "general", True)


def test_engine_bug_is_recorded_once_and_not_retried(log, tmp_path, monkeypatch):
    from meshpool_harness import cli
    n = []

    class Bug:
        @staticmethod
        def solve(*a, **k):
            n.append(1)
            raise KeyError("slides")
    monkeypatch.setattr(cli, "_engine", lambda name: Bug)
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "mh"))
    monkeypatch.setenv("MESHPOOL_API_KEY", "sk-test")
    res = cli.run_request("write a memo", [], str(tmp_path / "out"), engine="general", workdir=str(tmp_path))
    assert not res["ok"] and len(n) == 1
    assert rows(log)[0]["exc"] == "KeyError" and rows(log)[0]["recovered"] is False


# ---------------------------------------------------------------- the app's server
def test_server_that_fails_serves_again(log):
    from meshpool_harness.ui import server as SV
    n = []

    class H:
        def serve_forever(self):
            n.append(1)
            if len(n) < 3:
                raise OSError("select failed")
    SV._serve(H())
    assert len(n) == 3
    assert [r["recovered"] for r in rows(log)] == [True, True]


def test_server_that_keeps_failing_gives_up(log):
    from meshpool_harness.ui import server as SV

    class H:
        def serve_forever(self):
            raise OSError("select failed")
    with pytest.raises(OSError):
        SV._serve(H(), tries=1)
    assert [r["recovered"] for r in rows(log)] == [True, False]


def test_a_500_is_recorded_with_the_route_shape_only(log, tmp_path, monkeypatch):
    from meshpool_harness.ui import agent_api as A
    from meshpool_harness.ui import server as SV
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "mh"))

    def locked(*a, **k):
        raise PermissionError(13, "Permission denied", "/home/u/work/report.docx")
    monkeypatch.setattr(A, "view", locked)
    httpd = SV._Server(("127.0.0.1", 0), SV.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/agent/0f3a9c2b77e1?since=4",
                                     headers={"X-Meshpool-Token": SV.TOKEN, "Host": f"127.0.0.1:{port}"})
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req, timeout=10)
        assert e.value.code == 500
        r = [x for x in rows(log) if x["code"] == "route-error"][0]
        assert r["step"] == "/api/agent/:id" and r["exc"] == "PermissionError"
        assert "report.docx" not in json.dumps(r) and "since" not in r["step"]
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/incidents?days=1",
                                     headers={"X-Meshpool-Token": SV.TOKEN, "Host": f"127.0.0.1:{port}"})
        body = json.loads(urllib.request.urlopen(req, timeout=10).read())
        assert body["enabled"] and body["groups"][0]["code"] == "route-error"
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_uncaught_thread_exception_is_recorded(log, monkeypatch):
    monkeypatch.setattr(IN, "_HOOKED", [])
    monkeypatch.setattr(threading, "excepthook", lambda args: None)
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    IN.install_hooks()

    def bad():
        raise ZeroDivisionError("x")
    t = threading.Thread(target=bad, name="worker-17")
    t.start()
    t.join()
    r = rows(log)[0]
    assert (r["component"], r["code"], r["step"], r["exc"]) == ("app", "uncaught", "worker-N", "ZeroDivisionError")


# ---------------------------------------------------------------- the reports
def test_doctor_failures_prints_the_report(log, capsys):
    from meshpool_harness import cli
    IN.record("mcp", "start", "github", msg="spawn npx ENOENT", recovered=False)
    assert cli.main(["doctor", "--failures", "--days", "3"]) == 0
    out = capsys.readouterr().out
    assert "mcp/start [github]" in out and "spawn npx ENOENT" in out
    assert cli.main(["doctor", "--failures", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["groups"][0]["code"] == "start"


def test_triage_ranks_what_hurts_most_installs_first(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_INCIDENTS", "off")
    sys.path.insert(0, str(TESTKIT))
    import incident_triage as T

    def line(component, code, app="0.0.29", recovered=False):
        return json.dumps({"component": component, "code": code, "step": "", "exc": "", "where": [], "msg": "",
                           "recovered": recovered, "app": app, "os": "linux", "ts": "2026-12-01T00:00:00Z",
                           "fp": IN.fingerprint(component, code)})
    for i in range(3):                                   # three computers hit by a LibreOffice crash
        d = tmp_path / f"user{i}"
        d.mkdir()
        (d / "incidents.jsonl").write_text(line("libreoffice", "crash") + "\n")
    (tmp_path / "user0" / "incidents.jsonl").write_text(          # one computer with many recovered 500s, old
        (tmp_path / "user0" / "incidents.jsonl").read_text()
        + "\n".join(line("ui", "route-error", app="0.0.20", recovered=True) for _ in range(20)) + "\n")
    cands = T.rank(T.load([str(tmp_path / f"user{i}") for i in range(3)]))
    assert cands[0]["code"] == "crash" and cands[0]["installs"] == 3 and cands[0]["on_latest"]
    assert cands[1]["code"] == "route-error" and not cands[1]["on_latest"]
    md = T.markdown(cands, 5)
    assert "libreoffice/crash" in md and "likely cause" in md
    r = subprocess.run([sys.executable, str(TESTKIT / "incident_triage.py"), str(tmp_path), "--json"],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and json.loads(r.stdout)[0]["component"] in ("libreoffice", "ui")


# ---------------------------------------------------------------- the shared LibreOffice (lo_shared.py)
def test_shared_libreoffice_that_never_answers_is_recorded(log, tmp_path, monkeypatch):
    from meshpool_harness import lo_shared as SH
    monkeypatch.setattr(SH, "_connect", lambda d, timeout=5.0: None)
    monkeypatch.setattr(SH, "_start", lambda exe, d: None)
    monkeypatch.setattr(SH, "_wait_connect", lambda d, wait: None)
    monkeypatch.setattr(SH, "_kill", lambda d: None)
    d = tmp_path / "shared"
    d.mkdir()
    assert SH._send("/x/soffice", d, str(tmp_path), ["--convert-to", "pdf"], 5) is False
    assert (d / "broken").exists()
    assert rows(log)[0]["code"] == "shared-start" and rows(log)[0]["recovered"] is False


def test_shared_libreoffice_lost_once_reconnects_and_is_recorded(log, tmp_path, monkeypatch):
    from meshpool_harness import lo_shared as SH

    class Conn:
        def close(self):
            pass
    n = []

    def hand(conn, cwd, args, timeout):
        n.append(1)
        if len(n) == 1:
            raise ConnectionResetError("pipe closed")
    monkeypatch.setattr(SH, "_connect", lambda d, timeout=5.0: Conn())
    monkeypatch.setattr(SH, "_wait_connect", lambda d, wait: Conn())
    monkeypatch.setattr(SH, "_hand_over", hand)
    assert SH._send("/x/soffice", tmp_path, str(tmp_path), [], 5) is True
    (r,) = rows(log)
    assert (r["code"], r["recovered"], r["exc"]) == ("shared-lost", True, "ConnectionResetError")


def test_shared_libreoffice_turns_itself_off_after_failing_three_times(log, monkeypatch):
    from meshpool_harness import lo_shared as SH
    monkeypatch.delenv("MH_LO_SHARED", raising=False)
    monkeypatch.setattr(SH, "_OFF_SAID", [])
    assert not SH.tripped()
    for code in ("shared-start", "shared-stuck", "shared-lost"):
        IN.record("libreoffice", code)
    assert SH.tripped() and SH.tripped()
    assert [r["code"] for r in rows(log)].count("shared-off") == 1
    monkeypatch.setenv("MH_LO_SHARED", "1")
    assert not SH.tripped()


def test_support_report_carries_the_digest_only(log, monkeypatch):
    from meshpool_harness.ui import support_api as SP
    IN.record("mcp", "start", "github", msg="spawn npx ENOENT at /Users/sam/x", recovered=False)
    (g,) = SP.build("it broke")["incidents"]
    assert g["component"] == "mcp" and g["count"] == 1 and set(g) <= set(SP.INCIDENT_FIELDS)
    assert "/Users" not in json.dumps(g)
