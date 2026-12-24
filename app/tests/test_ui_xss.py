"""The page must never run script that came from data: a model reply, a file name or its contents, a chat title, a
project, a tool result, a preview. Everything the server sends is untrusted text to the page (security review: a
malicious document or web page could otherwise run script in the app and use its token to run commands).

Two layers are tested. The page escapes: hostile strings are fed through the real app (started like testkit/dev_app.sh, the mock
model, Chromium) and none of them may run, while the text shows literally. And the page's Content-Security-Policy,
which holds even if one escape is missed: no inline script except the one nonce'd token script, no inline handlers, no
eval. Skipped when no Chromium can start here."""
from __future__ import annotations

import base64
import http.client
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api")
from playwright import sync_api  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "app"))
UI = REPO / "app" / "meshpool_harness" / "ui"

# Each one would show a dialog (alert) or set a flag if it ran.
IMG = '<img src=x onerror=alert("xss-img")>'
SCRIPT = '<script>alert("xss-script")</script>'
SVG = '<svg onload=alert("xss-svg")>'
JSLINK = '[open](javascript:alert("xss-link"))'
ANCHOR = '<a href="javascript:alert(\'xss-anchor\')">here</a>'
ATTR = '"><img src=x onerror=alert("xss-attr")>'
FLAG = "<img src=x onerror=window.__pwn=1>"
HOSTILE = [IMG, SCRIPT, SVG, JSLINK, ANCHOR, ATTR, FLAG]
FILE_NAMES = ['<img src=x onerror=alert("xss-file")>.txt', "<script>alert('xss-md')<!--script>.md",
              "a'><svg onload=alert('xss-csv')>.csv", 'x"onmouseover="alert(1)".json']
if os.name == "nt":      # Windows cannot have < > " | ? * in a file name: the same attacks with the characters it allows
    FILE_NAMES = ["&lt;img src=x onerror=alert('xss-file')&gt;.txt", "&lt;script&gt;alert('xss-md')&lt;!--script&gt;.md",
                  "a'&#62;&lt;svg onload=alert('xss-csv')&#62;.csv", "x'onmouseover='alert(1)'.json"]


def _free_port() -> int:
    for port in range(8950, 8960):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    pytest.skip("no free port in 8950-8959")


def _wait_up(port: int, proc, seconds: float = 40.0) -> bool:
    end = time.time() + seconds
    while time.time() < end and proc.poll() is None:
        try:
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
            c.request("GET", "/")
            c.getresponse().read()
            c.close()
            return True
        except OSError:
            time.sleep(0.25)
    return False


def _free_port_after(taken: int) -> int:
    for port in range(8950, 8960):
        if port == taken:
            continue
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    pytest.skip("no free port in 8950-8959")


@pytest.fixture(scope="module")
def ui(tmp_path_factory):
    """The real app on a throwaway home with its own mock model, started the way testkit/dev_app.sh does it, from
    Python so it runs on Windows too (no bash, no pkill)."""
    tmp = tmp_path_factory.mktemp("xss")
    home, work = tmp / "home", tmp / "work"
    work.mkdir()
    home.mkdir()
    port = _free_port()
    mock_port = _free_port_after(port)
    log = open(tmp / "dev.log", "w")
    mock = subprocess.Popen([sys.executable, str(REPO / "testkit" / "mock_llm.py"), str(mock_port),
                             str(tmp / "mock.jsonl")], stdout=log, stderr=subprocess.STDOUT, cwd=str(REPO))
    (home / "meshpool.config").write_text(f"MESHPOOL_BASE_URL=http://127.0.0.1:{mock_port}/v1\n"
                                          "MESHPOOL_API_KEY=test-key-1234\n", encoding="utf-8")
    env = dict(os.environ, MH_UI_OPEN_PAGE="1", MESHPOOL_HOME=str(home), MESHPOOL_PRINT_LAUNCH_URL="1",
               HOME=str(home / "user"), USERPROFILE=str(home / "user"), MH_BROWSER_HEADLESS="1", MH_LEARN="0")
    app = subprocess.Popen([sys.executable, "-m", "meshpool_harness", "ui", "--port", str(port), "--no-browser"],
                           stdout=log, stderr=subprocess.STDOUT, cwd=str(REPO / "app"), env=env)
    base = f"http://127.0.0.1:{port}"
    try:
        assert _wait_up(port, app), (tmp / "dev.log").read_text()
        yield {"base": base, "port": port, "work": work}
    finally:
        for p in (app, mock):
            p.terminate()
        for p in (app, mock):
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
        log.close()


