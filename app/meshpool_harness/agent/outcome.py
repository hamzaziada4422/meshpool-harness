"""Did the turn do what was asked? The request against what is on the disk at the end, whatever model wrote the reply.

A weak model says "I changed letter.md" after changing nothing, does the first of two changes and calls it done, stops
in the middle of a sentence, answers about something else, or answers in Chinese. Each check here is a fact a program
can see, and each gives two sentences: `line`, true and plain, for the person; `told`, for the model, when the turn can
still go on. Nothing here calls a model, and nothing raises. A reply that owns up, or asks the person something, is left
alone: it is an answer. What a reply says about figures and sources is rightcheck's and honesty's, not this file's.
"""
from __future__ import annotations

import functools
import hashlib
import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from meshpool_harness.core import finishing as FIN

SEP = "\u200b"
_EXT = (r"docx?|xlsx?|xlsm|pptx?|pdf|md|txt|csv|tsv|html?|json|ya?ml|py|js|ts|tsx|jsx|css|sql|sh|ipynb|rtf|odt|ods|odp|svg|png|jpe?g|"
        r"zip|ics|vcf|srt|xml|toml|ini|log|tex")
_FILE = re.compile(r"[\"'\u201c\u2018\u00ab]([^\"'\u201d\u2019\u00bb\n]{1,120}\.(?:" + _EXT + r"))[\"'\u201d\u2019\u00bb]|(?<![\w./\\-])([\w\u0600-\u06ff()\-./\\]{1,160}\.(?:" + _EXT + r"))\b", re.I)
_INSTRUMENT = re.compile(r"(?i)(?:\b(?:using|with|from|by|based on|like|per|according to|against|as in|see|read|à partir de|depuis|d['\u2019]après|selon|avec)|من|باستخدام|حسب)\s+(?:the |my |file )*[\"'\u201c]?$")
# A change asked for, where a sentence or a part of one starts: not "how do I change", not "do not change".
_LEAD = (r"(?:^|[.!?;:,\n]|\b(?:and|then|also)\b)\s*(?:(?:please|now|also|then|just|ok(?:ay)?|hi|hey|hello|kindly|(?:can|could|would|will) you(?: please)?|"
         r"i (?:want|need|would like|'d like) you to|you should|go ahead and|let's)[\s,]+)*(?:(?:in|on|inside|for|to|dans|sur) [^,\n]{1,120}?[,:]?\s+)?")
_CHANGE = re.compile(_LEAD + r"(?:change|edit|fix|correct|update|replace|rename|insert|remove|delete|adjust|increase|decrease|raise|lower|swap|"
                     r"set(?! (?:out|up|aside))|add(?! up\b)|put|highlight|sort|format|changez|(?:remplace|modifie|corrige|ajoute|supprime)[rz]?|mets|mettez|mettre)\b(?! (?:me|us)\b)", re.I)
_CHANGE_AR = re.compile(r"(?:^|[\s.،,و])(?:من فضلك |لو سمحت )?(?:غيّر|غير(?! ممكن)|عدّل|عدل|بدّل|بدل|استبدل|صحّح|صحح|صلّح|صلح|أضف|اضف|ضيف|احذف|إحذف|امسح|شيل|حدّث|حدث|خلّي|خلي)\s")
_MAKE = re.compile(_LEAD + r"(?:make|create|build|write|save|export|generate|produce|convert|turn|draft|prepare|give me|send me)\b", re.I)
_MAKE_AR = re.compile(r"(?:اعمل|إعمل|اكتب|أنشئ|انشئ|جهز|جهّز|حوّل|حول|احفظ|صدّر)\s")
_NEVER = re.compile(r"(?i)\b(?:do not|don't|dont|never|without)\s+(?:\w+ ){0,2}(?:change|edit|touch|update|replace|write)\b|لا ت|بدون ما")
_QUESTION = re.compile(r"(?i)^\s*(?:how|what|why|when|where|who|which|should|is|are|do|does|did|was|were|explain|tell me|show me how|كيف|ما|ماذا|لماذا|هل|متى|أين|إيه|ايه|ازاي)\b")
_HOW_TO = re.compile(r"(?i)\bhow (?:do|can|would|should|to|does)\b|كيف|ازاي|إزاي")
# The reply owns up, or hands the turn back.
_OWNS_UP = re.compile(
    r"(?i)\b(?:could(?:n't| not)|can(?:'t|not)|can not|unable|did(?:n't| not)|do(?:n't| not) (?:have|see|find)|was(?:n't| not)|were(?:n't| not)|has(?:n't| not)|"
    r"have(?:n't| not)|is(?:n't| not)|are(?:n't| not)|no (?:such|changes?|files?|errors?|problems?|issues?|mistakes?|typos?)|not (?:found|possible|changed|made|done|yet)|nothing (?:to|was|has|changed)|"
    r"already|failed|stopped|instead|before i|would you like|do you want|shall i|should i|which one|let me know|please (?:send|share|confirm|tell|choose|approve))\b|"
    r"لم |لا يمكن|لا أستطيع|تعذر|تعذّر|ما قدرت|مش قادر|بالفعل|هل تريد|تحب ")
_CHECKED = re.compile(r"(?s)\n+(?:Checked|تم التحقق)\b[^\n]*(?:\n(?!\n)[^\n]*)*\s*$")          # the app's own line under a reply


def owns_up(final: str) -> bool:
    """The reply says itself what is not done, or asks the person something."""
    final = str(final or "").strip()
    return bool(_OWNS_UP.search(final)) or final.rstrip(" *_)\"'").endswith(("?", "\u061f"))


@dataclass(frozen=True)
class Problem:
    key: str
    line: str                                    # for the person: what is so, in their language
    told: str                                    # for the model, in English


def own_words(asked: str) -> str:
    """The person's words, without meshpool's notes and the text of attached files."""
    return str(asked or "").split(SEP)[0][:6000].strip()


