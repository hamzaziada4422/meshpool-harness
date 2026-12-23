"""What occasion a deck is for, when it is not a business reader's paper: a pitch, a sales deck, a class, a training day, a
family occasion.

Every request that was not a decision, a diagnosis, results or an update was planned as an "explainer", with a strategy
firm's rules whatever the subject: a wedding had "How it works" and "The evidence", a class that asked "why" had a root
cause with owners, and a pitch that raises money was told to ask for none. Read here once, in code:

    kind_of(brief)          -> "pitch" | "sales" | "teaching" | "training" | "occasion" | "" (frame.kind_of asks first)
    SHAPES / MORE / SHORT   -> the beats of each shape, more real ones for a longer deck, and which a short deck keeps
    ending(brief)           -> the ending the request names ("a toast"); "" when it names none, or the usual next steps
    ending_text / rule      -> how the deck ends and what it may ask for, for the planner
    plain(kind)             -> no business reader: no summary, charts or options demanded, no strategy firm's prompt
    finance(kind, brief)    -> the bank's rules belong in this deck's prompts; without(text) takes them out
    reader(brief)           -> who the request says it is for ("my year 8 biology class")
    room_for(kind, request) -> how many slides the request has something to say for, when it gives no number

No model call, and nothing here names a slide's words."""
from __future__ import annotations

import re

ASKS = ("pitch", "sales")                       # the reader is asked for something
PLAIN = ("teaching", "training", "occasion")    # nobody in the room is a business reader
KINDS = ASKS + PLAIN

SHAPES = {
    "pitch": ["The company in one line: what it does, for whom, and the proof that it works",
              "The problem: who has the need and what it costs them today",
              "The solution: how it works for them, shown rather than described",
              "Traction: customers, revenue or use so far, as growth",
              "The market: who else has the need, sized only from the facts",
              "How it makes money: price, margin, what a customer is worth",
              "The ask: how much is raised, what it pays for, what it reaches and by when"],
    "sales": ["The customer's problem today, in their terms",
              "What changes for them with the offer",
              "How it works, from the first order to the result",
              "The proof: what customers get, in numbers",
              "What it costs and what it saves, side by side",
              "The next step to agree today"],
    "teaching": ["The question the class can answer at the end, and why it is worth asking",
                 "The whole of it in one picture",
                 "How it works, part by part, in the order it happens: one idea to a slide",
                 "An example worked through",
                 "The mistake people often make, and why it is wrong",
                 "Check: two or three questions the slides have answered"],
    "training": ["What goes wrong and why this matters, with the real numbers",
                 "The rules, each with its reason",
                 "What to do, step by step, in the order of the job",
                 "A case to practise on: what would you do?",
                 "On the job from now on: what to do, and whom to tell"],
    "occasion": ["The people: who this is about, in one line",
                 "Where the story begins",
                 "The moments that made it, in order, one to a slide",
                 "What everyone will remember about them",
                 "Thank you: the people who are there and the people who made it possible",
                 "The ending: a shared wish or farewell"],
}
# more beats for a longer deck, each a page with its own point
MORE = {
    "pitch": ["Why now: what has changed", "What people use today and where it falls short", "The plan to the next milestone",
              "The team and why it is theirs to win", "The main risk and what is done about it"],
    "sales": ["What people use today and where it falls short", "A customer's case from start to result", "What is included",
              "The questions customers ask, answered"],
    "teaching": ["The words to know, each in one line", "How we know: the experiment or observation behind it",
                 "Where we meet it outside the classroom"],
    "training": ["What good looks like beside what goes wrong", "The equipment and what each part is for",
                 "The first signs of trouble and what to do first"],
    "occasion": [],
    "decision": ["What the options leave out and why", "What the recommended option costs and returns, year by year",
                 "What would change the answer, and how far off it is", "Who has to act and what they need",
                 "The main risk and what is done about it"],
    "diagnosis": ["Where the problem is and where it is not", "What was tried and what it did", "What waiting costs"],
    "results": ["Costs: what grew faster than sales and why", "Against the plan or guidance the source states",
                "Investment: what was spent and on what"],
    "update": ["What was finished since the last update", "What is late and what it holds up", "What is needed from the reader"],
    "valuation": ["The history the forecast starts from", "What the price already assumes"],
    "explainer": ["What it looks like in one real case", "What people often get wrong about it", "What changes it, up or down"],
}
# the middle beats a short deck keeps, most needed first
SHORT = {"pitch": [0, 2, 1, 4, 3], "sales": [0, 2, 1, 3], "teaching": [1, 0, 2, 3], "training": [1, 0, 2], "occasion": [1, 3, 0, 2]}

