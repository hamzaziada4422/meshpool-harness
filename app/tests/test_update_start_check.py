"""Tests for desktop startup checks before accepting Mac or Windows updates, page readiness, and probe errors."""
from __future__ import annotations

import builtins
import contextlib
import hashlib
import io
import json
import os
import plistlib
import re
import shlex
import shutil
import socket
import subprocess
import sys
import tarfile
import threading
import time
from pathlib import Path

import pytest

from meshpool_harness import autoupdate as AU
from meshpool_harness import cli as CLI
from meshpool_harness import config as C
from meshpool_harness import updater as U
from meshpool_harness.ui import desktop as DT
from meshpool_harness.ui import server as S

APP_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _clean(monkeypatch, tmp_path):
    def _no_network(*a, **k):
        raise OSError("tests never reach the network")

    monkeypatch.setattr(U, "_get", _no_network)
    home = tmp_path / "data"
    home.mkdir()
    monkeypatch.setenv("MESHPOOL_HOME", str(home))
    monkeypatch.delenv("MESHPOOL_START_CHECK", raising=False)
    monkeypatch.delenv("MESHPOOL_AUTO_UPDATE", raising=False)
    monkeypatch.delenv("MESHPOOL_NO_UPDATE", raising=False)
    monkeypatch.setattr(U.MH, "__version__", "0.1.0")
    AU._ST.clear()
    AU._ST["state"] = "idle"
    AU._CFG.update(started=False, busy=lambda: False)
    AU._CFG.pop("loaded_for", None)
    U._CACHE.clear()

    class Busy(Exception):
        pass

    monkeypatch.setattr(U, "UpdateBusy", Busy, raising=False)
    monkeypatch.setattr(U, "install_lock", lambda: contextlib.nullcontext(), raising=False)
    monkeypatch.setattr(U, "discard_stage", lambda p: shutil.rmtree(str(p), ignore_errors=True), raising=False)
    yield home
    AU._ST.clear()
    AU._ST["state"] = "idle"
    AU._CFG.pop("loaded_for", None)
    U._CACHE.clear()


def _copy_real_app(dst: Path, version: str | None = None) -> None:
    dst.mkdir(parents=True)
    ign = shutil.ignore_patterns("__pycache__", "*.pyc")
    for d in ("meshpool_harness", "profiles", "defaults"):
        if (APP_DIR / d).is_dir():
            shutil.copytree(APP_DIR / d, dst / d, ignore=ign)
    (dst / "engines").mkdir()
    (dst / "engines" / "e.py").write_text(f"engine = {version or '0.1.0'!r}\n", encoding="utf-8")
    if version:
        init = dst / "meshpool_harness" / "__init__.py"
        text = init.read_text(encoding="utf-8")
        init.write_text(re.sub(r'__version__\s*=\s*"[^"]+"', f'__version__ = "{version}"', text, count=1),
                        encoding="utf-8")


def _real_release(tmp_path: Path, ver: str, mutate=None, name: str = "real.tar") -> Path:
    top = tmp_path / f"rel-real-{ver}-{name}" / f"meshpool-harness-{ver}"
    _copy_real_app(top / "app", ver)
    if mutate is not None:
        mutate(top / "app")
    arc = tmp_path / name
    with tarfile.open(arc, "w") as t:
        t.add(top, arcname=top.name)
    return arc


def _release(tmp_path: Path, ver: str, files=None, name: str = "src.tgz") -> Path:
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


def _installed(tmp_path: Path, ver: str = "0.1.0", files=None) -> Path:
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


def _wire_updater(monkeypatch, app: Path, tgz: Path, ver: str = "0.2.0", running: str = "0.1.0", kind: str = "win-app"):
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


