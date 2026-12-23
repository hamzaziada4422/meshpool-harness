"""The consumer-journey kit (testkit/run_all.sh) itself: a suite that failed, crashed or never ran turns the run red, its
fixtures are the same bytes every time, it stops only its own programs, and it starts its test apps so the browser
scripts can open their page. The suites need a browser and are not run here."""
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

KIT = Path(__file__).resolve().parents[2] / "testkit"


def _mod(name):
    spec = importlib.util.spec_from_file_location("kit_" + name, KIT / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _summary(tmp_path, suites, asked):
    for name, (text, rc) in suites.items():
        (tmp_path / f"{name}.txt").write_text(text)
        if rc is not None:
            (tmp_path / f"{name}.rc").write_text(f"{rc}\n")
    return subprocess.run([sys.executable, str(KIT / "run_summary.py"), str(tmp_path), *asked], capture_output=True,
                          text=True, timeout=60)


def test_a_green_run_prints_one_line_per_suite(tmp_path):
    r = _summary(tmp_path, {"a": ("PASS x\n\n3/3 passed\n", 0), "b": ("9/9 passed, 40 clicks\n", 0)}, ["a", "b"])
    lines = r.stdout.splitlines()[1:]
    assert r.returncode == 0 and len(lines) == 3 and lines[-1] == "2 of 2 suites green"
    assert re.match(r"a +3 passed +0 failed +ok$", lines[0]) and re.match(r"b +9 passed +0 failed +ok$", lines[1])


@pytest.mark.parametrize("out, words", [
    (None, "did not run"),
    (("3/4 passed\n", 1), "failed"),
    (("3/4 passed\n", 0), "failed"),                            # the script forgot its exit code
    (("CRASH no page\n", 2), "crashed: no result"),
    (("", 0), "crashed: no result"),                            # ended quietly without checking anything
    (("0/0 passed\n", 0), "checked nothing"),
    (("4/4 passed\n", 2), "crashed after its checks"),
    (("4/4 passed\n", 124), "time limit"),
    (("4/4 passed\n", None), "stopped before it finished"),
])
def test_a_suite_that_did_not_pass_fails_the_run(tmp_path, out, words):
    r = _summary(tmp_path, {"good": ("1/1 passed\n", 0), **({"bad": out} if out else {})}, ["good", "bad"])
    line = next(ln for ln in r.stdout.splitlines() if ln.startswith("bad "))
    assert r.returncode == 1 and "FAILED" in line and words in line and "look at: bad" in r.stdout


@pytest.mark.parametrize("row, ok", [
    ('{"host": "127.0.0.1:8911", "cost": 0.2}', True), ('{"host": "localhost", "cost": 0}', True),
    ('{"host": "llm.meshpool.ai", "cost": 0.00002565}', False), ('{"host": "127.0.0.1.example.com"}', False),
    ('{"cost": 0}', False), ("{half a li", False),
])
def test_a_call_to_a_real_model_fails_a_green_run(tmp_path, row, ok):
    """The fresh-install app once checked its key on the real server, and the run said nothing."""
    log = tmp_path / "home-fresh/usage/calls-2026-12.jsonl"
    log.parent.mkdir(parents=True)
    log.write_text('{"host": "127.0.0.1:8911"}\n' + row + "\n")
    r = _summary(tmp_path, {"a": ("3/3 passed\n", 0)}, ["a"])
    assert "1 of 1 suites green" in r.stdout and r.returncode == (0 if ok else 1), r.stdout
    assert ("not on this computer" in r.stdout) == (not ok)


@pytest.mark.skipif(not shutil.which("bash"), reason="needs bash")
def test_no_kit_script_can_start_an_app_that_reaches_outside(tmp_path):
    """Every script that starts an app first drops accounts and sends all outside addresses to a proxy that is not there:
    a tester's proxy can add a real key to calls by itself."""
    r = subprocess.run(["bash", "-c", '. "$0" && exec "$1" -c "$2"', str(KIT / "no_paid_calls.sh"), sys.executable,
                        "import os, json, urllib.request as u; print(json.dumps([u.getproxies(), "
                        "[bool(u.proxy_bypass(h)) for h in ('127.0.0.1', 'localhost', 'llm.meshpool.ai')], "
                        "[k for k in os.environ if k.startswith(('OPENAI_', 'MESHPOOL_', 'DEEPSEEK_'))]]))"],
                       env=dict(os.environ, HTTPS_PROXY="http://signing.example:1", https_proxy="http://signing.example:1",
                                NO_PROXY="llm.meshpool.ai", OPENAI_API_KEY="x", DEEPSEEK_API_KEY="x", MESHPOOL_API_KEY="x"),
                       capture_output=True, text=True, timeout=60)
    proxies, bypass, left = json.loads(r.stdout)
    assert proxies["https"] == proxies["http"] == proxies["all"] == "http://127.0.0.1:9", r.stderr
    assert bypass == [True, True, False] and left == []
    for name in ("run_all.sh", "update_flow.sh", "dev_app.sh"):
        sh = _code(name)
        assert sh.index("/testkit/no_paid_calls.sh") < sh.index("meshpool_harness ui --port"), name
    assert "home-fresh/meshpool.config" in _code("run_all.sh")             # the address is saved, not only in the environment


def _bytes(folder):
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.rglob("*"))
            if p.is_file()}


