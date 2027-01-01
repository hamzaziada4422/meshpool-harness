"""Several files as one result: "Download all" on a reply, a chat and a project, the check of each zip the model made,
and the one zip the app makes by itself: for a message that is a plain ask for everything, when the reply has none.

Which files belong to a chat is taken from its own record, never from the page: the files its replies made ("files" and
"checkpoint" events), and what a web page among them uses. bundle.py writes the zip. tests/test_bundle.py holds the
contract, tests/test_bundle_chat.py what goes in."""
from __future__ import annotations

import json
import os
import posixpath
import re
import threading
import zipfile
import zlib
from pathlib import Path

from meshpool_harness import bundle as B
from meshpool_harness.core import deliver as DL
from meshpool_harness.ui import bundle_held as BH
from meshpool_harness.ui import bundle_whose as BW
from meshpool_harness.ui.bundle_pages import PICTURE, _ext, own, page_files

_SAVING = threading.Lock()                           # one at a time: two saves never take the same name
# What lies beside a web page only for the page (its own files, never a document)
_WEB = PICTURE | {"css", "js", "mjs", "cjs", "json", "webmanifest", "woff", "woff2", "ttf", "otf", "eot", "html", "htm", "wasm",
                  "glb", "gltf", "vtt"}
_PAGE = (".html", ".htm")
_MAYBE = {"shared", "unsure"}                        # why a file may not be the chat's


# ------------------------------------------------------------------------------------------------ what a chat made
def _steps(evs: list):
    """The replies of a chat: (index of the message, its events)."""
    starts = [i for i, e in enumerate(evs) if e.get("type") == "user" and not e.get("steer")]
    for a, z in zip(starts, starts[1:] + [len(evs)]):
        yield a, evs[a:z]


def _row(src, name: str, root) -> dict:
    return {"src": Path(src), "name": name, "root": Path(root)}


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
            if own(rel):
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
    """[{ns: {number of a turn: its last event}, at: (first, last event), files: {path: row}, dropped, zips, wrote, attached, unsure}] for each reply of a chat,
    oldest first. A message has more than one turn when another was added to it as it ended. zips: the ones its cards were checked for. wrote: other files it wrote (hidden, an engine's own). unsure:
    {file: {with, both}} for the files it cannot be told to have made (bundle_whose.py)."""
    root, out = Path(root), []
    for a, part in _steps(evs):
        r = {"ns": {}, "at": (a, a + len(part)), "files": {}, "dropped": set(), "zips": [], "wrote": [],
             "attached": _attached(part[0].get("text"), root), "unsure": {}}
        shared = next((e["shared"] for e in part if e.get("type") == "files" and e.get("shared")), None)
        for i, e in enumerate(part, a):
            if e.get("type") == "files":
                _add(r["files"], e.get("files") or [], part, root)
                r["zips"] += [str(z["path"]) for z in (e.get("bundle") or {}).get("zips") or []]
                _not_ours(r, e.get("shared"))
            elif e.get("type") == "checkpoint":
                for t in e.get("turns") or []:
                    if int(t.get("n") or 0):
                        r["ns"][int(t["n"])] = i
                    for c in t.get("changed") or []:
                        rel = str(c.get("path") or "").replace("\\", "/")
                        if c.get("status") == "deleted":
                            r["dropped"].add(rel)
                            r["files"].pop(rel, None)
                        elif rel not in shared["ours"] if shared else c.get("ambiguous"):
                            _not_ours(r, {"unsure": [] if shared and rel in shared["theirs"] else [rel], "with": {} if shared else {rel: ["?"]}})
                        elif own(rel):
                            r["files"].setdefault(rel, _row(root / rel, rel, root))
                        else:
                            r["wrote"].append(_row(root / rel, rel, root))
                for rel in e.get("removed_files") or []:
                    r["files"].pop(str(rel), None)
        out.append(r)
    return out


def _not_ours(r: dict, shared: dict | None) -> None:
    """Take out of a reply what another chat wrote, or may have written."""
    for rel in [*(shared or {}).get("theirs", []), *(shared or {}).get("unsure", [])]:
        r["files"].pop(rel, None)
    for rel in (shared or {}).get("unsure", []):
        r["unsure"].setdefault(rel, {"with": (shared.get("with") or {}).get(rel) or [], "both": rel in (shared.get("both") or [])})