class _Resp:
    def __init__(self, data, start):
        self.status = 206 if start else 200
        self._b = io.BytesIO(data[start:])

    def read(self, n=-1):
        return self._b.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _setup_mac_bundle(monkeypatch, tmp_path: Path, mutate=None, tag: str = "v0.2.0"):
    apps = tmp_path / "Applications"
    old = apps / "Meshpool.app"
    old.mkdir(parents=True)
    (old / "v").write_text("old", encoding="utf-8")
    payload = b"dmg bytes"
    sha = hashlib.sha256(payload).hexdigest()

    def release():
        return {
            "ok": True, "current": "0.1.0", "latest": tag.lstrip("v"), "tag": tag, "newer": True,
            "kind": "mac-app", "url": "https://example.com/r", "prerelease": False, "tags": [tag],
            "checked_at": time.time(), "pending_restart": False,
            "assets": [
                {"name": "Meshpool.dmg", "url": "https://example.com/d", "size": len(payload)},
                {"name": U.SUMS, "url": "https://example.com/s"},
            ],
        }

    def run(cmd):
        if cmd[:2] == ["hdiutil", "attach"]:
            mounted = Path(cmd[-2]) / "Meshpool.app"
            mounted.mkdir()
            (mounted / "v").write_text("new", encoding="utf-8")
            res_app = mounted / "Contents" / "Resources" / "app"
            _copy_real_app(res_app, tag.lstrip("v"))
            if mutate is not None:
                mutate(res_app)
            exe = mounted / "Contents" / "MacOS" / "Meshpool"
            exe.parent.mkdir(parents=True)
            drop = "" if sys.version_info >= (3, 11) else "shift\n"          # -P, which the app's own Python knows
            exe.write_text(f"#!/bin/bash\n{drop}exec {shlex.quote(sys.executable)} \"$@\"\n", encoding="utf-8")
            exe.chmod(0o755)
            (exe.parent.parent / "Info.plist").write_bytes(plistlib.dumps({"CFBundleExecutable": exe.name}))
        elif cmd[0] == "/usr/bin/ditto":
            shutil.copytree(cmd[1], cmd[2])
        elif cmd[:2] == ["hdiutil", "detach"]:
            shutil.rmtree(Path(cmd[2]) / "Meshpool.app")
        return subprocess.CompletedProcess(cmd, 0)

    launched = []
    monkeypatch.setattr(U, "kind", lambda: "mac-app")
    monkeypatch.setattr(U, "check", lambda force=False, timeout=None: release())
    monkeypatch.setattr(U, "_sums", lambda v: {"Meshpool.dmg": sha})
    monkeypatch.setattr(U, "_fresh_sums", lambda v: {"Meshpool.dmg": sha})
    monkeypatch.setattr(U, "_asset", lambda v: v["assets"][0])
    monkeypatch.setattr(AU, "mac_bundle", lambda: old)
    monkeypatch.setattr(AU, "read_manifest", lambda v, s: {"runtime_changed": True})
    monkeypatch.setattr(AU, "_open_range", lambda url, start: _Resp(payload, start))
    monkeypatch.setattr(AU, "_run", run)
    monkeypatch.setattr(AU, "verify_staged_mac", lambda staged, cur, v: None)
    monkeypatch.setattr(AU, "_launch_detached", launched.append)

    AU.pipeline(release(), download=True)
    return apps, old, launched


def _run_mac_helper(script_path: Path, tmp_path: Path):
    stubs = tmp_path / "stubs"
    stubs.mkdir(exist_ok=True)
    opened = tmp_path / "opened"
    for name, body in (("open", 'echo "$1" >> "$OPENED"'), ("pgrep", "exit 0"), ("true_cs", "exit 0")):
        p = stubs / name
        p.write_text(f"#!/bin/bash\n{body}\n", encoding="utf-8")
        p.chmod(0o755)
    text = script_path.read_text(encoding="utf-8")
    text = text.replace(f"PID={os.getpid()}", "PID=999999")
    text = text.replace("/usr/bin/codesign", str(stubs / "true_cs"))
    text = text.replace("/usr/bin/xattr", str(stubs / "true_cs"))
    script_path.write_text(text, encoding="utf-8")
    env = dict(os.environ, PATH=f"{stubs}:{os.environ['PATH']}", OPENED=str(opened))
    res = subprocess.run(["/bin/bash", str(script_path)], env=env, timeout=45, check=False)
    return res, opened


# ------------------------------------------------------------------ desktop.run(check=True)

