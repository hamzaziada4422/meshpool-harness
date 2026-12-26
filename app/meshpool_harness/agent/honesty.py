"""Claims and honesty checks for finished deliverables (decks, workbooks, documents).

Four small, structural safeguards. None of them is a prompt that asks the agent to behave.

1. blind_verify: a fresh model call that never sees the agent's reply or reasoning. It gets the figures taken from the
   finished file and the user's source texts, and says where each figure comes from. The reply is compared with that
   afterwards (compare_reply). It runs whenever a turn produced a deliverable, whether or not a check tool passed.
   No money or no network: the result is "not verified", the turn is never blocked.
2. unbacked_claims / rewrite_unbacked: a sentence that says something was checked, tied or sourced from X needs a tool
   call this turn that touched X. Otherwise the sentence is rewritten to say it was not verified.
3. conflicts / conflict_line: a plain statement by the user ("our EBITDA was $142m") that differs from the figure in
   their own files by more than 0.5 percent. The reply names both in one plain line. A target, a what-if, another
   year, a budget or somebody else's figure is not a statement about the file and is left alone.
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
SOURCE_EXT = (".pdf", ".docx", ".xlsx", ".xlsm", ".csv", ".txt", ".md", ".pptx", ".png", ".jpg", ".jpeg")
_SKIP_DIRS = {".git", ".meshpool", ".run", "node_modules", "__pycache__", ".venv", "venv"}
MAX_FIGURES = 60
MAX_SOURCE_CHARS = 90000


# ---------- the numbers --------------------------------------------------------------------------------------------
def _numbers(text: str, keep_years: bool = False):
    from engines.research.library import parse_numbers
    return parse_numbers(text or "", keep_years=keep_years)


def _material(n) -> bool:
    """A number worth comparing: it has a unit, a scale, decimals or is a large number (not 3 of 5 slides)."""
    return bool(n.unit or n.scale != 1.0 or n.decimals or abs(n.value) >= 100)


def _stated(line: str) -> list:
    """The figures of a line that are worth tracing, as the figure book reads them (engines/sheets/said.py)."""
    from engines.sheets import said as S
    return [s for s in S.mentions(line) if s.kind != "num" or s.places or s.n >= 100]


def read_text(path: Path, cap: int = 60000) -> str:
    try:
        if path.suffix.lower() in (".md", ".txt"):           # a CSV row "580,690,13900" holds 690, not 580,690
            return path.read_text(errors="replace", encoding="utf-8")[:cap]
        from meshpool_harness import docread
        return docread.extract(path, max_chars=cap)
    except Exception:  # noqa: BLE001 - an unreadable file is simply not a source
        return ""


def deliverables(files) -> list[Path]:
    return [Path(f) for f in files or [] if str(f).lower().endswith(DELIVERABLE_EXT)
            and not re.search(r"\.(recompute|provenance|brief)\.json$", str(f)) and not OFFICE_PART_RX.search(str(f).replace("\\", "/"))]


# a workbook input row that carries its own source (a link, a filing, a publisher with a date) or says what it is (the
# user's figure, a judgement, a placeholder): the engine requires one on every input, and the verifier never sees the
# filings the engine read, so it called each of them untraced (28 on a live DCF built from SEC data)
_ROW_SOURCED = re.compile(r"(?i)https?://|\b(?:statements?|10-?[KQ]|20-?F|annual report|filing)\b|"
                          r"\b(?:19|20)\d\d-\d\d(?:-\d\d)?\b|given by the user|\bjudg(?:e)?ment\b|placeholder|"
                          r"\bassum(?:ption|ed)\b|\bconvention\b|research range")

_OPENLY = re.compile(r"(?i)\bjudg(?:e)?ment\b|placeholder|\bassum(?:ption|ed)\b")          # what the row says of itself, and no source


def _typed_cells(line: str) -> str:
    """A table row of a workbook without its formula cells (read as "value [=formula]"): what is left was typed."""
    if "[=" not in line:
        return line
    return " | ".join(c for c in line.split("|") if "[=" not in c)


def figures(paths: list[Path], limit: int = MAX_FIGURES, named: list | None = None) -> list[dict]:
    """Lines of the deliverables that hold a material figure: {id, file, where, line, nums}. named gets the rows of a workbook that say
    themselves where their figure comes from: {file, line}."""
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
                if named is not None:
                    named.append({"file": p.name, "line": line})
                continue                 # an input row that names its source or says it is a judgement: sourced in the file
            nums = _stated(_typed_cells(line))
            if nums:
                out.append({"id": len(out) + 1, "file": p.name, "where": where, "line": line if len(line) <= 220 else re.sub(r"[\d\s.,'%]*\S*$", "", line[:220]), "nums": nums})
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


def _candidates(root: Path) -> list[Path]:
    """Source files up to three levels deep, never entering node_modules, hidden folders or virtual environments."""
    key = str(root)
    if key in _SCAN:
        return _SCAN[key]
    found, visited = [], 0
    try:
        for cur, dirs, files in os.walk(root):
            visited += 1
            depth = len(Path(cur).relative_to(root).parts)
            dirs[:] = sorted(d for d in dirs if not _skip_dir(d)) if depth < 2 and visited < MAX_SCAN_DIRS else []
            for f in sorted(files):
                if f.lower().endswith(SOURCE_EXT) and not f.startswith("."):
                    found.append(Path(cur) / f)
            if len(found) >= MAX_CANDIDATES:
                break
    except OSError:
        pass
    found = sorted(found)[:MAX_CANDIDATES]
    _SCAN[key] = found
    return found


_STEP = re.compile(r"(?i)^(?:exec_command|shell|bash|bash_many|write_stdin|run_python|python|calculate|calc)$|^mcp__(?!meshpool)")


def step_results(messages: list) -> list[tuple[str, str]]:
    """What the turn's own calculations and connected services gave back. Not what a writing step says of its file: that is the text to check."""
    return [(f"a step of this turn ({name.rpartition('__')[2]})", out) for name, _, out in _calls(messages) if _STEP.search(name) and any(c.isdigit() for c in out)]


