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
from bisect import bisect_left
from dataclasses import dataclass, field, replace
from pathlib import Path

from meshpool_harness.agent import saidnum as S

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
class Table:
    where: str                                   # "sales.csv" or "budget.xlsx (Sheet1)"
    head: list
    rows: list                                   # the cells of each row
    labels: dict = field(default_factory=dict)   # words of a text cell -> the rows it stands in
    numeric: list = field(default_factory=list)  # the columns of amounts

    def __post_init__(self):
        width = len(self.head)
        self.rows = [list(r)[:width] + [None] * (width - len(r)) for r in self.rows]
        for c in range(width):
            vals = [r[c] for r in self.rows if r[c] not in (None, "")]
            nums = [v for v in vals if isinstance(v, float)]
            years = nums and all(v == int(v) and 1900 <= v <= 2100 for v in nums)
            if nums and len(nums) >= 0.6 * len(vals) and not years:
                self.numeric.append(c)
        for i, r in enumerate(self.rows):
            for v in r:
                if isinstance(v, str) and 1 < len(v.strip()) <= 60 and re.search(r"[^\W\d_]", v):
                    self.labels.setdefault(words(v), []).append(i)

    def data(self, rows=None) -> list[int]:
        """The rows that are not a total of the others."""
        return [i for i in (range(len(self.rows)) if rows is None else rows)
                if not any(isinstance(v, str) and TOTAL_ROW.search(v) for v in self.rows[i])]

    def shown(self, name: str) -> str:
        """A row's name as the file writes it."""
        return next((str(v).strip() for v in self.rows[self.labels[name][0]] if isinstance(v, str) and words(v) == name), name)

    def values(self, col: int, rows=None) -> list[float]:
        return [self.rows[i][col] for i in self.data(rows) if isinstance(self.rows[i][col], float)]


@dataclass
class Doc:
    name: str
    path: str = ""                               # the file, or the address of a page
    text: str = ""
    pages: list = field(default_factory=list)    # the text of each page of a PDF
    tables: list = field(default_factory=list)
    web: bool = False
    made: bool = False                           # this turn wrote it: not a source for the reply
    cut: bool = False                            # too long to hold: only its start is here, so nothing is compared with it
    lines: int = 0
    old: str = ""                                # what earlier turns were shown of it
    _sent: list | None = None
    _words: set | None = None
    memo: dict = field(default_factory=dict)     # what samefact.py works out from it, kept with the file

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


def _cell(v):
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if hasattr(v, "strftime"):
        return v.strftime("%Y-%m-%d")
    t = S.plain(str(v)).strip()
    if re.fullmatch(r"[-(]?\s?(?:(?:" + "|".join(S._CODES) + r"|LE)\s?|[$€£]\s?)?-?\d[\d,]*(?:\.\d+)?\)?\s?(?:[A-Z]{3}|[€£$])?", t) and not re.match(r"0\d", t):
        x = re.sub(r"[^\d.]", "", t)
        try:
            return -float(x) if t.startswith(("-", "(")) or re.search(r"[A-Z$€£]\s?-", t) else float(x)
        except ValueError:
            return t
    return t


def _years_only(r: list, none_too: bool = False) -> bool:
    """The numbers in this header row are years ("EGP m, 2023, 2024"), and there are some (or none at all)."""
    nums = [c for c in r if isinstance(c, float)]
    return all(1900 <= c <= 2100 and c == int(c) for c in nums) and (bool(nums) or none_too)


def table(where: str, rows: list) -> Table | None:
    """The table in these rows: its header is the first row with two or more words above a row with a number."""
    rows = [[_cell(c) for c in r] for r in rows[:MAX_ROWS]]
    for i, r in enumerate(rows[:15]):
        if sum(isinstance(c, str) and bool(re.search(r"[^\W\d_]", c)) for c in r) >= 1 + (not _years_only(r)) \
                and _years_only(r, True):
            body = [x for x in rows[i + 1:] if any(c not in (None, "") for c in x)]
            if body and any(isinstance(c, float) for x in body for c in x):
                return Table(where, [f"{c:.0f}" if isinstance(c, float) else str(c or "") for c in r], body)
    return None


_KEPT: dict = {}
_DIGITS = re.compile(r"\d{1,3}(?:[,\u00a0']\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)*")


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


