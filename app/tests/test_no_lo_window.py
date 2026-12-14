"""0.0.30 crash reports (a user's Mac, 7 days): 17 crashes of meshpool's LibreOffice on its macOS GUI plugin (runs that
were not headless), 9 of the user's own /Applications/LibreOffice.app started by meshpool's Python, and 2 of the app
itself with one thread in PDFium's FPDF_LoadPage while another freed a document. These pin the fixes."""
import sys
import threading
from pathlib import Path

import pytest

pytestmark = pytest.mark.fast
APP = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("args", [["a.xlsx"], ["--invisible", "--accept=pipe,name=x;urp;"], ["macro:///Standard.M.Run"],
                                  ["--calc", "b.ods"]])
def test_every_run_is_headless(args):
    from meshpool_harness import lo_run, soffice_cli
    cmd, own = lo_run.harden(["/x/soffice", *args])
    try:
        assert "--headless" in cmd
    finally:
        if own:
            import shutil
            shutil.rmtree(own, ignore_errors=True)
    assert "--headless" in soffice_cli.build("/x/soffice", args, None)


def test_a_given_headless_is_not_doubled():
    from meshpool_harness import lo_run
    cmd, _ = lo_run.harden(["/x/soffice", "-env:UserInstallation=file:///p", "--headless", "a.xlsx"])
    assert cmd.count("--headless") == 1


def test_libreoffice_draws_without_a_window_even_without_the_flag(monkeypatch):
    from meshpool_harness import bundled, lo_run
    assert lo_run.soffice_env({"PATH": "/bin"})["SAL_USE_VCLPLUGIN"] == "svp"
    monkeypatch.delenv("SAL_USE_VCLPLUGIN", raising=False)
    monkeypatch.setattr(bundled, "packaged", lambda: True)
    bundled.keep_libreoffice_off_screen()
    import os
    assert os.environ["SAL_USE_VCLPLUGIN"] == "svp"


@pytest.mark.parametrize("kit", ["excel", "deck"])
def test_the_kits_never_use_the_computers_libreoffice_inside_the_app(kit, monkeypatch, tmp_path):
    sys.path.insert(0, str(APP / "engines" / "office_kits" / kit / "tools"))
    try:
        import importlib
        import kitenv
        kitenv = importlib.reload(kitenv)
        from meshpool_harness import office_runtime
        for v in ("SOFFICE", "MH_SOFFICE", "MH_ALLOW_SYSTEM_SOFFICE"):
            monkeypatch.delenv(v, raising=False)
        monkeypatch.setattr(office_runtime, "find_soffice", lambda: None)
        monkeypatch.setattr(office_runtime, "is_packaged", lambda: True)
        system = tmp_path / "soffice"
        system.write_text("#!/bin/sh\n")
        system.chmod(0o755)
        monkeypatch.setenv("PATH", str(tmp_path))
        monkeypatch.setattr(kitenv, "_runs", lambda p: bool(p))   # every install place "exists"
        assert kitenv.find_soffice() is None
        monkeypatch.setenv("MH_ALLOW_SYSTEM_SOFFICE", "1")
        assert kitenv.find_soffice()
    finally:
        sys.path.remove(str(APP / "engines" / "office_kits" / kit / "tools"))
        sys.modules.pop("kitenv", None)


def test_every_pdfium_call_holds_the_lock():
    pdfium = pytest.importorskip("pypdfium2")
    import pypdfium2.raw as raw
    from meshpool_harness import pdfium_lock as PL
    assert PL.guard_every_call()
    assert hasattr(raw.FPDF_LoadPage, "__wrapped__") and hasattr(raw.FPDF_CloseDocument, "__wrapped__")
    seen = []
    real = raw.FPDF_GetPageCount.__wrapped__

    def probe(*a):
        seen.append(PL.LOCK._is_owned())
        return real(*a)
    raw.FPDF_GetPageCount = PL._locked(probe)
    try:
        doc = pdfium.PdfDocument.new()
        doc.new_page(100, 100)
        assert len(doc) == 1
        doc.close()
    finally:
        raw.FPDF_GetPageCount = PL._locked(real)
    assert seen and all(seen)


def test_threads_opening_and_closing_pdfs_together_do_not_crash(tmp_path):
    pdfium = pytest.importorskip("pypdfium2")
    from meshpool_harness import pdfium_lock as PL
    PL.guard_every_call()
    doc = pdfium.PdfDocument.new()
    for _ in range(4):
        doc.new_page(300, 300)
    f = tmp_path / "x.pdf"
    doc.save(str(f))
    doc.close()
    errs = []

    def work():
        try:
            for _ in range(30):                      # no module lock taken here, as a careless caller would
                d = pdfium.PdfDocument(str(f))
                for i in range(len(d)):
                    p = d[i]
                    p.get_size()
                    p.close()
                d.close()
        except Exception as e:  # noqa: BLE001
            errs.append(e)
    ts = [threading.Thread(target=work) for _ in range(6)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(60)
    assert not errs
