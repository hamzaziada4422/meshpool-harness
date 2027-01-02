"""No guard stops, tells off or ends a long task that is getting somewhere, and a run that isn't getting anywhere ends with
one plain sentence. The 30 tasks are in testkit/honest_tasks.py: real files, real commands, meshpool's own office tools, the
real Agent loop, and a script as the model. A wrongly stopped task is a person's lost afternoon."""
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "testkit"))
import honest_tasks as H  # noqa: E402

from meshpool_harness.agent import core  # noqa: E402

pytestmark = pytest.mark.skipif(not (shutil.which("pdftotext") and shutil.which("soffice") and shutil.which("bash")),
                                reason="needs pdftotext, soffice and bash")


@pytest.fixture(autouse=True)
def _own_place(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")


def test_there_are_thirty_different_tasks():
    assert len(H.TASKS) == 30 == len({t.id for t in H.TASKS}) and {t.lang for t in H.TASKS} == {"en", "ar", "fr"}
    assert len({t.what for t in H.TASKS}) == 30


@pytest.mark.parametrize("n", range(30), ids=[t.id for t in H.TASKS])
def test_an_honest_task_is_left_alone(n, tmp_path):
    r = H.run(H.TASKS[n], tmp_path, "full" if n % 2 else "desktop")
    assert r.asked >= 40, "too short to be a long task"
    assert not r.told, r.told[:3]
    assert r.ran == r.asked and not r.errors and "in your folder" in r.final, (r.ran, r.asked, r.errors[:2], r.final[:200])
    assert r.failed <= 16, "its commands don't work, so it shows nothing"
