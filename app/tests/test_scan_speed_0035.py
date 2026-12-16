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


def test_an_unclear_notes_page_is_read_again_the_full_way(monkeypatch, tmp_path):
    """The owner: the pages must be clear for the model, and some scans are not. A notes page the model alone read
    badly (no rows, an error or an unsure number) is read again with the local reader and the closer looks."""
    infos = [PP.PageInfo(index=i, kind="scan", width=595, height=842) for i in range(14)]
    kinds = {i.index: "other" for i in infos} | {0: "bs", 2: "notes", 4: "notes", 6: "notes"}
    monkeypatch.setattr(SR, "find_statement_pages", lambda p, todo, opts: kinds)
    monkeypatch.setattr(SR, "default_opts", lambda: {"vision": True, "local": True, "second": True})
    monkeypatch.setattr(PP, "file_hash", lambda p: "x" * 64)
    monkeypatch.setattr(PP, "opened", lambda p: contextlib.nullcontext(None))
    calls = []

    def read_one(p, index, info, opts, *a, **k):
        calls.append((index, opts["local"], opts["second"]))
        pg = SR.PageData(index=index)
        if index == 6:                                      # page 7 is a policy note: words, no table
            pg.text = "Revenue is recognised when control of the goods passes to the customer. " * 5
        elif not (index == 4 and not opts["local"]):        # page 5 is faint: the model alone gets nothing from it
            pg.rows = [SR.RowData(label="Land", cells=[])]
        return pg
    monkeypatch.setattr(SR, "read_one", read_one)
    SR.read_pdf(str(tmp_path / "x.pdf"), infos=infos, want_pictures=False)
    assert (2, False, False) in calls and (2, True, True) not in calls      # clear notes page: the model only
    assert (4, False, False) in calls and (4, True, True) in calls          # unclear one: read again the full way
    assert (6, False, False) in calls and (6, True, True) not in calls      # words only: not read again
    assert (0, True, True) in calls                                         # statements: always the full way


def _c(v):
    c = SR.Cell(reads={"vision": v, "vision2": v})
    SR._set_status(c)
    return c


def test_revenue_and_segment_notes_are_read_first_past_the_cap(monkeypatch):
    titles = {i: f"{i} Accounting policy" for i in range(10)}
    titles[8], titles[9] = "36 Segment reporting", "37 Revenue from contracts with customers"
    notes = [type("I", (), {"index": i})() for i in range(10)]
    for i, t in titles.items():
        SR.TITLES[("r.pdf", i)] = t
    ranked = sorted(notes, key=lambda i: SR._note_rank("r.pdf", i))
    assert [i.index for i in ranked[:2]] == [8, 9]
    assert SR.REVENUE_NOTE.search("إيرادات النشاط")


