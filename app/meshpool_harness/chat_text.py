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
import sys
from pathlib import Path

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
                     "When they have a deck like it (last month's, a template), copy that file and change its "
                     "words, figures and charts with edit_office_file or python-pptx. Else write "
                     "one Python script with the page parts below. A slide is a .pptx, never a picture drawn with code; "
                     "a picture they want is made from it with convert_document."),
    "document": ("a Word document", ""),
    "spreadsheet": ("an Excel workbook",
                    "Write it in one script with $TMPDIR/sheet.py; read its first 30 lines. "
                    "Inputs in their own cells, every total a live formula, no number typed inside a formula. In a budget read every column of their table: "
                    "what they own, give away or throw out stays out of the total; say which rows were priced. Then recalc_and_read when you have it. "
                    "A checks sheet of yours does not replace meshpool's check. Only a result that rests on assumptions also needs "
                    "$TMPDIR/finance-work.md, \"How a workbook ends\"."),
    "pdf": ("a PDF", "Of a file that is there already (\"that as a PDF\"): convert_document on it, so it looks the same. "
                     "make_pdf is for a new text."),
}
# The page parts of a new deck: what the model needs to write the script in one go. Written once, in the skill.
PAGES = "\n" + (C.APP / "defaults" / "skills" / "slides" / "SKILL.md").read_text(encoding="utf-8").split("## Write it\n\n", 1)[1]



def guides() -> dict:
    """{name: file} of the finance guides: finance-work, which every finance job reads first, and the one guide for each
    job that it lists. The model chooses, after it has read the request and its attachments; no words are matched."""
    base = C.APP / "defaults" / "skills"
    first = base / "finance-work" / "SKILL.md"
    names = re.findall(r"^- (finance-[a-z-]+): ", first.read_text(encoding="utf-8"), re.M)
    return {"finance-work": first, **{n: base / n / "SKILL.md" for n in names}}


def named_guides() -> dict:
    """guides(), and every other skill that one of these pages names, or a page named there: {name: file}. A chat has no tool that
    opens a skill, so what a page names has to lie beside its scripts."""
    found = guides()
    others = [d.name for d in sorted((C.APP / "defaults" / "skills").iterdir()) if "-" in d.name and (d / "SKILL.md").is_file()]
    todo = list(found.values())
    for f in todo:                                        # grows while it is read
        words = set(re.findall(r"\w[\w-]*\w", f.read_text(encoding="utf-8").split("\n---\n", 1)[1]))
        for n in others:
            if n not in found and n in words:
                found[n] = C.APP / "defaults" / "skills" / n / "SKILL.md"
                todo.append(found[n])
    return found


def _parts(name: str, text: str) -> dict:
    """{file name: text} of one page. A command's output is shown whole up to MAX_TOOL_CHARS, after that without its middle, so a
    longer page is cut between its sections into parts that name the next one."""
    from meshpool_harness.core.tools import MAX_TOOL_CHARS
    room, parts = MAX_TOOL_CHARS - 200, [""]              # 200: the line that names the next part, and what the command adds
    for bit in re.split(r"^(?=## )", text, flags=re.M):
        if parts[-1] and len(parts[-1]) + len(bit) > room:
            parts.append("")
        parts[-1] += bit
    names = [name if i == 1 else f"{name}-{i}" for i in range(1, len(parts) + 1)]
    return {n: part + (f'\nNot the end: go on with `cat "$TMPDIR/{then}.md"`\n' if then else "")
            for n, part, then in zip(names, parts, [*names[1:], ""])}


def lay_out(folder) -> None:
    """Puts the page parts, their guide and the finance guides into a chat's throwaway folder, where its scripts run."""
    import shutil
    base = C.APP / "defaults" / "skills" / "slides"
    shutil.copy(base / "deck.py", folder)
    shutil.copy(base.parent / "excel-model" / "sheet.py", folder)
    (Path(folder) / "kit").mkdir(exist_ok=True)              # where dcf-model.md says it is; a DCF by hand is refused (check_guard)
    shutil.copy(base.parent / "dcf-model" / "kit" / "dcf_kit.py", Path(folder) / "kit")
    for name, f in {"slides": base / "SKILL.md", **named_guides()}.items():
        _, body = f.read_text(encoding="utf-8").split("\n---\n", 1)
        for part, words in _parts(name, body.lstrip("\n")).items():
            (Path(folder) / f"{part}.md").write_text(words, encoding="utf-8")


