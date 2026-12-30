"""Uploads in the running page: a file that can't be read is named and skipped, big files arrive whole, and nothing
hangs. FileReader had no error handler, so one locked file held the chat for good, and every file went as base64 inside
one request, so three of 100 MB never arrived.

A reading that never ends is given up after window.UPLOAD_STALL_MS (the page's own limit when it is not set)."""
from __future__ import annotations

import hashlib
import json
import sys
import time
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sync_api = pytest.importorskip("playwright.sync_api")

from ui_rig import rig_fixture  # noqa: E402

rig = rig_fixture("bringup")
MB = 1024 * 1024
SEEN = """() => { window.__toasts = []; new MutationObserver(ms => ms.forEach(m => m.addedNodes.forEach(n => {
    if (String(n.className || '').includes('toast')) window.__toasts.push(n.innerText); }))).observe(document.body, {childList: true, subtree: true}); }"""


@pytest.fixture()
def page(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg)
        pg.evaluate(SEEN)
        yield pg
        pg.context.browser.close()


def _pick(pg, files, into="pick"):
    """Real files on the disk, as a file box gives them to the page: window[into]."""
    pg.evaluate("id => { document.getElementById(id)?.remove(); const i = document.createElement('input'); i.type = 'file'; i.multiple = true; "
                "i.id = id; i.style.display = 'none'; document.body.append(i); }", into)
    pg.set_input_files(f"#{into}", [str(f) for f in files])


def _attach(pg, into="pick"):
    pg.evaluate("id => { window.__done = false; Promise.resolve(addAttachments([...document.getElementById(id).files])).finally(() => { window.__done = true; }); }", into)


def _chips(pg):
    return pg.evaluate("() => S.attachments.map(a => a.name)")


def _said(pg) -> str:
    return pg.evaluate("() => window.__toasts.join(' | ') + ' ' + document.querySelector('#attachRow').innerText + ' ' + document.querySelector('#col')?.innerText")


def _kept(rig, pg) -> dict:
    d = rig.mh / "runs" / "_uploads" / f"chat-{pg.evaluate('() => S.cur.id')}"
    return {p.name: p for p in d.iterdir()} if d.is_dir() else {}


def _sent(rig, pg, text, secs=60):
    pg.fill("#input", text)
    pg.press("#input", "Enter")
    pg.wait_for_function("t => (S.cur?.log || []).some(e => e.type === 'user' && String(e.text).includes(t))", arg=text, timeout=secs * 1000)


def test_a_file_that_cannot_be_read_is_named_and_the_others_go(rig, page, tmp_path):
    files = [tmp_path / n for n in ("first.txt", "locked away.txt", "last.txt")]
    for f in files:
        f.write_text(f"this is {f.name}")
    _pick(page, files)
    files[1].unlink()                                       # picked, then gone: the browser can't read it any more
    _attach(page)
    page.wait_for_function("() => window.__done", timeout=15000)
    assert _chips(page) == ["first.txt", "last.txt"]
    assert "locked away.txt" in _said(page)
    _sent(rig, page, "Read these two")
    kept = _kept(rig, page)
    assert sorted(kept) == ["first.txt", "last.txt"] and kept["last.txt"].read_text() == "this is last.txt"
    assert page.errors == []


def test_a_reading_that_never_ends_is_given_up(rig, page, tmp_path):
    """A file still only in the cloud: the bytes never come. The good file beside it stays."""
    for n in ("good.txt", "cloud only.txt"):
        (tmp_path / n).write_text(n)
    page.evaluate("""() => { window.UPLOAD_STALL_MS = 1500;
        const real = FileReader.prototype.readAsDataURL, open = XMLHttpRequest.prototype.open, send = XMLHttpRequest.prototype.send, fetch0 = window.fetch;
        FileReader.prototype.readAsDataURL = function (f) { if (f.name !== 'cloud only.txt') real.call(this, f); };
        XMLHttpRequest.prototype.open = function (m, u, ...r) { this.__u = u; return open.call(this, m, u, ...r); };
        XMLHttpRequest.prototype.send = function (b) { if (!/cloud(%20|\\+| )only/.test(this.__u)) send.call(this, b); };
        window.fetch = (u, o) => /cloud(%20|\\+| )only/.test(String(u?.url || u)) ? new Promise((ok, no) => o?.signal?.addEventListener('abort', () => no(new DOMException('x', 'AbortError')))) : fetch0(u, o); }""")
    _pick(page, [tmp_path / "cloud only.txt", tmp_path / "good.txt"])
    _attach(page)
    page.wait_for_function("() => window.__done && !document.querySelector('#attachRow')?.innerText.includes('cloud only')", timeout=12000)
    assert _chips(page) == ["good.txt"] and "cloud only.txt" in _said(page)


