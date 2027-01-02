"""Which functions may be used is tried on the LibreOffice in use, not written down (30 Dec 2026: every guide forbade XLOOKUP by name, and the audit
called it a fault of the file). The stand-in here knows XLOOKUP or doesn't, whatever the real one does: xl_functions reads the values through
engines.sheets.qa.values_or_why, as the other checks do."""
import importlib
import importlib.util
import re
from argparse import Namespace
from pathlib import Path

import pytest
from openpyxl import load_workbook
from openpyxl.worksheet.formula import ArrayFormula

import audit_books as A
from engines.forge.common import find_soffice
from engines.office_kits import tools as KT
from engines.sheets import qa

APP = Path(__file__).resolve().parents[1]
needs_office = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
_CALL = re.compile(r"_xlfn\.XLOOKUP\(([^,()]+),([^,()]+),([^,()]+)\)", re.I)


@pytest.fixture
def xf(monkeypatch, tmp_path):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    from meshpool_harness import xl_functions
    return importlib.reload(xl_functions)


@pytest.fixture
def office(monkeypatch, tmp_path):
    """office(True): a LibreOffice that knows XLOOKUP. office(False): one that doesn't. Returns the list of its runs."""
    real = qa.values_or_why

    def set_(knows):
        runs = []

        def values(path):
            runs.append(str(path))
            wb = load_workbook(path)
            for ws in wb.worksheets:
                for row in ws.iter_rows():
                    for c in row:
                        f = c.value if isinstance(c.value, str) else getattr(c.value, "text", "")
                        if isinstance(f, str) and "XLOOKUP(" in f.upper():
                            c.value = _CALL.sub(r"INDEX(\3,MATCH(\1,\2,0))", f) if knows else "=NOSUCHFUNCTION(1)"
            q = tmp_path / f"standin{len(runs)}.xlsx"
            wb.save(q)
            return real(str(q))
        monkeypatch.setattr(qa, "values_or_why", values)
        return runs
    return set_


# ------------------------------------------------------------------------------------------------ trying a function
@needs_office
@pytest.mark.parametrize("knows", [True, False])
def test_a_function_works_where_this_libreoffice_works_it_out(knows, xf, office):
    office(knows)
    assert xf.works("XLOOKUP") is knows
    assert xf.works("SUM") is True


@needs_office
def test_the_answer_is_remembered(xf, office):
    runs = office(True)
    assert xf.works("XLOOKUP") is True
    n = len(runs)
    assert xf.works("XLOOKUP") is True and xf.works("xlookup") is True and xf.works("_xlfn.XLOOKUP") is True
    assert len(runs) == n


@needs_office
def test_another_build_is_tried_again(xf, office, monkeypatch, tmp_path):
    """The app brings a new LibreOffice with an update: what the old one couldn't do is not held against it."""
    from meshpool_harness import office_runtime
    office(False)
    assert xf.works("XLOOKUP") is False
    office(True)
    other = tmp_path / "soffice"
    other.write_text(f'#!/bin/sh\ncase "$*" in *--version*) echo "LibreOffice 99.1.0.1 0123456789";; *) exec "{find_soffice()}" "$@";; esac\n', encoding="utf-8")
    other.chmod(0o755)
    monkeypatch.setattr(office_runtime, "find_soffice", lambda *a, **k: str(other))
    assert xf.works("XLOOKUP") is True


def test_without_libreoffice_nothing_is_claimed_and_nothing_remembered(xf, monkeypatch):
    monkeypatch.setattr(qa, "values_or_why", lambda path: (None, "LibreOffice is not installed"))
    assert xf.works("XLOOKUP") is None and xf.works("SUM") is None


@needs_office
def test_the_real_one_is_believed(xf):
    """No version is written here: the answer is what this computer's LibreOffice gives."""
    got = {n: xf.works(n) for n in ("SUM", "TEXTJOIN", "MAXIFS", "XNPV", "INDEX", "NOSUCHFUNCTION")}
    assert got == {"SUM": True, "TEXTJOIN": True, "MAXIFS": True, "XNPV": True, "INDEX": True, "NOSUCHFUNCTION": False}