DCF = (" For a DCF follow the kit ($TMPDIR/dcf-model.md) in order: fetch the financials, init and build, fill the open inputs from one research "
       "pass, build again, recalculate and read once. research_pack is for a DCF or comps workbook only.")
# SpreadsheetBench sb-374-31 and the volatile dates (tests/test_volatile_date_check.py): the request's own year stays.
EDIT = (SEP + "[meshpool] This message changes a file that exists. Change that file and do not rebuild it; another file they also "
        "ask for is made new. A year, date or label the message names stays as written in a formula, never TODAY() or NOW(). "
        "When figures move, recalculate once, store the values, and say what moved and why. Tracked changes and comments in "
        "Word: edit_office_file.")


LOOK = ("Their company look is set up in meshpool and make_deck draws in it: call it at once with the person's words and "
        "facts, brief_ok=true and save_as the file name. Slides for a deck they have: add_slides, once.")


def company_look() -> bool:
    """The person set up their company's slide look in Settings: make_deck draws in it, a script of the model does not."""
    try:
        from engines.forge import brand as BRAND
        return bool(BRAND.active())
    except Exception:  # noqa: BLE001 - no look that can be read is no look
        return False


def deck_way() -> str:
    """How an agent other than meshpool's own makes a deck: the same way, with the page parts where it can read them (their
    skills folder) and a Python that has python-pptx. Its shell has no throwaway folder of ours."""
    if company_look():
        return LOOK
    from meshpool_harness import skills as SK
    at = next((d for d in (SK.folder() / "slides", C.APP / "defaults" / "skills" / "slides") if (d / "deck.py").is_file()))
    first, rest = re.split(r"^.*from deck import Deck.*\n", PAGES, maxsplit=1, flags=re.M)
    return (KIND["presentation"][1] + first + f"import sys; sys.path.insert(0, {str(at)!r}); from deck import Deck"
            f"     # run the script with {sys.executable or 'python3'}\n" + rest)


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
        how += PAGES
    elif "presentation" in kinds:
        how = how.replace(KIND["presentation"][1], LOOK)
    if "spreadsheet" in kinds:
        from meshpool_harness import dcf_agent as DCFA
        how += DCF if DCFA.asks(asked) else ""
    return (SEP + f"[meshpool] This may ask for a new file ({', '.join(KIND[c][0] for c in kinds)}): the message itself decides. " + (how + " " if how else "")
            + (one_slide_note(asked).strip() + " " if "presentation" in kinds else "").lstrip()
            + "If it does not ask for a new file, ignore this note.")


# A digit read wrong in a photo of a balance sheet stays wrong in every file made from it, and no total shows it when the line
# beside it is blurred (27 Dec 2026: the same two digits in three runs). The Windows and Linux apps put their own reader's text
# in the message (ui/agent_api._image_text); it had both right, and nothing said what it is good for.
def picture_note(read: bool) -> str:
    """Goes with a message that holds pictures. read: the message also holds their text, read by the app. It asked for an
    enlarged second look at every digit the two read differently; the look kept the wrong digit each time, and two figures
    went into a bank's sheet against a text that had them right (27 Dec 2026). So the text goes first."""
    if not read:
        return (SEP + "[meshpool] If figures from an attached picture go into your answer or a file: digits in a photo are easily misread. "
                "Before you use them, cut each column of figures out, enlarge four times and look at again. Add up every total. "
                "Say which figure no total proves.")
    return (SEP + "[meshpool] If figures from an attached picture go into your answer or a file, take them from the text marked OCR above, "
            "digit for digit, also where you see another digit: one digit in a photo is easily misread by eye, and a second look brings "
            "the first reading back. Use yours only where a total printed on the page fits it and not the text's. The text drops zeros, signs "
            "and commas: a figure with a letter or a gap in it you read yourself, from an enlarged cut. [A or B] means it was read two "
            "ways. 'from the total; looks like' means only that figure closes a total of its column: where you plainly see the other one, the "
            "page itself doesn't add up, and you say so. Add up every total. Say which figure no total proves.")


def folder_note(root) -> str:
    """Said once, with the chat's first message: the chat works in a folder of its own (0.0.43), whose path is in the
    environment block. Nothing in a folder the person chose."""
    from meshpool_harness import project_store as PS
    if not root or not PS.is_scratch(str(root)):
        return ""
    return ("[meshpool] The current folder is this chat's own: create, change and delete files in it without asking. The "
            "person finds what you save there in the chat's files.")
