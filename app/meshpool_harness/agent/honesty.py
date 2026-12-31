"""Claims and honesty checks for finished deliverables (decks, workbooks, documents).

Four small, structural safeguards. None of them is a prompt that asks the agent to behave.

1. blind_verify: a fresh model call that never sees the agent's reply or reasoning. It gets the figures taken from the
   finished file and the user's source texts, and says where each figure comes from. The reply is compared with that
   afterwards (compare_reply). It runs whenever a turn produced a deliverable, whether or not a check tool passed.
   No money or no network: the result is "not verified", the turn is never blocked.
2. unbacked_claims / rewrite_unbacked: a sentence that says something was checked, tied or sourced from X needs a tool
   call this turn that touched X. Otherwise the sentence is rewritten to say it was not verified.
3. conflicts / conflict_line: a number the user states that differs from the figure in their own files by more than
   0.5 percent. The sourced figure is used and the reply names both in one plain line.
4. blocker_text: the plain closing message of report_blocker ("Can't finish this honestly").
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from meshpool_harness.agent import long_tables as TABLES, turn_trace as TRACE
from meshpool_harness.agent.turn_trace import calls_of as _calls
from meshpool_harness.core.deliver import OFFICE_PART_RX

DELIVERABLE_EXT = (".pptx", ".xlsx", ".xlsm", ".docx")
# Their own tables and documents: only a figure in one of these is held against a figure the person states (conflicts). A page, a mail
# or anything else may be about somebody else, or be what they want changed: it can only show where a figure comes from.
OWN_EXT = (".pdf", ".docx", ".docm", ".doc", ".odt", ".rtf", ".pages", ".xlsx", ".xlsm", ".xltx", ".xls", ".xlsb", ".ods", ".numbers",
           ".csv", ".tsv", ".txt", ".md", ".pptx", ".ppt", ".odp", ".png", ".jpg", ".jpeg", ".webp", ".heic", ".tif", ".tiff")
_SKIP_DIRS = {".git", ".meshpool", ".run", "node_modules", "__pycache__", ".venv", "venv"}
MAX_FIGURES = 60
MAX_SOURCES = 24                # files read for one check
MAX_SOURCE_CHARS = 90000


# ---------- the numbers --------------------------------------------------------------------------------------------
def _numbers(text: str, keep_years: bool = False):
    from engines.research.library import parse_numbers
    return parse_numbers(text or "", keep_years=keep_years)


def _material(n) -> bool:
    """A figure worth tracing: it has a unit, a scale, decimals or is a large number (not 3 of 5 slides)."""
    return bool(n.unit or n.scale != 1.0 or n.decimals or abs(n.value) >= 100)


def _held(n, pool: list) -> bool:
    from engines.research.library import same_number
    return any(same_number(n, h) for h in pool)


# What docread writes in the place of a file, or of a part of one, that it did not read. A sentence of the type Unread says so
# itself (in the person's language); these are plain text, as docread, ocr and scanread word them.
_NOT_READ = re.compile(r"(?:# [^\n]*\nImage, [^\n]*\n\n)?\[(?:No text read from |OCR of [^\n]* failed: )|"
                       r"meshpool cannot read \.?\w* files in this install \(|meshpool's reader could not read part of ")
_PART_NOT_READ = re.compile(r"(?m)^\[(?:No text read from |OCR of [^\n]* failed: )|^## Page \d+ \(scanned, (?:could not be|not) read|"
                            r"^meshpool cannot read these pages here: |^Scanned pages could not be read \(|"
                            r"^\d+ scanned pages were not read because |^\d+ of \d+ pages have no text layer [^\n]* OCR did not run")
# ... and where it stopped in a long one
_CUT = re.compile(r"(?m)^\[\.\.\. cut at \d+ characters |^\[first \d+[^\n]* rows; |^\[only the first \d+ MB |"
                  r"^Showing pages 1 to \d+; \d+ more pages are not read yet|^Only the first \d+ pages were read with OCR|"
                  r"^Rows [\d,]+ to [\d,]+ of [\d,]+ are shown\.|^\[\d+ more tables are not shown|^\[The newest changes are still in ")
_IN_THE_MAIL = re.compile(r"(?mi)^Attachments: [^\n]*\.(?:pdf|docx?|xls[xmb]?|csv|pptx?|od[st]|zip)\b")     # docread gives the names only
_NO_TEXT = re.compile(r"# [^\n]*\nImage, [^\n]*\n\n\[No text found in [^\n]*\]\s*")       # a logo, a photo of a place: read, no words


def _photos(path: Path) -> bool:
    """A Word or PowerPoint file with a picture of the size docread looks for text in (no logo), where nothing here can look."""
    import zipfile

    from meshpool_harness import ocr
    if ocr.available():
        return False
    with zipfile.ZipFile(path) as z:
        return any("/media/" in i.filename and i.file_size >= 30_000 for i in z.infolist())


_BRACKET = re.compile(r"[\[\]]")
_WHERE = re.compile(r'"(?:coordinates|bbox|arcs)"\s*:\s*(?=\[)')
_PLACE = re.compile(r"\[\s*-?\d+(?:\.\d+)?(?:[eE]-?\d+)?(?:\s*,\s*-?\d+(?:\.\d+)?(?:[eE]-?\d+)?){1,2}\s*\]")


def _without_places(text: str, a_map: bool) -> str:
    """A JSON text without the lists that say where a place lies: those are nobody's figures, a list of two sales beside them is."""
    out, at = [], 0
    for m in _WHERE.finditer(text):
        if m.end() < at:
            continue
        depth, end = 0, len(text)
        for b in _BRACKET.finditer(text, m.end()):
            depth += 1 if b.group() == "[" else -1
            if not depth:
                end = b.end()
                break
        out += [text[at:m.end()], "[]"]
        at = end
    return "".join(out) + text[at:] if out else _PLACE.sub("[]", text) if a_map else text


