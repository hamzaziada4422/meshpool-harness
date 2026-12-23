"""The things a request asks for, as a list that is ticked off (G9 of the swarm brief). "Write a letter to the bank, a
budget and a checklist" is three things; a weak model makes two and says "Done". The list is read from the request with
the grammar of a list (numbers, commas, "and", "و"), never with a list of subjects; what the chat really made ticks it.

- The person sees it in the Progress tab, with a tick for each thing that is there.
- The model is told once when something is missing and the reply gives no reason (agent/intent.py).
- It is kept with the chat, so "go on" after a restart, or in the next message, knows what is still open.

A list that cannot be read with confidence is no list: one thing asked for needs none."""
from __future__ import annotations

import os
import re

SEP = "\u200b"
MAX_ITEMS, KEEP_FOR = 12, 3          # KEEP_FOR: messages after it that a list with open items stays on the model's mind

_FENCE = re.compile(r"```.*?(?:```|$)", re.S)
_DIGITS = "0-9\u0660-\u0669\u06f0-\u06f9"
_ITEM = re.compile(rf"^[ \t]*(?:\(?[{_DIGITS}]{{1,2}}[.)\-:\u060c]|[-*\u2022])[ \t]+(\S.*?)[ \t]*$", re.M)
_FILE = re.compile(r"[^\s\"'`<>|:*?,;()\[\]]+\.[A-Za-z][A-Za-z0-9]{1,4}(?![\w.])")
_ASKS = re.compile(r"[?\uff1f\u061f]\s*$")
_WH = re.compile(r"^\s*(?:what|whats|which|who|whose|why|how|hows|when|where|is|are|was|were|does|did|has|am|"
                 r"(?:do|have)(?=\s+(?:i|you|we|they|the|these|those)\b))\b"
                 r"|^\s*(?:\u0645\u0627\u0630\u0627|\u0645\u062a\u0649|\u0647\u0644|\u0643\u064a\u0641|\u0644\u0645\u0627\u0630\u0627|\u0623\u064a\u0646|\u0643\u0645|\u0643\u0627\u0645|\u0645\u064a\u0646|\u0641\u064a\u0646|\u0644\u064a\u0647|\u0627\u064a\u0647|\u0625\u064a\u0647)\s", re.I)
# a sentence that tells something ("I went to the shop, the bank and ...") asks for nothing; "I need", "I want" do
_TELLS = re.compile(r"^\s*(?:(?:i|we)\s+(?!need\b|want\b|would\b|also\b|just\b|have to\b|wanna\b|gotta\b|must\b)|(?:i'm|i've|we're|we've|he|she|it|"
                    r"they|there|this|that|these|those|thanks|thank)\b)", re.I)
_POLITE = re.compile(r"^\s*(?:(?:please|pls|plz|hi|hello|hey|ok|okay|so|now|and|also|then|next|finally|plus|first|"
                     r"(?:can|could|would|will) (?:you|u)|(?:i|we) (?:also |just )?(?:need|want|would like)(?: you)?(?: to)?|\u0645\u0646 \u0641\u0636\u0644\u0643|"
                     r"\u0644\u0648 \u0633\u0645\u062d\u062a|\u0645\u062d\u062a\u0627\u062c|\u0639\u0627\u064a\u0632|\u0639\u0627\u0648\u0632|\u0623\u0631\u064a\u062f|\u0627\u0631\u064a\u062f|\u0643\u0645\u0627\u0646|\u062b\u0645)\b[,:]?\s*)+", re.I)
