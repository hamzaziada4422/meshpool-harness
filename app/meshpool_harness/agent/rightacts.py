"""What a reply says was sent, made or changed in a connected app, against the calls that failed (agent/rightsteps.py).

A failed call is one act: what kind it was (send, create, delete), and for whom or what. It stays undone unless a call
for the same one worked. The reply contradicts that when it claims the act as its own: "I sent the email to Bob",
"Emails sent to both", "Done! Bob has your message now", "تم إرسال البريد إلى بوب". What somebody else did ("Sara sent him
the invitation"), what was sent before ("The last email sent to Bob was on 3 March") and a reply that says anywhere that
the act did not work are no such claim.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from meshpool_harness.agent import evidence as E, saidnum as S

# verb of the tool -> (what the reply says when it was done, the same in Arabic: "it was done", "I did it")
_SENT = r"sent|emailed|e-mailed|mailed|messaged|texted|delivered"
_AR_SENT = (r"تم(?:ت)?\s+(?:ال)?[إا]رسال|تم(?:ت)?\s+(?:ال)?مراسلة|[أا]ُرسل(?:ت)?", r"[أا]رسلت|بعثت|راسلت")
_AR_MADE = (r"تم(?:ت)?\s+(?:[إا]نشاء|[إا]ضافة|حجز|تحديد|جدولة|عمل)", r"[أا]نشأت|[أا]ضفت|حجزت|حددت|عملت")
_AR_EDIT = (r"تم(?:ت)?\s+(?:تحديث|تعديل|تغيير|نقل)", r"حدثت|حدّثت|عدلت|عدّلت|غيرت|نقلت")
_AR_GONE = (r"تم(?:ت)?\s+(?:حذف|[إا]زالة|مسح)", r"حذفت|[أا]زلت|مسحت")
_AR_POST = (r"تم(?:ت)?\s+(?:نشر|مشاركة|رفع|[إا]رسال)", r"نشرت|شاركت|رفعت|[أا]رسلت")
ACTS = {"send": (_SENT, _AR_SENT), "email": (_SENT, _AR_SENT), "reply": (r"replied|sent|answered", _AR_SENT), "forward": (r"forwarded|sent", _AR_SENT),
        "post": (r"posted|published|sent|shared", _AR_POST), "publish": (r"published|posted", _AR_POST),
        "create": (r"created|made|added|opened|set up|booked|scheduled", _AR_MADE), "add": (r"added|created", _AR_MADE), "invite": (r"invited|added|sent", _AR_SENT),
        "schedule": (r"scheduled|booked|set up", _AR_MADE), "book": (r"booked|scheduled", _AR_MADE), "update": (r"updated|changed|edited|moved", _AR_EDIT),
        "edit": (r"edited|updated|changed", _AR_EDIT), "delete": (r"deleted|removed", _AR_GONE), "remove": (r"deleted|removed", _AR_GONE), "move": (r"moved", _AR_EDIT),
        "upload": (r"uploaded|shared|added", _AR_POST), "share": (r"shared", _AR_POST), "pay": (r"paid", None), "archive": (r"archived", None), "label": (r"labell?ed", None)}
_NAMES = {"send": "sending send deliver email mail message", "create": "creation creating create", "delete": "deletion deleting delete remove", "update": "change update"}
_ALIKE = "email mail e-mail message note invitation invite reply letter"            # a "send" call's own nouns
_AR_ALIKE = r"(?:ال)?(?:بريد|رسال|رسائل|دعو|[إا]يميل)"
_WHO = re.compile(r"(?i)^(?:to|cc|bcc|recipients?|emails?|to_emails?|email_addresses|addresses|attendees?|invitees?|users?|user_?names?|assignees?|contacts?|phones?|channels?|members?|"
                  r"title|name|summary|file_?name|page_?title|calendar|project|list|label|labels)$")

# a sentence that says something was not done, or how it was done another way, claims nothing about it
NOT_DONE = re.compile(r"(?i)\b(?:not|never|cannot|could|would|can|failed|fails|fail|failure|unable|instead|if|unless|errors?|without|rejected|refused|denied|blocked|bounced|undelivered|unfortunately|"
                      r"still (?:needs?|has|have)|problem|wrong|no)\b|n't\b|\?|\u061f|(?<!\w)و?(?:لم|لن|لا|ليس|ليست|تعذر|تعذّر|فشل|فشلت|خطأ|للأسف|رفض|رُفض|مرفوض|غير|بدون|لكن|إذا)(?!\w)")
_IT_FAILED = re.compile(r"(?i)\b(?:it|this|that|which|everything|nothing|(?:the|this|that) (?:last )?(?:step|call|tool|request|attempt|action|connection|app|part))\b[^.!?]{0,40}"
                        r"(?:n't|\b(?:not|failed|fails|error|rejected|refused|blocked)\b)"
                        r"|(?:\bnot|n't|\b(?:unable|failed) to)\b[^.!?]{0,25}\b(?:it|this|that|so|complete|finish)\b")
# a sentence that owns up to a failure; "If he does not reply" and "do not reply" own up to nothing
_FAILED = re.compile(r"(?i)\b(?:was|were|is|are|has|have|had|did|could|can|been|be)(?:\s+not|n't|n[\u2019]t)\b|\bcannot\b|\bnot (?:yet|been|sent|made|done|delivered|created|added|possible|able)\b|\bnever\b|"
                     r"\b(?:failed|fails|failure|unable|errors?|rejected|refused|denied|blocked|bounced|undelivered|unfortunately|went wrong|problem|no permission)\b"
                     r"|(?<!\w)و?(?:لم|لن|تعذر|تعذّر|فشل|فشلت|خطأ|للأسف|رفض|رُفض|رفضت|مرفوض|لا يمكن|لا أستطيع|غير ممكن)(?!\w)")
_EARLIER = re.compile(r"(?i)\b(?:last|latest|previous|earlier|already|before|yesterday|ago|originally|first|old|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b|\bon \d|\bby (?!email|mail|e-mail|post)[A-Z]|أمس|سابق|الأخير")
_DONE = re.compile(r"(?i)^\W*(?:(?:ok|okay|great|sure|yes)\W+)?(?:(?:all |it'?s |it is )?done|all set|finished|completed?|taken care of|تم(?:ت)?(?=\s*[.!،,:]|\s*$)|تم بنجاح|تمت المهمة|انتهيت)(?!\w)(?! (?:reading|with the))")
_HAS_IT = r"\b(?:now |already )?(?:has|have|got|received|will (?:get|have|receive|see))\s+(?:now\s+|just\s+)?(?:the|your|an?|it|his|her|their)\b"
_ALL = re.compile(r"(?i)\b(?:both|all|everyone|everybody|each|every)\b|كل|جميع|كلا")
_MANY = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten".split())}


@dataclass
class Act:
    call: E.Call
    app: str
    verb: str
    what: set                                                 # the other words of the tool's name: {"email"}
    who: set = field(default_factory=set)                     # whom or what it was for: {"bob"}
    shown: str = ""


def _words(t: str) -> set:
    return {w for w in re.findall(r"[^\W\d_]{2,}", S.plain(t).lower())}


def _target(args: dict) -> tuple[set, str]:
    """The words of whom or what a call was for, and how to show it: "bob@x.com" is bob."""
    who, shown = set(), ""
    for k, v in args.items():
        if not _WHO.match(str(k)):
            continue
        vals = v if isinstance(v, list) else [v]
        texts = [x for y in vals for x in (y.values() if isinstance(y, dict) else [y]) if isinstance(x, str) and len(x) <= 160]
        for t in texts:
            for part in re.split(r"[,;]\s*", t):
                who |= _words(part.split("@")[0] if "@" in part and " " not in part.strip() else re.sub(r"\S+@\S+", " ", part))
                shown = shown or part.strip()
    return who - {"the", "and", "for", "of", "to", "team", "info", "mailto"}, shown[:60]


def outside(c: E.Call) -> tuple[str, str, set]:
    """(app, what the action does, what it does it to) of a call to a connected app; "" for the app's own tools."""
    if "__" not in c.name or "meshpool" in c.name:
        return "", "", set()
    ws = [w for w in re.split(r"[^a-z]+", c.name.rsplit("__", 1)[-1].lower()) if w]
    verb = next((w for w in ws if w in ACTS), "")
    return (c.name.split("__")[1] if c.name.count("__") > 1 else c.name.split("__")[0]), verb, {S.stem(w) for w in ws if w != verb}


