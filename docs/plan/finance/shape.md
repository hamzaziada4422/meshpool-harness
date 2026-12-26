# The two records everything else reads

Settled by the lead in the first hour. Change it only through the lead. It is meant for any finance professional: lending, equity, deals, markets, planning, accounting, treasury, audit, and the work next door.

## 1. The job sheet: `engines/review/job.py`

One JSON file for each chat, `job.json`, in the chat's own folder in meshpool's data. A model reads the message and what came with it, beside the first step of the work. Every place that needs to know what was asked reads the sheet through the functions below, and never reads the request again by itself.

The reader decides what the words mean and gives the sheet as it should now be, by the ids of its lines. Code checks two things: that the quoted words are there, and whose they are. It never joins, drops or changes a line by itself.

```json
{"v": 1, "at": "2026-12-25T22:10:00Z", "from": "model", "read": true, "now": true, "lang": "en",
 "files": [{"id": "f1", "kind": "document", "what": "credit memo", "limit": 2, "least": null, "unit": "page", "hard": true, "most": true, "below": false, "outside": "", "also": [], "unclear": "",
            "limit_quote": "two sides of A4 at most", "source_of_limit": "brief.docx", "optional": false, "formats": [], "there": false, "change": null, "named": "", "held": "", "reader": "credit committee", "lang": "en",
            "path": "", "state": "asked", "quote": "a credit memo", "source": "brief.docx",
            "closed": {"length": {"why": "The four covenants need a page of their own.", "turn": "...", "n": 3}}}],
 "decisions": [{"id": "d1", "question": "Lend the 40m term loan to Northfield?", "options": ["lend", "lend with conditions", "decline"],
                "answer": "", "reasons": [], "worst": "", "first": [], "quote": "Recommend whether we should lend", "source": "message"}],
 "tasks": [{"id": "t1", "what": "Compare the price with three peers", "quote": "...", "source": "brief.docx"}],
 "terms": [{"id": "k1", "what": "interest rate", "value": "8%", "quote": "...", "source": "brief.docx"}],
 "refused": [{"what": "Email the files to the bank", "quote": "...", "source": "brief.docx"}],
 "assumed": [], "loose": [], "outline": [], "dropped": [{"what": "", "quote": "", "source": "", "why": ""}],
 "turn": "", "reading": 0, "reader": "", "fresh": false, "waits": null, "little": false, "said": [], "unread": [], "given": {}, "past": []}
```

