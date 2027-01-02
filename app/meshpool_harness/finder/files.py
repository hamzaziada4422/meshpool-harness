"""The text of a file for the search: all of it when that is quick, never by sending anything anywhere or starting a
program. Pictures, scans, sound and video are found by their name: their words would have to come from a model or OCR."""
from __future__ import annotations

import re
from pathlib import Path

TEXT_MAX = 3_000_000                       # characters read of one file, about 1,500 pages: a second or two in the background
PDF_MAX = 600                              # pages read of one PDF
PDF_STEP = 40                              # at a time: the preview of the same file must not wait for all of them
ROWS = 50_000                              # rows of one sheet
FILE_MAX = 40 * 1024 * 1024
PLAIN = {".md", ".markdown", ".txt", ".csv", ".tsv", ".json", ".ts"}
PICTURES = {".png", ".jpg", ".jpeg", ".gif", ".svg"}
SHEETS = {".xlsx", ".xlsm", ".xltx"}
# What the reader says about a file ("3 slides", "## Page 2", "[12 formulas shown ...]"): only the document's words are searched
_READER = re.compile(r"(?m)^(?:\d+ (?:pages|slides)\b.*|Sheets: .*|## Page \d+.*|## Slide \d+:?[ \t]*(.*)|## Sheet: .* \(\d+ rows .*"
                     r"|Showing pages 1 to \d+; .*|\[(?:first \d+|\d+ formulas shown|tracked changes: |\.\.\. cut at |Note: ).*)\n?"
                     r"|(?<=\|) \[hidden row[^\]\n]*\]$")


def read(p: Path) -> tuple[str, bool]:
    """(the text, whether that is all of it)."""
    from meshpool_harness import docread, transcribe
    ext = p.suffix.lower()
    if ext in PICTURES | docread.IMAGE_EXT or transcribe.is_media(p):
        return "", True
    if p.stat().st_size > FILE_MAX:
        return "", False
    if ext in PLAIN:
        with open(p, "rb") as f:
            raw = f.read(4 * TEXT_MAX + 4)
        text = docread.decode_text(raw, cut=p.stat().st_size > len(raw))
        whole = p.stat().st_size <= len(raw) and len(text) <= TEXT_MAX
        return (text[:TEXT_MAX].replace(",", ", ") if ext == ".csv" else text[:TEXT_MAX]), whole
    text = docread._extract(p, TEXT_MAX, None, f"1-{PDF_STEP}" if ext == ".pdf" else None, "auto", "never") or ""
    if isinstance(text, docread.Unread) or text.startswith(docread._NOT_CACHED):      # "Could not read ..." is not its text
        return "", True
    whole = True
    if ext in docread.OOXML or ext == ".pdf":
        if not text.startswith("# "):                                   # nor is "report.pdf is password-protected."
            return "", True
        text = text.partition("\n\n[Figures] ")[0]
    if ext in SHEETS and "\n[first " in text:                           # a chat is given 200 rows of each sheet
        text = docread._xlsx(p, rows=ROWS)
        whole = f"\n[first {ROWS}" not in text
    elif ext == ".xls":
        text = docread._xls(p, rows=ROWS)
    elif ext == ".pdf":
        n = int((re.match(r"[^\n]*\n(\d+) pages", text) or [0, 0])[1])
        for a in range(PDF_STEP + 1, min(n, PDF_MAX) + 1, PDF_STEP):
            if len(text) > TEXT_MAX:
                break
            text += "\n" + docread._pdf(p, f"{a}-{a + PDF_STEP - 1}", "auto", "never").partition("\n")[2]
        whole = n <= PDF_MAX
    whole = whole and len(text) <= TEXT_MAX
    text = text.partition("\n")[2] if text.startswith("# ") else text
    return _READER.sub(lambda m: (m.group(1) or "") + "\n", text)[:TEXT_MAX], whole
