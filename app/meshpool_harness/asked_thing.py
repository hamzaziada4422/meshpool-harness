"""What a message asks to have made: the word that names the thing, not a word somewhere in the message (0.0.52, T2).

"Write a script that makes a slide for each row" asks for a script. "Create a website redesign presentation" asks for a
presentation, "Make a deck about why we need a website" for a deck, and "Turn this Word document into one slide" for a
slide. office_intent.py asks here before it lets a hand-built deck or a drawn chart through on a turn about slides."""
from __future__ import annotations

import re

_SLIDES = r"(?:decks?|slides?|slideshows?|presentations?|pitch(?:es)?|power ?points?|pptx?)"
_DECK = r"(?:decks?|slideshows?|presentations?|pitch|power ?points?|pptx?)"
_ART = r"(?:an?|the|some|one|another|my|our|\d+|two|three|four|five|six|seven|eight|nine|ten)"
_MAKE = r"(?:write|build|make|create|code|develop|program|design|draft|prepare|produce|do|need|want|give|get|show|set up)"
# the words between "a" and the thing: none of them starts another part of the sentence
_MODS = (r"(?:(?!(?:" + _SLIDES + r"|an?|the|this|that|these|those|my|our|your|his|her|their|which|who|where|when|why|how|"
         r"about|for|on|of|from|in|into|to|with|without|using|by|at|and|or|as)\b)[\w'&./+-]+\s+){0,5}?")
_PROGRAM = (r"(?:scripts?|programs?|macros?|functions?|apps?|applications?|tools?|web ?(?:page|site|app)s?|websites?|"
            r"generators?|converters?|makers?|builders?|plug-?ins?|add-?(?:in|on)s?|extensions?|bots?|code|software)")
# what follows says what the thing does or is for, or nothing follows: "a tool comparison deck" names a deck
_PROGRAM_ASK = re.compile(
    r"\b" + _MAKE + r"\s+(?:me\s+|us\s+)?(?:" + _ART + r"\s+)?" + _MODS + r"(?:" + _SLIDES + r"[\s-]+(?:" + _PROGRAM + r"\s+)?)?" + _PROGRAM +
    r"(?=\s*(?:[.!?;:\n]|$)|,?\s+(?:that|which|who|where|so|to|for|with|in|using|called|from|based)\b|,\s+it\b)", re.I)
# what a program does to slides: "a loyalty program for cafes in a slide deck" makes none
_WORKS_ON = re.compile(r"\b(?:mak|creat|generat|build|turn|convert|export|download|sav|add|put|writ|produc|giv|get|split|merg|renam|resiz|"
                       r"number|chang|read|fill|edit|updat|pull|translat|extract|clean|format|shorten|print)\w*", re.I)
_BREAK = r"(?:[.!?;:,\n]|\b(?:and|then|plus|also|with)\b)\s*(?:(?:and|then|also|plus|please|now)\s+)*"
_ALSO_DECK = re.compile(r"(?:,\s*(?:in|as)\s+|" + _BREAK + r")" + r"(?:" + _MAKE + r"\s+(?:me\s+|us\s+)?)?" + _ART + r"\s+" + _MODS + _DECK + r"\b", re.I)
_ALSO_SLIDES = re.compile(_BREAK + r"(?:(?:" + _MAKE + r"\s+(?:me\s+|us\s+)?)?" + _ART + r"\s+" + _MODS + r"slides?\b|"
                          r"(?:some\s+)?slides\s+(?:too|as well|for|about|on)\b)|,\s*(?:in|as) slides\b", re.I)
# "a script to read sales.csv and make a PowerPoint": the script makes it. With a subject of its own it is another ask.
_DOES_IT = re.compile(r"\A\s*(?:and\s+)" + _MAKE + r"\b", re.I)
_OWN_SUBJECT = re.compile(r"\A\s*(?:about|on|for(?!\s+(?:each|every)))\b", re.I)


def _user_words(text) -> str:
    return str(text or "").split("\n\n\u200b")[0]             # notes only the model sees follow this


