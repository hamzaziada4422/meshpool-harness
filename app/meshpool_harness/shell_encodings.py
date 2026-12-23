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
  It costs up to about a quarter of a second for 1 MB, nothing to speak of when `before` is UTF-8. Of a file over BIG only the start is looked
  at, and nothing is put in its place.

How it decides. Only the bytes say what happened; the command says what was meant, and whether it can be run again.
  - The words are right and the file is UTF-8 now: the same text in the old encoding.
  - The words are what the old bytes give when they are read wrongly, or two encodings are in one file, or UTF-16 is
    broken: the earlier bytes, when the command names the file and it is not in a Git repository. Else only a sentence.
  - The letters are simply not there any more: only a sentence. It may be what was asked for.
An encoding that is only a guess (text_guess) is not enough to replace bytes. Something else must say the same: the new
text has the very words those bytes give, or signs that are wrong in every encoding (U+FFFD, ? in the place of letters).
"""
from __future__ import annotations

import codecs
import fnmatch
import re
import unicodedata
from pathlib import Path
from typing import NamedTuple

BIG = 4_000_000                 # above this only the first megabyte is judged
SAMPLE = 100_000                # this much of the lines with letters outside plain English is enough to know a reading


class Checked(NamedTuple):
    data: bytes | None = None
    note: str = ""
    tell: bool = False


NOTHING = Checked()

_WORD = re.compile("[A-Za-z?\x80-\U0010ffff]+")
_RUN = re.compile(rb"(?:[\xc2-\xdf][\x80-\xbf]|[\xe0-\xef][\x80-\xbf]{2}|[\xf0-\xf4][\x80-\xbf]{3}){2,}")
_ASCII_RUN = re.compile(rb"[\t\x20-\x7e]{4,}")
_C1 = re.compile("[\x80-\x84\x86-\x9f]")
_CJK = re.compile("[\u2e80-\u9fff\uac00-\ud7af]")
_GIT = re.compile(r"""(?:^|[\s;&|("'`])(?:git|hg|svn|jj)(?:\.exe)?(?:\s+-{1,2}[\w-]+(?:[= ](?!-)\S+)?)*?\s+(?:checkout|switch|restore|reset|"""
                  r"""pull|merge|rebase|stash|apply|am|cherry-pick|revert|clone|worktree|submodule|bisect|update|up|clean)\b""", re.M)
_MEANT = re.compile(r"\b(?:iconv|recode|uconv|enconv|nkf|transcod\w*)\b|re-?encod\w*|utf[-_]?8[-_]?(?:sig|bom)\b|"
                    r"conver[a-z]*[^\n]{0,60}?(?:utf|unicode)|(?:\bto|\binto|2)[ _-]*(?:utf|unicode)", re.I)
# Readings a model tries on a file it takes for something else.
_WRONG = (("utf-8", "replace"), ("ascii", "replace"), ("latin-1", "strict"), ("cp1252", "replace"), ("cp1256", "replace"),
          ("utf-8", "backslashreplace"), ("cp1251", "replace"), ("cp1250", "replace"), ("cp437", "strict"), ("cp850", "strict"),
          ("cp720", "strict"), ("iso8859-6", "replace"), ("mac-roman", "strict"))
# What a file may be in when the guess says Windows-1252 or Windows-1256 and its words do not fit.
_OTHERS = ("cp1251", "koi8-r", "cp866", "cp1250", "iso8859-2", "cp1253", "cp1254", "cp1255", "cp1256", "cp1257", "cp1258", "cp874",
           "cp932", "gb18030", "big5", "cp949", "euc_jp", "iso8859-5", "iso8859-6", "iso8859-8", "mac-cyrillic")


def check(path, before: bytes | None, after: bytes | None, command, in_git: bool | None = None) -> Checked:
    """See the module's docstring: (bytes to put in place or None, a sentence for the model or "", tell the person)."""
    try:
        if not before or not after or before == after or not after.strip():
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
        from meshpool_harness import docread_more, text_guess as TG
        from meshpool_harness.core import tools as T
        self.name, self.raw, self.cmd, self.enc, self.mine = name, raw, cmd, None, False
        wide = raw.startswith((b"\xff\xfe", b"\xfe\xff"))
        if not wide and (raw.startswith(docread_more.MAGIC) or docread_more.is_binary(raw[:8192], name)):
            return
        self.text, self.eol, own = T._src_text(raw)
        if not isinstance(own, tuple):
            return
        self.enc, self.mark = own
        self.wide = self.enc.startswith(("utf-16", "utf-32"))
        self.odd = _odd_bytes(raw) if not self.wide else b""
        self.words = _words(self.odd.decode(self.enc)) if not self.wide else _words(_odd_text(self.text))
        # Certain, or an Arabic word with its "al-" in it: no other encoding gives those letters. Never true for Windows-1252.
        self.sure = TG.certain(self.enc, self.text) or (self.enc == "cp1256" and TG.plausible(self.enc, self.text))
        self.fits = self.sure or TG.plausible(self.enc, self.text)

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
    if f.wide and _broken_utf16(f, after, text, now):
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
    if f.words and shared and shared * 2 >= min(len(f.words), len(odd)) or not f.words and f.wide and _same_lines(f.text, text):
        return _right(f, text, now)
    if not f.sure and odd:                              # the words are right in another encoding: that is the file's own
        for enc in _OTHERS:
            try:
                there = _words(f.odd.decode(enc))
                if there and len(there & odd) * 2 >= min(len(there), len(odd)) and f.raw.decode(enc).encode(enc) == f.raw:
                    f.enc, f.sure, f.fits, f.text = enc, True, True, f.raw.decode(enc)
                    return _right(f, text, now)
            except UnicodeError:
                continue
    return _gone(f, text) if len(odd) * 2 <= len(f.words) else NOTHING


# ---- what happened to the text ------------------------------------------------------------------------------------------
def _damage(f: _File, text: str, words: set, shared: int) -> str:
    """How the new text shows that the old bytes were read or written wrongly, or ""."""
    had = {ln.rstrip("\r") for ln in _odd_text(f.text).split("\n")}
    lines = {ln.rstrip("\r") for ln in text.split("\n")}
    asked = {_with("?", w) for w in f.words}
    if len({w for w in asked if len(w) > 1} & words) > max(shared, len(f.words) // 4):
        return "wrote ? in the place of its letters"
    empty = text.count("\ufffd") > f.text.count("\ufffd")
    if not f.wide:
        for enc, errors in _WRONG:
            if (enc == f.enc) or (enc not in ("utf-8", "ascii") and not f.sure):
                continue
            wrong = f.odd.decode(enc, errors)
            hits = (_words(wrong) & words) - f.words
            same = {ln.rstrip("\r") for ln in wrong.split("\n") if len(ln) > 3} & lines - had
            if max(len(hits), len(same)) > shared and not _reads(enc, wrong):
                return ("turned its letters into the empty sign U+FFFD" if "\ufffd" in wrong and empty else
                        f"read it as {called(enc)}, which turned its words into nonsense")
    kin = shared or _same_lines(f.text, text)
    if empty and kin:
        return "turned letters into the empty sign U+FFFD"
    if kin and shared and len(_C1.findall(text)) > len(_C1.findall(f.text)):
        return "read it as Latin-1, which lost signs such as curly quotes and the euro"
    return ""


def _reads(enc: str, text: str) -> bool:
    """This reading gives real words too, so it cannot be called wrong (a page can name an encoding it is not in)."""
    from meshpool_harness import text_guess as TG
    enc = "cp1252" if enc == "latin-1" else enc
    return enc in ("cp1252", "cp1256") and TG.plausible(enc, text)


def _gone(f: _File, text: str) -> Checked:
    """The old lines are there without their letters (errors="ignore", iconv -c, strings)."""
    old, new = ([ln.rstrip("\r") for ln in t.split("\n")] for t in (f.text, text))
    there, looked, hits = set(new), 0, 0
    pairs = zip(old, new) if len(old) == len(new) else ((ln, "") for ln in old)
    for a, b in pairs:
        if a.isascii():
            continue
        bare = "".join(c for c in a if c.isascii())
        kept = bare if f.wide else a.encode(f.enc, "ignore").decode("utf-8", "ignore")       # two old letters can be a good UTF-8 one
        if len(bare) < 3 or not (re.search(r"\w", bare) or bare.count(" ") > 2):
            continue
        looked += 1
        hits += bare in there or kept in there or _one_edit(bare, b) or _one_edit(kept, b)
        if looked >= 2000:
            break
    if not hits or hits * 2 < looked:
        return NOTHING
    return Checked(None, f"Letters are gone from {f.name}: it was in {f.called()}, and this command dropped every letter that is not "
                   f"plain English; if that was not asked for, get its earlier version back, then make the change again, {f.how()}.", True)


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
    if after.startswith(f.raw) and re.search(r"\.log(?:\.\d+)?$", f.name, re.I) or _RUN.search(f.raw):
        return NOTHING                                  # a log a program adds to, or a file that was like this before
    typed = [w.encode("utf-8") for w in _words(f.cmd)]
    if not _RUN.search(after) and not any(after.count(w) > f.raw.count(w) for w in typed):
        return NOTHING
    return _lost(f, after, "wrote UTF-8 into it, so one file holds two encodings")


def _broken_utf16(f: _File, after: bytes, text: str | None, now) -> bool:
    if after.startswith(f.raw):
        tail = after[len(f.raw):]
        return bool(_ASCII_RUN.search(tail) or _RUN.search(tail) or len(tail) % 2)
    if text is None and now or text is not None and now[0] != f.enc and "\0" not in text:
        return False                                    # whole text in another encoding: judged by its words
    if text is not None and now[0] == f.enc:            # it still opens as UTF-16
        if _CJK.search(f.text):
            return False
        return any(r.search(after) and not r.search(f.raw) for r in (_ASCII_RUN, _RUN))
    if after.startswith(f.mark or b"\0\0\0"):
        return True
    lines = [ln for ln in f.raw[len(f.mark):].split(b"\n")[:200] if len(ln.strip(b"\0\r ")) > 7]
    return any(x in after for ln in lines for x in (ln, ln.decode("utf-8", "replace").encode(), ln.decode("utf-8", "ignore").encode(),
                                                    ln.decode("latin-1").encode()))


# ---- what to do about it ------------------------------------------------------------------------------------------------
def _lost(f: _File, after: bytes, why: str) -> Checked:
    mine = f.mine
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
    is_now = called(now[0])
    if not (f.fits or f.sure):                          # its "words" are nonsense: the bytes are safe only if nothing was typed
        if _MEANT.search(f.cmd) or {w for w in _words(text)} - _words(f.text):
            return Checked(None, f"{f.name} is {is_now} now and may read as nonsense: it was in {f.called()}; look at its words, and if "
                           f"they are wrong, get its earlier version back and make the change again, {f.how()}.", True)
    elif _MEANT.search(f.cmd) or (now[0] == "utf-8" and TG.to_utf8(f.enc, f.text, text, f.name)):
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
def _with(sign: str, word: str) -> str:
    return re.sub(r"[^\x00-\x7f]", sign, word)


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
