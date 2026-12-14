"""The research pack's corporate-structure-and-events search: acquisitions, stake increases and buyouts, associates and
joint ventures, new plants and material financing of the last 24 months, found by the research and passed to the DCF
in answers.corporate_events with their date and source. Regression (Edita, Dec 2026): the research never found the
Moroccan minority buyout (to 99.02%, 3 Dec 2026), the 49% Iraqi associate Tuama Jebur Abbas or the USD 25 m IFC loan,
so the build's bridge left them out. Offline: recorded search results and page texts
(tests/fixtures/edita_corporate_search.json), no network, no model."""
import copy
import datetime as dt
import json
import sys
from pathlib import Path

from openpyxl import load_workbook

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

from engines.sheets import scanned as SN  # noqa: E402
from engines.valuation import corporate_events as CE  # noqa: E402
from engines.valuation import research_pack as RP  # noqa: E402
from engines.valuation import value_drivers as VD  # noqa: E402

FX = Path(__file__).parent / "fixtures"
REC = json.loads((FX / "edita_corporate_search.json").read_text())
RESULTS = json.loads((FX / "egx" / "edita_results_center.json").read_text())["links"]
SPEC = json.loads((FX / "edita_spec.json").read_text())
TODAY = dt.date(2026, 12, 11)
ENV = {"MH_NO_INTERNET": "1", "MH_VALUATION_LIVE": "0", "MH_VALUATION_ANALYST": "0", "MH_VALUATION_AUTOPILOT": "0",
       "MH_VALUATION_REVIEW": "0", "MH_VALUATION_GUIDANCE": "0", "MH_VALUATION_TARGETS": "0", "MH_DOC_CACHE": "0",
       "MESHPOOL_API_KEY": "x"}


def _sources(asked=None):
    def search(q, n=8):
        if asked is not None:
            asked.append(q)
        for blk in REC["search"]:
            if any(w.lower() in q.lower() for w in blk["when"]):
                return blk["results"]
        return []

    def fetch(url, *a, **k):
        if url == "https://stockanalysis.com/quote/egx/EFID/company/":     # the profile page names the website
            return {"text": "Website | [edita.com.eg](https://ir.edita.com.eg/)"}
        if url == "https://ir.edita.com.eg/en/results-center":
            return {"text": "Results Center", "links": RESULTS}
        if url in REC["pages"]:
            return dict(REC["pages"][url])
        if "irfiles.technologyverse.com" in url:                    # the financial statements: their ownership note
            return {"text": REC["filing_note"]}
        return {"text": ""}
    boom = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("not used"))  # noqa: E731
    return RP.Sources(search=search, fetch=fetch, news=lambda q, n=12: REC["news"], sec_json=boom, locate=boom)


def _run(asked=None, **kw):
    return RP.run("Edita Food Industries", ticker="EFID.CA", country="EG", currency="EGP", sources=_sources(asked),
                  today=TODAY, **kw)


def test_edita_corporate_actions_reach_answers_and_the_events_tab(tmp_path, monkeypatch):
    asked = []
    r = _run(asked, out_dir=str(tmp_path / "research"))
    found = (r["answers"] or {}).get("corporate_events")
    assert found, f"no corporate events in the research answers: {r['gaps']}"
    assert any("EGX:EFID" in q for q in asked)                      # searched by the exchange-qualified ticker too
    for it in found:                                                 # every item: a date and a source with its page
        assert it["date"] and "https://" in it["source"]
    ev, why = CE.clean(found)
    assert not why, why
    by = {(e["type"], e["entity"]): e for e in CE.merge(ev)}
    mor = by[("minority_buyout", "Edita Food Industries Morocco")]
    assert mor["stake_after"] == 0.9902 and mor["date"] == "2026-12-03"
    assert "edita.com.eg" in mor["source"] and "zawya.com" in mor["source"]       # the release first, the wire beside it
    assert "78.67%" in mor["source"]                                 # the latest filing's ownership note, cross-checked
    iraq = by[("associate", "Tuama Jebur Abbas")]
    assert iraq["stake_after"] == 0.49 and iraq["country"] == "Iraq" and "just-food.com" in iraq["source"]
    assert any(e["type"] == "financing" and e["entity"] == "IFC" and e["amount_m"] == 25 for e in ev)
    # what the filters set aside: another company, another listing, a community page, an undated page, a 2023 release
    assert not any("Rival Snacks" in e["entity"] for e in ev)
    tried = json.loads(Path(r["paths"]["json"]).read_text())["tried"]
    why_not = " ".join(f"{d} {o}" for n, d, o in tried if n == "corporate:rejected")
    for frag in ("marketbeat.com/stocks/NYSE/ED", "simplywall.st/community", "our-story", "new-production-line-2023"):
        assert frag in why_not, frag
    # the value driver quoted beside the events
    vd, _ = VD.clean(r["answers"]["value_drivers"])
    assert any(d["kind"] == "volume" and d["growth"] == 0.12 for d in vd["revenue"])

    # the DCF models them with no model help: the Corporate events tab names the buyout and the associate
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    spec = copy.deepcopy(SPEC)
    spec["years"]["2025"]["nci"] = 85.0                              # minorities in equity (test data)
    fin, probs = SN.financials_from_spec(spec, tmp_path / "e.json")
    assert fin, probs
    m = {"country": "Egypt", "industry": "Food Processing", "market_price": 21.30,
         "answers": {"shares_outstanding_m": 2094.5, "corporate_events": found}}
    res = SN.build_dcf(fin, tmp_path / "EditaResearched.xlsx", company="Edita", market=m)
    lines = {x["type"]: x for x in res["corporate_events"]["lines"]}
    assert lines["minority_buyout"]["nci_frac"] > 0.9 and "Tuama Jebur Abbas" in lines["associate"]["open"]
    wb = load_workbook(res["path"])
    tab = " ".join(str(c.value) for row in wb["Corporate events"].iter_rows() for c in row if c.value is not None)
    assert "Edita Food Industries Morocco" in tab and "Tuama Jebur Abbas" in tab


