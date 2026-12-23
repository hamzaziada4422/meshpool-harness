"""What a reply about a file says to the person: what the file is, what in it they should know, and what they must fill in or
decide. meshpool's own checks are not part of it.

23 December 2026, real runs: in 11 of 12 finished runs that made an Office file the reply talked about meshpool's checks
("Check result", "13 of 15 checks pass", "X12", "[W2] The opening still doesn't state the decision", "MD check"). The tool
results and the notes to the model no longer carry such words (engines/forge/findings.py, office_finish.fix_message), and
what the app adds is problems(): a real problem, in the person's words and language. What a weak model writes anyway goes
here, once, on the finished reply:

- clean(): whole sentences, lines and lists about our checks go, and a path to the file becomes its name. A real problem
  said in such a sentence is kept without the code and the label. Anything that may be the person's own subject (a bank
  check, a QA checklist, a school test) is left letter for letter: when it is not certain, nothing is changed.
- settle(): when the last round only says what was repaired, or only complains, the reply of the round before stands, with
  what the last one adds that the person must know. A finished file is never replaced by a complaint.

The details of every check are under "Checked" in the turn's footer (checks.py). No model call here."""
from __future__ import annotations

import os
import re

_NAME = r"[^\s`*/\\\"'«»()<>|][^`*/\\\"'«»()<>|\n]{0,120}?\.(?:docx|pptx|xlsx|xlsm|pdf|csv)"
# ---------- what is ours for certain, whatever the chat is about -------------------------------------------------------
_SURE_CODE = r"\[(?:md:W\d{1,2}|[XP]\d{1,2}/[^\]\n]*)\]"
_CODE = r"\[(?:md:)?[WXP]\d{1,2}(?:/[^\]\n]*)?\]"                  # "[P1]" alone may be a priority of the person's own
_OURS = re.compile(
    r"\b(?:check_(?:document|workbook|deck)|view_output|measure_office_file|recalc_and_read|excel_audit|deck_check)\b"
    r"|" + _SURE_CODE + r"|\bmd:W\d{1,2}\b|\bMD(?:'s|’s)? (?:check|gate|standard|style guide|review|rubric)\b"
    r"|\bmeshpool(?:'s|’s)? (?:own |office |final |internal )*(?:checks?|checker|review|reviewer|validators?)\b"
    r"|\bOffice checks:|\bShall I keep polishing\b", re.I)
# ---------- what is ours when the chat is not about checks, tests or reviews of its own ---------------------------------
# (near the start of the sentence: "the memo explains that the check failed" is about something in the file)
_NEAR = r"^\W*(?:\w+\W+){0,2}?"
_LIKELY = re.compile(
    _NEAR + r"(?:\d+\s*(?:of|out of|/)\s*(?:the )?\d+ (?:\w+ ){0,2}checks?\b"
    r"|all (?:\d+ |of the |the )?(?:\w+ )?checks? (?:still |now |have )?(?:pass|passed|report|flag|fail|clear)"
    r"|(?:the|my|its|this|automated|workbook|document|formatting|validation) "
    r"(?:checker|checks?|validator|validation(?: step)?) (?:still |now |also |only |again )?(?:flag|report|pass|fail|say|list|"
    r"find|found|doesn['’]t recogni[sz]e|does not recogni[sz]e|is a warning|came back|comes back)"
    r"|(?:the|a separate|an independent) reviewer (?:also |still )?(?:found|flag|not|said|ask|could|want))"
    r"|^\W*(?:it|the \w+) (?:now )?pass(?:es)? (?:all|every|\d+)\b.{0,30}\bchecks?\b"
    r"|^.{0,40}\b(?:remains?|left|open): the checker\b"
    r"|\[[WX]\d{1,2}\]|\bsatisfy the checks?\b|\bautomated checks\b|^\W*(?:\w+\W+){0,2}check failures?\b"
    r"|\bThe review also found these\b|\b(?:presentation/)?hygiene (?:issue|item|finding|point)"
    r"|\bThe file works and is saved as it stands\b|\bThe smaller points above are not fixed\b"
    r"|(?:جميع|كل) الفحوص(?:ات)?|(?<!\w)الفحص (?:يبقى|لا يزال|ما زال|ما يزال)|\d+ من \d+ فحوص|اختفاء التحذير", re.I)
