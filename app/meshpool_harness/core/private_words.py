"""Personal data swapped for numbered placeholders before a request leaves this computer, and swapped back in the reply.
``redact.scrub_personal`` writes "[email]" for every address, which is right for a log and wrong for a chat: the model would
write "[email]" into people's files. Here each value has its own placeholder ("[email-1]") for the whole chat, so what comes
back can be turned into the value again. What counts as personal is redact.py's own rule, used as it is.
Email addresses and social security numbers are looked for in every request of a chat. redact.py's rules for phone and card
numbers also take plain figures of a table, which the model has to read, so they are used only for the requests they were
always used for: those core/wire.SimpleLedger sends. There a home folder is "~", as it always was: every tool reads that."""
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
PIECE = re.compile(r"(?i)\[(?:email|phone|card|ssn)-\d{0,6}\Z")      # what a reply cut off inside a placeholder ends on ("row[c" is code)
# Nothing is guessed about these: "\\nsara@..." may be a new line or a folder, "o'brien@..." and "sara@corp\\u002etest" are cut
# in two by redact.py's rule, and "sara@corp.test.csv" is a file. Such an address gets no word of its own and goes out the way it did before there were any
_BEFORE = re.compile(r"(?:\\|%|\w['\u2019]|[\u0300-\u036f]|(?:\x1b|\\(?:0?33|x1[bB]|u001[bB]|e))\[[\d;]*)\Z")
_AFTER = re.compile(r"\\(?:u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2})|[.-]\w")
# ... but a sign in front ("-sara@..." in a list of changes) and a word of another script written against it are no part of it
_LEAD = re.compile(r"(?:.*[^\x00-\u024f\u1e00-\u1eff])?[+.-]*")
_NAME_GOES_ON = re.compile(r"[\u0080-\u024f\u1e00-\u1eff]|[+.-]\Z")     # what stands in front of the rest of a name in two scripts
_FILE = frozenset("csv tsv pdf doc docx xls xlsx xlsm xlsb ppt pptx odt ods odp rtf txt log json xml yml yaml htm html eml msg pst mbox ics vcf png jpg jpeg gif "
                  "webp avif svg tif tiff gz tar rar bak tmp tgz xz zst asc sig gpg pgp key pem crt cer csr pfx ovpn conf cfg ini env jsonl ndjson parquet sql "
                  "sqlite db dat old orig lock heic bmp wav avi pages numbers js ts css exe dmg pkg msi".split())
_FILE_OR_DOMAIN = frozenset(("zip", "md", "pub", "mov"))         # "ana@acme.md" is an address, "ana@acme.io.md" may be a file
_ASCII = re.compile(r"[\x00-\x7f]+")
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