# Every sentence for the person: English, French, Arabic.
_SAY = {
    "nothing": ("Nothing was made or changed for this request.", "Rien n\u2019a été créé ni modifié pour cette demande.", "لم يُنشأ أو يتغير شيء من أجل هذا الطلب."),
    "unchanged": ("{f} was not changed.", "{f} n\u2019a pas été modifié.", "لم يتغير {f}."),
    "value": ("\u201c{v}\u201d is not in {f}.", "« {v} » n\u2019est pas dans {f}.", "«{v}» غير موجود في {f}."),
    "unmade": ("{f} was not made.", "{f} n\u2019a pas été créé.", "لم يُنشأ {f}."),
    "unread": ("{f} was not opened for this answer.", "{f} n\u2019a pas été ouvert pour cette réponse.", "لم يُفتح {f} من أجل هذا الرد."),
    "language": ("The answer came in {v}, not in the language you wrote in.", "La réponse est dans une autre langue que la vôtre.", "الرد بـ{v}، وأنت كتبت بالعربية."),
    "broken": ("The answer broke off here, before it was finished.", "La réponse s\u2019est arrêtée ici, avant la fin.", "انقطع الرد هنا قبل أن يكتمل."),
    "source": ("{f} was also changed, which you did not ask for: {v}.", "{f} a aussi été modifié, ce que vous n\u2019avez pas demandé : {v}.",
               "تغيّر {f} أيضًا وأنت لم تطلب ذلك: {v}."),
    "extra": ("{f} was also changed, and the reply above does not say so: {v}.", "{f} a aussi été modifié, et la réponse ci-dessus ne le dit pas : {v}.",
              "تغيّر {f} أيضًا والرد أعلاه لا يذكر ذلك: {v}."),
    "undo": ("Undo takes back everything from this turn.", "Le bouton Undo annule tout ce qui a été fait pour cette demande.", "زر التراجع يعيد كل ما تغيّر في هذا الطلب."),
    "done": ("Changed: {v}.", "Modifié : {v}.", "تم تعديل: {v}."),
    "again": ("Write \u201ctry again\u201d to have the rest done.", "Écrivez « réessaie » pour faire faire le reste.", "اكتب «حاول مرة أخرى» لإكمال الطلب."),
    "in your language": ("Write \u201cin English\u201d to get it again.", "Écrivez « en français » pour la recevoir de nouveau.", "اكتب «بالعربية» وسأعيد الرد."),
    "head": ("Not finished.", "Pas terminé.", "لم يكتمل الطلب."),
    "is now": ("\u201c{a}\u201d is now \u201c{b}\u201d", "« {a} » est devenu « {b} »", "«{a}» أصبحت «{b}»"),
    "gone": ("\u201c{a}\u201d was removed", "« {a} » a été supprimé", "حُذفت «{a}»"),
    "new": ("\u201c{b}\u201d was added", "« {b} » a été ajouté", "أُضيفت «{b}»"),
    "slide": ("on slide {n} ", "diapositive {n}, ", "في الشريحة {n} "),
    "notes": ("in the notes of slide {n} ", "notes de la diapositive {n}, ", "في ملاحظات الشريحة {n} "),
    "cell": ("in {n} ", "en {n}, ", "في {n} "),
    "yours": ("Your change in {f} is not in the new text: {v}.", "Votre modification de {f} n\u2019est pas dans le nouveau texte : {v}.",
              "تعديلك في {f} ليس في النص الجديد: {v}."),
    "yours kept": ("Your change in {f} was kept.", "Votre modification de {f} a été conservée.", "تعديلك في {f} بقي كما هو."),
    "saved": ("Your version is saved as {v}.", "Votre version est enregistrée sous {v}.", "نسختك محفوظة باسم {v}."),
    "had both": ("you wrote \u201c{a}\u201d, and it says \u201c{b}\u201d again", "vous aviez écrit « {a} », et on lit de nouveau « {b} »", "كتبتَ «{a}» وعاد النص إلى «{b}»"),
    "had added": ("you had added \u201c{a}\u201d, and it is gone", "vous aviez ajouté « {a} », qui n\u2019y est plus", "أضفتَ «{a}» ولم تعد موجودة"),
    "had removed": ("you had taken out \u201c{b}\u201d, and it is back", "vous aviez retiré « {b} », qui est revenu", "حذفتَ «{b}» وعادت"),
    "more": ("{v}, and {n} more", "{v}, et {n} autres", "{v}، و{n} غيرها"),
}


def tongue(asked: str) -> str:
    """"ar", "fr" or "en": the language the person wrote in, of the ones the app can answer in itself."""
    from meshpool_harness.replytext import _SMALL
    asked = own_words(asked)
    if _arabic(asked):
        return "ar"
    text = _FILE.sub(" ", asked).lower()
    fr, en = (sum(w in _SMALL[k] for w in _words(text, 1)) for k in ("French", "English"))
    return "fr" if fr > en or not en and any(c in "éèêàçùôîû" for c in text) else "en"      # "the résumé" is English


def say(key: str, lang: str, **k) -> str:
    return _SAY[key][{"fr": 1, "ar": 2}.get(lang, 0)].format(**k)


def nothing(asked: str) -> Problem:
    """A turn with no step and no changed file, for a request that needed one."""
    return Problem("nothing", say("nothing", tongue(asked)), "")


_GO_ON = re.compile(r"(?i)^\s*(?:go ahead\b.{0,20}do not wait for me|(?:please )?(?:try|do it|once) again|again|retry|r[ée]essa(?:ie|yez)|en français|continue|go on|carry on|keep going|"
                    r"finish it|do the rest|in english|حاول (?:مرة أخرى|تاني|ثانية)|كمل|أكمل|اكمل|استمر|بالعربية?)\b[\s.!،,]*(?:please)?")


def goes_on(asked: str) -> bool:
    """A message that means the request before it: "try again", "continue"."""
    t = own_words(asked)
    return bool(_GO_ON.match(t)) and (len(t) < 60 or t.startswith("Go ahead, do not wait"))


