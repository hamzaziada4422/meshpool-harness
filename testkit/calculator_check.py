"""Our calculator (app/meshpool_harness/xl_eval.py, and Shake's Machine that calls it) held against LibreOffice, function by function.

    python testkit/calculator_check.py          the table: for each function the forms tried, those that agree, those we refuse, those that differ
    python testkit/calculator_check.py -v       with each form that we refuse
    python testkit/calculator_check.py N SEED   N forms put together at random from the same functions and cells, nobody chose them

A form we refuse costs a figure; a form that differs costs trust: it would be told to somebody as proved. So the last column has to be empty. Where
LibreOffice and Excel themselves disagree (REFUSED, true and false in a sum, an array in a plain cell) the only right answer is to refuse."""
import math
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [p for p in (str(ROOT / "app"),) if p not in sys.path]


def data(wb):
    """Sheet D: what formulas meet in real workbooks, the awkward things with it."""
    import datetime as dt
    d = wb.active
    d.title = "D"
    cols = {
        "A": ["Alpha", "alpha one", "BBB", "BBB+", "B*", "a?c", "abc", None, 5, "5", "~x", "A", "Total cost", "cost"],                          # labels
        "B": [10, -20.5, 30, None, "7", 12.25, 0, 3, "n/a", 8, 1e6, 0.333, 45, 2],                                                             # figures with gaps and texts
        "C": [0.1, 0.05, 0.2, 0.15, 0.1, 0.02, 0.08, 0.1, 0.05, 0.05, 0.02, 0.03, 0.03, 0.02],                                                 # weights
        "D": [dt.datetime(2026, 1, 31), dt.datetime(2026, 2, 28), dt.datetime(2026, 3, 31), dt.datetime(2026, 6, 30), dt.datetime(2027, 1, 1), None, dt.datetime(2028, 2, 29)],
        "E": [1, 3, 5, 7, 9, 11, 13], "F": [13, 11, 9, 7, 5, 3, 1], "G": ["apple", "banana", "cherry", "date", "egg", "fig", "grape"],
        "H": [-1000, 200, 300, 400, 500], "I": [dt.datetime(2026, 1, 1), dt.datetime(2026, 12, 31), dt.datetime(2028, 1, 1), dt.datetime(2029, 3, 1), dt.datetime(2030, 1, 1)],
        "J": [1, "=1/0", 3, 4], "K": [True, False, 2, 3], "L": ['=""', 1, None, 2, "x"], "M": ["ab*", ">5", "<>", "=", "BBB", "A?????", ">=2026-01-01"],
    }
    for c, vs in cols.items():
        for k, v in enumerate(vs, 1):
            if v is not None:
                d[f"{c}{k}"] = v
    for k, (a, b, c) in enumerate(((2026, 2027, 2028), (100, 110, 121), (-60, -65, -70), (1, 2, 3)), 1):                                      # a small table across: N1:P4
        d[f"N{k}"], d[f"O{k}"], d[f"P{k}"] = a, b, c
    s = wb.create_sheet("Short list")
    for k in range(1, 4):
        s[f"A{k}"], s[f"B{k}"] = ("BBB", "abc", "Alpha")[k - 1], k * 10


