"""Which option a slide's title picks as the winner. A title names options for many reasons ("Building in house is the
slowest route"), so a row is marked from it only when the title says so in a word of preference, about that one option,
with nothing against it, and the scores on the slide do not say otherwise. "We recommend" says nothing by itself: the title may
recommend an option, or recommend against it, or its end, so what is recommended has to be the option."""
from __future__ import annotations

import re

from . import parts as P

# a new thought: what is said after it is about something else ("Option A is cheapest, yet Option B wins on scale")
_TURN = r"\bbut\b|\byet\b|\bhowever\b|\bلكن\b|\bإلا أن\b"
_ASIDE = r"\balthough\b|\bthough\b|\bwhile\b|\bwhereas\b|\bdespite\b|\bبينما\b|\bرغم\b"
_SPLIT = re.compile(rf"(?i)({_TURN}|{_ASIDE}|[:;!]|\s[–—-]\s|—)")
# what the option is held against: the names after it are the others
_CUT = re.compile(r"(?i)\b(?:than|over|versus|vs|ahead of|beats?|(?:outscor(?:es?|ed)|outperform(?:s|ed)?)(?! by)|instead of|not)\b"
                  r"|(?:أفضل|أعلى|أقوى|أسرع|أقل)\s+من\b|\bوليس\b|\bبدلا من\b")

# the writer's call, whatever the scores: "should choose", "is the system to buy"
_DO = r"(?:choose|select|pick|adopt|approve|buy|back|fund|sign|go (?:with|for|ahead with)|opt for|prefer|award)"
_CALLS = re.compile(
    rf"(?i)^\s*(?:we |let us |let's )?{_DO}\b|\b(?:should|must|will|to be)\s+(?:be\s+)?(?:{_DO}|chosen|selected|picked|adopted|approved|"
    rf"bought|funded|signed|win|proceed|go ahead)\b|\brecommend(?:ed|s|ation)?\b|\bprefer(?:red|able|s)?\b|\bfavou?rite\b"
    rf"|\bthe (?:right|\w+) (?:\w+ )?to (?:choose|select|pick|adopt|approve|buy|back|fund|sign|build)\b"
    rf"|\bthe right (?:one|choice|option|answer|route|partner|system|site|model|way|vendor|supplier)\b"
    r"|نوصي|يوصى|توصي|الموصى|\bاختر\b|(?:ينبغي|يجب)\s+اختيار|الخيار الأمثل|الأنسب")
# a place in the order, which the scores can confirm: "scores highest", "leads"
_RANK = r"(?:highest|best|first|top|strongest)"
_LEADS = re.compile(
    rf"(?i)\bbest\b|\bstrongest\b|\bsafest\b|\bthe better\b|\bbetter than\b|\b(?:scor|rank|rat|perform|com|plac|finish)\w*\b[^,;:]{{0,24}}?\b{_RANK}\b"
    r"|\bhighest(?:[ -]\w+)? (?:score|rating|total|mark|rank)\w*\b|\bhighest[- ](?:scoring|ranked|rated)\b|\btops\b|\bout on top\b|\btop (?:choice|pick|option|score)\b"
    r"|\b(?:scor|rank|rat)\w*\s+higher\b|\bleads?\b(?! times?\b| to\b)|\bwins?\b(?! rates?\b)|\bwinner\b|\bbeats?\b|\boutscor(?:es?|ed)\b(?! by)"
    r"|\boutperform(?:s|ed)?\b(?! by)|\bahead\b(?! of (?:schedule|plan|time|budget))|\b(?:least|lowest) risk\b|\bmost (?:attractive|promising|suitable|balanced)\b"
    r"|أفضل|أقوى|[يت]تصدر|[يت]تفوق|[يت]فوز|الفائز|أعلى (?:نتيجة|درجة|تقييم|الدرجات)|الأعلى (?:نتيجة|درجة|تقييم)")
