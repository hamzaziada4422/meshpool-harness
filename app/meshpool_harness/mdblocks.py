"""One reader of Markdown for the files meshpool writes itself: make_document, make_pdf and the Word edit steps.

Each had its own line-by-line reader that knew a different small part of Markdown: "5 * 3 * 2" lost its signs, a list
started again at 1 after a sub-point, "__must__" and "<br>" were printed, an address became one line. Here the text is
read once into blocks (blocks) and spans (spans), as a person would read it: what is not Markdown is kept as written.
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass, field, replace

from meshpool_harness import mdlines as L
from meshpool_harness.mdstars import is_pattern

# ---------- inline text -------------------------------------------------------------------------------------------


@dataclass
class Span:
    text: str = ""
    bold: bool = False
    italic: bool = False
    code: bool = False
    strike: bool = False
    under: bool = False
    pos: str = ""                  # "sub", "sup" or ""
    link: str = ""
    br: bool = False               # a line break (text is "\n")
    note: str = ""                 # a footnote's label

    def look(self) -> tuple:
        return (self.bold, self.italic, self.code, self.strike, self.under, self.pos, self.link, self.br, self.note)


_PUNCT = set("!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~")
_TAGS = {"b": "bold", "strong": "bold", "i": "italic", "em": "italic", "u": "under", "ins": "under", "s": "strike",
         "del": "strike", "strike": "strike", "code": "code", "kbd": "code", "sub": "sub", "sup": "sup"}
_PLAIN_TAGS = {"span", "font", "small", "mark", "center", "div", "p", "big"}      # their text only
_TAG = re.compile(r"<(/?)([A-Za-z]+)(?:\s+[^<>]*)?\s*/?>")
_AUTO = re.compile(r"<((?:https?://|mailto:)[^\s<>]+|[\w.+-]+@[\w-]+(?:\.[\w-]+)+)>")
_BARE = re.compile(r"https?://[^\s<>\"|*`]+")
_ENTITY = re.compile(r"&(?:#\d{1,7}|#[xX][0-9a-fA-F]{1,6}|[A-Za-z][A-Za-z0-9]{1,31});")
_NOTE = re.compile(r"\[\^([^\]\s]+)\]")
_DEST = r"<?((?:[^\s()<>]|\([^\s()]*\))+)>?(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*"
_LINK = re.compile(r"\[((?:[^\[\]\\]|\\.|\[[^\[\]]*\])+)\]\(\s*" + _DEST + r"\)")
_REF = re.compile(r"\[((?:[^\[\]\\]|\\.)+)\]\[([^\[\]]+)\]")
_DUNDER = re.compile(r"__(?:init|main|name|file|all|dict|doc|str|repr|call|new|slots|version|enter|exit)__")
# A Windows path: C:\..., \\server\..., %TEMP%\..., or a word with a backslash before a letter (src\app\_old). Its folders
# may have a space in them. Every backslash is part of it: the last one in "C:\Users\a\.cfg" does not escape the full stop.
_SEG = r"[^\s\\/:*?\"<>|`]"
_PATH = re.compile(r"(?:[A-Za-z]:\\|\\\\(?=[\w.$-]+\\\w)|(?:%\w+%|~|\.{1,2})\\(?=[\w.])|(?=[\w.-]+(?:\\[\w.-]+)*?\\[^\W_])[\w.-]+\\+)"
                   rf"(?:{_SEG}+(?: {_SEG}+|(?: [A-Z0-9(&-]{_SEG}*)+)?\\+)*[^\s<>\"|`]*")
_CLOSING = re.compile(r"(?<![\\*_~])(?:\*{1,3}|_{1,3}|~~)(?=[^\w\\]*$)")       # the marks after a path in bold: **C:\Data**
IMAGE = re.compile(r"!\[([^\]]*)\]\(\s*<?([^)<>]+?)>?(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)")


def web(url: str) -> bool:
    return bool(re.match(r"(?i)(?:https?://|mailto:|tel:)\S+$", url or ""))


def _flank(prev: str, nxt: str, ch: str) -> tuple[bool, bool]:
    """(can open, can close) for a run of marks between these two characters. A sign between two figures or letters
    ("5*3*2", "a*b") is a sign, and an underscore inside a word (my_file) is part of it."""
    sp_a, sp_b = not prev or prev.isspace(), not nxt or nxt.isspace()
    pu_a, pu_b = bool(prev) and _is_punct(prev), bool(nxt) and _is_punct(nxt)
    left = not sp_b and (not pu_b or sp_a or pu_a)
    right = not sp_a and (not pu_a or sp_b or pu_b)
    if ch == "**":                                         # "**Label:**text" is bold too, as people write it
        return not sp_b, not sp_a
    if ch == "_":
        return left and (not right or pu_a), right and (not left or pu_b)
    return left, right


def _is_punct(c: str) -> bool:
    return c in _PUNCT or (not c.isalnum() and not c.isspace() and ord(c) > 127)


def _path(s: str, i: int = 0) -> tuple[str, int] | None:
    """(the path as it is shown, where it ends) when a Windows path starts at i."""
    if i and (s[i - 1].isalnum() or s[i - 1] == "\\"):
        return None
    m = _PATH.match(s, i)
    if not m:
        return None
    p = m.group(0)
    if c := _CLOSING.search(p):
        p = p[:c.start()]
    end = i + len(p)
    return (p.replace("\\\\", "\\") if re.match(r"[A-Za-z]:\\\\", p) else p), end      # C:\\Users: each one typed twice


def _ends_in_path(s: str) -> bool:
    return s.endswith("\\") and any(m.end() == len(s) for m in _PATH.finditer(s))


_EXPONENT = re.compile(r"[-\u2212+]?(?:\d|[(\[{]|[^\W\d_](?![^\W\d_]|\*\*))|[-\u2212+][^\W\d_]")


def _is_power(s: str, i: int, j: int, bold: bool) -> bool:
    """The two stars s[i:j] raise to a power: x**2, (1 + r)**n, 2**(n - 1), rate**years. They stand between a value and an
    exponent, and the next pair does not close a bold text begun here, as in "(note)**important** text"."""
    word = re.search(r"(?:[^\W_]+|[)\]}])$", s[max(0, i - 40):i])
    if not word or not (s[j].isalnum() or s[j] in "([{-\u2212+"):
        return False
    w = word.group(0)
    if not (_EXPONENT.match(s, j) or not w.isalpha() or (len(w) == 1 and w.isascii())):
        return False                                       # "un**believ**able"
    k = s.find("**", j)
    while k >= 0:
        end = k + 2
        while s[end:end + 1] == "*":
            end += 1
        if s[k - 1].isspace():                             # a bold text begins there: this pair closes the one that is open
            return not bold
        after = s[end:end + 1]
        if not (after.isalnum() or (after and after in "([{-\u2212+")):
            return bold                                    # that pair closes: the text that is open, or one begun here
        k = s.find("**", end)
    return not bold


def _is_times(s: str, i: int, j: int, bold: bool, italic: bool) -> bool:
    """The stars s[i:j] are a sign in a sum: 5*3, 2**3, (1 + g)*(1 - t), (100 + 20)*1.14. bold, italic: such a mark is
    open before it, so "*f*(x)" stays a slanted f."""
    prev, nxt, one = s[i - 1] if i else "", s[j] if j < len(s) else "", j - i == 1
    if not prev or not nxt:
        return False
    if j - i == 2 and _is_power(s, i, j, bold):
        return True
    if prev.isdigit() and nxt.isdigit() or (one and prev.isalnum() and nxt.isalnum()):
        return True
    if j - i > 2 or (bold if not one else italic):
        return False
    if prev in ")]}%":
        if nxt.isdigit() or (one and nxt in "([{$\u20ac\u00a3"):
            return True
        if one and nxt.isalpha():                          # "(CF)*rate*(1 - t)", but "(note) and (a)*slanted* text" is slanted
            m = re.search(r"(?<!\s)\*|\*(?!\s)", s[j:])    # "qty * price" is a sign too, and closes nothing
            return not m or bool(re.match(r"\*[\w(\[{]", s[j + m.start():]))
        return False
    return nxt in "([{" and (prev.isalnum() if one else prev.isdigit())


def _tokens(s: str, refs: dict) -> list:
    """The text cut into ("text", str), ("run", mark, count, opens, closes) and ("span", Span) pieces; a tag is
    ("tag", name, closing)."""
    out: list = []
    buf: list[str] = []

    def flush():
        if buf:
            out.append(["text", "".join(buf)])
            buf.clear()

    def add(piece):
        flush()
        out.append(piece)
    i, n = 0, len(s)
    slashes = "\\" in s
    on = {1: False, 2: False}                              # slanted and bold marks open so far
    while i < n:
        c = s[i]
        if slashes and (got := _path(s, i)):
            buf.append(got[0])
            i = got[1]
            continue
        if c == "\\" and i + 1 < n:
            if s[i + 1] == "\n":
                add(["span", Span("\n", br=True)])
                i += 2
                continue
            if s[i + 1] in _PUNCT:
                buf.append(s[i + 1])
                i += 2
                continue
        elif c == "\n":
            add(["span", Span("\n", br=True)])
            i += 1
            continue
        elif c == "`":
            m = re.match(r"(`+)(?!`)(.+?)(?<!`)\1(?!`)", s[i:], re.S)
            if m:
                body = m.group(2)
                if body.startswith(" ") and body.endswith(" ") and body.strip():
                    body = body[1:-1]
                add(["span", Span(body.replace("\n", " "), code=True)])
                i += m.end()
                continue
        elif c == "<":
            if m := _AUTO.match(s, i):
                u = m.group(1)
                add(["span", Span(re.sub(r"^mailto:", "", u), link=u if "://" in u or u.startswith("mailto:") else "mailto:" + u)])
                i = m.end()
                continue
            if m := _TAG.match(s, i):
                name = m.group(2).lower()
                if name == "br":
                    add(["span", Span("\n", br=True)])
                    i = m.end()
                    continue
                if name in _TAGS or name in _PLAIN_TAGS:
                    add(["tag", name, bool(m.group(1))])
                    i = m.end()
                    continue
        elif c == "&":
            if m := _ENTITY.match(s, i):
                got = html.unescape(m.group(0))
                if got != m.group(0):
                    buf.append(got)
                    i = m.end()
                    continue
        elif c == "!" and (m := IMAGE.match(s, i)):
            buf.append(m.group(1))                         # a picture inside a line of a cell or heading: its words
            i = m.end()
            continue
        elif c == "[":
            if (m := _NOTE.match(s, i)) and m.group(1) in refs.get("notes", {}):
                add(["span", Span("", note=m.group(1))])
                i = m.end()
                continue
            m = _LINK.match(s, i)
            url = m.group(2) if m else ""
            if m is None and (r := _REF.match(s, i)) and r.group(2).lower() in refs.get("links", {}):
                m, url = r, refs["links"][r.group(2).lower()]
            if m and (web(url) or not re.match(r"[A-Za-z][\w+.-]*:", url)):
                words = spans(m.group(1), refs)
                shown = "".join(x.text for x in words)
                for x in words:
                    add(["span", replace(x, link=url if web(url) else "")])
                if not web(url) and not url.startswith("#") and url.rsplit("/", 1)[-1].lower() not in shown.lower():
                    buf.append(f" ({url})")                # a file named in a link: its name is kept
                i = m.end()
                continue
        elif c == "h" and (i == 0 or not s[i - 1].isalnum()) and (m := _BARE.match(s, i)):
            u = m.group(0).rstrip(".,;:!?'")
            while u.endswith(")") and u.count(")") > u.count("("):
                u = u[:-1].rstrip(".,;:!?'")
            u = re.split(r"\]\(|\]$", u)[0].rstrip("_~")
            add(["span", Span(u, link=u)])
            i += len(u)
            continue
        elif c in "*_~":
            if c == "_" and (m := _DUNDER.match(s, i)):
                buf.append(m.group(0))
                i = m.end()
                continue
            j = i
            while j < n and s[j] == c:
                j += 1
            k = j - i
            prev, nxt = s[i - 1] if i else "", s[j] if j < n else ""
            opens, closes = _flank(prev, nxt, "**" if c == "*" and k > 1 else c)
            if c == "~":
                usable = k == 2
            elif c == "_":
                usable = k <= 3                            # ____ is a line to write on
            else:
                usable = k <= 3 and not is_pattern(s, i, j) and not _is_times(s, i, j, on[2], on[1])
            if usable and (opens or closes):
                if c == "*":
                    for w in (1, 2) if k == 3 else (k,):
                        on[w] = opens if not closes else not on[w]
                add(["run", c, k, opens, closes])
            else:
                buf.append(s[i:j])
            i = j
            continue
        buf.append(c)
        i += 1
    flush()
    return out


def spans(text: str, refs: dict | None = None) -> list[Span]:
    """The text as spans, each with its look. Marks with no partner are text."""
    refs = refs or {}
    toks = _tokens(text or "", refs)
    look = [dict() for _ in toks]                          # what each piece has on, by index
    drop: dict[int, int] = {}                              # marks used up, by run
    stack: list[int] = []
    for i, t in enumerate(toks):
        if t[0] != "run":
            continue
        ch, closes = t[1], t[4]
        while closes and t[2] - drop.get(i, 0) > 0:
            j = next((j for j in reversed(stack) if toks[j][1] == ch and toks[j][2] - drop.get(j, 0) > 0
                      and not ((toks[j][4] or t[3]) and (toks[j][2] + t[2]) % 3 == 0 and toks[j][2] % 3)), None)
            if j is None:
                break
            left, mine = toks[j][2] - drop.get(j, 0), t[2] - drop.get(i, 0)
            if ch == "~":
                use = 2
            else:
                use = 2 if left >= 2 and mine >= 2 else 1
            name = "strike" if ch == "~" else ("bold" if use == 2 else "italic")
            for k in range(j + 1, i):
                look[k][name] = True
            drop[j] = drop.get(j, 0) + use
            drop[i] = drop.get(i, 0) + use
            stack[:] = [x for x in stack if x <= j and toks[x][2] - drop.get(x, 0) > 0]
        if t[3] and t[2] - drop.get(i, 0) > 0:
            stack.append(i)
    opened: list[tuple[int, str]] = []                     # HTML tags, matched by name
    for i, t in enumerate(toks):
        if t[0] != "tag" or t[1] not in _TAGS:
            continue
        if not t[2]:
            opened.append((i, t[1]))
            continue
        hit = next((k for k in range(len(opened) - 1, -1, -1) if opened[k][1] == t[1]), None)
        if hit is None:
            continue
        name = _TAGS[t[1]]
        for k in range(opened[hit][0] + 1, i):
            look[k][name] = True
        del opened[hit:]
    out: list[Span] = []
    for i, t in enumerate(toks):
        on = look[i]
        if t[0] == "text":
            sp = Span(t[1])
        elif t[0] == "span":
            sp = t[1]
        elif t[0] == "run":
            left = t[2] - drop.get(i, 0)
            if not left:
                continue
            sp = Span(t[1] * left)
        else:
            continue
        sp = replace(sp, bold=sp.bold or bool(on.get("bold")), italic=sp.italic or bool(on.get("italic")),
                     strike=sp.strike or bool(on.get("strike")), under=sp.under or bool(on.get("under")),
                     code=sp.code or bool(on.get("code")), pos=sp.pos or ("sub" if on.get("sub") else "sup" if on.get("sup") else ""))
        if out and not sp.br and not sp.note and out[-1].look() == sp.look():
            out[-1].text += sp.text
        else:
            out.append(sp)
    return out


def plain(text: str, refs: dict | None = None) -> str:
    """The words a reader sees, without marks."""
    return "".join(s.text for s in spans(text, refs))


# ---------- blocks ------------------------------------------------------------------------------------------------

@dataclass
class Item:
    number: int = 0
    task: bool | None = None                               # a tick box: ticked, empty, or none
    blocks: list = field(default_factory=list)


@dataclass
class Block:
    kind: str                                              # heading para list table code image quote rule toc page
    text: str = ""
    level: int = 0
    lines: list = field(default_factory=list)              # para: the lines that stay on their own line
    items: list = field(default_factory=list)
    ordered: bool = False
    mark: tuple = ()                                       # list: ("letter", "(", ")") for (a) (b); () for 1. 2. or bullets
    rows: list = field(default_factory=list)
    align: list = field(default_factory=list)              # table: "left", "right", "center" or "" per column
    src: str = ""
    blocks: list = field(default_factory=list)             # quote
    gap: int = 0                                           # empty lines typed before it past the first
    sign: bool = False                                     # the name under "Yours sincerely,": room to sign above it
    head: bool = True                                      # table: the first row names the columns
    caption: bool = False                                  # an all-italic line right under a picture or table


BULLET = re.compile(r"^([-*+]|[\u2022\u00b7\u25aa\u25e6\u2023\u25cf])\s+(.*)$")
NUMBER = re.compile(r"^(\d{1,4})[.)]\s+(.*)$")
_CLAUSE = re.compile(r"^(\(?)(\d{1,3}|[a-zA-Z]|[ivx]{2,5}|[IVX]{2,5})([.)])\s+(.*)$")       # "a." "(b)" "iii)" "(2)", as contracts count
# "1.1 The Landlord means", "2.3.1. Rent": a number of a clause inside clause 1 or 2.3
_POINT = re.compile(r"^(?:\*\*|__)?(\d{1,3}(?:\.\d{1,3})+)[.)]?(?:\*\*|__)?\s+(?:\*\*|__|[\"\u201c\u00ab'])*(\S)")
_NUMBERED = re.compile(r"^(?:#{1,6}\s+)?(?:\*\*|__)?(?:[^\W\d]+\s+)?(\d{1,3}(?:\.\d{1,3})*)(?=[.):\s*_]|$)")
# other ways to begin a point, seen twice or more in a paragraph: "1- ", "(أ) ", "ب. ", a long dash, a box, "§ 4"
_OTHER = re.compile(r"^(?:\d{1,3}[-\u2013/]\s+|\(?[\u0621-\u064a][).\-\u2013]\s+|\((?:\d{1,3}|[a-zA-Z]|[ivxIVX]{2,5})\)\s+"
                    r"|[\u2013\u2014\u2610-\u2612\u2713-\u2718\u25ba\u25b6\u27a4\u2192\u00a7\u2460-\u2473]\s*)(?=\S)")
_ROMAN = [""] + "i ii iii iv v vi vii viii ix x xi xii xiii xiv xv xvi xvii xviii xix xx".split()
_DIVIDER = re.compile(r"^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$")
_RULE = re.compile(r"^(?:-\s*){3,}$|^(?:\*\s*){3,}$|^_{3}$|^_ _ _$")
_FENCE = re.compile(r"^(`{3,}|~{3,})\s*(.*)$")
_HEAD = re.compile(r"^(#{1,6})\s+(.*?)(?:\s+#+)?\s*$")
_TOC = re.compile(r"(?i)^(?:\[\[?_?toc_?\]?\]|\{:toc\}|\[table of contents\])$")
_CONTENTS = re.compile(r"(?i)^(?:table of contents|contents|المحتويات|جدول المحتويات|الفهرس|فهرس المحتويات)$")
_PAGE = re.compile(r"(?i)^(?:\\(?:newpage|pagebreak)|<div[^>]*page-break[^>]*>\s*(?:</div>)?|\[page ?break\])$")
_LABEL = re.compile(r"^(?:\*\*[^*]{1,60}\*\*|__[^_]{1,60}__|[^\W\d][\w .()/&'\u2019-]{0,28}:(?=\s|$))")
_CLOSER = re.compile(r"(?i)^(?:yours (?:sincerely|faithfully|truly)|sincerely(?: yours)?|(?:kind|best|warm|warmest)(?: \w+)?"
                     r" regards|regards|respectfully(?: yours)?|with (?:kind|best) \w+|وتفضلوا بقبول.*|مع (?:خالص|أطيب) .*)[,،.]?$")
_ALERT = re.compile(r"^\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*$", re.I)


def split_row(line: str) -> list[str]:
    """The cells of a table row; an escaped pipe belongs to its cell."""
    s = line.strip()
    s = s[1:] if s.startswith("|") else s
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", s)]


def _is_table(lines: list[str], i: int) -> int:
    """2 when a table with a divider starts at line i, 1 for rows of cells whose divider was left out, else 0."""
    s = lines[i].strip()
    if "|" not in s or i + 1 >= len(lines):
        return 0
    nxt = lines[i + 1].strip()
    if "|" in nxt and _DIVIDER.match(nxt):
        return 2
    if s.startswith("|") and nxt.startswith("|") and s.endswith("|") and nxt.endswith("|") and not _DIVIDER.match(s):
        n = len(split_row(s))
        return 1 if n > 1 and n == len(split_row(nxt)) else 0
    return 0


def sign(number: int, mark: tuple) -> str:
    """What stands before an item of a numbered list: "3.", "(b)", "iv."."""
    if not mark:
        return f"{number}."
    kind, before, after = mark
    n = str(number)
    if kind in ("roman", "ROMAN") and number < len(_ROMAN):
        n = _ROMAN[number] if kind == "roman" else _ROMAN[number].upper()
    elif kind in ("letter", "LETTER") and 0 < number <= 26:
        n = chr((96 if kind == "letter" else 64) + number)
    return f"{before}{n}{after}"


def _clause(s: str, mark: tuple) -> tuple[int, str] | None:
    """(number, text) of a line that is an item of a list counted in `mark`'s way."""
    m = _CLAUSE.match(s)
    if not m or (m.group(1), m.group(3)) != mark[1:]:
        return None
    w, kind = m.group(2), mark[0]
    n = (int(w) if kind == "number" and w.isdigit() else
         _ROMAN.index(w) if kind == "roman" and w in _ROMAN[1:] else
         _ROMAN.index(w.lower()) if kind == "ROMAN" and w.isupper() and w.lower() in _ROMAN[1:] else
         ord(w) - 96 if kind == "letter" and len(w) == 1 and w.islower() else
         ord(w) - 64 if kind == "LETTER" and len(w) == 1 and w.isupper() else 0)
    return (n, m.group(4)) if n else None


