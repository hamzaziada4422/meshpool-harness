"""The terminal installers install the latest release, checked against its SHA256SUMS.txt.

install.sh runs for real here against a fake release served on 127.0.0.1 (MESHPOOL_RELEASE_BASE), with no real
network: a fake venv python stands in for pip. install.ps1 cannot run here (no PowerShell), so it is checked by text.
"""
from __future__ import annotations

import hashlib
import http.server
import io
import os
import re
import shutil
import subprocess
import sys
import tarfile
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TAG = "v9.9.9"

needs_sh = pytest.mark.skipif(sys.platform == "win32" or not shutil.which("sh") or not shutil.which("curl"),
                              reason="install.sh is for macOS and Linux and needs curl")


def _src_archive() -> bytes:
    """A release source archive as release.yml makes it: git archive --prefix=meshpool-harness/."""
    files = {
        "meshpool-harness/app/meshpool_harness/__init__.py": '__version__ = "9.9.9"\n',
        "meshpool-harness/THIRD_PARTY_NOTICES.md": "notices\n",
        "meshpool-harness/packaging/requirements-cli.txt": "",
    }
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, text in files.items():
            data = text.encode()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def _release(root: Path, *, tamper: bool = False, latest_txt: bool = True) -> None:
    rel = root / "releases"
    tagdir = rel / "download" / TAG
    tagdir.mkdir(parents=True)
    archive = _src_archive()
    (tagdir / "Meshpool-src.tar.gz").write_bytes(archive)
    digest = hashlib.sha256(archive + (b"x" if tamper else b"")).hexdigest()
    (tagdir / "SHA256SUMS.txt").write_text(f"{'0' * 64}  Meshpool-Setup.exe\n{digest}  Meshpool-src.tar.gz\n")
    if latest_txt:
        (rel / "latest" / "download").mkdir(parents=True)
        (rel / "latest" / "download" / "latest.txt").write_text(TAG + "\n")


class _Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _redirect(self):
        # what github.com does for /releases/latest: a redirect to the latest release's page
        if self.path.rstrip("/") == "/releases/latest":
            self.send_response(302)
            self.send_header("Location", f"/releases/tag/{TAG}")
            self.end_headers()
            return True
        if self.path.startswith("/releases/tag/"):
            self.send_response(200)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return True
        return False

    def do_GET(self):
        if not self._redirect():
            super().do_GET()

    def do_HEAD(self):
        if not self._redirect():
            super().do_HEAD()


@pytest.fixture
def served(tmp_path):
    web = tmp_path / "web"
    web.mkdir()
    handler = lambda *a, **k: _Handler(*a, directory=str(web), **k)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield web, f"http://127.0.0.1:{srv.server_address[1]}/releases"
    finally:
        srv.shutdown()
        srv.server_close()


def _env(tmp_path: Path, **extra) -> dict:
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    env = {k: v for k, v in os.environ.items() if "proxy" not in k.lower() and not k.startswith("MESHPOOL")}
    env.update(HOME=str(home), MESHPOOL_DIR=str(tmp_path / "cli"), MESHPOOL_BIN=str(tmp_path / "bin"),
               MESHPOOL_NO_SETUP="1", MESHPOOL_INSTALL_TEST="1", NO_COLOR="1", SHELL="/bin/sh", PIP_NO_INDEX="1")
    env.update(extra)
    # A working venv already there: the installer reuses it, and its python fakes pip so nothing is downloaded.
    vbin = tmp_path / "cli" / "venv" / "bin"
    vbin.mkdir(parents=True, exist_ok=True)
    fake = vbin / "python"
    fake.write_text(f'#!/bin/sh\ncase "$*" in *"-m pip"*) exit 0 ;; esac\nexec "{sys.executable}" "$@"\n')
    fake.chmod(0o755)
    return env


def _install(env: dict) -> subprocess.CompletedProcess:
    return subprocess.run(["sh", str(ROOT / "install.sh")], env=env, capture_output=True, text=True, timeout=120,
                          stdin=subprocess.DEVNULL)


@needs_sh
def test_default_installs_the_latest_release_checked(tmp_path, served):
    web, base = served
    _release(web)
    r = _install(_env(tmp_path, MESHPOOL_RELEASE_BASE=base))
    out = r.stdout + r.stderr
    assert r.returncode == 0, out
    assert f"Downloading meshpool ({TAG})" in out and "Checksum matches" in out
    assert (tmp_path / "cli" / "app" / "meshpool_harness" / "__init__.py").read_text() == '__version__ = "9.9.9"\n'
    assert (tmp_path / "bin" / "meshpool").exists()


@needs_sh
def test_http_release_base_is_refused_without_the_test_flag(tmp_path, served):
    web, base = served
    _release(web)
    assert base.startswith("http://")
    r = _install(_env(tmp_path, MESHPOOL_RELEASE_BASE=base, MESHPOOL_INSTALL_TEST=""))
    assert r.returncode != 0 and "must start with https://" in r.stderr
    assert not (tmp_path / "bin" / "meshpool").exists()


def test_install_ps1_refuses_http_base_without_the_test_flag():
    ps = (ROOT / "install.ps1").read_text(encoding="utf-8")
    assert "MESHPOOL_INSTALL_TEST" in ps and "must start with https://" in ps


