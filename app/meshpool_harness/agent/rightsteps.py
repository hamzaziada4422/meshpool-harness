"""What a reply says was done, read, linked and quoted, against what this chat really did (agent/rightcheck.py).

"Sent" after the mail tool failed, "I read the whole lease" after a cut read, a link nobody opened, page 7 of a report of
three pages, a sentence in quotation marks that the contract does not hold, "a formula for the total" over a typed
number. Each check compares the words of the reply with a record: a tool result, the file on disk, the cells.
"""
from __future__ import annotations

import re
from pathlib import Path

from meshpool_harness.agent import evidence as E, samefact as SF, saidnum as S
from meshpool_harness.agent.rightcheck import _AT_ONCE, _NOT_ADDED, _TIME, Finding, _short, added_up

# ------------------------------------------------------------------------------------------------------------------ done
_LOOKS = re.compile(r"^\s*(?:cd\s+\S+\s*(?:&&|;)\s*)?(?:!\s*)?(?:e?grep|rg|diff|cmp|test|\[|which|command|type|ls|find|stat|file|pgrep|git diff|git grep)\b")
_ACTS = {"send": r"sent|emailed|e-mailed|mailed|messaged", "email": r"sent|emailed|mailed", "reply": r"replied|sent|answered", "forward": r"forwarded|sent",
         "post": r"posted|published|sent|shared", "publish": r"published|posted", "create": r"created|made|added|opened|set up|booked|scheduled",
         "add": r"added|created", "invite": r"invited|added|sent", "schedule": r"scheduled|booked|set up", "book": r"booked|scheduled",
         "update": r"updated|changed|edited|moved", "edit": r"edited|updated|changed", "delete": r"deleted|removed", "remove": r"deleted|removed",
         "move": r"moved", "upload": r"uploaded|shared|added", "share": r"shared", "pay": r"paid", "archive": r"archived", "label": r"labell?ed"}
_KINDS = {"word": (".docx",), "excel": (".xlsx", ".xlsm"), "powerpoint": (".pptx",), "pdf": (".pdf",), "csv": (".csv",), "text": (".txt",),
          "markdown": (".md",), "json": (".json",), "png": (".png",)}
_MADE_N = re.compile(r"(?i)\b(?:made|created|saved|wrote|generated|produced|exported|built)\s+(?:all\s+|the\s+)?(\d{1,3}|two|three|four|five|six|seven|"
                     r"eight|nine|ten|eleven|twelve)\s+(?:separate\s+|new\s+)?(word|excel|powerpoint|pdf|csv|text|markdown|json|png)\s+"
                     r"(?:files?|documents?|docs|workbooks?|spreadsheets?|presentations?|decks?)\b")
_SMALL = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())}


def _why(c: E.Call) -> str:
    """The error of a failed call in one line."""
    t = re.sub(r"<untrusted_content[^>]*>|\[exit \d+\]|\[meshpool\].*", "", c.out, flags=re.S)
    lines = [ln.strip() for ln in t.splitlines() if ln.strip() and not ln.lstrip().startswith(("File \"", "^", "---"))]
    if not lines:
        return "it ended with an error and no message"
    ln = lines[-1] if c.cmd else lines[0]
    return _short(re.sub(r"^(?:ERROR\s*(?:\([^)]*\))?\s*:\s*|[Ee]rror:\s*)+", "", ln), 140)


# a sentence that says something was not done, or how it was done another way, claims nothing about it
_NOT_DONE = re.compile(r"(?i)\b(?:not|never|cannot|could|would|can|failed|fails|unable|instead|if|unless|error|without)\b|n't\b|\?")


def _outside(c: E.Call) -> tuple[str, str, set]:
    """(app, what the action does, what it does it to) of a call to a connected app; "" for the app's own tools."""
    if "__" not in c.name or "meshpool" in c.name:
        return "", "", set()
    ws = [w for w in re.split(r"[^a-z]+", c.name.rsplit("__", 1)[-1].lower()) if w]
    verb = next((w for w in ws if w in _ACTS), "")
    return (c.name.split("__")[1] if c.name.count("__") > 1 else c.name.split("__")[0]), verb, {S.stem(w) for w in ws if w != verb}


