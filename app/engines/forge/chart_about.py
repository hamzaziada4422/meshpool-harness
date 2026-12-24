"""Is a sentence about the measure a chart shows? chart_words asks before it lets a sentence put a mark on the bars.

"The survey response rate beat the target of 75%" fits a satisfaction chart by unit and range, and says nothing about
satisfaction. So the test is not whether a sentence fits, but whether every word of it is accounted for: the bars, the
chart's own measure (its series, subtitle and unit, with the verbs that go with it: a price chart "charges" and is
"cheaper"), or words that name no measure at all (is, above, every, market). One word left over is another subject, and
the mark is left out: a missing line is a small loss, a line for the wrong measure is a false statement.

A chart that nowhere says what it measures (one series called "Value", no subtitle) is read through the slide's words;
only a word that is itself a measure (margin, turnover) stands in the way there.
"""
from __future__ import annotations

import re

from . import chart_math as CM

_AR = re.compile(r"[\u0600-\u06ff]")
_WORD = re.compile(r"[A-Za-z\u00c0-\u024f]+(?:['\u2019][a-z]+)?|[\u0621-\u065f]+")


def stem(word: str) -> str:
    """One form for a word and its plural, possessive, -ed, -ing and -ly ("spans", "span's"; "الإيرادات", "وإيرادات")."""
    w = word.lower().replace("\u2019", "'")
    if _AR.match(w):
        w = re.sub("[\u064b-\u065f]", "", w).replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ى", "ي")
        w = re.sub(r"^[وف]?(?:[بك]?ال|لل)(?=.{2})", "", w) if re.match(r"^[وف]?(?:[بك]?ال|لل).{2}", w) else w
        return re.sub(r"(?<=.{3})(?:هما|هم|ها|ات|ه|ة)$", "", w)
    w = re.sub(r"'(?:s|re|ve|ll)$|'$", "", w)
    if len(w) > 4 and w.endswith("ies"):
        w = w[:-3] + "y"
    elif len(w) > 4 and re.search(r"(?:ss|ch|sh|x)es$", w):
        w = w[:-2]
    elif len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
        w = w[:-1]
    for end in ("ly", "ment", "ing", "ed"):
        if len(w) >= len(end) + 4 and w.endswith(end):
            w = re.sub(r"([bdgmnprt])\1$", r"\1", w[:-len(end)])
            break
    return w[:-1] if len(w) > 5 and w.endswith("e") else w   # "outage"; a short word keeps it: "site" is not "sit"


def _set(text: str) -> frozenset[str]:
    return frozenset(stem(w) for w in text.split())


