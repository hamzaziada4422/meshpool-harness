"""Did the turn do what was asked? The request against what is on the disk at the end, whatever model wrote the reply.

A weak model says "I changed letter.md" after changing nothing, does the first of two changes and calls it done, stops
in the middle of a sentence, answers about something else, or answers in Chinese. Each check here is a fact a program
can see, and each gives two sentences: `line`, true and plain, for the person; `told`, for the model, when the turn can
still go on. Nothing here calls a model, and nothing raises. A reply that owns up, or asks the person something, is left
alone: it is an answer. What a reply says about figures and sources is rightcheck's and honesty's, not this file's.
"""
from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

SEP = "\u200b"
_EXT = (r"docx?|xlsx?|xlsm|pptx?|pdf|md|txt|csv|tsv|html?|json|ya?ml|py|js|ts|tsx|jsx|css|sql|sh|ipynb|rtf|odt|ods|odp|svg|png|jpe?g|"
        r"zip|ics|vcf|srt|xml|toml|ini|log|tex")
_FILE = re.compile(r"[\"'\u201c\u2018\u00ab]([^\"'\u201d\u2019\u00bb\n]{1,120}\.(?:" + _EXT + r"))[\"'\u201d\u2019\u00bb]|([\w\u0600-\u06ff()\-./\\]+\.(?:" + _EXT + r"))\b", re.I)
_INSTRUMENT = re.compile(r"(?i)(?:\b(?:using|with|from|by|based on|like|per|according to|against|as in|see|read)|من|باستخدام|حسب)\s+(?:the |my |file )*[\"'\u201c]?$")
# A change asked for, where a sentence or a part of one starts: not "how do I change", not "do not change".
_LEAD = (r"(?:^|[.!?;:,\n]|\b(?:and|then|also)\b)\s*(?:(?:please|now|also|then|just|ok(?:ay)?|hi|hey|hello|kindly|(?:can|could|would|will) you(?: please)?|"
         r"i (?:want|need|would like|'d like) you to|you should|go ahead and|let's)[\s,]+)*(?:(?:in|on|inside|for|to) [^,\n]{1,120}?[,:]?\s+)?")
_CHANGE = re.compile(_LEAD + r"(?:change|edit|fix|correct|update|replace|rename|insert|remove|delete|adjust|increase|decrease|raise|lower|swap|"
                     r"set(?! (?:out|up|aside))|add(?! up\b)|put|highlight|sort|format)\b(?! (?:me|us)\b)", re.I)
_CHANGE_AR = re.compile(r"(?:^|[\s.،,و])(?:من فضلك |لو سمحت )?(?:غيّر|غير(?! ممكن)|عدّل|عدل|بدّل|بدل|استبدل|صحّح|صحح|صلّح|صلح|أضف|اضف|ضيف|احذف|إحذف|امسح|شيل|حدّث|حدث|خلّي|خلي)\s")
_MAKE = re.compile(_LEAD + r"(?:make|create|build|write|save|export|generate|produce|convert|turn|draft|prepare|give me|send me)\b", re.I)
_MAKE_AR = re.compile(r"(?:اعمل|إعمل|اكتب|أنشئ|انشئ|جهز|جهّز|حوّل|حول|احفظ|صدّر)\s")
_NEVER = re.compile(r"(?i)\b(?:do not|don't|dont|never|without)\s+(?:\w+ ){0,2}(?:change|edit|touch|update|replace|write)\b|لا ت|بدون ما")
_QUESTION = re.compile(r"(?i)^\s*(?:how|what|why|when|where|who|which|should|is|are|do|does|did|was|were|explain|tell me|show me how|كيف|ما|ماذا|لماذا|هل|متى|أين|إيه|ايه|ازاي)\b")
_HOW_TO = re.compile(r"(?i)\bhow (?:do|can|would|should|to|does)\b|كيف|ازاي|إزاي")
# The reply owns up, or hands the turn back.
_OWNS_UP = re.compile(
    r"(?i)\b(?:could(?:n't| not)|can(?:'t|not)|can not|unable|did(?:n't| not)|do(?:n't| not) (?:have|see|find)|was(?:n't| not)|were(?:n't| not)|has(?:n't| not)|"
    r"have(?:n't| not)|is(?:n't| not)|are(?:n't| not)|no (?:such|change|file)|not (?:found|possible|changed|made|done|yet)|nothing (?:to|was|has|changed)|"
    r"already|failed|stopped|instead|before i|would you like|do you want|shall i|should i|which one|let me know|please (?:send|share|confirm|tell|choose|approve))\b|"
    r"لم |لا يمكن|لا أستطيع|تعذر|تعذّر|ما قدرت|مش قادر|بالفعل|هل تريد|تحب ")
