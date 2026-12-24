// Draws artboards (.dc.html, static markup) to PNG the way a browser lays them out.
// Usage: node boards.js DIR OUT [NAME...]     SCALE=2 for pictures a person will see. Reads each board's $preview size.
// Pictures are named asset/NAME in the source; they are read from ASSETS (default /tmp/mp-look/files/pages) and swapped
// for uploaded addresses when the lead publishes. IBM Plex comes from the app; other Google fonts are fetched once.
const { chromium } = require('playwright'), fs = require('fs'), path = require('path'), { execFileSync } = require('child_process');
const [dir, out, ...only] = process.argv.slice(2), A = process.env.ASSETS || '/tmp/mp-look/files/pages', C = '/tmp/mp-look/fontcache';
fs.mkdirSync(out, { recursive: true }); fs.mkdirSync(C, { recursive: true });
const type = f => ({ '.png': 'image/png', '.webp': 'image/webp', '.jpg': 'image/jpeg', '.svg': 'image/svg+xml' })[path.extname(f)] || 'application/octet-stream';
const fetched = u => { const f = path.join(C, Buffer.from(u).toString('base64url').slice(-120)); if (!fs.existsSync(f)) fs.writeFileSync(f, execFileSync('curl', ['-sfL', '-A', 'Mozilla/5.0 Chrome/130', u], { maxBuffer: 5e7 })); return fs.readFileSync(f); };
(async () => {
  const b = await chromium.launch(), bad = [];
  const files = fs.readdirSync(dir).filter(f => f.endsWith('.dc.html') && (!only.length || only.some(o => f.startsWith(o))));
  for (const f of files) {
    const src = fs.readFileSync(path.join(dir, f), 'utf8'), m = src.match(/"\$preview"\s*:\s*\{\s*"width"\s*:\s*(\d+)\s*,\s*"height"\s*:\s*(\d+)/);
    if (!m) { bad.push(`${f}: no $preview size`); continue; }
    const [w, h] = [+m[1], +m[2]], p = await b.newPage({ viewport: { width: w, height: h }, deviceScaleFactor: +(process.env.SCALE || 1) });
    await p.route('**/*', r => {
      const u = r.request().url();
      try {
        if (u === 'http://board/') return r.fulfill({ contentType: 'text/html; charset=utf-8', body: src.replace('<x-dc>', '<x-dc style="display:block">').replace(/<\/?helmet>/g, '') });
        if (u.includes('support.js')) return r.fulfill({ contentType: 'text/javascript', body: '' });
        if (u.startsWith('http://board/asset/')) { const n = path.join(A, decodeURIComponent(u.slice(19))); return r.fulfill({ contentType: type(n), body: fs.readFileSync(n) }); }
        if (/^https:\/\/fonts\.(googleapis|gstatic)\.com/.test(u)) return r.fulfill({ contentType: u.includes('googleapis') ? 'text/css' : 'font/woff2', headers: { 'access-control-allow-origin': '*' }, body: fetched(u) });
      } catch (e) { bad.push(`${f}: ${u} ${String(e.message).slice(0, 80)}`); return r.abort(); }
      bad.push(`${f}: not allowed ${u}`); return r.abort();
    });
    await p.goto('http://board/', { waitUntil: 'networkidle' }); await p.evaluate(() => document.fonts.ready);
    const over = await p.evaluate(([w, h]) => { const e = document.documentElement, o = []; if (e.scrollWidth > w) o.push(`wider than the frame by ${e.scrollWidth - w}`); if (e.scrollHeight > h) o.push(`taller than the frame by ${e.scrollHeight - h}`); if (/\{\{/.test(document.querySelector('x-dc')?.innerText || '')) o.push('holes shown as text'); return o; }, [w, h]);
    over.forEach(o => bad.push(`${f}: ${o}`));
    await p.screenshot({ path: path.join(out, f.replace('.dc.html', '.png')) }); await p.close(); console.log('drawn', f, `${w}x${h}`);
  }
  await b.close(); bad.forEach(x => console.log('PROBLEM', x));
})();