def _clauses(lines: list[str], i: int) -> tuple:
    """The way a list counted with letters, Roman or bracketed figures counts, when one starts at line i; else (). The
    next item must follow: "A. Smith" and "(1) see note" alone are text."""
    s = lines[i].lstrip(" ")
    m = _CLAUSE.match(s)
    if not m or (m.group(1) and m.group(3) != ")") or (m.group(2).isdigit() and not m.group(1)):
        return ()
    ind = len(lines[i]) - len(s)
    for kind in ("number", "roman", "ROMAN", "letter", "LETTER"):
        mark = (kind, m.group(1), m.group(3))
        got = _clause(s, mark)
        if not got:
            continue
        empty = 0
        for ln in lines[i + 1:i + 60]:
            t = ln.lstrip(" ")
            if not t:
                empty += 1
                if empty > 1:
                    break
                continue
            k = len(ln) - len(t)
            nxt = _clause(t, mark) if abs(k - ind) < 2 else None
            if nxt:
                if nxt[0] == got[0] + 1:
                    return mark
                if _roman_in_letters(t, mark):             # (i) and (ii) under (a), typed at the same margin
                    continue
                break
            if k < ind or (empty and k < ind + 2) or _HEAD.match(t):
                break
            empty = 0
    return ()


def _roman_in_letters(s: str, mark: tuple) -> bool:
    """A line that starts (i), (v) or (x) in a list counted (a), (b): read as a Roman figure unless its letter is next."""
    m = _CLAUSE.match(s)
    return bool(m) and mark[:1] in (("letter",), ("LETTER",)) and m.group(2).lower() in ("i", "v", "x")


