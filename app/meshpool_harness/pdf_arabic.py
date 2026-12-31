"""The words of an Arabic page of a PDF in the order a person reads them.

A PDF keeps where every letter stands, not the order of the words, and Arabic is read from the right with its numbers and
Latin names from the left. Programs that go by the order in which a file was drawn give "التجاري السجل" for "السجل التجاري", join a label to its value
and put a partner's share next to the wrong name. Here the letters are taken by where they stand on the line (page_text), so it does
not matter which program wrote the file. doubt() says when the letters themselves are wrong, which no order can put right.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from meshpool_harness.numnorm import _DASHES

ARABIC = re.compile("[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]")
_LETTER = re.compile("[ؠ-يٮ-ۓۺ-ۿݐ-ݿࢠ-ࣇﭐ-﷿ﹰ-ﻼ]")
_OPEN, _CLOSE = "([{«‹", ")]}»›"
_PAIR = {**dict(zip(_OPEN, _CLOSE)), **dict(zip(_CLOSE, _OPEN))}
_ALEF = "اأإآٱ"
WIDE = "   "                                          # between two cells of a row
CHARS_MAX = 60_000                                    # of one page


@dataclass
class _Unit:                                          # what one glyph stands for: a letter, "لا", a letter with its vowel sign
    text: str
    x: float                                          # where it is put; the ink of a letter can reach over its neighbours
    left: float
    right: float
    base: float
    size: float
    way: int                                          # the way the text runs: 0 upright, 1 up the page, 2 on its head, 3 down
    at: int                                           # its place in the file


def _units(tp) -> tuple[list, list]:
    """(the glyphs of a page in the order of the file, the places of its spaces)."""
    import ctypes

    import pypdfium2.raw as raw
    m, box, x, y = raw.FS_MATRIX(), raw.FS_RECTF(), ctypes.c_double(), ctypes.c_double()
    units, spaces, last = [], [], None
    for i in range(min(tp.count_chars(), CHARS_MAX)):
        code = raw.FPDFText_GetUnicode(tp.raw, i)
        if raw.FPDFText_IsGenerated(tp.raw, i) == 1 or code < 32 or code in (0x200B, 0x200E, 0x200F, 0xFEFF, 0xFFFE) or 0x202A <= code <= 0x202E or 0xD800 <= code <= 0xDFFF:
            continue
        if not raw.FPDFText_GetCharOrigin(tp.raw, i, x, y) or not raw.FPDFText_GetLooseCharBox(tp.raw, i, box) or not raw.FPDFText_GetMatrix(tp.raw, i, m):
            continue
        way = (0 if m.a >= 0 else 2) if abs(m.a) >= abs(m.b) else (1 if m.b > 0 else 3)
        ox, oy, l, r, b, t = x.value, y.value, box.left, box.right, box.bottom, box.top
        if way:                                       # turned so that every line runs from left to right
            ox, oy, l, r, b, t = {1: (oy, -ox, b, t, -r, -l), 2: (-ox, -oy, -r, -l, -t, -b), 3: (-oy, ox, -t, -b, l, r)}[way]
        size = raw.FPDFText_GetFontSize(tp.raw, i) * max((m.c ** 2 + m.d ** 2) ** 0.5, 1e-6)
        ch = chr(code)
        if ch.isspace():
            spaces.append((min(l, ox), oy, way, i if r - l > 0.02 * size else -9))      # without a width: PDFium's own guess
            last = None
            continue
        text = unicodedata.normalize("NFKC", ch) if ARABIC.match(ch) and code >= 0xFB50 else ch
        if text.startswith(" ") and len(text) > 1:    # a vowel sign on its own ("ﹰ") is written with a space
            text = text.strip()
        same = last is not None and abs(ox - last[0]) < 0.02 and abs(oy - last[1]) < 0.02 and units and units[-1].at == i - 1
        if same and (ARABIC.match(ch) or ARABIC.match(units[-1].text)):          # one glyph for several letters
            u = units[-1]
            u.text, u.left, u.right, u.at = u.text + text, min(u.left, l), max(u.right, r), i
        else:
            units.append(_Unit(text, ox, l, r, oy, size, way, i))
        last = ox, oy
    for u in units:
        if len(u.text) > 1 and ARABIC.search(u.text):
            marks = "".join(c for c in u.text if unicodedata.combining(c))
            plain = "".join(c for c in u.text if not unicodedata.combining(c))
            if len(plain) == 2 and plain[1] == "ل" and plain[0] in _ALEF:         # the pieces of "لا" come in either order
                plain = plain[::-1]
            u.text = plain + marks if len(plain) < 2 or not marks else u.text
            if len(plain) == 2 and not marks:
                u.text = plain
    return units, spaces


def _rows(units: list) -> list[list]:
    """The glyphs in lines: those that follow each other in the file and stand on one line. Two columns of text that are drawn one after
    the other stay two columns; the cells of a table, drawn along the row, are one line."""
    rows: list = []
    for u in units:
        row = rows[-1] if rows else None
        if row is not None and row[0].way == u.way:
            big = max(u.size, row[-1].size)
            if abs(u.base - _base(row)) < 0.42 * big and (u.right < min(x.left for x in row[-3:]) + 60 * big):
                row.append(u)
                continue
        rows.append([u])
    out: list = []
    for i, row in enumerate(rows):                    # a letter with its sign, or a small figure, a little above the line it belongs to
        if len(row) < 3 and len(rows) > 1:
            u = row[0]
            home = next((o for o in (out[-1] if out else None, rows[i + 1] if i + 1 < len(rows) else None) if o and len(o) > 2 and o[0].way == u.way and
                         abs(_base(o) - u.base) < 0.8 * _size(o) and min(x.left for x in o) - _size(o) < u.x < max(x.right for x in o) + _size(o)), None)
            if home is not None:
                home.extend(row)
                continue
        out.append(row)
    for row in [o for o in out if not any(_LETTER.search(u.text) or u.text.isalpha() for u in o)]:
        size, left, right = _size(row), min(u.left for u in row), max(u.right for u in row)      # the figures of a table row whose name is drawn later
        names = [o for o in out if o is not row and o[0].way == row[0].way and abs(_base(o) - _base(row)) < 0.3 * size and
                 (min(u.left for u in o) > right or max(u.right for u in o) < left)]
        if len(names) == 1 and any(_LETTER.search(u.text) for u in names[0]) and any(u.text.isdigit() for u in row):
            row.extend(names[0])
            out.remove(names[0])
    return out


def _size(row: list) -> float:
    sizes = sorted(u.size for u in row)
    return sizes[len(sizes) // 2]


def _base(row: list) -> float:
    bases = sorted(x.base for x in row[-9:])
    return bases[len(bases) // 2]


def _letters(texts) -> tuple[int, int]:
    """(Arabic letters, Latin letters)."""
    text = "".join(texts)
    return len(_LETTER.findall(text)), len(re.findall("[A-Za-zÀ-ɏ]", text))


def _from_the_right(texts: list, arabic: bool) -> bool:
    """Whether a line, given from left to right, starts at its right end. arabic: the page is mostly Arabic."""
    strong = ["R" if _LETTER.search(t) else "L" for t in texts if any(c.isalpha() for c in t)]
    here, latin = _letters(texts)
    if not strong or strong[0] == strong[-1] == "R":
        return arabic or bool(strong)
    return here > 0.4 * latin if arabic else here > latin and strong[-1] == "R"


def _figures(row: list) -> dict:
    """The first and the last place in the file of the number each digit belongs to: it is written from left to right in a line that isn't."""
    out: dict = {}
    run: list = []
    for u in [*sorted((u for u in row if u.text.isdigit()), key=lambda u: u.at), None]:
        if run and (u is None or u.at != run[-1] + 1):
            out.update(dict.fromkeys(run, (run[0], run[-1])))
            run = []
        if u is not None:
            run.append(u.at)
    return out


