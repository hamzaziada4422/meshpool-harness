"""Right-to-left text (Arabic, Hebrew, Persian, Urdu) for files meshpool writes itself.

Word lays out right-to-left text on its own once a paragraph is marked as such; a PDF drawn with ReportLab does not:
without the rlbidi and uharfbuzz libraries (the app ships neither) it draws Arabic letters unjoined and left to right.
So for a PDF the text is put into its visual form here: Arabic letters in their joined shapes (Unicode presentation
forms, which the fonts the PDF uses carry), then each line reordered for display. python-bidi does the reordering when
it is installed (the Windows and Linux apps carry it for OCR); otherwise a smaller version of the Unicode bidi
algorithm below does it, which is right for ordinary prose with numbers and Latin words in it.
"""
from __future__ import annotations

import re

_RTL = re.compile(r"[֐-ࣿיִ-﷿ﹰ-﻿]")
_STRONG_L = re.compile(r"[A-Za-zÀ-ɏͰ-ϿЀ-ӿ぀-ヿ㐀-鿿가-힯]")


def has_rtl(text: str) -> bool:
    return bool(_RTL.search(text or ""))


def is_rtl(text: str) -> bool:
    """A paragraph reads right to left when most of its letters do: "تقرير Q3 عن المبيعات" is right to left, an
    English sentence that names one Arabic word is not."""
    r = len(_RTL.findall(text or ""))
    return r > 0 and r >= len(_STRONG_L.findall(text or ""))


# ---------- Arabic shaping: each letter in its isolated, final, initial or medial form -------------------------------
# letter: (isolated, final, initial, medial); two forms only = joins to the letter before it, never to the next one.
_FORMS = {
    0x0621: (0xFE80,), 0x0622: (0xFE81, 0xFE82), 0x0623: (0xFE83, 0xFE84), 0x0624: (0xFE85, 0xFE86),
    0x0625: (0xFE87, 0xFE88), 0x0626: (0xFE89, 0xFE8A, 0xFE8B, 0xFE8C), 0x0627: (0xFE8D, 0xFE8E),
    0x0628: (0xFE8F, 0xFE90, 0xFE91, 0xFE92), 0x0629: (0xFE93, 0xFE94), 0x062A: (0xFE95, 0xFE96, 0xFE97, 0xFE98),
    0x062B: (0xFE99, 0xFE9A, 0xFE9B, 0xFE9C), 0x062C: (0xFE9D, 0xFE9E, 0xFE9F, 0xFEA0),
    0x062D: (0xFEA1, 0xFEA2, 0xFEA3, 0xFEA4), 0x062E: (0xFEA5, 0xFEA6, 0xFEA7, 0xFEA8), 0x062F: (0xFEA9, 0xFEAA),
    0x0630: (0xFEAB, 0xFEAC), 0x0631: (0xFEAD, 0xFEAE), 0x0632: (0xFEAF, 0xFEB0),
    0x0633: (0xFEB1, 0xFEB2, 0xFEB3, 0xFEB4), 0x0634: (0xFEB5, 0xFEB6, 0xFEB7, 0xFEB8),
    0x0635: (0xFEB9, 0xFEBA, 0xFEBB, 0xFEBC), 0x0636: (0xFEBD, 0xFEBE, 0xFEBF, 0xFEC0),
    0x0637: (0xFEC1, 0xFEC2, 0xFEC3, 0xFEC4), 0x0638: (0xFEC5, 0xFEC6, 0xFEC7, 0xFEC8),
    0x0639: (0xFEC9, 0xFECA, 0xFECB, 0xFECC), 0x063A: (0xFECD, 0xFECE, 0xFECF, 0xFED0),
    0x0640: (0x0640, 0x0640, 0x0640, 0x0640),
    0x0641: (0xFED1, 0xFED2, 0xFED3, 0xFED4), 0x0642: (0xFED5, 0xFED6, 0xFED7, 0xFED8),
    0x0643: (0xFED9, 0xFEDA, 0xFEDB, 0xFEDC), 0x0644: (0xFEDD, 0xFEDE, 0xFEDF, 0xFEE0),
    0x0645: (0xFEE1, 0xFEE2, 0xFEE3, 0xFEE4), 0x0646: (0xFEE5, 0xFEE6, 0xFEE7, 0xFEE8),
    0x0647: (0xFEE9, 0xFEEA, 0xFEEB, 0xFEEC), 0x0648: (0xFEED, 0xFEEE), 0x0649: (0xFEEF, 0xFEF0, 0xFBE8, 0xFBE9),
    0x064A: (0xFEF1, 0xFEF2, 0xFEF3, 0xFEF4),
    0x067E: (0xFB56, 0xFB57, 0xFB58, 0xFB59), 0x0686: (0xFB7A, 0xFB7B, 0xFB7C, 0xFB7D), 0x0698: (0xFB8A, 0xFB8B),
    0x06A9: (0xFB8E, 0xFB8F, 0xFB90, 0xFB91), 0x06AF: (0xFB92, 0xFB93, 0xFB94, 0xFB95),
    0x06CC: (0xFBFC, 0xFBFD, 0xFBFE, 0xFBFF),
}
_LAM_ALEF = {0x0622: (0xFEF5, 0xFEF6), 0x0623: (0xFEF7, 0xFEF8), 0x0625: (0xFEF9, 0xFEFA), 0x0627: (0xFEFB, 0xFEFC)}