def test_three_files_of_100_mb_arrive_whole_while_the_app_answers(rig, page, tmp_path):
    files = [tmp_path / f"data room {i}.bin" for i in (1, 2, 3)]
    for i, f in enumerate(files):
        f.write_bytes((f"{i}".encode() * 1023 + b"\n") * (100 * 1024))
    want = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in files}
    _pick(page, files)
    page.evaluate("() => { window.__gap = 0; let t = performance.now(); setInterval(() => { const n = performance.now(); window.__gap = Math.max(window.__gap, n - t); t = n; }, 50); }")
    # Playwright's own driver process ended when the page sent two or three of these files as text, and the app did not: a request the app
    # refuses for its size gets here the answer it gives in a plain Chromium (tried with two and with three files).
    page.evaluate("""() => { const f = window.fetch; window.fetch = (u, o) => typeof o?.body === 'string' && o.body.length > 260 * 1024 * 1024
        ? Promise.resolve(new Response('{"error": "File is larger than 260 MB."}', {status: 400, headers: {'Content-Type': 'application/json'}})) : f(u, o); }""")
    t0, slow = time.time(), 0.0
    _attach(page)
    page.wait_for_function("() => window.__done", timeout=60000)
    page.fill("#input", "Here are three")
    page.press("#input", "Enter")
    while time.time() - t0 < 75 and not page.evaluate("() => (S.cur?.log || []).some(e => e.type === 'user') || window.__toasts.length > 0"):
        a = time.time()
        urllib.request.urlopen(rig.base + "/", timeout=30).read()
        slow = max(slow, time.time() - a)
        page.wait_for_timeout(200)
    peak = [ln for ln in Path(f"/proc/{rig.proc.pid}/status").read_text().splitlines() if ln.startswith("VmHWM")] if sys.platform == "linux" else []
    print(json.dumps({"seconds": round(time.time() - t0, 1), "page stood still ms": round(page.evaluate("window.__gap")), "app answered in s": round(slow, 2),
                      "app peak": peak, "said": page.evaluate("window.__toasts")}))
    kept = _kept(rig, page) if page.evaluate("() => !!S.cur") else {}
    assert {n: hashlib.sha256(p.read_bytes()).hexdigest() for n, p in kept.items()} == want, _said(page)[-400:]
    assert page.evaluate("window.__gap") < 2000 and slow < 5


def test_a_file_over_the_limit_is_said_at_once(rig, page):
    page.evaluate("() => { const f = new File(['x'], 'huge.bin'); Object.defineProperty(f, 'size', {value: 151 * 1024 * 1024}); window.__done = false; "
                  "Promise.resolve(addAttachments([f])).finally(() => { window.__done = true; }); }")
    page.wait_for_function("() => window.__done", timeout=5000)
    assert _chips(page) == [] and "huge.bin" in _said(page) and "150 MB" in _said(page)


def test_what_was_typed_and_the_files_stay_when_sending_fails(rig, page, tmp_path):
    (tmp_path / "a.txt").write_text("a")
    _pick(page, [tmp_path / "a.txt"])
    _attach(page)
    page.wait_for_function("() => window.__done", timeout=10000)
    page.route("**/send", lambda r: r.abort())
    page.fill("#input", "Read my file")
    page.press("#input", "Enter")
    page.wait_for_function("() => window.__toasts.length > 0", timeout=20000)
    page.wait_for_function("() => document.querySelector('#input').value === 'Read my file' && S.attachments.length === 1", timeout=10000)


@pytest.mark.parametrize("gone", [False, True], ids=["all readable", "one unreadable"])
def test_an_unreadable_file_in_a_project_is_named_and_the_next_is_added(rig, page, tmp_path, gone):
    for n in ("gone.txt", "fine.txt"):
        (tmp_path / n).write_text(n)
    pid = page.evaluate("async () => (await post('/api/pj', {name: 'Upload test'})).id")
    page.evaluate("id => openProject(id)", pid)
    page.wait_for_selector("#pjFileIn", state="attached")
    _pick(page, [tmp_path / "gone.txt", tmp_path / "fine.txt"], "pjpick")
    if gone:
        (tmp_path / "gone.txt").unlink()
    page.evaluate("() => { const dt = new DataTransfer(); for (const f of document.getElementById('pjpick').files) dt.items.add(f); "
                  "const i = document.getElementById('pjFileIn'); i.files = dt.files; i.dispatchEvent(new Event('change')); }")
    page.wait_for_function("() => document.querySelector('#col').innerText.includes('fine.txt')", timeout=10000)
    shown = page.inner_text("#col")
    if gone:
        assert "gone.txt" not in shown and "gone.txt" in " ".join(page.evaluate("window.__toasts"))
    else:
        assert "gone.txt" in shown


def test_every_place_that_reads_a_file_says_what_happens_when_it_cannot():
    """The message box, Projects, Skills and Plugins: a reader without an error handler waits for good."""
    ui = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"
    bare = [f"{f.name}:{n}" for f in sorted(ui.glob("*.js")) for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1)
            if "new FileReader" in line and "onerror" not in line]
    assert not bare, bare
