"""A person at a computer with meshpool on it. One agent is the person: it sees pictures of the screen and has a mouse and a
keyboard, nothing else. Another agent is the model (testkit/agent_model.py). A third reads the files afterwards.
docs/plan/finance/test_plan.md, gate 11; how to play and how to mark: testkit/users/how_to_play.md and marks.md.

The lead, in a shell after `. testkit/swarm_env.sh`:
    python testkit/user_session.py start testkit/users/NAME --port 20500 --out DIR     DIR must be new; takes ports 20500 to 20503
           [--app OTHER_CHECKOUT]       the app of that checkout, for the baseline
           [--model-url URL]            a scripted model on this computer in place of an agent
    python testkit/user_session.py status DIR      what runs, memory, how far it is
    python testkit/user_session.py stop DIR        ends it without marks; nothing keeps running
    python testkit/user_session.py read DIR        the folder for the reader: DIR/read, the files and what was asked, no session

start writes the texts for the three agents to DIR/agents: user.txt and model.txt go to two new agents at once, each the whole
text and not a word more, reader.txt to a third one after read. None of them may know what the others are told. DIR is in what
they see, so don't call it a test. Give each a new agent: a person is played once, and a reader has seen nothing before.

The person (every command answers with a few words and a picture to open):
    look DIR                                   the screen as it is
    click|double|right DIR X Y                 the mouse; move DIR X Y only points
    drag DIR X1 Y1 X2 Y2
    scroll DIR AMOUNT [--at X Y] [--sideways]  down, or up with a minus, in points, where the pointer is
    type DIR "words"                           a new line in them is Shift+Enter;  paste DIR "words" or paste DIR --file F
    press DIR Enter                            Tab, Escape, Control+A, PageDown, F6, ...
    wait DIR [--most 60] [--settled]           until something new shows; --settled: until nothing new comes any more
    files DIR                                  what is on the computer: the person's files, downloads, what meshpool opened
    attach DIR FILE [FILE ...] [--at X Y]      choose the files when the computer asks for some, or drop them on the window
    choose DIR FOLDER | cancel DIR             when the computer asks for a folder; cancel closes such a question
    open DIR FILE [--page N] [--sheet NAME]    the file in Word, Excel, PowerPoint, a page or a screen at a time
    change DIR FILE --cell "Inputs!C5" --to 10%          type into a cell and save
    change DIR FILE --words "old words" --to "new"       the same in a memo or on a slide; --after "words" --to "new paragraph"; --cut "words"
    mail DIR                                   paste what was copied into an empty mail and look at it
    windows DIR [N]                            which windows are open; N brings that one to the front;  shut DIR closes the one in front
    tomorrow DIR                               close meshpool, go home, open it again
    note DIR "words"                           what the person thinks, with the picture and the time
    end DIR                                    when you are done: asks its last questions, then turns the computer off
A person who can't see the screen has  hear DIR [--all] [--from N]  and  go DIR N  in place of pictures and the mouse.

DIR/user is all the person may open. DIR/log has everything with its time: did.jsonl, notes.jsonl, waits.jsonl (over 10 seconds
at work with nothing moving), moved.jsonl (a line being read that moved without the person moving it, both pictures),
messages.jsonl, files/N (after message N) and files/at the end, marks.json. No paid call can leave: the app has no way out, its only
model is on this computer, and start refuses any other address.
"""
from __future__ import annotations

import argparse
import base64
import ctypes
import hashlib
import html
import io
import json
import math
import os
import queue
import random
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
R = HERE.parent
sys.path.insert(0, str(HERE))
MARK = "MP_USER_SESSION"                 # in the environment of every process of a session, so that all of them can be found
OPEN = urllib.request.build_opener(urllib.request.ProxyHandler({}))
QUIET_S = 10                             # a wait this long without a sign of life goes on record
IDLE_H = 4                               # a session nobody touches for this long ends by itself
AT_END = 80                              # as near to the end as this, a chat follows its newest message
WORDS_S, LONGEST_S = 35, 90               # as fast as an answer is written out, and the longest it may take
SHOWN = (".docx", ".pptx", ".xlsx", ".xlsm", ".pdf", ".doc", ".xls", ".csv", ".png", ".jpg", ".txt", ".md", ".zip", ".eml")
MOVES = ("PageUp", "PageDown", "Home", "End", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", " ", "Space", "Tab", "Shift+Tab", "Shift+Space",
         "Control+Home", "Control+End")  # keys that move the page because the person wants it to


def now() -> str:
    return time.strftime("%H:%M:%S")


