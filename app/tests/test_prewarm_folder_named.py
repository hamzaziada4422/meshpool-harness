"""Prewarm folder-qualified mentions only queue files whose folder matches."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from meshpool_harness import prewarm as PW  # noqa: E402


def _pdf(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"%PDF-1.4 x")
    return path


def test_two_clients_only_named_folder_is_queued(tmp_path):
    a = _pdf(tmp_path / "client-a" / "metrics.pdf")
    b = _pdf(tmp_path / "client-b" / "metrics.pdf")
    root_f = _pdf(tmp_path / "metrics.pdf")

    for msg in (
        "Build a DCF from client-a/metrics.pdf",
        "Build a DCF from ./client-a/metrics.pdf",
        "Build a DCF from client-a/metrics",
    ):
        assert PW.candidates([], tmp_path, msg) == [a]
        assert PW.named_in(a, msg) is True
        assert PW.named_in(b, msg) is False
        assert PW.named_in(root_f, msg) is False


def test_windows_path_matches_only_its_folder(tmp_path):
    a = _pdf(tmp_path / "client-a" / "metrics.pdf")
    b = _pdf(tmp_path / "client-b" / "metrics.pdf")

    for msg in (
        r"Build a DCF from client-a\metrics.pdf",
        r"Build a DCF from .\client-a\metrics.pdf",
        "Build a DCF from " + str(a).replace("/", "\\"),
    ):
        assert PW.candidates([], tmp_path, msg) == [a]
        assert PW.named_in(a, msg) is True
        assert PW.named_in(b, msg) is False

    win_msg = r"Build a DCF from C:\work\client-a\metrics.pdf"
    assert PW.named_in(r"C:\work\client-a\metrics.pdf", win_msg) is True
    assert PW.named_in(r"C:\work\client-b\metrics.pdf", win_msg) is False


def test_full_path_matches_only_that_file(tmp_path):
    a = _pdf(tmp_path / "client-a" / "metrics.pdf")
    b = _pdf(tmp_path / "client-b" / "metrics.pdf")

    msg = f"Build a DCF from {a}"
    assert PW.candidates([], tmp_path, msg) == [a]
    assert PW.named_in(a, msg) is True
    assert PW.named_in(b, msg) is False


def test_bare_name_without_folder_counts_for_every_file(tmp_path):
    a = _pdf(tmp_path / "client-a" / "metrics.pdf")
    b = _pdf(tmp_path / "client-b" / "metrics.pdf")
    root_f = _pdf(tmp_path / "metrics.pdf")

    for msg in ("Build a DCF from metrics.pdf", "Build a DCF from metrics"):
        assert set(PW.candidates([], tmp_path, msg)) == {a, b, root_f}
        assert all(PW.named_in(p, msg) for p in (a, b, root_f))


def test_both_folder_and_bare_mentions_in_one_request(tmp_path):
    a_metrics = _pdf(tmp_path / "client-a" / "metrics.pdf")
    b_metrics = _pdf(tmp_path / "client-b" / "metrics.pdf")
    c_metrics = _pdf(tmp_path / "client-c" / "metrics.pdf")
    a_summary = _pdf(tmp_path / "client-a" / "summary.pdf")
    b_summary = _pdf(tmp_path / "client-b" / "summary.pdf")

    msg = "Build a DCF from client-a/metrics.pdf and summary.pdf"
    assert set(PW.candidates([], tmp_path, msg)) == {a_metrics, a_summary, b_summary}
    assert PW.named_in(a_metrics, msg) is True
    assert PW.named_in(b_metrics, msg) is False
    assert PW.named_in(c_metrics, msg) is False
    assert PW.named_in(a_summary, msg) is True
    assert PW.named_in(b_summary, msg) is True

    both_same = "Build a DCF from client-a/metrics.pdf and also metrics.pdf"
    assert set(PW.candidates([], tmp_path, both_same)) == {a_metrics, b_metrics, c_metrics}
    assert all(PW.named_in(p, both_same) for p in (a_metrics, b_metrics, c_metrics))

    two_folders = "Build a DCF from client-b/metrics.pdf and client-a/metrics.pdf"
    assert set(PW.candidates([], tmp_path, two_folders)) == {a_metrics, b_metrics}
    assert PW.named_in(c_metrics, two_folders) is False


def test_folder_with_space_and_arabic_letters(tmp_path):
    a = _pdf(tmp_path / "Client A" / "metrics.pdf")
    b = _pdf(tmp_path / "Client B" / "metrics.pdf")
    for msg in (
        "Build a DCF from Client A/metrics.pdf",
        "Build a DCF from 'Client A/metrics.pdf'",
    ):
        assert PW.candidates([], tmp_path, msg) == [a]
        assert PW.named_in(a, msg) is True
        assert PW.named_in(b, msg) is False

    ar_a = _pdf(tmp_path / "شركة أ" / "metrics.pdf")
    ar_b = _pdf(tmp_path / "شركة ب" / "metrics.pdf")
    ar_msg = "اعمل DCF من شركة أ/metrics.pdf"
    assert PW.candidates([], tmp_path, ar_msg) == [ar_a]
    assert PW.named_in(ar_a, ar_msg) is True
    assert PW.named_in(ar_b, ar_msg) is False

    # a hyphenated folder name must not match a shorter folder equal to its tail
    hy = _pdf(tmp_path / "client-a" / "report.pdf")
    short = _pdf(tmp_path / "a" / "report.pdf")
    hy_msg = "Build a DCF from client-a/report.pdf"
    assert PW.candidates([], tmp_path, hy_msg) == [hy]
    assert PW.named_in(short, hy_msg) is False


def test_same_words_in_folder_and_file_name(tmp_path):
    m_in_m = _pdf(tmp_path / "metrics" / "metrics.pdf")
    m_in_other = _pdf(tmp_path / "other" / "metrics.pdf")
    o_in_m = _pdf(tmp_path / "metrics" / "other.pdf")

    msg = "Build a DCF from metrics/metrics.pdf"
    assert PW.candidates([], tmp_path, msg) == [m_in_m]
    assert PW.named_in(m_in_m, msg) is True
    assert PW.named_in(m_in_other, msg) is False

    msg_no_ext = "Build a DCF from metrics/metrics"
    assert PW.candidates([], tmp_path, msg_no_ext) == [m_in_m]
    assert PW.named_in(m_in_m, msg_no_ext) is True
    assert PW.named_in(m_in_other, msg_no_ext) is False

    msg_other = "Build a DCF from metrics/other.pdf"
    assert PW.candidates([], tmp_path, msg_other) == [o_in_m]
    assert PW.named_in(o_in_m, msg_other) is True
    assert PW.named_in(m_in_m, msg_other) is False

    ar_same = _pdf(tmp_path / "annual report" / "annual report.pdf")
    ar_other = _pdf(tmp_path / "archive" / "annual report.pdf")
    msg_ar = "Build a DCF from annual report/annual report.pdf"
    assert PW.candidates([], tmp_path, msg_ar) == [ar_same]
    assert PW.named_in(ar_same, msg_ar) is True
    assert PW.named_in(ar_other, msg_ar) is False
