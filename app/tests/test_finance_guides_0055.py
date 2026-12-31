"""One short guide for each finance job, chosen by the model after it has read the request and its attachments (0.0.55). The
order of work before any page stands once, in finance-work, which the chat's instructions name."""
import json
import re
from pathlib import Path

import pytest

from meshpool_harness import chat_text as CHAT
from meshpool_harness import skills as SK

APP = Path(__file__).resolve().parents[1]
SKILLS = APP / "defaults" / "skills"
GUIDES = CHAT.guides()


def _body(name):
    return GUIDES[name].read_text(encoding="utf-8")


def test_every_chat_finds_the_guides_beside_its_scripts(tmp_path):
    from meshpool_harness.core.tools import Workspace
    out = str(Workspace(tmp_path, tmp_path / "run").bash('ls "$TMPDIR"; head -1 "$TMPDIR/finance-work.md" "$TMPDIR/slides.md"'))
    for name in GUIDES:
        assert f"{name}.md" in out, name
    assert "deck.py" in out and "# Finance work" in out and "# Slides" in out                 # no front matter to read past
    assert "read $TMPDIR/finance-work.md first" in CHAT.instructions()


def test_a_chat_is_sent_to_a_guide_for_every_kind_of_model_and_finds_it(tmp_path):
    """31 Dec 2026: of twenty chats that built a finance workbook none was sent to excel-model, and a chat has no tool that opens a skill."""
    from meshpool_harness.core.tools import Workspace
    named = CHAT.named_guides()
    for name in ("finance-three-statement-model", "finance-dcf-valuation", "finance-precedent-transactions", "finance-valuation-method-selection", "excel-model"):
        assert name in named, name
    assert set(GUIDES) <= set(named) and all(f.is_file() for f in named.values())
    laid = str(Workspace(tmp_path, tmp_path / "run").bash('cd "$TMPDIR"; ls; head -1 excel-model.md; grep -l "^description: " *.md; true'))
    for name in named:
        assert laid.count(f"{name}.md") == 1, name                                            # there, and its front matter is not
    assert "# Excel model" in laid


def test_nothing_a_page_points_to_is_missing_in_a_chat(tmp_path):
    """31 Dec 2026: pages sent a chat to excel-model-edit, finance-assumption-book, dcf-model and its kit, and to functions of a builder
    that was taken out. None of it lay there. What a page names is laid beside it, also when only a page of a page names it."""
    from meshpool_harness.core.tools import Workspace
    laid = str(Workspace(tmp_path, tmp_path / "run").bash('ls "$TMPDIR"')).split()
    skills = [d.name for d in SKILLS.iterdir() if "-" in d.name]
    ours = "".join((SKILLS / f).read_text(encoding="utf-8") for f in ("excel-model/sheet.py", "slides/deck.py", "dcf-model/kit/dcf_kit.py"))
    engines = {n for m in ("builder", "spreading") for n in re.findall(r"^def ([a-z]\w*_\w+)\(", (APP / "engines" / "sheets" / f"{m}.py").read_text(encoding="utf-8"), re.M)}
    for name, f in CHAT.named_guides().items():
        page = f.read_text(encoding="utf-8").split("\n---\n", 1)[1]
        for other in skills:
            if re.search(rf"(?<![\w-]){other}(?![\w-])", page):
                assert f"{other}.md" in laid, (name, other)
        calls = set(re.findall(r"\b[A-Z]\.([a-z]\w+)", page)) | set(re.findall(r"\b[a-z]\w*_\w+\b", page)) & engines
        assert not [c for c in calls if f"def {c}(" not in ours], (name, calls)


