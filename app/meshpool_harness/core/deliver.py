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
import threading
import zipfile
from pathlib import Path

DELIVERABLE = ("docx", "xlsx", "xlsm", "pptx", "pdf", "csv", "tsv", "md", "png", "jpg", "jpeg", "gif", "webp", "svg",
               "html", "htm", "txt", "json", "zip", "docm", "odt", "ods", "odp", "mp3", "wav", "mp4", "mov", "rtf", "epub")
_EXT = "|".join(DELIVERABLE)
_ZIPPED = {".docx", ".xlsx", ".xlsm", ".pptx", ".docm", ".odt", ".ods", ".odp", ".zip", ".epub"}
_SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".mypy_cache", ".pytest_cache", ".next"}

# "Saved to /x/y.xlsx", "Wrote y.pdf", "Created: y.docx", "saved the deck as y.pptx", "output: y.csv"
OUT_RX = re.compile(
    r"(?:\b(?:[Ss]aved|[Ww]rote|[Cc]reated|[Ee]xported|[Gg]enerated|[Bb]uilt|[Ww]ritten|[Oo]utput|[Ff]ile)\b"
    r"(?:\s+(?:the\s+)?[\w -]{0,30}?)?(?:\s+(?:to|as|at|in|into)\b)?\s*[:=]?\s*)"
    r"[\"'`]?((?:[A-Za-z]:)?(?:~|/)?[^\n\"'`<>():|*?]+?\.(?:" + _EXT + r"))(?![\w]|\.\w)", re.I)

# A reply says it made the file: a creation word and a file name in the same sentence.
_CLAIM_WORD = re.compile(r"\b(?:creat|sav|wrote|writ|made|mak|built|build|generat|export|produc|attach|ready|done|"
                         r"finish|here(?:'s| is)|is at|are at|you can (?:find|open|download)|download|saved)", re.I)
# An offer, a plan or a question is not a claim ("I can create report.xlsx", "Want me to save it as a.pdf?")
_NOT_A_CLAIM = re.compile(r"\b(?:will|would|can|could|shall|should|might|may|let me|want me|if you|going to|need to|"
                          r"needs? to|to (?:create|save|make|build|generate|export)|before|once|when|unless|"
                          r"instead of|please)\b|I'll|I\u2019ll|\?", re.I)
_NAME_RX = re.compile(r"(?<![\w/:.@-])(?:[`'\"]([^`'\"\n]+?\.(?:" + _EXT + r"))[`'\"]|"
                      r"((?:~|[A-Za-z]:)?/?(?:[\w.()&+,'-]+[/\\])*[\w][\w.()&+,'-]*?\.(?:" + _EXT + r")))(?![\w]|\.\w)", re.I)
_URL_RX = re.compile(r"https?://\S+")


def check_file(path) -> dict:
    """{ok, size, why}: exists, non-empty, and a real container for its type. why is a plain sentence when not ok."""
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
                return {"ok": False, "size": n, "why": "it is not a valid Office file"}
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


_LEAD = re.compile(r"\s(?:to|as|at|in|into)\s+|:\s+", re.I)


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


def paths_in_events(evs, root) -> list[str]:
    """Paths a turn's tool events say they wrote (write_file/edit starts, "Saved X" outputs), as given. Order kept."""
    out: list[str] = []
    for e in evs:
        t = e.get("type")
        if t == "tool_start" and e.get("name") in ("write_file", "edit", "write", "append_file"):
            s = str(e.get("summary") or "").strip()
            if s:
                out.append(s)
        elif t == "tool_end" and e.get("ok") and e.get("output"):
            out += [_best(m.group(1).strip(), Path(root)) for m in OUT_RX.finditer(str(e["output"]))
                    if not _prose(m.group(1))]
    return list(dict.fromkeys(out))


# The lock and temp files Office and LibreOffice keep next to an open file ("~$deck.pptx", ".~lock.deck.pptx#"): never
# a deliverable. The owner, 15 Dec 2026: "I could not find a usable file for: ~$meshpool-deck.pptx (it is not a valid
# Office file)" while the deck was open in PowerPoint.
_TEMP_RX = re.compile(r"^(?:~\$|\.~lock\.|~WRL\d|\._)|\.tmp$|#$", re.I)


def _office_temp(name: str) -> bool:
    return bool(_TEMP_RX.search(Path(str(name).replace("\\", "/")).name))


def verified(raw_paths, root, since: float = 0.0) -> tuple[list[dict], list[dict]]:
    """Split paths into (good, bad). good rows: {path (relative to root when inside it), abs, name, size, inside}.
    bad rows: {path, why}. `since`: a file older than this and not written by this turn is still listed (a tool may
    have saved an unchanged copy), so only existence and shape are judged."""
    root = Path(root)
    good, bad, seen = [], [], set()
    for raw in raw_paths:
        p = _resolve(raw, root)
        if p is None or not p.suffix or p.suffix.lower().lstrip(".") not in DELIVERABLE:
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
        good.append({"path": rel, "abs": str(rp), "name": rp.name, "size": r["size"], "inside": inside})
    return good, bad