_LABEL = (r"(?:\*\*|__)?(?:(?:the )?(?:last|latest|final|current)(?: \w+)? checks?(?: results?| status)?"
          r"|(?:last |latest |final )?(?:check|checker|validation)(?: |-)results?|result of the (?:last|latest|final) check"
          r"|(?:MD|office|document|workbook|deck|meshpool(?:'s|’s)?(?: \w+)?) checks?"
          r"|(?:و)?(?:آخر|أحدث) نتيجة (?:لل?|ال)?فحص(?:[^\n:.،]{0,40})|(?:و)?نتيجة (?:آخر |أحدث )?(?:ال)?فحص(?:[^\n:.،]{0,40}))"
          r"(?: \([^)\n]{0,60}\))?(?:\*\*|__)?\s*[:：](?:\*\*|__)?")
_END = r"(?:(?![.!?؟][*\"”»')\]]*(?:\s|$))[^\n])*[.!?؟]?[*\"”»')\]]*"
_LABELLED = re.compile(r"(?P<lead>^|(?<=[.!?؟»”])\s+|[,،؛;]\s*(?:and )?)" + _LABEL
                       + r"\s*(?P<said>«[^»\n]*»\.?|“[^”\n]*”\.?|\"[^\"\n]*\"\.?|" + _END + ")", re.I)
_VERDICT = re.compile(r"(?i)\bopens (?:and|cleanly|correctly|with)\b|\breads (?:correctly|cleanly)\b|\bno (?:problems?|issues?|errors?)\b|"
                      r"\bchecks? (?:pass|fail)|\bwarning|\boverflow|\bclipp|\blaid out\b|\bformatting\b|يُ?فتح|مشاكل|مشكلات|فحوص تنجح")
_OPENS = re.compile(
    r"(?i)^(?:and )?(?:it|the (?:\w+ ){0,2}(?:file|document|workbook|deck|report|memo|letter|spreadsheet|presentation))"
    r"(?: file)? (?:still )?(?:(?:opens?|loads)(?: and reads?)?|checks out|is (?:already )?(?:saved and |on disk and )?(?:verified|valid|confirmed on disk))\b"
    r"|^(?:I(?:['’]ve| have)? )?(?:just )?(?:listed and |checked (?:that )?(?:the file|it) )opens?(?:ed)?\b"
    r"|^(?:و)?(?:تحققت|تأكدت|تم التحقق) من أن الملف يُ?فتح|^الملف يُ?فتح ويُ?قرأ")
_BUT = re.compile(r"(?i)\b(?:but|however|only|unless|must|except|until|if you|macros?|password|read-only)\b|لكن|إلا")
_SMALL = re.compile(r"(?i)^(?:both|these|this|they|that|it|the rest)\b.{0,80}\b(?:cosmetic|no figures? (?:is |are )?affected|"
                    r"style (?:only|points?)|formatting only|safe to leave)\b"
                    r"|^(?:this|these|it|they) (?:still )?(?:needs?|has|have) to be (?:moved|fixed|adjusted|changed|re-?written|restated|removed|added)\b")
_LOOKED = re.compile(r"(?i)^((?:[*_`]*))I (?:re)?(?:calculated|checked|opened|rendered|verified)\b[^:.\n]{0,80}\brendered (?:pages?|slides?|sheets?)\s*:\s*")
_LEFT = re.compile(r"(?i)^\W*(?:remaining|open|outstanding|one|still open)\b.{0,20}\b(?:issues?|points?|items?|findings?|failures?)\b"
                   r"|^\W*what (?:the user|you) can do|^\W*(?:ما يمكن (?:للمستخدم|لك)|ما كان يُ?حاول|المشكلة المتبقية|النقاط المتبقية)")
