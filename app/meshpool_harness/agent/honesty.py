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

from meshpool_harness.core.deliver import OFFICE_PART_RX

DELIVERABLE_EXT = (".pptx", ".xlsx", ".xlsm", ".docx")
# Their own tables and documents: only a figure in one of these is held against a figure the person states (conflicts). A page, a mail
# or anything else may be about somebody else, or be what they want changed: it can only show where a figure comes from.
OWN_EXT = (".pdf", ".docx", ".docm", ".doc", ".odt", ".rtf", ".pages", ".xlsx", ".xlsm", ".xltx", ".xls", ".xlsb", ".ods", ".numbers",
           ".csv", ".tsv", ".txt", ".md", ".pptx", ".ppt", ".odp", ".png", ".jpg", ".jpeg", ".webp", ".heic", ".tif", ".tiff")
# Files whose figures come from nobody's papers: programs and their settings, fonts, sound and video, drawings nothing here opens
_NO_SOURCE = frozenset("""py js mjs cjs ts tsx jsx java c h cc cpp hpp cs go rs rb php sh bash zsh bat cmd ps1 swift kt lua pl r m vue svelte css scss sass less
    lock map ini cfg conf env toml pyc pkl ico icns cur ttf otf woff woff2 eot exe dll so dylib msi pkg deb rpm apk class wasm o a lib bin dat tmp bak
    dwg dwf psb ai indd sketch fig xd eps cdr skp rvt mobi azw3""".split())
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
    if ext in (".csv", ".tsv") and cap > MAX_SOURCE_CHARS:   # looked through whole, not its first 300 rows
        import csv
        import io
        with open(path, "rb") as fh:
            raw = fh.read(cap + 1)
        if not is_binary(raw[:8192], path.name):
            text = docread.decode_text(raw[:cap], cut=len(raw) > cap).replace("\0", "")
            delim = "\t" if ext == ".tsv" else docread.sniff_delimiter(text[:200_000])
            return "\n".join(" | ".join(r) for r in csv.reader(io.StringIO(text), delimiter=delim)), len(raw) <= cap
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
            nums = [n for n in _numbers(_typed_cells(line)) if _material(n)]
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


_READS = re.compile(r"(?:^|_)(?:get|read|list|search|fetch|query|find|lookup|view|open|show|download|export|retrieve|extract)(?:_|$)")
_RUNS = re.compile(r"(?:^|_)(?:run|exec|execute|eval|code|script|python|shell|bash|terminal|notebook|create|update|write|send|save|edit|add|make)(?:_|$)")
_SHELLS = ("bash", "shell", "exec_command", "powershell")
_SHOWS = re.compile(r"\s*(?:cd|cat|head|tail|less|more|type|ls|dir|pwd|wc|sed -n|grep|rg|cut|sort|column|get-content)(?:\s|$)", re.I)


def _shows_files(cmd: str) -> bool:
    """A command that only shows what is in a file ("cd ~/Downloads && head -50 bank.csv"): what it prints is the file's."""
    return bool(cmd.strip()) and not re.search(r"[>`]|\$\(|<<", re.sub(r"[12&]>(?:&1|\s*/dev/null)", "", cmd)) \
        and all(_SHOWS.match(x) for x in re.split(r"&&|\|\|?|;|\n", cmd) if x.strip())


def _wrote(args: str, name: str) -> bool:
    """The call's arguments write a file of that name: "> out.csv", df.to_csv("out.csv"), open("out.csv", "w"), write_file's path."""
    n = r"[^\s\"'\\]*" + re.escape(name.lower())
    return bool(re.search(r"(?:>|\btee|-o|\bto_\w+\(|\bsave\w*\(|\bwrite\w*\()\s*(?:-a\s+)?\\?[\"']?" + n + r"|\bopen\(\s*\\?[\"']?" + n
                          + r"\\?[\"']?\s*,\s*(?:mode\s*=\s*)?\\?[\"'][wax]|\*\*\* (?:add|update) file:\s*" + n, args))