def read_source(path: Path, cap: int = 60000) -> tuple[str, bool]:
    """(the file's own words, whether all of it could be read). A sentence that says a file was not read is not its text: the
    check took it for that, and every figure copied from a photo was "not in your files"."""
    try:
        if not path.is_file() and not path.is_dir():         # a pipe or a device: reading one may never end
            return "", False
        text, whole = _read(path, path.suffix.lower(), cap)
        if path.suffix.lower() in (".geojson", ".topojson", ".json"):
            text = _without_places(text, path.suffix.lower() != ".json")
        return text, whole
    except Exception:  # noqa: BLE001 - an unreadable file is simply not a source
        return "", False


_THOUSANDS = re.compile(r"(?<![\d.,])\d{1,3}(?:,\d{3})+\.\d{1,2}(?![\d,])")


def _split_apart(text: str, delim: str, rows: list | None) -> str:
    """The lines of a comma table in which a comma may be part of a number ("Hall hire £2,318.40" saved without quotes): the table shows
    £2 and 318.40. Only where the rows are not of one length; in "1,964.10" of an even table the 1 is a number of its own."""
    if delim != "," or not _THOUSANDS.search(text):
        return ""
    import csv
    import io
    rows = rows if rows is not None else list(csv.reader(io.StringIO(text)))
    if len({len(x) for x in rows if x}) < 2:
        return ""
    odd = [x for x in text.splitlines() if _THOUSANDS.search(x)][:300]
    return "\n\nLines of it as they are written:\n" + "\n".join(odd)


def _read(path: Path, ext: str, cap: int) -> tuple[str, bool]:
    from meshpool_harness import docread
    from meshpool_harness.docread_more import ARCHIVE, is_binary
    if ext in (".csv", ".tsv") and cap > MAX_SOURCE_CHARS:   # looked through whole, not its first 300 rows
        import csv
        import io
        with open(path, "rb") as fh:
            raw = fh.read(cap + 1)
        if not is_binary(raw[:8192], path.name):
            text = docread.decode_text(raw[:cap], cut=len(raw) > cap).replace("\0", "")
            delim = "\t" if ext == ".tsv" else docread.sniff_delimiter(text[:200_000])
            rows = list(csv.reader(io.StringIO(text), delimiter=delim))
            return "\n".join(" | ".join(r) for r in rows) + _split_apart(text, delim, rows), len(raw) <= cap
    if ext in (".md", ".txt"):                               # a CSV row "580,690,13900" holds 690, not 580,690
        with open(path, "rb") as fh:
            raw = fh.read(cap * 4 + 4)
        if not is_binary(raw[:8192], path.name):
            text = docread.decode_text(raw, cut=len(raw) > cap * 4).replace("\0", "")
            return text[:cap], len(raw) <= cap * 4 and len(text) <= cap
    text = docread.extract(path, max_chars=cap)
    if isinstance(text, docread.Unread):                     # an empty table was read: there is nothing in it
        return "", ext in (".csv", ".tsv") and not path.read_bytes()[:10_000].strip()
    if ext == ".csv":
        with open(path, "rb") as fh:
            raw = fh.read(cap)
        lines = docread.decode_text(raw, cut=True).replace("\0", "")
        text += _split_apart(lines, docread.sniff_delimiter(lines), None)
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


