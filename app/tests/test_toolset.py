"""The tools a Work chat's request lists (agent/toolset.py): those for the job, one lookup tool for the rest, and a call to
one that is not listed runs. Scripted models only, no network."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from meshpool_harness.agent import core, mcp_assist as MA, toolset as TS  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402
from meshpool_harness.hrouter import profiles as PR  # noqa: E402
from meshpool_harness.hrouter.route import Route  # noqa: E402

O, H = "mcp__meshpool-office__", "mcp__meshpool-assistant__"
BASE = ["shell", "apply_patch", "update_plan", "web_research", "fetch_url", "make_image"]


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setenv("MH_PROFILES_DEFAULTS", "none")
    for v in ("MH_OFFICE_DIRECT", "MH_LEAN_WORK", "MH_WORK_OFFICE_STYLE", "MH_ENGINE_STYLE", "MH_HARNESS_PROFILE"):
        monkeypatch.delenv(v, raising=False)


class Servers:
    """meshpool's own servers with their real tools, a connected app, and the browser."""
    last_images = None

    def __init__(self):
        from meshpool_harness.agent import assistant_mcp_server as A
        from meshpool_harness.agent import office_mcp_server as S
        self.ran, self.tools = [], {}
        for pre, tools in ((H, A.TOOLS), (O, S.tools())):
            for n, t in tools.items():
                self.tools[pre + n] = (t.description, t.schema)
        self.tools["mcp__crm__close_ticket"] = ("Close a ticket", {"type": "object", "properties": {}})
        self.tools["mcp__meshpool-browser__browser_open"] = ("Open a page", {"type": "object", "properties": {}})

    def schemas(self):
        return [{"type": "function", "function": {"name": n, "description": d, "parameters": p}} for n, (d, p) in self.tools.items()]

    def builtin_tool_names(self, module):
        return {n for n in self.tools if "browser" in n}

    def has(self, n):
        return n in self.tools

    def annotations(self, n):
        return {}

    def online_names(self):
        return set()

    def call(self, name, args):
        self.ran.append((name, {k: v for k, v in args.items() if k != "_asked"}))
        return "Saved as: x", False


def chat(tmp_path, **kw):
    a = Agent(str(tmp_path), mode="auto", profile="work", emit=lambda e: None, **kw)
    a.set_route(Route(spec="data", family="data", base="work", profile="core", settings=PR.settings("core")), "x")
    a.chat_mode, a.mcp = True, Servers()
    return a


def say(a, text, *steps, images=None):
    """One turn: the model makes these calls, one a reply, then answers. Returns the tool names of each request."""
    seen, left = [], list(steps)

    def post(base, key, body, stream):
        seen.append([t["function"]["name"] for t in body.get("tools") or []])
        m = {"role": "assistant", "content": "The work is finished."}
        if left:
            s = left.pop(0)
            m = {"role": "assistant", "content": s} if isinstance(s, str) else {"role": "assistant", "content": "", "tool_calls": [
                {"id": f"c{len(seen)}", "type": "function", "function": {"name": s[0], "arguments": json.dumps(s[1])}}]}
        return {"choices": [{"message": m, "finish_reason": "stop"}], "usage": {"prompt_tokens": 9, "completion_tokens": 9}}, True
    a._post = post
    a.send(text, images=images)
    return seen


def job(names):
    """What a request lists beyond what every chat has."""
    return [n.rsplit("__", 1)[-1] for n in names[names.index(MA.FIND) + 1:]]


def results(a):
    return [m["content"] for m in a.messages if m["role"] == "tool"]


# ------------------------------------------------------------------------------------------------ the words
@pytest.mark.parametrize("text", [
    "Write a one page memo about moving the office", "Write a letter to our landlord to say we are leaving", "writ a leter to teh landlord",
    "cover letter for a nurse job at St Thomas", "make my cv", "Write a speech for my sister's wedding", "make a lesson plan on volcanoes",
    "draft a business plan for a bakery", "i need a resignation lettre", "Write the interim report, about 6 pages",
    "اكتب خطاب للمالك إننا سنغادر", "اكتبلي رسالة إلى المدير", "محتاج سيرة ذاتية", "عايز خطة تسويق لمقهى", "اكتب كلمة لحفل التخرج",
    "اكتب مذكره عن انتقال المكتب", "جهز لي تقرير عن المبيعات"])
