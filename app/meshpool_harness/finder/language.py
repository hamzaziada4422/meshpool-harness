"""Words for search by meaning, in English and Arabic: how a word is folded and stemmed, and which meanings
(concepts.txt) a run of words has. Everything here works on this computer from one text file; no model, no network."""
from __future__ import annotations

import functools
import re
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
_WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)?")
_AR = re.compile(r"[\u0600-\u06ff]")
_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي", "ـ": None,
                       "ک": "ك", "ی": "ي", "گ": "ج", "پ": "ب", "ڤ": "ف", "’": "'"})

STOP = set("""a an the and or but nor of to in on at by for from with without into onto over under out about as than then so if
is are was were be been being am do does did done has have had having will would shall should can could may might must
i me my mine we us our ours you your yours he him his she her it its they them their this that these those there here
who whom whose which what when where why how much many more most some any all both each every no not only own same too very
just also again further once let s t don isn didn doesn won re ve ll d m please get gets got getting give gives gave make
makes made want wants need needs tell say says said show find search look looking us via per
""".split())
# the small words of standard, Egyptian and Gulf Arabic, already folded
STOP |= set("""في من الي على علي عن مع هذا هذه ذلك تلك هو هي هم انا انت نحن كان كانت يكون تكون التي الذي الذين اللي ما ماذا
متي امتي اين وين فين كيف ازاي شلون كم هل لا لم لن قد لقد ثم او و ان انه انها اذا كل بعض غير بين عند عندي عندنا لي له لها
لنا لك ايه ايش شو كام ده دي دا احنا هنا هناك كده بس عايز عاوز اريد ابغي محتاج يتم تم حتي بعد قبل خلال منذ لكن بل كما يا
هات وريني دور ابحث بتاع بتاعت حق مش مو ليس ليست
""".split())

_SPELL = {"color": "colour", "center": "centre", "program": "programme", "license": "licence", "travell": "travel",
          "labor": "labour", "favorite": "favourite", "canceled": "cancelled", "catalog": "catalogue"}
_IRREG = {"paid": "pay", "sold": "sell", "bought": "buy", "sent": "send", "ran": "run", "left": "leave", "leaves": "leave",
          "leaving": "leave", "chose": "choose", "chosen": "choose", "broke": "break", "broken": "broken", "lost": "lose", "met": "meet",
          "wrote": "write", "written": "write", "spent": "spend", "went": "go", "gone": "go", "built": "build",
          "taught": "teach", "held": "hold", "kept": "keep", "children": "child", "people": "person", "women": "woman",
          "men": "man", "feet": "foot", "teeth": "tooth", "mice": "mouse", "grew": "grow", "rose": "rise", "fell": "fall",
          "drove": "drive", "flew": "fly", "ate": "eat", "slept": "sleep", "news": "news", "plane": "plane", "planes": "plane", "won": "win", "began": "begin", "hurts": "hurt"}


def fold(text: str) -> str:
    """Lowercase, no accents or vowel marks, one form of alef, plain digits."""
    t = str(text or "")
    if t.isascii():
        return t.lower()
    t = unicodedata.normalize("NFKD", t.translate(_FOLD))
    t = "".join(c for c in t if not unicodedata.combining(c)).translate(_FOLD)
    if not t.isascii():
        t = "".join(str(unicodedata.digit(c)) if c.isdigit() and not c.isascii() else c for c in t)
    return t.lower()


@functools.lru_cache(maxsize=60000)
def stem_en(w: str) -> str:
    if w.endswith("'s"):
        w = w[:-2]
    w = w.replace("'", "")
    if w in _IRREG:
        return _IRREG[w]
    if len(w) < 4 or not w.isalpha():
        return w
    w = _SPELL.get(w, w)
    if w.endswith("ies") and len(w) > 4:
        w = w[:-3] + "y"
    elif w.endswith(("sses", "shes", "ches", "xes", "zes")):
        w = w[:-2]
    elif w.endswith("s") and not w.endswith(("ss", "us", "is")):
        w = w[:-1]
    for end in ("ing", "ed"):
        if w.endswith(end) and len(w) - len(end) >= 3 and re.search("[aeiouy]", w[:-len(end)]):
            w = w[:-len(end)]
            if len(w) > 3 and w[-1] == w[-2] and w[-1] not in "aeiousz":
                w = w[:-1]                                    # stopped -> stop, cancelled -> cancel
            break
    if w.endswith("ly") and len(w) > 5:
        w = w[:-2]
    if len(w) > 3 and w[-1] == w[-2] == "l":                  # instal, install
        w = w[:-1]
    w = re.sub("is(e|ation|er)?$", r"iz\1", w) if len(w) > 6 and re.search("is(e|ation)$", w) else w
    if w.endswith("ation") and len(w) > 7:
        w = w[:-6] if w[-6] == w[-7] else w[:-5]
    if w.endswith("e") and len(w) > 3:
        w = w[:-1]
    return w[:-1] + "i" if w.endswith("y") and len(w) > 3 and w[-2] not in "aeiou" else w


_AR_PRE = ("وبال", "وال", "فال", "بال", "كال", "لل", "ال")
_AR_SUF = ("هما", "تين", "اته", "ها", "هم", "كم", "نا", "ات", "ون", "ين", "يه", "ه", "ي")


def _ar_light(w: str) -> str:
    for p in _AR_PRE:
        if w.startswith(p) and len(w) - len(p) >= 2:
            w = w[len(p):]
            break
    for s in _AR_SUF:
        if w.endswith(s) and len(w) - len(s) >= 3:
            return w[:-len(s)]
    return w


