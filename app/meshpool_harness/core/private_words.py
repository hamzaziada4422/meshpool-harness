"""Personal data swapped for numbered placeholders before a request leaves this computer, and swapped back in the reply.
``redact.scrub_personal`` writes "[email]" for every address, which is right for a log and wrong for a chat: the model would
write "[email]" into people's files. Here each value has its own placeholder ("[email-1]") for the whole chat, so what comes
back can be turned into the value again. What counts as personal is redact.py's own rule, used as it is.
Only email addresses and social security numbers: redact.py's rules for phone and card numbers also take plain figures of a
table, which the model has to read. A request core/wire.SimpleLedger sends does not come here: it hides all of them itself."""
from __future__ import annotations

import json
import os
import re
import threading
from collections import OrderedDict

from meshpool_harness import redact as R

_MARK = re.compile(r"\[(email|ssn)-(\d{1,6})\]", re.I)
_PARTIAL = re.compile(r"(?i)\[(?:e(?:m(?:a(?:i)?)?)?|ss?|(?:email|ssn)(?:-\d{0,6})?)?")
PIECE = re.compile(r"(?i)\[(?:email|ssn)-\d{0,6}\Z")      # what a reply cut off inside a placeholder ends on ("row[c" is code)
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
_SPELLED_MARK = re.compile(r"\\u005b((?:email|ssn)-\d{1,6})(?:\\u005d|\])|\[((?:email|ssn)-\d{1,6})\\u005d", re.I)
_LONGEST = len("[email-999999]")
# row[EMAIL-1], f()[EMAIL-1] and rows[0][EMAIL-1] are code. What only looks so: the end of "\\n", "\\x0a", "%3A" or a colour code
_CODE = re.compile(r"(?:[A-Za-z0-9]_*|[)\]])\Z")           # not "_[email-1]_": that is text in italics
_NO_CODE = re.compile(r"(?:\\(?:[A-Za-z]|x[0-9a-fA-F]{2}|u[0-9a-fA-F]{4})|%[0-9a-fA-F]{2}|(?:\x1b|\\(?:0?33|x1[bB]|u001[bB]|e))\[[\d;]*[A-Za-z])\Z")
_IN_JSON = re.compile(r'(?:[^"\\]|\\.)*\Z', re.S)
_NEAR = 60                                               # characters in front of a placeholder that are looked at
_KEEP = 4000                                             # texts remembered, so an unchanged one is not searched again


def level() -> str:
    """"all", "sensitive" (only social security numbers) or "" (off), from MH_SCRUB_PERSONAL."""
    mode = os.environ.get("MH_SCRUB_PERSONAL", "").strip()
    return "" if mode == "0" else "sensitive" if mode == "2" else "all"


def walk(v, one):
    """v with one(text) in place of every text in it, also where a field is named by an address."""
    if isinstance(v, str):
        return one(v)
    if isinstance(v, list):
        return [walk(x, one) for x in v]
    return {one(k) if isinstance(k, str) else k: walk(x, one) for k, x in v.items()} if isinstance(v, dict) else v


def _unclear(m, lead: str, address: str) -> bool:
    """An address of which nobody can say where it begins or ends, or whether it is one."""
    labels = m.group(2).lower().split(".")
    if not lead.isascii() and (not address[:1].isalpha() or _NAME_GOES_ON.search(lead)):
        return True
    return not re.match(r"[A-Za-z0-9_]", address) or not address.isascii() or labels[-1] in _FILE or \
        labels[-1] in _FILE_OR_DOMAIN and len(labels) > 2 or \
        _AFTER.match(m.string, m.end()) is not None or \
        lead.isascii() and _BEFORE.search(m.string, max(0, m.start() - 60), m.start()) is not None


def _before(text: str, i: int) -> str:
    return text[max(0, i - _NEAR):i]


def _before_in_json(text: str, i: int) -> str:
    """What stands in front of text[i] inside a JSON string, read as the text it stands for."""
    a = max(0, i - _NEAR)
    while a and text[a - 1] == "\\":                     # never begin in the middle of an escape
        a -= 1
    raw = _IN_JSON.search(text[a:i]).group(0)
    try:
        return json.loads(f'"{raw}"', strict=False)
    except ValueError:
        return raw