def _unsure(rs: list[dict], files: dict, root) -> list[dict]:
    """What is left out because it may not be this chat's, for the person to read."""
    return [{"name": rel, "why": "shared" if x["with"] else "unsure"} for rel, x in _maybe(rs).items()
            if rel not in files and own(rel) and (Path(root) / rel).is_file()]


def _maybe(rs: list[dict]) -> dict:
    return {rel: x for r in rs for rel, x in r["unsure"].items()}


def _together(rs: list[dict]) -> dict:
    """The files of several replies, without what a later one deleted."""
    files: dict = {}
    for r in rs:
        for rel in r["dropped"]:
            files.pop(rel, None)
        files.update(r["files"])
    return files


def _ours(rs: list[dict], root) -> list[tuple]:
    """(source, name) of every file the chat made or was given, and what its web pages use."""
    return [(s, n) for s, n, _ in _whole(_together(rs), root)] + [(x["src"], x["name"]) for r in rs for x in [*r["wrote"], *r["attached"]]]


def _unpacked(files: dict, ours: list) -> tuple[dict, list]:
    """(the files without the zips the chat made, what to say is left out). A zip of files that are there already goes
    without a word. One that holds something else is never packed again: it can hold what is not the chat's."""
    out, left = {}, []
    for p, r in files.items():
        if not p.lower().endswith(".zip"):
            out[p] = r
            continue
        c = BH.check(r["src"], [x for x in ours if x[0] != r["src"]])
        if c["other"] or {BH.base(n) for n in c["hidden"]} - {BH.base(n) for _, n in ours}:
            left.append({"name": r["name"], "why": "other"})
    return out, left


# ------------------------------------------------------------------------------------------------ what a web page uses
def _site(files: dict, root, page: str) -> list[str]:
    """A page as one thing: what it uses, and in a folder of its own the other web files the reply made there."""
    top = posixpath.dirname(page)
    beside = [p for p in files if top and p.startswith(top + "/") and _ext(p) in _WEB]
    return list(dict.fromkeys(page_files(root, page, files) + beside))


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
        names.update(dict.fromkeys(page_files(root, p, files)))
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


class _NoReply(Exception):
    pass


def _reply_of(b: dict, evs: list, rs: list[dict], root) -> list[dict]:
    """The reply a button is under. turn: the number of its turn, with what the message had made until that turn ended, as
    its cards show it. at and t: the place and the time of one of its events, for a reply without a number. The time
    decides: places move when a chat is closed and read back from disk."""
    if b.get("turn"):
        n = int(b["turn"])
        return [replies(evs[:r["ns"][n] + 1], root)[-1] for r in rs if n in r["ns"]]
    at = int(b["at"]) if b.get("at") is not None else -1
    if b.get("t") is not None:
        same = [i for i, e in enumerate(evs) if e.get("type") == "files" and abs(float(e.get("t") or 0) - float(b["t"])) < 1e-3]
        at = min(same, key=lambda i: abs(i - at), default=-1)
    if not any(r["at"][0] <= at < r["at"][1] for r in rs):
        return []
    end = next((i for i, e in enumerate(evs) if i > at and e.get("type") in ("user", "files")), len(evs))     # what was added after it
    return replies(evs[:end], root)[-1:]


def _chat_items(b: dict) -> tuple[list, str, list]:
    """(items for the zip, its name, what is left out)."""
    cid = str(b.get("chat") or "")
    evs, root = _chat_events(cid)
    rs = replies(evs, root)
    if b.get("turn") is not None or b.get("at") is not None:
        mine = _reply_of(b, evs, rs, root)
        if not mine:
            raise _NoReply
    else:
        mine = rs
    files = _together(mine)
    if b.get("unsure"):                              # the person read their names and pressed "Download with them"
        files.update({x["name"]: _row(Path(root) / x["name"], x["name"], root) for x in _unsure(mine, files, root)})
    maybe = _unsure(mine, files, root)
    files, left = _unpacked(files, _ours(rs, root))
    left += maybe
    folder, page = str(b.get("folder") or "").strip("/"), str(b.get("page") or "")
    if folder:
        items = [i for i in _whole({p: r for p, r in files.items() if p.startswith(folder + "/")}, root)]
        return _up(items, folder), posixpath.basename(folder), [x for x in left if x["name"].startswith(folder + "/")]
    if page:
        if page not in files or not page.lower().endswith(_PAGE):
            raise ValueError("That page is not one this reply made.")
        have = _site(files, root, page)
        top = posixpath.dirname(page)
        name = posixpath.basename(top) or (posixpath.splitext(page)[0] if not page.lower().startswith("index.") else _title(cid))
        items = [(r["src"], r["name"], r["root"]) for r in (files.get(p) or _row(Path(root) / p, p, root) for p in have)]
        return (_up(items, top) if top else items), name, []
    return _whole(files, root), _title(cid), left


