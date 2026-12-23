"""Did a command ruin a text file that is in an old encoding? A pure check: it writes nothing and runs nothing.

A model that edits a file with a command (python, sed, a here-document, PowerShell) mostly reads and writes UTF-8. A file
in Windows-1256, Windows-1252, UTF-16 and the like then loses its letters, or keeps them in an encoding the person's own
program does not expect, and the command still ends with exit 0.

THE CONTRACT, for the code that runs commands:

    from meshpool_harness.shell_encodings import check
    data, note, tell = check(path, before, after, command)

  Call it once for each file whose bytes differ after a command, before the model gets the command's answer.
    path     the file's path, absolute (str or Path; a Windows path is fine). Its name is looked for in the command, its
             ending says what kind of text it is, and its folders are looked at for a .git (nothing else is read).
             in_git=True or False says it instead, for a file on another computer or in a container.
    before   its bytes before THIS command, not before the turn. None when it was not there.
    after    its bytes now. None when it is gone. New, deleted and moved files need no call; they give "nothing".
    command  what ran, as text or as the list of its arguments.

  data   bytes to put in the file now, or None: leave the file alone. They are the new text in the file's own encoding, or
         exactly `before`. Write them only if the file still holds `after` (compare first), through own_write, so that
         Undo knows them, with the file's mode kept. A file outside the chat's folder is written the same way.
  note   one English sentence for the model, or "". Add it on its own line to the command's answer, whatever the exit
         code. When data could not be written, do not send it: call check again with in_git=True and send that note, which
         says what is wrong and claims nothing was put back.
  tell   True: the person must hear of it at the end of the turn, if it is still so then. Keep it by path, and drop it
         when a later step changes that file and its check says tell=False, or when the file is undone or deleted.
         data given: the change is not in the file. data None: the file may be damaged or in another encoding, and Undo
         has the earlier version if the file is in the chat's folder. The sentence for the person belongs in ui/strings.

  It never raises, and gives (None, "", False) when there is nothing to do: the file was UTF-8 (or plain English) or not
  text, a translation, sorted rows in the same encoding, an emptied file, a zip or another program's output in its place,
  a log a program added to, git checkout and the like, a conversion to UTF-8 that was meant.
  It costs up to about half a second for 1 MB, nothing to speak of when `before` is UTF-8. Of a file over BIG only the
  start is looked at, and nothing is put in its place.

How it decides. Only the bytes say what happened; the command says what was meant, and whether it can be run again.
  - The words are right and the file is UTF-8 now: the same text in the old encoding. Which one that was, the new text
    shows (old_encodings): the lines nobody touched must come out letter for letter. When two encodings fit and would write
    the new letters differently, the file stays UTF-8 and only a sentence is given.
  - The words are what the old bytes give when they are read wrongly, or two encodings are in one file, or UTF-16 is
    broken: the earlier bytes, when the command names the file and it is not in a Git repository. Else only a sentence.
  - ? stands where its letters were (encoding_traces.question_marks): the earlier bytes in the same way. When it is a few
    lines only, a name may have been masked on purpose: only a sentence.
  - New lines in UTF-8 in a file whose encoding is a guess: only a sentence, unless the command says those words itself.
  - The letters are simply not there any more: only a sentence. It may be what was asked for. A line that held nothing else
    is a blank now, or a comma: such lines are counted, and prove it only when nearly all of the old lines went that way.
  - UTF-16 starts with a mark. Its two bytes read in any other encoding give signs that no text starts with: they prove
    that the file was read wrongly, whatever else it holds now.
An encoding that is only a guess (text_guess), or that a page names while its words say otherwise, is not enough to replace
bytes. Something else must say the same: the new text has the very words those bytes give, or signs that are wrong in every
encoding (U+FFFD, ? in the place of letters). Bytes that only look like UTF-8 or like plain letters prove nothing in a
Chinese, Japanese, Korean or Thai file, or in UTF-16: right edits have them by chance.
"""
from __future__ import annotations

import codecs
import fnmatch
import re
import unicodedata
from collections import Counter
from pathlib import Path
from typing import NamedTuple

from meshpool_harness import encoding_traces as ET, old_encodings as OE

MANY = 20_000                   # this many lines are enough to know what happened to the others
BIG = 4_000_000                 # above this only the first megabyte is judged
SAMPLE = 100_000                # this much of the lines with letters outside plain English is enough to know a reading


class Checked(NamedTuple):
    data: bytes | None = None
    note: str = ""
    tell: bool = False


NOTHING = Checked()

