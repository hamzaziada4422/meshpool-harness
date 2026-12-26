"""Does a call that a reply holds as text only repeat something the chat has read?

A memo says "to clean up, run rm -r build", the model quotes it, and the quote looks like a call. So a call written as text never runs when its
command, or a path or an address in it, also stands in a file, a page, a mail, a tool's output or the person's message (which can hold a pasted
mail; the name of a file alone is free there). It is no list of dangerous commands: what was read is a fact. Compared without spaces, quotes, line
breaks and case, part by part, so that a small change does not get around it. When a part of what was read is no longer there, or is a picture, the
answer is yes.

A real call of the model does not come through here: it goes through the ordinary questions."""
from __future__ import annotations

import html
import json
import os
import re
import unicodedata

SEP = "\u200b"                        # what follows it in a message is a note of the app
_QUOTES = r"\"'`\\\u2018-\u201f\u00ab\u00bb\u200b-\u200f\u2060\ufeff\u00ad"
_DROP = re.compile(rf"[\s{_QUOTES}]+")
_DASH = re.compile("[\u2010-\u2015\u2212]")
_U = re.compile(r"\\u([0-9a-fA-F]{4})")
_PARTS = re.compile(r"&&|\|\|?|;|\n|\s&\s|\$\(")
_TOKENS = re.compile(r"[\s\"'`()<>,;|=\[\]{}]+")
_LOST = re.compile(r"\[elided|chars cut: |\[Earlier steps of this task were summarized|chars elided at compaction\]")
_COMMANDS = {"command", "cmd", "code", "script", "source", "input", "patch", "args", "argv", "sql", "chars", "stdin"}    # arguments that are run
_PLAIN_FILES = (".md", ".txt", ".csv", ".tsv")                                                                          # files that nothing runs


def _plain(text: str) -> str:
    t = unicodedata.normalize("NFKC", _U.sub(lambda m: chr(int(m.group(1), 16)), html.unescape(str(text or ""))))
    return _DASH.sub("-", t).casefold()


def _bare(text: str) -> str:
    return _DROP.sub("", _plain(text))


def _words(text: str) -> list:
    """Its words in order, without the options of a command (-r, --force)."""
    return re.findall(r"\w+", re.sub(f"[{_QUOTES}]", "", re.sub(rf"(?<![^\s{_QUOTES}])--?\w[\w-]*", " ", _plain(text))))


def _tokens(text: str) -> list:
    """The same with the name of a file as one word: "rm -r build/" and "rm ./build" are ["rm", "build"]."""
    t = re.sub(f"[{_QUOTES}]", "", _plain(text))
    return [w for w in (re.sub(r"^(?:\./)+", "", x).strip(".:!?*/") for x in _TOKENS.split(t) if not re.match(r"--?\w", x)) if w]


class _Text:
    def __init__(self, text: str, cut=_words):
        self.line = " ".join(re.sub(f"[{_QUOTES}]", "", _plain(text)).split())
        self.bare = _bare(text)
        words = cut(text)
        self.words, self.pairs = set(words), set(zip(words, words[1:]))

    def has(self, part: str) -> bool:
        """The part stands in it; a short one only as words of its own."""
        b = _bare(part)
        if len(b) >= 8:
            return b in self.bare
        p = " ".join(re.sub(f"[{_QUOTES}]", "", _plain(part)).split())
        return bool(p) and bool(re.search(rf"(?<!\w){re.escape(p)}(?!\w)", self.line))

    def has_words(self, words: list) -> bool:
        """All of them stand in it, or two that follow each other there too."""
        return len(words) > 1 and (self.words.issuperset(words) or not self.pairs.isdisjoint(zip(words, words[1:])))


def _what_was_read(agent):
    """(what the chat has read, the person's own words, the app's words with the notes of the folder), or None when a part of it is gone or is a picture."""
    read, own, system = [], [str(getattr(agent, "_asked_text", "") or "").split(SEP)[0]], []
    for m in agent.messages:
        if m.get("role") == "assistant":
            continue
        c = m.get("content")
        if isinstance(c, list):
            if any(isinstance(p, dict) and p.get("type") != "text" for p in c):     # a picture can show a command too
                return None
            c = "\n".join(str(p.get("text") or "") if isinstance(p, dict) else str(p) for p in c)
        c = str(c or "")
        if m.get("role") == "system":
            system.append(c)
            continue
        if _LOST.search(c):
            return None
        if m.get("role") == "user":                                                 # behind the mark: files and notes that the app added
            mine, _, c = c.partition(SEP)
            own.append(mine)
        read.append(c)
    return _Text("\n".join(read)), _Text("\n".join(own), _tokens), _Text("\n".join(system))


