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
         r"pdfs?|invoices?|contracts?|notes?|plans?|budgets?|proposals?|agendas?|menus?|pages?|posters?|cards?|invites?|certificates?|cvs?|website|site|summar(?:y|ies)|"
         r"versions?|results?|outputs?|lot|drafts?|offers?|quotes?|terms|brochures?|flyers?|checklists?|guides?)")
_NUM = r"(?:two|three|four|five|six|seven|eight|nine|ten|\d{1,3})"
_ADJ = r"(?:[\w'-]+ ){0,2}?"
_THESE = (rf"(?:(?:these|those)(?: {_NUM})?(?: {_ADJ}{_NOUN})?(?! \w+s\b)|(?:them|'?em)(?: all| both)?|(?:all )?the (?:rest|others|remaining \w+)|both(?: of (?:them|these|those))?"
          rf"(?: (?:the )?{_ADJ}{_NOUN})?|all {_NUM}|(?:the |all (?:of )?the |all (?:of )?)?(?:{_NUM} )?{_ADJ}{_NOUN})")
_ALL = (r"(?:everything|the (?:whole )?lot|(?:all|the whole) of (?:it|them|this)|it all|them all|"
        r"all (?:of )?(?:the |my |these |those |your )?(?:files|documents|docs|results|outputs))")
_ZIPN = r"(?:zip(?:[- ]?(?:file|archive|folder))?|archive|compressed (?:file|folder))"
_VERB = re.compile(r"(?<![\w.-])(?:zip(?: up)?|archive|compress|bundle(?: up)?|pack(?: up)?|package(?: up)?)(?= )(?! (?:through|past|by|along)\b)", re.I)
# "in a zip", "as one archive", "as zip": a new one. "in the zip" and "in archive.zip" are a zip that is there already.
_INTO_ZIP = re.compile(rf"\b(?:(?:in|into|as|to|inside) (?:(?:a|an|one|single|new) )+{_ZIPN}|(?:in|into|as) zip|to zip(?= (?:file|format|please)|\s*$))"
                       r"\b(?!\.\w)", re.I)
_INTO_NAMED = re.compile(r"\b(?:in|into|as) (?:[^\s,;:\"'<>|]+)\.zip\b", re.I)
_A_ZIP = re.compile(rf"\b(?:make|create|give|send|get|want|need|have|download|export|save|prepare|build|do)\b[^.?!]*?"
                    rf"\b(?:a|one) (?:single |new )?{_ZIPN}\b(?!\.\w)", re.I)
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
_AR_ALL = r"(?:الكل|كل (?:شيء|شي|شئ|حاجه|الملفات|المستندات|الوثائق|ملفاتي)|جميع (?:الملفات|المستندات|الوثائق)|الملفات (?:كلها|جميعها)|كلها|كلهم)"
_AR_THESE = (r"(?:(?:هذه|هذي|هاي|هذول|هاذي|تلك|دي|هذين) ?(?:الملف(?:ات|ين)|المستندات|الوثائق|الرسائل|التقارير|الاثنين)?|الملفات|"
             r"الملفين|المستندين|المستندات|الرسالتين|الرسائل|التقارير|كلا الملفين|كليهما|الاثنين|\S*(?:ها|هم|هما))")
_AR_VERB = r"(?<!\w)(?:و|ثم |ف)?(?:اضغط|ضغط|تضغط|ازيب|زيب)"
_AR_SEND = r"(?<!\w)(?:ارسل|ابعث|ابعت|اعطني|اعطيني|عطني|هات|نزل|حمل|احفظ|صدر)(?:ي)?"


# Who is asked. What the person tells someone else, or says that they will do, is no request to the app.
_JOIN = re.compile(r"[,;:\u2013\u2014&+]|(?<!\w)-(?!\w)|\b(?:and|then|so|but|plus|or)\b", re.I)
_LEAD = re.compile(r"(?:\W|\b(?:please|pls|kindly|just|only|simply|also|now|again|next|finally|first|afterwards|after that|and|then|so|"
                   r"(?:when|once) (?:you'?re|you are|that'?s|that is|it'?s|it is|they are|they're|all is)? ?(?:done|ready|finished)|if (?:you can|possible)|"
                   r"(?:can|could|would|will) (?:you|u|i|we)|are you able to|is it possible to|(?:i|we)(?: would|'d)? (?:want|need|like)(?: you)?(?: to)?|"
                   r"go ahead and|let'?s|you (?:can|could|may|should|must)|help me|i|we|may i)\b)*", re.I)