# ---------- the person's own subject: checks, tests, audits and reviews that are not ours --------------------------------
_SUBJECT = re.compile(
    r"(?i)\bcheck-?lists?\b|\bcheque|\bcheckers?\b|\b(?:bank|safety|quality|background|credit|health|site|vehicle|daily|weekly|"
    r"monthly|stock|right to work|reference|spot|fire|security|control|payroll|\w+ing|our|these|those|of|by|each|every|all|\d+) checks?\b"
    r"|\bchecks? (?:register|list|run|log|number|stubs?|payable|results?|in|for|of|paid)\b|\btests?\b|\btesting\b|\bexams?\b|\baudit"
    r"|\bQA\b|\bQC\b|\binspect|\breviewers?\b|\bpeer review|\bvalidation\b|\bcompliance\b"
    r"|فحص|فحوص|اختبار|امتحان|تدقيق|شيك|تفتيش|معاينة")
_REAL = re.compile(
    r"(?i)\b(?:does|do|did|will|would|may|can|could)(?:n['’]t| not|not) (?:\w+ )?(?:open|add up|balance|tie|match|be opened|recalculate|be recalculated)\b"
    r"|\bcorrupt|\bdamaged\b|#(?:REF|VALUE|DIV/0|NAME|N/A|NUM)|\b(?:shows?|has|have|with|are|is) (?:\w+ )?errors?(?: values?)?\b"
    r"|\b(?:totals?|sums?|figures?|numbers?|amounts?|dates?|balances?|names?)\b[^.;\n]{0,40}\b(?:wrong|incorrect)\b|\bwrong (?:total|figure|number|amount|date|name)"
    r"|\b(?:is|are|still|was) missing\b|\bmissing (?:the|an?|its|your|from)\b|\bplaceholders?\b"
    r"|(?:لا|لم|لن) يُ?فتح|تالف|(?:المجموع|الإجمالي|الرقم|التاريخ)[^.؛\n]{0,30}(?:خاطئ|خطأ|غير صحيح)|لا يتطابق|مفقود|ناقص|تعذّ?ر[^.\n]{0,20}(?:حساب|فتح)")
_NOT = re.compile(r"(?i)\b(?:no|not an?|without(?: any)?|rather than an?|zero|0|never)\b(?: \w+){0,2} (?:errors?(?: values?)?|wrong \w+|"
                  r"missing|placeholders?|problems?|issues?)\b|\bno (?:figures? )?(?:is |are )?affected\b")


def subject(ask: str = "", files=()) -> bool:
    """The chat is about checks, tests, audits or reviews of the person's own."""
    return bool(_SUBJECT.search(str(ask or "") + "\n" + "\n".join(os.path.basename(str(f)) for f in files or ())))


def _real(s: str) -> bool:
    return bool(_REAL.search(_NOT.sub(" ", s)))


def _cap(s: str) -> str:
    s = s.strip()
    return s[:1].upper() + s[1:] if s[:1].isascii() else s


def _kept(s: str) -> str:
    """What stays of a sentence about our checks: a real problem, without the code, the label and the tool ("" for none)."""
    if not _real(s):
        return ""
    t = re.sub(r"(?:\*\*)?" + _CODE + r"\s*|(?:\*\*)?\b[WXP]\d{1,2}\b\s*(?:[:\u2013\u2014-]\s*)", "", s)
    t = re.sub(r"\s*\([^()\n]*(?:check_\w+|md:W\d+)[^()\n]*\)", "", t)
    t = re.sub(r"^\W*" + _LABEL + r"\s*", "", t, flags=re.I)
    t = re.sub(r"(?i)^(?:meshpool(?:'s|’s)? (?:\w+ ){0,2}|the |`?check_\w+`? )(?:checks?|checker|review(?:er)?)?\s*(?:still |also )?"
               r"(?:says?|flags?|flagged|reports?|reported|found|finds)(?: that)?:?\s*", "", t).strip(" «»“”\"")
    if t.count("**") % 2:
        t = t.replace("**", "")
    if not t:
        return ""
    t = _cap(t)
    return t if t[-1:] in ".!?؟" else t + "."


# ---------- one line, one paragraph ----------------------------------------------------------------------------------------
_SPLIT = re.compile(r"(?<=[.!?؟])(?:[*\"”»')\]]*)(\s+)(?=\S)")
_BULLET = re.compile(r"^(\s*(?:[-*+•]|\d{1,2}[.)])\s+)(.*)$", re.S)


