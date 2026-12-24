"""Did a command ruin a text file that is in an old encoding? A pure check: it writes nothing and runs nothing.

A model that edits a file with a command mostly reads and writes UTF-8. A file in Windows-1256, Windows-1252, UTF-16 and
the like then loses its letters, or is saved in an encoding its own program does not expect, and the command ends with 0.

    data, note, tell = check(path, before, after, command)

  Call it once for each file whose bytes differ after a command, before the model gets the command's answer.
    path     the file's path (its name is looked for in the command, its folders are looked at for a .git).
    before   its bytes before THIS command, not before the turn. None when it was not there.
    after    its bytes now. None when it is gone.
    command  what ran, as text or as the list of its arguments.
    in_git   leave it out. True: nothing can be written there, so only a sentence is given. False: do not look for a .git.
  data   bytes to put in the file now, or None: leave it alone. Write them only if the file still holds `after`, through
         own_write, so that Undo knows them. If that fails, call check again with in_git=True and send that note instead.
  note   one English sentence for the model, or "". Add it on its own line to the command's answer.
  tell   True: the person must hear of it at the end of the turn, if it is still so then. data given: the change is not in
         the file. data None: the file may be damaged. The sentence for the person belongs in ui/strings.
  It never raises. (None, "", False) means nothing to do. It costs up to about half a second for 1 MB, in a straight line.

THE RULE. A right edit is never thrown away and never called damaged; that is worth more than any damage that is missed.
So bytes are changed in two cases only, both proved by the bytes themselves:
  1. The new text is right, but in UTF-8 now: it is written in the encoding the file had. The text nobody touched shows
     which one that was. Not when a conversion was meant: the command says so, the page names another encoding than
     before, nothing but the encoding changed, or a file of its kind is UTF-8 anyway (JSON, Python).
  2. The letters are U+FFFD now, in two lines that are the same otherwise or in most of the file; or the text is what the
     old bytes give when they are read in a wrong encoding. The earlier bytes come back when the command names the file and
     it is not in a Git repository, else there is only a sentence.
Only a sentence, never bytes: most of the letters are ? now, the letters are gone, one file holds two encodings.

Not noticed, on purpose, because a right edit can look the same:
  - One name or one line that became ? or U+FFFD, and ? in a file of fewer than twenty letters.
  - Lines of nothing but letters that are blank now (errors="ignore" on an Arabic list): they may have been emptied.
  - New text with a sign the old encoding lacks (an emoji): it stays UTF-8. The same when two encodings fit the old text and
    would write the new one differently (a euro sign in Windows-1252 and ISO-8859-15), unless the page or the command
    names one, and when hardly any of the old text is left.
  - Text read wrongly when nothing proves it: a word or two of Russian; Polish, Czech or Turkish read as Latin-1 when no
    byte shows it; Russian read in a DOS or Mac encoding; a wrong reading that also lost bytes.
  - A file saved in another old encoding or in UTF-16, UTF-16 without a mark that was read wrongly or that lost only its mark, a row of an even number of bytes added to UTF-16 by
    a program, a short word added in UTF-8 to a file that is not in a Western encoding, and a log a program adds to.
  - Windows line ends that became plain ones, a command that also runs git checkout, pull and the like, a file over BIG.
"""
from __future__ import annotations

import codecs
import fnmatch
import re
import unicodedata
from collections import Counter
from os.path import commonprefix
from pathlib import Path
from typing import NamedTuple

BIG = 8_000_000                 # larger files are left alone
SAMPLE = 40_000                 # this much of the lines with letters outside plain English tells the encoding


class Checked(NamedTuple):
    data: bytes | None = None
    note: str = ""
    tell: bool = False


NOTHING = Checked()
ENCODINGS = (
    "cp1252", "cp1256", "cp1251", "cp1250", "cp1253", "cp1254", "cp1255", "cp1257", "cp1258", "cp874", "gb18030", "big5", "cp932",
    "cp949", "euc_jp", "iso8859-2", "iso8859-15", "iso8859-7", "iso8859-9", "iso8859-5", "iso8859-6", "iso8859-8", "iso8859-13",
    "koi8-r", "koi8-u", "cp866", "cp850", "cp852", "cp437", "cp720", "cp737", "cp775", "cp855", "cp857", "cp858", "cp862", "mac-roman",
    "mac-latin2", "mac-cyrillic", "latin-1")
