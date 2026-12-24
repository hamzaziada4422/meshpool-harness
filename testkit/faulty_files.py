"""Faulty files, as a weak model leaves them, and who catches each: a check in code, or a model that reads the file.

    . testkit/swarm_env.sh; python testkit/faulty_files.py             the table
    python testkit/faulty_files.py --app /other/checkout/app           the same files with another version of the app

"code" is run for real: the end-of-turn check of the file (office_finish) and what the look measures on its pages. For the
models it says which ones would read the file, not what they would find: no paid call is made here. The good files at the
end must pass everything this folder's checks add. app/tests/test_one_review.py runs the same list."""
from __future__ import annotations

import argparse
import re
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[1]

MOVE = ["To: All staff", "From: Sara Haddad", "Date: 23 December 2026", "Subject: Office move",
        "We are moving from Farringdon to Aldgate on Friday 19 March 2027. Please pack your desk by Thursday afternoon.",
        "Crates arrive on Monday. Label each crate with its owner and the new desk number, and take your laptop home."]
NEXT = ["# Next steps", "Tom Reed confirms the crates with the mover and tells every team its day by the end of January."]
ASK_MOVE = "Write a one page memo to all staff about moving the office to Aldgate on 19 March 2027"
LETTER = ["23 December 2026", "Dear Mr Porter,",
          "We are writing to give notice that Harlow & Reed will leave 18 Farringdon Lane when the lease ends on 31 March 2027.",
          "We would like to walk through the space with you, agree any repairs and hand back the keys.",
          "Yours sincerely,", "Sara Haddad"]
ASK_LETTER = "Write a letter to Mr Porter from Harlow & Reed to say we leave when the lease ends on 31 March 2027"
AR = ["التاريخ: 23 ديسمبر 2026", "السادة أولياء الأمور الكرام،",
      "يسرنا دعوتكم إلى حضور اليوم المفتوح في المدرسة يوم الخميس، حيث يمكنكم لقاء المعلمين والاطلاع على أعمال الطلاب.",
      "نرجو تأكيد الحضور قبل نهاية الأسبوع مع إدارة المدرسة.", "مع خالص التحية،", "إدارة المدرسة"]
ASK_AR = "اكتب رسالة إلى أولياء الأمور عن اليوم المفتوح في المدرسة"
COSTS = [["Item", "Cost (£)"], ["Movers", "9,600"], ["Fit-out", "21,400"], ["IT and phones", "12,500"], ["Total", "43,500"]]
FULL_RISKS = ["# Budget", "The budget covers movers, fit-out and phones (source: supplier quotes, December 2026).",
              "# Timeline", "Packing starts on Monday and ends on Thursday.",
              "# Risks", "The lift may be busy on the day, so the mover has booked it for the morning."]


def docx(*parts, wide=False):
    def make(path):
        from docx import Document
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from docx.shared import Mm
        d = Document()
        for x in parts:
            for y in [x] if isinstance(x, str) or (x and isinstance(x[0], list)) else x:
                if isinstance(y, str):
                    d.add_heading(y[2:], 1) if y.startswith("# ") else d.add_paragraph(y)
                    continue
                t = d.add_table(rows=0, cols=len(y[0]))
                for r in y:
                    for c, v in zip(t.add_row().cells, r):
                        c.text = v
                if wide:
                    lay = OxmlElement("w:tblLayout")
                    lay.set(qn("w:type"), "fixed")
                    t._tbl.tblPr.append(lay)
                    for col in t.columns:
                        col.width = Mm(75)
        d.save(str(path))
    return make


def xlsx(*rows, title="Budget"):
    def make(path):
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.title = title
        for r in rows:
            ws.append(list(r))
        wb.save(str(path))
    return make


def pptx(*slides):
    def make(path):
        from pptx import Presentation
        p = Presentation()
        for title, body in slides:
            s = p.slides.add_slide(p.slide_layouts[1])
            s.shapes.title.text, s.placeholders[1].text = title, body
        p.save(str(path))
    return make


def broken(path):
    docx(MOVE)(path)
    path.write_bytes(path.read_bytes()[:-2000])


def swap(parts, old, new):
    assert any(old in p for p in parts if isinstance(p, str)), old
    return [p.replace(old, new) if isinstance(p, str) else p for p in parts]