def _mark(c: str) -> bool:
    """Vowel signs and other marks sit on a letter and do not break the joining."""
    o = ord(c)
    return 0x064B <= o <= 0x065F or o == 0x0670 or 0x06D6 <= o <= 0x06ED


def shape(text: str) -> str:
    """Arabic letters in their joined forms (lam-alef as its ligature). Other text is unchanged."""
    if not re.search(r"[ء-ی]", text or ""):
        return text
    try:                                        # the full library when it is there (more letters, more ligatures)
        import arabic_reshaper
        return arabic_reshaper.reshape(text)
    except Exception:  # noqa: BLE001, S110 - not installed (the app does not ship it): the table above
        pass
    return "".join(c for c, _ in _shape_from(text))


def _shape_from(text: str) -> list[tuple[str, int]]:
    """shape() by the table above, each drawn character with the place in `text` it came from."""
    chars = list(text)
    n = len(chars)

    def neighbour(i: int, step: int) -> int | None:
        j = i + step
        while 0 <= j < n and _mark(chars[j]):
            j += step
        return j if 0 <= j < n else None

    def joins_next(i: int | None) -> bool:          # letter i connects to the letter after it
        return i is not None and len(_FORMS.get(ord(chars[i]), ())) == 4

    out: list[tuple[str, int]] = []
    skip = set()
    for i, c in enumerate(chars):
        if i in skip:
            continue
        o = ord(c)
        forms = _FORMS.get(o)
        if not forms:
            out.append((c, i))
            continue
        prev = neighbour(i, -1)
        nxt = neighbour(i, 1)
        after_join = joins_next(prev) and prev is not None and prev not in skip
        if o == 0x0644 and nxt is not None and ord(chars[nxt]) in _LAM_ALEF:      # lam + alef: one ligature
            lig = _LAM_ALEF[ord(chars[nxt])]
            out.append((chr(lig[1] if after_join else lig[0]), i))
            out.extend((chars[k], k) for k in range(i + 1, nxt))            # marks between them stay
            skip.add(nxt)
            continue
        before_join = len(forms) == 4 and nxt is not None and len(_FORMS.get(ord(chars[nxt]), ())) >= 2
        if len(forms) == 1:
            out.append((chr(forms[0]), i))
        elif after_join and before_join:
            out.append((chr(forms[3]), i))
        elif after_join:
            out.append((chr(forms[1]), i))
        elif before_join:
            out.append((chr(forms[2]), i))
        else:
            out.append((chr(forms[0]), i))
    return out


# ---------- reordering a line for display ----------------------------------------------------------------------------
_MIRROR = {"(": ")", ")": "(", "[": "]", "]": "[", "{": "}", "}": "{", "<": ">", ">": "<", "«": "»", "»": "«"}


def _kind(c: str) -> str:
    if c in "٫٬":                               # the Arabic decimal and thousands marks belong to their number: ١٢٬٥٠٠٫٧٥
        return "EN"
    if _RTL.match(c):
        return "R" if not ("٠" <= c <= "٩" or "۰" <= c <= "۹") else "EN"
    if c.isdigit():
        return "EN"
    if c.isalpha():
        return "L"
    return "N"


