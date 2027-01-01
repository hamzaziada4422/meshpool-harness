"""Regression tests for the staged code-update startup probe in updater.py."""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import signal
import tarfile
from pathlib import Path

import pytest

from meshpool_harness import updater as U


@pytest.fixture(autouse=True)
def _home(monkeypatch, tmp_path):
    home = tmp_path / "data"
    home.mkdir()
    monkeypatch.setenv("MESHPOOL_HOME", str(home))
    U._CACHE.clear()
    yield home
    U._CACHE.clear()


def _release(tmp_path, ver, files=None, name="src.tgz"):
    root = tmp_path / f"rel-{ver}-{name}" / f"meshpool-harness-{ver}"
    base = {
        "app/meshpool_harness/__init__.py": f'__version__ = "{ver}"\n',
        "app/engines/e.py": f"engine = {ver!r}\n",
    }
    base.update(files or {})
    for rel, text in base.items():
        if text is None:
            continue
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    tgz = tmp_path / name
    with tarfile.open(tgz, "w:gz") as t:
        t.add(root, arcname=root.name)
    return tgz


def _installed(tmp_path, ver="0.1.0", files=None):
    app = tmp_path / "inst" / "app"
    (app / "meshpool_harness").mkdir(parents=True)
    (app / "meshpool_harness" / "__init__.py").write_text(f'__version__ = "{ver}"\n', encoding="utf-8")
    (app / "engines").mkdir()
    (app / "engines" / "e.py").write_text(f"engine = {ver!r}\n", encoding="utf-8")
    for rel, text in (files or {}).items():
        p = app / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return app


def _wire(monkeypatch, app, tgz, ver="0.2.0", running="0.1.0", kind="cli"):
    monkeypatch.setattr(U, "APP", app)
    monkeypatch.setattr(U, "SRC", "")
    monkeypatch.setattr(U.MH, "__version__", running)
    monkeypatch.setattr(U, "kind", lambda: kind)
    rel = [{
        "tag_name": f"v{ver}",
        "html_url": "https://example.com/releases",
        "assets": [
            {"name": U.SRC_ASSET, "browser_download_url": "https://example.com/src"},
            {"name": U.SUMS, "browser_download_url": "https://example.com/sums"},
        ],
    }]
    monkeypatch.setattr(U, "_get", lambda *a, **k: io.BytesIO(json.dumps(rel).encode()))
    monkeypatch.setattr(U, "_sums", lambda v: {U.SRC_ASSET: U._sha256(tgz)})

    def download(url, dst):
        shutil.copy(tgz, dst)
        return dst

    monkeypatch.setattr(U, "_download", download)


def _version(app: Path) -> str:
    text = (app / "meshpool_harness" / "__init__.py").read_text(encoding="utf-8")
    return re.search(r'__version__\s*=\s*"([^"]+)"', text).group(1)


_MAIN_PY = "from meshpool_harness.cli import main\nimport sys\nsys.exit(main())\n"
_CLI_PY = (
    "import sys\n"
    "def main(argv=None):\n"
    "    args = sys.argv[1:] if argv is None else argv\n"
    "    return 0 if args == ['--version'] else 2\n"
)


def test_missing_or_broken_main_entry_is_refused(monkeypatch, tmp_path):
    app = _installed(tmp_path, files={
        "meshpool_harness/__main__.py": _MAIN_PY,
        "meshpool_harness/cli.py": _CLI_PY,
    })

    # Missing __main__.py must fail the probe even though cli.py works.
    missing_tgz = _release(tmp_path, "0.2.0", {
        "app/meshpool_harness/cli.py": _CLI_PY,
    }, name="missing-main.tgz")
    _wire(monkeypatch, app, missing_tgz)
    r = U.install()
    assert not r["ok"], r
    assert "could not start" in r["error"]
    assert not list(app.glob(".update-*"))
    assert _version(app) == "0.1.0"

    # Syntactically broken __main__.py must also be refused before swap.
    broken_tgz = _release(tmp_path, "0.2.0", {
        "app/meshpool_harness/__main__.py": "def broken(:\n",
        "app/meshpool_harness/cli.py": _CLI_PY,
    }, name="broken-main.tgz")
    _wire(monkeypatch, app, broken_tgz)
    r = U.install()
    assert not r["ok"], r
    assert "could not start" in r["error"]
    assert not list(app.glob(".update-*"))
    assert _version(app) == "0.1.0"

    # A release with a healthy __main__.py passes through the launcher entry point.
    good_tgz = _release(tmp_path, "0.2.0", {
        "app/meshpool_harness/__main__.py": _MAIN_PY,
        "app/meshpool_harness/cli.py": _CLI_PY,
    }, name="good-main.tgz")
    _wire(monkeypatch, app, good_tgz)
    staged = U.install()
    assert staged["ok"], staged
    r = U.apply_staged(staged)
    assert r["ok"], r
    assert _version(app) == "0.2.0"


