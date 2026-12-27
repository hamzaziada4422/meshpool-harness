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
    assert "Spread!B1 uses 32,905; the text read from the picture has ٣٣،٩٠٥ (33,905)." in said and "A total printed on the page that fits only one of them settles it" in said and "use the reader's figure" in said
    assert "not right yet" not in said and "٣ (3) has two" in said
    assert gate.step("I looked: it is 32,905.") == "" and not gate.note              # the person hears nothing of it
    assert Gate(tmp_path, 0, render=False, request="Fill in the template.").step("Done.") == ""