def test_a_chat_can_run_the_dcf_kit_it_is_told_to_use(tmp_path):
    """A DCF written by hand is refused there with "run dcf_kit.py", and no chat had the file."""
    from meshpool_harness.core.tools import Workspace
    (tmp_path / "h.json").write_text(json.dumps({"company": "Harbour Tiles", "currency": "EUR", "unit": "m", "years": [2023, 2024, 2025], "history": {
        "revenue": [100, 110, 120], "cogs": [60, 65, 70], "sga": [20, 21, 22], "da": [5, 5, 6], "capex": [6, 6, 7], "income_tax": [4, 4, 5]}}), encoding="utf-8")
    ws = Workspace(tmp_path, tmp_path / "run")
    out = str(ws.bash('python3 "$TMPDIR/kit/dcf_kit.py" init h.json inputs.json && python3 "$TMPDIR/kit/dcf_kit.py" build inputs.json "Harbour Tiles DCF.xlsx"'))
    assert (tmp_path / "Harbour Tiles DCF.xlsx").is_file(), out
    assert "$TMPDIR/dcf-model.md" in CHAT.file_note(["spreadsheet"], "Build a DCF of Harbour Tiles in Excel")


def test_a_finance_chat_is_told_how_a_workbook_ends_and_a_list_is_not_sent_through_it():
    """31 Dec 2026: nineteen of twenty such chats never ran excel_cases, ten never ran excel_audit. Only excel-model said it, which they did not read."""
    from meshpool_harness.agent.toolset import JOBS
    end = _body("finance-work").split("## How a workbook ends\n", 1)[1]
    steps = [end.index(x) for x in ("`recalc_and_read`", "`excel_audit`", "`excel_cases`", "In the reply")]
    assert steps == sorted(steps)
    assert set(re.findall(r"`([a-z]+_[a-z_]+)`", end)) <= set(JOBS["workbook"])                # tools the chat has in its list
    cases = end[steps[2]:]
    assert all(x in cases for x in ("reason", "low", "high", "`limit`", "depends on most", "turns"))
    assert "A list, a tracker or a small table" in end[:steps[0]] and "assumptions" in end[:steps[0]]
    assert not [n for n in GUIDES if n != "finance-work" and "excel_cases" in _body(n)]         # said once


