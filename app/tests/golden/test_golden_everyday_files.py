"""Whatever a chat makes for the person stays where they can see it and gets a card (swarm brief, B1 and B2). The real
chat loop with a scripted model: what is left in the folder, and what the "files" event says.

Everything stays where it was made. The steps on the way are folded into one row (the event's "working"), and only a big
heap of them moves to .meshpool/work, with a way back. A multi-file result gets one card for its
folder: a row of the "files" event that lists its files as {"files": [paths relative to the chat's folder], "main": ...}.
"""
import json
import sys

import pytest

from tests.golden import conftest as GC
from tests.golden.harness import run_flow, transcript
from tests.golden.replay import Say, run

OFFICE = "import zipfile,sys\nfor n in sys.argv[1:]: zipfile.ZipFile(n,'w').writestr('[Content_Types].xml','<Types/>')\n"


@pytest.fixture(autouse=True)
def _replay_is_this_computer(monkeypatch):
    # the replay model's made-up name is this computer (conftest.model): never through a proxy, a blocked one included
    for k in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(k, f"127.0.0.1,localhost,::1,{GC.REMOTE_NAME}")


def office(*names):
    """A shell step that saves small files that open as Office files."""
    q = " ".join(f"'{n}'" for n in names)
    return f"python3 - {q} <<'PY'\n{OFFICE}PY"


def rows(out):
    return [f for e in out.s.events if e.get("type") == "files" for f in e.get("files") or []]


def covered(out) -> set:
    """The files a card stands for: its own path, or every file of a folder card."""
    got = set()
    for r in rows(out):
        got.add(r.get("path"))
        got |= {m.get("path") if isinstance(m, dict) else str(m) for m in r.get("files") or []}
    return got


def seen(out) -> set:
    return {p.relative_to(out.proj).as_posix() for p in out.files()}


def working(out) -> dict:
    """The row under the cards: {"files": the steps on the way, "put": those that were put away, "away": where}."""
    return next((e["working"] for e in reversed(out.s.events) if e.get("type") == "files" and e.get("working")), {"files": [], "put": [], "away": ""})


def nothing_lost(out):
    """Every file the turn made is on a card or in the row, and is there."""
    w = working(out)
    assert seen(out) - covered(out) - set(w["files"]) - {"model.xlsx", "Pirelli and Ferrari Model.xlsx"} == set(), transcript(out)
    for f in w["files"]:
        assert (out.proj / (f".meshpool/work/{w['away']}/{f}" if f in w["put"] else f)).is_file(), f


def gets(out, *names):
    """Every one of these is in the folder and has a card, and the app does not say it is missing."""
    nothing_lost(out)
    want = set(names)
    lost, quiet = want - seen(out), want - covered(out)
    said = [m for e in out.s.events if e.get("type") == "files" for m in (e.get("missing") or []) + (e.get("broken") or [])]
    assert (lost, quiet, said) == (set(), set(), []), f"hidden {lost}, no card {quiet}, called missing {said}\n{transcript(out)}"


def cowork(proj, replay, ask):
    return run_flow(proj, replay, ask, timeout=90, kind="cowork", harness="meshpool-work", mode="bypass")


SITE = ("echo '<link rel=stylesheet href=style.css><img src=logo.svg><script src=app.js></script>' > index.html; "
        "echo 'b{}' > style.css; echo 'x=1' > app.js; echo '<svg xmlns=\"http://www.w3.org/2000/svg\"/>' > logo.svg")