# what is said against an option, or only as a condition: the title does not pick it
_AGAINST = re.compile(
    r"(?i)\bweak\w*|\bworst\b|\bworse\b|\bfail\w*|\blos(?:es|e|ing|t)\b|\breject\w*|\bavoid\w*|\bdrop\w*|\bbeaten\b|\btrail\w*|\blag\w*|\bbehind\b"
    r"|\brisk(?:y|iest)\b|\bcannot\b|\bcan't\b|\bnever\b|\bwithout\b|\brul(?:e|ed|es|ing) out\b|\bmissing\b|\bexclud\w*|\bremov\w*|\bstop\w*|\bquit\b|\babandon\w*"
    r"|\bcancel\w*|\belimin\w*|\bdisqualif\w*|\b(?:slow|cost|hard|poor|late)\w*est\b|\bcostli\w*|\bcostly\b|\bexpensive\b|\blowest\b(?! risk)|\bleast\b(?! risk)|\btoo\b"
    r"|\bwrong\b|\b(?:is|are|recommend\w*|advis\w*|decid\w*|vot\w*|argu\w*|warn\w*|speaks?|case)(?: \w+ly)? against\b"
    r"|\bas (?:an? |the |our )?(?:back-?up|fallback|reserve|second source|stopgap|last resort)\b|\bwin(?:s|ning)? back\b|\b(?:regain|rebuild)\w*"
    r"|\bno(?:body|t|r)?\b|\bno one\b|\bno longer\b|\bnone\b|\bneither\b|\bdo(?:es)?n't\b|\bonly (?:on|in|for|at|when|if|after|once|with|by|until|as)\b|\bif\b|\bunless\b|\bwould\b|\bshort of\b|\b(?:rank|scor|com|plac|finish)\w* last\b"
    r"|أضعف|ضعيف|أسوأ|تجنب|[يت]فشل|رفض|الأبطأ|الأغلى|تكلفة|استبعاد|إيقاف|(?<!\w)(?:ب?عدم|ضد|(?:إلا|فقط) بعد|بعد [^,،]* فقط|بشرط|شريطة|لا|لن|لم|ليس|ليست|غير)(?!\w)")

# what is done to an option that goes: said before its name ("replacing Vendor C", "end the contract with Vendor C") ...
_GOES = re.compile(
    r"(?i)\b(?:replac\w*|end(?:s|ed|ing)?|terminat\w*|clos(?:e|es|ed|ing|ure)|clos\w* down|exit\w*|leav(?:e|es|ing)|retir(?:e|es|ed|ing|ement)"
    r"|phas\w+ out|sunset\w*|sell(?:s|ing)?|sale of|divest\w*|wind\w* (?:down|up)|shut\w*|scrap\w*|dismiss\w*|declin\w*|refus\w*|postpon\w*|delay\w*"
    r"|suspend\w*|paus\w*|block\w*|oppos\w*|withdraw\w*|discontinu\w*|caution|cut\w* ties|tak\w* \w+ from|part\w* (?:ways|company)|walk\w* away|step\w* away"
    r"|(?:mov|back|switch|shift|migrat|turn|get|com|go)\w* (?:away|off|out|from)|away from|alternatives? to)\b"
    r"|(?:استبدال|[نيت]ستبدل|إنهاء|[نيت]نهي|إغلاق|[نيت]غلق|(?<!\w)(?:ب|ل)?بيع|الخروج من|التخلي عن|الاستغناء عن|وقف|تأجيل|تعليق|فسخ|إلغاء|بديل|الانسحاب من|الابتعاد عن|تحسين)")
