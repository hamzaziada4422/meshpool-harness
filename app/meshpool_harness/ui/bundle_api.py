"""Several files as one result: "Download all" on a reply, a chat and a project, and the zip a message asked for.

Which files belong to a chat is taken from its own record, never from the page: the files its replies made ("files" and
"checkpoint" events), and what a web page among them uses. bundle.py writes the zip. tests/test_bundle.py holds the
contract, tests/test_bundle_chat.py what goes in."""
from __future__ import annotations

import html
import json
import os
import posixpath
import re
import threading
import zipfile
import zlib
from pathlib import Path
from urllib.parse import unquote

from meshpool_harness import bundle as B
from meshpool_harness.core import deliver as DL

_SAVING = threading.Lock()                           # one at a time: two saves never take the same name
_PICTURE = {"png", "jpg", "jpeg", "gif", "webp", "svg", "ico", "avif", "bmp"}
# What lies beside a web page only for the page (its own files, never a document)
_WEB = _PICTURE | {"css", "js", "mjs", "cjs", "json", "webmanifest", "woff", "woff2", "ttf", "otf", "eot", "html", "htm", "wasm",
                   "glb", "gltf", "vtt"}
_LINKED = _WEB | (set(DL.DELIVERABLE) - {"zip"}) | {"webm", "ogv", "ogg", "m4a", "xml", "wasm"}
_PAGE = (".html", ".htm")


def _ext(p) -> str:
    return str(p).rsplit(".", 1)[-1].lower() if "." in str(p) else ""


# ------------------------------------------------------------------------------------------------ what a chat made
def _steps(evs: list):
    """The replies of a chat: (index of the message, its events)."""
    starts = [i for i, e in enumerate(evs) if e.get("type") == "user" and not e.get("steer")]
    for a, z in zip(starts, starts[1:] + [len(evs)]):
        yield a, evs[a:z]


def _row(src, name: str, root) -> dict:
    return {"src": Path(src), "name": name, "root": Path(root)}


def _own(rel: str) -> bool:
    """A file of the person's result: not hidden, not a tool's own folder, not an engine's build file."""
    from meshpool_harness.ui import workbench as W
    parts = rel.split("/")
    return bool(rel) and not rel.endswith("/") and not any(p.startswith(".") or p in DL._SKIP_DIRS for p in parts) \
        and not W.is_build_file(rel) and not DL._office_temp(rel)


def _elsewhere(evs: list, root: Path) -> set[str]:
    """Files outside the chat's folder that a step of the reply said it saved there, by a full path. A link in the folder
    to someone's file is not that: its target shows up as a file outside too."""
    out, tops = set(), {os.path.normpath(root), os.path.normpath(root.resolve())}
    for raw in DL.paths_in_events(evs, root):
        p = Path(os.path.expanduser(str(raw).strip().strip("\"'`")))
        n = os.path.normpath(p)
        if p.is_absolute() and not any(n == t or n.startswith(t + os.sep) for t in tops):
            try:
                out.add(str(p.resolve()))
            except OSError:
                continue
    return out


def _add(files: dict, rows: list, evs: list, root: Path) -> None:
    """The rows of a "files" event (or of the reply that is ending) that the reply wrote."""
    out = None
    for f in rows:
        if f.get("new") is False:
            continue
        rel = str(f.get("path") or "")
        if f.get("inside"):
            if _own(rel):
                files[rel] = _row(root / rel, rel, root)
            continue
        out = _elsewhere(evs, root) if out is None else out
        ab = Path(str(f.get("abs") or ""))
        if str(ab) in out and not any(p.startswith(".") for p in ab.parts):
            files[str(ab)] = _row(ab, ab.name, ab.parent)


def _attached(text: str, root: Path) -> list[dict]:
    """The files attached to a message, as its own line names them (Session._save_files)."""
    out = []
    for where, names in re.findall(r"^Attached files \(in ([^)]*)\): (.+)$", str(text or ""), re.M):
        # a name may hold ", " itself: the longest piece that is a file on disk
        bits = names.split(", ")
        while bits:
            for k in range(len(bits), 0, -1):
                p = Path(", ".join(bits[:k]))
                p = p if p.is_absolute() else root / p
                try:
                    if p.is_file():
                        out.append(_row(p, p.name, p.parent))
                        break
                except OSError:
                    pass
            bits = bits[k:]
    return out


