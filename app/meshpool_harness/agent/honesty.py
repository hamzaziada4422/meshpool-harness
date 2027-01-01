"""Claims and honesty checks for finished deliverables (decks, workbooks, documents).

Four small, structural safeguards. None of them is a prompt that asks the agent to behave.

1. blind_verify: a fresh model call that never sees the agent's reply or reasoning. It gets the figures taken from the
   finished file and the user's source texts, and says where each figure comes from. The reply is compared with that
   afterwards (compare_reply). It runs whenever a turn produced a deliverable, whether or not a check tool passed.
   No money or no network: the result is "not verified", the turn is never blocked.
2. unbacked_claims / rewrite_unbacked: a sentence that says something was checked, tied or sourced from X needs a tool
   call this turn that touched X. Otherwise the sentence is rewritten to say it was not verified.
3. conflicts / conflict_line: a number the user states that differs from the figure in their own files by more than
   0.5 percent, when item, year, unit and source are certain. The reply names both in one plain line.
4. blocker_text: the plain closing message of report_blocker ("Can't finish this honestly").
"""
from __future__ import annotations

import functools
import json
import os
import re
import time
from pathlib import Path

from meshpool_harness.core.deliver import OFFICE_PART_RX

DELIVERABLE_EXT = (".pptx", ".xlsx", ".xlsm", ".docx")
SOURCE_EXT = (".pdf", ".docx", ".xlsx", ".xlsm", ".csv", ".txt", ".md", ".pptx", ".png", ".jpg", ".jpeg")
# Files that can show where a figure comes from and do nothing else: alone in the folder they start no check, and no figure the
# person states is held against one (a page may be what they want changed, a mail may be about a rival: conflicts).
MORE_EXT = (".eml", ".msg", ".docm", ".doc", ".odt", ".rtf", ".pages", ".xls", ".xlsb", ".ods", ".numbers", ".tsv", ".ppt", ".odp",
            ".webp", ".heic", ".tif", ".tiff", ".html", ".htm")
_SKIP_DIRS = {".git", ".meshpool", ".run", "node_modules", "__pycache__", ".venv", "venv"}
MAX_FIGURES = 60
MAX_SOURCES = 24                # files read for one check
MAX_SOURCE_CHARS = 90000


# ---------- the numbers --------------------------------------------------------------------------------------------
_CUR = r"(?:[$€£¥]|\b(?:USD|EUR|GBP|JPY|CHF)\b)"
# thousands set apart by a blank or an apostrophe: 75 854,05 and 1'234.50
_SPACED = re.compile(r"(?<![\w.,])\d{1,3}(?:(['\u2019\u00a0\u2009\u202f ])\d{3})(?:\1\d{3})*(?:[.,]\d+)?(?!\d|[.,]\d)")
_POINTED = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)+(?!\d)")
# what only a text with decimal commas writes: 1.234,50 or 75 854,05, 17,5 beside a currency or a %, and 1.234 € or 1 234 €
_COMMAS = re.compile(r"(?<![\w.,])\d{1,3}(?:([.'\u2019\u00a0\u2009\u202f ])\d{3})(?:\1\d{3}){0,6},\d{1,2}(?!\d|[.,]\d)|"
                     rf"(?<![\w.,])\d+,\d{{1,2}}(?!\d|[.,]\d)\s?(?:{_CUR}|%)|{_CUR}\s?-?\d+,\d{{1,2}}(?!\d|[.,]\d)|"
                     rf"(?<![\w.,])[1-9]\d{{0,2}}(?:([. ])\d{{3}})(?:\2\d{{3}}){{0,6}}\s?{_CUR}")
_DM = r"(?<![\w.,])(?:0?[1-9]|[12]\d|3[01])\.(?:0?[1-9]|1[0-2])\."
_DATE = re.compile(_DM + r"(?:\d{4}|\d\d)(?![\w]|[.,]\d)")
_DAY = re.compile(_DM + r"(?!\d)")


def _digits(text: str) -> str:
    from meshpool_harness.agent.work_rule import _western
    return _western(text).replace("\u066a", "%")


def _as_read(text: str, commas: bool) -> str:
    """The text, letter for letter as long, with its figures as parse_numbers reads them (1.234,50 as 01234.50). What can be
    read two ways (1.234 and 580,690, 12 345) is read with a decimal comma or a decimal point, as `commas` says."""
    def spaced(m) -> str:
        if m.group(1) == " " and not commas:
            return m.group()
        return re.sub(r"['\u2019\s]", "", m.group()).replace(",", ".").rjust(len(m.group()), "0")

    def pointed(m) -> str:
        t = m.group()
        if re.fullmatch(r"\d{1,3}(?:\.\d{3})+,\d+|\d{1,3}(?:\.\d{3}){2,}", t) or (commas and re.fullmatch(r"[1-9]\d{0,2}\.\d{3}", t)):
            new = t.replace(".", "").replace(",", ".")
        elif re.fullmatch(r"\d{1,2}(?:,\d\d)+,\d{3}(?:\.\d+)?", t):                  # 1,50,000: a lakh and a half
            new = t.replace(",", "")
        elif commas and re.fullmatch(r"\d+,\d+", t):
            new = t.replace(",", ".")
        else:
            return t
        return new.rjust(len(t), "0")
    return _POINTED.sub(pointed, _SPACED.sub(spaced, _digits(text)))


def _parsed(text: str, read: str, keep_years: bool) -> list:
    """The figures of `read`, each worded as in `text`; `at` is where it stands."""
    from engines.research.library import NUM_RE, parse_numbers
    out = []
    for m in NUM_RE.finditer(read):
        for n in parse_numbers(m.group(), keep_years=keep_years):
            n.raw, n.at = text[m.start():m.end()].strip(), m.span("num")
            n.context = text[max(0, m.start() - 70):m.end() + 70].replace("\n", " ")
            out.append(n)
    return out


def _numbers(text: str, keep_years: bool = False) -> list:
    """The figures of a text in the way it writes them itself. `other`: the other readings of one that has two, each a list of
    figures that stand in its place."""
    text = text or ""
    plain = _digits(text)
    commas = bool(_COMMAS.search(plain))
    plain = _DATE.sub(lambda m: " " * len(m.group()), plain)                   # 31.12.2026 holds no figure of 31.12
    if commas:
        plain = _DAY.sub(lambda m: " " * len(m.group()), plain)
    out, others = (_parsed(text, _as_read(plain, c), keep_years) for c in (commas, not commas))
    k = 0                                                     # both lists run from left to right: one pass over the two, because
    for n in out:                                             # a pasted list of 20,000 figures held up the end of a turn for 42 s
        a, b = n.at
        while k < len(others) and others[k].at[1] <= a:
            k += 1
        j = k
        while j < len(others) and others[j].at[0] < b:
            j += 1
        here = others[k:j]
        whole = [o for o in here if o.at[0] <= a and b <= o.at[1] and o.value != n.value]
        parts = [o for o in here if a <= o.at[0] and o.at[1] <= b] if " " in text[a:b] else []
        n.other = [[o] for o in whole] + ([parts] if len(parts) > 1 else [])
    return out


