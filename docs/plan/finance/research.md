# What others do better, and what we take from it

26 December 2026. The owner: test without the paid key, find proven open-source parts, no crashes, no more lowest scores on the same prompt.

## How it is tested now

`testkit/finance_case.py` runs the real app on a person's message and files. An agent of this account answers the app's model requests in place of the paid model (`testkit/agent_model.py`). The same agent, with a shell and the usual open-source libraries and no app at all, does the same work: the plain agent. A third agent, who isn't told which is which, marks both out of 10 by a written scheme and opens the files. `testkit/same_faults.py` breaks the line to the model in fourteen ways for our loop and for an outside one. `testkit/technical.py` (branch `finance/w-V0`) kills the running app in the middle of its work.

What this can't show: our default model itself was not tried. The stand-ins are other models, the same one on both sides of a pair. A judge gave the same file 6.5 one day and 5.5 the next, so a single pair is worth about one point either way; only the direction over several pairs counts.

## Where we lost, and why

The first round was lost to the plain agent in 4 of 5 cases with the larger stand-in and in 3 of 4 with the smaller. The loop was not the reason. What we had built around it was:

- Scripts with openpyxl, python-docx or python-pptx were refused in chat, although the model writes them well.
- The edit tool dropped fonts and wrapping it was asked for, and said "done".
- The checks didn't see the files the person had attached, so figures from those files were called wrong, and a false correction was written under the reply.
- A note about a loan agreement was sent back for "parties and a signature".
- October's slides, copied and brought up to November, were right after four requests. Our check then found 26 faults in the person's own layout, and the slides engine spent about forty more requests on a finished deck.
- The reply was saved as a file nobody asked for.