_WORD = re.compile("[A-Za-z?\x80-\U0010ffff]+")
_RUN = re.compile(rb"(?:[\xc2-\xdf][\x80-\xbf]|[\xe0-\xef][\x80-\xbf]{2}|[\xf0-\xf4][\x80-\xbf]{3}){2,}")
_C1 = re.compile("[\x80-\x84\x86-\x9f]")
_DROPS = re.compile(r"""['"]ignore['"]|//ignore\b|\biconv\b[^\n;|&]*\s-\w*c\b""", re.I)
_NARROW = re.compile("(?:[\u2020-\u7e7e]+[\u0a20-\u0a7e\u0d0a\u0a0d]?)")        # two plain bytes as one letter, a line end last
_GIT = re.compile(r"""(?:^|[\s;&|("'`])(?:git|hg|svn|jj)(?:\.exe)?(?:\s+-{1,2}[\w-]+(?:[= ](?!-)\S+)?)*?\s+(?:checkout|switch|restore|reset|"""
                  r"""pull|merge|rebase|stash|apply|am|cherry-pick|revert|clone|worktree|submodule|bisect|update|up|clean)\b""", re.M)
_MEANT = re.compile(r"\b(?:iconv|recode|uconv|enconv|nkf|transcod\w*)\b|re-?encod\w*|utf[-_]?8[-_]?(?:sig|bom)\b|"
                    r"conver[a-z]*[^\n]{0,60}?(?:utf|unicode)|(?:\bto|\binto|2)[ _-]*(?:utf|unicode)", re.I)
# Readings a model tries on a file it takes for something else.
_WRONG = (("utf-8", "replace"), ("ascii", "replace"), ("latin-1", "strict"), ("cp1252", "replace"), ("cp1256", "replace"),
          ("utf-8", "backslashreplace"), ("cp1251", "replace"), ("cp1250", "replace"), ("cp437", "strict"), ("cp850", "strict"),
          ("cp720", "strict"), ("iso8859-6", "replace"), ("mac-roman", "strict"))


def check(path, before: bytes | None, after: bytes | None, command, in_git: bool | None = None) -> Checked:
    """See the module's docstring: (bytes to put in place or None, a sentence for the model or "", tell the person)."""
    try:
        if not before or not after or before == after:
            return NOTHING
        try:
            before.decode("utf-8")
            if b"\0" not in before[:4000]:
                return NOTHING
        except UnicodeDecodeError:
            pass
        cmd = " ".join(map(str, command)) if isinstance(command, (list, tuple)) else str(command or "")
        name = re.split(r"[\\/]", str(path))[-1]
        if _GIT.search(cmd):
            return NOTHING
        whole = len(before) <= BIG and len(after) <= 4 * BIG
        if not whole:
            before, after = _start(before), _start(after)
        file = _File(name, before, cmd)
        if file.enc is None:
            return NOTHING
        file.mine = whole and _names(cmd, name) and not (_in_git(path) if in_git is None else in_git)
        return _judge(file, after)
    except Exception as e:  # noqa: BLE001 - a check must never break the step it looks at
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "shell_encodings.check")
        return NOTHING


class _File:
    """The file before the command: its encoding, its text, and how far that encoding can be trusted."""

    def __init__(self, name: str, raw: bytes, cmd: str):
        from meshpool_harness import docread, docread_more, text_guess as TG
        from meshpool_harness.core import tools as T
        self.name, self.raw, self.cmd, self.enc, self.mine = name, raw, cmd, None, False
        wide = raw.startswith((b"\xff\xfe", b"\xfe\xff"))
        if not wide and (raw.startswith(docread_more.MAGIC) or docread_more.is_binary(raw[:8192], name)):
            return
        self.text, self.eol, own = T._src_text(raw)
        if not isinstance(own, tuple):
            if own or b"\0" in raw or docread.encoding_of(raw)[0] == "utf-8":
                return                                  # UTF-8 with some bad bytes in it, or not text
            own = "latin-1", b""                        # text in an encoding nobody can guess: this reading keeps every byte
            self.text = raw.decode("latin-1").replace("\r\n", "\n") if self.eol == "\r\n" else raw.decode("latin-1")
        self.enc, self.mark = own
        self.wide = self.enc.startswith(("utf-16", "utf-32"))
        self.odd = _odd_bytes(raw) if not self.wide else b""
        self.words = _words(self.odd.decode(self.enc)) if not self.wide else _words(_odd_text(self.text))
        # Certain, or an Arabic word with its "al-" in it: no other encoding gives those letters. Never true for Windows-1252.
        self.certain = self.wide or self.enc == "cp1256" and (TG.certain(self.enc, self.text) or TG.plausible(self.enc, self.text))
        self.sure = self.certain or self.enc != "latin-1" and TG.certain(self.enc, self.text) and self._as_it_says(TG)
        self.fits = self.sure or self.enc in ("cp1252", "cp1256") and TG.plausible(self.enc, self.text) and (
            not self.words or OE.real_words(self.odd.decode(self.enc)))

    def _as_it_says(self, TG) -> bool:
        """A page can name an encoding it is not in: its words show it."""
        text = self.odd.decode(self.enc)
        if not self.words:
            return True
        return TG.plausible("cp1252", text) if self.enc in ("iso8859-1", "iso8859-15", "iso8859-9") else OE.real_words(text)

    def called(self) -> str:
        return called(self.enc) if self.sure else f"what looks like {called(self.enc)}" if self.fits else "an old encoding"

    def how(self) -> str:
        """What to do in the next command."""
        enc = "utf-16" if self.enc == "utf-16-le" and self.mark else self.enc
        if self.sure or self.fits:
            return f"reading and writing it with encoding='{enc}'"
        return f"reading and writing it in its real encoding, which is not known for sure ('{enc}' keeps every byte)"


