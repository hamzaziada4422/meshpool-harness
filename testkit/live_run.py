"""The only door to a paid model for the look and quality team: a local forwarding server with a ledger and a cap.

    MESHPOOL_API_KEY=... MESHPOOL_LIVE_BUDGET_USD=10 python testkit/live_run.py [--port 8920] [--tag memo-01/before]
    python testkit/live_run.py --set-tag memo-01/after      # what the next calls are for: ask id / arm
    python testkit/live_run.py --status                     # spent, room left

The app under test gets MESHPOOL_BASE_URL=http://127.0.0.1:8920/v1 and any made-up key; it stays in a shell with
swarm_env.sh, so this server is its only way out. Start this server itself in a shell WITHOUT swarm_env.sh.

Every call: one at a time; the highest it can cost is worked out from the price table (app/defaults/prices.json) and
written to the ledger before it is sent; the real token numbers replace that only when the reply was complete and said
what it used (tokens_in and tokens_out are what the reply said, counted_in and counted_out what is charged, never less). Failed, broken and silent replies, and a crash, stay at the highest cost. A call that could take the total
past the cap (the budget, at most 20 USD, less 0.50) is refused with 402. After three failed calls in a row everything
is refused until someone stops this server and starts it again: an app that keeps trying would spend the budget.

The ledger is docs/plan/finance/live_calls.jsonl in the main checkout, one for all worktrees, so nobody gets a second
budget by starting from another folder. It holds no key and no text of any message. Tests use a model on this computer:
--upstream http://127.0.0.1:PORT/v1 --ledger FILE (the real gateway always uses the one ledger).
"""
from __future__ import annotations

import argparse
import fcntl
import http.client
import ipaddress
import json
import math
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from meshpool_harness.core import usage as U  # noqa: E402  the app's price table and its spellings of a model name

GATEWAY = "llm.meshpool.ai"
UPSTREAM = f"https://{GATEWAY}/v1"
MAX_BUDGET, MARGIN = 20.0, 0.50
DEFAULT_OUT = 8192                       # written into a request that names no output limit (the app's own default)
IMAGE_TOKENS = 20_000                    # counted for a picture: above what any model in the table bills for one
# The least a finished call is charged for, in tokens per byte of the whole request, tools included, and a few more for a
# very small one. Some models leave the tool list out of the input they report (2,500 tokens for a request that
# meshpool-fast reports as 8,100). Twice the most seen on 81 calls to meshpool-fast, Arabic too (0.26, 23 Dec 2026).
PER_BYTE, PER_CALL = 0.55, 64
OUT_PER_BYTE = 0.30                      # the same for the reply, thinking included, when it is sent but not reported
TIMEOUT = 600
MAX_FAILS = 3                            # failed calls in a row, then nothing more until someone starts it again
PROBE = 100                              # a reply limit under this is the app asking "are you there", not work
TAG = re.compile(r"[A-Za-z0-9._-]{1,60}/[A-Za-z0-9._-]{1,40}")
# Parts of a request that can be billed beyond its tokens at the table's price, or send it to another model.
UNPRICED = ("fallbacks", "models", "route", "plugins", "web_search_options", "audio", "prediction", "best_of")


class Refused(Exception):
    def __init__(self, code: int, why: str):
        super().__init__(why)
        self.code = code


# ---------------------------------------------------------------- cap, upstream, prices

def cap_of(raw: str | None) -> float:
    try:
        b = float(raw or "")
    except ValueError:
        b = math.nan
    if not math.isfinite(b) or b <= MARGIN:
        raise SystemExit(f"MESHPOOL_LIVE_BUDGET_USD must be an amount above {MARGIN:.2f}. No calls are made.")
    return min(b, MAX_BUDGET) - MARGIN


def loopback(host: str) -> bool:
    try:
        return host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check_upstream(url: str) -> str:
    """The address, when it is meshpool's gateway over https or this computer. Everything else is refused."""
    try:
        u = urlsplit(url)
        host, port = u.hostname or "", u.port
    except ValueError:
        host, u, port = "", None, None
    plain = u is not None and not (u.username or u.password or u.query or u.fragment)
    if plain and ((host == GATEWAY and u.scheme == "https" and port in (None, 443))
                  or (loopback(host) and u.scheme in ("http", "https"))):
        return url.rstrip("/")
    raise SystemExit(f"Refused: only https://{GATEWAY} or an address on this computer can be called.")