_CHECKED = re.compile(r"(?s)\n+(?:Checked|تم التحقق)\b[^\n]*(?:\n(?!\n)[^\n]*)*\s*$")          # the app's own line under a reply
_ASKS = re.compile(r"[?\u061f]\s*(?:[*_)\"']*\s*)$")


@dataclass(frozen=True)
class Problem:
    key: str
    line: str                                    # for the person: what is so, in their language
    told: str                                    # for the model, in English


def own_words(asked: str) -> str:
    """The person's words, without meshpool's notes and the text of attached files."""
    return str(asked or "").split(SEP)[0][:6000].strip()


_GO_ON = re.compile(r"(?i)^\s*(?:go ahead\b.{0,20}do not wait for me|(?:please )?(?:try|do it|once) again|again|retry|continue|go on|carry on|keep going|"
                    r"finish it|do the rest|in english|حاول (?:مرة أخرى|تاني|ثانية)|كمل|أكمل|اكمل|استمر|بالعربية?)\b[\s.!،,]*(?:please)?")


def goes_on(asked: str) -> bool:
    """A message that means the request before it: "try again", "continue"."""
    t = own_words(asked)
    return bool(_GO_ON.match(t)) and (len(t) < 60 or t.startswith("Go ahead, do not wait"))


def _arabic(t: str) -> bool:
    return len(re.findall(r"[\u0600-\u06ff]", t)) > len(re.findall(r"[A-Za-z]", re.sub(r"\S+\.\w{2,5}\b", "", t)))


def named_files(asked: str) -> list[tuple[str, bool]]:
    """(name, whether it is only what the work is done with: "from report.docx", "using rates.csv")."""
    out = []
    for m in _FILE.finditer(asked):
        n = (m[1] or m[2]).strip()
        if n and not re.match(r"(?i)https?:|www\.", n) and not re.search(r"(?i)https?://\S*$", asked[:m.start()]):
            out.append((n, bool(_INSTRUMENT.search(asked[:m.start()]))))
    return list(dict.fromkeys(out))


def _find(root: Path, name: str) -> Path | None:
    p = root / name.replace("\\", "/")
    try:
        if p.is_file():
            return p
        want = unicodedata.normalize("NFC", Path(name).name).casefold()
        return next((q for q in root.iterdir() if unicodedata.normalize("NFC", q.name).casefold() == want and q.is_file()), None)
    except (OSError, ValueError):
        return None


def _touched(p: Path, t0: float) -> bool:
    try:
        st = p.stat()
        return max(st.st_mtime, st.st_ctime) >= t0 - 0.05
    except OSError:
        return True


def _changed(root: Path, t0: float, turn_files=()) -> list[Path]:
    """Files of the project written since the turn began."""
    out = [Path(f) if os.path.isabs(str(f)) else root / str(f) for f in turn_files or ()]
    n = 0
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if not d.startswith(".") and d not in ("node_modules", "__pycache__", "venv")]
        for f in fn:
            n += 1
            if n > 4000:
                return out
            if not f.startswith(("~$", ".")) and _touched(Path(dp) / f, t0):
                out.append(Path(dp) / f)
    return list(dict.fromkeys(out))


# ------------------------------------------------------------------------------------------- asked values
_VALUE = re.compile(
    r"\b(?i:to|as|with|into)\s+(?:be\s+)?(?:[\"\u201c\u00ab]([^\"\u201d\u00bb\n]{1,160})[\"\u201d\u00bb]|'([^'\n]{2,160})'(?!\w)|"
    r"((?:[A-Z][\w&.\-]*|\d[\w.,%:/\-]*|[$\u20ac\u00a3]\s?\d[\d.,]*)(?:\s+(?:[A-Z][\w&\-]*|\d[\w.,%:/\-]*|of|de|per))*))|"
    r"(?:إلى|الى|لـ|بـ)\s*(?:[\"\u201c\u00ab]([^\"\u201d\u00bb\n]{1,160})[\"\u201d\u00bb]|(\d[\d.,%٪/]*))")


