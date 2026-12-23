"""One file, several spellings: names compared the way the disk holds them.

A file name can be written in two Unicode forms that look the same: composed ("\u00e9", what models and browsers type) and
decomposed ("e" and an accent, what macOS programs, zips made on a Mac and many cloud folders write). Arabic letters
with a hamza or a madda and every Korean syllable have both forms too. A Mac also ignores upper and lower case. The
look-up then finds the file (macOS) or does not (Windows, Linux), and the text of the two names differs everywhere:
one file got two cards, a search did not find it, Undo put back half of a turn, and a file was written twice.

- ``real(path, *roots)``: the resolved path, each part spelled as the folder lists it. Every place that takes a path
  from a model or the page goes through it, so one file has one name from there on.
- ``same(name)`` and ``fold(name)``: a key to compare names by, without and with upper and lower case.
- ``online_only(st)``: the file is in the cloud and not on this computer (iCloud Drive, OneDrive): reading it downloads
  it, so searches and folder scans leave its contents alone."""
from __future__ import annotations

import os
import sys
import time
import unicodedata
from pathlib import Path

CASELESS = sys.platform == "darwin"       # the disk finds a name in any case and form, and resolve() does not correct it


def same(name) -> str:
    s = str(name)
    return s if s.isascii() else unicodedata.normalize("NFC", s)


def fold(name) -> str:
    """A key for names that a person would call the same, in upper or lower case. Never for a path that is opened."""
    s = str(name)
    return s.lower() if s.isascii() else unicodedata.normalize("NFC", unicodedata.normalize("NFC", s).casefold())


_NAMES: dict = {}                    # folder -> (its stamp, may it have changed since in the same tick, names, keys)


def _names(folder: str, fresh: bool = False) -> tuple | None:
    """({names}, {name in one form: name}, {name in one form and case: name}) of a folder, kept while its modified time is the same. A path check on a Mac asks for each
    folder on the way, and listing them all for every check made it 60 times slower."""
    try:
        st = os.stat(folder)
        stamp = (st.st_mtime_ns, st.st_ino, st.st_dev)
        hit = _NAMES.get(folder)
        if hit and hit[0] == stamp and not (fresh and hit[1]):
            return hit[2]
        listing = os.listdir(folder)
    except OSError:
        return None
    forms: dict = {}
    folds: dict = {}
    for n in listing:
        forms.setdefault(same(n), n)
        if CASELESS:
            folds.setdefault(fold(n), n)
    out = (frozenset(listing), forms, folds)
    if len(_NAMES) > 256:
        _NAMES.clear()
    _NAMES[folder] = (stamp, time.time_ns() - st.st_mtime_ns < 2_500_000_000, out)
    return out


def listed(folder, part: str) -> str:
    """The name in this folder that `part` means; `part` itself when there is none."""
    folder = str(folder)
    there = os.path.lexists(os.path.join(folder, part))
    if there if not CASELESS else (not there and part.isascii()):
        return part                              # found as typed, or nothing here can match it
    for fresh in (False, True):                  # a change in the same tick of the clock: looked up once more
        got = _names(folder, fresh)
        if got is None:
            return part
        names, forms, folds = got
        if part in names:
            return part
        n = forms.get(same(part)) or (folds.get(fold(part)) if there else None)
        if n is not None and os.path.lexists(os.path.join(folder, n)):
            return n
    return part


def _one_folder(typed, known) -> bool:
    """Not two folders that differ only in case or form (a case-sensitive disk)."""
    try:
        return os.path.samefile(typed, known)
    except OSError:                              # the typed one is not there: it can only mean the known one
        return True


_DATA = ("/", "System", "Volumes", "Data")        # macOS: the same folders again (/System/Volumes/Data/Users is /Users)


def spelled(path: Path, roots=()) -> Path:
    """An absolute path in the disk's spelling, links not followed."""
    if CASELESS and len(path.parts) > 4 and tuple(fold(x) for x in path.parts[:4]) == tuple(fold(x) for x in _DATA) and \
            os.path.lexists(os.path.join("/", path.parts[4])):
        path = Path("/", *path.parts[4:])
    if str(path).isascii() and not CASELESS:
        return path
    key = fold if CASELESS else same
    parts = path.parts
    for r in roots:                              # a folder already known keeps the spelling the app uses for it
        rp = Path(r).parts
        if len(parts) >= len(rp) and [key(x) for x in parts[:len(rp)]] == [key(x) for x in rp] and \
                (parts[:len(rp)] == rp or _one_folder(Path(*parts[:len(rp)]), r)):
            cur, rest = Path(*rp), parts[len(rp):]
            break
    else:
        cur, rest = Path(path.anchor), parts[1:] if path.anchor else parts
    for i, part in enumerate(rest):
        name = listed(str(cur), part)
        cur = cur / name
        if name == part and not os.path.lexists(cur):
            return cur.joinpath(*rest[i + 1:])   # nothing below a name that does not exist
    return cur