SNAP_CAP = 6000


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
                if f.startswith(".") or f.rsplit(".", 1)[-1].lower() not in DELIVERABLE:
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
    return [r for r, v in now.items() if before.get(r) != v]


def _walk_names(root: Path, cap: int = 6000):
    n = 0
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in _SKIP_DIRS and not d.startswith(".")]
        for f in fn:
            n += 1
            if n > cap:
                return
            yield Path(dp) / f


def _exists_somewhere(name: str, root: Path, known: set) -> bool:
    """Is a file with this name or path on disk where a person would look: as given, in the folder (any depth), in
    Downloads or Desktop, or already verified this turn."""
    base = Path(name.replace("\\", "/")).name.lower()
    if base in known:
        return True
    p = _resolve(name, root)
    try:
        if p is not None and p.is_file() and p.stat().st_size > 0:
            return True
    except OSError:
        pass
    home = Path.home()
    for d in (home / "Downloads", home / "Desktop"):
        try:
            if (d / base).is_file():
                return True
        except OSError:
            pass
    try:
        for f in _walk_names(root):
            if f.name.lower() == base and f.stat().st_size > 0:
                return True
    except OSError:
        pass
    return False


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


def claims_missing(reply: str, root, made: list[dict], asked: str = "") -> list[str]:
    """Names the reply presents as made that are nowhere on disk. `made`: this turn's verified files; `asked`: the
    person's message this turn (a .txt or .json is checked only when it asked for one). A bare name with spaces
    ("Q3 Priorities - Team Meeting (2).pptx" in bold) is matched by its tail ("2).pptx"), so the words before it are
    tried too: the stress run "vague" was sent back twice for a deck that was on disk."""
    root = Path(root)
    known = {str(m.get("name", "")).lower() for m in made}
    try:
        out = []
        for nm, longer in _claims(reply):
            if _internal(nm) or (Path(nm).suffix.lower() in _WORKING_EXT and not _asked_for(nm, asked)):
                continue
            if _exists_somewhere(nm, root, known) or any(_exists_somewhere(c, root, known) for c in longer):
                continue
            shown = nm if _balanced(nm) else _named(nm, longer)
            if shown.lower() not in {x.lower() for x in out}:
                out.append(shown)
        return out
    except Exception:  # noqa: BLE001 - a check must never break a turn
        return []


def _named(nm: str, longer: list[str]) -> str:
    """The name to report for a fragment such as "3).pptx": the longest balanced candidate whose added words look like
    part of a name (capitalised, a number, a dash or a bracket), not the sentence's own words ("saved")."""
    best = nm
    for c in longer:
        added = c[: len(c) - len(nm)].split()
        if added and not re.match(r"^[A-Z0-9(\[&+\-\u2013]", added[0]):
            break
        if _balanced(c):
            best = c
    return best


def _balanced(name: str) -> bool:
    return name.count("(") == name.count(")") and name.count("[") == name.count("]")


# The app's own working files, never a deliverable: a long tool result is kept in <session>/tool-output/out_NNN_<tool>.txt
# (core/tools.py _cap). A reply that mentions them ("the outputs in out_001_mcp.txt") is not claiming a file was made:
# the owner's Edita log turn was told "I could not find a usable file for: out_001_mcp.txt ..." for ten of them.
# 0.0.34: a tool label may hold a hyphen ("web-fetch") and the counter can pass 999.
_INTERNAL_RX = re.compile(r"(?:^|[\\/])out_\d{3,}_[a-z0-9_.-]+\.txt$|(?:^|[\\/])tool-output[\\/]", re.I)
# a markdown escape the model wrote ("out\_001\_mcp.txt"), read as the plain character
_MD_ESCAPE = re.compile(r"\\([_*\[\]()#`~|<>-])")


def _claims(reply: str):
    """(name, longer names that end in it) for each file name a reply says it made. The longer ones take up to eight
    words before a bare name, nearest first: a file name with spaces that was not quoted."""
    text = _URL_RX.sub(" ", re.sub(r"```.*?```", " ", _MD_ESCAPE.sub(r"\1", str(reply or "")), flags=re.S))
    text = re.sub(r"\*\*|[\u201c\u201d]", '"', text).replace("\u2018", "'").replace("\u2019", "'")   # **bold**: a quote
    seen = set()
    for sent in re.split(r"(?<=[.!?:])\s+(?=[A-Z*\-\d])|\n+", text):
        if not _CLAIM_WORD.search(sent) or _NOT_A_CLAIM.search(sent):
            continue
        for m in _NAME_RX.finditer(sent):
            nm = re.sub(r"^[=#*>|:\s-]+", "", (m.group(1) or m.group(2) or "")).strip(" .,;")   # "=== deck.pptx ==="
            if not nm or nm.lower() in seen or _INTERNAL_RX.search(nm):
                continue
            seen.add(nm.lower())
            longer = []
            if m.group(2):
                words = sent[:m.start(2)].rstrip().split(" ")
                for k in range(1, min(8, len(words)) + 1):
                    pre = " ".join(words[-k:]).strip()
                    if pre:
                        longer.append((pre + " " + nm) if sent[m.start(2) - 1:m.start(2)] == " " else (pre + nm))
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
