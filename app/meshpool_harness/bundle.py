"""Several files as one zip: the zip itself, and whether a message asks for one. No model, no network, no server.
ui/bundle_api.py decides which files go in; tests/test_bundle.py holds the contract."""
from __future__ import annotations

import os
import re
import time
import unicodedata
import zipfile
from pathlib import Path

from meshpool_harness.core.deliver import DELIVERABLE, SaveError

_CHUNK = 1 << 20
# Already packed: stored as they are, so a long video does not keep the computer busy for nothing.
_PACKED = {".docx", ".xlsx", ".xlsm", ".pptx", ".docm", ".odt", ".ods", ".odp", ".zip", ".epub", ".png", ".jpg", ".jpeg",
           ".gif", ".webp", ".mp3", ".mp4", ".mov", ".m4a", ".webm", ".woff", ".woff2", ".7z", ".gz", ".rar"}
_DEVICE = re.compile(r"^(?:con|prn|aux|nul|conin\$|conout\$|com[0-9\u00b9\u00b2\u00b3]|lpt[0-9\u00b9\u00b2\u00b3])\s*(?:\.|$)", re.I)


class _Unreadable(Exception):
    """A source that stopped answering halfway: args[0] is its place in the list."""


# ------------------------------------------------------------------------------------------------ names
def safe_name(name: str) -> str:
    """A path for inside the zip that Windows, macOS and Linux all unpack to the name the person sees."""
    parts = []
    for part in unicodedata.normalize("NFC", str(name)).replace("\\", "/").split("/"):
        part = re.sub(r'[<>:"|?*\x00-\x1f\x7f]', "_", part).rstrip(" .").lstrip()
        if not part:                             # "", ".", "..": never a way up or an absolute path
            continue
        parts.append("_" + part if _DEVICE.match(part) else part)
    return "/".join(parts) or "file"


def _free(name: str, taken: set) -> str:
    """The name, or "name (2).ext" when the zip has it already (Windows and macOS read Report and report as one)."""
    head, slash, base = name.rpartition("/")
    stem, ext = os.path.splitext(base)
    n, i = name, 2
    while n.casefold() in taken:
        n = f"{head}{slash}{stem} ({i}){ext}"
        i += 1
    taken.add(n.casefold())
    return n


# ------------------------------------------------------------------------------------------------ what may go in
def _refused(src: Path, root) -> str:
    """"link" or "hidden" for a file that is not the chat's own: reached through a link, in a hidden folder or outside."""
    if root is None:
        return ""
    root = Path(root)
    p = Path(os.path.normpath(src))
    try:
        rel = p.relative_to(os.path.normpath(root))
    except ValueError:
        return "link"
    at = Path(os.path.normpath(root))
    for part in rel.parts:
        if part.startswith("."):
            return "hidden"
        at = at / part
        if at.is_symlink():
            return "link"
    try:
        p.resolve().relative_to(root.resolve())      # a Windows junction is no symlink, but it resolves elsewhere
    except (ValueError, OSError):
        return "link"
    return ""


def _state(src: Path) -> str:
    try:
        if not src.exists():
            return "gone"
        if not src.is_file():                        # a pipe would wait for ever
            return "locked"
        with open(src, "rb") as f:
            f.read(1)
    except FileNotFoundError:
        return "gone"
    except OSError:
        return "locked"
    return ""


def _info(src: Path, name: str) -> zipfile.ZipInfo:
    size, when = 0, time.localtime()
    try:
        st = src.stat()
        size, when = st.st_size, time.localtime(st.st_mtime)
    except (OSError, ValueError, OverflowError):
        pass
    at = tuple(when[:6]) if 1980 <= when[0] <= 2107 else (1980, 1, 1, 0, 0, 0)
    z = zipfile.ZipInfo(name, at)
    z.compress_type = zipfile.ZIP_STORED if src.suffix.lower() in _PACKED else zipfile.ZIP_DEFLATED
    z.external_attr = 0o100644 << 16
    z.file_size = size
    return z


