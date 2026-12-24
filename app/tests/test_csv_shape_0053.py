"""X1: a CSV becomes a workbook with every digit, one column per field, and its decimal comma read as one."""
import openpyxl
import pytest

from meshpool_harness import capabilities as CAP, csv_shape as CS, docread, office_runtime
from meshpool_harness.agent import office_mcp_server as O
from meshpool_harness.ui import previews as PV

CLIENTS = ("Code{s}Account{s}Phone{s}Card{s}Amount{s}Ref\n00123{s}6221234567890123456{s}+20 100 123 4567{s}4111 1111 1111 1111{s}{a}{s}12E4\n"
           "00077{s}6221234567890123999{s}+20 111 222 3334{s}4111 1111 1111 1112{s}80{s}13E4\n")


@pytest.mark.parametrize("text,want", [("a;b\n1,5;2,5\n", (";", 0)), ("a,b\nx; y,2\n", (",", 0)), ("a\tb\n1\t2\n", ("\t", 0)),
                                       ("a|b|c\n1|2|3\n", ("|", 0)), ("one\ntwo\n", (",", 0)), ("sep=;\na;b\n", (";", 1)),
                                       ('"sep=\\t"\r\na\tb\n', ("\t", 1)), ("\ufeffsep=|\na|b\n", ("|", 1)),
                                       ('n,"a;b"\nm,"c;d"\n', (",", 0)), ("", (",", 0))])
def test_the_separator(text, want):
    assert CS.separator(text) == want
    assert docread.sniff_delimiter(text) == want[0]


def test_which_columns_are_text_and_which_decimal_sign():
    got = CS.calc_filter("a;b;c;d;e\n007;0,5;1.200,50;0;x\n1;-0,25;80;0,1;y\n")
    assert got.split(":")[1].split(",")[:6] == ["59", "34", "76", "1", "1/2", "1031"]
    assert ",1033," in CS.calc_filter("a,b\n1.5,\"1,200\"\n") and ",1033," in CS.calc_filter("a;b\n1.50;2\n")
    assert ",1033," in CS.calc_filter("a\tb\n1,200\t2\n") and ",1031," in CS.calc_filter("a\tb\n1,20\t2\n")
    assert ",2,,1033," in CS.calc_filter("sep=;\na;b\n1;2\n")


@pytest.fixture
def proj(tmp_path, monkeypatch):
    d = tmp_path / "proj"
    d.mkdir()
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(O._CALL, "project", str(d), raising=False)
    monkeypatch.setattr(O, "CONVERTED", {})
    return d


@pytest.mark.skipif(not office_runtime.find_soffice(), reason="needs LibreOffice")
@pytest.mark.parametrize("name,sep,amount,head", [("c.csv", ",", "1200.50", ""), ("s.csv", ";", "1.200,50", ""),
                                                  ("t.tsv", "\t", "1200.50", ""), ("x.csv", "|", "1200,5", "sep=|\n")])
def test_a_csv_becomes_a_workbook_with_every_digit(proj, name, sep, amount, head):
    (proj / name).write_text(head + CLIENTS.format(s=sep, a=amount), encoding="utf-8")
    text, failed = O.convert_document(name, "xlsx")
    assert not failed, text
    rows = [[c.value for c in r] for r in openpyxl.load_workbook(proj / (name[0] + ".xlsx")).active.iter_rows()]
    assert rows == [["Code", "Account", "Phone", "Card", "Amount", "Ref"],
                    ["00123", "6221234567890123456", "+20 100 123 4567", "4111 1111 1111 1111", 1200.5, "12E4"],
                    ["00077", "6221234567890123999", "+20 111 222 3334", "4111 1111 1111 1112", 80, "13E4"]]


def test_the_reader_and_the_preview_leave_the_sep_line_out(tmp_path):
    p = tmp_path / "x.csv"
    p.write_text("sep=;\nName;Amount\nAli;5\n", encoding="utf-8")
    assert "sep=" not in docread.extract(p) and "| Name | Amount |" in docread.extract(p)
    assert PV._csv_sheet(p)[0]["rows"] == [["Name", "Amount"], ["Ali", "5"]]


def test_a_model_that_writes_python_is_told_the_same():
    line = next(x for x in CAP.WORK_RULES.splitlines() if "CSV" in x)
    assert "leading zeros" in line and "15 digits" in line and "sep=" in line
