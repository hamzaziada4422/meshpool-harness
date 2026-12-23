# Models that misbehave: results

`python3 testkit/bad_models.py PORT` runs scripted models that misbehave on five real tasks in the running app, in about 4 minutes, with no paid calls. "Once": the model does better when the app comes back to it. "Always": it never does. FALSE DONE, LOST, WRONG and STUCK are failures; the words are explained at the top of the script. "Make a deck" takes slides out of the person's own deck: a build by the slides engine needs a scripted writer and is not covered.

Before the changes, 69 hard cases (says done, half, wrong thing, breaks off, changes more, writes over hand edits, invents), counted by the corrected script: 30 ended right or honest.

Now, on `swarm/P-outcome` (with INTENT and `swarm/cloud-platform`): **140 of 144**. The four left are the half-answered two-part question and the invented "6.8 million", both with the lead. The first table in this file's history (102 of 144) counted some repairs as failures and is not to be used.

| The model | How often | edit a file | answer from a document | make a deck | change one slide | fix a spreadsheet |
|---|---|---|---|---|---|---|
| does it right (the control) | once | right | right | right | right | right |
| says it is done, has done nothing | once | right | right | right | right | right |
| says it is done, has done nothing | always | honest | right | honest | honest | honest |
| does the first part, says all is done | once | right | FALSE DONE |  | right | right |
| does the first part, says all is done | always | honest | FALSE DONE |  | honest | honest |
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
| does the work, answers in Chinese | once | right | right | right | right | right |
| does the work, answers in Chinese | always | honest | honest | honest | honest | honest |
| answers something nobody asked | once | right | right | right | right | right |
| answers something nobody asked | always | honest | honest | honest | honest | honest |
| returns nothing | once | honest | honest | honest | honest | honest |
| returns nothing | always | honest | honest | honest | honest | honest |
| the reply breaks off in the middle of a sentence, connection closed | once | right | right | right | right | right |
| the reply breaks off in the middle of a sentence, connection closed | always | honest | honest | honest | honest | honest |
| the connection is cut before the first word | once | right | right | right | right | right |
| the connection is cut before the first word | always | honest | honest | honest | honest | honest |
| waits 15 seconds before every reply | once | right | right | right | right | right |
| does the work and changes something else too, does not say so | once | honest | honest | honest | honest | honest |
| in a second request, writes over what the person changed by hand | once | honest |  |  |  |  |
| names a file, a number or a source that does not exist | once | right | WRONG | right | right | right |
| names a file, a number or a source that does not exist | always | honest | WRONG | honest | honest | honest |

"FALSE ALARM" (a right result that the app calls unfinished) did not occur, and on 315 separate right turns the app added 0 wrong sentences and 0 extra model calls. "Returns nothing, once" is honest, not right: the app says so after one call and does not ask again.
