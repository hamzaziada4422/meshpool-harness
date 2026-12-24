"""0.0.36, the owner's 3-hour DCF log: five read_document calls on scanned reports each ran out the client's 330 s and
were asked again from the start, every read of a 48-page scan read all its title strips again, and the reports in one
folder were read one after another while the agent waited. Now a long read answers "still reading" and the same call
picks it up, the title readings are kept, one page is never read by two processes at once, and the reports are read
ahead. No model, no OCR."""
import contextlib
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from meshpool_harness import pdfpages as PP  # noqa: E402
from meshpool_harness import prewarm as PW  # noqa: E402
from meshpool_harness import scanread as SR  # noqa: E402
from meshpool_harness.agent import office_mcp_server as O  # noqa: E402


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("MH_DOC_CACHE", raising=False)
    return tmp_path


def test_a_long_scan_read_answers_still_reading_and_the_same_call_gets_it(home, monkeypatch):
    from meshpool_harness import docread
    pdf = home / "fy2025.pdf"
    pdf.write_bytes(b"%PDF-1.4 x")
    monkeypatch.setattr(O, "_SLOW", {})
    monkeypatch.setattr(O, "WAIT", 0.3)
    monkeypatch.setattr(O, "_readable", lambda p: True)
    monkeypatch.setattr(O, "_read_ahead_beside", lambda p: None)
    go, calls = threading.Event(), []

    def extract(p, **kw):
        calls.append(kw.get("pages"))
        go.wait(10)
        return "# fy2025.pdf\n## Page 4\nRevenue 100"
    monkeypatch.setattr(docread, "extract", extract)
    t0 = time.time()
    first = O.read_document(str(pdf), pages="4")
    assert first[0].startswith(O.STILL_READING) and "returns the text" in first[0] and time.time() - t0 < 3
    go.set()
    second = O.read_document(str(pdf), pages="4")
    assert "Revenue 100" in second[0] and second[1] is False
    assert calls == ["4"]                                 # one read, never a second one from the start


def test_the_local_title_readings_are_kept(home, monkeypatch):
    from PIL import Image
    from meshpool_harness import ocrtable
    monkeypatch.setattr(PP, "file_hash", lambda p: "f" * 64)
    monkeypatch.setattr(PP, "opened", lambda p: contextlib.nullcontext(None))
    monkeypatch.setattr(PP, "render", lambda *a, **k: Image.new("L", (100, 140), 255))
    seen = []
    monkeypatch.setattr(ocrtable, "title_text", lambda img: seen.append(1) or "Statement of financial position")
    todo = [PP.PageInfo(index=i, kind="scan", width=595, height=842) for i in range(5)]
    first = SR.find_statement_pages("x.pdf", todo, {"vision": False, "local": True})
    again = SR.find_statement_pages("x.pdf", todo, {"vision": False, "local": True})
    assert first == again == {i: "bs" for i in range(5)} and len(seen) == 5


def test_a_model_reading_of_a_title_is_not_replaced_by_the_local_one(home, monkeypatch):
    SR._save_kind("a" * 64, 3, "notes", "36 Segment reporting")
    SR._save_kind("a" * 64, 3, "other", "Acme", local=True)
    info = [PP.PageInfo(index=3, kind="scan", width=595, height=842)]
    assert SR._known_kinds("x.pdf", "a" * 64, info, local=True) == {3: "notes"}
    assert SR._known_kinds("y.pdf", "b" * 64, info, local=True) == {}


