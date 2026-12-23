"""Which way is good: what a measure's name, a heading or a scale says about more and less.

A wrong verdict in red or green is worse than none, so a name is judged by what it is about and by nothing near it:

- the measure stands at the end of its name ("energy costs", "staff turnover rate"). A word after it can turn it round
  ("cost savings", "debt repaid", "sales lost"); one that is not known leaves it undecided ("sales returns", "costs fell");
- a page's title is a sentence about many things ("water use fell while sales grew") and never says what is measured;
- "high impact" is bad only in a list of risks, "high probability" only of something bad.

Used by meaning.py, which holds the colours and the marks."""
from __future__ import annotations

import re

_AR = re.compile(r"[\u0600-\u06ff]")
# where the name of the thing ends: "costs | per unit", "complaints resolved | in five days", "sales, | index"
_END = re.compile(r"(?i)\s+(?:of|in|on|per|for|to|at|from|by|as|before|after|since|with|among|across|during|under|over|above|below|"
                  r"while|when|than|because|where|against|excluding|including)\s|[,;:/|(\[]|\s[-–—]\s|\.\s|\.$|\n")
_NOT = re.compile(r"(?i)\b(?:no|not|non|never|without|zero|un\w*paid|vs|versus|minus|less)\b")
_WORD = re.compile(r"[^\W_]+|[%$€£]")

_UP = (r"profits?|ebitd?a|earnings|net income|operating (?:income|result)|(?:net|group|annual) result|margins?|surplus|revenues?|sales|"
       r"cash ?flow|cash generated|roi|roe|roic|irr|npv|eps|value created|total (?:shareholder )?returns?|answered|satisfaction|"
       r"retention|uptime|availability|productivity|efficiency|quality|savings?|synerg(?:y|ies)|recycling|profitability")
_DOWN = (r"costs?|expenses?|expenditure|spend|emissions?|churn|complaints?|defects?|errors?|debts?|turnover of staff|"
         r"(?:staff|employee|nurse|teacher|team) turnover|attrition|accidents?|injur(?:y|ies)|incidents?|waste|delays?|downtime|absences?|"
         r"absenteeism|waiting(?: times?| lists?)?|wait(?: times?)?|losses|(?:revenue|sales|profit|net|operating|credit|heat|water) loss|"
         r"deaths?|backlogs?|overruns?|deficits?|tax(?:es)?|cost[- ]to[- ]income ratio|cost[- /]income ratio|loss ratio")
_KNOWN = re.compile(rf"(?i)(?<![\w-])(?:(?P<up>{_UP})|(?P<down>{_DOWN}))(?!\w)")
_CLEAR = re.compile(r"(?i)\b(?:on[ -]time|first[- ]time fix|return on (?:\w+ )?(?:equity|capital|assets?|investments?|sales|employed))\b")
# after the measure: words that change nothing, words that turn a bad thing good, words that turn a good one bad
_SAME = re.compile(r"(?i)^(?:rates?|ratios?|levels?|index|scores?|growth|inflation|increases?|rise|totals?|figures?|performance|results?|"
                   r"changes?|bridge|walk|movements?|development|trends?|bill|values?|volumes?|amounts?|numbers?|counts?|intensity|"
                   r"times?|hours|days|today|now|years?|months?|quarters?|weeks?|annual|adjusted|underlying|actuals?|unit|"
                   r"usd|eur|gbp|sar|aed|egp|chf|jpy|million|billion|thousand|m|mn|bn|k|kt|mt|t|tonnes|gwh|mwh|pp|points|[%$€£]|\d\w*|"
                   r"fy\d*|[qh]\d)$")
_TURN_BAD = re.compile(r"(?i)^(?:savings?|saved|avoided|avoidance|resolved|resolution|repaid|repayments?|recycled|recycling|reduced|reductions?|"
                       r"cuts?|prevented|prevention|eliminated|removed|abated|abatement|offset|captured|recovered|recovery|settled|closed|"
                       r"handled|answered|diverted|free)$")
_TURN_GOOD = re.compile(r"(?i)^(?:lost|loss|declines?|falls?|drops?|reductions?|cuts?|erosion|leakage|shortfalls?|foregone|forgone)$")
_LESS = {-1: re.compile(r"(?i)\b(?:avoided|reduced|saved|recycled|prevented|eliminated|lower|fewer)\b"),      # "lost-time injuries" are bad
         1: re.compile(r"(?i)\b(?:reduced|lower|fewer|lost|foregone|forgone)\b")}
