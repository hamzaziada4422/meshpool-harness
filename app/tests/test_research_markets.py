"""Market data in place of the Egypt-only defaults: the name searches quote, the exchange and languages of any market,
an event's country by name or adjective. No network."""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engines.valuation import corporate_events as CE  # noqa: E402
from engines.valuation import markets as MK  # noqa: E402
from engines.valuation import research_pack as RP  # noqa: E402


def test_search_name_drops_the_legal_form():
    assert MK.search_name("Edita Food Industries S.A.E.") == "Edita Food Industries"
    assert MK.search_name("Grupo Bimbo, S.A.B. de C.V.") == "Grupo Bimbo"
    assert MK.search_name("MTN Nigeria Communications Plc") == "MTN Nigeria Communications"
    assert MK.search_name("Danone S.A.") == "Danone"
    assert MK.search_name("Kraft Heinz Co") == "Kraft Heinz"
    assert MK.search_name("Almarai Company") == "Almarai"


def test_the_research_quotes_the_name_without_its_legal_form():
    """Edita real-model run, Dec 2026: the model passed "Edita Food Industries S.A.E." and every corporate search quoted
    it, so no corporate event was found."""
    asked = []

    def search(q, n=8):
        asked.append(q)
        return []
    src = RP.Sources(search=search, fetch=lambda *a, **k: {"text": ""}, news=lambda q, n=12: asked.append(q) or [],
                     sec_json=lambda *a: {}, locate=lambda *a, **k: {})
    RP.build("Edita Food Industries S.A.E.", ticker="EFID", country="Egypt", currency="EGP", sources=src,
             today=dt.date(2026, 12, 11), deadline_s=20)
    assert any(q.startswith('"Edita Food Industries" acquisition') for q in asked)
    assert not any("S.A.E" in q for q in asked)


def test_markets_for_any_country():
    assert RP.listing("BIMBOA", "Mexico") == ("BIMBOA", "BMV", ["BMV:BIMBOA", "BIMBOA.MX"])
    assert RP.listing("BN", "France") == ("BN", "EPA", ["EPA:BN", "BN.PA"])
    assert RP.listing("MTNN", "Nigeria")[2] == ["NGX:MTNN", "MTNN.LG"]
    assert RP.listing("EFID.CA", "EG") == ("EFID", "EGX", ["EGX:EFID", "EFID.CA"])        # Egypt as before
    assert MK.market("Morocco")["langs"] == ["fr", "ar"] and MK.market("Nigeria")["langs"] == []
    assert not MK.market("Atlantis")["known"]


def test_broker_searches_use_the_market_language_not_named_brokers():
    asked = []

    def search(q, n=8):
        asked.append(q)
        return []
    src = RP.Sources(search=search, fetch=lambda *a, **k: {"text": ""}, news=lambda q, n=12: [], sec_json=lambda *a: {},
                     locate=lambda *a, **k: {})
    for name, country, word in (("Juhayna Food Industries", "Egypt", "السعر المستهدف"), ("Grupo Bimbo", "Mexico", "precio objetivo")):
        asked.clear()
        p = RP.Pack(company=name, ticker="X", country=country, currency="")
        RP.collect_analysts(p, src, dt.date(2026, 12, 11))
        assert any(word in q for q in asked), asked
        assert not any("Naeem" in q or "Beltone" in q for q in asked)


def test_country_of_an_event_by_name_or_adjective_in_any_market():
    assert MK.country_in("a 49% stake in an Iraqi snacks maker") == "Iraq"
    assert MK.country_in("its Moroccan subsidiary") == "Morocco"
    assert MK.country_in("entered the Kenyan market") == "Kenya"
    assert MK.country_in("Egypt's Edita starts production in Iraq", besides="Egypt") == "Iraq"
    ev = CE.read_text("Edita holds a 49% stake in Tuama Jebur Abbas, an Iraqi snacks maker.", "x" * 20, "2026-03-15")
    assert ev and ev[0]["country"] == "Iraq"
    ev = CE.read_text("The group holds a 60% stake in Nuevo Pan, a Peruvian bakery.", "x" * 20, "2026-03-15")
    assert ev and ev[0]["country"] == "Peru"