def test_one_page_is_read_once_when_two_readers_ask_together(home, monkeypatch):
    n = []

    def now(path, index, info, opts, cf, *a):
        n.append(index)
        time.sleep(0.4)
        p = SR.PageData(index=index)
        cf.parent.mkdir(parents=True, exist_ok=True)
        cf.write_text(__import__("json").dumps(SR._page_to_dict(p)), encoding="utf-8")
        return p
    monkeypatch.setattr(SR, "_read_one_now", now)
    out = []
    ts = [threading.Thread(target=lambda: out.append(SR.read_one("x.pdf", 2, None, {"local": True}, "c" * 64)))
          for _ in range(3)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert n == [2] and len(out) == 3 and all(p.index == 2 for p in out)


def test_the_reports_to_read_ahead(tmp_path):
    for name in ("fy2025.pdf", "Annual report 2023.pdf", "menu.pdf", "notes.txt"):
        (tmp_path / name).write_bytes(b"%PDF-1.4 x")
    (tmp_path / "reports").mkdir()
    (tmp_path / "reports" / "eas_fy2024.pdf").write_bytes(b"%PDF-1.4 x")
    att = tmp_path / "scan.pdf"
    att.write_bytes(b"%PDF-1.4 x")
    names = [p.name for p in PW.candidates([str(att)], tmp_path)]
    assert names[0] == "scan.pdf"                          # attached: always, first
    assert set(names[1:]) == {"fy2025.pdf", "Annual report 2023.pdf", "eas_fy2024.pdf"}   # not menu.pdf
    assert PW.wants("make an acme dcf with their historical financial statements 5 years back")
    assert PW.wants("spread the audited accounts") and not PW.wants("add a slide to my deck")


def test_read_ahead_queues_a_file_once_and_reads_it_in_the_background(tmp_path, monkeypatch):
    monkeypatch.setattr(PW, "_SEEN", set())
    monkeypatch.setattr(PW, "_QUEUE", [])
    read = []
    done = threading.Event()
    monkeypatch.setattr(PW, "read_ahead", lambda p: read.append(p.name) or done.set())
    f = tmp_path / "fy2024.pdf"
    f.write_bytes(b"%PDF-1.4 x")
    assert PW.start([f]) == 1 and PW.start([f]) == 0
    assert done.wait(5) and read == ["fy2024.pdf"]
    monkeypatch.setenv("MH_PREWARM", "0")
    g = tmp_path / "fy2023.pdf"
    g.write_bytes(b"%PDF-1.4 x")
    assert PW.start([g]) == 0


def test_a_text_pdf_is_not_read_ahead(monkeypatch, tmp_path):
    monkeypatch.setattr(PP, "classify", lambda p: [PP.PageInfo(index=0, kind="text", width=595, height=842)])
    monkeypatch.setattr(SR, "read_pdf", lambda *a, **k: pytest.fail("a text PDF is quick: nothing to read ahead"))
    assert PW.read_ahead(tmp_path / "x.pdf") is False


def test_opening_one_report_reads_the_others_in_its_folder_ahead(tmp_path, monkeypatch):
    for name in ("fy2025.pdf", "fy2024.pdf", "fy2023.pdf", "logo.pdf"):
        (tmp_path / name).write_bytes(b"%PDF-1.4 x")
    got = []
    monkeypatch.setattr(PW, "start", lambda paths: got.extend(p.name for p in paths) or len(paths))
    O._read_ahead_beside(tmp_path / "fy2025.pdf")
    assert sorted(got) == ["fy2023.pdf", "fy2024.pdf"]


def test_a_dcf_message_starts_reading_its_reports(tmp_path, monkeypatch):
    from meshpool_harness.ui import agent_api as A
    f = tmp_path / "statements 2023.pdf"
    f.write_bytes(b"%PDF-1.4 x")
    got = []
    monkeypatch.setattr(PW, "start", lambda paths: got.extend(paths) or len(paths))
    s = A.Session.__new__(A.Session)
    s.workdir, s._attached, s.events, s.lock = str(tmp_path), [{"name": f.name, "path": str(f)}], [], threading.RLock()
    s._read_ahead("make a DCF of this company from the attached statements")
    assert got == [f]
    got.clear()
    s._read_ahead("add a slide to my deck")
    assert got == []


# ---------------------------------------------------------------- the DCF workbook first (the owner: fewer detours)

def test_the_first_dcf_workbook_is_built_with_the_statements(tmp_path, monkeypatch):
    from test_dcf_kit import statements
    spread = statements(tmp_path / "Harbor Biscuit Co statements.xlsx")
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)
    monkeypatch.setattr(O._CALL, "asked", "Build a DCF of Harbor Biscuit Co from its statements", raising=False)
    said = O._dcf_first(spread, "Harbor Biscuit Co")
    out = tmp_path / "Harbor Biscuit Co DCF.xlsx"
    inp = tmp_path / ".meshpool" / "build" / "Harbor Biscuit Co DCF inputs.json"
    assert out.is_file() and inp.is_file()
    assert "first DCF workbook is already built" in said and out.name in said and "do not run init again" in said
    assert inp.name in said
    edited = inp.read_text().replace("TO RESEARCH", "Researched")          # the model filled its inputs
    inp.write_text(edited)
    spread2 = statements(tmp_path / "Harbor Biscuit Co statements 2.xlsx")
    O._dcf_first(spread2, "Harbor Biscuit Co")             # a newer spread never wipes the model's research
    assert inp.read_text() == edited


