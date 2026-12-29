"""Hides keys, tokens and passwords, and personal data (email addresses, phone numbers, US social security numbers,
card numbers, the name in a home folder path), in what the chat shows: tool output, tool cards (command, diff) and
approval details, on screen and in the saved transcript the app shows, in incident logs and in support reports. What
the model reads (and the agent's own session file, which holds it) is hidden too, on by default: every request has the
personal data (not the secrets an agent may need to fix a broken .env) replaced before it leaves this computer
(``scrub_messages``; MH_SCRUB_PERSONAL=2 hides only SSNs and card numbers, 0 turns it off). The model's own words are not filtered. MH_REDACT=0 turns this off."""
from __future__ import annotations

import os
import re

HIDDEN = "[hidden]"

_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?(-----END [A-Z0-9 ]*PRIVATE KEY-----|$)"),
    re.compile(r"\b(?:sk|rk|pk)-(?:ant-|proj-|live-|test-)?[A-Za-z0-9_-]{20,}"),        # OpenAI, Anthropic, Stripe
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b|\bgithub_pat_[A-Za-z0-9_]{40,}"),        # GitHub
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),                                         # AWS access key id
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),                                        # Slack
    re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),                                             # Google API key
    re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}"),                                            # GitLab
    re.compile(r"\bey[A-Za-z0-9_-]{15,}\.ey[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{10,}"),     # a JWT
    # a LiteLLM-style gateway names the key in its errors ("Budget has been exceeded! Key=<alias> (sk-...AB1x)"):
    # the alias and the masked tail point at one account's key, so neither goes into a log (0.0.33)
    re.compile(r"(?<=Key=)[A-Za-z0-9_.:-]{6,}"),
    re.compile(r"\b(?:sk|rk|pk)-(?:ant-|proj-|live-|test-)?\.{2,}[A-Za-z0-9]{2,8}\b"),
]
# key = value where the key names a secret: the key stays, the value goes
_ASSIGN = re.compile(r"(?i)(?<![A-Z0-9_.-])(?=[A-Z0-9_.-]*(?:api[_-]?key|access[_-]?key|secret|token|passw(?:or)?d|pwd|private[_-]?key|"
                     r"client[_-]?secret|auth(?!ored|ors?\b)))([A-Z0-9_.-]+[\"']?\s*[=:]\s*[\"']?)(?!(?:bearer|token|basic)\b)([^\s\"',;]{6,})")
_BEARER = re.compile(r"(?i)\b((?:authorization|proxy-authorization)\s*:\s*(?:(?:bearer|token|basic)\s*)?)([^\s\"']{8,})")
_URL_PASS = re.compile(r"(://[^/\s:@]+:)([^@\s/]{3,})(@)")


# ---- personal data
_EMAIL = re.compile(r"(?<![\w.+-])([\w.+-]+)@((?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,})")
_EMAIL_KEEP = {"git", "noreply", "no-reply", "root", "user"}            # a git remote, a bot address: not a person's
_EMAIL_KEEP_DOMAIN = ("example.com", "example.org", "example.net", "localhost")
_SSN = re.compile(r"(?<![\w-])\d{3}-\d{2}-\d{4}(?![\w-])")
_DIGIT_GROUPS = re.compile(r"(?<![\w-])(?<!\d\.)\d+(?:[ -]\d+)*(?![\w-])(?!\.\d)")
# the groups printed on a card, 13 to 19 digits; a number in one piece is a group of its own
_CARD_SHAPES = {(4, 4, 4, n) for n in (1, 2, 3, 4)} | {(4, 6, 4), (4, 6, 5), (4, 5, 6), (8, 8), (8, 4, 4), (4, 8, 4), (4, 4, 8)} | \
    {(4, 4, 4, 4, n) for n in (1, 2, 3)} | {(n,) for n in range(13, 20)}
# what cards in groups begin with: 2 to 6, four national kinds, and 1 for those of 15 digits. Other groups are a row of figures
_CARD_START = re.compile(r"[2-6]|81|8600|9792|9860")
_LONG_KIND = re.compile(r"6|5[06-8]")                                         # kinds that have up to 19 digits
_TIME_STAMP = re.compile(r"1[5-9]\d{14}(?:\d{3})?")                          # in millionths or billionths of a second
# an area code and an exchange start with 2 to 9: "(120) 340 1250" in a row of figures is not a phone number
_PHONE_US = re.compile(r"(?<![\w.+-])(?:\+?1[ .-]?)?(?:\([2-9]\d{2}\)[ .-]?|[2-9]\d{2}[ .-])[2-9]\d{2}[ .-]\d{4}(?![\w-])"
                       r"|(?<![\w.+-])(?:0\d{2}[ .-]|\(0\d{2}\)[ .-]?)\d{3}[ .-]\d{4}(?![\w-])")               # 011-234-5678: no figure begins with a 0