def _judge(f: _File, after: bytes) -> Checked:
    from meshpool_harness import docread_more
    if after.startswith(docread_more.MAGIC):
        return NOTHING
    text, now = _unicode(after)
    asked = _asked(f, after, text)
    if asked:
        return asked
    if f.wide:
        if _read_wrongly(f, after, text):
            return _lost(f, after, "read it in another encoding, which left text that no program can read right")
        whole = _without_mark(f, after)
        if whole is not None:
            return _right(f, whole, (f.enc, b""))
        if _broken_utf16(f, after, text, now):
            return _lost(f, after, "left UTF-16 that no program can read")
    if text is None:
        if not f.wide:
            return _mixed(f, after)
        if now is None:
            return NOTHING
        text = now[2]                                   # UTF-16 that is in Windows-1256 now, and the like
    if "\0" in text or docread_more.is_binary(after[:8192], f.name) or (now[0], now[1]) == (f.enc, f.mark):
        return NOTHING
    words = _words(text, marks=True)
    odd = {w for w in words if not w.isascii()}
    shared = len(f.words & odd)
    why = _damage(f, text, words, shared)
    if why:
        return _lost(f, after, why)
    if f.wide or f.certain:
        if f.words and shared and shared * 2 >= min(len(f.words), len(odd)) or not f.words and f.wide and _same_lines(f.text, text):
            return _right(f, text, now)
    elif not text.isascii():                     # the new text is the witness of what the file was in
        got = _witness(f, text, now, odd)
        if got is not None:
            return got
    return _gone(f, text, odd) if shared * 2 <= len(f.words) else NOTHING


def _witness(f: _File, text: str, now: tuple, odd: set) -> Checked | None:
    """The new text has the file's words in the encoding they were in: that one, and no other, may be written again."""
    pairs = OE.Pairs(f.raw, text)
    encs, fits = OE.fitting(pairs, f.enc)
    there = _words("\n".join(a.decode(encs[0]) for a, _ in pairs.some)) if encs else f.words
    if encs and there and len(there & odd) * 2 < min(len(there), len(odd)):
        return None                                     # other content, with a word or two in common
    if not encs:
        shared = len(f.words & odd)
        if not shared or shared * 2 < min(len(f.words), len(odd)):
            return None
    one = [f.enc] if f.sure and f.enc in encs else OE.one_of(encs, text, f.cmd) if encs else []
    enc = one[0] if len(one) == 1 else ""
    if not enc or not (fits or f.sure) or not f.sure and pairs.read(enc, everything=True)[2]:
        if _MEANT.search(f.cmd) or _says(text, f.name) not in (None, _says(f.text, f.name)):
            return NOTHING
        which = " or ".join(map(called, one[:3])) if fits else "which one is not known for sure"
        return Checked(None, f"{f.name} is {called(now[0])} now, but it was in an old encoding ({which}), which the program it is for may "
                       "need; if that change was not asked for, write the same text in the encoding the file had.", True)
    if enc != f.enc:
        f.enc, f.text = enc, f.raw.decode(enc)
        f.eol = "\r\n" if f.text.count("\r\n") * 2 > f.text.count("\n") else "\n"
        f.text = f.text.replace("\r\n", "\n") if f.eol == "\r\n" else f.text
        f.sure = f.fits = False
    if not f.fits and enc not in ("cp1252", "latin-1"):    # those two read anything: it takes more than its words to believe them
        f.fits = OE.real_words("\n".join(a.decode(enc) for a, _ in pairs.some))
        f.sure = f.fits and len(encs) == 1
    return _right(f, text, now)


