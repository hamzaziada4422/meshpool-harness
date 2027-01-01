"""What a reply about a file says to the person: what the file is, what in it they should know, and what they must fill in or
decide. meshpool's own checks are not part of it.

23 December 2026, real runs: in 11 of 12 finished runs that made an Office file the reply talked about meshpool's checks
("Check result", "13 of 15 checks pass", "X12", "[W2] The opening still doesn't state the decision", "MD check"). The tool
results and the notes to the model no longer carry such words (engines/forge/findings.py, office_finish.fix_message), and
what the app adds is problems(): a real problem, in the person's words and language. What is only unusual in a workbook is no
sentence of the reply: questions() gives it to the line of checks under it. What a weak model writes anyway goes here, once, on
the finished reply:

- clean(): whole sentences, lines and lists about our checks go, and a path to the file becomes its name. A real problem
  said in such a sentence is kept without the code and the label. Anything that may be the person's own subject (a bank
  check, a QA checklist, a school test) is left letter for letter: when it is not certain, nothing is changed.
- settle(): when the last round only says what was repaired, or only complains, the reply of the round before stands, with
  what the last one adds that the person must know. A finished file is never replaced by a complaint.

The details of every check are under "Checked" in the turn's footer (checks.py). No model call here."""
from __future__ import annotations

import math
import os
import re

# ---------- when is a sentence about our checks? ---------------------------------------------------------------------------
# Two things are needed: it speaks of a check in one of the ways below (_mark), and every other word in it is a word one
# checks a file with (_WORDS). One word of something else (a row, a lift, a decision, "30 days") and it tells the person
# something: then it stays. A lead such as "The checker says that" goes from it when what follows is about the file.
_CODE = r"\[(?:md:)?[WXP]\d{1,2}(?:/[^\]\n]*)?\]"
_TOOL = r"`?\b(?:check_(?:document|workbook|deck)|view_output|measure_office_file|recalc_and_read|excel_audit|deck_check)\b`?"
_MINE = r"(?:\bmeshpool(?:'s|’s)? (?:own |office |final |internal )*(?:checks?|checker|review|reviewer|validators?)\b|(?<!\w)فحص meshpool\b)"
# ours for certain, whatever the chat is about
_OURS = re.compile(_TOOL + r"|\[(?:md:W\d{1,2}|[XP]\d{1,2}/(?:content|renderer))\]|\bmd:W\d{1,2}\b|" + _MINE + r"|\bShall I keep polishing\b", re.I)
_N_OF_M = r"\d+\s*(?:of|out of|/)\s*(?:the )?\d+"
_LABEL = (r"(?:\*\*|__)?(?:(?:the )?(?:last|latest|final|current)(?: \w+)? checks?(?: results?| status)?"
          r"|(?:last |latest |final )?(?:check|checker|validation)(?: |-)results?|result of the (?:last|latest|final) check"
          r"|(?:MD|office|document|workbook|deck|meshpool(?:'s|’s)?(?: \w+)?) checks?"
          r"|(?:و)?(?:آخر|أحدث) نتيجة (?:لل?|ال)?فحص(?:[^\n:.،]{0,40})|(?:و)?نتيجة (?:آخر |أحدث )?(?:ال)?فحص(?:[^\n:.،]{0,40}))"
          r"(?: \([^)\n]{0,60}\))?(?:\*\*|__)?\s*[:：](?:\*\*|__)?")
_OPENS = re.compile(
    r"(?i)\b(?:it|file|document|workbook|deck|report|memo|letter|spreadsheet|presentation) (?:still |now )?(?:(?:opens?|loads) (?:and (?:reads?|recalculates?)|"
    r"cleanly|correctly|properly|fine|successfully|without|with no)|checks out|is (?:already )?(?:saved and )?confirmed on disk)\b|\b(?:listed|checked) and opened (?:it|the file)\b|\bopens and reads\b|\bfile is (?:already )?(?:on disk and )?(?:valid|verified)\b"
    r"|الملف يُ?فتح")
_LIKELY = re.compile(
    r"(?i)" + _N_OF_M + r" (?:\w+ ){0,2}checks?\b|^\W*" + _LABEL + r"|\ball (?:\d+ |of the |the )?(?:\w+ )?checks? (?:still |now |have )?(?:pass|report|flag|fail|clear)"
    r"|\b(?:the|my|its|this|automated|quality|formatting|validation|two|three|some|remaining|requested) (?:\w+ )?(?:checker|checks?|validator|validation(?: step)?) "
    r"(?:still |now |also |only |again )?(?:flag|report|pass|fail|say|list|find|found|doesn|does not|is|are|came|comes)"
    r"|\b(?:a separate|an independent) reviewer\b|\bpass(?:es|ed)? (?:the )?(?:validation|all|every|\d+)\b|\bran (?:the |all |my )?(?:\w+ )?checks?\b"
    r"|\bsatisfy the checks?\b|\bautomated checks\b|\bcheck failures?\b|\bhygiene (?:issue|item|finding|point)"
    r"|\bMD (?:check|gate|standard|style guide|rubric)\b|\brule [WXP]\d{1,2}\b|^\W*[WX]\d{1,2} (?:still |now )?(?:pass|fail)(?:es|ed|s)?\b"
    r"|(?:جميع|كل) الفحوص|الفحص (?:يبقى|لا يزال|ما زال|ما يزال)|\d+ من (?:أصل )?\d+ فح|اختفاء التحذير|(?:اجتاز|نجحت?)\w* .{0,20}فح")
_WORDS = set("""the a an and or but it its is are was were be been has have had as of to in on at by for from with this that these those there
all both each every some any other no not none nothing neither nor only also still now again already just so than rather which i we you if then
one two three four five yes done themselves itself while aren't weren't haven't hasn't hadn't i've it's that's they're
check checks checked checker checking validation validate validated validator verify verified confirm confirmed review reviewer independent separate
run ran rerun pass passes passed passing fail fails failed failing failure failures report reports reported reporting result results reading
last latest final current previous earlier same message warning warnings note flag flags flagged finding findings issue issues problem problems
error errors find found recognise recognize come comes came back clean cleanly correct correctly properly fine good successfully valid
open opens opened load loads read reads readable saved disk file document workbook deck memo report letter spreadsheet presentation word excel
powerpoint office meshpool meshpool's md rubric standard standards rule rules gate automated tool tools step requested available unavailable environment
is isn't can can't could couldn't cannot wasn't didn't doesn't does did don't do remain remains remaining item items point points small smaller
addressed wish fixed shows show says say lists list master flag true false
format formatting formatting-recognition style styled styling cosmetic colour colours color colors coloured colored tinted link links cross-sheet
standard cell cells tab tabs sheet sheets input inputs calculated assumptions presentation hygiene content content-related numbers through listed score scores pane panes frozen heading
headings page pages a4 layout laid out check-cells i.e e.g keep polishing shall
و أو من في على إلى عن أن إن لا لم لن ما ولا كما هو هي هذا هذه كل جميع بعد قبل مرة أخرى غير دون بدون أي مع
فحص فحصا فحوص فحوصات تحقق تحققت تأكدت تم نتيجة آخر أحدث نجح نجحت تنجح اجتاز اجتازت بنجاح يبقى يزال تزال زال زالت
ملف مستند يفتح يقرأ ويقرأ بشكل صحيح صحيحا سليم سليما سليمة نص عربي يظهر يقع صفحة واحدة توجد يوجد مشكلات مشاكل مشكلة أخطاء خطأ
رسالة نفس نفسها يعيد تبلغ وردت أصل تشغيل يمكن تتغير""".split())
_BAD_WORDS = (r"errors?|warnings?|problems?|issues?|cut off|off the page|clipp\w+|overflow\w*|overlap\w*|runs? (?:off|past)|wrong(?: \w+)?|blank|empty|missing|"
              r"placeholders?|repair\w*")
_REAL = re.compile(
    r"(?i)\b(?:does|do|did|will|would|may|can|could|is|are)(?:n['’]t| not|not) (?:be )?(?:\w+ )?(?:open(?:ed)?|load(?:ed)?|readable|valid|read|add up|balance|tie|match|"
    r"recalculated?)\b|\bfail\w* to (?:open|load)\b|\bcorrupt|\bdamaged\b|#(?:REF|VALUE|DIV/0|NAME|N/A|NUM)"
    r"|\b(?:shows?|has|have|with|are|is|contains?) (?:\w+ )?errors?(?: values?| messages?)?\b"
    r"|\b(?:with|has|shows?|have) (?:an? |some )?(?:\w+ )?(?:warnings?|problems?)\b|\b(?:wrong|incorrect|missing|placeholders?|unreadable)\b"
    r"|\b(?:cut off|off the page|clipp\w+|overflow\w*|overlap\w*)\b|\brun\w* (?:off|past)\b"
    r"|(?:لا|لم|لن) يُ?(?:فتح|قرأ)|تالف|خاطئ|غير صحيح|لا يتطابق|مفقود|ناقص|فيها? أخطاء|(?:فيه|فيها|يعرض|تعرض) خطأ|تعذّ?ر")
_NOT = re.compile(r"(?i)\b(?:no|not an?|without(?: any)?|rather than an?|zero|0|never|nothing(?: is| was)?)\b(?: \w+){0,2}? (?:" + _BAD_WORDS + r")"
                  r"(?: values?)?(?:(?: or|,| and) (?:" + _BAD_WORDS + r"))*|\bno figures? (?:is |are )?affected\b"
                  r"|\b(?:errors?|problems?|issues?) (?:have been |were |are )?(?:all )?fixed\b|(?:لا|لم|ولا|ولم) تُ?وجد (?:أي )?(?:مشكلات|مشاكل|أخطاء)"
                  r"|(?:دون|بدون|بلا) (?:أي )?(?:مشكلات|مشاكل|أخطاء)")
# a small point of ours, in the words of its rule: where the answer stands in the text
_POINT = re.compile(r"(?i)\bopening\b[^.\n]{0,60}\b(?:states?|begins?|starts?|decision|conclusion|summary|paragraph|line)\b"
                    r"|\banswer (?:does|do)(?:n['’]t| not) come first\b|\bplace the (?:decision|answer)\b|\bfirst paragraph\b"
                    r"|الافتتاحي|الفقرة الأولى|لا تبدأ ب(?:القرار|الخلاصة)|أن يبدأ المستند")
# what a rule is about: "[W2] Legal" on a list of rooms is not ours, "[W2] The opening still ..." is
_ABOUT = {"W1": r"title|heading", "W2": r"opening|answer|conclusion|decision|القرار|الخلاصة|افتتاح", "W3": r"placeholder|error|marker|filler",
          "W4": r"heading|section", "W5": r"source", "W6": r"given as|value", "W7": r"total|shares?|sum", "W8": r"format", "W9": r"table|column",
          "W10": r"paragraph|words", "W11": r"empty paragraph", "W12": r"sentence", "W13": r"next step|recommendation", "W14": r"needs", "W15": r"date",
          "W16": r"refers|appendix|table|figure", "W19": r"evidence|claim", "X0": r"open|repair", "X1": r"typed|hard-?cod", "X2": r"typed|hard-?cod|inside",
          "X3": r"balance", "X4": r"source|total|tie|sum", "X5": r"error|formula|#(?:REF|DIV|VALUE|NAME|N/A|NUM)", "X6": r"circular|refers", "X7": r"output|total|recomput",
          "X8": r"pattern|formula", "X9": r"pasted|chart", "X10": r"styl|format|colou?r|pane|unit", "X11": r"changed", "X12": r"checks?|flag|integrity",
          "X13": r"link|macro", "X14": r"sign|cost"}
