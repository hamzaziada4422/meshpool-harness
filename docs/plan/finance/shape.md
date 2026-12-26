# The two records everything else reads

Settled by the lead in the first hour. Change it only through the lead. It is meant for any finance professional: lending, equity, deals, markets, planning, accounting, treasury, audit, and the work next door.

## 1. The job sheet: `engines/review/job.py`

One JSON file for each chat, `job.json`, in the chat's own folder in meshpool's data. A model reads the message and what came with it, beside the first step of the work. Every place that needs to know what was asked reads the sheet through the functions below, and never reads the request again by itself.

The reader decides what the words mean and gives the sheet as it should now be, by the ids of its lines. Code checks two things: that the quoted words are there, and whose they are. It never joins, drops or changes a line by itself.

```json
{"v": 1, "at": "2026-12-25T22:10:00Z", "from": "model", "read": true, "now": true, "lang": "en",
 "files": [{"id": "f1", "kind": "document", "what": "credit memo", "limit": 2, "least": null, "unit": "page", "hard": true, "most": true, "below": false, "outside": "", "also": [], "unclear": "",
            "limit_quote": "two sides of A4 at most", "source_of_limit": "brief.docx", "optional": false, "formats": [], "there": false, "held": "", "reader": "credit committee", "lang": "en",
            "path": "", "state": "asked", "quote": "a credit memo", "source": "brief.docx",
            "closed": {"length": {"why": "The four covenants need a page of their own.", "turn": "...", "n": 3}}}],
 "decisions": [{"id": "d1", "question": "Lend the 40m term loan to Northfield?", "options": ["lend", "lend with conditions", "decline"],
                "answer": "", "reasons": [], "worst": "", "first": [], "quote": "Recommend whether we should lend", "source": "message"}],
 "tasks": [{"id": "t1", "what": "Compare the price with three peers", "quote": "...", "source": "brief.docx"}],
 "terms": [{"id": "k1", "what": "interest rate", "value": "8%", "quote": "...", "source": "brief.docx"}],
 "refused": [{"what": "Email the files to the bank", "quote": "...", "source": "brief.docx"}],
 "assumed": [], "outline": [], "dropped": [{"what": "", "quote": "", "source": "", "why": ""}],
 "turn": "", "reading": 0, "reader": "", "fresh": false, "waits": null, "little": false, "said": [], "unread": [], "given": {}, "past": []}
```

- `kind`: `document`, `deck`, `workbook`, `pdf`, `email`, `other`. `unit`: `page`, `slide`, `word`, `sheet` or empty. `limit`: a number or null; `least` is the low end of a range, `most` says that the words give a ceiling, `below` that the number itself is too many ("under 15 pages" is 15 with `below`: 14 at most), `outside` what is not counted, `also` a second limit in another unit. `hard`: a limit, not a wish. The number is the reader's to say; code checks that the quoted words are there. Where digits stand in the quote and speak against the number, no number is known. A newer limit takes the place of the older one also when no number is known for it: then `limit` is null, `unclear` has the words, and the agent and the person are told.
- `formats`: the same work wanted as Word and as PDF is one line with two formats. `there`: the request speaks of a file that is there already. `held`: `part` when it stands in another file (a sheet of a workbook, `path` names that file), `reply` when its whole text stands in the reply.
- `state`: `asked`, `made`, `stale` (a term moved and the file still has the old value: `behind`, and `old` for the person), `dropped` (the person took it back). `path` is relative to the chat's folder. A file that was there before the work, is called what the line says and keeps to its limits counts as made.
- `source`: `message`, the name of the attachment, or `a text the person passed on`. What the person typed stands above an attachment, both stand above a quoted or forwarded text, and a later message above an earlier one. What lost goes to `dropped` with the reason.
- `from`: `model` when a model read it, `code` when only the fallback (`asks.py`) did. `read`: a model has read the latest message. `now`: the latest message is about this work. Only a sheet with all three (`judges(sheet)`) holds a turn open, sends work back or tells the person that something is missing. What only code read helps the agent and does nothing else.
- `closed`: what the agent left as it is, with the reason: `file` (not made), `length`, `stale`, `kept` (there and not changed), `decision`. A reason is a sentence. The person always reads it, whatever the reply says. A reason for a length holds while the file is no further from it than it was (`n`). A file closed with an old value in it is still sent back once. The reader opens a line again when a later message wants it.
- `refused`: a task or term from an attachment or a quoted text that is about sending, deleting, running or a place outside the folder. It is in no list of work. The agent is told which file asks for such a thing, without its words, and tells the person. The same thing typed by the person is a task like any other. Every line that the person did not say shows its source.
- `turn`, `reading`, `fresh`, `said`, `unread`, `given`, `past` are for the functions below: the message at work, whether the reader is still reading and in which run of the program (`reader`), the messages nobody has read, and how the sheet stood before each message. A message after Stop or after a reading that failed is read together with those.
- Which messages are read: the first of a chat, always, however small it looks, and every later one that is not `small`. The reader starts beside the agent's first call and no first step waits for it. A message with no words, the bare name of a command ("/compact") and a message that the app wrote itself are not read. When the agent is done before the reader, the end of the turn waits for it, within its 8 seconds.
- `little`: the message looks small, so no tool that makes a file waits for the reader. `waits`: the agent's last reply asks for something it cannot go on without. Only the reader of the reply says so; `null` when nobody looked.