# ------------------------------------------------------------------------------------------------ which occasion
_PEOPLE = r"(?:my|our|his|her|their|the|a|an)"
_OCCASION = re.compile(
    r"(?i)\b(?:wedding|engagement party|(?:wedding |golden |silver )?anniversary|birthday|memorial|funeral|eulogy|celebration of "
    r"life|baby shower|(?:bar|bat) mitzvah|christening|baptism|graduation (?:party|ceremony|day|slideshow)|graduation|retirement "
    r"(?:party|do|dinner|send-off)|farewell (?:party|dinner)|family reunion|(?:hen|stag) (?:do|party)|quincea\u00f1era)\b"
    # and in Arabic: wedding, engagement, graduation, memorial, birthday, anniversary
    r"|\u0632\u0641\u0627\u0641|\u0639\u064f?\u0631\u0633|\u062e\u0637\u0648\u0628\u0629|\u062d\u0641\u0644 \u062a\u062e\u0631\u062c"
    r"|\u062a\u0623\u0628\u064a\u0646|\u0639\u064a\u062f \u0645\u064a\u0644\u0627\u062f|\u0630\u0643\u0631\u0649 \u0632\u0648\u0627\u062c")
# the trade round an occasion, not the occasion: "a wedding venue business", "the birthday cake market"
_TRADE = re.compile(
    r"(?i)\b(?:wedding|anniversary|birthday|memorial|funeral|graduation|party)s?\s+(?:venues?|planners?|planning|industry|markets?|"
    r"business(?:es)?|services?|compan(?:y|ies)|start-?ups?|catering|photograph\w*|dress(?:es)?|brands?|insurance|halls?|homes?|"
    r"funds?|cakes?|gifts?|rates?|sales|apps?|platforms?|hospital|cent(?:er|re)|hotels?)\b|\bcompany(?:'s)? (?:\w+ )?anniversary\b|"
    r"\b(?:revenue|investors?|market share|ebitda|board of|business plan)\b"
    r"|\u0642\u0627\u0639\u0627\u062a|\u0633\u0648\u0642 |\u0645\u0633\u062a\u062b\u0645\u0631|\u0625\u064a\u0631\u0627\u062f\u0627\u062a")
_PITCH = re.compile(
    r"(?i)\b(?:investor |start-?up |seed |fundraising )?pitch ?deck\b|\bpitch (?:to|for) (?:\w+ ){0,3}?(?:investors?|vcs?|angels?|funds?)\b|"
    r"\b(?:we are|we're|we want to|to|is|are) rais(?:e|ing) (?:an? )?(?:[$\u20ac\u00a3]|usd|eur|gbp|egp|sar|aed|\d|seed|pre-seed|"
    r"series|round|money|capital|funds)|\b(?:pre-)?seed round\b|\bseries [a-d] (?:round|deck|pitch)\b|\bfundrais\w+ deck\b"
    r"|\u0639\u0631\u0636 (?:\u0644|\u0639\u0644\u0649 )?\u0644?\u0644\u0645\u0633\u062a\u062b\u0645\u0631\u064a\u0646"
    r"|\u062c\u0648\u0644\u0629 (?:\u062a\u0645\u0648\u064a\u0644|\u0627\u0633\u062a\u062b\u0645\u0627\u0631)")
_SALES = re.compile(
    r"(?i)\bsales (?:deck|pitch)\b|\bpitch (?:to|for) (?:\w+ ){0,3}?(?:clients?|customers?|buyers?|prospects?)\b|\bwhy (?:to )?switch to "
    r"(?:our|us)\b|\b(?:persuade|convince|win over) (?:\w+ ){0,3}?(?:customers?|clients?|buyers?|owners?)\b"
    r"|\u0639\u0631\u0636 (?:\u0645\u0628\u064a\u0639\u0627\u062a|\u0628\u064a\u0639)")