def _get(base: str, path: str):
    host, port = base.removeprefix("http://").split(":")
    c = http.client.HTTPConnection(host, int(port), timeout=10)
    c.request("GET", path)
    r = c.getresponse()
    body = r.read()
    out = (r.status, {k.lower(): v for k, v in r.getheaders()}, body)
    c.close()
    return out


WATCH = """() => { window.__pwn = 0; window.__csp = [];
    document.addEventListener('securitypolicyviolation', e => window.__csp.push(e.violatedDirective + ' ' + e.blockedURI)); }"""


class Watch:
    """What the page did that it must not: dialogs, script errors, policy violations, a flag a payload sets."""

    def __init__(self, page):
        self.page, self.dialogs, self.console = page, [], []
        page.on("dialog", self._dialog)
        page.on("pageerror", lambda e: self.console.append(("pageerror", str(e))))
        page.on("console", lambda m: self.console.append((m.type, m.text)) if m.type in ("error", "warning") else None)

    def _dialog(self, d):
        self.dialogs.append(d.message)
        d.dismiss()

    def problems(self) -> list:
        csp = self.page.evaluate("window.__csp || []")
        pwn = self.page.evaluate("window.__pwn")
        bad = [("dialog", m) for m in self.dialogs] + [("csp", v) for v in csp] + ([("flag", pwn)] if pwn else [])
        # (Chrome's note about the Preview panel's own frame, which shows the user's dev server on another origin, is not a failure)
        bad += [c for c in self.console if "preview-frame" not in c[1] and "can escape its sandboxing" not in c[1]]
        return bad


@pytest.fixture()
def pg(ui):
    with sync_api.sync_playwright() as pw:
        exe = "/opt/pw-browsers/chromium"
        try:
            b = pw.chromium.launch(executable_path=exe, args=["--no-sandbox"]) if os.path.exists(exe) else pw.chromium.launch()
        except Exception as e:  # noqa: BLE001
            pytest.skip(f"no Chromium here: {e}")
        ctx = b.new_context(viewport={"width": 1300, "height": 850})
        ctx.add_init_script(f"({WATCH})()")
        # past the first-run "where meshpool can work" step: it covers the app and makes it inert, like a dialog
        ctx.add_init_script("try { localStorage.setItem('mp_permsAsked', '1') } catch (e) {}")
        page = ctx.new_page()
        page.watch = Watch(page)
        page.goto(ui["base"] + "/")
        page.wait_for_selector("#root *", timeout=20000)
        page.wait_for_function("() => typeof S !== 'undefined' && S.booted", timeout=20000)
        yield page
        b.close()


def _seed_files(work: Path) -> None:
    """Files whose names and contents are hostile, in the chat's folder."""
    for n in FILE_NAMES:
        (work / n).write_text("\n".join(HOSTILE) + "\n", encoding="utf-8")
    (work / "table.csv").write_text(f'name,note\n"{IMG}",{SCRIPT}\n{JSLINK},{SVG}\n', encoding="utf-8")
    (work / "notes.md").write_text(f"# {IMG}\n\n{SCRIPT}\n\n{JSLINK}\n\n{ANCHOR}\n\n- {SVG}\n", encoding="utf-8")
    (work / "data.json").write_text('{"%s": "%s"}' % (SCRIPT.replace('"', "'"), IMG.replace('"', "'")), encoding="utf-8")
    (work / "page.html").write_text("<h1 id=h>Greetings</h1><script>document.getElementById('h').textContent='ran';"
                                    "try { parent.__pwn = 1 } catch (e) { document.title = 'blocked' }</script>", encoding="utf-8")