# ... or after it ("Vendor C should be replaced", "Aswan is approved for closure", "Vendor C must improve")
_GONE = r"(?:replaced|ended|terminated|closed|exited|retired|phased out|sold|divested|wound (?:down|up)|shut|scrapped|dismissed|declined|refused|postponed|delayed|suspended|paused|blocked|withdrawn|discontinued)"
_LEFT = re.compile(
    rf"(?i)\b(?:be|being|been|is|are|gets?)\s+(?:\w+\s+)?{_GONE}\b|\bfor (?:\w+ )?(?:closure|closing|sale|disposal|replacement|termination|retirement|exit)\b"
    r"|\b(?:should|must|to|will|has to|needs to) (?:exit|leave|withdraw|close(?! the)|go(?! ahead| live| first| to| with| for| forward)|end(?! the))\b"
    r"|^\W*go\b(?! ahead| live|-)|^\W*(?:['’]s? )?(?:closes?|ends?|exits?|leaves?|closure|exit|contract (?:should |must |will |to )?(?:ends?|be ended|expires?))\b"
    r"|\b(?:must|needs? to|ha(?:s|ve) to) (?:\w+ly |first |still )?(?:improve|fix|prove|earn|catch up|repair)\b|\bimprov\w* (?:its|their)\b[^,]*\b(?:first|before)\b"
    r"|\bneeds? (?:a |an )?(?:replacement|successor)\b|(?:للإغلاق|للبيع|للاستبدال)|^\s*ب(?:تحسين|رفع|معالجة|إصلاح)")
_STILL = re.compile(r"(?i)\s*(?:it |still |also )*(?:must|should|needs?|has|is|will)\b")
_PACT = re.compile(r"(?i)\b(?:contract|deal|agreement|work|partnership|relationship|ties|talks|business|company|ways)\s+with\b|\b(?:التعاقد|العقد|الاتفاق|العمل|الشراكة|العلاقة)\s+مع\b")
_BY = re.compile(r"(?i)[,،]|\b(?:with|by|using|through|via|for)\b|\b(?:عبر|باستخدام|من خلال|مع)\b")   # "end the delays with Vendor A"

# the words that may stand between "we recommend" and the option when the option is what is recommended
_TAKE = (r"(?:choos|select|pick|adopt|approv|buy|back|fund|sign|award|opt|go|prefer|mov|switch|migrat|shift|build|open|launch|start|stay|keep|invest"
         r"|leas|partner|work|continu|proceed|purchas)(?:e|ing|ting|ning)?")
_FILL = re.compile(
    rf"(?i)(?:{_TAKE}|the|an?|our|to|that|this|we|with|for|of|in|on|is|are|be|as|ahead|now|should|contract|deal|offer|bid|bidder|proposal|tender|order|award"
    r"|purchase|budget|option|choice|vendor|supplier|partner|system|site|route|model|plan|candidate|location|one|answer|[$€£]?[\d.,]+[a-z%]{0,2}|million|billion"
    r"|باختيار|اختيار|باعتماد|اعتماد|بالتعاقد|التعاقد|مع|بشراء|شراء|بالموافقة|الموافقة|على|بترسية|ترسية|العقد|العطاء|بتبني|تبني|بالانتقال|الانتقال|إلى|بالمضي|المضي|في"
    r"|بتنفيذ|تنفيذ|هو|هي|الخيار|خيار|به)")
_ON = re.compile(r"(?i)\s*(?:$|[^\w\s'’]|(?:for|to|over|and|as|in|by|at|on|with|because|from|than|before|now|this|next|today|which|who|since|so|it|when|[\u0621-\u064a]+)\b)")
_CHOSEN = re.compile(
    rf"(?i)\W*(?:(?:is|are|remains?)\s+(?:(?:now|still|clearly|therefore|the|our|a)\s+)*(?:recommended|preferred|favou?rite|chosen|selected|right|"
    rf"(?:one|system|option|site|partner|vendor|supplier|route|model|plan|bid|offer|choice)\s+to\s+{_DO})\b(?!\s+by\b)"
    r"|(?:should|must|will|to)\s+(?:be\s+(?:chosen|selected|picked|adopted|approved|bought|funded|signed|preferred)|proceed|go ahead)\b(?!\s+(?:by|off)\b)"
    r"|(?:هو|هي)\s+(?:الخيار\s+)?(?:الأمثل|الأنسب|الموصى))")

