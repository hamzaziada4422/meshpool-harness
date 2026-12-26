"""What a turn did to the files, said to the person as facts, whatever model wrote the reply above them.

A weak model says "I changed letter.md" after changing nothing, does the first of two changes and calls it done, changes a third
thing nobody spoke of, or saves an empty file. The app does not guess what was meant and passes no verdict on a reply. It knows what
every file held before the turn and what it holds now, and says that in a line or two: what changed, what is new and how
much is in it, what is empty or does not open, and that no file was changed when a file was what the message was about. Each
sentence is true on its own, so it can stand under a right reply as well as under a wrong one. What was asked for is on the job sheet
(engines/review/job.py); only an open line there sends work back (agent/intent.py). Nothing here calls a model or raises.
"""
from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path

from meshpool_harness.agent import content as C

SEP = "\u200b"
# a person's own documents. The Code tab shows the changes of a program itself
DOCS = (".xlsx", ".xlsm", ".xls", ".csv", ".tsv", ".ods", ".docx", ".doc", ".odt", ".pptx", ".ppt", ".odp", ".pdf", ".txt", ".rtf", ".md")
_NAME = re.compile(r"[\w()\-.]{1,120}\.(?:" + "|".join(x[1:] for x in DOCS) + r")\b", re.I)


# Every sentence for the person: English, French, Arabic.
_SAY = {
    "changed": ("Changed in {f}: {v}.", "Modifié dans {f} : {v}.", "تغيّر في {f}: {v}."),
    "rest": ("The rest of the text was not changed.", "Le reste du texte n\u2019a pas été modifié.", "لم يتغير باقي النص."),
    "changed file": ("{f} was changed.", "{f} a été modifié.", "تغيّر {f}."),
    "same": ("{f} was saved again with the same text.", "{f} a été enregistré de nouveau avec le même texte.", "حُفظ {f} من جديد بنفس النص."),
    "extra": ("{f} was also changed, which is not on the list of what you asked for: {v}. Undo takes back everything from this turn.",
              "{f} a aussi été modifié, ce qui n\u2019est pas dans la liste de vos demandes : {v}. Le bouton Undo annule tout ce qui a été fait pour cette demande.",
              "تغيّر {f} أيضًا وهو ليس في قائمة ما طلبته: {v}. زر التراجع يعيد كل ما تغيّر في هذا الطلب."),
    "new": ("New: {v}.", "Nouveau : {v}.", "جديد: {v}."),
    "copy": ("{f} has the same text as {v}.", "{f} a le même texte que {v}.", "نص {f} هو نفس نص {v}."),
    "short": ("{f} has {n} words.", "{f} contient {n} mots.", "عدد كلمات {f}: {n}."),
    "empty": ("{f} is empty.", "{f} est vide.", "{f} فارغ."),
    "shut": ("{f} cannot be opened.", "{f} ne peut pas être ouvert.", "لا يمكن فتح {f}."),
    "gone": ("{f} is not there any more.", "{f} n\u2019existe plus.", "لم يعد {f} موجودًا."),
    "nothing": ("No file was changed.", "Aucun fichier n\u2019a été modifié.", "لم يتغير أي ملف."),
    "kept": ("{f} was not changed.", "{f} n\u2019a pas été modifié.", "لم يتغير {f}."),
    "untouched": ("{f} has not been opened or changed.", "{f} n\u2019a été ni ouvert ni modifié.", "لم يُفتح {f} ولم يتغير."),
    "unread": ("{f} has not been opened for this answer.", "{f} n\u2019a pas été ouvert pour cette réponse.", "لم يُفتح {f} من أجل هذا الرد."),
    "language": ("The answer came in {v}, not in the language you wrote in. Write \u201cin English\u201d to get it again.",
                 "La réponse est dans une autre langue que la vôtre. Écrivez « en français » pour la recevoir de nouveau.",
                 "الرد بـ{v}، وأنت كتبت بالعربية. اكتب «بالعربية» وسأعيد الرد."),
    "broken": ("The answer broke off here, before it was finished.", "La réponse s\u2019est arrêtée ici, avant la fin.", "انقطع الرد هنا قبل أن يكتمل."),
    "is now": ("\u201c{a}\u201d is now \u201c{b}\u201d", "« {a} » est devenu « {b} »", "«{a}» أصبحت «{b}»"),
    "removed": ("\u201c{a}\u201d was removed", "« {a} » a été supprimé", "حُذفت «{a}»"),
    "added": ("\u201c{b}\u201d was added", "« {b} » a été ajouté", "أُضيفت «{b}»"),
    "slide": ("on slide {n} ", "diapositive {n}, ", "في الشريحة {n} "),
    "notes": ("in the notes of slide {n} ", "notes de la diapositive {n}, ", "في ملاحظات الشريحة {n} "),
    "cell": ("in {n} ", "en {n}, ", "في {n} "),
    "yours": ("Your change in {f} is not in the file: {v}.", "Votre modification de {f} n\u2019est pas dans le fichier : {v}.", "تعديلك في {f} ليس في الملف: {v}."),
    "saved": ("Your version is saved as {v}.", "Votre version est enregistrée sous {v}.", "نسختك محفوظة باسم {v}."),
    "had both": ("you wrote \u201c{a}\u201d, and it says \u201c{b}\u201d", "vous aviez écrit « {a} », et on lit « {b} »", "كتبتَ «{a}» والموجود «{b}»"),
    "had added": ("you had added \u201c{a}\u201d, and it is gone", "vous aviez ajouté « {a} », qui n\u2019y est plus", "أضفتَ «{a}» ولم تعد موجودة"),
    "had removed": ("you had taken out \u201c{b}\u201d, and it is back", "vous aviez retiré « {b} », qui est revenu", "حذفتَ «{b}» وعادت"),
    "more": ("{v}, and {n} more", "{v}, et {n} autres", "{v}، و{n} غيرها"),
    "comment": ("the comment: {t}", "le commentaire : {t}", "التعليق: {t}"),
    "format": ("the format {t} on: {x}", "le format {t} sur : {x}", "التنسيق {t} على: {x}"),
    "chart": ("chart, {x}: {t}", "graphique, {x} : {t}", "الرسم البياني، {x}: {t}"),
    "picture": ("a picture", "une image", "صورة"),
}