def _write(tmp: Path, rows: list) -> None:
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
        for i, (src, name) in enumerate(rows):
            info = _info(src, name)
            try:
                f = open(src, "rb")
            except OSError as e:
                raise _Unreadable(i) from e
            # past 1 GB the entry is ZIP64: it may grow while it is copied, and the size is written before the data
            with f, z.open(info, "w", force_zip64=info.file_size > 1 << 30) as out:
                while True:
                    try:
                        data = f.read(_CHUNK)
                    except OSError as e:
                        raise _Unreadable(i) from e
                    if not data:
                        break
                    out.write(data)


def write_zip(dst, items, root=None) -> dict:
    """Write the zip. items: (source, name in the zip) or (source, name, root of that source). Returns {path, name,
    size, count, left_out: [{name, why: gone|locked|link|hidden}]}. Raises SaveError with a plain sentence."""
    dst, rows, left, seen = Path(dst), [], [], set()

    def leave(name, why):
        if {"name": name, "why": why} not in left:
            left.append({"name": name, "why": why})
    for item in items:
        src, name, base = Path(item[0]), str(item[1]), item[2] if len(item) > 2 else root
        key = (os.path.normpath(src), name)
        if key in seen:
            continue
        seen.add(key)
        why = _refused(src, base) or _state(src)
        if why:
            leave(name, why)
        else:
            rows.append((src, name))
    tmp = dst.parent / f".meshpool-{dst.name}.part"
    try:
        while rows:
            taken: set = set()
            try:
                dst.parent.mkdir(parents=True, exist_ok=True)
                _write(tmp, [(src, _free(safe_name(name), taken)) for src, name in rows])
                break
            except _Unreadable as e:                 # nothing half read stays in: written again without that file
                leave(rows[e.args[0]][1], "locked")
                rows = [r for i, r in enumerate(rows) if i != e.args[0] and not _state(r[0])]
                for item in items:
                    if _state(Path(item[0])) and not _refused(Path(item[0]), item[2] if len(item) > 2 else root):
                        leave(str(item[1]), _state(Path(item[0])))
        if not rows:
            raise SaveError(_nothing(left))
        os.replace(tmp, dst)
        size = dst.stat().st_size
    except OSError as e:
        if getattr(e, "errno", None) in (28, 122):
            raise SaveError("Your disk is full, so the zip could not be saved. Free some space and try again.") from e
        if isinstance(e, PermissionError):
            raise SaveError(f"meshpool may not write to {dst.parent}, so the zip could not be saved. Allow it in your "
                            "computer's privacy settings and try again.") from e
        raise SaveError(f"The zip could not be saved to {dst.parent}: {e.strerror or e}.") from e
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
    return {"path": str(dst), "name": dst.name, "size": size, "count": len(rows), "left_out": left}


def _nothing(left: list) -> str:
    if left and all(x["why"] == "gone" for x in left):
        return ("That file is no longer there, so no zip was made. Ask for it again." if len(left) == 1 else
                "Those files are no longer there, so no zip was made. Ask for them again.")
    if left and all(x["why"] in ("gone", "locked") for x in left):
        return "The files could not be read, so no zip was made. Close them in other apps and try again."
    return "There are no files to save here yet."


# ------------------------------------------------------------------------------------------------ does a message ask for it
EXT = "|".join(sorted({*DELIVERABLE, "doc", "xls", "ppt", "css", "js", "py", "ts", "xml", "yaml", "yml", "sql", "log", "m4a",
                       "heic", "psd", "ai", "7z", "rar"}, key=len, reverse=True))
FILE_RX = re.compile(r"[^\s,;:\"'`()<>\u201c\u201d]+\.(?:" + EXT + r")(?![\w]|\.\w)", re.I)
_NOUN = (r"(?:files?|documents?|docs?|letters?|memos?|reports?|decks?|slides?|presentations?|spreadsheets?|workbooks?|sheets?|"
         r"excels?|excel (?:files?|models?|trackers?)|word (?:files?|documents?)|models?|trackers?|pictures?|images?|charts?|"
         r"pdfs?|invoices?|contracts?|notes?|pages?|posters?|cards?|invites?|certificates?|cvs?|website|site|summar(?:y|ies)|"
         r"versions?|results?|outputs?|lot)")