def _point(lines: list[str], i: int) -> bool:
    """Line i is a clause counted 1.1, 1.2. A sentence wrapped before "3.5 million" is not one: the clause before or after
    it is there, or clause 1 stands above 1.1, or the text above has ended."""
    m = _POINT.match(lines[i].strip())
    if not m:
        return False
    *over, last = map(int, m.group(1).split("."))
    before = [x.strip() for x in lines[max(0, i - 60):i] if x.strip()]
    after = [x.strip() for x in lines[i + 1:i + 60] if x.strip()]
    for x in before + after:
        if (o := _POINT.match(x)) and (n := [int(k) for k in o.group(1).split(".")])[:-1] == over and abs(n[-1] - last) == 1:
            return True
    if m.group(2).islower():
        return False
    if last == 1 and any((o := _NUMBERED.match(x)) and [int(k) for k in o.group(1).split(".")] == over for x in before):
        return True
    return not before or not lines[i - 1].strip() or before[-1].rstrip("*_")[-1:] in tuple(".:;!?\u061f\u061b")


def _starts(lines: list[str], i: int, inside: bool = True) -> bool:
    """Line i starts a block of its own, so it does not belong to the paragraph above it."""
    s = lines[i].strip()
    m = NUMBER.match(s)
    return bool(_HEAD.match(s) or _FENCE.match(s) or s.startswith(">") or BULLET.match(s) or _RULE.match(s) or _TOC.match(s)
                or (m and (inside or int(m.group(1)) < 1000)) or _PAGE.match(s) or IMAGE.fullmatch(s) or _is_table(lines, i) or _clauses(lines, i)
                or _point(lines, i))


