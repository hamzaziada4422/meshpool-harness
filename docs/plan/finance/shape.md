# The two records everything else reads

Settled by the lead in the first hour. Change it only through the lead. It is meant for any finance professional: lending, equity, deals, markets, planning, accounting, treasury, audit, and the work next door.

## 1. The job sheet: `engines/review/job.py`

One JSON file for each chat, `job.json`, in the chat's own `.meshpool` folder. It is written before anything is made. Every place that needs to know what was asked reads it through the functions below, and never reads the request again by itself.

```json
{"v": 1, "at": "2026-12-25T22:10:00Z", "from": "model",
 "files": [{"id": "f1", "kind": "document", "what": "credit memo", "limit": 2, "unit": "page", "hard": true, "reader": "credit committee",
            "lang": "en", "path": "", "state": "asked", "quote": "a credit memo, two sides of A4 at most", "source": "brief.docx"}],
 "decisions": [{"id": "d1", "question": "Lend the 40m term loan to Northfield?", "options": ["lend", "lend with conditions", "decline"],
                "answer": "", "reasons": [], "worst": "", "first": [], "quote": "Recommend whether we should lend", "source": "message"}],
 "tasks": [{"id": "t1", "what": "Compare the price with three peers", "done_in": "", "quote": "...", "source": "brief.docx"}],
 "terms": [{"what": "interest rate", "value": "8%", "quote": "...", "source": "brief.docx"}],
 "assumed": [{"what": "", "value": "", "why": ""}],
 "outline": [], "dropped": []}
```

- `kind`: `document`, `deck`, `workbook`, `pdf`, `email`, `other`. `unit`: `page`, `slide`, `word`, `sheet` or empty. `limit`: a number or null. `hard`: a limit, not a wish.
- `state`: `asked`, `making`, `made`, `stale`, `failed`, `dropped` (the person took it back). `path` is relative to the chat's folder.
- `source`: `message` or the name of the attachment. The later message wins over the earlier one, both win over an attachment. What lost goes to `dropped` with the reason.
- `from`: `model` when a model read it, `code` when only the fallback (`asks.py`) did.

Functions. Nothing else touches the file:

```
read_request(words, root, ask=None) -> dict      ask(system, user) -> str is one model call. Code keeps a line only when its quote is in the source. Without ask, or when it fails: asks.py
load(chat) / save(chat, sheet) / update(chat, fn)   safe with two turns at once
small(words, root) -> bool                       no sheet and no extra call for "fix this sentence"
limit(sheet, kind, called="") -> Limit | None    replaces asks.length in every caller
missing(sheet, root) -> [dict]                   files not made, over their limit, decisions without an answer, tasks with none
answer(chat, id, answer, reasons, worst, first)  the agent settles a decision through one tool, before it writes pages
note(sheet) -> str                               the hidden note, the same for meshpool's own agent and for outside agents
```

`missing()` is code only. A decision counts as answered when `answer` is filled in the sheet and the file that carries it says it.

## 2. The figure book: `engines/sheets/book.py`

Built by code each time a workbook of the chat is saved or found changed, and kept beside the job sheet as `book.json`. The person's own workbook is only read.

```json
{"v": 1, "files": {"Model.xlsx": {"sha": "...", "at": "..."}},
 "figures": [{"id": "Scenarios!C4", "file": "Model.xlsx", "name": "Exit equity", "case": "Rents fall 30%", "date": "2029", "value": 412.6, "unit": "$m",
              "format": "0.0", "from": "worked out", "source": "", "sheet": "Scenarios", "cell": "C4"}],
 "used": [{"file": "Memo.docx", "where": "p12", "id": "Scenarios!C4", "text": "$412.6m"}]}
```

- `from`: `reported`, `worked out` or `assumed`. `case` is empty for a figure that belongs to none. `value` is the full value; `text` is how it was written.
- A writer refers to a figure as `{{Scenarios!C4}}`, or `{{Exit equity | Rents fall 30%}}`. Code puts in the value, unit and format. An unknown or ambiguous name goes back to the writer with the near ones.

