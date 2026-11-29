"""app.log keeps no access link, and each of its lines has a time (audit 0.0.21, B7 and B8).

B8: older builds wrote the one-time access link (http://127.0.0.1:PORT/?k=...) into app.log, and `meshpool ui` still
printed it into any log its output went to. Any local process may read those files. The link is printed only to an
interactive terminal, and old lines with it are removed from app.log once.
B7: app.log lines carried no time, so nobody could tell which run a line came from."""
import io
import re

from meshpool_harness import logfiles
from meshpool_harness.ui import desktop as D
from meshpool_harness.ui import server as S


class _Out(io.StringIO):
    def __init__(self, tty):
        super().__init__()
        self._tty = tty

    def isatty(self):
        return self._tty


def test_the_launch_link_is_shown_only_in_a_terminal(monkeypatch):
    monkeypatch.delenv("MESHPOOL_PRINT_LAUNCH_URL", raising=False)
    assert S.show_launch_link(_Out(True)) is True
    assert S.show_launch_link(_Out(False)) is False
    assert S.show_launch_link(logfiles.RotatingFile.__new__(logfiles.RotatingFile)) is False   # app.log
    monkeypatch.setenv("MESHPOOL_PRINT_LAUNCH_URL", "1")                       # test scripts that read the output
    assert S.show_launch_link(_Out(False)) is True


def test_old_launch_links_are_removed_from_app_log_once(tmp_path):
    log = tmp_path / "app.log"
    log.write_text("  meshpool is running.\n  Open http://127.0.0.1:8765/?k=SECRET1 in your browser\n  Task outputs: x\n")
    (tmp_path / "app.log.2").write_text("Open http://127.0.0.1:8765/?k=SECRET2\nother\n")
    D.scrub_app_log(log)
    assert log.read_text() == "  meshpool is running.\n  Task outputs: x\n"
    assert (tmp_path / "app.log.2").read_text() == "other\n"
    assert (tmp_path / ".app-log-keys-removed").exists()
    log.write_text("a line with ?k= written later stays\n")                  # one time only: it does not rescan
    D.scrub_app_log(log)
    assert "?k=" in log.read_text()


def test_scrub_without_a_log_does_nothing(tmp_path):
    assert logfiles.scrub_lines(tmp_path / "missing.log") == 0


def test_each_app_log_line_starts_with_its_time(tmp_path):
    f = logfiles.RotatingFile(tmp_path / "app.log", stamp=True)
    f.write("first line\nsecond ")
    f.write("half\n")
    f.write(b"third\n")
    f.close()
    lines = (tmp_path / "app.log").read_text().splitlines()
    stamp = r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d[+-]\d{4} "
    assert [re.sub(stamp, "", ln) for ln in lines] == ["first line", "second half", "third"]
    assert all(re.match(stamp, ln) for ln in lines)


def test_other_logs_stay_as_they_were(tmp_path):
    f = logfiles.RotatingFile(tmp_path / "server.log")
    f.write("npm error network\n")
    f.close()
    assert (tmp_path / "server.log").read_text() == "npm error network\n"
