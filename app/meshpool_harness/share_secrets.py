"""Takes keys and passwords out of a text that goes to someone else (share_read.py).

A value goes when its name says what it is (password, PIN, API key, token, كلمة المرور, الرقم السري ...) and it looks like
one: letters with figures or signs, or a number of four figures and more. The name may stand before it ("password: x",
"The password for the router is x", KEY=x), at the top of its column or at the start of its row.
A plain word stays: "password: string", "Password: required." and "The secret: patience." are code and sentences, and a
reader must get those as they were. So a password that is a plain word can stay too, and the dialog says to look."""
from __future__ import annotations

import re

from meshpool_harness.redact import _BEARER, _PATTERNS, _URL_PASS, HIDDEN

_LATIN_PASS = r"passw(?:or)?ds?|pass[ _-]?(?:phrase|code)s?|pwd|mots?[ _]de[ _]passe|contrase(?:ñ|n)a|passwort|kennwort|senha|şifre|parola"
_LATIN_KEY = r"api[ _-]?keys?|access[ _-]?keys?|private[ _-]?keys?|auth[ _-]?keys?|secret[ _-]?keys?|secrets?|tokens?"
_ARABIC_PASS = (r"(?:ال)?كلم(?:ة|ه|ات)\s+(?:ال)?(?:مرور|سر)\w{0,3}|(?:ال)?(?:رقم|رمز|كود)\s+(?:ال)?(?:سري|مرور|دخول|تحقق)\w{0,2}"
                r"|(?:ال)?باس\s?و+رد")
_ARABIC_KEY = r"(?:ال)?مفتاح\s+(?:ال)?(?:سري|وصول|api|واجهة)\w{0,2}|(?:ال)?رمز\s+(?:ال)?وصول"
_NAME = re.compile(
    r"(?i)(?:(?<![A-Za-z0-9_.-])[A-Za-z0-9_.-]{0,60}?(?:(?P<p1>" + _LATIN_PASS + r")|(?P<k1>" + _LATIN_KEY + r"))(?P<end>_[A-Za-z0-9_]{1,40}|\d{1,3})?(?![A-Za-z0-9_-])"
    r"|(?P<p2>" + _ARABIC_PASS + r")|(?P<k2>" + _ARABIC_KEY + r")|(?<![\w.-])(?P<weak>pass|pin(?: code| number)?)(?![\w-]))")
_ABOUT = re.compile(r"(?i)_(?:name|id|type|ur[li]|path|file|dir|len(?:gth)?|count|limit|expir\w*|header|field|hint|policy|rules?|ttl|version|label|size|"
                    r"min\w*|max\w*|link|encoder|hasher|algorithm|required|enabled|at|days|hours|minutes|seconds)$")
_SEP = re.compile(r"[\"'`*_]{0,3}\??[ \t]*(?:\([^()\n]{0,40}\)[*_]{0,3}[ \t]*)?(=>|->|\u2192|:=|[=:\uff1a])(?![=:])[*_]{0,3}[ \t]*(\r?\n[ \t]*(?:\r?\n)?(?:```[\w-]*\r?\n[ \t]*)?)?")
_IS = r"(?:is|was|are|to|from|هي|هو|صارت|أصبحت|إلى|est|es|ist|lautet)"
_FAR = re.compile(r"[\"'`*_]{0,3}(?P<gap>(?:[ \t]+[^\s.,;:=|\u060c\u061b]{1,24}){0,6}?)(?:[ \t]+" + _IS + r"(?:[ \t]+(?:now|الآن))?[ \t]*:?|[ \t]*[:=])[*_]{0,3}[ \t]+")
_THEN = re.compile(r"[\"'`*_]{0,3}[ \t]+(?:to|إلى)[ \t]+")
_GAP_ABOUT = re.compile(r"(?i)\b(?:limit|count|length|rules?|policy|standard|manager|algorithm|model|price|cost|size|budget|usage|hash\w*|field|column|type)\b|سياسة|طول|حد")
_QUOTED = re.compile(r"([*_]{0,3})(?:\"([^\"\n]{1,200})\"|'([^'\n]{1,200})'|`([^`\n]{1,200})`|\u201c([^\u201d\n]{1,200})\u201d|«([^»\n]{1,200})»)")
_BARE = re.compile(r"[*_]{0,3}([^\s\"'`|<>*_][^\s\"'`|<>]{0,300})")
_PLACE = re.compile(r"(?i)\$\{|\$\(|\$?\{\{?|\$[A-Za-z_]\w*$|%\w+%|%s|\[|your|xxx|\.\.\.|\u2026|change[_-]?me|example|https?:|\w+://|\.{0,2}/|~/")
_CALL = re.compile(r"[A-Za-z_$&][\w.$?]*[(\[]")
_DOTTED = re.compile(r"[A-Za-z_$][\w$]*(?:\??\.[A-Za-z_$][\w$]*)+")
_FILE = re.compile(r"(?i)[\w./\\-]+\.(?:json|env|txt|pem|key|py|js|ts|ya?ml|toml|ini|md|docx?|xlsx?|pdf|csv|html?|php|sh|crt)")
_MAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}")
_NUMBERS = re.compile(r"v?\d+(?:[-\u2013./:,]\d+)+\+?")                     # a date, a version, "8-64"
_AMOUNT = re.compile(r"(?i)\s*(?:%|(?:char|letter|digit|symbol|day|hour|minute|second|month|year|time|attempt|user|people|bit|byte|token|word|step|student|test|case)"
                     r"|أحرف|حرف|رم[وز]|أرقام|رقم|يوم|أيام|دقيقة|دقائق|ساع|سنة|سنوات|شهر|مرة|مرات|محاول)")