_OF_FILE = re.compile(r"(?i)\b(?:rows?|cells?|columns?|totals?|sums?|sheets?|slides?|pages?|charts?|formulas?|figures?|tables?|text|signature|headings?|"
                      r"placeholders?|paragraphs?|address|[A-Z]{1,2}\d{1,4})\b|#[A-Z]|المجموع|الإجمالي|الصف|الخلية|العمود|الجدول|الصفحة|الشريحة|النص|التوقيع|العنوان|الورقة")
_FOLLOWS = re.compile(r"(?i)^(?:both|these|this|they|that|it|the rest)\b.{0,80}\b(?:cosmetic|no figures? (?:is |are )?affected|"
                      r"style (?:only|points?)|formatting only|safe to leave)\b|\bto satisfy the checks?\b|^(?:or|أو)\s")
_LOOKED = re.compile(r"(?i)^((?:[*_`]*))I (?:re)?(?:calculated|checked|opened|rendered|verified)\b[^:.\n]{0,80}\brendered (?:pages?|slides?|sheets?)\s*:\s*")
_SAYS = re.compile(
    r"(?i)^\W*(?:the |its )?(?P<who>" + _MINE + "|" + _TOOL + r"|(?:last |latest |final |\w+ )?(?:checker|check|validator|validation)|الفحص|" + _LABEL + ")"
    r"\s*(?:(?:still |also |now |لا يزال |ما زال |ما يزال )?(?:says?|said|flags?|flagged|reports?|reported|shows?|finds?|found|يُ?ظهر|يقول|وجد|يشير إلى|يفيد)"
    r"(?:\s*(?:that\b|:|(?<!\S)(?:ب?أن|إن)(?!\S))\s*|\s+(?=(?:the|a|an|row|cell|slide|page|Word|Excel|PowerPoint|Office)\b(?:(?!\b(?:that|which|who)\b)[^,;:.\n])*"
    r"\b(?:is|are|was|were|has|have|does|do|cannot|can|leaves?|shows?|runs?)\b)|\s+(?=slide \d+:|page \d+:|row \d+:|cell \w+:))|(?<=[:：*])\s*)")
_COUNTED = re.compile(r"(?i)^\W*" + _N_OF_M + r" (?:\w+ ){0,2}checks? (?:pass(?:ed)?|fail(?:ed)?)\s*[;,.:]\s*(?:and |but )?")
# ---------- the person's own subject: checks, tests, audits and reviews that are not ours --------------------------------
_SUBJECT = re.compile(
    r"(?i)\bcheck-?lists?\b|\bcheque|\bcheckers?\b|\b(?:bank|safety|quality|background|credit|health|site|vehicle|daily|weekly|"
    r"monthly|stock|right to work|reference|spot|fire|security|control|payroll|\w+ing|our|these|those|of|by|each|every|all|\d+) checks?\b"
    r"|\bchecks? (?:register|list|run|log|number|stubs?|payable|results?|in|for|of|paid|tab|sheet)\b|\btests?\b|\btesting\b|\bexams?\b|\baudit"
    r"|\bQA\b|\bQC\b|\binspect|\breviewers?\b|\breferees?\b|\bpeer review|\bvalidation\b|\bcompliance\b"
    r"|فحص|فحوص|اختبار|امتحان|تدقيق|شيك|تفتيش|معاينة")


def _asks(ask) -> list[str]:
    """What the person wrote in this chat, oldest first; one text is this turn's."""
    return [str(a or "") for a in ([ask] if isinstance(ask, str) or ask is None else ask)] or [""]


def subject(ask="", files=()) -> bool:
    """The chat is about checks, tests, audits or reviews of the person's own ("did you check it?" is about ours)."""
    return bool(_SUBJECT.search("\n".join(a for a in _asks(ask) if not _asked_for(a)) + "\n" + "\n".join(os.path.basename(str(f)) for f in files or ())))


def _bare(s: str) -> str:
    return re.sub(r"[*_`]", "", re.sub(r"\b((?:check|view|measure|recalc|excel|deck)_\w+)", lambda m: m.group(1).replace("_", "\x00"), s)).replace("\x00", "_").strip()


def _codes(s: str) -> list[str]:
    """The rules of ours a sentence names: a code whose words are the rule's own."""
    got = re.findall(r"\bmd:(W\d{1,2})\b|\[([WXP]\d{1,2})(?:/[^\]\n]*)?\]|^\W*([WX]\d{1,2})\s*[\u2013\u2014:-]\s", s)
    out = []
    for m in got:
        c = next(x for x in m if x)
        if m[0] or re.search(re.escape(c) + "/(?:content|renderer)", s) or re.search(_ABOUT.get(c, r"(?!)"), s, re.I):
            out.append(("md:" if c[0] == "W" else "") + c)
    return out


def _real(s: str) -> bool:
    return bool(_REAL.search(_NOT.sub(" ", s)))


def _other(s: str) -> bool:
    """There is a word in it that is not about looking at a file: it tells the person something."""
    s = _NOT.sub(" ", s)
    s = re.sub(r"(?i)" + _TOOL + "|" + _CODE + r"|\bmd:W\d+\b|\b[WXP]\d{1,2}\b|[\"“”]?Page \d+ of \d+[\"“”]?|" + _N_OF_M + r"|\d+ من (?:أصل )?\d+|[^\s«»]+\.(?:docx|pptx|xlsx|xlsm)\b", " ", s)
    for w in re.findall(r"[^\W_]+(?:['’.-][^\W_]+)*", re.sub(r"[\u064b-\u0652\u0640]", "", s)):
        w = w.lower().replace("’", "'")
        if w in _WORDS or re.sub(r"^[وف]?(?:ال|لل|بال|[بلف])?(?=\w{2})", "", w) in _WORDS or all(p in _WORDS for p in re.split(r"[-']", w)):
            continue
        return True
    return False


def of_theirs(after: str) -> bool:
    """What follows "all checks pass" says where or when something of the person's own passes ("in every quarter")."""
    m = re.match(r"(?i)\s+(?:in|at|on|through|before|after|by|for|during)\s[^.!?\n]*", after)
    return bool(m and _other(m.group(0)))


def _mark(s: str, sure: bool) -> bool:
    return bool(_OURS.search(s) or _codes(s)) or (not sure and bool(_LIKELY.search(s) or _OPENS.search(s)))


def _cap(s: str) -> str:
    s = s.strip()
    return s[:1].upper() + s[1:] if s[:1].isascii() else s


def _ours_only(s: str, sure: bool) -> bool:
    """The whole of it is about our checks, and no fault of the file is in it."""
    b = _bare(s)
    if not _mark(b, sure) or _real(b):
        return False
    codes = _codes(b)
    if codes and not any(_kind(c, b) for c in codes):
        return True                                       # a small point, by its own rule
    return not _other(b) or bool(_POINT.search(b))


def _kept(s: str, sure: bool) -> str:
    """What a sentence that speaks of our checks tells the person, without the code, the tool and "the checker says"; the
    sentence itself when that cannot be told apart."""
    t = re.sub(r"\s*,?\s*\b(?:because|since|as) " + _TOOL + r"[^,.;\n]*", "", s)
    if _codes(_bare(s)):
        t = re.sub(r"(?:\*\*)?" + _CODE + r"(?:\*\*)?\s*|\bmd:W\d+\b\s*|(?:(?<=^)|(?<=\*\*))[WX]\d{1,2}\s*[:\u2013\u2014-]\s*", "", t)
    t = re.sub(r"\s*\([^()\n]*(?:check_\w+|md:W\d+)[^()\n]*\)", "", t)
    m = _SAYS.match(t)
    if m:
        rest = t[m.end():]
        said = _COUNTED.sub("", rest)
        if said.strip() and (_OURS.search(m.group("who")) or "meshpool" in m.group("who") or (not sure and (_OF_FILE.search(said) or _real(said) or said != rest))):
            t = said
    if t == s:
        return s
    t = t.strip(" «»“”\"")
    if t.count("**") % 2:
        t = t.replace("**", "")
    t = _cap(t)
    return t if not t or t[-1:] in ".!?؟" else t + "."


# ---------- one line, one paragraph ----------------------------------------------------------------------------------------
_SPLIT = re.compile(r"(?<=[.!?؟])(?:[*\"”»')\]]*)(\s+)(?=\S)")
_BULLET = re.compile(r"^(\s*(?:[-*+•]|\d{1,2}[.)])\s+)(.*)$", re.S)


def _sentences(s: str) -> list[tuple[str, str]]:
    """[(sentence, the space after it)]: joined again they are s, letter for letter."""
    out, at = [], 0
    for m in _SPLIT.finditer(s):
        if (s[m.end()].islower() and s[m.start(1) - 1] in "”»')]" + '"') or re.search(r"(?i)(?:\b(?:e\.g|i\.e|no|mr|mrs|ms|dr|st|vs|approx)|^\W*\d{1,2})\.$", s[at:m.start()]):
            continue
        out.append((s[at:m.start(1)], m.group(1)))
        at = m.end(1)
    return out + ([(s[at:], "")] if s[at:] else [])


_END = r"(?:(?![.!?؟][*\"”»')\]]*(?:\s|$))[^\n])*[.!?؟]?[*\"”»')\]]*"
_LABELLED = re.compile(r"(?P<lead>^|(?<=[.!?؟»”])\s+|[,،؛;]\s*(?:and )?)(?P<all>" + _LABEL
                       + r"\s*(?:«[^»\n]*»\.?|“[^”\n]*”\.?|\"[^\"\n]*\"\.?|" + _END + "))", re.I)


def _line(s: str, sure: bool, near: bool = False) -> str:
    """One line without the parts about our checks. sure: only what is ours whatever the chat is about. near: the lines
    around it are ours."""
    def label(m):
        if not _ours_only(m.group("all"), sure):
            return m.group(0)
        return "." if m.group("lead").strip() else ""
    t = _LABELLED.sub(label, s)
    t = re.sub(r"\s*\(([^()\n]*)\)", lambda m: "" if _ours_only(m.group(1), sure) else m.group(0), t)
    out, dropped = [], near or t != s
    for x, gap in _sentences(t):
        seen = _LOOKED.sub(r"\1", x)
        if seen != x:
            x = _cap(seen)
        b = _bare(x)
        if _ours_only(x, sure) or (dropped and not _real(b) and (_FOLLOWS.search(b) or (near and _POINT.search(b)))):
            dropped = True
            continue
        if _mark(b, sure):
            parts = re.split(r"(\s*[,،;؛]\s+)", x)                        # "The memo is ready, and all checks pass."
            keep = [i for i in range(2, len(parts), 2) if not _ours_only(parts[i], sure)]
            if len(keep) < len(parts) // 2:
                x = parts[0] + "".join(parts[i - 1] + parts[i] for i in keep) + (x[-1:] if len(parts) - 1 not in keep and x[-1:] in ".!?؟" else "")
            else:
                x = _kept(x, sure)
            if not x:
                dropped = True
                continue
        out.append(x + gap)
    new = "".join(out)
    if new == s:
        return s
    return re.sub(r"[ \t]{2,}", " ", new).strip()


def _head(s: str) -> bool:
    return bool(re.search(r"[:：][*_`\s]*$", s))


