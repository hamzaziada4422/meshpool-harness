"""Keep test runs from writing into the package folder (the failure catalog defaults to it)."""
import contextlib
import glob
import os
import sys
import threading
import time

# The data folder for the whole run, under every test's own (the per-test folder below is undone when its test ends):
# a chat thread, conversion job or background check that outlives its test then writes here, never into the real data
# folder. Seen on a developer Mac (Dec 2026): a suite run left ~290 test chats in ~/Library/Application Support/Meshpool
# and installed that branch's default skills into the app the developer was using.
import tempfile  # noqa: E402
os.environ["MESHPOOL_HOME"] = os.environ["MH_TEST_RUN_HOME"] = tempfile.mkdtemp(prefix="mh-test-home-")
# The agent's shell in a test runs `python ...` and `python3 -m pytest ...` and expects this Python (pytest installed).
# A stock Mac has no `python`, and its first `python3` (Homebrew, Xcode) is another one; the app gives its own shell
# its own Python, and CI's images have this one first. Only for a name that is missing or is another Python: this
# Python under that name, first on PATH.
import shutil  # noqa: E402
_need = [n for n in ("python", "python3")
         if not shutil.which(n) or os.path.realpath(shutil.which(n)) != os.path.realpath(sys.executable)]
if _need:
    _py = tempfile.mkdtemp(prefix="mh-test-python-")
    try:
        for _n in _need:
            os.symlink(sys.executable, os.path.join(_py, _n))
        os.environ["PATH"] = _py + os.pathsep + os.environ.get("PATH", "")
    except OSError:
        pass
os.environ.setdefault("MH_FAILURES_LOG", "off")
os.environ.setdefault("MH_INCIDENTS", "off")      # the incident log has its own tests (test_incidents.py)
os.environ.setdefault("MH_RECOVER_MIN", "0")        # an outage in a test fails at once instead of waiting 30 min
os.environ.setdefault("MH_GRADER", "0")            # the independent grader has its own tests (test_grader.py); off elsewhere
os.environ.setdefault("MH_AGENT_PERMISSIONS", "ask")   # most tests are about asking; test_no_words_for_the_person.py has the shipped default
os.environ.setdefault("MH_LEARN", "0")
os.environ.setdefault("MH_LOW_MEMORY", "0")        # the computer's own memory never changes a result; low-memory mode has its own tests (test_lowmem.py)
# also here, not only in the per-test fixture: an app a module-scoped fixture starts (the f1 UI tests) runs before
# that fixture, fetched the real library and built its index (1.5 GB each) until the full run ran out of memory
os.environ.setdefault("MH_ONLINE_LIBRARY", "0")
os.environ.setdefault("MH_VALUATION_LIVE", "0")   # DCF research reads the bundled snapshots, never the live sites, in tests
os.environ.setdefault("MH_VALUATION_REVIEW", "0")  # the reference review calls a model: its own tests use a mock client
os.environ.setdefault("MH_VALUATION_BENCHMARKS", "0")  # never download the benchmark workbooks in tests
os.environ.setdefault("MH_VALUATION_ANALYST", "0")     # the analyst calls a model: its own tests use a mock client
os.environ.setdefault("MH_VALUATION_GUIDANCE", "0")    # guidance extraction calls a model: its own tests use a mock
os.environ.setdefault("MH_VALUATION_TARGETS", "0")     # broker targets search the press: never in tests
os.environ.setdefault("MH_VALUATION_AUTOPILOT", "0")   # the partner loop calls a model and the web: its own tests mock both
os.environ.setdefault("MH_NETCACHE", "0")             # no page read in one test is served to the next: netcache tests opt in
os.environ.setdefault("MH_VALUATION_SEGMENTS", "0")    # the segment note is read by a model: its own tests use a mock
os.environ.setdefault("MESHPOOL_SYSTEM_TRUST", "0")   # truststore replaces ssl.SSLContext process-wide: test_system_trust.py
os.environ.setdefault("MH_LOOK_REVIEW", "0")      # looking at pages it made has its own tests (test_look_review.py)
os.environ.setdefault("MH_OFFICE_FINISH_GATE", "0")  # the office finish gate has its own tests (test_office_finish_gate.py)
os.environ.setdefault("MH_UI_OPEN_PAGE", "1")      # UI tests load / directly; test_ui_launch_key.py covers the key            # the learning loop calls a model after a turn: off in tests
os.environ.setdefault("MH_DCF_AGENT", "meshpool")   # chats stay on their own agent; test_dcf_hermes_0035.py covers the move to Hermes

import pytest  # noqa: E402