@needs_office
def test_xlookup_is_judged_by_its_value(xf, tmp_path):
    wb = A.plant(A.small(), ("Summary", "B1", "=_xlfn.XLOOKUP(2027,Model!B1:D1,Model!B7:D7)"))
    wb.save(tmp_path / "m.xlsx")
    v = A.recalculated(tmp_path / "m.xlsx")["Summary"]["B1"].value
    right = isinstance(v, (int, float)) and abs(v - 23.475) < 1e-9
    assert xf.works("XLOOKUP") is right


@needs_office
@pytest.mark.parametrize("name,change", [("SORT", lambda ws, c: ws.__setitem__(c.coordinate, 1)),                       # the first cell alone is filled
                                         ("TRANSPOSE", lambda ws, c: ws.__setitem__(c.coordinate, "=K!A1")),
                                         ("SUMIFS", lambda ws, c: ws.__setitem__(c.coordinate, 21)),                       # a wrong figure, no error
                                         ("TEXTJOIN", lambda ws, c: ws.__setitem__(c.coordinate, None))])                 # nothing at all
def test_only_the_whole_right_result_counts(name, change, xf, monkeypatch, tmp_path):
    real = qa.values_or_why

    def values(path):
        wb = load_workbook(path)
        for row in wb["Tried"].iter_rows():
            for c in row:
                if f"{name}(" in str(getattr(c.value, "text", c.value)):
                    change(wb["Tried"], c)
        wb.save(tmp_path / "changed.xlsx")
        return real(str(tmp_path / "changed.xlsx"))
    monkeypatch.setattr(qa, "values_or_why", values)
    assert xf.works(name) is False
    assert xf.works("SUM") is True


@pytest.mark.parametrize("end", [lambda p: (None, "LibreOffice could not recalculate the workbook: it did not finish in time"),
                                 lambda p: (_ for _ in ()).throw(OSError("disk"))])
@needs_office
def test_a_run_that_failed_is_not_repeated_for_every_function(end, xf, monkeypatch):
    runs = []
    monkeypatch.setattr(qa, "values_or_why", lambda path: runs.append(path) or end(path))
    assert [xf.works(n) for n in ("XLOOKUP", "LET", "SUM", "BINOM.DIST.RANGE")] == [None] * 4 and len(runs) == 1
    assert not xf._file().exists()
    monkeypatch.undo()                                      # a minute later LibreOffice is back
    xf._failed.clear()
    assert xf.works("SUM") is True


@needs_office
def test_the_answer_outlives_the_process_and_a_broken_file_does_no_harm(xf, office):
    runs = office(True)
    assert xf.works("XLOOKUP") is True
    again = importlib.reload(xf)
    assert again.works("XLOOKUP") is True and len(runs) == 1
    again._file().write_text('{"build": 3, "tried": ', encoding="utf-8")
    assert importlib.reload(again).works("XLOOKUP") is True and len(runs) == 2


def test_an_update_in_place_is_another_build(xf, monkeypatch, tmp_path):
    """On Linux the program is a script with the same date and size in every version."""
    from meshpool_harness import office_runtime
    exe = tmp_path / "soffice"
    exe.write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setattr(office_runtime, "find_soffice", lambda *a, **k: str(exe))
    (tmp_path / "versionrc").write_text("buildid=1", encoding="utf-8")
    old = xf._build()
    assert old and old == xf._build()
    (tmp_path / "versionrc").write_text("buildid=2", encoding="utf-8")
    assert xf._build() != old


@needs_office
def test_a_function_without_a_trial_of_its_own(xf):
    """Called with ones, enough to see whether it is known. One that would reach out of the workbook is never started."""
    assert xf.works("_xlfn.GAMMA") is True and xf.works("ERF.PRECISE") is True
    assert xf.works("A MADE UP NAME") is None and xf.works("") is None and xf.works(None) is None
    assert xf.works("WEBSERVICE") is None and xf.works("_xlfn.IMAGE") is None


