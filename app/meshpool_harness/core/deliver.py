"""File delivery: what a turn really produced, and whether the reply may say so.

Three rules, all checked on the disk and never on what the model said:
  1. A file counts only if it exists, is not empty and (for Office and PDF files) opens as the right kind of file.
  2. A reply may name a file as made, saved or attached only if it passed rule 1 (claims_missing).
  3. A file that passed rule 1 always reaches the chat as a card (files_event), inside the project folder or not.
Pure functions (no model, no network). Never raise."""
from __future__ import annotations

import os
import re
import shutil
import sys
import threading
import zipfile
import zlib
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote

DELIVERABLE = ("docx", "xlsx", "xlsm", "pptx", "pdf", "csv", "tsv", "md", "png", "jpg", "jpeg", "gif", "webp", "svg",
               "html", "htm", "txt", "json", "zip", "docm", "odt", "ods", "odp", "mp3", "wav", "mp4", "mov", "rtf", "epub")
# Kinds that get a card only when the reply names the file: a calendar invite, a script, a template. Made and never shown
# before (B2): the person was told "invite.ics is ready" and had nothing to click.
NAMED_ONLY = ("ics", "vcf", "eml", "srt", "vtt", "ipynb", "py", "js", "ts", "tsx", "jsx", "css", "sh", "ps1", "bat", "sql", "r", "tex", "bib",
              "xml", "yaml", "yml", "toml", "ini", "stl", "obj", "dxf", "step", "potx", "dotx", "xltx", "pptm", "xlsb", "parquet", "m4a", "ogg",
              "webm", "bmp", "tif", "tiff", "gz", "tgz", "tar", "7z", "vba", "bas", "geojson", "kml")
_NEVER_A_HELPER = ("ics", "vcf", "eml", "srt", "vtt", "ipynb", "tex", "stl", "dxf", "step", "potx", "dotx", "xltx", "pptm", "xlsb", "m4a", "webm")
_NO_EXT = ("dockerfile", "makefile", "license", "readme")
_EXT = "|".join(DELIVERABLE)
_ZIPPED = {".docx", ".xlsx", ".xlsm", ".pptx", ".docm", ".odt", ".ods", ".odp", ".zip", ".epub"}
_SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".mypy_cache", ".pytest_cache", ".next"}

# "Saved to /x/y.xlsx", "Wrote y.pdf", "Created: y.docx", "saved the deck as y.pptx", "output: y.csv"
OUT_RX = re.compile(
    r"(?:\b(?:[Ss]aved|[Ww]rote|[Cc]reated|[Ee]xported|[Gg]enerated|[Bb]uilt|[Ww]ritten|[Oo]utput|[Ff]ile)\b"
    r"(?:\s+(?:the\s+)?[\w -]{0,30}?)?(?:\s+(?:to|as|at|in|into)\b)?\s*[:=]?\s*)"
    r"[\"'`]?((?:[A-Za-z]:)?(?:~|/)?[^\n\"'`<>():|*?]{1,400}?\.(?:" + _EXT + r"))(?![\w]|\.\w)", re.I)
# A run of blanks lets OUT_RX start in a very large number of ways: a step that printed 551 spaces beside the word "file"
# kept a finished chat on "Working" for good, with Stop doing nothing (test user Nora, 24 December 2026).
# a part of an Office file unpacked to work on it: never a file of the person's (24 December 2026: "Microsoft_Excel_Sheet2.xlsx"
# had a card with "Open in Excel" beside the deck whose third slide had been made lighter)
OFFICE_PART_RX = re.compile(r"(?:^|/)(?:ppt|word|xl)/embeddings/|(?:^|/)Microsoft_(?:Excel|Word|PowerPoint)_\w+\.\w+$", re.I)


def only_scratch(path: str, turn: list, named: str) -> bool:
    """Whether a file that is not there was only ever a scratch copy: the turn's steps name it inside tmp/, and neither
    the reply nor the message names it. ("ls tmp" prints "orig.pdf" with no folder: the page said it could not find it.)"""
    name = re.split(r"[/\\]", str(path))[-1]
    if not name or name.lower() in named:
        return False
    rx = re.compile(r"(?:^|[\s'\"=(/\\])te?mp[/\\](?:[^\s'\"]*[/\\])?" + re.escape(name), re.I)
    return any(e.get("type") == "tool_start" and rx.search(str(e.get("summary") or "")) for e in turn)


_BLANKS = re.compile(r"\s{4,}")
# exec_command's own heading over what a command printed: with the line below it, it read as "Output: <file>", and the first file of
# a folder that was only listed got a card
_HEADING = re.compile(r"^Output:[ \t\r]*$", re.M)


def _written(text) -> list:
    """OUT_RX's matches in a step's output, in time that grows with its length only."""
    text = _HEADING.sub("|", str(text))                       # "|": OUT_RX goes over no such sign
    return list(OUT_RX.finditer(_BLANKS.sub(lambda m: "\n" if "\n" in m.group() else "  ", text)))


# A reply says it made the file: a creation word and a file name in the same sentence.
_CLAIM_WORD = re.compile(r"\b(?:creat|sav|wrote|writ|made|mak|built|build|generat|export|produc|attach|ready|done|"
                         r"finish|here(?:'s| is)|is at|are at|you can (?:find|open|download)|download|saved)", re.I)
# An offer, a plan or a question is not a claim ("I can create report.xlsx", "Want me to save it as a.pdf?")
_NOT_A_CLAIM = re.compile(r"\b(?:will|would|can|could|shall|should|might|may|let me|want me|if you|going to|need to|"
                          r"needs? to|to (?:create|save|make|build|generate|export)|before|once|when|unless|"
                          r"instead of|please)\b|I'll|I\u2019ll|\?", re.I)
# "I made no changes to brief.docx", "I did not create a separate model.xlsx": the word that would claim a file is itself
# denied. Only that word is taken out, so "I did not touch the model, I saved memo.docx" is still a claim.
_DENIED = re.compile(r"(?:\b(?:not|never|no|without)|n't)(?! (?:only|just)\b)(?: (?!(?:and|but|so|I|we)\b)[\w-]+){0,3}? " + _CLAIM_WORD.pattern[2:] + r"\w*|"
                     + _CLAIM_WORD.pattern + r"\w* (?:no|nothing)\b", re.I)
_NAME_RX = re.compile(r"(?<![\w/:.@-])(?:[`'\"]([^`'\"\n]+?\.(?:" + _EXT + r"))[`'\"]|"
                      r"((?:~|[A-Za-z]:)?/?(?:[\w.()&+,'-]+[/\\])*[\w][\w.()&+,'-]*?\.(?:" + _EXT + r")))(?![\w]|\.\w)", re.I)
_URL_RX = re.compile(r"https?://\S+")


_MAIN = ("word/document.xml", "xl/workbook.xml", "ppt/presentation.xml", "content.xml")
_PAGE = re.compile(r"(?:xl/worksheets/sheet|ppt/slides/slide)\d+\.xml")
_READ_AT_MOST = 24_000_000                 # letters of XML: about a quarter of a second. What is bigger is not read, and not called damaged
# expat's codes for XML no program reads: nothing in it, a wrong or torn tag, a tag closed by another, an attribute twice, text
# behind the end, an unknown &name;. Anything else (an encoding expat does not know) says nothing about the file.
_NOT_XML = {2, 3, 4, 5, 7, 8, 9, 11}


