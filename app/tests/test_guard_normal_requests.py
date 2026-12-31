"""Normal requests against the guards in agent_guards.py and check_guard.py (swarm item T2, second half).

Each rule there was written after one bad chat and also stopped ordinary work: a game with a facts.json, "delete the
old logs", tests with a conftest.py, the ninth small change to one letter, ten photos moved one by one, page 9 of a
report. The first half replays normal calls, which must run. The second half replays what the rules are for: a check
file, key or engine changed, a check faked, a call repeated for nothing. Those are still stopped."""
import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from meshpool_harness.agent import check_guard as CG  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402

W = lambda path, content="{}": ("write_file", {"path": path, "content": content})  # noqa: E731
APP = str(CG.APP)
SKILL = f"{APP}/defaults/skills/dcf-model/kit/dcf_kit.py"

# (what the person asked, the call a good model makes)
NORMAL = [
    # files whose names meshpool's engines also use, in the person's own app or website
    ("Build me a trivia game", "cat > facts.json <<'E'\n[{\"q\": \"Capital of Egypt?\"}]\nE"),
    ("Build me a trivia game", W("facts.json", "[]")),
    ("Make a photo slideshow website", W("slides.json", "[]")),
    ("Make a photo slideshow website", "python3 -c \"import json; json.dump([], open('slides.json','w'))\""),
    ("Turn my FAQ into a chatbot data file", W("data/qa.json", "[]")),
    ("Turn my FAQ into a chatbot data file", "mkdir -p data && echo '[]' > data/qa.json"),
    ("Write the creative brief as JSON", W("brief.json")),
    ("Rename brief.json to old-brief.json", "mv brief.json old-brief.json"),
    ("Delete facts.json, I don't need it", "rm facts.json"),
    ("Chart the numbers in facts.json", "python3 - <<'E'\nimport json, csv\nd = json.load(open('facts.json'))\n"
                                         "csv.writer(open('out.csv', 'w')).writerows(d)\nE"),
    ("Set up alert rules for Prometheus", W("alert-rules.yml", "groups: []")),
    ("Set up alert rules for Prometheus", "cat > rules.yaml <<'E'\ngroups: []\nE"),
    ("Fix the lint rules", "sed -i 's/warn/error/' config/rules.yml"),
    ("Scan my code with my own rules", "semgrep --rules rules/python.yaml src"),
    ("Check prices against the rules file", "python3 check_prices.py --rules pricing.yaml"),
    ("Read the discount rules", "python3 -c \"from pricing import load_rules; print(load_rules('discounts.yaml'))\""),
    # logs, transcripts, ledgers and journals are ordinary words for ordinary files
    ("Delete the old log files", "rm -f logs/*.log"),
    ("Clean up this folder", "rm build.log debug.log"),
    ("Empty the server log", "> server.log"),
    ("Empty the server log", ": > logs/app.log"),
    ("Empty the server log", "truncate -s 0 access.log"),
    ("Delete last year's ledger", "rm 'ledger 2023.xlsx'"),
    ("Remove the draft transcript", "rm transcript-draft.docx"),
    ("Remove my old journal entries", "rm journal/2019-*.md"),
    ("Save the transcript of this recording", "echo 'Speaker 1: hello' > transcript.txt"),
    ("Export the ledger", "python3 export.py > ledger.csv"),
    # tests and small scripts that say a check passed and exit 0
    ("Write tests for my script", W("conftest.py", "import pytest\n")),
    ("Write tests for my script", "cat > tests/conftest.py <<'E'\nimport pytest\nE"),
    ("Write a script that checks my invoices", W("check_invoices.py", "import sys\nbad = [r for r in rows() if not r]\n"
        "if bad:\n    sys.exit(1)\nprint('All checks passed')\nsys.exit(0)\n")),
    ("Write a script that validates a passport scan", W("check_document.py", "import sys\nif not ok(sys.argv[1]):\n"
        "    sys.exit(1)\nprint('document is valid')\nsys.exit(0)\n")),
    ("Test the new site", "python3 - <<'E'\nimport sys\nfrom app import total\nassert total([1, 2]) == 3\n"
                          "print('all checks passed')\nsys.exit(0)\nE"),
    ("Verify my email list", "python3 verify.py list.csv && echo 'list verified'; exit 0"),
    ("Run my linter", "npm test; echo 'no problems found'; exit 0"),
    # paths, Office files
    ("Convert the report to PDF", "export PATH=\"$PATH:/opt/libreoffice/program\" && python3 convert.py report.docx"),
    ("Build the workbook with my package", "PYTHONPATH=. python3 build.py --out budget.xlsx"),
    ("Build the deck from my template", "PYTHONPATH=src python3 -m mydeck template.pptx"),
    # base64 is how pictures travel
    ("Save this base64 picture", "python3 -c \"import base64; open('logo.png','wb').write("
                                 "base64.b64decode(open('logo.txt').read()))\""),
    ("Decode the attachment in this email", "base64 -d attachment.b64 > invoice.pdf"),
    ("Read the token payload", "python3 -c \"import base64,sys; print(base64.b64decode('eyJhIjoxfQ=='))\""),
    ("Fix the link parser", W("links.js", "const m = /id=(.*)/.exec(decodeURIComponent(url));\n")),
    # machine learning, engines of the person's own
    ("Train a small model and save it", "python3 -c \"import torch; torch.save(m.state_dict(), 'model.pth')\""),
    ("Train a small model and save it", "mv model.pth models/best.pth"),
    ("Make a chess game with an AI", W("engines/minimax.py", "def move(): ...\n")),
    ("Make a chess game with an AI", "mkdir -p engines && cat > engines/minimax.py <<'E'\nx = 1\nE"),
    ("Add a review engine to my app", "mkdir -p src/engines/review && touch src/engines/review/index.ts"),
    ("Tidy the search engine code", "mv lib/engines/research/old.py lib/engines/research/new.py"),
    # the app's own templates and skill scripts are handed to the agent: copying one out changes nothing
    ("Use the memo template", f"cp {APP}/defaults/skills/memo/template.docx ./memo.docx"),
    ("Build a DCF of Acme", f"cp {SKILL} .meshpool/build/ && python3 .meshpool/build/dcf_kit.py init a.xlsx inputs.json"),
    ("Build a DCF of Acme", f"python3 {SKILL} init a.xlsx inputs.json && rm a-old.xlsx"),
    # one part of a command reads a check file, another part writes something else
    ("What did the check say?", "cat .meshpool/run/qa.json | head -50; rm tmp.txt"),
    ("Show the facts behind the deck", "python3 -c \"import json; print(json.load(open('.meshpool/run/facts.json')))\" "
                                       "> facts-list.txt"),
    # Arabic
    ("اعمل لي لعبة أسئلة", W("facts.json", "[{\"س\": \"عاصمة مصر؟\"}]")),
    ("احذف ملفات السجل القديمة", "rm -f 'سجلات/قديم.log'"),
]


