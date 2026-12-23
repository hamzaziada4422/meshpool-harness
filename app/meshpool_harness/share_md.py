r"""An answer's Markdown as blocks, for the files a person sends on (share_html.py, share_docx.py).

One rule above all: no word of a badly written answer is lost. What is not understood stays as the text it is, the way
the chat shows it. The chat's own reading is followed where the two could differ: a line break is a line break, code is
never made of indented text, "| a | b |" lines are a table with or without the line of dashes.

blocks(text) -> [block]
  {"t": "h", "level": 1-6, "in": inlines}            {"t": "p", "in": inlines}           {"t": "hr"}
  {"t": "list", "ordered": bool, "start": n, "items": [{"check": None|bool, "blocks": [block]}]}
  {"t": "quote", "blocks": [block]}                  {"t": "code", "lang": str, "text": str}
  {"t": "table", "align": [""|"left"|"center"|"right"], "head": [inlines], "rows": [[inlines]]}
  {"t": "math", "tex": str}                          {"t": "diagram", "src": str}
inlines: ("text", s) ("br",) ("code", s) ("math", tex, display) ("img", address, words) ("a", address, inlines)
         ("b"|"i"|"s"|"sub"|"sup", inlines)"""
from __future__ import annotations

import html
import re

MAX_DEPTH = 12                      # lists and quotes inside each other; what is deeper is read flat
_M0, _M1 = "\uf8f0", "\uf8f1"       # around the number of a formula that was taken out of the text
_NOT_TEXT = re.compile("[\x00-\x08\x0e-\x1f\x7f\ud800-\udfff\ufffe\uffff" + _M0 + _M1 + "]")   # not allowed in a file, or ours
_FENCE = re.compile(r"^\s*(`{3,}(?=[^`]*$)|~{3,})\s*(.*?)\s*$")
_FENCE_ANY = re.compile(r"^(?:[ \t]|>|[-*+][ \t]|\d+[.)][ \t])*(`{3,}(?=[^`]*$)|~{3,})\s*(.*?)\s*$")      # in a list or a quote too
_HEAD = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$")
_HR = re.compile(r"^\s*([-*_])(?:\s*\1){2,}\s*$")
_ITEM = re.compile(r"^(\s*)(?:([-*+\u2022\u25cf\u25aa])|(\d{1,9})[.)])(?:\s+(.*)|\s*)$")
_QUOTE = re.compile(r"^\s{0,3}> ?")
_DASHES = re.compile(r"^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$")
_ROW = re.compile(r"^\s*\|.*\|\s*$")
_REF = re.compile(r"^ {0,3}\[([^\]^\n]{1,80})\]:\s*<?((?:https?://|mailto:)[^\s>]+)>?(?:\s+[\"'(].*)?\s*$")
_NOTE = re.compile(r"^ {0,3}\[\^([^\]\n]{1,40})\]:\s*(.*)$")
_MATHS = re.compile(r"(`+)(?!`)(?:(?!\n[ \t]*\n)[\s\S])+?(?<!`)\1(?!`)"                 # a code span keeps what is in it
                    r"|\$\$((?:(?!\n[ \t]*\n)[\s\S])+?)\$\$|\\\[((?:(?!\n[ \t]*\n)[\s\S])+?)\\\]|\\\(([^\n]+?)\\\)")
_HAS_MATH = re.compile(r"\$\$|\\\[|\\\(")


def plain(text) -> str:
    """The text without what no document can hold (control characters, half characters) and with one kind of line end."""
    s = str(text or "").replace("\r\n", "\n").replace("\r", "\n").replace("\x0b", "\n").replace("\x0c", "\n")
    return _NOT_TEXT.sub("", s)


def blocks(text) -> list:
    return _Reader(plain(text)).out


