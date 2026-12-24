"""G6: a page the person made (an artifact) sent to someone else: as one HTML file that works offline, or as a zip.

THE CONTRACT. POST /api/share/page {root, path, format: "html"|"zip"} -> 200 {ok, path, name, size, missing: [addresses]}
  The file lands in Downloads, as in test_share_export.py. root and path go through the same check as /raw (files_api): a
  file outside the folder, by .. or by a link, is never read, also not when the page names it.
  html  styles, scripts, pictures and fonts of the page's own folder go into the file, a picture named in a style sheet
        too (read from the style sheet's own place). The page's scripts still run: it is the person's page. Nothing is
        fetched when the file is opened. What a script names (a list of pictures drawn later, a name it puts together, data
        it loads) goes in too, and the page's script gets it from inside the file: what lies on the internet stays an address and is in `missing`, as is what is not on disk, a second page
        that is linked to, and a script module that loads another file. The page says it in one line and offers the zip.
        The person's files are not changed.
  zip   the page and what it uses, at the same places, the other pages it links to included, and nothing else of the
        folder. Uses bundle.write_zip and bundle_pages.page_files (F2) when they are there.
docs/dev/share-contract.md says what a server would have to do for a link that others can open."""
from __future__ import annotations

import base64
import re
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from share_support import Html, ask, chat, down, png  # noqa: E402,F401
from test_ws09_turns import A  # noqa: E402,F401

PAGE = "/api/share/page"
INDEX = """<!doctype html><html><head><title>Shop</title>
<link rel="stylesheet" href="css/style.css?v=2"><link rel="icon" href="img/logo.png">
<script src="https://cdn.example.com/chart.js"></script></head>
<body><img id="logo" src="./img/logo.png" srcset="img/logo.png 1x"><img src="../private.png"><img src="img/link.png">
<a href="about.html">About</a><a href="https://example.com/">Out</a>
<script src="js/app.js" defer></script><script>document.title = "Inline ran";</script></body></html>"""


@pytest.fixture
def site(A, tmp_path):  # noqa: F811
    r = A.PROJ / "site"
    for n, b in {"index.html": INDEX.encode(), "about.html": b"<!doctype html><link rel=stylesheet href=css/style.css><p>About us</p>",
                 "css/style.css": b"@import 'base.css'; body{color:rgb(1,2,3);background:url(\"../img/bg.png\")}",
                 "css/base.css": b"h1{color:red}", "js/app.js": b"window.ran = '</script>' + 1; // done", "img/logo.png": png(),
                 "img/bg.png": png(9, 9), "notes.txt": b"PRIVATE-NOTES", ".env": b"KEY=1", "salaries.xlsx": b"x"}.items():
        (r / n).parent.mkdir(parents=True, exist_ok=True)
        (r / n).write_bytes(b)
    (A.PROJ / "private.png").write_bytes(png(rgb=(255, 0, 0)))
    (r / "img/link.png").symlink_to(A.PROJ / "private.png")
    chat(A, ("ask", "Make a shop page"), "Here it is.")            # a chat in this folder: the folder is known
    return r


def _ask(ask, r, **kw):  # noqa: F811
    st, a = ask("/api/projects", action="add", path=str(r))
    assert st == 200, a
    return ask(PAGE, root=str(r), **{"path": "index.html", **kw})


def test_a_page_as_one_file(A, ask, site, down):  # noqa: F811
    before = {p: p.read_bytes() for p in site.rglob("*") if p.is_file()}
    st, r = _ask(ask, site, format="html")
    assert st == 200, r
    assert Path(r["path"]).parent == down and r["name"].endswith(".html") and [p.name for p in down.iterdir()] == [r["name"]]
    d = Html(r["path"])
    css = " ".join(d.all("//style/text()")) + "".join(
        base64.b64decode(h.split(",", 1)[1]).decode() for h in d.all("//link/@href") if h.startswith("data:text/css"))
    assert "rgb(1,2,3)" in css and "h1{color:red}" in css and "../img/bg.png" not in css
    assert base64.b64encode(png(9, 9)).decode()[:60] in css
    assert d.all("//img[@id='logo']/@src")[0].startswith("data:image/png")
    assert "window.ran" in d.raw and "Inline ran" in d.raw
    here = [v for v in d.all("//script/@src | //link/@href | //img/@src") if not v.startswith(("data:", "https:"))]
    assert set(here) <= {"../private.png", "img/link.png"}, here
    assert not any("img/logo.png" in v for v in d.all("//@srcset")), "the browser takes this one first, and it is not there"
    assert base64.b64encode(png(rgb=(255, 0, 0))).decode()[:80] not in d.raw, "a file outside the folder was put in"
    assert "PRIVATE-NOTES" not in d.raw and str(site) not in d.raw
    for x in ("https://cdn.example.com/chart.js", "about.html", "private.png"):
        assert any(x in m for m in r["missing"]), (x, r["missing"])
    assert not any("example.com/" == m[-12:] for m in r["missing"]), "a plain link out is not missing"
    assert before == {p: p.read_bytes() for p in site.rglob("*") if p.is_file()}


def test_a_page_as_a_zip(A, ask, site):  # noqa: F811
    st, r = _ask(ask, site, format="zip")
    assert st == 200, r
    with zipfile.ZipFile(r["path"]) as z:
        names = {re.sub(r"^site/", "", n) for n in z.namelist() if not n.endswith("/")}
    assert names == {"index.html", "about.html", "css/style.css", "css/base.css", "js/app.js", "img/logo.png", "img/bg.png"}
    assert any("cdn.example.com" in m for m in r["missing"]) and not any("about" in m for m in r["missing"])


