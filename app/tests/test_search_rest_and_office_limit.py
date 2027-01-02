"""Two waits a person could not see the end of. A LibreOffice that hangs was given 15 minutes three times over, and the message after it
was for a program. A search that rests after a refusal said so to the model only: the chat went on, slower and with less."""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from meshpool_harness import soffice_cli as SC  # noqa: E402
from meshpool_harness import web as W  # noqa: E402
from meshpool_harness import web_store as S  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402
from test_soffice_no_orphan import CLI, _alive, _env, _fake_soffice, _pids  # noqa: E402
from test_web_store import engines, rows  # noqa: E402,F401

UI = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"
REPO = Path(__file__).resolve().parents[2]
posix = pytest.mark.skipif(os.name != "posix", reason="a stand-in LibreOffice written in bash")


# ---- the limit of one LibreOffice run ------------------------------------------------------------------------------------
SLOWEST_S = 608.7       # measured: 120,000 rows that each look up a name in a list of 120,000, saved as xlsx on a loaded computer


def test_the_limit_leaves_the_slowest_measured_workbook_alone_and_the_setting_stays(monkeypatch):
    """Planned: three times the slowest, below 900 s. Three times 609 s is above it, so 900 stays (the reason is in soffice_cli)."""
    monkeypatch.delenv("MH_SOFFICE_TIMEOUT", raising=False)
    assert SLOWEST_S < SC.timeout_s() == 900 < 3 * SLOWEST_S
    for given, used in (("1200", 1200), ("30", 30), ("5", 30), ("soon", SC.TIMEOUT_S)):
        monkeypatch.setenv("MH_SOFFICE_TIMEOUT", given)
        assert SC.timeout_s() == used


def test_the_pages_about_the_setting_say_the_same():
    said = f"default {int(SC.TIMEOUT_S)}"
    assert said in json.loads((REPO / "testkit" / "flag_notes.json").read_text(encoding="utf-8"))["MH_SOFFICE_TIMEOUT"]
    assert said in next(x for x in (REPO / "docs/dev/FLAGS.md").read_text(encoding="utf-8").splitlines() if "MH_SOFFICE_TIMEOUT" in x)


def _run(tmp_path, body, **env):
    exe = _fake_soffice(tmp_path, body)
    (tmp_path / "model.xlsx").write_text("x")
    # (the shortest limit a setting can give is 30 s: the test shortens the constant in the program itself)
    code = f"import sys; sys.path.insert(0, {str(CLI.parents[1])!r}); from meshpool_harness import soffice_cli as S; S.timeout_s = lambda: 3; sys.exit(S.main(sys.argv[1:]))"
    return subprocess.run([sys.executable, "-c", code, "--headless", "--convert-to", "pdf", "--outdir", str(tmp_path), str(tmp_path / "model.xlsx")],
                          capture_output=True, text=True, timeout=60, env={**_env(tmp_path, exe), **env})


@posix
def test_a_libreoffice_that_hangs_is_ended_with_its_children_and_said_in_plain_words(tmp_path):
    r = _run(tmp_path, f'sleep 300 &\necho $! >> "{tmp_path}/pids"\nwait')
    pids, end = _pids(tmp_path), time.time() + 10
    while any(map(_alive, pids)) and time.time() < end:
        time.sleep(0.1)
    assert len(pids) >= 2 and not [p for p in pids if _alive(p)]
    said = r.stderr.strip().splitlines()[-1]
    assert r.returncode == 124 and "LibreOffice" in said and "stopped" in said
    assert re.search(r"\b(try|open|split|close|smaller)\b", said, re.I), f"it does not say what to do: {said}"
    assert "—" not in said


@posix
def test_one_that_is_slow_but_ends_is_left_alone(tmp_path):
    r = _run(tmp_path, f'sleep 1\necho made > "{tmp_path}/model.pdf"')
    assert r.returncode == 0 and (tmp_path / "model.pdf").exists() and "stopped" not in r.stderr


# ---- searches that rest --------------------------------------------------------------------------------------------------
def test_which_searches_rest_and_until_when():
    assert S.resting() == []
    S.trip("Bing", True)
    S.rest("Yahoo", 60)
    S.trip("Brave", False)                                                 # one failure: not resting
    got = {r["engine"]: r for r in S.resting()}
    assert set(got) == {"Bing", "Yahoo"}
    assert 200 < got["Bing"]["until"] - time.time() <= 300 and got["Bing"]["name"] and isinstance(got["Bing"]["why"], str)
    S._run("UPDATE breaker SET until=?", (time.time() - 1,))                # their time is over
    assert S.resting() == []


