# B8 release-candidate run: the six "stall" events (read-only extraction, no model calls)

Prompt (B8, verbatim from PROMPTS.md). Attachments: Report 1.docx and "AUC MBA Lecture#4 MVP Specs, Product Roadmap and Branding - Refreshed.pptx" (the real AUC template; not copied into this repo).

Here's a list of everything our student association (MADS) ran this year. I need to present to the department on what's working and what we should change next year. Build a short executive deck (6–8 slides) with a clear storyline: lead with the answer, back it with the attendance data, group the events in a way that shows a pattern, and end with recommendations. Use charts where the numbers support it. The attached PowerPoint is just a template: follow its design (colours, fonts, layouts, title style, page furniture), but none of its content. It has nothing to do with MADS.

Run: RC checkout co/rc2 at d995aea3 (contains 1fd0033f and 64534fab), driven through the app UI. Started 13:46:37 UTC, 1783 s (29.7 min), stopped at the cap while the state was still "working". Cost US$1.5308 (record.json); the 267 usage events add up to US$1.478. Output: 6 slides.

## What a "stall" is here
The app prints "No activity for 3 min while waiting on <tool>. It may be stuck." when a chat tool call has shown no event for about 3 minutes. Every tool that waits on the deck job (make_deck, office_job_status, revise_slides) blocks for about 280 s before it returns "still working", so the warning fired once per blocked call, even though the deck job kept going (116 job_stage events). Nothing crashed and no error text, retry or 429 appears in the record.

## The six events (UTC times; run started 13:46:38)
| # | UTC | seconds into run | idle | step | wait text |
|---|---|---|---|---|---|
| 1 | 13:50:10 | 212 | 194 s | make_deck | No activity for 3 min while waiting on mcp__meshpool-office__make_deck. It may be stuck: Stop it, or try again. |
| 2 | 13:54:40 | 482 | 181 s | office_job_status | same text, waiting on office_job_status |
| 3 | 13:59:25 | 767 | 184 s | office_job_status | same |
| 4 | 14:04:10 | 1052 | 187 s | office_job_status | same |
| 5 | 14:08:11 | 1293 | 182 s | revise_slides | same, waiting on revise_slides |
| 6 | 14:12:56 | 1578 | 184 s | office_job_status | same |

Tool calls behind them: make_deck 18 to 298 s; office_job_status 301-581, 583-863, 865-1100; revise_slides 1110-1390; office_job_status 1393-1673 and 1676 to the end. Each blocked about 280 s.

## Why the run took 30 minutes
- First build: make_deck was called at 18 s and the deck was done at about 1100 s (18 min). Within it, the stage stayed at "Deck: starting" from 19 s to 268 s (250 s with one model call in total, none recorded in between). Then the thin path wrote the deck (268 s), the full pipeline took over (facts 309 s, storyline 357 s, two reviewer rounds 371-573 s), then code writing, then drawing and fixing slides until 1091 s.
- The model then called revise_slides on its own (nobody asked) at 1110 s. A second full pass (rewrite, 5 fix rounds, two reviewer rounds) was still running at 1780 s when the cap stopped the run. So one deck cost about 1.6 builds of time.
- I cannot tell from the record why the first 250 s had no activity. It fits waiting for a gateway slot (the Meshpool key has a 16-slot pool shared by every process on this Mac), but no log proves it.

## Other Meshpool work on this Mac during the run (UTC)
- B8 on v0.0.29: same driver started it at 13:42:11, 1698 s long, so it overlapped about 13:46 to about 14:10. Same test, same DeepSeek key.
- My MADS template runs ds5 (about 13:47 to 13:55), ds6 (about 13:57 to 14:06) and an attempt on d66ad6c0 (14:08:04 to 14:17:14, exact). These ran on the same gateway key. Times for ds5 and ds6 are from commit times minus run lengths.
- soak-0029 (pid 54914): a mock LLM server on a local port, idle; it makes no gateway calls.
- The DCF bench queue had finished at 10:11 local.
So 2 to 3 DeepSeek jobs were running at once on the same key during all six events. I did not measure the slot state, so I cannot say how much this slowed it.

## Models used
All 267 usage events are deepseek-v4.1-flash (source "chat"); 10 chat model calls, the rest are the deck job. No other model. Full numbers in usage.json.

## Slides (render/): findings from viewing the six PNGs
On the real AUC template the deck keeps the template's header, footer, green accents and AUC logo, but: no cover slide (slide 1 is an agenda-style page with a cut-off title "so next year we"); no closing slide; white text on light green on slides 3, 4 and 5 (unreadable); slide 2 has empty areas next to the numbers; the slide 4 title says "three events ran at or above capacity" while the list shows two; slide 6 title is on a template chevron layout but 3 of 5 steps carry long text. The deliverable .pptx is not copied here (it is built from the template); PNGs and PDF are.

Not included: app.log (it holds a private access link). transcript_trimmed.json.gz has tool outputs cut to 300 characters.