def prices(model: str) -> list[dict] | None:
    """The table rows of a model, exact names only: what meshpool's gateway bills (its rate card) and the maker's list
    price. None when it has neither. meshpool_harness.core.usage may match by pattern; money does not."""
    rows = [t[c] for t in (U._host_table(GATEWAY), U._table()) for c in U._candidates(model) if c in t]
    rows = [r for r in rows if U._mk("", r.get("in"), r.get("out"))]
    return rows or None


def rates(rows: list[dict], tokens_in: int) -> tuple[float, float]:
    """The dearest (in, out) USD per 1M tokens any row has for a call of this size: list or card, peak hours, the
    long-prompt price once it applies, and writing to a cache when that costs more than plain input."""
    ins, outs = [], []
    for r in rows:
        parts = [r]
        if isinstance(r.get("peak"), dict):
            parts.append(r["peak"])
        if isinstance(r.get("long"), dict) and tokens_in > float(r["long"].get("over") or 0):
            parts.append(r["long"])
        for p in parts:
            ins += [float(p[k]) for k in ("in", "cache_write", "cache_write_1h") if p.get(k) is not None]
            outs += [float(p["out"])] if p.get("out") is not None else []
    return max(ins), max(outs)


def usd(rows: list[dict], tokens_in: int, tokens_out: int) -> float:
    pin, pout = rates(rows, tokens_in)
    return math.ceil(round(tokens_in * pin + tokens_out * pout, 3)) / 1e6      # up to the next millionth, never down


# ---------------------------------------------------------------- the request

def whole(v) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None


def input_ceiling(body: dict) -> int:
    """More tokens than the request can be: one per byte of its text (a token is at least one byte), and IMAGE_TOKENS
    for each picture in place of its data."""
    pictures = 0

    def strip(v):
        nonlocal pictures
        if isinstance(v, list):
            return [strip(x) for x in v]
        if isinstance(v, dict):
            kind = v.get("type")
            if kind == "image_url":
                pictures += 1
                return {"type": kind}
            if kind in ("input_audio", "file", "input_file", "video_url", "document"):
                raise Refused(400, f"live_run: a {kind} part has no known price, so the call is refused.")
            return {k: strip(x) for k, x in v.items()}
        return v

    text = json.dumps(strip(body), ensure_ascii=False)
    return len(text.encode("utf-8", "surrogatepass")) + pictures * IMAGE_TOKENS


def prepare(body) -> tuple[dict, str, list[dict], int, int]:
    """(the request to send, model, its prices, most tokens in, most tokens out). Refuses what cannot be priced."""
    if not isinstance(body, dict) or not isinstance(body.get("model"), str) or not isinstance(body.get("messages"), list):
        raise Refused(400, "live_run: the request needs a model and messages.")
    rows = prices(body["model"])
    if rows is None:
        raise Refused(400, "live_run: this model has no price in app/defaults/prices.json, so the call is refused.")
    bad = [k for k in UNPRICED if body.get(k)]
    if body.get("service_tier") not in (None, "auto", "default"):
        bad.append("service_tier")
    if any(not isinstance(t, dict) or t.get("type") not in ("function", "custom") for t in body.get("tools") or []):
        bad.append("tools run by the provider")
    if bad:
        raise Refused(400, f"live_run: {', '.join(bad)} can cost more than the tokens, so the call is refused.")
    body = dict(body)
    limits = [k for k in ("max_tokens", "max_completion_tokens") if body.get(k) is not None]
    if not limits:
        body["max_tokens"] = DEFAULT_OUT
        limits = ["max_tokens"]
    n = 1 if body.get("n") is None else whole(body["n"])
    outs = [whole(body[k]) for k in limits]
    if not n or not all(outs):
        raise Refused(400, "live_run: n and the output limit must be whole numbers above zero.")
    if body.get("stream"):
        body["stream_options"] = {**(body.get("stream_options") or {}), "include_usage": True}
    return body, body["model"], rows, input_ceiling(body), max(outs) * n


def counted(reported: int, most_in: int) -> int:
    """The input tokens a finished call is charged for: what the reply says, never less than our own estimate."""
    return max(reported, math.ceil(most_in * PER_BYTE) + PER_CALL)