def _arabic(t: str) -> bool:
    """More Arabic words than Latin ones, names aside: "غيّر Acme إلى Globex في letter.md" is Arabic."""
    return len(re.findall(r"[\u0600-\u06ff]+", t)) > len(re.findall(r"(?<![^\W\d_])[a-zà-ÿ][^\W\d_]*", re.sub(r"\S{1,160}\.\w{2,5}\b", "", t)))


def named_files(asked: str) -> list[tuple[str, bool]]:
    """(name, whether it is only what the work is done with: "from report.docx", "using rates.csv")."""
    out = []
    for m in _FILE.finditer(asked):
        n = (m[1] or m[2]).strip()
        if n and not re.match(r"(?i)https?:|www\.", n) and not re.search(r"(?i)https?://\S*$", asked[:m.start()]):
            out.append((n, bool(_INSTRUMENT.search(asked[:m.start()]))))
    return list(dict.fromkeys(out))


def _find(root: Path, name: str) -> Path | None:
    """The file a request names: by its path, or by its name when just one file in the folders below has it."""
    p = root / name.replace("\\", "/")
    try:
        if p.is_file():
            return p
        want = unicodedata.normalize("NFC", Path(name.replace("\\", "/")).name).casefold()
        hits = [q for q in _walk(root)[0] if unicodedata.normalize("NFC", q.name).casefold() == want]
        return hits[0] if len(hits) == 1 else None
    except (OSError, ValueError):
        return None


def _walk(root: Path) -> tuple[list[Path], bool]:
    """(the project's files, whether that is all of them)"""
    out: list[Path] = []
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if not d.startswith(".") and d not in ("node_modules", "__pycache__", "venv")]
        for f in fn:
            if len(out) >= 4000:
                return out, False
            if not f.startswith(("~$", ".")):
                out.append(Path(dp) / f)
    return out, True


def _touched(p: Path, t0: float) -> bool:
    try:
        st = p.stat()
        return max(st.st_mtime, st.st_ctime) >= t0 - 0.05
    except OSError:
        return True


def _changed(root: Path, t0: float, turn_files=()) -> list[Path]:
    """Files of the project written since the turn began."""
    out = [Path(f) if os.path.isabs(str(f)) else root / str(f) for f in turn_files or ()]
    return list(dict.fromkeys([*out, *(p for p in _walk(root)[0] if _touched(p, t0))]))


# ------------------------------------------------------------------------------------------- asked values
_VALUE = re.compile(
    r"\b(?i:to|as|with|into|par|à)\s+(?:be\s+)?(?:[\"\u201c\u00ab]([^\"\u201d\u00bb\n]{1,160})[\"\u201d\u00bb]|'([^'\n]{2,160})'(?!\w)|"
    r"((?:[A-Z][\w&.\-]*|[$\u20ac\u00a3]?\s?\d[\d.,]*\s(?:thousand|million|billion|bps|percent|[kmbx]n?)\b|\d[\w.,%:/\-]*|[$\u20ac\u00a3]\s?\d[\d.,]*)(?:\s+(?:[A-Z][\w&\-]*|\d[\w.,%:/\-]*|of|de|per))*))|"
    r"(?:إلى|الى|لـ|بـ)\s*(?:[\"\u201c\u00ab]([^\"\u201d\u00bb\n]{1,160})[\"\u201d\u00bb]|(\d[\d.,%٪/]*))")


def asked_values(asked: str) -> list[str]:
    """The new words and figures a change must leave in the file: "to Globex", "to 10 April", 'to "Costs fell 9%"'."""
    out = []
    for m in _VALUE.finditer(asked):
        lead = asked[max(0, m.start() - 90):m.start()]
        clause = re.split(r"[!?;\n]|\.\s", lead)[-1]
        if not re.search(r"(?i)\b(?:change|replace|correct|update|set|rename|raise|lower|increase|decrease|edit|changez|(?:remplace|modifie|corrige)[rz]?|mets|mettez|mettre)\b|غي|بد|عدل|عدّل|صح|خلي|خلّي", clause) \
                or not (m[1] or m[2] or m[4]) and re.search(r"(?i)\b(?:from|by)\s*$|\b(?:formats?|fonts?|typeface|colou?rs?|size|style|language|slide|page|column|row|sheet|line|folder|tab)\b(?! \d+ title)[^,;]{0,30}$", clause):
            continue
        v = next(g for g in m.groups() if g).strip().rstrip(".,;:")
        if v and not _FILE.fullmatch(v) and not re.fullmatch(r"(?i)(?:pdf|word|excel|powerpoint|arabic|english|french|german|spanish|usd|eur|egp|bold|italic|the)", v):
            out.append(v)
    return list(dict.fromkeys(out))[:8]


BOOK_CAP = 800_000                               # a larger workbook takes seconds to read: it is not judged


_ONCE: dict = {}                                 # what was read of the last files, by their bytes: a turn asks several times


def _once(kind: str, paths: tuple, make):
    """make(), once for the same bytes."""
    try:
        key = (kind, *(hashlib.md5(Path(p).read_bytes(), usedforsecurity=False).digest() + Path(p).suffix.encode() for p in paths))
    except OSError:
        return make()
    if key not in _ONCE:
        while len(_ONCE) >= 24:
            _ONCE.pop(next(iter(_ONCE)), None)
        _ONCE[key] = make()
    return _ONCE[key]


def _text(p: Path) -> str | None:
    """Everything a person can read in the file, notes and formulas too; None when it cannot be read here."""
    return _once("text", (p,), lambda: _read_text(p)) if p.suffix.lower() in (".xlsx", ".xlsm", ".docx", ".pptx", ".pdf") else _read_text(p)