_PHONE = re.compile("هاتف|تليفون|تلفون|جوال|موبايل|محمول|فاكس|واتس|رقم")


def _untangle(main: list) -> None:
    """Two letters that stand over each other ("يخ" as one sign, "را" pushed together) have no left and right to go by: they follow each
    other as in the file, in the way the other letters of the line do."""
    pairs = [(i, a, b) for i, (a, b) in enumerate(zip(main, main[1:])) if abs(a.at - b.at) in (1, 2) and _LETTER.search(a.text) and _LETTER.search(b.text)]
    def over(a, b):
        return min(a.right, b.right) - max(a.left, b.left) > 0.75 * min(a.right - a.left, b.right - b.left)
    clear = [a.at > b.at for _, a, b in pairs if not over(a, b)]
    if len(clear) < 4 or 0.2 < sum(clear) / len(clear) < 0.8:
        return
    later_left = sum(clear) > len(clear) / 2
    for i, a, b in pairs:
        if over(a, b) and (a.at > b.at) != later_left and main[i] is a:
            main[i], main[i + 1] = b, a


def _ends(right: str, left: str) -> bool:
    """Whether a word must end between two letters: nothing in Arabic comes after "ة" or after "اً" in one word."""
    base = re.sub(r"[ً-ْٰـ]", "", right)
    return bool(_LETTER.search(left)) and (base == "ة" or base == "ا" and "ً" in right)


