"""The valuation source registry (engines/valuation/sources.yaml): the file is consistent, the blocklist holds, regions
reorder sources, and fetched figures are graded by tier, freshness and corroboration. No network."""
import datetime as dt
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engines.valuation import registry as R  # noqa: E402
from engines.valuation.records import Confidence, Figure, Severity, SourceRef  # noqa: E402

TODAY = dt.date(2026, 12, 5)


@pytest.fixture(scope="module")
def reg():
    return R.load()


def test_bundled_registry_is_consistent(reg):
    assert reg.validate() == []
    assert reg.version


def test_every_assumption_input_is_in_the_registry(reg):
    from engines.valuation.engine import ASSUMPTION_KEYS
    for key, (_, inputs, _) in ASSUMPTION_KEYS.items():
        for i in inputs:
            assert i in reg.inputs, f"{key} needs registry input {i}"


@pytest.mark.parametrize("url", ["https://en.wikipedia.org/wiki/Oriental_Weavers", "https://ar.wikipedia.org/x",
                                 "https://www.investopedia.com/terms/w/wacc.asp", "https://someone.medium.com/post",
                                 "https://www.reddit.com/r/egx", "https://seekingalpha.com/article/1"])
def test_blocklist(reg, url):
    assert reg.is_blocked(url)


def test_no_trusted_source_on_a_blocked_domain(reg):
    for s in reg.sources.values():
        for d in s.domains:
            assert reg.classify("https://" + d + "/x").status != "blocked", (s.id, d)


def test_domain_matching_is_by_label(reg):
    assert reg.classify("https://notwikipedia.org/x").status == "unlisted"
    assert reg.classify("https://www.argaam.com/en/article").source_id == "argaam"
    assert reg.classify("https://www.tradingeconomics.com/egypt/bond-yield").status == "cross_check"


def test_classify_prefers_the_lower_tier(reg):
    v = reg.classify("https://www.cbe.org.eg/en/auctions/egp-t-bonds")
    assert (v.status, v.source_id, v.tier) == ("trusted", "cbe", 1)


def test_regions_reorder_sources(reg):
    eg = [s.id for s in reg.sources_for("risk_free_local", "Egypt")]
    sa = [s.id for s in reg.sources_for("risk_free_local", "SA")]
    other = [s.id for s in reg.sources_for("risk_free_local", "Morocco")]
    assert eg[0] == "cbe" and eg[-1] == "method_local_rf"
    assert sa[0] == "ndmc_saudi"
    assert other == ["method_local_rf"]
    assert reg.sources_for("historical_financials", "EG")[1].id == "egx_disclosures"


def test_paid_sources_are_disabled_and_skipped(reg):
    paid = [s for s in reg.sources.values() if s.access == "paid"]
    assert paid and all(not s.enabled for s in paid)
    for key in reg.inputs:
        assert not any(s.access == "paid" for s in reg.sources_for(key))


def _fig(sid, value=0.045, as_of="2026-12-03", url="", unit="pct"):
    return Figure(value=value, unit=unit, source=SourceRef(sid, url=url, as_of=as_of))


def test_grade_primary_fresh_is_high(reg):
    c, flags = reg.grade(_fig("us_treasury_par_curve", url="https://home.treasury.gov/x"), "risk_free_usd", TODAY)
    assert c == Confidence.HIGH and flags == []


def test_grade_stale_drops_a_level(reg):
    c, flags = reg.grade(_fig("us_treasury_par_curve", as_of="2026-10-01"), "risk_free_usd", TODAY)
    assert c == Confidence.MEDIUM and [f.code for f in flags] == ["stale"]


def test_grade_undated_is_flagged(reg):
    c, flags = reg.grade(_fig("fred", as_of=""), "risk_free_usd", TODAY)
    assert c == Confidence.LOW and "undated" in [f.code for f in flags]


def test_grade_alternate_corroborated_rises(reg):
    assert reg.grade(_fig("fred"), "risk_free_usd", TODAY)[0] == Confidence.MEDIUM
    assert reg.grade(_fig("fred"), "risk_free_usd", TODAY, corroborated=True)[0] == Confidence.HIGH


def test_grade_max_confidence_caps(reg):
    c, _ = reg.grade(_fig("yahoo_chart", value=41.2, unit="num", as_of="2026-12-04"), "market_price", TODAY,
                     corroborated=True)
    assert c == Confidence.MEDIUM


def test_grade_blocked_url_blocks(reg):
    c, flags = reg.grade(_fig("unlisted", url="https://en.wikipedia.org/wiki/Egypt"), "inflation", TODAY)
    assert c == Confidence.NONE and flags[0].severity == Severity.BLOCK and flags[0].code == "blocked_source"


def test_grade_cross_check_only_is_low(reg):
    c, flags = reg.grade(_fig("unlisted", url="https://tradingeconomics.com/egypt/bond-yield"), "risk_free_local", TODAY)
    assert c == Confidence.LOW and "cross_check_only" in [f.code for f in flags]


def test_grade_url_not_matching_its_source(reg):
    _, flags = reg.grade(_fig("cbe", url="https://www.argaam.com/x"), "risk_free_local", TODAY)
    assert "url_mismatch" in [f.code for f in flags]


def test_grade_disabled_source_blocks(reg):
    c, flags = reg.grade(_fig("bloomberg"), "market_price", TODAY)
    assert c == Confidence.NONE and flags[0].code == "disabled_source"


def test_admit_fills_tier(reg):
    fig, _ = reg.admit(_fig("damodaran_ctryprem", value=0.0971, as_of="2026-01-05"), "country_risk_premium", TODAY)
    assert fig.source.tier == 1 and fig.confidence == Confidence.HIGH


def test_corroborates_needs_independent_sources(reg):
    a = _fig("us_treasury_par_curve", 0.0507, url="https://home.treasury.gov/a")
    assert reg.corroborates(a, _fig("fred", 0.0505, url="https://fred.stlouisfed.org/series/DGS10"))
    assert not reg.corroborates(a, _fig("us_treasury_par_curve", 0.0507, url="https://home.treasury.gov/b"))
    assert not reg.corroborates(a, _fig("fred", 0.07))


def test_validate_catches_mistakes(tmp_path):
    data = yaml.safe_load(R.DEFAULT_PATH.read_text(encoding="utf-8"))
    data["inputs"]["risk_free_usd"]["primary"].append("no_such_source")
    data["sources"]["argaam"]["domains"].append("wikipedia.org")
    data["sources"]["bloomberg"]["enabled"] = True
    data["inputs"]["inflation"]["regions"]["Egypt"] = {"primary": ["imf_weo"]}
    p = tmp_path / "s.yaml"
    p.write_text(yaml.safe_dump(data), encoding="utf-8")
    problems = " | ".join(R.load(p).validate())
    assert "no_such_source" in problems
    assert "wikipedia.org, which is on the blocklist" in problems
    assert "paid and enabled" in problems
    assert "ISO 3166" in problems


def test_country_code():
    assert R.country_code("Egypt") == "EG" and R.country_code("ksa") == "SA" and R.country_code("ae") == "AE"
    assert R.country_code("Atlantis") == ""
