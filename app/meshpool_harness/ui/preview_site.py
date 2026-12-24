"""A web page made of several files, shown in the preview (server.py routes, preview.js pvSiteOpen).

POST /api/preview/site {root, path}      {id, url}: keeps the page's folder under a long random id
GET  /api/preview/site?id=&page=         {changed, kept}: whether a file the frame asked for has changed on disk since (page: the
                                         address of the page it shows), and which files it did not get because of a key inside
GET  /preview-frame/<id>/<path>          one file of that folder, for the sandboxed frame. The address is the secret.

Read only. Every request goes through files_api.safe (the project, the meshpool home, another chat's files) and must
then stay in the page's own folder with links followed. Only the kinds of file a web page is made of are served; hidden
files and folders, files that hold keys or passwords (private_files.py), and lists of folders never are. The page runs in
an origin of its own (server.PREVIEW_SITE_CSP), so it can read these files only because each one says so
(Access-Control-Allow-Origin).

A page of the site may show another in a frame. The policy for these files therefore has no frame-ancestors: a page with no
origin never counts as 'self', so with it every such frame stayed empty. The app's own pages keep theirs ('none'), and all that
a stranger's page could frame is a sandboxed page whose address it cannot know.

The server sees the same request for a page in the preview and for a page in a frame of that page. The page itself knows: _SAY,
one line in front of it, tells the app its address, and the app listens only to the preview's own frame (preview.js). The same
line makes a menu in a frame work: the sandbox lets no page change the frame beside it (<a target="main">), only its own
frames, so the menu asks the page it is in.
"""
from __future__ import annotations

import hashlib
import html
import os
import posixpath
import re
import secrets
import threading
from collections import OrderedDict
from pathlib import Path
from urllib.parse import quote, unquote

from meshpool_harness import config as C
from meshpool_harness.ui import files_api as FA
from meshpool_harness.ui.private_files import private_data, private_folder

MAX_SITES = 24                 # pages kept at once; the one used longest ago goes first
MAX_BYTES = 60_000_000         # one file, the same limit as /raw
MAX_SEEN = 500                 # files watched for one page
_JS = "text/javascript"
# Fixed types: a system table that says something else for .js or .woff2 would make the browser refuse the file.
_CODE = {".html": "text/html", ".htm": "text/html", ".xhtml": "application/xhtml+xml", ".css": "text/css", ".less": "text/plain",
         ".js": _JS, ".mjs": _JS, ".cjs": _JS, ".jsx": _JS, ".ts": _JS, ".tsx": _JS, ".wasm": "application/wasm"}
_DATA = {".json": "application/json", ".map": "application/json", ".geojson": "application/json", ".topojson": "application/json",
         ".webmanifest": "application/manifest+json", ".xml": "application/xml", ".csv": "text/csv",
         ".tsv": "text/tab-separated-values", ".txt": "text/plain", ".md": "text/markdown", ".vtt": "text/vtt"}
_MEDIA = {".png": "image/png", ".apng": "image/apng", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
          ".webp": "image/webp", ".avif": "image/avif", ".bmp": "image/bmp", ".ico": "image/x-icon", ".svg": "image/svg+xml",
          ".woff": "font/woff", ".woff2": "font/woff2", ".ttf": "font/ttf", ".otf": "font/otf", ".eot": "application/vnd.ms-fontobject",
          ".mp3": "audio/mpeg", ".wav": "audio/wav", ".ogg": "audio/ogg", ".oga": "audio/ogg", ".m4a": "audio/mp4", ".aac": "audio/aac",
          ".flac": "audio/flac", ".mp4": "video/mp4", ".m4v": "video/mp4", ".webm": "video/webm", ".ogv": "video/ogg", ".mov": "video/quicktime",
          ".glb": "model/gltf-binary", ".gltf": "model/gltf+json", ".bin": "application/octet-stream", ".obj": "text/plain",
          ".mtl": "text/plain", ".glsl": "text/plain", ".vert": "text/plain", ".frag": "text/plain"}
TYPES = {**_CODE, **_DATA, **_MEDIA}
_PAGE = (".html", ".htm")