_SAME = {"gbk": "gb18030", "gb2312": "gb18030", "shift_jis": "cp932", "euc_kr": "cp949", "tis-620": "cp874", "cp950": "big5"}
_NAMED = re.compile(r"(?<![\w.])(?:(?:windows|cp|iso|ibm|euc|koi8|mac|latin|tis|big|shift|x-sjis|ms)[-_]?[\w-]{1,12}|gbk|gb[-_]?\d{4,5}|sjis)", re.I)
_MEANT = re.compile(r"\b(?:iconv|recode|uconv|enconv|nkf|transcod\w*)\b|re-?encod|utf[-_]?8[-_]?(?:sig|bom)\b|(?:(?<![a-z])(?:in)?to[ _-]{0,3}|[a-z\d]2)(?:utf|unicode)|"
                    r"conver(?:t|ts|ted|ting|sion)\b[^\n]{0,60}(?:utf|unicode)|(?:utf|unicode)[^\n]{0,60}conver(?:t|ted|sion)\b|"
                    "(?:\u062d\u0648|\u062a\u062d\u0648\u064a\u0644)[^\n]{0,60}utf", re.I)
_GIT = re.compile(r"""(?:^|[;&|(\n"'`])[ \t]{0,20}(?:sudo )?(?:git|hg|svn|jj)(?:\.exe)?(?: +-{1,2}[\w-]+(?:[= ](?!-)[^\s;&|]+)?){0,5} +(?:checkout|switch|restore|"""
                  r"""reset|pull|merge|rebase|stash|apply|am|cherry-pick|revert|update|up)\b(?! +(?:-b|list|show)\b)""")
# A word: letters, and every sign outside plain English but blanks and the marks between sentences.
_WORD = re.compile("[^\x00-\x40\\[-`{-\x7f\xa0\u2000-\u206f\u3000-\u3002\uff01-\uff0f\uff1a-\uff1f]+")
_HIGH = re.compile(rb"[\x80-\xff]+")
# Letters and signs next to each other, without what stands beside a letter in ordinary Western text.
_RUN = re.compile("[^\x00-\x7f\x85\xa0\xa7\xa9\xab\xae\xb0\xb7\xbb\u2010-\u2027\u20ac\u2122\ufffd]{3,}")
_ASKED = re.compile(r"[^\x00-\x3e\x40-\x7f]+")           # letters outside plain English, and ?
_EMPTY = "\ufffd".encode()
_READS = (("utf-8", "replace"), ("latin-1", "strict"), ("cp1252", "replace"), ("cp437", "strict"), ("mac-roman", "strict"))     # of UTF-16


def check(path, before: bytes | None, after: bytes | None, command, in_git: bool | None = None) -> Checked:
    """See the module's docstring: (bytes to put in place or None, a sentence for the model or "", tell the person)."""
    try:
        if not before or not after or before == after or max(len(before), len(after)) > BIG:
            return NOTHING
        cmd = " ".join(map(str, command)) if isinstance(command, (list, tuple)) else str(command or "")
        f = _File(re.split(r"[\\/]", str(path))[-1], before, cmd)
        if not f.enc:
            return NOTHING
        may = in_git is not True
        return _judge(f, after, may, may and _names(cmd, f.name) and not (_in_git(path) if in_git is None else in_git))
    except Exception as e:  # noqa: BLE001 - a check must never break the step it looks at
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "shell_encodings.check")
        return NOTHING