def test_asking_changes_nothing():
    S.trip("Bing", True)
    before = S._run("SELECT * FROM breaker ORDER BY name")
    for _ in range(3):
        S.resting()
    assert S._run("SELECT * FROM breaker ORDER BY name") == before


def _searches(tmp_path, monkeypatch, *questions):
    """A chat whose model searches for each question in turn; what the chat was told."""
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    evs, left = [], list(questions)
    a = Agent(str(tmp_path), mode="bypass", emit=evs.append)

    def fake(base, key, body, stream):
        if left and body.get("tools"):
            q = left.pop(0)
            m = {"role": "assistant", "content": "", "tool_calls": [
                {"id": f"c{len(left)}", "type": "function", "function": {"name": "web_search", "arguments": json.dumps({"query": q})}}]}
            return {"choices": [{"message": m, "finish_reason": "tool_calls"}], "usage": {}}, False
        return {"choices": [{"message": {"role": "assistant", "content": "Done."}, "finish_reason": "stop"}], "usage": {}}, False
    a._post = fake
    a.send("Find it")
    assert not left
    return [e for e in evs if e.get("type") == "search_rest"]


def test_the_chat_is_told_once_when_no_search_can_answer(tmp_path, engines, monkeypatch):  # noqa: F811
    for n in ("_exa", "_you", "_tavily_keyless", "_context", "_ddgs", "_bing", "_yahoo", "_brave_html", "_ddg", "_mwmbl"):
        engines(n, exc="HTTP 429 too many requests")
    told = _searches(tmp_path, monkeypatch, "edita foods annual report", "edita foods results 2026", "edita foods dividend")
    assert len(told) == 1, told
    assert told[0]["names"] and all(isinstance(x, str) for x in told[0]["names"]) and told[0]["until"] > time.time() + 60


@pytest.mark.parametrize("why", ["another one answered", "all answer", "the computer is offline"])
def test_and_not_when_there_is_nothing_to_wait_for(tmp_path, engines, monkeypatch, why):  # noqa: F811
    if why == "another one answered":
        engines("_exa", exc="HTTP 429 too many requests")
        engines("_ddgs", exc="free metasearch: No results found")
        engines("_bing", rows("Bing", 8))
    elif why == "all answer":
        for n in ("_exa", "_bing", "_yahoo"):
            engines(n, rows(n.strip("_"), 8))
    else:
        for n in ("_exa", "_you", "_tavily_keyless", "_context", "_ddgs", "_bing", "_yahoo", "_brave_html", "_ddg", "_mwmbl"):
            engines(n, exc="this computer looks offline")
    assert _searches(tmp_path, monkeypatch, "edita foods annual report", "edita foods results 2026") == []


