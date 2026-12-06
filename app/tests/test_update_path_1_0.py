"""The update path from the 0.x beta line to 1.0.0, checked before 1.0 ships (plan P4).

A 0.1.x copy must be offered 1.0.0 and nothing it should not take (a 1.0 release candidate, a draft, a release still
uploading, the old 2.x line); 1.0.0 must never be offered back to 0.x; the update manifest made by the release workflow
must survive the SHA256SUMS.txt check; the in-place code update must land 1.0.0 on disk from a checked archive; the
Mac swap must accept a signed 1.0.0 of the same team and refuse the rest; the Windows helper must keep a signed copy
on signed installers from the same publisher. No network: releases are JSON, assets are local bytes."""
import contextlib
import hashlib
import io
import json
import plistlib
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

from meshpool_harness import autoupdate as AU
from meshpool_harness import updater as U

REPO = Path(__file__).resolve().parents[2]
MAKE_MANIFEST = REPO / "packaging" / "updater" / "make_manifest.py"


@pytest.fixture(autouse=True)
def _clean(monkeypatch, tmp_path):
    def _no_network(*a, **k):
        raise OSError("tests never reach the network")
    monkeypatch.setattr(U, "_get", _no_network)
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "data"))
    U._CACHE.clear()
    yield
    U._CACHE.clear()


def rel(tag, pre=False, draft=False, sums=True, published="2027-03-01T00:00:00Z"):
    assets = [{"name": "Meshpool-src.tar.gz", "browser_download_url": "src", "size": 1},
              {"name": "Meshpool-Setup.exe", "browser_download_url": "exe", "size": 1}]
    if sums:
        assets.append({"name": "SHA256SUMS.txt", "browser_download_url": "sums", "size": 1})
    return {"tag_name": tag, "prerelease": pre, "draft": draft, "assets": assets, "html_url": f"https://x/{tag}",
            "published_at": published, "body": f"notes {tag}"}


BETA_FIRST = "2026-11-01T00:00:00Z"
RELEASES = [
    rel("v2.6.0", published="2025-01-01T00:00:00Z"),           # the old line, before the 0.x renumbering
    rel("v0.0.28", published=BETA_FIRST),
    rel("v0.1.9", published="2027-01-10T00:00:00Z"),
    rel("v0.1.10", published="2027-02-01T00:00:00Z"),
    rel("v1.0.0-rc.1", pre=True, published="2027-02-20T00:00:00Z"),
    rel("v1.0.0", published="2027-03-01T00:00:00Z"),
    rel("v1.0.1", draft=True),                                   # a draft: never offered
    rel("v1.1.0", sums=False),                                   # still uploading: no SHA256SUMS.txt yet
]


# ------------------------------------------------------------------------------------- which release is offered
@pytest.mark.parametrize("cur", ["0.0.28", "0.1.9", "0.1.10", "0.9.99"])
def test_every_beta_copy_is_offered_1_0_0(cur):
    assert U._pick(RELEASES, cur)["tag_name"] == "v1.0.0"


def test_version_order_across_the_line():
    order = ["0.0.28", "0.1.9", "0.1.10", "0.9.99", "1.0.0rc1", "1.0.0-rc.2", "1.0.0", "1.0.1", "1.10.0"]
    keys = [U._key(v) for v in order]
    assert keys == sorted(keys) and len(set(keys)) == len(keys)


def test_a_release_candidate_copy_moves_to_the_final_1_0_0():
    assert U._pick(RELEASES, "1.0.0rc1")["tag_name"] == "v1.0.0"
    assert U._pick([r for r in RELEASES if r["tag_name"] != "v1.0.0"], "0.1.10") is None   # rc is not for stable


def test_1_0_0_is_never_offered_a_beta_or_the_old_line():
    assert U._pick(RELEASES, "1.0.0") is None
    later = RELEASES + [rel("v2.0.0", published="2028-01-01T00:00:00Z")]
    assert U._pick(later, "1.0.0")["tag_name"] == "v2.0.0"            # a real 2.0 published after the renumbering


