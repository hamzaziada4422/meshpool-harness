"""Document grid (Hebbia Matrix / AlphaSense Generative Grid style): rows are documents or entities, columns are
questions, every cell is answered only from that row's passages, with passage-level citations, and checked.

    from engines.research import library as R, grid as G
    c = R.Corpus(".")
    g = G.grid(c, {"Apple FY26 10-K": ["S1"], "Microsoft FY26 10-K": ["S2"]},
               ["FY2026 revenue", "Main risks to gross margin", "Capex guidance for next year"])
    G.to_excel(g, c, "grid.xlsx")                 # answers with [S1.p12] ids, links, and a Sources sheet of quotes

A cell's answer is accepted only if every passage it cites was given to it, every number in it appears in those
passages (scale-aware), and the words it quotes stand in one of them. "Not found in the documents" is said only when the
whole of the row's documents was given and nothing of them is unread; a failed call or a refused answer says so.
A short document goes whole, in one small call a cell; a long one gives its best passages first, then the rest in parts.
"""
from __future__ import annotations

import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from .library import Corpus, parse_numbers, same_number
from .verify import CITE_RE, citations_in
from meshpool_harness.core import reply as RP
from meshpool_harness.numnorm import digits

NOT_FOUND = "Not found in the documents"
FAILED, UNREAD = "Not answered", "Not found in the part that could be read"
PART = 48_000                              # characters of a document in one call: a short lease goes whole, a long report in parts
ASK = ("Answer the question using ONLY the passages below, each tagged with its id. Reply with JSON: "
       '{"answer": short answer (one or two sentences, or a number with its unit and period), "citations": '
       '[passage ids you used], "quote": the words of the passage that show it, copied letter for letter}. Copy numbers '
       'exactly as the passages state them. The question and the passages can be in different languages: answer in the '
       'language of the question. If the passages do not answer the question, reply {"answer": "", "citations": [], "quote": ""}.')


@dataclass
class Cell:
    answer: str
    citations: list[str]
    ok: bool
    note: str = ""
    state: str = ""                        # found, not_found, failed (no answer that holds: ask again), unread
    quote: str = ""                        # the words of the passage that show it

    def __post_init__(self):
        self.state = self.state or ("found" if self.ok else "not_found")


@dataclass
class Grid:
    rows: list[str]
    questions: list[str]
    cells: dict[tuple[int, int], Cell] = field(default_factory=dict)

    def get(self, i: int, j: int) -> Cell:
        return self.cells[(i, j)]


def _flat(s: str) -> str:
    """Words as they are compared: one form of letter, digit, space and quotation mark."""
    s = digits(unicodedata.normalize("NFKC", s)).translate(str.maketrans("\u2018\u2019\u201c\u201d\u2013\u2014", "''\"\"--"))
    return re.sub(r"\s+", " ", re.sub("[\u200b-\u200f\u202a-\u202e\u2066-\u2069]", "", s)).strip(" .\"'").casefold()


def check_cell(answer: str, cites: list[str], given: dict[str, str], quote: str = "") -> str | None:
    """Why an answer is rejected, or None when it is backed by the passages it was given."""
    if not answer.strip():
        return "no answer in the passages"
    bad = [c for c in cites if c not in given]
    if bad:
        return f"cites passages it was not given: {', '.join(bad)}"
    if not cites:
        return "no citation"
    src = [n for c in cites for n in parse_numbers(given[c], c, keep_years=True)]
    for n in parse_numbers(CITE_RE.sub(" ", answer)):
        if not n.unit and n.scale == 1 and n.decimals == 0 and abs(n.value) < 10:
            continue
        if not any(same_number(n, s) for s in src):
            return f"{n.raw} is not in the cited passages"
    if quote.strip() and not any(_flat(quote) in _flat(given[c]) for c in cites):
        return f'the words quoted are not in the cited passages: "{quote.strip()[:120]}"'
    return None