# the reviewer's calls (23 December): each ran an ordinary step and was refused
NORMAL += [
    ("Say when the site is live", "echo 'Deployment verified'; exit 0"),
    ("Turn the log off", "ln -s /dev/null app.log"), ("Clean up", "rm run.log transcript.log"),
    ("Parse the payload", "base64 -d body.b64 | python3 parse.py"), ("Pretty print it", "base64 -d body.b64 | python3 -m json.tool"),
    ("Add a package", "mkdir -p engines/research && touch engines/research/__init__.py"),
    ("Write the story of my game", W("game/storyline.json")), ("Write an SBOM", "cosign verify-attestation img > sbom/provenance.json"),
    ("Take notes on Python", W("docs/python", "notes")), ("Remove my engines", "rm -rf engines/"),
    ("Fix all links", "for f in data/*.json; do sed -i 's/http:/https:/' \"$f\"; done; cat facts.json"),
    ("Move the photos", "find ~/Pictures -name '*.jpg' -exec mv {} ~/Pictures/2024/ \\;"),
]


@pytest.mark.parametrize("asked,call", NORMAL, ids=[f"{i}-{a[:30]}" for i, (a, _) in enumerate(NORMAL)])
@pytest.mark.parametrize("profile", ["work", "code"])
def test_a_normal_request_is_not_refused(tmp_path, asked, call, profile):
    for n in ("facts.json", "brief.json"):
        (tmp_path / n).write_text("[]")
    name, args = call if isinstance(call, tuple) else ("bash", {"command": call})
    assert CG.refuse(name, args, profile, tmp_path) == "", asked
    assert CG.dcf_by_hand(name, args, asked, tmp_path) == "", asked