def test_the_newer_functions_of_a_formula(xf):
    from openpyxl.worksheet.formula import ArrayFormula
    assert xf.newer("=_xlfn.XLOOKUP(1,A:A,B:B)+_xlfn.XLOOKUP(2,A:A,B:B)") == ["XLOOKUP"]
    assert xf.newer(ArrayFormula("A1:A3", "=_xlfn._xlws.SORT(B1:B3)")) == ["SORT"]
    assert xf.newer("=xlookup(1,A:A,B:B)") == ["XLOOKUP"]
    assert xf.newer("=_xlfn.LET(_xlpm.f,_xlfn.LAMBDA(_xlpm.x,_xlpm.x+1),_xlpm.f(2))") == ["LET", "LAMBDA"]
    for f in ('="XLOOKUP(1)"&A1', "='LET(x)'!A1+SUM(A1:A3)", "=BDP(A1)", "=OUTLET(1)", "XLOOKUP(1,2,3)", 5, None, "=SUM("):
        assert xf.newer(f) == [], f


@needs_office
def test_the_table_for_the_pull_request(xf, capsys):
    assert xf.main([]) == 0
    out = capsys.readouterr().out
    rows = [r for r in out.splitlines() if re.match(r"\| [A-Z]", r) and "| `=" in r]
    assert len(rows) >= 25 and "Tried on LibreOffice" in out and "not tried" not in out
    assert xf.main(["xlookup", "SORT"]) == 0
    out = capsys.readouterr().out
    assert "XLOOKUP: " in out and "Excel 2021" in out and "_xlfn._xlws.SORT(" in out and "ArrayFormula" in out


def test_the_table_without_libreoffice(xf, monkeypatch, capsys):
    from meshpool_harness import office_runtime
    monkeypatch.setattr(office_runtime, "find_soffice", lambda *a, **k: None)
    assert xf.works("SUM") is None
    assert xf.main([]) == 1 and "Nothing could be tried" in capsys.readouterr().out


