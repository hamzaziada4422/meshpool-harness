"""What a message asks to have made: the thing it names and what that thing is to do, not a word somewhere in it (0.0.52, T2).

"Write a script that makes a slide for each row" asks for a script. "Write a script for my talk and turn it into slides"
asks for slides: nothing says that the script makes them. "Draft a proposal with 6 slides" asks for a deck, "Write a
report and a deck" for both. office_intent.py asks here before it lets a hand-built deck, a drawn chart or copied slides
through on a turn about slides. Each answer is yes only when the message says so; in doubt the slides engine makes the deck."""
from __future__ import annotations

import re

_SLIDES = r"(?:decks?|slides?|slideshows?|presentations?|pitch(?:es)?|power ?points?|pptx?)"
_ART = (r"(?:an?|the|this|some|one|another|my|our|\d+|two|three|four|five|six|seven|eight|nine|ten)")
_NUM = r"(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|twelve|a few)"
_MAKE = (r"(?:write|build|make|create|code|develop|program|design|draft|prepare|produce|generate|do|need|want|give|get|show|set up|"
         r"fix|debug)")
# the words between "a" and the thing: none of them starts another part of the sentence
_MODS = (r"(?:(?!(?:" + _SLIDES + r"|an?|the|this|that|these|those|my|our|your|his|her|their|it|them|which|who|where|when|why|how|"
         r"about|for|on|of|from|in|into|to|with|without|using|by|at|and|or|as)\b)[\w'&./+-]+\s+){0,5}?")
_PROGRAM = (r"(?:scripts?|programs?|macros?|functions?|apps?|applications?|tools?|web ?(?:page|site|app)s?|websites?|apis?|"
            r"generators?|converters?|makers?|builders?|plug-?ins?|add-?(?:in|on)s?|extensions?|bots?|code|software)")
# what follows says what the thing does or is for, or nothing follows: "a tool comparison deck" names a deck
_PROGRAM_ASK = re.compile(
    r"\b(?:" + _MAKE + r"\s+(?:me\s+|us\s+)?(?:" + _ART + r"\s+)?" + _MODS + r"(?:" + _SLIDES + r"[\s-]+(?:" + _PROGRAM + r"\s+)?)?" + _PROGRAM +
    r"|(?:code|program|develop)\s+(?:me\s+|us\s+)?something)"
    r"(?=\s*(?:[.!?;:\n]|$)|,?\s+(?:that|which|who|where|so|to|for|with|in|using|called|from|based)\b|,\s+it\b)", re.I)
# "a slide generator". "a presentation script" and "a pitch website" are words to say and a page about a pitch.
_SLIDE_TOOL = re.compile(r"\b(?!pitch)" + _SLIDES + r"[\s-]+(?:generators?|converters?|makers?|builders?|editors?|apps?|applications?|tools?|macros?|"
                         r"plug-?ins?|add-?(?:in|on)s?|extensions?|bots?|software)\b", re.I)
# "a macro for my deck that resizes pictures": such a tool is code; a script for a presentation may be words to say
_FOR_SLIDES = re.compile(r"\A\s*(?:for|in)\s+(?:(?:the|my|our|a|this)\s+)?(?!pitch)" + _SLIDES + r"\b", re.I)
_IS_CODE = re.compile(r"\b(?:macros?|tools?|apps?|plug-?ins?|add-?(?:in|on)s?|extensions?|bots?|python|vba|javascript|node)\b", re.I)

# What a program does. In "that reads a.csv and makes slides" the second verb is the program's too; in "that sorts photos,
# and make slides about it" it is the user's.
_WORK = (r"(?:re-?)?(?:mak|creat|generat|build|turn|convert|export|download|sav|add|put|writ|produc|split|merg|combin|renam|resiz|number|chang|read|fill|"
         r"edit|updat|pull|translat|extract|clean|format|shorten|print|return|output|render|import|post|remov|delet|compress|reorder|cop[yi]|"
         r"colou?r|transform|assembl|upload|send|insert|replac|draw|count|list|fix|align|appl[yi]|swap|check)\w*")
_WORK_RX = re.compile(r"\b" + _WORK + r"\b", re.I)
# "makes a chart", "creates charts"; not "makes them laugh"
_MAKING = re.compile(r"(?:mak|creat|generat|build|produc|output|return|export|writ|draw)\w*\s+(?:(?:" + _ART + r"|each|every)\b|[\w-]+\Z)", re.I)
_NOT_ITS_WORK = re.compile(r"\b(?:with|using|about|while|during|over|aloud|alongside|how|why|when|what|before|after|teach\w*|show\w*|train\w*|explain\w*|"
                           r"learn\w*|cover\w*|describ\w*|guid\w*|coach\w*)\b", re.I)