def _thousands(main: list, gaps: list) -> list:
    """The letters of a line, with the spaces inside "1 624 174 417" as a part of the number: taken as four numbers they were read from the
    right, 417 174 624 1. A telephone number is read group by group, as it was. gaps is changed with it."""
    glyphs, i = [u.text for u in main], 0
    if _PHONE.search("".join(reversed(glyphs))):
        return glyphs
    while i < len(main):
        groups, k = [], i
        while k < len(main) and glyphs[k].isdigit():
            j = k
            while j + 1 < len(main) and glyphs[j + 1].isdigit() and not gaps[j]:
                j += 1
            groups.append((k, j))
            k = j + 1
            if j + 1 >= len(main) or gaps[j] != " ":
                break
        sizes = [b - a + 1 for a, b in groups]
        alone = i == 0 or gaps[i - 1] or not (glyphs[i - 1].isalnum() or glyphs[i - 1] in ".,/٫٬")
        alone = alone and "+" not in glyphs[k:k + 1]
        if len(groups) > 1 and alone and sizes[0] <= 3 and set(sizes[1:]) == {3} and unicodedata.digit(glyphs[i][0], 1) != 0:
            for _, end in groups[:-1]:
                gaps[end], glyphs[end] = "", glyphs[end] + "\u00a0"
        i = max(k, i + 1)
    return glyphs


def _line(row: list, spaces: list, arabic: bool) -> str:
    """The glyphs of one line as text."""
    marks = [u for u in row if all(unicodedata.combining(c) for c in u.text)]
    main = []
    for u in sorted((u for u in row if u not in marks), key=lambda u: (round((u.left + u.right) / 2, 1), -u.at)):
        near = [v for v in main[-3:] if v.text == u.text and abs(v.left - u.left) < 0.12 * u.size and abs(v.base - u.base) < 0.8 * u.size]
        if not near:                                  # the same letter drawn twice in one place: a shadow, a second font
            main.append(u)
    if not main:
        return ""
    _untangle(main)
    for k in marks:                                   # a vowel sign goes with the letter it stands over
        mid = (k.left + k.right) / 2
        over = min(main, key=lambda v: (max(v.left - mid, mid - v.right, 0), abs((v.left + v.right) / 2 - mid)))
        if k.text not in over.text:
            over.text += k.text
            over.left, over.right = (min(over.left, k.left), max(over.right, k.right)) if k.right > over.left - 0.1 and k.left < over.right + 0.1 else (over.left, over.right)
    size = _size(main)
    here = [x for x, y, way, _ in spaces if way == row[0].way and abs(y - _base(row)) < 0.5 * size]
    typed, figures = {at for *_, at in spaces}, _figures(row)
    gaps = []                                         # between each glyph and the next one to its right: "" or a space or a wide gap
    for i, (a, b) in enumerate(zip(main, main[1:])):
        wide = (min(u.left for u in main[i + 1:i + 3]) - max(u.right for u in main[max(i - 1, 0):i + 1])) / size       # two may stand over each other
        told = any(a.right - 0.05 * size <= x <= b.left + 0.05 * size for x in here)
        (a0, a1), (b0, b1) = figures.get(a.at, (a.at, a.at)), figures.get(b.at, (b.at, b.at))
        between = a1 + 2 == b0 and a1 + 1 in typed or b1 + 2 == a0 and b1 + 1 in typed       # the text over a scan has no gaps to see
        gaps.append(WIDE if wide > 1.6 else " " if between or wide > 0.21 or wide > 0.02 and _ends(b.text, a.text) or wide > 0.07 and told or wide > 0.16 and not here else "")
    glyphs = _thousands(main, gaps)
    return _logical(glyphs, gaps, _from_the_right(glyphs, arabic))


