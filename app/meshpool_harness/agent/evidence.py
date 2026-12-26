"""What a reply can be checked against: the files, pages and tool results of a chat, as they are now.

A document is read from the disk at the end of the turn, not from what a tool showed of it: a cut read, a page range or
a read before the person replaced the file is not the document. Files are kept by path, time and size, so a chat about
one report reads it once. Nothing here calls a model or the network, and nothing here raises.
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field, replace
from pathlib import Path

from meshpool_harness.agent import saidnum as S
from meshpool_harness.agent.sources import SAVED as _SAVED

TABLE_EXT = {".csv", ".tsv", ".xlsx", ".xlsm"}
TEXT_EXT = {".txt", ".md", ".log", ".json", ".html", ".htm", ".xml", ".yaml", ".yml", ".rst", ".srt", ".vtt"}
DOC_EXT = {".pdf", ".docx", ".pptx", ".rtf", ".odt", ".eml", ".epub"}
MAX_FILES, MAX_BYTES, MAX_CHARS, MAX_PAGES, MAX_ROWS = 8, 12_000_000, 600_000, 150, 20_000
CSV_CHARS = 2_000_000
MAX_BOOK = 1_500_000                             # a larger workbook takes seconds to open
TOTAL_ROW = re.compile(r"(?i)^\W*(?:grand |sub-?|net |overall )?totals?\b|^\W*sum\b|^\W*(?:ال)?[إا]جمالي|^\W*(?:ال)?مجموع")
READ_TOOL = re.compile(r"(?i)(read_document|read_file|view_file|ocr|recalc_and_read)$")
FETCH_TOOL = re.compile(r"(?i)(fetch_url|web_fetch|browser_open|open_page|scrape)$")
SHELL_TOOL = re.compile(r"(?i)^(?:exec_command|shell|bash|bash_many|write_stdin)$")
_FAILED_HEAD = re.compile(r"^\s*(?:ERROR\b|Error:|error:|Could not |meshpool cannot |HTTP [45]\d\d|\[exit (?!0\])\d+\])")


@dataclass
class Doc:
    name: str
    path: str = ""                               # the file, or the address of a page
    text: str = ""
    pages: list = field(default_factory=list)    # the text of each page of a PDF
    web: bool = False
    made: bool = False                           # this turn wrote it: not a source for the reply
    cut: bool = False                            # too long to hold: only its start is here, so nothing is compared with it
    lines: int = 0
    _sent: list | None = None
    _words: set | None = None

    @property
    def vocabulary(self) -> set:
        """Every word of the document, cut to its stem, and every id in it ("inv 03")."""
        if self._words is None:
            seen = set(re.findall(r"\w[\w&'-]*", self.name + "\n" + S.plain(self.text)))
            self._words = S.stems(" ".join(re.sub(r"[_\W]+", " ", w) for w in seen)) | {words(w) for w in seen if re.search(r"\d", w)}
        return self._words

    @property
    def sentences(self) -> list[tuple[str, set]]:
        """(sentence, its content words), worked out once."""
        if self._sent is None:
            out = []
            for line in self.text.splitlines():
                for s in re.split(r"(?<=[.!?\u061f;])\s+(?=[^\W\d_a-z]|\d|[\"'(\u0600-\u06ff])", line):
                    s = s.strip(" |#-*\t")
                    if len(s) > 3 and len(out) < 6000:
                        out.append(s[:600])
            self._sent = [(s, S.stems(s)) for s in out]
        return self._sent


def words(v: str) -> str:
    """A cell or a sentence as lower-case words with single spaces, for whole-word matching."""
    return " ".join(re.findall(r"[^\W_]+", S.plain(v).lower()))


_KEPT: dict = {}


def load(path) -> Doc | None:
    """The document as it is on disk now, or None when it is gone, too large or not a kind that is read here."""
    p = Path(path)
    try:
        st = p.stat()
        ext = p.suffix.lower()
        if not p.is_file() or st.st_size > (MAX_BOOK if ext.startswith(".xls") else MAX_BYTES) or ext not in TABLE_EXT | TEXT_EXT | DOC_EXT:
            return None
        key = (str(p), st.st_mtime_ns, st.st_size)
        if key not in _KEPT:
            while len(_KEPT) >= 24:
                _KEPT.pop(next(iter(_KEPT)))
            _KEPT[key] = _read(p, ext)
        d = _KEPT[key]
        return replace(d, _sent=[] if d.cut else d.sentences, _words=set() if d.cut else d.vocabulary) if d and d.text.strip() else None
    except Exception:  # noqa: BLE001 - a file that cannot be read is simply nothing to check against
        return None


def _read(p: Path, ext: str) -> Doc | None:
    d = Doc(p.name, str(p))
    if ext in (".csv", ".tsv"):
        from meshpool_harness import docread
        whole = docread.decode_text(p.read_bytes())
        d.text, d.lines = whole[:CSV_CHARS], len(whole.splitlines())
        d.cut = len(whole) > CSV_CHARS or d.lines > MAX_ROWS
        if d.cut:
            return d
    elif ext in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        wb = load_workbook(str(p), data_only=True, read_only=True)
        d.cut = len(wb.worksheets) > 20
        try:
            for ws in wb.worksheets[:20]:
                rows = []
                for r in ws.iter_rows(values_only=True):
                    rows.append(list(r))
                    if len(rows) > MAX_ROWS:
                        d.cut = True
                        break
                d.text += "\n".join(" | ".join(str(c) for c in r if c is not None) for r in rows)[:CSV_CHARS] + "\n"
        finally:
            wb.close()
    elif ext == ".pdf":
        from meshpool_harness import pdfium_lock as PL
        with PL.reader(p) as r:
            if len(r.pages) > MAX_PAGES:
                return None
            d.pages = [(pg.extract_text() or "") for pg in r.pages]
        if sum(len(x.strip()) for x in d.pages) < 20 * max(1, len(d.pages) // 2) and not any(x.strip() for x in d.pages[:3]):
            return None                                       # a scan: its words are not here to compare with
        whole = "\n".join(d.pages)
        d.text, d.cut = whole[:MAX_CHARS], len(whole) > MAX_CHARS
    elif ext in TEXT_EXT:
        from meshpool_harness import docread
        whole = docread.decode_text(p.read_bytes())
        d.text, d.lines, d.cut = whole[:MAX_CHARS], len(whole.splitlines()), len(whole) > MAX_CHARS
    else:
        from meshpool_harness import docread
        d.text = docread.extract(p, max_chars=MAX_CHARS)
        d.cut = len(d.text) >= MAX_CHARS
    return d


# ------------------------------------------------------------------------------------------------------------ the chat
@dataclass
class Call:
    name: str
    args: dict
    out: str
    ok: bool

    @property
    def cmd(self) -> str:
        """The command of a shell call, else ""."""
        if not SHELL_TOOL.search(self.name):
            return ""
        c = self.args.get("cmd") or self.args.get("command") or self.args.get("commands") or ""
        c = " ".join(map(str, c)) if isinstance(c, list) else str(c)
        return re.sub(r"^\s*(?:/\S+/)?(?:ba|z)?sh\s+-l?c\s+", "", c)


def text_of(m: dict) -> str:
    c = m.get("content")
    if isinstance(c, list):
        return "\n".join(str(p.get("text") or "") for p in c if isinstance(p, dict))
    return str(c or "")


def calls(messages: list) -> list[Call]:
    outs = {m.get("tool_call_id"): text_of(m) for m in messages if m.get("role") == "tool"}
    res = []
    for m in messages:
        for c in m.get("tool_calls") or []:
            f = c.get("function") or {}
            try:
                a = json.loads(f.get("arguments") or "{}")
            except (ValueError, TypeError):
                a = {}
            out = outs.get(c.get("id"), "")
            body = re.sub(r"^\s*<untrusted_content[^>]*>\s*", "", out)
            res.append(Call(str(f.get("name") or ""), a if isinstance(a, dict) else {}, out, not _FAILED_HEAD.match(body)))
    return res


_NAMED = re.compile(r"[\w][\w .()&+-]*?\.(?:csv|tsv|xlsx|xlsm|docx|pdf|pptx|txt|md|log|json|html?)\b", re.I)


def _own(text: str) -> str:
    """The person's own words: the message without the files the app put in it."""
    return text.split("\u200b")[0]


