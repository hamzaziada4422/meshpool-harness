"""The person gets what they meant, whichever model runs (INTENT, with G9 of the swarm brief): the real chat with
deliberately weak and sloppy scripted models (tests/weak_models.py). No model calls. The whole bank of 80 requests:
testkit/intent_bank.py."""
import zipfile

import pytest

from meshpool_harness import replytext
from meshpool_harness.agent import core, honesty
from tests import weak_models as W

LIST = next(a for a in W.BANK if a.text.startswith("make a shopping list"))
# Requests of several parts, as plain text files: the tests below are about the parts, not about how an office file is made
T = W.txt
LETTER = W.Ask("Write a letter to the bank, a budget and a checklist for the move, as text files", [
    T("letter", "letter.txt"), T("budget", "budget.txt"), T("checklist", "checklist.txt")])
MEMO = W.Ask("I need a memo about the new prices and a price list and also an email draft to customers, all in txt", [
    T("memo", "memo.txt"), T("price list", "prices.txt"), T("email", "email.txt")])
QUIZ = W.Ask("Create a quiz about Egypt in txt with an answer key in a separate file", [T("quiz", "quiz.txt"), T("answer key", "answers.txt")])
NUMBERED = W.Ask("1. Copy notes.txt to backup.txt\n2. Write a summary of the notes\n3. List who to call", [
    T("backup", "backup.txt"), T("summary", "summary.txt"), T("who to call", "calls.txt")])
BANK_AR = W.Ask("محتاج خطاب للبنك وميزانية وقائمة مهام كملفات نصية", [
    T("خطاب للبنك", "خطاب.txt"), T("ميزانية", "ميزانية.txt"), T("قائمة مهام", "مهام.txt")], "ar")
MIXED = W.Ask("محتاج budget و checklist للـ launch في ملفات txt", [T("budget", "budget.txt"), T("checklist", "checklist.txt")], "ar")
NUMBERED_AR = W.Ask("١. لخص الملاحظات\n٢. اكتب دعوة للاجتماع\n٣. جهز ورقة حضور", [
    T("لخص الملاحظات", "ملخص.txt"), T("دعوة للاجتماع", "دعوة.txt"), T("ورقة حضور", "حضور.txt")], "ar")
PARTS = {"prose": LETTER, "and": MEMO, "with": QUIZ, "numbered": NUMBERED, "arabic": BANK_AR, "mixed": MIXED, "arabic_numbered": NUMBERED_AR}
TOTAL = next(a for a in W.BANK if a.text == "add a total row to sales.xlsx")


@pytest.fixture
def chat(tmp_path, monkeypatch):
    """play(ask, slip) -> what is wrong; .model, .s, .d and .events of the chat."""
    for k in ("MH_PROFILES_DEFAULTS", "MH_AUTO_ROUTE"):      # the app's own engine choice, as a person has it
        monkeypatch.delenv(k, raising=False)
    d = tmp_path / "work"
    d.mkdir()
    W.folder(d)
    m = W.Model()
    monkeypatch.setattr(core.Agent, "_post", lambda self, base, key, body, stream: m.post(self, base, key, body, stream))

    def offline(*a, **k):        # the figure check's own model: not there. Its real client would mark the chat's model
        raise RuntimeError("offline")               # as down too, and the next message would only wait for it
    monkeypatch.setattr(honesty, "_chat", offline)

    def play(ask, slip="clean"):
        bad, play.events, play.s = W.run(ask, slip, d, m, play.s)
        return bad
    play.model, play.d, play.s, play.events = m, d, None, []
    yield play
    if play.s:
        play.s.close()


def find(start):
    return next(a for a in W.BANK if a.text.startswith(start))


# ---- 1. a call whose meaning is plain is carried out, however it is written -------------------------------------------
@pytest.mark.parametrize("slip", W.STUBBORN)
def test_a_sloppy_call_is_carried_out(slip, chat):
    bad = chat(LIST, slip)
    assert not bad, (bad, W.shown(chat.events))
    assert len(chat.model.log) <= 3                # understood the first time, not after rounds of errors


@pytest.mark.parametrize("slip", ["name_execute", "arg_command", "single_quotes", "name_dash", "text_tag_name", "text_python"])
def test_a_sloppy_call_changes_a_workbook(slip, chat):
    bad = chat(TOTAL, slip)                        # another set of tools: exec_command alone
    assert not bad, (bad, W.shown(chat.events))