KEYED = r"(?:option|choice|site|plan|scenario|alternative|route|model|الخيار|خيار|البديل)"
_L = r"[A-Za-z\u0621-\u064a]"                              # one letter that numbers an option: "Vendor B", "المورد ب"
_KEY = re.compile(rf"(?i)^\s*(?:{KEYED}\s+)?({_L}|\d{{1,2}})(?:\s*[.:)\-–]\s|\s*$)")
_U = r"[A-Z\u0621-\u064a]"
_COMMON = frozenset("the a an of to in on for by with and or as at is are option options our your its plus und".split())


def _tokens(text: str) -> list[str]:
    out = []
    for t in re.findall(r"[^\W_]+", P._plain(text).lower()):
        t = re.sub(r"^(?:وال|بال|لل|ال)(?=..)", "", t)
        if t not in _COMMON:
            out.append(t)
    return out


def _same_word(a: str, b: str) -> bool:
    if a == b:
        return True
    a, b = sorted((a, b), key=len)
    return len(a) >= 4 and (b.startswith(a) or b.startswith(a[:-1]) and len(b) - len(a) <= 3)


class _Names:
    """The rows' labels, ready to be looked for in a piece of a title."""

    def __init__(self, labels):
        self.plain = plain = [P._plain(lb).strip() for lb in labels]
        self.keys, self.word = [m.group(1).upper() if (m := _KEY.match(p)) else "" for p in plain], KEYED
        same = [re.match(rf"([^\W\d_]+)\s+({_L}|\d{{1,2}})\b(?!\s*%)", p) for p in plain]
        if all(same) and len({m.group(1).lower() for m in same}) == 1:            # "Vendor A", "Vendor B"
            self.keys, self.word = [m.group(2).upper() for m in same], f"(?:{KEYED}|{re.sub('^ال', '(?:ال|لل)', re.escape(same[0].group(1)))})"
        toks = [[t for t in _tokens(lb) if len(t) > 1] for lb in labels]
        self.toks = [[t for t in ts if not re.fullmatch(KEYED, t)] or ts for ts in toks]     # "the hybrid model" is not "Functional model"
        self.own = [[t for t in ts if not any(_same_word(t, u) for k, us in enumerate(self.toks) if k != j for u in us)]
                    for j, ts in enumerate(self.toks)]                                       # words that several rows share name nobody

    def found(self, text) -> set[int]:
        """The rows a piece of text names; -1 stands for a letter or number that no single row has."""
        if any(self.keys):
            named = {k.upper() for m in self._keyed(text)
                     for k in [m.group(1), *re.findall(rf"\b(?:{_U}|\d{{1,2}})\b", m.group(2))]}
            if named:
                return {self.keys.index(k) if self.keys.count(k) == 1 else -1 for k in named}
        said, out = _tokens(text), set()
        for j, own in enumerate(self.own):
            got = [t for t in own if any(_same_word(t, w) for w in said)]
            if any(not t.isdigit() for t in got) and len(got) >= len(own) / 2:
                out.add(j)
        return out

    def _keyed(self, text):
        """"Vendor B", "Options A and C", "بالمورد ب" in a piece of text."""
        return re.finditer(rf"(?i:\b(?:[وف]?[بك])?{self.word}s?)\s+({_U}|\d{{1,2}})\b((?:\s*(?:,|and|or|&|و|أو)\s*(?:{_U}|\d{{1,2}})\b)*)", text)

    def around(self, text, j) -> tuple[str, str] | None:
        """What a piece of text says before and after the name of row j, or None when the name is not in it."""
        if any(self.keys):
            for m in self._keyed(text):
                if m.group(1).upper() == self.keys[j]:
                    return text[:m.start()], text[m.end():]
        words = [(m.start(), m.end(), _tokens(m.group())) for m in re.finditer(r"[^\W_]+", text)]
        is_in = lambda k, ts: bool(words[k][2]) and any(_same_word(words[k][2][0], t) for t in ts)       # noqa: E731
        at = [k for k in range(len(words)) if is_in(k, self.own[j])]
        if not at:
            return None
        a, b = at[0], at[-1]
        while a and is_in(a - 1, self.toks[j]):
            a -= 1
        while b + 1 < len(words) and is_in(b + 1, self.toks[j]):
            b += 1
        return text[:words[a][0]], text[words[b][1]:]

    def just(self, text, j) -> bool:
        """The piece is the option's name and hardly a word more ("Best route for Cairo: lease in Sokhna")."""
        return len(_tokens(text)) <= len(self.toks[j]) + 2

    def of(self, text, j) -> bool:
        """The words belong to the option's own name."""
        ts = _tokens(text)
        return bool(ts) and all(any(_same_word(t, u) for u in self.toks[j]) for t in ts)


