"""The limits meshpool's own service states in a few fixed sentences: the month's allowance of one model, a person's budget,
the company's. Waiting a minute helps with none of them, so the work stops, and the person reads which limit it is and what
helps. Only these whole sentences count, and only from meshpool's own service: every other answer is left to the general rules."""
from __future__ import annotations

import re

WORDS = {
    "model": "This month's allowance for this model is used. Switch to another model to go on, or wait until next month.",
    "person": "The spending limit set for you is reached. Ask your workspace admin to raise it.",
    "company": "Your company has used its credit or budget. Ask your workspace admin to add more.",
}
_SPENT = r"Budget has been exceeded! "
_COST = r"Current cost: [\d.e+-]+, Max budget: [\d.e+-]+"
_SENT = {
    "model": r"You have used this month\\*'s allowance for (?:[^\s\"'.]|[ '](?=\S)|\.(?=\w)){1,80}\.",      # the model's name, dots inside it too
    "person": _SPENT + r"(?:Key=seat\. You have used (?:\$[\d.,]+ of your \$[\d.,]+|your) monthly budget\. Ask your workspace admin to raise it\."
              r"|(?=(?:[^\"'\n]{0,200} )?(?:User|Key|TeamMember)=)[^\"'\n]{1,200}?" + _COST + ")",
    "company": _SPENT + r"(?:Team=workspace\. Your company has used its available credit or budget\. Ask your workspace admin to add more\."
               r"|Team=[^\"'\s]{1,100} " + _COST + ")",
}
# the whole message: from the start of the text or of the answer's message to its closing quote, the end, or what the app adds
_RX = {k: re.compile(r"(?:^(?:(?:[^\"'{.!?]|[.!?](?! ))*(?:: | - ))?|\b(?:message|detail|error)\\*[\"']: ?\\*[\"'])" + rx + r"(?: \(reference: \w+\))?(?=\\*[\"']|\s*$|\s*\||\s*\[(?:retry-after|request id)|\s*\(an error event)")
       for k, rx in _SENT.items()}
_CODE = re.compile(r"\b(?:HTTP|code:|status:?) ?(\d{3})\b")
_STREAM = "(an error event in the reply stream)"                            # core/wire.py: it gave no status, and says 502
_SHOWN = re.compile(r"(?:QUOTA: |\w+: )?(" + "|".join(re.escape(w) for w in WORDS.values()) + r")(?=\s*$| \(| The work stopped)")


def _ours() -> bool:
    from meshpool_harness import providers as PV
    # a meshpool key, whatever address it uses; not another service's key and address taken from the environment
    return (PV._cfg("MH_PROVIDER") or "meshpool") == "meshpool" and not PV._env_pair()[0]


def kind(text: str) -> str:
    """"model", "person" or "company" for an error text that holds one of the sentences, else ""."""
    t = str(text or "").strip()
    code, shown = _CODE.search(t), _SHOWN.match(t)
    if code and not (code.group(1) == "429" or code.group(1) == "502" and _STREAM in t):
        return ""
    if shown:                                                              # already in the app's words, handed on as text
        return next(k for k, w in WORDS.items() if w == shown.group(1))
    if not code and not re.match(r"429\b", t):
        return ""
    hit = next((k for k, rx in _RX.items() if rx.search(t)), "")
    return hit if hit and _ours() else ""


def words(text: str) -> str:
    """The sentence the person reads for that limit, or ""."""
    return WORDS.get(kind(text), "")
