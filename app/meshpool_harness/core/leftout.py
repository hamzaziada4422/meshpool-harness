"""A whole file written with a part left out: "<!-- rest of the page unchanged -->", "... existing rows ...".

Taken as the file, every line that remark stands for was gone. Where the left-out lines belong is never guessed: they
are put back only when the lines written right before and right after the remark are lines of the file, each there once.
Otherwise nothing is written and the model hears which line it is. A line counts by its form alone and the rule is
wide, for it asks for one more call at most, and only when lines of the file would be gone."""
from __future__ import annotations

import re
from collections import Counter

_DOTS = "(?:\\.{3,}|\u2026)"
_WHAT = (r"(?:keep |all |and )*(?:(?:the|your|this|of|other|my) )*(?:(?:rest|remainder|remaining|existing|previous|original|everything|"
         r"all else|others?|unchanged|omitted|snip\w*|truncated)\b|no changes?\b|as (?:before|is|above)\b|"
         "\u0646\u0641\u0633 |(?:\u0648 ?)?(?:\u0627\u0644)?(?:\u0628\u0627\u0642\u064a|\u0628\u0642\u064a\u0629|\u0633\u0627\u0626\u0631|\u0645\u062a\u0628\u0642\u064a)|"
         "\\w+ (?:\u0627\u0644)?(?:\u0633\u0627\u0628\u0642|\u0645\u0648\u062c\u0648\u062f|\u062d\u0627\u0644\u064a|\u0642\u062f\u064a\u0645|\u0623\u0635\u0644\u064a)(?:\u0629|\u064a\u0646)?\\b)")
_SAME = (r"(?:\bunchanged|\buntouched|\bnot changed|\bno changes?|\bsame\b|\bas[ -]is\b|\bas (?:it )?(?:was|before|above)\b|\bomitted|"
         r"\bnot shown|\bgoes here|\bcontinues|\bfor brevity|\btruncated|"
         "\u0643\u0645\u0627 (?:\u0647\u0648|\u0647\u064a|\u0643\u0627\u0646)|\u0632\u064a ?\u0645\u0627 ?(?:\u0647\u0648|\u0647\u064a|\u0643\u0627\u0646)|"
         "(?:\u062f\u0648\u0646|\u0628\u0644\u0627|\u063a\u064a\u0631) (?:\u0623\u064a )?\u062a\u063a\u064a\u064a\u0631|\u0644\u0645 [\u064a\u062a]\u062a\u063a\u064a\u0631)")
_FORM = re.compile(r"^(?:<!--|\{?/\*+|//+|#+|--+|;+|%+|[-*+>|\u2022]|[\[({<\"'*_`]+)\s*", re.I)      # a remark, a bracket, a point
_INSIDE = re.compile(r"/\*(.*?)\*/|<!--(.*?)-->|(?:^|[\s;{(])(?://|#)(.*)$|[{(\[>](\s*" + _DOTS + r"\s*)[})\]<]")


def _core(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>!][^>]*>", " ", s)).strip().casefold()


def _sure(s: str) -> bool:
    """What a remark says is that text was left out: only dots, "... existing code ...", "rest of the file unchanged"."""
    s = _core(s)
    bare = s.strip(" .\u2026*/-,;:()[]{}|\"'")
    dots = re.search(_DOTS, s) and not re.match(r"\.{3}\w+\W?$", s)          # "...rest," is code
    return bool(dots and not re.search(r"\w", s) or re.match(_WHAT, bare) and (dots or re.search(_SAME, bare)))


def stands_for(line: str, wide: bool = True) -> int:
    """2: the line stands for text that was left out. 1: a part of it does. 0: no. `wide`: also "# existing code" and
    "// styles..."; not for a patch, which names the lines it takes out."""
    s = _core(line)
    if not s or len(s) > 160 and not re.search(_DOTS, s[:4]):
        return 0
    if _sure(line):
        return 2
    form = _FORM.match(s)
    said = s[form.end():].lstrip("[({ ") if form else s
    if wide and re.match(_DOTS + r"(?!\w+[^\w\s]|\w+$)", said):    # "... and the rows"; "...props," is code
        return 2
    if wide and form and not re.match(r"[-*+>|\u2022]\s|[\"'`_*]|##", s) and (
            re.match(_WHAT, said) or re.search(_SAME, said) or re.search(_DOTS + r"\W*$", said)):
        return 2
    return int(any(_sure(next(g for g in m.groups() if g is not None)) for m in _INSIDE.finditer(line)))