def test_the_spread_has_a_revenue_breakdown_tab_from_the_notes(tmp_path):
    import openpyxl
    from engines.sheets import scanned as SN
    pl = SR.PageData(index=3, kind="pl", title="Statement of profit or loss", columns=["2025", "2024"],
                     rows=[SR.RowData("Revenue", [_c("1,500"), _c("1,200")]),
                           SR.RowData("Cost of sales", [_c("(900)"), _c("(700)")])])
    note = SR.PageData(index=40, kind="notes", title="27 Revenue from contracts with customers", columns=["2025", "2024"],
                       rows=[SR.RowData("Cakes", [_c("600"), _c("500")]), SR.RowData("Biscuits", [_c("900"), _c("700")]),
                             SR.RowData("Total", [_c("1,500"), _c("1,200")])])
    other = SR.PageData(index=41, kind="notes", title="28 Other income", columns=["2025", "2024"],
                        rows=[SR.RowData("Rent", [_c("5"), _c("4")])])
    # the model titled the segment note with the company's running header (Edita 2025, page 75): the heading comes
    # from the title strip
    seg = SR.PageData(index=42, kind="notes", title="Fictional Foods and its subsidiaries", columns=["2025", "2024"],
                      rows=[SR.RowData("Snacks", [_c("1,100"), _c("900")]), SR.RowData("Drinks", [_c("400"), _c("300")])])
    seg.note_title = "36 Segment reporting (continued)"
    head = SR.PageData(index=43, kind="notes", title="Fictional Foods and its subsidiaries", columns=["2025", "2024"],
                       rows=[SR.RowData("37 Revenue from contracts with customers", [_c(""), _c("")]),
                             SR.RowData("Egypt", [_c("1,200"), _c("1,000")])])
    fin = SN.financials_from_pages("Fictional Foods 2025.pdf", [pl, note, other, seg, head])
    SN.build_spread(fin, tmp_path / "s.xlsx")
    wb = openpyxl.load_workbook(tmp_path / "s.xlsx")
    assert wb.sheetnames.index("Revenue breakdown") == wb.sheetnames.index("Spread") + 1
    ws = wb["Revenue breakdown"]
    rows = {r[0].value: [c.value for c in r[1:3]] for r in ws.iter_rows() if r[0].value}
    assert rows["Cakes"] == [600, 500] and rows["Biscuits"] == [900, 700]
    assert "Rent" not in rows and rows["Snacks"] == [1100, 900] and rows["Egypt"] == [1200, 1000]
    assert any("36 Segment reporting" in str(r[0].value) for r in ws.iter_rows())
    assert all(c.comment and "Page " in c.comment.text for r in ws.iter_rows() for c in r[1:3] if isinstance(c.value, int))


def test_the_interim_is_read_with_the_annual_reports_and_gets_its_own_spread_tab(monkeypatch, tmp_path):
    """0.0.35 live run: the interim was read after the annual reports, never spread, and the agent then spent nine
    minutes (one five-minute timeout) reading it again page by page for its year to date."""
    import openpyxl
    from engines.sheets import scanned as SN
    from engines.valuation import research_pack as RP
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setattr(O, "_AUDITED", {})
    docs = [{"kind": "annual", "scope": "consolidated", "url": f"https://x.example/{y}.pdf", "period": str(y)}
            for y in (2025, 2023)]
    docs.append({"kind": "interim", "scope": "consolidated", "url": "https://x.example/q3.pdf", "period": "2026-09-30"})
    monkeypatch.setattr(RP, "ir_documents", lambda *a: docs)
    monkeypatch.setattr(O, "_download", lambda url, name: tmp_path / name)
    live, peak = [0], [0]
    lock = threading.Lock()

    def page(y0):
        return SR.PageData(index=2, kind="pl", title="Statement of profit or loss", columns=[str(y0), str(y0 - 1)],
                           rows=[SR.RowData("Revenue", [_c("1,500"), _c("1,200")]),
                                 SR.RowData("Cost of sales", [_c("(900)"), _c("(700)")])])

    def read(p, statements_only=False):
        with lock:
            live[0] += 1
            peak[0] = max(peak[0], live[0])
        time.sleep(0.3)
        with lock:
            live[0] -= 1
        y = 2026 if "interim" in Path(str(p)).name else int(str(p).rsplit(" ", 1)[-1].split(".")[0])
        return SN.financials_from_pages(str(p), [page(y)])
    monkeypatch.setattr(SN, "read_financials", read)
    monkeypatch.setattr(SN, "merge_financials", lambda a, b: a)
    fin, urls = O._audited_statements("Example Foods", "EXF", "EG")
    assert peak[0] == 3 and fin.interim_report is not None and fin.ytd["months"] == 9
    dest = tmp_path / "s.xlsx"
    SN.build_spread(fin, dest)
    assert O._interim_spread(dest, fin.interim_report) == "Spread 9M2026"
    ws = openpyxl.load_workbook(dest)["Spread 9M2026"]
    assert [c.value for c in ws[3]][2:4] == ["2025 as printed", "2026 as printed"]