class _File:
    """The file before the command. enc is "" when it is UTF-8 or not text; for an old encoding it is only a guess."""

    def __init__(self, name: str, raw: bytes, cmd: str):
        from meshpool_harness import docread, docread_more, text_guess as TG
        self.name, self.raw, self.cmd, self.enc, self.text = name, raw, cmd, "", ""
        enc, self.mark = docread.encoding_of(raw)
        self.wide = enc.startswith(("utf-16", "utf-32"))
        if enc == "utf-8" or not self.wide and (b"\0" in raw or docread_more.is_binary(raw[:8192], name)):
            return
        if self.wide:
            try:
                self.text = raw[len(self.mark):].decode(enc)
            except UnicodeDecodeError:
                return
        self.enc, some, size, had = enc, [], 0, set()
        self.odd = [ln for ln in raw.split(b"\n") if not ln.isascii()]
        for ln in self.odd:                             # the first lines, and later ones with a byte not seen before
            if size < SAMPLE or not had.issuperset(ln):
                some.append(ln[:max(ln.rfind(c, 0, SAMPLE) for c in b" ,\t") + 1 or None] if len(ln) > SAMPLE else ln)
                size += len(some[-1])
                had.update(ln)
        self.some = raw if len(raw) <= SAMPLE else b"\n".join(some)
        known = self.wide or TG.plausible(enc, self.some.decode(enc, "replace"))
        self.how = f"with encoding='{'utf-16' if enc == 'utf-16-le' and self.mark else enc}'" if known else "in its own encoding, not UTF-8"


def _judge(f: _File, after: bytes, may: bool, mine: bool) -> Checked:
    from meshpool_harness import docread_more
    if after.startswith(docread_more.MAGIC) or not f.wide and docread_more.is_binary(after[:8192], f.name):
        return NOTHING
    text, marked = _unicode(after), after.startswith((b"\xff\xfe", b"\xfe\xff"))
    why = _empty_signs(f, after if text is None else text.encode("utf-8", "replace"), text) or _nonsense(f, after, text)
    if why and mine:
        return Checked(f.raw, f"{f.name} was not changed: this command {why}, so its earlier content was put back; make the change again, "
                       f"reading and writing it {f.how}.", True)
    if why:
        return Checked(None, f"{f.name} is damaged: this command {why}; get its earlier version back, then make the change again, reading and "
                       f"writing it {f.how}.", True)
    if _GIT.search(f.cmd):                              # another version of the file came, whatever it is in
        return NOTHING
    if text is not None and not marked and "\0" not in text and (f.wide or not text.isascii()):
        got = _in_its_encoding(f, text, may)
        if got:
            return got
    return _lost(f, after, text) or (_two(f, after) if text is None or f.wide and after.startswith(f.raw) else NOTHING)


# ---- 1. the right text, in UTF-8 now --------------------------------------------------------------------------------------
def _in_its_encoding(f: _File, text: str, may: bool) -> Checked | None:
    """The new text in the encoding the file had. None when it is not known which one, or this is another text."""
    from meshpool_harness import text_guess as TG
    enc = f.enc if f.wide else _witness(f, text)
    if not enc:
        return None
    old = f.text if f.wide else f.raw.decode(enc)
    if not _kin(old, text) and not (f.wide and _same_lines(old, text)):
        return None
    if _MEANT.search(f.cmd) or TG.means_utf8(text, f.name, enc) or TG._said(text, f.name) != TG._said(old, f.name) or TG._plain(text) == TG._plain(old):
        return NOTHING
    try:
        data = f.mark + text.encode(enc)
        if not f.wide and old.encode(enc) != f.raw:
            return None
    except UnicodeEncodeError:
        return None
    name = called(enc) if enc != "cp1252" or TG.plausible(enc, f.some.decode(enc)) else "an old encoding"
    if not may:
        return Checked(None, f"{f.name} was in {name} and this command saved it as UTF-8, which the program it is for may not read; if "
                       f"that was not asked for, write the same text with encoding='{'utf-16' if enc == 'utf-16-le' and f.mark else enc}'.", True)
    return Checked(data, f"{f.name} is in {name} and this command saved it as UTF-8, so the new text was put back into the old "
                   "encoding; if UTF-8 is wanted, run it again with the comment \"convert to UTF-8\" in the command.")