_EACH = re.compile(r"\b(?:per|for (?:each|every)|from)\b", re.I)
_SLIDE_WORD = re.compile(r"\b" + _SLIDES + r"\b", re.I)
_MARK = re.compile(r"\b(?P<that>that|which|who)\b|\b(?P<to>to)\b|\b(?P<where>where|so(?:\s+that)?)\b|\b(?P<it>it)\b|\b(?P<for>for)(?=\s+\w+ing\b)|"
                   r"(?P<colon>:)", re.I)
_AND = re.compile(r",?\s*\b(?:and|then|plus|also)\b\s*(?:\b(?:then|also|please|now)\b\s*)*|,\s+", re.I)
_SENTENCE = re.compile(r"[.!?]+(?=\s|$)|[;\n]+")
_LEAD_IN = re.compile(r"\A(?:(?:please|then|also|and|now|next|finally|after that|automatically|just|simply)\b[\s,]*)+", re.I)
_ITSELF = re.compile(r"\A(?:it|(?:the|this|my)\s+" + _PROGRAM + r"|(?:the\s+)?(?:output|result)s?)\b\s*:?\s*", re.I)
_PERSON = re.compile(r"\A(?:i|we|you|they|he|she|users?|people|teachers|students|customers|everyone|anyone|(?:my|our|the)\s+\w+)\b\s*", re.I)
_MODAL = re.compile(r"\A(?:should|must|can|could|will|would|may|needs? to|has to)\b\s*(?:also\s+)?", re.I)
# "a script to read sales.csv and make slides": one that takes data in goes on to do something with it
_TAKES = re.compile(r"\A(?:read|open|load|pars|import|fetch|scrap|query|extract|tak|pull|download|convert|process|loop|go(?:es)? through|collect|clean|"
                    r"merg|sort|count|calculat|get|past|upload|typ|enter|drop|pick|choos|select|input|summari[sz]|turn)\w*\b", re.I)
_DATA = re.compile(r"\.\w{2,5}\b|\b(?:csv|tsv|json|xml|excel|xlsx?|files?|folders?|data(?:base|set)?s?|spreadsheets?|sheets?|workbooks?|rows?|tables?|"
                   r"apis?|markdown|notes|lists?|images?|photos?|emails?|transcripts?|urls?|links?|logs?|records?|documents?|pdfs?|outlines?|topics?)\b", re.I)
_GETS_SOMEONE_TO = re.compile(r"\A\w+\s+(?:[\w-]+\s+){1,3}?to\s+(?:read|write|learn|make|use|open|study|do)\b", re.I)
_LETS = re.compile(r"\A(?:lets?|helps?|allows?|enables?)\s+(?:[\w-]+\s+){1,2}?(?:to\s+)?(?=[a-z]+\s)", re.I)
_SAID_ALOUD = re.compile(r"\b(?:aloud|out loud|on stage|while|at (?:the|my|our|a)|during)\b", re.I)
# slides about the program, or for somebody to look at: the user's own
_OWN = re.compile(
    r"\b(?:about|on|of|for|explain\w*|describ\w*|present\w*|introduc\w*|pitch\w*|sell\w*|show\w*)\s+(?:it|them|this|that|how|what|why|"
    r"(?:the|this|my|our)\s+(?:\w+\s+)?" + _PROGRAM + r")\b"
    r"|\bto\s+(?:present|show|pitch|sell|explain|convince|impress|introduce|promote|go with)\b"
    r"|\bfor\s+(?:(?:the|my|our|an?|some)\s+)?(?:[\w-]+\s+)?(?:investors?|board|boss|managers?|management|team|staff|clients?|customers?|class|teachers?|"
    r"students?|partners?|bank|parents?|meeting|talk|launch|pitch|audience|company|school)\b", re.I)
_WANTS = re.compile(r"\A(?:(?:can|could|would) you\s+)?(?:i(?:'d| would| also|'ll)?\s+(?:also\s+)?(?:like|need|want)|we\s+(?:also\s+)?(?:need|want)|" + _MAKE +
                    r"|put|turn|convert|present|explain|summari[sz]e|add|use|(?:some|the|a|an|" + _NUM + r")\s)", re.I)
_HEAD, _TAIL = 6000, 3000                       # a long paste between the ask's first and last words is not read