@lru_cache(maxsize=256)
def _damaged(path: str, size: int, mtime: int) -> bool:
    """Whether the main part of an Office file, or a sheet or slide, is not XML or cannot be unpacked: Office and LibreOffice refuse
    such a file, and it was handed over as fine because it is a zip. size and mtime: the file as it is now, for the cache."""
    from xml.parsers import expat
    try:
        with zipfile.ZipFile(path) as z:
            parts = {i.filename: i for i in z.infolist()}
            if "META-INF/manifest.xml" in parts and b"encryption-data" in z.read("META-INF/manifest.xml")[:2_000_000]:
                return False                                     # an OpenDocument file with a password: its parts are no XML now
            left = _READ_AT_MOST
            for i in [parts[m] for m in _MAIN if m in parts] + [i for k, i in parts.items() if _PAGE.fullmatch(k)]:
                if i.file_size > left or i.flag_bits & 1:
                    continue
                left -= i.file_size
                with z.open(i) as f:
                    expat.ParserCreate().ParseFile(f)
    except expat.ExpatError as e:
        return e.code in _NOT_XML
    except (zipfile.BadZipFile, zlib.error, EOFError):
        return True
    except Exception as e:  # noqa: BLE001 - what we cannot look into is not called damaged
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "deliver.damaged")
    return False


def check_file(path) -> dict:
    """{ok, size, why}: exists, non-empty, and a real container for its type. why is a plain sentence when not ok, or when it
    could not be looked into: a file with a password is a good file."""
    p = Path(path)
    try:
        if not p.exists():
            return {"ok": False, "size": 0, "why": "it does not exist"}
        if not p.is_file():
            return {"ok": False, "size": 0, "why": "it is not a file"}
        n = p.stat().st_size
        if n == 0:
            return {"ok": False, "size": 0, "why": "it is empty"}
        ext = p.suffix.lower()
        if ext in _ZIPPED:
            if not zipfile.is_zipfile(p):
                from meshpool_harness.docread import ole_kind
                if ole_kind(p) == "encrypted":
                    return {"ok": True, "size": n, "why": "it has a password, so it could not be checked"}
                return {"ok": False, "size": n, "why": "it is not a valid Office file"}
            if ext not in (".zip", ".epub") and _damaged(str(p), n, p.stat().st_mtime_ns):
                return {"ok": False, "size": n, "why": "a part of it is damaged, so it does not open"}
        elif ext == ".pdf":
            with open(p, "rb") as f:
                if not f.read(1024).lstrip().startswith(b"%PDF"):
                    return {"ok": False, "size": n, "why": "it is not a valid PDF"}
        return {"ok": True, "size": n, "why": ""}
    except OSError as e:
        return {"ok": False, "size": 0, "why": e.strerror or "it cannot be read"}


def _resolve(raw: str, root: Path) -> Path | None:
    s = str(raw or "").strip().strip("\"'`")
    if not s:
        return None
    try:
        q = Path(os.path.expanduser(s))
        return q if q.is_absolute() else (root / q)
    except (OSError, ValueError):
        return None


_LEAD = re.compile(r"(?:^|\s)(?:to|as|at|in|into)\s+|:\s+", re.I)


def _best(raw: str, root: Path) -> str:
    """OUT_RX can start early ("deck to /tmp/a.pptx"): the longest tail that is a file on disk, else the shortest."""
    cands = [raw] + [raw[m.end():] for m in _LEAD.finditer(raw)]
    for c in cands:
        p = _resolve(c, root)
        try:
            if p is not None and p.is_file():
                return c
        except OSError:
            pass
    return cands[-1]


def _prose(cand: str) -> bool:
    """A sentence that happens to end in a file name ("file, in their words, with no qa.json"), not a path: a comma
    and more than three words, with no folder in it."""
    c = cand.strip()
    return "," in c and "/" not in c and "\\" not in c and len(c.split()) > 3


def _step_of(end: dict, evs) -> tuple[int, dict]:
    """(where it stands, the start of the step) of a step's end: by its id, else the last start before it."""
    at = next((i for i, e in enumerate(evs) if e is end), len(evs))
    starts = [(i, e) for i, e in enumerate(evs[:at]) if e.get("type") == "tool_start"]
    return next((x for x in reversed(starts) if end.get("id") and x[1].get("id") == end["id"]), starts[-1] if starts else (at, {}))


def _only_looked(end: dict, evs) -> bool:
    """A step of view_output: "Pictures saved: Form-p01.png" are the pages it drew for the model to look at, in a folder for
    temporary files. They counted as files of the reply: "Download all" stood under one file, and its zip held them."""
    return str(end.get("name") or _step_of(end, evs)[1].get("name") or "").endswith("view_output")


def paths_in_events(evs, root) -> list[str]:
    """Paths a turn's tool events say they wrote (write_file/edit starts, "Saved X" outputs), as given. Order kept."""
    out: list[str] = []
    for e in evs:
        t = e.get("type")
        if t == "tool_start" and e.get("name") in ("write_file", "edit", "write", "append_file"):
            s = str(e.get("summary") or "").strip()
            if s:
                out.append(s)
        elif t == "tool_end" and e.get("ok") and e.get("output") and not _only_looked(e, evs):
            out += [_best(m.group(1).strip(), Path(root)) for m in _written(e["output"])
                    if not _prose(m.group(1))]
    return list(dict.fromkeys(out))


_WROTE = re.compile(r"\b(?:saved|wrote|created|exported|generated|built|written)\b", re.I)


def _written_names(evs) -> dict[str, int]:
    """{name: the step that wrote it last} of the files a step said it wrote ("Saved x.docx", write_file), not of those it only
    named ("File: x.docx", "Output: x.docx", which a script prints about a file it read)."""
    out = {}
    for i, e in enumerate(evs):
        if e.get("type") == "tool_start" and e.get("name") in ("write_file", "edit", "write", "append_file"):
            out[_base(e.get("summary") or "")] = i
        elif e.get("type") == "tool_end" and e.get("ok") and e.get("output") and not _only_looked(e, evs):
            for m in _written(e["output"]):
                name = _base(m.group(1)).split(" ")[-1]
                if _WROTE.search(m.group(0)[:len(m.group(0)) - len(name)]):
                    out[_base(m.group(1))] = out[name] = _step_of(e, evs)[0]
    return out


def wrote_loose(evs) -> set[str]:
    """_written_names, as given_names spells them: a step wrote a file of the attachment's name, so it is the step's."""
    return {_loose(n) for n in _written_names(evs)}


# The lock and temp files Office and LibreOffice keep next to an open file ("~$deck.pptx", ".~lock.deck.pptx#"): never
# a deliverable. The owner, 15 Dec 2026: "I could not find a usable file for: ~$meshpool-deck.pptx (it is not a valid
# Office file)" while the deck was open in PowerPoint.
_TEMP_RX = re.compile(r"^(?:~\$|\.~lock\.|~WRL\d|\._)|\.tmp$|#$", re.I)


def _office_temp(name: str) -> bool:
    return bool(_TEMP_RX.search(Path(str(name).replace("\\", "/")).name))


def verified(raw_paths, root, since: float = 0.0, also=()) -> tuple[list[dict], list[dict]]:
    """Split paths into (good, bad). good rows: {path (relative to root when inside it), abs, name, size, inside}.
    bad rows: {path, why}. `since`: a file older than this and not written by this turn is still listed (a tool may
    have saved an unchanged copy), so only existence and shape are judged."""
    root = Path(root)
    good, bad, seen, also = [], [], set(), set(also)          # also: files of any kind the reply names (also_named)
    for raw in [*raw_paths, *also]:
        p = _resolve(raw, root)
        if p is None or raw not in also and (not p.suffix or p.suffix.lower().lstrip(".") not in DELIVERABLE):
            continue
        try:
            rp = p.resolve()
        except OSError:
            rp = p
        if rp in seen:
            continue
        seen.add(rp)
        if any(part in _SKIP_DIRS or (part.startswith(".") and part not in (".", "..")) for part in rp.parts[-4:-1]):
            continue
        if _office_temp(rp.name):
            continue
        r = check_file(rp)
        if not r["ok"]:
            if not rp.exists() and not str(raw).strip():
                continue
            bad.append({"path": str(raw), "why": r["why"]})
            continue
        try:
            rel = rp.relative_to(root.resolve()).as_posix()
            inside = True
        except ValueError:
            rel, inside = str(rp), False
        good.append({"path": rel, "abs": str(rp), "name": rp.name, "size": r["size"], "inside": inside,
                     **({"named": True} if raw in also else {})})
    return good, bad


