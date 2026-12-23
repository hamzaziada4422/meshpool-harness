"""B5: a website made of several files works in the preview. The viewer sent the server only the page's text and framed that
(POST /api/preview/frame), so every address relative to the page (style.css, app.js, pictures, the next page) went to
/preview-frame/style.css and got 403: the person saw raw, unstyled text. The page's folder must reach the frame from its own
path: read only, only that folder, the same sandbox, no hidden files, no keys or passwords, and drawn again when a file changes.

The tests drive the real app in Chromium and take the address of the site from the frame itself, so they say nothing about how
the route is named. The refusals are tested only after a file beside the page has been served: a server that serves nothing
would pass them for the wrong reason."""
from __future__ import annotations

import base64
import http.client
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tests.test_ux018 import _open, _wait, sync_api

REPO = Path(__file__).resolve().parents[2]
UI = REPO / "app" / "meshpool_harness" / "ui"
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
RED, GREEN, BLUE = "rgb(200, 0, 0)", "rgb(0, 128, 0)", "rgb(0, 0, 200)"
MARK = "B5-PRIVATE-MARK"          # in every file the frame must never get


def _port() -> int:
    for port in range(20080, 20090):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    """The real app on a throwaway home. No chat runs here, so there is no model behind it."""
    tmp = tmp_path_factory.mktemp("b5")
    home, mh = tmp / "home", tmp / "mh"
    for d in (home, mh):
        d.mkdir()
    (mh / "meshpool.config").write_text(f"MESHPOOL_API_KEY={MARK}\nMESHPOOL_BASE_URL=http://127.0.0.1:9/v1\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not re.match(r"(OPENAI_|CODEX_|GITHUB_|GH_|ANTHROPIC_|CLAUDE_)", k)}
    env.pop("MESHPOOL_CONFIG", None)
    env.update(HOME=str(home), USERPROFILE=str(home), MESHPOOL_HOME=str(mh), PYTHONPATH=str(REPO / "app"), PYTHONUTF8="1",
               MH_UI_OPEN_PAGE="1", MH_SLOTS_DIR=str(tmp / "slots"))
    port = _port()
    with open(tmp / "ui.log", "w") as log:
        p = subprocess.Popen([sys.executable, "-m", "meshpool_harness", "ui", "--no-browser", "--port", str(port)],
                             cwd=str(REPO / "app"), env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            _wait(f"http://127.0.0.1:{port}/")
            yield {"base": f"http://127.0.0.1:{port}", "port": port, "mh": mh, "log": str(tmp / "ui.log")}
        finally:
            p.kill()
            p.wait(10)


@pytest.fixture(scope="module")
def browser_page(app):
    with sync_api.sync_playwright() as pw:
        pg = _open(app, pw)
        yield pg
        pg.browser_.close()


@pytest.fixture()
def page(browser_page):
    yield browser_page
    browser_page.evaluate("() => closePreview(true)")


@pytest.fixture()
def proj(tmp_path, page):
    """A project with a small website in site/, and private files beside it and above it."""
    root = tmp_path / "proj"
    site = root / "site"
    for d in ("css", "js", "img", "pages", "fonts"):
        (site / d).mkdir(parents=True)
    (site / "index.html").write_text(
        '<!doctype html><meta charset="utf-8"><title>Shop</title><link rel="stylesheet" href="css/style.css">'
        '<h1 id="h">Shop</h1><p id="js">no script</p><p id="mod">no module</p><p id="data">no data</p><input id="i">'
        '<img id="pic" src="img/logo.png" alt=""><a id="next" href="pages/about.html">About</a>'
        '<script src="js/app.js"></script><script type="module" src="js/main.mjs"></script>', encoding="utf-8")
    (site / "css" / "style.css").write_text(
        f'@import "more.css";\n@font-face {{ font-family: "B5"; src: url("../fonts/b5.woff2") format("woff2"); }}\n'
        f'h1 {{ color: {RED}; font-family: "B5"; }}\n', encoding="utf-8")
    (site / "css" / "more.css").write_text(f"#js {{ color: {BLUE}; }}\n", encoding="utf-8")
    (site / "js" / "app.js").write_text(
        "document.getElementById('js').textContent = 'script ran';\n"
        "fetch('data.json').then(r => r.json()).then(d => { document.getElementById('data').textContent = d.say; });\n", encoding="utf-8")
    (site / "js" / "main.mjs").write_text("import {word} from './part.mjs';\ndocument.getElementById('mod').textContent = word;\n", encoding="utf-8")
    (site / "js" / "part.mjs").write_text("export const word = 'module ran';\n", encoding="utf-8")
    (site / "data.json").write_text('{"say": "data read"}', encoding="utf-8")
    (site / "img" / "logo.png").write_bytes(PNG)
    shutil.copy(next((UI / "vendor" / "fonts").glob("*.woff2")), site / "fonts" / "b5.woff2")
    (site / "pages" / "about.html").write_text(
        '<!doctype html><meta charset="utf-8"><link rel="stylesheet" href="../css/style.css"><h1 id="h">About us</h1>', encoding="utf-8")
    (root / "above.txt").write_text(MARK, encoding="utf-8")               # in the project, above the page's folder
    (tmp_path / "outside.txt").write_text(MARK, encoding="utf-8")         # outside the project
    page.evaluate("async w => { await post('/api/projects', {action: 'add', path: w}); }", str(root))
    return root


def _show(page, root, rel="site/index.html") -> str:
    """Open the file in the viewer; the path of the frame's address up to the last slash: where its relative addresses go."""
    page.evaluate("async ([r, p]) => { await openPreview(r, p); }", [str(root), rel])
    page.wait_for_selector("#pvStage .pv-frame[src]", timeout=15000)
    src = page.get_attribute("#pvStage .pv-frame", "src").split("?")[0].split("#")[0]
    return re.sub(r"^https?://[^/]+", "", src).rsplit("/", 1)[0] + "/"


def _in_frame(page, js):
    """js run in the page the frame shows now (it may be loading, or just replaced: then None)."""
    try:
        el = page.query_selector("#pvStage .pv-frame")
        return el.content_frame().evaluate(js) if el else None
    except sync_api.Error:
        return None


def _inner(page, js):
    """js run in each page that the frame's own page shows in a frame."""
    return [f.evaluate(js) for f in page.query_selector("#pvStage .pv-frame").content_frame().child_frames]


def _until(page, js, want, secs=8.0):
    """The value of js in the frame, as soon as it is `want`, or what it still is after `secs`."""
    end = time.time() + secs
    while True:
        got = _in_frame(page, js)
        if got == want or time.time() > end:
            return got
        page.wait_for_timeout(150)


def _text(sel):
    return f"() => document.querySelector('{sel}')?.textContent"


def _color(sel):
    return f"() => {{ const e = document.querySelector('{sel}'); return e && getComputedStyle(e).color; }}"


def _http(app, path, method="GET", body=None, headers=None):
    """One request with the path exactly as given (a client library would tidy up `..`), with no token and no cookie."""
    c = http.client.HTTPConnection("127.0.0.1", app["port"], timeout=10)
    try:
        c.request(method, path, body=body, headers=headers or {})
        r = c.getresponse()
        return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
    finally:
        c.close()


def _served(app, base, rel, data: bytes):
    st, h, body = _http(app, base + rel)
    assert st == 200 and body == data, f"{rel}, a file beside the page, is not served to the frame: {st} {body[:80]!r} at {base + rel}"
    return h


def _refused(app, base, paths):
    for rel in paths:
        st, _, body = _http(app, base + rel)
        assert st in (400, 403, 404, 410) and MARK.encode() not in body, (rel, st, body[:80])


# ------------------------------------------------------------------------------------------------------ the site works
def test_the_stylesheets_beside_the_page_are_applied(page, proj):
    _show(page, proj)
    assert _until(page, _text("#h"), "Shop") == "Shop"
    assert _until(page, _color("#h"), RED) == RED                     # css/style.css
    assert _until(page, _color("#js"), BLUE) == BLUE                  # css/more.css, which style.css imports


def test_the_scripts_beside_the_page_run(page, proj):
    _show(page, proj)
    assert _until(page, _text("#js"), "script ran") == "script ran"


def test_modules_fonts_and_data_files_load_in_the_sandbox(page, proj):
    """The frame has no origin of its own, so the browser asks for these three with CORS: being served is not enough."""
    _show(page, proj)
    assert _until(page, _text("#mod"), "module ran") == "module ran"
    font = "() => [...document.fonts].map(f => f.status).join()"
    assert _until(page, font, "loaded") == "loaded"
    assert _until(page, _text("#data"), "data read") == "data read"


def test_the_pictures_beside_the_page_are_drawn(page, proj):
    _show(page, proj)
    assert _until(page, "() => { const i = document.querySelector('#pic'); return i && i.complete && i.naturalWidth; }", 1) == 1


def test_a_link_opens_the_next_page_of_the_site_with_its_style(page, proj):
    _show(page, proj)
    assert _until(page, _text("#h"), "Shop") == "Shop"
    _in_frame(page, "() => { document.querySelector('#next').click(); }")
    assert _until(page, _text("#h"), "About us") == "About us"
    assert _until(page, _color("#h"), RED) == RED                     # ../css/style.css, still inside the site's folder


def test_a_site_at_the_top_of_the_project_works(page, proj):
    for f in ("index.html", "css", "js", "img", "fonts", "pages", "data.json"):
        shutil.move(str(proj / "site" / f), str(proj / f))
    _show(page, proj, "index.html")
    assert _until(page, _color("#h"), RED) == RED


def test_names_with_spaces_signs_and_arabic_letters_work(page, proj):
    d = proj / "my site 100% #1"
    d.mkdir()
    (d / "صفحة رئيسية.html").write_text('<!doctype html><meta charset="utf-8"><link rel="stylesheet" href="نمط%20أول.css"><h1 id="h">مرحبا</h1>', encoding="utf-8")
    (d / "نمط أول.css").write_text(f"h1 {{ color: {GREEN}; }}", encoding="utf-8")
    _show(page, proj, "my site 100% #1/صفحة رئيسية.html")
    assert _until(page, _text("#h"), "مرحبا") == "مرحبا"
    assert _until(page, _color("#h"), GREEN) == GREEN


def test_a_page_keeps_the_letters_of_its_own_encoding(page, proj):
    """The page was sent as text already read as UTF-8, so a page saved in another encoding lost its letters."""
    (proj / "site" / "plain.html").write_text("<!doctype html><h1 id=h>مرحبا</h1>", encoding="utf-8")         # UTF-8 and no word about it
    _show(page, proj, "site/plain.html")
    assert _until(page, _text("#h"), "مرحبا") == "مرحبا"
    (proj / "site" / "old.html").write_bytes('<!doctype html><meta charset="windows-1256"><h1 id=h>مرحبا</h1>'.encode("windows-1256"))
    _show(page, proj, "site/old.html")
    assert _until(page, _text("#h"), "مرحبا") == "مرحبا"


# ------------------------------------------------------------------------------------------------------ changes
def test_a_turn_that_changes_only_the_stylesheet_draws_the_page_again(page, proj):
    """app.js calls pvRefresh with the files a turn changed. It did nothing unless the page itself was one of them."""
    _show(page, proj)
    assert _until(page, _text("#h"), "Shop") == "Shop"
    (proj / "site" / "css" / "style.css").write_text(f"h1 {{ color: {GREEN}; }}", encoding="utf-8")
    page.evaluate("async r => { await pvRefresh(r, ['site/css/style.css']); }", str(proj))
    assert _until(page, _color("#h"), GREEN) == GREEN


@pytest.mark.parametrize("rel", ["index.html", "css/style.css", "js/app.js"])
def test_a_file_saved_by_another_program_draws_the_page_again(page, proj, rel):
    """No turn ends here: the person saves in their own editor, or the agent is still working."""
    _show(page, proj)
    assert _until(page, _text("#h"), "Shop") == "Shop"
    f = proj / "site" / rel
    old = f.read_text(encoding="utf-8")
    time.sleep(0.05)
    f.write_text(old.replace(">Shop<", ">Shop two<").replace(RED, GREEN).replace("script ran", "script two"), encoding="utf-8")
    js, want = {"index.html": (_text("#h"), "Shop two"), "css/style.css": (_color("#h"), GREEN), "js/app.js": (_text("#js"), "script two")}[rel]
    assert _until(page, js, want, 15) == want
    # and it is left alone when nothing changes: what the person typed in a form stays
    _in_frame(page, "() => { document.querySelector('#i').value = 'typed'; }")
    page.wait_for_timeout(6000)
    assert _in_frame(page, "() => document.querySelector('#i').value") == "typed"


def test_a_change_keeps_the_page_of_the_site_the_person_is_on(page, proj):
    """The frame went back to the first page of the site each time the agent saved a file."""
    _show(page, proj)
    assert _until(page, _text("#h"), "Shop") == "Shop"
    _in_frame(page, "() => { document.querySelector('#next').click(); }")
    assert _until(page, _text("#h"), "About us") == "About us"
    f = proj / "site" / "pages" / "about.html"
    f.write_text(f.read_text(encoding="utf-8").replace("About us", "About them"), encoding="utf-8")
    assert _until(page, _text("#h"), "About them", 15) == "About them"
    # a file the first page used, and this one does not, changes nothing here
    _in_frame(page, "() => { window.kept = 1; }")
    (proj / "site" / "js" / "app.js").write_text("1", encoding="utf-8")
    page.wait_for_timeout(5000)
    assert _in_frame(page, "() => window.kept") == 1


def test_a_page_inside_the_page_is_not_taken_for_the_page(page, proj):
    (proj / "site" / "outer.html").write_text('<!doctype html><link rel="stylesheet" href="css/style.css"><h1 id="h">Outer</h1><iframe src="pages/about.html"></iframe>', encoding="utf-8")
    _show(page, proj, "site/outer.html")
    assert _until(page, _text("#h"), "Outer") == "Outer"
    page.wait_for_timeout(800)
    (proj / "site" / "css" / "style.css").write_text(f"h1 {{ color: {GREEN}; }}", encoding="utf-8")
    assert _until(page, _color("#h"), GREEN, 15) == GREEN
    assert _in_frame(page, _text("#h")) == "Outer" and _inner(page, _text("#h")) == ["About us"]


def test_a_file_the_page_was_missing_is_used_once_it_is_made(page, proj):
    """The agent writes index.html first and its stylesheet a moment later."""
    (proj / "site" / "early.html").write_text('<!doctype html><link rel="stylesheet" href="css/late.css"><h1 id="h">Early</h1>', encoding="utf-8")
    _show(page, proj, "site/early.html")
    assert _until(page, _text("#h"), "Early") == "Early"
    page.wait_for_timeout(500)
    (proj / "site" / "css" / "late.css").write_text(f"h1 {{ color: {GREEN}; }}", encoding="utf-8")
    assert _until(page, _color("#h"), GREEN, 15) == GREEN


def test_the_code_view_and_the_preview_both_show_the_saved_page(page, proj):
    _show(page, proj)
    assert _until(page, _text("#h"), "Shop") == "Shop"
    page.click("#pvSeg [data-v=code]")
    assert ">Shop<" in page.text_content("#pvStage .pv-code")
    f = proj / "site" / "index.html"
    f.write_text(f.read_text(encoding="utf-8").replace(">Shop<", ">Shop two<"), encoding="utf-8")
    page.wait_for_function("() => document.querySelector('#pvStage .pv-code')?.textContent.includes('>Shop two<')", timeout=15000)
    page.click("#pvSeg [data-v=view]")
    assert _until(page, _text("#h"), "Shop two") == "Shop two"


def test_a_change_on_disk_leaves_the_editor_open(page, proj):
    """Edit puts the text editor in the same pane: the check of the page behind it must stop there."""
    _show(page, proj)
    assert _until(page, _text("#h"), "Shop") == "Shop"
    page.click("#pvAlt")
    page.wait_for_selector("#edTa", timeout=15000)
    asked = []
    page.on("request", lambda r: asked.append(r.url) if "/api/preview/site" in r.url else None)
    (proj / "site" / "css" / "style.css").write_text(f"h1 {{ color: {GREEN}; }}", encoding="utf-8")
    page.evaluate("async r => { await pvRefresh(r, ['site/css/style.css']); }", str(proj))
    page.wait_for_timeout(4500)
    assert page.query_selector("#edTa") and page.evaluate("() => PVX.m.kind") == "editor" and len(asked) <= 1


def test_a_link_to_a_folder_opens_its_index_and_a_broken_link_says_so(app, page, proj):
    (proj / "site" / "pages" / "index.html").write_text('<!doctype html><link rel="stylesheet" href="../css/style.css"><h1 id="h">Pages</h1>', encoding="utf-8")
    (proj / "site" / "links.html").write_text('<!doctype html><h1 id="h">Links</h1><a id="a" href="pages">a</a><a id="b" href="gone.html">b</a>', encoding="utf-8")
    base = _show(page, proj, "site/links.html")
    assert _until(page, _text("#h"), "Links") == "Links"
    assert _http(app, base + "pages")[:2][0] == 302 and _http(app, base + "pages/")[0] == 200
    _in_frame(page, "() => { document.querySelector('#a').click(); }")
    assert _until(page, _color("#h"), RED) == RED and _in_frame(page, _text("#h")) == "Pages"
    _show(page, proj, "site/links.html")
    assert _until(page, _text("#h"), "Links") == "Links"
    _in_frame(page, "() => { document.querySelector('#b').click(); }")
    want = "meshpool cannot show this file here. Check that it is in the same folder as the page you opened."
    assert _until(page, "() => document.body?.innerText.trim()", want) == want


# ------------------------------------------------------------------------------------------------------ what the frame may get
def test_every_file_of_the_site_is_sandboxed_like_the_page_and_keeps_its_type(app, page, proj):
    from meshpool_harness.ui import server as S
    site = proj / "site"
    (site / "pic.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"><script>1</script></svg>', encoding="utf-8")
    base = _show(page, proj)
    types = {"css/style.css": "text/css", "js/app.js": "text/javascript", "js/main.mjs": "text/javascript", "img/logo.png": "image/png",
             "data.json": "application/json", "fonts/b5.woff2": "font/woff2", "pic.svg": "image/svg+xml", "pages/about.html": "text/html"}
    for rel, want in types.items():
        h = _served(app, base, rel, (site / rel).read_bytes())
        assert h["content-type"].split(";")[0].strip() == want, (rel, h["content-type"])        # a wrong type and nosniff: not used
        assert h["x-content-type-options"] == "nosniff", rel
        csp = h.get("content-security-policy", "")
        assert "frame-ancestors" not in csp, (rel, csp)                # with it a page of the site cannot show another in a frame
        assert csp.startswith("sandbox allow-scripts allow-forms;") and "allow-same-origin" not in csp, (rel, csp)
        assert "object-src 'none'" in csp and "base-uri 'none'" in csp, (rel, csp)
    assert S.PREVIEW_FRAME_CSP.startswith("sandbox allow-scripts allow-forms;") and S.PREVIEW_FRAME_CSP.endswith("; frame-ancestors 'self'")
    assert "frame-ancestors 'none'" in _http(app, "/")[1]["content-security-policy"]              # and nothing frames the app
    sb = page.get_attribute("#pvStage .pv-frame", "sandbox")
    assert sorted(sb.split()) == ["allow-forms", "allow-scripts"]
    assert _in_frame(page, "() => { try { return String(parent.MP.token); } catch (e) { return 'blocked'; } }") == "blocked"
    assert "access-control-allow-origin" not in _http(app, "/")[1]                               # only the site's own files, never the app


def test_no_path_leaves_the_page_folder(app, page, proj):
    base = _show(page, proj)
    _served(app, base, "css/style.css", (proj / "site" / "css" / "style.css").read_bytes())
    ups = ["../above.txt", "../../outside.txt", "css/../../above.txt", "%2e%2e/above.txt", "..%2fabove.txt", "%2e%2e%2f%2e%2e%2foutside.txt",
           "..%5cabove.txt", "..\\above.txt", "%252e%252e%252fabove.txt", "css/%2e%2e/%2e%2e/above.txt", "./../above.txt", ".%2e/above.txt",
           str(proj / "above.txt"), "/" + str(proj / "above.txt"), "%2f" + str(proj / "above.txt").lstrip("/"), "above.txt%00.css"]
    _refused(app, base, ups)
    # a folder is never listed, with or without the slash
    for rel in ("css", "css/", "img/", "js/."):
        st, _, body = _http(app, base + rel)
        assert st != 200 and b"style.css" not in body and b"logo.png" not in body, (rel, st, body[:80])


def test_no_link_leads_out_of_the_page_folder(app, page, proj, tmp_path):
    site, out = proj / "site", tmp_path / "elsewhere"
    out.mkdir()
    (out / "in.txt").write_text(MARK, encoding="utf-8")
    (site / ".env").write_text(f"KEY={MARK}", encoding="utf-8")
    try:
        os.symlink(tmp_path / "outside.txt", site / "file-out.txt")
        os.symlink(out, site / "dir-out", target_is_directory=True)
        os.symlink(proj / "above.txt", site / "above-link.txt")       # still in the project, but not in the page's folder
        os.symlink(site / ".env", site / "settings.txt")              # inside, to a hidden file
        os.symlink(site / "css" / "style.css", site / "ok.css")       # inside, to a file of the site
    except OSError:
        pytest.skip("this account cannot make links")
    base = _show(page, proj)
    _served(app, base, "ok.css", (site / "css" / "style.css").read_bytes())
    _refused(app, base, ["file-out.txt", "dir-out/in.txt", "dir-out/", "above-link.txt", "settings.txt"])


def test_hidden_files_keys_and_passwords_are_never_served(app, page, proj):
    site = proj / "site"
    private = [".env", ".env.local", ".ENV", ".htpasswd", ".git/config", ".ssh/id_ed25519", "js/.hidden/x.js", "id_rsa", "server.pem",
               "private.key", "credentials.json", "client_secret_1.json", "secrets.json", "prod.env", "token.json",
               "aws-credentials.csv", "secrets/live.js", "config.php", "report.docx"]
    fine = ["css/design-tokens.css", "js/tokenizer.js", "js/keyboard.js", "js/secret-santa.js", "css/author.css", "js/auth.js",
            "design-tokens.json", "authors.json", "secret-santa.json"]      # ordinary names
    for rel in private + fine:
        (site / rel).parent.mkdir(parents=True, exist_ok=True)
        (site / rel).write_text(MARK if rel in private else "/* fine */", encoding="utf-8")
    base = _show(page, proj)
    for rel in fine:
        _served(app, base, rel, b"/* fine */")
    _refused(app, base, private + ["%2eenv", ".%65nv", ".git/", "js/../.env"])


def test_a_page_in_the_meshpool_home_gets_no_key_and_no_file_of_another_chat(app, page):
    """The home is a folder the viewer may open. A page there sits beside the file with the person's API key."""
    mh = app["mh"]
    (mh / "page.html").write_text("<!doctype html><link rel=stylesheet href=page.css><h1 id=h>Home</h1>", encoding="utf-8")
    (mh / "page.css").write_text("h1 { color: red }", encoding="utf-8")
    up = mh / "runs" / "_uploads" / "chat-b5other"
    up.mkdir(parents=True, exist_ok=True)
    (up / "note.txt").write_text(MARK, encoding="utf-8")
    (mh / "chats-b5.json").write_text(MARK, encoding="utf-8")
    other = mh / "runs" / "b5run"
    other.mkdir(parents=True)
    (other / "app.js").write_text(MARK, encoding="utf-8")
    base = _show(page, mh, "page.html")
    _served(app, base, "page.css", b"h1 { color: red }")
    _refused(app, base, ["meshpool.config", "runs/_uploads/chat-b5other/note.txt", "chats-b5.json", "runs/b5run/app.js"])


def test_the_site_is_read_only_and_its_address_cannot_be_guessed(app, page, proj):
    css = proj / "site" / "css" / "style.css"
    was = css.read_bytes()
    base = _show(page, proj)
    _served(app, base, "css/style.css", was)
    for method in ("POST", "PUT", "DELETE", "PATCH"):
        st = _http(app, base + "css/style.css", method, b"x", {"Content-Type": "text/plain"})[0]
        assert st >= 400, (method, st)
    assert css.read_bytes() == was
    secret = max(base.strip("/").split("/"), key=len)                 # the long random part of the address
    assert len(secret) >= 20, base
    assert _http(app, base.replace(secret, "x" * len(secret)) + "css/style.css")[0] in (403, 404)
    other = _show(page, proj, "site/pages/about.html")                # another page's folder is another address, with only its own files
    _served(app, other, "about.html", (proj / "site" / "pages" / "about.html").read_bytes())
    assert other != base
    _refused(app, other, ["index.html", "css/style.css", "../css/style.css"])