def say(key: str, lang: str, **k) -> str:
    return _SAY[key][{"fr": 1, "ar": 2}.get(lang, 0)].format(**k)


def joined(parts: list, lang: str, most: int = 4) -> str:
    parts = list(dict.fromkeys(parts))
    v = ("؛ " if lang == "ar" else " ; " if lang == "fr" else "; ").join(parts[:most])
    return say("more", lang, v=v, n=len(parts) - most) if len(parts) > most else v


def shown(kind: str, name: str, text: str, lang: str) -> str:
    """One piece of a file, in words a person can find it by."""
    text = text[:-1] if text.endswith(".") and not text.endswith("..") else text
    if kind in ("comment", "format", "chart", "picture"):
        return say(kind, lang, t=text, x=" ".join(name.split())[:60]) if text else ""
    return f"{name}: {text}" if kind == "cell" and name and text else text


def own_words(asked: str) -> str:
    """The person's words, without meshpool's notes and the text of attached files."""
    return str(asked or "").split(SEP)[0][:6000].strip()


def _words(t: str) -> list[str]:
    t = unicodedata.normalize("NFKD", t).casefold()
    return re.findall(r"[^\W\d_]+", "".join(c for c in t if not unicodedata.combining(c)))


def tongue(asked: str) -> str:
    """"ar", "fr" or "en": the language the person wrote in, of the ones the app can answer in itself."""
    from meshpool_harness.replytext import _SMALL
    asked = own_words(asked)
    if _arabic(asked):
        return "ar"
    text = _NAME.sub(" ", asked).lower()
    fr, en = (sum(w in _SMALL[k] for w in _words(text)) for k in ("French", "English"))
    return "fr" if fr > en or not en and any(c in "éèêàçùôîû" for c in text) else "en"      # "the résumé" is English


