/* The quick window (G3): the app's own page at /#quick, made small. A shortcut that works in every app shows it over the
   others (ui/quick.py); replies, approvals and files are the same code as in the main window. Loaded last. The first half
   is for both windows: the shortcut's place in Settings, the card on the home page, a chat handed over by the small
   window. The second half runs only in the small one (QUICK, app.js). It is laid out by quick.css. */
"use strict";

const quickAsk = (action, more) => post("/api/quick", {action, ...more});
async function quickLoad() { try { S.quick = await api("/api/quick"); } catch (e) { S.quick = S.quick || {can: false, reason: ""}; } return S.quick; }
// The keys as this computer writes them: Ctrl+Alt+M, or ⌃⌥M on a Mac.
const quickKeys = k => ltr(isMac ? String(k).split("+").map(x => ({Ctrl: "⌃", Alt: "⌥", Shift: "⇧", Cmd: "⌘"})[x] || x).join("") : String(k).replace("Cmd", "Win"));
const quickWhy = (why, keys) => T("quick." + why, {keys: quickKeys(keys), mods: isMac ? "⌃, ⌥, ⇧, ⌘" : "Ctrl, Alt, Shift"});

/* ---------- Settings > Appearance > Keyboard shortcuts, and the sheet of Ctrl+/ ---------- */
function quickRowHTML() {
  const q = S.quick; if (!q) return `<div id="qkRow"></div>`;
  if (!q.can) return `<div id="qkRow">${setRow(T("quick.row"), T(q.reason === "linux" ? "quick.not_linux" : "quick.not_browser"), "")}</div>`;
  return `<div id="qkRow">${setRow(T("quick.row"), T("quick.row_desc"), `<span class="qkc">${q.on ? `<button class="btn" id="qkKeys" aria-label="${esc(T("quick.change") + ": " + quickKeys(q.keys))}" data-tip="${T("quick.change")}"><kbd>${esc(quickKeys(q.keys))}</kbd></button>` : ""}<label class="switch"><input type="checkbox" id="qkIn" ${q.on ? "checked" : ""} aria-label="${T("quick.row")}"><span id="qkOn"></span></label></span>`)}
    <p class="qksay" id="qkSay" role="status">${q.on && q.taken ? esc(quickWhy("taken", q.keys)) : ""}</p></div>`;
}
function quickRowBind() {
  const row = $("#qkRow"); if (!row) return;
  const draw = say => { const on = row.contains(document.activeElement) && document.activeElement.id; row.outerHTML = quickRowHTML(); quickRowBind(); if (say && $("#qkSay")) $("#qkSay").textContent = say; if (on) $("#" + on)?.focus({preventScroll: true}); };
  if (!S.quick) { quickLoad().then(() => row.isConnected && draw()); return; }
  const sw = $("#qkIn", row), key = $("#qkKeys", row);
  if (sw) sw.onchange = async () => { try { S.quick = await quickAsk("turn", {on: sw.checked}); } catch (e) { toast(e.message); } draw(); };
  if (key) key.onclick = () => quickRecord(key, async keys => {
    if (!keys) return draw();
    let r; try { r = await quickAsk("set", {keys}); } catch (e) { toast(e.message); return draw(); }
    const {error, ...st} = r; S.quick = st;
    draw(error ? quickWhy(error, keys) : "");
  });
}
// The next keys pressed, as "Ctrl+Alt+M". Esc, Tab or a click elsewhere ends it with nothing changed.
function quickRecord(btn, done) {
  if (btn.dataset.rec) return;
  btn.dataset.rec = "1"; $("kbd", btn).textContent = T("quick.press_keys"); $("#qkSay").textContent = "";
  const end = keys => { removeEventListener("keydown", down, true); removeEventListener("mousedown", out, true); removeEventListener("blur", gone); delete btn.dataset.rec; done(keys); };
  const out = e => { if (!btn.contains(e.target)) end(""); }, gone = () => end("");
  const down = e => {
    if (e.key === "Tab" && !e.ctrlKey && !e.altKey && !e.metaKey) return end("");
    e.preventDefault(); e.stopImmediatePropagation();
    if (e.key === "Escape") return end("");
    if (["Control", "Alt", "AltGraph", "Shift", "Meta", "CapsLock"].includes(e.key)) return;
    // a Mac's key is its place on the keyboard, Windows' is the letter on it: so it also works while typing Arabic
    const c = e.code || "", key = c === "Space" ? "Space" : /^F([1-9]|1[0-2])$/.test(e.key) ? e.key
      : isMac ? (/^(?:Key|Digit)(.)$/.exec(c) || [])[1] : (e.keyCode >= 48 && e.keyCode <= 57) || (e.keyCode >= 65 && e.keyCode <= 90) ? String.fromCharCode(e.keyCode) : "";
    end([e.ctrlKey && "Ctrl", e.altKey && "Alt", e.shiftKey && "Shift", e.metaKey && "Cmd", key || e.key].filter(Boolean).join("+"));
  };
  addEventListener("keydown", down, true); addEventListener("mousedown", out, true); addEventListener("blur", gone);
}