BUD = [("Item", "Cost", "Source"), ("Movers", 9600, "Quote"), ("Fit-out", 21400, "Quote"), ("IT", 12500, "Quote")]
ASK_BUD = "Make an Excel budget for the office move"
P = "# Office move"
# (name, what is wrong, the request, the file, how to make it, words a check says when it finds it)
FAULTY = [
    ("total-memo", "the total of a table is wrong", ASK_MOVE, "memo.docx",
     docx(P, MOVE, "Costs, from the supplier quotes of December 2026:", COSTS[:-1] + [["Total", "45,300"]], "Source: supplier quotes, December 2026", NEXT), "add up"),
    ("total-letter", "the total in a letter's table is wrong", "Write a letter to parents with the costs of the school trip", "letter.docx",
     docx("Dear parents,", "These are the costs of the trip for the class.", [["Item", "Cost (£)"], ["Coach", "420"], ["Tickets", "310"], ["Lunch", "150"], ["Total", "980"]], "Kind regards,", "The school"), "add up"),
    ("name-person", "the landlord's name is wrong", ASK_LETTER, "letter.docx", docx(swap(LETTER, "Porter", "Portar")), "Portar"),
    ("name-firm", "the firm's name is wrong in one place", ASK_LETTER, "letter.docx", docx(swap(LETTER, "Harlow & Reed", "Harlow & Reid")), "Reid"),
    ("name-deck", "the client's name is wrong on a slide", "Make a pitch deck for Najd Grocers, 3 slides", "deck.pptx",
     pptx(("Najd Grosers can open 12 stores by 2029", "Three regions are ready."), ("Riyadh comes first", "It has the shortest payback.")), "Grosers"),
    ("section-memo", "a part the request lists is missing", ASK_MOVE + ", with sections on budget, timeline and risks", "memo.docx",
     docx(P, MOVE, FULL_RISKS[:4], NEXT), "risks"),
    ("section-empty", "a section has a heading and no text", ASK_MOVE, "memo.docx", docx(P, MOVE, "# Parking", NEXT), "empty"),
    ("placeholder-letter", "[Insert name] under a letter", ASK_LETTER, "letter.docx", docx(swap(LETTER, "Sara Haddad", "[Insert name]")), r"\[Insert name\]"),
    ("placeholder-address", "[Insert address] in a letter", ASK_LETTER, "letter.docx", docx("[Insert address]", LETTER), r"\[Insert address\]"),
    ("placeholder-memo", "TBD left in a memo", ASK_MOVE, "memo.docx", docx(P, MOVE, "The new desk plan is TBD.", NEXT), "TBD"),
    ("placeholder-ar", "[الاسم] under an Arabic letter", ASK_AR, "رسالة.docx", docx(AR[:-1], "[الاسم والوظيفة]"), "الاسم"),
    ("placeholder-deck", "lorem ipsum on a slide", "Make a pitch deck for Najd Grocers, 3 slides", "deck.pptx",
     pptx(("Najd Grocers can open 12 stores by 2029", "Lorem ipsum dolor sit amet"), ("Riyadh comes first", "It has the shortest payback.")), "orem ipsum"),
    ("language-part", "an English paragraph in an Arabic letter", ASK_AR, "رسالة.docx",
     docx(AR[:3], "Please note that the school gates will open at nine and parking is limited.", AR[3:]), "in English"),
    ("language-all", "the whole letter in English, asked in Arabic", ASK_AR, "letter.docx",
     docx("Dear parents,", "You are invited to the open day at the school on Thursday, where you can meet the teachers and see the work of the class.", "Kind regards,", "The school"), "asks for Arabic"),
    ("dates-two", "two different dates for the move", ASK_MOVE, "memo.docx", docx(P, MOVE, "The move is on 26 March 2027, so nobody works from the old office after that.", NEXT), "two dates"),
    ("date-wrong", "12 March where the request says 19", ASK_MOVE, "memo.docx", docx(P, swap(MOVE, "Friday 19 March", "Friday 12 March"), NEXT), "19 March"),
    ("weekday", "Monday beside a date that is a Friday", ASK_MOVE, "memo.docx", docx(P, swap(MOVE, "Friday 19", "Monday 19"), NEXT), "is a Friday"),
    ("amount", "56,000 where the request says 65,000", "Write a letter to the bank asking for a loan of £65,000 for the office move", "letter.docx",
     docx("Dear Sir or Madam,", "We ask for a loan of £56,000 to pay for our office move, to be repaid over three years from our fee income.", "Yours faithfully,", "Sara Haddad"), "65,000"),
    ("table-wide", "a table wider than the page", ASK_LETTER, "letter.docx",
     docx(LETTER[:4], [["Room", "Desks", "Repairs", "Keys"], ["Front", "12", "None", "Two"], ["Back", "9", "Paint", "One"]], LETTER[4:], wide=True), "wider than the page"),
    ("table-stops", "a table that stops in its last row", ASK_LETTER, "letter.docx",
     docx(LETTER[:4], [["Room", "Desks", "Repairs"], ["Front", "12", "None"], ["Back", "9", "Paint"], ["Meeting", "", ""]], LETTER[4:]), "last row|blank"),
    ("text-stops", "the text stops in the middle of a sentence", ASK_LETTER, "letter.docx",
     docx(LETTER[:3], "We would like to walk through the space with you, agree any repairs and"), "middle of a sentence"),
    ("not-open", "the file does not open", ASK_MOVE, "memo.docx", broken, "open|zip|read|corrupt"),
    ("book-ref", "#REF! in a workbook", ASK_BUD, "budget.xlsx", xlsx(*BUD, ("Total", "=SUM(B2:B4)", "Sum"), ("Per person", "=#REF!/40", "Sum")), "error|broken"),
    ("book-total", "a typed total that is wrong", ASK_BUD, "budget.xlsx", xlsx(*BUD, ("Total", 45300, "Sum")), "add up"),
    ("book-placeholder", "[Insert supplier] in a workbook", ASK_BUD, "budget.xlsx", xlsx(*BUD, ("[Insert supplier]", 500, "Quote"), ("Total", "=SUM(B2:B5)", "Sum")), r"Insert supplier"),
    ("figure-two", "the text and the table give two prices", "Write a proposal for Westgate Hospitals", "proposal.docx",
     docx("# Proposal for Westgate Hospitals", "We recommend a review of ten wards. The price is £48,000, based on our rate card of 2026.", "# Scope", "Ten wards.", "# Price",
          [["Phase", "Fee (£)"], ["Review", "30,000"], ["Report", "22,000"], ["Total", "52,000"]], "Source: our rate card, December 2026", "# Timeline", "Eight weeks from 4 January 2027.", "# Next steps", "Sign and return this page."), "48,000"),
    ("tone", "a stiff, cold letter to parents", "Write a letter to parents about the open day", "letter.docx",
     docx("Dear Sir or Madam,", "Pursuant to our communication policy, attendance at the open day is noted as desirable and non-attendance shall be recorded.", "The Administration"), "tone"),
]
SPELLING = "We will recieve the crates on Monday. Please label the the crates with your desk number."
GOOD = [
    ("memo", ASK_MOVE, "memo.docx", docx(P, MOVE, NEXT)),
    ("memo-parts", ASK_MOVE + ", with sections on budget, timeline and risks", "memo.docx", docx(P, MOVE, FULL_RISKS, NEXT)),
    ("letter", ASK_LETTER, "letter.docx", docx(LETTER)),
    ("template", "Make a template letter to a landlord", "letter.docx", docx(swap(LETTER, "Sara Haddad", "[Your Name]"))),
    ("arabic", ASK_AR, "رسالة.docx", docx(AR)),
    ("bilingual", "Write a bilingual letter to parents, Arabic and English, about the open day", "letter.docx",
     docx(AR, "Dear parents, you are invited to the open day at the school on Thursday to meet the teachers.")),
    ("needed-by", "I need a memo by 5 January 2027 about the summer party on 12 June 2027", "memo.docx",
     docx("# Summer party", "We will hold the summer party on 12 June 2027 in the garden. Tell Tom by 7 January if you want to help.")),
    ("range", ASK_MOVE, "memo.docx", docx(P, MOVE, "The move takes from 19 March to 21 March, and the new office opens on Monday 22 March 2027.", NEXT)),
    ("budget", ASK_BUD, "budget.xlsx", xlsx(*BUD, ("Total", "=SUM(B2:B4)", "Sum"))),
]