def _project_items(pid: str, unsure: bool = False) -> tuple[list, str, list]:
    from meshpool_harness import project_store as PS
    from meshpool_harness.ui import agent_api as A
    try:
        meta = PS.get_meta(pid)
    except (KeyError, ValueError):
        raise _NoChat from None
    items, names, left, taken = [], {"reference files"}, [], set()
    rows = sorted((r for r in A.listing() if r.get("project_id") == pid), key=lambda r: r.get("created") or 0)
    chats = {r["id"] for r in rows}
    for row in rows:
        try:
            evs, root = _chat_events(row["id"])
        except _NoChat:
            continue
        rs = replies(evs, root)
        files, maybe = _together(rs), _maybe(rs)
        for x in _unsure(rs, files, root):
            # one of two chats of this project made it: whichever it was, it is the project's
            sure = maybe[x["name"]]["both"] and chats.issuperset(maybe[x["name"]]["with"])
            src = Path(root) / x["name"]
            if (sure or unsure) and str(src) not in taken:
                files[x["name"]] = _row(src, x["name"], root)
            else:
                left.append({**x, "src": str(src)})
        files, out = _unpacked(files, _ours(rs, root))
        got = _whole(files, root)
        taken |= {str(s) for s, _, _ in got}
        left += out
        if got:
            top = B._free(_stem(_title(row["id"]) or row.get("title")), names)
            items += [(s, top + "/" + n, r) for s, n, r in got]
    # a file that one of its chats made is in, whatever another chat could say of it; each name is read once
    left = list({x.get("src") or x["name"]: {"name": x["name"], "why": x["why"]} for x in left if x.get("src") not in taken}.values())
    for k in PS.knowledge_list(pid):
        p = PS.knowledge_path(pid, k["name"])
        items.append((p, "Reference files/" + k["name"], p.parent))
    return items, str(meta.get("name") or ""), left


def _save_zip(b: dict) -> dict:
    """A zip the model made, for its card: without what is hidden or holds a key, or with it (whole) when asked."""
    evs, root = _chat_events(str(b.get("chat") or ""))
    want = str(b["zip"])
    if want not in {z for r in replies(evs, root) for z in r["zips"]}:
        raise ValueError("That zip is not one this chat made.")
    src = Path(root) / want                          # a full path stays as it is
    if not src.is_file():
        raise ValueError("That zip is no longer there. Ask for it again.")
    if b.get("whole"):
        return {**DL.save_to_downloads(src), "left_out": []}
    d = DL.downloads_dir()
    d.mkdir(parents=True, exist_ok=True)
    dst = DL._unique(d, src.name)
    try:
        r = BH.without(src, dst)
    except (RuntimeError, NotImplementedError, zipfile.BadZipFile, zlib.error) as e:
        raise ValueError("meshpool cannot open this zip, so it could not leave anything out.") from e
    if not r["count"]:
        raise ValueError("Everything in this zip is hidden or can hold keys, so there was nothing else to save.")
    return {"path": str(dst), "name": dst.name, "size": dst.stat().st_size, **r}


def save(b: dict) -> tuple[int, dict]:
    left: list = []
    try:
        if b.get("zip"):
            with _SAVING:
                r = _save_zip(b)
            DL.register([{"abs": str(Path(r["path"]).resolve())}])
            return 200, {"ok": True, **r}
        items, name, left = _project_items(str(b["project"]), bool(b.get("unsure"))) if b.get("project") else _chat_items(b)
    except _NoChat:
        return 404, {"error": "That project is gone." if b.get("project") else "That chat is gone."}
    except _NoReply:                                 # undone in another window: the page offers the whole chat instead
        return 400, {"error": "This reply was undone or is too old to be found. You can download all files of this chat.", "gone": "reply"}
    except DL.SaveError as e:
        raise ValueError(str(e)) from e
    except OSError as e:
        raise ValueError(f"The zip could not be saved: {e.strerror or e}.") from e
    if not items:
        if any(x["why"] in _MAYBE for x in left):    # nothing is saved: the page names them and offers to take them in
            return 200, {"ok": False, "left_out": left}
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
    return 200, {"ok": True, **r, "left_out": r["left_out"] + left}


