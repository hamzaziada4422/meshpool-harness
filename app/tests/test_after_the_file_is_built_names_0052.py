"""B3, 0.0.52: which file is the finished one, by name: Arabic and spaced names, dashes, a file of the same name in
another folder, and a second chat with the same file. Scripted, no model calls."""
from __future__ import annotations

import pytest

from tests.test_after_the_file_is_built_0052 import (  # noqa: F401 - chat is a fixture
    CHECK, READ, STOP, WRAP, _office, _stopped, chat)
from tests.test_fix_tokens_agent import _agent


@pytest.mark.parametrize("name", ["عرض الشاي.pptx", "Q3 v1.2 plan.pptx", "Tea - market.pptx", "l'été (2).pptx",
                                  "sub dir/tea x.pptx", "model.xlsm"])
def test_the_finished_file_is_known_whatever_its_name(chat, name):
    chat.says["make_deck"] = WRAP % f"Files:\n- {name}\nSaved as: {name} (the file the user asked for; edit this one)."
    chat.call(_office("make_deck", request="another one"))
    look = _office("check_deck", path=name)
    assert _stopped(chat, look, look, look) == [False, False, True]


def test_a_file_of_the_same_name_in_another_folder_is_another_file(chat):
    old = chat.a.root / "old" / "tea.pptx"
    old.parent.mkdir()
    old.write_bytes(b"last year's deck")
    assert _stopped(chat, *[_office("read_document", path="old/tea.pptx")] * 4) == [False] * 4


def test_another_chat_has_its_own_count(chat, tmp_path_factory, monkeypatch):
    other, g = _agent(tmp_path_factory.mktemp("other"), "work"), {}
    monkeypatch.setattr(other, "_guarded_tool_inner", lambda c, g, cut=False: "[exit 0]\nok")
    assert _stopped(chat, CHECK, READ, CHECK) == [False, False, True]
    assert not [1 for _ in range(4) if STOP in other._guarded_tool(CHECK, g)]
