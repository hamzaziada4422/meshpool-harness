"""Scanned reports read ahead: when a message asks for a DCF or a model from financial statements, the scanned PDFs
attached to it (or named in the message) start reading at once, in the background, while the agent plans.

The 0.0.35 DCF run: the agent looked around for ten minutes before it asked for the first report, then waited one and a
half to five minutes on every read. The pages read here land in the same page cache read_document and
read_financials use (scanread.read_one, keyed by the file's hash and the page), and a page lock across processes
means the agent's own read of a page waits for this one instead of reading it a second time.

Only scanned pages are read (a PDF with a text layer is quick anyway). One file at a time, in one thread, so the laptop
stays usable. MH_PREWARM=0 turns it off."""
from __future__ import annotations

import os
import re
import threading
from pathlib import Path

MAX_FILES = 8
MAX_BYTES = 200 * 1024 * 1024
_SEEN: set = set()
_QUEUE: list = []
_LOCK = threading.Lock()
_RUNNING = {"thread": None}


def swallowed(exc, where):
    try:
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:
        return
    _note(exc, where)


def on() -> bool:
    return os.environ.get("MH_PREWARM", "1") != "0"


# a message whose work reads financial statements: a DCF, a model, the historicals, a spread of the reports
_WANTS = re.compile(r"(?i)\bDCFs?\b|discounted[- ]cash[- ]flows?|\bvaluations?\b|\bintrinsic value\b|"
                    r"\bfinancial (?:statements?|models?|reports?)\b|\bhistorical (?:financials?|statements?)\b|"
                    r"\bfinancials\b|\bannual reports?\b|\baudited\b|\bthree[- ]statement\b|\bspread(?:ing)?\b|"
                    r"\b(?:income statements?|balance sheets?|cash ?flow statements?)\b")


# a file named like a financial report (fy2024.pdf, Annual report 2023.pdf, eas_fy2025.pdf, statements-2022.pdf)
REPORT_NAME = re.compile(r"(?i)(?<![a-z])fy|annual|report|financ|statement|audit|accounts|results|(?<!\d)(?:19|20)\d\d(?!\d)|"
                         r"q[1-4]|interim|10-?k|20-?f")


def wants(text: str) -> bool:
    return bool(_WANTS.search(str(text or "").split("\n\n\u200b")[0][:4000]))


_SEP = re.compile(r"[\s_\-\u2010-\u2015]+")
_MIN_NAME_LETTERS = 4
_WORD = re.compile(r"[^\W_]+")


def _norm(s: str) -> str:
    return _SEP.sub(" ", s.casefold()).strip()


def _said(text) -> str:
    """The visible part of a message, any case, with Windows paths written like the others."""
    return str(text or "").split("\n\n\u200b")[0].replace("\\", "/").casefold()


_QUOTES = {"'": "'", '"': '"', "`": "`", "\u201d": "\u201c", "\u2019": "\u2018", "\u00bb": "\u00ab"}         # the closing one: the opening one


def _own_folder(p: Path, before: str, root: Path | None, whole: bool = False) -> bool:
    """True when before ends with p's own folder, as far up as it is written: "/archive/reports/" is not "/work/reports/".
    whole: before is all that stands in the quotes, so "client a/" is not the folder "a"."""
    if re.search(r"(?<![\w./-])\./$", before):          # "./metrics.pdf" is the one in the chat's own folder
        return root is None or p.parent == root
    first = True
    for part in reversed(p.parent.parts):
        name, before = part.casefold().strip("\\/"), before[:-1]
        if not name:                                     # the top: "/" was the last thing written
            return not re.search(r"[\w.~-]$", before)
        if not re.search(rf"(?<![\w-]){re.escape(name)}$", before):
            return not first and re.search(r"(?:^|[^\w.~/-])(?:\.\.?|~)$", before) is not None      # "../reports/"
        before, first = before[:-len(name)], False
        if not before.endswith("/"):
            return not (whole and before)
    return not first


def _spelled(name: str) -> str:
    return _SEP.pattern.join(re.escape(w) for w in name.split(" "))


def _named_in(p: Path, said: str, root: Path | None = None, others: list | tuple = ()) -> bool:
    """others: files of the same name. "client a/metrics.pdf" names theirs when one of them lies in "client a", not in "a"."""
    name = _norm(p.stem)
    if not name:
        return False
    esc = _spelled(name)
    bare = r"|(?![^\W_])(?!\.[a-z0-9]|/|[_-][^\W_]|[^\S\r\n]+[\w-]+\.pdf)" if sum(c.isalpha() for c in name) >= _MIN_NAME_LETTERS else ""
    for m in re.finditer(rf"(?<![^\W_])(?<![^\W_][_-]){esc}(?:\.pdf(?![^\W_]|\.[a-z0-9]){bare})", said):
        before, whole = said[:m.start()], False
        if (opens := _QUOTES.get(said[m.end():m.end() + 1])) and (i := before.rfind(opens)) >= 0 and "\n" not in before[i:]:
            before, whole = before[i + 1:], True
        if not before.endswith("/"):
            if whole and before.strip() and root is not None:                # "Acme 2024.pdf" in quotes is not the file 2024.pdf
                continue
            return True
        if _own_folder(p, before, root, whole) and not any(     # "client-a/metrics.pdf" is not client-b's file
                o.parent.name.casefold().endswith(" " + p.parent.name.casefold()) and _own_folder(o, before, root, whole) for o in others if o is not p):
            return True
    return False


