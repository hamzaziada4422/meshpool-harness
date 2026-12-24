"""What a message says is fine about a deck, and what "except" then means (used by slide_scope.py).

"Slide 3 looks good" leaves slide 3 alone. "Make slide 3 look good" and "does slide 3 look good?" are about slide 3. A
list of words such as make, get and want never ends, and each one missing turned the request around: every slide but the
one asked for was drawn again. So praise is read only where a statement can stand: at the start of a clause, with a verb
that states ("slide 3 looks", never "slide 3 look"), and not in a question.

"Except" turns round the clause it stands in. "Translate everything except slide 3" leaves slide 3 alone; "everything
looks good except slide 3" and "don't change anything except slide 3" ask for slide 3.

The text comes with its slide references as marks: \\ue000<index>\\ue001 a slide or a list of them, \\ue002 every slide,
\\ue003 the rest."""
from __future__ import annotations

import re

from engines.forge.named_deck import _LANGS

ONE = "(?:\ue000\\d+\ue001|\ue002|\ue003)"
LIST = rf"((?:the\s+)?{ONE}(?:(?:\s*,\s*(?:and\s+)?|\s+(?:and|or|plus)\s+|\s*&\s*|\s*(?:[,،]\s*)?و\s?)(?:the\s+)?{ONE})*)"
AS_IS = (r"(?:as\s+(?:is|it\s+is|they\s+are|before)|alone|be|out|for\s+(?:now|later|me)|to\s+(?:me|us)|unchanged|untouched|intact|the\s+same|like\s+that|"
         r"(?:exactly\s+)?(?:the\s+way|how|as)\s+\w+\s+(?:is|are)|"
         rf"(?:in\s+)?(?:the\s+)?(?:original(?:\s+language)?|(?:english|{_LANGS})(?:\s+only)?)\b|"
         r"كما\s+(?:هي|هو)|زي\s*ما\s+(?:هي|هو)|مثلما\s+(?:هي|هو)|علي\s+حال\w+|(?:بدون|دون)\s+(?:تغيير|تعديل))")
CHANGE = (r"(?:touch|chang|edit|alter|translat|modify|redo|rewrit|shorten|redraw|rebuild|includ|updat|restyl|recolou?r|mess\s+with)"
          r"(?:e|ing|ying)?")
CHANGE_AR = r"(?:تغير\w?|تلمس\w?|تعدل\w?|تمس|تترجم\w?|تختصر\w?|تغيير|تعديل|لمس|ترجمه)"

_ADV = (r"(?:(?:already|now|really|very|pretty|quite|all|just|so|both|absolutely|mostly|totally|generally|still|perfectly|"
        r"much|looking)\s+)*")
_FINE = (r"(?:fine|good|great|ok|okay|perfect|nice|excellent|done|finished|lovely|well|ready|beautiful|amazing|awesome|"
         r"fantastic|brilliant|wonderful|superb|super|solid|clear|clean|correct|spot\s+on|"
         r"gorgeous|stunning|spotless|neat|ideal|fabulous|outstanding|impressive|terrific|approved|accurate|acceptable|readable)\b")
_FINE_AR = r"(?:جيده?|ممتازه?|جميله?|رائعه?|تمام|كويسه?|حلوه?|مناسبه?|مثاليه?|مضبوطه?|واضحه?)(?!\w)"
_LIKES = r"(?:i|we)\s+(?:(?:really|quite|do|both|absolutely|also)\s+)*(?:like|love|liked|loved)"
_GLAD = rf"(?:i\s*'?a?m|we\s*'?a?re)\s+{_ADV}(?:happy|pleased|fine|ok|okay|good)\s+with"
_AR_LIKES = r"(?:تعجبني|يعجبني|عجبتني|عجبني|اعجبتني|اعجبني|احب|حبيت)"

