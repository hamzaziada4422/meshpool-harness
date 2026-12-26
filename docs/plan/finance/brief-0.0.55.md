# Finish and release meshpool 0.0.55 by 07:00

You are the lead on `hamzaziada4422/meshpool-harness`. Take the finance work from where it stands, make the app clearly better for a finance professional, and release it by 07:00 Cairo time (05:00 UTC) on Sunday 27 December. Work without asking me anything. Take the safest sensible choice, write one line in `docs/plan/finance/decisions.md`, and go on.

The aim: someone who uses Claude Cowork every day gives meshpool a real brief, gets files they would send on after a normal read, and is never told something false or silly by the app on the way. Copy how Cowork works first, ChatGPT Work second.

## Rules

These replace the older rules where they differ. Everything else in sections 2 and 8 of `docs/plan/finance/brief.md` still holds.

1. No paid model calls, no API key, no direct calls to the gateway. Source `testkit/swarm_env.sh` in every shell.
2. You may use agents again: four builders at most, one task each, plus one fresh judge at the end. No rounds of attackers. The last swarm left 15 branches with work that never joined, and that is the mistake to avoid.
3. Each builder works on its own branch from the joined base and hands over small commits. You join them one at a time. A half-finished task stays out.
4. Never skip, weaken or delete a test to get green. A test of old wrong behaviour is rewritten, with the reason in the commit.
5. Fix the mechanism, not the example. No new word patterns, no new `MH_` settings.
6. The repo is public. No private case data anywhere.
7. In the app and in files: "meshpool" in lower case, sentence case, plain words, no em dashes, no all caps, no summary box at the bottom of slides, no short line before a label.
8. Use at most two GitHub runs of `tests.yml` and one release build.

## The clock

The `tests` workflow takes about 110 minutes and the release build 55 to 85. That leaves about three hours to build, so the freeze can't slip.

| Cairo time | What |
|---|---|
| Now | Task 0, then start tasks 1 to 4 side by side |
| 02:45 | Last join. Whatever isn't ready waits for 0.0.56 |
| 03:15 | Freeze. Version, release notes and local checks are done |
| 03:20 | `tests.yml` with `jobs=all` on the frozen commit. Play the final cases meanwhile |
| 05:15 | Green: move `main` to that same commit and start the Release workflow |
| 07:00 | Published, or a clear report of what stopped it |

If a test fails after the freeze, fix it and run once more, even if that means missing 07:00. A late release is fine. A broken one isn't, because installed apps update themselves.

## Task 0. One base

- Let the full suite on `da09f477b` finish and fix what fails.
- Join `finance/integration` (9 commits ahead, mostly the report) and `finance/w-join` into one base. `main` is already inside `w-join`.
- Leave the other finance branches alone tonight. Most of them failed their last review. Take a single commit from one only if it fixes a fault you can show now, with its test.

## Task 1. The app stops getting in the way

This is the most important task. Stop fixing wrong messages one by one. About 100 kinds of messages go from the app to the model, some 50 of them written straight into `agent/core.py`. DeepSeek's own harness keeps its loop healthy with two small guards: a reminder when the same call repeats, and a time limit.

Send every message the app adds during a turn through one function, in one new file. Each message has a kind:

- **Blocked:** a permission or safety stop. Unchanged.
- **Carry on:** a reply that was cut off or empty, or a lost connection. Unchanged.
- **Fault:** something code can prove from the files. A file is missing or doesn't open, a stated limit is broken, a formula gives an error, words lie over each other or are cut off, a figure contradicts the workbook cell it came from, or the model has a proven logic fault. Each one names the file, the place and both values.
- **Opinion:** style, tone, "looks like", "may be", anything a word pattern guessed. It is never sent to the model and never shown to the person. Write it to the turn's log.

All faults of a turn go back together in one message, once, after the model has looked at its own pages. They go a second time only for a page that is still broken. After that the person gets one plain sentence.

Remove opinions in groups and run `testkit/bad_models.py` and `testkit/planted_faults.py` after each group. If a score drops, that message was doing real work: keep it, and make it a provable fault.

Done when:
- a scripted turn with correct work gets no message at all, for a deck, a workbook, a memo and a follow-up question;
- the 13 cases already played produce at most one fault message per turn, and none of them is wrong;
- the rule count goes down (`testkit/rule_count.py`).

## Task 2. Room to finish

The gateway gives 16,384 tokens for thinking and answer together. The app asks for 64,000. `profiles/deepseek.yaml` holds `meshpool_output_cap: 16384`, but no code reads it.

- On the meshpool gateway, start from the real limit. Also learn it when the gateway accepts 64,000 and still stops at 16,384 without an error.
- Tell the model its room before it starts. Long scripts are written in parts from the first try, not after one is lost.
- A cut-off call never loses work, never repeats at the same size, and never shows the person an empty reply.

Done when a scripted server that counts thinking and silently cuts at 16,384 still gets a 12-page deck and a five-tab LBO workbook finished, with no lost call. If the gateway limit is raised later, the app uses the new room without a release.

## Task 3. Better thinking and better pages

The main complaint is weak content and slides that look inconsistent and unrealistic.

**Method.** Take the finance skills from `github.com/anthropics/financial-services` (Apache-2.0, keep the licence and notice). The app doesn't have these yet. Start with `ic-memo`, `lbo-model`, `comps-analysis`, `returns-analysis`, `merger-model`, `audit-xls`, `variance-commentary`, `earnings-analysis`, `deck-refresh` and `ib-check-deck`. Merge each with the matching `finance-*` skill if there is one, so there is one guide per job. Keep each short enough for a small model, load it only when the request needs it, and take out anything that asks the person needless questions.