_LEARNERS = r"(?:class(?:es|room)?|students?|pupils?|learners|graders?|undergraduates|kids|children|sixth form(?:ers)?)"
_TEACHING = re.compile(
    rf"(?i)\bfor (?:{_PEOPLE} )?(?:(?!(?:asset|share|first|business|world|premium|luxury|investors?|board|committee|on|about)\b)"
    rf"[\w'\u2019-]+ ){{0,4}}?{_LEARNERS}\b(?! (?:housing|action|lawsuit|loans?|market|recruitment|numbers|fees))|"
    rf"\bteach (?:{_PEOPLE} )?(?:\w+ ){{0,3}}?{_LEARNERS}\b|\b(?:lesson|lecture) (?:on|about|slides|deck|for)\b|"
    r"\bschool (?:project|presentation|report|assembly)\b|\bbook report\b|\b(?:year|grade) \d{1,2} (?:\w+ )?class\b"
    r"|\u0644?\u0637\u0644\u0627\u0628|\u0644?\u0637\u0627\u0644\u0628\u0627\u062a|\u062f\u0631\u0633 (?:\u0639\u0646|\u0641\u064a)"
    r"|\u062d\u0635\u0629 |\u0644\u0644\u0635\u0641 ")
_TRAINING = re.compile(
    r"(?i)\btraining (?:day|session|slides|deck|course|module|material|materials|presentation|pack)\b|\binduction (?:day|slides|"
    r"deck|session|pack|for)\b|\bonboarding (?:day|slides|deck|session|pack|for new)\b|\bworkshop (?:slides|deck|for|on|about)\b|"
    r"\b(?:to )?train (?:our|the|new|my|all) (?:\w+ ){0,2}?(?:staff|team|starters|hires|employees|drivers|volunteers|managers|crew)\b|"
    r"\btoolbox talk\b|\bsafety (?:briefing|talk|training)\b"
    r"|\u062f\u0648\u0631\u0629 \u062a\u062f\u0631\u064a\u0628\u064a\u0629|\u064a\u0648\u0645 \u062a\u062f\u0631\u064a\u0628|"
    r"\u0648\u0631\u0634\u0629 \u0639\u0645\u0644|\u062a\u062f\u0631\u064a\u0628 (?:\u0627\u0644)?\u0645\u0648\u0638\u0641")
# a reader who decides, or a question of whether to do it: that deck is a decision whatever its subject
_DECIDING = re.compile(r"(?i)\b(?:board|leadership|steering|executive|committee|go/no-go|approv(?:e|al)|business case|recommend\w*|"
                       r"whether (?:to|we)|should (?:we|the (?:company|school|board|group)))\b")


def head(brief: str) -> str:
    """The request itself: without the attached files' text and the line of settled answers under it."""
    t = str(brief or "").split("\n--- ", 1)[0]
    return re.split(r"\n\nBrief: ", t, maxsplit=1)[0]


def kind_of(brief: str) -> str:
    """The occasion the request is for; "" when it is a business deck like any other."""
    t = head(brief)
    if _OCCASION.search(t) and not _TRADE.search(t):
        return "occasion"
    if _DECIDING.search(t):
        return ""
    for kind, rx in (("pitch", _PITCH), ("sales", _SALES), ("teaching", _TEACHING), ("training", _TRAINING)):
        if rx.search(t):
            return kind
    return ""


def plain(kind: str) -> bool:
    return kind in PLAIN


_MONEY = re.compile(
    r"(?i)[$\u20ac\u00a3\u00a5]|\b(?:usd|eur|gbp|egp|sar|aed|revenues?|sales|profits?|profitab\w+|margins?|ebitda|dcf|valuation|buy-?backs?|wacc|"
    r"balance sheet|cash flow|capital|dividends?|shareholders?|investors?|earnings|costs?|budget|pric(?:e|es|ing)|market|markets|"
    r"compan(?:y|ies)|business(?:es)?|customers?|clients?|bank\w*|strateg\w+|competit\w+|industr\w+|procurement|financ\w+|econom\w+|"
    r"stocks?|bonds?|funds?|invest\w*|merger|acqui\w+|churn|retention|kpis?|forecasts?|deals?|sale|supply chains?|logistics|operations|board|management|leadership)\b")