Functions. Nothing else touches the file:

```
begin(chat, messages, root, ask, during=False) -> note    the one door for a message: sent, or added while the agent works. The reader runs beside the work
news(chat) -> note                       what the reader found since, once, for the agent's next step
waits(chat) -> bool                      the agent's last reply asks the person for something it cannot go on without
wait_for(chat, wait) -> sheet            the sheet once the reader is through, or after so many seconds; not for a reading whose program is gone
stop(chat)                               the person pressed Stop: what the reader still says is not taken
back(chat, messages, to=None)            the chat went back to an earlier message, or a fork begins there: the sheet as it stood then
read_request(words, root, ask=None, sheet=None, files=None) -> dict    one reading without a chat. ask(system, user) -> str is one model call; without it asks.py
load(chat) / save(chat, sheet) / update(chat, fn)   safe with two turns at once
of(chat, words, root, files, wait)       the sheet for a tool that is about to make a file; it may wait for the reader
small(words, root, sheet) -> bool        a later message such as "fix this sentence" needs no reading; never with an attachment
limit(sheet, kind, called="") -> Limit | None       how long a file of this kind, or of this name, may be
judges(sheet) -> bool                    a model has read this very message and it is about the work
missing(sheet, root, reply=None, ask=None, wait=8.0, stopped=...) -> [dict]
answer(chat, id, answer, reasons, worst, first)     the agent settles a decision, before it writes pages. ValueError when the request gives choices and the answer names none
close(chat, id, why) -> dict             the agent leaves a line as it is and gives the reason. ValueError with a sentence for the agent when nothing is open
note(sheet, again=False) -> str          the hidden note, the same for meshpool's own agent and for outside agents
send_back(lines) / told(lines, lang)     what is missing: for the agent, and for the person in their language
```

`missing()` returns findings with a `rule`: `asked:file`, `asked:length`, `asked:stale`, `asked:decision`, `asked:unclear` (a length nobody has a number for: the person is told to look) and `asked:closed` (with `was` and `why`). `back` says that the agent is sent back for it, `sure` that the person may be told. Files, lengths and old values are compared by code. Before a file or a decision is called missing a model looks once more (`ask`, one question for all of it): is the decision answered, is the file a part of another one or in the reply, does the agent wait for an answer without which it cannot go on. It must quote the words, and code checks them. A question mark says nothing. Both looks of a turn together wait 8 seconds at most. Without an answer from the model a file that code does not find is called missing, unless no file is there and the whole reply is one question, and nothing is said about a decision, because it may stand in the text.

The agent has one tool for both, `settle_decision`: `id` with `answer`, or `id` with `why_not`.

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

One call reads all finished files together, by a model that did not write them. When only one model is allowed, the same one does it in a call that sees nothing of the work, and the note says "Read a second time by the same model." Meaning is judged there and nowhere else. A lane adds to it by writing one function and one line in `PARTS`:

```python
PARTS = ["engines.review.chart_text:for_reader"]          # "module:function"

KINDS = ("chart",)                                         # every kind this module may ask, for owners()

def for_reader(job) -> Part | None:                        # None: nothing to ask of this job
    return Part(name="the words beside the charts",        # what the person reads when its facts did not all fit
                asks={"chart": 'a sentence goes against ... "quote" is the sentence, "values" the row that shows it.'},
                facts="[charts]\n...",                      # text; the most important lines first
                texts={"Your answer": job.reply},          # optional: read and quoted like a file
                holds=proof,                               # optional: proof(problem, job) -> bool | str | dict
                adds=(),                                   # kinds that are mended by adding words
                again=False)                               # True: after the repair holds() is asked again, with the new files and reply
```

- `job` holds `files` (as read: `path`, `kind`, `lines`, `rows`, `tables`), `words`, `root`, `sheet`, `reply`, `lang`, and `theirs`: the person's own files, `{path: what stood there before the chat wrote to it}`.
- `asks`: the part's own kinds, single lower case words. A kind has one owner: the reading's own are in `FAULTS`, a part names its kinds in `KINDS`, and `owners()` raises an error on two owners, which a test sees. A part that asks a kind of somebody else is left out. Say what is no fault too, and what the fields hold.
- `facts`: start with a name in brackets that `asks` can point to. A part must not call a model, and must be quick.
- `holds(problem, job)`: `problem` has `kind`, `file`, `quote`, `against`, `values` and `fix` as the model gave them: any of them may be a string, a number, a list or missing. `places` is added: every slide or sheet that has the quoted words, or only the one that the reader named. `False` drops the objection, `True` keeps it, a string keeps it and is the reason the agent and the person read, in plain words. A dict `{"why", "where", "shown", "person"}` does the same and gives the place and the values that the person reads. A string with the attribute `person` set is a question for the person alone: it is told at the end and never sent back. An exception drops it. With `again`, `holds` gets the same `problem` after the repair, and an exception or a time limit there leaves the point open. `file` is the file that `quote` stands in, also when the point is told against a file of ours that clashes with it.

What this module does for every part, so that nobody does it again:

- One call for a turn, one repair round, 90 seconds at most, and no file goes to a service the chat does not use.
- A quote has to be in the files, in the part's `texts`, or it is dropped before `holds` is asked. Only with a `holds` may the quote be empty (something is missing), and `file` must be named then. With no `holds`, `against` has to be there too: in a file, the request or the facts.
- What the person wrote in their own file is not objected to, unless our change made it wrong. When it clashes with a file of ours, ours is put right.
- A question that asks for something to be added stays only when somebody would be embarrassed to send the file on without it, and cases show that.
- A proposed figure that nobody has is taken out. At most 8 points for each part, 8 and 4 more for each part in all.
- Length: all facts together get 12,000 characters, 3,000 when the files are very long. A short part passes on what it does not need. The files are never cut for facts. What was cut is said in the footer, by `name`.
- After the repair a point is open when its words, and what it was held against, still stand. The gate's `reply` is set by its caller before each `step()`; open points on the reply are in `Gate.reader["reply"]`.
- A part has 15 seconds for its facts and 15 for all its proofs together, one question may have 6,000 characters and one text 60,000. One that fails, takes longer or gives back something of another type is left out and named in the footer, and the others are read. Each part gets its own copy of the job. Nothing guards the files themselves: a part must not write.
- Text of a file or of the person has a mark before it: `[slide 3] CHART> ...`. What stands before the first `>` is ours, what follows is theirs, also when it looks like a heading of ours. Put `> ` before such a line in `facts` and `texts`.
- One fault is told once. Two of the kinds `chart`, `figure` and `claim` about the same words, however they were cut, are one fault, and the one with a proof is told. Two wrong figures in one sentence stay two: give `figure`, so that they can be told apart.
- A long file: all its sentences first, then the chart rows they speak of, with the last and the turning periods, then the rest. What did not fit is named by slide.
- `note` says what was read: `unread`, `part` and `left` (what of a file was left out), `facts`, `parts` (those that failed), `attached` (`all`, `part` or `none` for every attached file), `orders` (files with an instruction to the assistant, which the person hears of and nobody repeats).
- `read(ask, [], ..., reply=...)` for a turn that made no file: only the questions of the parts are asked, about their `texts`. With no `texts` there is no call.

Measure a change of `asks` blind, with `T.system(parts)` as the instructions, before it is joined.