FORMS = {
    "operators": """=-2^2 | =2^3^2 | =2^-1 | =10%*50 | =-10% | =D!A10+1 | =D!A9+1 | =D!A1+1 | =D!B4+1 | =D!K1+1 | =1/0 | =0/5 | =D!B9*2 | ="1,000"+1 | ="8%"+1 | =" 5 "+1 | ="1_000"+1
        | ="inf"+1 | ="1e3"+1 | =(-8)^(1/3) | =0^0 | =0^-1 | =5-3-1 | =12/3/2 | =D!D1+1 | =D!L1+1 | =--"3" | =+5 | =2*(3+4)%""",
    "comparison": """="a"="A" | ="a"<"B" | =D!B4=0 | =D!B4="" | =D!L1="" | =D!A9=D!A10 | =5<"5" | =TRUE=1 | =TRUE>5 | ="x">TRUE | =0.1+0.2=0.3 | =1-0.9=0.1 | =(0.3-0.2)-0.1=0 | =D!D1>D!D2 | =D!D1=46053
        | =D!B4<>0 | =D!B4<1 | =""=0 | ="Ab"<>"aB" | =D!J2=1 | =1<=1 | ="10"<"9" | =100*1.1=110 | ="a b">"a_b" """,
    "&": """="a"&1 | =1/3&"" | =0.1+0.2&"" | =1000000&"" | =1E+15&"" | =1E+21&"" | =0.00001&"" | =TRUE&"" | =D!B4&"x" | =D!D1&"" | =-0.5&"%" | =2.50&"x" | =123456789012345678&"" | =D!L1&"a" """,
    "whole columns": """=SUM(D!B:B) | =SUM(D!E:F) | =COUNT(D!E:E) | =SUMIF(D!A:A,"BBB",D!C:C) | =SUMIF('Short list'!A:A,"BBB",D!C:C) | =SUMIF(D!A:A,"abc",'Short list'!B:B) | =SUMIFS(D!C:C,D!A:A,"BBB*")
        | =SUMIFS('Short list'!B:B,D!A:A,"BBB") | =COUNTIF(D!A:A,"<>BBB") | =COUNTIF(D!A:A,"") | =ROWS(D!A:A) | =COLUMNS(D!A:C) | =INDEX(D!E:E,3) | =INDEX(D!E:E,5000) | =MATCH(9,D!E:E,0)
        | =MATCH(9,D!E:E) | =VLOOKUP("BBB",D!A:C,3,FALSE) | =SUMPRODUCT(D!E:E,D!F:F) | =AVERAGE(D!E:E) | =MAX(D!E:E) | =XLOOKUP(5,D!E:E,D!F:F) | =COUNTA(D!A:A) | =SUMPRODUCT(D!E:E,'Short list'!B:B)""",
    "arrays": """=SUM(D!E1:E3*D!F1:F3) | =D!E1:E3*2 | =SUMPRODUCT(D!E1:E3*D!F1:F3) | =SUMPRODUCT(D!E1:E3*D!N2:P2) | =SUMPRODUCT((D!E1:E7>3)*D!F1:F7) | =SUMPRODUCT((D!A1:A7="BBB")*D!C1:C7) | =MAX(D!E1:E3-D!F1:F3)
        | =SUMPRODUCT(D!N2:P2*D!N4:P4) | =SUMPRODUCT(D!E1:E7*(D!E1:E7<=5)/D!F1:F7) | =SUMPRODUCT(D!N2:P3*D!N4:P4) | =INDEX(D!E1:E3*2,2) | =NPV(0.1,D!E1:E3*2) | =SUMPRODUCT(D!B1:B3*D!C1:C4)
        | =SUMPRODUCT(--(LEFT(D!A1:A7,1)="B"),D!C1:C7) | =SUMPRODUCT((MONTH(D!D1:D4)=3)*D!E1:E4) | =SUMPRODUCT((YEAR(D!D1:D4)=2026)*1)""",
    "SUM": """=SUM(D!B1:B14) | =SUM(D!B1,D!B5) | =SUM("7",1) | =SUM(D!B5) | =SUM(D!B1:B3,5,D!C1:C2) | =SUM(D!K1:K4) | =SUM(D!K1) | =SUM(TRUE,1) | =SUM(D!J1:J4) | =SUM(D!B4) | =SUM(D!D1:D2) | =SUM("a",1) | =SUM(D!L1:L5) | =SUM(D!E1:F3)""",
    "AVERAGE": """=AVERAGE(D!B1:B14) | =AVERAGE(D!B4) | =AVERAGE(D!K1:K4) | =AVERAGE(1,2,6) | =AVERAGE(D!J1:J4) | =AVERAGE(D!L1:L5) | =AVERAGE("3",5) | =AVERAGE(D!D1:D3)""",
    "MEDIAN": """=MEDIAN(D!B1:B14) | =MEDIAN(D!E1:E4) | =MEDIAN(D!A1:A3) | =MEDIAN(1,9,5) | =MEDIAN(D!K1:K4)""",
    "MIN": """=MIN(D!B1:B14) | =MIN(D!B4) | =MIN(0,D!B1) | =MIN(D!A1:A3) | =MIN(D!D1:D4) | =MIN(D!K1:K4) | =MIN("4",9) | =MIN(D!J1:J4)""",
    "MAX": """=MAX(D!B1:B14) | =MAX(D!B4,-5) | =MAX(0,D!B2) | =MAX(D!D1:D7) | =MAX(D!K1:K2) | =MAX(D!A10,1) | =MAX(D!A1:A3)""",
    "PRODUCT": """=PRODUCT(D!E1:E3) | =PRODUCT(D!B1:B5) | =PRODUCT(D!B4) | =PRODUCT(2,"3") | =PRODUCT(D!A1:A3) | =PRODUCT(D!K1:K4) | =PRODUCT(1+D!C1,1+D!C2)""",
    "SUMSQ": """=SUMSQ(D!E1:E3) | =SUMSQ(D!B1:B5) | =SUMSQ(3,4) | =SUMSQ(D!K1:K4)""",
    "GEOMEAN": """=GEOMEAN(D!E1:E3) | =GEOMEAN(D!B1:B3) | =GEOMEAN(4,9) | =GEOMEAN(0,4) | =GEOMEAN(D!A1:A3)""",
    "STDEV": """=STDEV(D!E1:E4) | =STDEV(D!B1:B14) | =STDEV(5) | =STDEV(D!K1:K4) | =STDEV(1,2,4)""",
    "STDEV.S": """=STDEV.S(D!E1:E4) | =STDEV.S(D!B1:B14) | =STDEV.S(D!B1)""",
    "COUNT": """=COUNT(D!B1:B14) | =COUNT(D!A1:A14) | =COUNT(D!D1:D7) | =COUNT(D!K1:K4) | =COUNT("5","a",1) | =COUNT(D!J1:J4) | =COUNT(TRUE,1) | =COUNT(D!B4)""",
    "COUNTA": """=COUNTA(D!B1:B14) | =COUNTA(D!L1:L5) | =COUNTA(D!J1:J4) | =COUNTA("",1) | =COUNTA(D!B4) | =COUNTA(D!K1:K4)""",
    "SUMIF": """=SUMIF(D!A1:A14,"BBB*",D!C1:C14) | =SUMIF(D!A1:A14,"A*",D!C1:C14) | =SUMIF(D!A1:A14,"*cost",D!C1:C14) | =SUMIF(D!A1:A14,"*o*",D!C1:C14) | =SUMIF(D!A1:A14,"a?c",D!C1:C14) | =SUMIF(D!A1:A14,"B~*",D!C1:C14)
        | =SUMIF(D!A1:A14,"a~?c",D!C1:C14) | =SUMIF(D!A1:A14,"~~x",D!C1:C14) | =SUMIF(D!A1:A14,"<>BBB*",D!C1:C14) | =SUMIF(D!A1:A14,"<>BBB",D!C1:C14) | =SUMIF(D!A1:A14,D!A3,D!C1:C14) | =SUMIF(D!A1:A14,D!M1,D!C1:C14)
        | =SUMIF(D!A1:A14,"BBB+",D!C1:C14) | =SUMIF(D!A1:A14,"cost",D!C1:C14) | =SUMIF(D!A1:A14,"*",D!C1:C14) | =SUMIF(D!A1:A14,"?",D!C1:C14) | =SUMIF(D!A1:A14,"",D!C1:C14) | =SUMIF(D!A1:A14,"<>",D!C1:C14)
        | =SUMIF(D!A1:A14,"=",D!C1:C14) | =SUMIF(D!A1:A14,5,D!C1:C14) | =SUMIF(D!A1:A14,"5",D!C1:C14) | =SUMIF(D!A1:A14,"=5",D!C1:C14) | =SUMIF(D!A1:A14,"<>5",D!C1:C14) | =SUMIF(D!A1:A14,D!B4,D!C1:C14)
        | =SUMIF(D!B1:B14,">5") | =SUMIF(D!B1:B14,">"&D!E3) | =SUMIF(D!B1:B14,"<=0") | =SUMIF(D!B1:B14,"<>0") | =SUMIF(D!B1:B14,0) | =SUMIF(D!B1:B14,"=0",D!C1:C14) | =SUMIF(D!B1:B14,">= 5") | =SUMIF(D!B1:B14,">1,000")
        | =SUMIF(D!D1:D7,">="&DATE(2026,3,31),D!E1:E7) | =SUMIF(D!D1:D7,D!D2,D!E1:E7) | =SUMIF(D!D1:D7,"<="&D!D3,D!E1:E7) | =SUMIF(D!A1:A14,"BBB",D!C1) | =SUMIF(D!A1:A14,"BBB",D!C1:C3) | =SUMIF(D!A1:A3,"BBB",D!N2:P2)
        | =SUMIF(D!N1:P1,2027,D!N2:P2) | =SUMIF(D!N1:P1,">2026",D!N2:P2) | =SUMIF(D!G1:G7,">c",D!E1:E7) | =SUMIF(D!K1:K4,TRUE,D!E1:E4) | =SUMIF(D!J1:J4,">1") | =SUMIF(D!E1:E4,">0",D!J1:J4) | =SUMIF(D!E1:E4,3,D!J1:J4)
        | =SUMIF(D!E1:E4,"<>3",D!J1:J4) | =SUMIF(D!A1:A14,"bbb",D!B1:B14) | =1-SUMIF(D!A1:A14,"A*",D!C1:C14)-SUMIF(D!A1:A14,"BBB*",D!C1:C14) | =SUMIF(D!A1:A14,">abc",D!C1:C14) | =SUMIF(D!C1:C14,"5%") | =SUMIF(D!C1:C14,0.05,D!C1:C14)
        | =SUMIF(D!L1:L5,"",D!E1:E5) | =SUMIF(D!L1:L5,"<>",D!E1:E5) | =SUMIF(D!A1:A14,"alpha*one",D!C1:C14) | =SUMIF(D!A1:A14," BBB",D!C1:C14) | =SUMIF(D!A1:A14,"=BBB*",D!C1:C14) | =SUMIF(D!A1:A14,"b*",D!B1:B14)""",
    "COUNTIF": """=COUNTIF(D!A1:A14,"BBB*") | =COUNTIF(D!A1:A14,"<>BBB") | =COUNTIF(D!A1:A14,"") | =COUNTIF(D!A1:A14,"<>") | =COUNTIF(D!A1:A14,"=") | =COUNTIF(D!A1:A14,"*") | =COUNTIF(D!A1:A14,5) | =COUNTIF(D!A1:A14,"5")
        | =COUNTIF(D!B1:B14,">0") | =COUNTIF(D!B1:B14,0) | =COUNTIF(D!B1:B14,"<>0") | =COUNTIF(D!J1:J4,"#DIV/0!") | =COUNTIF(D!J1:J4,"<>1") | =COUNTIF(D!K1:K4,TRUE) | =COUNTIF(D!K1:K4,1) | =COUNTIF(D!D1:D7,">"&D!D1) | =COUNTIF(D!L1:L5,"")
        | =COUNTIF(D!A1,"alpha") | =COUNTIF(D!A1:A14,"~*") | =COUNTIF(D!A1:A14,"*~**") | =COUNTIF(D!A1:A14,D!M5) | =COUNTIF(D!B1:B14,D!M2) | =COUNTIF(D!A1:A14,"<>*a*")""",
    "AVERAGEIF": """=AVERAGEIF(D!A1:A14,"BBB*",D!C1:C14) | =AVERAGEIF(D!B1:B14,">0") | =AVERAGEIF(D!A1:A14,"zz",D!C1:C14) | =AVERAGEIF(D!A1:A14,"a*",D!B1:B14) | =AVERAGEIF(D!A1:A3,"BBB",D!C1:C9) | =AVERAGEIF(D!E1:E7,"<>5",D!F1:F7)""",
    "SUMIFS": """=SUMIFS(D!C1:C14,D!A1:A14,"BBB*") | =SUMIFS(D!C1:C14,D!A1:A14,"b*",D!B1:B14,">5") | =SUMIFS(D!C1:C14,D!A1:A14,"<>BBB") | =SUMIFS(D!E1:E7,D!D1:D7,">="&D!D2,D!D1:D7,"<"&DATE(2027,1,1)) | =SUMIFS(D!C1:C14,D!A1:A14,"")
        | =SUMIFS(D!C1:C14,D!A1:A13,"BBB") | =SUMIFS(D!N2:P2,D!N1:P1,">=2027") | =SUMIFS(D!C1:C14,D!A1:A14,D!A3,D!B1:B14,D!M2) | =SUMIFS(D!B1:B14,D!B1:B14,"<>0") | =SUMIFS(D!E1:E3,D!N1:P1,2026) | =SUMIFS(D!C1:C14,D!A1:A14,"*~*") | =SUMIFS(D!J1:J4,D!E1:E4,">0")
        | =SUMIFS(D!C1:C14,D!A1:A14,D!B4) | =SUMIFS(D!N2:P3,D!N3:P4,">0")""",
    "COUNTIFS": """=COUNTIFS(D!A1:A14,"b*",D!B1:B14,"<>") | =COUNTIFS(D!A1:A14,"<>") | =COUNTIFS(D!A1:A14,"?") | =COUNTIFS(D!B1:B14,">0",D!C1:C14,">=0.05") | =COUNTIFS(D!E1:E7,">3",D!E1:E7,"<11") | =COUNTIFS(D!A1:A14,"=")""",
    "AVERAGEIFS": """=AVERAGEIFS(D!C1:C14,D!A1:A14,"BBB*") | =AVERAGEIFS(D!C1:C14,D!A1:A14,"zz") | =AVERAGEIFS(D!B1:B14,D!C1:C14,">0.05") | =AVERAGEIFS(D!E1:E7,D!F1:F7,"<9",D!G1:G7,"*e*")""",
    "MAXIFS": """=MAXIFS(D!C1:C14,D!A1:A14,"b*") | =MAXIFS(D!B1:B14,D!C1:C14,">0.1") | =MAXIFS(D!C1:C14,D!A1:A14,"zz") | =MAXIFS(D!E1:E7,D!D1:D7,"<"&D!D4) | =MAXIFS(D!E1:E7,D!D1:D6,">0")""",
    "MINIFS": """=MINIFS(D!C1:C14,D!A1:A14,"b*") | =MINIFS(D!B1:B14,D!C1:C14,">0.1") | =MINIFS(D!C1:C14,D!A1:A14,"zz") | =MINIFS(D!E1:E7,D!F1:F7,"<>1")""",
    "SUMPRODUCT": """=SUMPRODUCT(D!B1:B3,D!C1:C3) | =SUMPRODUCT(D!B1:B9,D!C1:C9) | =SUMPRODUCT(D!B1:B3,D!C1:C4) | =SUMPRODUCT(D!E1:E3,D!N2:P2) | =SUMPRODUCT(D!A1:A3="BBB") | =SUMPRODUCT(--(D!A1:A3="BBB")) | =SUMPRODUCT(D!J1:J4,D!E1:E4)
        | =SUMPRODUCT(D!K1:K4,D!E1:E4) | =SUMPRODUCT(D!E1:E3) | =SUMPRODUCT(D!E1:E3,D!E1:E3>2) | =SUMPRODUCT(2,3) | =SUMPRODUCT(D!E1:E3,2) | =SUMPRODUCT(D!N2:P2,D!N4:P4)/SUM(D!N4:P4) | =SUMPRODUCT(D!A1:A3*D!C1:C3)""",
    "ABS": """=ABS(-5) | =ABS(D!B4) | =ABS("-3") | =ABS(D!A1) | =ABS(D!B2)""",
    "ROUND": """=ROUND(2.5,0) | =ROUND(-2.5,0) | =ROUND(1.005,2) | =ROUND(2.675,2) | =ROUND(1234.567,-2) | =ROUND(-1250,-2) | =ROUND(0.285,2) | =ROUND(1.45,1) | =ROUND(5.015,2) | =ROUND(D!B4,1) | =ROUND(1E+15+0.5,0) | =ROUND(2.5,0.9) | =ROUND(1.0049999999,2) | =ROUND(150,-2.7)""",
    "ROUNDUP": """=ROUNDUP(2.1,0) | =ROUNDUP(-2.1,0) | =ROUNDUP(3.14159,3) | =ROUNDUP(31415,-2) | =ROUNDUP(1.1*3,1) | =ROUNDUP(0.3*3,1) | =ROUNDUP(2,0)""",
    "ROUNDDOWN": """=ROUNDDOWN(2.9,0) | =ROUNDDOWN(-2.9,0) | =ROUNDDOWN(4.35*100,0) | =ROUNDDOWN(1.15*100,0) | =ROUNDDOWN(31499,-2) | =ROUNDDOWN(3.999,2)""",
    "TRUNC": """=TRUNC(2.9) | =TRUNC(-2.9) | =TRUNC(3.14159,2) | =TRUNC(1999,-3) | =TRUNC(4.35*100)""",
    "INT": """=INT(2.9) | =INT(-2.1) | =INT(D!B4) | =INT(4.35*100) | =INT("3.7") | =INT(0.7*10)""",
    "SQRT": """=SQRT(16) | =SQRT(-1) | =SQRT(D!B4) | =SQRT(D!C1)""",
    "POWER": """=POWER(2,3) | =POWER(-8,1/3) | =POWER(0,0) | =POWER(1.1,D!E1/12) | =POWER(0,-1) | =POWER(10,400)""",
    "MOD": """=MOD(7,3) | =MOD(-7,3) | =MOD(7,-3) | =MOD(7,0) | =MOD(5.5,2) | =MOD(1,0.1) | =MOD(0.3,0.1) | =MOD(D!B4,2)""",
    "SIGN": """=SIGN(-4) | =SIGN(0) | =SIGN(D!B4) | =SIGN("2")""",
    "EXP": """=EXP(1) | =EXP(-0.05*2) | =EXP(1000) | =EXP(D!B4)""",
    "LN": """=LN(10) | =LN(0) | =LN(-1) | =LN(D!B1/D!B3)""",
    "LOG10": """=LOG10(1000) | =LOG10(0) | =LOG10(2)""",
    "LOG": """=LOG(100) | =LOG(8,2) | =LOG(8,1) | =LOG(8,-2) | =LOG(0) | =LOG(8,0)""",
    "PI": """=PI() | =PI()*2 | =ROUND(PI(),4)""",
    "AND": """=AND(TRUE,TRUE) | =AND(1,0) | =AND(D!E1:E3>0) | =AND(D!B1:B5) | =AND("TRUE") | =AND("a",TRUE) | =AND(D!B4) | =AND(D!E1:E3) | =AND(D!A1:A3) | =AND(D!B1>0,D!B3>0) | =AND(D!A1)""",
    "OR": """=OR(FALSE,TRUE) | =OR(0,0) | =OR(D!B1:B5) | =OR("x") | =OR(D!B4,FALSE) | =OR(D!B1<0,D!B2<0) | =OR(D!A1:A3)""",
    "XOR": """=XOR(TRUE,FALSE) | =XOR(TRUE,TRUE) | =XOR(1,1,1) | =XOR(D!E1:E3) | =XOR(D!A1:A3)""",
    "NOT": """=NOT(TRUE) | =NOT(0) | =NOT(D!B4) | =NOT("a") | =NOT(5)""",
    "TRUE": """=TRUE() | =IF(TRUE(),1,2) | =TRUE""", "FALSE": """=FALSE() | =IF(FALSE(),1,2) | =FALSE""",
    "IF": """=IF(1,2,3) | =IF(0,2) | =IF(1,,3) | =IF(D!B4,1,2) | =IF("a",1,2) | =IF("TRUE",1,2) | =IF(D!A1="alpha",D!B4,5) | =IF(D!J2>0,1,2) | =IF(TRUE,D!J2,2) | =IF(FALSE,D!J2,2) | =IF(D!E1:E3>1,1,2) | =IF(D!B1>5,IF(D!B2>5,1,2),3)""",
    "IFS": """=IFS(FALSE,1,TRUE,2) | =IFS(FALSE,1) | =IFS(D!B1>5,"a",TRUE,"b") | =IFS(1,D!B4) | =IFS(TRUE,1,D!J2,2) | =IFS(D!J2,1,TRUE,2)""",
    "SWITCH": """=SWITCH(2,1,"a",2,"b","z") | =SWITCH(9,1,"a","z") | =SWITCH(9,1,"a") | =SWITCH("B","b",1,2) | =SWITCH(1,1,5,2,D!J2) | =SWITCH(D!B4,0,1,2)""",
    "CHOOSE": """=CHOOSE(2,"a","b") | =CHOOSE(3,1,2) | =CHOOSE(1.9,1,2) | =CHOOSE(0,1) | =CHOOSE(1,D!B1,D!J2) | =SUM(CHOOSE(2,D!E1:E3,D!F1:F3)) | =CHOOSE("2",1,2) | =CHOOSE(1,D!B4,2)""",
    "IFERROR": """=IFERROR(1/0,5) | =IFERROR(D!J2,"-") | =IFERROR(3,1/0) | =IFERROR(D!B4,1) | =IFERROR(VLOOKUP("q",D!A1:B9,2,FALSE),0)""",
    "IFNA": """=IFNA(NA(),1) | =IFNA(1/0,1) | =IFNA(MATCH("q",D!A1:A9,0),0) | =IFNA(7,1)""",
    "ISERROR": """=ISERROR(1/0) | =ISERROR(D!A1) | =ISERROR(NA()) | =SUMPRODUCT(--ISERROR(D!J1:J4)) | =ISERROR(D!B4)""",
    "ISERR": """=ISERR(1/0) | =ISERR(NA()) | =ISERR(5) | =SUMPRODUCT(--ISERR(D!J1:J4))""", "ISNA": """=ISNA(NA()) | =ISNA(1/0) | =ISNA(MATCH("q",D!A1:A9,0)) | =SUMPRODUCT(--ISNA(D!J1:J4))""",
    "NA": """=NA() | =NA()+1 | =IF(FALSE,NA(),4)""",
    "ISNUMBER": """=ISNUMBER(5) | =ISNUMBER("5") | =ISNUMBER(D!B4) | =ISNUMBER(D!D1) | =ISNUMBER(TRUE) | =ISNUMBER(D!K1) | =ISNUMBER(D!A10) | =SUMPRODUCT(--ISNUMBER(D!B1:B14)) | =ISNUMBER(D!J2)""",
    "ISTEXT": """=ISTEXT("a") | =ISTEXT(D!A9) | =ISTEXT(D!A10) | =ISTEXT(D!B4) | =ISTEXT(D!L1) | =SUMPRODUCT(--ISTEXT(D!B1:B14))""",
    "ISBLANK": """=ISBLANK(D!B4) | =ISBLANK(D!L1) | =ISBLANK("") | =ISBLANK(0) | =SUMPRODUCT(--ISBLANK(D!B1:B14))""",
    "N": """=N(5) | =N("5") | =N(TRUE) | =N(D!B4) | =N(D!D1)""",
    "LEN": """=LEN("abc") | =LEN(D!B4) | =LEN(12.5) | =LEN(1/3) | =LEN(TRUE)""",
    "UPPER": """=UPPER("aé") | =UPPER(5) | =UPPER(D!B4)""", "LOWER": """=LOWER("AÉ") | =LOWER("X1") | =LOWER(D!A1)""",
    "TRIM": """=TRIM("  a  b ") | =TRIM(5) | =TRIM(D!A1)""",
    "LEFT": """=LEFT("abc") | =LEFT("abc",2) | =LEFT(2026,2) | =LEFT("abc",0) | =LEFT("abc",9) | =LEFT("abc",-1) | =LEFT(D!B4,1)""",
    "RIGHT": """=RIGHT("abc") | =RIGHT("abc",2) | =RIGHT(2026,2) | =RIGHT("abc",0) | =RIGHT("abc",9) | =RIGHT("abc",-1)""",
    "MID": """=MID("abcdef",2,3) | =MID("abc",9,1) | =MID("abc",0,1) | =MID("abc",1,-1) | =MID(2026,3,2)""",
    "CONCATENATE": """=CONCATENATE("a",1,D!B4) | =CONCATENATE(D!A1," ",D!B1) | =CONCATENATE(1/3)""", "CONCAT": """=CONCAT("a",2) | =CONCAT(D!A1:A3) | =CONCAT(D!B1:B5)""",
    "TEXT": """=TEXT(1234.5,"0") | =TEXT(1234.5,"#,##0") | =TEXT(1234.567,"#,##0.00") | =TEXT(0.256,"0.0%") | =TEXT(2.5,"0") | =TEXT(0.125,"0.00") | =TEXT(-5,"0.0") | =TEXT(-1234.5,"#,##0;(#,##0)") | =TEXT(D!D1,"yyyy") | =TEXT(D!D1,"mmm yy")
        | =TEXT(2.4,"0.0x") | =TEXT(2.4,"0.0""x"\"") | =TEXT("abc","0") | =TEXT("12","0.0") | =TEXT(5,"000") | =TEXT(1.005,"0.00") | =TEXT(1234567,"0,,") | =TEXT(5,"General") | =TEXT(0.5,"#%") | =TEXT(3,"$0.00") | =TEXT(12.5,"0.#") | =TEXT(D!B4,"0") | =TEXT(1000,"@")""",
    "VALUE": """=VALUE("12") | =VALUE("1,234.5") | =VALUE("12%") | =VALUE("a") | =VALUE("") | =VALUE(5) | =VALUE("2026-01-31") | =VALUE("$5") | =VALUE("1 000") | =VALUE("(5)")""",
    "ROW": """=ROW(D!A5) | =ROW(D!B2:B9) | =ROW()-ROW(D!A1)""", "COLUMN": """=COLUMN(D!C5) | =COLUMN() | =COLUMN(D!E1)-COLUMN(D!B1)""",
    "ROWS": """=ROWS(D!A1:A9) | =ROWS(D!N1:P4) | =ROWS(D!A1)""", "COLUMNS": """=COLUMNS(D!N1:P4) | =COLUMNS(D!A1:A9) | =COLUMNS(D!A1)""",
    "INDEX": """=INDEX(D!E1:E7,3) | =INDEX(D!N1:P1,2) | =INDEX(D!N1:P4,2,3) | =INDEX(D!N1:P4,2) | =INDEX(D!E1:E7,0) | =SUM(INDEX(D!N1:P4,0,2)) | =SUM(INDEX(D!N1:P4,2,0)) | =INDEX(D!E1:E7,9) | =INDEX(D!B1:B9,4) | =INDEX(D!E1:E7,2.9)
        | =INDEX(D!N2:P2,MATCH(2027,D!N1:P1,0)) | =INDEX(D!N1:P1,1,2) | =INDEX(D!J1:J4,2) | =INDEX(D!E1:E7,-1) | =INDEX(D!N1:P4,3,MATCH(2028,D!N1:P1)) | =SUM(D!E1:INDEX(D!E1:E7,3))""",
    "MATCH": """=MATCH("BBB",D!A1:A14,0) | =MATCH("b*",D!A1:A14,0) | =MATCH("a~?c",D!A1:A14,0) | =MATCH("a?c",D!A1:A14,0) | =MATCH(5,D!A1:A14,0) | =MATCH("5",D!A1:A14,0) | =MATCH(6,D!E1:E7,1) | =MATCH(6,D!E1:E7) | =MATCH(6,D!F1:F7,-1) | =MATCH(0,D!E1:E7,1)
        | =MATCH("cat",D!G1:G7,1) | =MATCH("zz",D!A1:A14,0) | =MATCH(D!D3,D!D1:D7,0) | =MATCH(DATE(2026,5,1),D!D1:D5,1) | =MATCH(2027,D!N1:P1,0) | =MATCH(0,D!B1:B14,0) | =MATCH(TRUE,D!K1:K4,0) | =MATCH(1,D!K1:K4,0) | =MATCH(6,D!F1:F7,1)
        | =MATCH(D!B4,D!B1:B14,0) | =MATCH("",D!L1:L5,0) | =MATCH(2,D!N1:P4,0) | =MATCH(20,D!F1:F7,-1) | =MATCH("cherry",D!G1:G7,-1) | =MATCH(3,D!J1:J4,0) | =MATCH(3,D!J1:J4,1) | =MATCH(10,D!B1:B14,1)""",
    "VLOOKUP": """=VLOOKUP("BBB",D!A1:C14,3,FALSE) | =VLOOKUP("bbb",D!A1:C14,2,0) | =VLOOKUP("b*",D!A1:C14,3,FALSE) | =VLOOKUP(6,D!E1:G7,3) | =VLOOKUP(6,D!E1:G7,3,TRUE) | =VLOOKUP(0,D!E1:G7,2) | =VLOOKUP(5,D!E1:G7,4,FALSE) | =VLOOKUP(5,D!E1:G7,0,FALSE)
        | =VLOOKUP("5",D!A1:C14,3,FALSE) | =VLOOKUP("BBB+",D!A1:B14,2,FALSE) | =VLOOKUP("zz",D!A1:C14,2,FALSE) | =VLOOKUP("cat",D!G1:H5,2) | =VLOOKUP(5,D!F1:G7,2) | =VLOOKUP("~x",D!A1:C14,3,FALSE)""",
    "HLOOKUP": """=HLOOKUP(2027,D!N1:P4,2,FALSE) | =HLOOKUP(2027.5,D!N1:P4,3) | =HLOOKUP(2030,D!N1:P4,2,FALSE) | =HLOOKUP(2026,D!N1:P4,9,FALSE) | =HLOOKUP(2000,D!N1:P4,2,TRUE)""",
    "XLOOKUP": """=XLOOKUP(5,D!E1:E7,D!F1:F7) | =XLOOKUP(6,D!E1:E7,D!F1:F7) | =XLOOKUP(6,D!E1:E7,D!F1:F7,"none") | =XLOOKUP(6,D!E1:E7,D!F1:F7,0,-1) | =XLOOKUP(6,D!E1:E7,D!F1:F7,0,1) | =XLOOKUP("b*",D!A1:A14,D!C1:C14,0,2) | =XLOOKUP("b*",D!A1:A14,D!C1:C14,0)
        | =XLOOKUP(3,D!E1:E7,D!F1:F7,0,0,-1) | =XLOOKUP(5,D!E1:E7,D!F1:F3) | =XLOOKUP(2027,D!N1:P1,D!N2:P2) | =SUM(XLOOKUP(2027,D!N1:P1,D!N2:P4)) | =XLOOKUP("bbb",D!A1:A14,D!C1:C14)""",
    "LARGE": """=LARGE(D!B1:B14,2) | =LARGE(D!E1:E7,1) | =LARGE(D!E1:E7,0) | =LARGE(D!E1:E7,99) | =LARGE(D!E1:E7,1.5)""", "SMALL": """=SMALL(D!B1:B14,2) | =SMALL(D!E1:E7,0) | =SMALL(D!E1:E7,8) | =SMALL(D!K1:K4,1)""",
    "PERCENTILE": """=PERCENTILE(D!E1:E7,0.9) | =PERCENTILE(D!B1:B14,0.25) | =PERCENTILE(D!E1:E7,1.5) | =PERCENTILE(D!E1:E7,0)""", "PERCENTILE.INC": """=PERCENTILE.INC(D!E1:E7,0.33) | =PERCENTILE.INC(D!E1:E7,1) | =PERCENTILE.INC(D!A1:A3,0.5)""",
    "QUARTILE": """=QUARTILE(D!E1:E7,1) | =QUARTILE(D!E1:E7,4) | =QUARTILE(D!E1:E7,5) | =QUARTILE(D!E1:E7,1.8)""", "QUARTILE.INC": """=QUARTILE.INC(D!E1:E7,3) | =QUARTILE.INC(D!B1:B14,2) | =QUARTILE.INC(D!E1:E7,-1)""",
    "NORMSDIST": """=NORMSDIST(1.96) | =NORMSDIST(0) | =NORMSDIST(-3)""", "NORM.S.DIST": """=NORM.S.DIST(1.2,TRUE) | =NORM.S.DIST(1.2,FALSE) | =NORM.S.DIST(0,1)""",
    "NPV": """=NPV(0.1,D!H2:H5) | =NPV(0.1,D!H2:H5)+D!H1 | =NPV(0.1,D!B1:B5) | =NPV(0.1,100,D!E1:E2,50) | =NPV(0,D!H1:H5) | =NPV(-1,D!H1:H5) | =NPV(0.1,D!N2:P2) | =NPV(0.1,D!N2:P3) | =NPV(0.1,D!B4,100) | =NPV(0.1,D!J1:J4) | =NPV(0.1,D!K1:K4)""",
    "IRR": """=IRR(D!H1:H5) | =IRR(D!H1:H5,0.2) | =IRR(D!H2:H5) | =IRR(D!N2:P2) | =IRR(D!B1:B5) | =IRR(D!H1:H2) | =IRR(D!N2:P3)""",
    "XNPV": """=XNPV(0.1,D!H1:H5,D!I1:I5) | =XNPV(0.1,D!H1:H4,D!I1:I5) | =XNPV(0,D!H1:H5,D!I1:I5) | =XNPV(-0.5,D!H1:H5,D!I1:I5) | =XNPV(0.08,D!H2:H5,D!I2:I5)""",
    "XIRR": """=XIRR(D!H1:H5,D!I1:I5) | =XIRR(D!H1:H5,D!I1:I5,0.2) | =XIRR(D!H2:H5,D!I2:I5) | =XIRR(D!H1:H4,D!I1:I5) | =XIRR(D!H1:H2,D!I1:I2)""",
    "PMT": """=PMT(0.05,10,1000) | =PMT(0.05/12,120,1000,0,1) | =PMT(0,10,1000) | =PMT(0.05,10,1000,-200) | =PMT(0.05,0,1000) | =PMT(0.05,10,-1000,,1)""",
    "FV": """=FV(0.05,10,-100) | =FV(0.05,10,-100,-1000) | =FV(0.05,10,-100,0,1) | =FV(0,10,-100,-50)""", "PV": """=PV(0.05,10,-100) | =PV(0.05,10,0,-1000) | =PV(0.05,10,-100,0,1) | =PV(0,10,-100)""",
    "IPMT": """=IPMT(0.05,1,10,1000) | =IPMT(0.05,3,10,1000) | =IPMT(0.05,10,10,1000,100) | =IPMT(0.05,3,10,1000,0,1) | =IPMT(0.05,11,10,1000) | =IPMT(0.05,1,10,1000,0,1)""",
    "PPMT": """=PPMT(0.05,1,10,1000) | =PPMT(0.05,3,10,1000) | =PPMT(0.05,3,10,1000,0,1) | =PPMT(0.05,0,10,1000) | =PPMT(0.05,10,10,1000,-100)""",
    "RANK": """=RANK(D!B1,D!B1:B14) | =RANK(D!B1,D!B1:B14,1) | =RANK(D!B1,D!B1:B14,0) | =RANK(4,D!E1:E7) | =RANK(D!B4,D!B1:B14) | =RANK(D!B5,D!B1:B14) | =RANK(D!C1,D!C1:C14) | =RANK(3,D!J1:J4) | =RANK(1,D!K1:K4)
        | =RANK(9,D!E1:F7) | =_xlfn.RANK.EQ(D!B3,D!B1:B14) | =RANK(D!A1,D!B1:B14) | =RANK(D!B12*1,D!B1:B14)""",
    "SLN": """=SLN(1000,100,9) | =SLN(1000,0,0) | =SLN(D!B1,0,5)""",
    "DATE": """=DATE(2026,2,30) | =DATE(2026,13,1) | =DATE(2026,0,1) | =DATE(2026,1,0) | =DATE(26,1,1) | =DATE(2026.9,1.9,1.9) | =DATE(2026,-3,5) | =DATE(1899,1,1) | =DATE(2024,2,29)""",
    "YEAR": """=YEAR(D!D1) | =YEAR(2026) | =YEAR(D!B4) | =YEAR("2026-05-01") | =YEAR(-1)""", "MONTH": """=MONTH(D!D3) | =MONTH(0.5) | =MONTH(D!D7+1)""", "DAY": """=DAY(D!D7) | =DAY(D!D1+1) | =DAY(46053.9)""",
    "EDATE": """=EDATE(D!D1,1) | =EDATE(D!D7,12) | =EDATE(D!D1,-2) | =EDATE(D!D1,1.9) | =EDATE(D!D1,0) | =EDATE(D!D1+0.5,1) | =EDATE(D!D1,-1.5)""", "EOMONTH": """=EOMONTH(D!D1,0) | =EOMONTH(D!D1,1) | =EOMONTH(D!D7,-12) | =EOMONTH(D!D1,11)""",
    "DAYS": """=DAYS(D!D2,D!D1) | =DAYS(D!D1,D!D2) | =DAYS(D!D1+0.7,D!D1)""",
    "DAYS360": """=DAYS360(D!D1,D!D2) | =DAYS360(D!D2,D!D3) | =DAYS360(D!D7,D!D7+366) | =DAYS360(DATE(2026,1,30),DATE(2026,3,31)) | =DAYS360(DATE(2026,1,15),DATE(2026,3,31)) | =DAYS360(D!D1,D!D3) | =DAYS360(D!D3,D!D1)""",
}
# what LibreOffice answers in its own way and Excel in another: we have to refuse these, whatever LibreOffice says
REFUSED = {"=RANK(1,D!K1:K4)", "=TRUE=1", "=TRUE>5", "=SUM(D!K1:K4)", "=SUM(D!K1)", "=AVERAGE(D!K1:K4)", "=MEDIAN(D!K1:K4)", "=MIN(D!K1:K4)", "=MAX(D!K1:K2)", "=PRODUCT(D!K1:K4)", "=SUMSQ(D!K1:K4)", "=STDEV(D!K1:K4)", "=COUNT(D!K1:K4)",
           "=SMALL(D!K1:K4,1)", "=NPV(0.1,D!K1:K4)", "=SUMPRODUCT(D!A1:A3=\"BBB\")", "=SUMPRODUCT(D!E1:E3,D!E1:E3>2)", "=SUMPRODUCT(D!K1:K4,D!E1:E4)", "=SUM(D!E1:E3*D!F1:F3)", "=D!E1:E3*2", "=MAX(D!E1:E3-D!F1:F3)",
           "=NPV(0.1,D!E1:E3*2)", "=IF(D!E1:E3>1,1,2)", "=COUNTIF(D!K1:K4,1)", "=SUMIF(D!K1:K4,TRUE,D!E1:E4)", "=COUNTIF(D!K1:K4,TRUE)", "=MATCH(1,D!K1:K4,0)", "=AND(D!E1:E3>0)"}


