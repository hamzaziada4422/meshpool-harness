"""The MD's deterministic gate for a Word document: python -m engines.review.doc_md file.docx [--kind memo].

Each rule W1..W20 is one thing an MD sends a document back for. They are hard gates: a fail is listed with the place and
the fix. The kind of document (engines/review/doc_kinds.py) decides which rules apply (a letter has no executive summary).
The user's own request overrides: pass the request and what it names is not objected to (see `allow`).
grade() never raises: a file it cannot read is reported, not failed on a guess.
"""
from __future__ import annotations

import itertools
import re
import sys
from pathlib import Path

from engines.review import doc_kinds as K
from engines.review import doc_words as DW
from engines.review.doc_news import gives_the_news

PLACEHOLDER = re.compile(rf"\b(TBD|TBC|TODO|FIXME|lorem ipsum|XXX+|to be confirmed|to be determined|{DW.BLANK}|"
                         r"your (?:company|name) here|company name here)\b|\[(?:insert|name|company|date|client|your)[^\]]*\]|"
                         r"\{\{[^}]*\}\}|\?{3,}|#(REF|DIV/0|VALUE|NAME|N/A)[!?]?", re.I)
# [Your name], [Landlord's address], [Postcode]: in the user's own letter or agreement a field for a detail only the user
# has is right. Sent back as an error it became dotted lines and "the tenant named in the lease" (24 December 2026).
OWN_FIELD = re.compile(r"\[(?!insert\b)[^\]\d]{0,40}\b(?:names?|address|post ?code|zip(?: code)?|e-?mail|phone|telephone|mobile|contact details|"
                       r"signature|job title|position|(?:reference|account|policy|company|lease|contract) (?:number|no\.?|date)|clause(?: number)?|"
                       r"date of (?:birth|the lease|the contract|the agreement))\b[^\]\d]{0,20}\]", re.I)
MD_LEAK = re.compile(r"(\*\*[^*\n]+\*\*|^#{1,6}\s|```|^\s*\|?\s*:?-{3,}:?\s*\|)", re.M)
AI_TELL = re.compile(r"\b(as an ai|i hope this (?:email )?finds you|certainly!|"
                     r"in today'?s fast[- ]paced|it is important to note that|delve into|rich tapestry)\b", re.I)
HERE_IS = re.compile(r"\bhere is the (?:document|report|memo)\b", re.I)      # filler, but not in a letter that sends a report
SOURCE_WORDS = re.compile(r"\b(source|sources|per |according to|based on|as reported|filings?|annual report|10-k|10-q|survey|"
                          r"estimate[sd]?|assum(?:e|es|ed|ption|ptions)|management|provided by|from the (?:client|user|data)|"
                          r"our (?:analysis|calculation|model)|calculated|derived|reuters|bloomberg|statista|imf|world bank|"
                          r"census|bls|oecd|gartner|mckinsey|ipcc)\b|\[\d+\]|\(\w[\w .&-]*,? ?(?:19|20)\d\d\)|https?://", re.I)
FIGURE = re.compile(r"(?<![\w.])(?:[$€£¥]\s?\d[\d,.]*\s?(?:k|m|mm|bn|b|million|billion|thousand|trillion)?|"
                    r"\d[\d,.]*\s?(?:%|percent|x|bps|million|billion|trillion|bn|mm)\b|\d{1,3}(?:,\d{3})+(?:\.\d+)?)", re.I)
NUM = re.compile(r"^[-+(]?\s*[$€£¥]?\s*\(?(\d[\d,]*\.?\d*)\)?\s*(%|x|bn|m|k|mm|b)?\)?$", re.I)
REF = re.compile(r"\b(Table|Figure|Chart|Exhibit|Appendix|Section|Annex)\s+([A-Z]|\d+(?:\.\d+)?)\b")
ACRO = re.compile(r"\b[A-Z]{3,6}\b")
COMMON = set("USD EUR GBP CEO CFO COO CTO CIO PDF API FAQ NDA SOP KPI ROI GDP VAT USA UAE KSA EBIT EBITDA WACC DCF IPO ESG HR IT AI "
             "URL FTE YTD QTD MTD CAGR EPS FCF LBO IRR NPV SaaS PMO RFP SLA OKR CRM ERP B2B B2C USA EGP SAR AED EMEA APAC LATAM "
             "AND THE FOR NOT ALL TBD TBC TODO NOTE".split())
