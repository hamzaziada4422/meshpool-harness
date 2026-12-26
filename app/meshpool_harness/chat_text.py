"""What meshpool's own agent is told in the Chat tab, in one place.

instructions()          the same for every chat and every message: defaults/chat/instructions.md. It is the system prompt,
                        so nothing in it is said again in a hidden note.
file_note(caps, asked)  only what is about this message: which file it asks for and what is special about that kind.
folder_note(root)       a chat with no folder of the person's: the folder is its own.

Before (Dec 2026) a chat got a coding agent's instructions and five notes that took them back: "You are a coding agent"
and "someone who is not a developer", "write it yourself with python-docx" and "make this file with the office tools",
"reply with its full path" and "no paths". The Code tab and the agents meshpool does not run itself keep their own
texts (defaults/engines/codex, assistant.py, capabilities.WORK_RULES).
"""
from __future__ import annotations

import functools
import re

from meshpool_harness import config as C
from meshpool_harness.capabilities import SEP, one_slide_note

INCOGNITO = "This chat is incognito: do not call memory_save or project_note."


@functools.lru_cache(maxsize=1)
def instructions() -> str:
    """The text after the file's comment. The file ships with the app: a missing one is a broken install, said at once."""
    text = (C.APP / "defaults" / "chat" / "instructions.md").read_text(encoding="utf-8")
    return re.sub(r"\A\s*<!--.*?-->\s*", "", text, count=1, flags=re.S).rstrip()


# Per kind of file: only what the tools' own descriptions and the instructions do not say. Each line was put there by a
# real failure: a slide drawn as a PNG (release report, Nov 2026), typed totals and a home-made Checks sheet reported as
# the check (Edita). A new deck is written by the model itself, in one script, and looked at by it (owner, 26 Dec 2026:
# work as Claude Cowork and ChatGPT Work do); the slides engine only draws in a company look set up in Settings.
KIND = {
    "presentation": ("a PowerPoint deck",
                     "When they have a deck like it (last month's, another client's, a template), copy that file and change its "
                     "words, figures and charts with edit_office_file or python-pptx: it keeps its look. Else write it "
                     "yourself in one Python script with the page parts below. A slide is a .pptx, never a picture drawn with code."),
    "document": ("a Word document", ""),
    "spreadsheet": ("an Excel workbook",
                    "Write it in one script: inputs in their own cells, every total a live formula, no number typed "
                    "inside a formula. In a budget read every column of their table: what they own, give away or "
                    "throw out is not bought, so it is not in the total; say which rows were priced. Then recalc_and_read when you have it. A checks sheet you made yourself does "
                    "not replace meshpool's check."),
    "pdf": ("a PDF", "Use make_pdf when you have it."),
}
# The page parts of a new deck (defaults/skills/slides/deck.py): what the model needs to write the script in one go.
PAGES = """
First read what they sent and settle each page: one page, one message, and the title says it in a sentence. The answer comes first. Only facts they gave or files show; work figures out in the script, once, so each has one value on every page. As many pages as they asked for, else as few as carry it.
from deck import Deck     # deck.py is in $TMPDIR: save the script there and run it from this folder
d = Deck(colors={{"main": "1F6F68", "dark": "183A37", "mark": "C8553D"}}, font="Calibri", rtl=False)   # colours that suit them and the subject
d.cover(title, under); d.section(title); p = d.page(title, source="where the figures come from", notes="")
Boxes, side by side or stacked: a, b = p.body.cols(3, 2); top, low = p.body.rows(1, 2)
p.bars(a, names, {{"Budget": [..], "Actual": [..]}}, title="Revenue, EUR million", fmt="#,##0.0", highlight=None, stacked=False, across=False); p.line(a, names, series, title="", fmt="", low=None)
p.bridge(a, [("Budget", 10.5), ("Price", -1.6), ("Actual", 8.9)], title="")   # ("Costs", 0.4, "bad"): a rise that hurts
p.table(b, rows, widths=None, total=False, mark=[])
p.bullets(b, "**Price** fell in May", "..", head=""); p.text(b, "..", head=""); p.callout(b, "..", head="Decision"); p.numbers(top, ("8.9m", "EBITDA", "budget 10.5"), ..); p.steps(low, ("By 12 May", "Call the bank"), ..); p.picture(b, file, about="")
p.slide is the python-pptx slide for anything else. d.save("Name.pptx") prints what overlaps or does not fit.
Fix that, then look at every page with view_output as its reader would: is the message proved, is anything cut, crowded, empty or wrong? Fix it in the script once, look again at the pages you changed, and stop.
To change a deck you made here, change that page in its script and run it again; if they have edited the file since, or the script is gone, change the file itself with python-pptx.
"""
DCF = (" For a DCF follow the kit in order: fetch the financials, init and build, fill the open inputs from one research "
       "pass, build again, recalculate and read once. research_pack is for a DCF or comps workbook only.")
# SpreadsheetBench sb-374-31 and the volatile dates (tests/test_volatile_date_check.py): the request's own year stays.
EDIT = (SEP + "[meshpool] This message changes a file that exists. Change that file and do not rebuild it. A year, date or "
        "label the message names stays as written in a formula, never TODAY() or NOW(). Check a changed formula by "
        "reading it, and recalculate only when computed values are asked for. Tracked changes and comments in Word: "
        "edit_office_file.")


LOOK = ("Their company look is set up in meshpool and make_deck draws in it: call it at once with the person's words and "
        "facts, brief_ok=true and save_as the file name. Slides for a deck they have: add_slides, once.")


def company_look() -> bool:
    """The person set up their company's slide look in Settings: make_deck draws in it, a script of the model does not."""
    try:
        from engines.forge import brand as BRAND
        return bool(BRAND.active())
    except Exception:  # noqa: BLE001 - no look that can be read is no look
        return False


def file_note(caps, asked: str = "") -> str:
    """The note for a message that asks for a file; "" for any other. The last sentence is for a request that was read
    wrong (Maya, round 4: "it's the PDF in this folder, how much do I owe?")."""
    if list(caps or []) == ["edit"]:
        return EDIT
    kinds = [c for c in caps or [] if c in KIND]
    if not kinds:
        return ""
    how = " ".join(KIND[c][1] for c in kinds if KIND[c][1])
    if "presentation" in kinds and not company_look():
        how += PAGES.format()
    elif "presentation" in kinds:
        how = how.replace(KIND["presentation"][1], LOOK)
    if "spreadsheet" in kinds:
        from meshpool_harness import dcf_agent as DCFA
        how += DCF if DCFA.asks(asked) else ""
    return (SEP + f"[meshpool] This may ask for a new file ({', '.join(KIND[c][0] for c in kinds)}): the message itself decides. " + (how + " " if how else "")
            + (one_slide_note(asked).strip() + " " if "presentation" in kinds else "").lstrip()
            + "If it does not ask for a new file, ignore this note.")


def folder_note(root) -> str:
    """Said once, with the chat's first message: the chat works in a folder of its own (0.0.43), whose path is in the
    environment block. Nothing in a folder the person chose."""
    from meshpool_harness import project_store as PS
    if not root or not PS.is_scratch(str(root)):
        return ""
    return ("[meshpool] The current folder is this chat's own: create, change and delete files in it without asking. The "
            "person finds what you save there in the chat's files.")
