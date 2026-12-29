"""Personal data swapped for numbered placeholders before a request leaves this computer, and swapped back in the reply.
``redact.scrub_personal`` writes "[email]" for every address, which is right for a log and wrong for a chat: the model would
write "[email]" into people's files. Here each value has its own placeholder ("[email-1]") for the whole chat, so what comes
back can be turned into the value again. What counts as personal is redact.py's own rule, used as it is."""
from __future__ import annotations

import json
import os
import re
import threading
from collections import OrderedDict

from meshpool_harness import redact as R

_KINDS = {"[email]": "email", "[phone]": "phone", "[SSN]": "ssn", "[card]": "card"}
_MARK = re.compile(r"\[(email|phone|ssn|card)-(\d{1,6})\]", re.I)
_PARTIAL = re.compile(r"(?i)\[(?:e(?:m(?:a(?:i)?)?)?|p(?:h(?:o(?:n)?)?)?|c(?:a(?:r)?)?|ss?|(?:email|phone|card|ssn)(?:-\d{0,6})?)?")
# "\\nsara@..." in a tool call's JSON or a program's output: the n belongs to the escape, not to the address
# (but in "C:\\data\\t@..." the letter is all the name there is, so it is the address's). A letter, figure or mark of an
# address or number written as \\u0040 is no border: the word is read whole, as the reader will read it.
_PART = r"\\u00(?:2[5bdeBDE]|3\d|40|[46][1-9a-fA-F]|[57][0-9aA]|5[fF])"
_ESCAPE = re.compile(r"((?!" + _PART + r")\\u[0-9a-fA-F]{4}|\\[nrtbf](?!@)|\\[\"\\/])")
_SPELLED = re.compile(r"""(?<![^\s"'<>\\])[^\s"'<>\\]*(?:""" + _PART + r"""[^\s"'<>\\]*)+""")
_FOLDER = re.compile(r"\\([nrtbf][\w.+-]*@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,})\b")      # "\\north@...": a new line, or a folder
# ... "C:\\work\\robin@...": behind a drive and a folder that begins with no letter of an escape, the backslashes are a path's
_DRIVE = re.compile(r"(?<!\w)[A-Za-z]:(?=(?:\\[^\\/:*?\"<>|\r\n]+)*\\[^\\/:*?\"<>|\r\nnrtbfu])(?:\\[^\\/:*?\"<>|\r\n]+)+\Z")
# ... "C:\\reports\\ruser@...": user@... alone would stay to be read, so behind any folder of a drive or a
# server, or before a further folder, the whole word is hidden
_IN_PATH = re.compile(r"\\[^\\/\"\s\Wnrtbfu]")
_ANY_FOLDER = re.compile(r"(?:(?<!\w)[A-Za-z]:|(?<!\\)\\\\[\w.-]+)(?:\\[^\\/:*?\"<>|\r\n]+)+\Z")
_SPELLED_MARK = re.compile(r"\\u005b((?:email|phone|ssn|card)-\d{1,6})(?:\\u005d|\])|\[((?:email|phone|ssn|card)-\d{1,6})\\u005d", re.I)
_LONGEST = len("[email-999999]")
_KEEP = 4000                                             # texts remembered, so an unchanged one is not searched again


def level() -> str:
    """"all", "sensitive" (only social security and card numbers) or "" (off), from MH_SCRUB_PERSONAL."""
    mode = os.environ.get("MH_SCRUB_PERSONAL", "").strip()
    return "" if mode == "0" else "sensitive" if mode == "2" else "all"


def walk(v, one, number=None):
    """v with one(text) in place of every text in it, also where a field is named by an address, and number(int) for integers."""
    if isinstance(v, str):
        return one(v)
    if number is not None and isinstance(v, int) and not isinstance(v, bool):
        return number(v)
    if isinstance(v, list):
        return [walk(x, one, number) for x in v]
    return {one(k) if isinstance(k, str) else k: walk(x, one, number) for k, x in v.items()} if isinstance(v, dict) else v


