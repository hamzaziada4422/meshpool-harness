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

## 5. The one reading at the end of a turn: `engines/review/together.py`

One call reads all finished files together, by a model that did not write them. Meaning is judged there and nowhere else. A lane adds to it by writing one function and one line in `PARTS`:

```python
PARTS = ["engines.review.chart_text:for_reader"]          # "module:function"

def for_reader(job) -> Part | None:                        # None: nothing to ask of this job
    return Part(name="the words beside the charts",        # what the person reads when its facts did not all fit
                asks={"chart": 'a sentence goes against ... "quote" is the sentence, "values" the row that shows it.'},
                facts="[charts]\n...",                      # text; the most important lines first
                texts={"Your answer": job.reply},          # optional: read and quoted like a file
                holds=proof,                               # optional: proof(problem, job) -> bool | str
                adds=())                                   # kinds that are mended by adding words
```

- `job` holds `files` (as read: `path`, `kind`, `lines`, `rows`, `tables`), `words`, `root`, `sheet`, `reply`, `lang`, and `theirs`: the person's own files, `{path: what stood there before the chat wrote to it}`.
- `asks`: a kind that is in `FAULTS` already is replaced by the part's text, a new one is added. Say what is no fault too, and what the fields hold. Kinds are single lower case words, one owner each.
- `facts`: start with a name in brackets that `asks` can point to. A part must not call a model, and must be quick.
- `holds(problem, job)`: `problem` has `kind`, `file`, `quote`, `against`, `values` and `fix` as the model gave them: any of them may be a string, a number, a list or missing. `False` drops the objection, `True` keeps it, a string keeps it and is the reason the agent and the person read, in plain words. An exception drops it.

What this module does for every part, so that nobody does it again:

- One call for a turn, one repair round, 90 seconds at most, and no file goes to a service the chat does not use.
- A quote has to be in the files, in the part's `texts`, or it is dropped before `holds` is asked. Only with a `holds` may the quote be empty (something is missing), and `file` must be named then. With no `holds`, `against` has to be there too: in a file, the request or the facts.
- What the person wrote in their own file is not objected to, unless our change made it wrong. When it clashes with a file of ours, ours is put right.
- A question that asks for something to be added stays only when somebody would be embarrassed to send the file on without it, and cases show that.
- A proposed figure that nobody has is taken out. At most 8 points for each part, 8 and 4 more for each part in all.
- Length: all facts together get 12,000 characters, 3,000 when the files are very long. A short part passes on what it does not need. The files are never cut for facts. What was cut is said in the footer, by `name`.
- After the repair a point is open when its words, and what it was held against, still stand. The gate's `reply` is set by its caller before each `step()`; open points on the reply are in `Gate.reader["reply"]`.
- A part that fails is left out, and the others are read.
- `read(ask, [], ..., reply=...)` for a turn that made no file: only the questions of the parts are asked, about their `texts`. With no `texts` there is no call.

Measure a change of `asks` blind, with `T.system(parts)` as the instructions, before it is joined.