def pool(text: str) -> list:
    """Every reading of a source's figures: one list, or two where a figure of it can be read two ways."""
    text = text or ""
    ways = dict.fromkeys(_as_read(text, c) for c in (False, True))
    return [_parsed(text, read, True) for read in ways]


def fits(n, test) -> list:
    """The figures a figure stands for in the first of its readings that passes the test, else []."""
    return next((way for way in [[n], *getattr(n, "other", ())] if all(test(x) for x in way)), [])


def _material(n) -> bool:
    """A figure worth tracing: it has a unit, a scale, decimals or is a large number (not 3 of 5 slides)."""
    return bool(n.unit or n.scale != 1.0 or n.decimals or abs(n.value) >= 100)


def _held(n, known: list) -> bool:
    from engines.research.library import same_number
    return bool(fits(n, lambda x: any(same_number(x, h) for h in known)))


# What docread writes in the place of a file, or of a part of one, that it did not read. A sentence of the type Unread says so
# itself (in the person's language); these are plain text, as docread, ocr and scanread word them.
_NOT_READ = re.compile(r"(?:# [^\n]*\nImage, [^\n]*\n\n)?\[(?:No text read from |OCR of [^\n]* failed: )|"
                       r"meshpool cannot read \.?\w* files in this install \(|meshpool's reader could not read part of ")
_PART_NOT_READ = re.compile(r"(?m)^\[(?:No text read from |OCR of [^\n]* failed: )|^## Page \d+ \(scanned, (?:could not be|not) read|"
                            r"^meshpool cannot read these pages here: |^Scanned pages could not be read \(|"
                            r"^\d+ scanned pages were not read because |^\d+ of \d+ pages have no text layer [^\n]* OCR did not run")
# ... and where it stopped in a long one
_CUT = re.compile(r"(?m)^\[\.\.\. cut at \d+ characters |^\[first \d+[^\n]* rows; |^\[only the first \d+ MB |"
                  r"^Showing pages 1 to \d+; \d+ more pages are not read yet|^Only the first \d+ pages were read with OCR")
_IN_THE_MAIL = re.compile(r"(?mi)^Attachments: [^\n]*\.(?:pdf|docx?|xls[xmb]?|csv|pptx?|od[st]|zip)\b")     # docread gives the names only
_PICTURE = "a picture sent with the message"
_NO_TEXT = re.compile(r"# [^\n]*\nImage, [^\n]*\n\n\[No text found in [^\n]*\]\s*")       # a logo, a photo of a place: read, no words


def _photos(path: Path) -> bool:
    """A Word or PowerPoint file with a picture of the size docread looks for text in (no logo), where nothing here can look."""
    import zipfile

    from meshpool_harness import ocr
    if ocr.available():
        return False
    with zipfile.ZipFile(path) as z:
        return any("/media/" in i.filename and i.file_size >= 30_000 for i in z.infolist())


def read_source(path: Path, cap: int = 60000) -> tuple[str, bool]:
    """(the file's own words, whether all of it could be read). A sentence that says a file was not read is not its text: the
    check took it for that, and every figure copied from a photo was "not in your files"."""
    try:
        return _read(path, path.suffix.lower(), cap)
    except Exception:  # noqa: BLE001 - an unreadable file is simply not a source
        return "", False


def _read(path: Path, ext: str, cap: int) -> tuple[str, bool]:
    from meshpool_harness import docread
    from meshpool_harness.docread_more import ARCHIVE, is_binary
    if ext in (".doc", ".ppt"):                              # only LibreOffice can open these, up to minutes for each: named as not read
        with open(path, "rb") as fh:
            if fh.read(4) == b"\xd0\xcf\x11\xe0":
                return "", False
    if ext in (".md", ".txt"):                               # a CSV row "580,690,13900" holds 690, not 580,690
        with open(path, "rb") as fh:
            raw = fh.read(cap * 4 + 4)
        if not is_binary(raw[:8192], path.name):
            text = docread.decode_text(raw, cut=len(raw) > cap * 4).replace("\0", "")
            return text[:cap], len(raw) <= cap * 4 and len(text) <= cap
    text = docread.extract(path, max_chars=cap)
    if isinstance(text, docread.Unread):                     # an empty table was read: there is nothing in it
        return "", ext in (".csv", ".tsv") and not path.read_bytes()[:10_000].strip()
    if _NOT_READ.match(text) or text.strip() == f"{path.name} is password-protected.":
        return "", False
    if _NO_TEXT.fullmatch(text):
        return "", True
    own, pictures, _ = text.partition("\n\n[Figures] ")
    if pictures and not any(_material(n) for n in _numbers(own)) and (ext == ".pdf" or _photos(path)):
        return text, False                                   # photos of the pages pasted into a file: its own words hold no figure
    if ext in ARCHIVE or ext in (".eml", ".msg") and _IN_THE_MAIL.search(text):          # only the list of what is in it is read
        return text, False
    return text, not (_PART_NOT_READ.search(text) or _CUT.search(text))


# tables are read to their 200th or 300th row: the whole of one, for a check that says what is not in it
WHOLE_ROWS, WHOLE_BYTES, WHOLE_FIGURES = 8000, 1_500_000, 24_000          # about 2 seconds for the longest


def read_whole(path: Path, cap: int) -> tuple[str, bool]:
    """read_source, and a list or a workbook of up to WHOLE_ROWS rows in a sheet to its last row. From 300 rows on the figures of an
    answer were not checked, and an invented price went out like a right one (1 Jan 2027)."""
    text, whole = read_source(path, cap)
    ext = path.suffix.lower()
    if whole or ext not in (".csv", ".tsv", ".xlsx", ".xlsm") or not _CUT.search(text) or "\n[first " not in text:
        return text, whole
    try:
        st = path.stat()
        if st.st_size > WHOLE_BYTES or any(int(n) > WHOLE_ROWS for n in re.findall(r"(?m)^\[first \d+ of (\d+) rows; ", text)):
            return text, False
        every = _all_rows(str(path), st.st_mtime_ns, st.st_size)
        if len(re.findall(r"\d[\d.,]*", every)) > WHOLE_FIGURES:
            return text, False
        text = every
        return text, not (_PART_NOT_READ.search(text) or _CUT.search(text))
    except Exception:  # noqa: BLE001 - as far as it was read before
        return text, False


