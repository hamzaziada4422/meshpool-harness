"""Who reads a finished file, when, and how often (meshpool_harness/one_review.py): free checks in code every time, one
reader only when stakes or size call for it, one repair, and never a worse file. The faulty files are testkit/faulty_files.py."""
import json
import sys
from pathlib import Path

import docx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "testkit"))
import faulty_files as FF  # noqa: E402

from meshpool_harness import office_finish as OF, one_review as ONE  # noqa: E402
from meshpool_harness.agent import look as L  # noqa: E402

LETTER = "Write a letter to Mr Porter from Harlow & Reed to say we leave when the lease ends on 31 March 2027"


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "1")
    monkeypatch.setenv("MH_DOC_MD", "1")
    monkeypatch.setenv("MH_OFFICE_GATE_RENDER", "0")
    monkeypatch.delenv("MH_LOOK_REVIEWER", raising=False)
    monkeypatch.delenv("MH_NO_INTERNET", raising=False)


# ---------- the free checks --------------------------------------------------------------------------------------------
# What only a person or a model can see: two prices that are each fine alone, and a cold tone.
BY_A_READER = {"figure-two", "tone"}


def _says(tmp_path, ask, file, make):
    d = tmp_path / "files"
    d.mkdir()
    make(d / file)
    f = OF.review(d, 0, render=False, request=ask, before=set())["files"][0]
    return [f"[{x['rule']}] {x['message']}" for x in f["fails"]], f


@pytest.mark.parametrize("case", [c for c in FF.FAULTY if c[0] not in BY_A_READER], ids=lambda c: c[0])
def test_a_fault_is_found_with_no_model(tmp_path, case):
    import re
    _, fault, ask, file, make, want = case
    says, _ = _says(tmp_path, ask, file, make)
    assert any(re.search(want, x) for x in says), (fault, says)


@pytest.mark.parametrize("case", FF.GOOD, ids=lambda c: c[0])
def test_a_good_file_is_left_alone(tmp_path, case):
    _, ask, file, make = case
    says, f = _says(tmp_path, ask, file, make)
    assert not [x for x in says if "asked:" in x or "md:" in x] and not f["error"], says


def test_a_change_to_a_file_that_was_there_is_not_held_to_the_words_of_the_request(tmp_path):
    FF.docx(FF.LETTER)(tmp_path / "letter.docx")
    ask = "Change the date in letter.docx from 31 March 2027 to 28 March 2027"
    f = OF.review(tmp_path, 0, render=False, request=ask, before={"letter.docx"})["files"][0]
    assert not f["fails"]


# ---------- who reads it, and when --------------------------------------------------------------------------------------
@pytest.mark.parametrize("ask, needed", [
    ("Write a one page memo about moving the office", True),
    ("Rename my holiday photos by date", False),
    ("Make a chart of visitors by month", False),
    ("Write a letter to parents about the open day", True),
    ("change the date to 12 March", False),
    ("Change the payment date in the contract to 12 March", False),
    ("Convert the contract to PDF", False),
    ("put all my 2026 invoices in folders by month", False),
    ("get rid of the metadata before i send this to the client", False),
    ("Write a rules sheet for our board game", False),
    ("Quick draft of a budget, no review needed", False),
    ("Write a short memo about parking and double check it", True),
    ("Write a letter to my landlord about the broken boiler and the rent", True),
    ("Make an Excel budget for the office move", True),
    ("Draft an NDA between us and Fenwick", True),
    ("Rewrite section 3 of the board paper", True),
    ("Write a proposal for Westgate Hospitals", True),
    ("Write an 8 page guide to our new garden", True),
    ("Write a note about the £12m savings plan", True),
    ("اكتب ميزانية لنقل المكتب", True),
])
def test_a_model_reads_it_only_when_it_matters(ask, needed):
    assert ONE.decide(ask).needed is needed


def test_a_long_file_is_read_whatever_it_is_about(tmp_path):
    FF.docx("# Garden", *["We plant beans in rows and water them in the evening. " * 20] * 8)(tmp_path / "long.docx")
    FF.docx("# Garden", "We plant beans.")(tmp_path / "short.docx")
    r = ONE.decide("Write a guide to our garden", tmp_path / "long.docx")
    assert r.needed and "pages" in r.why and ONE.decide("Write a guide to our garden", tmp_path / "short.docx").why == "a document"