def test_a_page_that_is_one_file_already(A, ask, site):  # noqa: F811
    text = "<!doctype html><title>One</title><p id=a></p><script>a.textContent = 'مرحبا';</script>"
    (site / "one.html").write_text(text, encoding="utf-8")
    st, r = _ask(ask, site, path="one.html", format="html")
    assert st == 200 and r["missing"] == [] and "مرحبا" in Path(r["path"]).read_text(encoding="utf-8")


def test_a_module_that_loads_another_file_is_said(A, ask, site):  # noqa: F811
    (site / "m.html").write_text("<!doctype html><script type=module>import {a} from './js/a.js'; a();</script>")
    (site / "js/a.js").write_text("export const a = () => 1;")
    st, r = _ask(ask, site, path="m.html", format="html")
    assert st == 200 and any("a.js" in m for m in r["missing"]), r


SHOP = """const products = [{name: 'Green tea', img: 'img/green.png'}, {name: 'Black tea', img: 'img/black.png'}]; // not img/bg.png
g.innerHTML = products.map(p => '<img src="' + p.img + '">').join('');"""


def _write(site, files):
    for n, t in files.items():
        (site / n).parent.mkdir(parents=True, exist_ok=True)
        (site / n).write_bytes(t if isinstance(t, bytes) else t.encode())


@pytest.mark.parametrize("js", [
    SHOP, SHOP.replace("'img/green.png'", "'green.png'").replace("'img/black.png'", "'black.png'").replace('src="', 'src="img/'),
    "['green', 'black'].map(n => `<img src=\"img/${n}.png\">`)", "const names = ['Green', 'Black']; x.src = 'img/' + names[0].toLowerCase() + '.png';"])
def test_a_script_that_names_its_pictures_in_data_keeps_them(A, ask, site, js):  # noqa: F811
    _write(site, {"shop.html": "<!doctype html><title>Tea</title><div id=g></div><script src='app.js'></script>", "app.js": js,
                  "img/green.png": png(60, 60, (0, 150, 0)), "img/black.png": png(61, 61)})
    st, r = _ask(ask, site, path="shop.html", format="html")
    text = Path(r["path"]).read_text(encoding="utf-8")
    assert st == 200 and r["missing"] == []
    assert all(base64.b64encode(p).decode() in text for p in (png(60, 60, (0, 150, 0)), png(61, 61)))
    assert base64.b64encode(png(9, 9)).decode() not in text, "a picture that only a comment names, or nothing"
    st, r = _ask(ask, site, path="shop.html", format="zip")
    with zipfile.ZipFile(r["path"]) as z:
        assert {n.split("/", 1)[1] for n in z.namelist()} == {"shop.html", "app.js", "img/green.png", "img/black.png"} and r["missing"] == []


@pytest.mark.parametrize("fmt", ["html", "zip"])
def test_what_a_script_names_and_is_not_inside_is_said(A, ask, site, fmt):  # noqa: F811
    """A document the page only names is the person's to send. A folder whose files cannot be told apart is said too."""
    _write(site, {"list.html": "<!doctype html><script>const f = ['salaries.xlsx', 'https://cdn.example.com/a.png']; const s = 'see notes.txt for more';"
                  "show('pics/' + load());</script>", "pics/one.png": png()})
    st, r = _ask(ask, site, path="list.html", format=fmt)
    assert st == 200 and sorted(r["missing"]) == ["https://cdn.example.com/a.png", "pics/", "salaries.xlsx"], r


@pytest.mark.parametrize("fmt", ["html", "zip"])
def test_the_scripts_of_an_import_map_are_inside(A, ask, site, fmt):  # noqa: F811
    _write(site, {"map.html": '<!doctype html><script type="importmap">{"imports":{"n":"./js/n.js"}}</script><script type=module>import {v} from "n";</script>',
                  "js/n.js": "export const v = 'IN-THE-MAP';"})
    st, r = _ask(ask, site, path="map.html", format=fmt)
    assert st == 200 and r["missing"] == []
    if fmt == "zip":
        assert any(n.endswith("js/n.js") for n in zipfile.ZipFile(r["path"]).namelist())
    else:
        assert "IN-THE-MAP" in Path(r["path"]).read_text(encoding="utf-8")


@pytest.mark.parametrize("path,fmt", [("../private.png", "html"), ("notes.txt", "html"), ("gone.html", "zip"), ("index.html", "exe")])
def test_what_is_not_a_page_of_the_folder_is_refused(A, ask, site, down, path, fmt):  # noqa: F811
    st, r = _ask(ask, site, path=path, format=fmt)
    assert st in (400, 404) and re.fullmatch(r"[A-Z][^{}<>]{8,200}\.", r.get("error", "")), (st, r)
    assert not down.exists() or not list(down.iterdir())


def test_the_page_for_a_server_is_written():
    p = Path(__file__).resolve().parents[2] / "docs/dev/share-contract.md"
    assert p.is_file(), "docs/dev/share-contract.md: what a server must do for hosted links"
    t = p.read_text(encoding="utf-8").lower()
    for x in ("post ", "delete ", "expire", "revoke", "size", "content-security-policy", "separate domain", "takedown", "who can open"):
        assert x in t, x