def test_check_reports_1_0_0_to_a_beta_copy(monkeypatch):
    monkeypatch.setattr(U, "_get", lambda *a, **k: io.BytesIO(json.dumps(RELEASES).encode()))
    monkeypatch.setattr(U.MH, "__version__", "0.1.10")
    monkeypatch.setattr(U, "installed_version", lambda: "0.1.10")
    v = U.check(force=True)
    assert v["ok"] and v["newer"] and v["tag"] == "v1.0.0" and v["latest"] == "1.0.0" and not v["prerelease"]
    assert "v1.0.0-rc.1" not in v["tags"] and "v1.1.0" not in v["tags"] and "v2.6.0" not in v["tags"]
    monkeypatch.setattr(U.MH, "__version__", "1.0.0")
    monkeypatch.setattr(U, "installed_version", lambda: "1.0.0")
    v = U.check(force=True)
    assert v["ok"] and not v["newer"] and v["tag"] == "v1.0.0"


# ------------------------------------------------------------------------------------- manifest and SHA256SUMS
def _make_manifest(tmp_path, version, runtime_text, previous=None):
    rt = tmp_path / f"rt-{version}" / "requirements-pinned.txt"
    rt.parent.mkdir(parents=True)
    rt.write_text(runtime_text)
    out = tmp_path / f"manifest-{version}.json"
    cmd = [sys.executable, str(MAKE_MANIFEST), "--version", version, "--runtime-file", str(rt), "-o", str(out)]
    if previous:
        cmd += ["--previous", str(previous)]
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    return out


def _sums_text(files: dict) -> str:
    return "".join(f"{hashlib.sha256(b).hexdigest()}  {n}\n" for n, b in files.items())


def test_manifest_from_the_release_script_passes_the_checksum_check(tmp_path, monkeypatch):
    m0 = _make_manifest(tmp_path, "0.1.10", "pkg==1\n")
    same = _make_manifest(tmp_path, "1.0.0", "pkg==1\n", previous=m0)
    moved = _make_manifest(tmp_path, "1.0.0b", "pkg==2\n", previous=m0)
    first = _make_manifest(tmp_path, "1.0.0c", "pkg==1\n")
    assert json.loads(same.read_text())["runtime_changed"] is False      # code only: the in-place update
    assert json.loads(moved.read_text())["runtime_changed"] is True      # bundled packages changed: the installer
    assert json.loads(first.read_text())["runtime_changed"] is True      # no previous manifest: the installer
    raw = same.read_bytes()
    text = _sums_text({"Meshpool-Setup.exe": b"exe", AU.MANIFEST: raw})
    v = {"assets": [{"name": U.SUMS, "url": "sums"}, {"name": AU.MANIFEST, "url": "manifest"}]}
    monkeypatch.setattr(U, "_get", lambda url, timeout=20: io.BytesIO(text.encode() if url == "sums" else raw))
    parsed = U._sums(v)
    assert parsed[AU.MANIFEST] == hashlib.sha256(raw).hexdigest()
    m = AU.read_manifest(v, parsed)
    assert m["version"] == "1.0.0" and not AU.runtime_changed(m)
    with pytest.raises(AU.UpdateError):                                  # swapped after the sums were written
        monkeypatch.setattr(U, "_get", lambda url, timeout=20: io.BytesIO(
            text.encode() if url == "sums" else raw.replace(b"false", b"true ")))
        AU.read_manifest(v, U._sums(v))


def test_sums_lines_in_both_shasum_formats_are_read(monkeypatch):
    good = hashlib.sha256(b"x").hexdigest()
    text = f"{good}  Meshpool.dmg\n{good} *Meshpool-Setup.exe\nnot a line\n{'z' * 64}  bad\n"
    monkeypatch.setattr(U, "_get", lambda *a, **k: io.BytesIO(text.encode()))
    got = U._sums({"assets": [{"name": U.SUMS, "url": "s"}]})
    assert got == {"Meshpool.dmg": good, "Meshpool-Setup.exe": good}


# ------------------------------------------------------------------------------------- the in-place code update
def _installed(tmp_path, ver):
    app = tmp_path / "inst" / "app"
    (app / "meshpool_harness").mkdir(parents=True)
    (app / "meshpool_harness" / "__init__.py").write_text(f'__version__ = "{ver}"\n')
    (app / "engines").mkdir()
    (app / "engines" / "old.py").write_text("old")
    (app / "vendor").mkdir()
    (app / "vendor" / "kept.txt").write_text("kept")
    return app


def _source(tmp_path, ver):
    root = tmp_path / "rel" / "Meshpool-src"
    for relp, text in {"app/meshpool_harness/__init__.py": f'__version__ = "{ver}"\n',
                       "app/engines/new.py": "new"}.items():
        (root / relp).parent.mkdir(parents=True, exist_ok=True)
        (root / relp).write_text(text)
    tgz = tmp_path / "Meshpool-src.tar.gz"
    with tarfile.open(tgz, "w:gz") as t:
        t.add(root, arcname=root.name)
    return tgz


