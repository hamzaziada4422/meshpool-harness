"""testkit/live_run.py, the only door to a paid model for the look and quality team: against testkit/mock_llm.py only."""
import importlib.util
import json
import os
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

pytest.importorskip("fcntl")
KIT = Path(__file__).resolve().parents[2] / "testkit"
KEY = "test-key-1234"                                   # the one key the mock takes
FLASH = "deepseek-v4.1-flash"
SECRET = "the Harbourline savings figure"
spec = importlib.util.spec_from_file_location("live_run_under_test", KIT / "live_run.py")
LR = importlib.util.module_from_spec(spec)
spec.loader.exec_module(LR)
OPEN = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def post(base, body, path="/v1/chat/completions"):
    req = urllib.request.Request(base + path, json.dumps(body).encode(), {"Authorization": "Bearer anything"})
    try:
        with OPEN.open(req, timeout=60) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def ask(text=SECRET, **kw):
    return {"model": FLASH, "max_tokens": 1000, "messages": [{"role": "user", "content": text}], **kw}


def free_port():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def mock(tmp_path):
    port, log = free_port(), tmp_path / "mock.jsonl"
    p = subprocess.Popen([sys.executable, str(KIT / "mock_llm.py"), str(port), str(log)],
                         env={**os.environ, "MOCK_FAULT_SLOW": "30"})
    for _ in range(100):
        try:
            OPEN.open(f"http://127.0.0.1:{port}/v1/models", timeout=2).close()
            break
        except OSError:
            time.sleep(0.1)
    yield f"http://127.0.0.1:{port}/v1", lambda: len(log.read_text().splitlines()) if log.exists() else 0
    p.kill()
    p.wait()


@pytest.fixture
def door(tmp_path):
    """Starts the real command; gives (address, ledger lines, process)."""
    ledger, running = tmp_path / "live_calls.jsonl", []

    def start(upstream, budget="10", tag="memo-01/before"):
        env = {**os.environ, "MESHPOOL_API_KEY": KEY, "MESHPOOL_LIVE_BUDGET_USD": budget}
        p = subprocess.Popen([sys.executable, str(KIT / "live_run.py"), "--port", "0", "--upstream", upstream,
                              "--ledger", str(ledger), "--tag", tag], env=env, stdout=subprocess.PIPE, text=True)
        running.append(p)
        first = p.stdout.readline()
        return first.split()[2].removesuffix("/v1,") if first.startswith("live_run on") else "", p

    start.path = ledger
    start.rows = lambda: [json.loads(x) for x in ledger.read_text().splitlines()] if ledger.exists() else []
    yield start
    for p in running:
        p.kill()
        p.wait()


def cli(*args, **env):
    clean = {k: v for k, v in os.environ.items() if not k.startswith("MESHPOOL_")}
    return subprocess.run([sys.executable, str(KIT / "live_run.py"), *args], env={**clean, **env}, capture_output=True,
                          text=True, timeout=60)


def test_a_normal_call_is_reserved_then_settled(mock, door):
    base, _ = door(mock[0])
    code, text = post(base, ask())
    assert code == 200 and json.loads(text)["choices"]
    first, last = door.rows()
    assert first["state"] == "reserved" and last["state"] == "settled" and first["id"] == last["id"]
    assert last["tag"] == "memo-01/before" and last["model"] == FLASH
    assert (last["tokens_in"], last["tokens_out"], last["cached"]) == (1000, 50, 800)
    assert last["counted_in"] == 1000
    assert last["cost"] == last["total"] == pytest.approx((1000 * 0.30 + 50 * 1.20) / 1e6)      # the peak list price
    assert first["cost"] >= last["cost"] and first["tokens_out"] == 1000
    assert OPEN.open(base + "/v1/models", timeout=5).status == 200 and mock[1]() == 1             # answered here
    out = cli("--status", "--ledger", str(door.path), MESHPOOL_LIVE_BUDGET_USD="10").stdout
    assert "spent 0.0004 USD, room left 9.4996 USD of 9.50" in out


