"""27 Dec 2026: a sheet said 24,875 under a photo whose text, read by the app and in the same message, said 34,875,000."""
from openpyxl import Workbook

from meshpool_harness import photo_figures as P
from meshpool_harness.office_finish import Gate

MSG = {"role": "user", "content": [{"type": "text", "text": "Fill in the template.\n\n\u200b[Text in the attached image p1.jpg (OCR)]\n"
       "٣٣،٩٠٥  نقدية\n[٦،٥٠٠ or ٦١،٥٠٠]  أطراف\nDepreciation 34,875,000\nLoan 44,000,000\n2,910\n"
       "\n[meshpool] If figures from an attached picture go into 12,345 files: look."}]}


def book(path, **cells):
    wb = Workbook()
    wb.active.title = "Spread"
    for at, v in cells.items():
        wb.active[at] = v
    wb.save(path)
    return path


def test_the_figures_of_a_picture_are_read_from_the_message_in_any_digits():
    got = P.seen([{"role": "assistant", "content": "[Text in the attached image x (OCR)] 99,999"}, MSG])
    assert got == {"33905": "٣٣،٩٠٥", "6500": "٦،٥٠٠", "61500": "٦١،٥٠٠", "34875000": "34,875,000", "44000000": "44,000,000", "2910": "2,910"}
    assert P.seen([{"role": "user", "content": "Cash is 33,905."}]) == {}


def test_only_a_figure_one_digit_off_is_named_also_inside_a_formula(tmp_path):
    seen = P.seen([MSG])
    f = book(tmp_path / "a.xlsx", A1=32905, A2="=24875+1180", A3=45000, A4=2910, A5=61500, A6=71234, A7="=A1+A2", A8=2025)
    assert P.near(f, seen) == ["Spread!A1 uses 32,905; the text read from the picture has ٣٣،٩٠٥ (33,905).",
                               "Spread!A2 uses 24,875; the text read from the picture has 34,875,000."]
    assert P.near(book(tmp_path / "b.xlsx", A1=33905, A2="=34875+1180", A3=33805), seen) == []      # 33,905 is there: another figure
    assert P.near(f, {}) == []


def test_the_finish_check_asks_once_to_look_again_and_calls_nothing_wrong(tmp_path):
    book(tmp_path / "Spread.xlsx", A1="Cash", B1=32905)
    gate = Gate(tmp_path, 0, render=False, request="Fill in the template.", printed=P.seen([MSG]))
    said = gate.step("Done.")
    assert "Spread!B1 uses 32,905; the text read from the picture has ٣٣،٩٠٥ (33,905)." in said and "Put the reader's figure in the file now" in said and "a total printed on the page that fits only the figure the file has" in said
    assert "not right yet" not in said
    assert gate.step("I looked: it is 32,905.") == "" and not gate.note              # it goes back once, and the file is not called wrong
    assert Gate(tmp_path, 0, render=False, request="Fill in the template.").step("Done.") == ""


def test_a_figure_still_in_dispute_is_told_to_the_person_unless_the_reply_does(tmp_path):
    """The model kept 32,905 when asked and named only another figure as one to confirm: the person sent it on unwarned."""
    book(tmp_path / "Spread.xlsx", A6="Cash", C6=32905)
    seen, rep = P.seen([MSG]), {"files": [{"file": "Spread.xlsx"}]}
    said = P.unsaid(rep, tmp_path, seen, "Stock is to be confirmed. Cash is 32,905.")
    assert "Cash (C6) in Spread.xlsx: the file has 32,905, and the app's own reading of the picture is 33,905." in said
    assert "Cash (C6)" in P.unsaid(rep, tmp_path, seen, "", "ar") and "Please" not in P.unsaid(rep, tmp_path, seen, "", "ar")
    for told in ("Cash reads 32,905 or 33,905.", "Cash may be 33.9 million.", "النقدية ٣٢،٩٠٥ أو ٣٣،٩٠٥"):
        assert P.unsaid(rep, tmp_path, seen, told) == ""
    book(tmp_path / "Spread.xlsx", A6="Cash", C6=33905)
    assert P.unsaid(rep, tmp_path, seen, "Done.") == P.unsaid(rep, tmp_path, {}, "Done.") == ""


def test_a_total_that_two_lines_can_make_is_not_said_to_settle_it(tmp_path):
    """143,560 and 32,650 went out for the 142,560 and 33,650 on the page: "confirmed by the total", which both pairs make."""
    seen = {k: f"{int(k):,}" for k in ("142560", "32650", "198400", "38000", "11240", "423850")}
    f = book(tmp_path / "a.xlsx", B1=198400, B2=38000, B3=143560, B4=11240, B5=32650, B6="=SUM(B1:B5)")
    [said] = P.near(f, seen)
    assert "142,560 here with 33,650 in B5, where the file has 32,650, adds up to the same" in said and "name both figures to confirm" in said
    f = book(tmp_path / "b.xlsx", B1=198400, B2=38000, B3=143560, B4=11240, B5=45650, B6="=SUM(B1:B5)")
    assert "total can't tell" not in P.near(f, seen)[0]                              # no other line can have that slip
    f = book(tmp_path / "c.xlsx", B1=198400, B3=143560, B5=32650, B6="=B3+B1")
    assert "total can't tell" not in P.near(f, seen)[0]                              # 32,650 is in no sum with it


