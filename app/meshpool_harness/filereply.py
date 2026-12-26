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
        for f in list(files or ())[:4]:
            out |= facts(docread.extract(os.path.join(str(root), str(f)), max_chars=200_000))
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
           undone: bool = False, mended: bool = False) -> str:
    """The reply the person gets: the last one, cleaned; or, when the last one only repairs, repeats or complains, the reply
    of the last round that told them about the file, with what the last one adds that they must know. An earlier reply never
    speaks for a file that has changed since: a sentence of it whose fact is gone from the file, or that is about what the
    last round says it changed, is left out, and the last reply's own words stand in its place.
    drafts: the earlier replies, each a text or (text, file_facts() at that time); now: file_facts() now.
    undone: the last repair did not help and the file is as it was before it, so the reply given then is the true one.
    mended: final is the last draft with some of its lines given again (sendback.mend), so nothing is taken from the draft; a line of it whose
    fact the repair took out of the file goes."""
    if not str(final or "").strip():
        return str(final or "")
    end = clean(final, files, root, ask, code)
    if undone and drafts:
        text, then = (drafts[-1], None) if isinstance(drafts[-1], str) else drafts[-1]
        if (then is None or then == (now or set())) and (was := clean(text, files, root, ask, code).strip()):
            new = [u for u in _units(end) if u not in was]
            # (a line that was right to change stays: what it says stands in the files, and it tells of no repair)
            return end if mended and new and all(_figs(u) <= (now or set()) and not _changes(u, was) for u in new) else was
    if mended:
        text, then = (drafts[-1], None) if drafts and isinstance(drafts[-1], str) else drafts[-1] if drafts else ("", None)
        old = [u for u in _units(end) if u in text and _gone(u, then, now or set(), end)] if then else []
        return _without(end, old).strip() or end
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
    base, changed = good[-1] if good and _tells(end, True) < max(80, 0.7 * _tells(good[-1][0], True)) else ("", [])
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
def language(texts) -> str:
    """"ar" when the person writes in Arabic, else "en"."""
    from meshpool_harness.replytext import scripts
    w = scripts(texts if isinstance(texts, str) else "\n".join(str(t or "") for t in list(texts or [])[-4:]))
    return "ar" if w.get("arabic", 0) > w.get("latin", 0) else "en"


def ready(files, ask: str = "") -> str:
    """A finished file with no words of its own to go with it."""
    names = list(dict.fromkeys(os.path.basename(str(f)) for f in files or ()))[:3]
    if language(_asks(ask)) == "ar":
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
    "name": ("A name in {f} is not written the way you gave it. Correct it before you send the file.",
             "يوجد اسم في «{f}» غير مكتوب كما ذكرته. صحّحه قبل إرسال الملف."),
    "date": ("A date in {f} is not the one you gave. Correct it before you send the file.",
             "يوجد تاريخ في «{f}» يختلف عن الذي ذكرته. صحّحه قبل إرسال الملف."),
    "amount": ("An amount in {f} is not the one you gave. Correct it before you send the file.",
               "يوجد مبلغ في «{f}» يختلف عن الذي ذكرته. صحّحه قبل إرسال الملف."),
    "length": ("{f} is longer than you asked for.", "الملف «{f}» أطول مما طلبت."),
    "language": ("{f} is not in the language you asked for.", "الملف «{f}» ليس باللغة التي طلبتها."),
    "settle": ("One thing to look at in {f}: something in it is missing or does not agree. Read it through before you send it.",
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
                        r"does(?:n['’]t| not) (?:match|agree|add up|give|say|name)|differs?|wrong|incorrect|placeholder|to an address|left blank)\b")


_AGAINST = {"length": "length", "name": "name", "date": "date", "weekday": "date", "amount": "amount", "language": "language", "section": "part",
          "stops": "part", "placeholder": "blank", "table": "total"}


def _kind(rule: str, message: str) -> str:
    if rule.startswith("asked:"):                        # against the request (engines/review/asked_for.py)
        kind = _AGAINST.get(rule[6:], "")
        return kind if kind != "total" or re.search(r"(?i)add up|adds up|sum|total", message) else "part"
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