# "show me the deck as is", "where is it?": the person wants the file, whatever the reply shows of it
_WANTS_FILE = re.compile(r"\b(?:show|send|give|open|see|share|where|find|get|attach|download|preview|deliver)\b", re.I)
_PICTURE = re.compile(r"!\[[^\]]*\]\(")
_OFFICE_NAME = re.compile(r"[^\s/\\<>|\"'`*\[\](){}:;,][^\n/\\<>|\"'`*\[\](){}:;,]*?\.(?:pptx|docx|xlsx|xlsm|pdf)\b", re.I)


def shown(evs, reply: str, root, asked: str = "") -> list[str]:
    """Office files the reply is about that no step wrote: named in it, and either its pages are shown as pictures or
    the person asked for the file. The owner asked to see the deck, got five pictures of a deck found in another
    chat's folder, and no file (0.0.52). Looked for in the chat's folder, then under the paths this turn's steps
    named, then in the other chats' own folders. Never raises."""
    try:
        if not (_PICTURE.search(reply or "") or _WANTS_FILE.search(asked or "")):
            return []
        names: list[str] = []
        for m in _OFFICE_NAME.finditer(reply or ""):
            words = m.group(0).split(" ")                   # "The deck is Q3 review.pptx": the longest tail on disk
            names.append("\n".join(" ".join(words[i:]) for i in range(len(words))))
        root, out = Path(root), []
        said = "\n".join(_strings(e) for e in evs if e.get("type") in ("tool_start", "tool_end")) if names else ""
        for tails in dict.fromkeys(names):
            for nm in tails.split("\n"):
                got = _where(nm, root, said)
                if got:
                    out.append(got)
                    break
        return list(dict.fromkeys(out))[:5]
    except Exception:  # noqa: BLE001 - a check must never break a turn
        return []


def _strings(v) -> str:
    if isinstance(v, dict):
        return "\n".join(_strings(x) for x in v.values())
    if isinstance(v, (list, tuple)):
        return "\n".join(_strings(x) for x in v)
    return v if isinstance(v, str) else ""


def _at_a_path(name: str, said: str) -> str:
    """The full path of a file on disk with this name, as `said` gives it."""
    for m in re.finditer(r"(?:~|[A-Za-z]:)?[/\\][^\n\"'`<>|]*?[/\\]" + re.escape(name), said):
        p = Path(os.path.expanduser(m.group(0).replace("\\ ", " ")))
        if p.is_file():
            return str(p)
    return ""


def _where(name: str, root: Path, said: str) -> str:
    if (root / name).is_file():
        return name
    if at := _at_a_path(name, said):
        return at
    from meshpool_harness import project_store as PS
    if PS.is_scratch(str(root)):
        found = [p for p in PS.chats_root().glob("*/" + re.sub(r"([*?\[])", r"[\1]", name)) if p.is_file()]
        if found:
            return str(max(found, key=lambda p: p.stat().st_mtime))
    return ""


SNAP_CAP = 6000


def _shown_kind(name: str) -> bool:
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return ext in DELIVERABLE or ext in NAMED_ONLY or name.lower() in _NO_EXT


_ALWAYS_A_CARD = (".pptx", ".docx", ".xlsx", ".xlsm", ".pdf", ".csv", ".tsv", ".md", ".html", ".htm", ".svg", ".png", ".jpg", ".jpeg", ".gif",
                  ".webp", ".zip", ".odt", ".ods", ".odp", ".rtf")


def mark_named(rows: list[dict], reply: str, asked: str = "") -> None:
    """named: True on the rows the page draws a card for though their kind has none by itself (preview.js PV_CARD_RX): the
    notes in notes.txt, an audio file, a schema.json, when the reply speaks of them, the person asked for them by name
    or they are all there is."""
    low, ask = reply.lower(), asked.lower()
    said = [r for r in rows if str(r["name"]).lower() in low or (r.get("new", True) and str(r["name"]).lower() in ask)]
    if not said and not any(str(r["name"]).lower().endswith(_ALWAYS_A_CARD) for r in rows) and len(rows) <= 10:
        said = rows
    for r in said:
        r["named"] = True


def also_named(before: dict | None, root, reply: str) -> list[str]:
    """The other files this turn made that the reply names (NAMED_ONLY). A page's own script and style sheet, when the page
    is there too, come with the page: they are not cards beside it."""
    if before is None:
        return []
    low, now = reply.lower(), snapshot(root) or {}
    new = [r for r, v in now.items() if before.get(r) != v]
    if new and len(new) <= 10 and not any(r.rsplit("/", 1)[-1].lower() in low for r in new) and \
            not any(r.rsplit(".", 1)[-1].lower() in DELIVERABLE for r in new):
        return new                                         # "Done.": what was made is all there is to show
    pages, out = "", []
    for r in new:
        if r.lower().endswith((".html", ".htm")):
            try:
                pages += (Path(root) / r).read_text(encoding="utf-8", errors="replace")[:400000]
            except OSError:
                continue
    for r in new:
        name = r.rsplit("/", 1)[-1]
        ext = name.rsplit(".", 1)[-1].lower()
        if ext in DELIVERABLE or ext not in _NEVER_A_HELPER and not re.search(rf"(?<![\w.-]){re.escape(name.lower())}(?![\w-]|\.\w)", low):
            continue
        if name.lower().endswith((".js", ".css")) and name in pages:
            continue
        out.append(r)
    return out


_SIDE = (".csv", ".tsv", ".json", ".txt", ".png", ".jpg", ".jpeg", ".svg", ".xml")
_SIDE_ASKED = {".csv": r"csv|table|data|export", ".tsv": r"tsv|table|data", ".txt": r"text|txt|notes?", ".xml": "xml", ".json": "json"}
_PICTURE_ASKED = r"picture|image|photo|chart|graph|plot|png|jpe?g|svg|logo|icon|drawing|diagram|poster|map"


def without_side_files(good: list[dict], reply: str, asked: str) -> list[dict]:
    """The rows without what was only made on the way to a document: four tables and a chart picture stood as cards beside the
    deck that was asked for (24 December 2026). A row stays when the reply names it, the person asked for its kind, it was
    there before the turn, or the turn made no document."""
    docs = {".pptx", ".docx", ".xlsx", ".pdf"}
    if not any(Path(g["path"]).suffix.lower() in docs and g.get("new", True) for g in good):
        return good
    said, ask = reply.lower(), asked.lower()

    def stays(g) -> bool:
        name = Path(str(g["path"])).name.lower()
        ext = Path(name).suffix
        if ext not in _SIDE or not g.get("new", True) or name in said or name in ask:
            return True
        return bool(re.search(rf"\b(?:{_SIDE_ASKED.get(ext, _PICTURE_ASKED)})s?\b", re.sub(r"\S+\.\w{2,5}\b", " ", ask)))
    return [g for g in good if stays(g)]


def snapshot(root) -> dict | None:
    """{relative path: (mtime_ns, size)} of the folder's deliverable-type files, or None when the folder is too big to
    walk cheaply (a home folder): then only what the tools said counts."""
    root = Path(root)
    out: dict = {}
    n = 0
    try:
        for dp, dn, fn in os.walk(root):
            dn[:] = [d for d in dn if d not in _SKIP_DIRS and not d.startswith(".")]
            for f in fn:
                n += 1
                if n > SNAP_CAP:
                    return None
                if f.startswith(".") or not _shown_kind(f):
                    continue
                p = Path(dp) / f
                try:
                    st = p.stat()
                except OSError:
                    continue
                out[p.relative_to(root).as_posix()] = (st.st_mtime_ns, st.st_size)
    except OSError:
        return None
    return out


def changed_since(before: dict | None, root) -> list[str]:
    """Relative paths of deliverable files that are new or changed since the snapshot (none without one)."""
    if before is None:
        return []
    now = snapshot(root)
    if now is None:
        return []
    return [r for r, v in now.items() if before.get(r) != v and r.rsplit(".", 1)[-1].lower() in DELIVERABLE]


