"""What a zip the model made really holds, and what in it is not the chat's: a hidden file (a key in .env), or a file that
was in the person's folder before. A weak model asked to "zip these" often packs the whole folder, and the person sends
that on. bundle_api.py says which files are meant; tests/test_bundle_versions.py holds the rules."""
from __future__ import annotations

import os
import re
import zipfile
import zlib
from pathlib import Path

from meshpool_harness import bundle as B
from meshpool_harness.core import deliver as DL

_CAP = 20_000
_FOLDER = re.compile(r"\b(?:folder|directory|project|repo(?:sitory)?|codebase|backup)\b|مجلد(?! مضغوط)|المشروع", re.I)


def rows(path) -> list | None:
    """What a zip holds: [(name, size, crc)], or None when it does not open or is not whole."""
    try:
        with zipfile.ZipFile(path) as z:
            got = [i for i in z.infolist() if not i.is_dir()]
            if sum(i.file_size for i in got) > 2_000_000_000 or z.testzip() is not None:
                return None
            if any(not i.flag_bits & 0x800 and not i.orig_filename.isascii() for i in got):
                return None                          # names that arrive as noise on Windows
            return [(i.filename, i.file_size, i.CRC) for i in got]
    except (OSError, ValueError, RuntimeError, NotImplementedError, zipfile.BadZipFile, zlib.error):
        return None


def crc(p: Path) -> int:
    n = 0
    with open(p, "rb") as f:
        while data := f.read(1 << 20):
            n = zlib.crc32(data, n)
    return n


def hidden(name: str) -> bool:
    parts = [p for p in re.split(r"[\\/]", name) if p not in ("", ".", "..")]
    return any(p.startswith(".") or p == "__MACOSX" for p in parts)


def _marks(files) -> set:
    """(size, crc) of each file that can be read."""
    out = set()
    for p in files:
        try:
            if Path(p).is_file():
                out.add((Path(p).stat().st_size, crc(Path(p))))
        except OSError:
            continue
    return out


def holds(path, items: list, also) -> int:
    """How many files a zip has when it is just what was asked for: every one of the items is in it, byte for byte, and
    beside them only what may be there too (also: other files of the chat). Else 0."""
    got = rows(path)
    if not got or any(hidden(n) for n, _, _ in got):
        return 0
    have = [(s, c) for _, s, c in got]
    try:
        for src, _, _ in items:
            size = Path(src).stat().st_size
            if size not in {s for s, _ in have} or (x := (size, crc(Path(src)))) not in have:
                return 0
            have.remove(x)
    except OSError:
        return 0
    return len(got) if not have or set(have) <= _marks(also) | _marks(i[0] for i in items) else 0


def _in_folder(root: Path, sizes: set) -> tuple[dict, set]:
    """({(size, crc): path} of the files in the folder that have one of these sizes, the names at its top)."""
    out, top, n = {}, set(), 0
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in DL._SKIP_DIRS and not d.startswith(".")]
        for f in fn:
            n += 1
            if n > _CAP:
                return out, top
            p = Path(dp) / f
            try:
                size = p.lstat().st_size
                if Path(dp) == root and not f.startswith("."):
                    top.add((f, size))
                if size in sizes and p.is_file():
                    out.setdefault((size, crc(p)), p.relative_to(root).as_posix())
            except OSError:
                continue
    return out, top


def private(path, ours, root: Path, text: str, understood: bool, meant) -> list[str]:
    """The entries of a zip the model made that are not the chat's and that the message does not speak of. ours: every file
    the chat made or was given. meant(name): does a word of the message fit this file? Only for a zip that holds files of
    the chat: any other is one the person asked for out of their own files."""
    got = rows(path) or []
    known = _marks(ours)
    if not any((s, c) in known for _, s, c in got) or _FOLDER.search(B._INTO_ZIP.sub(" ", B._plain(text))):
        return []
    said = B._plain(text).casefold()
    out = [n for n, _, _ in got if hidden(n) and B._plain(os.path.basename(n)).casefold() not in said]
    rest = [(n, s, c) for n, s, c in got if (s, c) not in known and n not in out]
    if not rest:
        return out
    disk, top = _in_folder(root, {s for _, s, _ in rest})
    theirs = [n for n, s, c in rest if (s, c) in disk and not meant(os.path.basename(disk[(s, c)]))]
    if not understood:
        # a word nobody could place may stand for one of these files. Not when all of the folder went in
        have, skip = {(re.split(r"[\\/]", n)[-1], s) for n, s, _ in got}, os.path.basename(str(path))
        if any(x not in have for x in top if x[0] != skip):
            theirs = []
    return out + theirs


def without(src, dst, drop) -> dict:
    """The zip again without these entries. Returns {path, count}; raises OSError."""
    dst = Path(dst)
    tmp, n, drop = dst.parent / f".meshpool-{dst.name}.part", 0, set(drop)
    try:
        with zipfile.ZipFile(src) as a, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
            for i in a.infolist():
                if i.filename in drop or i.is_dir():
                    continue
                new = zipfile.ZipInfo(i.filename, i.date_time)
                new.compress_type, new.external_attr = i.compress_type, i.external_attr
                with a.open(i) as f, z.open(new, "w", force_zip64=i.file_size > 1 << 30) as out:
                    while data := f.read(1 << 20):
                        out.write(data)
                n += 1
        os.replace(tmp, dst)
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
    return {"path": str(dst), "count": n}