_DET = r"(?:an?|the|my|our|your|his|her|their|another|two|three|some)"
_STARTS_NEW = re.compile(rf"^(?:{_DET})\s", re.I)
# words that go on with what came before: "..., as text files", "..., for the move", "..., keep it short"
_WHOLE = re.compile(rf"\b(?:{_DET}|both)\b", re.I)
_GOES_ON = re.compile(r"^(?:\d[\d.,]*|one|as|in|into|on|at|for|from|with|without|to|by|per|of|or|but|not|no|each|all|both of|which|that|who|"
                      r"where|when|while|if|because|since|so|using|based|including|like|such|e\.?g|i\.?e|etc|about|under|over|"
                      r"keep|leave|only|don't|dont|do not|never|make sure|it|them|please|pls|thanks|thank you|"
                      r"\u0641\u064a|\u0645\u0646|\u0639\u0644\u0649|\u0625\u0644\u0649|\u0627\u0644\u0649|\u0639\u0646|\u0645\u0639|\u0628\u062f\u0648\u0646|\u0643\u0645\u0644\u0641\u0627\u062a|\u0643\u0645\u0644\u0641|\u0628\u0633|\u0644\u0643\u0646|\u0623\u0648|\u0627\u0648|\u0644\u0627|\u0627\u0644\u0644\u064a|\u0627\u0644\u062a\u064a|\u0627\u0644\u0630\u064a)(?:\s|$)", re.I)
_AFTER_COLON_NOT = re.compile(r"\b(?:this|these|that|following|below|error|text|note|says?|said|subject)\s*$", re.I)
# "I need three files: ...", "make: ...": the words before the colon say that several things come, or say nothing else
_SEVERAL = re.compile(r"\b(?:files|documents|docs|things|items|pieces|jobs|tasks|two|three|four|five|six|[2-9])\b|[\u0662-\u0669]"
                      r"|\u0645\u0644\u0641\u0627\u062a|\u0645\u0633\u062a\u0646\u062f\u0627\u062a|\u062d\u0627\u062c\u0627\u062a|\u0623\u0634\u064a\u0627\u0621"
                      r"|^\s*(?:\S+\s+){0,3}(?:need|want|make|create|write|prepare|do|\u0645\u062d\u062a\u0627\u062c|\u0639\u0627\u064a\u0632|\u0627\u0643\u062a\u0628|\u062c\u0647\u0632|\u0623\u0631\u064a\u062f)(?: me| us)?\s*$", re.I)
_ALSO = re.compile(r"\s*(?:[;\u061b]|,?\s+(?:and then|and also|as well as|then|also|plus)\s|\s\+\s|\s\u062b\u0645\s|\s\u0648\u0643\u0645\u0627\u0646\s|\s\u0643\u0645\u0627\u0646\s|\s\u0648\u0623\u064a\u0636\u0627\s)\s*", re.I)
_SOFT = re.compile(r"\s*[,\u060c]\s*(?:and\s+|&\s*|\u0648(?=\s))?|\s+(?:and|&|\u0648)\s+|\s+(?=\u0648[\u0621-\u064a]{3})", re.I)
# Arabic writes "and" onto the next word; these words begin with the letter themselves, or carry an object ("and send it")
_WAW = re.compile(r"^\u0648(?:\u0648\u0631\u062f|\u0631\u062f|\u062f\u064a\S*|\u0631\u0634\u0629|\u0638\u0627\u0626\u0641|\u062c\u0628\u0629|\u0627\u062c\u0628|\u0627\u062c\u0647\u0629|\u0635\u0648\u0644|\u0643\u0627\u0644\u0629|\u062d\u062f\u0629|\u0632\u0627\u0631\u0629|\u062f\u0627\u0639|\u0633\u0627\u0626\u0644|\u0637\u0646\S*|\u0627\u062d\u062f\u0629?|\u0631\u0642\u0629?|\u0631\u0627\u0642|\u0635\u0641\u0629?|\u0635\u0641\u0627\u062a|\u0635\u0641|\u0638\u064a\u0641\u0629?|\u062b\u064a\u0642\u0629?|\u062b\u0627\u0626\u0642|\u0642\u062a|\u0632\u0646|\u0636\u0639|\u0644\u062f|\u0633\u0637|\u0627\u0644|\u0633\u064a\u0628|\u062e\u0644\u064a|\u0627\u062a\u0631\u0643|\u0627\u062d\u062a\u0641\u0638)(?:\s|$)"
                  r"|^\u0648\S*(?:\u0647\u0627|\u0647\u0645|\u0644\u064a|\u0644\u0646\u0627)(?:\s|$)|^\u0648\u0627\u0644")
