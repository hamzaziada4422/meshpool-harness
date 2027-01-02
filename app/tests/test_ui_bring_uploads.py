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
    if (n.classList?.contains('toast')) window.__toasts.push(n.innerText); }))).observe(document.body, {childList: true, subtree: true}); }"""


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


# ---------------------------------------------------------------- more files that can't be read, and right ones that must raise nothing
def _uploads(rig) -> list[str]:
    """What waits in the uploads folder outside the chats: nothing, once a message went or a file was taken off again."""
    d = rig.mh / "runs" / "_uploads"
    return sorted(p.name for p in d.iterdir() if not p.name.startswith("chat-")) if d.is_dir() else []


def _slow(pg, bytes_a_second):
    """The real page and the real app, over a slow line: an upload can be met in the middle. 0: as fast as it is."""
    pg.__dict__.setdefault("cdp", pg.context.new_cdp_session(pg)).send("Network.emulateNetworkConditions", {
        "offline": False, "latency": 0, "downloadThroughput": -1, "uploadThroughput": bytes_a_second or -1})


def _users(pg):
    return pg.evaluate("() => (S.cur?.log || []).filter(e => e.type === 'user').map(e => e.text)")


def _until(what, secs=15):
    end = time.time() + secs
    while time.time() < end:
        if what():
            return True
        time.sleep(0.1)
    return False


BUSY = "() => S.attachments.some(a => a.busy)"
IDLE_UP = "() => !S.attachments.some(a => a.busy)"


def test_two_missing_files_are_named_together_and_a_folder_too(rig, page, tmp_path):
    for n in ("renamed.csv", "missing.pdf", "right.txt"):
        (tmp_path / n).write_text(n)
    _pick(page, [tmp_path / n for n in ("renamed.csv", "missing.pdf", "right.txt")])
    (tmp_path / "renamed.csv").rename(tmp_path / "other.csv")
    (tmp_path / "missing.pdf").unlink()
    _attach(page)
    page.wait_for_function("() => window.__done", timeout=15000)
    assert _chips(page) == ["right.txt"]
    told = [t for t in page.evaluate("window.__toasts") if "can't be read" in t]
    assert len(told) == 1 and "renamed.csv" in told[0] and "missing.pdf" in told[0] and "right.txt" not in told[0]
    # a folder dropped on the box is a File too, and no reading of it ever succeeds
    page.evaluate("""() => { const f = new File(['x'.repeat(4096)], 'Data room'); f.slice = () => ({arrayBuffer: () => Promise.reject(new DOMException('', 'NotFoundError'))});
        const send = XMLHttpRequest.prototype.send; XMLHttpRequest.prototype.send = function (b) { b === f ? setTimeout(() => this.onerror()) : send.call(this, b); };
        window.__done = false; addAttachments([f]).finally(() => { window.__done = true; }); }""")
    page.wait_for_function("() => window.__done", timeout=15000)
    assert _chips(page) == ["right.txt"] and "Data room can't be read" in _said(page)


@pytest.mark.parametrize("when", ["before it is attached", "while it is sent"])
def test_a_file_saved_again_arrives_whole_never_half_of_each(rig, page, tmp_path, when):
    """Either the new one arrives whole, or it is named and left out: never the start of the old one with the end of the new one."""
    f = tmp_path / "ledger.csv"
    before = set((rig.mh / "runs" / "_uploads").glob("*/ledger.csv"))      # the case before this one may have left its own
    f.write_bytes(b"old," * MB)
    page.wait_for_timeout(1100)                              # the browser tells two versions apart by the second
    _pick(page, [f])
    if when == "while it is sent":
        _slow(page, 1 * MB)
        _attach(page)
        page.wait_for_function("() => S.attachments[0]?.pct > 45", timeout=10000)
        f.write_bytes(b"new;" * (MB + 9))
        _slow(page, 0)
    else:
        f.write_bytes(b"new;" * (MB + 9))
        _attach(page)
    page.wait_for_function("() => window.__done", timeout=30000)
    got = page.evaluate("() => S.attachments.map(a => a.upload || '')")
    if got:
        assert Path(got[0]).read_bytes() in (b"old," * MB, b"new;" * (MB + 9))
    else:
        assert "ledger.csv can't be read" in _said(page) and _until(lambda: set((rig.mh / "runs" / "_uploads").glob("*/ledger.csv")) <= before)


def test_right_files_go_as_they_are_and_nothing_is_said(rig, page, tmp_path):
    """Arabic, emoji, a comma, 200 letters, a percent sign, nothing inside, a picture: each whole, under its own name."""
    before = _uploads(rig)
    names = ["ميزانية الفرع 2025.csv", "\U0001f680 launch.txt", "report v1.2, final.txt", "ن" * 90 + ".txt", "50%25 off & more #1.txt", "Makefile", "empty.txt"]
    for n in names:
        (tmp_path / n).write_text("" if n == "empty.txt" else f"inside {n}")
    from PIL import Image
    Image.new("RGB", (40, 30), "red").save(tmp_path / "till.png")
    _pick(page, [tmp_path / n for n in [*names, "till.png"]])
    _attach(page)
    page.wait_for_function("() => window.__done", timeout=20000)
    assert _chips(page) == [*names, "till.png"] and page.evaluate("window.__toasts") == []
    _sent(rig, page, "Here they are")
    kept = _kept(rig, page)
    assert sorted(kept) == sorted([*names, "till.png"]) and all((tmp_path / n).read_bytes() == p.read_bytes() for n, p in kept.items())
    assert _until(lambda: _uploads(rig) == before) and page.errors == []


# ---------------------------------------------------------------- Send before the files are in
def test_send_waits_for_the_files_and_goes_once(rig, page, tmp_path):
    (tmp_path / "slow.bin").write_bytes(b"s" * 3 * MB)
    _pick(page, [tmp_path / "slow.bin"])
    _slow(page, 1.5 * MB)
    _attach(page)
    page.wait_for_function(BUSY)
    page.fill("#input", "Send me when ready")
    for _ in range(3):
        page.press("#input", "Enter")
    assert page.input_value("#input") == "Send me when ready" and "as soon as the files are in" in page.inner_text("#attachHint")
    page.wait_for_function("() => +document.querySelector('.att-up')?.getAttribute('aria-valuenow') > 10", timeout=10000)
    page.wait_for_function("() => (S.cur?.log || []).some(e => e.type === 'user')", timeout=30000)
    _slow(page, 0)
    page.wait_for_timeout(1500)
    assert len([t for t in _users(page) if "Send me when ready" in t]) == 1 and page.input_value("#input") == ""
    assert _kept(rig, page)["slow.bin"].read_bytes() == b"s" * 3 * MB and page.locator("#attachHint").count() == 0


def test_a_waiting_message_can_be_taken_back(rig, page, tmp_path):
    (tmp_path / "slow.bin").write_bytes(b"s" * 2 * MB)
    _pick(page, [tmp_path / "slow.bin"])
    _slow(page, 1 * MB)
    _attach(page)
    page.fill("#input", "Not yet")
    page.press("#input", "Enter")
    page.click("#attachHint button")
    page.wait_for_function(IDLE_UP, timeout=20000)
    page.wait_for_timeout(700)
    assert page.input_value("#input") == "Not yet" and _chips(page) == ["slow.bin"] and page.evaluate("() => !S.cur")
    assert page.locator("#attachHint").count() == 0


def test_a_file_that_fails_after_send_was_pressed_is_left_out_and_the_message_goes(rig, page, tmp_path):
    for n in ("good.txt", "cloud only.txt"):
        (tmp_path / n).write_text(n)
    page.evaluate("""() => { window.UPLOAD_STALL_MS = 2500; const open = XMLHttpRequest.prototype.open, send = XMLHttpRequest.prototype.send;
        XMLHttpRequest.prototype.open = function (m, u, ...r) { this.__u = u; return open.call(this, m, u, ...r); };
        XMLHttpRequest.prototype.send = function (b) { if (!/cloud%20only/.test(this.__u)) send.call(this, b); }; }""")
    _pick(page, [tmp_path / "good.txt", tmp_path / "cloud only.txt"])
    _attach(page)
    page.wait_for_function("() => S.attachments.some(a => a.upload)")
    page.fill("#input", "Go with what works")
    page.press("#input", "Enter")
    page.wait_for_function("() => (S.cur?.log || []).some(e => e.type === 'user')", timeout=20000)
    assert sorted(_kept(rig, page)) == ["good.txt"] and "cloud only.txt took too long to read" in _said(page)


def test_when_no_file_could_be_read_the_message_stays(rig, page, tmp_path):
    (tmp_path / "gone.pdf").write_text("x")
    _pick(page, [tmp_path / "gone.pdf"])
    (tmp_path / "gone.pdf").unlink()
    page.fill("#input", "What does it say?")
    _attach(page)
    page.press("#input", "Enter")
    page.wait_for_function("() => window.__toasts.some(t => t.includes('gone.pdf'))", timeout=15000)
    page.wait_for_timeout(700)
    assert page.input_value("#input") == "What does it say?" and page.evaluate("() => !S.cur") and page.locator("#attachHint").count() == 0


def test_a_message_that_waits_never_goes_to_another_chat(rig, page, tmp_path):
    (tmp_path / "slow.bin").write_bytes(b"s" * 2 * MB)
    rig.say(page, "First chat")
    first = page.evaluate("() => S.cur.id")
    page.evaluate("() => newThread()")
    _pick(page, [tmp_path / "slow.bin"])
    _slow(page, 1 * MB)
    _attach(page)
    page.fill("#input", "Only for the new chat")
    page.press("#input", "Enter")
    page.wait_for_selector("#attachHint")
    page.evaluate("id => openThread(id)", first)
    page.wait_for_function("() => window.__done", timeout=20000)
    page.wait_for_timeout(700)
    assert page.evaluate("() => S.cur.id") == first and not any("Only for the new chat" in t for t in _users(page))
    assert "was not sent" in _said(page)


# ---------------------------------------------------------------- taken off, cut off, refused
def test_a_file_taken_off_leaves_no_copy(rig, page, tmp_path):
    for n in ("slow.bin", "done.txt"):
        (tmp_path / n).write_bytes(b"s" * (4 * MB if n == "slow.bin" else 9))
    before = _uploads(rig)
    _pick(page, [tmp_path / "done.txt"])
    _attach(page)
    page.wait_for_function("() => S.attachments[0]?.upload")
    page.click("#attachRow .att-chip button[data-i]")
    assert _until(lambda: _uploads(rig) == before), "taken off after it was in"
    _pick(page, [tmp_path / "slow.bin"], "pick2")
    _slow(page, 1 * MB)
    _attach(page, "pick2")
    assert _until(lambda: len(_uploads(rig)) > len(before)), "the upload began"
    page.click("#attachRow .att-chip button[data-i]")
    page.wait_for_function("() => window.__done", timeout=5000)
    assert _until(lambda: _uploads(rig) == before), "taken off on its way"
    assert _chips(page) == [] and page.evaluate("window.__toasts") == [] and page.errors == []


def test_a_line_that_drops_once_is_tried_again(rig, page, tmp_path):
    (tmp_path / "a.txt").write_text("whole")
    cut = []
    page.route("**/api/upload?*", lambda r: r.continue_() if cut else (cut.append(1), r.abort("connectionreset")))
    _pick(page, [tmp_path / "a.txt"])
    _attach(page)
    page.wait_for_function("() => window.__done", timeout=15000)
    assert cut and page.evaluate("() => !!S.attachments[0]?.upload") and page.evaluate("window.__toasts") == []


def test_when_the_app_goes_away_the_message_and_the_files_wait_for_it(rig, page, tmp_path):
    import signal
    (tmp_path / "in already.txt").write_text("first")
    (tmp_path / "on its way.bin").write_bytes(b"w" * 6 * MB)
    _pick(page, [tmp_path / "in already.txt"])
    _attach(page)
    page.wait_for_function("() => S.attachments[0]?.upload")
    _pick(page, [tmp_path / "on its way.bin"], "pick2")
    _slow(page, 1 * MB)
    _attach(page, "pick2")
    page.fill("#input", "Both, please")
    page.press("#input", "Enter")
    page.wait_for_function("() => S.attachments[1]?.pct > 5", timeout=10000)
    rig.proc.send_signal(signal.SIGKILL)
    rig.proc.wait(20)
    page.wait_for_function("() => window.__toasts.some(t => t.includes('stopped answering'))", timeout=30000)
    assert page.input_value("#input") == "Both, please" and _chips(page) == ["in already.txt", "on its way.bin"]
    assert "Try again" in page.inner_text("#attachRow")
    _slow(page, 0)
    rig.start()
    page.press("#input", "Enter")
    page.wait_for_function("() => (S.cur?.log || []).some(e => e.type === 'user')", timeout=40000)
    kept = _kept(rig, page)
    assert sorted(kept) == ["in already.txt", "on its way.bin"] and kept["on its way.bin"].read_bytes() == b"w" * 6 * MB
    assert len(_users(page)) == 1


@pytest.mark.skipif(sys.platform != "linux", reason="the limit on a running program is Linux")
def test_a_disk_that_takes_no_more_is_said_and_the_file_can_go_later(rig, page, tmp_path):
    import resource
    (tmp_path / "big.bin").write_bytes(b"b" * 5 * MB)
    page.fill("#input", "Keep these words")
    was = resource.prlimit(rig.proc.pid, resource.RLIMIT_FSIZE, (2 * MB, resource.RLIM_INFINITY))
    before = _uploads(rig)
    try:
        _pick(page, [tmp_path / "big.bin"])
        _attach(page)
        page.wait_for_function("() => window.__done", timeout=15000)
        assert "Couldn't save big.bin" in _said(page) and _chips(page) == ["big.bin"] and _uploads(rig) == before
    finally:
        resource.prlimit(rig.proc.pid, resource.RLIMIT_FSIZE, was)
    page.click("#attachRow [data-up]")
    page.wait_for_function("() => S.attachments[0]?.upload", timeout=10000)
    assert page.input_value("#input") == "Keep these words"


def test_a_message_that_did_not_go_comes_back_before_what_was_typed_since(rig, page, tmp_path):
    for n in ("a.txt", "b.txt"):
        (tmp_path / n).write_text(n)
    _pick(page, [tmp_path / "a.txt"])
    _attach(page)
    page.wait_for_function("() => window.__done")
    _pick(page, [tmp_path / "b.txt"], "pick2")
    held = []
    page.route("**/send", lambda r: held.append(r))
    page.fill("#input", "First message")
    page.press("#input", "Enter")
    assert _until(lambda: page.wait_for_timeout(100) or bool(held))
    page.fill("#input", "typed meanwhile")
    _attach(page, "pick2")
    page.wait_for_function("() => window.__done")
    held[0].abort()
    page.wait_for_function("() => S.attachments.length === 2", timeout=10000)
    assert page.input_value("#input") == "First message\n\ntyped meanwhile" and _chips(page) == ["a.txt", "b.txt"]
    page.unroute("**/send")
    page.press("#input", "Enter")
    page.wait_for_function("() => (S.cur?.log || []).some(e => e.type === 'user')", timeout=20000)
    assert sorted(_kept(rig, page)) == ["a.txt", "b.txt"]


def test_enter_and_typing_right_after_a_failed_send_are_not_lost(rig, page):
    held, slow = [], []
    page.route("**/send", lambda r: held.append(r))
    page.route("**/api/threads/*", lambda r: slow.append(r) if "discard" in (r.request.post_data or "") else r.continue_())
    page.fill("#input", "First message")
    page.press("#input", "Enter")
    assert _until(lambda: page.wait_for_timeout(100) or bool(held))
    held[0].abort()
    assert _until(lambda: page.wait_for_timeout(100) or bool(slow))         # the empty chat is being thrown away, slowly
    assert page.input_value("#input") == "First message" and page.evaluate("S.cur") is None
    page.press("#input", "End")
    page.keyboard.type(" and more")
    page.unroute("**/send")
    slow[0].continue_()
    page.wait_for_timeout(500)
    assert page.input_value("#input") == "First message and more"
    page.press("#input", "Enter")
    page.wait_for_function("() => (S.cur?.log || []).some(e => e.type === 'user' && e.text.includes('and more'))", timeout=20000)


def test_a_large_picture_goes_as_a_file(rig, page, tmp_path):
    import os as _os
    from PIL import Image
    Image.frombytes("RGB", (1800, 1800), _os.urandom(1800 * 1800 * 3)).save(tmp_path / "wall plan.png")
    assert (tmp_path / "wall plan.png").stat().st_size > 8 * MB
    _pick(page, [tmp_path / "wall plan.png"])
    _attach(page)
    page.wait_for_selector("#attachRow img[src^='blob:']")
    page.wait_for_function("() => window.__done", timeout=20000)
    assert page.evaluate("() => !!S.attachments[0].upload && !S.attachments[0].data")
    _sent(rig, page, "What is on the plan")
    assert list(_kept(rig, page)) == ["wall plan.png"]


def test_a_window_loaded_again_says_which_file_was_not_in(rig, page):
    """The small window keeps what is attached over a reload; a file still on its way can't come back."""
    page.evaluate("() => { S.attachments = [{name: 'half.pdf', busy: true, pct: 40}, {name: 'in.pdf', upload: '/x/in.pdf', size: 9}]; renderAttach(); }")
    page.wait_for_function("() => window.__toasts.length > 0")
    assert _chips(page) == ["in.pdf"] and "half.pdf was not in yet" in _said(page)


