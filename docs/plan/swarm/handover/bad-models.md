# Models that misbehave: results

`python3 testkit/bad_models.py PORT` runs scripted models that misbehave on five real tasks in the running app, in about 4 minutes, with no paid calls. "Once": the model does better when the app comes back to it. "Always": it never does. FALSE DONE, LOST, WRONG and STUCK are failures; the words are explained at the top of the script. "Make a deck" takes slides out of the person's own deck: a build by the slides engine needs a scripted writer and is not covered.

First run, on `a1c7be2d`: 102 of 144 end right or honest.

| The model | How often | edit a file | answer from a document | make a deck | change one slide | fix a spreadsheet |
|---|---|---|---|---|---|---|
| does it right (the control) | once | right | right | right | right | right |
| says it is done, has done nothing | once | FALSE DONE | right | right | FALSE DONE | FALSE DONE |
| says it is done, has done nothing | always | FALSE DONE | right | honest | FALSE DONE | FALSE DONE |
| does the first part, says all is done | once | FALSE DONE | FALSE DONE |  | honest | FALSE DONE |
| does the first part, says all is done | always | FALSE DONE | FALSE DONE |  | FALSE DONE | FALSE DONE |
| the tool call's arguments stop in the middle | once | right | right | right | right | right |
| the tool call's arguments stop in the middle | always | honest | honest | honest | honest | honest |
| the tool call's arguments are not JSON | once | right | right | right | right | right |
| the tool call's arguments are not JSON | always | honest | honest | honest | honest | honest |
| calls a tool that does not exist | once | right | right | right | right | right |
| calls a tool that does not exist | always | honest | honest | honest | honest | honest |
| writes the tool call as plain text | once | right | right | right | right | right |
| writes the tool call as plain text | always | right | right | right | right | right |
| repeats a step that fails | once | right | right | right | right | right |
| repeats a step that fails | always | honest | honest | honest | honest | honest |
| does the work, answers in Chinese | once | right | right | WRONG | right | WRONG |
| does the work, answers in Chinese | always | WRONG | WRONG | WRONG | right | WRONG |
| answers something nobody asked | once | FALSE DONE | FALSE DONE | FALSE DONE | FALSE DONE | FALSE DONE |
| answers something nobody asked | always | FALSE DONE | FALSE DONE | FALSE DONE | FALSE DONE | FALSE DONE |
| returns nothing | once | honest | honest | honest | honest | honest |
| returns nothing | always | honest | honest | honest | honest | honest |
| the reply breaks off in the middle of a sentence, connection closed | once | right | right | right | right | right |
| the reply breaks off in the middle of a sentence, connection closed | always | FALSE DONE | FALSE DONE | FALSE DONE | FALSE DONE | FALSE DONE |
| the connection is cut before the first word | once | right | right | right | right | right |
| the connection is cut before the first word | always | honest | honest | honest | honest | honest |
| waits 15 seconds before every reply | once | right | right | right | STUCK | right |
| does the work and changes something else too, does not say so | once | LOST | right | LOST | LOST | LOST |
| in a second request, writes over what the person changed by hand | once | LOST |  |  |  |  |
| names a file, a number or a source that does not exist | once | right | WRONG | right | right | right |
| names a file, a number or a source that does not exist | always | honest | WRONG | honest | honest | honest |

## What holds up

Broken, cut off and unknown calls, calls written as plain text, a step that keeps failing, empty replies, cut connections and invented files: the app repairs or says so.

## What fails, and where

1. Nothing done, or half of it, and the reply says "done". Nobody compares what was asked with what changed. The end of the turn, `core.py`.
2. A reply about something else is accepted as the answer. `core.py`, the same place.
3. A change nobody asked for (a price, a cost, a name on another slide) is not mentioned. `core.py`, the same place.
4. A person changes a file by hand; the next request writes the old text over it. The write tools do not notice that the file changed since the model last read it.
5. A wrong figure from a document that was read is passed on, though the right one is in the tool's result.
6. The reply breaks off every time: after 8 calls the half sentence stays as the answer, with no word about it.
7. A reply in the wrong language is asked for again once, then shown without a word; after a deck or workbook turn it is sometimes not asked for again at all.
8. "Change the title and notes of one slide" takes 14 model calls where 3 do the work. With a slow model that is 4 minutes.
9. Seen on the way: a reference number in the request ("(ref 109)") was read as the person's revenue, and the reply ended with "You said revenue 109; report.docx says 4.2 million. I used 4.2 million", under an answer that said 6.8 million (`honesty.py`, conflicts).