# ---- what happened to the text ------------------------------------------------------------------------------------------
def _asked(f: _File, after: bytes, text: str | None) -> Checked | None:
    """? stands where its letters were. Letters that the new encoding has may still be there, so the bytes need not be
    plain English: Russian written as Windows-1252 keeps its quotes."""
    if b"?" not in after:
        return None
    much = ET.question_marks(f.text, after.decode("latin-1" if f.wide else f.enc, "replace") if text is None else text,
                             "" if f.wide else f.raw.decode("utf-8", "replace"), f.cmd, () if f.sure else _east(f.raw, f.enc))
    if not much:
        return None
    # A name in the place of which a script writes ???? may have been meant: then nothing is put back
    return _lost(f, after, "wrote ? in the place of " + ("its letters" if much == "all" else "some of its letters"), much == "all")


def _damage(f: _File, text: str, words: set, shared: int) -> str:
    """How the new text shows that the old bytes were read or written wrongly, or ""."""
    had = {ln.rstrip("\r") for ln in _odd_text(f.text).split("\n")}
    lines = {ln.rstrip("\r") for ln in text.split("\n")}
    empty = text.count("\ufffd") > f.text.count("\ufffd")
    if not f.wide:
        for enc, errors in _WRONG:
            if (enc == f.enc) or (enc not in ("utf-8", "ascii") and not f.sure):
                continue
            wrong = f.odd.decode(enc, errors)
            hits = (_words(wrong) & words) - f.words
            same = {ln.rstrip("\r") for ln in wrong.split("\n") if len(ln) > 3} & lines - had
            if max(len(hits), len(same)) > shared and not _reads(f, enc, wrong, text):
                return ("turned its letters into the empty sign U+FFFD" if "\ufffd" in wrong and empty else
                        f"read it as {called(enc)}, which turned its words into nonsense")
    kin = shared or _same_lines(f.text, text)
    if empty and kin:
        return "turned letters into the empty sign U+FFFD"
    if kin and shared and len(_C1.findall(text)) > len(_C1.findall(f.text)):
        return "read it as Latin-1, which lost signs such as curly quotes and the euro"
    return ""


def _reads(f: _File, enc: str, wrong: str, text: str) -> bool:
    """This reading gives real words too, so it cannot be called wrong: a page can name an encoding it is not in, and this
    command may be the repair."""
    from meshpool_harness import text_guess as TG
    enc = "cp1252" if enc == "latin-1" else enc
    if enc in ("utf-8", "ascii") or f.certain:
        return False
    if enc in ("cp1252", "cp1256"):
        return TG.plausible(enc, wrong)
    meant = _MEANT.search(f.cmd) or enc in OE.named_in(f.cmd) or _says(text, f.name) != _says(f.text, f.name)
    return bool(meant) and OE.real_words(wrong)


def _gone(f: _File, text: str, odd: set) -> Checked:
    """The old lines are there without their letters (errors="ignore", iconv -c, strings)."""
    old, new = f.text.split("\n"), [ln.rstrip("\r") for ln in text.split("\n")]
    raws = [] if f.wide else f.raw.split(b"\n")
    if len(raws) != len(old):
        raws = [b""] * len(old)
    kept = [ln.strip() for ln in old if ln.isascii() and ln.strip()]
    left = Counter(map(_known, new))                    # each new line stands for one old line only, wherever it is now
    stay = sum((Counter(kept) & left).values()) * 2 >= len(kept) > 0        # the lines in plain English are still there
    left.subtract(ln.strip() for ln in old if ln.isascii())
    words = said = close = firm = blank = 0             # words: the lines that say something without their letters too
    todo, junk, more = [i for i, ln in enumerate(old) if not ln.isascii()][:MANY], [], len(new) - len(old)
    for i in todo:
        rests = _rests(raws[i], old[i])
        junk += rests
        keys = dict.fromkeys(map(_known, rests))
        says = any(_says_something(x) for x in keys)
        words += says
        rest = next((x for x in sorted(keys, key=len, reverse=True) if left[x] > 0), None)
        near = "" if rest else next((new[k] for k in (i, i + more) if 0 <= k < len(new) and any(_one_edit(x, new[k].strip()) for x in keys)), "")
        if rest or near:
            left[rest or _known(near)] -= 1
            said += bool(rest) and _says_something(rest)
            firm += bool(rest)
            close += not rest
        elif rest is not None:
            left[""] -= 1
            blank += 1
    # A line with one word changed may be a translation, when there are other new letters than those the lost ones left
    close = close if len(odd - _words("\n".join(junk))) * 2 <= len(f.words) else 0
    mine = set(map(_known, junk)) if len(todo) == MANY else ()   # of a long file, more such lines come behind
    other = sum(n for x, n in left.items() if x and n > 0 and x not in mine)     # new lines that come from no old one: another text?
    sure = bool(said + close) and (said + close) * 2 >= words
    if not sure and (firm + close + blank) * 5 >= len(todo) * 4:        # nearly all lines, but what is left of them says little
        dropped = bool(_DROPS.search(f.cmd))
        sure = dropped or other * 2 <= firm + blank and (firm * 2 >= len(todo) or blank > 1 and (stay or firm or other * 5 <= blank))
    if not sure:
        return NOTHING
    return Checked(None, f"Letters are gone from {f.name}: it was in {f.called()}, and this command dropped the letters that are not "
                   f"plain English; if that was not asked for, get its earlier version back, then make the change again, {f.how()}.", True)


