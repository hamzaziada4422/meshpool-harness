"""Faults the standing hunt found, round 8: each test does what the person did."""
from __future__ import annotations

import builtins
import errno
import io
import json
import os
import shutil
from pathlib import Path

import docx
import pytest
from docx.oxml.ns import qn
from pptx import Presentation
from test_hunt_b6 import shared  # noqa: F401

from meshpool_harness import agent_import as AI
from meshpool_harness.agent import mcp_assist as MA
from meshpool_harness.agent import office_mcp_server as S
from meshpool_harness.agent import word_edit as WE
from meshpool_harness.core import toolerr


def letter(folder, *lines, name="Contract.docx"):
    d = docx.Document()
    for t in lines:
        d.add_paragraph(t)
    d.save(folder / name)
    return folder / name


def reads(f):
    return ["".join(t.text or "" for t in p.iter(qn("w:t"))) for p in docx.Document(f).element.body.iter(qn("w:p"))]


# ---------- a tracked insertion says where it landed ----------

@pytest.mark.parametrize("first,find,new,now", [
    ("2. Term. The term is two years.", "2. Term.", "2a. Notice. Either party may leave.",
     "2. Term.2a. Notice. Either party may leave. The term is two years."),
    ("The fee is 200 per month.", "per month", " (excluding VAT)", "The fee is 200 per month (excluding VAT)."),
    ("المادة الثانية: السعر ٥٠٠ جنيه.", "المادة الثانية", " مكرر", "المادة الثانية مكرر: السعر ٥٠٠ جنيه."),
])
def test_a_tracked_insertion_inside_a_paragraph_is_shown_as_it_reads(shared, first, find, new, now):  # noqa: F811
    f = letter(shared, first, "3. Fees are EUR 500.")
    said, bad = S.edit_office_file(str(f), [{"op": "tracked_insert_after", "find": find, "text": new}])
    assert not bad and reads(f) == [now, "3. Fees are EUR 500."]
    assert f"now reads {now!r}" in said and "begins with a line break" in said


@pytest.mark.parametrize("br", ["\n", "\r\n", " \n"])
def test_a_tracked_text_after_a_line_break_is_its_own_paragraph(shared, br):  # noqa: F811
    f = letter(shared, "2. Term. The term is two years.", "3. Fees are EUR 500.")
    said, bad = S.edit_office_file(str(f), [{"op": "tracked_insert_after", "find": "2. Term.", "text": br + "2a. Notice."}])
    assert not bad and reads(f) == ["2. Term. The term is two years.", "2a. Notice.", "3. Fees are EUR 500."]
    assert "now reads" not in said and "begins with a line break" in WE.OPS


def test_a_long_tracked_insertion_shows_both_of_its_ends(shared):  # noqa: F811
    f = letter(shared, "A" * 90 + " here. " + "B" * 90)
    said, _ = S.edit_office_file(str(f), [{"op": "tracked_insert_after", "find": "here.", "text": " Start" + " word" * 80 + " end."}])
    assert "here. Start word" in said and "word end. BBB" in said and len(said) < 900


# ---------- what `meshpool import agents` leaves behind ----------

@pytest.fixture()
def claude(tmp_path, monkeypatch):
    """The home of somebody who used Claude Code, without anything of it that meshpool can't take."""
    home = tmp_path / "user"
    (home / ".claude").mkdir(parents=True)
    for k in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(k, str(home))
    (home / ".claude/CLAUDE.md").write_text("Always answer in British English.")
    return home / ".claude"