KEY_NOUNS = r"(revenue|sales|ebitda|ebit|net income|profit|margin|headcount|employees|budget|cost|costs|price|valuation|market share|growth|churn|users|customers)"
SECTION = {"summary": r"\b(executive summary|summary|bottom line|recommendation|key (?:points|findings|takeaways)|overview|purpose|decision|conclusion|abstract|in short|tl;?dr)\b",
           "next": r"\b(next steps?|recommendations?|actions?|way forward|decisions? (?:needed|required)|proposed (?:actions?|plan)|conclusion|roadmap|what happens next|what (?:you|we) (?:need|have) to do|what to do now)\b"}
DEMANDING = {"proposal": "price", "memo": "recommendation"}
LONG_PARA, WALL = 170, 650


def _blocks(path: str):
    """[(kind, style, text, extra)]: ('p', style, text, has_footnote_or_link) and ('t', rows, caption-ish, header_bold)."""
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    doc = Document(path)
    out = []
    for el in doc.element.body.iterchildren():
        tag = el.tag.rsplit("}", 1)[-1]
        if tag == "p":
            p = Paragraph(el, doc)
            xml = el.xml
            ref = "footnoteReference" in xml or "hyperlink" in xml or "endnoteReference" in xml
            out.append(("p", p.style.name if p.style is not None else "", p.text, ref))
        elif tag == "tbl":
            t = Table(el, doc)
            rows = [[c.text.strip() for c in r.cells] for r in t.rows]
            bold = False
            try:
                bold = all(any(r.bold for r in c.paragraphs[0].runs) for c in t.rows[0].cells if c.text.strip())
            except Exception:  # noqa: BLE001, S110
                pass
            out.append(("t", rows, "", bold))
    return out


def _is_heading(style: str) -> bool:
    return style.lower().startswith(("heading", "title"))


def _level(style: str) -> int:
    m = re.search(r"(\d)", style)
    return 0 if style.lower() == "title" else int(m.group(1)) if m else 1


def _val(cell: str):
    m = NUM.match(cell.replace("−", "-").strip())
    if not m:
        return None
    v = float(m.group(1).replace(",", "") or 0)
    return -v if cell.strip().startswith(("-", "(")) else v


def _format(cell: str) -> str | None:
    """"pct", "cur" or "plain" for a figure, None for words."""
    return None if _val(cell) is None else "pct" if "%" in cell else "cur" if re.search(r"[$€£¥]", cell) else "plain"


def _fail(rule: str, message: str, fix: str = "") -> dict:
    return {"rule": rule, "message": message, "fix": fix, "scope": "content"}


def _sentences(t: str):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", t) if s.strip()]


MEMO_LINE = re.compile(r"^\s*(?:to|from|date|subject|re|cc|bcc|attn|attention|memo(?:randum)?)\s*(?::|$)", re.I)
# a memo or email that announces a decision opens with it: "We are moving to hybrid working: from 1 February...",
# "Effective 1 March, ...", "Please agree your pattern by 16 January."
ANNOUNCE = re.compile(r"\b(?:we are (?:moving|introducing|changing|launching|adopting|replacing|closing|opening|"
                      r"starting|ending|updating)|we (?:will|have decided|have agreed)|effective (?:from |on )?\w|"
                      r"(?:from|starting|as of|beginning) (?:\d|mon|tue|wed|thu|fri|sat|sun|jan|feb|mar|apr|may|jun|"
                      r"jul|aug|sep|oct|nov|dec|next|this)|please \w+(?: \w+){0,6} (?:by|before) )", re.I)


def files_of(words: str, root) -> list[Path]:
    """The files of the chat a document can take its figures from: what the person attached, and the workbooks and tables in the chat's folder."""
    from engines.review import asks
    root = Path(root)
    tables = [p for p in root.iterdir() if p.suffix.lower() in (".xlsx", ".xlsm", ".csv") and not p.name.startswith("~$")] if root.is_dir() else []
    return list(dict.fromkeys(p.resolve() for p in [*asks.attached(words, root), *tables]))


