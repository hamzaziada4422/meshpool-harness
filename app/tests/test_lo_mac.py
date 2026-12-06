"""LibreOffice on a real Mac, not only on the CI machine (0.0.23: "LibreOffice keeps failing" on a downloaded app).

What differs between the user's Mac and the CI runner that runs the same app, each simulated here so the tests also
run on Linux:
- The app's launcher (packaging/mac/launcher/main.c) sets PYTHONHOME and PYTHONPATH to meshpool's own Python; CI
  runs the app's python3 directly. LibreOffice and its own Python must not see them (office_runtime.soffice_env).
- A first start after an install is slow while macOS checks the new app: waited for, and tried once more.
- The kept LibreOffice whose link to its worker broke is replaced, not used for every later call.
- A LibreOffice the user has open must never take a job over: every run has a profile of its own (goal renders too).
- A browser download carries macOS's quarantine flag; the bundled LibreOffice.app has it taken off (mac_gate).
- A failed run says what happened in plain words, not an empty "could not convert x:" or a command line.
"""
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import lo_run as LR  # noqa: E402
from meshpool_harness import lo_session as LS  # noqa: E402
from meshpool_harness import office_runtime as OR  # noqa: E402

posix = pytest.mark.skipif(os.name == "nt", reason="fake programs are shell scripts")
pytestmark = [posix, pytest.mark.timeout(300)]