_STOP = r"[.,;:!?\n،؛؟(\u2013-]"
_LEAD = (r"(?:(?:and|but|while|since|because|although|though|yes|yeah|ok|okay|thanks|thank\s+you|well|overall|honestly|personally|"
         r"actually|sorry|also|only|both|(?:i|we)\s+(?:think|guess|believe|feel)(?:\s+that)?|لكن|ولكن|بس|لان|طيب|شكرا|برايي|"
         r"(?:اعتقد|اظن|اري)\s+ان)\s+)*")
_START = re.compile(rf"(?:(?:\A|{_STOP})\s*{_LEAD}|\b(?:and|but|while|because|since|although|though)\s+|(?<!\w)(?:لكن|ولكن|بس)\s+)و?\Z", re.I)

PRAISE = [re.compile(p, re.I) for p in (
    rf"{LIST}\s+(?P<verb>is|are|looks?|seems?|reads?|works?)\s+{_ADV}{_FINE}",
    rf"\b{_LIKES}\s+{LIST}(?!'|\s+to\b)", rf"\b{_GLAD}\s+{LIST}(?!')",
    rf"{LIST}\s+{_FINE_AR}", rf"(?<!\w){_AR_LIKES}\s+{LIST}")]


def starts_clause(t: str, at: int) -> bool:
    """Nothing before this point in its clause: what follows is said, not asked for ("make ...", "so that ...")."""
    return bool(_START.search(("" if at <= 160 else "x") + t[max(0, at - 160):at]))


def asked_as_question(t: str, at: int) -> bool:
    m = re.compile(r"[.,;!?\n،؛؟]").search(t, at)
    return bool(m and m.group(0) in "?؟")


def is_praise(m, nums: set[int]) -> bool:
    """A match of PRAISE says these slides are fine, and does not ask for them to be."""
    verb = (m.groupdict().get("verb") or "").lower()
    if verb in ("look", "seem", "read", "work") and len(nums) == 1:      # "let slide 3 look good"
        return False
    return starts_clause(m.string, m.start()) and not asked_as_question(m.string, m.end())


# "less text on slide 3, slide 4 is fine": two clauses, not a list of two slides. The verb belongs to the last one
_JOINED = re.compile(rf"{LIST}\s+(?:(?P<one>is|was|has|needs|looks|seems|reads|works|stays|remains)|are|were|have|need|should|must|"
                     r"stay|remain|can)\b", re.I)
_JOINED_AR = re.compile(rf"{LIST}\s+{_FINE_AR}")
_WISHED = re.compile(r"(?:\b(?:sure|that|if|whether|until|ensure|so|when|once|check|make|get|let|have|want|need)|"
                     r"(?<!\w)(?:اجعل\w*|خلي\w*|خل|اريد|ابغي|ابي|عايز|عاوز|ان|لو|اذا))\s+\Z", re.I)


def split_clauses(t: str) -> str:
    """The same text with a ";" where a list of slides is really the end of one clause and the start of the next."""
    def cut(m) -> str:
        whole, slides = m.group(0), m.group(1)
        if starts_clause(m.string, m.start()) or _WISHED.search(m.string[max(0, m.start() - 20):m.start()]):
            return whole
        joints = list(re.finditer(r"\s*[,،]\s*و?(?=(?:the\s+)?[\ue000\ue002\ue003])", slides))
        if m.groupdict().get("one"):                         # one verb for one slide: "fix slide 3 and slide 4 is fine"
            joints = list(re.finditer(r"\s*(?:,|\band\b)\s*(?:and\s+)?(?=(?:the\s+)?[\ue000\ue002\ue003])", slides, re.I)) or joints
        if not joints:
            return whole
        j = joints[-1]
        return slides[:j.start()] + "; " + slides[j.end():] + whole[len(slides):]
    return _JOINED_AR.sub(cut, _JOINED.sub(cut, t))


_EXCEPT = re.compile(
    rf"(?:\b(?:except(?:ing)?|apart\s+from|other\s+than|excluding|besides|save\s+for|aside\s+from|leaving\s+out|"
    rf"with\s+the\s+exception\s+of)|(?<=[\ue002\ue003\w,،])\s*\bbut(?:\s+not)?|(?:,|\band)\s+not|(?<!\w)(?:ما\s*عدا|عدا|باستثناء|الا))\s+"
    rf"(?:(?:for|on|in|في)\s+)?{LIST}", re.I)
