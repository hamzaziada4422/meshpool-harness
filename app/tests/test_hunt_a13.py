"""The standing hunt, round 13, fixer A: a letter with a merge field left open, titles over rates, halves as Excel rounds them, files that were not lost."""
import io

import pytest

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


# ---- a merge field left unfilled ---------------------------------------------------------------------------------------------------
def _field(name: str, shown: str, simple: bool = False) -> str:
    from xml.sax.saxutils import escape, quoteattr
    code = f' MERGEFIELD {name} \\* MERGEFORMAT '
    if simple:
        return f'<w:fldSimple w:instr={quoteattr(code)}><w:r><w:t>{escape(shown)}</w:t></w:r></w:fldSimple>'
    half = len(shown) // 2                                # Word cuts a text into several runs as it likes
    return ('<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve">' + escape(code) + '</w:instrText></w:r>'
            '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
            + "".join(f'<w:r><w:t xml:space="preserve">{escape(x)}</w:t></w:r>' for x in (shown[:half], shown[half:]))
            + '<w:r><w:fldChar w:fldCharType="end"/></w:r>')


def _letter(path, parent="Mrs Farouk", time="«Time»", mark="«First_Name»", simple=False, more=""):
    import docx
    from docx.oxml import parse_xml
    d = docx.Document()
    d.add_paragraph("Parents evening, Hill School")
    for words, name, shown in (("Dear ", "Parent", parent), ("Your appointment is at ", "Time", time)):
        p = d.add_paragraph(words)
        for e in parse_xml(f"<w:p {W}>{_field(name, shown, simple)}</w:p>"):
            p._p.append(e)
    cell = d.add_table(1, 2).cell(0, 1).paragraphs[0]
    for e in parse_xml(f"<w:p {W}>{_field('\"First Name\"', mark, simple)}{more}</w:p>"):
        cell._p.append(e)
    d.add_paragraph("We look forward to seeing you there.")
    d.save(path)
    return path


ASK = "fill this in for mrs farouk, daughter layla farouk"


@pytest.mark.parametrize("simple", [False, True])
@pytest.mark.parametrize("ask", [ASK, "Fill in this letter for mrs farouk", "fill in the form for mrs farouk"])
def test_a_merge_field_left_open_beside_filled_ones_is_named(tmp_path, ask, simple):
    from engines.review import asked_for as A
    got = A.half_filled(_letter(tmp_path / "l.docx", simple=simple), ask)
    assert [x["rule"] for x in got] == ["asked:field"] and got[0]["n"] == 2
    assert "'«Time»' and '«First_Name»'" in got[0]["message"] and "Farouk" not in got[0]["message"]


def _turn(tmp_path, ask, before, sent=None):
    """The report of a turn that made new.docx, half filled, with letter.docx in the folder or sent from elsewhere."""
    import os
    import time
    from meshpool_harness import office_finish as OF
    old = (sent or tmp_path) / "letter.docx"
    _letter(old, **before)
    os.utime(old, (1e9, 1e9))
    _letter(tmp_path / "new.docx")
    return OF.review(tmp_path, time.time() - 5, render=False, request=ask, before={"letter.docx"}, sent=[old] if sent else (), was=lambda p: None)


@pytest.mark.parametrize("ask", [ASK, "fill this in for mrs farouk, leave the time open, i write it by hand", "put mrs farouk in and leave the merge fields"])
def test_a_field_left_open_is_told_to_the_person_and_not_sent_back(tmp_path, ask):
    """Whether it was left open on purpose can't be read from the file."""
    from meshpool_harness import office_finish as OF
    got = _turn(tmp_path, ask, {"parent": "«Parent»"})
    assert OF.fixable(got) == [] and OF.fix_message(got) == ""
    assert OF.answer_note(got) == "Some text in new.docx still has to be filled in." and "new.docx" in OF.answer_note(got, "ar")