# LibreOffice knows XLOOKUP since 24.8 only: held against the same look-up in older words
SAME = {
    "=XLOOKUP(5,D!E:E,D!F:F)": "=INDEX(D!F1:F7,MATCH(5,D!E1:E7,0))", "=XLOOKUP(5,D!E1:E7,D!F1:F7)": "=INDEX(D!F1:F7,MATCH(5,D!E1:E7,0))", "=XLOOKUP(6,D!E1:E7,D!F1:F7)": "=INDEX(D!F1:F7,MATCH(6,D!E1:E7,0))",
    '=XLOOKUP(6,D!E1:E7,D!F1:F7,"none")': '=IFERROR(INDEX(D!F1:F7,MATCH(6,D!E1:E7,0)),"none")', '=XLOOKUP("b*",D!A1:A14,D!C1:C14,0)': '=INDEX(D!C1:C14,MATCH("b~*",D!A1:A14,0))',
    "=XLOOKUP(2027,D!N1:P1,D!N2:P2)": "=INDEX(D!N2:P2,MATCH(2027,D!N1:P1,0))", '=XLOOKUP("bbb",D!A1:A14,D!C1:C14)': '=INDEX(D!C1:C14,MATCH("bbb",D!A1:A14,0))',
}


def at_random(n: int, seed: int) -> list:
    """[(function, form)]: every function with ranges, criteria and figures drawn from the sheet, and one form inside another."""
    from random import Random
    draw = Random(seed)
    one = draw.choice

    def line(size=0, cols="ABCDEFGHIJKLM"):
        c, size, top = one(cols), size or draw.randint(1, 14), draw.randint(1, 3)
        return f"D!{c}{top}:{c}{top + size - 1}" if size > 1 else f"D!{c}{top}"
    cell = lambda cols="ABCDEFGHIJKLMNOP": f"D!{one(cols)}{draw.randint(1, 9)}"
    num = lambda: one([str(draw.randint(-3, 40)), f"{draw.uniform(-5, 50):.3f}", "0", "0.1", cell("BCE"), cell("BCEFH"), f"{cell('CE')}*{draw.randint(2, 9)}", f"{cell('EF')}/{draw.randint(2, 7)}"])
    word = lambda: one(['"BBB"', '"b*"', '"*a*"', '"?????"', '"a?c"', '"*~**"', '"<>B*"', '"<>abc"', '">c"', '"<=b"', '""', '"<>"', '"="', '">0"', '">=5"', '"<>7"', '"<10%"', '">"&' + cell("E"), '"<"&' + cell("D"),
                        '"*"&' + cell("A"), cell("A"), cell("M"), cell("E"), "5", '"5"', '"=5"', '"=date"', '"cherry"', '"*"&"cost"', '"alpha?one"'])

    def form(depth=0):
        k, c = draw.randint(1, 14), one("BCEFH")
        same, other = line(k), line(k)
        name = one(sorted(FORMS.keys() - {"XLOOKUP", "operators", "comparison", "&", "whole columns", "arrays", "TRUE", "FALSE", "PI", "NA"}))
        v = lambda: form(depth + 1)[1] if depth < 1 and draw.random() < 0.25 else num()
        flat = {"SUMIF": f"{same},{word()},{line(k, c)}", "AVERAGEIF": f"{same},{word()},{line(k, c)}", "COUNTIF": f"{same},{word()}", "COUNTIFS": f"{same},{word()},{other},{word()}", "SUMPRODUCT": one([f"{same},{other}", f"({same}={word()})*{line(k, c)}", f"--({line(k, c)}>{v()}),{other}"]),
                "MATCH": f"{one([word(), v()])},{same},{one(['0', '0', '1', '-1'])}", "XLOOKUP": f"{v()},{same},{other}", "VLOOKUP": f"{one([word(), v()])},D!{one(['A1:C14', 'E1:G7', 'G1:I5'])},{draw.randint(1, 3)},{one(['FALSE', 'TRUE', '0'])}",
                "HLOOKUP": f"{one(['2027', '2026.5', v()])},D!N1:P4,{draw.randint(1, 4)},{one(['FALSE', 'TRUE'])}", "INDEX": one([f"{same},{draw.randint(1, 15)}", f"D!N1:P4,{draw.randint(0, 4)},{draw.randint(0, 3)}"]), "IF": f"{cell()}{one(['>', '=', '<>', '<='])}{one([word(), v()])},{v()},{v()}",
                "IFS": f"{v()}>{v()},{v()},TRUE,{v()}", "RANK": f"{one([same.partition(':')[0], v()])},{same}" + one(["", ",0", ",1"]), "SWITCH": f"{cell('AE')},{cell('AE')},{v()},{num()}", "CHOOSE": f"{draw.randint(1, 3)},{v()},{v()},{cell()}", "XIRR": f"D!H1:H{k % 3 + 3},D!I1:I{k % 3 + 3}", "XNPV": f"{abs(draw.random()) / 4:.3f},D!H1:H{k % 3 + 3},D!I1:I{k % 3 + 3}",
                "DATE": f"{draw.randint(1990, 2060)},{draw.randint(-14, 30)},{draw.randint(-40, 70)}", "TEXT": f'{v()},"{one(["0", "0.0", "#,##0", "0.0%", "0.00x", "000", "$#,##0.0", "#,##0;(#,##0)"])}"', "LOG": f"{v()},{draw.randint(2, 9)}", "ROW": cell(), "COLUMN": cell(), "N": cell()}
        if name in ("SUMIFS", "AVERAGEIFS", "MAXIFS", "MINIFS"):
            args = f"{line(k, c)},{same},{word()}" + one(["", f",{other},{word()}"])
        elif name in flat:
            args = flat[name]
        elif name in ("IFERROR", "IFNA"):
            args = f"{form(depth + 1)[1] if depth < 1 else cell()},{num()}"
        elif name in ("PMT", "FV", "PV", "IPMT", "PPMT"):
            n_, per = draw.randint(1, 40), draw.randint(1, 40)
            args = f"{draw.uniform(-0.02, 0.2):.4f},{f'{per},' if name in ('IPMT', 'PPMT') else ''}{n_},{draw.randint(-900, 900)}" + one(["", f",{draw.randint(-300, 300)}", f",{draw.randint(-300, 300)},1"])
        elif name in ("LARGE", "SMALL"):
            args = f"{same},{draw.randint(1, 6)}"
        elif name.startswith(("PERC", "QUART")):
            args = f"{same},{draw.randint(0, 4) if name[0] == 'Q' else round(draw.random(), 2)}"
        elif name in ("NPV", "IRR"):
            args = f"{draw.random() / 4:.3f},{same}" if name == "NPV" else f"D!H1:H{k % 4 + 2}"
        elif name in ("SUM", "AVERAGE", "MEDIAN", "MIN", "MAX", "PRODUCT", "SUMSQ", "GEOMEAN", "STDEV", "STDEV.S", "COUNT", "COUNTA", "AND", "OR", "XOR", "CONCAT"):
            args = one([same, f"{same},{v()}", f"{cell()},{other}"])
        elif name in ("EDATE", "EOMONTH", "DAYS", "DAYS360"):
            args = f"{cell('DI')},{draw.randint(-30, 30) if name[0] == 'E' else cell('DI')}"
        elif name in ("YEAR", "MONTH", "DAY"):
            args = cell("DI")
        elif name == "NORM.S.DIST":
            args = f"{v()},{one(['TRUE', 'FALSE'])}"
        elif name in ("ROWS", "COLUMNS"):
            args = one([same, "D!N1:P4"])
        elif name in ("LEFT", "RIGHT", "UPPER", "LOWER", "TRIM", "LEN", "VALUE", "CONCATENATE", "ISTEXT", "ISNUMBER", "ISBLANK", "ISERROR", "ISERR", "ISNA"):
            args = one([cell("ABG"), v()]) + (f",{draw.randint(0, 5)}" if name in ("LEFT", "RIGHT") else "")
        elif name == "MID":
            args = f"{cell('AG')},{draw.randint(1, 5)},{draw.randint(0, 5)}"
        elif name in ("ROUND", "ROUNDUP", "ROUNDDOWN", "TRUNC", "POWER", "MOD", "SLN"):
            args = f"{v()},{draw.randint(-2, 4)}" + (",7" if name == "SLN" else "")
        else:
            args = v()
        return name, f"{name}({args})"
    return [(name, "=" + f) for name, f in (form() for _ in range(n))]