def test_desktop_run_check_mode_requires_home_and_runs_isolated(monkeypatch, tmp_path):
    # Refuses to run in check mode without MESHPOOL_HOME set.
    default_home = tmp_path / "untouched-default"
    monkeypatch.setattr(C, "user_home_default", lambda: default_home)
    monkeypatch.delenv("MESHPOOL_HOME", raising=False)
    assert DT.run(check=True) != 0
    assert not default_home.exists()

    # With a temporary MESHPOOL_HOME, serves the startup page and app.js without starting anything else.
    check_home = tmp_path / "check-home"
    check_home.mkdir()
    monkeypatch.setenv("MESHPOOL_HOME", str(check_home))
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)

    forbidden = []
    for name in ("_native_window", "_window_process", "open_window", "_running_instance", "_wait_for_other",
                 "ensure_cli", "_crash_log", "_log_to_file", "_mac_environment"):
        monkeypatch.setattr(DT, name, lambda *a, _n=name, **k: forbidden.append(_n))

    from meshpool_harness import logfiles as LF
    from meshpool_harness.agent import mcp as M
    from meshpool_harness.core import meshpool_signin as MS
    from meshpool_harness.finder import index as FI
    from meshpool_harness.ui import agent_api as A

    monkeypatch.setattr(LF, "install_crash_handlers", lambda *a, **k: forbidden.append("crash_handlers"))
    for name in ("scheduler_loop", "resume_goals", "probe_mcp", "purge_due", "start_notice_watch", "recover_worktrees"):
        monkeypatch.setattr(A, name, lambda *a, _n=name, **k: forbidden.append(_n), raising=False)
    monkeypatch.setattr(M, "start_reaper", lambda *a, **k: forbidden.append("mcp_reaper"), raising=False)
    monkeypatch.setattr(M, "raise_file_limit", lambda *a, **k: forbidden.append("mcp_limit"), raising=False)
    monkeypatch.setattr(FI, "later", lambda *a, **k: forbidden.append("finder_index"), raising=False)
    monkeypatch.setattr(MS, "warm_up", lambda *a, **k: forbidden.append("signin"), raising=False)
    monkeypatch.setattr(AU, "mark_started", lambda *a, **k: forbidden.append("mark_started"))
    monkeypatch.setattr(AU, "start_background", lambda *a, **k: forbidden.append("autoupdate"))
    monkeypatch.setattr(S, "_start_office", lambda *a, **k: forbidden.append("office") or "")

    # Block pywebview imports to prove check mode passes without pywebview installed.
    real_import = builtins.__import__

    def _no_webview(name, *a, **k):
        if name == "webview" or name.startswith("webview."):
            raise ModuleNotFoundError("No module named 'webview'", name="webview")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", _no_webview)

    t0 = time.monotonic()
    assert DT.run(check=True) == 0
    assert time.monotonic() - t0 < 40
    assert forbidden == []

    # Also reachable via the environment variable through the real CLI entry point.
    monkeypatch.setenv("MESHPOOL_START_CHECK", "1")
    assert CLI.main(["app"]) == 0
    assert forbidden == []

    # Missing index.html or missing app.js fails the check.
    no_index = tmp_path / "ui-no-index"
    no_index.mkdir()
    (no_index / "app.js").write_text("console.log('ok');\n", encoding="utf-8")
    monkeypatch.setattr(S, "HERE", no_index)
    assert DT.run(check=True) != 0

    no_js = tmp_path / "ui-no-js"
    no_js.mkdir()
    (no_js / "index.html").write_text((APP_DIR / "meshpool_harness" / "ui" / "index.html").read_text(encoding="utf-8"),
                                      encoding="utf-8")
    monkeypatch.setattr(S, "HERE", no_js)
    assert DT.run(check=True) != 0


@pytest.mark.parametrize("gone", ["strings/en.json", "i18n.js", "shell.js", "vendor/purify.min.js"])
def test_a_version_without_one_file_its_page_loads_has_not_started(monkeypatch, tmp_path, gone):
    """The page and app.js came back whole, and the window stayed empty: app.js stops without the words or the helpers."""
    ui = tmp_path / "ui"
    shutil.copytree(APP_DIR / "meshpool_harness" / "ui", ui, ignore=shutil.ignore_patterns("__pycache__", "*.py"))
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("MESHPOOL_HOME", str(home))
    monkeypatch.setattr(S, "HERE", ui)
    assert S._page_ready() is True and DT.run(check=True) == 0
    (ui / gone).unlink()
    assert S._page_ready() is False and DT.run(check=True) != 0