# It goes right behind the doctype: ahead of a policy in the page that would stop it, and of anything left open. It takes itself
# away before the page's own scripts run, and sends to the app's address only.
_SAY = b"<script>" + re.sub(rb"\n *", b"", b"""
    try { top.postMessage({mpPage: location.pathname + location.search}, location.origin) } catch (e) {}
    (() => {
        const mine = n => [...document.querySelectorAll("iframe,frame")].find(f => f.name === n);
        addEventListener("click", e => {
            const a = e.composedPath().find(x => x.localName === "a" && x.href), n = a && (a.target || document.querySelector("base[target]")?.target);
            if (!n || parent === top || e.defaultPrevented || e.ctrlKey || e.metaKey || e.shiftKey || !/^https?:/.test(a.href)) return;
            if (/^_(self|blank)$/i.test(n) || n === name || mine(n)) return;
            e.preventDefault();
            parent.postMessage({mpGo: [n, a.href]}, "*");
        });
        addEventListener("message", e => {
            const go = e.data && e.data.mpGo;
            if (!Array.isArray(go) || !/^https?:/.test(go[1]) || ![...Array(length).keys()].some(i => window[i] === e.source)) return;
            e.stopImmediatePropagation();
            const [n, u] = go, f = mine(n), last = parent === top;
            if (n === name || /^_parent$/i.test(n) || last && /^_top$/i.test(n)) location.href = u;
            else if (f) f.contentWindow.location.href = u;
            else if (!last) parent.postMessage({mpGo: go}, "*");
        });
    })();
    document.currentScript.remove()""") + b"</script>"
_DOCTYPE = re.compile(rb"(?:\xef\xbb\xbf)?(?:(?:\s|<!--(?:(?!-->).)*-->|<\?[^>]*>)*<!doctype[^>]*>)?", re.I | re.S)

_LOCK = threading.Lock()
_SITES: "OrderedDict[str, _Site]" = OrderedDict()


class _Site:
    __slots__ = ("root", "dir", "name", "chat", "seen", "kept")

    def __init__(self, root: str, rel: str, chat: str):
        self.root, self.chat = root, chat
        self.dir, _, self.name = rel.rpartition("/")
        self.seen: dict = {}           # what the frame asked for: path -> (file, time and size, sha1), or None for a miss
        self.kept: dict = {}           # what it did not get because of what is inside: path -> (file, time and size)


def _get(sid: str) -> "_Site | None":
    with _LOCK:
        s = _SITES.get(sid)
        if s is not None:
            _SITES.move_to_end(sid)
        return s


def open_site(root: str, rel: str) -> dict:
    """Keep the folder of one page for a preview frame. Raises ValueError for a path the viewer may not open."""
    rel = posixpath.normpath(str(rel or "").replace("\\", "/").strip())
    p = FA.safe(root, rel)[1]
    if not p.is_file():
        raise ValueError("That file is gone.")
    if p.suffix.lower() not in _PAGE:
        raise ValueError("Only a web page opens this way.")
    sid = secrets.token_urlsafe(18)
    with _LOCK:
        _SITES[sid] = _Site(str(root), rel, FA.CHAT.get())
        while len(_SITES) > MAX_SITES:
            _SITES.popitem(last=False)
    return {"id": sid, "url": f"/preview-frame/{sid}/{quote(posixpath.basename(rel))}"}


def _home_ok(folder: Path, p: Path, data: bool) -> bool:
    """The meshpool home and its runs folder hold keys, chats and other chats' files. A page kept in a folder inside them
    (a chat's own folder) has that folder; a page right in one of them, or above, gets no folder of it and no data file."""
    for top in (C.home().resolve(), C.runs_dir().resolve()):
        if top in p.parents and top not in folder.parents and (folder != top or p.parent != top or data):
            return False
    return True


def find(s: _Site, rel: str) -> "Path | None":
    """The real file for a path in the page's folder, or None when it is not one the frame may have."""
    parts = rel.split("/")
    if "\0" in rel or "\\" in rel or (os.name == "nt" and ":" in rel) or any(not x or x.startswith(".") for x in parts):
        return None
    if posixpath.splitext(rel)[1].lower() not in TYPES:
        return None
    was = FA.CHAT.set(s.chat)                         # the frame's own requests cannot say which chat they belong to
    try:
        folder = FA.safe(s.root, s.dir)[1]
        p = FA.safe(s.root, f"{s.dir}/{rel}" if s.dir else rel)[1]
        if not p.is_file():
            return None
    except (ValueError, OSError):
        return None
    finally:
        FA.CHAT.reset(was)
    if rel == s.name:                                 # the page the person opened, even when it is a link to one elsewhere in the project
        return p if p.suffix.lower() in _PAGE else None
    if folder not in p.parents:
        return None
    for name in ((*p.relative_to(folder).parts,), (*parts,)):      # where a link leads counts as much as what it is called
        ext = posixpath.splitext(name[-1])[1].lower()
        data = ext in _DATA
        if any(x.startswith(".") for x in name) or any(private_folder(x, data) for x in name[:-1]):
            return None
        if ext not in TYPES or not _home_ok(folder, p, data):
            return None
    return p


def _state(p: Path) -> tuple:
    st = p.stat()
    return st.st_mtime_ns, st.st_size


