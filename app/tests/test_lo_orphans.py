"""No LibreOffice outlives the meshpool process that started it (owner's Mac, Dec 2026: LibreOffice stayed in the Dock).

Every run is in a process group of its own, so a caller that died (SIGKILL from a timeout, SIGTERM from a job stopped
or the app quitting) left it running. Proven here with stand-ins (sleep, a fake soffice) so no LibreOffice is needed:
- a caller killed with SIGKILL: its guard process kills the run (lo_run.guard)
- a caller killed with SIGTERM: the run is ended first, and the signal still ends the caller (chained, never swallowed)
- the Excel kit's recalc.py killed by its caller's timeout: its soffice goes with it, and so does meshpool's launcher
- the startup sweep stops a meshpool LibreOffice nobody owns and spares one the user opened
One check runs the system's real LibreOffice when there is one."""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import tempfile
import textwrap
import time
import types
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
KIT = APP / "engines" / "office_kits" / "excel" / "third_party" / "xlsx"

pytestmark = pytest.mark.skipif(os.name != "posix", reason="process groups and the guard are POSIX only")


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    r = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True)
    return bool(r.stdout.strip()) and not r.stdout.strip().startswith("Z")


def _gone_within(pids, seconds: float = 10.0) -> list:
    """The pids still running after up to `seconds`; any left are killed here, so a failing test leaves nothing."""
    end = time.time() + seconds
    while time.time() < end and any(_alive(p) for p in pids):
        time.sleep(0.1)
    left = [p for p in pids if _alive(p)]
    for p in left:
        try:
            os.kill(p, signal.SIGKILL)
        except OSError:
            pass
    return left


def _wait_pids(f: Path, n: int = 1, seconds: float = 20.0) -> list:
    end = time.time() + seconds
    while time.time() < end:
        if f.exists():
            got = [int(x) for x in f.read_text().split()]
            if len(got) >= n:
                return got
        time.sleep(0.05)
    return [int(x) for x in f.read_text().split()] if f.exists() else []