def _tight(raw: list[str], width: int) -> list[int]:
    """The lines whose first word had no room on the line above: that one may only have been wrapped."""
    rows = [x.strip() for x in raw]
    return [k for k in range(1, len(rows)) if len(rows[k - 1]) + 1 + len(rows[k].split(None, 1)[0] if rows[k] else "") > width - 12]


def kept_lines(raw: list[str], join: bool = False) -> list[str]:
    """The lines of a paragraph a reader wants apart: an address, "To: / Date:" lines, a signature. Text that was only
    wrapped at a line length is joined again. join: a list item, whose next line often goes on in small letters; one that
    starts anew under a short line ("1. Budget", "The budget was approved.") stays on its own."""
    out: list[str] = []
    apart: set[int] | None = None
    width = max((len(x.strip()) for x in raw), default=0)
    points = sum(bool(_OTHER.match(x.strip())) for x in raw) > 1
    for k, ln in enumerate(raw):
        s = ln.strip()
        if not out:
            out.append(s)
            continue
        prev = raw[k - 1]
        hard = prev.endswith("  ") or (prev.rstrip().endswith("\\") and not _ends_in_path(prev.rstrip()))
        p = prev.strip() if _ends_in_path(prev.rstrip()) else prev.strip().rstrip("\\").rstrip()
        first = s.split(None, 1)[0] if s else ""
        room = len(p) + 1 + len(first) <= width - 12       # the next word would have fitted: the line was ended on purpose
        wrapped = (join or len(p) >= 40) and first[:1].islower()
        new = hard or (points and _OTHER.match(s)) or (_LABEL.match(s) and not wrapped)
        if not new and not wrapped:
            new = room or width < (64 if join else 50)
            if not new:
                if apart is None:
                    apart = L.on_purpose(raw, _tight(raw, width), width, join)
                new = k in apart
        if new:
            if not _ends_in_path(out[-1]):
                out[-1] = out[-1].rstrip("\\").rstrip()
            out.append(s)
        else:
            out[-1] = f"{out[-1]} {s}"
    if out and not _ends_in_path(out[-1]):
        out[-1] = re.sub(r"(?<!\\)\\$", "", out[-1]).rstrip()
    return out