def named_in(path: str | Path, text: str) -> bool:
    """True when the visible part of text names this PDF (with or without .pdf, any case, spaces/dashes/underscores
    treated alike; at least four letters unless .pdf is written). A folder written in front has to be the file's own."""
    return _named_in(Path(str(path).replace("\\", "/")), _said(text))


def candidates(attached: list, folder: str | Path | None, text: str | None = None) -> list[Path]:
    """The PDFs to read ahead: the ones attached to this message first, then those named in text (or, when no message
    is given, those named like a report) at the top of the chat's folder and one level down, newest first. Never more
    than MAX_FILES, never a huge file."""
    out: list[Path] = []
    seen: set[Path] = set()

    def add(p: Path, within: Path | None = None) -> None:
        """within: a file found in the chat's folder has to lie there, not only a link to it."""
        try:
            if p.suffix.lower() != ".pdf" or not p.is_file() or not (0 < p.stat().st_size <= MAX_BYTES):
                return
            rp = p.resolve()
            if within is not None and within.resolve() not in rp.parents:
                return
            if rp not in seen:
                seen.add(rp)
                out.append(p)
        except OSError:
            pass
    for a in attached or []:
        add(Path(str(a)))
    if folder:
        said = None if text is None else _said(text)
        if said is None or said.strip():
            root = Path(str(folder))
            try:
                found = [p for p in root.glob("*.pdf")] + [p for p in root.glob("*/*.pdf")
                                                           if not p.parent.name.startswith(".")]
                found.sort(key=lambda p: p.stat().st_mtime, reverse=True)
            except OSError:
                found = []
            same: dict[str, list[Path]] = {}                                   # the files of one name, in all folders
            for p in found:
                same.setdefault(p.name.casefold(), []).append(p)
            words = set(_WORD.findall(said or ""))
            if said is None:                           # beside a file the agent opened: sibling reports
                found = [p for p in found if REPORT_NAME.search(p.stem)]
            else:                                      # chat folder: only files the message names
                found = [p for p in found if words.issuperset(_WORD.findall(_norm(p.stem)))]
                names = {_norm(p.stem) for p in found}
            for p in found:
                rest = said
                for longer in (n for n in names if n.endswith(" " + _norm(p.stem))) if said is not None else ():
                    rest = re.sub(rf"{_spelled(longer)}\.pdf", "\n", rest)     # "acme 2024.pdf" does not also name 2024.pdf
                if said is None or _named_in(p, rest, root, same[p.name.casefold()]):
                    add(p, root)
    return out[:MAX_FILES]


def start(paths: list) -> int:
    """Queue these PDFs for reading ahead; the ones queued before (same file, same size and time) are skipped. The
    number queued now."""
    if not on():
        return 0
    n = 0
    with _LOCK:
        for p in paths:
            try:
                st = Path(p).stat()
            except OSError:
                continue
            key = (str(Path(p).resolve()), st.st_size, st.st_mtime_ns)
            if key in _SEEN:
                continue
            _SEEN.add(key)
            _QUEUE.append(Path(p))
            n += 1
        t = _RUNNING["thread"]
        if n and (t is None or not t.is_alive()):
            t = threading.Thread(target=_run, name="meshpool-prewarm", daemon=True)
            _RUNNING["thread"] = t
            t.start()
    return n


def _run() -> None:
    while True:
        with _LOCK:
            if not _QUEUE:
                _RUNNING["thread"] = None
                return
            p = _QUEUE.pop(0)
        try:
            read_ahead(p)
        except Exception as e:  # noqa: BLE001 - reading ahead never breaks anything: the agent reads it itself
            swallowed(e, "prewarm._run")


def read_ahead(p: Path) -> bool:
    """Read the scanned pages of one PDF into the page cache. False when it has none (or no reader is set up)."""
    from meshpool_harness import pdfpages as PP
    from meshpool_harness import scanread as SR
    infos = PP.classify(p)
    if not any(i.needs_reading for i in infos):
        return False
    opts = SR.default_opts()
    if not (opts.get("vision") or opts.get("local")):
        return False
    SR.read_pdf(p, infos=infos, want_pictures=False)
    return True