_OWN_FILE = re.compile(r"^(.{3,}?)\s+with\s+(an?\s.{3,}?\s+(?:in|as)\s+(?:a|an|its|their)\s+(?:separate|own|second|different)\b.*)$", re.I | re.S)
_TIGHT = r"with|between|of|both|comparing|has|have"
_PREP_LIST = re.compile(rf"\b(?:{_TIGHT}|about|from)\s+(?:{_DET}\s)?(?:[\w'-]+\s?){{1,4}}$", re.I)
_PREP_TIGHT = re.compile(rf"\b(?:{_TIGHT})\s+(?:{_DET}\s)?(?:[\w'-]+\s?){{1,4}}$", re.I)


def split(text: str) -> list:
    """The two or more things a request asks for, in its own words and order; [] when it asks for one thing, asks a
    question, or cannot be read as a list with confidence."""
    t = _FENCE.sub(" ", str(text or "").split("\n\n" + SEP)[0].replace(SEP, ""))[:6000].strip()
    if not t or re.search(r"^(?:diff --git|@@ |From: |>)", t, re.M):
        return []
    rows = [m.group(1) for m in _ITEM.finditer(t)]
    if len(rows) >= 2:
        first = next(_ITEM.finditer(t))
        head, tail = t[:first.start()].strip(), t[list(_ITEM.finditer(t))[-1].end():].strip()
        # a list under words of its own, or with an instruction after it, can be the material and not the work
        if head and (len(head) > 200 or _ASKS.search(head)) or len(tail) > 160 or len(rows) > MAX_ITEMS \
                or any(len(r) > 300 for r in rows):
            return []
        return [_tidy(r) for r in rows if not _ASKS.search(r)][:MAX_ITEMS] if sum(not _ASKS.search(r) for r in rows) > 1 else []
    if len(t) > 1200:
        return []
    out = []
    for i, s in enumerate(x for x in re.split(r"(?<=[.!?\u061f])\s+|\n+", t) if x.strip()):
        got = _sentence(s.strip())
        if len(got) > 1 or got and (not i or re.match(r"\s*(?:also|then|next|finally|plus|and)\b|\s*(?:\u0648?\u0643\u0645\u0627\u0646|\u062b\u0645)\s", s, re.I)):
            out += got
    return out if 2 <= len(out) <= MAX_ITEMS else []


def _tidy(s: str) -> str:
    s = _POLITE.sub("", s.strip()).strip(" \t.,;:\u060c\u061b!")
    return re.sub(r"\s+", " ", re.sub(r"\bboth (?=\S+\.\w)", "", s))[:140]


def _sentence(s: str) -> list:
    """The things one sentence asks for: [] for a question or a statement, one, or more."""
    bare = _POLITE.sub("", s)
    if _ASKS.search(s) and not re.match(r"\s*(?:can|could|would|will)\s", s, re.I) or _WH.match(bare) or _TELLS.match(s) \
            or _GOES_ON.match(bare) and not (":" in bare and _SEVERAL.search(bare.split(":")[0])):
        return []
    s = re.sub(r"[?\u061f.!]+\s*$", "", s)
    strong = [x for x in _ALSO.split(s) if x and x.strip()]
    out = []
    for part in strong:
        out += _parts(part.strip(), len(strong) > 1)
    # what goes on with the thing before it belongs to that thing, or to all of them ("all in txt")
    return [x for x in (_tidy(p) for p in out) if x and not _GOES_ON.match(x)]


