"""Regressions from the live staging runs of 10 Dec: each failure fixed where it first showed up."""
from __future__ import annotations

import importlib.util
import json
import shutil

import pytest
from pathlib import Path

import openpyxl
from openpyxl.styles import Font

APP = Path(__file__).resolve().parents[1]


def _audit(path) -> str:
    import subprocess, sys
    tool = APP / "engines/office_kits/excel/tools/modelaudit.py"
    r = subprocess.run([sys.executable, str(tool), str(path), "--no-recalc"], capture_output=True, text=True,
                       cwd=str(tool.parent), timeout=120)
    return r.stdout + r.stderr


def test_audit_passes_the_builders_green_links_and_unit_scales(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Inputs"
    ws["B5"] = 10
    s = wb.create_sheet("Summary")
    s["B2"] = "=Inputs!B5"
    s["B2"].font = Font(color="007A33")             # the builder's link green (engines/sheets/builder.py LINK_FONT)
    s["B3"] = "=Inputs!B5*1000000/1000000+(Inputs!B5-Inputs!B5)/365.25"
    s["B4"] = "=Inputs!B5"
    s["B4"].font = Font(color="0000FF")             # blue is still wrong for a link
    p = tmp_path / "b.xlsx"
    wb.save(p)
    out = _audit(p)
    assert "Summary!B2" not in out and "typed inside" not in out
    assert "Summary!B4" in out


def test_digest_counts_review_rows_apart_from_failures():
    from engines.sheets import review_digest as RD
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Checks"
    ws["E3"], ws["F3"] = "All checks (arithmetic)", "OK"
    ws["A4"], ws["B4"], ws["C4"] = "Balance sheet balances", 0, "OK"
    ws["A5"], ws["B5"], ws["C5"] = "Value against the consensus target", -0.6, "REVIEW"
    out = RD.checks_section(wb, wb)
    head = out[0]
    assert "0 failing" in head and "1 to review" in head and "not OK" not in head


def test_a_rebuild_naming_its_own_workbook_is_not_read_as_statements(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as S
    book = tmp_path / "Apple_DCF.xlsx"
    openpyxl.Workbook().save(book)
    (tmp_path / "Apple_DCF.xlsx.provenance.json").write_text(json.dumps({"tool": "dcf_from_scanned"}))
    monkeypatch.setattr(S, "_resolve", lambda p, find=True: Path(p) if Path(p).is_absolute() else tmp_path / p)
    assert S._own_dcf_book(str(book), None)
    assert S._own_dcf_book("Apple_DCF.xlsx", "Apple_DCF.xlsx")
    other = tmp_path / "statements.xlsx"
    openpyxl.Workbook().save(other)
    assert not S._own_dcf_book(str(other), "Apple_DCF.xlsx")
    msg, err = S._dcf_from_scanned_now(path=str(book), filename="Apple_DCF.xlsx")
    assert err and "not the company's statements" in msg


def test_mixed_currency_sizing_gets_one_currency():
    from engines.forge.brief import one_currency_sizing as f
    r = "TAM = US$58.4bn (sourced); SAM = €20.4bn, 35% of TAM; SOM = €204m, 1% of SAM"
    out = f(r)
    assert "the sourced TAM's (USD)" in out and out.startswith(r)
    assert f(out) == out                                    # said once
    same = "TAM $5bn, SAM $2bn, SOM $0.1bn"
    assert f(same) == same
    assert f("Revenue US$5bn and €3bn") == "Revenue US$5bn and €3bn"   # not a sizing


def test_company_dcf_route_comes_before_the_inputs_json_kit():
    from engines.office_kits.route import office_find
    text = office_find("Value Apple with a DCF in Excel")[0]
    first = next(l for l in text.splitlines() if l.startswith("## "))
    assert "[dcf-company]" in first and "dcf_from_scanned" in text


def test_a_spilled_output_is_found_by_name_or_mistyped_path(tmp_path):
    from meshpool_harness.core.tools import Workspace
    (tmp_path / "proj").mkdir()
    w = Workspace(str(tmp_path / "proj"), str(tmp_path / "run"))
    w.max_tool_chars = 500
    note = w._cap("x" * 5000, "mcp")
    assert "read_file path=out_001_mcp.txt" in note
    assert "lines 1-1 of 1" in w.read_file("out_001_mcp.txt")
    assert "lines 1-1 of 1" in w.read_file("/tmp/not/the/real/folder/out_001_mcp.txt")


def test_a_built_dcf_has_no_formula_left_blank_after_fill(tmp_path, monkeypatch):
    """Checks!G3 returned "" with nothing to review; "" reads back as an uncalculated formula and the app told the
    user LibreOffice could not calculate the workbook (live run, 10 Dec)."""
    import pytest
    from meshpool_harness import office_runtime, xl_values
    if not office_runtime.find_soffice():
        pytest.skip("LibreOffice is not installed")
    import test_market_check as TM
    from engines.sheets import scanned as SN
    res = SN.build_dcf(TM._orwe_full(), tmp_path / "dcf.xlsx", market=dict(TM.MKT))
    xl_values.fill(res["path"])
    assert not xl_values.missing_after_fill(res["path"]), xl_values._uncached(res["path"])


def test_a_fresh_dcf_build_is_not_sent_back_by_the_office_gate(tmp_path):
    """The valuation engine's own gate and MD rubric ran on it; the office gate sending it back made the agent
    rebuild the Apple DCF seven times in one turn."""
    import time as _t
    from meshpool_harness import office_finish as OF
    since = _t.time() - 5
    book = tmp_path / "Apple_DCF.xlsx"
    openpyxl.Workbook().save(book)
    assert not OF._dcf_built(tmp_path, "Apple_DCF.xlsx", since)
    (tmp_path / "Apple_DCF.xlsx.provenance.json").write_text("{}")
    assert OF._dcf_built(tmp_path, "Apple_DCF.xlsx", since)
    assert not OF._dcf_built(tmp_path, "Apple_DCF.xlsx", _t.time() + 60)      # built in an earlier turn


def test_a_workbook_never_reaches_pdfium_as_a_report(tmp_path, monkeypatch):
    """Live Apple run: read_financials on Apple_DCF.xlsx crashed in PDFium ("Data format error")."""
    from meshpool_harness.agent import office_mcp_server as S
    monkeypatch.setattr(S, "_project", lambda: tmp_path)
    book = tmp_path / "Apple_DCF.xlsx"
    openpyxl.Workbook().save(book)
    (tmp_path / "Apple_DCF.xlsx.provenance.json").write_text("{}")
    other = tmp_path / "sales.xlsx"
    openpyxl.Workbook().save(other)
    assert S._not_a_report(book).startswith("Apple_DCF.xlsx is the DCF workbook")
    assert "spreadsheet" in S._not_a_report(other)
    (tmp_path / "r.pdf").write_bytes(b"%PDF-1.4\n")
    assert S._not_a_report(tmp_path / "r.pdf") == ""
    (tmp_path / "notes.docx").write_bytes(b"PK\x03\x04")
    assert "not a PDF" in S._not_a_report(tmp_path / "notes.docx")
    out, err = S._read_financials_now(str(other))
    assert err and "spreadsheet" in out and "Pdfium" not in out


def test_price_lookup_falls_back_when_yahoo_rate_limits():
    """Live Apple run: Yahoo answered HTTP 429 and the market check ran with no price."""
    from engines.sheets import market_check as MC
    seen = []

    def fetch(url):
        seen.append(url)
        if "yahoo" in url:
            raise OSError("HTTP Error 429: Too Many Requests")
        return "Symbol,Date,Time,Close\nAAPL.US,2026-12-10,22:00:09,281.5\n"
    got = MC.lookup_price("AAPL", fetch)
    assert got["price"] == 281.5 and got["currency"] == "USD" and "Stooq" in got["source"]
    assert [u.split("/")[2] for u in seen] == ["query1.finance.yahoo.com", "query2.finance.yahoo.com", "stooq.com"]
    try:                                                   # an EGX ticker has no Stooq fallback: the reasons are said
        MC.lookup_price("ORWE.CA", fetch)
        raise AssertionError("should raise")
    except ValueError as e:
        assert "429" in str(e)


def test_a_mistyped_long_path_finds_the_one_file_of_that_name(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as S
    monkeypatch.setattr(S, "_project", lambda: tmp_path)
    (tmp_path / "work").mkdir()
    real = tmp_path / "work" / "Apple_DCF.xlsx"
    real.write_bytes(b"x")
    assert S._resolve("/tmp/claude-0/s/runs/dcf/work/Apple_DCF.xlsx") == real.resolve()
    assert S._resolve("Apple_DCF.xlsx") == real.resolve()
    (tmp_path / "Apple_DCF.xlsx").write_bytes(b"y")                 # two of that name: never guess
    assert not S._resolve("/elsewhere/x/Apple_DCF.xlsx").exists()
    assert not S._resolve("/elsewhere/missing.xlsx").exists()
    (tmp_path / "Apple_DCF.xlsx").unlink()
    # a name to write to is never moved onto another file of that name (save_as: deck.pptx stayed in the job folder)
    assert S._resolve("Apple_DCF.xlsx", find=False) == tmp_path / "Apple_DCF.xlsx"


def test_the_look_review_leaves_an_engine_built_dcf_alone(tmp_path):
    """Live Apple run: the persona review sent the engine's DCF back; the agent hand-edited it (its values went blank)
    and wrote a stray noop.docx."""
    import time as _t
    from meshpool_harness.agent import look as L
    t0 = _t.time() - 5
    book = tmp_path / "Apple_DCF.xlsx"
    openpyxl.Workbook().save(book)
    tgt = {"file": str(book), "files": [book]}
    assert not L._engine_built(tgt, t0)
    (tmp_path / "Apple_DCF.xlsx.provenance.json").write_text("{}")
    assert L._engine_built(tgt, t0)
    assert not L._engine_built(tgt, _t.time() + 60)                # built in an earlier turn: reviewed as usual
    assert not L._engine_built({"file": str(tmp_path / "x.docx"), "files": []}, t0)


@pytest.mark.skipif(not shutil.which("soffice") and not shutil.which("libreoffice"), reason="LibreOffice is not installed")
def test_an_edited_workbook_keeps_its_formula_results(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as S
    monkeypatch.setenv("MH_ALLOW_SYSTEM_SOFFICE", "1")
    monkeypatch.setattr(S, "_project", lambda: tmp_path)
    book = tmp_path / "m.xlsx"
    wb = openpyxl.Workbook()
    wb.active["A1"], wb.active["A2"] = 2, "=A1*3"
    wb.save(book)
    out, err = S.edit_office_file(str(book), [{"op": "set_cell", "sheet": wb.active.title, "cell": "A1", "value": 5}])
    assert not err, out
    assert openpyxl.load_workbook(book, data_only=True).active["A2"].value == 15


def test_a_research_tab_is_not_read_as_an_input_tab():
    from engines.forge import validate_xlsx as V
    R = {"sheet_roles": {"checks": "(?i)check", "output": "(?i)summary|output", "calc": "(?i)calc",
                         "input": "(?i)input|assumption|driver|data|source|raw|hist|spread"}}
    wb = openpyxl.Workbook()
    assert V._role("Assumption research", wb, R) == "notes"
    assert V._role("Inputs", wb, R) == "input" and V._role("Assumptions", wb, R) == "input"


def test_libreoffice_killed_midway_is_run_once_more(monkeypatch):
    """Chaos run: a LibreOffice killed partway through the DCF recalculation (exit 137 through the Linux launcher, -9
    on a Mac) was never retried. Memory kills on a small laptop look exactly like that."""
    import subprocess as sp
    from meshpool_harness import lo_run as L
    calls = []

    def once(cmd, timeout):
        calls.append(cmd)
        if len(calls) == 1:
            import time as _t
            _t.sleep(0.05)
            return sp.CompletedProcess(cmd, 137, "", "")
        return sp.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(L, "_run_once", once)
    monkeypatch.setattr(L, "KILLED_AFTER_S", 0.01)
    monkeypatch.setattr(L, "KILLED_PAUSE_S", 0.0)
    monkeypatch.setattr(L, "blocked_reason", lambda exe: "")
    r = L._run_soffice(["soffice", "--headless", "--convert-to", "pdf", "x.docx"], 30)
    assert r.returncode == 0 and len(calls) == 2 and r.crashed_once
    monkeypatch.setattr(L, "KILLED_AFTER_S", 1.0)
    assert L.killed_midway(sp.CompletedProcess([], -9), 1.5) and L.killed_midway(sp.CompletedProcess([], 137), 1.5)
    assert not L.killed_midway(sp.CompletedProcess([], -9), 0.5)          # refused at start (macOS): no retry
    assert not L.killed_midway(sp.CompletedProcess([], 1), 10)
    monkeypatch.setattr(L, "KILLED_AFTER_S", 0.0)                            # Linux, Windows: no floor
    assert L.killed_midway(sp.CompletedProcess([], 137), 0.2)


def test_an_engine_killed_midway_says_so_and_is_rebuilt_once_only(tmp_path):
    """Chaos run: an engine killed mid-build was reported only as "The slides engine failed."."""
    import time as _t
    from meshpool_harness.agent import office_jobs as OJ
    ids = []
    for _ in range(2):
        jid = OJ.new_job("slides", "Board update deck", [], tmp_path, scope="chaos-test", work=tmp_path / "w")
        OJ.JOBS[jid].update(result={}, stderr="", returncode=-9, done=_t.time(), delivered=[])
        _t.sleep(0.01)
        ids.append(jid)
    first, err = OJ.report(ids[0])
    assert err and "stopped partway through by the computer" in first and "again once" in first
    second, err = OJ.report(ids[1])
    assert err and "Not to be built again" in second


def test_a_retry_after_a_kill_clears_the_dead_runs_lock_but_not_an_older_one(tmp_path, monkeypatch):
    """LibreOffice killed while it saved leaves ".~lock.<out>#"; the run again then aborted its save and exited 0 with no
    file (chaos run, Dec 2026). The retry removes locks made since the run started and keeps an older one."""
    import os
    import subprocess as sp
    import time
    from meshpool_harness import lo_run as L
    out = tmp_path / "out"
    out.mkdir()
    src = tmp_path / "Book.xlsx"
    src.write_bytes(b"x")
    cmd = ["soffice", "--headless", "--convert-to", "xlsx", "--outdir", str(out), str(src)]
    lock = out / ".~lock.Book.xlsx#"
    seen = []

    def once(c, timeout):
        if not seen:
            lock.write_text(",me,host,now,file:///x;")                 # the dying run's lock
            seen.append("killed")
            return sp.CompletedProcess(c, 137, "", "")
        seen.append("lock" if lock.exists() else "clear")
        (out / "Book.xlsx").write_bytes(b"PK")
        return sp.CompletedProcess(c, 0, "", "")
    monkeypatch.setattr(L, "_run_once", once)
    monkeypatch.setattr(L, "blocked_reason", lambda exe: "")
    monkeypatch.setattr(L, "KILLED_PAUSE_S", 0)
    monkeypatch.setattr(L, "KILLED_AFTER_S", 0.0)
    r = L._run_soffice(cmd, 30)
    assert r.returncode == 0 and seen == ["killed", "clear"], seen

    lock.write_text(",someone,host,then,file:///x;")                    # a LibreOffice the person has open
    old = time.time() - 3600
    os.utime(lock, (old, old))
    L._clear_own_locks(cmd, time.time())
    assert lock.exists()


@pytest.mark.skipif(not shutil.which("soffice") and not shutil.which("libreoffice"), reason="needs LibreOffice")
def test_a_stale_lock_on_the_output_is_what_aborts_the_save(tmp_path, monkeypatch):
    """The real LibreOffice, to pin the cause: with the dead run's lock beside the output the save is aborted (exit 0,
    no file); once the lock is gone the same conversion writes it."""
    import getpass
    import socket
    from openpyxl import Workbook
    from meshpool_harness import lo_run as L
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    src = tmp_path / "Book.xlsx"
    wb = Workbook()
    wb.active["A1"] = 1
    wb.save(src)
    out = tmp_path / "out"
    out.mkdir()
    lock = out / ".~lock.Book.xlsx#"
    lock.write_text(f",{getpass.getuser()},{socket.gethostname()},now,file:///x;")
    cmd = [exe, f"-env:UserInstallation={(tmp_path / 'p').as_uri()}", "--headless", "--norestore", "--convert-to",
           "xlsx:Calc MS Excel 2007 XML", "--outdir", str(out), str(src)]
    r = L._run_once(cmd, 120)
    assert not (out / "Book.xlsx").exists() and "impl_store" in (r.stderr or "") + (r.stdout or ""), r
    import time
    L._clear_own_locks(cmd, time.time() - 60)
    L._run_once(cmd, 120)
    assert (out / "Book.xlsx").stat().st_size > 1000


@pytest.fixture(autouse=True)
def _quotes_never_stale(monkeypatch):
    from engines.sheets import market_check as _MC
    monkeypatch.setattr(_MC, "STALE_DAYS", 10 ** 6)