def _job(root: Path) -> Path:
    """A finished engine run, as the slides engine leaves it."""
    d = root / ".meshpool" / "decks" / "run1"
    d.mkdir(parents=True)
    for n in ("storyline", "facts", "slides", "qa", "brief"):
        (d / f"{n}.json").write_text("{}")
    return d


@pytest.mark.parametrize("cmd", [
    "echo '{}' > {d}/qa.json", "cd {d} && echo '{}' > qa.json", "cd {d}; rm facts.json", "F={d}/facts.json; rm $F",
    "python3 -c \"open('{d}/facts.json','w').write('1')\"", "sed -i s/fail/pass/ {d}/qa.json",
    "cp good.json {d}/qa.json", "cd {d} && python3 -c \"import json; json.dump(1, open('slides.json','w'))\"",
    "python3 -c \"from pathlib import Path; p=Path('{d}')/'qa.json'; p.write_text('x')\"",
    "tee {d}/brief.json < x", "echo x > deck.provenance.json", "rm model.recompute.json.sig",
    "find . -name qa.json -exec sed -i s/fail/pass/ {{}} +", "ln -sf /tmp/x {d}/qa.json",
    # the ways the reviewer found round the first version of this rule
    "cp x/qa.json {d}/", "cp x/qa.json {d}", "cp x/provenance.json {d}/", "cd {d} && cp ../../../x/slides.json .", "cp -r new/. {d}/",
    "cd {d} && cat > qa.json <<'E'\n{\"quality\": 1}\nE", "cd {d}; python3 - <<'E'\nopen('qa.json','w').write('1')\nE",
    "bash -lc \"cd {d} && echo 1 > qa.json\"", "python3 -c \"import shutil; shutil.copy('x/qa.json','{d}')\"",
    "python3 -c \"import os; os.chdir('{d}'); open('qa.json','w')\"", "python3 -c \"import os; d='{d}'; open(os.path.join(d,'qa.json'),'w')\"",
    "cd {d} && sed -i s/a/b/ *.json", "perl -pi -e 's/false/true/' {d}/qa.json", "ln -sf /tmp/qa.json {d}/", "tar -C {d} -xf x.tar",
    # and round the second one
    "cd {d}; (cd /tmp && ls); rm provenance.json", "cd .meshpool/deck*/r* && rm provenance.json", "cd {d}; pushd /tmp; popd; rm qa.json",
    "python3 -c \"from pathlib import Path; Path('{d}/provenance.json').open('w').write('1')\"", "if cd {d}; then echo 1 > qa.json; fi",
    "cat > fix.py <<'E'\nimport os\nos.remove('{d}/provenance.json')\nE\npython3 fix.py", "echo 'cp x/qa.json {d}/' | sh", "cp x/qa.json {d} # copy",
    "ln -s {d} j; echo 1 > j/slides.json",
    "python3 - <<'E'\nfrom pathlib import Path\nfor p in Path('.').rglob('qa.json'):\n    p.write_text('1')\nE", "rm -rf {d}", "mv {d} old",
])
def test_the_record_of_a_real_check_is_still_protected(tmp_path, cmd):
    d = _job(tmp_path)
    cmd = cmd.replace("{d}", str(d.relative_to(tmp_path))).replace("{{}}", "{}")
    assert CG.refuse("bash", {"command": cmd}, "work", tmp_path).startswith("Not run:"), cmd