def _ranges(glyphs: list, kind: list) -> set:
    """The signs between two figures joined by a dash in Arabic text. "30-45 يوم" is printed with the 30 on the right, as every other word:
    only a point, a comma, a colon and a slash keep two figures together. A percent sign stays with its own figure, on whichever side it is."""
    out: set = set()
    if "L" in kind:
        return out                                    # COVID-19, AB-12-7
    last = None
    for i, k in enumerate(kind):
        if k == "R":
            last = None
        elif k == "N":
            if last is not None and any(glyphs[j] in _DASHES for j in range(last + 1, i)):
                behind = glyphs[-1] in "%٪"           # 12.5%-14%, and not %14-%12.5
                out |= {j for j in range(last + 1, i) if not (behind and j == last + 1 and glyphs[j] in "%٪")}
            last = i
    return out


def _parts(glyphs: list, rtl: bool = False) -> list:
    """One word from left to right, cut where the direction changes: [["N", ["1", "2"]], ["", ["،"]]]. "L" has Latin letters, "N" digits
    only, "R" and "" (signs) are read from the right."""
    n = len(glyphs)
    kind = ["R" if _LETTER.search(g) else "N" if any(c.isdigit() for c in g) else "L" if any(c.isalpha() for c in g) else "" for g in glyphs]
    way = kind[:]
    apart = _ranges(glyphs, kind) if rtl else set()
    for i in range(n):
        if kind[i] or i in apart:
            continue
        before = next((x for x in reversed(kind[:i]) if x), "")
        after = next((x for x in kind[i:] if x), "")
        if before in ("N", "L") and after in ("N", "L"):                              # 12/03/2026, info@delta-mills.example
            way[i] = "L" if "L" in (before, after) else "N"
        elif glyphs[i] in "%٪$€£" and before == "N" and way[i - 1] == "N" and not after:       # 12.5%
            way[i] = "N"
        elif glyphs[i] in "+-−$€£" and i + 1 < n and kind[i + 1] == "N" and not before:        # -5
            way[i] = "N"
    out: list = []
    for g, w in zip(glyphs, way):
        w = w or ("" if not out or out[-1][0] not in ("R", "") else out[-1][0])
        if out and (out[-1][0] in ("L", "N")) == (w in ("L", "N")):
            out[-1][1].append(g)
            out[-1][0] = max(out[-1][0], w, key=("", "R", "N", "L").index)
        else:
            out.append([w, [g]])
    return out


def _logical(glyphs: list, gaps: list, rtl: bool) -> str:
    """Glyphs from left to right as text in the order it is read. gaps[i] is what stands between glyph i and the next."""
    parts, word = [], []                              # [kind, glyphs, the gap to its left]
    for i, g in enumerate(glyphs):
        word.append(g)
        if i == len(glyphs) - 1 or gaps[i]:
            at = i - len(word)
            for k, (w, x) in enumerate(_parts(word, rtl)):
                parts.append([w, x, "" if k or at < 0 else gaps[at]])
            word = []
    i = 0
    while i < len(parts):                             # "Delta Mills & Sons Ltd 2026" is one name, read from the left
        k, last = i + 1, i
        while parts[i][0] == "L" and k < len(parts) and parts[k][0] != "R" and parts[k][2] != WIDE:
            last = k if parts[k][0] else last
            k += 1
        for x in parts[i + 1:last + 1]:
            parts[i][1] += [x[2], *x[1]]
        del parts[i + 1:last + 1]
        i += 1
    if not rtl:                                       # an English line: only what lies between its Arabic words is turned
        out, i = [], 0
        while i < len(parts):
            if parts[i][0] == "R":
                k = max(j for j in range(i, len(parts)) if parts[j][0] == "R" and all(x[0] != "L" and x[2] != WIDE for x in parts[i + 1:j + 1]))
                block, before, after = parts[i:k + 1], [], []
                while not _LETTER.search(block[0][1][0]):                      # the signs at its two ends belong to the English
                    before.append(block[0][1].pop(0))
                while not _LETTER.search(block[-1][1][-1]):
                    after.insert(0, block[-1][1].pop())
                out += [parts[i][2], *before, _read(block), *after]
                i = k + 1
            else:
                out += [parts[i][2], *parts[i][1]]
                i += 1
        return "".join(out).strip()
    return _read(parts).strip()


def _read(parts: list) -> str:
    out, turned = [], []
    for i in range(len(parts) - 1, -1, -1):
        w, glyphs, gap = parts[i]
        for g in glyphs if w in ("L", "N") else reversed(glyphs):
            if w not in ("L", "N"):
                turned.append(len(out))
            out.append(g)
        out.append(gap if i else "")
    _brackets(out, turned)
    return "".join(out)


