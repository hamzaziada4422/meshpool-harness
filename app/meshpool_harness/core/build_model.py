"""Which model makes decks and financial models: the setting "Model for decks and financial models" (MH_BUILD_MODEL).

Empty, the default: the chat's own model, and nothing at all changes. Set: the slides engine's jobs, a data job that is a
financial model, and a chat turn that makes one itself run on it. Everything else stays on the chat's model: questions, Word
files, plain tables and trackers, and a small change to a file that is there.

An economy model makes these thin, so the chat says once per model on this computer that a stronger one does it better
(ui/agent_api.py Session._stronger_model). Nothing here makes a request."""
from __future__ import annotations

import os
import re

from meshpool_harness.core.swallowed import swallowed

KEY = "MH_BUILD_MODEL"
SEP = "\n\n\u200b"

# The one rule for "economy": the output price in app/defaults/prices.json is under this many dollars per 1M tokens. The
# output price, because a deck or a model is mostly written tokens; this number, because every small model in the table costs
# 1.20 or less and the next one costs 1.96. A model without a price there is not called economy: nothing is said about it.
ECONOMY_UNDER = 1.5
# A model is only offered when its output price there is this or more: the table's general and top models start at 10.
STRONG_FROM = 9.0


# ---- the setting -------------------------------------------------------------------------------------------------------------
def setting() -> str:
    """What the person chose, "" for the chat's own model. Read from the file each time: the office server runs for days."""
    from meshpool_harness import config as C
    try:
        saved = C.read()
    except Exception:  # noqa: BLE001
        saved = {}
    return str((saved[KEY] if KEY in saved else os.environ.get(KEY)) or "").strip()


def chosen() -> str:
    """The model to use for a deck or a financial model, "" for the chat's own. A choice that cannot run counts as none: one the
    company's policy forbids, one of a provider that is not set up, or one the endpoint said it does not have."""
    m = setting()
    if not m:
        return ""
    try:
        from meshpool_harness import policy as POL
        from meshpool_harness import providers as PV
        from meshpool_harness.core import modelcaps as MC
        prov, bare = PV.split(m)
        if not POL.model_allowed(m) or not PV.ready(prov) or MC.is_missing(PV.endpoint(prov)[0], bare):
            return ""
    except Exception as e:  # noqa: BLE001 - in doubt the work goes on, on the chat's model
        swallowed(e, "core.build_model.chosen")
        return ""
    return m


def for_job(engine: str, request: str, chat_model: str | None) -> str | None:
    """The model an engine's job starts with: the chosen one for a deck or a financial model, else the chat's as it was."""
    if engine == "slides" or engine == "data" and models_money(request):
        return chosen() or chat_model
    return chat_model


# ---- what a message asks for -------------------------------------------------------------------------------------------------
_WRITTEN = re.compile(r"\b(?:memos?|reports?|letters?|speech(?:es)?|articles?|essays?|e-?mails?|notes?|papers?|posts?|blogs?|summar(?:y|ies)|"
                      r"word (?:docs?|documents?|files?)|folders?|(?:web ?|(?<!-))pages?|(?:web ?)?sites?|charts?|graphs?|pictures?|images?|posters?|"
                      r"animations?|games?|quiz(?:zes)?)\b|(?<!\w)(?:ال)?(?:مذكره|تقرير|خطاب|رساله|مقال|ملخص|بريد)(?!\w)", re.I)
# What makes a workbook a financial model. The second kind ("a model", "scenarios") says so only beside a word for money or a workbook.
_MONEY = re.compile(r"\b(?:dcf|lbo|valuations?|valuation models?|comps|comparable compan\w+|(?:three|3)[- ]statements?|p&l|profit and loss|"
                    r"income statements?|balance sheets?|cash ?flows?|npv|irr|amorti[sz]ation|unit economics|cap table|budgets?|forecasts?|"
                    r"projections?|break[- ]?even|(?:financial|business|pricing|revenue|operating) models?|financials|"
                    r"mod[eè]les? financiers?)\b|(?<!\w)(?:ال)?(?:نموذج|موديل)\s+(?:ال)?(?:مالي|ماليه|تقييم)|"
                    r"(?<!\w)(?:ال)?(?:تدفقات النقديه|ميزانيه تقديريه|موازنه|توقعات ماليه)", re.I)
