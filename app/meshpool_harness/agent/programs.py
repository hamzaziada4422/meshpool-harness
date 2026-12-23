"""Did the person want something that runs (a bot, a game, "something that writes my letters every month")? Then the
script the turn wrote is the result, not a helper (agent/worksteps.py).

People ask for a program without the word script or code. `wanted` reads the request and the reply and answers "sure",
"maybe" or "": maybe also when what is asked for, or what the reply calls ready, is no kind of document (agent/asks.py).
It is only ever a reason to keep a script: a wrong "maybe" leaves one build script beside a workbook, a
wrong "" would hide what was asked for. "sure" needs the program to be what is asked for: "a deck about our app" is not."""
from __future__ import annotations

import re

from meshpool_harness.agent import asks
from meshpool_harness.agent.asks import plain as _plain

_NOUN = re.compile(r"(?:\w*bot|tool|app|application|webapp|game|program|programme|software|utility|plug-?in|add-?on|extension|"
                   r"script|macro|scraper|crawler|converter|renamer|downloader|organi[sz]er|automation|simulator|cli|api|"
                   r"server|code|calculator|system|generator|timer|reminder|assistant|clone)s?")
_OFTEN_A_FILE = re.compile(r"(?:calculator|system|generator|timer|reminder|code|program|programme)s?")     # "a calculator in Excel"
_FILE_NOUN = re.compile(r"decks?|presentations?|slides?|reports?|memos?|plans?|documents?|proposals?|briefs?|contracts?|letters?")
_AS_FILE = re.compile(r"\b(?:in|as|into) (?:a |an )?(?:ms |microsoft |google )?(?:word|excel|powerpoint|pdf|docx|xlsx|pptx|docs|sheets|slides|spreadsheet)\b")
_ASKS = {"build", "make", "create", "write", "develop", "code", "program", "design", "need", "want", "give", "get", "set",
         "do", "generate", "put", "prepare", "produce", "craft", "implement", "send", "find", "building", "making",
         "creating", "writing", "love", "into", "turn"}
_FOR_ASKS = {"looking", "asking", "hoping", "need", "want", "after"}
_ABOUT = {"about", "for", "of", "on", "with", "from", "in", "to", "by", "at", "around", "regarding", "through", "as", "like",
          "against", "behind", "that", "which", "who", "our"}
_SUBJECT = {"i", "we", "they", "he", "she", "it", "you"}
_AFTER = {"that", "which", "to", "for", "in", "with", "i", "we", "you", "so", "and", "or", "using", "where", "when", "called",
          "named", "like", "on", "from", "by", "please", "too", "as", "but", "if", "who", "it", "of", "at", "my", "our", "the",
          "about", "whenever", "every", "each", "also", "plus", "is", "can", "could", "would", "will", "must", "should", "a", "an"}
_TOKEN = re.compile(r"[^\W_][\w'+-]*|[.,;:!?()\n&]")

_MAYBE_ASK = re.compile(
    r"\b(?:something|anything|sth|thing) (?:that|which)\b|\b(?:something|way) (?:i can use )?to\b|\bwhenever\b|\bautomatic\w*|"
    r"\bautomat(?:e|es|ing|ion)\b|\b(?:by|build|run|update|write|send|do|does|works?)s? itself\b|\bthemselves\b|\bauto-|\bone by one\b|"
    r"\bbe able to\b|\bi can (?:run|play|launch|start)\b|\bruns? on (?:my|a|windows|mac|linux)\b|"
    r"\bby hand\b|\b(?:each|every) time\b|"
    # "every month" as how often it is to happen; "a column for every month" is only what the file holds
    r"(?<!\bfor )(?<!\bof )(?<!\bin )(?<!\bfrom )(?<!\bby )(?<!\bper )(?<!\bwith )\b(?:every|each) (?:single )?"
    r"(?:day|night|morning|evening|week|month|quarter|year|hour|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b")
_MAYBE_REPLY = re.compile(
    r"\b(?:re-?)?(?:run|launch|execute|start|play|double[- ]click) (?:it|this|them)\b|\b(?:tried|tested|ran) it\b|\bit (?:works|runs)\b|"
    r"\bdouble[- ]click|\b(?:from|in|open) (?:a|the|your) (?:terminal|command (?:line|prompt)|console)\b|\barrow keys\b|"
    r"\bpython3? \S|\bnode \S+\.js\b|\bre-?(?:build|create|generate|make|run|use) (?:it|them|the)\b|\bnext time\b|\bsample\b|(?<!for )\b(?:an )?example\b|\bwhenever you\b|"
    r"(?<!\bfor )(?<!\bof )\b(?:every|each) (?:month|week|day|morning|time)\b")
_REPLY_NOUN = re.compile(r"\b(?:the|this|your|my|a|an) (?:[\w-]+ ){0,2}?(script|program|tool|bot|app|game|macro|code)\b")

