"""Shared set-up for the F1 UI tests (qa1 findings): a real app and mock model on fixed ports 9020 to 9024, driven by
Playwright. Each test module starts what it needs."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sync_api = pytest.importorskip("playwright.sync_api")


def wait_url(url: str, secs: int = 60) -> str:
    end = time.time() + secs
    while time.time() < end:
        try:
            with urllib.request.urlopen(url, timeout=3) as r:
                return r.read().decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            time.sleep(0.5)
    pytest.fail(f"nothing answered at {url} within {secs} s")


class App:
    def __init__(self, tmp: Path, ui_port: int, mock_port: int | None, base_url: str | None = None,
                 extra_env: dict | None = None, pythonpath_first: Path | None = None, mock_script: str = "mock_llm.py"):
        self.tmp, self.ui_port = tmp, ui_port
        home, mh = tmp / "home", tmp / "mh"
        for d in (home, mh):
            d.mkdir(parents=True, exist_ok=True)
        self.procs = []
        if mock_port:
            self.procs.append(subprocess.Popen([sys.executable, str(REPO / "testkit" / mock_script), str(mock_port), str(tmp / "mock.jsonl")],
                                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        base_url = base_url or f"http://127.0.0.1:{mock_port}/v1"
        (mh / "meshpool.config").write_text(f"MESHPOOL_API_KEY=test-key-1234\nMESHPOOL_BASE_URL={base_url}\n")
        env = {k: v for k, v in os.environ.items() if not re.match(r"(OPENAI_|CODEX_|GITHUB_|GH_)", k)}
        pp = str(REPO / "app")
        if pythonpath_first:
            pp = str(pythonpath_first) + os.pathsep + pp
        env.update(HOME=str(home), MESHPOOL_HOME=str(mh), PYTHONPATH=pp, PYTHONUTF8="1", MH_CLARITY="0",
                   MH_SLOTS_DIR=str(tmp / "slots"), MH_BROWSER_HEADLESS="1", MH_LEARN="0", MH_UI_OPEN_PAGE="1")
        env.pop("MESHPOOL_CONFIG", None)
        env.update(extra_env or {})
        self.log = open(tmp / "ui.log", "w")
        self.procs.append(subprocess.Popen([sys.executable, "-m", "meshpool_harness", "ui", "--no-browser", "--port", str(ui_port)],
                                           cwd=str(REPO / "app"), env=env, stdout=self.log, stderr=subprocess.STDOUT))
        self.base = f"http://127.0.0.1:{ui_port}"
        self.token = re.search(r'token: "([^"]+)"', wait_url(self.base + "/")).group(1)

    def api(self, path: str, body: dict | None = None):
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"X-Meshpool-Token": self.token, "Content-Type": "application/json"})
        return json.loads(urllib.request.urlopen(req, timeout=30).read() or b"{}")

    def stop(self):
        for p in self.procs:
            p.kill()
        self.log.close()


def new_page(pw, app: App, width: int = 1280, height: int = 860):
    exe = os.environ.get("MH_TEST_CHROMIUM") or ("/opt/pw-browsers/chromium" if os.path.exists("/opt/pw-browsers/chromium") else None)
    try:
        b = pw.chromium.launch(**({"executable_path": exe, "args": ["--no-sandbox"]} if exe else {}))
    except Exception as e:  # noqa: BLE001
        if os.environ.get("CI"):
            raise
        pytest.skip(f"no Chromium for Playwright here: {e}")
    pg = b.new_page(viewport={"width": width, "height": height})
    pg.errors = []
    pg.on("pageerror", lambda e: pg.errors.append(str(e)))
    pg.add_init_script("try { localStorage.setItem('mp_onbDone', '1'); } catch (e) {}")
    pg.goto(app.base + "/")
    pg.wait_for_selector("#newThread", timeout=30000)
    pg.wait_for_timeout(800)
    return b, pg


SHOTS = Path(os.environ.get("F1_SHOTS", "/tmp/claude-0/s/011380707184/scratchpad/f1"))


def shot(pg, name: str):
    try:
        SHOTS.mkdir(parents=True, exist_ok=True)
        pg.screenshot(path=str(SHOTS / f"{name}.png"))
    except Exception:  # noqa: BLE001
        pass
