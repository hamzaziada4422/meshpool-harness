"""Research that fits a DCF and memo turn (EGX real-model run, Dec 11: five deep web_research calls one after another,
110-240 s each, took 14 of the turn's 25 minutes). Deep research works its sub-questions at the same time, returns what
it has at its deadline, and a turn has one research budget: later calls get a shorter deadline, then a "use what you
have" answer at once. No network, no model."""
import json
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from meshpool_harness import web as W  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402


def _page(u, text):
    return {"url": u, "title": u, "text": text, "date": "2026-11-01", "via": ""}


@pytest.fixture
def quiet(monkeypatch):
    monkeypatch.setattr(W, "_vendor_figures", lambda q: (None, ""))
    from meshpool_harness import open_data
    monkeypatch.setattr(open_data, "wants_series", lambda q: False)
    monkeypatch.setattr(open_data, "is_macro", lambda q: False)
    monkeypatch.setattr(W, "_save_ledger", lambda q, st: "ledger")


def test_the_sub_questions_of_a_deep_research_are_worked_at_the_same_time(monkeypatch, quiet):
    lock, live, peak = threading.Lock(), [0], [0]

    def search(q, n=8, recency="", region="", site=""):
        with lock:
            live[0] += 1
            peak[0] = max(peak[0], live[0])
        time.sleep(0.4)
        with lock:
            live[0] -= 1
        k = abs(hash(q)) % 10_000
        return [{"title": q, "url": f"https://pub{k}-a.example.com/r", "snippet": ""},
                {"title": q, "url": f"https://pub{k}-b.example.org/r", "snippet": ""}]

    def fetch(u, refresh=False):
        time.sleep(0.3)
        return _page(u, f"Oriental Weavers revenue for 2025 was EGP 24,289 million according to {u} filings.")
    monkeypatch.setattr(W, "search", search)
    monkeypatch.setattr(W, "fetch", fetch)
    subs = ["Oriental Weavers revenue 2025", "Oriental Weavers net profit 2025", "Oriental Weavers net debt 2025",
            "Oriental Weavers shares outstanding"]
    t0 = time.time()
    out = W.deep_research("Oriental Weavers results", subs, budget_s=60)
    took = time.time() - t0
    assert peak[0] >= 4                       # four sub-questions (and their queries) searched at once
    assert took < 6, took                     # one after another this was 4 x (searches + reads) per round
    assert out.count("## ") == 4


def test_a_deep_research_returns_what_it_has_at_its_deadline(monkeypatch, quiet):
    release = threading.Event()
    monkeypatch.setattr(W, "search", lambda q, n=8, recency="", region="", site="": [
        {"title": "s", "url": "https://slow.example.com/annual-report.pdf", "snippet": ""},
        {"title": "f", "url": "https://fast.example.net/results", "snippet": ""}])

    def fetch(u, refresh=False):
        if "slow" in u:
            release.wait(30)                  # a page that never finishes loading
        return _page(u, "Oriental Weavers revenue for 2025 was EGP 24,289 million, up 8 percent.")
    monkeypatch.setattr(W, "fetch", fetch)
    try:
        t0 = time.time()
        out = W.deep_research("Oriental Weavers revenue 2025", budget_s=2)
        assert time.time() - t0 < 4
        assert "fast.example.net" in out and "24,289" in out      # the page that came in is kept and cited
    finally:
        release.set()


@pytest.fixture
def agent_env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setenv("MH_AGENT_V3", "1")


def _deep(cid, q):
    return {"role": "assistant", "content": "", "tool_calls": [{"id": cid, "type": "function", "function": {
        "name": "web_research", "arguments": json.dumps({"question": q, "deep": True, "subquestions": [q]})}}]}


def test_a_turn_has_one_research_budget_and_later_calls_are_told_to_use_what_they_have(tmp_path, monkeypatch,
                                                                                      agent_env):
    monkeypatch.setenv("MH_RESEARCH_TURN_S", "200")
    monkeypatch.delenv("MH_DEEP_S", raising=False)
    a = Agent(str(tmp_path), mode="auto")
    budgets = []

    def deep(question, subquestions=None, max_rounds=3, max_sources=8, recency="", budget_s=None, on_step=None,
             queries=None):
        budgets.append(budget_s)
        a._research_spent(budget_s)          # as if it ran to its deadline
        return f"Deep research on: {question}"
    monkeypatch.setattr(W, "deep_research", deep)
    short = []
    monkeypatch.setattr(W, "research", lambda question, *a, **k: short.append(question) or f"Short search: {question}")
    seq = [_deep("c1", "revenue"), _deep("c2", "net debt"), _deep("c3", "beta"),
           {"role": "assistant", "content": "done"}, _deep("c4", "peers"), {"role": "assistant", "content": "again"}]
    a._post = lambda base, key, body, stream: ({"choices": [{"message": seq.pop(0), "finish_reason": "stop"}],
                                                "usage": {}}, False)
    assert a.send("make me a DCF and memo") == "done"
    outs = [m["content"] for m in a.messages if m["role"] == "tool"]
    assert [round(b) for b in budgets] == [120, 80]              # the second call gets what is left of the turn
    assert "time for deep research is used up" in outs[1] and "one short search" in outs[1]
    assert short == ["beta"] and outs[2].startswith("Short search: beta")     # a part with no source yet still gets one
    assert a.send("one more thing") == "again"                   # the next message starts a new budget
    assert [round(b) for b in budgets] == [120, 80, 120]