_NUM = r"(?:two|three|four|five|six|seven|eight|nine|ten|\d{1,3})"
_ADJ = r"(?:[\w'-]+ ){0,2}?"
_THESE = (rf"(?:(?:these|those)(?: {_NUM})?(?: {_ADJ}{_NOUN})?(?! \w+s\b)|(?:them|'?em)(?: all| both)?|both(?: of (?:them|these|those))?"
          rf"(?: (?:the )?{_ADJ}{_NOUN})?|all {_NUM}|(?:the |all (?:of )?the |all (?:of )?)?(?:{_NUM} )?{_ADJ}{_NOUN})")
_ALL = (r"(?:everything|the (?:whole )?lot|(?:all|the whole) of (?:it|them|this)|it all|them all|"
        r"all (?:of )?(?:the |my |these |those |your )?(?:files|documents|docs|results|outputs))")
_ZIPN = r"(?:zip(?:[- ]?(?:file|archive|folder))?|archive|compressed (?:file|folder))"
_VERB = re.compile(r"(?<![\w.-])(?:zip(?: up)?|archive|compress|bundle(?: up)?|pack(?: up)?|package(?: up)?)(?= )(?! (?:through|past|by|along)\b)", re.I)
_INTO_ZIP = re.compile(rf"\b(?:in|into|as|to|inside) (?:(?:a|an|one|the|single) )*{_ZIPN}\b", re.I)
_A_ZIP = re.compile(rf"\b(?:make|create|give|send|get|want|need|have|download|export|save|prepare|build|do)\b[^.?!]*?"
                    rf"\b(?:a|one) (?:single )?{_ZIPN}\b", re.I)
_NOT_ZIP = re.compile(r"\bzip ?codes?\b|\bpostcodes?\b|\bzip(?:per|ped|s|ping)\b", re.I)
_UNDO_ZIP = re.compile(r"\b(?:unzip|unpack|extract|decompress)\w*\b", re.I)
_EXCEPT = re.compile(r"\b(?:except|excluding|excepting|other than|apart from|aside from|leave out|without|all but|everything but|"
                     r"but not|not the)\b|ما عدا|باستثناء|بدون|(?<!\w)الا(?!\w)", re.I)
_MANY = re.compile(r"\b(?:zips|archives|separate|each|every|individually)\b", re.I)
_NEGATED = re.compile(r"\b(?:do not|don'?t|no need|never|not to|stop|instead of|rather than|can'?t|cannot|couldn'?t|didn'?t)\b", re.I)
_QUESTION = re.compile(r"^(?:and |so |but |also )?(?:how|what|why|where|which|when|who|whose|is|are|was|were|does|did|do|"
                       r"has|have|should|explain|tell me)\b", re.I)
_CODE = re.compile(r"\b(?:script|function|code|macro|program|command|button|endpoint|api|class|test|bug|feature|python|"
                   r"javascript|lists?|arrays?|columns?|iterators?|dataframes?)\b", re.I)
_THEIRS = re.compile(r"\b(?:in|from|on|of|inside|under) (?:my|this|that|the|our) (?:[\w'-]+ )?(?:folder|directory|desktop|"
                     r"downloads|documents|computer|drive|project|repo)\b|\b(?:my|our|this|that|the) (?:[\w'-]+ )?(?:folder|"
                     r"directory|desktop|downloads|repo)\b(?! of)", re.I)
_ELSE = re.compile(r"\b(?:in|into|as|to) (?:(?:a|an|one|the|single) )+(?:[\w-]+ )?(?:deck|pdf|document|report|table|sheet|"
                   r"spreadsheet|workbook|slide|page|email|presentation|doc|docx|letter|list|paragraph|summary)\b", re.I)
_REST = re.compile(r"^(?:[\s,.!:]|please|pls|thanks?(?: you)?|now|again|together|at once|for me|so far|as well|too|"
                   r"(?:that )?you(?: have|'ve)? (?:made|created|built|wrote|written|did|have)|(?:in|from) this (?:chat|conversation)|"
                   r"(?:in|as|into) (?:a |one |the |single )*(?:file|folder|go|" + _ZIPN + r")|(?:here|back))*$", re.I)