# words that name no measure: grammar, position, amount, and the plain words for "the things the bars stand for"
_NEUTRAL = _set("""
a an the and or but nor yet so of on in at to by for from with within into onto over under above below between among across
against than as versus vs per via while whereas although though both either neither not no none never nor
is are was were be been being has have had do does did can could will would should must may might
i we our us you your he she his her its their theirs whose what there here that those
all every each any some most many few several only just even still already yet now today currently again also too
one two three four five six seven eight nine ten first second third half twice double doubled triple tripled times
more less fewer most least much far well slightly clearly comfortably narrowly easily nearly almost about around roughly
exactly close closest near nearest barely
high higher highest low lower lowest large larger largest big bigger biggest small smaller smallest great greater greatest
wide wider widest narrow narrower narrowest deep deeper deepest thin thinner strong stronger strongest weak weaker weakest
good better best bad worse worst top bottom
lead leads leading led leader lag lags lagging lagged trail trails trailing behind ahead beat beats beating beaten exceed exceeds
exceeded miss misses missed missing meet meets met pass passes passed clear clears cleared top tops topped surpass surpasses
overtake overtakes overtook overtaken outperform outperforms undercut undercuts match matches short beyond
stand stands sit sits stay stays remain remains rank ranks score scores scored come comes came reach reaches reached
hit hits run runs lie lies hold holds held keep keeps kept get gets got give gives gave take takes took make makes made show shows
post posts record records see sees deliver delivers bring brings generate generates contribute contributes provide provides
receive receives carry carries account accounts add adds compare compares compared set sets
gap difference spread distance level levels figure figures value values result results performance position mark rate reach
together combined total sum other others rest remaining alone overall whole
market markets country countries region regions unit units function functions segment segments division divisions city cities
area areas group groups business businesses channel channels category categories team teams peer peers rival rivals competitor
competitors company companies industry sector place places department departments type types line lines item items
premium discount average mean median benchmark norm target goal threshold hurdle plan budget
year month week day quarter
""") | _set("""
في من على إلى عن مع بين بعد حتى عند لدى و أو ثم لكن بل بينما فيما كما مقابل مقارنة ب ل
هو هي هم كان كانت يكون تكون ليس ليست لا لم لن ما قد هذا هذه ذلك تلك التي الذي أن إن
كل جميع معظم بعض أي كلا كلتا فقط أيضا ما زال زالت الآن اليوم حاليا
واحد اثنان ثلاثة ثلاث أربعة أربع خمسة خمس ستة سبعة ثمانية تسعة عشرة ضعف ضعفي ضعفا مرات مرة نصف
أعلى أقل أكثر أكبر أصغر أدنى أفضل أسوأ أقرب عالية منخفضة كبير صغير فوق تحت دون خلف أمام قبل
تتجاوز يتجاوز تفوق يفوق تتفوق يتفوق تتقدم يتقدم تتصدر يتصدر تتأخر يتأخر تحقق يحقق تبلغ يبلغ البالغ البالغة بلغ بلغت تسجل يسجل
تصل يصل تبقى يبقى تأتي يأتي لديها لديه لديهم تملك يملك منها منه عنها عنه
الفجوة الفرق فارق بفارق مستوى المستوى معدل نتيجة النتيجة قيمة أداء مركز
معا مجتمعة مجتمعين إجمالي مجموع الباقي باقي بقية الأخرى
سوق أسواق دولة دول بلد بلدان منطقة مناطق وحدة وحدات قطاع قطاعات قسم أقسام مدينة مدن فرع فروع قناة قنوات فئة فئات شركة شركات
منافس منافسين متوسط وسيط معيار مستهدف هدف خطة ميزانية
عام سنة شهر أسبوع يوم ربع نقطة نقاط بالمئة مئة
""")
_THINGS = re.compile(r"(?i)\b(?:more|fewer|less|most|fewest|many|twice|double|half|triple|times)\s+(?:as\s+many\s+|the\s+(?:number\s+of\s+)?|of\s+the\s+)?"
                     r"(markets|countries|regions|units|functions|segments|cities|areas|groups|businesses|channels|categories|"
                     r"teams|companies|places|departments|items|lines)\b")   # "more teams than": here it is what is counted