def asks_for_program(text, asks_for_slides) -> bool:
    """The message asks for a script, an app, a tool or a site (one that makes slides, say), and for no deck beside it.
    asks_for_slides(text) tells whether a piece of text asks for slides."""
    t = _user_words(text)
    for m in _PROGRAM_ASK.finditer(t):
        before, rest = t[:m.start()], t[m.end():]
        same = re.split(r"[.!?\n]", before)[-1]
        if re.search(r"\b" + _SLIDES + r"\b", same, re.I) or asks_for_slides(before):
            continue                                              # "a deck about why we need a website"
        first = re.search(r"\b" + _SLIDES + r"\b", rest, re.I)
        works = _WORKS_ON.search(rest)
        does = m.group(0) if not first else rest[works.end():] if works else ""      # "a slide generator", or what it does
        if re.search(r"\b" + _SLIDES + r"\b", does, re.I) and not _deck_beside(rest, first):
            return True
    return False


def _deck_beside(rest: str, first) -> bool:
    """The rest of the message, after "a script" or "a website", asks for a deck as well. first: its first word for slides."""
    for m in _ALSO_DECK.finditer(rest):
        if _DOES_IT.match(m.group(0)) and re.match(r"\s*(?:to|that|which|so|where)\b", rest, re.I) \
                and not _OWN_SUBJECT.match(rest[m.end():]):
            continue
        return True
    m = _ALSO_SLIDES.search(rest)                                 # "a title slide and a chart slide" are the script's
    return bool(m and first and m.start() <= first.start() < m.end())


_DOC = (r"(?:word\s+(?:documents?|docs?|files?|reports?|memos?|letters?)|word|docx|documents?|reports?|memos?|letters?|briefs?|"
        r"proposals?|articles?|web ?pages?|websites?|landing pages?|html(?:\s+(?:pages?|files?))?)")
_DOC_END = (r"(?=\s*(?:[.!?;:,)\n]|$)|\s+(?:and|or|with|about|on|for|of|that|which|from|to|in|as|by|plus|too|also|please|"
            r"explaining|covering|showing|saying|describing|summari[sz]ing)\b)")
_DOC_ASK = re.compile(r"\b(?:write|build|make|create|design|draft|prepare|produce|do|give|I (?:also )?(?:need|want))\s+(?:me\s+|us\s+)?" + _ART +
                      r"\s+" + _MODS + _DOC + _DOC_END, re.I)
_DOC_TOO = re.compile(r"(?:\b(?:and|plus|also|then)|,)\s+(?:(?:and|then|also)\s+)?" + _ART + r"\s+" + _MODS + _DOC + _DOC_END, re.I)
_CHART_FOR_DOC = re.compile(
    r"\b(?:make|create|draw|add|put|insert|plot|give me|need|want)\s+(?:me\s+|us\s+)?" + _ART + r"\s+" + _MODS +
    r"(?:charts?|graphs?|plots?|diagrams?)\b(?:(?!\b" + _SLIDES + r"\b)[^.;,\n]){0,40}?\b(?:for|into?|to)\s+" + _ART + r"\s+" + _MODS +
    _DOC + _DOC_END, re.I)
_SOURCE = re.compile(r"\b(?:from|using|use|turn|convert|take|based on|combin\w+|merge|read|summari[sz]e|out of|with)\b", re.I)

_ON_SLIDES = re.compile(r"\b(?:as|in|on)\s+(?:" + _ART + r"\s+)?" + _MODS + _SLIDES + r"\b", re.I)          # "a brief on tea as a slide"


def asks_for_document(text) -> bool:
    """The message asks for a Word document or a web page to be made, or for a chart to go into one. One the slides are to
    be made from ("turn this Word document into one slide") is not asked for."""
    t = _user_words(text)
    if _CHART_FOR_DOC.search(t):
        return True
    for m in _DOC_ASK.finditer(t):
        if not _ON_SLIDES.search(re.split(r"[.!?;:,\n]", t[m.end():])[0]):
            return True
    return any(not _SOURCE.search(re.split(r"[.!?;:,\n]", t[:m.start()])[-1]) for m in _DOC_TOO.finditer(t))