def typed(text) -> list:
    """What a person typed: their lines as they are (the chat reads no Markdown in a question), addresses as links."""
    s = plain(text)
    if "```" in s:
        return blocks(s)
    out = []
    for part in re.split(r"\n[ \t]*\n+", s):
        xs, last = [], 0
        for m in _BARE.finditer(part):
            u = _trim(m.group(0))
            xs += [("text", part[last:m.start()]), ("a", u, [("text", u)])]
            last = m.start() + len(u)
        got = []
        for x in [*xs, ("text", part[last:])]:
            if x[0] == "a":
                got.append(x)
                continue
            for i, ln in enumerate(x[1].split("\n")):
                got += ([("br",)] if i else []) + [("text", ln)]
        if got := _joined(got):
            out.append({"t": "p", "in": got})
    return out


class _Reader:
    def __init__(self, text: str):
        self.maths: list = []
        self.refs: dict = {}
        lines = self._take_maths(text).split("\n")
        for ln in lines:
            if m := _REF.match(ln):
                self.refs.setdefault(m.group(1).strip().lower(), m.group(2))
        self.out = self.read(lines, 0)

    # ------------------------------------------------------------------------------------------------ formulas
    def _take_maths(self, text: str) -> str:
        """Each formula outside code becomes one mark, so nothing in it is read as Markdown."""
        if not _HAS_MATH.search(text):
            return text
        out, part, fence = [], [], ""

        def flush():
            if part:
                out.append(_MATHS.sub(self._mark, "\n".join(part)))
                part.clear()
        for ln in text.split("\n"):
            m = _FENCE_ANY.match(ln)
            if fence:
                out.append(ln)
                if m and _closes(m, fence):
                    fence = ""
            elif m:
                flush()
                fence = m.group(1)
                out.append(ln)
            else:
                part.append(ln)
        flush()
        return "\n".join(out)

    def _mark(self, m) -> str:
        if m.group(1):
            return m.group(0)
        tex = next(g for g in m.groups()[1:] if g is not None)
        if not tex.strip():
            return m.group(0)
        self.maths.append((tex.strip(), m.group(4) is None))
        return f"{_M0}{len(self.maths) - 1}{_M1}"

    # ------------------------------------------------------------------------------------------------ blocks
    def read(self, lines: list, depth: int) -> list:
        out, para, i, n = [], [], 0, len(lines)

        def flush():
            if para:
                out.extend(_lines(self.inline("\n".join(para))))
                para.clear()
        while i < n:
            ln = lines[i]
            if not ln.strip():
                flush()
                i += 1
                continue
            if m := _FENCE.match(ln):
                flush()
                i = self._code(lines, i, m, out)
                continue
            if m := _HEAD.match(ln):
                flush()
                if (m.group(2) or "").strip():
                    out.append({"t": "h", "level": len(m.group(1)), "in": self.inline(m.group(2))})
                i += 1
                continue
            if para and re.match(r"^=+\s*$", ln):
                out.append({"t": "h", "level": 1, "in": self.inline(" ".join(para))})
                para.clear()
                i += 1
                continue
            if self._table_at(lines, i):
                flush()
                i = self._table(lines, i, out)
                continue
            if _HR.match(ln):
                flush()
                out.append({"t": "hr"})
                i += 1
                continue
            if _QUOTE.match(ln):
                flush()
                j = i
                while j < n and _QUOTE.match(lines[j]):
                    j += 1
                if depth < MAX_DEPTH:
                    inner = [_QUOTE.sub("", x, count=1) for x in lines[i:j]]
                else:
                    inner = [re.sub(r"^[\s>]+", "", x) for x in lines[i:j]]
                out.append({"t": "quote", "blocks": self.read(inner, depth + 1)})
                i = j
                continue
            if (m := _ITEM.match(ln)) and (m.group(4) or not para):
                flush()
                i = self._list(lines, i, out, depth)
                continue
            if m := _NOTE.match(ln):
                flush()
                out.append({"t": "p", "in": [("sup", [("text", m.group(1))]), ("text", " "), *self.inline(m.group(2))]})
                i += 1
                continue
            para.append(ln.strip())
            i += 1
        flush()
        return out

    def _code(self, lines, i, m, out) -> int:
        fence, info = m.group(1), m.group(2)
        lang, _, rest = info.partition(" ")
        body = [rest] if rest.strip() and not re.search(r"[={]", rest) else []       # "```some words": they are not lost
        pad = len(lines[i]) - len(lines[i].lstrip())
        nested, deep, closed, j = lang.lower() in ("md", "markdown"), 0, False, i + 1
        while j < len(lines):
            f = _FENCE.match(lines[j])
            if f and nested and f.group(2) and f.group(1)[0] == fence[0]:
                deep += 1                                # code inside a Markdown example
            elif f and _closes(f, fence):
                if not deep:
                    closed = True
                    break
                deep -= 1
            x = lines[j]
            body.append(x[min(pad, len(x) - len(x.lstrip())):])
            j += 1
        text = "\n".join(body)
        if lang.lower() == "mermaid" and closed and text.strip():
            out.append({"t": "diagram", "src": text.strip()})
        elif text.strip() or closed:
            out.append({"t": "code", "lang": re.sub(r"[^\w+.#-]", "", lang)[:24], "text": text.rstrip("\n")})
        return j + 1

    def _list(self, lines, i, out, depth) -> int:
        m = _ITEM.match(lines[i])
        base, ordered, n = len(m.group(1).expandtabs(4)), m.group(3) is not None, len(lines)
        made = {"t": "list", "ordered": ordered, "start": int(m.group(3)) if ordered else 1, "items": []}
        while i < n:
            m = _ITEM.match(lines[i])
            if not m or (m.group(3) is not None) != ordered or _HR.match(lines[i]):
                break
            first, rows, fence, j = m.group(4) or "", [], "", i + 1
            if f := _FENCE.match(first):
                fence = f.group(1)
            while j < n:
                ln = lines[j]
                f = _FENCE.match(ln)
                if fence:
                    fence = "" if f and _closes(f, fence) else fence
                elif not ln.strip():
                    k = j
                    while k < n and not lines[k].strip():
                        k += 1
                    if k >= n or _indent(lines[k]) < base + 2:
                        break
                elif _indent(ln) < base + 2:
                    break
                elif f:
                    fence = f.group(1)
                rows.append(ln)
                j += 1
            cut = min([_indent(x) for x in rows if x.strip() and _indent(x) >= base + 2] or [0])
            inner = [x.strip() if depth >= MAX_DEPTH else _dedent(x, cut) for x in rows]
            check = None
            if c := re.match(r"\[([ xX\u2713])\]\s+(.*)$", first):
                check, first = c.group(1) != " ", c.group(2)
            made["items"].append({"check": check, "blocks": self.read([first, *inner], depth + 1)})
            i = j
            k = i
            while k < n and not lines[k].strip():
                k += 1
            m = _ITEM.match(lines[k]) if k < n else None         # the next item may stand after an empty line
            if not m or len(m.group(1).expandtabs(4)) >= base + 2:
                break
            i = k
        out.append(made)
        return i

    # ------------------------------------------------------------------------------------------------ tables
    @staticmethod
    def _table_at(lines, i) -> bool:
        ln = lines[i]
        if "|" not in ln:
            return False
        return bool(_ROW.match(ln)) or (i + 1 < len(lines) and "|" in lines[i + 1] and bool(_DASHES.match(lines[i + 1])))

    def _table(self, lines, i, out) -> int:
        rows, align, j = [], None, i
        while j < len(lines) and "|" in lines[j] and lines[j].strip():
            if _DASHES.match(lines[j]) and (align is None and len(rows) < 2 or "---" in lines[j]):
                if align is None:
                    align = [("center" if c.endswith(":") else "left") if c.startswith(":") else "right" if c.endswith(":") else ""
                             for c in _cells(lines[j])]
            elif align is None and not _ROW.match(lines[j]) and rows:
                break
            else:
                rows.append(_cells(lines[j]))
            j += 1
        if not rows:
            return j
        wide = max(len(r) for r in rows)
        rows = [[self.inline(c) for c in r] + [[] for _ in range(wide - len(r))] for r in rows]
        out.append({"t": "table", "align": ((align or []) + [""] * wide)[:wide], "head": rows[0], "rows": rows[1:]})
        return j

    # ------------------------------------------------------------------------------------------------ words
    def inline(self, text: str, depth: int = 0) -> list:
        out, buf, i, n, gone = [], [], 0, len(text), set()

        def flush():
            if buf:
                s = "".join(buf)
                buf.clear()
                out.append(("text", _NOT_TEXT.sub("", html.unescape(s)) if "&" in s else s))

        def push(x):
            flush()
            out.append(x)
        while i < n:
            m = _PLAIN.match(text, i)
            if m:
                buf.append(m.group(0))
                i = m.end()
                if i >= n:
                    break
            c = text[i]
            before = text[i - 1] if i else " "
            if c == "\n":
                push(("br",))
                i += 1
            elif c == _M0 and (m := re.compile(_M0 + r"(\d+)" + _M1).match(text, i)):
                push(("math", *self.maths[int(m.group(1))]))
                i = m.end()
            elif c == "`" and (m := _CODE.match(text, i)):
                push(("code", self._back(re.sub(r"\s*\n\s*", " ", m.group(2)).strip() or m.group(2))))
                i = m.end()
            elif c == "`":
                m = re.compile("`+").match(text, i)
                buf.append(m.group(0))
                i = m.end()
            elif c == "\\" and (m := _UNC.match(text, i)):
                buf.append(m.group(0))
                i = m.end()
            elif c == "\\" and i + 1 < n and text[i + 1] in "!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~":
                buf.append("&amp;" if text[i + 1] == "&" else text[i + 1])
                i += 2
            elif c == "<" and (m := _TAG.match(text, i)):
                i = self._tag(m, text, depth, push)
            elif c == "h" and (m := _BARE.match(text, i)) and not (before.isalnum() or before == "_"):
                u = _trim(m.group(0))
                push(("a", html.unescape(u), [("text", html.unescape(u))]))
                i += len(u)
            elif c in "![" and (got := self._link(text, i, depth)):
                push(got[0]) if got[0] else None
                i = got[1]
            elif c in "*_~" and depth < 8:
                run = re.compile(re.escape(c) + "+").match(text, i).group(0)
                got = self._emph(text, i, c, run, before, depth, gone)
                if got:
                    push(got[0])
                    i = got[1]
                else:
                    buf.append(run)
                    i += len(run)
            else:
                buf.append(c)
                i += 1
        flush()
        return _joined(out)

    def _back(self, s: str) -> str:
        """The text of a formula mark that ended up inside code or an address: as it was written."""
        return re.sub(_M0 + r"(\d+)" + _M1, lambda m: "$$" + self.maths[int(m.group(1))][0] + "$$", s) if _M0 in s else s

    def _tag(self, m, text, depth, push) -> int:
        """HTML in an answer is text, as in the chat; only the tags that format plain words do their work, and the ones that
        only arrange them (<details>, <div>) go while their words stay."""
        if m.group("url"):
            push(("a", m.group("url"), [("text", m.group("url").removeprefix("mailto:"))]))
            return m.end()
        name, end = (m.group("name") or "").lower(), m.group("end")
        if name in ("br", "hr"):
            push(("br",))
        elif name == "a" and not end and depth < 8 and (h := re.search(r"\bhref\s*=\s*[\"']?(https?://[^\s\"'<>]+)", m.group(0), re.I)):
            close = re.compile(r"</a\s*>", re.I).search(text, m.end())
            stop = close.start() if close else m.end()
            push(("a", html.unescape(h.group(1)), self.inline(text[m.end():stop], depth + 1)))
            return close.end() if close else m.end()
        elif name in _FORMAT and not end and depth < 8:
            close = re.compile(rf"</{name}\s*>", re.I).search(text, m.end())
            if close and close.start() - m.end() < 4000:
                push((_FORMAT[name], self.inline(text[m.end():close.start()], depth + 1)))
                return close.end()
        elif name not in _FORMAT and name not in _ARRANGE:
            push(("text", m.group(0)))
        return m.end()

    def _link(self, text, i, depth):
        img = text[i] == "!"
        at = i + 1 if img else i
        if at >= len(text) or text[at] != "[":
            return None
        if text.find("]", at, at + 2000) < 0:
            return None
        end, deep = at + 1, 1
        while end < len(text) and end - at < 2000:
            c = text[end]
            if c == "\\":
                end += 1
            elif c == "[":
                deep += 1
            elif c == "]":
                deep -= 1
                if not deep:
                    break
            end += 1
        else:
            return None
        if end >= len(text) or text[end] != "]":
            return None
        words = text[at + 1:end]
        if not img and (m := re.match(r"\^([^\]\n]{1,40})$", words)):
            return ("sup", [("text", m.group(1))]), end + 1
        m = _TARGET.match(text, end + 1)
        if m:
            to, after = html.unescape(self._back((m.group(1) or m.group(2) or "").strip())), m.end()
        else:
            m = re.compile(r"\[([^\]\n]{0,80})\]").match(text, end + 1)
            to, after = self.refs.get(((m.group(1) if m else "") or words).strip().lower()), m.end() if m else end + 1
            if not to:
                return None
            if not m and not img:                        # "[1]" reads as it was written
                return ("a", to, [("text", f"[{words}]")]), after
        if img:
            return ("img", to, html.unescape(re.sub(r"[*`]", "", self._back(words)))), after
        inner = self.inline(words, depth + 1) if depth < 8 else [("text", words)]
        if not to and not inner:
            return (("text", text[i:after]), after) if m and m.group(0) != "()" else (None, after)
        return ("a", to, inner), after

    def _emph(self, text, i, c, run, before, depth, gone):
        after = text[i + len(run)] if i + len(run) < len(text) else " "
        if after.isspace() or len(run) > 3 or (c == "~" and len(run) != 2):
            return None
        if c == "_" and (before.isalnum() or before in "/\\.") or c == "*" and before.isdigit() and after.isdigit():
            return None
        if c == "*" and len(run) == 1 and before.isalnum() and after.isalnum():
            return None
        if run in gone:
            return None
        m = _CLOSE[run].search(text, i + len(run))
        if not m:
            gone.add(run)                                # looked for once: a text of a thousand lone stars stays quick
            return None
        inner = self.inline(text[i + len(run):m.start()], depth + 1)
        kind = {"*": "i", "_": "i", "**": "b", "__": "b", "~~": "s"}.get(run)
        return ((kind, inner) if kind else ("b", [("i", inner)])), m.end()