# nouns that are a measure in themselves: in a sentence about another chart they are never decoration
MEASURES = _set("""
margin margins profit profits profitability profitable revenue revenues sale sales cost costs costing price prices pricing priced spend spending expense
ebitda ebit income earnings return returns yield share shares turnover churn retention satisfaction nps loyalty complaint
complaints defect defects error errors accident accidents incident incidents injury injuries absence headcount staff employee
employees employ employs worker workers workforce job jobs hire hires vacancy vacancies salary salaries wage wages pay
productivity productive output production volume volumes order orders customer customers user users member members subscriber
subscribers visitor visitors visit visits passenger passengers traffic footfall store stores shop shops outlet outlets site sites plant plants
capacity utilisation utilization occupancy stock inventory debt cash capital asset assets tax investment investments capex
growth demand supply import imports export exports emission emissions energy water waste carbon speed delivery quality
availability response conversion awareness engagement attendance enrolment population gdp inflation unemployment interest rent
fee fees tariff loan loans deposit deposits claim claims fill backlog
""") | _set("""
هامش ربح أرباح ربحية إيرادات إيراد مبيعات تكلفة تكاليف سعر أسعار إنفاق حصة حصص دوران رضا ولاء شكوى شكاوى أخطاء حوادث
موظف موظفين موظفون عمالة وظائف رواتب أجور إنتاجية إنتاج طلب طلبات عملاء عميل مستخدمين أعضاء زوار زيارات ركاب متجر متاجر مصنع مصانع
طاقة مخزون ديون نقد استثمار استثمارات نمو واردات صادرات انبعاثات جودة تسليم استجابة تحويل حضور سكان تضخم بطالة فائدة إيجار
""")
# measures of which less is better: "ahead" and "meets the target" then point to the shorter bar
LESS_IS_BETTER = _set("""price cost costs spend expense fee time delay wait duration complaint defect error accident incident injury absence churn turnover
attrition waste emission debt leverage vacancy unemployment inflation backlog risk downtime outage crime mortality
سعر تكلفة تكاليف شكوى شكاوى أخطاء حوادث دوران ديون انبعاثات بطالة تضخم""")
# the words that go with a measure: {"price", ...}: words that say it, those that say there is more of it, and less
_GOES_WITH = [(_set(a), _set(b), _set(hi), _set(lo)) for a, b, hi, lo in (
    ("price fee tariff rent charge fare cost سعر أسعار تكلفة", "charge charges price priced cost costs pay pays تكلف يكلف",
     "expensive dear dearer dearest pricier أغلى", "cheap cheaper cheapest أرخص"),
    ("cost spend spending expense budget تكلفة تكاليف إنفاق", "cost costs spend spends spent تنفق ينفق", "expensive أغلى", "cheap cheaper cheapest أرخص"),
    ("sale revenue booking takings مبيعات إيرادات", "sell sells sold selling sale sales revenue revenues earn earns "
     "تبيع يبيع تبيعان مبيعات إيرادات", "outsell outsells", ""),
    ("profit margin return roic roe roce irr ebitda ebit income earnings yield ربح أرباح هامش عائد", "earn earns earned earning profit profitable return "
     "returns تكسب", "", ""),
    ("staff headcount employee workforce worker job fte people موظف موظفين", "staff employee employees people worker workers headcount employ employs توظف", "", ""),
    ("retention churn احتفاظ", "retain retains keep lose loses customer customers member members", "", ""),
    ("satisfaction happiness nps رضا", "satisfied happy happier happiest satisfaction راض", "", ""),
    ("share حصة", "own owns", "", ""), ("span نطاق", "", "", ""),
    ("emission carbon co2 انبعاثات", "emit emits", "dirtier", "cleaner"),
    ("output production volume إنتاج", "produce produces output production volume", "", ""),
    ("consumption usage use استهلاك", "use uses consume consumes تستهلك يستهلك", "", ""),
    ("ev multipl multiple valuation مضاعف", "trade trades traded value valued", "", ""),
    ("active adoption usage", "use uses adopt", "", ""),
    ("debt leverage دين ديون", "owe owes borrow", "", ""), ("age عمر", "", "old older oldest", "young younger youngest"),
    ("time duration wait delay length مدة وقت زمن", "take wait waits need needs",
     "slow slower slowest long longer longest أبطأ أطول", "fast faster fastest quick quicker quickest short shorter shortest أسرع أقصر"))]
_TIME = re.compile(r"(?i)^\W*(?:(?:working|business|calendar)\s+)?(?:years?|months?|weeks?|days?|hours?|hrs?|minutes?|mins?|seconds?|secs?)\b(?!\s*(?:a|per)\b)|^\W*(?:يوم|أيام|ساعة|ساعات|دقيقة|دقائق|شهر|أشهر|أسبوع)(?!\w)")
_PACE = re.compile(r"(?i)\b(?:grow\w*|grew|outgr\w+|outpac\w*|fast|faster|fastest|quicker|quickest|slower|slowest|accelerat\w*|pace|"
                   r"momentum|speed\w*)\b|(?<!\w)[وف]?(?:[نت]نمو|نمت?|نما|(?:ال)?نمو|أسرع|أبطأ|وتيرة|تسارعت?)(?!\w)")