# (what the person writes, how the model makes it, its reply, what must be there)
KEPT = {
    "zip of two": ("Bundle the deck and the Excel model together so I can email them",
                   office("deck.pptx", "model.xlsx", "bundle.zip"), "Done.", ["deck.pptx", "model.xlsx", "bundle.zip"]),
    "tar.gz": ("Pack the notes so I can send them", "echo hi > notes.txt; tar czf notes.tar.gz notes.txt", "Done.",
               ["notes.tar.gz"]),
    "app": ("Build me a simple calculator app", SITE, "Done.", ["index.html", "style.css", "app.js", "logo.svg"]),
    "site in a folder": ("Build a landing page for my bakery", f"mkdir site; cd site; {SITE}", "Your site is in the site folder.",
                         ["site/index.html", "site/style.css", "site/app.js", "site/logo.svg"]),
    "extension": ("Write me a chrome extension that blocks ads",
                  "echo '{\"background\":{\"service_worker\":\"background.js\"}}' > manifest.json; echo 'x=1' > background.js; "
                  "echo '<p>on</p>' > popup.html", "Done.", ["manifest.json", "background.js", "popup.html"]),
    "deck and pdf": ("Make a deck and also export it so I can read it on my phone",
                     office("deck.pptx") + "\nprintf '%%PDF-1.4 x' > deck.pdf", "Done.", ["deck.pptx", "deck.pdf"]),
    "deck and notes": ("Make a deck and give me the speaker notes separately",
                       office("deck.pptx") + "\necho hi > speaker-notes.txt", "Done.", ["deck.pptx", "speaker-notes.txt"]),
    "two versions": ("Write a letter, before and after versions", office("letter before.docx", "letter after.docx"),
                     "Done.", ["letter before.docx", "letter after.docx"]),
    "drafts": ("Write the letter twice, a formal v1 and a warm v2", office("Letter v1.docx", "Letter v2.docx"),
               "Done.", ["Letter v1.docx", "Letter v2.docx"]),
    "invite": ("Create a calendar invite for Monday 3pm", "printf 'BEGIN:VCALENDAR\\nEND:VCALENDAR\\n' > invite.ics", "Done.",
               ["invite.ics"]),
    "script": ("Automate renaming my invoices every month", "echo 'print(1)' > rename_invoices.py", "Done.",
               ["rename_invoices.py"]),
    "no extension": ("Make a Dockerfile and config for this service", "echo 'FROM x' > Dockerfile; echo 'a: 1' > config.yaml",
                     "Done.", ["Dockerfile", "config.yaml"]),
    # an empty file beside the others is normal in a package: never "I could not find a usable file for: __init__.py"
    "package": ("Set up a small package that converts currencies", "mkdir fx; touch fx/__init__.py; echo 'x=1' > fx/main.py", "Done.",
                ["fx/main.py"]),
    # the words the app looks for are English
    "arabic app": ("اعمل لي آلة حاسبة بسيطة تعمل في المتصفح", SITE, "تم.", ["index.html", "style.css", "app.js", "logo.svg"]),
    "arabic deck and pdf": ("اعمل عرض تقديمي عن الشاي ونسخة أقرأها على الموبايل",
                            office("tea.pptx") + "\nprintf '%%PDF-1.4 x' > tea.pdf", "تم.", ["tea.pptx", "tea.pdf"]),
}


@pytest.mark.parametrize("case", KEPT)
def test_what_was_made_stays_and_has_a_card(proj, model, case):
    ask, make, reply, want = KEPT[case]
    gets(cowork(proj, model(run(make), Say(reply)), ask), *want)


def test_a_file_the_reply_names_is_never_moved_and_called_missing(proj, model):
    """The app hid the PDF, then told the person that it "does not exist" and to ask for it again."""
    make = office("Tea.pptx") + "\nprintf '%%PDF-1.4 x' > Tea.pdf; echo a,b > figures.csv"
    out = cowork(proj, model(run(make), Say("I saved Tea.pptx, Tea.pdf and figures.csv.")), "Make a deck about tea")
    gets(out, "Tea.pptx", "Tea.pdf", "figures.csv")


def test_a_website_is_one_folder_card_with_its_main_page(proj, model):
    out = cowork(proj, model(run(f"mkdir site; cd site; {SITE}"), Say("Done.")), "Build a landing page for my bakery")
    folder = [r for r in rows(out) if r.get("files")]
    assert len(folder) == 1 and len(rows(out)) == 1, rows(out)
    assert str(folder[0].get("main") or "").endswith("index.html"), folder