# ------------------------------------------------------------------ Fault 1: Mac quit probe tests desktop startup

@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_mac_stage_check_catches_broken_desktop_run_and_accepts_healthy_bundle(monkeypatch, tmp_path):
    def break_desktop(app: Path) -> None:
        p = app / "meshpool_harness" / "ui" / "desktop.py"
        text = p.read_text(encoding="utf-8")
        assert "def run(" in text
        text = text.replace("def run(", "def _orig_run(", 1)
        text += "\ndef run(*a, **k):\n    raise RuntimeError('broken desktop startup')\n"
        p.write_text(text, encoding="utf-8")

    apps, old, launched = _setup_mac_bundle(monkeypatch, tmp_path, mutate=break_desktop)
    assert AU._ST["state"] == "failed"
    assert "could not start" in AU._ST["error"]
    AU.on_quit()
    assert not launched
    assert (old / "v").read_text(encoding="utf-8") == "old"
    assert not (apps / "Meshpool.app.previous").exists()
    assert not (apps / ".Meshpool-update-0.2.0").exists()
    assert not (AU.udir() / "result.json").exists()

    # A healthy bundle passes the check during staging and swaps in on quit.
    healthy_dir = tmp_path / "healthy"
    healthy_dir.mkdir()
    AU._ST.clear()
    AU._ST["state"] = "idle"
    AU._CFG.pop("loaded_for", None)
    apps2, old2, launched2 = _setup_mac_bundle(monkeypatch, healthy_dir)
    assert AU._ST["state"] == "ready"
    AU.on_quit()
    assert len(launched2) == 1
    res2, opened2 = _run_mac_helper(Path(launched2[0][-1]), healthy_dir)
    assert res2.returncode == 0
    assert not opened2.exists()
    assert (old2 / "v").read_text(encoding="utf-8") == "new"
    assert (apps2 / "Meshpool.app.previous").is_dir()


# ------------------------------------------------------------------ Fault 2: Windows code-only probe tests desktop.run

def test_windows_staged_update_refuses_broken_desktop_run_and_missing_page(monkeypatch, tmp_path):
    app = tmp_path / "win-inst" / "app"
    _copy_real_app(app, "0.1.0")
    (app.parent / "bin").mkdir(parents=True)
    (app.parent / "bin" / "meshpool.cmd").write_text("@echo off\n", encoding="utf-8")

    def break_desktop(new_app: Path) -> None:
        p = new_app / "meshpool_harness" / "ui" / "desktop.py"
        text = p.read_text(encoding="utf-8")
        text = text.replace("def run(", "def _orig_run(", 1)
        text += "\ndef run(*a, **k):\n    raise RuntimeError('regression in desktop run')\n"
        p.write_text(text, encoding="utf-8")

    bad_tgz = _real_release(tmp_path, "0.2.0", mutate=break_desktop, name="bad-desktop-run.tar")
    _wire_updater(monkeypatch, app, bad_tgz, ver="0.2.0", running="0.1.0", kind="win-app")
    r = U.install(auto=True)
    assert not r["ok"], r
    assert "could not start" in r["error"]
    assert not list(app.glob(".update-*"))
    assert _version(app) == "0.1.0"

    # Missing ui/index.html is also caught before replacing installed code.
    def drop_index(new_app: Path) -> None:
        (new_app / "meshpool_harness" / "ui" / "index.html").unlink()

    no_page_tgz = _real_release(tmp_path, "0.2.0", mutate=drop_index, name="no-index.tar")
    _wire_updater(monkeypatch, app, no_page_tgz, ver="0.2.0", running="0.1.0", kind="win-app")
    r2 = U.install(auto=True)
    assert not r2["ok"], r2
    assert "could not start" in r2["error"]
    assert not list(app.glob(".update-*"))
    assert _version(app) == "0.1.0"

    # A healthy copy passes and upgrades.
    good_tgz = _real_release(tmp_path, "0.2.0", name="good-win.tar")
    _wire_updater(monkeypatch, app, good_tgz, ver="0.2.0", running="0.1.0", kind="win-app")
    staged3 = U.install(auto=True)
    assert staged3["ok"] and staged3["action"] == "staged", staged3
    r3 = U.apply_staged(staged3)
    assert r3["ok"], r3
    assert _version(app) == "0.2.0"


