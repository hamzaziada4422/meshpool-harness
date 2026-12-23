# The bar

The owner's words, 23 December: "make all the decisions yourself ... i care about it being independently reliable and super good as in on par with claude ... and it needs thinking outside the box".

This page says what that means for every session. It adds to the briefs. The limits stay: nothing to main, no release, 10 USD in total for live calls (look session only), the app still asks before deletes, before leaving the folder, before the internet and before installs, and no copying of another product's interface, text or icons.

## 1. Reliable whatever the model does

The app may not depend on a good model. Each case below is a scripted model in the tests, run against a real task (edit a file, answer from a document, make a deck, change one slide, fix a spreadsheet):

- says it is done and has done nothing, or only half of it
- sends a broken, cut off or unknown tool call, or writes the call as plain text
- repeats the same failing step
- answers in the wrong language, or answers a different question
- returns nothing, stops halfway, is slow, or the connection drops
- changes more than was asked, or puts back something the person had changed
- invents a file, a number or a source

In each case the person ends with the right result, or with a plain and true sentence about what was not done and one clear next step. Never a false "done", never lost work, never an endless spinner. The fix is one general mechanism in the app (check the result against the request, then repair or say so), not a special case for each model.

Owner: platform session builds the scripted models and the test (`testkit/bad_models.py`), and reports the table of results. The lead's INTENT, EDITS and CORRECT items fix what it finds in `core.py`.

## 2. On par, shown task by task

`docs/plan/swarm/parity.md` lists what people do with Claude's desktop app, from its public documentation, as tasks and not as a list of features. Each row: the task, how meshpool does today, how it was checked (a test, a picture, or not checked), and the item that closes the gap. A row counts as on par only after someone other than its builder did the task in the running app. Quality of answers is marked "not measured" unless a live call measured it.

Owner: features session makes the table and keeps it. Every session fills in the rows of its own items.

## 3. Ideas outside the brief

Each session may build up to two ideas of its own, after its first three items are merged. An idea qualifies if it removes a step, a worry or a wait for the person, works with a weak model, adds no setting, and can be explained in one sentence. Write it in your notes first with what you would remove to make room. Drop it if a person trying it cold does not understand it within ten seconds. Directions worth a thought:

- the app checks its own finished file the way a careful colleague would, and shows what it checked
- any change can be undone on its own, days later, not only the last one
- when a request can be read two ways, the app does the safe one at once and offers the other as one click
- work goes on after a crash, a restart or lost internet, from the same step
- the app learns a correction once and shows where it applied it

## 4. Decisions

Nobody waits for the owner. Take the safest sensible choice, write one line about it, go on. If something can only be done by the owner, write it under "for the owner" in your notes and go on with other work.