def _deck(p: Path) -> list[tuple[tuple, str]]:
    """((where, slide number), text) for every text of a deck, the notes too."""
    from pptx import Presentation
    out = []

    def walk(shapes, at):
        for s in shapes:
            if getattr(s, "shapes", None) is not None:
                walk(s.shapes, at)
            if s.has_text_frame:
                out.append((at, s.text_frame.text))
            if getattr(s, "has_table", False) and s.has_table:
                out.extend((at, c.text) for r in s.table.rows for c in r.cells)
    for n, sl in enumerate(Presentation(str(p)).slides, 1):
        walk(sl.shapes, ("slide", n))
        if sl.has_notes_slide and sl.notes_slide.notes_text_frame is not None:
            out.append((("notes", n), sl.notes_slide.notes_text_frame.text))
    return out


def _read_text(p: Path) -> str | None:
    try:
        ext = p.suffix.lower()
        if p.stat().st_size > (BOOK_CAP if ext in (".xlsx", ".xlsm") else 8_000_000):
            return None
        if ext in (".xlsx", ".xlsm"):
            from openpyxl import load_workbook
            wb = load_workbook(p, read_only=True)
            try:
                out = []
                for ws in wb.worksheets[:30]:
                    out.append(ws.title)
                    for r in ws.iter_rows(values_only=True, max_row=20000):
                        for v in r:
                            if v is not None:
                                out.append(v.strftime("%Y-%m-%d %d %B %d %b %Y") if hasattr(v, "strftime") else str(v))
                                if isinstance(v, (int, float)) and not isinstance(v, bool):
                                    out += [f"{v:.12g}", f"{v * 100:.10g}%"]
                return "\n".join(out)
            finally:
                wb.close()
        if ext == ".pptx":
            return "\n".join(t for _, t in _deck(p))
        from meshpool_harness import docread
        if ext in (".docx", ".pdf", ".rtf", ".odt"):
            t = docread.extract(p, max_chars=800_000)
            return t if ext != ".docx" or not re.search(r"(?i)^(?:error|could not)", t) else None
        if ext in (".doc", ".xls", ".ppt", ".zip", ".png", ".jpg", ".jpeg"):
            return None
        return docread.decode_text(p.read_bytes())
    except Exception:  # noqa: BLE001 - what cannot be read is not judged
        return None


def _words(t: str, least: int = 3) -> list[str]:
    return [w for w in re.findall(r"[^\W\d_]+", _plain(t)) if len(w) >= least]


def _plain(t: str) -> str:
    t = unicodedata.normalize("NFKC", t).translate(str.maketrans("\u2018\u2019\u201c\u201d\u2013\u2014\u00a0", "''\"\"-- "))
    return re.sub(r"\s+", " ", t).casefold()


_UNITS = {"%": 0.01, "\u066a": 0.01, "percent": 0.01, "per cent": 0.01, "bps": 0.0001, "basis points": 0.0001, "x": 1, "k": 1e3, "thousand": 1e3,
          "m": 1e6, "mm": 1e6, "mn": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9, "billion": 1e9}
_AMOUNT = re.compile(r"(?<![\w.,])[-(]?[$\u20ac\u00a3]?\s?(\d+(?:[,\u066c]\d{3})*(?:[.\u066b]\d+)?)(?![\d]|[.,]\d)"
                     r"(?:\s?(%|\u066a|(?:" + "|".join(sorted((u for u in _UNITS if u[0].isalpha()), key=len, reverse=True)) + r")\b))?", re.I)


@functools.lru_cache(maxsize=24)
def _amounts(text: str) -> frozenset:
    """Every figure in a text as a number, so 9%, 0.09 and 900 bps are one, and 9 is not in 9.5 or 19."""
    return frozenset(float(f"{_size(m)[0]:.10g}") for m in _AMOUNT.finditer(text))


def _size(m) -> tuple[float, float]:
    """(the figure, half of its last digit; 0 for a whole number)"""
    unit, t = _UNITS.get((m[2] or "").lower(), 1), m[1].replace(",", "").replace("\u066c", "").replace("\u066b", ".")
    places = len(t.partition(".")[2])
    return float(t) * unit, (0.5 * 10 ** -places * unit if places or unit < 1 else 0.0)


def _holds(text: str, value: str) -> bool:
    t, v = _plain(text), _plain(value).strip()
    if _AMOUNT.fullmatch(v):
        return bool(_amounts(v) & _amounts(t))
    t, v = (re.sub(r"(?<=\d),(?=\d{3})", "", x) for x in (t, v))           # 4,200 and 4200
    if v in t:
        return True
    return bool(re.search(r"[a-z]", v)) and bool(re.search(r"\d", v)) and all(
        re.search(r"(?<!\w)" + re.escape(w[:3]) if w.isalpha() else r"(?<![\w.,])" + re.escape(w) + r"(?!\d|[.,]\d)", t) for w in v.split())


# --------------------------------------------------------------------------------------------- language, broken ends
def script(text: str) -> str:
    """The writing most letters of a text belong to: LATIN, ARABIC, CJK, CYRILLIC ..."""
    t = re.sub(r"```.*?(?:```|$)|`[^`]*`|https?://\S+|\S{1,160}\.\w{2,5}\b", " ", str(text or "")[:12000], flags=re.S)
    n: dict[str, int] = {}
    for ch in t[:6000]:
        if ch.isalpha():
            w = unicodedata.name(ch, "?").split()[0]
            w = "CJK" if w in ("CJK", "HIRAGANA", "KATAKANA", "HANGUL") else w
            n[w] = n.get(w, 0) + (3 if w == "CJK" else 1)
    top = max(n, key=n.get, default="")
    return top if top and n[top] >= 0.7 * sum(n.values()) and n[top] >= 12 else ""


_LANGUAGES = {"CJK": ("Chinese, Japanese or Korean", "الصينية أو اليابانية أو الكورية"), "CYRILLIC": ("Russian or a related language", "الروسية"),
              "ARABIC": ("Arabic", "العربية"), "LATIN": ("a language written in Latin letters", "لغة بحروف لاتينية"), "HEBREW": ("Hebrew", "العبرية"),
              "DEVANAGARI": ("Hindi", "الهندية"), "GREEK": ("Greek", "اليونانية")}
