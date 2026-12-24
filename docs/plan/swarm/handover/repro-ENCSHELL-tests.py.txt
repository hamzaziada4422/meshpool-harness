"""G8, the shell: a Work chat is asked to change one word in a text file in an old encoding, and the model writes the
file with a command (python, sed, a here-document) instead of apply_patch. No model is called: it is scripted.

The person's letters must survive whatever the model wrote. A file is fine when it holds the changed text in its own
encoding, or when it is byte for byte what it was and the model was told so (it can then try again the right way)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from meshpool_harness.agent import core  # noqa: E402
from test_rescore2_behaviour import _idle, chat, home  # noqa: E402,F401

ARABIC = ("Draft: تقرير المبيعات الشهري\nزار المدير مدينة القاهرة يوم الأحد ثم كتب الملاحظات التالية عن العمل والموظفين.\n"
          "المجموع 1250 جنيه\n")
FRENCH = "Draft: Rapport des ventes\nLe café du théâtre a coûté 35 € à l'été dernier, très élevé.\nTotal 1250\n"
TABLE = "Status,المدينة,المبلغ\nDraft,القاهرة,1250\nDone,الإسكندرية,990.5\nDone,المنصورة,120\n"
PAGE = ('<!doctype html><html dir="rtl"><head><meta charset="windows-1256"><title>Draft</title></head><body>'
        "<p>أهلا بكم في مدينة القاهرة، هذا هو الموقع الرسمي للشركة.</p></body></html>\n")
FILES = {"report.txt": ("cp1256", b"", ARABIC), "sales.csv": ("cp1256", b"", TABLE), "page.html": ("cp1256", b"", PAGE),
         "rapport.txt": ("cp1252", b"", FRENCH), "unicode.txt": ("utf-16-le", b"\xff\xfe", ARABIC)}


def _python(name: str, read: str, write: str) -> str:
    return (f"python3 - <<'PY'\ns = open({name!r}, {read}).read()\n"
            f"open({name!r}, 'w', {write}).write(s.replace('Draft', 'Final'))\nPY")


def _command(how: str, name: str) -> str:
    enc, mark, text = FILES[name]
    utf8 = "encoding='utf-8'"
    if how == "sed":                                    # GNU sed's -i takes no suffix, the one on a Mac needs one
        return f"sed -i.bak '2s/.*/الجيزة جديدة/' {name} && rm {name}.bak"
    if how == "here-document":
        return f"cat > {name} <<'EOF'\n{text.replace('Draft', 'Final')}EOF"
    own = f"encoding={('utf-16' if mark else enc)!r}"
    return _python(name, {"replace": utf8 + ", errors='replace'", "ignore": utf8 + ", errors='ignore'",
                          "latin-1": "encoding='latin-1'", "right": own, "kept": own}[how], own if how == "kept" else utf8)


def _change(chat, monkeypatch, name: str, cmd: str):  # noqa: F811
    """One Work message whose model runs cmd. Returns (the chat, what the model was told by the step)."""
    A, proj, made = chat
    enc, mark, text = FILES[name]
    (proj / name).write_bytes(mark + text.encode(enc))
    told = []

    def fake(self_, base, key, body, stream):
        told[:] = [str(m.get("content")) for m in body["messages"] if m.get("role") == "tool"]
        msg = {"role": "assistant", "content": "I changed the word."}
        if not told:
            names = {t["function"]["name"] for t in body["tools"]}
            tool, args = ("shell", {"command": ["bash", "-lc", cmd]}) if "shell" in names else ("exec_command", {"cmd": cmd})
            msg = {"role": "assistant", "content": None, "tool_calls": [
                {"id": "c0", "type": "function", "function": {"name": tool, "arguments": json.dumps(args)}}]}
        return {"choices": [{"message": msg, "finish_reason": "tool_calls" if msg.get("tool_calls") else "stop"}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 3}}, False
    monkeypatch.setattr(core.Agent, "_post", fake)
    v = A.create({"kind": "cowork", "harness": "meshpool-work", "mode": "auto", "workdir": str(proj),
                  "model": "deepseek-v4.1-flash"})
    made.append(v["id"])
    s = A.LIVE[v["id"]]
    s.send(f"Change one word in {name}: Draft should be Final")
    _idle(s)
    assert told, "the command did not run"
    return s, told[0]


@pytest.mark.parametrize("name", list(FILES))
@pytest.mark.parametrize("how", ["replace", "latin-1", "right", "here-document"])
def test_the_letters_and_the_encoding_survive_a_shell_edit(chat, monkeypatch, name, how):  # noqa: F811
    _s, told = _change(chat, monkeypatch, name, _command(how, name))
    enc, mark, text = FILES[name]
    before, want = mark + text.encode(enc), mark + text.replace("Draft", "Final").encode(enc)
    now = (chat[1] / name).read_bytes()
    assert now == want or (now == before and name in told), (now[:80], told)


@pytest.mark.parametrize("name", ["report.txt", "sales.csv", "unicode.txt"])
def test_a_line_added_in_utf8_does_not_leave_two_encodings_in_one_file(chat, monkeypatch, name):  # noqa: F811
    _s, told = _change(chat, monkeypatch, name, _command("sed", name))
    enc, mark, text = FILES[name]
    now = (chat[1] / name).read_bytes()
    assert "الجيزة جديدة".encode() not in now, (now[:120], told)


@pytest.mark.parametrize("name", ["report.txt", "rapport.txt", "sales.csv"])
def test_letters_that_vanished_are_said(chat, monkeypatch, name):  # noqa: F811
    """errors="ignore" leaves plain ASCII, which may be what was asked for: the model is told, at least."""
    _s, told = _change(chat, monkeypatch, name, _command("ignore", name))
    enc, mark, text = FILES[name]
    assert (chat[1] / name).read_bytes() == mark + text.encode(enc) or name in told, told


# ---- what works today and must stay
@pytest.mark.parametrize("name", list(FILES))
def test_a_command_that_keeps_the_encoding_is_left_alone_and_undo_restores_it(chat, monkeypatch, name):  # noqa: F811
    s, told = _change(chat, monkeypatch, name, _command("kept", name))
    enc, mark, text = FILES[name]
    f = chat[1] / name
    assert f.read_bytes() == mark + text.replace("Draft", "Final").encode(enc) and name not in told
    s.revert(s.cp.turns()[-1]["n"])
    assert f.read_bytes() == mark + text.encode(enc)


def test_a_file_the_person_wants_in_utf8_becomes_utf8(chat, monkeypatch):  # noqa: F811
    _change(chat, monkeypatch, "report.txt", "iconv -f cp1256 -t utf-8 report.txt > n && mv n report.txt")
    assert (chat[1] / "report.txt").read_bytes() == ARABIC.encode()


def test_a_translation_into_english_is_left_alone(chat, monkeypatch):  # noqa: F811
    text = "Final: monthly sales report\nThe manager visited Cairo on Sunday.\nTotal 1250 pounds\n"
    _s, told = _change(chat, monkeypatch, "report.txt", f"cat > report.txt <<'EOF'\n{text}EOF")
    assert (chat[1] / "report.txt").read_bytes() == text.encode() and "report.txt" not in told