def test_repeated_year_columns_take_the_group_names_printed_above_them():
    from engines.sheets import scanned as SN
    p = SR.PageData(index=74, kind="notes", columns=["2025", "2024"] * 3, rows=[
        SR.RowData("36 Segment reporting (continued)", [_c("")] * 6), SR.RowData("Revenue", [_c("")] * 6),
        SR.RowData("Gross profit", [_c("")] * 6), SR.RowData("Operating profit", [_c("")] * 6),
        SR.RowData("Cake", [_c("10"), _c("8"), _c("4"), _c("3"), _c("2"), _c("1")])])
    assert SN._grouped_heads(p, list(p.columns)) == ["Revenue 2025", "Revenue 2024", "Gross profit 2025",
                                                     "Gross profit 2024", "Operating profit 2025", "Operating profit 2024"]
    plain = SR.PageData(index=1, kind="notes", columns=["2025", "2024"], rows=p.rows)
    assert SN._grouped_heads(plain, ["2025", "2024"]) == ["2025", "2024"]


def test_web_fetch_does_not_read_a_scanned_pdf_page_by_page(monkeypatch, tmp_path):
    """0.0.35 live run: web_fetch on the company's 85-page scanned report ran the page reader on every page, past the
    five-minute tool limit, while fetch_financials had already saved and read the same file."""
    from meshpool_harness import config, docread, web as W, web_store
    monkeypatch.setattr(config, "home", lambda: tmp_path)
    monkeypatch.setattr(W, "check_domain", lambda url: None)
    monkeypatch.setattr(web_store, "get", lambda *a, **k: None)
    monkeypatch.setattr(web_store, "put", lambda *a, **k: None)
    monkeypatch.setattr(W, "_CACHE", {})
    body = b"%PDF-1.3 scanned"
    monkeypatch.setattr(W, "_load_page", lambda url: (200, {"content-type": "application/pdf"}, body, url, "plain"))
    seen = []

    def extract(fp, max_chars=0, ocr="auto", **k):
        seen.append(ocr)
        return "# r.pdf\n85 pages\n\n## Page 1\n\n## Page 2\n"
    monkeypatch.setattr(docread, "extract", extract)
    from meshpool_harness.agent import web_mcp_server as WM
    out = WM.web_fetch("https://ir.example/annual-report.pdf")
    assert seen == ["never"] and "scanned" in out and "fetch_financials" in out and "read_document" in out


def test_the_spread_has_a_notes_tab_and_the_reply_names_the_saved_reports(tmp_path):
    import openpyxl
    from engines.sheets import scanned as SN
    from meshpool_harness.agent import office_mcp_server as O
    pl = SR.PageData(index=3, kind="pl", title="Statement of profit or loss", columns=["2025", "2024"],
                     rows=[SR.RowData("Revenue", [_c("1,500"), _c("1,200")])])
    debt = SR.PageData(index=60, kind="notes", title="Fictional Foods and its subsidiaries", columns=["2025", "2024"],
                       rows=[SR.RowData("19 Borrowings", [_c(""), _c("")]), SR.RowData("Due within one year", [_c("300"), _c("250")]),
                             SR.RowData("Due after one year", [_c("700"), _c("650")])])
    words = SR.PageData(index=61, kind="notes", title="4 Accounting policies", columns=[], rows=[SR.RowData("Basis", [])])
    fin = SN.financials_from_pages(str(tmp_path / "Fictional Foods audited statements 2025.pdf"), [pl, debt, words])
    SN.build_spread(fin, tmp_path / "s.xlsx")
    wb = openpyxl.load_workbook(tmp_path / "s.xlsx")
    assert wb.sheetnames.index("Notes") == wb.sheetnames.index("Historicals") + 1
    rows = {r[0].value: [c.value for c in r[1:3]] for r in wb["Notes"].iter_rows() if r[0].value}
    assert rows["Due after one year"] == [700, 650] and "Basis" not in rows
    assert any("19 Borrowings" in str(r[0].value) and "page 61" in str(r[0].value) for r in wb["Notes"].iter_rows())
    fin.older_reports, fin.interim_report = [], None
    assert "Fictional Foods audited statements 2025.pdf" in O._saved_reports(fin)