def _is_user(m: dict) -> bool:
    return m.get("role") == "user" and not text_of(m).lstrip().startswith("[meshpool]")


def _stood(messages: list) -> list:
    """The messages without the drafts that were sent back, the notes that sent them back and the replies delivered
    with a "Please check" line: a number the check did not accept is no evidence for itself the next time."""
    notes = [m.get("role") == "user" and text_of(m).lstrip().startswith("[meshpool]") for m in messages]
    return [m for i, m in enumerate(messages) if not notes[i] and not (
        m.get("role") == "assistant" and (i + 1 < len(notes) and notes[i + 1] or re.search(r"(?m)^(?:Please check|يرجى التحقق): ", text_of(m))))]


class Evidence:
    """Built once per turn's end: `docs` (files now, and pages fetched), `asked`, `steps` (this turn's calls)."""

    def __init__(self, root, messages: list, start: int, made=()):
        self.root = Path(root)
        msgs = messages[-400:]
        start = max(0, start - (len(messages) - len(msgs)))
        before, now = msgs[:start], msgs[start:]
        self.steps = calls(now)
        self.asked = "\n".join(_own(text_of(m)) for m in now if _is_user(m)).strip()
        theirs = "\n".join(_own(text_of(m)) for m in msgs if _is_user(m))
        self.made = {str(Path(self.root / f).resolve()) for f in made}
        self._t0 = time.time()
        self.docs: list[Doc] = []
        self.long: list[Doc] = []                             # known only by their start
        old = calls(before)
        self.unread = 0                                       # files of the chat whose words are not here
        self._files(before, now, old)
        for c in [*old, *self.steps]:
            url = str(c.args.get("url") or "")
            if FETCH_TOOL.search(c.name) and url.startswith("http") and c.ok:
                self.docs.append(Doc(re.sub(r"^https?://(?:www\.)?", "", url).split("/")[0], url, c.out[:200_000], web=True))
        outs = "\n".join(c.out[:60_000] for c in self.steps)
        self.now_text = "\n".join([theirs, outs, *(d.text for d in [*self.docs, *self.long])])
        self.all_text = "\n".join([self.now_text, *(text_of(m) for m in _stood(before)), *(json.dumps(c.args, ensure_ascii=False) for c in self.steps)])
        self.words = set().union(*(d.vocabulary for d in self.docs))

    def _files(self, before: list, now: list, old: list) -> None:
        """The files the chat is about, latest first: attached, read by a tool, named in a command or a message."""
        found: dict[str, None] = {}

        def add(p):
            q = Path(p) if os.path.isabs(str(p)) else self.root / str(p)
            try:
                q = q.resolve()
                if not q.is_file() or ".meshpool" in q.parts:
                    return
            except (OSError, ValueError):
                return
            found.pop(str(q), None)
            found[str(q)] = None

        for group, steps in ((before, old), (now, self.steps)):
            for m in group:
                if _is_user(m):
                    t = text_of(m)
                    for x in _SAVED.finditer(t):
                        add(x.group(2))
                    for x in _NAMED.finditer(_own(t)):
                        self._add_named(x.group(0), add)
            for c in steps:
                p = c.args.get("path") or c.args.get("file") or c.args.get("file_path")
                if READ_TOOL.search(c.name) and p:
                    add(p)
                for x in _NAMED.finditer(c.cmd[:6000]):
                    self._add_named(x.group(0), add)
        for path in list(found)[::-1][:MAX_FILES]:
            if time.time() - self._t0 > 6:                    # never hold a reply up for reading
                break
            d = load(path)
            if d and d.cut:
                self.long.append(d)
                self.unread += 1
            elif d:
                d.made = path in self.made
                self.docs.append(d)
            else:
                self.unread += 1

    def _add_named(self, name: str, add) -> None:
        parts = name.strip().split(" ")
        for k in range(len(parts)):                           # "convert sales.csv": the name may start at any word
            n = " ".join(parts[k:]).strip("'\"()")
            if n and (self.root / n).is_file():
                add(n)
                return