_TONGUE = re.compile(r"(?i)\b(?:translat\w*|chinese|japanese|korean|russian|arabic|english|french|german|spanish|hebrew|hindi|greek|language|dialect|caption|slang)\b|"
                     r"ترجم|عربي|[إا]نجليزي|صيني|ياباني|كوري|فرنسي|روسي|[أا]لماني|[إا]سباني|هندي|لغة|لهجة")
_OPEN_END = re.compile(r"(?i)(?:\b(?:the|a|an|to|of|and|or|is|are|was|were|will|with|for|in|on|at|by|from|that|this|my|your|its|be|i|as|but|because|if|"
                       r"then|which|has|have)|[,(\u060c]|(?<!\w)(?:في|من|إلى|الى|على|أن|و|ثم|أو|التي|الذي|هذا|هذه|هو|هي))\s*$")


_CUT = re.compile(r"(?i)(?:\b(?:the|an?|and|or|because|if|my|your|its|which|will|would|than)|[,(\u060c]|(?<!\w)(?:و|ثم|أو|التي|الذي|هذا|هذه))\s*$")


def breaks_off(final: str, finish: str | None = "stop") -> bool:
    """The reply ends in the middle of a sentence. When the service said the reply was whole, only a longer one that ends on
    a word nothing can end on: "Let It Be" and "in" are answers."""
    t = re.sub(r"[*_`~]+$", "", str(final or "").strip())
    if not t or "```" in t[-400:]:
        return False
    return bool(_CUT.search(t[-60:])) and len(t.split()) >= 9 if finish == "stop" else bool(_OPEN_END.search(t[-60:]))


# --------------------------------------------------------------------------------------------- the checks
_NAMES_IT = re.compile(r"(?i)(?:\b(?:to|as|into|called|named|name it|file)|باسم|إلى|الى|في ملف|ملف)\s+(?:a |the |new |file |ملف )*[\"'\u201c\u00ab]?$|"
                       r"\b(?:make|create|build|write|save|export|generate|produce|draft|prepare)\s+(?:(?!of|from|about|to|for|with|using|in|on|like|than|and)[\w\-]+ ){0,5}[\"'\u201c]?$")
_ANSWERS = re.compile(r"(?i)\b(?:reply|repl(?:y|ies)|answer|response|respond|reaction|title|alternative|introduction|similar|compared?)\s+(?:to|for)\s+(?:the |my )?[\"'\u201c]?$")
_ABOUT_THE_FILE = re.compile(r"(?i)\b(?:where|name|named|called|size|big|large|open|opened|delete|keep|safe|exist|format|extension|folder|path)\b|أين|فين|اسم|حجم")


def problems(asked: str, final: str, root, t0: float, turn_files=(), seen: str = "", finish: str | None = "stop", before=()) -> list[Problem]:
    """What the turn did not do. seen: the tool calls and results of the chat and the text of attached files, to know
    whether a file was opened. before: (name, the file before the turn, the file now) for the files the turn changed. []
    when all is well, when the reply says itself what is not done, and whenever it cannot be told: a right answer that is
    called wrong is worse than a wrong one that is not."""
    try:
        return _problems(own_words(asked), _CHECKED.sub("", str(final or "")).strip(), Path(root), t0, turn_files, seen, finish, before)
    except Exception:  # noqa: BLE001 - a check never breaks a turn
        return []


def _problems(asked: str, final: str, root: Path, t0: float, turn_files, seen: str, finish, before) -> list[Problem]:
    lang = tongue(asked)
    out: list[Problem] = []
    mine, its = script(asked), script(final)
    if mine and its and mine != its and its not in ("LATIN", "ARABIC") and not _TONGUE.search(asked):
        name = _LANGUAGES.get(its, ("another language", "لغة أخرى"))
        out.append(Problem("language", say("language", lang, v=name[lang == "ar"]),
                           "Your reply is not in the language the user wrote in. Write it again in the user's language."))
    if breaks_off(final, finish):
        out.append(Problem("broken", say("broken", lang),
                           "Your reply stopped in the middle of a sentence. Do the work and write the whole reply."))
    owns = not out and owns_up(final)
    if not asked or owns or _NEVER.search(asked):
        return out
    files = named_files(asked)
    if not files:
        return out
    wants = not _QUESTION.search(asked)
    change = wants and bool(_CHANGE.search(asked) or _CHANGE_AR.search(asked))
    make = wants and bool(_MAKE.search(asked) or _MAKE_AR.search(asked))
    have = [(n, p) for n, tool in files if not tool for p in [_find(root, n)] if p]
    all_seen = _walk(root)[1]
    same = _untouched(before)
    now = [p for p in _changed(root, t0, turn_files) if _key(p) not in same]
    values = asked_values(asked)
    if change and have and not now and all_seen and not any(_touched(p, t0) and _key(p) not in same for _, p in have):
        texts = [_text(p) for _, p in have]
        if not (values and any(t is not None and all(_holds(t, v) for v in values) for t in texts)):      # it says so already
            out += [Problem(f"unchanged:{n}", say("unchanged", lang, f=n),
                            f"{n} was asked to be changed and has not changed on disk. Make the change now.") for n, _ in have[:3]]
    elif change and not make and have and values:
        out += _missing(asked, values, have, before, lang) or _one_of_two(asked, values, now, before, root, lang)
    if make and all_seen and not now:
        for m in _FILE.finditer(asked):
            n, lead = (m[1] or m[2]).strip(), asked[max(0, m.start() - 60):m.start()]
            if _NAMES_IT.search(lead) and not _ANSWERS.search(lead) and _find(root, n) is None and len(out) < 3 \
                    and not any(p.name.casefold() == Path(n).name.casefold() for p in _walk(root)[0]):
                out.append(Problem(f"unmade:{n}", say("unmade", lang, f=n), f"{n} was asked for and does not exist. Make it now."))
    asks = FIN.is_question(asked) or bool(_QUESTION.search(asked) or FIN._DIGEST.search(asked))    # thanks for a file asks nothing
    if asks and not change and not make and not out and not now and not _HOW_TO.search(asked) and not _ABOUT_THE_FILE.search(_FILE.sub(" ", asked)):
        known = (seen + "\n" + final).casefold()
        opened = [n for n, _ in files if Path(n).name.casefold() in known]
        shut = [n for n, _ in files if _find(root, n)]
        if shut and not opened:
            out.append(Problem(f"unread:{shut[0]}", say("unread", lang, f=shut[0]),
                               f"The question is about {shut[0]}, and you have not opened it. Read it and answer from it."))
    return out


