"""The encoding of a text file, so an edit writes it back the way the person's program saved it.

Excel's "CSV" is Windows-1252, or Windows-1256 on an Arabic computer, and its "Unicode text" is UTF-16. Read as UTF-8
they show broken letters, and new words written as UTF-8 left two encodings in one file."""
from __future__ import annotations

import re

UTF8_BOM = b"\xef\xbb\xbf"
_BOMS = ((b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be"))
_ARABIC_1256 = re.compile(rb"[\xc0-\xd6\xd8-\xdf\xe1\xe3-\xe6\xec\xed\xf0-\xf3\xf5\xf6\xf8\xfa\x81\x8d\x8e\x90]+")
_HIGH = re.compile(rb"[\x80-\xff]")
_HIGH_RUN = re.compile(rb"[\x80-\xff]{2,}")
_MULTI = re.compile(rb"[\xc2-\xdf][\x80-\xbf]|[\xe0-\xef][\x80-\xbf]{2}|[\xf0-\xf4][\x80-\xbf]{3}")


def detect(raw: bytes) -> str:
    """"utf-8", "utf-16-le", "utf-16-be", "cp1252" or "cp1256". A file that is mostly good UTF-8 with a few bad bytes
    is UTF-8: those bytes are kept as they are."""
    if raw.startswith(UTF8_BOM) or raw.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
        return "utf-8"
    for bom, enc in _BOMS:
        if raw.startswith(bom):
            return enc
    try:
        raw.decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError:
        pass
    high = len(_HIGH.findall(raw))
    if b"\0" in raw[:8192] or sum(map(len, _MULTI.findall(raw))) * 2 > high:
        return "utf-8"
    runs = _HIGH_RUN.findall(raw)
    in_runs = sum(map(len, runs))
    if in_runs * 2 > high:                       # words of letters outside ASCII: Arabic, or a script not known here
        arabic = sum(len(x) for r in runs for x in _ARABIC_1256.findall(r))
        return "cp1256" if arabic >= 0.9 * in_runs else "utf-8"
    try:
        raw.decode("cp1252")
        return "cp1252"
    except UnicodeDecodeError:
        return "utf-8"


def decode(raw: bytes) -> tuple[str, bool | str]:
    """(text without its mark, the mark: False for plain UTF-8, True for UTF-8 with a BOM, else the encoding's name)."""
    enc = detect(raw)
    if enc == "utf-8":
        bom = raw.startswith(UTF8_BOM)
        return raw[3 if bom else 0:].decode("utf-8", "surrogateescape"), bom
    body = raw[2:] if enc.startswith("utf-16") else raw
    try:
        return body.decode(enc), enc
    except UnicodeDecodeError:                   # an odd last byte: left as bytes, never dropped
        return raw.decode("utf-8", "surrogateescape"), False


def encode(text: str, mark: bool | str = False, start: bool = True) -> bytes:
    """The text as the file's bytes; `start`: with the byte-order mark the file begins with. A letter the file's old
    encoding does not have (Arabic in a Windows-1252 CSV) turns the whole file to UTF-8 with a BOM, which Excel reads."""
    if isinstance(mark, str):
        try:
            body = text.encode(mark)
            return (next((b for b, e in _BOMS if e == mark), b"") if start else b"") + body
        except UnicodeEncodeError:
            if not start:
                raise
            return UTF8_BOM + text.encode("utf-8", "surrogateescape")
    return (UTF8_BOM if mark and start else b"") + text.encode("utf-8", "surrogateescape")


def keep_endings(text: str, was: str) -> str:
    """`text` (plain \\n) with the ending each line had in `was`, for a file that mixes the two; new lines take the
    ending of the line before them."""
    import difflib
    old = was.split("\n")
    a = [ln.removesuffix("\r") for ln in old]
    b = text.replace("\r\n", "\n").split("\n")
    crlf = [ln.endswith("\r") for ln in old]
    out = [False] * len(b)
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        for k in range(j2 - j1):
            i = i1 + k if tag != "insert" and i1 + k < i2 else max(0, min(i2, len(old)) - 1)
            out[j1 + k] = crlf[i]
    return "".join(ln + ("" if i == len(b) - 1 else "\r\n" if out[i] else "\n") for i, ln in enumerate(b))
