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
    r"\b(?:do not|don't|don\u2019t|dont|without|never) (?:touch|chang|overwrit|edit|alter)\w* (?:the |my |this |that )?(?:original|old|first|file|document|doc)\b|"
    r"\bleave (?:it|(?:the |my )?(?:original|old|first|file|document|one)|mine|this one|that one)\b|\b(?:beside|alongside|elsewhere|as a draft)\b|"
    r"\b(?:new|separate|second|another|alternative|different) (?:file|version|document|doc)\b|\bsave (?:it |this |that )?(?:\S+ ){0,4}?as\b|"
    r"\u0646\u0633\u062e\u0629|\u0627\u062d\u062a\u0641\u0638 \u0628|\u0645\u0644\u0641 (?:\u062c\u062f\u064a\u062f|\u0622\u062e\u0631|\u0627\u062e\u0631|\u0645\u0646\u0641\u0635\u0644)|(?:\u0644\u0627|\u0628\u062f\u0648\u0646|\u062f\u0648\u0646) (?:\u062a?\u0644\u0645\u0633|\u062a\u063a\u064a\u064a\u0631|\u062a\u063a\u064a\u0631|\u062a\u0639\u062f\u064a\u0644|\u062a\u0639\u062f\u0644) (?:\u0627\u0644)?(?:\u0645\u0644\u0641|\u0623\u0635\u0644|\u0627\u0635\u0644|\u0642\u062f\u064a\u0645)", re.I)
# A change to what is there, said outright: "change the date", "the total is wrong", "\u063a\u064a\u0631 \u0627\u0644\u062a\u0627\u0631\u064a\u062e".
_CHANGE = re.compile(
    r"^\W*(?:(?:please|now|then|ok|okay|great|thanks|thank you|and|also|actually|sorry|just|hi|hello|can you|could you|will you|you to|i need|i want)[\s,.!]+)*"
    r"(?:chang|replac|fix|correct|updat|edit|renam|remov|delet|tak\w+ out|drop|add|insert|put(?! together)|set(?! up)|shorten|cut|trim|expand|"
    r"rewrit|reword|rephras|mov|swap|sort|format|bold|highlight|increas|decreas|rais|lower|mak\w+ (?:it|them|this|that|these|those|the (?:\w+ ){0,2}(?:title|heading|table|text|font|intro|paragraph|sentence|section|row|column|"
    r"header|footer|logo|picture|total))|use (?:our|my|the) (?:\w+ )?(?:logo|font|colou?r|picture|photo))\w*\b|"
    r"\b(?:is|are|looks?) wrong\b|\bshould (?:be|say|read)\b|\btypo\b|"
    r"^\W*(?:(?:\u0627\u0644\u0622\u0646|\u062b\u0645|\u0645\u0646 \u0641\u0636\u0644\u0643|\u0644\u0648 \u0633\u0645\u062d\u062a|\u0645\u0645\u0643\u0646)\s+)*(?:\u063a\u064a[\u0651]?\u0631|\u0639\u062f[\u0651]?\u0644|\u0635\u062d[\u0651]?\u062d|\u0627\u062d\u0630\u0641|\u0627\u0645\u0633\u062d|\u0634\u064a\u0644|[\u0623\u0627]\u0636\u0641|\u0627\u0633\u062a\u0628\u062f\u0644|\u0628\u062f[\u0651]?\u0644|\u062d\u062f[\u0651]?\u062b|\u0627\u062e\u062a\u0635\u0631|\u0627\u0646\u0642\u0644|\u0631\u062a\u0628|\u0636\u0639|\u062d\u0637|\u0627\u062c\u0639\u0644|\u062e\u0644[\u0651]?\u064a)", re.I | re.M)
# Anything that may ask for the file to stay as it is, or for one more. An edit the model wants in a copy then goes into one.
_DOUBT = re.compile(
    r"\bnot\b|n['\u2019]t\b|\b(?:dont|never|without|leave|keep|alone|original|untouched|draft|separate|beside|alongside|elsewhere|"
    r"another|version|what|would|if|show|preview|try|sample|example|next|save|both|based on|turn|into an?|roll|forward)\b|"
    r"\bfor (?:the |this |every |each )?(?:week|month|quarter|year|q[1-4]|(?:19|20)\d\d|january|february|march|april|may|june|july|august|september|october|november|december)\b|"
    r"\bnew (?:file|document|doc|workbook|letter|invoice|report|memo|contract|quote|offer|proposal|budget|one)\b|"
    r"(?:^|\s)(?:\u0648?\u0644\u0627|\u0648?\u0628\u062f\u0648\u0646|\u0648?\u062f\u0648\u0646|\u0648?\u0627\u062a\u0631\u0643|\u0648?\u0633\u064a\u0628|\u0644\u0648|\u0645\u0634|\u0628\u062c\u0627\u0646\u0628|\u062c\u062f\u064a\u062f|\u0622\u062e\u0631|\u0627\u062e\u0631|\u0627\u0644\u0642\u0627\u062f\u0645|\u0627\u0644\u062a\u0627\u0644\u064a)(?:\s|$)|\u0623\u0635\u0644|\u0627\u0644\u0627\u0635\u0644|\u0645\u0633\u0648\u062f", re.I)
