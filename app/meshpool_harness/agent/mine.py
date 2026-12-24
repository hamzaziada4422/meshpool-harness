"""The files a chat made, and whether a document made again under the same name takes the place of the earlier one.

Two texts and the facts decide, never what the words of the request seem to mean. A file the person brought or changed
is never replaced. One that this chat made is, when the new text is the old one changed: the same title, the same first
lines (who it is to, the subject), the same language, and most of the words in common. Else both stay, the new one
under a name that tells them apart. Either way one click makes it right (agent/twins.py).
Kept in meshpool's home folder, so a restarted app still knows."""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from difflib import SequenceMatcher
from pathlib import Path

_LOCK = threading.Lock()
_MAX, _TEXTS, _LONG = 400, 80, 8000                             # rows kept, how many of them with their text, its length
# What names one more version of the same document. A number, a year or a person's name is another document.
_VERSION = (r"(?:v(?:er(?:sion)?)?[\s_.-]*\d+(?:\.\d+)?|final|new|updated?|revised?|edited|edit|fixed|corrected|amended|modified|"
            r"copy|draft|shorter|shortened|longer|improved|clean|latest)")
_SUFFIX = re.compile(rf"(?:\s*\(\s*{_VERSION}(?:[\s_.-]+{_VERSION})*\s*\)|[\s_.-]+{_VERSION}_?)+$", re.I)
_DATE = re.compile(r"(?i)(?:jan|feb|mar|apr|may|june?|july?|aug|sept?|oct|nov|dec)[a-z]*|(?:mon|tues|wednes|thurs|fri|satur|sun)day|"
                   "\u064a\u0646\u0627\u064a\u0631|\u0641\u0628\u0631\u0627\u064a\u0631|\u0645\u0627\u0631\u0633|\u0623?\u0627?\u0628\u0631\u064a\u0644|\u0645\u0627\u064a\u0648|\u064a\u0648\u0646\u064a\u0648|\u064a\u0648\u0644\u064a\u0648|\u0623\u063a\u0633\u0637\u0633|\u0633\u0628\u062a\u0645\u0628\u0631|\u0623\u0643\u062a\u0648\u0628\u0631|\u0646\u0648\u0641\u0645\u0628\u0631|\u062f\u064a\u0633\u0645\u0628\u0631")
_NUMBER = re.compile(r"(?i)\b(?:no|number)\b|[#\u2116]|\u0631\u0642\u0645")                 # "Invoice no. 14" is not no. 15
_WORD = re.compile(r"[^\W_]+(?:['\u2019-][^\W_]+)*")


def _file() -> Path:
    from meshpool_harness import config
    return config.home() / "made_files.json"


_READ: dict = {}                                                # the file as last read: a page asks at every update


def _load() -> list:
    try:
        f = _file()
        st = f.stat()
        if _READ.get("at") != (key := (str(f), st.st_mtime_ns, st.st_size, st.st_ino)):
            v = json.loads(f.read_text(encoding="utf-8"))
            _READ.update(at=key, rows=[x for x in v if isinstance(x, dict) and x.get("path")] if isinstance(v, list) else [])
        return [dict(x) for x in _READ["rows"]]
    except (OSError, ValueError):
        return []


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def sha1(path) -> str:
    """The name Undo keeps a file's content under (checkpoints.py)."""
    try:
        return hashlib.sha1(Path(path).read_bytes()).hexdigest()
    except OSError:
        return ""


def _ask(asked: str) -> str:
    return hashlib.sha256(str(asked or "").strip().encode()).hexdigest()[:16] if str(asked or "").strip() else ""


def rows(chat: str) -> list:
    return [x for x in _load() if x.get("chat") == chat]


def row(path, chat: str) -> dict:
    p = str(Path(path).resolve())
    return next((x for x in rows(chat) if x["path"] == p), {})


def as_left(path, x: dict) -> bool:
    """The file still is what this chat wrote last."""
    try:
        return _sha(Path(path)) == x["shas"][-1]
    except (OSError, KeyError, IndexError):
        return False