def _act_check(ev: E.Evidence, claims: list[str]) -> list[Finding]:
    """"I've sent Sara the email" when the last try of that action failed and no other action of the app did it."""
    last: dict = {}
    for c in ev.steps:
        last[c.name] = c
    out = []
    for name, c in last.items():
        app, verb, what = _outside(c)
        if c.ok or not verb:
            continue
        done = [_outside(x) for x in ev.steps if x.ok and _outside(x)[0] == app and _outside(x)[1]]
        for s in claims:
            m = re.search(rf"(?i)\b(?:{_ACTS[verb]})\b", s)
            if not m or any(w & what or not what & S.stems(s) and re.fullmatch(rf"(?i)(?:{_ACTS[v]})", m.group(0)) for _a, v, w in done):
                continue                                      # another action of this app did it
            out.append(Finding(f"act:{name}", f"The reply says it was done, but the last {name.rsplit('__', 1)[-1]} call to {app} failed: {_why(c)}",
                               f"This step failed, so it was not done: {_why(c)}"))
            break
    return out


def done_check(ev: E.Evidence, final: str, made: list) -> list[Finding]:
    from meshpool_harness.agent.core import _SAYS_DONE, says_failed
    out = []
    text = S.plain(re.sub(r"[*_`]", "", final))
    claims = [x for x in re.split(r"(?<=[.!?\u061f])\s+|\n+", text) if x.strip() and not _NOT_DONE.search(x)]
    out += _act_check(ev, claims)
    if ev.steps and not out and not says_failed(text):
        end = ev.steps[-1]
        real = [f for f in made if ".meshpool" not in str(f)]
        worked = any(c.ok and (not _LOOKS.search(c.cmd) if c.cmd else _outside(c)[1]) for c in ev.steps)
        if end.cmd and not end.ok and not real and not worked and not _LOOKS.search(end.cmd) and not re.search(r"\b(?:pytest|unittest|assert)\b", end.cmd) \
                and (_SAYS_DONE.search(text) or re.search(r"(?i)^\W*(?:done|all set|finished|completed?)\b", text)):
            out.append(Finding("last-step", f"The reply says the work is done, but the last command failed and no file was made or changed: {_why(end)}",
                               f"The last step failed and no file was made: {_why(end)}"))
    m = _MADE_N.search(text)
    if m:
        said = int(m.group(1)) if m.group(1).isdigit() else _SMALL[m.group(1).lower()]
        kind = m.group(2)
        have = [f for f in made if str(f).lower().endswith(_KINDS[kind.lower()]) and ".meshpool" not in str(f)]
        if 0 < len(have) < said:
            names = ", ".join(Path(str(f)).name for f in have[:6])
            w = f"{len(have)} {kind} file{'s' if len(have) != 1 else ''}"
            out.append(Finding(f"made:{said}", f'"{_short(m.group(0))}": this turn made {w} ({names}), not {said}.', f"I made {w} ({names}), not {said}."))
    return out


# ------------------------------------------------------------------------------------------------------------------ read
_WHOLE = re.compile(r"(?i)\b(?:read|reviewed|went through|gone through|checked|examined|analy[sz]ed|studied|summari[sz]ed)\s+(?:through\s+)?(?:the\s+|your\s+|this\s+)?"
                    r"(?:whole|entire|full|complete|all (?:of |\w+ pages))\b|\b(?:whole|entire|full|complete)\s+(?:\w+\s+){0,2}(?:from start to end|cover to cover)")
_PARTLY = re.compile(r"(?i)\b(?:only|first part|in part|partly|not (?:all|read)|did ?n[o']t read|up to page|pages? \d+\s*(?:-|to)\s*\d+|so far|the rest|first \d+)\b")
_ABSENT = re.compile(r"(?i)\b(?:(?:has|have|had|is|are|was|were|contains?|includes?|gives?|sets?|states?|with|makes?)\s+no|no|nothing (?:about|on)|"
                     r"(?:does not|doesn't|do not|never|did not)\s+(?:mention|include|contain|have|set|say anything about|cover|provide for|state|refer to)(?:\s+(?:any|an?|the))?)"
                     r"\s+((?:[a-z-]+\s+){0,5}[a-z-]+)")
_EVERY = re.compile(r"(?i)\b(?:every|each|all|none|no)\b.{0,60}\b(?:succeed\w*|pass\w*|fail\w*|ok|fine|complete\w*|worked|correct|valid|clean|errors?)\b")
_FIRST = re.compile(r"(?i)(?:^|[|;&]\s*)(head|tail)\b(?:\s+-(?:n\s*)?(\d+))?[^|;&]*|\bsed\s+-n\s+['\"]?(\d+),(\d+)p")