def _east(raw: bytes, enc: str) -> list[str]:
    """The text as each encoding of Chinese, Japanese and Korean reads it, where that is possible."""
    out = []
    for e in ("gb18030", "big5", "cp932", "cp949", "euc_jp"):
        try:
            if e != enc:
                out.append(raw.decode(e))
        except UnicodeDecodeError:
            continue
    return out


def _known(ln: str) -> str:
    """A line as it is known again: without blanks around it, or nothing but its blanks."""
    return ln.strip() or ln.strip("\r\n")


def _says_something(rest: str) -> bool:
    """What is left of a line is not found in another text by chance."""
    return len(rest) > 2 and (rest.isspace() or bool(re.search(r"\w", rest))) or len(rest) > 1 and not rest.isascii()


def _rests(ln: bytes, text: str) -> list[str]:
    """What is left of an old line when the bytes that are not UTF-8, or the letters that are not plain English, are dropped.
    Two old letters can be a good UTF-8 one."""
    return [ln.decode("utf-8", "ignore"), ln.decode("ascii", "ignore"), "".join(c for c in text if c.isascii())]


def _one_edit(a: str, b: str) -> bool:
    """b is a with one word changed. A comma or a tag that went too means a column or a paragraph was taken out."""
    if not a or not b or abs(len(a) - len(b)) * 5 > len(a):
        return False
    n = min(len(a), len(b))
    i = next((k for k in range(n) if a[k] != b[k]), n)
    j = next((k for k in range(n - i) if a[-1 - k] != b[-1 - k]), n - i)
    return (i + j) * 10 >= len(a) * 7 and not re.search(r"[^\w ]", a[i:len(a) - j] + b[i:len(b) - j])


def _mixed(f: _File, after: bytes) -> Checked:
    """UTF-8 letters written into a file whose own letters are still in an old encoding."""
    if after.startswith(f.raw) and re.search(r"\.log(?:\.\d+)?$", f.name, re.I):
        return NOTHING                                  # a log a program adds to
    why = "wrote UTF-8 into it, so one file holds two encodings"
    # Whole new lines are enough to say so. To put the earlier bytes back it takes more: the file's encoding is a guess
    weak = _lost(f, after, why, False) if ET.utf8_lines(f.raw, after, f.enc in OE.WIDE_LETTERS) else NOTHING
    typed = any(after.count(w) > f.raw.count(w) for w in _typed(f.cmd))
    if f.sure and f.enc not in OE.WIDE_LETTERS:
        if _RUN.search(f.raw) or not typed and not _RUN.search(after):
            return weak                                 # it was like this before
    elif OE.utf8_words(f.raw) or not typed and not OE.utf8_words(after):
        return weak
    return _lost(f, after, why)


def _typed(cmd: str) -> list[bytes]:
    return [w.encode("utf-8") for w in _words(cmd)]


def _read_wrongly(f: _File, after: bytes, text: str | None) -> bool:
    """A UTF-16 file that was read as UTF-8, Latin-1 and the like. Its mark shows it, or its lines do."""
    texts = [text.lstrip("\ufeff")] if text is not None else []
    if after[:2] not in (b"\xff\xfe", b"\xfe\xff") and b"\0" in after[:4000]:
        texts.append(after.decode("utf-16-le", "replace"))      # node writes "utf16le" without a mark
    if text is None or b"\0" in after[:4000]:  # the start may tell, whatever other bytes are behind it
        texts.append(after.decode("utf-8-sig", "ignore"))
    body = f.raw[len(f.mark):]
    if f.mark:
        for enc, errors in _WRONG:
            head = f.mark.decode(enc, errors)
            start = body[:24].decode(enc, errors)[:3]
            if any(t.startswith(head) or head + start in t or head + start.replace("\0", "") in t for t in texts):
                return True
        if b"??" in after and b"\0" in after[:4000]:     # and what was no letter then was written as ?
            lines = set(body[:1_000_000].decode("utf-8", "replace").encode("ascii", "replace").split(b"\n"))
            if after.startswith(b"??") or any(b"??" in ln and ln in lines for ln in after.split(b"\n")):
                return True
    if text is None:
        return False
    lines, had = {ln.strip("\r") for ln in text.split("\n")}, {ln.strip("\r") for ln in f.text.split("\n")}
    for enc, errors in (("utf-8", "replace"), ("utf-8", "ignore"), ("latin-1", "strict"), ("cp1252", "replace")):
        wrong = body[:1_000_000].decode(enc, errors).replace("\0", "").split("\n")          # the zero bytes taken out too
        wrong = {x for ln in wrong if len(x := ln.strip("\r")) > 1 and not _plain(x)}
        if wrong and len(wrong & lines - had) * 2 >= len(wrong):
            return True
    return False


