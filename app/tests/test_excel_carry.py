"""The person's own file is changed in place and only where it was asked: every other part, and every other cell of the sheet, is the same bytes, also for
what openpyxl doesn't know (PR 3 part b). Before, one typed figure rewrote every sheet, the styles, the charts and the workbook, and a file with a sparkline or
a text box got a copy without them."""
import os
import re
import threading

import openpyxl
import pytest

from meshpool_harness.agent import office_mcp_server as OM
from tests import edit_books as EB
from tests.edit_books import BOOKS, cell_xml, change, edit, formulas, make, parts, sheet_part, sheet_xml, snapshot, worked_out


def ins(axis, at, sheet, count=1, op="insert"):
    return {"op": f"{op}_{'columns' if axis == 'col' else 'rows'}", "sheet": sheet, "column" if axis == "col" else "row": at, "count": count}


def by_content(p):
    """Each cell's XML by sheet, without the results: those of formulas and of the cells an array or a data table fills. A typed figure stays in it."""
    def of(t):
        cells = cell_xml(p, t)
        filled = {c.coordinate for v in cells.values() for r in re.findall(r'<f[^>]*\sref="([A-Z]+\d+:[A-Z]+\d+)"', v) if 't="shared"' not in v for row in openpyxl.Workbook().active[r] for c in row}
        return {k: re.sub(r"<v>.*?</v>|<v/>| t=\"(?:str|b|e|n)\"", "", v) if "<f" in v or k in filled else v for k, v in cells.items()}
    return {t: of(t) for t in openpyxl.load_workbook(p, read_only=True).sheetnames}


def changed_parts(a: dict, b: dict) -> set:
    return {n for n in a.keys() | b.keys() if a.get(n) != b.get(n)}


# ---------------------------------------------------------------- one figure typed
@pytest.mark.parametrize("name", BOOKS)
def test_one_figure_changes_its_cell_and_what_rests_on_it(tmp_path, name):
    folder = tmp_path / "files"                                        # LibreOffice's own folder stands in tmp_path (conftest.py)
    folder.mkdir()
    p = make(name, folder)
    was, cells, values, step = parts(p), by_content(p), worked_out(p), change(name, p)
    msg = edit(p, step)
    now = worked_out(p)
    moved = {t for (t, c), v in now.items() if v != values.get((t, c))} | {t for t, c in formulas(p) if name in ("table", "arrays", "settings")}      # those the small calculator can't work out
    allowed = {sheet_part(p, step["sheet"])} | {sheet_part(p, t) for t in moved}
    assert changed_parts(was, parts(p)) <= allowed, msg
    after = by_content(p)
    assert {(t, c) for t in cells for c in cells[t].keys() | after[t].keys() if cells[t].get(c) != after[t].get(c)} == {(step["sheet"], step["cell"])}
    assert sorted(x.name for x in folder.iterdir()) == [p.name] and formulas(p)[step["sheet"], step["cell"]] == step["value"]
    for t in {s for s, _ in values}:                                    # what stands outside the cells of the sheet stays too
        a, b = was[sheet_part(p, t)].decode(), sheet_xml(p, t)
        assert a[:a.index("<sheetData")] == b[:b.index("<sheetData")] and a[a.index("</sheetData>"):] == b[b.index("</sheetData>"):]


def test_a_new_look_adds_to_the_styles_and_renumbers_none(tmp_path):
    p = make("appendix", tmp_path)
    was = parts(p)
    edit(p, {"op": "set_format", "sheet": "Model", "range": "B7:D7", "format": "0.00", "bold": True})

    def looks(x):
        return re.findall(r"<xf\b.*?(?:/>|</xf>)", re.search(r"<cellXfs.*?</cellXfs>", x["xl/styles.xml"].decode(), re.S).group(0), re.S)
    now = parts(p)
    assert looks(now)[:len(looks(was))] == looks(was) and changed_parts(was, now) == {"xl/styles.xml", "xl/worksheets/sheet2.xml"}
    assert openpyxl.load_workbook(p)["Model"]["C7"].number_format == "0.00" and openpyxl.load_workbook(p)["Model"]["C2"].number_format == "#,##0.0"