@pytest.mark.parametrize("elsewhere", [False, True])
@pytest.mark.parametrize("ask", ["change the date of the meeting to 5 May and save it as a new letter", "i need a copy of this letter with a bigger heading",
                                 "translate this letter into friendlier words, save as new.docx"])
def test_a_copy_of_a_letter_that_had_the_same_fields_open_is_left_alone(tmp_path, tmp_path_factory, ask, elsewhere):
    from meshpool_harness import office_finish as OF
    got = _turn(tmp_path, ask, {}, tmp_path_factory.mktemp("sent") if elsewhere else None)
    assert [x for f in got["files"] for x in f["fails"] + f["opinions"]] == [] and OF.answer_note(got) == ""


STEERS = ('<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText> IF </w:instrText></w:r>' + _field("Sex", "«Sex»")
          + '<w:r><w:instrText> = "F" "daughter" "son" </w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>daughter</w:t></w:r>'
          '<w:r><w:fldChar w:fldCharType="end"/></w:r>')


@pytest.mark.parametrize("ask,fields", [
    (ASK, {"parent": "«Parent»"}),                                                      # a template with a sentence changed: every field stands
    (ASK, {"time": "5:10 pm", "mark": "Layla"}), (ASK, {"time": "", "mark": "Layla"}),         # all filled, one of them with nothing
    (ASK, {"time": "«Le Petit Prince»", "mark": "Layla"}),                              # French quotation marks
    (ASK, {"time": "5:10 pm", "mark": "Layla", "more": STEERS}),                       # a field nobody sees: it only chooses a word
    ("make a template of this letter, with the teacher's name in it", {}), ("get this ready for a mail merge", {}),
])
def test_a_letter_that_is_filled_or_meant_to_stay_open_is_left_alone(tmp_path, ask, fields):
    from engines.review import asked_for as A
    assert A.half_filled(_letter(tmp_path / "l.docx", **fields), ask) == []


@pytest.mark.parametrize("was,told", [
    ({"parent": "«Parent»"}, True), ({}, False), ({"parent": "«Parent»", "time": "5 pm"}, False), (None, False)])
def test_the_persons_own_letter_filled_in_where_it_stands(tmp_path, was, told):
    """Filled in this chat: told. Half filled when it came (only a sentence was changed), or nothing known of before: not."""
    from meshpool_harness import office_finish as OF
    _letter(tmp_path / "letter.docx")
    old = io.BytesIO()
    if was is not None:
        _letter(old, **was)
    got = OF.check_file(tmp_path, "letter.docx", light=True, request=ASK, there=True, was=lambda p: old.getvalue() if was is not None else None)
    assert not got["error"] and [x["rule"] for x in got["fails"]] == (["asked:field"] if told else [])


# ---- a share word over bars of percentages ------------------------------------------------------------------------------------------------
def _deck(tmp_path, title, names, series, fmt="0%", on="values", kind="COLUMN_CLUSTERED"):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = title
    data = CategoryChartData(number_format=fmt if on == "values" else "General")
    data.categories = names
    for n, v in series.items():
        data.add_series(n, v)
    ch = s.shapes.add_chart(getattr(XL_CHART_TYPE, kind), Inches(1), Inches(2), Inches(8), Inches(4), data).chart
    for where in {"labels": ch.plots, "axis": [ch]}.get(on, ()):
        if on == "labels":
            where.has_data_labels = True
        labels = where.data_labels if on == "labels" else where.value_axis.tick_labels
        labels.number_format, labels.number_format_is_linked = fmt, False
    prs.save(tmp_path / "d.pptx")
    from engines.forge.quantifiers import deck_failures
    return [x["message"] for x in deck_failures(str(tmp_path / "d.pptx"))]


SUBJECTS = ["Maths", "English", "Science"]