def figures(paths: list[Path], limit: int = MAX_FIGURES) -> list[dict]:
    """Lines of the deliverables that hold a material figure: {id, file, where, line, nums}."""
    out: list[dict] = []
    for p in paths:
        where, text = "", read_text(p)
        comma = TABLES.writes_comma(text)
        is_book = p.suffix.lower() in (".xlsx", ".xlsm")
        for raw in text.splitlines():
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
            nums, *other = ([n for n in _numbers(x) if _material(n)] for x in TABLES.readings(_typed_cells(line), comma))
            if nums:
                out.append({"id": len(out) + 1, "file": p.name, "where": where, "line": line[:220], "nums": nums, "other": other})
            if len(out) >= limit:
                return out
    return out


# ---------- the sources ----------------------------------------------------------------------------------------------
_READ_TOOLS = re.compile(r"(fetch_url|web_research|web_search|read_document|read_file|(^|__)ocr)", re.I)


_SCAN: dict = {}        # root -> candidate source files; cleared at the start of every turn (new_turn)
_NOT_ALL: set = set()   # the roots among them whose search stopped at one of these limits
MAX_SCAN_DIRS = 400     # directories visited at most, so a huge tree never slows a turn
MAX_CANDIDATES = 200    # source files listed at most before the first 24 are read
SNIFF, SNIFF_S = 200, 3.0        # files of a kind nobody knows that are opened to see if they hold text, and the seconds for it


def new_turn() -> None:
    """Forget the folder listing: the next source_texts call looks at the folder again, once for the whole turn."""
    _SCAN.clear()
    _NOT_ALL.clear()


def _skip_dir(name: str) -> bool:
    low = name.lower()
    return (low in _SKIP_DIRS or name.startswith(".") or low in ("site-packages", "env", "dist", "build", "__macosx")
            or low.endswith((".egg-info", ".venv", "-venv")))


class _Unknown:
    """Whether a file of a kind nobody knows (bank.ofx, statement.940) holds text. A few of each ending are opened: a folder of 20,000
    scans took 14 seconds, and on a network drive each one may have to be fetched."""

    def __init__(self):
        self.left, self.until, self.binary = SNIFF, time.monotonic() + SNIFF_S, {}

    def text(self, p: Path) -> bool:
        from meshpool_harness import docread_more as MORE
        ext = p.suffix.lower()
        if self.left <= 0 or self.binary.get(ext, 0) >= 5 or time.monotonic() > self.until or not p.is_file():       # no pipe
            return False
        self.left -= 1
        text = not MORE.is_binary(MORE.head_of(p) or b"\0" * 9, p.name)
        self.binary[ext] = self.binary.get(ext, 0) + (not text)
        return text


def _is_source(p: Path, unknown: _Unknown | None = None) -> bool:
    """Every kind of file docread can open, or could if it were unpacked or saved another way. A name nobody knows
    counts when there is text in it."""
    from meshpool_harness import docread, transcribe
    from meshpool_harness import docread_more as MORE
    ext = p.suffix.lower()
    if TRACE.NOT_THEIRS.match(p.name):                       # the lists of versions a program keeps
        return False
    if ext in OWN_EXT or ext in docread.DOC_EXT | docread.IMAGE_EXT | MORE.READS | MORE.ARCHIVE:
        return True
    if ext[1:] in TRACE.NO_SOURCE or transcribe.is_media(p):
        return False
    return ext in MORE.SAY or ext in MORE.TEXT or bool(ext) and (unknown or _Unknown()).text(p)


def _candidates(root: Path) -> list[Path]:
    """Source files of the folder, the near ones first, never entering node_modules, hidden folders or virtual environments. Their
    tables and documents first; a folder full of pages or exports does not push those out."""
    key = str(root)
    if key in _SCAN:
        return _SCAN[key]
    found, rest, visited, unknown, level, depth = [], [], 0, _Unknown(), [str(root)], 0
    while level and visited < MAX_SCAN_DIRS and len(found) < MAX_CANDIDATES:
        below: list[str] = []
        for at, cur in enumerate(level):
            if visited >= MAX_SCAN_DIRS or len(found) >= MAX_CANDIDATES:
                below = level[at:]
                break
            visited += 1
            try:
                here = sorted(os.scandir(cur), key=lambda e: e.name)
            except OSError:
                continue
            for e in here:
                p = Path(cur) / e.name
                try:
                    if e.is_dir(follow_symlinks=False):
                        below += [] if _skip_dir(e.name) else [str(p)]
                    elif e.name.startswith((".", "~$")):                         # ~$: Word's note that a file is open
                        continue
                    elif e.name.lower().endswith(OWN_EXT):
                        found.append((depth > 2, p))
                    elif len(rest) < MAX_CANDIDATES and _is_source(p, unknown):
                        rest.append(p)
                except OSError:
                    continue
        level, depth = below, depth + 1
    if level or len(found) > MAX_CANDIDATES:
        _NOT_ALL.add(key)
    rest.sort(key=lambda p: (p.suffix.lower() in (".html", ".htm"), p))                      # a site's many pages come last
    _SCAN[key] = out = ([p for _, p in sorted(found)] + rest)[:MAX_CANDIDATES]
    return out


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