def test_pages_asked_for_later_keep_the_notes_reading_from_the_first_pass(monkeypatch, tmp_path):
    """0.0.35 live run: the agent copied the report and asked for five notes pages fetch_financials had read; the local
    reader read them again for five minutes. The title pass is kept with the page reads, by file content."""
    import io
    monkeypatch.setattr(SR, "default_opts", lambda: {"vision": True, "local": True, "second": True})
    monkeypatch.setattr(PP, "file_hash", lambda p: "y" * 64)
    monkeypatch.setattr(PP, "opened", lambda p: contextlib.nullcontext(None))
    from PIL import Image
    monkeypatch.setattr(PP, "render", lambda *a, **k: Image.new("L", (100, 140), 255))
    monkeypatch.setattr(PP, "jpeg_bytes", lambda *a, **k: io.BytesIO().getvalue())
    asked = []

    def ask(img, prompt, need_rows=False):
        asked.append(1)
        return {"kind": "notes", "title": "Edita running header"} if len(asked) > 1 else {"kind": "income", "title": "Income statement"}
    monkeypatch.setattr(SR.VR, "ask_json", ask)
    infos = [PP.PageInfo(index=i, kind="scan", width=595, height=842) for i in range(3)]
    first = SR.find_statement_pages(str(tmp_path / "report.pdf"), infos, SR.default_opts())
    assert sorted(first.values()) == ["notes", "notes", "pl"] and len(asked) == 3
    again = SR.find_statement_pages(str(tmp_path / "copy.pdf"), infos, SR.default_opts())
    assert again == first and len(asked) == 3                              # no second look at the title strips

    seen = {}
    monkeypatch.setattr(SR, "read_one", lambda p, index, info, opts, *a, **k:
                        seen.setdefault(index, dict(opts)) and SR.PageData(index=index, text="x" * 300))
    SR.read_pdf(str(tmp_path / "copy.pdf"), infos=infos, want_pictures=False, explicit_pages=True)
    pl = [i for i, k in first.items() if k == "pl"][0]
    assert seen[pl]["local"]                                               # the statement: read and checked
    assert not any(o["local"] for i, o in seen.items() if i != pl)         # notes: the reading already made


def test_the_local_reader_and_the_model_read_a_statement_page_at_the_same_time(monkeypatch, tmp_path):
    """0.0.35 cold run: a statement page waited for a local slot before it asked the model, so for six minutes no page
    finished. Both readers now start together."""
    from PIL import Image
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    monkeypatch.setattr(PP, "render", lambda *a, **k: Image.new("L", (100, 140), 255))
    monkeypatch.setattr(PP, "jpeg_bytes", lambda *a, **k: b"")
    both = threading.Barrier(2, timeout=5)                 # each reader waits for the other: sequential would time out

    def local(img):
        both.wait()
        return None

    def vision(b):
        both.wait()
        return {"rows": [], "text": "x", "rotation": 0}
    monkeypatch.setattr(SR, "_local", local)
    monkeypatch.setattr(SR.VR, "read_page", vision)
    p = SR.read_one(str(tmp_path / "r.pdf"), 0, None, {"vision": True, "local": True, "second": False}, "")
    assert not p.error


def test_pages_for_the_local_reader_are_started_between_pages_the_model_reads_alone():
    infos = [PP.PageInfo(index=i, kind="scan", width=595, height=842) for i in range(9)]
    jobs = [(i, None, "") for i in infos]
    kinds = {0: "bs", 1: "pl", 2: "cf", 3: "eq"} | {i: "notes" for i in range(4, 9)}
    order = SR._submit_order(jobs, kinds, {"vision": True, "local": True})
    assert sorted(order) == list(range(9))
    assert order[:6] == [0, 4, 5, 1, 6, 7]
    assert SR._submit_order(jobs, kinds, {"vision": False, "local": True}) == list(range(9))