@pytest.mark.parametrize("title,names,series,more", [
    ("Science averaged two thirds of the marks", SUBJECTS, {"Average": [.66, .61, .669048]}, {}),
    ("Half of the year passed English", SUBJECTS, {"Class": [72, 50, 81]}, {"fmt": '0"%"', "on": "labels"}),
    ("Most of the year passed science", SUBJECTS, {"Class": [.52, .41, .64]}, {"on": "axis"}),
    ("Most of the year passed science", SUBJECTS, {"Class": [.52, None, .64]}, {"on": "labels"}),
    ("Half of Retail was let in 2027", ["2026", "2027"], {"Office": [.7, .8], "Retail": [.4, .5]}, {}),
    ("Retail is most of the business", ["Retail", "SME", "Other"], {"Share": [.6, .3, .1]}, {}),             # right, over parts of a whole
    ("Retail is a third of the business", ["Retail", "SME", "Other"], {"Share": [.333, .333, .333]}, {}),
])
def test_a_right_title_over_percentages_is_left_alone(tmp_path, title, names, series, more):
    assert _deck(tmp_path, title, names, series, **more) == []


@pytest.mark.parametrize("names,series,more,said", [
    (["Retail", "SME", "Other"], {"Share": [.3, .6, .1]}, {}, "30%"),
    (["Retail", "SME", "Other"], {"Share": [.333, .333, .333]}, {}, "33%"),                     # 99.9% by rounding
    (["Retail", "SME", "Other"], {"Share": [33, 33, 33]}, {"fmt": '0"%"', "on": "labels"}, "33%"),
    (["Retail", "SME", "Other"], {"Share": [.3, .6, .1]}, {"kind": "PIE"}, "30%"),
    (["Retail", "SME", "Other"], {"Share": [.3, .6, .1]}, {"kind": "DOUGHNUT"}, "30%"),
    (["2026", "2027"], {"Retail": [.4, .3], "SME": [.6, .7]}, {"kind": "COLUMN_STACKED"}, "30%"),
    (["Retail", "SME", "Other"], {"Sales": [30, 60, 10]}, {"fmt": "#,##0"}, "30%"),             # amounts
    (["Retail", "SME", "Other"], {"Sales": [31, 62, 12]}, {"fmt": "General"}, "30%"),
])
def test_a_wrong_title_over_parts_of_a_whole_or_amounts_is_still_told(tmp_path, names, series, more, said):
    got = _deck(tmp_path, "Retail is most of the business", names, series, **more)
    assert len(got) == 1 and said in got[0]


# ---- a half is rounded as in Excel -----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("v,fmt,excel", [
    (.925, "0%", "93%"), (.575, "0%", "58%"), (62.5, "0", "63"), (1234.5, "#,##0", "1,235"), (2.675, "#,##0.00", "2.68"), (1.005, "0.00", "1.01"),
    (.0625, "0.0%", "6.3%"), (-.925, "0%", "-93%"), (-2.5, "0;(0)", "(3)"), (-.5, "0", "-1"), (.285, "0%", "29%"), (2.255, "0.0#", "2.26"),
    (2500, "#,##0,", "3"), (1250000, '#,##0.0,,"m"', "1.3m"), (2.4999999999999996, "0", "3"), (1234.125, "General", "1,234.13"),
    # no halves: as before
    (.924, "0%", "92%"), (.1 + .2, "0.0", "0.3"), (.285, "0.0%", "28.5%"), (-.4, "0", "0"), (2.25, "0.0#", "2.25"), (.5, "#.##", ".5"), (7, "00000", "00007"),
    (1e-20, "0.00", "0.00"), (1.5e15, "#,##0", "1,500,000,000,000,000"), (-1e300, "0", f"{-1e300:.0f}"), (float("inf"), "0", "inf"), (2499, "0,", "2"),
])
def test_a_half_is_rounded_as_excel_rounds_it(v, fmt, excel):
    from meshpool_harness.ui.previews import _number
    assert _number(v, fmt) == excel