_WEB, _READ = "a web page the agent fetched", "what the agent read"


def _what_was_read(messages: list, made: set) -> list[tuple[str, str]]:
    """(what it was, its text) for everything the agent only read this turn: a page from the web, a file anywhere on the computer, a
    mail or a table from a connector. A figure in one of them came from there. Not what the agent's own script printed, nor a
    file it wrote itself (`made`: the names of the files of this turn)."""
    out, before = [], ""
    for name, args, text in _calls(messages):
        n = re.sub(r"(?<=[a-z])(?=[A-Z])", "_", name).replace("-", "_").lower()
        server, tool = n.split("__")[1] if n.startswith("mcp__") else "", n.rsplit("__", 1)[-1]
        paths = [str(v) for k, v in args.items() if k in ("path", "file_path", "file", "paths", "files") and v]
        cmd = str(args.get("command") or args.get("cmd") or "") if tool in _SHELLS else ""
        what = ""
        if re.search(r"fetch_url|web_research|web_search", n):
            what = _WEB
        elif tool in ("read_document", "read_file") and paths or cmd and _shows_files(cmd) \
                or server and not server.startswith("meshpool") and _READS.search(tool) and not _RUNS.search(tool):
            named = {Path(x.replace("\\", "/")).name for x in paths} | set(re.findall(r"[^\s\"'/\\|;&]+\.\w{1,8}(?!\w)", cmd))
            if not any(x in made or _wrote(before, x) or x.rsplit(".", 1)[-1].lower() in _NO_SOURCE for x in named):
                what = _READ + (f" in {sorted(named)[0]}" if named else "")
        if what and text.strip():
            out.append((what, text))
        before += _writing(name, args)
    return out


def _writing(name: str, args: dict) -> str:
    """One call's arguments for _wrote: what a file tool writes looks like "> name" there."""
    to = args.get("path") or args.get("file_path") or ""
    return json.dumps(args, ensure_ascii=False).lower() + (f" > {to}".lower() if to and re.search(r"write|edit|create|patch", name) else "") + "\n"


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


def _is_source(p: Path) -> bool:
    """Every kind of file docread can open, or could if it were unpacked or saved another way. A name nobody knows
    (bank.ofx, statement.940) counts when there is text in it."""
    from meshpool_harness import docread, transcribe
    from meshpool_harness import docread_more as MORE
    ext = p.suffix.lower()
    if ext in OWN_EXT or ext in docread.DOC_EXT | docread.IMAGE_EXT | MORE.READS | MORE.ARCHIVE:
        return True
    if ext[1:] in _NO_SOURCE or transcribe.is_media(p):
        return False
    return ext in MORE.SAY or ext in MORE.TEXT or bool(ext) and not MORE.is_binary(MORE.head_of(p) or b"\0" * 9, p.name)


def _candidates(root: Path) -> list[Path]:
    """Source files up to three levels deep, never entering node_modules, hidden folders or virtual environments. Their
    tables and documents first; a folder full of pages or exports does not push those out."""
    key = str(root)
    if key in _SCAN:
        return _SCAN[key]
    found, rest, visited = [], [], 0
    try:
        for cur, dirs, files in os.walk(root):
            visited += 1
            depth = len(Path(cur).relative_to(root).parts)
            dirs[:] = sorted(d for d in dirs if not _skip_dir(d)) if depth < 2 and visited < MAX_SCAN_DIRS else []
            for f in sorted(files):
                if f.startswith((".", "~$")):                                # ~$: Word's note that a file is open
                    continue
                if f.lower().endswith(OWN_EXT):
                    found.append(Path(cur) / f)
                elif len(rest) < MAX_CANDIDATES and _is_source(Path(cur) / f):
                    rest.append(Path(cur) / f)
            if len(found) >= MAX_CANDIDATES:
                break
    except OSError:
        pass
    rest.sort(key=lambda p: (p.suffix.lower() in (".html", ".htm"), p))                      # a site's many pages come last
    found = (sorted(found) + rest)[:MAX_CANDIDATES]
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


