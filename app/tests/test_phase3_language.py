"""Phase 3, item 1: the reply comes in the user's language. A real run (DeepSeek V4.1 Flash, Nov 2026) answered the
English follow-up "I don't want any gray text ever, and make the funnel look better" in Chinese. The system prompt
now says "Reply, first line included, in the user's language.", and a finish check (a character count, no model call) sends a
reply mostly in another script back once, before the turn ends.

Each test fails on the code before the change. No network and no paid model: the model is a script."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import config as C  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402

ASK1 = "Make a slide that shows the TAM, SAM, and SOM, like a final slide of the market for SME lending in Egypt"
ASK2 = "I don't want any gray text ever, and make the funnel look better"
# the live run's final reply (phase2-e2e/turn2.jsonl), its first two paragraphs
ZH = ("刚刚重建了幻灯片 1。**`egypt-sme-lending-tam-sam-som (updated).pptx`** 中的变化：\n\n"
      "- **无灰色文字。** 每个字现在要么是近黑色，要么是白色位于深海军蓝填充上，要么是强海军蓝或强调色。这包括来源行、"
      "底部说明以及小的百分比标签（24%、8.0%、90%、43%、75%）。\n"
      "- **更好的漏斗。** 三个层级现在是一个清晰、均匀的分层，从深海军蓝 TAM 到更亮的 SAM 再到强调色 SOM，并用突出的 "
      "US$56.8bn、US$13.7bn 和 US$1.1bn 数字展示。")
EN = "Rebuilt slide 1 in egypt-sme-lending-tam-sam-som (updated).pptx: no gray text, and the tiers are now circles."


# ---------- the detector -----------------------------------------------------------------------------------------------
def test_the_live_reply_is_caught_and_named():
    from meshpool_harness import replytext as RT
    assert RT.wrong_language([ASK1, ASK2], ZH) == ("English", "Chinese")
    note = RT.language_nudge("English", "Chinese")
    assert note.startswith("[meshpool] ") and "in English" in note and "—" not in note


@pytest.mark.parametrize("users,reply", [
    ([ASK1, ASK2], EN),                                                          # same language
    ([ASK1], "Built the slide. The Chinese name 埃及中小企业 is on the cover as you gave it."),   # a quote, not the reply
    (["Translate the summary into Chinese"], "摘要：埃及中小企业贷款市场规模为五百六十八亿美元，其中可服务市场为一百三十七亿美元。"),
    (["Write the reply in Japanese please"], "スライドを作りました。灰色の文字はありません。"),
    (["请把这段话翻译成英文：市场很大"], "The market is large, and it is growing fast."),   # asked for a translation
    (["请做一张幻灯片", "Use English on the slide"], "Done, the slide is in English as you asked, with all three tiers."),
    (["ok"], ZH),                                                                # too little to tell
    ([ASK1], '{"tiers": ["总可用市场", "可服务市场"]}'),                          # a machine answer
    ([ASK1], "```\n这是代码里的注释，不是回复的语言，所以不算在内，也不会让检查误判。\n```\nDone, the script is saved."),
])
def test_no_false_alarm(users, reply):
    from meshpool_harness import replytext as RT
    assert RT.wrong_language(users, reply) is None


def test_other_scripts_both_ways():
    from meshpool_harness import replytext as RT
    assert RT.wrong_language(["请做一张关于埃及中小企业贷款市场的幻灯片"],
                             "Done. I built the slide with the TAM, SAM and SOM and saved it in your folder.") == \
        ("Chinese", "English")
    got = RT.wrong_language(["Bonjour, fais une diapositive sur le marché du crédit"],
                            "Готово. Я сделал слайд о рынке кредитов и сохранил его в папке проекта.")
    assert got == ("the language of their messages", "Cyrillic script")
    assert "user's language" in RT.language_nudge(*got)


def test_the_prompt_says_it():
    from meshpool_harness import assistant as A
    assert A.LANGUAGE == "Reply, first line included, in the user's language." and A.LANGUAGE in A.PLAIN
    assert "in the user's language" in A.LEAN_RULES and len(A.LEAN_RULES) <= 450


# ---------- the finish check ------------------------------------------------------------------------------------------
@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    for k, v in {"MESHPOOL_HOME": str(tmp_path / "home"), "MESHPOOL_MCP": str(tmp_path / "none.json"),
                 "MESHPOOL_API_KEY": "k", "MH_LOOK_REVIEW": "0", "MH_GRADER": "0"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("MH_FINISH_CHECK", raising=False)
    C.ensure_home()
    proj = tmp_path / "proj"
    proj.mkdir()
    return proj


def _nudges(a):
    from tests.test_look_review import text_of
    return [text_of(m) for m in a.messages if m.get("role") == "user"
            and text_of(m).startswith("[meshpool] The user writes in")]


def test_a_reply_in_another_language_is_sent_back_once(env, monkeypatch):
    from tests.test_look_review import Model, agent
    m = Model(monkeypatch, [ZH, EN])
    a, _ = agent(env)
    final = a.send(ASK2)
    got = _nudges(a)
    assert len(got) == 1 and "in English" in got[0], got
    assert final == EN and len(m.bodies) == 2
    assert "in the language the person writes in from the first line" in json.dumps(m.bodies[0]["messages"][0])   # Work chats


def test_only_the_users_own_words_count(env, monkeypatch):
    """meshpool's own notes to the model are English: in a chat the user writes in Chinese they must not make an
    answer in Chinese look wrong."""
    from tests.test_look_review import Model, agent
    m = Model(monkeypatch, [ZH])
    a, _ = agent(env)
    a.messages.append({"role": "user", "content": "Look at what you made, as the person who will use it. " * 4})
    assert a.send("请把幻灯片里的灰色文字都改成黑色，并让漏斗更好看") == ZH
    assert _nudges(a) == [] and len(m.bodies) == 1
    a._user_said = []
    a.messages.append({"role": "user", "content": "[Added by the user while you were working] " + ASK2})
    assert a._user_texts() == [ASK2]


def test_it_asks_once_then_ends(env, monkeypatch):
    from tests.test_look_review import Model, agent
    m = Model(monkeypatch, [ZH, ZH, ZH])
    a, _ = agent(env)
    a.send(ASK2)
    assert len(_nudges(a)) == 1 and len(m.bodies) == 2


def test_off_with_the_finish_checks(env, monkeypatch):
    from tests.test_look_review import Model, agent
    monkeypatch.setenv("MH_FINISH_CHECK", "0")
    m = Model(monkeypatch, [ZH, EN])
    a, _ = agent(env)
    assert a.send(ASK2) == ZH and _nudges(a) == [] and len(m.bodies) == 1


def test_a_sub_agent_answers_in_the_chats_language(env, monkeypatch):
    """A sub-agent's task is written by the model; its report reaches the user through the chat. It is held to the
    language the user typed in the chat, not to its own task text."""
    from tests.test_look_review import agent
    top, _ = agent(env)
    top._user_said = [ASK2]
    top.messages.append({"role": "user", "content": "[meshpool] Every tool call in this turn failed"})
    sub, _ = agent(env)
    sub._delegate_top, sub._delegate_depth, sub.reports_to_agent = top, 1, True
    sub.messages.append({"role": "user", "content": "请检查幻灯片里的灰色文字"})
    assert sub._user_texts() == [ASK2]
    from meshpool_harness import replytext as RT
    assert RT.wrong_language(sub._user_texts(), ZH) == ("English", "Chinese")