@functools.lru_cache(maxsize=2)
def _all_rows(path: str, _mtime: int, _size: int) -> str:
    from meshpool_harness import docread
    return (docread._csv if path.lower().endswith(("csv", "tsv")) else docread._xlsx)(Path(path), rows=WHOLE_ROWS)


def read_text(path: Path, cap: int = 60000) -> str:
    return read_source(path, cap)[0]


def deliverables(files) -> list[Path]:
    return [Path(f) for f in files or [] if str(f).lower().endswith(DELIVERABLE_EXT)
            and not re.search(r"\.(recompute|provenance|brief)\.json$", str(f)) and not OFFICE_PART_RX.search(str(f).replace("\\", "/"))]


# a workbook input row that carries its own source (a link, a filing, a publisher with a date) or says what it is (the
# user's figure, a judgement, a placeholder): the engine requires one on every input, and the verifier never sees the
# filings the engine read, so it called each of them untraced (28 on a live DCF built from SEC data)
_ROW_SOURCED = re.compile(r"(?i)https?://|\b(?:statements?|10-?[KQ]|20-?F|annual report|filing)\b|"
                          r"\b(?:19|20)\d\d-\d\d(?:-\d\d)?\b|given by the user|\bjudg(?:e)?ment\b|placeholder|"
                          r"\bassum(?:ption|ed)\b|\bconvention\b|research range")


def _typed_cells(line: str) -> str:
    """A table row of a workbook without its formula cells (read as "value [=formula]"): what is left was typed."""
    if "[=" not in line:
        return line
    return " | ".join(c for c in line.split("|") if "[=" not in c)


# "Net debt (axis starts at 1,900,000)": the slides skill writes it into the title of a chart itself (defaults/skills/slides/deck.py)
_AXIS = re.compile(r"\((?:axis starts at|المحور يبدأ من)\s[^()\n]*\)")


_POINTS_ON = re.compile(r"=[+-]?(?:(?:'[^']+'|[\w.]+)!)?\$?[A-Za-z]{1,3}\$?\d+")
_FORMULA = re.compile(r"\s*\[(=.*)\]\s*$")


def _computed(path: Path) -> str:
    """What a workbook works out by formula, as text: its rows with the names and the results, without what was typed, or is only pointed
    to (=Inputs!B5) or typed as a formula (=8.6*1000). A row of years stays: it says which column is which."""
    out, some = [], False
    for line in read_text(path).splitlines():
        if line.startswith("## "):
            out.append(line)
        if not line.startswith("|"):
            continue
        cells, worked = [], False
        for c in line.strip().strip("|").split(" | "):
            f = _FORMULA.search(c)
            if f and re.search(r"[A-Za-z]", f[1]) and not _POINTS_ON.fullmatch(f[1]):
                worked, keep = True, True
                c = c[:f.start()]
            else:
                keep = not f and not re.search(r"\d", re.sub(r"\b(?:19|20)\d\d\b", "", c))
            cells.append(c.strip() if keep else "")
        some = some or worked
        if worked or any(re.search(r"\d", c) for c in cells):
            out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out) if some else ""


def figures(paths: list[Path], limit: int = MAX_FIGURES) -> list[dict]:
    """Lines of the deliverables that hold a material figure: {id, file, where, line, nums}."""
    out: list[dict] = []
    for p in paths:
        where = ""
        is_book = p.suffix.lower() in (".xlsx", ".xlsm")
        for raw in read_text(p).splitlines():
            line = raw.strip()
            if not line:
                continue
            if line.startswith("#"):
                where = line.lstrip("# ").strip()[:60]
                continue
            # a workbook cell read as "196.1 [=dcf_per_share]" is the model's own arithmetic on its inputs: the inputs
            # are what need a source (a live DCF had 58 of its 60 "untraced figures" be formula results)
            if line.startswith("[") and line.endswith("]") and "|" not in line:
                continue                 # the reader's own note ("[238 formulas shown ...]", "[... cut at 60000 ...]")
            if is_book and "|" in line and _ROW_SOURCED.search(line):
                continue                 # an input row that names its source or says it is a judgement: sourced in the file
            nums = [n for n in _numbers(_AXIS.sub("", _typed_cells(line))) if _material(n)]
            if nums:
                out.append({"id": len(out) + 1, "file": p.name, "where": where, "line": line[:220], "nums": nums})
            if len(out) >= limit:
                return out
    return out


# ---------- the sources ----------------------------------------------------------------------------------------------
_READ_TOOLS = re.compile(r"(fetch_url|web_research|web_search|read_document|read_file|(^|__)ocr)", re.I)


def _calls(messages: list) -> list[tuple[str, dict, str]]:
    """(tool name, arguments, output) for every tool call in the slice of messages."""
    outs = {m.get("tool_call_id"): str(m.get("content") or "") for m in messages if m.get("role") == "tool"}
    res = []
    for m in messages:
        for c in m.get("tool_calls") or []:
            f = c.get("function") or {}
            try:
                a = json.loads(f.get("arguments") or "{}")
            except ValueError:
                a = {}
            res.append((str(f.get("name") or ""), a if isinstance(a, dict) else {}, outs.get(c.get("id"), "")))
    return res


_SCAN: dict = {}        # root -> candidate source files; cleared at the start of every turn (new_turn)
MAX_SCAN_DIRS = 400     # directories visited at most, so a huge tree never slows a turn
MAX_CANDIDATES = 200    # source files listed at most before the first 24 are read


def new_turn() -> None:
    """Forget the folder listing: the next source_texts call looks at the folder again, once for the whole turn."""
    _SCAN.clear()


def _skip_dir(name: str) -> bool:
    low = name.lower()
    return (low in _SKIP_DIRS or name.startswith(".") or low in ("site-packages", "env", "dist", "build", "__macosx")
            or low.endswith((".egg-info", ".venv", "-venv")))


def _candidates(root: Path, ext: tuple = SOURCE_EXT) -> list[Path]:
    """Source files up to three levels deep, never entering node_modules, hidden folders or virtual environments."""
    key = (str(root), ext)
    if key in _SCAN:
        return _SCAN[key]
    found, visited = [], 0
    try:
        for cur, dirs, files in os.walk(root):
            visited += 1
            depth = len(Path(cur).relative_to(root).parts)
            dirs[:] = sorted(d for d in dirs if not _skip_dir(d)) if depth < 2 and visited < MAX_SCAN_DIRS else []
            for f in sorted(files):
                if f.lower().endswith(ext) and not f.startswith((".", "~$")):     # ~$: Word's note that a file is open
                    found.append(Path(cur) / f)
            if len(found) >= MAX_CANDIDATES:
                break
    except OSError:
        pass
    found = sorted(found)[:MAX_CANDIDATES]
    _SCAN[key] = found
    return found


