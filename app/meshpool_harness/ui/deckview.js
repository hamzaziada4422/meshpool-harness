/* The deck viewer: a deck opens in the right pane as its slides, large, one under the other, to scroll through.
   Drawn inside the preview pane (preview.js: pvPages hands a deck to dvOpen), so the pane's own width handle, its remembered
   width, its Esc and its full-width overlay on a narrow window all apply. Server side: GET /api/preview (a slide's picture)
   and GET /api/deck-info (per-slide signatures, other ways to show a slide, where each figure came from: ui/deck_info.py).
   Strict CSP: no inline handlers; everything a file or a model wrote goes in with textContent. Uses app.js helpers. */
const DV = {on: false, m: null, n: 0, cur: 0, zoom: 1, info: null, sigs: [], ratio: 16 / 9, tok: 0, io: null, ro: null, rzT: 0, want: 0, moving: 0};
const DV_ZOOMS = [1, 1.25, 1.5, 2];
const DV_BUCKETS = [640, 960, 1280, 1600];           // widths the server draws a slide at: few, so each is drawn once and kept
const DV_IC = {
  up: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 15 6-6 6 6"/></svg>`,
  down: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>`,
  plus: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>`,
  minus: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14"/></svg>`,
  src: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 4h10l4 4v12H5z"/><path d="M14 4v5h5M8 13h8M8 17h5"/></svg>`,
  alt: `<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="8" height="7" rx="1.5"/><rect x="13" y="13" width="8" height="7" rx="1.5"/><path d="M14 7h7M3 17h7"/></svg>`,
  pen: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16z"/><path d="m13.5 6.5 4 4"/></svg>`,
  web: `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/></svg>`,
  file: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4"/></svg>`,
  calc: `<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="3" width="14" height="18" rx="2"/><path d="M8 7h8M8 12h2M12 12h2M16 12h0M8 16h2M12 16h2"/></svg>`,
};
const dvReduced = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const dvEl = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const dvBtn = (cls, label, icon, text) => {
  const b = dvEl("button", cls); b.type = "button"; if (label) b.setAttribute("aria-label", label);
  if (icon) b.insertAdjacentHTML("beforeend", icon); if (text) b.appendChild(dvEl("span", "", text)); return b;
};

function dvFree() {
  DV.tok++; DV.on = false; DV.m = null; DV.info = null; DV.sigs = [];
  DV.io?.disconnect(); DV.io = null; DV.ro?.disconnect(); DV.ro = null; clearTimeout(DV.rzT); clearTimeout(DV.clickT); clearTimeout(DV.moving);
  $("#pvp")?.classList.remove("dv-on");
}

// The width a slide's picture is asked for: the frame's width times the screen's density, rounded up to a width the server
// keeps (so a sharp screen gets a sharp slide and the same picture is not drawn twice at 1,001 sizes).
function dvWidth(frame, dense) {
  const px = Math.max(1, frame.clientWidth) * Math.min(2, devicePixelRatio || 1) * (dense ? 1 : 1);
  return DV_BUCKETS.find(b => b >= px) || DV_BUCKETS[DV_BUCKETS.length - 1];
}
const dvSig = i => DV.sigs[i] || String(DV.m?.mtime || 0);
function dvLoad(sec, force) {
  const img = $("img.dv-img", sec), fr = $(".dv-fr", sec), i = +sec.dataset.i; if (!img || !DV.m) return;
  const w = dvWidth(fr), v = dvSig(i);
  if (!force && img.dataset.w && +img.dataset.w >= w && img.dataset.v === v) return;
  const url = pvPage(PVX.root, PVX.path, i, w, v), tok = DV.tok;
  if (!img.getAttribute("src")) { img.dataset.w = w; img.dataset.v = v; img.src = url; return; }      // first drawing: the lazy image waits for the screen
  const pre = new Image();                                                    // a better or newer picture: swapped in when it is ready, no blank between
  pre.onload = () => { if (tok !== DV.tok || !sec.isConnected) return; img.dataset.w = w; img.dataset.v = v; img.src = url; fr.classList.remove("bad"); };
  pre.onerror = () => {};
  pre.src = url;
}
function dvThumb(b, i) {
  const im = b.querySelector("img"); if (!im) return;
  im.src = pvPage(PVX.root, PVX.path, i, 200, dvSig(i));
}