def real(path, *roots) -> Path:
    """path resolved (links followed), spelled as the disk spells it. `roots`: folders whose own spelling is kept (the
    project as the app knows it). A name that is not there stays as given, below the folders that are."""
    p = Path(os.path.realpath(path))
    for _ in range(4):                           # a name found under its other spelling can be a link: follow it too
        q = spelled(p, roots)
        if str(q) == str(p):
            break
        p = Path(os.path.realpath(q))
    return p


def realpath(path) -> str:
    """os.path.realpath, in the disk's own spelling: for a check of where a path is (the home folder, the project)."""
    return str(real(path))


def made_paths(paths) -> set[str]:
    """Where the files a chat made are, links followed, each under exactly the name it was made with. Never through
    real(): a made file that is gone would then stand for the person's file with a look-alike name."""
    return {os.path.realpath(str(p)) for p in paths or ()}


_DATALESS = 0x40000000                           # macOS SF_DATALESS: iCloud Drive and other cloud folders
_RECALL = 0x00400000 | 0x00040000 | 0x00001000   # Windows: recall on data access, recall on open, offline (OneDrive)


def online_only(st) -> bool:
    """`st` (a stat result) is of a file whose contents are only in the cloud: reading it downloads it."""
    return bool(getattr(st, "st_flags", 0) & _DATALESS or getattr(st, "st_file_attributes", 0) & _RECALL)


_STATX: list = []


def born(path) -> float | None:
    """When the file was made on this disk (a rename and an edit in place keep it), or None where that is not known."""
    try:
        st = os.lstat(path)
        t = getattr(st, "st_birthtime", None)
        if t is not None or not sys.platform.startswith("linux"):
            return t if t is not None else st.st_ctime if os.name == "nt" else None
        import ctypes                            # Python's stat leaves it out on Linux: glibc's statx has it
        import struct
        if not _STATX:
            _STATX.append(getattr(ctypes.CDLL(None, use_errno=True), "statx", None))
        buf = ctypes.create_string_buffer(256)
        if _STATX[0] is None or _STATX[0](-100, os.fsencode(path), 0x100, 0x800, buf):       # AT_FDCWD, no link, BTIME
            return None
        if not struct.unpack_from("I", buf, 0)[0] & 0x800:
            return None
        sec, ns = struct.unpack_from("qI", buf, 80)
        return sec + ns / 1e9 if sec > 0 else None
    except (OSError, ValueError, AttributeError):
        return None


def placeholder_of(name: str) -> str:
    """The file that ".Report.pages.icloud" stands for ("Report.pages"), else "": how macOS before 14 shows a file of
    iCloud Drive that is not on this computer."""
    return name[1:-7] if name.startswith(".") and name.endswith(".icloud") and len(name) > 8 else ""


def mac_litter(name: str) -> bool:
    """Metadata a Mac writes beside a person's files, on shared and USB disks and in zips: "._Q3.docx" (binary, and it
    looks like a second, damaged Q3.docx), .DS_Store, __MACOSX. Never one of their files."""
    return name.startswith("._") or name in (".DS_Store", "__MACOSX", ".localized", "Icon\r")


_PACKAGES = {".pages": "Pages document", ".numbers": "Numbers spreadsheet", ".key": "Keynote presentation",
             ".rtfd": "rich text document", ".app": "Mac app", ".band": "GarageBand project", ".logicx": "Logic project"}
_INSIDE = {".rtfd": ("TXT.rtf",), ".app": ("Contents/Info.plist",), ".band": ("projectData",),
           ".logicx": ("Resources/ProjectInformation.plist",)}
_IWORK = ("Index.zip", "Index", "index.xml", "index.xml.gz", "index.apxl", "index.apxl.gz")


def package(path) -> str:
    """What Finder calls this folder, which it shows as one file ("Pages document"), else "". By what is in it: a web
    shop someone keeps in "shop.app" is a folder like any other, and its files are theirs."""
    ext = os.path.splitext(str(path))[1].lower()
    if ext not in _PACKAGES or not any(os.path.exists(os.path.join(path, n)) for n in _INSIDE.get(ext, _IWORK)):
        return ""
    return _PACKAGES[ext]