_TOLD = re.compile(r"\b(?:ask(?:s|ed|ing)?|tell(?:s|ing)?|told|say(?:s|ing)?|said|wants|wanted|needs to|has to|request(?:s|ed|ing)|"
                   r"remind(?:s|ing)?|mention(?:s|ed|ing)?|explain(?:s|ing)|promis(?:e|es|ed|ing)|instruct(?:s|ing)?|know that|"
                   r"(?:i|we)(?:'ll| will|'m going to| am going to|'re going to| plan to)\b[^,]*\band\b[^,]*$)\b", re.I)
_LETTER = re.compile(r"\b(?:e-?mails?|messages?|repl(?:y|ies)|respon(?:d|se)|texts?|letters?|notes?|posts?|tweets?|captions?|sentences?|write|draft)\b", re.I)
_AR_TOLD = re.compile(r"(?<!\w)(?:و|ف)?(?:قال|قالت|قالوا|يقول|تقول|يطلب|تطلب|طلب|طلبت|اطلب من(?!ك)\w*|يسال|تسال|اخبر\w*|قل ل|قول\w* ل|نصه\w?|بان\w*|"
                      r"اني|انني|اننا|سوف)(?!\w)")
_READS = re.compile(r"\b(?:compare|summari[sz]e|summary|read|open|check|look|find|list|analy[sz]e|review|translate|count|search|show|"
                    r"describe|explain|see|view|use|test|fix|edit|print|table)\b|(?<!\w)(?:قارن|لخص|اقرا|افتح|راجع|حلل|ترجم)", re.I)
# Text that is given to work on, or to be sent: "translate this email: ...", "Reply to him: ...". Not the app's to do.
_GIVEN = re.compile(r"\b(?:translate|proofread|correct|rephrase|rewrite|paraphrase|polish|improve|say|says|said|saying|wrote|writes|tell|told|"
                    r"quote|received|got)\b[^\n:]*:|\b(?:translate|proofread|correct|rephrase|rewrite|paraphrase|polish|improve|received|got)\b"
                    r"[^\n:]*\b(?:this|following|below)\b[^\n:]*\n|"
                    r"\b(?:reply|respond|answer|response|e-?mail|message|text|post|caption|tweet|sentence|headline|slogan|checklist|instructions?)\b[^\n:]*:(?!\s*(?:one|two|an?|\d|[-*\u2022])(?!\w))|"
                    r"(?<!\w)(?:ترجم|صحح|دقق|رد علي|قال|قالت|رساله|ايميل)\w*[^\n:]*:", re.I)
_ANSWERS = re.compile(r"^(?:please |now |can you |could you |help me )*(?:(?:reply|respond|answer)\b|(?:write|draft|prepare|give me|make)\b.{0,40}"
                      r"\b(?:reply|response|answer)\b)|^(?:رد |اكتب (?:لي )?(?:ردا|رد)(?!\w))", re.I)
# What starts the next job of a message: "zip these, then translate the memo"
MAKE_NEW = r"(?:write|make|create|draft|build|generate|design|prepare|produce|do|add|include|summari[sz]e)"
MAKE_FROM = r"(?:translate|convert|export|turn|redo|rewrite|update|change|fix|edit|split|rename|shorten|correct)"
AR_NEW, AR_FROM = r"(?:اكتب|انشي|انشيء|انشئ|اعمل|صمم|حضر|جهز|سوي?|لخص|اضف)", r"(?:ترجم|حول|عدل|غير|صحح)"
_NEXT = re.compile(rf"(?:[,;:&+]|\b(?:and|then|afterwards|after that|but|plus)\b)[\s,]*(?:\b(?:and|then|also|after that|afterwards|please|now|"
                   rf"next|(?:can|could|would) you|i need you to|first)\b[\s,]*)*(?=\b(?:{MAKE_NEW}|{MAKE_FROM}|send|e-?mail|share|tell|give|name|call|"
                   rf"save|put|delete|remove|keep|explain|read|check|let|show|upload|post)\b)|(?<!\w)(?:و|ثم |ف|، ?)+(?={AR_NEW}|{AR_FROM}|ارسل|سم)", re.I)
_GIVE = re.compile(r"\b(?:put|place|make|create|give|send|get|want|need|like|have|download|export|save|prepare|build|do|turn|convert|add|change|"
                   r"pack|bundle|collect|combine|wrap|group|deliver|share|hand|return|store|gather|merge|move|write|draft|generate|produce|"
                   r"design|compress|package|archive|zip)\b", re.I)
