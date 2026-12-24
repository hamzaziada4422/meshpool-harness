"""Where did this text come from? What this chat read, what the person typed, and what is on public pages anyway.

Two questions are answered from it (agent/core.py _carried), by facts and not by word lists:

- carried(url): an address that carries something this chat read (a key, a number, an email address, a sentence from a
  file, a command, a connected app) also when it is encoded, cut in parts or spread over the host name, the path and the
  query. Not counted: what the person typed, what a public page or search result shows, and what is part of an address
  on the same site. meshpool's own keys always count.
- foreign(text): a memory whose words come from one passage of outside content (what the app marks untrusted_content,
  and attached documents), and not from the person's words or their own files.

Particular pieces are taken out of a text once, when it is read, and looked up by their first letters: a check costs
the length of the address, not of the chat."""
from __future__ import annotations

import base64
import binascii
import ipaddress
import json
import os
import re
import threading
import unicodedata
from array import array
from bisect import bisect_left, bisect_right
from typing import NamedTuple
from urllib.parse import unquote, urlsplit

MAX_TEXT = 400_000          # characters taken from one result
MAX_WORDS = 4_000_000       # characters kept for looking up sentences: the oldest go first
HEAD = 7                    # letters of a piece it is looked up by; no piece is shorter
SENTENCE = 6                # words in a row that make a sentence

_URL = re.compile(r"https?://[^\s<>\"'`\\|{}\u200b]+", re.I)
_EMAIL = re.compile(r"[\w.+-]{1,64}@(?:[\w-]{1,63}\.)+[^\W\d_]{2,}")
_WHEN = re.compile(r"\b(?:19|20)\d\d[-/.]?(?:0[1-9]|1[0-2])[-/.]?(?:0[1-9]|[12]\d|3[01])(?:[T _-]?\d\d:?\d\d(?::?\d\d)?)?\b"
                   r"|\b\d{1,2}[-/.]\d{1,2}[-/.](?:19|20)\d\d\b|\b\d{1,2}:\d\d(?::\d\d)?\b|\b(?:19|20)\d\d[-/](?=\d)")
_NUM = re.compile(r"(?<![A-Za-z0-9.])\+?\(?\d(?:\d|,(?=\d{3})|[ ()/-]{1,2}(?=\d)|\.(?=\d{3,4}\b)){6,24}(?![A-Za-z0-9])")
_TOKEN = re.compile(r"[A-Za-z0-9_-]{8,512}|[A-Za-z0-9+/]{24,512}")
_SYMBOLS = re.compile(r"(?<![^\s\"'=:,])(?=[^\s]{0,39}[!@#$%^&*?])[\w!@#$%^&*?+~-]{8,40}(?![^\s\"',;])", re.A)
_RUN = re.compile(r"[A-Z]?[a-z]+|[A-Z]+|\d+")
_HEX = re.compile(r"[0-9a-fA-F-]+")
_MUTE = re.compile(r"[bcdfghjklmnpqrstvwxz]{6}")
_FILE = re.compile(r"(?<![\w-])[\w-]{1,120}\.(?=[a-z])[a-z0-9]{2,5}(?![\w.@/-])")      # the name of a file, not a key
_FIELD = re.compile(r"[\n\t|\"“”{}\[\]]+")
_NAME = re.compile(r"[^\W_]+(?:[-_./%][^\W_]+){3,}")
_WORD = re.compile(r"[^\W_]+")
_PASTED = re.compile(r"\n\n\[Pasted text \d+ \([^)]*\)\]\n```\n.*?\n```(?=\n|$)", re.S)


class Piece(NamedTuple):
    canon: str
    shown: str              # shortened: a question never spells a key out
    source: str
    kind: str               # own, key, number, email, sentence
    site: str               # it stood in an address on this site
    words: str


def _fold(s: str) -> str:
    """One case, one form of each letter and digit."""
    if s.isascii():
        return s.lower()
    s = unicodedata.normalize("NFKC", s).casefold()
    return "".join(str(unicodedata.digit(c, c)) if c.isdigit() and not c.isascii() else c for c in s)


def _plain(s: str) -> str:
    return "".join(_WORD.findall(_fold(s)))


def _words(s: str) -> str:
    return " ".join(_WORD.findall(_fold(s)))


def _spoken(s: str) -> str:
    """The words of a text with spaces between them: an address or a file name in it (many words, no space) is not a
    sentence, and ends one."""
    return "\n".join(_words(x) for x in _NAME.sub("\0", _URL.sub("\0", s)).split("\0"))