def _sentences(s: str) -> list[tuple[str, str]]:
    """[(sentence, the space after it)]: joined again they are s, letter for letter."""
    out, at = [], 0
    for m in _SPLIT.finditer(s):
        if re.search(r"(?i)(?:\b(?:e\.g|i\.e|no|mr|mrs|ms|dr|st|vs|approx)|^\W*\d{1,2})\.$", s[at:m.start()]):
            continue
        out.append((s[at:m.start(1)], m.group(1)))
        at = m.end(1)
    return out + ([(s[at:], "")] if s[at:] else [])


def _line(s: str, sure: bool) -> str:
    """One line without the parts about our checks. sure: only what is ours whatever the chat is about."""
    def label(m):
        said = m.group("said")
        opens = _OPENS.search(said.strip(" «»“”\"")) or re.search(r"(?i)\bopens and reads\b|يُ?فتح ويُ?قرأ", said)
        if not (_OURS.search(m.group(0)) or opens or (not re.search(r"(?i)\bplease\b", said) and not sure and (_VERDICT.search(said) or _real(said)))):
            return m.group(0)
        lead = m.group("lead")
        keep = _kept(m.group(0).lstrip(" ,،؛;"))
        if keep:
            return (". " if lead.strip() else lead) + keep
        return "." if lead.strip() else ""
    t = _LABELLED.sub(label, s)
    t = re.sub(r"\s*\([^()\n]*(?:check_(?:document|workbook|deck)|" + _CODE + r"|md:W\d)[^()\n]*\)", "", t)
    out, dropped = [], t != s
    for x, gap in _sentences(t):
        seen = _LOOKED.sub(r"\1", x)
        if seen != x:
            dropped, x = True, _cap(seen)
        bare = re.sub(r"[*_`]", "", x).strip()
        ours = bool(_OURS.search(bare))
        if not ours and not sure:
            ours = bool(_LIKELY.search(bare)) or bool(_OPENS.search(bare) and not _BUT.search(bare)) \
                or bool(dropped and _SMALL.search(bare))
        if ours:
            dropped, x = True, _kept(x)
            if not x:
                continue
        out.append(x + gap)
    if not dropped:
        return s
    return re.sub(r"[ \t]{2,}", " ", "".join(out)).strip()


def _block(lines: list[str], sure: bool) -> list[str]:
    """A paragraph or list, line by line. A list under a line about our checks goes with it."""
    head = next((i for i, ln in enumerate(lines) if _BULLET.match(ln)), len(lines))
    items = lines[head:]
    lead = " ".join(lines[:head])
    ours = lambda s: bool(_OURS.search(s) or (not sure and _LIKELY.search(s)))  # noqa: E731
    if items and lead and re.search(r"[:：]\W*$", lead) and (ours(lead) or (_LEFT.search(lead) and any(ours(i) for i in items))):
        kept = [m.group(1) + k for i in items if (m := _BULLET.match(i)) and (k := _kept(m.group(2)))]
        return kept
    out = []
    for ln in lines:
        if ln.lstrip().startswith("|"):
            out.append(ln)
            continue
        m = _BULLET.match(ln)
        pre, body = (m.group(1), m.group(2)) if m else ("", ln)
        new = _line(body, sure)
        if new == body:
            out.append(ln)
        elif new.strip(" *_`"):
            out.append(pre + new)
    if out and len(out) < len(lines) and all(re.search(r"[:：]\W*$", x) and not _BULLET.match(x) for x in out):
        return []                                         # an opening line whose list went
    return out


def _blocks(text: str) -> list[list[str]]:
    """The text as blocks of lines: paragraphs, and code blocks whole."""
    out, cur, fence = [], [], False
    for ln in text.split("\n"):
        mark = ln.lstrip().startswith(("```", "~~~"))
        if mark and not fence and cur:
            out.append(cur)
            cur = []
        if not ln.strip() and not fence:
            if cur:
                out.append(cur)
            cur = []
            continue
        cur.append(ln)
        if mark:
            fence = not fence
            if not fence:
                out.append(cur)
                cur = []
    return out + ([cur] if cur else [])


