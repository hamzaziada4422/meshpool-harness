"""Fixed assets by asset class from the PPE note (0.0.34, the owner's Edita review). Fictional figures throughout."""
from __future__ import annotations

import types

from engines.sheets import ppe_classes as P
from meshpool_harness.scanread import is_note_page, kind_of_title


def _page(title, columns, rows, kind="other", index=40, units="CU"):
    cells = lambda xs: [types.SimpleNamespace(pick=x) for x in xs]  # noqa: E731
    return types.SimpleNamespace(index=index, kind=kind, title=title, units=units, columns=columns,
                                 rows=[types.SimpleNamespace(label=lab, is_head=None, cells=cells(xs)) for lab, xs in rows])


COLS = ["Land CU", "Buildings CU", "Plant and machinery CU", "Assets under construction CU", "Total CU"]
NBV = _page("12. Property, plant and equipment", COLS, [
    ("As at January 1, 2025", ["", "", "", "", ""]),
    ("Cost", ["50,000,000", "400,000,000", "900,000,000", "60,000,000", "1,410,000,000"]),
    ("Accumulated depreciation", ["-", "(100,000,000)", "(300,000,000)", "-", "(400,000,000)"]),
    ("Net book value", ["50,000,000", "300,000,000", "600,000,000", "60,000,000", "1,010,000,000"]),
    ("Year ended December 31, 2025", ["", "", "", "", ""]),
    ("Opening net book value", ["50,000,000", "300,000,000", "600,000,000", "60,000,000", "1,010,000,000"]),
    ("Additions", ["-", "10,000,000", "20,000,000", "170,000,000", "200,000,000"]),
    ("Depreciation charge", ["-", "(15,000,000)", "(60,000,000)", "-", "(75,000,000)"]),
    ("Disposals", ["-", "-", "(8,000,000)", "-", "(8,000,000)"]),
    ("Accumulated depreciation of disposals", ["-", "-", "6,000,000", "-", "6,000,000"]),
    ("Transfers from assets under construction", ["-", "40,000,000", "80,000,000", "(120,000,000)", "-"]),
    ("Foreign currency translation differences", ["-", "1,000,000", "2,000,000", "-", "3,000,000"]),
    ("Closing net book value", ["50,000,000", "336,000,000", "640,000,000", "110,000,000", "1,136,000,000"]),
    ("As at December 31, 2025", ["", "", "", "", ""]),
    ("Restatement amount", ["-", "-", "5,000,000", "-", "5,000,000"]),
    ("Net book value", ["50,000,000", "336,000,000", "640,000,000", "110,000,000", "1,136,000,000"]),
    ("13. Right-of-use assets", ["", "", "", "", ""]),
    ("Additions during the year", ["9,000,000", "9,000,000", "9,000,000", "", "27,000,000"]),
])

ROLL = _page("Notes to the financial statements", ["Buildings", "Vehicles", "Total"], [
    ("8 Property, plant and equipment", ["", "", ""]),
    ("Cost", ["", "", ""]),
    ("At 1 January 2024", ["500", "200", "700"]),
    ("Additions", ["30", "20", "50"]),
    ("Disposals", ["(10)", "-", "(10)"]),
    ("At 31 December 2024", ["520", "220", "740"]),
    ("Accumulated depreciation", ["", "", ""]),
    ("At 1 January 2024", ["100", "50", "150"]),
    ("Charge for the year", ["20", "30", "50"]),
    ("Disposals", ["(4)", "-", "(4)"]),
    ("At 31 December 2024", ["116", "80", "196"]),
    ("Net book value at 31 December 2024", ["404", "140", "544"]),
], kind="notes", units="CU '000")


def test_a_numbered_note_heading_is_a_note_and_a_date_is_not():
    assert kind_of_title("12. Property, plant and equipment") == "notes"
    assert kind_of_title("9.1 Intangible assets") == "notes"
    assert kind_of_title("15 Decommissioning provision") == "notes"
    assert kind_of_title("31 December 2025") == ""
    assert kind_of_title("30 Sept. 2025") == ""
    assert kind_of_title("3 Consolidated statement of cash flows") == "cf"
    assert is_note_page(NBV)                         # read as "other" before the fix, a note now


def test_the_movement_of_book_value_is_read_class_by_class_and_ties():
    m = P._page_movements(NBV)
    assert list(m) == [2025]
    y = m[2025]
    assert y["additions"]["Assets under construction"] == 170_000_000
    assert y["disposals"]["Plant and machinery"] == -2_000_000          # cost less its depreciation
    assert y["transfers"]["Assets under construction"] == -120_000_000
    assert "other" not in y                           # the restatement in the year-end balance block is not a movement
    for k in ("Land", "Buildings", "Plant and machinery", "Assets under construction"):
        moved = sum(y[ln].get(k, 0.0) for ln in y if ln != "closing")
        assert abs(moved - y["closing"][k]) < 1, k


def test_the_cost_and_depreciation_roll_forward_is_read_in_its_units():
    fin = types.SimpleNamespace(pages=[ROLL], value=lambda k, y: None, scale=1.0, path="x.pdf")
    m = P.movements(fin)
    assert m["classes"] == ["Buildings", "Vehicles"]
    y = m["years"][2024]
    assert y["additions"] == {"Buildings": 0.03, "Vehicles": 0.02}       # CU '000 to millions
    assert y["depreciation"] == {"Buildings": -0.02, "Vehicles": -0.03}
    assert abs(y["disposals"]["Buildings"] - -0.006) < 1e-9
    assert y["closing"] == {"Buildings": 0.404, "Vehicles": 0.14}


def test_the_next_note_on_the_page_is_not_read_as_fixed_assets():
    assert "Right-of-use" not in " ".join(P._page_movements(NBV)[2025].keys())
    assert P._page_movements(NBV)[2025]["additions"]["Land"] == 0.0


def test_a_class_name_keeps_letters_that_are_not_the_page_currency():
    assert P._clean("Computers and IT", "CU") == "Computers and IT"
    assert P._clean("Land CU", "CU") == "Land"
    assert P._clean("Machinery EGP", "") == "Machinery"