def test_the_fixtures_are_the_same_every_time_and_hold_what_the_suites_need(tmp_path, monkeypatch):
    for m in ("docx", "pptx", "openpyxl", "reportlab", "PIL"):
        pytest.importorskip(m)
    monkeypatch.syspath_prepend(str(KIT))
    fx = _mod("make_fixtures")
    fx.main(tmp_path / "qa", "python3")
    first = _bytes(tmp_path / "qa")
    time.sleep(2.1)                               # another time and another process: no date and no order may leak in
    subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import pathlib, make_fixtures; "
                    "make_fixtures.main(pathlib.Path(sys.argv[2]), 'python3')", str(KIT), str(tmp_path / "qa")],
                   env=dict(os.environ, PYTHONHASHSEED="7"), check=True, timeout=120)
    assert _bytes(tmp_path / "qa") == first
    assert set(first) == {str(Path(p)) for p in (
        "fakehome/.claude/skills/claude-skill/SKILL.md", "fakehome/.codex/skills/codex-skill/SKILL.md",
        "fakehome/calc_mcp.py", "fakehome/.config/Claude/claude_desktop_config.json", "fakehome/.cursor/mcp.json",
        "fakehome/.codex/config.toml", *(f"proj-src/{n}" for n in (
            "sample.docx", "sample.pptx", "sample.xlsx", "data.csv", "report.pdf", "scan.pdf", "model.pbix", "ru.png",
            "attached.txt", "notes/readme.md")))}
    src = tmp_path / "qa/proj-src"
    rows = (src / "data.csv").read_text().splitlines()
    assert rows[0] == "month,revenue,costs" and len(rows) == 31
    from pypdf import PdfReader
    assert "Quarterly report" in PdfReader(src / "report.pdf").pages[0].extract_text()
    assert not PdfReader(src / "scan.pdf").pages[0].extract_text().strip()     # a picture of text, for the text reader


def test_the_fixture_mcp_server_calculates(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(KIT))
    (tmp_path / "calc.py").write_text(_mod("make_fixtures").CALC_MCP)
    ask = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
           {"jsonrpc": "2.0", "method": "notifications/initialized"},
           {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
           {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "calculate", "arguments": {"expression": "6*7"}}}]
    r = subprocess.run([sys.executable, str(tmp_path / "calc.py")], input="\n".join(map(json.dumps, ask)),
                       capture_output=True, text=True, timeout=60)
    out = [json.loads(x) for x in r.stdout.splitlines()]
    assert [x["id"] for x in out] == [1, 2, 3] and out[1]["result"]["tools"][0]["name"] == "calculate"
    assert out[2]["result"]["content"][0]["text"] == "42"


def _code(name):
    return "\n".join(ln for ln in (KIT / name).read_text(encoding="utf-8").splitlines() if not ln.lstrip().startswith("#"))


def test_the_kit_starts_apps_the_browser_can_open_and_stops_only_its_own():
    sh, upd = _code("run_all.sh"), _code("update_flow.sh")
    assert "MH_UI_OPEN_PAGE=1" in sh and "MH_UI_OPEN_PAGE=1" in upd            # the page needs the launch key otherwise
    assert "pkill" not in sh and "pkill" not in upd                            # by process id, never by a name pattern
    assert sh.rstrip().endswith('"$PY" run_summary.py "$OUT" $SUITES')          # its exit code is the run's
    asked = re.search(r'^SUITES="([^"]+)"', sh, re.M).group(1).split()
    assert asked == re.findall(r"^suite (\w+)", sh.replace("for f in intr modes v24; do suite $f", "suite intr\nsuite modes\nsuite v24\n#"), re.M)


@pytest.mark.skipif(not shutil.which("bash") or not Path("/proc/self/cwd").exists(), reason="reads /proc")
def test_a_developers_own_app_is_never_taken_for_the_kits(tmp_path):
    """kit_process: the command line and the folder must both be this checkout's."""
    sh = (KIT / "run_all.sh").read_text(encoding="utf-8")
    fns = sh[sh.index("cwd_of() {"):sh.index("stop_pids() {")]
    pkg, other = tmp_path / "app", tmp_path / "other"
    procs = []
    try:
        for d in (pkg, other):
            (d / "meshpool_harness").mkdir(parents=True)
            (d / "meshpool_harness/__main__.py").write_text("import time; print('up', flush=True); time.sleep(60)\n")
        for d, port in ((pkg, "8799"), (other, "8799"), (pkg, "8765")):
            procs.append(subprocess.Popen([sys.executable, "-m", "meshpool_harness", "ui", "--port", port], cwd=d,
                                          stdout=subprocess.PIPE))
            procs[-1].stdout.readline()
        for wide in ({}, {"COLUMNS": "40"}):                       # ps cuts a command line at COLUMNS where it is set
            got = [subprocess.run(["bash", "-c", f'R="{tmp_path}"\n{fns}\nkit_process {p.pid}'], timeout=30,
                                  env={**{k: v for k, v in os.environ.items() if k != "COLUMNS"}, **wide}).returncode == 0
                   for p in procs]
            assert got == [True, False, False], wide
    finally:
        for p in procs:
            p.kill()
            p.wait()


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_the_scroll_audit_never_skips_an_engine_that_is_not_there(tmp_path):
    """ENGINE=webkit with neither Playwright's WebKit nor WebKitGTK is a crash (exit 1), not a quiet pass."""
    pw = tmp_path / "node_modules/playwright"
    pw.mkdir(parents=True)
    (pw / "index.js").write_text("exports.webkit = {executablePath: () => '/nowhere/webkit'};")
    for f in ("scroll_audit.js", "webkit_gtk.js"):
        shutil.copy(KIT / f, tmp_path / f)
    node = shutil.which("node")
    sh = tmp_path / "bin"
    sh.mkdir()
    (sh / "sh").symlink_to(shutil.which("sh"))
    r = subprocess.run([node, "scroll_audit.js", "1", "out.json"], cwd=tmp_path, capture_output=True, text=True, timeout=60,
                       env={"PATH": str(sh), "ENGINE": "webkit"})
    assert r.returncode == 1 and "WebKitGTK is not installed" in r.stdout, (r.stdout, r.stderr)