def _load(s: _Site, rel: str) -> "tuple | None":
    """(file, time and size, bytes) of a file the frame gets, or None: not there, not allowed, too large, or it cannot be
    read now. serve and changed both ask here, so a file that was refused counts as new only when it would be served:
    with two answers to that question the page was drawn again every two seconds, for as long as it was open."""
    p = find(s, rel)
    if p is None:
        return None
    try:
        at = _state(p)
        if s.kept.get(rel) == (p, at):                # looked at before, and the same since
            return None
        data = p.read_bytes() if at[1] <= MAX_BYTES else None
    except OSError:                                   # deleted between the two steps, no permission, or locked by another program
        return None
    if data is None:
        return None
    # what it is called here and where it leads: both names count, as in find
    if any(posixpath.splitext(n)[1].lower() in _DATA and private_data(n, data) for n in {posixpath.basename(rel), p.name}):
        with _LOCK:
            if len(s.kept) < MAX_SEEN:
                s.kept[rel] = (p, at)
        return None
    with _LOCK:
        s.kept.pop(rel, None)
    return p, at, data


def _note(s: _Site, rel: str, what) -> None:
    with _LOCK:
        if rel in s.seen or len(s.seen) < MAX_SEEN:
            s.seen[rel] = what


def _ctype(rel: str, data: bytes) -> str:
    t = TYPES[posixpath.splitext(rel)[1].lower()]
    if t.startswith("text/"):
        try:
            data.decode("utf-8")
            t += "; charset=utf-8"
        except ValueError:                            # another encoding: the page says which in its own <meta>
            pass
    return t


def _says(data: bytes) -> bytes:
    """A page with _SAY in it. Not in UTF-16, where those bytes are other letters: the preview does not follow a link to such a page."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data
    at = _DOCTYPE.match(data).end()
    return data[:at] + _SAY + data[at:]


def serve(sid: str, path: str, query: str, headers, csp: str, missing) -> tuple:
    """(status, body, type, headers) for one request of the frame. path: what follows the id, still percent-encoded;
    query: what follows the "?". missing(): the sentence shown when a link of the site leads to a file that is not there or not shown."""
    dest = (headers.get("Sec-Fetch-Dest") or "").lower()
    moves = dest in ("", "iframe", "frame", "document")            # the frame shows this one, it is not a part of a page
    s = _get(sid)
    rel = unquote(path)
    if s is not None:
        if not rel or rel.endswith("/"):
            rel += "index.html"
        got = _load(s, rel)
        if got:
            p, at, data = got
            _note(s, rel, (p, at, hashlib.sha1(data).digest()))
            ctype = _ctype(rel, data)
            # an older browser does not say what it is for; one that opens a page asks for text/html by name
            if ctype.startswith("text/html") and moves and (dest or "text/html" in (headers.get("Accept") or "")):
                data = _says(data)
            return 200, data, ctype, {"Content-Security-Policy": csp, "Access-Control-Allow-Origin": "null"}
        if find(s, rel + "/index.html"):
            return 302, b"", "text/plain", {"Location": quote(rel.rsplit("/", 1)[-1]) + "/" + (f"?{query}" if query else "")}
        _note(s, rel, None)
    if not moves or not dest:
        # readable for the site's own script, as on any server: without it fetch() fails outright and `if (r.ok)` is never reached
        return 404, {"error": "not found"}, "application/json; charset=utf-8", {"Access-Control-Allow-Origin": "null"} if s else {}
    page = f'<!doctype html><meta charset="utf-8"><p dir="auto" style="font:15px system-ui,sans-serif;margin:24px">{html.escape(missing())}</p>'
    return 404, page.encode("utf-8"), "text/html; charset=utf-8", {"Content-Security-Policy": csp}


def changed(sid: str, page: str = "") -> dict:
    """Whether a file the frame asked for is different now, or one it missed is there. The frame then loads its page again and
    the list starts afresh, so a file the new page does not use is not watched. Only those files are looked at, never the
    whole folder: it can be a project with thousands of files."""
    s = _get(sid)
    if s is None:
        raise ValueError("That preview is closed.")
    with _LOCK:
        seen, kept = dict(s.seen), sorted(s.kept)
    shown = unquote(page.partition("?")[0]).removeprefix(f"/preview-frame/{sid}/") or s.name
    diff = False
    for rel, was in seen.items():
        if was is None:
            diff = diff or _load(s, rel) is not None
            continue
        p, at, sha = was
        try:
            now = _state(p)
            if now == at:
                continue
            if now[1] == at[1] and hashlib.sha1(p.read_bytes()).digest() == sha:      # saved again with the same content
                _note(s, rel, (p, now, sha))
                continue
        except OSError:
            # the page itself is gone (or being replaced): what is shown stays
            if rel == shown or shown.endswith("/") and rel == shown + "index.html":
                return {"changed": False, "kept": kept}
        diff = True
    if diff:
        with _LOCK:
            s.seen.clear()
            s.kept.clear()
    return {"changed": diff, "kept": kept}