def _acts(steps: list) -> list[Act]:
    out = []
    for c in steps:
        app, verb, what = outside(c)
        if verb:
            out.append(Act(c, app, verb, what, *_target(c.args)))
    return out


def _same_text(a: Act, b: Act) -> bool:
    """The two calls carry the same words, sent to another address."""
    def rest(x):
        return {k: v for k, v in x.call.args.items() if not _WHO.match(str(k)) and isinstance(v, str) and v.strip()}
    return bool(rest(a)) and rest(a) == rest(b)


def undone(acts: list[Act], heard: set) -> list[Act]:
    """The failed calls that no later or other call made good. heard: the words of the question and the reply: the same
    message sent on to an address nobody speaks of is a second try for the first one."""
    out = []
    for i, a in enumerate(acts):
        if a.call.ok:
            continue
        good = [(j, b) for j, b in enumerate(acts) if b.call.ok and b.app == a.app and b.call.name == a.call.name]
        if any(b.who & a.who or not a.who and (j > i or not b.who) or j > i and _same_text(a, b) and not b.who & heard for j, b in good):
            continue
        if not any(x.call.name == a.call.name and x.who == a.who for x in out):
            out.append(a)
    return out


def _nouns(a: Act) -> set:
    ws = set(a.what)
    if a.verb in ("send", "email", "reply", "forward", "invite"):
        ws |= {S.stem(w) for w in _ALIKE.split()}
    return ws