# ---------------------------------------------------------------- Skills and Plugins
def test_skills_name_the_file_that_cannot_be_read_and_add_the_other(rig, page, tmp_path):
    for n in ("gone", "tidy"):
        (tmp_path / f"{n}.md").write_text(f"---\nname: {n}-notes\ndescription: Tidy the notes\n---\nTidy them.\n")
    page.evaluate("() => openSettings('skills')")
    page.wait_for_selector("#skFile", state="attached")
    _pick(page, [tmp_path / "gone.md", tmp_path / "tidy.md"], "skpick")
    (tmp_path / "gone.md").unlink()
    page.evaluate("() => { const dt = new DataTransfer(); for (const f of document.getElementById('skpick').files) dt.items.add(f); "
                  "const i = document.getElementById('skFile'); i.files = dt.files; i.dispatchEvent(new Event('change')); }")
    page.wait_for_function("() => document.getElementById('skRes').textContent.includes('gone.md')", timeout=15000)
    assert "gone.md can't be read" in page.inner_text("#skRes") and page.errors == []
    assert page.evaluate("() => S.skills.some(s => /tidy/.test(s.name || s.id))"), page.inner_text("#skRes")


@pytest.mark.parametrize("how", ["gone", "never ends"])
def test_a_plugin_that_cannot_be_read_is_said(rig, page, tmp_path, how):
    (tmp_path / "tool.zip").write_bytes(b"PK")
    page.evaluate("() => openSettings('plugins')")
    page.wait_for_selector("#plFile", state="attached")
    _pick(page, [tmp_path / "tool.zip"], "plpick")
    if how == "gone":
        (tmp_path / "tool.zip").unlink()
    else:
        page.evaluate("() => { window.UPLOAD_STALL_MS = 900; FileReader.prototype.readAsDataURL = () => {}; }")
    page.evaluate("() => { const dt = new DataTransfer(); dt.items.add(document.getElementById('plpick').files[0]); "
                  "const i = document.getElementById('plFile'); i.files = dt.files; i.dispatchEvent(new Event('change')); }")
    page.wait_for_function("() => document.getElementById('plRes').textContent.includes('tool.zip')", timeout=15000)
    assert ("can't be read" if how == "gone" else "took too long") in page.inner_text("#plRes") and page.errors == []