def handle(method: str, u, body: bytes = b""):
    if u.path == "/api/bundle/save" and method == "POST":
        b = json.loads(body.decode("utf-8")) if body else {}
        return save(b if isinstance(b, dict) else {})
    return 404, {"error": "not found"}


# ------------------------------------------------------------------------------------------------ the zip of a reply
_FILE = re.compile(r"[`'\"]([^`'\"\n]+\.\w{2,5})[`'\"]|([^\s`'\"<>|*:,;()\[\]]+\.\w{2,5})(?!\w|\.\w)", re.I)
_SPEAKS = re.compile(r"\bzip(?:ped)?\b|\.zip\b|\barchive\b|مضغوط|ضغط", re.I)
_DENIES = re.compile(r"\b(?:not|cannot|without|except|excluding|left|skipped|instead|no)\b|n't\b|(?<!\w)(?:لا|لم|لن|ليس|ليست|بدون|عدا|باستثناء)(?!\w)", re.I)


def _names(text: str) -> list[str]:
    """The file names in a sentence, each whole ("Annual memo.docx"), without their folders."""
    out = []
    for m in _FILE.finditer(text):
        nm = (m.group(1) or m.group(2)).strip()
        if m.group(2):
            words = text[:m.start(2)].rstrip().split(" ")
            nm = DL._named(nm, [" ".join(words[-k:]) + " " + nm for k in range(1, min(8, len(words)) + 1) if words[-1]])
        out.append(re.split(r"[\\/]", nm)[-1])
    return out


def _sentences(said: str) -> list[str]:
    """The sentences of a reply that speak of a zip, with the list that follows one."""
    t = DL._LINK.sub(DL._link_name, DL._MD_ESCAPE.sub(r"\1", re.sub(r"```.*?```", " ", said, flags=re.S)))
    t = re.sub(r"\*\*|[\u201c\u201d]", '"', DL._URL_RX.sub(" ", t))
    out, on = [], False
    for line in t.split("\n"):
        if on and re.match(r"\s*(?:[-*\u2022|]|\d+[.)])\s*\S", line):
            out[-1] += " , " + re.sub(r"^\s*(?:[-*\u2022|]|\d+[.)])\s*", "", line)
            continue
        got = [s for s in re.split(r"(?<=[.!?\u061f])\s+", line) if _SPEAKS.search(s)]
        on = bool(got) or (on and not line.strip())
        out += got
    return out


def _lacks(said: str, zips: list[dict], files: dict) -> None:
    """lacks: the files a sentence of the reply says are in a zip, and that its list of contents does not have."""
    mine = {BH.base(r["name"]) for r in files.values()}
    for s in _sentences(said):
        names = _names(s)
        told = {BH.base(n) for n in names if n.lower().endswith(".zip")}
        of = [z for z in zips if BH.base(z["path"]) in told] or zips
        if _DENIES.search(s) or any(z["state"] for z in of):
            continue
        have = {h for z in of for h in z["names"]}
        for n in names:
            b = BH.base(n)
            if b.endswith(".zip") or not (b in mine or b.rsplit(".", 1)[-1] in DL.DELIVERABLE):
                continue                             # "Node.js" is no file
            if not any(b == h or b.endswith(" " + h) or h.endswith(" " + b) for h in have) and n not in of[0]["lacks"]:
                of[0]["lacks"].append(n)


def _this_reply(session, turn: list, good: list, bad=(), beside=()) -> dict:
    root = Path(session.workdir)
    with session.lock:
        evs = list(session.events)
    r = {"files": {}, "dropped": set(), "zips": [], "wrote": [], "attached": _attached(_asked(turn), root), "unsure": {}}
    _add(r["files"], good, turn, root)
    try:
        wrote = (session.cp.turn_written() if session.cp else None) or []     # what is no document (a site's css)
    except Exception:  # noqa: BLE001 - Undo's record is a help here, not a need
        wrote = []
    zips = [_rel(DL._resolve(b["path"], root) or root, root) for b in bad if str(b.get("path")).lower().endswith(".zip")]
    r["shared"] = BW.sort_out(session, [*[g["path"] for g in good if g.get("inside") and g.get("new")], *wrote, *zips, *beside],
                              {p for x in replies(evs, root)[:-1] for p in x["files"]})
    r["theirs"] = set((r["shared"] or {}).get("theirs", []))
    r["not"] = {p for k in ("theirs", "unsure") for p in (r["shared"] or {}).get(k, [])}
    for rel in wrote:
        if own(rel) and (root / rel).is_file():
            r["files"].setdefault(rel, _row(root / rel, rel, root))
        elif rel not in r["not"]:
            r["wrote"].append(_row(root / rel, rel, root))
    _not_ours(r, r["shared"])
    return r