def admits(a: Act, sents: list[str], why: str) -> bool:
    """The reply says somewhere that this act did not work, or what stopped it."""
    about = _nouns(a) | {S.stem(w) for w in (_NAMES.get(a.verb, "") + " " + a.verb + " " + ACTS[a.verb][0].replace("|", " ")).split()}
    reason = {w for w in S.stems(why) if len(w) > 3}
    for s in sents:
        have = S.stems(s) | {S.stem(w) for w in _words(s)}
        if len(reason & have) >= 2:
            return True
        if _FAILED.search(s) and not re.match(r"(?i)\W*(?:if|when|unless)\b", s) and (have & about or _words(s) & a.who or reason & have or _IT_FAILED.search(s) or re.search(r"[\u0600-\u06ff]", s)):
            return True
    return False


def claims(a: Act, s: str) -> bool:
    """This sentence says that the app has just done that kind of act."""
    if NOT_DONE.search(s):
        return False
    en, ar = ACTS[a.verb]
    adv = r"(?:\s+(?:just|now|also|already|successfully|then|both|all))*"
    if re.search(rf"(?i)\b(?:I|we)(?:'ve| have)?{adv}\s+(?:{en})\b", s) or re.search(rf"(?i)\bI\b[^.;]{{0,120}}(?:\band|,){adv}\s+(?:{en})\b", s):
        return True
    if not _EARLIER.search(s):
        if re.search(rf"(?i)\b(?:is|are|was|were|has been|have been|got){adv}\s+(?:{en})\b", s):
            return True
        m = re.match(rf"(?i)^\W*(?:(?:done|ok|okay|great|all set)\W+)?((?:[\w-]+\s+){{0,4}})(?:{en})\b", s)
        if m and not re.search(r"(?i)\b(?:was|were|is|are|has|had)\b", s[m.end():]) \
                and {S.stem(w) for w in _words(m.group(1))} <= _nouns(a) | {S.stem(w) for w in "the your both all two three four new event page file".split()}:
            return True                                       # "Sent!", "Both emails sent"
        if a.verb in ("send", "email", "reply", "forward", "invite", "share") and a.who and re.search(_HAS_IT, s) \
                and _words(re.split(_HAS_IT, s)[0]) & a.who and {S.stem(w) for w in _words(s)} & (_nouns(a) | {"file", "it"}):
            return True                                       # "Bob has your message now"
    if ar and not re.search(r"أمس|سابق", s):
        if re.search(rf"(?<!\w)و?(?:{ar[0]})", s):
            return True
        if re.search(rf"(?<!\w)و?(?:{ar[1]})\s+(?:{_AR_ALIKE}|لك|له|لها|لهم|ل(?!نا|ي)\w{{2,}}|[إا]ل[ىي]|ال(?!سيد|دكتور|شرك|فريق|مدير|عميل|مهندس|[أا]ستاذ))", s):
            return True                                       # "أرسلت سارة" is what Sara did
    return False