# ------------------------------------------------------------------ Fault 3: mark_started waits for readable startup page

def test_desktop_server_does_not_mark_started_without_index_html(monkeypatch, tmp_path):
    from meshpool_harness import harnesses as HR
    from meshpool_harness.agent import mcp as M
    from meshpool_harness.ui import agent_api as A

    apps = tmp_path / "Applications"
    bundle = apps / "Meshpool.app"
    bak = apps / "Meshpool.app.previous"
    bundle.mkdir(parents=True)
    bak.mkdir(parents=True)
    monkeypatch.setattr(AU, "mac_bundle", lambda: bundle)

    broken_ui = tmp_path / "broken-ui"
    broken_ui.mkdir()
    (broken_ui / "app.js").write_text("console.log('ok');\n", encoding="utf-8")
    monkeypatch.setattr(S, "HERE", broken_ui)

    for name in ("purge_due", "scheduler_loop", "probe_mcp", "recover_worktrees", "close_all", "resume_goals"):
        monkeypatch.setattr(A, name, lambda *a, **k: None, raising=False)
    monkeypatch.setattr(A, "start_notice_watch", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(S, "_start_office", lambda: "")
    monkeypatch.setattr(S, "_watchdog", lambda *a: None)
    monkeypatch.setattr(S, "ON_QUIT", [])
    monkeypatch.setattr(S, "HTTPD", [None])
    monkeypatch.setattr(S, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(HR, "reap_stale_login", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(M, "start_reaper", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(M, "raise_file_limit", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(AU, "start_background", lambda *a, **k: None, raising=False)

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

    ready = threading.Event()
    t = threading.Thread(
        target=lambda: S.serve(port, open_browser=False, desktop=True, on_ready=lambda p: ready.set()),
        daemon=True,
    )
    t.start()
    try:
        assert ready.wait(20)
        assert not AU.started_path().exists()
        assert bak.is_dir()
    finally:
        if S.HTTPD[0] is not None:
            S.HTTPD[0].shutdown()
        t.join(10)


# ------------------------------------------------------------------ Fault 4: _same_error distinguishes unrelated imports

_MAIN_PY = "from meshpool_harness.cli import main\nimport sys\nsys.exit(main())\n"
_CLI_PY = (
    "import sys\n"
    "def main(argv=None):\n"
    "    args = sys.argv[1:] if argv is None else argv\n"
    "    return 0 if args == ['--version'] else 2\n"
)


def test_unrelated_import_error_in_same_file_is_refused(monkeypatch, tmp_path):
    app = _installed(tmp_path, files={
        "meshpool_harness/__main__.py": _MAIN_PY,
        "meshpool_harness/cli.py": _CLI_PY,
        "meshpool_harness/ui/desktop.py": "import missing_optional_desktop_lib\n",
    })

    # Staged ui/desktop.py hits a missing Meshpool module instead of the installed optional lib.
    broken_meshpool = _release(tmp_path, "0.2.0", {
        "app/meshpool_harness/__main__.py": _MAIN_PY,
        "app/meshpool_harness/cli.py": _CLI_PY,
        "app/meshpool_harness/ui/desktop.py": "import meshpool_harness.missing_internal_mod\n",
    }, name="broken-meshpool-import.tgz")
    _wire_updater(monkeypatch, app, broken_meshpool, kind="cli")
    r = U.install()
    assert not r["ok"], r
    assert "could not start" in r["error"]
    assert not list(app.glob(".update-*"))
    assert _version(app) == "0.1.0"

    # A different missing third-party import in the same file is also refused.
    other_missing = _release(tmp_path, "0.2.0", {
        "app/meshpool_harness/__main__.py": _MAIN_PY,
        "app/meshpool_harness/cli.py": _CLI_PY,
        "app/meshpool_harness/ui/desktop.py": "import other_missing_desktop_lib\n",
    }, name="other-missing-import.tgz")
    _wire_updater(monkeypatch, app, other_missing, kind="cli")
    r2 = U.install()
    assert not r2["ok"], r2
    assert "could not start" in r2["error"]
    assert not list(app.glob(".update-*"))
    assert _version(app) == "0.1.0"
