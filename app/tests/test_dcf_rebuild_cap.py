"""A not-ready DCF is rebuilt a few times at most: a live Apple run rebuilt the same workbook eleven times in one turn."""
from pathlib import Path

from meshpool_harness.agent import office_mcp_server as O


def _res(tmp_path):
    return {"path": str(tmp_path / "Apple_DCF.xlsx"), "gate": {"passed": False, "status": "blocked",
            "review": [], "block": [{"code": "review", "message": "Revenue has no volume driver."}]},
            "assumptions": {}, "note": "", "market": {"text": ""}}


def test_the_fourth_not_ready_build_says_stop_rebuilding(tmp_path, monkeypatch):
    monkeypatch.setattr(O, "_DCF_BUILDS", {})
    monkeypatch.setattr(O, "_dcf_md_pass", lambda p: "")
    outs = [O._dcf_summary(_res(tmp_path), Path("x"), "", None)[0] for _ in range(4)]
    assert all("NOT READY TO SEND" in o for o in outs)
    assert "First fix what you can" in outs[2] and "do not call dcf_from_scanned again" not in outs[2]
    assert "build 4 of this workbook" in outs[3] and "do not call dcf_from_scanned again" in outs[3]


def test_the_cap_is_a_setting(tmp_path, monkeypatch):
    monkeypatch.setattr(O, "_DCF_BUILDS", {})
    monkeypatch.setattr(O, "_dcf_md_pass", lambda p: "")
    monkeypatch.setenv("MH_DCF_REBUILDS", "2")
    O._dcf_summary(_res(tmp_path), Path("x"), "", None)
    assert "do not call dcf_from_scanned again" in O._dcf_summary(_res(tmp_path), Path("x"), "", None)[0]
