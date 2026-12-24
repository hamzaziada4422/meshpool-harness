# What changed, 23 and 24 December 2026

This was planned as twelve hours with a large team of agents. On the morning of the 24th the owner asked for much lower token use and an earlier launch, so a large part of the planned work was stopped and is saved on branches for the next release. Five of the bugs in the brief are still open in whole or in part. The two serious ones (B1 and B2) are fixed.

## What a user can do now that they could not do before

- Work without being stopped. A new installation starts in Skip permissions. It asks before real destruction (a database, a whole folder elsewhere, a disk, cloud resources, uncommitted work) and before something private is sent out of the computer. Deleting one file in the folder does not ask; Undo brings it back. meshpool never writes a message as the person, and a real question always goes to the person, in every mode. A saved choice or a company policy still wins.
- Use a new interface: the chat list on the left like other assistants, a Home page with example decks, one set of buttons and icons, new question cards, one simple search over chats and code. The work log, the calendar and the icon tiles are gone.
- Bring any PowerPoint file and change it slide by slide. This was the 77-step chat that ended with no file.
- Ask for the usual follow-ups on a finished deck in their own words ("less text", "add my logo"), in English and Arabic.
- Copy a reply into Word, Outlook or Google Docs with its formatting.
- Speak to meshpool and have replies read aloud, open a small quick window with a shortcut, make pictures in a chat, search by meaning, and connect more services. No real microphone, desktop shortcut or outside account was tried.
- Get correct figures from the deck engine more often: growth rates run over the real years, and a unit is written once.

## The bugs in section 6 of the brief

| Bug | Now | Test, or what is left |
|---|---|---|
| B1 finished files moved to a hidden folder | fixed | `test_nothing_lost_0053`: what the reply names, an archive, and what another kept file uses always stay. Of the 31 asks in appendix B, 30 failed before and none does now. The 100 new asks written by someone else were not made |
| B2 files without a card (code files and others) | fixed | same test; a calendar invite, a script, a notebook and other kinds have a card with a plain name |
| B3 the third next step refused after a deck | fixed | `test_after_the_file_is_built_0052` |
| B4 a chat named after a file | fixed | `test_chat_title_from_ask` |
| B5 a website of several files in the preview | fixed | `test_preview_site_b5` and three more: the page opens with its styles, pictures and links, and gets no private file |
| B6 editing a deck the person brings | fixed | `test_slide_edits_b6` |
| B7 follow-ups on a deck not understood | fixed | `test_deck_state_followup` |
| B8 lists, footnotes and maths drawn wrong in replies | fixed | `test_markdown_0052`, `test_markdown_off_0052` |
| B9 copy gives raw Markdown | fixed | `test_ui_copy_reply_0052` and two more |
| D1 wrong growth rates | fixed | `test_growth_rates_0053` |
| D2 a table turned into a wrong chart | fixed | `test_table_or_chart` |
| D3 an added line contradicts the slide | partly | an average that contradicts a stated one is left out (`test_growth_rates_0053`); difference arrows and brackets are not checked against the title |
| D4 the unit printed twice | fixed | `test_unit_said_once_0053` |
| D5 green, amber and red drawn in other colours | fixed | `test_status_colours_d5` and three more |
| D6 the checker fails the engine's own layouts | open | `swarm/D6D7`, unfinished |
| D7 a check that did not run reported as failed | open | same branch |
| T1 two failing browser tests | fixed | `test_browser_bundled_chromium` |
| T2 rules that refuse good commands | partly | "Not run" refusals went from 52 to 50, settings from 552 to 546; the rest is on `swarm/T2A` |
| T3 zip and rename ask every time without a sandbox | open in Ask mode | `swarm/T3`; it does not arise in Skip permissions |

## Tests

Full suite on the joined code, 24 December, on Linux: 22,116 passed, 47 skipped, none failed, one error, in 67 minutes. The error came from the tests' own clean-up, which waited for a thread that had not started yet; the test it followed had passed. The clean-up is repaired, and the files that lean on it most were run again. The app's code did not change after that run. A second full run on Python 3.10 gave 22,123 passed, 46 skipped and one failure, in a test's own simulation of a locked file, repaired since. The full suite runs once more, on Linux and Windows, on the release commit before anything is published.

The first full run that day had 54 failures; `decisions.md` says what they were.

These tests ran on Linux with a scripted model. Windows was only simulated and no Mac was reachable. What was tried with a real model is under "Usability" below.

## Usability, 24 December

The owner asked that the test be how good the app is to use. Small models that see the screen and click used the real app with the real default model, as clients would. Six people: four on the version of midday, two on the version with those faults repaired. Every deck and document they made was opened and every page looked at.

Second round, marks given by the test users:

| Task | Mark | Time | What they met |
|---|---|---|---|
| A letter to a landlord | 6/10 | 0.6 min | the title in large type above the date; dates and names nobody gave |
| A memo to staff | 5/10 | 5.6 min | written twice, because the second reader did not see a table where it stood |
| Change a date throughout | 7/10 | 0.4 min | all weekdays right; one sentence added |
| A budget in Excel | 3/10 | 2 min | totals right; both charts lay over three filled columns |
| "Make slide 3 lighter" in their own deck | 3/10 | 9 min | the slide came out well, but the chat then stayed on "Working" for ever and Stop did nothing |

Nobody saw a permission question, a message in their own name, or overlapping text on a slide. What they met was repaired, and three more rounds followed with the 5 USD the owner added. Each round used the code with the faults of the round before repaired, and each person was new to the app.

| Round | Task | Mark | Time |
|---|---|---|---|
| Third | A letter | 5/10 | |
| | A memo | 5/10 | |
| | A budget in Excel | 3/10 | |
| | A new deck | 2/10 | 21 min |
| | A board deck from their own files | 3/10 | 23 min |
| | "Make this slide lighter" | 3/10 | 6 min |
| | Switching the app to Arabic | 4/10 | |
| Fourth | "Make this slide lighter" | 7/10 | 0.5 min |
| | A budget in Excel | 4/10 | 4.6 min |
| | A memo | 7/10 | 3.2 min |
| | Switching the app to Arabic | 7/10 | |
| | An Arabic deck | 2/10 | 12 min |
| Fifth | Switching the app to Arabic | 5/10 | |
| | An Arabic deck | 1/10 | 12 min |
| Sixth | Switching the app to Arabic | 7/10 | |
| | An Arabic deck | 2/10 | 10 min |

A last check followed on the joined code, done by the leading session itself and not by a new person, so it has no mark. A one-page memo took 35 seconds and half a cent; every fact was right and the reply named its two assumptions. The same Arabic deck took 7 minutes: three slides, every figure true, nothing overlapping. It still had two faults: the comparison chart its brief asked for was not there, because the brief named the slides in one sentence and not in a list, and the sites stood on the slides by their codes without their names. Both are repaired, the first with tests; neither repair was tried with a real model, because the money for live calls was used up. The check also showed that every deck's record said its reviewers did not answer, when that review has been off on purpose since 0.0.33; it no longer says so.

The times are longer than a user would see: all requests went through one guarded door that lets one model call through at a time, and the computer was running tests beside some of them. What each round met, and what was done about it, is in the tests named `test_third_users_0053` and `test_arabic_deck_users_0053`.

## What does not exist

The brief asked for before and after pictures of twelve slides with judges' scores. The deck tournament was never run, so there are no scores and no such pictures, and nothing here shows that the decks look better than before. Pictures of the old interface are in `docs/plan/look/before`.

## What is still worse than Claude or ChatGPT

- Speed and cost of files. With the default model a memo took 18 calls, a letter 12, a workbook 26 and a report 45 before these changes. With the scripted model a memo and a letter now take 3 calls each, a workbook 7 and a deck 28. With the real model only the memo was tried again: 35 seconds.
- Decks. No deck in the live rounds got more than 3 out of 10 from a test user. The last one was better, but nobody new marked it, and a client should read a deck before sending it.
- Weak models. In 69 hard cases with a badly behaving model, 30 ended right or honest; the work that brings this to 65 is not in this version.
- A reply is not yet checked against the figures in the file.
- Letters and contracts were checked in LibreOffice only, not in Word.

## Risks in this version

- A shell step can ruin a text file saved in an old Arabic encoding, and Undo does not bring it back outside the chat's folder.
- In Skip permissions, the question before something private leaves does not cover email and connector sends. Outside agents (Codex, Claude Code and others) ask only when a file is sent, not when an address carries what was read.
- Merging G1 on the 23rd broke two size-limit tests. They were repaired later the same run.
- `docs/plan/look` adds about 20 MB of pictures to the repository.

## What needs the owner

1. A check on a real Mac and a real Windows computer (`testkit/device_check.py`; Mac tests are on `swarm/mac-tests`), including the quick window and the microphone.
2. Signing certificates and the sign-in clients for connectors (`OWNER_ACTIONS.md`).
3. The gateway bill for 23 and 24 December, to compare with the figure below. The gateway did not let the run read its own usage.

## What it used

- Live model calls: 14.45 USD counted at the high end, with a limit of 10 USD and then 5 more, of which the guard allowed 14.47. By the prices the app uses the true amount is about 40% of that; the gateway bill has the exact figure. The record of every call is `docs/plan/look/live_calls.jsonl`.
- In the leading session: 281 agents and 12.5 million tokens written (1.9 billion read again from the cache). The four other sessions are not in this count.
- No GitHub Actions run was started from the branches of this work before the pull request into `main`. The run on `main` for 0.0.52 failed on one test that counted another test's sleep; that test is repaired here.

## Next release

Checks of replies against files, exact edits, showing changes for review, understanding what is meant with weak models, D6, D7, T2 and T3, and the rest of Settings in Arabic. Each is on its own `swarm/` branch with tests and open findings.