_TYPE = re.compile(r"(?i)[uif]\d{1,3}|u?int\d*|float\d*|uuid(?:v?\d)?|base\d+|sha-?\d+(?:-\d+)?|md5|utf-?\d+|[hrep]s\d{3}|argon2\w*|bcrypt\d*|scrypt|pbkdf2|oauth-?\d*|n?varchar2?|"
                   r"web3|erc-?\d+|2fa|x509|iso-?\d+|str(?:ing)?\d*|v\d+")
_SLUG = re.compile(r"[a-z]+(?:[-_/][a-z]+)+(?:[-_/]?\d{1,2})?")
_WORDS = set("""string str text varchar char number int integer boolean bool true false null none undefined optional required any unknown object array
 password passwords passwort kennwort hidden secret secrets token tokens value input field empty invalid missing weak strong wrong incorrect changed
 reset expired protected encrypted hashed masked disabled enabled default sample placeholder bearer basic random generated same here below above email
 username login nullable unique private public created updated valid needed necessary pending redacted""".split())
_WITH = r"(?:user(?:[ _-]?name)?|log[ _-]?in|e-?mail|account|service|site|host|system|(?:اسم\s+)?(?:ال)?مستخدم|(?:ال)?(?:بريد|حساب|خدمة|موقع|إيميل)[^|:=\n]{0,14})"
_LOGIN = re.compile(r"(?i)^\W*" + _WITH + r"\W{0,6}[:=]\W{0,6}(\S+)\W*$")
_CLOSE = ".,;:)]}*_\u060c\u061b"


def hide(text: str, own=()) -> str:
    """The text with keys and passwords as [hidden]. own: keys this app is set up with, hidden wherever they stand."""
    for k in own:
        text = text.replace(k, HIDDEN)
    for rx in _PATTERNS:
        text = rx.sub(lambda m: HIDDEN if m.group(0)[2:3] == "-" or re.search(r"\d", m.group(0)) else m.group(0), text)      # Key=customerId is code
    text = _BEARER.sub(lambda m: m.group(1) + (HIDDEN if re.search(r"\d", m.group(2)) and not _PLACE.match(m.group(2)) else m.group(2)), text)
    text = _URL_PASS.sub(lambda m: m.group(0) if _PLACE.match(m.group(2)) or m.group(2).lower() in _WORDS else m.group(1) + HIDDEN + m.group(3), text)
    if not _NAME.search(text):
        return text
    return _named(_lists(_tables(text)))


def _named(text: str) -> str:
    out, at = [], 0
    for m in _NAME.finditer(text):
        if m.start() < at:
            continue
        for a, b in _after(text, m):
            out += [text[at:a], HIDDEN]
            at = b
    return "".join([*out, text[at:]])


def _kind(m) -> str:
    return "pin" if (m.group("weak") or "").lower().startswith("pin") else "weak" if m.group("weak") else "pass" if m.group("p1") or m.group("p2") else "key"


