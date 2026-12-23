"""Which deck the request asks for: a pitch, a sales deck, a lesson, a training day, a family occasion, or none of these.

The words alone do not say. "A lesson for my year 8 class" is a lesson; "a business plan for a kids clothing brand", "two
providers for our training course" and "results of the memorial park operator" only speak of children, training and a
memorial. So the kind is read from what is asked to be MADE and FOR WHOM: the deck's own name ("training day slides"), what
it is for ("slides for my dad's funeral"), or what it does ("teach my kids about money"). A word that is only the deck's
subject, or that goes on into another thing ("wedding season", "sales pitch win rate"), decides nothing.

When in doubt it is no occasion: a business deck planned as a lesson loses its summary, its sources and its answer, while a
lesson planned as an explainer is only plainer than it could be.

    kind_of(brief) -> "pitch" | "sales" | "teaching" | "training" | "occasion" | ""
    head(brief)    -> the request itself, without the files' text and the settled answers
    reader(brief)  -> who the deck is for, in the request's words; "" when it does not say"""
from __future__ import annotations

import re


def head(brief: str) -> str:
    """The request itself: without the attached files' text and the line of settled answers under it."""
    t = str(brief or "").split("\n--- ", 1)[0]
    return re.split(r"\n\nBrief: ", t, maxsplit=1)[0]


def _rx(text: str) -> re.Pattern:
    return re.compile(text, re.I)


# ---------------------------------------------------------------------------------------------------- parts of a request
_DECK = r"(?:decks?|slides?|slide ?shows?|presentations?|power ?points?|pptx?|keynote)"
# how a request begins, up to the thing it asks for: "Please make me a short 8-slide deck for a ..."
_ASK = (r"^\W*(?:(?:please|can|could|would|you|i|we|i'm|need|want|like|have|to|make|create|build|prepare|write|design|do|draft|produce|"
        r"generate|put|together|give|help|me|us|a|an|the|my|our|some|short|simple|quick|new|full|for|of|\d+(?:[- ]slides?)?|slide|"
        + _DECK + r")\s+)*")
_NOT_NAME = (r"(?!(?:on|about|of|for|in|at|by|from|with|and|or|to|the|how|what|why|which|explain|review|analy\w+|compar\w+|update|results?|"
             r"memo|report|study|plan|proposal|one|key|main|biggest|q[1-4])\b)")


def _words(n: int) -> str:
    """Up to n words that only describe what follows."""
    return rf"(?:{_NOT_NAME}[\w'\u2019&.-]+\s+){{0,{n}}}?"


# the phrase ends here: the next word starts something else, it is no part of a longer name ("class action", "kids brand")
_ENDS = (r"(?=\s*(?:$|[.,;:!?()\"\u2026]|\s[-\u2013\u2014]\s|(?:on|about|of|in|at|to|for|with|by|from|who|that|and|or|is|was|are|next|this|"
         r"last|how|why|what|where|when|explaining|covering|showing|please|aged|before|after|tomorrow|today|tonight|\d+ slides)\b))")

# ------------------------------------------------------------------------------- a choice, a report or a study, not an event
_CHOICE = _rx(r"\b(?<!how to )(?:decid(?:e|ing) (?:between|whether|if|on|which)|choos(?:e|ing) (?:between|one|which|a |an |the )|pick one|"
              r"select one)|^\W*(?:and |then |please |help (?:me|us) (?:to )?)?(?:decide|choose|pick|compare|recommend)\b|\bto choose\b(?<!how to choose)|"
              r"\brecommend(?:ation)?s?\b|\boptions\b|\bpros and cons\b|\bshould (?:we|i)\b|\bwhether (?:to|we)\b|\bgo/no-go\b")
_CHOICE_IN_CLASS = _rx(r"\boptions and (?:an? |your |my )?recommendation|\brecommend (?:one|an option)\b|\bdecide (?:between|whether we)\b|\bchoose (?:between|one)\b|\bshould we (?:buy|fund|build)\b")
_FOR_DECIDERS = _rx(r"\b(?:board|leadership|steering|executive|committee|approv(?:e|al)|business case)\b")
_STUDY = _rx(r"\b(?:updates?|results?|progress|attendance|completion|budget\w*|proposal|providers?|vendors?|suppliers?|roi|return on|markets?|"
             r"which of|review of|analysis|win rate|churn|quarter\w*|q[1-4]|why (?:did|is|are|has|have)|diagnos\w*|customers?|clients?|fell|rose|grew|dropped)\b|"
             r"\bcosts? (?:of|per)\b")
