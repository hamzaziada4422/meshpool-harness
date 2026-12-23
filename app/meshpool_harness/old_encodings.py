"""Which old encoding were these bytes in? The new text of the file is the witness (shell_encodings.check asks here).

Sister encodings (Windows-1250 and ISO-8859-2, Windows-1252 and ISO-8859-15) differ in a few letters only, so "most of its
words fit" proves nothing. An encoding is accepted when the lines nobody touched come out letter for letter, and it is
not given at all when two of them fit and would write the new text differently.
"""
from __future__ import annotations

import codecs
import re
import unicodedata
from functools import lru_cache

SAMPLE = 20_000                 # this much of the lines with letters outside plain English, and one line for each other sign
CANDIDATES = (
    "cp1252", "cp1256", "cp1251", "cp1250", "cp1253", "cp1254", "cp1255", "cp1257", "cp1258", "cp874", "gb18030", "big5", "cp932",
    "cp949", "euc_jp", "iso8859-2", "iso8859-15", "iso8859-7", "iso8859-9", "iso8859-5", "iso8859-6", "iso8859-8", "iso8859-13",
    "iso8859-3", "iso8859-4", "iso8859-10", "iso8859-14", "iso8859-16", "koi8-r", "koi8-u", "cp866", "cp850", "cp852", "cp437", "cp720",
    "cp737", "cp775", "cp855", "cp857", "cp858", "cp862", "mac-roman", "mac-latin2", "mac-cyrillic", "mac-greek", "mac-turkish", "latin-1")
WIDE_LETTERS = {"gb18030", "gbk", "gb2312", "big5", "big5hkscs", "cp950", "cp932", "shift_jis", "cp949", "euc_kr", "euc_jp", "johab", "hz",
                "cp874", "tis-620", "iso8859-11"}       # their ordinary text holds bytes that look like UTF-8 by chance
_RARE = {"iso8859-3", "iso8859-4", "iso8859-10", "iso8859-14", "iso8859-16", "mac-greek", "mac-turkish"}       # no doubt because of these
_SAME = {"gbk": "gb18030", "gb2312": "gb18030", "shift_jis": "cp932", "euc_kr": "cp949", "iso8859-1": "cp1252", "tis-620": "cp874",
         "iso8859-11": "cp874", "cp950": "big5"}
_NAMED = re.compile(r"(?<![\w.])(?:(?:windows|cp|iso|ibm|euc|koi8|mac|latin|tis|big|shift|x-sjis|ms)[-_]?[\w-]{1,12}|gbk|gb[-_]?\d{4,5}|sjis)", re.I)
_LETTERS = re.compile(r"[^\W\d_]+")
_SIGN_INSIDE = re.compile(r"[^\W\d_]([^\w\s\x00-\x7f\u2019\u2010-\u2015\u2026\u00b7\u00a0\u00ad\u200b-\u200f\u3000-\u303f\uff00-\uff65])+[^\W\d_]")
_EAST = {"CJK", "HIRAGANA", "KATAKANA", "HANGUL", "FULLWIDTH", "KATAKANA-HIRAGANA", "IDEOGRAPHIC"}


@lru_cache(maxsize=20_000)
def _script(c: str) -> str:
    name = unicodedata.name(c, "NONE").split()[0]
    return "EAST" if name in _EAST else "" if name == "MODIFIER" else name


def real_words(text: str) -> bool:
    """The words with letters outside plain English look like a language: one script in a word, small letters after a
    capital, no sign inside. Text read in a wrong encoding mostly is not like that."""
    parts = [w for w in set(text[:10 * SAMPLE].split()) if not w.isascii()][:3000]
    good = bad = 0
    for part in parts:
        bad += any(not unicodedata.category(c).startswith("M") for c in _SIGN_INSIDE.findall(part)) or bool(re.search("[\x80-\x9f\ufffd]", part))
        for w in _LETTERS.findall(part):
            if w.isascii() or len(w) < 2:
                continue
            scripts = {_script(c) for c in w} - {""}
            ok = len(scripts) == 1 and not scripts & {"HALFWIDTH", "NONE"} and (w == w.lower() or w == w.upper() or w == w.capitalize())
            if ok and scripts == {"LATIN"} and len(w) > 4 and not re.search("[A-Za-z]", w):
                ok = False                              # five accented letters and no plain one: Russian read as Latin
            good, bad = good + ok, bad + (not ok)
    return good > 0 and bad * 5 <= good


def named_in(cmd: str) -> set[str]:
    """The old encodings a command speaks of."""
    out = set()
    for word in set(_NAMED.findall(cmd)):
        try:
            name = codecs.lookup(word.replace("windows-", "cp") if word.lower().startswith("windows-") else word).name
        except (LookupError, UnicodeError, ValueError):
            continue
        out.add(_SAME.get(name, name))
    return out


# ---- old lines and new lines ----------------------------------------------------------------------------------------------
_HIGH = bytes(range(128, 256))
_NO_ASCII = re.compile(r"[^\x00-\x7f]+")
_BLANK = re.compile("[\t\x0b\x0c ]+")                    # not the no-break space: in a DOS encoding its byte is a letter