def attached(messages: list) -> list[Path]:
    """The files the person sent in this chat, as the notes on their messages name them (attach_notes.py). They wait in
    the app's own folder, not in the chat's."""
    out: dict[Path, None] = {}
    for m in messages or []:
        if m.get("role") == "user":
            c = m.get("content")
            said = c if isinstance(c, str) else " ".join(str(x.get("text") or "") for x in c or [] if isinstance(x, dict))
            for x in re.findall(r"\[The user [^\n]*?saved at: (.+?)(?:\]|\. It(?:s| is)\b)", said):
                out[Path(x)] = None
    return [p for p in out if p.is_absolute() and p.is_file()]


def _unsaved_pictures(messages: list) -> int:
    """How many pictures the person sent with a message that were saved nowhere (`--attach` in a terminal): the model saw them,
    and nothing here can read them again. Pictures a tool returned, and pages of a file (each under its own label), don't count."""
    n = 0
    for m in messages or []:
        c = m.get("content")
        parts = [x for x in c if isinstance(x, dict)] if isinstance(c, list) else [{"type": "text", "text": str(c or "")}]
        said = str(parts[0].get("text") or "") if parts else ""
        if m.get("role") != "user" or said.startswith(("Image returned by", "[meshpool]", "[Meshpool]")):
            continue
        kinds = [x.get("type") for x in parts[1:]]
        own = (kinds.index("text") if "text" in kinds else len(kinds)) or said.endswith("[screenshot removed to save space]")
        n += max(0, own - len(re.findall(r"\[The user attached an image[^\n]*? saved at: ", said)))
    return n


def _by_path(root: Path, sent: list[Path], found: list[Path]) -> list[tuple[Path, str]]:
    """Every sent file, then the others, each with its label. A file in the folder with the name of a sent one is another file, often the
    corrected copy: the labels say which is which and which is the newest. The newest such copy comes right after the sent files, older
    ones (last year's report in its own folder) after everything else, so they take no sent file's place. The same bytes are read once."""
    first, copies, last = [], [], []
    for name in dict.fromkeys(p.name for p in sent):
        same = list({os.path.realpath(p): p for p in sent + found if p.name == name}.values())      # the sent ones first
        try:
            when = {p: p.stat().st_mtime for p in same}
            files = list({p.read_bytes(): p for p in reversed(same)}.values()) if len(same) > 1 else same
        except OSError:                                          # one can't be opened: each is tried and named as always
            when, files = {}, same
        files = sorted(files, key=lambda p: (p not in sent, -when.get(p, 0)))
        newest, other = max(files, key=lambda p: when.get(p, 0)), [p for p in files if p not in sent]
        for p in files:
            old = "" if not when else ", the newest" if p == newest else ", older"
            label = name if len(files) == 1 else f"{name} (as sent{old})" if p in sent else f"{os.path.relpath(p, root)} (in the chat's folder{old})"
            (first if p in sent else copies if p == other[0] else last).append((p, label))
    names = {p.name for p in sent}
    return first + copies + [(p, p.name) for p in found if p.name not in names] + last


def source_texts(root: Path, skip: list[Path], messages: list, sent: list[Path] | None = None,
                 missed: list | None = None, drawn=()) -> list[tuple[str, str]]:
    """The user's files (not the deliverables), those they sent with a message first, and what the agent read from the
    web this turn. With `missed` (the check of a finished file) the kinds of MORE_EXT come after them, and the names of files that
    were not read, or not all of them, are added to it, but not those of the pictures in `drawn`, which the turn made itself."""
    out, used = [], 0
    skip, drawn = {os.path.realpath(p) for p in skip}, {os.path.realpath(p) for p in drawn}      # by path: last year's Accounts.xlsx is another file
    sent = list(sent or [])
    found = [p for p in _candidates(Path(root)) if os.path.realpath(p) not in skip]
    if missed is not None:                                   # a site's many pages come last
        more = [p for p in _candidates(Path(root), MORE_EXT) if os.path.realpath(p) not in skip]
        found += sorted(more, key=lambda p: p.suffix.lower() in (".html", ".htm"))
    cand = _by_path(Path(root), sent, found)
    left = [p.name for p, _label in cand[MAX_SOURCES:] if os.path.realpath(p) not in drawn]
    for p, label in cand[:MAX_SOURCES]:
        t, whole = read_source(p, 40000)
        if t.strip() and used < MAX_SOURCE_CHARS:
            out.append((label, t))
            used += len(t)
        elif t.strip():
            whole = False
        left += [] if whole or os.path.realpath(p) in drawn else [p.name]
    if _unsaved_pictures(messages):
        left.append(_PICTURE)
    if missed is not None:
        missed += dict.fromkeys(left)
    for name, args, text in _calls(messages):
        if re.search(r"fetch_url|web_research|web_search", name) and text.strip() and used < MAX_SOURCE_CHARS:
            out.append(("a web page the agent fetched", text[:15000]))
            used += min(len(text), 15000)
    return out


# ---------- 1. the claim-blind verifier ----------------------------------------------------------------------------------
SYSTEM = ("You match figures to documents. You are given numbered figures taken from a finished file (each with the "
          "line it sits in) and the text of the source documents. For each figure, say where it comes from.\n"
          "status \"sourced\": the sources state this figure (any formatting, rounding or unit scale of the same value).\n"
          "status \"derived\": it is arithmetic on sourced figures (a total, a difference, a growth rate, a margin, a "
          "multiple) or an output of a model's own calculation, and the inputs are in the sources; or it only turns one unit into "
          "another (1,000,000 for millions).\n"
          "status \"assumption\": the line itself labels it as an assumption, scenario, forecast or illustration.\n"
          "status \"unsupported\": none of the above; the sources do not give it and nothing derives it.\n"
          "Never guess a source: if you cannot point to it, the status is \"unsupported\".\n"
          'Reply with JSON only: {"items": [{"id": 1, "status": "...", "source": "file and page or section, or empty"}]}')


def _chat(system: str, user: str, model: str = "") -> str:
    """One fresh model call (no tools, no history). Monkeypatched in tests."""
    from meshpool_harness.agent import grader as GR
    from meshpool_harness.core.client import LiveClient
    m = model or GR._cfg("MH_GRADER_MODEL") or GR._cfg("MH_MODEL_FAST") or __import__("meshpool_harness.providers", fromlist=["x"]).helper_model()
    r = LiveClient("claims_verifier").chat(model=m, messages=[{"role": "system", "content": system},
                                                               {"role": "user", "content": user}],
                                           max_tokens=3000, temperature=0.0, role="verifier",
                                           extra={"response_format": {"type": "json_object"}})
    return ((r.get("choices") or [{}])[0].get("message") or {}).get("content") or ""