def source_texts(root: Path, skip: list[Path], messages: list, sent: list[Path] | None = None,
                 missed: list | None = None, again: list | None = None) -> list[tuple[str, str]]:
    """The user's files (not the deliverables), those they sent with a message first, and what the agent read this turn,
    from the web, a connector or another folder. The names of files that were not read, or not all of them, are added to
    `missed`, and their paths (of what the agent read: its name and text) to `again`."""
    out, used = [], 0
    skip_names = {p.name for p in skip}
    sent = list(sent or [])
    have = {p.name for p in sent}
    cand = sent + [p for p in _candidates(Path(root)) if p.name not in skip_names | have]
    left = [(p.name, p) for p in cand[MAX_SOURCES:]]
    for p in cand[:MAX_SOURCES]:
        t, whole = read_source(p, 40000)
        if t.strip() and used < MAX_SOURCE_CHARS:
            out.append((p.name, t))
            used += len(t)
        elif t.strip():
            whole = False
        left += [] if whole else [(p.name, p)]
    if _unsaved_pictures(messages):
        left.append(("a picture sent with the message", None))
    for what, text in _what_was_read(messages, skip_names):
        if used < MAX_SOURCE_CHARS:
            out.append((what, text[:40000]))
            used += min(len(text), 40000)
        if used >= MAX_SOURCE_CHARS or len(text) > 40000:
            left.append((what, (what, text)))
    if missed is not None:
        missed += [n for n, _ in left]
    if again is not None:
        again += [p for _, p in left if p]
    return out


LOOK_S, LOOK_CHARS = 8.0, 5_000_000            # for the files the first look left out: seconds, and letters (0.7 s for a million)


def _look_again(sources: list, missed: list, again: list) -> list[tuple[str, str]]:
    """The files that were left out or cut, read whole, only when a figure is still open. One that still fits goes to the model
    with the others (26 short notes, a long report); of a longer one only its figures are looked up: returned."""
    until, room, more = time.monotonic() + LOOK_S, MAX_SOURCE_CHARS - sum(len(t) for _, t in sources), []
    for p in again:
        cap = LOOK_CHARS - sum(len(t) for _, t in more)
        if time.monotonic() > until or cap < MAX_SOURCE_CHARS:
            break
        if isinstance(p, tuple):
            more.append(p)
            continue
        text, whole = read_source(p, cap)
        at = next((i for i, (n, t) in enumerate(sources) if n == p.name and len(t) >= 40000 and text.startswith(t[:200])), None)
        had = len(sources[at][1]) if at is not None else 0
        if whole and len(text) - had <= room:
            if at is not None:
                sources[at] = (p.name, text)
            elif text.strip():
                sources.append((p.name, text))
            room -= len(text) - had
        elif text.strip():
            more.append((p.name, text))
            if not whole or re.search(r"\d", text):         # nothing can be worked out from a file without one digit
                continue
        if whole:
            missed.remove(p.name)
    return more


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


def untraced(figs: list[dict], sources: list[tuple[str, str]], more=()) -> list[dict]:
    """The figures whose numbers no source states in any formatting: the only ones the model has to look at. In `more`, files of
    thousands of numbers, only the same number counts: something near it is always there."""
    pool = []
    for _, t in sources:
        pool += _numbers(t, keep_years=True)
    same = {round(abs(x.value), 6) for _, t in more for x in _numbers(t, keep_years=True)}
    return [f for f in figs if any(round(abs(n.value), 6) not in same and not _held(n, pool) for n in f["nums"])]


def _worked_out(fig: dict, sources: list[tuple[str, str]]) -> bool:
    """Is each number no source states the difference, or the change in percent, of two numbers of one source: next
    to each other in a line, or in the same place of two rows (actual over plan)? "Q3 beat plan by $0.3 million" beside 5.3
    and 5.0 was called untraceable. Small whole numbers
    are left to the model: two numbers three apart are everywhere."""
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


