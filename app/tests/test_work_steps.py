"""What a turn's steps say about its files (agent/worksteps.py): which are steps on the way, folded into the row, and which
have a card (swarm brief, B1). The facts decide, not the words of the request: what ran, what wrote what, what the reply
says. The cases are those of three reviews that found a finished file or a program hidden, or a heap left over."""
import pytest

from meshpool_harness.agent import tidy as TD
from meshpool_harness.agent import worksteps as WS

pytestmark = pytest.mark.fast


def _folded(root, files, ran, reply, wrote=()):
    before = TD.snapshot(root)
    for n, text in files.items():
        (root / n).parent.mkdir(parents=True, exist_ok=True)
        (root / n).write_text(text)
    return set(TD.on_the_way(root, before, 0.0, WS.Steps(reply, [c if " " in c else f"python3 {c}" for c in ran], list(wrote))))


def _own(outs):
    """Each output from a script of its own."""
    return {f"m{i}.py": f"x.save('{o}')" for i, o in enumerate(outs)} | {o: "x" for o in outs}


HEAP = {f"s{i}.py": f"open('d{i}.csv', 'w'); open('o{i}.json', 'w')" for i in range(8)}
DUMPS = {f"d{i}.csv": "a" for i in range(8)} | {f"o{i}.json": "{}" for i in range(8)}
WINDOW = "import tkinter as tk\nroot=tk.Tk()\nwb.save('Out.xlsx')\nroot.mainloop()"
ASKS = "while True:\n  a=input('?')\n  wb.save('Out.xlsx')"

# A reply that opens with a thing that is none of the documents it leaves behind hands over what made them.
PROGRAMS = [
    ('bank_parser.py', 'Statement.xlsx', 'The parser is ready. Statement.xlsx is what it produced from your December statement.'),
    ('bank_parser.py', 'Statement.xlsx', 'Done. Your parser reads the bank PDF and writes Statement.xlsx with all 120 transactions.'),
    ('hours_gui.py', 'Hours.xlsx', 'The window is ready. Staff type their hours and press Save, and everything goes into Hours.xlsx.'),
    ('vat.py', 'VAT.xlsx', 'The function is ready and VAT.xlsx shows the result for your invoices.'),
    ('job.py', 'Report.docx', 'The job is set up. Report.docx is what it makes.'),
    ('pipeline.py', 'Receipts.xlsx', 'The pipeline is ready. It read your 14 receipts into Receipts.xlsx.'),
    ('orders.py', 'Orders.xlsx', 'The class exports your orders to Orders.xlsx.'),
    ('wizard.py', 'Contract.docx', 'The wizard asks six questions and then writes Contract.docx.'),
    ('dash.py', 'Export.xlsx', 'The dashboard is ready, and its export looks like Export.xlsx.'),
    ('sales_page.py', 'Guide.docx', 'The page is ready. Guide.docx shows how to open it.'),
    ('form.py', 'Contract.docx', 'The form is ready. Contract.docx is what it prints.'),
    ('assign.py', 'Rota.xlsx', 'The algorithm gives every nurse two days off. See Rota.xlsx.'),
    ('invoice_maker.py', 'Invoice.docx', 'Your invoice maker is ready. Invoice.docx is the first invoice it made.'),
    ('filler.py', 'Invoice.docx', 'The filler is ready. Invoice.docx is filled from your first row.'),
    ('merger.py', 'Merged.pdf', 'Your merger is ready. Merged.pdf is what it made from your three files.'),
    ('flow.py', 'Delivery.docx', 'The workflow is ready. Delivery.docx is the note for your first order.'),
    ('merge.py', 'Letters.docx', 'The mail merge is ready. Letters.docx has all 40 letters.'),
    ('backend.py', 'Orders.xlsx', 'The backend is ready and exports to Orders.xlsx.'),
    ('importer.py', 'Bank.xlsx', 'The importer is ready. Bank.xlsx has your December statement.'),
    ('vat.py', 'VAT.xlsx', 'الدالة جاهزة، وVAT.xlsx يوضح النتيجة على فواتيرك.'),
    ('chat.py', 'Guide.docx', 'الروبوت جاهز، والدليل في Guide.docx.'),
    ('form.py', 'Contract.docx', 'الفورم جاهز، وContract.docx هو العقد اللي بيطلعه.'),
    ('ui.py', 'Hours.xlsx', 'الواجهة جاهزة وتحفظ البيانات في Hours.xlsx.'),
    ('assign.py', 'Rota.xlsx', 'الخوارزمية وزعت المناوبات في Rota.xlsx.'),
    ('maker.py', 'Invoice.docx', 'المولد جاهز، وInvoice.docx أول فاتورة.'),
    ('conv.py', 'Out.docx', 'المحول جاهز، وOut.docx هو ملفك بعد التحويل.'),
    ('chart_tool.py', 'chart.png', 'Your tool is ready. I tried it on your sales file and it drew the chart correctly.'),
    ('chart_tool.py', 'chart.png', 'الأداة جاهزة وجربتها على ملفك.'),
    ('report_tool.py', 'Report.docx', 'أنشأت Report.docx وreport_tool.py لتشغيله كل شهر.'),
    ('build.py', 'Budget.xlsx', 'Budget.xlsx is ready. I left the Python script next to it so you can rebuild it each month.'),
    ('letters.py', 'Sample letter.docx', 'It is ready. Run it at the start of each month; I tried it once and the sample letter looks right.'),
    ('my tool.py', 'B.xlsx', 'Made [B.xlsx](B.xlsx) and [the tool](my%20tool.py).'),
    ('calc.js', 'Budget.xlsx', 'جاهز: Budget.xlsx، ويمكنك التعديل بـcalc.js لاحقا.'),
    ('sorter.py', 'Report.xlsx', 'The sorter is ready. Report.xlsx lists what it moved.'),
]


