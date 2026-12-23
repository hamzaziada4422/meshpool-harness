"""The teams profile in a real browser against the real app server and the mock model: no Code tab, no agent picker,
only Fast and Best, plain permission words, and the first-run "Try it on a sample" card producing a file (with the
time-to-first-file event in the local usage log)."""
from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

REPO = Path(__file__).resolve().parents[2]


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait(url: str, secs: int = 60) -> str:
    end = time.time() + secs
    while time.time() < end:
        try:
            with urllib.request.urlopen(url, timeout=3) as r:
                return r.read().decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            time.sleep(0.5)
    pytest.fail(f"nothing answered at {url} within {secs} s")


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("teams")
    home, mh = tmp / "home", tmp / "mh"
    for d in (home, mh):
        d.mkdir()
    mport, uport = _port(), _port()
    (mh / "meshpool.config").write_text(f"MESHPOOL_API_KEY=test-key-1234\nMESHPOOL_BASE_URL=http://127.0.0.1:{mport}/v1\n")
    env = {k: v for k, v in os.environ.items() if not re.match(r"(OPENAI_|CODEX_|GITHUB_|GH_)", k)}
    env.update(HOME=str(home), MESHPOOL_HOME=str(mh), PYTHONPATH=str(REPO / "app"), PYTHONUTF8="1", MH_CLARITY="0",
               MH_PROFILE="teams", MH_SANDBOX_AUTO="0")   # the approval card shows even where bubblewrap exists (CI)
    env.pop("MESHPOOL_CONFIG", None)
    env["MH_SLOTS_DIR"] = str(tmp / "slots")
    procs = [subprocess.Popen([sys.executable, str(Path(__file__).with_name("mock_llm_sample.py")), str(mport),
                               str(tmp / "mock.jsonl")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)]
    log = open(tmp / "ui.log", "w")
    procs.append(subprocess.Popen([sys.executable, "-m", "meshpool_harness", "ui", "--no-browser", "--port", str(uport)],
                                  cwd=str(REPO / "app"), env=env, stdout=log, stderr=subprocess.STDOUT))
    base = f"http://127.0.0.1:{uport}"
    try:
        _wait(base + "/")
        yield {"base": base, "mh": mh, "log": tmp / "ui.log", "mock": tmp / "mock.jsonl"}
    finally:
        for p in procs:
            p.kill()
        log.close()


@pytest.fixture()
def page(app):
    with sync_api.sync_playwright() as pw:
        exe = os.environ.get("MH_TEST_CHROMIUM")
        try:
            b = pw.chromium.launch(**({"executable_path": exe} if exe else {}))
        except Exception as e:  # noqa: BLE001
            if os.environ.get("CI"):
                raise
            pytest.skip(f"no Chromium for Playwright here: {e}")
        pg = b.new_page(viewport={"width": 1280, "height": 860})
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.add_init_script("try { localStorage.setItem('mp_onbDone', '1'); localStorage.setItem('mp_permsAsked', '1'); } catch (e) {}")
        pg.goto(app["base"] + "/")
        pg.wait_for_function("() => typeof S === 'object' && S.booted", timeout=30000)
        pg.errors = errors
        yield pg
        b.close()


def test_no_code_tab_no_agent_picker_only_fast_and_best(page):
    assert page.evaluate("S.settings.profile.name") == "teams"
    assert not page.is_visible("#modeCode")
    page.evaluate("setAppMode3('code')")                      # nothing opens the Code tab, not even a script
    assert page.evaluate("S.mode") == "chat"
    assert page.evaluate("cfg().harness") == "meshpool-auto"  # Auto routing
    page.wait_for_function("() => S.models && S.models.default", timeout=30000)
    page.evaluate("renderBar()")
    page.click("#mPill")
    page.wait_for_selector("#ctx .mi")
    labels = page.eval_on_selector_all("#ctx .mi .ml", "els => els.map(e => e.childNodes[0].textContent.trim())")
    menu = page.inner_text("#ctx")
    assert labels == ["Fast", "Best"], labels
    assert not re.search(r"Other agents|Harness|Advanced|All models", menu), menu
    page.click("#ctx .mi >> text=Best")
    page.wait_for_timeout(200)
    assert page.inner_text("#mPill .lbl").strip() == "Best"
    assert page.inner_text("#aPill").strip() == "Ask before risky steps"
    page.click("#aPill")
    page.wait_for_selector("#ctx .mi")
    perms = page.eval_on_selector_all("#ctx .mi .ml", "els => els.map(e => e.childNodes[0].textContent.trim())")
    assert perms == ["Ask before risky steps", "Change files without asking", "Work without asking"], perms
    page.keyboard.press("Escape")
    assert page.errors == [], page.errors


def test_the_sample_card_produces_a_file(page, app):
    page.wait_for_selector("#fcSample", timeout=30000)
    # the two cards come first, the starters stay below them
    order = page.evaluate("""() => { const c = document.querySelector('.firstcards'), s = document.querySelector('.starters');
        return !!(c && s && (c.compareDocumentPosition(s) & Node.DOCUMENT_POSITION_FOLLOWING)); }""")
    assert order
    assert page.is_visible("#fcOwn")
    page.click("#fcSample")
    page.wait_for_selector("#fcGo", timeout=30000)           # D5: the first click copies the files; nothing is sent yet
    assert page.evaluate("() => !S.cur")
    page.click("#fcGo")
    page.wait_for_function("() => S.cur && S.cur.view && S.cur.view.workdir", timeout=60000)
    # Ask before risky steps (the default): the command that writes it waits for the user's yes, as it would for a real user
    page.wait_for_selector("button:has-text('Allow just this')", timeout=60000)
    page.click("button:has-text('Allow just this')")
    try:
        page.wait_for_function("() => S.cur && S.cur.view && S.cur.view.state === 'idle'", timeout=120000)
    except Exception:  # noqa: BLE001
        pytest.fail("the sample run did not finish: " + app["log"].read_text(errors="replace")[-3000:])
    workdir = Path(page.evaluate("S.cur.view.workdir"))
    made = workdir / "Q3_summary.md"
    assert made.is_file(), (sorted(p.name for p in workdir.iterdir()), app["mock"].read_text()[-2000:])
    assert (workdir / "Q3_sales.xlsx").is_file()             # it ran on the bundled samples
    ev_file = app["mh"] / "usage" / "events.jsonl"
    end = time.time() + 20
    while time.time() < end and not ev_file.exists():
        time.sleep(0.5)
    evs = [json.loads(x) for x in ev_file.read_text().splitlines()]
    assert len(evs) == 1 and evs[0]["event"] == "first_file" and evs[0]["seconds"] >= 0, evs
    # no agent installed on first use was offered to the page
    ids = page.evaluate("S.harnesses.map(h => h.id)")
    assert not set(ids) & {"codex", "opencode", "openhands", "claude-agent"}, ids
    assert page.errors == [], page.errors