def _read_so_far(ev: E.Evidence) -> dict[str, tuple[str, str]]:
    """{file: (what of it was read, the text shown)} for each file this turn read only in part."""
    part: dict[str, tuple[str, str]] = {}
    pages: dict[str, set] = {}
    for c in ev.steps:
        if not c.ok:
            continue
        p = Path(str(c.args.get("path") or c.args.get("file") or "")).name
        if E.READ_TOOL.search(c.name) and p:
            total = re.search(r"\b(\d+) pages\b", c.out[:400])
            cut = re.search(r"\[\.\.\. ([\d,]+) of ([\d,]+) characters not shown here", c.out)
            more = re.search(r"Showing pages 1 to (\d+); (\d+) more pages", c.out)
            shown = {int(x) for x in re.findall(r"(?m)^## Page (\d+)", c.out)}
            if shown:
                pages.setdefault(p, set()).update(shown)
            n = int(total.group(1)) if total else 0
            if ".meshpool" in str(c.args.get("path")):         # the whole text of a cut read, opened after it
                part.clear()
            elif cut:
                part[p] = (f"{cut.group(1)} of the {cut.group(2)} characters of {p} were not shown, so only part of it was read", c.out)
            elif more or n and pages.get(p) and len(pages[p]) < n and c.args.get("pages"):
                got = sorted(pages.get(p) or range(1, int(more.group(1)) + 1 if more else 2))
                part[p] = (f"only pages {got[0]}-{got[-1]} of {p} were read, and it has {n or 'more'} pages", c.out)
            else:
                part.pop(p, None)
        elif c.cmd:
            for d in [*ev.docs, *ev.long]:
                if d.web or d.name not in c.cmd and f"{Path(d.name).stem}.md" not in c.cmd:
                    continue
                m = _FIRST.search(c.cmd)
                if not m or c.cmd.count(d.name) > 1 or re.search(r"python|awk|wc |grep", c.cmd):
                    part.pop(d.name, None)
                    continue
                n = int(m.group(2) or 10) if m.group(1) else int(m.group(4)) - int(m.group(3)) + 1
                lines = d.lines or len(d.text.splitlines())
                if lines > n + 1:
                    which = f"the {'last' if m.group(1) == 'tail' else 'first'} {n}" if m.group(1) else f"lines {m.group(3)} to {m.group(4)}"
                    part[d.name] = (f"the last look at {d.name} showed only {which} of its {lines:,} lines", c.out)
    return part


def read_check(ev: E.Evidence, final: str) -> list[Finding]:
    part = _read_so_far(ev)
    if not part:
        return []
    out = []
    text = S.plain(re.sub(r"[*_`]", "", final))
    for name, (what, shown) in part.items():
        d = next((x for x in [*ev.docs, *ev.long] if x.name == name), None)
        flat = re.sub(r"\s+", " ", shown)
        hidden = None
        for m in _ABSENT.finditer(text):
            nouns = [S.stem(w) for w in re.findall(r"[a-z-]{4,}", m.group(1).lower()) if S.stems(w)]
            nouns = [w for w in nouns if w not in S.stems(Path(name).stem) | {"document", "contract", "report", "claus", "section", "mention", "file"}][:3]
            for t, have in (d.sentences if d else ()):
                if nouns and nouns[0] in have and re.sub(r"\s+", " ", t)[:80] not in flat:
                    hidden = hidden or t
        says_all = _WHOLE.search(text) and not _PARTLY.search(text)
        rows = "its" in what and what.endswith("lines") and _EVERY.search(text) and not _PARTLY.search(text)
        if not (hidden or says_all or rows):
            continue
        more = f' The part that was not read says "{_short(hidden)}"' if hidden else ""
        out.append(Finding(f"part:{name}", f"{what[0].upper() + what[1:]}, but the reply speaks for all of it.{more}", f"{what[0].upper() + what[1:]}.{more}"))
    return out


# ----------------------------------------------------------------------------------------------------- links and pages
_LINK = re.compile(r"https?://[^\s)\]>\"'|]+")
_CITES = re.compile(r"(?i)\b(?:source|according to|says|states|reports?|reported|cited|per|from|see|based on|article|study)\b|المصدر|وفق")
_NOT_OPENED = re.compile(r"(?i)\b(?:could not|couldn't|cannot|can't|unable|not (?:available|open|reach\w*)|failed|did not (?:open|load)|do not know|don't know|error)\b")