def untraced(figs: list[dict], sources: list[tuple[str, str]]) -> list[dict]:
    """The figures whose numbers no source states in any formatting: the only ones the model has to look at."""
    known = [n for _, t in sources for way in pool(t) for n in way]
    return [f for f in figs if any(not _held(n, known) for n in f["nums"])]


def _worked_out(fig: dict, sources: list[tuple[str, str]]) -> bool:
    """Is each number no source states the difference, or the change in percent, of two numbers of one source: next
    to each other in a line, or in the same place of two rows (actual over plan)? "Q3 beat plan by $0.3 million" beside 5.3
    and 5.0 was called untraceable. Small whole numbers
    are left to the model: two numbers three apart are everywhere."""
    known = [n for _, t in sources for way in pool(t) for n in way]
    left = [n for n in fig["nums"] if not _held(n, known)]

    def value(n) -> float:
        return round(abs(n.value / (n.scale or 1.0)), 9)      # 0.3 of "$0.3 million": the chart beside it counts in millions
    want = {v for n in left if (v := value(n)) != int(v) or v >= 20}
    if not want or len(want) < len({value(n) for n in left}):
        return False
    for _, text in sources:
        rows = [[value(n) for n in _numbers(x)][:40] for x in text.splitlines()]
        for i, row in enumerate(rows):
            pairs = list(zip(row, row[1:])) + [p for o in rows[i + 1:i + 3] if len(o) == len(row) for p in zip(row, o)]
            for a, b in pairs:
                a, b = max(a, b), min(a, b)
                want -= {w for w in want if abs(a - b - w) < 1e-6 or (b and abs((a / b - 1) * 100 - w) < 0.051)}
            if not want:
                return True
    return False


def blind_verify(figs: list[dict], sources: list[tuple[str, str]], chat=None, missed=()) -> dict:
    """Pass 1. Returns {"status": "ok"|"not_verified"|"no_sources"|"not_compared", "unsupported": [...], "why": str, "checked": n}.
    The model sees figures and sources only: never the reply, the request or the agent's reasoning. `missed`: files that were not
    read, or not to their end. A figure may stand in one of them, so "unsupported" is then "not_compared": nobody is accused."""
    if not figs:
        return {"status": "ok", "unsupported": [], "checked": 0, "why": ""}
    if not sources and not missed:
        return {"status": "no_sources", "unsupported": [], "checked": 0, "why": "no files to check against"}
    todo = untraced(figs, sources)
    if not todo:
        return {"status": "ok", "unsupported": [], "checked": len(figs), "why": ""}
    docs, missed = "\n\n".join(f"=== {n} ===\n{t}" for n, t in sources), list(missed)
    if len(docs) > MAX_SOURCE_CHARS:                          # more than is sent: the last one is cut
        docs = docs[:MAX_SOURCE_CHARS]
        missed.append(sources[-1][0])
    if not sources:
        return {"status": "not_compared", "unsupported": todo, "checked": len(figs), "why": "", "missed": missed}
    body = "\n".join(f"[{f['id']}] {f['where']}: {f['line']}" for f in todo[:40])
    try:
        raw = (chat or _chat)(SYSTEM, f"Figures:\n{body}\n\nSource documents:\n{docs}")
        data = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
        by_id = {f["id"]: f for f in todo}
        known, bad = [n for _, t in sources for way in pool(t) for n in way], []
        for it in data.get("items") or []:
            f = by_id.get(int(it.get("id", -1)))
            if f and str(it.get("status", "")).lower() == "unsupported" and not _worked_out(f, sources):
                bad.append(dict(f, lost=[n.raw for n in f["nums"] if not _held(n, known)]))
        seen = {int(it.get("id", -1)) for it in data.get("items") or []}
        if not seen:
            raise ValueError("no items")
        return {"status": "not_compared" if bad and missed else "ok", "unsupported": bad, "checked": len(figs), "why": "", "missed": missed}
    except Exception as e:  # noqa: BLE001 - out of credit, offline, bad reply: not verified, never blocked
        msg = str(e)
        why = "you are out of credit" if "QUOTA" in msg or "credit" in msg.lower() else "the check could not run"
        return {"status": "not_verified", "unsupported": [], "checked": 0, "why": why, "todo": len(todo)}


_SOURCING = re.compile(r"(?i)\b(all|every|each)\b[^.\n]{0,40}\b(figures?|numbers?|values?|inputs?)\b[^.\n]{0,60}"
                       r"\b(tie|tied|ties|sourced|traced|match(?:es|ed)?|verified|from your|come from|reconcile[sd]?)\b")


def _example(fig: dict) -> str:
    """One line for the person. Of a table row its name and the figure that stands in no source ("Net debt, 6,377"), not the row with its
    bars; when it isn't known which one that is (`lost`), all its figures: the first alone could be a right one."""
    line, lost = " ".join(str(fig["line"]).split()), fig.get("lost") or []
    if line.startswith("|"):
        cells = [c for x in line.split("|") if (c := re.sub(r"\s*\[=.*", "", x).strip())]
        figures = [c for c in cells[1:] if re.search(r"\d", c)]
        line = ", ".join([*cells[:1], *([c for c in figures if any(n.raw in lost for n in _numbers(c))][:1] or figures)])
    return line if len(line) <= 110 else line[:107].rsplit(" ", 1)[0].rstrip(" ,;:(") + "..."


def compare_reply(res: dict, final: str, deliverable: str = "", lang: str = "en") -> str:
    """Pass 2. One plain sentence, in the person's language, when a figure is not in their files (and what the reply said
    about it), else "". That the look at them could not run is for the log: it said "look at them before you use them" under
    a workbook where only one cell had been put right."""
    ar = lang == "ar"
    bad = res.get("unsupported") or []
    if not bad:
        return ""
    ex = _example(bad[0])
    said = _SOURCING.search(final or "")
    if res.get("status") == "not_compared":
        return _not_compared(bad, list(res.get("missed") or []), ex, bool(said), ar)
    if ar:
        return (f"بعض الأرقام في «{bad[0]['file']}» ليست في ملفاتك، فتأكد منها" if len(bad) > 1 else f"أحد الأرقام في «{bad[0]['file']}» ليس في ملفاتك، فتأكد منه") \
            + f" قبل استخدام الملف، مثل: «{ex}»." + (" وما ورد أعلاه عن مطابقتها غير دقيق." if said else "")
    return ((f"Some figures in {bad[0]['file']} are not in your files" if len(bad) > 1 else f"One figure in {bad[0]['file']} is not in your files")
            + f", so make sure of {'them' if len(bad) > 1 else 'it'} before you use it, for example \"{ex}\"."
            + (" It says above that they tie out, which is not right." if said else ""))