def clean(text: str, files=(), root: str = "", ask: str = "", code: bool = False) -> str:
    """The finished reply without talk about meshpool's own checks and without paths to the files it made. The same text,
    letter for letter, when there is none. files: what this turn made or changed ([]: only what is ours for certain goes, and
    the same in a Code chat, where checks and tests are the work itself)."""
    src = str(text or "")
    if not src.strip() or _asked_for(ask):
        return src
    sure = code or not files or subject(ask, files)
    blocks = _blocks(src)
    done, changed = [], False
    for i, b in enumerate(blocks):
        if b[0].lstrip().startswith(("```", "~~~")):
            new = [] if len(b) <= 8 and _OURS.search("\n".join(b)) else b
        else:
            new = _block(b, sure)
            nxt = blocks[i + 1] if i + 1 < len(blocks) else None
            whole = " ".join(b)
            if nxt and re.search(r"[:：]\W*$", whole) and _BULLET.match(nxt[0]) and not _BULLET.match(b[-1]):
                both = _block(b + nxt, sure)              # the line above a list stands apart from it
                if both != b + nxt and not any(x in both for x in b):
                    new, blocks[i + 1] = [], [x for x in both] or [""]
                    changed = True
            elif nxt and not new and nxt[0].lstrip().startswith("```") and re.search(r"[:：]\W*$", whole) and len(nxt) <= 8:
                blocks[i + 1] = [""]
        changed = changed or new != b
        if any(x.strip() for x in new):
            done.append("\n".join(new))
    out = "\n\n".join(done) if changed else src
    return _paths(out, files, root, ask)


def _asked_for(ask: str) -> bool:
    """The person asks about the checks or the tools themselves: every word of the answer is theirs."""
    a = str(ask or "").rsplit("\n", 1)[-1]
    return bool(_OURS.search(a) or re.search(
        r"(?i)^\W*(?:does|did|is|are|has|have|why|هل|لماذا)\b[^\n]*[?؟]\W*$|\b(?:which|what|did|does|have|any|why|how)\b[^.\n]{0,60}\b(?:checks?|checked|checker|reviewer)\b[^.\n]{0,60}\?"
        r"|(?:هل|ما|ماذا|كيف|لماذا)[^.\n]{0,40}(?:فحص|الفحوص|تحققت)", a))


# ---------- a path to the file is its name --------------------------------------------------------------------------------
def _paths(text: str, files, root: str, ask: str) -> str:
    """"saved at `/Work/Budget.xlsx`" is "saved as Budget.xlsx" and "in the folder `/Work`" goes: the file is on the card
    under the reply. Kept when the person asked where it is."""
    names = {os.path.basename(str(f)) for f in files or ()}
    if not names or "/" not in text or re.search(r"(?i)\bwhere (?:is|are|did|do|can|was|were)\b|\bpaths?\b|\b(?:which|what) (?:folder|directory)\b|أين|مسار|أي مجلد", str(ask or "")):
        return text
    base = os.path.basename(str(root or "").rstrip("/"))
    out = text
    for n in sorted(names, key=len, reverse=True):
        e = re.escape(n)
        full = r"(?:/[^`*\n\"'«»<>|]*?/|/)" + e
        same = r"([`*\"'«»“”_]*)" + e + r"([`*\"'«»“”_]*)"
        out = re.sub(same + r"\s*(?:\(?(?:is )?(?:saved )?(?:at|in|–|-)\s*)[`*]*" + full + r"[`*]*\)?", lambda m: m.group(0)[:m.end(2) - m.start()], out)
        out = re.sub(r"\bsaved at (?=[`*]*" + full + ")", "saved as ", out)
        out = re.sub(r"\bis at (?=[`*]*" + full + ")", "is ", out)
        out = re.sub(r"(?<![\w.~:/])(?<!\]\()" + full, lambda m, n=n: n, out)
        out = re.sub(r"(?m)([^\n]*" + e + r"[^\n]*?)[:：]?\n+[`*]*" + e + r"[`*]*\.?[ \t]*(?=\n|$)",
                     lambda m: m.group(1).rstrip() + ("" if m.group(1).rstrip()[-1:] in ".!?؟" else "."), out)
        out = re.sub(r"(" + e + r"[^.!?\n]*?): [`*]*" + e + r"[`*]*(?=[.\s]|$)", r"\1", out)
    if base:
        d = r"[`*]*(?:/[^`*\s\n]*)?/" + re.escape(base) + r"/?[`*]*"
        end = r"(?=[\s.,;:)،]|$)"
        out = re.sub(r"\s*\(" + d + r"\)", "", out)
        out = re.sub(r",?\s(?:in|at|to|under)\s(?:(?:the|your)\s)?(?:(?:project|work)\s)?(?:folder\s)?" + d + end, "", out)
        for n in names:
            out = re.sub(re.escape(n) + r"([`*\"'«»“”_]*) at" + r"(?=[.,;:\s]*$)", n + r"\1", out, flags=re.M)
    return out