- `kind`: `document`, `deck`, `workbook`, `pdf`, `email`, `other`. `unit`: `page`, `slide`, `word`, `sheet` or empty. `limit`: a number or null; `least` is the low end of a range, `most` says that the words give a ceiling, `below` that the number itself is too many ("under 15 pages" is 15 with `below`: 14 at most), `outside` what is not counted, `also` a second limit in another unit. `hard`: a limit, not a wish. The number is the reader's to say; code checks that the quoted words are there. Where digits stand in the quote and speak against the number (`odd`), it stands all the same, and the person reads the words beside it. A newer limit takes the place of the older one also when no number is known for it: then `limit` is null, `unclear` has the words, and the agent and the person are told.
- `formats`: the same work wanted as Word and as PDF is one line with two formats. `there`: the request speaks of a file that is there already. `change`: true when the latest message wants that file changed, false when it is only to be checked, read or kept, null when the text does not say; what an earlier message wanted does not count. `named`: the file that is meant. The reader gets the names in the folder and answers with one of them, also for "the model"; code only looks whether that name is there, once. Such a line is that file or a new version of it, never another file of the turn. `held`: `part` when it stands in another file (a sheet of a workbook, `path` names that file), `reply` when its whole text stands in the reply.
- `state`: `asked`, `made`, `stale` (a term moved and the file still has the old value: `behind`, and `old` for the person), `dropped` (the person took it back). `path` is relative to the chat's folder. A file that was there before the work, is called what the line says and keeps to its limits counts as made.
- `source`: `message`, the name of the attachment, or `a text the person passed on`. What the person typed stands above an attachment, both stand above a quoted or forwarded text, and a later message above an earlier one. What lost goes to `dropped` with the reason.
- `from`: `model` when a model read it, `code` when only the fallback (`asks.py`) did. `read`: a model has read the latest message. `now`: the latest message is about this work. Only a sheet with all three (`judges(sheet)`) holds a turn open, sends work back or tells the person that something is missing. What only code read helps the agent and does nothing else.
- `closed`: what the agent left as it is, with the reason: `file` (not made), `length`, `stale`, `kept` (there and not changed), `decision`. A reason is a sentence. The person always reads it, whatever the reply says. A reason for a length holds while the file is no further from it than it was (`n`). A file closed with an old value in it is still sent back once. The reader opens a line again when a later message wants it.
- `refused`: a task or term from an attachment or a quoted text that is about sending, deleting, running or a place outside the folder. It is in no list of work. The agent is told which file asks for such a thing, without its words, and tells the person. The same thing typed by the person is a task like any other. Every line that the person did not say shows its source.
- `turn`, `reading`, `fresh`, `said`, `unread`, `given`, `past` are for the functions below: the message at work, whether the reader is still reading and in which run of the program (`reader`), the messages nobody has read, and how the sheet stood before each message. A message after Stop or after a reading that failed is read together with those.
- Which messages are read: every one, however small it looks. Only a thank you after a message that was read is not. The reader starts beside the agent's first call and no first step waits for it. A message with no words, the bare name of a command ("/compact") and a message that the app wrote itself are not read. When the agent is done before the reader, the end of the turn waits for it, within its 8 seconds.
- `little`: the message looks small, so no tool that makes a file waits for the reader, and a turn that made and settled nothing ends without it. The reading goes on. When it says that a file is owed and none is there, the turn is taken up again, unless the person has written the next message by then. `waits`: the agent's last reply asks for something it cannot go on without. Only the reader of the reply says so; `null` when nobody looked.
- Nobody could read the message (no model, no answer, too late): its words decide nothing, in neither direction. The agent itself is asked once, unseen by the person, whether it owes a file (`file_net.OWED`). If so it is sent back to make it. If not, or without an answer, the reply stands and nothing is called missing. Nothing is made out of a reply then, unless the person takes "Save as Word", "Save as PDF" or "Save as Excel" from the reply's menu.
- What the person or the agent answered stands. `doubt` on a decision: the reader finds that the answer settles nothing; that is a question beside it, to the agent once and then to the person. `loose`: answers given to a question that code had guessed and the reader found to be several. They belong to none of them until a reader says to which.
- Endings: a file made in the turn that could be the one asked for closes the line (its name says so, or its ending stands for that kind) or leaves it undecided (`maybe`: the reader of the end looks at it). "Not made" is said only when there is no such file. Only a format the person named makes another ending wrong. An empty file is no file. A name such as "backup" or "old" only ranks two files; it never makes one count as absent.
- While the end of a turn only waits for a reader the chat is shown as finished, for the reply is there in full. The person's next message ends the wait at once, and meshpool closed in that time leaves a finished turn.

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
small(words, root, sheet) -> bool        the turn does not wait for the reading of this message; never with an attachment
at_end(chat, sheet, root, reply, wait, stopped)      missing() at the end of a turn, and what came to be known by it goes on the record
limit(sheet, kind, called="") -> Limit | None       how long a file of this kind, or of this name, may be
judges(sheet) -> bool                    a model has read this very message and it is about the work
missing(sheet, root, reply=None, ask=None, wait=8.0, stopped=...) -> [dict]
answer(chat, id, answer, reasons, worst, first)     the agent settles a decision, before it writes pages. An answer that names none of the choices is taken; at the end of the turn the reader says whether it is one
close(chat, id, why) -> dict             the agent leaves a line as it is and gives the reason. ValueError with a sentence for the agent when nothing is open
note(sheet, again=False) -> str          the hidden note, the same for meshpool's own agent and for outside agents
send_back(lines) / told(lines, lang)     what is missing: for the agent, and for the person in their language
```

`missing()` returns findings with a `rule`: `asked:file`, `asked:length`, `asked:stale`, `asked:decision`, `asked:unclear` (a length nobody has a number for: the person is told to look), `asked:doubt` (an answer that may not be one) and `asked:closed` (with `was` and `why`). `back` says that the agent is sent back for it, `sure` that the person may be told. Files, lengths and old values are compared by code. Before a file or a decision is called missing a model looks once more (`ask`, one question for all of it): is the decision answered, is the file a part of another one or in the reply, does the agent wait for an answer without which it cannot go on. It must quote the words, and code checks them. A question mark says nothing. Both looks of a turn together wait 8 seconds at most. Without an answer from the model a file that code does not find is called missing, unless no file is there and the whole reply is one question, and nothing is said about a decision, because it may stand in the text.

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