@functools.lru_cache(maxsize=60000)
def forms(w: str) -> tuple:
    """The stems a folded word may have, the best one first. Arabic glues small words and verb signs to the front, so a
    word can have a few ("للموظف", "يعمل", "بينقط"); English has one."""
    if not _AR.search(w):
        return (stem_en(w),)
    out = [_ar_light(w)]
    for p in ("و", "ف", "ل", "ب", "ك", "س"):                       # and, so, for, with, as, will
        if w.startswith(p) and len(w) > 4:
            out.append(_ar_light(w[1:]))
            if w[1] in "يتن" and len(w) > 4:                        # بينقط, ستصرف, وتصرف
                out.append(_ar_light(w[2:]))
            break
    if w[0] in "يتن" and len(w) > 3:
        out.append(_ar_light(w[1:]))
    if out[0].endswith("ان") and len(out[0]) > 5:
        out.append(out[0][:-2])
    return tuple(dict.fromkeys(out))


def words(text: str) -> list[str]:
    return _WORD.findall(fold(text))


def _spans(text: str) -> list[tuple[str, int, int]]:
    """(folded word, start, end) with the places in `text` itself."""
    return [(fold(m.group()), m.start(), m.end()) for m in re.finditer(r"[^\W_](?:[^\W_]|[\u064b-\u065f\u0670\u0640]|['’](?=[^\W_]))*", text)]


# ---------- meanings ---------------------------------------------------------------------------------------------------
class Lexicon:
    """concepts.txt, read once: runs of stems -> meanings, and which meanings are near each other."""

    def __init__(self, path: Path = HERE / "concepts.txt"):
        self.names: list[str] = []
        self.near: dict[str, set] = {}
        self.first: dict[str, list] = {}                          # first stem of a term -> [(rest of the stems, meaning)]
        self.stems: set[str] = set()
        self.inside: dict[str, set] = {}                          # a country -> its cities
        rel = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip() or line.startswith("#"):
                continue
            name, _, rest = line.partition(" = ")
            parts = [p.strip() for p in rest.split("|")] + ["", "", ""]
            name = name.strip()
            self._add(name, (parts[0] + "," + parts[1]).split(","))
            rel.append((name, parts[2].split()))
            for n, city in enumerate(c for c in parts[3].split(",") if c.strip()):
                self._add(f"{name}.{n}", city.split("/"))
                self.inside.setdefault(name, set()).add(f"{name}.{n}")
        self.code = {n: f"zz{i}" for i, n in enumerate(self.names)}
        for a, bs in rel:
            for b in bs:
                if b in self.code:
                    self.near.setdefault(a, set()).add(b)
                    self.near.setdefault(b, set()).add(a)
        for v in self.first.values():
            v.sort(key=lambda t: -len(t[0]))

    def _add(self, name: str, terms: list[str]) -> None:
        self.names.append(name)
        for term in terms:
            seq = [w if w == "*" else forms(w)[0] for w in re.findall(r"\*|[^\W_]+(?:'[^\W_]+)?", fold(term))]
            if seq:
                self.first.setdefault(seq[0], []).append((tuple(seq[1:]), name))
                self.stems.update(s for s in seq if s != "*" and len(s) > 3)

    def read(self, fs: list[tuple]) -> list[tuple[int, int, str]]:
        """(first word, one past the last, meaning) for every term in a run of words (each given as its forms). A word
        inside a longer term is not read alone: "air conditioner" is not air, "plane ticket" is still a ticket when
        the list says so."""
        out, n = [], len(fs)
        covered = 0
        for i in range(n):
            best = 0
            for f in fs[i]:
                for rest, name in self.first.get(f, ()):
                    k = len(rest) + 1
                    if i + k > n or (k == 1 and i < covered):
                        continue
                    if all(r == "*" or r in fs[i + 1 + j] for j, r in enumerate(rest)):
                        out.append((i, i + k, name))
                        best = max(best, k)
            if best > 1:
                covered = max(covered, i + best)
        return list(dict.fromkeys(out))


@functools.lru_cache(maxsize=1)
def lexicon() -> Lexicon:
    return Lexicon()


def index_terms(text: str) -> str:
    """The terms a passage is stored under: its stems and the codes of its meanings, once each."""
    lex = lexicon()
    ws = words(text)
    fs = [forms(w) for w in ws]
    out = dict.fromkeys(f for w, ff in zip(ws, fs) if w not in STOP for f in ff if f)
    out.update(dict.fromkeys(lex.code[c] for _, _, c in lex.read(fs)))
    return " ".join(out)


def near_spelling(w: str, pool) -> str | None:
    """The word of `pool` that `w` is a slip of: one letter wrong, missing, extra or swapped (two in a long word)."""
    n = len(w)
    if n < 5 or not w.isalpha():
        return None
    most = 2 if n >= 8 else 1
    best = None
    for c in pool:
        if abs(len(c) - n) <= most and c[:1] == w[:1] and c.isalpha():
            d = _distance(w, c, most)
            if d <= most and (best is None or d < best[0]):
                best = (d, c)
    return best[1] if best else None


def _distance(a: str, b: str, most: int) -> int:
    prev2, prev = None, list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            v = min(prev[j] + 1, cur[-1] + 1, prev[j - 1] + (x != y))
            if prev2 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                v = min(v, prev2[j - 2] + 1)
            cur.append(v)
        if min(cur) > most:
            return most + 1
        prev2, prev = prev, cur
    return prev[-1]
