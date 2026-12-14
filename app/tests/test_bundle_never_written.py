"""The app never writes into its own folder (audit 0.0.21, B1).

On a Mac the app folder is signed: one new file in it (a .pyc that the bundled Python wrote after an agent ran
`python3 -m http.server`) and `codesign --verify --deep --strict` fails, Gatekeeper refuses the app and macOS can drop
its privacy grants. So every Python started from the agent's shell keeps its bytecode in the user's cache
(PYTHONPYCACHEPREFIX), the app's python/bin is never first on that shell's PATH (a python3 program in the user's
cache starts the app's Python instead), and every launcher keeps PYTHONDONTWRITEBYTECODE=1 for the app's own helpers.
The codesign check itself runs on the Mac release build (.github/workflows/release.yml)."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from meshpool_harness import bundled
from meshpool_harness import config as C
from meshpool_harness.core import tools as T

REPO = Path(__file__).resolve().parents[2]
posix = pytest.mark.skipif(os.name == "nt" or not shutil.which("bash"), reason="a POSIX shell")


@pytest.fixture
def app(tmp_path, monkeypatch):
    """A packaged app whose own Python folder is <tmp>/bundle/python/bin, and a user cache in <tmp>/home."""
    home = tmp_path / "home"
    home.mkdir()
    own = tmp_path / "bundle" / "python" / "bin"
    own.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    monkeypatch.delenv("PYTHONPYCACHEPREFIX", raising=False)
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")              # what the launcher gives the app itself
    monkeypatch.setenv("MESHPOOL_PYTHON", sys.executable)
    monkeypatch.setenv("PATH", os.pathsep.join([str(own), str(Path(sys.executable).parent), "/usr/bin", "/bin"]))
    monkeypatch.setattr(C, "packaged", lambda: True)
    monkeypatch.setattr(C, "bundled_python_dirs", lambda: [str(own), str(Path(sys.executable).parent)])
    C._SHIM.clear()
    # the user cache as the app picks it on this machine: ~/Library/Caches/meshpool on a Mac, ~/.cache/meshpool on Linux
    return {"home": home, "own": own, "bundle": tmp_path / "bundle", "cache": C.cache_dir()}


def test_the_cache_folders_are_the_users_never_the_apps():
    assert C.pycache_dir({"HOME": "/Users/a"}, "darwin") == Path("/Users/a/Library/Caches/meshpool/pycache")
    assert C.pycache_dir({"HOME": "/home/a"}, "linux") == Path("/home/a/.cache/meshpool/pycache")
    assert C.pycache_dir({"HOME": "/home/a", "XDG_CACHE_HOME": "/c"}, "linux") == Path("/c/meshpool/pycache")
    win = C.pycache_dir({"LOCALAPPDATA": r"C:\Users\a\AppData\Local"}, "win32")
    assert str(win).replace("\\", "/").endswith("Users/a/AppData/Local/meshpool/cache/pycache")


@posix
def test_the_agents_shell_keeps_bytecode_in_the_users_cache(app):
    env = C.user_env()
    assert env["PYTHONPYCACHEPREFIX"] == str(app["cache"] / "pycache")
    assert "PYTHONDONTWRITEBYTECODE" not in env and "PYTHONHOME" not in env


@posix
def test_the_apps_python_folder_is_not_first_on_the_shells_path(app):
    path = C.user_env()["PATH"].split(os.pathsep)
    shim = app["cache"] / "bin"
    assert path[0] == str(shim)
    assert str(app["own"]) not in path and str(Path(sys.executable).parent) not in path
    text = (shim / "python3").read_text()
    assert f"exec '{C.bundled_python()}'" in text and "PIP_REQUIRE_VIRTUALENV=1" in text
    assert os.access(shim / "python3", os.X_OK) and os.access(shim / "python", os.X_OK)


@posix
def test_without_a_writable_cache_the_apps_python_comes_last(app, monkeypatch):
    monkeypatch.setattr(C, "python_shim_dir", lambda env=None: "")
    path = C.user_env()["PATH"].split(os.pathsep)
    assert path[0] == "/usr/bin" and path[-2:] == [str(app["own"]), str(Path(sys.executable).parent)]


@posix
def test_python3_from_the_shell_writes_no_bytecode_into_the_app(app, tmp_path):
    """The audit's repro: the agent runs Python that imports a module of the app's own (http.server there; a module
    in the fake app folder here). Nothing new appears in the app folder; the bytecode lands in the user's cache."""
    lib = app["bundle"] / "python" / "lib"
    lib.mkdir(parents=True)
    (lib / "appmod.py").write_text("X = 1\n")
    proj = tmp_path / "proj"
    proj.mkdir()
    ws = T.Workspace(str(proj), str(proj / ".run"))
    ws.engine_libs = False
    for cmd in (f"python3 -c \"import sys; sys.path.insert(0, '{lib}'); import appmod; print(sys.executable)\"",
                f"\"$MESHPOOL_PYTHON\" -c \"import sys; sys.path.insert(0, '{lib}'); import appmod\"",
                f"\"{sys.executable}\" -c \"import sys; sys.path.insert(0, '{lib}'); import appmod\""):
        out, code = ws._run(cmd, 60, "bash")
        assert code == 0, out
    assert not list(app["bundle"].rglob("*.pyc")) and not list(app["bundle"].rglob("__pycache__"))
    cached = app["cache"] / "pycache" / str(lib).lstrip("/")
    assert list(cached.glob("appmod.*.pyc"))