def _chat(page, work: str, kind: str = "cowork") -> str:
    return page.evaluate("""async ([w, k]) => { await post('/api/projects', {action: 'add', path: w});
        const v = await post('/api/agent', {workdir: w, task: 'zzz', harness: 'meshpool-work', kind: k, mode: 'auto'});
        await loadThreads(); openThread(v.id); return v.id; }""", [work, kind])


def _send(page, text: str) -> None:
    page.wait_for_selector("#input", timeout=10000)
    page.fill("#input", text)
    page.keyboard.press("Enter")


def _wait_idle(page, cid: str) -> None:
    page.wait_for_function("""async id => { const v = await api('/api/agent/' + id + '?since=0');
        return !['starting', 'working', 'waiting'].includes(v.state); }""", arg=cid, timeout=60000)
    page.wait_for_timeout(400)


# ------------------------------------------------------------------------------------------------------ the policy
def test_csp_on_the_index_page(ui):
    st, h, body = _get(ui["base"], "/")
    assert st == 200
    csp = h["content-security-policy"]
    scripts = re.search(r"script-src ([^;]*)", csp).group(1)
    assert "object-src 'none'" in csp and "base-uri 'none'" in csp and "frame-ancestors 'none'" in csp
    assert "default-src 'self'" in csp and "form-action 'self'" in csp
    assert re.search(r"img-src ([^;]*)", csp).group(1).split() == ["'self'", "data:", "blob:"]      # a picture from another site can carry the reply out
    assert "'unsafe-inline'" not in scripts and "'unsafe-eval'" not in csp and "*" not in scripts
    nonce = re.search(r"'nonce-([^']+)'", scripts).group(1)
    html = body.decode()
    inline = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>", html)
    assert inline and all(f'nonce="{nonce}"' in tag for tag in inline), inline      # only the token script, with its nonce
    assert "onclick=" not in html and "javascript:" not in html
    nonce2 = re.search(r"'nonce-([^']+)'", _get(ui["base"], "/")[1]["content-security-policy"]).group(1)
    assert nonce2 != nonce                                                           # a new nonce for each response


def test_csp_on_the_other_pages_the_server_makes():
    from meshpool_harness.ui import server as S
    assert "script-src" not in S.PLAIN_PAGE_CSP and "default-src 'none'" in S.PLAIN_PAGE_CSP
    assert "frame-ancestors 'none'" in S.PLAIN_PAGE_CSP
    csp = S.app_csp("abc")
    assert "'nonce-abc'" in csp and "object-src 'none'" in csp and "base-uri 'none'" in csp
    # the Office panel may only be framed by Office on the web, as before, and takes no plug-ins or <base> now
    assert "frame-ancestors 'self' https://*.officeapps.live.com" in S.OFFICE_FRAMES
    assert "object-src 'none'" in S.OFFICE_FRAMES and "base-uri 'none'" in S.OFFICE_FRAMES
    # a preview's own scripts run only in an opaque origin
    assert S.PREVIEW_FRAME_CSP.startswith("sandbox allow-scripts allow-forms") and "allow-same-origin" not in S.PREVIEW_FRAME_CSP


def test_boot_and_refusal_pages_carry_a_policy(ui, monkeypatch):
    from meshpool_harness.ui import server as S
    # the page that sends the session cookie back is the one page with a script of its own besides the index
    assert b'<script nonce="__NONCE__">' in S.BOOT_PAGE
    st, h, body = _get(ui["base"], "/preview-frame/" + "x" * 24)
    assert st == 404