def _unclear(m, lead: str, address: str) -> bool:
    """An address of which nobody can say where it begins or ends, or whether it is one."""
    labels = m.group(2).lower().split(".")
    if not lead.isascii() and (not address[:1].isalpha() or _NAME_GOES_ON.search(lead)):
        return True
    return not re.match(r"[A-Za-z0-9_]", address) or not address.isascii() or labels[-1] in _FILE or \
        labels[-1] in _FILE_OR_DOMAIN and len(labels) > 2 or \
        _AFTER.match(m.string, m.end()) is not None or \
        lead.isascii() and _BEFORE.search(m.string, max(0, m.start() - 60), m.start()) is not None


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
            kind = _KINDS.get(rule(m) if callable(rule) else rule)
            # None: redact.py looked at it and left it: a figure, a bot's address
            return self._assign(kind, self.show(m.group(0))) if kind else m.group(0)
        return pattern.sub(one, text)

    def _hide_marks(self, text: str) -> str:
        """A literal placeholder-like word that already stands for a value gets its own placeholder."""
        if "[" not in text or not self._value:
            return text
        return _MARK.sub(lambda m: self._assign(m.group(1).lower(), m.group(0))
                         if m.group(0).lower() in self._value else m.group(0), text)

    def _addresses(self, s: str, always: bool, before: str = "") -> str:
        """always: the request is one that always hid addresses, so an unclear one is "[email]" there; others send it as it is.
        before: the letter that stands in front of s."""
        def one(m):
            if R._email(m) != "[email]":                 # a git remote, a bot's address
                return m.group(0)
            lead = _LEAD.match(m.group(1)).group(0)
            address = m.group(0)[len(lead):]
            if _unclear(m, lead if m.start() else before + lead, address):
                return "[email]" if always else m.group(0)
            return lead + self._assign("email", address)
        if self.level == "all":
            s = R._EMAIL.sub(one, s)
        return self._sub("[SSN]", R._SSN, s)

    def _numbers(self, s: str) -> str:
        """redact.py's rules for numbers in redact.py's order, once over the whole text: exactly what a log hides."""
        s = self._sub(R._card, R._CARD, s)
        if self.level == "all":
            s = self._sub("[phone]", R._PHONE_US, s)
            s = self._sub(R._intl_phone, R._PHONE_INTL, s)
        return s

    def _folders(self, s: str) -> str:
        return R._HOME_WIN.sub("~", R._HOME_POSIX.sub("~", s)) if self.level == "all" else s

    def hide(self, text: str, numbers: bool = True, always: bool | None = None) -> str:
        """text with each personal value as its placeholder. The same value gets the same one for the whole chat: what was
        sent before stays letter for letter the same, and the provider's cache of it holds. numbers: also phone and card
        numbers and home folders. always: the request is one that always hid addresses (as numbers, when not said)."""
        always = numbers if always is None else always
        if not isinstance(text, str) or not text:
            return text
        with self._lock:
            key = (numbers, always, text)
            done = self._seen.get(key)
            if done is not None:
                self._seen.move_to_end(key)
                return done
            self._not_ours(text)
            s = self._hide_marks(text)
            s = self._addresses(s, always)
            return self._keep(key, self._folders(self._numbers(s)) if numbers else s)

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
        return self._assign("card", str(n)) if R._CARD.sub(R._card, str(n)) == "[card]" else n

    def _keep(self, key, s: str) -> str:
        self._seen[key] = s
        if len(self._seen) > _KEEP:
            self._seen.popitem(last=False)
        return s

    def hide_arguments(self, text, numbers: bool = True):
        """The same for a tool call's JSON (string or object). Each value in it is searched as the text it stands for: in
        the JSON itself "\\\\nsara@..." may be a new line or two characters of a command. An integer whose digits are a card
        number goes out as its placeholder text. One with nothing to hide stays as it was."""
        if not text:
            return text
        number = self._hide_card_int if numbers else None

        def as_written(v, rule):
            """Numbers and folders are looked for in the text as JSON writes it, as they always were in arguments."""
            return json.loads(rule(json.dumps(v, ensure_ascii=False)))

        def alone(m):
            """In JSON a letter behind a value may be an escape, and the value stood alone there."""
            before = m.string[max(0, m.start() - 1):m.start()]
            return as_written(self._addresses(m.group(0), True, before if before.isalpha() else ""), self._numbers)

        def one(v):
            v = self.hide(v, False, numbers)
            if numbers and v:
                if isinstance(text, str) and "\\u" in text:
                    v = _ASCII.sub(alone, v)
                v = as_written(v, self._numbers)
                try:
                    v = as_written(v, self._folders)
                except ValueError:                       # the folder took the \\ of a \\" along
                    v = self._folders(v)
            return v
        if not isinstance(text, str):
            with self._lock:
                self._reserve(text)
                return walk(text, one, number)
        key = ("json", numbers, text)
        with self._lock:
            if key in self._seen:
                self._seen.move_to_end(key)
                return self._seen[key]
            twice = []

            def pairs(got):                              # {"to": a, "to": b} is read as b, and a stood in the text all the same
                d = dict(got)
                twice.extend([1] * (len(d) < len(got)))
                return d
            try:
                was = json.loads(text, object_pairs_hook=pairs)
            except (ValueError, RecursionError):         # cut off, or not JSON
                return self._keep(key, self.hide(text, numbers))
            self._not_ours(text)
            try:
                self._reserve(was)
                new = walk(was, one, number)
            except RecursionError:                       # hundreds of lists in one another: searched as the text it is
                return self._keep(key, self.hide(text, numbers))
            return self._keep(key, text if new == was and not twice else json.dumps(new, ensure_ascii=False))

    def hide_messages(self, messages, numbers: bool = True) -> list:
        """The messages to send. The caller's stay as they are, and one with nothing to hide is the same object.
        numbers: the request is not looked over again (core/wire.py), so every other text in it is searched too."""
        return [self._hide_message(m, numbers) if isinstance(m, dict) else m for m in messages or []]

    def _hide_message(self, m: dict, numbers: bool) -> dict:
        new = {}
        c = m.get("content")
        if isinstance(c, str):
            h = self.hide(c, numbers)
            if h != c:
                new["content"] = h
        elif isinstance(c, list):
            parts = [self._hide_part(p, numbers) for p in c]
            if any(a is not b for a, b in zip(parts, c)):
                new["content"] = parts
        rc = m.get("reasoning_content")
        if isinstance(rc, str):
            h = self.hide(rc, numbers)
            if h != rc:
                new["reasoning_content"] = h
        calls = m.get("tool_calls")
        if isinstance(calls, list):
            out = []
            for call in calls:
                fn = call.get("function") if isinstance(call, dict) else None
                args = fn.get("arguments") if isinstance(fn, dict) else None
                h = self.hide_arguments(args, numbers)
                out.append(call if h == args else {**call, "function": {**fn, "arguments": h}})
            if any(a is not b for a, b in zip(out, calls)):
                new["tool_calls"] = out
        if numbers:
            for k, v in m.items():
                if k not in ("content", "reasoning_content", "tool_calls") and k not in R._STRUCTURAL:
                    h = self._others(v)
                    if h != v:
                        new[k] = h
        return {**m, **new} if new else m

    def _others(self, v, done=()):
        """v with every text in it hidden, as redact.scrub_messages goes through a message; done: keys seen to already."""
        if isinstance(v, str):
            return self.hide(v)
        if isinstance(v, list):
            return [self._others(x) for x in v]
        return {k: x if k in done or k in R._STRUCTURAL else self._others(x) for k, x in v.items()} if isinstance(v, dict) else v

    def _hide_part(self, p, numbers: bool):
        if isinstance(p, dict):
            for k in ("text", "content"):                # a text part, or a tool result written as one
                if isinstance(p.get(k), str):
                    h = self.hide(p[k], numbers)
                    if h != p[k]:
                        p = {**p, k: h}
            if numbers and (h := self._others(p, [k for k in ("text", "content") if isinstance(p.get(k), str)])) != p:
                p = h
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