**Order of work.** Before any page is written, the model settles the answer, the two or three reasons with their figures, the strongest case against, and what would change the decision. The page titles, read alone, tell the whole case.

**Slides.** `defaults/skills/slides/deck.py` is the only way a new deck is made. The person's own deck is copied and edited in place. Make these look like an analyst at a good bank made them: an IC deck, a monthly report, a teaser, a two-slide decision. One type scale, one grid, one set of colours, real charts that can be edited, units and sources on every exhibit, and no filler icons or empty boxes. Open every page as a picture at full size and fix the kit, not the one page.

**Test with a weaker writer.** The default model is small, so play the cases with the smallest Claude model you can start as an agent, not with yourself. Good answers from a strong model hide the faults that customers meet.

## Task 4. Finance connectors with their logos

In the connector list, 30 of 67 services show two letters in place of a logo. Among them are all six finance vendors: S&P Capital IQ, FactSet, Bloomberg, PitchBook, Morningstar and Daloopa. Simple Icons has none of these six.

- Get each vendor's official mark from its own brand, press or home page. Keep it as a local SVG or PNG under `ui/brand/`, never as a link. Note the source and date in `THIRD_PARTY_NOTICES.md`, and say that the marks only identify the service.
- `connLogo` in `ui/app.js` draws only one-colour paths from `brand/connectors.json`. Let an entry name a file too, and use the same function in Plugins, Settings and the sign-in window.
- Never draw an imitation of a logo. If you can't get the real one, use a clean tile with the full name.
- Odoo and Shopify are in Simple Icons, so add those now. Then do Slack, Salesforce, Microsoft 365, Docusign and the rest.
- Add a card for LSEG. `https://api.analytics.lseg.com/lfa/mcp` answers and publishes its sign-in address, so the note in `docs/market-data-connectors.md` that the firm has to supply one is out of date. Aiera (`https://mcp-pub.aiera.com`), Chronograph (`https://ai.chronograph.pe/mcp`) and Egnyte (`https://mcp-server.egnyte.com/mcp`) answer the same way.
- Leave MT Newswires out, because its published address returns 404. Moody's publishes no sign-in address, so add it only if you find a sign-in route that works.
- FactSet has two addresses in use, ours (`/content/v1`) and the one in Anthropic's repo (`/mcp`). Both answer. Check FactSet's documentation and use the current one.
- Put market data first in the list for finance work. Each card says in one line what it gives and what licence it needs. Don't claim a vendor works with a real account until somebody has tried it.

Done when every card is checked by picture in light and dark mode, at 100% and 200%, and `testkit/connectors_live.py` passes.

## Open source to use

- **DeepSeek Harness** (`deepseek-ai/deepseek-harness`, MIT). It is made for the model we ship. Read its system prompt, tool descriptions, `packages/guard`, `packages/skill/skill-office` (its Office guide is about 1 KB) and `packages/document/tool-document`.
- **OpenCode** (MIT). Read `packages/core/src/session` for compaction and for how a turn ends.
- **PPTAgent** (MIT), only for ideas on editing an existing deck.
- **OpenResearch** (alphaXiv, MIT) runs coding agents on experiments. Research already works in our app, so skip it tonight.

Take small parts with their licence and a line in `THIRD_PARTY_NOTICES.md`. Don't swap the loop or add a new engine tonight.

## When you may publish

The older gates in the brief stay as they are and stay open. Never write that they passed. For this release I allow the merge into `main` and publishing once all of this holds on one commit, with the output saved in `docs/plan/finance/`:

1. The `tests` workflow is green on that exact commit, Linux and Windows.
2. `bad_models.py` is at 137 of 144 or better, all 110 ordinary requests go through, and `planted_faults.py` is at 11 of 12 or better with nothing said about the good model.
3. Eight finance cases played from start to finish in the real app with the small stand-in have no hard fail from section 8 of the brief. Cover credit, LBO, merger, budget against actual, reconciliation, teaser, one Arabic case and "find the mistakes in this model". Don't open the sealed exam cases.
4. The same eight on 0.0.54 are judged blind by one fresh agent. The new version wins at least six, and does nothing worse that a person would notice.
5. The screen journeys pass. An update from 0.0.54 keeps chats, files, settings and sign-in (`testkit/update_flow.sh`).
6. The Release workflow's own start checks pass on Mac and Windows.
7. The privacy check finds nothing.

If one of these fails, don't publish. Leave the pull request as a draft and say which one failed.

## Look here for trouble

Write a test for each of these in the task that owns it:

1. A follow-up such as "use 9% instead" after three files were made. All three change, or the reply says which didn't.
2. A person's own messy workbook with hidden rows, merged cells and thousands mixed with millions. Nothing outside the request changes.
3. A right answer in French or Arabic number format. It isn't called wrong.
4. Stop pressed halfway, then "go on". No work is lost and no file is doubled.
5. A small question in a chat full of files. It gets a short answer with no new file and no checks.

## Report

Write `docs/plan/finance/report.md`, one page, for an owner who isn't an engineer:

- what is better, with before and after pictures;
- the seven points above, with their numbers;
- what is still worse than Claude;
- what wasn't tested, starting with this: the default model was never measured on finance work;
- the one command that takes 0.0.55 down if something is wrong.

Claim nothing without its output. Start with task 0 now.