// The small bar over the slides, and over the pages of a document (preview.js): the one before, which one, the next; and the zoom.
function dvHud(kind) {
  const hud = dvEl("div", "dv-hud"); hud.setAttribute("role", "group"); hud.setAttribute("aria-label", T("preview.move_zoom"));
  const prev = dvBtn("dv-hb", T("preview.prev_" + kind), DV_IC.up), next = dvBtn("dv-hb", T("preview.next_" + kind), DV_IC.down);
  const count = dvEl("span", "dv-count"); count.dir = "ltr"; count.setAttribute("aria-live", "polite");
  const out = dvBtn("dv-hb dv-zo", T("preview.zoom_out"), DV_IC.minus), into = dvBtn("dv-hb dv-zi", T("preview.zoom_in"), DV_IC.plus), fit = dvEl("button", "dv-zl"); fit.type = "button";
  fit.setAttribute("aria-label", T(kind === "slide" ? "preview.fit_slides" : "preview.fit_page"));
  for (const b of [prev, next, out, into, fit]) b.title = b.getAttribute("aria-label");
  hud.append(prev, count, next, dvEl("i", "dv-sep"), out, fit, into);
  return {hud, prev, next, count, out, into, fit};
}
function dvZoomMarks(root, z) {
  if (!root) return; root.dataset.zoom = String(z); root.style.setProperty("--z", String(z));
  $(".dv-zl", root).textContent = z === 1 ? T("preview.fit") : Math.round(z * 100) + "%";
  $(".dv-zo", root).disabled = z === DV_ZOOMS[0]; $(".dv-zi", root).disabled = z === DV_ZOOMS[DV_ZOOMS.length - 1];
}