def _after(text: str, m) -> list:
    """Where the values of this name stand: [(from, to)]"""
    name, kind = m.group(0), _kind(m)
    if _ABOUT.search(name):
        return []
    if sep := _SEP.match(text, m.end()):
        got = _value(text, sep.end())
        if got and sep.group(2):                                 # on the next line: only a value that is alone there
            line = text[sep.end():].split("\n", 1)[0].strip(" \t\r*`\"'")
            return [got[:2]] if got[2].strip("*`\"'") == line and _looks(got[2], kind, "far") else []
        if got and (_looks(got[2], kind, "sep", text[got[1]:got[1] + 24]) or _word(text, m, sep, got, kind)):
            return [got[:2]]
        if got:
            return []
    if kind == "weak":
        return []
    far = _FAR.match(text, m.end())
    if far and not _GAP_ABOUT.search(far.group("gap")):
        got = _value(text, far.end())
        if got and _looks(got[2], kind, "far", text[got[1]:got[1] + 24]):
            to = _THEN.match(text, got[1])                       # changed from this to that
            more = _value(text, to.end()) if to else None
            return [got[:2], more[:2]] if more and _looks(more[2], kind, "far") else [got[:2]]
    if kind == "pass" and (gap := re.compile(r"[*_]{0,3}[ \t]+").match(text, m.end())):
        got = _value(text, gap.end())
        if got and _looks(got[2], kind, "bare"):
            return [got[:2]]
    return []


def _value(text: str, at: int):
    """(from, to, the value, was it in quotes) of what stands here"""
    if q := _QUOTED.match(text, at):
        i = next(i for i in range(2, 7) if q.group(i) is not None)
        return q.start(i), q.end(i), q.group(i), True
    b = _BARE.match(text, at)
    if not b:
        return None
    v = b.group(1)
    if _CALL.match(v):
        return b.start(1), b.end(1), v, False
    if (cut := re.search(r"[,;&](?=[^,;&]*[=:])", v)) and cut.start():      # {password:a1b2c3,user:x} and ?token=...&id=2
        v = v[:cut.start()]
    v = v.rstrip(_CLOSE)
    return (b.start(1), b.start(1) + len(v), v, False) if v else None


def _looks(v: str, kind: str, how: str, after: str = "") -> bool:
    """Is this a key or a password, and not a word, a type, a rule or an address? how: "sep" right after its name, "cell"
    in its column, "far" some words later, "bare" with nothing between."""
    core = v.strip(_CLOSE + "!?([{")
    if HIDDEN in v or not core or " " in v or _PLACE.match(v) or _CALL.match(v) or _MAIL.fullmatch(core) or _FILE.fullmatch(core) \
            or _TYPE.fullmatch(core) or _NUMBERS.fullmatch(core) or re.search(r"[\u0600-\u06ff]{3}", v):
        return False
    if core.isdigit():
        least = {"pin": 4, "pass": 4, "weak": 6, "key": 9}[kind] + (2 if how == "bare" else 0)
        return least <= len(core) <= 200 and not _AMOUNT.match(after)
    if kind == "pin":
        return False
    least = {"sep": 5, "cell": 5, "far": 6, "bare": 6}[how] if kind != "key" else {"sep": 8, "cell": 8, "far": 12, "bare": 99}[how]
    if len(core) < least or _AMOUNT.match(re.sub(r"^\d+\+?", "", core) if core[0].isdigit() else ""):
        return False
    if re.search(r"\d", core):
        return not (_SLUG.fullmatch(core) and kind == "key" or re.fullmatch(r"(?:password|token|secret|pwd)\d", core)
                    or _DOTTED.fullmatch(core) and re.search(r"(?i)\.(?:\w*(?:password|token|secret|key|pwd|value|text))\d?$", core))
    return kind != "key" and len(v) >= 6 and bool(re.search(r"\w[!@#$%^&*~]+\w", v)) and not _DOTTED.fullmatch(core) and not re.search(r"&&|@\w+$|\*\*", v)


def _word(text: str, m, sep, got, kind) -> bool:
    """A plain word that is a password all the same: DB_PASSWORD='correct horse', password: "sunshine", or beside a login."""
    a, b, v, quoted = got
    name, low = m.group(0), v.lower()
    if quoted and name.isupper() and "=" in sep.group(1) and " " in v and kind != "key" and re.search(r"\d", v) and not _PLACE.match(v):
        return True                                              # DB_PASSWORD="correct horse 9"
    if kind == "key" or len(v) < 5 or not re.fullmatch(r"[A-Za-z]+(?: [A-Za-z]+){0,5}", v) or low in _WORDS or _PLACE.match(v) or re.search(r"passw|secret|token|\b(?:enter|your|must|too|please)\b", low):
        return False
    if name.isupper() and "=" in sep.group(1) and " " not in sep.group(0):
        return quoted or bool(re.match(r"[ \t\r]*(?:\n|$)", text[b:b + 9]))
    if v != low or " " in v:
        return False
    if quoted and text[b] in "\"'":
        return True
    start, end = text.rfind("\n", 0, m.start()), text.find("\n", b)
    if text[b:end if end >= 0 else len(text)].strip("*_`\"' \t\r"):
        return False
    near = [text[text.rfind("\n", 0, max(start, 0)) + 1:start] if start > 0 else "", text[end + 1:].split("\n", 1)[0] if end >= 0 else ""]
    return any((x := _LOGIN.match(n)) and x.group(1).strip("*`\"'.,;").lower() not in _WORDS and not _CALL.match(x.group(1)) for n in near)