def _dedent(line: str, n: int) -> str:
    k = 0
    while k < n and k < len(line) and line[k] == " ":
        k += 1
    return line[k:]


def _numbers(typed: list[int]) -> list[int]:
    """The number each item shows: as typed ("5. 6.", "1. 2. 5.", a countdown), except that the "1. 1. 1." some people
    write means 1, 2, 3."""
    if len(typed) > 1 and all(b > a for a, b in zip(typed, typed[1:])):
        return typed
    if len(typed) > 1 and all(b < a for a, b in zip(typed, typed[1:])):       # a countdown, or a CV's years
        return typed
    return [typed[0] + k for k in range(len(typed))]


def _titles(lines: list[str], i: int, base: int, above: str) -> tuple[set[int], int]:
    """(the lines at the margin between the points from line i on that stand over the points after them, the longest line).
    "Starters", a point, "Mains", two points: the list ends in a point, so a line between two points is a title. "Ann
    Smith", "Director", "Bob Jones", "Manager": each point has a line of its own under it, the last one too."""
    groups: list[list[int]] = []                           # the lines at the margin under each point
    widest = 0
    for q in range(i, len(lines)):
        s = lines[q].strip()
        if not s or _HEAD.match(s) or _RULE.match(s) or _FENCE.match(s):
            break
        widest = max(widest, len(s))
        if len(lines[q]) - len(lines[q].lstrip(" ")) >= base + 2:
            continue
        if BULLET.match(s):
            groups.append([])
        elif groups and not L.small(s) and (L.is_title(s) or not L.goes_on(lines[q - 1])):
            groups[-1].append(q)
    if not above or len(groups) < 2:
        return set(), widest
    *between, last = groups
    single = any(not g for g in between)                   # two points under each other
    own = 0 if single else len(last)
    out = {q for g in between for q in g[own:] if not L.ended(lines[q])}
    if L.bare(above).endswith(":") and not single:         # "Team:" stands over the whole list
        out = {q for q in out if L.alike(above, lines[q])}
    return out, widest