@pytest.mark.parametrize("ask, who", [
    ("Write a letter to parents about the school trip budget", "a parent"),
    ("Write an email to my landlord about the rent", "the landlord"),
    ("Write a deal paper for the investment committee on buying Acme", "investment committee"),
    ("Write a paper for the board on the dispute with our landlord", "a board member"),
    ("Write a letter to the bank asking for a loan", "the bank officer"),
    ("Build a DCF of Acme", "investment bank"),
    ("Make an Excel budget for the office move", "keeping to this budget"),
    ("Make me something nice", "someone opening it"),
])
def test_the_reader_is_the_person_who_will_read_it(ask, who):
    assert who in ONE.reader(ask)


def test_the_banker_reads_banking_work_only():
    assert "banking work" in ONE.system(ONE.decide("Build a DCF of Acme"))
    for ask in ("Make an Excel budget for the office move", "Write a letter to my landlord about the rent", LETTER):
        r = ONE.decide(ask)
        assert not r.banking and "bank" not in ONE.system(r).lower() and "bank" not in r.who


def test_the_settings_of_the_old_reviewers_are_gone():
    app = Path(OF.__file__).resolve().parents[1]
    src = "".join(p.read_text(encoding="utf-8") for d in ("meshpool_harness", "engines") for p in (app / d).rglob("*.py"))
    assert not [x for x in ("MH_MD_SUPERVISE", "MH_CLARITY") if x in src]


# ---------- an outside agent: the gate asks the one reader ----------------------------------------------------------------
def _reader(monkeypatch, *replies):
    from engines.sheets import scanned as SN
    from meshpool_harness.core.client import MockClient
    c = MockClient([{"role": "assistant", "content": json.dumps(r)} for r in replies])
    monkeypatch.setattr(SN, "_review_client", lambda: c)
    monkeypatch.setattr("meshpool_harness.core.models.reviewer_models", lambda *a, **k: ["m"])
    return c


def _objects(*what):
    return {"persona": "x", "can_do_the_job": False, "pass": False, "also_noticed": "",
            "problems": [{"what": w, "where": "line 3", "severity": "major", "in_request": True} for w in what]}


KEY = "https://key.example/v1"      # the chat runs on the key endpoint: only then may another model there see its files


def _run(root, ask, fix):
    sent = []

    def answer(msg):
        sent.append(msg)
        fix(len(sent))
    note = OF.run(root, 0, answer, request=ask, before=set(), service=KEY)
    return sent, note


def test_one_reader_once_and_one_repair(tmp_path, monkeypatch):
    c = _reader(monkeypatch, _objects("it does not say who hands back the keys"), _objects("never asked"))
    p = tmp_path / "letter.docx"
    FF.docx(FF.LETTER)(p)
    better = FF.docx(FF.LETTER[:4], "Tom Reed will hand you the keys on the last day.", FF.LETTER[4:])
    sent, note = _run(tmp_path, LETTER, lambda n: better(p))
    assert len(c.requests) == 1 and len(sent) == 1 and note == ""
    system, user = (m["content"] for m in c.requests[0]["messages"])
    assert "banking" not in system and "You are: the landlord reading this letter" in user and "hand back the keys" in user
    assert "who hands back the keys" in sent[0] and "Tom Reed will hand you" in ONE.text_of(p)


def test_a_memo_with_nothing_at_stake_is_read_once_for_what_it_invents(tmp_path, monkeypatch):
    c = _reader(monkeypatch, _objects("the request gives no lease date"), _objects("never asked"))
    FF.docx("# Move", FF.MOVE, FF.NEXT)(tmp_path / "memo.docx")
    sent, note = _run(tmp_path, FF.ASK_MOVE, lambda n: None)
    assert len(sent) == 1 and "no lease date" in sent[0] and note == "" and len(c.requests) == 1
    assert "claims nothing they did not say" in c.requests[0]["messages"][0]["content"]


def test_nobody_reads_a_packing_list(tmp_path, monkeypatch):
    c = _reader(monkeypatch, _objects("x"))
    FF.docx("# Packing", "Two shirts and a coat.")(tmp_path / "list.docx")
    assert _run(tmp_path, "Make a packing list for my trip", lambda n: None) == ([], "") and not c.requests


def test_a_reader_that_answers_nonsense_changes_nothing(tmp_path, monkeypatch):
    from engines.sheets import scanned as SN
    from meshpool_harness.core.client import MockClient
    monkeypatch.setattr(SN, "_review_client", lambda: MockClient([{"role": "assistant", "content": "looks fine to me"}]))
    FF.docx(FF.LETTER)(tmp_path / "letter.docx")
    assert _run(tmp_path, LETTER, lambda n: None) == ([], "")


