"""Which data files beside a web page hold keys or passwords, so that the preview does not give them to the page
(preview_site.py). The page can read what it gets and send it anywhere, and nobody is asked first.

What is inside decides. locales/en/auth.json is the words of a sign-in form and tokens.json can be colours, while
config.json can hold a password: no list of names tells these apart. Private is
  * a value only a real key or a sign-in address has (_SHAPES), in any file;
  * a real value in a field called password, api key, secret, token ... ("Password", "At least 8 characters" and
    "YOUR_API_KEY" are not real values);
  * in a file whose name speaks of keys or passwords, also a value that looks like one with no field to say so.
A name alone is enough only when it says nothing but that (secrets.json, my-passwords.csv, a copy of .env)."""
from __future__ import annotations

import csv
import json
import re
import unicodedata
from functools import lru_cache

MAX_JSON = 8_000_000           # characters; a longer one is read as text
_WORD = re.compile(r"[^\W\d_]+")
_HUMP = re.compile(r"(?<=[a-z\d])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_PASS = (r"\w*pass ?words?|\w*passwd|\w*secrets?|pass ?phrases?|pass ?codes?|pass|pwd|psw|pw|creds?|credentials?|pin codes?"
         r"|passwort|kennwort|wachtwoord|contrasenas?|senhas?|parola|sifre|motdepasse|mots? de passe|mdp|пароли?ь?|密码"
         r"|كلم(?:ة|ه|ات) (?:ال)?(?:سر|مرور)(?: \w+)*|(?:ال)?باسوو?رد(?:ات)?|(?:ال)?(?:رقم|رمز|كود) (?:ال)?سري(?: \w+)*")
_KEYS = (r"\w*api ?keys?|(?:secret|private|access|encryption|signing|master|account|server|service|role|auth|openai|anthropic"
         r"|stripe|license) ?keys?|(?:access|auth|refresh|bearer|session|api|bot|github|secret) ?tokens?|authorization")
_FIELD = tuple((k, re.compile(rf"(?:^| )(?:{p})$")) for k, p in (("pass", _PASS), ("key", _KEYS), ("token", r"\w*tokens?|jwt|cookies?|session ?id|session")))
_NOT_FIELD = re.compile(r"\b(?:page|next|previous|continuation|cursor|sync|design|colou?r|css|public|publishable)\b")
# One of these is in every such field name; looking for them first keeps a large file quick.
_STEMS = """pass pwd psw pw secret cred pincode kennwort wachtwoord contrase senha parola sifre mdp парол 密码 key token jwt cookie
    session authorization كلمة كلمه كلمات باسو سري""".split() + ["pin code"]

