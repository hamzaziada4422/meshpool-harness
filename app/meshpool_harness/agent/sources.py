"""What a figure may rest on, in one list: the person's messages, the files they attached (kept outside the chat's folder), the files in the
folder that the app did not make itself, and the web pages read this turn. Every check that asks "where does this come from" reads this list.

Whether a written figure is one of theirs is asked of the figure book (engines/sheets): it knows that 350.077 on a sheet in thousands of
pounds is the £350,000 of a memo. There is no second way of comparing figures here."""
from __future__ import annotations

import re
import tempfile
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from meshpool_harness.core.swallowed import swallowed

# "'Costs.xlsx' (9 KB). It is saved at: /x/Costs.xlsx." (attach_notes.note)
SAVED = re.compile(r"'([^'\n]+)'[^\n]*?saved at:\s*([^\n]+?)(?:\]|\. (?:It|Its|Read|Use)\b)([^\u200b]*)")
_NAMED = re.compile(r"(?m)^Attached files \(in [^)\n]*\): (.+)$")
MAX_CHARS = 90_000
BOOKS = (".xlsx", ".xlsm")


@dataclass
class Sources:
    items: list = field(default_factory=list)              # (name, text, the file or None), the person's messages first
    whole: bool = True                                     # nothing the chat was given or has opened was left out, cut or without a text that can be read

    @property
    def texts(self) -> list:
        return [(name, text) for name, text, _ in self.items]

    @property
    def files(self) -> list:
        return [p for *_, p in self.items if p is not None]

    def without(self, paths) -> "Sources":
        """The list without the files that are being checked: a file written by a route that Undo does not see is no witness for itself."""
        gone = {str(Path(p).resolve()) for p in paths}
        return Sources([x for x in self.items if x[2] is None or str(x[2].resolve()) not in gone], self.whole)


def attached(text: str, root=None) -> list[Path]:
    """The files that came with a message, by the note the app writes for each and by the line that names them."""
    return _there(_named_in(text), root)[0]


def _named_in(text: str) -> list[str]:
    t = str(text or "")
    return [m.group(2).strip() for m in SAVED.finditer(t)] + [n for ln in _NAMED.findall(t) for n in re.findall(r"(?:^|, )(.+?\.\w{2,5})(?=, |$)", ln.strip())]


def _there(names, root) -> tuple[list[Path], bool]:
    """(the files of these names, is one of them gone?)"""
    out, gone = [], False
    for n in names:
        try:
            p = Path(n).expanduser()
            p = p if p.is_absolute() else Path(root or ".") / p
            if not p.is_file():
                gone = True
            elif p not in out:
                out.append(p)
        except (OSError, RuntimeError):
            gone = True
    return out, gone


def opened(messages, root) -> list[Path]:
    """The files that the steps of this chat opened, wherever they lie: by the path a tool was given, and by the names in a command, also when
    it puts the folder before them ("u + 'October.xlsx'")."""
    from meshpool_harness.agent import honesty as H
    ends = tuple(H.SOURCE_EXT)
    out: dict[Path, None] = {}
    for _, args, _ in H._calls(messages):
        for v in _strings(args):
            bits = [v] if "\n" not in v and len(v) < 1000 else []
            bits += [x for q in re.findall(r"\"([^\"\n]{1,400})\"|'([^'\n]{1,400})'", v) for x in q if x] + re.findall(r"[^\s'\"=()]{1,400}", v)
            names = [b for b in dict.fromkeys(bits) if b.lower().endswith(ends)][:60]
            folders = [Path(root), *(Path(b).expanduser() for b in dict.fromkeys(bits) if b[:1] in "/~" and "/" in b[1:] + b[:1])][:40] if names else []
            for n in names:
                for folder in folders:
                    try:
                        p = folder / Path(n).expanduser()
                        if p.is_file():
                            out[p.resolve()] = None
                            break
                    except (OSError, RuntimeError, ValueError):
                        continue
    return list(out)


def kept(chat: str) -> list[Path]:
    """Every file that was dropped into this chat, also with a message that is no longer kept."""
    from meshpool_harness import config as C
    try:
        return sorted(p for p in (C.runs_dir() / "_uploads" / f"chat-{chat}").iterdir() if p.is_file() and p.name[:1] != ".") if chat else []
    except OSError:
        return []