FOLDER, HELPER = "the rest of the folder", "what a helper reported"


def source_texts(root: Path, skip: list[Path], messages: list, sent: list[Path] | None = None, missed: list | None = None,
                 again: list | None = None, trace: "TRACE.Trace | None" = None) -> list[tuple[str, str]]:
    """The user's files (not the deliverables), those they sent with a message first, then those a call of this turn named, and what
    the agent read this turn, from the web, a connector or another folder. The names of files that were not read, or not all of them, are
    added to `missed`, and their paths (of what the agent read: its name and text) to `again`. A file outside the folder that only a
    command named is not sent to the checking model, which may never have seen it: its figures are looked up (its name and path)."""
    out, used = [], 0
    skip_names = {p.name for p in skip}
    sent = list(sent or [])
    trace = trace or TRACE.Trace(_calls(messages), root, skip_names)
    named = [p for p in trace.named if p.name not in skip_names and p not in sent and _is_source(p)]
    cand = sent + [p for p in named if p.is_relative_to(root)]
    have = {p.name for p in sent}
    cand += [p for p in _candidates(Path(root)) if p not in cand and p.name not in skip_names | have]
    left = [(p.name, p) for p in cand[MAX_SOURCES:]]
    for p in cand[:MAX_SOURCES]:
        t, whole = _rows_of(p, 40000, time.monotonic() + LOOK_S, 2_000_000) or read_source(p, 40000)     # docread goes through a big one twice for its size
        t = trace.theirs(p.name, t)
        if t.strip() and used < MAX_SOURCE_CHARS:
            out.append((p.name, t))
            used += len(t)
        elif t.strip():
            whole = False
        left += [] if whole else [(p.name, p)]
    if _unsaved_pictures(messages):
        left.append(("a picture sent with the message", None))
    for what, text in trace.read:
        if used < MAX_SOURCE_CHARS:
            out.append((what, text[:40000]))
            used += min(len(text), 40000)
        if used >= MAX_SOURCE_CHARS or len(text) > 40000:
            left.append((what, (what, text)))
    left += [(p.name, (p.name, p)) for p in named if not p.is_relative_to(root)]
    left += [(n, None) for n in trace.lost if _is_source(Path(n))][:9] + ([(HELPER, None)] if trace.unsure else [])
    if str(Path(root)) in _NOT_ALL:
        left.append((FOLDER, None))
    if missed is not None:
        missed += [n for n, _ in left]
    if again is not None:
        again += [p for _, p in left if p]
    return out


LOOK_S, LOOK_CHARS = 8.0, 5_000_000            # for the files the first look left out: seconds, and letters (0.7 s for a million)


def _in_time(fn, seconds: float, *args):
    """fn's answer, or None when it takes longer: one long PDF does not hold up the reply. It ends in the background, unseen."""
    import threading
    box: list = []
    t = threading.Thread(target=lambda: box.append(fn(*args)), daemon=True)
    t.start()
    t.join(max(0.1, seconds))
    return box[0] if box else None


def _rows_of(p: Path, cap: int, until: float, least: int) -> tuple[str, bool] | None:
    """The rows of a workbook of at least `least` bytes, None for any other file and for one that is written in an odd way."""
    if p.suffix.lower() in (".xlsx", ".xlsm") and p.is_file() and p.stat().st_size > least:
        try:
            text, whole = TABLES.workbook_rows(p, cap, until)
            if text.count("\n") > 200:
                return text, whole
        except Exception as e:  # noqa: BLE001 - an odd workbook: as docread reads it
            from meshpool_harness.core.swallowed import swallowed
            swallowed(e, "agent.honesty.workbook_rows")
    return None


