"""The files a chat made, so a later "make it shorter" goes into the same file and not into "Memo v2.docx" beside it.

A file is written over only when this chat made it, nobody has changed it since, the message asks for a change (not for
another file, a copy or a translation) and the new text is about the same thing. A file the person worked on in Word
is theirs: the new one is saved beside it. Kept in meshpool's home folder, so a restarted app still knows."""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from pathlib import Path

_LOCK = threading.Lock()
_MAX = 400
COPY = re.compile(
    r"\b(?:a |as a |separate |new |another )?cop(?:y|ies)\b|\bduplicate\b|\bkeep (?:the |my )?(?:original|old|first|current)|"
    r"\b(?:do not|don't|dont|without) (?:touch|change|changing|overwrit\w*|edit)\w* (?:the |my )?(?:original|old|first)|"
    r"\b(?:new|separate|second|another|alternative|different) (?:file|version|document|doc)\b|\bsave (?:it |this |that )?(?:\S+ ){0,4}?as\b|"
    r"\u0646\u0633\u062e\u0629|\u0627\u062d\u062a\u0641\u0638 \u0628|\u0645\u0644\u0641 (?:\u062c\u062f\u064a\u062f|\u0622\u062e\u0631|\u0627\u062e\u0631|\u0645\u0646\u0641\u0635\u0644)", re.I)
_NEW = re.compile(
    r"^\W*(?:(?:please|now|then|next|ok|okay|great|thanks|and|also|can you|could you|i need|i want|you to)[\s,]+)*"
    r"(?:(?:write|create|draft|make|prepare|build|generate|compose|do|give|produce)\s+(?:me\s+|us\s+)?"
    r"(?:an?|another|one more|two|three|\d+)|another|one more|an? (?:second|third|new|separate|fresh))\s|"
    r"^\W*(?:\u0627\u0644\u0622\u0646 |\u062b\u0645 |\u0645\u0646 \u0641\u0636\u0644\u0643 )?(?:\u0627\u0643\u062a\u0628|\u0627\u0639\u0645\u0644|\u0623\u0646\u0634\u0626|\u0627\u0646\u0634\u0626|\u062c\u0647\u0632|\u062d\u0636\u0631|\u0635\u0645\u0645) (?:\u0644\u064a )?(?!\u0627\u0644)", re.I)
_TEMPLATE = re.compile(r"\btemplates?\b|\u0642\u0627\u0644\u0628|\u0646\u0645\u0648\u0630\u062c", re.I)       # filled in, it is another document
_SUFFIX = re.compile(r"(?:\s*\([^)]*\)|[\s_.-]*(?:v(?:er(?:sion)?)?[\s_.-]*\d+|\d+|final|new|updated?|revised?|edited|edit|fixed|"
                     r"corrected|copy|draft|short(?:er|ened)?|long(?:er)?|improved|clean|latest)_?)+$", re.I)
_PLAIN = {"memo", "letter", "report", "proposal", "document", "note", "notes", "summary", "plan", "the", "and", "for", "with",
          "from", "about", "of", "to", "in", "on", "an", "file", "budget", "invoice", "contract", "agreement", "list",
          "\u0645\u0630\u0643\u0631\u0629", "\u062a\u0642\u0631\u064a\u0631", "\u062e\u0637\u0627\u0628", "\u0639\u0646", "\u0645\u0646", "\u0641\u064a", "\u0625\u0644\u0649", "\u0639\u0644\u0649"}


def _file() -> Path:
    from meshpool_harness import config
    return config.home() / "made_files.json"


def _load() -> list:
    try:
        v = json.loads(_file().read_text(encoding="utf-8"))
        return [x for x in v if isinstance(x, dict) and x.get("path")] if isinstance(v, list) else []
    except (OSError, ValueError):
        return []


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def note(path, chat: str, subject: str = "") -> None:
    """This chat wrote `path` just now."""
    try:
        p = Path(path).resolve()
        with _LOCK:
            old = _load()
            was = next((x for x in old if x["path"] == str(p) and x.get("chat") == chat), {})
            rows = [x for x in old if x["path"] != str(p)]
            sha = _sha(p)
            left = [x for x in was.get("shas") or [] if x != sha][-9:]       # Undo brings one of these back: still ours
            rows.append({"path": str(p), "chat": chat, "shas": [*left, sha], "about": (subject or was.get("about") or "")[:300],
                         "at": int(time.time())})
            f = _file()
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_name(f".{f.name}.{threading.get_ident()}")
            tmp.write_text(json.dumps(rows[-_MAX:], ensure_ascii=False), encoding="utf-8")
            tmp.replace(f)
    except Exception as e:  # noqa: BLE001 - not knowing a file only means a second one beside it
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "mine.note")