def _serve(monkeypatch, app, tgz, ver, sums_for=None):
    data = tgz.read_bytes()
    text = _sums_text({U.SRC_ASSET: sums_for if sums_for is not None else data})
    monkeypatch.setattr(U, "APP", app)
    monkeypatch.setattr(U, "SRC", "")
    monkeypatch.setattr(U, "install_lock", lambda: contextlib.nullcontext(), raising=False)
    monkeypatch.setattr(U, "check", lambda force=False: {
        "ok": True, "newer": True, "kind": "cli", "current": "0.1.10", "latest": ver, "tag": f"v{ver}", "url": "u",
        "assets": [{"name": U.SRC_ASSET, "url": "src"}, {"name": U.SUMS, "url": "sums"}]})
    monkeypatch.setattr(U, "_get", lambda url, timeout=20: io.BytesIO(text.encode()))
    monkeypatch.setattr(U, "_download", lambda url, dst: shutil.copy(tgz, dst) and dst)


def _install_now():
    r = U.install()
    if not (r.get("ok") and r.get("action") == "staged"):
        return r
    return U.apply_staged(r)


def test_code_update_lands_1_0_0_from_a_checked_archive(monkeypatch, tmp_path):
    app = _installed(tmp_path, "0.1.10")
    tgz = _source(tmp_path, "1.0.0")
    _serve(monkeypatch, app, tgz, "1.0.0")
    r = _install_now()
    assert r.get("ok"), r
    assert '"1.0.0"' in (app / "meshpool_harness" / "__init__.py").read_text()
    assert (app / "engines" / "new.py").read_text() == "new" and not (app / "engines" / "old.py").exists()
    assert (app / "vendor" / "kept.txt").read_text() == "kept"
    monkeypatch.setattr(U, "APP", app)
    assert U.installed_version() == "1.0.0"
    assert not list(app.parent.glob(".meshpool-stage*")) and not (app.parent / U.JOURNAL).exists()


def test_a_1_0_0_archive_that_does_not_match_its_sums_changes_nothing(monkeypatch, tmp_path):
    app = _installed(tmp_path, "0.1.10")
    tgz = _source(tmp_path, "1.0.0")
    _serve(monkeypatch, app, tgz, "1.0.0", sums_for=b"something else")
    r = _install_now()
    assert not r["ok"] and "checksum" in r["error"]
    assert '"0.1.10"' in (app / "meshpool_harness" / "__init__.py").read_text()


def test_an_archive_whose_version_is_not_the_tag_is_refused(monkeypatch, tmp_path):
    app = _installed(tmp_path, "0.1.10")
    tgz = _source(tmp_path, "0.1.11")                                   # published under v1.0.0 by mistake
    _serve(monkeypatch, app, tgz, "1.0.0")
    r = _install_now()
    assert not r["ok"] and "version" in r["error"].lower()
    assert '"0.1.10"' in (app / "meshpool_harness" / "__init__.py").read_text()


# ------------------------------------------------------------------------------------- the signed Mac swap
def _app(root: Path, version, bundle_id="ai.meshpool.desktop"):
    (root / "Contents" / "MacOS").mkdir(parents=True)
    (root / "Contents" / "MacOS" / "Meshpool").write_text("x")
    (root / "Contents" / "Info.plist").write_bytes(plistlib.dumps(
        {"CFBundleIdentifier": bundle_id, "CFBundleShortVersionString": version, "CFBundleExecutable": "Meshpool"}))
    return root


def _signed(team_cur="TEAM123456", team_new="TEAM123456", gk_cur=0, gk_new=0, verify=0):
    def run(cmd, timeout=900):
        exe, target = Path(cmd[0]).name, cmd[-1]
        new = "NEWAPP" in target
        if exe == "codesign" and "--verify" in cmd:
            return subprocess.CompletedProcess(cmd, verify, "", "")
        if exe == "codesign":
            return subprocess.CompletedProcess(cmd, 0, "", f"TeamIdentifier={team_new if new else team_cur}\n")
        if exe == "spctl":
            return subprocess.CompletedProcess(cmd, gk_new if new else gk_cur, "", "")
        return subprocess.CompletedProcess(cmd, 0, "", "")
    return run