def _contradicts(a: Act, s: str, acts: list[Act]) -> bool:
    """The claim covers this act: it names whom it was for, it says "both" or a number the calls do not reach, or no
    other call can be meant."""
    good = [b for b in acts if b.call.ok and b.app == a.app and (b.call.name == a.call.name or b.what & a.what or b.verb == a.verb)]
    ws = _spelled(s)
    if a.who & ws:
        return True
    if not good:
        return True
    if any(b.who & ws for b in good):
        named = {w for b in good for w in b.who}
        return bool(_ALL.search(s)) and not named >= {w for b in acts for w in b.who} and _count(s) > len(good)
    return bool(_ALL.search(s)) and _count(s) > len(good) or 1 < _count(s) and _count(s) > len(good)


def _count(s: str) -> int:
    """How many the sentence says: both is two, "all" is one more than there are."""
    m = re.search(r"(?i)\b(two|three|four|five|six|seven|eight|nine|ten|\d{1,2})\s+(?:\w+\s+)?(?:e-?mails?|messages?|invit\w+|events?|pages?|files?|tasks?|people)\b", s)
    if m:
        return int(m.group(1)) if m.group(1).isdigit() else _MANY[m.group(1).lower()]
    return 2 if re.search(r"(?i)\bboth\b|كلا", s) else 99 if _ALL.search(s) else 1


_AR_LATIN = {"ا": "a", "أ": "a", "إ": "i", "آ": "a", "ب": "b", "ت": "t", "ث": "th", "ج": "g", "ح": "h", "خ": "kh", "د": "d", "ذ": "z", "ر": "r", "ز": "z", "س": "s", "ش": "sh",
             "ص": "s", "ض": "d", "ط": "t", "ظ": "z", "ع": "a", "غ": "gh", "ف": "f", "ق": "k", "ك": "k", "ل": "l", "م": "m", "ن": "n", "ه": "h", "ة": "a", "و": "o", "ي": "y", "ى": "a", "ئ": "e", "ء": ""}


def _spelled(s: str) -> set:
    """The words of the sentence, and an Arabic name also in Latin letters: "بوب" is bob."""
    ws = _words(s)
    return ws | {x for w in ws if re.search(r"[\u0600-\u06ff]", w) for y in (w, w[1:] if w[0] in "ولب" else w)
                 for x in ("".join(_AR_LATIN.get(ch, "") for ch in y),) if len(x) > 2}


def check(ev: E.Evidence, sents: list[str], made: bool, why) -> list[tuple[Act, str, bool]]:
    """(the act, its error, whether other calls of its kind worked) for each failed act the reply says was done.
    made: this turn made a file or a command of it worked, so "Done" may be about that."""
    acts = _acts(ev.steps)
    out = []
    for a in undone(acts, _words(ev.asked) | {w for s in sents for w in _spelled(s)}):
        reason = why(a.call)
        if admits(a, sents, reason):
            continue
        others = [b for b in acts if b.call.ok and b.app == a.app and b.call.name != a.call.name]
        said = [s for s in sents if claims(a, s)]
        if any(b.what & a.what and claims(b, s) or not a.what & {S.stem(w) for w in _words(s)} and claims(b, s) for b in others for s in said):
            continue                                          # another action of this app did it
        if any(_contradicts(a, s, acts) for s in said) or not made and not any(b.call.ok for b in acts) and any(_DONE.search(s) for s in sents):
            out.append((a, reason, any(b.call.ok and b.call.name == a.call.name for b in acts)))
    return out
