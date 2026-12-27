# meshpool 0.0.55: not released

27 December 2026. 0.0.55 is not published. Nothing went to `main`, and installed apps stay on 0.0.53. Two of the eight finance cases came out with a wrong figure, and in one of those 0.0.54 did better. The work is in a [draft pull request](https://github.com/hamzaziada4422/meshpool-harness/pull/133).

## What is better

One judge who didn't know which version was which preferred the new version in seven of eight cases. The average mark went from 4.9 to 7.9 out of 10. A small stand-in model did the work on both versions.

![Slides from 0.0.54 on the left, from tonight's version on the right](release-0.0.55/slides_before_after.jpg)

![The teaser from 0.0.54, then tonight's in English and Arabic](release-0.0.55/teaser_before_after.jpg)

- Limits hold: two pages stay two pages, "cut the deck to 3" gives a cover and three slides. 0.0.54 went over in both.
- A slide says its point in the title and shows the reason beside the chart. 0.0.54 put slides from another deal, in dollars, into a deck in kronor.
- A request made later in the chat reaches the file. 0.0.54 said that a line was on the slide when it wasn't.
- The app no longer says that formulas weren't calculated or that a model is missing when neither is true.

## The seven conditions, on commit 5dd6bfe9b

| | Result |
|---|---|
| 1. Tests on GitHub, Linux and Windows | **Not met.** The one run used so far was on an earlier commit ([run](https://github.com/hamzaziada4422/meshpool-harness/actions/runs/52038795123)). Windows passed, all three Linux jobs failed: 2 tests with Python 3.12 and 3.11, 3 with 3.10, and 23,226 or more passed in each. Both faults behind them were real and are repaired, see below. The second run is saved for the next version |
| 2. Bad models, ordinary requests, planted faults | Met: 137 of 144, 355 tests with all 110 requests through, 11 of 12 with nothing said about the good model |
| 3. Eight cases, no hard fail | **Not met.** Arabic credit file: cash read from a photo as 32,905, it is 33,905. Reconciliation: 21 missing refunds found, there are 23, so EUR 138.70 is left out of the journals |
| 4. Better than 0.0.54, worse in nothing | **Not met.** Seven wins, but the reconciliation is worse (6 against 8) |
| 5. Screen, and update from 0.0.54 | **Not met on this commit.** Update met, 12 of 12. Fifteen of the sixteen screen parts pass, with all 498 scrolling checks in both Chromium and Safari's engine. The overlap check passed 367 of 370: in a small window the Memory page cut off where a memory came from |
| 6. The release's own start checks | Not run, because nothing was released |
| 7. Private data | Nothing found, but the list of private words is empty, so this proves little |

The outputs are in [release-0.0.55](release-0.0.55). The older gates in the brief are still open.

This was the fourth version frozen tonight. The Arabic case failed on three of the four, and the budget case had a weak full-year figure on the third. I stopped there and did not repeat the case until it passed.

Smaller mistakes in the cases that did not fail: a stress row in the credit model is labelled 10% and uses 5%, the loan came out at EUR 16.1m where the key says 16.2m, the model review named two wrong cells and corrected them later, and it was given in the chat and not as a page.

## Repaired after that

- A formula with `#REF!` in it was reported as `#NAME?`, which isn't what Excel shows. This and the next one were found by the tests on GitHub.
- A message sent right as a job finished could show "Working on 3 files" again, though nothing was being made.
- The warning about a doubtful figure in a photo was written and never shown. It is shown now.
- An item is "late" only when the books show that such items come late.
- Figures without a number format, such as 1.07773015600891, are pointed out while the workbook is made.
- On the Memory page in a small window, you can read where a memory applies and where it came from; beside a long project name the last word still ends in dots. The whole overlap check then passes, 370 of 370.
- A summary box at the bottom of any column of a slide is refused, not only a full-width one.

## What is still worse than Claude

- The default model is weaker, and that matters more than the app around it.
- Photographed pages in Arabic: one unclear digit can still end up in the file. The Mac app has no text reader for photos at all.
- Scripts run on the computer itself. Cowork runs them in a closed machine that sees only the chosen folder.
- One connector, Pipedream, didn't answer when tried. LSEG and PitchBook need a client ID of your own.

## What wasn't tested

- **The default model was never measured on finance work.** All of the above is a stand-in model.
- The twelve sealed exam cases.
- The app on a real Mac. No connector was tried with a real account.
- Whether the repairs to the finance work above help in a whole case, and the repairs from GitHub on GitHub itself.
- The Arabic case is not a fair surprise any more: it was used many times while fixing.

## Next, and how to take a release down

The next version needs all eight cases again, once, then the second GitHub run, then the release. If 0.0.55 is published later and something is wrong, this takes it down. Apps that already have it keep it:

```bash
gh release edit v0.0.55 --repo hamzaziada4422/meshpool-harness --prerelease
```