def _key(p) -> str:
    return os.path.realpath(str(p))


def _untouched(before) -> set[str]:
    """Files that were written and are the same as before."""
    out = set()
    for _, old, new in before or ():
        try:
            if Path(old).read_bytes() == Path(new).read_bytes():
                out.add(_key(new))
        except OSError:
            pass
    return out


def _missing(asked: str, values: list[str], have, before, lang: str) -> list[Problem]:
    """Of several changes asked for in one file, those that no change in the file can be: the value is not there, and every
    place that differs from before belongs to another value. The same value in another form ("10/4", "\u0664\u0665\u0660\u0660", "4.5k")
    is a place that differs, so it is never called missing. In a workbook a changed row that the request names in another
    sentence belongs to that sentence: "Fix the total, and set the VAT rate to 14%"."""
    keys = {_key(p): n for n, p in have}
    for _, old, new in before or ():
        if _key(new) not in keys:
            continue
        text, ps = _text(Path(new)), pieces(Path(old), Path(new))
        if text is None or not ps or len(before) > 1:
            return []
        gone = [v for v in values if not _holds(text, v)]
        there = [v for v in values if v not in gone]
        free = [p for p in ps if not any(_in_piece(p[2], v) for v in there)]
        if free and len(gone) == 1 and Path(new).suffix.lower() in (".xlsx", ".xlsm"):
            at = asked.find(gone[0])
            start = max([m.end() for m in re.finditer(r"[.!?;:,\n]\s|\band\b|\u0648(?=\w)", asked[:at])], default=0)
            mine, others = _plain(asked[start:at]), _plain(asked[:start] + " " + asked[at + len(gone[0]):])
            labels = [_words(p[0]) for p in free]
            if all(ws and all(w in others for w in ws) and not any(w in mine for w in ws) for ws in labels):
                there, free = there or ["the other change"], []
        if not gone or not there or free:
            return []
        where = keys[_key(new)]
        return [Problem(f"value:{v}", say("value", lang, v=v, f=where),
                        f"The request asks for \"{v}\" in {where}, and it is not there. Make that change now.") for v in gone]
    return []


_JOINS = re.compile(r"[\"'\u201d\u2019\u00bb]?\s*(?:[,\u060c&+/]|\b(?:and|et|y|und)\b|\u0648)?\s*(?:in\s+)?(?:the\s+)?[\"'\u201c\u2018\u00ab]?", re.I)


def _one_of_two(asked: str, values: list[str], now, before, root: Path, lang: str) -> list[Problem]:
    """A change asked for in files named in one breath ("in Model.xlsx and Memo.docx") that one of them has and another has
    not. A file that does not speak of the matter has nothing to change: the words of the request that the changed file
    had are not in it."""
    ms = list(_FILE.finditer(asked))
    groups, last = [], None
    for m in ms:
        if last is not None and _JOINS.fullmatch(asked[last.end():m.start()]):
            groups[-1].append(m)
        else:
            groups.append([m])
        last = m
    done, out = {_key(p) for p in now}, []
    olds = {_key(new): _text(Path(old)) for _, old, new in before or ()}
    about = {w for w in _words(_FILE.sub(" ", asked), 4) if w not in _COMMON}
    for g in groups:
        files = [((m[1] or m[2]).strip(), _find(root, (m[1] or m[2]).strip())) for m in g]
        files = [(n, p) for n, p in files if p]
        had = _plain(" ".join(olds.get(_key(p)) or "" for _, p in files if _key(p) in done))
        spoke = {w for w in about if w in had}
        for n, p in files if any(_key(p) in done for _, p in files) else []:
            text = None if _key(p) in done else _text(p)
            if text is None or all(_holds(text, v) for v in values) or spoke and not any(w in _plain(text) for w in spoke):
                continue
            out.append(Problem(f"unchanged:{n}", say("unchanged", lang, f=n),
                               f"The change was asked for in {n} too, and that file has not changed on disk. Make it there now."))
    return out[:3]


def _in_piece(piece: str, value: str) -> bool:
    """A changed place has the value, or is a part of it: "10" of "10 April"."""
    if not piece.strip():
        return False
    try:
        x = float(piece)
        piece += f" {x:.12g} {x * 100:.10g}%"
    except ValueError:
        pass
    return _holds(piece, value) or bool(re.search(r"(?<!\w)" + re.escape(_plain(piece).strip()) + r"(?!\w)", _plain(value)))


def closing(asked: str, final: str, found: list[Problem], done: list[str] = ()) -> str:
    """The reply as the person gets it: what is not so comes first, because the reply under it may say the opposite, then
    what was done, then one next step. A reply that only broke off, or work that went further than asked, keeps its place
    with the sentence after it."""
    if not found:
        return final
    lang = tongue(asked)
    kinds = {p.key.partition(":")[0] for p in found}
    lines = " ".join(p.line for p in found[:4])
    if kinds <= {"extra", "source"}:
        return f"{final.rstrip()}\n\n{lines} {say('undo', lang)}"
    if kinds == {"unread"}:
        return final.rstrip() + "\n\n" + lines
    if kinds == {"language"}:
        return f"{lines} {say('in your language', lang) if script(asked) in ('LATIN', 'ARABIC') else ''}".strip() + "\n\n" + final.strip()
    if done:
        lines += " " + say("done", lang, v=("، " if lang == "ar" else ", ").join(done[:5]))
    if "broken" in kinds:
        return final.rstrip() + f" \u2026\n\n{lines} {say('again', lang)}"
    return f"**{say('head', lang)}** {lines} {say('again', lang)}\n\n{final.strip()}"