def _says(rx, text, names, j) -> bool:
    """Whether a piece of the title says it of row j, outside the option's own name ("Best-of-breed stack" is no praise)."""
    whole = re.sub(re.escape(names.plain[j]), " ", text, flags=re.I) if len(names.plain[j]) > 2 else text
    return bool(rx.search(whole)) if whole != text else any(not names.of(m.group(), j) for m in rx.finditer(text))


def _spurned(text, names, j) -> bool:
    """Whether a piece of the title turns row j down: a word against it anywhere, or what is done to it is its end."""
    if _says(_AGAINST, text, names, j):
        return True
    if not (sides := names.around(text, j)):
        return False
    before, after = sides
    if any(not names.of(m.group(), j) for m in _LEFT.finditer(after)):
        return True
    for m in _GOES.finditer(before):
        gap = before[m.end():]
        if names.of(m.group(), j) or _CALLS.search(gap) or _LEADS.search(gap) or re.search(rf"(?i)\b{_TAKE}\b", _PACT.sub(" ", gap)):
            continue
        ours = m.group().startswith(("استبدال", "بديل")) and gap.strip() and re.match(r"\s*[وف]?ب", text[len(before):]) \
            or re.search(r"(?i)(?:from|away|off|out)$", m.group()) and re.search(r"(?i)\bto\b", gap)       # "moving from paper to Vendor A"
        if not ours and not _BY.search(_PACT.sub(" ", re.sub(r"(?i)^\s*for\b", " ", gap))):
            return True
    return False


def _chosen(call, name, names, j) -> bool:
    """Whether the call in one piece of the title is for the option itself: nothing between "we recommend" and its name but
    the words of taking it, or "is the right choice" straight after the name. name: the piece that holds the name."""
    before, after = names.around(name, j) or ("", "")
    if _CHOSEN.match(after):
        return True
    if not _ON.match(after):
        return False
    filled = lambda t: all(_FILL.fullmatch(w) for w in re.findall(r"[^\s,،]+", t))                        # noqa: E731
    if call != name:                                     # "Recommendation: Vendor B", "Vendor B: the right choice"
        return filled(before) and any(filled(call[:m.start()]) and filled(call[m.end():]) for m in _CALLS.finditer(call))
    for m in _CALLS.finditer(before):
        gap = before[m.end():]
        if re.search(r"[نيت]وصي$|يوصى$", m.group()) and not (gap.strip() or re.match(r"\s*ب", name[len(before):])):
            continue                                     # "نوصي المورد ج بتحسين ...": advice to the option, not for it
        if filled(gap):
            return True
    return False