def fresh(path, since: float) -> bool:
    """Was this file written, or put where it is, since then? A copy or a move that keeps the old modified time shows in
    the other time (Unix: when its entry changed, Windows: when it was created there)."""
    try:
        st = Path(path).stat()
    except OSError:
        return False
    return max(st.st_mtime, st.st_ctime) >= since - 1


def mark_new(rows: list[dict], before: dict | None, since: float | None, inputs=None) -> None:
    """row["new"]: this turn wrote the file, or it was there already and a step only read it ("File: /x/brief.pptx").
    `before`: the folder's snapshot at the start of the turn; `since`: when the turn began, for a file outside the
    folder; `inputs`: the folder the chat's attachments are kept in, never the turn's work."""
    kept = str(inputs) + os.sep if inputs else ""
    for r in rows:
        if kept and str(r["abs"]).startswith(kept):
            r["new"] = False
        elif r.get("inside") and before is not None:
            try:
                st = Path(r["abs"]).stat()
                r["new"] = tuple(before.get(r["path"]) or ()) != (st.st_mtime_ns, st.st_size)
            except OSError:
                r["new"] = False
        else:
            r["new"] = bool(since) and fresh(r["abs"], since)


def _walk_names(root: Path, cap: int = 6000):
    n = 0
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in _SKIP_DIRS and not d.startswith(".")]
        for f in fn:
            n += 1
            if n > cap:
                return
            yield Path(dp) / f


def _exists_somewhere(name: str, root: Path, known: set, since: float = 0.0, earlier=(),
                      inside_since: float = 0.0) -> bool:
    """Is a file with this name or path on disk where a person would look: as given, in the folder (any depth), in
    Downloads or Desktop, or already verified this turn. An old file of the same name in Downloads or on the Desktop is
    not it: one there counts when it was put there since `since`, or when this chat delivered it before (`earlier`, the
    names). inside_since: the same for a copy elsewhere in the folder."""
    base = Path(name.replace("\\", "/")).name.lower()
    if base in known:
        return True
    p = _resolve(name, root)
    try:
        if p is not None and p.is_file() and p.stat().st_size > 0:
            return True
    except OSError:
        pass
    home, own = Path.home(), Path(name.replace("\\", "/")).name      # its own letters: capitals count on Linux
    for d in (home / "Downloads", home / "Desktop"):
        try:
            if any((d / b).is_file() and (not since or base in earlier or fresh(d / b, since)) for b in {own, base}):
                return True
        except OSError:
            pass
    try:
        for f in _walk_names(root):
            if f.name.lower() == base and f.stat().st_size > 0 and (not inside_since or fresh(f, inside_since)):
                return True
    except OSError:
        pass
    return False


def _in_zips(made: list[dict], root) -> set[str]:
    """The names of the files inside the zips this turn made: a letter that was packed and then removed is in the person's hands.
    An empty one is not, and a zip that can't be opened holds nothing."""
    out = set()
    for m in made:
        if m.get("new", True) and str(m.get("name") or "").lower().endswith(".zip"):
            try:
                with zipfile.ZipFile(m.get("abs") or Path(root) / str(m.get("path") or m["name"])) as z:
                    out |= {_base(i.filename) for i in z.infolist() if i.file_size}
            except Exception:  # noqa: BLE001, S112
                continue
    return out


def claimed_files(reply: str) -> list[str]:
    """File names a reply says it made: names with a deliverable extension in a sentence with a creation word."""
    return [nm for nm, _ in _claims(reply)]


# Working files an agent writes on the way (a statements .json, a .txt of notes): never a deliverable unless asked for.
# 0.0.35, the owner: "I could not find a usable file for: out_001_mcp.txt ..., Edita Food Industries statements.json"
# came back turn after turn for files nobody asked for.
_WORKING_EXT = {".txt", ".json", ".md"}


def _asked_for(name: str, asked: str) -> bool:
    """Did the person's message ask for this kind of file: its name, or its type by name ("a JSON", "a .txt")?"""
    a, base = (asked or "").lower(), Path(name.replace("\\", "/")).name.lower()
    ext = Path(base).suffix
    return bool(a) and (base in a or Path(base).stem in a or (ext == ".json" and "json" in a)
                        or (ext == ".md" and re.search(r"\bmarkdown\b|\.md\b", a) is not None)
                        or (ext == ".txt" and re.search(r"\.txt\b|\btext file|\bplain text", a) is not None))


def _internal(name: str) -> bool:
    return bool(_INTERNAL_RX.search(name) or _INTERNAL_RX.search(Path(name.replace("\\", "/")).name)
                or _office_temp(name))


# ---- the person's own files: attached to the chat, or opened by a step where they lie. The owner, 0.0.55: one message with
# one Word file attached was answered under "I could not find a usable file for: ... (it does not exist)", because the
# folder the attachments are kept in was not looked at.
def given_names(texts, box=None) -> set[str]:
    """The names of the files the person attached to the chat: from the line their messages carry, and the folder they
    are kept in. A second "brief.docx" is kept as "brief (2).docx" and still called brief.docx in a reply."""
    from meshpool_harness.ui.message_files import names
    out = {n for t in texts for n in names(t)}
    try:
        mine = [*Path(box).iterdir(), *Path(box, "knowledge").glob("*")] if box else []      # and the project's (project_store.chat_files)
        out |= {p.name for p in mine if p.is_file() and not p.name.startswith(".")}
    except OSError:
        pass
    return {_loose(n) for n in out} | {_loose(_stem(n) + Path(n).suffix) for n in out}


def _loose(name: str) -> str:
    """A name with its spaces, underscores and hyphens alike: "Case study v2.docx" is Case_study_v2.docx."""
    return re.sub(r"[\s_-]+", " ", _base(name.rsplit('"', 1)[-1])).strip()


def _theirs(names, given, calls: str, since: float) -> bool:
    """Is this the person's own file: one of `given`, or a file from before the turn that a step opened by its path
    (`calls`: what the turn's steps were asked to do)?"""
    if any(_loose(n) in given for n in names):
        return True
    return any(p and not fresh(p, since) for p in (_at_a_path(n, calls) for n in names)) if calls and since else False


def strings(v) -> str:
    """Every text in a tool call, one under the other."""
    return _strings(v)


def _reported_gone(name: str, what: str, asked: str) -> bool:
    """A name beside another file that the turn made or changed and the reply names too ("I made n.docx and third.txt is deleted"): a
    file from before the turn that is gone was deleted as asked. One the turn made itself and lost is missing, unless it is called a
    draft and nothing else: "I made report.docx" stood under a folder the turn's own `rm *.docx` had emptied."""
    return what == "gone" or (what == "lost" and _working_name(name) and any(_DRAFT_WORD.fullmatch(w) for w in _words(name))
                              and not _asked_name(name, str(asked or "").lower()))


def _unmarked(name: str) -> str:
    """The name without what touches its first word and is no part of it: "\u00abPrice list 2026.xlsx", "list\u2014Price list 2026.xlsx",
    "memo:Price list 2026.xlsx". What is no letter or digit in front of it goes, whatever mark it is."""
    return re.sub(r"^[\W_]+", "", re.sub(r"^\S*(?:[^\w\s.,'\u2019&+#@%()\[\]-]|\.\.)", "", name))


def _as_written(name: str, reply: str) -> list[str]:
    """The ways a name of _claims can stand on disk: with the apostrophe that the reply, or a program for letters, gave it ("O\u2019Brien.xlsx"),
    and with the marks in front that _claims takes off ("#1 offer.xlsx")."""
    rx = r"(['\u2018\u2019=#>|:-]{0,3})(" + re.escape(name).replace("'", "['\u2018\u2019]") + ")"
    return [name.replace("'", "\u2019"), *dict.fromkeys(m[1][i:] + m[2] for m in re.finditer(rx, _MD_ESCAPE.sub(r"\1", reply)) for i in range(len(m[1]) + 1))]