def test_letters_cvs_speeches_and_plans_are_documents(text):
    assert TS.engines(text) and "document" in TS.kinds(text)


@pytest.mark.parametrize("text, want", [
    ("Make an Excel budget for the office move", {"workbook"}), ("make me a spredsheet of my bills", {"workbook"}),
    ("اعمل ميزانية إكسل للانتقال", {"workbook"}), ("Make a 10-slide pitch deck", {"deck"}), ("make a presntation about coffee", {"deck"}),
    ("اعمل عرض تقديمي عن القهوة", {"deck"}), ("Turn Interview notes.docx into a PDF", {"convert"}), ("حول الملف الى pdf", {"convert"}),
    ("Build a DCF for Edita", {"finance"}), ("In budget.xlsx the total leaves out Food. Fix it", {"workbook edit"}),
    ("غير التاريخ في الخطاب", {"document edit"}), ("Write a memo from data.xlsx", {"document"}),
    ("What is 12 times 9?", set()), ("What is a cover letter?", set()), ("Zip these files so I can email them", set()),
    ("Rename these photos to Floor plan 1, Floor plan 2 and so on", set()), ("make this friendlier: Send me the numbers by Friday.", set()),
    ("draw me a fox", set()), ("make the sky purple", set()), ("ارسم لي ثعلب", set()), ("make it better", set())])
def test_a_message_names_its_job(text, want):
    assert TS.kinds(text) == want


@pytest.mark.parametrize("text", ["What is 12 times 9?", "wats 12 x 9", "12*9", "can you tell me what a lease is?", "كم يساوي 12 في 9؟",
                                  "ما هو عقد الإيجار", "is the total right?", "do you know when Eid is"])
def test_questions(text):
    assert TS.question(text)


@pytest.mark.parametrize("text", ["can you make it shorter?", "why is the total wrong? fix it", "what about March?", "shorter", "change the date",
                                  "could you add a line about parking?", "خليها أقصر"])
def test_not_questions(text):
    assert not TS.question(text)


# ------------------------------------------------------------------------------------------------ the list
def test_each_job_gets_its_tools_and_the_first_part_never_moves(tmp_path):
    lists = {}
    for i, (text, want) in enumerate([
            ("What is a lease?", []), ("Write a letter to our landlord", ["make_document", "edit_office_file", "check_document", "convert_document"]),
            ("Make an Excel budget for the move", ["make_document", "edit_office_file", "recalc_and_read", "check_workbook", "convert_document"]),
            # the Word tool stands beside every file job: the CFO's voice note asked for a board paper with the pack (26 Dec 2026)
            ("Make a 10-slide pitch deck", ["make_document", "edit_office_file", "convert_document"]),   # written by the model (owner, 26 Dec 2026)
            ("Turn notes.docx into a PDF", ["convert_document"])]):
        (tmp_path / str(i)).mkdir()
        lists[text] = say(chat(tmp_path / str(i)), text)[0]
        assert job(lists[text]) == [n for n in TS.ORDER if n in want], text
    heads = {tuple(n[:n.index(MA.FIND) + 1]) for n in lists.values()}
    assert len(heads) == 1
    head = list(heads.pop())
    assert head[:6] == BASE and head[-1] == MA.FIND and "mcp__crm__close_ticket" in head and O + "read_document" in head


