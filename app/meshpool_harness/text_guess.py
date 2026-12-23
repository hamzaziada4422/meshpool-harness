"""How sure the guess of an old text encoding is (docread.encoding_of). A file in Windows-1252 or Windows-1256 does not
say so, and Russian, Czech or Japanese in an old encoding is read as one of them, as nonsense. Writing such text back in
UTF-8 would destroy its letters, so core/tools.py asks here first. Each check errs towards "not sure", which costs a
note in the tool's answer and never a letter.
"""
from __future__ import annotations

import codecs
import re
from collections import Counter

_ARABIC_WORD = re.compile("[\u0620-\u064a]{2,}")
_AL = re.compile("[\u0648\u0628\u0641\u0643]?\u0627\u0644")     # al-, wal-, bil-: no other encoding gives these letters
_UTF8 = re.compile(rb"[\xc2-\xdf][\x80-\xbf]|[\xe0-\xef][\x80-\xbf]{2}|[\xf0-\xf4][\x80-\xbf]{3}")
_WORD = re.compile(r"[^\W\d_]+")
_CODING = re.compile(r"^[ \t\f]*#.*?coding[:=][ \t]*([-\w.]+)")
# A comment made to name the encoding, in the first two lines: the forms of Emacs, Vim, Python and Ruby, and nothing else
# in it. A heading ("# Text encoding: Arabic, Greek", "# Encoding: ascii") is about encodings and names none.
_NAME = r"([A-Za-z][\w.-]*)"
_CODING_LINE = re.compile(r"[ \t\f]*#[ \t]*(?:-\*-(?:[^\n]*?[ \t;])?(?:en)?coding[:=][ \t]*" + _NAME + r"[ \t]*(?:;[^\n]*)?-\*-|"
                          r"(?:vim?|ex):(?:[^\n]*?[ \t:])?(?:file)?encoding=" + _NAME + r"(?:[ \t:][^\n]*)?|"
                          r"(?:This Python file uses the following )?(?:en)?coding[:=][ \t]*" + _NAME + r")[ \t]*")
_WORD_NAMES = {"gbk", "sjis", "shift-jis", "ms-kanji", "euc-jp", "euc-kr", "euc-cn", "ascii", "us-ascii", "mac-roman", "mac-cyrillic"}
_SAID = re.compile(r"""^\s*<\?xml[^>]{0,200}?encoding\s*=\s*["']([\w.:-]+)|<meta[^>]{0,200}?charset\s*=\s*["']?([\w.:-]+)|"""
                   r"""^\s*@charset\s+"([\w.:-]+)""", re.I)

_PY = (".py", ".pyw")
_UTF8_KINDS = (".xml", ".svg", ".xhtml", ".xsl", ".xslt", ".xsd", ".rss", ".atom", ".kml", ".gpx", ".plist", ".json", ".jsonl", ".ndjson",
               ".geojson", ".ipynb", ".webmanifest", ".yaml", ".yml", ".toml")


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


def _marked(text: str) -> str:
    """Each different run of text that is not plain ASCII, once, a line each. The checks below look at one such run at a
    time, so nothing else of a long file has to be searched (20 MB took 9 seconds)."""
    runs = {w for w in set(text.encode("utf-8", "surrogatepass").split()) if not w.isascii()}
    return b"\n".join(sorted(runs)).decode("utf-8", "surrogatepass")


def plausible(enc: str, text: str) -> bool:
    """text reads as real words in enc, so a person or a model who sends it back means those letters."""
    if enc not in ("cp1252", "cp1256"):
        return True
    text = _marked(text)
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


def coding_line(text: str) -> str | None:
    """The encoding that a comment made for it names in the first two lines, or None."""
    for ln in text[:2048].split("\n")[:2]:
        m = _CODING_LINE.fullmatch(ln.rstrip("\r"))
        said = next(g for g in m.groups() if g) if m else ""
        if said and (re.search(r"\d", said) or said.lower().replace("_", "-") in _WORD_NAMES):     # not "Hebrew"
            return said
        if ln.strip() and not ln.lstrip().startswith("#"):
            break
    return None


