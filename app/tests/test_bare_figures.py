"""A figure without a number format shows as it was worked out: 1.07773015600891 for a cover, -4373.8 beside -328.80 (Dec 2026, three of eight
finance cases). The check says so while the file is made, never as a fault, and leaves alone what a person typed or their own file has."""
import openpyxl

from engines.forge.tools import check_workbook


def _book(path, figures, fmt="General", label="Cover"):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Year", label])
    for n, x in enumerate(figures):
        ws.append([f"Year {n + 1}", x])
        ws.cell(n + 2, 2).number_format = fmt
    wb.save(path)
    return str(path)


def _said(path, sent=()):
    return "no number format" in check_workbook(path, sent=sent)[0]


def test_unrounded_ratios_and_uneven_amounts_are_named(tmp_path):
    assert _said(_book(tmp_path / "cover.xlsx", [1.07773015600891, 1.14249822089433, 1.06332462064715]))
    (tmp_path / "other").mkdir()                    # beside the first it would count as a later version of that file
    assert _said(_book(tmp_path / "other" / "amounts.xlsx", [-97724.45, -4373.8, 508.7, 116047.85], label="EUR"))


def test_it_is_a_hint_and_never_a_fault(tmp_path):
    from meshpool_harness.office_finish import proved
    from engines.forge.validate_xlsx import validate
    found = [f for f in validate(_book(tmp_path / "cover.xlsx", [1.07773015600891, 1.14249822089433, 1.06332462064715]))["failures"]
             if f.get("check") == "bare_figures"]
    assert found and not any(map(proved, found))


def test_figures_with_a_format_and_short_ones_are_left_alone(tmp_path):
    assert not _said(_book(tmp_path / "formatted.xlsx", [1.07773015600891, 1.14249822089433, 1.06332462064715], "0.00x"))
    assert not _said(_book(tmp_path / "typed.xlsx", [0.05, 1.25, 12, 0.375], label="Input"))
    assert not _said(_book(tmp_path / "whole.xlsx", [1310, 4520, 8000], label="Account"))


def test_a_file_that_has_it_already_keeps_its_own_look(tmp_path):
    (tmp_path / "sent").mkdir()
    figures = [1.07773015600891, 1.14249822089433, 1.06332462064715]
    theirs = _book(tmp_path / "sent" / "Cover.xlsx", figures)
    ours = _book(tmp_path / "Cover (2).xlsx", figures)
    assert not _said(ours, sent=[theirs])
