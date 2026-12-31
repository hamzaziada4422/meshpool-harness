"""A request for a file ends with that file. Owner, Dec 2026: "I cannot reliably ask any model or the desktop app to
write me [a file] ... I'm not sure if it's actually going to work ... This is unacceptable."

After a turn whose message asked meshpool to make a spreadsheet, a Word document, a deck or a PDF (capabilities.needs:
a question about a file the user has does not count), and that ended without saving a file of that kind:
1. once, meshpool sends an outside agent back with WRITE_NEXT: save the file now;
2. if that turn saves nothing either, the user is told plainly that no file was saved. A file is never made from the
   reply: the words of a request are only a guess at what was asked, and a wrong one left letters nobody wanted
   beside the right files (two of six people, 26 Dec 2026).
Never after Stop, an error, or a reply that asks the user something (the agent is waiting for an answer).
MH_FILE_NET=0 turns it off."""
from __future__ import annotations

import os
import re
from pathlib import Path

WRITE_NEXT = ("[meshpool, not the person] The file this request asks for has not been saved. Save it now in this chat's "
              "folder (not just in your reply), then give its name.")

KINDS = {   # capability -> the file types that satisfy it
    "spreadsheet": (".xlsx", ".xlsm", ".xls", ".ods", ".csv"),
    "document": (".docx", ".doc", ".odt", ".pdf", ".rtf"),
    "presentation": (".pptx", ".ppt", ".odp", ".key"),
    "pdf": (".pdf",),
}
WORDS = {"spreadsheet": "workbook", "document": "Word document", "presentation": "deck", "pdf": "PDF"}


def on() -> bool:
    return os.environ.get("MH_FILE_NET", "1").strip().lower() not in ("0", "off", "false", "no")


def wanted(text: str) -> list[str]:
    """The kinds of file the message asks meshpool to make, or []."""
    try:
        from meshpool_harness import capabilities as CAP
        return [c for c in CAP.needs(CAP._ATTACHED.sub(" ", str(text or ""))) if c in KINDS]      # what is attached is there already
    except Exception:  # noqa: BLE001 - never blocks a turn
        return []


def missing(kinds: list[str], wrote: list[str]) -> list[str]:
    """The kinds asked for that no saved file satisfies."""
    exts = {Path(w).suffix.lower() for w in wrote}
    return [k for k in kinds if not exts & set(KINDS[k])]


def named_not_saved(evs: list, kinds: list[str]) -> list[str]:
    """The files of the kinds asked for that the turn's reply names as made and that are not on disk (deliver.py)."""
    exts = {x for k in kinds for x in KINDS[k]}
    rows = [e for e in evs if e.get("type") == "files"][-1:]
    return [Path(str(m)).name for e in rows for m in e.get("missing") or [] if Path(str(m)).suffix.lower() in exts][:3]


def written_since(folder: Path, since: float) -> list[str]:
    """Files under folder changed since `since` (Undo off: no checkpoint journal to ask)."""
    out, seen = [], 0
    skip = {".meshpool", ".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", "target"}
    try:
        for dirpath, dirs, files in os.walk(folder):
            dirs[:] = [d for d in dirs if d not in skip]
            for f in files:
                seen += 1
                p = Path(dirpath) / f
                try:
                    if p.stat().st_mtime >= since - 1:
                        out.append(str(p.relative_to(folder)))
                except OSError:
                    continue
            if seen > 20000 or len(out) > 500:
                break
    except OSError:
        pass
    return out


GO_ON = "Go ahead, do not wait for me. This chat is in Bypass"    # sent up to 0.0.53: kept to know it in saved chats


def asks_back(reply: str) -> bool:
    """The reply ends on a question to the user: the agent is waiting for an answer, not done."""
    tail = str(reply or "").strip()[-400:]
    return bool(re.search(r"\?\s*(?:\*\*)?\s*$", tail)) or bool(
        re.search(r"(?i)\b(?:which (?:one|option|would you)|do you want me to|should i|shall i|could you (?:share|send|"
                  r"confirm)|please (?:confirm|share|send|upload|attach))\b", tail))