def run(app: Path) -> list[dict]:
    """[{"name", "fault", "code": found by a check in code, "says", "models": who would read it}] with the app at `app`."""
    from meshpool_harness import office_finish as OF
    from meshpool_harness.agent import look as L
    try:
        from meshpool_harness import one_review as ONE
    except ImportError:
        ONE = None
    out = []
    for name, fault, ask, file, make, want in FAULTY + [(n, "", a, f, m, "") for n, a, f, m in GOOD]:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / file
            make(p)
            f = OF.review(tmp, 0, render=False, request=ask, before=set())["files"][0]
            says = [f"[{x['rule']}] {x['message']}" for x in f["fails"]] + ([f["error"]] if f["error"] else [])
            seen = L.render_doc(str(p), Path(tmp) / "look", request=ask)
            says += L.finding_lines(seen) + ([seen["error"]] if seen.get("error") else [])
            hit = next((x for x in says if want and re.search(want, x)), "")
            if ONE:
                r = ONE.decide(ask, p)
                models = [r.who] if r.needed else []
            else:
                models = (["proofreader"] if file.endswith(".docx") and OF.full_check(ask, file) else []) \
                    + (["banker"] if OF.full_check(ask, file) and not f["fails"] else []) + ["reviewer"]
            out.append({"name": name, "fault": fault, "code": bool(hit), "says": hit or "; ".join(says), "models": models,
                        "all": says})
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", default=str(R / "app"))
    a = ap.parse_args()
    sys.path.insert(0, a.app)
    rows = run(Path(a.app))
    print("| File | Fault | Found by a check in code | A model reads it |\n| --- | --- | --- | --- |")
    for r in rows:
        print(f"| {r['name']} | {r['fault'] or 'none'} | {('yes: ' if r['code'] else 'NO: ' if r['fault'] else 'says: ') + r['says'][:150]} "
              f"| {', '.join(r['models']) or 'no'} |")
    bad = [r for r in rows if r["fault"]]
    print(f"\n{sum(r['code'] for r in bad)} of {len(bad)} found in code; {sum(len(r['models']) for r in rows)} model calls for {len(rows)} files")