# what a value did over time: up, down, or nothing
UP = re.compile(r"(?i)\b(?:gr[eo]w\w*|rise\w*|rose|rising|increas\w*|climb\w*|jump\w*|surg\w*|doubl\w*|tripl\w*|expand\w*|gain\w*|"
                r"higher|soar\w*|lift\w*|up)\b|(?<!\w)[وف]?(?:[نت]نمو|نمت?|نما|ارتفعت?|[يت]رتفع|زادت?|[يت]زداد|تضاعفت?|[يت]تضاعف|صعدت?)(?!\w)")
DOWN = re.compile(r"(?i)\b(?:fall\w*|fell|drop\w*|declin\w*|decreas\w*|shr[aiu]nk\w*|slid\w*|slump\w*|contract(?:ed|s|ing)|lost|los(?:es|ing)|"
                  r"down|lower|halv\w*|cuts?|cutting|eas(?:ed|es|ing)|reduc\w*|tumbl\w*|collaps\w*|plung\w*|sank|sinks?)\b|"
                  r"(?<!\w)[وف]?(?:انخفضت?|[يت]نخفض|تراجعت?|[يت]تراجع|هبطت?|[يت]هبط|تقلصت?|[يت]تقلص)(?!\w)")
STUCK = re.compile(r"(?i)\b(?:flat\w*|stall\w*|stagna\w*|plateau\w*|unchanged|standstill|stuck|peaked|slow(?:ed|s|ing|down)|"
                   r"level(?:s|led|ed|ling|ing)? (?:off|out)|little changed|los(?:t|es|ing) momentum|(?:ran|run|runs|running) out of steam|"
                   r"sideways|nowhere|tread(?:s|ing) water|(?:run|ran) (?:its|their) course|(?:hit|hits|reached|at|under) (?:a|the|its) ceiling|"
                   r"(?:growth|momentum|spurt|boom|expansion)\b(?:\s+\w+)?\s+(?:(?:has|have|had|is|was|are|were|been|now)\s+)*(?:over(?!\s*\d)|gone|behind us|at an end|history|"
                   r"negligible|came to (?:an end|a halt|a stop)|ground to a halt)|"
                   r"(?:little|hardly any|barely any|scant) (?:growth|change|movement)|all (?:the|its|our) growth (?:came|happened|was) before|"
                   r"(?:no|zero|without|hardly|barely|scarcely|not|no longer|never|n't|stop(?:s|ped)?|ceased(?: to)?|halted)\s+(?:any\s+|been\s+|really\s+|more\s+)?"
                   r"(?:growth|gr[eo]w\w*|ris(?:e|en|ing)|rose|increas\w*|chang\w*|mov\w*|expand\w*|fall\w*|fell|declin\w*|dropp\w*))\b|"
                   r"(?<!\w)[وف]?(?:ثابتة?|ثبتت?|ركود|راكدة?|جمود|توقفت?|[يت]توقف|تباطأت?|[يت]تباطأ|تباطؤ|انتهى|انتهت|[يت]راوح مكانه[ا]?|فقد(?:ت)?\s+\S+\s+زخم\w*|(?:ال)?نمو قبل|لم\s+(?:[يت]نمو?|[يت]رتفع|[يت]زد|[يت]تغير|[يت]تحرك))(?!\w)")