# ---------------------------------------------------------------------------------------------- tables and lists
def _is_name(cell: str) -> str:
    """The kind when a cell only names it ("Password", "New password (temporary)", "كلمة المرور"), else ""."""
    c = re.sub(r"\([^()]*\)", " ", cell).strip(" \t\r*_`\"':")
    m = _NAME.search(c) if 0 < len(c) <= 48 else None
    if not m or _ABOUT.search(m.group(0)) or _GAP_ABOUT.search(c) or len((c[:m.start()] + " " + c[m.end():]).split()) > 2:
        return ""
    return _kind(m)


def _cell(cell: str, kind: str, login: bool) -> str:
    """A cell of a password column without its password."""
    def one(m):
        v = m.group(0).rstrip(_CLOSE)
        plain = login and kind in ("pass", "weak") and cell.strip(" \t\r*_`\"'") == v and re.fullmatch(r"[a-z]{5,}", v) and v not in _WORDS
        return HIDDEN + m.group(0)[len(v):] if plain or _looks(v, kind, "cell", cell[m.end():m.end() + 24]) else m.group(0)
    return re.sub(r"[^\s\"'`*_|<>][^\s\"'`|<>]*", one, cell)


def _tables(text: str) -> str:
    lines, i = text.split("\n"), 0
    while i < len(lines):
        ln = lines[i]
        i += 1
        if "|" not in ln and "\t" not in ln and "," not in ln and ";" not in ln or len(ln) > 5000 or not _NAME.search(ln):
            continue
        for sign, rx in (("|", r"(?<!\\)\|"), ("\t", "\t"), (",", ","), (";", ";")):
            cells = re.split(rx, ln)
            if len(cells) < 2:
                continue
            kinds = [_is_name(c) for c in cells]
            if not any(kinds):
                continue
            rule = sign == "|" and i < len(lines) and re.fullmatch(r"[\s|:>-]*-[\s|:>-]*", lines[i])
            if sign == "|" and not rule:                         # a row of its own: | Password | x |
                first = next(k for k, c in enumerate(cells) if c.strip(" >"))
                if kinds[first]:
                    lines[i - 1] = "|".join(c if k <= first else _cell(c, kinds[first], False) for k, c in enumerate(cells))
                break
            login = any(re.fullmatch(r"(?i)" + _WITH, c.strip(" \t\r*_`\"'")) for c in cells)
            k = i + (1 if rule else 0)
            while k < len(lines) and sign in lines[k]:
                row = re.split(rx, lines[k])
                if sign != "|" and len(row) != len(cells):
                    break
                first = next((x for x, c in enumerate(row) if c.strip(" >")), 0)
                lead = _is_name(row[first])
                lines[k] = sign.join(_cell(c, kinds[x], login) if x < len(kinds) and kinds[x] else _cell(c, lead, False) if lead and x > first else c
                                     for x, c in enumerate(row))
                k += 1
            i = k
            break
    return "\n".join(lines)


def _lists(text: str) -> str:
    """Under a line that only says "Passwords": "- Mail: x", "- Router - x"."""
    lines, kind, blank = text.split("\n"), "", 0
    for i, ln in enumerate(lines):
        item = re.match(r"\s*(?:[-*\u2022]|\d+[.)])\s+", ln)
        if not item:
            blank = 0 if ln.strip() else blank + 1
            if ln.strip() or blank > 1:
                kind = _is_name(ln.lstrip("# ")) if ln.strip() else ""
        elif kind:
            head, last = re.match(r"(.*[\s:=])?(.*)$", ln.rstrip(), re.S).groups()
            if head and (re.search(r"[:=\u2013-][\s*_]*$", head[item.end():]) or len(head) == item.end()):
                lines[i] = head + _cell(last, kind, False)
    return "\n".join(lines)