@pytest.mark.parametrize("how", [["--dry-run"], ["--yes"], []])
def test_import_says_which_deny_rules_commands_and_sub_agents_stay_behind(claude, capsys, how):
    (claude / "commands/team").mkdir(parents=True)
    (claude / "agents").mkdir()
    (claude / "commands/month-end.md").write_text("Close the month")
    (claude / "commands/team/rotate-token.md").write_text("x")
    (claude / "agents/clerk.md").write_text("You are a clerk")
    (claude / "settings.json").write_text(json.dumps({"permissions": {"deny": ["Bash(git push:*)", "Read(./.env)", 7]}}))
    (claude / "settings.local.json").write_text(json.dumps({"permissions": {
        "deny": ["Bash(git push:*)", "Bash(curl -H sk-live-abcdefgh12345678)"], "ask": ["WebFetch"]}}))
    assert AI.cli(how) == 0
    said = [x for x in capsys.readouterr().out.splitlines() if x.startswith("Not taken over from Claude Code: ")]
    assert [x.split("Code: ")[1].split(". ")[0].rstrip(".") for x in said] == [
        "3 deny rules: Bash(git push:*), Read(./.env), (one with a key in it)", "1 ask rule: WebFetch",
        "2 commands: month-end, rotate-token", "1 sub-agent: clerk"]
    assert "They do not hold in meshpool" in said[0] and "It does not hold" in said[1] and "abcdefgh" not in "".join(said)


@pytest.mark.parametrize("settings", [None, "{broken", "[]", '{"permissions": []}', '{"permissions": {"deny": "Bash"}}', '{"permissions": {"deny": []}}'])
def test_import_says_nothing_of_what_is_not_there(claude, capsys, settings):
    (claude / "commands").mkdir()
    (claude.parent / ".codex").mkdir()
    (claude.parent / ".codex/AGENTS.md").write_text("Use tabs.")
    if settings:
        (claude / "settings.json").write_text(settings)
    assert AI.cli(["--dry-run"]) == 0
    assert "Not taken over" not in capsys.readouterr().out
    assert [a["not_taken"] for a in AI.scan()["agents"]] == [[], []]


# ---------- a full disk ----------

class Full:
    """A disk with no room: whatever is written under `folder` breaks off after some bytes."""

    def __init__(self, monkeypatch, folder, code=errno.ENOSPC):
        self.on, real = True, builtins.open

        def opened(f, mode="r", *a, **k):
            fh = real(f, mode, *a, **k)
            if self.on and set(mode) & set("wax+") and (isinstance(f, int) or Path(f).parent == folder):
                fh.write(b"%PDF-1.7 half" if "b" in mode else "half")
                fh.flush()
                fh.close()
                raise OSError(code, os.strerror(code))
            return fh
        for m in (builtins, io):
            monkeypatch.setattr(m, "open", opened)
        monkeypatch.setattr(os, "fdopen", opened)
        real_rename = os.rename
        monkeypatch.setattr(os, "rename", lambda a, b, **k: (_ for _ in ()).throw(OSError(errno.EXDEV, "another disk"))
                            if Path(b).parent == folder else real_rename(a, b, **k))
        monkeypatch.setattr(shutil, "_fastcopy_sendfile", lambda *a: (_ for _ in ()).throw(shutil._GiveupOnFastCopy()), raising=False)


def office(monkeypatch):
    """LibreOffice that makes a PDF of its own each time."""
    from meshpool_harness import lo_session
    n = []

    def convert(exe, src, to, out, *a, **k):
        n.append(1)
        made = Path(out) / f"{Path(src).stem}.{to}"
        made.write_bytes(b"%PDF-1.7 whole " + str(len(n)).encode())
        return made
    monkeypatch.setattr(lo_session, "convert", convert)
    monkeypatch.setattr(S, "_soffice", lambda: "soffice")


@pytest.mark.parametrize("code,why", [(errno.ENOSPC, "the disk is full"), (errno.EACCES, "the folder does not allow saving there")])
@pytest.mark.parametrize("src,to", [("Preise.docx", "pdf"), ("Preise.md", "pdf"), ("Preise.md", "docx")])
def test_a_conversion_that_can_not_be_saved_leaves_no_file(shared, monkeypatch, src, to, code, why):  # noqa: F811
    office(monkeypatch)
    if src.endswith("md"):
        (shared / src).write_text("# Preise\n\nBrot 4,20")
    else:
        letter(shared, "Brot 4,20", name=src)
    full = Full(monkeypatch, shared, code)
    said, bad = S.convert_document(str(shared / src), to)
    assert bad and why in said and [p.name for p in shared.iterdir()] == [src]
    assert "3 times" not in MA.classify(said, True)[1] and toolerr.STUCK in said
    full.on = False                                         # room again: it is made under the name asked for
    assert not S.convert_document(str(shared / src), to)[1] and (shared / f"Preise.{to}").stat().st_size > 10


