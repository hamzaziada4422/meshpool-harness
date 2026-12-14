"""0.0.35, the owner's DCF in the packaged app: three audited reports were read one after another and every notes page
waited about 20 seconds for the local reader as well as the model, so one DCF spent most of an hour reading. Now a
notes page the model reads skips the local reader, a model that cannot see pages reads only the notes a valuation uses,
and the reports are read side by side. No model, no OCR."""
import contextlib
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from meshpool_harness import pdfpages as PP  # noqa: E402
from meshpool_harness import scanread as SR  # noqa: E402

TITLES = {0: "Balance sheet", 1: "Income statement", 2: "Notes: property, plant and equipment",
          3: "Notes: general information", 4: "Notes: borrowings", 5: "Notes: related parties"}


def _read(monkeypatch, tmp_path, vision):
    infos = [PP.PageInfo(index=i, kind="scan", width=595, height=842) for i in range(14)]
    kinds = {i.index: "other" for i in infos} | {0: "bs", 1: "pl", 2: "notes", 3: "notes", 4: "notes", 5: "notes"}
    path = str(tmp_path / "x.pdf")

    def find(p, todo, opts):
        for i, t in TITLES.items():
            SR.TITLES[(p, i)] = t
        return kinds
    monkeypatch.setattr(SR, "find_statement_pages", find)
    monkeypatch.setattr(SR, "default_opts", lambda: {"vision": vision, "local": True, "second": True})
    monkeypatch.setattr(PP, "file_hash", lambda p: "x" * 64)
    monkeypatch.setattr(PP, "opened", lambda p: contextlib.nullcontext(None))
    seen = {}
    monkeypatch.setattr(SR, "read_one", lambda p, index, info, opts, *a, **k:
                        seen.setdefault(index, dict(opts)) and SR.PageData(index=index))
    SR.read_pdf(path, infos=infos, want_pictures=False)
    return seen


def test_a_notes_page_the_model_reads_does_not_wait_for_the_local_reader(monkeypatch, tmp_path):
    seen = _read(monkeypatch, tmp_path, vision=True)
    assert sorted(seen) == [0, 1, 2, 3, 4, 5]
    assert seen[0]["local"] and seen[1]["local"]                          # statements: read twice, checked
    assert not any(seen[i]["local"] for i in (2, 3, 4, 5))                # notes: the model only


def test_without_the_model_only_the_notes_a_valuation_uses_are_read(monkeypatch, tmp_path):
    seen = _read(monkeypatch, tmp_path, vision=False)
    assert sorted(seen) == [0, 1, 2, 4]                                   # PP&E and borrowings, not the others
    assert all(o["local"] for o in seen.values())


def test_progress_lines_say_which_report_they_are_about():
    said = []
    SR.PROGRESS["fn"] = said.append
    try:
        def one(y):
            SR.LABEL.text = f"{y} report: "
            SR.say("Read 1 of 9 statement pages.")
            SR.LABEL.text = ""
        ts = [threading.Thread(target=one, args=(y,)) for y in (2025, 2023)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        SR.say("Done.")
    finally:
        SR.PROGRESS["fn"] = None
    assert sorted(said[:2]) == ["2023 report: Read 1 of 9 statement pages.", "2025 report: Read 1 of 9 statement pages."]
    assert said[2] == "Done."


def test_the_audited_reports_are_read_side_by_side(monkeypatch, tmp_path):
    from engines.sheets import scanned as SN
    from engines.valuation import research_pack as RP
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setattr(O, "_AUDITED", {})
    docs = [{"kind": "annual", "scope": "consolidated", "url": f"https://x.example/{y}.pdf", "period": str(y)}
            for y in (2025, 2023, 2021)]
    monkeypatch.setattr(RP, "ir_documents", lambda *a: docs)
    monkeypatch.setattr(O, "_download", lambda url, name: tmp_path / name)
    live, peak = [0], [0]
    lock = threading.Lock()

    class Fin:
        def __init__(self, y):
            self.years, self.y = [y], y

        def value(self, key, y):
            return 1.0

    def read(p, statements_only=False):
        with lock:
            live[0] += 1
            peak[0] = max(peak[0], live[0])
        time.sleep(0.3)
        with lock:
            live[0] -= 1
        return Fin(int(str(p).rsplit(" ", 1)[-1].split(".")[0]))
    monkeypatch.setattr(SN, "read_financials", read)
    monkeypatch.setattr(SN, "merge_financials", lambda a, b: a)
    t0 = time.time()
    fin, urls = O._audited_statements("Example Foods", "EXF", "EG")
    assert peak[0] == 3 and time.time() - t0 < 0.8
    assert fin.y == 2025 and len(urls) == 3


def test_working_files_and_saved_tool_results_are_never_reported_as_missing(tmp_path):
    """The owner, 0.0.35: "I could not find a usable file for: out_001_mcp.txt (it does not exist), ..., Edita Food
    Industries statements.json (it does not exist) ..." on turn after turn: nobody asked for those files."""
    from meshpool_harness.core import deliver as DL
    reply = ("I read the reports and saved the full output to out_001_mcp.txt, out_002_bash.txt and out_003_bash.txt. "
             "Saved the parsed figures as Edita Food Industries statements.json. Built out_004_mcp.txt and "
             "/Users/x/.meshpool/runs/7/out_005_mcp.txt. I made Edita DCF.xlsx.")
    ask = "Build a DCF for Edita in Excel"
    got = DL.claims_missing(reply, tmp_path, [], ask)
    assert len(got) == 1 and got[0].endswith("DCF.xlsx")                     # the deliverable is still checked
    assert DL.claims_missing("I saved the data as prices.json.", tmp_path, [], "export the prices as JSON") == ["prices.json"]
    assert DL.claims_missing("I saved notes.txt.", tmp_path, [], "write it to notes.txt") == ["notes.txt"]
    assert DL.claims_missing("I saved notes.txt.", tmp_path, [], "summarise the report") == []
