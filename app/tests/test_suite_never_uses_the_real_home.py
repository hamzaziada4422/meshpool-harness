"""A test run never reads or writes the real data folder, even from work that outlives its test: conftest.py sets a
scratch MESHPOOL_HOME for the whole run, and each test's own folder is undone back to it, never to the default."""
import os
import tempfile
from pathlib import Path

from meshpool_harness import config as C


def test_the_run_wide_data_folder_is_scratch_and_is_what_a_test_falls_back_to(monkeypatch):
    run = Path(os.environ["MH_TEST_RUN_HOME"]).resolve()
    assert str(run).startswith(str(Path(tempfile.gettempdir()).resolve())), run
    monkeypatch.setenv("MESHPOOL_HOME", str(run))            # what the per-test folder is undone to
    real = Path.home() / "Library" / "Application Support" / "Meshpool"
    assert Path(C.home()).resolve() == run != real.resolve()


def test_the_run_has_a_placeholder_key_and_a_dead_model_address():
    assert os.environ["MESHPOOL_API_KEY"] == "sk-test-placeholder"
    assert os.environ["MESHPOOL_BASE_URL"].startswith("http://127.0.0.1:9/")


def test_the_agents_shell_finds_this_python_as_python_and_python3():
    import shutil
    import sys
    for name in ("python", "python3"):
        assert os.path.realpath(shutil.which(name) or "") == os.path.realpath(sys.executable), name
