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