# what docread writes itself where it left something out
_PARTLY = re.compile(r"(?m)^\[(?:\.\.\. cut at|only the first|No text read from)|have no text layer|^No text layer and no|^Only the first \d+ pages|\(scanned, not read")
_ROWS = re.compile(r"(?m)^\[first \d[\d,]*(?: of \d[\d,]*)? rows")


def _read_whole(p: Path, text: str) -> bool:
    """Does this text hold all that the file says? The figures of a workbook are read from its cells, however many rows the text shows."""
    from meshpool_harness import docread as D
    return bool(text.strip()) and not text.startswith(D._NOT_CACHED) and type(text).__name__ != "Unread" and not _PARTLY.search(text) \
        and (p.suffix.lower() in BOOKS or not _ROWS.search(text))


def _strings(v) -> list[str]:
    if isinstance(v, str):
        return [v]
    return [s for x in (v.values() if isinstance(v, dict) else v if isinstance(v, list) else ()) for s in _strings(x)]


def own_words(text: str) -> str:
    """A message as the person typed it, without the app's hidden notes and the line that names the files."""
    return _NAMED.sub(" ", str(text or "").split("\u200b", 1)[0]).strip()


def made_here(cp) -> set[str]:
    """The files that this chat's own turns brought into the folder, from its Undo record: there was none before the first turn that wrote it."""
    first: dict = {}
    try:
        for t in cp._load()["turns"] if cp is not None else []:
            for rel, was in cp._pre_post(t, live=True)[0].items():
                first.setdefault(rel, was)
        return {str((Path(cp.root) / rel).resolve()) for rel, was in first.items() if was is None}
    except Exception as e:  # noqa: BLE001 - without the record every file counts as the person's, as before
        swallowed(e, "agent.sources.made_here")
        return set()


def by_hand(cp) -> list[tuple[str, str]]:
    """(name, lines) that the person wrote themselves in files the app made: what a file held at the start of a turn and not at the end of
    the turn before it, by the same record."""
    out: dict = defaultdict(list)
    last: dict = {}
    try:
        from meshpool_harness import checkpoints as CP
        made = made_here(cp)
        for t in cp._load()["turns"] if cp is not None else []:
            pre, post = cp._pre_post(t, live=True)
            for rel, v in pre.items():
                was = last.get(rel)
                if v and was and v != was and str((Path(cp.root) / rel).resolve()) in made and CP._stored(v) and CP._stored(was):
                    old = set(_text_of(cp._get(CP._sha(was)), rel).splitlines())
                    out[Path(rel).name] += [x for x in _text_of(cp._get(CP._sha(v)), rel).splitlines() if x not in old]
            last.update(post)
    except Exception as e:  # noqa: BLE001 - without the record nothing is known to be theirs
        swallowed(e, "agent.sources.by_hand")
    return [(name, "\n".join(lines)) for name, lines in out.items() if lines]


def _text_of(data: bytes, rel: str) -> str:
    from meshpool_harness.agent import honesty as H
    with tempfile.TemporaryDirectory(prefix="mp_was_") as d:
        q = Path(d) / Path(rel).name
        q.write_bytes(data)
        return H.read_text(q, 40000)


def listed(root, words=(), skip=(), made=(), pages=(), hand=(), opened=(), since: float = 0.0, kept=()) -> Sources:
    """words: the person's messages as they were sent, with their notes. skip: the files that are being checked. made: what the app made in
    this chat (made_here). pages: (name, text) of what was read from the web.
    hand: (name, text) that the person wrote into the app's files (by_hand). opened: the files that steps of the chat opened (opened). One
    outside the folder that was written since the chat began (since) may be the app's own: it proves nothing, and it may hold what is looked for.
    kept: the files that were dropped into the chat (kept)."""
    from meshpool_harness.agent import honesty as H
    root = Path(root)
    out, used = Sources(), 0
    said = "\n".join(t for w in words if (t := own_words(w)))
    if said:
        out.items.append(("your messages", said[:MAX_CHARS], None))
    skip_names, made = {Path(p).name for p in skip}, set(made)
    files = []
    for w in words:
        found, gone = _there(_named_in(w), root)
        files += found
        out.whole = out.whole and not gone
    files += kept
    skipped = {str(Path(p).resolve()) for p in skip}
    for p in opened:
        key = str(p.resolve())
        if key in made or key in skipped or p in files:
            continue
        if root.resolve() not in p.resolve().parents and since and p.stat().st_mtime >= since:
            out.whole = False
        else:
            files.append(p)
    files += [p for p in H._candidates(root) if p.name not in skip_names and str(p.resolve()) not in made]
    seen = set()
    for p in files:
        key = str(p.resolve())
        if key in seen:
            continue
        seen.add(key)
        if len(seen) > 24:
            out.whole = False
            break
        t = H.read_text(p, 40000)
        out.whole = out.whole and _read_whole(p, t) and len(t) < 40000 and used < MAX_CHARS
        if t.strip() and used < MAX_CHARS:
            out.items.append((p.name, t, p))
            used += len(t)
    out.items += [(name, text[:15000], None) for name, text in hand]
    for name, text in pages:
        if text.strip() and used < MAX_CHARS:
            out.items.append((name, text[:15000], None))
            used += min(len(text), 15000)
        out.whole = out.whole and len(text) <= 15000 and used < MAX_CHARS
    return out