_STEADY = re.compile(r"(?i)\b(?:stable|steady)\b|(?<!\w)(?:مستقرة?|استقرت?)(?!\w)")    # "steady growth" is growth
_GROWTH = re.compile(r"(?i)\b(?:growth|cagr|change|increase|yoy)\b|(?<!\w)(?:ال)?(?:نمو|تغير)(?!\w)")
_VAGUE = _set("""value values series data figure figures amount number count total average mean median level score index rate
net gross annual yearly monthly quarterly customer staff company group market main actual قيمة عدد إجمالي متوسط""")
_NO_NAME = _set("value values series data figure figures amount number count total actual column bar m k b mn bn x pp usd us eur gbp sar aed egp "
                "million billion thousand percent قيمة عدد إجمالي مليون مليار ألف ريال درهم جنيه دولار")    # a subtitle of "$m" names nothing
_YEAR = re.compile(r"(?<!\d)(?:19|20)\d\d(?!\d)")
_FIG = re.compile(r"(?i)(?:\b(?:USD|EUR|GBP|SAR|AED|EGP)\s?|[$€£])?\s?\d[\d,]*(?:\.\d+)?\s?(?:%|٪|(?:percentage points?|points?|pts?|pp|x|times|percent|"
                  r"bn|billion|mn|million|m|k|thousand|b|نقاط|نقطة|ألف|مليون|مليار)(?![A-Za-z\u0600-\u06ff]))?")
_CUT = re.compile(r"(?i)[,;:\u2014\u2013\u060c\u061b]\s+|\s+-\s+|\s+(?:and|but|or|while|whereas|although|though|because|after|as|since|thanks to|"
                  r"even as|despite|بينما|فيما|لكن|رغم|بعد|بسبب)\s+(?!(?:as|than)\b)|\s+(?=و[\u0621-\u064a]{3})")
# "It beat the target": the sentence before says what "it" is
_POINTS_BACK = re.compile(r"(?i)\b(?:it|they|them)\b|^\W*(?:this|that|these|those)\s+(?!year|quarter|month|market|countr|region|unit|group)")
_OTHER_TIME = re.compile(r"(?i)\b(?:last|next|previous|prior|former|earlier|past|ago|then|originally)\b|(?<!\w)(?:الماضي|الماضية|السابق|السابقة|المقبل|القادم)(?!\w)")
_COLS = "\x01"
ABOVE = "\x03"                                             # in `before`: ends what the bullet above says


