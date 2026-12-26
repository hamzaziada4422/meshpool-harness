"""A whole file written with a part left out: "<!-- rest of the page unchanged -->", "... existing rows ...".

Taken as the file, every line such a remark stands for would be gone. What the remark says is not read: it shows by its
form (three dots, or a comment or bracket on a line of its own) and by what is missing where it stands. Nothing is put
together by guessing. The file stays as it is, and the answer says how to go on."""
from __future__ import annotations

from collections import Counter

_OPEN = ("<!--", "{/*", "/*", "//", "#", "--", ";", "%", "[", "(")
_MARKS = " \t<!->{}/*#;%[]()|>'\"`_"


def _remark(line: str) -> int:
    """2: dots stand for something here ("... existing rows ...", "[...]"); 1: a comment or bracket fills the line; 0: no."""
    s = line.strip()
    bare = s.strip(_MARKS)
    for dots in ("...", "\u2026"):
        if bare.startswith(dots) and not bare[len(dots):len(dots) + 1].isalnum():         # "...rest," is code
            return 2
        if bare.endswith(dots) and s.startswith(_OPEN):
            return 2
    if s.startswith(("[", "(")):
        return int(s.endswith(("]", ")")))
    return int(s.startswith(_OPEN) and not s.startswith("##"))


def check(new_text: str, old_text: str, part: bool = False) -> str:
    """Why `new_text` may not be written over `old_text`, or "". `part`: a patch, which names the lines it takes out, so
    only dots count."""
    old, new = ([x.strip() for x in t.split("\n")] for t in (old_text, new_text))
    known = set(old)
    fresh = [(j, x) for j, x in enumerate(new) if x and x not in known]
    marks = [(j, x, kind) for j, x in fresh if (kind := _remark(x))]
    if not marks:
        return ""
    lost, others = _missing(new, old), len(fresh) - len(marks)
    j, x, kind = max(marks, key=lambda m: m[2])
    if not (kind == 2 and len(lost) > others or kind == 1 and not part and others < 3 and len(lost) >= 5 + others):
        return ""
    return (f"line {j + 1} ({x[:80]!r}) seems to stand for lines of the file: {len(lost)} of them, from {lost[0][:60]!r} to "
            f"{lost[-1][:60]!r}, are nowhere in the new text. Nothing was written. If they stay, give only the change, as old and "
            "new text. If they are to go, write the file without this line.")


def _missing(new: list, old: list) -> list:
    """The lines of the file that are not in the new text, wherever they stood."""
    left, out = Counter(new), []
    for x in old:
        if x and not left[x]:
            out.append(x)
        left[x] -= 1
    return out


def gone(new_text: str, old_text: str) -> str:
    """What the answer adds when a rewrite took out more lines than a small change does."""
    out = _missing(*([x.strip() for x in t.split("\n")] for t in (new_text, old_text)))
    if len(out) <= 3:
        return ""
    return (f"\n{len(out)} lines of the old text are no longer in the file, from {out[0][:80]!r} to {out[-1][:80]!r}. If that was not "
            "asked for, put them back.")