_SELLING_IS = _rx(r"\b(?:updates?|results?|win rate|churn|quarter\w*|monthly|annual|q[1-4]|20\d\d|by region|why (?:did|is|are|has|have)|"
                  r"diagnos\w*|analysis|review)\b")
_MONEY = _rx(r"[$\u20ac\u00a3]|\b(?:usd|eur|gbp|egp|sar|aed|revenues?|sales|profits?|margins?|budget\w*|costs?|pric(?:e|es|ing)|fees?|tuition|"
             r"markets?|marketing|brands?|compan(?:y|ies)|business(?:es)?|customers?|clients?|suppliers?|strateg\w+|competit\w+|industr\w+|"
             r"invest\w*|launch\w*|apps?|products?|software|buy\w*|purchas\w*|plans?|proposal|results?|updates?|services?|account|enrol\w*|"
             r"options|bookings?|packages?)\b")

# -------------------------------------------------------------------------------------------------------- a family occasion
_EVENT = (r"(?:(?:(?:golden|silver|diamond|ruby|pearl|wedding) )?anniversary|wedding|engagement|birthday|memorial|funeral|eulogy|wake|"
          r"celebration of life|baby shower|(?:bar|bat) mitzvah|christening|baptism|graduation|retirement|farewell|family reunion|"
          r"(?:hen|stag) (?:do|party)|quincea\u00f1era)(?:\s+(?:reception|party|ceremony|dinner|lunch|celebration|service|day|do|send-off|"
          r"breakfast|mass|speech))?")
_KIN = (r"(?:mum|mom|mother|dad|father|parents?|grand\w+|gran|nan|wife|husband|partner|son|daughter|kids?|child(?:ren)?|sister|brother|"
        r"siblings?|aunt\w*|uncle|cousin|niece|nephew|friends?|fianc\u00e9e?|bride|groom|in-laws)")
_ORG = _rx(r"\b(?:compan\w+|firm|business|brand|shops?|stores?|hotels?|bank|customers?|clients?|guests'|users?|members?|agency|charity|club|city|"
           r"country|university|restaurant|product|app|operator|chain|plant|factory|fleet|ship|system|line)(?:'s|\u2019s|s'|s\u2019)?\b")
_MINE = _rx(rf"\b(?:my|our)\s+(?P<who>{_words(4)})(?P<what>{_EVENT}){_ENDS}")
_THEIRS = _rx(rf"\b{_DECK}\s+(?:for|of|at|to celebrate)\s+(?:the |a |an |his |her |their )?"
              rf"(?P<who>(?:(?!(?:on|about|for|in|at|with|the|to)\b)[\w'\u2019.-]+\s+){{0,6}}?)(?P<what>{_EVENT}){_ENDS}")
_ITS_SHOW = _rx(rf"{_ASK}(?P<who>{_words(3)})(?P<what>{_EVENT})\s+(?:{_DECK}|toast|tribute|video){_ENDS}")
_AGE = _rx(rf"\b(?:my|our)\s+(?:[\w-]+\s+){{0,2}}?{_KIN}(?:'s|\u2019s|'|\u2019)\s+(?:\d+(?:st|nd|rd|th)|big day){_ENDS}")
# words with another meaning at work ("client engagement", "the retirement of the plant"): a party for it, or somebody's own
_TWO_SENSES = _rx(r"^(?:engagement|retirement|farewell|wake)$")
_SOMEBODY = _rx(rf"\b(?:{_KIN}|colleague|team ?mate|boss|coach|teacher|manager|founder)\b|\b(?!(?:its|it)\b)[\w-]+(?:'s|s')\s")
_FAMILY = _rx(rf"\b(?:married|wed|wedding|golden|silver|diamond|couple|in love|{_KIN})\b")
_AFFAIR = _rx(r"\b(?:revenues?|bookings?|sales|markets?|investors?|ebitda|budget\w*|costs?|pric(?:e|es|ing)|strateg\w+|business (?:plan|case)|"
              r"quarter\w*|results?|updates?|forecasts?|attendance|sponsors?|packages?|logistics|proposal|clients?|customers?|spending|"
              r"how to|plan(?:ning|ner)?|vendors?|suppliers?)\b|^\W*(?:which|why|should|explain)\b")