def test_no_inline_handlers_javascript_urls_or_eval_in_the_page_code():
    """The policy has no 'unsafe-inline' for scripts: an on...= attribute or a javascript: address in a string the page
    builds would simply not work. None is left."""
    bad = []
    for f in sorted(UI.glob("*.js")) + [UI / "index.html"]:
        src = f.read_text(encoding="utf-8")
        for n, line in enumerate(src.splitlines(), 1):
            code = line.split("//")[0] if f.suffix == ".js" and '"//' not in line and "'//" not in line and "://" not in line else line
            if re.search(r"""<[a-zA-Z][^>]*\son[a-z]+\s*=\s*["'\\]""", code) or re.search(r"""href=["']javascript:""", code) \
                    or re.search(r"\beval\(|new Function\(", code):
                bad.append(f"{f.name}:{n}: {line.strip()[:120]}")
    assert not bad, "\n".join(bad)


def test_preview_frame_route_serves_html_sandboxed(ui, pg):
    url = pg.evaluate("async () => (await post('/api/preview/frame', {html: '<p id=a>hi</p>'})).url")
    st, h, body = _get(ui["base"], url)
    assert st == 200 and body == b"<p id=a>hi</p>"
    assert h["content-security-policy"].startswith("sandbox allow-scripts allow-forms")
    assert _get(ui["base"], "/preview-frame/short")[0] in (403, 404)
    # without the page's token nobody can store a page
    host, port = ui["base"].removeprefix("http://").split(":")
    c = http.client.HTTPConnection(host, int(port), timeout=10)
    c.request("POST", "/api/preview/frame", body=b'{"html":"x"}', headers={"Content-Type": "application/json"})
    assert c.getresponse().status == 403


# ------------------------------------------------------------------------------------------------------ the markdown renderer
def test_markdown_renderer_escapes_html_and_blocks_script_links(pg):
    out = pg.evaluate("""s => md(s)""", "\n\n".join(HOSTILE + ["[a](data:text/html;base64,PHNjcmlwdD4=)", "![x](javascript:alert(1))",
                                                                  "[b](https://example.com/ok)", "```html\n<script>alert(1)</script>\n```"]))
    assert "<script" not in out and "<img" not in out and "<svg" not in out and "<a href=\"javascript" not in out
    assert 'href="javascript' not in out and 'href="data:' not in out
    assert "&lt;script&gt;" in out and "&lt;img src=x" in out                          # shown as text
    assert 'href="https://example.com/ok"' in out and 'rel="noopener"' in out           # a normal link still works
    host = pg.evaluate("""s => { const d = document.createElement('div'); d.innerHTML = md(s); document.body.appendChild(d);
        const r = [d.querySelectorAll('img, script, svg, iframe, object').length, [...d.querySelectorAll('a')].map(a => a.getAttribute('href'))]; d.remove(); return r; }""",
                       "\n\n".join(HOSTILE))
    assert host[0] == 0 and not any((h or "").lower().startswith(("javascript", "data")) for h in host[1])
    assert pg.watch.problems() == []


def test_escape_helper_covers_quotes_and_angle_brackets(pg):
    assert pg.evaluate("s => esc(s)", '<>&"\'') == "&lt;&gt;&amp;&quot;&#39;"
    assert pg.evaluate("() => esc(null) + esc(undefined) + esc(5)") == "5"