def reply_size(choices) -> tuple[int, bool]:
    """(bytes of text, thinking and tool calls in these choices, whether one ended at the output limit)."""
    size, full = 0, False
    for c in choices if isinstance(choices, list) else []:
        m = c.get("delta") or c.get("message") or {}
        for v in (m.get("content"), m.get("reasoning_content") or m.get("reasoning"), *(m.get("tool_calls") or [])):
            v = (v.get("function") or {}).get("arguments") if isinstance(v, dict) else v
            size += len(v.encode("utf-8", "surrogatepass")) if isinstance(v, str) else 0
        full = full or c.get("finish_reason") == "length"
    return size, full


def used(u) -> tuple[int, int, int] | None:
    """(in, out, cached) tokens from a reply's usage; None when it does not say. Thinking that a provider reports
    outside the completion tokens is counted as output."""
    if not isinstance(u, dict):
        return None
    i, o = whole(u.get("prompt_tokens")), whole(u.get("completion_tokens"))
    if not i or o is None:
        return None
    details = u.get("completion_tokens_details")
    o = max(o, (whole(u.get("total_tokens")) or 0) - i, whole((details or {}).get("reasoning_tokens")) or 0)
    c = whole((u.get("prompt_tokens_details") or {}).get("cached_tokens")) or whole(u.get("prompt_cache_hit_tokens")) or 0
    return i, o, min(c, i)


# ---------------------------------------------------------------- the ledger

def main_ledger() -> Path:
    """One ledger for every worktree of this clone: in the main checkout."""
    git = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                         capture_output=True, text=True, check=True).stdout.strip()
    return Path(git).parent / "docs" / "plan" / "finance" / "live_calls.jsonl"