class About:
    """What one chart measures, and whether a sentence is about it."""

    def __init__(self, chart: dict, slide: dict | None, cats: list[str]):
        s, unit = slide or {}, str(chart.get("unit") or "")
        names = [str(se.get("name") or "") for se in chart.get("series") or [] if isinstance(se, dict)]
        sub = str(s.get("subtitle") or "") if isinstance(s.get("subtitle"), str) else ""
        said = [names[0]] if len(names) == 1 else []
        said += [str(chart.get(k)) for k in ("title", "heading", "name") if isinstance(chart.get(k), str)]
        first = re.split(r"[,:;(]|\s+by\s+|\s+-\s+|\s+حسب\s+", re.sub(r"\*\*", "", sub))[0].strip()
        if first and len(first.split()) <= 8 and not re.search(r"\d|[.!?؟]$", first):
            said.append(first)                             # "Average span of control by unit, direct reports"
        said = [re.split(r"[,(]", t)[0] for t in said]
        self.words = {stem(w) for t in said for w in _WORD.findall(t)} | {stem(w) for w in _WORD.findall(unit) if len(w) > 2}
        self.known = any({stem(w) for w in _WORD.findall(t)} - _NO_NAME for t in said)
        self.heads = {h for h in (_head(t) for t in said) if h}
        self.time = bool(_TIME.search(unit)) or bool(self.words & _GOES_WITH[-1][0])
        self.growth = any(_GROWTH.search(t) for t in said)
        self.higher, self.lower, extra = set(), set(), set()
        multiple = bool(re.match(r"(?i)\s*x\b", unit))     # "trades above the peer average of 10.6x"
        for keys, same, hi, lo in _GOES_WITH:
            if self.heads & keys or self.time and "wait" in keys or multiple and "multipl" in keys:
                extra |= same | hi | lo
                self.higher |= hi
                self.lower |= lo
        self.extra = extra
        # part of the measure's name, and a measure of its own: "Kenya has more customers" is not about satisfaction
        self.loose = {w for w in self.words & MEASURES if w not in self.heads and w not in extra} if self.known else set()
        by = re.search(r"\b(?:by|حسب)\s+([^,;:(]+)", sub)
        self.ctx = {stem(w) for w in _WORD.findall(by.group(1))} if by else set()
        for bit in re.split(r"[,;:]", sub)[1:]:            # "..., Vietnam, USD million": where it is
            if re.fullmatch(r"\s*(?:[A-Z]\w+\s*)+", bit):
                self.ctx |= {stem(w) for w in _WORD.findall(bit)}
        self.ctx |= {stem(c) for c in cats if len(c.split()) == 1}
        self.years = {int(y) for t in [sub, unit, str(s.get("title") or ""), str(s.get("source") or ""), *cats, *names, *said]
                      for y in _YEAR.findall(t.translate(CM._DIGITS))}
        self.periods = CM.all_periods(cats)
        self.cats = cats

    def _blank(self, text: str) -> str:
        from .chart_words import names_in
        for a, b, _ in reversed(names_in(text, self.cats)):
            text = text[:a] + _COLS + re.sub(r"^['\u2019]s\b", "", text[b:])
        return text

    def foreign(self, text: str, measures_only: bool = False) -> list[str]:
        """The words of a sentence that are neither the bars, the chart's measure, nor plain words."""
        t = self._blank(text.translate(CM._DIGITS))
        out = [y for y in _YEAR.findall(t) if int(y) not in self.years]
        if not self.periods:
            out += _OTHER_TIME.findall(t)
        if _POINTS_BACK.search(t):
            out.append("it")
        pace_ok = self.growth or self.periods
        if not pace_ok:
            out += [w for w in _PACE.findall(t) if stem(w) not in self.extra]
        m = _THINGS.search(t)
        if m and stem(m.group(1)) not in self.words:
            out.append(m.group(1))
        words = [(w, {stem(w)} | ({stem(w[1:])} if _AR.match(w) and w[0] in "وفبلك" and len(w) > 3 else set()))
                 for w in _WORD.findall(_FIG.sub(" ", _YEAR.sub(" ", t)))]
        own = self.words | self.extra | self.ctx
        if not any(q & (self.heads | self.extra) for _, q in words):
            own = own - self.loose
        for w, q in words:
            if q & own or pace_ok and _PACE.fullmatch(w) or self.periods and (
                    UP.fullmatch(w) or DOWN.fullmatch(w) or _OTHER_TIME.fullmatch(w)):
                continue
            if q & MEASURES or self.known and not measures_only and not q & _NEUTRAL:
                out.append(w)
        return out

    def names_it(self, text: str) -> bool:
        """Does the text say the chart's measure by name ("satisfaction", not just "customers")?"""
        own = (self.words - _VAGUE - self.loose) | self.heads
        return any(stem(w) in own or _AR.match(w) and stem(w[1:]) in own for w in _WORD.findall(self._blank(text)))

    def scope(self, text: str, needs=None, before: str = "") -> str | None:
        """The part of a sentence that is about the chart's measure: all of it, or the one clause that names the measure
        ("behind on digital reach and SME share"; "Satisfaction beat the target of 75%, thanks to faster repairs").
        `needs`: what that part has to hold (the figure, the comparison). `before`: what was said just before it."""
        if not self.foreign(text):
            if self.names_it(text):
                return text
            # "The target is 82%" after "Fill rate stands at 71%": the bullet before it, then its own lead and sentences
            earlier, _, own = before.rpartition(ABOVE)
            return None if self.foreign(own) or self.foreign(earlier, measures_only=True) else text
        clauses, at = [], 0
        t = self._blank(text)
        for m in _CUT.finditer(t):
            if t[:m.start()].rstrip().endswith(_COLS) and t[m.end():].startswith(_COLS):
                continue                                   # "Kenya and Ghana"
            clauses.append(t[at:m.start()])
            at = m.end()
        clauses.append(t[at:])
        for c in clauses:
            if (needs is None or needs(c)) and self.names_it(c) and not self.foreign(c):
                return c
        return None