def _witness(f: _File, text: str) -> str:
    """The encoding in which the old bytes give the very words of the new text. "" when there is none, or when more than
    one does and they would write the new text differently."""
    new, there, fits = _words(text), set(text), {}
    for enc in ENCODINGS:
        try:
            if _kin(f.some.decode(enc), text, new):     # and how many of its letters are nowhere in the new text
                fits[enc] = sum(c not in there for c in set(f.raw.decode(enc)) if c > "\x7f")
        except UnicodeDecodeError:
            continue
    fit = [e for e in fits if fits[e] == min(fits.values())]
    named = _named(f.raw[:2048].decode("latin-1")) & set(fit) or _named(f.cmd) & set(fit)
    if len(named) == 1:
        return named.pop()
    if "cp1252" in fit:                                 # then only its near relations are a real doubt
        fit = [e for e in fit if e not in ("cp1257", "iso8859-13")]
    signs, writes = "".join(sorted(c for c in there if c > "\x7f")), set()
    for enc in fit:
        try:
            writes.add(signs.encode(enc))
        except UnicodeEncodeError:
            if enc == fit[0]:                           # letters of another language than the file seemed to be in
                return ""
    return fit[0] if len(writes) == 1 else ""


# ---- 2. text that nobody can read any more --------------------------------------------------------------------------------
def _empty_signs(f: _File, now: bytes, text: str | None) -> str:
    """U+FFFD stands where the old text had letters: in two lines that are the same otherwise, or in most of the file."""
    if _EMPTY not in now or _EMPTY in f.raw or f.wide and not _wrong_mark(f, text or ""):
        return ""
    why = "turned its letters into the empty sign U+FFFD"
    old, bad, good = Counter(map(_frame, f.odd)), Counter(), Counter()
    for ln in now.split(b"\n"):
        if not ln.isascii():
            (bad if _EMPTY in ln else good)[_frame(ln)] += 1
    hit = sum(min(n, old[k] - good[k]) for k, n in bad.items() if old[k] > good[k])
    if hit > 1 or hit == len(f.odd):
        return why
    wrong, new = f.raw.decode("utf-8", "replace"), now.decode("utf-8", "replace")
    a, b, many = {w for w in _words(wrong) if "\ufffd" in w}, _words(new), wrong.count("\ufffd")
    return why if many > 2 and new.count("\ufffd") * 2 >= many and len(a & b) * 2 >= len(a) else ""


def _frame(ln: bytes) -> bytes:
    """What is plain English in a line, and where the rest stands."""
    return _HIGH.sub(b"\x80", ln.rstrip(b"\r"))


def _wrong_mark(f: _File, text: str) -> bool:
    """The two bytes UTF-16 starts with, read in another encoding: no right text has them."""
    bare, body = text[:SAMPLE].replace("\0", ""), f.raw[len(f.mark):][:12]
    return bool(f.mark) and any(bare.startswith(h := f.mark.decode(*x)) or h + body.decode(*x).replace("\0", "")[:3] in bare for x in _READS)


def _nonsense(f: _File, after: bytes, text: str | None) -> str:
    """The new text is what the old bytes give in a wrong encoding, and that reading is surely wrong."""
    from meshpool_harness import text_guess as TG
    if f.wide:
        text = after.decode("utf-16-le", "replace") if text is None else text       # node writes "utf16le" without a mark
        wrong = "read it in another encoding, which left text that no program can read"
        if after.startswith(f.raw) or not _wrong_mark(f, text):
            return ""
        bare = text.replace("\0", "")
        return wrong if re.search("[\x00-\x08]", text) or any(_same_lines(f.raw.decode(*x).replace("\0", ""), bare) for x in _READS) else ""
    if not text or text.isascii():
        return ""
    new = _words(text)
    arabic = _words(f.some.decode("cp1256")) if f.enc == "cp1256" and TG.plausible("cp1256", f.some.decode("cp1256")) else set()
    for enc in ("latin-1", "cp1252", "cp1250", "cp1251", "cp437", "cp850", "mac-roman"):
        try:
            wrong = _words(f.some.decode(enc)) - arabic
        except UnicodeDecodeError:
            continue
        both = wrong & new
        if not both or len(both) * 2 < min(len(wrong), len(new)):
            continue
        # A text in Latin-1 has none of the signs from 80 to 9F: the file was in Windows-1252 or another one
        if arabic or enc == "latin-1" and any("\x80" <= c <= "\x9f" for w in both for c in w) or enc in ("latin-1", "cp1252", "cp1250") and _no_language(both):
            return f"read it as {called(enc)}, which turned its words into nonsense"
    return ""