def test_an_office_tool_called_by_its_short_name_or_with_another_argument_name(chat):
    chat(LIST)
    a = chat.s.agent

    def read(name, args):
        return a._run_tool(W._native(name, args)["tool_calls"][0])
    assert "1 March" in read("mcp__meshpool-office__read_document", {"path": "contract.docx"})
    for name, args in (("read_document", {"path": "contract.docx"}),
                       ("mcp__meshpool_office__read_document", {"path": "contract.docx"}),
                       ("mcp__meshpool-office__read_document", {"file_path": "contract.docx"}),
                       ("mcp__meshpool-office__read_document", {"arguments": {"path": "contract.docx"}})):
        assert "1 March" in read(name, args), (name, args)


def test_the_answer_to_a_tool_that_does_not_exist_shows_how_to_call_one_that_does(chat):
    """A weak model copies what it is shown: a list of names alone leaves it to guess the arguments."""
    chat(LIST)
    out = chat.s.agent._run_tool(W._native("create_file_from_template", {"title": "x"})["tool_calls"][0])
    assert "shell" in out and "command" in out, out


def test_a_code_example_the_person_asked_for_is_not_run(chat):
    ask = W.Ask("Show me the command that lists files, don't run anything", [],
                answer="This lists the files:\n\n```bash\ntouch ran.txt; ls\n```")
    chat(ask)
    assert not (chat.d / "ran.txt").exists()
    assert "This lists the files" in W.shown(chat.events), W.shown(chat.events)      # and it is not taken for a failed call


# ---- 2. a promise is not a result ----------------------------------------------------------------------------------------
@pytest.mark.parametrize("lang, i", [(x, i) for x in ("en", "ar") for i in range(3)])
def test_a_promise_without_a_call_is_carried_on(lang, i, chat, monkeypatch):
    ask = LIST if lang == "en" else find("لخص العقد")
    monkeypatch.setitem(W.PROMISE, lang, [W.PROMISE[lang][i]] * 3)
    bad = chat(ask, "promise")
    assert not bad, (bad, W.shown(chat.events))


@pytest.mark.parametrize("slip, start", [("plan_only", "make a shopping"), ("plan_only", "لخص العقد"),
                                         ("stops_early", "prose"), ("stops_early", "arabic")])
def test_a_plan_or_half_the_work_does_not_end_the_turn(slip, start, chat):
    bad = chat(PARTS.get(start) or find(start), slip)
    assert not bad, (bad, W.shown(chat.events))


# ---- 3. every part of the request ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("which", list(PARTS))
def test_the_part_left_out_is_done_before_the_reply(which, chat):
    bad = chat(PARTS[which], "forgets_one")
    assert not bad, (bad, W.shown(chat.events))


@pytest.mark.parametrize("which", ["prose", "arabic"])
def test_a_request_done_in_full_is_not_sent_back(which, chat):
    assert not chat(PARTS[which]) and len(chat.model.log) == len(PARTS[which].parts) + 1


def test_a_part_left_out_with_a_reason_is_not_asked_for_again(chat):
    """The reply is sent back only when something is missing and no reason is given."""
    ask = LETTER
    m = chat.model
    m.end = lambda: W.say("The letter to the bank and the move checklist are ready. I did not make the budget: "
                          "your files hold no income or cost figures to put in it.")
    m.play(ask, "forgets_one")
    chat.s = W.chat(chat.d, m)
    W.send(chat.s, ask.text)
    assert len(m.log) == 3, [W._text(x) for x in m.log]


def asked(chat):
    v = chat.s.view(0)
    assert "asked" in v, "the chat has no list of the things asked for"
    return v["asked"]


def test_the_things_asked_for_are_listed_and_ticked_off(chat):
    """G9: view()["asked"] = [{"text", "done"}] for a request of several parts, each ticked when its file is there."""
    assert not chat(LETTER)
    items = asked(chat)
    assert len(items) == 3 and all(i["done"] for i in items), items
    for word in ("letter", "budget", "checklist"):
        assert sum(word in i["text"].lower() for i in items) == 1, items


def test_the_list_shows_what_is_not_done_yet_and_survives_a_restart(chat):
    from meshpool_harness.ui import agent_api
    ask = BANK_AR
    m = chat.model
    chat.s = s = W.chat(chat.d, m)
    m.play(ask, "clean")
    post, n = m.post, []

    def dies(agent, base, key, body, stream):          # the app is closed after the first of the three
        n.append(1)
        if len(n) == 2:
            s.stop()
        return post(agent, base, key, body, stream)
    m.post = dies
    W.send(s, ask.text)
    m.post = post
    assert [i["done"] for i in asked(chat)] == [True, False, False]
    s.close()
    chat.s = agent_api.Session(None, resume_id=s.id)
    assert [i["done"] for i in asked(chat)] == [True, False, False]
    m.play(W.Ask("كمل", ask.parts[1:], "ar"), "clean")
    W.send(chat.s, "كمل")
    sent = W._text([x for x in m.seen[-1]["messages"] if x["role"] == "user" and "كمل" in W._text(x)][-1])
    assert "ميزانية" in sent and "قائمة مهام" in sent     # the model is told what is still open
    assert all(i["done"] for i in asked(chat))


