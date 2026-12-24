"""Is a star in a line of text part of a file pattern or of code? src/**/*.py, *.log and f(**kwargs) keep their stars;
"**/etc/hosts**" is a folder in bold. What mdblocks.py asks before it reads a star as a mark."""
from __future__ import annotations

import re

_RUN = re.compile(r"\*+")
_EXT = re.compile(r"\.[\w{\[?]")                             # what follows a star in "*.py", "*.{js,ts}"
_ARG = re.compile(r"[A-Za-z_]\w*\s*[,)]")                    # what follows the stars in "f(*args, **kwargs)"


def _within(s: str, i: int, j: int) -> bool:
    """Only a file pattern has a star here: between two slashes, "/*.py", "report_*.xlsx", "a_*_b"."""
    before, after = s[i - 1:i], s[j:j + 1]
    if before == "/":
        return after == "/" or bool(_EXT.match(s, j))
    return before == "_" and s[i - 2:i - 1].isalnum() and (after == "_" or bool(_EXT.match(s, j)))


def _closed(s: str, i: int, j: int) -> bool:
    """A later mark closes the one at s[i:j]: the stars are a pair around a text."""
    for m in _RUN.finditer(s, j):
        a, b = m.span()
        if s[a - 1].isspace() or b - a not in (j - i, 3) or _within(s, a, b) or s[b:b + 1].isalnum():
            continue
        if _EXT.match(s, b) or (s[a - 1] == "/" and (s[j:j + 1] == "/" or re.search(r"\s", s[j:a]))):
            # "*.log and app*.txt", "**/a/**", "**/a and b/**"
            continue
        return True
    return False


def is_pattern(s: str, i: int, j: int) -> bool:
    """The stars s[i:j] belong to a file pattern or to code, and are shown as they are."""
    if _within(s, i, j):
        return True
    before = s[i - 1:i]
    if before and not before.isspace() and before not in "([{\"'\u201c\u00ab,;:=!":
        return False
    begins = (s[j:j + 1] == "/" if j - i == 2 else bool(_EXT.match(s, j))) if j - i < 3 else False
    code = j - i < 3 and before != "" and _ARG.match(s, j)
    return bool(begins or code) and not _closed(s, i, j)
