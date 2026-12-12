"""The research coverage benchmark (testkit/research_bench) as a regression gate, and the general sentence readers it
exercises. Offline: recorded search results and pages for companies across markets (US, UK, EU, Egypt, the GCC with a
lender, India, and a held-out Saudi case written after the fixes), no network, no model."""
import importlib.util
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

from engines.valuation import event_reader as ER  # noqa: E402

BENCH = APP.parent / "testkit" / "research_bench" / "run.py"


def _bench():
    spec = importlib.util.spec_from_file_location("research_bench_run", BENCH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_every_case_finds_its_facts_and_passes_nothing_wrong(tmp_path):
    B = _bench()
    rows = [B.run_case(p, tmp_path) for p in sorted((BENCH.parent / "cases").glob("*.json"))]
    assert len(rows) >= 6 and {r["case"].split("_")[0] for r in rows} >= {"us", "uk", "eu", "egx", "gcc", "in"}
    for r in rows:
        assert r["recall"] >= 80 and r["precision"] == 100, (r["case"], r["missed"], r["wrong"])
        assert r["dating"] >= 80 and r["sourcing"] >= 75, (r["case"], r["notes"])
    assert sum(r["score"] for r in rows) / len(rows) >= 95


def test_events_read_in_any_currency_and_phrasing():
    def one(s, co):
        return [(e["type"], e["entity"], e.get("stake_after"), e.get("amount_m") or e.get("consideration_m"), e.get("currency"))
                for e in ER.read_events(s, co)]
    assert one("Acme has completed the acquisition of 100% of Widget plc for £3.3 billion.", "Acme") == \
        [("acquisition", "Widget plc", 1.0, 3300.0, "GBP")]
    assert one("Acme agreed to acquire up to 60% of Beta Bank, a lender, for about $3.0 billion.", "Acme Holdings") == \
        [("acquisition", "Beta Bank", 0.6, 3000.0, "USD")]
    assert one("Acme has taken a 10% stake in Gamma Motors, the engine venture.", "Acme")[0][:3] == ("associate", "Gamma Motors", 0.1)
    assert one("Acme has completed the sale of Acme Spain to Delta plc for an enterprise value of €5.0 billion.", "Acme Group")[0][:2] \
        == ("disposal", "Acme Spain")
    assert one("Acme issued EUR 2.5 billion of bonds to refinance the bridge loan.", "Acme")[0] == \
        ("financing", "bonds", None, 2500.0, "EUR")
    assert one("Acme will acquire a 90.5% stake in Zeta Private Limited (Zed) for Rs 2,955 crore.", "Acme")[0][3:] == (29550.0, "INR")
    assert one("Acme will return up to €4.0 billion to shareholders through share buybacks.", "Acme")[0][:2] == ("other", "Share buyback")
    assert one("Acme owns 51% of AcmeThree and Omega owns 49%.", "Acme")[0][:3] == ("subsidiary", "AcmeThree", 0.51)
    assert one("Omega Airline agreed to acquire 65 Boeing aircraft.", "Omega Bank") == []          # no named stake or firm


def test_drivers_read_for_retailers_lenders_and_regulated_prices():
    def kinds(s):
        return [(d["kind"], d.get("growth", d.get("value"))) for d in ER.read_drivers(s)]
    assert kinds("Comparable sales for fiscal 2024 decreased 1.8%.") == [("like_for_like", -0.018)]
    assert kinds("The bank's net interest margin was 3.53% in the first nine months.") == [("price", 0.0353)]
    assert kinds("Gross loans grew 15% in the first nine months.") == [("volume", 0.15)]
    assert ("price", 0.05) in kinds("Following the reduction in GST rates from 18% to 5%, prices were reduced.")
    assert kinds("The lira's depreciation reduced reported revenue by 9%.") == [("fx", -0.09)]


def test_names_short_forms_and_namesakes():
    assert ER.mentions("Hindustan Unilever reported", "Hindustan Unilever") and ER.mentions("HUL reported", "Hindustan Unilever")
    assert not ER.mentions("Unilever completed a sale", "Hindustan Unilever")
    assert not ER.mentions("Emirates Airline ordered jets", "Emirates NBD")
    assert ER.mentions("Aramco completed a sukuk", "Saudi Aramco", short=("aramco",))
    assert ER.mentions("Nestle Nigeria raised prices", "Nestlé Nigeria")
    assert ER.namesake("Vodafone Idea raised funds. Vodafone Idea issued shares.", "Vodafone Group") == "Vodafone Idea"
    assert ER.namesake("Vodafone Group has completed the sale of Vodafone Spain.", "Vodafone Group") == ""
    assert ER.namesake("Edita takes a loan from IFC.", "Edita Food Industries") == ""