def _no_language(words: set[str]) -> bool:
    """Most of them have three letters outside plain English in a row, as no Western language has. A table of accented
    letters has that too, but in their order, or all of one letter."""
    def odd(run: str) -> bool:
        return any(map(str.isalpha, run)) and list(run) != sorted(run) and len({unicodedata.normalize("NFD", c)[0].casefold() for c in run}) > 1
    bad = sum(any(map(odd, _RUN.findall(w))) for w in words)
    return bad > 2 and bad * 2 >= len(words)


# ---- only a sentence ------------------------------------------------------------------------------------------------------
def _lost(f: _File, after: bytes, text: str | None) -> Checked | None:
    """Most of the letters that are not plain English are ? now, or simply gone."""
    was, now = f.text or f.raw.decode("latin-1"), after.decode("latin-1") if text is None else text
    had, left = (len(t) - len(t.encode("ascii", "ignore")) for t in (was, now))
    odd = [ln.rstrip("\r") for ln in was.split("\n") if not ln.isascii()]
    if left * 2 >= had:
        return None
    then = f"if that was not asked for, get its earlier version back and make the change again, reading and writing it {f.how}."
    frames = {_ASKED.sub("?", ln) for ln in odd}            # the lines are the same otherwise, and it is more than one
    hits = [ln for x in now.split("\n") if "?" in x and _ASKED.sub("?", ln := x.rstrip("\r")) in frames]
    if had > 19 and (now.count("?") - was.count("?")) * 5 >= (had - left) * 2 and len(hits) * 2 >= len(odd) and len(set(hits)) > 1:
        return Checked(None, f"Most letters of {f.name} that are not plain English are ? now, which happens when its text is written in an "
                       f"encoding without them; {then}", True)
    rests, lines = [x for ln in odd if len(re.findall("[A-Za-z0-9]", x := re.sub("[^\x00-\x7f]+", "", ln))) > 2], {x.rstrip("\r") for x in now.split("\n")}
    hits = [x for x in rests if x in lines]
    if len(hits) * 2 < max(1, len(rests)) or len(hits) == 1 and len(hits[0]) < 13:
        return None
    return Checked(None, f"The letters of {f.name} that are not plain English are gone, which happens when it is read in a wrong encoding; {then}", True)


def _two(f: _File, after: bytes) -> Checked:
    """UTF-8 letters stand in a file whose other letters are still in the old encoding."""
    from meshpool_harness import text_guess as TG
    if f.wide:                                          # only what was added behind it can be told from UTF-16
        more = after[len(f.raw):] if after.startswith(f.raw) else b"\0"
        said = more.decode("utf-8", "replace").strip()
        two = b"\0" not in more and (len(more) % 2 > 0 or len(said) > 2 and said in f.cmd)
    else:
        runs = _HIGH.findall(f.some)                    # letters that stand alone: a Western language, or Polish, Czech, Turkish
        west = "\u0180" if sum(map(len, runs)) < 2 * len(runs) else ""
        west = "\u0100" if west and f.enc == "cp1252" and TG.plausible("cp1252", f.some.decode("cp1252", "replace")) else west
        old, new = set(_HIGH.findall(f.raw)), set(_HIGH.findall(after))
        two = any(_utf8(r, west) for r in new - old) and not any(_utf8(r, west) for r in old) and not (
            after.startswith(f.raw) and re.search(r"\.log(?:\.\d+)?$", f.name, re.I))
    return Checked(None, f"{f.name} holds two encodings now: this command wrote UTF-8 into it, but its other text is in an older encoding; get its "
                   f"earlier version back and make the change again, reading and writing it {f.how}.", True) if two else NOTHING