# ---------------------------------------------------------------- files put back by Undo or Edit
def test_the_page_writes_the_line_that_names_files_as_python_does(page):
    from meshpool_harness.ui import message_files as MF
    where = "the project folder"
    for names in (["a.csv"], ["Makefile", "b.pdf"], ["b.pdf", "Makefile", "c.csv"], ["report v1.2, final.pdf", "x.txt"], ["LICENSE", "Makefile"],
                  ["دفتر", "ميزانية.xlsx"]):
        got = page.evaluate("([l, w]) => attLines(l.map(p => ({path: p, where: w})))", [names, "in " + where])
        assert got == MF.note_lines(names, [], where), names
        assert page.evaluate("t => splitAtt(t).files", "Read" + got) == names


# ---------------------------------------------------------------- the answer to Send gets lost; a new chat with files in the box
def test_a_message_that_went_is_not_asked_for_again_when_its_answer_was_lost(rig, page, tmp_path):
    """The box said "meshpool no longer has ledger.csv" at each press, though the chat had the message and the file."""
    _sent(rig, page, "Hello first")
    (tmp_path / "ledger.csv").write_text("a,b\n1,2\n")
    _pick(page, [tmp_path / "ledger.csv"])
    _attach(page)
    page.wait_for_function("() => window.__done", timeout=20000)
    lost = []

    def lose(route):
        if lost:
            route.continue_()
        else:
            lost.append(1)
            route.fetch()
            route.abort()
    page.route("**/send", lose)
    page.fill("#input", "Read the ledger")
    page.press("#input", "Enter")
    page.wait_for_function("() => window.__toasts.length && S.attachments.length && document.querySelector('#input').value", timeout=20000)
    page.press("#input", "Enter")
    page.wait_for_function("() => !S.attachments.length && !document.querySelector('#input').value", timeout=20000)
    page.wait_for_function("() => (S.cur.log || []).some(e => e.type === 'user' && String(e.text).includes('Read the ledger'))", timeout=20000)
    assert page.evaluate("() => S.cur.log.filter(e => e.type === 'user' && String(e.text).includes('Read the ledger')).length") == 1
    assert "no longer has" not in _said(page) and list(_kept(rig, page)) == ["ledger.csv"]


@pytest.mark.parametrize("when", ["on its way", "in"])
def test_a_new_chat_leaves_no_copy_of_a_file_behind_and_says_it_was_not_sent(rig, page, tmp_path, when):
    before = _uploads(rig)
    (tmp_path / "big.bin").write_bytes(b"z" * 3 * MB)
    _pick(page, [tmp_path / "big.bin"])
    if when == "on its way":
        _slow(page, 1 * MB)
    _attach(page)
    page.wait_for_function(BUSY if when == "on its way" else "() => window.__done", timeout=20000)
    page.evaluate("newThread()")
    assert _chips(page) == [] and _until(lambda: "big.bin was not sent" in _said(page))
    page.wait_for_function("() => window.__done", timeout=20000)
    assert _until(lambda: _uploads(rig) == before) and page.errors == []