def _block(lines: list[str], sure: bool) -> list[str]:
    """A paragraph or list, line by line. Each line is judged by itself: a line of the person's own stays beside one of ours."""
    head = next((i for i, ln in enumerate(lines) if _BULLET.match(ln)), len(lines))
    lead, items = " ".join(lines[:head]), lines[head:]
    ours = bool(items) and _head(lead) and _mark(_bare(lead), sure) and not _real(lead) and not _asks_of_you(lead)
    near = _OURS.search(lead) is not None or any(_OURS.search(i) or _codes(_bare(_BULLET.sub(r"\2", i))) for i in items)
    out = []
    for i, ln in enumerate(lines):
        if ln.lstrip().startswith("|"):
            out.append(ln)
            continue
        m = _BULLET.match(ln)
        pre, body = (m.group(1), m.group(2)) if m else ("", ln)
        if near and ours and i < head and not _other(_bare(lead)):
            continue                                      # "Remaining check failures:" over what is left of the list
        if items and i < head and _head(lead):
            out.append(ln)                                # it names the list: it goes only with the list
            continue
        new = _line(body, sure, near and i >= head)
        if new == body:
            out.append(ln)
        elif new.strip(" *_`"):
            out.append(pre + new)
    if out and len(out) < len(lines) and all(_head(x) and not _BULLET.match(x) for x in out):
        return []                                         # an opening line whose list went
    return out


def _asks_of_you(s: str) -> bool:
    return bool(re.search(r"(?i)\b(?:you|your)\b", s))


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


_TITLE = re.compile(r"(?i)^\s*(?:#{1,6}\s*|\*\*|__)(?:\w+ )?(?:checks?|check(?:ing)? results?|validation(?: results?)?|نتيجة (?:ال)?فحص|(?:نتائج )?الفحوص(?:ات)?)\W*$")


def clean(text: str, files=(), root: str = "", ask="", code: bool = False) -> str:
    """The finished reply without talk about meshpool's own checks and without paths to the files it made. The same text,
    letter for letter, when there is none. files: what this turn made or changed ([]: only what is ours for certain goes, and
    the same in a Code chat, where checks and tests are the work itself)."""
    src = str(text or "")
    if not src.strip() or _asked_for(ask):
        return src
    if not files and not _OURS.search(src):
        return src
    sure = code or not files or subject(ask, files)
    blocks = _blocks(src)
    done, changed = [], False
    for i, b in enumerate(blocks):
        if len(b) == 1 and _TITLE.match(b[0]) and i + 1 < len(blocks) and not sure:       # "### Check results" over a list
            items = [_BULLET.sub(r"\2", x) for x in blocks[i + 1]]
            if any(_ours_only(x, sure) for x in items) and not any(_other(_bare(x)) or _real(_bare(x)) for x in items):
                blocks[i + 1], changed = [""], True
                continue
        if b[0].lstrip().startswith(("```", "~~~")):
            new = [] if len(b) <= 8 and (_OURS.search("\n".join(b)) or _codes("\n".join(b[1:-1]))) and not code else b
        else:
            nxt = blocks[i + 1] if i + 1 < len(blocks) else None
            whole = " ".join(b)
            new = b if nxt and _head(whole) and _BULLET.match(nxt[0]) and not _BULLET.match(b[-1]) else _block(b, sure)
            if nxt and _head(whole) and _BULLET.match(nxt[0]) and not _BULLET.match(b[-1]):
                both = _block(b + nxt, sure)              # the line above a list stands apart from it
                if both != b + nxt and not any(x in both for x in b):
                    new, blocks[i + 1] = [], [x for x in both] or [""]
                    changed = True
            elif nxt and not new and nxt[0].lstrip().startswith("```") and _head(whole) and len(nxt) <= 8:
                blocks[i + 1] = [""]
        changed = changed or new != b
        if any(x.strip() for x in new):
            done.append("\n".join(new))
    out = "\n\n".join(done) if changed else src
    if not files and not out.strip():
        return src                                        # nothing else was said, and there is no file to speak of
    return _paths(out, files, root, ask)


def _asked_for(ask) -> bool:
    """The person asks about the checks, the tools or whether the file is right: every word of the answer is theirs. Their
    whole last message counts, not one line of it and not one form of asking."""
    a = _asks(ask)[-1]
    if _OURS.search(a) or _ASKED.search(a):
        return True
    return any(_YESNO.search(q.strip()) for q in re.findall(r"[^.!?؟\n]+[?؟]", a))


_ASKED = re.compile(
    r"(?i)\b(?:have|did|do|can|could|would|will|what|everything|anything|all|that) you(?:['’]ve| have)? (?:\w+ ){0,2}?(?:re-?)?(?:check|verif|validat|proof|recalculat|test)\w*"
    r"|\b(?:run|re-?run|repeat|show|tell|list|give|what|which|how many|how|why|any|did|does|do|have|has)\b[^.\n]{0,50}\b(?:(?:your|the|all|any|more|which|what|how many|those|these) (?:\w+ ){0,2}checks?|checks? (?:again|pass\w*|fail\w*|found|say)|checker|reviewer)\b"
    r"|\bchecks? (?:again|pass\w*|results?)\b|\bresults? of (?:your|the) (?:\w+ )?checks?\b|\b(?:double-?check|check|verify|validate) (?:it|that|this|them|everything|again|whether|if)\b"
    r"|\bare you (?:sure|certain)\b|(?:فحصت|راجعت|تحققت|تأكدت|دققت)|(?:هل|ما|ماذا|كيف|لماذا|شغّ?ل|أعد|كرر)[^.\n]{0,40}(?:فحص|الفحوص)|هل أنت متأكد|تأكد من")
_YESNO = re.compile(r"(?i)^(?:(?:ok|and|so|but|thanks|hi|hello)\W+)*(?:does|did|is|are|has|have|was|were|why)\b(?! (?:it |this )?(?:possible|you able|there a way))|^(?:هل|لماذا)(?!\S)(?! (?:يمكن|تستطيع|بإمكان|من الممكن|تقدر))")


# ---------- a path to the file is its name --------------------------------------------------------------------------------
def _paths(text: str, files, root: str, ask: str) -> str:
    """"saved at `/Work/Budget.xlsx`" is "saved as Budget.xlsx" and "in the folder `/Work`" goes: the file is on the card
    under the reply. Kept when the person asked where it is."""
    names = {os.path.basename(str(f)) for f in files or ()}
    if not names or "/" not in text or re.search(r"(?i)\bwhere (?:is|are|did|do|can|was|were)\b|\bpaths?\b|\b(?:which|what) (?:folder|directory)\b|أين|مسار|أي مجلد", "\n".join(_asks(ask))):
        return text
    base = os.path.basename(str(root or "").rstrip("/"))
    out = text
    here = r"(?:/[^`*\n\"'«»<>|]*?)?/" + re.escape(base) + r"/(?:[^/`*\n]+/)*" if base else r"/"
    for n in sorted(names, key=len, reverse=True):
        e = re.escape(n)
        full = r"(?:" + here + "|/)" + e                # (a file of the same name in another folder is another file)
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
        out = re.sub(r"(?<!\bis)(?<!\bare),?\s(?:in|at|to|under)\s(?:(?:the|your)\s)?(?:(?:project|work)\s)?(?:folder\s)?" + d + end, "", out)
        for n in names:
            out = re.sub(re.escape(n) + r"([`*\"'«»“”_]*) at" + r"(?=[.,;:\s]*$)", n + r"\1", out, flags=re.M)
    return out


# ---------- the reply of the good round stands -------------------------------------------------------------------------------
_SAVED = re.compile(r"(?i)\b(?:saved|on disk|unchanged in name|same (?:name|folder)|ready)\b.{0,160}$|^\W*done\W*$|^(?:.{0,30})(?:محفوظ|حفظت)")
_FIX = re.compile(r"(?i)^\W*(?:I(?:['’]ve| have)? )?(?:also )?(?:fixed|repaired|corrected|moved|reordered|re-?wrote|adjusted|cleaned|updated|changed|rebuilt)\b"
                  r"|\bnow (?:opens? with|says?|has|have|begins?|starts?|reads|follows|names?|leads?|recommends?|proposes?|asks?|gives?|shows?|comes? to|totals?)\b|\b(?:is|are) now\b|\bno longer\b|\bthe point raised\b"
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
    return sum(len(u) for u in _units(text) if not (_SAVED.search(u) and len(u) < 200) and not _FIX.search(u) and not _CHANGE.search(u)
               and not (last and _NEED.search(u)))


def _repeats(s: str, text: str) -> bool:
    a, b = _words(s), _words(text)
    return bool(a) and len(a & b) >= 0.6 * len(a)


# A change of what the file says, not of how it is laid out: another date, name or choice, something filled in or taken out.
_CHANGE = re.compile(
    r"(?i)^\W*(?:also,? )?(?:I(?:['’]ve| have)? )?(?:also )?(?:(?:changed|corrected|updated|switched|replaced|set|raised|lowered|cut|shortened|extended|renamed|reduced|increased|moved)\b"
    r"[^.:;\n]{0,60}?\s(?:to(?! (?:the )?(?:front|top|start|end|first|opening|beginning))|from|with|not|instead)\s"
    r"|(?:filled|added|removed|deleted|dropped|took out|left out|inserted)\b(?![^.;\n]{0,40}\b(?:duplicate|repeated|twice|empty|blank line|page break|border|style|space)))"
    r"|^(?:و)?(?:صحّ?حت|غيّ?رت|عدّ?لت|حدّ?ثت|استبدلت)[^.؛\n]{0,60}?\s(?:إلى|بدلًا?|بدل|من)\s|^(?:و)?(?:أضفت|ملأت|أكملت|حذفت|أزلت)(?![^.؛\n]{0,40}(?:مكرر|التكرار|فارغ))")
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_DATE = re.compile(r"(?i)\b(\d{1,2}) (january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec|"
                   r"يناير|فبراير|مارس|أبريل|إبريل|مايو|يونيو|يوليو|أغسطس|سبتمبر|أكتوبر|نوفمبر|ديسمبر)\b")
_MONEY = re.compile(r"[£$€]\s?\d|\d\s?(?:SAR|EGP|AED|GBP|USD|EUR|ريال|درهم|جنيه|دينار|دولار|يورو)")
_COUNT = "two three four five six seven eight nine ten eleven twelve".split()
_MONTHS = "january february march april may june july august september october november december monday tuesday wednesday thursday friday saturday sunday".split()
_PLAIN = set("word excel powerpoint office pdf the memo letter report deck workbook file document sheet page slide".split() + _MONTHS)
_FILE = re.compile(r"[*`«\"]*[^\s*`«»\"]*(?:[^\n*`«»\".]{0,80})?\.(?:docx|pptx|xlsx|xlsm|pdf|csv)[*`»\"]*")
_COMMON = {w[:6] for w in """file memo letter report deck workbook document sheet page slide this that with from your what each must into when they them
their also than were have because only over more after before does ملف مذكرة خطاب تقرير صفحة هذا هذه التي الذي على إلى""".split()}


def facts(text: str) -> set:
    """What a file says, in pieces that can be looked for again: its figures of any length, its [gaps] and its words."""
    t = str(text or "")
    out = {x.replace(",", "").rstrip(".") for x in _NUMBER.findall(t)} | {x.lower() for x in re.findall(r"\[[^\[\]\n]{1,60}\]", t)}
    return out | {" ".join(m).lower() for m in _DATE.findall(t)} | {w.lower() for w in re.findall(r"[^\W\d_]{2,}", t)}


def file_facts(root, files) -> set:
    """facts() of the files as they are now (empty when they cannot be read)."""
    out: set = set()
    try:
        from meshpool_harness import docread
        from meshpool_harness.end_time import others
        for f in others(os.path.join(str(root), str(f)) for f in files or ())[:4]:
            out |= facts(docread.extract(f, max_chars=200_000))
    except Exception as e:  # noqa: BLE001 - nothing to compare with
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "filereply.file_facts")
    return out