@needs_sh
def test_release_without_latest_txt_follows_the_latest_redirect(tmp_path, served):
    web, base = served
    _release(web, latest_txt=False)
    r = _install(_env(tmp_path, MESHPOOL_RELEASE_BASE=base))
    out = r.stdout + r.stderr
    assert r.returncode == 0, out
    assert f"Downloading meshpool ({TAG})" in out and "Checksum matches" in out


@needs_sh
def test_a_tampered_archive_is_refused(tmp_path, served):
    web, base = served
    _release(web, tamper=True)
    r = _install(_env(tmp_path, MESHPOOL_RELEASE_BASE=base))
    assert r.returncode != 0
    assert "does not match its checksum, so it was not installed" in r.stderr
    assert not (tmp_path / "cli" / "app").exists()
    assert not (tmp_path / "bin" / "meshpool").exists()


@needs_sh
def test_meshpool_ref_still_takes_the_branch_path(tmp_path):
    # a fake curl that records what it was asked for and fails, so nothing goes out
    fakebin = tmp_path / "fakebin"
    fakebin.mkdir()
    log = tmp_path / "curl.log"
    (fakebin / "curl").write_text(f'#!/bin/sh\necho "$*" >> "{log}"\nexit 22\n')
    (fakebin / "curl").chmod(0o755)
    env = _env(tmp_path, MESHPOOL_REF="main", MESHPOOL_RELEASE_BASE="http://127.0.0.1:9/releases")
    env["PATH"] = f"{fakebin}{os.pathsep}{env.get('PATH', '/usr/bin:/bin')}"
    r = _install(env)
    out = r.stdout + r.stderr
    assert r.returncode != 0
    assert "Downloading meshpool (main)" in out and "not checked against a checksum" in out
    calls = log.read_text()
    assert "https://codeload.github.com/hamzaziada4422/meshpool-harness/tar.gz/main" in calls
    assert "latest" not in calls and "SHA256SUMS" not in calls


def test_install_sh_parses():
    if not shutil.which("bash"):
        pytest.skip("needs bash")
    assert subprocess.run(["bash", "-n", str(ROOT / "install.sh")]).returncode == 0


def _ps_code(ps: str) -> str:
    """PowerShell source with comments dropped and every string emptied."""
    out, i, n = [], 0, len(ps)
    while i < n:
        c = ps[i]
        if c == "#":
            while i < n and ps[i] != "\n":
                i += 1
        elif c in "'\"":
            i += 1
            while i < n and ps[i] != c:
                i += 2 if (c == '"' and ps[i] == "`") else 1
            i += 1
            out.append(c + c)
        else:
            out.append(c)
            i += 1
    return "".join(out)


def test_install_ps1_installs_the_latest_release_checked():
    ps = (ROOT / "install.ps1").read_text(encoding="utf-8")
    assert '$Ref = $env:MESHPOOL_REF\n' in ps and '"main"' not in ps          # no branch by default
    assert "/latest/download/latest.txt" in ps and "BaseResponse" in ps         # latest.txt, else the redirect
    assert '"$Releases/download/$Tag"' in ps
    assert 'Confirm-Checksum "Meshpool-src.tar.gz"' in ps and "Confirm-Checksum $Name $Exe $Sums" in ps
    assert "codeload.github.com/$Repo/zip/$Ref" in ps                          # MESHPOOL_REF still works
    # the release archive unpacks only after the checksum matched
    tail = ps.split('Confirm-Checksum "Meshpool-src.tar.gz"', 1)[1]
    assert tail.index('"-xzf"') > 0
    # brackets balance outside strings and comments (a rough syntax check: PowerShell is not installed here)
    code = _ps_code(ps)
    for a, b in ("{}", "()", "[]"):
        assert code.count(a) == code.count(b), a + b


def test_release_publishes_latest_txt_in_the_checksums():
    yml = (ROOT / ".github" / "workflows" / "release.yml").read_text()
    assert 'echo "$TAG" > dist/latest.txt' in yml
    assert re.search(r"sha256sum [^\n]*Meshpool-src\.tar\.gz latest\.txt [^\n]*> SHA256SUMS\.txt", yml)
    assert re.search(r"gh release upload \"\$TAG\" [^\n]*dist/latest\.txt", yml)


def test_security_policy_and_signing_checklist():
    sec = (ROOT / "SECURITY.md").read_text(encoding="utf-8")
    assert "security@meshpool.ai" in sec and "Report a vulnerability" in sec
    assert "latest release" in sec and "Full access" in sec and "sandbox" in sec
    assert "container" not in sec.lower()
    # every signing secret the release build reads is in the checklist
    yml = (ROOT / ".github" / "workflows" / "release.yml").read_text()
    secrets = set(re.findall(r"secrets\.([A-Z0-9_]+)", yml))
    assert {"MAC_CERT_P12_BASE64", "APPLE_TEAM_ID", "AZURE_CERT_PROFILE", "AZURE_CLIENT_SECRET"} <= secrets
    rel = (ROOT / "docs" / "RELEASING.md").read_text(encoding="utf-8")
    checklist = rel.split("### Signing checklist", 1)[1]
    for name in secrets:
        assert f"`{name}`" in checklist, name
    for cmd in ("codesign --verify --deep --strict", "spctl -a -vv", "signtool verify /pa /v"):
        assert cmd in checklist
    owner = (ROOT / "OWNER_ACTIONS.md").read_text(encoding="utf-8")
    assert "security@meshpool.ai" in owner and "Private vulnerability reporting" in owner