def _family(sents: list[str], text: str) -> bool:
    for i, s in enumerate(sents):
        if (i and not re.search(rf"(?i)\b{_DECK}\b", s)) or _AFFAIR.search(s):
            continue
        if _AGE.search(s):
            return True
        for rx in (_MINE, _THEIRS, _ITS_SHOW):
            for m in rx.finditer(s):
                who, what = m.group("who"), m.group("what")
                if _ORG.search(who) and not re.search(rf"(?i)\b{_KIN}\b", who):    # "the user's sister's wedding" is one
                    continue
                if rx is _THEIRS and what[:1].isupper() and not re.search(r"['\u2019]", who):
                    continue                                 # "the Lincoln Memorial" is a place
                if _TWO_SENSES.search(what) and not _SOMEBODY.search(who if rx is not _ITS_SHOW else s):
                    continue
                if "anniversary" in what.lower() and not _FAMILY.search(who + what) and not _FAMILY.search(text):
                    continue                                 # a firm has anniversaries too
                return True
    return False


# --------------------------------------------------------------------------------------------------- a lesson, a training day
_AGED = r"(?:\d{1,2}(?:\s*(?:to|-)\s*\d{1,2})?[- ]year[- ]olds?)"
_CLASS = (rf"(?:(?:(?:year|grade|form) \d{{1,2}}|\d{{1,2}}(?:st|nd|rd|th) grade)(?:\s+(?:[\w-]+\s+)?(?:class|pupils?|students?|kids|children))?|class|"
          rf"classroom|pupils?|\w+ graders?|sixth form(?:ers)?|{_AGED})")
# a university speaks to "students" about fees and campus life too: only one's own, or a school's, are a class
_YOUNG = r"(?:(?:(?<=my )|(?<=school ))(?:students?|undergraduates|learners)|kids|children)"
_DESCRIBED = (r"(?:(?!(?:asset|share|first|business|world|premium|luxury|middle|on|about|of|and|the|to|in|with|for|investors?|board)\b)"
              r"[\w'\u2019-]+\s+){0,4}?")
_WHOSE = r"(?:(?:my|our|the|a|an|his|her|their)\s+)?"
_LESSON = _rx(rf"{_ASK}{_words(1)}(?:lesson|lecture)(?:\s+(?:plan|notes|{_DECK}))?\s*(?:on|about|in|:|for(?! (?:\w+ )?(?:board|leaders\w*|managers|management|us|companies|investors)\b))")
_FOR_CLASS = _rx(rf"\b{_DECK}\s+for\s+{_WHOSE}{_DESCRIBED}{_CLASS}{_ENDS}")
_FOR_YOUNG = _rx(rf"\b{_DECK}\s+for\s+{_WHOSE}{_DESCRIBED}{_YOUNG}{_ENDS}")
_ON_FOR_CLASS = _rx(rf"\b{_DECK}\s+(?:on|about)\s[^.:;]{{2,120}}?\sfor\s+(?:(?:my|our|the|a)\s+{_DESCRIBED}{_CLASS}|{_CLASS}|my\s+{_DESCRIBED}{_YOUNG}){_ENDS}")
_TEACH = _rx(rf"{_ASK}(?:teach\s+{_WHOSE}{_DESCRIBED}(?:{_CLASS}|{_YOUNG}){_ENDS}|explain\s[^.:;]{{2,90}}?\s(?:to|for)\s+{_WHOSE}{_DESCRIBED}"
             rf"(?:{_CLASS}|{_YOUNG}){_ENDS})")
_SCHOOL = _rx(rf"{_ASK}(?:[\w-]+['\u2019]s\s+)?(?:school (?:project|presentation|report|assembly)|book report)\s*(?:on|about|:|,|\.|$)")