def compare(folder, forms=None) -> list:
    """[(function, form, LibreOffice's figure, Machine's, Calc's)]; a calculator that refuses gives REFUSES."""
    from engines.sheets import graph as G
    from engines.sheets import qa
    from engines.sheets.shake import Machine, _Unknown
    from meshpool_harness.xl_eval import Calc, Unsupported, XlError
    from openpyxl import Workbook, load_workbook
    wb = Workbook()
    data(wb)
    t = wb.create_sheet("T")
    forms = forms or [(name, f.strip()) for name, text in FORMS.items() for f in text.split("|") if f.strip()]
    new = ("XLOOKUP", "MAXIFS", "MINIFS", "IFS", "SWITCH", "CONCAT", "XOR", "IFNA", "STDEV.S", "PERCENTILE.INC", "QUARTILE.INC", "NORM.S.DIST", "DAYS")
    for k, (_, f) in enumerate(forms, 1):
        for n in new:                                                      # as Excel writes them into the file
            f = re.sub(rf"(?<![\w.]){re.escape(n)}\(", f"_xlfn.{n}(", f)
        t[f"A{k}"], t[f"B{k}"] = f, SAME.get(forms[k - 1][1])
        t[f"A{k}"].number_format = "0.00"                                  # else a sum of days comes back as a date out of range
    path = Path(folder) / "forms.xlsx"
    wb.save(path)
    vals, why = qa.values_or_why(str(path))
    if vals is None:
        raise RuntimeError(why)
    wf = load_workbook(path)
    book = G.Book(wf, vals)
    m, calc, out = Machine(book, 60), Calc(wf, vals, fresh=True), []
    for k, (name, f) in enumerate(forms, 1):
        x = book.cells["T", k, 1]
        try:
            if x.tree is None:
                raise Unsupported("syntax")
            ours = m.run(x)
        except (Unsupported, _Unknown):
            ours = REFUSES
        except Exception as e:  # noqa: BLE001 - told in the table
            ours = f"breaks: {e!r}"
        try:
            its = calc.cell("T", f"A{k}")
        except Unsupported:
            its = REFUSES
        except XlError as e:
            its = e
        except Exception as e:  # noqa: BLE001
            its = f"breaks: {e!r}"
        v = vals["T"][f"{'B' if f in SAME else 'A'}{k}"].value
        out.append((name, f, "" if v is None else v, ours, its))
    return out