def test_the_tag_can_change_between_asks(mock, door):
    base, _ = door(mock[0])
    assert cli("--set-tag", "book-02/after", "--port", base.rsplit(":", 1)[1]).returncode == 0
    assert post(base, {"tag": SECRET}, "/tag")[0] == 400
    post(base, ask())
    assert {r["tag"] for r in door.rows()} == {"book-02/after"}


def test_a_stream_asks_for_usage_and_is_settled(mock, door):
    base, _ = door(mock[0])
    code, text = post(base, ask(stream=True))
    assert code == 200 and text.rstrip().endswith("data: [DONE]")
    assert door.rows()[-1]["state"] == "settled" and door.rows()[-1]["tokens_out"] == 50
    body = LR.prepare(ask(stream=True, stream_options={"x": 1}))[0]
    assert body["stream_options"] == {"x": 1, "include_usage": True}


@pytest.mark.parametrize("fault, stream, code", [("500", False, 500), ("429", True, 429), ("cutnostop", True, 200)])
def test_failed_calls_stay_at_the_highest_cost(mock, door, fault, stream, code):
    base, _ = door(mock[0])
    for n in (1, 2):                                                       # a retry is a call of its own
        assert post(base, ask(f"FAULT:{fault}", stream=stream))[0] == code
        first, last = door.rows()[-2:]
        assert last["state"] == "kept at the highest" and last["cost"] == first["cost"] > 0
        assert last["total"] == pytest.approx(n * first["cost"])


def test_three_failures_in_a_row_stop_everything(mock, door):
    base, p = door(mock[0])
    bad, good, probe = ask("FAULT:500"), ask(), ask(max_tokens=1)
    for body in (bad, bad, good, bad, bad, probe):                         # a good call starts the count again
        post(base, body)
    assert post(base, good)[0] == 200                                      # two in a row is not three
    for body in (bad, bad, probe, bad):                                    # a probe that works does not
        post(base, body)
    sent = mock[1]()
    for body in (good, probe):
        code, text = post(base, body)
        assert code == 402 and "start it again" in text
    assert mock[1]() == sent
    p.kill()
    p.wait()
    assert post(door(mock[0])[0], good)[0] == 200


class Odd(BaseHTTPRequestHandler):
    """Replies the mock cannot give: the class attribute `reply`, after `wait`."""
    reply: dict = {}
    code, wait, now, most, seen = 200, 0.0, 0, 0, 0

    def log_message(self, *a):
        pass

    def do_POST(self):
        c = type(self)
        self.rfile.read(int(self.headers["Content-Length"]))
        c.now += 1
        c.seen += 1
        c.most = max(c.most, c.now)
        time.sleep(c.wait)
        c.now -= 1
        raw = json.dumps(c.reply).encode()
        self.send_response(c.code)
        if c.code == 302:
            self.send_header("Location", self.path)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


@pytest.fixture
def odd():
    kind = type("OddNow", (Odd,), {})
    srv = ThreadingHTTPServer(("127.0.0.1", 0), kind)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield kind, f"http://127.0.0.1:{srv.server_port}/v1"
    srv.shutdown()


def test_no_usage_stays_at_the_highest_cost(odd, door):
    kind, up = odd
    base, _ = door(up)
    usage = {"prompt_tokens": 10, "completion_tokens": 5}
    for reply, state in (({"choices": []}, "kept at the highest"),
                         ({"usage": {"prompt_tokens": 0, "completion_tokens": 0}}, "kept at the highest"),
                         ({"usage": usage, "model": f"deepseek/{FLASH}"}, "settled"),
                         ({"usage": usage, "model": "somebody-elses-model"}, "kept at the highest")):
        kind.reply = reply
        assert post(base, ask())[0] == 200
        assert door.rows()[-1]["state"] == state, reply
    kind.reply = {"usage": usage, "model": "claude-opus-5.5"}              # a dearer model answered
    post(base, ask())
    assert door.rows()[-1]["cost"] == pytest.approx((door.rows()[-1]["counted_in"] * 8 + 5 * 20) / 1e6)


