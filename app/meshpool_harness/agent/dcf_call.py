"""dcf_from_scanned's arguments as the user meant them, before the engine runs.

A live run (Edita, 2026-12-11) called dcf_from_scanned once with only the output name, Edita_PE_DCF.xlsx, as the
report's path. The tool answered "File not found" / "Give the report's path, or the company's name", the model read
it as "nothing was written" and spent 23 minutes writing an openpyxl script by hand. The user had said "invest in
Edita, the Egyptian F&B company" and named the file: everything the engine needed was in the chat.

    kw, notes = normalize(kw, asked="...the user's latest messages...", exists=lambda p: ..., own_book=...)

- a path naming a workbook (.xlsx / .xlsm) that does not exist is the output name, not a report to read;
- with no company, the company is taken from the user's words ("invest in Edita", "a DCF of Juhayna") or from the
  output name less its generic words (Edita_PE_DCF.xlsx -> Edita);
- with no country, a demonym or exchange in the user's words gives it ("the Egyptian F&B company" -> Egypt);
- a private-equity ask (PE, PIPE, IRR, MOIC, a stake, a holding period, "5 years forward") adds answers.deal, so the
  workbook carries the Returns tab; a fund that measures in dollars sets the deal currency to USD.
Each inference is said in notes, so the reply tells the user what was read from their words.
"""
from __future__ import annotations

import re
from pathlib import Path

GENERIC = {"dcf", "pe", "pipe", "lbo", "model", "valuation", "returns", "final", "draft", "new", "updated", "v1", "v2",
           "v3", "copy", "workbook", "analysis", "fund", "investment", "company", "equity", "the", "of", "for", "and",
           "xlsx", "xlsm", "irr", "deal", "memo", "report", "financials"}
DEMONYMS = {"egyptian": "Egypt", "saudi": "Saudi Arabia", "emirati": "United Arab Emirates", "uae": "United Arab Emirates",
            "moroccan": "Morocco", "nigerian": "Nigeria", "kenyan": "Kenya", "jordanian": "Jordan", "kuwaiti": "Kuwait",
            "qatari": "Qatar", "omani": "Oman", "bahraini": "Bahrain", "turkish": "Turkey", "indian": "India",
            "pakistani": "Pakistan", "american": "United States", "british": "United Kingdom", "egx": "Egypt",
            "tadawul": "Saudi Arabia", "adx": "United Arab Emirates", "dfm": "United Arab Emirates",
            "south african": "South Africa"}
_LEAD = (r"(?:invest(?:ing|ment)?\s+in|a\s+stake\s+in|stake\s+in|buy(?:ing)?\s+into|acquir(?:e|ing)|"
         r"(?:dcf|valuation|model|value)\s+(?:of|for|on)|valu(?:e|ing)|pe\s+(?:case|view)\s+(?:on|for))")
_NAME = r"([A-Z][\w&.\-']*(?:\s+(?:[A-Z][\w&.\-']*|&|for|of))*)"
_STOP_TAIL = re.compile(r"\s+(?:for|of|&)$")
_PE = re.compile(r"\b(PE|P\.E\.|private equity|PIPE|IRR|MOIC|money multiple|stake|holding period|exit (?:multiple|"
                 r"year)|years? (?:forward|hold)|LBO|buy-?out|fund)\b", re.I)
_USD = re.compile(r"\b(USD|US\$|dollars?|dollar[- ]based|\$)\s*(?:fund|investor|returns?|terms|denominated)?\b"
                  r"|\b(?:fund|investor|returns?)\s+(?:in|measured in)\s+(?:USD|dollars?|US\$)", re.I)


def company_from_words(text: str) -> str:
    for m in re.finditer(_LEAD + r"\s+(?:the\s+)?" + _NAME, text or "", re.I):
        name = _STOP_TAIL.sub("", m.group(1)).strip(" .,'")
        words = [w for w in name.split() if w.lower() not in GENERIC]
        if words and words[0][0].isupper():
            return " ".join(words)[:60]
    return ""


def company_from_filename(name: str) -> str:
    stem = Path(name or "").stem
    parts = [p for p in re.split(r"[_\-\s.]+", stem) if p]
    keep = [p for p in parts if p.lower() not in GENERIC and not re.fullmatch(r"v?\d+|fy\d{2,4}|\d{4}", p.lower())]
    return " ".join(keep)[:60] if keep and keep[0][:1].isalpha() else ""


def country_from_words(text: str) -> str:
    low = f" {(text or '').lower()} "
    for k, v in DEMONYMS.items():
        if re.search(rf"\b{re.escape(k)}\b", low):
            return v
    return ""


def deal_from_words(text: str) -> dict | None:
    if not _PE.search(text or ""):
        return None
    deal: dict = {}
    if _USD.search(text or ""):
        deal["currency"] = "USD"
    m = re.search(r"(\d{1,2})\s*(?:-|\s)?\s*years?\s+(?:hold|holding|forward|exit|horizon)", text or "", re.I) or \
        re.search(r"(?:hold(?:ing)?(?:\s+period)?|horizon|exit)\s+(?:of\s+|in\s+)?(\d{1,2})\s*years?", text or "", re.I)
    if m and 1 <= int(m.group(1)) <= 10:
        deal["holding_years"] = int(m.group(1))
    m = re.search(r"(\d{1,2}(?:\.\d+)?)\s*%\s+(?:stake|of the (?:company|shares))", text or "", re.I)
    if m:
        deal["stake_pct"] = float(m.group(1)) / 100
    return deal


def normalize(kw: dict, asked: str = "", exists=None, own_book=None) -> tuple[dict, list]:
    """The call's arguments with the user's evident meaning filled in (see the module text), and what was inferred."""
    kw = dict(kw)
    notes = []
    words = f"{asked or ''} {kw.get('brief') or ''}"
    fname = str(kw.get("filename") or kw.get("path") or "")
    words_deal = words + " " + re.sub(r"[_\-.]+", " ", Path(fname).stem)    # Edita_PE_DCF: a PE view
    path = str(kw.get("path") or "").strip()
    exists = exists or (lambda p: Path(p).exists())
    if path and Path(path).suffix.lower() in (".xlsx", ".xlsm") and not exists(path) and \
            not (own_book and own_book(path, kw.get("filename"))):
        kw["filename"] = kw.get("filename") or Path(path).name
        kw["path"] = None
        notes.append(f"{Path(path).name} is the workbook to write, not a report to read: it is the output name.")
    if not str(kw.get("company") or "").strip() and not str(kw.get("path") or "").strip() and kw.get("financials") is None:
        c = company_from_words(words) or company_from_filename(str(kw.get("filename") or ""))
        if c:
            kw["company"] = c
            notes.append(f"Company taken from the request: {c}.")
    if kw.get("company") and not kw.get("country"):
        ct = country_from_words(words)
        if ct:
            kw["country"] = ct
            notes.append(f"Listed in {ct} (from the request).")
    deal = deal_from_words(words_deal)
    if deal is not None:
        ans = dict(kw.get("answers") or {})
        if not isinstance(ans.get("deal"), dict):
            ans["deal"] = deal
            kw["answers"] = ans
            notes.append("A private-equity view was asked for: the workbook carries a Returns tab (IRR and money "
                         "multiple from dated cash flows" + (", in USD as well" if deal.get("currency") else "") + ").")
    return kw, notes