def _names(s: str) -> set:
    """Names in a sentence: words with a capital that do not begin it."""
    t = re.sub(r"^\W*\w+", "", _FILE.sub(" ", s))
    return {w.lower() for w in re.findall(r"(?<![.!?:] )(?<!\w)[A-Z][^\W\d_]{2,}", t)}


def _figs(s: str) -> set:
    t = _FILE.sub(" ", s)
    return {x.replace(",", "").rstrip(".") for x in _NUMBER.findall(t)} | {" ".join(m).lower() for m in _DATE.findall(t)}


def _gone(unit: str, then: set, now: set, end: str) -> bool:
    """The sentence says something the file said then and does not say now."""
    gone = then - now
    if not gone or not now:
        return False
    said = facts(_FILE.sub(" ", unit))
    if gone & (_figs(unit) | _names(unit) | {x for x in said if x[:1] == "["} | (said & set(_COUNT + _MONTHS))):
        return True
    # a script without capitals: a word left the file, and the last reply names one that came into it
    ar = {w for w in said if re.match(r"[\u0621-\u064a]", w)}
    return bool(ar & gone and (facts(end) - said) & (now - then))


def _changes(unit: str, before: str) -> bool:
    """The last reply says that what the file says was changed."""
    if _CHANGE.search(_FILE.sub(" ", unit)):
        return True
    # ("the workbook now has an Inputs sheet" adds something; it takes nothing back)
    return bool(_FIX.search(unit) and (_figs(unit) - _figs(before) or not re.search(r"(?i)\bnow ha(?:s|ve)\b", unit) and _names(unit) - {w.lower() for w in re.findall(r"\w+", before)} - _PLAIN))


def _same_matter(unit: str, changes: list[str], text: str, now: set) -> bool:
    for c in changes:                                     # another sum or date that cannot be found in the file: which one it
        new = _figs(c) - _figs(text)                      # took the place of is not known, so no sum or date of before is said
        if new - now and any(k.search(unit) and k.search(c) for k in (_DATE, _MONEY)):
            return True
    return any((_words(_FILE.sub(" ", unit)) & _words(_FILE.sub(" ", c))) - _COMMON for c in changes)


def _without(text: str, units: list[str]) -> str:
    for u in units:
        text = text.replace(u, "", 1)
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"(?m)[ \t]+$|^[ \t]+(?=\S)(?![-*+•\d])", "", re.sub(r"(?<=\S)[ \t]{2,}(?=\S)", " ", text))).strip()


def _join(parts: list[str]) -> str:
    return ("\n\n" if any("\n" in p for p in parts) else " ").join(parts)


def settle(final: str, drafts=(), files=(), root: str = "", ask="", code: bool = False, now: set | None = None,
           undone: bool = False) -> str:
    """The reply the person gets: the last one, cleaned; or, when the last one only repairs, repeats or complains, the reply
    of the last round that told them about the file, with what the last one adds that they must know. An earlier reply never
    speaks for a file that has changed since: a sentence of it whose fact is gone from the file, or that is about what the
    last round says it changed, is left out, and the last reply's own words stand in its place.
    drafts: the earlier replies, each a text or (text, file_facts() at that time); now: file_facts() now.
    undone: the last repair did not help and the file is as it was before it, so the reply given then is the true one."""
    if not str(final or "").strip():
        return str(final or "")
    end = clean(final, files, root, ask, code)
    if undone and drafts:
        text, then = (drafts[-1], None) if isinstance(drafts[-1], str) else drafts[-1]
        if (then is None or then == (now or set())) and (was := clean(text, files, root, ask, code).strip()):
            return was
    if not files:
        return end
    ends, said = _units(end), []
    for x in drafts or ():
        text, then = (x, set()) if isinstance(x, str) else x
        text = clean(text, files, root, ask, code).strip()
        changed = [u for u in ends if _changes(u, text)]
        old = [u for u in _units(text) if _gone(u, then, now or set(), end) or _same_matter(u, changed, text, now or set())]
        said.append((_without(text, old) if old else text, changed))
    good = [d for d in said if _tells(d[0], True) >= 40] or [d for d in said if not d[1] and _tells(d[0]) >= 40]
    base, changed = good[-1] if good and _tells(end, True) < max(80, 0.4 * _tells(good[-1][0], True)) else ("", [])
    if good and not base and not any(_FIX.search(u) for u in ends):              # the same said again, and a warning left out
        full = max(good, key=lambda d: len(d[0]))
        if _repeats(end, full[0]) and any(_NEED.search(u) and not _repeats(u, end) for u in _units(full[0])):
            base, changed = full
    if base:
        more = [u for u in ends if (_NEED.search(u) or u in changed) and not _repeats(u, base)]
        return "\n\n".join([base] + ([_join(more)] if more else []))
    if not end.strip():
        return ready(files, ask)
    if said and said[-1][1]:                              # a correction by itself: what they must still do is not lost with it
        more = [u for u in _units(said[-1][0]) if _NEED.search(u) and not _repeats(u, end)]
        return "\n\n".join([end] + ([_join(more)] if more else []))
    return end


# ---------- what the app says itself ------------------------------------------------------------------------------------------
# Words English, Spanish and Italian don't share. Two of them, and more of them than English ones: a French message.
_FR = frozenset("""les des une est sont dans sur pour avec sans nous vous moi cette ces mon mes notre votre vos au aux et ou où je elle qui quoi quel quelle ans
année fais faire construis crée créer ajoute mets corrige change remplace prépare peux pouvez voudrais merci bonjour feuille classeur tableau modèle fichier du""".split())
_EN = frozenset("the and with this that please make what how you my is are of to for it a an in build set add put from me give on our".split())


def language(texts) -> str:
    """"ar" when the person writes in Arabic, "fr" when in French, else "en"."""
    from meshpool_harness.replytext import scripts
    said = texts if isinstance(texts, str) else "\n".join(str(t or "") for t in list(texts or [])[-4:])
    w = scripts(said)
    if w.get("arabic", 0) > w.get("latin", 0):
        return "ar"
    said = re.sub(r"(?m)^Attached files \(.*$|\S+\.\w{2,4}\b", " ", said.split("\u200b")[0])      # the app's own line, and names of files
    words = re.findall(r"[^\W\d_]+", said.lower())
    fr = {x for x in words if x in _FR}
    return "fr" if len(fr) >= 2 and sum(x in _FR for x in words) > sum(x in _EN for x in words) else "en"


def ready(files, ask: str = "") -> str:
    """A finished file with no words of its own to go with it."""
    names = list(dict.fromkeys(os.path.basename(str(f)) for f in files or ()))[:3]
    lang = language(_asks(ask))
    if lang == "fr":
        return (f"{names[0]} est prêt." if len(names) == 1 else "Les fichiers sont prêts : " + ", ".join(names) + ".") if names else ""
    if lang == "ar":
        return (f"الملف «{names[0]}» جاهز." if len(names) == 1 else "الملفات جاهزة: " + "، ".join(f"«{n}»" for n in names) + ".") if names else ""
    return (f"{names[0]} is ready." if len(names) == 1 else "The files are ready: " + ", ".join(names) + ".") if names else ""


_IN = {"en": 0, "ar": 1, "fr": 2}