def _stands(j: int, marks, weighted: bool) -> bool:
    """Whether the scores bear out a claim that row j leads: at the top when the writer weighted them, else not among the
    lower half (scores without weights are no order the writer stated)."""
    v = marks[j] if marks and j < len(marks) else None
    if v is None:
        return True
    have = [m for m in marks if m is not None]
    above = sum(m > v + 0.51 for m in have)
    return above == 0 if weighted else above < len(have) / 2


def named_row(title: str, labels: list[str], marks: list | None = None, weighted: bool = False) -> int | None:
    """The one row a title names as the pick ("Option B balances ... better than A or C" -> B), or None: when it names none,
    more than one, or says nothing for it. marks: how well each row scores, higher is better, None when not known."""
    title = P._plain(str(title or "")).strip()
    if len(labels) < 2 or not title or re.search(r"[?؟]\s*$", title):
        return None
    names = _Names(labels)
    bits = _SPLIT.split(title)
    segs, links = bits[0::2], [""] + [b.strip().lower() for b in bits[1::2]]
    called = set()                                       # (row, "pick" the writer's own, "call" one the scores must bear out, "lead" a place)
    against = set()
    for k, seg in enumerate(segs):
        cut = _CUT.search(seg)
        head, said = (seg[:cut.start()], seg[:cut.end()]) if cut else (seg, seg)
        hits, name = names.found(head), head
        if not hits and k and not seg.strip():
            continue
        if not hits:                                     # "Vendor B: the best fit", "The best fit: Vendor B"
            near = [q for q in (k - 1, k + 1) if 0 <= q < len(segs) and links[max(k, q)] in (":", "-", "–", "—")]
            got = {j: segs[q] for q in near for j in names.found(segs[q]) if j >= 0 and names.just(segs[q], j)
                   and not _spurned(segs[q], names, j)}
            hits, name = set(got), next(iter(got.values()), head)
        if len(hits) != 1 or -1 in hits:
            if len(hits) > 1 and _LEADS.search(said):
                return None
            if not hits and links[k] and re.fullmatch(_TURN, links[k], re.I) and (_AGAINST.search(seg) or _STILL.match(seg) and _LEFT.search(seg)):
                return None                              # "Vendor A wins on price but fails on security"
            continue
        j = next(iter(hits))
        rest = names.around(seg, j) if cut else None
        if _spurned(head, names, j) or rest and re.match(r"(?i)\s+not (?:be|to)\b", rest[1]):
            against.add(j)
        elif _says(_CALLS, said, names, j):
            called.add((j, "pick" if _chosen(head if name is head else said, name, names, j) else "call"))
        elif _says(_LEADS, said, names, j):
            called.add((j, "lead"))
    rows = {j for j, _c in called}
    if len(rows) != 1 or rows & against:
        return None
    j = next(iter(rows))
    if (j, "pick") in called:
        return j
    if (j, "lead") not in called:                        # a call about the option that may not be for it: only the top row
        weighted = True
        if not marks or j >= len(marks) or marks[j] is None:
            return None
    return j if _stands(j, marks, weighted) else None


def picked(part: dict, rows: list[dict], s, marks=None, weighted=False) -> int | None:
    """The row to mark: the one the writer marks (on the row, or by index or label on the part), else the one the title
    picks. A highest total is never marked on its own: which option wins is the writer's call."""
    for key in ("winner", "recommended", "highlight"):
        on = [j for j, r in enumerate(rows) if r.get(key) and str(r[key]).lower() not in ("false", "no", "0")]
        if len(on) == 1:
            return on[0]
        v = part.get(key)
        v = v[0] if isinstance(v, list) and len(v) == 1 else v
        if isinstance(v, int) and not isinstance(v, bool) and 0 <= v < len(rows):
            return v
        if isinstance(v, str) and v.strip():
            low = P._plain(v).strip().lower()
            on = [j for j, r in enumerate(rows) if P._plain(P._txt(r.get("label"))).strip().lower() == low]
            if on:
                return on[0]
    return named_row((s or {}).get("title"), [P._txt(r.get("label")) for r in rows], marks, weighted)