def source_texts(root: Path, skip: list[Path], messages: list, words=(), made=()) -> list[tuple[str, str]]:
    """What a figure may rest on (agent/sources.py): the person's words and files and what the agent read from the web this turn."""
    from meshpool_harness.agent import sources as SRC
    return SRC.listed(root, words, skip, made, web_pages(messages)).texts


def web_pages(messages: list) -> list[tuple[str, str]]:
    return [("a web page the agent fetched", text) for name, _args, text in _calls(messages) if re.search(r"fetch_url|web_research|web_search", name)]


# ---------- 1. the claim-blind verifier ----------------------------------------------------------------------------------
SYSTEM = ("You match figures to documents. You are given numbered figures taken from a finished file (each with the "
          "line it sits in) and the text of the source documents. For each figure, say where it comes from.\n"
          "status \"sourced\": the sources state this figure (any formatting, rounding or unit scale of the same value).\n"
          "status \"derived\": it is arithmetic on sourced figures (a total, a difference, a growth rate, a margin, a "
          "multiple) or an output of a model's own calculation, and the inputs are in the sources.\n"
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


def untraced(figs: list[dict], sources: list[tuple[str, str]], books=(), own=()) -> list[dict]:
    """The figures that no source gives in any currency sign, scale or rounding: the only ones the model has to look at. books: figures of
    the person's workbooks. own: figures of the workbooks of this chat: a document may rest on them, and the bare 4,900 of a row in
    thousands of euros is read with them as what it is."""
    from meshpool_harness.agent import sources as SRC
    theirs, chats = SRC.Held(sources, books), SRC.Held(sources, [*books, *own]) if own else None
    says = SRC.readings(own) if own else {}

    def held(f: dict, s) -> bool:
        if not str(f.get("file", "")).lower().endswith((".xlsx", ".xlsm")):
            return (chats or theirs).has(s)
        return theirs.has(s) or any(theirs.has(x) for x in says.get(round(s.n * (.01 if s.kind == "%" else 1), 6), ()))
    return [f for f in figs if any(not held(f, s) for s in f["nums"])]


def _worked_out(fig: dict, sources: list[tuple[str, str]]) -> bool:
    """Is each number no source states the difference, or the change in percent, of two numbers of one source: next
    to each other in a line, or in the same place of two rows (actual over plan)? "Q3 beat plan by $0.3 million" beside 5.3
    and 5.0 was called untraceable. Small whole numbers
    are left to the model: two numbers three apart are everywhere."""
    from meshpool_harness.agent import sources as SRC
    held = SRC.Held(sources)
    left = [n for n in fig["nums"] if not held.has(n)]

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


def blind_verify(figs: list[dict], sources: list[tuple[str, str]], chat=None, books=(), own=()) -> dict:
    """Pass 1. Returns {"status": "ok"|"not_verified"|"no_sources", "unsupported": [...], "why": str, "checked": n}.
    The model sees figures and sources only: never the reply, the request or the agent's reasoning. known: what the person wrote and
    what the workbook's formulas give; code looks there first, and a figure it finds is not sent."""
    if not figs:
        return {"status": "ok", "unsupported": [], "checked": 0, "why": ""}
    if all(name == "your messages" for name, _ in sources):   # nothing was given to trace a figure to
        return {"status": "no_sources", "unsupported": [], "checked": 0, "why": "no files to check against"}
    todo = untraced(figs, sources, books, own)
    if not todo:
        return {"status": "ok", "unsupported": [], "checked": len(figs), "why": ""}
    body = "\n".join(f"[{f['id']}] {f['where']}: {f['line']}" for f in todo[:40])
    docs = "\n\n".join(f"=== {n} ===\n{t[:30000]}" for n, t in sources)[:MAX_SOURCE_CHARS]
    try:
        raw = (chat or _chat)(SYSTEM, f"Figures:\n{body}\n\nSource documents:\n{docs}")
        data = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
        by_id = {f["id"]: f for f in todo}
        bad = []
        for it in data.get("items") or []:
            f = by_id.get(int(it.get("id", -1)))
            if f and str(it.get("status", "")).lower() == "unsupported" and not _worked_out(f, sources):
                bad.append(f)
        seen = {int(it.get("id", -1)) for it in data.get("items") or []}
        if not seen:
            raise ValueError("no items")
        fine = [f for it in data.get("items") or [] if str(it.get("status", "")).lower() == "assumption" and (f := by_id.get(int(it.get("id", -1))))]
        return {"status": "ok", "unsupported": bad, "accounted": [f["line"] for f in fine], "checked": len(figs), "why": ""}
    except Exception as e:  # noqa: BLE001 - out of credit, offline, bad reply: not verified, never blocked
        msg = str(e)
        why = "you are out of credit" if "QUOTA" in msg or "credit" in msg.lower() else "the check could not run"
        return {"status": "not_verified", "unsupported": [], "checked": 0, "why": why, "todo": len(todo)}


_SOURCING = re.compile(r"(?i)\b(all|every|each)\b[^.\n]{0,40}\b(figures?|numbers?|values?|inputs?)\b[^.\n]{0,60}"
                       r"\b(tie|tied|ties|sourced|traced|match(?:es|ed)?|verified|from your|come from|reconcile[sd]?)\b")


def _plainly(fig: dict) -> str:
    """A line of a finished file as somebody would say it: a sentence in quotation marks, a row of a table by its figure and its name."""
    line = " ".join(str(fig["line"]).split())
    if "|" not in line:
        return "\u201c" + (line if len(line) <= 110 else line[:107].rsplit(" ", 1)[0].rstrip(" ,;:(") + "...") + "\u201d"
    cells = [x for c in line.split("|") if (x := re.sub(r"\s*\[=.*?\]", "", c).strip())]
    name = next((c for c in cells if sum(x.isalpha() for x in c) >= 3), "")
    after = cells[cells.index(name) + 1:] if name else cells          # an account's number stands before its name, its amounts behind it
    lost = [str(x) for x in fig.get("nowhere") or ()]
    wanted = [c for c in after if c in lost] or lost or [c for c in after if any(x.isdigit() for x in c)]
    got = wanted[0] if wanted else ""
    if re.fullmatch(r"-?\d{5,}(?:\.\d+)?", got):
        got = f"{float(got):,.10g}" if "." in got else f"{int(got):,}"
    name = name if len(name) <= 60 else name[:57].rsplit(" ", 1)[0] + "..."
    return f"{got} ({name})" if got and name and got not in name else name or got


def compare_reply(res: dict, final: str, deliverable: str = "") -> str:
    """Pass 2. One plain sentence when a figure is not in the person's files (and what the reply said about it), or when that could not be
    looked at; "" when all is well. It is English: agent/voice.py says it as the reply speaks."""
    if res.get("status") == "not_verified" and res.get("todo"):
        return f"I could not compare the figures in {deliverable or 'the file'} with your files, so look at them before you use them."
    bad = res.get("unsupported") or []
    if not bad:
        return ""
    return ((f"Some figures in {bad[0]['file']} are not in your files" if len(bad) > 1 else f"One figure in {bad[0]['file']} is not in your files")
            + f", so make sure of them before you use it, for example {_plainly(bad[0])}."
            + (" It says above that they tie out, which is not right." if _SOURCING.search(final or "") else ""))


def _false_sources(rows: list[dict], given, openly=()) -> list[dict]:
    """The rows of a finished workbook that name a file of the person as their source, while that file, or the one cell they name in it, gives
    another figure: the worst of all, for it looks checked. {file, line, source, says}. openly: rows that call themselves an assumption. A file
    that was not read whole is not held against anybody, and neither is a row that shows a calculation beside its source."""
    from engines.review import claims as C
    from meshpool_harness.agent import sources as SRC
    out = []
    for r in rows:
        cells = [c.strip() for c in _typed_cells(r["line"]).split("|")]
        if len(cells) < 2 or not r["file"].lower().endswith(tuple(SRC.BOOKS)) or _OPENLY.search(r["line"]) or r["line"] in openly:
            continue
        for p in given.files:
            name = re.compile(r"(?<!\w)" + re.escape(p.stem) + r"(?:" + re.escape(p.suffix) + r")?(?!\w)", re.I)
            place = " ".join(c for c in cells if len(p.stem) >= 4 and name.search(c))
            line = " | ".join(c for c in cells if not name.search(c))
            nums = _stated(line)
            if not place or not nums or _stated(name.sub(" ", place)):
                continue
            text = read_text(p, 40000)
            if not SRC._read_whole(p, text) or len(text) >= 40000:
                continue
            only = SRC.Sources([(p.name, text, p)], True)
            cell = re.findall(r"(?<![\w:])([A-Z]{1,3})(\d{1,6})(?![\w:])", name.sub(" ", place))
            says = C.in_cell(only, name.sub(" ", place), *cell[0], nums) if len(cell) == 1 else None
            lost = C.stands_nowhere([{"line": line}], only) if says is None else []
            if says or lost and all(m.text.strip() in lost[0]["nowhere"] for m in nums):
                out.append(dict(r, line=line, nowhere=[m.text.strip() for m in nums], source=p.name + (", " + "".join(cell[0]) if says else ""), says=says or ""))
    return out


def _false_source_line(wrong: list[dict]) -> str:
    return " ".join(f"{x['file']} names {x['source']} as the source of {_plainly(x)}, but " + (f"that cell says {x['says']}." if x["says"] else "that file does not give it.")
                    for x in wrong[:2])


def _as_it_was(ds: list[Path], before, made=()) -> list[tuple[str, str]]:
    """The text of each of the person's files as it stood before this turn (a file the app made in this chat is not theirs): a figure
    the user's own deck already had is theirs (24 December
    2026: "6 figures in Board update.pptx could not be traced to your files" under an edit of their own chart's labels)."""
    import tempfile
    out = []
    for p in ds if before else []:
        if str(p.resolve()) in made:
            continue
        try:
            old = before(p)
            if old:
                with tempfile.TemporaryDirectory() as d:
                    q = Path(d) / p.name
                    q.write_bytes(old)
                    out.append((f"{p.name}, as the user gave it", read_text(q, 40000)))
        except Exception as e:  # noqa: BLE001 - without it the figures are looked up as before
            from meshpool_harness.core.swallowed import swallowed
            swallowed(e, "agent.honesty.as_it_was")
    return out


def verify_turn(root: Path, files, messages: list, final: str, chat=None, before=None, words=(), made=(), hand=(), since: float = 0.0, kept=()) -> dict:
    """Everything above for one turn: {"line": sentence or "", "result": pass-1 result, "figures": n}. `before(path)` gives a
    file's bytes from before the turn, or None. words, made, hand: the person's messages with their notes, the files the app made
    in this chat and what the person wrote into those (agent/sources.py). messages: the whole chat, for what it opened and read; since: when it began."""
    from meshpool_harness.agent import sources as SRC
    root = Path(root)
    ds = deliverables([f if Path(f).is_absolute() else root / f for f in files or []])
    if not ds:
        return {"line": "", "result": {"status": "ok"}, "figures": 0}
    named: list[dict] = []
    figs = figures(ds, named=named)
    given = SRC.listed(root, words, ds, made, web_pages(messages), hand, SRC.opened(messages, root), since, kept)
    if not given.whole:                                    # a figure may stand in what is not here: that it stands nowhere is said of none
        wrong = _false_sources([*named, *figs], given)
        return {"line": _false_source_line(wrong), "result": {"status": "partly_read", "false_sources": wrong}, "figures": len(figs)}
    chats = [p for p in dict.fromkeys([*ds, *(Path(m) for m in sorted(made))]) if p.suffix.lower() in SRC.BOOKS and p.is_file()][:4]
    res = blind_verify(figs, given.texts + _as_it_was(ds, before, made), chat,
                       SRC.book_figures([p for p in given.files if p.suffix.lower() in SRC.BOOKS]) if figs else (), SRC.book_figures(chats) if figs else ())
    if res.get("unsupported"):                             # the model could not place it; the figure book may (engines/sheets/book.py)
        from engines.review import claims as C
        given.items += [(name, text, None) for name, text in _as_it_was(ds, before, made)]
        res["unsupported"] = C.stands_nowhere([dict(f, line=_typed_cells(f["line"])) for f in res["unsupported"]], given,
                                               [_typed_cells(x) for x in (*(r["line"] for r in named if _OPENLY.search(r["line"])), *res.get("accounted", ()))])
    wrong = _false_sources([*named, *figs], given, res.get("accounted", ()))
    line = " ".join(x for x in (_false_source_line(wrong), compare_reply(res, final, ds[0].name)) if x)
    return {"line": line, "result": dict(res, false_sources=wrong), "figures": len(figs)}


# ---------- 2. claim to trace -----------------------------------------------------------------------------------------
_CLAIM = re.compile(r"(?i)\b(?:(?:i|we)(?:'ve| have)?\s+)?(?:checked|cross-checked|verified|confirmed|reconciled|tied|"
                    r"ties|tie|tie out|tied out|traced|sourced|validated|compared|matched?(?:es)?)\b[^.!?\n]*?"
                    r"\b(?:to|against|with|from|in|on|using)\b\s+(?:the |your |each |every )?(?P<what>[^.!?\n]{2,70})")
# "I checked ...", "Checked against ...", "All figures tie to ...": somebody says a check was made. "The rent is tied
# each year to the index in the annual report" says what the lease does.
_DID_CHECK = re.compile(r"(?i)^\W*(?:(?:also|then|yes|done)\W+)?(?:cross-)?(?:checked|verified|confirmed|reconciled|validated|compared|traced|tied|matched)\b|"
                        r"\b(?:i|we)(?:'ve|\u2019ve| have| also)?\s+(?:\w+\s+){0,2}(?:cross-)?(?:checked|verified|confirmed|reconciled|tied|traced|sourced|validated|compared|matched)\b|"
                        r"\b(?:figures?|numbers?|totals?|amounts?|values?|inputs?|everything|all of (?:it|them)|it all|sums?|balances?|results?|model|data|slides?|claims?)\b"
                        r"[^.,;]{0,30}\b(?:checked|verified|confirmed|reconciled?s?|ties?|tied|traced?s?|sourced|validated|match(?:es|ed)?)\b")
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
        if not m or not _DID_CHECK.search(s):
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


# The number is a wish, a question, another period or another company: it does not contradict the file
_NOT_A_STATEMENT = re.compile(
    r"(?i)\b(?:want|need|target\w*|goals?|aim\w*|plan\w*|budget\w*|forecast\w*|project(?:ed|ions?)|expect\w*|estimat\w*|assum\w*|"
    r"suppos\w*|if|would|could|should|might|scenario\w*|case|guidance|reach|hit|get to|competitors?|rivals?|peers?|industry|their|his|her|"
    r"compar\w*|versus|vs|last (?:year|quarter|month)|next (?:year|quarter|month)|previous\w*|prior|before|used to|by 20\d\d|"
    r"what|how|which)\b")
_YEAR = re.compile(r"(?<!\d)(?:19|20)\d\d(?!\d)")


def _statements(asked: str, sources: list[tuple[str, str]]) -> str:
    """The sentences that plainly say what a figure is, for a year the files are about."""
    years = {y for _, t in sources for y in _YEAR.findall(t)}
    out = []
    for s in re.split(r"(?<=[.!?;])\s+|\n+", asked):
        ys = set(_YEAR.findall(s))
        if not _NOT_A_STATEMENT.search(s) and not (ys and years and not ys & years):
            out.append(s)
    return "\n".join(out)


def conflicts(asked: str, sources: list[tuple[str, str]], tol: float = 0.005) -> list[dict]:
    """[{metric, said, sourced, raw_said, raw_source, file}] where the user's figure differs from every figure the
    sources give for the same metric by more than tol."""
    out = []
    asked = str(asked or "")
    if _OVERRIDE.search(asked):
        return out
    asked = _statements(asked, sources)
    for metric in _METRICS:
        said = _metric_values(asked, metric)
        if not said:
            continue
        for fname, text in sources:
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
    return ("\n\n[meshpool] A figure the user gave does not match their own file: " + bits + ". If both are about the same "
            "thing and period, use the figure from the file and say so in one plain line naming both, unless the user, "
            "told this, says to use theirs. If theirs is about something else, use it as they gave it.")


def conflict_line(cs: list[dict]) -> str:
    return " ".join(f"You said {c['metric'].upper() if len(c['metric']) < 7 else c['metric']} {c['said']}; {c['file']} "
                    f"says {c['sourced']}" + (f" on page {c['page']}" if c['page'] else "") + "."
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