# The failures that are a real problem for the person who uses the file, by rule. Every other one (a heading, a colour, a
# frozen row, where the answer stands) is under "Checked" in the footer only.
_SAY = {
    "opens": ("{f} may not open properly in Office. Open it before you send it.",
              "قد لا يُفتح الملف «{f}» بشكل سليم في Office. افتحه قبل إرساله.",
              "{f} risque de ne pas s'ouvrir correctement dans Office. Ouvrez-le avant de l'envoyer."),
    "total": ("A total in {f} does not add up. Correct it before you use the file.",
              "يوجد مجموع غير صحيح في «{f}». صحّحه قبل استخدام الملف.",
              "Un total de {f} n'est pas juste. Corrigez-le avant d'utiliser le fichier."),
    "errors": ("Some cells in {f} show an error instead of a number. Do not rely on its figures yet.",
               "بعض الخلايا في «{f}» تعرض خطأ بدل الرقم. لا تعتمد على أرقامه بعد.",
               "Certaines cellules de {f} affichent une erreur au lieu d'un nombre. Ne vous fiez pas encore à ses chiffres."),
    "balance": ("The balance sheet in {f} does not balance.", "الميزانية العمومية في «{f}» غير متوازنة.",
                "Le bilan de {f} n'est pas équilibré."),
    "loop": ("A formula in {f} refers back to itself, so its result may be wrong.",
             "توجد معادلة في «{f}» تشير إلى نفسها، وقد تكون نتيجتها خاطئة.",
             "Une formule de {f} renvoie à elle-même, son résultat peut donc être faux."),
    "false": ("Some figures in {f} do not agree with each other. Look at them before you use the file.",
              "بعض الأرقام في «{f}» لا تتفق مع بعضها. راجعها قبل استخدام الملف.",
              "Certains chiffres de {f} ne concordent pas entre eux. Regardez-les avant d'utiliser le fichier."),
    "links": ("{f} takes figures from other workbooks, so they may be missing on another computer.",
              "يأخذ الملف «{f}» أرقامًا من ملفات أخرى، وقد لا تظهر على جهاز آخر.",
              "{f} prend des chiffres dans d'autres classeurs, ils peuvent donc manquer sur un autre ordinateur."),
    "blank": ("Some text in {f} still has to be filled in.", "ما زال في «{f}» نص يحتاج إلى أن تكمله.",
              "Il reste du texte à compléter dans {f}."),
    "part": ("A part of {f} is still missing or empty.", "ما زال جزء من «{f}» ناقصًا أو فارغًا.",
             "Une partie de {f} manque encore ou est vide."),
    "two": ("The same figure is given with two different values in {f}.", "الرقم نفسه مذكور بقيمتين مختلفتين في «{f}».",
            "Le même chiffre est donné avec deux valeurs différentes dans {f}."),
    "maybe": ("Two slides of {f} give different values for what reads as the same figure ({at}). Look at both before you send it.",
              "شريحتان في «{f}» تذكران قيمتين مختلفتين لما يبدو أنه الرقم نفسه ({at}). راجعهما قبل إرسال الملف.",
              "Deux diapositives de {f} donnent des valeurs différentes pour ce qui semble être le même chiffre ({at}). Regardez les deux avant l'envoi."),
    "against": ("Two statements in {f} may contradict each other ({at}). Look at both before you send it.",
                "قد توجد عبارتان في «{f}» تناقض إحداهما الأخرى ({at}). راجعهما قبل إرسال الملف.",
                "Deux affirmations de {f} se contredisent peut-être ({at}). Regardez les deux avant l'envoi."),
    "text": ("Some text on the slides of {f} runs past its box.", "بعض النصوص في شرائح «{f}» تتجاوز إطارها.",
             "Du texte dépasse de son cadre dans les diapositives de {f}."),
    "over": ("On a slide of {f}, some words are printed over others. Move them apart before you send it.",
             "في إحدى شرائح «{f}» كلمات مطبوعة فوق كلمات أخرى. باعد بينها قبل إرسال الملف.",
             "Dans une diapositive de {f}, des mots sont imprimés sur d'autres. Écartez-les avant l'envoi."),
    "chart": ("A chart in {f} and the text beside it do not agree.", "يوجد رسم بياني في «{f}» لا يتفق مع النص المجاور له.",
              "Un graphique de {f} et le texte à côté ne concordent pas."),
    "value": ("The valuation in {f} is not settled yet: an assumption behind it still needs your decision.",
              "التقييم في «{f}» غير نهائي بعد: ما زال أحد افتراضاته يحتاج إلى قرارك.",
              "La valorisation de {f} n'est pas encore arrêtée : une de ses hypothèses attend votre décision."),
    "name": ("A name in {f} is not written the way you gave it. Correct it before you send the file.",
             "يوجد اسم في «{f}» غير مكتوب كما ذكرته. صحّحه قبل إرسال الملف.",
             "Un nom dans {f} n'est pas écrit comme vous l'avez donné. Corrigez-le avant d'envoyer le fichier."),
    "date": ("A date in {f} is not the one you gave. Correct it before you send the file.",
             "يوجد تاريخ في «{f}» يختلف عن الذي ذكرته. صحّحه قبل إرسال الملف.",
             "Une date dans {f} n'est pas celle que vous avez donnée. Corrigez-la avant d'envoyer le fichier."),
    "amount": ("An amount in {f} is not the one you gave. Correct it before you send the file.",
               "يوجد مبلغ في «{f}» يختلف عن الذي ذكرته. صحّحه قبل إرسال الملف.",
               "Un montant dans {f} n'est pas celui que vous avez donné. Corrigez-le avant d'envoyer le fichier."),
    "length": ("{f} is longer than you asked for.", "الملف «{f}» أطول مما طلبت.",
               "{f} est plus long que demandé."),
    "language": ("{f} is not in the language you asked for.", "الملف «{f}» ليس باللغة التي طلبتها.",
                 "{f} n'est pas dans la langue demandée."),
    "settle": ("One thing to look at in {f}: something in it is missing or does not agree. Read it through before you send it.",
               "ما زال في «{f}» شيء ناقص أو غير متسق. اقرأه قبل إرساله.",
               "Un point à regarder dans {f} : quelque chose y manque ou ne concorde pas. Relisez-le avant de l'envoyer."),
    "calc": ("I could not recalculate the figures in {f} on this computer. Open it in Excel and look at the totals before you use it.",
             "تعذّر عليّ إعادة حساب الأرقام في «{f}» على هذا الجهاز. افتحه في Excel وراجع المجاميع قبل استخدامه.",
             "Je n'ai pas pu recalculer les chiffres de {f} sur cet ordinateur. Ouvrez-le dans Excel et regardez les totaux avant de l'utiliser."),
    "apart": ("I could not compare the slides of {f} with each other. Read it through once before you send it.",
              "لم أتمكن من مقارنة شرائح «{f}» بعضها ببعض. اقرأ الملف مرة كاملة قبل إرساله.",
              "Je n'ai pas pu comparer les diapositives de {f} entre elles. Relisez-le une fois avant de l'envoyer."),
    # a large workbook: what was not tested stands first (_IN_PART), then what was found
    "large": ("{f} was checked in part: the logic of each formula was not tested after this change, because it is a large workbook.{ok} Ask me to audit it if you want that too.",
              "تم فحص الملف «{f}» جزئيًا: لم يُختبر منطق كل معادلة بعد هذا التعديل لأن الملف كبير.{ok} اطلب مني مراجعته كاملًا إن أردت ذلك أيضًا.",
              "{f} n'a été vérifié qu'en partie : la logique de chaque formule n'a pas été testée après cette modification, car le classeur est grand.{ok} Demandez-moi un audit si vous le souhaitez aussi."),
    "late": ("{f} was checked in part: the logic of its formulas was not fully tested{why}.{ok} Ask me to audit it if you want that too.",
             "تم فحص الملف «{f}» جزئيًا: لم يُختبر منطق معادلاته بالكامل{why}.{ok} اطلب مني مراجعته كاملًا إن أردت ذلك أيضًا.",
             "{f} n'a été vérifié qu'en partie : la logique de ses formules n'a pas été testée en entier{why}.{ok} Demandez-moi un audit si vous le souhaitez aussi."),
    "late all": ("{f} was checked in part: its results and the logic of its formulas were not tested{why}.{ok} Ask me to audit it if you want that too.",
             "تم فحص الملف «{f}» جزئيًا: لم تُختبر نتائجه ولا منطق معادلاته{why}.{ok} اطلب مني مراجعته كاملًا إن أردت ذلك أيضًا.",
             "{f} n'a été vérifié qu'en partie : ses résultats et la logique de ses formules n'ont pas été testés{why}.{ok} Demandez-moi un audit si vous le souhaitez aussi."),
    "huge": ("{f} was checked in part: its results and the logic of its formulas were not tested, because it has {cells}.{ok}",
             "تم فحص الملف «{f}» جزئيًا: لم تُختبر نتائجه ولا منطق معادلاته لأن {cells}.{ok}",
             "{f} n'a été vérifié qu'en partie : ses résultats et la logique de ses formules n'ont pas été testés, car il contient {cells}.{ok}"),
    "seen": ("I could not look at how {f} turned out on this computer. Look through it before you send it.",
             "تعذّر عليّ رؤية شكل «{f}» على هذا الجهاز. ألقِ نظرة عليه قبل إرساله.",
             "Je n'ai pas pu voir le rendu de {f} sur cet ordinateur. Parcourez-le avant de l'envoyer."),
}
_BY_RULE = {"X0": "opens", "X3": "balance", "X4": "total", "X5": "errors", "X6": "loop", "X7": "total", "X13": "links", "X14": "total",
            "P0": "opens", "P1": "seen", "P5": "text", "P14": "chart", "P22": "chart", "P38": "total", "P42": "maybe", "P43": "against", "md:W6": "two", "md:W7": "total", "md:W14": "part",
            "md:W16": "part", "sheets:error_literal": "errors", "sheets:formula_no_value": "errors",
            **dict.fromkeys(("opens", "zip", "xml_syntax", "schema", "content_type", "broken_relationship", "duplicate_shape_id",
                             "slide_ids", "table_grid", "office_value"), "opens")}
_AGAINST = {"length": "length", "name": "name", "date": "date", "weekday": "date", "amount": "amount", "language": "language", "section": "part",
          "stops": "part", "placeholder": "blank", "table": "total"}


def _kind(rule: str, message: str) -> str:
    if rule.startswith("asked:"):                        # against the request (engines/review/asked_for.py)
        kind = _AGAINST.get(rule[6:], "")
        return kind if kind != "total" or re.search(r"(?i)add up|adds up|sum|total", message) else "part"
    if rule == "P1" and re.search(r"overlaps other text|running through it", message):
        return "over"
    if rule in _BY_RULE:
        return "" if rule == "X4" and re.search(r"(?i)unsourced|historical", message) else _BY_RULE[rule]
    if rule == "X12":
        return "false" if re.search(r"integrity checks are FALSE", message) else ""
    if rule == "md:W3":
        return "errors" if re.search(r"#(?:REF|DIV|VALUE|NAME|N/A)", message) else "blank" if message.startswith("Placeholder") else ""
    if rule == "md:W4":
        return "part" if "is empty" in message else ""
    if rule.startswith("dcf:"):
        from meshpool_harness.agent.review_loop import stage_of
        return "value" if stage_of(rule) == "substance" else "errors" if rule == "dcf:errors" else ""
    if rule.startswith("sheets:"):
        return "false" if re.search(r"(?i)\bdoes not (?:tie|balance|match)|\bdiffers?\b|\bdisagree", message) else ""
    return ""


# ---------- one cell of a workbook that is wrong, or that is asked about -------------------------------------------------------
# What is odd in it, by the rule that found it or by its kind (engines/sheets/logic.py): English without words of the finding's own, Arabic,
# French. The first line that fits counts, the last one fits all.
_ODD = [(re.compile(rx), said) for rx, *said in (
    (r"^limit_missed", "a limit of the model is not met", "حد من حدود النموذج غير مستوفى", "une limite du modèle n'est pas respectée"),
    (r"^wacc_build", "the discount rate does not follow from its parts", "معدل الخصم لا يتفق مع مكوناته", "le taux d'actualisation ne découle pas de ses composantes"),
    (r"^terminal_reconcile", "the two terminal values are far apart", "القيمتان النهائيتان متباعدتان كثيرًا", "les deux valeurs terminales sont très éloignées"),
    (r"^terminal_growth", "the growth after the forecast is not below the discount rate", "النمو بعد فترة التوقع ليس أقل من معدل الخصم", "la croissance après la prévision n'est pas inférieure au taux d'actualisation"),
    (r"^one_date", "the valuation date is not the same on every sheet", "تاريخ التقييم ليس واحدًا في كل الأوراق", "la date d'évaluation n'est pas la même sur toutes les feuilles"),
    (r"^rf_consistent", "the risk-free rate is not the same on every sheet", "المعدل الخالي من المخاطر ليس واحدًا في كل الأوراق", "le taux sans risque n'est pas le même sur toutes les feuilles"),
    (r"^bridge_ties", "debt or cash is not the figure of the balance sheet", "الدين أو النقد ليس الرقم الوارد في الميزانية العمومية", "la dette ou la trésorerie n'est pas celle du bilan"),
    (r"^history_tie", "the forecast breaks with the past years and no reason is given", "التوقع يخالف السنوات السابقة دون ذكر سبب", "la prévision rompt avec les années passées sans raison indiquée"),
    (r"^gap_explained", "the value is far from the market price and no reason is given", "القيمة بعيدة عن سعر السوق دون ذكر سبب", "la valeur est loin du cours sans raison indiquée"),
    (r"^stale_data", "the last actual year is old for this valuation date", "آخر سنة فعلية قديمة مقارنة بتاريخ التقييم", "la dernière année réelle est ancienne pour cette date d'évaluation"),
    (r"^verdict_turned", "a limit is compared the wrong way round", "حد تتم مقارنته بالاتجاه المعاكس", "une limite est comparée dans le mauvais sens"),
    (r"^roll_open", "what one period opens with is not what the one before it closed with", "رصيد أول المدة لا يساوي رصيد آخر المدة السابقة", "le solde d'ouverture n'est pas le solde de clôture de la période précédente"),
    (r"^roll_below_zero", "the balance goes below zero", "الرصيد يصبح سالبًا", "le solde devient négatif"),
    (r"^order$", "a worse case gives the better result", "الحالة الأسوأ تعطي نتيجة أفضل", "un cas moins favorable donne un meilleur résultat"),
    (r"^terminal$|^discounting$", "the value is worked out in another way than expected", "طريقة حساب القيمة تختلف عن المتوقع", "la valeur est calculée autrement que prévu"),
    (r"^not_equal$", "two totals that should be equal are not", "مجموعان يجب أن يتساويا غير متساويين", "deux totaux qui devraient être égaux ne le sont pas"),
    (r"^solved$", "an input is set so that the answer comes out", "مدخل محدد بحيث تظهر النتيجة المطلوبة", "une donnée est réglée pour obtenir le résultat"),
    (r"^other_date$", "the date is not the one in the request", "التاريخ ليس التاريخ المذكور في الطلب", "la date n'est pas celle de la demande"),
    (r"^sum_typed$", "the total is not the sum of the lines above it", "المجموع لا يساوي حاصل جمع البنود التي فوقه", "le total n'est pas la somme des lignes au-dessus"),
    (r"^sides_not_equal$", "the two sides of the balance sheet are not equal", "جانبا الميزانية العمومية غير متساويين", "les deux côtés du bilan ne sont pas égaux"),
    (r"^sum_period$", "the total takes in the wrong periods", "المجموع يشمل فترات غير صحيحة", "le total couvre les mauvaises périodes"),
    (r"^irr_average$|^weights_sum$|^stock_sum$|^ratio_in_sum$", "figures are added or averaged that can't be", "أرقام لا يصح جمعها أو حساب متوسطها", "des chiffres sont additionnés ou moyennés à tort"),
    (r"^typed|typed over", "a number is typed where the row has a formula", "رقم مكتوب باليد في صف محسوب بمعادلات", "un nombre est saisi à la place d'une formule"),
    (r"output.*typed|typed.*output|output_typed", "a result is typed instead of worked out", "نتيجة مكتوبة باليد وليست محسوبة", "un résultat est saisi au lieu d'être calculé"),
    (r"output|nothing feeds", "nothing in the model feeds this result", "لا يصل أي شيء من النموذج إلى هذه النتيجة", "rien dans le modèle n'alimente ce résultat"),
    (r"dead_input|input nothing uses|unused", "no formula reads this input", "لا تقرأ أي معادلة هذا المدخل", "aucune formule ne lit cette donnée"),
    (r"percent", "a percentage looks typed as a whole number", "نسبة مئوية تبدو مكتوبة كرقم صحيح", "un pourcentage semble saisi comme un nombre entier"),
    (r"currenc", "amounts in different currencies meet here", "تلتقي هنا مبالغ بعملات مختلفة", "des montants en devises différentes se rejoignent ici"),
    (r"^scale|unit|scale", "the unit or the scale is another one here", "الوحدة أو المقياس مختلف هنا", "l'unité ou l'échelle est différente ici"),
    (r"twice|double", "an amount is counted twice", "مبلغ محسوب مرتين", "un montant est compté deux fois"),
    (r"circ|loop", "the formula refers back to itself", "المعادلة تشير إلى نفسها", "la formule renvoie à elle-même"),
    (r"hidden", "the total takes in a hidden row or column", "يدخل في المجموع صف أو عمود مخفي", "le total comprend une ligne ou une colonne masquée"),
    (r"link to|other file|another file|external|other workbook", "the figure comes from another workbook, so it may be missing on another computer",
     "الرقم مأخوذ من ملف آخر، وقد لا يظهر على جهاز آخر", "le chiffre vient d'un autre classeur, il peut donc manquer sur un autre ordinateur"),
    (r"stale|stored", "the value saved in the file is not what the formula gives now", "القيمة المحفوظة في الملف ليست ما تعطيه المعادلة الآن", "la valeur enregistrée n'est pas celle que la formule donne maintenant"),
    (r"text_reference|stands as text", "it holds the name of a cell as text", "فيها اسم خلية مكتوب كنص", "elle contient le nom d'une cellule sous forme de texte"),
    (r"text", "a number is kept as text", "رقم محفوظ كنص", "un nombre est enregistré comme du texte"),
    (r"date", "the day and the month look swapped", "يبدو أن اليوم والشهر متبادلان", "le jour et le mois semblent inversés"),
    (r"(?<!irr_)average", "an average balance stands where the closing one is expected, or the reverse", "رصيد متوسط مكان رصيد نهاية المدة، أو العكس", "un solde moyen remplace le solde de clôture, ou l'inverse"),
    (r"sign", "the sign looks turned round", "الإشارة تبدو معكوسة", "le signe semble inversé"),
    (r"check_fails|check that fails|^balance$|not_equal", "the two sides that should agree are apart", "الجانبان اللذان يجب أن يتطابقا مختلفان", "les deux côtés qui devraient concorder diffèrent"),
    (r"check", "this check can't fail", "هذا الفحص لا يمكن أن يفشل", "ce contrôle ne peut pas échouer"),
    (r"period|year(?!ly)|headings|roll_open", "it takes the figure of another period", "تأخذ الخلية رقم فترة أخرى", "la cellule prend le chiffre d'une autre période"),
    (r"^sum_|left_out|misses|group_part|skips|too (?:short|long)|range", "the total leaves out a line or takes in one too many", "المجموع يترك بندًا أو يضم بندًا زائدًا", "le total oublie une ligne ou en prend une de trop"),
    (r"base|ratio|yearly_rate|interest|growth_turned|weights|irr", "the rate is worked out on another base than expected", "النسبة محسوبة على أساس غير المتوقع", "le taux est calculé sur une autre base que prévu"),
    (r"label|wrong_link", "the label says one thing and the cell holds another", "الاسم يقول شيئًا والخلية تحمل شيئًا آخر", "le libellé dit une chose et la cellule en contient une autre"),
    (r"^case_", "the case doesn't do what its name says", "الحالة لا تفعل ما يقوله اسمها", "le scénario ne fait pas ce que dit son nom"),
    (r"odd|inconsistent|slipped|unlike", "the formula is not the one of the rest of its row", "المعادلة تختلف عن بقية صفها", "la formule n'est pas celle du reste de sa ligne"),
    (r"^$", "this cell does not fit the rest of the file", "هذه الخلية لا تتفق مع بقية الملف", "cette cellule ne s'accorde pas avec le reste du fichier"))]
