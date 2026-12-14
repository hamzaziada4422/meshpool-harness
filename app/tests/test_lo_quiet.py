"""LibreOffice never puts anything on the screen: every run gets the safe flags and a profile of its own, that profile
turns off Java, recovery, the crash prompt and update checks, a crash after the file was written is not run again
(a second crash, a second prompt), and the bundled LibreOffice.app claims no document types (macOS never opens a
file in it, with a window in the Dock)."""
import importlib.util
import os
import plistlib
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from meshpool_harness import lo_run  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def test_every_run_gets_the_safe_flags_and_its_own_profile(monkeypatch):
    monkeypatch.delenv("UserInstallation", raising=False)
    cmd, own = lo_run.harden(["/x/soffice", "--convert-to", "pdf", "--outdir", "/o", "a.docx"])
    try:
        assert own and Path(own, "user", "registrymodifications.xcu").is_file()
        assert cmd[0] == "/x/soffice" and cmd[1] == f"-env:UserInstallation={Path(own).as_uri()}"
        for f in ("--headless", "--norestore", "--nolockcheck", "--nologo", "--nodefault"):
            assert cmd.count(f) == 1, f
        assert cmd[-5:] == ["--convert-to", "pdf", "--outdir", "/o", "a.docx"]
    finally:
        shutil.rmtree(own, ignore_errors=True)


def test_a_given_profile_and_flags_are_kept_as_they_are(monkeypatch):
    monkeypatch.delenv("UserInstallation", raising=False)
    given = ["/x/soffice", "-env:UserInstallation=file:///p", "-headless", "--norestore", "--convert-to", "xlsx", "b.xlsx"]
    cmd, own = lo_run.harden(given)
    assert own is None and cmd.count("-env:UserInstallation=file:///p") == 1
    assert "--headless" not in cmd and cmd.count("--norestore") == 1      # -headless counts as --headless
    monkeypatch.setenv("UserInstallation", "file:///sandbox")             # the sandbox's profile, by environment
    assert lo_run.harden(["/x/soffice", "--version"])[1] is None


def test_the_profile_turns_off_what_shows_a_window():
    from engines.forge.common import QUIET_PROFILE
    for key in ('Office.Java/VirtualMachine"><prop oor:name="Enable"', 'Recovery/AutoSave"><prop oor:name="Enabled"',
                'Recovery/RecoveryInfo"><prop oor:name="Enabled"', '<prop oor:name="CrashReport"'):
        assert key in QUIET_PROFILE, key


def test_expected_outputs():
    assert lo_run.expected_outputs(["s", "--headless", "--convert-to", "pdf:writer_pdf_Export", "--outdir", "/o",
                                    "/in/a.docx", "b.pptx"]) == [Path("/o/a.pdf"), Path("/o/b.pdf")]
    assert lo_run.expected_outputs(["s", "--version"]) == []


def _fake(tmp_path, body):
    exe = tmp_path / "soffice"
    exe.write_text("#!/bin/sh\n" + body)
    exe.chmod(0o755)
    return str(exe)


@pytest.mark.skipif(os.name == "nt", reason="a shell script stands in for LibreOffice")
def test_a_crash_after_the_file_was_written_keeps_the_file_and_runs_once(tmp_path, monkeypatch):
    calls = tmp_path / "calls"
    # writes <outdir>/a.pdf, then dies the way the Mac LibreOffice does on its way out
    exe = _fake(tmp_path, f'echo run >> "{calls}"\nwhile [ "$1" != "--outdir" ]; do shift; done\n'
                          'printf "%%PDF-1.4\\n%%%%EOF\\n" > "$2/a.pdf"\necho "libc++abi: terminating due to uncaught exception" >&2\n'
                          'kill -ABRT $$\n')
    rec = []
    from meshpool_harness import incidents as IN
    monkeypatch.setattr(IN, "record", lambda *a, **k: rec.append((a, k)))
    out = tmp_path / "out"
    out.mkdir()
    r = lo_run.run_soffice([exe, "--convert-to", "pdf", "--outdir", str(out), str(tmp_path / "a.docx")], 30)
    assert r.returncode == 0 and getattr(r, "crashed_once", False) and (out / "a.pdf").is_file()
    assert calls.read_text().count("run") == 1                       # not run a second time
    assert rec and rec[-1][0][:3] == ("libreoffice", "crash", "after-output") and rec[-1][1]["recovered"] is True