def _user_words(text) -> str:
    t = str(text or "").split("\n\n\u200b")[0]                # notes only the model sees follow this
    return t if len(t) <= _HEAD + _TAIL else t[:_HEAD] + "\n" + t[-_TAIL:]


def asks_for_program(text, asks_for_slides) -> bool:
    """The message asks for a script, an app, a tool or a site and says that it makes or changes slides, and it asks for
    no deck beside it. asks_for_slides(text) tells whether a piece of text asks for slides."""
    t = _user_words(text)
    for m in _PROGRAM_ASK.finditer(t):
        before = t[:m.start()]
        if _SLIDE_WORD.search(_SENTENCE.split(before)[-1]) or asks_for_slides(before):
            continue                                              # "a deck about why we need a website"
        if _slides_are_its_work(m.group(0), t[m.end():]):
            return True
    return False


def _works_on_slides(words: str) -> bool:
    """"turns my notes into slides", "puts the date on every slide"; not "builds confidence with slides"."""
    slide = _SLIDE_WORD.search(words)
    for verb in _WORK_RX.finditer(words[:slide.start()]) if slide else ():
        if not _NOT_ITS_WORK.search(words[:slide.start()]) or _EACH.search(words[slide.end():]) and \
                not _NOT_ITS_WORK.search(words[:verb.start()]):
            return True
    return False


def _third(words: str) -> bool:
    return bool(re.match(r"\w+(?<!s)s\b", words))                 # "makes", not "make" or "process"


def _slides_are_its_work(named: str, rest: str) -> bool:
    """named: "a script", "a slide generator". rest: the message after it. True when the slides in it are what the program
    makes, and none are asked for on their own."""
    does = bool(_SLIDE_TOOL.search(named))
    sentences = _SENTENCE.split(rest)
    works_in = _FOR_SLIDES.match(rest) if _IS_CODE.search(named) else None
    if works_in and re.match(r"\s+(?:that|which|to)\s+" + _WORK, rest[works_in.end():], re.I):
        does, sentences[0] = True, sentences[0][works_in.end():]
    got = _in_its_clause(sentences[0], does)
    if got is None:
        return False
    does = got
    for s in sentences[1:]:
        s = _LEAD_IN.sub("", s.strip())
        if not _SLIDE_WORD.search(s):
            continue
        itself = _ITSELF.match(s)
        if itself or _PERSON.match(s) and _MODAL.match(_PERSON.sub("", s)):       # "It should turn my notes into slides"
            does = does or _works_on_slides(s) or bool(re.match(r"(?:the\s+)?(?:output|result)", s, re.I))
        elif _WANTS.match(s):
            return False                                          # "Then make a pitch deck for it"
    return does


def _in_its_clause(sentence: str, does: bool):
    """The sentence after "a script": whether what the program does is said to be slides, None when the user asks for
    slides of their own in it."""
    body, how = "", ""
    for k in _MARK.finditer(sentence):
        if re.search(r"\b(?:and|then|plus)\b", sentence[:k.start()], re.I):
            break                                                 # "a website for my cafe and slides to present it"
        after = sentence[k.end():].strip()
        if k.lastgroup == "to" and not (_WORK_RX.match(after) or _TAKES.match(after) or re.match(r"(?:help|let|automate|be)\b", after, re.I)):
            if re.match(r"(?:the|my|our|an?|\w+ing)\b", after, re.I):
                continue                                          # "an introduction to my talk"
        body, how = after, k.lastgroup
        break
    parts = [p.strip() for p in _AND.split(body or sentence) if p.strip()]
    if not parts:
        return does
    if not how:
        return None if any(_SLIDE_WORD.search(p) for p in parts[1:]) else does
    first = _LEAD_IN.sub("", parts[0])
    lets = _LETS.match(first)
    if lets:                                                      # "that lets me type an outline and get slides"
        does = does or _works_on_slides(first)
        how, first = "where", first[lets.end():]
    elif how == "where":
        first = _PERSON.sub("", first)
    first = _ITSELF.sub("", first)
    bare = bool(_MODAL.match(first)) or not _third(first)
    first = _MODAL.sub("", first)
    verb = first
    takes = bool(_TAKES.match(first) and _DATA.search(first) and not _SAID_ALOUD.search(first) and
                 not _GETS_SOMEONE_TO.match(first))
    given = how == "where" and re.search(r"\b(?:get|receive|have)\b", first, re.I) and _SLIDE_WORD.search(first)
    does = does or _works_on_slides(first) or bool(given)
    for p in parts[1:]:
        itself, p = _ITSELF.match(p), _ITSELF.sub("", p)
        if how == "where" and not itself:
            p = _PERSON.sub("", p) if _PERSON.match(p) and _WORK_RX.match(_PERSON.sub("", p)) else p
        p = _MODAL.sub("", p)
        said = bool(_WORK_RX.match(p) or re.match(_MAKE + r"\b", p, re.I))
        if said:
            verb = p
        if not _SLIDE_WORD.search(p):
            continue
        if itself or (said and _third(p)):                        # "... and makes slides"
            does = does or _works_on_slides(p) or bool(itself)
        elif how == "where" and re.match(r"(?:get|receive|download)\b", p, re.I) and not _OWN.search(p):
            does = True                                           # "where I upload notes and get slides"
        elif said:                                                # "... and make slides"
            if not bare or _OWN.search(p) or not (takes or does):
                return None
            does = True
        elif _OWN.search(p) or re.fullmatch(_NUM + r"\s+slides", p, re.I) or not (does or _MAKING.match(verb)):
            return None                                           # "... and slides about it"
        else:
            does = True                                           # "makes a title slide and a chart slide"
    return does