# (what is always in it, the shape)
_SHAPES = [(lit.split(), re.compile(p)) for lit, p in (
    ("PRIVATE", r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY"), ("Netscape", r"# Netscape HTTP Cookie File"),
    ("sk-", r"\bsk-(?:ant|proj|or|svcacct)-[\w-]{20}|\bsk-[A-Za-z0-9]{32}"), ("k_live_", r"\b[sr]k_live_[A-Za-z0-9]{16}"),
    ("whsec_", r"\bwhsec_[A-Za-z0-9]{20}"), ("ghp_ gho_ ghu_ ghs_ ghr_", r"\bgh[pousr]_[A-Za-z0-9]{36}"), ("github_pat_", r"\bgithub_pat_\w{40}"),
    ("glpat-", r"\bglpat-[\w-]{20}"), ("xox xapp-", r"\b(?:xox[abprs]|xapp)-[A-Za-z0-9-]{20}"), ("hf_", r"\bhf_[A-Za-z]{30}"),
    ("npm_", r"\bnpm_[A-Za-z0-9]{36}"), ("SG.", r"\bSG\.[\w-]{16,}\.[\w-]{16,}"), ("AIza", r"\bAIza[\w-]{35}"), ("GOCSPX-", r"\bGOCSPX-[\w-]{20}"),
    ("ya29.", r"\bya29\.[\w-]{20}"), ("eyJ", r"\beyJ[\w-]{10,}\.eyJ[\w-]{10,}\.[\w-]{10,}"),
    ("AKIA", r"\bAKIA(?![0-9A-Z]*EXAMPLE)[0-9A-Z]{16}\b"))]               # AWS prints AKIA...EXAMPLE in its manual
_SIGN_IN = re.compile(r"://[^\s/:@\"'<>]{1,64}:([^\s/@\"'<>]{3,200})@")        # postgres://ann:hunter2@host

# Not a value but a stand-in, a label, an address, a colour, a size, a date or a rule.
_STAND_IN = re.compile(r"your|^(?:insert|enter|replace|<|\{|\[|\^|@|%|--|\$[{A-Z\d]|\()|::|\{\{|\$\{|x{4,}|\*{2,}|•|\.\.\.|…|example|placeholder|change[-_]?me"
                       r"|process\.env|^(?:null|none|true|false|undefined|unknown|optional|required)$", re.I)
_PLAIN = re.compile(r"^(?:[a-z][a-z0-9+.-]*://|data:|blob:|mailto:|var\(|rgba?\(|hsla?\(|calc\(|cubic|#[0-9a-f]{3,8}$|pk[_.]|0x[0-9a-f]{40}$"
                    r"|-?[\d.]+(?:px|r?em|%|m?s|v[hw]|deg|pt|fr|x|st|nd|rd|th|am|pm|[kmg]b)?$|\d{4}-\d\d(?:-\d\d.*)?$|v?\d+(?:\.\d+)+$)"
                    r"|\.(?:png|jpe?g|gif|webp|svg|ico|json|html?|m?js|tsx?|css|py|sh|ps1|txt|md|csv|xml|pdf|woff2?|mp[34])$", re.I)
_LABELS = frozenset("""text string hidden lock locked input field key keys token tokens auth login mask masked shield secure varchar char bytea
    min max error invalid type label form user bearer basic value forgot reset confirm new old show hide hint title""".split())
# In a file named for keys: fields whose long values are no secret (a list of coins has addresses, a map file has mappings).
_OPEN = re.compile(r"\b(?:address|mint|hash|integrity|id|uuid|checksum|sha|digest|signature|ur[il]|src|href|image|icon|logo|cid|mappings|public key)$")

# Whose it is or which copy, never what it is.
_ASIDE = frozenset("""my our the all list main default root prod production dev development staging stage test testing live
    local old new copy final backup bak example sample github gitlab bitbucket google gcp aws azure openai anthropic claude gemini
    stripe paypal slack telegram discord twilio sendgrid firebase supabase vercel netlify cloudflare npm pypi huggingface hf db""".split())
_ONLY = frozenset("secrets passwords credentials creds logins".split())
_NAME_PASS = re.compile(rf"(?:^| )(?:{_PASS}|logins?|login (?:details|data|info)|(?:recovery|backup|fa) codes?|بيانات (?:ال)?(?:دخول|حسابات?))(?: |$)")
_NAME_KEYS = re.compile(r"\b(?:\w*keys?|\w*tokens?|secret|o?auth|cookies?|jwt|wallet|mnemonic|seed|phrases?|rsa|dsa|ecdsa|ed|ssh|adminsdk|service ?accounts?"
                        r"|مفتاح|مفاتيح)\b")
_NAMED = rf"(?:^| )(?!(?:pass|pw)(?: |$))(?:{_PASS})(?: |$)|{_NAME_KEYS.pattern}"
_ABOUT = re.compile(r"\b(?:forgot|forgotten|reset|change|strength|policy|rules|generator|checker|meter|tips|common)\b")
_FOLDER = re.compile(r"(?:my |prod )?(?:secrets?|credentials?|private ?keys?|(?:api |access )?keys)")


def _open(text: str) -> str:
    """The same letters without their marks: a Mac writes ñ and أ in a file name as two characters."""
    return text if text.isascii() else "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


@lru_cache(4096)
def _words(name: str) -> tuple:
    return tuple(w.lower() for w in _WORD.findall(_HUMP.sub(" ", _open(name))))


def _stems(text: str) -> list:
    low = text.lower()
    return [s for s in _STEMS if s in low]


@lru_cache(4096)
def _kind(field: str) -> str:
    """What a field's name says is in it: "pass", "key", "token" or nothing. Its last words tell: passwordHint is a hint."""
    if not _stems(field):
        return ""
    text = " ".join(_words(field[-80:]))
    return "" if _NOT_FIELD.search(text) else next((k for k, p in _FIELD if p.search(text)), "")


def _random(v: str) -> bool:
    """Letters and digits thrown together, as only a machine does: a8F3k2..., not gray100-hover or getElementById."""
    s = max(re.split(r"[^A-Za-z0-9]+", v), key=len)
    if len(s) < 12 or not re.search(r"\d", s) or not re.search(r"[A-Za-z]", s):
        return False
    turns = len(re.findall(r"(?<=[a-z])(?=[A-Z\d])|(?<=[A-Z])(?=\d)|(?<=\d)(?=[A-Za-z])", s))
    return turns >= 3 and turns / len(s) >= 0.2


def _clean(v) -> str:
    """The value when it can be a secret at all, or ""."""
    v = str(v).strip().strip("\"'`")
    return "" if not 4 <= len(v) <= 5000 or re.search(r"\s", v) or _STAND_IN.search(v) or (_PLAIN.search(v) and not v.isdigit()) else v


def _mixed(v) -> bool:
    """One word of letters with a digit or a sign inside: hunter2, p@ssword."""
    v = _clean(v).rstrip(".:!?*,")
    return 6 <= len(v) and bool(re.search(r"[^\W\d_]", v)) and not v.startswith(("/", "./", "../")) and \
        bool(re.search(r"\d|^[!#$&+=~]*\w+[!@#$%^&*+=~]+\w", v))


def _real(kind: str, v, sure: bool = True) -> bool:
    """Whether v, in a field of this kind, is a secret and not a label. sure: the field itself holds it, in so many words."""
    if kind == "pass" and re.fullmatch(r"(?:[a-z]{3,8} ){11,23}[a-z]{3,8}", str(v).strip()):       # the words that open a wallet
        return True
    if kind == "key":
        v = re.sub(r"^(?:Bearer|Basic|Token) ", "", str(v).strip())
    v = _clean(v)
    if not v or kind == "token" or _random(v):
        return bool(v) and _random(v)
    if v.startswith(("/", "./", "../")):
        return False
    if kind == "key":
        return len(v) >= 8 and bool(re.search(r"\d", v) and re.search(r"[A-Za-z]", v))
    if re.search(r"\d", v):
        return sure or _mixed(v)
    if _mixed(v):
        return True
    return sure and bool(re.fullmatch(r"[a-z][A-Za-z]{3,}", v)) and not any(w in _LABELS or _kind(w) for w in _words(v))


def _json_pairs(top):
    """(field, kind, value, sure) for every value. What is in a field called passwords is a password whatever it is called there,
    and {"name": "password", "value": ...} is a field too."""
    todo = [("", "", top, True)]
    while todo:
        field, kind, v, sure = todo.pop()
        if isinstance(v, dict):
            said = ""
            if any(k in v for k in ("value", "Value", "val", "content", "secret")):
                said = next((_kind(x) for k, x in v.items() if str(k).lower() in ("name", "key", "field", "label", "title", "id")
                             and isinstance(x, str) and _kind(x)), "")
            for k, x in v.items():
                own = _kind(str(k)) or (said if str(k).lower() in ("value", "val", "content", "secret") else "")
                todo.append((str(k), own or kind, x, bool(own)))
        elif isinstance(v, list):
            todo.extend((field, kind, x, sure) for x in v)
        elif isinstance(v, str) or (kind == "pass" and sure and isinstance(v, int) and not isinstance(v, bool)):
            yield field, kind, v, sure


_VALUE = r"[\"'`*]{0,3}((?<=[\"'`])[^\"'`\n]*|[^\s\"'`<>,;|]+)"
_SAID = re.compile(r"([\w. -]{0,30}?)[\"'`*]*\s*(?:(:=|=>|->|[:=：>])|\||\bis\b|هي|هو|value\s*=)\s*" + _VALUE)
_BESIDE = re.compile(r"(\w*(?: [\w-]+)?)()[ \t]+" + _VALUE)
_END = re.compile(r"[ \"'`*]*(?:$|[\n\r<>,;|#}/])")


def _text_pairs(text: str, stems: list):
    """The same for a text that is not JSON: password: x, API_KEY=x, <password>x</password>, | password | x |, "the password is x"."""
    done, low = 0, text.lower()
    if len(low) != len(text):                                     # a letter that is longer in lower case
        low = text
    for m in re.finditer("|".join(map(re.escape, stems)) or "$^", low):
        i = m.start()
        if i < done:
            continue
        back = re.search(r"[\w.-]*(?: [\w.-]+){0,2} ?$", text[max(0, i - 30):i]).group()
        for form in (_SAID, _BESIDE):
            a = form.match(text, i, i + 400)
            kind = _kind(back + a.group(1)) if a else ""
            # "password hunter2" may be one, "password field" is not
            if kind and (form is _SAID or re.search(r"\d", a.group(3))):
                done = a.end()
                yield kind, a.group(3), bool(a.group(2)) and bool(_END.match(text, a.end()))
                break


def _rows(text: str):
    first = text[:20_000].lstrip().split("\n", 1)[0]
    cut = max(",;\t|", key=first.count)
    try:
        yield from csv.reader(text.lstrip().splitlines(), delimiter=cut)
    except csv.Error:
        return


def _table_private(text: str) -> bool:
    kinds: list = []
    for i, row in enumerate(_rows(text)):
        if i == 0:
            kinds = [_kind(c) for c in row]
            if not any(kinds):
                return False
        elif any(k and _real(k, c) for k, c in zip(kinds, row)):
            return True
    return False


def _hint(name: str) -> str:
    """What the file's name suggests: "only" (it says nothing else), "pass", "keys" or nothing."""
    words = _words(name)
    text, left = " ".join(words), [w for w in words if w not in _ASIDE]
    if left and set(left) <= _ONLY:
        return "only"
    if _NAME_PASS.search(text) and not (_ABOUT.search(text) and not {"my", "our", "account"} & set(words)):
        if "secret" not in words or left[-1:] == ["secret"] or _NAME_PASS.search(text.replace("secret", "")):      # not secret-santa
            return "pass"
    return "keys" if _NAME_KEYS.search(text) and "public" not in words else ""


def _text(data: bytes) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):                    # Excel and Notepad on Windows
        return data.decode("utf-16", errors="replace")
    return data.decode("utf-8-sig", errors="replace")