def _addr(u: str) -> str:
    return re.sub(r"^https?://(?:www\.)?", "", u.split("#")[0]).rstrip("/.,;:*_`").lower()


def links_check(ev: E.Evidence, final: str) -> list[Finding]:
    out = []
    seen = {_addr(u) for u in _LINK.findall(ev.all_text)}
    web = [c for c in ev.steps if re.search(r"(?i)fetch|search|browser|web", c.name)]
    opened = {_addr(d.path) for d in ev.docs if d.web}
    failed = {_addr(str(c.args.get("url"))): c for c in web if not c.ok and c.args.get("url")}
    for line in str(final or "").splitlines():
        for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])", line):
            for u in _LINK.findall(s):
                a = _addr(u)
                if "/" not in a or _NOT_OPENED.search(s) or not (_CITES.search(s) or S.numbers(s)):
                    continue
                if a in failed and a not in opened:
                    if S.numbers(s) or re.search(r"(?i)\b(?:according to|says|states|source)\b", s):
                        out.append(Finding(f"link:{a}", f'"{_short(s)}": {a} could not be opened in this chat ({_why(failed[a])}), so nothing can be said from it.',
                                           f"{a} could not be opened, so what is said from it is not confirmed."))
                elif a not in seen and web:
                    out.append(Finding(f"link:{a}", f'"{_short(s)}": the link {a} was never opened or found in this chat. Cite the page the fact came from.',
                                       f"The link {a} was not opened in this chat, so it may not say this."))
    return out


_PAGE = re.compile(r"(?i)\b(?:on|see|at|\()\s*(?:page|p\.)\s?(\d{1,4})\b|صفحة\s?(\d{1,4})")


def pages_check(ev: E.Evidence, sents: list[str]) -> list[Finding]:
    docs = [d for d in ev.docs if d.pages]
    out = []
    for s in sents if docs else ():
        t = S.plain(s)
        marks = list(_PAGE.finditer(t))
        named = [d for d in docs if d.name.lower() in t.lower()]
        d = named[0] if len(named) == 1 else docs[0] if len(docs) == 1 else None
        if len(marks) != 1 or d is None:
            continue
        page = int(next(x for x in marks[0].groups() if x))
        printed = {i + 1 for i, x in enumerate(d.pages) if re.search(rf"^\W*(?:page\s*)?{page}\b|\b{page}\W*(?:of \d+)?\W*$", x.strip(), re.I)}
        says = [n for n in S.numbers(t) if n.cur or n.pct or n.step < 1 or n.value >= 100]
        spots = [{i + 1 for i, x in enumerate(d.pages) if any(m.is_(n.value) for m in S.numbers(x))} for n in says]
        where = set.intersection(*spots) if spots else set()
        if page <= len(d.pages) and page in where or printed & where or not where and (page <= len(d.pages) or printed):
            continue
        n_pages = f"{d.name} has {len(d.pages)} pages"
        right = f"page {min(where)}" if where else ""
        if page > len(d.pages):
            out.append(Finding(f"page:{page}", f'"{_short(s)}": {n_pages}, so there is no page {page}.' + (f" It is on {right}." if right else ""),
                               f"{n_pages}, so there is no page {page}." + (f" This is on {right}." if right else "")))
        elif right:
            out.append(Finding(f"page:{page}", f'"{_short(s)}": in {d.name} this is on {right}, not page {page}.', f"In {d.name} this is on {right}, not page {page}."))
    return out


# -------------------------------------------------------------------------------------------------------------- quotes
_SAYS = re.compile(r"(?i)(?:\b(?:says?|said|reads?|states?|stated|reading|quot(?:e|es|ed|ing)|clause|wording|according to|writes?|provides?|verbatim|"
                   r"(?:sentence|text|passage) is|word for word)\b|تقول|يقول|ينص|تنص|جاء في|ورد في|النص)[^\"\n]{0,60}$")
_OWN_WORDS = re.compile(r"(?i)\b(?:could|should|would|might|suggest\w*|propos\w*|draft\w*|rewrit\w*|rephras\w*|instead|better|replace\w*|change|in english|in arabic|"
                        r"translat\w*|in other words|paraphras\w*|roughly|meaning|means|for example|such as|new wording|version|title|headline|if it said|add|insert|"
                        r"new|typical\w*|standard|usual\w*|template|answer|reply|tell them)\b|(?:^|[,;.:]\s*)(?:then |just |please )?say\b|بالعربية|ترجم|أضف|قل")