def test_startup_timeout_keeps_installed_and_staged_copies(monkeypatch, tmp_path, capsys):
    app = _installed(tmp_path)
    gate = tmp_path / "slow.flag"
    gate.write_text("1", encoding="utf-8")
    tgz = _release(tmp_path, "0.2.0", {
        "app/meshpool_harness/__init__.py": (
            '__version__ = "0.2.0"\n'
            "import os, time\n"
            f"if os.path.exists({str(gate)!r}):\n"
            "    time.sleep(10)\n"
        ),
    }, name="slow.tgz")
    _wire(monkeypatch, app, tgz)
    monkeypatch.setattr(U, "START_CHECK_TIMEOUT", 0.5, raising=False)

    r = U.install()
    err = capsys.readouterr().err
    assert not r["ok"], r
    assert r.get("error") and "\u2014" not in r["error"]
    assert "nothing was changed" in r["error"].lower()
    assert "timed out" in err.lower()
    assert _version(app) == "0.1.0"
    stage, = app.glob(".update-*")
    assert not (stage / ".complete").exists()

    # Once the machine is no longer slow, prepare again without downloading the archive.
    gate.unlink()
    monkeypatch.setattr(U, "_download", lambda *a: pytest.fail("the verified archive should be reused"))
    staged = U.install()
    assert staged["ok"], staged
    r2 = U.apply_staged(staged)
    assert r2["ok"], r2
    assert _version(app) == "0.2.0"


def test_newer_requirement_package_error_is_allowed(monkeypatch, tmp_path):
    app = _installed(tmp_path, files={"requirements-cli.txt": "pandas>=2.0\n"})
    pip_calls = []
    monkeypatch.setattr(U, "_pip", lambda req: pip_calls.append(req) or (True, ""))

    # Raising pandas requirement and using a newer DataFrame attribute at import time must pass.
    tgz = _release(tmp_path, "0.2.0", {
        "packaging/requirements-cli.txt": "pandas>=99.0\n",
        "app/meshpool_harness/__init__.py": '__version__ = "0.2.0"\nimport pandas\n_ = pandas.DataFrame.future_map\n',
    }, name="newer-pandas.tgz")
    _wire(monkeypatch, app, tgz)
    staged = U.install()
    assert staged["ok"], staged
    r = U.apply_staged(staged)
    assert r["ok"], r
    assert _version(app) == "0.2.0"
    assert len(pip_calls) == 1

    # Importing a new missing package that the release names in its requirements must also pass.
    tgz2 = _release(tmp_path, "0.3.0", {
        "packaging/requirements-cli.txt": "pandas>=99.0\nnew-declared-dep>=1.0\n",
        "app/meshpool_harness/__init__.py": '__version__ = "0.3.0"\nimport new_declared_dep\n',
    }, name="new-declared.tgz")
    _wire(monkeypatch, app, tgz2, ver="0.3.0", running="0.2.0")
    staged2 = U.install()
    assert staged2["ok"], staged2
    r2 = U.apply_staged(staged2)
    assert r2["ok"], r2
    assert _version(app) == "0.3.0"