const dvInfoUrl = fresh => `/api/deck-info?chat=${encodeURIComponent(S.cur?.id || "")}&root=${encodeURIComponent(PVX.root)}&path=${encodeURIComponent(PVX.path)}${fresh ? "&fresh=" + Date.now() : ""}`;
async function dvOpen(m) {
  const st = $("#pvStage"), el = $("#pvp"), id = PVX.id, tok = ++DV.tok;
  dvFree(); DV.tok = tok;
  // the slides' shape and their signatures first (a quick read of the file), so the boxes are the right size from the start
  const first = await Promise.race([api(dvInfoUrl()).catch(() => null), new Promise(r => setTimeout(() => r(null), 900))]);
  if (id !== PVX.id || tok !== DV.tok) return;
  DV.on = true; DV.m = m; DV.n = m.pages; DV.cur = 0; DV.sigs = (first?.sigs || []).slice(); DV.info = first;
  DV.zoom = DV_ZOOMS.includes(Number(store("dvz"))) ? Number(store("dvz")) : 1;
  el.classList.add("dv-on");
  $("#pvStrip").hidden = true;
  const name = String(PVX.path || "").split("/").pop().replace(/\.[^.]+$/, "");
  st.innerHTML = "";
  const root = dvEl("div", "dv"); root.dataset.zoom = String(DV.zoom);
  const rail = dvEl("nav", "dv-rail"); rail.setAttribute("aria-label", T("preview.slides"));
  const main = dvEl("div", "dv-main");
  const sc = dvEl("div", "dv-scroll"); sc.tabIndex = 0; sc.setAttribute("role", "region");
  sc.setAttribute("aria-label", T("preview.slides_region", {name}));
  const list = dvEl("div", "dv-list");
  const {hud, prev, next, out, into, fit} = dvHud("slide");
  sc.appendChild(list); main.append(sc, hud); root.append(rail, main); st.appendChild(root);
  prev.onclick = () => dvGo(DV.cur - 1); next.onclick = () => dvGo(DV.cur + 1);
  out.onclick = () => dvZoom(-1); into.onclick = () => dvZoom(1); fit.onclick = () => dvZoom(0);
  dvRatio(first?.ratio || 16 / 9);
  for (let i = 0; i < DV.n; i++) {
    const b = dvEl("button", "dv-rt"); b.type = "button"; b.dataset.i = i; b.setAttribute("aria-label", T("preview.go_to_slide", {n: i + 1}));
    const im = new Image(); im.alt = ""; im.loading = "lazy"; im.decoding = "async"; b.append(im, dvEl("span", "", String(i + 1)));
    b.onclick = () => dvGo(i, true); rail.appendChild(b);
    list.appendChild(dvSlide(i));
  }
  if (m.total > m.pages) list.appendChild(dvEl("p", "dv-cap", T("preview.first_slides", {n: m.pages, total: m.total})));
  dvZoomDraw();
  // the picture of each slide is asked for once the pane has its width (one frame after it is drawn), not before
  requestAnimationFrame(() => {
    if (tok !== DV.tok) return;
    $$(".dv-s", list).forEach(s => dvLoad(s)); $$(".dv-rt", rail).forEach((b, i) => dvThumb(b, i));
    DV.io = new IntersectionObserver(es => {
      if (DV.moving) return;
      const hit = es.filter(e => e.isIntersecting).map(e => +e.target.dataset.i);
      if (sc.scrollTop < 8) dvSet(0, false); else if (sc.scrollHeight - sc.scrollTop - sc.clientHeight < 8) dvSet(DV.n - 1, false); else if (hit.length) dvSet(hit[0], false);
    }, {root: sc, rootMargin: "-45% 0px -45% 0px", threshold: 0});
    $$(".dv-s", list).forEach(s => DV.io.observe(s));
    DV.ro = new ResizeObserver(() => { clearTimeout(DV.rzT); DV.rzT = setTimeout(() => { if (tok === DV.tok) $$(".dv-s", list).forEach(s => dvLoad(s)); }, 160); });
    DV.ro.observe(sc);
  });
  dvSet(0, false);
  sc.addEventListener("wheel", () => { DV.moving = 0; }, {passive: true});
  list.addEventListener("click", e => {
    const fr = e.target.closest(".dv-fr"); if (!fr || e.detail > 1) return;
    // the slide is picked at once and moves to the middle a moment later: a double-click has to land on the same slide twice
    const i = +fr.parentElement.dataset.i; DV.hit = i; dvSet(i, true); sc.focus({preventScroll: true});
    clearTimeout(DV.clickT); DV.clickT = setTimeout(() => { if (tok === DV.tok) dvGo(i); }, 260);
  });
  list.addEventListener("dblclick", e => { if (!e.target.closest(".dv-fr")) return; clearTimeout(DV.clickT); fvOpen(DV.hit); });
  dvFooters();
  if (PVX.at != null) { const a = PVX.at; PVX.at = null; requestAnimationFrame(() => { if (tok === DV.tok) dvGo(a); }); }
  if (!first) dvInfo(id, tok);                          // the read was slow: the footers come when it is done
}
function dvRatio(r) { DV.ratio = r > 0.3 && r < 4 ? r : 16 / 9; $(".dv")?.style.setProperty("--ar", String(DV.ratio)); }

function dvSlide(i) {
  const s = dvEl("section", "dv-s"); s.dataset.i = i; s.setAttribute("aria-label", T("preview.slide_of", {n: i + 1, total: DV.n}));
  const fr = dvEl("div", "dv-fr"); fr.title = T("preview.full"); fr.dataset.new = T("preview.updated");
  const img = new Image(); img.className = "dv-img"; img.loading = "lazy"; img.decoding = "async";
  img.onload = () => { fr.classList.add("ok"); fr.classList.remove("bad"); };
  img.onerror = () => { fr.classList.add("bad"); };
  const bad = dvEl("button", "dv-retry", T("preview.slide_not_drawn")); bad.type = "button";
  bad.onclick = e => { e.stopPropagation(); fr.classList.remove("bad"); dvLoad(s, true); };
  fr.append(img, bad); pvSayPage(fr, img, i, true);
  const ft = dvEl("div", "dv-ft"); ft.appendChild(dvEl("span", "dv-no", String(i + 1)));
  const sp = dvEl("span", "sp");
  const chg = dvBtn("dv-b dv-chg", T("preview.change_slide_n", {n: i + 1}), DV_IC.pen, T("preview.change_slide")); chg.dataset.a = "chg";
  ft.append(sp, chg);
  const more = dvEl("div", "dv-more"); more.hidden = true;
  s.append(fr, ft, more);
  chg.onclick = () => dvChange(i + 1);
  return s;
}