_FINANCE = re.compile(r"(?i)\b(?:ebitda|dcf|discounted cash flow|valuation|buy-?backs?|wacc|balance sheets?|cash flow statement|corporate "
                      r"finance|private equity|capital allocation|dividends?|p&l|accounting|earnings)\b")


def finance(kind: str, brief: str) -> bool:
    """Whether the bank's and the strategy firm's rules (valuation, comparables, returns, the MD's demands) belong in this
    deck's prompts. A finance lesson keeps them; a start-up's pitch or a deck on how rain forms never needed them."""
    if kind in ASKS:
        return bool(_FINANCE.search(head(brief)))
    if plain(kind):
        return kind != "occasion" and bool(_FINANCE.search(head(brief)))
    return kind != "explainer" or bool(_MONEY.search(str(brief or "")))


# ------------------------------------------------------------------------------------------------ who it is for
_READER = re.compile(
    rf"(?i)\bfor (?:the |a |an )?((?:(?!(?:the|a|an|about|on|and|with|to|of|in|at|from|next|this|last)\b)[\w'\u2019-]+ ){{0,5}}?"
    r"(?:investors|vcs|angels|owners|class|students|pupils|graders|staff|starters|hires|employees|volunteers|managers|directors|"
    r"customers|clients|buyers|partners|parents|teachers|nurses|doctors|engineers|drivers|farmers|residents|members|guests|donors|"
    r"funders|regulators|suppliers|leaders|analysts|audience|colleagues|council|committee|families|patients|developers|"
    r"journalists|visitors|tourists|founders))\b(?! (?:meeting|housing|service|services|satisfaction|relations|experience|base))")
_READER_AR = re.compile("(?:^|\\s)(?:\u0625\u0644\u0649 |\u0644)(\u0644?(?:\u0645\u0633\u062a\u062b\u0645\u0631\u064a\u0646|\u0637\u0644\u0627\u0628|"
                        "\u0645\u0648\u0638\u0641\u064a\u0646|\u0639\u0645\u0644\u0627\u0621|\u0645\u062f\u064a\u0631\u064a\u0646)[^.\u060c,:\n]{0,40}?)(?=\\s+(?:\u0639\u0646|\u062d\u0648\u0644|\u0641\u064a|\u0639\u0644\u0649)\\s|[.\u060c,:\n]|$)")


def reader(brief: str) -> str:
    """Who the request says the deck is for, in its own words; "" when it does not say."""
    t = head(brief)
    m = _READER.search(t)
    if m:
        return " ".join(m.group(1).split())
    m = _READER_AR.search(t)
    if m:
        return re.sub("^\u0644", "\u0627\u0644", m.group(1).strip())
    return "the family and their guests" if kind_of(brief) == "occasion" else ""


# ------------------------------------------------------------------------------------------------ how it ends
_START = r"(?:^|[.;,!?:]\s*|\b(?:and|then|please|finally|it|deck|slides|show|slideshow|presentation|talk|session|lesson)\s+(?:should\s+)?)"
_END = re.compile(
    _START + r"(?:end|ends|ending|close|finish|finishes|conclude|concludes|wrap up)(?: (?:it|things|(?:the|this) (?:deck|show|slideshow|"
    r"slides|talk|session|lesson|presentation)))? (?:with|by|on(?= (?:a|an|the|one|our|my|three|two|some)\b))\s+(?P<e>[^.;\n]{3,110})",
    re.I | re.M)