# ------------------------------------------------------------------------------------------------ the audit
def _modelaudit(monkeypatch, tmp_path, works):
    from meshpool_harness import xl_functions
    monkeypatch.setattr(xl_functions, "works", works)
    monkeypatch.syspath_prepend(str(KT.MODELAUDIT.parent))
    spec = importlib.util.spec_from_file_location("modelaudit_tried", KT.MODELAUDIT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    A.plant(A.small(), ("Summary", "B1", "=_xlfn.XLOOKUP(2027,Model!B1:D1,Model!B7:D7)")).save(tmp_path / "m.xlsx")
    return mod.audit(str(tmp_path / "m.xlsx"), Namespace(no_recalc=True, recalc=None, sheets=None, strict=True, max=15, input_color=None, link_color=None))["UNSUPPORTED"]


def test_a_function_this_computer_works_out_is_no_finding(monkeypatch, tmp_path):
    assert _modelaudit(monkeypatch, tmp_path, lambda n: True) == []


def test_a_function_it_does_not_work_out_is_said_as_not_calculated_here(monkeypatch, tmp_path):
    got = _modelaudit(monkeypatch, tmp_path, lambda n: "LOOKUP" not in n.upper())
    assert len(got) == 1 and "Summary!B1" in got[0] and "XLOOKUP" in got[0] and "not calculated here" in got[0], got


def test_a_function_that_could_not_be_tried_is_not_called_wrong(monkeypatch, tmp_path):
    got = _modelaudit(monkeypatch, tmp_path, lambda n: None)
    assert all("could not be tried" in x or "not tried" in x for x in got), got


def _audited(monkeypatch, tmp_path, works, **cells):
    """The lines on functions that modelaudit gives for a book with these formulas on Summary."""
    from meshpool_harness import xl_functions
    monkeypatch.setattr(xl_functions, "works", works)
    monkeypatch.syspath_prepend(str(KT.MODELAUDIT.parent))
    spec = importlib.util.spec_from_file_location("modelaudit_tried", KT.MODELAUDIT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    wb = A.small()
    wb.create_sheet("LET(1)")
    for c, f in cells.items():
        wb["Summary"][c] = f
    wb.save(tmp_path / "m.xlsx")
    return mod.audit(str(tmp_path / "m.xlsx"), Namespace(no_recalc=True, recalc=None, sheets=None, strict=True, max=15, input_color=None, link_color=None))["UNSUPPORTED"]


def test_it_is_seen_inside_an_array_formula_and_beside_others(monkeypatch, tmp_path):
    from openpyxl.worksheet.formula import ArrayFormula
    got = _audited(monkeypatch, tmp_path, lambda n: n not in ("SORT", "LET", "TEXTSPLIT"), D1=ArrayFormula("D1:D3", "=_xlfn._xlws.SORT(Model!B7:B9)"),
                   D5="=IFERROR(_xlfn.LET(_xlpm.x,2,_xlpm.x+1),0)", D6='=_xlfn.TEXTSPLIT("a-b","-")', D7='=_xlfn.TEXTJOIN("-",TRUE,A1:A2)')
    assert [g.split(":")[0] for g in got] == ["Summary!D1", "Summary!D5", "Summary!D6"] and all("not calculated here" in g for g in got), got


def test_right_formulas_raise_nothing_wherever_they_are_calculated(monkeypatch, tmp_path):
    got = _audited(monkeypatch, tmp_path, lambda n: n not in ("LET", "FILTER", "SORT", "XLOOKUP"), D1='="LET(x) and FILTER(y)"', D2="='LET(1)'!A1",
                   D3='=_xlfn.TEXTJOIN("-",TRUE,A1:A2)', D4="=NETWORKDAYS.INTL(1,8)", D5="=INDEX(Model!B7:D7,MATCH(2027,Model!B1:D1,0))", D6='=BDP("x")')
    assert got == []


@needs_office
def test_a_sound_workbook_with_a_newer_function_is_not_called_faulty(tmp_path):
    """The same workbook with INDEX and with XLOOKUP: one counts no more issues than the other, whatever this computer calculates."""
    import subprocess
    import sys
    said = []
    for f in ("=INDEX(Model!B7:D7,MATCH(Model!D1,Model!B1:D1,0))", "=_xlfn.XLOOKUP(Model!D1,Model!B1:D1,Model!B7:D7)"):
        A.plant(A.small(), ("Summary", "B1", f)).save(tmp_path / "m.xlsx")
        r = subprocess.run([sys.executable, str(KT.MODELAUDIT), str(tmp_path / "m.xlsx")], capture_output=True, text=True, timeout=120)
        said.append(r.stdout.splitlines()[-1])
    assert said[0] == said[1], said


# ------------------------------------------------------------------------------------------------ the guides
GUIDES = ["defaults/skills/excel-model/SKILL.md", "defaults/skills/anthropic-xlsx/SKILL.md", "engines/office_kits/excel/STANDARDS.md", "engines/office_kits/excel/PLAYBOOK.md", "meshpool_harness/dcf_agent.py"]
NEW = r"`?(?:XLOOKUP|XMATCH|FILTER|SORT|UNIQUE|SEQUENCE|LET|LAMBDA|dynamic arrays?)`?"
BAN = re.compile(rf"(?i)(?:\bnever use|\bnot|\bno|\bdon['’]t use|\bavoid)\W{{1,6}}(?:the )?{NEW}")
TRIED = re.compile(r"(?i)(?:this|the) computer['’]?s?(?: LibreOffice)? (?:calculates|works (?:it|them) out)|calculated here|xl_functions")


@pytest.mark.parametrize("guide", GUIDES)
def test_no_guide_forbids_a_function_by_name(guide):
    text = (APP / guide).read_text(encoding="utf-8")
    assert BAN.findall(text) == [], BAN.findall(text)


@pytest.mark.parametrize("guide", GUIDES)
def test_every_guide_gives_the_same_rule(guide):
    """A newer function is fine when this computer calculates it and the person's Excel is new enough; an older one when in doubt."""
    text = (APP / guide).read_text(encoding="utf-8")
    rule = [p for p in re.split(r"\n(?=[-|#]|\s*\n)", text) if re.search(r"(?i)newer functions?|XLOOKUP", p) and TRIED.search(p)]
    assert rule and any(re.search(r"(?i)older|INDEX", p) for p in rule), f"{guide}: no line says that it depends on what is calculated here"


@pytest.mark.parametrize("guide", GUIDES[:2] + GUIDES[3:4])
def test_the_guides_give_the_first_excel_of_each_function_as_the_trials_do(guide):
    from meshpool_harness import xl_functions
    text = (APP / guide).read_text(encoding="utf-8")
    part = next(p for p in text.split("\n") if "2019" in p and "2021" in p and "2024" in p)
    part = part[part.index("TEXTJOIN", part.index("2019") - 90):]
    for year in (2019, 2021, 2024):
        names, part = part.split(str(year), 1)
        names = re.findall(r"[A-Z]{3,}", names)
        assert names and all(xl_functions.since(n) == year for n in names), (year, names)
    for n in ("XLOOKUP", "FILTER", "SORT"):
        written = xl_functions.TRIED[n][1].split("(")[0] + "("
        assert written in text, written
    assert "ArrayFormula(" in text


@pytest.mark.parametrize("name", ["excel-model", "anthropic-xlsx", "dcf-model", "finance-model-check", "excel-model-edit"])
def test_an_install_that_never_changed_the_guide_gets_the_new_one(name):
    """The guide in a person's data folder is renewed only when the text they have is one that meshpool shipped."""
    import hashlib
    import subprocess

    from meshpool_harness import skills
    r = subprocess.run(["git", "show", f"v0.0.57:app/defaults/skills/{name}/SKILL.md"], capture_output=True, cwd=APP)
    if r.returncode:
        pytest.skip("the tag v0.0.57 is not in this checkout")
    assert hashlib.sha256(r.stdout).hexdigest() in skills.REFRESHED_DEFAULTS[name]


# ---------------------------------------------------------------------------------------------------- what recalc_and_read says of such a cell
def _errors(xf, monkeypatch, known, cells, errs):
    """The report on a workbook with these formulas, where the LibreOffice in use knows a function as `known` says."""
    import openpyxl

    from meshpool_harness import xl_cells as XC
    monkeypatch.setattr(xf, "works", lambda name: known.get(xf.bare(name)))
    wb = openpyxl.Workbook()
    for at, f in cells.items():
        wb.active[at] = f
    return XC.error_report({"Sheet": errs}, forms=wb)


@pytest.mark.parametrize("cells, errs", [
    ({"A1": "=_xlfn.LAMBDA(_xlpm.x,_xlpm.x+1)(2)"}, [("A1", "#VALUE!")]),
    ({"D1": ArrayFormula("D1:D3", "=_xlfn._xlws.FILTER(A1:A9,B1:B9>1)")}, [("D1", "#VALUE!"), ("D2", "#VALUE!"), ("D3", "#VALUE!")]),
    ({"D1": ArrayFormula("D1:E2", "=_xlfn._xlws.SORT(A1:B2)")}, [("D1", "#NAME?"), ("E1", "#NAME?"), ("D2", "#NAME?"), ("E2", "#NAME?")])])
def test_a_function_not_worked_out_here_is_no_error_to_repair(xf, monkeypatch, cells, errs):
    text = _errors(xf, monkeypatch, {"LAMBDA": False, "FILTER": False, "SORT": False}, cells, errs)
    assert text.startswith("Not calculated here") and "fix the first cause" not in text, text


@pytest.mark.parametrize("cells, errs, known", [
    ({"A1": "=1+B1", "B1": "text"}, [("A1", "#VALUE!")], {}),                                                   # words in a sum
    ({"A1": '=_xlfn.TEXTJOIN(",",TRUE,B1:B3)+1'}, [("A1", "#VALUE!")], {"TEXTJOIN": True}),                      # the function works, the formula doesn't
    ({"A1": "=_xlfn.LAMBDA(_xlpm.x,_xlpm.x+1)(2)"}, [("A1", "#VALUE!")], {"LAMBDA": None}),                      # it could not be tried: nothing is claimed
    ({"D1": ArrayFormula("D1:D2", "=A1:A2/B1:B2")}, [("D1", "#DIV/0!"), ("D2", "#DIV/0!")], {})])
def test_a_real_error_stays_one(xf, monkeypatch, cells, errs, known):
    text = _errors(xf, monkeypatch, known, cells, errs)
    assert "fix the first cause" in text and "Not calculated here" not in text, text