# English, Arabic, French
_POINT_SAY = {
    "at": ("{w} in {f}: {odd}", "{w} في «{f}»: {odd}", "{w} dans {f} : {odd}"),
    "left": ("{w} in {f} is not right: {odd}", "{w} في «{f}» غير صحيحة: {odd}", "{w} dans {f} n'est pas juste : {odd}"),
    "also": (" and ", " و", " et "),
    "with": ("; with {x} there, {e}", "؛ وبوضع {x} فيها {e}", " ; avec {x} à cet endroit, {e}"),
    "mended": ("; put right, {e}", "؛ وبعد التصحيح {e}", " ; une fois corrigé, {e}"),
    "should": ("; {x} would be expected there", "؛ والمتوقع فيها {x}", " ; on attend {x} à cet endroit"),
    "would": ("{l} would be {b} instead of {a}", "تصبح {l} ‏{b} بدلًا من {a}", "{l} serait de {b} au lieu de {a}"),
    "and": (" and ", " و", " et "),
    "nothing": ("; it changes none of the main results today", "؛ ولا يغيّر ذلك أيًا من النتائج الرئيسية اليوم", " ; cela ne change aucun des résultats principaux aujourd'hui"),
    "unknown": ("; what that changes in the results is not known", "؛ وأثر ذلك على النتائج غير معروف", " ; l'effet sur les résultats n'est pas connu"),
    "amount": ("; {x} of the total comes from there", "؛ ومقدار ما يأتي منه في المجموع {x}", " ; {x} du total viennent de là"),
    "ask": (" Is that meant?", " هل هذا مقصود؟", " Est-ce voulu ?"),
    "before": (" It stood there before this change, and I left it as it is.", " كانت كذلك قبل هذا التعديل، وتركتها كما هي.", " C'était déjà ainsi avant cette modification, et je n'y ai pas touché."),
    "lead": ("Look at these before you use the file:", "راجع هذه النقاط قبل استخدام الملف:", "À regarder avant d'utiliser le fichier :"),
    "unusual": ("Unusual in {f}, and it may be meant: {x}.", "غير معتاد في «{f}»، وقد يكون مقصودًا: {x}.", "Inhabituel dans {f}, et peut-être voulu : {x}."),
    "rest": ("{n} more are not listed here. Ask me to audit {f} to see them all.", "وعدد النقاط الأخرى غير المذكورة هنا: {n}. اطلب مني مراجعة «{f}» لعرضها كلها.", "{n} autres ne figurent pas ici. Demandez-moi un audit de {f} pour les voir toutes."),
    "confirm1": ("1 thing to confirm in {f}", "نقطة للتأكيد في «{f}»", "1 point à confirmer dans {f}"),
    "confirm": ("{n} things to confirm in {f}", "نقاط للتأكيد في «{f}»: {n}", "{n} points à confirmer dans {f}"),
    "confirms": ("{n} things to confirm in {k} files", "نقاط للتأكيد في أكثر من ملف: {n}", "{n} points à confirmer dans {k} fichiers"),
    "one": ('1 more point is listed under "Checked" below this answer.', "توجد نقطة أخرى تحت «تم فحص» أسفل هذه الإجابة (1).", "1 autre point figure sous « Checked », en dessous de cette réponse."),
    "more": ('{n} more points are listed under "Checked" below this answer.', "عدد النقاط الأخرى: {n}، وهي تحت «تم فحص» أسفل هذه الإجابة.", "{n} autres points figurent sous « Checked », en dessous de cette réponse."),
}
# The figures of a typed total or a typed balance sheet: its own, those of three more cells of the sheet, how many are left.
_SUMS = {
    "sum_typed": (", it says {a} and they add up to {b}, a difference of {d}", "، فالمكتوب {a} وحاصل الجمع {b}، والفرق {d}", ", il indique {a} et elles donnent {b}, soit un écart de {d}"),
    "sides_not_equal": (", total assets are {a}, liabilities plus equity {b}, a difference of {d}", "، فإجمالي الأصول {a} والالتزامات مع حقوق الملكية {b}، والفرق {d}",
                        ", l'actif est de {a}, le passif et les capitaux propres de {b}, soit un écart de {d}"),
    "more": ("; {c} says {a}, its lines {b}", "؛ وفي {c} المكتوب {a} وحاصل جمع بنوده {b}", " ; {c} indique {a}, ses lignes {b}"),
    "rest": ("; {n} more on this sheet", "؛ وعدد الباقي في هذه الورقة {n}", " ; {n} de plus sur cette feuille"),
}
# What a reviewer would ask before signing (engines/sheets/expert.py): English, Arabic, French.
_QUESTIONS = {
    "source": ("{l} ({w}) in {f} has no source.", "لا يوجد مصدر للرقم {l} ({w}) في «{f}».", "{l} ({w}) dans {f} n'a pas de source."),
    "sources": ("{n} typed figures in {f} have no source.", "في «{f}» أرقام مكتوبة باليد بلا مصدر، وعددها {n}.", "{n} chiffres saisis dans {f} n'ont pas de source."),
    "peers": ("{l} ({w}) in {f} is {a}x and names no peers.", "{l} ({w}) في «{f}» هو {a}x ولا يذكر شركات مماثلة.", "{l} ({w}) dans {f} est de {a}x et ne cite aucune société comparable."),
    "reason": ("{l} ({w}) in {f} was changed from {b} to {a} and no reason is given.", "تغيّر {l} ({w}) في «{f}» من {b} إلى {a} دون ذكر سبب.",
               "{l} ({w}) dans {f} est passé de {b} à {a} sans raison indiquée."),
    "reasons": ("{n} key assumptions in {f} were changed and no reason is given.", "تغيّرت افتراضات أساسية في «{f}» دون ذكر سبب، وعددها {n}.",
                "{n} hypothèses clés de {f} ont changé sans raison indiquée."),
    "most": (" {l} ({w}) moves the answer most: at {b} instead of {a}, {e}.", " وأكثرها أثرًا في النتيجة {l} ({w}): عند {b} بدلًا من {a} {e}.",
             " {l} ({w}) pèse le plus sur le résultat : à {b} au lieu de {a}, {e}."),
    "one": (" At {b} instead of {a}, {e}.", " عند {b} بدلًا من {a} {e}.", " À {b} au lieu de {a}, {e}."),
    "turn": (" With one turn more, {b}x, {e}.", " وبزيادة مرة واحدة، أي {b}x، {e}.", " Avec un tour de plus, {b}x, {e}."),
    "among": (" One of them is {l} ({w}).", " ومنها {l} ({w}).", " L'un d'eux est {l} ({w})."),
    "dark": (" What that changes in the results could not be worked out.", " وتعذّر حساب أثر ذلك على النتائج.", " L'effet sur les résultats n'a pas pu être calculé."),
    "dark turn": (" What one turn of it is worth could not be worked out.", " وتعذّر حساب أثر زيادته مرة واحدة.", " L'effet d'un tour de plus n'a pas pu être calculé."),
    "source?": (" Where does it come from?", " ما مصدره؟", " D'où vient-il ?"), "sources?": (" Where do they come from?", " ما مصدرها؟", " D'où viennent-ils ?"),
    "peers?": (" Which companies or deals does it rest on?", " على أي شركات أو صفقات يستند؟", " Sur quelles sociétés ou opérations repose-t-il ?"),
    "reason?": (" What does it rest on?", " على ماذا يستند؟", " Sur quoi repose ce choix ?"), "reasons?": (" What do they rest on?", " على ماذا تستند؟", " Sur quoi reposent-elles ?"),
}
_ASKED_ALREADY = {"source": re.compile(r"(?i)sources?|sourced|assum|estimat|placeholder|hypoth|مصدر|مصادر|افتراض|تقدير"),
                  "peers": re.compile(r"(?i)peers?|comparable|comps|soci[ée]t[ée]s|شركات|نظير|مقارن"),
                  "reason": re.compile(r"(?i)reasons?|because|rests? on|basis|source|from.*to|raison|parce que|repose|سبب|لأن|يستند|تستند")}