def test_what_a_reply_leaves_out_is_counted(odd, door):
    kind, up = odd
    base, _ = door(up)
    usage = {"prompt_tokens": 100, "completion_tokens": 5}
    kind.reply = {"usage": usage}
    post(base, ask(tools=[{"type": "function", "function": {"name": "t", "description": "x" * 30_000}}]))
    first, last = door.rows()
    assert last["tokens_in"] == 100 and 16_000 < last["counted_in"] == LR.counted(100, first["tokens_in"]) < first["tokens_in"]
    assert last["cost"] == pytest.approx((last["counted_in"] * 0.30 + 5 * 1.20) / 1e6, abs=1e-6)
    for msg, end, out in (({"content": "ok", "reasoning_content": "\u0645" * 1000}, "stop", 601), ({"content": "ok"}, "length", 1000),
                          ({"tool_calls": [{"function": {"arguments": "x" * 100}}]}, "stop", 30), ({"content": "ok"}, "stop", 5)):
        kind.reply = {"usage": usage, "choices": [{"message": msg, "finish_reason": end}]}
        post(base, ask())
        assert (door.rows()[-1]["tokens_out"], door.rows()[-1]["counted_out"]) == (5, out)
    for size, reported in ((94, 72), (732, 224), (934, 246), (41702, 7927), (53875, 10985)):   # seen on meshpool-fast
        assert LR.counted(0, size) >= reported


def test_a_correcting_line_counts_after_a_restart(mock, door):
    base, p = door(mock[0])
    post(base, ask())
    before = door.rows()[-1]["total"]
    p.kill()
    p.wait()
    LR.Ledger(door.path).write(before, id="correction-1", tag="all/before", model="all", state="corrected", cost=9.4)
    base, _ = door(mock[0])
    with OPEN.open(base + "/status", timeout=5) as r:
        assert json.loads(r.read())["spent"] == pytest.approx(before + 9.4)
    assert post(base, ask(max_tokens=90_000))[0] == 402
    assert post(base, ask(max_tokens=50))[0] == 200 and door.rows()[-1]["total"] > before + 9.4


def test_redirects_are_not_followed(odd, door):
    kind, up = odd
    kind.code = 302
    base, _ = door(up)
    assert post(base, ask())[0] == 502
    assert kind.seen == 1 and door.rows()[-1]["state"] == "kept at the highest"


