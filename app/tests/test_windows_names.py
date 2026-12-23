"""File and folder names Windows cannot make. Simulated: no Windows here."""
import pytest

from meshpool_harness import skills, winpath
from meshpool_harness.agent import office_mcp_server as O
from meshpool_harness.core.tools import ToolError, Workspace


def test_a_colon_or_another_forbidden_character_is_said_before_anything_is_written(tmp_path, monkeypatch):
    """On Windows "Q3: plan.md" writes into a hidden stream of an empty file "Q3": the text was gone from sight."""
    monkeypatch.setattr(winpath, "_WINDOWS", True)
    ws = Workspace(str(tmp_path), str(tmp_path / "out"))
    for bad in ("Q3: plan.md", "what?.md", "a|b.txt", "notes.", "dir /x.txt", 'say "hi".txt'):
        with pytest.raises(ToolError, match="on Windows"):
            ws.write_file(bad, "x")
    for sneaky in (".git::$INDEX_ALLOCATION/hooks/pre-commit", ".meshpool/hooks.json::$DATA"):   # .git and the rules by
        with pytest.raises(ToolError):                                                          # their NTFS other names
            ws.write_file(sneaky, "x")
    ws.write_file("خطة الربع الثالث.md", "x")
    ws.write_file(str(tmp_path / "sub" / "ok.md"), "x")
    assert sorted(p.name for p in tmp_path.iterdir() if p.name != "out") == ["sub", "خطة الربع الثالث.md"]


def test_the_check_reads_drive_unc_and_long_paths_and_is_off_elsewhere():
    for ok in (r"C:\Users\me\a.txt", "C:/a/b", r"\\srv\share\a.txt", r"\\?\C:\a\b.txt", r"..\a", "./a", "a/../b"):
        assert winpath.name_problem(ok, True) == "", ok
    assert winpath.name_problem(r"C:\a\b:c.txt", True) and winpath.name_problem("a\tb", True)
    assert winpath.name_problem("a:b", False) == ""


def test_generated_names_are_never_a_windows_device():
    assert O._safe_name("Aux.docx", "document.docx", ".docx") == "_Aux.docx"
    assert O._safe_name("Auxiliary.docx", "document.docx", ".docx") == "Auxiliary.docx"
    assert skills.slug("Con") == "con-skill" and skills.slug("console") == "console"
