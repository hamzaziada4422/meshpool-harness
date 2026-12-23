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


def listed(folder, part: str) -> str:
    """The name in this folder that `part` means; `part` itself when there is none."""
    there = os.path.lexists(os.path.join(folder, part))
    if there if not CASELESS else (not there and part.isascii()):
        return part                              # found as typed, or nothing here can match it
    try:
        names = os.listdir(folder)
    except OSError:
        return part
    if part in names:
        return part
    want = same(part)
    for n in names:
        if same(n) == want:
            return n
    if there:                                    # the disk found it: only the case differs
        want = fold(part)
        for n in names:
            if fold(n) == want:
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


_DATALESS = 0x40000000                           # macOS SF_DATALESS: iCloud Drive and other cloud folders
_RECALL = 0x00400000 | 0x00040000 | 0x00001000   # Windows: recall on data access, recall on open, offline (OneDrive)


def online_only(st) -> bool:
    """`st` (a stat result) is of a file whose contents are only in the cloud: reading it downloads it."""
    return bool(getattr(st, "st_flags", 0) & _DATALESS or getattr(st, "st_file_attributes", 0) & _RECALL)


def placeholder_of(name: str) -> str:
    """The file that ".Report.pages.icloud" stands for ("Report.pages"), else "": how macOS before 14 shows a file of
    iCloud Drive that is not on this computer."""
    return name[1:-7] if name.startswith(".") and name.endswith(".icloud") and len(name) > 8 else ""


def mac_litter(name: str) -> bool:
    """Metadata a Mac writes beside a person's files, on shared and USB disks and in zips: "._Q3.docx" (binary, and it
    looks like a second, damaged Q3.docx), .DS_Store, __MACOSX. Never one of their files."""
    return name.startswith("._") or name in (".DS_Store", "__MACOSX", ".localized", "Icon\r")


_PACKAGES = {".pages": "Pages document", ".numbers": "Numbers spreadsheet", ".key": "Keynote presentation",
             ".rtfd": "rich text document", ".app": "Mac app", ".photoslibrary": "Photos library", ".fcpbundle": "Final Cut "
             "library", ".band": "GarageBand project", ".logicx": "Logic project"}


def package(name) -> str:
    """What Finder calls a folder with this name, which it shows as one file ("Pages document"), else ""."""
    return _PACKAGES.get(os.path.splitext(str(name))[1].lower(), "")
