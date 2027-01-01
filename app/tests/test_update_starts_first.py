"""A code-only update must start cleanly in a separate process before it replaces the installed copy.

No network: releases are local tarballs and the check runs with an empty temporary data folder.
"""
from __future__ import annotations

import io
import json
import re
import shutil
import tarfile
import time
from pathlib import Path

import pytest

from meshpool_harness import updater as U

APP_DIR = Path(__file__).resolve().parents[1]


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
    base = {"app/meshpool_harness/__init__.py": f'__version__ = "{ver}"\n',
            "app/engines/e.py": f"engine = {ver!r}\n"}
    base.update(files or {})
    for rel, text in base.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    tgz = tmp_path / name
    with tarfile.open(tgz, "w:gz") as t:
        t.add(root, arcname=root.name)
    return tgz


def _installed(tmp_path, ver="0.1.0"):
    app = tmp_path / "inst" / "app"
    (app / "meshpool_harness").mkdir(parents=True)
    (app / "meshpool_harness" / "__init__.py").write_text(f'__version__ = "{ver}"\n', encoding="utf-8")
    (app / "engines").mkdir()
    (app / "engines" / "e.py").write_text(f"engine = {ver!r}\n", encoding="utf-8")
    return app


def _copy_real_app(dst: Path, version: str | None = None) -> None:
    dst.mkdir(parents=True)
    ign = shutil.ignore_patterns("__pycache__", "*.pyc", "vendor")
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


def _real_release(tmp_path, ver, mutate=None, name="real.tar"):
    top = tmp_path / f"rel-real-{ver}-{name}" / f"meshpool-harness-{ver}"
    _copy_real_app(top / "app", ver)
    if mutate is not None:
        mutate(top / "app")
    tgz = tmp_path / name
    with tarfile.open(tgz, "w") as t:
        t.add(top, arcname=top.name)
    return tgz


def _wire(monkeypatch, app, tgz, ver="0.2.0", running="0.1.0", kind="cli"):
    monkeypatch.setattr(U, "APP", app)
    monkeypatch.setattr(U, "SRC", "")
    monkeypatch.setattr(U.MH, "__version__", running)
    monkeypatch.setattr(U, "kind", lambda: kind)
    rel = [{"tag_name": f"v{ver}", "html_url": "https://example.com/releases",
            "assets": [{"name": U.SRC_ASSET, "browser_download_url": "https://example.com/src"},
                       {"name": U.SUMS, "browser_download_url": "https://example.com/sums"}]}]
    monkeypatch.setattr(U, "_get", lambda *a, **k: io.BytesIO(json.dumps(rel).encode()))
    monkeypatch.setattr(U, "_sums", lambda v: {U.SRC_ASSET: U._sha256(tgz)})

    def download(url, dst):
        shutil.copy(tgz, dst)
        return dst
    monkeypatch.setattr(U, "_download", download)


def _version(app: Path) -> str:
    text = (app / "meshpool_harness" / "__init__.py").read_text(encoding="utf-8")
    return re.search(r'__version__\s*=\s*"([^"]+)"', text).group(1)


def test_broken_package_is_refused_and_running_version_stays(monkeypatch, tmp_path):
    app = _installed(tmp_path)
    tgz = _release(tmp_path, "0.2.0", {
        "app/meshpool_harness/__init__.py": '__version__ = "0.2.0"\nimport nonexistent_module_for_test\n',
    })
    _wire(monkeypatch, app, tgz)
    r = U.install()
    assert not r["ok"], r
    assert r.get("error") and "—" not in r["error"]
    assert "nothing was changed" in r["error"].lower()
    assert _version(app) == "0.1.0"
    assert (app / "engines" / "e.py").read_text(encoding="utf-8") == "engine = '0.1.0'\n"
    assert sorted(p.name for p in app.iterdir()) == ["engines", "meshpool_harness"]


def test_real_app_passes_and_broken_entry_module_is_refused(monkeypatch, tmp_path):
    app = tmp_path / "real-inst" / "app"
    _copy_real_app(app, "0.1.0")

    # A broken main entry module in the staged copy is caught before the swap.
    def break_server(new_app: Path) -> None:
        (new_app / "meshpool_harness" / "ui" / "server.py").write_text("def broken(:\n", encoding="utf-8")

    bad_tgz = _real_release(tmp_path, "0.2.0", mutate=break_server, name="bad-server.tgz")
    _wire(monkeypatch, app, bad_tgz, ver="0.2.0", running="0.1.0")
    r = U.install()
    assert not r["ok"], r
    assert "could not start" in r["error"]
    assert not list(app.glob(".update-*"))
    assert _version(app) == "0.1.0"

    # A deleted cli entry module is also caught because the installed copy has it.
    def drop_cli(new_app: Path) -> None:
        (new_app / "meshpool_harness" / "cli.py").unlink()

    drop_tgz = _real_release(tmp_path, "0.2.0", mutate=drop_cli, name="drop-cli.tgz")
    _wire(monkeypatch, app, drop_tgz, ver="0.2.0", running="0.1.0")
    r = U.install()
    assert not r["ok"], r
    assert "could not start" in r["error"]
    assert not list(app.glob(".update-*"))
    assert _version(app) == "0.1.0"

    # A healthy copy of the real app passes the start-up check and swaps in.
    good_tgz = _real_release(tmp_path, "0.2.0", name="good.tgz")
    _wire(monkeypatch, app, good_tgz, ver="0.2.0", running="0.1.0")
    staged = U.install()
    assert staged["ok"], staged
    r = U.apply_staged(staged)
    assert r["ok"] and r["action"] == "restart", r
    assert _version(app) == "0.2.0"