_SEND = re.compile(r"\b(?:send|give|get|hand|download|save|export|share|let me have)(?: (?:me|us))?(?: over)? ", re.I)
# Arabic, read without its vowel signs and with one alef, ya and ta (see _plain)
_AR_ZIP = r"(?:zip|زيب|ملف (?:واحد )?مضغوط|ارشيف(?: واحد)?|مجلد مضغوط)"
_AR_ALL = r"(?:كل (?:شيء|شي|شئ|حاجه|الملفات|المستندات|الوثائق|ملفاتي)|جميع (?:الملفات|المستندات|الوثائق)|الملفات (?:كلها|جميعها)|كلها|كلهم)"
_AR_THESE = (r"(?:(?:هذه|هذي|هاي|هذول|هاذي|تلك|دي|هذين) ?(?:الملف(?:ات|ين)|المستندات|الوثائق|الرسائل|التقارير|الاثنين)?|الملفات|"
             r"الملفين|المستندين|المستندات|الرسالتين|الرسائل|التقارير|كلا الملفين|كليهما|الاثنين|\S*(?:ها|هم|هما))")
_AR_VERB = r"(?<!\w)(?:و|ثم |ف)?(?:اضغط|ضغط|تضغط|ازيب|زيب)"
_AR_SEND = r"(?<!\w)(?:ارسل|ابعث|ابعت|اعطني|اعطيني|عطني|هات|نزل|حمل|احفظ|صدر)(?:ي)?"


def _plain(text: str) -> str:
    t = unicodedata.normalize("NFC", str(text or "")).split("\u200b")[0]
    t = re.sub(r"```.*?```", " ", t, flags=re.S)
    t = re.sub(r"^(?:>|Attached files \(in |The user's own files? (?:is|are) at: ).*$", " ", t, flags=re.M)   # not their own words
    t = re.sub("[\u064b-\u0652\u0640\u200e\u200f\u2066-\u2069]", "", t).replace("\u2019", "'")
    return t.translate(str.maketrans("أإآىة", "ااايه"))


def _clauses(text: str) -> list[str]:
    return [" ".join(c.split()) for c in re.split(r"[.!?؟;\n]+(?=\s|$)|\n+", text) if c.strip()]


def asks(text: str) -> str:
    """Does the message ask for the chat's files in one go: "all" (send me everything), "these" (zip them), or ""."""
    t = _plain(text)
    if len(t) > 6000:                                # a long paste: the request stands at its start or its end
        t = t[:1500] + "\n" + t[-1500:]
    if _EXCEPT.search(t) and re.search(r"zip|archive|everything|all|كل|ضغط|مضغوط", t, re.I):
        return ""
    got = ""
    for c in _clauses(t):
        got = _asks_ar(c) or _asks_en(c) or got
    return got


def _asks_ar(c: str) -> str:
    if not re.search("[\u0600-\u06ff]", c) or re.search(r"فك (?:ال)?ضغط|فك|استخر|(?<!\w)(?:لا|ما|كيف|ليش|لماذا|هل يوجد|ما هو) ", c):
        return ""
    end = rf"(?: (?:من فضلك|لو سمحت|رجاء|الان|في|كـ?|ب|ك)? ?(?:{_AR_ZIP}|ملف واحد)?)*[\s،,.]*$"
    if re.search(rf"{_AR_SEND}(?: لي| لنا)? {_AR_ALL}{end}", c, re.I):
        return "all"
    zipped = re.search(rf"(?:في|الي|ك|ب|داخل) ?(?:ملف )?{_AR_ZIP}", c, re.I) or re.search(rf"{_AR_VERB}(?:ها|هم|هما|هن)(?!\w)", c)
    zipped = zipped or re.search(rf"{_AR_VERB} (?:لي )?(?:{_AR_ALL}|{_AR_THESE}|\S+\.(?:{EXT}))", c, re.I)
    if not zipped or re.search(r"اضغط (?:علي|هنا|زر|الزر)", c):
        return ""
    if re.search(_AR_ALL, c):
        return "all"
    return "these" if re.search(_AR_THESE, c) or FILE_RX.search(c) else ""


