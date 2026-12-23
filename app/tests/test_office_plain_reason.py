"""What a person reads when LibreOffice is missing names no setting and no "source checkout"."""
from meshpool_harness import office_finish, office_runtime


def test_plain_reason_has_no_setting_names(monkeypatch):
    for packaged in (True, False):
        monkeypatch.setattr(office_runtime, "is_packaged", lambda p=packaged: p)
        why = office_runtime.plain_reason()
        assert "MH_" not in why and "checkout" not in why and "SOFFICE" not in why, why


def test_the_office_checks_line_uses_it(monkeypatch):
    monkeypatch.setattr(office_runtime, "find_soffice", lambda: None)
    report = {"files": [{"file": "a.xlsx", "unchecked": ["values"], "error": "", "fails": []}]}
    out = office_finish.answer_note(report)
    assert out == ("I could not recalculate the figures in a.xlsx on this computer. Open it in Excel and look at the totals before you use it."), out