def claims_missing(reply: str, root, made: list[dict], asked: str = "", since: float = 0.0, earlier=(),
                   past=(), given=(), calls: str = "", turn=None) -> list[str]:
    """Names the reply presents as made that are nowhere on disk. `made`: this turn's verified files; `asked`: the
    person's message this turn (a .txt or .json is checked only when it asked for one). A bare name with spaces
    ("Q3 Priorities - Team Meeting (2).pptx" in bold) is matched by its tail ("2).pptx"), so the words before it are
    tried too: the stress run "vague" was sent back twice for a deck that was on disk. A working name ("deck.pptx")
    that a delivered file of the same kind stands for is not missing (_without_drafts). `since`: when the turn began;
    `earlier`: names of the files this chat delivered before it (_exists_somewhere); `past`: the rows of those it wrote
    itself, for a name the reply says one of them was built under ("I built deck.pptx first", _ON_THE_WAY). `given`
    (given_names) and `calls`: the person's own files are there, wherever they are kept (_theirs). `turn`: how the
    turn left its files (checkpoints.turn_left), for one it deleted or moved (_reported_gone)."""
    root = Path(root)
    known = {str(m.get("name", "")).lower() for m in made}
    packed = _in_zips(made, root)
    how = {_loose(p): h for p, h in sorted((turn or {}).items(), key=lambda x: x[1] == "there")}
    try:
        out, looked, rows = [], set(), _whole_names(list(_claims(reply)))
        done = [next((how[x] for n in (shown, *longer, nm) for c in (n, *_as_written(n, reply)) if (x := _loose(c)) in how), "") for nm, longer, shown in rows]
        for (nm, longer, shown), what in zip(rows, done):
            if _internal(nm) or (Path(nm).suffix.lower() in _WORKING_EXT and not _asked_for(nm, asked)):
                continue
            if shown.lower() in looked or any(_base(x) == _base(shown) and _base(x) in (x.lower(), shown.lower()) for x in out):
                continue                         # the same file named again, with its folder or without
            looked.add(shown.lower())
            if "there" in done and _reported_gone(shown, what, asked):
                continue
            if packed & {_base(w) for n in (shown, *longer) for w in (n, *_as_written(n, reply))}:
                continue                         # in the zip under its whole name: "report.pdf" is not "Board report.pdf"
            # "(Price list 2026.xlsx)": the mark before the first word is the sentence's, not the name's
            names = list(dict.fromkeys((nm, *longer, *map(_unmarked, longer), shown)))
            names = list(dict.fromkeys([*names, *(w for n in names for w in _as_written(n, reply))]))
            if not (any(_exists_somewhere(c, root, known, since, earlier) for c in names) or _theirs(names, given, calls, since)):
                out.append(shown)
        out = _without_drafts(out, reply, made, asked)
        then = [r for r in past if Path(str(r.get("abs") or "")).is_file()]
        way = [nm for nm in out if then and _on_the_way(nm, reply)]
        left = _without_drafts(way, reply, then, asked, earlier=True)
        return [nm for nm in out if nm not in way or nm in left]
    except Exception:  # noqa: BLE001 - a check must never break a turn
        return []


# A name that says only what kind of file it is ("deck.pptx", "final_presentation.pptx", "report v2.docx"): what an
# agent calls a file while it works. 0.0.47 stress test: "Created water_cycle_mckinsey.pptx" with the deck's card, and
# "I could not find a usable file for: deck.pptx" above it. A name with any other word or a plain number in it
# ("board_deck", "deck2") may be another file the person was promised, so it is never taken for a working name, unless
# it says itself that it is a draft (_DRAFT_WORD: "water_cycle_draft", "tmp_water", "water_cycle_v1") of the delivered
# file: next to "sales.pptx", "market_v2" is another deck.
_WORKING_WORD = re.compile(
    r"(?:decks?|slides?|slideshow|presentation|pitch|pptx?|powerpoint|report|memo|documents?|docx?|word|workbook|"
    r"spreadsheet|sheet|xlsx?|excel|model|output|out|result|file|export|draft|final|temp|tmp|test|working|build|"
    r"version|new|my|the|meshpool|untitled|v\d+|rev\d+)", re.I)
_DRAFT_WORD = re.compile(r"draft\d*|tmp|temp|wip|v\d+|rev\d+", re.I)
_FIRST_TRY = re.compile(r"draft\d*|tmp|temp|wip|v[01]|rev[01]", re.I)
_COPY_NO = re.compile(r"(?<=.)\s*\(\d+\)$")                # "deck (1)": the name was taken
_KIND = {"odp": "pptx", "docm": "docx", "odt": "docx", "rtf": "docx", "xlsm": "xlsx", "ods": "xlsx", "htm": "html",
         "jpg": "png", "jpeg": "png", "webp": "png", "gif": "png"}
# More than one file of a kind is being talked about ("two decks", "a second version"). By kind: "a deck from these three
# documents" is one deck, and so is "from three decks you attached". "I also saved deck.pptx" is a second file, "I built
# deck.pptx and also checked it" is not (_also).
_NOUN = {"pptx": "deck|presentation|slideshow", "docx": "document|doc|report|memo|letter",
         "xlsx": "workbook|spreadsheet|model|sheet"}
_INPUTS = re.compile(r"\b(?:from|using|read|reviewed|like|combin\w+|merg\w+|compar\w+)\s+(?:(?:the|these|those|your|my|all|of)\s+)*$",
                     re.I)
_PART = r"(?!\s+of\s+(?:the\s+|your\s+|this\s+)?(?:slide|page|chart|table|title|section|cover|figure)s?\b)"
_ALSO_BEFORE = re.compile(r"\b(?:also|additionally|as well as)\b,?\s*([^;]*)$", re.I)
_OTHER_BEFORE = re.compile(r"\b(?:another|second|separate|additional)\s+(?:[\w-]+\s+){0,2}(?:file|one|copy)\b|"
                           r"\bseparately\s+(?:in|as|to|at)\W*$", re.I)
_ALSO_AFTER = re.compile(r"^[\s`'\"*),]*(?:as well|too|separately|(?:is|was) also)\b", re.I)
_MADE = re.compile(r"\b(?:creat|sav|wr[io]t|ma[dk]e|buil|generat|export|produc|attach|prepar|add|includ|deliver)", re.I)
_THEN = re.compile(r"^(?!.*\bfor\b).*\b(?:then|before|finally|afterwards|later)\b", re.I)
_ON_THE_WAY = re.compile(r"\b(?:first|earlier|originally|initially|previously|built from|made from)\b", re.I)
_LISTED = re.compile(r"[,;&+]|\b(?:and|plus|with)\b", re.I)
_RENAMED = re.compile(r"\b(?:renamed?|copied|moved|as|to|into|became|instead|(?:built|made|exported|created) from)\b|->|\u2192", re.I)


def _base(name: str) -> str:
    return Path(str(name).replace("\\", "/")).name.lower()


def _kind(name: str) -> str:
    ext = _base(name).rsplit(".", 1)[-1]
    return _KIND.get(ext, ext)


def _stem(name: str) -> str:
    return _COPY_NO.sub("", _base(name).rsplit(".", 1)[0])


def _words(name: str) -> list[str]:
    return [w for w in re.split(r"[\s_.-]+", _stem(name)) if w]


def _working_name(name: str) -> bool:
    words = _words(name)
    return bool(words) and all(_WORKING_WORD.fullmatch(w) for w in words)


def _asked_name(name: str, asked: str) -> bool:
    """Did the person give the file this name: the name itself, "call it water cycle draft", or "a v2 of the deck"?"""
    words, stem = _words(name), _stem(name)
    if _base(name) in asked or (re.search(r"[_-]", stem) and stem in asked):
        return True
    said = r"[\s_-]+".join(re.escape(w) for w in words)
    return bool(re.search(r"\b(?:called?|named?|titled?|as)\s+(?:it\s+)?[\"'`]?" + said + r"\b", asked)) or any(
        re.fullmatch(r"(?:v|rev)\d+", w) and re.search(rf"\b{w}\b", asked) for w in words)