_TRAIN = r"(?:(?:safety |health and safety )?(?:training|induction|onboarding)|toolbox talk|(?:safety|first[- ]aid) (?:briefing|talk|workshop))"
_PART = r"(?:\s+(?:day|session|course|programme?|module|workshop|pack|talk|briefing))?"
_TRAIN_SLIDES = _rx(rf"{_ASK}{_words(2)}{_TRAIN}{_PART}\s+(?:{_DECK}|materials?){_ENDS}")
_FOR_TRAINING = _rx(rf"\b{_DECK}\s+for\s+{_WHOSE}{_words(3)}{_TRAIN}{_PART}{_ENDS}")
_TRAINING_ON = _rx(rf"{_ASK}{_words(1)}{_TRAIN}{_PART}\s*(?:for|on|about|:)")
_WORKERS = r"(?:staff|team|starters|hires|employees|drivers|volunteers|managers|crew|cashiers|nurses|joiners|recruits|operators|workers)"
_DO_TRAIN = _rx(rf"{_ASK}(?:train\s+(?:our|the|new|my|all)\s+(?:[\w-]+\s+){{0,2}}?{_WORKERS}\b|(?:show|teach)\s+(?:our |the |my )?(?:new )?"
                rf"{_WORKERS}\s+how to\b)")
# People meet in a workshop to work: on a strategy, a plan, a list of risks. It trains them only when what it is on is a skill
_WORKSHOP = _rx(rf"(?:{_ASK}{_words(2)}|\b{_DECK}\s+for\s+{_WHOSE}{_words(2)})workshop\s+(?:{_DECK}\s+)?(?:for\s+[^.:;]{{2,50}}?\s)?(?:on|about|in)\s+"
                r"(?:how to\b|(?:[\w-]+\s+){0,2}?(?:skills|techniques|first aid)\b|(?:better |good |effective )?(?:giving|receiving|writing|speaking|"
                r"listening|presenting|coaching|mentoring|delegating|interviewing|handling|lifting|using|public speaking|time management)\b|"
                r"manag(?:ing|ement of) (?:your |difficult |stress|time|conflict|people))")
_WORK = _rx(r"\b(?:priorit\w+|roadmaps?|mergers?|integration|risks?|restructur\w+|forecasts?|scope|targets?|kpis?|decisions?)\b")

# ------------------------------------------------------------------------------------------------- a pitch, a sales deck
_SUM = (r"(?:(?:up to|about|around|another|our first)\s+)?(?:(?:[$\u20ac\u00a3]|(?:usd|eur|gbp|egp|sar|aed)\s?)\s?\d|\d[\d.,]*\s?(?:m|k|bn|million|thousand|"
        r"billion)?\s?(?:usd|eur|gbp|egp|sar|aed|dollars|euros|pounds|riyals|dirhams)\b|(?:an?\s+|our\s+)?(?:pre-?seed|seed|series [a-d]|funding|"
        r"investment|angel)\b(?: round)?|(?:money|capital|funds|funding|investment)\b)")
_DEBT = r"(?![^.;]{0,40}\b(?:bonds?|debt|loans?|sukuk|notes)\b)"
_WE_RAISE = _rx(rf"\b(?:(?:we|i)(?:\s+(?:are|am)|['\u2019](?:re|m))?(?:\s+(?:now|currently|looking to|want to|need to|hope to|plan to))?|(?:our|my)\s+(?:[\w-]+\s+)"
                rf"{{1,3}}?is)\s+rais(?:e|ing)\s+{_SUM}{_DEBT}")
_THEY_RAISE = _rx(rf"\brais(?:ing|es)\s+{_SUM}{_DEBT}")
_BACKERS = r"(?:investors?|vcs?|(?:business )?angels?|venture (?:capital )?funds?)"
_FOR_BACKERS = _rx(rf"\b(?:{_DECK}|pitch)\s+(?:for|to)\s+{_WHOSE}{_words(3)}{_BACKERS}{_ENDS}|\binvestor {_DECK}{_ENDS}")
_PITCH = _rx(rf"{_ASK}{_words(4)}pitch ?(?:decks?|{_DECK}){_ENDS}|{_ASK}{_words(3)}(?:investor pitch{_ENDS}|pitch (?:to|for)\s+{_words(3)}{_BACKERS}{_ENDS})|"
             rf"{_ASK}{_words(2)}(?:pre-?seed|seed|series [a-d]|fundraising|fund-raising)(?: round)?\s+{_DECK}{_ENDS}|"
             rf"\b{_DECK}\s+to\s+(?:raise\s+{_SUM}{_DEBT}|(?:get|persuade|convince|win)\s+{_words(3)}{_BACKERS}\b)")
