"""Every Excel error value is caught by each delivery check (restrictions audit, 9 Dec 2026)."""
import pytest

ALL = ["#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!", "#NULL!", "#SPILL!", "#CALC!", "#GETTING_DATA"]


@pytest.mark.parametrize("err", ALL)
def test_each_error_value_is_listed(err):
    from engines.sheets import qa, review_digest
    from engines.valuation import dcf_md
    from meshpool_harness import xl_values
    from meshpool_harness.agent import core
    assert err.startswith(qa.ERRORS) and err.startswith(review_digest.ERRORS) and err.startswith(dcf_md.ERRORS)
    assert err in core._XL_ERRORS and err in xl_values._ERRORS