# Import psutil once, for real, before any test fakes sys.platform: tests that set it to "darwin" or "win32" made the
# first import in a pytest-xdist worker load the wrong platform module and fail, and every later import with it.
try:
    import psutil  # noqa: E402,F401
except ImportError:
    psutil = None


def pytest_configure(config):
    config.addinivalue_line("markers", "needs_kb: needs the private slide knowledge base (MESHPOOL_KB); skipped when absent")


def _fast_files():
    """Test file names listed in tests/fast_tests.txt (one per line, # comments allowed)."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fast_tests.txt")
    try:
        with open(path, encoding="utf-8") as fh:
            lines = [ln.split("#", 1)[0].strip() for ln in fh]
    except OSError:
        return set()
    return {ln for ln in lines if ln}


def pytest_collection_modifyitems(config, items):
    """Tests marked needs_kb are skipped when MESHPOOL_KB is unset or missing, so CI stays green without it.
    Tests in the files listed in fast_tests.txt get the fast marker (the pull-request job runs only those)."""
    fast = _fast_files()
    if fast:
        for it in items:
            if os.path.basename(str(getattr(it, "path", it.fspath))) in fast:
                it.add_marker(pytest.mark.fast)
    kb = os.environ.get("MESHPOOL_KB", "")
    if kb and os.path.isdir(kb):
        return
    skip = pytest.mark.skip(reason="MESHPOOL_KB not set: the slide knowledge base is private and not in CI")
    for it in items:
        if "needs_kb" in it.keywords:
            it.add_marker(skip)


@pytest.fixture(scope="session", autouse=True)
def _no_slot_files_in_real_temp():
    """A whole run leaves nothing new in the slot folder real chats share for their MH_MAX_INFLIGHT cap."""
    from meshpool_harness.core import gateway as GW
    real = GW.default_slots_dir()
    used = []                                # slot folders THIS process opened: other processes may share the real one
    orig = GW._Slots.__init__

    def spy(self, *a, **k):
        orig(self, *a, **k)
        if os.path.abspath(self.dir) == os.path.abspath(real):
            used.append(a[:1])
    GW._Slots.__init__ = spy
    try:
        yield
    finally:
        GW._Slots.__init__ = orig
    assert not used, (f"{len(used)} slot lock(s) were taken in the real {real} by this run: a test ran without "
                      "MH_SLOTS_DIR. (Slot files other processes create there are not this run's concern.)")


_TURN_MODULES = ("meshpool_harness.ui.agent_api", "meshpool_harness.agent.core", "meshpool_harness.summaries")


def _stop_live_chats(threads_before: set, wait_s: float = 3.0):
    """A chat a test left running keeps working after the test: its turn thread writes to the data folder and the
    collectors the NEXT test set up (both read from os.environ), and its MCP servers and terminals live on. Close every
    live chat, then give the turn threads this test started a moment to wind down."""
    api = sys.modules.get("meshpool_harness.ui.agent_api")
    if api is None:
        return
    with api.LOCK:
        live = list(api.LIVE.values())
    for s in live:
        with contextlib.suppress(Exception):    # a chat half set up by a test that failed early
            s.close()
    end, seen = time.monotonic() + wait_s, set(threads_before) | {threading.get_ident()}
    while True:                                 # again after each round: a turn that ends starts the chat's summary
        late = [t for t in threading.enumerate() if t.ident not in seen
                and getattr(getattr(t, "_target", None), "__module__", "") in _TURN_MODULES]
        if not late:
            return
        for t in late:
            while t.ident is None and time.monotonic() < end:      # listed, but not running yet: it cannot be joined
                time.sleep(0.01)
            seen.add(t.ident)
            if t.ident is not None:
                t.join(max(0.0, end - time.monotonic()))


def _forget_chats():
    """Chats opened live by one test (agent_api.LIVE, the deleted set, the sidebar and search caches) must not show up in the
    next test's listing or count: a worker runs hundreds of tests in one process."""
    api = sys.modules.get("meshpool_harness.ui.agent_api")
    if api is None:
        return
    with api.LOCK:
        api.LIVE.clear()
    api.DELETED.clear()
    api.QUIESCING[0] = False
    api._METAS.clear()
    api._ROWS.clear()
    api._RAW.clear()
    api._RAW_BYTES[0] = 0
    api.list_dirty()


def _forget_learned():
    """Windows and refused fields learned in one test (process-wide, keyed by model) must not trim the next test."""
    from meshpool_harness.agent import core as _AC
    from meshpool_harness.core import context as _CX
    _CX.forget()
    _CX._TABLE = None       # the window table is read once, from the data folder and C.APP: a test that moved
                            # either must not leave the next test on its copy (or on no table at all)
    _AC._REFUSED.clear()


