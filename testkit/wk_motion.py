"""Frame timing, layout shift and scroll jumps while a long reply streams, measured in the real WKWebView (macOS) or
WebView2: the same page the desktop app shows, driven by pywebview. Everything runs on a throwaway MESHPOOL_HOME with
the mock model, so no key or money is used.
Usage (Mac, with the app's bundled python):  python3 testkit/wk_motion.py [word_delay_s=0.02] [rounds=1]
Prints one JSON line per round: worst/p95 frame ms, frames over 50 ms, long tasks, CLS, scroll jumps back."""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import webview

R = Path(__file__).resolve().parent.parent
delay = sys.argv[1] if len(sys.argv) > 1 else "0.02"
rounds = int(sys.argv[2]) if len(sys.argv) > 2 else 1
home = Path(tempfile.mkdtemp(prefix="mp-wk-"))
(home / "meshpool.config").write_text("MESHPOOL_BASE_URL=http://127.0.0.1:8913/v1\nMESHPOOL_API_KEY=test-key-1234\n")
env = dict(os.environ, MOCK_WORD_DELAY=delay)
mock = subprocess.Popen([sys.executable, str(R / "testkit/mock_llm_long.py"), "8913", str(home / "mock.jsonl")], env=env,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
app = subprocess.Popen([sys.executable, "-m", "meshpool_harness", "ui", "--port", "8797", "--no-browser"], cwd=R / "app",
                       env=dict(os.environ, MH_UI_OPEN_PAGE="1", MESHPOOL_HOME=str(home), HOME=str(home / "user"),
                                MH_LEARN="0", PYTHONPATH=str(R / "app")),
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
for _ in range(60):
    try:
        urllib.request.urlopen("http://127.0.0.1:8797/", timeout=1)
        break
    except Exception:
        time.sleep(0.5)

# pywebview runs its scripts with eval, which the app's own Content-Security-Policy forbids (rightly). A small proxy in
# front of the test app drops that one header, so only this measurement page can be driven; the app is unchanged.
import http.client
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Proxy(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def _go(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n else None
        c = http.client.HTTPConnection("127.0.0.1", 8797, timeout=600)
        c.request(self.command, self.path, body, {k: v for k, v in self.headers.items() if k.lower() != "host"})
        r = c.getresponse()
        self.send_response(r.status)
        for k, v in r.getheaders():
            if k.lower() not in ("content-security-policy", "transfer-encoding", "connection"):
                self.send_header(k, v)
        self.end_headers()
        while True:
            b = r.read1(65536) if hasattr(r, "read1") else r.read(65536)
            if not b:
                break
            self.wfile.write(b)
            self.wfile.flush()

    do_GET = do_POST = do_PUT = do_DELETE = _go


srv = ThreadingHTTPServer(("127.0.0.1", 8798), Proxy)
threading.Thread(target=srv.serve_forever, daemon=True).start()

INSTR = """(function(){const M=window.__m={frames:[],shift:0,long:0,longms:0,scroll:[]};
try{new PerformanceObserver(l=>l.getEntries().forEach(e=>{if(!e.hadRecentInput)M.shift+=e.value})).observe({type:'layout-shift',buffered:true})}catch(e){}
try{new PerformanceObserver(l=>l.getEntries().forEach(e=>{M.long++;M.longms+=e.duration})).observe({type:'longtask',buffered:true})}catch(e){}
let last=performance.now();const t=n=>{M.frames.push(n-last);last=n;requestAnimationFrame(t)};requestAnimationFrame(t);
document.addEventListener('scroll',e=>{const el=e.target;if(el&&el.nodeType===1)M.scroll.push([el.scrollTop,el.scrollHeight-el.clientHeight])},true);return 1})()"""
RESET = "(function(){const M=window.__m;M.frames=[];M.shift=0;M.long=0;M.longms=0;M.scroll=[];return 1})()"
COLLECT = """(function(){const M=window.__m,f=M.frames.slice(1).sort((a,b)=>a-b);let back=0;
for(let i=1;i<M.scroll.length;i++){const[y0,m0]=M.scroll[i-1],[y1]=M.scroll[i];if(y1<y0-40&&y0>=m0-60)back++}
return JSON.stringify({frames:f.length,worst:Math.round(f[f.length-1]||0),p95:Math.round(f[Math.floor(f.length*.95)]||0),
over50:f.filter(d=>d>50).length,long:M.long,longms:Math.round(M.longms),cls:+M.shift.toFixed(4),jumps_back:back,scroll_events:M.scroll.length})})()"""
SEND = "(function(t){const i=document.querySelector('#input');i.focus();i.value=t;i.dispatchEvent(new Event('input',{bubbles:true}));i.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',code:'Enter',keyCode:13,which:13,bubbles:true}));return 1})"


def webcontent_mb():
    """Footprint (MB) of the newest WebKit WebContent process: this window's page (macOS only)."""
    try:
        pid = subprocess.check_output(["pgrep", "-n", "-f", "WebKit.WebContent"], text=True).split()[0]
        out = subprocess.check_output(["footprint", "-p", pid], text=True, stderr=subprocess.DEVNULL)
        import re
        m = re.search(r"Footprint:\s+([\d.]+)\s*(MB|GB|KB)", out)
        return round(float(m.group(1)) * {"KB": 1 / 1024, "MB": 1, "GB": 1024}[m.group(2)]) if m else None
    except Exception:
        return None


def run(w):
    try:
        time.sleep(4)
        w.evaluate_js(INSTR)
        w.evaluate_js(SEND + "('What can you do for me?')")
        time.sleep(6)
        for n in range(rounds):
            w.evaluate_js(RESET)
            w.evaluate_js(SEND + "('stream long markdown demo')")
            time.sleep(22)
            print(json.dumps({"round": n, "word_delay": delay, "wk": json.loads(w.evaluate_js(COLLECT)),
                              "webcontent_mb": webcontent_mb()}), flush=True)
    finally:
        w.destroy()


win = webview.create_window("motion", "http://127.0.0.1:8798/", width=1280, height=860)
try:
    webview.start(run, win)
finally:
    app.terminate(); mock.terminate()