@pytest.mark.parametrize("step", [{"op": "add_comment", "sheet": "Summary", "cell": "B2", "text": "Why"}, {"op": "set_column_width", "sheet": "Model", "column": "B", "width": 20}, {"op": "set_row_height", "sheet": "Model", "row": 2, "height": 30},
                                  {"op": "freeze_panes", "sheet": "Model", "cell": "C3"}, {"op": "clear_cell", "sheet": "Inputs", "cell": "B5"}, {"op": "add_row", "sheet": "Inputs", "values": ["Discount rate", .09]},
                                  {"op": "set_range", "sheet": "Summary", "start": "D1", "values": [["Note", "=B1*2"]]}, {"op": "add_sheet", "name": "Notes"}, {"op": "rename_sheet", "sheet": "Inputs", "name": "Drivers"}], ids=lambda s: s["op"])
def test_every_step_keeps_the_parts_it_has_nothing_to_do_with(tmp_path, step):
    p = make("appendix", tmp_path)
    was = parts(p)
    edit(p, step)
    now = parts(p)
    keep = {"xl/theme/theme1.xml", "docProps/app.xml", "docProps/core.xml", "xl/drawings/drawing1.xml"} | (set() if step["op"] == "rename_sheet" else {"xl/charts/chart1.xml"})
    keep |= {sheet_part(p, t) for t in ("Inputs", "Model", "Summary") if t in openpyxl.load_workbook(p).sheetnames and t != step.get("sheet") and step["op"] != "rename_sheet"}
    assert not changed_parts(was, now) & keep and set(was) <= set(now)
    assert worked_out(p)["Summary", "B1"] == pytest.approx(23.475)


def test_what_another_program_wrote_stays_its_own(tmp_path):
    p = make("export", tmp_path)                                        # shared formulas, an inline string, bold words in a cell, a comment, an error
    was = cell_xml(p, "Export")
    edit(p, {"op": "set_cell", "sheet": "Export", "cell": "B4", "value": 109})
    now = cell_xml(p, "Export")
    assert all(now[c] == was[c] for c in ("A3", "F1", "A4", "B12", "D3")) and "comment" in "".join(parts(p))
    want = {k: v for k, v in formulas(p).items() if k[1][0] == "D"}
    edit(p, {"op": "set_cell", "sheet": "Export", "cell": "D2", "value": "=B2-C2-1"})                                            # the first of a shared group
    got = formulas(p)
    assert got["Export", "D2"] == "=B2-C2-1" and {k: v for k, v in want.items() if k[1] != "D2"} == {k: v for k, v in got.items() if k[1][0] == "D" and k[1] != "D2"}
    assert EB.shown(p, "Export", "D9") == 60 and EB.shown(p, "Export", "D10") == 479 + 6                                         # B4 went from 103 to 109


def test_a_file_whose_elements_have_a_prefix(tmp_path):
    p = make("down", tmp_path)
    x = parts(p)
    for n in [k for k in x if k.startswith("xl/worksheets/sheet")]:
        s = re.sub(r"<(/?)(?!\?|x14ac:|mc:|/)(?=[a-zA-Z])", r"<\1x:", x[n].decode())
        x[n] = s.replace(f'xmlns="{EB.MAIN}"', f'xmlns:x="{EB.MAIN}"').encode()
    EB.write(p, x)
    was = parts(p)
    edit(p, {"op": "set_cell", "sheet": "Plan", "cell": "D3", "value": -6})
    assert formulas(p)["Plan", "D3"] == -6 and b"<x:sheetData>" in parts(p)[sheet_part(p, "Plan")] and was[sheet_part(p, "Inputs")] == parts(p)[sheet_part(p, "Inputs")]


