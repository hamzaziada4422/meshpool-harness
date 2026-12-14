"""Deep research uses the searches the model wrote. EGX run, Dec 2026: web_research(deep=true) on "Oriental Weavers beta
and peer comparison carpet flooring manufacturers EV/EBITDA P/E multiples" with four focused queries and no
sub-questions ran as one sub-question built from the whole question's keywords; the queries were never searched, the
follow-up rounds were narrowed by audit-report boilerplate ("An Egyptian Joint Stock", "Review Engagements"), and it
answered 0 of 1. No network, no model."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from meshpool_harness import web as W  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402

Q = "Oriental Weavers beta and peer comparison carpet flooring manufacturers EV/EBITDA P/E multiples"
QUERIES = ["Oriental Weavers ORWE beta levered", "carpet flooring manufacturers EV/EBITDA multiple 2026 Mohawk Interface",
           "home furnishings textile peers P/E multiple Egypt 2026", "Oriental Weavers dividend yield P/E ratio 2026"]
PAGES = {
    "beta": "Oriental Weavers (ORWE) levered beta is 0.84 against the EGX30 over five years, as of 2026-11-30.",
    "mohawk": "Carpet and flooring manufacturers trade at 7.9x EV/EBITDA in 2026: Mohawk 7.1x, Interface 9.0x.",
    "textile": "Home furnishings and textile peers in Egypt trade at a P/E multiple of 9.5x for 2026.",
    "dividend": "Oriental Weavers dividend yield is 6.1% and its P/E ratio 8.2x for 2026.",
}


@pytest.fixture
def quiet(monkeypatch):
    monkeypatch.setattr(W, "_vendor_figures", lambda q: (None, ""))
    from meshpool_harness import open_data
    monkeypatch.setattr(open_data, "wants_series", lambda q: False)
    monkeypatch.setattr(open_data, "is_macro", lambda q: False)
    monkeypatch.setattr(W, "_save_ledger", lambda q, st: "ledger")


def _web(monkeypatch):
    searched = []

    def search(q, n=8, recency="", region="", site=""):
        searched.append(q)
        low = q.lower()
        key = next((k for k in PAGES if k in low), "")
        if not key:          # the whole question's keywords: annual reports and their audit boilerplate, no answer
            return [{"title": "Oriental Weavers Carpets Company An Egyptian Joint Stock Company Review Engagements",
                     "url": f"https://filings{len(searched)}.example.com/ar.pdf", "snippet": "An Egyptian Joint Stock"}]
        return [{"title": q, "url": f"https://{key}-{s}.example.{s}/p", "snippet": ""} for s in ("com", "org")]

    def fetch(u, refresh=False):
        key = next((k for k in PAGES if f"//{k}-" in u), "")
        return {"url": u, "title": u, "date": "2026-11-30", "via": "",
                "text": PAGES[key] if key else "Report on Review Engagements of an Egyptian Joint Stock company."}
    monkeypatch.setattr(W, "search", search)
    monkeypatch.setattr(W, "fetch", fetch)
    return searched


def test_with_no_subquestions_the_models_queries_are_the_subquestions(monkeypatch, quiet):
    searched = _web(monkeypatch)
    out = W.deep_research(Q, None, budget_s=30, queries=QUERIES)
    assert all(q in searched for q in QUERIES)                  # each focused search the model wrote was run
    assert "4 have at least one answering source" in out and "0.84" in out and "7.9x" in out
    assert not any("Joint Stock" in q or "Engagements" in q for q in searched)


def test_queries_given_with_subquestions_are_searched_for_the_one_they_fit(monkeypatch, quiet):
    searched = _web(monkeypatch)
    subs = ["What is Oriental Weavers' levered beta?", "What EV/EBITDA multiple do carpet flooring manufacturers trade at?"]
    out = W.deep_research(Q, subs, budget_s=30, queries=QUERIES[:2])
    assert QUERIES[0] in searched and QUERIES[1] in searched
    assert W._given_queries(subs, QUERIES[:2]) == {0: [QUERIES[0]], 1: [QUERIES[1]]}
    assert "0.84" in out and "7.9x" in out


def test_follow_up_searches_are_not_narrowed_by_statement_boilerplate():
    texts = ["Oriental Weavers Carpets Company An Egyptian Joint Stock Company. Report on Review Engagements",
             "An Egyptian Joint Stock Company, Review Engagements 2410, Mohawk Industries",
             "Mohawk Industries and Interface lead flooring"]
    ents = W._entities(texts, "oriental weavers")
    assert "Mohawk Industries" in ents
    assert not any("Joint Stock" in e or "Engagements" in e for e in ents)


def test_the_agent_passes_its_queries_to_deep_research(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setenv("MH_AGENT_V3", "1")
    a = core.Agent(str(tmp_path), mode="auto")
    got = {}

    def deep(question, subquestions=None, max_rounds=3, max_sources=8, recency="", budget_s=None, on_step=None,
             queries=None):
        got.update(question=question, queries=queries)
        return "Deep research on: " + question
    monkeypatch.setattr(W, "deep_research", deep)
    call = {"id": "c1", "type": "function", "function": {"name": "web_research", "arguments": json.dumps(
        {"question": Q, "deep": True, "queries": QUERIES})}}
    seq = [{"role": "assistant", "content": "", "tool_calls": [call]}, {"role": "assistant", "content": "done"}]
    a._post = lambda base, key, body, stream: ({"choices": [{"message": seq.pop(0), "finish_reason": "stop"}],
                                                "usage": {}}, False)
    assert a.send("peers and beta") == "done"
    assert got == {"question": Q, "queries": QUERIES}