def _several(kind: str, text: str) -> bool:
    nouns = _NOUN.get(kind, kind) + "|version"
    many = re.finditer(r"\b(?:two|three|four|five|both|several|[2-9])\s+(?:[\w-]+\s+){0,2}(?:" + nouns + r")s\b", text, re.I)
    return any(not _INPUTS.search(text[:m.start()]) for m in many) or bool(re.search(
        r"\b(?:another|second|separate|additional)\s+(?:[\w-]+\s+){0,2}(?:" + nouns + r")\b" + _PART, text, re.I))


def _also(base: str, sent: str) -> bool:
    """Is the name said to be made besides another file: "I also saved a short one as deck.pptx", "deck.pptx as well"?"""
    before, _, after = sent.lower().partition(base)
    m = _ALSO_BEFORE.search(before)
    near = m.group(1).split()[:3] if m else []                  # "also saved", "also a short deck", "also `deck.pptx`"
    return bool(m and (len(near) <= 1 or near[0] in ("a", "an", "the") or _MADE.search(" ".join(near)))
                ) or bool(_OTHER_BEFORE.search(before) or _ALSO_AFTER.search(after))


def _second_file(name: str, reply: str, listed: bool = True) -> bool:
    """Does the reply present this name as a file of its own, next to another of its kind: "board.pptx and deck.pptx",
    a list with an item for each, "I also saved deck.pptx"? "I built deck.pptx and saved it as board.pptx" is one file
    under two names. listed=False: a list alone does not count (a draft of the file that was delivered)."""
    if _several(_kind(name), str(reply or "")):
        return True
    base, items = _base(name), []
    for line in str(reply or "").splitlines():
        for sent in re.split(r"(?<=[.!?])\s+", line):
            if base in sent.lower() and _also(base, sent):
                return True
        if not listed:
            continue
        found = [(m.start(), m.end(), _base(m.group(1) or m.group(2) or "")) for m in _NAME_RX.finditer(line)]
        found = [f for f in found if _kind(f[2]) == _kind(base)]
        for (_, end, a), (start, _, b) in zip(found, found[1:]):
            between = line[end:start]
            if a == base and _THEN.search(between):       # "I built deck.pptx, then exported board.pptx"
                continue
            if a != b and base in (a, b) and _LISTED.search(between) and not _RENAMED.search(between):
                return True
        if len(found) == 1 and re.match(r"\s*(?:[-*\u2022]|\d+[.)])\s", line):
            items.append(found[0][2])
    return base in items and any(x != base for x in items)


def _on_the_way(nm: str, reply: str) -> bool:
    """A sentence of the reply says this name came before the file that was delivered ("I built wc_draft.pptx first")."""
    return any(_base(nm) in s.lower() and _ON_THE_WAY.search(s) for s in re.split(r"(?<=[.!?])\s+|\n", reply))


def _without_drafts(missing: list, reply: str, made: list[dict], asked: str, earlier: bool = False) -> list:
    """`missing` without the working names a delivered file of the same kind stands for: any name that says it is a draft
    and has no other word, or only words of the delivered name (or is that name with a copy number), or that the reply
    says came first (not for files of `earlier` turns), and one other
    working name for each delivered file. Only a file this turn wrote counts as delivered, not one it read (mark_new). A
    specific name, a name the person asked for, and a name the reply or the request presents as one of several files
    always stay: a second deck that was promised and not made is reported."""
    asked = str(asked or "").split("\n\n\u200b")[0].lower()            # the person's words, not the hidden note after them
    left: dict = {}                                                    # kind -> the delivered names
    for m in made:
        if m.get("new", True):
            left.setdefault(_kind(m.get("name") or ""), []).append(str(m.get("name") or ""))
    used: dict = {}
    out = []
    for nm in missing:
        k, words = _kind(nm), _words(nm)
        have = left.get(k) or []
        draft = any(_DRAFT_WORD.fullmatch(w) for w in words) or _stem(nm) in {_stem(h) for h in have}
        topic = {w for w in words if not _WORKING_WORD.fullmatch(w)}
        same = any(topic <= set(_words(h)) for h in have)               # no other word than the delivered file's
        first_try = any(_FIRST_TRY.fullmatch(w) for w in words) and topic and same
        if not have or _asked_name(nm, asked) or _several(k, asked) or _second_file(nm, reply, listed=not first_try):
            out.append(nm)
        elif draft and (same or not earlier and _on_the_way(nm, reply)):
            continue
        elif _working_name(nm) and used.get(k, 0) < len(have):
            used[k] = used.get(k, 0) + 1
        else:
            out.append(nm)
    return out


# A step that moved, renamed or deleted a file: its old name was not lost.
_MOVED = re.compile(r"\b(?:mv|move|move-item|ren|rename|rename-item|rm|del|remove|remove-item|unlink|replace)\b", re.I)


# the same by a pattern or a loop, which names no file: "rm Flu*.pdf", os.remove(f) over a glob. Not df.rename(...)
_VERB = r"(?:rm|rmdir|mv|move|move-item|ren|rename|rename-item|del|erase|remove-item|unlink)"
_CODE = r"(?:\bos\.(?:remove|unlink|rename|replace)|\bshutil\.(?:move|rmtree)|\.unlink)\("
_REMOVES = re.compile(rf"(?:^|[;&|(\"'{{]|\b(?:do|then|sudo|xargs\b[^|;&\n]*?)|\s-exec|\s/c)\s*{_VERB}(?=\s|$)|{_CODE}|\s-delete\b", re.I | re.M)
# ... and of those, one that takes what a variable or a pipe holds
_BLIND = re.compile(rf"\b{_VERB}\s[^;|&\n]*[$%]\w|\bxargs\b|(?<![\"']\)){_CODE}(?!\s*[rf]?[\"'])", re.I)


_TO = re.compile(r"\b(?:mv|move|move-item|ren|rename|rename-item)\s|\bos\.(?:rename|replace)\(|\bshutil\.move\(", re.I)


@lru_cache(64)
def _taken(command: str) -> tuple[set, set, set]:
    """What a command moves or deletes without a file's name: (its patterns as (folder, name), its other words, the words piped into
    xargs). Where it goes through a variable, the patterns of the whole command: for f in Flu*.pdf; do rm "$f"."""
    def args(text: str) -> tuple[list, list]:
        text = re.sub(r"\.startswith\(\s*([\"'])([^\"'\n]+)\1", r' "\2*" ', re.sub(r"\.endswith\(\s*([\"'])([^\"'\n]+)\1", r' "*\2" ', text.replace("\\ ", "\1")))
        text = re.sub(r"\{[^{}\s]*(?:,|\.\.)[^{}]*\}", "*", text).lower()                      # {A,B} and {1..9}
        text = re.sub(r"\$\{?\w+\}?|\{[^{}\s]+\}", "\0", text)                                # p$i.png, f"p{i}.png"
        quoted = re.split(r"[\"']", re.sub(r"\0[\"'](?=/)", "\0", text))                        # "$TMP"/* is one word
        words = [re.sub(r"[\"']", "", w) for w in re.findall(r"(?:\"[^\"]*\"|'[^']*'|[^\s\"';|&()])+", text)]
        last = {x.replace("\\", "/").rstrip("/") for x in (words[-1:] + [q for q in quoted if re.search(r"\w", q)][-1:] + re.split(r"[\s\"'(),]+", text.strip(" \"'(),"))[-1:])}
        words += quoted + [w for q in quoted if (m := re.match(rf"\s*{_VERB}\s", q)) for w in q[m.end():].split()]                  # bash -lc 'rm *.png'
        words = [w.replace("\1", " ").replace("\\", "/").rstrip("/") for w in words]
        globs = [w.replace("\0", "*").rpartition("/")[::2] for w in words if re.search(r"[*?]|\[[^\]]+\]", w) or "\0" in w and re.search(r"\w", w.rsplit("/", 1)[-1].rsplit(".", 1)[0])]
        if re.search(_CODE, text):
            words = quoted                                                                    # os.unlink(tmp) takes no folder "tmp"
        return globs, [w for w in words if not (_TO.search(text) and w in last)]                # the target of a move was not removed
    globs, rest, piped, blind = set(), set(), set(), False
    for part in filter(_REMOVES.search, re.split(r"&&|\|\||[;\n]", command)):
        got = args(part)
        globs.update(got[0])
        rest.update(got[1])
        blind = blind or bool(_BLIND.search(part))
        piped.update(got[1] if re.search(r"\bxargs\b", part) else ())
    if blind:
        globs.update(x for x in args(command)[0] if re.search(r"\w", x[1]))
    return globs, rest, piped