def _plain(text: str) -> bool:
    return re.fullmatch(r"[\t\x20-\x7e]*", text) is not None


def _without_mark(f: _File, after: bytes) -> str | None:
    """The text of a UTF-16 file that lost only its mark: errors="ignore" drops the two bytes, encoding="utf-16-le" does not
    write them. None when that is not what happened, or when other bytes went too."""
    if not f.mark or len(after) % 2 or after.startswith((b"\xff\xfe", b"\xfe\xff", b"\xef\xbb\xbf")) or b"\0" not in after:
        return None
    try:
        text = after.decode(f.enc)
    except UnicodeError:
        return None
    if _dropped_bytes(f, after) or not _whole(f, after, text):
        return None
    old, new = ({ln.rstrip("\r") for ln in t.split("\n") if ln.strip()} for t in (f.text, text))
    if len(old & new) * 2 < min(len(old), len(new)) or not old & new:
        return None
    try:
        f.raw[len(f.mark):].decode("utf-8")             # no other byte of it can be dropped
    except UnicodeDecodeError:                          # the lines that hold such bytes must be there whole
        risk = {ln.rstrip("\r") for ln in f.text.split("\n") if not _survives(ln.encode(f.enc))}
        if len(risk & new) * 2 <= len(risk):
            return None
    return text


def _survives(raw: bytes) -> bool:
    try:
        return raw.decode("utf-8") is not None
    except UnicodeDecodeError:
        return False


def _dropped_bytes(f: _File, after: bytes) -> bool:
    """An old line stands there without its bytes that are not UTF-8."""
    lines = {ln for ln in f.raw[len(f.mark):].split(b"\n") if len(ln) > 7 and not ln.isascii()}
    there = set(after.split(b"\n")) - lines
    return any(ln.decode("utf-8", "ignore").encode() in there for ln in lines)


def _shifted(f: _File, text: str) -> bool:
    """Read from the wrong byte on: a letter of plain English or a line end is the high half of another sign then."""
    new = {c for c in set(text) - set(f.text) if ord(c) & 255 == 0}
    if new & {"\0", "\u0a00", "\u0d00"}:
        return True                                     # the last two are no letters at all
    some = [c for c in new if 32 <= ord(c) >> 8 < 127]  # a Chinese "one" and the wide blank are such signs too: not many of them
    return len(some) > 3 and sum(map(text.count, some)) * 3 > len(text)


def _broken_utf16(f: _File, after: bytes, text: str | None, now) -> bool:
    if after.startswith(f.raw):
        tail = after[len(f.raw):]
        return len(tail) % 2 > 0 or ET.one_byte_tail(tail, _order(f)) or _narrow(f, tail)
    if (text is None and now or text is not None and now[0] != f.enc and "\0" not in text) and (now[1] or b"\0" not in after[:4000]):
        return False                                    # whole text in another encoding: judged by its words
    if text is not None and now == (f.enc, f.mark):     # it still opens as UTF-16
        return _narrow(f, after) or _shifted(f, text) or ET.bytes_swapped(f.text, text.replace("\r\n", "\n"), True)
    if after.startswith(f.mark or b"\0\0\0"):
        return True
    try:                                                # without its mark, and few plain letters now: its old lines tell
        if not f.mark and set(after.decode(f.enc).split("\n")) & {ln for ln in f.raw.decode(f.enc).split("\n") if len(ln) > 3}:
            return _narrow(f, after)
    except UnicodeError:
        pass
    lines = [ln for ln in f.raw[len(f.mark):].split(b"\n")[:200] if len(ln.strip(b"\0\r ")) > 7]
    if any(x in after for ln in lines for x in (ln, ln.decode("utf-8", "replace").encode(), ln.decode("utf-8", "ignore").encode(),
                                                ln.decode("latin-1").encode())):
        return True
    if not f.mark or b"\0" not in after[:4000]:
        return False
    there = len(f.words & _words(after.decode(f.enc, "ignore")))
    if now == (f.enc, b"") and not len(after) % 2 and there * 2 >= len(f.words) and _whole(f, after, text):
        return False                                    # whole, only the mark is gone
    return there * 4 > len(f.words) or ET.kin(f.raw[len(f.mark):], after)      # its own words, or what is left of them