@pytest.mark.parametrize("script, made, reply", PROGRAMS)
def test_the_program_the_reply_hands_over_has_a_card(tmp_path, script, made, reply):
    assert _folded(tmp_path, {script: f"save('{made}')", made: "x"}, [f"python3 '{script}'"], reply) == set()


@pytest.mark.parametrize("code", [
    WINDOW, ASKS, "app.run(port=5000)", "import streamlit as st", "import pygame", "http.createServer(f).listen(8080)", "while True:\n  check()\n  time.sleep(60)",
    "import argparse", "from telegram.ext import Updater"])
def test_a_program_that_waits_for_a_person_has_a_card_whatever_the_reply_says(tmp_path, code):
    for n, reply in enumerate(("Expenses.xlsx is ready.", "The workbook is ready: Out.xlsx.", "Done.", "الملف جاهز: Out.xlsx.")):
        root = tmp_path / str(n)
        root.mkdir()
        assert _folded(root, {"app.py": code, "Out.xlsx": "x", **HEAP}, ["printf 'a\\n' | python3 app.py", *HEAP], reply) == set(HEAP), reply


@pytest.mark.parametrize("reply", [
    "The file is ready: Plan.docx.", "Plan.docx is ready. All numbers are complete.", "The plan is ready.", "I wrote the document. It has four parts.",
    "Done.", "الملف جاهز: Plan.docx", "الخطة جاهزة في Plan.docx.", "The code of conduct is ready: Plan.docx.", "The program is ready: Plan.docx.", "البرنامج جاهز: Plan.docx."])
def test_the_script_that_built_a_document_is_folded(tmp_path, reply):
    assert _folded(tmp_path, {"build.py": "save('Plan.docx')", "Plan.docx": "x"}, ["build.py"], reply) == {"build.py"}


def test_a_document_is_never_folded(tmp_path):
    made = ["Board.pptx", "Staff.pptx", "Tea.pdf", "scenarios.xlsx", "a3.png", "qr.svg", "map.html", "Tea.srt", "voice.mp3", "Tea.mp4", "invite.ics",
            "Sara.vcf", "mail.eml", "all.zip", "notes.md", "Memo.docx"]
    files = {**HEAP, **DUMPS, **_own(made)}
    ran = [f for f in files if f.endswith(".py")]
    for n, reply in enumerate(("Board.pptx is ready.", "Done.", "العرض جاهز.")):
        root = tmp_path / str(n)
        root.mkdir()
        assert _folded(root, files, ran, reply) == set(files) - set(made), reply


@pytest.mark.parametrize("reply, kept", [
    ("Tea.pptx is ready. The numbers behind it are in a separate file next to it.", {"tea_numbers.csv"}),
    ("Tea.pptx is ready, and the list has 40 shops.", {"shops.csv"}), ("Tea.pptx is ready with two CSV files.", {"tea_numbers.csv", "shops.csv"}),
    ("Tea.pptx is ready.", set())])
