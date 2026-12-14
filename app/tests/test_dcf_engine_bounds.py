"""The DCF engine kept reliable and bounded: one job budget, cached fetches, regional comps, the rebuild cap that
refuses, one MD bar, the builder brief, the shared LibreOffice recalc. No network, no model: stubs throughout."""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import pytest

from engines.valuation import budget


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))


# ------------------------------------------------------------------------------------------------------- the budget
def test_model_calls_are_charged_to_one_job_and_stop_at_the_cap():
    class Inner:
        n = 0

        def chat(self, **kw):
            Inner.n += 1
            return {"ok": True}
    with budget.job(seconds=100, calls=2) as j:
        c = budget.wrap(Inner())
        c.chat(model="m", messages=[], task_id="a")
        c.chat(model="m", messages=[], task_id="b")
        with pytest.raises(budget.Spent):
            c.chat(model="m", messages=[], task_id="c")
        assert Inner.n == 2 and "model calls" in budget.spent()
        assert j.summary()["model_calls"] == 2
    assert budget.current() is None                       # outside a job nothing is limited


def test_a_job_memo_runs_each_company_step_once_and_notes_reach_the_summary():
    calls = []
    with budget.job(seconds=100) as j:
        for _ in range(3):
            assert budget.memo(("analyst", "Acme"), lambda: calls.append(1) or "decision") == "decision"
        budget.note("The broker targets could not be read (Timeout).")
        budget.note("The broker targets could not be read (Timeout).")
        assert calls == [1]
        assert j.summary()["notes"] == ["The broker targets could not be read (Timeout)."]


def test_the_fetch_deadline_is_shared_and_spent_raises():
    with budget.job(seconds=100, fetch_s=1.0):
        with budget.build_scope():
            assert budget.fetch_timeout(30) <= 1.0
            time.sleep(0.6)
            with pytest.raises(budget.Spent):
                budget.fetch_timeout(30)


def test_the_partner_stops_on_the_budget_and_says_why_and_what_is_open():
    from engines.valuation import partner as PT
    built = []

    def build(ans):
        built.append(dict(ans))
        return {"gate": {"status": "blocked", "score": 2, "block": [{"code": "ronic", "message": "Growth destroys value."}]},
                "questions": [{"key": "nwc_long_run", "ask": "What is long-run working capital?"}]}

    class Client:
        def chat(self, **kw):
            raise AssertionError("no model call once the job is spent")
    with budget.job(seconds=0.0):
        res, log = PT.run(build, Client(), company="Acme")
    assert len(built) == 1 and not log
    assert "time" in res["partner"]["stopped"]
    assert "Growth destroys value." in res["partner"]["open"]
    assert "What is long-run working capital?" in res["partner"]["open"]


# ------------------------------------------------------------------------------------------------------ the fetches
@pytest.fixture
def netcache(tmp_path, monkeypatch):
    from engines.valuation import netcache as NC
    monkeypatch.setenv("MH_NETCACHE", "1")
    monkeypatch.setenv("MH_NETCACHE_DIR", str(tmp_path / "net"))
    NC.clear()
    yield NC
    NC.clear()


def test_the_same_page_is_read_once_per_ttl_and_once_per_day_on_disk(netcache):
    reads = []
    get = lambda t: reads.append(t) or "yields"                     # noqa: E731
    assert netcache.fetch("https://example.test/t", get, ttl=60, disk=True) == "yields"
    assert netcache.fetch("https://example.test/t", get, ttl=60, disk=True) == "yields"
    netcache.clear()                                                 # a restarted app: today's disk copy
    assert netcache.fetch("https://example.test/t", get, ttl=60, disk=True) == "yields"
    assert len(reads) == 1


def test_a_failed_read_falls_back_to_the_saved_copy_and_says_which_and_when(netcache, tmp_path):
    import os
    netcache.fetch("https://example.test/erp", lambda t: "erp 4.3%", ttl=60, disk=True)
    f = next((tmp_path / "net").iterdir())
    old = time.time() - 3 * 86400
    os.utime(f, (old, old))
    netcache.clear()

    def down(t):
        raise TimeoutError("slow")
    with budget.job(seconds=100) as j:
        assert netcache.fetch("https://example.test/erp", down, ttl=60, disk=True, label="Damodaran's ERP page") == "erp 4.3%"
        msg = " ".join(j.notes)
    assert "Damodaran's ERP page could not be read now" in msg and "saved on" in msg
    netcache.clear()
    with pytest.raises(TimeoutError):                                # no saved copy: never an invented page
        netcache.fetch("https://example.test/other", down, ttl=60, disk=True)