def test_the_list_stays_at_the_next_question_and_an_edit_after_it_works(tmp_path):
    """It went back to a new chat's list at a plain question. The tools stand before the chat in every request, so each
    change made the provider read the whole chat again, and "should we?" about the paper had no file tools (26 Dec 2026)."""
    a = chat(tmp_path)
    assert job(say(chat(tmp_path), "What is 12 times 9?")[0]) == []                 # nothing made: no file tools
    memo = say(a, "Write a memo about the move", (O + "make_document", {"markdown": "# M\n\ntext", "filename": "Move memo.docx"}))
    assert "make_document" in job(memo[0]) and memo[0] == memo[-1]              # the same through the turn
    assert say(a, "What is 12 times 9?")[0] == memo[-1]
    assert say(a, "thanks!")[0] == memo[-1]
    edit = say(a, "change the date to 12 March", ("edit_office_file", {"path": "Move memo.docx", "in_place": True, "operations": [
        {"op": "replace_text", "find": "a", "replace": "b"}]}))
    assert {"edit_office_file", "check_document"} <= set(job(edit[0]))
    assert a.mcp.ran[-1][0] == O + "edit_office_file"
    b = chat(tmp_path)                                                              # the chat read again after a restart
    b.messages = json.loads(json.dumps(a.messages))
    assert "edit_office_file" in job(say(b, "shorter please")[0])


def test_a_picture_is_one_step_away_everywhere(tmp_path):
    img = [{"mime": "image/png", "data": "iVBORw0KGgo=", "name": "sky.png"}]
    for i, (text, im) in enumerate([("draw me a fox", None), ("make the sky purple", img), ("ارسم لي ثعلب", None), ("خلي السماء بنفسجي", img)]):
        for after_memo in (False, True):
            (d := tmp_path / f"{i}{after_memo}").mkdir()
            a = chat(d)
            if after_memo:
                say(a, "Write a memo about the move", (O + "make_document", {"markdown": "x", "filename": "Memo.docx"}))
            assert "make_image" in say(a, text, images=im)[0], text


# ------------------------------------------------------------------------------------------------ tools that are not listed
def test_a_weak_model_looks_a_tool_up_and_calls_it(tmp_path):
    a = chat(tmp_path)
    seen = say(a, "What icons fit a page about water?", (MA.FIND, {"query": "icons"}), (O + "find_icon", {"query": "water"}))
    assert O + "find_icon" not in seen[0] and O + "find_icon" in seen[1]
    assert seen[1][:len(seen[0])] == seen[0]                                      # it joins at the end
    assert '"query"' in results(a)[0] and "find_icon" in results(a)[0]             # with its parameters
    assert a.mcp.ran == [(O + "find_icon", {"query": "water"})]
    assert O + "find_icon" not in say(a, "What is 2 plus 2?")[0]


@pytest.mark.parametrize("name", ["excel_audit", O + "excel_audit", "mcp__meshpool_office__excel_audit", "functions.excel_audit"])
def test_a_call_to_a_tool_that_is_not_listed_simply_runs(tmp_path, name):
    a = chat(tmp_path)
    seen = say(a, "What is wrong with my model?", (name, {"path": "m.xlsx"}))
    assert O + "excel_audit" not in seen[0] and O + "excel_audit" in seen[1]
    assert a.mcp.ran == [(O + "excel_audit", {"path": "m.xlsx"})]


def test_a_call_written_as_text_to_a_tool_that_is_not_listed_runs_too(tmp_path):
    a = chat(tmp_path)
    say(a, "What is wrong with my model?", '<tool_call>{"name": "excel_audit", "arguments": {"path": "m.xlsx"}}</tool_call>')
    assert a.mcp.ran == [(O + "excel_audit", {"path": "m.xlsx"})]


def test_a_name_nobody_has_is_still_an_error_and_a_lookup_by_another_name_is_a_lookup(tmp_path):
    a = chat(tmp_path)
    say(a, "What is new?", ("make_coffee", {}), ("search_tools", {"query": "pdf"}))
    assert "unknown tool" in results(a)[0] and "make_pdf" in results(a)[1] and not a.mcp.ran