def _list(lines: list[str], i: int) -> tuple[Block, int]:
    """The list that starts at line i, with what belongs to each item (sub-points, paragraphs, code, pictures)."""
    s0 = lines[i].lstrip(" ")
    base = len(lines[i]) - len(s0)
    mark = _clauses(lines, i)
    ordered = bool(mark or NUMBER.match(s0))
    b = Block("list", ordered=ordered, mark=mark)

    def item_of(s: str) -> tuple[int, str] | None:
        if mark:
            return _clause(s, mark)
        m = (NUMBER if ordered else BULLET).match(s)
        return ((int(m.group(1)) if ordered else 0), m.group(2)) if m else None
    typed: list[int] = []
    above = next((x.strip() for x in reversed(lines[max(0, i - 2):i]) if x.strip()), "")
    owns = False                                           # an item before this one had a line of its own under it
    titles, widest = (set(), 0) if ordered else _titles(lines, i, base, above)

    def next_item(j: int) -> tuple[int, int] | None:
        """(line, number) of the next item of this list from line j on, past what may belong to the item above it."""
        empty = 0
        for q in range(j, min(len(lines), j + 60)):
            s = lines[q].lstrip(" ")
            if not s.strip():
                empty += 1
                if empty > 2:
                    return None
                continue
            at_margin = len(lines[q]) - len(s) < base + 2
            if at_margin and (got := item_of(s)) and not (mark and _roman_in_letters(s, mark) and got[0] != typed[-1] + 1):
                return q, got[0]
            if at_margin and (empty or _HEAD.match(s) or _RULE.match(s)):
                return None
            empty = 0
        return None

    def belongs(j: int) -> bool:
        """Line j, typed at the margin right under an item, is part of it: its wrapped text, or a line on it. Else it
        stands over the list that follows ("Tenant duties:", "**Day 2**") or after this one."""
        nonlocal owns
        s, p = lines[j].strip(), lines[j - 1].strip()
        if L.small(s) or (L.goes_on(p) and not L.is_title(s)):
            return True
        nxt = next_item(j + 1)
        right_under = nxt is not None and nxt[0] == j + 1
        again = ordered and nxt is not None and nxt[1] <= typed[-1] and nxt[1] in (1, typed[0]) and (
            len(typed) > 1 or right_under and bool(above) and not L.ended(s) or L.is_title(s))
        title = L.is_title(s) and (right_under or not bool(L.bare(s).endswith(":")))
        if again and (right_under and not (L.ended(s) and not title) or title):
            return False
        if title and not (owns and s.endswith(":")) and (above or len(typed) > 1):
            return False
        room = len(p) + 1 + len(s.split(None, 1)[0]) <= widest - 12     # a longer line in the list: this one was not wrapped
        if j in titles and (room or s[:1].isupper()):
            return False                                   # "Starters", a point, "Mains", two points
        if len(kept_lines([p, s], join=True)) == 1:
            return True
        if again or (nxt is None and not owns):
            return False
        if j in titles:
            return False
        owns = True
        return True

    def deeper(j: int) -> bool:
        """Line j, typed at the margin, belongs to a list inside the item that has just been read."""
        s = lines[j].lstrip(" ")
        m = _CLAUSE.match(s)
        if not mark:
            if not ordered or not m or (m.group(2).isdigit() and not m.group(1)):
                return False
            sub = _clauses(lines, j)
            return inside or bool(sub and _clause(s, sub)[0] == 1)
        got = _clause(s, mark)
        if not m or (got and got[0] == typed[-1] + 1 and _clauses(lines, j)[:1] not in (("roman",), ("ROMAN",))):
            return False
        if got:
            return _roman_in_letters(s, mark)
        sub = _clauses(lines, j)
        return bool(sub and _clause(s, sub)[0] == 1) or (inside and not (m.group(2).isdigit() and not m.group(1)))
    while i < len(lines):
        s = lines[i].lstrip(" ")
        ind = len(lines[i]) - len(s)
        got = item_of(s)
        if not got or ind >= base + 2 or (not ordered and _RULE.match(s)):
            break
        if ordered and got[0] == 1 and len(set(typed)) > 1:
            break                                          # counted from 1 again: the next list
        number, body = got
        typed.append(number)
        inner = ind + (len(s) - len(body))
        part, inside = [body], False                       # inside: a list of its own has begun in this item
        i += 1
        fence = _FENCE.match(body.strip())
        while i < len(lines):
            ln = lines[i]
            st = ln.lstrip(" ")
            k = len(ln) - len(st)
            if fence:
                part.append(_dedent(ln, inner))
                i += 1
                fence = None if re.fullmatch(re.escape(fence.group(1)[0]) + "{3,}", st.strip()) else fence
                continue
            if not st.strip():
                j = i
                while j < len(lines) and not lines[j].strip():
                    j += 1
                if j < len(lines) and len(lines[j]) - len(lines[j].lstrip(" ")) >= ind + 2:
                    part += [""] * (j - i)                 # the item goes on after the empty line
                    i = j
                    continue
                if j < len(lines) and mark and j - i <= 2 and (inside or _roman_in_letters(lines[j].strip(), mark)) and deeper(j):
                    part += [""] * (j - i) + [lines[j].lstrip(" ")]
                    i, inside = j + 1, True
                    continue
                break
            if k >= ind + 2:
                if _point(lines, i):
                    part.append("")                        # a clause 1.1 is a paragraph of its own
                part.append(_dedent(ln, inner))
                fence = _FENCE.match(st)
                i += 1
                continue
            if lines[i - 1].strip() and deeper(i):
                if not inside and not _clauses(lines, i):
                    part.append("")                        # (i) with no (ii) after it: a line of its own, as typed
                part.append(st)
                i, inside = i + 1, True
                continue
            if lines[i - 1].strip() and ordered and not mark and _point(lines, i):
                part += ["", st]
                i += 1
                continue
            if _starts(lines, i) or not lines[i - 1].strip() or (mark and item_of(st)) or not belongs(i):
                break
            part.append(st)                                # a wrapped line of the item, typed at the margin
            i += 1
        item = Item()
        t = re.match(r"^\[([ xX])\]\s+(.*)$", part[0])
        if t:
            item.task, part[0] = t.group(1) != " ", t.group(2)
        item.blocks = _blocks(part, item=True)
        b.items.append(item)
        j = i
        while j < len(lines) and not lines[j].strip():
            j += 1
        if j > i and j < len(lines):                       # the next item may follow after an empty line
            s = lines[j].lstrip(" ")
            got = item_of(s)
            if got and len(lines[j]) - len(s) < base + 2 and j - i <= 2 \
                    and not (ordered and got[0] == 1 and len(set(typed)) > 1):
                i = j
                continue
            break
    if ordered:
        for it, n in zip(b.items, _numbers(typed)):
            it.number = n
    return b, i


def _para(raw: list[str], item: bool) -> list[Block]:
    """A paragraph's blocks: its kept lines, and a picture typed inside a line set under it."""
    pics, rest = [], []
    for ln in raw:
        pics += [Block("image", text=m.group(1).strip(), src=m.group(2).strip()) for m in IMAGE.finditer(ln)]
        ln2 = IMAGE.sub("", ln)
        if ln2.strip():
            rest.append(ln2 if ln2 == ln else re.sub(r"  +", " ", ln2))
    out = []
    if rest:
        out.append(Block("para", lines=kept_lines(rest, join=item)))
    return out + pics