def test_events_found_are_dated_inside_24_months_and_the_pack_says_so():
    p = RP.build("Edita Food Industries", ticker="EFID.CA", country="EG", currency="EGP", sources=_sources(), today=TODAY)
    facts = [f for f in p.get("corporate_events") if f.kind != "filing_note"]
    assert facts and all(f.date >= "2024-12-11" and f.url for f in facts)
    assert {f.tier for f in facts if "edita.com.eg" in f.url} == {1}
    assert "Corporate structure and events" in p.to_markdown()
    # a year later the March 2026 release is still inside the window, a 2023 one never is
    later = RP.build("Edita Food Industries", ticker="EFID.CA", country="EG", currency="EGP", sources=_sources(),
                     today=dt.date(2028, 6, 30))
    assert not any("Tuama" in f.quote for f in later.get("corporate_events"))
    assert any("outside the last 2 years" in o for _, _, o in later.tried)


def test_no_events_found_is_a_gap_not_a_silence():
    boom = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("search is down"))  # noqa: E731
    src = RP.Sources(search=lambda q, n=8: [], fetch=lambda u, *a, **k: {"text": ""}, news=lambda q, n=12: [],
                     sec_json=boom, locate=boom)
    r = RP.run("Edita Food Industries", ticker="EFID.CA", country="EG", currency="EGP", sources=src, today=TODAY)
    assert "corporate_events" not in (r["answers"] or {})
    assert any(g["section"] == "corporate_events" for g in r["gaps"])


def test_the_turn_budget_caps_the_research(monkeypatch):
    monkeypatch.setenv("MH_RESEARCH_TURN_S", "40")
    import concurrent.futures as cf
    seen, real = {}, cf.wait

    def spy(fs, timeout=None, **k):
        seen.setdefault("t", timeout)
        return real(fs, timeout=timeout, **k)
    monkeypatch.setattr(cf, "wait", spy)
    RP.build("Edita Food Industries", ticker="EFID.CA", country="EG", currency="EGP", sources=_sources(), today=TODAY,
             deadline_s=85)
    assert seen and seen["t"] is not None and seen["t"] <= 25.0 + 1e-6


def test_the_build_adds_the_researched_events_beside_the_models_own():
    from meshpool_harness.agent import office_mcp_server as S
    mine = {"corporate_events": [{"text": "Edita holds a 49% stake in Tuama Jebur Abbas.", "source": "just-food, 15 Mar 2026",
                                  "date": "2026-03-15"}],
            "value_drivers": {"revenue": [{"name": "Volume", "kind": "volume", "growth": 0.05, "source": "my note, 2026"}]},
            "terminal_growth": 0.08}
    pack = {"corporate_events": [{"text": "Edita holds a 49% stake in Tuama Jebur Abbas.", "source": "x" * 20, "date": "2026-03-15"},
                                 {"text": "Edita takes a $25M loan from IFC.", "source": "y" * 20, "date": "2026-12-10"}],
            "value_drivers": {"revenue": [{"name": "Volume", "kind": "volume", "growth": 0.12, "source": "z" * 20}],
                              "cost": [{"name": "Wheat", "kind": "input", "value": 0.2, "source": "w" * 20}]},
            "terminal_growth": 0.05, "market_growth": 0.07}
    got = S._fill_from_pack(copy.deepcopy(mine), pack)
    assert [x["text"] for x in got["corporate_events"]] == ["Edita holds a 49% stake in Tuama Jebur Abbas.",
                                                            "Edita takes a $25M loan from IFC."]
    assert got["value_drivers"]["revenue"] == mine["value_drivers"]["revenue"] and got["value_drivers"]["cost"]
    assert got["terminal_growth"] == 0.08 and got["market_growth"] == 0.07              # the model's own figure wins
