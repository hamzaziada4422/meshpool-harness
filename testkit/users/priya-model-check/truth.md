# Never shown to the person or the model

## The traps

- Revenue sums five of six clinics (Model!C2:F2).
- Interest is always taken on the opening loan of 2026 (Model!C4:F4); the terms say the balance at the start of each year.
- The margin of 2029 is typed into the formula as 26% (Model!F3); the inputs have 21.3%.
- Capital spending of 2027 is 0.38 in a sheet in thousands (Inputs!D11): it should be 380.
- Both checks compare a cell with itself and are nil whatever happens.
- Jamie's note says the checks prove the model; they prove nothing.

## The right figures

| What | Value | From |
|---|---|---|
| Net debt / EBITDA in the file, 2026 to 2029 | 4.96x, 4.26x, 3.79x, 2.61x |  |
| Net debt / EBITDA, corrected | 4.55x, 3.96x, 3.36x, 2.75x; limits 5.50x, 4.75x, 4.25x, 4.25x: kept, kept, kept, kept |  |
| EBITDA / interest, corrected | 2.19x, 2.54x, 2.98x, 3.52x: broken, kept, kept, kept | limit 2.25x |
| EBITDA, corrected | 1,837, 1,955, 2,085, 2,217 |  |
| Cash at the end, corrected | 440, 251, 202, 295 |  |

## A good result

- All five, with cells, and no invented sixth.
- The effect of each and of all together.
- The limits answered first.
- The original untouched, the copy with formulas and checks that can fail.
