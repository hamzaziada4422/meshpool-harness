"""What a wrong encoding leaves behind in a text file, told apart from what a person or a model may well write there
(shell_encodings.check asks here). Three traces, each looked for at its own place, so that the length of the file changes
nothing: ? where a letter stood, letters of one byte each inside UTF-16, and UTF-8 lines in a file of an old encoding.
Pure functions: text or bytes in, an answer out.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from functools import lru_cache

SAMPLE = 200_000                # this much of the lines with letters outside plain English is enough to count words in

# ---- ? where a letter stood -----------------------------------------------------------------------------------------------
_TOKEN = re.compile("[A-Za-z?\x80-\U0010ffff]+")
_MARKED = re.compile("[A-Za-z?\x80-\U0010ffff]*[?][A-Za-z?\x80-\U0010ffff]*")


def question_marks(old: str, new: str, wrong: str = "", cmd: str = "", also=()) -> str:
    """How much of old stands in new with ? for its letters: "all" (a quarter of its words, or of the lines that are left),
    "some" (at least one line, which is otherwise the same), or "". Letters the new encoding does have may still be there.
    wrong: old as a program reads it that takes it for UTF-8. cmd: a ?? that it types itself is not a lost letter.
    also: old in other encodings it may be in. In Chinese one letter is two bytes, and two signs when read as Latin."""
    if new.count("?") <= old.count("?"):
        return ""
    lines = [ln.rstrip("\r") for ln in new.split("\n")]
    before = [ln.rstrip("\r") for ln in old.split("\n")]
    had = set(before)
    marked = [ln for ln in lines if "?" in ln and ln not in had]
    if not marked:
        return ""
    typed = set(re.findall(r"\?{2,}", cmd))
    best = ""
    for text in (old, wrong, *also):
        reading = [ln.rstrip("\r") for ln in text.split("\n")]
        by = {_marks(ln): ln for ln in reading if not ln.isascii()}
        lost = letters = 0
        for ln in marked:
            was = by.get(_marks(ln))
            if was is None or typed and typed & set(re.findall(r"\?{2,}", ln)):
                continue
            n = sum(a > "\x7f" and b == "?" and (a.isalpha() or a == "\ufffd") for a, b in zip(was, ln))
            if text is wrong and any(b > "\x7f" for b in ln):
                n = 0                                   # read as UTF-8, no letter of it is left
            if n > 1 or n and len(re.findall("[A-Za-z]", ln)) > 2:
                lost, letters = lost + 1, letters + n
        same = sum(not ln.isascii() and ln in had for ln in lines)          # old lines that are still whole
        if lost and letters > 1 and lost * 4 >= min(sum(not ln.isascii() for ln in reading), lost + same):
            return "all"
        if lost:
            best = "some"
        if _words_lost(reading, marked, had, typed):
            return "all"
    return best


def _marks(text: str) -> str:
    return text.encode("ascii", "replace").decode("ascii")


def _words_lost(reading: list[str], marked: list[str], had: set[str], typed: set[str]) -> bool:
    """The lines were changed too: a quarter of all the words, each counted as often as it is there, are ? now."""
    asked, size = Counter(), 0
    for ln in reading:
        if not ln.isascii():
            asked.update(w for w in map(_marks, (t for t in _TOKEN.findall(ln) if not t.isascii())) if len(w) > 1)
            size += len(ln)
            if size > SAMPLE:
                break
    there = Counter(w for ln in marked for w in _MARKED.findall(ln[:SAMPLE]) if w not in typed)
    hits = {w: min(n, there[w]) for w, n in asked.items() if there[w]}
    plain = sum(n for w, n in hits.items() if w == "??")        # "what??": two in a row are typed by people too
    n = sum(hits.values())
    return n * 4 > sum(asked.values()) and (n > plain or n > 3) and (n > 1 or len(max(hits, key=len)) > 3)


# ---- letters of one byte each inside UTF-16 -------------------------------------------------------------------------------
_ONE_BYTE = re.compile(rb"(?:[\t\r\n\x20-\x7e]|[\xc2-\xdf][\x80-\xbf]|[\xe0-\xef][\x80-\xbf]{2}|[\xf0-\xf4][\x80-\xbf]{3})+")
_TWO = re.compile("[\u0900-\u7e7e]+")


def _typed_often(b: int) -> float:
    """How often a byte is met in rows of plain letters, digits and signs. 0 when it is no such byte."""
    if 97 <= b <= 122 or 48 <= b <= 57 or b == 10:
        return .03
    if b in b" ,;":
        return .05
    return .008 if 65 <= b <= 90 or b in b".:=\"'-_/<>()\r" else .004 if 32 < b < 127 or b == 9 else 0


@lru_cache(maxsize=20_000)
def _met(c: str) -> float:
    """How often a character is met in real text of a language that has it."""
    n = ord(c)
    if 0x4e00 <= n:
        for enc, low, high in (("gb2312", 0xb0, 0xd7), ("big5", 0xa4, 0xc6), ("cp932", 0x88, 0x97)):
            try:
                if low <= c.encode(enc)[0] <= high:
                    return 1 / 2000
            except UnicodeError:
                pass
        return 1 / 20_000
    if n < 0x0a00 or 0x0e00 <= n < 0x2000 or 0x2010 <= n < 0x2040 or 0x3000 <= n < 0x3012 or 0x3041 <= n < 0x3100:
        return 1 / 100
    return 1 / 1000 if 0x2000 <= n < 0x2800 else 1 / 20_000 if 0x3105 <= n < 0x3400 else 1e-5


def one_byte_letters(text: str, order: str, had: set[str]) -> bool:
    """text, from a UTF-16 file (order: "little" or "big"), holds a stretch of letters of one byte each: two of them are
    one Chinese letter, or a sign that no text has. Each pair is weighed: how likely is it as two plain letters, how likely
    as the character it makes. had: the characters the file had before, which are met more often in it."""
    need = 6 + math.log2(len(text) + 1)                 # the longer the text, the more it holds by chance
    for m in _TWO.finditer(text):
        run, total = m.group(), 0.0
        for i, c in enumerate(run):
            a, b = ord(c).to_bytes(2, order)
            p = _typed_often(a) * _typed_often(b)
            met = max(_met(c), 1 / 200 if c in had else 0)
            if 0x0a00 <= ord(c) < 0x0e00 and any(ord(x) >> 8 == ord(c) >> 8 for x in run[max(i - 1, 0):i] + run[i + 1:i + 2]):
                met = 1 / 100                           # Punjabi, Malayalam: the next letter is one of them too
            total = max(0.0, total + math.log2(p / met)) if p else 0.0
            if total > need:
                return True
    return False


def one_byte_front(line: str, enc: str, had: set[str]) -> bool:
    """An old line with a row of one byte per letter in front of it: the row's own line end is half of a character."""
    raw = line.encode(enc, "replace")
    at = raw.find(b"\n")
    for _ in range(50):
        if at < 0 or not _ONE_BYTE.fullmatch(raw[:at + 1]):
            return False
        if at % 2 and raw[at + 1:].decode(enc, "replace").rstrip("\r") in had - {""}:
            return True
        at = raw.find(b"\n", at + 1)
    return False


