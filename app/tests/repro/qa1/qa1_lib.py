import re, json, time, sys
from playwright.sync_api import sync_playwright
SH='/tmp/claude-0/s/011380707184/scratchpad/qa1/'
def url(port):
    for l in open(f'/tmp/app-{port}.log'):
        m=re.search(r'(http://127.0.0.1:%d/\?k=\S+)'%port,l)
        if m: return m.group(1)
class S:
    def __init__(s,port,w=1300,h=850,scheme='light',offline=False):
        s.pw=sync_playwright().start(); s.b=s.pw.chromium.launch(executable_path="/opt/pw-browsers/chromium",args=["--no-sandbox"])
        s.ctx=s.b.new_context(viewport={"width":w,"height":h},color_scheme=scheme,accept_downloads=True)
        s.pg=s.ctx.new_page(); s.log=[]
        s.pg.on('console',lambda m: s.log.append((m.type,m.text[:300])) if m.type in('error','warning') else None)
        s.pg.on('pageerror',lambda e: s.log.append(('pageerror',str(e)[:300])))
        s.pg.on('requestfailed',lambda r: s.log.append(('reqfail',r.url[:120]+' '+str(r.failure))))
        s.pg.on('response',lambda r: s.log.append(('http%d'%r.status,r.url[:120])) if r.status>=400 else None)
        s.pg.goto(url(port)); s.pg.wait_for_timeout(2500)
    def shot(s,n): s.pg.screenshot(path=SH+n+'.png'); return SH+n+'.png'
    def close(s): s.b.close(); s.pw.stop()