@pytest.mark.parametrize("words, tool", [
    ("make a word document", "make_document"), ("powerpoint", "make_deck"), ("convert to pdf", "convert_document"), ("schedule a reminder", "schedule_task"),
    ("logo of a company", "company_logo"), ("تحويل ملف", "convert_document"), ("عرض تقديمي", "make_deck"), ("edit a workbook", "edit_office_file"),
    ("trace a cell", "excel_trace"), ("make_pdf", "make_pdf"), ("open a website", "browser_open"), ("forget something", "memory_forget")])
def test_the_lookup_finds_by_meaning(tmp_path, words, tool):
    a = chat(tmp_path)
    say(a, "What is new?", (MA.FIND, {"query": words}))
    first = results(a)[0].split("\n\n")[1].splitlines()[0]
    assert first.endswith(tool), results(a)[0][:300]


def test_every_tool_the_chat_had_before_is_listed_or_named_in_the_lookup(tmp_path):
    a = chat(tmp_path)
    say(a, "What is new?")
    tools = a.tool_schemas()
    index = next(t for t in tools if t["function"]["name"] == MA.FIND)["function"]["description"]
    for n in a.mcp.tools:
        if not n.endswith("run_subtasks"):
            assert n in [t["function"]["name"] for t in tools] or n.rsplit("__", 1)[-1] in index, n


def test_the_same_steps_ask_the_person_whether_the_tool_was_listed_or_not(tmp_path):
    """The card depends on the tool and its arguments, never on the list."""
    asked = {}
    for listed in (True, False):
        (d := tmp_path / str(listed)).mkdir()
        got = []
        a = Agent(str(d), mode="ask", profile="work", emit=lambda e: None,
                  approve=lambda *x: (got.append(str(x[:2])), ("yes", ""))[1])
        a.set_route(Route(spec="data", family="data", base="work", profile="core", settings=PR.settings("core")), "x")
        a.chat_mode, a.mcp = True, Servers()
        steps = [(O + "make_document", {"markdown": "x", "filename": "../../elsewhere/Memo.docx"}), (H + "schedule_task", {
            "name": "News", "prompt": "news", "cron": "0 8 * * 1"}), ("shell", {"command": ["bash", "-lc", "rm -rf work"]})]
        say(a, "Write a memo, and remind me every Monday" if listed else "What is new?", *steps)
        asked[listed] = [g.replace(str(d), "").replace(f" in {listed}:", " in here:") for g in got]
    assert asked[True] == asked[False] and asked[True]


def test_something_added_while_it_works_brings_its_tools(tmp_path):
    a = chat(tmp_path)
    say(a, "Write a memo about the move")
    before = [t["function"]["name"] for t in a.tool_schemas()]
    TS.add(a, "also make a deck for the board")
    after = [t["function"]["name"] for t in a.tool_schemas()]
    assert after[:len(before)] == before and "edit_office_file" in job(after)


def test_a_conversion_is_told_to_convert_and_nothing_else():
    assert "convert_document" in TS.note("Turn Interview notes.docx into a PDF")
    assert not TS.note("Write a memo and save it as a PDF") and not TS.note("What is a PDF?")


# ------------------------------------------------------------------------------------------------ faults 7 and 8
def test_a_long_text_with_a_correction_further_down_is_not_the_same_call(tmp_path):
    """Fault 7: only the first 600 characters were compared, so the corrected memo was called a repeat."""
    a = chat(tmp_path)
    text = "The office moves in March. " * 60                                # a connected app: meshpool's own office tools get no such note
    say(a, "Close the ticket about the move", *[("mcp__crm__close_ticket", {"note": text + end})
                                            for end in ("Crates come on Monday.", "Crates come on Tuesday.", "Crates come on Tuesday.")])
    first, second, third = results(a)
    assert MA.REPEAT.strip() not in second and MA.REPEAT.strip() in third


