"""One plain sentence for an exception, shared by the app's routes and the terminal (so they say the same thing)."""
from __future__ import annotations

import errno as _errno
import os
import re
import urllib.error
import zipfile

from meshpool_harness.said import Said


def _name(path) -> str:
    """A file's name for a message: the last part of its path, not the whole path."""
    p = str(path or "").rstrip("/\\")
    return os.path.basename(p.replace("\\", "/")) or p


# Windows codes that mean the company's computer rules, not a fault in meshpool or the file
_WIN_BLOCKED = (1260, 4551, 1261, 225, 226)           # AppLocker or Windows Defender Application Control, antivirus
_WIN_CLOUD = (362, 391, 393, 398)                     # OneDrive: the file is online only, or OneDrive is busy
_BLOCKED_TEXT = ("Windows or your company's security software stopped a program that meshpool needs ({what}). "
                 "This is a rule on this computer, not a problem with your file. Ask your IT team to allow meshpool, "
                 "then try again.")
_CLOUD_TEXT = ("{what} is on OneDrive and is not fully on this computer yet. Open OneDrive, choose \u201cAlways keep "
               "on this device\u201d for it, wait for it to finish, then try again.")
_PROTECT_TEXT = ("Windows would not let meshpool save {what}. If this folder is protected by Windows Security "
                 "(ransomware protection), save in another folder or ask your IT team to allow meshpool.")


def _windows_reason(code, what: str, path: str = "") -> str:
    """The plain sentence for a Windows error number the company's rules or OneDrive cause, else ""."""
    if code in _WIN_BLOCKED:
        return _BLOCKED_TEXT.format(what=what)
    if code in _WIN_CLOUD:
        return _CLOUD_TEXT.format(what=what)
    if code == 206 or (code in (3, 2) and len(path) >= 250):       # a path past Windows' 260-character limit
        return (f"The folder path for {what} is too long for Windows. Move the project to a shorter folder, "
                "for example one straight under Documents, then try again.")
    return ""


# A connection that failed, by the words Python and the system use for it (an exception, or its text saved earlier).
_NET = [
    (r"certificate.?verify.?failed|self[- ]signed certificate|unable to get local issuer|certificate has expired|"
     r"hostname mismatch|wrong_version_number",
     "The connection was not made, because the server's security certificate could not be checked. A company network or "
     "antivirus that inspects traffic often causes this. Ask your IT team, then try again."),
    (r"tunnel connection failed|proxy authentication required",
     "The proxy on this network did not let the connection through. Ask your IT team to allow it, then try again."),
    (r"name or service not known|nodename nor servname|getaddrinfo failed|name resolution|no address associated",
     "The server could not be found. Check your internet connection, then try again."),
    (r"network is unreachable|no route to host|errno (?:101|113)\b|winerror 1005[01]",
     "There is no way to reach the server from this computer. Check your internet connection or VPN, then try again."),
    (r"connection refused|actively refused|errno (?:111|61)\b|winerror 10061",
     "The server did not answer. Check your internet connection, then try again in a moment."),
    (r"timed out", "The server took too long to answer. Try again in a moment."),
    (r"remote end closed|connection reset|connection aborted|incompleteread",
     "The connection was cut off before it finished. Try again in a moment."),
]


def network(e) -> str:
    """A failed connection in plain words with what to do, or "" when e (an exception or its text) is not one."""
    code = getattr(e, "code", None) if isinstance(e, urllib.error.HTTPError) else None
    if code:
        return (f"The server answered with an error ({code}). Try again later." if code >= 500 or code == 429 else
                f"The server refused the request ({code}). Check the address and your sign-in, then try again.")
    text = str(e)
    for rx, said in _NET:
        if re.search(rx, text, re.I):
            return said
    if isinstance(e, urllib.error.URLError) or "<urlopen error" in text:
        return "The connection failed. Check your internet connection, then try again."
    return ""


def os_error(e: BaseException) -> str:
    """An OSError in plain words with what to do, or "" when it is not one this knows."""
    if not isinstance(e, OSError):
        return ""
    if not getattr(e, "filename", None) or isinstance(e, urllib.error.HTTPError):
        said = network(e)
        if said:
            return said
    name = _name(getattr(e, "filename", "") or "")
    what = f"{name}" if name else "the file"
    win = getattr(e, "winerror", None)
    if win in (32, 33):                              # Windows: another program has the file open
        return f"{what} is open in another program (for example Word or Excel). Close it there, then try again."
    said = _windows_reason(win, what, str(getattr(e, "filename", "") or ""))
    if said:
        return said
    if win == 5 and isinstance(e, PermissionError):  # access denied where nothing has the file open
        return _PROTECT_TEXT.format(what=what)
    if isinstance(e, FileNotFoundError):
        return f"No file or folder named {what} was found. Check the name and the folder, then try again."
    if isinstance(e, IsADirectoryError):
        return f"{what} is a folder, not a file. Pick a file inside it."
    if isinstance(e, NotADirectoryError):
        return f"{what} is a file, not a folder. Pick its folder instead."
    if isinstance(e, PermissionError):
        return (f"meshpool is not allowed to open {what}. Check its permissions, or close the program that has it "
                "open, then try again.")
    if isinstance(e, FileExistsError):
        return f"{what} already exists. Pick another name."
    if getattr(e, "errno", None) == _errno.ENOSPC:
        return "The disk is full. Free some space, then try again."
    if getattr(e, "errno", None) == _errno.EROFS:
        return f"{what} is on a read-only disk. Save it somewhere else."
    if isinstance(e, TimeoutError):
        return "It took too long and was stopped. Try again in a moment."
    if getattr(e, "strerror", None):
        return f"{e.strerror} ({what})." if name else f"{e.strerror}."
    return ""