def test_searches_past_the_budget_end(tmp_path, monkeypatch, agent_env):
    """Past the turn's research time each call was still one more short search, 25 of 25. Eight run, then the answer is written."""
    monkeypatch.setenv("MH_RESEARCH_TURN_S", "30")
    a = Agent(str(tmp_path), mode="auto")
    short = []
    monkeypatch.setattr(W, "research", lambda question, *a, **k: short.append(question) or f"Short search: {question}")
    monkeypatch.setattr(W, "deep_research", lambda *k, **kw: a._research_spent(30) and "Deep")
    seq = [_deep(f"c{i}", f"peer {i}") for i in range(12)] + [{"role": "assistant", "content": "done"}, _deep("n", "beta"),
                                                              {"role": "assistant", "content": "again"}]
    a._post = lambda base, key, body, stream: ({"choices": [{"message": seq.pop(0), "finish_reason": "stop"}], "usage": {}}, False)
    a.send("compare the peers")
    outs = [m["content"] for m in a.messages if m["role"] == "tool"]
    assert len(short) == 8 and "say which part has no source yet" in outs[9] and "Short search" not in outs[11]
    a.send("and beta")                                            # the next message starts again
    assert [m["content"] for m in a.messages if m["role"] == "tool"][-1].startswith("Deep")


def test_a_later_round_does_not_repeat_a_search_it_already_ran(monkeypatch, quiet):
    asked = []
    monkeypatch.setattr(W, "_sub_queries", lambda sub, rnd, question, texts=None, used="": [
        "orwe annual report filetype:pdf", f"orwe round {rnd}"])

    def search(q, n=8, recency="", region="", site=""):
        asked.append(q)
        return [{"title": q, "url": f"https://p{len(asked)}.example.com/x", "snippet": ""}]
    monkeypatch.setattr(W, "search", search)
    monkeypatch.setattr(W, "fetch", lambda u, refresh=False: _page(u, "nothing relevant here at all"))
    W.deep_research("Oriental Weavers net debt", budget_s=20)
    assert asked.count("orwe annual report filetype:pdf") == 1 and "orwe round 2" in asked


def _corpus(tmp_path, monkeypatch, back_in: float, answers: list):
    """A corpus whose engines are all resting until back_in seconds from now; answers are what each search gives."""
    from engines.research import cache as RC
    from engines.research import library as L
    monkeypatch.setattr(RC, "get", lambda *a, **k: None)
    monkeypatch.setattr(RC, "put", lambda *a, **k: None)
    calls = []

    def search(q, n, recency, region, site):
        calls.append(q)
        a = answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a
    monkeypatch.setattr(W, "search", search)
    monkeypatch.setattr(W, "soonest_free", lambda: time.time() + back_in)
    return L.Corpus(str(tmp_path / "c")), calls


def test_a_search_with_every_engine_resting_for_minutes_does_not_wait(tmp_path, monkeypatch):
    """0.0.36 gate: each question slept 12 s and 24 s with every engine resting five minutes, then failed anyway:
    36 s a question, about 110 s of the Autodesk deck's research."""
    c, calls = _corpus(tmp_path, monkeypatch, 300, [W.WebError("Bing is resting after a rate limit")] * 3)
    t = time.time()
    assert c.search("Autodesk buyback policy") == []
    assert time.time() - t < 1 and calls == ["Autodesk buyback policy"]
    assert "resting" in c.failures[-1]["why"]


def test_a_search_waits_when_an_engine_is_back_in_a_moment(tmp_path, monkeypatch):
    c, calls = _corpus(tmp_path, monkeypatch, 0.6, [W.WebError("Bing is resting after a rate limit"),
                                                     [{"url": "https://investors.autodesk.com/x", "title": "t"}]])
    t = time.time()
    assert c.search("Autodesk buyback policy") and len(calls) == 2
    assert 0.4 < time.time() - t < 5