def note(path, chat: str, text: str = "", asked: str = "", title: str = "", was: str = "", of: str = "") -> None:
    """This chat wrote `path` just now, for the message `asked`. `was`: the content it took the place of (sha1); `of`:
    the earlier file it was put beside."""
    try:
        p = Path(path).resolve()
        with _LOCK:
            old, had = _load(), row(p, chat)
            sha, ask = _sha(p), _ask(asked)
            if ask and ask == had.get("ask"):                   # put right within one message: what was there before it counts
                was, of = had.get("was") or was, had.get("of") or of
            keep = [x for x in old if x["path"] != str(p)]
            left = [x for x in had.get("shas") or [] if x != sha][-9:]       # Undo brings one of these back: still ours
            keep.append({"path": str(p), "chat": chat, "shas": [*left, sha], "text": str(text or "")[:_LONG], "title": (title or had.get("title") or "")[:200],
                         "ask": ask, "at": int(time.time()), "was": was, "of": str(of or "")})
            for x in keep[:-_TEXTS]:
                x.pop("text", None)
            f = _file()
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_name(f".{f.name}.{threading.get_ident()}")
            tmp.write_text(json.dumps(keep[-_MAX:], ensure_ascii=False), encoding="utf-8")
            tmp.replace(f)
    except Exception as e:  # noqa: BLE001 - not knowing a file only means a second one beside it
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "mine.note")


def untouched(path, chat: str) -> bool | None:
    """True: this chat made the file and it is as it left it. False: somebody changed it since. None: not this chat's."""
    try:
        r, p = row(path, chat), Path(path)
        return None if not r or not p.is_file() else _sha(p) in (r.get("shas") or [])
    except OSError:
        return None


def text_of(path, chat: str = "") -> str:
    """What the file says: the text this chat made it from, or read from the file when it was changed since."""
    r = row(path, chat) if chat else {}
    if r.get("text") and as_left(path, r):
        return r["text"]
    from meshpool_harness import docread
    try:
        return str(docread.extract(Path(path))).removeprefix(f"# {Path(path).name}").strip()[:_LONG]
    except Exception:  # noqa: BLE001 - it cannot be read: then nothing takes its place
        return ""


def _stem(name: str, ext: bool = True) -> str:
    """The name without its version; `ext`: a file name, not a title."""
    s = Path(name).stem if ext else name
    return re.sub(r"[\W_]+", " ", _SUFFIX.sub("", s) or s).strip().casefold()


def same_document(a, b) -> bool:
    """"Proposal v2.docx", "Proposal final v3.docx" and "Proposal (edited).docx" are Proposal.docx under other names.
    "Budget 2026.xlsx" is not Budget 2025.xlsx."""
    return Path(a).suffix.lower() == Path(b).suffix.lower() and _stem(str(a)) == _stem(str(b))


def named(name, asked: str, path="") -> bool:
    """The person typed this file name, or what it adds to the name of `path` ("call it v2")."""
    from engines.forge.units import latest_of
    said, stem = latest_of(asked).casefold(), Path(str(name)).stem.casefold()
    more = " ".join(re.findall(r"\w+", stem.removeprefix(Path(path).stem.casefold()))) if path else ""
    return bool(stem) and (Path(str(name)).name.casefold() in said or bool(more) and more in " ".join(re.findall(r"\w+", said)))


def may_replace(path, output, asked: str, chat: str) -> bool:
    """A copy the model wants of a file this chat made may be that file itself, made again under another version's name:
    not when the person typed that name. The two texts then decide (compare)."""
    return bool(chat) and untouched(path, chat) is True and (
        not output or same_document(path, output) and not named(output, asked, path))


# ---- is the new text the old one, changed? --------------------------------------------------------------------------
def _key(w: str) -> str:
    """A word without what a language puts on it: "closed" and "closes", "\u0644\u0639\u0645\u0631" and "\u0639\u0645\u0631"."""
    w = re.sub("[\u064b-\u0652\u0640]", "", w.casefold()).translate(str.maketrans("\u0623\u0625\u0622\u0629\u0649", "\u0627\u0627\u0627\u0647\u064a"))
    if "\u0600" <= w[:1] <= "\u06ff":
        return re.sub("^(?:\u0648|\u0641)?(?:\u0628\u0627\u0644|\u0644\u0644|\u0643\u0627\u0644|\u0627\u0644|\u0644|\u0628)?(?=\\w{3})", "", w)
    return re.sub(r"['\u2019]s$", "", w)[:6]