# --- a document beside the slides -------------------------------------------------------------------------------------
# A Word file, a memo or a web page is another file than a deck. A report, a proposal or a brief can be the deck itself.
_FILE_KIND = (r"(?:word\s+(?:documents?|docs?|files?|reports?|memos?|letters?|proposals?|briefs?)|word|docx|memos?|letters?|articles?|web ?pages?|"
              r"websites?|landing pages?|html(?:\s+(?:pages?|files?))?)")
_GENRE = r"(?:documents?|reports?|briefs?|proposals?)"
_DOC = r"(?:(?P<kind>" + _FILE_KIND + r")|" + _GENRE + r")"
_DOC_END = (r"(?=\s*(?:[.!?;:,)\n]|$)|\s+(?:and|or|with|about|on|for|of|that|which|from|to|in|as|by|plus|too|also|please|"
            r"explaining|covering|showing|saying|describing|summari[sz]ing)\b)")
_DOC_ASK = re.compile(r"\b(?:write|build|make|create|design|draft|prepare|produce|do|give|I (?:also )?(?:need|want))\s+(?:me\s+|us\s+)?" + _ART +
                      r"\s+" + _MODS + _DOC + _DOC_END, re.I)
_DOC_TOO = re.compile(r"(?:\b(?:and|plus|also|then)|,)\s+(?:(?:and|then|also)\s+)?" + _ART + r"\s+" + _MODS + _DOC + _DOC_END, re.I)
_CHART_FOR_DOC = re.compile(
    r"\b(?:make|create|draw|add|put|insert|plot|give me|need|want)\s+(?:me\s+|us\s+)?" + _ART + r"\s+" + _MODS +
    r"(?:charts?|graphs?|plots?|diagrams?)\b(?:(?!\b" + _SLIDES + r"\b)[^.;,\n]){0,40}?\b(?:for|in|into|to)\s+" + _ART + r"\s+" + _MODS +
    _DOC + _DOC_END, re.I)
_SOURCE = re.compile(r"\b(?:from|using|use|turn|convert|take|based on|combin\w+|merge|read|summari[sz]e|out of|with)\b", re.I)
_HOLDS = re.compile(r":|\b(?:with|showing|shows|containing|including|covering|has|having)\b", re.I)
_DECK_MADE = r"(?:write|build|make|create|design|draft|prepare|produce|do|give|need|want)\s+(?:me\s+|us\s+)?"
_DECK_ASKED = re.compile(r"\b" + _DECK_MADE + r"(?:" + _ART + r"\s+)?" + _MODS + _SLIDES + r"\b", re.I)
# "and a deck", ". Also make slides": not "and turn it into slides", nor ", 6 slides"
_DECK_TOO = re.compile(r"(?:\b(?:and|plus|also|then|as well as)\b|,|[.!?;\n])\s*(?:(?:and|then|also|please|i|we)\s+)*(?:also\s+)?(?:" + _DECK_MADE + r")?"
                       r"(?:" + _ART + r"\s+)?" + _MODS + _SLIDES + r"\b", re.I)
# the slides are the form the thing has: "in slides", "with 6 slides", ", ten slides", "It should be a slide"
_FORM = re.compile(r"\b(?P<prep>as|in|on|into|onto|across|over|of|with|use|using|be|is)\s+(?:(?:at most|up to|about|around|just|only)\s+)?(?:" + _ART +
                   r"\s+)?" + _MODS + _SLIDES + r"\b|[,.:;(\n]\s*(?:(?:max|maximum|at most|up to|about|around|just|only|in|as)\s+)?" + _NUM +
                   r"[\s-]+" + _MODS + r"slides?\b", re.I)