def test_a_live_fetcher_is_asked_once_for_the_same_input(netcache):
    from engines.valuation import fetchers as FX
    FX.clear_live()
    n = []

    class Fake:
        _live = True
        source_ids = ("fake",)

        @FX._live_memo
        def fetch(self, req):
            n.append(1)
            return ["obs"]

    class Req:
        input_key = "risk_free_usd"
        company = type("C", (), {"country": "Egypt"})()
    assert Fake().fetch(Req()) == ["obs"] and Fake().fetch(Req()) == ["obs"]
    assert n == [1]
    FX.clear_live()


# ------------------------------------------------------------------------------------------------- regional comps
def test_a_regional_peer_is_priced_from_yahoo_and_says_what_it_lacks():
    from engines.sheets import peers as PE
    assert PE.regional_exchange("COMI.CA").startswith("EGX") and PE.regional_exchange("AAPL") == ""
    row = PE.regional_row("JUFO.CA", "Juhayna", lambda t: (12.5, "2026-12-10", "EGP"))
    assert row["price"] == 12.5 and row["regional"] and row["revenue"] is None
    assert set(row["lacks"]) == {"shares", "debt", "cash", "revenue", "ebitda"}
    assert any(n["code"] == "partial_peer" and "lacks" in n["text"] for n in row["notes"])
    full = PE.regional_row("JUFO.CA", "Juhayna", lambda t: (12.5, "2026-12-10", "EGP"),
                           {"revenue": 20000, "ebitda": 3000, "debt": 1000, "cash": 500, "shares": 941, "currency": "EGP",
                            "source": "Juhayna annual report 2025, attached"})
    assert "lacks" not in full and full["ebitda"] == 3000
    assert PE.regional_row("JUFO.CA", "Juhayna", lambda t: None) is None      # nothing sourced: no row, nothing invented


def test_the_deck_peer_prompt_asks_for_local_listings_for_a_non_us_subject():
    from engines.forge import peers as FP
    seen = []
    FP.propose("Juhayna Food Industries", lambda s, u: seen.append(u) or {"peers": []}, market="Egypt")
    FP.propose("Deere", lambda s, u: seen.append(u) or {"peers": []}, market="United States")
    assert "EGX" in seen[0] and ".CA" in seen[0]
    assert "SEC" in seen[1] and "EGX" not in seen[1]
    assert FP.local_subject("", "JUFO.CA") and not FP.local_subject("NYSE", "")