# Arabic is matched without its vowel signs and with one form of each letter (asks.plain).
_AR_NOUN = r"(?:اداه|ادوات|تطبيق|بوت|لعبه|العاب|برنامج|سكربت|سكريبت|ماكرو|كود|(?:اله )?حاسبه|نظام|اضافه)"
_AR_SURE = re.compile(r"(?<!\w)و?" + _AR_NOUN + r"ا?(?!\w)")
_AR_ABOUT = re.compile(r"(?:(?<!\w)(?:عن|حول|بخصوص|في|من|علي|مع|الي)\s+)(?:\w+\s+)?$")
_AR_MAYBE_ASK = re.compile(
    r"(?<!\w)(?:شيئا?|شي|شئ|حاجه|طريقه)\s+[تيبا]\w+|(?<!في )(?<!عن )(?<!من )(?<!\w)كل\s+(?:شهر|يوم|اسبوع|مره|صباح|سنه|ما|ربع|ساعه|"
    r"(?:ال)?(?:احد|اثنين|ثلاثاء|اربعاء|خميس|جمعه|سبت))(?!\w)|تلقائي|اوتوماتيك|اتمت|لوحده|لحاله|بنفسه")
_AR_MAYBE_REPLY = re.compile(
    r"(?<!\w)[وف]?(?:شغل|جرب|اختبر)(?:ت|ه|ها|ته|تها)*(?!\w)|(?<!\w)[وف]?[يت]?(?:شتغل|عمل)\s*(?:الان|جيدا|كويس|تمام)|شغال|لتشغيل|تشغيل|(?<!\w)(?:ك?مثال|عينه)(?!\w)|"
    r"(?<!\w)[وف]?ال(?:اداه|سكربت|سكريبت|بوت|لعبه|برنامج|تطبيق|كود|ماكرو)(?!\w)|كل (?:شهر|مره|اسبوع|يوم)")


def _is_object(tok: list[str], i: int) -> bool:
    """Is the program named at token i what is asked for? "Make a snake game I can play", "a deck and a bot": yes.
    "A deck about our app", "an app pitch deck", "we launched an app": no."""
    if i + 1 < len(tok) and tok[i + 1][0].isalnum() and tok[i + 1] not in _AFTER and not tok[i + 1].endswith("ing"):
        return False                                        # "game studio", "app pitch deck": it describes another thing
    if any(_FILE_NOUN.fullmatch(t) for t in tok[i + 1:i + 4]) \
            and i + 1 < len(tok) and tok[i + 1].endswith("ing"):
        return False                                        # "app marketing plan"
    if tok[i] == "code" and i and tok[i - 1] in ("qr", "bar", "discount", "promo", "zip", "dress"):
        return False
    tok = tok[:i]
    for j in range(i - 1, max(-1, i - 9), -1):
        t = tok[j]
        if t == "for" and (j and tok[j - 1] in _FOR_ASKS or tok[j + 1:j + 2] in (["me"], ["us"])) or t == "like" and j and tok[j - 1].endswith("'d"):
            return True
        if t in _ASKS:                                      # "a proposal to build an app" is a proposal
            return not (j > 1 and tok[j - 1] == "to" and _FILE_NOUN.fullmatch(tok[j - 2]))
        if t in _ABOUT or t in _SUBJECT:
            return False
        if t in (",", "and", "plus", "also", "or", "then"):
            if tok[j + 1:j + 2] and tok[j + 1] in ("a", "an", "some", "one", "another"):
                return True
        elif not t[0].isalnum():
            tok = tok[j + 1:]                               # the sentence starts here
            break
    return not {"the", "this", "these", "my", "your"} & set(tok[-8:])      # "snake game please", not "compare the tools"


def _asked(text: str) -> str:
    t = _plain(text)
    tok, best = _TOKEN.findall(t), ""
    for i, w in enumerate(tok):
        if _NOUN.fullmatch(w) and _is_object(tok, i):
            if not _OFTEN_A_FILE.fullmatch(w):
                return "sure"
            best = best if _AS_FILE.search(t) else "maybe"
    for m in _AR_SURE.finditer(t):
        if not _AR_ABOUT.search(t[:m.start()]):
            return "sure"
    return best or ("maybe" if _MAYBE_ASK.search(t) or _AR_MAYBE_ASK.search(t) else "")


def _told(reply: str, asked: str) -> bool:
    """Does the reply hand over something to run: how to start it, that it was tried, or the script itself?"""
    r, a = _plain(reply), _plain(asked)
    if _MAYBE_REPLY.search(r) or _AR_MAYBE_REPLY.search(r):
        return True
    # "the app" in the reply about a deck on the person's app says nothing
    return any(not re.search(rf"\b{m.group(1)}s?\b", a) for m in _REPLY_NOUN.finditer(r))


def wanted(texts, reply: str, made=()) -> str:
    """"sure": the person asked for a program. "maybe": the request or the reply speaks of something that runs, or of a
    thing that is no document. "". `made`: the file types the turn made."""
    said = [str(t or "") for t in texts or ()]
    got = {_asked(t) for t in said}
    if "sure" in got:
        return "sure"
    return "maybe" if "maybe" in got or _told(reply, "\n".join(said)) or asks.handed_over(reply, made) \
        or any(asks.other_than_documents(t, made) for t in said) else ""
