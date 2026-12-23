"""A web page made of several files, shown in the preview (server.py routes, preview.js pvSiteOpen).

POST /api/preview/site {root, path}      {id, url}: keeps the page's folder under a long random id
GET  /api/preview/site?id=               {changed, url}: whether a file the frame asked for has changed on disk since
GET  /preview-frame/<id>/<path>          one file of that folder, for the sandboxed frame. The address is the secret.

Read only. Every request goes through files_api.safe (the project, the meshpool home, another chat's files) and must
then stay in the page's own folder with links followed. Only the kinds of file a web page is made of are served; hidden
files and folders, files that hold keys or passwords (private_files.py), and lists of folders never are. The page runs in
an origin of its own (server.PREVIEW_FRAME_CSP), so it can read these files only because each one says so
(Access-Control-Allow-Origin).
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
from meshpool_harness.ui.private_files import private_folder, private_inside, private_name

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

_LOCK = threading.Lock()
_SITES: "OrderedDict[str, _Site]" = OrderedDict()


class _Site:
    __slots__ = ("root", "dir", "name", "chat", "page", "query", "frames", "seen")

    def __init__(self, root: str, rel: str, chat: str):
        self.root, self.chat = root, chat
        self.dir, _, self.name = rel.rpartition("/")
        self.page = self.name          # the page of the site the frame shows now
        self.query = ""                # and what followed its address (item.html?id=7), so that the same item is drawn again
        self.frames = False            # that page has frames of its own: their requests are not a move to another page
        self.seen: dict = {}           # what the frame asked for: path -> (file, time and size, sha1), or None for a miss


def _get(sid: str) -> "_Site | None":
    with _LOCK:
        s = _SITES.get(sid)
        if s is not None:
            _SITES.move_to_end(sid)
        return s


def _url(sid: str, s: _Site) -> str:
    return f"/preview-frame/{sid}/{quote(s.page)}" + (f"?{s.query}" if s.query else "")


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
        _SITES[sid] = s = _Site(str(root), rel, FA.CHAT.get())
        while len(_SITES) > MAX_SITES:
            _SITES.popitem(last=False)
    return {"id": sid, "url": _url(sid, s)}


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
        if ext not in TYPES or (data and private_name(name[-1][:-len(ext)], ext)) or not _home_ok(folder, p, data):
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
        data = p.read_bytes() if at[1] <= MAX_BYTES else None
    except OSError:                                   # deleted between the two steps, no permission, or locked by another program
        return None
    if data is None or (posixpath.splitext(rel)[1].lower() in _DATA and private_inside(data)):
        return None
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
            if moves and ctype.startswith("text/html") and (not s.frames or headers.get("Sec-Fetch-User") == "?1"):
                s.page, s.query, s.frames = rel, query, bool(re.search(rb"<i?frame\b", data, re.I))
            return 200, data, ctype, {"Content-Security-Policy": csp, "Access-Control-Allow-Origin": "null"}
        if find(s, rel + "/index.html"):
            return 302, b"", "text/plain", {"Location": quote(rel.rsplit("/", 1)[-1]) + "/" + (f"?{query}" if query else "")}
        _note(s, rel, None)
    if not moves or not dest:
        # readable for the site's own script, as on any server: without it fetch() fails outright and `if (r.ok)` is never reached
        return 404, {"error": "not found"}, "application/json; charset=utf-8", {"Access-Control-Allow-Origin": "null"} if s else {}
    page = f'<!doctype html><meta charset="utf-8"><p dir="auto" style="font:15px system-ui,sans-serif;margin:24px">{html.escape(missing())}</p>'
    return 404, page.encode("utf-8"), "text/html; charset=utf-8", {"Content-Security-Policy": csp}


def changed(sid: str) -> dict:
    """Whether a file the frame asked for is different now, or one it missed is there. The frame then loads url again and
    the list starts afresh, so a file the new page does not use is not watched. Only those files are looked at, never the
    whole folder: it can be a project with thousands of files."""
    s = _get(sid)
    if s is None:
        raise ValueError("That preview is closed.")
    with _LOCK:
        seen = dict(s.seen)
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
            if rel == s.page:                         # the page itself is gone (or being replaced): what is shown stays
                return {"changed": False, "url": _url(sid, s)}
        diff = True
    if diff:
        with _LOCK:
            s.seen.clear()
    return {"changed": diff, "url": _url(sid, s)}