_LOOSE = re.compile(r"\b(?:models?|scenarios?|sensitivit(?:y|ies)|what[- ]if|loans?|mortgages?)\b|(?<!\w)(?:ال)?(?:نموذج|موديل|سيناريو)", re.I)
_FRENCH = re.compile(r"\bmod[eè]les? financiers?\b", re.I)       # its verbs are not among the ones the app knows
_BESIDE = re.compile(r"\b(?:excel|xlsx|spreadsheets?|workbooks?|financ\w+|revenues?|costs?|profits?|margins?|prices?)\b|(?<!\w)(?:ال)?(?:اكسل|مالي|ماليه)", re.I)
_CODE = re.compile(r"\b(?:scripts?|programs?|functions?|class(?:es)?|components?|apps?|code|macros?|librar(?:y|ies)|endpoints?|modules?|bugs?|tests?)\b", re.I)
_CLAUSE = re.compile(r"[.!?؟;\n,،؛]+|\b(?:and|then)\b|\s(?=و\w)")
# What starts like this only uses a file that is there: "send the budget to Sara", "open the deck".
_USES = re.compile(r"^\W*(?:(?:please|can you|could you|then|also)\s+)*(?:send|e-?mail|open|read|show|find|delete|remove|move|copy|rename|print|share|"
                   r"upload|download|check|review|look|summari[sz]e|explain|tell|compare|save|close|where|which|"
                   r"ارسل|افتح|اقرا|احذف|انقل|انسخ|لخص|اشرح|راجع)(?!\w)", re.I)
_PART = re.compile(r"\b(?:of|in|on|from) (?:the|this|that|my|our) (?:decks?|presentations?|slides?)\b", re.I)    # "the title of the deck"
_THING = re.compile(r"^\W*(?:an?|another|new|\d[\w-]*)\s+(?:(?!(?:about|of|on|for|to|in|with|from|and)\b)\S+\s+){0,3}?", re.I)      # "a 3-year revenue forecast": the thing itself, no verb
_DECK_JOBS = {"deck", "deck add"}


def _own(text) -> str:
    own = str(text or "").split(SEP)[0]
    if own.startswith("[Plan mode]"):                        # the agent's own words before the person's (Agent._send)
        own = own.partition("\n\n")[2]
    return own.strip()


def models_money(text: str) -> bool:
    """A financial model is asked for: a DCF, a valuation, statements, a forecast, a budget. Not a paper about one, a price
    list, or one number changed in a workbook."""
    from meshpool_harness import dcf_agent as DCFA
    from meshpool_harness import office_intent as OI
    from meshpool_harness.agent import toolset as TS
    own = _own(text)
    if TS.question(re.sub(r"(?i)^\W*what-if\b", "a", own)):
        return False
    plain = OI._FILE.sub(" ", TS._plain(own))                 # "model.xlsx" is a file's name
    loose = bool(_BESIDE.search(plain))

    def named(t):
        m = _MONEY.search(t) or OI._DCF_BUILD.search(t) or loose and _LOOSE.search(t) or None
        w = _WRITTEN.search(t)
        return bool(m and not (w and w.start() <= m.end() + 1))    # "a memo about the DCF", "the budget speech"
    if OI.table_job(plain) and not named(plain):
        return False
    parts = [c for c in _CLAUSE.split(plain) if c and c.strip() and not _USES.search(c)]
    if any(named(c) and TS._acts(c)[0] for c in parts):
        return True
    if not parts or _WRITTEN.search(plain):
        return False
    if DCFA.ASK.search(parts[0]) and DCFA._ASK_VERB.search(parts[0]) or OI.valuation_job(own) or _FRENCH.search(parts[0]):
        return True                                           # "update the DCF", "value Falcon Foods"
    first = parts[0].strip()
    return any(rx.match(first) or (m := _THING.match(first)) and re.match(m.re.pattern + "(?:" + rx.pattern + ")", first, re.I)
               for rx in (_MONEY, *([_LOOSE] if loose else [])))


def makes(text: str) -> bool:
    """The message asks for a deck, for new slides or for a financial model. Not a question, code, or a small change."""
    from meshpool_harness import office_intent as OI
    from meshpool_harness.agent import toolset as TS
    own = _own(text)
    if not own or OI.code_first(own):
        return False
    if TS.question(own):
        return models_money(own)                              # "What-if model of our loan" only looks like one
    if OI.about_code(own) and (c := _CODE.search(own)) and not re.search(r"\bdecks?\b|\bpresentation|\bslides?\b|\bmodel", own[:c.start()], re.I):
        return False                                          # "a script that builds a deck", not "a deck about our app"
    whole = OI._FILE.sub(lambda m: m[0].replace(".", "\0"), own)        # "board.pptx" is one word, not two sentences
    rest = " , ".join(c for c in _CLAUSE.split(whole) if c and c.strip() and not _USES.search(TS._plain(c))).replace("\0", ".")
    if OI.adds_slides(own) or TS.kinds(_PART.sub(" ", rest)) & _DECK_JOBS:
        return True
    return models_money(own)