def test_undeclared_module_is_refused_even_when_requirements_change(monkeypatch, tmp_path):
    app = _installed(tmp_path, files={"requirements-cli.txt": "pandas>=2.0\n"})
    monkeypatch.setattr(U, "_pip", lambda req: (True, ""))

    # Changing pandas requirement must not exempt importing an undeclared module.
    tgz = _release(tmp_path, "0.2.0", {
        "packaging/requirements-cli.txt": "pandas>=99.0\n",
        "app/meshpool_harness/__init__.py": '__version__ = "0.2.0"\nimport wholly_undeclared_module\n',
    }, name="undeclared.tgz")
    _wire(monkeypatch, app, tgz)
    r = U.install()
    assert not r["ok"], r
    assert "could not start" in r["error"]
    assert not list(app.glob(".update-*"))
    assert _version(app) == "0.1.0"

    # An AttributeError on an already-satisfied requirement (pandas>=2.0) is still refused.
    tgz2 = _release(tmp_path, "0.2.0", {
        "packaging/requirements-cli.txt": "pandas>=2.0\nnew-declared-dep>=1.0\n",
        "app/meshpool_harness/__init__.py": '__version__ = "0.2.0"\nimport pandas\n_ = pandas.DataFrame.typo_attr\n',
    }, name="satisfied-attr.tgz")
    _wire(monkeypatch, app, tgz2)
    r2 = U.install()
    assert not r2["ok"], r2
    assert "could not start" in r2["error"]
    assert not list(app.glob(".update-*"))
    assert _version(app) == "0.1.0"


def test_unrelated_baseline_failure_does_not_clear_staged_error(monkeypatch, tmp_path):
    app = _installed(tmp_path, files={
        "meshpool_harness/__main__.py": _MAIN_PY,
        "meshpool_harness/cli.py": _CLI_PY,
        "meshpool_harness/ui/desktop.py": "import missing_desktop_only_lib\n",
    })

    # Staged SyntaxError in cli.py must not be cleared by installed ui/desktop.py ModuleNotFoundError.
    bad_cli = _release(tmp_path, "0.2.0", {
        "app/meshpool_harness/__main__.py": _MAIN_PY,
        "app/meshpool_harness/cli.py": "def broken(:\n",
        "app/meshpool_harness/ui/desktop.py": "import missing_desktop_only_lib\n",
    }, name="bad-cli.tgz")
    _wire(monkeypatch, app, bad_cli)
    r = U.install()
    assert not r["ok"], r
    assert "could not start" in r["error"]
    assert not list(app.glob(".update-*"))
    assert _version(app) == "0.1.0"

    # Different error kind in the same file (SyntaxError vs ModuleNotFoundError in ui/desktop.py) is refused.
    bad_desktop = _release(tmp_path, "0.2.0", {
        "app/meshpool_harness/__main__.py": _MAIN_PY,
        "app/meshpool_harness/cli.py": _CLI_PY,
        "app/meshpool_harness/ui/desktop.py": "def broken(:\n",
    }, name="bad-desktop.tgz")
    _wire(monkeypatch, app, bad_desktop)
    r = U.install()
    assert not r["ok"], r
    assert "could not start" in r["error"]
    assert not list(app.glob(".update-*"))
    assert _version(app) == "0.1.0"

    # Same error kind in a different file (ModuleNotFoundError in cli.py vs ui/desktop.py) is refused.
    bad_cli_import = _release(tmp_path, "0.2.0", {
        "app/meshpool_harness/__main__.py": _MAIN_PY,
        "app/meshpool_harness/cli.py": "import missing_cli_only_lib\n",
        "app/meshpool_harness/ui/desktop.py": "import missing_desktop_only_lib\n",
    }, name="bad-cli-import.tgz")
    _wire(monkeypatch, app, bad_cli_import)
    r = U.install()
    assert not r["ok"], r
    assert "could not start" in r["error"]
    assert not list(app.glob(".update-*"))
    assert _version(app) == "0.1.0"

    # Same error kind and same file (ModuleNotFoundError in ui/desktop.py) still allows the update.
    same_err = _release(tmp_path, "0.2.0", {
        "app/meshpool_harness/__main__.py": _MAIN_PY,
        "app/meshpool_harness/cli.py": _CLI_PY,
        "app/meshpool_harness/ui/desktop.py": "import missing_desktop_only_lib\n",
    }, name="same-err.tgz")
    _wire(monkeypatch, app, same_err)
    staged = U.install()
    assert staged["ok"], staged
    r = U.apply_staged(staged)
    assert r["ok"], r
    assert _version(app) == "0.2.0"


