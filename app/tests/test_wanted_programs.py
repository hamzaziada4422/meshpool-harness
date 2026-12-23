"""A program the person asked for is theirs, however they asked (swarm brief, B1). A bot, a game and "something that
writes my letters" were moved to .meshpool/work after one try run, because no word like "script" was in the request."""
import pytest

from meshpool_harness.agent import programs as P
from meshpool_harness.agent import tidy as TD
from meshpool_harness.agent import worksteps as WS

pytestmark = pytest.mark.fast

WANTS = [
    "Build me a Telegram bot that answers questions about my shop", "Make a snake game I can play on my laptop",
    "Make me a tool that turns my sales CSV files into charts", "I need something that writes my client letters for me every month",
    "I need something that merges PDFs whenever I drop them in a folder", "I'm looking for a small app to track my water intake",
    "Make a deck about tea and a snake game for the kids", "Could you turn this into an app?", "Snake game please",
    "Write my client letters for me every month", "Make my monthly report build itself", "Give me a way to rename all my photos",
    "I'd like a chatbot for my website", "I'm tired of typing invoices by hand", "Can I get a little utility which resizes pictures",
    "A Discord bot. It should greet new members.", "Build me an inventory system", "Make a loan calculator",
    "Sort my downloads automatically", "Every Monday, send my team the numbers",
    "I want my invoices to file themselves", "Set up a whatsapp auto-reply", "Build me a personal expense tracker I can run on Windows",
    "I want to be able to type a name and get a certificate", "Help me stop renaming photos one by one", "Code me a pong clone",
    "كل ما يوصلني ملف من البنك أبيه يتحول إكسل", "صمم لعبة إكس أو", "أحتاج شيئًا يرسل التقرير يوميًا",
    "اعمل لي أداة تكتب خطابات العملاء كل شهر", "اعمل لي لعبة الثعبان", "أريد بوت يرد على أسئلة العملاء", "محتاج حاجة تكتبلي الخطابات",
    "أبي شي يحول الفواتير إلى إكسل", "ابني تطبيقًا لمتابعة المصاريف", "رتب ملفاتي تلقائيًا", "جهز لي تقرير المبيعات كل أسبوع",
]
NO_PROGRAM = [
    "Make a deck about our app", "Make a pitch deck for my game", "Create an app pitch deck for investors",
    "We launched an app last year. Make a deck about it", "Write a memo on software costs", "Make a budget workbook with a column for every month",
    "Write a letter to the bot company", "Make a deck to pitch my app to a bank", "I run a game studio. Write a letter to our landlord",
    "Make a sell-side presentation (PowerPoint) about this model: whether Ferrari should acquire Pirelli or not and if there are other "
    "alternative options. Use CI capital colors", "Write a separate letter for each client on my list", "Compare the three tools in a table",
    "Prepare a budget for the new website and app", "Write a proposal to build an app for the ministry", "Write a user guide for the tool",
    "Make a training program for new staff in Word", "Write a report on the best project management tools", "Draft a contract with the app developer",
    "Make a report of the app downloads per month", "اعمل عرض تقديمي عن تطبيقنا", "اكتب تقرير عن لعبة جديدة", "جهز لي تقرير المبيعات",
    "اعمل جدول بالمبيعات في كل شهر",
]


@pytest.mark.parametrize("ask", WANTS)
def test_a_request_for_something_that_runs(ask):
    assert P.wanted([ask], "Done.")


@pytest.mark.parametrize("ask", NO_PROGRAM)
def test_a_request_for_a_document_is_not_one(ask):
    assert P.wanted([ask], "Done.") == "" and P.wanted([ask], "Both decks are ready. Start with Board.pptx.") == ""


@pytest.mark.parametrize("reply", ["It is ready. Run it at the start of each month.", "I tried it once and the sample looks right.",
                                   "I left the Python script next to it.", "Use the arrow keys to steer.", "الأداة جاهزة.",
                                   "شغّلها أول كل شهر.", "جربتها مرة وطلعت صحيحة."])
def test_a_reply_that_hands_over_something_to_run(reply):
    assert P.wanted(["Take the invoices off my plate"], reply)


def test_the_app_the_deck_is_about_is_not_one():
    assert P.wanted(["Make a deck about our app"], "The deck is ready. The app has 40,000 users.") == ""


def _moved(root, ask, files, ran, reply, typed=()):
    before = TD.snapshot(root)
    for n, text in files.items():
        (root / n).parent.mkdir(parents=True, exist_ok=True)
        (root / n).write_text(text)
    steps = WS.Steps(reply, [f"python3 {s}" for s in ran], list(typed))
    return {p.relative_to(root).as_posix() for p in TD.strays(root, before, [ask], 0.0, steps)}


@pytest.mark.parametrize("ask, files, ran, reply", [
    (WANTS[0], {"README.md": "Start the bot from a terminal.", "requirements.txt": "requests", "bot.py": "print('ok')"}, ["bot.py"],
     "Your bot works. README.md explains how to start it."),
    (WANTS[1], {"snake.py": "save('screenshot.png')", "screenshot.png": "x"}, ["snake.py"], "The game is ready. See screenshot.png."),
    (WANTS[2], {"chart_tool.py": "savefig('chart.png')", "chart.png": "x"}, ["chart_tool.py"], "Ready. chart.png is an example."),
    (WANTS[3], {"letters.py": "save('Sample letter.docx')", "Sample letter.docx": "x"}, ["letters.py"], "Ready: see Sample letter.docx."),
    ("اعمل لي أداة تكتب خطابات العملاء كل شهر", {"letters.py": "save('Sample letter.docx')", "Sample letter.docx": "x"}, ["letters.py"], "جاهزة."),
    ("Take the invoices off my plate", {"inv.py": "save('Invoice 1.docx')", "Invoice 1.docx": "x"}, ["inv.py"],
     "All set. I tried it on March: Invoice 1.docx."),
    ("Take the invoices off my plate", {"inv.py": "save('Invoice 1.docx')", "Invoice 1.docx": "x"}, ["inv.py"], "All set."),
    ("make tetris", {"tetris.py": "save('screenshot.png')", "screenshot.png": "x"}, ["tetris.py"], "Done: see screenshot.png."),
    ("I need certificates for whoever I type in", {"cert.py": "save('Ali.pdf')", "Ali.pdf": "x"}, ["cert.py"], "Ready. Ali.pdf is a sample."),
])
def test_the_program_stays_after_one_try(tmp_path, ask, files, ran, reply):
    assert _moved(tmp_path, ask, files, ran, reply) == set()


