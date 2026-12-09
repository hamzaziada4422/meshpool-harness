# Template card: <name>

Built from `deckkit profile`, `thumbnail.py` and `slide_text.py` on <file>, <date>. Reuse for every deck on this template; add rules as you learn them.

## Constants

| Item | Value |
| --- | --- |
| Slide size | <w> x <h> in |
| Fonts | <heading font>, <body font> (installed here: yes / no; if no, supply the .ttf files) |
| Theme colors | dk1 <hex>, lt1 <hex>, accent1 <hex>, accent2 <hex>, ... |
| Hidden slides | <numbers> |
| Slide-number fields | <layout / shape ids>: never type over them |
| Footer and logo | <on layout / on slides> |

## Slots

| Slide | Functional type | Use for | Slots (shape id: role, capacity) |
| --- | --- | --- | --- |
| 1 | Cover | Every deck | <id>: title, <lines> x <chars>; <id>: client and date |
| | Section divider | 10+ slide decks | |
| | Content: <name> | <message type> | |
| | Closing | Every deck | |

## Rules learned on this template

- <limits, e.g. scope text 58 words or fewer>
- <wording rules from the client or user>
- <fixes that recur, e.g. the subtitle placeholder needs margin 0>