_US_ROW = re.compile(r"[2-9]\d{2} [2-9]\d{2} \d{4}")
_ROW_FIGURE = re.compile(r"(?<![\w.,-])\(?-?\d[\d,]*(?:\.\d+)?\)?%?(?![\w.,-])")
_PHONE_INTL = re.compile(r"(?<![\w.+-])\+(?!\d{16})\d{1,3}(?:[ .-]?\(?\d{1,5}\)?){2,5}(?![\w-])")
_HOME_POSIX = re.compile(r"(?<![\w.~])/(?:home|Users)/(?!Shared\b|runner\b|user\b)[^/\s'\"<>|:;,()]+")
_HOME_WIN = re.compile(r"(?i)(?<![\w.])[A-Z]:[\\/]Users[\\/](?!Public\b|Default\b)[^\\/\s'\"<>|:;,()]+")


def _luhn(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d = d * 2 - 9 if d * 2 > 9 else d * 2
        total += d
        alt = not alt
    return total % 10 == 0


_CARD_CUE = re.compile(r"(?i)(?:(?<![a-z])(?:cards?|visa|mastercard|amex)(?![a-z])|\u0628\u0637\u0627\u0642\u0629)[^\r\n\d]{0,15}\Z")


def _looks_like_card(digits: str, groups: int) -> bool:
    if len(digits) < 14:                                 # 13 digits: a time stamp or a budget more often than a card
        return False
    if groups == 1:
        return not _TIME_STAMP.fullmatch(digits)
    return bool(_CARD_START.match(digits)) or len(digits) == 15 and digits[0] == "1"


def _card_at(s: str, g: list, i: int) -> tuple[int, bool]:
    """How many of the groups g of s make a card from the group i on (0: none), and whether some looked like one."""
    seen = False
    cue = _CARD_CUE.search(s, max(0, g[i][0] - 30), g[i][0])                 # behind the word "card" any number that adds up is one
    found = 0
    for n in range(1, min(5, len(g) - i) + 1):
        if tuple(b - a for a, b in g[i:i + n]) not in _CARD_SHAPES:
            continue
        if n > 3 and all(1900 <= int(s[a:b]) <= 2100 for a, b in g[i:i + 4]):               # a row of years
            continue
        digits = "".join(str(int(c)) for c in s[g[i][0]:g[i + n - 1][1]] if c not in " -")   # also Arabic digits
        if cue or _looks_like_card(digits, n):
            if _luhn(digits):
                found = n
                if not _LONG_KIND.match(digits):         # a fifth group behind it is its code or its date
                    break
            seen = seen or n > 3
    return found, seen or found > 0


def card_spans(s: str) -> list[tuple[int, int]]:
    """Where the card numbers in s begin and end. Numbers that stand beside one another are read group by group, so a card
    behind another number ("1234-5678 4111 1111 1111 1111") or before a date ("... 1111 01/27") is found as it is printed."""
    spans = []
    for run in _DIGIT_GROUPS.finditer(s):
        if run.end() - run.start() < 13:
            continue
        at = run.start()
        g = [(at + m.start(), at + m.end()) for m in re.finditer(r"\d+", run.group(0))]

        def mixed(i, n):
            text = s[g[i][0]:g[i + n - 1][1]]
            return " " in text and "-" in text
        i = 0
        while i < len(g):
            if i and s[g[i][0] - 1] == "-":              # the middle of a longer number
                i += 1
                continue
            n, seen = _card_at(s, g, i)
            if n and mixed(i, n):                        # "2002 4111-1111-1111-1111" may add up from 2002 on: the evenly spaced one is it
                for k in range(i + 1, i + n):
                    m = _card_at(s, g, k)[0] if s[g[k][0] - 1] == " " else 0
                    if m and not mixed(k, m):
                        i, n = k, m
                        break
            if n:
                spans.append((g[i][0], g[i + n - 1][1]))
                i += n
            else:
                # a row of figures ("2100 2300 2500 2700 2900") is not tried again from each of its figures: one start in ten
                # would add up by chance. Where the spacing changes, another number may begin
                i += 4 if seen and not mixed(i, 4) else 1
    return spans


def _hide_cards(s: str) -> str:
    out, at = [], 0
    for a, b in card_spans(s):
        out += [s[at:a], "[card]"]
        at = b
    return "".join(out) + s[at:]


def _email(m: "re.Match") -> str:
    host = m.group(2).lower()
    if m.group(1).lower() in _EMAIL_KEEP or any(host == d or host.endswith("." + d) for d in _EMAIL_KEEP_DOMAIN):
        return m.group(0)
    if re.fullmatch(r"\dx\.(?:png|jpe?g|gif|webp|svg|avif)", host):        # logo@2x.png is a picture's name
        return m.group(0)
    return "[email]"


_PHONE_CUE = re.compile(
    r"(?i)(?:(?<![A-Za-z])(?:phone|tel|telephone|mobile|cell|call|fax|whatsapp|contact)(?![A-Za-z])"
    r"|\u0647\u0627\u062a\u0641|\u062c\u0648\u0627\u0644|\u0645\u0648\u0628\u0627\u064a\u0644"
    r"|\u062a\u0644\u064a\u0641\u0648\u0646|\u0648\u0627\u062a\u0633\u0627\u0628)[^\r\n\d]{0,20}\Z"
)


def _us_phone(m: "re.Match") -> str:
    """"202 315 1040" is a phone number, or three figures of a table read as text. It is a row of figures when the line
    above or below has three or more figures that are not a phone number themselves; a list of people's numbers has none."""
    if not _US_ROW.fullmatch(m.group(0)) or int(m.group(0)[-4]) == 0:        # no figure begins with a 0
        return "[phone]"
    s = m.string
    lines = s[max(0, m.start() - 800):m.start()].split("\n")
    if _PHONE_CUE.search(lines[-1][-35:]):
        return "[phone]"
    above, below = lines[:-1], s[m.end():m.end() + 800].split("\n")[1:]
    return m.group(0) if any(len(_ROW_FIGURE.findall(_PHONE_US.sub(" ", x))) >= 3 for x in above[-1:] + below[:1]) \
        else "[phone]"


_MONEY = re.compile(r" ?(?:[$\u20ac\u00a3%]|(?:USD|EUR|GBP|EGP|LE|AED|SAR|OMR|QAR|KWD|JPY|INR|CHF|CAD|AUD)\b)")
_MONEY_LABEL = re.compile(r"(?:[$\u20ac\u00a3%]|\b(?:USD|EUR|GBP|EGP|LE|AED|SAR|OMR|QAR|KWD|JPY|INR|CHF|CAD|AUD))[)\]]?[ \t]*[:=|,]?[ \t]*\Z")


_AFTER_PHONE = re.compile(r"(?<=\d{3}) \d{1,2}\Z")
_DAY_OR_HOUR = re.compile(r"(?i)[:/]\d| ?(?:am|pm|st|nd|rd|th|[ap]\.m\.)(?!\w)| (?:of )?(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]{0,6}(?!\w)"
                          r"| (?:\u064a\u0646\u0627\u064a\u0631|\u0641\u0628\u0631\u0627\u064a\u0631|\u0645\u0627\u0631\u0633|\u0623\u0628\u0631\u064a\u0644"
                          r"|\u0645\u0627\u064a\u0648|\u064a\u0648\u0646\u064a\u0648|\u064a\u0648\u0644\u064a\u0648|\u0623\u063a\u0633\u0637\u0633"
                          r"|\u0633\u0628\u062a\u0645\u0628\u0631|\u0623\u0643\u062a\u0648\u0628\u0631|\u0646\u0648\u0641\u0645\u0628\u0631"
                          r"|\u062f\u064a\u0633\u0645\u0628\u0631|\u0635\u0628\u0627\u062d\u0627|\u0645\u0633\u0627\u0621)")       # the months, "in the morning", "in the evening"


def _intl_phone(m: "re.Match") -> str:
    """An international number has at least 8 digits; a signed figure is not one. "+12.3%" and "+31.6% y-o-y" were
    masked as [phone], so every growth rate the model sent read "[phone]%" and the DCF plan was refused for
    placeholders (Edita real-model run, Dec 2026)."""
    t = m.group(0)
    if (tail := _AFTER_PHONE.search(t)) and _DAY_OR_HOUR.match(m.string, m.end()):                                   # "+44 20 7946 0958 23 May": the day is not dialled
        return "[phone]" + tail.group(0)
    end = m.string[m.end():m.end() + 2]
    if re.fullmatch(r"\+(?:19|20)\d\d-\d\d-\d\d", t):                    # a date with a sign before it
        return t
    # "+44 20 7946 0958 25%": the figure of the next column, not the end of the number
    last = re.search(r" \d+(\.\d+)?\Z", t)
    if last and (last.group(1) and "." not in t[:last.start()] or end[:1] == "%" or re.match(r"\.\d", end)) and \
            sum(c.isdigit() for c in t[:last.start()]) >= 10:
        return "[phone]" + last.group(0)
    if sum(c.isdigit() for c in t) >= 8 and _PHONE_CUE.search(m.string[max(0, m.start() - 35):m.start()]):
        return "[phone]"                                                 # "Phone: +44.20.7946.0958"
    # "+12 345 678 USD" or "+12 345 678.00": an amount in thousands, with its currency or its cents. Ten digits and a
    # currency are a phone number beside a column of currencies
    if re.fullmatch(r"\+\d{1,3}(?: \d{3})+(?:\.\d+)?", t) and (t[-3] == "." or sum(c.isdigit() for c in t) < 10 and _MONEY.match(m.string, m.end())):
        return t
    # a figure goes on past the match ("+12" of "+12.3%", "+12%"); a full stop that ends the sentence does not
    if sum(c.isdigit() for c in t) < 8 or end[:1] == "%" or re.match(r"\.\d", end) or re.fullmatch(r"\+\d+(?:[.,]\d+)+", t):
        return t
    # "+12025550142": 10 to 15 unbroken digits is a phone number unless money follows, and from 11 digits on also then
    # (an amount of that size is round)
    if re.fullmatch(r"\+\d+", t):
        money = (len(t) < 12 or t.endswith("000")) and (_MONEY.match(m.string, m.end()) or _MONEY_LABEL.search(m.string, max(0, m.start() - 12), m.start()))
        return "[phone]" if 10 <= len(t) - 1 <= 15 and not money else t
    return "[phone]"


def scrub_personal(text: str) -> str:
    """text with email addresses, phone numbers, US social security numbers, card numbers (13 to 19 digits that pass
    the Luhn check) and the user name in a home folder path (/home/jane, /Users/jane, C:\\Users\\jane becomes ~)
    replaced. Keys and passwords are ``redact``'s job."""
    s = str(text or "")
    if not s:
        return s
    s = _EMAIL.sub(_email, s)
    s = _SSN.sub("[SSN]", s)
    s = _hide_cards(s)
    s = _PHONE_US.sub(_us_phone, s)
    s = _PHONE_INTL.sub(_intl_phone, s)
    s = _HOME_POSIX.sub("~", s)
    s = _HOME_WIN.sub("~", s)
    return s


def redact(text: str) -> str:
    """text with secrets replaced by [hidden] and personal data by [email], [phone], [SSN], [card] and ~."""
    if not text or os.environ.get("MH_REDACT") == "0":
        return text
    s = str(text)
    for p in _PATTERNS:
        s = p.sub(HIDDEN, s)
    s = _BEARER.sub(lambda m: m.group(1) + HIDDEN, s)
    s = _ASSIGN.sub(lambda m: m.group(1) + (m.group(2) if m.group(2) == HIDDEN else HIDDEN), s)
    s = _URL_PASS.sub(lambda m: m.group(1) + HIDDEN + m.group(3), s)
    return scrub_personal(s)


_STRUCTURAL = frozenset({"role", "id", "type", "name", "tool_call_id", "tool_use_id", "model", "url", "image_url",
                         "media_type", "mime_type", "finish_reason", "call_id"})


def scrub_sensitive(text: str) -> str:
    """Only what no model needs to do a task: US social security numbers and card numbers. This is the default for
    requests when MH_SCRUB_PERSONAL=2; ``scrub_personal`` is the full set (the default)."""
    s = str(text or "")
    if not s:
        return s
    return _hide_cards(_SSN.sub("[SSN]", s))


def scrub_messages(messages, level: str = "all"):
    """A copy of chat ``messages`` with personal data removed from every text a request carries (message text, text
    parts, tool results). Secrets stay as they are: an agent may need them to do the work, and they are not personal
    data. Used by default (MH_SCRUB_PERSONAL empty or 1)."""
    def one(v):
        if isinstance(v, str):
            return scrub_personal(v) if level == "all" else scrub_sensitive(v)
        if isinstance(v, list):
            return [one(x) for x in v]
        if isinstance(v, dict):
            return {k: (x if k in _STRUCTURAL else one(x)) for k, x in v.items()}
        return v
    out = []
    for m in messages or []:
        out.append({k: (v if k in _STRUCTURAL else one(v)) for k, v in m.items()} if isinstance(m, dict) else m)
    return out
