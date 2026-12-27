# The ten tasks: what each new thing reads and where it lives

The pictures are in `design.html`: open it in a browser, choose with "Picture" at the top or by the address (`design.html#stale`). It uses the app's own style sheets and icons; only the rules marked "new" are new. The company, the loan and all figures are invented, and worked out on the page, so changing one moves the rest. Nothing of this is built in the app.

JS = `app/meshpool_harness/ui/`. "Sheet" is `job.json`, "book" is `book.json`, both as in `shape.md`. All routes are under `/api/agent/<chat>/`.

## 1. What it will make (`#sheet`, `#edit`, `#other`)
- Reads: sheet `files` (what, limit, unit, state), `decisions.question`, and what was settled: `dropped` with its reason and `assumed`.
- Lives in: new `job.js`, `jobCard(sheet)`; drawn by a new event `job` in `applyEvRaw`, one card for each request, redrawn in place.
- Server: event `job` with the sheet when it is written or changed; `POST job {file|decision|term, change}`, which calls `job.update` and tells the running agent.
- The work does not wait for the card. After the first file it folds to one line, "3 files and 1 question, as you asked". `small()` requests get no card.

## 2. Progress by file (`#work`, `#first`, `#turn`, `#stopped`)
- Reads: sheet `files.state`, and one plain line for the file in work.
- Lives in: `jobCard`, in place of the line from `workTick` while a job has files. Order is the order asked.
- Server: event `job_step {file, words}` when the agent moves on to another part. The words come from the step that runs, never from a timer.
- Time: the range the last jobs with the same kinds of file took on this computer, "Jobs like this one took 9 to 14 min here". Fewer than three such jobs: it says there is none to go by. Never a countdown or a percentage.
- Server: `took` for each finished job, kept with the usage record; `GET job` gives the low and high.
- Stop: the same card says what is kept for each file, with "Go on".

## 3. One card for each file (`#done`, `#over`)
- Reads: sheet `files` in the order asked: path, limit, unit, state; and the counted length.
- Lives in: `pvTurnCards` (JS `preview.js`); the second line of the card changes from "Document · .docx" to "2 pages, the limit is 2".
- Server: `length` for each made file, from the same count that `job.missing()` uses, so the card and the check can't differ.
- Over the limit: one line above the cards with "Cut it to 2 pages" and "Allow 3 pages". The second one changes the sheet.

## 4. A figure clicked (`#fig`, `#figmemo`, `#figass`)
- Reads: book `figures` (name, case, date, value, from, source, sheet, cell) and `used`.
- Lives in: new `figure.js`, `figPop(id)`. In the reply: `evAssistant` marks the figures. In a preview: spots over the page picture, from `used.where`.
- Server: event `figures {ids and places in this reply}` at the end of a turn; `GET figure?id=` with the inputs in words ("$3.30m of cash ÷ $3.75m of debt service"); for previews the box of each use on its page.
- An assumed figure says so in the warning colour, with "Use another figure". A figure that is not in the book gets no line: nothing is promised that can't be shown.

## 5. What if (`#whatif`, `#back`)
- Reads: what `book.refresh()` returns (id, old, new, files) and the inputs that were changed.
- Lives in: `job.js`, `changeCard(change)`.
- Server: event `changed {inputs, moved, words}`; `POST put_back {input}` or `{all}`: sets the input, builds the workbook again, refills the files, sends the event again.
- "Put back" stands beside what the person changed, not beside what followed from it: a result can't be put back alone. Words that changed are listed too.
- If the answer to a decision no longer holds, the reply says so first, and the files get the new answer.

## 6. Out of date (`#stale`, `#fresh`)
- Reads: `book.stale(chat)`, sheet `state: stale`, and the changed input.
- Lives in: `pvTurnCards` for the card, `job.js` for the line above it with one button, "Update 2 files".
- Server: `refresh` when a workbook is saved outside the app (the file watch is there) and when a chat is opened; `POST update_files`. Old figures are marked in the preview until then.

## 7. Point and ask (`#para`, `#cell`, `#chart`, `#slide`)
- Reads: the place: file, page or sheet, paragraph, cell, slide or shape, with its words.
- Lives in: `preview.js` for choosing, `composer.js` for the line in the message box ("Memo, page 1 …"), which can be taken off.
- Server: `GET parts?path=&page=`: boxes and ids of paragraphs, cells, shapes and charts; `send` takes `about: {path, id}`. The change is made there and nowhere else.
- A click beside everything on a slide chooses the slide; in a deck the strip of small slides does the same.

## 8. A failure (`#fail`)
- One sentence: what happened, what is safe. One button: the next step.
- Reads: sheet `files.state` and `why`. Lives in: `evError` when nothing was made, `job.js` when only some files are missing.
- Server: `why` for each failed file, one of a short list of causes, so the words are ours and can be in Arabic.

## 9. After a restart (`#again`, `#wait`)
- Reads: sheet states and the marks from the sidebar (`cut`, done on this branch).
- Lives in: `jobCard`. It goes on by itself when no step was half done; else it waits with "Go on".
- Server: at start, go on with jobs whose sheet has files `asked` or `making`; an event `resumed {closed, opened}`.

## Asked of the lead: what `shape.md` does not have yet
`files.length`, `files.why`, `files.took`; a place for the changed inputs of the last "what if"; page boxes for `used.where`; the inputs of a worked out figure in words.