@pytest.fixture(autouse=True)
def _env_guard():
    """Every test leaves os.environ as it found it. Set up before monkeypatch, so torn down after it: a test that calls
    monkeypatch.delenv on a variable the code under test set records that value, and monkeypatch's undo then puts it
    back (MH_MODEL, MH_CHECK_RUN and MH_AGENT_PROFILE leaked that way and changed later tests on the same worker)."""
    before = dict(os.environ)
    yield
    if os.environ != before:
        os.environ.clear()
        os.environ.update(before)


@pytest.fixture(autouse=True)
def _icon_layouts_on(monkeypatch):
    """0.0.37: a deck has no icons unless the user asks. The icon layouts' tests build decks with no user words, so
    they opt in here; test_icons_when_asked_0037 checks the product default with this removed."""
    monkeypatch.setenv("MH_ICONS_WHEN_UNKNOWN", "1")


@pytest.fixture(autouse=True)
def _deck_type_scale_guard():
    """The deck renderer keeps its type scale (T, DENSE, ARGUMENT, DENSITY) in module globals, set per deck and per
    slide by its density mode. A test that drew a present- or dense-mode deck left that scale behind and changed the
    next test on the worker (library checks measuring a layout against the wrong scale, panel text sizes). Every test
    starts and ends on the default scale."""
    import sys
    R = sys.modules.get("engines.forge.render")
    if R is not None:
        R.set_density(None)
    yield
    R = sys.modules.get("engines.forge.render")
    if R is not None:
        R.set_density(None)
        R.DENSITY.pop("deck", None)


@pytest.fixture(autouse=True)
def _deck_clock_guard():
    """A deck build starts its clock (timeline.begin) and the module keeps it until the next build. A test that built
    a deck left it running, and six minutes later a test on the same worker that calls one step of a build by itself
    (figure tracing) was told the time was spent. The app starts the clock anew with every build."""
    import sys
    for when in ("before", "after"):
        TL = sys.modules.get("engines.forge.timeline")
        if TL is not None:
            TL._T.clear()
        if when == "before":
            yield