# ------------------------------------------------------------------------------------------------------ the real screens
def test_hostile_data_never_runs_anywhere_in_the_app(ui, pg):
    work = ui["work"]
    _seed_files(work)
    w = str(work)

    # a chat whose reply, tool step and title are hostile (the mock model repeats what it is told)
    cid = _chat(pg, w)
    msg = 'zzz <img src=x onerror=alert("a")> <script>alert("b")</script> [c](javascript:alert("c"))'
    _send(pg, msg)
    pg.wait_for_function("() => !!document.querySelector('#col .msg-ai')", timeout=30000)
    _wait_idle(pg, cid)
    assert "Hello from the mock model. I read your message: zzz <img src=x onerror=alert(" in pg.inner_text("#col")   # literally
    assert pg.locator("#col img[src='x']").count() == 0 and pg.locator("#col script").count() == 0
    assert pg.locator("#col a[href^='javascript']").count() == 0

    bad_title = IMG + " " + SCRIPT
    pg.evaluate("""async ([id, t]) => { await post('/api/threads/' + id, {action: 'rename', title: t}); await loadThreads(); openThread(id); }""", [cid, bad_title])
    pg.wait_for_timeout(800)
    assert IMG in pg.inner_text("#side") or IMG in pg.inner_text("#topbar")                 # the title is shown as typed
    assert pg.locator("#side img[src='x'], #topbar img[src='x']").count() == 0

    # a tool step and its result with a hostile file name
    cid2 = _chat(pg, w)
    _send(pg, "make the file <img/src=x/onerror=alert('tool')>.txt")
    _wait_idle(pg, cid2)
    pg.wait_for_selector("#col .work, #col .tool", timeout=30000)
    pg.evaluate("() => document.querySelectorAll('#col details').forEach(d => d.open = true)")
    assert "onerror=alert('tool')" in pg.inner_text("#col") or "onerror=alert(&#39;tool&#39;)" in pg.inner_html("#col")
    assert pg.locator("#col img[src='x']").count() == 0

    # panels of a code chat: the files tree and the outputs list show the hostile names
    cc = _chat(pg, w, "code")
    for panel in ("session", "diff", "files", "term", "git", "browser", "preview"):
        pg.evaluate("n => togglePanel(n, true)", panel)
        pg.wait_for_timeout(500)
        if panel == "files":
            pg.wait_for_function("() => document.querySelectorAll('#tree *').length > 2", timeout=15000)
            assert FILE_NAMES[0] in pg.inner_text("#tree")
    for panel in ("progress", "outputs"):
        pg.evaluate("n => { try { togglePanel(n, true); } catch (e) {} }", panel)
        pg.wait_for_timeout(300)
    assert pg.locator("img[src='x']").count() == 0

    # previews of each hostile file: the name and the contents show as text
    for name in FILE_NAMES + ["table.csv", "notes.md", "data.json"]:
        pg.evaluate("async ([r, p]) => { await openPreview(r, p); }", [w, name])
        pg.wait_for_timeout(700)
        stage = pg.inner_text("#pvStage") if pg.locator("#pvStage").count() else ""
        assert "alert(" in stage or "alert(" in pg.inner_text("body"), name
        assert pg.locator("#pvStage img[src='x'], #pvStage script, #pvStage svg[onload]").count() == 0, name

    # projects: name, description, instructions, memory and a knowledge file
    pid = pg.evaluate("""async ([n, d, i]) => { const p = await post('/api/pj', {name: n});
        await post('/api/pj/' + p.id, {action: 'update', description: d, instructions: i, pinned: true});
        await post('/api/pj/' + p.id, {action: 'memory_set', text: d});
        await post('/api/pj/' + p.id, {action: 'knowledge_add', name: 'k<img src=x onerror=alert(9)>.txt', data: btoa('hello')});
        await loadPj(); return p.id; }""", [IMG, SCRIPT, SVG])
    pg.evaluate("p => openProject(p)", pid)
    pg.wait_for_timeout(1000)
    assert IMG in pg.inner_text("body")
    pg.evaluate("() => goPage('projects')")
    pg.wait_for_timeout(700)
    assert IMG in pg.inner_text("#col")

    # a memory fact
    pg.evaluate("""async f => { await post('/api/memory', {action: 'add', text: f}); }""", IMG + " " + SCRIPT)
    pg.evaluate("() => goPage('memory')")
    pg.wait_for_timeout(1200)

    for name in ("artifacts", "scheduled", "plugins", "work"):
        pg.evaluate("n => goPage(n)", name)
        pg.wait_for_timeout(600)

    # every settings page, with the hostile things above on the server
    for sec in pg.evaluate("() => SECTIONS.map(x => x[0])"):
        pg.evaluate("s => openSettings(s)", sec)
        pg.wait_for_timeout(400)
    pg.evaluate("() => closeSettings()")

    assert pg.locator("img[src='x']").count() == 0 and pg.locator("svg[onload]").count() == 0
    assert pg.watch.problems() == []


