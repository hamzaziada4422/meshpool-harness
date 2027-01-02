"""The real app in Chromium against the scripted model (testkit/mock_llm.py), for the desktop tests of the finance run.

    rig = module fixture: rig.page() opens a window, rig.say(pg, text) sends a message and waits for the end of its turn,
    rig.tools([[tool, args], ...]) is the message that makes the model take those steps, rig.restart(sig) ends the app
    (as quitting does, or as a crash) and starts it again on the same data."""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
from pathlib import Path

import pytest

from tests.test_ux018 import BOOTED, REPO, _launch, _port, _wait

pytest.importorskip("playwright.sync_api")
IDLE = "() => S.cur && S.cur.view && !['working', 'starting', 'waiting'].includes(S.cur.view.state) && !!document.querySelector('.turnfoot, .note.bad')"


class Rig:
    def __init__(self, tmp: Path, env: dict | None = None):
        self.tmp, self.home, self.mh = tmp, tmp / "home", tmp / "mh"
        for d in (self.home, self.mh):
            d.mkdir(parents=True)
        self.mport, self.port = _port(), _port()
        base = {k: v for k, v in os.environ.items() if not re.match(r"(OPENAI_|CODEX_|GITHUB_|GH_|ANTHROPIC_|CLAUDE_)", k)}
        base.pop("MESHPOOL_CONFIG", None)
        self.mock = subprocess.Popen([sys.executable, str(REPO / "testkit" / "mock_llm.py"), str(self.mport), str(tmp / "mock.jsonl")],
                                     env={**base, "MOCK_FAULT_STALL": "120"}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        (self.mh / "meshpool.config").write_text(f"MESHPOOL_API_KEY=test-key-1234\nMESHPOOL_BASE_URL=http://127.0.0.1:{self.mport}/v1\n")
        self.env = {**base, "HOME": str(self.home), "USERPROFILE": str(self.home), "MESHPOOL_HOME": str(self.mh), "PYTHONPATH": str(REPO / "app"),
                    "PYTHONUTF8": "1", "MH_CLARITY": "0", "MH_SLOTS_DIR": str(tmp / "slots"), "MH_UI_OPEN_PAGE": "1", "MH_LEARN": "0",
                    "MH_DELETE_GRACE_S": "3", "MH_AGENT_PERMISSIONS": "skip", **(env or {})}     # access as shipped
        self.base, self.proc = f"http://127.0.0.1:{self.port}", None
        self.browsers = []
        self.start()

    def start(self):
        self.log = open(self.tmp / "ui.log", "a")
        self.proc = subprocess.Popen([sys.executable, "-m", "meshpool_harness", "ui", "--no-browser", "--port", str(self.port)],
                                     cwd=str(REPO / "app"), env=self.env, stdout=self.log, stderr=subprocess.STDOUT)
        _wait(self.base + "/")

    def restart(self, sig=signal.SIGTERM):
        self.proc.send_signal(sig)
        self.proc.wait(60)
        self.start()

    def close(self):
        for p in (self.proc, self.mock):
            p.kill()
            p.wait(10)
        self.log.close()

    def page(self, pw, width=1280, height=800, **ctx):
        b = _launch(pw)
        self.browsers.append(b)
        pg = b.new_context(viewport={"width": width, "height": height}, **ctx).new_page()
        pg.set_default_timeout(20000)
        pg.errors = []
        pg.on("pageerror", lambda e: pg.errors.append(str(e)))
        pg.add_init_script("try { localStorage.setItem('mp_onbDone', '1'); localStorage.setItem('mp_permsAsked', '1'); } catch (e) {}")
        pg.goto(self.base + "/")
        pg.wait_for_selector("#input", state="attached", timeout=30000)
        pg.wait_for_function(BOOTED, timeout=30000)
        return pg

    def folder(self, name: str) -> Path:
        d = self.home / name
        d.mkdir(exist_ok=True)
        return d

    def new(self, pg, folder: Path | str = ""):
        pg.evaluate("async f => { if (f) await post('/api/projects', {action: 'add', path: f}); newThread(f); }", str(folder))

    def send(self, pg, text: str):
        pg.fill("#input", text)
        pg.press("#input", "Enter")
        pg.wait_for_function("() => S.cur && S.cur.id")
        return pg.evaluate("() => S.cur.id")

    def say(self, pg, text: str) -> str:
        n = pg.locator(".turnfoot, .note.bad").count()
        cid = self.send(pg, text)
        try:
            pg.wait_for_function("n => document.querySelectorAll('.turnfoot, .note.bad').length > n", arg=n, timeout=60000)
            pg.wait_for_function(IDLE, timeout=30000)
        except Exception:  # noqa: BLE001 - what the window showed says more than the wait
            pytest.fail("the turn did not end: " + pg.inner_text("#col")[-1500:])
        pg.wait_for_timeout(400)                                   # its checkpoint event follows
        return cid

    def running(self, pg, cid: str) -> None:
        """Until the turn's own command runs. The page says "working" before the server has begun the turn, and a record of the
        chat written in between counts as the turn's before."""
        pg.wait_for_selector("#working")
        for _ in range(200):
            kinds = pg.evaluate("async id => (await api(`/api/agent/${id}?since=0`)).events.map(e => e.type)", cid)
            turn = kinds[len(kinds) - kinds[::-1].index("user"):] if "user" in kinds else []
            if "tool_start" in turn:
                return
            pg.wait_for_timeout(100)
        pytest.fail(f"the command of the turn did not start: {kinds[-10:]}")

    @staticmethod
    def tools(steps: list, say: str = "Please do this.") -> str:
        return f"{say} TOOLS:{json.dumps(steps)}"

    @staticmethod
    def sh(command: str) -> list:
        return ["shell", {"command": command}]


def rig_fixture(name: str, env: dict | None = None):
    @pytest.fixture(scope="module", name="rig")
    def rig(tmp_path_factory):
        r = Rig(tmp_path_factory.mktemp(name), env)
        try:
            yield r
        finally:
            r.close()
    return rig