class _Named:
    """The files of the chat that the text names, and whether a figure stands in one of them."""

    def __init__(self, files, text: str, own: str):
        from engines.review import asks
        from engines.sheets import book as B, said as S
        low = text.casefold()
        paths = [p for p in map(Path, files or ()) if p.name.casefold() in low and p.name != Path(own).name]
        books = [p for p in paths if p.suffix.lower() in B.BOOKS]
        figs = [f for p in books for f in B.build(p)]
        self.said, self.index = S.mentions, S.Index(figs + _gaps(figs)) if books else None
        rest = [asks._text_of(p) for p in paths if p not in books]
        self.given = S.Given(rest) if any(rest) else None

    def holds(self, text: str) -> bool:
        said = self.said(text) if self.index or self.given else []
        return bool(said) and all(self.index and self.index.fits(s) or self.given and self.given.has(s) for s in said)


def _gaps(figs: list[dict]) -> list[dict]:
    """What two cells of one row are apart ("saves 160,000"): worked out from the workbook, so it comes from there."""
    rows: dict = {}
    for f in figs:
        if isinstance(f.get("value"), (int, float)):
            rows.setdefault((f.get("sheet"), f["name"], f.get("unit")), []).append(f)
    return [dict(a, value=abs(a["value"] - b["value"])) for same in rows.values() if len(same) <= 12 for a, b in itertools.combinations(same, 2)
            if a["value"] != b["value"]]


_LABELLED = re.compile(r"\s*[^\W\d_]{2,}(?:[ \u00a0][^\W\d_]+){0,2}[ \u00a0]?[:\uff1a]\s*\S")
_YEAR = re.compile(r"(?<!\d)(?:19|20)\d\d(?!\d)")


def _told_once(blocks, figures) -> bool:
    """One line gives the source of the whole text, and it is known by where it stands, not by its words. It holds no figure but a year or a date and
    has the figures beside it: a sentence before the first of them ("... the audited accounts for 2025"), or a line "Source: ..." with a year
    after them or right under a table. figures: the places of the paragraphs and tables that hold some."""
    if not figures:
        return False
    first = min(figures)
    for i, b in enumerate(blocks):
        if b[0] != "p" or _is_heading(b[1]) or i in figures or MEMO_LINE.match(b[2]) or len(b[2].split()) > 30:
            continue
        near = next((j for j in range(i - 1, -1, -1) if blocks[j][0] == "t" or blocks[j][2].strip()), -1)
        if _LABELLED.match(b[2]) and i > first and (_YEAR.search(b[2]) or near in figures and blocks[near][0] == "t"):
            return True
        after = next((j for j in range(i + 1, len(blocks)) if blocks[j][0] == "t" or blocks[j][2].strip()), -1)
        if after == first and i and _YEAR.search(b[2]) and len(_sentences(b[2])) == 1:
            return True
    return False