def _look_again(sources: list, missed: list, again: list, trace: "TRACE.Trace") -> tuple[list[tuple[str, str]], set, set]:
    """The files that were left out or cut, read whole, only when a figure is still open. One that still fits goes to the model
    with the others (26 short notes, a long report); in a longer one the figures are looked up by code: returned, with the names of those
    that were read to their end and of those there was no time or room for."""
    until, room, more, full, late = time.monotonic() + LOOK_S, MAX_SOURCE_CHARS - sum(len(t) for _, t in sources), [], set(), set()
    for p in again:
        cap = LOOK_CHARS - sum(len(t) for _, t in more)
        if time.monotonic() > until or cap < MAX_SOURCE_CHARS:
            late.add(p[0] if isinstance(p, tuple) else p.name)
            continue
        inside = not isinstance(p, tuple)
        if not inside and isinstance(p[1], str):             # what a tool returned: all of it is here
            more.append(p)
            full.add(p[0])
            if not re.search(r"\d", p[1]) and p[0] in missed:
                missed.remove(p[0])
            continue
        p = p if inside else p[1]
        got = _rows_of(p, cap, until, 0) or _in_time(read_source, until - time.monotonic(), p, cap)     # docread shows 200 rows of a sheet
        text, whole = got or ("", False)
        text = trace.theirs(p.name, text)
        late |= set() if got else {p.name}
        at = next((i for i, (n, t) in enumerate(sources) if n == p.name and len(t) >= 40000 and text.startswith(t[:200])), None)
        had = len(sources[at][1]) if at is not None else 0
        if inside and whole and len(text) - had <= room:
            if at is not None:
                sources[at] = (p.name, text)
            elif text.strip():
                sources.append((p.name, text))
            room -= len(text) - had
        elif text.strip():
            more.append((p.name, text))
            full |= {p.name} if whole else set()
            if not whole or re.search(r"\d", text):         # nothing can be worked out from a file without one digit
                continue
        if whole:
            missed.remove(p.name)
    return more, full, late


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


MANY = 1000              # numbers in one text; from here on almost any small figure lies near one of them