@pytest.mark.skipif(os.name == "nt", reason="a shell script stands in for LibreOffice")
def test_a_file_cut_off_by_the_crash_is_not_kept(tmp_path, monkeypatch):
    calls = tmp_path / "calls"
    # half a PDF (no %%EOF), then the crash: the conversion is run again in a new profile
    exe = _fake(tmp_path, f'echo run >> "{calls}"\nwhile [ "$1" != "--outdir" ]; do shift; done\n'
                          'echo "%PDF-1.4 half" > "$2/a.pdf"\nkill -ABRT $$\n')
    from meshpool_harness import incidents as IN
    monkeypatch.setattr(IN, "record", lambda *a, **k: None)
    lo_run.run_soffice([exe, "--convert-to", "pdf", "--outdir", str(tmp_path), str(tmp_path / "a.docx")], 30)
    assert calls.read_text().count("run") == 2


def test_whole_files(tmp_path):
    import zipfile
    good = tmp_path / "a.xlsx"
    with zipfile.ZipFile(good, "w") as z:
        z.writestr("x.xml", "<x/>" * 100)
    cut = tmp_path / "b.xlsx"
    cut.write_bytes(good.read_bytes()[:-30])
    pdf = tmp_path / "c.pdf"
    pdf.write_bytes(b"%PDF-1.4\n...\n%%EOF\n")
    assert lo_run._whole(good) and not lo_run._whole(cut) and lo_run._whole(pdf)


@pytest.mark.skipif(os.name == "nt", reason="a shell script stands in for LibreOffice")
def test_a_crash_before_the_file_is_run_again_in_a_new_profile(tmp_path, monkeypatch):
    calls = tmp_path / "calls"
    exe = _fake(tmp_path, f'echo run >> "{calls}"\nkill -ABRT $$\n')
    from meshpool_harness import incidents as IN
    monkeypatch.setattr(IN, "record", lambda *a, **k: None)
    r = lo_run.run_soffice([exe, "--convert-to", "pdf", "--outdir", str(tmp_path), str(tmp_path / "a.docx")], 30)
    assert r.returncode != 0 and calls.read_text().count("run") == 2


def test_the_profile_made_for_a_run_is_removed_after_it(tmp_path, monkeypatch):
    monkeypatch.delenv("UserInstallation", raising=False)
    made = []
    real = lo_run.harden

    def spy(cmd):
        c, own = real(cmd)
        made.append(own)
        return c, own
    monkeypatch.setattr(lo_run, "harden", spy)
    monkeypatch.setattr(lo_run, "_run_soffice", lambda cmd, t: subprocess.CompletedProcess(cmd, 0, "", ""))
    lo_run.run_soffice(["/x/soffice", "--convert-to", "pdf", "a.docx"], 5)
    assert made[0] and not Path(made[0]).exists()


@pytest.mark.skipif(not shutil.which("soffice"), reason="needs LibreOffice")
def test_a_real_conversion_runs_with_the_hardened_command_and_quiet_profile(tmp_path, monkeypatch):
    monkeypatch.delenv("UserInstallation", raising=False)
    src = tmp_path / "a.csv"
    src.write_text("a,b\n1,2\n")
    t0 = time.time()
    r = lo_run.run_soffice([shutil.which("soffice"), "--convert-to", "xlsx", "--outdir", str(tmp_path), str(src)], 120)
    assert r.returncode == 0, r.stderr
    assert lo_run._made_since([tmp_path / "a.xlsx"], t0)


def _build_all():
    spec = importlib.util.spec_from_file_location("mp_build_all_claims", ROOT / "packaging" / "build_all.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_the_bundled_libreoffice_claims_no_document_types(tmp_path, monkeypatch):
    plist = tmp_path / "LibreOffice.app" / "Contents" / "Info.plist"
    plist.parent.mkdir(parents=True)
    plist.write_bytes(plistlib.dumps({"CFBundleIdentifier": "org.libreoffice.script",
                                      "CFBundleDocumentTypes": [{"CFBundleTypeName": "Word 2007-365"}],
                                      "UTImportedTypeDeclarations": [{}], "CFBundleURLTypes": [{}]}))
    b = _build_all()
    monkeypatch.setattr(b.shutil, "which", lambda name: None)
    assert b.hide_lo_from_dock(tmp_path)
    d = plistlib.loads(plist.read_bytes())
    assert d["LSUIElement"] is True and not any(k in d for k in b.DOC_CLAIMS)


def test_the_release_refuses_a_libreoffice_that_still_claims_documents():
    sh = (ROOT / "packaging" / "mac" / "repack.sh").read_text()
    i = sh.index("Print :CFBundleDocumentTypes")
    assert sh.index("codesign --verify --deep --strict") < i < sh.index("hdiutil create") and "exit 1" in sh[i:i + 300]