def test_a_whole_figure_is_kept_where_the_enlarged_page_read_letters(monkeypatch):
    """".LOA3I" stood in the text for a figure that the page at its usual size gave whole."""
    import numpy as np

    from meshpool_harness import ocr as O

    def box(x0, y0, x1, y1):
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    page = np.zeros((400, 300, 3), dtype=np.uint8)

    def run(script, arr):
        k, h = arr.shape[1] / 300, arr.shape[0] / 400
        big = arr.shape[1] > 300
        at = [box(10 * k, 10 * h, 60 * k, 20 * h), box(10 * k, 50 * h, 60 * k, 60 * h), box(10 * k, 90 * h, 200 * k, 100 * h)]
        return ([".LOA3I", "٣٢٫٦٥٠", "Total 5 abc"], 0.9, at) if big else (["١٤٢،٥٦٠", "٣٢،٦٥٠", "٤٢٣،٨٥٠"], 0.9, [at[0], at[1], box(80, 90, 130, 100)])
    monkeypatch.setattr(O, "_run", run)
    assert O._arabic(page)[0] == ["١٤٢،٥٦٠", "٣٢٫٦٥٠", "Total 5 abc"]                 # a wider piece is a line of words, not that figure


def test_a_page_held_askew_keeps_each_label_beside_its_own_figures():
    """Photographed 2.5 degrees askew, "finance cost" stood beside the profit before tax and a loan's lender beside the other loan's
    amount: over the width of a page the tilt is a whole row."""
    from meshpool_harness import ocr as O
    rows = [("104,270", "Operating profit of the year"), ("(47,360)", "Finance cost for the full year"), ("56,910", "Profit before income tax"),
            ("(13,810)", "Income tax charge for the year"), ("43,100", "Net profit for the full year"), ("9,200", "Provisions made in the year")]
    for tilt in (0.045, 0.0, -0.045):
        txts, boxes = [], []
        for i, (fig, label) in enumerate(rows):
            for t, x0, x1 in ((label, 40, 340), (fig, 900, 980)):
                y = 100 + 40 * i
                txts.append(t)
                boxes.append([(x0, y + tilt * x0), (x1, y + tilt * x1), (x1, y + 24 + tilt * x1), (x0, y + 24 + tilt * x0)])
        assert O._lines(txts, boxes).split("\n") == [f"{label}  {fig}" for fig, label in rows]
    assert O._tilt(boxes[:4]) == 0.0                                              # too little to tell


def test_a_figure_changes_only_when_one_reading_alone_closes_a_printed_total():
    """The reader had 32,650 for 33,650 and was unsure of that one digit; the total under it says which it was. Taking the
    likelier of two readings that both close a total was wrong one time in six, so then nothing changes."""
    from meshpool_harness import ocr as O
    col = [{198400: 0}, {38000: 0}, {142560: 0}, {32650: 0, 33650: 1.2, 32850: 2.0}, {11240: 0}, {423850: 0}]
    assert O._proved(col) == {3: 33650}
    two = [*col[:2], {142560: 0, 143560: 0.2}, *col[3:]]
    assert O._proved(two) == {}                                                   # 143,560 closes it as well
    assert O._proved([*col[:5], {422850: 0, 423850: 0.3}]) == {}                    # it adds up as read: nothing to settle
    assert O._proved([*col[:3], {32650: 0}, *col[4:]]) == {}                        # the reader was sure: the page may not add up
    grand = [{477140: 0}, {268915: 0}, {187460: 0}, {596050: 0, 596055: 1.1}, {1073195: 0, 1073190: 1.7}]
    assert O._proved(grand) == {}                                                 # either could be the one
    assert O._proved([*grand, {200000: 0}, {1073195: 0, 1073190: 0.6}]) == {3: 596055}                    # the grand total is there twice
    assert O._proved([{1284600: 0}, {-141780: 0, -1041780: 1.0}, {242820: 0}]) == {1: -1041780}          # brackets are minus


def test_a_figure_the_total_settled_shows_what_the_page_looked_like(monkeypatch):
    from meshpool_harness import ocr as O
    read = ["١٩٨٬٤٠٠", "٣٨٬٠٠٠", "١٤٢٬٥٦٠", "٣٢٬٦٥٠", "[١١٬٢٤٠ or ١١٬٣٤٠]", "٤٢٣٬٨٥٠", "Note 12"]
    boxes = [[(10, 40 * i), (90, 40 * i), (90, 40 * i + 20), (10, 40 * i + 20)] for i in range(7)]
    monkeypatch.setattr(O, "_choices", lambda img, b, want: {3: [("32650", 0.0), ("33650", 1.2)]})
    got = O._settled(None, read, boxes)
    assert got[3] == "٣٣،٦٥٠ [from the total; looks like ٣٢٬٦٥٠]" and got[:3] + got[4:] == read[:3] + read[4:]
    seen = P.seen([{"role": "user", "content": "\n[Text in the attached image p1.jpg (OCR)]\n" + "\n".join(got)}])
    assert "33650" in seen and "32650" not in seen and "11240" in seen and "423850" in seen