class PrivateWords:
    """One chat's values and their placeholders. Used from several threads at once (helpers, side questions)."""

    def __init__(self, level: str = "all"):
        self.level = level
        self._lock = threading.RLock()
        self._mark: dict[tuple[str, str], str] = {}      # (kind, value) -> its placeholder
        self._value: dict[str, str] = {}                 # placeholder -> value
        self._next: dict[str, int] = {}
        self._behind: set[tuple[str, str]] = set()       # (")", placeholder): a value that really stood right behind one
        self._own: set[str] = set()                      # placeholder-like words that came from the person or a file
        self._seen: OrderedDict = OrderedDict()
        self._said: OrderedDict = OrderedDict()          # replies with an escape in them: with the values -> as written

    def said(self, shown: str, written: str | None = None) -> str | None:
        """How the model wrote the reply that reads shown with the values in it. With written: remember it (the last few)."""
        with self._lock:
            if written is not None:
                self._said[shown] = written
                self._said.move_to_end(shown)
                while len(self._said) > 8:
                    self._said.popitem(last=False)
            return self._said.get(shown)

    def _is_code(self, before: str, mark: str) -> bool:
        return _CODE.search(before) is not None and (before[-1], mark.lower()) not in self._behind and not _NO_CODE.search(before)

    def _put(self, text: str, start: int = 0, before=_before, write=str) -> str:
        """text from start on, with the values in the place of our placeholders."""
        out, at, back = [], start, -1                    # back: where the last value ends, so the next one is not behind its "]"
        for m in _MARK.finditer(text):
            value = self._value.get(m.group(0).lower())
            if value is None or m.start() != back and self._is_code(before(text, m.start()), m.group(0)):
                continue
            back = m.end()
            if m.start() >= start:
                out += text[at:m.start()], write(value)
                at = back
        return "".join(out) + text[at:]

    # ---- out
    def _assign(self, kind: str, value: str, before: str = "") -> str:
        mark = self._word(kind, value)
        if _CODE.search(before):
            self._behind.add((before[-1], mark))
        return mark

    def _word(self, kind: str, value: str) -> str:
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

    def _hide_marks(self, text: str) -> str:
        """A literal placeholder-like word that already stands for a value gets its own placeholder."""
        if "[" not in text or not self._value:
            return text
        back = -1

        def one(m):
            nonlocal back
            before = _before(text, m.start())
            if m.group(0).lower() not in self._value or m.start() != back and self._is_code(before, m.group(0)):
                return m.group(0)
            back = m.end()
            return self._assign(m.group(1).lower(), m.group(0))
        return _MARK.sub(one, text)

    def _addresses(self, s: str) -> str:
        def one(m):
            if R._email(m) != "[email]":                 # a git remote, a bot's address
                return m.group(0)
            lead = _LEAD.match(m.group(1)).group(0)
            address = m.group(0)[len(lead):]
            return m.group(0) if _unclear(m, lead, address) else lead + self._assign("email", address, lead or _before(s, m.start()))
        if self.level == "all":
            s = R._EMAIL.sub(one, s)
        return R._SSN.sub(lambda m: self._assign("ssn", m.group(0), _before(m.string, m.start())), s)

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
            return self._keep(text, self._addresses(self._hide_marks(text)))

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

    def _keep(self, key, s: str) -> str:
        self._seen[key] = s
        if len(self._seen) > _KEEP:
            self._seen.popitem(last=False)
        return s

    def hide_arguments(self, text):
        """The same for a tool call's JSON (string or object). Each value in it is searched as the text it stands for: in
        the JSON itself "\\\\nsara@..." may be a new line or two characters of a command. One with nothing to hide stays as it was."""
        if not text:
            return text
        if not isinstance(text, str):
            with self._lock:
                self._reserve(text)
                return walk(text, self.hide)
        key = ("json", text)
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
                return self._keep(key, self.hide(text))
            self._not_ours(text)
            try:
                self._reserve(was)
                new = walk(was, self.hide)
            except RecursionError:                       # hundreds of lists in one another: searched as the text it is
                return self._keep(key, self.hide(text))
            return self._keep(key, text if new == was and not twice else json.dumps(new, ensure_ascii=False))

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
        """text with the values in the place of our placeholders; any other word in brackets stays, and so does code."""
        if not isinstance(text, str) or "[" not in text:
            return text
        with self._lock:
            return self._put(text) if self._value else text

    def show_next(self, before: str, text: str) -> str:
        """The same for text that goes on behind before, which was shown already."""
        if "[" not in text:
            return text
        with self._lock:
            return self._put(before + text, len(before)) if self._value else text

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
                return self._put(t, before=_before_in_json, write=lambda v: json.dumps(v, ensure_ascii=False)[1:-1])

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
        self.words, self._held, self._said = words, "", ""

    def feed(self, chunk: str) -> str:
        s = self._held + (chunk or "")
        i = s.rfind("[", max(0, len(s) - _LONGEST))
        cut = i if i >= 0 and "]" not in s[i:] and _PARTIAL.fullmatch(s[i:]) else len(s)
        self._held = s[cut:]
        return self._next(s[:cut])

    def end(self) -> str:
        s, self._held = self._held, ""
        return self._next(s)

    def _next(self, s: str) -> str:
        got = self.words.show_next(self._said, s)
        self._said = (self._said + s)[-2 * _NEAR:]       # as the model wrote it: what stands in front of the next piece
        return got