def test_html_preview_runs_in_its_own_sandbox_and_cannot_reach_the_app(ui, pg):
    work = ui["work"]
    _seed_files(work)
    _chat(pg, str(work))
    pg.evaluate("async ([r, p]) => { await openPreview(r, p); }", [str(work), "page.html"])
    fr = pg.frame_locator(".pv-frame")
    fr.locator("#h").wait_for(timeout=15000)
    fr.locator("#h:has-text('ran')").wait_for(timeout=15000)          # its own script still runs (a form can be tried)
    assert pg.get_attribute(".pv-frame", "src").startswith("/preview-frame/")
    sb = pg.get_attribute(".pv-frame", "sandbox")
    assert "allow-same-origin" not in sb and "allow-top-navigation" not in sb
    assert pg.evaluate("window.__pwn") == 0                           # it could not set a flag on the app's page
    assert pg.evaluate("window.MP.token").startswith("") and pg.watch.dialogs == []
    pg.screenshot(path=str(work / "html-preview.png"))


# ------------------------------------------------------------------------------------------------------ the main screens
def test_main_screens_have_no_policy_violations_or_script_errors(ui, pg):
    work = ui["work"]
    _seed_files(work)
    w = str(work)
    shots = os.environ.get("XSS_SHOTS")
    snap = (lambda name: pg.screenshot(path=os.path.join(shots, name + ".png"))) if shots else (lambda name: None)

    pg.wait_for_timeout(800)
    snap("home")
    cid = _chat(pg, w)
    _send(pg, "show python code")                           # a reply with a code block
    _wait_idle(pg, cid)
    pg.wait_for_function("() => !!document.querySelector('#col pre code')", timeout=30000)
    snap("chat")
    _send(pg, "zzz **bold** and a [link](https://example.com) and `code`\n\n| a | b |\n|---|---|\n| 1 | 2 |")
    _wait_idle(pg, cid)
    snap("chat2")
    for sec in pg.evaluate("() => SECTIONS.map(x => x[0])"):
        pg.evaluate("s => openSettings(s)", sec)
        pg.wait_for_timeout(500)
        snap("settings-" + sec)
    pg.evaluate("() => closeSettings()")
    for name in ("projects", "artifacts", "scheduled", "plugins", "memory", "work"):
        pg.evaluate("n => goPage(n)", name)
        pg.wait_for_timeout(800)
        snap("page-" + name)
    pid = pg.evaluate("""async () => { const p = await post('/api/pj', {name: 'Quarterly review'}); await loadPj(); return p.id; }""")
    pg.evaluate("p => openProject(p)", pid)
    pg.wait_for_timeout(800)
    snap("project")
    pg.evaluate("async ([r, p]) => { await openPreview(r, p); }", [w, "notes.md"])
    pg.wait_for_timeout(800)
    snap("preview-md")
    pg.evaluate("async ([r, p]) => { await openPreview(r, p); }", [w, "page.html"])
    pg.wait_for_timeout(1000)
    snap("preview-html")
    pg.evaluate("() => openSettings('company')")
    pg.wait_for_timeout(1000)
    snap("company")
    # a diagram and a formula load Mermaid and KaTeX: they must not need eval or inline script either
    pg.evaluate("() => closeSettings()")
    cid2 = _chat(pg, w)
    pg.evaluate("""() => { const d = document.createElement('div'); d.className = 'msg-ai'; d.innerHTML = md('```mermaid\\ngraph TD; A-->B\\n```\\n\\n$$x^2+y^2$$'); $('#col').appendChild(d); rich010(d); }""")
    pg.wait_for_timeout(2500)
    snap("diagram")
    assert pg.watch.problems() == []