_BUYERS = r"(?:customers?|clients?|buyers?|prospects?|owners?)"
_SALES = _rx(rf"{_ASK}{_words(3)}sales (?:deck|pitch|slides){_ENDS}|{_ASK}{_words(3)}pitch (?:to|for)\s+{_words(3)}{_BUYERS}{_ENDS}|"
             rf"\b{_BUYERS}\b[^.;]{{0,40}}\bswitch to (?:our|us)\b|{_ASK}(?:persuade|convince|win over)\s+(?:\w+\s+){{0,3}}?{_BUYERS}\s+to\b")

# ------------------------------------------------------------------------------------------------------------- in Arabic
# Arabic writes "for" and "the" onto the word, and one stem opens many words: "for a class" is also how "for a deal", "for a
# page" and "for queues" begin. Every word here is read to its end, and "class" only with what makes it one.
_A_END = r"(?:ي|ه|ها|هم|هما|نا|ك)?\b"
_A_DECK = r"(?:\bعرض(?:ا)?(?: تقديمي(?:ا)?)?(?: قصير(?:ا)?)?|\bشرائح|\bسلايدات|\bبوربوينت|\bباوربوينت)"
_A_REPORT = re.compile(r"نتائج|الربع|أرباح|تحديث|القوائم المالية|قرار|قارن|مقارنة|الخيارات|توصي|هل ن|اختيار مورد")
_A_MONEY = re.compile(r"سوق|إيراد|مبيعات|مورد|خطة|تكلفة|تكاليف|ميزانية|استراتيجي|منافس|أسعار|قاعات|علامة تجارية|تطبيق|صفقة|استحواذ|"
                      r"\bل?شركت(?:نا|ي)\b")
# figures of a business anywhere in the request, for a reader who is not certainly a class
_A_FIGURES = re.compile(r"إيراد|مبيعات|هامش|ربح|أرباح|استحواذ|ميزانية|تكلفة|تكاليف")
_A_GRADE = (r"(?:ال)?(?:أول|ثاني|ثالث|رابع|خامس|سادس|سابع|ثامن|تاسع|عاشر|حادي عشر)(?:ة)?\b(?!\s+من\s+(?:ال)?(?:قياد|مدير|مدراء|إدار|موظف|مسؤول))")
_A_SUBJECT = (r"(?:ال)?(?:علوم|رياضيات|أحياء|فيزياء|كيمياء|تاريخ|جغرافيا|لغة|عربي|إنجليزي|أدب|فنون|رسم|حاسوب|قراءة|دين|موسيقى)(?:ة)?\b")
_A_ROOM = (rf"(?:(?:للصف|لصف|لفصل)\s+(?:{_A_GRADE}|{_A_SUBJECT}|\d{{1,2}}\b|(?:ال)?(?:مدرسي|دراسي|روضة|ابتدائي|إعدادي|ثانوي)\b|"
           r"(?:ابني|ابنتي|طلابي|تلاميذي)\b)|(?:لصفي|لفصلي)\b)")
