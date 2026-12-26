"""A request for a file ends with that file. Owner, Dec 2026: "I cannot reliably ask any model or the desktop app to
write me [a file] ... I'm not sure if it's actually going to work ... This is unacceptable."

Which files a message asks for stands on the chat's job sheet once a model has read it (engines/review/job.py). After a turn that ended without one:
1. once, meshpool sends the agent back with WRITE_NEXT: save the file now;
2. if that turn saves nothing either, meshpool saves the agent's own reply as the file itself (a Word document or a
   PDF from its text; a workbook from the tables in it) and says so. A deck is never faked from a reply: the user is
   told plainly that no deck was saved.
Never after Stop, an error, or a reply that waits for the person's answer; the reader of the reply says whether it does.
When nobody has read the message (no model for it, no answer, too late) its words decide nothing: the agent is asked OWED, unseen by the person. If it
owes a file, it is sent back once. Nothing is made from its reply and nothing is called missing; the person can save the reply from its own menu.
MH_FILE_NET=0 turns it off."""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

WRITE_NEXT = ("[meshpool, not the person] The file this request asks for has not been saved. Save it now in this chat's "
              "folder (not just in your reply), then give its name.")

# Where nobody could read the request, its words do not say either whether a file is owed: the agent knows, so it is asked, and the person does not see it.
OWED = ("[meshpool, not the person] A question about this chat that the person does not see. Do nothing and use no tool. Files made for the last message: {made}. "
        "Did the person ask for a file that you have not made, and could you make it now without an answer from them? Reply with one word: OWED if so, DONE if not.")

ASK = True      # off in the tests whose agent is written down: it has no answer for this question

KINDS = {   # capability -> the file types that satisfy it
    "spreadsheet": (".xlsx", ".xlsm", ".xls", ".ods", ".csv"),
    "document": (".docx", ".doc", ".odt", ".pdf", ".rtf"),
    "presentation": (".pptx", ".ppt", ".odp", ".key"),
    "pdf": (".pdf",),
}
WORDS = {"spreadsheet": "workbook", "document": "Word document", "presentation": "deck", "pdf": "PDF"}


def ours(text: str) -> bool:
    """A message of this module to the agent, not one of the person's."""
    return str(text or "").strip().startswith(WRITE_NEXT[:40])


def on() -> bool:
    return os.environ.get("MH_FILE_NET", "1").strip().lower() not in ("0", "off", "false", "no")


_OF_SHEET = {"workbook": "spreadsheet", "document": "document", "deck": "presentation", "pdf": "pdf"}


def wanted(sheet: dict | None, still: bool = False) -> list[str]:
    """The kinds of file the message asks for, by the chat's job sheet. still: without the files that are there, stand elsewhere, may be there or were
    left out for a reason."""
    lines = [f for f in sheet["files"] if f["state"] != "dropped" and not f.get("optional")] if sheet and sheet["now"] else []
    return list(dict.fromkeys(_OF_SHEET[f["kind"]] for f in lines if f["kind"] in _OF_SHEET
                              and not (still and (f["path"] or f.get("held") or f.get("maybe") or f.get("closed")))))


def owes(answer: str) -> bool:
    """The agent's answer to OWED. Anything but the one word means no."""
    said = [w.strip(" .,;:!*\"'") for w in str(answer or "").upper().split()]
    return "OWED" in said and "DONE" not in said


def known(chat: str) -> dict | None:
    """The chat's job sheet, when a model has read the request."""
    from engines.review import job
    sheet = job.load(chat) if chat else None
    return sheet if sheet and sheet["from"] == "model" and sheet["read"] else None


def missing(kinds: list[str], wrote: list[str]) -> list[str]:
    """The kinds asked for that no saved file satisfies."""
    exts = {Path(w).suffix.lower() for w in wrote}
    return [k for k in kinds if not exts & set(KINDS[k])]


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


def title(reply: str, what: str = "") -> str:
    """The file's name: the text's own title, what the job sheet calls the file, or how the text begins. Never the person's message: a landlord got
    "hello can you tell me whos paid the rent this month.pdf"."""
    m = re.search(r"(?m)^#\s+(.+)$", reply or "")
    first = next((ln.strip() for ln in str(reply or "").splitlines() if ln.strip() and not ln.lstrip().startswith("|")), "")
    t = m.group(1) if m else what[:1].upper() + what[1:] if what else re.split(r"(?<=[.!?\u061f\u3002])(?:\s|$)", first)[0].rstrip(".:\u3002")
    t = re.sub(r'[\\/:*?"<>|#`*_]+', " ", t).strip()
    return re.sub(r"\s+", " ", t)[:60].strip() or "Document"