@pytest.mark.parametrize("src", ["Preise.docx", "Preise.md"])
def test_an_earlier_conversion_is_never_lost_on_a_full_disk(shared, monkeypatch, src):  # noqa: F811
    office(monkeypatch)
    f = letter(shared, "Brot 4,20", name=src) if src.endswith("docx") else shared / src
    if src.endswith("md"):
        f.write_text("# Preise\n\nBrot 4,20")
    assert not S.convert_document(str(f), "pdf")[1]
    was = (shared / "Preise.pdf").read_bytes()
    Full(monkeypatch, shared)
    assert S.convert_document(str(f), "pdf")[1]
    assert (shared / "Preise.pdf").read_bytes() == was and len(list(shared.iterdir())) == 2


def test_other_failures_are_still_tried_again():
    assert "up to 3 times" in MA.classify("LibreOffice could not convert x.docx: it ended", True)[1]
    said = toolerr.describe(OSError(errno.ENOSPC, "No space left on device"), "edit_office_file", "Could not edit Plan.xlsx: ")
    assert said.startswith("Could not edit Plan.xlsx: the disk is full.") and MA.classify(said, True)[1] == ""


# ---------- the copy of a slide, changed in the same call ----------

@pytest.mark.parametrize("layout", [1, 6])
def test_the_copy_of_a_slide_takes_the_steps_after_it(shared, layout):  # noqa: F811
    """"title of slide 2 set", and the copy still had the old one."""
    d = Presentation()
    s = d.slides.add_slide(d.slide_layouts[layout])
    (s.shapes.title or s.shapes.add_textbox(0, 0, 4000000, 900000)).text_frame.text = "Old"
    d.save(shared / "Board.pptx")
    said, bad = S.edit_office_file(str(shared / "Board.pptx"), [{"op": "duplicate_slide", "slide": 1}, {"op": "set_title", "slide": 2, "text": "New"}])
    assert not bad and "Not done" not in said
    assert [s.shapes[0].text_frame.text for s in Presentation(shared / "Board.pptx").slides] == ["Old", "New"]


# ---------- Arabic words added to a deck ----------

def told(shape):
    """(words, reads from the right, alignment) of each line of a shape, as the file itself says."""
    return [(p.text, p._p.pPr is not None and p._p.pPr.get("rtl") == "1", p._p.pPr.get("algn") if p._p.pPr is not None else None)
            for p in shape.text_frame.paragraphs]


def deck(folder, *titles, name="Board.pptx"):
    d = Presentation()
    for t in titles:
        s = d.slides.add_slide(d.slide_layouts[6]).shapes.add_textbox(0, 0, 4000000, 900000)
        s.text_frame.text = t
    d.save(folder / name)
    return folder / name


def steps(f, *ops):
    said, bad = S.edit_office_file(str(f), list(ops))
    assert not bad and "Not done" not in said, said
    return list(Presentation(f).slides)


ADD = {"op": "add_slide", "layout": "Title and Content"}


def test_an_arabic_slide_reads_from_the_right(shared):  # noqa: F811
    s = steps(deck(shared, "خطة ٢٠٢٧"), {**ADD, "title": "المخاطر", "body": ["ارتفاع مصاريف النقل ٢٢٪", "٢٢٪", "EBITDA 2027", "Freight costs are up by 22%."]})[-1]
    title, body = s.placeholders
    assert told(title) == [("المخاطر", True, None)]                 # the layout centres it, and so it stays
    assert told(body) == [("ارتفاع مصاريف النقل ٢٢٪", True, "r"), ("٢٢٪", True, "r"), ("EBITDA 2027", False, "r"),
                          ("Freight costs are up by 22%.", False, None)]
    s = steps(deck(shared, "خطة ٢٠٢٧", name="b.pptx"), {"op": "add_slide", "layout": "Blank", "title": "المخاطر", "body": ["ارتفاع"]},
              {"op": "add_slide", "layout": "Title Slide", "title": "الختام", "body": "شكرا"}, {"op": "add_slide", "layout": "Section Header", "title": "الختام"})
    assert [told(x) for x in s[1].shapes] == [[("المخاطر", True, "r")], [("ارتفاع", True, "r")]]
    assert [told(x)[0][1:] for x in s[2].shapes] == [(True, None)] * 2          # both centred by the layout
    assert told(s[3].shapes.title) == [("الختام", True, "r")]                   # this layout's title stands at the left