// ---- which slide is current, going to one, zoom
function dvSet(i, scrollRail) {
  if (!DV.on) return; i = Math.max(0, Math.min(DV.n - 1, i)); DV.cur = i; PVX.page = i;
  $$(".dv-s", $("#pvStage")).forEach(s => s.classList.toggle("on", +s.dataset.i === i));
  const rail = $(".dv-rail");
  $$(".dv-rt", rail).forEach(b => { const on = +b.dataset.i === i; b.classList.toggle("on", on); if (on) b.setAttribute("aria-current", "true"); else b.removeAttribute("aria-current"); });
  const on = $(`.dv-rt[data-i="${i}"]`, rail);
  if (on && rail.clientHeight) { const r = on.getBoundingClientRect(), p = rail.getBoundingClientRect(); if (r.top < p.top + 8) rail.scrollTop += r.top - p.top - 8; else if (r.bottom > p.bottom - 8) rail.scrollTop += r.bottom - p.bottom + 8; }
  const c = $(".dv-count"); if (c) c.textContent = `${i + 1} / ${DV.n}`;
  const hb = $$(".dv-hud .dv-hb");
  if (hb[0]) hb[0].disabled = i === 0; if (hb[1]) hb[1].disabled = i >= DV.n - 1;
}
function dvGo(i, focus, now) {
  if (!DV.on) return; i = Math.max(0, Math.min(DV.n - 1, i));
  const sc = $(".dv-scroll"), s = $(`.dv-s[data-i="${i}"]`); if (!sc || !s) return;
  const fr = $(".dv-fr", s), room = sc.clientHeight, h = fr.offsetHeight + $(".dv-ft", s).offsetHeight;
  const top = Math.max(0, s.offsetTop - (h < room ? (room - h) / 2 : 16));
  dvSet(i, true);
  DV.target = i; clearTimeout(DV.moving); DV.moving = setTimeout(() => { DV.moving = 0; }, dvReduced() ? 60 : 650);   // the slides passing under the middle on the way do not become the current one
  sc.scrollTo({top, behavior: now || dvReduced() ? "auto" : "smooth"});
  if (focus) { sc.focus({preventScroll: true}); }
}
function dvZoom(d) {
  const at = DV_ZOOMS.indexOf(DV.zoom), z = d === 0 ? 1 : DV_ZOOMS[Math.max(0, Math.min(DV_ZOOMS.length - 1, at + d))];
  if (z === DV.zoom) return; DV.zoom = z; store("dvz", String(z)); dvZoomDraw();
  requestAnimationFrame(() => { dvGo(DV.cur); $$(".dv-s").forEach(s => dvLoad(s)); });
}
function dvZoomDraw() { dvZoomMarks($(".dv"), DV.zoom); }
// Keys, with the pane focused: down, j, PageDown, Space = next; up, k, PageUp = previous; Home, End; + - 0 for zoom;
// Enter = this slide at full size.
// (Esc is handled for every preview, in preview.js.) Returns true when it handled the key.
function dvKey(e) {
  if (!DV.on || e.altKey || e.ctrlKey || e.metaKey || e.target.closest?.("input, textarea, select, a[href]")) return false;
  const at = DV.moving ? DV.target : DV.cur, k = pvKeyName(e), inBtn = !!e.target.closest?.("button");
  let go = null;
  if (k === "ArrowDown" || k === "j" || k === "J" || k === "PageDown" || k === "ArrowRight" || (k === " " && !inBtn && !e.shiftKey)) go = at + 1;
  else if (k === "ArrowUp" || k === "k" || k === "K" || k === "PageUp" || k === "ArrowLeft" || (k === " " && !inBtn && e.shiftKey)) go = at - 1;
  else if (k === "Home") go = 0; else if (k === "End") go = DV.n - 1;
  else if (k === "+" || k === "=") { e.preventDefault(); dvZoom(1); return true; }
  else if (k === "-" || k === "_") { e.preventDefault(); dvZoom(-1); return true; }
  else if (k === "0") { e.preventDefault(); dvZoom(0); return true; }
  else if (k === "Enter" && !inBtn) { e.preventDefault(); fvOpen(at); return true; }
  if (go == null) return false;
  e.preventDefault(); dvGo(go); return true;
}