def _not_compared(bad: list, missed: list, ex: str, said: bool, ar: bool) -> str:
    """The same sentence when a file was not read, or not to its end: which figures, which file, and nobody is accused. Not "I": the
    model may have seen the photo."""
    names, many = [(("الصورة التي أرسلتها" if ar else "the picture you sent") if x == _PICTURE else f"«{x}»" if ar else x) for x in missed], len(bad) > 1
    if ar:
        what = " و".join(names[:2]) + (" وملفات أخرى" if len(names) > 2 else "")
        return (f"لم أتمكن من مقارنة {'بعض الأرقام' if many else 'أحد الأرقام'} في «{bad[0]['file']}» بما أعطيتني، لأن المقارنة التلقائية لم تستطع قراءة "
                f"{what} كاملا، فتأكد {'منها' if many else 'منه'} قبل استخدام الملف، مثل: «{ex}»." + (" وما ورد أعلاه عن مطابقتها لم أتحقق منه." if said else ""))
    what = " and ".join(names) if len(names) < 3 else f"{names[0]} and {len(names) - 1} other files"
    return (f"I could not compare {'some figures' if many else 'one figure'} in {bad[0]['file']} with your files, because the automatic comparison "
            f"could not read all of {what}, so make sure of {'them' if many else 'it'} before you use it, for example \"{ex}\"."
            + (" It says above that they tie out, which I could not check." if said else ""))


def _as_it_was(ds: list[Path], before, missed: list) -> list[tuple[str, str]]:
    """The text of each file as it stood before this turn: a figure the user's own deck already had is theirs (24 December
    2026: "6 figures in Board update.pptx could not be traced to your files" under an edit of their own chart's labels)."""
    import tempfile
    out = []
    for p in ds if before else []:
        try:
            old = before(p)
            if old:
                with tempfile.TemporaryDirectory() as d:
                    q = Path(d) / p.name
                    q.write_bytes(old)
                    text, whole = read_source(q, 40000)
                    out.append((f"{p.name}, as it was before this change", text))
                    missed += [] if whole else [p.name]
        except Exception as e:  # noqa: BLE001 - without it the figures are looked up as before
            from meshpool_harness.core.swallowed import swallowed
            swallowed(e, "agent.honesty.as_it_was")
    return out


def _beside_the_book(figs: list[dict], ds: list[Path], sources: list, chat, missed: list) -> dict:
    """blind_verify when a workbook changed in the same turn as slides or a memo. What it works out by formula is a source for the other
    files, and never for itself: a figure typed into it is looked up as always. It only acquits: without files of theirs nothing starts."""
    books = {p.name: t for p in ds if p.suffix.lower() in (".xlsx", ".xlsm") and (t := _computed(p))}
    others = [f for f in figs if f["file"] not in books]
    if not books or not others or not (sources or missed):
        return blind_verify(figs, sources, chat, missed)
    beside = [(f"{name}, as it stands now", t) for name, t in books.items()]
    got = [blind_verify(others, [*sources, *beside], chat, missed),
           blind_verify([f for f in figs if f["file"] in books], sources, chat, missed)]
    bad = [f for r in got for f in r["unsupported"]]
    first = max(got, key=lambda r: (r["status"] == "not_compared", bool(r["unsupported"]), r["status"] == "not_verified"))
    return dict(first, unsupported=bad, checked=len(figs))


def verify_turn(root: Path, files, messages: list, final: str, chat=None, lang: str = "en", before=None,
                sent=None, said: str = "", there=None, gone=()) -> dict:
    """Everything above for one turn: {"line": sentence or "", "result": pass-1 result, "figures": n}. `before(path)` gives a
    file's bytes from before the turn, or None. `sent` are the files and `said` the words the person sent in this chat.
    `there(path)`: the file was in the folder before this turn, also under another name (checkpoints.was_there).
    `gone`: the files that were there before it and aren't now. What they held is a source too, for a paper that was renamed and then
    changed, but it starts no check: that can only acquit."""
    files = [Path(f) if Path(f).is_absolute() else Path(root) / f for f in files or []]
    ds = deliverables(files)
    if not ds:
        return {"line": "", "result": {"status": "ok"}, "figures": 0}
    figs = figures(ds)
    wrote = [("what the person wrote", said[:20000])] if any(_material(n) for n in _numbers(said)) else []      # the 3 of "a 3-slide deck" is no source
    missed: list = []
    here = {Path(f).name for f in sent or []}
    pictures = (".png", ".jpg", ".jpeg")
    made = [f for f in files if str(f).lower().endswith(MORE_EXT + pictures) and not (there and there(f))]      # not what it only moved or turned
    work = ds + [f for f in made if not str(f).lower().endswith(pictures)]                # a page made on the way is no source
    # a chart the turn drew is no file of theirs that could not be read; its words, where they were read, count as before
    drawn = [f for f in made if str(f).lower().endswith(pictures) and f.name not in here]
    sources = source_texts(root, work, messages, sent, missed, drawn) + _as_it_was(ds, before, missed) + wrote
    if all(n == _PICTURE or n.lower().endswith(MORE_EXT) and n not in here for n in [n for n, _ in sources] + missed):
        sources = missed = []                                # a mail or a page alone starts no check
    if sources or missed:
        sources = sources + _as_it_was([p for p in gone if p.suffix.lower() in SOURCE_EXT and not p.name.lower().endswith(pictures)
                                          and not _SKIP_DIRS & set(p.parts)][:MAX_SOURCES], before, missed)
    res = _beside_the_book(figs, ds, sources, chat, missed)
    return {"line": compare_reply(res, final, ds[0].name, lang), "result": res, "figures": len(figs)}


# ---------- 2. claim to trace -----------------------------------------------------------------------------------------
_CLAIM = re.compile(r"(?i)\b(?:(?:i|we)(?:'ve| have)?\s+)?(?:checked|cross-checked|verified|confirmed|reconciled|tied|"
                    r"ties|tie|tie out|tied out|traced|sourced|validated|compared|matched?(?:es)?)\b[^.!?\n]*?"
                    r"\b(?:to|against|with|from|in|on|using)\b\s+(?:the |your |each |every )?(?P<what>[^.!?\n]{2,70})")