def _keys(text: str) -> set:
    return {_key(w) for w in _WORD.findall(text)}


def _telling(w: str) -> bool:
    """The word can say whom or what a text is about: no plain number, no small word."""
    return not re.fullmatch(r"[\d-]+", w) or bool(re.fullmatch(r"(?:19|20)\d\d", w)) if w[:1].isdigit() else (
        w[:1].isupper() or len(w) > (2 if "\u0600" <= w[:1] <= "\u06ff" else 3))


def _opening(text: str, title: str) -> tuple[list, str]:
    """(the first lines: the greeting, "To: ...", a table of names and dates; the first paragraph under them)."""
    lines, top = [], True
    for raw in text.splitlines():
        s = re.sub(r"[*_`]+|<[^>]*>", " ", raw).strip()
        if not re.search(r"\w", s):
            continue
        s, head = s.strip("| >"), re.match(r"#{1,6}\s", s)
        if head and top and _keys(s) == _keys(title) or top and _keys(s) == _keys(title):
            top = False
            continue
        if head or len(lines) > 6 or re.match(r"[-+\u2022]\s|\d+[.)]\s", s):
            return lines, ""
        top = False
        end = r"$^" if raw.lstrip().startswith("|") else r"(?:[,\u060c!;]|(?<=\w{3})(?<!Mrs)\.)\s+"
        first, _, rest = re.sub(end, "\n", s, count=1).partition("\n")
        if len(_WORD.findall(first)) <= 4 and (rest or s[-1] in ",\u060c.!:"):
            lines.append(first)
            if rest:
                return lines, rest
        elif len(_WORD.findall(s)) > 12 or s[-1] in ".!?\u061f":
            return lines, s
        else:
            lines.append(s)
    return lines, ""


def _swapped(old: list, new: list, known: set, there: set) -> list:
    """The words of the new first lines that stand where others stood: "Dear Sara" is now "Dear Omar"."""
    def words(rows, others, seen):
        near, out = _keys("\n".join(others)), []
        for r in rows:
            ws = _WORD.findall(r)
            day = any(w.isdigit() for w in ws) and any(_DATE.fullmatch(w) for w in ws)                     # a date can be corrected
            for n, w in enumerate(ws):               # the first word is "Dear" or "To", unless it is a name by itself
                tells = _NUMBER.search(r) if w.isdigit() else _telling(w) and not (day and _DATE.fullmatch(w))
                if tells and (n or len(ws) == 1) and _key(w) not in (near if len(ws) <= 4 else seen):
                    out.append(w)
        return out
    return words(new, old, known) if words(old, new, there) else []


def _names(text: str) -> list:
    """Words with a capital that do not begin a sentence, and are no date."""
    return [m.group() for m in _WORD.finditer(text) if m.group()[0].isupper() and re.search(r"(?:[^\s.!?:]|\b[A-Z][a-z]{1,2}\.)[ \t]+$", text[:m.start()])
            and not _DATE.fullmatch(m.group())]


def _renamed(old: str, new: str, known: set, there: set, asked: str) -> list:
    """The names at the top of the new text that no line of the old one has, when names of the old top are gone: Omar for
    Sara. Where letters have no capitals, and for one that begins a sentence, a name is a word that stands in the place of
    another, and the person wrote one of the two."""
    from engines.forge.units import latest_of
    was, now, said, all_said = _names(old), _names(new), _keys(latest_of(asked)), _keys(asked)
    came = [w for w in now if _key(w) not in known]
    if came and any(_key(w) not in there for w in was):
        return came
    if was and now and _key(was[0]) != _key(now[0]) and _key(now[0]) in said:            # both are in both: who comes first?
        return now[:1]
    a, b, out = _WORD.findall(old), _WORD.findall(new), []
    for op, i, j, k, m in SequenceMatcher(None, [_key(x) for x in a], [_key(x) for x in b], autojunk=False).get_opcodes():
        gone = [x for x in a[i:j] if _telling(x) and (j - i == m - k == 1 or _key(x) not in there)] if op == "replace" else []
        for w in b[k:m] if gone else []:
            told = _key(w) in (said if j - i == m - k == 1 else said - known) or _key(w) not in known and any(
                _key(x) in all_said and not re.match("[a-z]", x) for x in gone)
            if told and _telling(w) and not w.isdigit() and not _DATE.fullmatch(w) and not re.match("[a-z]|Please$", w):
                out.append(w)
    return out


