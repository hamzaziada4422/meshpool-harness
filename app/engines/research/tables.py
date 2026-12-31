"""Every table of a set of files on clean sheets, and the words of a PDF page with their places.

    from engines.research import tables as T
    found = T.extract(["Annual report.pdf", "Leases.docx"])          # tables, what could not be read, questions
    T.to_excel(found, "Tables.xlsx")                                 # a Contents sheet and a sheet for each table
"""
from __future__ import annotations

import re
import statistics
import unicodedata

from meshpool_harness import numnorm as N

_AR = re.compile("[\u0620-\u065f\u066e-\u06d3\u0750-\u077f\ufb50-\ufdff\ufe70-\ufeff]")           # letters, not digits
_EAST = re.compile("[\u0660-\u0669\u06f0-\u06f9]")


# ------------------------------------------------------------------------------------------- the words of a PDF page
class Word:
    """One word or number of a page as it is read, with its box (points, y down from the top of the page)."""
    __slots__ = ("text", "x0", "x1", "y0", "y1")

    def __init__(self, text, x0, y0, x1, y1):
        self.text, self.x0, self.y0, self.x1, self.y1 = text, x0, y0, x1, y1

    @property
    def h(self) -> float:
        return max(1.0, self.y1 - self.y0)

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2


def page_lines(page) -> list[list[Word]]:
    """The lines of a PDFium page, top to bottom, each a list of words from left to right. The order of the letters comes from where they stand: the
    readers give Arabic words, or the digits inside them, back to front, each in its own way (31 December 2026)."""
    chars = _chars(page)
    if not chars:
        return []
    tall = statistics.quantiles([c[4] for c in chars], n=4)[2] if len(chars) > 1 else chars[0][4]
    lines: list[list] = []
    for ch in sorted(chars, key=lambda c: c[2]):
        if lines and ch[2] - lines[-1][-1][2] <= 0.25 * tall and ch[2] - lines[-1][0][2] <= 0.5 * tall:
            lines[-1].append(ch)
        else:
            lines.append([ch])
    out = []
    for ln in lines:
        ln = _signs(sorted(ln))                                 # lam-alef is one shape for two letters: equal places sort alef first, and are read back
        words, end, h = [[]], ln[0][1], max(c[4] for c in ln)
        for ch in ln:
            if ch[0] - end > 0.15 * h:
                words.append([])
            words[-1].append(ch)
            end = max(end, ch[1])
        base = statistics.median(c[2] for c in ln)
        out.append([Word(_read(w), min(c[0] for c in w), base - 0.8 * h, max(c[1] for c in w), base + 0.2 * h) for w in words])
    return out


def _chars(page) -> list[tuple]:
    """(left, right, base line, letter, height) of every letter of the page as it is shown, y down from the top."""
    import ctypes
    import pypdfium2.raw as raw
    high, tp, out = page.get_height(), page.get_textpage(), []
    ox, oy = ctypes.c_double(), ctypes.c_double()
    try:
        for i in range(tp.count_chars()):
            c = chr(raw.FPDFText_GetUnicode(tp.raw, i))
            if raw.FPDFText_IsGenerated(tp.raw, i) == 1 or not c.isprintable() or c.isspace() or c in "\u200e\u200f\ufffe\uffff":
                continue
            left, b, r, t = tp.get_charbox(i, loose=True)
            raw.FPDFText_GetCharOrigin(tp.raw, i, ox, oy)
            out += [(left, r, high - oy.value, k, abs(t - b)) for k in unicodedata.normalize("NFKC", c)]
    finally:
        tp.close()
    return out


def _read(chars: list) -> str:
    """The characters of one word, given from left to right, in the order they are read."""
    if not any(_AR.search(c[3]) or _EAST.search(c[3]) for c in chars):
        return _brackets("".join(c[3] for c in chars))
    s = re.sub(r"[^\W_](?:[^\W_]|[.,:/٬٫](?=[^\W_]))*", lambda m: m[0] if _AR.search(m[0]) else m[0][::-1], "".join(c[3] for c in chars[::-1]))
    s = re.sub(rf"([٪%])({_EAST.pattern}(?:{_EAST.pattern}|[٬٫])*)(?![٪%])", r"\2\1", s)
    return _brackets(s)


def _brackets(s: str) -> str:
    """Brackets are mirrored where a line runs from the right: ")750(" is (750)."""
    return s.translate({40: ")", 41: "("}) if 0 <= s.find(")") < s.find("(") else s


def _signs(line: list) -> list:
    """The letters of a line with their vowel signs on them, and a letter drawn twice in one place (heavy type) once."""
    out: list = []
    for c in line:
        twin = next((o for o in out[-3:] if o[3] == c[3] and min(o[1], c[1]) - max(o[0], c[0]) > 0.6 * min(o[1] - o[0], c[1] - c[0])), None)
        if not unicodedata.combining(c[3]) and twin is None:
            out.append(c)
    for m in line if out else ():
        if unicodedata.combining(m[3]):
            i = min(range(len(out)), key=lambda i: abs(out[i][0] + out[i][1] - m[0] - m[1]))
            left, right, base, letter, h = out[i]
            if m[3] not in letter:
                out[i] = (min(left, max(m[0], left - 0.1 * h)), max(right, min(m[1], right + 0.1 * h)), base, letter + m[3], h)
    return out or line


def in_order(words: list[Word]) -> str:
    """Words of one line, given from left to right, as the line is read: from the right when it is Arabic, with the Latin parts inside it from the left."""
    ar = sum(bool(_AR.search(w.text)) for w in words)
    if ar <= sum(bool(re.search("[A-Za-z]", w.text)) for w in words) and not (ar == 0 and any(_EAST.search(w.text) for w in words)):
        return " ".join(w.text for w in words)
    out, run = [], []
    for t in [*(w.text for w in reversed(words)), None]:
        if t is not None and re.search("[A-Za-z0-9]", t) and not _AR.search(t):
            run.append(t)
            continue
        out += run[::-1] if any(re.search("[A-Za-z]", x) for x in run) else run
        run = []
        if t is not None:
            out.append(t)
    return " ".join(out)


def page_text(page) -> str:
    return "\n".join(in_order(ln) for ln in page_lines(page))


_PAGE = re.compile(r"(?m)^(## Page (\d+))$\n")


def in_reading_order(path, text: str) -> str:
    """docread's text of a PDF, with every page of Arabic text or digits read again from where its letters stand. A page is changed only when both
    readings hold the same digits. A scanned page (its heading says so) stays."""
    from meshpool_harness import pdfium_lock as PL
    bits = _PAGE.split(text)
    todo = [k for k in range(1, len(bits), 3) if _AR.search(bits[k + 2]) or _EAST.search(bits[k + 2])]
    if not todo:
        return text
    with PL.document(path) as doc:
        for k in todo:
            body, sep, rest = bits[k + 2].partition("\n\n[")                          # what was read in a picture of the page comes after the text
            page = doc[int(bits[k + 1]) - 1]
            try:
                new = page_text(page)
            finally:
                page.close()
            if sorted(re.findall(r"\d", new)) == sorted(re.findall(r"\d", body)):
                bits[k + 2] = new + ("" if sep else "\n") + sep + rest
    return bits[0] + "".join(f"{bits[k]}\n{bits[k + 2]}" for k in range(1, len(bits), 3))