class Pairs:
    """The old lines that are not plain English, as bytes, each with the new line that stands in its place ("" when no
    line does)."""

    def __init__(self, raw: bytes, text: str):
        old = [ln.rstrip(b"\r") for ln in raw.split(b"\n")]
        new = [ln.rstrip("\r") for ln in text.split("\n")]
        self.new = {ln for ln in new if not ln.isascii()}
        by: dict[bytes, str | None] = {}
        for ln in self.new:                             # a line is known again by what is plain English in it
            key = _NO_ASCII.sub("", ln).encode()
            by[key] = None if key in by else ln
        same = len(old) == len(new)
        self.all, seen = [], set()
        for i, ln in enumerate(old):
            if ln.isascii() or ln in seen:
                continue
            seen.add(ln)
            self.all.append((ln, new[i] if same else by.get(ln.translate(None, _HIGH)) or ""))
        self.some, size, had = [], 0, set()
        for a, b in self.all:
            if size >= SAMPLE:
                letters = set(a) - had
                if not any(c > 127 for c in letters):
                    continue
            had.update(a)
            if len(a) > SAMPLE:
                a = a[:a.rfind(b" ", 0, SAMPLE) + 1 or SAMPLE]
                b = b[:SAMPLE]
            size += len(a)
            self.some.append((a, b))

    def read(self, enc: str, everything: bool = False) -> tuple[int, int, bool] | None:
        """(lines, words, clash): how many the new text has just as enc reads the old bytes. clash: a letter that enc reads
        is another letter in the new text each time, so this may not be the encoding. None when enc cannot read them."""
        pairs = self.all if everything else self.some
        blob = b"\n".join(a for a, _ in pairs)
        try:
            lines = blob.decode(enc).split("\n")
            if len(lines) != len(pairs) or "\n".join(lines).encode(enc) != blob:
                return None
        except UnicodeError:
            return None
        hit, words, kept, turned = 0, 0, set(), {}
        for old, (_, new) in zip(lines, pairs):
            if old in self.new:
                hit += 1
                words += sum(not w.isascii() for w in _BLANK.split(old))
                kept.update(old)
                continue
            if not new or new.isascii():
                continue
            a, b = _BLANK.split(old), _BLANK.split(new)
            if len(a) != len(b):
                there = set(b)
                for w in a:
                    if w in there and not w.isascii():
                        words += 1
                        kept.update(w)
                continue
            for x, y in zip(a, b):
                if x == y:
                    words += not x.isascii()
                    kept.update(x)
                elif len(x) == len(y) and not x.isascii():
                    diff = [(p, q) for p, q in zip(x, y) if p != q]
                    letters = sum(p > "\x7f" for p in x)
                    if any(p < "\x80" or q < "\x80" for p, q in diff) or (letters > 1 and len(diff) * 2 > letters):
                        continue                        # another word stands there now
                    for p, q in diff:
                        turned.setdefault(p, set()).add(q)
        return hit, words, any(p not in kept and len(q) == 1 for p, q in turned.items())


def fitting(pairs: Pairs, first: str) -> tuple[list[str], bool]:
    """(the encodings that give the most of the new text's own lines and words, whether one of them fits every letter).
    `first` comes first when it is one of them."""
    marks = {}
    for enc in dict.fromkeys((first, *CANDIDATES)):
        got = pairs.read(enc)
        if got and got[1]:
            marks[enc] = got
    if not marks:
        return [], False
    best = max(m[:2] for m in marks.values())
    top = [e for e, m in marks.items() if m[:2] == best]
    return [e for e in top if not marks[e][2]] or top, any(not marks[e][2] for e in top)


def one_of(encs: list[str], text: str, cmd: str) -> list[str]:
    """The one of them to write text with. More than one when they would write its letters as different bytes, and the
    command does not name the one it read the file with."""
    signs = sorted({c for c in text if c > "\x7f"})
    writes: dict[tuple, str] = {}
    encs = [e for e in encs if e not in _RARE and not (e == "iso8859-13" and "cp1252" in encs)] or encs
    for enc in encs:
        try:
            writes.setdefault(tuple(c.encode(enc) for c in signs), enc)
        except UnicodeError:
            continue
    if len(writes) < 2:
        return [next(iter(writes.values()), encs[0])]
    said = [e for e in writes.values() if e in named_in(cmd)]
    return said if len(said) == 1 else list(writes.values())


# ---- UTF-8 in the middle of something else --------------------------------------------------------------------------------
_STRETCH = re.compile(rb"(?<![\x80-\xff])(?:[\xc2-\xdf][\x80-\xbf]|[\xe0-\xef][\x80-\xbf]{2}|[\xf0-\xf4][\x80-\xbf]{3}){2,}(?![\x80-\xff])")


def utf8_words(raw: bytes) -> list[bytes]:
    """Stretches that are UTF-8 and nothing else. Ordinary Chinese, Japanese, Korean and Thai text in an old encoding holds
    bytes that look like two such letters in a row, so more is asked for here: East Asian letters (three bytes each, which
    chance does not give), or four letters of one alphabet."""
    out = []
    for m in _STRETCH.finditer(raw):
        try:
            word = m.group().decode("utf-8")
        except UnicodeDecodeError:
            continue
        scripts = {_script(c) for c in word if c.isalpha()}
        if len(scripts) != 1:
            continue
        three = scripts == {"EAST"} and all(c >= "\u3000" and not "\u3400" <= c < "\u4e00" for c in word)
        if three or len(word) >= 4 and word.isalpha() and scripts <= {"ARABIC", "CYRILLIC", "GREEK", "HEBREW", "LATIN"} or (
                len(word) >= 4 and scripts == {"THAI"}):
            out.append(m.group())
    return out