class PrivateWords:
    """One chat's values and their placeholders. Used from several threads at once (helpers, side questions)."""

    def __init__(self, level: str = "all"):
        self.level = level
        self._lock = threading.RLock()
        self._mark: dict[tuple[str, str], str] = {}      # (kind, value) -> its placeholder
        self._value: dict[str, str] = {}                 # placeholder -> value
        self._next: dict[str, int] = {}
        self._own: set[str] = set()                      # placeholder-like words that came from the person or a file
        self._seen: OrderedDict[str, str] = OrderedDict()

    # ---- out
    def _assign(self, kind: str, value: str) -> str:
        key = (kind, value)
        mark = self._mark.get(key)
        if mark is None:
            n = self._next.get(kind, 0) + 1
            while f"[{kind}-{n}]" in self._own:
                n += 1
            self._next[kind] = n
            mark = self._mark[key] = f"[{kind}-{n}]"
            self._value[mark] = value
        return mark

    def _sub(self, rule, pattern, text: str) -> str:
        def one(m):
            said = rule(m) if callable(rule) else rule
            i = said.find("]") + 1
            kind, tail = _KINDS.get(said[:i]), said[i:]  # tail: matched with it, but not part of it
            whole = m.group(0)
            if kind is None or not whole.endswith(tail):  # redact.py looked at it and left it: a figure, a bot's address
                return whole
            return self._assign(kind, whole[:len(whole) - len(tail)]) + tail
        return pattern.sub(one, text)

    def _cards(self, s: str) -> str:
        out, at = [], 0
        for a, b in R.card_spans(s):
            out += [s[at:a], self._assign("card", s[a:b])]
            at = b
        return "".join(out) + s[at:]

    def _hide_marks(self, text: str) -> str:
        """A literal placeholder-like word that already stands for a value gets its own placeholder."""
        if "[" not in text or not self._value:
            return text
        return _MARK.sub(lambda m: self._assign(m.group(1).lower(), m.group(0))
                         if m.group(0).lower() in self._value else m.group(0), text)

    def _search(self, s: str) -> str:
        if self.level == "all":
            s = self._sub(R._email, R._EMAIL, s)
        s = self._sub("[SSN]", R._SSN, s)
        s = self._cards(s)
        if self.level == "all":                          # the longer form first: "+20 100 123 4567" is one number
            s = self._sub(R._intl_phone, R._PHONE_INTL, s)
            s = self._sub(R._us_phone, R._PHONE_US, s)
        return s

    def _spelled(self, m) -> str:
        plain = re.sub(r"\\u00([0-9a-fA-F]{2})", lambda x: chr(int(x.group(1), 16)), m.group(0))
        s = self._search(plain)
        return s if s != plain else m.group(0)

    def hide(self, text: str) -> str:
        """text with each personal value as its placeholder. The same value gets the same one for the whole chat: what was
        sent before stays letter for letter the same, and the provider's cache of it holds."""
        if not isinstance(text, str) or not text:
            return text
        with self._lock:
            done = self._seen.get(text)
            if done is not None:
                self._seen.move_to_end(text)
                return done
            self._not_ours(text)
            s = self._hide_marks(text)
            s = _FOLDER.sub(self._folder(s), s) if self.level == "all" and _FOLDER.search(s) else s
            s = "".join(x if i % 2 else self._search(_SPELLED.sub(self._spelled, x) if "\\u00" in x else x)
                        for i, x in enumerate(_ESCAPE.split(s)))
            return self._keep(text, s)

    def _folder(self, text: str):
        """"\\north@..." where the chat knows north@... from elsewhere, and not orth@...: a folder of that name."""
        said = {m.group(0) for m in R._EMAIL.finditer(text) if text[m.start() - 1:m.start()] != "\\"}

        def one(m):
            whole = m.group(1)
            known = [("email", x) in self._mark or x in said for x in (whole, whole[1:])]
            at = max(0, m.start() - 260), m.start()
            path = known == [False, False] and _DRIVE.search(text, *at) or \
                R._EMAIL.sub(R._email, whole[1:]) == whole[1:] and (_ANY_FOLDER.search(text, *at) or _IN_PATH.match(text, m.end()))
            return "\\" + self._sub(R._email, R._EMAIL, whole) if known == [True, False] or path else m.group(0)
        return one

    def _not_ours(self, text: str) -> None:
        if "[" not in text:
            return
        for m in _MARK.finditer(text):
            mark = m.group(0).lower()
            if mark not in self._value:
                self._own.add(mark)                      # this number is never given out

    def _reserve(self, v) -> None:
        if isinstance(v, str):
            self._not_ours(v)
        elif isinstance(v, list):
            for x in v:
                self._reserve(x)
        elif isinstance(v, dict):
            for k, x in v.items():
                self._reserve(k)
                self._reserve(x)

    def _hide_card_int(self, n: int):
        s = str(n)
        h = self._cards(s)
        return h if h != s else n

    def _keep(self, key, s: str) -> str:
        self._seen[key] = s
        if len(self._seen) > _KEEP:
            self._seen.popitem(last=False)
        return s

    def hide_arguments(self, text):
        """The same for a tool call's JSON (string or object). Each value in it is searched as the text it stands for: in
        the JSON itself "\\\\nsara@..." may be a new line or two characters of a command. An integer whose digits are a card
        number goes out as its placeholder text. One with nothing to hide stays as it was."""
        if not text:
            return text
        if not isinstance(text, str):
            with self._lock:
                self._reserve(text)
                return walk(text, self.hide, self._hide_card_int)
        key = ("json", text)
        with self._lock:
            if key in self._seen:
                self._seen.move_to_end(key)
                return self._seen[key]
            try:
                was = json.loads(text)
            except (ValueError, RecursionError):         # cut off, or not JSON
                return self._keep(key, self.hide(text))
            self._not_ours(text)
            try:
                self._reserve(was)
                new = walk(was, self.hide, self._hide_card_int)
            except RecursionError:                       # hundreds of lists in one another: searched as the text it is
                return self._keep(key, self.hide(text))
            return self._keep(key, text if new == was else json.dumps(new, ensure_ascii=False))

    def hide_messages(self, messages) -> list:
        """The messages to send. The caller's stay as they are, and one with nothing to hide is the same object."""
        return [self._hide_message(m) if isinstance(m, dict) else m for m in messages or []]

    def _hide_message(self, m: dict) -> dict:
        new = {}
        c = m.get("content")
        if isinstance(c, str):
            h = self.hide(c)
            if h != c:
                new["content"] = h
        elif isinstance(c, list):
            parts = [self._hide_part(p) for p in c]
            if any(a is not b for a, b in zip(parts, c)):
                new["content"] = parts
        rc = m.get("reasoning_content")
        if isinstance(rc, str):
            h = self.hide(rc)
            if h != rc:
                new["reasoning_content"] = h
        calls = m.get("tool_calls")
        if isinstance(calls, list):
            out = []
            for call in calls:
                fn = call.get("function") if isinstance(call, dict) else None
                args = fn.get("arguments") if isinstance(fn, dict) else None
                h = self.hide_arguments(args)
                out.append(call if h == args else {**call, "function": {**fn, "arguments": h}})
            if any(a is not b for a, b in zip(out, calls)):
                new["tool_calls"] = out
        return {**m, **new} if new else m

    def _hide_part(self, p):
        if isinstance(p, dict):
            for k in ("text", "content"):                # a text part, or a tool result written as one
                if isinstance(p.get(k), str):
                    h = self.hide(p[k])
                    if h != p[k]:
                        p = {**p, k: h}
        return p

    # ---- back
    def show(self, text: str) -> str:
        """text with the values in the place of our placeholders; any other word in brackets stays."""
        if not isinstance(text, str) or "[" not in text:
            return text
        with self._lock:
            if not self._value:
                return text
            return _MARK.sub(lambda m: self._value.get(m.group(0).lower(), m.group(0)), text)

    def show_arguments(self, text):
        """The same inside a tool call's JSON, which stays valid JSON: also in the cut-off JSON of a stopped reply."""
        if not isinstance(text, str):                    # some servers send the arguments as an object
            with self._lock:
                return walk(text, self.show)
        if "[" not in text and "\\u" not in text:
            return text
        with self._lock:
            if not self._value:
                return text

            def put(t):
                return _MARK.sub(lambda m: json.dumps(self._value[m.group(0).lower()], ensure_ascii=False)[1:-1]
                                 if m.group(0).lower() in self._value else m.group(0), t)

            def spelled():
                return put(_SPELLED_MARK.sub(lambda m: mark if (mark := f"[{m.group(1) or m.group(2)}]").lower() in self._value
                                             else m.group(0), text))
            raw = put(text) if "[" in text else text
            if "\\u" not in text:
                return raw
            try:
                was = json.loads(text)
                got = json.loads(raw)
            except (ValueError, RecursionError):         # cut off, or not JSON: a bracket may still be written as \\u005b
                return spelled()
            try:
                shown = walk(was, self.show)
                return json.dumps(shown, ensure_ascii=False) if shown not in (was, got) else raw
            except RecursionError:
                return spelled()


class Stream:
    """Reply text as it arrives, with the values put back: a placeholder may come in two pieces."""

    def __init__(self, words: PrivateWords):
        self.words, self._held = words, ""

    def feed(self, chunk: str) -> str:
        s = self._held + (chunk or "")
        i = s.rfind("[", max(0, len(s) - _LONGEST))
        cut = i if i >= 0 and "]" not in s[i:] and _PARTIAL.fullmatch(s[i:]) else len(s)
        self._held = s[cut:]
        return self.words.show(s[:cut])

    def end(self) -> str:
        s, self._held = self._held, ""
        return self.words.show(s)