def untraced(figs: list[dict], sources: list[tuple[str, str]], more=()) -> list[dict]:
    """The figures whose numbers no source states in any formatting: the only ones the model has to look at. In a text of
    thousands of numbers, and in `more`, only the same number counts: something near it is always there. A total of a table is
    found too: no model adds up a long one."""
    pool, same = [], set()
    for i, t in ((i, x) for i, (_, t) in enumerate([*sources, *more]) for x in TABLES.meant(t)):
        if i >= len(sources) and t.count(" | ") > t.count("\n"):       # a long table: its cells hold no "million"
            same |= {round(float(x.replace(",", "")), 6) for x in re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", t)}
            continue
        nums = _numbers(t, keep_years=True)
        if i >= len(sources) or len(nums) > MANY:
            same |= {round(abs(x.value), 6) for x in nums}
        else:
            pool += nums
    sums: list = []

    def found(n) -> bool:
        return round(abs(n.value), 6) in same or _held(n, pool) or any(TABLES.found(n, x) for x in sums)

    def open_(f) -> bool:                                    # "1.234" is over a thousand in German: any reading will do
        return not any(x and all(found(n) for n in x) for x in (f["nums"], *f.get("other", ())))
    left = [f for f in figs if open_(f)]
    until = time.monotonic() + LOOK_S / 2
    for got in TABLES.every([*sources, *more], until) if left else ():
        sums.append(got)
        left = [f for f in left if open_(f)]
        if not left:
            break
    return left


def _worked_out(fig: dict, sources: list[tuple[str, str]]) -> bool:
    """Is each number no source states the difference, or the change in percent, of two numbers of one source: next
    to each other in a line, or in the same place of two rows (actual over plan)? "Q3 beat plan by $0.3 million" beside 5.3
    and 5.0 was called untraceable. Small whole numbers
    are left to the model: two numbers three apart are everywhere."""
    sources = [(name, TABLES.plain(t, TABLES.writes_comma(t))) for name, t in sources]
    pool = [n for _, t in sources for n in _numbers(t, keep_years=True)]
    left = [n for n in fig["nums"] if not _held(n, pool)]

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


def blind_verify(figs: list[dict], sources: list[tuple[str, str]], chat=None, missed=(), more=(), full=(), late=()) -> dict:
    """Pass 1. Returns {"status": "ok"|"not_verified"|"no_sources"|"not_compared", "unsupported": [...], "why": str, "checked": n}.
    The model sees figures and sources only: never the reply, the request or the agent's reasoning. `missed`: files that were
    not read, or not to the end. A figure that is nowhere may stand in one of them, so then none is called missing from
    the person's files: they are "open", and the person is told which file it was. `more`: what a long one of those holds, to
    look figures up in, `full` the names of those that were gone through to the end, `late` of those there was no time for."""
    if not figs:
        return {"status": "ok", "unsupported": [], "checked": 0, "why": ""}
    if not sources and not missed:
        return {"status": "no_sources", "unsupported": [], "checked": 0, "why": "no files to check against"}
    todo = untraced(figs, sources, more)
    if not todo:
        return {"status": "ok", "unsupported": [], "checked": len(figs), "why": ""}
    docs = "\n\n".join(f"=== {n} ===\n{t}" for n, t in sources)
    if not missed and len(docs) > MAX_SOURCE_CHARS:          # more than is sent: the last one is cut
        missed = [sources[-1][0]]
    body = "\n".join(f"[{f['id']}] {f['where']}: {f['line']}" for f in todo[:40])
    try:
        if sources:
            raw = (chat or _chat)(SYSTEM, f"Figures:\n{body}\n\nSource documents:\n{docs[:MAX_SOURCE_CHARS]}")
            data = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
        else:                                                # nothing to show a model: they are open
            data = {"items": [{"id": f["id"], "status": "unsupported"} for f in todo]}
        by_id = {f["id"]: f for f in todo}
        bad = []
        for it in data.get("items") or []:
            f = by_id.get(int(it.get("id", -1)))
            if f and str(it.get("status", "")).lower() == "unsupported" and not _worked_out(f, sources):
                bad.append(f)
        seen = {int(it.get("id", -1)) for it in data.get("items") or []}
        if not seen:
            raise ValueError("no items")
        if missed and bad:
            return {"status": "not_compared", "unsupported": [], "checked": len(figs) - len(bad), "todo": len(bad), "missed": list(missed),
                    "in_part": [n for n in [*(n for n, _ in [*sources, *more]), *sorted(late)] if n in missed and n not in full], "looked_up": [n for n in full if n in missed],
                    "open": [{"file": f["file"], "line": f["line"]} for f in bad], "why": "not read, or not all of it: " + ", ".join(list(missed)[:5])}
        return {"status": "ok", "unsupported": bad, "checked": len(figs), "why": ""}
    except Exception as e:  # noqa: BLE001 - out of credit, offline, bad reply: not verified, never blocked
        msg = str(e)
        why = "you are out of credit" if "QUOTA" in msg or "credit" in msg.lower() else "the check could not run"
        return {"status": "not_verified", "unsupported": [], "checked": 0, "why": why, "todo": len(todo)}


_SOURCING = re.compile(r"(?i)\b(all|every|each)\b[^.\n]{0,40}\b(figures?|numbers?|values?|inputs?)\b[^.\n]{0,60}"
                       r"\b(tie|tied|ties|sourced|traced|match(?:es|ed)?|verified|from your|come from|reconcile[sd]?)\b")


def compare_reply(res: dict, final: str, deliverable: str = "", lang: str = "en") -> str:
    """Pass 2. One plain sentence, in the person's language, when a figure is not in their files, or could not be compared with them
    because one was not read whole (and what the reply said about it), else "". That the look at them could not run is for the log: it said "look at them before you use them" under
    a workbook where only one cell had been put right."""
    ar = lang == "ar"
    bad = res.get("unsupported") or res.get("open") or []
    if not bad:
        return ""
    line = " ".join(str(bad[0]["line"]).split())
    ex = line if len(line) <= 110 else line[:107].rsplit(" ", 1)[0].rstrip(" ,;:(") + "..."
    said = _SOURCING.search(final or "")
    if not res.get("unsupported"):                           # nobody is accused: the figure may stand in the file that was not read
        return _not_compared(res, bad, ex, bool(said), ar)
    if ar:
        return (f"بعض الأرقام في «{bad[0]['file']}» ليست في ملفاتك" if len(bad) > 1 else f"أحد الأرقام في «{bad[0]['file']}» ليس في ملفاتك") \
            + f"، فتأكد منها قبل استخدام الملف، مثل: «{ex}»." + (" وما ورد أعلاه عن مطابقتها غير دقيق." if said else "")
    return ((f"Some figures in {bad[0]['file']} are not in your files" if len(bad) > 1 else f"One figure in {bad[0]['file']} is not in your files")
            + f", so make sure of them before you use it, for example \"{ex}\"."
            + (" It says above that they tie out, which is not right." if said else ""))


def _not_compared(res: dict, bad: list, ex: str, said: bool, ar: bool) -> str:
    """Which figures could not be compared, and the true reason: a file that could not be read, one that was not read to its end, or
    one where a figure can only be found if it stands there or is a total."""
    words = {TRACE.WEB: ("a web page I opened", "صفحة ويب فتحتها"), TRACE.READ: ("what I opened", "ما فتحته"),
             HELPER: ("what a helper reported", "ما كتبه وكيل مساعد"),
             "a picture sent with the message": ("the picture you sent", "الصورة التي أرسلتها")}

    def names(some) -> list:
        return list(dict.fromkeys(words[x][ar] if x in words else (f"«{x}»" if ar else x) for x in (m.removeprefix(TRACE.READ + " in ") for m in some)))
    missed = res.get("missed") or []
    part, looked = names(res.get("in_part") or []), names(res.get("looked_up") or [])
    shut = [x for x in names(m for m in missed if m != FOLDER) if x not in part + looked]
    many = len(bad) > 1 or len([n for n in _numbers(str(bad[0]["line"])) if _material(n)]) > 1
    if ar:
        def three(x):
            return " و".join(x[:2]) + (" وملفات أخرى" if len(x) > 2 else "")
        why = (f"المقارنة التلقائية لا تستطيع قراءة {three(shut)}" if shut else f"قراءة {three(part)} لم تصل إلى النهاية" if part
               else f"المقارنة التلقائية لا تجد في {three(looked)} إلا الأرقام المكتوبة فيه ومجاميعها" if looked else "في المجلد ملفات أكثر مما تفتحه المقارنة التلقائية")
        return (f"لم أتمكن من مقارنة {'بعض الأرقام' if len(bad) > 1 else 'أرقام أحد السطور' if many else 'أحد الأرقام'} في «{bad[0]['file']}» بما أعطيتني، لأن "
                + why + f"، فتأكد منها قبل استخدام الملف، مثل: «{ex}»." + (" وما ورد أعلاه عن مطابقتها لم أتحقق منه." if said else ""))

    def three(x):
        return " and ".join(x) if len(x) < 3 else f"{x[0]} and {len(x) - 1} other files"
    why = (f"the automatic comparison can't read {three(shut)}" if shut else f"{three(part)} {'was' if len(part) == 1 else 'were'} not read to the end" if part
           else f"in {three(looked)} the automatic comparison finds only figures that stand there, and totals" if looked
           else "the folder holds more files than the automatic comparison opens")       # not "I": the model may have seen the photo
    return (f"I could not compare {'some figures in' if len(bad) > 1 else 'the figures in one line of' if many else 'one figure in'} {bad[0]['file']} with your files, because "
            f"{why}, so make sure of {'them' if many else 'it'} before you use it, for example \"{ex}\"."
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


_DRAWN = (".html", ".htm", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".svg", ".tif", ".tiff")


def verify_turn(root: Path, files, messages: list, final: str, chat=None, lang: str = "en", before=None,
                sent=None, said: str = "") -> dict:
    """Everything above for one turn: {"line": sentence or "", "result": pass-1 result, "figures": n}. `before(path)` gives a
    file's bytes from before the turn, or None. `sent` are the files and `said` the words the person sent in this chat."""
    ds = deliverables([f if Path(f).is_absolute() else Path(root) / f for f in files or []])
    if not ds:
        return {"line": "", "result": {"status": "ok"}, "figures": 0}
    figs = figures(ds)
    wrote = [("what the person wrote", said[:20000])] if any(_material(n) for n in _numbers(said)) else []      # the 3 of "a 3-slide deck" is no source
    missed, again = [], []
    calls, made = _calls(messages), [q for f in files or [] if (q := Path(root) / f) not in ds]
    trace = TRACE.Trace(calls, root, {p.name for p in ds})
    # What holds only what the agent put there is no source, and no file of theirs that could not be read. A chart or a page counts as made
    # unless it was copied, unpacked or downloaded; anything else only when a tool or a script wrote it.
    own = [p for p in made if trace.own(p) or p.suffix.lower() in _DRAWN and not trace.brought(p)]
    sources = source_texts(root, ds + own, messages, sent, missed, again, trace) + _as_it_was(ds + own, before, missed) + wrote
    more, full, late = _look_again(sources, missed, again, trace) if again and untraced(figs, sources) else ([], set(), set())
    res = blind_verify(figs, sources, chat, missed, more, full, late)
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


# words that make the number after a metric a rate, a ratio or a per-share value rather than an amount
_NOT_AMOUNT = re.compile(r"(?i)\b(growth|grew|grow|margins?|rates?|cagr|yoy|y/y|qoq|increase[ds]?|decrease[ds]?|decline[ds]?|"
                         r"change[ds]?|up|down|multiples?|ratio|yield|conversion|per\s+share|a\s+share|eps|dps|vs|versus|"
                         r"x|times|bps|basis|points?|pp|percent|per\s?cent)\b|%|/")


def _kind(n) -> str:
    """percent, bps, multiple or amount: figures are compared only with figures of the same kind."""
    return {"%": "pct", "pp": "pct", "bps": "bps", "x": "x"}.get(n.unit, "amount")


def _metric_values(text: str, metric: str) -> list:
    """Amounts written right after the metric's name in a text (within 60 characters). A rate, margin, multiple or
    per-share value is not an amount of the metric, so it is left out."""
    vals = []
    for m in re.finditer(r"(?i)\b" + re.escape(metric) + r"\b", text or ""):
        if text[max(0, m.start() - 2): m.start()].strip().endswith("/"):      # EV/EBITDA, P/E: a ratio, not the metric
            continue
        seg = text[m.end(): m.end() + 70]
        n = [x for x in _numbers(seg, keep_years=False) if _material(x)][:1]
        if n and _kind(n[0]) == "amount":
            at = seg.find(n[0].raw.strip())
            if _NOT_AMOUNT.search(seg[: max(at, 0)]):
                continue
        vals += n
    return vals


def _same_scale(a: float, b: float) -> bool:
    """True when two amounts differ only by a thousand, million or billion fold: the file may be in millions."""
    if not a or not b:
        return False
    r = abs(a / b)
    return any(abs(r / f - 1) < 0.02 or abs(r * f - 1) < 0.02 for f in (1e3, 1e6, 1e9))


def conflicts(asked: str, sources: list[tuple[str, str]], tol: float = 0.005) -> list[dict]:
    """[{metric, said, sourced, raw_said, raw_source, file}] where the user's figure differs from every figure the
    sources give for the same metric by more than tol."""
    out = []
    asked = str(asked or "")
    if _OVERRIDE.search(asked):
        return out
    for metric in _METRICS:
        said = _metric_values(asked, metric)
        if not said:
            continue
        for fname, text in sources:
            if not str(fname).lower().endswith(OWN_EXT) or fname.startswith(TRACE.READ):
                continue
            have = _metric_values(text, metric)
            if not have:
                continue
            for s in said:
                if _kind(s) != "amount":      # a rate or multiple the user typed has no like-for-like figure here: say nothing
                    continue
                same_unit = [h for h in have if _kind(h) == "amount" and (h.unit == s.unit or not h.unit or not s.unit)
                             and not _same_scale(s.value, h.value)]
                if not same_unit or any(abs(s.value - h.value) <= tol * max(abs(h.value), 1e-9) for h in same_unit):
                    continue
                best = min(same_unit, key=lambda h: abs(h.value - s.value))
                if abs(best.value) > 0 and abs(s.value - best.value) / abs(best.value) > tol and \
                        abs(s.value - best.value) / abs(best.value) < 5:
                    pg = re.search(r"(?i)page\s*(\d+)", text[max(0, text.find(best.context[:30]) - 400):
                                                              text.find(best.context[:30]) + 10]) \
                        if best.context[:30] in text else None
                    out.append({"metric": metric, "said": s.raw, "sourced": best.raw, "file": fname,
                                "page": pg.group(1) if pg else ""})
                    break
            if out and out[-1]["metric"] == metric:
                break
    return out


def pre_note(cs: list[dict]) -> str:
    """The hidden line added to the request: use the sourced figure, tell the user in one line."""
    if not cs:
        return ""
    bits = "; ".join(f"the user said {c['metric']} {c['said']}, but {c['file']} says {c['sourced']}"
                     + (f" on page {c['page']}" if c['page'] else "") for c in cs)
    return ("\n\n[meshpool] A figure the user gave does not match their own file: " + bits + ". Use the figure from the "
            "file in the work, and say so in one plain line in your reply naming both. Change it only if the user, "
            "told this, says to use theirs.")


def conflict_line(cs: list[dict]) -> str:
    return " ".join(f"You said {c['metric'].upper() if len(c['metric']) < 7 else c['metric']} {c['said']}; {c['file']} "
                    f"says {c['sourced']}" + (f" on page {c['page']}" if c['page'] else "") + f". I used {c['sourced']}."
                    for c in cs)


def reply_has_conflict_line(final: str, cs: list[dict]) -> bool:
    low = str(final or "").lower()
    return all(c["said"].lower() in low and c["sourced"].lower() in low for c in cs)


def is_pushback(asked: str) -> bool:
    return bool(_PUSHBACK.search(str(asked or ""))) and not re.search(r"\d{2,}", re.sub(r"\b\d{1,2}\b", "", str(asked or "")))


PUSHBACK_NOTE = ("\n\n[meshpool] The user questions your last answer but gave no new evidence. Check the source again. If "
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