_PASS_ON = re.compile(r"(?i)\b(?:numbers?|levels?|values?|volumes?|rates?|amounts?|totals?|averages?|changes?|increases?|rise|growth|costs? and|"
                      r"drivers?|components?|breakdown|movements?|development)$")           # "number of complaints" is about complaints
_CUT_OF = re.compile(r"(?i)\b(?:reductions?|cuts?|falls?|drops?|declines?|decreases?|savings?)$")
_JOINED = re.compile(r"(?i)sales (?:and|&) marketing|sales,? general (?:and|&) admin\w*|profits? (?:or|and|/|&) loss(?:es)?")

_AR_UP = r"ربح|أرباح|هامش|هوامش|دخل|إيراد|إيرادات|مبيعات|رضا|إنتاجية|جودة"
_AR_DOWN = r"تكلفة|تكاليف|انبعاثات|شكاوى|مصروفات|ديون|دين|خسائر|حوادث|أخطاء|هدر"
_AR_SAME = r"صافي|إجمالي|عدد|معدل|نسبة|متوسط|حجم|قيمة|تغير|نمو|مستوى|مجموع|درجة|تقييم|في"
_AR_CUT = r"خفض|انخفاض|تخفيض|تراجع|توفير|وفورات|وفر|تقليل|تجنب|وقف"
_AR_DONE = r"مسدد|معالج|متجنب|معاد|محلول|مغلق|مسترد"


def _arabic(t: str):
    """An Arabic name starts with its measure: "تكلفة الطاقة", "خفض التكاليف"."""
    words = [re.sub(r"^(?:و|ب|ل)?ال", "", w) for w in re.findall(r"\w+", t)]
    sign = 1
    for i, w in enumerate(words):
        if re.fullmatch(_AR_SAME, w):
            continue
        if re.fullmatch(_AR_CUT, w):
            sign = -sign
            continue
        up, down = re.fullmatch(_AR_UP, w), re.fullmatch(_AR_DOWN, w)
        if down and any(re.match(_AR_DONE, x) for x in words[i + 1:i + 3]):
            sign = -sign
        return (sign if up else -sign, True) if up or down else (0, False)
    return 0, False


def _judge(t: str, one: bool):
    """(1 good, -1 bad, 0 not known; whether a measure is named at all)."""
    if _AR.search(t):
        return _arabic(t)
    t = " " + re.sub(r"^\W+", "", re.sub(r"\s+", " ", t)) + " "
    if re.search(r"(?i)profits? (?:or|and|/|&) loss", t):
        return 1, True
    t = _JOINED.sub("operating", t)
    named = bool(_KNOWN.search(t))
    if re.search(r"(?i)\bat[ -]risk\b", t):
        return 0, named
    m = re.search(r"(?i)\s(of|in)\s", t)
    end = _END.search(t)
    if m and end and end.start() == m.start():
        head = t[:m.start()]
        if _PASS_ON.search(head):
            return _judge(t[m.end():], one)
        if _CUT_OF.search(head):
            v, n = _judge(t[m.end():], one)
            return -v, n
    clear = _CLEAR.search(t)
    if clear and not _NOT.search(t) and not _KNOWN.search(t[:clear.start()]):
        return 1, True
    core, rest = (t[:end.start()], t[end.start():]) if end else (t, "")
    sides = re.split(r"(?i)\s(?:and|&|plus)\s", core)
    if len(sides) > 1:                                     # "costs and revenue"; "fuel and energy costs" is one measure
        got = [_name(x) for x in sides]
        if any(v and v != got[-1][0] or (not v and (one or n)) for v, n in got[:-1]):
            return 0, named
        return got[-1]
    v, n = _name(core)
    more = _KNOWN.search(re.sub(r"(?i)(?:%|share|percent(?:age)?|in|as) (?:of )?\w+", "", rest)) if rest.startswith(",") else None
    if v and more and (1 if more.group("up") else -1) != v:      # "costs, sales and profit"
        return 0, True
    return v, n