def replies(evs: list, root) -> list[dict]:
    """[{n, at: (first, last event), files: {path: row}, dropped, zips, attached}] for each reply of a chat, oldest first."""
    root, out = Path(root), []
    for a, part in _steps(evs):
        r = {"n": 0, "at": (a, a + len(part)), "files": {}, "dropped": set(), "zips": [],
             "attached": _attached(part[0].get("text"), root)}
        for e in part:
            if e.get("type") == "files":
                _add(r["files"], e.get("files") or [], part, root)
                z = str((e.get("bundle") or {}).get("path") or "")
                if z:
                    r["zips"].append(z)
            elif e.get("type") == "checkpoint":
                for t in e.get("turns") or []:
                    r["n"] = int(t.get("n") or 0) or r["n"]
                    for c in t.get("changed") or []:
                        rel = str(c.get("path") or "").replace("\\", "/")
                        if c.get("status") == "deleted":
                            r["dropped"].add(rel)
                            r["files"].pop(rel, None)
                        elif _own(rel) and not c.get("ambiguous"):          # ambiguous: someone else wrote it meanwhile
                            r["files"].setdefault(rel, _row(root / rel, rel, root))
                for rel in e.get("gone") or []:
                    r["files"].pop(str(rel), None)
        for z in r["zips"]:
            r["files"].pop(z, None)                                # a zip of these files is not one of them
        out.append(r)
    return out


def _together(rs: list[dict]) -> dict:
    """The files of several replies, without what a later one deleted."""
    files: dict = {}
    for r in rs:
        for rel in r["dropped"]:
            files.pop(rel, None)
        files.update(r["files"])
    for r in rs:
        for z in r["zips"]:
            files.pop(z, None)
    return files


# ------------------------------------------------------------------------------------------------ what a web page uses
_ATTR = re.compile(r"(?:href|src|srcset|poster|data|content|data-[\w-]+)\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s\"'>]+))", re.I)
_URL = re.compile(r"url\(\s*[\"']?([^\"')]+)[\"']?\s*\)|@import\s+[\"']([^\"']+)[\"']", re.I)
_QUOTED = re.compile(r"([\"'`])((?:(?!\1)[^\n<>\\]){1,300}?)\1")


def _refs(text: str, ext: str):
    for m in _URL.finditer(text):
        yield m.group(1) or m.group(2)
    if ext in ("html", "htm", "svg"):
        for m in _ATTR.finditer(text):
            v = html.unescape(m.group(1) or m.group(2) or m.group(3) or "")
            yield v
            if "," in v or " " in v:                 # srcset="a.png 1x, b.png 2x"
                yield from (x.split()[0] for x in v.split(",") if x.split())
    if ext in ("html", "htm", "js", "mjs", "cjs", "json", "webmanifest"):
        for m in _QUOTED.finditer(text):
            yield m.group(2)


