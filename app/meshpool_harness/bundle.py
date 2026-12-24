"""Several files as one zip: the zip itself, and whether a message is a plain ask for all files. No model, no network, no
server. ui/bundle_api.py says which files are the chat's; tests/test_bundle.py holds the contract."""
from __future__ import annotations

import os
import re
import time
import unicodedata
import zipfile
from pathlib import Path

from meshpool_harness.core.deliver import SaveError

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


# ------------------------------------------------------------------------------------------------ what the message says
def fold(s) -> str:
    """A name or a message for comparing: one form of each letter, no vowel signs, no case."""
    t = re.sub("[\u064b-\u0652\u0640\u200e\u200f\u2066-\u2069]", "", unicodedata.normalize("NFC", str(s or "")))
    return t.replace("\u2019", "'").translate(str.maketrans("أإآىة", "ااايه")).casefold()


# The whole message is a plain ask for all of it. One word more ("the final files", "for Sara", "but not the notes") and
# it is not: which files a sentence means is never worked out here. "Into one file" asks for one merged document and "in a
# folder" for a folder, so only a zip, an archive or a download counts as where it all goes. "All of them" without the
# word files or zip can be an answer to a question of the model's.
_ZIPN = r"(?:zip(?: ?file| ?folder| archive)?|archive|compressed (?:file|folder))"
_INTO = (rf"(?:(?:in|into|as|to) (?:(?:a|an|one|single|new) )*{_ZIPN}|as (?:(?:a|one|single) )+download|"
         r"(?:in|into|as|to|(?:and )?(?:call|name) (?:it|them)|called|named) \S+\.zip)")
_MADE = r"(?: here| so far| you(?: have|'ve)? (?:made|created)| (?:in|from) this (?:chat|conversation))?"
_ALL = (rf"(?:everything{_MADE}|(?:it|them) all|all (?:of )?(?:it|this|that|these|those|them)(?: files)?|"
        rf"all (?:of )?(?:(?:the|these|those|your) )?files{_MADE}|the (?:whole )?lot)")
_THESE = rf"(?:{_ALL}|(?:these|those)(?: files)?|them|the files{_MADE})"
_FILES = rf"(?:everything{_MADE}|all (?:of )?(?:(?:the|these|those|your) )?files{_MADE})"
_GIVE = r"(?:send|give|get|hand|download|let me (?:have|download)|(?:i )?(?:want|need)|i(?: woul|')d like)(?: me| us)?(?: over)?"
_PUT = r"(?:put|place|pack|package|bundle|compress|archive|save|export|share|collect|combine|turn)(?: up)?"
_PRE = (r"(?:(?:please|pls|hi|hello|hey|ok|okay|(?:great|good|nice)(?: work| job)?|perfect|thanks|thank you|now|just|and|then|(?:can|could|would|will) you|"
        r"can i|could i|i (?:want|need) you to|i'd like you to) )*")
_END = rf"(?: (?:please|pls|now|again|together|up|for me|for us|at once|in one go|thanks|thank you|{_INTO}))*"
_PLAIN = re.compile(rf"{_PRE}(?:zip(?: up)? {_THESE}|{_GIVE} {_FILES}|(?:{_GIVE}|{_PUT}) {_THESE} {_INTO}|{_THESE} {_INTO}|"
                    rf"(?:make|create|give me|send me) (?:me )?(?:a|one) {_ZIPN} (?:of|with|from) {_THESE}){_END}")
_AR_INTO = r"(?:في|ب|ك|داخل|الي) ?(?:ملف )?(?:واحد )?(?:zip|زيب|مضغوط(?: واحد)?|ارشيف|مجلد مضغوط)"
_AR_ALL = r"(?:الكل|كل (?:شيء|شي|شئ|حاجه|هذا|هذه|(?:هذه )?الملفات)|جميع (?:هذه )?الملفات|(?:هذه )?الملفات (?:كلها|جميعها)|كلها|كلهم)"
_AR_FILES = r"(?:كل (?:شيء|شي|شئ|حاجه|(?:هذه )?الملفات)|جميع (?:هذه )?الملفات|(?:هذه )?الملفات (?:كلها|جميعها))"
_AR_THESE = rf"(?:{_AR_ALL}|(?:هذه|هذي|هذول)(?: الملفات)?|الملفات)"
_AR_GIVE = r"(?:ارسل|ابعث|ابعت|اعطن|اعط|نزل|حمل|هات|ترسل)ي?"
_AR_PRE = r"(?:(?:من فضلك|لو سمحت|رجاء|ممكن|هل يمكنك(?: ان)?|الان|شكرا|مرحبا|طيب) )*"
_AR_PLAIN = re.compile(rf"{_AR_PRE}(?:(?:اضغط|تضغط|ضغط|ازيب|زيب)ي?(?: لي)? {_AR_THESE}|(?:اضغط|تضغط)(?:ها|هم)(?: كلها| كلهم)?|"
                       rf"{_AR_GIVE}(?: لي| لنا)? (?:{_AR_FILES}|{_AR_THESE} {_AR_INTO})|"
                       rf"{_AR_GIVE}(?:ها|هم)(?: لي| لنا)? {_AR_INTO}|"
                       rf"(?:ضع|حط|اجمع)(?:ي? {_AR_THESE}|ها|هم) {_AR_INTO})(?: (?:من فضلك|لو سمحت|رجاء|الان|شكرا|{_AR_INTO}))*")
_FILES_GIVEN = re.compile(r"^(?:Attached files \(in |The user's own files? (?:is|are) at: )", re.M)     # added by the app


def plain_ask(text) -> bool:
    """Is the whole message a plain ask for every file of the chat ("send me everything", "zip these")?"""
    t = str(text or "").split("\u200b")[0]
    if len(t) > 200 or _FILES_GIVEN.search(t):
        return False
    t = " ".join(re.sub(r"[.!?,;:\u060c\u061b\u061f\u2026]+(?=\s|$)", " ", fold(t)).split())
    return bool(_PLAIN.fullmatch(t) or _AR_PLAIN.fullmatch(t))


# Only for one true sentence, "There is no zip in this reply": a guess here can never change a file.
_DO = (r"(?:^|[.!?,;:\n]\s*|\b(?:and|then|please|now|also|just|only|can you|could you|will you|would you|want you to|need you to)\s+)")
_WANTS = re.compile(rf"{_DO}(?:(?:zip(?! ?code)|bundle|archive|compress|package)(?: up)? (?=\S)|"
                    rf"(?:put|place|pack|save|give|send|get|make|create|export|download|write|i (?:need|want)|combine)\b[^.!?\n]*?"
                    r"\b(?:in|into|as|a|one) (?:(?:a|an|one|single|new) )*zip\b(?! ?code|\.))|"
                    r"(?<!\w)(?:و|ثم |ف)?(?:اضغط|ازيب)\S*(?! (?:علي|زر|هنا|الزر))|(?:في|ب) ?(?:ملف )?(?:مضغوط|zip)(?!\w)")
_NO_WISH = re.compile(r"^translate\b|\b(?:tell|ask(?:s|ed|ing)?|said|says?|reply|e-?mail that|script|function|code|page|site|website|button|"
                      r"app|python|don'?t|do not|unzip|how|what|why)\b|(?<!\w)(?:كيف|ما هو|لماذا|لا|فك|قال)(?!\w)")


def wants_zip(text) -> bool:
    t = fold(str(text or "").split("\u200b")[0])
    return len(t) < 2000 and bool(_WANTS.search(t)) and not _NO_WISH.search(t)