_A_PUPILS = (rf"(?:(?:لطلاب|لطالبات|لتلاميذ)(?:ي\b|\s+(?:ال)?(?:صف|مدرس|{_A_GRADE}|ثانوي|ابتدائي|إعدادي))|(?:لتلاميذ|لأطفالي)\b|" + _A_ROOM + ")")
_A_YOUNG = r"(?:(?:لطلاب|لطالبات|للأطفال|لأطفال)\b)"
_A_NAMED = (r"(?:^\W*|\b(?:اعمل|أنشئ|جهز|حضر|اكتب|أريد|أحتاج|شرائح|عرض)(?:ا)?\s+(?:ل)?)")
_A_ON = r"(?:(?:عن|في|حول)\b|ل(?!\s|مجلس|لإدارة|إدارة|لمدير|لمدراء|لقياد|قياد|لمساهم|لشرك|شرك))"
_A_LESSON = re.compile(_A_NAMED + r"(?:(?:درس|محاضرة)(?:ا)?\s+(?:(?!مستفاد|جدوى|مهم)\w+\s+)?" + _A_ON
                       + rf"|حصة\s+(?:(?:{_A_SUBJECT}|قصيرة|تفاعلية|مراجعة)\s+)?(?:{_A_ROOM}\s+)?(?:عن|حول)\b)")
_A_CLASS = re.compile(_A_DECK + rf"\s+(?:{_A_PUPILS}|عن\s.{{2,80}}?\s{_A_PUPILS})|^\W*(?:اشرح|علم)\s.{{2,80}}?\s{_A_PUPILS}")
_A_FOR_YOUNG = re.compile(_A_DECK + rf"\s+{_A_YOUNG}|^\W*(?:اشرح|علم)\s.{{2,80}}?\s{_A_YOUNG}")
# a class of companies "graduates" from an accelerator, and a firm has birthdays
_A_FIRMS = r"(?!(?:\s+[^\s.،:]+){0,4}?\s+(?:ال|لل|ل)?(?:شرك(?:ة|ات|تنا|تي)|مسرعة|حاضنة|مؤسسة|بنك|مصنع|علامة|متجر|مشاريع|مشروعات)\b)"
_A_FEAST = re.compile(_A_DECK + r"\s+(?:عن حفل(?:ة)? |بمناسبة |ل|عن (?=عيد ميلاد|ذكرى زواج))?(?:حفل(?:ة)? )?(?:(?:زفاف|عرس|خطوب[ةت]|تأبين|ذكرى زواج)"
                      + _A_END + r"|فرح(?:ي|نا)?\b|(?:تخرج|عيد ميلاد)" + _A_END + _A_FIRMS + ")")
_A_SKILL = r"(?:كيف(?:ية)?|مهارات|إدارة الوقت|الإسعافات|السلامة|التواصل|التفاوض|الإلقاء|التعامل مع|استخدام)\b"
_A_TRAINS = r"(?:(?:تدريب|دورة تدريبية|يوم تدريب(?:ي)?)\b|ورشة عمل\s+(?:عن|على|حول|في)\s+" + _A_SKILL + ")"
_A_TRAIN = re.compile(_A_DECK + rf"\s+(?:ل|من أجل )?{_A_TRAINS}|^\W*(?:دورة تدريبية|تدريب)\s+(?:\w+\s+){{0,3}}?(?:عن|على|حول)\b|"
                      rf"^\W*ورشة عمل\s+(?:\w+\s+){{0,2}}?(?:عن|على|حول|في)\s+{_A_SKILL}")
_A_PITCH = re.compile(_A_DECK + r"\s+(?:على ال|لل|إلى ال)مستثمرين\b|\b(?:نجمع|لجمع)\s+.{0,20}(?:دولار|جنيه|ريال|درهم|تمويل)|" + _A_DECK
                      + r"\s+(?:ل)?جولة (?:تمويل|استثمار)")
_A_SALES = re.compile(_A_DECK + r"\s+(?:بيعي\b|بيع |مبيعات ل(?!ل?(?:ربع|عام|سنة|شهر)))")
_A_MARKS = re.compile("[\u064b-\u0652\u0640]")


def _arabic(sents: list[str]) -> str:
    text = _A_MARKS.sub("", " . ".join(sents))
    if _A_REPORT.search(text):
        return ""
    for s in sents:
        s = _A_MARKS.sub("", s)
        life = not _A_MONEY.search(s)
        if life and _A_FEAST.search(s):
            return "occasion"
        if life and (_A_LESSON.search(s) or _A_CLASS.search(s) or _A_FOR_YOUNG.search(s) and not _A_FIGURES.search(text)):
            return "teaching"
        if life and _A_TRAIN.search(s):
            return "training"
        if _A_PITCH.search(s):
            return "pitch"
        if _A_SALES.search(s):
            return "sales"
    return ""