def _parts(s: str, listed: bool = False) -> list:
    """`listed`: the sentence is a list already ("... and also ..."), so "a memo about prices and a price list" is two."""
    m = _OWN_FILE.match(s)
    if m:
        return [m.group(1), m.group(2)]
    m = re.match(r"^(.{3,80}?):\s*(\S.*)$", s, re.S)
    if m and not _FILE.search(m.group(1)) and not _AFTER_COLON_NOT.search(m.group(1)):
        got = _cut(m.group(2))
        if len(got) > 1 and all(len(x.split()) <= 6 and not _WH.match(x) and not re.search(r"\bor\b", x) for x in got) \
                and (_SEVERAL.search(m.group(1)) or _WHOLE.search(m.group(1)) and len(m.group(1).split()) > 2):
            return got                                # "Plan a trip to Luxor: itinerary, packing list and costs"
        return [s]                                    # "Columns: name, age and city", "Page one answers: buy or walk away, and why"
    got = _cut(s)
    if len(got) < 2:
        return [s]
    later = got[1:]
    arabic = bool(re.search(r"[\u0621-\u064a]", s))
    files = [_FILE.search(x) for x in got]
    if all(files[1:]) and got[-1][files[-1].end():].strip(" .)\"'"):
        return [s]                                    # "put a.xlsx and b.xlsx in one workbook": what goes in, not what comes out
    if len(got) == 2 and "," not in s and "\u060c" not in s and not all(files):
        # "a table with a name and an age", "a report about cats and dogs": the second belongs to the first
        if not arabic and ((_PREP_TIGHT if listed else _PREP_LIST).search(got[0]) or not (_STARTS_NEW.match(later[0]) or _FILE.search(later[0]))):
            return [s]
    elif not arabic and (not any(_STARTS_NEW.match(x) or _FILE.search(x) for x in later)
                         or 2 * sum(bool(_WHOLE.search(x) or _FILE.search(x)) for x in got) <= len(got)):
        return [s]                  # "make it short, clear and friendly", "remove duplicates, sort and save as x.csv"
    if any(len(x.split()) > 25 for x in got):
        return [s]
    return got


def _cut(s: str) -> list:
    """`s` at its commas and its "and"s; a piece that only goes on with the one before stays with it."""
    out, pos = [], 0
    for m in _SOFT.finditer(s):
        nxt = s[m.end():]
        glued = re.match(r"\u0648[\u0621-\u064a]", nxt) is not None and m.group().isspace()
        if glued and _WAW.match(nxt):
            continue
        if m.start() < pos:
            continue
        if not glued and _GOES_ON.match(nxt):
            if re.match(r"\s*[,\u060c]", m.group()):          # ", as text files": said of everything, part of nothing
                out.append(s[pos:m.start()])
                end = re.search(r"[,\u060c]", nxt)
                pos = m.end() + (end.start() if end else len(nxt))
            continue
        out.append(s[pos:m.start()])                          # an empty piece is dropped below
        pos = m.end() + (1 if glued else 0)
    out.append(s[pos:])
    return [x.strip() for x in out if x and x.strip()]


# ---------- what is there -------------------------------------------------------------------------------------------------
_STOP = frozenset("""the and for with from into that this then also make made write create draft prepare build give
send add put get need want file files folder separate short long new list text word excel page copy one two three each some
your our her his its their about after before who all please own number""".split())
_KINDS = ((("zip", "\u0632\u064a\u0628", "\u0645\u0636\u063a\u0648\u0637"), (".zip", ".7z", ".tar", ".gz")),
          (("pdf",), (".pdf",)), (("csv",), (".csv",)),
          (("excel", "spreadsheet", "workbook", "sheet", "\u0627\u0643\u0633\u0644", "\u0625\u0643\u0633\u0644", "\u0627\u0643\u0633\u064a\u0644", "\u0634\u064a\u062a"), (".xlsx", ".xlsm", ".csv", ".ods")),
          (("word", "\u0648\u0648\u0631\u062f", "\u0648\u0631\u062f"), (".docx", ".doc", ".odt")),
          (("powerpoint", "deck", "slides", "presentation"), (".pptx", ".odp")))


