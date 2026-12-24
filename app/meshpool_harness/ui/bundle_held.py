"""What a zip really holds, held against the files of its chat: facts for its card, never a change to the zip itself.

A weak model asked to "zip these" often packs the whole folder, and the person sends that on. So the card names what the
chat did not make, and what is hidden or can hold a key stays out of what the card hands over. Which files are the
chat's is bundle_api.py's; the rules are in tests/test_bundle.py."""
from __future__ import annotations

import io
import os
import re
import zipfile
import zlib
from pathlib import Path

from meshpool_harness import bundle as B

_NAMED = 300                                         # names of one kind that a card gets, at most
_BIG = 2_000_000_000                                 # more than this is not read through to see whether it is whole
_KEYS = re.compile(r"\.(?:pem|p12|pfx|ppk|jks|keystore|kdbx|env)$|^id_(?:rsa|dsa|ecdsa|ed25519)$|^kubeconfig$|"
                   r"^credentials$|^(?:credentials|secrets?|service[-_]?account[\w-]*)\.(?:json|ya?ml|toml|ini)$", re.I)
_KEY_TEXT = re.compile(rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY")


def name_of(i: zipfile.ZipInfo) -> str:
    """The name of an entry. Some tools write an Arabic name without saying that it is UTF-8."""
    if not i.flag_bits & 0x800 and not i.orig_filename.isascii():
        try:
            return i.orig_filename.encode("cp437").decode("utf-8").replace("\\", "/")
        except UnicodeError:
            pass
    return i.filename


def base(name: str) -> str:
    return B.fold(re.split(r"[\\/]", str(name))[-1])


def _private(z: zipfile.ZipFile, i: zipfile.ZipInfo, deep: int = 0) -> bool:
    """Hidden, or a file that holds a key: by its name, by its first lines, or in a zip inside the zip."""
    parts = [p for p in re.split(r"[\\/]", name_of(i)) if p not in ("", ".", "..")]
    if any(p.startswith(".") or p == "__MACOSX" for p in parts) or (parts and _KEYS.search(parts[-1])):
        return True
    if i.flag_bits & 1:                              # under a password: only its name can be read
        return parts[-1].lower().endswith(".key") if parts else False
    try:
        with z.open(i) as f:
            head = f.read(4096)
        if parts and parts[-1].lower().endswith(".key"):
            return not head.startswith(b"PK")        # a Keynote file is a zip, a key is not
        if _KEY_TEXT.search(head):
            return True
        if head.startswith(b"PK") and i.filename.lower().endswith(".zip") and i.file_size < 100_000_000 and deep < 3:
            with zipfile.ZipFile(io.BytesIO(z.read(i))) as inner:
                return any(_private(inner, x, deep + 1) for x in inner.infolist() if not x.is_dir())
    except (OSError, ValueError, RuntimeError, NotImplementedError, EOFError, zipfile.BadZipFile, zlib.error):
        pass
    return False


def look(path) -> dict:
    """{state: "" | "empty" | "broken" | "unread", rows: [(name, size, crc, under a password, private)]}."""
    try:
        if not Path(path).stat().st_size:
            return {"state": "empty", "rows": []}
        with zipfile.ZipFile(path) as z:
            got = [i for i in z.infolist() if not i.is_dir()]
            if not got:
                return {"state": "empty", "rows": []}
            try:
                if not any(i.flag_bits & 1 for i in got) and sum(i.file_size for i in got) < _BIG and z.testzip() is not None:
                    return {"state": "broken", "rows": []}
            except NotImplementedError:              # packed in a way Python cannot open; other programs can
                pass
            return {"state": "", "rows": [(name_of(i), i.file_size, i.CRC, bool(i.flag_bits & 1), _private(z, i)) for i in got]}
    except (zipfile.BadZipFile, zlib.error, EOFError, ValueError, RuntimeError):
        return {"state": "broken", "rows": []}
    except OSError:
        return {"state": "unread", "rows": []}


def _crc(p: Path) -> int:
    n = 0
    with open(p, "rb") as f:
        while data := f.read(1 << 20):
            n = zlib.crc32(data, n)
    return n


def check(path, ours, before=()) -> dict:
    """What the card of a zip says: {count, state, other, differs, hidden, known}. ours: (source, name) of every file the
    chat made or was given. before: the names of the files in the folder when the reply began.
    other: what is none of ours. known: all of those were in the folder before, so this chat did not make them.
    differs: a file of ours under its own name, with other contents (made again after it was packed)."""
    got = look(path)
    out = {"count": len(got["rows"]), "state": got["state"], "other": [], "differs": [], "hidden": [], "known": False}
    sizes, marks, names = {r[1] for r in got["rows"]}, set(), {}
    for src, name in ours:
        key = base(name)
        names.setdefault(key, False)
        try:
            size = Path(src).stat().st_size if Path(src).is_file() else -1
            names[key] = names[key] or size >= 0
            if size in sizes:
                marks.add((size, _crc(Path(src))))
        except OSError:
            continue
    mine = {B.fold(name) for _, name in ours}
    theirs = {B.fold(n) for n in before} - mine
    for name, size, crc, locked, private in got["rows"]:
        if private:
            out["hidden"].append(name)
        elif (size, crc) in marks or (locked and base(name) in names):
            continue
        elif base(name) in names and B.fold(name) not in theirs and base(name) != base(path):
            if names[base(name)]:                    # a file that is no longer there cannot be compared
                out["differs"].append(name)
        else:
            out["other"].append(name)
    out["known"] = bool(out["other"]) and {base(n) for n in out["other"]} <= {base(n) for n in theirs}
    return out


def for_card(c: dict) -> dict:
    """The check without what is empty, and with no more names than a card can use."""
    out = {k: v[:_NAMED] if isinstance(v, list) else v for k, v in c.items() if v or k == "count"}
    return {**out, **({"others": len(c["other"])} if c["other"] else {}), **({"hiddens": len(c["hidden"])} if c["hidden"] else {})}


def without(src, dst) -> dict:
    """The zip again, without what is hidden or holds a key. Returns {count, left_out}. The zip itself stays as it is."""
    dst = Path(dst)
    tmp, n, left = dst.parent / f".meshpool-{dst.name}.part", 0, []
    try:
        with zipfile.ZipFile(src) as a, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
            for i in a.infolist():
                if i.is_dir():
                    continue
                if _private(a, i):
                    left.append({"name": name_of(i), "why": "hidden"})
                    continue
                new = zipfile.ZipInfo(name_of(i), i.date_time)
                new.compress_type, new.external_attr = i.compress_type, i.external_attr
                with a.open(i) as f, z.open(new, "w", force_zip64=i.file_size > 1 << 30) as out:
                    while data := f.read(1 << 20):
                        out.write(data)
                n += 1
        if n:
            os.replace(tmp, dst)
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
    return {"count": n, "left_out": left}