def test_a_corrected_save_under_a_taken_name_replaces_the_first_one(tmp_path, monkeypatch):
    """Fault 8: the folder has an "Office move memo.docx" already, so this one is "v2"; its correction went to "v3"."""
    from meshpool_harness.agent import office_mcp_server as S
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(S, "_project", lambda: tmp_path / "work")
    (tmp_path / "work").mkdir()
    (tmp_path / "work" / "Office move memo.docx").write_text("the person's own")
    monkeypatch.setattr(S, "_WROTE", {})
    S._CALL.asked = "Write a one page memo about moving the office"
    try:
        first = S._dest("Office move memo.docx", "document.docx", ".docx")
        first.write_text("one")
        again = S._dest("Office move memo.docx", "document.docx", ".docx")
        assert first.name == "Office move memo v2.docx" and again == first
        other = S._dest("Moving day checklist.docx", "document.docx", ".docx")
        other.write_text("two")
        assert other != first
        S._CALL.asked = "Now a second memo about parking"                    # another message: another file
        assert S._dest("Office move memo.docx", "document.docx", ".docx") not in (first, other)
    finally:
        S._CALL.asked = ""


# ------------------------------------------------------------------------------------------------ from the review
def test_a_chat_goes_from_a_memo_to_a_workbook_to_a_question_and_back(tmp_path):
    a = chat(tmp_path)
    say(a, "Write a memo about the move", (O + "make_document", {"markdown": "x", "filename": "Memo.docx"}))
    assert "recalc_and_read" in job(say(a, "Make an Excel budget from it", (O + "edit_office_file", {"path": "Budget.xlsx", "operations": []}))[0])
    assert "check_workbook" in job(say(a, "What is 12 times 9?")[0])
    assert "check_workbook" in job(say(a, "shorter")[0])                           # the file it worked on last
    assert "check_document" in job(say(a, "in the memo change the date")[0])
    deck = job(say(a, "and now as a deck")[0])
    assert "edit_office_file" in deck and "make_deck" not in deck                   # the model writes it (26 Dec 2026)


def test_plan_mode_does_not_run_a_document_tool_called_by_its_short_name(tmp_path):
    a = chat(tmp_path)
    say(a, "What is a lease?")
    a.plan = True
    say(a, "Write a memo", ("make_document", {"markdown": "x", "filename": "P.docx"}))
    assert results(a)[0].startswith("ERROR: ") and not a.mcp.ran
    say(a, "Write a memo", (O + "make_document", {"markdown": "x", "filename": "P.docx"}))
    assert "not available in plan mode" in results(a)[1] and not a.mcp.ran


# ------------------------------------------------------------------------------------------------ from the second review
@pytest.mark.parametrize("mode", ["ask", "auto"])
def test_plan_mode_does_not_start_an_office_engine(tmp_path, mode):
    """The list of an earlier building message must not let office_task run once the chat plans."""
    asked, ran = [], []
    a = chat(tmp_path, approve=lambda *x: (asked.append(x[0]), ("yes", ""))[1])
    a.mode, a._office = mode, lambda args: (ran.append(args), ("ENGINE RAN", True))[1]
    task = ("office_task", {"engine": "slides", "request": "A one slide deck on tea", "brief_ok": True, "slides": 1})
    say(a, "What is a lease?", task)
    assert len(ran) == 1 and len(asked) == (mode == "ask")   # building: it is there, though not listed, and asks as ever
    a.plan = True
    say(a, "Write a memo", task)
    assert len(ran) == 1 and len(asked) == (mode == "ask") and "unknown tool" in results(a)[-1]


@pytest.mark.parametrize("who", ["_delegate_depth", "_is_grader"])
def test_a_sub_agent_or_a_checker_gets_no_engine_its_own_list_leaves_out(tmp_path, who):
    a, ran = chat(tmp_path), []
    a._office = lambda args: (ran.append(args), ("ENGINE RAN", True))[1]
    setattr(a, who, 1)
    a._tool_names = lambda: list(BASE[:3])
    say(a, "What is a lease?", ("office_task", {"engine": "slides", "request": "A deck on tea", "brief_ok": True, "slides": 1}))
    assert not ran and "unknown tool" in results(a)[0]