def test_the_file_a_helper_script_made_has_the_card_and_the_script_is_in_the_row(proj, model):
    steps = [run(f"cat > build_book.py <<'PY'\n{OFFICE}PY"), run("python3 build_book.py Budget.xlsx"), Say("Done.")]
    out = cowork(proj, model(*steps), "Make me a budget workbook")
    gets(out, "Budget.xlsx")
    assert covered(out) == {"Budget.xlsx"} and seen(out) == {"Budget.xlsx", "build_book.py"}
    assert working(out) == {"files": ["build_book.py"], "away": "", "put": []}


def script(name, body):
    d, _, n = name.rpartition("/")
    return run(f"cat > {name} <<'PY'\n{body}\nPY\ncd {d or '.'} && python3 {n}")


@pytest.mark.parametrize("ask, reply, name, makes", [
    ("Build me a Telegram bot that answers questions about my shop", "Your bot works.", "bot.py", "log.txt"),
    ("Make a snake game I can play on my laptop", "The game is ready. Use the arrow keys to steer.", "snake.py", "screenshot.png"),
    ("اعمل لي أداة تكتب خطابات العملاء كل شهر", "الأداة جاهزة.", "letters.py", "Sample.docx"),
    ("Write a parser for my bank statements that gives me Excel", "The parser is ready. Statement.xlsx is from December.", "bank_parser.py", "Statement.xlsx"),
    ("اكتب دالة تحسب الضريبة على الفواتير", "الدالة جاهزة، وVAT.xlsx يوضح النتيجة.", "vat.py", "VAT.xlsx"),
    ("جهز لي تقرير المبيعات", "أنشأت Report.docx وreport_tool.py لتشغيله.", "report_tool.py", "Report.docx"),
])
def test_a_program_that_was_asked_for_or_named_stays_after_a_try_run(proj, model, ask, reply, name, makes):
    out = cowork(proj, model(script(name, f"{OFFICE}zipfile.ZipFile('{makes}','w').writestr('[Content_Types].xml','<Types/>')"), Say(reply)), ask)
    gets(out, name)
    assert makes in seen(out)


def test_every_letter_stays_after_a_heap_of_helpers(proj, model):
    steps = [script(f"s{i}.py", f"open('d{i}.csv', 'w').write('a,b')") for i in range(6)]
    names = ["Acme.docx", "Beta.docx", "Gamma.docx"]
    steps.append(script("b.py", f"{OFFICE}for n in {names}: zipfile.ZipFile(n,'w').writestr('[Content_Types].xml','<Types/>')"))
    out = cowork(proj, model(*steps, Say("All three letters are ready, for example Acme.docx.")), "Write a separate letter for each client on my list")
    gets(out, *names)
    assert covered(out) == set(names) and seen(out) == set(names) and len(working(out)["put"]) == 13


def save(name):
    return f"{OFFICE}zipfile.ZipFile('{name}','w').writestr('[Content_Types].xml','<Types/>')"


@pytest.mark.parametrize("ask, side, reply", [
    ("Make a deck about tea and a calendar invite for the meeting", "invite.ics", "Tea.pptx is ready, and the invite is for Monday at 3 pm."),
    ("اعمل عرض عن الشاي وملصق للمحل", "poster.png", "العرض جاهز في Tea.pptx، والملصق مقاس A3."),
])
def test_a_second_thing_asked_for_stays_after_a_heap_of_helpers(proj, model, ask, side, reply):
    steps = [script(f"s{i}.py", f"open('d{i}.csv', 'w').write('a,b')") for i in range(6)]
    out = cowork(proj, model(*steps, script("side.py", save(side)), script("b.py", save("Tea.pptx")), Say(reply)), ask)
    gets(out, "Tea.pptx", side)
    assert covered(out) == {"Tea.pptx", side} == seen(out)


def test_a_heap_run_with_the_full_path_of_python_ends_tidy(proj, model):
    steps = [run(f"cat > s{i}.py <<'PY'\nopen('d{i}.csv','w').write('a')\nPY\n{sys.executable} s{i}.py") for i in range(7)]
    steps.append(run(f"cat > b.py <<'PY'\n{save('Deal.pptx')}\nPY\n{sys.executable} b.py"))
    out = cowork(proj, model(*steps, Say("The deck is ready: Deal.pptx.")), "Make a sell-side presentation (PowerPoint) about this model")
    assert seen(out) == {"Deal.pptx"} == covered(out)