_NEW = re.compile(
    r"^\W*(?:(?:please|now|then|next|ok|okay|great|thanks|and|also|can you|could you|i need|i want|you to)[\s,]+)*"
    r"(?:(?:write|create|draft|make|prepare|build|generate|compose|do|give|produce)\s+(?:me\s+|us\s+)?"
    r"(?:an?|another|one more|two|three|\d+)|another|one more|an? (?:second|third|new|separate|fresh))\s|"
    r"^\W*(?:\u0627\u0644\u0622\u0646 |\u062b\u0645 |\u0645\u0646 \u0641\u0636\u0644\u0643 )?(?:\u0627\u0643\u062a\u0628|\u0627\u0639\u0645\u0644|\u0623\u0646\u0634\u0626|\u0627\u0646\u0634\u0626|\u062c\u0647\u0632|\u062d\u0636\u0631|\u0635\u0645\u0645) (?:\u0644\u064a )?(?!\u0627\u0644)", re.I)
_TEMPLATE = re.compile(r"\btemplates?\b|\u0642\u0627\u0644\u0628|\u0646\u0645\u0648\u0630\u062c", re.I)       # filled in, it is another document
# What names one more version of the same document. A number, a year, a quarter or a person's name is another document
# ("Chapter 2", "Budget 2026", "Offer letter (Omar)").
_VERSION = (r"(?:v(?:er(?:sion)?)?[\s_.-]*\d+(?:\.\d+)?|final|new|updated?|revised?|edited|edit|fixed|corrected|amended|modified|"
            r"copy|draft|shorter|shortened|longer|improved|clean|latest)")
_SUFFIX = re.compile(rf"(?:\s*\(\s*{_VERSION}(?:[\s_.-]+{_VERSION})*\s*\)|[\s_.-]+{_VERSION}_?)+$", re.I)
_PICKED = re.compile(r"\b(?:v(?:er(?:sion)?)?[\s_.-]*\d+|final|new|copy|draft|clean|latest)\b", re.I)   # versions a person asks for by name
_SAME_FOR = re.compile(
    r"^\W*(?:(?:and|now|then|next|also|ok|okay|great|thanks|please|do|make|write|create|prepare|give me|i need)[\s,]+)*"
    r"(?:for\s|(?:the\s+)?(?:same|one|others?)\b(?! (?:change|edit|fix|correction))[^.?!\n]{0,30}\bfor\b(?!\s+(?:the |this |that )?(?:\w+ )?"
    r"(?:sections?|paragraphs?|tables?|titles?|headings?|rows?|columns?|pages?|intro\w*|footers?|headers?|lists?|charts?)\b))", re.I)
_MONTHS = {m: i % 12 for i, m in enumerate((
    "january february march april may june july august september october november december "
    "\u064a\u0646\u0627\u064a\u0631 \u0641\u0628\u0631\u0627\u064a\u0631 \u0645\u0627\u0631\u0633 \u0623\u0628\u0631\u064a\u0644 \u0645\u0627\u064a\u0648 \u064a\u0648\u0646\u064a\u0648 \u064a\u0648\u0644\u064a\u0648 \u0623\u063a\u0633\u0637\u0633 \u0633\u0628\u062a\u0645\u0628\u0631 \u0623\u0643\u062a\u0648\u0628\u0631 \u0646\u0648\u0641\u0645\u0628\u0631 \u062f\u064a\u0633\u0645\u0628\u0631").split())}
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


def _ask(asked: str) -> str:
    return hashlib.sha256(str(asked or "").strip().encode()).hexdigest()[:16] if str(asked or "").strip() else ""