def _script(path: Path, body: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n" + textwrap.dedent(body))
    path.chmod(0o755)
    return path


def _launcher_env(monkeypatch, tmp_path):
    """What the Mac app's launcher hands every child: meshpool's own Python home and app folder (here, folders that
    do not exist, so any Python that trusts them fails the way LibreOffice's did)."""
    monkeypatch.setenv("PYTHONHOME", str(tmp_path / "Meshpool.app" / "Contents" / "Resources" / "python"))
    monkeypatch.setenv("PYTHONPATH", str(tmp_path / "Meshpool.app" / "Contents" / "Resources" / "app"))
    monkeypatch.setenv("DYLD_INSERT_LIBRARIES", "/usr/local/lib/libsomething.dylib")
    monkeypatch.delenv("PYTHONDONTWRITEBYTECODE", raising=False)


@pytest.fixture(autouse=True)
def clean_state():
    LS.close_all()
    LS._SESSIONS.clear()
    LS._PY.clear()
    getattr(LR, "_GATE", {}).clear()
    yield
    LS.close_all()
    LS._SESSIONS.clear()
    LS._PY.clear()
    getattr(LR, "_GATE", {}).clear()


# ---------------------------------------------------------------- a fake LibreOffice.app with its own Python
FAKE_WORKER = r'''
import json, os, sys
d = sys.argv[1]
n = len([f for f in os.listdir(d) if f.startswith("start-")]) + 1
open(os.path.join(d, "start-%d" % n), "w").close()
plan = json.load(open(os.path.join(d, "plan.json")))
if n in plan.get("not_ready", []):
    print(json.dumps({"ready": False, "error": "could not reach LibreOffice: no answer yet"}), flush=True)
    sys.exit(3)
print(json.dumps({"ready": True}), flush=True)
for line in sys.stdin:
    req = json.loads(line)
    if n in plan.get("broken", []):
        print(json.dumps({"id": req["id"], "ok": False, "error": "Binary URP bridge already disposed"}), flush=True)
        continue
    open(req["out"], "wb").write(b"%PDF-fake " + str(n).encode())
    print(json.dumps({"id": req["id"], "ok": True}), flush=True)
'''


@pytest.fixture
def mac_lo(tmp_path):
    """<tmp>/LibreOffice.app laid out as on a Mac: Contents/MacOS/soffice, Contents/Resources/python, Info.plist.
    Its Python, like the real one, does not work with another Python's PYTHONHOME or PYTHONPATH, and refuses to run
    without PYTHONDONTWRITEBYTECODE=1 (its folder is inside the signed app)."""
    state = tmp_path / "state"
    state.mkdir()
    (state / "plan.json").write_text("{}")
    app = tmp_path / "LibreOffice.app" / "Contents"
    (app / "Info.plist").parent.mkdir(parents=True)
    (app / "Info.plist").write_text("<plist/>")
    exe = _script(app / "MacOS" / "soffice", f"""\
        env > "{state}/soffice-env.txt"
        exec sleep 120
        """)
    worker = tmp_path / "fake_worker.py"
    worker.write_text(FAKE_WORKER)
    _script(app / "Resources" / "python", f"""\
        if [ -n "$PYTHONHOME" ] || [ -n "$PYTHONPATH" ] || [ -n "$DYLD_INSERT_LIBRARIES" ]; then
          echo "Fatal Python error: init_fs_encoding: failed to get the Python codec" >&2; exit 1
        fi
        [ "$PYTHONDONTWRITEBYTECODE" = "1" ] || {{ echo "would write bytecode into the app" >&2; exit 1; }}
        [ "$1" = "-c" ] && exit 0
        shift
        exec "{sys.executable}" "{worker}" "{state}" "$@"
        """)
    assert LS.real_office(str(exe))

    def plan(**kw):
        (state / "plan.json").write_text(json.dumps(kw))

    def starts():
        return len([f for f in state.iterdir() if f.name.startswith("start-")])
    return {"exe": str(exe), "state": state, "plan": plan, "starts": starts}


def test_the_kept_session_starts_under_the_mac_launchers_environment(mac_lo, tmp_path, monkeypatch):
    """0.0.23: the launcher's PYTHONHOME and PYTHONPATH reached LibreOffice's Python, which then loads meshpool's
    standard library, packages and sitecustomize instead of its own. The stand-in Python here fails with them, as a
    Python with another Python's home does; CI runs python3 without the launcher, so it never saw this."""
    _launcher_env(monkeypatch, tmp_path)
    src = tmp_path / "a.docx"
    src.write_bytes(b"doc")
    assert LS.lo_python(mac_lo["exe"]) is not None
    made = LS.convert(mac_lo["exe"], str(src), "pdf", str(tmp_path / "out"))
    assert made is not None and made.read_bytes().startswith(b"%PDF")
    env = (mac_lo["state"] / "soffice-env.txt").read_text()
    assert "PYTHONHOME=" not in env and "PYTHONPATH=" not in env and "DYLD_INSERT_LIBRARIES" not in env
    assert "PYTHONDONTWRITEBYTECODE=1" in env


def test_a_slow_first_start_is_tried_once_more(mac_lo, tmp_path):
    """macOS checks a newly installed app on its first start; LibreOffice did not answer in time, the session was
    given up for ten minutes and every conversion started a LibreOffice of its own."""
    mac_lo["plan"](not_ready=[1])
    src = tmp_path / "a.docx"
    src.write_bytes(b"doc")
    made = LS.convert(mac_lo["exe"], str(src), "pdf", str(tmp_path / "out"))
    assert made is not None and mac_lo["starts"]() == 2
    from meshpool_harness import office_runtime as OR
    assert OR._LOCAL[mac_lo["exe"]].uno_off_until == 0.0      # the kept LibreOffice was not given up


def test_a_session_whose_link_broke_is_replaced_at_once(mac_lo, tmp_path):
    """Both processes still ran but the worker had lost LibreOffice: every later job failed the same way. A broken
    link is now answered by one restart and the same job again, so the caller gets its file without a one-off run."""
    mac_lo["plan"](broken=[1])
    src = tmp_path / "a.docx"
    src.write_bytes(b"doc")
    made = LS.convert(mac_lo["exe"], str(src), "pdf", str(tmp_path / "o1"))
    assert made is not None and made.read_bytes().startswith(b"%PDF-fake") and mac_lo["starts"]() == 2
    again = LS.convert(mac_lo["exe"], str(src), "pdf", str(tmp_path / "o2"))      # the new session goes on serving
    assert again is not None and mac_lo["starts"]() == 2


def test_a_check_that_ran_out_of_time_is_not_remembered_as_no_python(tmp_path, monkeypatch):
    """LibreOffice's Python on its first start (macOS checks it) took longer than the check allowed; the answer
    "no Python" was then kept for the life of the app and the kept session never started."""
    root = tmp_path / "Meshpool.app" / "Contents" / "Resources" / "app"            # the bundled copy: no system Python
    monkeypatch.setattr(LS, "__file__", str(root / "meshpool_harness" / "office_runtime" / "session.py"))
    app = root / "vendor" / "libreoffice" / "LibreOffice.app" / "Contents"
    (app / "Info.plist").parent.mkdir(parents=True)
    (app / "Info.plist").write_text("<plist/>")
    exe = _script(app / "MacOS" / "soffice", "exit 0\n")
    mark = tmp_path / "checked-once"
    _script(app / "Resources" / "python", f"""\
        if [ ! -e "{mark}" ]; then touch "{mark}"; sleep 3; fi
        exit 0
        """)
    monkeypatch.setattr(LS, "PY_CHECK_S", 1.0)
    monkeypatch.setenv("MH_LO_PYTHON", "")
    assert LS.lo_python(str(exe)) is None                    # out of time: no answer yet
    assert LS.lo_python(str(exe)) == str(app / "Resources" / "python")       # asked again, not "no" for good


# ---------------------------------------------------------------- one-off runs
@pytest.fixture
def one_off(tmp_path, monkeypatch):
    """MH_SOFFICE pointing at a stand-in soffice (no kept session: it is not a LibreOffice install), every call
    converted (no cache). The stand-in refuses to work with the app's Python variables, as LibreOffice's Python
    components did."""
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_CONVERT_CACHE", "0")
    monkeypatch.delenv("MH_ALLOW_SYSTEM_SOFFICE", raising=False)
    log = tmp_path / "runs.log"

    def make(body: str) -> str:
        exe = _script(tmp_path / "bin" / "soffice", f"""\
            echo run >> "{log}"
            if [ -n "$PYTHONHOME" ] || [ -n "$PYTHONPATH" ]; then echo "python home of another app" >&2; exit 3; fi
            out=""; prev=""; prof=""
            for a in "$@"; do
              case "$a" in -env:UserInstallation=*) prof="$a";; esac
              [ "$prev" = "--outdir" ] && out="$a"
              prev="$a"; src="$a"
            done
            name=$(basename "$src"); stem="${{name%.*}}"
            """ + textwrap.dedent(body))
        monkeypatch.setenv("MH_SOFFICE", str(exe))
        return str(exe)
    make.runs = lambda: len(log.read_text().splitlines()) if log.exists() else 0
    return make


def test_a_one_off_conversion_runs_without_the_apps_python_variables(one_off, tmp_path, monkeypatch):
    from engines.forge.common import soffice_convert
    one_off('printf "%%PDF-1.4" > "$out/$stem.pdf"\n')
    _launcher_env(monkeypatch, tmp_path)
    src = tmp_path / "deck.pptx"
    src.write_bytes(b"deck")
    assert soffice_convert(str(src), "pdf", str(tmp_path / "out")).read_bytes() == b"%PDF-1.4"


def test_a_cold_first_run_that_runs_out_of_time_is_tried_once_more(one_off, tmp_path, monkeypatch):
    """The first LibreOffice start after an install is slow while macOS checks the app; the next one is quick."""
    from engines.forge.common import soffice_convert
    mark = tmp_path / "started-once"
    one_off(f"""\
        if [ ! -e "{mark}" ]; then touch "{mark}"; sleep 60; fi
        printf "%%PDF-1.4" > "$out/$stem.pdf"
        """)
    src = tmp_path / "deck.pptx"
    src.write_bytes(b"deck")
    assert soffice_convert(str(src), "pdf", str(tmp_path / "out"), timeout=2).exists()
    assert one_off.runs() == 2
    one_off("sleep 60\n")                          # now a LibreOffice that hangs every time
    # a hang after that: the runtime kills the tree, starts once more, and then gives up with the reason (it used
    # to give up at once once warm; the runtime's rule is one restart and one more try for every hang or crash)
    with pytest.raises(RuntimeError, match="did not finish within 1 s"):
        soffice_convert(str(src), "pdf", str(tmp_path / "out2"), timeout=1)
    assert one_off.runs() == 4


def test_a_goal_render_never_hands_its_job_to_the_users_libreoffice(one_off, tmp_path, monkeypatch):
    """Without a profile of its own the render went to the LibreOffice the user had open, which made nothing, and a
    good deck was reported as "did not render to any page"."""
    from meshpool_harness.agent import goal as G
    exe = one_off("""\
        [ -n "$prof" ] || exit 0          # the user's own LibreOffice takes the job over: nothing is made here
        head -c 400 /dev/zero | tr '\\0' x > "$out/$stem.pdf"
        """)
    monkeypatch.setattr(G, "_soffice", lambda: exe)
    deck = tmp_path / "deck.pptx"
    deck.write_bytes(b"deck")
    ok, why = G._renders(deck, 30)
    assert ok is True, why


def test_a_goal_render_whose_libreoffice_failed_says_so_and_does_not_blame_the_file(one_off, tmp_path, monkeypatch):
    from meshpool_harness.agent import goal as G
    exe = one_off('kill -9 $$\n')
    monkeypatch.setattr(G, "_soffice", lambda: exe)
    deck = tmp_path / "deck.pptx"
    deck.write_bytes(b"deck")
    ok, why = G._renders(deck, 30)
    assert ok is None and "stopped by the system" in why and "SIGKILL" in why


def test_a_goal_render_of_a_file_libreoffice_cannot_open_says_it_does_not_render(one_off, tmp_path, monkeypatch):
    """LibreOffice ended normally and wrote nothing: that is about the file (as before the move to office_runtime,
    where a zero exit code with no PDF was "did not render"), not "not checked"."""
    from meshpool_harness.agent import goal as G
    exe = one_off('echo "Error: source file could not be loaded" >&2; exit 0\n')
    monkeypatch.setattr(G, "_soffice", lambda: exe)
    deck = tmp_path / "deck.pptx"
    deck.write_bytes(b"deck")
    assert G._renders(deck, 30) == (False, "it did not render to any page")


def test_a_goal_render_goes_through_the_one_libreoffice(tmp_path, monkeypatch):
    from meshpool_harness import office_runtime as OR
    from meshpool_harness.agent import goal as G
    seen = []

    def convert(src, to, out_dir, **kw):
        seen.append((Path(src).name, to, kw.get("timeout")))
        out = Path(out_dir) / (Path(src).stem + ".pdf")
        out.write_bytes(b"%PDF" + b"x" * 400)
        return out
    monkeypatch.setattr(G, "_soffice", lambda: "/opt/lo/soffice")
    monkeypatch.setattr(OR, "convert", convert)
    deck = tmp_path / "deck.pptx"
    deck.write_bytes(b"deck")
    assert G._renders(deck, 30) == (True, "renders to pages") and seen == [("deck.pptx", "pdf", 30)]


def test_convert_document_says_what_happened_when_libreoffice_is_killed(one_off, tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as OM
    exe = one_off('kill -9 $$\n')
    monkeypatch.setattr(OM, "_soffice", lambda: exe)
    monkeypatch.setattr(OM, "_resolve", lambda p: Path(p))
    src = tmp_path / "a.docx"
    src.write_bytes(b"doc")
    msg, err = OM.convert_document(str(src), "pdf")
    assert err and "LibreOffice was stopped by the system (SIGKILL)" in msg and not msg.rstrip().endswith(":")


def test_office_guard_convert_names_the_reason(one_off, tmp_path):
    from meshpool_harness import office_guard as OG
    one_off('echo "Error: source file could not be loaded" >&2; exit 1\n')
    src = tmp_path / "Board.pptx"
    src.write_bytes(b"deck")
    dst, why = OG.convert(src, "pdf")
    assert dst is None and "exit code 1" in why and "source file could not be loaded" in why


def test_office_guard_convert_goes_through_the_one_libreoffice(tmp_path, monkeypatch):
    from meshpool_harness import office_guard as OG
    from meshpool_harness import office_runtime as OR
    seen = []

    def convert(src, to, out_dir, **kw):
        seen.append((Path(src).name, to))
        out = Path(out_dir) / (Path(src).stem + "." + to)
        out.write_bytes(b"%PDF")
        return out
    monkeypatch.setattr(OG, "_soffice", lambda: "/opt/lo/soffice")
    monkeypatch.setattr(OR, "convert", convert)
    src = tmp_path / "Board.pptx"
    src.write_bytes(b"deck")
    assert OG.convert(src, "pdf") == (tmp_path / "Board.pdf", "") and seen == [("Board.pptx", "pdf")]

    def hangs(*a, **k):
        raise OR.ConvertFailed("LibreOffice could not convert Board.pptx: LibreOffice did not finish within 5 s")
    monkeypatch.setattr(OR, "convert", hangs)
    assert OG.convert(src, "pdf", timeout=5) == (None, "converting Board.pptx took longer than 5 seconds")


def test_a_failed_recalculation_says_why_in_plain_words(one_off, tmp_path):
    from engines.sheets import qa as Q
    one_off('echo "Error: source file could not be loaded" >&2; exit 1\n')
    book = tmp_path / "model.xlsx"
    book.write_bytes(b"book")
    with pytest.raises(subprocess.CalledProcessError) as e:
        Q.recalc(str(book), str(tmp_path / "out"))
    assert "UserInstallation" not in str(e.value) and "source file could not be loaded" in str(e.value)


# ---------------------------------------------------------------- the quarantine flag of a download (macOS)
@pytest.fixture
def mac(tmp_path, monkeypatch):
    """sys.platform says darwin; /usr/bin/xattr is a stand-in that keeps the flag as marker files."""
    flags = tmp_path / "flags"
    flags.mkdir()
    calls = tmp_path / "xattr.log"
    xattr = _script(tmp_path / "xattr", f"""\
        echo "$@" >> "{calls}"
        key=$(printf %s "$3" | tr '/' '_')
        case "$1" in
          -p) [ -e "{flags}/$key" ] && echo 0081 && exit 0; exit 1;;
          -dr) [ -e "{flags}/no-clear" ] && exit 1; rm -f "{flags}/"*; exit 0;;
        esac
        exit 1
        """)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(LR, "XATTR", str(xattr))

    def flag(path):
        (flags / str(path).replace("/", "_")).write_text("")

    def log():
        return calls.read_text().splitlines() if calls.exists() else []
    return {"flag": flag, "flags": flags, "log": log}


def _bundled_mac_app(root: Path) -> tuple[Path, Path]:
    vendor = root / "Meshpool.app" / "Contents" / "Resources" / "app" / "vendor" / "libreoffice"
    exe = vendor / "LibreOffice.app" / "Contents" / "MacOS" / "soffice"
    _script(exe, "exit 0\n")
    return vendor, exe


def test_the_bundled_libreoffice_loses_the_quarantine_flag_of_a_download(mac, tmp_path, monkeypatch):
    vendor, exe = _bundled_mac_app(tmp_path)
    lo_app = exe.parents[2]
    mac["flag"](lo_app)
    mac["flag"](exe)
    monkeypatch.delenv("MH_SOFFICE", raising=False)
    monkeypatch.setattr(OR, "bundled_dir", lambda: vendor)
    assert OR.find_soffice() == str(exe)
    assert f"-dr com.apple.quarantine {lo_app}" in mac["log"]()          # LibreOffice.app only, not all of meshpool
    assert not list(mac["flags"].iterdir()) and LR.blocked_reason(str(exe)) == ""
    n = len(mac["log"]())
    OR.find_soffice()
    assert len(mac["log"]()) == n                                         # once per process


def test_a_flag_that_cannot_be_cleared_is_named_in_the_failure(mac, tmp_path):
    _, exe = _bundled_mac_app(tmp_path)
    mac["flag"](exe.parents[2])
    (mac["flags"] / "no-clear").write_text("")
    why = LR.mac_gate(str(exe))
    assert why == LR.BLOCKED and "Applications folder" in why
    assert LR.failure_reason(-9, "", str(exe)) == LR.BLOCKED
    assert "—" not in why and "Meshpool" not in why


def test_an_app_run_from_its_download_folder_is_told_to_move_to_applications(mac, tmp_path):
    root = tmp_path / "private" / "var" / "folders" / "x" / "AppTranslocation" / "1A2B" / "d"
    _, exe = _bundled_mac_app(root)
    mac["flag"](exe.parents[2])
    assert LR.mac_gate(str(exe)) == LR.TRANSLOCATED
    assert not any(line.startswith("-dr") for line in mac["log"]())       # a read-only copy: nothing to clear


def test_no_flag_no_change(mac, tmp_path):
    _, exe = _bundled_mac_app(tmp_path)
    assert LR.mac_gate(str(exe)) == ""
    assert not any(line.startswith("-dr") for line in mac["log"]())


def test_the_gate_does_nothing_off_a_mac(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(LR, "XATTR", str(tmp_path / "never-run"))
    assert LR.mac_gate(str(tmp_path / "soffice")) == ""


# ---------------------------------------------------------------- the environment itself
def test_soffice_env_keeps_the_users_and_drops_the_apps_python(monkeypatch):
    base = {"HOME": "/Users/ana", "PATH": "/usr/bin", "TMPDIR": "/var/folders/x/T/", "PYTHONHOME": "/x/python",
            "PYTHONPATH": "/x/app", "__PYVENV_LAUNCHER__": "/x/python3", "DYLD_LIBRARY_PATH": "/opt/lib",
            "DYLD_FALLBACK_LIBRARY_PATH": "/opt/lib", "LD_PRELOAD": "/x.so", "UserInstallation": "file:///x",
            "MESHPOOL_HOME": "/Users/ana/meshpool"}
    monkeypatch.setattr(sys, "platform", "darwin")
    env = LR.soffice_env(base)
    assert {k: env[k] for k in ("HOME", "PATH", "TMPDIR", "MESHPOOL_HOME")} == {k: base[k] for k in
                                                                               ("HOME", "PATH", "TMPDIR", "MESHPOOL_HOME")}
    assert not {"PYTHONHOME", "PYTHONPATH", "__PYVENV_LAUNCHER__", "DYLD_LIBRARY_PATH", "DYLD_FALLBACK_LIBRARY_PATH",
                "LD_PRELOAD", "UserInstallation"} & set(env)
    assert env["PYTHONDONTWRITEBYTECODE"] == "1" and env["LC_CTYPE"] == "UTF-8"     # a Finder start has no locale
    assert LR.soffice_env(dict(base, LANG="de_DE.UTF-8")).get("LC_CTYPE") is None    # a set locale is kept as it is


def test_every_libreoffice_start_in_the_app_uses_the_clean_environment():
    """A new place that starts soffice must go through lo_run (run_soffice, soffice_env) or the kept
    session: a bare subprocess call with the app's environment is what broke LibreOffice on a real Mac."""
    import re
    app = Path(__file__).resolve().parents[1]
    bad = []
    for f in list((app / "meshpool_harness").rglob("*.py")) + list((app / "engines").rglob("*.py")):
        if f.name in ("lo_run.py", "lo_session.py") or "office_runtime" in f.parts:
            continue                                     # the owner: tests/test_office_runtime.py covers it
        text = f.read_text(encoding="utf-8", errors="replace")
        for m in re.finditer(r"subprocess\.(?:run|Popen|call|check_output)\(([^)]{0,300})", text):
            call = m.group(1)
            if re.search(r"\b(?:exe|soffice)\b\s*,", call) and "--headless" in text[m.start():m.start() + 600] \
                    and "soffice_env" not in text[m.start():m.start() + 600]:
                bad.append(f"{f.relative_to(app)}:{text.count(chr(10), 0, m.start()) + 1}")
    assert not bad, bad