def test_a_formula_that_spills_stays_one(tmp_path):
    p = make("down", tmp_path)
    x, n = parts(p), "xl/worksheets/sheet2.xml"
    x[n] = x[n].replace(b"</row>", b'<c r="H1" cm="1"><f t="array" ref="H1:H4">_xlfn._xlws.SORT(B2:B5)</f><v>60</v></c></row>', 1)
    x["xl/metadata.xml"] = (f'<metadata xmlns="{EB.MAIN}" xmlns:xda="http://schemas.microsoft.com/office/spreadsheetml/2017/dynamicarray"><metadataTypes count="1"><metadataType name="XLDAPR" minSupportedVersion="120000" cellMeta="1"/></metadataTypes>'
                            '<futureMetadata name="XLDAPR" count="1"><bk><extLst><ext uri="{bdbb8cdc-fa1e-496e-a857-3c3f30c029c3}"><xda:dynamicArrayProperties fDynamic="1" fCollapsed="0"/></ext></extLst></bk></futureMetadata>'
                            '<cellMetadata count="1"><bk><rc t="1" v="0"/></bk></cellMetadata></metadata>').encode()
    EB.link(x, "xl/workbook.xml", "rIdMeta", EB.REL + "/sheetMetadata", "metadata.xml", EB.MS_CT + ".sheetMetadata+xml")
    EB.write(p, x)
    edit(p, {"op": "set_cell", "sheet": "Plan", "cell": "D3", "value": -6})
    assert 'cm="1"' in cell_xml(p, "Plan")["H1"] and "xl/metadata.xml" in parts(p)


# ---------------------------------------------------------------- what openpyxl doesn't know
def things(p) -> dict:
    """Where everything points that openpyxl drops."""
    x = {n: v.decode("utf-8", "replace") for n, v in parts(p).items()}
    m, d = x[sheet_part(p, "Model")], "".join(v for n, v in x.items() if re.fullmatch(r"xl/drawings/drawing\d+\.xml", n))
    return {"spark": re.findall(r"<x14:sparkline><xm:f>(.*?)</xm:f><xm:sqref>(.*?)</xm:sqref>", m), "bars": re.findall(r"</x14:cfRule><xm:sqref>(.*?)</xm:sqref>", m), "old bars": re.findall(r'<conditionalFormatting sqref="(.*?)"', m),
            "list": re.findall(r"<x14:formula1><xm:f>(.*?)</xm:f></x14:formula1><xm:sqref>(.*?)</xm:sqref>", m), "box": re.findall(r'textlink="(.*?)"', d), "control": [v for n, v in x.items() if n.startswith("xl/ctrlProps/") for v in re.findall(r'fmlaLink="(.*?)"', v)],
            "control's drawing": [v.strip() for n, v in x.items() if n.endswith(".vml") for v in re.findall(r"<x:FmlaLink>(.*?)</x:FmlaLink>", v)], "slicer": sorted(n for n in x if n.startswith("xl/slicer")),
            "thread": [v for n, v in x.items() if n.startswith("xl/threadedComments/") for v in re.findall(r'<threadedComment ref="(.*?)"', v)], "person": "xl/persons/person.xml" in x}


THERE = {"spark": [("Model!B2:D2", "E2")], "bars": ["B3:D3"], "old bars": ["B3:D3"], "list": [("Inputs!$A$2:$A$4", "D9")], "box": ["Model!$D$7"], "control": ["$D$10"], "control's drawing": ["$D$10"],
         "slicer": ["xl/slicerCaches/slicerCache1.xml", "xl/slicers/slicer1.xml"], "thread": ["B1"], "person": True}


def in_place(p, *steps):
    msg = edit(p, *steps)
    assert sorted(x.name for x in p.parent.iterdir() if x.name != "lo-shared") == [p.name], "a copy was made"             # conftest.py has the first LibreOffice of a run start in there
    assert not re.search(r"drop|lacks|cannot keep", msg), msg
    return msg