# ---------- a repair never makes it worse --------------------------------------------------------------------------------
@pytest.mark.parametrize("repair", ["a new fault", "half the text gone", "does not open", "deleted"])
def test_a_repair_that_makes_it_worse_is_put_back(tmp_path, monkeypatch, repair):
    _reader(monkeypatch, _objects("the tone is cold"))
    p = tmp_path / "letter.docx"
    FF.docx(FF.LETTER)(p)
    first = p.read_bytes()

    def fix(n):
        if repair == "deleted":
            return p.unlink()
        {"a new fault": FF.docx(FF.swap(FF.LETTER, "Porter", "Portar")), "half the text gone": FF.docx(FF.LETTER[:2]),
         "does not open": FF.broken}[repair](p)
    sent, undone = [], []
    note = OF.run(tmp_path, 0, lambda m: (sent.append(m), fix(1)), request=LETTER, before=set(), undone=undone, service=KEY)
    assert len(sent) == 1 and p.read_bytes() == first and note == "One thing to look at in letter.docx: the tone is cold."
    assert [Path(u).name for u in undone] == ["letter.docx"]          # so the reply given before the repair stands


def test_a_repair_the_checks_asked_for_has_to_be_better(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_LOOK_REVIEWER", "0")
    p = tmp_path / "letter.docx"
    FF.docx(FF.swap(FF.LETTER, "Porter", "Portar"))(p)
    first = p.read_bytes()
    sent, note = _run(tmp_path, LETTER, lambda n: FF.docx(FF.swap(FF.LETTER, "Porter", "Portur"))(p))
    assert len(sent) == 1 and p.read_bytes() == first
    sent, note = _run(tmp_path, LETTER, lambda n: FF.docx(FF.LETTER)(p))
    assert len(sent) == 1 and p.read_bytes() != first and note == ""


def test_a_repair_under_another_name_is_not_undone(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_LOOK_REVIEWER", "0")
    p = tmp_path / "letter.docx"
    FF.docx(FF.swap(FF.LETTER, "Porter", "Portar"))(p)

    def fix(n):
        p.unlink()
        FF.docx(FF.LETTER)(tmp_path / "letter v2.docx")
    assert _run(tmp_path, LETTER, fix)[1] == "" and not p.exists()


def test_the_document_tool_sends_back_once_and_keeps_the_better_version(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setattr(O, "_dest", lambda f, d, e, n=None, **kw: tmp_path / "letter.docx")
    monkeypatch.setattr(O._CALL, "asked", LETTER, raising=False)
    monkeypatch.setattr(O, "_MD_SENT", {})
    good = "\n\n".join(FF.LETTER)
    m1, _ = O.make_document(good.replace("Porter", "Portar"), "letter.docx")
    first = ONE.text_of(tmp_path / "letter.docx")
    m2, _ = O.make_document(good.replace("Porter", "Portar").replace("Sara Haddad", "[Insert name]"), "letter.docx")
    assert "Portar" in m1 and "save again with make_document" in m1
    assert "was put back" in m2 and OF.TOLD in m2 and ONE.text_of(tmp_path / "letter.docx") == first
    m3, _ = O.make_document(good, "letter.docx")
    assert "Do not save" not in m3 and "save again" not in m3


def test_what_the_document_tool_sent_back_is_not_sent_back_again(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_LOOK_REVIEWER", "0")
    FF.docx(FF.swap(FF.LETTER, "Porter", "Portar"))(tmp_path / "letter.docx")
    g = OF.Gate(tmp_path, 0, request=LETTER, before=set(), told=lambda name: name == "letter.docx", service=KEY)
    assert g.step() == "" and g.note.startswith("A name in letter.docx")      # said to the person, no second round


# ---------- meshpool's own agent: the look is the one reader ----------------------------------------------------------------
class _Agent:
    """One whole turn of the real agent with a scripted wire: `turns` make files and answer, the reader says `verdict`."""

    def __init__(self, tmp_path, monkeypatch, turns, verdict):
        from meshpool_harness.agent import core
        monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
        monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
        monkeypatch.setenv("MH_LOOK_REVIEW", "1")
        monkeypatch.setattr(L, "render_doc", lambda *a, **k: {"findings": [], "shots": [], "text": ""})
        self.proj = tmp_path / "proj"
        self.proj.mkdir()
        self.agent = core.Agent(str(self.proj), mode="auto")
        self.main, self.reads, self.events = [], [], []
        turns = list(turns)

        def fake(base, key, body, stream):
            system = str(body["messages"][0]["content"])
            if system.startswith("You are a reviewer"):
                self.reads.append(body)
                text = json.dumps(verdict)
            else:
                self.main.append(body)
                make, text = turns.pop(0)
                if make:
                    make(self.proj / "letter.docx")
                    self.agent.ws.turn_files.add(str(self.proj / "letter.docx"))
            return {"choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": "stop"}], "usage": {}}, False
        self.agent._post = fake
        self.agent.emit = self.events.append
        # The second reading of the answer has a client of its own. It knocked at the dead address of the tests and waited 30 seconds by the clock;
        # its last knock could fall into the next test, mark the address down there, and that agent's own call was never made (`main` was empty).
        from engines.sheets import scanned
        self.second = []
        monkeypatch.setattr(scanned, "_review_client", lambda: self)

    def chat(self, **k):
        self.second.append(k["messages"])
        return {"choices": [{"message": {"content": '{"problems": []}'}}]}


def test_a_turn_with_nothing_at_stake_makes_no_extra_call(tmp_path, monkeypatch):
    a = _Agent(tmp_path, monkeypatch, [(FF.docx("Two shirts and a coat."), "The list is in letter.docx.")], _objects("x"))
    assert a.agent.send("Make a packing list for my trip").startswith("The list is in letter.docx.")
    assert len(a.main) == 1 and not a.reads


def test_a_letter_to_the_landlord_is_read_once_and_repaired_once(tmp_path, monkeypatch):
    better = FF.docx(FF.LETTER[:4], "Tom Reed will hand you the keys on the last day.", FF.LETTER[4:])
    a = _Agent(tmp_path, monkeypatch, [(FF.docx(FF.LETTER), "Saved letter.docx."), (better, "Added who brings the keys.")],
               _objects("it does not say who hands back the keys"))
    a.agent.send(LETTER)
    assert len(a.reads) == 1 and len(a.main) == 2
    assert "You are: the landlord" in str(a.reads[0]["messages"][1]["content"])
    assert "Tom Reed" in ONE.text_of(a.proj / "letter.docx")


def test_the_look_puts_the_first_version_back_and_the_reply_that_goes_with_it(tmp_path, monkeypatch):
    first = FF.docx(FF.LETTER)
    a = _Agent(tmp_path, monkeypatch, [(first, "Saved letter.docx."), (FF.docx(FF.LETTER[:2]), "Made it warmer.")],
               _objects("the tone is cold"))
    final = a.agent.send(LETTER)
    assert "hand back the keys" in ONE.text_of(a.proj / "letter.docx")
    assert final.startswith("Saved letter.docx.") and "warmer" not in final


def test_each_reader_reads_whole_in_the_checked_line():
    from meshpool_harness.agent.lookreview import short_persona
    for who in [w for _, w in ONE._READERS] + [ONE.BANKER, ONE.SOMEONE]:
        assert short_persona(who) == who.strip()


def test_a_small_change_to_a_file_that_was_there_ends_with_the_reply(tmp_path, monkeypatch):
    """Measured on "change one slide": six calls, three of them after the work was done."""
    a = _Agent(tmp_path, monkeypatch, [(FF.docx(FF.swap(FF.LETTER, "31 March", "28 March")), "It now says 28 March.")], _objects("x"))
    FF.docx(FF.LETTER)(a.proj / "letter.docx")
    a.agent.send("Change the date in letter.docx to 28 March 2027")
    assert len(a.main) == 1 and not a.reads


def test_a_real_fault_in_a_small_change_still_reaches_the_model(tmp_path, monkeypatch):
    good = FF.docx(FF.swap(FF.LETTER, "31 March", "28 March"))
    a = _Agent(tmp_path, monkeypatch, [(FF.broken, "It now says 28 March."), (good, "It now says 28 March.")], _objects("x"))
    FF.docx(FF.LETTER)(a.proj / "letter.docx")
    a.agent.send("Change the date in letter.docx to 28 March 2027")
    assert len(a.main) == 2 and not a.reads and "28 March" in ONE.text_of(a.proj / "letter.docx")


@pytest.mark.parametrize("ask, rule, back", [
    ("Write a poem about the open day", "empty", False),          # a page that is a picture
    ("Make a packing list for the open day", "placeholder", False),                                # TBD as a status
    ("Write a poem about the open day", "layout", True)])
def test_only_a_plain_fault_is_sent_back_when_nobody_reads_the_file(tmp_path, monkeypatch, ask, rule, back):
    a = _Agent(tmp_path, monkeypatch, [(FF.docx("The open day is on Thursday."), "Done.")] * 2, _objects("x"))
    monkeypatch.setattr(L, "render_doc", lambda *x, **k: {"findings": [{"rule": rule, "msg": "page 1", "sel": "", "views": []}],
                                                          "shots": [], "text": ""})
    a.agent.send(ask)
    assert len(a.main) == (2 if back else 1) and not a.reads


def test_what_is_sent_back_has_no_codes_and_asks_for_no_word_on_checks(tmp_path, monkeypatch):
    """11 of 12 finished live runs told the person about our checks: the messages had asked for it."""
    import re
    _reader(monkeypatch, _objects("it does not say who hands back the keys"))
    p = tmp_path / "letter.docx"
    FF.docx(FF.swap(FF.LETTER, "Porter", "Portar"))(p)
    sent, _ = _run(tmp_path, LETTER, lambda n: FF.docx(FF.LETTER)(p))
    assert len(sent) == 2
    for m in sent:
        assert not re.search(r"\[(?!meshpool)[\w:]+\]|\bcheck|\breview", m), m


def test_undo_still_takes_back_a_file_whose_first_version_was_put_back(tmp_path, monkeypatch):
    """Tried in the app: Undo kept the letter, "because it changed after the agent's edit", when the app itself had put
    the first version back."""
    from meshpool_harness.checkpoints import Checkpoints
    a = _Agent(tmp_path, monkeypatch, [(None, "")], None)
    cp = Checkpoints(str(a.proj), tmp_path / "cp", mode="journal")
    p = a.proj / "letter.docx"
    n = cp.begin_turn("a letter")["n"]

    def write(make):
        with cp.tool("write_file", {"path": str(p)}):
            make(p)
    write(FF.docx(FF.LETTER))
    keep = ONE.Kept([p], lambda q: (0, 0), own=cp.own_write)
    write(FF.docx(FF.LETTER[:2]))
    assert keep.settle(lambda q: (0, 0)) == [p]
    cp.end_turn()
    cp.revert_to_before(n)
    assert not p.exists()


# ---------- what a second reviewer broke -----------------------------------------------------------------------------------
D, X = FF.docx, FF.xlsx
TWO_LEFT = FF.swap(FF.swap(FF.LETTER, "Sara Haddad", "[Insert name]"), "23 December 2026", "[Date]")
TWO_NAMES = FF.swap(FF.swap(FF.LETTER, "Porter", "Portar"), "Reed", "Reid")
SEVEN = [("Item", "Cost", "Source")] + [(f"Item {i}", 100 * i, "") for i in range(1, 8)]


def _typed(*rows):
    """A workbook whose typed inputs are blue, as models write them."""
    def make(path):
        from openpyxl import load_workbook
        from openpyxl.styles import Font
        X(*rows)(path)
        wb = load_workbook(path)
        for row in wb.active.iter_rows(min_row=2, min_col=2, max_col=2):
            row[0].font = Font(color="FF0000FF")
        wb.save(path)
    return make


@pytest.mark.parametrize("file, ask, first, fixed, told, kept", [
    ("letter.docx", LETTER, D(TWO_LEFT), D(FF.swap(TWO_LEFT, "[Date]", "23 December 2026")), ["[Date]", "[Insert name]"], "23 December 2026"),
    ("letter.docx", LETTER, D(TWO_NAMES), D(FF.swap(TWO_NAMES, "Reid", "Reed")), ["Reid", "Portar"], "Harlow & Reed"),
    ("budget.xlsx", "Make an Excel budget model for the office move", _typed(*SEVEN),
     _typed(SEVEN[0], *[(a, b, "Quote" if i < 5 else "") for i, (a, b, _) in enumerate(SEVEN[1:])]), ["7 typed input"], "Quote")],
    ids=["placeholders", "names", "sources"])
def test_a_repair_of_some_of_the_faults_is_kept(tmp_path, monkeypatch, file, ask, first, fixed, told, kept):
    monkeypatch.setenv("MH_LOOK_REVIEWER", "0")
    p = tmp_path / file
    first(p)
    was = p.read_bytes()
    sent, note = _run(tmp_path, ask, lambda n: fixed(p))
    assert len(sent) == 1 and all(t in sent[0] for t in told)       # all of them are named at once
    assert kept in ONE._every_word(p) and p.read_bytes() != was


def test_a_check_that_names_one_fault_at_a_time_shows_the_next_and_that_is_better(tmp_path):
    p = tmp_path / "a.docx"
    D("The first line is odd here.", "The second line is odd too.")(p)
    keep = ONE.Kept([p], lambda q: (1,), [p], said=lambda q: ['Odd: "first line is odd".'])
    D("The first line is fine here.", "The second line is odd too.")(p)
    assert keep.settle(lambda q: (1,), said=lambda q: ['Odd: "second line is odd".']) == []
    keep = ONE.Kept([p], lambda q: (1,), [p], said=lambda q: ['Odd: "second line is odd".'])
    D("The first line is fine here.", "The new line is odd too.")(p)
    assert keep.settle(lambda q: (1,), said=lambda q: ['Odd: "new line is odd".']) == [p]


LONG = [*FF.LETTER[:4], *["We have been very happy here and we remember the many good years with great pleasure and much thanks to you all."] * 12,
        *FF.LETTER[4:]]


@pytest.mark.parametrize("what, short, stays", [
    ("The letter is far too long: cut the repeated thanks so that it fits half a page", FF.LETTER, True),
    ("The letter is far too long: cut the repeated thanks so that it fits half a page",
     ["Dear Mr Porter,", "Harlow & Reed will leave 18 Farringdon Lane when the lease ends on 31 March 2027.", "Yours sincerely,", "Sara Haddad"], True),
    ("The letter is far too long: cut the repeated thanks so that it fits half a page", FF.LETTER[:2], False),
    ("The letter is far too long: cut the repeated thanks so that it fits half a page", FF.swap(FF.LETTER, "31 March 2027", "spring"), False),
    ("The tone is cold", FF.LETTER, False)], ids=["asked", "asked, very short", "nothing left", "the date is gone", "not asked"])
def test_a_shorter_file_is_kept_when_the_reader_asked_for_it(tmp_path, monkeypatch, what, short, stays):
    _reader(monkeypatch, _objects(what))
    p = tmp_path / "letter.docx"
    # (nothing in it is said twice when nobody asks for less: a repeated sentence is a fault the checks send back. No figures: a file with two
    # sentences about figures is read together with the job's other files, by the same model when there is no other)
    names = "Ann Bashir Carla Dmitri Elif Farid Greta Hana Idris Jonas Karima Lars Mina".split()
    D(LONG if "long" in what else [*LONG[:4], *(f"{x} was a kind neighbour here and we thank {y} for it with all our heart, and {x} even more so." for x, y in zip(names, names[1:])), *FF.LETTER[4:]])(p)
    first = p.read_bytes()
    undone = []
    OF.run(tmp_path, 0, lambda m: D(short)(p), request=LETTER, before=set(), undone=undone, service=KEY)
    assert (p.read_bytes() != first) is stays and bool(undone) is not stays


def test_the_look_keeps_a_shorter_file_its_reader_asked_for(tmp_path, monkeypatch):
    a = _Agent(tmp_path, monkeypatch, [(D(LONG), "Saved letter.docx."), (D(FF.LETTER), "Shortened it.")],
               _objects("far too long, cut the repeated thanks so that it fits half a page"))
    a.agent.send(LETTER)
    assert ONE._words(a.proj / "letter.docx") < 80


@pytest.mark.parametrize("ask, want", [
    ("Write a letter in Arabic to the school", "Arabic"), ("Write me a short Arabic letter", "Arabic"), ("Translate the lease to Arabic", "Arabic"),
    ("Write a letter to parents about the open day in Arabic", "Arabic"), ("Translate this letter into English", "English"),
    ("Write a letter to the school about the Arabic report my son got", ""), ("Write a memo about our move into Arabic markets", ""),
    ("Write a letter about my son's grade in Arabic", ""), ("Write a letter to my English teacher", ""),
    ("اكتب رسالة إنجليزية إلى السيد بورتر عن تأخر الشحنة", "English"), ("اكتب لي ايميل باللغة الانجليزيه للعميل", "English"),
    ("اكتب خطاب بالانجليزى للعميل", "English"), ("ترجم الرسالة إلى الإنجليزية", "English"), ("اكتب رسالة لأولياء الأمور", "Arabic"),
    ("اكتب رسالة لمعلمة اللغة الإنجليزية", ""), ("اعمل نسخة تانية للسيد خان", ""), ("اكتب رسالة بالفرنسية للعميل", "")])
def test_the_language_a_file_is_asked_for_in(ask, want):
    from engines.review.asked_for import _wanted
    assert _wanted(ask)[0] == want


EN = ["Dear Mr Khan,", "We are sorry that your shipment is late. It left the port on Monday and should reach you within five working days."]


def test_an_arabic_message_in_a_chat_that_makes_english_letters_does_not_turn_them(tmp_path):
    from engines.review.asked_for import check
    ask = "اكتب رسالة للسيد خان عن الشحنة"
    D(*EN)(tmp_path / "khan.docx")
    assert [x["rule"] for x in check(tmp_path / "khan.docx", ask)] == ["asked:language"]
    D(*EN)(tmp_path / "porter.docx")
    assert not check(tmp_path / "khan.docx", ask)


@pytest.mark.parametrize("text", [
    "Dear Dr Teh, we are glad to see you and the team.", "Voici les adresses des entreprises et le responsable.", "Det är min adress.",
    "What is it made of of course, and are you there?", 'Write "recieve" on the board for the class.', "Our spelling list: recieve, and the untill."])
def test_the_spelling_fix_leaves_right_words_alone(text):
    from engines.review.asked_for import fix_spelling
    assert fix_spelling(text) == (text, [])


def test_the_spelling_fix_still_finds_the_common_ones():
    from engines.review.asked_for import fix_spelling
    assert fix_spelling(FF.SPELLING)[0] == "We will receive the crates on Monday. Please label the crates with your desk number."
    assert fix_spelling("We buy from untill and the rest of it.", "Write a letter to untill")[1] == []


MOVED = "Write a memo to staff: the meeting has moved from 12 March 2027 to 19 March 2027"
SECTIONS = "Write a report{} about the move with sections on budget, risks and timeline"


@pytest.mark.parametrize("ask, file, make", [
    ("Make an Excel invoice: design work 1000 plus 20% VAT", "i.xlsx", X(("Item", "Amount"), ("Design work", 1000), ("Subtotal", 1000), ("VAT 20%", 200), ("Total", 1200))),
    ("Make an Excel invoice", "i.xlsx", X(("Item", "Amount"), ("Hours", 1000), ("Rooms", 500), ("Discount", 100), ("Total", 1400))),
    ("Make a sheet of our orders", "o.xlsx", X(("Item", "Price", "Qty"), ("A", 10, 3), ("B", 20, 4), ("Total", 110, 7))),
    ("Make a sheet of scores", "s.xlsx", X(("Pupil", "Score", "Avg"), ("A", 10, 5), ("B", 20, 7), ("Total", 30, 6))),
    ("Make a list of people", "p.xlsx", X(("Name", "Age"), ("A", 10), ("B", 20), ("Total", 2))),
    ("Write a letter with our invoice", "l.docx", D("Dear client,", [["Item", "Amount (£)"], ["Design", "1,000"], ["Subtotal", "1,000"], ["VAT", "200"], ["Total", "1,200"]], "Yours,")),
    (MOVED, "m.docx", D("The meeting is now on 19 March 2027. It was planned for 12 March 2027; the meeting on 12 March 2027 is cancelled.")),
    (MOVED, "m.docx", D("The meeting is on 19 March 2027.")),
    ("Write a memo: training on 4 May 2027 and on 11 May 2027", "m.docx", D("The training on 4 May 2027 is for staff. The training on 11 May 2027 is for managers.")),
    ("Write a memo about the launch on 5 May 2027", "m.docx", D("The launch is on 5 May 2027.", "The launch party is on 7 May 2027.")),
    ("Write a memo about training on 4 May 2027", "m.docx", D("The training on 4 May 2027 covers basics. The training continues on 11 May 2027.")),
    (SECTIONS.format(" in Arabic"), "r.docx", D("# الميزانية", "الميزانية كافية للعام القادم بأكمله وتغطي كل شيء", "# المخاطر", "قد تتأخر الموافقة على المشروع بسبب العطلة", "# الجدول الزمني", "نبدأ في مارس وننتهي في يونيو من نفس العام")),
    (SECTIONS.format(""), "r.docx", D("# What we spend", "It is five for the year and we pay it.", "# What could go wrong", "Rain.", "# Schedule", "In May.")),
    ("Write a reference for Maria Costa from Mario Costa", "l.docx", D("Maria Costa worked with me for years.", "Mario Costa")),
    ("Write a letter to Mr Porter about the meeting on 12 March 2027", "l.docx", D("23 March 2027", "Dear Mr Porter,", "We meet on 12/03/2027 in your office.")),
    ("Write an invitation to our wedding on 12 June 2027", "l.docx", D("Together with their families", "on the twelfth of June 2027", "RSVP by 12 May 2027")),
    ("Write a memo on the budget of £65,000 split in two", "m.docx", D("The budget is split in two parts of £32,500 each. Last year it was £56,000.")),
    ("Write a contract with a signature table", "c.docx", D("The parties agree.", [["Party", "Name", "Signature"], ["Client", "Acme", "-"], ["Supplier", "Bolt", "-"], ["Witness", "", ""]])),
    ("Make a visitor log with a table", "v.docx", D("Visitor log", [["Name", "Time", "Sign"], ["A", "1", "x"], ["B", "2", "x"], ["C", "", ""]])),
], ids=lambda x: x[:34] if isinstance(x, str) and " " in x else "")
def test_an_ordinary_right_file_passes_the_checks_against_the_request(tmp_path, ask, file, make):
    from engines.review import asked_for as A
    make(tmp_path / file)
    assert A.check(tmp_path / file, ask) + (A.table_totals(tmp_path / file) if file.endswith(".docx") else []) == []


def test_a_total_that_counts_the_subtotal_twice_is_found(tmp_path):
    from engines.review import asked_for as A
    X(("Item", "Amount"), ("Design work", 1000), ("Subtotal", 1000), ("VAT 20%", 200), ("Total", 2200))(tmp_path / "i.xlsx")
    assert "add up to 1,200" in A.check(tmp_path / "i.xlsx", "Make an Excel invoice")[0]["message"]


@pytest.mark.parametrize("ask", [
    "Convert my notes into a board paper", "Make the client a proposal for the store work", "Sort out a contract for the cleaner",
    "put these into a proposal for the client", "Make this into an investor deck", "Make the budget for 2027", "Fix up a tenancy agreement",
    "Update the budget and write a memo to the board", "حول ملاحظاتي إلى عرض للعميل"])
def test_a_new_paper_that_matters_is_read_whatever_the_first_verb(ask):
    assert ONE.decide(ask).needed and not ONE.is_change(ask, False)


@pytest.mark.parametrize("ask", [
    "Make the contract shorter", "Add a payment clause to the contract", "Add a budget to the report", "Fix a typo in the contract",
    "Convert the report to a Word document", "Move the invoices into a folder", "Split the report into two files", "Put a logo on the proposal",
    "Make the title of the report bigger", "Copy the table to a new sheet in the budget", "غير التاريخ في العقد"])
def test_a_small_change_is_still_a_change(ask):
    assert ONE.is_change(ask, False) and not ONE.decide(ask).needed


# ---------------------------------------------------------------- the smaller findings of the review
@pytest.mark.parametrize("ask", [
    "Write a contarct for my freelance designer", "Make a buget for the office move", "make me an invoce for Acme",
    "write a letter to my landlrod about the leak", "Write a will", "Write a letter to my employer about unpaid wages",
    "Write an offer letter for a new hire at 52,000 a year", "Write a performance warning letter to an employee",
    "write a medical consent form for patients", "Write a complaint letter to the airline asking for compensation of 600 euros",
    "Don't check with me, just write the contract", "rough draft of the board paper, but check the numbers",
    "اعمل ميزانيه للبيت", "اكتب خطاب استقالتي", "اكتب رسالة لمالك الشقة عن التسريب", "اكتب عرضا للمستثمرين"])
def test_a_file_with_something_at_stake_is_read_also_with_a_typing_mistake(ask):
    assert ONE.decide(ask).needed, ask


@pytest.mark.parametrize("ask", [
    "Write a poem on the cost of love", "Write a story about a boy who claims he can fly", "Make a packing list for a client trip",
    "make a flyer for our bake sale, prices from £2", "Write a note with my contact details", "Write a page on the contrast of two paintings",
    "Write a note on how to extract honey", "Write a note about the new inventor club", "Don't check it, just write the contract",
    "Quick draft of the NDA for the client", "Make a table of Clint's garden visits"])
def test_a_file_with_nothing_at_stake_is_not(ask):
    assert not ONE.decide(ask).needed, ask


def test_the_same_contract_for_someone_else_is_read_too(tmp_path):
    for name, first in (("g.docx", "Agreement"), ("n.docx", "Reading list")):
        d = docx.Document()
        d.add_paragraph(first)
        d.add_paragraph("Between Sara Haddad and the gardener, from 1 March 2027.")
        d.save(tmp_path / name)
    assert ONE.decide("do it again but for the gardener", tmp_path / "g.docx").needed
    assert ONE.decide("do it again but for the gardener", tmp_path / "g.docx").why == "legal"
    assert ONE.decide("do it again but for the gardener", tmp_path / "n.docx").why == "a document"
    assert not ONE.decide("shorter", tmp_path / "g.docx", True).needed


def test_the_reply_before_an_undone_repair_is_the_one_the_person_gets():
    from meshpool_harness import filereply as FR
    was, end = "The letter gives notice for 31 March 2027. Sign it before you send it.", "I shortened the letter to half a page."
    facts = {"31", "march"}
    assert FR.settle(end, [(was, facts)], ["letter.docx"], "", LETTER, now=facts, undone=True) == was