HEAP = {f"s{i}.py": f"open('d{i}.csv', 'w'); open('o{i}.json', 'w')" for i in range(8)}
DUMPS = {f"d{i}.csv": "a" for i in range(8)} | {f"o{i}.json": "{}" for i in range(8)}


@pytest.mark.parametrize("ask, build, made, reply", [
    ("Write a separate letter for each client on my list", "save(f'{c}.docx')", ["Acme.docx", "Beta.docx", "Gamma.docx"],
     "All three letters are ready, for example Acme.docx."),
    ("Make a deck for the board and one for staff", "save('Board.pptx'); save('Staff.pptx')", ["Board.pptx", "Staff.pptx"], "Start with Board.pptx."),
    ("Make a deck and also export it so I can read it on my phone", "save('Tea.pptx'); save('Tea.pdf')", ["Tea.pptx", "Tea.pdf"], "Tea.pptx is ready."),
    ("Make a deck about tea and give me the numbers behind it", "open('d0.csv'); save('Tea.pptx'); save('tea_numbers.csv')",
     ["Tea.pptx", "tea_numbers.csv"], "Tea.pptx is ready."),
])
def test_after_a_heap_of_helpers_every_result_stays_and_the_dumps_go(tmp_path, ask, build, made, reply):
    files = {**HEAP, **DUMPS, "b.py": build, **{m: "x" for m in made}}
    assert _moved(tmp_path, ask, files, [*HEAP, "b.py"], reply) == set(files) - set(made)


def test_a_second_file_from_its_own_script_stays_when_the_reply_or_the_request_speaks_of_it(tmp_path):
    files = {**HEAP, **DUMPS, "n.py": "save('tea_numbers.csv')", "m.py": "save('scenarios.xlsx')", "b.py": "save('Tea.pptx')",
             "tea_numbers.csv": "1", "scenarios.xlsx": "1", "Tea.pptx": "x"}
    ran = [*HEAP, "n.py", "m.py", "b.py"]
    for n, (ask, reply, kept) in enumerate([
            ("Make a deck about tea", "Tea.pptx is ready. The numbers are in a separate file next to it.", {"tea_numbers.csv", "scenarios.xlsx"}),
            ("Make a deck about tea and give me the numbers behind it", "Tea.pptx is ready.", {"tea_numbers.csv", "scenarios.xlsx"}),
            ("Make a deck about tea", "Tea.pptx is ready and the workbook has three scenarios.", {"scenarios.xlsx"}),
            ("Make a deck about tea", "Tea.pptx is ready.", set())]):
        root = tmp_path / str(n)
        root.mkdir()
        assert _moved(root, ask, files, ran, reply) == set(files) - {"Tea.pptx"} - kept, (ask, reply)


def test_in_a_heap_the_script_the_reply_hands_over_is_the_one_that_made_the_result(tmp_path):
    files = {**HEAP, **DUMPS, "b.py": "save('Budget.xlsx')", "Budget.xlsx": "x"}
    got = _moved(tmp_path, "Make me a budget workbook", files, [*HEAP, "b.py"], "Budget.xlsx is ready. I left the Python script next to it.")
    assert "b.py" not in got and set(HEAP) <= got


@pytest.mark.parametrize("reply", ["أنشأت Report.docx وreport_tool.py لتشغيله.", "جاهز: Report.docx، ويمكنك التعديل بـreport_tool.py لاحقا.",
                                   "Report.docx والـreport_tool.py", "Report.docxとreport_tool.pyを保存しました。", "Report.docx, [made here](./report%5Ftool.py)",
                                   "Report.docx came from report_tool"])
def test_a_name_joined_to_the_word_before_it_is_named(tmp_path, reply):
    files = {"report_tool.py": "save('Report.docx')", "Report.docx": "x"}
    assert _moved(tmp_path, "جهز لي تقرير المبيعات", files, ["report_tool.py"], reply) == set()


def test_names_begin_and_end_where_they_should():
    for text, name, there in [("وتقرير.docx", "تقرير.docx", True), ("والتقرير.docx", "تقرير.docx", True), ("مستقرير.docx", "تقرير.docx", False),
                              ("data.py", "a.py", False), ("my-a.py", "a.py", False), ("a.py.bak", "a.py", False), ("see a.py.", "a.py", True)]:
        assert WS.says(text, name) is there, text


def test_the_build_script_leaves_a_new_folder_made_only_for_the_deck(tmp_path):
    files = {"tea_deck/build_deck.py": "save('Tea.pptx')", "tea_deck/Tea.pptx": "x"}
    ask = "Make a small deck about tea\n\n\u200b[meshpool] A way to build it: write a script, never an app."      # a note for the model
    assert _moved(tmp_path, ask, files, ["tea_deck/build_deck.py"], "It is in tea_deck: Tea.pptx.") == {"tea_deck/build_deck.py"}