@pytest.mark.parametrize("v,fmt,excel", [(92.5, '0"%"', "93%"), (67, "0\\%", "67%"), (67, '#,##0.0" %"', "67.0 %"),
                                         (.67, "0%", "67%"), (.67, "0.0 %", "67.0 %"), (.67, '0%" of 5B"', "67% of 5B")])
def test_a_percent_sign_that_is_only_text_multiplies_nothing(v, fmt, excel):
    from meshpool_harness.ui.previews import _number
    assert _number(v, fmt) == excel


def test_the_model_reads_the_percent_the_sheet_shows(tmp_path):
    from meshpool_harness.xl_notes import shown
    assert shown(.925, "0%") == ("percent", "93%")


# ---- files that are in the zip of the reply ------------------------------------------------------------------------------------------------
LETTERS = ("Megan Jones.pdf", "Megan Jones 2.pdf", "Ali Khan.pdf")


def _zip(path, *names, broken=False):
    import zipfile
    with zipfile.ZipFile(path, "w") as z:
        for n in names:
            z.writestr(n, b"%PDF-1.4")
    if broken:
        path.write_bytes(path.read_bytes()[:40])


def _told_after(root, reply, *made, new=True):
    """The names the page says were not saved: (of the files a step wrote that are gone, of the names in the answer)."""
    from meshpool_harness.core import deliver as DL
    evs = [e for i, n in enumerate(LETTERS) for e in ({"type": "tool_start", "id": i, "name": "convert_document", "summary": n[:-4] + ".docx"},
                                                       {"type": "tool_end", "id": i, "name": "convert_document", "ok": True, "output": f"Saved: {root}/{n}"})]
    good, bad = DL.verified([*DL.paths_in_events(evs, root), *made], root)
    good = [dict(g, new=new) for g in good]
    return sorted(b["path"].rsplit("/", 1)[-1] for b in DL.still_broken(bad, evs, root, good, reply, "each letter as its own pdf, in a zip")), \
        DL.claims_missing(reply, root, good, "each letter as its own pdf, in a zip")


ZIPPED = 'I made Letters.zip with all letters. I saved the second Megan Jones as "Megan Jones 2.pdf".'


@pytest.mark.parametrize("folder", ["", "letters/"])
def test_a_letter_in_the_zip_of_this_turn_is_saved(tmp_path, folder):
    _zip(tmp_path / "Letters.zip", *(folder + n for n in LETTERS))
    assert _told_after(tmp_path, ZIPPED, "Letters.zip") == ([], [])
    assert _told_after(tmp_path, "I saved Megan Jones 2.pdf in Letters.zip.", "Letters.zip") == ([], [])


@pytest.mark.parametrize("inside,more,lost", [
    (("Ali Khan.pdf",), {}, ["Megan Jones 2.pdf", "Megan Jones.pdf"]),                  # not packed
    (("Megan.pdf", "2.pdf", "Jones 2.pdf.txt", "Ali Khan.pdf"), {}, ["Megan Jones 2.pdf", "Megan Jones.pdf"]),     # another name
    (LETTERS, {"broken": True}, sorted(LETTERS)), (LETTERS, {"new": False}, sorted(LETTERS))])   # can't be opened; a zip from another day
def test_a_letter_that_is_not_in_it_is_still_told(tmp_path, inside, more, lost):
    _zip(tmp_path / "Letters.zip", *inside, broken=more.get("broken", False))
    gone, missing = _told_after(tmp_path, ZIPPED, "Letters.zip", new=more.get("new", True))
    assert [n for n in gone if n != "Letters.zip"] == lost and "Megan Jones 2.pdf" in missing


def test_the_end_of_a_longer_name_in_the_zip_is_another_file(tmp_path):
    _zip(tmp_path / "Letters.zip", "report.pdf")
    assert _told_after(tmp_path, "I made Letters.zip and saved Board report.pdf.", "Letters.zip")[1] == ["Board report.pdf"]