def _point(name: str, p: dict, ar: bool) -> str:
    """A point of the reading of all the files (engines/review/together.py): where it stands and what is against it."""
    kind, page = str(p.get("rule") or "").rpartition(":")[2], str(p.get("where") or "").partition("slide ")[2]
    cut = lambda t: "\u201c" + (t if len(t) <= 120 else t[:120].rsplit(" ", 1)[0] + " \u2026") + "\u201d"  # noqa: E731
    said, other, file, shown = (str(p.get(k) or "") for k in ("said", "against", "against_file", "shown"))
    if ar:
        at = f"«{name}»" + (f"، الشريحة {page}" if page else "")
        what = f"يرد فيه {cut(said)}" if said else "لا يتناول هذه النقطة"
        more = f"، بينما يرد في {f'«{file}»' if file else 'طلبك'} {cut(other)}" if other else \
            f"، بينما الأرقام هي {shown}" if shown else \
            {"alone": "، ولا يُفهم دون ملف آخر", "making": "، وهذا عن إعداد الملف نفسه", "cut": "، وهو نص ينقطع قبل أن يكتمل",
             "source": "، دون ذكر مصدر الأرقام"}.get(kind, "")
        if not more and kind in ("claim", "cause") and p.get("told"):
            more = ". " + str(p["told"]).strip().rstrip(".")
        return f"أمر يستحق المراجعة في {at}: {what}{more}."
    at = name + (f", slide {page}" if page else "")
    there = file or "your request"
    if not said:
        what = f"it leaves out {cut(other)}, which is in {there}" if kind == "worst" else f"it does not answer {cut(other)}"
    elif kind == "part":
        what = f"something its readers need is missing. {p.get('should') or ''}".strip().rstrip(".")
    else:
        more = f", but {there} says {cut(other)}" if other else f", but the figures are {shown}" if shown else \
            {"alone": ", which cannot be understood without another file", "making": ", which is about how the file was made", "cut": ", which stops before it is finished",
             "source": " and does not say where the figures come from"}.get(kind, "")
        if not more and kind in ("claim", "cause") and p.get("told"):         # the proof's own sentence, in the person's language
            more = ". " + str(p["told"]).strip().rstrip(".")
        what = f"it says {cut(said)}{more}"
    return f"One thing to look at in {at}: {what}."


def _remark(name: str, issue: str, ar: bool, point: dict | None = None) -> str:
    """What the reader of a file found, in its words: what is wrong and where. "" when they are not for the person's eyes."""
    if point:
        return _point(name, point, ar)
    said = re.split(r"(?<=[.!?])\s+(?=[A-Z\u0600-\u06ff])", str(issue or "").strip())[0].rstrip(".")
    if not said or len(said) > 180 or _OURS.search(said) or ar != bool(re.search(r"[\u0600-\u06ff]", said)):
        return ""
    if ar:
        return f"أمر يستحق المراجعة في «{name}»: {said}."
    return f"One thing to look at in {name}: {said[0].lower() + said[1:] if said[1:2].islower() else said}."


def problems(report: dict, lang: str = "en", said: str = "") -> str:
    """The real problems left in the files of a turn, one plain sentence each, in the person's language ("" for none).
    said: the reply; what it says already is not said again."""
    out, i = [], 1 if lang == "ar" else 0
    for f in (report or {}).get("files") or []:
        name = os.path.basename(str(f.get("file") or ""))
        fails = [x for x in f.get("fails") or [] if x.get("scope", "content") == "content"]
        told = {id(x): line for x in fails if x.get("rule") == "md:review" and (line := _remark(name, x.get("issue"), bool(i), x.get("point")))}
        out += [line for line in told.values() if line not in said]
        pages = {w for x in fails if id(x) in told and (x.get("point") or {}).get("rule") in ("together:chart", "together:figure", "together:claim") for w in x["point"]["where"].lower().split(", ")}
        kinds = [_kind(str(x.get("rule") or ""), str(x.get("message") or "")) for x in fails if id(x) not in told
                 and not (x.get("rule") == "P14" and str(x.get("message")).lower().partition(":")[0] in pages)]       # the reader said what is wrong there
        for u in list(f.get("unchecked") or []) + ([f["error"]] if f.get("error") else []):
            kinds.append("calc" if re.search(r"(?i)recalcul|formula|values", str(u)) else "seen")
        if "opens" in kinds:                              # nothing else can be said of a file that does not open
            kinds = ["opens"]
        for k in dict.fromkeys(k for k in kinds if k):
            if k == "calc" and re.search(r"(?i)\bnot (?:be )?recalculat|n['’]t (?:be )?recalculat|تعذّ?ر[^.\n]{0,20}حساب", said):
                continue
            line = _SAY[k][i].format(f=name)
            if line not in said:
                out.append(line)
    return " ".join(out[:4])