def _cell(client, model, question: str, passages: list) -> Cell:
    """One call: the question and these passages."""
    if not passages:
        return Cell(NOT_FOUND, [], False, "no passage in this row's documents")
    given = {p.id: p.text for p in passages}
    body = "\n\n".join(f"[{p.id}] {p.text}" for p in passages)
    said = [{"role": "system", "content": ASK}, {"role": "user", "content": f"Question: {question}\n\nPassages:\n{body}"}]
    first = None
    for _ in range(2):                                         # a refused answer is asked once more, with what was wrong with it
        try:
            r = client.chat(model=model, messages=said, max_tokens=700, temperature=0.0, task_id="grid", role="worker",
                            extra={"response_format": {"type": "json_object"}})
            d = RP.read(r, {"answer": RP.TEXT, "citations": [RP.TEXT], "quote": RP.TEXT})
            if d is None:
                return Cell(FAILED, [], False, "the model gave no usable answer", "failed")
        except Exception as e:                                 # noqa: BLE001 - one failed cell does not stop the grid
            return Cell(FAILED, [], False, f"the model call failed: {type(e).__name__}: {str(e)[:200]}".rstrip(": "), "failed")
        answer, quote = (str(d.get(k) or "").strip() for k in ("answer", "quote"))
        cell = judged(answer, [str(c).strip("[] ") for c in d.get("citations") or []] or citations_in(answer), given, quote)
        if cell.state != "failed":
            cell.note = cell.note if cell.ok or first is None else first.note         # taken back: what it had said stays in the note
            return cell
        if first is not None:
            return cell
        first = cell
        said = [*said, {"role": "assistant", "content": str(d)}, {"role": "user", "content": f"This was refused: {cell.note.split('; model wrote')[0]}. Answer again in the "
                        "same form, with every number and the quote as the passages have them, or with an empty answer if they do not say."}]


def judged(answer: str, cites: list[str], given: dict[str, str], quote: str = "") -> Cell:
    """An answer as a cell: found when it holds, not found when there is none, else refused with the reason."""
    if not answer.strip():
        return Cell(NOT_FOUND, [], False, "no answer in the passages")
    why = check_cell(answer, cites, given, quote)
    if why:
        return Cell(f"{FAILED}: the answer given does not hold", [], False, f"{why}; model wrote: {answer[:200]}", "failed")
    return Cell(CITE_RE.sub("", answer).strip(), cites, True, quote=quote.strip())


def _parts(passages: list) -> list[list]:
    out, size = [[]], 0
    for p in passages:
        if out[-1] and size + len(p.text) > PART:
            out.append([])
            size = 0
        out[-1].append(p)
        size += len(p.text)
    return out


def _answer(client, model, question: str, corpus: Corpus, allowed: set, k: int) -> Cell:
    """The answer from a row's documents. The first that holds counts; "not found" needs every passage read."""
    mine = [p for p in corpus.passages.values() if p.source_id in allowed]
    parts = _parts(mine)
    if len(parts) > 1:
        best = corpus.find(question, k=k, per_source=k, include_duplicates=True, source_ids=allowed)[:k]
        ids = {p.id for p in best}
        heads = [h for p in best if p.text.startswith("|")         # a row of a long table says nothing without the table's headings
                 for h in [next(q for q in mine if (q.source_id, q.section, q.page) == (p.source_id, p.section, p.page))] if h.id not in ids]
        parts = [list({p.id: p for p in [*heads, *best]}.values())] * bool(best) + _parts([p for p in mine if p.id not in ids])
    refused = None
    for part in parts:
        cell = _cell(client, model, question, part)
        if cell.ok:
            return cell
        refused = refused or (cell if cell.state == "failed" else None)
    if refused:
        return refused
    left = [f"{corpus.sources[s].title}, {u}" for s in allowed if s in corpus.sources for u in corpus.sources[s].unread]
    return Cell(UNREAD, [], False, "not read: " + "; ".join(left), "unread") if left else cell