def _arabic(t: str) -> bool:
    """More Arabic words than Latin ones, names aside: "غيّر Acme إلى Globex في letter.md" is Arabic."""
    ws = C.tokens(_NAME.sub(" ", t))
    return sum("\u0600" <= w[0] <= "\u06ff" for w in ws) > sum("a" <= w[0] <= "z" for w in ws)


# ---------- what the turn did ---------------------------------------------------------------------------------------------------
def files_of(root) -> tuple[list[Path], bool]:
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


UNKNOWN = b"\0?"                                 # what a file held before the turn, when no copy is kept (Undo is off)


def _ext(p) -> str:
    return Path(p).suffix.lower()


def _state(p: Path, data: bytes | None) -> tuple[str, list | None]:
    """("empty", "shut" or "", the texts of the file, None when they cannot be read here)."""
    ext = _ext(p)
    if data is None:
        return "", None
    if not data.strip():
        return "empty", []
    if ext == ".pdf":
        return ("" if data[:1024].lstrip()[:4] == b"%PDF" else "shut"), None
    got = C.words(data, ext)
    if got is None:
        return ("shut" if ext in C.OFFICE and len(data) <= C.OFFICE_CAP else ""), None
    pictures = any(a.kind == "picture" for a in C.atoms(data, ext) or [])
    return ("empty" if not got and not pictures else ""), got


def told(e: C.Edit, lang: str) -> str:
    a, b = (shown(e.kind, e.name, t, lang) for t in C.around(e.was, e.now))
    if e.kind == "cell":
        a, b = (shown("line", "", t, lang) for t in C.around(e.was, e.now))
    at = say(e.at[0], lang, n=e.at[1]) if e.at else f"{e.name}: " if e.kind == "cell" and e.name else ""
    return at + say("is now" if a and b else "removed" if a else "added", lang, a=a, b=b)


def changes(old: bytes, new: bytes, ext: str) -> list | None:
    """What differs, the words first; how a changed line looks is not said beside it."""
    got = C.edits(C.atoms(old, ext), C.atoms(new, ext))
    if got is None:
        return None
    text = [e for e in got if e.kind != "format"]
    return text or got


def of_files(done: dict, final: str, lang: str, root, extra=(), known: str = "") -> list[str]:
    """The facts about the files a turn wrote. done: {path relative to the folder: (its bytes before, None for a new file, UNKNOWN when no copy was kept, its bytes now, or
    None when it is gone)}; extra: the paths that are on no line of the job sheet; known: what the app says of these files already."""
    root, out, new, twins, rest = Path(root), [], [], set(), False
    reply = final.casefold()
    for rel, (was, now) in done.items():
        p = Path(rel)
        if _ext(p) not in DOCS or " (your version" in p.name:
            continue
        if now is None:
            if was is not None:
                out.append(say("gone", lang, f=p.name))
            continue
        how, text = _state(p, now)
        if how:
            if p.name not in known:
                out.append(say(how, lang, f=p.name))
            continue
        if was is None:
            if p.name.casefold() not in reply:
                new.append(p.name)
            twin = next((q.name for q in files_of(root)[0] if _ext(q) == _ext(p) and q.name != p.name and q.name not in twins and q.stat().st_size < C.OFFICE_CAP
                         and C.words(q.read_bytes(), _ext(q)) == text), "") if text else ""
            n = sum(len(t.split()) for t in text or [])
            if twin:
                twins.add(p.name)
                out.append(say("copy", lang, f=p.name, v=twin))
            elif text and n < 20 and _ext(p) in (".docx", ".md", ".txt"):
                out.append(say("short", lang, f=p.name, n=n))
            continue
        if was == UNKNOWN:                                  # new or changed: nobody can say, so nothing is said
            continue
        got = changes(was, now, _ext(p))
        if got is None:
            out.append(say("changed file", lang, f=p.name))
        elif not got:
            out.append(say("same", lang, f=p.name))
        else:
            v = joined([told(e, lang) for e in got], lang)
            out.append(say("extra" if rel in extra else "changed", lang, f=p.name, v=v))
            rest = rest or rel not in extra
    if new:
        out.insert(0, say("new", lang, v=joined(new, lang, 6)))
    return out + ([say("rest", lang)] if rest else [])


