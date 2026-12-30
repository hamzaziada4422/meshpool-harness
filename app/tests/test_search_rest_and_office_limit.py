"""Two waits a person could not see the end of. A LibreOffice that hangs was given 15 minutes, and the message after it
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
def test_the_limit_is_shorter_and_the_setting_stays(monkeypatch):
    monkeypatch.delenv("MH_SOFFICE_TIMEOUT", raising=False)
    assert 120 <= SC.timeout_s() < 900
    for given, used in (("1200", 1200), ("30", 30), ("5", 30), ("soon", SC.TIMEOUT_S)):
        monkeypatch.setenv("MH_SOFFICE_TIMEOUT", given)
        assert SC.timeout_s() == used


def test_the_pages_about_the_setting_say_the_same():
    said = f"default {int(SC.TIMEOUT_S)}"
    assert SC.TIMEOUT_S < 900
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