def _norm(w: str) -> str:
    w = re.sub(r"[\u064b-\u0652\u0640]", "", w.lower())
    w = re.sub("[\u0623\u0625\u0622]", "\u0627", w).replace("\u0629", "\u0647").replace("\u0649", "\u064a")
    if re.match("[\u0621-\u064a]", w):
        w = re.sub("^(?:\u0648|\u0641)?(?:\u0628\u0627\u0644|\u0643\u0627\u0644|\u0644\u0644|\u0627\u0644)(?=..)", "", w)
    return w


def words(text: str) -> list:
    """The words that carry a text's subject, in a form that "answer"/"answers" and "العقد"/"للعقد" share."""
    out = []
    for w in re.findall(r"[^\W_]+", str(text or "")):
        n = _norm(w)
        if len(n) >= 2 and n not in _STOP and not n.isdigit() and n not in out:
            out.append(n)
    return out


def _alike(a: str, b: str) -> bool:
    if a == b:
        return True
    if min(len(a), len(b)) < 3:
        return False
    if re.match("[\u0621-\u064a]", a):
        s, long = sorted((a, b), key=len)
        return s in long or len(s) >= 4 and a[:4] == b[:4]
    return min(len(a), len(b)) >= 4 and a[:4] == b[:4]


def _score(item: str, name: str) -> int:
    stem = words(os.path.splitext(name)[0].replace("/", " ").replace("_", " ").replace("-", " "))
    return sum(1 for w in words(item) if any(_alike(w, x) for x in stem))


def _named(item: str, name: str) -> bool:
    base = name.replace("\\", "/").rsplit("/", 1)[-1].lower()
    return any(f.replace("\\", "/").rsplit("/", 1)[-1].lower() == base for f in _FILE.findall(item))


def match(items: list, files: list) -> dict:
    """{index of an open item: the file that shows it is done}. Each file counts for one thing: first by a name the
    item says, then by what its name is about, then by its kind, then because as many files are left as things."""
    left = [i for i, it in enumerate(items) if not it["done"]]
    used = {f for it in items for f in it.get("files") or []}
    free = [f for f in files if f not in used]
    out: dict = {}

    def take(pairs):
        for _, i, f in sorted(pairs, key=lambda p: (-p[0], p[1])):
            if i not in out and f in free:
                out[i] = f
                free.remove(f)
    take([(1, i, f) for i in left for f in free if _named(items[i]["text"], f)])
    take([(s, i, f) for i in left if i not in out for f in free if (s := _score(items[i]["text"], f))])
    kinds = {i: {e for ws, es in _KINDS for e in es if set(ws) & {_norm(w) for w in re.findall(r"[^\W_]+", items[i]["text"])}}
             for i in left if i not in out}
    take([(1, i, f) for i, k in kinds.items() for f in free if os.path.splitext(f)[1].lower() in k])
    rest = [i for i in left if i not in out]
    if rest and len(free) >= len(rest):
        out.update(zip(rest, free))
    return out


_NOT = re.compile(r"\b(?:not|no|nothing|none|cannot|without|unable|missing|skipped|instead|because|unless|\w+n[\u2019']t)\b"
                  r"|(?:^|\s)(?:\u0644\u0645|\u0644\u0646|\u0644\u0627|\u0644\u064a\u0633|\u0644\u064a\u0633\u062a|\u0645\u0627|\u0645\u0634|\u0628\u062f\u0648\u0646|\u063a\u064a\u0631|\u0644\u0623\u0646|\u062a\u0639\u0630\u0631|\u0644\u0644\u0623\u0633\u0641)(?:\s|$)", re.I)


def says(reply: str, item: str) -> str:
    """"why": the reply tells why the thing is not there; "yes": the reply speaks of it; "" otherwise."""
    w = words(item)
    best = ""
    for s in re.split(r"(?<=[.!?\u061f])\s+|\n+", str(reply or "")):
        have = words(s)
        n = sum(1 for x in w if any(_alike(x, y) for y in have))
        if n and n * 2 >= len(w):
            if _NOT.search(s):
                return "why"
            best = "yes"
    return best