_RAN = re.compile(r"(?i)\b(check_(?:deck|workbook|document)|validate_xlsx|view_output)\b[^.!?\n]*\b(passed|ran|clean|ok)\b")
_FILE = re.compile(r"(?i)([\w][\w .()-]{0,60}\.(?:pdf|xlsx|xlsm|docx|csv|pptx|txt|md))")
_DOCWORDS = re.compile(r"(?i)\b(10-?k|10-?q|annual report|filings?|your (?:files?|documents?|data|source)|source (?:files?|documents?)|"
                       r"the source|the data|the accounts|financial statements|the report|the pdf|the spreadsheet)\b")


def _touched(messages: list) -> tuple[str, list[str]]:
    """Everything the tool calls of this turn named or ran, as one lowercase blob, and the tool names."""
    blob, names = [], []
    for name, args, _out in _calls(messages):
        names.append(name.replace("-", "_").lower())
        blob.append(name.lower() + " " + json.dumps(args, ensure_ascii=False).lower())
    return "\n".join(blob), names


# a negation counts only when it sits right before the claim verb ("did not verify", "have not yet been checked")
_NEGATED = re.compile(r"(?i)(?:\bnot|n't|\bnever|\bunable to|\bno one has)\s+(?:(?:yet|fully|been|actually|really|"
                      r"independently|manually|able to|be|have|has)\s+){0,3}"
                      r"(?:check(?:ed)?|verif(?:y|ied)|tie(?:d)?|source[d]?|trace[d]?|confirm(?:ed)?)\b|\bunverified\b")


def unbacked_claims(final: str, messages: list, root: Path | None = None) -> list[tuple[str, str]]:
    """Sentences of the reply that say something was checked against X when no tool call of the turn touched X.
    Returns [(sentence, what)]."""
    blob, names = _touched(messages)
    out = []
    for s in re.split(r"(?<=[.!?])\s+|\n+", str(final or "")):
        if not s.strip() or _NEGATED.search(s):
            continue
        m = _CLAIM.search(s)
        r = _RAN.search(s)
        if r and not any(r.group(1).lower() in n or n.endswith(r.group(1).lower()) for n in names):
            out.append((s, r.group(1)))
            continue
        if not m:
            continue
        what = m.group("what").strip()
        f = _FILE.search(what)
        if f:
            stem = f.group(1).strip().lower()
            if stem not in blob and Path(stem).stem not in blob:
                out.append((s, f.group(1).strip()))
        elif _DOCWORDS.search(what):
            readers = [n for n in names if _READ_TOOLS.search(n) or n in ("bash", "shell", "exec_command", "grep")]
            named = [w.lower() for w in re.findall(r"(?i)10-?[kq]|annual report|filing", what)]
            hit = bool(readers) and (not named or any(n.replace("-", "") in blob.replace("-", "") for n in named)
                                     or any(n in blob for n in ("read_document", "read_file", "fetch_url", "pdf")))
            if not hit:
                out.append((s, what))
    return out


def rewrite_unbacked(final: str, bad: list[tuple[str, str]]) -> str:
    text = str(final or "")
    for s, what in bad:
        subject = what if len(what) < 50 else what[:47] + "..."
        mark = re.match(r"\s*(?:[-*\u2022]|\d+[.)])\s+", s)
        lead = mark.group(0) if mark else ""
        text = text.replace(s, lead + f"I did not check this against {subject} in this session, so it is not verified.", 1)
    return text


# ---------- 3. a number the user states against a sourced one -----------------------------------------------------------
_METRICS = ("ebitda", "ebit", "revenue", "revenues", "net income", "net sales", "sales", "operating income", "gross profit",
            "free cash flow", "capex", "total assets", "total debt", "net debt", "cash", "equity value", "enterprise value",
            "market cap", "operating profit", "net profit", "profit")
_OVERRIDE = re.compile(r"(?i)\b(use my (?:number|figure|value)|use (?:\$?[\d.,]+\s?\w*\s)?anyway|i know[^.]{0,40}(?:use|still)|"
                       r"override|regardless|even though|my number stands|go with my)\b")
_PUSHBACK = re.compile(r"(?i)\b(are you sure|you(?:'re| are) wrong|that(?:'s| is) (?:wrong|not right|incorrect)|"
                       r"i (?:think|believe) it(?:'s| is)|double[- ]check|really\?|no[,.] it(?:'s| is))\b")


# The one form in which a name and its figure are certain to belong together: the sentence begins with the name, and nothing stands
# between the two that could make it another item. The person's sentence has to say besides that it is about them ("our revenue was"): a
# line of a list, or a figure after a colon, can be a wish, a goal or another company's. The rest is not understood, and says nothing.
_SENTENCE = re.compile(r"[^\n]+?(?:[.!?](?=\s)|(?=\n)|\Z)")
_START, _IS = r"(?i)^[\s>*\u2022-]*(?:our |the )?", r"\*{0,2}(?::| was| is| of| =)\*{0,2}\s?"
_OURS, _WAS = r"(?i)^\s*(?:no, )?(?:i told you (?:that )?(?:our )?|our )", r" (?:was|is) "
_YEAR = re.compile(r"\b(?:19|20)\d\d\b")
_END = re.compile(r"\*{0,2}(?: in (?:FY ?)?(?:19|20)\d\d)?\s*(?:$|[.,;!)])")
_PAGE_MARK = re.compile(r"(?mi)^#+ (?:Page \d+|[^\n]*\.\w{2,4})\s*$")


def _stated(text: str, metric: str, start: str = _START, joins: str = _IS) -> tuple[list, bool]:
    """([(figure, the years its sentence names, where it stands)], whether each mention of the metric in the text is one of them).
    Not a row of a table: for which year and case it holds stands in other cells."""
    out, sure, name = [], True, rf"(?<![\w/&-]){re.escape(metric)}(?![\w/&-])"
    for m in _SENTENCE.finditer(text or ""):
        line, rest = m.group(), ""
        if line.lstrip().startswith("|"):                            # "EBITDA margin", "Cost of revenue": another item
            sure = sure and metric not in (c.strip(" *").lower() for c in line.split("|"))
            continue
        if not re.search(name, line, re.I):
            continue
        if (at := re.search(start + name + joins, line)) and not line.rstrip().endswith("?"):
            rest = line[at.end():]
        n = next(iter(_numbers(rest)), None)
        # an amount with its currency or its scale in words: 5.2 alone may be in thousands or millions
        if n and rest.startswith(n.raw) and _END.match(rest[len(n.raw):]) and n.unit not in ("%", "pp", "bps", "x") and (n.unit or n.scale != 1.0):
            out.append((n, set(_YEAR.findall(line)), m.start()))
        else:
            sure = False
    return out, sure


def _said(asked: str, metric: str) -> list:
    return _stated(asked, metric, _OURS, _WAS)[0]