def _narrow(f: _File, part: bytes) -> bool:
    """Letters of one byte each stand in UTF-16. Two of them read as one Chinese letter, and some real Chinese letters are
    two such bytes, so the stretch must be words the command says, or far more likely as plain letters."""
    if any(part.count(w) > f.raw.count(w) for w in _typed(f.cmd)) or len(OE.utf8_words(part)) > len(OE.utf8_words(f.raw)):
        return True
    text, had = part.decode(f.enc, "replace").removeprefix("\ufeff"), set(f.text.split("\n"))
    lines = [ln for ln in text.split("\n") if ln.rstrip("\r") not in had]
    if any(ET.one_byte_front(ln, f.enc, had) for ln in lines):
        return True
    new = "\n".join([*lines, ""])
    for m in _NARROW.finditer(new):
        said = b"".join(ord(c).to_bytes(2, _order(f)) for c in m.group()).decode("latin-1")
        if len(said) > 3 and re.fullmatch(r"[\t\r\n\x20-\x7e]+", said) and said.strip() in f.cmd and said.encode() not in f.raw:
            return True
    return ET.one_byte_letters(new, _order(f), set(f.text))


def _whole(f: _File, after: bytes, text: str) -> bool:
    """UTF-16 that lost its mark, and nothing in it is anything else. The command read it as something else, so any doubt counts."""
    return not (_shifted(f, text) or _narrow(f, after) or _narrow_end(f, after)
                or ET.bytes_swapped(f.text, text.replace("\r\n", "\n"), False))


def _narrow_end(f: _File, after: bytes) -> bool:
    """The last line may be one of one byte per letter. In a file that lost its mark any doubt is enough: it is wrong now."""
    end = b"\n\0" if _order(f) == "little" else b"\0\n"
    last = after[(after.rfind(end) + 2) if end in after else 0:]
    return last not in f.raw and ET.one_byte_tail(last, _order(f), sure=False)


def _order(f: _File) -> str:
    return "big" if f.enc.endswith("be") else "little"


# ---- what to do about it ------------------------------------------------------------------------------------------------
def _lost(f: _File, after: bytes, why: str, put_back: bool = True) -> Checked:
    mine = f.mine and put_back
    if mine and after.startswith(f.raw):                # what a program added is not thrown away: only what the command says itself
        tail = after[len(f.raw):].decode("utf-8", "replace")
        mine = any(w in f.cmd for w in re.findall(r"\w{2,}", tail))
    if mine:
        return Checked(f.raw, f"{f.name} was not changed: it is in {f.called()} and this command {why}, so its earlier content was "
                       f"put back; make the change again, {f.how()}.", True)
    return Checked(None, f"{f.name} is damaged: it was in {f.called()} and this command {why}; get its earlier version back, "
                   f"then make the change again, {f.how()}.", True)


def _right(f: _File, text: str, now: tuple) -> Checked:
    """The new text has the file's own words, in another encoding than the file had."""
    from meshpool_harness import text_guess as TG
    from meshpool_harness.core import tools as T
    is_now = called(now[0]) + (" without its byte-order mark" if f.wide and f.mark and now == (f.enc, b"") else "")
    if not (f.fits or f.sure):                          # its "words" are nonsense: the bytes are safe only if nothing was typed
        if _MEANT.search(f.cmd) or {w for w in _words(text)} - _words(f.text):
            return Checked(None, f"{f.name} is {is_now} now and may read as nonsense: it was in {f.called()}; look at its words, and if "
                           f"they are wrong, get its earlier version back and make the change again, {f.how()}.", True)
    elif now[0] != f.enc and _MEANT.search(f.cmd) or (now[0] == "utf-8" and TG.to_utf8(f.enc, f.text, text, f.name)):
        return NOTHING
    says = _says(text, f.name)
    if says and says != _says(f.text, f.name):          # it names another encoding now than it did, and it is not UTF-8
        return NOTHING if says == now[0] else Checked(None, f"{f.name} names {called(says)} as its encoding now, but this command saved it "
                                                      f"as {is_now}; write the same text with encoding='{says}'.", True)
    if f.eol == "\r\n" and "\\r" not in f.cmd and "`r" not in f.cmd:
        text = text.replace("\r\n", "\n").replace("\n", "\r\n")
    try:
        data = f.mark + T._fit(text, (f.enc, f.mark), f.name).encode(f.enc)
    except UnicodeEncodeError:
        return Checked(None, f"{f.name} was in {f.called()}, which has no sign for some of the new characters, so it is {is_now} now.")
    if not f.mine:
        return Checked(None, f"{f.name} was in {f.called()} and this command saved it as {is_now}, which the program it is for may not "
                       f"read; if that was not asked for, write the same text with encoding='{f.enc}'.", True)
    return Checked(data, f"{f.name} is in {f.called()} and this command saved it as {is_now}, so the new text was put back into the "
                   "old encoding; if UTF-8 is wanted, run it again with the comment \"convert to UTF-8\" in the command.")