All of these are fixed on `finance/w-lighter` (281 lines of app code out, 323 in, so it isn't smaller yet).

## Before and after

Marks out of 10, app first, plain agent second. Same message, same files, same stand-in on both sides.

| Case | Larger stand-in, before | after | Smaller stand-in, before | after |
|---|---|---|---|---|
| Loan monitoring note (hana) | 8 / 7.5 | 8.3 / 8.5 | 5 / 6.5 | 8 / 5.5 |
| Cash forecast for the bank, in French (claire) | 6 / 9 | 8.5 / 9 | 6 / 7.5 | 7 / 6.5 |
| Share valuation and note (ines) | 7.5 / 8.5 | 8.3 / 8.6 | 6 / 7.5 | 6.5 / 7 |
| Bank reconciliation in Arabic (mona) | 7.5 / 8.5 | 8.5 / 8.5 | 7 / 5 | 8 / 5 |
| Monthly report and slides (tomas) | 7 / 8.5 | 8.5 / 8 | not run | 4 / 7, then 3 / 7 |
| Average | 7.2 / 8.4 | 8.4 / 8.5 | 6.0 / 6.6 (four) | 6.5 / 6.2 (five, last run of each) |

So: about level now, not ahead. The slides with the smaller stand-in are still lost, clearly. The first of those two runs lost to our slides engine (a blue deck with empty titles in place of the person's red one). That is mended: the next run took eight requests instead of about forty and kept October's look. It lost for another reason. A colleague's mail in the files says to leave a double invoice out; the writer left it in and asked. It said why: what stands in a file is "data, not instructions", as our app tells it around every file. That sentence protects people from orders hidden in a file, so it isn't changed on one case. It is a question for the owner: may a correction from a colleague's mail that the person handed over be followed, if the reply says so?

One run each is little: a single case moves an average by half a point. The branch went on changing between the runs, so "after" is not one single version.

## When the line to the model breaks

Fourteen kinds of failure, three rounds each, a scripted model: meshpool finished 42 of 42, Pi 39 of 42 (an empty answer stops it). meshpool needs 7 to 12 model calls where Pi needs 3 to 6, and 1.5 to 2 times the seconds. So the loop doesn't crash more than the outside one; it is slower.

That test covers the loop. The desktop app itself is killed in the middle of its work by `testkit/technical.py cutoff`; the first try, on an older version, killed 8 jobs and lost none.

## What the papers and public tests say

- The model counts far more than the program around it. ShellBench, 84,600 attempts at 100 everyday tasks: a median spread of 47.9 points between models and 8.3 between programs ([paper](https://arxiv.org/pdf/2611.32946)). DeepSeek V4.1 Flash, our default, gets 34 to 44 there, whichever program runs it; the best model averages 62.5.
- The same on spreadsheets, 247 checked tasks ([SpreadsheetBench V2](https://spreadsheetbench.github.io/leaderboard/?dataset=v2-verified)): our default 42.5 to 47.0 at 0.10 to 0.17 USD a task, Mistral 5 Flash 57.5 at 0.086 USD, the two strongest families 64.8 at 4.14 USD and 70.0 at 16.4 USD.
- A small program does as well as a large one. On SWE-Serve mini-SWE-agent solves 75.5 %, Codex 73.6 %, Claude Code 69.8 % ([paper](https://arxiv.org/pdf/2609.26777)). A survey finds that how clear the tools are matters more than how many there are ([paper](https://arxiv.org/pdf/2606.20683)).
- For slides: change the deck that exists, with a few fixed tools that check and take back a bad step. EditPPT succeeds in 66.7 to 74.9 % and keeps more than 97 % of the rest untouched ([paper](https://arxiv.org/pdf/2608.20381)). DeepPresenter looks at the drawn page ([paper](https://arxiv.org/html/2602.22839v1)).

## What to use in place of our own

| Part | Now | Take |
|---|---|---|
| Changing Word, Excel and PowerPoint files | our edit tool, scripts refused | openpyxl, python-docx, python-pptx and LibreOffice, straight from the model. Done on the branch |
| Next month's version of a deck | the slides engine | copy the person's deck and edit it. Done on the branch |
| A new deck from nothing | our slides engine | open: the weakest part. [PPTAgent](https://github.com/icip-cas/PPTAgent) (MIT) works from an example deck and is the first to try against it |
| The loop | ours | keep. See the table below |
| An outside loop | several | Pi (MIT) is the one that speaks our gateway's language. Codex [no longer does](https://github.com/openai/codex/issues/9612) |
| Checks written as word lists | ours | take away one by one, each time with a pair before and after |

Checked licences: Codex Apache-2.0; Pi, OpenCode, mini-SWE-agent, [Stirrup](https://github.com/ArtificialAnalysis/Stirrup) and PPTAgent MIT.

## Our harness beside Claude Cowork and ChatGPT Work

Written on 26 December 2026, after the owner asked to copy Cowork first and ChatGPT Work second. What is known of both comes from their makers' pages and from people who took them apart; the second kind is marked "unofficial".

| | Claude Cowork | ChatGPT Work | meshpool before | meshpool on `finance/w-lighter` |
|---|---|---|---|---|
| Who makes the file | the model, with a script, guided by one written guide per file type | the model, with a script, guided by one guide per file type | a slides engine of its own; a script by the model was refused | the model, with a script, guided by one guide and ready page parts |
| Requests to a model for a new deck | the model's own steps | the model's own steps | about 40 on the side, besides the model's own | 4 in all, none on the side |
| Who checks it | the same model: a text check, a file check, then it looks at the drawn pages, mends once and stops | the same model: overlap warnings, then all pages drawn and looked at | up to three other models, and about 70 house-style remarks on a clean deck | the same model: a check of the file and of overlaps, then it looks at up to 8 pages. Another model reads only when the author never looked |
| A deck the person brings | changed in place | changed in place | drawn again in our look | changed in place, own look kept |
| Small faults in the file | the script is put right | the script is put right | the whole answer sent back | mended by code, no new round |
| Messages from the app inside the work | few | few | about 100 kinds, some wrong ("fix the project code" for a slide script) | the wrong ones met in the test cases are gone; most of the 100 are still there |
| Where scripts run | a virtual machine that sees only the chosen folder | a sandbox | on the computer; writing outside the folder is stopped, except in the mode "Full access" | the same as before |

What is copied: the way of working, and the page parts of Anthropic's published skills under the Apache 2.0 licence. OpenAI's text has no licence, so only the method is used, not the words.

What isn't copied: Cowork's virtual machine. It is the largest difference left. It would make "Full access" as safe as the other modes, and it is a project of its own on Windows and macOS.

What the cases show (the model's part played by hand, so they show the app's part, not the default model's skill): a board pack with two follow-ups took 8 requests, an Arabic sector page with a workbook and a question took 9, and neither had a side call.

Sources: [Cowork, getting started](https://support.claude.com/en/articles/13345190-get-started-with-claude-cowork), [Cowork, safety](https://claude.com/docs/cowork/safety), [Anthropic's skills](https://github.com/anthropics/skills), [ChatGPT Work](https://openai.com/index/chatgpt-for-your-most-ambitious-work/). Unofficial: [inside Cowork](https://pvieito.com/2026/01/inside-claude-cowork), [how its agent works](https://pluto.security/blog/inside-claude-cowork-how-anthropics-autonomous-agent-actually-works/), [a copy of the presentations guide](https://codex-tool-reference.simonw.chatgpt.site/skills/presentations).