// ---- the small bar under each slide
// The words go in the box of the chat the deck belongs to. From another page (Artifacts) that chat opens first, with the deck
// beside it; when it is gone, a new chat opens with the deck attached. No other chat's box is ever written to.
async function dvChange(n) {
  const root = PVX.root, path = PVX.path;
  if (S.view === "chat" && curRoot() === root) return dvAsk(n);
  let from = null; try { from = ((await api("/api/hub/artifacts")).artifacts || []).find(a => a.root === root && a.path === path && !S.pendingDelete?.has(a.session_id)); } catch (e) { /* asked in a new chat instead */ }
  if (!PVX.open || PVX.root !== root || PVX.path !== path) return;               // closed, or another file opened, while it was looked up
  if (from) { openThread(from.session_id); if (innerWidth > 980) openPreview(root, path, true, n - 1); return dvAsk(n); }
  let file = null;
  try { const r = await fetch(`/raw?t=${encodeURIComponent(MP.token)}&${pvQuery(root, path)}&dl=1`); if (!r.ok) throw 0; file = new File([await r.blob()], path.split("/").pop()); }
  catch (e) { return toast(T("preview.gone", {name: ltr(path.split("/").pop())})); }
  newThread(); await addAttachments([file]); dvAsk(n);
}
function dvAsk(n) {
  const inp = $("#input"); if (!inp) return;
  const had = inp.value, pre = T("preview.on_slide", {n}), rx = new RegExp("^" + T("preview.on_slide", {n: "\\d+"}));
  inp.value = !had.trim() ? pre : rx.test(had) ? had.replace(rx, pre) : had.replace(/\s+$/, "") + "\n" + pre;
  inp.dispatchEvent(new Event("input", {bubbles: true}));
  if (innerWidth <= 980) closePreview(true);         // the pane covers the whole window there: the box must be seen
  inp.focus(); try { inp.setSelectionRange(inp.value.length, inp.value.length); } catch (e) {}
  inp.scrollTop = inp.scrollHeight;
}
function dvMore(sec, kind) {
  const more = $(".dv-more", sec), cur = more.dataset.kind;
  const open = !(cur === kind && !more.hidden);
  $$(".dv-b[aria-expanded]", sec).forEach(b => b.setAttribute("aria-expanded", "false"));
  more.hidden = !open; more.dataset.kind = open ? kind : "";
  if (!open) return;
  $(`.dv-b[data-a="${kind}"]`, sec)?.setAttribute("aria-expanded", "true");
  more.textContent = "";
  const i = +sec.dataset.i + 1;
  if (kind === "alt") {
    more.appendChild(dvEl("span", "dv-ml", T("preview.other_ways")));
    const row = dvEl("div", "dv-chips");
    for (const a of ((DV.info?.alternatives || {})[String(i)] || (S.cur?.deckAlts || {})[String(PVX.path || "").split("/").pop()]?.[String(i)] || []).slice(0, 2)) {
      const b = dvEl("button", "btn dv-alt", a.label); b.type = "button"; b.title = T("preview.redo_as", {n: i, label: a.label});
      b.onclick = () => { if (typeof deckReshow010 === "function") deckReshow010(i, a.label); };
      row.appendChild(b);
    }
    more.appendChild(row); return;
  }
  const rows = DV.info?.sources?.[String(i)] || [];
  more.appendChild(dvEl("span", "dv-ml", T(rows.length === 1 ? "preview.the_figure" : "preview.the_figures")));
  const ul = dvEl("ul", "dv-src");
  for (const r of rows) {
    const li = dvEl("li"), ic = dvEl("span", "dv-si"); ic.insertAdjacentHTML("beforeend", DV_IC[r.kind === "web" ? "web" : r.kind === "calc" ? "calc" : "file"]);
    const fig = dvEl("b", "dv-fig", r.figure), txt = dvEl("span", "dv-st");
    if (r.label) txt.appendChild(dvEl("span", "dv-lab", r.label));
    const from = dvEl("span", "dv-from");
    if (r.kind === "web" && /^https?:\/\//i.test(r.url || "")) {
      const a = dvEl("a", "", r.name || r.url); a.href = r.url; a.target = "_blank"; a.rel = "noopener noreferrer"; a.title = r.url; from.appendChild(a);
      if (r.where) from.appendChild(document.createTextNode(", " + r.where));
    } else if (r.kind === "unknown") from.textContent = T("preview.not_recorded");
    else if (r.kind === "calc") from.textContent = T("preview.worked_out");
    else from.textContent = [r.name, r.where].filter(Boolean).join(", ");
    txt.appendChild(from); li.append(ic, fig, txt); ul.appendChild(li);
  }
  more.appendChild(ul);
}
function dvFooters() {
  const info = DV.info || {}, kept = (S.cur?.deckAlts || {})[String(PVX.path || "").split("/").pop()] || {};   // the chat's own copy when the server has none
  const ok = info.sources_state === "ok";
  $$(".dv-s").forEach(sec => {
    const n = +sec.dataset.i + 1, ft = $(".dv-ft", sec), chg = $(".dv-chg", ft);
    $$(".dv-b[data-a='src'], .dv-b[data-a='alt']", ft).forEach(b => b.remove());
    const rows = ok ? info.sources?.[String(n)] || [] : [], alts = ((info.alternatives || {})[String(n)] || kept[String(n)] || []).slice(0, 2);
    const mk = (kind, label, aria, icon) => { const b = dvBtn("dv-b", aria, icon, label); b.dataset.a = kind; b.title = label; b.setAttribute("aria-expanded", "false"); b.onclick = () => dvMore(sec, kind); return b; };
    if (rows.length) chg.before(mk("src", T("preview.sources"), T("preview.sources_n", {n}), DV_IC.src));
    if (alts.length) chg.before(mk("alt", T("file.other_ways_to_show_this"), T("preview.other_ways_n", {n}), DV_IC.alt));
    const more = $(".dv-more", sec); if (!more.hidden) { const k = more.dataset.kind; more.hidden = true; more.dataset.kind = ""; if ((k === "src" && rows.length) || (k === "alt" && alts.length)) dvMore(sec, k); }
  });
}
async function dvInfo(id, tok) {
  let info; try { info = await api(dvInfoUrl()); } catch (e) { return null; }
  if (id !== PVX.id || tok !== DV.tok || !DV.on) return null;
  DV.info = info; if (info.ratio && Math.abs(info.ratio - DV.ratio) > 0.01 && !$(".dv-fr.ok")) dvRatio(info.ratio);
  if ((info.sigs || []).length) DV.sigs = info.sigs;
  dvFooters(); return info;
}