def grade(path: str, kind: str | None = None, request: str = "", files=(), sheet: dict | None = None) -> dict:
    """{"kind", "fails": [{"rule","message","fix"}], "notes": [str], "passed": bool, "stats": {...}}. files: those of the chat (files_of), which can
    be the source of a figure; sheet: the job sheet, which says what kind of document was asked for."""
    try:
        blocks = _blocks(str(path))
    except Exception as e:  # noqa: BLE001
        return {"kind": kind or "document", "fails": [], "notes": [f"could not read the document ({type(e).__name__})"],
                "passed": False, "stats": {}, "unchecked": True}
    paras = [(i, b) for i, b in enumerate(blocks) if b[0] == "p"]
    texts = [b[2] for _, b in paras if b[2].strip()]
    head = "\n".join(texts[:12])
    kind = kind or K.asked_kind(sheet, path) or K.classify(request, "word", head)
    names = " | ".join(b[2].lower() for _, b in paras if _is_heading(b[1]))
    if kind in ("document", "brief") and re.search(r"\b(?:experience|employment)\b", names) and re.search(r"\beducation\b", names):
        kind = "cv"
    spec = K.KINDS.get(kind) or K.KINDS["document"]
    req = (request or "").lower()
    fails: list[dict] = []
    notes: list[str] = []
    full = "\n".join(texts)
    words = len(full.split())
    foreign = sum(c.isalpha() and ord(c) > 0x36F for c in full) > sum(c.isalpha() for c in full) / 2
    #                                                       # Arabic, Greek, Chinese...: the word lists below are English
    short = words < 120                                   # a note or a line: structure rules would be noise

    # W1 title
    if not short and kind != "letter" and not any(_is_heading(b[1]) for _, b in paras if b[2].strip()):
        fails.append(_fail("W1", "No title or headings: the reader cannot see what this is or navigate it.",
                           "Add a title and Heading styles for the sections."))
    # W3 placeholders and leftovers
    from engines.review.asked_for import is_template
    own = kind in K.OWN_FACTS
    fields = list(dict.fromkeys(m.group(0) for m in OWN_FIELD.finditer(full))) if own else []
    for m in [] if is_template(request) else [x for x in PLACEHOLDER.finditer(full) if x.group(0) not in fields][:5]:      # a template keeps its [Your Name]
        fails.append(_fail("W3", f"Placeholder or error left in the text: '{m.group(0)}'.", "Write the real content or remove it."))
    leak = MD_LEAK.search(full)
    if leak:
        fails.append(_fail("W3", f"Markdown leaked into the document: '{leak.group(0).strip()[:30]}'.", "Remove the markers; use Word styles."))
    for m in (list(AI_TELL.finditer(full)) + ([] if kind == "letter" else list(HERE_IS.finditer(full))))[:2]:
        fails.append(_fail("W3", f"Chat filler in a document: '{m.group(0)}'.", "Delete it; write as the author."))
    first = [b for _, b in paras if b[2].strip() and not _is_heading(b[1]) and not MEMO_LINE.match(b[2])][:3]
    lead = " ".join(b[2] for b in first)[:600]
    news = bool(ANNOUNCE.search(lead) or gives_the_news(lead))
    # W2 answer first
    if spec.get("answer_first") and not short and not foreign and "no summary" not in req:
        # a memo's routing lines (To:, From:, Date:, Subject:) are not its opening: the stress run "memo" was sent
        # back twice for a memo whose first sentence was the decision and its date
        top_heads = [b[2] for _, b in paras if _is_heading(b[1]) and b[2].strip()][:3]
        ok = (any(re.search(SECTION["summary"], h, re.I) for h in top_heads)
              or re.match(r"\s*(recommendation|bottom line|in short|summary|we recommend|i recommend|decision|purpose|the purpose|this (memo|report|proposal|letter|note) (recommends|proposes|asks|summari[sz]es|sets out|requests))", lead, re.I)
              or re.search(r"\b(recommend|propose|conclude|we (?:ask|request)|approve|decision)\b", lead, re.I)
              or (kind in ("memo", "email", "letter", "plan", "document") and news)
              or (kind == "letter" and lead)
              or (kind == "document" and not DW.slow_start(lead)))
        if not ok:
            fails.append(_fail("W2", "The answer does not come first: the opening neither states the conclusion nor the ask.",
                               "Open with the recommendation or decision and its key figure; put background after it."))
    # W4 headings
    prev, heads = 0, [(i, b) for i, b in paras if _is_heading(b[1]) and b[2].strip()]
    for _, (_, st, tx, _) in heads:
        lv = _level(st)
        if prev and lv > prev + 1 and lv > 1:
            fails.append(_fail("W4", f"Heading '{tx[:50]}' skips a level (H{prev} to H{lv}).", "Use the next level down."))
            break
        prev = lv or prev
    for idx, (i, b) in enumerate(heads):
        nxt = blocks[i + 1] if i + 1 < len(blocks) else None
        while nxt and nxt[0] == "p" and not nxt[2].strip() and i + 2 < len(blocks):
            i += 1
            nxt = blocks[i + 1]
        # the document's own title is not a section, nor is its kind under it ("Memorandum")
        titled = nxt is not None and (idx == 0 and b[2].strip() == texts[0].strip()
                                      or idx == 1 and b[2].strip() == texts[1].strip() and DW.only_the_kind(b[2]))
        if not titled and (nxt is None or (nxt[0] == "p" and _is_heading(nxt[1]) and _level(nxt[1]) <= _level(b[1]))):
            fails.append(_fail("W4", f"Section '{b[2][:50]}' is empty.", "Write it or remove the heading."))
            break
    # W5 sourcing
    src_anywhere = bool(re.search(r"\b(sources?|references|notes?|bibliography)\s*:|^\s*(sources?|references|bibliography)\s*$", full, re.I | re.M)) \
        or any(b[3] for _, b in paras)
    once = _told_once(blocks, {i for i, b in enumerate(blocks) if (FIGURE.search(b[2]) and not _is_heading(b[1]) if b[0] == "p" else any(_val(c) is not None for r in b[1][1:] for c in r[1:]))})
    named = _Named(files, full, path)                     # "The model is in Kiln.xlsx": the source of each figure that is found in it
    unsourced, sourced, opening, under = [], 0, [], ""
    for i, b in paras:
        t = b[2]
        if _is_heading(b[1]):
            under = t
            continue
        if not FIGURE.search(t):
            continue
        if all(DW.OWN_TERMS.search(s) for s in _sentences(t) if FIGURE.search(s)):
            continue                                      # the writer's own price, limit or salary: they are the source
        near = t + " " + " ".join(x[2] for x in blocks[i + 1:i + 3] if x[0] == "p" and re.match(r"\s*(source|sources|note)\b", x[2], re.I))
        if SOURCE_WORDS.search(near) or b[3] or named.holds(t):
            sourced += 1
        elif (first and b is first[0]) or re.search(SECTION["summary"], under, re.I):
            opening.append(t)
        else:
            unsourced.append(t)
    if unsourced or not sourced:                          # a summary needs no source of its own when the text below has them
        unsourced = opening + unsourced
    asks_source = kind not in K.OWN_FACTS and not foreign and not once
    if asks_source and unsourced and (len(unsourced) >= 2 or not src_anywhere):
        e = unsourced[0].strip()[:90]
        fails.append(_fail("W5", f"{len(unsourced)} paragraph(s) state figures with no source, for example: \"{e}\".",
                           "Name the file they come from once, or the source beside a figure from elsewhere (Source: name, date), and say "
                           "which are assumptions or estimates."))
    for i, b in [(i, b) for i, b in enumerate(blocks) if b[0] == "t"]:
        body = b[1][1:]
        numeric = sum(_val(c) is not None for r in body for c in r[1:])
        after = blocks[i + 1] if i + 1 < len(blocks) else None
        before = blocks[i - 1] if i else None
        has = any(x and x[0] == "p" and re.match(r"\s*(source|sources|note|notes)\b", x[2], re.I) for x in (after, before)) \
            or any(re.search(r"source", c, re.I) for c in b[1][0] + (b[1][-1] if b[1] else []))
        if asks_source and kind != "proposal" and numeric >= 4 and not has and not src_anywhere \
                and not all(named.holds(c) for r in body for c in r[1:] if _val(c) is not None):
            fails.append(_fail("W5", "A table of figures has no source line under it.", "Add 'Source: ...' or 'Note: assumptions ...' under the table."))
            break
    # W7 arithmetic + W8 formats + W9 table hygiene
    for i, b in [(i, b) for i, b in enumerate(blocks) if b[0] == "t"]:
        rows = b[1]
        if len(rows) < 2:
            continue
        width = max(len(r) for r in rows)
        hdr = rows[0]
        if kind != "form" and DW.header_missing(rows, width):
            fails.append(_fail("W9", "A table column has no header.", "Name every column, with its unit."))
        # the empty cells before "Subtotal" and "Total due", and a form's, are meant
        blanks = 0 if kind == "form" else DW.blank_cells(rows)
        if blanks and blanks >= 2:
            fails.append(_fail("W9", f"A table has {blanks} blank cells.", "Fill them or write n/a or a dash."))
        tot = next((k for k, r in enumerate(rows) if k > 0 and re.match(r"\s*(grand )?(total|sum)\b", r[0], re.I)), None)
        by_row = DW.one_measure_a_row(rows, _format)
        for c in range(1, width):
            col = [(_val(r[c]) if c < len(r) else None) for r in rows[1:]]
            fmts = {_format(r[c]) for r in rows[1:] if c < len(r)} - {None}
            if len(fmts) > 1 and fmts != {"cur", "plain"} and not by_row:
                fails.append(_fail("W8", f"Column '{hdr[c][:30] if c < len(hdr) else c}' mixes formats ({', '.join(sorted(fmts))}).", "One unit and format per column."))
                break
            shares = re.search(r"share|mix|split|allocation|% of|weight", hdr[c] if c < len(hdr) else "", re.I)
            adds = (fmts != {"pct"} or shares) and not DW.not_added_up(hdr, c)      # rates do not add up
            if tot is not None and col[tot - 1] is not None and adds:
                t = col[tot - 1]
                s = DW.wrong_total([r[0] for r in rows[1:tot]], col[:tot - 1], t)
                if s is not None:
                    fails.append(_fail("W7", f"Total does not add up in column '{hdr[c][:30]}': rows sum to {s:g}, total says {t:g}.", "Correct the total or the rows."))
                    break
            if "%" in " ".join(hdr[c:c + 1]) + " ".join(r[c] for r in rows[1:] if c < len(r) and "%" in r[c]) and re.search(r"share|mix|split|allocation|% of", (hdr[c] + " " + hdr[0]), re.I):
                vals = [v for v in col if v is not None]
                if tot is None and len(vals) >= 3 and 90 <= sum(vals) <= 110 and abs(sum(vals) - 100) > 1.0:
                    fails.append(_fail("W7", f"Shares in '{hdr[c][:30]}' sum to {sum(vals):g}%, not 100%.", "Fix the shares."))
                    break
    # W6 same figure, two values
    seen: dict = {}
    for t in texts:
        for s in _sentences(t):
            yr = re.findall(r"\b(?:19|20)\d\d\b", s)
            for m in re.finditer(r"\b" + KEY_NOUNS + r"\b(.{0,30}?)(" + FIGURE.pattern + ")", s, re.I):
                if not yr:
                    continue
                val = m.group(3)
                new = re.match(r"\s*to\s+(" + FIGURE.pattern + ")", s[m.end():], re.I)
                if new and re.search(r"\bfrom\s*$", m.group(2), re.I):
                    val = new.group(1)                      # "from £60,000 to £65,000": the new value is the figure
                val = re.sub(r"\s", "", val.lower())
                key = (m.group(1).lower(), tuple(yr), DW.whose(s, m.start(), m.group(2)), _format(val) == "pct")
                seen.setdefault(key, set()).add(val)
    for (noun, yr, _whose, _pct), vals in seen.items():
        if len(vals) > 1:
            fails.append(_fail("W6", f"'{noun}' for {'/'.join(yr)} is given as {' and '.join(sorted(vals))}.", "Use one value everywhere, or say why they differ (definition, scope)."))
            break
    # W10 readability
    for t in texts:
        if len(t.split()) > LONG_PARA:
            fails.append(_fail("W10", f"A paragraph runs {len(t.split())} words: \"{t[:60]}...\".", "Split it; one point per paragraph."))
            break
    run = 0
    for _, b in paras:
        if _is_heading(b[1]):
            run = 0
        elif b[2].strip():
            run += len(b[2].split())
            if run > WALL:
                fails.append(_fail("W10", f"{run}+ words with no heading, list or table.", "Break it with headings and bullets."))
                break
    long_s = [s for t in texts for s in _sentences(t) if len(s.split()) > 60]
    if long_s:
        notes.append(f"{len(long_s)} sentence(s) over 60 words, for example: \"{long_s[0][:70]}...\"")
    # W11 spacers
    empties = 0
    for _, b in paras:
        empties = empties + 1 if not b[2].strip() else 0
        if empties >= 3:
            fails.append(_fail("W11", "Three or more empty paragraphs in a row used as spacing.", "Use paragraph spacing or a page break."))
            break
    # W12 repetition
    sents, part = [], 0
    for _, b in paras:                                    # clauses of a contract match on purpose: there, only within one
        part += kind == "contract" and _is_heading(b[1])
        sents += [(part, re.sub(r"\W+", " ", s.lower()).strip()) for s in _sentences(b[2]) if len(s.split()) >= 8]
    dup = next((s[1] for s in dict.fromkeys(sents) if sents.count(s) > 1), None)
    if dup:
        fails.append(_fail("W12", f"The same sentence appears twice: \"{dup[:70]}...\".", "Say it once."))
    # W13 next steps
    # a memo that only announces something has nothing to decide: the news is the whole of it
    told = kind == "memo" and news and not re.search(r"\b(?:recommend|propose|approv|decide|decision)", lead, re.I)
    if spec.get("next_steps") and not told and not short and not foreign and "no next steps" not in req:
        tail = " ".join(b[2] for _, b in paras[-14:]) + " " + " ".join(b[2] for _, b in heads)
        if not re.search(SECTION["next"], tail, re.I):
            fails.append(_fail("W13", "No recommendation or next steps at the end: the reader does not know what happens next.",
                               "Close with actions, owners and dates."))
    # W14 kind structure + W15 date
    if not short and not foreign:
        heads_txt = " ".join(b[2] for _, b in heads)
        for name, pat in spec.get("sections") or []:
            if pat is None:
                continue
            if not re.search(pat, full if name in ("header", "salutation", "closing") else heads_txt + " " + full[:3000], re.I):
                fails.append(_fail("W14", f"A {spec['label']} needs a {name} and this has none.", f"Add the {name}."))
        if spec.get("dated") and not DW.DATE.search(full):
            fails.append(_fail("W15", f"A {spec['label']} carries a date and this has none.", "Add the date."))
    # W16 references that point nowhere
    caps = {(m.group(1).lower(), m.group(2)) for t in texts for m in re.finditer(r"^\s*(Table|Figure|Chart|Exhibit|Appendix|Annex|Section)\s+([A-Z]|\d+(?:\.\d+)?)\b", t)}
    caps |= {(w.lower(), n) for _, b in heads for w, n in re.findall(r"\b(Appendix|Annex|Section)\s+([A-Z]|\d+(?:\.\d+)?)\b", b[2])}
    ntab = sum(1 for b in blocks if b[0] == "t")
    title = texts[0] if heads and texts[0] == heads[0][1][2] else ""
    for t in texts:
        for m in REF.finditer(t):
            w, n = m.groups()
            lw = w.lower()
            if DW.points_elsewhere(t, m.end(), kind, title) or (lw, n) in caps or (lw == "table" and n.isdigit() and int(n) <= ntab) or lw == "section" and any(re.match(rf"\s*{re.escape(n)}\b", x[2]) for _, x in heads):
                continue
            if lw in ("table", "figure", "chart", "exhibit", "appendix", "annex"):
                fails.append(_fail("W16", f"The text refers to {w} {n} but the document has none.", "Add it or remove the reference."))
                break
        else:
            continue
        break
    # W17 acronyms (note only)
    undefined = []
    for a in dict.fromkeys(ACRO.findall(full)):
        if a in COMMON or a.isdigit():
            continue
        if not re.search(r"\(" + a + r"\)|" + a + r"\s*\(", full):
            undefined.append(a)
    if len(undefined) >= 3:
        notes.append("acronyms never spelled out: " + ", ".join(undefined[:6]))
    # W19 superlatives
    for t in texts:
        m = DW.CLAIM.search(t)
        if m and not (FIGURE.search(t) and SOURCE_WORDS.search(t)):
            fails.append(_fail("W19", f"Claim with no evidence: '{m.group(0)}' in \"{t[:70]}...\".", "Give the figure and its source, or say it plainly."))
            break
    stats = {"words": words, "paragraphs": len(texts), "tables": sum(1 for b in blocks if b[0] == "t"), "headings": len(heads)}
    return {"kind": kind, "fails": fails, "notes": notes, "passed": not fails, "stats": stats, "fields": fields}


def fix_text(res: dict, limit: int = 8) -> str:
    """The failures as instructions for the builder ("" when it passes)."""
    if not res.get("fails"):
        return ""
    lines = [f"- {f['message']} {f['fix']}".strip() for f in res["fails"][:limit]]
    more = len(res["fails"]) - limit
    return "\n".join(lines) + (f"\n- and {more} more." if more > 0 else "")


def main(argv=None) -> int:
    a = sys.argv[1:] if argv is None else list(argv)
    if not a:
        print("usage: python -m engines.review.doc_md file.docx [--kind memo] [--request 'text']")
        return 2
    kind = a[a.index("--kind") + 1] if "--kind" in a else None
    req = a[a.index("--request") + 1] if "--request" in a else ""
    r = grade(a[0], kind, req)
    print(("PASS" if r["passed"] else "FAIL") + f" ({r['kind']}): {r['stats']}")
    print(fix_text(r))
    for n in r["notes"]:
        print("note:", n)
    return 0 if r["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