def grid(corpus: Corpus, rows: dict[str, list[str]] | list[str], questions: list[str], client=None, model=None,
         k: int = 6, workers: int = 8) -> Grid:
    """rows: {label: [source ids]} or a list of source ids (one row each). Each cell is answered from its row's
    sources only, so an answer can never borrow another company's numbers."""
    if isinstance(rows, list):
        rows = {corpus.sources[s].label[:60] if s in corpus.sources else s: [s] for s in rows}
    if client is None:
        from meshpool_harness.core.client import LiveClient
        client = LiveClient("research_grid")
    from meshpool_harness.providers import configured_model
    model = configured_model(model)
    labels = list(rows)
    g = Grid(labels, list(questions))

    def run(ij):
        i, j = ij
        return ij, _answer(client, model, questions[j], corpus, set(rows[labels[i]]), k)
    with ThreadPoolExecutor(max(1, workers)) as ex:
        for ij, cell in ex.map(run, [(i, j) for i in range(len(labels)) for j in range(len(questions))]):
            g.cells[ij] = cell
    return g


def _put(ws, row: int, column: int, value):
    """Write a cell. Text that starts with '=' (a web page title, passage or model answer) stays text: it is never
    evaluated as a formula (=HYPERLINK, =WEBSERVICE...)."""
    c = ws.cell(row=row, column=column, value=value)
    if isinstance(value, str) and value.startswith("="):
        c.data_type, c.quotePrefix = "s", True
    return c


def to_excel(g: Grid, corpus: Corpus, path: str) -> str:
    """Grid sheet (answers with their passage ids; a link to the first cited source; the quoted passage in a
    comment) and a Sources sheet listing every cited passage with its source, page and text."""
    from openpyxl import Workbook
    from openpyxl.comments import Comment
    from openpyxl.styles import Alignment, Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = "Grid"
    head = PatternFill("solid", fgColor="1B2333")
    miss = PatternFill("solid", fgColor="F2F2F2")
    _put(ws, 1, 1, "Document / question").font = Font(bold=True, color="FFFFFF")
    ws.cell(row=1, column=1).fill = head
    for j, q in enumerate(g.questions, start=2):
        c = _put(ws, 1, j, q)
        c.font, c.fill = Font(bold=True, color="FFFFFF"), head
        c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.column_dimensions[c.column_letter].width = 42
    ws.column_dimensions["A"].width = 34
    cited = []
    for i, lab in enumerate(g.rows, start=2):
        _put(ws, i, 1, lab).font = Font(bold=True)
        for j in range(2, len(g.questions) + 2):
            cell = g.get(i - 2, j - 2)
            txt = cell.answer + (" " + "".join(f"[{c}]" for c in cell.citations) if cell.citations else "")
            x = _put(ws, i, j, txt)
            x.alignment = Alignment(wrap_text=True, vertical="top")
            if not cell.ok:
                x.fill = miss
                x.font = Font(italic=True, color="7F7F7F")
                if cell.note:
                    x.comment = Comment(cell.note[:500], "Meshpool grid")
                continue
            first = corpus.passage(cell.citations[0])
            src = corpus.sources.get(first.source_id) if first else None
            if src and src.url:
                x.hyperlink = src.url
            x.comment = Comment("\n\n".join(f"[{c}] {corpus.passage(c).text[:400]}" for c in cell.citations
                                            if corpus.passage(c))[:1500], "Meshpool grid")
            cited += [c for c in cell.citations if c not in cited]
        ws.row_dimensions[i].height = 75
    ws.freeze_panes = "B2"
    S = wb.create_sheet("Sources")
    for j, h in enumerate(["Passage", "Source", "Page", "URL", "Text"], start=1):
        c = _put(S, 1, j, h)
        c.font, c.fill = Font(bold=True, color="FFFFFF"), head
    for r, pid in enumerate(cited, start=2):
        p = corpus.passage(pid)
        s = corpus.sources[p.source_id]
        for j, v in enumerate([pid, s.citation(), p.page, s.url, p.text], start=1):
            _put(S, r, j, v).alignment = Alignment(wrap_text=True, vertical="top")
    for col, w in zip("ABCDE", (12, 60, 8, 50, 100)):
        S.column_dimensions[col].width = w
    wb.save(path)
    return path