def _tables(md: str) -> list[list[list[str]]]:
    """Markdown pipe tables in the reply, as rows of cells."""
    out, cur = [], []
    for line in (md or "").splitlines():
        s = line.strip()
        if s.startswith("|") and s.count("|") >= 2:
            cells = [c.strip() for c in s.strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                continue
            cur.append(cells)
        elif cur:
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return [t for t in out if len(t) >= 2]


def _num(v: str):
    s = v.replace(",", "").replace("$", "").replace("€", "").replace("£", "").strip()
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    pct = s.endswith("%")
    s = s.rstrip("%")
    try:
        x = float(s)
    except ValueError:
        return v
    x = -x if neg else x
    return x / 100 if pct else x


def _free(path: Path) -> Path:
    if not path.exists():
        return path
    for i in range(2, 100):
        q = path.with_name(f"{path.stem} ({i}){path.suffix}")
        if not q.exists():
            return q
    return path.with_name(f"{path.stem} {int(time.time())}{path.suffix}")


def _workbook(path: Path, tables: list) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Border, Font, Side
    wb = Workbook()
    wb.remove(wb.active)
    for n, t in enumerate(tables, 1):
        ws = wb.create_sheet(f"Table {n}" if len(tables) > 1 else "Data")
        for r, row in enumerate(t, 1):
            for c, v in enumerate(row, 1):
                cell = ws.cell(r, c, v if r == 1 else _num(v))
                if r == 1:
                    cell.font = Font(bold=True)
                    cell.border = Border(bottom=Side(style="thin"))
                elif isinstance(cell.value, float) and "%" in v:
                    cell.number_format = "0.0%"
        for c in range(1, max(len(r) for r in t) + 1):
            ws.column_dimensions[ws.cell(1, c).column_letter].width = 18
        ws.freeze_panes = "A2"
    wb.save(path)


def _office(fn_name: str, folder: Path, markdown: str, filename: str, title: str) -> Path | None:
    """make_document / make_pdf of meshpool's office server, run here for this chat's folder."""
    from meshpool_harness.agent import office_mcp_server as O
    old = getattr(O._CALL, "project", None)
    O._CALL.project = str(folder)
    try:
        kw = {"_clarity": False} if fn_name == "make_document" else {}
        res = getattr(O, fn_name)(markdown, filename=filename, title=title, **kw)
    finally:
        O._CALL.project = old
    if isinstance(res, tuple) and len(res) > 1 and res[1]:
        return None
    m = re.search(r"([^\s:]+?\.(?:docx|pdf))\b", str(res[0] if isinstance(res, tuple) else res))
    for cand in ((folder / Path(m.group(1)).name) if m else None, folder / filename):
        if cand is not None and cand.is_file():
            return cand
    return None


def substance(reply: str) -> bool:
    """The reply holds the work itself, not a line about it: a table, headings or lists, or a few paragraphs. "I saved
    it as Budget.xlsx" is never saved as a document."""
    body = str(reply or "").strip()
    if _tables(body) or len(re.findall(r"(?m)^\s*(#{1,4}\s|[-*]\s|\d+[.)]\s)", body)) >= 3:
        return True
    return len(body) >= 600 and body.count("\n") >= 2


def save_reply(folder: Path, kinds: list[str], name: str, reply: str, anyhow: bool = False) -> list[Path]:
    """The agent's reply saved as the files asked for, called `name`. Returns what was saved. anyhow: also a reply that is only a line."""
    saved = []
    body = str(reply or "").strip()
    if not body or not (anyhow or substance(body)):
        return saved
    for k in kinds:
        try:
            if k == "spreadsheet":
                tables = _tables(body)
                if tables:
                    p = _free(folder / f"{name}.xlsx")
                    _workbook(p, tables)
                    saved.append(p)
            elif k == "document":
                p = _office("make_document", folder, body, _free(folder / f"{name}.docx").name, name)
                if p:
                    saved.append(p)
            elif k == "pdf":
                p = _office("make_pdf", folder, body, _free(folder / f"{name}.pdf").name, name)
                if p:
                    saved.append(p)
        except Exception as e:  # noqa: BLE001 - one kind failing never stops the others
            from meshpool_harness.core.swallowed import swallowed
            swallowed(e, "file_net.save_reply")
    return saved
