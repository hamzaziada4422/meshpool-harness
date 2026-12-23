"""Ordinary requests that a refusal rule stopped in the running app, seen on 23 December 2026 (docs/plan/swarm/parity.md).
A file read or changed with a script is no longer refused: the call runs and a note after it names the tool."""
import json

import pytest

from meshpool_harness.agent.core import Agent


@pytest.fixture
def chat(tmp_path):
    a = object.__new__(Agent)
    a.chat_mode, a.profile, a.root, a.messages = True, "work", str(tmp_path), []
    a._offered_tool = lambda suffix: "office" + suffix if suffix in ("__read_document", "__edit_office_file") else ""
    return a


def note(chat, command, out="[exit 0]\nok"):
    return chat._file_note("bash", {"function": {"name": "bash", "arguments": json.dumps({"command": command})}}, {}, out)


@pytest.mark.parametrize("command", [
    "python3 -m zipfile -c both.zip 'Annual memo.docx' 'Annual memo.pdf'",
    "python3 -m zipfile --create both.zip memo.docx budget.xlsx",
    "python3 -c \"import zipfile; z = zipfile.ZipFile('both.zip', 'w'); z.write('memo.docx'); z.close()\"",
    "zip both.zip memo.docx deck.pptx",
    "unzip received.zip -d received && ls received/*.docx",
    "unzip -l both.zip | grep memo.docx",
])
def test_packing_and_unpacking_office_files_is_not_reading_them(chat, command):
    assert chat._engine_only("bash", {"command": command}) == "" and note(chat, command) == ""


@pytest.mark.parametrize("command", [
    "unzip -p memo.docx word/document.xml",
    "python3 -c \"import docx; print(docx.Document('memo.docx').paragraphs[0].text)\"",
])
def test_a_command_that_only_reads_one_runs_and_the_reader_is_named_once(chat, command):
    assert chat._engine_only("bash", {"command": command}) == ""
    said = note(chat, command)
    assert "office__read_document" in said and "Not run" not in said
    assert note(chat, command) == "", "said once in a chat"
    assert note(chat, command, "[exit 1]\nNo such file") == ""