def append(p: Path, row: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def rows(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def on_this_computer(url: str) -> bool:
    return urllib.parse.urlparse(url).hostname in ("127.0.0.1", "localhost", "::1")


# ---------------------------------------------------------------------------------------------- the processes of a session
def ours(out: Path) -> list[int]:
    """Every process started by the session in out: by the mark in its environment, and the children of those (Chromium
    hides the environment of its own)."""
    want, got, parent = f"{MARK}={out}".encode(), set(), {}
    for p in Path("/proc").glob("[0-9]*"):
        try:
            state, up = (p / "stat").read_text().rsplit(")", 1)[1].split()[:2]
            if state == "Z":
                continue
            parent[int(p.name)] = int(up)
            if want in (p / "environ").read_bytes().split(b"\0"):
                got.add(int(p.name))
        except OSError:
            pass
    more = got
    while more:
        more = {p for p, up in parent.items() if up in more} - got
        got |= more
    return sorted(got)


def memory(pids: list[int]) -> float:
    """MB, with memory that several of them share counted once."""
    kb = 0
    for p in pids:
        try:
            kb += int(re.search(r"^Pss:\s+(\d+)", Path(f"/proc/{p}/smaps_rollup").read_text(), re.M)[1])
        except (OSError, TypeError):
            pass
    return kb / 1024


def sweep(out: Path, spare: set[int]) -> int:
    """Ends what is left of the session, by number, and nothing else. Returns how many needed it."""
    left = [p for p in ours(out) if p not in spare]
    for sig, wait in ((signal.SIGTERM, 6), (signal.SIGKILL, 6)):
        alive = [p for p in ours(out) if p not in spare]
        for p in alive:
            try:
                os.kill(p, sig)
            except OSError:
                pass
        end = time.time() + wait
        while time.time() < end and [p for p in ours(out) if p not in spare]:
            time.sleep(0.1)
    return len(left)


def _die_with_parent() -> None:
    """The app ends when the session is killed hard, instead of living on."""
    try:
        ctypes.CDLL("libc.so.6").prctl(1, signal.SIGTERM)
    except OSError:
        pass


def chromium() -> str:
    """A Chromium that is here: Python's Playwright often wants a newer one than the machine has."""
    base = Path(os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or "/opt/pw-browsers")
    for d in (base, Path.home() / ".cache/ms-playwright"):
        for pat in ("chromium_headless_shell-*/*/chrome-headless-shell", "chromium-*/*/chrome"):
            for p in sorted(d.glob(pat), reverse=True):
                if os.access(p, os.X_OK):
                    return str(p)
    return next((p for p in map(shutil.which, ("chromium", "google-chrome", "chromium-browser")) if p), "")


# What a computer does when a program asks it to open a page, a file or the folder window: it is written down, and the
# session shows it to the person.
SHIMS = {"browser": '#!/bin/sh\nprintf "%s\\n" "$1" >> "{ask}/browser"\n',
         "xdg-open": '#!/bin/sh\nprintf "%s\\n" "$1" >> "{ask}/open"\n',
         "zenity": '#!/bin/sh\nrm -f "{ask}/folder.answer"; printf "%s\\n" "$*" > "{ask}/folder"\n'
                   'while [ ! -f "{ask}/folder.answer" ]; do sleep 0.2; done\nrm -f "{ask}/folder"\n'
                   'a="$(cat "{ask}/folder.answer")"; rm -f "{ask}/folder.answer"; [ -n "$a" ] || exit 1; printf "%s\\n" "$a"\n'}


def app_env(out: Path, port: int, patient: dict) -> dict:
    """The environment of the app: no key, no way out, the person's own home, and the stand-in for the sign-in service."""
    import finance_case as FC
    return {**FC.clean_env(), "PATH": f"{out}/shims:{os.environ['PATH']}", "BROWSER": f"{shlex.quote(str(out / 'shims/browser'))} %s",
            "HOME": str(out / "computer"), "MESHPOOL_HOME": str(out / "home"), "MH_UI_OPEN_PAGE": "1", "MESHPOOL_PRINT_LAUNCH_URL": "1",
            "MH_BROWSER_HEADLESS": "1", "MH_LEARN": "0", "MH_ALLOW_SYSTEM_SOFFICE": "1", "MH_FETCH_LOGOS": "0", "MH_OFFICE": "0",
            "MH_SIGNIN_CLIENT_ID": "meshpool-desktop", "MH_SIGNIN_AUTHORIZE_URL": f"http://127.0.0.1:{port + 2}/authorize",
            "MH_SIGNIN_TOKEN_URL": f"http://127.0.0.1:{port + 2}/token", MARK: str(out), **patient}


# ------------------------------------------------------------------------------------------ in the page: what is being read
# Finds the parts that scroll and the line of text a person reads in each, a third of the way down, and says later where
# that line is. It keeps its notes behind one symbol and changes nothing. It also hears what the page announces.
WATCH = r"""() => {
  const K = Symbol.for("mp-user"); if (window[K]) return; const W = window[K] = {marks: [], reg: null, left: [], said: []};
  const root = () => document.scrollingElement;
  const scrolls = e => e && (e === root() ? e.scrollHeight > innerHeight + 4 : /(auto|scroll)/.test(getComputedStyle(e).overflowY) && e.scrollHeight > e.clientHeight + 4);
  const side = e => e && e !== root() && /(auto|scroll)/.test(getComputedStyle(e).overflowX) && e.scrollWidth > e.clientWidth + 4;
  const box = e => e === root() ? {left: 0, top: 0, right: innerWidth, bottom: innerHeight, width: innerWidth, height: innerHeight} : e.getBoundingClientRect();
  const name = e => e === root() ? "page" : e.id ? "#" + e.id : e.tagName.toLowerCase() + (typeof e.className === "string" && e.className ? "." + e.className.trim().split(/\s+/).slice(0, 2).join(".") : "");
  const up = e => { while (e && e !== root() && !scrolls(e)) e = e.parentElement; return scrolls(e) ? e : null; };
  const seen = e => { if (!e || !e.isConnected) return false; const r = box(e); return r.width > 40 && r.height > 40 && r.right > 0 && r.bottom > 0 && r.left < innerWidth && r.top < innerHeight; };
  const at = (n, off) => { const g = document.createRange(); off = Math.min(off, Math.max(0, n.data.length - 1)); g.setStart(n, off); g.setEnd(n, Math.min(off + 1, n.data.length)); const r = g.getBoundingClientRect(); return r.height ? r : null; };
  const line = (e, frac) => {
    const b = box(e);
    for (let y = b.top + b.height * frac; y < b.bottom - 8; y += 9) for (const fx of [.3, .5, .15, .7]) {
      const x = b.left + b.width * fx, c = document.caretRangeFromPoint(x, y), n = c && c.startContainer;
      if (!n || n.nodeType !== 3 || n.data.trim().length < 3 || !e.contains(n) || up(n.parentElement) !== e) continue;
      const top = document.elementFromPoint(x, y); if (!top || !e.contains(top) || top.closest("textarea,input,[contenteditable=true]")) continue;
      const r = at(n, c.startOffset); if (!r || Math.abs(r.top + r.height / 2 - y) > 14) continue;
      return {n, off: c.startOffset, text: n.data.trim().slice(0, 140), y: r.top};
    }
    return null;
  };
  const again = (e, l) => {                                   // drawn again: the same words, nearest to where they were
    if (l.text.length < 12) return null;
    const w = document.createTreeWalker(e, NodeFilter.SHOW_TEXT); let best = null, n;
    while (n = w.nextNode()) if (n.data.trim().slice(0, 140) === l.text) { const r = at(n, l.off); if (r && (!best || Math.abs(r.top - l.y) < Math.abs(best - l.y))) best = r.top; }
    return best;
  };
  const where = (e, l) => { if (!l) return null; const r = l.n.isConnected && l.n.data.trim().slice(0, 140) === l.text ? at(l.n, l.off) : null; return r ? r.top : again(e, l); };
  const regions = () => { const all = [root(), ...document.querySelectorAll("body *")].filter(e => scrolls(e) && seen(e) && box(e).width * box(e).height > innerWidth * innerHeight * .06);
    if (W.reg && scrolls(W.reg) && seen(W.reg) && !all.includes(W.reg)) all.push(W.reg); return all; };
  W.mark = pic => {
    const all = regions(), big = all.reduce((a, e) => !a || box(e).width * box(e).height > box(a).width * box(a).height ? e : a, null), read = all.includes(W.reg) ? W.reg : big;
    W.marks = all.map(e => ({e, top: e.scrollTop, max: e.scrollHeight - e.clientHeight, a: line(e, .35), b: line(e, .65), reading: e === read, name: name(e), pic}));
  };
  // the marks a turn of the wheel is measured by are set as it begins: until then a chat may go on following its end
  W.turn = pic => { if (W.turning) removeEventListener("wheel", W.turning, true); W.turning = () => W.mark(pic); addEventListener("wheel", W.turning, {capture: true, once: true, passive: false}); };
  W.check = () => W.marks.map(m => {
    const row = {part: m.name, reading: m.reading, scroll_before: m.top, from_end: Math.round(m.max - m.top), pic: m.pic};
    if (!seen(m.e)) { if (m.a) W.left = [...W.left.slice(-7), {name: m.name, text: m.a.text, off: m.a.off, y: m.a.y, w: innerWidth, end: m.max - m.top, pic: m.pic}]; return {...row, gone: true}; }
    let l = m.a, y = where(m.e, l); if (y === null) { l = m.b; y = where(m.e, l); }
    const b = box(m.e);
    return {...row, scroll_after: m.e.scrollTop, longer_by: m.e.scrollHeight - m.e.clientHeight - m.max, line: l && l.text, from: l && l.y, to: y, moved: y === null || !l ? null : Math.round(y - l.y),
      out_of_view: y !== null && (y < b.top - 4 || y > b.bottom), scrolled: m.e === W.reg};
  });
  W.back = () => { const got = []; W.left = W.left.filter(l => { const e = regions().find(e => name(e) === l.name); if (!e || l.w !== innerWidth || l.text.length < 24) return true;
      const y = again(e, l); if (y === null) return true; if (Math.abs(y - l.y) > 2 && l.end > 80) got.push({part: l.name, line: l.text, from: l.y, to: y, moved: Math.round(y - l.y), pic: l.pic}); return false; }); return got; };
  W.point = (x, y, dx, dy) => {
    let e = document.elementFromPoint(x, y); if (!e) return null;
    if (e.tagName === "IFRAME" || e.tagName === "FRAME") { const r = e.getBoundingClientRect(); return {frame: true, left: r.left, top: r.top}; }
    const can = e => dx ? side(e) && (dx > 0 ? e.scrollLeft < e.scrollWidth - e.clientWidth - 1 : e.scrollLeft > 0) : scrolls(e) && (dy > 0 ? e.scrollTop < e.scrollHeight - e.clientHeight - 1 : e.scrollTop > 0);
    const first = (() => { let a = e; while (a && !(dx ? side(a) : scrolls(a))) a = a.parentElement; return a; })();
    while (e && !can(e)) e = e.parentElement;
    if (!e && root() && can(root())) e = root();
    if (!e) return {part: first ? name(first) : "", room: 0};
    if (!dx) W.reg = e;
    return {part: name(e), room: dx ? (dx > 0 ? e.scrollWidth - e.clientWidth - e.scrollLeft : e.scrollLeft) : dy > 0 ? e.scrollHeight - e.clientHeight - e.scrollTop : e.scrollTop};
  };
  W.tops = () => regions().map(e => Math.round(e.scrollTop * 10) + ":" + Math.round(e.scrollLeft)).join(",");
  const hear = () => { const say = t => { t = (t || "").replace(/\s+/g, " ").trim(); if (t && W.said[W.said.length - 1] !== t) W.said = [...W.said.slice(-40), t]; };
    new MutationObserver(ms => { const s = new Set(); for (const m of ms) { const e = (m.target.nodeType === 1 ? m.target : m.target.parentElement); const l = e && e.closest && e.closest('[aria-live]:not([aria-live=off]),[role=status],[role=alert],[role=log]'); if (l) s.add(l); }
      s.forEach(l => say(l.textContent.slice(-400))); }).observe(document.documentElement, {subtree: true, childList: true, characterData: true}); };
  document.documentElement ? hear() : addEventListener("DOMContentLoaded", hear);
}"""
W = "window[Symbol.for('mp-user')]"


# -------------------------------------------------------------------------------------------------------------- the session
class Refused(Exception):
    """Something the person can't do; the words go back to them."""


class Session:
    def __init__(self, a):
        self.out, self.port, self.user_dir = a.out.resolve(), a.port, a.user.resolve()
        self.setup = json.loads((self.user_dir / "setup.json").read_text(encoding="utf-8")) if (self.user_dir / "setup.json").exists() else {}
        self.size = tuple(self.setup.get("size") or (1440, 900))
        self.zoom, self.hands, self.wheel = float(self.setup.get("zoom") or 1), self.setup.get("hands") or "mouse", self.setup.get("wheel") or "trackpad"
        self.app_dir, self.model_url = (a.app or R).resolve(), a.model_url
        self.user, self.log, self.computer, self.home, self.ask = (self.out / x for x in ("user", "log", "computer", "home", "asked"))
        self.jobs, self.closing, self.ready, self.t0 = queue.Queue(), False, False, time.time()
        self.n, self.opened, self.chooser, self.day = 0, {}, None, 1
        self.busy, self.said, self.marks = False, [], None
        self.prev, self.prev_jpg, self.next, self.steady = None, None, 0.0, []
        self.quiet_from, self.quiet_pic, self.last_touch, self.news = None, None, time.time(), []
        self.pointer = (self.size[0] / 2, self.size[1] / 2)
        self.sessions: dict = {}
        self.sent, self.taken = 0, 0
        self.drawn: dict = {}
        self.app = None

    # ------------------------------------------------------------------------------------------------------ up and down
    def begin(self) -> None:
        for d in (self.user, self.log / "moved", self.home, self.ask, self.out / "shims", *(self.computer / x for x in ("Documents", "Downloads", "Desktop"))):
            d.mkdir(parents=True, exist_ok=True)
        for p in sorted((self.user_dir / "files").rglob("*")):
            if p.is_file():
                to = self.computer / "Documents" / p.relative_to(self.user_dir / "files")
                to.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, to)
        self.given = {str(p.relative_to(self.computer)): sha(p) for p in self.computer.rglob("*") if p.is_file()}
        for name, text in SHIMS.items():
            (self.out / "shims" / name).write_text(text.replace("{ask}", str(self.ask)))
            (self.out / "shims" / name).chmod(0o755)
        import agent_model as AM
        import mock_signin
        self.AM = AM
        if not self.model_url:
            srv = AM.Server(self.port + 1, self.out / "model")
            srv.RequestHandlerClass = type("AtReadingPace", (Paced, srv.RequestHandlerClass), {})
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            threading.Thread(target=self.are_you_there, daemon=True).start()
        signin = ThreadingHTTPServer(("127.0.0.1", self.port + 2), mock_signin.H)
        threading.Thread(target=signin.serve_forever, daemon=True).start()
        self.model = self.model_url or f"http://127.0.0.1:{self.port + 1}/v1"
        first = self.app_dir / "app" / "defaults" / "meshpool.config"      # what a new installation starts with, as the app ships it
        ours = f"MESHPOOL_BASE_URL={self.model}"                           # only the address is ours; no key: the person signs in
        text, n = re.subn(r"(?m)^MESHPOOL_BASE_URL=.*$", lambda _: ours, first.read_text(encoding="utf-8") if first.exists() else "")
        (self.home / "meshpool.config").write_text(text if n else f"{text.rstrip()}\n{ours}\n".lstrip(), encoding="utf-8")
        self.env = app_env(self.out, self.port, {} if self.model_url else AM.PATIENT)
        self.start_app()
        threading.Thread(target=self.watch_app, daemon=True).start()

    def are_you_there(self) -> None:
        """Answers the app's own check of the connection after the sign-in ("ping"), which a model answers within a second."""
        desk = self.out / "model"
        while not self.closing:
            for st in self.AM.waiting(desk):
                if (st.get("max_tokens") or 99) <= 16:
                    msgs = self.AM.read(desk / f"{st['n']:04d}" / "request.json").get("messages") or []
                    if len(msgs) == 1 and str(msgs[0].get("content")).strip().lower() == "ping":
                        self.AM.answer(desk, st["n"], "ok")
            time.sleep(0.4)

    def start_app(self) -> None:
        end = time.time() + 30
        while time.time() < end:                             # the same port as yesterday: what the window remembers hangs on it
            with socket.socket() as s:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                try:
                    s.bind(("127.0.0.1", self.port))
                    break
                except OSError:
                    time.sleep(0.3)
        log = self.log / f"app-day{self.day}.log"
        with open(log, "w") as f:
            self.app = subprocess.Popen([sys.executable, "-m", "meshpool_harness", "ui", "--port", str(self.port), "--no-browser"], cwd=str(self.app_dir / "app"),
                                        env=self.env, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True, preexec_fn=_die_with_parent)
        end = time.time() + 240
        while time.time() < end and self.app.poll() is None:
            got = re.search(r"http://127\.0\.0\.1:(\d+)/", log.read_text(errors="replace"))
            if got:
                self.base = f"http://127.0.0.1:{got[1]}"
                try:
                    OPEN.open(self.base + "/", timeout=3).close()
                    from ui_token import token
                    self.token = token(self.base)
                    return
                except OSError:
                    pass
            time.sleep(0.4)
        raise SystemExit("The app did not start:\n" + log.read_text(errors="replace")[-2000:])

    def stop_app(self) -> None:
        try:
            self.app.terminate()
            self.app.wait(25)
        except subprocess.TimeoutExpired:
            self.app.kill()
        try:
            os.killpg(self.app.pid, signal.SIGKILL)          # its helpers; it was started as the head of a group of its own
        except OSError:
            pass

    # ------------------------------------------------------------------------------------------- the chats, from outside
    def api(self, p: str):
        with OPEN.open(urllib.request.Request(self.base + p, headers={"X-Meshpool-Token": self.token}), timeout=20) as r:
            return json.loads(r.read() or b"{}")

    def watch_app(self) -> None:
        """Whether the app is at work, what was said, and the files after each message. The person never sees this."""
        while not self.closing:
            try:
                rows_ = self.api("/api/agent?limit=40&offset=0").get("sessions") or []
                self.busy = any(r.get("state") not in ("idle", "error", "", None) for r in rows_)
                for r in rows_:
                    old = self.sessions.setdefault(r["id"], {"at": 0, "state": "", "updated": None, "owed": 0, "day": self.day})
                    if old["day"] != self.day:       # over night the app forgets inner steps, so its count starts again lower
                        old.update(at=int(self.api(f"/api/agent/{r['id']}?since=0").get("total") or 0), day=self.day, owed=0, state=r.get("state"), updated=r.get("updated"))
                        continue
                    if r.get("state") == old["state"] and r.get("updated") == old["updated"]:
                        continue
                    v = self.api(f"/api/agent/{r['id']}?since={old['at']}")
                    for e in v.get("events") or []:
                        self.heard(r, e, old)
                    if old["owed"] and v.get("state") in ("idle", "error"):
                        old["owed"] = 0
                        self.keep_files()
                    old.update(at=max(old["at"], int(v.get("total") or old["at"])), state=r.get("state"), updated=r.get("updated"))
            except Exception as e:  # noqa: BLE001 - the app is closed over night, or starting
                self.busy = False
                if not isinstance(e, OSError):
                    append(self.log / "tool.jsonl", {"at": now(), "error": f"watch_app: {type(e).__name__}: {e}"})
            time.sleep(1.5)

    def heard(self, r: dict, e: dict, old: dict) -> None:
        kind, text = e.get("type"), str(e.get("text") or "")
        if kind == "user" and text:
            self.sent += 1
            old["owed"] = 1
            text, _, paths = text.partition("\n\nAttached files (in meshpool's attachments for this chat): ")        # the app's own line, not theirs
            names = [x.rsplit("/", 1)[-1] for x in paths.split("\n")[0].split(", /") if x] or [f.get("name") if isinstance(f, dict) else f for f in e.get("files") or []]
            append(self.log / "messages.jsonl", {"at": now(), "day": self.day, "chat": r["id"], "n": self.sent, "who": "person", "text": text, "files": names})
        elif kind == "assistant" and text.strip() and not e.get("has_tools"):
            append(self.log / "messages.jsonl", {"at": now(), "day": self.day, "chat": r["id"], "n": self.sent, "who": "meshpool", "text": text})
        elif kind in ("error", "notice", "interrupted", "question", "approval"):
            append(self.log / "messages.jsonl", {"at": now(), "day": self.day, "chat": r["id"], "n": self.sent, "who": f"meshpool, {kind}",
                                                 "text": text or json.dumps({k: v for k, v in e.items() if k not in ("i", "t")}, ensure_ascii=False)[:2000]})

    def made(self) -> list[tuple[str, Path]]:
        """Files that are new or changed since the person sat down: in the folders of the chats and on the computer."""
        got, known = [], set(self.given.values())
        dirs = [("", self.computer)] + [("", Path(s["workdir"])) for s in self.folders()]
        for _, d in dirs:
            for p in sorted(d.rglob("*")) if d.is_dir() else []:
                rel = p.relative_to(d)
                if p.is_file() and not p.is_symlink() and p.suffix.lower() in SHOWN and not any(x.startswith((".", "~$")) for x in rel.parts) and p not in [q for _, q in got] and sha(p) not in known:
                    got.append((str(p.relative_to(self.computer)) if self.computer in p.parents else str(rel), p))
        return got

    def folders(self) -> list[dict]:
        try:
            return [r for r in self.api("/api/agent?limit=200&offset=0").get("sessions") or [] if r.get("workdir")]
        except Exception:  # noqa: BLE001
            return []

    def keep_files(self, at: str = "") -> None:
        for name, p in self.made():
            to = self.log / "files" / (at or str(self.sent)) / name
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, to)

    # ------------------------------------------------------------------------------------------------------ the windows
    def open_window(self) -> None:
        from playwright.sync_api import sync_playwright
        self.pw = sync_playwright().start()
        exe = chromium()
        self.browser = self.pw.chromium.launch(**({"executable_path": exe} if exe else {}), args=["--no-proxy-server", "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1 , EXCLUDE localhost",
                                                 f"--force-device-scale-factor={self.zoom:g}"])       # without it a picture is as small as the page counts
        z = self.zoom
        self.ctx = self.browser.new_context(viewport={"width": math.ceil(self.size[0] / z), "height": math.ceil(self.size[1] / z)}, device_scale_factor=z, accept_downloads=True,
                                            color_scheme="dark" if self.setup.get("dark") else "light", locale="en-GB")
        self.ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=self.base)
        self.ctx.add_init_script(f"({WATCH})()")
        self.win, self.cdp = [], {}
        self.show_app()
        self.ctx.on("page", self.new_page)

    def show_app(self) -> None:
        self.main = None                    # the page that opens now is meshpool, not a window it asked for
        self.main = pg = self.ctx.new_page()
        self.add(pg, "meshpool")
        pg.on("filechooser", lambda c: setattr(self, "chooser", c))
        pg.route("**/api/settings", self.not_ready)
        pg.goto(self.base + "/", timeout=90000)

    @staticmethod
    def not_ready(route) -> None:
        """A model on this computer needs no key, so the app would call itself ready before anyone signed in. The page is
        told what it is told with meshpool's own server: not ready until there is a key (testkit/ui_crawl.js does the same)."""
        r = route.fetch()
        if route.request.method != "GET":
            return route.fulfill(response=r)
        s = r.json()
        key = next((f for f in s.get("fields") or [] if f.get("key") == "MESHPOOL_API_KEY"), {})
        route.fulfill(response=r, json={**s, "ready": bool(s.get("ready") and key.get("set"))})

    def new_page(self, pg) -> None:
        if self.main and pg not in [w["page"] for w in self.win]:
            self.add(pg, "web browser")
            self.say("Another window came to the front: the web browser.")

    def add(self, pg, name: str) -> None:
        self.win.append({"page": pg, "name": name})
        self.front = pg
        pg.on("download", self.download)
        pg.on("dialog", self.dialog)
        pg.on("pageerror", lambda e: append(self.log / "tool.jsonl", {"at": now(), "page error": str(e)[:600]}))
        pg.on("close", self.gone)

    def gone(self, pg) -> None:
        self.win = [w for w in self.win if w["page"] is not pg]
        self.cdp.pop(pg, None)
        if self.front is pg and self.win:
            self.front = self.win[-1]["page"]

    def download(self, d) -> None:
        to = self.computer / "Downloads" / (d.suggested_filename or "download")
        k = 1
        while to.exists():
            to = to.with_name(f"{Path(d.suggested_filename).stem} ({k}){Path(d.suggested_filename).suffix}")
            k += 1
        self.news.append(("download", d, to))

    def dialog(self, d) -> None:
        self.say(f"A small box of the browser asked: {d.message!r}. It was answered with OK.")
        d.accept()

    def say(self, words: str) -> None:
        if words not in self.said:
            self.said.append(words)

    def outside(self) -> None:
        """What the app asked of the computer since the last look: a page, a file, a folder; files that came down."""
        while self.news:
            _, d, to = self.news.pop(0)
            try:
                d.save_as(to)
                self.say(f"A file came down: Downloads/{to.name}")
            except Exception as e:  # noqa: BLE001
                self.say(f"The download of {to.name} failed.")
                append(self.log / "tool.jsonl", {"at": now(), "download": str(e)[:300]})
        for name in ("browser", "open"):
            f = self.ask / name
            if not f.exists():
                continue
            lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
            f.unlink()
            for x in lines:
                if name == "browser" or x.startswith(("http://", "https://")):
                    pg = self.ctx.new_page()                 # new_page() puts it in front
                    try:
                        pg.goto(x, timeout=20000)
                    except Exception:  # noqa: S110 - this computer has no internet: the page says so
                        pass
                else:
                    p = Path(urllib.parse.unquote(x.removeprefix("file://")))
                    if p.is_dir():
                        inside = [q for q in sorted(p.iterdir()) if not q.name.startswith(".")]
                        for q in inside:
                            if q.is_file():
                                self.opened[f"{p.name}/{q.name}"] = q
                        self.say(f"A window of the computer shows the folder {p.name}. In it: {', '.join(q.name for q in inside) or 'nothing'}.")
                    else:
                        self.opened[p.name] = p
                        from by_hand import app_of
                        self.say(f"{app_of(p)} opened {p.name}. To look at it: open {p.name!r}")
        if self.chooser:
            self.say("The computer asks which files (its own window for choosing files is open): attach them, or cancel.")
        if (self.ask / "folder").exists():
            self.say("The computer asks which folder (its own window for choosing a folder is open): choose one, or cancel.")

    # ------------------------------------------------------------------------------------------------ pictures and time
    def shot(self, pg=None, kind="png") -> bytes:
        """The screen as the person has it, point for point: a place in the picture is a place to click."""
        asked, end = pg, time.time() + 5
        while True:
            pg = asked or self.front
            try:
                if pg not in self.cdp:
                    self.cdp[pg] = self.ctx.new_cdp_session(pg)
                got = self.cdp[pg].send("Page.captureScreenshot", {"format": "png"} if kind == "png" else {"format": "jpeg", "quality": 70})
                return self.exact(base64.b64decode(got["data"]), kind)
            except Exception:  # noqa: BLE001 - a link to another site gives the window a new page inside; it is there in a moment
                if time.time() > end:
                    raise
                self.cdp.pop(pg, None)
                self.main.wait_for_timeout(150)

    def exact(self, b: bytes, kind: str) -> bytes:
        """A zoomed page doesn't come out even: a point too many at the right or at the bottom is cut off."""
        from PIL import Image
        im = Image.open(io.BytesIO(b))
        if im.size == tuple(self.size):
            return b
        to = io.BytesIO()
        im.crop((0, 0, *self.size)).convert("RGB").save(to, "PNG" if kind == "png" else "JPEG", quality=80)
        return to.getvalue()

    def picture(self) -> Path:
        self.n += 1
        p = self.user / f"{self.n:04d}.png"
        p.write_bytes(self.shot())
        return p

    def frames(self) -> list:
        return [f for f in self.main.frames if not f.is_detached() and f.url not in ("about:blank", "")] or [self.main.main_frame]

    def in_page(self, js: str, *a) -> list:
        """The same words asked in the page and in every frame in it; a frame that is just being drawn says nothing."""
        out = []
        for f in self.main.frames:
            try:
                f.evaluate(WATCH)
                out.append(f.evaluate(js, *a))
            except Exception:  # noqa: BLE001
                out.append(None)
        return out

    def put_marks(self) -> None:
        self.in_page(f"p => {W}.mark(p)", str(self.last_pic) if getattr(self, "last_pic", None) else "")

    def moved(self, cause: str, jpg: bytes | None = None, before: bytes | None = None, skip: str = "") -> None:
        """Compares each line that was being read with where it is now. On record: any that moved without being moved.
        The new marks are set in the same step in the page: a line that moved between a look and marks set after it was
        on no record at all (a red run of the tests, 28 Dec 2026)."""
        for got in self.in_page(f"p => {{ const got = {W}.check(); {W}.mark(p); return got; }}", str(self.last_pic) if getattr(self, "last_pic", None) else ""):
            for r in got or []:
                if r.get("gone") or not r.get("moved") or abs(r["moved"]) <= 1 or r["part"] == skip:
                    continue
                if cause == "by itself" and r["from_end"] <= AT_END and r["moved"] < 0:
                    continue                                 # at the end of a chat: the newest message stays in view
                self.record_move(cause, r, jpg, before)

    def record_move(self, cause: str, r: dict, jpg: bytes | None = None, before: bytes | None = None) -> None:
        k = len(rows(self.log / "moved.jsonl")) + 1
        a, b = self.log / "moved" / f"{k:03d}-before.jpg", self.log / "moved" / f"{k:03d}-after.jpg"
        before, old = before or self.prev_jpg, r.pop("pic", "")
        if before:
            a.write_bytes(before)
        elif old and Path(old).exists():
            a = a.with_suffix(".png")
            shutil.copyfile(old, a)
        b.write_bytes(jpg or self.shot(self.main, "jpeg"))
        append(self.log / "moved.jsonl", {"at": now(), "day": self.day, "cause": cause, "app_at_work": self.busy, **r, "before": f"moved/{a.name}" if a.exists() else None, "after": f"moved/{b.name}"})

    @staticmethod
    def tiles(jpg: bytes):
        import numpy as np
        from PIL import Image
        im = Image.open(io.BytesIO(jpg)).convert("L")
        return np.asarray(im.reduce(2)).astype("int16")

    def changed(self, a, b) -> set:
        """The tiles of the screen that differ, without the blinking bar in a text box."""
        import numpy as np
        if a is None or a.shape != b.shape:
            return set()
        ys, xs = np.nonzero(np.abs(a - b) > 12)
        if not len(xs) or (xs.max() - xs.min() <= 3 and ys.max() - ys.min() <= 24):
            return set()
        return set(zip((ys // 12).tolist(), (xs // 12).tolist(), strict=True))

    def sample(self, force: bool = False) -> set | None:
        """One look at the window between two commands. Returns the tiles that moved since the last one."""
        t = time.time()
        if t < self.next and not force:
            return None
        self.next = t + (random.uniform(0.7, 1.4) if self.busy or t - self.last_touch < 15 else 4)   # uneven: a sign that turns once a second must not look still
        try:
            jpg = self.shot(self.main, "jpeg")
        except Exception:  # noqa: BLE001 - the window is just changing
            return None
        arr = self.tiles(jpg)
        if t - getattr(self, "last_sample", t) > 5 and self.busy:
            self.quiet_from = t                              # nobody was looking for a while: that is no proof of silence
        diff = self.changed(self.prev, arr)
        self.moved("by itself", jpg)
        self.steady = [*self.steady[-6:], diff]
        if diff or not self.busy:
            self.end_quiet(t)
        elif self.quiet_from is None:
            self.quiet_from = getattr(self, "last_sample", t)
        self.prev, self.prev_jpg, self.last_sample = arr, jpg, t
        return diff

    def end_quiet(self, t: float) -> None:
        if self.quiet_from and t - self.quiet_from > QUIET_S:
            pic = self.log / "waits" / f"{len(rows(self.log / 'waits.jsonl')) + 1:03d}.jpg"
            pic.parent.mkdir(exist_ok=True)
            if self.prev_jpg:
                pic.write_bytes(self.prev_jpg)
            felt = self.felt(self.quiet_from, t)
            append(self.log / "waits.jsonl", {"at": time.strftime("%H:%M:%S", time.localtime(self.quiet_from)), "day": self.day, "seconds": round(t - self.quiet_from, 1),
                                              "with_a_model_as_fast_as_a_real_one": felt, "the_model_was_being_waited_for": felt < t - self.quiet_from - 1, "picture": f"waits/{pic.name}"})
        self.quiet_from = None

    def minutes(self, t: float | None = None) -> float:
        """The person's watch. Time in which this tool made a picture of a file isn't theirs."""
        t = t or time.time()
        return round((t - self.t0 - sum(max(0, min(b, t) - a - OPENS_S) for a, b in TOOK if a < t)) / 60, 1)

    def felt(self, a: float, b: float) -> float:
        """The seconds a person would have waited: an agent that is the model takes minutes where a model takes seconds."""
        if self.model_url:
            return round(b - a, 1)
        desk, slow = self.out / "model", []
        for c in rows(desk / "calls.jsonl"):
            slow.append((c["at"] + min(c["seconds"], 2 + c.get("tokens_out", 0) / 70), c["at"] + c["seconds"]))
        slow += [(s["at"] + 6, b) for s in self.AM.waiting(desk)]
        cut, end = 0.0, a
        for x, y in sorted(slow):
            x, y = max(x, end), min(y, b)
            if y > x:
                cut, end = cut + y - x, y
        return round(b - a - cut, 1)

    # ------------------------------------------------------------------------------------------------ what a person does
    def css(self, x: float, y: float) -> tuple[float, float]:
        if not (0 <= x < self.size[0] and 0 <= y < self.size[1]):
            raise Refused(f"The screen is {self.size[0]} wide and {self.size[1]} high; {x:g}, {y:g} is outside it.")
        self.pointer = (x, y)
        return x / self.zoom, y / self.zoom

    def need_mouse(self) -> None:
        if self.hands != "mouse":
            raise Refused("This person does not use a mouse. There are the keys: press, type.")

    def settle(self, most: float = 1.6) -> None:
        """Until the screen stands still for a moment, as a person looks up after a click."""
        self.front.wait_for_timeout(250)
        last, end = None, time.time() + most
        while time.time() < end:
            a = self.tiles(self.shot(kind="jpeg"))
            if last is not None and not self.changed(last, a):
                return
            last = a
            self.front.wait_for_timeout(200)

    def do(self, d: dict) -> dict:
        self.last_touch, name = time.time(), d["do"]
        fn = getattr(self, "do_" + name, None)
        if fn is None:
            raise Refused(f"There is no {name}.")
        pic = str(self.log / "x")
        if name not in ("scroll", "wait", "end", "tomorrow"):
            self.sample(force=True)                          # up to here nothing was the person's doing
        before = self.prev_jpg
        self.said = []
        out = fn(d) or {}
        if self.closing:
            return out
        if name in ("click", "double", "right", "drag", "type", "paste", "press", "attach", "go", "choose", "windows", "cancel"):
            self.settle()
        self.outside()
        if out.get("picture") is None and not out.get("no_picture"):
            pic = self.picture()
            out["picture"], self.last_pic = str(pic), pic
        if name not in ("wait", "scroll", "tomorrow"):
            keys = [k for k in d.get("keys") or []]
            own = name in ("press", "go") and (name == "go" or all(k in MOVES for k in keys))
            if own:
                self.put_marks()
            else:
                self.moved("by itself" if name in ("look", "note", "files", "open", "change", "mail", "move", "type", "hear") else f"after {name}", before=before)
            for got in self.in_page(f"() => {W}.back()"):
                for r in got or []:
                    self.record_move("came back to another place", r)
        elif name == "wait":
            self.moved("by itself")                          # since its last look
        else:
            self.put_marks()
        self.prev = self.prev_jpg = None                     # what the person changed is no sign of life of the app
        if self.hands == "reader":
            out.pop("picture", None)
            out["say"] = [*(out.get("say") or []), *self.speak()] if name not in ("hear",) else out.get("say")
        elif out.get("no_picture"):
            out.pop("picture", None)
        out["say"] = [*(out.get("say") or []), *self.said]
        return out

    def do_look(self, d):
        return {}

    def do_click(self, d, **kw):
        self.need_mouse()
        x, y = self.css(d["x"], d["y"])
        self.front.mouse.move(x, y, steps=4)
        self.front.mouse.click(x, y, delay=40, **kw)

    def do_double(self, d):
        self.do_click(d, click_count=2)

    def do_right(self, d):
        self.do_click(d, button="right")

    def do_move(self, d):
        self.need_mouse()
        self.front.mouse.move(*self.css(d["x"], d["y"]), steps=6)
        self.front.wait_for_timeout(700)                     # as long as a label needs to show

    def do_drag(self, d):
        self.need_mouse()
        a, b = self.css(d["x"], d["y"]), self.css(d["x2"], d["y2"])
        m = self.front.mouse
        m.move(*a, steps=4)
        m.down()
        m.move(*b, steps=14)
        self.front.wait_for_timeout(120)
        m.up()

    def do_scroll(self, d):
        """A real wheel where the pointer is, in the steps of the person's own mouse or trackpad."""
        self.need_mouse()
        if d.get("at"):
            self.css(*d["at"])
        x, y = self.css(*self.pointer)
        pg, by = self.front, d["by"] / self.zoom
        pg.mouse.move(x, y)
        self.sample(force=True)
        dx, dy = (by, 0) if d.get("sideways") else (0, by)
        # where the wheel turns: the part under the pointer that can still go that way, perhaps in a frame of the page
        frame, fx, fy, spot = pg.main_frame, x, y, None
        for _ in range(4):
            try:
                frame.evaluate(WATCH)
                spot = frame.evaluate(f"a => {W}.point(...a)", [fx, fy, dx, dy])
            except Exception:  # noqa: BLE001
                spot = None
            if not (spot and spot.get("frame")):
                break
            inner = next((f for f in frame.child_frames if (lambda b: b and b["x"] <= x <= b["x"] + b["width"] and b["y"] <= y <= b["y"] + b["height"])(f.frame_element().bounding_box())), None)
            if inner is None:
                break
            fx, fy, frame = fx - spot["left"], fy - spot["top"], inner
        self.put_marks()
        before = self.shot(self.main, "jpeg") if pg is self.main else None
        if pg is self.main:
            self.in_page(f"p => {W}.turn(p)", str(self.last_pic) if getattr(self, "last_pic", None) else "")
        for k in steps(by, self.wheel):
            pg.mouse.wheel(*((k, 0) if dx else (0, k)))
            pg.wait_for_timeout(14 if self.wheel == "trackpad" else 70)
        last, end, same = None, time.time() + 1.5, 0
        while time.time() < end and same < 3:
            pg.wait_for_timeout(50)
            v = self.in_page(f"() => {W}.tops()") if pg is self.main else [0]
            same, last = same + 1 if v == last else 0, v
        if pg is self.main and spot and not dx:
            want = min(abs(by), spot.get("room") or 0) * (1 if by > 0 else -1)
            for got in self.in_page(f"() => {W}.check()"):
                for r in got or []:
                    if r.get("gone") or r.get("moved") is None:
                        continue
                    if r["scrolled"] and r["part"] == spot["part"]:
                        off = -r["moved"] - want             # the line goes up by as much as the wheel went down
                        if abs(off) > (8 if r["from_end"] <= AT_END else 2) and not (r["from_end"] <= AT_END and by > 0):      # at the end a chat may grow by a line meanwhile
                            self.record_move("while scrolling", {**r, "turned_by": round(by), "should_move": round(-want), "off_by": round(-off)}, before=before)
                    elif abs(r["moved"]) > 1 and r["from_end"] > AT_END:
                        self.record_move("while scrolling another part", {**r, "turned_by": round(by)}, before=before)
        self.put_marks()
        self.prev_jpg = self.shot(self.main, "jpeg")
        pg.wait_for_timeout(600)                             # does it stay where it was put?
        self.sample(force=True)

    def do_type(self, d):
        for i, line in enumerate(d["text"].split("\n")):
            if i:
                self.front.keyboard.press("Shift+Enter")
            self.front.keyboard.type(line, delay=0 if len(line) > 200 else 4)

    def do_paste(self, d):
        text = Path(d["file"]).read_text(encoding="utf-8") if d.get("file") else d["text"]
        pg, front = self.quiet_page(), self.front
        pg.evaluate("t => { const a = document.createElement('textarea'); document.body.append(a); a.value = t; a.select(); }", text)
        pg.keyboard.press("Control+C")
        pg.close()
        front.bring_to_front()
        front.keyboard.press("Control+V")

    def quiet_page(self):
        """A page of the tool itself: not one of the person's windows."""
        self.ctx.remove_listener("page", self.new_page)
        pg = self.ctx.new_page()
        self.ctx.on("page", self.new_page)
        return pg

    def do_mail(self, d):
        pg, front = self.quiet_page(), self.front
        pg.set_content("<body style='margin:0;font:15px Arial;background:#fff'><div style='background:#eef1f5;padding:12px 20px;border-bottom:1px solid #ccd'>New mail<br><br>To: &nbsp; Subject:</div>"
                       "<div id=m contenteditable style='padding:18px 20px;outline:0;min-height:600px'></div>")
        pg.focus("#m")
        pg.keyboard.press("Control+V")
        pg.wait_for_timeout(300)
        self.n += 1
        p = self.user / f"{self.n:04d}-mail.png"
        empty = not pg.inner_text("#m").strip() and not pg.query_selector("#m img")
        pg.screenshot(path=str(p), full_page=True)
        (self.log / f"{p.stem}.html").write_text(pg.inner_html("#m"), encoding="utf-8")
        pg.close()
        front.bring_to_front()
        return {"picture": str(p), "say": ["Nothing was copied, the mail is empty." if empty else "This is what the mail looks like."]}

    def do_press(self, d):
        for k in d["keys"]:
            try:
                self.front.keyboard.press(k)
            except Exception as e:
                if "Unknown key" in str(e):
                    raise Refused(f"There is no key {k!r}. Keys are named Enter, Tab, Escape, Backspace, ArrowDown, PageDown, Home, F6, Control+A, Shift+Tab.") from None
                raise
            self.front.wait_for_timeout(60)

    # ------------------------------------------------------------------------------------------------ files and folders
    def reach(self) -> dict:
        """The files this person can get at: everything on the computer that is not hidden, and what meshpool opened."""
        got = {str(p.relative_to(self.computer)): p for p in sorted(self.computer.rglob("*")) if p.is_file() and not any(x.startswith(".") for x in p.relative_to(self.computer).parts)}
        return {**got, **{f"opened from meshpool: {k}": p for k, p in self.opened.items() if p.exists() and self.computer not in p.parents}}

    def file(self, name: str) -> Path:
        all_ = self.reach()
        hit = [k for k in all_ if k == name] or [k for k in all_ if k.endswith(("/" + name, ": " + name))] or [k for k in all_ if name.lower() in k.lower()]
        if len(hit) > 1 and len({all_[k] for k in hit}) > 1:
            raise Refused("Which one? " + "; ".join(hit))
        if not hit:
            raise Refused(f"There is no file {name!r} on the computer. There are: {'; '.join(all_) or 'none'}")
        return all_[hit[0]]

    def do_files(self, d):
        return {"say": [f"{k}   {time.strftime('%d %b %H:%M', time.localtime(p.stat().st_mtime))}, {max(1, p.stat().st_size // 1024)} KB" for k, p in self.reach().items()] or ["Nothing yet."], "no_picture": True}

    def do_attach(self, d):
        ps = [self.file(f) if not (self.computer / f).is_dir() else self.computer / f for f in d["files"]]
        if self.chooser:
            c, self.chooser = self.chooser, None
            if len(ps) > 1 and not c.is_multiple():
                raise Refused("Only one file can be chosen here.")
            c.set_files([str(p) for p in ps])
            return
        self.need_mouse()
        x, y = self.css(*(d.get("at") or (self.size[0] * .6, self.size[1] * .6)))
        if self.front not in self.cdp:
            self.cdp[self.front] = self.ctx.new_cdp_session(self.front)
        data = {"items": [], "files": [str(p) for p in ps], "dragOperationsMask": 1}
        for t in ("dragEnter", "dragOver", "dragOver", "drop"):
            self.cdp[self.front].send("Input.dispatchDragEvent", {"type": t, "x": x, "y": y, "data": data})
            self.front.wait_for_timeout(150)

    def do_choose(self, d):
        if not (self.ask / "folder").exists():
            raise Refused("The computer is not asking for a folder.")
        p = self.computer if d["folder"] in (".", "~") else self.computer / d["folder"]
        if not p.is_dir():
            raise Refused(f"There is no folder {d['folder']!r}. There are: " + ", ".join(sorted(str(q.relative_to(self.computer)) for q in self.computer.rglob("*") if q.is_dir() and not any(x.startswith(".") for x in q.relative_to(self.computer).parts))))
        (self.ask / "folder.answer").write_text(str(p))
        self.front.wait_for_timeout(600)

    def do_cancel(self, d):
        if self.chooser:
            self.chooser = None
        elif (self.ask / "folder").exists():
            (self.ask / "folder.answer").write_text("")
            self.front.wait_for_timeout(600)
        else:
            raise Refused("The computer is not asking for anything.")

    def go_on(self) -> None:
        """The window of meshpool lives on while the person looks at something else."""
        self.main.wait_for_timeout(150)
        self.sample()

    def draw(self, p: Path) -> dict:
        key = sha(p)
        if key not in self.drawn:
            got = pictures(p, self.user / f"file-{key[:8]}", meanwhile=self.go_on)
            self.drawn[key] = got
        return self.drawn[key]

    def do_open(self, d):
        p = self.file(d["file"])
        got = self.draw(p)
        if got.get("error"):
            return {"say": [f"It did not open. {got['error']}"], "no_picture": True}
        if "text" in got:
            t = got["text"]
            return {"say": [t[:20000] + ("\n[it goes on]" if len(t) > 20000 else "")], "no_picture": True}
        pages, k = got["pages"], max(1, int(d.get("page") or 1))
        if d.get("sheet"):
            of = [i for i, g in enumerate(pages, 1) if g["on"] == d["sheet"]]
            if not of:
                raise Refused(f"There is no sheet {d['sheet']!r}, or it is empty. There are: {', '.join(got['sheets'])}")
            if k > len(of):
                raise Refused(f"Sheet {d['sheet']} ends after {len(of)} screens.")
            k = of[k - 1]
        if k > len(pages):
            raise Refused(f"{p.name} ends after {len(pages)}.")
        say = [f"{got['app']}: {p.name}, {'screen' if got['app'] == 'Excel' else 'page' if got['app'] != 'PowerPoint' else 'slide'} {k} of {len(pages)}" + (f", sheet {pages[k - 1]['on']}. Sheets: {', '.join(got['sheets'])}" if got.get("sheets") else "")]
        if got.get("notes") and got["notes"][k - 1]:
            say.append(f"Notes under the slide: {got['notes'][k - 1]}")
        return {"say": say, "picture": pages[k - 1]["file"]}

    def do_change(self, d):
        p, to = self.file(d["file"]), d.get("to")
        if d.get("cell"):
            r = by_hand("cell", p, d["cell"], to, meanwhile=self.go_on)
        elif d.get("words"):
            r = by_hand("words", p, d["words"], to, meanwhile=self.go_on)
        elif d.get("after"):
            r = by_hand("add", p, d["after"], to, meanwhile=self.go_on)
        else:
            r = by_hand("cut", p, d["cut"], meanwhile=self.go_on)
        if r.get("error"):
            raise Refused(r["error"])
        to_ = self.log / "changed by hand" / f"{len(list((self.log / 'changed by hand').glob('*'))) + 1}-{p.name}"
        to_.parent.mkdir(exist_ok=True)
        shutil.copy2(p, to_)
        return {"say": [f"Saved {p.name}." + (f" The cell held {r['before']} before." if d.get("cell") else "")], "no_picture": True}

    # ------------------------------------------------------------------------------------------------ windows and days
    def do_windows(self, d):
        if d.get("n"):
            if not 1 <= d["n"] <= len(self.win):
                raise Refused(f"There are {len(self.win)} windows.")
            self.front = self.win[d["n"] - 1]["page"]
            self.front.bring_to_front()
        return {"say": [f"{i}. {w['name']}{' (in front)' if w['page'] is self.front else ''}" for i, w in enumerate(self.win, 1)]}

    def do_shut(self, d):
        if self.front is self.main:
            raise Refused("That is meshpool itself. Closing it for today is: tomorrow")
        self.front.close()
        self.front = self.main
        self.front.bring_to_front()

    def do_tomorrow(self, d):
        self.end_quiet(time.time())
        for w in list(self.win):
            try:
                w["page"].close()
            except Exception:  # noqa: S110 - it was closed already
                pass
        self.win, self.cdp = [], {}
        self.stop_app()
        self.day += 1
        self.opened, self.chooser = {}, None
        self.start_app()
        self.show_app()
        self.main.wait_for_timeout(2500)
        self.settle(4)
        return {"say": [f"Day {self.day}. meshpool is open again."]}

    def do_wait(self, d):
        t0, most, still, alive = time.time(), float(d.get("most") or 60), 0.0, False
        last_new = t0
        why = ""
        quiet, quiet_most = t0, 0.0
        self.said = []
        while time.time() - t0 < most:
            self.main.wait_for_timeout(120)
            before = len(self.said)
            self.outside()
            diff = self.sample()
            if len(self.said) > before:
                why = "something"
            if diff is not None:
                t = time.time()
                often = {x for x in set().union(*self.steady[:-1]) if sum(x in s for s in self.steady[:-1]) >= 2} if len(self.steady) > 1 else set()
                near = {(a + i, b + j) for a, b in often for i in (-1, 0, 1) for j in (-1, 0, 1)}
                new = diff - near
                if diff:
                    quiet_most, quiet, alive = max(quiet_most, t - quiet), t, True
                if len(new) >= 3:
                    last_new = t
                    if not d.get("settled") and t - t0 > 1:
                        why = "something"
                if d.get("settled") and t - last_new > 5:
                    why = "still"
            if why:
                break
        t = time.time()
        quiet_most = max(quiet_most, t - quiet)
        felt = self.felt(t0, t)
        still = self.felt(t - quiet_most, t) if quiet_most > 3 else 0
        words = {"something": "Something new shows.", "still": "Nothing new has come for a while.", "": "Nothing new shows."}[why]
        say = [f"{words} By your watch {felt:.0f} seconds went by."]
        if not why:
            say.append("Only something small kept moving." if alive else "Nothing moved at all.")
        if still > QUIET_S:
            say.append(f"For {still:.0f} of them nothing moved at all.")
        append(self.log / "did.jsonl", {"at": now(), "waited": round(t - t0, 1), "by_the_watch": felt, "ended": why or "the time was up"})
        return {"say": say}

    def do_note(self, d):
        p = self.picture()
        append(self.log / "notes.jsonl", {"at": now(), "day": self.day, "minutes": self.minutes(), "words": d["text"], "picture": f"user/{p.name}", "app_at_work": self.busy})
        return {"say": ["Noted."], "no_picture": True}

    def do_end(self, d):
        self.keep_files("at the end")
        row = {"at": now(), "user": self.user_dir.name, "days": self.day, "minutes": self.minutes(), "minutes_by_the_clock": round((time.time() - self.t0) / 60, 1), "messages": self.sent,
               **{k: d.get(k) for k in ("finished", "send", "tomorrow", "mark", "why", "files")}}
        (self.log / "marks.json").write_text(json.dumps(row, ensure_ascii=False, indent=1), encoding="utf-8")
        self.closing = True
        return {"say": ["Thank you. The computer is off."], "no_picture": True}

    def do_stop(self, d):
        if self.sent:
            self.keep_files("at the end")
        self.closing = True
        return {"say": ["The session is over."], "no_picture": True}

    # ------------------------------------------------------------------------------------- a person who can't see the screen
    def tree(self) -> list[dict]:
        """What a screen reader finds in the front window, in reading order: what it is, its name, its state."""
        if self.front not in self.cdp:
            self.cdp[self.front] = self.ctx.new_cdp_session(self.front)
        c = self.cdp[self.front]
        nodes = c.send("Accessibility.getFullAXTree")["nodes"]
        by, out = {n["nodeId"]: n for n in nodes}, []
        quiet = {"none", "generic", "InlineTextBox", "RootWebArea", "paragraph", "LineBreak", "ListMarker", "LayoutTable", "LayoutTableRow", "LayoutTableCell", "group", "list", "Section"}

        def walk(n, under=""):
            role, name = (n.get("role") or {}).get("value") or "", ((n.get("name") or {}).get("value") or "").strip()
            props = {p["name"]: (p.get("value") or {}).get("value") for p in n.get("properties") or []}
            here = props.get("focused") and role != "RootWebArea"           # the focus on something without a name is worth hearing
            if not n.get("ignored") and (role not in quiet or here) and not (role == "StaticText" and (not name or name in under)):
                state = [w for k, w in (("disabled", "unavailable"), ("focused", "focused")) if props.get(k)]
                state += ["expanded" if props["expanded"] else "collapsed"] if "expanded" in props else []
                state += [{"true": "checked", "mixed": "partly checked"}.get(str(props["checked"]), "not checked")] if "checked" in props else []
                value = (n.get("value") or {}).get("value")
                out.append({"id": n.get("backendDOMNodeId"), "focused": bool(props.get("focused")),
                            "words": " ".join(x for x in (name or ("" if role in ("main", "navigation", "banner") else "(no name)"), "" if role == "StaticText" else re.sub(r"(?<!^)([A-Z])", r" \1", role).lower(), *state, f"holds: {value}" if value not in (None, "") else "") if x)})
                under = name or under
            for k in n.get("childIds") or []:
                if k in by:
                    walk(by[k], under)
        if nodes:
            walk(nodes[0])
        return out

    def speak(self) -> list[str]:
        said = [x for got in self.in_page(f"() => {W}.said.splice(0)") for x in got or []]
        at = [x["words"] for x in self.tree() if x["focused"]]
        return [*(f"Announced: {x[:300]}" for x in said[-6:]), "You are on: " + (at[-1] if at and len(at[-1]) <= 240 else at[-1][:240] + " ..." if at else "nothing")]

    def do_hear(self, d):
        if self.hands != "reader":
            raise Refused("This person looks at the screen.")
        if not d.get("all"):
            return {"say": self.speak(), "no_picture": True}
        self.heard_tree = self.tree()
        a = max(1, int(d.get("from") or 1))
        return {"say": [f"{i}. {x['words'][:300]}" for i, x in enumerate(self.heard_tree, 1) if a <= i < a + 60] + ([f"It goes on; there are {len(self.heard_tree)}."] if len(self.heard_tree) >= a + 60 else []), "no_picture": True}

    def do_go(self, d):
        if self.hands != "reader" or not 1 <= d["n"] <= len(getattr(self, "heard_tree", [])):
            raise Refused("Say hear --all first, then the number of the item.")
        c, x = self.cdp[self.front], self.heard_tree[d["n"] - 1]
        o = c.send("DOM.resolveNode", {"backendNodeId": x["id"]})["object"]["objectId"]
        c.send("Runtime.callFunctionOn", {"objectId": o, "functionDeclaration": "function(){ const e = this.nodeType === 1 ? this : this.parentElement; e.scrollIntoView({block: 'nearest'}); e.focus && e.focus(); /^(INPUT|TEXTAREA)$/.test(e.tagName) && !/checkbox|radio|button|submit|file/.test(e.type) || e.isContentEditable || e.click(); }"})

    # ----------------------------------------------------------------------------------------------------------- the loop
    def run(self) -> None:
        self.begin()
        self.open_window()
        self.main.wait_for_timeout(1500)
        self.settle(4)
        serve = ThreadingHTTPServer(("127.0.0.1", self.port + 3), type("H", (Control,), {"session": self}))
        threading.Thread(target=serve.serve_forever, daemon=True).start()
        save_state(self.out, state="ready", port=self.port, pid=os.getpid(), app=str(self.app_dir), user=self.user_dir.name, user_dir=str(self.user_dir), model=self.model_url or "agent", size=self.size)
        try:
            while not self.closing:
                try:
                    d, back = self.jobs.get_nowait()
                except queue.Empty:
                    self.main.wait_for_timeout(100)
                    self.sample()
                    if time.time() - self.last_touch > IDLE_H * 3600:
                        append(self.log / "tool.jsonl", {"at": now(), "ended": f"nobody touched it for {IDLE_H} hours"})
                        break
                    continue
                t = time.time()
                try:
                    r = self.do(d)
                except Refused as e:
                    r = {"say": [str(e)], "refused": True}
                except Exception as e:  # noqa: BLE001 - the person goes on; the tool's own fault is on record
                    r = {"say": [f"That did not work. ({type(e).__name__}; it is on record as a fault of the test tool, not of meshpool.)"], "refused": True}
                    append(self.log / "tool.jsonl", {"at": now(), "command": d, "error": f"{type(e).__name__}: {str(e)[:800]}"})
                r["say"] = r.get("say") or []
                append(self.log / "did.jsonl", {"at": time.strftime("%H:%M:%S", time.localtime(t)), "day": self.day, "minutes": self.minutes(t), **d, "said": [x[:300] for x in r["say"]], "picture": r.get("picture")})
                back.put(r)
            time.sleep(0.3)                                  # the last answer goes out
        finally:
            self.close()

    def close(self) -> None:
        self.closing = True
        self.end_quiet(time.time())
        if not self.model_url:
            self.AM.write(self.out / "model" / "done.json", {"said": "The person has closed the computer."})
        for f in (lambda: self.browser.close(), lambda: self.pw.stop(), self.stop_app):
            try:
                f()
            except Exception as e:  # noqa: BLE001
                append(self.log / "tool.jsonl", {"at": now(), "closing": str(e)[:300]})
        n = sweep(self.out, {os.getpid()})
        save_state(self.out, state="closed", ended_by_the_sweep=n, minutes=self.minutes(), messages=self.sent)


class Paced:
    """The agent's answer comes out word by word as from a real model, so there is something to read while it is written.
    The agent hands it over in one piece."""

    def _stream(self, out: dict, note) -> None:
        real, words = self.wfile, max(1, out["usage"]["completion_tokens"])
        gap = min(1 / WORDS_S, LONGEST_S / words)

        class Slow:
            def write(_, b):
                if b'"content"' in b:
                    time.sleep(gap)
                return real.write(b)

            def flush(_):
                real.flush()
        self.wfile = Slow()
        try:
            super()._stream(out, note)
        finally:
            self.wfile = real


def steps(by: float, kind: str) -> list[float]:
    """The small moves one turn of the wheel or one push of two fingers is made of. They add up to by."""
    sign, left, out = 1 if by > 0 else -1, abs(by), []
    if kind == "wheel":
        while left > 0:
            out.append(sign * min(100, left))
            left -= 100
        return out
    k, n = 0, max(6, min(45, round(abs(by) / 18)))            # fingers: quick at first, then running out
    shape = [(1 - i / n) ** 1.5 + .04 for i in range(n)]
    for s in shape:
        want = round(abs(by) * sum(shape[:k + 1]) / sum(shape)) - sum(map(abs, out))
        k += 1
        if want:
            out.append(sign * want)
    return out


OPENS_S = 4                                  # as long as Word or Excel takes to open a file; what goes beyond is the tool's own time
TOOK: list = []                              # when a job of by_hand.py began and ended


def by_hand(what: str, *a, meanwhile=lambda: time.sleep(0.2)) -> dict:
    """One job of by_hand.py. It never waits for other agents' jobs: a session does one thing at a time, and a file is drawn
    once for each state."""
    t0 = time.time()
    with tempfile.TemporaryFile("w+") as f:
        r = subprocess.Popen(["timeout", "180", sys.executable, str(HERE / "by_hand.py"), what, *map(str, a)], stdout=f, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        while r.poll() is None:
            meanwhile()
        TOOK.append((t0, time.time()))
        f.seek(0)
        said = f.read().strip().splitlines()
    try:
        return json.loads(said[-1])
    except (ValueError, IndexError):
        return {"error": "The program took too long and was closed." if r.returncode == 124 else "The program stopped."}


def pictures(p: Path, box: Path, **kw) -> dict:
    """The pages of a file as pictures. Words and pictures need no program."""
    from by_hand import PICTURES, PLAIN, draw
    return draw(p, box) if p.suffix.lower() in (*PLAIN, *PICTURES) else by_hand("draw", p, box, **kw)


def save_state(out: Path, **kw) -> None:
    p = out / "session.json"
    old = json.loads(p.read_text()) if p.exists() else {}
    t = p.with_suffix(".part")
    t.write_text(json.dumps({**old, **kw}, indent=1))
    t.replace(p)


class Control(BaseHTTPRequestHandler):
    session: Session

    def log_message(self, *a):
        pass

    def do_POST(self):
        d, back = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}"), queue.Queue()
        self.session.jobs.put((d, back))
        out = json.dumps(back.get()).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


# ------------------------------------------------------------------------------------------------------------ the commands
LAST_QUESTIONS = """The computer is still on. Before it goes off, answer as the person, in one command:
  --finished yes|partly|no      did you finish what you came for?
  --send yes|changes|no         would you send it on as it is?
  --tomorrow yes|no             would you use it again tomorrow?
  --mark N                      out of 10. 10: better than I'd have done myself, and quicker. 8: I'd send it after a look.
                                6: useful, but I had to put it right. 4: a start. 2: it cost me time. 0: it would have hurt me.
  --why "..."                   a reason for each, in a sentence or two; with changes: which, and how many minutes
  --files "a.docx, b.xlsx"      what you would send on"""


def start(a) -> int:
    out = a.out.resolve()
    if a.model_url and not on_this_computer(a.model_url):
        print("Refused: the model must be on this computer, so that nothing is paid.")
        return 2
    if out.exists() and any(out.iterdir()):
        print(f"{out} is not empty: each session gets a folder of its own")
        return 2
    if not ((a.app or R) / "app" / "meshpool_harness").is_dir():
        print(f"There is no meshpool in {a.app or R}")
        return 2
    if not a.user.is_dir():
        print(f"There is no user {a.user}")
        return 2
    for p in range(a.port, a.port + 4):
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", p))
            except OSError:
                print(f"Port {p} is taken: give --port another one, four in a row are needed")
                return 2
    out.mkdir(parents=True, exist_ok=True)
    save_state(out, state="starting")
    with open(out / "tool.log", "w") as f:
        w = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "_run", str(a.user), "--port", str(a.port), "--out", str(out), *(["--app", str(a.app)] if a.app else []),
                              *(["--model-url", a.model_url] if a.model_url else [])], env={**os.environ, MARK: str(out)}, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
    while w.poll() is None and json.loads((out / "session.json").read_text()).get("state") != "ready":
        time.sleep(0.2)
    if w.poll() is not None:
        print("The session did not start:\n" + (out / "tool.log").read_text(errors="replace")[-2500:])
        return 1
    say, me = desks(out, a.user.resolve()), Path(__file__).resolve()
    print(f"The computer is on. {a.user.name}, day 1.\nNow start two agents, each with the whole text of its file and not a word more:\n  the person:  {say / 'user.txt'}\n  the model:   " + (str(say / "model.txt") if not a.model_url else f"none, {a.model_url} answers") +
          f"\nWhen the person is done:  python {me} read {out}\n  the reader:  {say / 'reader.txt'}")
    return 0


def command(p: Path, script: Path, folder: Path) -> None:
    """A command of its own for one folder: the word after it is what to do, the folder is filled in."""
    p.write_text(f'#!/bin/sh\ndo="${{1:?say what to do}}"; shift\nexec {shlex.quote(sys.executable)} {shlex.quote(str(script))} "$do" {shlex.quote(str(folder))} "$@"\n', encoding="utf-8")
    p.chmod(0o755)


def desks(out: Path, user: Path) -> Path:
    """What each of the three agents gets, and nothing that tells it more than it should know: the person no marks and no
    truth, the model no word about a test, the reader no session. The texts are testkit/users/agents, DIR their only gap."""
    import py_compile
    kit, say = R / "testkit" / "users", out / "agents"
    for d in (out / "user", out / "desk", say):
        d.mkdir(parents=True, exist_ok=True)
    fill = lambda p: p.read_text(encoding="utf-8").replace("DIR", str(out))  # noqa: E731
    shutil.copyfile(user / "user.md", out / "user" / "user.md") if (user / "user.md").exists() else None
    hands = re.search(r"\nThe person \(.*?\n(.*?)\nA person who can't see the screen has(.*?)\n\n", __doc__, re.S)
    reader = json.loads((user / "setup.json").read_text()).get("hands") == "reader" if (user / "setup.json").exists() else False
    page = (kit / "how_to_play.md").read_text(encoding="utf-8") + f"\n## The commands\n\n`{out}/user/pc` and then:\n\n" + re.sub(r" DIR(?=[ \n;|]|$)", "", hands[1]) + "\n"
    if reader:
        page += "\nYou can't see the screen: hear [--all] [--from N] reads it out to you, go N moves to the thing with that number, press for the rest.\nThere are no pictures and there is no mouse. Where this page says look, listen.\n"
    (out / "user" / "how_to_play.md").write_text(page, encoding="utf-8")
    command(out / "user" / "pc", Path(__file__).resolve(), out)
    calls, src = out / "desk" / "calls.pyc", out / "desk" / "calls.py"           # without a word in it about what it is for
    src.write_text((HERE / "agent_model.py").read_text(encoding="utf-8").replace("a real model would have been cut off", "the end of it may be cut off"), encoding="utf-8")
    py_compile.compile(str(src), cfile=str(calls), dfile="calls.py", optimize=2, doraise=True)
    src.unlink()
    command(out / "desk" / "calls", calls, out / "model")
    (out / "desk" / "how_to_answer.md").write_text(fill(kit / "agents" / "how_to_answer.md"), encoding="utf-8")
    for name in ("user", "model", "reader"):
        (say / f"{name}.txt").write_text(fill(kit / "agents" / f"{name}.txt"), encoding="utf-8")
    return say


def stop(out: Path) -> int:
    """Ends a session in any state, also one whose own process was killed, and says what is left of it."""
    st = json.loads((out / "session.json").read_text()) if (out / "session.json").exists() else {}
    if not st:
        print(f"There is no session in {out}")
        return 3
    if st.get("state") == "ready":
        ask(out, {"do": "stop"})
    n = sweep(out, {os.getpid()})
    if json.loads((out / "session.json").read_text()).get("state") != "closed":
        save_state(out, state="closed", ended_by_the_sweep=n)
        print("The session is over.")
    print(f"Processes left: {len(ours(out))}")
    return 0 if not ours(out) else 1


def ask(out: Path, d: dict) -> int:
    st = json.loads((out / "session.json").read_text()) if (out / "session.json").exists() else {}
    if st.get("state") != "ready":
        print({"closed": "The session is over.", "starting": "The computer is still starting."}.get(st.get("state"), f"There is no session in {out}"))
        return 3
    req = urllib.request.Request(f"http://127.0.0.1:{st['port'] + 3}/", json.dumps(d).encode())
    try:
        with OPEN.open(req, timeout=1200) as r:
            got = json.loads(r.read())
    except OSError:
        print("The computer does not answer.")
        return 3
    if got["say"]:
        print("\n".join(got["say"]))
    if got.get("picture"):
        print(f"Picture: {got['picture']}")
    if d["do"] in ("end", "stop"):
        end = time.time() + 90
        while time.time() < end and ours(out):               # its own process goes last
            time.sleep(0.2)
    return 1 if got.get("refused") else 0


def status(out: Path) -> int:
    st, pids = json.loads((out / "session.json").read_text()), ours(out)
    log = out / "log"
    print(f"{st.get('user', '')}: {st['state']}, {len(pids)} processes, {memory(pids):.0f} MB")
    print(f"messages {sum(r['who'] == 'person' for r in rows(log / 'messages.jsonl'))}, notes {len(rows(log / 'notes.jsonl'))}, waits over {QUIET_S} s with nothing moving {len(rows(log / 'waits.jsonl'))}, "
          f"lines that moved by themselves {sum(r['cause'] != 'after click' for r in rows(log / 'moved.jsonl'))} (after a click {sum(r['cause'] == 'after click' for r in rows(log / 'moved.jsonl'))}), faults of this tool {len(rows(log / 'tool.jsonl'))}")
    return 0


def read(out: Path) -> int:
    """For the reader: what was asked, what was given, what came out and the pages as pictures. Nothing of the session."""
    st = json.loads((out / "session.json").read_text())
    if st.get("state") != "closed":
        print("The session is still going on.")
        return 2
    log, to = out / "log", out / "read"
    shutil.rmtree(to, ignore_errors=True)
    (to / "given").mkdir(parents=True)
    msgs = [r for r in rows(log / "messages.jsonl") if r["who"] == "person"]
    last = [r for r in rows(log / "messages.jsonl") if r["who"] == "meshpool"]
    (to / "asked.md").write_text("# What the person asked, in order\n\n" + "\n\n".join(f"{i}. {r['text']}" for i, r in enumerate(msgs, 1)) +
                                 "\n\n# The answers in the chat\n\n" + "\n\n---\n\n".join(f"After message {r['n']}:\n\n{r['text']}" for r in last) + "\n", encoding="utf-8")
    user = Path(st.get("user_dir") or R / "testkit" / "users" / st["user"])
    if (user / "files").is_dir():
        shutil.copytree(user / "files", to / "given", dirs_exist_ok=True)
    if (user / "truth.md").exists():
        shutil.copyfile(user / "truth.md", to / "truth.md")
    kept = sorted((log / "files").glob("*"), key=lambda p: int(p.name) if p.name.isdigit() else 10 ** 6)      # "at the end" comes last
    marks = json.loads((log / "marks.json").read_text()) if (log / "marks.json").exists() else {}
    made, todo = [], []
    for p in sorted(kept[-1].rglob("*")) if kept else []:
        if p.is_file():
            f = to / "files" / p.relative_to(kept[-1])
            f.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, f)
            todo.append((f, to / "pages" / p.relative_to(kept[-1])))
    for f, box in todo:                               # one after the other
        by_hand("draw", f, box)
    for f, box in todo:
        got = json.loads((box / "pages.json").read_text()) if (box / "pages.json").exists() else {"error": "it could not be drawn in 3 minutes"}
        made.append(f"- {f.relative_to(to / 'files')}: " + (got.get("error") or f"{len(got['pages'])} pictures in pages/{f.relative_to(to / 'files')}"))
    marks_page = (R / "testkit" / "users" / "marks.md").read_text(encoding="utf-8")
    (to / "marks.md").write_text("# Marks\n\n" + marks_page[marks_page.index("## The reader"):], encoding="utf-8")       # the person's own mark is not the reader's business
    (to / "README.md").write_text("Mark these files with marks.md. truth.md has what is right.\n\nThe person would send: " + (marks.get("files") or "(they did not say which)") + "\n\n" + "\n".join(made or ["No file was made."]) + "\n", encoding="utf-8")
    print(f"For the reader: {to}\n" + "\n".join(made or ["No file was made."]))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="do", required=True)
    for name in ("start", "_run"):
        s = sub.add_parser(name)
        s.add_argument("user", type=Path)
        s.add_argument("--port", type=int, required=True)
        s.add_argument("--out", type=Path, required=True)
        s.add_argument("--app", type=Path)
        s.add_argument("--model-url", default="")

    def cmd(name, *args):
        s = sub.add_parser(name)
        s.add_argument("dir", type=Path)
        for a, kw in args:
            s.add_argument(a, **kw)
    n, w = {"type": float}, {}
    for name in ("status", "stop", "read", "look", "files", "cancel", "mail", "shut", "tomorrow"):
        cmd(name)
    for name in ("click", "double", "right", "move"):
        cmd(name, ("x", n), ("y", n))
    at = ("--at", {"type": float, "nargs": 2})
    cmd("drag", ("x", n), ("y", n), ("x2", n), ("y2", n))
    cmd("scroll", ("by", n), at, ("--sideways", {"action": "store_true"}))
    cmd("type", ("text", w))
    cmd("paste", ("text", {"nargs": "?", "default": ""}), ("--file", w))
    cmd("press", ("keys", {"nargs": "+"}))
    cmd("wait", ("--most", {"type": float, "default": 60}), ("--settled", {"action": "store_true"}))
    cmd("attach", ("files", {"nargs": "+"}), at)
    cmd("choose", ("folder", w))
    cmd("open", ("file", w), ("--page", {"type": int}), ("--sheet", w))
    cmd("change", ("file", w), ("--cell", w), ("--words", w), ("--after", w), ("--cut", w), ("--to", w))
    cmd("windows", ("n", {"nargs": "?", "type": int}))
    cmd("note", ("text", w))
    cmd("hear", ("--all", {"action": "store_true"}), ("--from", {"type": int}))
    cmd("go", ("n", {"type": int}))
    cmd("end", ("--finished", {"choices": ("yes", "partly", "no")}), ("--send", {"choices": ("yes", "changes", "no")}),
        ("--tomorrow", {"choices": ("yes", "no")}), ("--mark", {"type": float}), ("--why", w), ("--files", {"default": ""}))
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["scroll"]:                               # a minus is a number here, not an option
        argv = [x if not re.fullmatch(r"-\d+(\.\d+)?", x) else " " + x for x in argv]
    a = ap.parse_args(argv)
    if a.do == "end" and None in (a.finished, a.send, a.tomorrow, a.mark, a.why):
        print(LAST_QUESTIONS)
        return 1
    if a.do == "start":
        return start(a)
    if a.do == "_run":
        s = Session(a)
        signal.signal(signal.SIGTERM, lambda *_: setattr(s, "closing", True))
        try:
            s.run()
        except BaseException:
            if not getattr(s, "main", None):                 # it never got as far as the window
                if s.app:
                    s.stop_app()
                sweep(s.out, {os.getpid()})
            raise
        return 0
    if a.do == "status":
        return status(a.dir)
    if a.do == "stop":
        return stop(a.dir.resolve())
    if a.do == "read":
        return read(a.dir.resolve())
    d = {k: v for k, v in vars(a).items() if v not in (None, "") and k != "dir"}
    if a.do == "paste" and not (a.text or a.file):
        ap.error("paste what?")
    if a.do == "paste" and a.file:
        d["file"] = str(Path(a.file).resolve())
    if a.do == "change" and (not (a.cell or a.words or a.after or a.cut) or (a.to is None and not a.cut)):
        ap.error("change needs --cell, --words or --after with --to, or --cut")
    return ask(a.dir.resolve(), d)


if __name__ == "__main__":
    sys.exit(main())