@pytest.mark.parametrize("there,title,body,right", [
    ("خطة ٢٠٢٧", "Risks", ["Freight up 22%", "22%"], False), ("Plan 2027", "Risks", ["22%"], False),
    ("خطة ٢٠٢٧", "2027", ["22%"], True), ("Plan 2027", "2027", ["22%"], False), ("Plan 2027", "المخاطر", ["22%"], True)])
def test_english_slides_stay_and_figures_go_with_the_rest(shared, there, title, body, right):  # noqa: F811
    s = steps(deck(shared, there), {**ADD, "title": title, "body": body})[-1]
    assert [x[2] == "r" for x in told(s.placeholders[1])] == [right] * len(body)
    assert [x[1] for p in s.placeholders for x in told(p)] == [title == "المخاطر"] + [False] * len(body)


SIGNED = ["-5%", "AA+", "100+", "-1.4", "\u22125%", "+966 50 123", "A-", "-5% صافي الربح", "تصنيف الشركة AA+", "التصنيف (AA+)", "تصنيف AA+ من الوكالة"]
WORDS = ["نمو الأرباح 22%", "نمو بنسبة -5% هذا العام", "إطلاق Wi-Fi في الفروع", "10-12 شهرا", "النمو 5% - الربع الأول", "حلول ال-AI للشركات", "أكثر من 100+"]


def test_a_sign_stays_on_its_side_of_the_figure(shared):  # noqa: F811
    """Found by the review, drawn and looked at: "-5%" and "AA+" became "5%-" and "+AA" in a line marked to read from the right."""
    s = steps(deck(shared, "خطة ٢٠٢٧"), {**ADD, "title": "AA+", "body": ["صافي الربح هذا العام", *SIGNED, *WORDS]})[-1]
    assert told(s.placeholders[0]) == [("AA+", False, None)]                    # the layout centres it
    assert told(s.placeholders[1]) == [("صافي الربح هذا العام", True, "r"), *((t, False, "r") for t in SIGNED), *((t, True, "r") for t in WORDS)]


def test_arabic_words_in_the_copy_of_an_english_slide(shared):  # noqa: F811
    f = deck(shared, "Plan")
    first = steps(f, {**ADD, "title": "Risks", "body": ["Freight"]}, {"op": "duplicate_slide", "slide": 2},
                  {"op": "set_title", "slide": 3, "text": "المخاطر"}, {"op": "set_shape_text", "slide": 3, "shape": "Content Placeholder 2", "text": "ارتفاع ٢٢٪"})
    assert [told(p) for p in first[1].placeholders] == [[("Risks", False, None)], [("Freight", False, None)]]
    assert [told(p) for p in first[2].placeholders] == [[("المخاطر", True, None)], [("ارتفاع ٢٢٪", True, "r")]]


def test_an_arabic_shape_keeps_the_side_its_author_chose(shared):  # noqa: F811
    f = deck(shared, "خطة ٢٠٢٧")
    d = Presentation(f)
    d.slides[0].shapes[0].text_frame.paragraphs[0]._p.get_or_add_pPr().set("algn", "l")
    d.save(f)
    s = steps(f, {"op": "set_shape_text", "slide": 1, "shape": "TextBox 1", "text": "خطة ٢٠٢٨"})[0]
    assert told(s.shapes[0]) == [("خطة ٢٠٢٨", False, "l")]
