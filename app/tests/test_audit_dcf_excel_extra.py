"""Tests for audit findings that came without a repro (M53, M54)."""


def test_the_dcf_says_the_two_terminal_values_use_different_discount_clocks(tmp_path):
    import test_sheets_statements as TS
    from openpyxl import load_workbook

    p = tmp_path / "m.xlsx"
    TS.build_model(p)
    ws = load_workbook(p)["DCF"]
    row = next(r for r in range(1, ws.max_row + 1) if str(ws.cell(row=r, column=1).value).startswith("Discount clocks"))
    f = ws.cell(row=row, column=2).value
    assert f.startswith("=") and "different clocks" in f and "Gordon" in f and "exit multiple" in f
