"""Strings file and Arabic layout groundwork (WS8): en.json and ar.json agree, follow the style rules. The
interface is English for everyone (0.0.54); the parked Arabic page, drawn for the test suite alone, is still right to left with
the sidebar on the right (a real browser against the real app server)."""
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

REPO = Path(__file__).resolve().parents[2]
STR = REPO / "app" / "meshpool_harness" / "ui" / "strings"


def _load(lang):
    return json.loads((STR / f"{lang}.json").read_text(encoding="utf-8"))


def _keys(d):
    return {k for k in d if not k.startswith("_")}


def test_every_english_key_is_in_arabic_and_arabic_is_marked_a_draft():
    en, ar = _load("en"), _load("ar")
    assert len(_keys(en)) >= 150
    assert _keys(en) <= _keys(ar), sorted(_keys(en) - _keys(ar))[:10]
    assert ar["_status"] == "machine draft, needs review"
    assert all(isinstance(ar[k], str) and ar[k].strip() for k in _keys(en))


def test_english_strings_follow_the_style_rules():
    en = _load("en")
    for k in _keys(en):
        v = en[k]
        assert "—" not in v and "–" not in v, k          # no em or en dash
        assert "Meshpool" not in v and "MESHPOOL" not in v, k       # the brand is lowercase
        assert not re.search(r"\b[A-Z]{6,}\b", v), k               # nothing shouted


def test_the_interface_is_english_whatever_was_saved(tmp_path, monkeypatch):
    """0.0.54, the owner: "we can drop Arabic as a UI right now". Someone who had chosen it gets English, and nothing offers it."""
    from meshpool_harness import config as C
    from meshpool_harness.ui import carry_on, server as SV
    assert not any(f[0] == "MH_UI_LANG" for f in C.FIELDS)
    cfg = tmp_path / "meshpool.config"
    cfg.write_text("MH_UI_LANG=ar\n", encoding="utf-8")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    monkeypatch.setenv("MESHPOOL_CONFIG", str(cfg))
    monkeypatch.setenv("MH_UI_LANG", "ar")
    monkeypatch.delenv("MH_TEST_UI_LANG", raising=False)
    assert C.ui_lang() == SV.ui_lang() == "en" and '"lang": "en"' in SV.i18n_script()
    assert carry_on._words("common.cancel") == _load("en")["common.cancel"]


def test_the_parked_arabic_page_still_works_for_the_tests(monkeypatch):
    from meshpool_harness.ui import server as SV
    monkeypatch.setenv("MH_TEST_UI_LANG", "ar")
    js = SV.i18n_script()
    assert '"lang": "ar"' in js and "ماذا تود أن تفعل" in js and js.rstrip().endswith("})();")
    monkeypatch.setenv("MH_TEST_UI_LANG", "zz")
    assert SV.ui_lang() == "en"


def test_the_helper_falls_back_to_english_then_to_the_key():
    node = __import__("shutil").which("node")
    if not node:
        pytest.skip("no node")
    from meshpool_harness.ui import server as SV
    os.environ["MH_TEST_UI_LANG"] = "ar"
    try:
        src = SV.i18n_script()
    finally:
        del os.environ["MH_TEST_UI_LANG"]
    src = src.replace('"ar": ', '"ar": ')
    prog = ("global.window = global; global.document = {documentElement: {}};"
            + src.replace("window.MP_STRINGS = ", "window.MP_STRINGS = Object.assign(", 1).replace(";\n/*", ", {});\n/*", 1)
            + "\nconst S = MP_STRINGS; S.cur.only_en = undefined; delete S.cur['onb.continue'];"
            "console.log(JSON.stringify([t('onb.continue'), t('nope.key'), t('x', {a: 1}), document.documentElement.dir]));")
    out = subprocess.run([node, "-"], input=prog, capture_output=True, text=True, timeout=30, encoding="utf-8")
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == ["Continue", "nope.key", "x", "rtl"]


# ---- the page in a real browser -----------------------------------------------------------------------------------
sync_api = pytest.importorskip("playwright.sync_api")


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


def _start(tmp: Path, lang: str, with_key: bool):
    home, mh = tmp / "home", tmp / "mh"
    for d in (home, mh):
        d.mkdir()
    mport, uport = _port(), _port()
    cfg = f"MESHPOOL_BASE_URL=http://127.0.0.1:{mport}/v1\n"
    (mh / "meshpool.config").write_text((f"MESHPOOL_API_KEY=test-key-1234\n" if with_key else "") + cfg)
    env = {k: v for k, v in os.environ.items() if not re.match(r"(OPENAI_|CODEX_|GITHUB_|GH_|MH_UI_LANG|MH_TEST_UI_LANG)", k)}
    env.update(HOME=str(home), MESHPOOL_HOME=str(mh), PYTHONPATH=str(REPO / "app"), PYTHONUTF8="1", MH_CLARITY="0",
               MH_SLOTS_DIR=str(tmp / "slots"), MH_TEST_UI_LANG=lang)
    env.pop("MESHPOOL_CONFIG", None)
    procs = [subprocess.Popen([sys.executable, str(REPO / "testkit" / "mock_llm.py"), str(mport), str(tmp / "mock.jsonl")],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL),
             subprocess.Popen([sys.executable, "-m", "meshpool_harness", "ui", "--no-browser", "--port", str(uport)],
                              cwd=str(REPO / "app"), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)]
    base = f"http://127.0.0.1:{uport}"
    _wait(base + "/")
    return base, procs