_LAST = re.compile(r"(?i)\b(?:last|final|closing) (?:slide|page)\s*(?:is|should be|shows?|with|has|says|:|-)\s*(?P<e>[^.;\n]{3,110})")
_END_OTHER = re.compile(
    r"(?i)\b(?:termine[rz]?|finis(?:sez|sons)?|finir) (?:par|avec|sur)\s+(?P<a>[^.;\n]{3,90})|\b(?:termina|acaba|finaliza|cierra)r? con\s+"
    r"(?P<b>[^.;\n]{3,90})|\b(?:beende|schlie\u00dfe|ende)\w*\s+(?:\w+\s+){0,3}?mit\s+(?P<c>[^.;\n]{3,90})"
    "|(?:\u0627\u062e\u062a\u0645|\u0627\u062e\u062a\u062a\u0645|\u0627\u062e\u062a\u0645\u064a|\u0623\u0646\u0647|\u0623\u0646\u0647\u064a|\u062a\u0646\u062a\u0647\u064a|\u064a\u0646\u062a\u0647\u064a)"
    "[\u0647\u0627]{0,2}\\s+(?:\u0627\u0644\u0639\u0631\u0636\\s+)?\u0628\u0640?(?P<d>[^.\u060c;\n]{3,90})")
# endings the planner's own rules already cover: next steps, a recommendation, a takeaway
_USUAL = re.compile(r"(?i)\bnext steps?\b|\bcall to action\b|\brecommend\w*|\baction plan\b|\btake-?aways?\b|\bconclusion\b|\bsummary\b|"
                    r"\bdecision\b|\bclosing (?:slide|page|message)\b|\bq ?& ?a\b|\bthank[- ]you (?:slide|page)\b|\bto (?:remember|do)\b")


def ending(brief: str) -> str:
    """The ending the request names, in its own words ("a toast", "3 quiz questions")."""
    t = head(brief)
    got = [m.group("e") for m in _END.finditer(t)] or [m.group("e") for m in _LAST.finditer(t)] or [
        next(g for g in m.groups() if g) for m in _END_OTHER.finditer(t)]
    e = " ".join(got[-1].split()).strip(" ,.!?\"'") if got else ""
    e = re.split(r"(?i),? (?:no more than|at most|in (?:about )?\d+ slides)\b", e)[0].strip(" ,")
    return "" if not e or _USUAL.search(e) or re.match(r"\W*\d+(?:[.,]\d+)?\s*(?:%|[a-z]{0,3}\b\s*(?:growth|margin))", e, re.I) else e[:110]


_ENDS = {
    "pitch": "the LAST slide is the ask: the amount, what it pays for and what it reaches, exactly as the request states them.",
    "sales": "the LAST slide is the next step for the customer to agree, only as the request or the facts give it.",
    "teaching": "the LAST slide (archetype closing) checks what was learned: 2 or 3 questions the slides have answered, each with its "
                "answer as the \"detail\"; no next steps.",
    "training": "the LAST slide (archetype closing) is what people do on the job from now on: 3 to 5 rules as actions.",
    "occasion": "the LAST slide closes on the people: a wish or a thank-you in the family's own words; no next steps, no takeaway.",
}


def ending_text(kind: str, named: str) -> str:
    """How the deck ends, for the line that states the count. "" leaves the planner's usual rule."""
    if named:
        return (f"the LAST slide is the ending the request names: {named}. It is a slide of its own (archetype closing when it is a "
                "short list, else grid); nothing comes after it, no next steps and no takeaway of your own.")
    return _ENDS.get(kind, "")


def rule(kind: str) -> str:
    """What the deck may ask of its reader. "" for the kinds the planner has its own rule for."""
    return {
        "pitch": "\nThis deck asks for money: say how much, what for and what it reaches, as the request states. Never invent a "
                 "valuation, a use of funds, a market size or a team; a beat the facts cannot fill is left out.",
        "sales": "\nThis deck asks for the customer's yes: their problem and gain come before the product. Never invent a price, a "
                 "discount, a customer or a guarantee; a beat the facts cannot fill is left out.",
        "teaching": "\nThis deck teaches: every slide adds one thing the class did not know before, in words they use. Nobody is asked to "
                    "decide, fund or approve.",
        "training": "\nThis deck trains people for their job: every slide ends in something they can do. Nobody is asked to fund or "
                    "approve anything.",
        "occasion": "\nThis deck is for a family occasion: tell it as a story, warmly and simply, with only what the request says. "
                    "Never invent a memory, a feeling, a place or a quote. No analysis, no evidence, no findings.",
    }.get(kind, "")