_SAME = (r"(?:(?:me|us) )?(?:these|those|them|'em|both|it\b|this|everything|each|(?:all|the)\b)")


_WHEN = re.compile(r"(?:.*[,;:] ?)?(?:before|when|once|after|tomorrow|today|tonight|this (?:morning|evening|afternoon))\b[\w ']*\s", re.I)


def _plain(text: str) -> str:
    t = unicodedata.normalize("NFC", str(text or "")).split("\u200b")[0]
    t = re.sub(r"```.*?```", " ", t, flags=re.S)
    t = re.sub(r"^(?:>|Attached files \(in |The user's own files? (?:is|are) at: ).*$", " ", t, flags=re.M)   # not their own words
    t = re.sub("[\u064b-\u0652\u0640\u200e\u200f\u2066-\u2069]", "", t).replace("\u2019", "'")
    return t.translate(str.maketrans("أإآىة", "ااايه"))


def _clauses(text: str) -> list[str]:
    return [" ".join(c.split()) for c in re.split(r"[.!?؟;\n]+(?=\s|$)|\n+", text) if c.strip()]


def _own_words(t: str) -> str:
    """The message without what it quotes or gives to be worked on: "Reply to him: I will zip these"."""
    def quote(m):
        return m.group(0) if FILE_RX.fullmatch(m.group(1).strip().replace(" ", "_")) or not re.search(
            r"zip|archive|everything|\ball\b|send|ضغط|ارسل|ابعث|ابعت", m.group(1), re.I) else " "
    t = re.sub(r"[\"\u201c\u201d\u201e\u00ab]([^\"\u201c\u201d\u00bb]+)[\"\u201d\u201c\u00bb]", quote, t)
    t = re.sub(r"(?<!\w)'([^'\n]{6,})'(?!\w)", quote, t)
    m = next((m for m in _GIVEN.finditer(t) if not _find_any(t[:m.end()])), None)
    return t[:m.end()] if m else t


def _find_any(t: str) -> bool:
    return any(_find(c) for c in _clauses(t))


def request(text: str) -> dict | None:
    """The part of a message that asks for the chat's files in one go, or None: {mode: "all" | "these", part: that part,
    head: what comes before it ("write two letters and"), tail: the next job ("then translate the memo"), made: is it part of
    the job ("write two letters in a zip"), but: does the message plainly keep something back ("all but the draft")}.
    Whether all of it is understood is for bundle_clear.py."""
    t = _plain(text)
    if len(t) > 6000:                                # a long paste: the request stands at its start or its end
        t = t[:1500] + "\n" + t[-1500:]
    t = _own_words(t)
    lines = [(n, c) for n, line in enumerate(t.split("\n")) for c in _clauses(line)]
    got = None
    for i, (n, c) in enumerate(lines):
        hit = _find(c)
        if hit and not any(m > n and _ANSWERS.search(x) for m, x in lines[i + 1:]):      # a pasted letter, and "write a reply"
            mode, a, z, made = (*hit, False)[:4]
            got = {"mode": mode, "made": made, "head": "\n".join([*(x for _, x in lines[:i]), c[:a]]), "part": c[a:z],
                   "tail": "\n".join([c[z:], *(x for _, x in lines[i + 1:])]).strip(), "next": c[z:]}
    if not got:
        return None
    rest = "" if re.match(rf"\W*(?:(?:and|then|also)\W+)*(?!add|include)(?:{MAKE_NEW}|{MAKE_FROM})\b", got["next"], re.I) else got["next"]
    # in the next job ("... without changing the numbers") these words mean nothing for the zip
    got["but"] = any(_EXCEPT.search(x) for x in (got["head"], got["part"], rest, got["tail"][len(got["next"]):]))
    return got


def asks(text: str) -> str:
    """Does the message ask for the chat's files in one go: "all" (send me everything), "these" (zip them), or ""."""
    q = request(text)
    return q["mode"] if q and not q["but"] else ""


def _find(c: str) -> tuple | None:
    return _find_ar(c) or _find_en(c)