IN_FULL = 3                      # points told in full in one answer; the others are counted
LISTED = 40                      # questions listed for one file under the line of checks
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789.")
_DOUBT = re.compile(r"(?i)\?|؟|\b(?:should|instead|typed|hard-?coded|overwrit\w+|overrid\w+|wrong|errors?|mistakes?|slips?|odd|unusual|meant|intended|on purpose|confirm|question|differs?|"
                    r"skips?|misses|missing|left out|leaves out|twice|does(?:n['’]t| not)|is(?:n['’]t| not)|devrait|au lieu|saisie?s?|tapée?s?|erreurs?|fausse?|voulue?s?|exprès|oublie|manque|"
                    r"deux fois|ne \w+ pas|n['’]est pas)\b|يجب|ينبغي|بدل|خطأ|مكتوب|مقصود|تأكد|يختلف|تختلف|ناقص|مرتين|معكوس")


def _number(v, lang: str, pct: bool = False, digits: int = 4) -> str:
    """A figure as the person reads it."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return str(v)
    x = v * 100 if pct else v
    out = f"{x:,.{min(12, max(0, digits - 1 - math.floor(math.log10(abs(x)))))}f}" if x else "0"
    out = out.rstrip("0").rstrip(".") if "." in out else out
    if lang == "fr":
        out = out.replace(",", "\u202f").replace(".", ",")
    return out + (("\u202f%" if lang == "fr" else "%") if pct else "")


def _two(e: dict, lang: str, pct: bool) -> tuple[str, str]:
    """The figure now and the one after the repair, with as many digits as it takes to tell them apart."""
    for digits in (4, 6, 9, 12):
        a, b = (_number(e.get(k), lang, pct, digits) for k in ("now", "fixed"))
        if a != b:
            break
    return a, b


def _moved(x: dict) -> list[dict]:
    """The outputs a repair moves: the answer of the workbook first, then the most moved."""
    def share(e):
        a, b = e.get("now"), e.get("fixed")
        if not all(isinstance(v, (int, float)) for v in (a, b)):
            return float("inf") if a != b else 0
        return abs(b - a) / max(abs(a), abs(b), 1e-300)
    moved = [e for e in x.get("effect") or [] if share(e) > 1e-12]
    clear = [e for e in moved if not e.get("blown")]         # a ratio that another slip still puts far off says nothing of this one
    return sorted(clear or moved, key=lambda e: (bool(e.get("main")), share(e)), reverse=True)


def _code(s: str) -> str:
    """The formulas of a sentence set as code: the * and $ in them are marks of layout in a chat."""
    out, i = "", 0
    for m in re.finditer(r"(?<![\w<>=`])=(?=[\w(+\-'\"$])", s):
        if m.start() < i:
            continue
        depth, quote, j = 0, "", m.start()
        while j < len(s) and not (s[j].isspace() and not depth and not quote):
            quote = ("" if s[j] == quote else quote) if quote else s[j] if s[j] in "'\"" else ""
            depth += 0 if quote else (s[j] == "(") - (s[j] == ")")
            if depth < 0:                              # the bracket around the formula, not one of its own
                depth = 0
                break
            if not quote and s.startswith("...", j):   # a long one is quoted up to here
                break
            j += 1
        cut = s.startswith("...", j) and not quote
        if (depth or quote) and not cut:               # cut off by the finding: up to the next space
            j = m.start() + len(re.match(r"\S+", s[m.start():]).group())
        end = j + 3 if cut else m.start() + len(s[m.start():j].rstrip(",;:."))
        out, i = out + s[i:m.start()] + "`" + s[m.start():end] + "`", end
    return out + s[i:]


def _named(x: dict) -> str:
    """'Revenue' (2027), as the finding calls the cell, or ""."""
    m = re.match(re.escape(str(x.get("where") or "")) + r", ('.{1,60}?'(?: \([^()]{1,30}\))?): ", str(x.get("message") or ""))
    return m[1] if m else ""


def odd(x: dict, i: int = 0) -> str:
    """What is odd in the cell: the finding's own words in English, those of its kind in the other languages."""
    said = str(x.get("said") or "").strip().rstrip(".")
    if said and not i:
        return _code(said)
    rule, kind = str(x.get("rule") or "").rpartition(":")[2], str(x.get("kind") or "").lower()
    return next(w[i] for t in (rule, kind, "") for rx, w in _ODD if rx.search(t)) + _sums(x, rule, i)


def _sums(x: dict, rule: str, i: int) -> str:
    """The figures behind "the total is not the sum": the English sentence of the finding has them, the other languages get them here."""
    if rule not in _SUMS or not x.get("sums"):
        return ""
    lang = next(k for k, n in _IN.items() if n == i)
    shown = lambda v: _number(round(v, 4), lang, digits=12)  # noqa: E731
    (_, a, b), *more = x["sums"]
    return (_SUMS[rule][i].format(a=shown(a), b=shown(b), d=shown(abs(a - b))) + "".join(_SUMS["more"][i].format(c=c, a=shown(t), b=shown(r)) for c, t, r in more[:3])
            + (_SUMS["rest"][i].format(n=len(more) - 3) if len(more) > 3 else ""))


def effect(x: dict, lang: str = "en") -> str:
    """"Net 2027 would be 23.48 instead of 21": what the repair does to the two results it moves most, "" when it moves none or that isn't known."""
    i, pct = _IN.get(lang, 0), set(x.get("pct") or ())
    out = []
    for e in _moved(x)[:2]:
        a, b = _two(e, lang, e.get("cell") in pct)
        out.append(_POINT_SAY["would"][i].format(l=e.get("label") or e.get("cell"), a=a, b=b))
    return _POINT_SAY["and"][i].join(out)


def _expert_asks(x: dict, name: str, lang: str) -> str:
    """A question about where figures come from: what is open, what hangs on the figure that matters most, the question itself."""
    i, kind = _IN.get(lang, 0), x["asks"]
    say = {k: v[i] for k, v in _QUESTIONS.items()}
    many = kind + "s" if (x.get("count") or 1) > 1 else kind
    pct = bool(x.get("pct_in")) and kind != "peers"
    a, b = _two({"now": x.get("now"), "fixed": x.get("then")}, lang, pct)
    by = {"l": x.get("label") or x["where"], "w": x["where"], "f": name, "n": x.get("count"), "a": a, "b": b, "e": effect(x, lang)}
    if by["e"]:
        after = say["turn" if kind == "peers" else "most" if many != kind else "one"]
    else:
        after = (say["among"] if many != kind else "") + say["dark turn" if kind == "peers" else "dark"] if x.get("effect") is None else say["among"] if many != kind else ""
    return (say[many] + after + say[many + "?"]).format(**by)


def _cell_words(x: dict, lang: str) -> str:
    i, where, label = _IN.get(lang, 0), str(x["where"]), _named(x)
    return where + (", ".join(["", *x["also"][:-1]]) + _POINT_SAY["also"][i] + x["also"][-1] if x.get("also") else "") + (f", {label}," if label and not i else " (" + re.sub(r"^'(.*)' \((.*)\)$", r"\1, \2", label).strip("'") + ")" if label else "")


def _unusual(x: dict, lang: str) -> str:
    """A question in the line that all of a file share: 'Group!E5, 'Cost of sales': =-E3 is not worked out like E4 and E6 beside it'."""
    i = _IN.get(lang, 0)
    more = _POINT_SAY["amount"][i].format(x=_number(x["amount"], lang)).replace(" ; ", ", ", 1).replace("; ", ", ", 1).replace("؛ ", "، ", 1) if x.get("amount") is not None else ""
    return f"{_cell_words(x, lang).rstrip(',')}{' : ' if i == 2 else ': '}{odd(x, i)}{more}"


def point(x: dict, name: str, lang: str = "en") -> str:
    """One finding on a cell for the person: the cell, what is odd in it, what that does to the results."""
    if x.get("asks"):
        return _expert_asks(x, name, lang)
    i = _IN.get(lang, 0)
    say = {k: v[i] for k, v in _POINT_SAY.items()}
    w, fault = _cell_words(x, lang), x.get("level") == "fault"
    if not fault:                                         # a question: the cell and what is unusual, no repair and no other figure
        return say["unusual"].format(f=name, x=_unusual(x, lang))
    out = say["left" if fault and not x.get("keep") else "at"].format(w=w, f=name, odd=odd(x, i))
    fix = x.get("fix") or {}
    put = f"`{fix['formula']}`" if fix.get("formula") else _number(fix["value"], lang) if fix.get("value") is not None else ""
    moves, why = effect(x, lang), re.sub(r", so the effect .*$", "", str(x.get("effect_why") or "").strip().rstrip("."))      # (the reasons are English)
    if moves:
        out += (say["with"].format(x=put, e=moves) if put else say["mended"].format(e=moves)) + (f". {_code(why)}" if why and not i else "")
    else:
        out += say["should"].format(x=put) if put else ""
        if x.get("effect") is not None:
            out += say["nothing"]
        elif x.get("amount") is not None:                     # a hidden row in a total: how much of it comes from there
            out += say["amount"].format(x=_number(x["amount"], lang))
        elif "effect" in x:                                   # worked out for this finding, and it could not be
            out += say["unknown"] + (f" ({_code(why)})" if why and not i else "")
    if x.get("before"):
        return out + "." + say["before"]
    return out + "." + (say["ask"] if not x.get("asked") and x.get("keep") else "")


def _cells_in(text: str) -> list[tuple[str, str, int]]:
    """(sheet or "", cell or range, where it stands) for the cells a text names."""
    return [((m[1] or m[2] or "").strip(), m[3].replace("$", ""), m.start()) for m in
            re.finditer(r"(?:'([^'\n]{1,40})'!|([^\W\d][\w.]{0,40})!)?(?<![A-Za-z0-9$])(\$?[A-Z]{1,3}\$?[1-9]\d{0,6}(?::\$?[A-Z]{1,3}\$?[1-9]\d{0,6})?)(?![\w(])", text)]


def _holds(area: str, cell: str) -> bool:
    from openpyxl.utils import range_boundaries
    try:
        a, b, c, d = range_boundaries(area)
        x, y, _, _ = range_boundaries(cell)
    except (ValueError, TypeError):
        return area == cell
    return a <= x <= c and b <= y <= d