def _brackets(out: list, turned: list) -> None:
    """A bracket in Arabic text is kept in a file as it looks or as it is meant; which one it is shows from the words beside it."""
    opened: list = []
    for t in turned:
        c = out[t]
        if c not in _OPEN and c not in _CLOSE or len(c) != 1:
            continue
        before = next((x for x in reversed(out[:t]) if x), " ")[-1:]
        after = next((x for x in out[t + 1:] if x), " ")[:1]
        opens, closes = before.isspace() and not after.isspace(), after.isspace() and not before.isspace()
        if opens == closes:
            opens = not opened
        out[t] = (c if c in _OPEN else _PAIR[c]) if opens else (c if c in _CLOSE else _PAIR[c])
        side = t + 1 if opens else t - 1              # no space inside a bracket: some programs put it on the wrong side
        if 0 <= side < len(out) and out[side] == " ":
            out[side] = ""
        if opens:
            opened.append(t)
        elif opened:
            opened.pop()


def page_text(page) -> str:
    """The words of a page in the order they are read; "" for a page without Arabic, which other readers read as well."""
    tp = page.get_textpage()
    try:
        if len(ARABIC.findall(tp.get_text_range() or "")) < 3:
            return ""
        units, spaces = _units(tp)
        here, latin = _letters(u.text for u in units)
        out, last, seen = [], None, set()
        for row in _rows(units):
            line = _line(row, spaces, here > latin)
            if not line:
                continue
            size, base = max(u.size for u in row), _base(row)
            place = (line, round(base / 3), round(min(u.left for u in row) / 3))
            if place in seen:                         # the same line drawn twice in one place
                continue
            seen.add(place)
            if last is not None and (last[2] != row[0].way or not 0 < last[0] - base < 2.3 * max(size, last[1])):
                out.append("")                        # a new block
            out.append(line)
            last = base, size, row[0].way
        return "\n".join(out).replace("\u00a0", " ").replace("االله", "الله")      # one glyph for the whole word, and its first letter
    finally:
        tp.close()


def doubt(text: str) -> str:
    """Why the Arabic of a page can't be trusted, whatever the order of its words: its letters are not the ones that are drawn, or
    every word is written backwards. "" for text that looks right, and for too little of it to tell."""
    text = str(text or "")
    letters = [c for c in text if c.isalpha() or 0xE000 <= ord(c) <= 0xF8FF]
    if len(letters) >= 30 and sum(0xE000 <= ord(c) <= 0xF8FF for c in letters) > 0.3 * len(letters):
        return "the letters of the text layer have no names"
    words = re.findall(r"[^\W\d_]{3,}", text)
    high = [w for w in words if sum("À" <= c <= "ÿ" or c in "ŒœŽžŸƒ" for c in w) > 0.55 * len(w)]
    if len(words) >= 8 and len(high) > 0.5 * len(words):      # "ÇáÓÌá ÇáÊÌÇÑí": Arabic in the letters of an old Windows
        real = " ".join(high).encode("cp1252", "ignore").decode("cp1256", "ignore").split()
        if sum(w.startswith("ال") for w in real) > 0.08 * len(real):
            return "the Arabic text layer is written with the wrong letters"
    words = re.findall(r"[ء-ي]{3,}", re.sub(r"[ً-ْٰـ]", "", unicodedata.normalize("NFKC", text)))
    if len(words) < 12 or len(re.findall("[پچژگکیېۇەڭ]", text)) > 0.02 * len(text):       # another language in these letters
        return ""
    first = sum(w[0] in "ةىؤئء" for w in words) / len(words)          # no Arabic word begins with these
    middle = sum(any(c in "ةى" for c in w[1:-1]) for w in words) / len(words)
    the, turned = sum(w.startswith("ال") for w in words), sum(w.endswith("لا") and len(w) > 4 for w in words)
    if first > 0.08 or first > 0.03 and turned > 3 and turned > 2 * the:
        return "the Arabic text layer is written backwards"
    bits = len(re.findall(r"(?<![^\W\d_])[ء-ي](?![^\W\d_])", text)) / len(words)      # letters that stand alone, where words were
    if middle > 0.25 or first > 0.03 and bits > 0.15:
        return "the Arabic text layer is written with the wrong letters"
    return ""