# ------------------------------------------------------------------------------------------------------------ the reading
def kind_of(brief: str) -> str:
    """What the request asks for; "" when it is a deck like any other."""
    text = head(brief).replace("\u2019", "'")
    sents = [s.strip() for s in re.split(r"(?<=[.!?\u061f;])\s+|\n+", text) if s.strip()]
    if re.search(r"[\u0600-\u06ff]", text):
        got = _arabic(sents)
        if got:
            return got
    chooses = any(_CHOICE.search(s) for s in sents if s is sents[0] or re.search(rf"(?i)\b{_DECK}\b|^\W*(?:compare|decide|choose|pick|recommend|should)\b", s))
    if not chooses and _family(sents, text):
        return "occasion"
    raises = any(_THEY_RAISE.search(s) for s in sents)
    for s in sents:
        if not _CHOICE_IN_CLASS.search(s) and (_FOR_CLASS.search(s) or _LESSON.search(s) or (
                not _MONEY.search(s) and any(rx.search(s) for rx in (_FOR_YOUNG, _ON_FOR_CLASS, _TEACH, _SCHOOL)))):
            return "teaching"
        if chooses:
            continue
        if _PITCH.search(s) or not _FOR_DECIDERS.search(s) and (_WE_RAISE.search(s) or raises and _FOR_BACKERS.search(s)):
            return "pitch"
        if _SALES.search(s) and not _SELLING_IS.search(s):
            return "sales"
        if not _STUDY.search(s) and (_TRAIN_SLIDES.search(s) or not _FOR_DECIDERS.search(s) and any(
                rx.search(s) for rx in (_FOR_TRAINING, _TRAINING_ON, _DO_TRAIN)) or _WORKSHOP.search(s) and not any(
                rx.search(text) for rx in (_MONEY, _WORK, _FOR_DECIDERS))):
            return "training"
    return ""


# ------------------------------------------------------------------------------------------------------------ who it is for
_PEOPLE = (r"(?:investors|vcs|angels|owners|class|students|pupils|graders|staff|starters|hires|employees|volunteers|managers|directors|"
           r"customers|clients|buyers|partners|parents|teachers|nurses|doctors|engineers|drivers|farmers|residents|members|guests|donors|"
           r"funders|regulators|suppliers|leaders|analysts|audience|colleagues|council|committee|families|patients|developers|"
           r"journalists|visitors|tourists|founders|kids|children|cashiers|trainees|apprentices|recruits|workers|crew)")
_WHO = rf"(?:the |a |an )?((?:(?!(?:the|a|an|about|on|and|with|to|of|in|at|from|next|this|last)\b)[\w'\u2019-]+ ){{0,5}}?{_PEOPLE}){_ENDS}"
_MADE_FOR = _rx(rf"\b(?:{_DECK}|update|briefing|report|talk|lesson|lecture|lesson plan|training|induction|onboarding|workshop) for {_WHO}")
_ANY_FOR = _rx(rf"\bfor {_WHO}")
_AUDIENCE = _rx(r"\bfor (?:the |an? )?((?:[\w-]+ ){0,2}?audience)\b")
_READER_AR = re.compile(r"(?:^|\s)(?:إلى |ل)(ل?(?:مستثمرين|طلاب|موظفين|عملاء|مديرين)[^.،,:\n]{0,40}?)(?=\s+(?:عن|حول|في|على)\s|[.،,:\n]|$)")


def reader(brief: str) -> str:
    """Who the request says the deck is for, in its own words; "" when it does not say. "For our 400 staff" after a choice of
    providers is who the choice is about, so away from the deck's own name only a lesson or a training day is read that way."""
    t = head(brief)
    kind = kind_of(brief)
    m = _MADE_FOR.search(t) or _AUDIENCE.search(t) or (_ANY_FOR.search(t) if kind in ("teaching", "training") else None)
    if m:
        return " ".join(m.group(1).split())
    m = _READER_AR.search(t) if kind else None
    if m:
        return re.sub("^ل", "ال", m.group(1).strip())
    return "the family and their guests" if kind == "occasion" else ""