# ---- files meshpool put away itself ----------------------------------------------------------------------------------------------------
def _after_tidy(root, reply, asked="give me the timetable 5b back as pdf, same look", name="Timetable 5B.docx", days=0, tidied=True):
    import os
    import time
    from meshpool_harness.agent import tidy
    from meshpool_harness.core import deliver as DL
    f, t0 = root / name, time.time() - 5
    f.parent.mkdir(exist_ok=True)
    f.write_bytes(b"PK")
    (root / "Timetable 5B.pdf").write_bytes(b"%PDF-1.4 " + b"x" * 3000)
    folder = tidy.put_away(root, [f])[0] if tidied else f.unlink()
    if days:                                                             # put away on another day, lost today
        t0 += 86400 * days
        os.utime(folder, (t0 - 86400, t0 - 86400))
    evs = [{"type": "tool_start", "id": 1, "name": "convert_document", "summary": "Timetable 5B.pdf"},
           {"type": "tool_end", "id": 1, "name": "convert_document", "ok": True, "output": f"Saved: {f}"}]
    good, bad = DL.verified([*DL.paths_in_events(evs, root), "Timetable 5B.pdf"], root)
    return [os.path.basename(b["path"]) for b in DL.still_broken(bad, evs, root, good, reply, asked, t0)]


@pytest.mark.parametrize("reply", ["It is **Timetable 5B.pdf**.", "It is done.", "The timetable is in Timetable_5B.pdf, 1 page."])
@pytest.mark.parametrize("name", ["Timetable 5B.docx", "word/Timetable 5B.docx"])
def test_a_working_file_meshpool_put_away_is_no_loss(tmp_path, reply, name):
    assert _after_tidy(tmp_path, reply, name=name) == []


@pytest.mark.parametrize("reply,more", [
    ("Timetable 5B.docx and Timetable 5B.pdf are ready.", {}), ("Timetable 5B is ready as Word and as PDF.", {}),      # the answer promises it
    ("It is **Timetable 5B.pdf**.", {"tidied": False}), ("It is **Timetable 5B.pdf**.", {"days": 2})])                # gone, and nobody put it away today
def test_a_file_the_answer_names_or_that_is_gone_is_still_told(tmp_path, reply, more):
    assert _after_tidy(tmp_path, reply, **more) == ["Timetable 5B.docx"]


def test_a_shorter_name_inside_a_longer_one_is_not_named(tmp_path):
    from meshpool_harness.core.deliver import _said
    others = {"megan jones 2.pdf", "timetable 5b.pdf"}
    assert not _said("Megan Jones.pdf", 'the second is "megan jones 2.pdf"', others) and _said("Megan Jones 2.pdf", 'the second is "megan jones 2.pdf"', others)
    assert _said("Megan Jones.pdf", "megan jones and megan jones 2.pdf", others) and not _said("Jones.pdf", "megan jones.pdf", {"megan jones.pdf"})


# ---- pictures inside a table or a heading --------------------------------------------------------------------------------------------------
PRICES = "| Photo | Item |\n|---|---|\n"


