# Board, look and quality

Only the lead edits this page. If the session restarts: read this, `decisions.md` and `agents.md`, run the setup in `../swarm/handover/README.md`, and go on from here.

## Now (24 December, midday UTC)

The owner approved the calm direction ("Build this direction"). Its base is in the app: system font, Lucide icons, one set of buttons, new colours in light and dark, the message box, question and approval cards, and Home (greeting, message box, three real decks). The frames are in `boards/new` and on the canvas page "New direction".

Next, one at a time, each after its UX item is in: the preview's bar (UXPREVIEW), files and search (UXFILES), settings, sidebar, message box. Browser tests need `MH_TEST_CHROMIUM` here, or many skip in silence.

Working rules: no workflows, no subagents, no review rounds, one thing at a time, few pictures, no live calls.

| Item | State | Where |
|---|---|---|
| LOOK, the base of the new look and Home | merged | `boards/new` holds the frames |
| TOKENS (old direction) | stopped, not merged, not to be merged | `design/TOKENS` |
| Q1 instructions | built, 3 faults repaired; needs one last check, then merge | `design/Q1` |
| Q2 tools | built, 5 faults repaired; needs one last check, then merge | `design/Q2` |
| Q3 reviews | built; 6 faults from the check are open | `design/Q3` |
| QR replies without check talk | built; repair of 9 faults half done; waits for UXREPLY | `design/QR` |
| Live runs | "before" done, 5.69 of 10 USD counted; "after" once Q1 to Q3 and QR are in | `live/`, `decisions.md` |
| Ask set | 116 of 300, finished with a check, not merged | `design/ASKSET` |

## Canvases

- The screens, new direction first: https://claude.ai/artifact/4x5MUtViVpGNBjyJXxrqVC
- Three directions (earlier): https://claude.ai/artifact/PMn3jYvjaGB3PvMdFjFk7D