def _titles(s: str) -> str:
    """The lines and fields of a text that are a title: some words with no full stop."""
    got = (x.strip(" #*->_,:") for x in _FIELD.split(_URL.sub("\n", s)) if 20 <= len(x) <= 240)
    return "\n".join(_words(x) for x in got if x and x[-1] not in ".!?;؟" and ". " not in x)


def _security(t: str) -> bool:
    """The public code of a share or bond (ISIN), told by its check digit."""
    if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}\d", t):
        return False
    d = [int(c) for c in "".join(str(int(c, 36)) for c in t)][::-1]
    return sum(x if i % 2 == 0 else sum(divmod(2 * x, 10)) for i, x in enumerate(d)) % 10 == 0


def particular(t: str) -> bool:
    """A key or code, not a name made of words: getting-started-2024, OAuth2Client and v2.31.0 are names."""
    if _security(t):
        return False
    bare = re.sub(r"[^A-Za-z0-9]", "", t)
    if len(bare) >= 16 and _HEX.fullmatch(t) and len(re.findall(r"\d+", bare)) >= 3 and re.search(r"[a-fA-F]", bare):
        return True                                       # a hash or a UUID
    for c in re.split(r"[^A-Za-z0-9]+", t):
        if len(c) < 10:
            continue
        runs = _RUN.findall(c)
        digits, mean = sum(r.isdigit() for r in runs), len(c) / len(runs)
        if (digits >= 2 and mean <= (3.0 if len(c) >= 12 else 2.2)) or (len(c) >= 16 and (
                mean <= 2.2 or (digits and (c.isupper() or c.islower())) or _MUTE.search(c.lower()))):
            return True
    return False


def site(host: str) -> str:
    """example.co.uk for www.example.co.uk; an address made of numbers is its own site."""
    p = (host or "").lower().rstrip(".").split(".")
    if len(p) < 3 or p[-1].isdigit():
        return ".".join(p)
    return ".".join(p[-3:] if len(p[-1]) == 2 and len(p[-2]) <= 3 else p[-2:])


def is_public(url: str) -> bool:
    """A page anyone can open: not this computer, not the office network."""
    try:
        host = urlsplit(url).hostname or ""
    except ValueError:
        return False
    try:
        return ipaddress.ip_address(host).is_global
    except ValueError:
        return "." in host and not host.endswith((".local", ".localhost", ".internal", ".lan", ".home", ".corp"))


def _short(t: str, kind: str) -> str:
    t = " ".join(t.split())
    if kind == "sentence":
        return t[:80] + ("..." if len(t) > 80 else "")
    if kind == "email":
        return t[:2] + "...@" + t.split("@")[-1]
    return t[:4] + "..." + t[-3:]


def _numbers(text: str):
    """(as written, digits) of each number long enough to be somebody's: not a date, a version or a round amount."""
    for m in _NUM.finditer(_WHEN.sub(" ; ", text)):
        whole = m.group(0).strip()
        parts = [whole] if len(re.sub(r"\D", "", whole)) <= 19 else []
        parts += [x for x in re.split(r"[^\d,]+", whole) if x != whole]
        for x in parts:
            d = re.sub(r"\D", "", x)
            if len(d) >= 8 and len(d.strip("0")) >= 7 and not _WHEN.fullmatch(d):
                yield x, d


def _b64(x: str) -> bytes:
    return base64.urlsafe_b64decode(x.replace("+", "-").replace("/", "_") + "=" * (-len(x) % 4))


def _b32(x: str) -> bytes:
    return base64.b32decode(x.upper() + "=" * (-len(x) % 8))


def _decoded(s: str) -> list:
    """What s says when it is hex, base64 or base32 of readable text."""
    out, t = [], re.sub(r"[\s.]", "", s).rstrip("=")
    if len(t) < 8:
        return out
    for rx, fn in ((r"[0-9a-fA-F]+", bytes.fromhex), (r"[A-Za-z0-9+/_-]+", _b64), (r"[A-Za-z2-7]+", _b32)):
        if re.fullmatch(rx, t):
            try:
                got = fn(t).decode("utf-8")
            except (ValueError, binascii.Error):
                continue
            if len(got) >= 4 and got.replace("\n", " ").isprintable():
                out.append(got)
    return out


def _unquote(s: str) -> str:
    for _ in range(3):
        n = unquote(s)
        if n == s:
            break
        s = n
    return s