def test_signed_mac_1_0_0_over_a_signed_beta(monkeypatch, tmp_path):
    monkeypatch.setattr(U.MH, "__version__", "0.1.10")
    cur = _app(tmp_path / "Meshpool.app", "0.1.10")
    new = _app(tmp_path / "NEWAPP" / "Meshpool.app", "1.0.0")
    v = {"tag": "v1.0.0"}
    monkeypatch.setattr(AU, "_run", _signed())
    AU.verify_staged_mac(new, cur, v)                                     # notarized, same team: accepted
    monkeypatch.setattr(AU, "_run", _signed(team_new="OTHER99999"))
    with pytest.raises(AU.UpdateError, match="different developer"):
        AU.verify_staged_mac(new, cur, v)
    monkeypatch.setattr(AU, "_run", _signed(gk_new=3))
    with pytest.raises(AU.UpdateError, match="Gatekeeper"):
        AU.verify_staged_mac(new, cur, v)
    monkeypatch.setattr(AU, "_run", _signed(verify=1))
    with pytest.raises(AU.UpdateError, match="signature"):
        AU.verify_staged_mac(new, cur, v)
    monkeypatch.setattr(AU, "_run", _signed())
    with pytest.raises(AU.UpdateError, match="version"):                 # the bundle says 1.0.0, the tag 1.0.1
        AU.verify_staged_mac(new, cur, {"tag": "v1.0.1"})


def test_first_signed_1_0_0_over_an_ad_hoc_beta(monkeypatch, tmp_path):
    """The beta Mac builds were ad hoc signed: no team, no Gatekeeper verdict. They must still take the first
    notarized 1.0.0 (the SHA-256 and the codesign check protect that step)."""
    monkeypatch.setattr(U.MH, "__version__", "0.1.10")
    cur = _app(tmp_path / "Meshpool.app", "0.1.10")
    new = _app(tmp_path / "NEWAPP" / "Meshpool.app", "1.0")              # CFBundleShortVersionString may be 1.0
    monkeypatch.setattr(AU, "_run", _signed(team_cur="not", gk_cur=3))
    AU.verify_staged_mac(new, cur, {"tag": "v1.0.0"})


def test_a_mac_downgrade_from_1_0_0_is_refused(monkeypatch, tmp_path):
    monkeypatch.setattr(U.MH, "__version__", "1.0.0")
    cur = _app(tmp_path / "Meshpool.app", "1.0.0")
    old = _app(tmp_path / "NEWAPP" / "Meshpool.app", "0.1.10")
    monkeypatch.setattr(AU, "_run", _signed())
    with pytest.raises(AU.UpdateError, match="not newer"):
        AU.verify_staged_mac(old, cur, {"tag": "v0.1.10"})


# ------------------------------------------------------------------------------------- the signed Windows installer
def test_windows_helper_keeps_a_signed_copy_on_signed_installers():
    ps = AU.win_helper_script(1, r"C:\u\Meshpool-Setup.exe", "ab" * 32, r"C:\P\Meshpool", r"C:\P\Meshpool\Meshpool.exe",
                              "log", "res")
    assert "Get-AuthenticodeSignature -LiteralPath $installer" in ps
    assert "Get-AuthenticodeSignature -LiteralPath $exe" in ps
    assert "$sig -ne 'Valid'" in ps                                       # a signed copy takes only a signed installer
    assert "SignerCertificate.Subject -ne $cur.SignerCertificate.Subject" in ps   # from the same publisher
    i_hash, i_sig, i_run = ps.index("Get-FileHash"), ps.index("$sig -ne 'Valid'"), ps.index("Start-Process -FilePath $installer")
    assert i_hash < i_sig < i_run                                         # every check before the installer runs


@pytest.mark.skipif(not shutil.which("pwsh") and not shutil.which("powershell"), reason="needs PowerShell")
def test_windows_helper_parses_in_powershell(tmp_path):
    ps = AU.win_helper_script(1, str(tmp_path / "s.exe"), "ab" * 32, str(tmp_path), str(tmp_path / "m.exe"),
                              str(tmp_path / "log"), str(tmp_path / "res"))
    f = tmp_path / "h.ps1"
    f.write_text(ps)
    sh = shutil.which("pwsh") or shutil.which("powershell")
    chk = ("$e=$null; [void][System.Management.Automation.Language.Parser]::ParseFile('" + str(f) +
           "',[ref]$null,[ref]$e); if ($e.Count) { $e | % { $_.Message }; exit 1 }")
    r = subprocess.run([sh, "-NoProfile", "-Command", chk], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