def _names_folder(word: str, folders: list[str], above: list[str]) -> bool:
    """Is this word of a command one of the folders a file lies in? By its path as far as it is given: "tmp/out" is not the "out" of the chat's
    folder. `above`: the folders that one lies in. Nobody knows what a variable, "~" or ".." stands for."""
    at, above, folders = word.replace(":", "").split("/"), [x for x in above if x], [x for x in folders if x]
    full = above + folders
    for i in range(len(above), len(full)):
        if full[i] != at[-1]:
            continue
        up, left = full[:i], at[:-1]
        while left and (x := left.pop()) != ".." and not re.search(r"[*?~\0]", x):
            if x and x != "." and (not up or up.pop() != x) or not x and up:      # "/out" begins at the top
                break
        else:
            return True
    return False


def _removed(path: str, command: str, root="") -> bool:
    """Did this command move or delete the file without naming it: by a pattern that fits its name, or with its folder? One that names
    other files ("mv notes.txt old.txt") did not, and of one that only says "$TMP" nobody knows."""
    from fnmatch import fnmatchcase
    at = path.replace("\\", "/").lower()
    folders, name = at.split("/")[:-1], at.rsplit("/", 1)[-1]                 # of a path in the chat's folder (root), from there on
    above = [] if Path(path).is_absolute() else str(root).replace("\\", "/").replace(":", "").lower().split("/")
    globs, rest, piped = _taken(command)
    return any(fnmatchcase(name, last) and (re.search(r"\w", last.rsplit(".", 1)[0]) or folder in ("", ".") or _names_folder(folder, folders, above))      # "build/*.pdf"
               for folder, last in globs) or bool(any(_names_folder(w, folders, above) for w in rest) or {w for w in piped if len(w) > 2} & set(re.split(r"[\W_]+", name.rsplit(".", 1)[0])))


def _put_away(rel: str, root: Path, since: float) -> bool:
    """Did meshpool itself move this file to .meshpool/work when this turn ended (agent/tidy.put_away, which keeps its path)?"""
    try:
        return any((d / rel).is_file() or any(f.name == rel for f in _walk_names(d))
                   for d in root.joinpath(".meshpool", "work").iterdir() if since and fresh(d, since))
    except OSError:
        return False


def _said(path: str, words: str, others=()) -> bool:
    """Is this file named in `words` (_loose): by its name, or by its name without the ending when that is more than one word? `others`:
    the names of other files, in which it is not named: "Megan Jones.pdf" by "Megan Jones 2.pdf" or "Timetable 5B.docx" by its PDF."""
    name = _loose(path)
    stem = name.rsplit(".", 1)[0]
    for other in sorted({_loose(o) for o in others} - {name}, key=len, reverse=True):
        words = words.replace(other, "\0") if stem in other else words
    return name in words or " " in stem and stem in words


def still_broken(bad: list[dict], evs, root, made: list[dict], reply: str, asked: str = "",
                 since: float = 0.0, given=(), calls: str = "") -> list[dict]:
    """The rows of verified()'s `bad` the person should hear about. `given`, `calls`: as in claims_missing, for a file no
    step said it wrote. A file that is there but empty or damaged always is.
    One a step said it wrote and that does not exist now is not when it was put elsewhere since the turn began
    (`since`; a script ran in a subfolder), when a step only named it and it is somewhere, when it is in a zip of this turn, when meshpool put it away itself at the end and the reply doesn't name it, when a step moved or deleted it (by its name, or by a pattern after it was
    made, and neither the reply nor the request names it), or when it is a working name a delivered file stands for. Never raises."""
    try:
        root, known = Path(root), {str(m.get("name", "")).lower() for m in made if m.get("new", True)} | _in_zips(made, root)
        steps = [part.lower() for e in evs if e.get("type") == "tool_start"
                 for part in re.split(r"&&|[;|\n]", str(e.get("summary") or "")) if _MOVED.search(part)]
        out, gone, wrote = [], [], _written_names(evs)
        ran = [(i, str(e.get("summary") or "")) for i, e in enumerate(evs) if e.get("type") == "tool_start"]
        words, said = (re.sub(r"[\s_-]+", " ", x.lower()) for x in (f"{reply} {asked}", reply))
        others = known | {_base(b["path"]) for b in bad}

        def inside(p: str) -> str:
            f = Path(p)
            return next((str(f.relative_to(r)) for r in (root, root.resolve()) if f.is_relative_to(r)), p)
        for b in bad:
            at = [wrote[n] for n in (_base(b["path"]), _base(b["path"]).split(" ")[-1]) if n in wrote]
            t0 = since if at else 0.0
            if b.get("why") != "it does not exist":
                out.append(b)
            elif not (_exists_somewhere(str(b["path"]), root, known, t0, inside_since=t0)
                      or (not t0 and _theirs((str(b["path"]),), given, calls, since))
                      or any(_base(b["path"]) in s for s in steps)
                      or (_put_away(inside(str(b["path"])), root, since) and not _said(str(b["path"]), said, others))
                      or (at and not _said(str(b["path"]), words, others) and any(i >= max(at) and any(_removed(inside(str(b["path"])), c, r) for r in {root, root.resolve()}) for i, c in ran))):
                gone.append(b)
        keep = _without_drafts([str(b["path"]) for b in gone], reply, made, asked)
        return out + [b for b in gone if str(b["path"]) in keep]
    except Exception:  # noqa: BLE001 - a check must never break a turn
        return bad


# Words of the sentence, not of a file name that follows them. After the first group comes the name itself.
_NAMING = set("saved save as to into called named titled created wrote written built made generated exported produced "
              "prepared delivered attached".split())
_SENTENCE = set("the a an your my our this that these those it its is are was were be been in at on from you i we says "
                "say here now there both each".split())
_OPENING = set("powerpoint word excel pdf finished updated final done ready also new and or plus with".split())


def _named(nm: str, longer: list[str]) -> str:
    """The whole name of a file whose name has spaces and stands without quotes, from its last part ("deck.pptx" of "I
    saved Ghost deck.pptx"): the words before it back to one of the sentence's own, a comma or another file name. Its
    first word is a capital or a number, unless the word before says a name follows ("saved as ghost deck.pptx")."""
    if not longer:
        return nm
    glue = "" if longer[0].endswith("(" + nm) else " "                # "2).pptx" of "pack (2).pptx"
    words, run, naming = longer[-1][: len(longer[-1]) - len(nm)].split(), [], False
    for w in reversed(words):
        bare = re.sub(r"^[*_\"'\[`]+", "", w)
        low = bare.strip("(").lower()
        if low in _NAMING or low in _SENTENCE or re.search(r"[,;:.!?=>]$|\.(?:" + _EXT + r")\W*$", w, re.I):
            naming = low in _NAMING or w[-1] in ":=>"
            break
        cut = bare != w or (w[0] == "(" and len(w) > 1 and ")" not in " ".join([w, *run, nm]))   # "*Ghost", "(Ghost"
        run.insert(0, bare.lstrip("(") if cut else w)
        if cut:
            naming = True
            break
    whole = " ".join(run) + glue + nm if run else nm
    if naming and run and not {"and", "or", "plus", "with"} & set(run) and run[0].lower() not in _OPENING \
            and (run[0][0].isalnum() or run[0][0] in "/~"):
        return whole
    while run and (run[0].lower() in _OPENING or not (run[0][0].isupper() or run[0][0].isdigit())):
        run.pop(0)
    if run:
        return " ".join(run) + glue + nm
    return nm if _balanced(nm) else whole