def _asked(turn: list) -> str:
    return "\n".join(str(e.get("text") or "") for e in turn if e.get("type") == "user")


def _reference(session) -> list[tuple]:
    """The files of the chat's project: the chat was given them."""
    from meshpool_harness import project_store as PS
    from meshpool_harness.ui import agent_api as A
    pid = A.read_meta(session.id).get("project_id")
    try:
        return [(PS.knowledge_path(pid, k["name"]), k["name"]) for k in PS.knowledge_list(pid)] if pid else []
    except (KeyError, ValueError, OSError):
        return []


def zip_for_reply(session, turn: list, now: dict, good: list, missing: list, bad: list) -> dict | None:
    """The "bundle" of a reply's event. Each zip the model made is checked and stays as it is: {zips: [{path, count, ...}]}
    (bundle_held.check). No zip and a plain ask for everything: the app makes it, and adds its row to `good`. No zip and
    another message that wants one: {none: how many files the chat has}, and the page says that there is none."""
    root, text = Path(session.workdir), _asked(turn)
    said = "\n".join(str(e.get("text") or "") for e in turn if e.get("type") == "assistant")
    with session.lock:
        evs = list(session.events)
    start = max((i for i, e in enumerate(evs) if e.get("type") == "user" and not e.get("steer")), default=0)
    rs = replies(evs[:start], root)
    for b in [b for b in bad if str(b.get("path")).lower().endswith(".zip")]:
        p = DL._resolve(b["path"], root)             # one that does not open has a card too, and the card says so
        row = {"path": _rel(p, root), "abs": str(p), "name": p.name, "size": 0, "inside": not Path(_rel(p, root)).is_absolute()}
        if row["path"] in now["theirs"]:             # another chat's, perhaps still being written
            bad.remove(b)
        elif p.is_file() and not any(g["abs"] == row["abs"] for g in good):
            DL.mark_new([row], session.__dict__.get("_fs_mark"), session.__dict__.get("_turn_t0"))
            if row["new"]:
                good.append({**row, "size": p.stat().st_size})
                bad.remove(b)
    mine = [g for g in good if g.get("new") and g["name"].lower().endswith(".zip") and g["path"] not in now["theirs"]]
    everything = B.plain_ask(text)
    if mine:
        ours, before = _ours([*rs, now], root) + _reference(session), session.__dict__.get("_fs_mark") or {}
        zips, unclear = [], {B.fold(p) for p in _maybe([*rs, now])}
        for g in mine:
            c = BH.check(g["abs"], [x for x in ours if str(x[0]) != g["abs"]], before)
            maybe = [n for n in c["other"] if B.fold(n) in unclear or BH.base(n) in unclear]
            c["other"] = [n for n in c["other"] if n not in maybe]
            zips.append({"path": g["path"], "maybe": maybe, "lacks": [], "names": {BH.base(r[0]) for r in BH.look(g["abs"])["rows"]}, **c})
        _lacks(said, zips, _together([*rs, now]))
        if everything and not any(z["state"] for z in zips):      # all of it was asked for: is all of it there
            have = {n for z in zips for n in z["names"]}
            zips[0]["lacks"] += [n for s, n, _ in _whole(_all(rs, now, root)[0], root)
                                 if BH.base(n) not in have and s.is_file() and n not in zips[0]["lacks"]][:50]
        return {"zips": [BH.for_card({k: v for k, v in z.items() if k != "names"}) for z in zips]}
    if any(e.get("type") == "interrupted" for e in turn):
        return None
    if everything:
        return _make(session, text, said, rs, now, good, missing)
    if B.wants_zip(text):
        missing[:] = [m for m in missing if not str(m).lower().endswith(".zip")]      # said once
        return {"none": len(_together([*rs, now])) or len(_unsure([*rs, now], {}, root))}
    return None