def fits(said: str, raw: bytes, at: int) -> str | None:
    """The encoding a coding line names, when the bytes can be in it. at: the first byte that is not UTF-8.
    None for ASCII, Latin-1 and Windows-1252: a file that has such bytes and says that is guessed like any other, which
    finds the euro sign and curly quotes those files have on Windows."""
    enc = codec(said, True)
    if not enc or enc == "cp1252" or enc.startswith("utf") or enc in NOT_TEXT:
        return None
    try:
        text = codecs.getincrementaldecoder(enc)().decode(raw)           # a letter cut at the end is not an error
    except (UnicodeError, LookupError, AttributeError):
        return None
    text = text[max(0, at - 200_000):at + 200_000]
    if re.search("[\x80-\x9f]", text):                                   # signs of Windows that ISO encodings do not have
        return None
    text = re.sub(r"\\[a-z]", " ", text)                                # "\nПривет" in a string
    other = r"(?:[^\W\d_\x00-\u024f]|[\u2500-\u259f])+"                  # Cyrillic, Arabic, ... and the boxes of DOS
    runs = len(re.findall(other + r"|[\u00c0-\u024f]+", text))
    mixed = len(re.findall(rf"(?<=[A-Za-z]){other}|{other}(?=[A-Za-z])|(?<=[a-z])[\u00c0-\u00d6\u00d8-\u00de]", text))
    return None if mixed * 2 >= max(runs, 1) else enc                    # "Thй", "OrlÚans": another encoding than it says


def _said(text: str, name: str) -> str | None:
    """The encoding the text names itself (a coding line, an XML or HTML head)."""
    if str(name).lower().endswith(_PY):
        return next((m.group(1) for ln in text[:4000].splitlines()[:2] if (m := _CODING.match(ln))), None)
    line = coding_line(text)
    if line:
        return line
    m = _SAID.search(text[:2048])
    return next(g for g in m.groups() if g) if m else None


def says_utf8(text: str, name: str) -> bool | None:
    """The text names its own encoding: whether that is UTF-8. None when it names none."""
    said = _said(text, name)
    return None if not said else said.lower().replace("_", "-") in ("utf-8", "utf8", "utf-8-sig")


def means_utf8(text: str, name: str, enc: str) -> bool:
    """A program reads this text as UTF-8: it says so, or it says nothing and its format is UTF-8 then (Python, XML,
    JSON and the like). A UTF-16 file is known by its mark, so only Python needs UTF-8 there."""
    said = says_utf8(text, name)
    if said is not None:
        return said
    low = str(name).lower()
    return low.endswith(_PY) or (not enc.startswith(("utf-16", "utf-32")) and (low.endswith(_UTF8_KINDS) or text[:2000].lstrip().startswith("<?xml")))


def codec(said: str, page: bool) -> str | None:
    """The name Python knows an encoding by, or None. page: said in an HTML page or a coding line, where Latin-1 and ASCII
    are read as Windows-1252, as browsers do (its curly quotes, dashes and euro sign are nothing in the other two)."""
    try:
        name = codecs.lookup(said).name
    except (LookupError, UnicodeError):
        return None
    return "cp1252" if page and name in ("iso8859-1", "ascii") else name


def _old(text: str, name: str) -> str | None:
    """The encoding the text names itself, when it is one that is not Unicode."""
    said = coding_line(text) if str(name).lower().endswith(_PY) else _said(text, name)       # as docread.encoding_of reads it
    enc = codec(said, not text[:2000].lstrip().startswith("<?xml")) if said else None
    return None if not enc or enc.startswith("utf") or enc in NOT_TEXT else enc


NOT_TEXT = {"base64", "hex", "rot-13", "quopri", "uu", "zlib", "bz2", "idna", "punycode", "raw-unicode-escape", "unicode-escape", "undefined"}


def _named(enc: str, text: str, name: str) -> bool:
    said = _old(text, name)
    return bool(said) and said == codec(enc, False)


def renamed(enc: str, before: str, text: str, name: str) -> str | None:
    """The other old encoding this text names, where the file in enc named enc: the file is to be saved in it."""
    new = _old(text, name)
    return new if new and _named(enc, before, name) and new != codec(enc, False) else None


def reads_right(enc: str, text: str) -> bool:
    """The words of a file that names enc are words in it: a file can name one encoding and be in another."""
    return plausible("cp1252" if enc in ("iso8859-1", "iso8859-15") else enc, text)