def note(path, chat: str, subject: str = "", asked: str = "", title: str = "") -> None:
    """This chat wrote `path` just now, for the message `asked`."""
    try:
        p = Path(path).resolve()
        with _LOCK:
            old = _load()
            was = next((x for x in old if x["path"] == str(p) and x.get("chat") == chat), {})
            rows = [x for x in old if x["path"] != str(p)]
            sha = _sha(p)
            left = [x for x in was.get("shas") or [] if x != sha][-9:]       # Undo brings one of these back: still ours
            rows.append({"path": str(p), "chat": chat, "shas": [*left, sha], "about": (subject or was.get("about") or "")[:300],
                         "title": (title or was.get("title") or "")[:200], "ask": _ask(asked) or was.get("ask") or "",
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


def _marks(text: str) -> set:
    """What tells one document of a series from the next: its numbers and its month."""
    return {str(int(x)) for x in re.findall(r"\d+", text or "")} | {f"month {_MONTHS[w]}" for w in re.findall(
        r"[^\W\d_]+", (text or "").casefold()) if w in _MONTHS}


def same_document(a, b) -> bool:
    """"Proposal v2.docx", "Proposal final v3.docx" and "Proposal (edited).docx" are Proposal.docx under other names.
    "Budget 2026.xlsx" is not Budget 2025.xlsx."""
    return Path(a).suffix.lower() == Path(b).suffix.lower() and _stem(str(a)) == _stem(str(b))


def asked_by_name(path, name, asked: str) -> bool:
    """The version `name` adds to `path` is one the person spoke of: "give it to me as a draft", "call it v2"."""
    had = {m.group().casefold() for m in _PICKED.finditer(Path(path).stem.replace("_", " "))}
    said = re.sub(r"[\s_.-]+", "", asked.casefold())
    return any(re.sub(r"[\s_.-]+", "", w) in said if any(c.isdigit() for c in w) else re.search(rf"\b{w}\b", asked, re.I)
               for m in _PICKED.finditer(Path(str(name)).stem.replace("_", " ")) for w in [m.group().casefold()] if w not in had)


_PART = re.compile(r"\b(?:an?|another|one more|two|three|\d+)\s+(?:\w+\s+){0,2}?(?:changes?|corrections?|edits?|fix|tweaks?|tables?|charts?|"
                   r"rows?|columns?|sections?|paragraphs?|sentences?|lines?|pages?|titles?|headings?|comments?|footers?|"
                   r"headers?|sheets?|tabs?)\b", re.I)


def is_new(asked: str) -> bool:
    """The message asks for something new ("write a memo"), not for a change or a part of what is there ("make a small
    change", "add a table")."""
    if _SAME_FOR.search(asked):                                 # "now the same for Q2", "and for Omar"
        return True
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
    """Whether an edit the model wanted in a copy belongs in the file itself. Only when the message is plainly a change to
    it, nothing in it may ask for the file to stay as it is, and the copy is the same document under a version's name. In
    any doubt the model's copy is made: one file too many can be deleted, a changed original is the person's loss."""
    asked = latest(asked)
    if not _CHANGE.search(asked) or _DOUBT.search(asked) or COPY.search(asked) or is_new(asked) or \
            _TEMPLATE.search(f"{Path(path).stem} {asked}"):
        return False
    if output and Path(str(output)).name.casefold() in asked.casefold():      # the name the person gave
        return False
    return not output or same_document(path, output) and not asked_by_name(path, output, asked)


def earlier(folder, name: str, chat: str, asked: str, about: str, title: str = "") -> tuple[Path | None, str]:
    """(the file of this chat that a new version of `name` replaces, "") or (None, why a second file is made)."""
    ask, asked = _ask(asked), latest(asked)
    if not asked or COPY.search(asked) or is_new(asked):
        return None, ""
    folder, ext = Path(folder), Path(name).suffix.lower()
    same = [x for x in _load() if x.get("chat") == chat and same_document(x["path"], name)
            and Path(x["path"]).suffix.lower() == ext and Path(x["path"]).parent == folder and Path(x["path"]).is_file()
            and x.get("ask") != ask                             # two files for one message are two documents
            and not asked_by_name(x["path"], name, asked)]
    if not same:
        return None, ""
    row = same[-1]
    a, b = _words(row.get("about", "")), _words(about)
    if a and b and not a & b:                                   # another subject, or another language
        return None, ""
    if title and row.get("title") and _marks(row["title"]) != _marks(title) and not _CHANGE.search(asked):
        return None, ""                                         # the report of another year or quarter, under a plain name
    p = Path(row["path"])
    if _sha(p) not in (row.get("shas") or []):
        return None, (f" {p.name} was changed by hand since you made it, so it was left as it is and this one was saved "
                      f"beside it. If the change was meant for {p.name}, make it there with edit_office_file; either way "
                      "say which file is which.")
    return p, ""
