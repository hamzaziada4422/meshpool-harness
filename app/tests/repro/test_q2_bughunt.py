"""Q2 bug hunt (report-only). Each test asserts the CORRECT behaviour and is xfail(strict=True): it fails today and
turns into a suite failure (XPASS) when the bug is fixed, so the marker must then be removed.
Brain pages: brain/findings/Q2-*.md"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from meshpool_harness import offline as OFF  # noqa: E402
from meshpool_harness.agent import check_guard as CG  # noqa: E402
from meshpool_harness.agent import honesty as H  # noqa: E402

BUG = pytest.mark.xfail(strict=True, reason="open bug, see brain finding")


def _refuse(cmd, profile="work"):
    return CG.refuse("bash", {"command": cmd}, profile, Path("/home/u/proj"))


# Q2-001: reading a check file is refused when the command has any ">" (2>&1, a comparison, a redirect elsewhere)
@pytest.mark.parametrize("cmd", [
    "cat brief.json 2>&1 | head",
    "grep revenue facts.json > /tmp/out.txt",
    "python3 -c \"import json;d=json.load(open('facts.json'));print(d['rev']>=5)\"",
])
def test_q2_001_reading_work_files_is_not_refused(cmd):
    assert _refuse(cmd) == ""


# Q2-002: an ordinary "say ok then exit 0" command is treated as a faked check result
@pytest.mark.parametrize("cmd", ["echo ok; exit 0", "python3 -c \"import sys; print('ok'); sys.exit(0)\""])
def test_q2_002_exit_zero_after_ok_is_not_tamper(cmd):
    assert _refuse(cmd, "code") == ""


# Q2-003: the no-internet fallback screen refuses commands that only mention a URL or a word like ping or dig
@pytest.mark.parametrize("cmd", [
    'python3 build.py --note "Source: https://www.sec.gov/Archives/x"',
    "python3 -c \"ns={'a':'http://schemas.openxmlformats.org/drawingml/2006/main'}; print(ns)\"",
    'echo "dig into the margin bridge"',
    'grep -n "ping" notes.txt',
])
def test_q2_003_offline_screen_does_not_refuse_local_text(cmd):
    assert OFF.screen(cmd) == ""


# Q2-004: a truncated or empty check key is kept forever and then signs with an empty key
def test_q2_004_empty_check_key_is_replaced(tmp_path, monkeypatch):
    from engines.forge import integrity as I
    monkeypatch.setattr(I, "_data_dir", lambda: tmp_path)
    (tmp_path / I.KEY_NAME).write_bytes(b"")
    assert len(I._key()) >= 32


# Q2-005: a "not" earlier in the sentence switches the unbacked-claim check off
def test_q2_005_negation_elsewhere_does_not_hide_a_false_claim():
    s = "There was nothing I could not fix, and I verified every figure against the 10-K."
    assert H.unbacked_claims(s, []) != []


# Q2-006: rewriting an unbacked sentence drops the bullet marker of a list item
def test_q2_006_rewrite_keeps_list_marker():
    final = "Summary:\n- I checked the totals against the 10-K.\n- Deck is saved."
    out = H.rewrite_unbacked(final, H.unbacked_claims(final, []))
    assert "\n- I did not check" in out


# Q2-007: the source scan walks into node_modules before filtering it out
def test_q2_007_source_scan_does_not_visit_excluded_folders(tmp_path, monkeypatch):
    (tmp_path / "a.txt").write_text("revenue 100")
    nm = tmp_path / "node_modules" / "x"
    nm.mkdir(parents=True)
    for i in range(50):
        (nm / f"f{i}.txt").write_text("x")
    seen = []
    real = Path.is_file

    def spy(self, *a, **k):
        seen.append(str(self))
        return real(self, *a, **k)
    monkeypatch.setattr(Path, "is_file", spy)
    H.source_texts(tmp_path, [], [])
    assert not [s for s in seen if "node_modules" in s]


# Q2-008: a cell reference to text inside SUM(a, b) is ignored by Excel, the preview calculator gives #VALUE!
def test_q2_008_sum_of_cell_refs_ignores_text_cells(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    from meshpool_harness import xl_eval as X
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "S"
    ws["A1"], ws["A3"], ws["B1"] = 10, "n/a", "=SUM(A1,A3)"
    p = tmp_path / "t.xlsx"
    wb.save(p)
    assert X.compute(p, {("S", "B1"): "=SUM(A1,A3)"}).get(("S", "B1")) == 10.0


# Q2-009: two chosen slide-library files with non-English names land on the same staged file name
def test_q2_009_staged_non_ascii_names_do_not_collide(tmp_path, monkeypatch):
    from meshpool_harness import config as C
    from meshpool_harness import slide_library as S
    monkeypatch.setattr(C, "home", lambda: tmp_path)
    a = S.stage("b1", "تقرير.pptx", b"A")
    b = S.stage("b1", "ميزان.pptx", b"B")
    assert a["name"] != b["name"]
    assert len(list(Path(a["folder"]).iterdir())) == 2


# Q2-010: a growth rate or margin the user types is compared with a level in the file and reported as a conflicting figure
@pytest.mark.parametrize("asked", ["Is revenue up 12% on last year?", "Show EBITDA margin of 20% on slide 3"])
def test_q2_010_percent_is_not_compared_with_an_amount(asked):
    src = [("fin.csv", "Revenue,480\nEBITDA,96\nNet income 40.2")]
    assert H.conflicts(asked, src) == []


# Q2-011: the workbook preview drops the thousands separator for any whole number from 1900 to 2100 (treated as a year)
def test_q2_011_amounts_between_1900_and_2100_get_a_separator_like_their_neighbours():
    from meshpool_harness.ui import previews as P
    col = [P._plain(x) for x in (1500, 1950, 2150)]
    assert all("," in c for c in col), col


# Q2-005/006/010 follow-ups: real finance wording
@pytest.mark.parametrize("asked", [
    "Revenue grew 12% year on year", "EBITDA margin 20%", "revenue growth of 12 percent", "EBITDA at 8.5x",
    "EV/EBITDA 8.5", "revenue per share 4.2", "EBITDA up 300 bps", "net income margin 8.4%", "revenue CAGR 11.5",
    "EBITDA multiple of 9.5", "revenue of 480 million", "revenue EGP 480m", "revenue $0.48bn"])
def test_finance_rates_multiples_and_scales_are_not_corrected(asked):
    src = [("fin.csv", "Revenue,480\nEBITDA,96\nNet income 40.2\nEBITDA margin,20%")]
    assert H.conflicts(asked, src) == []


def test_a_real_amount_conflict_is_still_reported():
    cs = H.conflicts("Our revenue was $520m in 2025, build the deck", [("fin.txt", "Revenue was $480m in 2025.\nEBITDA was $96m.")])
    assert cs and cs[0]["sourced"] == "$480m"
    # with no year, unit or owner on either side it can't be known that both are the same figure
    assert H.conflicts("Revenue is 520 this year, build the deck", [("fin.csv", "Revenue,480\nEBITDA,96")]) == []


def test_negation_applies_only_to_its_own_clause():
    assert H.unbacked_claims("Nothing I could not fix, and I verified against the 10-K.", [])
    assert H.unbacked_claims("I have not yet been able to verify the 10-K.", []) == []
    assert H.unbacked_claims("I did not check the 10-K.", []) == []
    assert H.unbacked_claims("The totals were not verified against the 10-K.", []) == []


def test_numbered_item_keeps_its_marker():
    final = "Notes:\n1. I verified the totals against the 10-K.\n2. Deck saved."
    out = H.rewrite_unbacked(final, H.unbacked_claims(final, []))
    assert "Deck saved." in out and "I did not check" in out


def test_source_scan_is_capped_and_cached(tmp_path):
    for d in ("node_modules", ".venv", ".git", "venv"):
        (tmp_path / d).mkdir()
        (tmp_path / d / "a.txt").write_text("revenue 1")
    (tmp_path / "ok.txt").write_text("revenue 100")
    H.new_turn()
    assert [n for n, _ in H.source_texts(tmp_path, [], [])] == ["ok.txt"]
    (tmp_path / "late.txt").write_text("revenue 7")
    assert [n for n, _ in H.source_texts(tmp_path, [], [])] == ["ok.txt"]   # cached for the turn
    H.new_turn()
    assert len(H.source_texts(tmp_path, [], [])) == 2