def untouched(path, chat: str) -> bool | None:
    """True: this chat made the file and it is as it left it. False: somebody changed it since. None: not this chat's."""
    try:
        p = Path(path).resolve()
        row = next((x for x in _load() if x["path"] == str(p) and x.get("chat") == chat), None)
        return None if row is None or not p.is_file() else _sha(p) in (row.get("shas") or [])
    except OSError:
        return None


def _stem(name: str) -> str:
    s = Path(name).stem
    return re.sub(r"[\W_]+", " ", _SUFFIX.sub("", s) or s).strip().casefold()


def _words(text: str) -> set:
    return {w.casefold() for w in re.findall(r"[^\W\d_]{2,}", text or "")} - _PLAIN


def same_document(a, b) -> bool:
    """"Proposal v2.docx", "Proposal final v3.docx" and "Proposal (edited).docx" are Proposal.docx under other names."""
    return Path(a).suffix.lower() == Path(b).suffix.lower() and _stem(str(a)) == _stem(str(b))


_PART = re.compile(r"\b(?:an?|another|one more|two|three|\d+)\s+(?:\w+\s+){0,2}?(?:changes?|corrections?|edits?|fix|tweaks?|tables?|charts?|"
                   r"rows?|columns?|sections?|paragraphs?|sentences?|lines?|pages?|titles?|headings?|comments?|footers?|"
                   r"headers?|sheets?|tabs?)\b", re.I)


def is_new(asked: str) -> bool:
    """The message asks for something new ("write a memo"), not for a change or a part of what is there ("make a small
    change", "add a table")."""
    m = _NEW.search(asked)
    part = _PART.search(asked, m.start()) if m else None
    return bool(m) and not (part and part.start() < m.end())


def latest(words) -> str:
    """The message a call is for, out of the last ones (engines/forge/units.latest_first): "make a copy" said two
    messages ago is about another change. A bare "yes" is read with the message before it."""
    from engines.forge.units import latest_of
    w = str(words or "")
    now = latest_of(w).strip()
    rest = w.split("\n\nEarlier messages:\n", 1)[1:]
    return now if len(now.split()) > 3 or not rest else now + "\n" + rest[0].split("\n\n", 1)[0]


def goes_in_place(path, output, asked: str) -> bool:
    """Whether an edit the model wanted in a copy belongs in the file itself: the person asked for a change and for no
    copy, and the copy is only the same document under a version's name."""
    asked = latest(asked)
    if not asked.strip() or COPY.search(asked) or is_new(asked) or _TEMPLATE.search(f"{Path(path).stem} {asked}"):
        return False
    if output and Path(str(output)).name.casefold() in asked.casefold():      # the name the person gave
        return False
    return not output or same_document(path, output)


def earlier(folder, name: str, chat: str, asked: str, about: str) -> tuple[Path | None, str]:
    """(the file of this chat that a new version of `name` replaces, "") or (None, why a second file is made)."""
    asked = latest(asked)
    if not asked or COPY.search(asked) or is_new(asked):
        return None, ""
    folder, ext = Path(folder), Path(name).suffix.lower()
    here = [x for x in _load() if x.get("chat") == chat and Path(x["path"]).suffix.lower() == ext
            and Path(x["path"]).parent == folder and Path(x["path"]).is_file()]
    same = [x for x in here if _stem(x["path"]) == _stem(name)]
    if not same:
        return None, ""
    row = same[-1]
    a, b = _words(row.get("about", "")), _words(about)
    if a and b and not a & b:                                   # another subject, or another language
        return None, ""
    p = Path(row["path"])
    if _sha(p) not in (row.get("shas") or []):
        return None, (f" {p.name} was changed by hand since you made it, so it was left as it is and this one was saved "
                      f"beside it. If the change was meant for {p.name}, make it there with edit_office_file; either way "
                      "say which file is which.")
    return p, ""