def test_startup_check_uses_empty_temp_data_folder(monkeypatch, tmp_path, _home):
    app = _installed(tmp_path)
    (_home / "existing.txt").write_text("keep", encoding="utf-8")
    record = tmp_path / "probe.json"
    probe_init = (
        '__version__ = "0.2.0"\n'
        "import json, os\n"
        f"open({str(record)!r}, 'w', encoding='utf-8').write(json.dumps({{\n"
        "    'home': os.environ.get('MESHPOOL_HOME', ''),\n"
        "    'entries': os.listdir(os.environ['MESHPOOL_HOME']) if os.environ.get('MESHPOOL_HOME') else None,\n"
        "    'config': os.environ.get('MESHPOOL_CONFIG'),\n"
        "    'no_update': os.environ.get('MESHPOOL_NO_UPDATE'),\n"
        "    'proxy_auto': os.environ.get('MESHPOOL_PROXY_AUTODETECT'),\n"
        "}))\n"
    )
    tgz = _release(tmp_path, "0.2.0", {"app/meshpool_harness/__init__.py": probe_init})
    _wire(monkeypatch, app, tgz)
    staged = U.install()
    assert staged["ok"], staged
    assert record.is_file(), "the staged code was never started during preparation"
    info = json.loads(record.read_text(encoding="utf-8"))
    assert info["home"] and Path(info["home"]).resolve() != _home.resolve()
    assert info["entries"] == []
    assert info["config"] is None
    assert info["no_update"] == "1"
    assert info["proxy_auto"] == "0"
    assert not Path(info["home"]).exists()
    assert (_home / "existing.txt").read_text(encoding="utf-8") == "keep"
    r = U.apply_staged(staged)
    assert r["ok"], r


def test_missing_interpreter_does_not_block_and_logs(monkeypatch, tmp_path, capsys):
    app = _installed(tmp_path)
    tgz = _release(tmp_path, "0.2.0", {
        "app/meshpool_harness/__init__.py": '__version__ = "0.2.0"\nraise RuntimeError("would fail if run")\n',
    })
    _wire(monkeypatch, app, tgz)
    monkeypatch.setattr(U.sys, "executable", str(tmp_path / "no-such-python"))
    staged = U.install()
    assert staged["ok"], staged
    r = U.apply_staged(staged)
    err = capsys.readouterr().err
    assert r["ok"], r
    assert _version(app) == "0.2.0"
    assert "start-up check" in err.lower()


def test_timeout_does_not_block_and_logs(monkeypatch, tmp_path, capsys):
    app = _installed(tmp_path)
    tgz = _release(tmp_path, "0.2.0", {
        "app/meshpool_harness/__init__.py": '__version__ = "0.2.0"\nimport time; time.sleep(10)\n',
    })
    _wire(monkeypatch, app, tgz)
    monkeypatch.setattr(U, "START_CHECK_TIMEOUT", 0.5, raising=False)
    t0 = time.monotonic()
    r = U.install()
    took = time.monotonic() - t0
    err = capsys.readouterr().err
    assert not r["ok"] and r["timed_out"], r
    assert took < 5, f"took {took:.1f}s instead of timing out"
    assert _version(app) == "0.1.0"
    stage, = app.glob(".update-*")
    assert not (stage / ".complete").exists()
    assert "timed out" in err.lower() or "start-up check" in err.lower()


def _staged(tmp_path, init: str) -> Path:
    stage = tmp_path / ".update-x"
    (stage / "meshpool_harness").mkdir(parents=True)
    (stage / "meshpool_harness" / "__init__.py").write_text(init, encoding="utf-8")
    return stage


def test_a_package_the_update_brings_is_no_reason_to_refuse_it(monkeypatch, tmp_path):
    """Its packages are installed after the swap: before it, new code that imports one cannot start yet."""
    monkeypatch.setattr(U, "APP", _installed(tmp_path))
    stage = _staged(tmp_path, "import a_package_new_in_this_release\n")
    assert U._check_stage(stage, packages=True) is True
    assert U._check_stage(stage, packages=False) is False
    (stage / "meshpool_harness" / "__init__.py").write_text("from meshpool_harness.gone import x\n", encoding="utf-8")
    assert U._check_stage(stage, packages=True) is False                  # one of its own files is missing


def test_a_computer_on_which_the_installed_version_fails_the_check_still_updates(monkeypatch, tmp_path):
    app = _installed(tmp_path)
    (app / "meshpool_harness" / "__init__.py").write_text("import a_library_this_computer_lacks\n", encoding="utf-8")
    monkeypatch.setattr(U, "APP", app)
    assert U._check_stage(_staged(tmp_path, "import a_library_this_computer_lacks\n")) is True