def _plain(text: str) -> str:
    return text.replace("\r\n", "\n").rstrip("\n")


def to_utf8(enc: str, before: str, text: str, name: str, part: bool = False) -> bool:
    """text, written over a file in enc that said before, is saved as UTF-8. part: a part of the file was changed.
    A changed part converts the file only when it changes what the file says about its encoding. A whole text does when it
    means UTF-8, and when it is the text the file already had (nothing else can be meant by that). Never when the text
    names another encoding, or still holds words of a file that may have been read as nonsense."""
    sure = certain(enc, before) or plausible(enc, before) or _named(enc, before, name)
    means = means_utf8(text, name, enc)
    if part:
        return means and not means_utf8(before, name, enc) and sure
    if not means and (says_utf8(text, name) is False or _plain(text) != _plain(before)):
        return False
    if sure or (enc != "cp1252" and says_utf8(text, name)):      # a few Arabic letters are never sure, the page's word is
        return True
    return not _odd_words(before) & _odd_words(text)


def _odd_words(text: str) -> set[str]:
    return {w for w in _WORD.findall(_marked(text)) if not w.isascii()}


_LETTER = re.compile(r"[^\x00-\x7f]")
_RUN = re.compile(r"[\w?\ufffd]+")


def _all_marks(word: str) -> bool:
    return not word.strip("?\ufffd")


def _with_marks(text: str) -> list[str]:
    """The words that hold a ? or \ufffd. Taken from whole runs, as one pattern for both takes minutes on a long hex string."""
    return [w for w in _RUN.findall(text) if "?" in w or "\ufffd" in w]


def lost_letters(before: str, text: str) -> tuple[int, str]:
    """(how many words, one of them) that a whole text writes with ? or \ufffd where the file had a letter: a model that
    could not write an accent sends "H?l?ne" back for "Hélène". Marks the file had already, and "??" typed after a
    question, are no lost letters: a word counts when it is gone from a line that is otherwise the same, or when it is
    seen less often than before and its marked form more often."""
    if "?" not in text and "\ufffd" not in text:
        return 0, ""
    old, new = set(before.split("\n")), set(text.split("\n"))
    lines = {_LETTER.sub("?", ln): ln for ln in old - new if not ln.isascii()}
    lost: set[str] = set()
    for ln in new - old:
        was = lines.get(_LETTER.sub("?", ln)) if "?" in ln or "\ufffd" in ln else None
        if was:
            lost |= {m.group() for m in _WORD.finditer(was) if not m.group().isascii() and re.search("[?\ufffd]", ln[m.start():m.end()])}
    marks = set(_with_marks(text))
    odd = {w for w in _odd_words(before) if len(w) > 1}
    seen = {w: m for w in odd for m in (_LETTER.sub("?", w), _LETTER.sub("\ufffd", w)) if m in marks}
    if seen:
        m0, m1, w0, w1 = (Counter(find(t)) for find in (_with_marks, _WORD.findall) for t in (before, text))
        gone = {w for w, m in seen.items() if w1[w] < w0[w] and m1[m] > m0[m]}
        bare = {w for w in gone if _all_marks(seen[w])}       # "??" says little: only when most words of the file are gone so
        lost |= gone if len(bare) > 1 and len(bare) * 2 >= len(odd) else gone - bare
    return len(lost), min(lost, default="", key=lambda w: (_LETTER.sub("", w) == "", w))


def lost(before: str, text: str, name: str) -> str:
    """The sentence for what a whole text sent back over a file no longer has: many of its lines, or letters."""
    a, b = (t.count("\n") + (not t.endswith("\n")) for t in (before, text))
    out = f"\nIt had {a:,} lines and has {b:,} now. If you did not mean to remove the rest, write all of it again." if a > 4 and b < a * 0.75 else ""
    n, word = lost_letters(before, text)
    return out + (f"\nWarning: letters were lost: {n:,} word{'' if n == 1 else 's'} of {name}, such as {word}, came back with ? or an empty sign in "
                  "place of a letter. Take the words from what you read before, and write it again." if n else "")


def called(enc: str) -> str:
    """An encoding as people write it."""
    return re.sub(r"^CP125", "Windows-125", enc.upper()).replace("ISO8859", "ISO-8859")
