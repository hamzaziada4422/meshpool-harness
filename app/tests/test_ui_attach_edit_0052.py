"""What you attached to a message, in a real browser against the real app server with the mock model: it all shows on the
message, comes along when the message is edited and sent again, and can be opened, changed and saved. With it: the box
in the rewind dialog, the tooltip of a button that was just pressed, and thumbs down."""
from __future__ import annotations

import base64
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
    tmp = tmp_path_factory.mktemp("attachedit")
    home, mh, proj = tmp / "home", tmp / "mh", tmp / "proj"
    for d in (home, mh, proj):
        d.mkdir()
    (proj / "costs.csv").write_text("item,cost\nrent,1200\n")
    mport, uport = _port(), _port()
    (mh / "meshpool.config").write_text(f"MESHPOOL_API_KEY=test-key-1234\nMESHPOOL_BASE_URL=http://127.0.0.1:{mport}/v1\n")
    env = {k: v for k, v in os.environ.items() if not re.match(r"(OPENAI_|CODEX_|GITHUB_|GH_)", k)}
    env.update(HOME=str(home), MESHPOOL_HOME=str(mh), PYTHONPATH=str(REPO / "app"), PYTHONUTF8="1", MH_CLARITY="0")
    env.pop("MESHPOOL_CONFIG", None)
    env["MH_SLOTS_DIR"] = str(tmp / "slots")        # never the real slot folder (conftest checks it)
    procs = [subprocess.Popen([sys.executable, str(REPO / "testkit" / "mock_llm.py"), str(mport), str(tmp / "mock.jsonl")],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)]
    log = open(tmp / "ui.log", "w")
    procs.append(subprocess.Popen([sys.executable, "-m", "meshpool_harness", "ui", "--no-browser", "--port", str(uport)],
                                  cwd=str(REPO / "app"), env=env, stdout=log, stderr=subprocess.STDOUT))
    base = f"http://127.0.0.1:{uport}"
    try:
        tok = re.search(r'token: "([^"]+)"', _wait(base + "/")).group(1)
        req = urllib.request.Request(base + "/api/projects", data=json.dumps({"action": "add", "path": str(proj)}).encode(),
                                     headers={"X-Meshpool-Token": tok, "Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=30).read()
        yield {"base": base, "proj": str(proj), "log": tmp / "ui.log", "mh": mh}
    finally:
        for p in procs:
            p.kill()
        log.close()


@pytest.fixture()
def page(app):
    with sync_api.sync_playwright() as pw:
        exe = os.environ.get("MH_TEST_CHROMIUM")     # a Chromium of another Playwright version, for local runs
        try:
            b = pw.chromium.launch(**({"executable_path": exe} if exe else {}))
        except Exception as e:  # noqa: BLE001
            if os.environ.get("CI"):
                raise                                 # CI installs Chromium: a missing browser must not pass quietly
            pytest.skip(f"no Chromium for Playwright here: {e}")
        pg = b.new_page(viewport={"width": 1280, "height": 860})
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.add_init_script("try { localStorage.setItem('mp_onbDone', '1'); } catch (e) {}")
        pg.goto(app["base"] + "/")
        pg.wait_for_selector("#newThread", timeout=30000)
        pg.wait_for_function("() => typeof S === 'object' && S.projects && S.projects.length > 0", timeout=30000)
        pg.errors = errors
        yield pg
        b.close()


def _send(pg, app, text, n_users):
    pg.fill("#input", text)
    pg.press("#input", "Enter")
    _idle(pg, app, n_users)


def _idle(pg, app, n_users):
    try:
        pg.wait_for_function("n => S.cur && S.cur.view && S.cur.view.state === 'idle' && "
                             "document.querySelectorAll('#col .msg-user').length === n && document.querySelector('#working') === null",
                             arg=n_users, timeout=90000)
    except Exception:  # noqa: BLE001
        pytest.fail("the chat did not finish\n" + app["log"].read_text(errors="replace")[-2000:])


PNG = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
EDITING = "#col .msg-user.editing"


def _attach(pg, *files):
    """files: (name, type, base64). Added as the paper clip adds them."""
    n = pg.evaluate("S.attachments.length")
    pg.set_input_files("#fileIn", [{"name": n_, "mimeType": t, "buffer": base64.b64decode(b)} for n_, t, b in files])
    pg.wait_for_function("n => S.attachments.length === n", arg=n + len(files))


def _pic(name):
    return name, "image/png", PNG.split(",")[1]


def _txt(name, text):
    return name, "text/csv", base64.b64encode(text.encode()).decode()


def _start(pg, app, text, *files):
    pg.evaluate("p => { newThread(); S.draft.project = p; S.draft.mode = 'auto'; renderHero(); }", app["proj"])
    if files:
        _attach(pg, *files)
    pg.fill("#input", text)
    pg.press("#input", "Enter")
    pg.wait_for_function("() => S.cur && S.cur.view && S.cur.view.workdir", timeout=60000)
    _idle(pg, app, 1)


def _msg(pg, i=0):
    return pg.locator("#col .msg-user .b").nth(i).inner_text()


def _pencil(pg, i=0):
    m = pg.locator("#col .msg-user").nth(i)
    m.hover()
    m.locator("[data-ma='edit']").click()
    pg.wait_for_selector(EDITING + " textarea", timeout=5000)


def _model_got(app, cid):
    """(text, pictures) of the last message as the model has it: the chat as it is saved."""
    from meshpool_harness import session_store as SS
    d = next(p.parent for p in app["mh"].rglob("session.json") if p.parent.name == cid)
    m = [m for m in SS.read(d)["messages"] if m["role"] == "user" and "[meshpool]" not in str(m["content"])[:20]][-1]["content"]
    m = m if isinstance(m, list) else [{"type": "text", "text": m}]
    return " ".join(p.get("text", "") for p in m), sum(p.get("type") == "image_url" for p in m)


def test_everything_attached_shows_and_is_sent_again_when_edited(page, app):
    _start(page, app, "What does this cost?", _pic("shop.png"), _txt("costs.csv", "item,cost\nrent,1200\n"), _txt("lease.csv", "rent,900\n"))
    for _ in range(2):                                          # at once, and after a reload
        assert all(n in _msg(page) for n in ("What does this cost?", "shop.png", "costs.csv", "lease.csv")), _msg(page)
        assert "Attached files" not in _msg(page)
        cid = page.evaluate("S.cur.id")
        page.reload()
        page.wait_for_function("() => typeof S === 'object' && S.booted", timeout=30000)
        page.evaluate("id => openThread(id)", cid)
        _idle(page, app, 1)
    assert "already in" not in page.evaluate("document.querySelector('#toasts')?.innerText || ''")

    _pencil(page)
    chips = page.locator(EDITING + " .att-chip span").all_inner_texts()
    assert chips == ["shop.png", "costs.csv", "lease.csv"]
    page.fill("#input", "a draft")
    page.fill(EDITING + " textarea", "What does that cost?")
    page.press(EDITING + " textarea", "Enter")
    page.wait_for_function("() => (document.querySelector('#col .msg-user .b')?.innerText || '').includes('that cost')", timeout=30000)
    _idle(page, app, 1)
    assert all(n in _msg(page) for n in ("shop.png", "costs.csv", "lease.csv")), _msg(page)
    assert page.evaluate("S.cur.log.filter(e => e.type === 'user').map(e => (e.images || []).length)") == [1]
    text, pictures = _model_got(app, cid)
    assert "What does that cost?" in text and pictures == 1      # the picture itself, not only its name
    assert page.evaluate("[document.querySelector('#input').value, S.attachments.length]") == ["a draft", 0]
    assert "Rewound" not in page.inner_text("#col")              # no file changed, so nothing is said

    # one taken off, by keyboard: the rest stays, and focus stays in the message
    _pencil(page)
    page.locator(EDITING + " .att-chip button").nth(0).focus()
    page.keyboard.press("Enter")
    assert page.locator(EDITING + " .att-chip span").all_inner_texts() == ["costs.csv", "lease.csv"]
    assert page.evaluate("!!document.activeElement.closest('.msg-user.editing')")
    page.click(EDITING + " [data-me='send']")
    page.wait_for_function("() => { const t = document.querySelector('#col .msg-user .b')?.innerText || ''; return t && !t.includes('shop.png'); }", timeout=30000)
    _idle(page, app, 1)
    assert "costs.csv" in _msg(page) and "lease.csv" in _msg(page)
    assert page.errors == [], page.errors


FIELD = """() => { const f = document.querySelector('#col .msg-user.editing textarea').getBoundingClientRect(),
  v = document.querySelector('#conv').getBoundingClientRect(); return [f.top - v.top, v.bottom - f.bottom]; }"""


@pytest.mark.parametrize("size", [(1280, 800), (560, 560)])
def test_the_field_stays_in_view_when_a_message_with_files_is_edited(page, app, size):
    _start(page, app, "hi there")
    page.set_viewport_size({"width": size[0], "height": size[1]})
    files = [_pic("till.png"), _pic("p1.png"), _txt("costs.csv", "item,cost\nrent,1200\n"), _txt("lease.csv", "rent,900\n"), _txt("units.csv", "a,b\n")]
    for n in (2, 3):
        _attach(page, *files)
        _send(page, app, f"What does this cost, round {n}?", n)
    top = "() => document.querySelectorAll('#col .msg-user')[2].getBoundingClientRect().top - document.querySelector('#conv').getBoundingClientRect().top"
    for room in range(8, 120, 16):                               # the message stands just below the top edge, at the end of the chat
        page.evaluate("() => { S.pinned = true; scrollConv(S.cur, true); }")
        page.evaluate("""([want, top]) => { const c = document.querySelector('#col'), f = [...c.children].find(x => x.dataset.fill) || c.appendChild(Object.assign(document.createElement('div'), {}));
          f.dataset.fill = '1'; f.style.height = '0px'; scrollConv(S.cur, true); const d = eval(top)() - want; f.style.height = Math.max(0, d) + 'px'; scrollConv(S.cur, true); }""", [room, top])
        page.wait_for_timeout(150)
        was = page.evaluate("document.querySelector('#conv').scrollTop")
        page.evaluate("document.querySelectorAll(\"#col .msg-user [data-ma='edit']\")[2].click()")
        page.wait_for_selector(EDITING + " textarea", timeout=5000)
        for typed in ("", " and", "\nmore\nlines"):
            page.locator(EDITING + " textarea").evaluate("(t, x) => { t.value += x; t.dispatchEvent(new Event('input')); }", typed)
            page.wait_for_timeout(120)
            above, below = page.evaluate(FIELD)
            assert above >= 0 and below >= 0, (room, typed, above, below)
        assert page.evaluate("document.activeElement === document.querySelector('.msg-user.editing textarea')")
        page.keyboard.press("Escape")
        page.wait_for_timeout(120)
        assert abs(page.evaluate("document.querySelector('#conv').scrollTop") - was) <= 1      # cancelled: as it was
    assert page.errors == [], page.errors


def test_a_picture_sent_without_a_word_can_be_edited_later(page, app):
    _start(page, app, "hi there")
    _attach(page, _pic("p1.png"))
    _send(page, app, "", 2)
    _pencil(page, 1)
    page.fill(EDITING + " textarea", "What is this?")
    page.press(EDITING + " textarea", "Enter")
    page.wait_for_function("() => (document.querySelectorAll('#col .msg-user .b')[1]?.innerText || '').includes('What is this?')", timeout=30000)
    _idle(page, app, 2)
    text, pictures = _model_got(app, page.evaluate("S.cur.id"))
    assert "What is this?" in text and pictures == 1 and "p1.png" in _msg(page, 1)
    assert page.errors == [], page.errors


def test_try_again_and_rewind_keep_the_picture(page, app):
    _start(page, app, "What is this?", _pic("till.png"), _txt("lease.csv", "rent,900\n"))
    page.fill("#input", "")
    ep = page.evaluate("S.cur.view.epoch")
    page.locator("#col .racts010 [data-ra='retry']").last.click(force=True)
    page.wait_for_function("e => S.cur.view.epoch !== e", arg=ep, timeout=30000)
    page.wait_for_function("() => document.querySelectorAll('#col .msg-user').length === 1", timeout=30000)
    _idle(page, app, 1)
    assert "till.png" in _msg(page) and "lease.csv" in _msg(page), _msg(page)

    page.locator("#col .msg-user").nth(0).hover()
    page.locator("#col .msg-user [data-ma='rewind']").click()
    box = page.locator("#dlgCk").bounding_box()
    assert round(box["width"]) == 16 and round(box["height"]) == 16, box
    page.click(".dlg [data-a='1']")
    page.wait_for_function("() => document.querySelectorAll('#col .msg-user').length === 0", timeout=30000)
    page.wait_for_function("() => S.attachments.length === 2", timeout=10000)
    assert sorted(page.locator("#attachRow .att-chip span").all_inner_texts()) == ["lease.csv", "till.png"]
    assert page.input_value("#input") == "What is this?" and "Rewound" not in page.inner_text("#col")
    assert page.errors == [], page.errors


def test_a_lost_picture_is_named_and_nothing_is_sent_without_it(page, app):
    _start(page, app, "What is this?", _pic("till.png"))

    def lost(route):
        r = route.fetch()
        route.fulfill(response=r, json=dict(r.json(), images=[{"name": "till.png", "gone": True}]))
    page.route("**/rewind", lost)
    _pencil(page)
    page.fill(EDITING + " textarea", "What is that?")
    page.press(EDITING + " textarea", "Enter")
    page.wait_for_selector(".toast", timeout=30000)
    assert "till.png" in page.inner_text("#toasts") and "nothing was sent" in page.inner_text("#toasts")
    assert page.input_value("#input") == "What is that?" and page.locator("#col .msg-user").count() == 0
    assert page.errors == [], page.errors


def test_a_change_to_my_attached_file_is_saved(page, app):
    _start(page, app, "What are my sales?", _txt("sales.csv", "month,sales\nJan,120\n"))
    page.click("#col .msg-user .flink")
    page.wait_for_selector("#pvAlt:visible", timeout=30000)
    page.locator("#pvAlt:visible").first.click()
    page.wait_for_selector("#edTa", timeout=30000)
    page.fill("#edTa", "month,sales\nJan,120\nFeb,140\n")
    page.click("#edSave")
    page.wait_for_function("() => document.querySelector('#edSt').textContent === 'Saved'", timeout=15000)
    kept = list(app["mh"].glob("runs/_uploads/chat-*/sales.csv"))
    assert [k.read_text() for k in kept] == ["month,sales\nJan,120\nFeb,140\n"]
    # changed on disk meanwhile: it asks, and nothing is lost
    kept[0].write_text("other\n")
    page.evaluate("clearInterval(EDX.poll)")
    page.fill("#edTa", "mine\n")
    page.click("#edSave")
    page.wait_for_selector("#edWarn:not([hidden]) .btn", timeout=15000)
    assert kept[0].read_text() == "other\n" and page.input_value("#edTa") == "mine\n"
    page.locator("#edWarn .btn.danger").click()
    page.wait_for_function("() => document.querySelector('#edSt').textContent === 'Saved'", timeout=15000)
    assert kept[0].read_text() == "mine\n"
    assert page.errors == [], page.errors


def test_a_pressed_button_leaves_no_tooltip_behind(page, app):
    _start(page, app, "hi there")
    m = page.locator("#col .msg-user").nth(0)
    m.hover()
    b = m.locator("[data-ma='edit']").bounding_box()
    page.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    page.wait_for_timeout(120)
    page.mouse.down()
    page.mouse.up()
    page.wait_for_selector(EDITING, timeout=5000)
    page.wait_for_timeout(900)                                   # longer than the pause before a tooltip
    assert page.locator(".tip").count() == 0
    page.keyboard.press("Escape")
    page.mouse.move(5, 700)
    m.hover()
    m.locator("[data-ma='copy']").hover()
    page.wait_for_selector(".tip", timeout=5000)                 # hovering still names the button
    assert page.errors == [], page.errors


def test_thumbs_down_asks_what_to_change(page, app):
    _start(page, app, "hi there")
    page.fill("#input", "my draft")
    page.locator("#col .racts010 [data-ra='down']").last.click(force=True)
    page.wait_for_selector(".toast", timeout=5000)
    assert "Thanks. Tell meshpool what to change." in page.inner_text("#toasts")
    assert page.evaluate("[document.activeElement.id, document.activeElement.value]") == ["input", "my draft"]
    assert page.errors == [], page.errors