@pytest.fixture(autouse=True)
def _offline_gateway(monkeypatch, tmp_path):
    """No test probes the real endpoint, and no endpoint state leaks between tests."""
    from meshpool_harness.agent.core import Agent
    from meshpool_harness.core import gateway as GW
    GW.reset()
    from meshpool_harness import config as _C
    monkeypatch.setattr(_C, "SHELL", {}, raising=False)             # the shell's own endpoint values and the injected names are
    monkeypatch.setattr(_C, "_INJECTED", set())         # per-process state: no test inherits another's
    env_before = dict(os.environ)       # app code may load a test's config into os.environ (C.load_into_env): undone below
    from meshpool_harness.core import modelcaps as MCAPS
    monkeypatch.setenv("MH_CAPS_LEARNED", str(tmp_path / "caps_learned.json"))   # learned facts never reach the real folder
    MCAPS.reset()
    _forget_learned()
    _forget_chats()
    # Loopback mocks count as local servers, which wait 15 min for a first byte and 5 min between bytes (H-06): tests that
    # check the timeouts use short ones, so the local floors are off here (the H-06 test turns them on).
    monkeypatch.setenv("MH_LOCAL_FIRST_BYTE_S", "1")
    monkeypatch.setenv("MH_LOCAL_IDLE_S", "1")
    # A test that misses its mock must fail, never reach a real model: a module reload once let a patched Agent fall
    # through to the live endpoint (12 paid calls). Tests that run a mock server set their own URL after this.
    monkeypatch.setenv("MESHPOOL_BASE_URL", "http://127.0.0.1:9/v1")
    # a placeholder key: the mock clients and fake _post need one, and the real data folder's settings (a developer's
    # own key) are never read. Per test, not for the whole run: set at import, the key and the dead address reached the
    # app servers the UI tests start in module fixtures and overrode their own (test_ui_xss, test_ws09_ui, ...)
    monkeypatch.setenv("MESHPOOL_API_KEY", "sk-test-placeholder")
    monkeypatch.setenv("MH_FETCH_LOGOS", "0")           # logos.py never reaches the internet in tests
    monkeypatch.setenv("MH_AUTO_ROUTE", "0")            # unit tests drive a bare Agent; test_ws20_cli_route opts in
    monkeypatch.setenv("MH_CLASSIFY_TIMEOUT", "1")      # a routing hint against the dead URL above gives up fast
    monkeypatch.setenv("MH_ROUTING_LOG", "0")           # tests never write a routing log (the log test turns it on)
    # ordinary work in the folder runs without a question in the OS sandbox (0.0.18); the permission tests written for
    # the questions keep testing them on machines with bubblewrap (CI) too. test_sandbox_auto.py turns it on.
    monkeypatch.setenv("MH_SANDBOX_AUTO", "0")
    # Unit tests exercise the mechanisms with no shipped profile assignment (app/defaults/profiles.json picks the
    # Codex-design engine for every route); test_profiles.test_shipped_assignment and test_codex_engine test that file.
    monkeypatch.setenv("MH_PROFILES_DEFAULTS", "none")
    # Never the real data folder: a saved company profile, settings or memory on the developer's machine must not
    # change what a test sees (the brief tests failed on machines with a saved company look).
    iso = tmp_path.parent / (tmp_path.name + "_mh_home")   # beside tmp_path: tests list and create inside tmp_path
    iso.mkdir(exist_ok=True)
    monkeypatch.setenv("MESHPOOL_HOME", str(iso))
    monkeypatch.setenv("MH_SLOTS_DIR", str(tmp_path / "gateway-slots"))   # never the machine's real temp folder
    # the shared LibreOffice (lo_shared.py) outlives a test and is shared by every process: tests that stub the
    # one-off run or count LibreOffice starts get the per-process paths; test_lo_shared turns it on in a folder of its own
    monkeypatch.setenv("MH_LO_SHARED", "0")
    monkeypatch.setenv("MH_ONLINE_LIBRARY", "0")       # the online slide library is never fetched in tests (its own test opts in)
    monkeypatch.setenv("MH_LO_SHARED_DIR", str(tmp_path / "lo-shared"))
    monkeypatch.setenv("MH_REVIEW_CALIBRATION", "0")    # reviewer tests grade raw; the calibration has its own test
    monkeypatch.setattr(Agent, "_probe", lambda self, base, key, model: "HTTP 0: offline in tests")
    # The reader of requests makes a call of its own before a turn. A test that fakes only the agent's calls would have it knock at the dead
    # address above, which marks the address down for the turn too. Code reads the request unless a test brings a reader (test_job_sheet*.py).
    from engines.review import job as _JOB
    _JOB.live_model = getattr(_JOB, "live_model", _JOB.model)
    monkeypatch.setattr(_JOB, "model", lambda: None)
    monkeypatch.setattr(_JOB, "READER_AT_ONCE", 0.5)        # a reader whose answers are written down is there with the message; a real one never is
    # With no reader the agent is asked after each turn whether it owes a file (Session._late). A test that writes down the agent's answers has none
    # for that question unless it is about it (test_file_net.py).
    from meshpool_harness import file_net as _FN
    monkeypatch.setattr(_FN, "ASK", False)
    threads_before = {t.ident for t in threading.enumerate()}
    yield
    _stop_live_chats(threads_before)
    shutil.rmtree(iso, ignore_errors=True)     # up to 8 MB a test, 25 GB for the whole suite: pytest does not know this folder
    os.environ.clear()                  # e.g. MH_API_WIRE=anthropic from one test sent later agents down the wrong wire
    os.environ.update(env_before)
    GW.reset()
    MCAPS.reset()
    _forget_learned()
    _forget_chats()

from engines.forge import common as _forge_common  # noqa: E402
_forge_common.CHECKS_RAISE = True                 # a deck check that breaks is skipped in the app, and an error here


def _any_installed_chromium():
    """A browser test whose own Chromium build is not here uses the one that is. It used to skip, so a whole run could
    pass without opening a page. A test that names its browser (executable_path, channel) is left alone."""
    try:
        from playwright.sync_api import BrowserType
    except ImportError:
        return
    own = BrowserType.launch

    def launch(self, **kw):
        try:
            return own(self, **kw)
        except Exception as e:  # noqa: BLE001
            if "Executable doesn't exist" not in str(e) or kw.get("executable_path") or kw.get("channel") or self.name != "chromium":
                raise
            root = os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or "/opt/pw-browsers"
            here = [os.environ.get("MH_TEST_CHROMIUM") or "", os.path.join(root, "chromium"),
                    *sorted(glob.glob(os.path.join(root, "chromium-*", "chrome-linux*", "chrome")), reverse=True)]
            exe = next((x for x in here if x and os.path.isfile(x)), None)
            if not exe:
                raise
            return own(self, **kw, executable_path=exe)
    BrowserType.launch = launch


_any_installed_chromium()