# --------------------------------------------------------------------------------------------- more than was asked
_TOK = re.compile(r"\s+|\d+(?:[.,]\d{3})*(?:\.\d+)?%?|[^\W\d]+|[^\w\s]|\w")


def _rows(p: Path) -> dict[str, tuple[str, str]] | None:
    """A workbook as cell -> (what the row is called, the value)."""
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter
    wb = load_workbook(p, read_only=True)
    try:
        out = {}
        for ws in wb.worksheets[:20]:
            for r in ws.iter_rows(max_row=3000):
                name = next((str(c.value) for c in r if isinstance(c.value, str) and not c.value.startswith("=")), "")
                for c in r:
                    if c.value is not None:
                        at = f"{get_column_letter(c.column)}{c.row}"
                        out[at if len(wb.worksheets) == 1 else f"{ws.title}!{at}"] = (name, str(c.value))
        return out
    finally:
        wb.close()


class Piece(NamedTuple):
    """One thing that differs between two versions of a file."""
    where: str                                   # the line it stands in, or what the row of a workbook is called
    a: str                                       # what was there
    b: str                                       # what is there now
    at: tuple = ()                               # ("slide", 3), ("notes", 3), ("cell", "B2 (Rent)")
    was: str = ""                                # the same with the words around it, for a person
    now: str = ""

    def told(self, lang: str) -> str:
        a, b = ((x[:-1] if x.endswith(".") and not x.endswith("..") else x) for x in (self.was or self.a, self.now or self.b))
        return (say(self.at[0], lang, n=self.at[1]) if self.at else "") + say("is now" if a and b else "gone" if a else "new", lang, a=a, b=b)


def around(p: str, q: str, i: int = 0, end: int = 0) -> tuple[str, str]:
    """Two versions of a line, for a person: whole when they are short, else the words that differ with those next to
    them. i, end: where the difference starts, and how much is the same after it; found here when they are not given."""
    if max(len(p), len(q)) <= 70:
        return p.strip(), q.strip()
    if not i and not end:
        i = len(os.path.commonprefix([p, q]))
        end = min(len(os.path.commonprefix([p[::-1], q[::-1]])), len(p) - i, len(q) - i)
    lead, near = " ".join(p[:i].split(" ")[-4:]), " ".join(p[len(p) - end:].split(" ")[:4]) if end else ""
    return tuple(f"{lead}{x[i:len(x) - end][:90]}{near}".strip() for x in (p, q))


def pieces(old: Path, new: Path) -> list[Piece]:
    """(where, before, after) for each thing that differs between two versions of a file; [] when that cannot be told."""
    return _once("pieces", (old, new), lambda: _pieces(old, new))


def _placed(p: Path) -> tuple[list[str], list[tuple]] | None:
    """The lines of a file, and where each one stands."""
    if p.suffix.lower() == ".pptx":
        rows = [(x, at) for at, t in _deck(p) for x in t.splitlines()]
        return [x for x, _ in rows], [at for _, at in rows]
    t = _text(p)
    return None if t is None else (t.splitlines(), [()] * len(t.splitlines()))


def _pieces(old: Path, new: Path) -> list[Piece]:
    import difflib
    try:
        if old.suffix.lower() in (".xlsx", ".xlsm"):
            if max(old.stat().st_size, new.stat().st_size) > BOOK_CAP:
                return []
            a, b = _rows(old), _rows(new)
            out = []
            for k in dict.fromkeys([*a, *b]):
                name, x, y = (b.get(k) or a[k])[0], a.get(k, ("", ""))[1], b.get(k, ("", ""))[1]
                if x != y:
                    out.append(Piece(name, x, y, ("cell", f"{k} ({name[:40]})" if name and name not in (x, y) else k), x[:90], y[:90]))
            return out
        pa, pb = _placed(old), _placed(new)
        if pa is None or pb is None or sum(map(len, pa[0] + pb[0])) > 400_000:
            return []
        (la, wa), (lb, wb), out = pa, pb, []
        k = 0
        while k < min(len(la), len(lb)) and la[k] == lb[k]:
            k += 1
        la, lb, wa, wb, k = la[k:], lb[k:], wa[k:], wb[k:], 0
        while k < min(len(la), len(lb)) and la[-1 - k] == lb[-1 - k]:
            k += 1
        la, lb = la[:len(la) - k], lb[:len(lb) - k]
        if len(la) * len(lb) > 1_000_000 or sum(map(len, la)) > 60_000:       # too much to compare at the end of a turn
            return []
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, la, lb, autojunk=False).get_opcodes():
            if op == "equal":
                continue
            x, y = "\n".join(la[i1:i2]), "\n".join(lb[j1:j2])
            at = wb[j1] if j2 > j1 else wa[i1]
            if op != "replace" or i2 - i1 != j2 - j1 or len(x) > 4000:
                out.append(Piece(x[:80], x, y, at, *(" ".join(t.split())[:90] for t in (x, y))))
                continue
            for n, (p, q) in enumerate(zip(la[i1:i2], lb[j1:j2])):
                u, v = _TOK.findall(p), _TOK.findall(q)
                for o, a1, a2, b1, b2 in difflib.SequenceMatcher(None, u, v, autojunk=False).get_opcodes():
                    if o != "equal":
                        a, b, rest = "".join(u[a1:a2]), "".join(v[b1:b2]), "".join(u[a2:])
                        out.append(Piece(p[:80], a.strip(), b.strip(), wb[j1 + n], *around("".join(u[:a1]) + a + rest, "".join(u[:a1]) + b + rest, len("".join(u[:a1])), len(rest))))
        return [x for x in out if x.a.strip() or x.b.strip()]
    except Exception:  # noqa: BLE001 - a file that cannot be compared is not judged
        return []