def blind_verify(figs: list[dict], sources: list[tuple[str, str]], chat=None, missed=(), more=()) -> dict:
    """Pass 1. Returns {"status": "ok"|"not_verified"|"no_sources"|"not_compared", "unsupported": [...], "why": str, "checked": n}.
    The model sees figures and sources only: never the reply, the request or the agent's reasoning. `missed`: files that were
    not read, or not to the end. A figure that is nowhere may stand in one of them, so then none is called missing from
    the person's files: they are "open", and the person is told which file it was. `more`: what a long one of those holds, to
    look figures up in."""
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
                    "in_part": any(n in missed for n, _ in [*sources, *more]),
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
    """Which figures could not be compared, and the file that is the reason."""
    words = {_WEB: ("a web page I opened", "صفحة ويب فتحتها"), _READ: ("what I opened", "ما فتحته"),
             "a picture sent with the message": ("the picture you sent", "الصورة التي أرسلتها")}
    names = list(dict.fromkeys(words[x][ar] if x in words else (f"«{x}»" if ar else x) for x in (
        m.removeprefix(_READ + " in ") for m in res.get("missed") or [])))
    part, one = res.get("in_part"), len(names) == 1
    if ar:
        which = " و".join(names[:2]) + (" وملفات أخرى" if len(names) > 2 else "")
        return (f"لم أتمكن من مقارنة {'بعض الأرقام' if len(bad) > 1 else 'أحد الأرقام'} في «{bad[0]['file']}» بما أعطيتني، لأن "
                + (f"قراءة {which} لم تصل إلى النهاية" if part else f"هذا الفحص لا يستطيع قراءة {which}") + f"، فتأكد منها قبل استخدام الملف، مثل: «{ex}»."
                + (" وما ورد أعلاه عن مطابقتها لم أتحقق منه." if said else ""))
    which = " and ".join(names) if len(names) < 3 else f"{names[0]} and {len(names) - 1} other files"
    why = f"{which} {'was' if one else 'were'} not read to the end" if part else f"this check can't read {which}"     # the model may have seen the photo
    return (f"I could not compare {'some figures' if len(bad) > 1 else 'one figure'} in {bad[0]['file']} with your files, because "
            f"{why}, so make sure of {'them' if len(bad) > 1 else 'it'} before you use it, for example \"{ex}\"."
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
_UNPACKS = re.compile(r"\b(?:unzip|tar|7z|unrar|expand-archive|extractall|unpack_archive|zipfile)\b")


def _made_itself(files: list[Path], messages: list) -> list[Path]:
    """Those of the turn's files that hold only what the agent put there: no source, and no file of theirs that could not be read. A chart
    or a page counts as made unless it was copied, unpacked or downloaded; anything else only when a tool or a script wrote it by
    name, because a table may have been unpacked or converted from one of theirs."""
    calls = [(_writing(n, a), o) for n, a, o in _calls(messages)] if files else []
    all_ = "".join(c for c, _ in calls)

    def brought(name: str) -> bool:
        return any(_UNPACKS.search(c) or name.lower() in (c + o[:2000].lower()) and re.search(
            r"https?://|\b(?:cp|mv|copy\w*|move|move-item|copy-item|rsync|shutil|download\w*|attachments?)\b", c) for c, o in calls)
    return [p for p in files if _wrote(all_, p.name) and not re.search(r"https?://[^\n]*" + re.escape(p.name.lower()), all_)
            or p.suffix.lower() in _DRAWN and not _wrote(all_, p.name) and not brought(p.name)]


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
    own = _made_itself([Path(root) / f for f in files or [] if Path(root) / f not in ds], messages)
    sources = source_texts(root, ds + own, messages, sent, missed, again) + _as_it_was(ds + own, before, missed) + wrote
    more = _look_again(sources, missed, again) if again and untraced(figs, sources) else []
    res = blind_verify(figs, sources, chat, missed, more)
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
            if not str(fname).lower().endswith(OWN_EXT) or fname.startswith(_READ):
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