// A deck that changed while it is open: only the slides that changed draw again, in the same place, and the scroll stays.
async function dvRefresh(m, id) {
  if (DV.busy) { DV.again = [m, id]; return; }                  // one refresh at a time: the latest wins
  DV.busy = true;
  try { await dvRefresh1(m, id); } finally { DV.busy = false; const a = DV.again; DV.again = null; if (a && DV.on) dvRefresh(a[0], a[1]); }
}
async function dvRefresh1(m, id) {
  const tok = DV.tok, old = DV.sigs.slice(), oldN = DV.n, was = DV.m;
  const sc = $(".dv-scroll"), top = sc ? sc.scrollTop : 0;
  DV.m = m;
  let info; try { info = await api(dvInfoUrl(true)); } catch (e) { info = null; }
  if (id !== PVX.id || tok !== DV.tok || !DV.on) return;
  DV.info = info || DV.info; DV.sigs = (info?.sigs || []).length ? info.sigs : [];
  const n = m.pages, list = $(".dv-list"), rail = $(".dv-rail");
  DV.n = n;
  for (let i = oldN; i < n; i++) {                      // slides the deck grew by
    const b = dvEl("button", "dv-rt"); b.type = "button"; b.dataset.i = i; b.setAttribute("aria-label", T("preview.go_to_slide", {n: i + 1}));
    const im = new Image(); im.alt = ""; im.loading = "lazy"; im.decoding = "async"; b.append(im, dvEl("span", "", String(i + 1))); b.onclick = () => dvGo(i, true); rail.appendChild(b);
    const s = dvSlide(i); const cap = $(".dv-cap", list); cap ? cap.before(s) : list.appendChild(s); DV.io?.observe(s);
  }
  $$(".dv-s", list).forEach(s => { if (+s.dataset.i >= n) { DV.io?.unobserve(s); s.remove(); } });
  $$(".dv-rt", rail).forEach(b => { if (+b.dataset.i >= n) b.remove(); });
  const redrawn = [];
  $$(".dv-s", list).forEach((s, i) => {
    s.setAttribute("aria-label", T("preview.slide_of", {n: i + 1, total: n})); pvSayPage($(".dv-fr", s), $("img.dv-img", s), i, true);
    const changed = i >= oldN || !old.length || !DV.sigs.length ? true : old[i] !== DV.sigs[i];
    const fresh = i >= oldN || (DV.sigs.length ? changed : was?.mtime !== m.mtime);
    if (fresh) { const fr = $(".dv-fr", s); redrawn.push(i); dvLoad(s, true); clearTimeout(fr._new); fr.classList.add("new"); fr._new = setTimeout(() => fr.classList.remove("new"), 4000); const b = $(`.dv-rt[data-i="${i}"]`, rail); if (b) dvThumb(b, i); }
    $(".dv-no", s).textContent = String(i + 1);
  });
  const cap = $(".dv-cap", list); if (cap) cap.textContent = m.total > m.pages ? T("preview.first_slides", {n: m.pages, total: m.total}) : "", cap.hidden = !(m.total > m.pages);
  if (sc) sc.scrollTop = top;
  dvSet(Math.min(DV.cur, n - 1), false); dvFooters(); dvJump(redrawn); if (FV.el) fvShow(FV.i);
}
// The place in the deck is the reader's: a change does not scroll it away. When no slide that changed is on the screen,
// one button names the first and goes there.
function dvJump(at) {
  $(".dv-jump")?.remove(); clearTimeout(DV.jumpT);
  const sc = $(".dv-scroll"), box = sc?.getBoundingClientRect(); if (!box || !at.length || at.length === DV.n) return;
  const seen = i => { const r = $(`.dv-s[data-i="${i}"] .dv-fr`)?.getBoundingClientRect(); return !!r && Math.min(r.bottom, box.bottom) - Math.max(r.top, box.top) > r.height / 2; };
  if (at.some(seen)) return;
  const b = dvEl("button", "dv-jump", at.length === 1 ? T("preview.slide_changed", {n: at[0] + 1}) : T("preview.slides_changed", {n: at.length})); b.type = "button"; b.setAttribute("role", "status");
  b.onclick = () => { b.remove(); const fr = $(`.dv-s[data-i="${at[0]}"] .dv-fr`); if (fr) { clearTimeout(fr._new); fr.classList.add("new"); fr._new = setTimeout(() => fr.classList.remove("new"), 4000); } dvGo(at[0], true); };
  $(".dv-main").appendChild(b); DV.jumpT = setTimeout(() => b.remove(), 20000);
}