# ---------- the list of one chat ----------------------------------------------------------------------------------------------
class Asked:
    """items: [{"text", "done", "files", "why"}]; mi: where its message is in the history; age: messages since."""

    def __init__(self, items=(), mi: int = 0, age: int = 0, files=()):
        self.items, self.mi, self.age, self.files = [dict(i) for i in items], mi, age, list(files)

    @classmethod
    def load(cls, d) -> "Asked":
        d = d if isinstance(d, dict) else {}
        items = [{"text": str(i.get("text") or "")[:140], "done": bool(i.get("done")), "files": list(i.get("files") or []),
                  "why": bool(i.get("why"))} for i in d.get("items") or [] if isinstance(i, dict) and i.get("text")]
        return cls(items, int(d.get("mi") or 0), int(d.get("age") or 0), [str(f) for f in d.get("files") or []])

    def dump(self) -> dict:
        return {"items": self.items, "mi": self.mi, "age": self.age, "files": self.files[-200:]} if self.items else {}

    def public(self) -> list:
        return [{"text": i["text"] if "." in i["text"].split(" ")[0] else i["text"][:1].upper() + i["text"][1:],
                 "done": i["done"]} for i in self.items]

    def open(self) -> list:
        return [i for i in self.items if not i["done"]]

    def hear(self, text: str, mi: int) -> str:
        """A new message: a list of its own replaces the one before. Returns the note for the model about what is still
        open from before, or ""."""
        got = split(text)
        if got:
            self.__init__([{"text": x, "done": False, "files": [], "why": False} for x in got], mi)
            return ""
        if self.items and not self.open():
            self.__init__()                               # all of it is there: the next message is about something else
        self.age += bool(self.items)
        if not self.open() or self.age > KEEP_FOR:
            return ""
        done = [i["text"] for i in self.items if i["done"]]
        return ("[meshpool] An earlier request in this chat asked for several things. "
                + (f"Done: {'; '.join(done)}. " if done else "") + "Not done yet: "
                + "; ".join(i["text"] for i in self.open()) + ". If this message asks you to go on or finish, do those now; "
                "if it asks for something else, do only that.")

    def saw(self, files) -> bool:
        """The files the turn has written so far. True when something was ticked."""
        if not self.items:
            return False
        self.files = list(dict.fromkeys(self.files + list(files or [])))
        got = match(self.items, self.files)
        for i, f in got.items():
            self.items[i].update(done=True, files=[f], why=False)
        return bool(got)

    def did(self, args: str) -> None:
        """Changes inside files that were there: what the turn's own edits wrote speaks of the thing in every word."""
        have = words(args[:60_000])
        for it in self.open():
            w = words(it["text"])
            if w and all(any(_alike(x, y) for y in have) for x in w):
                it["done"] = True

    def heard(self, reply: str, told: bool = False, asked_again: bool = False) -> None:
        """What the model said in the turn. `told`: an answer in words, no tool was used: its text is the things. Else a
        mention counts for a job ("renamed the loader") and for a question; not where the other things of the list are
        files, for then this one should be too. After it was asked about once, the model's word counts."""
        from meshpool_harness.core.finishing import is_question
        files = any(i["files"] for i in self.items)
        told = told and len(str(reply)) > 60 * len(self.items)
        for it in self.open():
            v = says(reply, it["text"])
            it["why"] = v == "why"
            if told and v != "why" or v == "yes" and (asked_again or not files or is_question(it["text"])):
                it["done"] = True

    def undone(self, root, mi: int | None = None) -> None:
        """Changes were taken back: a thing whose file is gone is open again; a list whose message went goes too."""
        if mi is not None and mi <= self.mi:
            self.__init__()
        for it in self.items:
            if it["files"] and not any(os.path.exists(os.path.join(str(root), f)) for f in it["files"]):
                it.update(done=False, files=[])
        self.files = [f for f in self.files if os.path.exists(os.path.join(str(root), f))]
