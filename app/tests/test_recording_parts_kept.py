"""A recording of many parts, one of which failed: the next read asks for that one only and pays for nothing twice."""
import json
import os
import time
from io import BytesIO

import pytest

from meshpool_harness import docread
from meshpool_harness import transcribe as TX
from meshpool_harness.core import endpoint, usage
from tests.test_recordings_counted import _cut, _reply, _setup, _sound  # noqa: F401 (the fixture runs here too)


@pytest.fixture
def service(monkeypatch, tmp_path):
    """Three parts read one after another; answers[n] is what the service gives to request n, words when it is not named."""
    path = _sound(monkeypatch, tmp_path, count=3)
    monkeypatch.setattr(TX, "WORKERS", 1)
    monkeypatch.setenv("MH_DOC_CACHE", "1")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "data"))
    monkeypatch.setattr(TX, "route", lambda: ("chat", "test-chat"))
    calls, answers = [], {}

    def urlopen(*a, **k):
        calls.append(1)
        got = answers.get(len(calls), _reply(f"Words {len(calls)}.", prompt_tokens=10))
        if isinstance(got, Exception):
            raise got
        return BytesIO(json.dumps(got).encode())
    monkeypatch.setattr(endpoint, "urlopen", urlopen)
    return path, calls, answers


def _left():
    from meshpool_harness import config
    return sorted((config.home() / "cache" / "transcripts").glob("*.parts"))


NO_WORDS = {"choices": []}


@pytest.mark.parametrize("read", [TX.transcribe, docread.extract])
def test_only_the_part_that_failed_is_asked_for_again(service, read):
    path, calls, answers = service
    answers[2] = NO_WORDS
    first = read(path)
    assert "1 of 3 parts could not be transcribed" in first and len(calls) == 3
    second = read(path)
    assert len(calls) == 4
    assert [w for w in ("Words 1.", "Words 4.", "Words 3.") if w in second] == ["Words 1.", "Words 4.", "Words 3."]
    assert second.index("Words 1.") < second.index("Words 4.") < second.index("Words 3.")
    assert "could not be transcribed" not in second and not isinstance(second, TX.PartialTranscript)
    assert read(path) == second and len(calls) == 4
    assert _left() == []                                 # the whole text is stored: its parts are not kept beside it


def test_after_the_limit_was_raised_only_the_missing_parts_are_sent(service):
    path, calls, answers = service
    answers[1] = _reply("Words 1.", prompt_tokens=60_000)
    with usage.bind(usage.start_task("room", budget_usd=0.05)):
        assert TX.transcribe(path).startswith(TX.LIMIT_MARK)
    assert len(calls) == 1
    with usage.bind(usage.start_task("room", budget_usd=1.0)):
        whole = TX.transcribe(path)
    assert len(calls) == 3 and all(f"Words {n}." in whole for n in (1, 2, 3))


def test_with_the_limit_still_reached_the_parts_that_were_read_are_given_without_a_request(service):
    path, calls, answers = service
    answers[1] = _reply("Words 1.", prompt_tokens=60_000)
    with usage.bind(usage.start_task("room", budget_usd=0.05)):
        first = TX.transcribe(path)
        assert TX.transcribe(path) == first and "Words 1." in first
    assert len(calls) == 1


def test_a_part_that_was_cut_off_is_still_one_when_another_is_asked_for_again(service):
    path, calls, answers = service
    answers[1], answers[2] = _cut("The rent is"), NO_WORDS
    TX.transcribe(path)
    text = TX.transcribe(path)
    assert len(calls) == 4 and isinstance(text, TX.PartialTranscript)
    assert "The rent is [the rest of this part is missing]" in text and "The end of 1 of 3 parts is missing" in text


def test_other_sound_or_a_damaged_note_is_asked_for_again(service, monkeypatch, tmp_path):
    path, calls, answers = service
    answers[2] = NO_WORDS
    TX.transcribe(path)
    notes = sorted(_left()[0].iterdir())
    assert len(notes) == 2
    notes[0].write_text('{"text": ', encoding="utf-8")
    TX.transcribe(path)
    assert len(calls) == 5
    for whole in (tmp_path / "data" / "cache" / "transcripts").glob("*.md"):
        whole.unlink()
    answers[7] = NO_WORDS
    TX.transcribe(path)
    was = path.stat()
    _sound(monkeypatch, tmp_path, count=3, part=b"other sound")
    os.utime(path, ns=(was.st_atime_ns, was.st_mtime_ns))
    TX.transcribe(path)
    assert len(calls) == 11                              # 3, 2, 3 and all 3 of the other sound


def test_parts_of_a_recording_nobody_came_back_to_are_removed(service):
    path, calls, answers = service
    answers[2] = NO_WORDS
    TX.transcribe(path)
    old = _left()[0]
    forgotten, recent, other = old.with_name("a" * 40 + ".parts"), old.with_name("b" * 40 + ".parts"), old.with_name("backup.parts")
    for d in (forgotten, recent, other):
        d.mkdir()
        (d / f"0000-{'a' * 24}.json").write_text("{}", encoding="utf-8")
    then = time.time() - 31 * 86400
    for d in (forgotten, other):
        os.utime(d, (then, then))
    TX.transcribe(path)
    assert set(_left()) == {recent, other}               # a folder with another name is not ours


def test_a_file_of_somebody_else_in_such_a_folder_stays(service):
    path, calls, answers = service
    answers[2] = NO_WORDS
    TX.transcribe(path)
    mine, old = _left()[0], _left()[0].with_name("a" * 40 + ".parts")
    old.mkdir()
    (old / f"0000-{'a' * 24}.json").write_text("{}", encoding="utf-8")
    for d in (mine, old):
        (d / "backup.md").write_text("keep me", encoding="utf-8")
    os.utime(old, (time.time() - 31 * 86400,) * 2)
    TX.transcribe(path)
    assert [[f.name for f in d.iterdir()] for d in _left()] == [["backup.md"]] * 2 and set(_left()) == {mine, old}


def test_a_recording_read_on_this_computer_is_read_whole_again(service, monkeypatch):
    """That costs nothing, and the next try may use another size of the model."""
    path, calls, _ = service
    monkeypatch.setattr(TX, "route", lambda: ("local", "faster-whisper"))
    size = ["small"]

    def local(part, language=""):
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("out of memory")
        return f"Words of {size[0]}."
    monkeypatch.setattr(TX, "_local", local)
    TX.transcribe(path)
    size[0] = "large"
    text = TX.transcribe(path)
    assert text.count("Words of large.") == 3 and "small" not in text.split("\n\n", 1)[1] and _left() == []


def test_an_answer_without_any_words_is_asked_for_again(service):
    """A speech service that answers with something else than a text gives no words: that part was not read."""
    path, calls, answers = service
    answers[1], answers[2] = _reply("", prompt_tokens=10), NO_WORDS
    TX.transcribe(path)
    text = TX.transcribe(path)
    assert len(calls) == 5 and text.index("Words 4.") < text.index("Words 5.") < text.index("Words 3.")


def test_nothing_is_kept_when_keeping_is_off(service, monkeypatch):
    path, calls, answers = service
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    answers[2] = NO_WORDS
    TX.transcribe(path)
    TX.transcribe(path)
    assert len(calls) == 6 and _left() == []