def _name(core: str):
    hits = list(_KNOWN.finditer(core))
    if not hits or _NOT.search(core):
        return 0, bool(hits)
    m = hits[-1]
    v = 1 if m.group("up") else -1
    if re.fullmatch(r"(?i)backlogs?", m.group(0)) and re.search(r"(?i)\border(?:s|ed)?\b", core):    # work already sold
        return 0, True
    for w in _WORD.findall(core[m.end():]):
        if _SAME.match(w):
            continue
        if (_TURN_BAD if v < 0 else _TURN_GOOD).match(w):
            v = -v
            continue
        return 0, True
    return (-v if _LESS[1 if m.group("up") else -1].search(core[:m.start()]) else v), True


def good_up(name, *lines) -> int:
    """Whether a rise is good (1), bad (-1) or not known (0). `name`: the series, the row or the measure itself. The other
    lines (a subtitle, a column's heading) are asked only when the name speaks of no measure ("Change", "North", "USD m")."""
    v, named = _judge(str(name or ""), False)
    if v or named:
        return v
    for line in "\n".join(str(x or "") for x in lines).split("\n"):
        v, named = _judge(line, True)
        if v or named:
            return v
    return 0


# ------------------------------------------------------------------ high, medium, low
_GOOD_HIGH = r"confidence|readiness|maturity|quality|satisfaction|compliance|resilience"
_BAD_HIGH = r"risks?|threats?|severity|vulnerabilit(?:y|ies)|hazards?|danger"
_CHANCE = re.compile(r"(?i)\b(?:likelihood|probability|chances?|odds)\b|احتمال|احتمالية")
_CHANCE_GOOD = re.compile(r"(?i)\b(?:win|wins|winning|won|success|clos(?:e|ing)|award|conversion|approval|renewal|recovery)\b|النجاح|نجاح|الفوز|فوز")
_CHANCE_BAD = re.compile(r"(?i)\b(?:risks?|default|delays?|fail(?:ure|ing|s)?|loss(?:es)?|breach|churn|fraud|overruns?|injur(?:y|ies)|accidents?|"
                         r"outages?|floods?|strikes?|death|infection|errors?|harm|attack)\b|التعثر|الفشل|فشل|التأخير|تأخير|الخطر|المخاطر")
_IN_REGISTER = re.compile(r"(?i)^(?:\w+ ){0,2}(?:impact|consequences?|ratings?|scores?|levels?|effect)$|^(?:ال)?(?:أثر|تأثير|تقييم|درجة|مستوى)\b")
_RATED = re.compile(r"(?i)^(?:ratings?|levels?|scores?|grades?|class|category|band|index|status|today|now|years?|current|exposure|\d\w*)$")
_AR_RISK = re.compile(r"^(?:(?:مستوى|درجة|تقييم|نسبة|تصنيف)\s+)?(?:ال)?(?:خطر|مخاطر|خطورة|مخاطرة)(?!\w)")
_AR_GOOD = re.compile(r"^(?:(?:مستوى|درجة|تقييم|نسبة)\s+)?(?:ال)?(?:ثقة|جاهزية|نضج|جودة|رضا)(?!\w)")
_HEAD_OF = re.compile(r"(?i)^(?:overall |current )?(?:levels?|degree|ratings?|scores?|extent) of ")
_RISKS = re.compile(r"(?i)\b(?:risks|threats|hazards)$|^(?:ال)?(?:مخاطر)(?!\w)")
_PLACE = re.compile(r"(?i)\b(?:quarter|month|year|week|region|country|city|site|team|unit|division|department|project|programme|program|area|"
                    r"function|owner|stream|workstream|category|type|source|plant|office)s?\b|القسم|المنطقة|المشروع|الربع|السنة|الشهر")


def _core(t: str) -> str:
    t = re.sub(r"\s+", " ", str(t or "")).strip().strip("*").strip()
    m = _END.search(t + " ")
    return (t[:m.start()] if m else t).strip()


def polarity(head: str, register: bool = False) -> int:
    """What "high" means under a heading: 1 good, -1 bad, 0 not known. `register`: the rows are risks, so a high impact,
    rating or probability is bad there. Everywhere else a high impact is as often the good news."""
    h = _HEAD_OF.sub("", re.sub(r"\s+", " ", str(head or "")).strip())
    if re.search(r"(?i)\bat[ -]risk\b|risk\s*[/&]\s*(?:return|reward)", h):
        return 0
    if _CHANCE.search(h):
        return -1 if _CHANCE_BAD.search(h) else 1 if _CHANCE_GOOD.search(h) else -1 if register else 0
    if _AR_RISK.match(h):
        return -1
    if _AR_GOOD.match(h):
        return 1
    core = _core(h)
    hits = list(re.finditer(rf"(?i)\b(?:(?P<good>{_GOOD_HIGH})|(?P<bad>{_BAD_HIGH}))\b", core))
    if hits:
        rated = all(_RATED.match(w) for w in _WORD.findall(core[hits[-1].end():]))
        return 0 if not rated else 1 if hits[-1].group("good") else -1
    return -1 if register and _IN_REGISTER.search(core) else 0