_IT = "(?:the|my|our|this|that|these|those|its|it|they|all|most|\ue000\\d+\ue001|\ue002|\ue003)"
_NOT_SAID = (r"(?:to|make|makes|get|let|have|want|should|would|could|must|needs?|if|when|until|not|never|no|hardly|barely|"
             r"\w+n't)\b")
_SO_FAR = (r"(?:\s+(?:so\s+far|now|overall|already|enough|to\s+(?:me|us|go|send|share|print|present|ship)|and\s+[a-z]+|"
           r"(?:for|in|on|with|about|from)\s+(?:[^\s,.;]+\s*){1,4}))*")
_SAID_FINE = (                                               # the whole deck, or a list of slides, is fine
    rf"{_LEAD}(?:(?:{_IT}(?:\s+(?!{_NOT_SAID})[^\s,.;]+){{0,6}}?\s*)?(?:(?:'s|\b(?:is|are|was|were|looks?|seems?|reads?|works?))\s+{_ADV}{_FINE}|\bworks\b){_SO_FAR}|"
    rf"(?:{_LIKES}|{_GLAD}|{_ADV}(?:love|loving|like|liking|(?:happy|pleased)\s+with))\s+(?!to\b)[^,.;]{{0,40}}|"
    r"(?:(?:i|we)\s+(?:have|see|had)\s+|there(?:'s|\s+is|\s+are)\s+)?(?:nothing\s+(?:is\s+)?wrong|no\s+(?:complaints?|issues?|problems?|notes|comments|remarks))\b[^,.;]{0,30}|"
    rf"{_ADV}(?!(?:clean|clear|correct)\b){_FINE}(?:\s+(?:job|work|deck|slides|start|stuff|one))*{_SO_FAR})")
_SAID_FINE_AR = (
    rf"{_LEAD}و?(?:(?:{ONE}|ال\S+|كله|كلها|كلهم|هذا|هو|هي)(?:\s+(?!(?:مش|غير|ليس\w*|مو|ما|لا)\s)\S+){{0,3}}?"
    rf"\s+(?<!مش )(?<!غير )(?<!مو ){_FINE_AR}(?:\s+\S+){{0,2}}|{_AR_LIKES}\s+(?:{ONE}|ال\S+)|{_FINE_AR})")
_PRAISED_ALL = re.compile(rf"(?:\A|{_STOP}|\b(?:and|but)\b)\s*{_SAID_FINE}\s*[,،(\u2013-]?\s*\Z", re.I)
_PRAISED_ALL_AR = re.compile(rf"(?:\A|{_STOP}|(?<!\w)(?:لكن|ولكن|بس))\s*{_SAID_FINE_AR}\s*[,،]?\s*\Z")
_PRAISED_AFTER = re.compile(rf"\s*[,،]?\s*(?:{_SAID_FINE}|{_SAID_FINE_AR})(?=\s*(?:\Z|{_STOP}))", re.I)  # "except for slide 3, all is fine"
_KEPT_ALL = re.compile(
    rf"(?:\b(?:keep|leave|preserve)\s+(?:{ONE}|everything|it|this|that|things|the\s+\w+)(?:\s+{AS_IS})?|"
    rf"(?<!why )\b(?:do\s+not|don't|never|without|no\s+need\s+to)\s+{CHANGE}(?:\s+(?:anything(?:\s+else)?|any\s+(?:of\s+the\s+|other\s+)?slides?|"
    rf"{ONE}|it|things?|the\s+(?:deck|slides|presentation|others?)))?|"
    r"\bno\s+changes?(?:\s+\w+){0,3}|\b(?:change|touch|edit)\s+nothing(?:\s+else)?|"
    rf"(?<!\w)و?(?:لا|ما|بدون|دون)\s+{CHANGE_AR}(?:\s+(?:شي\w*|اي\s+\S+|{ONE}|العرض|الشرائح|غيرها))?|"
    rf"(?<!\w)و?(?:اترك\w?|ابق\w?|خلي?|سيب\w?)\s+(?:{ONE}|العرض|الشرائح)(?:\s+{AS_IS})?)\s*[,،]?\s*\Z", re.I)
