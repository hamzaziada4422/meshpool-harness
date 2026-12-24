# Board, look and quality

Only the lead edits this page. If the session restarts: read this, `decisions.md` and `agents.md`, run the setup in `../swarm/handover/README.md`, and go on from here.

## Now

Wave 2: every screen drawn in the chosen direction (`direction.md`) and reviewed; Q1, Q2 and Q3 built. Live "after" runs only once those three are merged (`decisions.md`).

| Id | Item | State | Commit |
|---|---|---|---|
| PROFILE, SHOTS | `testkit/look_profile.py`, `look_shots.js`, 445 pictures in `before/` | merged | 60ed1b5f |
| LIVE | `testkit/live_run.py`, cap 10 USD | merged; "before" done: 29 runs, 28 finished, counted 5.69 USD | b51842ae2 |
| MEASURE | `testkit/ask_budget.py`, checked by R0 and corrected | done | 8c766947 |
| ASKSET | 120 of 300 asks, see decisions | finishing | |
| DIR A, B, C | three directions | done | boards/dir-* |
| PANEL | blind choice | work log chosen, 5 of 6 | `panel_directions.json` |
| SYSTEM | merged direction, 22 boards, shared CSS, icons | passed in round 2: about 8.75, lowest 7, all tasks done | boards/screens/system |
| Drawings | core 8.76, start 8.72, talk 8.67, whole 8.88: passed. files 8.87 and trust 8.90: one screen under 7 each, being redrawn | `reviews_drawings.json` | |
| TOKENS | new colours, fonts and icons in the app | building | |
| V1 to V14 | screens in code, each after its UX item | next | |
| QR | replies without check talk, on swarm/UXREPLY | building | |
| Q1, Q2, Q3 | instructions with Q6, tools with Q5, reviews | running | |
| Q4, Q7, Q8 | models, personal, odd asks | later | |

## Order of the screens in code

After TOKENS: shared parts, then V1 Home (no UX item owns `home.js`). The others follow the UX merges, as the lead foresees them at 00:14: UXATTACH (in), UXKEYS, UXREPLY, UXALLOW, UXPREVIEW, UXCONNECT, UXCARD, UXFAIL, UXFILES, UXSTEPS, UXSETTINGS, UXSIDEBAR, UXARABIC, UXCOMPOSER. So: V6 cards after UXALLOW and UXCARD, V5 viewer after UXPREVIEW, V9 connect after UXCONNECT, V4 and V7 files after UXFILES, V3 replies after UXSTEPS, V9 settings after UXSETTINGS, V8 sidebar after UXSIDEBAR, V2 message box last.

## Canvases

- The screens: https://claude.ai/artifact/4x5MUtViVpGNBjyJXxrqVC
- Three directions, with the verdict: https://claude.ai/artifact/PMn3jYvjaGB3PvMdFjFk7D