def test_the_book_has_them_all(tmp_path):
    assert things(make("rich", tmp_path)) == THERE


def test_a_figure_in_a_file_with_sparklines_and_shapes(tmp_path):
    p = make("rich", tmp_path)
    in_place(p, {"op": "set_cell", "sheet": "Inputs", "cell": "B2", "value": .08})
    assert things(p) == THERE and formulas(p)["Inputs", "B2"] == .08


def test_a_new_row_moves_them_all(tmp_path):
    p = make("rich", tmp_path)
    in_place(p, ins("row", 2, "Model"), ins("row", 2, "Inputs"), ins("row", 1, "Summary"))
    assert things(p) == {**THERE, "spark": [("Model!B3:D3", "E3")], "bars": ["B4:D4"], "old bars": ["B4:D4"], "list": [("Inputs!$A$3:$A$5", "D10")], "box": ["Model!$D$8"], "control": ["$D$11"], "control's drawing": ["$D$11"], "thread": ["B2"]}
    # the chart names its series by 'Model'!A2, without the $: it is the person's text, so it comes back as A3 and not as $A$3
    assert [r.replace("'", "") for r in snapshot(p)["charts"]] == ["Model!$B$1:$D$1", "Model!$B$3:$D$3", "Model!A3"]


def test_a_new_column_moves_them_all(tmp_path):
    p = make("rich", tmp_path)
    in_place(p, ins("col", "C", "Model"), ins("col", "A", "Summary"))
    assert things(p) == {**THERE, "spark": [("Model!B2:E2", "F2")], "bars": ["B3:E3"], "old bars": ["B3:E3"], "list": [("Inputs!$A$2:$A$4", "E9")], "box": ["Model!$E$7"], "control": ["$E$10"], "control's drawing": ["$E$10"], "thread": ["C1"]}


def test_a_new_name_for_a_sheet_reaches_them(tmp_path):
    p = make("rich", tmp_path)
    in_place(p, {"op": "rename_sheet", "sheet": "Model", "name": "Plan"}, {"op": "rename_sheet", "sheet": "Inputs", "name": "Drivers"})
    x = {n: v.decode("utf-8", "replace") for n, v in parts(p).items()}
    m = x[sheet_part(p, "Plan")].replace("'", "")
    assert "<xm:f>Plan!B2:D2</xm:f>" in m and "<xm:f>Drivers!$A$2:$A$4</xm:f>" in m and "Plan!$D$7" in "".join(v.replace("'", "") for n, v in x.items() if "drawings/drawing" in n)


# ---------------------------------------------------------------- rows and columns that move
@pytest.mark.parametrize("axis", ["row", "col"])
@pytest.mark.parametrize("name", BOOKS)
def test_a_new_line_leaves_the_parts_that_dont_read_it(tmp_path, name, axis):
    p = make(name, tmp_path)
    was, first, (sheet, at) = parts(p), snapshot(p), BOOKS[name].row if axis == "row" else BOOKS[name].column
    in_place(p, ins(axis, at, sheet))
    now = parts(p)
    fixed = {n for n in was if n.startswith(("xl/theme/", "xl/styles", "docProps/", "xl/persons/", "xl/vbaProject", "xl/externalLinks/", "xl/pivotCache/pivotCacheRecords", "xl/slicer", "xl/ctrlProps/_"))}
    assert not {n for n in fixed if was[n] != now.get(n)} and {n for n in was if n != "xl/calcChain.xml"} <= set(now)
    in_place(p, ins(axis, at, sheet, op="delete"))
    assert snapshot(p) == first
    again = parts(p)
    for t in openpyxl.load_workbook(p, read_only=True).sheetnames:       # and the cells are the ones that were there
        n = sheet_part(p, t)
        assert re.findall(r'<c r="[A-Z]+\d+"[^>]*>', was[n].decode()) == re.findall(r'<c r="[A-Z]+\d+"[^>]*>', again[n].decode()), t