@pytest.mark.parametrize("ask", ["Make a pitch deck for our coffee shop", "Write a memo about the move", "Write a report on tea"])
def test_without_the_office_server_the_engine_is_listed(tmp_path, ask):
    a = chat(tmp_path)
    a.mcp = None
    assert "office_task" in say(a, ask)[0]
    assert "office_task" not in say(a, "What is 12 times 9?")[0]


@pytest.mark.parametrize("ask, back, answer, tool", [
    ("Make a pitch deck for our coffee shop", "Who will see it?", "investors", "edit_office_file"),
    ("Make a pitch deck for our coffee shop", "How many slides?", "10", "edit_office_file"),
    ("Make a pitch deck for our coffee shop", "Who will see it?", "What do you suggest?", "edit_office_file"),
    ("Make a pitch deck for our coffee shop", "I made a start.", "continue", "edit_office_file"),
    ("Write a letter to my landlord", "What is it about?", "the heating is broken", "make_document"),
    ("Make an Excel budget for the move", "Which months?", "January to March", "recalc_and_read"),
    ("Write a memo about the move", "Shall I go ahead?", "yes", "make_document"),
    ("Write a memo about the move", "Shall I go ahead?", "great", "make_document"),
    ("Remind me every Monday to call Tom", "What time?", "at 9", "schedule_task"),
    ("اكتب خطاب للمالك", "عن ماذا؟", "عن التدفئة", "make_document")])
def test_the_answer_to_a_question_keeps_the_tools_of_the_job(tmp_path, ask, back, answer, tool):
    a = chat(tmp_path)
    say(a, ask, back)
    assert tool in job(say(a, answer)[0])


def test_two_questions_later_the_job_is_still_known(tmp_path):
    a = chat(tmp_path)
    say(a, "Make a pitch deck for our coffee shop", "Who will see it?")
    say(a, "What do you suggest?", "Investors. Is that fine?")
    assert "edit_office_file" in job(say(a, "ok fine")[0])


@pytest.mark.parametrize("text", [
    "do it again but for March", "have it ready for signature", "can we have the date changed to 12 March?", "is it possible to make it shorter?",
    "are you able to add a table?", "when the move is Friday 12 March, not 19", "هل يمكنك جعلها أقصر؟", "ممكن تخليها أقصر؟", "why don't you add a table?",
    "why is there no date?", "is the total right?", "what if it was shorter?", "fix this:\n- the date is 12 March\n- the total is 40",
    "add a picture of the office to it"])
def test_a_follow_up_in_the_form_of_a_question_keeps_the_editor(tmp_path, text):
    a = chat(tmp_path)
    say(a, "Write a memo about the move", (O + "make_document", {"markdown": "x", "filename": "Memo.docx"}))
    assert {"edit_office_file", "make_document"} <= set(job(say(a, text)[0]))


def test_the_last_slide_again(tmp_path):
    a = chat(tmp_path)
    say(a, "Make a pitch deck", (O + "make_deck", {"brief": "x"}))
    assert {"edit_office_file", "make_deck"} <= set(job(say(a, "do the last slide again")[0]))


@pytest.mark.parametrize("text", [
    "هل يمكنك كتابة رسالة إلى البنك؟", "What I need is a two page memo on parking", "When you have finished, write a memo", "Do the letter for Tom",
    "Can you tell me the total and put it in a memo?", "would you write me a letter?", "may I have a letter for the bank?"])
def test_a_polite_first_message_gets_the_document_tool(text):
    assert not TS.question(text) and "document" in TS.kinds(text)


@pytest.mark.parametrize("text", ["How do I write a cover letter?", "what\u2019s the capital of France?", "how much is 40 dollars in euro", "12 times 9?",
                                  "should I write a letter to my landlord?", "explain what a cover letter is", "كيف اكتب خطاب", "why do cats purr"])
def test_plain_questions_still_get_none(tmp_path, text):
    assert TS.question(text) and job(say(chat(tmp_path), text)[0]) == []