def test_data_from_a_script_of_its_own_is_folded_unless_the_reply_speaks_of_it(tmp_path, reply, kept):
    files = {**HEAP, "n.py": "save('tea_numbers.csv')", "tea_numbers.csv": "1", "l.py": "save('shops.csv')", "shops.csv": "1", "b.py": "save('Tea.pptx')", "Tea.pptx": "x"}
    assert _folded(tmp_path, files, [*HEAP, "n.py", "l.py", "b.py"], reply) == set(files) - {"Tea.pptx"} - kept


@pytest.mark.parametrize("names", [["part1.csv", "part2.csv", "part3.csv", "part4.csv"], ["interview1.txt", "interview2.txt"], ["2023.csv", "2024.csv", "2025.csv"]])
def test_the_parts_of_one_list_have_cards(tmp_path, names):
    files = {**HEAP, **DUMPS, "side.py": "\n".join(f"open('{n}', 'w')" for n in names), "b.py": "save('Main.docx')", "Main.docx": "x"} | {n: "x" for n in names}
    assert _folded(tmp_path, files, [*HEAP, "side.py", "b.py"], "Main.docx is ready, and the rest is next to it.") == set(files) - {"Main.docx", *names}


TOWNS = ["Cairo", "Giza", "Luxor", "Aswan", "Minya", "Tanta", "Suez"]


@pytest.mark.parametrize("ext, reply", [
    (".xlsx", "All seven budgets are ready, starting with Cairo.xlsx."), (".png", "All seven posters are ready, starting with Cairo.png."), (".png", "الملصقات السبعة جاهزة، أولها Cairo.png."),
    (".csv", "The lists are ready. Cairo.csv is the longest."), (".csv", "All seven are ready, starting with Cairo.csv."), (".pdf", "The menus are ready, starting with Cairo.pdf.")])
def test_one_file_for_each_branch_all_have_cards_when_the_reply_names_one(tmp_path, ext, reply):
    files = _own([t + ext for t in TOWNS])
    assert _folded(tmp_path, files, [f for f in files if f.endswith(".py")], reply) == {f for f in files if f.endswith(".py")}


def test_when_nothing_else_would_have_a_card_nothing_is_folded(tmp_path):
    assert _folded(tmp_path, {"bot.py": "print(1)", "log.txt": "x"}, ["bot.py --test > log.txt"], "Your bot works.") == set()
    parts = {f"m{i}.py": "x" for i in range(7)} | {"start.py": "connect('stock.db')", "stock.db": "x"}
    root = tmp_path / "b"
    root.mkdir()
    assert _folded(root, parts, [f for f in parts if f.endswith(".py")], "Your inventory system is ready and all parts run.") == set()


def test_a_file_a_kept_one_uses_and_the_parts_of_a_program_folder_are_not_folded(tmp_path):
    files = {"site/index.html": "<script src=app.js></script><img src=pic.svg>", "site/app.js": "fetch('data.json')", "site/data.json": "{}", "site/mk.py": "open('data.json','w')",
             "kit/package.json": "{}", "kit/tool.js": "1", "make.py": "save('site/index.html', 'Tea.pptx')", "Tea.pptx": "x"}
    assert _folded(tmp_path, files, ["cd site && python3 mk.py", "node kit/tool.js", "make.py"], "Tea.pptx is ready.") == {"make.py"}


@pytest.mark.parametrize("reply", ["أنشأت Report.docx وreport_tool.py لتشغيله.", "جاهز: Report.docx، ويمكنك التعديل بـreport_tool.py لاحقا.",
                                   "Report.docx والـreport_tool.py", "Report.docxとreport_tool.pyを保存しました。", "Report.docx, [made here](./report%5Ftool.py)",
                                   "Report.docx came from report_tool"])
def test_a_name_joined_to_the_word_before_it_is_named(tmp_path, reply):
    files = {"report_tool.py": "save('Report.docx')", "Report.docx": "x"}
    assert _folded(tmp_path, files, ["report_tool.py"], reply) == set()