def is_register(cols: list, words: list) -> bool:
    """Whether a table lists risks. `words[j]`: column j holds descriptions, not ratings or figures. The rows of
    "Initiative, Impact, Ease, Risk" are initiatives, whatever the last column or the page's title says."""
    names = [_core(c) for c in cols]
    first = next((j for j, c in enumerate(names) if not re.fullmatch(r"(?i)#|no\.?|nr\.?|id|ref(?:erence)?|رقم|م|", c)), None)
    said = [j for j, c in enumerate(names) if words[j] and polarity(c) < 0 and not _CHANCE.search(c)]
    return first in said or bool(said) and any(_CHANCE.search(c) for c in cols)


def scale(context: str) -> int:
    """What "high" means for series named High, Medium and Low: only a line that names the scale says it ("Defects by
    severity", "Risk rating"). "Loans by income group" is a scale of something else, whatever the title adds."""
    for line in re.split(r"\n|(?<=\w)\.\s", str(context or "")):
        line = re.sub(r"\s+", " ", line).strip()
        by = re.search(r"(?i)\bby\s+([^,;:(]+)|(?:حسب|وفق)\s+([^،,;:(]+)", line)
        if by:
            what, of = (by.group(1) or by.group(2)).strip(), line[:by.start()].strip()
            risks = bool(_RISKS.search(_core(of)))
            p = polarity(what, risks) if not re.search(r"(?i)\s(?:and|&)\s", what) or re.search(r"(?i)severity|\brisk (?:rating|level|score)$", what) \
                else 0
            return p or (-1 if risks and _PLACE.search(what) else 0)
        if re.search(r"(?i)[,(]\s*(?:average|mean|score|index|out of|%)", line):      # a figure for each group, not a count of ratings
            continue
        core = _core(line)
        n = len(core.split())
        if n <= 4 and _RISKS.search(core) or n <= 3 and re.search(r"(?i)^risk$|severity$|\brisk (?:rating|level|score|class|category|band)s?$", core) \
                or n <= 2 and (polarity(core) > 0 or _AR_RISK.match(core)):
            return polarity(core)
        if _CHANCE.search(line) and n <= 4 and polarity(line):
            return polarity(line)
    return 0


# ------------------------------------------------------------------ positive and negative
_LAB = re.compile(r"(?i)\b(?:infect\w*|covid\w*|virus\w*|viral|swabs?|screen\w*|tests?|tested|testing|antibod\w*|hiv|malaria|tb|tuberculosis|"
                  r"hepatitis|rh|blood|samples?|diagnos\w*|pregnan\w*|pcr|smears?|biops\w*|cancer|allerg\w*|cultures?|sero\w*)\b|"
                  r"فحص|فحوص|اختبار|تحليل|تحاليل|إصابة|إصابات|ملاريا|فيروس|عينات|عينة|الدم")
_OPINION = re.compile(r"(?i)\b(?:sentiment|feedback|reviews?|opinions?|views?|comments?|mentions?|tone|attitudes?|perceptions?|reactions?|"
                      r"replies|responses?|survey|outlook|experiences?|impressions?|coverage|cash ?flow|balance|impact|effects?|contribution)\b|"
                      r"رأي|آراء|انطباع|مشاعر|تعليقات|تدفق")
_POS_NEG = re.compile(r"(?i)\b(?:positives?|negatives?)\b|إيجابي|سلبي")
_BETWEEN = re.compile(r"(?i)\b(?:neutral|mixed|very|strongly|highly)\b|محايد")


def is_result(names: list, *context) -> bool:
    """"Positive" and "negative" as the result of a test, where positive is no good news. They are a judgement only
    where something says so: an opinion is measured, or "neutral" stands between them."""
    said = " ".join(str(n) for n in names)
    if not _POS_NEG.search(said):
        return False
    about = f"{said} {' '.join(str(c or '') for c in context)}"
    return bool(_LAB.search(about)) or not (_BETWEEN.search(said) or _OPINION.search(about))