@pytest.mark.parametrize("text", ["Translate this to Arabic", "Shorten this", "Proofread this", "Rewrite this in a friendlier tone", "Make it shorter",
                                  "Fix the typos", "Correct the total", "Change the date to 12 March", "ترجم هذا للانجليزي", "صحح الاخطاء"])
def test_a_file_sent_with_a_short_edit_gets_the_editor(tmp_path, text):
    a = chat(tmp_path)
    sent = text + ("\n\nAttached files (in meshpool's attachments for this chat): /h/att/Client letter.docx\n\nThe user's own file is at: "
                   "/h/Client letter.docx. Read the attached copy; do not search for it.")
    assert {"edit_office_file", "check_document"} <= set(job(say(a, sent)[0]))


def test_the_slides_engine_is_offered_only_for_a_company_look(tmp_path, monkeypatch):
    """A finance chat listed office_task with "use it for slide decks": the model handed over a buyout case it had worked out,
    and the engine drew a buyout of its own, in another currency (27 Dec 2026). A new deck is written by the model."""
    from meshpool_harness import chat_text as CHAT
    from meshpool_harness.agent import toolset as TS
    from meshpool_harness.core import tools as T
    whole = T.SCHEMAS["office_task"]["function"]
    mine = TS._data_only(T.SCHEMAS["office_task"])["function"]
    assert mine["parameters"]["properties"]["engine"]["enum"] == ["data"] and "slides.md" in mine["description"]
    assert set(mine["parameters"]["properties"]) == {"engine", "request", "files"} and mine["parameters"]["required"] == ["engine", "request"]
    assert whole["parameters"]["properties"]["engine"]["enum"] == ["slides", "data"]          # the whole one is not touched
    a = chat(tmp_path)
    say(a, "Build an LBO model from this")
    assert a._tools_rest["office_task"]["function"]["parameters"]["properties"]["engine"]["enum"] == ["data"]
    assert "slides.md" in a._lazy.search([], "powerpoint")
    monkeypatch.setattr(CHAT, "company_look", lambda: True)
    b = chat(tmp_path)
    say(b, "Build an LBO model from this")
    assert "slides" in b._tools_rest["office_task"]["function"]["parameters"]["properties"]["engine"]["enum"]
    assert "slides.md" not in b._lazy.search([], "powerpoint")