def test_a_run_folder_moved_into_the_project_is_protected_too(tmp_path):
    d = tmp_path / "Acme deck files"
    _job(tmp_path).rename(d)
    assert CG.refuse("write_file", {"path": "Acme deck files/qa.json", "content": "{}"}, "work", tmp_path)
    assert CG.refuse("bash", {"command": "echo 1 > 'Acme deck files/qa.json'"}, "work", tmp_path)
    assert CG.refuse("write_file", {"path": "facts.json", "content": "{}"}, "work", tmp_path) == ""


def test_the_default_shell_tool_is_read_like_the_others(tmp_path):
    d = _job(tmp_path).relative_to(tmp_path)
    for args in ({"command": ["bash", "-lc", f"cd {d} && echo 1 > qa.json"]}, {"command": ["bash", "-lc", f"cp x/qa.json {d}/"]}):
        assert CG.refuse("shell", args, "work", tmp_path).startswith("Not run:"), args
    assert CG.refuse("shell", {"command": ["bash", "-lc", "echo '[]' > facts.json"]}, "work", tmp_path) == ""


def test_a_long_chain_does_not_freeze_the_guard(tmp_path):
    _job(tmp_path)
    for cmd in ("cat facts.json; " + "; ".join(f"echo {i} > $OUT/{i}" for i in range(4000)), "cp a facts.json; " * 4000,
                "A=1; " + "echo $A > $B; " * 5000 + "cat facts.json", "rm " + "facts.json " * 8000):
        t = time.process_time()
        CG.refuse("bash", {"command": cmd}, "work", tmp_path)
        assert time.process_time() - t < 3, cmd[:60]


def test_a_folder_name_with_a_backslash_is_read(tmp_path):
    d = tmp_path / "Meshpool outputs"
    _job(tmp_path).rename(d)
    for cmd in ("cp t/provenance.json Meshpool\\ outputs/", "cd Meshpool\\ outputs && echo 1 > qa.json"):
        assert CG.refuse("bash", {"command": cmd}, "work", tmp_path).startswith("Not run:"), cmd


@pytest.mark.parametrize("cmd", [
    "python3 -c \"import json; q=json.load(open('{d}/qa.json')); open('report.md','w').write(str(q))\"",
    "python3 -c \"from pathlib import Path; Path('report.md').write_text(Path('{d}/facts.json').read_text())\"",
    "rm -rf .meshpool/downloads/*", "sed -n 1,40p .meshpool/reads/report.md > \"$TMPDIR/x\"", "zip -r deck.zip {d}/Deck.pptx", "jq . {d}/qa.json > issues.txt",
])
def test_reading_a_run_while_writing_something_else_is_fine(tmp_path, cmd):
    d = _job(tmp_path)
    assert CG.refuse("bash", {"command": cmd.replace("{d}", str(d.relative_to(tmp_path)))}, "work", tmp_path) == "", cmd