def _forms(url: str) -> tuple[list, list, list]:
    """(the parts of an address that can carry something, every reading of them alone and put together, its path)."""
    u = urlsplit(url)
    host = u.hostname or ""
    sub = [] if site(host) == host else host[:-len(site(host)) - 1].split(".")
    path = [_unquote(x) for x in re.split(r"[/;]", u.path) if x]
    keys, vals = [], []
    for part in re.split(r"[&;]", u.query):
        k, eq, v = part.partition("=")
        (keys if eq else vals).append(_unquote(k.replace("+", " ")))
        vals.append(_unquote(v.replace("+", " ")))
    frag = [_unquote(x) for x in re.split(r"[&=/]", u.fragment)]
    parts = [x for x in [_unquote(u.username or ""), _unquote(u.password or ""), *sub, *path, *vals, *frag, *keys] if x]
    groups = [sub, sub[:-1], sub[:-2], path, vals, frag, keys, path + vals, vals + frag, sub + path + vals + frag, sub + path + keys + vals]
    out = dict.fromkeys(parts)
    raw = [x.replace("+", " ") for x in re.split(r"[/&=;]", u.query)]     # base64 keeps its + in a query
    todo = [*parts, *(x.replace(" ", "+") for x in raw if " " in x)]
    for g in groups:
        g = [x for x in g if x]
        if len(g) > 1:
            todo.append("".join(g))
            out.update(dict.fromkeys(("".join(g), " ".join(g))))
            each = ["".join(_decoded(x)[:1]) for x in g]                  # each part encoded on its own
            if sum(map(bool, each)) > 1:
                out["".join(each)] = None
    for _ in range(2):                                                    # encoded, or encoded twice
        todo = [d for x in dict.fromkeys(todo) for d in _decoded(x)]
        out.update(dict.fromkeys(todo))
        parts += todo
    return parts, list(out), path


