"""Peer comparison facts are computed in code from cited facts (engines/forge/peers.py)."""
from engines.forge import peers as P


def _co(name, tick, price, shares, ocf, capex, rev, oi, ytd=False):
    per = "for the period 2026-02-01 to 2026-10-31" if ytd else "for the period 2025-02-01 to 2026-01-31"
    mk = lambda i, label, v, ann=True, t="": {"id": f"{tick}{i}", "company": name, "label": label, "value": v,
                                              "annual": ann, "text": f"{name} {label} {v} {t}"}
    return [mk(1, "share price", price), mk(2, "shares outstanding", shares),
            mk(3, "operating cash flow", ocf, not ytd, per), mk(4, "capital expenditure", capex, not ytd, per),
            mk(5, "revenue", rev, not ytd, per), mk(6, "operating income", oi, not ytd, per)]


FACTS = (_co("Subj Inc", "SUB", 100, 1e9, 4e9, 1e9, 10e9, 2e9) + _co("Peer A", "PA", 100, 1e9, 3e9, 1e9, 10e9, 3e9)
         + _co("Peer B", "PB", 50, 1e9, 2e9, 1e9, 8e9, 2e9) + _co("Peer C", "PC", 80, 1e9, 2e9, 0, 5e9, 1e9))


def test_metrics_and_gap_to_median():
    out = P.comparison_facts("Subj", FACTS, 100)
    by = {(f["company"], f["label"]): f for f in out}
    assert abs(by[("Subj Inc", "price / FCF")]["value"] - 100 / 3) < 1e-6
    gap = by[("Subj Inc", "price / FCF vs peer median")]
    assert "peer median" in gap["text"] and "discount" in gap["text"] and gap["value"] < 0
    assert all(f["derived"] and "computed:" in f["text"] for f in out)
    ids = [f["id"] for f in out]
    assert len(ids) == len(set(ids)) and ids[0] == "F100"


def test_nine_month_flows_are_scaled_and_said_so():
    f = _co("Subj Inc", "SUB", 100, 1e9, 3e9, 0.75e9, 8e9, 2e9, ytd=True) + FACTS[6:]
    out = P.comparison_facts("Subj", f, 1)
    t = next(x["text"] for x in out if x["company"] == "Subj Inc" and x["label"] == "price / FCF")
    assert "scaled to a year" in t


def test_no_peers_no_comparison():
    out = P.comparison_facts("Subj", _co("Subj Inc", "SUB", 100, 1e9, 4e9, 1e9, 10e9, 2e9), 1)
    assert not [f for f in out if "peer median" in f["label"]]


def test_peer_facts_drops_unknown_tickers_and_never_trusts_the_model_for_numbers():
    ask = lambda s, u: {"peers": [{"name": "Peer A", "ticker": "pa"}, {"name": "Ghost", "ticker": "ZZZZ"},
                                  {"name": "Subj", "ticker": "SUB"}]}
    book = {"PA": _co("Peer A", "PA", 100, 1e9, 3e9, 1e9, 10e9, 3e9)}
    xb = lambda names, no, **k: [dict(f) for f in book.get(names[0], [])]
    mk = lambda tics, no, rates=False: []
    new, used = P.peer_facts("Subj", _co("Subj Inc", "SUB", 100, 1e9, 4e9, 1e9, 10e9, 2e9), ask, 50, xbrl=xb, mkt=mk)
    assert [u["ticker"] for u in used] == ["PA"]
    assert [f["id"] for f in new][0] == "F50"


def test_workbook_facts_quote_the_named_cells():
    got = {"wacc": {"value": 0.0957, "text": "9.6%", "cell": "dcf_wacc"},
           "per_share": {"value": 241.0, "text": "241.00", "cell": "dcf_per_share"}}
    out = P.workbook_facts("x.xlsx", 7, dcf_facts=lambda p: got)
    assert [f["id"] for f in out] == ["F7", "F8"] and "9.6%" in out[1]["text"] and "dcf_wacc" in out[1]["text"]
    assert P.workbook_facts("x.xlsx", 1, dcf_facts=lambda p: 1 / 0) == []


def test_four_peers_add_the_median_without_the_outliers():
    f = FACTS + _co("Peer D", "PD", 400, 1e9, 2e9, 0, 5e9, 1e9)
    out = P.comparison_facts("Subj", f, 1)
    w = next(x for x in out if x["label"] == "price / FCF vs peer median without outliers")
    assert "highest" in w["text"] and "lowest" in w["text"]
    assert not any(x["label"].endswith("without outliers") for x in P.comparison_facts("Subj", FACTS, 1))
