"""Cost of opening one stored long chat in the real WKWebView: DOM nodes, images, iframes, the page process's memory
footprint, and frame timing while scrolling through the chat. The chat folder is COPIED into a throwaway MESHPOOL_HOME
(the original is never opened by this app); only counts are printed.
Usage (Mac, the app's bundled python):  python3 testkit/wk_longchat.py /path/to/runs/sessions/<id>"""
import http.client, json, os, re, shutil, subprocess, sys, tempfile, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import webview

R = Path(__file__).resolve().parent.parent
src = Path(sys.argv[1]); sid = src.name
home = Path(tempfile.mkdtemp(prefix="mp-lc-"))
(home / "runs/sessions").mkdir(parents=True)
shutil.copytree(src, home / "runs/sessions" / sid)
(home / "meshpool.config").write_text("MESHPOOL_BASE_URL=http://127.0.0.1:8913/v1\nMESHPOOL_API_KEY=test-key-1234\n")
app = subprocess.Popen([sys.executable, "-m", "meshpool_harness", "ui", "--port", "8797", "--no-browser"], cwd=R / "app",
                       env=dict(os.environ, MH_UI_OPEN_PAGE="1", MESHPOOL_HOME=str(home), HOME=str(home / "user"),
                                MH_LEARN="0", PYTHONPATH=str(R / "app")), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
for _ in range(80):
    try:
        urllib.request.urlopen("http://127.0.0.1:8797/", timeout=1); break
    except Exception:
        time.sleep(0.5)


class Proxy(BaseHTTPRequestHandler):               # drops the app's CSP header so pywebview (which uses eval) can drive the page
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def _go(self):
        n = int(self.headers.get("Content-Length") or 0)
        c = http.client.HTTPConnection("127.0.0.1", 8797, timeout=600)
        c.request(self.command, self.path, self.rfile.read(n) if n else None, {k: v for k, v in self.headers.items() if k.lower() != "host"})
        r = c.getresponse(); self.send_response(r.status)
        for k, v in r.getheaders():
            if k.lower() not in ("content-security-policy", "transfer-encoding", "connection"):
                self.send_header(k, v)
        self.end_headers()
        while True:
            b = r.read1(65536)
            if not b:
                break
            self.wfile.write(b); self.wfile.flush()
    do_GET = do_POST = do_PUT = do_DELETE = _go


threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", 8798), Proxy).serve_forever, daemon=True).start()

INSTR = """(function(){const M=window.__m={frames:[]};let last=performance.now();const t=n=>{M.frames.push(n-last);last=n;requestAnimationFrame(t)};requestAnimationFrame(t);return 1})()"""
COUNTS = """(function(){const q=s=>document.querySelectorAll(s).length;const c=document.querySelector('#conv');
return JSON.stringify({nodes:document.getElementsByTagName('*').length,imgs:q('img'),iframes:q('iframe'),canvas:q('canvas'),
tools:q('details.tool'),msgs:q('.msg-ai,.msg-user'),convH:c?c.scrollHeight:0,heapless:1})})()"""
SCROLL = """(async function(){window.__res=null;const c=document.querySelector('#conv');window.__m.frames=[];let H=c.scrollHeight;
// a reader's eye stays on one message: jump = how far it moves on screen beyond what the scroll itself explains
let big=0,jumps=0,worst=0;const ys=[];for(let y=H;y>0;y-=120)ys.push(y);for(let y=0;y<H;y+=120)ys.push(y);
const pick=()=>{const cr=c.getBoundingClientRect(),mid=cr.top+cr.height/2;let best=null,bd=1e9;for(const e of c.querySelectorAll('.msg-user,.msg-ai')){const r=e.getBoundingClientRect();const d=Math.abs(r.top-mid);if(r.height>0&&d<bd){bd=d;best=e}}return best};
let a=null,at=0,st=0;
for(const y of ys){ if(a&&!a.isConnected)a=null; if(!a){a=pick();if(a){at=a.getBoundingClientRect().top;st=c.scrollTop}}
 const before=c.scrollTop;c.scrollTop=y;await new Promise(r=>requestAnimationFrame(r));
 if(a&&a.isConnected){const t=a.getBoundingClientRect().top;const un=(t-at)+(c.scrollTop-st);if(Math.abs(un)>30){jumps++;worst=Math.max(worst,Math.abs(un))}at=t;st=c.scrollTop;
  if(Math.abs(a.getBoundingClientRect().top-c.getBoundingClientRect().top-c.clientHeight/2)>c.clientHeight){a=null}}}
const f=window.__m.frames.slice(1).sort((a,b)=>a-b);
window.__res=JSON.stringify({frames:f.length,worst:Math.round(f[f.length-1]||0),p95:Math.round(f[Math.floor(f.length*.95)]||0),over50:f.filter(d=>d>50).length,content_jumps_over_30px:jumps,worst_jump_px:Math.round(worst)})})(); 1"""


def footprint():
    try:
        pid = subprocess.check_output(["pgrep", "-n", "-f", "WebKit.WebContent"], text=True).split()[0]
        out = subprocess.check_output(["footprint", "-p", pid], text=True, stderr=subprocess.DEVNULL)
        m = re.search(r"Footprint:\s+([\d.]+)\s*(MB|GB|KB)", out)
        return round(float(m.group(1)) * {"KB": 1 / 1024, "MB": 1, "GB": 1024}[m.group(2)]) if m else None
    except Exception:
        return None


def run(w):
    try:
        time.sleep(5)
        w.evaluate_js(INSTR)
        print("before", json.dumps({"mb": footprint(), **json.loads(w.evaluate_js(COUNTS))}), flush=True)
        w.evaluate_js(f"openThread({json.dumps(sid)})")
        time.sleep(12)
        print("opened", json.dumps({"mb": footprint(), **json.loads(w.evaluate_js(COUNTS))}), flush=True)
        w.evaluate_js(SCROLL)
        r = None
        for _ in range(120):
            time.sleep(1)
            r = w.evaluate_js("window.__res")
            if r:
                break
        print("scrolled", r, json.dumps({"mb": footprint(), **json.loads(w.evaluate_js(COUNTS))}), flush=True)
    finally:
        w.destroy()


win = webview.create_window("longchat", "http://127.0.0.1:8798/", width=1280, height=860)
try:
    webview.start(run, win)
finally:
    app.terminate(); shutil.rmtree(home, ignore_errors=True)