def test_a_deck_in_a_new_folder_has_its_own_card(proj, model):
    make = script("tea_deck/build_deck.py", f"{OFFICE}zipfile.ZipFile('Tea.pptx','w').writestr('[Content_Types].xml','<Types/>')")
    out = cowork(proj, model(run("mkdir tea_deck"), make, Say("The deck is ready: Tea.pptx.")), "Make a small deck about tea")
    assert [(r["path"], r.get("files")) for r in rows(out)] == [("tea_deck/Tea.pptx", None)], rows(out)
    assert working(out)["files"] == ["tea_deck/build_deck.py"] and "tea_deck/build_deck.py" in seen(out)


FERRARI = ("Make a sell-side or M&A presentation (PowerPoint) about this model: whether Ferrari should acquire Pirelli "
           "or not and if there are other alternative options. Use CI capital colors")


def ferrari(proj, model, inline=False, reply="The deck is ready: Ferrari Pirelli.pptx."):
    """One PowerPoint asked for: about 70 scripts, JSON batches, CSV dumps and working copies on the way to it. `inline`: the
    same with code piped into Python, which leaves no script behind."""
    (proj / "Pirelli and Ferrari Model.xlsx").write_bytes(b"the user's own")
    steps = []
    for i in range(12):
        body = (f"import json\njson.dump([{i}], open('ops{i}.json', 'w'))\njson.dump({{}}, open('names{i}.json', 'w'))\n"
                f"open('dump{i}.csv', 'w').write('a,b')\nopen('run{i}.log', 'w').write('ok')\n")
        steps.append(run(f"python3 - <<'PY'\n{body}PY" if inline else f"cat > diag_{i}.py <<'PY'\n{body}PY\npython3 diag_{i}.py"))
    steps.append(run(f"cat > sweep.py <<'PY'\n{OFFICE}PY\npython3 sweep.py sweep1.xlsx"))
    steps.append(run(f"cat > build_deck.py <<'PY'\n{OFFICE}PY\npython3 build_deck.py 'Ferrari Pirelli.pptx'"))
    return cowork(proj, model(*steps, Say(reply)), FERRARI)


@pytest.mark.parametrize("reply", ["The deck is ready: Ferrari Pirelli.pptx.", "The deck is ready. It advises against the deal."])
@pytest.mark.parametrize("inline", [False, True])
def test_the_ferrari_chat_still_ends_tidy(proj, model, inline, reply):
    out = ferrari(proj, model, inline, reply)
    # a workbook is never put away on a guess: the copy has a card
    assert covered(out) == {"Ferrari Pirelli.pptx", "sweep1.xlsx"}, transcript(out)
    assert seen(out) == covered(out) | {"Pirelli and Ferrari Model.xlsx"}
    w = working(out)
    assert len(w["files"]) == len(w["put"]) == (50 if inline else 62)
    nothing_lost(out)
    said = [e for e in out.s.events if e.get("put_away")]
    assert len(said) == 1 and said[0]["text"].startswith(f"{len(w['put'])} working files were put away in .meshpool/work/{w['away']}: ")


def test_put_back_returns_every_working_file_to_its_place_after_a_restart_too(proj, model):
    out = ferrari(proj, model)
    w = working(out)
    from meshpool_harness.ui import agent_api as A
    s = A.Session(resume_id=out.s.id)                         # the app was closed and opened again
    s.put_back(w["away"])
    assert {p.name for p in proj.rglob("*") if p.is_file() and ".meshpool" not in p.parts} >= set(w["put"])
    assert not (proj / ".meshpool" / "work" / w["away"]).exists()
    ev = [e for e in s.events if e.get("type") == "put_back"][-1]
    assert (ev["away"], sorted(ev["back"]), ev["stay"]) == (w["away"], w["put"], [])