# ---------------------------------------------------------------- the saver by itself
def test_the_saver_says_what_it_changed(tmp_path):
    from meshpool_harness import xl_carry
    p, out = make("appendix", tmp_path), tmp_path / "out.xlsx"
    before = p.read_bytes()
    wb = openpyxl.load_workbook(p)
    got = xl_carry.save(before, wb, out)
    assert got.ok and not got.changed and parts(out) == parts(p)
    wb["Model"]["D4"] = -7
    got = xl_carry.save(before, wb, out)
    assert got.ok and got.changed == {("Model", "D4")} and formulas(out)["Model", "D4"] == -7


def test_the_package_finds_a_sheet_by_its_title(tmp_path):
    from meshpool_harness.xl_package import Package
    p = make("names", tmp_path)
    k = Package(p.read_bytes())
    assert {t: k.sheet_part(t) for t in ("Inputs", "Summary")} == {t: sheet_part(p, t) for t in ("Inputs", "Summary")} and set(k.names()) == set(parts(p))


# ---------------------------------------------------------------- a save that fails, two at once, files that can't be read
@pytest.mark.parametrize("wrong", [OSError(28, "No space left on device"), PermissionError(13, "Permission denied"), KeyboardInterrupt()], ids=["disk full", "read only", "stopped"])
def test_a_save_that_fails_leaves_the_file_whole(tmp_path, monkeypatch, wrong):
    p = make("appendix", tmp_path)
    was = p.read_bytes()

    def fail(*_a, **_k):
        raise wrong
    monkeypatch.setattr(os, "replace", fail)
    try:
        msg, err = OM.edit_office_file(str(p), [change("appendix", p)], in_place=True)
        assert err and "Traceback" not in msg
    except KeyboardInterrupt:
        pass
    assert p.read_bytes() == was and [x.name for x in tmp_path.iterdir() if ".part" in x.name] == []


def test_two_edits_at_once_are_both_in(tmp_path):
    p, said = make("appendix", tmp_path), []
    work = [threading.Thread(target=lambda s=s: said.append(OM.edit_office_file(str(p), [s], in_place=True))) for s in
            ({"op": "set_cell", "sheet": "Inputs", "cell": "B2", "value": .08}, {"op": "set_cell", "sheet": "Inputs", "cell": "B3", "value": .4}, ins("row", 4, "Model"))]
    [t.start() for t in work]
    [t.join() for t in work]
    f = formulas(p)
    assert not any(e for _, e in said) and (f["Inputs", "B2"], f["Inputs", "B3"], f["Model", "A8"]) == (.08, .4, "Net")


@pytest.mark.parametrize(("name", "data", "word"), [("damaged.xlsx", None, "damaged"), ("page.xlsx", b"<html><body><table><tr><td>1</td></tr></table></body></html>", "Excel"),
                                                    ("locked.xlsx", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 4000 + "EncryptedPackage".encode("utf-16-le"), "password"), ("empty.xlsx", b"", "empty")])
def test_a_file_that_cant_be_read_gets_one_plain_sentence(tmp_path, name, data, word):
    p = tmp_path / name
    p.write_bytes(make("down", tmp_path).read_bytes()[:3000] if data is None else data)
    was = p.read_bytes()
    msg, err = OM.edit_office_file(str(p), [{"op": "set_cell", "cell": "A1", "value": 1}], in_place=True)
    assert err and p.read_bytes() == was and word in msg and not re.search(r"BadZipFile|xl_edit\.py|open_book", msg), msg


def test_a_folder_with_spaces_and_arabic_letters(tmp_path):
    d = tmp_path / "نموذج مالي (final)"
    d.mkdir()
    p = make("rich", d)
    in_place(p, ins("row", 3, "Model"))
    assert things(p)["spark"] == [("Model!B2:D2", "E2")] and things(p)["bars"] == ["B4:D4"]