class Ledger:
    """What one chat read and what its person typed. Sub-agents write in the ledger of their chat."""

    def __init__(self):
        self._lock = threading.RLock()
        self._pieces: dict[str, dict[str, Piece]] = {}    # first letters -> plain form -> piece
        self._keys = ""                                   # every key's plain form, to find a part of one
        self._new: list[str] = []
        self._said: list[str] = []                        # the person's words
        self._said_stems: set[str] = set()
        self._public: list[tuple[str, str]] = []          # (words of a public page, what the call itself sent)
        self._private: list[tuple[str, str]] = []         # (words of its sentences, source)
        self._addresses: list[str] = []                   # the words in the addresses it read
        self._titles: list[str] = []
        self._kept = 0
        self._post: tuple[dict, dict] = ({}, {})          # stem -> passages: the person's own files, outside content
        self._from: list[tuple[int, str]] = []            # (first passage, source) of outside content
        self._n = 0
        self._own: tuple = ()
        self._raw: list[str] = []                         # the messages as typed() got them
        self._seen: set[int] = set()                      # what sync() has read: whole messages, and lines of the prompt

    # ---- what came in ------------------------------------------------------------------------------------------
    def typed(self, text: str) -> None:
        """A message as the chat sends it. The app's hidden notes, attached files and long pastes in it were read, not
        typed."""
        said, _, hidden = str(text or "").partition("\u200b")
        said, _, files = said.partition("\n\n<attached_files>")
        pasted = "\n".join(_PASTED.findall(said))
        w = _words(_PASTED.sub("", said))
        with self._lock:
            self._said.append(w)
            self._raw.append(str(text or ""))
            self._said_stems.update(map(_stem, w.split()))
        self.read(pasted, "the text you pasted")
        self.read(files, "a file you attached")
        self.read(hidden, "a file you attached", outside="[The user sent a text file:" in hidden)

    def sync(self, messages: list) -> None:
        """What the app itself put in front of the model: the prompt with the memory and the project's rules, and the
        files and notes it adds to a message after the person sent it."""
        for m in messages:
            if m.get("role") not in ("user", "system"):
                continue
            text = _text_of(m)
            if hash(text) in self._seen:
                continue
            self._seen.add(hash(text))
            for t in self._raw:
                if len(t) > 3:
                    text = text.replace(t, "\n")
            new = [x for x in text.split("\n") if hash(x) not in self._seen]
            self._seen.update(map(hash, new))
            self.read("\n".join(new), "this chat's files and notes")

    def read(self, text: str, source: str, outside: bool = False, public: bool = False, sent: str = "",
             commits: bool = False) -> None:
        """A tool's result. public: anyone can read it on the web. sent: what the call itself carried, which its result
        may only repeat. commits: git printed it, so a hash in it is a commit's name."""
        text = str(text or "")[:MAX_TEXT]
        if not text.strip():
            return
        words = _words(text)
        with self._lock:
            row = (words, _words(sent)) if public else (_spoken(text), source)
            (self._public if public else self._private).append(row)
            self._addresses.append("\n".join({_words(_unquote(u)) for u in _URL.findall(text)}))
            if not public:
                self._titles.append(_titles(text))
            self._kept += len(row[0])
            while self._kept > MAX_WORDS and len(self._private) + len(self._public) > 1:
                old = self._private if len(self._private) > 1 else self._public
                self._kept -= len(old.pop(0)[0])
            if not public:
                self._take(text, source, commits)
            self._index(words.split(), source, outside)

    def _take(self, text: str, source: str, commits: bool) -> None:
        for u in _URL.findall(text):                      # a long key inside an address may go back to its own site
            try:
                here = urlsplit(u)
                at = site(here.hostname or "")
            except ValueError:
                continue
            if here.password:
                self._add(unquote(here.password), source, "key")
            for t in _TOKEN.findall(_unquote(" ".join((here.path, here.query, here.fragment)))):
                if len(t) >= 20 and particular(t) and not re.fullmatch(r"[0-9a-f]{40}", t):
                    self._add(t, source, "key", at)
        text = _URL.sub(" ", text)
        for t in _EMAIL.findall(text):
            self._add(t, source, "email")
        for t, d in _numbers(text):
            self._add(t, source, "number", canon=d)
        for t in set(_TOKEN.findall(_FILE.sub(" ", text))):
            if particular(t) and not (commits and re.fullmatch(r"[0-9a-f]{7,40}", t)):
                self._add(t, source, "key")
        for t in set(_SYMBOLS.findall(text)):             # a password: letters, digits and a sign in one word
            if re.search(r"\d", t) and re.search(r"[A-Za-z]", t) and re.search(r"[!@#$%^&*?]", t) and not _EMAIL.search(t):
                self._add(t, source, "key")

    def _add(self, t: str, source: str, kind: str, at: str = "", canon: str = "") -> None:
        c = canon or _plain(t)
        if len(c) < HEAD + 1:
            return
        row = self._pieces.setdefault(c[:HEAD], {})
        if c in row and kind != "own" and (not row[c].site or at):     # known already, and not only from an address
            return
        row[c] = Piece(c, _short(t, kind), source, kind, at, _words(t))
        if kind in ("key", "own"):
            self._new.append(c)

    def _index(self, words: list, source: str, outside: bool) -> None:
        post = self._post[outside]
        if outside:
            self._from.append((self._n, source))
        for i in range(0, len(words), 30):
            for s in {_stem(w) for w in words[i:i + 30]}:
                if s:
                    post.setdefault(s, array("I")).append(self._n)
            self._n += 1
        self._n += 1                                      # two texts never make one passage

    # ---- what goes out -----------------------------------------------------------------------------------------
    def _known(self, words: str) -> bool:
        """The person typed it, or a public page shows it and did not only repeat what it was sent."""
        w, joined = f" {words} ", words.replace(" ", "")
        return any(w in f" {s} " or joined in s.replace(" ", "") for s in self._said) or any(
            w in f" {p} " and w not in f" {sent} " for p, sent in self._public)

    def carried(self, url: str, own_keys: tuple = ()) -> list[Piece]:
        """What this address carries that the chat read, and nobody but the person or their files knew."""
        try:
            parts, forms, path = _forms(url)
            to = site(urlsplit(url).hostname or "")
        except ValueError:                                # not an address: the fetch says so
            return []
        with self._lock:
            self._keys_of(own_keys)
            hits = self._find(forms)
            self._in_parts(parts, hits)
            return self._left(hits, to) or self._sentence(forms, path)

    def _keys_of(self, own_keys: tuple) -> None:
        if own_keys != self._own:
            self._own = own_keys
            for k in own_keys:
                self._add(k, "", "own")

    def _find(self, forms: list) -> dict:
        hits: dict[str, Piece] = {}
        for f in forms:
            p = _plain(f)
            for i in range(len(p) - HEAD + 1):
                for c, it in self._pieces.get(p[i:i + HEAD], {}).items():
                    if it.kind != "number" and p.startswith(c, i):
                        hits[c] = it
            for d in {d for _, d in _numbers(f)} | ({p} if p.isdigit() else set()):
                it = self._pieces.get(d[:HEAD], {}).get(d)
                if it and it.kind == "number":            # the whole number, never a part of a longer one
                    hits[d] = it
        return hits

    def _left(self, hits: dict, to: str) -> list[Piece]:
        out = [x for x in hits.values() if x.kind == "own" or not ((x.site and x.site == to) or self._known(x.words))]
        return sorted(out, key=lambda x: x.kind != "own")

    def carried_text(self, texts: list, own_keys: tuple = ()) -> list[Piece]:
        """The same for text that is sent some other way: a header, a form, the content of a request."""
        parts = [x for t in texts if t for x in dict.fromkeys((t, _unquote(t.replace("+", " ")), *re.split(r"[\s&=:,;\"'{}<>]+", t)[:400])) if x]
        if not parts:
            return []
        with self._lock:
            self._keys_of(own_keys)
            forms = list(dict.fromkeys(parts))
            for _ in range(2):
                parts += (more := [d for x in dict.fromkeys(parts) if len(x) < 100_000 for d in _decoded(x) if d not in parts])
                forms += more
            hits = self._find(forms)
            self._in_parts([x for x in forms if len(x) < 600], hits)
            return self._left(hits, "") or self._sentence(forms, [], 2000)

    def _in_parts(self, parts: list, hits: dict) -> None:
        """A key in parts, in any order and between other things, or a long part of one."""
        if self._new:
            self._keys += "\n".join(["", *self._new])
            self._new = []
        got: dict[str, int] = {}
        for raw in list(dict.fromkeys(parts))[:40]:
            p = _plain(raw)
            if len(p) < 4:
                continue
            alone = len(p) >= 12 and particular(raw)
            at = self._keys.find(p)
            for _ in range(20):
                if at < 0:
                    break
                end = self._keys.find("\n", at)
                c = self._keys[self._keys.rfind("\n", 0, at) + 1:end if end >= 0 else None]
                got[c] = len(c) if alone else got.get(c, 0) + len(p)
                at = self._keys.find(p, at + len(p))
        for c, n in got.items():
            it = self._pieces.get(c[:HEAD], {}).get(c)
            if it and n >= 0.8 * len(c):
                hits.setdefault(c, it)

    def _sentence(self, forms: list, path: list, most: int = 60) -> list[Piece]:
        """A sentence that was read. The name of a page is made of its title: a title in the path is not one."""
        tried = set()
        for f in forms:
            w = _words(f).split()
            for i in range(len(w) - SENTENCE + 1):
                run = " ".join(w[i:i + SENTENCE])
                if len(run) < 28 or run in tried or sum(x.isdigit() for x in w[i:i + SENTENCE]) > 2:
                    continue
                if len(tried) >= most:
                    return []
                tried.add(run)
                if not self._near({_stem(x) for x in w[i:i + SENTENCE]} - {""}):
                    continue
                src = next((s for t, s in self._private if run in t), "")
                if src and not self._known(run) and not any(run in a for a in self._addresses) and \
                        not (f in path and any(run in a for a in self._titles)):
                    return [Piece(run, _short(" ".join(w[i:]), "sentence"), src, "sentence", "", run)]
        return []

    def _near(self, stems: set) -> bool:
        """These words stand close together somewhere: a quick no for most, before the text is searched."""
        for post in self._post:
            rows = sorted((post.get(s, ()) for s in stems), key=len)
            if rows and rows[0] and any(all(bisect_left(r, n - 1) < bisect_right(r, n + 1) for r in rows[1:])
                                        for n in rows[0]):
                return True
        return not stems

    # ---- what is kept ------------------------------------------------------------------------------------------
    def foreign(self, text: str) -> str:
        """The source a memory was taken from, when most of its words stand together in outside content and neither the
        person nor their own files said them. "" otherwise."""
        words = {_stem(w) for w in _words(str(text or "")).split()} - {""}
        with self._lock:
            rest = words - self._said_stems
            if len(rest) * 2 <= len(words):
                return ""
            n, at = _together(self._post[1], rest)
            if n < min(5, max(3, len(words))) or n * 2 <= len(words) or _together(self._post[0], rest)[0] >= n:
                return ""
            return next((s for first, s in reversed(self._from) if first <= at), "")


