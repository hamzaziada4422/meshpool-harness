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
# "\\nsara@..." in a tool call's JSON or a program's output: the n belongs to the escape, not to the address
_ESCAPE = re.compile(r"(\\u[0-9a-fA-F]{4}|\\[nrtbf\"\\/])")
_LONGEST = len("[email-999999]")
_KEEP = 4000                                             # texts remembered, so an unchanged one is not searched again


def level() -> str:
    """"all", "sensitive" (only social security and card numbers) or "" (off), from MH_SCRUB_PERSONAL."""
    mode = os.environ.get("MH_SCRUB_PERSONAL", "").strip()
    return "" if mode == "0" else "sensitive" if mode == "2" else "all"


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
    def _sub(self, rule, pattern, text: str) -> str:
        def one(m):
            said = rule(m) if callable(rule) else rule
            kind = _KINDS.get(said)
            if kind is None:                             # redact.py looked at it and left it: a figure, a bot's address
                return m.group(0)
            key = (kind, m.group(0))
            mark = self._mark.get(key)
            if mark is None:
                n = self._next.get(kind, 0) + 1
                while f"[{kind}-{n}]" in self._own:
                    n += 1
                self._next[kind] = n
                mark = self._mark[key] = f"[{kind}-{n}]"
                self._value[mark] = m.group(0)
            return mark
        return pattern.sub(one, text)

    def _search(self, s: str) -> str:
        if self.level == "all":
            s = self._sub(R._email, R._EMAIL, s)
        s = self._sub("[SSN]", R._SSN, s)
        s = self._sub(R._card, R._CARD, s)
        if self.level == "all":                          # the longer form first: "+20 100 123 4567" is one number
            s = self._sub(R._intl_phone, R._PHONE_INTL, s)
            s = self._sub("[phone]", R._PHONE_US, s)
        return s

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
            for m in _MARK.finditer(text):
                mark = m.group(0).lower()
                if mark not in self._value:
                    self._own.add(mark)                  # not ours: this number is never given out
            s = "".join(x if i % 2 else self._search(x) for i, x in enumerate(_ESCAPE.split(text)))
            self._seen[text] = s
            if len(self._seen) > _KEEP:
                self._seen.popitem(last=False)
            return s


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
        calls = m.get("tool_calls")
        if isinstance(calls, list):
            out = []
            for call in calls:
                fn = call.get("function") if isinstance(call, dict) else None
                args = fn.get("arguments") if isinstance(fn, dict) else None
                h = self.hide(args) if isinstance(args, str) else args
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
        return _MARK.sub(lambda m: self._value.get(m.group(0).lower(), m.group(0)), text)

    def show_arguments(self, text: str) -> str:
        """The same inside a tool call's JSON, which stays valid JSON: also in the cut-off JSON of a stopped reply."""
        if not isinstance(text, str) or "[" not in text:
            return text
        return _MARK.sub(lambda m: json.dumps(self._value[m.group(0).lower()], ensure_ascii=False)[1:-1]
                         if m.group(0).lower() in self._value else m.group(0), text)


class Stream:
    """Reply text as it arrives, with the values put back: a placeholder may come in two pieces."""

    def __init__(self, words: PrivateWords):
        self.words, self._held = words, ""

    def feed(self, chunk: str) -> str:
        s = self._held + (chunk or "")
        i = s.rfind("[", max(0, len(s) - _LONGEST))
        cut = i if i >= 0 and "]" not in s[i:] and re.fullmatch(r"\[[A-Za-z]{0,5}(?:-\d{0,6})?", s[i:]) else len(s)
        self._held = s[cut:]
        return self.words.show(s[:cut])

    def end(self) -> str:
        s, self._held = self._held, ""
        return self.words.show(s)
