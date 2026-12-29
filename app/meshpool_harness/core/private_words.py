"""Personal data swapped for numbered placeholders before a request leaves this computer, and swapped back in the reply.
``redact.scrub_personal`` writes "[email]" for every address, which is right for a log and wrong for a chat: the model would
write "[email]" into people's files. Here each value has its own placeholder ("[email-1]") for the whole chat, so what comes
back can be turned into the value again. What counts as personal is redact.py's own rule, used as it is.
Email addresses and social security numbers are looked for in every request of a chat. redact.py's rules for phone and card
numbers also take plain figures of a table, which the model has to read, so they (and home folders) are used only for the
requests they were always used for: those core/wire.SimpleLedger sends."""
from __future__ import annotations

import json
import os
import re
import threading
from collections import OrderedDict

from meshpool_harness import redact as R

_KINDS = {"[email]": "email", "[phone]": "phone", "[SSN]": "ssn", "[card]": "card", "~": "home"}
_MARK = re.compile(r"\[(email|phone|ssn|card|home)-(\d{1,6})\]", re.I)
_PARTIAL = re.compile(r"(?i)\[(?:e(?:m(?:a(?:i)?)?)?|p(?:h(?:o(?:n)?)?)?|c(?:a(?:r)?)?|ho?m?|ss?|(?:email|phone|card|ssn|home)(?:-\d{0,6})?)?")
# "\\nsara@..." in a tool call's JSON or a program's output: the n belongs to the escape, not to the address
# (but in "C:\\data\\t@..." the letter is all the name there is, so it is the address's). _half: a letter, figure or mark of
# an address written as \\u0061 or \\u00e9 is no border: what stands behind it is half a word, and gets no placeholder.
_ESCAPE = re.compile(r"\\u[0-9a-fA-F]{4}|\\[nrtbf](?!@)|\\[\"\\/]")
_CODE = re.compile(r"\\u([0-9a-fA-F]{4})")
_FOLDER = re.compile(r"\\((?:[nrtbf]|u(?=[0-9a-fA-F]{4}))[\w.+-]*@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,})\b")      # "\\north@...": a new line, or a folder
# ... "C:\\work\\robin@...": behind a drive and a folder that begins with no letter of an escape, the backslashes are a path's
_DRIVE = re.compile(r"(?<!\w)[A-Za-z]:(?=(?:\\[^\\/:*?\"<>|\r\n]+)*\\[^\\/:*?\"<>|\r\nnrtbfu])(?:\\[^\\/:*?\"<>|\r\n]+)+\Z")
# ... "C:\\reports\\ruser@...": user@... alone would stay to be read, so behind any folder of a drive or a
# server, or before a further folder, the whole word is hidden
_IN_PATH = re.compile(r"\\[^\\/\"\s\Wnrtbfu]")
_SUBFOLDER = re.compile(r"[\\/.][\w.-]*\Z")
_ANY_FOLDER = re.compile(r"(?:(?<!\w)[A-Za-z]:|(?<!\\)\\\\[\w.-]+\\[^\\/:*?\"<>|\r\n]+)(?:\\[^\\/:*?\"<>|\r\n]+)*\Z")
_SPELLED_MARK = re.compile(r"\\u005b((?:email|phone|ssn|card|home)-\d{1,6})(?:\\u005d|\])|\[((?:email|phone|ssn|card|home)-\d{1,6})\\u005d", re.I)
# a file named after an address, "sara@corp.test.csv.gz": the endings are the file's. None of these is also a country or a
# domain. Behind an address the four in _MAYBE_END may be either, so nothing is guessed there
_FILE_END = re.compile(r"(?i)\.(?:csv|tsv|pdf|docx?|xls[xmb]?|pptx?|od[tsp]|rtf|txt|log|json|xml|ya?ml|html?|eml|msg|pst|mbox|ics|vcf|png|jpe?g|gif|webp|"
                       r"svg|tiff?|gz|tar|rar|bak|tmp|tgz|xz|zst|asc|sig|gpg|pgp|key|pem|crt|cer|csr|pfx|ovpn|conf|cfg|ini|env|jsonl|ndjson|"
                       r"parquet|sql|sqlite|db|dat|old|orig|lock|heic|bmp|wav|avi|pages|numbers|js|ts|css|exe|dmg|pkg|msi)\Z")
