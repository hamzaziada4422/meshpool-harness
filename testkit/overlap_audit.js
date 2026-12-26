// Overlap audit for meshpool: opens every screen, menu, dialog and card and measures what a person would see as untidy:
// controls that overlap or cover each other, text over text, text cut off with no "...", anything outside the window or
// its card, controls under 24 by 24 px, and neighbours in a row that miss each other by 1 to 6 px.
// Usage: node overlap_audit.js PORT OUT.json [FRESH_PORT]     (ENGINE=webkit for the engine of the Mac app's window)
// The app must hold the heavy test data: seed_heavy.py, synth_long_session.py, seed_memory.py and seed_overlap.py, and
// run with MH_UI_OPEN_PAGE=1. FRESH_PORT is a second app with no key, for the sign-in screen.
// The language is the app's own (MH_TEST_UI_LANG=ar for the parked Arabic page): run it once per language.
// SIZES=1440x900,800x600  THEMES=light,dark  TEXT=large  STATES=regex  SHOTS=folder  narrow a run, set the text size, or keep a picture of every state.
// SELFTEST=1 checks the audit itself: it puts one fault of each kind on the page and fails if a rule misses its own.
// Prints a FIND line per finding and "N/M passed" (M views looked at, N without a finding); exits 1 on any finding.
const pw = require("playwright");
const fs = require("fs");
const path = require("path");
const ENGINE = process.env.ENGINE || "chromium";
const launch = async () => {
  if (ENGINE !== "webkit" || fs.existsSync(pw.webkit.executablePath())) return pw[ENGINE].launch();
  console.log("Playwright's WebKit is not installed here; using WebKitGTK");
  return require("./webkit_gtk.js").launch();
};
const [port, outFile, freshPort] = process.argv.slice(2);
const list = (v, d) => (v ? v.split(",") : d);
const SIZES = list(process.env.SIZES, ["1440x900", "1024x700", "800x600", "1920x1080"]).map(s => s.split("x").map(Number));
const THEMES = list(process.env.THEMES, ["light", "dark"]);
const ONLY = process.env.STATES ? new RegExp(process.env.STATES) : null;
const SHOTS = process.env.SHOTS || "";
const SELFTEST = process.env.SELFTEST === "1";
if (SHOTS) fs.mkdirSync(SHOTS, {recursive: true});