@pytest.mark.parametrize("make", ["make_document", "make_pdf"])
@pytest.mark.parametrize("text,said", [
    (PRICES + "| ![cup](p/1.jpg) | Cup |\n| ![](<p/2.jpg>) | Box |\n", "2 pictures in a table (1.jpg, 2.jpg): put each on a line of its own"),
    ("> " + PRICES.replace("\n", "\n> ") + "| [![cup](p/1.jpg)](https://x.com) | Cup |\n", "1 picture in a table (1.jpg): put it on a line of its own"),
    ("## ![logo](p/1.jpg) Acme\n\nText", "1 picture in a heading (1.jpg): put it on a line of its own"),
    ("Cup\n\n![cup](p/1.jpg)\n\nText", ""), ("The cup ![cup](p/1.jpg) is red.", ""), ("- ![cup](p/1.jpg) Cup\n- Box", ""),     # drawn
    (PRICES + "| `![cup](p/1.jpg)` | Cup |\n", ""), (PRICES + "| \\![cup](p/1.jpg) | Cup |\n", ""), ("```\n![cup](p/1.jpg)\n```", ""),   # no pictures
    (PRICES + "| Ready! | [b](c) |\n", ""),
])
def test_a_picture_left_out_of_a_table_or_heading_is_said(tmp_path, monkeypatch, make, text, said):
    from PIL import Image
    from meshpool_harness.agent import office_mcp_server as OM
    monkeypatch.chdir(tmp_path)
    (tmp_path / "p").mkdir()
    for n in "12":
        Image.new("RGB", (90, 70), (200, 90, 60)).save(tmp_path / f"p/{n}.jpg")
    answer = getattr(OM, make)(markdown=text, filename="list")[0]
    assert answer.startswith("Saved") and (f"Pictures left out: {said}." in answer if said else "left out" not in answer), answer


# ---- a chat that left Skip permissions or Full access ----------------------------------------------------------------------------------------
def _notes(tmp_path, monkeypatch, modes, **how):
    """Which of the notes on the mode each message carries, one letter each (Skip, Full, Asks, -), sent in these modes one after the other."""
    from meshpool_harness.agent import core
    for k, v in {"MESHPOOL_API_KEY": "test-key-1234", "MESHPOOL_HOME": str(tmp_path / "home"), "MH_LEAN_WORK": how.get("lean", "0")}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    (tmp_path / "proj").mkdir()
    a = core.Agent(str(tmp_path / "proj"), mode=modes[0], profile="work", emit=lambda e: None, approve=lambda *x, **k: ("no", ""))
    bodies = []
    a._post = lambda base, key, body, stream: (bodies.append(body) or {"choices": [{"message": {"content": "Hello."}, "finish_reason": "stop"}], "usage": {}}, False)
    for i, m in enumerate(modes):
        a.mode, a.plan, a._is_grader = m, how.get("plan") == i, bool(how.get("grader"))
        a.messages[1:2] = [dict(x, content=[{"type": "text", "text": x["content"]}]) for x in a.messages[1:2]] if how.get("picture") else a.messages[1:2]
        a.send(f"say hello {i}")
    sent = [str(x["content"]) for x in bodies[-1]["messages"] if x["role"] == "user" and "say hello" in str(x["content"])]
    assert len({str(b["messages"][0]) for b in bodies}) == 1                      # the instructions stay as they are: the cache
    return "".join("".join(k for k, n in (("S", "Skip permissions is on: the"), ("F", "Full access is on: the"), ("A", "nor Full access is on any more")) if n in s) or "-" for s in sent)


@pytest.mark.parametrize("modes,notes,how", [
    (["skip", "ask", "ask"], "SA-", {}), (["auto", "edits", "ask"], "FA-", {}), (["skip", "ask"], "SA", {"picture": True}),     # down: said once
    (["skip", "ask", "skip", "skip", "ask"], "SAS-A", {}), (["skip", "auto", "skip"], "SFS", {}),                      # the newest word is the true one
    (["ask", "edits", "ask"], "---", {}), (["ask", "skip", "skip"], "-S-", {}),                                       # as before
    (["skip", "ask", "ask"], "S-A", {"plan": 1}), (["skip", "ask"], "--", {"grader": True}),
    (["skip", "ask", "auto"], "SAF", {"lean": "1"}), (["auto", "ask"], "--", {"lean": "1"}),                          # Codex style: Full access has no note of its own
])
def test_the_model_hears_once_that_the_mode_went_down(tmp_path, monkeypatch, modes, notes, how):
    assert _notes(tmp_path, monkeypatch, modes, **how) == notes