def _asks_en(c: str) -> str:
    c = re.sub(r"^(?:hi|hello|hey|ok(?:ay)?|great|thanks?|please|perfect|good|yes)[, ]+", "", c, flags=re.I)
    if _QUESTION.search(c) or _UNDO_ZIP.search(c) or _MANY.search(c):
        return ""
    # "send me everything", with nothing after it that makes it something else ("... you know about Cairo")
    m = _SEND.search(c)
    if m and not _NEGATED.search(c):
        a = re.match(_ALL + r"\b", c[m.end():], re.I)
        if a and _REST.match(c[m.end() + a.end():]):
            return "all"
    known = _NOT_ZIP.sub(" ", c)
    v = next((x for x in _VERB.finditer(known) if _object(known, x)), None)
    noun = _INTO_ZIP.search(known) or _A_ZIP.search(known)
    if not v and not noun:
        return ""
    before = known[:v.start()] if v else known[:noun.start()]
    if _NEGATED.search(before) or _CODE.search(before) or _THEIRS.search(known) or _ELSE.search(known):
        return ""
    if v:
        rest = known[v.end():].strip()
        return "all" if re.match(_ALL + r"\b", rest, re.I) else "these"
    if re.search(rf"\b{_ALL}\b", known, re.I):
        return "all"
    of = re.search(rf"{_ZIPN} (?:of|with|containing|from) (.+)$", known, re.I)
    if of and not re.match(rf"{_THESE}\b", of.group(1), re.I) and not FILE_RX.search(of.group(1)):
        return ""
    if of or re.search(rf"\b(?:{_THESE}|it)\b", _INTO_ZIP.sub(" ", known), re.I) or FILE_RX.search(known) \
            or re.fullmatch(r".{0,30}?" + _ZIPN + r"(?: please| for me| now)*", known, re.I):
        return "these"
    return ""


def _object(c: str, v) -> bool:
    """Is what follows the verb the chat's files? "zip these", "bundle the deck and the workbook", not "zip my bag". The
    words that also mean make smaller or put in a box (compress, pack, bundle) need more than one file, or a zip."""
    rest = c[v.end():].strip()
    before = c[:v.start()].rstrip().lower()
    if re.search(r"\b(?:a|an|the|one|this|that|single|my|your|in|as|no)$", before):      # "a zip these fit in": a noun
        return False
    if re.search(r"\b(?:lists?|arrays?|columns?|iterators?|tuples?)\b", FILE_RX.sub(" ", rest), re.I):       # Python's zip
        return False
    word = v.group(0).lower()
    names = len(FILE_RX.findall(rest))
    if re.match(r"(?:it|this)(?: up)?(?:$| (?:for|please|now|and|together|in|into|as)\b)", rest, re.I):
        return word.startswith("zip")
    whole = re.match(_ALL + r"\b", rest, re.I)
    if not whole and not names and not re.match(rf"{_THESE}(?=$|[ ,:])", rest, re.I):
        return False
    if re.match(r"(?:these|those) (?!" + _NUM + r"\b)", rest, re.I) and not re.match(
            rf"(?:these|those) (?:{_ADJ}{_NOUN}\b|(?:up|please|for|now|together|and|in|into|as|so|then|to)\b)", rest, re.I):
        return False                                 # "zip these photos of mine", "zip these lists": not the chat's files
    if word.startswith(("zip", "archive")):
        return True
    if re.search(r"\b(?:small(?:er)?|size|under|below|less than|\d+ ?[mk]b)\b", rest, re.I):
        return False
    several = whole or names > 1 or re.match(r"(?:them|both|those \w+|these (?:\w+ )?(?:files|documents))\b", rest, re.I)
    return bool(several or re.search(rf"\b{_NOUN}\b(?:,| and| with| plus).*\b{_NOUN}\b", rest, re.I)
                or _INTO_ZIP.search(rest))