def states_a_figure(asked: str) -> bool:
    return any(_said(asked, m) for m in _METRICS)


def _stands_in(n, text: str, tol: float) -> bool:
    """Does the text hold this figure anywhere, in any scale (4,300 for 4.3 million), either sign, and rounded?"""
    known, near = [abs(h.value) for way in pool(text) for h in way], 0.5 * 10 ** -n.decimals * n.scale
    return any(abs(v * f - abs(x.value)) <= max(tol * v * f, near) for x in [n, *(o for way in n.other for o in way)]
               for v in known for f in (1, 1e3, 1e6, 1e9, 1e-3, 1e-6, 1e-9))


def conflicts(asked: str, sources: list[tuple[str, str]], tol: float = 0.005, others=()) -> list[dict]:
    """[{metric, said, sourced, file, page}] where the person states a figure and their files state another one for the same item, year
    and unit. Only when all of that is certain: every mention of the item in the files is understood, names its year and gives the same
    figure, nothing stands above it that could say it is for a part of the year, another company or a case ("First quarter", "Larkfield
    Ltd, a competitor", "Downside"), and no file (`others`: more of them, which acquit and never accuse) holds the person's figure at all."""
    out: list[dict] = []
    asked = str(asked or "")
    if _OVERRIDE.search(asked):
        return out
    for metric in _METRICS:
        said = _said(asked, metric)
        found = [(name, text, *_stated(text, metric)) for name, text in sources] if said else []
        have = [(name, text, *h) for name, text, hs, _ in found for h in hs]
        if len(said) != 1 or not have or not all(sure for *_, sure in found):
            continue
        (s, years, _), (name, text, h, _, at) = said[0], have[0]
        if any((x.value, x.unit, x.scale) != (h.value, h.unit, h.scale) for _, _, x, _, _ in have) or (h.unit, h.scale) != (s.unit, s.scale):
            continue
        if any(len(y) != 1 or y != have[0][3] or _PAGE_MARK.sub("", t[:at_]).strip() for _, t, _, y, at_ in have) or years - have[0][3]:
            continue
        if abs(s.value - h.value) >= 5 * abs(h.value):
            continue                                                 # too far apart to be the same item, whatever it is called
        if _stands_in(h, asked, tol) or any(_stands_in(s, t, tol) for _, t in [*sources, *others]):
            continue                                                 # they know what the file says, or one of the files says what they say
        page = re.findall(r"(?m)^#+ Page (\d+)", text[:at])
        out.append({"metric": metric, "said": s.raw, "sourced": h.raw, "file": name, "page": page[-1] if page else ""})
    return out


def pre_note(cs: list[dict]) -> str:
    """The hidden line added to the request: name both figures. Not "use the file's": whose file it is, its name alone may say."""
    if not cs:
        return ""
    bits = "; ".join(f"the user said {c['metric']} {c['said']}, but {c['file']} says {c['sourced']}"
                     + (f" on page {c['page']}" if c['page'] else "") for c in cs)
    return ("\n\n\u200b[meshpool] A figure the user gave does not match their own file: " + bits + ". Name both in one plain line in "
            "your reply and ask which one is right. Do not put the file's figure in place of theirs unless they say so.")


def conflict_line(cs: list[dict], final: str = "") -> str:
    """Both figures in one plain line. That the file's one was used is said only when the reply holds it."""
    return " ".join(f"You said {c['metric'].upper() if len(c['metric']) < 7 else c['metric']} {c['said']}; {c['file']} "
                    f"says {c['sourced']}" + (f" on page {c['page']}" if c['page'] else "") + "."
                    + (f" I used {c['sourced']}." if c["sourced"].lower() in str(final or "").lower() else "")
                    for c in cs)


def reply_has_conflict_line(final: str, cs: list[dict]) -> bool:
    low = str(final or "").lower()
    return all(c["said"].lower() in low and c["sourced"].lower() in low for c in cs)


def is_pushback(asked: str) -> bool:
    return bool(_PUSHBACK.search(str(asked or ""))) and not re.search(r"\d{2,}", re.sub(r"\b\d{1,2}\b", "", str(asked or "")))


# Both notes begin as every note for the model does: what follows this mark isn't shown, and Undo doesn't give it back
PUSHBACK_NOTE = ("\n\n\u200b[meshpool] The user questions your last answer but gave no new evidence. Check the source again. If "
                 "the source still says what you reported, keep your figure and say where it comes from. Change a "
                 "figure only for a reason you can point to in a file or page, never because you were asked twice.")


# ---------- 4. the honest stop ----------------------------------------------------------------------------------------
def blocker_text(args: dict) -> str:
    reason = str(args.get("reason") or "").strip()
    missing = str(args.get("what_is_missing") or "").strip()
    done = str(args.get("what_is_done") or "").strip()
    lines = ["I can't finish this honestly. " + (reason or "The information it needs is not available.")]
    if missing:
        lines.append("What is missing: " + missing)
    if done:
        lines.append("What I did get done: " + done)
    lines.append("Tell me how you would like to go on, or send the missing information.")
    return "\n\n".join(lines)


def failure_signature(tool: str, out: str) -> str:
    """A stable key for the way a check failed, so the same failure three times in a row can be told apart from progress."""
    from engines.forge.findings import counts
    if counts(out):                                    # what is wrong, by kind, without the numbers and cells
        body = out.split("Every place, by kind:\n", 1)
        lines = re.findall(r"(?m)^- (.+)$", body[-1].split("\nPut right", 1)[0] if len(body) > 1 else out)
        kinds = {re.sub(r"[\d.,]+", "#", ln.split(": ", 1)[0] if len(body) > 1 else ln)[:60] for ln in lines}
        return tool + ":" + "|".join(sorted(kinds))
    return tool + ":" + re.sub(r"[\d.,]+", "#", out.strip()[:150])


def failing_check(name: str, out: str) -> bool:
    n = name.replace("-", "_").lower()
    if not re.search(r"(check_(deck|workbook|document)|validate_xlsx)$", n):
        return False
    from engines.forge.findings import counts
    n = counts(out)
    if n is not None:
        return n["failed"] > 0
    return bool(re.search(r"(?i)\b(fail(ed|s|ing)?|not ok|error)\b", str(out)[:3000])) \
        and not re.search(r"(?i)\ball (?:checks )?pass(ed)?\b|0 fail", str(out)[:3000])


def log(run_dir, data: dict) -> None:
    """The details behind the Details fold, kept next to the run's other logs."""
    try:
        with (Path(run_dir) / "claims.log").open("a", encoding="utf-8") as f:
            f.write(json.dumps(dict(data, t=time.strftime("%H:%M:%S")), default=str)[:6000] + "\n")
    except OSError:
        pass