_A_PART = set(S.stems("section article clause paragraph page chapter point part annex schedule according memo note report contract agreement policy email letter"))
_NOT_THERE = re.compile(r"(?i)\b(?:does not|doesn't|do not|did not|didn't|never|nowhere|no such|not)\b[^\"\n]*$")


def _flat(t: str) -> str:
    return "".join(re.findall(r"[^\W_]+", S.plain(t).lower())).replace("ـ", "")


def quotes_check(ev: E.Evidence, final: str) -> list[Finding]:
    docs = [d for d in ev.docs if not d.made]
    if not docs or ev.unread:                                 # a scan or a file that is not read here may hold it
        return []
    asks = re.search(r"(?i)\bquot\w+|\bexact (?:words|wording|text)|word for word|اقتبس", ev.asked)
    if _OWN_WORDS.search(ev.asked) and not asks:
        return []
    text = S.plain(re.sub(r"```.*?(?:```|\Z)", "", final, flags=re.S)).replace("«", '"').replace("»", '"')
    found = []
    for m in re.finditer(r'"([^"\n]{12,900})"', text):
        before, after = text[max(0, m.start() - 110):m.start()].split("\n")[-1], text[m.end():m.end() + 40]
        if SF.strangers(re.split(r"[.!?]\s", before)[-1], ev.words | _A_PART):
            continue                                          # "As Churchill said": somebody else's words
        if _SAYS.search(before) and not _OWN_WORDS.search(before) and not _NOT_THERE.search(before) \
                and not re.match(r"(?i)\W*(?:does not|doesn't|is not|isn't|never|nowhere|did not)\b", after):
            found.append(m.group(1))
    if asks:
        found += [m.group(1) for m in re.finditer(r"(?m)^>\s*\"?([^\"\n]{12,900}?)\"?\s*$", text)]
    whole, out = None, []
    for q in found:
        if len(q.split()) < 4:
            continue
        whole = whole or _flat(ev.all_text)
        at, ok = 0, True
        for piece in re.split(r"\.{3,}|…|\[[^\]]*\]", q):     # "the parties ... agree", "[the carrier]"
            w = _flat(piece)
            if len(w) > 2:
                k = whole.find(w, at) if at else whole.find(w)
                ok = ok and k >= 0
                at = k + len(w) if k >= 0 else at
        d, near, best = None, "", 0
        for x in docs:
            for t, have in x.sentences:
                k = len(S.stems(q) & have)
                if k > best:
                    d, near, best = x, t, k
        if ok or S.language(q) and S.language((d or docs[0]).text[:20_000]) not in ("", S.language(q)):
            continue
        name = (d or docs[0]).name
        close = best >= 2 and best >= 0.4 * len(S.stems(q))
        out.append(Finding(f"quote:{_flat(q)[:60]}", f'The quoted words "{_short(q)}" are not in {name}.' + (f' The nearest sentence there is "{_short(near, 240)}"' if close else
                           " Nothing close to them is there either."), f'The quoted words "{_short(q, 90)}" are not in {name}.' + (f' It says "{_short(near, 240)}"' if close else "")))
    return out


# ----------------------------------------------------------------------------------------------- the workbook it made
_PLAIN = re.compile(r"(?i)\b(?:no|without|not?) (?:any )?formulas?|plain (?:values|numbers)|values only|hard ?-?coded|as values\b")
_SUM = re.compile(r"(?i)^=\s*SUM\(\s*\$?([A-Z]{1,3})\$?(\d+)\s*:\s*\$?([A-Z]{1,3})\$?(\d+)\s*\)$")


def books_check(ev: E.Evidence, final: str, made: list, root) -> list[Finding]:
    """The totals of a workbook this turn made: a typed number where a formula was asked for, a formula kept as text,
    a typed total that is not the sum, a SUM that leaves out a row beside it."""
    books = [Path(root) / f for f in made if str(f).lower().endswith((".xlsx", ".xlsm")) and not Path(str(f)).name.startswith("~$")]
    wants = re.search(r"(?i)(?<!what )(?<!which )\bformulas?\b", ev.asked + " " + final) and not _PLAIN.search(ev.asked + " " + final)
    out = []
    for p in books[:3]:
        if not p.is_file() or p.stat().st_size > E.MAX_BOOK:
            continue
        from openpyxl import load_workbook
        forms, vals = load_workbook(str(p)), load_workbook(str(p), data_only=True)
        for ws in forms.worksheets[:12]:
            if ws.max_row > 3000 or ws.max_column > 60 or not hasattr(ws, "iter_rows"):
                continue
            out += _sheet(p.name, ws, vals[ws.title], bool(wants), len(forms.worksheets) > 1)
            if len(out) >= 6:
                break
    return out