def _to_us(c: str, at: int) -> bool:
    """Is the verb at this place said to the app? Not in "my boss said send me everything", "I will zip these"."""
    pre = re.split(r"\bso\b", c[:at], flags=re.I)[-1]
    if _TOLD.search(pre):
        return False
    if _LEAD.fullmatch(_JOIN.split(pre)[-1]) and (not re.search(r"\b(?:i|we)\W*$", pre, re.I)
                                                  or re.match(r"(?:need|want|like|have|get)\b", c[at:], re.I)):
        return not re.search(r"\bwe(?: \w+)? (?:need|have|want) to\W*$", pre, re.I)       # "we need to send everything by Friday"
    return bool(_WHEN.fullmatch(pre))                # not "let visitors download everything", "so people get all files"


def _upto(c: str, at: int) -> int:
    """Where the next job of the clause begins, else its end."""
    m = _NEXT.search(c, at)
    return m.start() if m else len(c)


def _find_ar(c: str) -> tuple | None:
    if not re.search("[\u0600-\u06ff]", c) or re.search(r"فك (?:ال)?ضغط|فك|استخر|(?<!\w)(?:لا|ما(?! عدا)|كيف|ليش|لماذا|هل يوجد|ما هو) ", c):
        return None
    end = rf"(?: (?:من فضلك|لو سمحت|رجاء|الان|في|كـ?|ب|ك)? ?(?:{_AR_ZIP}|ملف واحد)?)*[\s،,.]*$"
    m = re.search(rf"{_AR_SEND}(?: لي| لنا)? {_AR_ALL}{end}", c, re.I)
    if m:
        return None if _AR_TOLD.search(c[:m.start()]) else ("all", m.start(), len(c))
    verb = re.search(rf"{_AR_VERB}(?:ها|هم|هما|هن)(?!\w)", c) or \
        re.search(rf"{_AR_VERB} (?:لي )?(?:{_AR_ALL}|{_AR_THESE}|\S+\.(?:{EXT}))", c, re.I)
    noun = None if verb else re.search(rf"(?:في|الي|ك|ب|داخل) ?(?:ملف )?{_AR_ZIP}(?![\w.])", c, re.I)
    if not (verb or noun) or re.search(r"اضغط (?:علي|هنا|زر|الزر)", c):
        return None
    first = verb.start() if verb else 0
    if _AR_TOLD.search(c[:(verb or noun).start()]) or (noun and _READS.search(c[:noun.start()])):
        return None
    z = _upto(c, (verb or noun).end())
    if noun:                                         # "write two letters and put them in a zip": from its own verb on
        first = max((m.start() for m in re.finditer(r"(?<!\w)(?:و|ثم )?(?:ضع|حط|ارسل|ابعث|ابعت|اعطني|احفظ|اجمع|اريد|اعمل)", c[:noun.start()])), default=0)
        made = re.search(rf"(?<!\w)(?:و|ثم )?(?:{AR_NEW}|{AR_FROM})", c[:noun.start()])
        first, inside = (noun.start(), True) if made and made.start() >= first else (first, False)
        if inside:                                   # "write two letters in a zip"
            return "these", first, z, True
    part = c[first:z]
    if re.search(_AR_ALL, part):
        return "all", first, z
    return ("these", first, z) if re.search(_AR_THESE, c[:z]) or FILE_RX.search(c[:z]) else None


def _find_en(c: str) -> tuple | None:
    """(mode, where the request begins, where it ends) in one sentence, or None."""
    skip = re.match(r"(?:(?:hi|hello|hey|ok(?:ay)?|great|thanks?|please|perfect|good|yes)[, ]+)*", c, re.I).end()
    if _QUESTION.search(c[skip:]) and not re.match(r"(?:are you able|is it possible) to\b", c[skip:], re.I):
        return None
    # "send me everything", with nothing after it that makes it something else ("... you know about Cairo")
    m = _SEND.search(c)
    if m and not _UNDO_ZIP.search(c) and not _MANY.search(c) and not _NEGATED.search(c) and _to_us(c, m.start()):
        a = re.match(_ALL + r"\b", c[m.end():], re.I)
        if a and _REST.match(c[m.end() + a.end():]):
            return "all", m.start(), len(c)
    known = _NOT_ZIP.sub(lambda x: " " * len(x.group(0)), c)
    v = next((x for x in _VERB.finditer(known) if _object(known, x) and _to_us(known, x.start())), None)
    if v:
        a, z = v.start(), _upto(known, v.end())
        made = False
    else:
        found = _new_zip(known)
        if not found:
            return None
        a, z, made = found
    part = known[a:z]
    if _NEGATED.search(known[:a]) or _CODE.search(known[:a]) or _UNDO_ZIP.search(known[:z]) or _MANY.search(known[:z]) \
            or _THEIRS.search(known[:z]) or _ELSE.search(part):
        return None
    if v:
        return ("all" if re.match(_ALL + r"\b", known[v.end():z].strip(), re.I) else "these"), a, z
    if made:
        return "these", a, z, True
    if re.search(rf"\b{_ALL}\b", part, re.I):
        return "all", a, z
    of = re.search(rf"{_ZIPN} (?:of|with|containing|from) (.+)$", part, re.I)
    if of and not re.match(rf"{_THESE}\b", of.group(1), re.I) and not FILE_RX.search(of.group(1)):
        return None
    bare = _INTO_NAMED.sub(" ", _INTO_ZIP.sub(" ", part))
    if of or re.search(rf"\b(?:{_THESE}|it)\b", bare, re.I) or FILE_RX.search(bare) \
            or re.fullmatch(r".{0,30}?" + _ZIPN + r"(?: please| for me| now)*", part, re.I):
        return "these", a, z
    return None