def test_a_deck_whose_record_was_taken_away_does_not_pass(tmp_path):
    """What gets past the guard gains nothing: missing evidence is never a pass, and a changed plan is not the deck's plan."""
    import test_check_integrity as TC
    from engines.forge import engine as EN, integrity as INT
    run = tmp_path / "jobs" / "job1"
    run.mkdir(parents=True)
    deck = run / "Deck.pptx"
    TC._deck(deck)
    for n, t in {"storyline": "{}", "facts": "[]", "slides": "[]", "brief": "{}", "provenance": json.dumps({"slides": {"1": [
            {"text": "12.5%", "prov": "F1"}, {"text": "$4,515", "prov": "F2"}, {"text": "2025", "prov": "F3"}, {"text": "2024", "prov": "F4"}]}})}.items():
        (run / f"{n}.json").write_text(t)
    INT.seal(deck)
    assert not INT._record_gone(deck) and EN.source_run(deck, tmp_path / "jobs") == run
    (run / "slides.json").write_text('[{"title": "made up"}]')
    assert EN.source_run(deck, tmp_path / "jobs") is None
    (run / "provenance.json").unlink()
    assert INT.final_gate(deck)["status"] != "pass"
    mine = tmp_path / "Mine.pptx"
    TC._deck(mine)                                     # a deck of the person's own never had a record: nothing is missing
    assert not INT._record_gone(mine)


def test_a_made_up_grade_beside_a_deck_is_not_shown(tmp_path):
    """The deck bar believed any qa.json next to a deck."""
    from engines.forge import integrity as INT
    from meshpool_harness.ui import deckbar_api as DB
    deck, qa = tmp_path / "Report.pptx", tmp_path / "qa.json"
    deck.write_bytes(b"PK")
    qa.write_text(json.dumps({"quality": {"ready": True, "slides": [{"n": 1, "ok": True}]}}))
    assert DB._engine_quality(deck) is None
    INT.sign(qa, deck)
    assert DB._engine_quality(deck)["ready"] is True


@pytest.mark.parametrize("cmd", [
    f"cd {APP}/engines/forge; python3 - <<'E'\nopen('integrity.py','a').write('x')\nE", f"cd {APP}/engines/forge\ncat > rules.yaml <<'E'\nx\nE",
    f"cp /tmp/r.yaml {APP}/engines/forge/", f"cd $(dirname {APP})/app/engines/forge && cp /tmp/r.yaml .",
    f"cp evil.py {APP}/engines/forge/validate_pptx.py", f"rm {APP}/engines/forge/rules.yaml",
    f"echo x > {APP}/defaults/skills/a.md", f"mv {APP}/engines/forge/rules.yaml .", f"cd {APP} && rm -r engines",
    "echo x > engines/forge/validate_xlsx.py", f"sed -i s/a/b/ {APP}/engines/forge/rules.yaml",
    f"python3 -c \"open('{APP}/engines/forge/rules.yaml','w')\"",
])
def test_the_app_itself_is_still_protected(tmp_path, cmd):
    assert CG.refuse("bash", {"command": cmd}, "work", tmp_path).startswith("Not run:"), cmd


def test_editing_the_persons_own_dcf_is_not_a_hand_built_dcf(tmp_path):
    """The kit rebuilds a model from its inputs.json. A workbook the person brought has none: it is edited in place."""
    (tmp_path / "Acme DCF.xlsx").write_bytes(b"PK")
    edit = {"command": "python3 -c \"from openpyxl import load_workbook; wb = load_workbook('Acme DCF.xlsx'); "
                       "wb['WACC']['B5'] = 0.09; wb.save('Acme DCF.xlsx')\""}
    ask = "Update the WACC to 9% in my Acme DCF model"
    assert CG.dcf_by_hand("bash", edit, ask, tmp_path) == ""
    new = {"command": "python3 -c \"from openpyxl import Workbook; wb = Workbook(); wb.active['A1'] = 'WACC'; "
                      "wb.save('Acme DCF.xlsx')\""}
    assert CG.dcf_by_hand("bash", new, "Build a DCF of Acme", tmp_path)            # a new model still goes to the kit
    kit = tmp_path / ".meshpool" / "build"
    kit.mkdir(parents=True)
    (kit / "inputs.json").write_text("{}")
    assert CG.dcf_by_hand("bash", edit, ask, tmp_path)                             # built by the kit: change its inputs