# ------------------------------------------------------------------------------------------------ how long it is
_ASK_LINE = re.compile(
    r"(?i)^\W*(?:please\s+)?(?:can you |could you |i (?:need|want) (?:you to )?)?(?:make|create|build|prepare|write|design|do|draft|produce|"
    r"generate|end|close|finish|conclude|use|keep|include|add|give|show|recommend|explain|cover|compare|focus|title|format|audience|send|slides? (?:about|on|for)|(?:an? )?(?:\w+ ){0,3}?(?:deck|slides|"
    r"slideshow|presentation|powerpoint|paper) (?:for|about|on))\b|\u0627\u0639\u0645\u0644|\u0627\u062e\u062a\u0645|\u0623\u0646\u0634\u0626|\u062c\u0647\u0632")
_OWN = re.compile(r"(?i)\b(?:my|our|we|us|i)\b")
_CLAUSE = re.compile(r"(?<=[.!?\u061f;])\s+|;\s+|\n+")


def asks_ending(sentence: str) -> bool:
    """"End with 3 quiz questions" is an instruction, not a fact with a figure in it."""
    return bool(re.match(r"(?i)\W*(?:please\s+)?(?:end|close|finish|conclude|wrap up)\s+(?:\w+\s+){0,2}?(?:with|on|by)\b", sentence or ""))


def said(brief: str) -> list[str]:
    """What the request itself tells, sentence by sentence: not the asking, the ending, the length or a question."""
    out = []
    for s in sentences(head(brief)):
        if not _ASK_LINE.search(s) and not s.rstrip().endswith(("?", "\u061f")) and len(s.split()) >= 2:
            out.append(s)
    return out


def room_for(kind: str, request: str) -> int | None:
    """The slides the request has something to say for, when it gives no number and brings its own story (a family's, a
    team's): the cover, the ending and one for each thing said, 5 to 8. None when research or files fill the deck."""
    own = kind == "occasion" or (kind in ("explainer", "update", "training") and _OWN.search(head(request)))
    if not own:
        return None
    return max(5, min(8, len(said(request)) + 3))


_YEARED = re.compile(r"\b(?:1[5-9]|20)\d\d\b")
_ABBR = re.compile(r"\b(?:[A-Z]|Mr|Mrs|Ms|Dr|St|No|vs|etc|approx|e\.g|i\.e|Inc|Ltd|Co|Corp)\.$")


def sentences(text: str) -> list[str]:
    """A paragraph as its sentences and clauses, each a fact of its own: split at full stops and semicolons, and a list of
    dated events ("met in 2016, moved in 2019, married in 2025") at its commas."""
    parts: list[str] = []
    for p in _CLAUSE.split(str(text or "")):
        p = p.strip()
        if parts and _ABBR.search(parts[-1]):
            parts[-1] += " " + p
        elif p:
            parts.append(p)
    out = []
    for p in parts:
        bits = re.split(r"[,\u060c]\s+(?:and\s+)?|,?\s+and then\s+", p)
        if len(bits) >= 3 and sum(bool(_YEARED.search(b)) for b in bits) >= len(bits) - 1 and all(len(b.split()) >= 3 for b in bits):
            out += [b.strip(" .") for b in bits]
        else:
            out.append(p.rstrip(";"))
    return out


# ------------------------------------------------------------------------------------------------ the prompts
STYLE = """House style (always):
- The titles, read in order, tell the story. Each is a full sentence in the words of the people in the room that says what
  happened or what is true ("Cairo became home in 2019", "A leaf makes sugar out of light"), never a label ("Our journey",
  "Introduction", "Key facts").
- One message per slide. If a title needs "and" to join two ideas, it is two slides.
- Fewer slides when there is less to say: a slide with nothing new on it is left out, never filled.
- Something to look at on every slide, chosen for its message: moments in order (a timeline), a sequence (process steps), a
  loop (a cycle), one big number with what it counts (never a year or a date), two things side by side, a quote the request gives, a few cards with
  an icon each. A chart only when three or more figures of one kind ARE the message; never a chart of years, ages or a few
  counts that have nothing to do with each other. No scores, no matrix of options, no summary page.
- New on every slide: each fact, figure and moment is shown once in the deck. Only the last slide may recall one.
- Say what it means to the people in the room in one short line, where the slide does not already say it.
- Few words: phrases, 25 or fewer to a block; the rest is for the speaker's notes. Bold one or two words that matter.
- Only what the request and the facts say. Never invent a number, a name, a date, a memory or a feeling, and never write
  about what is missing.
- Parallel things are equal cards; steps in order are a numbered process.
- Icons carry meaning: "icon" is one concrete noun that pictures the idea; none when nothing does, never the same twice.
- Fact ids (F7) go in "prov" only, never in the words people see. "topic" is left out.
- Write "source" only when the request or a file names one (a book, a report, a web page). The people in the story, the
  request and "own records" are not sources.
- Sentence case, plain words, no capitals for emphasis, no em dashes, no typed arrows.
- An owner, a date or a place appears only where the request gives it.
- __TITLE_RULE__"""