@pytest.mark.parametrize("state", ["put away", "put back"])
def test_undo_takes_the_turn_back_in_both_states(proj, model, state):
    out = ferrari(proj, model)
    if state == "put back":
        out.s.put_back(working(out)["away"])
    plan = out.s.cp.revert_to_before(1, dry=True)
    assert {"diag_0.py", "Ferrari Pirelli.pptx"} <= {str(p) for p in plan["delete"]}, plan
    assert seen(out) >= {"Ferrari Pirelli.pptx"}                                         # asking changed nothing
    out.s.revert(1)
    assert seen(out) == {"Pirelli and Ferrari Model.xlsx"}
    assert not [p for p in (proj / ".meshpool" / "work").rglob("*") if p.is_file()]


def test_ten_working_files_or_fewer_stay_where_they_are(proj, model):
    steps = [script(f"s{i}.py", f"open('d{i}.csv', 'w').write('a,b')") for i in range(3)]
    out = cowork(proj, model(*steps, script("mk.py", "import json; json.dump({}, open('m.json','w'))"),
                             script("b.py", f"open('m.json').read()\n{save('Deal.pptx')}"), Say("The deck is ready: Deal.pptx.")), "Make a deck")
    w = working(out)
    assert w["put"] == [] and w["away"] == "" and not (proj / ".meshpool" / "work").exists()
    assert set(w["files"]) <= seen(out) and {"s0.py", "mk.py", "m.json", "b.py"} <= set(w["files"])


def test_sixty_certificates_are_all_counted(proj, model):
    body = f"{OFFICE}for i in range(1,61): zipfile.ZipFile(f'Certificate {{i:02d}}.docx','w').writestr('[Content_Types].xml','<Types/>')"
    out = cowork(proj, model(script("b.py", body), Say("All 60 certificates are ready, one per student.")), "Make a certificate for each student")
    gets(out, *[f"Certificate {i:02d}.docx" for i in range(1, 61)])


@pytest.mark.parametrize("ask, name, makes, reply", [
    ("Build me an expense tracker", "tracker.py", "Expenses.xlsx", "Your expense tracker is ready. It asks for each expense and saves everything in Expenses.xlsx."),
    ("Build an invoice template that asks me for the client's name", "invoice.py", "Invoice.docx", "The template is ready. Invoice.docx shows the result for Acme."),
    ("اعمل اختبار لطلابي يحفظ درجاتهم", "quiz.py", "Scores.xlsx", "الاختبار جاهز، والدرجات في Scores.xlsx."),
])
def test_a_program_that_waits_for_a_person_has_a_card(proj, model, ask, name, makes, reply):
    step = run(f"cat > {name} <<'PY'\nn=input('Name? ')\n{save(makes)}\nPY\nprintf 'Lunch\\n' | python3 {name}")
    gets(cowork(proj, model(step, Say(reply)), ask), name, makes)


@pytest.mark.parametrize("ask, names, reply", [
    ("Make a deck and the transcripts of the three interviews", ["interview1.txt", "interview2.txt", "interview3.txt"], "Main.docx is ready, and the three transcripts are next to it."),
    ("Write a report and split the email list for Mailchimp", ["part1.csv", "part2.csv", "part3.csv", "part4.csv"], "Main.docx is ready, and the email list is in four parts."),
    ("Make a report and the import files for Shopify", ["products_1.csv", "products_2.csv"], "Main.docx is ready. The import files go into Shopify."),
    ("اعمل تقرير وقسم القائمة على دفعات", ["batch1.csv", "batch2.csv", "batch3.csv"], "التقرير جاهز في Main.docx، والقائمة مقسمة على ثلاث دفعات."),
])
def test_the_parts_of_a_list_have_cards_after_a_heap_of_helpers(proj, model, ask, names, reply):
    steps = [script(f"s{i}.py", f"open('d{i}.csv', 'w').write('a,b')") for i in range(6)]
    side = script("side.py", "\n".join(f"open('{n}','w').write('x')" for n in names))
    gets(cowork(proj, model(*steps, side, script("b.py", save("Main.docx")), Say(reply)), ask), "Main.docx", *names)