def _head(name: str) -> str:
    """The word that says what is measured: "revenue" in "Halden Outdoor revenue", "return" in "Return on capital"."""
    parts = re.split(r"(?i)\s+(?:per|of|on|from|in|to|for|at|as|with|لكل|من|في|على)\s+", name.strip())
    for p in parts:
        ws = [stem(w) for w in _WORD.findall(p)]
        ws = ws[:1] if ws and _AR.search(p) else ws[::-1]  # Arabic puts the head first: "رضا العملاء"
        for w in ws:
            if w not in _NO_NAME and w not in ("averag", "mean", "median"):
                return w
    return ""


# ------------------------------------------------------------------------------------ does a growth arrow fit the slide?
_BY_YEAR = re.compile(r"(?i)(\d+(?:\.\d+)?)\s*(?:%|٪|percent)\s*(?:compound(?:ed)?\s+)?(?:(?:a|per|each|every)\s+year|annual\w*|yearly|p\.a\.|cagr|"
                      r"growth a year|سنوي\w*|في السنة)|\bcagr\s*(?:of|:|is|was)?\s*(\d+(?:\.\d+)?)\s*%|"
                      r"\b(?:gr[eo]w\w*|rose|rising|increas\w*|fell|falling|declin\w*)\b[^.;]*?\baverage (?:rate )?of\s+(\d+(?:\.\d+)?)\s*%")
# "growth has ...": what it has done decides, and only the words for growth that goes on let the arrow stand
_GROWTH_DID = re.compile(r"(?i)\b(?:growth|momentum)\b(?:\s+(?:in|of|at)\s+\w+)?\s+(?P<aux>(?:has|have|had|is|was|are|were)\s+)?(?:(?:been|also|now|since|really|clearly|largely|"
                         r"mostly|mainly|sharply|suddenly|finally)\s+)*(?P<did>[a-z]+)")
_GOES_ON = _set("""continue continues continued continuing accelerate accelerated accelerates accelerating strong stronger strongest steady robust healthy solid
broad resilient drive driven led lead came come comes coming reached reach averaged average doubled picked sped held hold holds holding remain remained remains
stay stayed stays above ahead fast faster high higher highest rapid double tripled exceed exceeded beat outpaced outpace on in from to across by per with
and or modest organic profitable sustained supported fuelled fueled powered based expected set likely about due up positive visible evident real concentrated
spread funded key our every even consistent stable unbroken impressive good great well rate rates story plan plans potential needed required projected
forecast planned needs need topped added brought delivered lifted pushed helped raised widened more""")


def _growth_ended(text: str) -> bool:
    """"Growth has dried up", "growth tailed off": growth is what the clause speaks of, and it does not go on."""
    return any(stem(m.group("did")) not in _GOES_ON and (m.group("aux") or m.group("did").endswith("ed"))
               and not re.match(r"over\s*\d", text[m.start("did"):]) for m in _GROWTH_DID.finditer(text))


def says_moved(text: str) -> int | None:
    """What a clause says a value did: 1 up, -1 down, 0 nothing (flat, stalled, no longer growing); None: it does not say,
    or says both."""
    text = re.sub(r"(?i)\bno signs? of \w+", "", text)      # "growing, with no sign of slowing"
    text = re.sub(r"(?i)(?:\b(?:not|never|yet to)|n't)\s+(?:yet\s+)?(?:slow|stall|stop|paus|end|fad|level)\w*(?:\s+(?:down|off))?", "", text)
    if STUCK.search(text) or _growth_ended(text):
        return 0
    up, down = bool(UP.search(text)), bool(DOWN.search(text))
    if up == down:
        return 0 if not up and _STEADY.search(text) else None
    return 1 if up else -1


