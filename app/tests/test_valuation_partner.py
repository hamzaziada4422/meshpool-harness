"""The partner loop: the model reads the gate and the questions, researches facts (kept only with a verified quote)
and answers judgements (bounded, labelled), then rebuilds. A mock client and a mock web stand in for the model and the
internet; the gate that scores each round is the real one."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engines.valuation import partner as PT  # noqa: E402

import datetime as _dt  # noqa: E402
YR = _dt.date.today().year


class Client:
    """Answers the plan with research for the local yield and a judgement on working capital; extracts the yield."""
    def __init__(self, nwc=0.30, quote=f"The 10-year Egyptian government bond yield was 21.4% on 1 December {YR}."):
        self.nwc, self.quote, self.calls = nwc, quote, []

    def chat(self, model, messages, task_id="", **kw):
        self.calls.append(task_id)
        if task_id == "dcf_partner_plan":
            body = {"research": [{"key": "local_yield", "query": "Egypt 10-year government bond yield"}],
                    "judgements": {"nwc_long_run": {"value": self.nwc, "why": "Inventory fell from 47% to 38% of "
                                                    "sales in a year; its best recent level and the peers' point lower."}},
                    "note": "find today's rate, and set the working capital level the business has shown it can reach"}
        else:
            body = {"value": 21.4, "quote": self.quote, "date": f"1 December {YR}"}
        return {"choices": [{"message": {"content": json.dumps(body)}}]}


PAGE = f"Markets: The 10-year Egyptian government bond yield was 21.4% on 1 December {YR}. Bills were steady."


def _web(page=PAGE):
    return (lambda q, n=8: [{"url": "https://example.org/egypt-bonds"}]), (lambda u: {"text": page})


def _build_fn(tmp_path):
    import test_market_check as T
    from engines.sheets import scanned as SN

    def build(ans):
        return SN.build_dcf(T._orwe_full(), tmp_path / "p.xlsx",
                            market={"market_price": 27.5, "country": "Egypt", "industry": "Furn/Home Furnishings",
                                    "valuation_date": "2026-12-04",
                                    "answers": {"revenue_mix": {"Egypt": 0.36, "Europe": 0.64}, **ans}})
    return build


def test_the_model_researches_a_fact_and_judges_a_question_then_the_real_gate_scores_it(tmp_path):
    search, fetch = _web()
    res, log = PT.run(_build_fn(tmp_path), Client(), company="Oriental Weavers", search=search, fetch=fetch)
    by = res["partner"]["by_model"]
    assert by["local_yield"]["how"] == "found" and "example.org" in by["local_yield"]["source"]
    assert by["nwc_long_run"]["how"] == "judgement" and "Inventory" in by["nwc_long_run"]["why"]
    assert res["partner"]["answers"]["local_yield"] == pytest.approx(0.214)
    assert log and log[0]["added"]
    codes = {r["code"] for r in res["gate"]["review"]}
    assert {"model_found", "model_judgement"} <= codes          # on the record, for the user to confirm
    assert res["market"]["ctx"]["params"].nwc_end == pytest.approx(0.30)   # the rebuild used the model's judgement


def test_a_number_the_page_does_not_say_is_not_kept(tmp_path):
    search, fetch = _web("Markets were quiet today. No yields were published.")
    got = PT.research("local_yield", "Egypt 10-year yield", Client(), "Oriental Weavers", search, fetch)
    assert got is None


def test_a_judgement_outside_what_the_business_can_reach_is_refused(tmp_path):
    search, fetch = _web()
    res, _ = PT.run(_build_fn(tmp_path), Client(nwc=0.01), company="Oriental Weavers", search=search, fetch=fetch)
    assert "nwc_long_run" not in res["partner"]["by_model"]       # 1% from 45%: not a level it can plausibly reach


def test_labels_say_who_answered():
    ans = {"_by_model": {"local_yield": {"how": "found", "source": "https://www.example.org/x", "date": "2026-12-01"},
                         "nwc_long_run": {"how": "judgement", "why": "best recent level"}}}
    assert PT.label("local_yield", ans) == "Found by the model: example.org, 2026-12-01"
    assert PT.label("nwc_long_run", ans).startswith("The model's judgement")
    assert PT.label("debt_m", ans) == "Given by the user"
    assert PT.label("debt_m", {"debt_m_source": "10-K note 9, borrowings 4,703, Jan 2026"}).startswith("Given by the user, sourced: 10-K")


def test_an_amount_in_thousands_is_not_taken_as_millions_and_a_yield_must_be_this_countrys():
    assert not PT._right_kind("dividends_since_m", "dividends of EGP 1,404 thousand were paid", "https://x.org", (), "",
                              1404.0)
    assert PT._right_kind("dividends_since_m", "dividends of EGP 1.404 billion were paid", "https://x.org", (), "", 1404.0)
    assert not PT._right_kind("local_yield", "The US 10-year Treasury yield was 4.3% in 2026", "https://x.org",
                              ("EGP", "Egypt"), "2026-12-01", 4.3)
    import datetime as dt
    yr = str(dt.date.today().year)
    assert PT._right_kind("local_yield", f"Egypt's 10-year bond yield was 21.4% on 1 December {yr}", "https://x.org",
                          ("EGP", "Egypt"), "", 21.4)