def _blocks(lines: list[str], item: bool = False) -> list[Block]:
    out: list[Block] = []
    i, empty = 0, 0

    def add(b: Block):
        b.gap = max(0, empty - 1) if out else 0
        out.append(b)
    while i < len(lines):
        s = lines[i].strip()
        if not s:
            empty += 1
            i += 1
            continue
        if m := _FENCE.match(s):
            mark, lang, code = m.group(1), m.group(2).strip(), []
            ind = len(lines[i]) - len(lines[i].lstrip(" "))
            i += 1
            while i < len(lines) and not re.fullmatch(re.escape(mark[0]) + "{" + str(len(mark)) + ",}", lines[i].strip()):
                code.append(_dedent(lines[i], ind))
                i += 1
            add(Block("code", text="\n".join(code), src=lang.split(None, 1)[0].lower() if lang else ""))
            i += 1
        elif kind := _is_table(lines, i):
            head = split_row(lines[i])
            align = [("center" if c.startswith(":") and c.endswith(":") else "right" if c.endswith(":") else
                      "left" if c.startswith(":") else "") for c in split_row(lines[i + 1])] if kind == 2 else []
            piped = s.startswith("|")
            rows, i = [head], i + kind
            while i < len(lines) and lines[i].strip() and (lines[i].strip().startswith("|") if piped else "|" in lines[i]):
                if not _DIVIDER.match(lines[i]):
                    rows.append(split_row(lines[i]))
                i += 1
            w = max(len(r) for r in rows)
            head = any(rows[0]) or len(rows) == 1          # a form's table is often typed with an empty first row
            add(Block("table", rows=[r + [""] * (w - len(r)) for r in (rows if head else rows[1:])],
                      align=(align + [""] * w)[:w], head=head))
        elif m := _HEAD.match(s):
            add(Block("heading", text=m.group(2).strip(), level=len(m.group(1))))
            i += 1
        elif _TOC.match(s):
            add(Block("toc"))
            i += 1
        elif _PAGE.match(s):
            add(Block("page"))
            i += 1
        elif _RULE.match(s):
            add(Block("rule"))
            i += 1
        elif m := IMAGE.fullmatch(s):
            add(Block("image", text=m.group(1).strip(), src=m.group(2).strip()))
            i += 1
        elif s.startswith(">"):
            quote = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                quote.append(re.sub(r"^\s*> ?", "", lines[i]))
                i += 1
            if a := _ALERT.match(quote[0].strip()):
                rest = [x for x in quote[1:]]
                quote = [f"**{a.group(1).capitalize()}:** {rest[0].strip() if rest else ''}".strip()] + rest[1:]
            add(Block("quote", blocks=_blocks(quote)))
        elif BULLET.match(s) or NUMBER.match(s) or _clauses(lines, i):
            b, j = _list(lines, i)
            add(b)
            i = max(j, i + 1)
        else:
            raw = [lines[i]]
            i += 1
            while i < len(lines) and lines[i].strip():
                nxt = lines[i].strip()
                if len(raw) == 1 and re.fullmatch(r"=+|-{3,}", nxt) and len(s) <= 80 \
                        and (nxt[0] == "=" or not re.search(r"[.:;,|*_]|\w\.$", s)):
                    raw, level = [], 1 if nxt[0] == "=" else 2          # a heading underlined with === or ---
                    add(Block("heading", text=s, level=level))
                    i += 1
                    break
                if _starts(lines, i, inside=False):
                    break
                raw.append(lines[i])
                i += 1
            if raw:
                for b in _para(raw, item):
                    add(b)
                    empty = 0
        empty = 0
    return out


_NOTE_DEF = re.compile(r"^\s{0,3}\[\^([^\]\s]+)\]:\s*(.*)$")
_LINK_DEF = re.compile(r"^\s{0,3}\[([^\]^]+)\]:\s+<?(https?://[^\s>]+)>?(?:\s+[\"'(].*[\"')])?\s*$")


def _take_defs(lines: list[str]) -> tuple[list[str], dict]:
    """The lines without footnote texts, link addresses and comments; and {"notes": {label: text}, "links": {...}}.
    An address no link uses stays: it is a source list the reader wants to see."""
    text = "\n".join(lines)
    used = {m.group(2).lower() for m in _REF.finditer(text)}
    cited = set(_NOTE.findall(re.sub(r"(?m)^\s{0,3}\[\^[^\]\s]+\]:", "", text)))
    out, refs, fence, note, comment = [], {"notes": {}, "links": {}}, "", "", False
    for ln in lines:
        s = ln.strip()
        if fence:
            fence = "" if re.fullmatch(re.escape(fence[0]) + "{3,}", s) else fence
            out.append(ln)
            continue
        if comment:
            if "-->" not in ln:
                continue
            ln, comment = ln.split("-->", 1)[1], False
            if not ln.strip():
                continue
        if m := _FENCE.match(s):
            fence, note = m.group(1), ""
            out.append(ln)
            continue
        if "<!--" in ln and "`" not in ln:
            had = bool(ln.strip())
            ln = re.sub(r"<!--.*?-->", "", ln)
            if "<!--" in ln:
                ln, comment = ln.split("<!--", 1)[0], True
            if had and not ln.strip():
                continue
        if (m := _NOTE_DEF.match(ln)) and m.group(1) in cited:
            note = m.group(1)
            refs["notes"][note] = m.group(2).strip()
            continue
        if note and ln.startswith(("  ", "\t")) and ln.strip():
            refs["notes"][note] += " " + ln.strip()
            continue
        note = note if not ln.strip() else ""
        if (m := _LINK_DEF.match(ln)) and m.group(1).lower() in used:
            refs["links"][m.group(1).lower()] = m.group(2)
            continue
        out.append(ln)
    return out, refs


