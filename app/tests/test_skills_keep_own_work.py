"""The skills folder is the person's: what they wrote or changed there is not replaced or removed by an upload or an update of the app
(31 Dec 2026: a skill added under a name that was taken wrote over the person's own one without a word)."""
import hashlib
import io
import os
import time
import zipfile

import pytest

from meshpool_harness import skills as SK


@pytest.fixture()
def place(tmp_path, monkeypatch):
    dst = tmp_path / "skills"
    dst.mkdir()
    monkeypatch.setattr(SK, "folder", lambda: dst)
    monkeypatch.setattr(SK, "ensure_defaults", lambda: None)
    return dst


def _skill(words, name="Rent check"):
    return f"---\nname: {name}\ndescription: Checks a rent roll\n---\n{words}\n".encode()


def _zip(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for n, d in files.items():
            z.writestr(n, d)
    return out.getvalue()


@pytest.mark.parametrize("upload", [
    lambda t: [("SKILL.md", _skill(t))], lambda t: [("rent-check.md", _skill(t))], lambda t: [("rent/SKILL.md", _skill(t)), ("rent/list.txt", t.encode())],
    lambda t: [("rent.zip", _zip({"rent/SKILL.md": _skill(t), "rent/list.txt": t}))]], ids=["a SKILL.md", "a text", "a folder", "a zip"])
def test_an_upload_takes_a_free_name_beside_a_skill_that_is_there(upload, place):
    first = SK.add_files(upload("my own words"))
    assert [s["id"] for s in first] == ["rent-check"]
    kept = {p: p.read_bytes() for p in place.rglob("*") if p.is_file()}
    assert [s["id"] for s in SK.add_files(upload("my own words"))] == ["rent-check"]                    # the same once more is the same skill
    got = SK.add_files(upload("the words of someone else"))
    assert [s["id"] for s in got] == ["rent-check-2"] and "someone else" in (place / "rent-check-2" / "SKILL.md").read_text()
    assert SK.get("rent-check-2")["name"] == "rent-check-2" and {p: p.read_bytes() for p in kept} == kept
    assert sorted(p.name for p in place.iterdir() if not p.name.startswith(".")) == ["rent-check", "rent-check-2"]


def _shipped(tmp_path, monkeypatch, text="the new guide"):
    src = tmp_path / "shipped"
    (src / "guide").mkdir(parents=True)
    (src / "guide" / "SKILL.md").write_text(text)
    (src / "guide" / "tool.py").write_text("new")
    monkeypatch.setattr(SK, "REFRESHED_DEFAULTS", {"guide": {hashlib.sha256(b"the old guide").hexdigest()}})
    monkeypatch.setattr(SK, "RETIRED_DEFAULTS", {"guide": {hashlib.sha256(b"the old guide").hexdigest()}})
    return src


def _old(place, later=()):
    (place / "guide").mkdir()
    for n, t in (("SKILL.md", "the old guide"), ("tool.py", "old"), *later):
        (place / "guide" / n).write_text(t)
    past = time.time() - 9000
    for n in ("SKILL.md", "tool.py"):
        os.utime(place / "guide" / n, (past, past))


def test_an_update_keeps_what_the_person_put_beside_a_guide(place, tmp_path, monkeypatch):
    src = _shipped(tmp_path, monkeypatch)
    _old(place, [("rates.txt", "our rates")])
    SK._refresh_unedited_defaults(src, place)
    g = place / "guide"
    assert (g / "SKILL.md").read_text() == "the new guide" and (g / "tool.py").read_text() == "new" and (g / "rates.txt").read_text() == "our rates"
    assert sorted(p.name for p in g.iterdir()) == ["SKILL.md", "rates.txt", "tool.py"]


def test_an_update_keeps_a_script_that_was_changed_since(place, tmp_path, monkeypatch):
    src = _shipped(tmp_path, monkeypatch)
    _old(place)
    (place / "guide" / "tool.py").write_text("my own way")
    SK._refresh_unedited_defaults(src, place)
    assert (place / "guide" / "tool.py").read_text() == "new" and (place / "guide" / "tool (2).py").read_text() == "my own way"


def test_an_update_that_fails_half_way_leaves_the_old_guide(place, tmp_path, monkeypatch):
    src = _shipped(tmp_path, monkeypatch)
    _old(place)
    real = os.replace

    def locked(a, b):
        if str(a).endswith(".new"):
            raise PermissionError("in use")
        return real(a, b)
    monkeypatch.setattr(SK.os, "replace", locked)
    SK._refresh_unedited_defaults(src, place)
    assert (place / "guide" / "SKILL.md").read_text() == "the old guide" and [p.name for p in place.iterdir()] == ["guide"]


def test_a_guide_that_is_no_longer_shipped_goes_and_their_files_stay(place, tmp_path, monkeypatch):
    _shipped(tmp_path, monkeypatch)
    _old(place)
    SK._remove_unedited_retired(place)
    assert not (place / "guide").exists()
    _old(place, [("rates.txt", "our rates")])
    SK._remove_unedited_retired(place)
    assert [p.name for p in (place / "guide").iterdir()] == ["rates.txt"]