def _reads(v, text: str) -> bool:
    """The figure v stands in the text, as it is, in percent, thousands or millions, and as far as it is written out."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return bool(v) and str(v) in text
    for t in re.findall(r"\d[\d.,\u202f\u00a0]*", text):
        t = re.sub(r"[\u202f\u00a0]", "", t.rstrip(".,"))
        for plain in {re.sub(r",(?=\d{3})", "", t), t.replace(".", "").replace(",", "."), t.replace(",", ".")}:
            try:
                n = float(plain)
            except ValueError:
                continue
            half = 0.5 * 10 ** -len(plain.partition(".")[2])
            if any(abs(abs(v) * k - n) <= min(half * 1.0001, 0.01 * abs(v) * k) for k in (1, 100, 1e-3, 1e-6)):
                return True
    return False


def _exact(e: dict) -> bool:
    """One of the two figures is long enough to be no chance: "2 tabs and 3 cases" is not a result of 2 that should be 3."""
    return any(isinstance(e.get(k), (int, float)) and len(re.sub(r"\D", "", _number(abs(e[k]), "en", digits=6)).strip("0")) >= 3 for k in ("now", "fixed"))


def told(x: dict, reply: str) -> bool:
    """The reply says this point already: it names the cell and that something is odd with it, or gives the result as it is and as it should be.
    A cell named for another reason ("the answer is in Summary!B1") does not count."""
    text = re.sub(r"[*_`]", "", str(reply or "")).translate(_DIGITS)
    parts = [s for s in re.split(r"(?<=[.!?؟])\s+(?=\S)|\n+", text) if s.strip()]
    if x.get("asks"):                                  # it names the figure, or all of them by their number, and says that its ground is open
        name, n = str(x.get("label") or "").split(" (")[0].casefold(), x.get("count") or 1
        return any(_ASKED_ALREADY[x["asks"]].search(p) and (name and name in p.casefold() or n > 1 and re.search(rf"(?<![\d.,]){n}(?![\d.,])", p)) for p in parts)
    sheet, _, cell = str(x.get("where") or "").rpartition("!")
    sheet, label = sheet.strip("'"), re.match(r"'(.*?)'(?: \((.*)\))?$", _named(x))
    for k, part in enumerate(parts):
        near = " ".join(parts[k:k + 2])
        if any(_reads(e.get("now"), near) and _reads(e.get("fixed"), near) and (_exact(e) or str(e.get("label") or e.get("cell")) in near) for e in _moved(x)):
            return True
        if not _DOUBT.search(near):
            continue
        for at, area, _ in _cells_in(part):
            if (not at or at == sheet or at.casefold() == sheet.casefold() or sheet.casefold().endswith(" " + at.casefold())) and _holds(area, cell):
                return True
        if label and _DOUBT.search(part) and label[1].casefold() in part.casefold() and (not label[2] or label[2].casefold() in part.casefold()):
            return True
    return False


def first(x: dict) -> tuple:
    """The costliest first; one whose cost is not known before those that change nothing."""
    w = x.get("weight") or 0
    if x.get("asks"):                                  # where a figure comes from: after what may be wrong and moves a result
        return (0.5, True)
    return (-w if w else 1 if x.get("effect") is None else 2, x.get("level") != "fault")


def points(files: list, lang: str = "en", said: str = "") -> tuple[str, list]:
    """(what is added to the answer about the cells that are wrong, the points the person has then heard in full). files:
    [(name, its points)]. The costliest three in full, but for what the reply says itself; the others by their number. A question is not
    among them (questions)."""
    say = {k: v[_IN.get(lang, 0)] for k, v in _POINT_SAY.items()}
    every = sorted(((name, x) for name, xs in files for x in xs if x.get("level") != "question"), key=lambda t: first(t[1]))
    top, rest = every[:IN_FULL], [t for t in every[IN_FULL:] if not told(t[1], said)]
    heard = [x for _, x in top] + [x for t in every[IN_FULL:] for x in [t[1]] if t not in rest]
    lines = [point(x, name, lang) for name, x in top if not told(x, said)]
    n = sum(x.get("n") or 1 for _, x in rest) + sum((x.get("n") or 1) - 1 for x in heard)
    if n:
        lines.append(say["one"] if n == 1 else say["more"].format(n=n))
    return (say["lead"] + "\n" + "\n".join(f"- {x}" for x in lines) if len(lines) > 1 and len(top) > 1 else " ".join(lines)).strip(), heard


def questions(files: list, lang: str = "en", said: str = "") -> tuple[list, list]:
    """The questions about a workbook that the reply leaves out, for the line of checks under it (checks.unusual), and the ones the person has then
    heard. files: [(its path, its points)]. One entry for each file: "n" questions, "lines", a full sentence each, and of several cells that are only
    unusual one "lead" with its "points". In a blind comparison (31 Dec 2026) such a sentence under a right answer was "a stray machine line I would have
    to delete before sending" to the judges."""
    say = {k: v[_IN.get(lang, 0)] for k, v in _POINT_SAY.items()}
    out, heard, names = [], [], [os.path.basename(str(f)) for f, _ in files]
    for f, xs in files:
        asks = sorted((x for x in xs if x.get("level") == "question"), key=first)
        left = [x for x in asks if not told(x, said)]
        show = left[:LISTED]
        heard += [x for x in asks if not any(x is y for y in left[LISTED:])]
        if not left:
            continue
        name = os.path.basename(str(f))
        if names.count(name) > 1:                         # two of one name: which one
            name = str(f)
        odd_ones = [x for x in show if not x.get("asks")]
        many = len(odd_ones) > 1
        lines = [point(x, name, lang) for x in show if x.get("asks") or not many] + ([say["rest"].format(n=len(left) - LISTED, f=name)] if len(left) > LISTED else [])
        out.append({"path": str(f), "file": name, "n": len(left), "lang": lang, "lines": lines, "lead": say["unusual"].format(f=name, x="\n").partition("\n")[0].rstrip() if many else "",
                    "points": [_unusual(x, lang) for x in odd_ones] if many else []})
    return out, heard


def to_confirm(groups: list) -> str:
    """"1 thing to confirm in plan.xlsx": the short line that opens to the sentences of questions(). "" for none."""
    if not groups:
        return ""
    i, n = _IN.get(str(groups[0].get("lang")), 0), sum(int(g.get("n") or 0) for g in groups)
    return _POINT_SAY["confirms" if len(groups) > 1 else "confirm1" if n == 1 else "confirm"][i].format(n=n, k=len(groups), f=groups[0].get("file"))


def spelled(groups: list) -> list[str]:
    """The same in full, line by line, for a place without marks of layout (the terminal)."""
    return [re.sub("`", "", x) for g in groups for x in [*([g["lead"], *(f"- {p}" for p in g["points"])] if g.get("points") else []), *(g.get("lines") or [])]]


_MANY = ("too many cells", "عدد خلاياه كبير جدًا", "trop de cellules")
_FORMATTED = ("{n} cells, {k} of them empty but formatted", "عدد خلاياه {n}، منها {k} فارغة لكنها منسّقة", "{n} cellules, dont {k} vides mais mises en forme")
# why it was cut: a small workbook on a slow computer is not called large
_LATE = {True: (", because it is a large workbook and the time for it ran out", " لأن الملف كبير وانتهى الوقت المخصص لذلك", ", car le classeur est grand et le temps prévu est écoulé"),
         False: (", because the time for it ran out", " لأن الوقت المخصص لذلك انتهى", ", car le temps prévu est écoulé"),
         "stopped": (", because the check was stopped", " لأن الفحص أُوقف", ", car la vérification a été arrêtée")}
_REST_OK = (" No fault was found in the rest.", " ولم يُعثر على خطأ في بقية ما فُحص.", " Aucune erreur n'a été trouvée dans le reste.")
# after a check that was cut: no word on a rest that nobody looked at to the end, only what was looked at
_LOOKED_AT = (" What was looked at: whether it opens, its totals and its error values.", " ما فُحص هو: هل يُفتح الملف، ومجاميعه، وقيم الخطأ فيه.",
              " Ce qui a été regardé : s'il s'ouvre, ses totaux et ses valeurs d'erreur.")


_NO_RESULTS = (("1 formula in {f} has no stored result yet; Excel works it out when you open it.", "{n} formulas in {f} have no stored result yet; Excel works them out when you open it."),
               ("في «{f}» معادلة واحدة بلا نتيجة محفوظة بعد؛ يحسبها Excel عند فتح الملف.", "عدد المعادلات التي ليست لها نتيجة محفوظة بعد في «{f}»: {n}؛ يحسبها Excel عند فتح الملف."),
               ("1 formule de {f} n'a pas encore de résultat enregistré ; Excel la calcule à l'ouverture.", "{n} formules de {f} n'ont pas encore de résultat enregistré ; Excel les calcule à l'ouverture."))


def no_results(n: int, name: str, lang: str = "en") -> str:
    return _NO_RESULTS[_IN.get(lang, 0)][n > 1].format(n=_number(n, lang), f=name)


def _in_part(unchecked: str) -> str:
    """The sentence for a workbook that was not checked whole ("" for anything else): office_finish's LARGE, LATE, OVER and HUGE, and the two after a Stop."""
    from meshpool_harness import office_finish as OF
    return {OF.LARGE: "large", OF.LATE: "late", OF.OVER: "late all", OF.HUGE: "huge", OF.STOPPED[OF.LATE]: "late", OF.STOPPED[OF.OVER]: "late all"}.get(unchecked, "")


def problems(report: dict, lang: str = "en", said: str = "") -> str:
    """The real problems left in the files of a turn, one plain sentence each, in the person's language ("" for none).
    said: the reply; what it says already is not said again. A file's "points" are its cells that are wrong; a question among them is left to the
    line of checks (questions)."""
    from meshpool_harness import office_finish as OF
    out, i, at_cells = [], _IN.get(lang, 0), []
    for f in (report or {}).get("files") or []:
        name = os.path.basename(str(f.get("file") or ""))
        at_cells.append((name, f.get("points") or []))
        fails = [x for x in f.get("fails") or [] if x.get("scope", "content") == "content"]
        kinds = [_kind(str(x.get("rule") or ""), str(x.get("message") or "")) for x in fails]
        where = {}                                        # the slides of each finding about two of them, or one that contradicts itself
        for x in fails:
            if x.get("rule") in ("P42", "P43") and (m := re.match(r"Slides? (\d+)(?: and (\d+))?", str(x.get("message") or ""))):
                two = ("slides {} and {}", "الشريحتان {} و{}", "diapositives {} et {}") if m[2] else ("slide {}", "الشريحة {}", "diapositive {}")
                where.setdefault(_BY_RULE[x["rule"]], []).append(two[i].format(*m.groups()))
        for u in f.get("unchecked") or []:                # a check of ours that broke (f["error"]) is in the log and the footer
            if part := _in_part(str(u)):
                kinds.insert(0, part)
                continue
            kinds.append("apart" if re.search(r"slides agree with each other|one value on every slide", str(u))
                         else "calc" if re.search(r"(?i)recalcul|formula|values", str(u)) else "seen")
        if "opens" in kinds:                              # nothing else can be said of a file that does not open
            kinds = ["opens"]
            at_cells.pop()
        for k in dict.fromkeys(k for k in kinds if k):
            if k == "calc" and re.search(r"(?i)\bnot (?:be )?recalculat|n['’]t (?:be )?recalculat|تعذّ?ر[^.\n]{0,20}حساب|pas pu (?:être )?recalcul", said):
                continue
            ok = "" if k == "late all" or fails or any(x.get("level") != "question" for x in f.get("points") or []) else (_LOOKED_AT if k == "late" else _REST_OK)[i]
            cells = _FORMATTED[i].format(n=_number(f["formatted"][0], lang), k=_number(f["formatted"][1], lang)) if f.get("formatted") else _MANY[i]
            line = _SAY[k][i].format(cells=cells, f=name, at="; ".join(dict.fromkeys(where.get(k, []))), ok=ok, why=_LATE["stopped" if set(OF.STOPPED.values()) & set(f.get("unchecked") or []) else bool(f.get("large"))][i])
            if line not in said:
                out.append(line)
    return "\n\n".join(x for x in (" ".join(out[:4]), points(at_cells, lang, said)[0]) if x)