def test_the_line_names_the_way_out_in_both_languages():
    js = (UI / "app.js").read_text(encoding="utf-8")
    assert 'case "search_rest"' in js
    en, ar = (json.loads((UI / "strings" / f"{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar"))
    keys = [k for k, v in en.items() if re.search(r"search key", v, re.I) and "Settings" in v and k in js]
    assert keys and all(re.search("[\u0600-\u06ff]", ar.get(k, "")) for k in keys) and not [k for k in keys if "—" in en[k]]


# ---- other ways to the same two faults -----------------------------------------------------------------------------------
def _refuse(engines, exc="HTTP 429 too many requests"):  # noqa: F811
    for n in ("_exa", "_you", "_tavily_keyless", "_context", "_ddgs", "_bing", "_yahoo", "_brave_html", "_ddg", "_mwmbl"):
        engines(n, exc=exc)


class Chat:
    pass


def test_every_way_to_search_tells_it(engines, monkeypatch):  # noqa: F811
    """web_research (short and deep) and an outside engine's search, whose words are all that reaches the app."""
    from meshpool_harness.agent import web_mcp_server as M
    _refuse(engines)
    monkeypatch.setattr(W, "_extra_sources", lambda *a: ([], []))
    for out in (lambda: W.research("How did Edita Foods do in 2025?"), lambda: M.web_search("edita foods"), lambda: M.web_research("edita foods 2025"),
                lambda: W.deep_research("How did Edita Foods do in 2025?", ["Edita Foods revenue 2025"], 1, budget_s=5)):
        ev = W.rest_event(Chat(), out())
        assert ev and "Bing" in ev["names"] and ev["key"] is False


def test_research_that_found_a_filing_still_says_that_no_search_answered(engines, monkeypatch):  # noqa: F811
    _refuse(engines)
    monkeypatch.setattr(W, "_extra_sources", lambda *a: ([{"title": "10-K", "url": "https://www.sec.gov/a", "snippet": "x"}], []))
    monkeypatch.setattr(W, "fetch", lambda u, **k: {"url": u, "title": "10-K", "text": "Edita revenue rose. " * 40})
    out = W.research("Edita Foods revenue 2025")
    assert "Read 1 sources" in out and "searches brought nothing back" in out and W.rest_event(Chat(), out)
    engines("_bing", rows("Bing", 8))
    S._run("DELETE FROM breaker")
    W._COOL.clear()
    out = W.research("Edita Foods revenue 2024")
    assert "brought nothing back" not in out and W.rest_event(Chat(), out) is None


def test_one_engine_that_cannot_be_reached_does_not_hide_the_rest(engines):  # noqa: F811
    _refuse(engines)
    engines("_ddg", exc="could not reach html.duckduckgo.com: timed out")           # it never rests: the connection, not the engine
    with pytest.raises(W.WebError) as e:
        W.search("edita foods annual report")
    ev = W.rest_event(Chat(), str(e.value))
    assert ev and "DuckDuckGo" not in ev["names"] and "Startpage" in ev["names"] and "metasearch" not in ev["names"]


def test_a_connection_that_hangs_is_not_called_a_limit(engines, monkeypatch):  # noqa: F811
    """Every engine silent until the time is over: that is this computer's connection, now and at the next search."""
    monkeypatch.setenv("MH_SEARCH_S", "0.05")
    for v in W.ENGINES.values():
        monkeypatch.setattr(W, v, lambda *a, **k: time.sleep(0.3))
    for q in ("edita foods annual report", "edita foods results"):
        with pytest.raises(W.WebError) as e:
            W.search(q)
        assert "limiting this computer" not in str(e.value) and W.rest_event(Chat(), str(e.value)) is None
    assert {r["why"] for r in S.resting()} == {"unreachable"}


def test_why_an_engine_rests_and_an_older_app_beside_this_one():
    S.trip("Bing", True)
    for _ in range(3):
        S.trip("Yahoo", False)
    S.rest("Brave", 600, "unrelated")
    S._run("INSERT OR REPLACE INTO breaker VALUES (?,?,?,?)", ("Bing", 0, 2, time.time() + 1800))      # as an older meshpool writes it
    assert {r["engine"]: r["why"] for r in S.resting()} == {"Bing": "", "Yahoo": "failing", "Brave": "unrelated"}
    assert [r["until"] for r in S.resting()] == sorted(r["until"] for r in S.resting())


def test_told_again_when_the_next_rest_begins(engines):  # noqa: F811
    _refuse(engines)
    c, said = Chat(), "search failed: Exa: Exa is resting after a rate limit. The free search engines are limiting this computer."
    S.trip("Exa", True)
    first = W.rest_event(c, said)
    assert first and W.rest_event(c, said) is None and W.rest_event(Chat(), said)      # once here, and another chat hears it too
    S._run("UPDATE breaker SET until=0")
    c._rest_told = time.time() - 1                                                     # that time is over, and it refuses again
    S.trip("Exa", True)
    second = W.rest_event(c, said)
    assert second["until"] > first["until"] + 1000


@pytest.mark.parametrize("text", ["1. Print spooler: search failed: access denied\n   https://help.example/a", "No results. Try fewer or different words.",
                                  "The free search engines are limiting this computer.", "", None])
def test_words_on_a_page_are_not_a_refusal(text):
    S.trip("Exa", True)
    assert W.rest_event(Chat(), text) is None


def test_with_a_key_that_brought_nothing_the_line_does_not_offer_a_key(monkeypatch):
    S.trip("Exa", True)
    monkeypatch.setattr(W, "_api_backends", lambda: [("Tavily", None)])
    ev = W.rest_event(Chat(), "search failed: Tavily: HTTP 432; Exa: Exa is resting after a rate limit. ")
    assert ev["key"] is True and "avoids" not in W.rest_line(ev) and "search key" in W.rest_line(ev)


def test_sub_agents_that_all_search_give_one_line():
    from meshpool_harness.agent import delegate as DL
    evs, parent = [], Chat()
    parent.emit = evs.append
    d = DL.Delegation.__new__(DL.Delegation)
    d.parent, d.rows, d.id = parent, [{"title": "a"}, {"title": "b"}], "d1"
    ev = {"type": "search_rest", "names": ["Exa"], "until": time.time() + 300, "key": False}
    for i in range(2):
        d._relay(f"s{i}", i, {"trace": [], "usage": {}, "files": set(), "errors": []})(dict(ev))
    assert [e["type"] for e in evs] == ["search_rest"]


def test_the_terminal_says_it_with_the_time_here(monkeypatch):
    import io
    from meshpool_harness.agent.tui import Terminal
    monkeypatch.setenv("TZ", "Africa/Cairo")
    time.tzset()
    try:
        out = io.StringIO()
        until = time.time() + 300
        Terminal(out=out, width=200, interactive=False).emit({"type": "search_rest", "names": ["Exa", "You.com", "Tavily", "Bing", "Yahoo"], "until": until, "key": False})
        said = out.getvalue()
    finally:
        monkeypatch.undo()
        time.tzset()
    from datetime import datetime
    from zoneinfo import ZoneInfo
    assert datetime.fromtimestamp(until, ZoneInfo("Africa/Cairo")).strftime("%H:%M") in said
    assert "Exa, You.com, Tavily and 2 more" in said and "search key" in said


def _shell(monkeypatch, tmp_path, limit, shared, exe="/x/soffice"):
    """soffice_cli._run with a clock of its own: (exit code, runs of a one-off LibreOffice)."""
    runs, clock = [], [1000.0]
    monkeypatch.setenv("MH_SOFFICE_TIMEOUT", str(limit))
    from meshpool_harness import lo_run

    def one_off(cmd, timeout):
        runs.append(timeout)
        raise subprocess.TimeoutExpired(cmd, timeout)

    def in_shared(exe, args):
        clock[0] += shared[1]
        return shared[0]
    monkeypatch.setattr(lo_run, "run_soffice", one_off)
    monkeypatch.setattr(SC, "shared_run", in_shared)
    monkeypatch.setattr(time, "time", lambda: clock[0])
    return SC._run(exe, ["--convert-to", "pdf", "a.xlsx"], lo_run), runs, lo_run.is_warm(exe)


@pytest.mark.parametrize("shared,runs", [((False, 600), 0), ((False, 3), 1), ((None, 600), 1), ((None, 0), 1)])
def test_a_file_libreoffice_hangs_on_takes_the_limit_once(monkeypatch, tmp_path, capsys, shared, runs):
    """It was given the whole limit in the shared LibreOffice, again in one of its own, and again as a "cold start": three
    times 15 minutes. One that crashed early, or was busy with another file, still gets its own run."""
    code, got, _ = _shell(monkeypatch, tmp_path, 600, shared)
    assert code == 124 and len(got) == runs and "10 minutes" in capsys.readouterr().err


@pytest.mark.parametrize("limit,once", [(600, True), (60, False)])
def test_a_slow_first_start_still_gets_its_second_try_when_the_limit_is_short(monkeypatch, tmp_path, limit, once):
    assert _shell(monkeypatch, tmp_path, limit, (None, 0), f"/x/{limit}/soffice")[2] is once


@posix
def test_a_missing_libreoffice_is_said(tmp_path):
    env = {**_env(tmp_path, tmp_path / "none"), "MH_ALLOW_SYSTEM_SOFFICE": "0"}
    r = subprocess.run([sys.executable, str(CLI), "--headless", "--convert-to", "pdf", str(tmp_path / "a.xlsx")], capture_output=True, text=True, timeout=60, env=env)
    assert r.returncode == 1 and "LibreOffice" in r.stderr and re.search("not (installed|available)", r.stderr) and "Traceback" not in r.stderr


@pytest.mark.parametrize("engine,lines", [("acp", 1), ("pi", 1), ("native", 0)])
def test_the_app_tells_it_for_an_outside_engine_once_also_after_it_was_closed(tmp_path, monkeypatch, engine, lines):
    """An outside engine's searches reach the app as words only. meshpool's own agent sends the event itself, so its words
    must not make a second line. The chat opened again knows what it said."""
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    from meshpool_harness.ui import agent_api as A
    S.trip("Exa", True)
    end = {"type": "tool_end", "id": "t1", "name": "web_search", "ok": False, "output": "search failed: Exa: Exa is resting after a rate limit. "}
    s = A.Session(str(tmp_path))
    try:
        s.harness = {"type": engine, "id": engine}
        for i in range(3):
            s.emit({**end, "id": f"t{i}"})
        told = [e for e in s.events if e["type"] == "search_rest"]
        assert len(told) == lines
        if told:
            del s._rest_told                              # as after a restart: only the chat's own events are left
            s.emit({**end, "id": "t9"})
            assert len([e for e in s.events if e["type"] == "search_rest"]) == 1
            assert "search_rest" in A._KEEP
    finally:
        s.close()
