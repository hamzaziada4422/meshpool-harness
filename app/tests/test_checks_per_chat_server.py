"""Engine progress and checks reach the chat that called the office tool server (checks.run_for / bind).

Dec 2026 engine stress test: the office server is one process for every chat and the runs are begun in the app's
process, so run_for() found nothing there and every "Deck: still building" line went to the chat that began a turn
last. With two decks building, one chat showed both builds (its timer jumping back as if the build had restarted)
and the other chat showed none."""
import json
import time

import pytest

from meshpool_harness import checks as CK

pytestmark = pytest.mark.fast


@pytest.fixture
def home(monkeypatch, tmp_path):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    monkeypatch.delenv("MH_CHECK_RUN", raising=False)
    monkeypatch.setattr(CK, "_ACTIVE", {})
    return tmp_path


def _begun_elsewhere(run_id: str):
    """A run the app process began: only its record file and the shared pointer exist in this process."""
    CK._file(run_id).write_text("", encoding="utf-8")
    CK._pointer().write_text(json.dumps({"run": run_id, "ts": time.time()}), encoding="utf-8")


def _labels(run_id):
    return [r.get("label") for r in CK._rows(run_id)]


def test_each_chat_gets_its_own_progress_lines(home):
    a, b = "20261211-003658-d730:1796942219", "20261211-003658-9040:1796942220"
    _begun_elsewhere(a)
    _begun_elsewhere(b)                                  # b began last: the old code sent everything to b
    with CK.bind(CK.run_for("20261211-003658-d730")):
        CK.stage("Deck: still building (1:00)")
    with CK.bind(CK.run_for("20261211-003658-9040")):
        CK.stage("Deck: still building (0:40)")
    assert _labels(a) == ["Deck: still building (1:00)"]
    assert _labels(b) == ["Deck: still building (0:40)"]


def test_the_newest_run_of_the_chat_is_used(home):
    old, new = "chat-1:100", "chat-1:200"
    _begun_elsewhere(old)
    time.sleep(0.02)
    _begun_elsewhere(new)
    assert CK.run_for("chat-1") == new


def test_a_chat_whose_id_only_starts_the_same_is_not_taken(home):
    _begun_elsewhere("chat-10:100")
    assert CK.run_for("chat-1") == ""


def test_a_chat_with_no_run_falls_back_to_the_process_wide_one(home):
    _begun_elsewhere("chat-2:100")
    with CK.bind(CK.run_for("chat-9")):                 # no run: binds "" and current() keeps the old fallback
        assert CK.current() == "chat-2:100"


def test_env_for_an_engine_process_names_its_chats_run(home):
    _begun_elsewhere("chat-3:100")
    _begun_elsewhere("chat-4:100")
    assert CK.env_for("chat-3") == {"MH_CHECK_RUN": "chat-3:100"}