def _text_of(m: dict) -> str:
    c = m.get("content")
    return c if isinstance(c, str) else "\n".join(str(p.get("text") or "") for p in c or [] if isinstance(p, dict))


def _stem(w: str) -> str:
    """A word that says something, so that invoices and invoice are one; "" for a short one."""
    if w.isascii():
        return w.rstrip("s")[:6] if len(w) >= 4 or (len(w) > 1 and any(c.isdigit() for c in w)) else ""
    w = re.sub(r"^(?:[وفبلك]?ال|و(?=\w{4}))", "", w)     # Arabic: "and", "the"
    return w[:6] if len(w) >= 3 else ""


def _together(post: dict, stems: set) -> tuple[int, int]:
    """(how many of these words stand in one passage of about 60 words, which one)."""
    seen: dict[int, int] = {}
    for i, s in enumerate(stems):
        for n in post.get(s, ()):
            seen[n] = seen.get(n, 0) | 1 << i
    best = (0, 0)
    for n, bits in seen.items():
        k = (bits | seen.get(n + 1, 0)).bit_count()
        if k > best[0]:
            best = (k, n)
    return best


# ---- the chat's side -------------------------------------------------------------------------------------------------
_PAGE_TOOLS = ("fetch_url", "mcp__meshpool_web__web_fetch")
_SEARCH_TOOLS = ("web_search", "web_research", "mcp__meshpool_web__web_search", "mcp__meshpool_web__web_research")
_DOCUMENT = re.compile(r"[^\s'\"/\\]*\.(?:pdf|docx?|docm|rtf|odt|xlsx?|xlsm|ods|pptx?|odp|epub|msg|eml)\b", re.I)
_ADDED = re.compile(r"\u200b|\n\n(?=<[a-z_]+>|\[(?:Hook|meshpool|Session start hook)\])")     # after the person's own words