def private_data(name: str, data: bytes) -> bool:
    """Whether a data file (its name with the ending, and what is in it) holds a key or a password."""
    stem, _, ext = name.rpartition(".")
    ext = ext.lower()
    hint, text = _hint(stem), _text(data)
    if "env" in _words(stem)[-2:] and stem.lower() != "env" or (stem.lower(), ext) == ("env", "txt"):       # a copy of .env
        hint = "only" if ext == "txt" else "pass"                 # env.json alone is a page's own settings
    if hint != "only" and (ext == "xml" or ext == "md" and not re.search(_NAMED, " ".join(_words(stem)))):
        hint = ""                                                 # XML names its fields; "notes pass 2.md" is a second round
    if not text.strip():
        return False
    if hint == "only" or any(p.search(text) for lits, p in _SHAPES if any(x in text for x in lits)) or any(_real("pass", m.group(1)) for m in _SIGN_IN.finditer(text)):
        return True
    stems = _stems(text)
    if not hint and not stems and "\\u" not in text:
        return False
    if ext in ("json", "map", "geojson", "topojson", "webmanifest") and len(text) <= MAX_JSON:
        try:
            top = json.loads(text)
        except (ValueError, RecursionError):                      # half written, or with comments: read as text below
            pass
        else:
            for field, kind, v, sure in _json_pairs(top):
                if kind and _real(kind, v, sure):
                    return True
                if hint and isinstance(v, str) and not _OPEN.search(" ".join(_words(field))) and \
                        (_mixed(v) if hint == "pass" else _random(_clean(v)) or _real("pass", v, False) and v == top):
                    return True
            return False
    if ext == "md":                                               # an example in a manual; a real key in it was found above
        text = re.sub(r"^```.*?^```", "", text, flags=re.M | re.S)
    if any(_real(*pair) for pair in _text_pairs(text, stems)):
        return True
    if ext in ("csv", "tsv"):
        return hint == "pass" or _table_private(text) or hint == "keys" and any(_random(_clean(c)) for r in _rows(text) for c in r)
    if not hint or ext == "vtt":
        return False
    tokens = [t for t in re.split(r"[\s()<>\"'`,;|=]+", text) if t]
    if hint == "keys":
        return any(_random(_clean(t)) for t in tokens) or (len(tokens) == 1 and _mixed(tokens[0])) or _real("pass", " ".join(tokens), False)
    lines = sum(1 for x in text.splitlines() if x.strip())
    prose = len(tokens) >= 30 and len(tokens) >= 5 * lines        # an article about passwords, not a list of them
    return not prose or any(_mixed(t) for t in tokens)


def private_folder(name: str, data: bool) -> bool:
    """Whether a folder's name says so. A folder about passwords can hold pages, so then only its data files count."""
    text = " ".join(_words(name))
    if re.fullmatch(r"secrets?|credentials?|private ?keys?", text):
        return True
    return data and bool(_FOLDER.fullmatch(text) or re.search(r"(?:^| )passwords$", text))