def asked_values(asked: str) -> list[str]:
    """The new words and figures a change must leave in the file: "to Globex", "to 10 April", 'to "Costs fell 9%"'."""
    out = []
    for m in _VALUE.finditer(asked):
        lead = asked[max(0, m.start() - 90):m.start()]
        clause = re.split(r"[!?;\n]|\.\s", lead)[-1]
        if not re.search(r"(?i)\b(?:change|replace|correct|update|set|rename|raise|lower|increase|decrease|edit)\b|غي|بد|عدل|عدّل|صح|خلي|خلّي", clause) \
                or re.search(r"(?i)\b(?:from|by)\s*$|\b(?:formats?|fonts?|typeface|colou?rs?|size|style|language|slide|page|column|row|sheet|line|folder|tab)\b(?! \d+ title)[^,;]{0,30}$", clause):
            continue
        v = next(g for g in m.groups() if g).strip().rstrip(".,;:")
        if v and not _FILE.fullmatch(v) and not re.fullmatch(r"(?i)(?:pdf|word|excel|powerpoint|arabic|english|french|german|spanish|usd|eur|egp|bold|italic|the)", v):
            out.append(v)
    return list(dict.fromkeys(out))[:8]


def _text(p: Path) -> str | None:
    """Everything a person can read in the file, notes and formulas too; None when it cannot be read here."""
    try:
        ext = p.suffix.lower()
        if p.stat().st_size > 8_000_000:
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
                                    out += [f"{v:g}", f"{v * 100:.10g}%", f"{v:,.10g}"]
                return "\n".join(out)
            finally:
                wb.close()
        if ext == ".pptx":
            from pptx import Presentation
            out = []

            def walk(shapes):
                for s in shapes:
                    if getattr(s, "shapes", None) is not None:
                        walk(s.shapes)
                    if s.has_text_frame:
                        out.append(s.text_frame.text)
                    if getattr(s, "has_table", False) and s.has_table:
                        out.extend(c.text for r in s.table.rows for c in r.cells)
                    if getattr(s, "has_chart", False) and s.has_chart:
                        return None
            for sl in Presentation(str(p)).slides:
                walk(sl.shapes)
                if sl.has_notes_slide and sl.notes_slide.notes_text_frame is not None:
                    out.append(sl.notes_slide.notes_text_frame.text)
            return "\n".join(out)
        from meshpool_harness import docread
        if ext in (".docx", ".pdf", ".rtf", ".odt"):
            t = docread.extract(p, max_chars=800_000)
            return t if ext != ".docx" or not re.search(r"(?i)^(?:error|could not)", t) else None
        if ext in (".doc", ".xls", ".ppt", ".zip", ".png", ".jpg", ".jpeg"):
            return None
        return docread.decode_text(p.read_bytes())
    except Exception:  # noqa: BLE001 - what cannot be read is not judged
        return None


def _plain(t: str) -> str:
    t = unicodedata.normalize("NFKC", t).translate(str.maketrans("\u2018\u2019\u201c\u201d\u2013\u2014\u00a0", "''\"\"-- "))
    return re.sub(r"\s+", " ", t).casefold()


def _holds(text: str, value: str) -> bool:
    t, v = (re.sub(r"(?<=\d),(?=\d{3})", "", _plain(x)) for x in (text, value))           # 4,200 and 4200
    if v in t:
        return True
    d = re.sub(r"[^\d.]", "", v)                          # 4,200 and 4200; 14% and 14 %
    return bool(d.strip(".")) and not re.search(r"[^\W\d_]{2,}", v) and re.search(r"(?<![\d.])" + re.escape(d) + r"(?![\d])", t.replace(",", "")) is not None \
        or bool(re.search(r"[a-z]", v)) and bool(re.search(r"\d", v)) and all(re.search(r"(?<!\w)" + re.escape(w[:3] if w.isalpha() else w), t) for w in v.split())


