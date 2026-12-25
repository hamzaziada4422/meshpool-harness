"""The files of one piece of work read against each other: a memo, a presentation and the model behind them.

Each file was checked alone, so one slide title approved what the memo declined, one exit had three values in three files, a covenant the
model lists as an assumption was the headline of a slide, and the model's worst case was in none of them (25 December 2026). Two things
have to hold at once: every file, and every page of a short deck, can be read alone; and what they say agrees.

    check(paths, words) -> {path: [{"rule": "together:...", "message", "n"}]}       code only, on every turn that made two such files; sheet: the job sheet
    read(ask, paths, words) -> the same shape, from one model call; a finding stands only when the words it quotes are in the files"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

KINDS = (".docx", ".pptx", ".xlsx", ".xlsm")


@dataclass
class Read:
    path: Path
    kind: str                                              # document, deck, model
    lines: list = field(default_factory=list)              # (where, text, is it a title)
    tables: list = field(default_factory=list)             # (where, rows of cells as they are written)
    rows: list = field(default_factory=list)               # model: (sheet, label, {header: value}, words of the row)

    def text(self) -> str:
        return "\n".join(t for _, t, _ in self.lines) + "\n" + "\n".join(" | ".join(map(str, r)) for _, t in self.tables for r in t)


def _shapes(shapes):
    for sh in shapes:
        if getattr(sh, "shape_type", None) == 6:
            yield from _shapes(sh.shapes)
        else:
            yield sh


def load(path) -> Read | None:
    p = Path(path)
    ext = p.suffix.lower()
    try:
        if ext == ".docx":
            from docx import Document

            from engines.review.doc_md import _blocks
            heads = {x.text.strip() for x in Document(str(p)).paragraphs if re.match(r"(?i)(?:heading|title)", x.style.name or "")}
            r = Read(p, "document")
            for b in _blocks(str(p)):
                if b[0] == "p" and str(b[2]).strip():
                    r.lines.append(("", str(b[2]).strip(), str(b[2]).strip() in heads))
                elif b[0] == "t":
                    r.tables.append(("", [[str(c) for c in row] for row in b[1]]))
            return r
        if ext == ".pptx":
            from pptx import Presentation
            r = Read(p, "deck")
            for i, s in enumerate(Presentation(str(p)).slides, 1):
                boxes = [x for x in _shapes(s.shapes) if x.has_text_frame and x.text_frame.text.strip()]
                own = s.shapes.title
                tall = [x for x in boxes if x.top is not None and len(x.text_frame.text.split()) >= 4]
                top = own if own is not None and own.text_frame.text.strip() else min(tall, key=lambda x: x.top, default=None)
                for x in boxes:
                    for q in x.text_frame.paragraphs:
                        if t := "".join(run.text for run in q.runs).strip():
                            r.lines.append((f"slide {i}", t, top is not None and x.shape_id == top.shape_id))
                for x in _shapes(s.shapes):
                    if getattr(x, "has_table", False) and x.has_table:
                        r.tables.append((f"slide {i}", [[c.text for c in row.cells] for row in x.table.rows]))
            return r
        if ext in (".xlsx", ".xlsm"):
            from openpyxl import load_workbook
            r = Read(p, "model")
            wb = load_workbook(str(p), data_only=True, read_only=True)
            try:
                for ws in wb.worksheets:
                    head: dict = {}
                    for row in ws.iter_rows(max_row=600, max_col=30, values_only=True):
                        cells = [(j, v) for j, v in enumerate(row) if v not in (None, "")]
                        texts = [(j, str(v)) for j, v in cells if isinstance(v, str) or isinstance(v, int) and 1990 < v < 2100]
                        if len(texts) == len(cells) and len(cells) >= 2:
                            head = {j: t.strip() for j, t in texts}
                        elif cells and isinstance(cells[0][1], str) and any(isinstance(v, (int, float)) for _, v in cells):
                            r.rows.append((ws.title, cells[0][1].strip(), {head.get(j, f"col{j}"): v for j, v in cells[1:] if isinstance(v, (int, float))
                                                                           and not isinstance(v, bool)}, [t for _, t in texts[1:]]))
                        for _, v in cells:
                            if isinstance(v, str):
                                r.lines.append((ws.title, v.strip(), False))
            finally:
                wb.close()
            return r
    except Exception:  # noqa: BLE001 - a file that does not open is told by its own check
        return None
    return None


def _fail(rule: str, message: str) -> dict:
    return {"rule": "together:" + rule, "message": message, "n": 1}


def _q(t: str, n: int = 150) -> str:
    t = " ".join(str(t).split())
    return "\u201c" + (t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + " \u2026") + "\u201d"


# ---- the decisions ------------------------------------------------------------------------------------------------------
_YES = r"buy|invest(?: in)?|participate|approve|accept|fund|lend|go ahead|proceed|back"
_NO = r"pass|decline|reject|do not (?:buy|invest|participate|approve|lend|fund|proceed)|don['\u2019]t (?:buy|invest|participate|approve|lend|fund)|stay out|walk away|not (?:buy|invest|participate|approve|lend|fund)"
_WAIT = r"hold|wait|defer|postpone"
_SAID = re.compile(rf"(?i)(?<![\w-])(?:(?P<no>{_NO})|(?P<wait>{_WAIT})|(?P<yes>{_YES}))(?![\w-])")
_SAME = (("equity", "stake", "shares", "share", "stock", "round"), ("loan", "debt", "lending", "facility", "credit", "tranche", "participation", "bond", "note"),
         ("lease", "site", "property", "building"), ("acquisition", "deal", "target", "takeover"))
_ONLY_IF = re.compile(r"(?i)\b(?:if|unless|until|only|once|when|whether|would|could|should we|versus|vs|or)\b[^.;:]{0,50}$")


def decisions(words: str, root=None) -> list[tuple[str, set[str]]]:
    """[(the line, the words of the thing decided on)] of every choice the request or its brief asks for ("Buy / Hold / Pass on the equity")."""
    from engines.review import asks as K
    out = []
    texts = [t for _, t in K.briefs(words, root)] + K._messages(words)
    for line in "\n".join(texts).splitlines():
        m = re.search(r"(?i)\b(?:buy|hold|pass|participate|approve|decline|accept|reject|invest|go|sell|lend)\s*(?:/|\bor\b)\s*[^/\n]{2,24}(?:/[^/\n]{2,24})?\bon\s+(?:the|our|this|an?)\s+([^().,;\n]{3,70})", line)
        if not m:
            continue
        about = set(re.findall(r"[a-z]{4,}", m.group(1).lower()))
        for same in _SAME:
            if about & set(same):
                about = set(same)
                break
        if about not in [a for _, a in out]:
            out.append((" ".join(line.split())[:160], about))
    return out


def verdict(line: str, about: set[str]) -> str:
    """"yes", "no" or "wait" when the line says to do so for this thing, "" when it does not say, or says it under a condition."""
    found = []
    for clause in re.split(r"[;.]\s|\s(?:and|but|while)\s", line):
        low = clause.lower()
        if not any(re.search(rf"\b{re.escape(a)}\b", low) for a in about):
            continue
        for m in _SAID.finditer(clause):
            kind = m.lastgroup
            before, after = clause[:m.start()], clause[m.end():]
            # an order ("Participate in the loan", "Equity: hold"), a recommendation or a decision, not a story about one
            order = re.fullmatch(r"(?i)\W*(?:[\w' \u2019-]{0,40}[:\u2013\u2014-]\W*|(?:we|i)?\s*(?:recommend(?:ation)?(?: is)?(?: to)?|should|propose(?: to)?|advise)\s*(?:that we\s*)?)?", before)
            if not order or _ONLY_IF.search(before) or re.match(r"(?i)\s*(?:/|or\b|through|back|rate|period|on (?:the )?cost)", after):
                continue
            if kind == "yes" and re.match(r"(?i)\s*(?:rate|er|ing)", after):
                continue
            found.append(kind)
    return found[0] if len(set(found)) == 1 else ""


def _decided(files: list[Read], words: str, root) -> dict:
    out: dict = {}
    for line, about in decisions(words, root):
        said = []                                          # (file, where, text, verdict, title)
        for f in files:
            for where, t, title in f.lines:
                if v := verdict(t, about):
                    said.append((f, where, t, v, title))
        if not said:
            continue
        # the decision is what the written document says first; without one, what most lines say
        doc = [s for s in said if s[0].kind == "document"]
        lead = (doc or said)[0]
        votes = [s[3] for s in said]
        main = lead[3] if doc else max(dict.fromkeys(votes), key=votes.count)
        src = next(s for s in said if s[3] == main)
        for f, where, t, v, _ in said:
            if v != main and {v, main} != {"no", "wait"}:
                out.setdefault(f.path, []).append(_fail("decision", f"{where + ': ' if where else ''}{_q(t)} goes against the decision in {src[0].path.name}: {_q(src[2])}. Every file gives the same decision."))
        told = {s[0].path for s in said}
        for f in files:
            if f.kind != "model" and f.path not in told and not _side(f.path):
                near = [t for _, t, _ in f.lines if any(re.search(rf"\b{a}\b", t.lower()) for a in about) and re.search(rf"(?i)\b(?:{_YES}|{_NO}|{_WAIT})\b", t)]
                if not near:
                    out.setdefault(f.path, []).append(_fail("missing", f"The request asks for this decision: {_q(line)}. {f.path.name} never gives it. Say it on the first page, with the reason."))
    return out


def _side(p: Path) -> bool:
    from engines.review.asks import beside
    return beside(re.sub(r"[_-]+", " ", p.stem))


# ---- read alone ---------------------------------------------------------------------------------------------------------
_ELSEWHERE = re.compile(r"(?i)\b(?:see|refer to|as (?:shown|set out|described|noted|discussed|explained) (?:in|on)|details? (?:are )?in|explained in)\s+(?:the |our |its )?"
                        r"(?:attached |separate |accompanying |other |previous |next |earlier |following )?(?:investment )?(?:memo(?:randum)?|deck|presentation|slides?|report|paper|model|workbook|spreadsheet)\b")
_PAGE_BEFORE = re.compile(r"(?i)\b(?:previous|next|earlier|preceding|following|other) (?:slide|page)\b|\b(?:see|on|from) (?:slide|page) \d+\b|\bas (?:we )?(?:saw|said|shown) (?:above|before|earlier)\b|\boverleaf\b")
_SOURCE = re.compile(r"(?i)^\W*(?:sources?|notes?|basis)\b")


def _alone(files: list[Read]) -> dict:
    out: dict = {}
    for f in files:
        if f.kind == "model":
            continue
        n = len({w for w, _, _ in f.lines})
        for where, t, _ in f.lines:
            if _SOURCE.match(t):
                continue
            m = len(files) > 1 and _ELSEWHERE.search(t) or f.kind == "deck" and n <= 3 and _PAGE_BEFORE.search(t)
            if m:
                out.setdefault(f.path, []).append(_fail("alone", f"{where + ': ' if where else ''}{_q(t)} sends the reader somewhere else. Say here what they need: each file"
                                                        + (" and each page" if f.kind == "deck" else "") + " is read on its own."))
                break
    return out


# ---- the figures --------------------------------------------------------------------------------------------------------
def _figures(files: list[Read], words: str, root, sheet) -> dict:
    """A figure of a document or a deck that is in no model, request or source, one told beside another case or year, an assumption told as a fact:
    the figure book reads the models and says so (engines/sheets/book.py)."""
    from engines.sheets import book as B
    figs = [f for m in files if m.kind == "model" for f in B.build(m.path)]
    out: dict = {}
    for f in files if 0 < len(figs) < B.MOST else ():
        if f.kind != "model" and (got := B.check([f.path], figs, sheet, words, root)):
            out[f.path] = [{**x, **_fail(x["rule"], x["message"])} for x in got[:12]]
    return out


_WORST = re.compile(r"(?i)\b(?:worst|severe|extreme|stress(?:ed)?|bear|downside|adverse|contract (?:is )?lost|default|loss given)\b")


def _worst(files: list[Read], words: str, root) -> dict:
    """The model has a bad case and the file that recommends does not show one."""
    labels = [(m, label) for m in files if m.kind == "model" for _, label, vals, _ in m.rows if _WORST.search(label) and vals]
    labels += [(m, h) for m in files if m.kind == "model" for _, _, vals, _ in m.rows for h in vals if _WORST.search(h)]
    if not labels or not decisions(words, root):
        return {}
    out = {}
    for f in files:
        if f.kind != "model" and not _side(f.path) and not re.search(r"(?i)\b(?:worst|severe|extreme|stress(?:ed)?|bear|downside|adverse|los[est]\w*|default)\b", f.text()):
            out[f.path] = [_fail("worst", f"{labels[0][0].path.name} has a bad case ({_q(labels[0][1], 60)}) and {f.path.name} does not show one. Beside the recommendation, say what is lost in the worst case.")]
    return out


def check(paths, words: str = "", root=None, sheet=None) -> dict:
    files = [r for r in (load(p) for p in paths) if r]
    out: dict = {}
    parts = [_alone(files), _figures(files, words, root, sheet)]
    if words:
        parts += [_decided(files, words, root), _worst(files, words, root)]
    for part in parts:
        for p, fails in part.items():
            out.setdefault(p, []).extend(fails)
    return out


# ---- one reading of the whole ---------------------------------------------------------------------------------------------
SYSTEM = """You read the files of one piece of work together, before the person who asked for it gets them: a written document, slides, a model.
Report only real faults of these kinds:
- decision: a sentence or a title goes against the decision given elsewhere, or a decision that was asked for is given nowhere.
- figure: the same quantity has two values in two places, or a figure is told with another case, year, unit or assumption than the model has beside it, or a comparison in words ("four times") does not follow from its figures.
- assumed: something the model lists as an assumption is told as a fact, or as a term somebody agreed.
- worst: the recommendation leaves out the worst case the model has, or shows a milder one as if it were the worst.
- unanswered: a task of the brief that no file answers.
- alone: a file or a slide that cannot be understood without another one, or an abbreviation nobody explains in that file.
Rounding is no fault. Style is no fault. What you would have done differently is no fault.
Return JSON: {"problems": [{"kind": str, "file": the file to change, "quote": the exact words in that file, copied letter for letter, "against": the exact words or the row in the other file
or the brief that shows it, copied letter for letter, "against_file": its name, "fix": one sentence: what it has to say, with the right figure}]}. At most 8, the most harmful first. None: {"problems": []}."""


def _digest(f: Read, most: int) -> str:
    if f.kind == "model":
        lines = [f"[{s}] {label}: " + "; ".join(f"{h if not h.startswith('col') else ''} {v:.6g}".strip() for h, v in vals.items()) + (f" ({'; '.join(w)[:120]})" if w else "")
                 for s, label, vals, w in f.rows]
    else:
        lines = [(f"[{w}] " if w else "") + ("TITLE: " if t_ else "") + t for w, t, t_ in f.lines] + [(f"[{w}] " if w else "") + "TABLE: " + " | ".join(r) for w, rows in f.tables for r in rows]
    out, n = [], 0
    for x in lines:
        n += len(x) + 1
        if n > most:
            out.append("(the rest is left out)")
            break
        out.append(x)
    return "\n".join(out)


def _plain(t: str) -> str:
    return re.sub(r"\W+", " ", str(t).lower()).strip()


def read(ask, paths, words: str = "", root=None) -> dict:
    """ask(system, user) -> the model's answer as text. A finding is kept when its quote is in the file it names."""
    from engines.review import asks as K
    files = [r for r in (load(p) for p in paths) if r]
    if len(files) < 2:
        return {}
    brief = "\n\n".join(f"=== the brief: {n} ===\n{t[:6000]}" for n, t in K.briefs(words, root))
    user = (f"The person asked:\n{K._messages(words)[0][:2000] if words else ''}\n\n{brief}\n\n"
            + "\n\n".join(f"=== {f.path.name} ({f.kind}) ===\n{_digest(f, 16000 if f.kind == 'model' else 12000)}" for f in files))
    try:
        d = json.loads(re.search(r"\{.*\}", str(ask(SYSTEM, user) or ""), re.S).group(0))
    except (AttributeError, ValueError):
        return {}
    by = {f.path.name: f for f in files}
    whole = {n: _plain(f.text() if f.kind != "model" else _digest(f, 10 ** 7)) for n, f in by.items()}
    all_ = " ".join(whole.values()) + " " + _plain(brief)
    out: dict = {}
    for p in (d.get("problems") if isinstance(d, dict) else None) or []:
        if not isinstance(p, dict) or p.get("file") not in by or str(p.get("kind")) not in ("decision", "figure", "assumed", "worst", "unanswered", "alone"):
            continue
        quote, against, kind = _plain(p.get("quote")), _plain(p.get("against")), str(p["kind"])
        if kind in ("decision", "figure", "assumed", "alone") and (len(quote) < 6 or quote not in whole[p["file"]]):
            continue                                       # words that are not there: nothing to correct
        if kind in ("decision", "figure", "assumed") and (len(against) < 3 or against not in all_):
            continue
        f = by[p["file"]]
        said = _q(p.get("quote"), 200) + ". " if quote and quote in whole[p["file"]] else ""
        out.setdefault(f.path, []).append(_fail(kind, f"{said}{('Against it, in ' + str(p.get('against_file') or 'the other file') + ': ' + _q(p.get('against'), 160) + '. ') if against and against in all_ else ''}"
                                                f"{' '.join(str(p.get('fix') or '').split())[:300]}".strip()))
    return out