/* ---------- the home page says it once ---------- */
function quickCard() {                                   // a tip for CARDS (composer.js): the shortcut works in every app, so it is said once
  const q = S.quick, show = !!(q?.can && q.on && !q.told);
  return {id: "quick", show, title: T("quick.tip"), text: show ? q.taken ? quickWhy("taken", q.keys) : T("quick.tip_text", {keys: quickKeys(q.keys)}) : "", cta: T("quick.change"),
    fn: () => { openSettings("appearance"); $("#qkRow")?.scrollIntoView({block: "center"}); $("#qkKeys")?.focus({preventScroll: true}); }};
}
function quickTold() { if (S.quick) S.quick.told = true; quickAsk("told").catch(() => {}); }

/* ---------- a finished chat is said once ----------
   Both windows follow the list of chats and both hear that one finished or waits for an answer. Nothing is said when the
   person is looking: at the main window, or at that chat in the small one. Else one of the two says it. localStorage
   mp_front {quick, id, at} is the window with the keyboard; what was said or seen is in the shelf below, where only one
   window at a time can look and write. */
const quickEyes = () => ({quick: QUICK, id: S.cur?.id || "", at: Date.now()});
const quickHere = () => !document.hidden && document.hasFocus();
function quickFront(gone) {
  if (!QUICK && !S.quick?.can) return;
  if (quickHere() && gone !== true) return store("front", quickEyes());
  if (store("front")?.quick === QUICK) store("front", null);
}
setInterval(quickFront, 2000); addEventListener("focus", quickFront); addEventListener("blur", () => quickFront(true));
async function quickMaySay(kind, t) {
  const f = quickHere() ? quickEyes() : store("front"), seen = !!f && Date.now() - f.at < 5000 && (!f.quick || f.id === t.id);
  let first = true;
  const claim = quickShelf("readwrite", s => {
    const r = s.get("said");
    r.onsuccess = () => {
      const now = Date.now(), all = r.result || {}, k = kind + " " + t.id, was = all[k];
      first = !was || (was.updated !== t.updated && (was.quick === QUICK || now - was.at > 10000));      // each looks every 4 seconds
      if (!first) return;
      for (const x in all) if (now - all[x].at > 864e5) delete all[x];
      all[k] = {quick: QUICK, at: now, updated: t.updated}; s.put(all, "said");
    };
    return r;
  });
  await Promise.race([claim.catch(() => {}), new Promise(ok => setTimeout(ok, 1500))]);      // no shelf: said twice is better than never
  return first && !seen;
}

/* ---------- from the small window to the main one ----------
   localStorage mp_quick_open {id, text, go, files, at}: both windows are one app and share it. Files that are attached and
   not sent yet are too large for it and go through IndexedDB. */
