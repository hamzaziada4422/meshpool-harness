"""The spending limit per task takes a sane amount only: 99999999999999999999 saved as "Each task stops at
$100000000000000000000.00" (stress test of 0.0.47). The server decides, so the app and `meshpool settings set` agree;
what is kept is the decimal typed, never a float's rounding; and every reader holds to the same top amount."""
from __future__ import annotations

import pytest

from meshpool_harness import config as C
from meshpool_harness import settings_api as SA
from meshpool_harness.core import usage as U


@pytest.fixture(autouse=True)
def _own_home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    monkeypatch.setenv("MH_BUDGET_USD", "")
    monkeypatch.delenv("MH_BUDGET_USD")
    monkeypatch.delenv("MH_GOAL_USD", raising=False)


def _save(v):
    SA.save_settings({"values": {"MH_BUDGET_USD": v}})
    return C.read().get("MH_BUDGET_USD", "")


@pytest.mark.parametrize("typed,kept", [
    ("5", "5"), ("0.5", "0.5"), (" 2.50 ", "2.5"), ("10000", "10000"), ("10000.00", "10000"), ("1e3", "1000"),
    ("0.1", "0.1"), ("0.000001", "0.000001"), (7, "7"), ("0", "0"),
    ("0,5", "0.5"), ("12,50", "12.5"), ("1,000", "1000"), ("1,234.50", "1234.5"), ("1.234,50", "1234.5"), ("0,125", None),
    ("\u0660\u066b\u0665", "0.5"), ("\u06f1\u06f2", "12"), ("12.34", "12.34"), ("12.345", None), ("0.015", None), ("-0", "0"), ("0.00", "0"), ("", ""), ("   ", "")])
def test_an_amount_is_kept_as_the_decimal_typed(typed, kept):
    """A comma is a decimal sign or marks thousands, by where it stands. What would be shown as another amount is
    refused (None): 12.345 was kept and read "$12.35"."""
    if kept is None:
        with pytest.raises(ValueError, match=r"^Type at most two decimals, like 12\.34\. Type 0 for no limit\.$"):
            _save(typed)
        return
    assert _save(typed) == kept
    assert U.default_budget() == float(kept or 0)


@pytest.mark.parametrize("typed", ["99999999999999999999", "10000.01", "10000.00000000000000001", "1e5", "1e999", "1e999999999"])
def test_more_than_ten_thousand_is_refused_and_nothing_is_saved(typed):
    _save("5")
    with pytest.raises(ValueError, match=r"^Type an amount up to \$10,000, like 5\. Type 0 for no limit\.$"):
        _save(typed)
    assert C.read()["MH_BUDGET_USD"] == "5" and U.default_budget() == 5.0


@pytest.mark.parametrize("typed", ["-1", "-0.01", "nan", "NaN", "sNaN", "inf", "-inf", "Infinity", "abc", "$5", "1,00,0", "1,0000", "1.000.000", "1,2,3", ",5,", "-0,5", "1e-400", "-1e999"])
def test_what_is_not_an_amount_is_refused(typed):
    _save("5")
    with pytest.raises(ValueError, match=r"^Type an amount in dollars, like 5\. Type 0 for no limit\.$"):
        _save(typed)
    assert C.read()["MH_BUDGET_USD"] == "5"


def test_an_amount_saved_by_an_older_version_counts_as_the_top_one_everywhere():
    from meshpool_harness import shadow
    from meshpool_harness.agent import goal as G
    C.write({"MH_BUDGET_USD": "99999999999999999999"})
    U._CFG["at"] = 0.0                 # read the file now, not within the second
    assert U.default_budget() == 10_000.0 and U.start_task("c").budget == 10_000.0
    assert G.budgets()["usd"] == 10_000.0
    assert "$10,000.00" in shadow._cap()


def test_a_limit_that_is_not_a_number_means_no_limit_for_a_goal_too(monkeypatch):
    from meshpool_harness.agent import goal as G
    monkeypatch.setenv("MH_BUDGET_USD", "nan")
    assert U.default_budget() == 0.0 and G.budgets()["usd"] == 0.0


pytest.importorskip("playwright.sync_api")
from test_ui_bugs018 import app, page  # noqa: E402,F401  (the real app and a page on it)


def _billing(page):  # noqa: F811
    page.evaluate("() => { closeSettings(); openSettings('billing'); }")
    page.wait_for_selector("#bCapSave")


def test_the_page_refuses_it_and_says_the_amount_it_saved(page):  # noqa: F811
    _billing(page)
    for typed, says in (("99999999999999999999", "Type an amount up to $10,000, like 5. Type 0 for no limit."),
                        ("10000.000000000000001", "Type an amount up to $10,000, like 5. Type 0 for no limit."),
                        ("-1", "Type an amount in dollars, like 5. Type 0 for no limit."),
                        ("", "Type an amount in dollars, like 5. Type 0 for no limit."),
                        ("2.5", "Saved. Each task stops at $2.50."), ("10000", "Saved. Each task stops at $10,000.00."),
                        ("0,5", "Saved. Each task stops at $0.50."), ("1,000", "Saved. Each task stops at $1,000.00."),
                        ("12.345", "Type at most two decimals, like 12.34. Type 0 for no limit."),
                        ("1,2,3", "Type an amount in dollars, like 5. Type 0 for no limit."),
                        ("0", "Saved. There is no spending limit.")):
        page.fill("#bCap", "")
        page.type("#bCap", typed)            # key by key: a number box dropped the comma of "0,5" and saved 5
        page.evaluate("() => { document.querySelector('#bCapRes').textContent = ''; }")
        page.click("#bCapSave")
        page.wait_for_function("() => document.querySelector('#bCapRes').textContent")
        assert page.inner_text("#bCapRes") == says, typed
        assert ("bad" in page.get_attribute("#bCapRes", "class")) == says.startswith("Type"), typed
    page.evaluate("""() => { S.settings.fields.find(f => f.key === 'MH_BUDGET_USD').value = '99999999999999999999'; }""")
    assert page.evaluate("() => [spendCap(), capLine().includes('$10,000.00')]") == [10000, True]


def test_the_page_and_the_server_read_an_amount_the_same_way(page):  # noqa: F811
    _billing(page)
    for typed in ("0,5", "12,50", "1,000", "1,234.50", "1.234,50", "0,125", "1,0000", "1.000.000", "12.345", "0.015", "0.001",
                  "\u0660\u066b\u0665", "1e3", "abc", "-1", "10001"):
        try:
            want = float(U.clean_budget(typed))
        except ValueError as e:
            want = str(e)
        got = page.evaluate("t => { const c = capTyped(t); return c.bad ? T(c.bad) : c.v; }", typed)
        assert got == want, typed