# ---------- the reply of the good round stands -------------------------------------------------------------------------------
_SAVED = re.compile(r"(?i)\b(?:saved|on disk|unchanged in name|same (?:name|folder)|ready)\b.{0,160}$|^\W*done\W*$|^(?:.{0,30})(?:محفوظ|حفظت)")
_FIX = re.compile(r"(?i)^\W*(?:I(?:['’]ve| have)? )?(?:also )?(?:fixed|repaired|corrected|moved|reordered|re-?wrote|adjusted|cleaned|updated|changed|rebuilt)\b"
                  r"|\bnow (?:opens? with|says?|has|have|begins?|starts?|reads|follows|names?|leads?)\b|\bno longer\b|\bthe point raised\b"
                  r"|^(?:و)?(?:أعدت ترتيب|حدّ?ثت|أصلحت|عدّ?لت|صحّ?حت|نقلت)|تفتتح الآن|صار(?:ت)? ")
_NEED = re.compile(
    r"(?i)\b(?:replace|fill in|add your|you (?:will |still )?need to|before (?:you )?(?:send|present|use|it goes|the)\w*|please|missing|"
    r"(?:was|were|is)(?:n['’]t| not) (?:supplied|given|provided)|(?:don['’]t|do not) have|placeholders?|bracket\w*|adjust them|please confirm|assum\w+|"
    r"estimates?|quotes on|rather than the|could(?:n['’]t| not)|unable|approximate|to be aware|worth noting|to flag|should know|"
    r"let me know|if your|if you want|if that isn['’]t|decide|instead of)\b"
    r"|راجع|تُراجع|لتملأ|املأ|أكمل|تعذّ?ر|تقريبي|افتراض|قبل الإرسال|يبقى (?:منك|عليك)|لم تذكر|أقواس|أخبرني")
_WORD = re.compile(r"[\w£$€%]{4,}")


def _words(text: str) -> set:
    """The words of a text by their stems: an Arabic one without the letters joined in front of it."""
    return {re.sub(r"^[وف]?(?:ال|لل|بال|[بل])?(?=\w{3})", "", w)[:6] for w in _WORD.findall(str(text).lower())}


def _units(text: str) -> list[str]:
    """The sentences of a reply; a line with its list, and a code block, are one each."""
    out, blocks = [], _blocks(text)
    i = 0
    while i < len(blocks):
        b = blocks[i]
        t = "\n".join(b)
        if b[0].lstrip().startswith("```") or any(_BULLET.match(x) for x in b) or any(x.lstrip().startswith("|") for x in b):
            out.append(t)
        elif re.search(r"[:：]\W*$", t) and i + 1 < len(blocks):
            i += 1
            out.append(t + "\n\n" + "\n".join(blocks[i]))
        else:
            out += [x.strip() for x, _ in _sentences(t)]
        i += 1
    return [x for x in out if x]


def _tells(text: str, last: bool = False) -> int:
    """How much a reply says about what is in the file: characters that are not where it is or what was repaired. last: nor
    what is needed of the person, which settle() carries over by itself."""
    return sum(len(u) for u in _units(text) if not (_SAVED.search(u) and len(u) < 200) and not _FIX.search(u)
               and not (last and _NEED.search(u)))


def _repeats(s: str, text: str) -> bool:
    a, b = _words(s), _words(text)
    return bool(a) and len(a & b) >= 0.6 * len(a)


