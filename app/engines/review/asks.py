"""What a text asks for, read by code: the fallback of the job sheet (engines/review/job.py) when no model can read the request.

    read(text)               -> [Ask]            every length a text gives a file
    briefs(words)            -> [(name, text)]   the attached files that ask for work
    sections(text)           -> {"deliver", "tasks", "judged"}   the lists of such a brief
    choices(text)            -> [line]           the lines that name a decision to give
    size_of(path)            -> (length, unit)   of a finished file

`words` are the person's messages as the app passes them on ("Latest message: ... Attached files (in ...): a.docx"). It knows numbers, units
and the plainest nouns for a file. What people call their files is without end: that is the reader's work, not a list to add to here."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

SEP = "\u200b"
# ---- numbers and units ---------------------------------------------------------------------------------------------------
_COUNT = ("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty",
          "un deux trois quatre cinq six sept huit neuf dix onze douze", "una dos tres cuatro cinco seis siete ocho nueve diez once doce",
          "ein zwei drei vier f\u00fcnf sechs sieben acht neun zehn elf zw\u00f6lf",
          "\u0648\u0627\u062d\u062f\u0629 \u0627\u062b\u0646\u062a\u064a\u0646 \u062b\u0644\u0627\u062b \u0623\u0631\u0628\u0639 \u062e\u0645\u0633 \u0633\u062a \u0633\u0628\u0639 \u062b\u0645\u0627\u0646\u064a \u062a\u0633\u0639 \u0639\u0634\u0631")
NUMBERS = {w: i for row in _COUNT for i, w in enumerate(row.split(), 1)} | {"single": 1, "couple": 3, "few": 4, "handful": 5, "several": 6, "une": 1, "eine": 1, "\u062b\u0644\u0627\u062b\u0629": 3, "\u0623\u0631\u0628\u0639\u0629": 4, "\u062e\u0645\u0633\u0629": 5}
_NUM = r"(?:\d{1,3}(?:,\d{3})+|\d{1,5}|" + "|".join(sorted(NUMBERS, key=len, reverse=True)) + r")"
_UNITS = {"slide": r"slides?|diapositiv\w*|diapos?|folien?|\u5e7b\u706f\u7247|\u30b9\u30e9\u30a4\u30c9|\uc7a5|\u0634\u0631\u0627\u0626\u062d|\u0634\u0631\u064a\u062d\u0629",
          "page": r"pages?|pagers?|pp|sides?(?= of (?:a4|paper)\b)|p[a\u00e1]ginas?|seiten?|\u9875|\u9801|\u0635\u0641\u062d\u0627\u062a|\u0635\u0641\u062d\u0629", "word": r"words?|mots|palabras|w\u00f6rter|\u0643\u0644\u0645\u0629"}
_DUAL = {"slide": "\u0634\u0631\u064a\u062d\u062a(?:\u064a\u0646|\u0627\u0646)", "page": "\u0635\u0641\u062d\u062a(?:\u064a\u0646|\u0627\u0646)"}               # Arabic says "two pages" in one word
_LEN = re.compile(rf"(?i)(?<![\w.,$\u20ac\u00a3])(?:(?:(?P<lo>{_NUM})\s*(?:-|\u2013|to|or)\s*)?(?P<n>{_NUM})(?:\s*\(\d+\))?(?: of(?= slides))?(?:\s*[- \u2010\u2011]\s*|\s*)(?P<unit>{'|'.join(_UNITS.values())})|(?P<dual>{'|'.join(_DUAL.values())}))(?:\b|(?<=[\u3040-\u9fff\uac00-\ud7a3]))|(?i:\b(?P<label>slides?|pages?)\s*[:=]\s*(?P<of>\d{{1,3}})\b)")
KIND = {
    "deck": re.compile(r"(?i)\b(?:pr[e\u00e9]sentations?|decks?|slides?|slideshows?|power ?points?|pptx?)\b|\u5e7b\u706f\u7247|\u30b9\u30e9\u30a4\u30c9|\u0639\u0631\u0636|\u0634\u0631\u0627\u0626\u062d"),
    "document": re.compile(r"(?i)\b(?:memos?|memorand(?:um|a)|reports?|papers?|documents?|briefings?|letters?|proposals?|essays?|summar(?:y|ies)|write-?ups?|articles?|notes?|statements?|one[- ]pagers?)\b|\u0645\u0630\u0643\u0631\u0629|\u062a\u0642\u0631\u064a\u0631|\u062e\u0637\u0627\u0628"),
    "model": re.compile(r"(?i)\b(?:models?|workbooks?|spreadsheets?|excel|xlsx)\b|\u0646\u0645\u0648\u0630\u062c"),
}
_MOST = re.compile(r"(?i)(?:\bmax(?:imum)?\.?(?: of| length)?|\bup to|\bat most|\bno (?:more|longer) than|\bnot (?:more|longer) than|\bnot exceed(?:ing)?|\bunder|\bwithin|\blimit(?:ed)?(?: of| to)?|"
                   r"\bless than|\u2264|<=?|\u0644\u0627 \u062a\u0632\u064a\u062f \u0639\u0646|\u0628\u062d\u062f \u0623\u0642\u0635\u0649)[\s:]*(?:\w+ of\s+)?$")
_MOST_AFTER = re.compile(r"(?i)^\s*\)?\s*(?:max(?:imum)?\b|at most|or (?:fewer|less)|limit\b)")
# what stands right before a length that is said of something else than the file to be made: of a thing that exists ("the 14-slide deck", "our
# 40-page report"), of a change to it ("add 2 slides"), of its parts ("a note with a one-page summary")
_NOT_NEW = re.compile(r"(?i)\b(?:the|this|that|these|those|die|den|der|unsere|los|las|our|my|your|their|its|his|her|first|last|next|other|more|extra|attached|existing|current|previous|old|with|add|insert|remove|delete|drop|cut|"
                      r"of the|du|des|les|le|la)\s+(?:a\s+|an\s+)?$|\b(?:slides?|pages?)\s*$|(?:^|\s)\u0639\u0646\s*$")     # "slide 3"; Arabic "about 3 ...": what it is about
_EACH = re.compile(r"(?i)\b(?:each|every|per|chaque|par)\b|\bon an? (?:slide|page)\b|(?<!\w)\u0643\u0644(?!\w)")       # so much for every line or slide
# the length begins its part of the sentence ("..., 3 pages", "and 4 slides"), or something is made, kept or told in that length
_BEGINS = re.compile(r"(?i)(?:^|[,:;(|\u2013\u2014\u060c.!]|\b(?:and|plus|et|y|und|or|just|only|a|in|into|en|dans)|\b(?:it|this|that|them)(?: down)? to|\b(?:make|write|create|build|prepare|draft|produce|do|give me)(?: me| us)?|"
                     r"(?<!\w)(?:\u0648|\u0641\u064a))\W*$")
_A_SLIDE = re.compile(r"(?i)(?:^\W*|\b(?:make|create|build|prepare|draft|design|produce|need|want|give me|do|write)(?: me| us)? )(?:an?|une) (?:(?!(?:and|with|for|on|in|of|to|deck|presentation|slideshow)\b)[^\W\d][\w&'-]* ){0,3}?"
                      r"(?:slide|diapositive)\b(?!\s*#?\d|-(?:in|out|over)\b)")               # one slide, said without a number
_ITEM = re.compile(r"\n|;|\u2022|(?<=[a-z)])\.\s+(?=[A-Z])")


@dataclass(frozen=True)
class Ask:
    kind: str                       # deck, document, model
    n: int | None                   # its length, None when only the file is asked for
    unit: str                       # slide, page, word
    most: bool                      # the most it may have, not the number asked for
    line: str                       # the words it was read from
    source: str = ""                # the attached file it stands in, "" for the message
    said: bool = True               # the text names the file, not only a number of pages
    at: int = 0                     # where in the text

    def words(self) -> str:
        return f"{'at most ' if self.most else ''}{self.n:,} {self.unit}{'s' if self.n != 1 else ''}"


def _int(s: str) -> int:
    return NUMBERS.get(s.lower()) or int(s.replace(",", ""))


def _unit(u: str) -> str:
    u = u.lower() + (" of a4" if u.lower().startswith("side") else "")                 # (how "a side" stands in the pattern)
    return next(k for k in _UNITS if re.match(rf"(?:{_UNITS[k]}|{_DUAL.get(k, 'x')})(?!\w)", u))


def read(text: str, source: str = "") -> list[Ask]:
    """The lengths that stand with the thing to be made: right on its noun ("a 3-page Word paper", "memo of two pages", "Deck: 5 slides"), or as a part of
    the sentence of their own ("..., 4 slides"). Silent in every other place. source: the attachment the text is from."""
    from meshpool_harness.agent.toolset import question
    out: list[Ask] = []
    text, at = str(text or ""), 0
    for end in [m.span() for m in _ITEM.finditer(text)] + [(len(text), len(text))]:
        begins, at = at, end[1]
        item = re.sub(r"\s+", " ", text[begins:end[0]]).strip()
        if _EACH.search(item) or question(item + ("?" if text[end[0]:end[1]].startswith("?") else "")):
            continue
        if m := _A_SLIDE.search(item):
            out.append(Ask("deck", 1, "slide", False, item[:160], source, True, begins))
        for m in _LEN.finditer(item):
            unit, n = _unit(m.group("unit") or m.group("dual") or m.group("label")), 2 if m.group("dual") else _int(m.group("n") or m.group("of"))
            before, after = item[:m.start()], re.sub(r"^\s*\([^)]*\)", "", item[m.end():])
            most = bool(m.group("lo") or _MOST.search(before) or _MOST_AFTER.search(item[m.end():]))
            if m.group("label"):                           # "slides: 6"
                before = ""
            words = before.split()
            holds = unit == "slide" and words[-1:] == ["with"] and kind("".join(words[-2:-1])) == "deck"          # "a deck with 10 slides": its own length, not that of a part
            if not n or _NOT_NEW.search(before) and not holds:
                continue
            ahead = kind(" ".join(re.split(r"[^\w\s&'\u2019/-]|\b(?:and|plus|with|from|on|about|for|to|in|of|et|sur|pour)\b", after)[0].split()[:4]))       # "2-page investment memo"
            noun = max(((x.end(), k) for k, rx in KIND.items() for x in rx.finditer(before)), default=(0, ""))
            gap = _MOST.sub("", before[noun[0]:]) if noun[1] else "-"
            joined = noun[1] and re.fullmatch(r"(?i)(?:\W*[^\W\d]+(?=\W+(?:of|de|von|\u0645\u0646)\W*$))?\W*(?:of|de|von|\u0645\u0646|\u0641\u064a)?\W*|.*\b(?:must|should|shall|may|can)\b[\w ]{0,20}", gap)                 # "memo of two", "Memo: 2", "it should be 2"
            other = not re.match(r"(?i)slide|page|pp|side|word|[\u0600-\u06ff]", m.group("unit") or "page")       # another language's word for slides or pages: what may stand around it is not listed here
            single = n > 1 and not (m.group("unit") or "s").lower().endswith("s") and after.strip(" -")[:1].isalpha()
            if not (other or holds) and (single and not ahead and unit != "slide" or not (ahead or joined or most or _BEGINS.search(before))):
                continue                                   # "a 3-page term sheet", "it had 30 slides"
            k = "deck" if unit == "slide" else ahead or noun[1]
            if k or not source:
                out.append(Ask(k or "document", n, unit, most, item[:160], source, bool(k), begins))
    return out


def kind(line: str) -> str:
    """The kind of file a line of a list names first, "" for none."""
    hits = [(x.start(), k) for k, rx in KIND.items() for x in [rx.search(str(line or ""))] if x]
    return min(hits)[1] if hits else ""


def what(line: str, k: str) -> str:
    """The file in a few words: its noun and what stands right before it ("investment memo")."""
    m = KIND[k].search(str(line or "")) if k in KIND else None
    if not m:
        return " ".join(str(line or "").split())[:80]
    before = re.split(rf"(?i)[\d,:;.()|\u2022\u2013\u2014]|\b(?:{'|'.join(_UNITS.values())}|a|an|the|and|of|to|for|with|our|my|your|please|make|write|prepare|create|draft|build)\b", line[:m.start()])[-1].split()[-3:]
    end = m.end()
    while n := KIND[k].match(line, end + 1):               # "Excel model"
        end = n.end()
    return " ".join([*before, line[m.start():end]]).strip(" -")


# ---- the attached brief ------------------------------------------------------------------------------------------------
_HEAD = {
    "deliver": re.compile(r"(?i)^\W*(?:\d+[.)]\s*)?(?:final |key |expected |required )?(?:deliverables?|submissions?(?: requirements| format)?|outputs?|what (?:to|you should|we expect you to) (?:submit|deliver)|format(?: and length)?)\W*$"),
    "tasks": re.compile(r"(?i)^\W*(?:\d+[.)]\s*)?(?:your |key |the )?(?:tasks?|questions?|requirements?|assignment|scope(?: of work)?|instructions?|what (?:to do|we need))\W*$"),
    "judged": re.compile(r"(?i)^\W*(?:\d+[.)]\s*)?(?:evaluation|assessment|grading|scoring|marking|judging)(?: criteria)?\W*$"),
}
_ORDER = re.compile(r"(?i)\b(?:please (?:complete|prepare|submit|provide|answer)|you (?:should|must|will|are (?:asked|expected|required))|candidates? (?:should|must)|submit (?:a|an|the|your)|"
                    r"(?:should|must) include)\b")
_ONLY_TALK = re.compile(r"(?i)^\W*(?:can you |could you |please |now )*(?:summari[sz]e|translate|explain|proofread|review|critique|check|rewrite|convert|compare|read|describe|what|who|when|where|why|how|is|are|does|do|did|was)\b")
_BUT_DO = re.compile(r"(?i)\b(?:complete|solve|answer (?:it|them|the)|prepare|make|build|create|write|draft|produce|deliver|do (?:it|the|this)|work (?:on|through))\b")


def only_talk(text: str) -> bool:
    """The message asks about a file, or for it in other words, and not for the work it describes."""
    return bool(_ONLY_TALK.search(text) and not _BUT_DO.search(text))


def _heading(line: str) -> str:
    return next((k for k, rx in _HEAD.items() if rx.match(line)), "") if len(line) < 60 else ""


def is_brief(text: str) -> bool:
    """A file that tells somebody what to make, not one that is only about something."""
    lines = [x.strip() for x in str(text or "").splitlines() if x.strip()]
    heads = {_heading(x) for x in lines} - {""}
    return "deliver" in heads or len(heads) >= 2 or bool(heads) and bool(_ORDER.search(text)) or bool(_ORDER.search(text)) and bool(read(text, "file"))


def sections(text: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    at = ""
    for raw in str(text or "").splitlines():
        line = re.sub(r"\s+", " ", raw).strip()
        if not line or re.match(r"(?i)\W*\[?(?:footer|header|page \d+)\b", line):
            continue
        if h := _heading(line):
            at = h
        elif at and len(line) < 60 and not re.search(r"[.,:;)]|\d", line) and len(line.split()) <= 4 and raw[:1] not in "-*\u2022 \t" and line.istitle():
            at = ""                                     # another heading
        elif at:
            out.setdefault(at, []).append(line.lstrip("-*\u2022 ").strip())
    return out


_ATTACHED = re.compile(r"(?m)^Attached files \(in [^)\n]*\): (.+)$")
_TEXT = {".docx", ".pdf", ".md", ".txt", ".pptx", ".doc", ".rtf", ".odt", ".eml", ".msg", ".html", ".htm"}
_PHOTO = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"}
_KEPT: dict = {}


def files_named(words: str, root=None) -> list[Path]:
    """Every file that came with the messages, whatever its kind."""
    ps = [Path(n) for line in _ATTACHED.findall(str(words or "")) for n in re.findall(r"(?:^|, )(.+?\.\w{2,5})(?=, |$)", line.strip())]
    return [p if p.is_absolute() else Path(root or ".") / p for p in ps]


def attached(words: str, root=None, scans: bool = False) -> list[Path]:
    """The attached files with text in them. scans: photos of a page too."""
    kinds = _TEXT | (_PHOTO if scans else set())
    return [p for p in dict.fromkeys(files_named(words, root)) if p.suffix.lower() in kinds and p.is_file()]


def text_of(p: Path, scans: bool = False) -> str:
    """scans: a short file that is only pictures of pages is read as read_document reads it. That takes a while, and is kept for its next reader."""
    photo = p.suffix.lower() in _PHOTO
    got = "" if photo else _read_text(p, "never")
    if scans and (photo or p.suffix.lower() == ".pdf" and len(got) < 600 and _bare_pages(p)):
        return _read_text(p, "auto")
    return got


def _bare_pages(p: Path) -> bool:
    try:
        from pypdf import PdfReader
        pages = PdfReader(str(p)).pages
        return len(pages) <= 12 and sum(len((x.extract_text() or "").strip()) for x in pages) < 40 * len(pages)
    except Exception:  # noqa: BLE001 - a PDF nobody can open
        return False


def _read_text(p: Path, ocr: str) -> str:
    try:
        st = p.stat()
        key = (str(p), st.st_mtime_ns, st.st_size, ocr)
        if key not in _KEPT:
            if p.suffix.lower() in (".md", ".txt"):
                got = p.read_text(encoding="utf-8", errors="replace")[:60_000]
            else:
                from meshpool_harness import docread
                got = docread.extract(p, max_chars=60_000, ocr=ocr)
            while len(_KEPT) > 40:
                _KEPT.pop(next(iter(_KEPT)))
            # a reader's table and list marks are no part of a heading
            _KEPT[key] = "\n".join(re.sub(r"^\s*(?:#+|\*\*|\|)\s*|\s*(?:\*\*|\|)\s*$", "", x) for x in got.splitlines())
        return _KEPT[key]
    except Exception:  # noqa: BLE001 - a file that cannot be read says nothing about lengths
        return ""


def messages(words: str) -> list[str]:
    """The person's messages, the latest first, without the lines that name their files and without meshpool's hidden notes."""
    w = str(words or "")
    parts = w[len("Latest message:\n"):].split("\n\nEarlier messages:\n", 1) if w.startswith("Latest message:\n") else [w]
    return [bare(x) for x in parts]


def bare(text: str) -> str:
    """A message without the lines that name its files."""
    return _ATTACHED.sub(" ", str(text or "").split("\n\n" + SEP)[0]).strip()


def briefs(words: str, root=None, files=None) -> list[tuple[str, str]]:
    """(name, text) of each attached brief whose work the person asks for."""
    said = messages(words)
    if any(said) and all(only_talk(x) for x in said if x):
        return []
    paths = attached(words, root) + [Path(str(f)) for f in files or [] if Path(str(f)).suffix.lower() in _TEXT and Path(str(f)).is_file()]
    out, seen = [], set()
    for p in paths:
        if p.name not in seen and not seen.add(p.name) and is_brief(t := text_of(p)):
            out.append((p.name, t))
    return out


_SIDE = re.compile(r"(?i)\b(?:back-?up|appendix|appendices|annex|supporting|extra|supplement(?:ary)?)\b")


def beside(text: str) -> bool:
    """A file made beside the one that was asked for: a backup deck, an appendix."""
    return bool(_SIDE.search(str(text or "")))


_DO = r"(?:buy|hold|pass|participate|approve|decline|accept|reject|invest|go|sell|lend)"
_CHOICE = re.compile(rf"(?i)\b{_DO}\s*(?:/|\bor\b)\s*(?:(?:no-go|hold|pass|sell|decline|reject|not)\b|[^/\n]{{2,24}}(?:/[^/\n]{{2,24}})?\bon\s+(?:the|our|this|an?)\s+[^().,;\n]{{3,70}})")


def choices(text: str) -> list[str]:
    """The lines that name a decision to give, in the plainest forms only."""
    said = [" ".join(x.split()) for x in str(text or "").splitlines()]
    return list(dict.fromkeys(x[:260] for x in said if 8 < len(x) and _CHOICE.search(x)))[:5]


def size_of(path) -> tuple[int, str] | None:
    """(length, unit) of a finished file: the slides of a deck, the pages of a document. None when it cannot be told."""
    p = Path(path)
    try:
        if p.suffix.lower() == ".pptx":
            from pptx import Presentation
            return len(Presentation(str(p)).slides), "slide"
        if p.suffix.lower() == ".pdf":
            from pypdf import PdfReader
            return len(PdfReader(str(p)).pages), "page"
        if p.suffix.lower() == ".docx":
            import tempfile

            from engines.forge.common import soffice_convert
            from pypdf import PdfReader
            with tempfile.TemporaryDirectory() as d:
                return len(PdfReader(str(soffice_convert(str(p), "pdf", d, timeout=60))).pages), "page"
    except Exception:  # noqa: BLE001 - nothing here can draw it: the check is a help, not a gate
        return None
    return None