def _utf8(run: bytes, west: str) -> bool:
    """These bytes are UTF-8, and not letters of an old encoding that look so by chance (the last letter of "Spa\u00df" and the
    quote behind it). west: in a file of single accented letters one of them, below this one, is enough. Else four letters
    of one alphabet, or three East Asian ones."""
    try:
        word = run[:300].decode("utf-8", "strict" if len(run) <= 300 else "ignore")
    except UnicodeDecodeError:
        return False
    if west:
        return not re.search("[\u0180-\u02ff\u0590-\u05cf\u0700-\u07ff]", word) and (len(word) > 1 or word < west or word > "\u07ff")
    word = "".join(c for c in word if unicodedata.category(c)[0] != "M" and not "\u3000" <= c <= "\u3002")
    kinds = {unicodedata.name(c, "NONE").split()[0] for c in word}
    east = kinds <= {"CJK", "HIRAGANA", "KATAKANA", "HANGUL", "KATAKANA-HIRAGANA"}
    return word.isalpha() and (len(word) > 2 if east else len(word) > 3 and len(kinds) == 1)


# ---- small parts ----------------------------------------------------------------------------------------------------------
def _unicode(raw: bytes) -> str | None:
    enc = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    try:
        return raw.decode(enc)
    except UnicodeDecodeError:
        return None


def _words(text: str) -> set[str]:
    """The different words with a letter outside plain English."""
    return {w for w in _WORD.findall(text) if not w.isascii()}


def _lines(text: str) -> set[str]:
    return {x for ln in text.split("\n") if len(x := ln.strip()) > 1}


def _same_lines(a: str, b: str) -> bool:
    x, y = _lines(a), _lines(b)
    return len(x & y) * 2 >= max(1, min(len(x), len(y))) or bool(_around(a, b))


def _around(a: str, b: str) -> str:
    """What is the same before and behind the one place that changed, when that is half of a text or more."""
    half = min(len(a), len(b)) / 2
    front = commonprefix([a, b])
    back = commonprefix([a[len(front):][::-1], b[len(front):][::-1]])
    return front + back if len(front) + len(back) >= max(half, 2) else ""


def _kin(old: str, new: str, words: set[str] | None = None) -> bool:
    """new was made from old: it has half of its words that are not plain English, and a line of it or most of them."""
    a, b = _words(old), _words(new) if words is None else words
    both = len(a & b)
    if both and both * 2 >= min(len(a), len(b)) and (both * 2 >= len(a) or _lines(old) & _lines(new)):
        return True
    return not _around(old, new).isascii()


def _named(text: str) -> set[str]:
    """The old encodings a text speaks of. Latin-1 says nothing: people call Windows-1252 so."""
    out = set()
    for word in set(_NAMED.findall(text)):
        try:
            name = codecs.lookup(re.sub("(?i)^windows-", "cp", word)).name
        except (LookupError, UnicodeError, ValueError):
            continue
        out.add(_SAME.get(name, name))
    return out - {"iso8859-1"}


def _names(cmd: str, name: str) -> bool:
    """The command names this file, by its name or by a pattern such as *.txt."""
    cmd, name = (unicodedata.normalize("NFC", x).casefold() for x in (cmd, name))
    plain = re.sub(r"\\([ '\"()&\[\]])", r"\1", cmd)
    if any(re.search(r"(?<![\w.-])" + re.escape(name) + r"(?![\w-]|\.\w)", c) for c in {cmd, plain}):
        return True
    ends = {re.split(r"[\\/]", w)[-1] for w in re.split(r"[\s'\"`;|&()=,<>]+", cmd) if "*" in w or "?" in w}
    return any(len(x) < 100 and re.search(r"[*?]", x) and re.search(r"\w", x) and fnmatch.fnmatchcase(name, x) for x in ends)


def _in_git(path) -> bool:
    try:
        return any((d / ".git").exists() for d in Path(path).parents)
    except (OSError, ValueError):
        return False


def called(enc: str) -> str:
    """An encoding as people write it."""
    known = {"utf-8": "UTF-8", "utf-16-le": "UTF-16", "utf-16-be": "UTF-16", "latin-1": "Latin-1"}
    return known.get(enc) or re.sub(r"^CP125", "Windows-125", enc.upper()).replace("ISO8859", "ISO-8859").replace("_", "-")