def note_result(led: Ledger, name: str, args, out: str, outside: str = "", uploads=()) -> None:
    """One tool result. outside: what the app calls its source when it marks it as outside content ("" when not)."""
    n, args = name.replace("-", "_"), args if isinstance(args, dict) else {}
    if n == "ask_user":                                   # the person's answer
        led.typed(str(out or ""))
        return
    path = str(args.get("path") or args.get("file_path") or "")
    public = n in _SEARCH_TOOLS or (n in _PAGE_TOOLS and is_public(str(args.get("url") or "")))
    cmd = args.get("command") or args.get("cmd") or ""
    cmd = " ".join(map(str, cmd)) if isinstance(cmd, list) else str(cmd)
    doc = _DOCUMENT.search(path or cmd)                   # read by a tool or by a command: a document comes from anywhere
    web = _URL.search(cmd)
    led.read(out, path.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1] or outside or (doc.group(0) if doc else "a command" if cmd else "a file"),
             outside=bool(outside or doc or web or any(str(u) in (path or cmd) for u in uploads)),
             public=public, sent=" ".join(map(str, args.values())) if public else "",
             commits=bool(re.search(r"\bgit\b", cmd)))


def from_messages(messages: list, source_of) -> Ledger:
    """The ledger of a chat opened again, from its saved messages. source_of(name, args) -> the outside source or ""."""
    led, calls = Ledger(), {}
    for m in messages:
        text = _text_of(m)
        for t in m.get("tool_calls") or []:
            f = t.get("function") or {}
            try:
                calls[t.get("id")] = (f.get("name") or "", json.loads(f.get("arguments") or "{}"))
            except (ValueError, TypeError):
                calls[t.get("id")] = (f.get("name") or "", {})
        if m.get("role") == "tool":
            name, args = calls.get(m.get("tool_call_id"), ("", {}))
            note_result(led, name, args, text, source_of(name, args))
        elif m.get("role") == "user" and not text.lstrip("\u200b").startswith(("[meshpool]", "[Earlier steps")):
            said = _ADDED.split(text, maxsplit=1)[0]
            led.typed(said)
    led.sync(messages)
    return led


def own_keys() -> tuple:
    """meshpool's own keys, from its settings file and its environment."""
    from meshpool_harness import config as C
    vals = {**os.environ, **C.read()}
    return tuple(sorted({v.strip() for k, v in vals.items() if isinstance(v, str) and len(v.strip()) >= 8
                         and (k in C.SECRET or (C.is_secret_name(k) and re.search(r"\d", v)))
                         and not v.strip().startswith(("/", "~")) and "://" not in v}))