VISUALS = """Give every slide a "visual" naming what is looked at, chosen from the message: moments or history -> "timeline"; steps ->
"process steps"; a loop -> "cycle diagram"; one figure that says it all -> "big number"; right beside wrong, before beside after ->
"side by side"; a few parallel things -> "cards"; words worth hearing -> "quote" (only one the request gives); three or more
figures of one kind -> "bar chart" or "line chart". Never the same visual on two slides in a row."""


def style(title_rule: str) -> str:
    return STYLE.replace("__TITLE_RULE__", title_rule)


def story_prompt(kind: str, count: str, opening: str, closing: str, asks: str, live: bool, house: str,
                 rules_txt: str, menu: str, help_: str) -> str:
    """The planner's instructions for a deck with no business reader."""
    return f"""You plan a slide deck with the care an engagement manager gives a client's, but this one is not for business: it is {
_NAMES.get(kind, "for the people named below")}. Plan it before any slide exists. Return JSON: {{"governing_thought": the deck in one sentence, "structure": "story",
"slides": [{{"node": "1.1", "section": str, "section_no": "1", "title": str, "archetype": str, "visual": str, "intent": str,
"evidence": [fact ids], "needs": "what the slide must show", "dashes": ["what the slide tells, with its fact id"]}}]}}.
"section" is a short name for the part the slide belongs to ("The early years"). The titles alone, read in order, are the story;
the dashes under each are what its slide tells, each used on one slide only.
{count}: {opening}then the story in 2 to 4 parts; {closing} Use the archetypes below.{asks}
{SPOKEN if live else ALONE}
{house}
{VISUALS}
{_menu(menu)}
Plan only slides the facts can fill, each with its own fact ids.
{rules_txt}
{help_}"""


SPOKEN = ("DENSITY: present (the deck will be PRESENTED live, while someone speaks): the title and one picture or a few words carry each "
          "slide, at most 3 short lines; the rest is in the speaker notes.")
ALONE = "The slides are read without a speaker: each says enough to be understood alone, in short full sentences."
_FOR_ANALYSTS = re.compile(r"(?m)^- (?:valuation_range|multiples|driver_sensitivity|sensitivity_grid|market_size|correlation|mix|named_proof|deviation|"
                           r"distribution|options|risk|bridge|structure|headline_numbers): .*\n")


def _menu(menu: str) -> str:
    """The visual intents a story, a lesson or a training day has a use for."""
    return _FOR_ANALYSTS.sub("", menu)


_NAMES = {"teaching": "a lesson", "training": "a training session", "occasion": "a family occasion"}