# --------------------------------------------------------------------------------------------- language, broken ends
def script(text: str) -> str:
    """The writing most letters of a text belong to: LATIN, ARABIC, CJK, CYRILLIC ..."""
    t = re.sub(r"```.*?(?:```|$)|`[^`]*`|https?://\S+|\S+\.\w{2,5}\b", " ", str(text or ""), flags=re.S)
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
_TONGUE = re.compile(r"(?i)\b(?:translat\w*|chinese|japanese|korean|russian|arabic|english|french|german|spanish|hebrew|hindi|greek|language)\b|"
                     r"ترجم|بال(?:عربي|إنجليزي|انجليزي|صيني|فرنسي|روسي)|لغة")
_OPEN_END = re.compile(r"(?i)(?:\b(?:the|a|an|to|of|and|or|is|are|was|were|will|with|for|in|on|at|by|from|that|this|my|your|its|be|i|as|but|because|if|"
                       r"then|which|has|have)|[,(\u060c]|(?<!\w)(?:في|من|إلى|الى|على|أن|و|ثم|أو|التي|الذي|هذا|هذه|هو|هي))\s*$")


def breaks_off(final: str) -> bool:
    """The reply ends in the middle of a sentence: on "the", "and", a comma or an open bracket."""
    t = re.sub(r"[*_`~]+$", "", str(final or "").strip())
    return bool(t) and "```" not in t[-400:] and bool(_OPEN_END.search(t))


# --------------------------------------------------------------------------------------------- the checks
def problems(asked: str, final: str, root, t0: float, turn_files=(), seen: str = "", finish: str | None = "stop") -> list[Problem]:
    """What the turn did not do, or did in a way the person cannot use. seen: the tool calls and results of the chat, to
    know whether a file was opened. [] when all is well, and when the reply says itself what is not done."""
    try:
        return _problems(own_words(asked), _CHECKED.sub("", str(final or "")).strip(), Path(root), t0, turn_files, seen)
    except Exception:  # noqa: BLE001 - a check never breaks a turn
        return []


def _problems(asked: str, final: str, root: Path, t0: float, turn_files, seen: str) -> list[Problem]:
    ar = _arabic(asked)
    out: list[Problem] = []
    mine, its = script(asked), script(final)
    if mine and its and mine != its and not _TONGUE.search(asked):
        name = _LANGUAGES.get(its, ("another language", "لغة أخرى"))
        out.append(Problem("language", f"الرد بـ{name[1]}، وأنت كتبت بالعربية." if ar else f"The answer came in {name[0]}, not in the language you wrote in.",
                           "Your reply is not in the language the user wrote in. Write it again in the user's language."))
    if breaks_off(final):
        out.append(Problem("broken", "انقطع الرد هنا قبل أن يكتمل." if ar else "The answer broke off here, before it was finished.",
                           "Your reply stopped in the middle of a sentence. Do the work and write the whole reply."))
    owns = not out and (_OWNS_UP.search(final) or _ASKS.search(final.strip()))
    if not asked or owns or _NEVER.search(asked):
        return out
    files = named_files(asked)
    wants = not _QUESTION.search(asked)
    change = wants and bool(_CHANGE.search(asked) or _CHANGE_AR.search(asked))
    make = wants and bool(_MAKE.search(asked) or _MAKE_AR.search(asked))
    have = [(n, p) for n, tool in files if not tool for p in [_find(root, n)] if p]
    lost = [n for n, tool in files if not tool and _find(root, n) is None]
    now = _changed(root, t0, turn_files) if files else []
    if change and have and not now:
        out += [Problem(f"unchanged:{n}", f"لم يتغير {n}." if ar else f"{n} was not changed.",
                        f"{n} was asked to be changed and has not changed on disk. Make the change now.") for n, _ in have[:3]]
    elif change and not make and have:
        texts = [t for t in (_text(p) for p in dict.fromkeys([p for _, p in have] + now[:6]) if p.is_file()) if t is not None]
        for v in asked_values(asked) if texts and len(texts) >= len(have) else []:
            if not any(_holds(t, v) for t in texts):
                where = have[0][0]
                out.append(Problem(f"value:{v}", f"«{v}» غير موجود في {where}." if ar else f"\u201c{v}\u201d is not in {where}.",
                                   f"The request asks for \"{v}\" in {where}, and it is not there. Make that change now."))
    if make and lost and not now:
        out += [Problem(f"unmade:{n}", f"لم يُنشأ {n}." if ar else f"{n} was not made.", f"{n} was asked for and does not exist. Make it now.") for n in lost[:3]]
    if not change and not make and files and not out and not now and not _HOW_TO.search(asked):
        opened = [n for n, _ in files if Path(n).name.casefold() in seen.casefold() or Path(n).name.casefold() in final.casefold()]
        shut = [n for n, _ in files if n not in opened and _find(root, n)]
        if shut and not opened:
            out.append(Problem(f"unread:{shut[0]}", f"لم يُفتح {shut[0]} من أجل هذا الرد." if ar else f"{shut[0]} was not opened for this answer.",
                               f"The question is about {shut[0]}, and you have not opened it. Read it and answer from it."))
    return out