@posix
def test_pip_from_the_shells_python3_never_installs_into_the_app(app, tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    ws = T.Workspace(str(proj), str(proj / ".run"))
    ws.engine_libs = False
    out, _ = ws._run("python3 -c 'import os; print(\"req=\" + os.environ.get(\"PIP_REQUIRE_VIRTUALENV\", \"\"))'",
                     60, "bash")
    assert "req=1" in out, out


@posix
def test_the_login_shell_finds_the_apps_python_through_the_users_cache(app, tmp_path, monkeypatch):
    """bash -lc: the profile rebuilds PATH (macOS path_helper); python3 comes back through the program in the user's
    cache, not the app's python/bin."""
    (app["home"] / ".bash_profile").write_text("export PATH=/usr/bin:/bin\n")
    proj = tmp_path / "proj"
    proj.mkdir()
    out = T.Workspace(str(proj), str(proj / ".run")).exec_command("command -v python3; echo path=$PATH")
    shim = str(app["cache"] / "bin")
    assert f"{shim}/python3" in out, out
    first = out.split("path=", 1)[1].split(":", 1)[0]
    assert first != str(app["own"]) and first != str(Path(sys.executable).parent), out


def test_an_edit_drops_cached_bytecode_in_the_users_cache_too(tmp_path, monkeypatch):
    pre = tmp_path / "pycache"
    monkeypatch.setenv("PYTHONPYCACHEPREFIX", str(pre))
    src = tmp_path / "proj" / "m.py"
    src.parent.mkdir()
    src.write_text("X = 1\n")
    subprocess.run([sys.executable, "-c", "import m"], cwd=src.parent, check=True,
                   env={**os.environ, "PYTHONPATH": "", "PYTHONDONTWRITEBYTECODE": ""})
    where = pre / os.path.abspath(str(src.parent)).lstrip("\\/")
    if len(os.path.abspath(str(src.parent))) > 1 and os.path.abspath(str(src.parent))[1] == ":":
        where = pre / os.path.abspath(str(src.parent))[2:].lstrip("\\/")
    assert list(where.glob("m.*.pyc"))
    T.write_src(src, "X = 2\n")
    assert not list(where.glob("m.*.pyc"))


def test_the_apps_own_helpers_never_write_bytecode(monkeypatch):
    monkeypatch.setattr(bundled, "packaged", lambda: True)
    monkeypatch.delenv("PYTHONPYCACHEPREFIX", raising=False)
    monkeypatch.delenv("PYTHONDONTWRITEBYTECODE", raising=False)
    monkeypatch.setattr(sys, "dont_write_bytecode", False)
    bundled.keep_bytecode_out_of_the_app()
    assert os.environ["PYTHONDONTWRITEBYTECODE"] == "1" and sys.dont_write_bytecode is True


@pytest.mark.parametrize("rel, line", [
    ("packaging/mac/meshpool", "export PYTHONDONTWRITEBYTECODE=1"),
    ("packaging/linux/meshpool", "export PYTHONDONTWRITEBYTECODE=1"),
    ("packaging/win/meshpool.cmd", 'set "PYTHONDONTWRITEBYTECODE=1"'),
    ("packaging/mac/launcher/main.c", 'setenv("PYTHONDONTWRITEBYTECODE", "1", 1)'),
    ("packaging/win/launcher/main.go", '"PYTHONDONTWRITEBYTECODE=1"'),
])
def test_every_launcher_keeps_bytecode_out_of_the_app(rel, line):
    assert line in (REPO / rel).read_text(encoding="utf-8")


def test_the_mac_release_checks_the_signature_after_the_smoke_test():
    """After the smoke test has run the copied app (chats, tools, the CLI), its signature must still verify."""
    wf = (REPO / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert wf.count("bash packaging/mac/smoke_dmg.sh") >= 2           # every Mac build, and Apple silicon on its own CPU
    smoke = (REPO / "packaging" / "mac" / "smoke_dmg.sh").read_text(encoding="utf-8")
    assert smoke.index('codesign --verify --deep --strict "$T/Meshpool.app"') > smoke.index("cli_pty_smoke.py")


def test_the_mac_build_precompiles_the_python_standard_library_and_packages():
    repack = (REPO / "packaging" / "mac" / "repack.sh").read_text(encoding="utf-8")
    import re
    loop = re.search(r"for d in ([^;\n]*); do\n(?:[^\n]*\n){0,4}[^\n]*-m compileall", repack)
    assert loop and "python/lib/python3.12" in loop.group(1) and "app/meshpool_harness" in loop.group(1)
