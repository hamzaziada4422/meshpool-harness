# Decks from the desktop app at the reference standard

Goal: a deck asked for in the desktop app, in the user's own words, reads like the reference decks (the BCG
inclusion deck, the Adabiya information memorandum, the CoorB strategy paper): one finding per slide, specific
evidence that is new on every slide, a clear implication, nothing made up and nothing that reads as machine
written. Editing a deck through the chat ("slide 4 should be a benchmark table", "cut the agenda") works first
time and leaves the rest of the deck alone. Every claim is checked by driving the real desktop app, not by calling
the engine directly.

## Where we are (evidence, 6 December)

Four decks asked for through the real app path (the agent, make_deck, the slides engine), plus the user's cohort
report:

| Deck | What went wrong |
|---|---|
| Cohort report (user) | Subtitle says every seat signed in, the tile says 94% (16 of 17). "13 drew nothing, so $273.88 is left" is wrong ($260 is theirs). Spin ("a full runway") instead of the finding (13 of 15 never activated). Half the slide is 15 names with "1 seat". Random icons. No "so what". |
| Bank digital lending | The chat agent invented the whole financial case (EGP 1.2bn book, 24% yield, EGP 220m build, break-even month 22) and the deck printed it as "management assumptions". Value Line Inc's SEC filings were pulled in for ValU. |
| Saudi cold chain | About six facts stretched over 14 slides: the same market-size chart three times, 4.12% on six slides. Agility Robotics' SEC filings pulled in for Agility. No economics, no deal multiples, no named targets. |
| Retail lender update | Revenue 820 to 1,690 on three slides, leverage 1.4x on four. Missed what an analyst would lead with: store sales per store fell from about EGP 18.8m to 14.5m while online rose from EGP 33m to 355m. US "median EBITDA margin" from a calculator site added as a benchmark. |
| Test deck from a full brief (m16) | Acceptable, because the brief carried the facts. The app does not give the engine a brief like that. |

Root causes, in order of damage:
1. Inputs are wrong or invented (US namesakes from SEC, figures the agent made up, irrelevant web "benchmarks").
2. Too little evidence, so the deck repeats itself instead of getting shorter or researching more.
3. No analysis step: the engine restates the numbers it was given instead of deriving the findings in them.
4. Checks pass decks that contradict themselves, spin, or draw a "so" that does not follow.
5. Layout choice ignores information value (name lists, repeated tiles, decorative icons).

Fixed so far (on the branch, tested): SEC and US-quote lookups only for US-listed companies; make_deck refuses a
request whose assumption-labelled figures the user never gave and tells the agent to ask; the agent's rules forbid
making up the user's figures.

## The auto-review loop through the desktop app

This is what proves each change, and it runs before every release.

1. The app under test is the real one: the packaged Linux build of the release candidate (the same code as the
   Windows and Mac apps), started with its own data folder and the meshpool key, model deepseek-v4.1-flash. Where
   the user's Windows computer is attached through Remote Control, the same run also goes there.