def _new_zip(c: str) -> tuple | None:
    """"put them in a zip", "make a zip of these": (its verb, its end, is what goes in still to be made)."""
    noun = _INTO_ZIP.search(c)
    named = None if noun else _INTO_NAMED.search(c)
    at = noun or named or _A_ZIP.search(c)
    if not at:
        return None
    end = at.end()
    stop = at.start() if noun or named else max(m.start() for m in re.finditer(_ZIPN, c[:end], re.I))
    every = [m for m in _GIVE.finditer(c, 0, stop) if not re.match(r"(?:want|need|like|have) to\b", c[m.start():], re.I)]
    verbs = [m for m in every if _to_us(c, m.start())]
    if every and not verbs:                          # "let visitors download everything as a zip"
        return None
    if not verbs:                                    # "all of these as a zip", "as a zip please"
        pre = c[:stop]
        if named or _READS.search(pre) or _TOLD.search(pre) or _LETTER.search(pre) or re.search(r"\b(?:i|we|he|she|they|you|to|is|was)\b", pre, re.I):
            return None
        return 0, _upto(c, end), False
    g = verbs[-1]
    thing = re.sub(r"^(?:me|us) ", "", c[g.end():stop].strip(), flags=re.I)
    if _READS.search(thing) or _TOLD.search(thing) or re.search(r"\b(?:is|are|was|were)\b", thing, re.I) or (named and not (re.match(r"put|place|pack|save|export|bundle|collect|combine|store|zip", g.group(0), re.I)
                                               and re.match(rf"{_THESE}(?=\s|$)", thing, re.I))):
        return None
    if noun and thing and not re.match(_SAME, thing, re.I) and not FILE_RX.match(thing) and (
            re.fullmatch(MAKE_NEW, g.group(0), re.I) or re.match(rf"(?:an?|some|new|{_NUM})\b", thing, re.I)):
        if re.search(r"\b(?:so|that|which|how|where|who|people|users?|visitors?|customers?|guests?|everyone|they)\b", thing, re.I) \
                or any(not _to_us(c, m.start()) for m in _GIVE.finditer(c, g.end(), stop)):
            return None                              # "add a link so people get all files in a zip"
        return stop, _upto(c, end), True             # "write two letters in a zip"
    return g.start(), _upto(c, end), False


def _object(c: str, v) -> bool:
    """Is what follows the verb the chat's files? "zip these", "bundle the deck and the workbook", not "zip my bag". The
    words that also mean make smaller or put in a box (compress, pack, bundle) need more than one file, or a zip."""
    rest = re.sub(r"^(?:just|only|simply) ", "", c[v.end():].strip(), flags=re.I)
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
            rf"(?:these|those) (?:{_ADJ}{_NOUN}\b|(?:up|please|for|now|together|and|in|into|as|so|then|to|real quick|quickly|tonight|today|asap|again|all|with|before|after|but|save|minus|w)\b|\()", rest, re.I):
        return False                                 # "zip these photos of mine", "zip these lists": not the chat's files
    if word.startswith(("zip", "archive")):
        return True
    if re.search(r"\b(?:small(?:er)?|size|under|below|less than|\d+ ?[mk]b)\b", rest, re.I):
        return False
    several = whole or names > 1 or re.match(r"(?:them|both|those \w+|these (?:\w+ )?(?:files|documents))\b", rest, re.I)
    return bool(several or re.search(rf"\b{_NOUN}\b(?:,| and| with| plus).*\b{_NOUN}\b", rest, re.I)
                or _INTO_ZIP.search(rest))