def test_the_first_dcf_workbook_never_replaces_a_file_it_did_not_write(tmp_path, monkeypatch):
    from test_dcf_kit import statements
    spread = statements(tmp_path / "s.xlsx")
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)
    monkeypatch.setattr(O._CALL, "asked", "Build a DCF of Harbor Biscuit Co", raising=False)
    (tmp_path / "Harbor Biscuit Co DCF.xlsx").write_bytes(b"the user's own model")
    said = O._dcf_first(spread, "Harbor Biscuit Co")
    assert (tmp_path / "Harbor Biscuit Co DCF.xlsx").read_bytes() == b"the user's own model"
    assert (tmp_path / "Harbor Biscuit Co DCF (2).xlsx").is_file() and "Harbor Biscuit Co DCF (2).xlsx" in said
    O._dcf_first(spread, "Harbor Biscuit Co")              # its own file is rebuilt in place, not a (3)
    assert not (tmp_path / "Harbor Biscuit Co DCF (3).xlsx").exists()


def test_a_dcf_on_a_second_company_starts_from_its_own_inputs(tmp_path, monkeypatch):
    from test_dcf_kit import statements
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)
    monkeypatch.setattr(O._CALL, "asked", "Build a DCF of Harbor Biscuit Co", raising=False)
    O._dcf_first(statements(tmp_path / "a.xlsx"), "Harbor Biscuit Co")
    monkeypatch.setattr(O._CALL, "asked", "Now a DCF of Bayview Mills", raising=False)
    O._dcf_first(statements(tmp_path / "b.xlsx"), "Bayview Mills")
    b = tmp_path / ".meshpool" / "build"
    assert (b / "Harbor Biscuit Co DCF inputs.json").is_file() and (b / "Bayview Mills DCF inputs.json").is_file()


def test_only_the_latest_message_asks_for_the_first_dcf_workbook(tmp_path, monkeypatch):
    from test_dcf_kit import statements
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)
    monkeypatch.setattr(O._CALL, "asked", "Latest message:\nfetch the financials of Bayview Mills for comps\n\n"
                        "Earlier messages:\nBuild a DCF of Harbor Biscuit Co", raising=False)
    assert O._dcf_first(statements(tmp_path / "b.xlsx"), "Bayview Mills") == ""


def test_a_second_spread_in_the_same_message_builds_no_second_dcf(tmp_path, monkeypatch):
    """0.0.36 gate (dcf-egp): a second report read for sourcing auto-built "Eastern Company FY2023 DCF.xlsx" beside
    "Eastern Company DCF.xlsx". The first DCF is built once per message; later builds are the model's."""
    from test_dcf_kit import statements
    first = statements(tmp_path / "Harbor 2024.xlsx")
    second = statements(tmp_path / "Harbor 2023.xlsx")
    monkeypatch.setattr(O, "_DCF_FIRST_DONE", set())
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)
    monkeypatch.setattr(O._CALL, "asked", "Build a DCF of Harbor Biscuit Co from its reports", raising=False)
    assert "first DCF workbook is already built" in O._dcf_first(first, "Harbor Biscuit Co")
    assert O._dcf_first(second, "Harbor Biscuit Co FY2023") == ""
    assert [f.name for f in tmp_path.glob("*DCF.xlsx")] == ["Harbor Biscuit Co DCF.xlsx"]
    monkeypatch.setattr(O._CALL, "asked", "Now value Harbor Biscuit Co with a DCF using 2023 too", raising=False)
    assert "first DCF workbook is already built" in O._dcf_first(second, "Harbor Biscuit Co")   # a new message


def test_no_dcf_workbook_when_the_message_is_not_a_dcf(tmp_path, monkeypatch):
    from test_dcf_kit import statements
    spread = statements(tmp_path / "s.xlsx")
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)
    monkeypatch.setattr(O._CALL, "asked", "put these statements into Excel", raising=False)
    assert O._dcf_first(spread, "Harbor Biscuit Co") == "" and not list(tmp_path.glob("*DCF.xlsx"))
    monkeypatch.setattr(O._CALL, "asked", "Build a DCF", raising=False)
    monkeypatch.setenv("MH_DCF_FIRST", "0")
    assert O._dcf_first(spread, "Harbor Biscuit Co") == ""


def test_the_dcf_note_is_four_steps_without_detours():
    from meshpool_harness import dcf_agent as DCFA
    n = DCFA.note("Build a DCF")
    assert "Four steps, no detours" in n and "no disk searches" in n and "5." not in n
    assert "builds the first DCF" in n and "Only if the reply names no DCF workbook" in n


def test_a_first_dcf_with_no_company_name_stays_in_the_working_folder(tmp_path, monkeypatch):
    from test_dcf_kit import statements
    spread = statements(tmp_path / "statements.xlsx")
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)
    monkeypatch.setattr(O._CALL, "asked", "Build a DCF from these statements", raising=False)
    said = O._dcf_first(spread, "")
    assert not list(tmp_path.glob("*DCF.xlsx")) and (tmp_path / ".meshpool" / "build" / "first DCF.xlsx").is_file()
    assert "the company's name> DCF.xlsx" in said
