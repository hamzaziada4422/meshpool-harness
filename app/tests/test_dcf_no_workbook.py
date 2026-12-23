"""M33: a DCF ask that made no spreadsheet must not end on an unrelated Word file named as the result."""
from meshpool_harness.office_intent import lacks_workbook, wants_workbook

ASK = "Build a DCF valuation of Edita Food Industries with a deck"


def test_a_dcf_ask_wants_a_workbook_and_a_memo_is_not_one():
    assert wants_workbook(ASK) and wants_workbook("Make a three statement model for Microsoft")
    assert lacks_workbook(ASK, ["spend.docx"]) and lacks_workbook(ASK, [])
    assert not lacks_workbook(ASK, ["spend.docx", "Edita_DCF.xlsx"])
    assert not lacks_workbook("Summarise this memo into a one pager", ["memo.docx"])


def test_the_chat_keeps_its_name_when_only_a_memo_came_out(tmp_path, monkeypatch):
    from meshpool_harness.ui import agent_api as A
    monkeypatch.setattr(A, "SESSIONS", tmp_path)
    sid = "ab12cd34ef57"
    (tmp_path / sid).mkdir()
    root = tmp_path / "w"
    root.mkdir()
    (root / "spend.docx").write_bytes(b"x")
    (root / "Edita_DCF.xlsx").write_bytes(b"x")
    assert A.retitle_from_work(sid, root, [{"path": "spend.docx"}], asked=ASK) == ""
    assert A.read_meta(sid).get("title") != "Spend"
    # with the workbook made its name still says less than this ask, so the ask names the chat (B4); a plain ask takes it
    made = [{"path": "spend.docx"}, {"path": "Edita_DCF.xlsx"}]
    assert A.retitle_from_work(sid, root, made, asked=ASK) == ""
    (root / "Spend_By_Region.docx").write_bytes(b"x")
    assert A.retitle_from_work(sid, root, [{"path": "Spend_By_Region.docx"}], asked="Build a DCF") == ""
    assert A.retitle_from_work(sid, root, made, asked="Build me a financial model") == "Edita DCF"