def _whole_names(claims: list) -> list[tuple]:
    """(name, longer names, the name to report) for each of _claims. One file is reported by one name: a name in quotes,
    bold or a link is whole, and one that ends the same way in plain words is that file."""
    first = [nm if not longer else _named(nm, longer) for nm, longer in claims]
    quoted = {nm.lower(): nm for nm, longer in claims if not longer}
    plain = {w.lower(): w for w in first if " " in w}
    rows = []
    for (nm, longer), shown in zip(claims, first):
        ends = [re.sub(r"^[*_\"'\[`]+", "", c).lower() for c in reversed(longer)]
        rows.append((nm, longer, next((d[c] for d in (quoted, plain) for c in ends if c in d), shown)))
    return rows


_LINK = re.compile(r"!?\[([^\]\n]+)\]\((<[^>\n]+>|[^()\n]*(?:\([^()\n]*\)[^()\n]*)*)\)")


def _link_name(m) -> str:
    """A link to a file on this computer, as one quoted name: its text and its address are the same file."""
    text, to = m.group(1).strip("*_` "), unquote(re.sub(r"^file://(?:localhost)?", "", m.group(2).strip("<> ")))
    if re.match(r"[a-z][a-z0-9+.-]+:", to, re.I) and not re.match(r"[a-z]:[\\/]", to, re.I):
        return f"[{m.group(1)}]"                 # a web address
    base = to.replace("\\", "/").rsplit("/", 1)[-1]
    if not re.search(r"\.(?:" + _EXT + r")$", base, re.I):
        return f'"{text}"' if re.search(r"\.(?:" + _EXT + r")$", text, re.I) else m.group(0)
    return f'"{base if text.lower().endswith(base.lower()) and not Path(to).is_absolute() else to}"'


def _balanced(name: str) -> bool:
    return name.count("(") == name.count(")") and name.count("[") == name.count("]")


# The app's own working files, never a deliverable: a long tool result is kept in <session>/tool-output/out_NNN_<tool>.txt
# (core/tools.py _cap). A reply that mentions them ("the outputs in out_001_mcp.txt") is not claiming a file was made:
# the owner's Edita log turn was told "I could not find a usable file for: out_001_mcp.txt ..." for ten of them.
# 0.0.34: a tool label may hold a hyphen ("web-fetch") and the counter can pass 999.
_INTERNAL_RX = re.compile(r"(?:^|[\\/])out_\d{3,}_[a-z0-9_.-]+\.txt$|(?:^|[\\/])tool-output[\\/]", re.I)
# a markdown escape the model wrote ("out\_001\_mcp.txt"), read as the plain character
_MD_ESCAPE = re.compile(r"\\([_*\[\]()#`~|<>-])")


# "Saved: Ghost deck.pptx" on a line of its own: one sentence, though a capital follows the colon
_SAVED_COLON = re.compile(r"\b(saved|wrote|created|exported|generated|built|ready|attached):[ \t]+"
                          r"(?=(?:(?!\.\s)[^\n:]){1,80}\.(?:" + _EXT + r")[ \t.]*(?:\n|$))", re.I)


def _claims(reply: str):
    """(name, longer names that end in it) for each file name a reply says it made. The longer ones take up to eight
    words before a bare name, nearest first: a file name with spaces that was not quoted."""
    text = re.sub(r"```.*?```", " ", _MD_ESCAPE.sub(r"\1", str(reply or "")), flags=re.S)
    text = _URL_RX.sub(" ", _LINK.sub(_link_name, text))
    text = re.sub(r"\*\*|[\u201c\u201d]", '"', text).replace("\u2018", "'").replace("\u2019", "'")   # **bold**: a quote
    text = _SAVED_COLON.sub(r"\1 = ", text)
    seen = set()
    for sent in re.split(r"(?<=[.!?:])\s+(?=[A-Z*\-\d])|\n+", text):
        if not _CLAIM_WORD.search(_DENIED.sub(" ", sent)) or _NOT_A_CLAIM.search(sent):
            continue
        for m in _NAME_RX.finditer(sent):
            nm = re.sub(r"^[=#*>|:\s-]+", "", (m.group(1) or m.group(2) or "")).strip(" .,;")   # "=== deck.pptx ==="
            longer = []
            if m.group(2):
                words = sent[:m.start(2)].rstrip().split(" ")
                for k in range(1, min(8, len(words)) + 1):
                    pre = " ".join(words[-k:]).strip()
                    if pre:
                        longer.append((pre + " " + nm) if sent[m.start(2) - 1:m.start(2)] == " " else (pre + nm))
            key = (longer or [nm])[-1].lower()       # "Ghost deck.pptx and Board deck.pptx": two files
            if not nm or key in seen or _INTERNAL_RX.search(nm):
                continue
            seen.add(key)
            yield nm, longer


# ------------------------------------------------------------------------------------------------ the allow-list
# Files outside the chat's folder that a turn made (a file saved to Downloads): the page may preview, show and save
# them only because a turn said so, never from a path the page sends on its own.
_LOCK = threading.Lock()
_DELIVERED: dict[str, dict] = {}


def register(rows: list[dict]) -> None:
    with _LOCK:
        for r in rows:
            if r.get("abs"):
                _DELIVERED[r["abs"]] = r
        while len(_DELIVERED) > 500:
            _DELIVERED.pop(next(iter(_DELIVERED)))


def is_delivered(abs_path: str) -> bool:
    try:
        key = str(Path(abs_path).resolve())
    except OSError:
        return False
    with _LOCK:
        return key in _DELIVERED


# ------------------------------------------------------------------------------------------------ save to Downloads
class SaveError(Exception):
    """A save that failed, in a sentence a person can act on."""


def downloads_dir() -> Path:
    return Path(os.environ.get("MH_DOWNLOADS_DIR") or (Path.home() / "Downloads"))   # where Download saves files (tests point it elsewhere)


def _unique(d: Path, name: str) -> Path:
    p = d / name
    if not p.exists():
        return p
    stem, ext = os.path.splitext(name)
    for i in range(2, 1000):
        q = d / f"{stem} ({i}){ext}"
        if not q.exists():
            return q
    raise SaveError("Too many copies of that file already sit in Downloads.")


def _drop(d: Path) -> None:
    try:
        for f in d.glob(".meshpool-*.part"):
            f.unlink(missing_ok=True)
    except OSError:
        pass


def save_to_downloads(src, dest_dir=None) -> dict:
    """Copy a file into Downloads and prove the copy: exists, same size. Returns {path, name, size}. Raises SaveError
    with a plain sentence for a missing folder, a macOS privacy block, a full disk or a locked file."""
    src = Path(src)
    chk = check_file(src)
    if not chk["ok"]:
        raise SaveError(f"{src.name} cannot be saved: {chk['why']}.")
    d = Path(dest_dir) if dest_dir else downloads_dir()
    try:
        d.mkdir(parents=True, exist_ok=True)
        dst = _unique(d, src.name)
        tmp = d / (".meshpool-" + dst.name + ".part")
        shutil.copyfile(src, tmp)
        os.replace(tmp, dst)
    except PermissionError as e:
        _drop(d)
        if sys.platform != "darwin":
            raise SaveError(f"{src.name} could not be saved to {d}: this account may not write there, or another program "
                            "has the file open. Close it, or save it to another folder.") from e
        raise SaveError("macOS did not let meshpool write to your Downloads folder. Open System Settings, Privacy & "
                        "Security, Files and Folders, and turn on Downloads Folder for meshpool, then try again.") from e
    except OSError as e:
        _drop(d)
        if getattr(e, "errno", None) == 28:
            raise SaveError("Your disk is full, so the file could not be saved. Free some space and try again.") from e
        raise SaveError(f"The file could not be saved to {d}: {e.strerror or e}.") from e
    try:
        if dst.stat().st_size != chk["size"]:
            dst.unlink(missing_ok=True)
            raise SaveError("The saved copy did not match the original, so it was removed. Try again.")
    except OSError as e:
        raise SaveError(f"The saved copy could not be checked: {e.strerror or e}.") from e
    return {"path": str(dst), "name": dst.name, "size": chk["size"]}