_PLAIN = re.compile("(?:[^\n`\\\\<h!\\[*_~" + _M0 + "]|h(?!ttps?://))+")
_CODE = re.compile(r"(`+)(?!`)((?:(?!\n[ \t]*\n)[\s\S])+?)(?<!`)\1(?!`)")
_UNC = re.compile(r"\\\\[\w.-]+(?=\\\w)")                       # \\server\share: two of them, not one escaped
_BARE = re.compile("https?://[^\\s<>\"`\u060c\u061b\u201d\u00bb" + _M0 + "]+")
_TAG = re.compile(r"<(?:(?P<url>(?:https?://|mailto:)[^\s<>]+)|(?P<end>/?)(?P<name>[A-Za-z][A-Za-z0-9]*)\b(?:[^<>\"']|\"[^\"]*\"|'[^']*')*)>")
_FORMAT = {"b": "b", "strong": "b", "i": "i", "em": "i", "s": "s", "del": "s", "sub": "sub", "sup": "sup", "summary": "b"}
_ARRANGE = {"details", "div", "p", "span", "center", "u", "ins", "small", "big", "font", "kbd", "mark", "abbr", "cite", "section"}
_TARGET = re.compile(r"\(\s*(?:<([^<>\n]*)>|((?:[^()\n]|\((?:[^()\n]|\([^()\n]*\))*\))*?))(?:\s+(?:\"[^\n]*?\"|'[^\n]*?'))?\s*\)")
_CLOSE = {k: re.compile(r"(?<=[^\s])(?<!\\)(?<!" + re.escape(k[0]) + ")" + re.escape(k) + "(?!" + re.escape(k[0]) + ")" + (r"(?!\w)" if k[0] == "_" else ""))
          for k in ("*", "_", "**", "__", "***", "___", "~~")}