# The line a document keeps about itself: it moves with the day, not with another figure.
_STAMP = re.compile(r"(?i)\b(?:version|v\d|updated?|modified|revised|revision|rev|date|page|as of|copyright|mis à jour)\b|\u00a9|إصدار|تاريخ|تحديث")


def _number(t: str) -> tuple[float, float] | None:
    m = _AMOUNT.fullmatch(_plain(t).strip())
    return _size(m) if m else None


def _follows(p: Piece, others: list[Piece]) -> bool:
    """The new figure is what the old one becomes when the others change: a total moves by the same amount, tax and net by
    the same share, growth and margin by the same share of one more or less, a part of a total by both. By arithmetic, so a
    total that was only altered is not taken for one that follows."""
    y0, y1 = _number(p.a), _number(p.b)
    if not y0 or not y1:
        return False
    (y0, e0), (y1, e1) = y0, y1
    xs = [(u[0], v[0]) for q in others[:12] for u, v in [(_number(q.a), _number(q.b))] if u and v and u[0] != v[0]]

    def is_(want: float, by: float = 1.0) -> bool:
        return abs(want - y1) <= max(e1, 0.5 if abs(y1) >= 100 and not e1 else 0) + by * e0 + 1e-9 * abs(y1)
    if xs and (is_(y0 + sum(b - a for a, b in xs)) or any(is_(y0 + s * (b - a)) for a, b in xs for s in (1, -1))):
        return True
    rs = [r for a, b in xs if a and b for r in (b / a, a / b)]
    return any(is_(y0 * r, r) or is_((1 + y0) * r - 1, r) or is_(1 - (1 - y0) * r, r) for r in rs + [r * t for r in rs[::2] for t in rs[1::2]] if r != 1)


_COMMON = {"the", "and", "for", "this", "that", "with", "from", "your", "have", "will", "been", "were", "than", "then", "they", "make", "change", "file"}
_FIGURE = re.compile(r"(?i)\d|\b(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|thirty|forty|fifty|hundred|thousand|million|billion|"
                     r"deux|trois|quatre|cinq|sept|huit|neuf|dix|onze|douze|vingt|trente|quarante|cinquante|cent|mille)\b|"
                     r"(?<!\w)(?:اثنان|اثنين|ثلاثة|أربعة|خمسة|ستة|سبعة|ثمانية|تسعة|عشرة|عشرون|عشرين|مئة|مائة|ألف|مليون|مليار)(?!\w)")


def unasked(asked: str, final: str, changed: list[tuple[str, Path, Path]]) -> list[Problem]:
    """What changed in the person's files beside what was asked for, and that the reply does not mention: a file the work was
    only made from, or a figure in another place than the one that was named. A fact for the person, with the place and the
    words from the comparison, never an instruction to the model: whether it belongs to the work is theirs to judge.
    changed: (name, the file before the turn, the file now)."""
    asked, final = own_words(asked), _CHECKED.sub("", str(final or ""))
    lang, out = tongue(asked), []
    values, said, figures = asked_values(asked), set(_words(asked + "\n" + final, 1)), _amounts(_plain(asked + "\n" + final))

    reply = set(_words(final, 1))

    def is_told(p, by=None):
        """A word or a figure of the change stands in the request or the reply."""
        return any(w in (by or said) for w in _words(f"{p.a} {p.b}")) or bool((_amounts(_plain(p.a)) | _amounts(_plain(p.b))) & figures)
    for name, old, new in changed[:6] if asked else []:
        ps, kind = pieces(old, new), "extra"
        if any(_in_piece(p.b, v) for p in ps for v in values):
            sheet = new.suffix.lower() in (".xlsx", ".xlsm")
            mine = set() if sheet else {p.where for p in ps if any(_in_piece(p.b, v) for v in values)}      # the line that was asked for

            def odd(p):
                line = [w for w in _words(p.where, 3 if sheet else 4) if w not in _COMMON]
                return not any(_in_piece(p.b, v) for v in values) and bool(_FIGURE.search(p.a)) and p.where not in mine and not is_told(p) \
                    and not any(t.startswith(w) for w in line for t in said) \
                    and not (p.a.isdigit() and p.b.isdigit() and p.where.lstrip().startswith(p.a)) \
                    and not _STAMP.search(p.where) and not _follows(p, [q for q in ps if q is not p])      # a list that is numbered anew
            found = [p for p in ps if odd(p)]
            found = found if len(found) <= 3 else []
        else:                                    # not the file that was asked for: only what it is made from is told
            named = [n for n, tool in named_files(asked) if Path(n).name.casefold() == name.casefold() and (
                tool or re.search(r"(?i)(?:\bof|\bout of|من)\s+(?:the |my )?[\"'\u201c]?" + re.escape(n), asked))]
            other = [n for n, _ in named_files(asked) if Path(n).name.casefold() != name.casefold()]
            found = [p for p in ps if not is_told(p, reply)] if named and other else []      # that the reply names the file does not say that it changed
            there = " ".join(_text(q) or "" for n in other for q in [_find(new.parent, n)] if q) if found else ""
            kind = "extra" if all(p.a and not p.b and p.a in there for p in found) else "source"       # "move the price from a.md to b.md"
        if found:
            what = list(dict.fromkeys(p.told(lang) for p in found))
            v = ("؛ " if lang == "ar" else " ; " if lang == "fr" else "; ").join(what[:3])
            out.append(Problem(f"{kind}:{name}" + (f":{found[0].a[:30]}" if kind == "extra" else ""),
                               say(kind, lang, f=name, v=say("more", lang, v=v, n=len(what) - 3) if len(what) > 3 else v), ""))
    return out[:3]