def _levels(text: str, rtl: bool) -> list[int]:
    kinds = [_kind(c) for c in text]
    n = len(kinds)
    for i in range(n):                          # 1.5, 2,000, 12:30 and 15% stay one number
        if kinds[i] == "N" and text[i] in ".,:/" and 0 < i < n - 1 and kinds[i - 1] == "EN" and kinds[i + 1] == "EN":
            kinds[i] = "EN"
    for i in range(n):
        if kinds[i] == "N" and text[i] in "%$€£¥+-#°" and ((i > 0 and kinds[i - 1] == "EN")
                                                          or (i < n - 1 and kinds[i + 1] == "EN")):
            kinds[i] = "EN"
    last = "R" if rtl else "L"                  # a number after Latin text is part of it (rule W7)
    for i in range(n):
        if kinds[i] in ("L", "R"):
            last = kinds[i]
        elif kinds[i] == "EN" and last == "L":
            kinds[i] = "L"
    base = "R" if rtl else "L"
    i = 0
    while i < n:                                # spaces and punctuation take the direction around them, else the line's
        if kinds[i] != "N":
            i += 1
            continue
        j = i
        while j < n and kinds[j] == "N":
            j += 1
        before = next((("R" if k == "EN" else k) for k in reversed(kinds[:i]) if k != "N"), base)
        after = next((("R" if k == "EN" else k) for k in kinds[j:] if k != "N"), base)
        side = before if before == after else base
        for k in range(i, j):
            kinds[k] = side
        i = j
    lv = []
    for k in kinds:
        if rtl:
            lv.append(1 if k == "R" else 2)
        else:
            lv.append(0 if k == "L" else (1 if k == "R" else 2))
    return lv


def _reorder(text: str, rtl: bool) -> str:
    return "".join(c for c, _ in _reorder_from(text, rtl))


def visual_from(line: str, rtl: bool) -> list[tuple[str, int]]:
    """visual() with each drawn character's place in `line`, for a line whose words have different looks (bold)."""
    shaped = _shape_from(line)
    return [(c, shaped[k][1]) for c, k in _reorder_from("".join(c for c, _ in shaped), rtl)]


def _reorder_from(text: str, rtl: bool) -> list[tuple[str, int]]:
    lv = _levels(text, rtl)
    chars = [((_MIRROR.get(c, c) if lv[i] % 2 else c), i) for i, c in enumerate(text)]
    top = max(lv, default=0)
    low = min([v for v in lv if v % 2] or [top + 1])
    for level in range(top, low - 1, -1):       # rule L2: reverse each run at this level or above
        i = 0
        while i < len(chars):
            if lv[i] >= level:
                j = i
                while j < len(chars) and lv[j] >= level:
                    j += 1
                chars[i:j] = chars[i:j][::-1]
                lv[i:j] = lv[i:j][::-1]
                i = j
            else:
                i += 1
    return chars


def visual(line: str, rtl: bool | None = None) -> str:
    """One line of logical text as it is drawn left to right on a page: Arabic joined, right-to-left runs reversed,
    numbers and Latin words kept in their own order."""
    if not has_rtl(line):
        return line
    rtl = is_rtl(line) if rtl is None else rtl
    shaped = shape(line)
    try:
        from bidi import get_display               # python-bidi 0.5+ (the Windows and Linux apps carry it)
    except Exception:  # noqa: BLE001
        try:
            from bidi.algorithm import get_display  # older python-bidi
        except Exception:  # noqa: BLE001
            get_display = None
    if get_display is not None:
        try:
            return get_display(shaped, base_dir="R" if rtl else "L")
        except Exception:  # noqa: BLE001, S110 - its own failure: the built-in reordering
            pass
    return _reorder(shaped, rtl)


def wrap(text: str, width_of, max_width: float) -> list[str]:
    """The logical text broken into lines that fit max_width (width_of measures a shaped string), each line in its
    visual order. Lines are broken in reading order, so the first line of a paragraph is still the top one."""
    words = text.split()
    lines: list[str] = []
    cur: list[str] = []
    for w in words:
        trial = " ".join(cur + [w])
        if cur and width_of(shape(trial)) > max_width:
            lines.append(" ".join(cur))
            cur = [w]
        else:
            cur.append(w)
    if cur:
        lines.append(" ".join(cur))
    rtl = is_rtl(text)
    return [visual(ln, rtl) for ln in lines]