def _commands() -> list[str]:
    """Every process as "pid command line", one string each. /proc where there is one: the ps of some Linux images cuts
    or reformats long command lines."""
    proc = Path("/proc")
    if proc.is_dir():
        out = []
        for d in proc.iterdir():
            if d.name.isdigit():
                try:
                    out.append(d.name + " " + (d / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace").strip())
                except OSError:
                    pass
        return out
    return subprocess.run(["ps", "-axwwo", "pid=", "-o", "command="], capture_output=True, text=True).stdout.splitlines()


def _guards(owner: int) -> list:
    """"pid command line" of each guard of this owner. (It was the command line alone, and the test that reads the pid
    failed whenever a guard took a moment to go: Python 3.11 on GitHub, 23 Dec 2026.)"""
    return [ln.strip() for ln in _commands() if "os.killpg(g" in ln and ln.endswith(f"launcher={owner}")]


def _stand_in(tmp_path: Path, name: str = "soffice") -> Path:
    """A program that writes its pid and then runs (as LibreOffice would) until it is killed."""
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    exe = b / name
    exe.write_text(f'#!/bin/sh\necho $$ >> "{tmp_path}/pids"\nexec sleep 300\n')
    exe.chmod(0o755)
    return exe


_SLOTS = tempfile.mkdtemp(prefix="lo-orphans-slots-")


def _env(**extra) -> dict:
    # MH_LO_SHARED_DIR and MH_LO_NEED_MB: run slots of their own and no wait for free memory (lo_run.gate), so other
    # tests' LibreOffice runs on this computer never make these wait
    env = {k: v for k, v in os.environ.items() if k not in ("MH_SOFFICE_NO_GUARD", "UserInstallation", "PYTHONPATH")}
    env.update(PYTHONPATH=str(APP), MH_LO_SHARED_DIR=_SLOTS, MH_LO_NEED_MB="0", **extra)
    return env


@pytest.fixture(autouse=True)
def _own_slots(monkeypatch):
    monkeypatch.setenv("MH_LO_SHARED_DIR", _SLOTS)
    monkeypatch.setenv("MH_LO_NEED_MB", "0")


def _caller(tmp_path: Path, body: str) -> subprocess.Popen:
    """A Python process that runs a LibreOffice stand-in through lo_run, as the app, an engine or the office server do.
    SIGINT and SIGHUP start at their default: a suite started by nohup or in the background passes them on ignored."""
    script = tmp_path / "caller.py"
    script.write_text(textwrap.dedent(f"""
        import signal, sys
        signal.signal(signal.SIGINT, signal.default_int_handler)
        signal.signal(signal.SIGHUP, signal.SIG_DFL)
        sys.path.insert(0, {str(APP)!r})
        from meshpool_harness import lo_run
        """) + textwrap.dedent(body))
    return subprocess.Popen([sys.executable, str(script)], env=_env(), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True)


def test_a_caller_killed_with_sigkill_takes_its_libreoffice_with_it(tmp_path):
    exe = _stand_in(tmp_path)
    p = _caller(tmp_path, f"lo_run._run_once([{str(exe)!r}], 120)\n")
    runs = _wait_pids(tmp_path / "pids")
    assert runs, p.stderr.read() if p.poll() is not None else "the stand-in never started"
    guards = [int(g.split()[0]) for g in _guards(p.pid)]
    assert guards and all(_alive(g) for g in guards), "no guard process for the caller"
    p.kill()                                          # SIGKILL: nothing in the caller runs any more
    p.wait(10)
    assert not _gone_within(runs), "LibreOffice outlived the process that started it (SIGKILL)"
    assert not _gone_within(guards, 5), "the guard stayed behind"


def test_a_caller_ended_by_sigterm_ends_its_libreoffice_and_still_exits_by_the_signal(tmp_path):
    exe = _stand_in(tmp_path)
    p = _caller(tmp_path, f"lo_run.install_signal_handlers()\nlo_run._run_once([{str(exe)!r}], 120)\n")
    runs = _wait_pids(tmp_path / "pids")
    assert runs
    p.send_signal(signal.SIGTERM)
    assert p.wait(10) == -signal.SIGTERM             # the signal took effect as it would have: not swallowed
    assert not _gone_within(runs, 5), "LibreOffice outlived a SIGTERM to its caller"


def test_sigterm_and_sighup_chain_to_the_handler_that_was_there(tmp_path):
    exe = _stand_in(tmp_path)
    mark = tmp_path / "theirs"
    p = _caller(tmp_path, f"""
        import signal, sys
        def theirs(sig, frame):
            open({str(mark)!r}, "a").write(str(sig) + " ")
            sys.exit(143)
        signal.signal(signal.SIGTERM, theirs)
        lo_run.install_signal_handlers()                # after theirs: theirs runs once the LibreOffice runs are gone
        lo_run.install_signal_handlers()                # twice is the same as once
        lo_run._run_once([{str(exe)!r}], 120)
        """)
    runs = _wait_pids(tmp_path / "pids")
    assert runs
    p.send_signal(signal.SIGTERM)
    assert p.wait(30) == 143                        # the handlers' clean-up, on a loaded machine
    assert mark.read_text().split() == [str(int(signal.SIGTERM))]
    assert not _gone_within(runs, 5)

    (tmp_path / "pids").unlink()
    p = _caller(tmp_path, f"lo_run._run_once([{str(exe)!r}], 120)\n")   # installed by the run itself (main thread)
    runs = _wait_pids(tmp_path / "pids")
    p.send_signal(signal.SIGHUP)
    assert p.wait(30) == -signal.SIGHUP
    assert not _gone_within(runs, 5)


def test_sigint_still_raises_keyboardinterrupt(tmp_path):
    exe = _stand_in(tmp_path)
    p = _caller(tmp_path, f"""
        try:
            lo_run._run_once([{str(exe)!r}], 120)
        except KeyboardInterrupt:
            print("interrupted")
        """)
    runs = _wait_pids(tmp_path / "pids")
    p.send_signal(signal.SIGINT)
    out, _ = p.communicate(timeout=10)
    assert "interrupted" in out
    assert not _gone_within(runs, 5)


_SLOW_START = """
        import subprocess, threading, time
        real = subprocess.Popen
        def slow(cmd, *a, **k):
            pr = real(cmd, *a, **k)
            if cmd[0] == {exe!r}:
                time.sleep(1.5)
            return pr
        subprocess.Popen = slow
"""
_STARTS = {
    # the first LibreOffice run of a process that never installed the handlers itself
    "the first run": "lo_run._run_once([{exe!r}], 120)",
    "a kit's own run": "lo_run.watched_run([{exe!r}], 120)",
    "handlers already there": "lo_run.install_signal_handlers()\n        lo_run._run_once([{exe!r}], 120)",
    "another thread": """lo_run.install_signal_handlers()
        threading.Thread(target=lo_run._run_once, args=([{exe!r}], 120), daemon=True).start()
        while True:
            time.sleep(0.1)""",
    "the kept session": """import tempfile
        tempfile.tempdir = {home!r}
        from meshpool_harness import lo_session
        lo_session.Session({exe!r}, sys.executable)._start_once(60)""",
    "the shared LibreOffice": """from meshpool_harness import lo_shared
        lo_shared._own({exe!r}, {home!r})""",
}


@pytest.mark.parametrize("start", list(_STARTS))
@pytest.mark.parametrize("sig", ["SIGHUP", "SIGTERM", "SIGINT"])
def test_a_signal_while_libreoffice_is_being_started_ends_it_too(tmp_path, sig, start):
    """Popen returns a moment after the program began to run. A signal in that moment ended the app and left the
    LibreOffice running; it was seen now and then on a busy computer, and here the moment is made a second long."""
    exe = _stand_in(tmp_path)
    home = tmp_path / "shared"
    home.mkdir()
    p = _caller(tmp_path, (_SLOW_START + "        " + _STARTS[start] + "\n").format(exe=str(exe), home=str(home)))
    runs = _wait_pids(tmp_path / "pids")
    assert runs, p.communicate(timeout=30)[1]
    p.send_signal(getattr(signal, sig))
    assert p.wait(30) == -getattr(signal, sig)
    assert not _gone_within(runs, 5)


def test_two_signals_during_one_start_both_take_effect_and_none_is_left_for_the_next(tmp_path):
    """Ctrl+C pressed twice: the second one must not wait and end the next conversion, minutes later."""
    exe = _stand_in(tmp_path)
    p = _caller(tmp_path, _SLOW_START.format(exe=str(exe)) + f"""
        try:
            lo_run._run_once([{str(exe)!r}], 120)
        except KeyboardInterrupt:
            print("interrupted", len(lo_run._LATE), len(lo_run._LIVE), len(lo_run._GROUPS))
        print(lo_run._run_once(["echo", "fine"], 30).stdout)
        """)
    runs = _wait_pids(tmp_path / "pids")
    assert runs
    p.send_signal(signal.SIGINT)
    time.sleep(0.3)
    p.send_signal(signal.SIGINT)
    out, err = p.communicate(timeout=30)
    assert out.split() == ["interrupted", "0", "0", "0", "fine"], err
    assert not _gone_within(runs, 5)


def test_the_signal_tests_do_not_depend_on_how_the_suite_was_started(tmp_path):
    """nohup and a shell's background job start the suite with SIGHUP and SIGINT ignored, and a program inherits that:
    the callers above then outlived the signals sent to them. A caller starts with both at their default."""
    old = {s: signal.signal(s, signal.SIG_IGN) for s in (signal.SIGINT, signal.SIGHUP)}
    try:
        p = _caller(tmp_path, """
            import signal
            print([signal.getsignal(s) == signal.SIG_IGN for s in (signal.SIGINT, signal.SIGHUP)])
            """)
    finally:
        for s, h in old.items():
            signal.signal(s, h)
    out, err = p.communicate(timeout=30)
    assert out.strip() == "[False, False]", err


def test_an_ignored_signal_stays_ignored(monkeypatch):
    from meshpool_harness import lo_run
    old = signal.getsignal(signal.SIGHUP)
    try:
        signal.signal(signal.SIGHUP, signal.SIG_IGN)     # nohup
        lo_run.install_signal_handlers()
        assert signal.getsignal(signal.SIGHUP) == signal.SIG_IGN
    finally:
        signal.signal(signal.SIGHUP, old)


def test_a_process_that_ends_normally_leaves_no_guard(tmp_path):
    p = _caller(tmp_path, "lo_run._run_once(['true'], 30)\nprint('ok')\n")
    out, err = p.communicate(timeout=30)
    assert "ok" in out, err
    end = time.time() + 5
    while time.time() < end and _guards(p.pid):
        time.sleep(0.1)
    assert not _guards(p.pid)


def test_one_guard_per_process_however_many_runs(tmp_path):
    exe = _stand_in(tmp_path)
    p = _caller(tmp_path, f"""
        import threading
        for _ in range(3):
            threading.Thread(target=lo_run._run_once, args=([{str(exe)!r}], 120), daemon=True).start()
        lo_run._run_once(['true'], 30)
        import time; time.sleep(300)
        """)
    runs = _wait_pids(tmp_path / "pids", 3)
    assert len(runs) == 3
    assert len(_guards(p.pid)) == 1
    p.kill()
    p.wait(10)
    assert not _gone_within(runs), "a run started from a thread outlived its process"


def test_watched_run_kills_the_whole_group_on_timeout(tmp_path):
    from meshpool_harness import lo_run
    exe = _stand_in(tmp_path)
    with pytest.raises(subprocess.TimeoutExpired):
        lo_run.watched_run(["sh", "-c", f"{exe} & wait"], timeout=1.5, capture_output=True)
    assert not _gone_within(_wait_pids(tmp_path / "pids"), 5)
    assert not lo_run._LIVE


# ---------------------------------------------------------------- the Excel kit's recalc.py
def _workbook(path: Path) -> None:
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    wb.active["A1"] = 2
    wb.active["A2"] = "=A1*2"
    wb.save(path)


def _recalc(tmp_path: Path, soffice_dir: Path, **env) -> subprocess.Popen:
    book = tmp_path / "book.xlsx"
    _workbook(book)
    e = _env()
    e.pop("PYTHONPATH")                                # as the kit runs: it finds meshpool from its own folder
    e.update(env)
    e["PATH"] = f"{soffice_dir}{os.pathsep}{e.get('PATH', '')}"
    return subprocess.Popen([sys.executable, "-u", str(KIT / "recalc.py"), str(book), "120"], cwd=str(KIT), env=e,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def test_the_kit_recalc_killed_by_its_callers_timeout_takes_its_libreoffice_with_it(tmp_path):
    exe = _stand_in(tmp_path)
    p = _recalc(tmp_path, exe.parent)
    runs = _wait_pids(tmp_path / "pids")
    assert runs, p.stderr.read() if p.poll() is not None else "the kit never started soffice"
    p.kill()                                          # what office_kits/tools.py's subprocess.run(timeout=...) does
    p.wait(10)
    assert not _gone_within(runs), "the kit's LibreOffice outlived recalc.py"


def test_the_kit_recalc_through_meshpools_launcher_leaves_nothing_when_killed(tmp_path):
    """Inside the app the kit's `soffice` is meshpool's launcher (soffice_cli.py), which runs LibreOffice in a group of
    its own: recalc.py killed, then the launcher (its group), then LibreOffice (the launcher's guard)."""
    fake = _stand_in(tmp_path, "real-soffice")
    launcher = tmp_path / "launcher"
    launcher.mkdir()
    (launcher / "soffice").write_text(f'#!/bin/sh\necho $$ >> "{tmp_path}/launchers"\n'
                                      f'exec "{sys.executable}" "{APP / "meshpool_harness" / "soffice_cli.py"}" "$@"\n')
    (launcher / "soffice").chmod(0o755)
    p = _recalc(tmp_path, launcher, MH_SOFFICE=str(fake), MESHPOOL_HOME=str(tmp_path / "home"), PYTHONPATH=str(APP),
                MH_LO_SHARED="0", MH_LO_RESIDENT="0", MH_LO_NEED_MB="0")   # the memory gate is not under test
    runs = _wait_pids(tmp_path / "pids")
    assert runs, p.stderr.read() if p.poll() is not None else "LibreOffice never started"
    launchers = _wait_pids(tmp_path / "launchers")
    p.kill()
    p.wait(10)
    assert not _gone_within(runs + launchers), "LibreOffice or its launcher outlived recalc.py"


# ---------------------------------------------------------------- the startup sweep
def test_meshpool_profiles_are_told_apart_from_the_users():
    from meshpool_harness import lo_run
    tmp = os.path.realpath(tempfile.gettempdir())
    ours = [f"file://{tmp}/meshpool-lo-abc/profile", f"{tmp}/meshpool-soffice-x", "file:///tmp/meshpool-lo-501/h/profile",
            "file:///private/var/folders/ab/cd1234/T/meshpool-lo-kit-q", "file:///tmp/mh_lo_x",
            f"file://{Path.home()}/.cache/meshpool/sandbox-office-profile/cmd-1"]
    theirs = ["", "$SYSUSERCONFIG/libreoffice/4", f"file://{Path.home()}/.config/libreoffice/4",
              "file:///Users/me/Library/Application%20Support/LibreOffice/4", "file:///tmp/lo_profile_x",
              "file:///tmp/work/meshpool-lo-notes", "file:///home/me/meshpool-lo-profile"]
    assert [u for u in ours if not lo_run.meshpool_profile(u)] == []
    assert [u for u in theirs if lo_run.meshpool_profile(u)] == []
    assert lo_run.meshpool_profile("file:///srv/x/shared/abc/profile", extra_roots=("/srv/x/shared",))


def test_an_orphan_adopted_by_a_subreaper_counts_as_parentless():
    from meshpool_harness import lo_shared as SH

    def proc(pid, ppid, cmd):
        p = types.SimpleNamespace(pid=pid, info={"pid": pid, "ppid": ppid, "name": "soffice.bin", "create_time": 1.0})
        p.cmdline, p.exe = (lambda: cmd.split()), (lambda: "/usr/lib/libreoffice/program/soffice.bin")
        return p
    mine = "soffice.bin -env:UserInstallation=file:///tmp/meshpool-lo-q/profile"
    procs = [proc(1, 50, mine), proc(2, 60, mine), proc(3, 50, "soffice.bin -env:UserInstallation=file:///home/u/p")]
    names = {50: "systemd", 60: "python3"}
    got = SH.orphans(procs, set(), 1000.0, "/tmp/none", (), lambda pid: True, names.get)
    assert [p.pid for p in got] == [1]


def _orphan(tmp_path: Path, profile_url: str) -> int:
    """A real process named soffice.bin, whose parent has exited (adopted by init or a subreaper), with this profile."""
    b = tmp_path / f"lo{len(list(tmp_path.glob('lo*')))}"
    b.mkdir()
    exe = b / "soffice.bin"
    shutil.copy(os.path.realpath(sys.executable), exe)          # a Python named soffice.bin: it takes any argument
    pidf = b / "pid"
    prof = f" -env:UserInstallation={profile_url}" if profile_url else ""
    subprocess.run(["sh", "-c", f'"{exe}" -c "import time; time.sleep(300)"{prof} </dev/null >/dev/null 2>&1 & '
                                f'echo $! > "{pidf}"'], check=True, timeout=10,
                   env={**os.environ, "PYTHONHOME": sys.base_prefix})
    pid = _wait_pids(pidf)[0]
    end = time.time() + 10
    while time.time() < end and not _alive(pid):
        time.sleep(0.05)
    return pid


def test_the_startup_sweep_stops_a_meshpool_orphan_and_spares_the_users_libreoffice(tmp_path):
    psutil = pytest.importorskip("psutil")
    from meshpool_harness import lo_shared as SH
    ours_dir = tempfile.mkdtemp(prefix="meshpool-lo-sweeptest-")
    try:
        ours = _orphan(tmp_path, Path(ours_dir).as_uri())
        users = _orphan(tmp_path, (tmp_path / "Library" / "LibreOffice" / "4").as_uri())
        bare = _orphan(tmp_path, "")                              # the user's own, started with no profile at all
        mine = {ours, users, bare}
        # only the processes this test started: other LibreOffice runs on this computer are never looked at
        procs = [p for p in psutil.process_iter(["pid", "ppid", "name", "create_time"]) if p.info["pid"] in mine]
        assert len(procs) == 3 and all(p.info["name"] == "soffice.bin" for p in procs)
        gone = SH.orphans(procs, set(), time.time() + SH.ORPHAN_AGE_S + 1, str(SH._root()), ("/nonexistent/",),
                          psutil.pid_exists, SH._name_of)
        assert [p.pid for p in gone] == [ours]
        SH._kill_pids([p.pid for p in gone])
        assert not _gone_within([ours], 5)
        assert _alive(users) and _alive(bare)                     # the user's LibreOffice is left alone
    finally:
        _gone_within(list(locals().get("mine", ())), 0)
        shutil.rmtree(ours_dir, ignore_errors=True)


# ---------------------------------------------------------------- the real LibreOffice
def _system_soffice() -> str | None:
    p = shutil.which("soffice")
    return os.path.realpath(p) if p else None


@pytest.mark.skipif(not _system_soffice(), reason="no LibreOffice on this computer")
def test_real_libreoffice_dies_with_a_caller_killed_by_sigkill(tmp_path):
    psutil = pytest.importorskip("psutil")
    prof = Path(tempfile.mkdtemp(prefix="meshpool-lo-orphtest-"))
    try:
        # a LibreOffice that keeps running (it listens on a pipe) until it is stopped, in the Mac-like one-off path
        cmd = [_system_soffice(), f"-env:UserInstallation={prof.as_uri()}", f"--accept=pipe,name=mhorph{os.getpid()};urp;"]
        script = tmp_path / "caller.py"
        script.write_text(f"import sys\nsys.path.insert(0, {str(APP)!r})\nfrom meshpool_harness import lo_run\n"
                          f"lo_run.run_soffice({cmd!r}, 300)\n")
        p = subprocess.Popen([sys.executable, str(script)], env=_env(MH_ALLOW_SYSTEM_SOFFICE="1", MH_LO_SHARED="0",
                                                                     MH_LO_RESIDENT="0"),
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        def ours():
            out = []
            for q in psutil.process_iter(["pid", "cmdline"]):
                if any(str(prof) in a for a in (q.info["cmdline"] or [])):
                    out.append(q.info["pid"])
            return out
        def bin_up():
            for x in ours():
                try:
                    if "soffice.bin" in " ".join(psutil.Process(x).cmdline()):
                        return True
                except psutil.Error:
                    continue
            return False
        end = time.time() + 60
        while time.time() < end and not bin_up():
            time.sleep(0.2)
        started = ours()
        assert started, "LibreOffice did not start"
        time.sleep(1.0)                                   # soffice.bin up and running, as in a real conversion
        started = ours()
        p.kill()
        p.wait(10)
        assert not _gone_within(started, 15), "the real LibreOffice outlived its caller"
        assert not _gone_within(ours(), 0)
    finally:
        if "p" in locals() and p.poll() is None:
            p.kill()
            p.wait(10)
        shutil.rmtree(prof, ignore_errors=True)