```
build(path) -> [figure]            load(chat) / refresh(chat, root) -> what changed: [{"id", "old", "new", "files": [...]}]
fill(text, book) -> (text, used, unknown)
find(said, near, book) -> figure | None         a written figure matched to the book by value, unit, words around it, case and date
check(paths, book, sheet) -> findings           figure not in book, brief or source; figure beside another case; an assumption told as a fact
stale(chat) -> [path]              files that used a figure that has changed since
```

## 3. Findings

All checks return `{"rule", "file", "where", "said", "should", "why", "message", "scope": "content"}`. `message` names the place, both values and the reason. `scope` never hides a finding from the maker, whichever engine built the file.

## 4. Worked example

Message: "Two-page memo and a single slide for tomorrow's committee on the Northfield loan. Model behind it please." The attachment says "memo of up to 4 pages" and "Should we lend?".

1. Sheet: memo, limit 2 (message; the 4 of the attachment is in `dropped`), one slide, one workbook, one decision with the question of the attachment.
2. The agent makes `Model.xlsx`. The book gets `DSCR | Base | 2029 = 1.31` and `DSCR | Rents fall 30% | 2029 = 0.88`.
3. The agent settles d1: lend with conditions; the worst case is `{{DSCR | Rents fall 30% | 2029}}`.
4. Memo and slide are written with references. Code puts in 1.31x and 0.88x and books both uses.
5. "Use 9% interest". The workbook is saved, `refresh` says DSCR 1.31 -> 1.27 and 0.88 -> 0.85, used in the memo and the slide. Both are filled again in the same turn, and one line says what changed.
6. The turn can't end while the slide is missing. The app sends the agent back once, then says that the slide was not made.

## Added for the screen (25 December, after the drawings)

In the job sheet, for each of `files`:
- `length`: what the made file measures, in the unit of its limit, from the one count that `missing()` uses.
- `why`: when it failed, one of `connection`, `stopped`, `limit`, `file_open`, `file_locked`, `file_unreadable`, `no_space`, `other`. The words belong to the screen, in the person's language.
- `took`: seconds of work, kept when the file is done.

In the figure book:
- `change`: the last "what if": `{"inputs": [{"id", "name", "old", "new"}], "moved": [{"id", "name", "case", "old", "new", "files"}], "words": [{"file", "place", "old", "new"}]}`. `refresh()` writes it, and putting back reads it.
- `used[].box`: page and place in parts of the page, `{"page": 1, "x": 0.12, "y": 0.4, "w": 0.05, "h": 0.02}`, worked out when a preview asks for it and never before.
- `made_from`: for a worked-out figure, the names and values of what its cell reads directly, at most four.

## Proposed by G1: the event `changed` (for the lead, C1 and A3 to agree)

At the end of a turn that changed something, one event in the chat. The page draws it as one table with "Before" and "Now", under the answer.

```json
{"type": "changed", "inputs": [{"id": "Inputs!B4", "name": "Interest rate", "old": "8%", "new": "9%"}],
 "moved": [{"id": "Scenarios!C4", "name": "Debt service cover", "case": "Base", "old": "1.31x", "new": "1.40x", "files": ["Memo.docx"]}],
 "words": [{"id": "", "file": "Memo.docx", "place": "Page 1", "old": "...", "new": "..."}]}
```

- `ui/figure_api.py` `ended()` sends it when `change` in `book.json` was written in this turn. C1 writes `change` in `refresh()`; `old` and `new` are written as a reader sees them.
- A3 adds its rows to `change.words` before the turn ends, with an `id` for each change to a file that can be kept or put back alone.
- The place for "Keep" and "Put back" is the row of that change in the second table of `figChanged` (`ui/figure.js`). A row without an `id` has no buttons.
- Putting an input back is a message to the agent today ("Put this back: Interest rate (Inputs!B4) to 8%."). When the book can do it without the agent, `jobAsk` in `figChanged` is the one line to change.