def plain(e: BaseException) -> str:
    if isinstance(e, zipfile.BadZipFile):
        return "That file is not a valid zip file."
    if isinstance(e, (TypeError, AttributeError)):
        return f"The request has a missing or wrong value ({e})."
    if isinstance(e, UnicodeDecodeError):
        return "That file is not text in an encoding meshpool can read (it may be a binary file)."
    said = os_error(e)
    if said:
        return said
    if len(e.args) == 1 and isinstance(e.args[0], Said):      # keeps its key, for the page in another language
        return e.args[0]
    return str(e).strip("'\"") or type(e).__name__


MISSING_FEATURE = "This feature is missing from this install. Reinstall meshpool."
BAD_FILE = "A file meshpool reads could not be read, so it was skipped."
GENERIC = "meshpool could not finish this. Try again; if it keeps happening, restart meshpool and report it."

# Python's own words that must never be the sentence a person reads (C-copy-4). Matched on text as well as on the
# exception, for errors that arrive already turned into a string (an agent's event, a harness's reply).
_PY_TEXT = re.compile(r"\bTraceback \(most recent call last\)|\b[A-Z]\w*(?:Error|Exception)\b|codec can't (?:en|de)code|"
                      r"ordinal not in range|No module named |unacceptable character #x|while scanning|"
                      r"while parsing a|found character .* that cannot start any token|\[Errno -?\d+\]|<urlopen error")


def _technical(e) -> str:
    """The exact error for the Details fold: its class and its own words, nothing shortened inside quotes."""
    if isinstance(e, BaseException):
        text = str(e).strip()
        return f"{type(e).__name__}: {text}" if text else type(e).__name__
    return str(e or "").strip()


def _key_words() -> str:
    """The masked-key message (providers.key_problem) when a header could not carry the key, else ""."""
    try:
        from meshpool_harness import providers as PV
        k = PV.key()
        return PV.key_problem(k) if k else ""
    except Exception:  # noqa: BLE001 - the general sentence below still says what to do
        return ""


def friendly_error(e) -> tuple[str, str]:
    """(the sentence a person reads, the technical detail for a Details toggle) for an exception or an error text.
    The sentence never holds Python's own words: no exception class, no codec or YAML parser message, no module name.
    The detail keeps them, whole, for support. A text that is already plain words comes back as is, with no detail."""
    tech = _technical(e)
    if isinstance(e, BaseException):
        if isinstance(e, ImportError):                      # ModuleNotFoundError too: a piece of the app is not there
            return MISSING_FEATURE, tech
        if isinstance(e, UnicodeEncodeError) or (isinstance(e, ValueError) and "latin-1" in str(e)):
            return (_key_words() or "A setting holds characters that cannot be sent, such as a key copied with "
                    "dots or spaces in it. Paste the key again in Settings, Connection."), tech
        try:
            import yaml
            if isinstance(e, yaml.YAMLError):
                return BAD_FILE, tech
        except ImportError:
            pass
        said = os_error(e) or (plain(e) if isinstance(e, (zipfile.BadZipFile, UnicodeDecodeError)) else "")
        if said:
            return said, tech
        text = str(e).strip()
        if text and not _PY_TEXT.search(text) and type(e) in (ValueError, RuntimeError, KeyError) and " " in text:
            return text.strip("'\"") if isinstance(e, KeyError) else text, ""   # our own plain words, raised on purpose
        return GENERIC, tech
    text = tech
    if not text or not _PY_TEXT.search(text):
        return text, ""
    if re.search(r"No module named |ImportError|ModuleNotFoundError", text):
        return MISSING_FEATURE, text
    if re.search(r"codec can't encode|ordinal not in range|latin-1", text):
        return (_key_words() or "A setting holds characters that cannot be sent, such as a key copied with dots "
                "or spaces in it. Paste the key again in Settings, Connection."), text
    if re.search(r"unacceptable character #x|while scanning|while parsing a|YAMLError|ScannerError|ParserError", text):
        return BAD_FILE, text
    return network(text) or GENERIC, text