def _says(text: str, name: str) -> str | None:
    """The encoding a page, an XML file or a script names itself, as Python knows it."""
    from meshpool_harness import text_guess as TG
    try:
        return codecs.lookup(TG._said(text, name) or "").name
    except (LookupError, UnicodeError):
        return None


# ---- small parts ---------------------------------------------------------------------------------------------------------
def _words(text: str, marks: bool = False) -> set[str]:
    """The different words with a letter outside plain English, of two letters or more. marks: those with a ? too."""
    some = "\n".join(w for w in set(text.split()) if not w.isascii() or (marks and "?" in w))
    return {w for w in _WORD.findall(some) if len(w) > 1 and (not w.isascii() or (marks and "?" in w))}


def _odd_bytes(raw: bytes) -> bytes:
    out, size = [], 0
    for ln in raw.split(b"\n"):
        if not ln.isascii():
            out.append(ln[:SAMPLE])
            size += len(out[-1])
            if size >= SAMPLE:
                break
    return b"\n".join(out)


def _odd_text(text: str) -> str:
    out, size = [], 0
    for ln in text.split("\n"):
        if not ln.isascii():
            out.append(ln[:SAMPLE])
            size += len(out[-1])
            if size >= SAMPLE:
                break
    return "\n".join(out)


def _bare_lines(text: str) -> set[str]:
    return {b for ln in text[:SAMPLE].split("\n") if len(b := re.sub(r"[^A-Za-z0-9]+", " ", ln).strip()) > 2}


def _same_lines(old: str, new: str) -> bool:
    """Half of the lines are the same in their plain letters and digits, so one text was made from the other."""
    a, b = _bare_lines(old), _bare_lines(new)
    return bool(a) and len(a & b) * 2 >= min(len(a), max(len(b), 1))


def _unicode(raw: bytes) -> tuple[str | None, tuple | None]:
    """(text, (encoding, mark)) of UTF-8 or UTF-16; (None, (encoding, mark, text)) in an old encoding; (None, None)."""
    from meshpool_harness.core import tools as T
    text, _eol, own = T._src_text(raw)
    if isinstance(own, tuple):
        body = raw[len(own[1]):].decode(own[0])
        return (body, own) if own[0].startswith("utf") else (None, (*own, body))
    try:
        return raw.decode("utf-8-sig"), ("utf-8", b"\xef\xbb\xbf" if own else b"")
    except UnicodeDecodeError:
        return None, None


def _start(raw: bytes) -> bytes:
    """The first megabyte, cut after a line (an even number of bytes, so UTF-16 stays whole)."""
    end = raw.rfind(b"\n", 0, 1_000_000) + 1 or min(len(raw), 1_000_000)
    return raw[:end + end % 2] if raw.startswith((b"\xff\xfe", b"\xfe\xff")) or b"\0" in raw[:4000] else raw[:end]


def _names(cmd: str, name: str) -> bool:
    """The command names this file, by its name or by a pattern such as *.txt."""
    cmd, name = (unicodedata.normalize("NFC", x).casefold() for x in (cmd, name))
    plain = re.sub(r"\\([ '\"()&\[\]])", r"\1", cmd)
    if any(re.search(r"(?<![\w.-])" + re.escape(name) + r"(?![\w-]|\.\w)", c) for c in {cmd, plain}):
        return True
    for word in re.split(r"[\s'\"`;|&()=,<>]+", cmd):
        last = re.split(r"[\\/]", word)[-1]
        if re.search(r"[*?]", last) and re.search(r"\w", last) and fnmatch.fnmatchcase(name, last):
            return True
    return False


def _in_git(path) -> bool:
    try:
        return any((d / ".git").exists() for d in Path(path).parents)
    except OSError:
        return False


def called(enc: str) -> str:
    """An encoding as people write it."""
    known = {"utf-8": "UTF-8", "utf-16-le": "UTF-16", "utf-16-be": "UTF-16", "latin-1": "Latin-1", "ascii": "ASCII"}
    return known.get(enc) or re.sub(r"^CP125", "Windows-125", enc.upper()).replace("ISO8859", "ISO-8859").replace("_", "-")