def settle(final: str, drafts=(), files=(), root: str = "", ask: str = "", code: bool = False) -> str:
    """The reply the person gets: the last one, cleaned; or, when the last one only repairs, repeats or complains, the reply
    of the last round that told them about the file, with what the last one adds that they must know."""
    if not str(final or "").strip():
        return str(final or "")
    end = clean(final, files, root, ask, code)
    if not files:
        return end
    said = [clean(x, files, root, ask, code).strip() for x in drafts or ()]
    said = [d for d in said if _tells(d, True) >= 40] or [d for d in said if _tells(d) >= 40]
    base = said[-1] if said and _tells(end, True) < max(80, 0.4 * _tells(said[-1], True)) else ""
    if said and not base and not any(_FIX.search(u) for u in _units(end)):       # the same said again, and a warning left out
        full = max(said, key=len)
        if _repeats(end, full) and any(_NEED.search(u) and not _repeats(u, end) for u in _units(full)):
            base = full
    if not base:
        return end if end.strip() else ready(files, ask)
    more = [u for u in _units(end) if _NEED.search(u) and not _repeats(u, base)]
    return "\n\n".join([base] + (["\n\n".join(more) if any("\n" in u for u in more) else " ".join(more)] if more else []))


# ---------- what the app says itself ------------------------------------------------------------------------------------------
def language(texts) -> str:
    """"ar" when the person writes in Arabic, else "en"."""
    from meshpool_harness.replytext import scripts
    w = scripts(texts if isinstance(texts, str) else "\n".join(str(t or "") for t in list(texts or [])[-4:]))
    return "ar" if w.get("arabic", 0) > w.get("latin", 0) else "en"


def ready(files, ask: str = "") -> str:
    """A finished file with no words of its own to go with it."""
    names = list(dict.fromkeys(os.path.basename(str(f)) for f in files or ()))[:3]
    if language(ask) == "ar":
        return (f"الملف «{names[0]}» جاهز." if len(names) == 1 else "الملفات جاهزة: " + "، ".join(f"«{n}»" for n in names) + ".") if names else ""
    return (f"{names[0]} is ready." if len(names) == 1 else "The files are ready: " + ", ".join(names) + ".") if names else ""


# The failures that are a real problem for the person who uses the file, by rule. Every other one (a heading, a colour, a
# frozen row, where the answer stands) is under "Checked" in the footer only.
_SAY = {
    "opens": ("{f} may not open properly in Office. Open it before you send it.",
              "قد لا يُفتح الملف «{f}» بشكل سليم في Office. افتحه قبل إرساله."),
    "total": ("A total in {f} does not add up. Correct it before you use the file.",
              "يوجد مجموع غير صحيح في «{f}». صحّحه قبل استخدام الملف."),
    "errors": ("Some cells in {f} show an error instead of a number. Do not rely on its figures yet.",
               "بعض الخلايا في «{f}» تعرض خطأ بدل الرقم. لا تعتمد على أرقامه بعد."),
    "balance": ("The balance sheet in {f} does not balance.", "الميزانية العمومية في «{f}» غير متوازنة."),
    "loop": ("A formula in {f} refers back to itself, so its result may be wrong.",
             "توجد معادلة في «{f}» تشير إلى نفسها، وقد تكون نتيجتها خاطئة."),
    "false": ("Some figures in {f} do not agree with each other. Look at them before you use the file.",
              "بعض الأرقام في «{f}» لا تتفق مع بعضها. راجعها قبل استخدام الملف."),
    "links": ("{f} takes figures from other workbooks, so they may be missing on another computer.",
              "يأخذ الملف «{f}» أرقامًا من ملفات أخرى، وقد لا تظهر على جهاز آخر."),
    "blank": ("Some text in {f} still has to be filled in.", "ما زال في «{f}» نص يحتاج إلى أن تكمله."),
    "part": ("A part of {f} is still missing or empty.", "ما زال جزء من «{f}» ناقصًا أو فارغًا."),
    "two": ("The same figure is given with two different values in {f}.", "الرقم نفسه مذكور بقيمتين مختلفتين في «{f}»."),
    "text": ("Some text on the slides of {f} runs past its box.", "بعض النصوص في شرائح «{f}» تتجاوز إطارها."),
    "chart": ("A chart in {f} and the text beside it do not agree.", "يوجد رسم بياني في «{f}» لا يتفق مع النص المجاور له."),
    "value": ("The valuation in {f} is not settled yet: an assumption behind it still needs your decision.",
              "التقييم في «{f}» غير نهائي بعد: ما زال أحد افتراضاته يحتاج إلى قرارك."),
    "why": ("An assumption in {f} was changed and no reason is given for it.", "تغيّر أحد الافتراضات في «{f}» دون ذكر السبب."),
    "settle": ("Something in {f} is still missing or does not agree. Read it through before you send it.",
               "ما زال في «{f}» شيء ناقص أو غير متسق. اقرأه قبل إرساله."),
    "calc": ("I could not recalculate the figures in {f} on this computer. Open it in Excel and look at the totals before you use it.",
             "تعذّر عليّ إعادة حساب الأرقام في «{f}» على هذا الجهاز. افتحه في Excel وراجع المجاميع قبل استخدامه."),
    "seen": ("I could not look at how {f} turned out on this computer. Look through it before you send it.",
             "تعذّر عليّ رؤية شكل «{f}» على هذا الجهاز. ألقِ نظرة عليه قبل إرساله."),
}
_BY_RULE = {"X0": "opens", "X3": "balance", "X4": "total", "X5": "errors", "X6": "loop", "X7": "total", "X13": "links", "X14": "total",
            "P0": "opens", "P1": "seen", "P5": "text", "P14": "chart", "P22": "chart", "md:W6": "two", "md:W7": "total", "md:W14": "part",
            "md:W16": "part", "sheets:error_literal": "errors", "sheets:formula_no_value": "errors", "dcf:assumption_unexplained": "why",
            **dict.fromkeys(("opens", "zip", "xml_syntax", "schema", "content_type", "broken_relationship", "duplicate_shape_id",
                             "slide_ids", "table_grid", "office_value"), "opens")}