def test_probe_timeout_kills_descendant_holding_stdout(monkeypatch, tmp_path):
    app = _installed(tmp_path)
    pid_file = tmp_path / "grandchild.pid"
    tgz = _release(tmp_path, "0.2.0", {
        "app/meshpool_harness/__init__.py": (
            '__version__ = "0.2.0"\n'
            "import subprocess, sys\n"
            "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])\n"
            f"open({str(pid_file)!r}, 'w', encoding='utf-8').write(str(p.pid))\n"
        ),
    }, name="grandchild.tgz")
    _wire(monkeypatch, app, tgz)
    monkeypatch.setattr(U, "START_CHECK_TIMEOUT", 0.5, raising=False)

    child_pid = None
    try:
        r = U.install()
        assert not r["ok"] and r["timed_out"], r
        assert pid_file.is_file(), "staged import did not launch its child"
        child_pid = int(pid_file.read_text(encoding="utf-8").strip())
        assert U.wait_for_exit(child_pid, 2.0), f"descendant {child_pid} is still running after probe timeout"
    finally:
        if child_pid and not U.wait_for_exit(child_pid, 0):
            try:
                os.kill(child_pid, signal.SIGKILL)
            except OSError:
                pass


@pytest.mark.parametrize("marker, excused", [
    ('python_version < "3.0"', False), ("python_version<'3.0'", False), ('python_version >= "3.0"', True),
    ('sys_platform == "nowhere"', False), ('sys_platform != "nowhere"', True), ("", True),
    ('sys_platform == "nowhere" and python_version >= "3.0"', False), ('sys_platform != "nowhere" and python_version >= "3.0"', True),
    ('sys_platform == "nowhere" or python_version >= "3.0"', True), ('sys_platform == "nowhere" or python_version < "3.0"', False),
    ('platform_machine == "x"', True),                       # not one of the two we read: pip decides, as before
])
def test_a_package_this_python_does_not_get_excuses_nothing(tmp_path, marker, excused):
    """The update installs only what the marker lets through, so a missing package it skips stays missing."""
    req = tmp_path / "requirements-cli.txt"
    req.write_text("new-dep>=1.0" + (f"; {marker}" if marker else "") + "   # why\n", encoding="utf-8")
    info = {"kind": "ModuleNotFoundError", "blame": "new_dep"}
    assert bool(U._req_exempt(info, tmp_path, req)) is excused


@pytest.mark.parametrize("line, excused", [("pytest>=1.0", False), ("pytest", False), ("pytest>=9999", True)])
def test_a_package_that_is_there_and_new_enough_excuses_nothing(tmp_path, line, excused):
    """The update leaves such a package as it is, so a part the new version misses in it stays missing after the swap."""
    req = tmp_path / "requirements-cli.txt"
    req.write_text(line + "\n", encoding="utf-8")
    info = {"kind": "ModuleNotFoundError", "blame": "pytest"}
    assert bool(U._req_exempt(info, tmp_path, req)) is excused


@pytest.mark.parametrize("line, part, excused", [("Pillow>=9999", "PIL", True), ("PyYAML>=9999", "yaml", True),
                                                 ("opencv-python-headless>=9999", "cv2", True), ("Pillow>=9999", "yaml", False)])
def test_a_package_that_is_imported_under_another_name_is_known(monkeypatch, tmp_path, line, part, excused):
    """Pillow is imported as PIL. Before it is installed the computer cannot tell which package brings PIL."""
    import importlib.metadata as meta
    monkeypatch.setattr(meta, "packages_distributions", dict)
    req = tmp_path / "requirements-cli.txt"
    req.write_text(line + "\n", encoding="utf-8")
    info = {"kind": "ModuleNotFoundError", "blame": part}
    assert bool(U._req_exempt(info, tmp_path, req)) is excused