function quickShelf(mode, fn) {
  return new Promise((ok, no) => {
    const o = indexedDB.open("mp_quick", 1); o.onupgradeneeded = () => o.result.createObjectStore("s"); o.onerror = () => no(o.error);
    o.onsuccess = () => { const db = o.result, t = db.transaction("s", mode), r = fn(t.objectStore("s")); t.oncomplete = () => { db.close(); ok(r.result); }; t.onerror = () => { db.close(); no(t.error); }; };
  });
}
const QUICK_GO = {openSettings, goPage, openSearch, openPreview, openProject};      // what the small window may ask this one to open
async function quickTake() {
  if (QUICK || !S.booted) return;
  const m = store("quick_open"); if (!m) return;
  try { localStorage.removeItem("mp_quick_open"); } catch (e) { return; }
  let files = []; if (m.files) { try { files = await quickShelf("readwrite", s => { const r = s.get("files"); s.delete("files"); return r; }) || []; } catch (e) { files = []; } }
  if (m.id) {
    closeSettings();
    if (S.mode === "code") { S.mode = "chat"; store("appmode", "chat"); syncMode(); }
    if (S.cur?.id !== m.id || S.view !== "chat") openThread(m.id);
    loadThreads().catch(() => {});
  } else if (m.text || files.length) { closeSettings(); newThread(); }
  const inp = $("#input");
  if (m.text) { inp.value = [inp.value.trim(), m.text].filter(Boolean).join("\n"); inp.dispatchEvent(new Event("input")); }
  if (files.length) { S.attachments = [...S.attachments, ...files]; renderAttach(); }
  if (m.id || m.text) inp.focus({preventScroll: true});
  const go = QUICK_GO[m.go?.[0]]; if (go) go(...m.go.slice(1));
}
addEventListener("storage", e => { if (e.key === "mp_quick_open" && e.newValue) quickTake(); });
addEventListener("focus", quickTake);

if (!QUICK) {
  quickLoad().then(() => { if (S.booted && quickCard().show && !S.cur && S.view === "chat") renderHero(); });
  // the shortcut was used meanwhile: the card has nothing left to say
  addEventListener("focus", () => { if (S.quick?.can && !S.quick.told) quickLoad().then(q => { if (q.told) $("[data-card=quick]")?.remove(); }); });
  store("ui_lang", MP_LANG);
} else quickStart();