def of_nothing(asked: str, final: str, root, seen: str, stepped: bool, quiet: bool, lang: str, tried=(), look: bool = False) -> list[str]:
    """No file was changed: said when a file is what the message is about, and never in a chat without files. seen: the calls and results of
    the chat and the files that came with a message; stepped: a file was opened in this turn; tried: the files a step set out to write. quiet: the
    job sheet wants no file. A message that ends in a question, or only wants something looked at (look), wants an answer: then only that a
    file it names was never opened."""
    says = [x for x in re.split(r"(?<=[.!?\u061f])\s+|\n+", final.strip()) if x.strip()]
    if not asked.strip() or all(x.rstrip(" *_)\"'").endswith(("?", "\u061f")) for x in says):
        return []                                # nobody's words are known, or it asks the person something: nothing to change yet
    if tried:
        return [say("kept", lang, f=n) for n in tried[:3]]
    here, all_seen = files_of(root)
    low, known, reply = asked.casefold(), seen.casefold(), final.casefold()
    names = [p.name for p in here if p.name.casefold() in low]
    shut = [n for n in names if n.casefold() not in known]
    if look or asked.rstrip(" *_)\"'").endswith(("?", "\u061f")):
        spoken = not stepped and any(n.casefold() in reply for n in names)       # "Could the price in letter.md go to 4,500?" "letter.md has it now"
        return [say("unread", lang, f=n) for n in shut[:2]] or ([say("nothing", lang)] if spoken else [])
    if quiet:
        return []
    if shut and not stepped:
        return [say("untouched", lang, f=n) for n in shut[:3]]
    if names:
        return [say("kept", lang, f=n) for n in names[:3]]
    absent = all_seen and any(not (Path(root) / n).exists() for n in _NAME.findall(asked))
    a, b = set(_words(asked)), set(_words(reply))
    spoken = any(w and w <= a and w <= b for p in here if _ext(p) in DOCS for w in [set(_words(p.stem))])
    return [say("nothing", lang)] if absent or stepped or spoken else []


# ---------- how the reply reads ----------------------------------------------------------------------------------------------------
_LANGUAGES = {"han": ("Chinese", "الصينية"), "kana": ("Japanese", "اليابانية"), "hangul": ("Korean", "الكورية"), "cyrillic": ("Russian or a related language", "الروسية"),
              "hebrew": ("Hebrew", "العبرية"), "devanagari": ("Hindi", "الهندية"), "greek": ("Greek", "اليونانية")}


def other_language(asked: str, final: str, lang: str) -> str:
    """The reply is written in signs the person did not use, and the request does not name that language."""
    from meshpool_harness.replytext import _main, scripts
    mine, its = (name if share >= 0.7 else "" for name, share in (_main(scripts(t[:12000]), 12) for t in (asked, final)))
    if not mine or its == mine or its not in _LANGUAGES:
        return ""
    names = [w[:5] for w in _words(" ".join(_LANGUAGES[its])) if len(w) > 4]
    return "" if any(x.startswith(tuple(names)) for x in _words(asked)) else \
        say("language", lang, v=_LANGUAGES[its][lang == "ar"])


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