_JUST_SLIDES = re.compile(r",\s*" + _SLIDES + r"\b", re.I)            # "a report, slides please"


def asks_for_document(text) -> bool:
    """The message asks for a Word document, a report or a web page to be made beside the slides, or for a chart to go into
    one. One the slides are to be made from ("turn this Word document into one slide") is not asked for, and neither is a
    report or a proposal that is itself to be slides ("a proposal with 6 slides")."""
    t = _user_words(text)
    for m in _CHART_FOR_DOC.finditer(t):
        if m["kind"] or not _FORM.search(t[m.end():]):
            return True
    for m in _DOC_ASK.finditer(t):
        if not _SLIDE_WORD.search(m.group(0)) and _own_file(m, t):
            return True
    for m in _DOC_TOO.finditer(t):
        before = _SENTENCE.split(t[:m.start()])[-1]
        if not _SLIDE_WORD.search(m.group(0)) and not _SOURCE.search(re.split(r"[:,]", before)[-1]) and \
                (m["kind"] or not _HOLDS.search(before)) and _own_file(m, t):
            return True
    return False


def _own_file(m, t: str) -> bool:
    """The document that m names is a file of its own, not the form or the name of the slides."""
    rest = t[m.end():]
    if m["kind"]:
        form = _FORM.search(re.split(r"[.!?;:,\n]", rest)[0])
        return not form or (form["prep"] or "").lower() in ("into", "with") or bool(_DECK_TOO.search(rest[:form.end()]))
    too = next((x for x in _DECK_TOO.finditer(rest) if not (_FORM.search(x.group(0)) or _JUST_SLIDES.match(x.group(0)))), None)
    if _FORM.search(rest[:too.start()] if too else rest):
        return False
    return bool(too or _DECK_ASKED.search(t[:m.start()]))


# --- slides that exist, put in another place --------------------------------------------------------------------------
_PPTX = re.compile(r"[\w-]+\.pptx?\b", re.I)
_THESE = r"(?:the|these|those|this|that|both|all|my|our|two|three|four|five|\d+|[\w-]+\.pptx?)"
_A_DECK = r"(?:[\w-]*\.pptx?\b|\b(?:slides?|decks?|presentations?|power ?points?)\b)"
_NEW_DECK = re.compile(r"\b(?:make|create|build|prepare|draft|design|write|produce|generate|need|want|give)\s+(?:me\s+|us\s+)?(?:" + _ART + r"\s+)?" +
                       _MODS + _SLIDES + r"\b", re.I)
_TOPIC = re.compile(r"\b(?:about|on|covering|explaining)\b(?!\s+slides?\b)", re.I)
_OF_THESE = re.compile(r"\b(?:from|out of|of|with|by \w+ing)\s+(?:(?:both|all)\s+)?(?:of\s+)?" + _THESE + r"\s+(?:\w+\s+){0,3}?" + _A_DECK, re.I)
_MOVE_THESE = re.compile(
    r"\b(?:merg(?:e|ing)|combin(?:e|ing)|join(?:ing)?|duplicat(?:e|ing)|split(?:ting)?|append(?:ing)?|stitch(?:ing)?|cop(?:y|ying)|mov(?:e|ing)|"
    r"clon(?:e|ing)|put(?:ting)?|add(?:ing)?)\s+(?:(?:a copy of|together)\s+)?(?:" + _THESE + r"\s+(?:\w+\s+){0,4}?" + _A_DECK +
    r"|[\w-]+\.pptx?\b|slides?\s+\d|(?:last|first|title)\s+slide)|\b(?:copy|copies) of (?:the \w+ )?slides?\b", re.I)


def asks_to_copy_slides(text) -> bool:
    """The message asks for slides that exist to be merged, split, duplicated or moved: "Merge a.pptx and b.pptx". A new
    deck "split into five slides" or put "together in one file" is not that."""
    t = _user_words(text)
    new = _NEW_DECK.search(t)
    if new and not _MOVE_THESE.search(t[:new.start()]):
        if _TOPIC.search(t[new.end():]):
            return False
        return len({x.lower() for x in _PPTX.findall(t)}) > 1 or bool(_OF_THESE.search(t[new.end():]))
    return bool(_MOVE_THESE.search(t))