# ------------------------------------------------------------------------------------------------ after the app was closed
def _call(tool, **args):
    return {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": tool, "arguments": json.dumps(args)}}]}


def _reopened(text, *said):
    import types
    ag = types.SimpleNamespace(messages=[{"role": "user", "content": m} if isinstance(m, str) else m for m in said], root="/nonexistent")
    TS.start(ag, text)
    return {"recalc_and_read", "check_workbook"} <= ag._tools_for


MEMO = ("and a one page memo", _call(O + "make_document", filename="Memo.docx", markdown="x"), {"role": "assistant", "content": "The memo is ready."})


@pytest.mark.parametrize("text", ["make capex 4,500 from 2028 on, only the model", "what is net debt if staff cost grows 7%?"])
@pytest.mark.parametrize("step", [
    _call(O + "recalc_and_read", path="Model.xlsx"), _call(O + "edit_office_file", path="Model.xlsx", operations=[]),
    _call(O + "edit_office_file", operations=[{"op": "set_cell", "value": "see Memo.docx"}], path="النموذج \"1\".xlsx"),
    _call("exec_command", cmd="python - <<'EOF'\nimport openpyxl\nwb = openpyxl.Workbook()\nwb.save(\"Model.xlsx\")\nEOF"),
    _call("exec_command", cmd="python -c 'out = \"Model.xlsx\"; wb.save(out)'")])
def test_a_workbook_made_before_the_memo_keeps_its_tools_after_a_restart(text, step):
    assert _reopened(text, "Build me a 5 year model in excel", step, {"role": "assistant", "content": "Done."}, *MEMO)


def test_steps_that_were_shortened_away_count_by_their_note():
    from meshpool_harness.agent import compaction as CP
    note = CP.MARK + " ...]\nBuilt Model.xlsx with five years.\nFiles changed: build.py"
    assert _reopened("make capex 4,500 from 2028 on", note, *MEMO)


@pytest.mark.parametrize("step", [
    _call(O + "read_document", path="Costs.xlsx"), _call("exec_command", cmd="python -c 'import pandas as pd; print(pd.read_excel(\"Costs.xlsx\"))'"),
    _call("exec_command", cmd="python -c 'd = pd.read_excel(\"Costs.xlsx\"); open(\"costs.txt\", \"w\").write(str(d))'"),
    _call(O + "edit_office_file", path="Memo.docx", operations=[{"op": "replace_text", "find": "a", "replace": "see Costs.xlsx"}])])
def test_a_workbook_that_was_only_read_or_named_brings_none(step):
    assert not _reopened("change the date", "what does Costs.xlsx say?", step, {"role": "assistant", "content": "Costs are 5."}, *MEMO)


def test_a_chat_without_files_keeps_its_short_list():
    assert not _reopened("and in French?", "what is a lease?", {"role": "assistant", "content": "A contract."})


# ---- a chat in the person's folder after a restart: it has the office tools only once it made or changed such a file (1 Jan 2027)
SCRIPT = "import openpyxl\nwb = openpyxl.Workbook()\nwb.save('{}')\n"


@pytest.mark.parametrize("there, step, on", [
    ("Jobs 2026.xlsx", _call("exec_command", cmd="python - <<'EOF'\n" + SCRIPT.format("Jobs 2026.xlsx") + "EOF"), True),
    ("الأعمال.xlsx", _call("exec_command", cmd="cat > /tmp/j.py <<'EOF'\n" + SCRIPT.format("الأعمال.xlsx") + "EOF\npython /tmp/j.py"), True),
    ("out/Jobs.xlsx", _call("write_file", path="make.py", content=SCRIPT.format("out/Jobs.xlsx")), True),
    ("", _call(O + "edit_office_file", path="Letter.docx", operations=[]), True),
    ("Jobs.xlsx", "[Earlier steps of this task were summarized ...]\nBuilt Jobs.xlsx with five firms.", True),
    ("", "[Earlier steps of this task were summarized ...]\nAdded an export that writes report.xlsx.", False),
    ("", _call("write_file", path="export.py", content=SCRIPT.format("report.xlsx")), False),
    ("tests/fixtures/report.xlsx", _call("write_file", path="export.py", content=SCRIPT.format("report.xlsx")), False),
    ("out/5/report.xlsx", _call("write_file", path="make.py", content="from pathlib import Path\nOUT = Path('out') / '5'\nwb.save(OUT / 'report.xlsx')"), True),
    ("", _call("exec_command", cmd="cat > export.py <<'EOF'\n" + SCRIPT.format("report.xlsx") + "EOF"), False),
    ("Costs.xlsx", _call(O + "read_document", path="Costs.xlsx"), False),
    ("Costs.xlsx", _call("exec_command", cmd="python -c 'import pandas as pd; print(pd.read_excel(\"Costs.xlsx\"))'"), False),
    ("Costs.xlsx", _call("exec_command", cmd="pytest -q"), False)])
def test_a_folder_chat_has_the_office_tools_again_only_for_a_file_it_made(tmp_path, monkeypatch, there, step, on):
    if there:
        (tmp_path / there).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / there).write_bytes(b"x")
    a = core.Agent(str(tmp_path), profile="code")
    monkeypatch.setattr(core.Agent, "_turn", lambda *x, **k: "")
    a.messages += [{"role": "user", "content": "go on"} if not isinstance(step, str) else {"role": "user", "content": step},
                   *([step] if not isinstance(step, str) else []), {"role": "assistant", "content": "Done."}]
    a.send("make me a second sheet with the totals per firm, sorted by cost")
    assert bool(a.office_on) is on