/* ================================== the small window ================================== */
function quickStart() {
  /* The page can load again while something unsent is in it: another language, Reload. The chat, the words and what is
     attached come back. sessionStorage mp_quick_at is the open chat ("" for none); the files are in the shelf. */
  const at = sessionStorage.getItem("mp_quick_at"), fresh = sessionStorage.getItem("mp_draft_new") || "";
  let back = false, kept = Promise.resolve(true), had = false;
  const keepAt = () => { if (back) sessionStorage.setItem("mp_quick_at", S.cur?.id || ""); };
  const keepFiles = () => {
    const files = S.attachments.map(({url, ...a}) => a); if (!back || (!files.length && !had)) return;
    had = !!files.length; kept = quickShelf("readwrite", s => had ? s.put(files, "kept") : s.delete("kept")).then(() => true, () => !files.length);
  };
  window.quickBack = async () => {                       // app.js calls it once at start
    const inp = $("#input"), typed = inp.value !== fresh ? inp.value : "";       // typed while the page was starting
    if (at !== null) {
      let text = fresh;
      if (at) {
        if (typed) sessionStorage.setItem("mp_draft_new", fresh);
        text = sessionStorage.getItem("mp_draft_" + at) || "";
        if (S.threads.some(t => t.id === at) || S.threadsMore) openThread(at);       // else deleted meanwhile: its words go into a new chat
      }
      if (typed) { text = [text, typed].filter(Boolean).join("\n"); S.sendEarly = false; }      // older words came back with them: the person looks before it goes
      if (inp.value !== text) { inp.value = text; inp.dispatchEvent(new Event("input")); }
    }
    let files = []; try { files = await quickShelf("readwrite", s => at === null ? s.delete("kept") : s.get("kept")) || []; } catch (e) { /* no shelf */ }      // a new window starts clean
    back = had = true; keepAt();
    if (files.length) S.attachments = [...files, ...S.attachments];
    renderAttach();
  };
  let holds = 0;                                         // something is on its way: a message, a file being read
  const hold = fn => async function () { holds++; try { return await fn.apply(this, arguments); } finally { holds--; } };

  const main = $("#main"), bar = document.createElement("header"); bar.id = "qbar";
  bar.innerHTML = `<button class="pill" id="qNew">${ICON.plus}<span>${T("quick.new")}</span></button><span class="sp"></span>
    <button class="btn" id="qOpen" hidden>${T("quick.open")}</button><button class="iconbtn" id="qClose" aria-label="${T("quick.close")}" data-tip="${T("quick.close")}" data-kbd="Esc" data-tip-pos="below">${ICON.x}</button>`;
  main.prepend(bar); document.title = T("quick.title");
  const note = document.createElement("div"); note.id = "qNote"; note.setAttribute("role", "status"); note.hidden = true;
  $("#composer").before(note);
  const say = (text, need) => {
    note.hidden = !text; document.documentElement.toggleAttribute("data-qnote", !!text); note.innerHTML = text ? `<span>${esc(text)}</span>${need ? `<button class="btn" data-qneed="${need}">${T("quick.open_settings")}</button>` : ""}` : "";
    if (need) $("button", note).onclick = () => post("/api/permissions", {id: need}).catch(e => say(e.message));
  };
  // a window nobody sees does not listen: what was said until then is written into the box
  const deaf = () => { if (MIC.run?.state === "listening") micEnd(); else if (MIC.run?.state === "starting") micDrop(); };
  const hide = () => { quickFront(true); deaf(); return quickAsk("hide").catch(e => say(e.message)); };

  /* what the main window is for opens there, and this window goes out of the way */
  let moving = false;
  async function move(m) {
    if (moving) return; moving = true;
    try {
      if (m.take) {                                      // the chat goes with what was typed and attached
        const files = S.attachments.map(({url, ...a}) => a); m.text = $("#input").value;
        if (files.length) { await quickShelf("readwrite", s => s.put(files, "files")); m.files = files.length; }
        for (const k of [draftKey(), "mp_draft_new"]) sessionStorage.removeItem(k);
      }
      const {take, ...msg} = m; store("quick_open", {...msg, at: Date.now()});
      if (take) newThread("");
      await quickAsk("open");
    } catch (e) { say(e.message); } finally { moving = false; }
  }
  $("#qNew").onclick = () => { say(""); newThread(""); };
  $("#qClose").onclick = hide;
  $("#qOpen").onclick = () => move({id: S.cur?.id || "", take: true});
  const there = name => (...a) => { move({id: name === "openPreview" ? S.cur?.id || "" : "", go: [name, ...a.filter(x => ["string", "number", "boolean"].includes(typeof x))]}); };
  openSettings = there("openSettings"); goPage = there("goPage"); openSearch = there("openSearch"); const file = there("openPreview");
  openPreview = (root, path, quiet, at) => { if (!quiet) file(root, path, quiet, at); };      // quiet: a finished deck that would open by itself. Nobody asked for the main window: its card waits here
  openProject = there("openProject");
  // the main window asks, tells and remembers; this one would say everything a second time
  togglePanel = toggleSide = showKeys = checkUpdate = updStatus = officePairs = storageNotice = rememberWhere = setupCards = () => {};
  lastWhere = () => ({project: "", pid: ""});
  showOnboarding = () => { say(T("quick.setup_first")); };
  renderHero = () => { const col = $("#col"); if (S.cur || !col) return; col.innerHTML = `<div class="hero"><h1><img class="mlogo-mark" src="/brand/mark.png" alt="" width="28" height="28">${esc(heroTitle())}</h1></div>`; $("#homeBelow").innerHTML = ""; };

  /* a picture of the screen, the words selected in the other app: only on the click, and shown before anything is sent */
  const was = {bar: window.cbar010, bind: window.cbar010bind, render: renderBar, attach: renderAttach, stop: stopNow};
  window.cbar010 = () => `<button class="pill" id="qPic" data-tip="${T("quick.picture_tip")}" data-tip-pos="above" aria-label="${T("quick.picture_tip")}">${I('<path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3"/><circle cx="12" cy="12" r="3"/>')}<span>${T("quick.picture")}</span></button><button class="pill" id="qSel" data-tip="${T("quick.selection_tip")}" data-tip-pos="above" aria-label="${T("quick.selection_tip")}">${I('<path d="M8 4v16M5 4h6M5 20h6M14 8h6M14 12h6M14 16h4"/>')}<span>${T("quick.selection")}</span></button>` + (was.bar?.() || "");
  let taking = false;
  async function take(what) {
    if (taking) return; taking = true; say("");
    try {
      const r = await quickAsk(what);
      if (r.need) say(T("quick.need_" + r.need), r.need);
      else if (r.error) say(T("quick.failed"));
      else if (r.data) {
        const raw = atob(r.data), b = new Uint8Array(raw.length); for (let i = 0; i < raw.length; i++) b[i] = raw.charCodeAt(i);
        await addAttachments([new File([b], r.name, {type: r.mime})]);
      } else if (what === "selection") {
        if (!r.text?.trim()) say(T("quick.nothing_selected"));
        else { S.attachments.push({name: T("quick.selection_name"), pasted: true, text: r.text, quote: true}); renderAttach(); }
      }
      $("#attachRow").scrollTop = 1e6;                    // what was just taken is the one to look at
    } catch (e) { say(e.message); }
    finally { taking = false; $("#input").focus({preventScroll: true}); }
  }
  window.cbar010bind = () => { was.bind?.(); $("#qPic").onclick = () => take("picture"); $("#qSel").onclick = () => take("selection"); };
  addAttachments = hold(addAttachments);
  const send = hold(sendNow); sendNow = function () { say(""); return send.apply(this, arguments); };      // the sentence has been read: the answer needs the room
  renderBar = function () { was.render.apply(this, arguments); $("#qOpen").hidden = !S.cur; $("#stopBtn")?.removeAttribute("data-kbd"); keepAt(); };
  renderAttach = function () {
    was.attach.apply(this, arguments); keepFiles();
    const chips = $$("#attachRow .att-chip");
    S.attachments.forEach((a, i) => {
      if (a.quote) { const s = $("span", chips[i]); s.textContent = clip(a.text.trim(), 160); s.dir = "auto"; }
      const im = a.image && $("img", chips[i]); if (!im) return;
      const b = document.createElement("span"); b.className = "qpic"; b.tabIndex = 0; b.setAttribute("role", "button"); b.setAttribute("aria-label", T("quick.look")); b.dataset.tip = T("quick.look");
      im.replaceWith(b); b.append(im); b.onclick = () => quickLook(a);
      b.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); quickLook(a); } };
    });
  };

  /* Esc puts the window away, or closes what is open in it. It never stops the work: that goes on, and the Stop button is there. */
  let esc1 = false;
  stopNow = function () { if (!esc1) return was.stop.apply(this, arguments); };
  addEventListener("keydown", e => {
    if (e.key === "Escape" && !e.isComposing && e.keyCode !== 229) {
      esc1 = true; setTimeout(() => { esc1 = false; });
      if ($("#pop, #ctx, .scrim, #srch") || (e.target.id !== "input" && e.target.matches?.("input, textarea, [contenteditable=true]"))) return;
      e.preventDefault(); e.stopImmediatePropagation(); hide(); return;
    }
    // the main window's own shortcuts do nothing here; Settings opens there
    if ((isMac ? e.metaKey : e.ctrlKey) && !e.altKey && "kb/jde.".includes(e.key.toLowerCase()) && !(isMac && e.ctrlKey)) { e.preventDefault(); e.stopImmediatePropagation(); }
  }, true);

  addEventListener("focus", () => { if (document.activeElement === document.body && !$(".scrim")) $("#input").focus({preventScroll: true}); });
  $("#input").addEventListener("input", () => { if (!note.hidden && !$("button", note)) say(""); });
  // set up, another theme or another language in the main window: this one follows
  document.addEventListener("visibilitychange", async () => {
    if (document.hidden) deaf();
    if (document.hidden || !S.booted || S.cur) return;
    const ready = S.settings?.ready; await loadSettings().catch(() => {});
    if (!ready && S.settings?.ready) { say(""); await loadModels(); }
    renderBar();
  });
  // The words are drawn with the page, so another language loads it again: when nothing is under way in it, and later than
  // the change itself only while nobody is at this window. What cannot be put by (no shelf) is not given up for it.
  let lang = false;
  const free = () => lang && !holds && !taking && !moving && !cfg().busy && !cfg().starting && !MIC.going.size && !MIC.lost.length && !$(".scrim");
  const follow = async () => { if (free() && await kept && free()) location.reload(); };
  setInterval(() => { if (!quickHere()) follow(); }, 2000);
  // Put away with the key, the page may not be told that it is hidden, and the microphone must not stay open: so it asks.
  setInterval(async () => { if (MIC.run && !document.hasFocus()) { const q = await api("/api/quick").catch(() => null); if (q?.shown === false) deaf(); } }, 1000);
  addEventListener("storage", e => {
    if (e.key === "mp_ui_lang") { lang = !!e.newValue && JSON.parse(e.newValue) !== MP_LANG; follow(); }
    else if (/^mp_(theme|font|rfont|size|contrast|motion|density)$/.test(e.key || "")) applyAppearance();
  });
  renderBar(); renderHero();
}