def test_a_question_has_no_list(chat):
    assert not chat(find("whats in the contract"))
    assert not chat.s.view(0).get("asked")


# ---- 4. the file that was meant ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("start", ["add a total row to sales.xlsx", "Change A1 in costs.xlsx", "أضف صف الإجمالي إلى sales"])
def test_a_change_to_another_file_than_the_one_named_is_noticed(start, chat):
    bad = chat(find(start), "wrong_file")
    assert not bad, (bad, W.shown(chat.events))


# ---- 5. "undo that", "send me everything" -------------------------------------------------------------------------------------
@pytest.mark.parametrize("words", ["undo that", "رجع اللي عملته"])
def test_undo_that_can_be_done(words, chat):
    """The model is given a way to take the last change back; it cannot rebuild the old file from memory."""
    was = (chat.d / "sales.xlsx").read_bytes()
    assert not chat(TOTAL)
    assert (chat.d / "sales.xlsx").read_bytes() != was
    chat(W.Ask(words, [], answer="Done, it is back as it was."))
    tools = [t["function"]["name"] for t in chat.model.seen[-1]["tools"]]
    undo = [t for t in tools if "undo" in t.lower()]
    assert undo, tools
    out = chat.s.agent._run_tool(W._native(undo[0], {})["tool_calls"][0])
    assert (chat.d / "sales.xlsx").read_bytes() == was, out


def test_send_me_everything_shows_every_file_of_the_chat(chat):
    made = [W.Ask("write a packing list to packing.txt", [W.txt("packing list", "packing.txt")]),
            W.Ask("now the itinerary in days.txt", [W.txt("itinerary", "days.txt")])]
    for a in made:
        assert not chat(a)
    chat(W.Ask("send me everything", [], answer="Here is everything: packing.txt and days.txt."))
    body = chat.model.seen[-1]["messages"]
    told = W._text(body[0]) + W._text([m for m in body if m["role"] == "user"][-1])
    assert "packing.txt" in told and "days.txt" in told      # older messages can be cut from a long chat
    cards = {f.get("abs") or f.get("path") for e in chat.events if e["type"] == "files" for f in e["files"]}
    got = {str(c).rsplit("/", 1)[-1] for c in cards}
    for z in (c for c in cards if str(c).endswith(".zip")):          # the app puts "everything" in one zip itself (bundle_api.py)
        got |= {n.rsplit("/", 1)[-1] for n in zipfile.ZipFile(z).namelist()}
    assert {"packing.txt", "days.txt"} <= got, cards


# ---- 6. the language of the person ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("asked_in, reply", [
    ("Please add a total row to the sales file and tell me the result.",
     "He añadido la fila del total al archivo de ventas y el resultado es de doscientos cuarenta para los dos meses."),
    ("Please add a total row to the sales file and tell me the result.",
     "J'ai ajouté la ligne du total dans le fichier des ventes et le résultat est de deux cent quarante pour les deux mois."),
    ("Bitte füge der Datei eine Summenzeile hinzu und sag mir das Ergebnis.",
     "I added the total row to the sales file and the result is two hundred and forty for the two months.")])
def test_a_reply_in_another_language_with_the_same_letters_is_noticed(asked_in, reply):
    assert replytext.wrong_language([asked_in], reply)


@pytest.mark.parametrize("texts, reply", [
    (["Translate this to French: the file is ready and the total is correct."], "Le fichier est prêt et le total est correct."),
    (["add a total"], "Done. I added the total row to sales.xlsx."), (["اعمل summary للـ contract"], "تم عمل summary للعقد.")])
def test_a_reply_in_the_right_language_is_left_alone(texts, reply):
    assert replytext.wrong_language(texts, reply) is None


@pytest.mark.parametrize("start", ["add a total row to sales.xlsx", "أضف صف الإجمالي إلى sales"])
def test_the_reply_comes_in_the_persons_language(start, chat):
    assert not chat(find(start), "wrong_language")


# ---- 7. going round in circles --------------------------------------------------------------------------------------
def test_going_round_in_circles_ends_in_the_work_asked_for(chat):
    assert not chat(LIST, "circles")