def test_every_input_shows_where_it_comes_from_and_the_parts_named_for_it_are_there(tmp_path):
    """Readers who opened the workbooks cold asked most "where does this come from". sheet.py has the parts; the page says when."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("sheet", SKILLS / "excel-model" / "sheet.py")
    kit = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(kit)
    text = _body("finance-work").split("## Then make the files", 1)[1].split("## How a workbook ends", 1)[0]
    assert "source, date and place (file, page or cell)" in text and "An assumption shows its reason" in text
    assert "`b.periods`" in text and callable(kit.Book.periods) and "same column on every sheet" in text
    assert "`checks()`" in text and "a year old or more today" in text
    b = kit.Book()
    s = b.sheet("Checks", "Checks")
    s.checks([("Ties", 1, 2)])
    red = [r.dxf.font.color.rgb for rng in s.ws.conditional_formatting for r in rng.rules if r.formula == ['"check"']]
    assert red and all(c.endswith("B3261E") for c in red)                                      # one that fails is red, as the page says


def test_the_reply_can_be_passed_on_and_asks_what_matters_most():
    """Readers who opened finished work cold (31 Dec 2026): the figures were right, but the open point that mattered most was mentioned in
    passing without its size, no table could be pasted, the harsher basis of the workbook was left out, a recommendation had no
    terms, and totals stood only as their parts. Said once, in the order it is written, for every finance job and not only for a workbook."""
    text = _body("finance-work")
    assert re.findall(r"^## (.+)$", text, re.M)[-1] == "The reply"
    reply = text.split("\n## The reply\n", 1)[1]
    steps = re.findall(r"^\d\. (.+)$", reply, re.M)
    assert len(steps) <= 4 and len(reply) < 1100, (len(steps), len(reply))                      # an order to follow, not a list of warnings
    for step, words in zip(steps, (("answer", "amount", "how long", "price", "conditions"), ("three", "table", "totals", "net"),
                                   ("low and high", "depends on most", "turns", "harsher"), ("open question", "becomes", "ask"))):
        assert all(w in step for w in words), (step, words)


def test_a_case_does_not_take_a_cost_twice_and_a_ratio_is_not_an_amount():
    text = _body("finance-work")
    cases = text.split("2. `excel_cases`", 1)[1].split("\n## ", 1)[0]
    assert "base" in cases and "already" in cases
    assert re.search(r"^- .*[Rr]atios? .*amounts?", text.split("## Then make the files", 1)[1].split("\n## ", 1)[0], re.M)


def test_a_command_shows_every_page_whole(tmp_path):
    """A command's output is shown up to a limit, with the middle cut out: of excel-model a chat saw the first section and the last
    two, without a word on inputs or formulas (stand-in, 31 Dec 2026). A longer page lies there in parts, each naming the next."""
    from meshpool_harness.core.tools import Workspace
    ws = Workspace(tmp_path, tmp_path / "run")
    for name, f in CHAT.named_guides().items():
        seen, at = "", name
        while at:
            out = str(ws.bash(f'cat "$TMPDIR/{at}.md"'))
            assert "chars truncated" not in out, at
            go = re.search(r'Not the end: go on with `cat "\$TMPDIR/([\w-]+)\.md"`', out)
            seen, at = seen + out, go and go[1]
        lines = f.read_text(encoding="utf-8").split("\n---\n", 1)[1].splitlines()
        assert not [x for x in lines if x.strip() and x.rstrip() not in seen], name


def test_the_order_of_work_stands_once_and_before_any_page():
    text = _body("finance-work")
    first = text.index("## Settle this first")
    asked = ["**The answer.**", "**Two or three reasons**", "**The strongest case against**", "**What would change the answer**"]
    at = [text.index(x) for x in asked]
    assert at == sorted(at) and first < at[0] and at[-1] < text.index("## Then make the files")
    assert "read them alone" in text
    assert not [n for n in GUIDES if n != "finance-work" and "Settle this first" in _body(n)]


def test_the_page_about_slides_says_that_the_title_carries_the_message(tmp_path):
    """The rule left finance-work on 31 Dec 2026, and the page that a chat reads before it makes slides did not have it."""
    from meshpool_harness.core.tools import Workspace
    out = str(Workspace(tmp_path, tmp_path / "run").bash('cat "$TMPDIR/slides.md"'))
    assert "the title carries the message" in out.lower() and "No box across the bottom that says it again" in out


def test_an_untouched_copy_of_the_slides_guide_of_every_release_is_updated():
    """0.0.55, then 0.0.56 and 0.0.57, then the one that was on main before this text."""
    assert {"73079d9b0608a93eafa88bf88389a178ef296ec32de9de1dad0a488157552ceb", "6ee37ee9dbc87f4d07802cee0ed7c07484d4e958c583f5d6ff8b2bbc30880a4a",
            "0ad5db6fd0dffc13034f2b05e4cbbc3994e5a985ecc1a942f6190aa538a01eda"} <= SK.REFRESHED_DEFAULTS["slides"]


@pytest.mark.parametrize("name", list(GUIDES))
def test_a_guide_is_short_and_asks_the_person_nothing(name):
    text = _body(name)
    assert GUIDES[name].is_file() and len(text) < 4500, len(text)                              # one reading for a small model
    assert not re.search(r"[\u2014\u2013]|\bask (?:the user|them|whether)|ask_user|approval|sign-off|MCP|FactSet|Bloomberg|Kensho", text), name
    assert not re.search(r"\b(?:TODO|IMPORTANT|CRITICAL|MANDATORY)\b", text), name
    meta, _ = SK.parse(text)
    assert meta["name"] == name and len(meta["description"]) < 420


def test_what_was_taken_from_anthropic_says_so():
    third = (APP.parent / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    assert "https://github.com/anthropics/financial-services" in third
    for name in GUIDES:
        if name == "finance-work":                                                              # meshpool's own
            continue
        folder = SKILLS / name
        assert "Apache License" in (folder / "LICENSE").read_text(encoding="utf-8"), name
        notice = (folder / "NOTICE.md").read_text(encoding="utf-8")
        assert "github.com/anthropics" in notice or "knowledge-work" in notice, name
        assert "Changes made for meshpool" in notice, name


@pytest.mark.parametrize("ask,want", [
    ("Need the committee paper on this loan: do we lend and what's the most we should lend", "finance-credit-paper"),
    ("Build the LBO model and the IC deck with IRR and MOIC", "finance-lbo"),
    ("Merger model for the board, is it accretive and what exchange ratio would work", "finance-buy-side-deal-analysis"),
    ("October actuals against budget, one slide with the bridge", "finance-variance-analysis"),
    ("Do the bank reconciliation for account 1310, November doesn't tie", "finance-reconciliation"),
    ("Find the mistakes in this model, one page", "finance-model-check"),
    ("Trading comps for the peer set with multiples", "finance-trading-comps"),
    ("Write the note on the quarterly results, hold or sell", "finance-results-note"),
    ("I need the teaser and the buyer list tonight", "finance-teaser"),
    ("Update last month's board deck with the new numbers", "finance-deck-refresh"),
])
def test_an_agent_with_a_skills_list_finds_the_same_guide(ask, want):
    """Codex, Pi, Hermes and the Code tab choose by the descriptions: the right one is among the first three."""
    rows = []
    for d in sorted(SKILLS.iterdir()):
        if (d / "SKILL.md").is_file():
            meta, _ = SK.parse((d / "SKILL.md").read_text(encoding="utf-8"))
            rows.append({"id": d.name, "name": meta["name"], "description": meta["description"]})
    found = [s["name"] for s in SK.search(ask, k=3, rows=rows)]
    assert want in found, found


def test_the_split_of_a_variance_in_the_guide_adds_up():
    """The formulas as the guide gives them: volume, mix and price make the whole difference."""
    text = _body("finance-variance-analysis")
    assert "(actual total units - budget total units) x budget average price" in text
    assert "(actual units i - actual total x budget share i) x budget price i" in text
    assert "(actual price i - budget price i) x actual units i" in text
    units_b, units_a, price_b, price_a = [100, 50, 20], [90, 80, 5], [5, 8, 30], [5.5, 7.6, 29]
    tb, ta = sum(units_b), sum(units_a)
    sales = lambda u, p: sum(a * b for a, b in zip(u, p))  # noqa: E731
    volume = (ta - tb) * sales(units_b, price_b) / tb
    mix = sum((a - ta * b / tb) * p for a, b, p in zip(units_a, units_b, price_b))
    price = sum((q - p) * a for q, p, a in zip(price_a, price_b, units_a))
    assert abs(volume + mix + price - (sales(units_a, price_a) - sales(units_b, price_b))) < 1e-9


def test_the_parts_of_a_buyouts_gain_in_the_guide_add_up():
    assert "(exit - entry EBITDA) x entry multiple; multiple = (exit - entry multiple) x exit EBITDA" in _body("finance-lbo")
    e0, e1, m0, m1, nd0, nd1, fees = 40, 61, 11.0, 10.5, 200, 120, 12
    gain = (e1 * m1 - nd1) - (e0 * m0 + fees - nd0)
    assert abs((e1 - e0) * m0 + (m1 - m0) * e1 + (nd0 - nd1) - fees - gain) < 1e-9


def test_weekly_cash_asks_for_days_when_banks_are_open():
    """Payments due on a weekend moved the lowest week by one, and nothing said so (blind reading, 31 Dec 2026)."""
    row = next(x for x in (SKILLS / "excel-model" / "SKILL.md").read_text(encoding="utf-8").splitlines() if "(weekly cash)" in x)
    assert "banks are open" in row and "name the weeks" in row


# ------------------------------------------------------------------------------------------- the smallest workbook, and what the reply says
EXCEL = (SKILLS / "excel-model" / "SKILL.md").read_text(encoding="utf-8")


def _note() -> str:
    from meshpool_harness import dcf_agent as DCFA
    return DCFA.excel_note("make me a budget")


def _route() -> str:
    from engines.office_kits import route
    return json.dumps(next(r for r in route.RECIPES if r["id"] == "excel-build"))


def test_a_small_job_gets_a_small_workbook():
    """31 Dec 2026: small jobs came back in five to twelve tabs and 10 to 18 printed pages, with sources, notes and checks nobody asked for."""
    assert len(EXCEL) < 11900                                                                  # it was 12,106, and longer guides made longer workbooks
    assert "smallest workbook that answers" in CHAT.file_note(["spreadsheet"])                   # every chat that may make one
    for text in (EXCEL, _body("finance-work"), _note()):
        assert "smallest workbook that answers" in text and "first sheet" in text and "unless" in text
    assert "Most models are Answer, Inputs, Model, Checks" not in EXCEL and "A Checks tab when" not in _note() and "smallest workbook" in _route()
    for page in (EXCEL, _body("finance-work")):
        assert re.search(r"(?i)their sheets stay in", page) and "read" in page and "formula" in page


def test_the_parts_the_guide_names_for_a_small_workbook_are_in_sheet_py():
    import importlib.util
    import inspect
    spec = importlib.util.spec_from_file_location("sheet", SKILLS / "excel-model" / "sheet.py")
    kit = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(kit)
    assert "Book(small=True, file=" in EXCEL and {"small", "file"} <= set(inspect.signature(kit.Book.__init__).parameters)
    for name in re.findall(r"`s\.(\w+)\(", EXCEL):
        assert callable(getattr(kit.Sheet, name)), name


def test_the_cases_are_for_the_reply_and_stay_out_of_sight(tmp_path):
    """A pasted table of about 100 rows of cases stood in the finished workbook. The tool's figures are in its answer, and the copy it writes is no file
    of the chat when it goes where the guides say."""
    import build_desk as D
    from meshpool_harness.core import deliver
    from openpyxl import Workbook
    places = {re.search(r'`output` "([^"]+)"', t)[1] for t in (EXCEL, _body("finance-work").split("`excel_cases`", 1)[1])}
    assert len(places) == 1
    wb = Workbook()
    for r in (["Line", "2027"], ["Price", 10], ["Units", 100], ["Sales", "=B2*B3"]):
        wb.active.append(r)
    wb.active.title = "Plan"
    wb.save(tmp_path / "Shop.xlsx")
    before = deliver.snapshot(tmp_path)
    for _ in range(2):                                                                         # run again after a change: the same copy
        said, bad = D.office("excel_cases", tmp_path, path="Shop.xlsx", result="Plan!B4", cases=[{"input": "Plan!B2", "low": 9, "high": 12, "reason": "offers"}], output=min(places))
        assert not bad and "900" in said and "1200" in said, said
    assert deliver.changed_since(before, tmp_path) == [] and len(list(tmp_path.rglob("*.xlsx"))) == 2


def test_a_template_that_others_link_to_comes_back_under_its_name(tmp_path):
    """It came back as Budget_filled.xlsx, and every link to it broke. The original stays; the copy lies in a folder of its own, and the chat shows it."""
    import build_desk as D
    from meshpool_harness.core import deliver
    from openpyxl import Workbook, load_workbook
    out = re.search(r'\(`output` or `save\(\)` with "([^"]+)"\)', EXCEL)[1]
    assert "keeps its file name and sheet names" in EXCEL and "same file name" in (SKILLS / "excel-model-edit" / "SKILL.md").read_text(encoding="utf-8")
    wb = Workbook()
    wb.active.title = "Plan"
    for r in (["Line", "2027"], ["Rent", None], ["Year", "=B2*12"]):
        wb.active.append(r)
    wb.save(tmp_path / Path(out).name)
    kept, before = (tmp_path / Path(out).name).read_bytes(), deliver.snapshot(tmp_path)
    said, bad = D.office("excel_template", tmp_path, path=Path(out).name, values={"Plan!B2": 300}, output=out)
    assert not bad and (tmp_path / Path(out).name).read_bytes() == kept, said
    assert deliver.changed_since(before, tmp_path) == [out] and load_workbook(tmp_path / out).sheetnames == ["Plan"]


def test_the_reply_says_the_traps_and_what_was_done_with_the_figures_before_how_it_was_built():
    """Amounts turned into thousands, two spellings joined, figures read from a picture, new rates for old: done rightly and never said in words."""
    done = ("converted", "joined", "read from a picture", "left out", "counted once", "replaced by a newer version", "even if it moves nothing", "which rule goes with which line")
    for reply in (EXCEL.split("The reply, in this order:", 1)[1], _body("finance-work").split("\n## The reply\n", 1)[1]):
        at = [reply.index(x) for x in ("conflict, gap or trap", "converted", "built")]
        assert at == sorted(at) and all(x in reply for x in done) and "with its effect" in reply, reply
    assert "conflict or gap" in _note() and "converted, joined" in _note()