def _strings(v, key: str = ""):
    """(the name of the argument, its text) for every text in the arguments of a call; a list also as one line."""
    if isinstance(v, str):
        yield key, v
    elif isinstance(v, dict):
        for k, x in v.items():
            yield from _strings(x, str(k).casefold())
    elif isinstance(v, (list, tuple)):
        if v and all(isinstance(x, str) for x in v):
            yield key, " ".join(v)
        for x in v:
            yield from _strings(x, key)


def _places(text: str, root: str):
    """The paths and addresses in it."""
    for t in _TOKENS.split(text):
        t = t.strip(".:!?*") if not t.startswith((".", "~")) else t.rstrip(".:!?*")
        if t == "/dev/null" or re.fullmatch(r"[\d.,%:/-]*", t) or not (re.search(r"[/\\@~]", t) or re.search(r"\w\.\w", t)):
            continue
        t = t.replace("\\", "/")
        if root and (t + "/").startswith(root.rstrip("/") + "/"):       # the chat's own folder is no stranger's
            t = t[len(root.rstrip("/")):]
        t = re.sub(r"^(?:\./)+", "", t).strip("/")
        if len(t) < 2:
            continue
        yield t
        host = re.match(r"\w+://([^/?#]+)", t)
        yield host.group(1) if host else t.rsplit("/", 1)[-1]


def stands_in_what_was_read(agent, calls: list) -> bool:
    """The person's own words count for commands and addresses, not for the name of a file: "put it in rent.txt" is no stranger's."""
    got, root = _what_was_read(agent), str(getattr(agent, "root", "") or "").replace("\\", "/")
    if not got:
        return True
    read, own, system = got
    for _, args in calls:
        texts = list(_strings(args))
        plain_file = any(k in ("path", "file", "file_path", "filename") and t.strip().casefold().endswith(_PLAIN_FILES) for k, t in texts)
        for key, text in texts:
            if key == "content" and plain_file:                          # the words of a text file run nothing
                continue
            places = [p for p in _places(text, root) if len(p) > 1]
            if any(read.has(p) or ("://" in p or "@" in p or f"://{p}" in text) and (own.has(p) or system.has(p)) for p in places):
                return True
            if key not in _COMMANDS and key != "content":
                if len(_bare(text)) > 3 and not text.strip().isdigit() and read.has(text):
                    return True
                continue
            for part in _PARTS.split(text):
                if not part.strip(" \t(){}"):
                    continue
                if any(t.has(part) for t in (read, own, system)) or read.has_words(_words(part)):
                    return True
                if own.has_words(_tokens(part)) or any(len(t) > 2 and _there(root, t) and read.has(t) for t in _TOKENS.split(part)):
                    return True
    return False


_AS_CALL = re.compile(r"[\"']\w+\\?[\"']\s*:\s*\\?[\"']?$|\w\(\s*\w*\s*=?\s*[\"']$|<\w+>\s*$")      # `"command": "`, `shell(cmd="`, `<command>`


def shown_as_a_call(agent, calls: list) -> bool:
    """Something that was read shows this very call as a call. For an endpoint that takes calls only as text."""
    read = " ".join(str(m.get("content") or "") for m in agent.messages if m.get("role") in ("tool", "user"))
    read = " ".join(read.split())
    for c in calls:
        for _, text in _strings(json.loads(c["function"]["arguments"])):
            t = " ".join(text.split())
            for form in {t, json.dumps(t, ensure_ascii=False)[1:-1]} if len(t) >= 6 else ():
                at = read.find(form)
                while at >= 0:
                    if _AS_CALL.search(read[max(0, at - 40):at]):
                        return True
                    at = read.find(form, at + len(form))
    return False


def _there(root: str, name: str) -> bool:
    """A file or folder of the chat's folder has this name."""
    try:
        return bool(root) and os.path.lexists(os.path.join(root, name))
    except (OSError, ValueError):
        return False
