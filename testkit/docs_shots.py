"""Regenerate the pictures README.md and docs/SETUP.md show, from the current UI.

  python testkit/docs_shots.py            writes docs/screenshots/home.png, home-dark.png and
                                          docs/setup/first-launch-key.png, first-launch-folder.png, main-window.png
  python testkit/docs_shots.py OUT_ROOT   writes the same files under OUT_ROOT/docs/... instead

Each picture comes from a real app started with a temporary MESHPOOL_HOME and testkit/mock_llm.py as the model, so no
real key, folder or spend figure appears. Needs Playwright with Chromium (set MH_TEST_CHROMIUM to a Chromium binary
if the default one is not installed). The Gatekeeper and SmartScreen illustrations are drawn by hand and not touched.
"""
from __future__ import annotations

import glob
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIZE = {"width": 1380, "height": 900}      # ui/window.py
SCALE = 2
KEY_URL = "http://127.0.0.1:{mock}/v1"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def chromium_path() -> str | None:
    exe = os.environ.get("MH_TEST_CHROMIUM")
    if exe:
        return exe
    found = sorted(glob.glob("/opt/pw-browsers/chromium-*/chrome-linux64/chrome"))
    return found[-1] if found else None


@contextmanager
def app(tmp: Path, mock_port: int, configured: bool):
    """The UI on a free port. configured=False is a first launch with no key at all."""
    home = tmp / ("home-on" if configured else "home-off")
    mh = home / "mh"
    mh.mkdir(parents=True)
    if configured:
        (mh / "meshpool.config").write_text(f"MESHPOOL_API_KEY=demo-key-0000\nMESHPOOL_BASE_URL={KEY_URL.format(mock=mock_port)}\n")
    env = {k: v for k, v in os.environ.items() if not re.match(r"(OPENAI_|CODEX_|GITHUB_|GH_|MESHPOOL_|MH_)", k)}
    env.update(HOME=str(home), MESHPOOL_HOME=str(mh), PYTHONPATH=str(ROOT / "app"), PYTHONUTF8="1", MH_CLARITY="0",
               MH_UI_OPEN_PAGE="1", MH_SLOTS_DIR=str(home / "slots"))
    port = free_port()
    log = open(tmp / f"ui-{port}.log", "w")
    p = subprocess.Popen([sys.executable, "-m", "meshpool_harness", "ui", "--no-browser", "--port", str(port)],
                         cwd=str(ROOT / "app"), env=env, stdout=log, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{port}/"
    try:
        for _ in range(120):
            try:
                urllib.request.urlopen(base, timeout=2)
                break
            except Exception:  # noqa: BLE001
                time.sleep(0.5)
        else:
            raise SystemExit("the app did not start")
        yield base
    finally:
        p.kill()
        log.close()


def card_clip(pg, sel: str, pad: int = 40) -> dict:
    b = pg.locator(sel).bounding_box()
    x, y = max(0, b["x"] - pad), max(0, b["y"] - pad)
    return {"x": x, "y": y, "width": min(SIZE["width"] - x, b["width"] + 2 * pad), "height": min(SIZE["height"] - y, b["height"] + 2 * pad)}


def main(out_root: Path) -> int:
    from playwright.sync_api import sync_playwright
    shots, setup = out_root / "docs" / "screenshots", out_root / "docs" / "setup"
    shots.mkdir(parents=True, exist_ok=True)
    setup.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="docs-shots-"))
    mock_port = free_port()
    mock = subprocess.Popen([sys.executable, str(ROOT / "testkit" / "mock_llm.py"), str(mock_port), str(tmp / "mock.jsonl")],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        with sync_playwright() as pw:
            exe = chromium_path()
            br = pw.chromium.launch(**({"executable_path": exe} if exe else {}))

            def page(scheme="light", onb_done=False):
                ctx = br.new_context(viewport=SIZE, device_scale_factor=SCALE, color_scheme=scheme)
                if onb_done:
                    ctx.add_init_script("try { localStorage.setItem('mp_onbDone', '1'); } catch (e) {}")
                return ctx.new_page()

            # 1. a first launch with no key: the key screen
            with app(tmp, mock_port, configured=False) as base:
                pg = page()
                pg.goto(base)
                pg.wait_for_selector("#onbKey", timeout=30000)
                pg.wait_for_timeout(800)
                pg.screenshot(path=str(setup / "first-launch-key.png"), clip=card_clip(pg, "#onbKey"))
                pg.context.close()
            # 2. a key is saved, nothing else done: the folder screen, then the main window
            with app(tmp, mock_port, configured=True) as base:
                pg = page()
                pg.goto(base)
                pg.wait_for_selector("#onbPerm", state="visible", timeout=30000)
                pg.wait_for_timeout(800)
                pg.screenshot(path=str(setup / "first-launch-folder.png"), clip=card_clip(pg, "#onbPerm"))
                pg.context.close()
                for scheme, name, dest in (("light", "home.png", shots), ("dark", "home-dark.png", shots), ("light", "main-window.png", setup)):
                    pg = page(scheme, onb_done=True)
                    pg.goto(base)
                    pg.wait_for_selector("#newThread", timeout=30000)
                    pg.wait_for_selector("#col .hero", timeout=30000)
                    pg.wait_for_timeout(1500)
                    pg.screenshot(path=str(dest / name))
                    pg.context.close()
            br.close()
    finally:
        mock.kill()
        shutil.rmtree(tmp, ignore_errors=True)
    for f in (setup / "first-launch-key.png", setup / "first-launch-folder.png", setup / "main-window.png", shots / "home.png", shots / "home-dark.png"):
        print("wrote", f)
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT))