def closing(asked: str, final: str, found: list[Problem], done: list[str] = ()) -> str:
    """The reply as the person gets it: what is not so comes first, because the reply under it may say the opposite, then
    what was done, then one next step. A reply that only broke off keeps its place, with the sentence after it."""
    if not found:
        return final
    ar = _arabic(own_words(asked))
    lines = " ".join(p.line for p in found[:4])
    if done and not all(p.key.startswith(("extra:", "source:", "language")) for p in found):
        lines += " " + (("تم تعديل: " if ar else "Changed: ") + "، ".join(done[:5]) if ar else "Changed: " + ", ".join(done[:5])) + "."
    if any(p.key == "language" for p in found) and len(found) == 1:
        step = "اكتب «بالعربية» وسأعيد الرد." if ar else "Write \u201cin English\u201d to get it again." if re.search(r"[a-z]", asked) else ""
        return f"{lines} {step}".strip() + "\n\n" + final.strip()
    if all(p.key.startswith(("extra:", "source:")) for p in found):               # the work is done, and more than that
        return final.rstrip() + "\n\n" + lines + (" يعيدها زر التراجع." if ar else " Undo puts it back.")
    step = "اكتب «حاول مرة أخرى» لإكمال الطلب." if ar else "Write \u201ctry again\u201d to have the rest done."
    if all(p.key in ("broken",) for p in found):
        return final.rstrip() + " \u2026\n\n" + f"{lines} {step}"
    if any(p.key == "broken" for p in found):
        return final.rstrip() + " \u2026\n\n" + f"{lines} {step}"
    head = "لم يكتمل الطلب." if ar else "Not finished."
    return f"**{head}** {lines} {step}\n\n{final.strip()}"


# --------------------------------------------------------------------------------------------- more than was asked
_BROAD = re.compile(r"(?i)\b(?:all|every\w*|each|any|whole|everywhere|improve|better|clean|tidy|polish|rewrite|reword|rephrase|translate|proofread|shorten|"
                    r"simplify|format|review|check|typos?|mistakes?|errors?|spelling|grammar|consistent|accordingly|where needed|as needed|recalculate|refresh|"
                    r"formal|by \d+(?:\.\d+)?\s*%|\w{3,}(?:er|ier) (?:and|in|to|for|than)|more \w+|less \w+)\b|كل|جميع|حسّ?ن|راجع|ترجم|اختصر|نسق|صياغة|الأخطاء")
_TOK = re.compile(r"\s+|\w+(?:[.,]\d+)*%?|[^\w\s]")


def _rows(p: Path) -> dict[str, tuple[str, str]] | None:
    """A workbook as cell -> (what the row is called, the value)."""
    from openpyxl import load_workbook
    wb = load_workbook(p)
    try:
        out = {}
        for ws in wb.worksheets[:20]:
            for r in ws.iter_rows(max_row=3000):
                name = next((str(c.value) for c in r if isinstance(c.value, str) and not c.value.startswith("=")), "")
                for c in r:
                    if c.value is not None:
                        out[f"{ws.title}!{c.coordinate}"] = (name, str(c.value))
        return out
    finally:
        wb.close()