_UNSETTLED = re.compile(r"(?i)\b(?:missing|never (?:gives?|says?|names?|states?)|not (?:given|stated|supplied|named)|contradict|inconsisten|"
                        r"does(?:n['’]t| not) (?:match|agree|add up|give|say|name)|wrong|incorrect|placeholder|to an address|left blank)\b")


def _kind(rule: str, message: str) -> str:
    if rule in _BY_RULE:
        return "" if rule == "X4" and re.search(r"(?i)unsourced|historical", message) else _BY_RULE[rule]
    if rule == "X12":
        return "false" if re.search(r"integrity checks are FALSE", message) else ""
    if rule == "md:W3":
        return "errors" if re.search(r"#(?:REF|DIV|VALUE|NAME|N/A)", message) else "blank" if message.startswith("Placeholder") else ""
    if rule == "md:W4":
        return "part" if "is empty" in message else ""
    if rule == "md:review":
        return "settle" if _UNSETTLED.search(message) else ""
    if rule.startswith("dcf:"):
        from meshpool_harness.agent.review_loop import stage_of
        return "value" if stage_of(rule) == "substance" else "errors" if rule == "dcf:errors" else ""
    if rule.startswith("sheets:"):
        return "false" if re.search(r"(?i)\bdoes not (?:tie|balance|match)|\bdiffers?\b|\bdisagree", message) else ""
    return ""


def problems(report: dict, lang: str = "en", said: str = "") -> str:
    """The real problems left in the files of a turn, one plain sentence each, in the person's language ("" for none).
    said: the reply; what it says already is not said again."""
    out, i = [], 1 if lang == "ar" else 0
    for f in (report or {}).get("files") or []:
        name = os.path.basename(str(f.get("file") or ""))
        kinds = [_kind(str(x.get("rule") or ""), str(x.get("message") or "")) for x in f.get("fails") or [] if x.get("scope", "content") == "content"]
        for u in list(f.get("unchecked") or []) + ([f["error"]] if f.get("error") else []):
            kinds.append("calc" if re.search(r"(?i)recalcul|formula|values", str(u)) else "seen")
        for k in dict.fromkeys(k for k in kinds if k):
            if k == "calc" and re.search(r"(?i)\bnot (?:be )?recalculat|n['’]t (?:be )?recalculat|تعذّ?ر[^.\n]{0,20}حساب", said):
                continue
            line = _SAY[k][i].format(f=name)
            if line not in said:
                out.append(line)
    return " ".join(out[:4])
