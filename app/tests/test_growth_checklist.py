"""The growth-driver checklist: the same items for every company, each answered with dated, sourced findings or
"searched, not found" with the queries tried. Regression (Edita, Dec 2026): the research never found the Dislog buyout
of Edita Morocco (to 99.02%), the 49% Iraqi associate Tuama Jebur Abbas with its cake production, or the USD 25 m IFC
loan, so the model carried none of them. Offline: recorded pages and results, no network, no model."""
import datetime as dt
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

from engines.valuation import growth_checklist as GC  # noqa: E402
from engines.valuation import research_pack as RP  # noqa: E402

TODAY = dt.date(2026, 12, 11)
OWN = "https://www.edita.com.eg/news/edita-morocco-buyout"
PRESS = "https://www.just-food.com/news/edita-starts-cake-production-in-iraq"
LOAN = "https://app.dealroom.co/news/edita-takes-25m-ifc-loan"
OLD = "https://www.edita.com.eg/news/2017-new-plant"
PAGES = {
    OWN: {"text": "6 December 2026. Edita Food Industries completed the acquisition of Dislog Group's 20.35% stake in "
                  "Edita Food Industries Morocco, taking its ownership to 99.02%. Capex for 9M 2026 reached EGP 1.1 bn. "
                  "Export revenue rose 23.6% to EGP 673.6 m in 3Q 2026. Packs sold rose 18.5% while the average price "
                  "per pack rose 12.1%. The company expects revenue growth in the high teens in 2027.",
          "date": "2026-12-06", "tier": 1},
    PRESS: {"text": "15 March 2026. Edita holds a 49% stake in Tuama Jebur Abbas, its partner in Iraq. Local cake "
                    "production started in Iraq in March 2026.", "date": "2026-03-15", "tier": 3},
    LOAN: {"text": "10 December 2026. Edita signed a USD 25 m loan from IFC to double its Iraq food output.",
           "date": "2026-12-10", "tier": 3},
    OLD: {"text": "Edita inaugurated a new plant in Beni Suef in 2017, adding capacity for cakes.", "date": "2017-05-01",
          "tier": 1},
}


def _pack(country="EG", ticker="EFID.CA", company="Edita Food Industries S.A.E."):
    p = RP.Pack(company=company, ticker=ticker, country=country, currency="EGP")
    for u, pg in PAGES.items():
        p.keep_page(u, pg["text"], pg["date"], pg["tier"], "test", "")
    return p


def _items(ck):
    return {it["key"]: it for it in ck["items"]}


def test_every_item_is_searched_in_english_and_the_local_language():
    q = GC.plan(_pack())
    assert {k for k, _, _ in q} == set(GC.ORDER)
    assert all(any(k == kk and lang == "en" for kk, _, lang in q) for k in GC.ORDER)
    assert any(lang == "ar" for _, _, lang in q)                       # Egypt: Arabic too
    assert not any("S.A.E" in s for _, s, _ in q)                     # the name as the press writes it
    assert any(lang == "ticker" and "EGX:EFID" in s for _, s, lang in q)
    mx = GC.plan(_pack("MX", "BIMBOA.MX", "Grupo Bimbo, S.A.B. de C.V."))
    assert any(lang == "es" for _, _, lang in mx) and not any(lang == "ar" for _, _, lang in mx)
    us = GC.plan(_pack("US", "KHC", "The Kraft Heinz Company"))
    assert {lang for _, _, lang in us} <= {"en", "ticker"}


def test_the_partners_found_are_searched_by_name():
    q = GC.plan(_pack(), entities=["Tuama Jebur Abbas", "Dislog Group"])
    assert any('"Tuama Jebur Abbas"' in s for _, s, _ in q)
    assert any('"Dislog Group"' in s for _, s, _ in q)


def test_each_item_reads_its_own_sentences():
    cases = {
        "ownership": "The company completed the acquisition of a 20.35% stake, raising its ownership to 99.02%.",
        "ventures": "The group formed a joint venture with a local partner to enter the Iraqi market.",
        "capacity": "A new production line in Beni Suef adds 15% to cake capacity.",
        "capex": "Capital expenditure is planned at EGP 1.5 bn in 2027.",
        "guidance": "Management expects revenue growth in the high teens in 2027.",
        "segments": "Revenue in Morocco grew 31% to EGP 410 m.",
        "price_volume": "Volumes rose 8% while prices rose 12%.",
        "exports": "Export sales reached EGP 673.6 m.",
        "financing": "The company signed a USD 25 m loan from IFC.",
        "fx": "The devaluation of the pound raised input costs.",
        "regulatory": "The regulator approved a tariff increase of 50%.",
    }
    for k, s in cases.items():
        assert k in GC.items_of(s), (k, s, GC.items_of(s))
    assert GC.items_of("This release contains forward-looking statements about capex and guidance.") == []
    assert "segments" not in GC.items_of("Revenue by segment is shown below.")      # a segment line needs its figure