# What only a bank or a strategy firm needs, taken out of the prompts of a deck that is not about business. Each entry is a
# line as the prompts hold it (tests/test_deck_story.py checks that they still do): a changed line fails there, not here.
_OUT = (
    # the house style
    r"(?ms)^- A money decision shows its economics:.*?(?=^- )",
    r"(?ms)^- From a model \(a DCF, an LBO, a budget\):.*?(?=^- |\n\n|\Z)",
    r'; "synergies" in merger maths and\n  "leverage" as debt are fine\)',
    # the deck guide
    r"(?ms)^- From a model: lead with the base value.*?(?=\n\n|\Z)",
    # the archetypes
    r"(?ms)^- football_field:.*?(?=^- )",
    r"(?ms)^- Sensitivity grids and other value grids:.*?(?=^- )",
    # the slide's shape
    r"(?ms)^Only a decision deck \(DECK FRAME kind: decision\) recommends\..*\Z",
)
_SWAPS = (
    ('"EV / EBITDA (x)", "unit": "x" | "%"', '"Members", "unit": "%"'),
    (" Bars in one order across panels, a Median bar and median line: use it instead of a multiples table.", ""),
    ('"Value per share, USD, at a flat EBITDA margin"', '"Members, number, 2020 to 2025"'),
    ("; ranges -> football field;\ntwo-way sensitivity -> heat map;", ";"),
    ("(an offer price from the unaffected price\nand the premium, a change, a ratio, a share)", "(a change, a ratio, a share)"),
    ('"value": "$65.37", "formula":\n"48.42 * (1 + 0.35)"', '"value": "65", "formula":\n"50 * (1 + 0.3)"'),
    ("(EPS, EV, EBITDA, $bn and % are fine)", "(% is fine)"),
    ("no abbreviation a board reader may not know", "no abbreviation the reader may not know"),
)


def without(text: str) -> str:
    """A prompt without the lines only a bank or a strategy firm needs."""
    for rx in _OUT:
        text = re.sub(rx, "", text)
    for a, b in _SWAPS:
        text = text.replace(a, b)
    return text


_SOURCE_LINE = "Every data slide has a source."


def slide_shape(text: str) -> str:
    """The slide JSON's shape for a deck with no business reader: a source only where the request names one."""
    return without(text).replace(_SOURCE_LINE, 'Leave "source" out unless the request or a file names one.')


# ------------------------------------------------------------------------------------------------ the written slides
_NAMES_SOURCE = re.compile(r"(?i)\bsources?\b|\baccording to\b|\bhttps?://|\bwww\.|\bfrom (?:the|our|a|this) (?:[\w'-]+ ){0,3}?(?:report|book|log|survey|"
                           r"study|article|textbook|register|website|paper|records?)\b|\u0627\u0644\u0645\u0635\u062f\u0631|\u0645\u0635\u0627\u062f\u0631")


def names_source(brief: str, facts=None) -> bool:
    """The request, a file or a researched fact gives something a source line can name."""
    return "\n--- " in str(brief or "") or bool(_NAMES_SOURCE.search(head(brief))) or any(
        isinstance(f, dict) and (f.get("url") or f.get("research") or f.get("source")) for f in facts or [])


def drop_sources(slides) -> int:
    """No source line where nothing named one: "Source: Leila and Omar" stood under every page of a wedding."""
    n = 0
    for s in slides or []:
        if isinstance(s, dict) and s.pop("source", None):
            n += 1
        for p in (s.get("parts") or []) if isinstance(s, dict) else []:
            if isinstance(p, dict) and p.pop("source", None):
                n += 1
    return n


_FILL_MORE = re.compile(r"^\[P20\].*(?:Fill it with substance|the slide is thin|Put the short part|Never pad)|^\[P15\].*pick the archetype")
_NAMES_MORE = re.compile(r"^\[P29\][^\"]*?: the name '")


def wanted(msgs: list[str], kind: str) -> list[str]:
    """The notes worth a rewrite on a deck with no business reader: not "add evidence" where all there is to say is said, and
    in a lesson not "ATP is in neither the sources nor the request": the lesson is what the request did not know."""
    return [m for m in msgs if not _FILL_MORE.search(m) and not (kind == "teaching" and _NAMES_MORE.search(m))]


def unnumbered(slides) -> None:
    """A family's story has no numbered sections and no contents list on its cover."""
    for s in slides or []:
        if isinstance(s, dict):
            for k in ("section", "section_no", "section_icon", "tracker"):
                s.pop(k, None)


def mark_closing(slides, kind: str, asked_steps: bool, named: str = "") -> None:
    """A closing that recalls, thanks or asks questions is no list of next steps: it is drawn without the plan's column
    heads, and its dates may look back."""
    if asked_steps or kind in ("decision", "diagnosis", "update") and not named:
        return
    for s in slides or []:
        if isinstance(s, dict) and s.get("archetype") == "closing" and not any(
                isinstance(st, dict) and (st.get("owner") or st.get("timing")) for st in s.get("steps") or []):
            s["recalls"] = True
