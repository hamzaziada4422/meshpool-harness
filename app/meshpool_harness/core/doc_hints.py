"""What a tool says when it was used on a file that is not plain text (a Parquet table, a Numbers document, a 7-Zip
archive, an Excel workbook): the call that reads it, or that nothing here does. A weak model takes its next step from
the last answer, so the answer to a wrong call names the right one. Nothing here stops a call.
"""
from __future__ import annotations

import re
import shutil
import time
from pathlib import Path

_QUOTED = re.compile(r"""(['"])([^'"\n]*[^'"\n/\\ ]\.\w{1,9})\1""")
_WORD = re.compile(r"""[^\s'"=(),;|<>&`]+\.\w{1,9}(?=$|[\s'"),;|<>&`])""")
_CD = re.compile(r"""\bcd\s+(?:'([^']+)'|"([^"]+)"|([^\s;&|]+))""")
_DUMP = re.compile(r"(?:^|[\s;|&(])(?:strings|xxd|od|hexdump|hd)\s")
_NO_READER = re.compile(r"UnicodeDecodeError|ModuleNotFoundError|ImportError|No module named|command not found|not recognized as|can't decode byte")


def _sealed(p: Path) -> bool:
    """A document or archive that is not plain text."""
    from meshpool_harness import docread
    try:
        return p.exists() and docread.opens_as_text(p) and (p.is_dir() or docread.MORE.is_binary(docread.MORE.head_of(p), p.name))
    except OSError:
        return False


def reader(p: Path, name: str) -> str:
    """The sentence that sends the model to the reader of p, or says that there is none."""
    from meshpool_harness import docread
    M = docread.MORE
    if p.suffix.lower() in M.SAY or M.is_part(p):
        return str(M.for_model(M.cannot(p)))
    return (f'{p.name} is not a plain text file, so this does not show what it says. Read it with read_document or read_file, path '
            f'"{name}": you get its words, tables or file list.')


def of_command(command: str, code: int, out: str, cwd: Path, root: Path) -> str:
    """A line under the output of a command that printed the bytes of such a file, or had no program to open it with."""
    if not (out.count("\ufffd") >= 3 or "\0" in out or _DUMP.search(command) or (code not in (0, 124) and _NO_READER.search(out))):
        return ""
    names = [m.group(2) for m in _QUOTED.finditer(command)] + _WORD.findall(command)
    dirs = [Path(cwd), Path(root)] + [Path(cwd) / next(g for g in m.groups() if g) for m in _CD.finditer(command)]
    for n in dict.fromkeys(names[:40]):
        for d in dirs:
            p = d / n
            if _sealed(p):
                try:
                    n = p.resolve().relative_to(Path(root).resolve()).as_posix()
                except (OSError, ValueError):
                    n = str(p)
                return f"\n[meshpool: {reader(p, n)}]"
    return ""


def of_search(p: Path, name: str) -> str:
    """The answer to a search for text inside such a file: "no matches" would be taken for "it is not in there"."""
    return f"This file was not searched. {reader(p, name)}" if p.is_file() and _sealed(p) else ""


def of_edit(p: Path | None, name: str) -> str:
    """The answer when an edit of such a file found nothing to change. "Read it before editing" goes round in a circle."""
    if p is None or not _sealed(p):
        return ""
    way = ("change it with edit_office_file, or with a Python library for its format" if p.suffix.lower() in (".xlsx", ".xlsm", ".docx", ".pptx")
           else "read it with read_document or read_file, and write the changed content to a new file (a table as .csv, a text as .md)")
    return (f"{name} is not a text file, so a text edit cannot change it. Nothing was written. To change what it says, {way}. "
            "Tell the user that the original stays as it is.")


def keep_original(p: Path | None, run_dir: Path) -> str:
    """Call it before text is written over p: when p is such a file, its bytes are kept, and the sentence to add to the
    answer says where."""
    if p is None or not p.is_file() or not _sealed(p):
        return ""
    d = Path(run_dir) / "replaced"
    try:
        d.mkdir(parents=True, exist_ok=True)
        kept = d / f"{time.time_ns() % 10 ** 10}_{p.name}"
        shutil.copyfile(p, kept)
    except OSError:
        return ""
    return (f"\nWarning: {p.name} was not a text file, and text was written over it, so it cannot be opened in its app now. The original is kept at "
            f"{kept}. Unless the user asked for this, copy it back over {p.name} and write your text to a new name.")