def test_the_checklist_is_built_from_the_pages_read():
    pack = _pack()
    q = GC.plan(pack)
    ck = GC.build(pack, [], TODAY, pages=pack.pages, queries=q)
    it = _items(ck)
    own = " ".join(f["text"] for f in it["ownership"]["findings"])
    assert "99.02%" in own and "Dislog" in own
    assert any("Tuama Jebur Abbas" in f["text"] for f in it["ventures"]["findings"])
    assert any("IFC" in f["text"] and f["date"] == "2026-12-10" and f["url"] == LOAN for f in it["financing"]["findings"])
    assert any("1.1 bn" in f["text"] for f in it["capex"]["findings"])
    assert any("673.6" in f["text"] for f in it["exports"]["findings"])
    assert any("12.1%" in f["text"] for f in it["price_volume"]["findings"])
    assert any("Iraq" in f["text"] for f in it["capacity"]["findings"])
    # outside the window: the 2017 plant is background, not a finding
    assert not any(f["url"] == OLD for i in ck["items"] for f in i["findings"])
    # nothing on it: searched, not found, with the queries tried
    reg = it["regulatory"]
    assert reg["status"] == "searched, not found" and reg["findings"] == [] and reg["queries"]
    for i in ck["items"]:
        for f in i["findings"]:
            assert f["date"] and f["url"], f


def test_the_checklist_reads_out_and_names_its_open_points():
    pack = _pack()
    ck = GC.build(pack, [], TODAY, pages=pack.pages, queries=GC.plan(pack))
    b = GC.brief(ck)
    assert "GROWTH-DRIVER CHECKLIST" in b and "99.02%" in b and "searched, not found" in b
    ops = GC.open_points(ck)
    assert any(o["item"] == "regulatory" for o in ops)
    assert not any(o["item"] == "ownership" for o in ops)
    md = "\n".join(GC.markdown(ck))
    assert "Growth-driver checklist" in md and "queries tried" in md


def test_the_names_of_partners_come_from_the_findings():
    pack = _pack()
    ck = GC.build(pack, [], TODAY, pages=pack.pages)
    rows = [f for i in ck["items"] for f in i["findings"]]
    names = GC.entities(pack, rows, limit=6)
    assert any(n.startswith("Dislog") for n in names), names
    assert not any("'s" in n or "’s" in n for n in names), names
    assert not any(n in ("Iraq", "Morocco", "Edita") for n in names), names


class _Client:
    def __init__(self, reply):
        self.reply, self.calls = reply, 0

    def chat(self, **kw):
        self.calls += 1
        return {"choices": [{"message": {"content": self.reply}}]}


def test_local_findings_get_an_english_gloss_in_one_call():
    ck = {"items": [{"key": "financing", "label": "x", "status": "found", "queries": [],
                     "findings": [{"text": "إيديتا توقع قرضا بقيمة 25 مليون دولار", "lang": "ar", "date": "2026-12-10",
                                   "url": "u", "publisher": "p"}]}]}
    c = _Client("1. Edita signs a USD 25 million loan")
    assert GC.gloss(_pack(), ck, c, ["m"]) == 1 and c.calls == 1
    assert ck["items"][0]["findings"][0]["en"] == "Edita signs a USD 25 million loan"
    assert GC.gloss(_pack(), ck, None, ["m"]) == 0                      # no model: the finding keeps its words


def test_the_pack_carries_the_checklist():
    sys.path.insert(0, str(APP / "tests"))
    import test_research_corporate as TC
    r = TC._run()
    ck = r.get("checklist") or {}
    assert [it["key"] for it in ck.get("items", [])] == list(GC.ORDER)
    found = {it["key"] for it in ck["items"] if it["findings"]}
    assert {"ownership", "ventures", "financing"} <= found, found


def test_the_build_lays_the_checklist_beside_the_model(tmp_path, monkeypatch):
    import copy
    import json

    from openpyxl import load_workbook

    from engines.sheets import scanned as SN
    sys.path.insert(0, str(APP / "tests"))
    import test_corporate_effects as TE
    for k, v in TE.ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    pack = _pack()
    ck = GC.compact(GC.build(pack, [], TODAY, pages=pack.pages, queries=GC.plan(pack)))
    json.dumps(ck)                                                   # it travels in handoff.json
    fin, probs = SN.financials_from_spec(copy.deepcopy(TE.SPEC), tmp_path / "e.json")
    assert fin, probs
    events = [{"type": "associate", "entity": "Tuama Jebur Abbas", "stake_after": 0.49, "date": "2026-03-15",
               "source": PRESS + ", 15 Mar 2026"}]
    m = {"country": "Egypt", "industry": "Food Processing", "market_price": 21.30,
         "answers": {"shares_outstanding_m": 2094.5, "corporate_events": events, "growth_checklist": ck,
                     "value_drivers": {"revenue": [{"name": "Packs sold", "kind": "volume", "growth": 0.185,
                                                    "source": OWN + ", 6 Dec 2026"}]}}}
    res = SN.build_dcf(fin, tmp_path / "Edita.xlsx", company="Edita", market=m)
    got = res["growth_checklist"]
    assert "ventures" in got["modelled"] and "Corporate events" in got["modelled"]["ventures"]
    assert "volume" in got["modelled"]["price_volume"]
    assert any(o.startswith(GC.label("exports")) and "673.6" in o for o in got["open_points"])   # found, not modelled
    assert any(o.startswith(GC.label("regulatory")) and "searched, not found" in o for o in got["open_points"])
    wb = load_workbook(res["path"])
    tab = " ".join(str(c.value) for row in wb["Growth drivers"].iter_rows() for c in row if c.value is not None)
    assert "99.02%" in tab and "searched, not found" in tab
    cover = " ".join(str(c.value) for row in wb["Cover"].iter_rows() for c in row if c.value is not None)
    assert "Growth-driver checklist" in cover and GC.label("exports") in cover
    assert "Growth-driver checklist, named open points" in (res["market"].get("text") or "")