def _arabic(text: str) -> float:
    letters = [c for c in text if c.isalpha()]
    return sum("\u0600" <= c <= "\u06ff" for c in letters) / max(1, len(letters))


def compare(old: str, new: str, titles=None, asked: str = "", at_once: bool = False) -> tuple[bool, str]:
    """(the new text is the old one changed, what tells the two apart, for a name). `at_once`: both were written for one
    message; then a short and a long one are two documents."""
    if titles is None:
        titles = [m.group(1) if (m := re.search(r"(?m)^#{1,3}[ \t]+(.+)$", t)) else "" for t in (old, new)]
    known, there = _keys(old + " " + titles[0]), _keys(new + " " + titles[1])
    if abs(_arabic(old) - _arabic(new)) > 0.5:
        return False, "Arabic" if _arabic(new) > 0.5 else titles[1]
    if all(titles) and _stem(titles[0], False) != _stem(titles[1], False):
        had = _keys(titles[0])
        return False, " ".join([w for w in _WORD.findall(titles[1]) if _key(w) not in had and (_telling(w) or w.isdigit())][:4])
    (la, pa), (lb, pb) = _opening(old, titles[0]), _opening(new, titles[1])
    top = "\n".join([*lb, pb])
    names = _swapped(la, lb, known, there) or _renamed("\n".join([*la, pa]), top, known, there, asked)
    if names:
        full = re.search(rf"\b([A-Z]\w{{3,}}) {re.escape(names[0])}\b", top)               # "Karim Nabil"
        if full and _key(full.group(1)) not in known:
            names = [full.group(1), *names]
        return False, " ".join([w for w in names if len(w) > 3 or w.isupper() or not re.match("[A-Za-z]", w)][:2] or names[:1])
    a, b = ({_key(w) for w in _WORD.findall(t) if len(w) > (2 if "\u0600" <= w[0] <= "\u06ff" else 3)} for t in (old, new))
    both = len(a & b)
    return bool(both) and both >= 0.5 * (max if at_once else min)(len(a), len(b)), ""


def earlier(folder, name: str, ext: str, chat: str, asked: str, text: str, title: str = "") -> tuple[Path | None, dict | None, str]:
    """(the file of this chat whose place the new text takes, the one it is put beside, what tells the two apart).
    `name` is "" when the model gave none: then the title finds the file."""
    folder, ask, found = Path(folder), _ask(asked), []
    mine = [x for x in rows(chat) if Path(x["path"]).parent == folder and Path(x["path"]).is_file()]
    for x in mine:
        p = Path(x["path"])
        if not name:
            found += [x] * bool(p.suffix.lower() == ext and title and _stem(x.get("title") or "", False) == _stem(title, False))
            continue
        other = p.name.casefold() != name.casefold()         # "save it as Memo v2", or "Bio shorter" and "Bio longer" for one message
        twins = ask and x.get("ask") == ask and all(_SUFFIX.search(Path(n).stem) for n in (p.name, name))
        if same_document(p, name) and not (other and (twins or named(name, asked, p))):
            found.append(x)
    beside = {x["path"] for x in found}
    found += [x for x in mine if x.get("of") in beside and x["path"] not in beside and Path(x["path"]).suffix.lower() == ext]
    best = None
    for x in found:
        p = Path(x["path"])
        same, tag = compare(text_of(p, chat), text, (x.get("title") or "", title), asked, bool(ask) and x.get("ask") == ask)
        rank = (same, p.name.casefold() == name.casefold(), x.get("at") or 0)
        if best is None or rank > best[0]:
            best = rank, p, x, tag
    if best is None:
        return None, None, ""
    (same, _, _), p, x, tag = best
    if same and _sha(p) in (x.get("shas") or []):
        return p, None, ""
    return None, {"path": str(p), "same": same}, tag