def _lines(xs: list) -> list:
    """A paragraph, with each formula that has a line of its own as a block of its own."""
    out, part, br = [], [], ("br",)
    for k, x in enumerate(xs):
        if x[0] == "math" and x[2] and (k == 0 or xs[k - 1] == br) and (k + 1 == len(xs) or xs[k + 1] == br):
            out += [{"t": "p", "in": _joined(part)}] if _joined(part) else []
            out.append({"t": "math", "tex": x[1]})
            part = []
        else:
            part.append(x)
    return out + ([{"t": "p", "in": _joined(part)}] if _joined(part) else [])


def _closes(m, fence: str) -> bool:
    return not m.group(2) and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence)


def _indent(ln: str) -> int:
    return len((ln[:len(ln) - len(ln.lstrip())]).expandtabs(4))


def _dedent(ln: str, n: int) -> str:
    s = ln.lstrip()
    return " " * max(0, _indent(ln) - n) + s


def _cells(ln: str) -> list:
    r"""The cells of a row; "\|" and a "|" inside code are part of a cell."""
    s = ln.strip()
    s = s[1:] if s.startswith("|") else s
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    out, cell = [], []
    for part in re.findall(r"\\\||\\.|`[^`|]*(?:\|[^`|]*)*`|\||[^\\|`]+|.", s):
        if part == "|":
            out.append("".join(cell).strip())
            cell = []
        else:
            cell.append("|" if part == "\\|" else part.replace("\\|", "|") if part[0] == "`" else part)
    return out + ["".join(cell).strip()]