def test_one_call_at_a_time(odd, door):
    kind, up = odd
    kind.wait, kind.reply = 0.3, {"usage": {"prompt_tokens": 10, "completion_tokens": 5}}
    base, _ = door(up)
    ts = [threading.Thread(target=post, args=(base, ask())) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert kind.most == 1 and kind.seen == 4
    assert [r["state"] for r in door.rows()] == ["reserved", "settled"] * 4


def test_what_has_no_known_price_is_refused(mock, door):
    base, _ = door(mock[0])
    for body in (ask(model="somebody-elses-model"), ask(fallbacks=["claude-opus-5.5"]), ask(service_tier="priority"),
                 ask(tools=[{"type": "web_search"}]), ask(max_tokens=-1), ask(n="2"),
                 ask([{"type": "input_audio", "input_audio": {}}])):
        code, text = post(base, body)
        assert code == 400 and "live_run" in text, body
    assert post(base, ask(), "/v1/embeddings")[0] == 404
    assert mock[1]() == 0 and door.rows() == []


def test_the_highest_cost_counts_everything():
    plain = {k: v for k, v in ask().items() if k != "max_tokens"}
    body, _, rows, most_in, most_out = LR.prepare(plain)
    assert body["max_tokens"] == most_out == LR.DEFAULT_OUT and "max_tokens" not in plain
    assert LR.prepare(ask(n=3))[4] == 3000
    assert LR.prepare(ask(max_completion_tokens=4000))[4] == 4000
    assert LR.prepare(ask("\u0645" * 500))[3] >= 1000                     # Arabic: two bytes a letter
    pic = [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + "A" * 900_000}}]
    assert LR.IMAGE_TOKENS < LR.prepare(ask(pic))[3] < LR.IMAGE_TOKENS + 1000
    assert LR.rates(rows, 1) == (0.30, 1.20)
    haiku = LR.prices("claude-haiku-5.5")
    assert LR.rates(haiku, 1000) == (0.125, 0.5) and LR.rates(haiku, 100_001) == (0.625, 2.5)
    assert LR.used({"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 40}) == (10, 30, 0)     # thinking


def test_over_the_cap_is_refused_and_not_sent(mock, door):
    assert LR.cap_of("20") == LR.cap_of("500") == 19.5 and LR.cap_of("2") == 1.5
    door.path.write_text(json.dumps({"id": "earlier", "cost": 19.4995}) + "\n")
    base, _ = door(mock[0], budget="500")
    code, text = post(base, ask())
    assert code == 402 and "refused and nothing was sent" in text
    assert mock[1]() == 0 and len(door.rows()) == 1
    assert post(base, ask(max_tokens=50))[0] == 200                        # a small one still fits
    door.path.write_text("not a line of the ledger\n")                     # read again at each call
    assert post(base, ask(max_tokens=50))[0] == 500 and mock[1]() == 1


def test_a_crash_between_reserve_and_settle_counts_at_the_highest(mock, door):
    base, p = door(mock[0])
    threading.Thread(target=lambda: pytest.raises(OSError, post, base, ask("FAULT:slow")), daemon=True).start()
    for _ in range(100):
        if door.rows():
            break
        time.sleep(0.1)
    p.send_signal(signal.SIGKILL)
    p.wait()
    (row,) = door.rows()
    assert row["state"] == "reserved" and LR.Ledger(door.path).spent() == row["cost"] > 0
    base, _ = door(mock[0])                                                # the lock went with the process
    assert post(base, ask())[0] == 200
    assert door.rows()[-1]["total"] == pytest.approx(row["cost"] + door.rows()[-1]["cost"])


def test_a_second_process_cannot_start(mock, door):
    assert door(mock[0])[0]
    r = cli("--port", "0", "--upstream", mock[0], "--ledger", str(door.path), MESHPOOL_API_KEY=KEY,
            MESHPOOL_LIVE_BUDGET_USD="10")
    assert r.returncode and "already running" in r.stderr


def test_other_hosts_are_refused(tmp_path):
    for url in ("https://api.deepseek.com/v1", "http://llm.meshpool.ai/v1", "https://llm.meshpool.ai.evil.example/v1",
                "https://127.0.0.1.evil.example/v1", "https://llm.meshpool.ai@evil.example/v1", "http://10.0.0.1/v1",
                "https://llm.meshpool.ai:8443/v1", "file:///etc/passwd", ""):
        with pytest.raises(SystemExit):
            LR.check_upstream(url)
    assert LR.check_upstream(LR.UPSTREAM) == "https://llm.meshpool.ai/v1"
    assert LR.check_upstream("http://127.0.0.1:9/v1/") == "http://127.0.0.1:9/v1"
    both = {"MESHPOOL_API_KEY": KEY, "MESHPOOL_LIVE_BUDGET_USD": "10"}
    r = cli("--port", "0", "--ledger", str(tmp_path / "own.jsonl"), **both)     # no second ledger for the real gateway
    assert r.returncode and "--ledger" in r.stderr


def test_it_starts_only_with_a_key_and_a_budget(tmp_path):
    here = ("--port", "0", "--upstream", "http://127.0.0.1:9/v1", "--ledger", str(tmp_path / "l.jsonl"))
    for env in ({}, {"MESHPOOL_API_KEY": KEY}, {"MESHPOOL_LIVE_BUDGET_USD": "10"},
                {"MESHPOOL_API_KEY": KEY, "MESHPOOL_LIVE_BUDGET_USD": "nan"}):
        assert "No calls are made" in cli(*here, **env).stderr


def test_the_ledger_has_no_key_and_no_text(mock, door):
    base, _ = door(mock[0])
    for body in (ask(), ask(stream=True), ask(f"FAULT:401 {SECRET}")):
        post(base, body)
    text = door.path.read_text()
    assert len(text.splitlines()) == 6 and KEY not in text and "Harbourline" not in text and "Bearer" not in text
    assert set(json.loads(text.splitlines()[0])) == {"time", "id", "tag", "model", "state", "tokens_in", "tokens_out",
                                                     "cached", "cost", "total"}