def _uncounted(p: Path) -> bool:
    """The workbook holds formulas whose results are not saved in it: a script wrote it and no program counted it yet."""
    import zipfile
    with zipfile.ZipFile(p) as z:
        return any(re.search(rb"</f>\s*(?:<v\s*/>|<v>\s*</v>)?\s*</c>", z.read(n)) for n in z.namelist()
                   if n.startswith("xl/worksheets/") and n.endswith(".xml"))


def _read(p: Path, ext: str) -> Doc | None:
    d = Doc(p.name, str(p))
    if ext in (".csv", ".tsv"):
        import csv
        from meshpool_harness import docread
        whole = docread.decode_text(p.read_bytes())
        d.text, d.lines = whole[:CSV_CHARS], len(whole.splitlines())
        d.cut = len(whole) > CSV_CHARS or d.lines > MAX_ROWS
        if d.cut:
            return d
        rows = list(csv.reader(d.text.splitlines(), delimiter="\t" if ext == ".tsv" else docread.sniff_delimiter(d.text)))
        t = table(p.name, rows)
        d.tables = [t] if t else []
    elif ext in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        wb = load_workbook(str(p), data_only=True, read_only=True)
        d.cut = len(wb.worksheets) > 20 or _uncounted(p)
        try:
            for ws in wb.worksheets[:20]:
                rows = []
                for r in ws.iter_rows(values_only=True):
                    rows.append(list(r))
                    if len(rows) > MAX_ROWS:
                        d.cut = True
                        break
                t = table(p.name + (f" ({ws.title})" if len(wb.worksheets) > 1 else ""), rows)
                d.tables += [t] if t else []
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
    if ext == ".docx":
        import docx
        for i, t in enumerate(docx.Document(str(p)).tables[:40]):
            t = table(p.name, [[c.text for c in r.cells] for r in t.rows])
            d.tables += [t] if t else []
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