_MADE = re.compile(r"\.(?:pptx|xlsx|xlsm)\b", re.I)


def builds(text: str, before=()) -> bool:
    """makes(), and for a short answer that goes on with such a request before the file is there ("10 slides", "yes",
    "Go ahead and implement the plan above."): the same. before: the chat's messages, {"role", "content"}, oldest first."""
    from meshpool_harness.agent import toolset as TS
    if makes(text):
        return True
    said = _own(text)
    if not _short(said) or TS.question(said) or TS._office(TS.kinds(said)):
        return False
    for m in reversed([m for m in before or [] if isinstance(m, dict)]):
        c = m.get("content")
        words = _own(c if isinstance(c, str) else " ".join(str(p.get("text", "")) for p in c or [] if isinstance(p, dict)))
        if m.get("role") == "assistant" and _MADE.search(words):
            return False                                     # it is made: this is the next thing
        if m.get("role") != "user" or not words or words.startswith("["):
            continue
        if makes(words):
            return True
        if not _short(words) or TS.question(words) or TS._office(TS.kinds(words)):
            return False
    return False


def _short(words: str) -> bool:
    return len(words.split()) <= 12


# ---- the notice --------------------------------------------------------------------------------------------------------------
def _price_out(model: str) -> float | None:
    """The model's output price in the app's own table: its list price, else what a gateway there bills. None when it has none."""
    from meshpool_harness import providers as PV
    from meshpool_harness.core import usage as U
    bare = PV.split(model)[1]
    U._host_table("")                                         # reads the table's hosts once
    hosts = U._TABLE_CACHE.get(("hosts", str(U._TABLE_FILE))) or {}
    for table in (U._table(), *hosts.values()):
        row = U._match(table, bare)
        if isinstance(row, dict) and isinstance(row.get("out"), (int, float)):
            return float(row["out"])
    return None


def economy(model: str) -> bool:
    p = _price_out(model) if model else None
    return p is not None and p < ECONOMY_UNDER


def _version(mid: str) -> list:
    return [int(n) for n in re.findall(r"\d+", mid)]


def offer(have: str) -> str:
    """A stronger model to name: one from the account's own list, as it was last read (never a request), that the policy allows,
    whose price is known. A favorite first, then the cheapest strong one, then the newest. "" when there is none to name."""
    try:
        from meshpool_harness import config as C
        from meshpool_harness import policy as POL
        from meshpool_harness import providers as PV
        from meshpool_harness.core import modelcaps as MC
        from meshpool_harness.ui import workbench as W
        base, key, _src = PV.endpoint_pair()
        if PV.split(have)[0] != "key" or W._MODELS["key"] != base + "|" + key[-6:]:
            return ""
        fav = set(str(C.read().get("MH_FAVORITE_MODELS") or "").split(","))
        got = []
        for mid in {str(r.get("id") or "") for r in W._MODELS["rows"]} - {""}:
            p = _price_out(mid)
            if p is not None and p >= STRONG_FROM and POL.model_allowed(mid) and not MC.is_missing(base, mid):
                got.append((mid not in fav, p, [-n for n in _version(mid)], mid))
        return min(got)[3] if got else ""
    except Exception as e:  # noqa: BLE001 - the notice goes without a name
        swallowed(e, "core.build_model.offer")
        return ""


def tell_once(model: str) -> bool:
    """True the first time this is asked about a model on this computer, in any chat and after any restart."""
    from meshpool_harness import config as C
    from meshpool_harness import fsio
    from meshpool_harness import providers as PV
    name, new = PV.split(model)[1].lower(), []

    def add(seen):
        seen = [x for x in seen if isinstance(x, str)] if isinstance(seen, list) else []
        if name not in seen:
            new.append(name)
        return seen + new
    f = C.home() / "cache" / "stronger_model_told.json"
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        try:
            fsio.update_json(f, add, [], timeout=2)
        except fsio.CorruptFile:
            fsio.atomic_write_json(f, add([]))
    except Exception as e:  # noqa: BLE001 - not sure it was said before: a notice too few, not one at every deck
        swallowed(e, "core.build_model.tell_once")
        return False
    return bool(new)


def line(ev: dict) -> str:
    """The notice as one line for the terminal."""
    from meshpool_harness.core.modelcaps import display_name
    have, better = (display_name(m) or m for m in (ev["have"], ev.get("offer") or ""))
    return (f"{have} is a low-cost model. A stronger one{', such as ' + better + ',' if better else ''} makes better decks and "
            "financial models. This one goes on as it is. You can choose one in Settings (meshpool ui), from the next build on.")
