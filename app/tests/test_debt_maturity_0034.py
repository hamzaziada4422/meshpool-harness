"""The borrowings' repayment profile from the maturity table (0.0.34, the owner's Edita review). Fictional figures."""
from __future__ import annotations

import types

from engines.sheets import debt_maturity as DM


def _page(columns, rows, title="21. Financial risk management", units="CU"):
    cells = lambda xs: [types.SimpleNamespace(pick=x) for x in xs]  # noqa: E731
    return types.SimpleNamespace(index=60, kind="other", title=title, units=units, columns=columns,
                                 rows=[types.SimpleNamespace(label=lab, cells=cells(xs)) for lab, xs in rows])


def test_time_bands_are_read_from_their_headers():
    assert DM._band("Less than 6 months CU") == (0.0, 0.5)
    assert DM._band("Between 6 months and 1 year") == (0.5, 1.0)
    assert DM._band("Current / Between 1 and 5 years") == (1.0, 5.0)
    assert DM._band("More than 5 years") == (5.0, 10.0)
    assert DM._band("Within 1 year") == (0.0, 1.0)
    assert DM._band("Between 2 and 5 years") == (2.0, 5.0)
    assert DM._band("Total") is None and DM._band("Carrying amount") is None


def test_the_profile_spreads_the_bands_over_the_years_and_takes_the_last_year_end():
    p = _page(["Less than 1 year", "Between 1 and 2 years", "Between 2 and 5 years", "Over 5 years", "Total"], [
        ("December 31, 2025", ["", "", "", "", ""]),
        ("Borrowings", ["100", "100", "300", "100", "600"]),
        ("Bank overdraft", ["50", "-", "-", "-", "50"]),
        ("Lease liabilities", ["10", "10", "30", "50", "100"]),
        ("December 31, 2024", ["", "", "", "", ""]),
        ("Borrowings", ["999", "0", "0", "0", "999"]),
    ], units="CU millions")
    pr = DM.profile(types.SimpleNamespace(pages=[p]), 2025, 5)
    assert [round(x, 4) for x in pr["shares"]] == [0.1667, 0.1667, 0.1667, 0.1667, 0.1667]
    assert round(pr["beyond"], 4) == 0.1667
    assert pr["overdraft_m"] is not None and pr["page"] == 61


def test_no_maturity_table_gives_no_profile():
    p = _page(["2025", "2024"], [("Borrowings", ["100", "90"])])
    assert DM.profile(types.SimpleNamespace(pages=[p]), 2025, 5) is None