class Ledger:
    """Two lines per call with the same id: "reserved" at the highest cost before it is sent, then "settled" or
    "kept at the highest". The last line of an id counts. A "corrected" line is an amount of its own, added to the rest."""

    def __init__(self, path: Path):
        self.path = path

    def spent(self) -> float:
        """Read from the file every time. A line that cannot be read stops everything: the total would be a guess."""
        cost: dict[str, float] = {}
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            return 0.0
        for n, line in enumerate(lines, 1):
            try:
                row = json.loads(line)
                c = float(row["cost"])
                if not (math.isfinite(c) and c >= 0):
                    raise ValueError
                cost[str(row["id"])] = c
            except (ValueError, KeyError, TypeError):
                raise Refused(500, f"live_run: line {n} of {self.path} cannot be read, so the total is not known and no "
                                   "call is made. Repair that line first.") from None
        return round(sum(cost.values()), 6)

    def write(self, before: float, **row) -> None:
        """before: what all the other calls cost."""
        row = {"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **row, "total": round(before + row["cost"], 6)}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
        try:
            data = (json.dumps(row) + "\n").encode()
            if os.write(fd, data) != len(data):
                raise OSError("the ledger line was not written whole")
            os.fsync(fd)
        finally:
            os.close(fd)


def only_one(lock: Path):
    """The lock that makes a second runner on the same ledger impossible. The system drops it when the process ends."""
    lock.parent.mkdir(parents=True, exist_ok=True)
    f = open(lock, "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise SystemExit("Another live_run.py is already running on this ledger. Use that one.") from None
    return f


# ---------------------------------------------------------------- the server

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None                                                # the key and the text go to the checked host only


class Door(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port: int, upstream: str, key: str, cap: float, ledger: Ledger, tag: str):
        super().__init__(("127.0.0.1", port), Handler)
        self.upstream, self.key, self.cap, self.ledger, self.tag = upstream, key, cap, ledger, tag
        self.one, self.fails = threading.Lock(), 0
        proxy = [urllib.request.ProxyHandler({})] if loopback(urlsplit(upstream).hostname or "") else []
        self.opener = urllib.request.build_opener(NoRedirect, *proxy)


class Handler(BaseHTTPRequestHandler):
    server: Door

    def log_message(self, *a):
        pass

    def answer(self, code: int, obj: dict) -> None:
        self.reply(code, "application/json", json.dumps(obj).encode())

    def reply(self, code: int, kind: str, raw: bytes) -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def refuse(self, e: Refused) -> None:
        print(f"refused {e.code}: {e}", file=sys.stderr, flush=True)
        self.answer(e.code, {"error": {"message": str(e), "type": "live_run_refused", "code": str(e.code)}})

    def do_GET(self):
        s = self.server
        if self.path == "/v1/models":                              # answered here: the models that have a price
            ids = {k for t in (U._host_table(GATEWAY), U._table()) for k in t if prices(k)}
            return self.answer(200, {"object": "list", "data": [{"id": m, "object": "model"} for m in sorted(ids)]})
        if self.path == "/status":
            try:
                return self.answer(200, {"cap": s.cap, "spent": s.ledger.spent(), "tag": s.tag, "fails": s.fails})
            except Refused as e:
                return self.refuse(e)
        self.answer(404, {"error": {"message": "live_run: not here"}})

    def do_POST(self):
        s = self.server
        try:
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            try:
                body = json.loads(raw)
            except ValueError:
                raise Refused(400, "live_run: the request is not JSON.") from None
            if self.path == "/tag":
                tag = body.get("tag") if isinstance(body, dict) else None
                if not isinstance(tag, str) or not TAG.fullmatch(tag):
                    raise Refused(400, "live_run: a tag is ask id / arm, for example memo-01/before.")
                with s.one:                                        # never in the middle of a call
                    s.tag = tag
                return self.answer(200, {"tag": tag})
            if self.path != "/v1/chat/completions":
                raise Refused(404, "live_run: only /v1/chat/completions is forwarded.")
            body, model, rows, most_in, most_out = prepare(body)
            with s.one:
                self.forward(body, model, rows, most_in, most_out)
        except Refused as e:
            self.refuse(e)
        except OSError:                                            # the app hung up; the ledger already has the call
            self.close_connection = True

    def gone(self) -> bool:
        """The app stopped waiting while other calls were in front of this one: then nothing is sent."""
        try:
            return self.connection.recv(1, socket.MSG_PEEK | socket.MSG_DONTWAIT) == b""
        except BlockingIOError:
            return False
        except OSError:
            return True

    def forward(self, body: dict, model: str, rows: list[dict], most_in: int, most_out: int) -> None:
        s = self.server
        if self.gone():
            return
        if s.fails >= MAX_FAILS:
            raise Refused(402, f"live_run: {MAX_FAILS} calls in a row failed, so nothing more is sent. Find out why, then "
                               "stop live_run.py and start it again.")
        spent, most = s.ledger.spent(), usd(rows, most_in, most_out)
        if spent + most > s.cap + 1e-9:
            raise Refused(402, f"live_run: this call could cost up to {most:.4f} USD. {spent:.4f} of {s.cap:.2f} USD is "
                               "spent, so it is refused and nothing was sent.")
        row = {"id": uuid.uuid4().hex[:12], "tag": s.tag, "model": U._candidates(model)[0]}
        s.ledger.write(spent, **row, state="reserved", tokens_in=most_in, tokens_out=most_out, cached=0, cost=most)
        tokens, served, why, reply, (size, full) = self.send(body)
        if tokens and served and model != served and not model.startswith("meshpool-"):    # a router's own price holds
            other = prices(served)
            if other:
                rows = rows + other                                # another model answered: the dearer of the two
            elif row["model"] not in served.lower():
                tokens, why = None, "answered by a model with no price"
        if tokens:
            i, o, c = tokens
            count_in, count_out = counted(i, most_in), max(o, most_out if full else math.ceil(size * OUT_PER_BYTE))
            s.ledger.write(spent, **row, state="settled", tokens_in=i, counted_in=count_in, tokens_out=o,
                           counted_out=count_out, cached=c, cost=usd(rows, count_in, count_out))
            if most_out >= PROBE:                                  # a probe that works says nothing about the real calls
                s.fails = 0
        else:
            s.fails += 1
            print(f"failed call {s.fails} in a row: {why}", file=sys.stderr, flush=True)
            s.ledger.write(spent, **row, state="kept at the highest", why=why, tokens_in=most_in, tokens_out=most_out,
                           cached=0, cost=most)
        if reply:
            self.reply(*reply)
        else:
            self.close_connection = True

    def send(self, body: dict) -> tuple:
        """(tokens or None, the model that answered, why there are no tokens, the reply still to give, reply_size). A
        stream is passed on as it comes, so it leaves no reply to give."""
        s = self.server
        req = urllib.request.Request(s.upstream + "/chat/completions", json.dumps(body).encode(), {
            "Content-Type": "application/json", "Authorization": f"Bearer {s.key}", "User-Agent": "meshpool"})
        started = False
        try:
            with s.opener.open(req, timeout=TIMEOUT) as r:
                kind = r.headers.get("Content-Type") or "application/json"
                said = {k.lower(): v for k, v in r.headers.items() if re.search("(cost|spend)$", k.lower())}
                if said:                                           # the gateway's own figures, to compare; not kept
                    print(f"gateway: {json.dumps(said)}", file=sys.stderr, flush=True)
                if "event-stream" not in kind:
                    raw = r.read()
                    doc = json.loads(raw)
                    return used(doc.get("usage")), str(doc.get("model") or ""), "no usage", (
                        r.status, kind, raw), reply_size(doc.get("choices"))
                started = True
                self.send_response(200)
                self.send_header("Content-Type", kind)
                self.end_headers()
                tokens, served, done, size, full = None, "", False, 0, False
                for line in r:
                    self.wfile.write(line)
                    self.wfile.flush()
                    data = line[5:].strip() if line.startswith(b"data:") else b""
                    if data == b"[DONE]":
                        done = True
                    elif data:
                        doc = json.loads(data)
                        tokens, served = used(doc.get("usage")) or tokens, str(doc.get("model") or served)
                        more, end = reply_size(doc.get("choices"))
                        size, full = size + more, full or end
                return tokens if done else None, served, "no usage" if done else "broken stream", None, (size, full)
        except urllib.error.HTTPError as e:                        # the provider said no; a redirect is not followed
            with e:
                raw = e.read()
            print(f"the gateway said: {raw[:400]!r}", file=sys.stderr, flush=True)
            return None, "", f"HTTP {e.code}", (e.code if e.code >= 400 else 502, "application/json", raw), (0, False)
        except (OSError, http.client.HTTPException, ValueError, AttributeError) as e:
            error = {"error": {"message": "live_run: the model did not answer properly.", "type": "live_run"}}
            return None, "", f"broken: {type(e).__name__}", None if started else (
                502, "application/json", json.dumps(error).encode()), (0, False)


# ---------------------------------------------------------------- the command

def main() -> None:
    ap = argparse.ArgumentParser(description="The only door to a paid model for the look and quality team.")
    ap.add_argument("--port", type=int, default=8920)
    ap.add_argument("--upstream", default=UPSTREAM)
    ap.add_argument("--ledger", type=Path, help="only with an upstream on this computer (tests)")
    ap.add_argument("--tag", default="untagged/none", help="ask id / arm")
    ap.add_argument("--set-tag", metavar="ASK/ARM", help="change the tag of the running server")
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args()
    if a.set_tag:
        req = urllib.request.Request(f"http://127.0.0.1:{a.port}/tag", json.dumps({"tag": a.set_tag}).encode())
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=TIMEOUT) as r:
            print(r.read().decode())
        return
    if not TAG.fullmatch(a.tag):
        raise SystemExit("A tag is ask id / arm, for example memo-01/before.")
    budget = os.environ.get("MESHPOOL_LIVE_BUDGET_USD")
    if a.status:
        ledger = Ledger(a.ledger or main_ledger())
        cap = cap_of(budget or str(MAX_BUDGET))
        try:
            spent = ledger.spent()
        except Refused as e:
            raise SystemExit(str(e)) from None
        print(f"spent {spent:.4f} USD, room left {max(0.0, cap - spent):.4f} USD of {cap:.2f}"
              + ("" if budget else " (no budget is set in this shell; this is the most the team may have)")
              + f"\n{ledger.path}")
        return
    key = os.environ.get("MESHPOOL_API_KEY", "").strip()
    if not key or not budget:
        raise SystemExit("MESHPOOL_API_KEY and MESHPOOL_LIVE_BUDGET_USD must both be set. No calls are made.")
    cap, upstream = cap_of(budget), check_upstream(a.upstream)
    here = loopback(urlsplit(upstream).hostname or "")
    if here != bool(a.ledger):
        raise SystemExit("--ledger goes with an upstream on this computer, and that needs one. The real gateway always "
                         "uses the one ledger in the main checkout.")
    ledger = Ledger(a.ledger or main_ledger())
    lock = only_one(ledger.path.with_suffix(".lock") if here else ledger.path.parents[3] / ".git" / "live_run.lock")
    try:
        spent = ledger.spent()
        server = Door(a.port, upstream, key, cap, ledger, a.tag)
    except Refused as e:
        raise SystemExit(str(e)) from None
    print(f"live_run on http://127.0.0.1:{server.server_port}/v1, spent {spent:.4f} of {cap:.2f} USD", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        lock.close()


if __name__ == "__main__":
    main()