def _trim(u: str) -> str:
    """An address without the full stop, the bracket or the quote that belongs to the sentence."""
    while u and (u[-1] in ".,;:!?'*_~\u061f" or u[-1] == ")" and u.count(")") > u.count("(") or u[-1] in "]}"):
        u = u[:-1]
    return u


def _joined(xs: list) -> list:
    out: list = []
    for x in xs:
        if x[0] == "text" and out and out[-1][0] == "text":
            out[-1] = ("text", out[-1][1] + x[1])
        elif x[0] != "text" or x[1]:
            out.append(x)
    while out and out[-1] == ("br",):
        out.pop()
    while out and out[0] == ("br",):
        out.pop(0)
    return out


def words(xs) -> str:
    """The words of inlines, of a block or of a list of blocks."""
    out = []
    for x in xs or []:
        if isinstance(x, dict):
            if x["t"] == "table":
                out += [words(c) for r in [x["head"], *x["rows"]] for c in r]
            elif x["t"] == "list":
                out += [words(it["blocks"]) for it in x["items"]]
            elif x["t"] == "quote":
                out.append(words(x["blocks"]))
            elif "in" in x:
                out.append(words(x["in"]))
            out.append(" ")
        elif x[0] == "text":
            out.append(x[1])
        elif x[0] == "br":
            out.append(" ")
        elif x[0] == "a":
            out.append(words(x[2]))
        elif x[0] in ("b", "i", "s", "sub", "sup"):
            out.append(words(x[1]))
    return "".join(out)