def _figure(value: float, unit: str, places: int, **more) -> dict:
    return {"id": "", "file": "", "name": "", "case": "", "date": "", "sheet": "", "cell": "", "value": value, "unit": unit, "format": "0." + "0" * places if places else "0", **more}


def _written(text: str) -> list[dict]:
    """The figures a text states, as figures of a book: what they are worth and how finely they were given."""
    from engines.sheets import said as S, units as U
    out = []
    for s in S.mentions(text):
        if s.kind == "money" or s.kind == "num":
            out.append(_figure(s.n, U.make(s.cur, s.scale) if s.kind == "money" else "", s.places))
        else:
            out.append(_figure(s.n / 100 if s.kind == "%" else s.n, s.kind, s.places))
    return out


def book_figures(paths) -> list[dict]:
    """The figures of these workbooks (engines/sheets/book.py). A number without a name of its own is in no book, and still stands in the file."""
    from engines.sheets import book as B
    from meshpool_harness import xl_open
    out = []
    for p in paths:
        try:
            figs = B.build(p)
            have = {(f["sheet"], f["cell"]) for f in figs}
            wb = xl_open.open_rows(p, data_only=True)
            try:
                for ws in wb.worksheets:
                    for r, row in enumerate(ws.iter_rows(values_only=True), 1):
                        for c, v in enumerate(row, 1):
                            if isinstance(v, (int, float)) and not isinstance(v, bool) and (ws.title, f"{B._col(c)}{r}") not in have:
                                figs.append(_figure(float(v), "", 2, sheet=ws.title, cell=f"{B._col(c)}{r}", file=Path(p).name))
            finally:
                wb.close()
            out += figs
        except Exception as e:  # noqa: BLE001 - an unreadable workbook gives no figures to compare with
            swallowed(e, "agent.sources.book_figures")
    return out


def _words_of(rows: str) -> str:
    """The rows of a workbook without the cells that are a number alone: the figure book has those, with their unit."""
    from engines.sheets import said as S
    return "\n".join(" | ".join(c for c in row.split("|") if S.value(c.split("[=")[0]) is None) for row in rows.splitlines())


class Held:
    """Is a written figure one that these texts and workbooks give, in any currency sign, scale or rounding?"""

    def __init__(self, texts=(), figures=()):
        from engines.sheets import said as S
        # a cell without a unit that holds 0.473 or 47.3 may be the 47.3% of a memo
        shares = [{**f, "unit": "%", "value": f["value"] / (1 if abs(f["value"]) < 1.5 else 100)} for f in figures if not f["unit"] and f["value"] != int(f["value"])]
        read = {f["file"] for f in figures if f["file"]}
        self.all = S.Index([*figures, *shares, *(f for name, t in texts for f in _written(_words_of(t) if name in read else t))])

    def has(self, s) -> bool:
        return bool(self.all.fits(s))


def readings(figures) -> dict:
    """{the bare number of a cell: what it says with its unit}: 4900 in a row in thousands of euros is "\u20ac4,900k"."""
    from engines.sheets import book as B, said as S
    out = defaultdict(list)
    for f in figures:
        if f["unit"]:
            for s in S.mentions(B.show(f))[:1]:
                out[round(abs(f["value"]), 6)].append(s)
    return out
