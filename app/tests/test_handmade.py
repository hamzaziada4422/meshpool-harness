"""agent/handmade.py: what the person changed by hand stays when a model writes the old text again, with any tool."""
import json
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from meshpool_harness.agent import core, handmade as HM  # noqa: E402

BASE = "Dear Mr Hill,\n\nThe work starts on 3 March.\nThe price is 4,200 EUR.\n\nCall 02 5550 100.\n\nSara\n"


@pytest.mark.parametrize("person,model,want,clash", [
    (("5550 100", "5550 999"), ("Dear", "Hello"), "Hello Mr Hill,\n\nThe work starts on 3 March.\nThe price is 4,200 EUR.\n\nCall 02 5550 999.\n\nSara\n", False),
    (("Mr", "Ms"), ("Dear", "Hello"), "Hello Ms Hill,\n\nThe work starts on 3 March.\nThe price is 4,200 EUR.\n\nCall 02 5550 100.\n\nSara\n", False),
    (("Sara\n", "Sara\nHead of sales\n"), ("3 March", "10 April"), "Dear Mr Hill,\n\nThe work starts on 10 April.\nThe price is 4,200 EUR.\n\nCall 02 5550 100.\n\nSara\nHead of sales\n", False),
    (("The price is 4,200 EUR.\n", ""), ("Dear", "Hello"), "Hello Mr Hill,\n\nThe work starts on 3 March.\n\nCall 02 5550 100.\n\nSara\n", False),
    (("3 March", "5 March"), ("3 March", "10 April"), "Dear Mr Hill,\n\nThe work starts on 10 April.\nThe price is 4,200 EUR.\n\nCall 02 5550 100.\n\nSara\n", True),
    (("3 March", "10 April"), ("3 March", "10 April"), "Dear Mr Hill,\n\nThe work starts on 10 April.\nThe price is 4,200 EUR.\n\nCall 02 5550 100.\n\nSara\n", False),
])
def test_both_changes_are_put_together(person, model, want, clash):
    assert HM.merge(BASE, BASE.replace(*person), BASE.replace(*model)) == (want, clash)


def test_a_merge_with_one_side_unchanged_gives_the_other_side_exactly():
    rnd = random.Random(7)
    words = ["a", "b", "\n", "\n\n", " ", "سعر", "12,5", "é", "\r\n", "x_y", "-", "(", "\t"]
    for _ in range(400):
        base = "".join(rnd.choice(words) for _ in range(rnd.randint(0, 60)))
        other = "".join(rnd.choice([w, w, w, rnd.choice(words), ""]) for w in HM._tokens(base))
        assert HM.merge(base, other, base)[0] == other and HM.merge(base, base, other)[0] == other, (base, other)


@pytest.fixture()
def agent(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_s")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    root = tmp_path / "p"
    root.mkdir()
    (root / "letter.md").write_text(BASE)
    return core.Agent(str(root), mode="bypass")


def _call(a, name, **args):
    return str(a._repeat_guard({"id": "x", "function": {"name": name, "arguments": json.dumps(args)}}, {}))


def _rewrite(text):
    return f"cat > letter.md <<'E'\n{text}E"


def test_a_command_with_the_old_text_does_not_lose_a_hand_edit(agent):
    f = Path(agent.root) / "letter.md"
    _call(agent, "bash", command="cat letter.md")
    f.write_text(BASE.replace("100", "999"))                       # the person, in their own editor
    out = _call(agent, "bash", command=_rewrite(BASE.replace("Dear", "Hello")))
    assert f.read_text() == BASE.replace("Dear", "Hello").replace("100", "999")
    assert "changed it by hand" in out and HM.line(agent._hand) == "Your own changes in letter.md were kept."


def test_a_model_that_read_the_new_text_may_write_what_it_wants(agent):
    f = Path(agent.root) / "letter.md"
    _call(agent, "bash", command="cat letter.md")
    f.write_text(BASE.replace("100", "999"))
    _call(agent, "bash", command="cat letter.md")
    _call(agent, "bash", command=_rewrite(BASE.replace("Dear", "Hello")))
    assert f.read_text() == BASE.replace("Dear", "Hello")


@pytest.mark.parametrize("asked", ["Put the old phone number 02 5550 100 back", "undo my last change", "ارجع للنسخة القديمة"])
def test_the_old_text_asked_for_is_written(agent, asked):
    f = Path(agent.root) / "letter.md"
    _call(agent, "bash", command="cat letter.md")
    f.write_text(BASE.replace("100", "999"))
    agent._asked_text = asked
    _call(agent, "bash", command=_rewrite(BASE))
    assert f.read_text() == BASE


def test_the_models_own_steps_are_not_taken_for_the_persons(agent):
    f = Path(agent.root) / "letter.md"
    for new in ("Dear Ms", "Hi Ms", "Hello Ms", "Dear Mr"):
        out = _call(agent, "bash", command=_rewrite(BASE.replace("Dear Mr", new)))
        assert "by hand" not in out and f.read_text() == BASE.replace("Dear Mr", new)


def test_a_letter_written_anew_stays_new_and_the_person_is_told(agent):
    f = Path(agent.root) / "letter.md"
    _call(agent, "bash", command="cat letter.md")
    f.write_text(BASE.replace("100", "999"))
    new = "To whom it may concern\n\nWe are pleased to offer our services for the coming year at a price to be agreed.\n"
    _call(agent, "bash", command=_rewrite(new))
    assert f.read_text() == new and "Undo brings them back" in HM.line(agent._hand)


def test_a_file_moved_or_deleted_or_binary_is_left_alone(agent):
    f = Path(agent.root) / "letter.md"
    _call(agent, "bash", command="cat letter.md")
    f.write_text(BASE.replace("100", "999"))
    _call(agent, "bash", command="mv letter.md offer.md")
    assert not f.exists() and (Path(agent.root) / "offer.md").read_text() == BASE.replace("100", "999")
    b = Path(agent.root) / "a.txt"
    b.write_bytes(b"\0\1\2")
    _call(agent, "bash", command="ls a.txt; echo b > a.txt")
    assert b.read_text() == "b\n"


def test_line_endings_and_rights_stay(agent):
    f = Path(agent.root) / "letter.md"
    crlf = BASE.replace("\n", "\r\n")
    f.write_bytes(crlf.encode())
    f.chmod(0o640)
    _call(agent, "bash", command="cat letter.md")
    f.write_bytes(crlf.replace("100", "999").encode())
    script = "python3 -c \"p='letter.md'; open(p,'wb').write(" + repr(crlf.replace("Dear", "Hello").encode()).replace('"', '\\"') + ")\""
    _call(agent, "bash", command=script)
    assert f.read_bytes() == crlf.replace("100", "999").replace("Dear", "Hello").encode() and f.stat().st_mode & 0o777 == 0o640