def _all(rs: list[dict], now: dict, root: Path) -> tuple[dict, list]:
    """Every file the chat made: not the script this reply wrote to pack them, nor its second copy of one of them."""
    old = _together(rs)
    kept = {p: r for p, r in old.items() if p not in now["dropped"]}
    marks = {(r["src"].stat().st_size, BH._crc(r["src"])) for r in kept.values() if r["src"].is_file()} if now["files"] else set()
    for p, r in now["files"].items():
        if p in kept or (_ext(p) not in ("py", "sh", "bat", "ps1")
                         and not (r["src"].is_file() and (r["src"].stat().st_size, BH._crc(r["src"])) in marks)):
            kept[p] = r
    return _unpacked(kept, _ours([*rs, now], root))


def _make(session, text: str, said: str, rs: list, now: dict, good: list, missing: list) -> dict | None:
    root = Path(session.workdir)
    files, left = _all(rs, now, root)
    left += _unsure([*rs, now], files, root)
    items = _whole(files, root)
    ours = [(s, n) for s, n, _ in items]
    if not items:
        unclear = len(_unsure([*rs, now], {}, root))
        return {"none": unclear} if unclear or B.wants_zip(text) else None
    if _one_file(items, text) and not left:                       # "send me everything" and there is one file: that file
        _show(good, items[0][0], root, new=False)
        return None
    for z in dict.fromkeys(z for r in reversed(rs) for z in r["zips"]):        # asked for twice: the same zip, once
        c = BH.check(root / z, ours)
        if c["count"] == len(items) and not (c["state"] or c["other"] or c["differs"]):
            _show(good, root / z, root, new=False)
            return {"zips": [{"path": z, **BH.for_card(c)}]}
    named = [n for t in (*_sentences(said), text) for n in _names(t) if n.lower().endswith(".zip")]
    try:
        dst = DL._unique(root, _stem(named[0][:-4] if named else _title(session.id)) + ".zip")
        BW.MADE[os.path.abspath(dst)] = session.id
        if session.cp:
            with session.cp.own_write([str(dst)]):
                r = B.write_zip(dst, items)
        else:
            r = B.write_zip(dst, items)
    except DL.SaveError as e:
        return {"error": str(e)}
    _show(good, dst, root, new=True)
    missing[:] = [m for m in missing if not str(m).lower().endswith(".zip")]
    if now["shared"]:
        now["shared"]["ours"].append(_rel(dst, root))
    return {"zips": [{"path": _rel(dst, root), **BH.for_card(BH.check(dst, ours))}], "left_out": r["left_out"] + left}


def _one_file(items: list, text: str) -> bool:
    return len(items) == 1 and not re.search(r"zip|archive|compress|ضغط|زيب|ارشيف", B.fold(text))


def for_event(session, turn: list, good: list, missing: list, bad: list, beside=()) -> dict:
    """What a reply's "files" event says besides its files: about its zip, and which files a page uses. beside: files that came into
    the folder meanwhile and have no card."""
    from meshpool_harness.ui.workbench import swallowed
    out: dict = {}
    try:
        now = _this_reply(session, turn, good, bad, beside)
        if any((now["shared"] or {}).values()):      # a reply without files has no "files" event
            out["shared"] = now["shared"]
    except Exception as e:  # noqa: BLE001 - the reply's own files must still arrive
        swallowed(e, "ui.bundle_api.for_event")
        return out
    try:
        got = zip_for_reply(session, turn, now, good, missing, bad)
        if got:
            out["bundle"] = got
    except Exception as e:  # noqa: BLE001 - the reply's own files must still arrive
        swallowed(e, "ui.bundle_api.zip_for_reply")
    try:
        if any(str(g["path"]).lower().endswith(_PAGE) for g in good):
            got = uses(now["files"], session.workdir)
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


NOTE = ("\n\n\u200b[meshpool] The app puts every file of this chat in one zip itself when your reply ends, and shows it as a "
        "card under the reply. Do not make a zip and run no zip command. Say in one short sentence that the zip is below, "
        "and give it no file name.")


def note(session, text: str) -> str:
    """For the model, on a message whose zip the app will make. "" for any other message."""
    try:
        if not B.plain_ask(text):
            return ""
        with session.lock:
            evs = list(session.events)
        rs, root = replies(evs, session.workdir), Path(session.workdir)
        items = _whole(_unpacked(_together(rs), _ours(rs, root))[0], root)
        return NOTE if items and not _one_file(items, text) else ""
    except Exception:  # noqa: BLE001 - a note must never stop a message
        return ""