def _finish(bs: list[Block]) -> list[Block]:
    """What only the neighbours tell: an empty "Contents" heading asks for a contents list, the name after "Yours
    sincerely," needs room to sign, an italic line under a picture is its caption."""
    out: list[Block] = []
    for k, b in enumerate(bs):
        nxt = bs[k + 1] if k + 1 < len(bs) else None
        prev = out[-1] if out else None
        if b.kind == "heading" and _CONTENTS.match(plain(b.text).strip(" :")) and (
                nxt is None or nxt.kind in ("heading", "rule", "toc", "page")):
            out.append(Block("toc", text=plain(b.text).strip(" :"), gap=b.gap))
            continue
        if b.kind == "toc" and prev is not None and prev.kind == "toc":
            continue
        if b.kind == "rule" and (prev is None or nxt is None or prev.kind in ("rule", "page")):
            continue
        if b.kind == "para":
            if prev is not None and prev.kind == "para" and _CLOSER.match(plain(prev.lines[-1]).strip()) \
                    and len(b.lines[0]) <= 60 and not b.lines[0].rstrip().endswith("."):
                b.sign = True
            if prev is not None and prev.kind in ("image", "table") and len(b.lines) == 1 \
                    and re.fullmatch(r"\*[^*]+\*|_[^_]+_", b.lines[0].strip()):
                b.caption = True
        out.append(b)
    return out


def read(md: str) -> tuple[list[Block], dict]:
    """(the blocks, {"notes": footnote texts by label, "links": addresses by label})."""
    lines = (md or "").replace("\r\n", "\n").replace("\r", "\n").replace("\t", "    ").split("\n")
    lines, refs = _take_defs(lines)
    return _finish(_blocks(lines)), refs


def headings(bs: list[Block]) -> list[tuple[int, str]]:
    return [(b.level, plain(b.text)) for b in bs if b.kind == "heading"]


# ---------- tables ------------------------------------------------------------------------------------------------

_CUR = r"(?:[$\u20ac\u00a3\u00a5]|USD|EUR|GBP|EGP|SAR|AED|QAR|KWD|JPY|CHF|CAD|AUD|INR|LE|E£)"
_FIGURE = re.compile(rf"^[-+(\u2212]*\s*{_CUR}?\s*[-+\u2212]?[\d\u0660-\u0669][\d\u0660-\u0669.,\u066b\u066c]*"
                     rf"\s*(?:%|\u066a|x|bps|bn|mn|k|mm|m|b|tn|{_CUR})?\s*\)?$|^(?:n/?a|nm|-|\u2014|\u2013)$", re.I)


def aligns(b: Block) -> list[str]:
    """Each column's side: the one the table asks for, else the right for a column of figures, as in a spreadsheet."""
    out = []
    for c, asked in enumerate(b.align):
        body = [plain(r[c]).strip() for r in b.rows[int(b.head):] if r[c].strip()]
        figures = sum(bool(_FIGURE.match(x)) for x in body)
        real = any(re.search(r"\d|[\u0660-\u0669]", x) for x in body)
        first = c == 0 and all(re.fullmatch(r"\d{1,3}\.?", x) for x in body)       # "#", "No.": row numbers read as labels
        out.append(asked or ("right" if body and real and not first and figures * 2 > len(body) else "left"))
    return out


def tokens(cell: str) -> list[str]:
    """The pieces of a cell that must not be broken across lines."""
    return plain(cell).split()


def soft(word: str) -> list[str]:
    """Where a long address may break: after @ . / - _ and the like. A short word never."""
    if len(word) <= 16 or not re.search(r"[@/._\\=&?-]", word):
        return [word]
    return [x for x in re.split(r"(?<=[@/._\\=&?-])(?=\w)", word) if x]


def fit_columns(rows: list[list[str]], room: float, width_of, pad: float, sizes: tuple,
                head: bool = True) -> tuple[list[float], float, bool]:
    """(column widths, font size, fits) for a table in `room`: no word is broken, a column of sentences gets more than
    a "#" column. The largest of `sizes` that fits is used. width_of(text, size, bold) measures."""
    n = max(len(r) for r in rows)
    least, wish, size = [], [], sizes[-1]
    for size in sizes:
        least, wish = [0.0] * n, [0.0] * n
        for ri, row in enumerate(rows):
            for c, cell in enumerate(row):
                thick = (head and ri == 0) or "**" in cell
                parts = [w for t in tokens(cell) for w in soft(t)]
                least[c] = max(least[c], max((width_of(w, size, thick) for w in parts), default=0) + pad)
                line = max((plain(x) for x in re.split(r"<br\s*/?>", cell)), key=len, default="")
                wish[c] = max(wish[c], width_of(line, size, thick) + pad)
        for c in range(n):                                 # a column left blank is there to be written in
            if n > 1 and all(not (r[c].strip() if c < len(r) else "") for r in rows[int(head):]):
                wish[c] = max(wish[c], 200)
        if sum(least) <= room:
            # a short cell ("2024 (USD m)", "30 June 2027") stays on one line where the longer texts still have room
            whole = [max([a, *(width_of(plain(row[c]), size, (head and ri == 0) or "**" in row[c]) + pad for ri, row in
                               enumerate(rows) if c < len(row) and len(plain(row[c])) <= 14 and "<br" not in row[c])])
                     for c, a in enumerate(least)]
            if sum(whole) <= room * 0.85:
                least = whole
            break
    if sum(least) > room:
        k = room / sum(least)
        return [w * k for w in least], size, False
    wish = [max(a, b) for a, b in zip(least, wish)]
    if sum(wish) <= room:                                  # all on one line: spread what is left
        blank = any(all(not r[c].strip() for r in rows[int(head):]) for c in range(n))
        full = room if n > 2 or blank else min(room, max(room * 0.6, sum(wish) * 1.3))
        k = full / sum(wish)
        return [w * k for w in wish], size, True
    # columns that need little keep what they need; the long ones share the rest by the text they hold
    widths, open_, left = list(least), set(range(n)), room
    while open_:
        need = sum(wish[c] ** 0.75 for c in open_)
        small = [c for c in open_ if wish[c] <= left * wish[c] ** 0.75 / need or least[c] >= left * wish[c] ** 0.75 / need]
        if not small:
            for c in open_:
                widths[c] = left * wish[c] ** 0.75 / need
            break
        c = min(small, key=lambda x: (least[x] < left * wish[x] ** 0.75 / need, x))
        widths[c] = max(least[c], min(wish[c], left * wish[c] ** 0.75 / need))
        left -= widths[c]
        open_.discard(c)
    spare = room - sum(widths)
    if spare > 0.5:
        widths = [w + spare * w / sum(widths) for w in widths]
    return widths, size, True
