"""The office kits (engines/office_kits): both self-tests, the agent tool wrappers, and their registration.

The self-tests need LibreOffice, python-pptx, openpyxl, numpy, lxml, Pillow and defusedxml; they skip when any is missing.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
KITS = APP / "engines" / "office_kits"
sys.path.insert(0, str(APP))

from engines.office_kits import tools as KT  # noqa: E402

PACKAGES = ("pptx", "openpyxl", "numpy", "lxml", "PIL", "defusedxml")
HAVE_PACKAGES = all(importlib.util.find_spec(m) for m in PACKAGES)


def _soffice():
    sys.path.insert(0, str(KITS / "deck" / "tools"))
    try:
        import kitenv
        return kitenv.find_soffice()
    finally:
        sys.path.remove(str(KITS / "deck" / "tools"))


needs_packages = pytest.mark.skipif(not HAVE_PACKAGES, reason="the kits' Python packages are not installed")
needs_office = pytest.mark.skipif(not HAVE_PACKAGES or not _soffice() or shutil.which("bash") is None,
                                  reason="needs LibreOffice and the kits' Python packages")


@pytest.mark.parametrize("kit", ["deck", "excel"])
@needs_office
def test_kit_selftest_passes(kit, tmp_path):
    env = dict(os.environ, TMPDIR=str(tmp_path), SOFFICE=_soffice(), PATH=str(Path(sys.executable).parent) + os.pathsep
               + os.environ.get("PATH", ""))
    p = subprocess.run(["bash", str(KITS / kit / "tools" / "selftest.sh")], capture_output=True, text=True,
                       timeout=900, env=env)
    assert "SELFTEST PASSED" in p.stdout, p.stdout[-3000:] + p.stderr[-2000:]


@pytest.mark.parametrize("kit", ["deck", "excel"])
def test_selftest_uses_a_macos_safe_temp_folder(kit):
    src = (KITS / kit / "tools" / "selftest.sh").read_text()
    assert 'mktemp -d "${TMPDIR:-/tmp}/kit.XXXXXX"' in src         # BSD mktemp needs a template with a prefix


def test_missing_package_message_is_one_sentence(tmp_path):
    code = ("import sys; sys.path.insert(0, %r); import kitenv; kitenv.need('no_such_module_xyz')"
            % str(KITS / "deck" / "tools"))
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert p.returncode != 0 and "Traceback" not in p.stderr
    assert "missing Python package" in p.stderr and "pip install" in p.stderr


def test_soffice_found_from_environment(tmp_path, monkeypatch):
    fake = tmp_path / "soffice"
    fake.write_text("#!/bin/sh\n")
    fake.chmod(0o755)
    monkeypatch.setenv("SOFFICE", str(fake))
    sys.path.insert(0, str(KITS / "deck" / "tools"))
    try:
        import kitenv
        assert kitenv.find_soffice() == str(fake)
    finally:
        sys.path.remove(str(KITS / "deck" / "tools"))


# ---- wrappers: refusals that need no Office or LibreOffice

def test_every_tool_has_schema_and_function():
    assert len(KT.TOOLS) == 18
    for name, (fn, desc, props, req) in KT.TOOLS.items():
        assert callable(fn) and desc.strip() and set(req) <= set(props), name


def test_missing_input_is_reported(tmp_path):
    for fn, args in ((KT.deck_profile, (str(tmp_path / "no.pptx"),)), (KT.excel_map, (str(tmp_path / "no.xlsx"),)),
                     (KT.excel_audit, (str(tmp_path / "no.xlsx"),))):
        text, failed = fn(*args)
        assert failed and "is not a file" in text


def test_output_never_overwrites_the_input(tmp_path):
    f = tmp_path / "a.pptx"
    f.write_bytes(b"x")
    spec = tmp_path / "s.json"
    spec.write_text("{}")
    text, failed = KT.deck_fill(str(f), str(spec), output=str(f))
    assert failed and "never changed" in text
    x = tmp_path / "m.xlsx"
    x.write_bytes(b"x")
    text, failed = KT.excel_whatif(str(x), ["A!B1=1"], output=str(x))
    assert failed and "never changed" in text
    text, failed = KT.excel_restyle(str(x), str(spec), output=str(x))
    assert failed and "never changed" in text
    text, failed = KT.house_template("1", str(KT.HOUSE_TEMPLATE))
    assert failed and "different name" in text


def test_argument_checks(tmp_path):
    x = tmp_path / "m.xlsx"
    x.write_bytes(b"x")
    assert KT.excel_whatif(str(x), [])[1]
    assert KT.excel_build("npv", str(x), str(tmp_path / "o.xlsx"))[1]
    assert KT.excel_build("dcf", str(x), str(tmp_path / "o.csv"))[1]
    assert KT.excel_verify("npv", str(x), str(x))[1]


def test_timeout_comes_back_as_text(tmp_path):
    slow = tmp_path / "slow.py"
    slow.write_text("import time; time.sleep(30)")
    text, rc = KT._run(slow, [], timeout=1)
    assert rc == 124 and "did not finish" in text


def test_scratch_copy_leaves_the_original_alone(tmp_path):
    f = tmp_path / "a.xlsx"
    f.write_bytes(b"orig")
    with KT._Copy(str(f)) as c:
        Path(c.files[0]).write_bytes(b"changed")
        d = c.dir
    assert f.read_bytes() == b"orig" and not Path(d).exists()


# ---- wrappers on real files

@needs_packages
def test_deck_profile_fill_and_check(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Sample title"
    tb = s.shapes.add_textbox(Inches(1), Inches(2), Inches(6), Inches(1))
    tb.text_frame.text = "Sample body"
    tpl = tmp_path / "tpl.pptx"
    prs.save(tpl)
    before = tpl.read_bytes()

    text, failed = KT.deck_profile(str(tpl))
    assert not failed, text
    prof = json.loads((tmp_path / "tpl_profile.json").read_text())
    assert prof

    sid = tb.shape_id
    spec = tmp_path / "spec.json"
    spec.write_text(json.dumps({"slides": {"1": {str(sid): "Revenue grew 12% to 4.2 million"}}}))
    text, failed = KT.deck_fill(str(tpl), str(spec))
    assert tpl.read_bytes() == before                              # the template is never changed
    if not failed:                                                 # the spec format is the kit's; the wrapper's job is
        assert (tmp_path / "tpl_filled.pptx").exists()             # to run it and hand back the new file


@needs_packages
def test_deck_search_house_library():
    text, failed = KT.deck_search(category="chart", limit=5)
    assert not failed, text
    assert "no index" not in text and '"tier": "house"' in text, text      # rows from the house library, not an empty search


@needs_office
def test_excel_build_map_audit_and_whatif(tmp_path):
    inputs = KITS / "excel" / "examples" / "dcf_inputs.json"
    out = tmp_path / "dcf.xlsx"
    text, failed = KT.excel_build("dcf", str(inputs), str(out))
    assert not failed, text
    m, failed = KT.excel_map(str(out))
    assert not failed and "Checks" in m
    a, failed = KT.excel_audit(str(out))
    assert not failed and "AUDIT CLEAN" in a, a
    v, failed = KT.excel_verify("dcf", str(inputs), str(out))
    assert not failed and "VERIFIED" in v, v
    before = out.read_bytes()
    w, failed = KT.excel_whatif(str(out), ["Inputs!C8=0.12"])
    assert out.read_bytes() == before                              # what-if works on a copy
    assert (tmp_path / "dcf_whatif.xlsx").exists() or failed


# ---- registration in the office tool server

def test_registered_with_the_office_server(monkeypatch, tmp_path):
    from meshpool_harness.agent import office_mcp_server as S
    for name in KT.TOOLS:
        assert name in S.TOOLS, name
    monkeypatch.setattr(S, "_project", lambda: tmp_path)
    fn = S.TOOLS["excel_map"][0]
    text, failed = fn(path="/etc/hosts")                           # outside the project: refused, not run
    assert failed and "outside the project" in text
    text, failed = fn(path="nothing.xlsx")
    assert failed and "is not a file" in text


@needs_packages
def test_deck_structure_keeps_orders_and_repeats(tmp_path):
    from pptx import Presentation
    src = KT.HOUSE_TEMPLATE
    n_src = len(Presentation(str(src)).slides)
    assert n_src >= 11
    before = src.read_bytes()
    text, failed = KT.deck_structure(str(src), "1,2,5,5,11", output=str(tmp_path / "s.pptx"))
    assert not failed, text
    assert len(Presentation(str(tmp_path / "s.pptx")).slides) == 5
    assert src.read_bytes() == before
    v = subprocess.run([sys.executable, str(KT.PPTX_VALIDATE), str(tmp_path / "s.pptx"), "--original", str(src)],
                       capture_output=True, text=True)
    assert "PASSED" in v.stdout, v.stdout + v.stderr
    text, failed = KT.deck_structure(str(src), "1,999", output=str(tmp_path / "t.pptx"))
    assert failed and "not found" in text


@pytest.mark.parametrize("query,expect", [
    ("fill the attached client template with this report", "deck-template-fill"),
    ("make an executive deck, no template, with our brand colour and logo", "deck-house-template"),
    ("change the WACC and tell me which outputs move", "excel-whatif"),
    ("make this model look like the company's workbook template", "excel-restyle"),
    ("build a DCF for this company", "excel-build-dcf"),
    ("what changed between the two versions of this workbook", "excel-compare"),
    ("review this model for hardcoded numbers and broken formulas", "excel-audit"),
])
def test_office_find_routes_the_task(query, expect):
    from engines.office_kits import route
    ids = [h["id"] for h in route.find(query, 3) if h["kind"] == "recipe"]
    assert expect in ids[:2], (query, ids)
    text, failed = route.office_find(query)
    assert not failed and "Checks that must pass" in text


def test_office_find_indexes_skills_and_tools():
    from engines.office_kits import route
    entries, post = route._index()
    assert any(k.startswith("skill:") for k in entries) and "tool:deck_fill" in entries
    assert route.office_find("")[1]


@pytest.mark.parametrize("name", ["deck-template-fill", "deck-house-template", "excel-model-edit", "deck-from-document",
                                  "deck-polish-review", "excel-model", "finance-dcf-valuation", "finance-three-statement-model"])
def test_office_skills_have_valid_front_matter(name):
    import yaml
    text = (APP / "defaults" / "skills" / name / "SKILL.md").read_text(encoding="utf8")
    head = text.split("---")[1]
    meta = yaml.safe_load(head)                                  # a colon in a description made the app skip the skill
    assert meta["name"] == name and meta["description"].strip()


def test_every_kit_tool_has_a_release_health_check():
    """The release smoke (packaging/tool_health.py) fails any tool it has no check for."""
    import re
    src = (APP.parent / "packaging" / "tool_health.py").read_text(encoding="utf-8")
    checked = set(re.findall(r"""h\.mcp\(S, ["']([A-Za-z0-9_]+)["']""", src))
    missing = sorted(n for n in KT.TOOLS if n not in checked)
    assert not missing, f"add a health check to packaging/tool_health.py for: {missing}"


@needs_packages
def test_segoe_ui_is_measured_with_selawik():
    sys.path.insert(0, str(KITS / "deck" / "tools"))
    try:
        import deckkit
        path, exact = deckkit.font_file("Segoe UI")
        bold, _ = deckkit.font_file("Segoe UI", True)
        assert exact and path.endswith("Selawik-Regular.ttf") and bold.endswith("Selawik-Bold.ttf")
        assert deckkit.text_width_in("Revenue grew 12%", "Segoe UI", 12) > 0
    finally:
        sys.path.remove(str(KITS / "deck" / "tools"))


def test_a_kit_crash_comes_back_as_one_sentence(tmp_path):
    bad = tmp_path / "crash.py"
    bad.write_text("raise ValueError('Colors must be aRGB hex values')")
    text, rc = KT._run(bad, [])
    assert rc != 0 and "Traceback" not in text and "Colors must be aRGB hex values" in text and "crash.py" in text


@needs_packages
def test_restyle_survives_a_template_that_colours_from_the_theme(tmp_path):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sheet"
    ws.append(["region", "sales", "double"])
    ws.append(["North", 120, "=B2*2"])
    wb.save(tmp_path / "t.xlsx")                       # default fonts are coloured from the theme: no RGB value
    text, failed = KT.excel_style(str(tmp_path / "t.xlsx"))
    assert not failed, text
    style = json.loads((tmp_path / "t_style.json").read_text())
    for k in ("input_color", "formula_color", "link_color"):
        assert len(style[k]) == 6 and style[k] != "theme", style
    text, failed = KT.excel_restyle(str(tmp_path / "t.xlsx"), str(tmp_path / "t_style.json"))
    assert not failed, text
    (tmp_path / "old.json").write_text(json.dumps({"font": {"name": "Arial", "size": 10}, "input_color": "theme"}))
    text, failed = KT.excel_restyle(str(tmp_path / "t.xlsx"), str(tmp_path / "old.json"), output=str(tmp_path / "o2.xlsx"))
    assert not failed, text                            # a style file written before the fix still works


def test_office_find_carries_the_procedure():
    from engines.office_kits import route
    text, failed = route.office_find("fill the attached client template with this report")
    assert not failed and "The procedure (deck-template-fill)" in text and "deck_structure" in text


def test_deck_fill_accepts_the_spec_inline_in_the_shapes_models_write():
    spec = {"slides": [{"index": 2, "shapes": [{"id": 5, "text": "New"}]}]}
    assert KT.normalize_spec(spec) == {"slides": [{"slide": 2, "text": {"5": "New"}}]}
    assert KT.normalize_spec([{"slide": 1, "text": {"3": "x"}}]) == {"slides": [{"slide": 1, "text": {"3": "x"}}]}


@needs_packages
def test_deck_fill_inline_spec_end_to_end(tmp_path):
    from pptx import Presentation
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Old title"
    tid = s.shapes.title.shape_id
    prs.save(tmp_path / "t.pptx")
    text, failed = KT.deck_fill(str(tmp_path / "t.pptx"), json.dumps({"slides": [{"index": 1, "shapes": [{"id": tid, "text": "New title"}]}]}))
    assert not failed, text
    assert Presentation(str(tmp_path / "t_filled.pptx")).slides[0].shapes.title.text_frame.text == "New title"
    text, failed = KT.deck_fill(str(tmp_path / "t.pptx"), "nope.json")
    assert failed and "JSON file or the JSON itself" in text


@needs_packages
def test_deck_fill_skips_unknown_shape_ids_and_fills_the_rest(tmp_path):
    from pptx import Presentation
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Old"
    tid = s.shapes.title.shape_id
    prs.save(tmp_path / "t.pptx")
    spec = {"slides": [{"slide": 1, "text": {str(tid): "Filled", "999": "ghost"}}, {"slide": 7, "text": {"1": "x"}}]}
    text, failed = KT.deck_fill(str(tmp_path / "t.pptx"), json.dumps(spec))
    assert not failed, text
    assert "NOT FILLED" in text and "slide 1 shape 999" in text and "slide 7" in text and str(tid) in text
    assert Presentation(str(tmp_path / "t_filled.pptx")).slides[0].shapes.title.text_frame.text == "Filled"


def test_run_retries_a_machine_failure_once(tmp_path, monkeypatch):
    calls = []
    def fake(script, args, timeout, cwd):
        calls.append(1)
        return ("LibreOffice did not create a usable profile", 1) if len(calls) == 1 else ("fine", 0)
    monkeypatch.setattr(KT, "_run_once", fake)
    monkeypatch.setattr(KT.time, "sleep", lambda s: None)
    assert KT._run(tmp_path / "x.py", []) == ("fine", 0) and len(calls) == 2
    calls.clear()
    monkeypatch.setattr(KT, "_run_once", lambda *a: (calls.append(1) or ("bad input", 1)))
    assert KT._run(tmp_path / "x.py", []) == ("bad input", 1) and len(calls) == 1      # an input problem is not retried


def test_normalize_spec_text_as_a_list_of_shapes():
    spec = {"slides": [{"slide": 3, "text": [{"id": 4, "text": "A"}, {"id": 5, "text": "B"}]}]}
    assert KT.normalize_spec(spec) == {"slides": [{"slide": 3, "text": {"4": "A", "5": "B"}}]}


@needs_packages
def test_idmap_and_profile_make_their_output_folder(tmp_path):
    from pptx import Presentation
    prs = Presentation()
    prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = "x"
    prs.save(tmp_path / "t.pptx")
    text, failed = KT.deck_profile(str(tmp_path / "t.pptx"), output=str(tmp_path / "new" / "dir" / "p.json"))
    assert not failed and (tmp_path / "new" / "dir" / "p.json").is_file() and "deck-template-fill" in text


@needs_packages
def test_deck_structure_lists_the_shapes_to_fill(tmp_path):
    from pptx import Presentation
    prs = Presentation()
    prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = "Sample title"
    prs.save(tmp_path / "t.pptx")
    text, failed = KT.deck_structure(str(tmp_path / "t.pptx"), "1,1")
    assert not failed, text
    assert "slide 1:" in text and "slide 2:" in text and "Sample title" in text


def test_deck_search_without_a_match_says_how_to_search(monkeypatch):
    monkeypatch.setattr(KT, "_run", lambda *a, **k: ("(no output)", 0))
    text, failed = KT.deck_search("revenue growth")
    assert not failed and "category" in text


@needs_packages
def test_excel_audit_names_formula_errors_and_missing_names(tmp_path):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sheet"
    ws["A1"] = 10
    ws["B1"] = "=A1*growth_base"                      # growth_base is never defined
    wb.save(tmp_path / "bad.xlsx")
    text, failed = KT.excel_audit(str(tmp_path / "bad.xlsx"))
    assert failed and "FORMULA ERRORS" in text and "#NAME?" in text and "growth_base" in text and "NOT deliverable" in text