def _browser(pw):
    try:
        return pw.chromium.launch(**({"executable_path": os.environ["MH_TEST_CHROMIUM"]} if os.environ.get("MH_TEST_CHROMIUM") else {}))
    except Exception as e:  # noqa: BLE001
        if os.environ.get("CI"):
            raise
        pytest.skip(f"no Chromium for Playwright here: {e}")


def _shot(tmp_path, name):
    """Where a screenshot goes: tmp_path, so a test run never changes the repository. MH_UPDATE_DOC_SHOTS=1 writes the
    picture in docs/dev instead, to refresh the one the docs show."""
    out = (REPO / "docs" / "dev" / name) if os.environ.get("MH_UPDATE_DOC_SHOTS") == "1" else (tmp_path / name)
    out.parent.mkdir(parents=True, exist_ok=True)
    return out


def test_arabic_home_is_right_to_left_with_the_sidebar_on_the_right(tmp_path):
    base, procs = _start(tmp_path, "ar", with_key=True)
    try:
        with sync_api.sync_playwright() as pw:
            b = _browser(pw)
            pg = b.new_page(viewport={"width": 1280, "height": 860})
            errors = []
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.add_init_script("try { localStorage.setItem('mp_onbDone', '1'); } catch (e) {}")
            pg.goto(base + "/")
            pg.wait_for_selector("#newThread", timeout=30000)
            pg.wait_for_selector("#input", timeout=30000)
            assert pg.evaluate("document.documentElement.dir") == "rtl"
            assert pg.evaluate("document.documentElement.lang") == "ar"
            box = pg.evaluate("(() => { const r = document.querySelector('.side').getBoundingClientRect(); return [r.left, r.right, innerWidth]; })()")
            assert box[0] > box[2] / 2, box                       # the sidebar is on the right half
            assert pg.get_attribute("#input", "placeholder") == "ماذا تود أن تفعل؟"
            assert errors == [], errors
            pg.screenshot(path=str(_shot(tmp_path, "rtl-home.png")))
            b.close()
    finally:
        for p in procs:
            p.kill()


def test_arabic_onboarding_text_and_english_stays_left_to_right(tmp_path):
    (tmp_path / "ar").mkdir()
    base, procs = _start(tmp_path / "ar", "ar", with_key=False)
    base_en, procs_en = None, []
    try:
        with sync_api.sync_playwright() as pw:
            b = _browser(pw)
            pg = b.new_page(viewport={"width": 1280, "height": 860})
            pg.goto(base + "/")
            # a local endpoint counts as set up, and the folder step is optional (POLISH_DECISIONS.md D6), so the
            # app opens on the home page; open the key step by hand, as Settings does
            pg.wait_for_selector("#newThread", timeout=30000)
            pg.evaluate("() => { if (!document.querySelector('#onb')) { store('onbFull', 1); showOnboarding(); } }")
            pg.wait_for_selector("#onb h1", timeout=30000)
            # 0.0.47 made signing in the only first step: no key to paste, so the heading and the button say sign in
            assert pg.inner_text("#onb h1:visible") == "سجّل الدخول إلى meshpool"
            assert pg.inner_text("#oMpSign") == "تسجيل الدخول باستخدام meshpool"
            assert not re.search(r"\b(Sign|account|Use|Pricing)\b", pg.inner_text("#onb"))
            # the name reads left to right inside the Arabic line: its first letter is left of its last one
            assert pg.evaluate("""() => { const n = document.querySelector('#onb h1').firstChild, i = n.data.indexOf('meshpool');
              const at = k => { const r = document.createRange(); r.setStart(n, k); r.setEnd(n, k + 1); return r.getBoundingClientRect().left; };
              return at(i) < at(i + 7); }""")
            pg.screenshot(path=str(_shot(tmp_path, "rtl-onboarding.png")))
            (tmp_path / "en").mkdir()
            base_en, procs_en = _start(tmp_path / "en", "en", with_key=False)
            pg2 = b.new_page(viewport={"width": 1280, "height": 860})
            pg2.goto(base_en + "/")
            pg2.wait_for_selector("#newThread", timeout=30000)
            pg2.evaluate("() => { if (!document.querySelector('#onb')) { store('onbFull', 1); showOnboarding(); } }")
            pg2.wait_for_selector("#onb h1", timeout=30000)
            assert pg2.inner_text("#onb h1:visible") == "Sign in to meshpool"
            assert pg2.evaluate("document.documentElement.dir") == "ltr"
            assert pg2.evaluate("document.documentElement.lang") == "en"
            b.close()
    finally:
        for p in procs + procs_en:
            p.kill()