# under a chart that nowhere says what it measures, "sales" may well be the measure; these are not
_NOT_AMOUNTS = _set("margin profit profitability profitable cost price share churn turnover satisfaction return هامش ربح ربحية تكلفة سعر حصة رضا")


def _rates(texts: list[str]) -> list[float]:
    """The yearly rates some sentences give."""
    return [float(next(filter(None, hit))) for t in texts for hit in _BY_YEAR.findall(t.translate(CM._DIGITS))]


def _same_rate(said: float, pct: float) -> bool:
    return abs(said - abs(pct)) <= (0.5 if said.is_integer() else 0.15) + 1e-9


_OTHERS = _set("market markets sector industry economy competitor competitors rival rivals peer peers other others rest country region "
               "سوق قطاع اقتصاد منافسين منافسون")


def _is_its_growth(ab: About, clause: str) -> bool:
    """Is a clause about how the chart's own measure grew? It names the measure, or growth and no other measure
    ("Growth stalled in 2024"), or nothing at all ("Flat since 2023")."""
    if ab.names_it(clause):
        return not ab.foreign(clause, True)
    if {stem(w) for w in _WORD.findall(clause)} & _OTHERS - ab.words:
        return False                                       # "The market grew 12% a year"
    left = STUCK.sub(" ", clause) if not _GROWTH.search(clause) else _GROWTH.sub(" ", clause)
    return not ab.foreign(left, measures_only=bool(_GROWTH.search(clause) and not re.search(r"(?i)\b(?:in|of|for|at)\s+[a-z]", clause)))


def growth_fits(ab: About, said: list[tuple], pct: float, series: str = "", others=()) -> bool:
    """May the chart carry a growth arrow of `pct` a year beside what the slide says? Not when the title or the takeaway
    says it stood still, stalled or went the other way ("Revenue has been flat", "+13.9%" under "Growth has stalled"),
    gives another yearly rate, or, for the arrow of one series, is about another measure of it ("Online margin").
    `others`: the other series, which may well have done something else."""
    head = [t for where, t in said if where in ("title", "takeaway")]
    rates = _rates(head)
    if rates and not any(_same_rate(r, pct) for r in rates):
        return False
    way, agree, against, owner = 1 if pct > 0 else -1, False, False, "ours"
    from .chart_words import names_in
    for t in head:
        owner = "ours"
        for c in _CUT.split(t):
            mine = bool(series and names_in(c, [series]))
            if ab.names_it(c) or mine:
                owner = "ours"
                if mine and any(stem(w) in (MEASURES if ab.known else _NOT_AMOUNTS) and stem(w) not in ab.words | ab.extra | {stem(x) for x in _WORD.findall(series)}
                                for w in _WORD.findall(c)):
                    return False
            elif names_in(c, list(others)) or any(stem(w) in MEASURES - ab.extra for w in _WORD.findall(c)):
                owner = "theirs"                           # a clause with no subject keeps the one before it
            move = says_moved(c)
            if move is None:
                continue
            if owner == "ours":
                if move != way:
                    return False
                agree = True
            elif not names_in(c, list(others)):
                against = against or move != way
    if against and not agree:
        return False
    rest = [c for where, t in said if where == "other" for c in _CUT.split(t)]
    rest = [c for c in rest if series and names_in(c, [series]) and not ab.foreign(c, True) or _is_its_growth(ab, c)]
    if any(says_moved(c) == 0 for c in rest):
        return False
    rates = [r for c in rest if not ab.foreign(_GROWTH.sub(" ", c)) for r in _rates([c])]
    return not rates or any(_same_rate(r, pct) for r in rates)