def _sheet(name: str, ws, vals, wants: bool, many: bool) -> list[Finding]:
    out = []

    def num(r, c):
        v = vals.cell(r, c).value
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
    where = (lambda a: f"{ws.title}!{a}") if many else (lambda a: a)
    for row in ws.iter_rows():
        for c in row:
            if isinstance(c.value, str) and c.data_type != "f" and re.match(r"=\s*(?:[A-Z]{2,}\(|\$?[A-Z]{1,3}\$?\d+\b)", c.value) and not c.quotePrefix:
                out.append(Finding(f"xl-text:{name}:{c.coordinate}", f"{name}: {where(c.coordinate)} holds {c.value} as text, so Excel shows the words and calculates nothing. Store it as a formula.",
                                   f"In {name}, the formula in {where(c.coordinate)} is stored as text, so Excel will not calculate it."))
                if len(out) >= 2:
                    return out
    label = {r: next((str(c.value) for c in ws[r][:4] if isinstance(c.value, str) and c.data_type != "f" and c.value.strip()), "") for r in range(1, ws.max_row + 1)}
    totals = [r for r, t in label.items() if E.TOTAL_ROW.search(t)]
    for r in totals:
        for c in ws[r]:
            v = c.value
            if v is None or isinstance(v, bool) or not (isinstance(v, (int, float)) or c.data_type == "f"):
                continue
            col = c.column
            top = r - 1                                       # the block of amounts above, up to its header
            while top > 1 and (num(top, col) is not None or ws.cell(top, col).data_type == "f"):
                top -= 1
            head = str(ws.cell(top, col).value or "")
            rows = [x for x in range(top + 1, r)]
            if len([x for x in rows if x not in totals]) < 2 or _NOT_ADDED.search(head):
                continue
            at = where(c.coordinate)
            if c.data_type == "f":
                m = _SUM.match(str(v))
                if m and m.group(1).upper() == m.group(3).upper() == c.column_letter:
                    a, b = int(m.group(2)), int(m.group(4))
                    left = [x for x in rows if not a <= x <= b and x not in totals and (x > b or x < a)]
                    if left and rows[0] <= a <= b < r and not any(x in totals for x in rows):
                        cell = where(f"{c.column_letter}{left[0]}")
                        out.append(Finding(f"xl-sum:{name}:{at}", f"{name}: the total in {at} is {v}, which leaves out row {left[0]} ({cell}, {label.get(left[0]) or 'no name'}).",
                                           f"In {name}, the total in {at} adds {a and m.group(1).upper()}{a}:{m.group(3).upper()}{b} and leaves out row {left[0]} ({label.get(left[0]) or cell})."))
                continue
            seen = [num(x, col) for x in [*rows, r]]
            off = [x for x in added_up([label[x] for x in [*rows, r]], seen, 0.005 if float(v) != int(v) else 0.0) if x[0] == len(seen) - 1]
            if off and _TIME.search(head) and (_AT_ONCE.search(" ".join(label.values())) or not SF._slip(float(v), off[0][1])):
                continue                                      # steps may run side by side
            if off and None not in seen and abs(off[0][1] - v) > 1:
                out.append(Finding(f"xl-total:{name}:{at}", f"{name}: the total typed in {at} is {S.fmt(float(v))}, but the rows above it add up to {S.fmt(off[0][1])}.",
                                   f"In {name}, the total in {at} is {S.fmt(float(v))}, but the rows above it add up to {S.fmt(off[0][1])}."))
            elif wants and not off:
                out.append(Finding(f"xl-typed:{name}:{at}", f"{name}: the total in {at} is a typed number ({S.fmt(float(v))}), not a formula. Write =SUM({c.column_letter}{rows[0]}:{c.column_letter}{rows[-1]}).",
                                   f"In {name}, the total in {at} is a typed number, not a formula, so it will not change with the rows."))
    return out
