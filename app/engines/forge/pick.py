"""Which option a slide's title picks as the winner. A title names options for many reasons ("Building in house is the
slowest route"), so a row is marked from it only when the title says so in a word of preference, about that one option,
with nothing against it, and the scores on the slide do not say otherwise."""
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
    r"|\bno(?:body|t|r)?\b|\bno one\b|\bno longer\b|\bnone\b|\bneither\b|\bdo(?:es)?n't\b|\bonly (?:on|in|for|at|when|if)\b|\bif\b|\bunless\b|\bwould\b|\bshort of\b|\b(?:rank|scor|com|plac|finish)\w* last\b"
    r"|أضعف|ضعيف|أسوأ|تجنب|[يت]فشل|رفض|الأبطأ|الأغلى|تكلفة|استبعاد|إيقاف|(?<!\w)(?:لا|لن|لم|ليس|ليست|غير)(?!\w)")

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
            self.keys, self.word = [m.group(2).upper() for m in same], f"(?:{KEYED}|{re.escape(same[0].group(1))})"
        toks = [[t for t in _tokens(lb) if len(t) > 1] for lb in labels]
        self.toks = [[t for t in ts if not re.fullmatch(KEYED, t)] or ts for ts in toks]     # "the hybrid model" is not "Functional model"
        self.own = [[t for t in ts if not any(_same_word(t, u) for k, us in enumerate(self.toks) if k != j for u in us)]
                    for j, ts in enumerate(self.toks)]                                       # words that several rows share name nobody

    def found(self, text) -> set[int]:
        """The rows a piece of text names; -1 stands for a letter or number that no single row has."""
        if any(self.keys):
            named = {k.upper() for m in re.finditer(rf"(?i:\b{self.word}s?)\s+({_U}|\d{{1,2}})\b((?:\s*(?:,|and|or|&|و|أو)\s*(?:{_U}|\d{{1,2}})\b)*)", text)
                     for k in [m.group(1), *re.findall(rf"\b(?:{_U}|\d{{1,2}})\b", m.group(2))]}
            if named:
                return {self.keys.index(k) if self.keys.count(k) == 1 else -1 for k in named}
        said, out = _tokens(text), set()
        for j, own in enumerate(self.own):
            got = [t for t in own if any(_same_word(t, w) for w in said)]
            if any(not t.isdigit() for t in got) and len(got) >= len(own) / 2:
                out.add(j)
        return out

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
    called = set()                                       # (row, is it the writer's call or a place in the order)
    against = set()
    for k, seg in enumerate(segs):
        cut = _CUT.search(seg)
        head, said = (seg[:cut.start()], seg[:cut.end()]) if cut else (seg, seg)
        hits = names.found(head)
        if not hits and k and not seg.strip():
            continue
        if not hits:                                     # "Vendor B: the best fit", "The best fit: Vendor B"
            near = [q for q in (k - 1, k + 1) if 0 <= q < len(segs) and links[max(k, q)] in (":", "-", "–", "—")]
            hits = {j for q in near for j in names.found(segs[q]) if j >= 0 and names.just(segs[q], j)
                    and not _says(_AGAINST, segs[q], names, j)}
        if len(hits) != 1 or -1 in hits:
            if len(hits) > 1 and _LEADS.search(said):
                return None
            if not hits and links[k] and re.fullmatch(_TURN, links[k], re.I) and _AGAINST.search(seg):
                return None                              # "Vendor A wins on price but fails on security"
            continue
        j = next(iter(hits))
        if _says(_AGAINST, seg[:cut.start()] if cut else seg, names, j):
            against.add(j)
        elif _says(_CALLS, said, names, j):
            called.add((j, True))
        elif _says(_LEADS, said, names, j):
            called.add((j, False))
    rows = {j for j, _c in called}
    if len(rows) != 1 or rows & against:
        return None
    j = next(iter(rows))
    return j if (j, True) in called or _stands(j, marks, weighted) else None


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