// What stays, and why. {rule, sel: a pattern for the selectors in the message, why}
const ALLOW = [
  {rule: "f small", sel: /^#rz(Side|Right)$/, why: "the drag line between two panes: 8 px across and as tall as the window, as on the Mac"},
  {rule: "a overlap", sel: /#rz(Side|Right)/, why: "the drag line lies on the pane's edge; the row under it stays clickable over the rest of its width"},
  {rule: "b covered", sel: /< #rz(Side|Right)$/, why: "same: only the pane's outer edge"},
  {rule: "a overlap", sel: /button\.jumpdown/, why: "Jump to latest floats over the chat while it is scrolled up; what is under it scrolls clear"},
  {rule: "b covered", sel: /< .*button\.jumpdown$/, why: "same"},
  {rule: "e outside", sel: /nav\.dv-rail button\.dv-rt/, why: "a slide's number stands left of its small picture, inside the strip"},
  {rule: "c text", sel: /#edFm|\.ed-/, why: "the editor draws coloured text under the textarea's own, letter on letter, on purpose"},
];

/* ---------- the measurement, run in the page ---------- */
const MEASURE = () => {
  const out = [];
  const W = innerWidth, H = innerHeight;
  const LAYERS = ".scrim, .onb, #pop, #ctx, #tip, .toasts, .prcard-tip";
  const cs = new Map(), style = e => { let s = cs.get(e); if (!s) cs.set(e, s = getComputedStyle(e)); return s; };
  const name = e => {
    const own = x => x.id ? "#" + x.id : x.tagName.toLowerCase() + (typeof x.className === "string" && x.className.trim() ? "." + x.className.trim().split(/\s+/).slice(0, 2).join(".") : "");
    let s = own(e);
    if (!e.id) { const d = Object.keys(e.dataset || {})[0]; if (d && s === e.tagName.toLowerCase()) s += `[data-${d}]`; for (let a = e.parentElement; a && a !== document.body; a = a.parentElement) if (a.id || (typeof a.className === "string" && a.className.trim())) { s = own(a) + " " + s; break; } }
    return s;
  };
  const words = e => ((e.getAttribute?.("aria-label") || e.innerText || e.value || e.placeholder || "") + "").replace(/\s+/g, " ").trim().slice(0, 32);
  const R = r => ({l: r.left, t: r.top, r: r.right, b: r.bottom, w: r.right - r.left, h: r.bottom - r.top});
  const box = r => `${Math.round(r.l)},${Math.round(r.t)} ${Math.round(r.w * 10) / 10}x${Math.round(r.h * 10) / 10}`;
  const meet = (a, b) => R({left: Math.max(a.l, b.l), top: Math.max(a.t, b.t), right: Math.min(a.r, b.r), bottom: Math.min(a.b, b.b)});
  const shown = e => {
    if (!e.checkVisibility ? style(e).visibility === "hidden" : !e.checkVisibility({visibilityProperty: true, contentVisibilityAuto: true})) return false;
    let o = 1; for (let a = e; a && a.nodeType === 1; a = a.parentElement) { o *= +style(a).opacity; if (o < .1) return false; }
    return true;
  };
  const clips = (e, ax) => /(auto|scroll|hidden|clip)/.test(style(e)["overflow" + ax]);
  const scrolls = (e, ax) => /(auto|scroll)/.test(style(e)["overflow" + ax]);
  // the part of a box that its scrolling and clipping ancestors let through, and whether one of them scrolls
  const seen = (e, r0, self) => {
    let r = {...r0}, sx = false, sy = false, fixed = style(e).position === "fixed";
    for (let a = self ? e : e.parentElement; a && a !== document.documentElement && !(fixed && a !== e); a = a.parentElement) {
      if (clips(a, "X") || clips(a, "Y")) {
        const b = R(a.getBoundingClientRect());
        if (clips(a, "X")) { r.l = Math.max(r.l, b.l); r.r = Math.min(r.r, b.r); if (scrolls(a, "X")) sx = true; }
        if (clips(a, "Y")) { r.t = Math.max(r.t, b.t); r.b = Math.min(r.b, b.b); if (scrolls(a, "Y") && a.scrollHeight > a.clientHeight) sy = true; }
      }
      if (style(a).position === "fixed") break;
    }
    r = meet(r, {l: 0, t: 0, r: W, b: H});
    return {r, sx, sy};
  };
  // under 980 px the side panel and the preview slide over the chat, as a dialog does: what is behind them is meant to be
  const sheet = e => { const p = e.closest?.(".panel, .pvp"); return p && style(p).position === "fixed" ? p : null; };
  const layerOf = e => e.closest?.(LAYERS) || sheet(e);
  const layers = [...document.querySelectorAll(LAYERS + ", .panel, .pvp")].filter(e => shown(e) && layerOf(e) === e);
  const inert = e => !!e.closest("[inert]");
  const at = (x, y) => document.elementFromPoint(Math.min(W - 1, Math.max(0, x)), Math.min(H - 1, Math.max(0, y)));
  const opaque = e => { const s = style(e); const m = /rgba?\(([^)]+)\)/.exec(s.backgroundColor); const p = m ? m[1].split(",").map(Number) : [0, 0, 0, 0]; return (p.length < 4 || p[3] > .5) || s.backgroundImage !== "none" || s.backdropFilter !== "none" && !!s.backdropFilter; };

  // ---- the controls
  const SEL = "button, a[href], input:not([type=hidden]), select, textarea, summary, .switch, [role=button], [role=tab], [role=menuitem], [role=menuitemcheckbox], [role=option], [role=switch], [role=separator][tabindex], [data-nav], li[tabindex], [contenteditable=true]";
  const ctl = [];
  for (const e of document.querySelectorAll(SEL)) {
    if (!shown(e) || inert(e)) continue;
    const full = R(e.getBoundingClientRect()); if (full.w < 2 || full.h < 2) continue;
    if (e.closest(".xterm") || style(e).pointerEvents === "none") continue;
    if (e.classList.contains("sr") || full.w <= 3 && full.h <= 3) continue;
    const v = seen(e, full);
    if (v.r.w < 2 || v.r.h < 2) continue;
    ctl.push({e, full, r: v.r, sx: v.sx, sy: v.sy, layer: layerOf(e), cut: v.r.w < full.w - 1 || v.r.h < full.h - 1});
  }
  const top = c => !layers.length || (() => { const h = at((c.r.l + c.r.r) / 2, (c.r.t + c.r.b) / 2); return !h || layerOf(h) === c.layer; })();
  const live = ctl.filter(top);
  const inside = (a, b) => a.l >= b.l - 1 && a.r <= b.r + 1 && a.t >= b.t - 1 && a.b <= b.b + 1;
  // a row that sticks to the end of a scrolling box (a dialog's buttons): what is behind it scrolls into view
  const stuck = (h, e) => { for (let a = h; a && a !== document.body; a = a.parentElement) if (style(a).position === "sticky") return a.parentElement.contains(e) && !a.contains(e) && opaque(a); return false; };
  // (a) two controls over each other
  for (let i = 0; i < live.length; i++) for (let j = i + 1; j < live.length; j++) {
    const a = live[i], b = live[j];
    if (a.layer !== b.layer || a.e.contains(b.e) || b.e.contains(a.e)) continue;
    if (a.sy && stuck(b.e, a.e) || b.sy && stuck(a.e, b.e)) continue;
    const m = meet(a.r, b.r);
    if (m.w <= 2 || m.h <= 2 || inside(a.r, b.r) || inside(b.r, a.r)) continue;
    if (a.e.closest("label")?.contains(b.e) || b.e.closest("label")?.contains(a.e)) continue;
    out.push({rule: "a overlap", sel: `${name(a.e)} | ${name(b.e)}`, msg: `"${words(a.e)}" [${box(a.r)}] and "${words(b.e)}" [${box(b.r)}] overlap by ${Math.round(m.w)}x${Math.round(m.h)}`});
  }
  // (b) a control with something else on top of it
  for (const c of live) {
    for (const f of [.5, .25, .75]) {
      const x = c.r.l + c.r.w * f, y = (c.r.t + c.r.b) / 2, h = at(x, y);
      if (!h || h === c.e || c.e.contains(h) || h.contains(c.e)) continue;
      const lb = h.closest("label"); if (lb && lb.contains(c.e) || c.e.closest("label")?.contains(h)) continue;
      if (layerOf(h) !== c.layer && layerOf(h) && !layerOf(h).matches(".toasts")) continue;
      if (c.sy && stuck(h, c.e)) continue;
      if (h.matches(SEL) && c.r.w > 80 && h.closest(SEL) !== c.e && inside(R(h.getBoundingClientRect()), c.r) && f !== .5) continue;     // a small button inside a wide row
      out.push({rule: "b covered", sel: `${name(c.e)} < ${name(h)}`, msg: `"${words(c.e)}" [${box(c.r)}] is covered at ${f * 100}% by ${name(h)} [${box(R(h.getBoundingClientRect()))}]`});
      break;
    }
  }
  // (f) small targets: what a click reaches, so an enlarged hit area counts
  for (const c of live) {
    if (c.cut) continue;
    const e = c.e, s = style(e); let {w, h} = c.full;
    if (s.display === "inline" && [...e.parentElement.childNodes].some(n => n.nodeType === 3 && n.nodeValue.trim())) continue;      // a link in a sentence
    const lb = e.closest("label"); if (lb && lb !== e) { const r = lb.getBoundingClientRect(); w = Math.max(w, r.width); h = Math.max(h, r.height); }
    if (w >= 23.5 && h >= 23.5) continue;
    const cx = (c.full.l + c.full.r) / 2, cy = (c.full.t + c.full.b) / 2, mine = (x, y) => { const q = at(x, y); return q && (q === e || e.contains(q) || lb && lb.contains(q) || layerOf(q) && layerOf(q) !== c.layer); };      // under the edge of an open menu is not small
    if ((w >= 23.5 || mine(cx - 11.5, cy) && mine(cx + 11.5, cy)) && (h >= 23.5 || mine(cx, cy - 11.5) && mine(cx, cy + 11.5))) continue;
    out.push({rule: "f small", sel: name(e), msg: `"${words(e)}" is ${Math.round(w * 10) / 10}x${Math.round(h * 10) / 10} [${box(c.full)}]`});
  }

  // ---- the text
  const texts = [], tw = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const range = document.createRange();
  for (let n = tw.nextNode(); n; n = tw.nextNode()) {
    if (!n.nodeValue.trim()) continue;
    const p = n.parentElement;
    if (!p || /^(SCRIPT|STYLE|NOSCRIPT|OPTION|TITLE)$/.test(p.tagName) || p.closest("svg, .xterm, .sr, [inert]") || !shown(p)) continue;
    range.selectNodeContents(n);
    const rs = [...range.getClientRects()].filter(r => r.width > 1 && r.height > 1); if (!rs.length) continue;
    if (rs.some(r => r.bottom > 0 && r.top < H)) texts.push({n, p, rs: rs.map(R), layer: layerOf(p)});
  }
  const line = r => { const k = r.h * .18; return {l: r.l, r: r.r, t: r.t + k, b: r.b - k, w: r.w, h: r.h - 2 * k}; };      // a font's box is taller than its letters
  const snip = t => t.n.nodeValue.replace(/\s+/g, " ").trim().slice(0, 32);
  // (d) text cut off with no ellipsis
  for (const t of texts) {
    if (t.p.closest("textarea, input, .mem-virt")) continue;
    for (const r of t.rs) {
      let done = false;
      for (let a = t.p; a && a !== document.body && !done; a = a.parentElement) {
        const s = style(a), b = R(a.getBoundingClientRect());
        const hx = /(hidden|clip)/.test(s.overflowX), hy = /(hidden|clip)/.test(s.overflowY);
        if (scrolls(a, "X") || scrolls(a, "Y")) break;
        const room = Math.min(r.r, b.r) - Math.max(r.l, b.l);      // squeezed: nothing of the name is left to read
        if (hx && s.textOverflow === "ellipsis" && b.w > 4 && r.w > 44 && room < 40 && room < r.w * .6) { out.push({rule: "d cut", sel: name(t.p), msg: `"${snip(t)}" has ${Math.round(room)} px of the ${Math.round(r.w)} it needs in ${name(a)} [${box(b)}]`}); done = true; break; }
        if (s.textOverflow === "ellipsis" && hx && !/flex|grid/.test(s.display) || +s.webkitLineClamp > 0) break;      // a flex box draws no "..." for its own text
        if (hx && s.maskImage === "none" && s.webkitMaskImage !== undefined && b.w > 4 && (r.r > b.r + 2 && r.l < b.r - 2 || r.l < b.l - 2 && r.r > b.l + 2)) { out.push({rule: "d cut", sel: name(t.p), msg: `"${snip(t)}" [${box(r)}] is cut sideways by ${name(a)} [${box(b)}]`}); done = true; }
        const q = line(r);
        if (!done && hy && b.h > 4 && (q.b > b.b + 1 && q.t < b.b - 1 || q.t < b.t - 1 && q.b > b.t + 1)) { out.push({rule: "d cut", sel: name(t.p), msg: `"${snip(t)}" [${box(r)}] is cut in height by ${name(a)} [${box(b)}]`}); done = true; }
        if (s.position === "fixed") break;
      }
      if (done) break;
    }
  }
  for (const c of live) {      // a value or hint longer than its box
    const e = c.e; if (!e.matches("input:not([type=checkbox]):not([type=radio]):not([type=range]):not([type=file]), select")) continue;
    if (e.tagName === "INPUT" && !e.value && e.placeholder && style(e).textOverflow !== "ellipsis") {
      const s = style(e), cv = MEASURE_CV.getContext("2d"); cv.font = `${s.fontWeight} ${s.fontSize} ${s.fontFamily}`;
      const need = cv.measureText(e.placeholder).width, room = e.clientWidth - parseFloat(s.paddingLeft) - parseFloat(s.paddingRight);
      if (need > room + 2) out.push({rule: "d cut", sel: name(e), msg: `the hint "${e.placeholder.slice(0, 40)}" needs ${Math.round(need)} px and has ${Math.round(room)} [${box(c.full)}]`});
    }
  }
  // (c) text over text
  const lines = [];
  for (const t of texts) for (const r of t.rs) {
    const v = seen(t.p, r, true).r; if (v.w < 3 || v.h < 3) continue;
    let q = line(r); q = meet(q, v); if (q.w < 3 || q.h < 3) continue;
    const h = at((q.l + q.r) / 2, (q.t + q.b) / 2);
    const under = h && !(h === t.p || t.p.contains(h) || h.contains(t.p));
    lines.push({t, r: q, h: under ? h : null});
  }
  lines.sort((a, b) => a.r.t - b.r.t);
  const hidden = (x, y) => {      // x lies under y's opaque surface: that is a layer, not a collision
    for (let a = y.t.p; a && !a.contains(x.t.p); a = a.parentElement) if (opaque(a)) return true;
    return false;
  };
  for (let i = 0; i < lines.length; i++) for (let j = i + 1; j < lines.length && lines[j].r.t < lines[i].r.b; j++) {
    const a = lines[i], b = lines[j]; if (a.t === b.t || a.t.layer !== b.t.layer) continue;
    const m = meet(a.r, b.r); if (m.w <= 2 || m.h <= 2) continue;
    if (hidden(a, b) || hidden(b, a)) continue;
    out.push({rule: "c text", sel: `${name(a.t.p)} | ${name(b.t.p)}`, msg: `"${snip(a.t)}" [${box(a.r)}] and "${snip(b.t)}" [${box(b.r)}] overlap by ${Math.round(m.w)}x${Math.round(m.h)}`});
  }
  // (e) outside the window, or outside the card it belongs to
  const skin = e => { const s = style(e); const edge = ["Top", "Right", "Bottom", "Left"].filter(k => parseFloat(s[`border${k}Width`]) > 0 && !/rgba\([^)]*, 0\)|transparent/.test(s[`border${k}Color`]) && s[`border${k}Style`] !== "none").length === 4; return edge || opaque(e) || s.boxShadow !== "none"; };
  const outside = (e, r, what) => {
    let sx = false, sy = false, r1 = r, card = null;
    if (layers.length) { const h = at((r.l + r.r) / 2, (r.t + r.b) / 2); if (h && layerOf(h) !== layerOf(e) && inWin(r)) return; }
    for (let a = e.nodeType === 1 && what === "text" ? e : e.parentElement; a && a !== document.body; a = a.parentElement) {
      if (clips(a, "X") && !scrolls(a, "X") || clips(a, "Y") && !scrolls(a, "Y")) return;      // cut, not sticking out: rule d has it
      if (scrolls(a, "X")) sx = true; if (scrolls(a, "Y")) sy = true;
      const b = R(a.getBoundingClientRect());
      if (!card && b.w > 3 && b.h > 3 && skin(a) && style(a).display !== "inline") {
        card = a;
        const px = Math.max(b.l - r1.l, r1.r - b.r), py = Math.max(b.t - r1.t, r1.b - b.b);
        if (!sx && px > 1.5 || !sy && py > (what === "text" ? r.h * .2 + 1 : 1.5)) return {a, b};
      }
      if (sx || sy) break;
      if (style(a).position === "fixed") break;
    }
    if (!sx && (r.l < -1 || r.r > W + 1) || !sy && (r.t < -1 || r.b > H + 1)) return {a: null, b: {l: 0, t: 0, r: W, b: H, w: W, h: H}};
  };
  const inWin = r => r.r > 0 && r.l < W && r.b > 0 && r.t < H;
  const said = new Set();
  const tell = (e, r, w, label) => { const o = outside(e, r, w); if (!o) return; const k = name(e) + (o.a ? name(o.a) : ""); if (said.has(k)) return; said.add(k); out.push({rule: "e outside", sel: `${name(e)} > ${o.a ? name(o.a) : "window"}`, msg: `${label} [${box(r)}] sticks out of ${o.a ? name(o.a) : "the window"} [${box(o.b)}]`}); };
  for (const e of document.querySelectorAll(SEL)) { if (!shown(e) || inert(e) || e.classList.contains("sr") || e.closest(".xterm, .sr, .side")  && document.querySelector("#app.noside, #app.autoside, #app:not(.sideopen)") && innerWidth <= 900 && e.closest(".side")) continue; const r = R(e.getBoundingClientRect()); if (r.w < 3 || r.h < 3) continue; if (e.closest("label") && e.matches("input[type=checkbox], input[type=radio]") && +style(e).opacity < .1) continue; tell(e, r, "control", `"${words(e)}"`); }
  for (const t of texts) { if (t.p.closest("textarea")) continue; if (t.p.closest(".side") && !inWin(t.rs[0])) continue; for (const r of t.rs) tell(t.p, r, "text", `text "${snip(t)}"`); }
  for (const e of layers) for (const c of e.matches(".scrim, .onb") ? e.children : [e]) { const r = R(c.getBoundingClientRect()); if (r.w > 3 && !scrolls(e, "Y") && (r.l < -1 || r.t < -1 || r.r > W + 1 || r.b > H + 1)) out.push({rule: "e outside", sel: `${name(c)} > window`, msg: `[${box(r)}] sticks out of the window ${W}x${H}`}); }

  // (g) neighbours in a row that miss each other by a little
  const cv = MEASURE_CV.getContext("2d");
  const base = (n, p) => { range.selectNodeContents(n); const r = range.getClientRects()[0]; if (!r) return null; const s = style(p); cv.font = `${s.fontStyle} ${s.fontWeight} ${s.fontSize} ${s.fontFamily}`; const m = cv.measureText("x"); return r.top + (r.height - (m.fontBoundingBoxAscent + m.fontBoundingBoxDescent)) / 2 + m.fontBoundingBoxAscent; };
  const firstText = e => { const w = document.createTreeWalker(e, NodeFilter.SHOW_TEXT); for (let n = w.nextNode(); n; n = w.nextNode()) if (n.nodeValue.trim() && shown(n.parentElement) && !n.parentElement.closest(".sr")) return n; return null; };
  // what the eye sees of a neighbour: the box if it has a border or a surface, else the picture and the words in it
  const tint = e => { const s = style(e), m = /rgba?\(([^)]+)\)|color\(.*\/ ([\d.]+)\)/.exec(s.backgroundColor), a = !m ? /^(color|oklab|oklch)/.test(s.backgroundColor) ? 1 : 0 : m[1] ? +(m[1].split(",")[3] ?? 1) : +m[2]; return a > .03 || skin(e); };
  const ink = e => {
    const full = R(e.getBoundingClientRect()); if (tint(e) || /^(IMG|SVG|INPUT|SELECT|TEXTAREA|VIDEO|CANVAS)$/i.test(e.tagName)) return full;
    const rs = [];
    for (const x of e.querySelectorAll("*")) { if (!shown(x) || x.closest(".sr") || style(x).position === "absolute") continue; if (/^(IMG|svg|INPUT|SELECT|TEXTAREA)$/.test(x.tagName) || !x.closest("svg") && tint(x)) rs.push(x.getBoundingClientRect()); }
    const w = document.createTreeWalker(e, NodeFilter.SHOW_TEXT); for (let n = w.nextNode(); n; n = w.nextNode()) if (n.nodeValue.trim() && shown(n.parentElement) && !n.parentElement.closest(".sr, svg")) { range.selectNodeContents(n); rs.push(...range.getClientRects()); }
    const ok = rs.filter(r => r.width > 1 && r.height > 1); if (!ok.length) return {...full, w: 0};
    return R({left: Math.min(...ok.map(r => r.left)), top: Math.min(...ok.map(r => r.top)), right: Math.max(...ok.map(r => r.right)), bottom: Math.max(...ok.map(r => r.bottom))});
  };
  for (const f of document.querySelectorAll("body *")) {
    const s = style(f); if (!/flex|grid/.test(s.display) || /column/.test(s.flexDirection) && /flex/.test(s.display) || !shown(f) || f.closest(".xterm, [inert]")) continue;
    const fr = R(f.getBoundingClientRect()); if (fr.w < 4 || fr.b < 0 || fr.t > H) continue;
    if (layers.length) { const h = at((fr.l + fr.r) / 2, (fr.t + fr.b) / 2); if (h && layerOf(h) !== layerOf(f)) continue; }      // under a dialog
    const kids = [];
    for (const n of f.childNodes) {
      if (n.nodeType === 3) { if (!n.nodeValue.trim()) continue; range.selectNodeContents(n); const r = range.getClientRects(); if (r.length === 1) kids.push({n, r: R(r[0]), b: base(n, f), text: true}); continue; }
      if (n.nodeType !== 1 || !shown(n) || /absolute|fixed|sticky/.test(style(n).position)) continue;
      const r = ink(n); if (r.w < 3 || r.h < 3) continue;
      const t = firstText(n); kids.push({n, r, full: R(n.getBoundingClientRect()), b: t ? base(t, t.parentElement) : null});
    }
    kids.sort((a, b) => a.r.l - b.r.l);
    for (let i = 0; i + 1 < kids.length; i++) {
      const a = kids[i], b = kids[i + 1];
      if (Math.min(a.r.b, b.r.b) - Math.max(a.r.t, b.r.t) < Math.min(a.r.h, b.r.h) * .5) continue;      // not on one line
      if (Math.min(a.r.r, b.r.r) - Math.max(a.r.l, b.r.l) > 2) continue;                                 // one above the other
      const d = [a.r.t - b.r.t, (a.r.t + a.r.b - b.r.t - b.r.b) / 2, a.r.b - b.r.b]; if (a.b != null && b.b != null) d.push(a.b - b.b);
      if (a.full && b.full && a.r.h > 40 && b.r.h > 40) d.push(a.full.t - b.full.t, (a.full.t + a.full.b - b.full.t - b.full.b) / 2, a.full.b - b.full.b);      // two blocks, not two words
      // an icon beside the first line of a taller text block: centred on that line is aligned
      const near = (x, y) => { if (x.b == null && y.b != null) { const t = y.text ? y.n : firstText(y.n); range.selectNodeContents(t); const q = range.getClientRects()[0]; if (q) d.push((x.r.t + x.r.b - q.top - q.bottom) / 2); } }; near(a, b); near(b, a);
      const m = Math.min(...d.map(Math.abs));
      if (m > 1.3 && m <= 8) { const nm = x => x.text ? `text "${x.n.nodeValue.trim().slice(0, 20)}"` : name(x.n); out.push({rule: "g misaligned", sel: `${nm(a)} | ${nm(b)}`, msg: `in ${name(f)}: ${nm(a)} [${box(a.r)}] and ${nm(b)} [${box(b.r)}] miss by ${Math.round(m * 10) / 10} px`}); }
    }
  }
  return out;
};

/* ---------- the states ---------- */
const ID = {rich: "20261220-100000-0001", failed: "20261220-100000-0002", code: "20261220-100000-0003", word: "20261220-100000-0004", long: "20261202-153914-0128"};
const wait = (p, ms) => p.waitForTimeout(ms);
const api = (p, a, c) => p.evaluate(([x, y]) => y ? post(x, y) : window.api(x), [a, c]).catch(() => p.evaluate(([x, y]) => y ? post(x, y) : api(x), [a, c]));
const reset = p => p.evaluate(() => { closePop(); closeCtx(); closeSearch(); document.querySelectorAll(".scrim, #pop, #ctx, .toast, .prcard, #tip").forEach(x => x.remove()); const o = document.querySelector("#onb"); if (o) o.remove(); const u = document.querySelector("#updBar"); if (u) u.hidden = true; if (window.PVX && PVX.open) closePreview(true); });
const chat = async (p, id, panel = "") => {
  await p.evaluate(([i, k]) => { const t = S.threads.find(x => x.id === i); const m = t && isCodeThread(t) ? "code" : "chat"; if (S.mode !== m) { S.mode = m; syncMode(); } openThread(i); if (S.panel && !k) togglePanel(S.panel, false); }, [id, panel]);
  await p.waitForSelector("#conv .msg-user", {timeout: 15000}); await wait(p, 700);
  if (panel) { await p.evaluate(k => togglePanel(k, true), panel); await wait(p, 900); }
};
const home = p => p.evaluate(() => { if (S.panel) togglePanel(S.panel, false); if (S.mode !== "chat") { S.mode = "chat"; syncMode(); } newThread(); });
const page = async (p, n) => { await p.evaluate(k => { if (S.mode !== "chat") { S.mode = "chat"; syncMode(); } goPage(k); }, n); await wait(p, 900); };
const click = (p, sel, o = {}) => p.locator(sel).first().click({timeout: 4000, ...o});
const hover = (p, sel) => p.locator(sel).first().hover({timeout: 4000});
const showSide = async p => { if (await p.evaluate(() => !document.querySelector("#side").getBoundingClientRect().width || document.querySelector("#app").matches(".noside, .autoside"))) { await click(p, "#showSide"); await wait(p, 400); } };
const sub = async (p, label) => { await p.locator("#ctx .mi, #ctx [role=menuitem]").filter({hasText: label}).first().click({timeout: 4000}); await wait(p, 250); };
const settle = async p => { for (let i = 0; i < 20 && await p.evaluate(() => /(^|\n)\s*Loading(\.\.\.|…)\s*(\n|$)/.test(document.body.innerText)); i++) await wait(p, 400); };
const inject = (p, evs) => p.evaluate(l => { for (const e of l) applyEv(e); scrollConv(S.cur, true); }, evs);

async function states(p) {
  const s = [], add = (name, fn) => s.push([name, fn]);
  add("new chat", home);
  add("new chat, first cards all shown", async p => { await home(p); await p.evaluate(() => { localStorage.removeItem("mp_cards_off"); renderHero(); }); });
  add("sidebar open", async p => { await home(p); await showSide(p); });
  add("sidebar row, pointer on it", async p => { await home(p); await showSide(p); await hover(p, "#sideList .th[data-id]"); });
  add("sidebar project row, pointer on it", async p => { await home(p); await showSide(p); await hover(p, "#sideList .th.pr"); });
  add("sidebar project opened", async p => { await home(p); await showSide(p); await p.evaluate(() => { S.pjOpen = new Set(S.pj.map(x => x.id)); renderSide(); }); });
  add("sidebar row being renamed", async p => { await home(p); await showSide(p); await p.evaluate(i => startRename(i), ID.rich); });
  add("sidebar row menu", async p => { await home(p); await showSide(p); await hover(p, "#sideList .th[data-id]"); await click(p, "#sideList .th[data-id] .more"); });
  add("sidebar project menu", async p => { await home(p); await showSide(p); await hover(p, "#sideList .th.pr"); await click(p, "#sideList .th.pr .more"); });
  add("sidebar More menu", async p => { await home(p); await showSide(p); await click(p, '[data-nv="more"]'); });
  add("sidebar apps menu", async p => { await home(p); await showSide(p); await click(p, "#footBtn"); });
  add("sidebar scrolled", async p => { await home(p); await showSide(p); await p.evaluate(() => { const e = [...document.querySelectorAll("#side *")].find(x => /(auto|scroll)/.test(getComputedStyle(x).overflowY) && x.scrollHeight > x.clientHeight); if (e) e.scrollTop = 420; }); });
  add("update bar", async p => { await home(p); await showSide(p); await p.evaluate(() => { const b = document.querySelector("#updBar"); b.hidden = false; b.innerHTML = b.innerHTML || "<span>Restart to update</span>"; }); });
  add("composer with a long draft", async p => { await home(p); await p.fill("#input", "A longer message that needs more than one line. ".repeat(12)); });
  add("composer with files", async p => { await home(p); await p.fill("#input", ""); await p.setInputFiles("#fileIn", [1, 2, 3, 4, 5].map(i => ({name: i === 2 ? "supplier_price_comparison_2026_q3_final_reviewed_by_finance_v12.xlsx" : `Report ${i}.pdf`, mimeType: "application/octet-stream", buffer: Buffer.from("x".repeat(4000))}))); await wait(p, 900); });
  add("attach menu", async p => { await p.evaluate(() => { S.attachments = []; renderAttach(); }); await home(p); await click(p, "#attBtn"); });
  add("style menu", async p => { await home(p); await p.evaluate(() => styleMenu(document.querySelector("#attBtn"))); });
  add("model menu", async p => { await home(p); await click(p, "#mPill"); });
  add("model list", async p => { await home(p); await p.evaluate(() => modelPop(document.querySelector("#mPill"))); await wait(p, 500); });
  add("model menu, access", async p => { await home(p); await click(p, "#mPill"); await sub(p, "Access"); });
  add("model menu, advanced", async p => { await home(p); await click(p, "#mPill"); await sub(p, "Advanced"); });
  for (const k of ["style", "memory", "privacy", "skills", "plugins"]) add(`attach menu, ${k}`, async p => { await home(p); await click(p, "#attBtn"); await sub(p, await p.evaluate(x => T("composer." + x), k)); });
  add("access menu", async p => { await chat(p, ID.failed); await click(p, "#aPill"); });
  add("project picker", async p => { await home(p); await p.evaluate(() => { projectSelector(document.querySelector("#attBtn")); }); await wait(p, 300); });
  add("slash menu", async p => { await home(p); await p.fill("#input", "/"); await wait(p, 300); });
  add("tooltip", async p => { await home(p); await p.fill("#input", ""); await hover(p, "#attBtn"); await wait(p, 900); });
  // chats
  add("chat with steps and files", p => chat(p, ID.rich));
  add("chat, top", async p => { await chat(p, ID.rich); await p.evaluate(() => { document.querySelector("#conv").scrollTop = 0; }); });
  add("chat, steps opened", async p => { await chat(p, ID.rich); await p.evaluate(() => { document.querySelectorAll("#col details").forEach(d => { d.open = true; }); document.querySelector("#conv").scrollTop = 0; }); });
  add("chat, files cards in view", async p => { await chat(p, ID.rich); await p.evaluate(() => document.querySelector(".pvcards")?.scrollIntoView({block: "center"})); await wait(p, 600); });
  add("chat, pointer on a file card", async p => { await chat(p, ID.rich); await p.evaluate(() => document.querySelector(".pvcards")?.scrollIntoView({block: "center"})); await hover(p, ".pvcard"); });
  add("chat, pointer on a message", async p => { await chat(p, ID.rich); await hover(p, ".msg-user >> nth=-1"); });
  add("chat title menu", async p => { await chat(p, ID.rich); await click(p, "#ttlChev"); });
  add("chat title menu, projects", async p => { await chat(p, ID.rich); await click(p, "#ttlChev"); await p.locator("#ctx .mi:has(.mi-s)").first().click(); });
  add("chat title being renamed", async p => { await chat(p, ID.rich); await p.evaluate(() => renameTop()); });
  add("chat computer menu", async p => { await chat(p, ID.rich); await click(p, "#devBtn"); });
  add("chat share menu", async p => { await chat(p, ID.rich); await click(p, "#shareBtn"); });
  add("chat with an error line", p => chat(p, ID.failed));
  add("long chat", p => chat(p, ID.long));
  add("long chat, jump to latest", async p => { await chat(p, ID.long); await p.evaluate(() => { const c = document.querySelector("#conv"); c.scrollTop -= 1800; }); await wait(p, 500); });
  add("chat with one long word", p => chat(p, ID.word));
  add("approval card", async p => { await chat(p, ID.failed); await inject(p, [{type: "approval", id: "a1", kind: "bash", title: "Run a command", detail: "curl -s https://example.com/prices/supplier_price_comparison_2026_q3_final_reviewed_by_finance_v12.csv -o prices.csv", scope: "commands like this one", folder_name: "chatwork"}]); });
  add("approval card for an edit", async p => { await chat(p, ID.code); await inject(p, [{type: "approval", id: "a2", kind: "edit", title: "Approve edit: src/calc.py", detail: "--- a/src/calc.py\n+++ b/src/calc.py\n@@ -1,2 +1,3 @@\n def add(a, b):\n-    return a + b\n+    \"\"\"Add two numbers, both of them, with a comment longer than the card is wide on a small window.\"\"\"\n+    return a + b\n", scope: "edits in this folder", folder_name: "en-proj"}]); });
  add("question card", async p => { await chat(p, ID.failed); await inject(p, [{type: "question", id: "q1", timeout_s: 600, questions: [{question: "Which quarter should the pack cover?", header: "Quarter", options: [{label: "Q3 2026", description: "The one the workbook has numbers for, with a longer explanation that wraps on a narrow window", recommended: true}, {label: "Q2 2026", description: "The quarter before"}]}, {question: "Who reads it?", header: "Audience", options: [{label: "The board"}, {label: "The team"}]}]}]); });
  add("sub-agents and waiting lines", async p => { await chat(p, ID.failed); await inject(p, [{type: "subagent", delegation: "d1", sid: "s1", title: "Read the annual report and list the numbers that changed", kind: "tool", tool: "read_file", text: "annual_report_2026.pdf"}, {type: "subagent", delegation: "d1", sid: "s2", title: "Compare suppliers", kind: "done", status: "completed", text: "Done"}, {type: "gate", state: "waiting"}]); });
  add("busy line", async p => { await chat(p, ID.failed); await p.evaluate(() => setWorking("Reading the workbook", 75)); });
  add("busy chat, live", async p => {
    const v = await api(p, "/api/agent", {workdir: "", harness: "meshpool-auto", kind: "cowork", mode: "auto"});
    await p.evaluate(i => { S.mode = "chat"; syncMode(); openThread(i); }, v.id); await wait(p, 800);
    await api(p, `/api/agent/${v.id}/send`, {text: "think slowly about the board pack"}); await p.waitForSelector("#conv .msg-user", {timeout: 15000}); await wait(p, 1500);
  });
  for (const t of ["session", "progress", "outputs", "browser"]) add(`chat, side panel ${t}`, p => chat(p, ID.rich, t));
  add("file preview, Word", async p => { await chat(p, ID.rich); await p.evaluate(() => openPreview(curRoot(), "Board summary Q3.docx")); await wait(p, 3500); });
  add("file preview, Excel", async p => { await chat(p, ID.rich); await p.evaluate(() => openPreview(curRoot(), "supplier_price_comparison_2026_q3_final_reviewed_by_finance_v12.xlsx")); await wait(p, 2500); });
  add("file preview, PowerPoint", async p => { await chat(p, ID.rich); await p.evaluate(() => openPreview(curRoot(), "Launch deck.pptx")); await wait(p, 4000); });
  add("file preview, picture", async p => { await chat(p, ID.rich); await p.evaluate(() => openPreview(curRoot(), "chart.png")); await wait(p, 900); });
  add("file preview, notes", async p => { await chat(p, ID.rich); await p.evaluate(() => openPreview(curRoot(), "Pricing notes.md")); await wait(p, 900); });
  // code
  add("code, new session", async p => { await reset(p); await p.evaluate(() => { if (S.panel) togglePanel(S.panel, false); S.mode = "code"; syncMode(); newThread(); }); await wait(p, 600); });
  add("code, sidebar", async p => { await p.evaluate(() => { S.mode = "code"; syncMode(); newThread(); }); await showSide(p); });
  add("code, sidebar group, pointer on it", async p => { await p.evaluate(() => { S.mode = "code"; syncMode(); newThread(); }); await showSide(p); await hover(p, "#sideList .cg"); });
  add("code, filter menu", async p => { await p.evaluate(() => { S.mode = "code"; syncMode(); newThread(); }); await showSide(p); await p.evaluate(() => codeFilterMenu(document.querySelector("#sideList .sec button.iconbtn, #sideList .cg, #sideList"))); });
  add("code, folder menu", async p => { await p.evaluate(() => { S.mode = "code"; syncMode(); newThread(); }); await click(p, "#envSel"); });
  add("code, repository menu", async p => { await p.evaluate(() => { S.mode = "code"; syncMode(); newThread(); }); if (await p.$("#repoSel")) await click(p, "#repoSel"); else await p.evaluate(() => repoSelector(document.querySelector("#envSel"))); await wait(p, 600); });
  add("code chat", p => chat(p, ID.code));
  add("code chat, steps opened", async p => { await chat(p, ID.code); await p.evaluate(() => document.querySelectorAll("#col details").forEach(d => { d.open = true; })); });
  for (const t of ["session", "diff", "files", "term", "git", "browser", "preview"]) add(`code chat, side panel ${t}`, async p => { await chat(p, ID.code, t); await wait(p, 900); });
  add("text editor", async p => { await chat(p, ID.code); await p.evaluate(() => { openPreview(curRoot(), "src/calc.py"); }); await wait(p, 1200); await p.evaluate(() => { const b = document.querySelector('#pv [data-edm="edit"], .pv [data-mode="edit"]'); if (b) b.click(); }); await wait(p, 600); });
  add("text editor, find", async p => { await p.keyboard.press("Control+f"); await p.evaluate(() => { try { edFindOpen(); } catch (e) { /* not open */ } }); await wait(p, 300); });
  // pages
  for (const n of ["projects", "artifacts", "scheduled", "plugins", "memory", "work"]) {
    add(`page ${n}`, p => page(p, n));
    add(`page ${n}, scrolled`, async p => { await page(p, n); await p.evaluate(() => { const c = document.querySelector("#conv"); c.scrollTop = c.scrollHeight; }); });
  }
  add("page projects, menus", async p => { await page(p, "projects"); await click(p, "#gSort"); });
  add("page projects, pointer on a card", async p => { await page(p, "projects"); await hover(p, ".gcard"); });
  add("page artifacts, pointer on a card", async p => { await page(p, "artifacts"); if (await p.$(".gcard")) await hover(p, ".gcard"); });
  add("page artifacts, search", async p => { await page(p, "artifacts"); if (await p.$("#gSearch")) await click(p, "#gSearch"); });
  add("page scheduled, templates", async p => { await page(p, "scheduled"); await click(p, '[data-gtab="templates"]'); });
  add("page scheduled, task menu", async p => { await page(p, "scheduled"); await click(p, '[data-gtab="yours"]'); await hover(p, ".gcard.task"); await click(p, "[data-tk]"); });
  for (const t of ["bundles", "connectors", "skills"]) add(`page plugins, ${t}`, async p => { await page(p, "plugins"); await click(p, `[data-gtab="${t}"]`); await wait(p, 300); });
  add("page plugins, add menu", async p => { await page(p, "plugins"); await click(p, '[data-gtab="all"]'); await click(p, "#plAdd"); });
  add("page memory, more menu", async p => { await page(p, "memory"); await click(p, "#memMore"); });
  add("page memory, pointer on a row", async p => { await page(p, "memory"); await p.evaluate(() => document.querySelector(".mem-row").scrollIntoView({block: "center"})); await hover(p, ".mem-row"); });
  add("page memory, a row being edited", async p => { await page(p, "memory"); await p.evaluate(() => { const e = document.querySelector(".mem-row [data-edit]"); e.scrollIntoView({block: "center"}); e.click(); }); await wait(p, 300); });
  const memTabs = await p.evaluate(() => { goPage("memory"); return new Promise(r => setTimeout(() => r([...document.querySelectorAll("#col [role=tab]")].map((e, i) => i)), 1200)); });
  for (const i of memTabs) add(`page memory, tab ${i + 1}`, async p => { await page(p, "memory"); await p.locator("#col [role=tab]").nth(i).click(); await wait(p, 500); });
  add("a project", async p => { await p.evaluate(() => { S.mode = "chat"; syncMode(); openProject(S.pj.find(x => x.name.startsWith("Quarterly")).id); }); await wait(p, 900); });
  add("a project, scrolled", async p => { await p.evaluate(() => openProject(S.pj.find(x => x.name.startsWith("Quarterly")).id)); await wait(p, 900); await p.evaluate(() => { const c = document.querySelector("#conv"); c.scrollTop = c.scrollHeight; }); });
  add("a project with a folder", async p => { await p.evaluate(() => openProject(S.pj.find(x => x.name.startsWith("Website")).id)); await wait(p, 900); });
  // search
  add("search", async p => { await home(p); await p.evaluate(() => openSearch()); await wait(p, 900); });
  add("search, results", async p => { await home(p); await p.evaluate(() => openSearch()); await p.fill("#srchIn", "quarterly"); await wait(p, 1200); });
  add("search, nothing found", async p => { await home(p); await p.evaluate(() => openSearch()); await p.fill("#srchIn", "zzqqxx"); await wait(p, 1000); });
  // settings: every section, at its top and at its end
  const secs = await p.evaluate(() => SECTIONS.map(x => x[0]).filter(k => k !== "scheduled"));
  for (const k of secs) {
    add(`settings ${k}`, async p => { await p.evaluate(x => openSettings(x), k); await wait(p, 900); await settle(p); });
    add(`settings ${k}, end`, async p => { await p.evaluate(x => { if (!document.querySelector(".modal")) openSettings(x); }, k); await wait(p, 300); await p.evaluate(() => { const b = document.querySelector("#mbody"); for (const e of [b, ...b.querySelectorAll("*")]) if (/(auto|scroll)/.test(getComputedStyle(e).overflowY)) e.scrollTop = e.scrollHeight; }); });
  }
  add("settings, search with no match", async p => { await p.evaluate(() => openSettings("profile")); await p.fill("#mnavq", "zzqq"); });
  add("settings, folded parts opened", async p => { await p.evaluate(() => openSettings("connectors")); await wait(p, 1500); await p.evaluate(() => document.querySelectorAll("#mbody details").forEach(d => { d.open = true; })); });
  add("connector, sign-in fields", async p => { await p.evaluate(() => openSettings("connectors")); await wait(p, 1500); await p.evaluate(() => { const b = [...document.querySelectorAll("#cnl > li button")].find(x => /connect|set up|add/i.test(x.textContent)); if (b) b.click(); }); await wait(p, 600); });
  // dialogs
  add("dialog, new task", async p => { await page(p, "scheduled"); await p.evaluate(() => { taskDialog(); }); });
  add("dialog, new task, end", async p => { await p.evaluate(() => { if (!document.querySelector(".dlg")) taskDialog(); const d = document.querySelector(".dlg"); for (const e of [d, d.parentElement, ...d.querySelectorAll("*")]) if (/(auto|scroll)/.test(getComputedStyle(e).overflowY)) e.scrollTop = e.scrollHeight; }); });
  add("dialog, edit task", async p => { await page(p, "scheduled"); await p.evaluate(() => { taskDialog({id: "x", name: "Weekly recap", prompt: "Write a recap", when: "weekly", day: "fri", time: "16:00"}); }); });
  add("dialog, new project", async p => { await page(p, "projects"); await p.evaluate(() => { newProjectFlow({stay: true}); }); await wait(p, 400); });
  add("dialog, rename", async p => { await home(p); await p.evaluate(() => { ask({title: "Rename", value: "Quarterly revenue reconciliation and supplier price comparison for the whole region", ok: "Save", required: "Give it a name."}); }); });
  add("dialog, rename, empty", async p => { await home(p); await p.evaluate(() => { ask({title: "Rename", value: "", ok: "Save", required: "Give it a name."}); document.querySelector("[data-a='1']").click(); }); });
  add("dialog, delete a chat", async p => { await home(p); await p.evaluate(i => { confirmDelete(i); }, ID.rich); });
  add("dialog, a list of files", async p => { await home(p); await p.evaluate(() => { ask({title: "Undo these changes?", text: "The files go back to how they were.", list: Array.from({length: 12}, (_, i) => i ? `File ${i}.xlsx` : "supplier_price_comparison_2026_q3_final_reviewed_by_finance_v12_and_more.xlsx"), ok: "Undo", danger: true}); }); });
  add("dialog, choose a folder", async p => { await home(p); await p.evaluate(() => { browseFolder(""); }); await wait(p, 900); });
  add("dialog, new folder", async p => { await home(p); await p.evaluate(() => { browseFolder(""); }); await wait(p, 900); await click(p, "#fbNew"); });
  add("dialog, diagnostics", async p => { await home(p); await p.evaluate(() => { showDiagnostics(); }); await wait(p, 1500); });
  add("dialog, repositories", async p => { await home(p); await p.evaluate(() => { openGithubPicker(); }); await wait(p, 900); });
  // toasts
  add("toast", async p => { await home(p); await p.evaluate(() => { toast("Saved. New chats use it."); }); });
  add("toasts, with an action and a long text", async p => { await chat(p, ID.rich); await p.evaluate(() => { toast("Moved to the project", 9000, {label: "Undo", fn() {}}); toast("Could not open supplier_price_comparison_2026_q3_final_reviewed_by_finance_v12.xlsx because another program is using it. Close it there and try again.", 9000); }); });
  add("toast over an open preview", async p => { await chat(p, ID.rich); await p.evaluate(() => { openPreview(curRoot(), "chart.png"); toast("Copied"); }); await wait(p, 700); });
  add("sidebar hidden", async p => { await chat(p, ID.rich); await p.evaluate(() => { if (!document.querySelector("#app").classList.contains("noside")) toggleSide(); }); await wait(p, 500); });
  add("sidebar hidden, new chat", async p => { await home(p); await wait(p, 300); });
  return s;
}
// the sign-in screen and the steps after it, on an app with no key
const onb = p => p.evaluate(() => { document.querySelector("#onb")?.remove(); showOnboarding(); });
const FRESH = [
  ["sign-in", async p => { await onb(p); await wait(p, 500); }],
  ["sign-in, an error", async p => { await onb(p); await p.evaluate(() => { const m = document.querySelector("#oMpMsg"); m.textContent = "meshpool could not reach the sign-in page. Check your connection, then try again."; m.className = "credit onb-status bad"; }); }],
  ["sign-in, folders step", async p => { await onb(p); await p.evaluate(() => { endOnboarding(document.querySelector("#onb"), {toFolders: true}); }); await wait(p, 900); }],
  ["sign-in, import step", async p => { await onb(p); await p.evaluate(() => { const o = document.querySelector("#onb"); o.querySelectorAll(".onb-card").forEach(c => { c.hidden = true; }); setupStep(o); }); await wait(p, 1200); }],
];

// one fault of each kind, for SELFTEST: rule -> what is wrong on a white card in the middle of the window
const FAULTS = {
  "a overlap": '<button style="position:absolute;left:20px;top:20px;width:90px;height:30px">One</button><button style="position:absolute;left:100px;top:20px;width:90px;height:30px">Two</button>',
  "b covered": '<button style="position:absolute;left:20px;top:20px;width:90px;height:30px">One</button><div style="position:absolute;left:10px;top:10px;width:120px;height:60px;background:#eee"></div>',
  "c text": '<span style="position:absolute;left:20px;top:20px">Some words here</span><span style="position:absolute;left:60px;top:22px">Other words</span>',
  "d cut": '<div style="width:60px;overflow:hidden;white-space:nowrap">A name longer than its box</div>',
  "d cut/height": '<div style="height:26px;overflow:hidden;line-height:18px;width:60px">Two lines of text in a box for one</div>',
  "e outside": '<button style="position:absolute;left:350px;top:20px;width:90px;height:30px">Out</button>',
  "f small": '<button style="position:absolute;left:20px;top:20px;width:16px;height:16px;padding:0;min-height:0">x</button>',
  "g misaligned": '<div style="display:flex;align-items:flex-start"><button style="height:36px;min-height:0">Make default</button><button style="height:26px;min-height:0;margin-top:2px;width:30px"><svg width="12" height="12"></svg></button></div>',
  "": '<div style="display:flex;align-items:center;gap:8px"><button style="height:36px">Fine</button><span>Aligned text</span></div>',
};
const selftest = async (b, base) => {
  const p = await (await b.newContext({viewport: {width: 1440, height: 900}, reducedMotion: "reduce"})).newPage(); let bad = 0;
  await p.goto(base + "/"); await p.waitForSelector("#input", {timeout: 40000}); await wait(p, 1500);
  for (const [rule, html] of Object.entries(FAULTS)) {
    await p.evaluate(h => { window.MEASURE_CV = document.createElement("canvas"); document.querySelector("#faulty")?.remove(); for (const x of document.body.children) x.style.display = "none"; const d = document.createElement("div"); d.id = "faulty"; d.style.cssText = "position:fixed;z-index:999;left:500px;top:300px;width:400px;height:200px;background:#fff;border:1px solid #888;font-size:14px;line-height:20px"; d.innerHTML = h; document.body.appendChild(d); }, html);
    const got = (await p.evaluate(MEASURE)).filter(f => /faulty/.test(f.sel + f.msg)), want = rule.split("/")[0];
    const ok = want ? got.some(f => f.rule === want) : !got.length;
    if (!ok) bad++;
    console.log(ok ? "ok  " : "FAIL", want || "a tidy card has no finding", ok && want ? "" : JSON.stringify(got));
  }
  console.log(`\n${Object.keys(FAULTS).length - bad}/${Object.keys(FAULTS).length} passed`);
  return bad;
};

(async () => {
  const b = await launch();
  if (SELFTEST) { const bad = await selftest(b, `http://127.0.0.1:${port}`); await b.close(); process.exit(bad ? 1 : 0); }
  const findings = [], allowed = [], views = new Set(), badViews = new Set(), first = new Map();
  let lang = "en";
  const audit = async (p, where, size, theme, n) => {
    await p.evaluate(() => { window.MEASURE_CV = window.MEASURE_CV || document.createElement("canvas"); });
    const view = `[${size} ${theme} ${lang}] ${where}`; views.add(view);
    const got = await p.evaluate(MEASURE);
    if (SHOTS) await p.screenshot({path: path.join(SHOTS, `${lang}-${size}-${theme}-${String(n).padStart(3, "0")}-${where.replace(/[^\w]+/g, "_")}.png`)});
    for (const f of got) {
      const ok = ALLOW.find(a => f.rule.startsWith(a.rule) && a.sel.test(f.sel) && (!a.at || a.at.test(where)));
      if (ok) { allowed.push({...f, where, why: ok.why}); continue; }
      badViews.add(view);
      const key = [size, theme, f.rule, f.sel].join("|"), old = first.get(key);
      if (old) { old.also++; continue; }
      const row = {where, size, theme, lang, ...f, also: 0}; first.set(key, row); findings.push(row);
      console.log(`FIND [${size} ${theme} ${lang}] ${where} :: ${f.rule} :: ${f.sel} :: ${f.msg}`);
    }
  };
  const run = async (base, size, theme, all, prep) => {
    const [w, h] = size.split("x").map(Number);
    const ctx = await b.newContext({viewport: {width: w, height: h}, reducedMotion: "reduce", colorScheme: theme});
    const p = await ctx.newPage(); const errs = [];
    p.on("pageerror", e => errs.push(e.message)); p.on("dialog", d => d.dismiss());
    await p.addInitScript(([t, size]) => { try { localStorage.setItem("mp_permsAsked", "1"); localStorage.setItem("mp_theme", JSON.stringify(t)); if (size) localStorage.setItem("mp_size", JSON.stringify(size)); if (!localStorage.getItem("mp_seen_audit")) { localStorage.setItem("mp_seen_audit", "1"); } } catch (e) { /* no storage */ } }, [theme, process.env.TEXT || ""]);
    await p.goto(base + "/"); await p.waitForSelector("#input, #onb", {state: "attached", timeout: 40000}); await wait(p, 2500);
    lang = await p.evaluate(() => document.documentElement.lang || "en");
    let n = 0;
    for (const [name, open] of await all(p)) {
      n++; if (ONLY && !ONLY.test(name)) continue;
      try { if (prep && !/, (end|find)$/.test(name)) { await reset(p); await p.mouse.move(w - 2, h - 2); } await open(p); } catch (e) {
        if (p.isClosed()) throw e;
        const row = {where: name, size, theme, lang, rule: "did not open", sel: name, msg: String(e.message).split("\n")[0], also: 0}; findings.push(row); badViews.add(`[${size} ${theme} ${lang}] ${name}`); views.add(`[${size} ${theme} ${lang}] ${name}`);
        console.log(`FIND [${size} ${theme} ${lang}] ${name} :: did not open :: ${row.msg}`); continue; }
      await wait(p, 350);
      await audit(p, name, size, theme, n);
      for (const m of errs.splice(0)) { const row = {where: name, size, theme, lang, rule: "page error", sel: name, msg: m, also: 0}; findings.push(row); badViews.add(`[${size} ${theme} ${lang}] ${name}`); console.log(`FIND [${size} ${theme} ${lang}] ${name} :: page error :: ${m}`); }
    }
    await ctx.close();
  };
  for (const [w, h] of SIZES) for (const theme of THEMES) {
    const size = `${w}x${h}`;
    if (freshPort && freshPort !== "0") await run(`http://127.0.0.1:${freshPort}`, size, theme, async () => FRESH, false);
    await run(`http://127.0.0.1:${port}`, size, theme, states, true);
  }
  await b.close();
  const kinds = {}; for (const f of findings) kinds[f.rule] = (kinds[f.rule] || 0) + 1;
  fs.writeFileSync(outFile, JSON.stringify({findings, kinds, allowed: allowed.length, views: [...views]}, null, 1));
  console.log("DONE", findings.length, "findings", JSON.stringify(kinds), allowed.length, "allowed");
  console.log(`\n${views.size - badViews.size}/${views.size} passed`);
  process.exit(findings.length ? 1 : 0);
})().catch(e => { console.log("CRASH", e.stack); process.exit(1); });