def test_names_begin_and_end_where_they_should():
    for text, name, there in [("وتقرير.docx", "تقرير.docx", True), ("والتقرير.docx", "تقرير.docx", True), ("مستقرير.docx", "تقرير.docx", False),
                              ("data.py", "a.py", False), ("my-a.py", "a.py", False), ("a.py.bak", "a.py", False), ("see a.py.", "a.py", True)]:
        assert WS.says(text, name) is there, text


def test_the_build_script_in_a_new_folder_made_only_for_the_deck_is_folded(tmp_path):
    files = {"tea_deck/build_deck.py": "save('Tea.pptx')", "tea_deck/Tea.pptx": "x"}
    assert _folded(tmp_path, files, ["cd tea_deck && python3 build_deck.py"], "It is in tea_deck: Tea.pptx.") == {"tea_deck/build_deck.py"}


@pytest.mark.parametrize("run", [
    "/usr/bin/python3 {}", ".venv/bin/python {}", "C:\\Python312\\python.exe {}", '"$PYTHON" {}', '"C:\\Program Files\\Python 3\\python.exe" {}', "$(which python3) {}",
    "/usr/bin/env python3 {}", "%PYTHON% {}", "$env:PYTHON {}", "${{PYTHON:-python3}} {}", "python3 -X utf8 {}", "timeout 60 /opt/venv/bin/python3.12 /w/{} 2>&1 | tail",
    "chmod +x {0} && ./{0}", "PYTHONPATH=. python3 {}", "nohup python3 -u {} > /tmp/l 2>&1 &", "cat {} | python3 -", "python3 < {}", "python3 -c \"exec(open('{}').read())\"",
    "conda run -n base python {}", "uv run --with openpyxl {}", "& 'C:\\Python312\\python.exe' .\\{}", "ipython {}"])
def test_a_heap_goes_however_python_is_called(tmp_path, run):
    files = {**HEAP, **DUMPS, "b.py": "save('Deal.pptx')", "Deal.pptx": "x"}
    assert _folded(tmp_path, files, [run.format(n) for n in [*HEAP, "b.py"]], "The deck is ready: Deal.pptx.") == set(files) - {"Deal.pptx"}


@pytest.mark.parametrize("loop", ["for i in $(seq 0 7); do python3 s$i.py; done", "for i in {0..7}; do python3 \"s${i}.py\"; done",
                                  "for f in s*.py; do /usr/bin/python3 \"$f\"; done", "for i in 0 1 2 3 4 5 6 7\ndo\n  python3 s$i.py\ndone",
                                  "ls s*.py | xargs -n1 python3", "find . -name 's*.py' -exec python3 {} \\;"])
def test_a_heap_run_in_a_loop_goes_too(tmp_path, loop):
    files = {**HEAP, **DUMPS, "b.py": "save('Deal.pptx')", "Deal.pptx": "x"}
    assert _folded(tmp_path, files, [loop, "python3 b.py"], "The deck is ready: Deal.pptx.") == set(files) - {"Deal.pptx"}


@pytest.mark.parametrize("cmd", ["cat s1.py", "/usr/bin/python3 -m py_compile s1.py", 'cp "$SRC" s1.py', "ls /usr/lib/python3 && head s1.py", 'for f in s*.py; do cat "$f"; done'])
def test_reading_or_checking_a_script_is_not_running_it(tmp_path, cmd):
    assert WS._Look(tmp_path, ["s1.py"], WS.Steps("Done.", [cmd])).runs("s1.py") == []


def test_a_heap_of_code_that_was_never_saved_leaves_its_dumps_folded(tmp_path):
    ran = [f"python3 - <<'PY'\nopen('d{i}.csv', 'w'); json.dump(x, open('o{i}.json', 'w'))\nPY" for i in range(8)]
    assert _folded(tmp_path, {**DUMPS, "Deal.pptx": "x"}, ran, "The deck is ready: Deal.pptx.") == set(DUMPS)


def test_a_long_reply_and_big_files_do_not_slow_the_end_of_the_turn(tmp_path):
    import time
    t = time.monotonic()
    files = {f"part{i}.csv": "name,1234\n" * 50000 for i in range(60)} | {**HEAP, "split.py": "open('x.xlsx')", "x.xlsx": "x"}
    _folded(tmp_path, files, [*HEAP, "split.py"], "Done. " + "the b, and the a " * 20000)
    assert time.monotonic() - t < 20                       # one or two seconds; it was minutes when a pattern went wrong