def pieces(old: Path, new: Path) -> list[tuple[str, str, str]]:
    """(where, before, after) for each thing that differs between two versions of a file; [] when that cannot be told."""
    import difflib
    try:
        if old.suffix.lower() in (".xlsx", ".xlsm"):
            a, b = _rows(old), _rows(new)
            return [((b.get(k) or a[k])[0], a.get(k, ("", ""))[1], b.get(k, ("", ""))[1]) for k in dict.fromkeys([*a, *b]) if a.get(k, ("", ""))[1] != b.get(k, ("", ""))[1]]
        ta, tb = _text(old), _text(new)
        if ta is None or tb is None or len(ta) + len(tb) > 400_000:
            return []
        la, lb, out = ta.splitlines(), tb.splitlines(), []
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, la, lb, autojunk=False).get_opcodes():
            if op == "equal":
                continue
            x, y = "\n".join(la[i1:i2]), "\n".join(lb[j1:j2])
            if op != "replace" or i2 - i1 != j2 - j1 or len(x) > 4000:
                out.append((x[:80], x, y))
                continue
            for p, q in zip(la[i1:i2], lb[j1:j2]):
                u, v = _TOK.findall(p), _TOK.findall(q)
                out += [(p[:80], "".join(u[a1:a2]).strip(), "".join(v[b1:b2]).strip())
                        for o, a1, a2, b1, b2 in difflib.SequenceMatcher(None, u, v, autojunk=False).get_opcodes() if o != "equal"]
        return [x for x in out if x[1].strip() or x[2].strip()]
    except Exception:  # noqa: BLE001 - a file that cannot be compared is not judged
        return []


def unasked(asked: str, final: str, changed: list[tuple[str, Path, Path]]) -> list[Problem]:
    """Changes to the person's own files that nobody asked for and the reply does not mention. changed: (name, the file
    before the turn, the file now). Only for a request that says exactly what is to be changed: "make it friendlier" may
    change any word."""
    asked, final = own_words(asked), _CHECKED.sub("", str(final or ""))
    if not asked or _BROAD.search(asked):
        return []
    ar, out = _arabic(asked), []
    change = bool(_CHANGE.search(asked) or _CHANGE_AR.search(asked))
    told = _plain(asked + "\n" + final)
    values = asked_values(asked)
    for name, old, new in changed[:6]:
        ps = pieces(old, new)
        if not ps:
            continue
        if not change:
            named = [n for n, tool in named_files(asked) if Path(n).name.casefold() == name.casefold() and (
                tool or re.search(r"(?i)(?:\bof|\bout of|من)\s+(?:the |my )?[\"'\u201c]?" + re.escape(n), asked))]      # only what it is made from
            if named and name.casefold() not in _plain(re.sub(r"(?i)from\s+(?:slides?\s[^.]*?of\s+)?" + re.escape(name), "", final)):
                out.append(Problem(f"source:{name}", f"تغيّر {name} أيضًا." if ar else f"{name} was changed too, and you did not ask for that.",
                                   f"{name} was only the source, and it was changed. Put it back as it was."))
            continue
        if not values:
            continue
        def strange(p):
            where, a, b = p
            words = [w for w in re.findall(r"[^\W_]{2,}(?:[.,]\d+)*%?", _plain(f"{a} {b}")) if w not in ("the", "and", "for", "sum")]
            label = [w for w in re.findall(r"[^\W\d_]{3,}", _plain(where))] if new.suffix.lower() in (".xlsx", ".xlsm") else []
            return bool(words) and not any(w in told for w in words) and not any(w in told for w in label)
        odd = [p for p in ps if strange(p)]
        if odd and len(odd) <= 3 and len(odd) < len(ps) + 1:
            for where, a, b in odd:
                lab = f"{where}: " if new.suffix.lower() in (".xlsx", ".xlsm") and where else ""
                say = (f"\u201c{a[:60]}\u201d is now \u201c{b[:60]}\u201d" if a and b else f"\u201c{a[:60]}\u201d was removed" if a else f"\u201c{b[:60]}\u201d was added")
                say_ar = (f"«{a[:60]}» أصبحت «{b[:60]}»" if a and b else f"حُذفت «{a[:60]}»" if a else f"أضيفت «{b[:60]}»")
                out.append(Problem(f"extra:{name}:{a[:30]}", (f"تغيّر أيضًا في {name} دون طلب: {lab}{say_ar}." if ar else f"Also changed in {name}, not asked for: {lab}{say}."),
                                   f"In {name} you also changed \"{a[:80]}\" to \"{b[:80]}\", which the user did not ask for. Put that back as it was."))
    return out[:3]