_ALL_LAST = re.compile("[\ue002\ue003]\\s*,?\\s*\\Z")
_THEN_FINE = re.compile(rf"\s*,?\s*(?:(?:is|are|looks?|seems?|reads?|works?)\s+{_ADV}{_FINE}|(?:(?:should|must|can)\s+)?(?:stays?|remains?)\s+{AS_IS}|"
                        rf"(?:should|must)\s+not\s+(?:be\s+)?{CHANGE}|{_FINE_AR})", re.I)


def exceptions(t: str) -> tuple[str, list[str], list[str]]:
    """(the text, the marks of slides said to be fine, the marks of the slides that are the exception): "everything is
    good except slide 3" becomes a plain mention of slide 3. An exception from something to do stays as it was."""
    fine, wrong, at = [], [], 0
    out = ""
    for m in _EXCEPT.finditer(t):
        if m.start() < at:
            continue
        out += t[at:m.start()]
        cut = max(0, len(out) - 200)
        before = ("x" if cut else "") + out[cut:]
        said = _PRAISED_ALL.search(before) or _KEPT_ALL.search(before) or _PRAISED_ALL_AR.search(before)
        after = None
        if not said and _ALL_LAST.search(before) and starts_clause(before, before.rstrip(" ,،").__len__() - 1):
            after = _THEN_FINE.match(t, m.end())             # "all slides except slide 3 are fine"
            said = _ALL_LAST.search(before) if after and not asked_as_question(t, after.end()) else None
        elif not said and _START.search(before):
            after = _PRAISED_AFTER.match(t, m.end())
            said = re.search(r"\Z", before) if after and not asked_as_question(t, after.end()) else None
        if not said:
            out += m.group(0)
            at = m.end()
            continue
        start = cut + said.start() - (1 if cut else 0)
        fine.append(out[start:])
        wrong.append(m.group(1))
        out = out[:max(0, start)] + " ; " + m.group(1) + " ; "
        at = after.end() if after else m.end()
    return out + t[at:], fine, wrong


# After praise: words that go on about the same slide ("shorten its title", "make it blue", "add a chart")
_ABOUT_IT = re.compile(
    r"\bits\b|\b(?!(?:and|but|as|because|since|that|if|when|so)\b)[a-z]+\s+(?:it|them)\b(?!\s+(?:all|is|are|has|have|looks?|was|were)\b)|"
    r"\bthough\b|\bthe\s+(?:\w+\s+)?(?:font|text|layout|colou?rs?|design)\s+(?:is|are|looks?|feels?)\b|"
    r"\b(?:th(?:is|at)\s+(?:one|slide)|there)\b|"
    r"\b(?:the|an?|another)\s+(?:\w+\s+)?(?:title|headline|heading|subtitle|takeaway|charts?|graph|table|picture|image|photo|icon|diagram|"
    r"funnel|footnote|source|legend|map|timeline|quote|bullet|number)\b|"
    r"(?<!\w)و?\w{2,}ها(?!\w)|(?<!\w)و?(?:خليه|اجعله|حسنه|اختصره|غيره|عدله|صلحه|كبره|صغره|لخصه|ترجمه)(?!\w)|"
    r"(?<!\w)(?:ال)?(?:عنوان|رسم|جدول|صوره|مخطط)(?!\w)", re.I)


def about_it(after: str) -> bool:
    return bool(_ABOUT_IT.search(after))


def beside(before: str, after: str) -> bool:
    """The request stands beside the praise: "less text, slide 5 is fine", "slide 5 is fine, less text"."""
    words = [len(re.findall(r"[^\W\d_]{2,}", x)) for x in (before, after)]
    return (words[0] > 1 and words[1] < 3) or bool(re.match(r"\s*[,،:;\u2013-]\s*(?:\w+\W+){0,2}\w{2,}", after))