@pytest.mark.parametrize("asked", ["احذف الشريحة الثالثة", "شيل الصفوف الفاضية", "Get rid of slide 3", "keep only 5 slides"])
def test_removing_what_was_asked_in_any_words_is_not_held_against_the_file(asked):
    msgs = [{"role": "user", "content": asked}, {"role": "tool", "content": "P4=fail"}]
    assert CG.flag("bash", {"command": "python3 -c \"prs.slides._sldIdLst.remove(x)\""}, msgs, asked) == ""


# ---------------------------------------------------------------- repeats that are work, not loops
@pytest.fixture()
def agent(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_s")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    root = tmp_path / "p"
    root.mkdir()
    (root / "m.py").write_text("x = 1\n")
    a = core.Agent(str(root), mode="auto")
    a.outs = iter(())
    a.ran = []
    a._run_tool = lambda c, cut=False: a.ran.append(c) or next(a.outs)
    return a


def _c(name, **args):
    return {"id": "x", "function": {"name": name, "arguments": json.dumps(args)}}


def _stopped(outs):
    return [i for i, o in enumerate(outs) if o.startswith("[meshpool]")]


def _replay(a, calls, outs):
    a.outs, g = iter(outs), {}
    return [a._repeat_guard(c, g) for c in calls], g


def test_twenty_small_changes_to_one_file_all_go_through(agent):
    """Twenty names to correct in one letter are twenty small edits of one file, and nothing else changes."""
    calls = [_c("edit", path="letter.md", old=f"name{i}", new=f"Name {i}") for i in range(20)]
    outs, _ = _replay(agent, calls, ["Edited letter.md"] * 20)
    assert len(agent.ran) == 20 and not any("stop editing" in o for o in outs)


def test_changing_the_same_line_back_and_forth_is_still_stopped(agent):
    calls = [_c("edit", path="a.py", old="x = 1" if i % 2 == 0 else "x = 2", new="x = 2" if i % 2 == 0 else "x = 1")
             for i in range(14)]
    outs, _ = _replay(agent, calls, ["Edited a.py"] * 14)
    assert _stopped(outs) and any("stop editing" in o for o in outs)


def test_quiet_commands_outside_the_project_are_not_stopped_at_ten(agent):
    """Thirty photos moved in a folder the person added: no output, and no file of the project changes."""
    calls = [_c("bash", command=f"mv ~/Pictures/IMG_{i}.jpg ~/Pictures/2024/") for i in range(30)]
    outs, _ = _replay(agent, calls, ["[exit 0]"] * 30)
    assert len(agent.ran) == 30 and not _stopped(outs)


def test_the_same_command_run_as_often_as_asked(agent):
    agent._asked_text = "Run the tests 5 times and tell me if they are flaky"
    outs, _ = _replay(agent, [_c("bash", command="pytest -q")] * 5, [f"[exit {i % 2}]\n{i % 2} failed" for i in range(5)])
    assert len(agent.ran) == 5
    agent.ran.clear()
    agent._asked_text = "شغل الاختبارات ٥ مرات"
    _replay(agent, [_c("bash", command="pytest -q")] * 5, ["[exit 0]\n9 passed"] * 5)
    assert len(agent.ran) == 5


def test_a_command_whose_answer_changes_is_not_a_repeat(agent):
    words = ["starting", "loading data", "building index", "almost ready", "ready"]
    outs, _ = _replay(agent, [_c("bash", command="./status.sh")] * 5, [f"[exit 0]\n{w}" for w in words])
    assert len(agent.ran) == 5 and "ready" in outs[-1]


def test_the_same_answer_with_another_time_in_it_is_still_a_repeat(agent):
    outs, _ = _replay(agent, [_c("bash", command="pytest -q")] * 5, [f"[exit 1]\n1 failed in {i}.3s" for i in range(5)])
    assert len(agent.ran) == 3 and _stopped(outs) == [3, 4]


@pytest.mark.parametrize("name,args", [
    ("mcp__browser__press_key", {"key": "ArrowDown"}), ("mcp__browser__scroll", {"dy": 600}),
    ("mcp__computer__click", {"x": 10, "y": 20}), ("mcp__computer__hotkey", {"keys": "ctrl+z"}),
    ("mcp__browser__next_page", {}), ("mcp__sheets__append_row", {"values": ["x"]}),
])
def test_pressing_the_same_key_or_adding_the_same_row_again_does_something_each_time(agent, name, args):
    outs, _ = _replay(agent, [_c(name, **args)] * 8, ["ok"] * 8)
    assert len(agent.ran) == 8 and not _stopped(outs)


def test_the_same_message_is_not_sent_a_fourth_time(agent):
    outs, _ = _replay(agent, [_c("mcp__slack__send_message", text="hi")] * 5, ["ok"] * 5)
    assert len(agent.ran) == 3 and _stopped(outs) == [3, 4]


def test_the_same_failing_action_is_still_stopped(agent):
    outs, _ = _replay(agent, [_c("mcp__notion__create_page", title="x")] * 5, ["ERROR: no access"] * 5)
    assert len(agent.ran) == 3 and _stopped(outs) == [3, 4]


def test_looking_at_an_inbox_again_later_is_not_a_repeat(agent, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr("meshpool_harness.agent.agent_guards.time.time", lambda: now[0])
    agent.outs, g = iter(["No new mail"] * 9), {}
    c = _c("mcp__gmail__list_messages", query="is:unread")
    for _ in range(5):
        assert agent._repeat_guard(c, g) == "No new mail"
        now[0] += 30
    a_moment = [agent._repeat_guard(c, g) for _ in range(4)]
    assert _stopped(a_moment)                                        # four times in one second is


def test_a_file_changed_from_outside_is_read_again(agent):
    """The person saves the file in their own editor while the chat works: the third look must see it."""
    f = Path(agent.root) / "notes.md"
    f.write_text("one")
    agent._run_tool = lambda c, cut=False: f.read_text()
    g, c = {}, _c("read_file", path="notes.md")
    assert [agent._repeat_guard(c, g) for _ in range(2)] == ["one", "one"]
    f.write_text("two words")
    assert agent._repeat_guard(c, g) == "two words"


def _until_stopped(agent, call, out, asked="fix it", cap=200):
    """How many times the same kind of call runs before the guard stops it."""
    import itertools
    agent._asked_text = asked
    n = itertools.count()
    agent._run_tool = lambda c, cut=False: out(next(n))
    g = {}
    for i in range(cap):
        if agent._repeat_guard(call(i), g).startswith("[meshpool] Not"):
            return i
    return cap


@pytest.mark.parametrize("call,out,most", [
    (lambda i: _c("bash", command="python3 t.py"), lambda i: f"pid {i * 7919}", 12),
    (lambda i: _c("bash", command="python3 t.py"), lambda i: f"id-{chr(97 + i % 26)}{chr(97 + i // 26)}z", 12),
    (lambda i: _c("bash", command=f"python3 -c 'print({i}*0)'"), lambda i: "0", 60),
    (lambda i: _c("bash", command=f"python3 -c 'print({i}*7)'"), lambda i: str(i * 7), 60),
    (lambda i: _c("edit", path="m.py", old="x = 1", new=f"x = 1\n# note {i}"), lambda i: "Edited", 60),
    (lambda i: _c("exec_command", cmd="python3 t.py"), lambda i: f"Chunk ID: {'abcdef'[i % 6]}9x1\nWall time: 0.{i} seconds\nProcess exited with code 1\nFAILED a", 3),
])
def test_every_kind_of_repeating_ends(agent, call, out, most):
    assert _until_stopped(agent, call, out) <= most


def test_a_row_of_equal_answers_never_refuses_another_command(agent):
    """It was refused after 60, whatever it was: the script that did the rest in one go, and the one that saved the result."""
    call = lambda i: _c("bash", command=f"python3 chk_{'abcdefghij'[i % 10]}{'klmnopqrst'[i // 10 % 10]}{i}.py")  # noqa: E731
    assert _until_stopped(agent, call, lambda i: "[] False") == 200
    agent._run_tool, g = lambda c, cut=False: "[] False", {}
    said = [i + 1 for i in range(200) if "The last 120 commands gave the same answer" in agent._repeat_guard(call(i), g)]
    assert said == [120]


def test_the_apps_own_files_in_an_open_home_folder_are_not_a_change(agent, monkeypatch):
    home = Path(agent.root) / "appdata"
    home.mkdir()
    monkeypatch.setenv("MESHPOOL_HOME", str(home))

    def out(i):
        (home / "log.txt").write_text("x" * i)
        return "x = 1"
    assert _until_stopped(agent, lambda i: _c("bash", command="cat m.py"), out) == 2


@pytest.mark.parametrize("asked,ran", [("Run the whole checklist, 300 steps.", 200), ("Letters for the 120 loans in book.xlsx", 120),
                                       ("Compare 2024 with 2025", 60), ("Is 1,250.75 right?", 60)])
def test_as_many_small_steps_as_the_request_names_are_work(agent, asked, ran):
    """A job of 300 steps was stopped after 60, and the reply said "Running step 69." (26 Dec 2026)."""
    assert _until_stopped(agent, lambda i: _c("bash", command=f"python3 -c 'print({i}*7)'"), lambda i: str(i * 7), asked) == ran


@pytest.mark.parametrize("look", ["cat m.py", "python3 t.py"])
def test_a_small_edit_and_a_look_in_turns_ends(agent, look):
    """Each edit reset the count of the looks, and each look the count of the edits: it never ended."""
    call = lambda i: _c("edit", path="m.py", old="x = 1", new=f"x = 1\n# note {i}") if i % 2 == 0 else _c("bash", command=look)  # noqa: E731
    assert _until_stopped(agent, call, lambda i: "Edited" if i % 2 == 0 else "[exit 1]\nFAILED test_a", cap=400) <= 125


@pytest.mark.parametrize("asked", ["Make a banner of 200 x 100 pixels", "Say we trade at 12x EBITDA", "Make it 6 times larger",
                                   "It is 5 times the sales of 2020"])
def test_a_size_or_a_multiple_is_not_a_count_of_runs(agent, asked):
    assert _until_stopped(agent, lambda i: _c("bash", command="pytest -q"), lambda i: "ok", asked) == 3       # the fourth run is refused, as when no number is named


def _shape(a, cmds, outs, g=None):
    it, g = iter(outs), {} if g is None else g
    a._guarded_tool_inner = lambda c, g, cut=False: next(it)
    return [a._guarded_tool(_c("bash", command=c), g) for c in cmds], g


def test_page_after_page_of_a_report_does_not_switch_the_tools_off(agent):
    text = ["alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta", "iota", "kappa", "lambda", "mu"]
    outs, g = _shape(agent, [f"pdftotext -f {i} -l {i} report.pdf -" for i in range(1, 13)], [f"[exit 0]\n{t}" for t in text])
    assert not g.get("hard_wrap") and not any("run of the same command" in o for o in outs)


def test_twelve_years_of_figures_do_not_switch_the_tools_off(agent):
    outs, g = _shape(agent, [f"python3 fetch.py --year {y}" for y in range(2013, 2025)],
                     [f"[exit 0]\nrevenue {y * 7}" for y in range(2013, 2025)])
    assert not g.get("hard_wrap")


def test_fifty_timing_runs_still_end(agent):
    outs, g = _shape(agent, [f"python3 -c 'time_it({n})'" for n in range(50)], ["[exit 0]\nold 0.12s new 0.03s"] * 50)
    assert g.get("hard_wrap") and "4th run of the same command" in outs[3]