_SAVED = re.compile(r"'([^'\n]+)'[^\n]*?saved at:\s*([^\n]+?)(?:\]|\. (?:It|Its|Read|Use)\b)([^\u200b]*)")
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
        self.user_words = "\n".join(_own(text_of(m)) for m in msgs if _is_user(m))
        self.made = {str(Path(self.root / f).resolve()) for f in made}
        self._t0 = time.time()
        self.docs: list[Doc] = []
        self.long: list[Doc] = []                             # known only by their start
        old = calls(before)
        self.old_docs: dict[str, str] = {}
        self.unread = 0                                       # files of the chat whose words are not here
        self._files(before, now, old)
        for c in [*old, *self.steps]:
            url = str(c.args.get("url") or "")
            if FETCH_TOOL.search(c.name) and url.startswith("http") and c.ok:
                self.docs.append(Doc(re.sub(r"^https?://(?:www\.)?", "", url).split("/")[0], url, c.out[:200_000], web=True))
        outs = "\n".join(c.out[:60_000] for c in self.steps)
        self.tool_text = outs
        self.now_text = "\n".join([self.user_words, outs, *(d.text for d in [*self.docs, *self.long])])
        self.all_text = "\n".join([self.now_text, *(text_of(m) for m in _stood(before)), *(json.dumps(c.args, ensure_ascii=False) for c in self.steps)])
        self.until = time.time() + 4                          # a check that takes longer than this is not worth the wait
        self._known = self._old = self._given = None
        self.words = set().union(*(d.vocabulary for d in self.docs))
        self._replies = "\n".join(text_of(m) for m in _stood(before) if m.get("role") == "assistant")
        self._outs = [(c, c.out[:60_000]) for c in [*old, *self.steps]]

    def _files(self, before: list, now: list, old: list) -> None:
        """The files the chat is about, latest first: attached, read by a tool, named in a command or a message."""
        found: dict[str, None] = {}

        def add(p, shown: str = ""):
            q = Path(p) if os.path.isabs(str(p)) else self.root / str(p)
            try:
                q = q.resolve()
                if not q.is_file() or ".meshpool" in q.parts:
                    return
            except (OSError, ValueError):
                return
            found.pop(str(q), None)
            found[str(q)] = None
            if shown:
                self.old_docs[str(q)] = self.old_docs.get(str(q), "") + "\n" + shown

        for group, steps, past in ((before, old, True), (now, self.steps, False)):
            for m in group:
                if _is_user(m):
                    t = text_of(m)
                    for x in _SAVED.finditer(t):
                        add(x.group(2), x.group(3) if past else "")
                    for x in _NAMED.finditer(_own(t)):
                        self._add_named(x.group(0), add)
            for c in steps:
                p = c.args.get("path") or c.args.get("file") or c.args.get("file_path")
                if READ_TOOL.search(c.name) and p:
                    add(p, c.out if past else "")
                for x in _NAMED.finditer(c.cmd[:6000]):
                    self._add_named(x.group(0), add, c.out if past else "")
        for path in list(found)[::-1][:MAX_FILES]:
            if time.time() - self._t0 > 6:                    # never hold a reply up for reading
                break
            d = load(path)
            if d and d.cut:
                self.long.append(d)
                self.unread += 1
            elif d:
                d.made, d.old = path in self.made, self.old_docs.get(path, "")
                self.docs.append(d)
            else:
                self.unread += 1

    def _add_named(self, name: str, add, shown: str = "") -> None:
        parts = name.strip().split(" ")
        for k in range(len(parts)):                           # "convert sales.csv": the name may start at any word
            n = " ".join(parts[k:]).strip("'\"()")
            if n and (self.root / n).is_file():
                add(n, shown)
                return

    # ---- is this number anywhere? --------------------------------------------------------------------------------
    @staticmethod
    def _pool(text: str) -> list[float]:
        """Every number in the text, read generously: a page number too, because "known" only ever lets a reply pass."""
        vals = set()
        for m in _DIGITS.finditer(S.plain(text[:1_500_000])):
            v, _step, alts = S._values(m.group(0))
            vals |= {v, *alts}
        vals |= {float(x) for x in re.findall(r"\d+(?:\.\d+)?", S.plain(text[:1_500_000])) if len(x) < 25}     # a CSV line's commas
        return sorted(vals)

    @staticmethod
    def _in(pool: list[float], n: S.Num, loose: float = 0.0, scaled: bool = True) -> bool:
        for v in (n.value, *n.alts):
            v = abs(v)
            for k in (1.0, 1e3, 1e6, 1e9, 1e-3, 1e-6) if scaled and (v >= 1000 or n.scale != 1.0) else (1.0,):
                tol = max(n.slack, loose * v) / k
                i = bisect_left(pool, v / k - tol)
                if i < len(pool) and pool[i] <= v / k + tol:
                    return True
        return False

    def known(self, n: S.Num, loose: float = 0.0, scaled: bool = True) -> bool:
        """The number stands in something current: a file, a page, this turn's tool results or the person's words."""
        if self._known is None:
            extra = [abs(v) for d in self.docs for t in d.tables for r in t.rows for v in r if isinstance(v, float)]
            self._known = sorted({*self._pool(self.now_text), *extra})
        return self._in(self._known, n, loose, scaled)

    @property
    def late(self) -> bool:
        return time.time() > self.until

    def given(self, n: S.Num) -> bool:
        """The number came from the person, from an answer this chat already gave, or from a result that is not a copy
        of a file here (a script that worked it out)."""
        if self._given is None:
            files = {d.name for d in self.docs}
            own = [out for c, out in self._outs if not (READ_TOOL.search(c.name) and Path(str(c.args.get("path") or c.args.get("file") or "")).name in files)
                   and not (FETCH_TOOL.search(c.name) and c.ok)]
            copied = {words(ln) for d in self.docs for ln in d.text.splitlines()} if own else set()
            lines = [ln for out in own for ln in out.splitlines() if words(ln) and words(ln) not in copied]
            self._given = [sorted({abs(v) for t in ts for m in S.numbers(t) for v in (m.value, m.value / m.scale, *m.alts)})
                           for ts in ([self.user_words, "\n".join(lines[:4000])], [self._replies])]
        forms = [n] if n.scale == 1.0 else [n, replace(n, value=n.value / n.scale, step=n.step / n.scale)]
        now, before = (any(self._in(pool, x, scaled=False) for x in forms) for pool in self._given)
        return now or before and not any(self.in_old(d, n) and not self._in(self._pool(d.text), n) for d in self.docs)      # the file changed since

    def in_old(self, d: Doc, n: S.Num) -> bool:
        """An earlier read of this file showed the number."""
        return bool(d.old) and self._in(self._pool(d.old), n)

    def said_before(self, n: S.Num) -> bool:
        if self._old is None:
            self._old = self._pool(self.all_text)
        return self._in(self._old, n)
