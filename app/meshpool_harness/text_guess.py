"""How sure the guess of an old text encoding is (docread.encoding_of). A file in Windows-1252 or Windows-1256 does not
say so, and Russian, Czech or Japanese in an old encoding is read as one of them, as nonsense. Writing such text back in
UTF-8 would destroy its letters, so core/tools.py asks here first. Each check errs towards "not sure", which costs a
note in the tool's answer and never a letter.
"""
from __future__ import annotations

import re

_ARABIC_WORD = re.compile("[\u0620-\u064a]{2,}")
_AL = re.compile("[\u0648\u0628\u0641\u0643]?\u0627\u0644")     # al-, wal-, bil-: no other encoding gives these letters
_UTF8 = re.compile(rb"[\xc2-\xdf][\x80-\xbf]|[\xe0-\xef][\x80-\xbf]{2}|[\xf0-\xf4][\x80-\xbf]{3}")
_WORD = re.compile(r"[^\W\d_]+")
_CODING = re.compile(r"^[ \t\f]*#.*?coding[:=][ \t]*([-\w.]+)")
_SAID = re.compile(r"""^\s*<\?xml[^>]{0,200}?encoding\s*=\s*["']([\w.:-]+)|<meta[^>]{0,200}?charset\s*=\s*["']?([\w.:-]+)|"""
                   r"""^\s*@charset\s+"([\w.:-]+)""", re.I)


def certain(enc: str, text: str) -> bool:
    """The file is in enc beyond doubt: text (all of the file, read that way) could be nothing else. True for an
    encoding that is never guessed (a byte-order mark or the page itself names it)."""
    if enc == "cp1252":
        return False
    if enc != "cp1256":
        return True
    words = _ARABIC_WORD.findall(text)
    if sum(map(len, words)) < 20:
        return False
    with_al = sum(bool(_AL.match(w)) for w in words)
    in_iso = {w for w in words if w.startswith("\u0627\u0646")}        # the al- of ISO-8859-6 is read as an-
    return with_al * 10 >= len(words) and len({w for w in words if _AL.match(w)}) >= max(2, 2 * len(in_iso))


def plausible(enc: str, text: str) -> bool:
    """text reads as real words in enc, so a person or a model who sends it back means those letters."""
    if enc not in ("cp1252", "cp1256"):
        return True
    try:                                                # characters an earlier change added as UTF-8 say nothing here
        text = _UTF8.sub(b" ", text.encode(enc)).decode(enc)
    except UnicodeError:
        pass
    if enc == "cp1256":
        return any(_AL.match(w) for w in _ARABIC_WORD.findall(text))
    return _western(text)


def _western(text: str) -> bool:
    """French, German, Spanish and the like: accented letters stand alone inside words of plain letters."""
    if re.search(r"[^\W\d_][^\w\s\x00-\x7f\u2019\u2013\u2014\u2026\u00b7\u00a0][^\W\d_]|\u0192", text):
        return False                                    # a sign inside a word: a DOS code page, Polish, Japanese
    if re.search(r"[a-z\u00df-\u00ff][\u00b2\u00b3\u00b9\u00bc-\u00be][a-z\u00df-\u00ff]|[a-z\u00df-\u00ff][\u00c0-\u00de\u0152\u0160\u0178\u017d]", text):
        return False                                    # a capital after a small letter: a Mac encoding
    if re.search(r"[\u00ec\u00f2](?=[^\W\d_])", text) or ("\u00f8" in text and re.search("[\u00e1\u00ed\u00f9\u00fd]", text)):
        return False                                    # Czech
    if re.search(r"\u00f5(?!e)", text) and re.search("[\u00e1\u00e9\u00ed\u00f3\u00fa]", text):
        return False                                    # Hungarian
    if re.search(r"[\u00aa\u00ba][^\W\d_]", text):
        return False                                    # Romanian
    if re.search("[\u00f0\u00fe\u00fd\u00d0\u00de\u00dd]", text) and not re.search("[\u00e1\u00ed\u00e6]", text):
        return False                                    # Turkish
    odd = [w for w in _WORD.findall(text) if not w.isascii()]
    if any(len(w) > 1 and w.lower() != "\u00fe\u00fa" and not re.search("[A-Za-z]", w) or re.search(r"[^\x00-\x7f]{3}", w) for w in odd):
        return False                                    # a word of nothing else: Russian, Greek, Hebrew, Chinese
    signs = re.sub(r"[\x00-\x7f\w\u2018\u2019\u201c\u201d\u2013\u2014\u2026\u00ab\u00bb\u00a9\u00ae\u2122\u00b0\u00a7\u00a0\u20ac]", "", text)
    alone = "\u00e9\u00c9\u00e4\u00c4\u00f6\u00d6\u00fc\u00dc\u00df"         # as a string in code; in Russian these never stand alone
    return any(len(w) > 1 for w in odd) or (all(w in alone for w in odd) and not signs)


def says_utf8(text: str, name: str) -> bool | None:
    """The text names its own encoding (a Python coding line, an XML or HTML head): whether that is UTF-8. None when it
    names none. Python reads a script without such a line as UTF-8."""
    low = str(name).lower()
    if low.endswith((".py", ".pyw")):
        said = next((m.group(1) for ln in text.splitlines()[:2] if (m := _CODING.match(ln))), None)
    else:
        m = _SAID.search(text[:2048])
        said = m and next(g for g in m.groups() if g)
    return None if not said else said.lower().replace("_", "-") in ("utf-8", "utf8", "utf-8-sig")