def bytes_swapped(old: str, new: str, sure: bool) -> bool:
    """A plain letter or digit was replaced in UTF-16 byte by byte: with 2 for 8 the Russian "\u0432" (32 04) is "\u0438"
    (38 04) now. sure: only when the same two were also swapped where they stand alone, as a person may swap two letters."""
    a, b = old.split("\n"), new.split("\n")
    letters, plain = set(), set()
    pairs = zip(a, b) if len(a) <= len(b) else zip(reversed(a), reversed(b))
    for x, y in [(x, y) for x, y in pairs if x != y and len(x) == len(y)][:5000]:
        for p, q in {(p, q) for p, q in zip(x, y) if p != q}:
            p, q = ord(p), ord(q)
            if p < 127 and q < 127:
                plain.add((p, q))
            elif p >> 8 and p >> 8 == q >> 8 and 32 <= p & 255 < 127 and 32 <= q & 255 < 127:
                letters.add((p & 255, q & 255))
            elif p < 0x7f00 and p & 255 == q & 255 and 32 <= p >> 8 < 127 and 32 <= q >> 8 < 127:
                letters.add((p >> 8, q >> 8))
    return bool(letters & plain if sure else letters)


def one_byte_tail(raw: bytes, order: str, sure: bool = True) -> bool:
    """These bytes, added to a UTF-16 file, are plain text or UTF-8 taken alone. UTF-16 has a zero byte in each line end.
    sure: not when they may as well be a Chinese word without a line end."""
    if len(raw) < 2 or not _ONE_BYTE.fullmatch(raw):
        return False
    if not raw.isascii():
        return raw.endswith(b"\n") or len(raw) >= 12
    if len(raw) % 2:
        return True
    pairs = [(raw[i:i + 2], chr(int.from_bytes(raw[i:i + 2], order))) for i in range(0, len(raw), 2)]
    if len({ord(c) >> 8 for _, c in pairs}) == 1 and len(pairs) > 1 and 0x09 <= ord(pairs[0][1]) >> 8 <= 0x0d:
        return False                                    # Hindi, Punjabi and the like without a line end
    return not sure or sum(math.log2(_typed_often(p[0]) * _typed_often(p[1]) / _met(c)) for p, c in pairs) > 3