def why(e) -> str:
    """Only the sentence of friendly_error, for a line on the page that has no Details: "It failed: {why(e)}"."""
    return friendly_error(e)[0] or GENERIC


def unexpected(e: BaseException) -> str:
    """The message for an error a route did not expect (a 500): plain words, never Python's own (friendly_error)."""
    return friendly_error(e)[0] or GENERIC


def unexpected_body(e: BaseException) -> dict:
    """A 500's JSON body: {"error": plain words, "detail": the technical text for the page's Details toggle}."""
    from meshpool_harness import telemetry as _T
    _T.capture_crash(e, "server")                     # opt-in crash report: the error class only (telemetry.py)
    msg, detail = friendly_error(e)
    return {"error": msg or GENERIC, **({"detail": detail} if detail else {})}


# a tool's failure as the agent and its tool card see it: "ERROR: PermissionError: [Errno 13] Permission denied: 'x'",
# docread's "Could not read x.docx: PackageNotFoundError: ...", or "ERROR (tool call failed): Could not edit x.docx: OSError: ..."
_TOOL_EXC = re.compile(r"^(?P<head>ERROR: |ERROR \(tool call failed\): )?(?:Could not (?P<did>read|edit) (?P<file>[^\n:]+): )?(?P<type>[A-Z]\w*(?:Error|Exception|Exit))"
                       r"(?::\s*(?P<msg>[^\n]*))?")
# the name a file has while it is being written: ".Prices.15769.1404.part.xlsx" and ".List.docx.f50m1hkh.tmp"
_WRITING = re.compile(r"(?:\.\d+\.\d+)\.part(?=\.\w+$)|(?:\.\d+\.\d+|\.[^.]+)\.(?:tmp|part)$")
_ERRNO = re.compile(r"\[(?:Errno|WinError) (-?\d+)\]\s*([^:]+)(?::\s*'([^']*)')?")


def tool_card(out: str) -> str:
    """A tool output for its card in the chat: a raw Python exception at its start becomes plain words. What the model
    reads is not changed (the agent keeps its own text); only the card shows this."""
    s = str(out or "")
    m = _TOOL_EXC.match(s)
    if not m or not (m.group("head") or m.group("file")):
        return s
    typ, msg, file = m.group("type"), (m.group("msg") or "").strip(), m.group("file")
    rest = s[m.end():]
    head = "ERROR: " if m.group("head") else ""
    e = _ERRNO.search(msg)
    if e:
        code, path = int(e.group(1)), e.group(3) or file or ""
        name, folder = _name(path) or "the file", _name(os.path.dirname(path.replace("\\", "/")))
        meant = _WRITING.sub("", name).removeprefix(".")
        writing = name.startswith(".") and bool(meant) and meant != name[1:]          # ".cache.tmp" is a name of its own
        name = file or (meant if writing else name)
        if "WinError" in msg and _windows_reason(code, name, path):
            text = _windows_reason(code, name, path)
        elif code == 5 and "WinError" in msg and typ == "PermissionError":
            text = _PROTECT_TEXT.format(what=name)
        elif code in (32, 33) and "WinError" in msg:
            text = f"{name} is open in another program (for example Word or Excel). Close it there, then try again."
        elif code == _errno.ENOSPC:
            text = "The disk is full" + (f", so {name} was not saved" if writing or m.group("did") == "edit" else "") + ". Free some space, then try again."
        elif (writing or code == _errno.EROFS) and (code in (_errno.EACCES, _errno.EPERM, _errno.EROFS) or typ == "PermissionError"):
            text = (f"meshpool can't write {name}" + (f" in the folder {folder}" if folder else "") + ". Choose another folder, or change "
                    "the permissions of this one, then try again.")
        elif m.group("did") == "edit" and typ == "PermissionError":
            text = (f"meshpool can't change {name}. Check its permissions, or close the program that has it open, then try again.")
        elif code == _errno.EACCES or code == _errno.EPERM or typ == "PermissionError":
            text = (f"meshpool is not allowed to open {name}. Check its permissions, or close the program that has it "
                    "open, then try again.")
        elif code == _errno.ENOENT or typ == "FileNotFoundError":
            text = f"No file or folder named {name} was found."
        else:
            text = f"{e.group(2).strip()} ({name})."
        return head + text + rest
    if m.group("did") == "read":
        kind = {".docx": "Word document", ".doc": "Word document", ".xlsx": "Excel workbook", ".xlsm": "Excel workbook",
                ".xls": "Excel workbook", ".pptx": "PowerPoint deck", ".ppt": "PowerPoint deck", ".pdf": "PDF"}.get(
            os.path.splitext(file)[1].lower(), "file")
        return (f"Could not read {file}: this {kind} is damaged, empty or not what its name says "
                f"({typ}{': ' + msg[:120] if msg else ''}). Open it in its app to check it." + rest)
    return s