# ---------------------------------------------------------------------------------------- rebuild cap, MD bar, brief
def test_past_the_rebuild_cap_another_build_is_refused_unless_the_user_spoke(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setattr(O, "_DCF_BUILDS", {})
    monkeypatch.setattr(O, "_DCF_ASKED", {})
    monkeypatch.setattr(O.OJ, "scratch_root", lambda *a: (_ for _ in ()).throw(OSError("no job area")))
    monkeypatch.setenv("MH_DCF_REBUILDS", "2")
    book = tmp_path / "Acme_DCF.xlsx"
    book.write_bytes(b"x")
    monkeypatch.setattr(O._CALL, "asked", "build the Acme DCF", raising=False)
    assert O._dcf_refusal(book) == ""
    for _ in range(2):
        O._dcf_build_count(str(book))
        O._dcf_asked(str(book), record=True)
    out = O._dcf_refusal(book)
    assert out.startswith("Not rebuilt") and "MH_DCF_REBUILDS" in out and "Do this instead" in out
    monkeypatch.setattr(O._CALL, "asked", "the debt is 812 m, per note 21", raising=False)
    assert O._dcf_refusal(book) == ""                     # the user's new facts get their build


def test_one_md_bar_for_the_reviewer_the_verdict_and_the_app():
    import json
    from engines.review import personas as P
    from meshpool_harness.agent import office_mcp_server as O
    assert O.MD_PASS == P.DCF_BAR["overall"]
    dims = [d[0] for d in P.dimensions("md", "workbook")]
    reply = json.dumps({"overall": 7.4, "scores": {d: 7.4 for d in dims}, "issues": [], "headline": "fine"})
    assert P.parse_review(reply, "md", "workbook", bar=O._md_bar())["verdict"] == "sign_off"
    assert P.parse_review(reply, "md", "workbook")["verdict"] == "revise"        # the deck bar stays 8
    assert f"at least {P.DCF_BAR['overall']}" in P.system_prompt("md", "workbook", O._md_bar())


def test_the_builder_brief_comes_once_per_project_with_the_gate_bands(tmp_path, monkeypatch):
    from engines.valuation import gate as GT
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setattr(O, "_BRIEF_SEEN", set())
    monkeypatch.setattr(O, "_project", lambda: tmp_path)
    first = O._builder_brief_once()
    assert "BUILDER BRIEF" in first and f"{GT.EXIT_MULTIPLE[1]:g}x" in first and f"{GT.TV_SHARE[1]:.0%}" in first
    assert all(k in first for k in ("M23", "M35", "M36", "M40"))
    assert O._builder_brief_once() == ""


# ------------------------------------------------------------------------------------------------ LibreOffice recalc
def _fake_lo(monkeypatch, runs):
    from meshpool_harness import lo_run, lo_session, office_runtime
    monkeypatch.setenv("MH_CONVERT_CACHE", "0")
    monkeypatch.setattr(office_runtime, "find_soffice", lambda: sys.executable)
    monkeypatch.setattr(lo_session, "convert", lambda *a, **k: None)          # the kept LibreOffice is down
    monkeypatch.setattr(lo_run, "run_soffice", runs)


def test_a_one_off_recalc_that_exits_without_writing_is_tried_once_more(tmp_path, monkeypatch):
    from engines.sheets import qa
    book = tmp_path / "m.xlsx"
    book.write_bytes(b"book")
    calls = []

    def runs(cmd, timeout):
        calls.append(timeout)
        if len(calls) == 2:                                   # killed mid-save the first time: exit 0, no file
            (Path(cmd[cmd.index("--outdir") + 1]) / "m.xlsx").write_bytes(b"recalculated")
        return subprocess.CompletedProcess(cmd, 0, "", "SfxBaseModel::impl_store failed: 0" if len(calls) == 1 else "")
    _fake_lo(monkeypatch, runs)
    out = qa.recalc(str(book), str(tmp_path / "out"))
    assert Path(out).read_bytes() == b"recalculated" and len(calls) == 2
    assert calls[1] <= calls[0] <= qa.RECALC_TIMEOUT_S        # one deadline for every attempt


def test_a_recalc_that_never_writes_raises_and_the_deadline_is_shared(tmp_path, monkeypatch):
    from engines.sheets import qa
    from meshpool_harness.lo_run import RunFailed
    book = tmp_path / "m.xlsx"
    book.write_bytes(b"book")
    calls = []
    _fake_lo(monkeypatch, lambda cmd, timeout: calls.append(timeout) or subprocess.CompletedProcess(cmd, 0, "", ""))
    with pytest.raises(RunFailed):
        qa.recalc(str(book), str(tmp_path / "out"))
    assert len(calls) == 2                                    # once more, never a loop
    calls.clear()
    with pytest.raises(subprocess.TimeoutExpired):
        qa.recalc(str(book), str(tmp_path / "out2"), timeout=2)
    assert calls == []


def test_the_cover_edit_carries_the_grading_recalc_so_the_finish_gate_does_not_run_it_again(tmp_path, monkeypatch):
    import test_market_check as TM
    from openpyxl import load_workbook
    from engines.forge.common import convert_cached, convert_keep
    from engines.sheets import qa
    from engines.sheets import scanned as SN
    from meshpool_harness import office_runtime
    monkeypatch.setattr(office_runtime, "find_soffice", lambda: sys.executable)
    res = SN.build_dcf(TM._synth(), tmp_path / "dcf.xlsx", market={"country": "Egypt", "valuation_date": "2026-03-31"},
                       company="Synth Co")
    path = res["path"]
    graded = tmp_path / "graded.xlsx"                         # what the grading's recalculation left in the cache
    graded.write_bytes(Path(path).read_bytes())
    convert_keep(qa.recalc_key(path, sys.executable), graded)
    assert SN.cover_not_ready(path, ["Revenue grows at one rate"])
    got = tmp_path / "carried.xlsx"
    assert convert_cached(qa.recalc_key(path, sys.executable), got)     # the edited file's key: no new run
    texts = [load_workbook(got, data_only=True)["Cover"].cell(r, 3).value for r in range(8, 30)]
    assert "Revenue grows at one rate" in texts
