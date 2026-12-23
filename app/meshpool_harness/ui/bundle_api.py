"""Several files as one result: "Download all" on a reply, a chat and a project, and the zip a message asked for.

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
from meshpool_harness import bundle_clear as BC
from meshpool_harness.core import deliver as DL
from meshpool_harness.ui.bundle_pages import PICTURE, _ext, own, page_files

_SAVING = threading.Lock()                           # one at a time: two saves never take the same name
# What lies beside a web page only for the page (its own files, never a document)
_WEB = PICTURE | {"css", "js", "mjs", "cjs", "json", "webmanifest", "woff", "woff2", "ttf", "otf", "eot", "html", "htm", "wasm",
                  "glb", "gltf", "vtt"}
_PAGE = (".html", ".htm")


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
                        elif own(rel) and not c.get("ambiguous"):          # ambiguous: someone else wrote it meanwhile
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
_ZIPPING = re.compile(r"zip|archive|compress|bundle|pack|one (?:file|go)|ضغط|زيب|ارشيف|ملف واحد", re.I)
_ATTACHED = re.compile(r"\b(?:attached|attachments?|uploaded)\b|مرفق|ارفقت", re.I)
_DECK, _SHEET, _IMAGE = "pptx ppt odp", "xlsx xlsm xls ods csv", "png jpg jpeg gif webp svg"
_KINDS = {"deck": _DECK, "slide": _DECK, "presentation": _DECK, "powerpoint": _DECK, "excel": _SHEET, "spreadsheet": _SHEET,
          "workbook": _SHEET, "sheet": _SHEET, "tracker": _SHEET, "word": "docx doc odt rtf", "pdf": "pdf", "picture": _IMAGE,
          "image": _IMAGE, "photo": _IMAGE, "website": "html htm", "site": "html htm"}
_STOP = set("the a an my your our all both of these those them em it this and with plus two three four five six seven eight "
            "nine ten file files document documents doc docs everything version versions result results output outputs together "
            "up me us for please also too now lot thing things only just nothing else alone simply single thanks thank you "
            "new final finished latest last above created made generated ready complete whole entire ones "
            "make create give send get want need have download export save prepare build put place zip archive one i d".split())
_ONLY = re.compile(r"\b(?:only|just|nothing else|alone|no other)\b|(?<!\w)(?:فقط|بس|لا غير|وحد\w*)(?!\w)", re.I)
_COUNT = {"two": 2, "both": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}


def _key(s) -> str:
    return B._plain(str(s)).casefold()


def _phrases(part: str) -> list[list[str]]:
    """The words that say which files, one list for each thing named: "the sales memo and the deck"."""
    v = next((x for x in B._VERB.finditer(part) if B._object(part, x)), None)
    noun = B._INTO_ZIP.search(part) or B._INTO_NAMED.search(part)
    of = re.search(rf"{B._ZIPN} (?:of|with|containing|from) (.+)$", part, re.I)
    if v:
        said = part[v.end():]
    elif noun:
        said = re.split(r"\b(?:put|place|give|send|have|get|save|want|need)\b", part[:noun.start()], flags=re.I)[-1]
    else:
        said = of.group(1) if of else ""
    said = re.split(r"\b(?:so|for|in|into|as|then|that|to|and (?:send|e?mail|share|give|save|put))\b|:", said)[0]
    out = [[w for w in re.findall(r"\w+", x) if w not in _STOP and not w.isdigit()]
           for x in re.split(r"\b(?:and|with|plus)\b|[,&+]", said.lower())
           # "zip them tonight", "zip these real quick": no more than these
           if not re.match(r"\W*(?:up )?(?:them|'em|it|this)\b", x) and (not re.match(r"\W*(?:up )?(?:these|those|both)\b", x)
                                                                      or re.search(rf"\b{B._NOUN}\b", x))]
    return [x for x in out if x]


def _hits(word: str, pool: dict) -> set:
    """The files a word stands for: by their kind ("the deck") or by a word of their name."""
    one = word[:-1] if word.endswith("s") and len(word) > 3 else word
    kind = _KINDS.get(one, "").split()
    names = {p: _key(r["name"]) for p, r in pool.items()}
    whole = {p for p, n in names.items() if len(one) > 2 and re.search(rf"(?<![^\W_]){re.escape(one)}", n)}
    return {p for p in pool if _ext(p) in kind} | (whole or {p for p, n in names.items() if len(one) > 2 and one in n})


def _best(words: list[str], pool: dict) -> tuple[dict, list]:
    """(the files that fit a phrase best, its words that no file has)."""
    got = {w: _hits(w, pool) for w in words}
    score = {p: (sum(p in h for h in got.values()), max((i for i, w in enumerate(words) if p in got[w]), default=-1)) for p in pool}
    top = max((x for x in score.values() if x[0]), default=None)
    return {p: pool[p] for p, x in score.items() if x == top}, [w for w in words if not got[w]]


def _by_name(text: str, pool: dict) -> tuple[dict, bool]:
    """(the files a text names in full, does it name one that is not among them)."""
    said, named = _key(text), {}
    for p, r in sorted(pool.items(), key=lambda kv: -len(kv[1]["name"])):
        k = _key(posixpath.basename(r["name"]))
        if k in said:
            said, named[p] = said.replace(k, " "), r
    return named, any(not m.group(0).lower().endswith(".zip") for m in B.FILE_RX.finditer(said))


def _speaks_of(rs: list[dict], now: dict, text: str, root: Path) -> tuple[list, object]:
    """(the names of the files a message can speak of, whether one of them goes by a word)."""
    pool = {**_together([*rs, now]), **{str(r["src"]): r for x in rs for r in x["attached"]},
            **{str(r["src"]): r for r in _attached(text, root)}}
    words = {w for r in pool.values() for w in re.findall(r"[^\W_]+", _key(r["name"]))}
    return [posixpath.basename(r["name"]) for r in pool.values()], lambda w: w in words or bool(_hits(w, pool))


def _understood(q: dict, rs: list[dict], now: dict, text: str, root: Path) -> bool:
    return BC.clear(q, *_speaks_of(rs, now, text, root))


def _results(files: dict, text: str) -> dict:
    """What a reply made, without the script it wrote to make it, unless the person asked for one."""
    if re.search(r"\b(?:scripts?|code|program|python|bash|app|game|extension)\b|برنامج|كود|سكربت", text, re.I):
        return dict(files)
    return {p: r for p, r in files.items() if _ext(p) not in ("py", "sh", "bat", "ps1")} or dict(files)


def _number(part: str) -> int:
    """How many files the person counts: "both", "these three". 0 when they do not say."""
    t = B.FILE_RX.sub(" ", part.lower())
    m = re.search(r"\b(two|both|three|four|five|six|seven|eight|nine|ten|\d{1,3})\b", t)
    if m:
        return int(m.group(1)) if m.group(1).isdigit() else _COUNT[m.group(1)]
    return 2 if re.search(r"(?:الملفين|المستندين|الرسالتين|الاثنين|كليهما|هما(?!\w))", t) else 0


def _says_which(part: str, rs: list[dict]) -> bool:
    return bool(_phrases(part) or _by_name(part, _together(rs))[0])


def _pick(rs: list[dict], now: dict, text: str, root: Path, theirs=None) -> tuple[dict, bool]:
    """(the files the message means, is that certain). Certain only when every word of it is understood (bundle_clear.py).
    Files that are not certain are what this reply made: for a reply without a zip. Nothing: the model does it."""
    q = B.request(text)
    if not q or q["but"]:
        return {}, False
    if not _understood(q, rs, now, text, root):
        names, fits = _speaks_of(rs, now, text, root)
        one = not re.search(r"\b(?:them|'?em)\b|(?:هم|هما)(?!\w)", q["part"], re.I)
        fresh = _results(now["files"], text)
        return (fresh, False) if BC.fresh(q, names, fits) and len(fresh) >= (1 if one else 2) else ({}, False)
    now = {**now, "files": _results(now["files"], text)}
    files, sure = _meant(q, rs, now, text, root, theirs)
    many = _number(q["part"])
    # "zip both", "the two memos"; not "both the memo and the plan", "the memo and the two letters"
    if files and many and len(files) != many and (len(_phrases(q["part"])) == 1 or not _says_which(q["part"], [*rs, now])):
        return {}, False                             # "zip both", and there are three
    add = re.match(r"\W*(?:(?:and|then|also|please)\W+)*(?:add|include)\b(.*)", q["next"], re.I | re.S)
    if files and add:                                # "zip the memo and add the letter", "... and add a note about it"
        old = _together(rs)
        named = _by_name(add.group(1), old)[0]
        for words in ([] if named else _phrases("zip " + add.group(1))):
            got, left = _best(words, old)
            named.update({} if left else got)
        files = {**files, **named, **now["files"]}
    return files, sure


def _meant(q: dict, rs: list[dict], now: dict, text: str, root: Path, theirs) -> tuple[dict, bool]:
    before, new, part = [r for r in rs if r["files"]], now["files"], q["part"]
    head, makes, only = q["head"], BC.job_of(q["head"]), bool(_ONLY.search(part))
    sent = _attached(text, root)
    if sent or _ATTACHED.search(head + " " + part):
        sent = sent or next((r["attached"] for r in reversed(rs) if r["attached"]), [])
        got = {str(r["src"]): r for r in sent}
        for words in _phrases(part):
            some, left = _best([w for w in words if not _ATTACHED.fullmatch(w)] or ["-"], got)
            if some and not left:
                return some, True
            if only:
                return {}, False
        return ({**got, **new} if makes else got), True
    if not before and not makes and re.match(rf"\W*(?:{B.MAKE_NEW}|{B.MAKE_FROM})\b", re.sub(r"^\W*(?:(?:and|then|also)\W+)+", "", q["next"]), re.I) \
            and not re.match(r"\W*(?:and\W+)?(?:add|include)\b", q["next"], re.I):
        return {}, False                             # "zip these, then write a summary", and there is nothing yet
    # a message that only asks for the zip means what was there before it, not the helper script the model wrote for it
    told = [*before, now] if makes or not before else before
    chat = _together(told)
    known = {**{str(r["src"]): r for x in rs for r in x["attached"]}, **chat}
    named, strange = _by_name(part, known)
    if strange or named:
        return ({}, False) if strange else (named, True)
    first, strange = _by_name(head, known)           # "write a.md and b.md and zip them": is each of them there
    if strange:
        return {}, False
    if q["mode"] == "all":
        return chat, True
    phrases = _phrases(part)
    if phrases:
        return _named_things(phrases, chat, new if makes else {}, theirs or {}, set(new))
    if only and re.search("[\u0600-\u06ff]", part) and not re.search(r"هذ\w+|الملفات|المستندات|تلك", part):
        return {}, False
    plain = part.lower()
    need = next((n for w, n in _COUNT.items() if re.search(rf"\b{w}\b", plain)),
                1 if re.search(r"\b(?:zip|put|have|get|give|send)(?: up| me| us)? (?:it|this)\b", plain) else 2)
    if first and len({**first, **(new if makes else {})}) >= need:
        return {**first, **(new if makes else {})}, True
    if makes:
        these = re.search(r"\b(?:these|those|both|files|documents)\b|هذ\w+|الملفات|تلك", plain)
        if not new:
            if not (before and these):
                return {}, False                     # what it asked for was not made: an older file is not it
            told = before                            # "write a short email to Sara and zip these"
        elif len(new) >= need or not before or not re.search(r"\b(?:them|'em|these|those|both|files|documents|all)\b|[\u0600-\u06ff]", plain):
            # "I need two invoices and zip these": the new ones, or the ones on screen? A zip the model made decides it
            return dict(new), not (before and re.search(r"\b(?:these|those)\b|هذ\w+|تلك", plain))
        else:                                        # one new file and "them": which older one is the other
            old, more = _together(before), {}
            for w in dict.fromkeys(re.findall(r"\w{3,}", head.lower())):
                more.update({} if w in _STOP or BC._NEW.fullmatch(w) or BC._FROM.fullmatch(w) else {p: old[p] for p in _hits(w, old)})
            if len({**more, **new}) >= need:
                return {**more, **new}, True
            if not these and makes == "new":
                return {}, False
    for k in range(len(told) - 1, -1, -1):           # "zip them" after two replies that made one file each: both
        got = _together(told[k:])
        if len(got) >= need or k == 0:
            return got, True
    return {}, False


def _named_things(phrases: list, chat: dict, new: dict, theirs: dict, made: set) -> tuple[dict, bool]:
    """"the deck and the memo": the files that go by these words. One that cannot be told is never guessed at: the person
    may send the zip on, and a file they did not ask for would go with it."""
    got, lost = {}, []
    for words in phrases:
        hit, left = _best(words, new) if new else ({}, words)
        if not hit or left:
            hit, left = _best(words, chat)
        # "the workbook and my notes": the notes are the person's own file
        own_file = any(p not in chat and p not in made and _hits(w, {p: {"name": p}}) for w in left for p in theirs if len(w) > 2)
        if own_file:
            return {}, False
        if not hit:
            lost.append(words)
        if left and len(hit) > 1:
            return {}, False
        got.update(hit)
    if not lost:
        return got, True
    if not got and new:
        return dict(new), False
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


def _holds(path, items: list, others=()) -> int:
    """How many files a zip has when every one of the items is in it, byte for byte, and none of the others; else 0."""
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
        for src in others:
            if src.is_file() and src.stat().st_size in {s for s, _ in have} and (x := (src.stat().st_size, _crc(src))) in have and x not in need:
                return 0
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
        if own(rel) and (root / rel).is_file():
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
    q = B.request(text)
    if not q or any(e.get("type") == "interrupted" for e in turn):
        return None
    root, said = Path(session.workdir), "\n".join(str(e.get("text") or "") for e in turn if e.get("type") == "assistant")
    with session.lock:
        evs = list(session.events)
    start = max((i for i, e in enumerate(evs) if e.get("type") == "user" and not e.get("steer")), default=0)
    rs = replies(evs[:start], root)
    files, sure = _pick(rs, _this_reply(session, turn, good), text, root, session.__dict__.get("_fs_mark"))
    items = _whole(files, root)
    mine = [g for g in good if g.get("new") and str(g["path"]).lower().endswith(".zip")]
    if not sure:                                     # not every word was understood: a zip the model made is what it is
        n, z = next(((n, g) for g in mine if (n := len(_entries(g["abs"]) or []))), (0, None))
        if z:
            return {"path": z["path"], "count": n, "left_out": []}
    if not items:
        return _no_zip(q, said, good, missing)
    if len(items) == 1 and not _ZIPPING.search(B._plain(text)):       # "send me everything" and there is one file: that file
        r = next(iter(files.values()))
        _show(good, r["src"], root, new=False)
        return None
    # "just the memo": a zip with the salary notes beside it is not what was asked for
    everyone = [*rs, _this_reply(session, turn, good)]
    others = [r["src"] for p, r in _together(everyone).items() if p not in files] if sure and _says_which(q["part"], everyone) else []
    older = [str(root / z) for r in rs for z in r["zips"]]
    for path in [*(g["abs"] for g in mine), *reversed(older)]:
        n = _holds(path, items, others)
        if n:
            if path in older:
                _show(good, Path(path), root, new=False)
            return {"path": _rel(path, root), "count": n, "left_out": []}
    alone = Path(items[0][1]).stem if len(items) == 1 else ""         # one file: its own name, not the chat's
    title = _stem(_title(session.id))
    if any(_key(Path(r["name"]).stem) == _key(title) for p, r in _together(everyone).items() if p not in files):
        title = "Files"                                                # a chat named after a file that is not in this zip
    want = _named(said) or _named(text) or _stem(alone or title) + ".zip"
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


_SPEAKS = re.compile(r"\bzip(?:ped)?\b|\.zip\b|\barchive\b|مضغوط|ضغط", re.I)
_DENIES = re.compile(r"\b(?:not|cannot|unable|no|never|which|if|once|when)\b|n't\b|(?<!\w)(?:لا|لم|لن|ليس|غير|لست)(?!\w)", re.I)
_CLAIMS = re.compile(r"\b(?:here(?:'s| is| are)?|below|attached|ready|done|i(?:'ve| have)?(?: just| also| now)? (?:zipped|made|put|packed|created|saved|"
                     r"added|bundled|built)|(?:is|are)(?: now| all| both)? in|saved|zipped|you can download)\b|"
                     r"بالاسفل|ادناه|مرفق|جاهز|تجد|(?<!\w)(?:هذا|هنا|وضعت|ضغطت|انشات|حفظت|اضفت|في ملف|في الملف)(?!\w)", re.I)


def _no_zip(q: dict, said: str, good: list, missing: list) -> dict | None:
    """The app cannot tell which files are meant and the model made no zip. When the reply says that there is one, the
    person is told that there is none, and what to do."""
    if any(str(x).lower().endswith(".zip") for x in [*missing, *(g["path"] for g in good if g.get("new"))]):
        return None
    claims = [(c, m) for c in B._clauses(B._plain(said)) if _SPEAKS.search(c) and (m := _CLAIMS.search(c))]
    if not any(not _DENIES.search(c[:m.end() + 4]) for c, m in claims):
        return None
    made = any(g.get("new") for g in good)
    return {"path": "", "count": 0, "left_out": [], "why": "not_made" if BC.job_of(q["head"]) and not made and not BC.holds_back(q["head"]) else "unclear"}


NOTE = ("\n\n\u200b[meshpool] The app puts these files in one zip itself when your reply ends, and shows it as a card under "
        "the reply. Do not make a zip and run no zip command. Then say in one short sentence that the zip is below, and "
        "give it no file name.")
NOTE_MAKE = ("\n\n\u200b[meshpool] First make the files this message asks for, and save them. The app then puts them in one "
             "zip itself when your reply ends, and shows it as a card under the reply. Do not make a zip and run no zip "
             "command. If you could not make the files, say so and do not speak of a zip. Else say in one short sentence "
             "that the zip is below, and give it no file name.")


def note(session, text: str) -> str:
    """For the model, on a message whose zip the app will make. "" for any other message, and when the app cannot tell which
    files are meant: then the model makes the zip."""
    try:
        said = str(text or "").split("\u200b")[0]
        q = B.request(said)
        if not q or q["but"]:
            return ""
        with session.lock:
            evs = list(session.events)
        rs = replies(evs, session.workdir)
        if rs and str(evs[rs[-1]["at"][0]].get("text") or "").strip() == said.strip():
            rs = rs[:-1]                             # the message itself is on screen already
        nothing = {"files": {}, "dropped": set(), "zips": [], "attached": []}
        root = Path(session.workdir)
        if not _understood(q, rs, nothing, said, root):
            return ""
        files, sure = _pick(rs, nothing, said, root, DL.snapshot(root))
        return NOTE if files and sure else NOTE_MAKE if BC.job_of(q["head"]) else ""
    except Exception:  # noqa: BLE001 - a note must never stop a message
        return ""