def test_the_reply_names_the_segment_lines_on_the_revenue_breakdown_tab():
    """0.0.35 live run: the tab held the segment note and the agent wrote that no segment note was found."""
    from meshpool_harness.agent import office_mcp_server as O

    class C:
        def __init__(self, v): self.pick = v

    class R:
        def __init__(self, label, v=None): self.label, self.cells = label, [C(v)]

    class P:
        index, kind, title, note_title = 74, "notes", "Edita running header", "36 Segment reporting"
        rows = [R("36 Segment reporting"), R("Revenue"), R("Cake", 10851031), R("Croissants", 5888615), R("Wafer", 2017968)]

    class F:
        pages = [P()]
    said = O._breakdown_said(F())
    assert "36 Segment reporting (page 75): Cake, Croissants, Wafer" in said and "Build revenue by these lines" in said

    class G:
        pages = []
    assert "no revenue or segment note table was read" in O._breakdown_said(G())


def test_the_local_four_way_turn_check_runs_only_without_the_model(monkeypatch, tmp_path):
    """0.0.35 cold run: every page went through the local reader four times (each way up) before the model saw it;
    no page was read in the first eight minutes. The model says how a page is turned, so the local check is skipped."""
    from PIL import Image
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    monkeypatch.setattr(PP, "render", lambda *a, **k: Image.new("L", (100, 140), 255))
    monkeypatch.setattr(PP, "jpeg_bytes", lambda *a, **k: b"")
    monkeypatch.setattr(SR, "local_available", lambda: True)
    looked = []
    monkeypatch.setattr(PP, "best_orientation", lambda img, score: looked.append(1) or 0)
    monkeypatch.setattr(SR, "_local", lambda img: None)
    monkeypatch.setattr(SR.VR, "read_page", lambda b: {"rows": [], "text": "x", "rotation": 0})
    SR.read_one(str(tmp_path / "r.pdf"), 0, None, {"vision": True, "local": True, "second": False}, "")
    assert looked == []
    SR.read_one(str(tmp_path / "r.pdf"), 1, None, {"vision": False, "local": True, "second": False}, "")
    assert looked == [1]


def test_a_dcfs_scanned_spread_is_working_material(tmp_path, monkeypatch):
    """0.0.36 gate (Egyptian DCF): two scanned reports were spread into the user's folder beside the model ("spread.xlsx"
    and "spread v2.xlsx"). For a DCF they go to the working folder; asked for in Excel, they stay the user's file."""
    from meshpool_harness.agent import office_mcp_server as S
    monkeypatch.setattr(S, "_project", lambda: tmp_path)
    monkeypatch.setattr(S._CALL, "asked", "Build a DCF of Eastern Company from its annual reports", raising=False)
    d = S._scanned_spread_dest(None, "Eastern Company")
    assert ".meshpool" in d.parts and d.name == "Eastern Company spread.xlsx"
    monkeypatch.setattr(S._CALL, "asked", "Put the statements in this scanned report into Excel", raising=False)
    assert ".meshpool" not in S._scanned_spread_dest(None, "Eastern Company").parts


def test_a_name_the_agent_chose_for_a_dcfs_spread_is_still_working_material(tmp_path, monkeypatch):
    """0.0.36 client gate: the agent named the spread "Juhayna Consolidated FS FY2025.xlsx" and it was left beside the
    DCF. Only a name the user typed puts it in their folder."""
    from meshpool_harness.agent import office_mcp_server as S
    monkeypatch.setattr(S, "_project", lambda: tmp_path)
    monkeypatch.setattr(S._CALL, "asked", "Build a DCF of Juhayna Food Industries in Excel", raising=False)
    d = S._scanned_spread_dest("Juhayna Consolidated FS FY2025.xlsx", "")
    assert ".meshpool" in d.parts and d.name == "Juhayna Consolidated FS FY2025.xlsx"


def test_the_first_dcf_takes_the_company_from_the_message(tmp_path, monkeypatch):
    """0.0.36 client gate: with no company name the first build was "Company DCF.xlsx", left beside the model the agent
    then built under the real name."""
    from meshpool_harness.agent import office_mcp_server as S
    assert S._company_in("Build a DCF of Juhayna Food Industries in Excel, in Egyptian pounds") == "Juhayna Food Industries"
    assert S._company_in("Build a DCF") == ""