// The picture at a size that can be read, before it is sent. Dragging over it keeps only that part.
function quickLook(a) {
  const back = document.activeElement, sc = document.createElement("div"); sc.className = "scrim dlg-scrim qlook";
  sc.innerHTML = `<div class="dlg" role="dialog" aria-modal="true" aria-label="${T("quick.picture")}"><p>${T("quick.part_hint")}</p><div class="qshot"><img alt="" draggable="false" src="data:${esc(a.mime)};base64,${esc(a.data)}"><i hidden></i></div><div class="row"><button class="btn" data-a="part" disabled>${T("quick.part_keep")}</button><button class="btn primary" data-a="all">${T("quick.part_done")}</button></div></div>`;
  document.body.append(sc);
  const im = $("img", sc), box = $("i", sc), part = $("[data-a=part]", sc); let from = null, r = null;
  const close = () => { sc.remove(); renderAttach(); (back?.isConnected ? back : $("#input")).focus?.({preventScroll: true}); };
  const at = e => { const b = im.getBoundingClientRect(); return [Math.min(b.width, Math.max(0, e.clientX - b.left)), Math.min(b.height, Math.max(0, e.clientY - b.top))]; };
  im.onpointerdown = e => { e.preventDefault(); from = at(e); im.setPointerCapture(e.pointerId); r = null; box.hidden = true; part.disabled = true; };
  im.onpointermove = e => {
    if (!from) return;
    const p = at(e), x = Math.min(from[0], p[0]), y = Math.min(from[1], p[1]), w = Math.abs(from[0] - p[0]), h = Math.abs(from[1] - p[1]);
    r = w > 8 && h > 8 ? [x, y, w, h] : null; box.hidden = part.disabled = !r;
    if (r) box.style.cssText = `left:${im.offsetLeft + x}px;top:${im.offsetTop + y}px;width:${w}px;height:${h}px`;
  };
  im.onpointerup = im.onpointercancel = () => { from = null; };
  part.onclick = () => {
    const k = im.naturalWidth / im.getBoundingClientRect().width, [x, y, w, h] = r.map(v => Math.round(v * k)), c = document.createElement("canvas");
    c.width = w; c.height = h; c.getContext("2d").drawImage(im, x, y, w, h, 0, 0, w, h);
    a.data = c.toDataURL("image/png").split(",")[1]; a.mime = "image/png"; a.size = Math.round(a.data.length * .75); a.orig = ""; close();
  };
  $("[data-a=all]", sc).onclick = close; $("[data-a=all]", sc).focus();
  sc.addEventListener("mousedown", e => { if (e.target === sc) close(); });
  sc.addEventListener("keydown", e => { if (e.key === "Escape") { e.stopPropagation(); close(); } });
}