2. A driver (Playwright on the app's own window) does what a user does: new chat, types the request, attaches the
   file, answers the brief questions the app asks, waits for the result card, opens the deck viewer, downloads the
   pptx. No engine function is called directly.
3. Scenario bank, 20 requests in plain user wording, kept in testkit/decks/scenarios.json:
   - 6 with no files (a market, a board decision, a strategy question, an IC paper, a pitch, a one-slide update);
   - 6 with the user's data (an Excel P&L, a CSV of usage like the cohort report, a PDF report, an Arabic statement);
   - 4 edits on a deck the run just made ("make slide 3 a benchmark table", "too wordy, cut by a third", "add a
     slide on risks", "use our master");
   - 4 traps: a request that needs figures the user did not give, a private company with a US namesake, a thin
     topic with little public data, a deck the user wants in 3 slides.
4. Review of every deck, three layers:
   - deterministic checks (below), run on the downloaded pptx;
   - a sceptical-partner read of the text with the facts and sources, by the model the app uses;
   - a visual review of every rendered page next to the nearest reference pages, scored on the rubric below. In
     development this is me reading the pages; the in-app reviewer gets the same rubric.
5. Every finding becomes either a code fix with a test, or an edit request typed into the same chat, so the edit
   path is exercised on real faults. A fix is kept only if the same scenario, rerun through the app, scores higher
   and no other scenario drops.
6. Release gate: all 20 scenarios at or above the bar, zero invented figures, zero self-contradictions, zero
   repeated headline figures; the scores and the decks of each run are kept so a regression shows.

Rubric (each slide 0 to 2, deck passes at 85% with no zero on rows 1 to 3):
1. Truth: every figure traces to the user's words, their files or a cited source; nothing contradicts another slide.
2. Logic: the title is a finding; the body proves it; every "so", "because" and comparison holds.
3. New evidence: the slide adds a figure, a benchmark or a case the deck has not used.
4. So what: the slide says what it means for this audience's decision.
5. Craft: a layout that fits the content (framework, benchmark table, bridge, matrix, roadmap, map), no filler, no
   decorative icons, no orphan space, consistent numbers and units.
6. Voice: reads like the reference decks, none of the machine tells listed under W3.

## Work streams

### W1. Inputs that are true (week 1)
- Done: US-listing filter for SEC and quotes; refusal of invented user figures; agent rule.
- Benchmarks must match geography and sector, or be labelled as the nearest available with its scope; generic
  "how to calculate EBITDA" pages are never a source.
- Ask early, in the app: when the request needs material only the user has (their plan, their budget), the brief
  questions ask for it in one card, with "build without it" as a choice that leaves a clearly marked gap.

### W2. Enough evidence, or a shorter deck (week 1 to 2)
- Research per storyline section, not per company: for each section, the questions a partner would ask (market
  economics, deal multiples, named players and their numbers, regulation, two or three international cases).
- Evidence budget: the slide count follows the evidence. A headline figure leads one slide only; the same chart data
  never appears twice; a section without new evidence merges or goes.

### W3. Analysis before writing (week 2)
- An analyst step on any table the user gives or research returns: growth, mix, per unit (per store, per customer,
  per seat), margins, concentration, what moved against the trend. Each derived figure is a fact with its formula.
- The storyline is an issue tree: the decision, three to five supporting findings, each with its evidence and its
  implication; negatives and risks are findings too, never spun.
- Machine tells removed in the writer and caught by a check: precision beyond what matters (4.12%, 46.35%),
  "unlock", "robust", "leverage" as a verb, three symmetric bullets of equal length, restating the title in the
  body, every slide ending with "so the case holds".

### W4. Layouts with information value (week 2 to 3)
- The reference archetypes as first-class layouts: barriers to levers to impact grid; benchmark table with
  country, model and impact; scoring matrix with weights; roadmap with must-win battles; risk heat map with
  mitigations; map with priority regions; sources and uses; bridge.
- Low-information patterns refused: a list where most rows share one value ("1 seat" x14), the same tile on two
  slides, an icon that does not match its label (icons only from a matched set, otherwise none).

### W5. Checks that catch what the user caught (week 1, then ongoing)
- Contradiction check: absolutes ("every", "all", "none", "only") against the figures on the same slide and deck.
- Arithmetic of every "so": the parts named must add to the total claimed.
- Repetition check across the deck: headline figures, chart series, sentences.
- Spin check: a title that frames a shortfall as a positive is sent back with the plain finding.

### W6. Editing that works (week 3)
- revise_slides and add_slides driven from the chat in the loop's edit scenarios: the slide asked for changes, the
  others stay byte-identical except numbering; the fix passes the same checks; Undo restores.
- The app's "Other ways to show this" choices drawn from the archetypes in W4.

## Milestones

| When | Done means |
|---|---|
| Week 1 | Loop runs the 20 scenarios through the app and writes a scored report; W1 and W5 in; no invented figures, no namesakes, no contradictions in any scenario. |
| Week 2 | W2 and W3 in; no repeated headline figures; the retail and cohort scenarios lead with the derived findings. |
| Week 3 | W4 and W6 in; every scenario at 85% or more; edits pass first time in 4 of 4. Release. |

Each week ends with the decks themselves sent to the owner, side by side with the reference pages, before anything
is released.

## Limits to be honest about
- The app runs on deepseek-v4.1-flash; the loop shows what that model can reach with better inputs, analysis and
  checks. If the bar is not met on some scenarios, the report says which and why.
- Web research from this sandbox is partly blocked (some sites unreachable); research-heavy scenarios are also run
  on the owner's computer when it is attached.
- A deck takes 5 to 15 minutes and about $0.30 to $0.60 per build; a full loop of 20 is about 2 to 4 hours and
  under $15.