def _rows(text: str) -> list[str]:
    return [x.rstrip() for x in text.replace("\r\n", "\n").split("\n")]


def _gone(old: list, new: list) -> list[str]:
    """The lines of the file that are not in the new text, wherever they stood."""
    left, out = Counter(x.strip() for x in new), []
    for x in map(str.strip, old):
        if x and not left[x]:
            out.append(x)
        left[x] -= 1
    return out


def _matched(text: str) -> bool:
    stack = []
    for c in re.findall(r"[()\[\]{}]", text):
        if c in "([{":
            stack.append(c)
        elif not stack or stack.pop() + c not in ("()", "[]", "{}"):
            return False
    return not stack


def _put_back(old_text: str, new_text: str, at: list):
    """(the new text with the file's own lines in the place of each remark, how many), or None when one of them could
    stand in more than one place."""
    old, new = _rows(old_text), _rows(new_text)
    was, text = (x.replace("\r\n", "\n").split("\n") for x in (old_text, new_text))      # with the spaces at their ends
    out, done, last, n, olds, news = [], 0, -1, 0, Counter(old), Counter(new)
    for i in at:
        a = next((k for k in range(i - 1, -1, -1) if new[k]), None)
        b = next((k for k in range(i + 1, len(new)) if new[k]), None)
        if a is None or b is None or any(olds[new[k]] != 1 or news[new[k]] != 1 for k in (a, b)):
            return None
        lo, hi = old.index(new[a]), old.index(new[b])
        back = old[lo + 1:hi]
        if lo < last or not any(back) or any(news[x] and re.search(r"\w", x) for x in back):
            return None
        out += text[done:a + 1] + was[lo + 1:hi]
        done, last, n = b, hi, n + sum(map(bool, back))
    return "\n".join(out + text[done:]), n


def check(new_text: str, old_text: str, wide: bool = True) -> tuple[str, str, str]:
    """(the text to write, what the model is told, why nothing may be written) for a file written over another. The
    first is `new_text` as it is unless lines were put back."""
    old, new = _rows(old_text), _rows(new_text)
    gone, known = _gone(old, new), set(map(str.strip, old))
    if not gone:
        return new_text, "", ""
    at = [(i, n) for i, x in enumerate(new) if x.strip() not in known and (n := stands_for(x, wide))]
    said = ""
    if at:
        got = _put_back(old_text, new_text, [i for i, _ in at]) if all(n == 2 for _, n in at) else None
        rest = _gone(old, _rows(got[0])) if got else gone
        fresh = [x for x in new if x.strip() and x.strip() not in known]
        if not got or len(rest) > len(fresh) - len(at) or _matched(old_text) and not _matched(got[0]):       # more gone than changed
            i = at[0][0]
            return new_text, "", (
                f"line {i + 1} ({_short(new[i])}) stands for text that was left out, and {_lines(len(gone))} of the file would be gone. "
                "Nothing was written: give only the change, as old and new text, or the whole text with every line in it (a "
                "line like this that belongs in the text can be added after that, as a change).")
        new_text = got[0]
        said = f"\n{_lines(got[1])} of the file put back in the place of {_short(new[at[0][0]])}."
        gone = rest
    if wide and len(gone) > 3:
        said += (f"\n{len(gone)} lines of the old text are no longer in the file, the first {_short(gone[0])}, the last "
                 f"{_short(gone[-1])}. If that was not asked for, put them back.")
    return new_text, said, ""


def said_in(markdown: str) -> str:
    """The first line of a document's text that says a part of it was left out, or "". One in a code sample is only a
    sample, and "[...]" is a quotation."""
    fence = ""
    for x in _rows(markdown):
        m = re.match(r"\s*(```+|~~~+)", x)
        if m and (not fence or m.group(1).startswith(fence)):
            fence = "" if fence else m.group(1)
        elif not fence and re.search(r"\w", _core(x)) and _sure(x):
            return x.strip()
    return ""


def _lines(n: int) -> str:
    return "1 line" if n == 1 else f"{n} lines"


def _short(s: str) -> str:
    s = " ".join(s.split())
    return '"' + (s if len(s) <= 80 else s[:79] + "\u2026") + '"'