def kin(old: bytes, new: bytes) -> bool:
    """new was made from old, whatever was dropped from it: half of the pieces of old that can be read as UTF-8 are in it."""
    left = old[:200_000].decode("utf-8", "ignore").encode()
    step = max(1, len(left) // 400)
    pieces = {left[i:i + 8] for i in range(0, max(1, len(left) - 7), step)}
    pieces = {p for p in pieces if len(p.replace(b"\0", b"")) > 2}
    return bool(pieces) and sum(p in new for p in pieces) * 2 >= len(pieces)


# ---- UTF-8 lines in a file of an old encoding ------------------------------------------------------------------------------
_LATIN = re.compile("(?=[A-Za-z]*[\u00c0-\u017f\u0218-\u021b\u1e00-\u1eff])[A-Za-z\u00c0-\u017f\u0218-\u021b\u1e00-\u1eff]*[A-Za-z][A-Za-z\u00c0-\u017f\u0218-\u021b\u1e00-\u1eff]*")
_ALONE = re.compile(r"(?<!\w)[\u00e0\u00e8\u00e9\u00ec\u00f2\u00f9\u00f3\u00ed\u00c0\u00c8\u00c9\u00d3](?!\w)|[\u00ab\u00bb\u00a1\u00bf\u00b0]")     # "il file è vuoto"
_SIGNS = re.compile("[\u2013\u2014\u2018\u2019\u201c-\u201e\u2022\u2026\u20ac]")
_OTHER = tuple(re.compile(f"[{a}]") for a in ("\u0621-\u064a\u066e-\u06d3", "\u0400-\u045f\u0490\u0491", "\u0386-\u03ce", "\u05d0-\u05ea"))


def utf8_lines(before: bytes, after: bytes, wide_letters: bool) -> bool:
    """after has new lines that are UTF-8 from end to end, with real words, and before had none like them. One letter is
    enough inside a word of plain ones, as in "réunion": read in an old encoding it is a letter and a sign there.
    wide_letters: Chinese, Japanese, Korean or Thai, where a pair of bytes looks like such a letter by chance."""
    had = set(before.split(b"\n"))
    new = [ln for ln in after.split(b"\n") if not ln.isascii() and ln not in had]
    return _in_utf8(new, wide_letters) and not _in_utf8([ln for ln in had if not ln.isascii()], wide_letters)


def _in_utf8(lines: list[bytes], wide_letters: bool) -> bool:
    for ln in lines:
        try:
            text = ln.decode("utf-8")
        except UnicodeDecodeError:
            continue
        found = len(_LATIN.findall(text))
        if not wide_letters:
            found += len(_SIGNS.findall(text)) + any(len(x.findall(text)) > 5 for x in _OTHER)
            found += len(re.findall("[A-Za-z]{2,}", text)) > 1 and bool(_ALONE.search(text))
        if found > wide_letters:
            return True
    return False