_MAYBE_END = re.compile(r"(?i)\.(?:zip|md|pub|mov)\Z")
_QUOTED = re.compile(r'(?<!\\)"(\[card-\d{1,6}\])"(?!\s*:)', re.I)       # a whole value in JSON, not the name of a field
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


def _address(m) -> str:
    """An address, but not the name of a picture ("logo@2x.png"): files are named in chats that never hid any."""
    return m.group(0) if re.fullmatch(r"(?i)\dx\.(?:png|jpe?g|gif|webp|svg|avif)", m.group(2)) else R._email(m)


def _half(s: str, at: int) -> bool:
    """An escape for a Latin letter, a figure or a mark of an address. An Arabic letter written against one ends there."""
    m = _CODE.match(s, at)
    n = int(m.group(1), 16) if m else 0
    return (n < 0x250 or 0x1E00 <= n < 0x1F00) and re.match(r"[\w.+%@-]", chr(n)) is not None


def _is_json(text: str) -> bool:
    if not text.lstrip()[:1] in ("{", "["):
        return False
    try:
        json.loads(text)
    except (ValueError, RecursionError):
        return False
    return True


class PrivateWords:
    """One chat's values and their placeholders. Used from several threads at once (helpers, side questions)."""

    def __init__(self, level: str = "all"):
        self.level = level
        self._lock = threading.RLock()
        self._mark: dict[tuple[str, str], str] = {}      # (kind, value) -> its placeholder
        self._value: dict[str, str] = {}                 # placeholder -> value
        self._next: dict[str, int] = {}
        self._figures: set[str] = set()                  # placeholders of numbers that stood in JSON as numbers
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
            # None: redact.py looked at it and left it: a figure, a bot's address. A folder named after an address
            # holds that address's placeholder by now: its value is the folder as it was
            return self._assign(kind, self.show(m.group(0))) if kind else m.group(0)
        return pattern.sub(one, text)

    def _hide_marks(self, text: str) -> str:
        """A literal placeholder-like word that already stands for a value gets its own placeholder."""
        if "[" not in text or not self._value:
            return text
        return _MARK.sub(lambda m: self._assign(m.group(1).lower(), m.group(0))
                         if m.group(0).lower() in self._value else m.group(0), text)

    def _addresses(self, s: str, every: bool) -> str:
        if self.level == "all":
            rule = R._email if every else _address

            def one(m):
                """The address without the endings of a file named after it, unless only the whole of it is hidden."""
                got = m
                while (end := _FILE_END.search(got.group(0))) and (bare := R._EMAIL.fullmatch(got.group(0)[:end.start()])) and _KINDS.get(rule(bare)):
                    got = bare
                end = _MAYBE_END.search(got.group(0))
                # "sara@mail.corp\\u002etest": half an address
                unclear = _half(m.string, m.end()) or end and R._EMAIL.fullmatch(got.group(0)[:end.start()])
                if unclear and _KINDS.get(rule(got)):
                    return "[email]" if every else m.group(0)
                return self._assign("email", self.show(got.group(0))) + m.group(0)[len(got.group(0)):] if _KINDS.get(rule(got)) else m.group(0)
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
        return self._sub("~", R._HOME_WIN, self._sub("~", R._HOME_POSIX, s)) if self.level == "all" else s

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
            pieces = self._unclear(s, always) if self.level == "all" and _FOLDER.search(s) else [s]
            return self._keep(key, "".join(x if i % 2 else self._look(x, numbers, always) for i, x in enumerate(pieces)))

    def _look(self, s: str, numbers: bool, always: bool) -> str:
        parts, at = [], 0
        for m in _ESCAPE.finditer(s):
            if not _half(s, m.start()):
                parts += [s[at:m.start()], m.group(0)]
                at = m.end()
        parts.append(s[at:])
        s = "".join(x if i % 2 else self._addresses(x, always) for i, x in enumerate(parts))
        if len(parts) > 1:                               # an address may lie across the places where the text was split
            s = self._addresses(s, always)
        return self._folders(self._numbers(s)) if numbers else s

    def _unclear(self, text: str, always: bool) -> list[str]:
        """text in pieces; every second one is ready to go. "exports\\nina@...": nothing says whether that is nina@... in a
        folder or ina@... on a new line, and a word for the wrong one would put a wrong address into a file. So it gets no word:
        a request that always hid addresses hides it whole, any other sends it as it is written. In a text that is JSON as a whole
        nothing is unclear: there one backslash and an n is a new line, and a folder has two."""
        one, pieces, run, at, js = self._folder(text), [], [], 0, _is_json(text)
        for m in _FOLDER.finditer(text):
            run.append(text[at:m.start()])
            before = len(run[-1]) - len(run[-1].rstrip("\\"))
            whole = m.group(0) if js and before % 2 == 0 and m.group(1)[0] != "u" else one(m)
            at = m.end()
            if whole is None:
                pieces += ["".join(run), "\\" + (R._EMAIL.sub(R._email, m.group(1)) if always else m.group(1))]
                run = []
            else:
                run.append(whole)
        return [*pieces, "".join([*run, text[at:]])]

    def _folder(self, text: str):
        """"C:\\work\\north@...": behind a drive it is a folder of that name. An address the chat knows from elsewhere settles it
        too (a command the model wrote with its placeholder is read again with the address in it). None: unclear."""
        said = {m.group(0) for m in R._EMAIL.finditer(text) if text[m.start() - 1:m.start()] != "\\"}

        def one(m):
            whole = m.group(1)
            if whole[0] == "u":                          # "s\\u0061ra@...": half a word
                return None if _half(text, m.start()) else m.group(0)
            if whole[1] == "@":                          # the letter is all the name there is
                return m.group(0)
            at = max(0, m.start() - 260), m.start()
            known = [("email", x) in self._mark or x in said for x in (whole, whole[1:])]
            if known == [False, True]:                   # a new line, unless it stands in a path: then two people may be called so
                return None if _IN_PATH.match(text, m.end()) or _SUBFOLDER.search(text, *at) else m.group(0)
            path = known == [True, False] or _DRIVE.search(text, *at) or whole[0] in "bf" and _ANY_FOLDER.search(text, *at) or \
                R._EMAIL.sub(R._email, whole[1:]) == whole[1:] and (_ANY_FOLDER.search(text, *at) or _IN_PATH.match(text, m.end()))
            return "\\" + self._addresses(whole, True) if path else None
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
        """Its own placeholder, not the one of the same digits as text: it comes back as a number."""
        if R._CARD.sub(R._card, str(n)) != "[card]":
            return n
        mark = self._assign("card", n)
        self._value[mark] = str(n)
        self._figures.add(mark)
        return mark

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

        def one(v):
            """The numbers are looked for in the text as JSON writes it, as they always were in arguments."""
            v = self.hide(v, False, numbers)
            if numbers and v:
                raw = json.dumps(v, ensure_ascii=False)
                v = self._folders(json.loads(self._numbers(raw)))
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
                return self._keep(key, one(text))
            self._not_ours(text)
            try:
                self._reserve(was)
                new = walk(was, one, number)
            except RecursionError:                       # hundreds of lists in one another: searched as the text it is
                return self._keep(key, one(text))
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
            with self._lock:
                if self._figures:
                    try:
                        return json.loads(self.show_arguments(json.dumps(text)))
                    except (TypeError, ValueError, RecursionError):
                        pass                             # no JSON after all: as text
                return walk(text, self.show)
        if "[" not in text and "\\u" not in text:
            return text
        with self._lock:
            if not self._value:
                return text
            if self._figures:
                text = _QUOTED.sub(lambda m: self._value[m.group(1).lower()] if m.group(1).lower() in self._figures else m.group(0), text)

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