REFUSES = "refuses"


def differs(form: str, theirs, ours) -> bool:
    from engines.sheets.shake import _agree, _plain
    if ours is REFUSES:
        return False
    if form in REFUSED or isinstance(ours, str) and ours.startswith("breaks"):
        return True
    ours, theirs = _plain(ours), _plain(theirs)
    if isinstance(ours, str) != isinstance(theirs, str) and not (ours in ("", None) and theirs in ("", None)):
        return True
    if isinstance(ours, float) and isinstance(theirs, float):
        return not math.isclose(ours, theirs, rel_tol=1e-7, abs_tol=1e-12)
    return ours != theirs if isinstance(ours, str) and isinstance(theirs, str) else not _agree(theirs, "" if ours is None else ours)


def main() -> int:
    from tempfile import TemporaryDirectory
    with TemporaryDirectory() as folder:
        n = [int(a) for a in sys.argv[1:] if a.isdigit()]
        rows = compare(folder, at_random(*n) if n else None)
    by, bad = defaultdict(lambda: [0, 0, 0, 0]), []
    for name, f, lo, ours, its in rows:
        n = by[name]
        n[0] += 1
        n[2] += ours is REFUSES
        n[3] += differs(f, lo, ours)
        n[1] = n[0] - n[2] - n[3]
        for who, v in (("Machine", ours), ("Calc", its)):
            if differs(f, lo, v):
                bad.append(f"{who:8} {f}: LibreOffice {lo!r}, ours {getattr(v, 'code', v)!r}" + (" (Excel and LibreOffice disagree)" if f in REFUSED else ""))
    print(f"{'function':15} forms agree refused differ")
    for name, n in by.items():
        print(f"{name:15} {n[0]:5} {n[1]:5} {n[2]:7} {n[3]:6}")
    total = [sum(n[k] for n in by.values()) for k in range(4)]
    print(f"{'all':15} {total[0]:5} {total[1]:5} {total[2]:7} {total[3]:6}\n" + "\n".join(bad))
    if "-v" in sys.argv:
        print("\n".join(f"refused: {f}: LibreOffice {lo!r}" for _, f, lo, ours, _ in rows if ours is REFUSES))
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