def page_files(root, page: str) -> list[str]:
    """The page and every file of the chat's folder it uses, and what those use: paths in the folder."""
    root, out, todo = Path(root), [], [page]
    top = posixpath.dirname(page)
    while todo and len(out) < 2000:
        rel = todo.pop(0)
        if rel in out:
            continue
        out.append(rel)
        ext = _ext(rel)
        if ext not in ("html", "htm", "css", "js", "mjs", "cjs", "svg", "json", "webmanifest"):
            continue
        try:
            if (root / rel).stat().st_size > 5_000_000:
                continue
            text = (root / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for ref in dict.fromkeys(_refs(text, ext)):
            ref = unquote(re.split(r"[?#]", ref.strip())[0])
            if _ext(ref) not in _LINKED or re.match(r"[a-z][a-z0-9+.-]*:|//", ref, re.I) or "\0" in ref:
                continue
            for base in dict.fromkeys((posixpath.dirname(rel), top)):       # a script's paths are read from the page
                p = posixpath.normpath(posixpath.join(base, ref.replace("\\", "/").lstrip("/")))
                if p.startswith("..") or p in out or p in todo or not _own(p):
                    continue
                try:
                    if (root / p).is_file() and not B._refused(root / p, root):
                        todo.append(p)
                        break
                except OSError:
                    continue
    return out


def _site(files: dict, root, page: str) -> list[str]:
    """A page as one thing: what it uses, and in a folder of its own the other web files the reply made there."""
    top = posixpath.dirname(page)
    beside = [p for p in files if top and p.startswith(top + "/") and _ext(p) in _WEB]
    return list(dict.fromkeys(page_files(root, page) + beside))


def uses(files: dict, root) -> dict:
    """{page: the other files that belong to it} for each web page of a reply that is more than one file."""
    out, done = {}, set()
    pages = sorted((p for p in files if p.lower().endswith(_PAGE) and not Path(p).is_absolute()),
                   key=lambda p: (p.count("/"), not posixpath.basename(p).lower().startswith("index."), p))
    for p in pages:
        if p in done:
            continue
        got = _site(files, root, p)
        if len(got) > 1:
            done.update(got)
            out[p] = [x for x in got if x != p][:300]
    return out


def _whole(files: dict, root) -> list[tuple]:
    """The files as items for the zip, each web page with what it uses."""
    names = dict.fromkeys(files)
    for p in [p for p in files if p.lower().endswith(_PAGE) and not Path(p).is_absolute()]:
        names.update(dict.fromkeys(page_files(root, p)))
    root = Path(root)
    return [(r["src"], r["name"], r["root"]) for r in (files.get(n) or _row(root / n, n, root) for n in names)]


# ------------------------------------------------------------------------------------------------ Download all
class _NoChat(Exception):
    pass


def _chat_events(cid: str) -> tuple[list, str]:
    """A chat's events and folder, without opening it: from the open chat, else from its saved transcript."""
    from meshpool_harness.ui import agent_api as A
    if not re.fullmatch(r"[\w-]+", cid) or cid in A.DELETED or not A.exists(cid) or A.read_meta(cid).get("deleted"):
        raise _NoChat
    with A.LOCK:
        s = A.LIVE.get(cid)
    if s is not None:
        with s.lock:
            return list(s.events), str(s.workdir or "")
    row = A._disk_rows()[0].get(cid) or {}
    return list((A._transcript(cid) or {}).get("events") or []), str(row.get("workdir") or "")


def _title(cid: str) -> str:
    from meshpool_harness.ui import agent_api as A
    with A.LOCK:
        s = A.LIVE.get(cid)
    raw = A.read_meta(cid).get("title") or (s.agent.title if s is not None else (A._disk_rows()[0].get(cid) or {}).get("title"))
    return str(A.nice_title(raw or "") or "")


def _stem(name: str) -> str:
    """A title as the name of a file or a folder: one part, not too long for any disk."""
    s = B.safe_name(re.sub(r"[\\/]+", "-", str(name or "").strip()))[:80].rstrip(" .")
    return "Files" if not s or s == "file" else s


def _up(items: list, folder: str) -> list:
    """A folder or a site deep in the chat's folder: its own name stays, the folders above it go."""
    above = posixpath.dirname(folder)
    if above and all(n.startswith(above + "/") for _, n, _ in items):
        return [(s, n[len(above) + 1:], r) for s, n, r in items]
    return items


def _chat_items(b: dict) -> tuple[list, str]:
    cid = str(b.get("chat") or "")
    evs, root = _chat_events(cid)
    rs = replies(evs, root)
    if b.get("turn") is not None or b.get("at") is not None:
        n, at = int(b.get("turn") or 0), int(b.get("at") if b.get("at") is not None else -1)
        mine = [r for r in rs if (r["n"] == n if n else r["at"][0] <= at < r["at"][1])]
        if not mine:
            raise ValueError("That reply is no longer in this chat. Open the chat again and try once more.")
        files = _together(mine)
    else:
        files = _together(rs)
    folder, page = str(b.get("folder") or "").strip("/"), str(b.get("page") or "")
    if folder:
        items = [i for i in _whole({p: r for p, r in files.items() if p.startswith(folder + "/")}, root)]
        return _up(items, folder), posixpath.basename(folder)
    if page:
        if page not in files or not page.lower().endswith(_PAGE):
            raise ValueError("That page is not one this reply made.")
        have = _site(files, root, page)
        top = posixpath.dirname(page)
        name = posixpath.basename(top) or (posixpath.splitext(page)[0] if not page.lower().startswith("index.") else _title(cid))
        items = [(r["src"], r["name"], r["root"]) for r in (files.get(p) or _row(Path(root) / p, p, root) for p in have)]
        return (_up(items, top) if top else items), name
    return _whole(files, root), _title(cid)


def _project_items(pid: str) -> tuple[list, str]:
    from meshpool_harness import project_store as PS
    from meshpool_harness.ui import agent_api as A
    try:
        meta = PS.get_meta(pid)
    except (KeyError, ValueError):
        raise _NoChat from None
    items, names = [], {"reference files"}
    for row in sorted((r for r in A.listing() if r.get("project_id") == pid), key=lambda r: r.get("created") or 0):
        try:
            evs, root = _chat_events(row["id"])
        except _NoChat:
            continue
        got = _whole(_together(replies(evs, root)), root)
        if got:
            top = B._free(_stem(_title(row["id"]) or row.get("title")), names)
            items += [(s, top + "/" + n, r) for s, n, r in got]
    for k in PS.knowledge_list(pid):
        p = PS.knowledge_path(pid, k["name"])
        items.append((p, "Reference files/" + k["name"], p.parent))
    return items, str(meta.get("name") or "")


def save(b: dict) -> tuple[int, dict]:
    try:
        items, name = _project_items(str(b["project"])) if b.get("project") else _chat_items(b)
    except _NoChat:
        return 404, {"error": "That project is gone." if b.get("project") else "That chat is gone."}
    if not items:
        raise ValueError("There are no files to save here yet.")
    d = DL.downloads_dir()
    try:
        with _SAVING:
            d.mkdir(parents=True, exist_ok=True)
            r = B.write_zip(DL._unique(d, _stem(name) + ".zip"), items)
    except DL.SaveError as e:
        raise ValueError(str(e)) from e
    except OSError as e:
        raise ValueError(f"meshpool could not use the folder {d}: {e.strerror or e}.") from e
    DL.register([{"abs": str(Path(r["path"]).resolve())}])           # so "Show" can reveal it
    return 200, {"ok": True, **r}


def handle(method: str, u, body: bytes = b""):
    if u.path == "/api/bundle/save" and method == "POST":
        b = json.loads(body.decode("utf-8")) if body else {}
        return save(b if isinstance(b, dict) else {})
    return 404, {"error": "not found"}


# ------------------------------------------------------------------------------------------------ "zip these"
_MAKES = re.compile(r"\b(?:write|make|create|draft|build|generate|design|prepare|translate|convert|export|turn|produce|do|add|"
                    r"redo|rewrite|update|change|fix|edit|split|rename|summari[sz]e)\b|(?<!\w)(?:و|ثم )?(?:اكتب|انشي|انشيء|"
                    r"انشئ|اعمل|صمم|حضر|ترجم|حول|جهز|سوي?|عدل|غير|لخص)", re.I)
_ZIPPING = re.compile(r"zip|archive|compress|bundle|pack|one (?:file|go)|ضغط|زيب|ارشيف|ملف واحد", re.I)
_ATTACHED = re.compile(r"\b(?:attached|attachments?|uploaded)\b|مرفق|ارفقت", re.I)
_KINDS = {"deck": "pptx ppt odp", "slide": "pptx ppt odp", "presentation": "pptx ppt odp", "powerpoint": "pptx ppt odp",
          "excel": "xlsx xlsm xls ods csv", "spreadsheet": "xlsx xlsm xls ods csv", "workbook": "xlsx xlsm xls ods",
          "word": "docx doc odt rtf", "pdf": "pdf", "picture": "png jpg jpeg gif webp svg", "image": "png jpg jpeg gif webp svg",
          "website": "html htm", "site": "html htm"}
_STOP = set("the a an my your our all both of these those them em it this and with plus two three four five six seven eight "
            "nine ten file files document documents doc docs everything version versions result results output outputs together "
            "up me for please also too now lot thing things model models".split())
_COUNT = {"two": 2, "both": 2, "three": 3, "four": 4, "five": 5, "six": 6}


def _key(s) -> str:
    return B._plain(str(s)).casefold()


def _subject(text: str) -> list[str]:
    """The words that say which files, in the part of the message that asks for the zip: "the deck and the memo"."""
    for c in reversed(B._clauses(B._plain(text))):
        if not B.asks(c):
            continue
        v = next((x for x in B._VERB.finditer(c) if B._object(c, x)), None)
        noun = B._INTO_ZIP.search(c)
        if v:
            part = re.split(r"\b(?:so|for|in|into|as|then|that|and (?:send|e?mail|share|give|save|put))\b|:", c[v.end():])[0]
        elif noun:
            part = re.split(r"\b(?:put|place|give|send|have|get|save|want|need)\b", c[:noun.start()], flags=re.I)[-1]
        else:
            part = ""
        return [w for w in re.findall(r"\w+", part.lower()) if w not in _STOP and not w.isdigit()]
    return []


def _pick(rs: list[dict], now: dict, text: str, root: Path, theirs=None) -> tuple[dict, bool]:
    """(the files the message means, is that certain). Nothing when it names a file that is not the chat's: the model's."""
    mode, before = B.asks(text), [r for r in rs if r["files"]]
    makes = bool(_MAKES.search(re.sub(B._A_ZIP, " ", B._plain(text))))
    sent = _attached(text, root)
    if sent or _ATTACHED.search(B._plain(text)):
        sent = sent or next((r["attached"] for r in reversed(rs) if r["attached"]), [])
        got = {str(r["src"]): r for r in sent}
        return ({**got, **now["files"]} if makes else got), True
    # a message that only asks for the zip means what was there before it, not the helper script the model wrote for it
    told = [*before, now] if makes or not before else before
    chat = _together(told)
    said, named = _key(text), {}
    known = {**{str(r["src"]): r for x in rs for r in x["attached"]}, **chat}
    for p, r in sorted(known.items(), key=lambda kv: -len(kv[1]["name"])):
        k = _key(posixpath.basename(r["name"]))
        if k in said:
            said, named[p] = said.replace(k, " "), r
    if any(not m.group(0).lower().endswith(".zip") for m in B.FILE_RX.finditer(said)):
        return {}, False
    if named:
        return named, True
    if mode == "all":
        return chat, True
    words, got = _subject(text), {}
    for w in words:
        one = w[:-1] if w.endswith("s") and len(w) > 3 else w
        hit = {p: r for p, r in chat.items() if _ext(p) in _KINDS.get(one, "").split() or (len(one) > 2 and one in _key(p))}
        if not hit:
            if any(len(one) > 2 and one in _key(p) and p not in now["files"] for p in (theirs or {})):
                return {}, False                     # "the workbook and my notes": the notes are the person's own file
            got = {}
            break
        got.update(hit)
    if words and got:
        return got, True
    if now["files"] and told[-1] is now:
        return dict(now["files"]), not words
    if makes:
        return {}, False                             # what it asked for was not made: an older file is not it
    if words:
        return chat, False                           # names it goes by that no file has: rather one too many than one missing
    plain = B._plain(text).lower()
    need = next((n for w, n in _COUNT.items() if re.search(rf"\b{w}\b", plain)), 1 if re.search(r"\bzip (?:it|this)\b", plain) else 2)
    for k in range(len(told) - 1, -1, -1):           # "zip them" after two replies that made one file each: both
        got = _together(told[k:])
        if len(got) >= need or k == 0:
            return got, True
    return {}, False


def _entries(path) -> list | None:
    """What a zip holds: [(name, size, crc)], or None when it does not open or is not whole."""
    try:
        with zipfile.ZipFile(path) as z:
            rows = [i for i in z.infolist() if not i.is_dir()]
            if sum(i.file_size for i in rows) > 2_000_000_000 or z.testzip() is not None:
                return None
            if any(not i.flag_bits & 0x800 and not i.orig_filename.isascii() for i in rows):
                return None                          # names that arrive as noise on Windows
            return [(i.filename, i.file_size, i.CRC) for i in rows]
    except (OSError, ValueError, RuntimeError, NotImplementedError, zipfile.BadZipFile, zlib.error):
        return None


def _crc(p: Path) -> int:
    n = 0
    with open(p, "rb") as f:
        while data := f.read(1 << 20):
            n = zlib.crc32(data, n)
    return n


def _holds(path, items: list) -> int:
    """How many files a zip has when every one of the items is in it, byte for byte; else 0."""
    rows = _entries(path)
    if not rows:
        return 0
    have, need = [(s, c) for _, s, c in rows], []
    try:
        for src, _, _ in items:
            size = src.stat().st_size
            if size not in {s for s, _ in have}:
                return 0
            need.append((size, _crc(src)))
    except OSError:
        return 0
    for x in need:
        if x not in have:
            return 0
        have.remove(x)
    return len(rows)


def _named(text: str) -> str:
    """The name of the zip a reply or a message speaks of ("Both are in both.zip"), without its folder."""
    t = DL._LINK.sub(DL._link_name, DL._MD_ESCAPE.sub(r"\1", str(text or "").split("\u200b")[0]))
    t = re.sub(r"\*\*|[\u201c\u201d]", '"', t)
    for m in re.finditer(r"[`'\"]([^`'\"\n]+\.zip)[`'\"]|([^\s`'\"<>|*:()\[\]]+\.zip)(?!\w)", t, re.I):
        nm, longer = (m.group(1) or m.group(2)).strip(), []
        if m.group(2):
            words = t[:m.start(2)].rsplit("\n", 1)[-1].rstrip().split(" ")
            longer = [" ".join(words[-k:]) + " " + nm for k in range(1, min(8, len(words)) + 1) if words[-1]]
            nm = DL._named(nm, longer)
        return _stem(re.split(r"[\\/]", nm)[-1][:-4]) + ".zip"
    return ""


def _this_reply(session, turn: list, good: list) -> dict:
    root = Path(session.workdir)
    r = {"files": {}, "dropped": set(), "zips": [], "attached": []}
    _add(r["files"], good, turn, root)
    try:
        wrote = (session.cp.turn_written() if session.cp else None) or []     # what is no document (a site's css)
    except Exception:  # noqa: BLE001 - Undo's record is a help here, not a need
        wrote = []
    for rel in wrote:
        if _own(rel) and (root / rel).is_file():
            r["files"].setdefault(rel, _row(root / rel, rel, root))
    r["files"] = {p: x for p, x in r["files"].items() if not p.lower().endswith(".zip")}
    return r


def _is_new(session, p: Path) -> bool:
    """Did this turn put the file there? A zip that was there before belongs to the person, even if a step changed it."""
    mark = session.__dict__.get("_fs_mark")
    if mark is not None:
        return p.name not in mark if p.parent == Path(session.workdir) else True
    try:
        st = p.stat()
        return getattr(st, "st_birthtime", st.st_mtime) >= float(session.__dict__.get("_turn_t0") or 0) - 1
    except OSError:
        return False


def zip_for_reply(session, turn: list, good: list, missing: list, bad: list) -> dict | None:
    """The message asked for its files in one zip and the reply has no whole one: make it, whatever the model said. Adds
    its row to `good`, takes the claims it settles out of `missing` and `bad`. Returns the event's "bundle" or None."""
    text = "\n".join(str(e.get("text") or "") for e in turn if e.get("type") == "user")
    if not B.asks(text) or any(e.get("type") == "interrupted" for e in turn):
        return None
    root, said = Path(session.workdir), "\n".join(str(e.get("text") or "") for e in turn if e.get("type") == "assistant")
    with session.lock:
        evs = list(session.events)
    start = max((i for i, e in enumerate(evs) if e.get("type") == "user" and not e.get("steer")), default=0)
    rs = replies(evs[:start], root)
    files, sure = _pick(rs, _this_reply(session, turn, good), text, root, session.__dict__.get("_fs_mark"))
    items = _whole(files, root)
    if not items:
        return None
    if len(items) == 1 and not _ZIPPING.search(B._plain(text)):       # "send me everything" and there is one file: that file
        r = next(iter(files.values()))
        _show(good, r["src"], root, new=False)
        return None
    mine = [g for g in good if g.get("new") and str(g["path"]).lower().endswith(".zip")]
    older = [str(root / z) for r in rs for z in r["zips"]]
    for path in [*(g["abs"] for g in mine), *reversed(older)]:
        n = _holds(path, items) or (0 if sure or path in older else len(_entries(path) or []))
        if n:
            if path in older:
                _show(good, Path(path), root, new=False)
            return {"path": _rel(path, root), "count": n, "left_out": []}
    want = _named(said) or _named(text) or _stem(_title(session.id)) + ".zip"
    dst = root / want
    try:
        if os.path.lexists(dst) and not (_is_new(session, dst) and not dst.is_symlink()):
            dst = DL._unique(root, want)
        cp = session.cp
        if cp:
            with cp.own_write([str(dst)]):
                r = B.write_zip(dst, items)
        else:
            r = B.write_zip(dst, items)
    except DL.SaveError as e:
        return {"path": "", "count": 0, "left_out": [], "error": str(e)}
    half = {g["abs"] for g in mine}                                    # the model's own, not whole: not shown as the result
    good[:] = [g for g in good if g["abs"] not in half]
    _show(good, dst, root, new=True)
    missing[:] = [m for m in missing if not str(m).lower().endswith(".zip")]
    bad[:] = [b for b in bad if not str(b.get("path")).lower().endswith(".zip")]
    return {"path": _rel(dst, root), "count": r["count"], "left_out": r["left_out"]}


def for_event(session, turn: list, good: list, missing: list, bad: list) -> dict:
    """What a reply's "files" event says besides its files: the zip that was asked for, and which files a page uses."""
    from meshpool_harness.ui.workbench import swallowed
    out: dict = {}
    try:
        got = zip_for_reply(session, turn, good, missing, bad)
        if got:
            out["bundle"] = got
    except Exception as e:  # noqa: BLE001 - the reply's own files must still arrive
        swallowed(e, "ui.bundle_api.zip_for_reply")
    try:
        if any(str(g["path"]).lower().endswith(_PAGE) for g in good):
            got = uses(_this_reply(session, turn, good)["files"], session.workdir)
            if got:
                out["uses"] = got
    except Exception as e:  # noqa: BLE001
        swallowed(e, "ui.bundle_api.uses")
    return out


def _rel(p, root: Path) -> str:
    try:
        return Path(p).resolve().relative_to(root.resolve()).as_posix()
    except (ValueError, OSError):
        return str(p)


def _show(good: list, p: Path, root: Path, new: bool) -> None:
    rows, _ = DL.verified([str(p)], root)
    for r in rows:
        if not any(g["abs"] == r["abs"] for g in good):
            good.insert(0, dict(r, new=new))


NOTE = ("\n\n\u200b[meshpool] The app puts these files in one zip itself when your reply ends, and shows it as a card under "
        "the reply. Do not make a zip and run no zip command. If files the message asks for are not made yet, make them "
        "first. Then say in one short sentence that the zip is below, and give it no file name.")


def note(session, text: str) -> str:
    """For the model, on a message whose zip the app will make. "" for any other message."""
    try:
        said = str(text or "").split("\u200b")[0]
        if not B.asks(said):
            return ""
        with session.lock:
            evs = list(session.events)
        rs = replies(evs, session.workdir)
        if rs and str(evs[rs[-1]["at"][0]].get("text") or "").strip() == said.strip():
            rs = rs[:-1]                             # the message itself is on screen already
        nothing = {"files": {}, "dropped": set(), "zips": [], "attached": []}
        makes = _MAKES.search(re.sub(B._A_ZIP, " ", B._plain(said)))
        return NOTE if makes or _pick(rs, nothing, said, Path(session.workdir), DL.snapshot(session.workdir))[0] else ""
    except Exception:  # noqa: BLE001 - a note must never stop a message
        return ""
